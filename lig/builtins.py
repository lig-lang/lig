"""組み込みの関数。入出力の関数は io_builtins にある。"""

import math
import unicodedata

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
    if t == "num":
        return numbers.num_to_str(v)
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


def expect_integer(what, n):
    """整数が要る場所に整数以外（実数を含む）が来たら Error（#58 の N4）。"""
    if not numbers.is_int(n):
        if numbers.is_num(n):
            raise LigError(f"{what} must be an integer, got the real {numbers.num_to_str(n)}; use floor, ceil or round")
        raise LigError(f"{what} must be an integer, got {type_name(n)}")
    return n


def resolve_position(target, n, what="index"):
    """整数の番号を 0 から数えた位置にする。負の番号は後ろから数える。範囲の外は Error。"""
    i = expect_integer(what, n)
    length = len(target.items) if isinstance(target, Vec) else len(target)
    if i < 0:
        i += length
    if not 0 <= i < length:
        raise LigError(f"{what} {n} is out of range (length {length})")
    return i


def slice_is_empty(target, start, end, what="index"):
    """範囲での取り出しが空か（仕様 4、#45 の3）。

    後ろから数える番号を前からの番号に直した後で、始めが終わりより大きければ空。
    番号がどれほど大きくても、大きな数の計算はせず、比べるだけで決める。
    （後ろから数えて先頭より前に出る番号は、どれも「0 より前」として比べる。）
    """
    for n in (start, end):
        expect_integer(what, n)
    length = len(target.items) if isinstance(target, Vec) else len(target)

    def position(n):
        if n >= 0:
            return n
        if n >= -length:
            return n + length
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
    if interp.flush_each:
        flush(interp.stdout)  # 端末なら呼び出すたびにすぐ出す（仕様 9、#57）
    return NOTHING


def _whole_number(name, what, v):
    """0 以上の整数の引数。what は Error の文で引数を指す言葉。"""
    if not numbers.is_int(v) or v < 0:
        shown = numbers.num_to_str(v) if numbers.is_num(v) else type_name(v)
        raise LigError(f"{name}: {what} must be a non-negative integer, got {shown}")
    return v


def _tostr(interp, args, named=None):
    _arity("tostr", args, 1)
    v = args[0]
    if not named:
        return to_str(v)
    # 数の表示をそろえる（#45 の4）。細部は #46 B の推奨案。
    if type_name(v) != "num":
        raise LigError(f'tostr: "digits" and "sep" can be used only with num, got {type_name(v)}')
    places = None
    if "digits" in named:
        places = _whole_number("tostr", '"digits"', named["digits"])
    sep = None
    if "sep" in named:
        sep = named["sep"]
        if type_name(sep) != "str" or sep == "":
            raise LigError('tostr: "sep" must be a non-empty str')
    text = numbers.num_to_str(v) if places is None else numbers.fixed_to_str(v, places)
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


def _tonum(interp, args):
    _arity("tonum", args, 1)
    _expect("tonum", args[0], "str")
    value = numbers.parse_number(args[0])
    if value is None:
        raise LigError(f"tonum: cannot read {quote_str(args[0])} as a number")
    return value


def _cantonum(interp, args):
    _arity("cantonum", args, 1)
    _expect("cantonum", args[0], "str")
    try:
        return numbers.parse_number(args[0]) is not None
    except LigError:
        return False  # 書き方は合っているが範囲を超える


def _count(interp, args):
    _arity("count", args, 1)
    _expect("count", args[0], "vec", "str")
    v = args[0]
    return len(v.items) if isinstance(v, Vec) else len(v)


def _one_char(name, value):
    if type_name(value) != "str" or len(value) != 1:
        raise LigError(f"{name}: a str accepts only a 1-character str, got {type_name(value)}")


def _set(interp, args):
    _arity("set", args, 3)
    target, n, value = args
    _expect("set", target, "vec", "str")
    if isinstance(target, str):
        _expect("set", n, "num")
        _one_char("set", value)
        i = resolve_position(target, n)
        return target[:i] + value + target[i + 1:]
    if isinstance(n, str):
        # 名前は str で指す（仕様 4、#41）
        i = target.index_of_name(n)
        if i is None:
            raise LigError(f"set: no element named {quote_str(n)}")
    else:
        _expect("set", n, "num", "str")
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
    return i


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
    # Python の str.upper・str.lower は、SpecialCasing の言語によらない対応と、
    # 語の終わりのシグマ（Final_Sigma）を含む（仕様 10、#57）。
    (s,) = _str_args("lower", args, 1)
    return s.lower()


# Unicode の White_Space の性質を持つ文字（PropList.txt）。Python の str.strip() は
# U+001C〜U+001F も除くが、これらは White_Space ではないので使わない（仕様 10、#57）。
WHITE_SPACE = (
    "\u0009\u000a\u000b\u000c\u000d\u0020\u0085\u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)


def _trim(interp, args):
    (s,) = _str_args("trim", args, 1)
    return s.strip(WHITE_SPACE)


def _startswith(interp, args):
    s, t = _str_args("startswith", args, 2)
    return s.startswith(t)


def _endswith(interp, args):
    s, t = _str_args("endswith", args, 2)
    return s.endswith(t)


# 仕様 10：数


def _num_arg(name, args):
    _arity(name, args, 1)
    _expect(name, args[0], "num")
    return args[0]


def _abs(interp, args):
    x = _num_arg("abs", args)
    # 種類を保つ（#58 の N11）。整数の最小値の abs は範囲を超えるので Error。
    return numbers.check_int(abs(x)) if numbers.is_int(x) else abs(x)


def _floor(interp, args):
    return numbers.floor(_num_arg("floor", args))


def _ceil(interp, args):
    return numbers.ceil(_num_arg("ceil", args))


def _round(interp, args):
    # 四捨五入（0から遠いほうへ）で、整数を返す（#58 の N7）
    return numbers.round_half_away(_num_arg("round", args))


def _sqrt(interp, args):
    x = _num_arg("sqrt", args)
    if x < 0:
        raise LigError(f"sqrt: cannot take the square root of a negative number {numbers.num_to_str(x)}")
    return numbers.check_real(math.sqrt(x))  # いつも実数（#58 の N11）


def _random(interp, args):
    _arity("random", args, 0)
    return interp.random.random()  # 0.0 以上 1.0 未満の実数


def _randint(interp, args):
    _arity("randint", args, 2)
    lo = expect_integer("randint: an argument", args[0])
    hi = expect_integer("randint: an argument", args[1])
    if lo > hi:
        raise LigError("randint: a must not be greater than b")
    return interp.random.randint(lo, hi)


def _seed(interp, args):
    """乱数の種を決める。同じ n なら、どの処理系でも同じ並び（仕様 10、#59）。"""
    _arity("seed", args, 1)
    n = expect_integer("seed: the argument", args[0])
    interp.random.seed(n)
    return NOTHING


# 仕様 10：ベクトル


def _elements(name, v):
    """vec の要素、または str の1文字ずつを返す。"""
    _expect(name, v, "vec", "str")
    return list(v.items) if isinstance(v, Vec) else list(v)


def _orderable(name, items):
    """min・max・sort に渡す要素は、すべて num か、すべて str とする（整数と実数は混ざってよい）。"""
    kinds = {type_name(x) for x in items}
    if len(kinds) > 1 or not kinds <= {"num", "str"}:
        raise LigError(f"{name}: elements must be all num or all str")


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
    if len(kinds) > 1 or not kinds <= {"num", "str"}:
        raise LigError(f'{name}: the "key" function must return all num or all str')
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
    total = 0  # すべて整数なら整数、実数が1つでもあれば実数（#58 の N11）
    for x in args[0].items:
        if type_name(x) != "num":
            raise LigError(f"sum: every element must be num, got {type_name(x)}")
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
        Builtin("tonum", _tonum),
        Builtin("cantonum", _cantonum),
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
SET_NAMES = {"num", "str", "bool", "func", "vec", "sym"}

# 真偽値は true / false と書く（仕様 2）。
BUILTIN_CONSTANTS = {"true": True, "false": False}

# 後の段階で入れる組み込みの名前。今はない。
FUTURE_BUILTINS = set()
