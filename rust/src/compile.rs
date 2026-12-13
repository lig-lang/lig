//! 実行前に作る表（docs/performance.md の3章）。
//!
//! 名前の節点を、組み込み・変数の置き場所（何段外の、何番目）・関数・記号の定数の
//! どれか1つに変え、式と文を実行の手順にする。実行中に名前で表を引かない。
//! 名前が何を指すかは、実行前の検査（resolver.rs）で決めた見える範囲から引く。

use std::collections::HashMap;
use std::rc::Rc;

use crate::ast::{self, Element, Expr, ExprKind, Fixity, IndexArg, Program, Range, StmtKind};
use crate::builtins::Builtin;
use crate::error::LigError;
use crate::names;
use crate::resolver::{Scope, Scopes, resolve, stmt_key};
use crate::value::{LStr, SymId, Value};

/// まだ Rust 版で実行できないもの（後の段階で作る）。
pub struct NotImplemented(pub String);

/// 実行前の表を作るときの失敗：実行前の Error（Python 版の検査と同じ）か、まだ作って
/// いないもの。
pub enum CompileFail {
    Lig(LigError),
    NotImplemented(NotImplemented),
}

impl From<LigError> for CompileFail {
    fn from(e: LigError) -> Self {
        CompileFail::Lig(e)
    }
}

impl From<NotImplemented> for CompileFail {
    fn from(n: NotImplemented) -> Self {
        CompileFail::NotImplemented(n)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    Pow,
}

impl BinOp {
    pub fn symbol(self) -> &'static str {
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
pub enum CmpOp {
    Eq,
    Ne,
    Lt,
    Gt,
    Le,
    Ge,
    /// 利用者が comparison で定義した記号・言葉（演算子の表の番号）
    User(usize),
}

impl CmpOp {
    pub fn symbol(self) -> &'static str {
        match self {
            CmpOp::Eq => "==",
            CmpOp::Ne => "!=",
            CmpOp::Lt => "<",
            CmpOp::Gt => ">",
            CmpOp::Le => "<=",
            CmpOp::Ge => ">=",
            CmpOp::User(_) => "?",
        }
    }
}

/// 変数の置き場所：何段外の frame の、何番目か。name は Error の文に使う。
#[derive(Debug, Clone)]
pub struct Place {
    pub depth: usize,
    pub slot: usize,
    pub name: Rc<str>,
}

/// 利用者の関数の名前が指すもの。depth 段外の frame で見つかり、定義の並びは、そこから
/// 外へ chain の (さらに何段外か, 置き場所の番号) の順に集める（Python 版の definitions_of）。
#[derive(Debug)]
pub struct FuncName {
    pub name: Rc<str>,
    pub depth: usize,
    pub chain: Vec<(usize, usize)>,
}

/// 関数の定義（`function 名前(集合…) as (名前…)`）。本体の変数の置き場所は、
/// 引数が先頭から順に並ぶ。
pub struct FuncCode {
    /// この定義を書いたファイル（実行するファイルの番号。仕様 11）
    pub module: usize,
    pub exported: bool,
    pub sets: Vec<String>,
    pub params: Vec<String>,
    pub n_vars: usize,
    pub n_funcs: usize,
    pub body: Vec<Stmt>,
}

/// 実行の手順（式）。line は Python 版の節と同じ行。
pub struct Code {
    pub op: Op,
    pub line: u32,
}

pub enum Op {
    Const(Value),
    /// 集合の名前は値ではない（仕様 2）
    SetName(String),
    Local(Place),
    /// 読み込んだファイルが export した変数。読むたびに、そのファイルの今の値を見る（仕様 11）
    Imported {
        module: usize,
        slot: usize,
        name: Rc<str>,
    },
    /// 利用者の関数の名前（仕様 5）
    Func(Rc<FuncName>),
    Vector(Vec<CElem>),
    Index(Box<Code>, Box<CIndex>),
    Call(Box<Code>, Vec<CElem>),
    /// 前置きの `-`（true）・`+`。演算子の表の番号は、利用者の定義があるときだけ
    Unary(bool, Option<usize>, Box<Code>),
    Binary(BinOp, Option<usize>, Box<Code>, Box<Code>),
    /// 比較の並び。組み込みの記号にも、利用者の定義があれば表の番号を持つ
    Compare(Vec<(CmpOp, Option<usize>)>, Vec<Code>),
    /// 利用者の記号・言葉の演算子（演算子の表の番号）
    Operator(usize, Vec<Code>),
    And(Box<Code>, Box<Code>),
    Or(Box<Code>, Box<Code>),
    Not(Box<Code>),
}

pub enum CElem {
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

pub enum CIndex {
    Single(Code),
    Range(Code, Code),
}

pub enum Target {
    Place(Place),
    /// 組み込みの名前への `=`。値を計算した後で Error（Python 版の assign）
    Reserved(String),
}

pub enum Stmt {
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
        place: Place,
        func: Builtin,
        rest: Vec<Code>,
        /// 右辺の x の節の行と、呼び出しの節の行
        name_line: u32,
        call_line: u32,
        line: u32,
    },
    /// `s = s + t`。s がほかで使われていなければ、その場で後ろに足す（5章）。
    /// 利用者が `+` を定義したファイルでは使わない。
    Concat {
        place: Place,
        rest: Code,
        /// 右辺の s の節の行と、`+` の節の行
        name_line: u32,
        plus_line: u32,
        line: u32,
    },
    If {
        branches: Vec<(Code, Vec<Stmt>)>,
        orelse: Option<Vec<Stmt>>,
        line: u32,
    },
    While {
        condition: Code,
        body: Vec<Stmt>,
        line: u32,
    },
    For {
        key: Option<usize>,
        name: usize,
        iterable: Code,
        body: Vec<Stmt>,
        line: u32,
    },
    Break {
        line: u32,
    },
    Next {
        line: u32,
    },
    /// 関数の定義を、今の範囲の slot 番目の関数に足す
    FunctionDef {
        slot: usize,
        code: Rc<FuncCode>,
        line: u32,
    },
    /// 1つの値だけの定義を、depth 段外の範囲の slot 番目の関数に足す
    ValueDef {
        depth: usize,
        slot: usize,
        args: Vec<CElem>,
        value: Code,
        line: u32,
    },
    Return {
        value: Option<Code>,
        line: u32,
    },
}

impl Stmt {
    pub fn line(&self) -> u32 {
        match self {
            Stmt::Assign { line, .. }
            | Stmt::Expr { line, .. }
            | Stmt::Update { line, .. }
            | Stmt::Concat { line, .. }
            | Stmt::If { line, .. }
            | Stmt::While { line, .. }
            | Stmt::For { line, .. }
            | Stmt::FunctionDef { line, .. }
            | Stmt::ValueDef { line, .. }
            | Stmt::Return { line, .. }
            | Stmt::Break { line }
            | Stmt::Next { line } => *line,
        }
    }
}

/// 演算子の定義（仕様 6）。実行前に、書いた順にまとめて登録する。
pub enum OpReg {
    Func {
        id: usize,
        code: Rc<FuncCode>,
        line: u32,
    },
    /// 1つの値だけの定義。左辺の引数と右辺は、登録するときに計算する
    Value {
        id: usize,
        operands: Vec<Code>,
        value: Code,
        line: u32,
    },
}

/// 実行前に作る表。
pub struct Compiled {
    /// 演算子の表：番号 → (記号, 置き方)
    pub op_keys: Vec<(String, Fixity)>,
    pub op_regs: Vec<OpReg>,
    pub stmts: Vec<Stmt>,
    /// ファイルの最上位の変数と関数の数
    pub n_vars: usize,
    pub n_funcs: usize,
    /// ファイルの最上位の見える範囲（読み込む側が、export した名前の置き場所を引く）
    pub top: Rc<Scope>,
    /// 読み込んだ関数の名前（読み込んだ名前の frame の置き場所の順）
    pub imported_functions: Vec<String>,
}

/// 記号の名前の表。ファイルをまたいで同じ番号にする（記号は名前で比べるため）。
#[derive(Default)]
pub struct Symbols {
    ids: HashMap<String, SymId>,
    pub names: Vec<String>,
}

impl Symbols {
    fn id(&mut self, name: &str) -> SymId {
        if let Some(id) = self.ids.get(name) {
            return *id;
        }
        let id = self.names.len() as SymId;
        self.ids.insert(name.to_string(), id);
        self.names.push(name.to_string());
        id
    }
}

/// 読み込んだファイルの名前（仕様 11）。
pub struct ImportCtx {
    /// このファイルの番号
    pub module: usize,
    /// 読み込んだ名前の範囲（最上位のさらに外側）
    pub scope: Rc<Scope>,
    /// 読み込んだ変数の名前 → (export したファイルの番号, その最上位の置き場所)
    pub var_homes: HashMap<String, (usize, usize)>,
    /// 読み込んだファイルの演算子のうち、このファイルで使えるもの
    pub op_keys: Vec<(String, Fixity)>,
}

struct Compiler<'a> {
    module: usize,
    var_homes: &'a HashMap<String, (usize, usize)>,
    scopes: Scopes,
    /// 今読んでいる範囲
    scope: Rc<Scope>,
    /// 演算子の表：(記号, 置き方) → 番号
    op_ids: HashMap<(String, Fixity), usize>,
    op_keys: Vec<(String, Fixity)>,
    /// ファイルの中で定義（または1つの値だけの定義）がある演算子
    op_defined: Vec<bool>,
    syms: &'a mut Symbols,
}

pub fn compile(
    program: &Program,
    ctx: &ImportCtx,
    syms: &mut Symbols,
) -> Result<Compiled, CompileFail> {
    // 実行前の検査（Python 版の resolver）。Error なら、何も実行しない。
    let (top, scopes) = resolve(&program.body, ctx.scope.clone()).map_err(CompileFail::Lig)?;
    let mut c = Compiler {
        module: ctx.module,
        var_homes: &ctx.var_homes,
        scopes,
        scope: top.clone(),
        op_ids: HashMap::new(),
        op_keys: Vec::new(),
        op_defined: Vec::new(),
        syms,
    };
    // 読み込んだ演算子も、この表の番号で使う（実行前に登録する。仕様 11）
    for (symbol, fixity) in &ctx.op_keys {
        let id = c.op_id(symbol, *fixity);
        c.op_defined[id] = true;
    }
    // 演算子は、使う式より先に表の番号を決める（実行前にまとめて登録する。仕様 6）
    for s in &program.body {
        if let StmtKind::OperatorDef { symbol, fixity, .. }
        | StmtKind::OpValueDef { symbol, fixity, .. } = &s.kind
        {
            let id = c.op_id(symbol, *fixity);
            c.op_defined[id] = true;
        }
    }
    let op_regs = c.operators(&program.body)?;
    let stmts = c.block(&program.body)?;
    Ok(Compiled {
        op_keys: c.op_keys,
        op_regs,
        stmts,
        n_vars: top.variables.len(),
        n_funcs: top.functions.len(),
        imported_functions: ctx.scope.functions.clone(),
        top,
    })
}

fn not_yet<T>(what: &str) -> Result<T, NotImplemented> {
    Err(NotImplemented(what.to_string()))
}

/// 名前が指すもの（Python 版の eval_Name と同じ順で、見える範囲をたどって決める）。
enum Resolved {
    Variable(Place),
    Function(FuncName),
    Imported(usize, usize),
    Symbol,
}

impl Compiler<'_> {
    fn block(&mut self, body: &[ast::Stmt]) -> Result<Vec<Stmt>, NotImplemented> {
        let mut out = Vec::with_capacity(body.len());
        for s in body {
            if matches!(
                s.kind,
                StmtKind::OperatorDef { .. } | StmtKind::OpValueDef { .. }
            ) {
                continue; // 実行前に登録済み
            }
            out.push(self.stmt(s)?);
        }
        Ok(out)
    }

    fn op_id(&mut self, symbol: &str, fixity: Fixity) -> usize {
        let key = (symbol.to_string(), fixity);
        if let Some(&id) = self.op_ids.get(&key) {
            return id;
        }
        let id = self.op_keys.len();
        self.op_ids.insert(key.clone(), id);
        self.op_keys.push(key);
        self.op_defined.push(false);
        id
    }

    /// 組み込みの記号の演算子に、利用者の定義があれば、その番号。
    fn defined_op(&self, symbol: &str, fixity: Fixity) -> Option<usize> {
        self.op_ids
            .get(&(symbol.to_string(), fixity))
            .copied()
            .filter(|&id| self.op_defined[id])
    }

    /// 演算子の定義を、書いた順に集める（ファイルの最上位だけに書ける）。
    fn operators(&mut self, body: &[ast::Stmt]) -> Result<Vec<OpReg>, NotImplemented> {
        let mut out = Vec::new();
        for s in body {
            match &s.kind {
                StmtKind::OperatorDef {
                    symbol,
                    fixity,
                    sets,
                    params,
                    body,
                    exported,
                } => {
                    let id = self.op_id(symbol, *fixity);
                    let code = self.function_code(s, sets, params, body, *exported)?;
                    out.push(OpReg::Func {
                        id,
                        code,
                        line: s.line,
                    });
                }
                StmtKind::OpValueDef {
                    symbol,
                    fixity,
                    operands,
                    value,
                } => {
                    let id = self.op_id(symbol, *fixity);
                    let mut codes = Vec::new();
                    for o in operands {
                        codes.push(self.expr(o)?);
                    }
                    out.push(OpReg::Value {
                        id,
                        operands: codes,
                        value: self.expr(value)?,
                        line: s.line,
                    });
                }
                _ => {}
            }
        }
        Ok(out)
    }

    /// 関数・演算子の本体を、その範囲の表で実行の手順にする。
    fn function_code(
        &mut self,
        s: &ast::Stmt,
        sets: &[String],
        params: &[String],
        body: &[ast::Stmt],
        exported: bool,
    ) -> Result<Rc<FuncCode>, NotImplemented> {
        let inner = self.scopes[&stmt_key(s)].clone();
        let saved = std::mem::replace(&mut self.scope, inner.clone());
        let body = self.block(body);
        self.scope = saved;
        Ok(Rc::new(FuncCode {
            module: self.module,
            exported,
            sets: sets.to_vec(),
            params: params.to_vec(),
            n_vars: inner.variables.len(),
            n_funcs: inner.functions.len(),
            body: body?,
        }))
    }

    fn own_place(&self, name: &str) -> Place {
        Place {
            depth: 0,
            slot: self.scope.variable_slot(name).unwrap_or(0),
            name: Rc::from(name),
        }
    }

    /// `outer 名前 = 式`：いちばん近い外側の範囲の変数（for の変数を除く）。
    /// 実行前の検査で、見つかることを確かめている（仕様 5、#45 の7）。
    fn outer_place(&self, name: &str) -> Place {
        let mut depth = 1;
        let mut s = self.scope.parent.clone();
        while let Some(scope) = s {
            if !scope.loop_variables.contains(name)
                && let Some(slot) = scope.variable_slot(name)
            {
                return Place {
                    depth,
                    slot,
                    name: Rc::from(name),
                };
            }
            s = scope.parent.clone();
            depth += 1;
        }
        self.own_place(name)
    }

    /// `outer 関数名(値) = 式`：いちばん近い外側の範囲の関数（仕様 5、#45 の7）。
    fn outer_function(&self, name: &str) -> (usize, usize) {
        let mut depth = 1;
        let mut s = self.scope.parent.clone();
        while let Some(scope) = s {
            if let Some(slot) = scope.function_slot(name) {
                return (depth, slot);
            }
            s = scope.parent.clone();
            depth += 1;
        }
        (0, 0)
    }

    fn stmt(&mut self, s: &ast::Stmt) -> Result<Stmt, NotImplemented> {
        match &s.kind {
            StmtKind::Assign {
                name, value, outer, ..
            } => {
                if *outer {
                    return Ok(Stmt::Assign {
                        target: Target::Place(self.outer_place(name)),
                        value: self.expr(value)?,
                        line: s.line,
                    });
                }
                if let Some(update) = self.update(name, value, s.line)? {
                    return Ok(update);
                }
                let target = if names::is_reserved(name) {
                    Target::Reserved(name.clone())
                } else {
                    Target::Place(self.own_place(name))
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
            StmtKind::If { branches, orelse } => {
                let mut bs = Vec::with_capacity(branches.len());
                for (cond, body) in branches {
                    bs.push((self.expr(cond)?, self.block(body)?));
                }
                let orelse = match orelse {
                    Some(o) => Some(self.block(o)?),
                    None => None,
                };
                Ok(Stmt::If {
                    branches: bs,
                    orelse,
                    line: s.line,
                })
            }
            StmtKind::While { condition, body } => Ok(Stmt::While {
                condition: self.expr(condition)?,
                body: self.block(body)?,
                line: s.line,
            }),
            StmtKind::For {
                key,
                name,
                iterable,
                body,
                ..
            } => Ok(Stmt::For {
                key: key.as_ref().map(|k| self.own_place(k).slot),
                name: self.own_place(name).slot,
                iterable: self.expr(iterable)?,
                body: self.block(body)?,
                line: s.line,
            }),
            StmtKind::Break => Ok(Stmt::Break { line: s.line }),
            StmtKind::Next => Ok(Stmt::Next { line: s.line }),
            StmtKind::FunctionDef {
                name,
                sets,
                params,
                body,
                exported,
            } => {
                let code = self.function_code(s, sets, params, body, *exported)?;
                Ok(Stmt::FunctionDef {
                    slot: self.scope.function_slot(name).unwrap_or(0),
                    code,
                    line: s.line,
                })
            }
            StmtKind::ValueDef {
                name,
                args,
                value,
                outer,
                ..
            } => {
                let (depth, slot) = if *outer {
                    self.outer_function(name)
                } else {
                    (0, self.scope.function_slot(name).unwrap_or(0))
                };
                Ok(Stmt::ValueDef {
                    depth,
                    slot,
                    args: self.elements(args)?,
                    value: self.expr(value)?,
                    line: s.line,
                })
            }
            StmtKind::Return(value) => Ok(Stmt::Return {
                value: match value {
                    Some(v) => Some(self.expr(v)?),
                    None => None,
                },
                line: s.line,
            }),
            StmtKind::OperatorDef { .. } | StmtKind::OpValueDef { .. } => {
                unreachable!("operators are registered before running")
            }
        }
    }

    /// `x = append(x, …)`・`x = set(x, …)`・`x = x + t` の形なら、その場で変える文にする。
    fn update(
        &mut self,
        name: &str,
        value: &Expr,
        line: u32,
    ) -> Result<Option<Stmt>, NotImplemented> {
        if let ExprKind::Binary { op, left, right } = &value.kind
            && op == "+"
            && !names::is_reserved(name)
            && self.defined_op("+", Fixity::Infix).is_none()
            && matches!(&left.kind, ExprKind::Name(n) if n == name)
        {
            return Ok(Some(Stmt::Concat {
                place: self.own_place(name),
                rest: self.expr(right)?,
                name_line: left.line,
                plus_line: value.line,
                line,
            }));
        }
        let ExprKind::Call { func, args, .. } = &value.kind else {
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
            place: self.own_place(name),
            func,
            rest,
            name_line,
            call_line: value.line,
            line,
        }))
    }

    fn sym(&mut self, name: &str) -> SymId {
        self.syms.id(name)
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
            ExprKind::Unary { op, operand } => Op::Unary(
                op == "-",
                self.defined_op(op, Fixity::Prefix),
                Box::new(self.expr(operand)?),
            ),
            ExprKind::Binary { op, left, right } => {
                let op = match op.as_str() {
                    "+" => BinOp::Add,
                    "-" => BinOp::Sub,
                    "*" => BinOp::Mul,
                    "/" => BinOp::Div,
                    "%" => BinOp::Rem,
                    _ => BinOp::Pow,
                };
                Op::Binary(
                    op,
                    self.defined_op(op.symbol(), Fixity::Infix),
                    Box::new(self.expr(left)?),
                    Box::new(self.expr(right)?),
                )
            }
            ExprKind::Compare { ops, operands } => {
                let mut cops = Vec::with_capacity(ops.len());
                for o in ops {
                    let op = match o.as_str() {
                        "==" => CmpOp::Eq,
                        "!=" => CmpOp::Ne,
                        "<" => CmpOp::Lt,
                        ">" => CmpOp::Gt,
                        "<=" => CmpOp::Le,
                        ">=" => CmpOp::Ge,
                        _ => CmpOp::User(self.op_id(o, Fixity::Comparison)),
                    };
                    let id = match op {
                        CmpOp::User(id) => Some(id),
                        _ => self.defined_op(o, Fixity::Comparison),
                    };
                    cops.push((op, id));
                }
                let ops = cops;
                let mut codes = Vec::new();
                for o in operands {
                    codes.push(self.expr(o)?);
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
            ExprKind::OpCall {
                symbol,
                fixity,
                operands,
            } => {
                let id = self.op_id(symbol, *fixity);
                let mut codes = Vec::with_capacity(operands.len());
                for o in operands {
                    codes.push(self.expr(o)?);
                }
                Op::Operator(id, codes)
            }
        };
        Ok(Code { op, line: e.line })
    }

    /// 見える範囲を内側から外へたどる（Python 版の eval_Name と同じ）。
    ///
    /// 外の範囲の for の変数は、関数や演算子の中からは見えない（仕様 5、#28）。
    /// 同じ範囲では、関数の名前を変数より先に見る。
    fn resolve_name(&self, name: &str) -> Resolved {
        let mut depth = 0;
        let mut s = Some(self.scope.clone());
        while let Some(scope) = s {
            if depth > 0 && scope.loop_variables.contains(name) {
                s = scope.parent.clone();
                depth += 1;
                continue;
            }
            if scope.has_function(name) {
                // 定義の並びは、見つけた範囲から外へ、その名前の関数をもつ範囲から集める
                let mut chain = Vec::new();
                let mut up = 0;
                let mut t = Some(scope);
                while let Some(sc) = t {
                    if let Some(slot) = sc.function_slot(name) {
                        chain.push((up, slot));
                    }
                    t = sc.parent.clone();
                    up += 1;
                }
                return Resolved::Function(FuncName {
                    name: Rc::from(name),
                    depth,
                    chain,
                });
            }
            if scope.imported
                && scope.has_variable(name)
                && let Some(&(module, slot)) = self.var_homes.get(name)
            {
                return Resolved::Imported(module, slot);
            }
            if let Some(slot) = scope.variable_slot(name) {
                return Resolved::Variable(Place {
                    depth,
                    slot,
                    name: Rc::from(name),
                });
            }
            s = scope.parent.clone();
            depth += 1;
        }
        Resolved::Symbol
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
        match self.resolve_name(name) {
            Resolved::Variable(place) => Ok(Op::Local(place)),
            Resolved::Function(f) => Ok(Op::Func(Rc::new(f))),
            Resolved::Imported(module, slot) => Ok(Op::Imported {
                module,
                slot,
                name: Rc::from(name),
            }),
            Resolved::Symbol => Ok(Op::Const(Value::Sym(self.sym(name)))),
        }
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
