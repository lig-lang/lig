//! 組み込みの関数（Python 版の builtins.py と同じ動きと Error の文）。
//!
//! 段階2の途中：数・str・ベクトルの基本の関数だけを置く。ほかの組み込みの関数は
//! 後から足し、まだないものを使うプログラムは「まだ実行しない」として扱う。

use std::rc::Rc;

use crate::error::{LigError, LigResult};
use crate::num::{self, Num};
use crate::value::{LStr, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Builtin {
    Print,
    Tostr,
    Cantostr,
    Tonum,
    Cantonum,
    Count,
    Set,
    Append,
}

impl Builtin {
    pub fn from_name(name: &str) -> Option<Builtin> {
        Some(match name {
            "print" => Builtin::Print,
            "tostr" => Builtin::Tostr,
            "cantostr" => Builtin::Cantostr,
            "tonum" => Builtin::Tonum,
            "cantonum" => Builtin::Cantonum,
            "count" => Builtin::Count,
            "set" => Builtin::Set,
            "append" => Builtin::Append,
            _ => return None,
        })
    }

    pub fn name(self) -> &'static str {
        match self {
            Builtin::Print => "print",
            Builtin::Tostr => "tostr",
            Builtin::Cantostr => "cantostr",
            Builtin::Tonum => "tonum",
            Builtin::Cantonum => "cantonum",
            Builtin::Count => "count",
            Builtin::Set => "set",
            Builtin::Append => "append",
        }
    }

    /// 受け取れる名前付きの引数。
    pub fn named(self) -> &'static [&'static str] {
        match self {
            Builtin::Tostr => &["digits", "sep"],
            _ => &[],
        }
    }
}

pub fn arity(name: &str, args: &[Value], n: usize) -> LigResult<()> {
    if args.len() != n {
        return Err(LigError::new(format!(
            "{name} takes {n} argument(s), got {}",
            args.len()
        )));
    }
    Ok(())
}

pub fn expect(name: &str, value: &Value, types: &[&str]) -> LigResult<()> {
    if !types.contains(&value.type_name()) {
        return Err(LigError::new(format!(
            "{name}: expected {}, got {}",
            types.join(" or "),
            value.type_name()
        )));
    }
    Ok(())
}

/// ベクトルの中の str の書き方（`"` で囲み、改行などを戻して書く。仕様 3）。
pub fn quote_str(s: &LStr) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '\n' => out.push_str("\\n"),
            '\t' => out.push_str("\\t"),
            '\r' => out.push_str("\\r"),
            '\\' => out.push_str("\\\\"),
            '"' => out.push_str("\\\""),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

/// 整数が要る場所に実数が来たときに、Error の文で勧めること（#58 の N4）。
pub const INTEGER_HINT: &str = "use floor, ceil or round to make an integer";

/// 整数が要る場所に整数以外が来たときの Error。実数なら floor などを勧める（#58 の N4）。
pub fn integer_error(what: &str, n: &Value, kind: &str) -> LigError {
    if let Value::Num(Num::Real(x)) = n {
        return LigError::new(format!(
            "{what} must be {kind}, got the real {}; {INTEGER_HINT}",
            num::num_to_str(Num::Real(*x))
        ));
    }
    let shown = match n {
        Value::Num(x) => num::num_to_str(*x),
        other => other.type_name().to_string(),
    };
    LigError::new(format!("{what} must be {kind}, got {shown}"))
}

/// 整数が要る場所に整数以外（実数を含む）が来たら Error（#58 の N4）。
pub fn expect_integer(what: &str, n: &Value) -> LigResult<i64> {
    match n {
        Value::Num(Num::Int(i)) => Ok(*i),
        _ => Err(integer_error(what, n, "an integer")),
    }
}

/// vec の要素の数、または str の文字の数。
pub fn length_of(target: &Value) -> usize {
    match target {
        Value::Vec(v) => v.items.len(),
        Value::Str(s) => s.len(),
        _ => 0,
    }
}

/// 整数の番号を 0 から数えた位置にする。負の番号は後ろから数える。範囲の外は Error。
pub fn resolve_position(target: &Value, n: &Value, what: &str) -> LigResult<usize> {
    let i = expect_integer(what, n)?;
    let length = length_of(target) as i128;
    let mut j = i as i128;
    if j < 0 {
        j += length;
    }
    if !(0..length).contains(&j) {
        return Err(LigError::new(format!(
            "{what} {i} is out of range (length {length})"
        )));
    }
    Ok(j as usize)
}

/// 範囲での取り出しが空か（仕様 4、#45 の3）。
///
/// 後ろから数える番号を前からの番号に直した後で、始めが終わりより大きければ空。
pub fn slice_is_empty(target: &Value, start: &Value, end: &Value, what: &str) -> LigResult<bool> {
    let s = expect_integer(what, start)?;
    let e = expect_integer(what, end)?;
    let length = length_of(target) as i128;
    let position = |n: i64| -> Option<i128> {
        let n = n as i128;
        if n >= 0 {
            Some(n)
        } else if n >= -length {
            Some(n + length)
        } else {
            None // 先頭より前
        }
    };
    Ok(match (position(s), position(e)) {
        (None, None) => s > e,
        (None, Some(_)) => false,
        (Some(_), None) => true,
        (Some(i), Some(j)) => i > j,
    })
}

/// 1文字の str か。
fn one_char(name: &str, value: &Value) -> LigResult<char> {
    match value {
        Value::Str(s) if s.len() == 1 => Ok(s.char_at(0)),
        other => Err(LigError::new(format!(
            "{name}: a str accepts only a 1-character str, got {}",
            other.type_name()
        ))),
    }
}

/// `set(target, n, value)`。target をその場で変える（共有されていれば写す）。
///
/// Error のときは target を変えない（確かめてから変える）。
pub fn set_in_place(target: &mut Value, n: &Value, value: Value) -> LigResult<()> {
    expect("set", target, &["vec", "str"])?;
    if let Value::Str(_) = target {
        expect("set", n, &["num"])?;
        let c = one_char("set", &value)?;
        let i = resolve_position(target, n, "index")?;
        if let Value::Str(s) = target {
            Rc::make_mut(s).set_char(i, c);
        }
        return Ok(());
    }
    let i = if let Value::Str(name) = n {
        // 名前は str で指す（仕様 4、#41）
        let Value::Vec(v) = &*target else {
            unreachable!()
        };
        match v.index_of_name(name) {
            Some(i) => i,
            None => {
                return Err(LigError::new(format!(
                    "set: no element named {}",
                    quote_str(name)
                )));
            }
        }
    } else {
        expect("set", n, &["num", "str"])?;
        resolve_position(target, n, "index")?
    };
    if let Value::Vec(v) = target {
        Rc::make_mut(v).items[i] = value;
    }
    Ok(())
}

/// `append(target, value)`。target をその場で変える（共有されていれば写す）。
pub fn append_in_place(target: &mut Value, value: Value) -> LigResult<()> {
    expect("append", target, &["vec", "str"])?;
    match target {
        Value::Str(s) => {
            let c = one_char("append", &value)?;
            Rc::make_mut(s).push(c);
        }
        Value::Vec(v) => Rc::make_mut(v).push(value, None),
        _ => unreachable!(),
    }
    Ok(())
}

/// 0 以上の整数の引数。what は Error の文で引数を指す言葉。
pub fn whole_number(name: &str, what: &str, v: &Value) -> LigResult<i64> {
    match v {
        Value::Num(Num::Int(i)) if *i >= 0 => Ok(*i),
        _ => Err(integer_error(
            &format!("{name}: {what}"),
            v,
            "a non-negative integer",
        )),
    }
}

/// `tonum`：str を数にする。読めなければ Error。
pub fn tonum(s: &LStr) -> LigResult<Num> {
    match num::parse_number(&s.to_string_lossless()) {
        Ok(Some(n)) => Ok(n),
        Ok(None) => Err(LigError::new(format!(
            "tonum: cannot read {} as a number",
            quote_str(s)
        ))),
        Err(message) => Err(LigError::new(message)),
    }
}

pub fn cantonum(s: &LStr) -> bool {
    matches!(num::parse_number(&s.to_string_lossless()), Ok(Some(_)))
}

/// `tostr(x, "digits": …, "sep": …)` の数の部分（#45 の4、#46 B）。
pub fn tostr_named(v: &Value, digits: Option<&Value>, sep: Option<&Value>) -> LigResult<String> {
    let Value::Num(n) = v else {
        return Err(LigError::new(format!(
            "tostr: \"digits\" and \"sep\" can be used only with num, got {}",
            v.type_name()
        )));
    };
    let places = match digits {
        Some(d) => Some(whole_number("tostr", "\"digits\"", d)?),
        None => None,
    };
    let sep = match sep {
        Some(Value::Str(s)) if !s.is_empty() => Some(s.to_string_lossless()),
        Some(_) => return Err(LigError::new("tostr: \"sep\" must be a non-empty str")),
        None => None,
    };
    let text = match places {
        None => num::num_to_str(*n),
        Some(p) => {
            // 桁が多すぎるものは、作れない大きさとして Error にする
            if p > 1_000_000 {
                return Err(LigError::new("the value is too large"));
            }
            num::fixed_to_str(*n, p as usize)
        }
    };
    Ok(match sep {
        Some(s) => num::group_digits(&text, &s),
        None => text,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::value::VecData;

    fn vec_of(items: Vec<i64>) -> Value {
        Value::Vec(Rc::new(VecData {
            items: items.into_iter().map(Value::int).collect(),
            names: None,
        }))
    }

    fn ptr(v: &Value) -> *const VecData {
        match v {
            Value::Vec(rc) => Rc::as_ptr(rc),
            _ => std::ptr::null(),
        }
    }

    #[test]
    fn append_in_place_when_not_shared() {
        let mut v = vec_of(vec![1, 2]);
        let before = ptr(&v);
        append_in_place(&mut v, Value::int(3)).unwrap();
        // ほかに同じ置き場所を使うものがなければ、写さずにその場で足す
        assert_eq!(ptr(&v), before);
        assert_eq!(length_of(&v), 3);
    }

    #[test]
    fn append_copies_when_shared() {
        let mut v = vec_of(vec![1, 2]);
        let saved = v.clone();
        append_in_place(&mut v, Value::int(3)).unwrap();
        assert_ne!(ptr(&v), ptr(&saved));
        assert_eq!(length_of(&saved), 2);
        assert_eq!(length_of(&v), 3);
    }

    #[test]
    fn set_leaves_target_unchanged_on_error() {
        let mut v = vec_of(vec![1, 2]);
        let before = ptr(&v);
        let e = set_in_place(&mut v, &Value::int(5), Value::int(9)).unwrap_err();
        assert_eq!(e.message, "index 5 is out of range (length 2)");
        assert_eq!(ptr(&v), before);
        let mut s = Value::str(LStr::from_str("ab"));
        let e = set_in_place(&mut s, &Value::int(0), Value::str(LStr::from_str(""))).unwrap_err();
        assert_eq!(
            e.message,
            "set: a str accepts only a 1-character str, got str"
        );
        set_in_place(&mut s, &Value::int(-1), Value::str(LStr::from_str("猫"))).unwrap();
        match &s {
            Value::Str(x) => assert_eq!(x.to_string_lossless(), "a猫"),
            _ => unreachable!(),
        }
    }

    #[test]
    fn integer_errors() {
        let e = expect_integer("index", &Value::Num(Num::Real(1.0))).unwrap_err();
        assert_eq!(
            e.message,
            "index must be an integer, got the real 1.0; use floor, ceil or round to make an integer"
        );
        let e = whole_number("tostr", "\"digits\"", &Value::int(-1)).unwrap_err();
        assert_eq!(
            e.message,
            "tostr: \"digits\" must be a non-negative integer, got -1"
        );
    }

    #[test]
    fn slices() {
        let v = vec_of(vec![1, 2, 3]);
        let n = Value::int;
        assert!(slice_is_empty(&v, &n(3), &n(-1), "index").unwrap());
        assert!(slice_is_empty(&v, &n(-1), &n(-4), "index").unwrap());
        assert!(!slice_is_empty(&v, &n(-4), &n(-1), "index").unwrap());
        assert!(slice_is_empty(&v, &n(-100), &n(-200), "index").unwrap());
    }
}
