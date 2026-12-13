//! 数（num）：64ビットの符号付き整数と、IEEE 754 の double の実数（仕様 3、#57、#58）。
//!
//! 計算の結果と Error の文は、Python 版の numbers.py と同じにする。
//! - 整数の計算は範囲を確かめ、超えたら Error。
//! - 実数の結果は有限かを確かめ、`-0.0` を `0.0` にそろえる。
//! - 整数どうしの `/` は、Python と同じく正しく丸めた実数にする。
//! - 整数と実数は、丸めずに値で比べる。

use std::cmp::Ordering;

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

pub const INT_RANGE_ERROR: &str = "the integer is outside the 64-bit range";

fn int_result(n: Option<i64>) -> Result<Num, String> {
    n.map(Num::Int).ok_or_else(|| INT_RANGE_ERROR.to_string())
}

fn real_result(x: f64) -> Result<Num, String> {
    check_real(x).map(Num::Real)
}

impl Num {
    pub fn as_f64(self) -> f64 {
        match self {
            Num::Int(n) => n as f64,
            Num::Real(x) => x,
        }
    }

    pub fn add(self, b: Num) -> Result<Num, String> {
        match (self, b) {
            (Num::Int(a), Num::Int(b)) => int_result(a.checked_add(b)),
            _ => real_result(self.as_f64() + b.as_f64()),
        }
    }

    pub fn sub(self, b: Num) -> Result<Num, String> {
        match (self, b) {
            (Num::Int(a), Num::Int(b)) => int_result(a.checked_sub(b)),
            _ => real_result(self.as_f64() - b.as_f64()),
        }
    }

    pub fn mul(self, b: Num) -> Result<Num, String> {
        match (self, b) {
            (Num::Int(a), Num::Int(b)) => int_result(a.checked_mul(b)),
            _ => real_result(self.as_f64() * b.as_f64()),
        }
    }

    pub fn is_zero(self) -> bool {
        match self {
            Num::Int(n) => n == 0,
            Num::Real(x) => x == 0.0,
        }
    }

    pub fn is_negative(self) -> bool {
        match self {
            Num::Int(n) => n < 0,
            Num::Real(x) => x < 0.0,
        }
    }

    /// `/` はいつも実数を返す（#58 の N1）。0 で割ったときは None。
    pub fn div(self, b: Num) -> Option<Result<Num, String>> {
        if b.is_zero() {
            return None;
        }
        Some(match (self, b) {
            (Num::Int(a), Num::Int(b)) => real_result(int_div(a, b)),
            _ => real_result(self.as_f64() / b.as_f64()),
        })
    }

    /// 余り。結果の符号は割る数と同じ（-7 % 3 は 2）。0 で割ったときは None。
    pub fn rem(self, b: Num) -> Option<Result<Num, String>> {
        if b.is_zero() {
            return None;
        }
        Some(match (self, b) {
            (Num::Int(a), Num::Int(b)) => {
                if b == -1 {
                    return Some(Ok(Num::Int(0)));
                }
                let mut r = a % b;
                if r != 0 && ((r < 0) != (b < 0)) {
                    r += b;
                }
                Ok(Num::Int(r))
            }
            _ => {
                // Python の float の % と同じ（fmod の後で符号を割る数に合わせる）
                let (x, y) = (self.as_f64(), b.as_f64());
                let mut m = x % y;
                if m != 0.0 {
                    if (y < 0.0) != (m < 0.0) {
                        m += y;
                    }
                } else {
                    m = 0.0;
                }
                real_result(m)
            }
        })
    }

    /// 累乗（#58 の N5）。0 を負の数で累乗するのは 0 で割るのと同じなので None。
    pub fn pow(self, b: Num) -> Option<Result<Num, String>> {
        if self.is_zero() && b.is_negative() {
            return None;
        }
        Some(match (self, b) {
            (Num::Int(a), Num::Int(e)) if e >= 0 => {
                if a.unsigned_abs() >= 2 && e > 64 {
                    return Some(Err(INT_RANGE_ERROR.to_string()));
                }
                match a {
                    0 => Ok(Num::Int(if e == 0 { 1 } else { 0 })),
                    1 => Ok(Num::Int(1)),
                    -1 => Ok(Num::Int(if e % 2 == 0 { 1 } else { -1 })),
                    _ => int_result(a.checked_pow(e as u32)),
                }
            }
            _ => real_result(self.as_f64().powf(b.as_f64())),
        })
    }

    pub fn neg(self) -> Result<Num, String> {
        match self {
            Num::Int(n) => int_result(n.checked_neg()),
            Num::Real(x) => real_result(-x),
        }
    }

    /// 整数と実数は、丸めずに値で比べる（#58 の N3）。
    pub fn cmp(self, b: Num) -> Ordering {
        match (self, b) {
            (Num::Int(a), Num::Int(b)) => a.cmp(&b),
            (Num::Real(a), Num::Real(b)) => a.partial_cmp(&b).unwrap_or(Ordering::Equal),
            (Num::Int(a), Num::Real(b)) => cmp_int_real(a, b),
            (Num::Real(a), Num::Int(b)) => cmp_int_real(b, a).reverse(),
        }
    }
}

/// 整数 i と実数 x を、丸めずに比べる。
fn cmp_int_real(i: i64, x: f64) -> Ordering {
    const TWO_63: f64 = 9_223_372_036_854_775_808.0;
    if x >= TWO_63 {
        return Ordering::Less;
    }
    if x < -TWO_63 {
        return Ordering::Greater;
    }
    let t = x.trunc();
    let ti = t as i64; // -2^63 <= t < 2^63 なので正確
    match i.cmp(&ti) {
        Ordering::Equal => 0.0f64.partial_cmp(&(x - t)).unwrap_or(Ordering::Equal),
        other => other,
    }
}

/// 整数どうしの割り算を、正しく丸めた実数にする（Python の int / int と同じ）。
fn int_div(a: i64, b: i64) -> f64 {
    const EXACT: u64 = 1 << 53;
    let (ua, ub) = (a.unsigned_abs(), b.unsigned_abs());
    if ua <= EXACT && ub <= EXACT {
        return a as f64 / b as f64; // どちらも正確に実数にでき、1回の丸めで済む
    }
    if ua == 0 {
        return 0.0;
    }
    // 割られる数を 128 ビットの上端までずらして割る。商は 64 ビット以上あり、
    // 余りが 0 でないかを覚えておけば、53 ビットへ正しく丸められる。
    let s = 128 - (64 - ua.leading_zeros()) as i32;
    let num = (ua as u128) << s;
    let q = num / ub as u128;
    let sticky = !num.is_multiple_of(ub as u128);
    let bits = 128 - q.leading_zeros() as i32;
    let drop = bits - 53;
    let mut mant = q >> drop;
    let rest = q & ((1u128 << drop) - 1);
    let half = 1u128 << (drop - 1);
    if rest > half || (rest == half && (sticky || mant & 1 == 1)) {
        mant += 1;
    }
    let value = mant as f64 * 2f64.powi(drop - s);
    if (a < 0) != (b < 0) { -value } else { value }
}

/// tostr(num)（#58 の N8）。
///
/// 整数はすべての桁を書く。実数は、元の値に戻せるいちばん短い数字の並びで書き、
/// 整数の値でも .0 を付ける。絶対値が 10^-4 以上 10^16 未満なら指数を使わず、
/// それ以外は指数で書く（+ は付けない）。
pub fn num_to_str(n: Num) -> String {
    let x = match n {
        Num::Int(i) => return i.to_string(),
        Num::Real(x) => x,
    };
    if x == 0.0 {
        return "0.0".to_string();
    }
    let (digits, exp) = shortest_digits(x.abs());
    let sign = if x < 0.0 { "-" } else { "" };
    if (-4..16).contains(&exp) {
        let n = digits.len() as i32;
        let body = if exp < 0 {
            format!("0.{}{}", "0".repeat((-exp - 1) as usize), digits)
        } else if exp + 1 >= n {
            format!("{}{}.0", digits, "0".repeat((exp + 1 - n) as usize))
        } else {
            let (int_part, frac) = digits.split_at((exp + 1) as usize);
            format!("{int_part}.{frac}")
        };
        format!("{sign}{body}")
    } else {
        let m = if digits.len() > 1 {
            format!("{}.{}", &digits[..1], &digits[1..])
        } else {
            digits
        };
        format!("{sign}{m}e{exp}")
    }
}

/// 元の値に戻せるいちばん短い数字の並びと、最初の数字の位（10 の何乗か）。
///
/// 桁数は Rust の最短の表示（`{:e}`）から取る。その桁数で元に戻せる候補のうち、
/// いちばん近いもの（同じ距離なら最後の数字が偶数）を選ぶ（仕様 3、#68）。
/// Rust の最短の表示は、同じ距離のときに偶数を選ぶとは限らないので、数字は自分で選ぶ。
///
/// 候補は、実数の正確な値をその桁数で切り捨てたものと、それより1つ上のものの2つ。
/// 元に戻せる候補は x をはさむ範囲にあるので、ほかの候補はこの2つより遠い。ただし、
/// 2 の累乗では下の実数との間隔が上の半分なので、十進で近いほうが元に戻らないことがある
/// （2^-24 など、#78 のレビュー）。そこで、読み直して元に戻ることも確かめる。
fn shortest_digits(x: f64) -> (String, i32) {
    let sci = format!("{:e}", x);
    let mantissa = sci.split('e').next().unwrap_or("");
    let n = mantissa.chars().filter(|c| c.is_ascii_digit()).count();
    let (exact, frac_len) = exact_decimal(x);
    let exact = exact.as_bytes();
    // exact は先頭に 0 を持たない。最初の数字の位は、桁数 − 小数の桁数 − 1。
    let exp = exact.len() as i32 - frac_len as i32 - 1;
    if exact.len() <= n {
        // 正確な値がその桁数に収まる（候補は1つで、元の値そのもの）
        return trimmed(exact.to_vec(), exp);
    }
    let down: Vec<u8> = exact[..n].to_vec();
    let (up, up_exp) = increment(&down, exp);
    let rest = &exact[n..];
    // 切り捨てた残りと、半分（5000…）との比べ
    let versus_half = match rest[0].cmp(&b'5') {
        std::cmp::Ordering::Equal if rest[1..].iter().any(|&d| d != b'0') => {
            std::cmp::Ordering::Greater
        }
        other => other,
    };
    let down_ok = reads_back(&down, exp, x);
    let up_ok = reads_back(&up, up_exp, x);
    let choose_up = match (down_ok, up_ok) {
        (true, false) => false,
        (false, true) => true,
        // どちらも元に戻せる（または、ありえないがどちらも戻せない）ときは、近いほう。
        // 同じ距離なら最後の数字が偶数のほう
        _ => match versus_half {
            std::cmp::Ordering::Greater => true,
            std::cmp::Ordering::Less => false,
            std::cmp::Ordering::Equal => (down[n - 1] - b'0') % 2 == 1,
        },
    };
    if choose_up {
        trimmed(up, up_exp)
    } else {
        trimmed(down, exp)
    }
}

/// 数字の並びの最後の桁に 1 を足す（繰り上がりで桁が増えたら、桁数を保って位を上げる）。
fn increment(digits: &[u8], exp: i32) -> (Vec<u8>, i32) {
    let mut d = digits.to_vec();
    let mut i = d.len();
    loop {
        if i == 0 {
            d.insert(0, b'1');
            d.truncate(digits.len());
            return (d, exp + 1);
        }
        i -= 1;
        if d[i] == b'9' {
            d[i] = b'0';
        } else {
            d[i] += 1;
            return (d, exp);
        }
    }
}

/// 数字の並び（最初の数字の位が exp）を読み直すと x に戻るか。
fn reads_back(digits: &[u8], exp: i32, x: f64) -> bool {
    let text = format!(
        "{}e{}",
        String::from_utf8_lossy(digits),
        exp - (digits.len() as i32 - 1)
    );
    text.parse::<f64>() == Ok(x)
}

fn trimmed(mut digits: Vec<u8>, exp: i32) -> (String, i32) {
    while digits.len() > 1 && digits.last() == Some(&b'0') {
        digits.pop();
    }
    (String::from_utf8(digits).unwrap_or_default(), exp)
}

/// 10 進の大きな自然数（1e9 ごとの桁を下から並べる）。正確な値を書くためだけに使う。
struct Big(Vec<u32>);

impl Big {
    const BASE: u64 = 1_000_000_000;

    fn from_u64(mut n: u64) -> Big {
        let mut d = Vec::new();
        while n > 0 {
            d.push((n % Self::BASE) as u32);
            n /= Self::BASE;
        }
        Big(d)
    }

    fn mul_small(&mut self, m: u64) {
        let mut carry = 0u64;
        for d in self.0.iter_mut() {
            let v = *d as u64 * m + carry;
            *d = (v % Self::BASE) as u32;
            carry = v / Self::BASE;
        }
        while carry > 0 {
            self.0.push((carry % Self::BASE) as u32);
            carry /= Self::BASE;
        }
    }

    fn to_decimal(&self) -> String {
        let Some(last) = self.0.last() else {
            return "0".to_string();
        };
        let mut s = last.to_string();
        for d in self.0.iter().rev().skip(1) {
            s.push_str(&format!("{d:09}"));
        }
        s
    }
}

/// 実数の正確な値を、(数字の並び, 小数点以下の桁数) で返す。x は 0 以上。
fn exact_decimal(x: f64) -> (String, usize) {
    if x == 0.0 {
        return ("0".to_string(), 0);
    }
    let bits = x.to_bits();
    let exp_bits = ((bits >> 52) & 0x7ff) as i32;
    let frac = bits & ((1u64 << 52) - 1);
    let (mant, exp) = if exp_bits == 0 {
        (frac, -1074)
    } else {
        (frac | (1u64 << 52), exp_bits - 1075)
    };
    let mut big = Big::from_u64(mant);
    if exp >= 0 {
        // 2^29 ずつ掛ける（1つの桁の箱に収まる大きさ）
        let mut k = exp;
        while k > 0 {
            let step = k.min(29);
            big.mul_small(1u64 << step);
            k -= step;
        }
        (big.to_decimal(), 0)
    } else {
        // mant * 2^exp = mant * 5^(-exp) / 10^(-exp)。5^13 ずつ掛ける
        let mut k = -exp;
        while k > 0 {
            let step = k.min(13);
            big.mul_small(5u64.pow(step as u32));
            k -= step;
        }
        (big.to_decimal(), (-exp) as usize)
    }
}

/// tostr(x, "digits": places)：小数点以下を places 桁にそろえる（#46 B、#58 の N7）。
///
/// 丸めは四捨五入（0から遠いほうへ）。実数は二進数で持った実際の値を丸めるので、
/// 2.675 は 2.67 になる。足りない桁は0で埋める。丸めた結果が0なら、符号を付けない。
pub fn fixed_to_str(n: Num, places: usize) -> String {
    let (negative, digits, frac_len) = match n {
        Num::Int(i) => (i < 0, i.unsigned_abs().to_string(), 0usize),
        Num::Real(x) => {
            let (d, f) = exact_decimal(x.abs());
            (x < 0.0, d, f)
        }
    };
    // 数字の並びを、整数部分と小数部分に分ける
    let (mut int_part, mut frac_part) = if digits.len() > frac_len {
        let (a, b) = digits.split_at(digits.len() - frac_len);
        (a.to_string(), b.to_string())
    } else {
        (
            "0".to_string(),
            format!("{}{}", "0".repeat(frac_len - digits.len()), digits),
        )
    };
    if frac_part.len() > places {
        let round_up = frac_part.as_bytes()[places] >= b'5';
        frac_part.truncate(places);
        if round_up {
            // 小数部分、整数部分の順に 1 を足して繰り上げる
            let mut all: Vec<u8> = format!("{int_part}{frac_part}").into_bytes();
            let mut i = all.len();
            loop {
                if i == 0 {
                    all.insert(0, b'1');
                    break;
                }
                i -= 1;
                if all[i] == b'9' {
                    all[i] = b'0';
                } else {
                    all[i] += 1;
                    break;
                }
            }
            let split = all.len() - places;
            int_part = String::from_utf8(all[..split].to_vec()).unwrap_or_default();
            frac_part = String::from_utf8(all[split..].to_vec()).unwrap_or_default();
        }
    } else {
        frac_part.push_str(&"0".repeat(places - frac_part.len()));
    }
    let int_part = {
        let t = int_part.trim_start_matches('0');
        if t.is_empty() {
            "0".to_string()
        } else {
            t.to_string()
        }
    };
    let zero = int_part == "0" && frac_part.bytes().all(|b| b == b'0');
    let sign = if negative && !zero { "-" } else { "" };
    if places == 0 {
        format!("{sign}{int_part}")
    } else {
        format!("{sign}{int_part}.{frac_part}")
    }
}

/// 整数部分を3桁ごとに sep で区切る。小数部分と符号はそのまま（#46 B3）。
pub fn group_digits(text: &str, sep: &str) -> String {
    let (sign, body) = match text.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => ("", text),
    };
    let (int_part, rest) = match body.find('.') {
        Some(i) => (&body[..i], &body[i..]),
        None => (body, ""),
    };
    let mut groups: Vec<&str> = Vec::new();
    let mut end = int_part.len();
    while end > 3 {
        groups.push(&int_part[end - 3..end]);
        end -= 3;
    }
    groups.push(&int_part[..end]);
    groups.reverse();
    format!("{sign}{}{rest}", groups.join(sep))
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

    fn shown(n: Num) -> String {
        num_to_str(n)
    }

    #[test]
    fn display_like_python() {
        let r = |x: f64| shown(Num::Real(x));
        assert_eq!(r(0.1), "0.1");
        assert_eq!(r(0.1 + 0.2), "0.30000000000000004");
        assert_eq!(r(1.0), "1.0");
        assert_eq!(r(-2.5), "-2.5");
        assert_eq!(r(1e16), "1e16");
        assert_eq!(r(1.5e16), "1.5e16");
        assert_eq!(r(9999999999999998.0), "9999999999999998.0");
        assert_eq!(r(0.0001), "0.0001");
        assert_eq!(r(0.00001), "1e-5");
        assert_eq!(r(1.5e-7), "1.5e-7");
        assert_eq!(r(5e-324), "5e-324");
        assert_eq!(r(1.7976931348623157e308), "1.7976931348623157e308");
        assert_eq!(r(123456.789), "123456.789");
        // 同じ距離の候補が2つあるときは、最後の数字が偶数のほう（#68、#78 のレビュー）
        let p = |t: &str| r(t.parse().unwrap());
        assert_eq!(p("112171935477118.125"), "112171935477118.12");
        assert_eq!(p("-112171935477118.125"), "-112171935477118.12");
        assert_eq!(p("2242655616839378.25"), "2242655616839378.2");
        assert_eq!(p("4.94e-324"), "5e-324");
        assert_eq!(p("1e23"), "1e23");
        // 2 の累乗：十進で近い候補が元に戻らないことがある（#78 のレビュー）
        assert_eq!(p("0.000000059604644775390625"), "5.960464477539063e-8");
        for k in -1074..=1023 {
            let x = 2f64.powi(k);
            let shown = r(x);
            assert_eq!(shown.parse::<f64>(), Ok(x), "2^{k}: {shown}");
        }
        assert_eq!(shown(Num::Int(-42)), "-42");
    }

    #[test]
    fn fixed_like_python() {
        let f = |x: f64, p| fixed_to_str(Num::Real(x), p);
        assert_eq!(f(0.5, 2), "0.50");
        assert_eq!(f(0.125, 2), "0.13");
        assert_eq!(f(2.5, 0), "3");
        assert_eq!(f(2.675, 2), "2.67");
        assert_eq!(f(-0.001, 2), "0.00");
        assert_eq!(f(999.996, 2), "1000.00");
        assert_eq!(f(-1234.5, 2), "-1234.50");
        assert_eq!(fixed_to_str(Num::Int(3), 2), "3.00");
        assert_eq!(fixed_to_str(Num::Int(-7), 0), "-7");
        assert_eq!(group_digits("-1234.50", ","), "-1,234.50");
        assert_eq!(group_digits("1234567", "_"), "1_234_567");
        assert_eq!(group_digits("123", ","), "123");
    }

    #[test]
    fn arithmetic() {
        let i = Num::Int;
        assert_eq!(i(-7).rem(i(3)), Some(Ok(i(2))));
        assert_eq!(i(7).rem(i(-3)), Some(Ok(i(-2))));
        assert_eq!(i(i64::MIN).rem(i(-1)), Some(Ok(i(0))));
        assert_eq!(
            Num::Real(7.5).rem(Num::Real(-2.0)),
            Some(Ok(Num::Real(-0.5)))
        );
        assert_eq!(i(7).div(i(2)), Some(Ok(Num::Real(3.5))));
        assert_eq!(i(1).div(i(0)), None);
        assert_eq!(i(2).pow(i(-1)), Some(Ok(Num::Real(0.5))));
        assert_eq!(i(0).pow(i(-1)), None);
        assert_eq!(i(-1).pow(i(1_000_001)), Some(Ok(i(-1))));
        assert!(i(2).pow(i(65)).unwrap().is_err());
        assert!(i(i64::MAX).add(i(1)).is_err());
        assert!(i(i64::MIN).neg().is_err());
        // 正しく丸めた整数どうしの割り算（Python の (2**62 + 1) / 3 と同じ）
        assert_eq!(
            i((1 << 62) + 1).div(i(3)),
            Some(Ok(Num::Real(1537228672809129301.0)))
        );
        assert_eq!(i(i64::MAX).div(i(i64::MIN)), Some(Ok(Num::Real(-1.0))));
        assert_eq!(
            i(1).div(i(i64::MAX)),
            Some(Ok(Num::Real(1.0842021724855044e-19)))
        );
    }

    #[test]
    fn compare_exactly() {
        assert_eq!(Num::Int(1).cmp(Num::Real(1.0)), Ordering::Equal);
        assert_eq!(Num::Int(1).cmp(Num::Real(1.5)), Ordering::Less);
        // 2^53 + 1 は実数にすると 2^53 になるが、値で比べると大きい
        assert_eq!(
            Num::Int((1 << 53) + 1).cmp(Num::Real(9007199254740992.0)),
            Ordering::Greater
        );
        assert_eq!(Num::Int(i64::MAX).cmp(Num::Real(9.3e18)), Ordering::Less);
        assert_eq!(Num::Int(-3).cmp(Num::Real(-3.5)), Ordering::Greater);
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
