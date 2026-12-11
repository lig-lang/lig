"""実行前の検査：名前が変数か記号かを、見える範囲ごとに決める（仕様 2）。

- ある範囲で一度でも `=` の左辺に来る名前は、その範囲で変数、それ以外の名前は
  記号である。実行前に決めるのはこの分類だけで、値のない変数を使った Error は、
  その文を実行したときに出す。
- `:` の左に書いた名前も同じく分類する。変数なら、その値が要素の名前になる。
- for の変数も、その範囲の変数として数える（仕様 7、Issue #21 の A1）。組み込みの
  名前は for の変数にできない（仕様 2）。
  同じ範囲でその名前に `=` も書くこと、入れ子の for で同じ名前を使うことは
  実行前に Error にする。

見える範囲は、ファイルの最上位と、それぞれの関数の中である（関数は次の PR）。
"""

from dataclasses import dataclass

from . import ast
from .builtins import BUILTIN_CONSTANTS, BUILTIN_FUNCTIONS, FUTURE_BUILTINS, SET_NAMES
from .errors import LigError
from .parser import KEYWORDS

# 組み込みの名前・集合の名前・構文の語。名前の順番の1段目なので、変数にできない（仕様 2）。
RESERVED = (
    set(BUILTIN_FUNCTIONS) | SET_NAMES | set(BUILTIN_CONSTANTS)
    | FUTURE_BUILTINS | KEYWORDS | {"and", "or", "not"}
)


@dataclass(slots=True)
class Resolution:
    variables: frozenset


def resolve(program):
    assigned = {}
    loop_names = {}
    _collect(program.body, assigned, loop_names, active=())
    for name, line in loop_names.items():
        if name in RESERVED:
            raise LigError(f"{name!r} is a built-in name and cannot be a for variable", line)
        if name in assigned:
            raise LigError(
                f"{name!r} is a for variable and cannot also be assigned with = "
                f"(assigned on line {assigned[name]})",
                line,
            )
    return Resolution(frozenset(assigned) | frozenset(loop_names))


def _collect(body, assigned, loop_names, active):
    """文の並びから、`=` の左辺の名前と for の変数の名前を集める。"""
    for stmt in body:
        if isinstance(stmt, ast.Assign):
            assigned.setdefault(stmt.name, stmt.line)
        elif isinstance(stmt, ast.If):
            for _, branch in stmt.branches:
                _collect(branch, assigned, loop_names, active)
            if stmt.orelse:
                _collect(stmt.orelse, assigned, loop_names, active)
        elif isinstance(stmt, ast.While):
            _collect(stmt.body, assigned, loop_names, active)
        elif isinstance(stmt, ast.For):
            names = [n for n in (stmt.key, stmt.name) if n is not None]
            for n in names:
                if n in active:
                    raise LigError(f"the nested for reuses the variable {n!r}", stmt.line)
                loop_names.setdefault(n, stmt.line)
            _collect(stmt.body, assigned, loop_names, active + tuple(names))
