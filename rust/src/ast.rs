//! 構文木の節（Python 版の ast.py と同じ形）。

use crate::num::Num;

/// 演算子の置き方（仕様 6）。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Fixity {
    Infix,
    Prefix,
    Postfix,
    Comparison,
}

impl Fixity {
    pub fn name(self) -> &'static str {
        match self {
            Fixity::Infix => "infix",
            Fixity::Prefix => "prefix",
            Fixity::Postfix => "postfix",
            Fixity::Comparison => "comparison",
        }
    }
}

/// 式。line は Python 版の節と同じ字句の行、span は読んだ字句の範囲（始め, 終わり）。
#[derive(Debug, Clone, PartialEq)]
pub struct Expr {
    pub kind: ExprKind,
    pub line: u32,
    pub span: Option<(usize, usize)>,
}

#[derive(Debug, Clone, PartialEq)]
pub enum ExprKind {
    Number(Num),
    Str(String),
    Name(String),
    Vector(Vec<Element>),
    Index {
        target: Box<Expr>,
        index: Box<IndexArg>,
    },
    Call {
        func: Box<Expr>,
        args: Vec<Element>,
        /// 引数のベクトルの行（`(` の行）
        args_line: u32,
    },
    Unary {
        op: String,
        operand: Box<Expr>,
    },
    Binary {
        op: String,
        left: Box<Expr>,
        right: Box<Expr>,
    },
    /// `1 < x < 10` のようにつながった比較
    Compare {
        ops: Vec<String>,
        operands: Vec<Expr>,
    },
    /// `and` / `or`
    Logical {
        op: String,
        left: Box<Expr>,
        right: Box<Expr>,
    },
    Not(Box<Expr>),
    /// 利用者が定義した演算子（組み込みの記号でないもの）の使用
    OpCall {
        symbol: String,
        fixity: Fixity,
        operands: Vec<Expr>,
    },
}

/// `a .. b`：両端を含む範囲。
#[derive(Debug, Clone, PartialEq)]
pub struct Range {
    pub start: Expr,
    pub end: Expr,
    pub line: u32,
}

#[derive(Debug, Clone, PartialEq)]
pub enum IndexArg {
    Single(Expr),
    Range(Range),
}

/// ベクトルや引数の要素。
#[derive(Debug, Clone, PartialEq)]
pub enum Element {
    /// label は名前付きの要素の名前を表す式（なければ None）
    Item {
        label: Option<Expr>,
        value: Expr,
        line: u32,
    },
    /// `v ...`：中身を広げる
    Spread {
        value: Expr,
        line: u32,
    },
    Range(Range),
}

/// 文。line は Python 版の節と同じ行。
#[derive(Debug, Clone, PartialEq)]
pub struct Stmt {
    pub kind: StmtKind,
    pub line: u32,
}

#[derive(Debug, Clone, PartialEq)]
pub enum StmtKind {
    Assign {
        name: String,
        value: Expr,
        exported: bool,
        outer: bool,
    },
    Expr(Expr),
    /// `if` と `elif` の組と、`else` の本体
    If {
        branches: Vec<(Expr, Vec<Stmt>)>,
        orelse: Option<Vec<Stmt>>,
    },
    While {
        condition: Expr,
        body: Vec<Stmt>,
    },
    /// `for x in v`（key は None）と `for k:v in point`
    For {
        key: Option<String>,
        key_line: u32,
        name: String,
        iterable: Expr,
        body: Vec<Stmt>,
    },
    Break,
    Next,
    FunctionDef {
        name: String,
        sets: Vec<String>,
        params: Vec<String>,
        body: Vec<Stmt>,
        exported: bool,
    },
    /// 1つの値だけの定義 `fact(0) = 1`
    ValueDef {
        name: String,
        args: Vec<Element>,
        args_line: u32,
        value: Expr,
        outer: bool,
    },
    Return(Option<Expr>),
    OperatorDef {
        symbol: String,
        fixity: Fixity,
        sets: Vec<String>,
        params: Vec<String>,
        body: Vec<Stmt>,
        exported: bool,
    },
    /// 1つの値だけの演算子の定義（`[] + [] = []`、`- [] = 0`）
    OpValueDef {
        symbol: String,
        fixity: Fixity,
        operands: Vec<Expr>,
        value: Expr,
    },
}

#[derive(Debug, Clone, PartialEq)]
pub struct Program {
    pub body: Vec<Stmt>,
    /// ファイルの先頭の import（パス, 行）
    pub imports: Vec<(String, u32)>,
}
