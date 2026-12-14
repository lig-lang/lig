mod builtins;

use crate::syntax::{self, Class, Expr, Function, Kind, Ops, Program, Result, Stmt, Token};
use std::{
    cmp::Ordering,
    collections::{HashMap, HashSet},
    fs,
    io::{self, Write},
    path::{Path, PathBuf},
    rc::Rc,
};

type ModuleId = usize;
type ClassId = (ModuleId, usize);
type Entries = Vec<(Option<String>, Value)>;

#[derive(Clone, PartialEq)]
enum Callable {
    Builtin(String),
    Function(ModuleId, String, bool),
    Class(ClassId),
    Method(usize, ClassId, String),
    Parent(usize, ClassId),
}

#[derive(Clone)]
enum Value {
    Int(i64),
    Real(f64),
    Str(String),
    Bool(bool),
    Vec(usize),
    Obj(usize),
    Call(Callable),
    Void,
}

impl Value {
    fn kind(&self) -> &str {
        match self {
            Self::Int(_) | Self::Real(_) => "num",
            Self::Str(_) => "str",
            Self::Bool(_) => "bool",
            Self::Vec(_) => "vec",
            Self::Obj(_) => "obj",
            Self::Call(_) => "func",
            Self::Void => "no value",
        }
    }

    fn boolean(self) -> Result<bool> {
        match self { Self::Bool(value) => Ok(value), _ => Err("expected bool".into()) }
    }

    fn numeric(&self) -> Option<f64> {
        match self { Self::Int(n) => Some(*n as f64), Self::Real(n) => Some(*n), _ => None }
    }
}

struct Module {
    path: PathBuf,
    imports: Vec<ModuleId>,
    exports: HashSet<String>,
    globals: HashMap<String, Value>,
    program: Program,
    operators: Vec<(String, String, bool)>,
    functions: HashMap<String, Vec<Rc<Function>>>,
    special: HashMap<String, Vec<(Vec<Value>, Value)>>,
}

struct Instance {
    class: ClassId,
    fields: HashMap<String, (ClassId, syntax::Field, Option<Value>)>,
}

struct Frame {
    module: ModuleId,
    local: Option<HashMap<String, Value>>,
    receiver: Option<(usize, ClassId)>,
    iteration: Vec<(String, Value)>,
}

enum Location {
    Name(String),
    Element(usize, Index),
    Field(usize, String),
}

enum Index { Offset(i64), Key(String) }

impl Index {
    fn from(value: Value) -> Result<Self> {
        match value {
            Value::Int(n) => Ok(Self::Offset(n)),
            Value::Str(s) => Ok(Self::Key(s)),
            _ => Err("index must be an integer or str".into()),
        }
    }
}

enum Flow { Next, Return(Value) }

#[derive(Default)]
struct Vm {
    modules: Vec<Module>,
    seen: HashMap<PathBuf, ModuleId>,
    loading: Vec<PathBuf>,
    vectors: Vec<Entries>,
    objects: Vec<Instance>,
    classes_ready: HashSet<ClassId>,
    args: Vec<String>,
    call_depth: usize,
    rng: builtins::Random,
}

pub fn run(path: &Path, args: Vec<String>) -> Result<()> {
    // The interpreter uses the Rust stack to walk expressions and function calls.
    let path = path.to_path_buf();
    std::thread::Builder::new().name("lig".into()).stack_size(64 * 1024 * 1024)
        .spawn(move || {
            let mut vm = Vm { args, ..Vm::default() };
            vm.load(&path)?;
            vm.prepare()?;
            for module in 0..vm.modules.len() {
                let mut frame = Frame { module, local: None, receiver: None, iteration: Vec::new() };
                if matches!(vm.block(&mut frame, &vm.modules[module].program.body.clone())?, Flow::Return(_)) {
                    return Err("return outside a function".into());
                }
            }
            vm.finalize()
        })
        .map_err(|e| e.to_string())?.join().map_err(|_| "interpreter thread failed".to_string())?
}

impl Vm {
    fn load(&mut self, path: &Path) -> Result<ModuleId> {
        let path = fs::canonicalize(path).map_err(|e| format!("cannot open {}: {e}", path.display()))?;
        if let Some(&i) = self.seen.get(&path) { return Ok(i); }
        if self.loading.contains(&path) { return Err(format!("import cycle through {}", path.display())); }
        let source = fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        let annotate = |e: String| format!("{}: {e}", path.display());
        let lines = syntax::lex(&source).map_err(annotate)?;
        self.loading.push(path.clone());
        let mut imports = Vec::new();
        for (line, name) in syntax::imports(&lines).map_err(annotate)? {
            let dep = self.load(&path.parent().unwrap_or(Path::new(".")).join(name))
                .map_err(|e| annotate(format!("{e} (import line {line})")))?;
            if !imports.contains(&dep) { imports.push(dep); }
        }
        self.loading.pop();

        let mut ops = Ops::default();
        let mut all = Vec::new();
        for line in &lines {
            if let Some(op) = syntax::operator_header(&line.tokens).map_err(annotate)? {
                if line.indent != 0 { return Err(annotate("operator must be at file scope".into())); }
                if all.iter().any(|(name, style, _)| name == &op.0 && style != &op.1) {
                    return Err(annotate(format!("operator {:?} has more than one placement", op.0)));
                }
                ops.insert(&op.0, &op.1);
                all.push(op);
            }
        }
        for &dep in &imports {
            for (name, style, export) in &self.modules[dep].operators {
                if *export && !all.iter().any(|(local, _, _)| local == name) {
                    ops.insert(name, style);
                }
            }
        }
        let program = syntax::parse(&lines, &ops).map_err(annotate)?;
        let mut exports = HashSet::new();
        let mut functions: HashMap<String, Vec<Rc<Function>>> = HashMap::new();
        for (f, export) in &program.functions {
            let overloads = functions.entry(f.name.clone()).or_default();
            if let Some(previous) = overloads.iter().find(|candidate| candidate.types == f.types) {
                return Err(annotate(format!("duplicate {} ({:?}) (lines {} and {})", f.name, f.types, previous.line, f.line)));
            }
            overloads.push(Rc::new(f.clone()));
            if *export { exports.insert(f.name.clone()); }
        }
        let mut seen_classes = HashSet::new();
        for (class, export) in &program.classes {
            if functions.contains_key(&class.name) || !seen_classes.insert(class.name.clone()) {
                return Err(annotate(format!("duplicate definition of {}", class.name)));
            }
            if *export { exports.insert(class.name.clone()); }
        }
        for stmt in &program.body {
            if let Kind::Set(Expr::Name(name), _, _, true) = &stmt.kind { exports.insert(name.clone()); }
        }
        let mut imported_names = HashSet::new();
        for &dep in &imports {
            for name in &self.modules[dep].exports {
                if !imported_names.insert(name) {
                    return Err(annotate(format!("{} is exported by more than one imported file", name)));
                }
            }
        }
        let i = self.modules.len();
        self.seen.insert(path.clone(), i);
        self.modules.push(Module { path, imports, exports, program, globals: HashMap::new(), operators: all, functions, special: HashMap::new() });
        Ok(i)
    }

    fn prepare(&mut self) -> Result<()> {
        for module in 0..self.modules.len() {
            let program = &self.modules[module].program;
            self.check_loop_names(module, &program.body)?;
            for (function, _) in &program.functions {
                self.check_function_names(module, function)?;
            }
            for (class, _) in &program.classes {
                for method in &class.methods {
                    self.check_function_names(module, method)?;
                }
            }

            let count = program.classes.len();
            for index in 0..count {
                self.validate_class((module, index), &mut HashSet::new())?;
            }
            for (name, args, value, line) in self.modules[module].program.special.clone() {
                let args = args.iter().map(|e| self.literal(e)).collect::<Result<Vec<_>>>()
                    .map_err(|e| self.at(module, line, e))?;
                let value = self.literal(&value).map_err(|e| self.at(module, line, e))?;
                let overloads = &self.modules[module].functions[&name];
                if !overloads.iter().any(|f| matches_args(f, &args)) {
                    return Err(self.at(module, line, format!("no matching function signature for {name}")));
                }
                let entries = self.modules[module].special.entry(name).or_default();
                if entries.iter().any(|(key, _)| same_args(key, &args)) {
                    return Err(self.at(module, line, "duplicate one-value definition".into()));
                }
                entries.push((args, value));
            }
        }
        Ok(())
    }

    fn at(&self, module: ModuleId, line: usize, error: String) -> String {
        if error.contains("(line ") { error } else {
            format!("{} (line {line}): {error}", self.modules[module].path.display())
        }
    }

    fn check_variable_name(&self, module: ModuleId, name: &str) -> Result<()> {
        let module = &self.modules[module];
        if module.functions.contains_key(name)
            || module.program.classes.iter().any(|(class, _)| class.name == name)
            || syntax::is_type(name)
        {
            return Err(format!("{name:?} is reserved by another definition"));
        }
        Ok(())
    }

    fn check_function_names(&self, module: ModuleId, function: &Function) -> Result<()> {
        for name in &function.params {
            self.check_variable_name(module, name)
                .map_err(|err| self.at(module, function.line, err))?;
        }
        self.check_loop_names(module, &function.body)
    }

    fn check_loop_names(&self, module: ModuleId, statements: &[Stmt]) -> Result<()> {
        for statement in statements {
            match &statement.kind {
                Kind::For(name, _, body) => {
                    self.check_variable_name(module, name)
                        .map_err(|err| self.at(module, statement.line, err))?;
                    self.check_loop_names(module, body)?;
                }
                Kind::If(_, yes, no) => {
                    self.check_loop_names(module, yes)?;
                    self.check_loop_names(module, no)?;
                }
                Kind::Loop(_, body) => self.check_loop_names(module, body)?,
                _ => {}
            }
        }
        Ok(())
    }

    fn class(&self, id: ClassId) -> &Class { &self.modules[id.0].program.classes[id.1].0 }

    fn class_local(&self, module: ModuleId, name: &str, exported_only: bool) -> Option<ClassId> {
        self.modules[module].program.classes.iter()
            .position(|(c, exported)| c.name == name && (!exported_only || *exported))
            .map(|i| (module, i))
    }

    fn parent(&self, id: ClassId) -> Result<Option<ClassId>> {
        let Some(name) = &self.class(id).parent else { return Ok(None); };
        self.class_local(id.0, name, false)
            .or_else(|| self.modules[id.0].imports.iter().find_map(|&dep| self.class_local(dep, name, true)))
            .map(Some).ok_or_else(|| format!("unknown parent object {name}"))
    }

    fn validate_class(&mut self, id: ClassId, pending: &mut HashSet<ClassId>) -> Result<()> {
        if self.classes_ready.contains(&id) { return Ok(()); }
        if !pending.insert(id) { return Err(format!("inheritance cycle at {}", self.class(id).name)); }
        let parent = self.parent(id)?;
        if let Some(base) = parent { self.validate_class(base, pending)?; }
        let mut fields = self.fields(parent)?;
        let definition = self.class(id);
        for field in &definition.fields {
            if fields.insert(field.name.clone(), (id, field.clone(), None)).is_some() {
                return Err(format!("duplicate field {} in {}", field.name, definition.name));
            }
        }
        for (i, f) in definition.methods.iter().enumerate() {
            if f.params.iter().any(|p| fields.contains_key(p)) {
                return Err(format!("argument of {} conflicts with an object field", f.name));
            }
            if definition.methods[..i].iter().any(|m| m.name == f.name && m.types == f.types) {
                return Err(format!("duplicate method {} in {}", f.name, definition.name));
            }
            if f.name == definition.name || f.name.starts_with('~') { continue; }
            let mut base = parent;
            let mut inherited = false;
            while let Some(ancestor) = base {
                if self.class(ancestor).methods.iter().any(|m| m.name == f.name && m.types == f.types &&
                    m.name != self.class(ancestor).name) {
                    inherited = true;
                    break;
                }
                base = self.parent(ancestor)?;
            }
            if inherited != f.override_ {
                return Err(format!("invalid @override for {} in {}", f.name, definition.name));
            }
        }
        pending.remove(&id);
        self.classes_ready.insert(id);
        Ok(())
    }

    fn finalize(&mut self) -> Result<()> {
        // The arena retains references until the program ends. Run finalizers in
        // reverse allocation order, then walk each object's inheritance chain.
        for instance in (0..self.objects.len()).rev() {
            let mut class = Some(self.objects[instance].class);
            while let Some(owner) = class {
                let object = self.class(owner);
                let name = format!("~{}", object.name);
                if let Some(f) = object.methods.iter().find(|f| f.name == name).cloned() {
                    self.invoke(owner.0, Rc::new(f), Vec::new(), Some((instance, owner)))?;
                }
                class = self.parent(owner)?;
            }
        }
        Ok(())
    }

    fn fields(&self, mut class: Option<ClassId>) -> Result<HashMap<String, (ClassId, syntax::Field, Option<Value>)>> {
        let mut result = HashMap::new();
        while let Some(id) = class {
            for field in &self.class(id).fields {
                result.insert(field.name.clone(), (id, field.clone(), None));
            }
            class = self.parent(id)?;
        }
        Ok(result)
    }

    fn vector(&mut self, data: Entries) -> Value {
        let id = self.vectors.len();
        self.vectors.push(data);
        Value::Vec(id)
    }

    fn literal(&mut self, expr: &Expr) -> Result<Value> {
        match expr {
            Expr::Literal(t) => literal_token(t),
            Expr::Bool(b) => Ok(Value::Bool(*b)),
            Expr::Unary(op, value) if op == "-" || op == "+" => unary_number(op, self.literal(value)?),
            Expr::Vec(items) => {
                let mut data = Vec::new();
                for (key, value) in items {
                    let name = key.as_ref().map(|k| self.literal(k).and_then(as_key)).transpose()?;
                    insert_literal(&mut data, name, self.literal(value)?)?;
                }
                Ok(self.vector(data))
            }
            _ => Err("one-value definitions require literals".into()),
        }
    }

    fn lookup_local(&self, module: ModuleId, name: &str, exported_only: bool) -> Option<Value> {
        let m = &self.modules[module];
        if exported_only && !m.exports.contains(name) { return None; }
        m.globals.get(name).cloned()
            .or_else(|| m.functions.contains_key(name).then(|| Value::Call(Callable::Function(module, name.into(), exported_only))))
            .or_else(|| self.class_local(module, name, exported_only).map(|id| Value::Call(Callable::Class(id))))
    }

    fn lookup(&self, frame: &Frame, name: &str) -> Result<Value> {
        if let Some((_, value)) = frame.iteration.iter().rev().find(|(key, _)| key == name) {
            return Ok(value.clone());
        }
        if let Some(value) = frame.local.as_ref().and_then(|values| values.get(name)) {
            return Ok(value.clone());
        }
        if let Some((instance, owner)) = frame.receiver {
            if name == "super" {
                let parent = self.parent(owner)?.ok_or("super has no parent")?;
                return Ok(Value::Call(Callable::Parent(instance, parent)));
            }
            let object = &self.objects[instance];
            if object.fields.contains_key(name) { return self.read_field(frame, instance, name); }
            if self.has_method(frame, object.class, name)? {
                return Ok(Value::Call(Callable::Method(instance, object.class, name.into())));
            }
        }
        if let Some(value) = self.lookup_local(frame.module, name, false) { return Ok(value); }
        for &dep in &self.modules[frame.module].imports {
            if let Some(value) = self.lookup_local(dep, name, true) { return Ok(value); }
        }
        if BUILTINS.contains(&name) { return Ok(Value::Call(Callable::Builtin(name.into()))); }
        Err(format!("{name:?} is not defined"))
    }

    fn has_method(&self, frame: &Frame, mut class: ClassId, name: &str) -> Result<bool> {
        loop {
            let definition = self.class(class);
            if definition.methods.iter().any(|m| {
                m.name == name && m.name != definition.name && !m.name.starts_with('~')
                    && (m.public || frame.receiver.is_some_and(|(_, owner)| owner == class))
            }) {
                return Ok(true);
            }
            let Some(parent) = self.parent(class)? else { return Ok(false); };
            class = parent;
        }
    }

    fn find_method(&self, mut class: ClassId, name: &str, args: &Entries) -> Result<Option<(ClassId, Rc<Function>, Vec<Value>)>> {
        loop {
            let definition = self.class(class);
            for f in definition.methods.iter().filter(|f| f.name == name && f.name != definition.name && !f.name.starts_with('~')) {
                if let Some(values) = bind(f, args) {
                    return Ok(Some((class, Rc::new(f.clone()), values)));
                }
            }
            let Some(parent) = self.parent(class)? else { return Ok(None); };
            class = parent;
        }
    }

    fn field_access(&self, frame: &Frame, instance: usize, name: &str) -> Result<()> {
        let (owner, field, _) = self.objects[instance].fields.get(name).ok_or_else(|| format!("unknown field {name}"))?;
        if field.public || frame.receiver.is_some_and(|(_, caller)| caller == *owner) { Ok(()) }
        else { Err(format!("field {name} is private")) }
    }

    fn read_field(&self, frame: &Frame, instance: usize, name: &str) -> Result<Value> {
        self.field_access(frame, instance, name)?;
        self.objects[instance].fields[name].2.clone().ok_or_else(|| format!("field {name} is uninitialized"))
    }

    fn block(&mut self, frame: &mut Frame, body: &[Stmt]) -> Result<Flow> {
        for stmt in body {
            let flow = self.statement(frame, stmt).map_err(|e| self.at(frame.module, stmt.line, e))?;
            if matches!(flow, Flow::Return(_)) { return Ok(flow); }
        }
        Ok(Flow::Next)
    }

    fn statement(&mut self, frame: &mut Frame, stmt: &Stmt) -> Result<Flow> {
        match &stmt.kind {
            Kind::Set(target, op, expression, _) => {
                let location = self.location(frame, target)?;
                let old = if op == "=" { None } else { Some(self.read_location(frame, &location)?) };
                let value = self.value(frame, expression)?;
                let value = if let Some(old) = old { self.binary(frame, &op[..1], old, value)? } else { value };
                self.assign(frame, location, value)?;
            }
            Kind::Expression(expr) => { self.eval(frame, expr)?; }
            Kind::Return(expr) => return Ok(Flow::Return(if let Some(e) = expr { self.value(frame, e)? } else { Value::Void })),
            Kind::If(condition, yes, no) => {
                let body = if self.value(frame, condition)?.boolean()? { yes } else { no };
                return self.block(frame, body);
            }
            Kind::Loop(condition, body) => {
                while self.value(frame, condition)?.boolean()? {
                    if let Flow::Return(value) = self.block(frame, body)? { return Ok(Flow::Return(value)); }
                }
            }
            Kind::For(name, expression, body) => {
                let values: Vec<Value> = match self.value(frame, expression)? {
                    Value::Vec(id) => self.vectors[id].iter().map(|(_, value)| value.clone()).collect(),
                    Value::Str(s) => s.chars().map(|ch| Value::Str(ch.to_string())).collect(),
                    _ => return Err("for needs a vec or str".into()),
                };
                for value in values {
                    frame.iteration.push((name.clone(), value));
                    let result = self.block(frame, body);
                    frame.iteration.pop();
                    if let Flow::Return(value) = result? { return Ok(Flow::Return(value)); }
                }
            }
        }
        Ok(Flow::Next)
    }

    fn location(&mut self, frame: &mut Frame, target: &Expr) -> Result<Location> {
        match target {
            Expr::Name(name) => {
                if let Some((instance, _)) = frame.receiver {
                    if self.objects[instance].fields.contains_key(name) {
                        return Ok(Location::Field(instance, name.clone()));
                    }
                }
                Ok(Location::Name(name.clone()))
            }
            Expr::Get(base, index) => {
                let Value::Vec(id) = self.value(frame, base)? else { return Err("element assignment needs a vec".into()); };
                Ok(Location::Element(id, Index::from(self.value(frame, index)?)?))
            }
            Expr::Field(base, name) => {
                let Value::Obj(id) = self.value(frame, base)? else { return Err("field assignment needs an obj".into()); };
                Ok(Location::Field(id, name.clone()))
            }
            _ => Err("invalid assignment target".into()),
        }
    }

    fn read_location(&self, frame: &Frame, location: &Location) -> Result<Value> {
        match location {
            Location::Name(name) => self.lookup(frame, name),
            Location::Field(id, name) => self.read_field(frame, *id, name),
            Location::Element(id, index) => element(&self.vectors[*id], index).cloned(),
        }
    }

    fn assign(&mut self, frame: &mut Frame, location: Location, value: Value) -> Result<()> {
        match location {
            Location::Name(name) => {
                if frame.iteration.iter().any(|(key, _)| key == &name) {
                    return Err(format!("iteration variable {name} is read-only"));
                }
                self.check_variable_name(frame.module, &name)?;
                if BUILTINS.contains(&name.as_str()) {
                    return Err(format!("{name:?} is reserved by a built-in function"));
                }
                frame.local.as_mut().unwrap_or(&mut self.modules[frame.module].globals).insert(name, value);
            }
            Location::Field(id, name) => {
                self.field_access(frame, id, &name)?;
                let (_, field, slot) = self.objects[id].fields.get_mut(&name).unwrap();
                if value.kind() != field.kind { return Err(format!("field {name} expects {}", field.kind)); }
                *slot = Some(value);
            }
            Location::Element(id, Index::Offset(index)) => {
                let items = &mut self.vectors[id];
                let index = normalize_index(index, items.len())?;
                let entry = &mut items[index];
                entry.1 = value;
            }
            Location::Element(id, Index::Key(name)) => {
                let items = &mut self.vectors[id];
                if let Some((_, previous)) = items.iter_mut().find(|(key, _)| key.as_deref() == Some(&name)) {
                    *previous = value;
                } else { items.push((Some(name), value)); }
            }
        }
        Ok(())
    }

    fn value(&mut self, frame: &mut Frame, expr: &Expr) -> Result<Value> {
        let value = self.eval(frame, expr)?;
        if matches!(value, Value::Void) { Err("expression produced no value".into()) } else { Ok(value) }
    }

    fn eval_entries(&mut self, frame: &mut Frame, items: &[(Option<Expr>, Expr)]) -> Result<Entries> {
        let mut data = Vec::new();
        for (key, expr) in items {
            let name = key.as_ref().map(|k| self.value(frame, k).and_then(as_key)).transpose()?;
            match (name, expr) {
                (None, Expr::Range(first, last)) => {
                    let (first, last) = self.bounds(frame, first, last)?;
                    let count = (i128::from(last) - i128::from(first) + 1).max(0);
                    let count = usize::try_from(count).ok().filter(|n| *n <= 10_000_000).ok_or("range is too large")?;
                    data.try_reserve(count).map_err(|_| "range is too large")?;
                    data.extend((first..=last).map(|n| (None, Value::Int(n))));
                }
                (None, Expr::Expand(expr)) => {
                    let entries = match self.value(frame, expr)? {
                        Value::Vec(id) => self.vectors[id].clone(),
                        Value::Str(s) => s.chars().map(|c| (None, Value::Str(c.to_string()))).collect(),
                        _ => return Err("expansion needs a vec or str".into()),
                    };
                    for (key, value) in entries { insert_literal(&mut data, key, value)?; }
                }
                (name, expr) => insert_literal(&mut data, name, self.value(frame, expr)?)?,
            }
        }
        Ok(data)
    }

    fn bounds(&mut self, frame: &mut Frame, first: &Expr, last: &Expr) -> Result<(i64, i64)> {
        let first = self.value(frame, first)?;
        let last = self.value(frame, last)?;
        match (first, last) {
            (Value::Int(first), Value::Int(last)) => Ok((first, last)),
            _ => Err("range endpoints must be integers".into()),
        }
    }

    fn eval(&mut self, frame: &mut Frame, expr: &Expr) -> Result<Value> {
        match expr {
            Expr::Literal(t) => literal_token(t),
            Expr::Bool(b) => Ok(Value::Bool(*b)),
            Expr::Name(name) => self.lookup(frame, name),
            Expr::Vec(items) => {
                let data = self.eval_entries(frame, items)?;
                Ok(self.vector(data))
            }
            Expr::Range(..) | Expr::Expand(..) => Err("range or expansion is not allowed here".into()),
            Expr::Get(base, index) => {
                let base = self.value(frame, base)?;
                if let Expr::Range(first, last) = index.as_ref() {
                    let (first, last) = self.bounds(frame, first, last)?;
                    return match base {
                        Value::Vec(id) => {
                            let range = slice_range(first, last, self.vectors[id].len())?;
                            Ok(self.vector(self.vectors[id][range].to_vec()))
                        }
                        Value::Str(s) => {
                            let range = slice_range(first, last, s.chars().count())?;
                            Ok(Value::Str(s.chars().skip(range.start).take(range.len()).collect()))
                        }
                        _ => Err("a slice needs a vec or str".into()),
                    };
                }
                let index = Index::from(self.value(frame, index)?)?;
                match (base, index) {
                    (Value::Vec(id), index) => element(&self.vectors[id], &index).cloned(),
                    (Value::Str(s), Index::Offset(index)) => {
                        let offset = normalize_index(index, s.chars().count())?;
                        Ok(Value::Str(s.chars().nth(offset).ok_or("index out of range")?.to_string()))
                    }
                    _ => Err("index does not apply to this value".into()),
                }
            }
            Expr::Field(base, name) => {
                match self.value(frame, base)? {
                    Value::Obj(id) if self.objects[id].fields.contains_key(name) => self.read_field(frame, id, name),
                    Value::Obj(id) if self.has_method(frame, self.objects[id].class, name)? =>
                        Ok(Value::Call(Callable::Method(id, self.objects[id].class, name.clone()))),
                    Value::Call(Callable::Parent(id, parent)) if self.has_method(frame, parent, name)? =>
                        Ok(Value::Call(Callable::Method(id, parent, name.clone()))),
                    _ => Err(format!("unknown member {name}")),
                }
            }
            Expr::Call(target, args) => {
                let target = self.value(frame, target)?;
                let args = self.eval_entries(frame, args)?;
                self.call(frame, target, args)
            }
            Expr::Unary(op, operand) => {
                let value = self.value(frame, operand)?;
                match op.as_str() {
                    "not" => Ok(Value::Bool(!value.boolean()?)),
                    "+" | "-" if value.numeric().is_some() => unary_number(op, value),
                    _ => self.custom(frame, op, vec![value]),
                }
            }
            Expr::Binary(op, a, b) => {
                let left = self.value(frame, a)?;
                if op == "and" || op == "or" {
                    let truth = left.boolean()?;
                    if truth == (op == "or") { return Ok(Value::Bool(truth)); }
                    return Ok(Value::Bool(self.value(frame, b)?.boolean()?));
                }
                let right = self.value(frame, b)?;
                self.binary(frame, op, left, right)
            }
            Expr::Compare(first, tests) => {
                let mut left = self.value(frame, first)?;
                for (op, expr) in tests {
                    let right = self.value(frame, expr)?;
                    if !self.binary(frame, op, left, right.clone())?.boolean()? { return Ok(Value::Bool(false)); }
                    left = right;
                }
                Ok(Value::Bool(true))
            }
        }
    }

    fn find_function(&self, module: ModuleId, name: &str, values: &[Value]) -> Option<Rc<Function>> {
        self.modules[module].functions.get(name)?.iter().find(|f| matches_args(f, values)).cloned()
    }

    fn custom(&mut self, frame: &Frame, name: &str, args: Vec<Value>) -> Result<Value> {
        let module = frame.module;
        if let Some(f) = self.find_function(module, name, &args) { return self.invoke(module, f, args, None); }
        for &dep in &self.modules[module].imports {
            if let Some((f, _)) = self.modules[dep].program.functions.iter()
                .find(|(f, exported)| *exported && f.name == name && matches_args(f, &args))
            {
                return self.invoke(dep, Rc::new(f.clone()), args, None);
            }
        }
        Err(format!("no matching definition for {name}"))
    }

    fn binary(&mut self, frame: &Frame, name: &str, left: Value, right: Value) -> Result<Value> {
        if name == "==" || name == "!=" {
            return Ok(Value::Bool(equal(&left, &right) == (name == "==")));
        }
        if matches!((&left, &right), (Value::Int(_) | Value::Real(_), Value::Int(_) | Value::Real(_))) {
            if let Some(value) = numeric_binary(name, &left, &right) { return value; }
        }
        match (name, &left, &right) {
            ("+", Value::Str(a), Value::Str(b)) => return Ok(Value::Str(format!("{a}{b}"))),
            ("<" | ">" | "<=" | ">=", Value::Str(a), Value::Str(b)) => return Ok(Value::Bool(compare(name, a.cmp(b)))),
            ("*", Value::Str(s), Value::Int(n)) => {
                let count = usize::try_from(*n).map_err(|_| "invalid repetition count")?;
                let length = s.len().checked_mul(count).ok_or("result too large")?;
                let mut value = String::new();
                value.try_reserve(length).map_err(|_| "result too large")?;
                if !s.is_empty() {
                    for _ in 0..count { value.push_str(s); }
                }
                return Ok(Value::Str(value));
            }
            ("*", Value::Call(_), Value::Vec(id)) => {
                return self.call(frame, left, self.vectors[*id].clone());
            }
            _ => {}
        }
        self.custom(frame, name, vec![left, right])
    }

    fn call(&mut self, frame: &Frame, target: Value, args: Entries) -> Result<Value> {
        let Value::Call(target) = target else { return Err("value is not callable".into()); };
        let mut named = false;
        for (name, _) in &args {
            if name.is_some() { named = true; }
            else if named { return Err("positional arguments must precede named arguments".into()); }
        }
        match target {
            Callable::Builtin(name) => self.builtin(frame, &name, args),
            Callable::Function(module, name, exported_only) => {
                let mut modules = vec![(module, exported_only)];
                if !exported_only {
                    modules.extend(self.modules[module].imports.iter().map(|&dep| (dep, true)));
                }
                for (source, exported_only) in modules {
                    let definitions = self.modules[source].program.functions.iter().filter(|(f, exported)| {
                        f.name == name && (!exported_only || *exported)
                    });
                    for (f, _) in definitions {
                        let Some(values) = bind(f, &args) else { continue; };
                        if !named {
                            if let Some(value) = self.modules[source].special.get(&name)
                                .and_then(|defs| defs.iter().find(|(key, _)| same_args(key, &values)).map(|(_, v)| v.clone())) {
                                return Ok(value);
                            }
                        }
                        return self.invoke(source, Rc::new(f.clone()), values, None);
                    }
                }
                Err(format!("no matching function {name}"))
            }
            Callable::Class(class) => {
                let mut id = Some(class);
                let mut constructor = None;
                let mut has_constructor = false;
                while let Some(owner) = id {
                    let definition = self.class(owner);
                    for f in definition.methods.iter().filter(|f| f.name == definition.name) {
                        has_constructor = true;
                        if let Some(values) = bind(f, &args) {
                            constructor = Some((owner, Rc::new(f.clone()), values));
                            break;
                        }
                    }
                    if constructor.is_some() { break; }
                    id = self.parent(owner)?;
                }
                if constructor.is_none() && (has_constructor || !args.is_empty()) { return Err("no matching constructor".into()); }
                let fields = self.fields(Some(class))?;
                let instance = self.objects.len();
                self.objects.push(Instance { class, fields });
                if let Some((owner, f, values)) = constructor {
                    self.invoke(owner.0, f, values, Some((instance, owner)))?;
                }
                Ok(Value::Obj(instance))
            }
            Callable::Method(instance, start, name) => {
                let (owner, f, values) = self.find_method(start, &name, &args)?.ok_or_else(|| format!("no matching method {name}"))?;
                if !f.public && !frame.receiver.is_some_and(|(_, caller)| caller == owner) {
                    return Err(format!("method {name} is private"));
                }
                self.invoke(owner.0, f, values, Some((instance, owner)))
            }
            Callable::Parent(..) => Err("super must name a method".into()),
        }
    }

    fn invoke(&mut self, module: ModuleId, function: Rc<Function>, args: Vec<Value>, receiver: Option<(usize, ClassId)>) -> Result<Value> {
        if self.call_depth == 2048 { return Err("call depth limit exceeded".into()); }
        let locals = function.params.iter().cloned().zip(args).collect();
        let mut frame = Frame { module, local: Some(locals), receiver, iteration: Vec::new() };
        self.call_depth += 1;
        let result = self.block(&mut frame, &function.body);
        self.call_depth -= 1;
        match result? {
            Flow::Next => Ok(Value::Void),
            Flow::Return(value) => Ok(value),
        }
    }

    fn display(&self, value: &Value) -> String {
        self.render(value, &mut HashSet::new(), false)
    }

    fn render(&self, v: &Value, active: &mut HashSet<usize>, quoted: bool) -> String {
        match v {
            Value::Int(value) => value.to_string(),
            Value::Real(value) => builtins::format_real(*value),
            Value::Bool(value) => value.to_string(),
            Value::Str(value) if quoted => format!("{value:?}"),
            Value::Str(value) => value.clone(),
            Value::Vec(id) => {
                if !active.insert(*id) { return "[…]".into(); }
                let elements = self.vectors[*id].iter().map(|(key, element)| {
                    let text = self.render(element, active, true);
                    key.as_ref().map_or(text.clone(), |key| format!("{key:?}: {text}"))
                }).collect::<Vec<_>>().join(", ");
                active.remove(id);
                format!("[{elements}]")
            }
            Value::Obj(id) => format!("<{}>", self.class(self.objects[*id].class).name),
            Value::Call(Callable::Builtin(name) | Callable::Function(_, name, _) | Callable::Method(_, _, name)) => format!("<function {name}>"),
            Value::Call(Callable::Class(id)) => format!("<object {}>", self.class(*id).name),
            Value::Call(Callable::Parent(..)) => "<super>".into(),
            Value::Void => String::new(),
        }
    }

    fn io_result(&mut self, result: io::Result<Value>) -> Value {
        let items = match result {
            Ok(value) => vec![(Some("ok".into()), Value::Bool(true)), (Some("value".into()), value)],
            Err(err) => vec![(Some("ok".into()), Value::Bool(false)), (Some("reason".into()), Value::Str(builtins::io_reason(&err)))],
        };
        self.vector(items)
    }

    fn basic_builtin(&mut self, name: &str, args: Vec<Value>) -> Result<Value> {
        match (name, args.as_slice()) {
            ("print" | "put" | "warn", [value]) => {
                let text = self.display(value);
                if name == "warn" {
                    writeln!(io::stderr().lock(), "{text}").map_err(|e| e.to_string())?;
                } else {
                    let mut out = io::stdout().lock();
                    if name == "print" { writeln!(out, "{text}") } else { write!(out, "{text}") }
                        .and_then(|_| out.flush()).map_err(|e| e.to_string())?;
                }
                Ok(Value::Void)
            }
            ("count", [Value::Vec(id)]) => Ok(Value::Int(self.vectors[*id].len() as i64)),
            ("count", [Value::Str(s)]) => Ok(Value::Int(s.chars().count() as i64)),
            ("veccopy", [Value::Vec(id)]) => Ok(self.vector(self.vectors[*id].clone())),
            ("objcopy", [Value::Obj(id)]) => {
                let original = &self.objects[*id];
                let object = Instance { class: original.class, fields: original.fields.clone() };
                let next = self.objects.len();
                self.objects.push(object);
                Ok(Value::Obj(next))
            }
            ("args", []) => {
                let items = self.args.iter().map(|s| (None, Value::Str(s.clone()))).collect();
                Ok(self.vector(items))
            }
            ("floor" | "ceil" | "round" | "abs" | "sqrt", [v]) if v.numeric().is_some() => {
                let n = v.numeric().unwrap();
                if name == "abs" {
                    return match v { Value::Int(x) => checked(x.checked_abs()), _ => finite(n.abs()) };
                }
                if name == "sqrt" { return finite(n.sqrt()); }
                if let Value::Int(n) = v { return Ok(Value::Int(*n)); }
                let n = match name { "floor" => n.floor(), "ceil" => n.ceil(), _ => n.round() };
                if n < i64::MIN as f64 || n >= -(i64::MIN as f64) { return Err("integer out of range".into()); }
                Ok(Value::Int(n as i64))
            }
            ("exit", [Value::Int(status)]) => {
                let status = u8::try_from(*status).map_err(|_| "exit status must be between 0 and 255")?;
                std::process::exit(status.into());
            }
            _ => Err(format!("invalid arguments to {name}")),
        }
    }
}

const BUILTINS: &[&str] = &[
    "print", "put", "warn", "tostr", "cantostr", "tonum", "cantonum", "count", "args",
    "input", "readfile", "writefile", "appendfile", "veccopy", "objcopy", "floor", "ceil",
    "round", "abs", "sqrt", "exit", "readlines", "exists", "contains", "find", "replace",
    "split", "join", "upper", "lower", "trim", "startswith", "endswith", "pad", "min",
    "max", "sum", "sort", "reverse", "random", "randint", "seed", "set", "append",
];

fn literal_token(token: &Token) -> Result<Value> {
    match token {
        Token::Int(n) => Ok(Value::Int(*n)),
        Token::Real(n) => Ok(Value::Real(*n)),
        Token::Str(s) => Ok(Value::Str(s.clone())),
        Token::Word(_) | Token::MinimumMagnitude => Err("expected a literal".into()),
    }
}

fn as_key(value: Value) -> Result<String> {
    match value { Value::Str(s) => Ok(s), _ => Err("a vector key must be str".into()) }
}

fn insert_literal(data: &mut Entries, name: Option<String>, value: Value) -> Result<()> {
    if let Some(key) = &name {
        if data.iter().any(|(name, _)| name.as_ref() == Some(key)) { return Err(format!("duplicate key {key:?}")); }
    }
    data.push((name, value));
    Ok(())
}

fn element<'a>(entries: &'a Entries, index: &Index) -> Result<&'a Value> {
    match index {
        Index::Offset(n) => Ok(&entries[normalize_index(*n, entries.len())?].1),
        Index::Key(name) => entries.iter().find(|(key, _)| key.as_ref() == Some(name))
            .map(|(_, v)| v).ok_or_else(|| format!("unknown key {name:?}")),
    }
}

fn normalized(index: i64, length: usize) -> i128 {
    let index = i128::from(index);
    if index < 0 { length as i128 + index } else { index }
}

fn normalize_index(index: i64, length: usize) -> Result<usize> {
    usize::try_from(normalized(index, length)).ok().filter(|i| *i < length)
        .ok_or_else(|| "index out of range".into())
}

fn slice_range(first: i64, last: i64, length: usize) -> Result<std::ops::Range<usize>> {
    if normalized(first, length) > normalized(last, length) { return Ok(0..0); }
    Ok(normalize_index(first, length)?..normalize_index(last, length)? + 1)
}

fn bind(function: &Function, args: &Entries) -> Option<Vec<Value>> {
    if function.types.len() != args.len() { return None; }
    let mut values = vec![None; args.len()];
    for (index, (name, value)) in args.iter().enumerate() {
        let slot = if let Some(name) = name { function.params.iter().position(|p| p == name)? } else { index };
        if values[slot].is_some() || function.types[slot] != value.kind() { return None; }
        values[slot] = Some(value.clone());
    }
    values.into_iter().collect()
}

fn matches_args(function: &Function, args: &[Value]) -> bool {
    function.types.len() == args.len() && function.types.iter().zip(args).all(|(kind, value)| kind == value.kind())
}

fn same_args(a: &[Value], b: &[Value]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(a, b)| equal(a, b))
}

fn equal(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Int(_) | Value::Real(_), Value::Int(_) | Value::Real(_)) => number_cmp(a, b) == Ordering::Equal,
        (Value::Str(a), Value::Str(b)) => a == b,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Vec(a), Value::Vec(b)) | (Value::Obj(a), Value::Obj(b)) => a == b,
        // An exported view restricts which overloads can be called, but refers
        // to the same function as a value obtained inside the defining module.
        (Value::Call(Callable::Function(a_module, a_name, _)), Value::Call(Callable::Function(b_module, b_name, _))) => {
            a_module == b_module && a_name == b_name
        }
        (Value::Call(a), Value::Call(b)) => a == b,
        _ => false,
    }
}

fn number_cmp(a: &Value, b: &Value) -> Ordering {
    fn compare_mixed(i: i64, f: f64) -> Ordering {
        if f >= -(i64::MIN as f64) { return Ordering::Less; }
        if f < i64::MIN as f64 { return Ordering::Greater; }
        let whole = f as i64;
        i.cmp(&whole).then_with(|| f64::from(0).partial_cmp(&f.fract()).unwrap())
    }
    match (a, b) {
        (Value::Int(i), Value::Int(j)) => i.cmp(j),
        (Value::Int(i), Value::Real(f)) => compare_mixed(*i, *f),
        (Value::Real(f), Value::Int(i)) => compare_mixed(*i, *f).reverse(),
        (Value::Real(a), Value::Real(b)) => a.partial_cmp(b).unwrap(),
        _ => unreachable!(),
    }
}

fn compare(name: &str, ordering: Ordering) -> bool {
    match name { "<" => ordering.is_lt(), ">" => ordering.is_gt(), "<=" => ordering.is_le(), _ => ordering.is_ge() }
}

fn checked(n: Option<i64>) -> Result<Value> {
    n.map(Value::Int).ok_or_else(|| "integer out of range".into())
}

fn finite(n: f64) -> Result<Value> {
    if n.is_finite() { Ok(Value::Real(if n == 0.0 { 0.0 } else { n })) }
    else { Err("non-finite result".into()) }
}

fn unary_number(name: &str, value: Value) -> Result<Value> {
    match (name, value) {
        ("-", Value::Int(n)) => checked(n.checked_neg()),
        ("-", Value::Real(n)) => finite(-n),
        ("+", value @ (Value::Int(_) | Value::Real(_))) => Ok(value),
        _ => Err("expected num".into()),
    }
}

fn numeric_binary(name: &str, a: &Value, b: &Value) -> Option<Result<Value>> {
    if matches!(name, "<" | ">" | "<=" | ">=") {
        return Some(Ok(Value::Bool(compare(name, number_cmp(a, b)))));
    }
    let (x, y) = (a.numeric()?, b.numeric()?);
    if y == 0.0 && matches!(name, "/" | "%") { return Some(Err("division by zero".into())); }
    if let (Value::Int(i), Value::Int(j)) = (a, b) {
        match name {
            "+" => return Some(checked(i.checked_add(*j))),
            "-" => return Some(checked(i.checked_sub(*j))),
            "*" => return Some(checked(i.checked_mul(*j))),
            "%" => {
                let mut n = i.checked_rem(*j).unwrap_or(0);
                if n != 0 && n.signum() != j.signum() { n += j; }
                return Some(Ok(Value::Int(n)));
            }
            "^" if *j >= 0 => {
                if *j > u32::MAX as i64 {
                    return Some(match i {
                        0 => Ok(Value::Int(0)),
                        1 => Ok(Value::Int(1)),
                        -1 => Ok(Value::Int(if j % 2 == 0 { 1 } else { -1 })),
                        _ => Err("integer out of range".into()),
                    });
                }
                return Some(checked(i.checked_pow(*j as u32)));
            }
            _ => {}
        }
    }
    let result = match name {
        "+" => x + y, "-" => x - y, "*" => x * y, "/" => x / y,
        "%" => {
            let n = x % y;
            if n != 0.0 && n.signum() != y.signum() { n + y } else { n }
        }
        "^" => x.powf(y),
        _ => return None,
    };
    Some(finite(result))
}
