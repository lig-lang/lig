"""実行前の検査：名前が変数か記号かを、プログラム全体を見て決める（仕様 2）。

- 一度でも `=` の左辺に来る名前は変数、それ以外の名前は記号である。
- 記号として使った名前（要素の名前を含む）が `=` の左辺にも来たら、実行前に Error。

関数の中と外、import をまたぐときの範囲は未決（仕様 13）。第1段階では
プログラム全体を1つの範囲として扱う。
"""

from dataclasses import dataclass, fields

from . import ast
from .errors import LigError


@dataclass(slots=True)
class Resolution:
    variables: frozenset


def resolve(program):
    assigned = {}
    for stmt in program.body:
        if isinstance(stmt, ast.Assign):
            assigned.setdefault(stmt.name, stmt.line)
    for label in _labels(program):
        if label.name in assigned:
            raise LigError(
                f"{label.name!r} is used as an element name (a symbol) "
                f"and also assigned on line {assigned[label.name]}",
                label.line,
            )
    return Resolution(frozenset(assigned))


def _labels(node):
    """要素の名前として直接書かれた名前（`[x: 3]` の `x`）をすべて返す。"""
    found = []

    def walk(n):
        if isinstance(n, ast.Item) and isinstance(n.label, ast.Name):
            found.append(n.label)
        for f in fields(n):
            child = getattr(n, f.name)
            if isinstance(child, ast.Node):
                walk(child)
            elif isinstance(child, list):
                for c in child:
                    if isinstance(c, ast.Node):
                        walk(c)

    walk(node)
    return found
