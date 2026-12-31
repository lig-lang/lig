use super::*;

#[derive(Default)]
pub(super) struct Names {
    slots: HashMap<String, usize>,
    texts: HashMap<usize, String>,
    next: usize,
    line: usize, // the line that an error in the visited expression would name
}

impl Names {
    pub(super) fn slot(&self, name: &str) -> Option<usize> { self.slots.get(name).copied() }

    pub(super) fn text(&self, slot: usize) -> &str { &self.texts[&slot] }

    pub(super) fn prepare(&mut self, program: &mut Program) {
        self.block(&mut program.body);
        for (function, _) in &mut program.functions { self.function(Rc::make_mut(function)); }
        for (class, _) in &mut program.classes {
            for method in &mut class.methods { self.function(Rc::make_mut(method)); }
        }
        for (_, args, value, line) in &mut program.special {
            self.line = *line;
            for arg in args { self.expression(arg); }
            self.expression(value);
        }
    }

    pub(super) fn intern(&mut self, name: &str) -> usize {
        if let Some(slot) = self.slot(name) { return slot; }
        let slot = self.next;
        self.insert(name, slot);
        self.next += 1;
        slot
    }

    fn insert(&mut self, name: &str, slot: usize) {
        self.texts.insert(slot, name.into());
        self.slots.insert(name.into(), slot);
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
            self.line = statement.line;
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
                Kind::Return(None) | Kind::Break | Kind::Next => {}
            }
        }
    }

    fn expression(&mut self, expr: &mut Expr) {
        // A mark is needed only where the line differs from the one around it. An entry or a
        // comparison keeps its mark when the value has another, which would be taken for it.
        if let Expr::At(line, inner) = expr {
            let outer = std::mem::replace(&mut self.line, *line);
            self.expression(inner);
            self.line = outer;
            if *line == outer && !matches!(**inner, Expr::At(..)) { *expr = std::mem::replace(inner, Expr::Bool(false)); }
            return;
        }
        match expr {
            Expr::Name(name) => self.symbol(name),
            Expr::Vec(items) => self.entries(items),
            Expr::Get(a, b) | Expr::Range(a, b) => { self.expression(a); self.expression(b); }
            Expr::Field(base, _) | Expr::Expand(base) | Expr::Address(base) => self.expression(base),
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
            Expr::Bool(_) | Expr::Literal(_) | Expr::At(..) => {}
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
pub(super) struct Slots<T> {
    dense: Vec<Option<T>>,
    sparse: HashMap<usize, T>,
}

pub(super) type Bindings = Slots<Value>;

impl<T> Default for Slots<T> {
    fn default() -> Self { Self { dense: Vec::new(), sparse: HashMap::new() } }
}

// A new frame should stay small even when its first parameter is assigned a
// high slot number by a project with many distinct names.
const DENSE_LIMIT: usize = 64;

impl<T> Slots<T> {
    pub(super) fn get(&self, slot: usize) -> Option<&T> {
        if slot >= DENSE_LIMIT { return self.sparse.get(&slot); }
        self.dense.get(slot)?.as_ref()
    }

    pub(super) fn iter(&self) -> impl Iterator<Item = (usize, &T)> {
        let dense = self.dense.iter().enumerate().filter_map(|(slot, value)| Some((slot, value.as_ref()?)));
        dense.chain(self.sparse.iter().map(|(slot, value)| (*slot, value)))
    }

    pub(super) fn set(&mut self, slot: usize, value: T) {
        if slot >= DENSE_LIMIT {
            self.sparse.insert(slot, value);
        } else {
            if self.dense.len() <= slot { self.dense.resize_with(slot + 1, || None); }
            self.dense[slot] = Some(value);
        }
    }

    pub(super) fn get_or_insert(&mut self, slot: usize, default: impl FnOnce() -> T) -> &mut T {
        if slot >= DENSE_LIMIT {
            self.sparse.entry(slot).or_insert_with(default)
        } else {
            if self.dense.len() <= slot { self.dense.resize_with(slot + 1, || None); }
            self.dense[slot].get_or_insert_with(default)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn interns_names_in_order_and_reuses_slots() {
        let mut names = Names::default();
        assert_eq!(names.intern("first"), 0);
        assert_eq!(names.intern("second"), 1);
        assert_eq!(names.intern("first"), 0);
        assert_eq!(names.intern("third"), 2);
        assert_eq!(names.text(1), "second");
    }
}
