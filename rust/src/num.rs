//! 数（num）：64ビットの符号付き整数と、IEEE 754 の double の実数（仕様 3、#57、#58）。
//!
//! この段階では、数の書き方を読む部分だけを置く。計算と表示は後から足す。

/// lig の数。実数は有限で、`-0.0` を持たない（`check_real` を通す）。
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Num {
    Int(i64),
    Real(f64),
}

/// 実数の結果が有限かを確かめ、`-0.0` を `0.0` にそろえる（#58 の N6）。
pub fn check_real(x: f64) -> Result<f64, String> {
    if !x.is_finite() {
        return Err("the result is not a finite number".to_string());
    }
    Ok(if x == 0.0 { 0.0 } else { x })
}

/// Error の文に出す書き方。長いものは前後だけを示す（Python 版の `_shown`）。
fn shown(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    if chars.len() <= 40 {
        return text.to_string();
    }
    let head: String = chars[..20].iter().collect();
    let tail: String = chars[chars.len() - 10..].iter().collect();
    format!("{head}...{tail}")
}

/// `[0-9](?:_?[0-9])*` のように、数字の間に `_` を1つずつ置ける並びか。
fn digits_with_underscores(s: &[u8], is_digit: fn(u8) -> bool) -> bool {
    if s.is_empty() || !is_digit(s[0]) || !is_digit(s[s.len() - 1]) {
        return false;
    }
    let mut prev_underscore = false;
    for &b in s {
        if b == b'_' {
            if prev_underscore {
                return false;
            }
            prev_underscore = true;
        } else if is_digit(b) {
            prev_underscore = false;
        } else {
            return false;
        }
    }
    true
}

fn is_dec(b: u8) -> bool {
    b.is_ascii_digit()
}
fn is_hex(b: u8) -> bool {
    b.is_ascii_hexdigit()
}
fn is_bin(b: u8) -> bool {
    b == b'0' || b == b'1'
}
fn is_oct(b: u8) -> bool {
    (b'0'..=b'7').contains(&b)
}

/// 十進の書き方 `DIGITS(.DIGITS)?([eE][+-]?DIGITS)?` に合うか。実数の書き方なら true も返す。
fn decimal_form(s: &[u8]) -> Option<bool> {
    let int_end = s
        .iter()
        .position(|&b| b == b'.' || b == b'e' || b == b'E')
        .unwrap_or(s.len());
    if !digits_with_underscores(&s[..int_end], is_dec) {
        return None;
    }
    let mut i = int_end;
    let mut real = false;
    if i < s.len() && s[i] == b'.' {
        let frac_end = s[i + 1..]
            .iter()
            .position(|&b| b == b'e' || b == b'E')
            .map_or(s.len(), |p| i + 1 + p);
        if !digits_with_underscores(&s[i + 1..frac_end], is_dec) {
            return None;
        }
        i = frac_end;
        real = true;
    }
    if i < s.len() {
        // s[i] は e か E
        let mut j = i + 1;
        if j < s.len() && (s[j] == b'+' || s[j] == b'-') {
            j += 1;
        }
        if !digits_with_underscores(&s[j..], is_dec) {
            return None;
        }
        real = true;
    }
    Some(real)
}

/// 数の書き方として読めれば数を、読めなければ `Ok(None)` を返す（仕様 3）。
///
/// 書き方として読めるが範囲を超えるときは Error の文を返す（#58 の N9）。
pub fn parse_number(text: &str) -> Result<Option<Num>, String> {
    let bytes = text.as_bytes();
    let (negative, body) = match bytes.first() {
        Some(b'+') => (false, &bytes[1..]),
        Some(b'-') => (true, &bytes[1..]),
        _ => (false, bytes),
    };
    if body.len() >= 2 && body[0] == b'0' {
        let (base, is_digit): (u32, fn(u8) -> bool) = match body[1] {
            b'x' | b'X' => (16, is_hex),
            b'b' | b'B' => (2, is_bin),
            b'o' | b'O' => (8, is_oct),
            _ => (0, is_dec),
        };
        if base != 0 && digits_with_underscores(&body[2..], is_digit) {
            return int_literal(&body[2..], base, negative, text).map(Some);
        }
    }
    match decimal_form(body) {
        None => Ok(None),
        Some(false) => int_literal(body, 10, negative, text).map(Some),
        Some(true) => {
            let cleaned: String = body
                .iter()
                .filter(|&&b| b != b'_')
                .map(|&b| b as char)
                .collect();
            let x: f64 = cleaned
                .parse()
                .map_err(|_| format!("invalid number {text}"))?;
            if !x.is_finite() {
                return Err(format!(
                    "the number {} is outside the range of reals",
                    shown(text)
                ));
            }
            check_real(if negative { -x } else { x }).map(|x| Some(Num::Real(x)))
        }
    }
}

fn int_literal(digits: &[u8], base: u32, negative: bool, text: &str) -> Result<Num, String> {
    let out_of_range = || {
        format!(
            "the number {} is outside the 64-bit integer range",
            shown(text)
        )
    };
    let mut n: u128 = 0;
    for &b in digits {
        if b == b'_' {
            continue;
        }
        let d = (b as char).to_digit(base).ok_or_else(out_of_range)?;
        n = n
            .checked_mul(base as u128)
            .and_then(|n| n.checked_add(d as u128))
            .ok_or_else(out_of_range)?;
    }
    let limit = if negative {
        1u128 << 63
    } else {
        (1u128 << 63) - 1
    };
    if n > limit {
        return Err(out_of_range());
    }
    let value = if negative {
        (n as i128).wrapping_neg() as i64
    } else {
        n as i64
    };
    Ok(Num::Int(value))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn int(s: &str) -> i64 {
        match parse_number(s) {
            Ok(Some(Num::Int(n))) => n,
            other => panic!("{s}: {other:?}"),
        }
    }

    fn real(s: &str) -> f64 {
        match parse_number(s) {
            Ok(Some(Num::Real(x))) => x,
            other => panic!("{s}: {other:?}"),
        }
    }

    #[test]
    fn integers() {
        assert_eq!(int("0"), 0);
        assert_eq!(int("1_000"), 1000);
        assert_eq!(int("-5"), -5);
        assert_eq!(int("+3"), 3);
        assert_eq!(int("0x1F"), 31);
        assert_eq!(int("0X1f"), 31);
        assert_eq!(int("0b1010"), 10);
        assert_eq!(int("0o17"), 15);
        assert_eq!(int("0x1e5"), 0x1e5);
        assert_eq!(int("9223372036854775807"), i64::MAX);
        assert_eq!(int("-9223372036854775808"), i64::MIN);
        assert_eq!(int("007"), 7);
    }

    #[test]
    fn reals() {
        assert_eq!(real("1.0"), 1.0);
        assert_eq!(real("1e5"), 1e5);
        assert_eq!(real("1.5e-3"), 1.5e-3);
        assert_eq!(real("1E+5"), 1e5);
        assert_eq!(real("0e5"), 0.0);
        assert_eq!(real("-0.0").to_bits(), 0.0f64.to_bits());
        assert_eq!(real("1e-400"), 0.0);
        assert_eq!(real("1_0.0_1"), 10.01);
    }

    #[test]
    fn not_numbers() {
        for s in [
            ".5", "5.", "1__0", "1_", "_1", "0x", "0b2", "1e", "1e+", "1.e5", "x1", "1x", "0x_1",
            "--1", "1.5.2",
        ] {
            assert_eq!(parse_number(s), Ok(None), "{s}");
        }
    }

    #[test]
    fn out_of_range() {
        assert_eq!(
            parse_number("9223372036854775808"),
            Err("the number 9223372036854775808 is outside the 64-bit integer range".into())
        );
        assert_eq!(
            parse_number("1e400"),
            Err("the number 1e400 is outside the range of reals".into())
        );
        let long = "1".repeat(80);
        assert_eq!(
            parse_number(&long),
            Err(format!(
                "the number {}...{} is outside the 64-bit integer range",
                "1".repeat(20),
                "1".repeat(10)
            ))
        );
    }
}
