mod builtins;
mod dll;
mod memory;
mod names;
mod step;
mod terminal;

use crate::syntax::{self, Class, Expr, Function, Kind, Ops, Program, Result, Stmt, Symbol, Token};
use memory::{Fields, Handle, Instance, Vector};
use names::{Bindings, Names, Slots};
use std::{
    cmp::Ordering,
    collections::{BTreeMap, BTreeSet, HashMap, HashSet},
    fs,
    io::{self, Write},
    path::{Component, Path, PathBuf},
    rc::Rc,
};

type ModuleId = usize;
type ClassId = (ModuleId, usize);
type Entries = Vec<(Option<String>, Value)>;
type Overload = (Rc<Function>, bool);

#[derive(Clone, PartialEq)]
enum Callable {
    Builtin(String),
    Function(ModuleId, usize, bool),
    Class(ClassId),
    Method(Handle<Instance>, ClassId, String),
    Parent(Handle<Instance>, ClassId),
    // Only a direct super.Parent(...) call makes this, so programs never hold it as a value.
    Constructor(Handle<Instance>, ClassId),
}

#[derive(Clone)]
enum Value {
    Int(i64),
    Real(f64),
    Str(Rc<str>), // Immutable string contents are shared on assignment.
    Bool(bool),
    Vec(Handle<Vector>),
    Obj(Handle<Instance>),
    Call(Callable),
    Void,
    // Temporary body tags hold the same references as the corresponding pointers.
    RawVec(Handle<Vector>),
    RawObj(Handle<Instance>),
}

impl Value {
    fn string(text: String) -> Self { Self::Str(Rc::from(text)) }

    fn vector(entries: Entries) -> Self { Self::Vec(Vector::create(entries)) }

    fn raw(self) -> Self {
        match self { Self::Vec(id) => Self::RawVec(id), Self::Obj(id) => Self::RawObj(id), other => other }
    }
    fn materialize(self) -> Self {
        match self { Self::RawVec(id) => Self::Vec(id), Self::RawObj(id) => Self::Obj(id), other => other }
    }
    fn address(self) -> Result<Self> {
        if matches!(self, Self::RawVec(_) | Self::RawObj(_)) { Ok(self.materialize()) } else { Err("& requires a vector or instance body".into()) }
    }
    fn storable(self) -> Result<Self> {
        if matches!(self, Self::RawVec(_) | Self::RawObj(_)) { Err("vector or instance body requires &".into()) } else { Ok(self) }
    }

    fn kind(&self) -> &str {
        match self {
            Self::Int(_) | Self::Real(_) => "num",
            Self::Str(_) => "str",
            Self::Bool(_) => "bool",
            Self::Vec(_) => "*vec",
            Self::Obj(_) => "obj",
            Self::RawVec(_) | Self::RawObj(_) => "body",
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

pub(crate) struct CompiledModule {
    pub path: PathBuf,
    pub source: String,
    pub dependencies: Vec<usize>,
    pub program: Program,
}

struct Module {
    path: PathBuf,
    source: String,
    dependencies: Vec<ModuleId>,
    imported_names: Slots<ModuleId>,
    exports: HashSet<String>,
    globals: Bindings,
    program: Program,
    operators: Vec<(String, String, bool)>,
    functions: Slots<Vec<Overload>>,
    special: HashMap<usize, Vec<(Vec<Value>, Value)>>,
}

impl Module {
    fn overloads(&self, slot: usize) -> &[Overload] {
        self.functions.get(slot).map(Vec::as_slice).unwrap_or_default()
    }

    fn imported_from(&self, slot: usize) -> Option<ModuleId> {
        self.imported_names.get(slot).copied()
    }
}

struct Frame {
    module: ModuleId,
    local: Option<Bindings>,
    receiver: Option<(Handle<Instance>, ClassId)>,
    constructor: bool,
    iteration: Vec<(usize, Value)>,
}

enum Location<'a> {
    Name(&'a Symbol),
    Element(Handle<Vector>, Index),
    Field(Handle<Instance>, String),
}

enum Index { Offset(i64), Key(String) }

impl Index {
    fn from(value: Value) -> Result<Self> {
        match value {
            Value::Int(n) => Ok(Self::Offset(n)),
            Value::Str(s) => Ok(Self::Key(s.to_string())),
            _ => Err("index must be an integer or str".into()),
        }
    }
}

enum Flow { Done, Break, Next, Return(Value) }

#[derive(Default)]
struct Vm {
    names: Names,
    modules: Vec<Module>,
    seen: HashMap<PathBuf, ModuleId>,
    loading: Vec<PathBuf>,
    // Destructors run when the program ends, so their instances are kept until then.
    finalizers: Vec<Handle<Instance>>,
    classes_ready: HashSet<ClassId>,
    args: Vec<String>,
    call_depth: usize,
    step: Option<step::Step>,
    rng: builtins::Random,
}

/// Runs a program. `step` stops before its statements, from the given line if there is one.
pub fn run(path: &Path, args: Vec<String>, step: Option<Option<usize>>) -> Result<()> {
    let path = path.to_path_buf();
    run_on_stack(args, move |vm| {
        let entry = vm.load(&path)?;
        if let Some(line) = step { vm.step = Some(step::Step::new(entry, &vm.modules[entry].program, line)?); }
        Ok(())
    })
}

pub(crate) fn compile_modules(
    path: &Path,
    render: fn(&[CompiledModule]) -> String,
) -> Result<String> {
    let path = path.to_path_buf();
    // Use the same stack and validation for the compiler and interpreter.
    on_stack(move || {
        let mut vm = Vm::default();
        let entry = vm.load(&path)?;
        vm.prepare()?;
        let root = vm.modules[entry].path.parent().unwrap_or(Path::new(".")).to_path_buf();
        let modules: Vec<_> = vm.modules.into_iter().map(|module| {
            CompiledModule { path: relative_path(&module.path, &root), source: module.source, dependencies: module.dependencies, program: module.program }
        }).collect();
        Ok(render(&modules))
    })
}

/// The way from `folder` to `path`. calldll in a compiled program starts there to find its DLL.
fn relative_path(path: &Path, folder: &Path) -> PathBuf {
    let same = path.components().zip(folder.components()).take_while(|(a, b)| a == b).count();
    // Another drive of Windows has no relative path.
    if same == 0 { return path.to_path_buf(); }
    folder.components().skip(same).map(|_| Component::ParentDir)
        .chain(path.components().skip(same)).collect()
}

#[allow(dead_code)]
pub(crate) fn run_compiled(
    args: Vec<String>,
    programs: fn() -> Vec<CompiledModule>,
) -> Result<()> {
    run_on_stack(args, move |vm| {
        for module in programs() {
            vm.register_module(module.path, module.source, module.dependencies, &[], module.program, Vec::new())?;
        }
        Ok(())
    })
}

fn on_stack<T: Send + 'static>(job: impl FnOnce() -> Result<T> + Send + 'static) -> Result<T> {
    // The interpreter walks expressions and function calls on the Rust stack.
    std::thread::Builder::new().name("lig".into()).stack_size(64 * 1024 * 1024)
        .spawn(job).map_err(|e| e.to_string())?
        .join().map_err(|_| "interpreter thread failed".to_string())?
}

fn run_on_stack(
    args: Vec<String>,
    load: impl FnOnce(&mut Vm) -> Result<()> + Send + 'static,
) -> Result<()> {
    terminal::enable_output();
    let result = on_stack(move || {
        let mut vm = Vm { args, ..Vm::default() };
        load(&mut vm)?;
        vm.prepare()?;
        for module in 0..vm.modules.len() {
            let mut frame = Frame { module, local: None, receiver: None, constructor: false, iteration: Vec::new() };
            vm.block(&mut frame, &vm.modules[module].program.body.clone())?;
        }
        vm.finalize()?;
        if let Some(step) = &vm.step { step.finish(); }
        Ok(())
    });
    terminal::restore_output();
    result
}

fn source_context(line: usize, raw: &str, span: Option<(usize, usize)>) -> String {
    let prefix = format!("(line {line}) ");
    let (start, end) = span.unwrap_or_else(|| {
        let start = raw.chars().take_while(|c| matches!(c, ' ' | '\t')).count();
        (start, raw.trim_end().chars().count().max(start))
    });
    let width = |c| if c == '\t' { 4 } else { builtins::character_width(c) };
    let spaces = prefix.len() + raw.chars().take(start).map(width).sum::<usize>();
    let carets = raw.chars().skip(start).take(end - start).map(width).sum::<usize>().max(1);
    let raw = raw.replace('\t', "    ");
    format!("{prefix}{raw}\n{}{}", " ".repeat(spaces), "^".repeat(carets))
}

fn diagnostic(path: &Path, source: &str, line: usize, reason: &str, span: Option<(usize, usize)>) -> String {
    match line.checked_sub(1).and_then(|index| source.lines().nth(index)) {
        Some(raw) => format!("{reason}\n{}\n({})", source_context(line, raw, span), path.display()),
        None => format!("{reason}\n(line {line})\n({})", path.display()),
    }
}

fn source_error(path: &Path, source: &str, reason: &str) -> String {
    if let Some((message, number)) = reason.rsplit_once(" (line ")
        && let Some(line) = number.strip_suffix(')').and_then(|number| number.parse().ok())
    {
        return diagnostic(path, source, line, message, None);
    }
    format!("{reason}\n({})", path.display())
}

fn has_source_context(error: &str) -> bool {
    error.lines().skip(1).any(|line| line.starts_with("(line "))
}

impl Vm {
    fn load(&mut self, path: &Path) -> Result<ModuleId> {
        let path = fs::canonicalize(path).map_err(|e| format!("cannot open {}: {e}", path.display()))?;
        if let Some(&i) = self.seen.get(&path) { return Ok(i); }
        if self.loading.contains(&path) { return Err(format!("import cycle through {}", path.display())); }
        let source = fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        let annotate = |error: String| source_error(&path, &source, &error);
        let lines = syntax::lex(&source).map_err(annotate)?;
        self.loading.push(path.clone());
        let mut imports = Vec::new();
        let mut import_lines = Vec::new();
        for (line, name) in syntax::imports(&lines).map_err(annotate)? {
            let dep = self.load(&path.parent().unwrap_or(Path::new(".")).join(name))
                .map_err(|e| {
                    if has_source_context(&e) {
                        format!("{e}\n({} import line {line})", path.display())
                    } else {
                        diagnostic(&path, &source, line, &e, None)
                    }
                })?;
            if !imports.contains(&dep) {
                imports.push(dep);
                import_lines.push(line);
            }
        }
        self.loading.pop();

        let mut ops = Ops::default();
        let mut all = Vec::new();
        for line in &lines {
            if let Some(op) = syntax::operator_header(line)
                .map_err(|error| annotate(syntax::on_line(error, line.number)))? {
                if line.indent != 0 { return Err(diagnostic(&path, &source, line.number, "operator must be at file scope", None)); }
                if all.iter().any(|(name, style, _)| name == &op.0 && style != &op.1) {
                    return Err(diagnostic(&path, &source, line.number, &format!("operator {:?} has more than one placement", op.0), None));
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
        let program = syntax::parse(&lines, &ops).map_err(|error| match error {
            syntax::ParseError::Message(message) => annotate(message),
            syntax::ParseError::ElseArguments { line, start, end } =>
                diagnostic(&path, &source, line, "expected a block after else", Some((start, end))),
        })?;
        let id = self.register_module(path.clone(), source, imports, &import_lines, program, all)?;
        self.seen.insert(path, id);
        Ok(id)
    }

    fn register_module(
        &mut self,
        path: PathBuf,
        source: String,
        imports: Vec<ModuleId>,
        import_lines: &[usize],
        mut program: Program,
        operators: Vec<(String, String, bool)>,
    ) -> Result<ModuleId> {
        self.names.prepare(&mut program);
        let mut exports = HashSet::new();
        let mut functions: Slots<Vec<Overload>> = Slots::default();
        let mut definitions = HashSet::new();
        for (f, export) in &program.functions {
            let slot = self.names.intern(&f.name);
            let overloads = functions.get_or_insert(slot, Vec::new);
            if let Some((previous, _)) = overloads.iter().find(|(candidate, _)| candidate.types == f.types) {
                let reason = format!("duplicate {} ({:?}) (lines {} and {})",
                    f.name, f.types, previous.line, f.line);
                if let Some(raw) = source.lines().nth(previous.line.saturating_sub(1)) {
                    let first = source_context(previous.line, raw, None);
                    return Err(diagnostic(&path, &source, f.line, &format!("{reason}\n{first}"), None));
                }
                return Err(diagnostic(&path, &source, f.line, &reason, None));
            }
            overloads.push((f.clone(), *export));
            definitions.insert(f.name.clone());
            if *export { exports.insert(f.name.clone()); }
        }
        for (class, export) in &program.classes {
            self.names.intern(&class.name);
            if !definitions.insert(class.name.clone()) {
                return Err(diagnostic(&path, &source, class.line, &format!("duplicate definition of {}", class.name), None));
            }
            if *export { exports.insert(class.name.clone()); }
        }
        for stmt in &program.body {
            if let Kind::Set(Expr::Name(name), _, _, true) = &stmt.kind { exports.insert(name.text.clone()); }
        }
        let mut imported_names = Slots::default();
        for (index, &dep) in imports.iter().enumerate() {
            for name in &self.modules[dep].exports {
                let slot = self.names.intern(name);
                if imported_names.get(slot).is_some() {
                    let reason = format!("{name} is exported by more than one imported file");
                    return Err(match import_lines.get(index) {
                        Some(&line) => diagnostic(&path, &source, line, &reason, None),
                        None => source_error(&path, &source, &reason),
                    });
                }
                imported_names.set(slot, dep);
            }
        }
        let i = self.modules.len();
        self.modules.push(Module {
            path, source, dependencies: imports, imported_names, exports, program,
            globals: Bindings::default(),
            operators, functions, special: HashMap::new(),
        });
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
                let args = args.iter().map(|e| self.literal(module, e)).collect::<Result<Vec<_>>>()
                    .map_err(|e| self.at(module, line, e))?;
                let value = self.literal(module, &value).and_then(Value::storable).map_err(|e| self.at(module, line, e))?;
                let slot = self.names.slot(&name).expect("registered function");
                let overloads = self.modules[module].overloads(slot);
                if !overloads.iter().any(|(f, _)| f.types.len() == args.len()
                    && f.types.iter().zip(&args).all(|(kind, value)| self.parameter_rank(module, kind, value).is_some()))
                {
                    return Err(self.at(module, line, format!("no matching function signature for {name}")));
                }
                let entries = self.modules[module].special.entry(slot).or_default();
                if entries.iter().any(|(key, _)| same_args(key, &args)) {
                    return Err(self.at(module, line, "duplicate one-value definition".into()));
                }
                entries.push((args, value));
            }
        }
        Ok(())
    }

    fn at(&self, module: ModuleId, line: usize, error: String) -> String {
        if has_source_context(&error) { return error; }
        // A compiled program names a file outside the folder of its main file without the folder.
        // Its main file has no folder, and a file on another drive has the full path.
        let compiled = self.modules.iter().any(|module| module.path.is_relative());
        let module = &self.modules[module];
        let outside = module.path.starts_with("..") || compiled && module.path.is_absolute();
        let path = if outside { module.path.file_name().map_or(&*module.path, Path::new) } else { &module.path };
        diagnostic(path, &module.source, line, &error, None)
    }

    fn check_variable_name(&self, module: ModuleId, name: &str) -> Result<()> {
        let module = &self.modules[module];
        if self.names.slot(name).is_some_and(|slot| !module.overloads(slot).is_empty())
            || module.program.classes.iter().any(|(class, _)| class.name == name)
            || syntax::is_type(name) || matches!(name, "vec" | "obj")
        {
            return Err(format!("{name:?} is reserved by another definition"));
        }
        Ok(())
    }

    fn check_function_names(&self, module: ModuleId, function: &Function) -> Result<()> {
        for kind in &function.types {
            if let Some(name) = syntax::object_type(kind) {
                if self.resolve_class(module, name).is_none() {
                    return Err(self.at(module, function.line, format!("unknown parameter object {name}")));
                }
            }
        }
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
                    self.check_variable_name(module, &name.text)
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

    fn resolve_class(&self, module: ModuleId, name: &str) -> Option<ClassId> {
        self.class_local(module, name, false).or_else(|| {
            let dependency = self.modules[module].imported_from(self.names.slot(name)?)?;
            self.class_local(dependency, name, true)
        })
    }

    fn parent(&self, id: ClassId) -> Result<Option<ClassId>> {
        let Some(name) = &self.class(id).parent else { return Ok(None); };
        self.resolve_class(id.0, name).map(Some).ok_or_else(|| format!("unknown parent object {name}"))
    }

    fn parameter_rank(&self, module: ModuleId, kind: &str, value: &Value) -> Option<usize> {
        if let Some(name) = syntax::object_type(kind) {
            let Value::Obj(instance) = value else { return None; };
            return self.inheritance_distance(instance.class, self.resolve_class(module, name)?);
        }
        (kind == value.kind()).then_some(0)
    }

    fn inheritance_distance(&self, mut class: ClassId, ancestor: ClassId) -> Option<usize> {
        let mut distance = 0;
        while class != ancestor {
            class = self.parent(class).ok().flatten()?;
            distance += 1;
        }
        Some(distance)
    }

    fn same_signature(&self, left_module: ModuleId, left: &Function, right_module: ModuleId, right: &Function) -> bool {
        left.types.len() == right.types.len() && left.types.iter().zip(&right.types).all(|(a, b)| {
            match (syntax::object_type(a), syntax::object_type(b)) {
                (Some(a), Some(b)) => self.resolve_class(left_module, a)
                    .is_some_and(|class| self.resolve_class(right_module, b) == Some(class)),
                (None, None) => a == b,
                _ => false,
            }
        })
    }

    fn select<'a>(
        &self, module: ModuleId, functions: impl Iterator<Item = &'a Rc<Function>>, args: &Entries,
    ) -> Result<Option<(Rc<Function>, Vec<Value>)>> {
        let mut candidates: Vec<(&Rc<Function>, Vec<Value>, Vec<usize>)> = Vec::new();
        for function in functions {
            let Some((values, ranks)) = self.bind(module, function, args) else { continue; };
            if candidates.iter().any(|(_, _, other)| dominates(other, &ranks)) { continue; }
            candidates.retain(|(_, _, other)| !dominates(&ranks, other));
            candidates.push((function, values, ranks));
        }
        if candidates.len() > 1 { return Err("ambiguous overload".into()); }
        Ok(candidates.pop().map(|(function, values, _)| (function.clone(), values)))
    }

    fn bind(&self, module: ModuleId, function: &Function, args: &Entries) -> Option<(Vec<Value>, Vec<usize>)> {
        if function.types.len() != args.len() { return None; }
        let mut values = vec![None; args.len()];
        let mut ranks = Vec::with_capacity(args.len());
        for (index, (name, value)) in args.iter().enumerate() {
            let slot = if let Some(name) = name { function.params.iter().position(|p| p == name)? } else { index };
            if values[slot].is_some() { return None; }
            ranks.push(self.parameter_rank(module, &function.types[slot], value)?);
            values[slot] = Some(value.clone());
        }
        Some((values.into_iter().collect::<Option<Vec<_>>>()?, ranks))
    }

    fn validate_class(&mut self, id: ClassId, pending: &mut HashSet<ClassId>) -> Result<()> {
        if self.classes_ready.contains(&id) { return Ok(()); }
        if !pending.insert(id) {
            let class = self.class(id);
            return Err(self.at(id.0, class.line, format!("inheritance cycle at {}", class.name)));
        }
        let class_line = self.class(id).line;
        let parent = self.parent(id).map_err(|error| self.at(id.0, class_line, error))?;
        if let Some(base) = parent { self.validate_class(base, pending)?; }
        let mut fields = self.fields(parent)?;
        let definition = self.class(id);
        for field in &definition.fields {
            if let Some(name) = syntax::object_type(&field.kind) {
                if self.resolve_class(id.0, name).is_none() { return Err(self.at(id.0, field.line, format!("unknown field object {name}"))); }
            }
            if fields.insert(field.name.clone(), (id, field.clone(), None)).is_some() {
                return Err(self.at(id.0, field.line, format!("duplicate field {} in {}", field.name, definition.name)));
            }
        }
        for (i, f) in definition.methods.iter().enumerate() {
            if f.params.iter().any(|p| fields.contains_key(p)) {
                return Err(self.at(id.0, f.line, format!("argument of {} conflicts with an object field", f.name)));
            }
            if definition.methods[..i].iter().any(|m| m.name == f.name && m.types == f.types) {
                return Err(self.at(id.0, f.line, format!("duplicate method {} in {}", f.name, definition.name)));
            }
            if f.name == definition.name || f.name.starts_with('~') { continue; }
            let mut base = parent;
            let mut inherited = false;
            while let Some(ancestor) = base {
                if self.class(ancestor).methods.iter().any(|m| m.name == f.name && self.same_signature(ancestor.0, m, id.0, f) &&
                    m.name != self.class(ancestor).name) {
                    inherited = true;
                    break;
                }
                base = self.parent(ancestor)?;
            }
            if inherited != f.override_ {
                return Err(self.at(id.0, f.line, format!("invalid @override for {} in {}", f.name, definition.name)));
            }
        }
        pending.remove(&id);
        self.classes_ready.insert(id);
        Ok(())
    }

    fn finalize(&mut self) -> Result<()> {
        // Run finalizers in reverse allocation order, then walk each object's inheritance chain.
        for instance in std::mem::take(&mut self.finalizers).into_iter().rev() {
            let mut class = Some(instance.class);
            while let Some(owner) = class {
                if let Some(f) = self.destructor(owner).cloned() {
                    self.invoke(owner.0, f, Vec::new(), Some((instance.clone(), owner)))?;
                }
                class = self.parent(owner)?;
            }
        }
        Ok(())
    }

    fn destructor(&self, class: ClassId) -> Option<&Rc<Function>> {
        let class = self.class(class);
        class.methods.iter().find(|f| f.name.strip_prefix('~') == Some(&class.name))
    }

    fn instance(&mut self, class: ClassId, fields: Fields) -> Result<Handle<Instance>> {
        let instance = Instance::create(class, fields);
        let mut owner = Some(class);
        while let Some(id) = owner {
            if self.destructor(id).is_some() {
                self.finalizers.push(instance.clone());
                break;
            }
            owner = self.parent(id)?;
        }
        Ok(instance)
    }

    fn fields(&self, mut class: Option<ClassId>) -> Result<Fields> {
        let mut result = HashMap::new();
        while let Some(id) = class {
            for field in &self.class(id).fields {
                result.insert(field.name.clone(), (id, field.clone(), None));
            }
            class = self.parent(id)?;
        }
        Ok(result)
    }

    // Adds the line of the expression to an error, unless it already names one.
    #[cold]
    fn at_expr(&self, module: ModuleId, line: Option<usize>, error: String) -> String {
        match line {
            Some(line) => self.at(module, line, error),
            None => error,
        }
    }

    fn literal(&self, module: ModuleId, expr: &Expr) -> Result<Value> {
        match expr {
            Expr::At(line, value) => self.literal(module, value).map_err(|error| self.at(module, *line, error)),
            Expr::Literal(t) => literal_token(t),
            Expr::Bool(b) => Ok(Value::Bool(*b)),
            Expr::Unary(op, value) if op.text == "-" || op.text == "+" => unary_number(&op.text, self.literal(module, value)?),
            Expr::Vec(items) => {
                let mut data = Vec::new();
                for (key, value) in items {
                    let (line, value) = value.located();
                    key.as_ref().map(|k| self.literal(module, k).and_then(as_key)).transpose()
                        .and_then(|name| insert_literal(&mut data, name, self.literal(module, value)?.materialize()))
                        .map_err(|error| self.at_expr(module, line, error))?;
                }
                Ok(Value::RawVec(Vector::create(data)))
            }
            Expr::Address(value) => self.literal(module, value)?.address(),
            _ => Err("one-value definitions require literals".into()),
        }
    }

    fn lookup_local(&self, module: ModuleId, name: &Symbol, exported_only: bool) -> Option<Value> {
        let m = &self.modules[module];
        m.globals.get(name.slot).cloned()
            .or_else(|| (!m.overloads(name.slot).is_empty()).then(|| Value::Call(Callable::Function(module, name.slot, exported_only))))
            .or_else(|| self.class_local(module, &name.text, exported_only).map(|id| Value::Call(Callable::Class(id))))
    }

    fn lookup(&self, frame: &Frame, name: &Symbol) -> Result<Value> {
        if let Some((_, value)) = frame.iteration.iter().rev().find(|(slot, _)| *slot == name.slot) {
            return Ok(value.clone());
        }
        if let Some(value) = frame.local.as_ref().and_then(|values| values.get(name.slot)) {
            return Ok(value.clone());
        }
        let text = &name.text;
        if let Some((instance, owner)) = &frame.receiver {
            if text == "super" {
                let parent = self.parent(*owner)?.ok_or("super has no parent")?;
                return Ok(Value::Call(Callable::Parent(instance.clone(), parent)));
            }
            if instance.fields().contains_key(text) { return self.read_field(frame, instance, text); }
            if self.has_method(frame, instance.class, text)? {
                return Ok(Value::Call(Callable::Method(instance.clone(), instance.class, text.clone())));
            }
        }
        if let Some(value) = self.lookup_local(frame.module, name, false) { return Ok(value); }
        if let Some(dep) = self.modules[frame.module].imported_from(name.slot) {
            if let Some(value) = self.lookup_local(dep, name, true) { return Ok(value); }
        }
        if name.builtin { return Ok(Value::Call(Callable::Builtin(text.clone()))); }
        Err(format!("{text:?} is not defined{}", syntax::spacing_hint(text, true)))
    }

    fn has_method(&self, frame: &Frame, mut class: ClassId, name: &str) -> Result<bool> {
        loop {
            let private = frame.receiver.as_ref().is_some_and(|(_, owner)| *owner == class);
            if self.class(class).methods_named(name).any(|m| m.public || private) { return Ok(true); }
            let Some(parent) = self.parent(class)? else { return Ok(false); };
            class = parent;
        }
    }

    fn find_method(&self, mut class: ClassId, name: &str, args: &Entries) -> Result<Option<(ClassId, Rc<Function>, Vec<Value>)>> {
        loop {
            if let Some((f, values)) = self.select(class.0, self.class(class).methods_named(name), args)? {
                return Ok(Some((class, f, values)));
            }
            let Some(parent) = self.parent(class)? else { return Ok(None); };
            class = parent;
        }
    }

    fn field_access(&self, frame: &Frame, instance: &Instance, name: &str) -> Result<()> {
        let fields = instance.fields();
        let (owner, field, _) = fields.get(name).ok_or_else(|| format!("unknown field {name}"))?;
        if field.public || frame.receiver.as_ref().is_some_and(|(_, caller)| caller == owner) { Ok(()) }
        else { Err(format!("field {name} is private")) }
    }

    fn read_field(&self, frame: &Frame, instance: &Instance, name: &str) -> Result<Value> {
        self.field_access(frame, instance, name)?;
        instance.fields()[name].2.clone().ok_or_else(|| format!("field {name} is uninitialized"))
    }

    fn block(&mut self, frame: &mut Frame, body: &[Stmt]) -> Result<Flow> {
        for stmt in body {
            if self.step.is_some() { self.pause(frame, stmt.line).map_err(|e| self.at(frame.module, stmt.line, e))?; }
            let flow = self.statement(frame, stmt).map_err(|e| self.at(frame.module, stmt.line, e))?;
            if !matches!(flow, Flow::Done) { return Ok(flow); }
        }
        Ok(Flow::Done)
    }

    fn statement(&mut self, frame: &mut Frame, stmt: &Stmt) -> Result<Flow> {
        match &stmt.kind {
            Kind::Set(target, op, expression, _) => {
                let location = self.location(frame, target)?;
                let old = if op == "=" { None } else { Some(self.read_location(frame, &location)?) };
                let value = self.value(frame, expression)?;
                let value = if let Some(old) = old {
                    let op = &op[..1];
                    self.binary(frame, op, self.names.slot(op), old, value)?
                } else { value };
                self.assign(frame, location, value.storable()?)?;
            }
            Kind::Expression(expr) => {
                // Only a call written as a statement may produce no value.
                let (line, expr) = expr.located();
                self.eval(frame, expr).map_err(|error| self.at_expr(frame.module, line, error))?;
            }
            Kind::Return(expr) => {
                let value = if let Some(expr) = expr { self.value(frame, expr)? } else { Value::Void };
                if frame.local.is_none() { return Err("return outside a function".into()); }
                return Ok(Flow::Return(value.storable()?));
            }
            Kind::If(condition, yes, no) => {
                let body = if self.value(frame, condition)?.boolean()? { yes } else { no };
                return self.block(frame, body);
            }
            Kind::Loop(condition, body) => {
                while self.value(frame, condition)?.boolean()? {
                    match self.block(frame, body)? {
                        Flow::Break => break,
                        Flow::Return(value) => return Ok(Flow::Return(value)),
                        Flow::Done | Flow::Next => {}
                    }
                }
            }
            Kind::Break => return Ok(Flow::Break),
            Kind::Next => return Ok(Flow::Next),
            Kind::For(name, expression, body) => {
                if let Expr::Vec(items) = expression {
                    if let [(None, range)] = items.as_slice()
                        && let (line, Expr::Range(first, last)) = range.located()
                    {
                        let (first, last) = self.bounds(frame, first, last)
                            .and_then(|(first, last)| range_len(first, last).map(|_| (first, last)))
                            .map_err(|error| self.at_expr(frame.module, line, error))?;
                        return self.for_values(frame, name.slot, body, (first..=last).map(Value::Int));
                    }
                }
                let values: Vec<Value> = match self.value(frame, expression)?.materialize() {
                    Value::Vec(vector) => vector.entries().iter().map(|(_, value)| value.clone()).collect(),
                    Value::Str(s) => s.chars().map(|ch| Value::string(ch.to_string())).collect(),
                    _ => return Err("for needs a vec or str".into()),
                };
                return self.for_values(frame, name.slot, body, values);
            }
        }
        Ok(Flow::Done)
    }

    fn for_values(
        &mut self,
        frame: &mut Frame,
        slot: usize,
        body: &[Stmt],
        values: impl IntoIterator<Item = Value>,
    ) -> Result<Flow> {
        for value in values {
            frame.iteration.push((slot, value));
            let result = self.block(frame, body);
            frame.iteration.pop();
            match result? {
                Flow::Break => break,
                Flow::Return(value) => return Ok(Flow::Return(value)),
                Flow::Done | Flow::Next => {}
            }
        }
        Ok(Flow::Done)
    }

    fn location<'a>(&mut self, frame: &mut Frame, target: &'a Expr) -> Result<Location<'a>> {
        match target {
            Expr::Name(name) => {
                if let Some((instance, _)) = &frame.receiver {
                    if instance.fields().contains_key(&name.text) {
                        return Ok(Location::Field(instance.clone(), name.text.clone()));
                    }
                }
                Ok(Location::Name(name))
            }
            Expr::Get(base, index) => {
                let Value::Vec(vector) = self.value(frame, base)?.materialize() else { return Err("element assignment needs a vec".into()); };
                Ok(Location::Element(vector, Index::from(self.value(frame, index)?)?))
            }
            Expr::Field(base, name) => {
                let Value::Obj(instance) = self.value(frame, base)?.materialize() else { return Err("field assignment needs an obj".into()); };
                Ok(Location::Field(instance, name.clone()))
            }
            _ => Err("invalid assignment target".into()),
        }
    }

    fn read_location(&self, frame: &Frame, location: &Location<'_>) -> Result<Value> {
        match location {
            Location::Name(name) => self.lookup(frame, name),
            Location::Field(instance, name) => self.read_field(frame, instance, name),
            Location::Element(vector, index) => element(&vector.entries(), index).cloned(),
        }
    }

    fn assign(&mut self, frame: &mut Frame, location: Location<'_>, value: Value) -> Result<()> {
        match location {
            Location::Name(name) => {
                if frame.iteration.iter().any(|(slot, _)| *slot == name.slot) {
                    return Err(format!("iteration variable {} is read-only", name.text));
                }
                let bindings = frame.local.as_ref().unwrap_or(&self.modules[frame.module].globals);
                if bindings.get(name.slot).is_none() {
                    self.check_variable_name(frame.module, &name.text)?;
                }
                if name.builtin { return Err(format!("{:?} is reserved by a built-in function", name.text)); }
                frame.local.as_mut().unwrap_or(&mut self.modules[frame.module].globals).set(name.slot, value);
            }
            Location::Field(instance, name) => {
                self.field_access(frame, &instance, &name)?;
                {
                    let fields = instance.fields();
                    let (owner, field, _) = &fields[&name];
                    if self.parameter_rank(owner.0, &field.kind, &value).is_none() { return Err(format!("field {name} expects {}", field.kind)); }
                }
                instance.set_field(&name, value);
            }
            Location::Element(vector, Index::Offset(index)) => {
                let mut items = vector.entries_mut();
                let index = normalize_index(index, items.len())?;
                items[index].1 = value;
            }
            Location::Element(vector, Index::Key(name)) => {
                let mut items = vector.entries_mut();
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

    fn eval_entries(&mut self, frame: &mut Frame, items: &[(Option<Expr>, Expr)], literal: bool) -> Result<Entries> {
        let mut data = Vec::new();
        for (key, expr) in items {
            let (line, expr) = expr.located();
            self.eval_entry(frame, &mut data, key.as_ref(), expr, literal)
                .map_err(|error| self.at_expr(frame.module, line, error))?;
        }
        Ok(data)
    }

    #[inline]
    fn eval_entry(&mut self, frame: &mut Frame, data: &mut Entries, key: Option<&Expr>, expr: &Expr, literal: bool) -> Result<()> {
        let name = key.map(|k| self.value(frame, k).and_then(as_key)).transpose()?;
        match (name, expr) {
            (None, Expr::Range(first, last)) => {
                let (first, last) = self.bounds(frame, first, last)?;
                let count = range_len(first, last)?;
                data.try_reserve(count).map_err(|_| "range is too large")?;
                data.extend((first..=last).map(|n| (None, Value::Int(n))));
            }
            (None, Expr::Expand(expr)) => {
                let entries = match self.value(frame, expr)?.materialize() {
                    Value::Vec(vector) => vector.entries().clone(),
                    Value::Str(s) => s.chars().map(|c| (None, Value::string(c.to_string()))).collect(),
                    _ => return Err("expansion needs a vec or str".into()),
                };
                for (key, value) in entries { insert_literal(data, key, value)?; }
            }
            (name, expr) => {
                let value = self.value(frame, expr)?;
                insert_literal(data, name, if literal { value.materialize() } else { value })?;
            }
        }
        Ok(())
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
            Expr::At(line, expr) => self.value(frame, expr).map_err(|error| self.at(frame.module, *line, error)),
            Expr::Name(name) => self.lookup(frame, name),
            Expr::Vec(items) => {
                let data = self.eval_entries(frame, items, true)?;
                Ok(Value::RawVec(Vector::create(data)))
            }
            Expr::Address(inner) => self.value(frame, inner)?.address(),
            Expr::Range(..) | Expr::Expand(..) => Err("range or expansion is not allowed here".into()),
            Expr::Get(base, index) => {
                let base = self.value(frame, base)?.materialize();
                if let Expr::Range(first, last) = index.as_ref() {
                    let (first, last) = self.bounds(frame, first, last)?;
                    return match base {
                        Value::Vec(vector) => {
                            let entries = vector.entries();
                            let entries = entries[slice_range(first, last, entries.len())?].to_vec();
                            Ok(Value::RawVec(Vector::create(entries)))
                        }
                        Value::Str(s) => {
                            let range = slice_range(first, last, s.chars().count())?;
                            Ok(Value::string(s.chars().skip(range.start).take(range.len()).collect()))
                        }
                        _ => Err("a slice needs a vec or str".into()),
                    };
                }
                let index = Index::from(self.value(frame, index)?)?;
                match (base, index) {
                    (Value::Vec(vector), index) => element(&vector.entries(), &index).cloned(),
                    (Value::Str(s), Index::Offset(index)) => {
                        let offset = normalize_index(index, s.chars().count())?;
                        Ok(Value::string(s.chars().nth(offset).ok_or("index out of range")?.to_string()))
                    }
                    _ => Err("index does not apply to this value".into()),
                }
            }
            Expr::Field(base, name) => {
                match self.value(frame, base)?.materialize() {
                    Value::Obj(id) if id.fields().contains_key(name) => self.read_field(frame, &id, name),
                    Value::Obj(id) if self.has_method(frame, id.class, name)? =>
                        Ok(Value::Call(Callable::Method(id.clone(), id.class, name.clone()))),
                    Value::Call(Callable::Parent(id, parent)) if self.has_method(frame, parent, name)? =>
                        Ok(Value::Call(Callable::Method(id, parent, name.clone()))),
                    _ => Err(format!("unknown member {name}")),
                }
            }
            Expr::Call(target, args) => {
                let target = match self.parent_constructor(frame, target)? {
                    Some(constructor) => constructor,
                    None => self.value(frame, target)?,
                };
                let args = self.eval_entries(frame, args, false)?;
                self.call(frame, target, args)
            }
            Expr::Unary(op, operand) => {
                let value = self.value(frame, operand)?;
                match op.text.as_str() {
                    "not" => Ok(Value::Bool(!value.boolean()?)),
                    "+" | "-" if value.numeric().is_some() => unary_number(&op.text, value),
                    _ => self.custom(frame, &op.text, Some(op.slot), vec![value]),
                }
            }
            Expr::Binary(op, a, b) => {
                let left = self.value(frame, a)?;
                if op.text == "and" || op.text == "or" {
                    let truth = left.boolean()?;
                    if truth == (op.text == "or") { return Ok(Value::Bool(truth)); }
                    return Ok(Value::Bool(self.value(frame, b)?.boolean()?));
                }
                let right = self.value(frame, b)?;
                self.binary(frame, &op.text, Some(op.slot), left, right)
            }
            Expr::Compare(first, tests) => {
                let mut left = self.value(frame, first)?;
                for (op, expr) in tests {
                    let (line, expr) = expr.located();
                    let right = self.value(frame, expr).map_err(|error| self.at_expr(frame.module, line, error))?;
                    let holds = self.binary(frame, &op.text, Some(op.slot), left, right.clone()).and_then(Value::boolean)
                        .map_err(|error| self.at_expr(frame.module, line, error))?;
                    if !holds { return Ok(Value::Bool(false)); }
                    left = right;
                }
                Ok(Value::Bool(true))
            }
        }
    }

    fn custom(&mut self, frame: &Frame, name: &str, slot: Option<usize>, args: Vec<Value>) -> Result<Value> {
        let module = frame.module;
        let entries: Entries = args.into_iter().map(|value| (None, value)).collect();
        let mut defined = Vec::new();
        if let Some(slot) = slot {
            let sources = std::iter::once((module, false))
                .chain(self.modules[module].imported_from(slot).map(|dep| (dep, true)));
            for (source, exported_only) in sources {
                let functions = self.modules[source].overloads(slot).iter()
                    .filter(|(_, export)| !exported_only || *export).map(|(f, _)| f);
                if let Some((f, values)) = self.select(source, functions.clone(), &entries)? {
                    return self.invoke(source, f, values, None);
                }
                defined.extend(functions.map(|f| signature("", f)));
            }
        }
        Err(self.operand_error(name, &entries, &defined))
    }

    fn describe(&self, value: &Value) -> String {
        match value {
            Value::Obj(instance) => format!("*{}", self.class(instance.class).name),
            Value::RawObj(instance) => self.class(instance.class).name.clone(),
            Value::RawVec(_) => "vec".into(),
            _ => value.kind().into(),
        }
    }

    fn operand_error(&self, name: &str, operands: &Entries, defined: &[String]) -> String {
        let kinds = operands.iter().map(|(_, value)| self.describe(value)).collect::<Vec<_>>();
        let mut reason = format!("{name:?} does not accept {}", kinds.join(" and "));
        if name == "+" && (kinds == ["str", "num"] || kinds == ["num", "str"]) {
            reason.push_str("; use tostr to convert the num to str");
        }
        reason + &definitions(defined)
    }

    fn call_error(&self, kind: &str, name: &str, args: &Entries, defined: &[String]) -> String {
        let args = args.iter().map(|(key, value)| {
            let value = self.describe(value);
            key.as_ref().map_or(value.clone(), |key| format!("{key:?}: {value}"))
        }).collect::<Vec<_>>().join(", ");
        format!("no matching {kind} {name}({args}){}", definitions(defined))
    }

    fn binary(&mut self, frame: &Frame, name: &str, slot: Option<usize>, left: Value, right: Value) -> Result<Value> {
        if name == "==" || name == "!=" {
            return Ok(Value::Bool(equal(&left, &right) == (name == "==")));
        }
        if matches!((&left, &right), (Value::Int(_) | Value::Real(_), Value::Int(_) | Value::Real(_))) {
            if let Some(value) = numeric_binary(name, &left, &right) { return value; }
        }
        match (name, &left, &right) {
            ("+", Value::Str(a), Value::Str(b)) => return Ok(Value::string(format!("{a}{b}"))),
            ("<" | ">" | "<=" | ">=", Value::Str(a), Value::Str(b)) => return Ok(Value::Bool(compare(name, a.cmp(b)))),
            ("*", Value::Str(s), Value::Int(n)) => {
                let count = usize::try_from(*n).map_err(|_| "invalid repetition count")?;
                let length = s.len().checked_mul(count).ok_or("result too large")?;
                let mut value = String::new();
                value.try_reserve(length).map_err(|_| "result too large")?;
                if !s.is_empty() {
                    for _ in 0..count { value.push_str(s); }
                }
                return Ok(Value::string(value));
            }
            _ => {}
        }
        self.custom(frame, name, slot, vec![left, right])
    }

    // Recognizes super.Parent as a call target written inside a constructor.
    fn parent_constructor(&mut self, frame: &mut Frame, target: &Expr) -> Result<Option<Value>> {
        let (_, Expr::Field(base, name)) = target.located() else { return Ok(None) };
        if !frame.constructor || !matches!(base.located().1, Expr::Name(base) if base.text == "super") { return Ok(None); }
        let Some((receiver, owner)) = frame.receiver.clone() else { return Ok(None) };
        let Some(parent) = self.parent(owner)? else { return Ok(None) };
        let own = Value::Call(Callable::Parent(receiver.clone(), parent));
        if self.class(parent).name != *name || !equal(&self.value(frame, base)?, &own) { return Ok(None); }
        Ok(Some(Value::Call(Callable::Constructor(receiver, parent))))
    }

    fn call(&mut self, frame: &Frame, target: Value, args: Entries) -> Result<Value> {
        let Value::Call(target) = target else { return Err("value is not callable".into()); };
        let mut named = false;
        for (name, _) in &args {
            if name.is_some() { named = true; }
            else if named { return Err("positional arguments must precede named arguments".into()); }
        }
        match target {
            Callable::Builtin(name) => {
                let mut args = args;
                for (_, value) in &mut args { *value = std::mem::replace(value, Value::Void).materialize(); }
                let value = self.builtin(frame, &name, args)?;
                if matches!(name.as_str(), "min" | "max") { Ok(value) } else { Ok(value.raw()) }
            },
            Callable::Function(module, slot, exported_only) => {
                let imported = if exported_only { None } else { self.modules[module].imported_from(slot) };
                let sources = std::iter::once((module, exported_only)).chain(imported.map(|dep| (dep, true)));
                let mut defined = Vec::new();
                for (source, exported_only) in sources {
                    let functions = self.modules[source].overloads(slot).iter()
                        .filter(|(_, export)| !exported_only || *export).map(|(f, _)| f);
                    if let Some((f, values)) = self.select(source, functions.clone(), &args)? {
                        if !named {
                            if let Some(value) = self.modules[source].special.get(&slot)
                                .and_then(|defs| defs.iter().find(|(key, _)| same_args(key, &values)).map(|(_, v)| v.clone())) {
                                return Ok(value);
                            }
                        }
                        return self.invoke(source, f, values, None);
                    }
                    defined.extend(functions.map(|f| signature(&f.name, f)));
                }
                Err(self.call_error("function", self.names.text(slot), &args, &defined))
            }
            Callable::Class(class) => {
                let constructor = self.constructor(class, &args)?;
                let instance = self.instance(class, self.fields(Some(class))?)?;
                if let Some((owner, f, values)) = constructor {
                    self.invoke(owner.0, f, values, Some((instance.clone(), owner)))?;
                }
                Ok(Value::RawObj(instance))
            }
            Callable::Constructor(instance, class) => {
                if let Some((owner, f, values)) = self.constructor(class, &args)? {
                    self.invoke(owner.0, f, values, Some((instance, owner)))?;
                }
                Ok(Value::Void)
            }
            Callable::Method(instance, start, name) => {
                let (owner, f, values) = self.find_method(start, &name, &args)?.ok_or_else(|| {
                    let caller = frame.receiver.as_ref().map(|(_, caller)| *caller);
                    let defined = self.callable_methods(start, &name, caller);
                    self.call_error("method", &name, &args, &defined)
                })?;
                if !f.public && !frame.receiver.as_ref().is_some_and(|(_, caller)| *caller == owner) {
                    return Err(format!("method {name} is private"));
                }
                self.invoke(owner.0, f, values, Some((instance, owner)))
            }
            Callable::Parent(..) => Err("super must name a method".into()),
        }
    }

    // A class without its own matching constructor inherits one from its ancestors.
    fn constructor(&self, class: ClassId, args: &Entries) -> Result<Option<(ClassId, Rc<Function>, Vec<Value>)>> {
        let mut id = Some(class);
        let mut has_constructor = false;
        while let Some(owner) = id {
            let definition = self.class(owner);
            let mut methods = definition.constructors().peekable();
            has_constructor |= methods.peek().is_some();
            if let Some((f, values)) = self.select(owner.0, methods, args)? {
                return Ok(Some((owner, f, values)));
            }
            id = self.parent(owner)?;
        }
        if has_constructor || !args.is_empty() {
            let defined = self.ancestry(class).flat_map(|(_, class)| class.constructors())
                .map(|f| signature(&f.name, f)).collect::<Vec<_>>();
            return Err(self.call_error("constructor", &self.class(class).name, args, &defined));
        }
        Ok(None)
    }

    fn ancestry(&self, class: ClassId) -> impl Iterator<Item = (ClassId, &Class)> {
        std::iter::successors(Some(class), |id| self.parent(*id).ok().flatten()).map(|id| (id, self.class(id)))
    }

    // Lists the methods that this caller can use, for an error message.
    // A call selects the nearest class that accepts the arguments before it checks access,
    // so an inaccessible method also hides the ancestors' methods whose arguments it accepts.
    fn callable_methods(&self, class: ClassId, name: &str, caller: Option<ClassId>) -> Vec<String> {
        let mut defined = Vec::new();
        let mut inaccessible: Vec<(ModuleId, &Function)> = Vec::new();
        for (owner, class) in self.ancestry(class) {
            let (usable, private): (Vec<_>, Vec<_>) = class.methods_named(name).partition(|f| f.public || caller == Some(owner));
            defined.extend(usable.into_iter()
                .filter(|f| !inaccessible.iter().any(|(module, other)| self.accepts_all(*module, other, owner.0, f)))
                .map(|f| signature(&f.name, f)));
            inaccessible.extend(private.into_iter().map(|f| (owner.0, &**f)));
        }
        defined
    }

    // Tells whether a function accepts all the positional arguments that another one accepts.
    fn accepts_all(&self, module: ModuleId, function: &Function, other_module: ModuleId, other: &Function) -> bool {
        function.types.len() == other.types.len() && function.types.iter().zip(&other.types).all(|(kind, narrower)| {
            match (syntax::object_type(kind), syntax::object_type(narrower)) {
                (Some(kind), Some(narrower)) => match (self.resolve_class(module, kind), self.resolve_class(other_module, narrower)) {
                    (Some(expected), Some(class)) => self.inheritance_distance(class, expected).is_some(),
                    _ => false,
                },
                (None, None) => kind == narrower,
                _ => false,
            }
        })
    }

    fn invoke(&mut self, module: ModuleId, function: Rc<Function>, args: Vec<Value>, receiver: Option<(Handle<Instance>, ClassId)>) -> Result<Value> {
        if self.call_depth == 2048 { return Err("call depth limit exceeded".into()); }
        let mut locals = Bindings::default();
        for (&slot, value) in function.param_slots.iter().zip(args) { locals.set(slot, value); }
        let constructor = receiver.as_ref().is_some_and(|(_, owner)| self.class(*owner).name == function.name);
        let mut frame = Frame { module, local: Some(locals), receiver, constructor, iteration: Vec::new() };
        self.call_depth += 1;
        if let Some(step) = &mut self.step { step.enter(self.call_depth); }
        let result = self.block(&mut frame, &function.body);
        self.call_depth -= 1;
        match result? {
            Flow::Return(value) => Ok(value),
            // The parser rejects break and next outside a loop.
            Flow::Done | Flow::Break | Flow::Next => Ok(Value::Void),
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
            Value::Str(value) => value.to_string(),
            Value::Vec(vector) => {
                if !active.insert(vector.address()) { return "[…]".into(); }
                let elements = vector.entries().iter().map(|(key, element)| {
                    let text = self.render(element, active, true);
                    key.as_ref().map_or(text.clone(), |key| format!("{key:?}: {text}"))
                }).collect::<Vec<_>>().join(", ");
                active.remove(&vector.address());
                format!("[{elements}]")
            }
            Value::RawVec(vector) => self.display(&Value::Vec(vector.clone())),
            Value::RawObj(instance) | Value::Obj(instance) => format!("<{}>", self.class(instance.class).name),
            Value::Call(Callable::Builtin(name) | Callable::Method(_, _, name)) => format!("<function {name}>"),
            Value::Call(Callable::Function(_, slot, _)) => format!("<function {}>", self.names.text(*slot)),
            Value::Call(Callable::Constructor(_, id)) => format!("<function {}>", self.class(*id).name),
            Value::Call(Callable::Class(id)) => format!("<object {}>", self.class(*id).name),
            Value::Call(Callable::Parent(..)) => "<super>".into(),
            Value::Void => String::new(),
        }
    }

    fn io_result(&self, result: io::Result<Value>) -> Value {
        let items = match result {
            Ok(value) => vec![(Some("ok".into()), Value::Bool(true)), (Some("value".into()), value)],
            Err(err) => vec![(Some("ok".into()), Value::Bool(false)), (Some("reason".into()), Value::string(builtins::io_reason(&err)))],
        };
        Value::vector(items)
    }

    fn basic_builtin(&mut self, name: &str, args: Vec<Value>) -> Result<Value> {
        match (name, args.as_slice()) {
            ("print" | "put" | "warn", [value]) => {
                let text = self.display(value);
                if let Some(step) = &mut self.step { step.wrote(name == "put" && !text.is_empty() && !text.ends_with('\n')); }
                if name == "warn" {
                    writeln!(io::stderr().lock(), "{text}").map_err(|e| e.to_string())?;
                } else {
                    let mut out = io::stdout().lock();
                    if name == "print" { writeln!(out, "{text}") } else { write!(out, "{text}") }
                        .and_then(|_| out.flush()).map_err(|e| e.to_string())?;
                }
                Ok(Value::Void)
            }
            ("count", [Value::Vec(vector)]) => Ok(Value::Int(vector.entries().len() as i64)),
            ("count", [Value::Str(s)]) => Ok(Value::Int(s.chars().count() as i64)),
            ("veccopy", [Value::Vec(vector)]) => Ok(Value::vector(vector.entries().clone())),
            ("veckeys", [Value::Vec(vector)]) => {
                let keys = vector.entries().iter().filter_map(|(key, _)| key.as_deref())
                    .map(|key| (None, Value::Str(key.into()))).collect();
                Ok(Value::vector(keys))
            }
            ("haskey", [Value::Vec(vector), Value::Str(name)]) =>
                Ok(Value::Bool(vector.entries().iter().any(|(key, _)| key.as_deref() == Some(name)))),
            ("objcopy", [Value::Obj(original)]) => {
                let fields = original.fields().clone();
                self.instance(original.class, fields).map(Value::Obj)
            }
            ("args", []) => {
                let items = self.args.iter().map(|s| (None, Value::string(s.clone()))).collect();
                Ok(Value::vector(items))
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
                if let Some(step) = &self.step { step.finish(); }
                terminal::restore_output();
                std::process::exit(status.into());
            }
            _ => Err(format!("invalid arguments to {name}")),
        }
    }
}

const BUILTINS: &[&str] = &[
    "print", "put", "warn", "tostr", "cantostr", "tonum", "cantonum", "count", "args",
    "input", "readkey", "readfile", "writefile", "appendfile", "veccopy", "veckeys", "haskey", "objcopy", "floor", "ceil",
    "round", "abs", "sqrt", "exit", "readlines", "exists", "contains", "find", "replace",
    "split", "join", "upper", "lower", "trim", "startswith", "endswith", "pad", "min",
    "max", "sum", "sort", "reverse", "random", "randint", "seed", "set", "append",
    "exp", "log", "dot", "matvec", "calldll",
    "lig_compiler_scalar", "lig_compiler_path", "lig_compiler_source",
];

fn literal_token(token: &Token) -> Result<Value> {
    match token {
        Token::Int(n) => Ok(Value::Int(*n)),
        Token::Real(n) => Ok(Value::Real(*n)),
        Token::Str(s) => Ok(Value::string(s.clone())),
        Token::Word(_) | Token::MinimumMagnitude => Err("expected a literal".into()),
    }
}

fn as_key(value: Value) -> Result<String> {
    match value { Value::Str(s) => Ok(s.to_string()), _ => Err("a vector key must be str".into()) }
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

fn range_len(first: i64, last: i64) -> Result<usize> {
    let count = (i128::from(last) - i128::from(first) + 1).max(0);
    usize::try_from(count).ok().filter(|n| *n <= 10_000_000)
        .ok_or_else(|| "range is too large".into())
}

fn normalize_index(index: i64, length: usize) -> Result<usize> {
    usize::try_from(normalized(index, length)).ok().filter(|i| *i < length)
        .ok_or_else(|| "index out of range".into())
}

fn slice_range(first: i64, last: i64, length: usize) -> Result<std::ops::Range<usize>> {
    if normalized(first, length) > normalized(last, length) { return Ok(0..0); }
    Ok(normalize_index(first, length)?..normalize_index(last, length)? + 1)
}

fn dominates(left: &[usize], right: &[usize]) -> bool {
    left.iter().zip(right).all(|(a, b)| a <= b)
        && left.iter().zip(right).any(|(a, b)| a < b)
}

fn same_args(a: &[Value], b: &[Value]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(a, b)| equal(a, b))
}

fn equal(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Int(_) | Value::Real(_), Value::Int(_) | Value::Real(_)) => number_cmp(a, b) == Ordering::Equal,
        (Value::Str(a), Value::Str(b)) => a == b,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Vec(a) | Value::RawVec(a), Value::Vec(b) | Value::RawVec(b)) => a == b,
        (Value::Obj(a) | Value::RawObj(a), Value::Obj(b) | Value::RawObj(b)) => a == b,
        // An exported view restricts which overloads can be called, but refers
        // to the same function as a value obtained inside the defining module.
        (Value::Call(Callable::Function(a_module, a_name, _)), Value::Call(Callable::Function(b_module, b_name, _))) => {
            a_module == b_module && a_name == b_name
        }
        (Value::Call(a), Value::Call(b)) => a == b,
        _ => false,
    }
}

#[cfg(test)]
mod value_tests {
    use super::*;

    #[test]
    fn string_clones_share_storage_and_equality_compares_content() {
        let original = Value::string(String::from("taro"));
        let shared = original.clone();
        let separate = Value::string(String::from("taro"));
        let (Value::Str(original_text), Value::Str(shared_text), Value::Str(separate_text)) =
            (&original, &shared, &separate) else { panic!("expected string values"); };
        assert!(Rc::ptr_eq(original_text, shared_text));
        assert!(!Rc::ptr_eq(original_text, separate_text));
        assert!(equal(&original, &separate));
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

fn signature(name: &str, function: &Function) -> String {
    format!("{name}({})", function.types.join(", "))
}

fn definitions(defined: &[String]) -> String {
    // An override or a local definition can repeat an earlier signature.
    let mut unique: Vec<&str> = Vec::new();
    for signature in defined {
        if !unique.contains(&signature.as_str()) { unique.push(signature); }
    }
    if unique.is_empty() { String::new() } else { format!("; defined: {}", unique.join(", ")) }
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
