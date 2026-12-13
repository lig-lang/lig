"""実行前の検査：名前が変数か記号か関数かを、見える範囲ごとに決める（仕様 2・5）。

見える範囲は、ファイルの最上位と、それぞれの関数の中である（Issue #19 の 1）。

- ある範囲で一度でも `=` の左辺に来る名前は、その範囲で変数、それ以外の名前は
  記号である。実行前に決めるのはこの分類だけで、値のない変数を使った Error は、
  その文を実行したときに出す。
- 外の範囲で変数になっている名前は、関数の中でも外の変数を指す。関数の中から
  外の名前は読める。外の名前に `outer` なしで `=` を書くと実行前に Error
  （仕様 5、#45 の7）。外と同じ名前の変数を中だけで作ることもできない。
- `outer 名前 = 式` は、いちばん近い外側の範囲の変数を定め直す。`outer 関数名(値)
  = 式` は、外の関数に1つの値だけの定義を足す（メモ化）。外にない名前、読み込んだ
  名前、外の for の変数に `outer` を付けると実行前に Error。`outer` を付けた名前は、
  その範囲の変数・関数にはならない。
- `as` の名前と for の変数も、その範囲の変数として数える。外の変数と同じ名前は
  実行前に Error（仕様 5・7）。ただし、外の for の変数は、繰り返しの間だけ有効な
  変数なので「外の変数」に数えない（仕様 5、#28）。
- for の変数に同じ範囲で `=` も書くこと、入れ子の for で同じ名前を使うことは
  実行前に Error（仕様 7）。
- 組み込みの名前と関数の名前は、変数より上の段なので、`=` の左辺・`as` の名前・
  for の変数のどれにもできない（仕様 2）。
- 直接読み込んだファイルが export した名前は、ファイルの最上位のさらに外側の範囲
  （読み込んだ名前の範囲）に置く（仕様 11）。最上位で `=` を書いた名前は、自分の
  ファイルの変数になり、読み込んだ変数を隠す。関数の中で読み込んだ変数に `=` を
  書くと Error（読むだけ、#36 M10）。名前の段はファイルの中で当てはめるので、
  読み込んだ関数と同じ名前の変数は作れ、読み込んだ関数を隠す（#36 M9）。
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


@dataclass(slots=True, eq=False)
class Scope:
    """見える範囲。variables と functions は、この範囲で新しく作る名前。"""

    variables: frozenset
    functions: frozenset
    parent: "Scope | None"
    # variables のうち for の変数。内側の関数や演算子からは「外の変数」に数えない（仕様 5、#28）。
    loop_variables: frozenset = frozenset()
    # 読み込んだ名前の範囲か。owners は名前 → その名前を export したファイル（仕様 11）
    imported: bool = False
    owners: dict | None = None
    # 名前が最初に出た所（#88）。変数は 名前 → (種類, 行)、関数は 名前 → 行
    origins: dict | None = None
    function_lines: dict | None = None


# 名前の重なりの Error に書く、もう一方の所の種類（仕様 8、#88）
ASSIGNED = "assigned"
FOR_VARIABLE = "for variable"
ARGUMENT = "argument name"
FUNCTION = "function defined"


def where(kind, line):
    """名前の重なりの Error に足す、もう一方の行（仕様 8、#88）。"""
    return f" ({kind} on line {line})"


def _outer_origin(name, parent):
    """外の範囲の変数 name が作られた所。

    読み込んだ変数なら、行の代わりに export したファイルを示す（仕様 8・11、#88）。
    """
    s = _owner_of_variable(name, parent)
    if s is None:
        return ""
    if s.imported:
        return f" (variable of {s.owners[name]})"
    if not s.origins or name not in s.origins:
        return ""
    return where(*s.origins[name])


def _function_origin(name, parent, own=None):
    """関数 name が定義された所。own（この範囲の関数）を先に見る。"""
    if own is not None and name in own:
        return where(FUNCTION, own[name])
    s = _scope_of_function(name, parent)
    while s is not None and s.imported:
        s = _scope_of_function(name, s.parent)
    if s is None or not s.function_lines or name not in s.function_lines:
        return ""
    return where(FUNCTION, s.function_lines[name])


def imported_scope(variables=None, functions=None):
    """読み込んだファイルが export した名前の範囲。引数は 名前 → ファイルの名前。"""
    variables = variables or {}
    functions = functions or {}
    return Scope(
        frozenset(variables), frozenset(functions), None,
        imported=True, owners={**variables, **functions},
    )


def resolve(program, imported=None):
    imported = imported if imported is not None else imported_scope()
    program.scope = _build_scope(program.body, parent=imported, params=(), line=1)
    return program.scope


def _owner_of_variable(name, parent):
    """name が外の範囲の変数なら、それを持つ範囲を返す（for の変数は数えない）。"""
    s = parent
    while s is not None:
        if name in s.variables and name not in s.loop_variables:
            return s
        s = s.parent
    return None


def _build_scope(body, parent, params, line):
    found = _Found()
    _collect(body, found, active={})

    outer_vars = set()
    outer_funcs = set()
    s = parent
    while s is not None:
        # ファイルの最上位では、読み込んだ変数は自分の `=` で隠れる（仕様 11）。
        if not (s.imported and s is parent):
            outer_vars |= s.variables - s.loop_variables
        # 名前の段はファイルの中で当てはめる。読み込んだ関数は、自分のファイルの
        # 名前を縛らない（#36 M9）。
        if not s.imported:
            outer_funcs |= s.functions
        s = s.parent

    in_function = not (parent is not None and parent.imported)
    if in_function:
        for name, at in found.assigned.items():
            owner = _owner_of_variable(name, parent)
            if owner is not None and owner.imported:
                raise LigError(
                    f"{name!r} is a variable of {owner.owners[name]} and is read-only here", at
                )
            if owner is not None:
                # 外の名前に書くときは outer を付ける（仕様 5、#45 の7）
                raise LigError(
                    f"{name!r} is an outer variable; write 'outer {name} = …' to define it "
                    f"again outside{_outer_origin(name, parent)}", at,
                )
    for name, at in found.outer_assigned.items():
        _check_outer_variable(name, at, parent)
    for name, at in found.value_only().items():
        s = _scope_of_function(name, parent)
        if s is not None and s.imported:
            raise LigError(
                f"{name!r} is a function of {s.owners[name]}; a one-value definition "
                "cannot be added to an imported function", at,
            )
        if s is not None:
            raise LigError(
                f"{name!r} is an outer function; write 'outer {name}(…) = …' to add a "
                f"one-value definition to it{_function_origin(name, parent)}", at,
            )
    for name, at in found.outer_values.items():
        s = _scope_of_function(name, parent)
        if s is None:
            raise LigError(f"there is no outer function {name!r} for outer to add to", at)
        if s.imported:
            raise LigError(
                f"{name!r} is a function of {s.owners[name]}; a one-value definition "
                "cannot be added to an imported function", at,
            )

    for name in params:
        if name in RESERVED:
            raise LigError(f"{name!r} is a built-in name and cannot be an argument name", line)
        if name in outer_vars:
            raise LigError(
                f"the argument name {name!r} is already a variable outside the function"
                f"{_outer_origin(name, parent)}", line
            )
    for name, at in found.loop_names.items():
        if name in RESERVED:
            raise LigError(f"{name!r} is a built-in name and cannot be a for variable", at)
        if name in outer_funcs or name in found.functions:
            raise LigError(
                f"{name!r} is a function and cannot be a for variable"
                f"{_function_origin(name, parent, found.functions)}", at
            )
        if name in found.assigned:
            raise LigError(
                f"{name!r} is a for variable and cannot also be assigned with = "
                f"(assigned on line {found.assigned[name]})",
                at,
            )
        if name in outer_vars or name in params:
            other = _outer_origin(name, parent) if name in outer_vars else where(ARGUMENT, line)
            raise LigError(
                f"the for variable {name!r} is already a variable outside the loop{other}", at
            )
    for name, at in found.functions.items():
        if name in RESERVED:
            raise LigError(f"{name!r} is a built-in name and cannot be a function", at)
        if name in outer_vars or name in params or name in found.assigned or name in found.loop_names:
            if name in outer_vars:
                other = _outer_origin(name, parent)
            elif name in params:
                other = where(ARGUMENT, line)
            elif name in found.assigned:
                other = where(ASSIGNED, found.assigned[name])
            else:
                other = where(FOR_VARIABLE, found.loop_names[name])
            raise LigError(f"{name!r} is a variable and cannot also be a function{other}", at)
    all_funcs = outer_funcs | set(found.functions)
    for name, at in found.assigned.items():
        if name in all_funcs:
            raise LigError(
                f"{name!r} is a function and cannot be assigned with ="
                f"{_function_origin(name, parent, found.functions)}", at
            )
    for name in params:
        if name in all_funcs:
            raise LigError(
                f"the argument name {name!r} is a function"
                f"{_function_origin(name, parent, found.functions)}", line
            )

    own = (set(found.assigned) | set(found.loop_names) | set(params)) - outer_vars
    origins = {}
    for name in own:
        if name in params:
            origins[name] = (ARGUMENT, line)
        elif name in found.assigned:
            origins[name] = (ASSIGNED, found.assigned[name])
        else:
            origins[name] = (FOR_VARIABLE, found.loop_names[name])
    scope = Scope(
        frozenset(own), frozenset(found.functions), parent,
        loop_variables=frozenset(found.loop_names) - outer_vars,
        origins=origins, function_lines=dict(found.functions),
    )
    for fn in found.definitions:
        fn.scope = _build_scope(fn.body, parent=scope, params=fn.params, line=fn.line)
    return scope


def _scope_of_function(name, parent):
    """name を関数として持ついちばん近い外側の範囲。なければ None。"""
    s = parent
    while s is not None and name not in s.functions:
        s = s.parent
    return s


def _check_outer_variable(name, at, parent):
    """`outer 名前 = 式` の名前が、外側の範囲の変数かを確かめる（仕様 5、#45 の7）。"""
    owner = _owner_of_variable(name, parent)
    if owner is not None:
        if owner.imported:
            raise LigError(
                f"{name!r} is a variable of {owner.owners[name]} and is read-only here; "
                "outer cannot define it", at,
            )
        return
    s = parent
    while s is not None:
        if name in s.loop_variables:
            raise LigError(
                f"{name!r} is a for variable outside; outer cannot define it"
                f"{where(*s.origins[name])}", at
            )
        if name in s.functions:
            other = where(FUNCTION, s.function_lines[name]) if s.function_lines else ""
            raise LigError(f"{name!r} is a function and cannot be assigned with ={other}", at)
        s = s.parent
    raise LigError(
        f"there is no outer variable {name!r}; outer cannot make a new name outside", at
    )


class _Found:
    def __init__(self):
        self.outer_assigned = {}  # outer 名前 = 式
        self.outer_values = {}  # outer 関数名(値) = 式
        self.assigned = {}
        self.loop_names = {}
        self.functions = {}
        self.function_defs = set()  # function で定義した名前
        self.definitions = []

    def value_only(self):
        """1つの値だけの定義しかない関数の名前。"""
        return {n: at for n, at in self.functions.items() if n not in self.function_defs}


def _collect(body, found, active):
    """文の並びから、この範囲で作る名前を集める（中の関数の本体には入らない）。"""
    for stmt in body:
        if isinstance(stmt, ast.Assign) and stmt.outer:
            found.outer_assigned.setdefault(stmt.name, stmt.line)
        elif isinstance(stmt, ast.ValueDef) and stmt.outer:
            found.outer_values.setdefault(stmt.name, stmt.line)
        elif isinstance(stmt, ast.Assign):
            found.assigned.setdefault(stmt.name, stmt.line)
        elif isinstance(stmt, ast.FunctionDef):
            found.functions.setdefault(stmt.name, stmt.line)
            found.function_defs.add(stmt.name)
            found.definitions.append(stmt)
        elif isinstance(stmt, ast.ValueDef):
            found.functions.setdefault(stmt.name, stmt.line)
        elif isinstance(stmt, ast.OperatorDef):
            # 演算子の本体も、関数の本体と同じく1つの範囲になる（仕様 6）。
            if stmt.symbol in RESERVED:
                raise LigError(f"{stmt.symbol!r} is a built-in name and cannot be an operator", stmt.line)
            found.definitions.append(stmt)
        elif isinstance(stmt, ast.If):
            for _, branch in stmt.branches:
                _collect(branch, found, active)
            if stmt.orelse:
                _collect(stmt.orelse, found, active)
        elif isinstance(stmt, ast.While):
            _collect(stmt.body, found, active)
        elif isinstance(stmt, ast.For):
            names = [n for n in (stmt.key, stmt.name) if n is not None]
            for n in names:
                if n in active:
                    raise LigError(
                        f"the nested for reuses the variable {n!r}"
                        f"{where(FOR_VARIABLE, active[n])}", stmt.line
                    )
                found.loop_names.setdefault(n, stmt.line)
            _collect(stmt.body, found, {**active, **{n: stmt.line for n in names}})
