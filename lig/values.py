"""lig の値。

- dec  : decimal.Decimal
- str  : Python の str（1文字の str も同じ str で持つ）
- bool : Python の bool
- sym  : Sym
- vec  : Vec（変えられない。`b = a` は値を写すのと同じになる）
- func : Builtin（第1段階では組み込みの関数だけ）
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Sym:
    name: str


@dataclass(frozen=True, slots=True)
class Vec:
    items: tuple
    names: tuple  # 各要素の名前（名前のない要素は None）

    @staticmethod
    def of(items, names=None):
        items = tuple(items)
        if names is None:
            names = (None,) * len(items)
        return Vec(items, tuple(names))

    def index_of_name(self, name):
        try:
            return self.names.index(name)
        except ValueError:
            return None


@dataclass(frozen=True, slots=True, eq=False)
class Builtin:
    name: str
    impl: object
    # 受け取れる名前付きの引数。空でなければ impl(interp, args, named) と呼ぶ。
    named: tuple = ()


@dataclass(frozen=True, slots=True)
class FuncRef:
    """利用者の関数の値。frame で見つけた name という名前の定義の集まりを指す。

    呼ぶときに、その時点の定義の集まりから選ぶ（仕様 5）。
    """

    frame: object
    name: str


class _Nothing:
    """何も返さない関数の結果。値として使うと Error にする。"""

    def __repr__(self):
        return "NOTHING"


NOTHING = _Nothing()


def type_name(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, Decimal):
        return "dec"
    if isinstance(v, str):
        return "str"
    if isinstance(v, Sym):
        return "sym"
    if isinstance(v, Vec):
        return "vec"
    if isinstance(v, (Builtin, FuncRef)):
        return "func"
    raise TypeError(f"not a lig value: {v!r}")


def is_dec(v):
    return isinstance(v, Decimal)


def equal(a, b):
    """`==`：どの値どうしでも使える。ベクトルと str は中身がすべて同じなら true。"""
    ta, tb = type_name(a), type_name(b)
    if ta != tb:
        return False
    if ta == "dec":
        return a == b  # NaN == NaN は false、0 == -0 は true
    if ta == "vec":
        return (
            len(a.items) == len(b.items)
            and a.names == b.names
            and all(equal(x, y) for x, y in zip(a.items, b.items))
        )
    if ta == "func":
        return a is b or (isinstance(a, FuncRef) and a == b)
    return a == b
