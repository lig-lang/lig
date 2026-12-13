//! lig の値（仕様 3・4）。
//!
//! ベクトルと str は参照を数える置き場所（`Rc`）を渡すだけにし、中身を変えるときに
//! ほかにも同じ置き場所を使っているものがあるときだけ写す（`Rc::make_mut` の形、
//! docs/performance.md の5章）。見た目は、`b = a` で値を写すのと同じになる。

use std::rc::Rc;

use crate::num::Num;

/// 記号の番号。記号の名前は実行の表に1か所にまとめて持つ。
pub type SymId = u32;

#[derive(Debug, Clone)]
pub enum Value {
    Num(Num),
    Bool(bool),
    Str(Rc<LStr>),
    Sym(SymId),
    Vec(Rc<VecData>),
    Builtin(crate::builtins::Builtin),
    /// 利用者の関数（仕様 5）
    Func(Rc<crate::frame::FuncRef>),
    /// 何も返さない関数の結果。値として使うと Error にする。
    Nothing,
}

impl Value {
    pub fn type_name(&self) -> &'static str {
        match self {
            Value::Num(_) => "num",
            Value::Bool(_) => "bool",
            Value::Str(_) => "str",
            Value::Sym(_) => "sym",
            Value::Vec(_) => "vec",
            Value::Builtin(_) | Value::Func(_) => "func",
            Value::Nothing => "nothing",
        }
    }

    pub fn str(s: LStr) -> Value {
        Value::Str(Rc::new(s))
    }

    pub fn int(n: i64) -> Value {
        Value::Num(Num::Int(n))
    }
}

/// `==`：どの値どうしでも使える。ベクトルと str は中身がすべて同じなら true。
///
/// ベクトルは、長さ、位置ごとの名前（名前のない要素は「名前なし」）、位置ごとの値を
/// 比べる（#70）。整数と実数は値で比べる（`1 == 1.0`）。
pub fn equal(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Num(x), Value::Num(y)) => x.cmp(*y) == std::cmp::Ordering::Equal,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        (Value::Str(x), Value::Str(y)) => Rc::ptr_eq(x, y) || x == y,
        (Value::Sym(x), Value::Sym(y)) => x == y,
        (Value::Vec(x), Value::Vec(y)) => {
            Rc::ptr_eq(x, y)
                || (x.items.len() == y.items.len()
                    && (0..x.items.len()).all(|i| x.name(i) == y.name(i))
                    && x.items.iter().zip(&y.items).all(|(p, q)| equal(p, q)))
        }
        (Value::Builtin(x), Value::Builtin(y)) => x == y,
        // 同じ範囲で見つけた同じ名前の関数なら同じ（Python 版の FuncRef の ==）
        (Value::Func(x), Value::Func(y)) => {
            Rc::ptr_eq(&x.frame, &y.frame) && x.name.name == y.name.name
        }
        _ => false,
    }
}

/// 文字列。1文字は Unicode のコードポイント1つ（仕様 3）。
///
/// すべて ASCII なら `String` で持ち、そうでなければ文字の並びで持つ。どちらでも
/// `s[i]` と `count` が先頭から数え直しにならない（docs/performance.md の5章）。
#[derive(Debug, Clone)]
pub enum LStr {
    Ascii(String),
    Wide(Vec<char>),
}

impl PartialEq for LStr {
    fn eq(&self, other: &Self) -> bool {
        match (self, other) {
            (LStr::Ascii(a), LStr::Ascii(b)) => a == b,
            _ => self.len() == other.len() && self.chars().eq(other.chars()),
        }
    }
}

impl LStr {
    pub fn from_str(s: &str) -> LStr {
        if s.is_ascii() {
            LStr::Ascii(s.to_string())
        } else {
            LStr::Wide(s.chars().collect())
        }
    }

    pub fn from_chars(chars: Vec<char>) -> LStr {
        if chars.iter().all(char::is_ascii) {
            LStr::Ascii(chars.into_iter().collect())
        } else {
            LStr::Wide(chars)
        }
    }

    pub fn len(&self) -> usize {
        match self {
            LStr::Ascii(s) => s.len(),
            LStr::Wide(v) => v.len(),
        }
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    pub fn char_at(&self, i: usize) -> char {
        match self {
            LStr::Ascii(s) => s.as_bytes()[i] as char,
            LStr::Wide(v) => v[i],
        }
    }

    pub fn chars(&self) -> Box<dyn Iterator<Item = char> + '_> {
        match self {
            LStr::Ascii(s) => Box::new(s.bytes().map(|b| b as char)),
            LStr::Wide(v) => Box::new(v.iter().copied()),
        }
    }

    pub fn to_string_lossless(&self) -> String {
        match self {
            LStr::Ascii(s) => s.clone(),
            LStr::Wide(v) => v.iter().collect(),
        }
    }

    pub fn slice(&self, from: usize, to: usize) -> LStr {
        match self {
            LStr::Ascii(s) => LStr::Ascii(s[from..to].to_string()),
            LStr::Wide(v) => LStr::from_chars(v[from..to].to_vec()),
        }
    }

    pub fn push(&mut self, c: char) {
        match self {
            LStr::Ascii(s) if c.is_ascii() => s.push(c),
            LStr::Ascii(s) => {
                let mut v: Vec<char> = s.chars().collect();
                v.push(c);
                *self = LStr::Wide(v);
            }
            LStr::Wide(v) => v.push(c),
        }
    }

    pub fn set_char(&mut self, i: usize, c: char) {
        match self {
            LStr::Ascii(s) if c.is_ascii() => {
                let mut bytes = std::mem::take(s).into_bytes();
                bytes[i] = c as u8;
                *s = String::from_utf8(bytes).unwrap_or_default();
            }
            LStr::Ascii(s) => {
                let mut v: Vec<char> = s.chars().collect();
                v[i] = c;
                *self = LStr::from_chars(v);
            }
            LStr::Wide(v) => {
                v[i] = c;
                if v.iter().all(char::is_ascii) {
                    *self = LStr::Ascii(v.iter().collect());
                }
            }
        }
    }

    /// 後ろに足す（`s = s + t` をその場で行う。docs/performance.md の5章）。
    pub fn push_str(&mut self, other: &LStr) {
        match (&mut *self, other) {
            (LStr::Ascii(a), LStr::Ascii(b)) => a.push_str(b),
            (LStr::Wide(v), _) => v.extend(other.chars()),
            (LStr::Ascii(_), LStr::Wide(_)) => {
                let mut v: Vec<char> = self.chars().collect();
                v.extend(other.chars());
                *self = LStr::Wide(v);
            }
        }
    }

    pub fn concat(&self, other: &LStr) -> LStr {
        match (self, other) {
            (LStr::Ascii(a), LStr::Ascii(b)) => {
                let mut s = String::with_capacity(a.len() + b.len());
                s.push_str(a);
                s.push_str(b);
                LStr::Ascii(s)
            }
            _ => LStr::Wide(self.chars().chain(other.chars()).collect()),
        }
    }

    pub fn repeat(&self, n: usize) -> LStr {
        match self {
            LStr::Ascii(s) => LStr::Ascii(s.repeat(n)),
            LStr::Wide(v) => LStr::Wide(v.repeat(n)),
        }
    }

    /// Unicode の文字番号の順で比べる（仕様 6）。
    pub fn cmp(&self, other: &LStr) -> std::cmp::Ordering {
        match (self, other) {
            (LStr::Ascii(a), LStr::Ascii(b)) => a.cmp(b),
            _ => self.chars().cmp(other.chars()),
        }
    }
}

/// ベクトル。名前付きの要素にも番号があり、書いた順番が保たれる（仕様 4）。
#[derive(Debug, Clone, Default)]
pub struct VecData {
    pub items: Vec<Value>,
    /// 各要素の名前。すべて名前なしなら None（比べるときは同じ扱い）。
    pub names: Option<Vec<Option<Rc<LStr>>>>,
}

impl VecData {
    pub fn name(&self, i: usize) -> Option<&LStr> {
        self.names.as_ref().and_then(|n| n[i].as_deref())
    }

    pub fn index_of_name(&self, name: &LStr) -> Option<usize> {
        let names = self.names.as_ref()?;
        names.iter().position(|n| n.as_deref() == Some(name))
    }

    pub fn push(&mut self, value: Value, name: Option<Rc<LStr>>) {
        match (&mut self.names, name) {
            (Some(names), name) => names.push(name),
            (None, Some(name)) => {
                let mut names = vec![None; self.items.len()];
                names.push(Some(name));
                self.names = Some(names);
            }
            (None, None) => {}
        }
        self.items.push(value);
    }

    /// 番号の並びで取り出す（名前は保つ）。
    pub fn pick(&self, from: usize, to: usize) -> VecData {
        let names = self
            .names
            .as_ref()
            .map(|n| n[from..to].to_vec())
            .filter(|n| n.iter().any(Option::is_some));
        VecData {
            items: self.items[from..to].to_vec(),
            names,
        }
    }
}

/// 1つの値だけの定義を引く辞書の鍵（docs/performance.md の 3.3節）。
///
/// `equal` で等しい値は、同じ鍵になる。整数と、整数に等しい実数は同じ鍵にする
/// （`1 == 1.0`。#58）。関数の値は、見つけた frame と名前で比べる（`equal` と同じ）。
/// frame は辞書に入れた引数の値が持ち続けるので、その場所が別の frame に使われることはない。
///
/// ベクトルは鍵にしない。共有された入れ子のベクトルを木に展開すると、大きさが段ごとに
/// 倍になるためである（#102 のレビュー）。ベクトルを含む引数の定義は、`equal` で順に探す。
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum Key {
    Int(i64),
    Real(u64),
    Bool(bool),
    Str(String),
    Sym(SymId),
    Builtin(u8),
    Func(usize, String),
}

/// 値の鍵。ベクトル（と、引数にならない「何もない」）は None。
pub fn key(v: &Value) -> Option<Key> {
    Some(match v {
        Value::Num(Num::Int(i)) => Key::Int(*i),
        Value::Num(Num::Real(f)) => {
            // 整数に等しい実数は、整数の鍵にする（2^63 以上は整数の範囲にない）
            if f.fract() == 0.0 && *f >= -9223372036854775808.0 && *f < 9223372036854775808.0 {
                Key::Int(*f as i64)
            } else {
                Key::Real(f.to_bits())
            }
        }
        Value::Bool(b) => Key::Bool(*b),
        Value::Str(s) => Key::Str(s.to_string_lossless()),
        Value::Sym(id) => Key::Sym(*id),
        Value::Builtin(b) => Key::Builtin(*b as u8),
        Value::Func(f) => Key::Func(Rc::as_ptr(&f.frame) as usize, f.name.name.to_string()),
        Value::Vec(_) | Value::Nothing => return None,
    })
}

/// 引数の並びの鍵。どれか1つでも鍵にできなければ None。
pub fn keys(args: &[Value]) -> Option<Vec<Key>> {
    args.iter().map(key).collect()
}

#[cfg(test)]
mod key_tests {
    use super::*;

    #[test]
    fn push_str_keeps_characters() {
        let mut a = LStr::from_str("ab");
        a.push_str(&LStr::from_str("c"));
        assert!(matches!(&a, LStr::Ascii(s) if s == "abc"));
        a.push_str(&LStr::from_str("日本"));
        assert_eq!(a, LStr::from_str("abc日本"));
        assert_eq!(a.len(), 5);
        a.push_str(&LStr::from_str("d"));
        assert_eq!(a, LStr::from_str("abc日本d"));
        assert_eq!(a.len(), 6);
    }

    fn vec_of(items: Vec<Value>, names: Option<Vec<Option<&str>>>) -> Value {
        Value::Vec(Rc::new(VecData {
            items,
            names: names.map(|ns| {
                ns.into_iter()
                    .map(|n| n.map(|s| Rc::new(LStr::from_str(s))))
                    .collect()
            }),
        }))
    }

    #[test]
    fn equal_values_have_equal_keys() {
        let pairs = [
            (Value::int(1), Value::Num(Num::Real(1.0))),
            (Value::int(-3), Value::Num(Num::Real(-3.0))),
            (
                Value::str(LStr::from_str("日本")),
                Value::str(LStr::from_str("日本")),
            ),
        ];
        for (a, b) in &pairs {
            assert!(equal(a, b));
            assert_eq!(key(a), key(b));
            assert!(key(a).is_some());
        }
        let different = [
            (Value::int(1), Value::Num(Num::Real(1.5))),
            (Value::int(1), Value::Bool(true)),
            (
                Value::Num(Num::Real(9223372036854775808.0)),
                Value::int(i64::MAX),
            ),
        ];
        for (a, b) in &different {
            assert!(!equal(a, b));
            assert_ne!(key(a), key(b));
        }
        // ベクトルは鍵にしない（共有された入れ子を展開しない）
        assert_eq!(key(&vec_of(vec![Value::int(1)], None)), None);
        assert_eq!(keys(&[Value::int(1), vec_of(vec![], None)]), None);
    }
}
