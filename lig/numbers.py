"""dec（decimal128）の計算と、数の読み書き。"""

import re
from decimal import Context, Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN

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
        value = CONTEXT.create_decimal(m.group("dec").replace("_", ""))
    else:
        for key, base in (("hex", 16), ("bin", 2), ("oct", 8)):
            digits = m.group(key)
            if digits is not None:
                value = CONTEXT.create_decimal(int(digits.replace("_", ""), base))
                break
    if negative:
        value = value.copy_negate()
    return value


def is_integer(d):
    return d.is_finite() and d == d.to_integral_value()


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
    """余り。符号は Python と同じく割る数に合わせる（-7 % 3 は 2）。"""
    if _is_zero(b):
        return None
    r = CONTEXT.remainder(a, b)
    if r.is_finite() and not r.is_zero() and r.is_signed() != b.is_signed():
        r = CONTEXT.add(r, b)
    return r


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
