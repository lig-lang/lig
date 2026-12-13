//! 実行前に作る表と、実行（docs/performance.md の3章・5章）。
//!
//! 実行前に、名前の節点を、組み込み・変数の置き場所の番号・記号の定数のどれか1つに
//! 変え、式を実行の手順（`Code`）にする。実行中に名前で表を引かない。
//!
//! 動き・Error の文・行番号は Python 版の interpreter.py と同じにする。
//! - Error の行は、いちばん内側の式の節の行（Python 版の `evaluate`）、なければ文の行。
//! - 入れ子が深すぎるときは Python 版と同じ文の Error にする。正確な段数は処理系ごとに
//!   違ってよく、仕様は「少なくとも1万段までは動く」とだけ決めている（#21 の B9）。
//!
//! 段階2の途中：最上位の `=` と式の文、組み込みの演算子、数・str・ベクトル・一部の
//! 組み込みの関数を実行する。それ以外（制御構文・関数・演算子の定義など）は、
//! 「まだ実行しない」として扱う。

use std::collections::HashMap;
use std::io::Write;
use std::rc::Rc;

use crate::ast::{Element, Expr, ExprKind, IndexArg, Program, Range, StmtKind};
use crate::builtins::{self, Builtin, quote_str};
use crate::error::{LigError, LigResult, py_repr};
use crate::names;
use crate::num::{self, Num};
use crate::rng::LigRandom;
use crate::value::{LStr, SymId, Value, VecData, equal};

/// まだ Rust 版で実行できないもの（後の段階で作る）。
pub struct NotImplemented(pub String);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    Pow,
}

impl BinOp {
    fn symbol(self) -> &'static str {
        match self {
            BinOp::Add => "+",
            BinOp::Sub => "-",
            BinOp::Mul => "*",
            BinOp::Div => "/",
            BinOp::Rem => "%",
            BinOp::Pow => "^",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum CmpOp {
    Eq,
    Ne,
    Lt,
    Gt,
    Le,
    Ge,
}

impl CmpOp {
    fn symbol(self) -> &'static str {
        match self {
            CmpOp::Eq => "==",
            CmpOp::Ne => "!=",
            CmpOp::Lt => "<",
            CmpOp::Gt => ">",
            CmpOp::Le => "<=",
            CmpOp::Ge => ">=",
        }
    }
}

/// 実行の手順（式）。line は Python 版の節と同じ行。
struct Code {
    op: Op,
    line: u32,
}

enum Op {
    Const(Value),
    /// 集合の名前は値ではない（仕様 2）
    SetName(String),
    /// 変数の置き場所の番号
    Local(usize),
    Vector(Vec<CElem>),
    Index(Box<Code>, Box<CIndex>),
    Call(Box<Code>, Vec<CElem>),
    Unary(bool, Box<Code>),
    Binary(BinOp, Box<Code>, Box<Code>),
    Compare(Vec<CmpOp>, Vec<Code>),
    And(Box<Code>, Box<Code>),
    Or(Box<Code>, Box<Code>),
    Not(Box<Code>),
}

enum CElem {
    Item {
        label: Option<Code>,
        value: Code,
        line: u32,
    },
    Spread {
        value: Code,
        line: u32,
    },
    Range {
        start: Code,
        end: Code,
        line: u32,
    },
}

enum CIndex {
    Single(Code),
    Range(Code, Code),
}

enum Target {
    Slot(usize),
    /// 組み込みの名前への `=`。値を計算した後で Error（Python 版の assign）
    Reserved(String),
}

enum Stmt {
    Assign {
        target: Target,
        value: Code,
        line: u32,
    },
    Expr {
        value: Code,
        line: u32,
    },
    /// `x = append(x, v)` と `x = set(x, n, v)`。右辺の x を最後の使用として渡し切り、
    /// ほかに同じ置き場所を使うものがなければ、その場で変える（docs/performance.md の5章）。
    Update {
        slot: usize,
        func: Builtin,
        rest: Vec<Code>,
        /// 右辺の x の節の行と、呼び出しの節の行
        name_line: u32,
        call_line: u32,
        line: u32,
    },
}

/// 実行前に作る表。
pub struct Compiled {
    stmts: Vec<Stmt>,
    slot_names: Vec<String>,
    sym_names: Vec<String>,
}

struct Compiler {
    slots: HashMap<String, usize>,
    slot_names: Vec<String>,
    syms: HashMap<String, SymId>,
    sym_names: Vec<String>,
}

pub fn compile(program: &Program) -> Result<Compiled, NotImplemented> {
    if !program.imports.is_empty() {
        return Err(NotImplemented("import".into()));
    }
    let mut c = Compiler {
        slots: HashMap::new(),
        slot_names: Vec::new(),
        syms: HashMap::new(),
        sym_names: Vec::new(),
    };
    // ある範囲で一度でも `=` の左辺に来る名前は、その範囲で変数（仕様 2）。
    for s in &program.body {
        if let StmtKind::Assign { name, .. } = &s.kind
            && !c.slots.contains_key(name)
        {
            c.slots.insert(name.clone(), c.slot_names.len());
            c.slot_names.push(name.clone());
        }
    }
    let mut stmts = Vec::new();
    for s in &program.body {
        stmts.push(c.stmt(s)?);
    }
    Ok(Compiled {
        stmts,
        slot_names: c.slot_names,
        sym_names: c.sym_names,
    })
}

fn not_yet<T>(what: &str) -> Result<T, NotImplemented> {
    Err(NotImplemented(what.to_string()))
}

impl Compiler {
    fn stmt(&mut self, s: &crate::ast::Stmt) -> Result<Stmt, NotImplemented> {
        match &s.kind {
            StmtKind::Assign {
                name,
                value,
                exported,
                outer,
            } => {
                if *exported || *outer {
                    return not_yet("export and outer");
                }
                if let Some(update) = self.update(name, value, s.line)? {
                    return Ok(update);
                }
                let target = if names::is_reserved(name) {
                    Target::Reserved(name.clone())
                } else {
                    Target::Slot(self.slots[name])
                };
                Ok(Stmt::Assign {
                    target,
                    value: self.expr(value)?,
                    line: s.line,
                })
            }
            StmtKind::Expr(e) => Ok(Stmt::Expr {
                value: self.expr(e)?,
                line: s.line,
            }),
            StmtKind::If { .. } | StmtKind::While { .. } | StmtKind::For { .. } => {
                not_yet("control flow")
            }
            _ => not_yet("functions and operators"),
        }
    }

    /// `x = append(x, …)`・`x = set(x, …)` の形なら、その場で変える文にする。
    fn update(
        &mut self,
        name: &str,
        value: &Expr,
        line: u32,
    ) -> Result<Option<Stmt>, NotImplemented> {
        let ExprKind::Call {
            func,
            args,
            args_line: _,
        } = &value.kind
        else {
            return Ok(None);
        };
        let ExprKind::Name(f) = &func.kind else {
            return Ok(None);
        };
        let func = match f.as_str() {
            "append" => Builtin::Append,
            "set" => Builtin::Set,
            _ => return Ok(None),
        };
        let want = if func == Builtin::Append { 2 } else { 3 };
        if args.len() != want || names::is_reserved(name) {
            return Ok(None);
        }
        let mut plain = Vec::new();
        for el in args {
            match el {
                Element::Item {
                    label: None, value, ..
                } => plain.push(value),
                _ => return Ok(None),
            }
        }
        let name_line = match &plain[0].kind {
            ExprKind::Name(n) if n == name => plain[0].line,
            _ => return Ok(None),
        };
        let mut rest = Vec::new();
        for e in &plain[1..] {
            rest.push(self.expr(e)?);
        }
        Ok(Some(Stmt::Update {
            slot: self.slots[name],
            func,
            rest,
            name_line,
            call_line: value.line,
            line,
        }))
    }

    fn sym(&mut self, name: &str) -> SymId {
        if let Some(id) = self.syms.get(name) {
            return *id;
        }
        let id = self.sym_names.len() as SymId;
        self.syms.insert(name.to_string(), id);
        self.sym_names.push(name.to_string());
        id
    }

    fn expr(&mut self, e: &Expr) -> Result<Code, NotImplemented> {
        let op = match &e.kind {
            ExprKind::Number(n) => Op::Const(Value::Num(*n)),
            ExprKind::Str(s) => Op::Const(Value::str(LStr::from_str(s))),
            ExprKind::Name(name) => self.name(name)?,
            ExprKind::Vector(elements) => Op::Vector(self.elements(elements)?),
            ExprKind::Index { target, index } => {
                let index = match &**index {
                    IndexArg::Single(i) => CIndex::Single(self.expr(i)?),
                    IndexArg::Range(Range { start, end, .. }) => {
                        CIndex::Range(self.expr(start)?, self.expr(end)?)
                    }
                };
                Op::Index(Box::new(self.expr(target)?), Box::new(index))
            }
            ExprKind::Call { func, args, .. } => {
                Op::Call(Box::new(self.expr(func)?), self.elements(args)?)
            }
            ExprKind::Unary { op, operand } => Op::Unary(op == "-", Box::new(self.expr(operand)?)),
            ExprKind::Binary { op, left, right } => {
                let op = match op.as_str() {
                    "+" => BinOp::Add,
                    "-" => BinOp::Sub,
                    "*" => BinOp::Mul,
                    "/" => BinOp::Div,
                    "%" => BinOp::Rem,
                    _ => BinOp::Pow,
                };
                Op::Binary(op, Box::new(self.expr(left)?), Box::new(self.expr(right)?))
            }
            ExprKind::Compare { ops, operands } => {
                let ops = ops
                    .iter()
                    .map(|o| match o.as_str() {
                        "==" => CmpOp::Eq,
                        "!=" => CmpOp::Ne,
                        "<" => CmpOp::Lt,
                        ">" => CmpOp::Gt,
                        "<=" => CmpOp::Le,
                        _ => CmpOp::Ge,
                    })
                    .collect();
                let mut codes = Vec::new();
                for o in operands {
                    codes.push(self.expr(o)?);
                }
                if ops_need_user(&codes) {
                    return not_yet("comparisons");
                }
                Op::Compare(ops, codes)
            }
            ExprKind::Logical { op, left, right } => {
                let (l, r) = (Box::new(self.expr(left)?), Box::new(self.expr(right)?));
                if op == "and" {
                    Op::And(l, r)
                } else {
                    Op::Or(l, r)
                }
            }
            ExprKind::Not(operand) => Op::Not(Box::new(self.expr(operand)?)),
            ExprKind::OpCall { .. } => return not_yet("user-defined operators"),
        };
        Ok(Code { op, line: e.line })
    }

    /// 名前の順番（仕様 2）：組み込み → 利用者の演算子 → 関数 → 変数 → 記号
    fn name(&mut self, name: &str) -> Result<Op, NotImplemented> {
        if names::is_builtin_function(name) {
            return match Builtin::from_name(name) {
                Some(b) => Ok(Op::Const(Value::Builtin(b))),
                None => not_yet(&format!("the built-in function {name}")),
            };
        }
        if name == "true" || name == "false" {
            return Ok(Op::Const(Value::Bool(name == "true")));
        }
        if names::is_set_name(name) {
            return Ok(Op::SetName(name.to_string()));
        }
        if let Some(slot) = self.slots.get(name) {
            return Ok(Op::Local(*slot));
        }
        Ok(Op::Const(Value::Sym(self.sym(name))))
    }

    fn elements(&mut self, elements: &[Element]) -> Result<Vec<CElem>, NotImplemented> {
        let mut out = Vec::new();
        for el in elements {
            out.push(match el {
                Element::Item { label, value, line } => CElem::Item {
                    label: match label {
                        Some(l) => Some(self.expr(l)?),
                        None => None,
                    },
                    value: self.expr(value)?,
                    line: *line,
                },
                Element::Spread { value, line } => CElem::Spread {
                    value: self.expr(value)?,
                    line: *line,
                },
                Element::Range(Range { start, end, line }) => CElem::Range {
                    start: self.expr(start)?,
                    end: self.expr(end)?,
                    line: *line,
                },
            });
        }
        Ok(out)
    }
}

/// 比較は今は組み込みだけ（利用者の比較は段階4）。
fn ops_need_user(_codes: &[Code]) -> bool {
    false
}

/// 実行の深さの上限（歩数）。式の節1つを3歩、引数のベクトルなどを1歩と数える。
/// 1万段の入れ子を十分に超えて計算でき、スタック（4 GiB）にも余裕がある。
const RECURSION_LIMIT: usize = 400_000;
const BASE_FRAMES: usize = 0;
const FRAMES_PER_NODE: usize = 3;

/// 入れ子が深すぎるとき（Python 版の RecursionError に当たる）。文の所で Error にする。
enum Fail {
    Lig(LigError),
    Deep,
}

impl From<LigError> for Fail {
    fn from(e: LigError) -> Self {
        Fail::Lig(e)
    }
}

type R<T> = Result<T, Fail>;

fn err<T>(message: impl Into<String>) -> R<T> {
    Err(Fail::Lig(LigError::new(message)))
}

pub struct Interp<'a> {
    out: &'a mut dyn Write,
    /// 端末に出すときは、print のたびに出す（仕様 9、#57）
    flush_each: bool,
    slots: Vec<Option<Value>>,
    slot_names: Vec<String>,
    sym_names: Vec<String>,
    frames: usize,
    random: LigRandom,
}

impl<'a> Interp<'a> {
    pub fn new(out: &'a mut dyn Write, flush_each: bool) -> Self {
        Interp {
            out,
            flush_each,
            slots: Vec::new(),
            slot_names: Vec::new(),
            sym_names: Vec::new(),
            frames: BASE_FRAMES,
            random: LigRandom::new(),
        }
    }

    pub fn run(&mut self, compiled: Compiled) -> LigResult<()> {
        self.slots = vec![None; compiled.slot_names.len()];
        self.slot_names = compiled.slot_names;
        self.sym_names = compiled.sym_names;
        for s in &compiled.stmts {
            let line = match s {
                Stmt::Assign { line, .. } | Stmt::Expr { line, .. } | Stmt::Update { line, .. } => {
                    *line
                }
            };
            match self.execute(s) {
                Ok(()) => {}
                Err(Fail::Lig(mut e)) => {
                    if e.line.is_none() {
                        e.line = Some(line);
                    }
                    return Err(e);
                }
                Err(Fail::Deep) => {
                    return Err(LigError::at("the program is nested too deeply", line));
                }
            }
        }
        Ok(())
    }

    fn execute(&mut self, s: &Stmt) -> R<()> {
        match s {
            Stmt::Assign { target, value, .. } => {
                let v = self.value(value)?;
                match target {
                    Target::Slot(slot) => self.slots[*slot] = Some(v),
                    Target::Reserved(name) => {
                        return err(format!(
                            "{} is a built-in name and cannot be a variable",
                            py_repr(name)
                        ));
                    }
                }
            }
            Stmt::Expr { value, .. } => {
                self.evaluate(value)?;
            }
            Stmt::Update {
                slot,
                func,
                rest,
                name_line,
                call_line,
                ..
            } => self.update(*slot, *func, rest, *name_line, *call_line)?,
        }
        Ok(())
    }

    fn update(
        &mut self,
        slot: usize,
        func: Builtin,
        rest: &[Code],
        name_line: u32,
        call_line: u32,
    ) -> R<()> {
        if self.slots[slot].is_none() {
            return Err(Fail::Lig(LigError::at(
                format!(
                    "the variable {} has no value yet",
                    py_repr(&self.slot_names[slot])
                ),
                name_line,
            )));
        }
        // 後に続く引数を計算し終えてから、置き場所の値を取り出す（docs/performance.md の5章）。
        // 呼び出しと引数のベクトルの分を数える。
        self.frames += FRAMES_PER_NODE + 1;
        let mut values = Vec::with_capacity(rest.len());
        let mut failed = None;
        for code in rest {
            match self.value(code) {
                Ok(v) => values.push(v),
                Err(e) => {
                    failed = Some(e);
                    break;
                }
            }
        }
        self.frames -= FRAMES_PER_NODE + 1;
        if let Some(e) = failed {
            return Err(e);
        }
        let mut target = self.slots[slot].take().unwrap_or(Value::Nothing);
        let result = match func {
            Builtin::Append => {
                let v = values.pop().unwrap_or(Value::Nothing);
                builtins::append_in_place(&mut target, v)
            }
            _ => {
                let v = values.pop().unwrap_or(Value::Nothing);
                let n = values.pop().unwrap_or(Value::Nothing);
                builtins::set_in_place(&mut target, &n, v)
            }
        };
        // Error のときも、確かめてから変えるので、元の値のまま戻す
        self.slots[slot] = Some(target);
        result.map_err(|mut e| {
            if e.line.is_none() {
                e.line = Some(call_line);
            }
            Fail::Lig(e)
        })
    }

    /// 式を計算し、値を返す。何も返さない結果を使うと Error。
    fn value(&mut self, code: &Code) -> R<Value> {
        let v = self.evaluate(code)?;
        if let Value::Nothing = v {
            return Err(Fail::Lig(LigError::at(
                "the expression returned nothing",
                code.line,
            )));
        }
        Ok(v)
    }

    fn evaluate(&mut self, code: &Code) -> R<Value> {
        self.frames += FRAMES_PER_NODE;
        if self.frames > RECURSION_LIMIT {
            self.frames -= FRAMES_PER_NODE;
            return Err(Fail::Deep);
        }
        let r = self.eval_op(code);
        self.frames -= FRAMES_PER_NODE;
        r.map_err(|f| match f {
            Fail::Lig(mut e) => {
                if e.line.is_none() {
                    e.line = Some(code.line);
                }
                Fail::Lig(e)
            }
            deep => deep,
        })
    }

    fn eval_op(&mut self, code: &Code) -> R<Value> {
        match &code.op {
            Op::Const(v) => Ok(v.clone()),
            Op::SetName(name) => err(format!(
                "the set name {} cannot be used as a value",
                py_repr(name)
            )),
            Op::Local(slot) => match &self.slots[*slot] {
                Some(v) => Ok(v.clone()),
                None => err(format!(
                    "the variable {} has no value yet",
                    py_repr(&self.slot_names[*slot])
                )),
            },
            Op::Vector(elements) => Ok(Value::Vec(Rc::new(self.vector(elements)?))),
            Op::Index(target, index) => self.index(target, index),
            Op::Call(func, args) => {
                let f = self.value(func)?;
                // 引数のベクトルを作る所を1歩と数える
                self.frames += 1;
                let args = self.vector(args);
                self.frames -= 1;
                self.call(f, args?)
            }
            Op::Unary(negate, operand) => {
                let v = self.value(operand)?;
                let Value::Num(n) = v else {
                    let op = if *negate { "-" } else { "+" };
                    return err(format!("prefix {op} needs num, got {}", v.type_name()));
                };
                if *negate {
                    Ok(Value::Num(n.neg().map_err(LigError::new)?))
                } else {
                    Ok(Value::Num(n))
                }
            }
            Op::Binary(op, left, right) => {
                let a = self.value(left)?;
                let b = self.value(right)?;
                self.binary(*op, a, b)
            }
            Op::Compare(ops, operands) => {
                let mut left = self.value(&operands[0])?;
                for (op, operand) in ops.iter().zip(&operands[1..]) {
                    let right = self.value(operand)?;
                    if !self.compare(*op, &left, &right)? {
                        return Ok(Value::Bool(false));
                    }
                    left = right;
                }
                Ok(Value::Bool(true))
            }
            Op::And(left, right) => {
                let l = self.value(left)?;
                if !truth(&l)? {
                    return Ok(Value::Bool(false));
                }
                let r = self.value(right)?;
                Ok(Value::Bool(truth(&r)?))
            }
            Op::Or(left, right) => {
                let l = self.value(left)?;
                if truth(&l)? {
                    return Ok(Value::Bool(true));
                }
                let r = self.value(right)?;
                Ok(Value::Bool(truth(&r)?))
            }
            Op::Not(operand) => {
                let v = self.value(operand)?;
                Ok(Value::Bool(!truth(&v)?))
            }
        }
    }

    /// ベクトル（と呼び出しの引数）を作る。
    fn vector(&mut self, elements: &[CElem]) -> R<VecData> {
        let mut data = VecData::default();
        let mut seen: Vec<Rc<LStr>> = Vec::new();
        let add =
            |data: &mut VecData, seen: &mut Vec<Rc<LStr>>, value: Value, name: Option<Rc<LStr>>| {
                if let Some(n) = &name {
                    if seen.iter().any(|s| s == n) {
                        return err(format!("duplicate element name {}", quote_str(n)));
                    }
                    seen.push(n.clone());
                }
                data.push(value, name);
                Ok(())
            };
        for el in elements {
            match el {
                CElem::Item { label, value, line } => {
                    let mut name = None;
                    if let Some(label) = label {
                        let l = self.value(label)?;
                        // 要素の名前は str だけ（仕様 4、#41）
                        match l {
                            Value::Str(s) => name = Some(s),
                            other => {
                                let hint = match &other {
                                    Value::Sym(id) => format!(
                                        "; write \"{}\": to use it as a name",
                                        self.sym_names[*id as usize]
                                    ),
                                    _ => String::new(),
                                };
                                return Err(Fail::Lig(LigError::at(
                                    format!(
                                        "an element name must be str, got {}{}",
                                        other.type_name(),
                                        hint
                                    ),
                                    *line,
                                )));
                            }
                        }
                    }
                    let v = self.value(value)?;
                    add(&mut data, &mut seen, v, name)?;
                }
                CElem::Spread { value, line } => match self.value(value)? {
                    Value::Vec(v) => {
                        for (i, item) in v.items.iter().enumerate() {
                            let name = v.names.as_ref().and_then(|n| n[i].clone());
                            add(&mut data, &mut seen, item.clone(), name)?;
                        }
                    }
                    Value::Str(s) => {
                        for c in s.chars() {
                            add(
                                &mut data,
                                &mut seen,
                                Value::str(LStr::from_chars(vec![c])),
                                None,
                            )?;
                        }
                    }
                    other => {
                        return Err(Fail::Lig(LigError::at(
                            format!("... cannot spread {}", other.type_name()),
                            *line,
                        )));
                    }
                },
                CElem::Range { start, end, line } => {
                    self.frames += 1; // range_values の段
                    let ends = self.range_values(start, end, *line);
                    self.frames -= 1;
                    let (a, b) = ends?;
                    for n in a..=b {
                        data.push(Value::int(n), None);
                    }
                }
            }
        }
        Ok(data)
    }

    /// `a .. b` の両端。小さい方から大きい方へだけ。始めが終わりより大きければ空。
    fn range_values(&mut self, start: &Code, end: &Code, line: u32) -> R<(i64, i64)> {
        let a = self.value(start)?;
        let b = self.value(end)?;
        let mut ends = [0i64; 2];
        for (k, v) in [&a, &b].into_iter().enumerate() {
            match v {
                Value::Num(Num::Int(n)) => ends[k] = *n,
                other => {
                    let mut e = builtins::integer_error("both ends of ..", other, "integers");
                    e.line = Some(line);
                    return Err(Fail::Lig(e));
                }
            }
        }
        let [a, b] = ends;
        if a > b {
            return Ok((1, 0));
        }
        if (b as i128) - (a as i128) >= 1_000_000_000 {
            // 作れない大きさは、処理系の限界として Error にする（#66）
            return Err(Fail::Lig(LigError::at("the range is too large", line)));
        }
        Ok((a, b))
    }

    fn index(&mut self, target: &Code, index: &CIndex) -> R<Value> {
        let t = self.value(target)?;
        if !matches!(t, Value::Vec(_) | Value::Str(_)) {
            return err(format!("cannot index {}", t.type_name()));
        }
        let (start, end) = match index {
            CIndex::Range(start, end) => (start, end),
            CIndex::Single(i) => {
                let key = self.value(i)?;
                return self.index_one(&t, &key);
            }
        };
        self.frames += 1; // slice の段
        let ends = self.value(start).and_then(|s| Ok((s, self.value(end)?)));
        self.frames -= 1;
        let (s, e) = ends?;
        for v in [&s, &e] {
            if !matches!(v, Value::Num(Num::Int(_))) {
                return Err(Fail::Lig(builtins::integer_error(
                    "both ends of ..",
                    v,
                    "integers",
                )));
            }
        }
        // 後ろから数える番号を直した後で、始めが終わりより大きければ空（仕様 4、#45 の3）
        let (from, to) = if builtins::slice_is_empty(&t, &s, &e, "index")? {
            (0, 0)
        } else {
            let i = builtins::resolve_position(&t, &s, "index")?;
            let j = builtins::resolve_position(&t, &e, "index")?;
            (i, j + 1)
        };
        Ok(match &t {
            Value::Str(x) => Value::str(x.slice(from, to)),
            Value::Vec(v) => Value::Vec(Rc::new(v.pick(from, to))),
            _ => unreachable!(),
        })
    }

    fn index_one(&mut self, t: &Value, key: &Value) -> R<Value> {
        if let Value::Str(name) = key {
            // 名前は str で指す（仕様 4、#41）
            let Value::Vec(v) = t else {
                return err(format!("a str has no element named {}", quote_str(name)));
            };
            return match v.index_of_name(name) {
                Some(i) => Ok(v.items[i].clone()),
                None => err(format!("no element named {}", quote_str(name))),
            };
        }
        if !matches!(key, Value::Num(_)) {
            let hint = match key {
                Value::Sym(id) => format!(
                    "; write [\"{}\"] to take an element by name",
                    self.sym_names[*id as usize]
                ),
                _ => String::new(),
            };
            return err(format!(
                "an index must be num or str, got {}{}",
                key.type_name(),
                hint
            ));
        }
        let i = builtins::resolve_position(t, key, "index")?;
        Ok(match t {
            Value::Vec(v) => v.items[i].clone(),
            Value::Str(s) => Value::str(LStr::from_chars(vec![s.char_at(i)])),
            _ => unreachable!(),
        })
    }

    fn binary(&mut self, op: BinOp, a: Value, b: Value) -> R<Value> {
        match (&a, &b) {
            (Value::Num(x), Value::Num(y)) => {
                let r = match op {
                    BinOp::Add => x.add(*y),
                    BinOp::Sub => x.sub(*y),
                    BinOp::Mul => x.mul(*y),
                    BinOp::Pow => match x.pow(*y) {
                        Some(r) => r,
                        None => return err("0 raised to a negative power (division by zero)"),
                    },
                    BinOp::Div | BinOp::Rem => {
                        let r = if op == BinOp::Div {
                            x.div(*y)
                        } else {
                            x.rem(*y)
                        };
                        match r {
                            Some(r) => r,
                            None => return err("division by zero"),
                        }
                    }
                };
                Ok(Value::Num(r.map_err(LigError::new)?))
            }
            (Value::Str(x), Value::Str(y)) if op == BinOp::Add => Ok(Value::str(x.concat(y))),
            (Value::Str(x), Value::Num(n)) if op == BinOp::Mul => {
                let count = match n {
                    Num::Int(c) if *c >= 0 => *c,
                    _ => {
                        return Err(Fail::Lig(builtins::integer_error(
                            "the count of str * n",
                            &b,
                            "a non-negative integer",
                        )));
                    }
                };
                if (x.len() as i128) * (count as i128) > 1_000_000_000 {
                    return err("the str would be too long");
                }
                Ok(Value::str(x.repeat(count as usize)))
            }
            (Value::Builtin(_), _) if op == BinOp::Mul => match b {
                Value::Vec(args) => {
                    let args = Rc::try_unwrap(args).unwrap_or_else(|rc| (*rc).clone());
                    self.call(a, args)
                }
                other => err(format!(
                    "a func can be multiplied only by vec, got {}",
                    other.type_name()
                )),
            },
            _ => err(format!(
                "no operator {} for {} and {}",
                op.symbol(),
                a.type_name(),
                b.type_name()
            )),
        }
    }

    fn compare(&mut self, op: CmpOp, a: &Value, b: &Value) -> R<bool> {
        let c = match (op, a, b) {
            (CmpOp::Eq, _, _) => return Ok(equal(a, b)),
            (CmpOp::Ne, _, _) => return Ok(!equal(a, b)),
            (_, Value::Num(x), Value::Num(y)) => x.cmp(*y),
            (_, Value::Str(x), Value::Str(y)) => x.cmp(y),
            _ => {
                return err(format!(
                    "cannot compare {} and {} with {}",
                    a.type_name(),
                    b.type_name(),
                    op.symbol()
                ));
            }
        };
        Ok(match op {
            CmpOp::Lt => c.is_lt(),
            CmpOp::Gt => c.is_gt(),
            CmpOp::Le => c.is_le(),
            _ => c.is_ge(),
        })
    }

    fn call(&mut self, func: Value, args: VecData) -> R<Value> {
        let Value::Builtin(b) = func else {
            return err(format!("cannot call {}", func.type_name()));
        };
        let mut positional = Vec::with_capacity(args.items.len());
        let mut named: Vec<(Rc<LStr>, Value)> = Vec::new();
        let names = args.names;
        for (i, item) in args.items.into_iter().enumerate() {
            match names.as_ref().and_then(|n| n[i].clone()) {
                None => {
                    if !named.is_empty() {
                        return err("arguments without names must come before named ones");
                    }
                    positional.push(item);
                }
                Some(name) => named.push((name, item)),
            }
        }
        let allowed = b.named();
        if allowed.is_empty() {
            if !named.is_empty() {
                return err(format!("{} does not take named arguments", b.name()));
            }
        } else {
            for (name, _) in &named {
                let n = name.to_string_lossless();
                if !allowed.contains(&n.as_str()) {
                    let list: Vec<String> = allowed
                        .iter()
                        .map(|a| quote_str(&LStr::from_str(a)))
                        .collect();
                    return err(format!(
                        "{} does not take the named argument {} (it takes {})",
                        b.name(),
                        quote_str(name),
                        list.join(", ")
                    ));
                }
            }
        }
        self.call_builtin(b, positional, named)
    }

    fn call_builtin(
        &mut self,
        b: Builtin,
        mut args: Vec<Value>,
        named: Vec<(Rc<LStr>, Value)>,
    ) -> R<Value> {
        let name = b.name();
        match b {
            Builtin::Print => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                if let Value::Str(s) = &args[0] {
                    let _ = self.write_str(s);
                    let _ = self.out.write_all(b"\n");
                    if self.flush_each {
                        let _ = self.out.flush();
                    }
                }
                Ok(Value::Nothing)
            }
            Builtin::Tostr => {
                builtins::arity(name, &args, 1)?;
                let text = if named.is_empty() {
                    self.to_str(&args[0], false)?
                } else {
                    let get = |key: &str| {
                        named
                            .iter()
                            .find(|(n, _)| n.to_string_lossless() == key)
                            .map(|(_, v)| v)
                    };
                    builtins::tostr_named(&args[0], get("digits"), get("sep"))?
                };
                Ok(Value::str(LStr::from_str(&text)))
            }
            Builtin::Cantostr => {
                builtins::arity(name, &args, 1)?;
                Ok(Value::Bool(self.to_str(&args[0], false).is_ok()))
            }
            Builtin::Tonum => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                let Value::Str(s) = &args[0] else {
                    unreachable!()
                };
                Ok(Value::Num(builtins::tonum(s)?))
            }
            Builtin::Cantonum => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                let Value::Str(s) = &args[0] else {
                    unreachable!()
                };
                Ok(Value::Bool(builtins::cantonum(s)))
            }
            Builtin::Count => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["vec", "str"])?;
                Ok(Value::int(builtins::length_of(&args[0]) as i64))
            }
            Builtin::Set => {
                builtins::arity(name, &args, 3)?;
                let value = args.pop().unwrap_or(Value::Nothing);
                let n = args.pop().unwrap_or(Value::Nothing);
                let mut target = args.pop().unwrap_or(Value::Nothing);
                builtins::set_in_place(&mut target, &n, value)?;
                Ok(target)
            }
            Builtin::Append => {
                builtins::arity(name, &args, 2)?;
                let value = args.pop().unwrap_or(Value::Nothing);
                let mut target = args.pop().unwrap_or(Value::Nothing);
                builtins::append_in_place(&mut target, value)?;
                Ok(target)
            }
            Builtin::Contains => {
                let a = builtins::str_args(name, &args, 2)?;
                Ok(Value::Bool(builtins::find(a[0], a[1]).is_some()))
            }
            Builtin::Find => {
                let a = builtins::str_args(name, &args, 2)?;
                match builtins::find(a[0], a[1]) {
                    Some(i) => Ok(Value::int(i as i64)),
                    None => err(format!(
                        "find: {} is not in the str; check with contains first",
                        quote_str(a[1])
                    )),
                }
            }
            Builtin::Replace => {
                let a = builtins::str_args(name, &args, 3)?;
                if a[1].is_empty() {
                    return err("replace: the str to replace must not be empty");
                }
                Ok(Value::str(builtins::replace(a[0], a[1], a[2])))
            }
            Builtin::Split => {
                let a = builtins::str_args(name, &args, 2)?;
                if a[1].is_empty() {
                    return err("split: the separator must not be empty");
                }
                let parts = builtins::split(a[0], a[1])
                    .into_iter()
                    .map(Value::str)
                    .collect();
                Ok(Value::Vec(Rc::new(VecData {
                    items: parts,
                    names: None,
                })))
            }
            Builtin::Join => {
                builtins::arity(name, &args, 2)?;
                builtins::expect(name, &args[0], &["vec"])?;
                builtins::expect(name, &args[1], &["str"])?;
                let (Value::Vec(v), Value::Str(sep)) = (&args[0], &args[1]) else {
                    unreachable!()
                };
                let mut out: Vec<char> = Vec::new();
                for (k, item) in v.items.iter().enumerate() {
                    let Value::Str(x) = item else {
                        return err(format!(
                            "join: every element must be str, got {}",
                            item.type_name()
                        ));
                    };
                    if k > 0 {
                        out.extend(sep.chars());
                    }
                    out.extend(x.chars());
                }
                Ok(Value::str(LStr::from_chars(out)))
            }
            Builtin::Upper | Builtin::Lower | Builtin::Trim => {
                let a = builtins::str_args(name, &args, 1)?;
                Ok(Value::str(match b {
                    Builtin::Upper => builtins::upper(a[0]),
                    Builtin::Lower => builtins::lower(a[0]),
                    _ => builtins::trim(a[0]),
                }))
            }
            Builtin::Startswith | Builtin::Endswith => {
                let a = builtins::str_args(name, &args, 2)?;
                Ok(Value::Bool(if b == Builtin::Startswith {
                    builtins::starts_with(a[0], a[1])
                } else {
                    builtins::ends_with(a[0], a[1])
                }))
            }
            Builtin::Abs => {
                // 種類を保つ（#58 の N11）。整数の最小値の abs は範囲を超えるので Error。
                Ok(Value::Num(match builtins::num_arg(name, &args)? {
                    Num::Int(n) => Num::Int(
                        n.checked_abs()
                            .ok_or_else(|| LigError::new(num::INT_RANGE_ERROR))?,
                    ),
                    Num::Real(x) => Num::Real(x.abs()),
                }))
            }
            Builtin::Floor | Builtin::Ceil | Builtin::Round => {
                Ok(Value::Num(match builtins::num_arg(name, &args)? {
                    Num::Int(n) => Num::Int(n),
                    // round は四捨五入（0から遠いほうへ。#58 の N7）
                    Num::Real(x) => builtins::real_to_int(match b {
                        Builtin::Floor => x.floor(),
                        Builtin::Ceil => x.ceil(),
                        _ => x.round(),
                    })?,
                }))
            }
            Builtin::Sqrt => {
                let n = builtins::num_arg(name, &args)?;
                if n.is_negative() {
                    return err(format!(
                        "sqrt: cannot take the square root of a negative number {}",
                        num::num_to_str(n)
                    ));
                }
                // いつも実数（#58 の N11）
                Ok(Value::Num(Num::Real(
                    num::check_real(n.as_f64().sqrt()).map_err(LigError::new)?,
                )))
            }
            Builtin::Min | Builtin::Max => {
                self.key_arity(name, &args)?;
                let items = builtins::elements(name, &args[0])?;
                if items.is_empty() {
                    return err(format!("{name}: the vec is empty"));
                }
                // "key" があれば、結果がいちばん小さい（大きい）要素を返す。同じなら先のもの
                let keys = self.keys(name, &named, &items)?;
                let want = if b == Builtin::Min {
                    std::cmp::Ordering::Less
                } else {
                    std::cmp::Ordering::Greater
                };
                let mut best = 0;
                for i in 1..items.len() {
                    if builtins::order(&keys[i], &keys[best]) == want {
                        best = i;
                    }
                }
                Ok(items[best].clone())
            }
            Builtin::Sum => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["vec"])?;
                let Value::Vec(v) = &args[0] else {
                    unreachable!()
                };
                // すべて整数なら整数、実数が1つでもあれば実数（#58 の N11）
                let mut total = Num::Int(0);
                for x in &v.items {
                    let Value::Num(n) = x else {
                        return err(format!(
                            "sum: every element must be num, got {}",
                            x.type_name()
                        ));
                    };
                    total = total.add(*n).map_err(LigError::new)?;
                }
                Ok(Value::Num(total))
            }
            Builtin::Sort => {
                self.key_arity(name, &args)?;
                let items = builtins::elements(name, &args[0])?;
                let keys = self.keys(name, &named, &items)?;
                // 並べ替えは安定。"key" があれば、その結果で並べる（#45 の2）
                let mut order: Vec<usize> = (0..items.len()).collect();
                order.sort_by(|&i, &j| builtins::order(&keys[i], &keys[j]));
                Ok(match &args[0] {
                    Value::Str(s) => Value::str(LStr::from_chars(
                        order.iter().map(|&i| s.char_at(i)).collect(),
                    )),
                    Value::Vec(v) => {
                        // 名前付きの要素は、名前と値の組のまま並べ替える
                        let names = v
                            .names
                            .as_ref()
                            .map(|n| order.iter().map(|&i| n[i].clone()).collect());
                        Value::Vec(Rc::new(VecData {
                            items: order.iter().map(|&i| v.items[i].clone()).collect(),
                            names,
                        }))
                    }
                    _ => unreachable!(),
                })
            }
            Builtin::Reverse => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["vec", "str"])?;
                Ok(match &args[0] {
                    Value::Str(s) => {
                        let mut c: Vec<char> = s.chars().collect();
                        c.reverse();
                        Value::str(LStr::from_chars(c))
                    }
                    Value::Vec(v) => {
                        let mut d = (**v).clone();
                        d.items.reverse();
                        if let Some(n) = &mut d.names {
                            n.reverse();
                        }
                        Value::Vec(Rc::new(d))
                    }
                    _ => unreachable!(),
                })
            }
            Builtin::Random => {
                builtins::arity(name, &args, 0)?;
                Ok(Value::Num(Num::Real(self.random.random())))
            }
            Builtin::Randint => {
                builtins::arity(name, &args, 2)?;
                let lo = builtins::expect_integer("randint: an argument", &args[0])?;
                let hi = builtins::expect_integer("randint: an argument", &args[1])?;
                if lo > hi {
                    return err("randint: a must not be greater than b");
                }
                Ok(Value::int(self.random.randint(lo, hi)))
            }
            Builtin::Pad => {
                builtins::arity(name, &args, 2)?;
                builtins::expect(name, &args[0], &["str"])?;
                let Value::Str(s) = &args[0] else {
                    unreachable!()
                };
                let n = builtins::whole_number("pad", "the width", &args[1])?;
                let align = named
                    .iter()
                    .find(|(k, _)| k.to_string_lossless() == "align")
                    .map(|(_, v)| v.clone());
                let right = match &align {
                    None => false,
                    Some(Value::Str(a)) if a.to_string_lossless() == "left" => false,
                    Some(Value::Str(a)) if a.to_string_lossless() == "right" => true,
                    Some(_) => return err("pad: \"align\" must be \"left\" or \"right\""),
                };
                let width = crate::width::display_width(s.chars());
                let gap = n as i128 - width as i128;
                if gap <= 0 {
                    return Ok(args[0].clone()); // 切り詰めない
                }
                if gap > 1_000_000_000 {
                    // 作れない大きさは、処理系の限界として Error にする（#66。文は Python 版と同じ）
                    return err("the value is too large");
                }
                let spaces = LStr::Ascii(" ".repeat(gap as usize));
                Ok(Value::str(if right {
                    spaces.concat(s)
                } else {
                    s.concat(&spaces)
                }))
            }
            Builtin::Seed => {
                // 乱数の種を決める。同じ n なら、どの処理系でも同じ並び（仕様 10、#59）
                builtins::arity(name, &args, 1)?;
                let n = builtins::expect_integer("seed: the argument", &args[0])?;
                self.random.seed(n);
                Ok(Value::Nothing)
            }
        }
    }

    /// sort・min・max は値を1つだけ受け取る。関数を名前なしで渡したら "key": を勧める（#46 A2）。
    fn key_arity(&self, name: &str, args: &[Value]) -> R<()> {
        if args.len() == 2 && matches!(args[1], Value::Builtin(_)) {
            return err(format!(
                "{name}: pass the function by name, e.g. {name}(v, \"key\": f)"
            ));
        }
        builtins::arity(name, args, 1)?;
        Ok(())
    }

    /// "key" があれば、各要素に当てた結果を返す。なければ要素そのもの（#45 の2、#46）。
    fn keys(&mut self, name: &str, named: &[(Rc<LStr>, Value)], items: &[Value]) -> R<Vec<Value>> {
        let key = named
            .iter()
            .find(|(n, _)| n.to_string_lossless() == "key")
            .map(|(_, v)| v.clone());
        let Some(f) = key else {
            if !builtins::all_num_or_all_str(items) {
                return err(format!("{name}: elements must be all num or all str"));
            }
            return Ok(items.to_vec());
        };
        if !matches!(f, Value::Builtin(_)) {
            return err(format!(
                "{name}: \"key\" must be func, got {}",
                f.type_name()
            ));
        }
        let mut keys = Vec::with_capacity(items.len());
        for x in items {
            let k = self.call(
                f.clone(),
                VecData {
                    items: vec![x.clone()],
                    names: None,
                },
            )?;
            if let Value::Nothing = k {
                return err(format!("{name}: the \"key\" function returned nothing"));
            }
            keys.push(k);
        }
        if !builtins::all_num_or_all_str(&keys) {
            return err(format!(
                "{name}: the \"key\" function must return all num or all str"
            ));
        }
        Ok(keys)
    }

    fn write_str(&mut self, s: &LStr) -> std::io::Result<()> {
        match s {
            LStr::Ascii(a) => self.out.write_all(a.as_bytes()),
            LStr::Wide(_) => self.out.write_all(s.to_string_lossless().as_bytes()),
        }
    }

    /// tostr(x)。func は Error（仕様 3）。
    fn to_str(&self, v: &Value, nested: bool) -> LigResult<String> {
        Ok(match v {
            Value::Num(n) => num::num_to_str(*n),
            // ベクトルの中の str は "..." で囲む（仕様 3）
            Value::Str(s) if nested => quote_str(s),
            Value::Str(s) => s.to_string_lossless(),
            Value::Bool(b) => (if *b { "true" } else { "false" }).to_string(),
            Value::Sym(id) => self.sym_names[*id as usize].clone(),
            Value::Vec(data) => {
                let mut parts = Vec::with_capacity(data.items.len());
                for (i, item) in data.items.iter().enumerate() {
                    let text = self.to_str(item, true)?;
                    // 名前も "..." で囲む（仕様 3、#41）
                    parts.push(match data.name(i) {
                        Some(n) => format!("{}: {}", quote_str(n), text),
                        None => text,
                    });
                }
                format!("[{}]", parts.join(", "))
            }
            Value::Builtin(_) | Value::Nothing => {
                return Err(LigError::new("tostr: a func cannot be converted to str"));
            }
        })
    }
}

/// 条件に使える値は bool と、整数の 0・1 だけ（仕様 7）。
fn truth(v: &Value) -> R<bool> {
    match v {
        Value::Bool(b) => Ok(*b),
        Value::Num(Num::Int(0)) => Ok(false),
        Value::Num(Num::Int(1)) => Ok(true),
        other => err(format!(
            "a condition must be bool, 0 or 1, got {}",
            other.type_name()
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lexer::tokenize;
    use crate::parser::parse;

    /// プログラムを実行し、標準出力と Error の文を返す。
    fn run(src: &str) -> (String, Option<String>) {
        let program = parse(tokenize(src).unwrap()).unwrap();
        let Ok(compiled) = compile(&program) else {
            panic!("not implemented: {src}");
        };
        let mut out = Vec::new();
        let r = Interp::new(&mut out, false).run(compiled);
        (
            String::from_utf8(out).unwrap(),
            r.err().map(|e| e.to_string()),
        )
    }

    #[test]
    fn prints_values() {
        let (out, e) =
            run("x = [\"a\": 1, 2.5, \"s\\n\"]\nprint(tostr(x))\nprint(tostr(x[\"a\"] + 1))\n");
        assert_eq!(out, "[\"a\": 1, 2.5, \"s\\n\"]\n2\n");
        assert_eq!(e, None);
    }

    #[test]
    fn updates_in_place_and_keeps_copies() {
        let (out, _) = run(
            "a = [1]\nb = a\na = append(a, count(a))\na = set(a, 0, 9)\nprint(tostr([a, b]))\n",
        );
        assert_eq!(out, "[[9, 1], [1]]\n");
        let (out, _) =
            run("s = \"ab\"\nt = s\ns = append(s, \"猫\")\ns = set(s, 0, \"x\")\nprint(s + t)\n");
        assert_eq!(out, "xb猫ab\n");
    }

    #[test]
    fn string_and_vector_functions() {
        let (out, e) = run(concat!(
            "print(tostr([split(\"a,,b\", \",\"), join([\"x\", \"y\"], \"-\"), find(\"日本語\", \"語\")]))\n",
            "print(tostr([replace(\"abab\", \"ab\", \"c\"), trim(\"\\u{3000} a \\n\"), upper(\"ß\")]))\n",
            "print(tostr(sort([\"b\": 2, \"a\": 1], \"key\": abs)))\n",
            "print(tostr([min(\"cab\"), max([1, 2.5]), sum([1, 2.5]), reverse(\"ab\")]))\n",
            "print(tostr([floor(-2.5), ceil(-2.5), round(-2.5), round(2.5), sqrt(4)]))\n",
        ));
        assert_eq!(e, None);
        assert_eq!(
            out,
            concat!(
                "[[\"a\", \"\", \"b\"], \"x-y\", 2]\n",
                "[\"cc\", \"a\", \"SS\"]\n",
                "[\"a\": 1, \"b\": 2]\n",
                "[\"a\", 2.5, 3.5, \"ba\"]\n",
                "[-3, -2, -3, 3, 2.0]\n",
            )
        );
        let (_, e) = run("x = sort([3, 1], abs)\n");
        assert_eq!(
            e.as_deref(),
            Some("sort: pass the function by name, e.g. sort(v, \"key\": f) (line 1)")
        );
        let (_, e) = run("x = min([])\n");
        assert_eq!(e.as_deref(), Some("min: the vec is empty (line 1)"));
    }

    #[test]
    fn random_like_spec() {
        let (out, _) = run(concat!(
            "seed(1)\n",
            "print(tostr([randint(1, 100), randint(1, 100), randint(1, 100), randint(1, 100), randint(1, 100)]))\n",
            "seed(1)\n",
            "print(tostr(random()))\n",
        ));
        assert_eq!(out, "[58, 23, 1, 84, 72]\n0.7029218331588505\n");
    }

    #[test]
    fn error_lines_like_python() {
        // いちばん内側の式の節の行
        let (out, e) = run("print(\"a\")\nx = [1,\n  2 / 0]\n");
        assert_eq!(out, "a\n");
        assert_eq!(e.as_deref(), Some("division by zero (line 3)"));
        // その場で変える文でも、Error の行と値は変えない
        let (out, e) = run("a = [1]\na = set(a, 5, 0)\n");
        assert_eq!(out, "");
        assert_eq!(
            e.as_deref(),
            Some("index 5 is out of range (length 1) (line 2)")
        );
        let (_, e) = run("a = append(a, 1)\n");
        assert_eq!(
            e.as_deref(),
            Some("the variable 'a' has no value yet (line 1)")
        );
        let (_, e) = run("print = 1\n");
        assert_eq!(
            e.as_deref(),
            Some("'print' is a built-in name and cannot be a variable (line 1)")
        );
        let (_, e) = run("x = print(\"a\")\n");
        assert_eq!(
            e.as_deref(),
            Some("the expression returned nothing (line 1)")
        );
    }
}
