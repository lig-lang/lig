//! 字句解析：ソースを字句（トークン）の並びに分ける（Python 版の lexer.py と同じ動き）。

use crate::error::{LigError, LigResult, py_repr};
use crate::num::{Num, parse_number};

/// 区切りの記号（仕様 2）。前後にスペースを置かなくてよい。
pub const DELIMITERS: &str = "()[]{},:\"";

/// 組み込みの演算子（仕様 4・6）。前後をスペースで区切って書く。
pub const SYMBOL_OPERATORS: [&str; 15] = [
    "+", "-", "*", "/", "%", "^", "==", "!=", "<", ">", "<=", ">=", "..", "...", "=",
];
pub const WORD_OPERATORS: [&str; 3] = ["and", "or", "not"];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Number,
    String,
    Name,
    Op,
    Delim,
    Path,
    Newline,
    Indent,
    Dedent,
    Eof,
}

#[derive(Debug, Clone, PartialEq)]
pub enum TokenValue {
    None,
    Num(Num),
    Text(String),
}

#[derive(Debug, Clone, PartialEq)]
pub struct Token {
    pub kind: Kind,
    pub value: TokenValue,
    pub line: u32,
    /// ソースでの書き方（Error で式を示すときに使う）
    pub text: String,
}

impl Token {
    /// NAME・OP・DELIM・STRING・PATH の文字列の値。
    pub fn text_value(&self) -> &str {
        match &self.value {
            TokenValue::Text(s) => s,
            _ => "",
        }
    }

    pub fn is(&self, kind: Kind, value: &str) -> bool {
        self.kind == kind && self.text_value() == value
    }
}

fn is_word_char(c: char) -> bool {
    ('!'..='~').contains(&c) && !DELIMITERS.contains(c)
}

/// Python の `str.isspace` と同じ判定（Unicode の White_Space に、U+001C〜U+001F を足したもの）。
pub fn py_isspace(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

fn describe_char(c: char) -> String {
    let kind = if py_isspace(c) {
        "whitespace character"
    } else {
        "character"
    };
    format!("{kind} U+{:04X}", c as u32)
}

/// ファイルのバイト列を UTF-8 として読む。改行は変えない（単独の CR も残す）。
///
/// UTF-8 として読めないときは、その位置の行番号を付けて Error にする。
pub fn decode_source(data: &[u8]) -> LigResult<String> {
    match std::str::from_utf8(data) {
        Ok(s) => Ok(s.to_string()),
        Err(e) => {
            let start = e.valid_up_to();
            let line = data[..start].iter().filter(|&&b| b == b'\n').count() as u32 + 1;
            Err(LigError::at(
                format!("the file is not valid UTF-8 (byte 0x{:02X})", data[start]),
                line,
            ))
        }
    }
}

pub fn tokenize(source: &str) -> LigResult<Vec<Token>> {
    if source.starts_with('\u{feff}') {
        // 見えない文字として Error にする。BOM だと分かる文にする（仕様 2）。
        return Err(LigError::at(
            "the file starts with a BOM; save it as UTF-8 without BOM",
            1,
        ));
    }
    Lexer::new(source).run()
}

struct Lexer {
    src: Vec<char>,
    pos: usize,
    line: u32,
    tokens: Vec<Token>,
    /// 括弧の深さ。括弧の中では改行と字下げを無視する。
    depth: usize,
    indents: Vec<String>,
    at_line_start: bool,
}

impl Lexer {
    fn new(source: &str) -> Self {
        Lexer {
            src: source.replace("\r\n", "\n").chars().collect(),
            pos: 0,
            line: 1,
            tokens: Vec::new(),
            depth: 0,
            indents: vec![String::new()],
            at_line_start: true,
        }
    }

    fn error<T>(&self, message: impl Into<String>) -> LigResult<T> {
        Err(LigError::at(message, self.line))
    }

    fn peek(&self, offset: usize) -> Option<char> {
        self.src.get(self.pos + offset).copied()
    }

    fn starts_with(&self, at: usize, s: &str) -> bool {
        s.chars()
            .enumerate()
            .all(|(k, c)| self.src.get(at + k) == Some(&c))
    }

    fn add(&mut self, kind: Kind, value: TokenValue, text: String) {
        self.tokens.push(Token {
            kind,
            value,
            line: self.line,
            text,
        });
    }

    fn add_text(&mut self, kind: Kind, s: String) {
        self.add(kind, TokenValue::Text(s.clone()), s);
    }

    fn add_plain(&mut self, kind: Kind) {
        self.add(kind, TokenValue::None, String::new());
    }

    fn run(mut self) -> LigResult<Vec<Token>> {
        while self.pos < self.src.len() {
            if self.at_line_start && self.depth == 0 {
                self.handle_indent()?;
                continue;
            }
            let c = self.src[self.pos];
            if c == '\n' {
                if self.depth == 0 {
                    self.add_plain(Kind::Newline);
                    self.at_line_start = true;
                }
                self.pos += 1;
                self.line += 1;
            } else if c == ' ' || c == '\t' {
                self.pos += 1;
            } else if self.starts_with(self.pos, "//") {
                self.skip_line_comment();
            } else if self.starts_with(self.pos, "/*") {
                self.skip_block_comment()?;
            } else if c == '"' {
                self.read_string()?;
            } else if DELIMITERS.contains(c) {
                self.read_delimiter(c);
            } else if is_word_char(c) {
                self.read_word()?;
            } else {
                // コードの区切りに使える空白は ASCII のスペースとタブだけ（仕様 2）。
                return self.error(format!("{} cannot be used in code", describe_char(c)));
            }
        }
        if let Some(last) = self.tokens.last()
            && !matches!(last.kind, Kind::Newline | Kind::Dedent)
        {
            self.add_plain(Kind::Newline);
        }
        while self.indents.len() > 1 {
            self.indents.pop();
            self.add_plain(Kind::Dedent);
        }
        self.add_plain(Kind::Eof);
        Ok(self.tokens)
    }

    fn skip_spaces(&mut self) {
        while matches!(self.peek(0), Some(' ') | Some('\t')) {
            self.pos += 1;
        }
    }

    /// 行頭の字下げを調べ、空行とコメントだけの行は飛ばす。
    fn handle_indent(&mut self) -> LigResult<()> {
        let start = self.pos;
        self.skip_spaces();
        let indent: String = self.src[start..self.pos].iter().collect();
        match self.peek(0) {
            Some('\n') => {
                self.pos += 1;
                self.line += 1;
                return Ok(());
            }
            None => return Ok(()),
            _ => {}
        }
        if self.starts_with(self.pos, "//") {
            self.skip_line_comment();
            return Ok(());
        }
        if self.starts_with(self.pos, "/*") {
            self.skip_block_comment()?;
            // コメントの後に同じ行で何か続くときは、その字下げで行を始める。
            self.skip_spaces();
            if matches!(self.peek(0), Some('\n') | None) {
                return Ok(());
            }
        }
        self.at_line_start = false;
        let current = self.indents.last().cloned().unwrap_or_default();
        if indent == current {
            return Ok(());
        }
        if indent.starts_with(&current) {
            self.indents.push(indent);
            self.add_plain(Kind::Indent);
            return Ok(());
        }
        while self.indents.last().map(String::as_str) != Some(indent.as_str()) {
            let top = self.indents.last().cloned().unwrap_or_default();
            if !top.starts_with(&indent) || self.indents.len() == 1 {
                return self.error("inconsistent indentation");
            }
            self.indents.pop();
            self.add_plain(Kind::Dedent);
        }
        Ok(())
    }

    fn skip_line_comment(&mut self) {
        while !matches!(self.peek(0), Some('\n') | None) {
            self.pos += 1;
        }
    }

    fn skip_block_comment(&mut self) -> LigResult<()> {
        let start_line = self.line;
        let mut end = self.pos + 2;
        while !self.starts_with(end, "*/") {
            if end >= self.src.len() {
                return Err(LigError::at("unterminated comment /* */", start_line));
            }
            end += 1;
        }
        self.line += self.src[self.pos..end]
            .iter()
            .filter(|&&c| c == '\n')
            .count() as u32;
        self.pos = end + 2;
        Ok(())
    }

    fn read_delimiter(&mut self, c: char) {
        if "([{".contains(c) {
            self.depth += 1;
        } else if ")]}".contains(c) {
            self.depth = self.depth.saturating_sub(1);
        }
        self.add_text(Kind::Delim, c.to_string());
        self.pos += 1;
    }

    fn read_string(&mut self) -> LigResult<()> {
        let start = self.pos;
        self.pos += 1; // 開きの "
        let mut chars = String::new();
        loop {
            let Some(c) = self.peek(0) else {
                return self.error("unterminated string");
            };
            match c {
                '\n' => return self.error("newline in string"),
                // 文字列の中の生の CR も行を変えるものとして Error（仕様 3）。
                '\r' => {
                    return self
                        .error("a CR (U+000D) cannot be written as is in a string; write \\r");
                }
                '"' => {
                    self.pos += 1;
                    break;
                }
                '\\' => chars.push(self.read_escape()?),
                c => {
                    chars.push(c);
                    self.pos += 1;
                }
            }
        }
        let text: String = self.src[start..self.pos].iter().collect();
        self.add(Kind::String, TokenValue::Text(chars), text);
        Ok(())
    }

    fn read_escape(&mut self) -> LigResult<char> {
        let next = self.peek(1);
        let simple = match next {
            Some('n') => Some('\n'),
            Some('t') => Some('\t'),
            Some('r') => Some('\r'),
            Some('\\') => Some('\\'),
            Some('"') => Some('"'),
            _ => None,
        };
        if let Some(c) = simple {
            self.pos += 2;
            return Ok(c);
        }
        if next == Some('u') && self.peek(2) == Some('{') {
            let from = self.pos + 3;
            let end = self.src[from..]
                .iter()
                .position(|&c| c == '}')
                .map(|p| from + p);
            let digits: String = match end {
                Some(e) => self.src[from..e].iter().collect(),
                None => String::new(),
            };
            if end.is_none() || digits.is_empty() || !digits.chars().all(|c| c.is_ascii_hexdigit())
            {
                return self.error("invalid \\u{...} escape");
            }
            // 桁が多すぎるものも、範囲を超える番号として扱う（Python の int は桁を選ばない）。
            let trimmed = digits.trim_start_matches('0');
            let code = if trimmed.len() > 8 {
                None
            } else {
                u32::from_str_radix(if trimmed.is_empty() { "0" } else { trimmed }, 16).ok()
            };
            let ch = code.and_then(char::from_u32);
            let Some(ch) = ch else {
                return self.error(format!("invalid character number \\u{{{digits}}}"));
            };
            self.pos = end.unwrap_or(from) + 1;
            return Ok(ch);
        }
        let shown = next.map(String::from).unwrap_or_default();
        self.error(format!("invalid escape \\{shown}"))
    }

    fn read_import_path(&mut self) {
        // `import` の後ろのパス（#36 M1）。パスの文字は読み込むときに確かめる。
        let start = self.pos;
        while self.pos < self.src.len() && is_word_char(self.src[self.pos]) {
            if self.starts_with(self.pos, "//") || self.starts_with(self.pos, "/*") {
                break;
            }
            self.pos += 1;
        }
        let word: String = self.src[start..self.pos].iter().collect();
        self.add_text(Kind::Path, word);
    }

    /// 直前の字句が、行の始めに書いた `import` か。
    fn after_import(&self) -> bool {
        let t = &self.tokens;
        self.depth == 0
            && t.last().is_some_and(|x| x.is(Kind::Name, "import"))
            && (t.len() == 1
                || matches!(
                    t[t.len() - 2].kind,
                    Kind::Newline | Kind::Indent | Kind::Dedent
                ))
    }

    fn read_word(&mut self) -> LigResult<()> {
        if self.after_import() {
            self.read_import_path();
            return Ok(());
        }
        let start = self.pos;
        while self.pos < self.src.len() && is_word_char(self.src[self.pos]) {
            if (self.starts_with(self.pos, "//") || self.starts_with(self.pos, "/*"))
                && self.pos > start
            {
                break;
            }
            self.pos += 1;
        }
        let word: String = self.src[start..self.pos].iter().collect();
        let bytes = word.as_bytes();
        let first = bytes[0];
        let starts_like_number = first.is_ascii_digit()
            || ((first == b'+' || first == b'-') && bytes.len() > 1 && bytes[1].is_ascii_digit());
        if starts_like_number {
            return match parse_number(&word) {
                Err(message) => self.error(message),
                Ok(None) => self.error(format!("invalid number {}", py_repr(&word))),
                Ok(Some(n)) => {
                    self.add(Kind::Number, TokenValue::Num(n), word);
                    Ok(())
                }
            };
        }
        if SYMBOL_OPERATORS.contains(&word.as_str()) || WORD_OPERATORS.contains(&word.as_str()) {
            self.add_text(Kind::Op, word);
        } else if first == b'+' || first == b'-' {
            let f = (first as char).to_string();
            return self.error(format!(
                "a name cannot start with {}: {}",
                py_repr(&f),
                py_repr(&word)
            ));
        } else {
            self.add_text(Kind::Name, word);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn kinds(src: &str) -> Vec<(Kind, String)> {
        tokenize(src)
            .unwrap()
            .into_iter()
            .map(|t| (t.kind, t.text))
            .collect()
    }

    fn err(src: &str) -> String {
        tokenize(src).unwrap_err().to_string()
    }

    #[test]
    fn words_numbers_strings() {
        use Kind::*;
        assert_eq!(
            kinds("x = [a: 1, \"s\\n\"] // c\n"),
            vec![
                (Name, "x".into()),
                (Op, "=".into()),
                (Delim, "[".into()),
                (Name, "a".into()),
                (Delim, ":".into()),
                (Number, "1".into()),
                (Delim, ",".into()),
                (String, "\"s\\n\"".into()),
                (Delim, "]".into()),
                (Newline, "".into()),
                (Eof, "".into()),
            ]
        );
        assert_eq!(kinds("x+1")[0], (Name, "x+1".into()));
    }

    #[test]
    fn indentation() {
        use Kind::*;
        let k: Vec<Kind> = kinds("if a\n    b\nc").into_iter().map(|x| x.0).collect();
        assert_eq!(
            k,
            vec![
                Name, Name, Newline, Indent, Name, Newline, Dedent, Name, Newline, Eof
            ]
        );
        assert_eq!(err("if a\n    b\n  c"), "inconsistent indentation (line 3)");
    }

    #[test]
    fn errors_like_python() {
        assert_eq!(err("print(\"\\z\")"), "invalid escape \\z (line 1)");
        assert_eq!(
            err("x = \"\\u{110000}\""),
            "invalid character number \\u{110000} (line 1)"
        );
        assert_eq!(
            err("x = \"\\u{D800}\""),
            "invalid character number \\u{D800} (line 1)"
        );
        assert_eq!(err("x = \"\\u{}\""), "invalid \\u{...} escape (line 1)");
        assert_eq!(err("\n\"abc"), "unterminated string (line 2)");
        assert_eq!(
            err("x = 1\u{a0}"),
            "whitespace character U+00A0 cannot be used in code (line 1)"
        );
        assert_eq!(
            err("x = é"),
            "character U+00E9 cannot be used in code (line 1)"
        );
        assert_eq!(err("x = 1abc"), "invalid number '1abc' (line 1)");
        assert_eq!(err("x = -a"), "a name cannot start with '-': '-a' (line 1)");
        assert_eq!(err("/* x"), "unterminated comment /* */ (line 1)");
        assert_eq!(
            err("\u{feff}x"),
            "the file starts with a BOM; save it as UTF-8 without BOM (line 1)"
        );
    }

    #[test]
    fn decode() {
        assert_eq!(
            decode_source(b"a\nb\xff").unwrap_err().to_string(),
            "the file is not valid UTF-8 (byte 0xFF) (line 2)"
        );
    }
}
