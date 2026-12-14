use super::*;

#[derive(Default)]
pub(super) struct Names {
    slots: HashMap<String, usize>,
    texts: Vec<String>,
}

impl Names {
    pub(super) fn slot(&self, name: &str) -> Option<usize> { self.slots.get(name).copied() }

    pub(super) fn text(&self, slot: usize) -> &str { &self.texts[slot] }

    pub(super) fn prepare(&mut self, program: &mut Program) {
        self.block(&mut program.body);
        for (function, _) in &mut program.functions { self.function(Rc::make_mut(function)); }
        for (class, _) in &mut program.classes {
            for method in &mut class.methods { self.function(Rc::make_mut(method)); }
        }
        for (_, args, value, _) in &mut program.special {
            for arg in args { self.expression(arg); }
            self.expression(value);
        }
    }

    pub(super) fn intern(&mut self, name: &str) -> usize {
        if let Some(slot) = self.slot(name) { return slot; }
        let slot = self.texts.len();
        self.texts.push(name.into());
        self.slots.insert(name.into(), slot);
        slot
    }

    fn symbol(&mut self, name: &mut Symbol) {
        name.slot = self.intern(&name.text);
        name.builtin = BUILTINS.contains(&name.text.as_str());
    }

    fn function(&mut self, function: &mut Function) {
        function.param_slots = function.params.iter().map(|name| self.intern(name)).collect();
        self.block(&mut function.body);
    }

    fn block(&mut self, statements: &mut [Stmt]) {
        for statement in statements {
            match &mut statement.kind {
                Kind::Set(target, op, value, _) => {
                    self.expression(target);
                    if let Some(op) = op.strip_suffix('=').filter(|op| !op.is_empty()) { self.intern(op); }
                    self.expression(value);
                }
                Kind::Expression(expr) | Kind::Return(Some(expr)) => self.expression(expr),
                Kind::If(cond, yes, no) => { self.expression(cond); self.block(yes); self.block(no); }
                Kind::Loop(cond, body) => { self.expression(cond); self.block(body); }
                Kind::For(name, values, body) => { self.symbol(name); self.expression(values); self.block(body); }
                Kind::DotLoop(dot) => {
                    self.symbol(&mut dot.target);
                    if let Some(name) = &mut dot.intermediate { self.symbol(name); }
                    self.symbol(&mut dot.left);
                    self.symbol(&mut dot.right);
                    if let syntax::DotBound::LeftLength(count) = &mut dot.bound { self.symbol(count); }
                    self.block(std::slice::from_mut(dot.fallback.as_mut()));
                }
                Kind::Return(None) => {}
            }
        }
    }

    fn expression(&mut self, expr: &mut Expr) {
        match expr {
            Expr::Name(name) => self.symbol(name),
            Expr::Vec(items) => self.entries(items),
            Expr::Get(a, b) | Expr::Range(a, b) => { self.expression(a); self.expression(b); }
            Expr::Field(base, _) | Expr::Expand(base) => self.expression(base),
            Expr::Call(base, args) => { self.expression(base); self.entries(args); }
            Expr::Unary(op, operand) => { self.symbol(op); self.expression(operand); }
            Expr::Binary(op, left, right) => {
                self.symbol(op);
                self.expression(left);
                self.expression(right);
            }
            Expr::Compare(first, tests) => {
                self.expression(first);
                for (op, operand) in tests { self.symbol(op); self.expression(operand); }
            }
            Expr::Bool(_) | Expr::Literal(_) => {}
        }
    }

    fn entries(&mut self, entries: &mut [(Option<Expr>, Expr)]) {
        for (key, value) in entries {
            if let Some(key) = key { self.expression(key); }
            self.expression(value);
        }
    }
}

// Empty slots fall through to the outer scope until an assignment actually
// executes. Function frames have their own slots, including on recursive calls.
#[derive(Default)]
pub(super) struct Bindings {
    dense: Vec<Option<Value>>,
    sparse: HashMap<usize, Value>,
}

// A new frame should stay small even when its first parameter is assigned a
// high slot number by a project with many distinct names.
const DENSE_LIMIT: usize = 64;

impl Bindings {
    pub(super) fn get(&self, slot: usize) -> Option<&Value> {
        if slot >= DENSE_LIMIT { return self.sparse.get(&slot); }
        self.dense.get(slot)?.as_ref()
    }

    pub(super) fn set(&mut self, slot: usize, value: Value) {
        if slot >= DENSE_LIMIT {
            self.sparse.insert(slot, value);
        } else {
            if self.dense.len() <= slot { self.dense.resize_with(slot + 1, || None); }
            self.dense[slot] = Some(value);
        }
    }
}
