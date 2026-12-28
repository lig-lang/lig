use std::{collections::HashSet, rc::Rc};

pub type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Debug, PartialEq)]
pub enum Token {
    Word(String),
    Str(String),
    Int(i64),
    Real(f64),
    MinimumMagnitude, // valid only after a minus sign
}

#[derive(Clone)]
pub struct Line {
    pub number: usize,
    pub indent: usize,
    pub tokens: Vec<Token>,
    rows: Vec<(usize, usize)>, // the first token and the number of each continued row
    else_tail: Option<(usize, usize)>,
}

impl Line {
    // Returns the row that a token is written on, or the last row past the end.
    fn row(&self, token: usize) -> usize {
        let after = self.rows.partition_point(|&(first, _)| first <= token);
        after.checked_sub(1).map_or(self.number, |index| self.rows[index].1)
    }
}

pub fn word(token: Option<&Token>) -> Option<&str> {
    match token {
        Some(Token::Word(s)) => Some(s),
        _ => None,
    }
}

// A name may contain operator characters, so a missing space joins an operator to its operands.
// Where an operand is expected, only a sign can start one.
pub fn spacing_hint(text: &str, operand: bool) -> String {
    const OPERATORS: [&str; 17] = ["==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "=", "+", "-", "*", "/", "%", "^", "<", ">"];
    let found = text.char_indices().find_map(|(at, _)| OPERATORS.iter().find(|op| text[at..].starts_with(**op)).map(|op| (at, *op)));
    let Some((at, op)) = found.filter(|(_, op)| *op != text) else { return String::new(); };
    if operand && at == 0 && !matches!(op, "+" | "-") { return String::new(); }
    let place = if at == 0 { "a space after" } else if at + op.len() == text.len() { "a space before" } else { "spaces around" };
    format!("; if {op:?} is an operator, put {place} it")
}

fn found(token: &Token) -> String {
    match token {
        Token::Word(text) => format!("{text:?}{}", spacing_hint(text, false)),
        Token::Str(_) => "string".into(),
        _ => "number".into(),
    }
}

pub fn number(s: &str) -> Result<Token> {
    number_literal(s)?.ok_or_else(|| format!("invalid number {s:?}"))
}

fn number_literal(s: &str) -> Result<Option<Token>> {
    fn valid_digits(s: &str, radix: u32) -> bool {
        let is_digit = |c: char| c.is_ascii() && c.is_digit(radix);
        let mut previous = false;
        let mut chars = s.chars().peekable();
        while let Some(c) = chars.next() {
            if is_digit(c) {
                previous = true;
            } else if c == '_' && previous && chars.peek().is_some_and(|c| is_digit(*c)) {
                previous = false;
            } else {
                return false;
            }
        }
        previous
    }

    let invalid = || format!("invalid number {s:?}");
    let (sign, unsigned) = match s.as_bytes().first() {
        Some(b'+') => (1i128, &s[1..]),
        Some(b'-') => (-1, &s[1..]),
        _ => (1, s),
    };
    if let Some((radix, digits)) = [("0x", 16), ("0X", 16), ("0b", 2), ("0o", 8)]
        .iter().find_map(|(prefix, radix)| unsigned.strip_prefix(*prefix).map(|d| (*radix, d)))
    {
        if !valid_digits(digits, radix) { return Ok(None); }
        let n = i128::from_str_radix(&digits.replace('_', ""), radix).map_err(|_| invalid())?;
        return i64::try_from(n * sign).map(|n| Some(Token::Int(n))).map_err(|_| invalid());
    }
    let (mantissa, exponent) = match unsigned.split_once(['e', 'E']) {
        Some((m, e)) => (m, Some(e.strip_prefix(['+', '-']).unwrap_or(e))),
        None => (unsigned, None),
    };
    let fraction = mantissa.split_once('.');
    let valid_mantissa = if let Some((whole, part)) = fraction {
        valid_digits(whole, 10) && valid_digits(part, 10)
    } else {
        valid_digits(mantissa, 10)
    };
    if !valid_mantissa || exponent.is_some_and(|e| !valid_digits(e, 10)) { return Ok(None); }
    let clean = s.replace('_', "");
    if fraction.is_some() || exponent.is_some() {
        let n: f64 = clean.parse().map_err(|_| invalid())?;
        if n.is_finite() { return Ok(Some(Token::Real(if n == 0.0 { 0.0 } else { n }))); }
    } else if let Ok(n) = clean.parse() {
        return Ok(Some(Token::Int(n)));
    }
    Err(invalid())
}

fn delimiter(c: char) -> bool {
    "()[]{},:\"".contains(c)
}

fn operator_name(token: &str) -> bool {
    !token.is_empty() && !token.contains('&') && !matches!(token,
        "(" | ")" | "[" | "]" | "{" | "}" | "," | ":" | "." | ".." | "..." |
        "=" | "+=" | "-=" | "*=" | "/=" | "@" | "@override" |
        "if" | "elif" | "else" | "for" | "in" | "loop" | "break" | "next" | "return" | "import" |
        "export" | "object" | "from" | "public" | "private" | "function" |
        "operator" | "comparison" | "as" | "true" | "false" | "not" | "and" | "or")
}

fn bare_name(token: &str) -> bool {
    operator_name(token) && !matches!(token,
        "+" | "-" | "*" | "/" | "%" | "^" | "==" | "!=" | "<" | ">" | "<=" | ">=")
}

// These words cannot continue an expression. Seeing one at the start of a row
// means that an earlier bracket was left open.
fn statement_keyword(token: &str) -> bool {
    matches!(token, "if" | "elif" | "else" | "for" | "loop" | "break" | "next" | "return" | "import" | "export" | "object"
        | "public" | "private" | "@override" | "function" | "operator" | "comparison" | "}")
}

fn append_number(atom: &str, tokens: &mut Vec<Token>) -> Result<bool> {
    let unsigned = atom.strip_prefix(['+', '-']).unwrap_or(atom);
    if !unsigned.starts_with(|c: char| c.is_ascii_digit()) {
        return Ok(false);
    }
    let numeric = match number_literal(unsigned) {
        Err(_) if number(&format!("-{unsigned}")) == Ok(Token::Int(i64::MIN)) =>
            Some(Token::MinimumMagnitude),
        result => result?,
    };
    let Some(numeric) = numeric else { return Ok(false); };
    if unsigned.len() != atom.len() {
        tokens.push(Token::Word(atom[..1].into()));
    }
    tokens.push(numeric);
    Ok(true)
}

fn append_word(word: &str, tokens: &mut Vec<Token>) -> Result<()> {
    if word.contains('&') && word != "&" { return Err("address marker & requires spaces or brackets on both sides".into()); }
    if !word.is_empty() && !append_number(word, tokens)? {
        tokens.push(Token::Word(word.into()));
    }
    Ok(())
}

fn atom_tokens(atom: &str, tokens: &mut Vec<Token>) -> Result<()> {
    let mut parts = atom.split('.');
    let first = parts.next().unwrap_or_default();
    // Only the dot inside a number belongs to its token. Remaining dots are field separators.
    if let Some(second) = parts.clone().next()
        && first.strip_prefix(['+', '-']).unwrap_or(first).starts_with(|c: char| c.is_ascii_digit())
        && append_number(&format!("{first}.{second}"), tokens)?
    {
        parts.next();
    } else {
        append_word(first, tokens)?;
    }
    for part in parts {
        tokens.push(Token::Word(".".into()));
        append_word(part, tokens)?;
    }
    Ok(())
}

pub fn lex(source: &str) -> Result<Vec<Line>> {
    if source.starts_with('\u{feff}') { return Err("unexpected UTF-8 BOM (line 1)".into()); }
    let mut lines: Vec<Line> = Vec::new();
    let mut comment = None;
    let mut open: Vec<(bool, usize)> = Vec::new();
    for (row, line) in source.lines().enumerate() {
        let mut chars = line.chars().peekable();
        let mut indent = 0;
        while matches!(chars.peek(), Some(' ' | '\t')) {
            indent += if chars.next() == Some('\t') { 4 } else { 1 };
        }
        if comment.is_none() && open.is_empty() && chars.peek().is_some_and(|c| c.is_whitespace()) {
            return Err(format!("indentation must use ASCII spaces or tabs (line {})", row + 1));
        }
        let mut tokens = Vec::new();
        let mut else_tail: Option<(usize, usize)> = None;
        while let Some(c) = chars.next() {
            if comment.is_some() {
                if c == '*' && chars.next_if_eq(&'/').is_some() { comment = None; }
                continue;
            }
            if c == '/' {
                if chars.next_if_eq(&'/').is_some() { break; }
                if chars.next_if_eq(&'*').is_some() { comment = Some(row + 1); continue; }
            }
            let tail_start = (word(tokens.first()) == Some("else") && !c.is_whitespace())
                .then(|| line.chars().count() - chars.clone().count() - 1);
            let result: Result<Token> = if c.is_whitespace() {
                continue;
            } else if c == '"' {
                let mut value = String::new();
                let mut closed = false;
                while let Some(next) = chars.next() {
                    match next {
                        '"' => { closed = true; break; }
                        '\\' => {
                            let escaped = match chars.next() {
                                Some('n') => '\n', Some('r') => '\r', Some('t') => '\t',
                                Some('"') => '"', Some('\\') => '\\',
                                Some('u') if chars.next_if_eq(&'{').is_some() => {
                                    let mut digits = String::new();
                                    while let Some(digit) = chars.next_if(|ch| ch.is_ascii_hexdigit()) { digits.push(digit); }
                                    if chars.next_if_eq(&'}').is_none() {
                                        return Err(format!("unfinished Unicode escape (line {})", row + 1));
                                    }
                                    u32::from_str_radix(&digits, 16).ok().and_then(char::from_u32)
                                        .ok_or_else(|| format!("invalid Unicode escape (line {})", row + 1))?
                                }
                                _ => return Err(format!("invalid escape (line {})", row + 1)),
                            };
                            value.push(escaped);
                        }
                        '\r' => return Err(format!("unescaped carriage return (line {})", row + 1)),
                        _ => value.push(next),
                    }
                }
                if closed { Ok(Token::Str(value)) } else { Err("unfinished string".into()) }
            } else if c == '.' && chars.next_if_eq(&'.').is_some() {
                let op = if chars.next_if_eq(&'.').is_some() { "..." } else { ".." };
                Ok(Token::Word(op.into()))
            } else if delimiter(c) || (c == '~' && word(tokens.last()) == Some("function")) {
                Ok(Token::Word(c.to_string()))
            } else if c == '\0' {
                Err("NUL in source".into())
            } else {
                let mut atom = String::from(c);
                while let Some(&next) = chars.peek() {
                    if next.is_whitespace() || delimiter(next) || next == '\0' {
                        break;
                    }
                    if (next == '.' && chars.clone().nth(1) == Some('.'))
                        || (next == '/' && matches!(chars.clone().nth(1), Some('/' | '*')))
                    {
                        break;
                    }
                    atom.push(chars.next().unwrap());
                }
                atom_tokens(&atom, &mut tokens).map_err(|err| format!("{err} (line {})", row + 1))?;
                if let Some(start) = tail_start {
                    let end = line.chars().count() - chars.clone().count();
                    else_tail = Some((else_tail.map_or(start, |(first, _)| first), end));
                }
                continue;
            };
            tokens.push(result.map_err(|err| format!("{err} (line {})", row + 1))?);
            if let Some(start) = tail_start {
                let end = line.chars().count() - chars.clone().count();
                else_tail = Some((else_tail.map_or(start, |(first, _)| first), end));
            }
        }
        if tokens.is_empty() { continue; }
        // A line break inside ( ) or [ ] is a space, so those rows join the line that opened them.
        let continued = !open.is_empty();
        if continued && word(tokens.first()).is_some_and(statement_keyword) { break; }
        let mut previous = lines.last().filter(|_| continued).and_then(|line| line.tokens.last());
        for token in &tokens {
            if matches!(token, Token::MinimumMagnitude) && word(previous) != Some("-") {
                return Err(format!("integer out of range (line {})", row + 1));
            }
            previous = Some(token);
        }
        for token in &tokens {
            match word(Some(token)) {
                Some(bracket @ ("(" | "[")) => open.push((bracket == "(", row + 1)),
                Some(bracket @ (")" | "]")) if open.last().is_some_and(|(round, _)| *round == (bracket == ")")) => { open.pop(); }
                _ => {}
            }
        }
        match lines.last_mut().filter(|_| continued) {
            Some(line) => {
                line.rows.push((line.tokens.len(), row + 1));
                line.tokens.extend(tokens);
            }
            None => lines.push(Line { number: row + 1, indent, tokens, rows: Vec::new(), else_tail }),
        }
    }
    if let Some((round, line)) = open.last() {
        return Err(format!("unclosed {:?} (line {line})", if *round { "(" } else { "[" }));
    }
    if let Some(line) = comment { return Err(format!("unfinished block comment (line {line})")); }
    Ok(lines)
}

#[derive(Clone)]
pub struct Symbol {
    pub text: String,
    pub slot: usize,
    pub builtin: bool,
}

impl From<String> for Symbol {
    fn from(text: String) -> Self { Self { text, slot: usize::MAX, builtin: false } }
}

#[derive(Clone)]
pub enum Expr {
    Literal(Token),
    Bool(bool),
    Name(Symbol),
    Vec(Vec<(Option<Expr>, Expr)>),
    Address(Box<Expr>),
    Get(Box<Expr>, Box<Expr>),
    Field(Box<Expr>, String),
    Call(Box<Expr>, Vec<(Option<Expr>, Expr)>),
    Range(Box<Expr>, Box<Expr>),
    Expand(Box<Expr>),
    Unary(Symbol, Box<Expr>),
    Binary(Symbol, Box<Expr>, Box<Expr>),
    Compare(Box<Expr>, Vec<(Symbol, Expr)>),
    // Marks the line of an expression, an entry or a comparison in a statement of several lines.
    At(usize, Box<Expr>),
}

impl Expr {
    // Splits off the line of an expression.
    pub fn located(&self) -> (Option<usize>, &Expr) {
        match self {
            Expr::At(line, expr) => (Some(*line), expr),
            expr => (None, expr),
        }
    }

    fn without_line(self) -> Expr {
        match self { Expr::At(_, expr) => *expr, expr => expr }
    }
}

#[derive(Clone)]
pub struct Function {
    pub name: String,
    pub types: Vec<String>,
    pub params: Vec<String>,
    pub param_slots: Vec<usize>,
    pub body: Vec<Stmt>,
    pub line: usize,
    pub public: bool,
    pub override_: bool,
}

#[derive(Clone)]
pub struct Field {
    pub line: usize,
    pub name: String,
    pub kind: String,
    pub public: bool,
}

#[derive(Clone)]
pub struct Class {
    pub line: usize,
    pub name: String,
    pub parent: Option<String>,
    pub fields: Vec<Field>,
    pub methods: Vec<Rc<Function>>,
}

impl Class {
    // Constructors and destructors share a name with the object and cannot be called as methods.
    pub fn methods_named<'a>(&'a self, name: &'a str) -> impl Iterator<Item = &'a Rc<Function>> {
        self.methods.iter().filter(move |f| f.name == name && f.name != self.name && !f.name.starts_with('~'))
    }

    pub fn constructors(&self) -> impl Iterator<Item = &Rc<Function>> {
        self.methods.iter().filter(|f| f.name == self.name)
    }
}

#[derive(Clone)]
pub enum Kind {
    Set(Expr, String, Expr, bool),
    Expression(Expr),
    Return(Option<Expr>),
    If(Expr, Vec<Stmt>, Vec<Stmt>),
    Loop(Expr, Vec<Stmt>),
    Break,
    Next,
    For(Symbol, Expr, Vec<Stmt>),
}

#[derive(Clone)]
pub struct Stmt { pub line: usize, pub kind: Kind }

pub struct Program {
    pub body: Vec<Stmt>,
    pub functions: Vec<(Rc<Function>, bool)>,
    pub classes: Vec<(Class, bool)>,
    pub special: Vec<(String, Vec<Expr>, Expr, usize)>,
}

#[derive(Clone, Default)]
pub struct Ops {
    pub infix: HashSet<String>,
    pub prefix: HashSet<String>,
    pub postfix: HashSet<String>,
    pub compare: HashSet<String>,
}

impl Ops {
    pub fn insert(&mut self, name: &str, style: &str) {
        match style {
            "prefix" => &mut self.prefix,
            "postfix" => &mut self.postfix,
            "comparison" => &mut self.compare,
            _ => &mut self.infix,
        }.insert(name.to_string());
    }

    fn precedence(&self, op: &str) -> Option<u8> {
        Some(match op {
            "or" => 1, "and" => 2,
            "==" | "!=" | "<" | "<=" | ">" | ">=" => 4,
            "+" | "-" => 6, "*" | "/" | "%" => 7, "^" => 9,
            op if self.compare.contains(op) => 4,
            op if self.infix.contains(op) => 5,
            _ => return None,
        })
    }
}

struct Cursor<'a> { line: &'a Line, tokens: &'a [Token], pos: usize, ops: &'a Ops }

impl<'a> Cursor<'a> {
    fn new(line: &'a Line, ops: &'a Ops) -> Self { Self { line, tokens: &line.tokens, pos: 0, ops } }
    fn peek(&self) -> Option<&'a str> { word(self.tokens.get(self.pos)) }
    fn at(&self, s: &str) -> bool { self.peek() == Some(s) }
    fn eat(&mut self, s: &str) -> bool {
        if self.at(s) { self.pos += 1; true } else { false }
    }
    fn expect(&mut self, s: &str) -> Result<()> {
        if self.eat(s) { Ok(()) } else { Err(self.expected(&format!("{s:?}"))) }
    }
    fn expected(&self, what: &str) -> String {
        self.error(match self.tokens.get(self.pos) {
            Some(token) => format!("expected {what}, found {}", found(token)),
            None => format!("expected {what}"),
        })
    }
    // Reports an error on the row of the next token.
    fn error(&self, message: String) -> String { on_line(message, self.line.row(self.pos)) }
    // Marks the row of a token. A statement of one line needs no marks.
    fn at_token(&self, token: usize, expr: Expr) -> Expr {
        if self.line.rows.is_empty() { expr } else { Expr::At(self.line.row(token), Box::new(expr)) }
    }
    fn name(&mut self) -> Result<String> {
        let name = self.peek().filter(|s| bare_name(s))
            .ok_or_else(|| self.expected("a name"))?.to_string();
        self.pos += 1;
        Ok(name)
    }
    fn end(&self) -> Result<()> {
        if self.pos == self.tokens.len() { Ok(()) } else {
            Err(self.error(format!("unexpected {}", found(&self.tokens[self.pos]))))
        }
    }
    // An assignment cannot appear inside a condition or parentheses.
    fn no_assignment(&self) -> Result<()> {
        if self.at("=") { Err(self.error("unexpected \"=\"; use \"==\" to compare".into())) } else { Ok(()) }
    }
    fn condition(&mut self) -> Result<Expr> {
        let condition = self.expr(0)?;
        self.no_assignment()?;
        self.end()?;
        Ok(condition)
    }

    fn expr(&mut self, min: u8) -> Result<Expr> {
        let token = self.tokens.get(self.pos).ok_or_else(|| self.expected("an expression"))?.clone();
        let start = self.pos;
        self.pos += 1;
        let mut left = match token {
            Token::Word(ref s) if s == "(" => {
                let result = self.expr(0)?;
                self.no_assignment()?;
                self.expect(")")?;
                result
            }
            Token::Word(ref s) if s == "[" => {
                Expr::Vec(self.entries("]")?)
            }
            Token::Word(ref s) if s == "&" => {
                let body = self.expr(10)?;
                self.at_token(start, Expr::Address(Box::new(body)))
            }
            Token::Word(ref s) if s == "true" || s == "false" => Expr::Bool(s == "true"),
            Token::Word(s) if s == "not" || s == "+" || s == "-" || self.ops.prefix.contains(&s) => {
                if s == "-" && matches!(self.tokens.get(self.pos), Some(Token::MinimumMagnitude))
                    && word(self.tokens.get(self.pos + 1)) != Some("^") {
                    self.pos += 1;
                    Expr::Literal(Token::Int(i64::MIN))
                } else {
                    let power = if s == "not" { 3 } else { 8 };
                    let operand = self.expr(power)?;
                    self.at_token(start, Expr::Unary(s.into(), Box::new(operand)))
                }
            }
            Token::MinimumMagnitude => { self.pos = start; return Err(self.error("integer out of range".into())); }
            Token::Word(s) if bare_name(&s) && self.ops.precedence(&s).is_none()
                && !self.ops.postfix.contains(&s) => self.at_token(start, Expr::Name(s.into())),
            Token::Word(_) => { self.pos = start; return Err(self.expected("an expression")); }
            other => Expr::Literal(other),
        };

        while let Some(op) = self.peek() {
            let start = self.pos;
            match op {
                "(" => {
                    self.pos += 1;
                    let args = self.entries(")")?;
                    left = self.at_token(start, Expr::Call(Box::new(left), args));
                    continue;
                }
                "[" => {
                    self.pos += 1;
                    let index = self.sequence()?;
                    self.expect("]")?;
                    left = self.at_token(start, Expr::Get(Box::new(left), Box::new(index)));
                    continue;
                }
                "." => {
                    self.pos += 1;
                    let name = self.name()?;
                    left = self.at_token(start + 1, Expr::Field(Box::new(left), name));
                    continue;
                }
                op if self.ops.postfix.contains(op) => {
                    self.pos += 1;
                    left = self.at_token(start, Expr::Unary(op.to_string().into(), Box::new(left)));
                    continue;
                }
                _ => {}
            }
            let Some(power) = self.ops.precedence(op).filter(|power| *power >= min) else { break; };
            self.pos += 1;
            let right = self.expr(if op == "^" { power } else { power + 1 })?;
            if power == 4 {
                let mut chain = vec![(op.to_string().into(), self.at_token(start, right))];
                while let Some(next) = self.peek().filter(|op| self.ops.precedence(op) == Some(4)) {
                    let start = self.pos;
                    self.pos += 1;
                    let right = self.expr(5)?;
                    chain.push((next.to_string().into(), self.at_token(start, right)));
                }
                left = Expr::Compare(Box::new(left), chain);
            } else {
                left = self.at_token(start, Expr::Binary(op.to_string().into(), Box::new(left), Box::new(right)));
            }
        }
        Ok(left)
    }

    fn sequence(&mut self) -> Result<Expr> {
        let first = self.expr(0)?;
        if self.eat("..") {
            Ok(Expr::Range(Box::new(first), Box::new(self.expr(0)?)))
        } else if self.eat("...") {
            Ok(Expr::Expand(Box::new(first)))
        } else {
            Ok(first)
        }
    }

    fn entries(&mut self, close: &str) -> Result<Vec<(Option<Expr>, Expr)>> {
        let mut entries = Vec::new();
        if self.eat(close) { return Ok(entries); }
        loop {
            let start = self.pos;
            let first = self.sequence()?;
            entries.push(if self.eat(":") {
                let value = self.expr(0)?;
                (Some(first), self.at_token(start, value))
            } else if matches!(first, Expr::Range(..) | Expr::Expand(_)) {
                (None, self.at_token(start, first))
            } else { (None, first) });
            if self.eat(close) { return Ok(entries); }
            self.expect(",")?;
        }
    }

    fn types(&mut self) -> Result<Vec<String>> {
        self.expect("(")?;
        let mut types = Vec::new();
        if self.eat(")") { return Ok(types); }
        loop {
            let kind = self.peek().ok_or_else(|| self.error("expected a parameter type".into()))?.to_string();
            if !is_type(&kind) { return Err(self.error(format!("unsupported parameter type {kind}"))); }
            self.pos += 1;
            types.push(kind);
            if self.eat(")") { return Ok(types); }
            self.expect(",")?;
        }
    }

    fn names(&mut self) -> Result<Vec<String>> {
        self.expect("(")?;
        let mut names = Vec::new();
        if self.eat(")") { return Ok(names); }
        loop {
            names.push(self.name()?);
            if self.eat(")") { return Ok(names); }
            self.expect(",")?;
        }
    }
}

pub fn operator_header(line: &Line) -> Result<Option<(String, String, bool)>> {
    let exported = word(line.tokens.first()) == Some("export");
    let index = usize::from(exported);
    let kind = word(line.tokens.get(index));
    if !matches!(kind, Some("operator" | "comparison")) { return Ok(None); }
    let default_ops = Ops::default();
    let mut c = Cursor::new(line, &default_ops);
    c.pos = index + 1;
    let prefix = !c.at("(");
    if !prefix { c.types()?; }
    let name = c.peek().filter(|name| operator_name(name)).ok_or_else(|| c.error("expected an operator name".into()))?.to_string();
    c.pos += 1;
    let style = if kind == Some("comparison") { "comparison" }
        else if prefix { "prefix" } else if c.at("(") { "infix" } else { "postfix" };
    Ok(Some((name, style.into(), exported)))
}

pub fn imports(lines: &[Line]) -> Result<Vec<(usize, String)>> {
    let mut imports = Vec::new();
    let mut has_body = false;
    for line in lines {
        if word(line.tokens.first()) != Some("import") {
            has_body = true;
            continue;
        }
        if line.indent != 0 || has_body { return Err(format!("import must be at the start of the file (line {})", line.number)); }
        for (index, token) in line.tokens[1..].iter().enumerate() {
            match (index % 2, token) {
                (0, Token::Str(path)) => imports.push((line.number, path.clone())),
                (1, Token::Word(comma)) if comma == "," => {}
                _ => return Err(format!("expected a quoted import path (line {})", line.number)),
            }
        }
        if line.tokens.len() % 2 != 0 { return Err(format!("expected a quoted import path (line {})", line.number)); }
    }
    Ok(imports)
}

pub enum ParseError {
    Message(String),
    ElseArguments { line: usize, start: usize, end: usize },
}

// Adds a line to an error that does not name one yet.
pub fn on_line(message: String, line: usize) -> String {
    if message.contains("(line ") { message } else { format!("{message} (line {line})") }
}

type ParseResult<T> = std::result::Result<T, ParseError>;

impl From<String> for ParseError {
    fn from(message: String) -> Self { Self::Message(message) }
}

impl From<&str> for ParseError {
    fn from(message: &str) -> Self { Self::Message(message.into()) }
}

impl ParseError {
    fn on_line(self, line: usize) -> Self {
        match self {
            Self::Message(message) => Self::Message(on_line(message, line)),
            error => error,
        }
    }
}

pub fn parse(lines: &[Line], ops: &Ops) -> ParseResult<Program> {
    let mut p = Parser { lines, i: 0, ops, loops: 0 };
    let mut program = Program { body: Vec::new(), functions: Vec::new(), classes: Vec::new(), special: Vec::new() };
    while let Some(line) = p.lines.get(p.i) {
        let line = line.clone();
        if line.indent != 0 { return Err(format!("unexpected indentation (line {})", line.number).into()); }
        p.i += 1;
        let mut c = Cursor::new(&line, ops);
        let export = c.eat("export");
        let result: ParseResult<()> = (|| {
            match c.peek() {
                Some("import") => {}
                Some("function") => {
                    let function = p.function(&mut c, &line, true, false)?;
                    if function.name.starts_with('~') { return Err("destructor must be inside an object".into()); }
                    program.functions.push((Rc::new(function), export));
                }
                Some("operator" | "comparison") => {
                    let (name, _, _) = operator_header(&line)?.ok_or("expected operator")?;
                    c.pos += 1;
                    let mut types = if c.at("(") { c.types()? } else { Vec::new() };
                    c.pos += 1;
                    if c.at("(") { types.extend(c.types()?); }
                    program.functions.push((Rc::new(p.function_tail(&mut c, &line, name, types, true, false)?), export));
                }
                Some("object") => program.classes.push((p.class(&mut c, &line)?, export)),
                _ => {
                    let stmt = p.statement(&mut c, &line, export)?;
                    if let Kind::Set(Expr::Call(callee, args), op, value, exported) = &stmt.kind {
                        let (_, Expr::Name(name)) = callee.located() else { return Err("expected a function name in a one-value definition".into()); };
                        if op != "=" || *exported || !program.functions.iter().any(|(f, _)| f.name == name.text) {
                            return Err("one-value definition must follow its function in this file".into());
                        }
                        let args = args.iter().map(|(key, argument)| {
                            if key.is_none() { Ok(argument.clone()) } else { Err("one-value definitions take positional arguments") }
                        }).collect::<std::result::Result<Vec<_>, _>>()?;
                        program.special.push((name.text.clone(), args, value.clone(), line.number));
                    } else {
                        program.body.push(stmt);
                    }
                }
            }
            Ok(())
        })();
        result.map_err(|error| error.on_line(line.number))?;
    }
    Ok(program)
}

struct Parser<'a> {
    lines: &'a [Line],
    i: usize,
    ops: &'a Ops,
    loops: usize, // enclosing for and loop blocks
}

impl Parser<'_> {
    fn block(&mut self, parent: usize) -> ParseResult<Vec<Stmt>> {
        let indent = self.lines.get(self.i).filter(|line| line.indent > parent).ok_or("expected an indented block")?.indent;
        let mut stmts = Vec::new();
        while let Some(line) = self.lines.get(self.i).filter(|line| line.indent >= indent).cloned() {
            if line.indent != indent { return Err(format!("unexpected indentation (line {})", line.number).into()); }
            self.i += 1;
            let mut c = Cursor::new(&line, self.ops);
            stmts.push(self.statement(&mut c, &line, false)
                .map_err(|error| error.on_line(line.number))?);
        }
        Ok(stmts)
    }

    fn loop_block(&mut self, parent: usize) -> ParseResult<Vec<Stmt>> {
        self.loops += 1;
        let body = self.block(parent);
        self.loops -= 1;
        body
    }

    fn statement(&mut self, c: &mut Cursor<'_>, line: &Line, export: bool) -> ParseResult<Stmt> {
        let kind = match c.peek() {
            Some("if") if !export => self.if_branch(c, line.indent)?,
            Some("elif") => return Err("elif must follow an if or elif block".into()),
            Some("loop") if !export => {
                c.pos += 1;
                let cond = c.condition()?;
                Kind::Loop(cond, self.loop_block(line.indent)?)
            }
            Some(word @ ("break" | "next")) if !export => {
                if self.loops == 0 { return Err(format!("{word} must be inside for or loop").into()); }
                c.pos += 1;
                if word == "break" { Kind::Break } else { Kind::Next }
            }
            Some("for") if !export => {
                c.pos += 1;
                let name = c.name()?;
                if self.ops.precedence(&name).is_some() || self.ops.prefix.contains(&name) || self.ops.postfix.contains(&name) {
                    return Err(format!("{name:?} is reserved by another definition").into());
                }
                c.expect("in")?;
                let values = c.expr(0)?;
                c.end()?;
                Kind::For(name.into(), values, self.loop_block(line.indent)?)
            }
            Some("return") if !export => {
                c.pos += 1;
                Kind::Return(if c.pos == c.tokens.len() { None } else { Some(c.expr(0)?) })
            }
            _ => {
                let target = if c.peek().is_some_and(bare_name)
                    && matches!(word(c.tokens.get(c.pos + 1)), Some("=" | "+=" | "-=" | "*=" | "/="))
                {
                    Expr::Name(c.name()?.into())
                } else {
                    c.expr(0)?
                };
                if let Some(op @ ("=" | "+=" | "-=" | "*=" | "/=")) = c.peek() {
                    c.pos += 1;
                    if export && !matches!(&target, Expr::Name(_)) { return Err("expected an exported name".into()); }
                    Kind::Set(target.without_line(), op.to_string(), c.expr(0)?, export)
                } else if export { return Err("expected a definition after export".into()); }
                else { Kind::Expression(target) }
            }
        };
        c.end()?;
        Ok(Stmt { line: line.number, kind })
    }

    fn if_branch(&mut self, c: &mut Cursor<'_>, indent: usize) -> ParseResult<Kind> {
        c.pos += 1;
        let condition = c.condition()?;
        let yes = self.block(indent)?;
        let mut no = Vec::new();
        if let Some(next) = self.lines.get(self.i).filter(|line| line.indent == indent).cloned() {
            match word(next.tokens.first()) {
                Some("elif") => {
                    self.i += 1;
                    let mut cursor = Cursor::new(&next, self.ops);
                    let kind = self.if_branch(&mut cursor, indent)
                        .map_err(|error| error.on_line(next.number))?;
                    no.push(Stmt { line: next.number, kind });
                }
                Some("else") => {
                    if let Some((start, end)) = next.else_tail {
                        return Err(ParseError::ElseArguments { line: next.number, start, end });
                    }
                    self.i += 1;
                    no = self.block(indent)?;
                }
                _ => {}
            }
        }
        Ok(Kind::If(condition, yes, no))
    }

    fn function(&mut self, c: &mut Cursor<'_>, line: &Line, public: bool, override_: bool) -> ParseResult<Function> {
        c.expect("function")?;
        let destructor = c.eat("~");
        let mut name = c.name()?;
        if destructor { name.insert(0, '~'); }
        let types = c.types()?;
        if destructor && !types.is_empty() { return Err("destructor must have no arguments".into()); }
        self.function_tail(c, line, name, types, public, override_)
    }

    fn function_tail(&mut self, c: &mut Cursor<'_>, line: &Line, name: String, types: Vec<String>, public: bool, override_: bool) -> ParseResult<Function> {
        let params = if c.eat("as") { c.names()? } else { Vec::new() };
        c.end()?;
        if types.len() != params.len() || params.iter().collect::<HashSet<_>>().len() != params.len() {
            return Err("invalid function signature".into());
        }
        Ok(Function { name, types, params, param_slots: Vec::new(), body: self.block(line.indent)?, line: line.number, public, override_ })
    }

    fn class(&mut self, c: &mut Cursor<'_>, line: &Line) -> ParseResult<Class> {
        c.expect("object")?;
        let name = c.name()?;
        let parent = if c.eat("from") { Some(c.name()?) } else { None };
        c.expect("{")?;
        c.end()?;
        let mut class = Class { line: line.number, name, parent, fields: Vec::new(), methods: Vec::new() };
        let mut public = false;
        let mut override_ = false;
        while let Some(member) = self.lines.get(self.i).cloned() {
            self.i += 1;
            let closed = self.member(&member, line.indent, &mut class, &mut public, &mut override_)
                .map_err(|error| error.on_line(member.number))?;
            if closed { return Ok(class); }
        }
        Err("object needs a closing brace".into())
    }

    // Adds one row of an object to the class. Returns true at the closing brace.
    fn member(&mut self, member: &Line, indent: usize, class: &mut Class, public: &mut bool, override_: &mut bool) -> ParseResult<bool> {
        let mut m = Cursor::new(member, self.ops);
        if m.eat("}") {
            m.end()?;
            if member.indent != indent || *override_ { return Err("invalid object closing brace".into()); }
            return Ok(true);
        }
        if m.eat("public") || m.eat("private") {
            *public = word(member.tokens.first()) == Some("public");
            m.expect(":")?;
        } else if m.eat("@override") {
            *override_ = true;
        } else if m.at("function") {
            let method = self.function(&mut m, member, *public, *override_)?;
            if method.name.starts_with('~') && method.name[1..] != class.name {
                return Err("destructor name must match the object".into());
            }
            class.methods.push(Rc::new(method));
            *override_ = false;
        } else {
            let kind = m.name()?;
            if !is_type(&kind) { return Err(format!("unknown field type {kind}").into()); }
            class.fields.push(Field { line: member.number, name: m.name()?, kind, public: *public });
        }
        m.end()?;
        Ok(false)
    }
}

pub fn is_type(s: &str) -> bool {
    matches!(s, "num" | "str" | "bool" | "*vec" | "func") || object_type(s).is_some()
}

pub fn object_type(kind: &str) -> Option<&str> {
    kind.strip_prefix('*').filter(|name| !matches!(*name, "" | "vec" | "obj" | "inst") && bare_name(name) && !name.starts_with('*'))
}
