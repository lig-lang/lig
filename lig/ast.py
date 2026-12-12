"""構文木の節。"""

from dataclasses import dataclass, field


@dataclass(slots=True)
class Node:
    line: int = field(kw_only=True, default=0)
    span: tuple | None = field(kw_only=True, default=None)  # 読んだ字句の範囲（始め, 終わり）


# 文


@dataclass(slots=True)
class Program(Node):
    body: list
    scope: object = None
    imports: list = field(default_factory=list)  # 読み込んだファイルの名前（import した順）
    # 読み込んだ演算子として使う語の名前（ファイルどうしの重なりを除いたもの、#36）
    imported_operators: set = field(default_factory=set)


@dataclass(slots=True)
class Assign(Node):
    name: str
    value: Node
    exported: bool = field(kw_only=True, default=False)
    outer: bool = field(kw_only=True, default=False)  # outer 名前 = 式（仕様 5、#45）


@dataclass(slots=True)
class ExprStmt(Node):
    expr: Node


# 式


@dataclass(slots=True)
class Number(Node):
    value: object


@dataclass(slots=True)
class String(Node):
    value: str


@dataclass(slots=True)
class Name(Node):
    name: str


@dataclass(slots=True)
class Item(Node):
    """ベクトルの要素。label は名前付きの要素の名前を表す式（なければ None）。"""

    label: Node | None
    value: Node


@dataclass(slots=True)
class Spread(Node):
    """`v ...`：中身を広げる。"""

    value: Node


@dataclass(slots=True)
class Range(Node):
    """`a .. b`：両端を含む範囲。"""

    start: Node
    end: Node


@dataclass(slots=True)
class Vector(Node):
    elements: list  # Item / Spread / Range


@dataclass(slots=True)
class Index(Node):
    target: Node
    index: Node  # 式、または Range


@dataclass(slots=True)
class Call(Node):
    func: Node
    args: Vector


@dataclass(slots=True)
class Unary(Node):
    op: str
    operand: Node


@dataclass(slots=True)
class Binary(Node):
    op: str
    left: Node
    right: Node


@dataclass(slots=True)
class Compare(Node):
    """`1 < x < 10` のようにつながった比較。"""

    ops: list
    operands: list


@dataclass(slots=True)
class Logical(Node):
    op: str  # "and" / "or"
    left: Node
    right: Node


@dataclass(slots=True)
class Not(Node):
    operand: Node


# 制御構文（仕様 7）


@dataclass(slots=True)
class If(Node):
    """`if` と `elif` の組（branches：[(条件, 本体), …]）と、`else` の本体。"""

    branches: list
    orelse: list | None


@dataclass(slots=True)
class While(Node):
    condition: Node
    body: list


@dataclass(slots=True)
class For(Node):
    """`for x in v`（key は None）と `for k:v in point`。"""

    key: str | None
    key_line: int
    name: str
    iterable: Node
    body: list


@dataclass(slots=True)
class Break(Node):
    pass


@dataclass(slots=True)
class Next(Node):
    pass


# 関数（仕様 5）


@dataclass(slots=True)
class FunctionDef(Node):
    """`function f(dec, str) as (x, y)` と本体。scope は実行前の検査で入れる。"""

    name: str
    sets: list
    params: list
    body: list
    scope: object = None
    exported: bool = field(kw_only=True, default=False)


@dataclass(slots=True)
class ValueDef(Node):
    """1つの値だけの定義 `fact(0) = 1`。"""

    name: str
    args: Vector
    value: Node
    outer: bool = field(kw_only=True, default=False)  # outer 関数名(値) = 式（仕様 5、#45）


@dataclass(slots=True)
class Return(Node):
    value: Node | None


# 演算子（仕様 6）


@dataclass(slots=True)
class OperatorDef(Node):
    """`operator (vec) dot (vec) as (a, b)` と本体。fixity は infix・prefix・postfix。"""

    symbol: str
    fixity: str
    sets: list
    params: list
    body: list
    scope: object = None
    exported: bool = field(kw_only=True, default=False)


@dataclass(slots=True)
class OpValueDef(Node):
    """1つの値だけの演算子の定義（`[] + [] = []`、`- [] = 0`）。"""

    symbol: str
    fixity: str
    operands: list
    value: Node


@dataclass(slots=True)
class OpCall(Node):
    """利用者が定義した演算子（組み込みの記号でないもの）の使用。"""

    symbol: str
    fixity: str
    operands: list
