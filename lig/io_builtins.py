"""入出力の組み込みの関数（仕様 8・9）。

外のものが原因の失敗は Error にせず、[ok: false, reason: "…"] を返す（仕様 8）。
引数の集合や数の誤りはプログラムの誤りなので Error とする（#36 I3）。
"""

import os

from . import numbers
from .errors import LigError, LigExit
from .values import NOTHING, Vec, type_name


def _arity(name, args, *counts):
    if len(args) not in counts:
        want = " or ".join(str(n) for n in counts)
        raise LigError(f"{name} takes {want} argument(s), got {len(args)}")


def _expect_str(name, value):
    if type_name(value) != "str":
        raise LigError(f"{name}: expected str, got {type_name(value)}")


def ok(value=NOTHING):
    if value is NOTHING:
        return Vec((True,), ("ok",))
    return Vec((True, value), ("ok", "value"))


def failed(reason):
    return Vec((False, reason), ("ok", "reason"))


def _reason(e):
    """失敗の理由の文（#36 I2）。主なものは決まった文にする。"""
    if isinstance(e, UnicodeDecodeError):
        return "not valid UTF-8"
    if isinstance(e, ValueError):  # パスに NUL などがある
        return "invalid path"
    if isinstance(e, (FileNotFoundError, NotADirectoryError)):
        return "file not found"
    if isinstance(e, PermissionError):
        return "permission denied"
    if isinstance(e, IsADirectoryError):
        return "is a directory"
    text = getattr(e, "strerror", None) or str(e) or "failed"
    return text.lower()


def _decode_file(data):
    """先頭の BOM だけを取り除き（#16）、\\r\\n を \\n にそろえる（#36 I4）。"""
    return data.decode("utf-8-sig").replace("\r\n", "\n")


def _read(path):
    with open(path, "rb") as f:
        return _decode_file(f.read())


def _readfile(interp, args):
    _arity("readfile", args, 1)
    _expect_str("readfile", args[0])
    try:
        return ok(_read(args[0]))
    except (OSError, ValueError) as e:
        return failed(_reason(e))


def _readlines(interp, args):
    _arity("readlines", args, 1)
    _expect_str("readlines", args[0])
    try:
        text = _read(args[0])
    except (OSError, ValueError) as e:
        return failed(_reason(e))
    lines = text.split("\n")
    if lines[-1] == "":  # 最後の改行の後ろに空の行は作らない（#36 I5）
        lines.pop()
    return ok(Vec.of(tuple(lines)))


def _write(name, args, mode):
    _arity(name, args, 2)
    _expect_str(name, args[0])
    _expect_str(name, args[1])
    try:
        with open(args[0], mode) as f:
            f.write(args[1].encode("utf-8"))  # BOM は付けない（#16）
    except (OSError, ValueError) as e:
        return failed(_reason(e))
    return ok()


def _writefile(interp, args):
    return _write("writefile", args, "wb")


def _appendfile(interp, args):
    return _write("appendfile", args, "ab")


def _exists(interp, args):
    _arity("exists", args, 1)
    _expect_str("exists", args[0])
    try:
        return os.path.isfile(args[0])  # 普通のファイルだけ（#36 I8）
    except (OSError, ValueError):
        return False


def _put(interp, args):
    _arity("put", args, 1)
    _expect_str("put", args[0])
    interp.stdout.write(args[0])
    if interp.flush_each:
        flush(interp.stdout)  # 端末なら呼び出すたびにすぐ出す（仕様 9、#57）
    return NOTHING


def _warn(interp, args):
    _arity("warn", args, 1)
    _expect_str("warn", args[0])
    flush(interp.stdout)  # ためた出力を先に出し、書いた順に並べる（仕様 9、#57）
    interp.stderr.write(args[0] + "\n")
    flush(interp.stderr)
    return NOTHING


def flush(stream):
    flush = getattr(stream, "flush", None)
    if flush is not None:
        flush()


def _input(interp, args):
    _arity("input", args, 0, 1)
    if args:
        _expect_str("input", args[0])
        interp.stdout.write(args[0])
    flush(interp.stdout)
    line = interp.stdin.readline()
    if not line:
        return failed("end of input")
    if line.endswith(b"\n"):
        line = line[:-2] if line.endswith(b"\r\n") else line[:-1]
    try:
        return ok(line.decode("utf-8"))
    except UnicodeDecodeError:
        return failed("not valid UTF-8")


def _args(interp, args):
    _arity("args", args, 0)
    return Vec.of(tuple(interp.args))


def _exit(interp, args):
    _arity("exit", args, 1)
    n = args[0]
    if type_name(n) != "num":
        raise LigError(f"exit: expected num, got {type_name(n)}")
    if not numbers.is_int(n):
        raise numbers.integer_error("exit code", n, "an integer from 0 to 255")
    code = n
    if not 0 <= code <= 255:
        raise LigError(
            f"exit code must be an integer from 0 to 255, got {numbers.num_to_str(n)}"
        )
    raise LigExit(code)


IO_FUNCTIONS = (
    ("put", _put),
    ("warn", _warn),
    ("input", _input),
    ("readfile", _readfile),
    ("readlines", _readlines),
    ("writefile", _writefile),
    ("appendfile", _appendfile),
    ("exists", _exists),
    ("args", _args),
    ("exit", _exit),
)
