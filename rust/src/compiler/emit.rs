use crate::{
    runtime::CompiledModule,
    syntax::{Class, DotBound, DotLoop, Expr, Field, Function, Kind, Program, Stmt, Symbol, Token},
};
use std::fmt::{self, Write};

pub(super) fn programs(modules: &[CompiledModule]) -> String {
    let mut source = String::from(
        r#"#![allow(dead_code)]
mod runtime;
mod syntax;
use runtime::CompiledModule;
use std::{env, path::PathBuf, process::ExitCode, rc::Rc};
use syntax::*;

fn main() -> ExitCode {
    let args = env::args_os().skip(1).map(|arg| arg.to_string_lossy().into_owned()).collect();
    match runtime::run_compiled(args, programs) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("Error: {error}");
            ExitCode::FAILURE
        }
    }
}

fn programs() -> Vec<CompiledModule> {
    vec![
"#,
    );
    for i in 0..modules.len() {
        writeln!(source, "        module_{i}(),").unwrap();
    }
    source.push_str("    ]\n}\n");
    for (i, module) in modules.iter().enumerate() {
        writeln!(source, "\nfn module_{i}() -> CompiledModule {{").unwrap();
        writeln!(
            source,
            "    CompiledModule {{ path: PathBuf::from({:?}), dependencies: vec!{:?}, program:",
            module.path.to_string_lossy(),
            module.dependencies
        )
        .unwrap();
        let mut emitter = Emitter { out: &mut source };
        emitter.program(&module.program).unwrap();
        source.push_str("\n    }\n}\n");
    }
    source
}

struct Emitter<'a> {
    out: &'a mut String,
}

impl Emitter<'_> {
    fn list<T>(
        &mut self,
        items: &[T],
        mut emit: impl FnMut(&mut Self, &T) -> fmt::Result,
    ) -> fmt::Result {
        self.out.push_str("vec![");
        for item in items {
            emit(self, item)?;
            self.out.push_str(",\n");
        }
        self.out.write_char(']')
    }

    fn string(&mut self, value: &str) -> fmt::Result {
        write!(self.out, "{value:?}.into()")
    }

    fn option<T>(
        &mut self,
        value: &Option<T>,
        emit: impl FnOnce(&mut Self, &T) -> fmt::Result,
    ) -> fmt::Result {
        if let Some(value) = value {
            self.out.push_str("Some(");
            emit(self, value)?;
            self.out.write_char(')')
        } else {
            self.out.write_str("None")
        }
    }

    fn program(&mut self, program: &Program) -> fmt::Result {
        self.out.push_str("Program { body: ");
        self.list(&program.body, Self::stmt)?;
        self.out.push_str(", functions: ");
        self.list(&program.functions, |e, (f, export)| {
            e.out.push_str("(Rc::new(");
            e.function(f)?;
            write!(e.out, "), {export})")
        })?;
        self.out.push_str(", classes: ");
        self.list(&program.classes, |e, (class, export)| {
            e.out.write_char('(')?;
            e.class(class)?;
            write!(e.out, ", {export})")
        })?;
        self.out.push_str(", special: ");
        self.list(&program.special, |e, (name, args, value, line)| {
            e.out.write_char('(')?;
            e.string(name)?;
            e.out.push_str(", ");
            e.list(args, Self::expr)?;
            e.out.push_str(", ");
            e.expr(value)?;
            write!(e.out, ", {line})")
        })?;
        self.out.write_char('}')
    }

    fn function(&mut self, f: &Function) -> fmt::Result {
        self.out.push_str("Function { name: ");
        self.string(&f.name)?;
        self.out.push_str(", types: ");
        self.list(&f.types, |e, value| e.string(value))?;
        self.out.push_str(", params: ");
        self.list(&f.params, |e, value| e.string(value))?;
        write!(
            self.out,
            ", param_slots: Vec::new(), line: {}, public: {}, override_: {}, body: ",
            f.line, f.public, f.override_
        )?;
        self.list(&f.body, Self::stmt)?;
        self.out.write_char('}')
    }

    fn class(&mut self, class: &Class) -> fmt::Result {
        self.out.push_str("Class { name: ");
        self.string(&class.name)?;
        self.out.push_str(", parent: ");
        self.option(&class.parent, |e, value| e.string(value))?;
        self.out.push_str(", fields: ");
        self.list(&class.fields, Self::field)?;
        self.out.push_str(", methods: ");
        self.list(&class.methods, |e, f| {
            e.out.push_str("Rc::new(");
            e.function(f)?;
            e.out.write_char(')')
        })?;
        self.out.write_char('}')
    }

    fn field(&mut self, field: &Field) -> fmt::Result {
        self.out.push_str("Field { name: ");
        self.string(&field.name)?;
        self.out.push_str(", kind: ");
        self.string(&field.kind)?;
        write!(self.out, ", public: {} }}", field.public)
    }

    fn stmt(&mut self, statement: &Stmt) -> fmt::Result {
        if let Some(dot) = super::dot_loop::recognize(statement) {
            return self.dot_loop(statement.line, &dot);
        }
        self.ordinary_stmt(statement)
    }

    fn dot_loop(&mut self, line: usize, dot: &DotLoop) -> fmt::Result {
        write!(self.out, "Stmt {{ line: {line}, kind: Kind::DotLoop(DotLoop {{ target: ")?;
        self.symbol(&dot.target)?;
        self.out.push_str(", intermediate: ");
        match &dot.intermediate {
            Some(name) => {
                self.out.push_str("Some(");
                self.symbol(name)?;
                self.out.write_char(')')?;
            }
            None => self.out.push_str("None"),
        }
        self.out.push_str(", left: ");
        self.symbol(&dot.left)?;
        self.out.push_str(", right: ");
        self.symbol(&dot.right)?;
        self.out.push_str(", bound: ");
        match &dot.bound {
            DotBound::LastIndex(last) => write!(self.out, "DotBound::LastIndex({last}i64)")?,
            DotBound::LeftLength(count) => {
                self.out.push_str("DotBound::LeftLength(");
                self.symbol(count)?;
                self.out.write_char(')')?;
            }
        }
        self.out.push_str(", fallback: Box::new(");
        self.ordinary_stmt(&dot.fallback)?;
        self.out.write_str(") }) }")
    }

    fn ordinary_stmt(&mut self, statement: &Stmt) -> fmt::Result {
        write!(self.out, "Stmt {{ line: {}, kind: Kind::", statement.line)?;
        match &statement.kind {
            Kind::Set(target, op, value, export) => {
                self.out.push_str("Set(");
                self.expr(target)?;
                self.out.push_str(", ");
                self.string(op)?;
                self.out.push_str(", ");
                self.expr(value)?;
                write!(self.out, ", {export}")?;
            }
            Kind::Expression(expr) => {
                self.out.push_str("Expression(");
                self.expr(expr)?;
            }
            Kind::Return(expr) => {
                self.out.push_str("Return(");
                self.option(expr, Self::expr)?;
            }
            Kind::If(cond, yes, no) => {
                self.out.push_str("If(");
                self.expr(cond)?;
                self.out.push_str(", ");
                self.list(yes, Self::stmt)?;
                self.out.push_str(", ");
                self.list(no, Self::stmt)?;
            }
            Kind::Loop(cond, body) => {
                self.out.push_str("Loop(");
                self.expr(cond)?;
                self.out.push_str(", ");
                self.list(body, Self::stmt)?;
            }
            Kind::For(name, values, body) => {
                self.out.push_str("For(");
                self.symbol(name)?;
                self.out.push_str(", ");
                self.expr(values)?;
                self.out.push_str(", ");
                self.list(body, Self::stmt)?;
            }
            Kind::DotLoop(_) => return Err(fmt::Error),
        }
        self.out.write_str(") }")
    }

    fn symbol(&mut self, symbol: &Symbol) -> fmt::Result {
        write!(self.out, "Symbol::from({:?}.to_string())", symbol.text)
    }

    fn boxed(&mut self, value: &Expr) -> fmt::Result {
        self.out.push_str("Box::new(");
        self.expr(value)?;
        self.out.write_char(')')
    }

    fn entries(&mut self, entries: &[(Option<Expr>, Expr)]) -> fmt::Result {
        self.list(entries, |e, (key, value)| {
            e.out.write_char('(')?;
            e.option(key, Self::expr)?;
            e.out.push_str(", ");
            e.expr(value)?;
            e.out.write_char(')')
        })
    }

    fn expr(&mut self, expr: &Expr) -> fmt::Result {
        self.out.push_str("Expr::");
        match expr {
            Expr::Literal(token) => {
                self.out.push_str("Literal(");
                match token {
                    Token::Word(value) => write!(self.out, "Token::Word({value:?}.into())")?,
                    Token::Str(value) => write!(self.out, "Token::Str({value:?}.into())")?,
                    Token::Int(value) => write!(self.out, "Token::Int({value}i64)")?,
                    Token::Real(value) => write!(self.out, "Token::Real(f64::from_bits({}u64))", value.to_bits())?,
                    Token::MinimumMagnitude => self.out.write_str("Token::MinimumMagnitude")?,
                }
            }
            Expr::Bool(value) => write!(self.out, "Bool({value}")?,
            Expr::Name(name) => {
                self.out.push_str("Name(");
                self.symbol(name)?;
            }
            Expr::Vec(entries) => {
                self.out.push_str("Vec(");
                self.entries(entries)?;
            }
            Expr::Get(base, index) | Expr::Range(base, index) => {
                self.out.push_str(if matches!(expr, Expr::Get(..)) { "Get(" } else { "Range(" });
                self.boxed(base)?;
                self.out.push_str(", ");
                self.boxed(index)?;
            }
            Expr::Field(base, name) => {
                self.out.push_str("Field(");
                self.boxed(base)?;
                self.out.push_str(", ");
                self.string(name)?;
            }
            Expr::Call(base, args) => {
                self.out.push_str("Call(");
                self.boxed(base)?;
                self.out.push_str(", ");
                self.entries(args)?;
            }
            Expr::Expand(base) => {
                self.out.push_str("Expand(");
                self.boxed(base)?;
            }
            Expr::Unary(op, value) => {
                self.out.push_str("Unary(");
                self.symbol(op)?;
                self.out.push_str(", ");
                self.boxed(value)?;
            }
            Expr::Binary(op, left, right) => {
                self.out.push_str("Binary(");
                self.symbol(op)?;
                self.out.push_str(", ");
                self.boxed(left)?;
                self.out.push_str(", ");
                self.boxed(right)?;
            }
            Expr::Compare(first, tests) => {
                self.out.push_str("Compare(");
                self.boxed(first)?;
                self.out.push_str(", ");
                self.list(tests, |e, (op, value)| {
                    e.out.write_char('(')?;
                    e.symbol(op)?;
                    e.out.push_str(", ");
                    e.expr(value)?;
                    e.out.write_char(')')
                })?;
            }
        }
        self.out.write_char(')')
    }
}
