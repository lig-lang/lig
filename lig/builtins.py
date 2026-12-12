"""組み込みの関数。入出力の関数は io_builtins にある。"""

import unicodedata
from decimal import Decimal

from . import numbers
from .errors import LigError
from .io_builtins import IO_FUNCTIONS, flush
from .values import NOTHING, Builtin, Vec, type_name


def _arity(name, args, n):
    if len(args) != n:
        raise LigError(f"{name} takes {n} argument(s), got {len(args)}")


def _expect(name, value, *types):
    if type_name(value) not in types:
        raise LigError(f"{name}: expected {' or '.join(types)}, got {type_name(value)}")


def quote_str(s):
    out = []
    for ch in s:
        out.append({"\n": "\\n", "\t": "\\t", "\r": "\\r", "\\": "\\\\", '"': '\\"'}.get(ch, ch))
    return '"' + "".join(out) + '"'


def to_str(v, nested=False):
    """tostr(x)。func は Error（仕様 3）。"""
    t = type_name(v)
    if t == "dec":
        return numbers.dec_to_str(v)
    if t == "str":
        # ベクトルの中の str は "..." で囲む（仕様 3）。
        return quote_str(v) if nested else v
    if t == "bool":
        return "true" if v else "false"
    if t == "sym":
        return v.name
    if t == "vec":
        parts = []
        for name, item in zip(v.names, v.items):
            text = to_str(item, nested=True)
            # 名前も "..." で囲む（仕様 3、#41）
            parts.append(f"{quote_str(name)}: {text}" if name is not None else text)
        return "[" + ", ".join(parts) + "]"
    raise LigError("tostr: a func cannot be converted to str")


def resolve_position(target, n, what="index"):
    """dec の番号を 0 から数えた位置にする。負の番号は後ろから数える。範囲の外は Error。"""
    if not numbers.is_integer(n):
        raise LigError(f"{what} must be an integer, got {numbers.dec_to_str(n)}")
    i = numbers.to_int(n)
    if i is None:
        raise LigError(f"{what} {numbers.dec_to_str(n)} is out of range")
    length = len(target.items) if isinstance(target, Vec) else len(target)
    if i < 0:
        i += length
    if not 0 <= i < length:
        raise LigError(f"{what} {numbers.dec_to_str(n)} is out of range (length {length})")
    return i


def slice_is_empty(target, start, end, what="index"):
    """範囲での取り出しが空か（仕様 4、#45 の3）。

    後ろから数える番号を前からの番号に直した後で、始めが終わりより大きければ空。
    番号がどれほど大きくても、大きな数の計算はせず、比べるだけで決める。
    （後ろから数えて先頭より前に出る番号は、どれも「0 より前」として比べる。）
    """
    for n in (start, end):
        if not numbers.is_integer(n):
            raise LigError(f"{what} must be an integer, got {numbers.dec_to_str(n)}")
    length = len(target.items) if isinstance(target, Vec) else len(target)

    def position(n):
        if n >= 0:
            return n
        if n >= -length:
            return numbers.to_int(n) + length
        return None  # 先頭より前

    i, j = position(start), position(end)
    if i is None and j is None:
        return start > end  # どちらも同じだけずらすので、元の番号で比べてよい
    if i is None:
        return False  # 始めが先頭より前、終わりは 0 以上
    if j is None:
        return True  # 終わりが先頭より前、始めは 0 以上
    return i > j


def _print(interp, args):
    _arity("print", args, 1)
    _expect("print", args[0], "str")
    interp.stdout.write(args[0] + "\n")
    flush(interp.stdout)  # 呼び出すたびにすぐ出す（仕様 9、#36 I13）
    return NOTHING


def _whole_number(name, what, v):
    """0 以上の整数の引数。what は Error の文で引数を指す言葉。"""
    if type_name(v) != "dec" or not numbers.is_integer(v) or v < 0:
        shown = numbers.dec_to_str(v) if type_name(v) == "dec" else type_name(v)
        raise LigError(f"{name}: {what} must be a non-negative integer, got {shown}")
    n = numbers.to_int(v)
    if n is None:
        raise LigError(f"{name}: {what} is too large")
    return n


def _tostr(interp, args, named=None):
    _arity("tostr", args, 1)
    v = args[0]
    if not named:
        return to_str(v)
    # 数の表示をそろえる（#45 の4）。細部は #46 B の推奨案。
    if type_name(v) != "dec":
        raise LigError(f'tostr: "digits" and "sep" can be used only with dec, got {type_name(v)}')
    places = None
    if "digits" in named:
        places = _whole_number("tostr", '"digits"', named["digits"])
    sep = None
    if "sep" in named:
        sep = named["sep"]
        if type_name(sep) != "str" or sep == "":
            raise LigError('tostr: "sep" must be a non-empty str')
    if not v.is_finite():
        return numbers.dec_to_str(v)  # NaN・Infinity はそのまま
    text = numbers.dec_to_str(v) if places is None else numbers.fixed_to_str(v, places)
    return text if sep is None else numbers.group_digits(text, sep)


def display_width(s):
    """表示幅（#45 の4、#46 C2 の推奨案）。

    East Asian Width が F・W の文字は2、結合文字（Mn・Me）と書式文字（Cf）は0、
    それ以外は1。1文字（コードポイント）ずつ数えるので、絵文字の組み合わせは
    正しく数えない。
    """
    total = 0
    for ch in s:
        if unicodedata.category(ch) in ("Mn", "Me", "Cf"):
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1
    return total


def _pad(interp, args, named=None):
    _arity("pad", args, 2)
    s, width = args
    _expect("pad", s, "str")
    n = _whole_number("pad", "the width", width)
    align = (named or {}).get("align", "left")
    if align not in ("left", "right") or type_name(align) != "str":
        raise LigError('pad: "align" must be "left" or "right"')
    gap = n - display_width(s)
    if gap <= 0:
        return s  # 切り詰めない
    return s + " " * gap if align == "left" else " " * gap + s


def _cantostr(interp, args):
    _arity("cantostr", args, 1)
    try:
        to_str(args[0])
    except LigError:
        return False
    return True


def _todec(interp, args):
    _arity("todec", args, 1)
    _expect("todec", args[0], "str")
    value = numbers.parse_number(args[0])
    if value is None:
        raise LigError(f"todec: cannot read {quote_str(args[0])} as a number")
    return value


def _cantodec(interp, args):
    _arity("cantodec", args, 1)
    _expect("cantodec", args[0], "str")
    return numbers.parse_number(args[0]) is not None


def _count(interp, args):
    _arity("count", args, 1)
    _expect("count", args[0], "vec", "str")
    v = args[0]
    return Decimal(len(v.items) if isinstance(v, Vec) else len(v))


def _one_char(name, value):
    if type_name(value) != "str" or len(value) != 1:
        raise LigError(f"{name}: a str accepts only a 1-character str, got {type_name(value)}")


def _set(interp, args):
    _arity("set", args, 3)
    target, n, value = args
    _expect("set", target, "vec", "str")
    if isinstance(target, str):
        _expect("set", n, "dec")
        _one_char("set", value)
        i = resolve_position(target, n)
        return target[:i] + value + target[i + 1:]
    if isinstance(n, str):
        # 名前は str で指す（仕様 4、#41）
        i = target.index_of_name(n)
        if i is None:
            raise LigError(f"set: no element named {quote_str(n)}")
    else:
        _expect("set", n, "dec", "str")
        i = resolve_position(target, n)
    items = list(target.items)
    items[i] = value
    return Vec(tuple(items), target.names)


def _append(interp, args):
    _arity("append", args, 2)
    target, value = args
    _expect("append", target, "vec", "str")
    if isinstance(target, str):
        _one_char("append", value)
        return target + value
    return Vec(target.items + (value,), target.names + (None,))


# 仕様 10：文字列


def _str_args(name, args, n):
    _arity(name, args, n)
    for a in args:
        _expect(name, a, "str")
    return args


def _contains(interp, args):
    s, t = _str_args("contains", args, 2)
    return t in s


def _find(interp, args):
    s, t = _str_args("find", args, 2)
    i = s.find(t)
    if i < 0:
        raise LigError(f"find: {quote_str(t)} is not in the str; check with contains first")
    return Decimal(i)


def _replace(interp, args):
    s, old, new = _str_args("replace", args, 3)
    if old == "":
        raise LigError("replace: the str to replace must not be empty")
    return s.replace(old, new)


def _split(interp, args):
    s, sep = _str_args("split", args, 2)
    if sep == "":
        raise LigError("split: the separator must not be empty")
    return Vec.of(s.split(sep))


def _join(interp, args):
    _arity("join", args, 2)
    v, sep = args
    _expect("join", v, "vec")
    _expect("join", sep, "str")
    for item in v.items:
        if type_name(item) != "str":
            raise LigError(f"join: every element must be str, got {type_name(item)}")
    return sep.join(v.items)


def _upper(interp, args):
    (s,) = _str_args("upper", args, 1)
    return s.upper()


def _lower(interp, args):
    (s,) = _str_args("lower", args, 1)
    return s.lower()


def _trim(interp, args):
    (s,) = _str_args("trim", args, 1)
    return s.strip()


def _startswith(interp, args):
    s, t = _str_args("startswith", args, 2)
    return s.startswith(t)


def _endswith(interp, args):
    s, t = _str_args("endswith", args, 2)
    return s.endswith(t)


# 仕様 10：数


def _dec_arg(name, args):
    _arity(name, args, 1)
    _expect(name, args[0], "dec")
    return args[0]


def _abs(interp, args):
    return numbers.CONTEXT.abs(_dec_arg("abs", args))


def _floor(interp, args):
    return numbers.to_integer(_dec_arg("floor", args), numbers.ROUND_FLOOR)


def _ceil(interp, args):
    return numbers.to_integer(_dec_arg("ceil", args), numbers.ROUND_CEILING)


def _round(interp, args):
    return numbers.to_integer(_dec_arg("round", args), numbers.ROUND_HALF_EVEN)


def _sqrt(interp, args):
    x = _dec_arg("sqrt", args)
    # 負の数（-Infinity を含む）は Error（仕様 10）。NaN・Infinity・-0 は標準どおり。
    if x.is_signed() and not x.is_nan() and not x.is_zero():
        raise LigError(f"sqrt: cannot take the square root of a negative number {numbers.dec_to_str(x)}")
    return numbers.CONTEXT.sqrt(x)


def _random(interp, args):
    _arity("random", args, 0)
    return numbers.random_unit(interp.random)


# randint の引数の範囲：絶対値が 10^34 未満の整数（decimal128 で正確に表せる。仕様 10）。
_RANDINT_LIMIT = Decimal("1E+34")


def _randint(interp, args):
    _arity("randint", args, 2)
    for a in args:
        _expect("randint", a, "dec")
        if not numbers.is_integer(a):
            raise LigError(f"randint: arguments must be integers, got {numbers.dec_to_str(a)}")
        if not a.copy_abs() < _RANDINT_LIMIT:  # abs() は既定の Context で丸めるので使わない
            raise LigError(
                f"randint: arguments must be less than 10^34 in absolute value, got {numbers.dec_to_str(a)}"
            )
    lo, hi = int(args[0]), int(args[1])  # 34桁以下なので int にしてよい
    if lo > hi:
        raise LigError("randint: a must not be greater than b")
    return numbers.CONTEXT.create_decimal(interp.random.randint(lo, hi))


def _seed(interp, args):
    """乱数の種を決める。同じ n なら random と randint の並びは毎回同じ（仕様 10）。"""
    _arity("seed", args, 1)
    n = args[0]
    _expect("seed", n, "dec")
    if not numbers.is_integer(n):
        raise LigError(f"seed: the argument must be an integer, got {numbers.dec_to_str(n)}")
    # 値で決める（0 と -0、1 と 1.0 は同じ種）。桁の多い数も扱えるよう文字列にする。
    key = "0" if n.is_zero() else numbers.dec_to_str(n)
    interp.random.seed("lig-seed:" + key)
    return NOTHING


# 仕様 10：ベクトル


def _elements(name, v):
    """vec の要素、または str の1文字ずつを返す。"""
    _expect(name, v, "vec", "str")
    return list(v.items) if isinstance(v, Vec) else list(v)


def _orderable(name, items):
    """min・max・sort に渡す要素は、すべて dec か、すべて str とする。"""
    kinds = {type_name(x) for x in items}
    if len(kinds) > 1 or not kinds <= {"dec", "str"}:
        raise LigError(f"{name}: elements must be all dec or all str")
    if any(type_name(x) == "dec" and x.is_nan() for x in items):
        raise LigError(f"{name}: NaN cannot be ordered")


def _key_arity(name, args):
    """sort・min・max は値を1つだけ受け取る。関数を名前なしで渡したら "key": を勧める（#46 A2）。"""
    if len(args) == 2 and type_name(args[1]) == "func":
        raise LigError(f'{name}: pass the function by name, e.g. {name}(v, "key": f)')
    _arity(name, args, 1)


def _keys(interp, name, named, items):
    """"key" があれば、各要素に当てた結果を返す。なければ要素そのもの（#45 の2、#46）。"""
    if "key" not in named:
        _orderable(name, items)
        return items
    f = named["key"]
    if type_name(f) != "func":
        raise LigError(f'{name}: "key" must be func, got {type_name(f)}')
    keys = []
    for x in items:
        k = interp.call(f, Vec((x,), (None,)))
        if k is NOTHING:
            raise LigError(f'{name}: the "key" function returned nothing')
        keys.append(k)
    kinds = {type_name(k) for k in keys}
    if len(kinds) > 1 or not kinds <= {"dec", "str"}:
        raise LigError(f'{name}: the "key" function must return all dec or all str')
    if any(type_name(k) == "dec" and k.is_nan() for k in keys):
        raise LigError(f'{name}: the "key" function returned NaN, which cannot be ordered')
    return keys


def _min_max(interp, name, args, named, pick):
    _key_arity(name, args)
    items = _elements(name, args[0])
    if not items:
        raise LigError(f"{name}: the vec is empty")
    # "key" があれば、結果がいちばん小さい（大きい）要素を返す。同じなら先のもの（#46 A3）
    keys = _keys(interp, name, named, items)
    best = 0
    for i in range(1, len(items)):
        if pick(keys[i], keys[best]):
            best = i
    return items[best]


def _min(interp, args, named=None):
    return _min_max(interp, "min", args, named or {}, lambda x, best: x < best)


def _max(interp, args, named=None):
    return _min_max(interp, "max", args, named or {}, lambda x, best: x > best)


def _sum(interp, args):
    _arity("sum", args, 1)
    _expect("sum", args[0], "vec")
    total = Decimal(0)
    for x in args[0].items:
        if type_name(x) != "dec":
            raise LigError(f"sum: every element must be dec, got {type_name(x)}")
        total = numbers.add(total, x)
    return total


def _sort(interp, args, named=None):
    _key_arity("sort", args)
    v = args[0]
    items = _elements("sort", v)
    keys = _keys(interp, "sort", named or {}, items)
    # 並べ替えは安定。"key" があれば、その結果で並べる（#45 の2）。
    order = sorted(range(len(items)), key=lambda i: keys[i])
    if isinstance(v, str):
        return "".join(v[i] for i in order)
    # 名前付きの要素は、名前と値の組のまま並べ替える。
    return Vec(tuple(v.items[i] for i in order), tuple(v.names[i] for i in order))


def _reverse(interp, args):
    _arity("reverse", args, 1)
    v = args[0]
    _expect("reverse", v, "vec", "str")
    if isinstance(v, str):
        return v[::-1]
    return Vec(v.items[::-1], v.names[::-1])


BUILTIN_FUNCTIONS = {
    f.name: f
    for f in (
        Builtin("print", _print),
        Builtin("tostr", _tostr, named=("digits", "sep")),
        Builtin("cantostr", _cantostr),
        Builtin("todec", _todec),
        Builtin("cantodec", _cantodec),
        Builtin("count", _count),
        Builtin("set", _set),
        Builtin("append", _append),
        Builtin("contains", _contains),
        Builtin("find", _find),
        Builtin("replace", _replace),
        Builtin("split", _split),
        Builtin("join", _join),
        Builtin("upper", _upper),
        Builtin("pad", _pad, named=("align",)),
        Builtin("lower", _lower),
        Builtin("trim", _trim),
        Builtin("startswith", _startswith),
        Builtin("endswith", _endswith),
        Builtin("abs", _abs),
        Builtin("floor", _floor),
        Builtin("ceil", _ceil),
        Builtin("round", _round),
        Builtin("sqrt", _sqrt),
        Builtin("min", _min, named=("key",)),
        Builtin("max", _max, named=("key",)),
        Builtin("sum", _sum),
        Builtin("sort", _sort, named=("key",)),
        Builtin("reverse", _reverse),
        Builtin("random", _random),
        Builtin("randint", _randint),
        Builtin("seed", _seed),
    )
}
BUILTIN_FUNCTIONS.update((name, Builtin(name, fn)) for name, fn in IO_FUNCTIONS)

# 集合の名前は値ではなく、式に書くと Error（仕様 2）。
SET_NAMES = {"dec", "str", "bool", "func", "vec", "sym"}

# 真偽値は true / false と書く（仕様 2）。
BUILTIN_CONSTANTS = {"true": True, "false": False}

# 後の段階で入れる組み込みの名前。今はない。
FUTURE_BUILTINS = set()
