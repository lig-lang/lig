"""組み込みの関数（第1段階の分）。"""

from decimal import Decimal

from . import numbers
from .errors import LigError
from .values import NOTHING, Builtin, Sym, Vec, type_name


def _arity(name, args, n):
    if len(args) != n:
        raise LigError(f"{name} takes {n} argument(s), got {len(args)}")


def _expect(name, value, *types):
    if type_name(value) not in types:
        raise LigError(f"{name}: expected {' or '.join(types)}, got {type_name(value)}")


def _quote(s):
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
        return _quote(v) if nested else v
    if t == "bool":
        return "true" if v else "false"
    if t == "sym":
        return v.name
    if t == "vec":
        parts = []
        for name, item in zip(v.names, v.items):
            text = to_str(item, nested=True)
            parts.append(f"{name}: {text}" if name is not None else text)
        return "[" + ", ".join(parts) + "]"
    raise LigError("tostr: a func cannot be converted to str")


def resolve_position(target, n, what="index"):
    """dec の番号を 0 から数えた位置にする。負の番号は後ろから数える。"""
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


def _print(interp, args):
    _arity("print", args, 1)
    _expect("print", args[0], "str")
    interp.stdout.write(args[0] + "\n")
    return NOTHING


def _tostr(interp, args):
    _arity("tostr", args, 1)
    return to_str(args[0])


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
        raise LigError(f"todec: cannot read {_quote(args[0])} as a number")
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
    if isinstance(n, Sym):
        i = target.index_of_name(n.name)
        if i is None:
            raise LigError(f"set: no element named {n.name}")
    else:
        _expect("set", n, "dec", "sym")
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


BUILTIN_FUNCTIONS = {
    f.name: f
    for f in (
        Builtin("print", _print),
        Builtin("tostr", _tostr),
        Builtin("cantostr", _cantostr),
        Builtin("todec", _todec),
        Builtin("cantodec", _cantodec),
        Builtin("count", _count),
        Builtin("set", _set),
        Builtin("append", _append),
    )
}

# 集合の名前は値ではなく、式に書くと Error（仕様 2）。
SET_NAMES = {"dec", "str", "bool", "func", "vec", "sym"}

# 真偽値は true / false と書く（仕様 2）。
BUILTIN_CONSTANTS = {"true": True, "false": False}

# 後の段階で入れる組み込みの名前。第1段階でも変数や記号にはできない。
FUTURE_BUILTINS = {
    "put", "warn", "input", "readfile", "readlines", "writefile", "appendfile",
    "exists", "args", "exit",
    "contains", "find", "replace", "split", "join", "upper", "lower", "trim",
    "startswith", "endswith",
    "abs", "floor", "ceil", "round", "sqrt", "min", "max", "sum",
    "sort", "reverse", "random", "randint",
}
