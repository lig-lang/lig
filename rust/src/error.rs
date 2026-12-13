//! lig の Error（仕様 8）。Python 版の `LigError` と同じ形で書き出す。

use std::fmt;

#[derive(Debug, Clone, PartialEq)]
pub struct LigError {
    pub message: String,
    pub line: Option<u32>,
    /// 次の行から字下げして示すもの（読み方の候補など）
    pub details: Vec<String>,
    /// 起動したファイル以外で起きたときの、そのファイルの名前（#36 M4）
    pub file: Option<String>,
    /// どのファイルの何行目かが決まったか
    pub located: bool,
}

impl LigError {
    pub fn new(message: impl Into<String>) -> Self {
        LigError {
            message: message.into(),
            line: None,
            details: Vec::new(),
            file: None,
            located: false,
        }
    }

    pub fn at(message: impl Into<String>, line: u32) -> Self {
        LigError {
            message: message.into(),
            line: Some(line),
            details: Vec::new(),
            file: None,
            located: false,
        }
    }

    /// どのファイルの何行目かを入れる。いちばん内側で一度だけ決める（Python 版の locate）。
    pub fn locate(&mut self, line: Option<u32>, file: Option<&str>) {
        if !self.located {
            if self.line.is_none() {
                self.line = line;
            }
            self.file = file.map(str::to_string);
            self.located = true;
        }
    }
}

impl fmt::Display for LigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match (&self.file, self.line) {
            (Some(file), Some(line)) => write!(f, "{} (line {} in {})", self.message, line, file)?,
            (Some(file), None) => write!(f, "{} (in {})", self.message, file)?,
            (None, Some(line)) => write!(f, "{} (line {})", self.message, line)?,
            (None, None) => write!(f, "{}", self.message)?,
        }
        if !self.details.is_empty() {
            write!(f, ":")?;
            for d in &self.details {
                write!(f, "\n  {d}")?;
            }
        }
        Ok(())
    }
}

pub type LigResult<T> = Result<T, LigError>;

/// Python の `repr(str)` と同じ書き方（Error の文で名前などを示すのに使う）。
///
/// 表示できない文字の判定は、Python の `str.isprintable` を、制御文字・書式文字・
/// 空白類（スペースを除く）・行と段落の区切りに絞って近づけたものである。
/// 名前や記号は ASCII なので、Error の文に出るものは Python と同じになる。
pub fn py_repr(s: &str) -> String {
    let quote = if s.contains('\'') && !s.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::with_capacity(s.len() + 2);
    out.push(quote);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => {
                out.push('\\');
                out.push(c);
            }
            c if !is_printable(c) => {
                let n = c as u32;
                if n <= 0xff {
                    out.push_str(&format!("\\x{n:02x}"));
                } else if n <= 0xffff {
                    out.push_str(&format!("\\u{n:04x}"));
                } else {
                    out.push_str(&format!("\\U{n:08x}"));
                }
            }
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

fn is_printable(c: char) -> bool {
    let n = c as u32;
    if c == ' ' {
        return true;
    }
    if n < 0x20 || (0x7f..=0xa0).contains(&n) || n == 0xad {
        return false;
    }
    !matches!(n,
        0x1680 | 0x2000..=0x200f | 0x2028..=0x202f | 0x205f..=0x2064 | 0x2066..=0x206f
        | 0x3000 | 0xfeff | 0xfff9..=0xfffb | 0xd800..=0xdfff
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repr_like_python() {
        assert_eq!(py_repr("abc"), "'abc'");
        assert_eq!(py_repr("it's"), "\"it's\"");
        assert_eq!(py_repr("a'b\"c"), "'a\\'b\"c'");
        assert_eq!(py_repr("a\\b"), "'a\\\\b'");
        assert_eq!(py_repr("日本\n"), "'日本\\n'");
        assert_eq!(py_repr("\u{a0}\u{1}"), "'\\xa0\\x01'");
    }

    #[test]
    fn display() {
        let mut e = LigError::at("bad", 3);
        assert_eq!(e.to_string(), "bad (line 3)");
        e.details = vec!["(a) b".into(), "a (b)".into()];
        assert_eq!(e.to_string(), "bad (line 3):\n  (a) b\n  a (b)");
    }
}
