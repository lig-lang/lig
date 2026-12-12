"""数（num）の計算と、数の読み書き（仕様 3・6、#57、#58）。

数は、整数と実数の2通りで持つ。

- 整数：Python の int。64ビットの符号付き整数の範囲だけを使い、計算や書き方が
  範囲を超えたら Error にする。
- 実数：Python の float（IEEE 754 の double）。lig には NaN・Infinity・-0 がない
  ので、結果が有限でなければ Error にし、-0.0 は 0.0 にそろえる。

bool は Python では int の仲間なので、数としては扱わない（is_num を使う）。
"""

import math
import re
from decimal import ROUND_HALF_UP, Context, Decimal

from .errors import LigError
from .values import type_name

INT_MIN = -(2**63)
INT_MAX = 2**63 - 1

_DIGITS = r"[0-9](?:_?[0-9])*"
_NUMBER = re.compile(
    rf"""
    (?P<sign>[+-])?
    (?:
        0[xX](?P<hex>[0-9a-fA-F](?:_?[0-9a-fA-F])*)
      | 0[bB](?P<bin>[01](?:_?[01])*)
      | 0[oO](?P<oct>[0-7](?:_?[0-7])*)
      | (?P<int>{_DIGITS})(?P<frac>\.{_DIGITS})?(?P<exp>[eE][+-]?{_DIGITS})?
    )
    """,
    re.VERBOSE,
)


def is_num(v):
    return (isinstance(v, int) and not isinstance(v, bool)) or isinstance(v, float)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def check_int(n):
    """整数の結果が64ビットの範囲にあるかを確かめる。"""
    if not INT_MIN <= n <= INT_MAX:
        raise LigError("the integer is outside the 64-bit range")
    return n


def check_real(x):
    """実数の結果が有限かを確かめ、-0.0 を 0.0 にそろえる（#58 の N6）。"""
    if not math.isfinite(x):
        raise LigError("the result is not a finite number")
    return x + 0.0 if x == 0.0 else x


def parse_number(text):
    """数の書き方として読めれば int か float を、読めなければ None を返す。

    書き方として読めるが範囲を超えるときは Error にする（#58 の N9）。
    """
    m = _NUMBER.fullmatch(text)
    if m is None:
        return None
    negative = m.group("sign") == "-"
    for key, base in (("hex", 16), ("bin", 2), ("oct", 8)):
        digits = m.group(key)
        if digits is not None:
            return _int_literal(digits.replace("_", ""), base, negative, text)
    if m.group("frac") is None and m.group("exp") is None:
        return _int_literal(m.group("int").replace("_", ""), 10, negative, text)
    # float() は桁がどれほど多くても正しく丸めて読む（int の桁数の上限に当たらない）。
    x = float(text.lstrip("+-").replace("_", ""))
    if not math.isfinite(x):
        raise LigError(f"the number {_shown(text)} is outside the range of reals")
    return check_real(-x if negative else x)


def _shown(text):
    """Error の文に出す書き方。長いものは前後だけを示す。"""
    return text if len(text) <= 40 else text[:20] + "..." + text[-10:]


def _int_literal(digits, base, negative, text):
    # 64ビットを大きく超える桁は、int にする前に範囲の外と分かる。
    if len(digits.lstrip("0")) > 70:
        raise LigError(f"the number {_shown(text)} is outside the 64-bit integer range")
    n = int(digits, base)
    if negative:
        n = -n
    if not INT_MIN <= n <= INT_MAX:
        raise LigError(f"the number {_shown(text)} is outside the 64-bit integer range")
    return n


def num_to_str(x):
    """tostr(num)（#58 の N8）。

    整数はすべての桁を書く。実数は、元の値に戻せるいちばん短い数字の並びで書き、
    整数の値でも .0 を付ける。絶対値が 10^-4 以上 10^16 未満なら指数を使わず、
    それ以外は指数で書く（+ は付けない）。境界は Python の repr と同じである。
    """
    if is_int(x):
        return str(x)
    r = repr(x)
    if "e" in r:
        mantissa, _, exponent = r.partition("e")
        return f"{mantissa}e{int(exponent)}"
    return r


def fixed_to_str(x, places):
    """tostr(x, "digits": places)：小数点以下を places 桁にそろえる（#46 B、#58 の N7）。

    丸めは四捨五入（0から遠いほうへ）。実数は二進数で持った実際の値を丸めるので、
    2.675 は 2.67 になる（実際の値が 2.67499… のため）。足りない桁は0で埋める。
    丸めた結果が0なら、符号を付けない。
    """
    d = Decimal(x)  # int も float も、丸めずにそのまま Decimal にできる
    wide = Context(prec=max(28, d.adjusted() + places + 3))
    q = d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP, context=wide)
    text = format(q, "f")
    if text.startswith("-") and q.is_zero():
        text = text[1:]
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


def add(a, b):
    if is_int(a) and is_int(b):
        return check_int(a + b)
    return check_real(float(a) + float(b))


def sub(a, b):
    if is_int(a) and is_int(b):
        return check_int(a - b)
    return check_real(float(a) - float(b))


def mul(a, b):
    if is_int(a) and is_int(b):
        return check_int(a * b)
    return check_real(float(a) * float(b))


def div(a, b):
    """`/` はいつも実数を返す（#58 の N1）。0 で割ったときは None を返す。"""
    if b == 0:
        return None
    try:
        return check_real(a / b)  # int どうしも、Python は正しく丸めて割る
    except OverflowError:
        raise LigError("the result is not a finite number") from None


def mod(a, b):
    """余り。結果の符号は割る数と同じ（-7 % 3 は 2）。0 で割ったときは None。

    整数どうしは整数の余り、実数を含めば実数の余り（#57）。
    """
    if b == 0:
        return None
    if is_int(a) and is_int(b):
        return a % b
    return check_real(float(a) % float(b))


def power(a, b):
    """累乗（#58 の N5）。0 を負の数で累乗するのは 0 で割るのと同じなので None。"""
    if a == 0 and b < 0:
        return None
    if is_int(a) and is_int(b) and b >= 0:
        if abs(a) >= 2 and b > 64:
            raise LigError("the integer is outside the 64-bit range")
        return check_int(a**b)
    try:
        return check_real(math.pow(float(a), float(b)))
    except (OverflowError, ValueError):
        raise LigError("the result is not a finite number") from None


def negate(a):
    if is_int(a):
        return check_int(-a)
    return check_real(-a)


def to_float(a):
    return check_real(float(a))


def floor(x):
    return x if is_int(x) else check_int(math.floor(x))


def ceil(x):
    return x if is_int(x) else check_int(math.ceil(x))


def round_half_away(x):
    """四捨五入（0から遠いほうへ）。実数は二進数で持った実際の値で丸める（#58 の N7）。"""
    if is_int(x):
        return x
    return check_int(int(Decimal(x).to_integral_value(rounding=ROUND_HALF_UP)))


def compare(a, b):
    """a < b なら -1、等しければ 0、a > b なら 1。整数と実数は値で比べる（#58 の N3）。

    Python の int と float の比較は、丸めずに値で比べる。
    """
    return (a > b) - (a < b)


# 整数が要る場所に実数が来たときに、Error の文で勧めること（#58 の N4）。
INTEGER_HINT = "use floor, ceil or round to make an integer"


def integer_error(what, n, kind="an integer", line=None):
    """整数が要る場所に整数以外が来たときの Error。実数なら floor などを勧める（#58 の N4）。"""
    if is_num(n) and not is_int(n):
        return LigError(f"{what} must be {kind}, got the real {num_to_str(n)}; {INTEGER_HINT}", line)
    shown = num_to_str(n) if is_num(n) else type_name(n)
    return LigError(f"{what} must be {kind}, got {shown}", line)
