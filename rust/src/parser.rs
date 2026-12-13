//! 構文解析：字句の並びから構文木を作る（Python 版の parser.py と同じ動き）。
//!
//! Error の文と行番号も Python 版とそろえる。
//!
//! 入れ子の深さ：仕様は「少なくとも1万段までは動く。超えたら Error」とだけ決めている
//! （#21 の B9）。正確な段数は処理系ごとに違ってよい。ここでは、関数の呼び出しを
//! 1歩と数えて上限を決め、どの書き方でも1万段を超えて読めるようにする。超えたときの
//! Error の文は Python 版と同じにする。

use std::collections::{HashMap, HashSet};

#[cfg(test)]
use crate::ast::Program;
use crate::ast::{Element, Expr, ExprKind, Fixity, IndexArg, Range, Stmt, StmtKind};
use crate::error::{LigError, py_repr};
use crate::lexer::{Kind, Token, TokenValue};
use crate::names::{is_constant, is_keyword, is_reserved};

/// 引数で範囲を示す集合（仕様 3）。
const SETS: [&str; 6] = ["num", "str", "bool", "func", "vec", "sym"];
const COMPARE_OPS: [&str; 6] = ["==", "!=", "<", ">", "<=", ">="];

/// 要素への代入の Error。左辺が要素の取り出しとして読めたときは、演算子の定義を勧める
/// 文に差し替えない（#81）。
const ELEMENT_ASSIGN_ERROR: &str = "cannot assign to an element; use set(a, n, v)";

/// 利用者が定義できる組み込みの記号と置き方（仕様 6）。強さは組み込みのまま。
fn definable_builtin(fixity: Fixity, symbol: &str) -> bool {
    match fixity {
        Fixity::Infix => matches!(symbol, "+" | "-" | "*" | "/" | "%" | "^"),
        Fixity::Prefix => matches!(symbol, "+" | "-"),
        Fixity::Postfix => false,
        // 比較は comparison で定義する。== と != はすべての値どうしで組み込みが扱う。
        Fixity::Comparison => matches!(symbol, "<" | ">" | "<=" | ">="),
    }
}

/// 構文解析の関数の呼び出しの数の上限。いちばん歩数を使う書き方（`f([…])` の入れ子は
/// 1段約30歩）でも1万段を超えて読め、スタック（4 GiB）にも余裕がある。
const RECURSION_LIMIT: usize = 400_000;
const BASE_FRAMES: usize = 0;

/// 構文解析の失敗。入れ子が深すぎるとき（Python 版の RecursionError に当たる）は、LigError と
/// 分けて扱う（読み方を試す所では捕まえず、文の所で Error にする）。
#[derive(Debug)]
pub enum Fail {
    Lig(LigError),
    Deep,
}

impl From<LigError> for Fail {
    fn from(e: LigError) -> Self {
        Fail::Lig(e)
    }
}

type PResult<T> = Result<T, Fail>;

pub type UserOps = HashMap<String, HashSet<Fixity>>;

/// ファイル全体を読む。import は先頭の並びとして返す（テスト用。実行では
/// modules.rs が import をたどりながら読む）。
#[cfg(test)]
pub fn parse(tokens: Vec<Token>) -> Result<Program, LigError> {
    parse_with_limit(tokens, RECURSION_LIMIT)
}

#[cfg(test)]
fn parse_with_limit(tokens: Vec<Token>, limit: usize) -> Result<Program, LigError> {
    let mut p = Parser::new(tokens);
    p.frame_limit = limit;
    let imports = match p.parse_imports() {
        Ok(v) => v,
        Err(Fail::Lig(e)) => return Err(e),
        Err(Fail::Deep) => return Err(LigError::new("the program is nested too deeply")),
    };
    let body = p.parse_program()?;
    Ok(Program { body, imports })
}

fn token_display(t: &Token) -> String {
    if !t.text.is_empty() {
        return t.text.clone();
    }
    match &t.value {
        TokenValue::Text(s) => s.clone(),
        TokenValue::None => "None".to_string(),
        TokenValue::Num(_) => String::new(),
    }
}

/// 字句の並びを、ソースに近い形の文字列にする（Error で式を示すため）。
pub fn tokens_text(tokens: &[Token]) -> String {
    let mut out = String::new();
    let mut prev: Option<&Token> = None;
    for t in tokens {
        if let Some(p) = prev {
            let p_open = p.kind == Kind::Delim && matches!(p.text_value(), "(" | "[");
            let t_close = t.kind == Kind::Delim && matches!(t.text_value(), ")" | "]" | "," | ":");
            let t_open = t.kind == Kind::Delim
                && matches!(t.text_value(), "(" | "[")
                && (matches!(p.kind, Kind::Name | Kind::Number | Kind::String)
                    || (p.kind == Kind::Delim && matches!(p.text_value(), ")" | "]")));
            if !(p_open || t_close || t_open) {
                out.push(' ');
            }
        }
        out.push_str(&token_display(t));
        prev = Some(t);
    }
    out
}

fn is_operator_node(e: &Expr) -> bool {
    matches!(
        e.kind,
        ExprKind::Binary { .. }
            | ExprKind::Unary { .. }
            | ExprKind::OpCall { .. }
            | ExprKind::Compare { .. }
            | ExprKind::Logical { .. }
            | ExprKind::Not(_)
    )
}

/// 読み方の1つを、演算子のまとまりごとに括弧を付けて文字列にする（仕様 6）。
pub fn render_reading(node: &Expr, tokens: &[Token], top: bool) -> String {
    if !is_operator_node(node) {
        return match node.span {
            Some((a, b)) => tokens_text(&tokens[a..b]),
            None => "…".to_string(),
        };
    }
    let r = |child: &Expr| render_reading(child, tokens, false);
    let text = match &node.kind {
        ExprKind::Binary { op, left, right } => format!("{} {} {}", r(left), op, r(right)),
        ExprKind::Unary { op, operand } => format!("{} {}", op, r(operand)),
        ExprKind::OpCall {
            symbol,
            fixity,
            operands,
        } => match fixity {
            Fixity::Infix => format!("{} {} {}", r(&operands[0]), symbol, r(&operands[1])),
            Fixity::Prefix => format!("{} {}", symbol, r(&operands[0])),
            _ => format!("{} {}", r(&operands[0]), symbol),
        },
        ExprKind::Compare { ops, operands } => {
            let mut parts = vec![r(&operands[0])];
            for (op, operand) in ops.iter().zip(&operands[1..]) {
                parts.push(op.clone());
                parts.push(r(operand));
            }
            parts.join(" ")
        }
        ExprKind::Logical { op, left, right } => format!("{} {} {}", r(left), op, r(right)),
        ExprKind::Not(operand) => format!("not {}", r(operand)),
        _ => unreachable!(),
    };
    if top { text } else { format!("({text})") }
}

/// 実行前の登録のため、最上位の `operator` の定義から、記号と置き方を集める。
///
/// 式を読む前に、どの語が演算子かを知る必要がある（`a dot b`）。書き方の誤りは
/// ここでは見ず、本来の構文解析で Error にする。
/// (名前, 置き方) → 最初に定義した行 も返す（名前の重なりの Error に使う。#88）。
pub fn scan_operators_with_lines(tokens: &[Token]) -> (UserOps, HashMap<(String, Fixity), u32>) {
    let mut lines: HashMap<(String, Fixity), u32> = HashMap::new();
    let mut found: UserOps = HashMap::new();
    let mut level: i64 = 0;
    let at = |k: usize, kind: Kind, value: &str| k < tokens.len() && tokens[k].is(kind, value);
    for (i, t) in tokens.iter().enumerate() {
        if t.kind == Kind::Indent {
            level += 1;
        } else if t.kind == Kind::Dedent {
            level -= 1;
        }
        if level != 0
            || !(t.kind == Kind::Name && matches!(t.text_value(), "operator" | "comparison"))
        {
            continue;
        }
        let mut k = i as i64 - 1;
        if k >= 0 && tokens[k as usize].is(Kind::Name, "export") {
            k -= 1; // `export operator …`（仕様 11）
        }
        if k >= 0 && !matches!(tokens[k as usize].kind, Kind::Newline | Kind::Dedent) {
            continue;
        }
        let (sym, fixity) = if at(i + 1, Kind::Delim, "(") && at(i + 3, Kind::Delim, ")") {
            let Some(sym) = tokens.get(i + 4) else {
                continue;
            };
            if !matches!(sym.kind, Kind::Name | Kind::Op) {
                continue;
            }
            let mut fixity = if at(i + 5, Kind::Delim, "(") {
                Fixity::Infix
            } else {
                Fixity::Postfix
            };
            if t.text_value() == "comparison" {
                fixity = Fixity::Comparison;
            }
            (sym, fixity)
        } else if i + 1 < tokens.len()
            && matches!(tokens[i + 1].kind, Kind::Name | Kind::Op)
            && at(i + 2, Kind::Delim, "(")
        {
            (&tokens[i + 1], Fixity::Prefix)
        } else {
            continue;
        };
        if sym.kind == Kind::Name && !is_keyword(sym.text_value()) {
            found
                .entry(sym.text_value().to_string())
                .or_default()
                .insert(fixity);
            lines
                .entry((sym.text_value().to_string(), fixity))
                .or_insert(t.line);
        }
    }
    (found, lines)
}

/// 演算子になれない名前（組み込みの名前・集合の名前・構文の語）
fn not_operator_name(name: &str) -> bool {
    is_reserved(name)
}

/// 左辺を値のまとまりに分ける。まとまりは (始め, 終わり)。分けられなければ None。
fn chunks(tokens: &[Token], start: usize, end: usize) -> Option<Vec<(usize, usize)>> {
    let mut out = Vec::new();
    let mut i = start;
    while i < end {
        let t = &tokens[i];
        let first = i;
        if matches!(t.kind, Kind::Number | Kind::String | Kind::Name) {
            i += 1;
        } else if t.kind == Kind::Delim && matches!(t.text_value(), "(" | "[") {
            i = skip_group(tokens, i, end)?;
        } else {
            return None;
        }
        while i < end
            && tokens[i].kind == Kind::Delim
            && matches!(tokens[i].text_value(), "(" | "[")
        {
            i = skip_group(tokens, i, end)?;
        }
        out.push((first, i));
    }
    Some(out)
}

fn skip_group(tokens: &[Token], mut i: usize, end: usize) -> Option<usize> {
    let mut depth = 0i64;
    while i < end {
        let t = &tokens[i];
        if t.kind == Kind::Delim && matches!(t.text_value(), "(" | "[") {
            depth += 1;
        } else if t.kind == Kind::Delim && matches!(t.text_value(), ")" | "]") {
            depth -= 1;
            if depth == 0 {
                return Some(i + 1);
            }
        }
        i += 1;
    }
    None
}

/// Error の文に出す定義の例のために、値の書き方から集合を選ぶ。
fn guess_set(token: &Token) -> &'static str {
    match token.kind {
        Kind::Number => "num",
        Kind::String => "str",
        Kind::Delim if token.text_value() == "[" => "vec",
        Kind::Name if is_constant(token.text_value()) => "bool",
        Kind::Name => "sym",
        _ => "num",
    }
}

fn top_level_equals(tokens: &[Token], start: usize) -> Option<usize> {
    let mut depth = 0i64;
    let mut k = start;
    while !matches!(tokens[k].kind, Kind::Newline | Kind::Eof) {
        let t = &tokens[k];
        if t.kind == Kind::Delim && matches!(t.text_value(), "(" | "[" | "{") {
            depth += 1;
        } else if t.kind == Kind::Delim && matches!(t.text_value(), ")" | "]" | "}") {
            depth -= 1;
        } else if depth == 0 && t.is(Kind::Op, "=") {
            return Some(k);
        }
        k += 1;
    }
    None
}

fn expr(kind: ExprKind, line: u32) -> Expr {
    Expr {
        kind,
        line,
        span: None,
    }
}

fn stmt(kind: StmtKind, line: u32) -> Stmt {
    Stmt { kind, line }
}

const ALL_FIXITIES: &[Fixity] = &[
    Fixity::Infix,
    Fixity::Prefix,
    Fixity::Postfix,
    Fixity::Comparison,
];

pub struct Parser {
    tokens: Vec<Token>,
    pos: usize,
    /// 利用者が定義した演算子のうち、語や記号の名前のもの（組み込みの記号は含まない）
    own_ops: UserOps,
    /// (名前, 置き方) → このファイルで最初に定義した行（#88）
    own_op_lines: HashMap<(String, Fixity), u32>,
    user_ops: UserOps,
    /// 後置きにも中置きにもなれる記号の読み方（字句の位置 → 後置きか中置きか）
    choices: HashMap<usize, Fixity>,
    new_points: Vec<usize>,
    /// 文の始めの「名前 =」で代入される名前（変数）
    assigned_names: HashSet<String>,
    loop_depth: usize,
    function_depth: usize,
    control_depth: usize,
    /// 関数の呼び出しの数（入れ子が深すぎるかを決める）
    frames: usize,
    frame_limit: usize,
}

impl Parser {
    pub fn new(tokens: Vec<Token>) -> Self {
        let (own_ops, own_op_lines) = scan_operators_with_lines(&tokens);
        let user_ops = own_ops.clone();
        let mut assigned_names = HashSet::new();
        for k in 0..tokens.len().saturating_sub(1) {
            if tokens[k].kind == Kind::Name
                && tokens[k + 1].is(Kind::Op, "=")
                && (k == 0
                    || matches!(
                        tokens[k - 1].kind,
                        Kind::Newline | Kind::Indent | Kind::Dedent
                    ))
            {
                assigned_names.insert(tokens[k].text_value().to_string());
            }
        }
        Parser {
            tokens,
            pos: 0,
            own_ops,
            own_op_lines,
            user_ops,
            choices: HashMap::new(),
            new_points: Vec::new(),
            assigned_names,
            loop_depth: 0,
            function_depth: 0,
            control_depth: 0,
            frames: BASE_FRAMES,
            frame_limit: RECURSION_LIMIT,
        }
    }

    /// 構文解析の関数の呼び出しを1歩と数える。上限を超えたら「入れ子が深すぎる」。
    fn enter<T>(&mut self, f: impl FnOnce(&mut Self) -> PResult<T>) -> PResult<T> {
        self.frames += 1;
        if self.frames > self.frame_limit {
            self.frames -= 1;
            return Err(Fail::Deep);
        }
        let r = f(self);
        self.frames -= 1;
        r
    }

    // 字句の読み進め

    fn tok(&self) -> &Token {
        &self.tokens[self.pos]
    }

    fn advance(&mut self) -> Token {
        let t = self.tokens[self.pos].clone();
        self.pos += 1;
        t
    }

    fn at(&self, kind: Kind, value: &str) -> bool {
        self.tok().is(kind, value)
    }

    fn at_kind(&self, kind: Kind) -> bool {
        self.tok().kind == kind
    }

    fn at_op(&self, ops: &[&str]) -> bool {
        self.tok().kind == Kind::Op && ops.contains(&self.tok().text_value())
    }

    fn expect(&mut self, kind: Kind, value: &str) -> PResult<Token> {
        if !self.at(kind, value) {
            let found = Self::describe(self.tok());
            return self.error(format!("expected {value}, found {found}"));
        }
        Ok(self.advance())
    }

    fn error<T>(&self, message: impl Into<String>) -> PResult<T> {
        Err(Fail::Lig(LigError::at(message, self.tok().line)))
    }

    fn error_at<T>(&self, message: impl Into<String>, line: u32) -> PResult<T> {
        Err(Fail::Lig(LigError::at(message, line)))
    }

    pub fn describe(t: &Token) -> String {
        match t.kind {
            Kind::Newline => "end of line".into(),
            Kind::Indent => "indentation".into(),
            Kind::Dedent => "end of block".into(),
            Kind::Eof => "end of file".into(),
            Kind::String => "a string".into(),
            Kind::Number => "a number".into(),
            _ => py_repr(t.text_value()),
        }
    }

    // 文

    /// ファイルの先頭の import を読み、[(パス, 行)] を返す（#36 M2）。
    pub fn parse_imports(&mut self) -> PResult<Vec<(String, u32)>> {
        let mut imports = Vec::new();
        loop {
            while self.at_kind(Kind::Newline) {
                self.advance();
            }
            if !self.at(Kind::Name, "import") {
                return Ok(imports);
            }
            let line = self.advance().line;
            if !self.at_kind(Kind::Path) {
                return self.error_at("expected a file to import, e.g. import shapes.lig", line);
            }
            let path = self.advance().text_value().to_string();
            if !self.at_kind(Kind::Newline) && !self.at_kind(Kind::Eof) {
                return self.error_at("an import takes one file path without spaces", line);
            }
            self.end_statement()?;
            imports.push((path, line));
        }
    }

    /// 読み込んだファイルが export した演算子の名前を、式を読む前に加える（仕様 11）。
    /// 自分のファイルで変数や関数の名前にしたものは、読み込んだ演算子を隠す（#36 M9）。
    pub fn add_imported_operators(&mut self, ops: &UserOps) {
        let own = self.own_names();
        for (name, fixities) in ops {
            if !own.contains(name) {
                self.user_ops
                    .entry(name.clone())
                    .or_default()
                    .extend(fixities.iter().copied());
            }
        }
    }

    /// 自分のファイルで変数・関数にする名前（`=` の左辺、function、for、as の名前）。
    fn own_names(&self) -> HashSet<String> {
        let tokens = &self.tokens;
        let mut names = self.assigned_names.clone();
        for k in 0..tokens.len().saturating_sub(1) {
            let t = &tokens[k];
            if t.kind != Kind::Name {
                continue;
            }
            let v = t.text_value();
            if v == "function" && tokens[k + 1].kind == Kind::Name {
                names.insert(tokens[k + 1].text_value().to_string());
            } else if v == "for" {
                // for x in … / for k:v in …
                let mut j = k + 1;
                while j < tokens.len() && !tokens[j].is(Kind::Name, "in") {
                    if tokens[j].kind == Kind::Name {
                        names.insert(tokens[j].text_value().to_string());
                    }
                    if tokens[j].kind == Kind::Newline {
                        break;
                    }
                    j += 1;
                }
            } else if v == "as" && tokens[k + 1].is(Kind::Delim, "(") {
                let mut j = k + 2;
                while j < tokens.len() && !tokens[j].is(Kind::Delim, ")") {
                    if tokens[j].kind == Kind::Name {
                        names.insert(tokens[j].text_value().to_string());
                    }
                    j += 1;
                }
            }
        }
        names
    }

    pub fn parse_program(&mut self) -> Result<Vec<Stmt>, LigError> {
        let mut body = Vec::new();
        while !self.at_kind(Kind::Eof) {
            if self.at_kind(Kind::Newline) {
                self.advance();
                continue;
            }
            if self.at_kind(Kind::Indent) {
                return Err(LigError::at("unexpected indentation", self.tok().line));
            }
            let line = self.tok().line;
            match self.parse_statement() {
                Ok(s) => body.push(s),
                Err(Fail::Lig(e)) => return Err(e),
                Err(Fail::Deep) => {
                    return Err(LigError::at("the program is nested too deeply", line));
                }
            }
        }
        Ok(body)
    }

    fn parse_statement(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let t = p.tok().clone();
            if t.kind == Kind::Name && is_keyword(t.text_value()) {
                return p.parse_keyword_statement(&t);
            }
            let start = p.pos;
            match p.parse_simple_statement(&t) {
                Err(Fail::Lig(e)) if e.message == ELEMENT_ASSIGN_ERROR => Err(Fail::Lig(e)),
                Err(Fail::Lig(e)) => match p.undefined_operator_error(start) {
                    Some(better) => Err(Fail::Lig(better)),
                    None => Err(Fail::Lig(e)),
                },
                other => other,
            }
        })
    }

    /// 1つの値だけの演算子の定義に見える文で、演算子が定義されていなければ、定義を勧める
    /// （仕様 6、Issue #33）。
    fn undefined_operator_error(&self, start: usize) -> Option<LigError> {
        let tokens = &self.tokens;
        let eq = top_level_equals(tokens, start)?;
        if eq - start < 2 {
            return None;
        }
        let one_value = |i: usize, j: usize| chunks(tokens, i, j).is_some_and(|c| c.len() == 1);
        let candidate = |k: usize, fixity: Fixity| {
            let t = &tokens[k];
            if t.kind != Kind::Name
                || not_operator_name(t.text_value())
                || self.assigned_names.contains(t.text_value())
            {
                return false;
            }
            let known = self.user_ops.get(t.text_value());
            let has = |f: Fixity| known.is_some_and(|s| s.contains(&f));
            !(has(fixity) || (fixity == Fixity::Infix && has(Fixity::Comparison)))
        };
        let mut found: Option<(usize, Fixity, String)> = None;
        for k in start + 1..eq - 1 {
            // 値 名前 値
            if candidate(k, Fixity::Infix) && one_value(start, k) && one_value(k + 1, eq) {
                found = Some((
                    k,
                    Fixity::Infix,
                    format!(
                        "operator ({}) {{}} ({}) as (a, b)",
                        guess_set(&tokens[start]),
                        guess_set(&tokens[k + 1])
                    ),
                ));
                break;
            }
        }
        if found.is_none() && candidate(start, Fixity::Prefix) && one_value(start + 1, eq) {
            found = Some((
                start,
                Fixity::Prefix,
                format!("operator {{}} ({}) as (x)", guess_set(&tokens[start + 1])),
            ));
        }
        if found.is_none() && candidate(eq - 1, Fixity::Postfix) && one_value(start, eq - 1) {
            found = Some((
                eq - 1,
                Fixity::Postfix,
                format!("operator ({}) {{}} as (x)", guess_set(&tokens[start])),
            ));
        }
        let (k, fixity, example) = found?;
        let name = tokens[k].text_value();
        let known = self.user_ops.get(name).is_some_and(|s| !s.is_empty());
        let what = if !known {
            "an operator".to_string()
        } else if fixity == Fixity::Infix {
            format!("an {} operator", fixity.name())
        } else {
            format!("a {} operator", fixity.name())
        };
        Some(LigError::at(
            format!(
                "{} is not defined as {}; define it first, e.g. {}",
                py_repr(name),
                what,
                example.replace("{}", name)
            ),
            tokens[start].line,
        ))
    }

    fn parse_simple_statement(&mut self, t: &Token) -> PResult<Stmt> {
        self.enter(|p| {
            let next = p.tokens.get(p.pos + 1);
            if t.kind == Kind::Name
                && p.user_ops.contains_key(t.text_value())
                && next.is_some_and(|n| n.is(Kind::Op, "="))
            {
                // 演算子の名前は変数にできない（仕様 6、#45 の6）
                return p.error_at(
                    format!(
                        "{} is an operator and cannot be a variable{}",
                        py_repr(t.text_value()),
                        p.operator_origin(t.text_value(), ALL_FIXITIES)
                    ),
                    t.line,
                );
            }
            let e = p.parse_expression()?;
            if p.at_op(&["="]) {
                let line = p.tok().line;
                p.advance();
                let value = p.parse_expression()?;
                p.end_statement()?;
                match e.kind {
                    ExprKind::Name(name) => {
                        return Ok(stmt(
                            StmtKind::Assign {
                                name,
                                value,
                                exported: false,
                                outer: false,
                            },
                            line,
                        ));
                    }
                    ExprKind::Index { .. } => {
                        return p.error_at(ELEMENT_ASSIGN_ERROR, line);
                    }
                    ExprKind::Call {
                        ref func,
                        ref args,
                        args_line,
                    } if matches!(func.kind, ExprKind::Name(_)) => {
                        let ExprKind::Name(name) = &func.kind else {
                            unreachable!()
                        };
                        return p.value_definition(
                            name.clone(),
                            args.clone(),
                            args_line,
                            value,
                            line,
                        );
                    }
                    _ => {}
                }
                if let Some((symbol, fixity, operands)) = Self::operator_form(e) {
                    p.check_operator_place(line)?;
                    p.check_own_operator(&symbol, fixity, line)?;
                    return Ok(stmt(
                        StmtKind::OpValueDef {
                            symbol,
                            fixity,
                            operands,
                            value,
                        },
                        line,
                    ));
                }
                return p.error_at("invalid left side of =", line);
            }
            p.end_statement()?;
            Ok(stmt(StmtKind::Expr(e), t.line))
        })
    }

    fn parse_keyword_statement(&mut self, t: &Token) -> PResult<Stmt> {
        self.enter(|p| {
            let word = t.text_value();
            match word {
                "if" => p.parse_if(),
                "while" => {
                    p.advance();
                    let condition = p.parse_expression()?;
                    let body = p.parse_loop_body()?;
                    Ok(stmt(StmtKind::While { condition, body }, t.line))
                }
                "for" => p.parse_for(),
                "break" | "next" => {
                    p.advance();
                    if p.loop_depth == 0 {
                        return p.error_at(
                            format!("{} can be used only inside a loop", py_repr(word)),
                            t.line,
                        );
                    }
                    p.end_statement()?;
                    let kind = if word == "break" {
                        StmtKind::Break
                    } else {
                        StmtKind::Next
                    };
                    Ok(stmt(kind, t.line))
                }
                "function" => p.parse_function(),
                "operator" => p.parse_operator(),
                "comparison" => p.parse_comparison(),
                "return" => {
                    p.advance();
                    if p.function_depth == 0 {
                        return p.error_at("'return' can be used only inside a function", t.line);
                    }
                    let mut value = None;
                    if !p.at_kind(Kind::Newline) && !p.at_kind(Kind::Eof) {
                        value = Some(p.parse_expression()?);
                    }
                    p.end_statement()?;
                    Ok(stmt(StmtKind::Return(value), t.line))
                }
                "elif" | "else" => p.error(format!("{} without a matching 'if'", py_repr(word))),
                "import" => p.error_at(
                    "import can be written only at the beginning of the file",
                    t.line,
                ),
                "export" => p.parse_export(),
                "outer" => p.parse_outer(),
                _ => p.error(format!("unexpected {}", py_repr(word))),
            }
        })
    }

    /// `outer 名前 = 式` と `outer 関数名(値) = 式`（仕様 5、#45 の7）。
    fn parse_outer(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // outer
            if p.at_op(&["="]) || p.at(Kind::Delim, "(") || p.at(Kind::Delim, "[") {
                return p.error_at("'outer' is a keyword and cannot be used as a name", line);
            }
            if p.function_depth == 0 {
                return p.error_at(
                    "outer can be used only inside a function, operator or comparison",
                    line,
                );
            }
            let t = p.tok().clone();
            let mut s = None;
            if t.kind == Kind::Name && !is_keyword(t.text_value()) {
                s = Some(p.parse_statement()?);
            }
            match s {
                Some(Stmt {
                    kind: StmtKind::Assign { ref mut outer, .. },
                    ..
                })
                | Some(Stmt {
                    kind: StmtKind::ValueDef { ref mut outer, .. },
                    ..
                }) => {
                    *outer = true;
                }
                _ => return p.error_at("outer needs name = value or f(values) = value", line),
            }
            Ok(s.unwrap())
        })
    }

    /// `export` を付けた定義（仕様 11、#36 M7・M8）。
    fn parse_export(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // export
            if p.function_depth > 0 || p.control_depth > 0 {
                return p.error_at("export can be used only at the top level of the file", line);
            }
            let t = p.tok().clone();
            let mut s = if t.kind == Kind::Name
                && matches!(t.text_value(), "function" | "operator" | "comparison")
            {
                Some(p.parse_keyword_statement(&t)?)
            } else if t.kind == Kind::Name && !is_keyword(t.text_value()) {
                Some(p.parse_statement()?)
            } else {
                None
            };
            if let Some(Stmt {
                kind: StmtKind::ValueDef { .. } | StmtKind::OpValueDef { .. },
                ..
            }) = s
            {
                return p.error_at(
                    "a one-value definition cannot be exported by itself; it goes with the \
                     exported definition it belongs to",
                    line,
                );
            }
            match &mut s {
                Some(Stmt {
                    kind:
                        StmtKind::Assign { exported, .. }
                        | StmtKind::FunctionDef { exported, .. }
                        | StmtKind::OperatorDef { exported, .. },
                    ..
                }) => *exported = true,
                _ => {
                    return p.error_at(
                        "export needs name = value, function, operator or comparison",
                        line,
                    );
                }
            }
            Ok(s.unwrap())
        })
    }

    fn check_definition_place(&self, line: u32) -> PResult<()> {
        // 関数は、ファイルの最上位と関数の本体の最上位にだけ書ける（仕様 5）。
        if self.control_depth > 0 {
            return self.error_at("a function cannot be defined inside if, while or for", line);
        }
        Ok(())
    }

    fn value_definition(
        &mut self,
        name: String,
        args: Vec<Element>,
        args_line: u32,
        value: Expr,
        line: u32,
    ) -> PResult<Stmt> {
        self.check_definition_place(line)?;
        for el in &args {
            if !matches!(el, Element::Item { label: None, .. }) {
                return self.error_at("a one-value definition takes only plain arguments", line);
            }
        }
        Ok(stmt(
            StmtKind::ValueDef {
                name,
                args,
                args_line,
                value,
                outer: false,
            },
            line,
        ))
    }

    fn parse_function(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // function
            p.check_definition_place(line)?;
            let t = p.tok().clone();
            p.check_plain_name(&t, "a function name")?;
            let name = p.advance().text_value().to_string();
            let sets = p.parse_name_list("a set name (num, str, bool, func, vec, sym)")?;
            for s in &sets {
                if !SETS.contains(&s.as_str()) {
                    return p.error_at(
                        format!(
                            "{} is not a set; use num, str, bool, func, vec or sym",
                            py_repr(s)
                        ),
                        line,
                    );
                }
            }
            let mut params = Vec::new();
            if p.at(Kind::Name, "as") {
                p.advance();
                params = p.parse_name_list("a name")?;
            } else if !sets.is_empty() {
                return p.error_at(
                    "the arguments need names: write 'as (…)' after the sets",
                    line,
                );
            }
            p.check_params(&sets, &params, line)?;
            let saved = (p.loop_depth, p.control_depth);
            p.loop_depth = 0;
            p.control_depth = 0;
            p.function_depth += 1;
            let body = p.parse_block();
            (p.loop_depth, p.control_depth) = saved;
            p.function_depth -= 1;
            Ok(stmt(
                StmtKind::FunctionDef {
                    name,
                    sets,
                    params,
                    body: body?,
                    exported: false,
                },
                line,
            ))
        })
    }

    fn check_params(&self, sets: &[String], params: &[String], line: u32) -> PResult<()> {
        if params.len() != sets.len() {
            return self.error_at(
                format!(
                    "{} set(s) but {} name(s) after 'as'",
                    sets.len(),
                    params.len()
                ),
                line,
            );
        }
        let distinct: HashSet<&String> = params.iter().collect();
        if distinct.len() != params.len() {
            return self.error_at("the names after 'as' must differ", line);
        }
        Ok(())
    }

    /// 1つの値だけの演算子の定義の左辺なら (記号, 置き方, 引数の式) を返す。
    fn operator_form(e: Expr) -> Option<(String, Fixity, Vec<Expr>)> {
        match e.kind {
            ExprKind::OpCall {
                symbol,
                fixity,
                operands,
            } => Some((symbol, fixity, operands)),
            ExprKind::Binary { op, left, right } if definable_builtin(Fixity::Infix, &op) => {
                Some((op, Fixity::Infix, vec![*left, *right]))
            }
            ExprKind::Unary { op, operand } if definable_builtin(Fixity::Prefix, &op) => {
                Some((op, Fixity::Prefix, vec![*operand]))
            }
            ExprKind::Compare { mut ops, operands } if ops.len() == 1 => {
                // 1つの値だけの比較の定義（[] < [] = false）
                Some((ops.remove(0), Fixity::Comparison, operands))
            }
            _ => None,
        }
    }

    /// 読み込んだ演算子に、1つの値だけの定義は足せない（#36 M8）。
    fn check_own_operator(&self, symbol: &str, fixity: Fixity, line: u32) -> PResult<()> {
        let own = self
            .own_ops
            .get(symbol)
            .is_some_and(|s| s.contains(&fixity));
        if self.user_ops.contains_key(symbol) && !own {
            return self.error_at(
                format!(
                    "{} is an imported operator; a one-value definition cannot be added to an \
                     imported operator",
                    py_repr(symbol)
                ),
                line,
            );
        }
        Ok(())
    }

    fn check_operator_place(&self, line: u32) -> PResult<()> {
        // 演算子の定義は実行前にまとめて登録する。条件分岐や関数の中では作れない（仕様 6）。
        if self.control_depth > 0 || self.function_depth > 0 {
            return self.error_at(
                "an operator can be defined only at the top level of the file",
                line,
            );
        }
        Ok(())
    }

    fn parse_operator(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // operator
            p.check_operator_place(line)?;
            let mut sets = Vec::new();
            let symbol_token;
            let fixity;
            if p.at(Kind::Delim, "(") {
                sets.push(p.parse_single_set()?);
                symbol_token = p.expect_operator_symbol()?;
                if p.at(Kind::Delim, "(") {
                    fixity = Fixity::Infix;
                    sets.push(p.parse_single_set()?);
                } else {
                    fixity = Fixity::Postfix;
                }
            } else {
                symbol_token = p.expect_operator_symbol()?;
                fixity = Fixity::Prefix;
                sets.push(p.parse_single_set()?);
            }
            let symbol = symbol_token.text_value().to_string();
            if symbol_token.kind == Kind::Op && !definable_builtin(fixity, &symbol) {
                let hint = if COMPARE_OPS.contains(&symbol.as_str()) {
                    "; define comparisons with 'comparison'"
                } else {
                    ""
                };
                return p.error_at(
                    format!(
                        "the built-in operator {} cannot be defined as {}{}",
                        py_repr(&symbol),
                        fixity.name(),
                        hint
                    ),
                    line,
                );
            }
            if p.user_ops
                .get(&symbol)
                .is_some_and(|s| s.contains(&Fixity::Comparison))
            {
                return p.error_at(
                    format!(
                        "{} is a comparison and cannot also be an operator{}",
                        py_repr(&symbol),
                        p.operator_origin(&symbol, &[Fixity::Comparison])
                    ),
                    line,
                );
            }
            p.finish_operator(symbol, fixity, sets, line)
        })
    }

    /// `comparison (vec) < (vec) as (a, b)`：比較の定義。中置きだけ（仕様 6）。
    fn parse_comparison(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // comparison
            p.check_operator_place(line)?;
            let mut sets = vec![p.parse_single_set()?];
            let symbol_token = p.expect_operator_symbol()?;
            sets.push(p.parse_single_set()?);
            let symbol = symbol_token.text_value().to_string();
            if symbol_token.kind == Kind::Op && !definable_builtin(Fixity::Comparison, &symbol) {
                return p.error_at(
                    format!(
                        "the built-in operator {} cannot be defined as a comparison",
                        py_repr(&symbol)
                    ),
                    line,
                );
            }
            if p.user_ops.get(&symbol).is_some_and(|s| {
                s.contains(&Fixity::Infix)
                    || s.contains(&Fixity::Prefix)
                    || s.contains(&Fixity::Postfix)
            }) {
                return p.error_at(
                    format!(
                        "{} is an operator and cannot also be a comparison{}",
                        py_repr(&symbol),
                        p.operator_origin(
                            &symbol,
                            &[Fixity::Infix, Fixity::Prefix, Fixity::Postfix]
                        )
                    ),
                    line,
                );
            }
            p.finish_operator(symbol, Fixity::Comparison, sets, line)
        })
    }

    /// `as (…)` と本体を読む（operator と comparison で共通）。
    fn finish_operator(
        &mut self,
        symbol: String,
        fixity: Fixity,
        sets: Vec<String>,
        line: u32,
    ) -> PResult<Stmt> {
        self.enter(|p| {
            if !p.at(Kind::Name, "as") {
                return p.error_at(
                    "the operands need names: write 'as (…)' after the sets",
                    line,
                );
            }
            p.advance();
            let params = p.parse_name_list("a name")?;
            p.check_params(&sets, &params, line)?;
            p.function_depth += 1;
            let body = p.parse_block();
            p.function_depth -= 1;
            Ok(stmt(
                StmtKind::OperatorDef {
                    symbol,
                    fixity,
                    sets,
                    params,
                    body: body?,
                    exported: false,
                },
                line,
            ))
        })
    }

    /// 演算子の定義の `(vec)`：丸括弧の中の集合は1つ。
    fn parse_single_set(&mut self) -> PResult<String> {
        self.enter(|p| {
            p.expect(Kind::Delim, "(")?;
            let t = p.tok().clone();
            if t.kind != Kind::Name || !SETS.contains(&t.text_value()) {
                return p.error(format!(
                    "expected a set (num, str, bool, func, vec, sym), found {}",
                    Self::describe(&t)
                ));
            }
            p.advance();
            p.expect(Kind::Delim, ")")?;
            Ok(t.text_value().to_string())
        })
    }

    fn expect_operator_symbol(&mut self) -> PResult<Token> {
        let t = self.tok().clone();
        if t.kind == Kind::Op || (t.kind == Kind::Name && !is_keyword(t.text_value())) {
            return Ok(self.advance());
        }
        self.error(format!(
            "expected an operator symbol, found {}",
            Self::describe(&t)
        ))
    }

    /// 演算子 name を、このファイルで最初に定義した所（仕様 8、#88）。
    /// 読み込んだ演算子だけなら、別のファイルなので空にする。
    fn operator_origin(&self, name: &str, fixities: &[Fixity]) -> String {
        let found = fixities
            .iter()
            .filter_map(|f| {
                self.own_op_lines
                    .get(&(name.to_string(), *f))
                    .map(|l| (*l, f.name()))
            })
            .min();
        match found {
            Some((at, fixity)) => {
                let kind = if fixity == "comparison" {
                    "comparison defined"
                } else {
                    "operator defined"
                };
                format!(" ({kind} on line {at})")
            }
            None => String::new(),
        }
    }

    /// 変数・関数・for の変数・as の名前に、構文の語や演算子の名前は使えない（仕様 2）。
    fn check_plain_name(&self, t: &Token, what: &str) -> PResult<()> {
        if t.kind != Kind::Name || is_keyword(t.text_value()) {
            return self.error(format!("expected {what}, found {}", Self::describe(t)));
        }
        if self.user_ops.contains_key(t.text_value()) {
            return self.error(format!(
                "{} is an operator and cannot be used as {what}{}",
                py_repr(t.text_value()),
                self.operator_origin(t.text_value(), ALL_FIXITIES)
            ));
        }
        Ok(())
    }

    /// `(a, b)` の形の名前の並びを読む。
    fn parse_name_list(&mut self, what: &str) -> PResult<Vec<String>> {
        self.enter(|p| {
            p.expect(Kind::Delim, "(")?;
            let mut names = Vec::new();
            while !p.at(Kind::Delim, ")") {
                let t = p.tok().clone();
                p.check_plain_name(&t, what)?;
                names.push(p.advance().text_value().to_string());
                if p.at(Kind::Delim, ",") {
                    p.advance();
                } else if !p.at(Kind::Delim, ")") {
                    let found = Self::describe(p.tok());
                    return p.error(format!("expected ',' or ')', found {found}"));
                }
            }
            p.advance();
            Ok(names)
        })
    }

    fn parse_control_block(&mut self) -> PResult<Vec<Stmt>> {
        self.enter(|p| {
            p.control_depth += 1;
            let r = p.parse_block();
            p.control_depth -= 1;
            r
        })
    }

    fn parse_if(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // if
            let condition = p.parse_expression()?;
            let mut branches = vec![(condition, p.parse_control_block()?)];
            let mut orelse = None;
            while p.at(Kind::Name, "elif") {
                p.advance();
                let condition = p.parse_expression()?;
                branches.push((condition, p.parse_control_block()?));
            }
            if p.at(Kind::Name, "else") {
                p.advance();
                orelse = Some(p.parse_control_block()?);
            }
            Ok(stmt(StmtKind::If { branches, orelse }, line))
        })
    }

    fn parse_for(&mut self) -> PResult<Stmt> {
        self.enter(|p| {
            let line = p.advance().line; // for
            let first = p.expect_loop_name()?;
            let mut key = None;
            let key_line = first.line;
            let name;
            if p.at(Kind::Delim, ":") {
                p.advance();
                let k = first.text_value().to_string();
                name = p.expect_loop_name()?.text_value().to_string();
                if k == name {
                    return p.error_at(
                        format!(
                            "the two names of for must differ, got {} twice",
                            py_repr(&k)
                        ),
                        line,
                    );
                }
                key = Some(k);
            } else {
                name = first.text_value().to_string();
            }
            p.expect(Kind::Name, "in")?;
            let iterable = p.parse_expression()?;
            let body = p.parse_loop_body()?;
            Ok(stmt(
                StmtKind::For {
                    key,
                    key_line,
                    name,
                    iterable,
                    body,
                },
                line,
            ))
        })
    }

    fn expect_loop_name(&mut self) -> PResult<Token> {
        let t = self.tok().clone();
        self.check_plain_name(&t, "a for variable")?;
        Ok(self.advance())
    }

    fn parse_loop_body(&mut self) -> PResult<Vec<Stmt>> {
        self.enter(|p| {
            p.loop_depth += 1;
            let r = p.parse_control_block();
            p.loop_depth -= 1;
            r
        })
    }

    /// 行末の後に、字下げした1文以上のブロックを読む（仕様 2・7）。
    fn parse_block(&mut self) -> PResult<Vec<Stmt>> {
        self.enter(|p| {
            if !p.at_kind(Kind::Newline) {
                let found = Self::describe(p.tok());
                return p.error(format!(
                    "expected end of line before the block, found {found}"
                ));
            }
            p.advance();
            if !p.at_kind(Kind::Indent) {
                return p.error("expected an indented block");
            }
            p.advance();
            let mut body = Vec::new();
            while !p.at_kind(Kind::Dedent) {
                if p.at_kind(Kind::Newline) {
                    p.advance();
                    continue;
                }
                if p.at_kind(Kind::Indent) {
                    return p.error("unexpected indentation");
                }
                body.push(p.parse_statement()?);
            }
            p.advance(); // DEDENT
            Ok(body)
        })
    }

    fn end_statement(&mut self) -> PResult<()> {
        if self.at_kind(Kind::Newline) {
            self.advance();
        } else if !self.at_kind(Kind::Eof) {
            let found = Self::describe(self.tok());
            return self.error(format!("unexpected {found}"));
        }
        Ok(())
    }

    // 式（弱いものから強いものへ。仕様 6 の順番）

    fn parse_expression(&mut self) -> PResult<Expr> {
        self.enter(|p| p.parse_with_choices())
    }

    /// 式の終わりとして読めるもの（すべての読み方を試すときに、終わりまで読めたかを見る）
    fn at_expression_end(&self) -> bool {
        let t = self.tok();
        matches!(t.kind, Kind::Newline | Kind::Eof | Kind::Dedent)
            || (t.kind == Kind::Delim && matches!(t.text_value(), "," | "]" | ")" | ":"))
            || (t.kind == Kind::Op && matches!(t.text_value(), "=" | ".." | "..."))
    }

    /// 後置きにも中置きにもなれる記号があれば、すべての読み方を試す（仕様 6）。
    fn parse_with_choices(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let start = p.pos;
            let saved_choices = std::mem::take(&mut p.choices);
            let saved_points = std::mem::take(&mut p.new_points);
            let r = p.try_readings(start);
            p.choices = saved_choices;
            p.new_points = saved_points;
            r
        })
    }

    fn try_readings(&mut self, start: usize) -> PResult<Expr> {
        let mut stack: Vec<HashMap<usize, Fixity>> = vec![HashMap::new()];
        let mut successes: Vec<(Expr, usize)> = Vec::new();
        let mut first_error: Option<LigError> = None;
        let mut ambiguous = false;
        while let Some(choices) = stack.pop() {
            self.choices = choices.clone();
            self.new_points = Vec::new();
            self.pos = start;
            let (result, mut error) = match self.parse_or() {
                Ok(e) => (Some(e), None),
                Err(Fail::Lig(e)) => (None, Some(e)),
                Err(Fail::Deep) => return Err(Fail::Deep),
            };
            let points = std::mem::take(&mut self.new_points);
            if !points.is_empty() || !choices.is_empty() {
                ambiguous = true;
            }
            if !ambiguous {
                return match error {
                    Some(e) => Err(Fail::Lig(e)),
                    None => Ok(result.unwrap()),
                };
            }
            if error.is_none() && !self.at_expression_end() {
                error = Some(LigError::at(
                    format!("unexpected {}", Self::describe(self.tok())),
                    self.tok().line,
                ));
            }
            match error {
                None => successes.push((result.unwrap(), self.pos)),
                Some(e) => {
                    if first_error.is_none() {
                        first_error = Some(e);
                    }
                }
            }
            let mut fixed = choices.clone();
            for point in points {
                let mut alt = fixed.clone();
                alt.insert(point, Fixity::Infix);
                stack.push(alt);
                fixed.insert(point, Fixity::Postfix);
            }
        }
        if successes.len() == 1 {
            let (result, pos) = successes.pop().unwrap();
            self.pos = pos;
            return Ok(result);
        }
        if successes.len() > 1 {
            // 括弧を付けた読み方の候補をすべて示す（仕様 6）
            let text = tokens_text(&self.tokens[start..successes[0].1]);
            let mut readings: Vec<String> = Vec::new();
            // 試した順の逆（中置きとして読んだものが先）に並べる
            for (result, _) in successes.iter().rev() {
                let shown = render_reading(result, &self.tokens, true);
                if !readings.contains(&shown) {
                    readings.push(shown);
                }
            }
            let mut e = LigError::at(
                format!(
                    "{} can be read in more than one way; add parentheses",
                    py_repr(&text)
                ),
                self.tokens[start].line,
            );
            e.details = readings;
            return Err(Fail::Lig(e));
        }
        Err(Fail::Lig(first_error.unwrap()))
    }

    fn parse_or(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let mut left = p.parse_and()?;
            while p.at_op(&["or"]) {
                let line = p.advance().line;
                let right = p.parse_and()?;
                left = expr(
                    ExprKind::Logical {
                        op: "or".into(),
                        left: Box::new(left),
                        right: Box::new(right),
                    },
                    line,
                );
            }
            Ok(left)
        })
    }

    fn parse_and(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let mut left = p.parse_not()?;
            while p.at_op(&["and"]) {
                let line = p.advance().line;
                let right = p.parse_not()?;
                left = expr(
                    ExprKind::Logical {
                        op: "and".into(),
                        left: Box::new(left),
                        right: Box::new(right),
                    },
                    line,
                );
            }
            Ok(left)
        })
    }

    fn parse_not(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            if p.at_op(&["not"]) {
                let line = p.advance().line;
                let operand = p.parse_not()?;
                return Ok(expr(ExprKind::Not(Box::new(operand)), line));
            }
            p.parse_compare()
        })
    }

    fn parse_compare(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let first = p.parse_user_infix()?;
            let mut ops = Vec::new();
            let line = first.line;
            let mut operands = vec![first];
            // 組み込みの比較と、comparison で定義した比較（強さ7）。混ぜてつなげられる。
            while (p.tok().kind == Kind::Op && COMPARE_OPS.contains(&p.tok().text_value()))
                || p.at_user_op(Fixity::Comparison)
            {
                ops.push(p.advance().text_value().to_string());
                operands.push(p.parse_user_infix()?);
            }
            if ops.is_empty() {
                return Ok(operands.pop().unwrap());
            }
            Ok(expr(ExprKind::Compare { ops, operands }, line))
        })
    }

    fn at_user_op(&self, fixity: Fixity) -> bool {
        let t = self.tok();
        t.kind == Kind::Name
            && self
                .user_ops
                .get(t.text_value())
                .is_some_and(|s| s.contains(&fixity))
    }

    /// 強さ6：利用者が定義した中置きの演算子。すべて同じ強さで左から結合する（仕様 6）。
    fn parse_user_infix(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let mut left = p.parse_additive()?;
            while p.at_user_op(Fixity::Infix) {
                let t = p.advance();
                let right = p.parse_additive()?;
                left = expr(
                    ExprKind::OpCall {
                        symbol: t.text_value().to_string(),
                        fixity: Fixity::Infix,
                        operands: vec![left, right],
                    },
                    t.line,
                );
            }
            Ok(left)
        })
    }

    fn parse_additive(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let mut left = p.parse_multiplicative()?;
            while p.at_op(&["+", "-"]) {
                let t = p.advance();
                let right = p.parse_multiplicative()?;
                left = binary(&t, left, right);
            }
            Ok(left)
        })
    }

    fn parse_multiplicative(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let mut left = p.parse_unary()?;
            while p.at_op(&["*", "/", "%"]) {
                let t = p.advance();
                let right = p.parse_unary()?;
                left = binary(&t, left, right);
            }
            Ok(left)
        })
    }

    fn parse_unary(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            if p.at_op(&["+", "-"]) {
                let t = p.advance();
                let operand = p.parse_unary()?;
                return Ok(expr(
                    ExprKind::Unary {
                        op: t.text_value().to_string(),
                        operand: Box::new(operand),
                    },
                    t.line,
                ));
            }
            if p.at_user_op(Fixity::Prefix) {
                // 強さ3：利用者が定義した前置きの演算子（組み込みの前置きと同じ強さ）
                let t = p.advance();
                let operand = p.parse_unary()?;
                return Ok(expr(
                    ExprKind::OpCall {
                        symbol: t.text_value().to_string(),
                        fixity: Fixity::Prefix,
                        operands: vec![operand],
                    },
                    t.line,
                ));
            }
            p.parse_power()
        })
    }

    fn parse_power(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let base = p.parse_postfix()?;
            if p.at_op(&["^"]) {
                let t = p.advance();
                // 右から結合する。右側には前置きの + - も書ける。
                let exponent = p.parse_unary()?;
                return Ok(binary(&t, base, exponent));
            }
            Ok(base)
        })
    }

    fn parse_postfix(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let start = p.pos;
            let mut e = p.parse_primary()?;
            let mut after_postfix_op = false;
            loop {
                if after_postfix_op && (p.at(Kind::Delim, "[") || p.at(Kind::Delim, "(")) {
                    // 後置きの演算子の直後に、括弧なしで取り出しや呼び出しは続けない（仕様 6）
                    return Ok(e);
                }
                if p.at(Kind::Delim, "[") {
                    let line = p.advance().line;
                    let index = p.parse_index()?;
                    p.expect(Kind::Delim, "]")?;
                    e = Expr {
                        kind: ExprKind::Index {
                            target: Box::new(e),
                            index: Box::new(index),
                        },
                        line,
                        span: Some((start, p.pos)),
                    };
                } else if p.at(Kind::Delim, "(") {
                    let line = p.advance().line;
                    let args = p.parse_elements(")")?;
                    e = Expr {
                        kind: ExprKind::Call {
                            func: Box::new(e),
                            args,
                            args_line: line,
                        },
                        line,
                        span: Some((start, p.pos)),
                    };
                } else if p.at_user_op(Fixity::Postfix) && p.read_as_postfix() {
                    // 強さ1：利用者が定義した後置きの演算子（左から結合する）
                    let t = p.advance();
                    e = expr(
                        ExprKind::OpCall {
                            symbol: t.text_value().to_string(),
                            fixity: Fixity::Postfix,
                            operands: vec![e],
                        },
                        t.line,
                    );
                    after_postfix_op = true;
                } else {
                    return Ok(e);
                }
            }
        })
    }

    /// 後置きにも中置きにもなれる記号なら、今の読み方の選び方に従う。
    fn read_as_postfix(&mut self) -> bool {
        let infix_too = self
            .user_ops
            .get(self.tok().text_value())
            .is_some_and(|s| s.contains(&Fixity::Infix));
        if !infix_too {
            return true;
        }
        match self.choices.get(&self.pos) {
            None => {
                self.new_points.push(self.pos);
                true
            }
            Some(choice) => *choice == Fixity::Postfix,
        }
    }

    fn parse_index(&mut self) -> PResult<IndexArg> {
        self.enter(|p| {
            let start = p.parse_expression()?;
            if p.at_op(&[".."]) {
                let line = p.advance().line;
                let end = p.parse_expression()?;
                return Ok(IndexArg::Range(Range { start, end, line }));
            }
            Ok(IndexArg::Single(start))
        })
    }

    fn parse_primary(&mut self) -> PResult<Expr> {
        self.enter(|p| {
            let t = p.tok().clone();
            let here = Some((p.pos, p.pos + 1));
            match t.kind {
                Kind::Number => {
                    p.advance();
                    let TokenValue::Num(n) = t.value else {
                        unreachable!()
                    };
                    Ok(Expr {
                        kind: ExprKind::Number(n),
                        line: t.line,
                        span: here,
                    })
                }
                Kind::String => {
                    p.advance();
                    Ok(Expr {
                        kind: ExprKind::Str(t.text_value().to_string()),
                        line: t.line,
                        span: here,
                    })
                }
                Kind::Name => {
                    let name = t.text_value();
                    if is_keyword(name) {
                        return p.error(format!("unexpected {}", py_repr(name)));
                    }
                    if p.user_ops.contains_key(name) {
                        // 演算子は値ではない（仕様 6）
                        return p.error(format!(
                            "the operator {} cannot be used as a value",
                            py_repr(name)
                        ));
                    }
                    p.advance();
                    Ok(Expr {
                        kind: ExprKind::Name(name.to_string()),
                        line: t.line,
                        span: here,
                    })
                }
                Kind::Delim if t.text_value() == "[" => {
                    let start = p.pos;
                    p.advance();
                    let elements = p.parse_elements("]")?;
                    Ok(Expr {
                        kind: ExprKind::Vector(elements),
                        line: t.line,
                        span: Some((start, p.pos)),
                    })
                }
                Kind::Delim if t.text_value() == "(" => {
                    p.advance();
                    let e = p.parse_expression()?;
                    p.expect(Kind::Delim, ")")?;
                    Ok(e)
                }
                Kind::Delim if matches!(t.text_value(), "{" | "}") => {
                    p.error("{ } is reserved and has no use yet")
                }
                _ => p.error(format!("unexpected {}", Self::describe(&t))),
            }
        })
    }

    /// `[ ]` や `( )` の中の要素を、閉じの記号まで読む（閉じも読む）。
    fn parse_elements(&mut self, closer: &str) -> PResult<Vec<Element>> {
        self.enter(|p| {
            let mut elements = Vec::new();
            while !p.at(Kind::Delim, closer) {
                elements.push(p.parse_element()?);
                if p.at(Kind::Delim, ",") {
                    p.advance();
                } else if !p.at(Kind::Delim, closer) {
                    let found = Self::describe(p.tok());
                    return p.error(format!(
                        "expected ',' or {}, found {found}",
                        py_repr(closer)
                    ));
                }
            }
            p.advance();
            Ok(elements)
        })
    }

    fn parse_element(&mut self) -> PResult<Element> {
        self.enter(|p| {
            let value = p.parse_expression()?;
            if p.at(Kind::Delim, ":") {
                // 名前付きの要素。`:` の左も式として計算する（仕様 4）。
                let line = p.advance().line;
                let v = p.parse_expression()?;
                return Ok(Element::Item {
                    label: Some(value),
                    value: v,
                    line,
                });
            }
            if p.at_op(&["..."]) {
                let line = p.advance().line;
                return Ok(Element::Spread { value, line });
            }
            if p.at_op(&[".."]) {
                let line = p.advance().line;
                let end = p.parse_expression()?;
                return Ok(Element::Range(Range {
                    start: value,
                    end,
                    line,
                }));
            }
            let line = value.line;
            Ok(Element::Item {
                label: None,
                value,
                line,
            })
        })
    }
}

fn binary(t: &Token, left: Expr, right: Expr) -> Expr {
    expr(
        ExprKind::Binary {
            op: t.text_value().to_string(),
            left: Box::new(left),
            right: Box::new(right),
        },
        t.line,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lexer::tokenize;

    fn err(src: &str) -> String {
        parse(tokenize(src).unwrap()).unwrap_err().to_string()
    }

    fn ok(src: &str) -> Program {
        parse(tokenize(src).unwrap()).unwrap()
    }

    #[test]
    fn statements() {
        let p = ok("x = 1 + 2 * 3\nprint(tostr(x))\n");
        assert_eq!(p.body.len(), 2);
        assert!(matches!(p.body[0].kind, StmtKind::Assign { .. }));
        let p = ok("if a\n    b = 1\nelse\n    b = 2\n");
        assert!(matches!(p.body[0].kind, StmtKind::If { .. }));
    }

    #[test]
    fn errors_like_python() {
        assert_eq!(err("x = (1"), "expected ), found end of line (line 1)");
        assert_eq!(
            err("x = [1 2]"),
            "expected ',' or ']', found a number (line 1)"
        );
        assert_eq!(
            err("v = [1]\nv[0] = 2"),
            "cannot assign to an element; use set(a, n, v) (line 2)"
        );
        // 左辺が要素の取り出しとして読めるときは、演算子の定義を勧めない（#81）
        for src in [
            "a[1] = 2",
            "p[\"x\"] = 1",
            "f(1)[0] = 2",
            "a[1][2] = 3",
            "neg [1] = 0",
        ] {
            assert_eq!(
                err(src),
                "cannot assign to an element; use set(a, n, v) (line 1)",
                "{src}"
            );
        }
        // 取り出しとして読めない形では、今までどおり演算子の定義を勧める（#33）
        assert_eq!(
            err("neg [] = 0"),
            "'neg' is not defined as an operator; define it first, e.g. operator neg (vec) as \
             (x) (line 1)"
        );
        assert_eq!(err("x = 1 .. 3"), "unexpected '..' (line 1)");
        assert_eq!(err("    x = 1"), "unexpected indentation (line 1)");
        assert_eq!(
            err("return 1"),
            "'return' can be used only inside a function (line 1)"
        );
        assert_eq!(err("x = {}"), "{ } is reserved and has no use yet (line 1)");
        assert_eq!(err("else"), "'else' without a matching 'if' (line 1)");
        assert_eq!(
            err("a dot b = 1"),
            "'dot' is not defined as an operator; define it first, e.g. operator (sym) dot \
             (sym) as (a, b) (line 1)"
        );
    }

    #[test]
    fn ambiguous_reading() {
        let src = "operator (num) ! as (n)\n    return n\noperator (num) ! (num) as (a, b)\n    \
                   return a\nx = 1 ! - 2\n";
        assert_eq!(
            err(src),
            "'1 ! - 2' can be read in more than one way; add parentheses (line 5):\n  1 ! (- 2)\n  \
             (1 !) - 2"
        );
    }

    #[test]
    fn nested_too_deeply() {
        // 丸括弧1段は13歩（parse_expression から parse_primary まで）
        let limit = BASE_FRAMES + 13 * 100 + 30;
        let deep = move |n: usize| {
            let src = format!("x = 1\ny = {}1{}\n", "(".repeat(n), ")".repeat(n));
            parse_with_limit(tokenize(&src).unwrap(), limit).map(|_| ())
        };
        // テストのスレッドのスタックは小さいので、大きなスタックの上で読む
        let run = std::thread::Builder::new()
            .stack_size(256 << 20)
            .spawn(move || (deep(90).is_ok(), deep(110).map_err(|e| e.to_string())))
            .unwrap();
        let (shallow_ok, deeper) = run.join().unwrap();
        assert!(shallow_ok);
        assert_eq!(
            deeper,
            Err("the program is nested too deeply (line 2)".to_string())
        );
    }
}
