//! 組み込みの関数（Python 版の builtins.py と同じ動きと Error の文）。
//!
//! 入出力の関数（段階5）は、まだない。まだないものを使うプログラムは「まだ実行しない」
//! として扱う。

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
    Contains,
    Find,
    Replace,
    Split,
    Join,
    Upper,
    Lower,
    Trim,
    Startswith,
    Endswith,
    Abs,
    Floor,
    Ceil,
    Round,
    Sqrt,
    Min,
    Max,
    Sum,
    Sort,
    Reverse,
    Random,
    Randint,
    Seed,
    Pad,
    // 入出力（仕様 9。io.rs）
    Put,
    Warn,
    Input,
    Readfile,
    Readlines,
    Writefile,
    Appendfile,
    Exists,
    Args,
    Exit,
}

const ALL: [Builtin; 42] = [
    Builtin::Print,
    Builtin::Tostr,
    Builtin::Cantostr,
    Builtin::Tonum,
    Builtin::Cantonum,
    Builtin::Count,
    Builtin::Set,
    Builtin::Append,
    Builtin::Contains,
    Builtin::Find,
    Builtin::Replace,
    Builtin::Split,
    Builtin::Join,
    Builtin::Upper,
    Builtin::Lower,
    Builtin::Trim,
    Builtin::Startswith,
    Builtin::Endswith,
    Builtin::Abs,
    Builtin::Floor,
    Builtin::Ceil,
    Builtin::Round,
    Builtin::Sqrt,
    Builtin::Min,
    Builtin::Max,
    Builtin::Sum,
    Builtin::Sort,
    Builtin::Reverse,
    Builtin::Random,
    Builtin::Randint,
    Builtin::Seed,
    Builtin::Pad,
    Builtin::Put,
    Builtin::Warn,
    Builtin::Input,
    Builtin::Readfile,
    Builtin::Readlines,
    Builtin::Writefile,
    Builtin::Appendfile,
    Builtin::Exists,
    Builtin::Args,
    Builtin::Exit,
];

impl Builtin {
    pub fn from_name(name: &str) -> Option<Builtin> {
        ALL.into_iter().find(|b| b.name() == name)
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
            Builtin::Contains => "contains",
            Builtin::Find => "find",
            Builtin::Replace => "replace",
            Builtin::Split => "split",
            Builtin::Join => "join",
            Builtin::Upper => "upper",
            Builtin::Lower => "lower",
            Builtin::Trim => "trim",
            Builtin::Startswith => "startswith",
            Builtin::Endswith => "endswith",
            Builtin::Abs => "abs",
            Builtin::Floor => "floor",
            Builtin::Ceil => "ceil",
            Builtin::Round => "round",
            Builtin::Sqrt => "sqrt",
            Builtin::Min => "min",
            Builtin::Max => "max",
            Builtin::Sum => "sum",
            Builtin::Sort => "sort",
            Builtin::Reverse => "reverse",
            Builtin::Random => "random",
            Builtin::Randint => "randint",
            Builtin::Seed => "seed",
            Builtin::Pad => "pad",
            Builtin::Put => "put",
            Builtin::Warn => "warn",
            Builtin::Input => "input",
            Builtin::Readfile => "readfile",
            Builtin::Readlines => "readlines",
            Builtin::Writefile => "writefile",
            Builtin::Appendfile => "appendfile",
            Builtin::Exists => "exists",
            Builtin::Args => "args",
            Builtin::Exit => "exit",
        }
    }

    /// 受け取れる名前付きの引数。
    pub fn named(self) -> &'static [&'static str] {
        match self {
            Builtin::Tostr => &["digits", "sep"],
            Builtin::Min | Builtin::Max | Builtin::Sort => &["key"],
            Builtin::Pad => &["align"],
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

/// str の引数を n 個受け取る（仕様 10）。
pub fn str_args<'v>(name: &str, args: &'v [Value], n: usize) -> LigResult<Vec<&'v LStr>> {
    arity(name, args, n)?;
    let mut out = Vec::with_capacity(n);
    for a in args {
        expect(name, a, &["str"])?;
        if let Value::Str(s) = a {
            out.push(&**s);
        }
    }
    Ok(out)
}

/// s の中で t が最初に出る位置（文字の番号）。
pub fn find(s: &LStr, t: &LStr) -> Option<usize> {
    let (s, t): (Vec<char>, Vec<char>) = (s.chars().collect(), t.chars().collect());
    if t.is_empty() {
        return Some(0);
    }
    if t.len() > s.len() {
        return None;
    }
    (0..=s.len() - t.len()).find(|&i| s[i..i + t.len()] == t[..])
}

/// s を sep で分ける（Python の `str.split(sep)` と同じ。sep は空でない）。
pub fn split(s: &LStr, sep: &LStr) -> Vec<LStr> {
    let (s, sep): (Vec<char>, Vec<char>) = (s.chars().collect(), sep.chars().collect());
    let mut out = Vec::new();
    let mut start = 0;
    let mut i = 0;
    while i + sep.len() <= s.len() {
        if s[i..i + sep.len()] == sep[..] {
            out.push(LStr::from_chars(s[start..i].to_vec()));
            i += sep.len();
            start = i;
        } else {
            i += 1;
        }
    }
    out.push(LStr::from_chars(s[start..].to_vec()));
    out
}

/// s の中の old をすべて new に置き換える（左から、重ならないように）。
pub fn replace(s: &LStr, old: &LStr, new: &LStr) -> LStr {
    let parts = split(s, old);
    let new: Vec<char> = new.chars().collect();
    let mut out: Vec<char> = Vec::new();
    for (k, p) in parts.iter().enumerate() {
        if k > 0 {
            out.extend_from_slice(&new);
        }
        out.extend(p.chars());
    }
    LStr::from_chars(out)
}

/// Unicode の White_Space の性質を持つ文字（PropList.txt。仕様 10、#57）。
const WHITE_SPACE: &[char] = &[
    '\u{0009}', '\u{000a}', '\u{000b}', '\u{000c}', '\u{000d}', '\u{0020}', '\u{0085}', '\u{00a0}',
    '\u{1680}', '\u{2000}', '\u{2001}', '\u{2002}', '\u{2003}', '\u{2004}', '\u{2005}', '\u{2006}',
    '\u{2007}', '\u{2008}', '\u{2009}', '\u{200a}', '\u{2028}', '\u{2029}', '\u{202f}', '\u{205f}',
    '\u{3000}',
];

pub fn trim(s: &LStr) -> LStr {
    let chars: Vec<char> = s.chars().collect();
    let start = chars
        .iter()
        .position(|c| !WHITE_SPACE.contains(c))
        .unwrap_or(chars.len());
    let end = chars
        .iter()
        .rposition(|c| !WHITE_SPACE.contains(c))
        .map_or(start, |i| i + 1);
    LStr::from_chars(chars[start..end].to_vec())
}

/// upper・lower は、SpecialCasing の言語によらない対応と、語の終わりのシグマを含む
/// （仕様 10、#57）。Rust の標準の関数がこれに当たる。
pub fn upper(s: &LStr) -> LStr {
    LStr::from_str(&s.to_string_lossless().to_uppercase())
}

pub fn lower(s: &LStr) -> LStr {
    LStr::from_str(&s.to_string_lossless().to_lowercase())
}

pub fn starts_with(s: &LStr, t: &LStr) -> bool {
    t.len() <= s.len() && s.chars().zip(t.chars()).all(|(a, b)| a == b)
}

pub fn ends_with(s: &LStr, t: &LStr) -> bool {
    let (s, t): (Vec<char>, Vec<char>) = (s.chars().collect(), t.chars().collect());
    t.len() <= s.len() && s[s.len() - t.len()..] == t[..]
}

pub fn num_arg(name: &str, args: &[Value]) -> LigResult<Num> {
    arity(name, args, 1)?;
    expect(name, &args[0], &["num"])?;
    match args[0] {
        Value::Num(n) => Ok(n),
        _ => unreachable!(),
    }
}

/// floor・ceil・round の結果を整数にする（範囲を超えたら Error）。
pub fn real_to_int(x: f64) -> LigResult<Num> {
    const TWO_63: f64 = 9_223_372_036_854_775_808.0;
    if (-TWO_63..TWO_63).contains(&x) {
        Ok(Num::Int(x as i64))
    } else {
        Err(LigError::new(num::INT_RANGE_ERROR))
    }
}

/// vec の要素、または str の1文字ずつ。
pub fn elements(name: &str, v: &Value) -> LigResult<Vec<Value>> {
    expect(name, v, &["vec", "str"])?;
    Ok(match v {
        Value::Vec(d) => d.items.clone(),
        Value::Str(s) => s
            .chars()
            .map(|c| Value::str(LStr::from_chars(vec![c])))
            .collect(),
        _ => unreachable!(),
    })
}

/// min・max・sort に渡す要素は、すべて num か、すべて str とする（整数と実数は混ざってよい）。
pub fn all_num_or_all_str(items: &[Value]) -> bool {
    items.iter().all(|x| matches!(x, Value::Num(_)))
        || items.iter().all(|x| matches!(x, Value::Str(_)))
}

/// num どうし、str どうしの順番（all_num_or_all_str を確かめた後で使う）。
pub fn order(a: &Value, b: &Value) -> std::cmp::Ordering {
    match (a, b) {
        (Value::Num(x), Value::Num(y)) => x.cmp(*y),
        (Value::Str(x), Value::Str(y)) => x.cmp(y),
        _ => std::cmp::Ordering::Equal,
    }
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
