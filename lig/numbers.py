"""dec（decimal128）の計算と、数の読み書き。"""

import re
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Context, Decimal

# decimal128：有効数字34桁、偶数への丸め（AGENTS.md・仕様 3）。
# 0 で割ることは計算の前に調べて Error にする。そのほかの特別な数は
# decimal128 の標準どおり NaN や Infinity にするため、trap は置かない。
CONTEXT = Context(
    prec=34,
    rounding=ROUND_HALF_EVEN,
    Emax=6144,
    Emin=-6143,
    capitals=1,
    clamp=1,
    flags=[],
    traps=[],
)

_DIGITS = r"[0-9](?:_?[0-9])*"
_NUMBER = re.compile(
    rf"""
    (?P<sign>[+-])?
    (?:
        0[xX](?P<hex>[0-9a-fA-F](?:_?[0-9a-fA-F])*)
      | 0[bB](?P<bin>[01](?:_?[01])*)
      | 0[oO](?P<oct>[0-7](?:_?[0-7])*)
      | (?P<dec>{_DIGITS}(?:\.{_DIGITS})?(?:[eE][+-]?{_DIGITS})?)
    )
    """,
    re.VERBOSE,
)


def parse_number(text):
    """数の書き方として読めれば Decimal を、読めなければ None を返す。"""
    m = _NUMBER.fullmatch(text)
    if m is None:
        return None
    negative = m.group("sign") == "-"
    if m.group("dec") is not None:
        value = _decimal_literal(m.group("dec").replace("_", ""))
    else:
        for key, base in (("hex", 16), ("bin", 2), ("oct", 8)):
            digits = m.group(key)
            if digits is not None:
                # 2 の累乗の基数なら、int の桁数の上限に当たらない。
                value = round_int(int(digits.replace("_", ""), base), 0)
                break
    if negative:
        value = value.copy_negate()
    return value


# 丸める前に残す桁数。decimal128 の34桁より多く残し、残りは「0 でない
# 数字があったか」だけを1桁で表す（正しく偶数への丸めができる）。
_KEEP = 36


def _from_digits(sign, digits, exp):
    """数字の文字列 digits × 10^exp を decimal128 に1度だけ丸める。

    桁の多い係数をそのまま Decimal にすると、decimal の実装によっては
    （C 実装がなく _pydecimal が使われる環境など）int の桁数の上限に当たる。
    そのため、先に _KEEP 桁と「残りがあるか」の1桁に縮めてから丸める。
    """
    digits = digits.lstrip("0")
    if not digits:
        exp = max(-100000, min(100000, exp))
        return CONTEXT.create_decimal(Decimal((sign, (0,), exp)))
    if len(digits) > _KEEP:
        rest = digits[_KEEP:]
        sticky = "1" if rest.strip("0") else "0"
        exp += len(rest) - 1
        digits = digits[:_KEEP] + sticky
    # 37桁以下の係数なら、これを超える指数はすべて Infinity か 0 になる。
    exp = max(-100000, min(100000, exp))
    return CONTEXT.create_decimal(Decimal((sign, tuple(map(int, digits)), exp)))


def _decimal_literal(text):
    mantissa, _, exponent = text.replace("E", "e").partition("e")
    int_part, _, frac_part = mantissa.partition(".")
    exp = -len(frac_part)
    if exponent:
        body = exponent.lstrip("+-").lstrip("0")
        if len(body) > 18:  # 指数が非常に大きい：Infinity か 0 になる
            exp += -(10**18) if exponent.startswith("-") else 10**18
        else:
            exp += int(exponent)
    return _from_digits(0, int_part + frac_part, exp)


def round_int(n, exp):
    """Python の int n × 10^exp を decimal128 に丸める。

    n の桁が多くても str() を使わないよう、割り算で上の桁だけを取り出す。
    """
    sign = 1 if n < 0 else 0
    n = abs(n)
    k = max(0, n.bit_length() * 30103 // 100000 - _KEEP)  # 30103/100000 ≈ log10(2)
    q, rem = divmod(n, 10**k)
    while q >= 10 ** (_KEEP + 2):
        q, r = divmod(q, 10)
        rem = rem or r
        k += 1
    if rem:
        q = q * 10 + 1  # 残りがあったことを1桁で表す
        k -= 1
    return _from_digits(sign, str(q), exp + k)


def is_integer(d):
    return d.is_finite() and d == d.to_integral_value()


def fixed_to_str(d, places):
    """tostr(d, "digits": places)：小数点以下を places 桁にそろえる（#45 の4、#46 B）。

    丸めは round と同じく偶数への丸め。足りない桁は0で埋める。丸めた結果が0なら
    符号を付けない。d は有限の数とする。
    """
    prec = max(CONTEXT.prec, d.adjusted() + places + 2)
    wide = Context(prec=prec, rounding=ROUND_HALF_EVEN, Emax=CONTEXT.Emax, Emin=CONTEXT.Emin - places)
    q = d.quantize(Decimal((0, (1,), -places)), context=wide)
    sign, digits, exp = q.as_tuple()
    s = "".join(map(str, digits))
    if exp > 0:
        s += "0" * exp
        exp = 0
    shift = -exp
    if len(s) <= shift:
        s = "0" * (shift - len(s) + 1) + s
    int_part = s[: len(s) - shift].lstrip("0") or "0"
    frac_part = s[len(s) - shift:]
    text = int_part + ("." + frac_part if places > 0 else "")
    if sign and any(ch not in "0." for ch in text):
        text = "-" + text
    return text


def group_digits(text, sep):
    """整数部分を3桁ごとに sep で区切る。小数部分と符号はそのまま（#46 B3）。"""
    sign = "-" if text.startswith("-") else ""
    body = text[len(sign):]
    int_part, dot, frac_part = body.partition(".")
    groups = []
    while len(int_part) > 3:
        groups.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    groups.insert(0, int_part)
    return sign + sep.join(groups) + dot + frac_part


def dec_to_str(d):
    """tostr(dec)：余分な0を省き、丸めず、すべての桁を書く（仕様 3）。"""
    if d.is_nan():
        return "NaN"
    if d.is_infinite():
        return "-Infinity" if d.is_signed() else "Infinity"
    sign, digits, exp = d.as_tuple()
    s = "".join(map(str, digits))
    if exp >= 0:
        int_part, frac_part = s + "0" * exp, ""
    else:
        if len(s) <= -exp:
            s = "0" * (-exp - len(s) + 1) + s
        int_part, frac_part = s[:exp], s[exp:]
    int_part = int_part.lstrip("0") or "0"
    frac_part = frac_part.rstrip("0")
    text = int_part + ("." + frac_part if frac_part else "")
    return ("-" if sign else "") + text


def _is_zero(d):
    return d.is_finite() and d.is_zero()


def add(a, b):
    return CONTEXT.add(a, b)


def sub(a, b):
    return CONTEXT.subtract(a, b)


def mul(a, b):
    return CONTEXT.multiply(a, b)


def div(a, b):
    """0 で割ったときは None を返す（呼ぶ側で Error にする）。"""
    if _is_zero(b):
        return None
    return CONTEXT.divide(a, b)


def mod(a, b):
    """余り。結果の符号は Python と同じく割る数に合わせる（-7 % 3 は 2）。

    有限の数どうしでは、数学的に正しい余りを計算してから decimal128 に丸める
    （1e35 % 3 は 1。仕様 6）。結果が 0 のときも、符号は割る数に合わせる。
    """
    if _is_zero(b):
        return None
    if a.is_finite() and b.is_finite():
        return _exact_mod(a, b)
    # NaN・Infinity は decimal128 の標準の remainder に、符号の調整だけを加える。
    r = CONTEXT.remainder(a, b)
    if r.is_finite() and not r.is_zero() and r.is_signed() != b.is_signed():
        r = CONTEXT.add(r, b)
    return r


def _exact_mod(a, b):
    # 係数（34桁以下）と指数から Python の int で正確に余りを求め（符号は
    # 割る数と同じ）、最後に1度だけ decimal128 に丸める。
    sa, da, ea = a.as_tuple()
    sb, db, eb = b.as_tuple()
    e = min(ea, eb)
    ia = _coefficient(da) * 10 ** (ea - e) * (-1 if sa else 1)
    ib = _coefficient(db) * 10 ** (eb - e) * (-1 if sb else 1)
    r = ia % ib
    if r == 0:
        return CONTEXT.create_decimal(Decimal((1 if ib < 0 else 0, (0,), e)))
    return round_int(r, e)


def _coefficient(digits):
    n = 0
    for d in digits:
        n = n * 10 + d
    return n


# int() に変換してよい数の大きさ（10進の桁数）。Python の int の桁数の上限
# （4300桁）より十分小さくする。添字・範囲・繰り返しの回数などに使う。
MAX_INT_DIGITS = 1000


def to_int(d):
    """整数の dec を Python の int にする。大きすぎるときは None を返す。"""
    if d.adjusted() >= MAX_INT_DIGITS:
        return None
    return int(d)


def power(a, b):
    """0 を負の数で累乗するのは 0 で割るのと同じなので None を返す（仕様 6）。"""
    if _is_zero(a) and b.is_signed() and not b.is_nan() and not b.is_zero():
        return None
    return CONTEXT.power(a, b)


def negate(a):
    # copy_negate は 0 の符号も反転する（- 0 は -0）。
    return a.copy_negate()


def to_integer(d, rounding):
    """整数に丸める。NaN と Infinity はそのまま返す（decimal128 の標準）。"""
    return d.to_integral_value(rounding=rounding, context=CONTEXT)


def random_unit(rng):
    """0以上1未満の数を、34桁の一様な乱数で作る。"""
    return CONTEXT.create_decimal(rng.randrange(10**34)).scaleb(-34, CONTEXT)


def compare(a, b):
    """a < b なら -1、等しければ 0、a > b なら 1、NaN が絡めば None。"""
    if a.is_nan() or b.is_nan():
        return None
    c = CONTEXT.compare(a, b)
    return int(c)
