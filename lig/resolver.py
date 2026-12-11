"""実行前の検査：名前が変数か記号かを、プログラム全体を見て決める（仕様 2）。

- 一度でも `=` の左辺に来る名前は変数、それ以外の名前は記号である。
- 実行前に決めるのはこの分類だけである。値のない変数を使った Error は、
  その文を実行したときに出す。
- `:` の左に書いた名前も同じく分類する。変数なら、その値が要素の名前になる。

関数の中と外、import をまたぐときの範囲は未決（仕様 13）。第1段階では
プログラム全体を1つの範囲として扱う。
"""

from dataclasses import dataclass

from . import ast


@dataclass(slots=True)
class Resolution:
    variables: frozenset


def resolve(program):
    names = {stmt.name for stmt in program.body if isinstance(stmt, ast.Assign)}
    return Resolution(frozenset(names))
