//! 入出力の組み込みの関数のうち、ファイルを扱うもの（仕様 8・9。Python 版の io_builtins.py）。
//!
//! 外のものが原因の失敗は Error にせず、`["ok": false, "reason": "…"]` を返す（仕様 8）。
//! 引数の集合や数の誤りはプログラムの誤りなので、呼ぶ側で Error にする（#36 I3）。

use std::fs;
use std::io::{self, ErrorKind, Write};
use std::path::Path;
use std::rc::Rc;

use crate::value::{LStr, Value, VecData};

fn named(pairs: Vec<(&str, Value)>) -> Value {
    let mut names = Vec::with_capacity(pairs.len());
    let mut items = Vec::with_capacity(pairs.len());
    for (k, v) in pairs {
        names.push(Some(Rc::new(LStr::from_str(k))));
        items.push(v);
    }
    Value::Vec(Rc::new(VecData {
        items,
        names: Some(names),
    }))
}

/// 成功の結果。返すものがなければ `["ok": true]` だけ。
pub fn ok(value: Option<Value>) -> Value {
    match value {
        Some(v) => named(vec![("ok", Value::Bool(true)), ("value", v)]),
        None => named(vec![("ok", Value::Bool(true))]),
    }
}

pub fn failed(reason: &str) -> Value {
    named(vec![
        ("ok", Value::Bool(false)),
        ("reason", Value::str(LStr::from_str(reason))),
    ])
}

/// 失敗の理由の文（#36 I2）。主なものは決まった文にし、それ以外は OS の文を小文字にする。
pub fn reason(e: &io::Error) -> String {
    match e.kind() {
        ErrorKind::NotFound | ErrorKind::NotADirectory => "file not found".into(),
        ErrorKind::PermissionDenied => "permission denied".into(),
        ErrorKind::IsADirectory => "is a directory".into(),
        // パスに NUL などがある（Python 版の ValueError）
        ErrorKind::InvalidInput if e.raw_os_error().is_none() => "invalid path".into(),
        _ => {
            let text = e.to_string();
            let text = match text.rfind(" (os error ") {
                Some(i) => &text[..i],
                None => &text,
            };
            if text.is_empty() {
                "failed".into()
            } else {
                text.to_lowercase()
            }
        }
    }
}

/// 先頭の BOM だけを取り除き（#16）、\r\n を \n にそろえる（#36 I4）。
fn decode_file(data: &[u8]) -> Option<String> {
    let data = data.strip_prefix(b"\xef\xbb\xbf").unwrap_or(data);
    let text = std::str::from_utf8(data).ok()?;
    Some(text.replace("\r\n", "\n"))
}

enum ReadFail {
    Io(io::Error),
    Utf8,
}

fn read(path: &str) -> Result<String, ReadFail> {
    let data = fs::read(path).map_err(ReadFail::Io)?;
    decode_file(&data).ok_or(ReadFail::Utf8)
}

fn read_failed(e: ReadFail) -> Value {
    match e {
        ReadFail::Io(e) => failed(&reason(&e)),
        ReadFail::Utf8 => failed("not valid UTF-8"),
    }
}

pub fn readfile(path: &str) -> Value {
    match read(path) {
        Ok(text) => ok(Some(Value::str(LStr::from_str(&text)))),
        Err(e) => read_failed(e),
    }
}

pub fn readlines(path: &str) -> Value {
    let text = match read(path) {
        Ok(t) => t,
        Err(e) => return read_failed(e),
    };
    let mut lines: Vec<&str> = text.split('\n').collect();
    if lines.last() == Some(&"") {
        lines.pop(); // 最後の改行の後ろに空の行は作らない（#36 I5）
    }
    let items = lines
        .into_iter()
        .map(|l| Value::str(LStr::from_str(l)))
        .collect();
    ok(Some(Value::Vec(Rc::new(VecData { items, names: None }))))
}

/// writefile（append が false）と appendfile。BOM は付けない（#16）。
pub fn write(path: &str, text: &str, append: bool) -> Value {
    let file = fs::OpenOptions::new()
        .write(true)
        .create(true)
        .append(append)
        .truncate(!append)
        .open(path);
    match file.and_then(|mut f| f.write_all(text.as_bytes())) {
        Ok(()) => ok(None),
        Err(e) => failed(&reason(&e)),
    }
}

/// 普通のファイルがあるか（ディレクトリは false。#36 I8）。
pub fn exists(path: &str) -> bool {
    !path.contains('\0') && Path::new(path).is_file()
}

/// 1行を読む。末尾の \n か \r\n を除く。読めずに終わっていたら None。
pub fn read_line(input: &mut dyn io::BufRead) -> io::Result<Option<Vec<u8>>> {
    let mut line = Vec::new();
    if input.read_until(b'\n', &mut line)? == 0 {
        return Ok(None);
    }
    if line.ends_with(b"\n") {
        line.pop();
        if line.ends_with(b"\r") {
            line.pop();
        }
    }
    Ok(Some(line))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_lines_like_python() {
        let mut input: &[u8] = b"one\r\ntwo\n\nlast";
        let mut lines = Vec::new();
        while let Some(l) = read_line(&mut input).unwrap() {
            lines.push(l);
        }
        assert_eq!(
            lines,
            vec![
                b"one".to_vec(),
                b"two".to_vec(),
                b"".to_vec(),
                b"last".to_vec()
            ]
        );
        assert_eq!(
            decode_file(b"\xef\xbb\xbfa\r\nb\rc\xef\xbb\xbf").as_deref(),
            Some("a\nb\rc\u{feff}")
        );
        assert_eq!(decode_file(b"\xff"), None);
    }

    #[test]
    fn failure_reasons() {
        let r = |e: io::Error| reason(&e);
        assert_eq!(r(io::Error::from(ErrorKind::NotFound)), "file not found");
        assert_eq!(r(io::Error::from_raw_os_error(21)), "is a directory");
        assert_eq!(
            r(io::Error::from_raw_os_error(28)),
            "no space left on device"
        );
        let nul = fs::read("a\0b").unwrap_err();
        assert_eq!(r(nul), "invalid path");
    }
}
