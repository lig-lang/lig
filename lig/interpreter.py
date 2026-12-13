"""実行：構文木をたどって計算する。"""

import io
import sys

from . import ast, numbers
from .builtins import (
    BUILTIN_CONSTANTS,
    BUILTIN_FUNCTIONS,
    FUTURE_BUILTINS,
    SET_NAMES,
    quote_str,
    resolve_position,
    slice_is_empty,
)
from .errors import LigError
from .lexer import SYMBOL_OPERATORS
from .modules import ModuleLoader
from .resolver import RESERVED
from .rng import LigRandom
from .values import NOTHING, Builtin, FuncRef, Sym, Vec, equal, type_name

class _BreakSignal(Exception):
    """break：いちばん内側の繰り返しを抜ける。"""


class _NextSignal(Exception):
    """next：いちばん内側の繰り返しの次の回へ進む。"""


class _ReturnSignal(Exception):
    """return：関数から値を返す（値がなければ NOTHING）。"""

    def __init__(self, value):
        self.value = value


# Python の再帰の上限。lig の関数の再帰は Python の再帰になるので、深くしておく。
# 仕様 5 は「少なくとも1万段」。50万にすると手元で約3万段まで動き、終わらない
# 再帰でも使うメモリは 250MB ほどで止まる。超えたら「入れ子が深すぎる」の Error。
RECURSION_LIMIT = 500_000


# 組み込みが扱う集合の組み合わせ（仕様 6）。ここに当たる利用者の定義は Error。
BUILTIN_HANDLED = {
    ("+", "infix"): {("num", "num"), ("str", "str")},
    ("-", "infix"): {("num", "num")},
    ("*", "infix"): {("num", "num"), ("str", "num"), ("func", "vec")},
    ("/", "infix"): {("num", "num")},
    ("%", "infix"): {("num", "num")},
    ("^", "infix"): {("num", "num")},
    ("+", "prefix"): {("num",)},
    ("-", "prefix"): {("num",)},
    ("<", "comparison"): {("num", "num"), ("str", "str")},
    (">", "comparison"): {("num", "num"), ("str", "str")},
    ("<=", "comparison"): {("num", "num"), ("str", "str")},
    (">=", "comparison"): {("num", "num"), ("str", "str")},
}


def builtin_handles(symbol, fixity, set_names):
    if fixity == "comparison" and symbol in ("==", "!="):
        return True  # == と != はすべての値どうしで組み込みが扱う（仕様 6）
    return tuple(set_names) in BUILTIN_HANDLED.get((symbol, fixity), ())


class Frame:
    """見える範囲（ファイルの最上位、または関数の1回の呼び出し）の実行時の状態。"""

    __slots__ = ("scope", "parent", "values", "definitions", "interp")

    def __init__(self, scope, parent, interp=None):
        self.scope = scope
        self.parent = parent  # 関数を書いた場所の外側（仕様 5）
        self.values = {}
        self.definitions = {}  # 関数の名前 → 定義の並び（定義した順）
        self.interp = interp  # この範囲のファイルを実行する Interpreter


class _ImportedValues:
    """読み込んだファイルが export した変数。読むたびに、そのファイルの今の値を見る。"""

    def __init__(self, owners):
        self.owners = owners  # 名前 → Module（import した順で最初のもの）

    def __contains__(self, name):
        m = self.owners.get(name)
        return m is not None and name in m.interp.top.values

    def __getitem__(self, name):
        return self.owners[name].interp.top.values[name]


def _sets_match(sets, values):
    return len(sets) == len(values) and all(type_name(v) == s for s, v in zip(sets, values))


def _exported_definitions(definitions, key_defs):
    """定義の並びから、export したものを選ぶ。

    1つの値だけの定義は、集合が合う export した定義に属するときだけ見える（#36 M8）。
    """
    exported = [d[1] for d in key_defs if d[0] == "function" and d[1].exported]
    out = []
    for d in definitions:
        if d[0] == "function":
            if d[1].exported:
                out.append(d)
        elif any(_sets_match(node.sets, d[1]) for node in exported):
            out.append(d)
    return out


def run_source(source, stdout=None, stderr=None, stdin=None, args=(), path=None):
    """ソースを実行する。Error のときは LigError を投げる。

    path は起動したファイルのパス。import の基準になる（ないときは今の場所）。

    入れ子が深すぎるときや値が大きすぎるときに Python が出す例外も、
    lig の Error として報告する（仕様 8）。
    """
    old_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(old_limit, RECURSION_LIMIT))
    try:
        loader = ModuleLoader(path)
        loader.load_main(source)
        rng = LigRandom()
        # 読み込んだファイルから、import した順に（深さ優先で）実行する（#36 M2）。
        for module in loader.order:
            module.interp = Interpreter(stdout, stderr, stdin, args, rng, module.name)
            module.interp.run(module.program, module.imports)
    except RecursionError:
        raise LigError("the program is nested too deeply") from None
    finally:
        sys.setrecursionlimit(old_limit)


def _is_terminal(stream):
    isatty = getattr(stream, "isatty", None)
    try:
        return bool(isatty and isatty())
    except (OSError, ValueError):
        return False


class Interpreter:
    def __init__(self, stdout=None, stderr=None, stdin=None, args=(), rng=None, file=None):
        self.stdout = stdout if stdout is not None else sys.stdout
        self.stderr = stderr if stderr is not None else sys.stderr
        # input はバイト列で読み、UTF-8 として確かめる（#36 I10）。
        if stdin is None:
            stdin = getattr(sys.stdin, "buffer", None) or io.BytesIO()
        self.stdin = stdin
        self.args = tuple(args)
        self.frame = None
        self.random = rng if rng is not None else LigRandom()
        # 標準出力が端末のときだけ、print・put のたびに出す。端末でなければためてよい（仕様 9、#57）。
        self.flush_each = _is_terminal(self.stdout)
        self.file = file  # Error に示すファイルの名前（起動したファイルは None）

    def run(self, program, imports=()):
        imported = self.imported_frame(program.scope.parent, imports)
        self.frame = Frame(program.scope, imported, self)
        self.top = self.frame
        self.operators = {}  # (記号, 置き方) → 定義の並び（書いた順）
        self.imported_operators = self.collect_imported_operators(
            imports, program.imported_operators
        )
        self.not_exported = {}  # 読み込んだファイルの、export していない関数の名前
        for m in imports:
            for stmt in m.program.body:
                if isinstance(stmt, ast.FunctionDef) and not stmt.exported:
                    self.not_exported.setdefault(stmt.name, m.name)
        try:
            self.register_operators(program.body)
        except LigError as e:
            self.locate(e, None)
            raise
        self.execute_block(program.body)

    def imported_frame(self, scope, imports):
        """直接読み込んだファイルが export した名前の範囲（仕様 11）。"""
        frame = Frame(scope, None, self)
        owners = {}
        for m in imports:
            top = m.interp.top
            for stmt in m.program.body:
                if isinstance(stmt, ast.Assign) and stmt.exported and stmt.name in scope.variables:
                    owners.setdefault(stmt.name, m)
            for name, defs in top.definitions.items():
                if name not in scope.functions:
                    continue  # 先に読み込んだファイルの変数が使われる名前（#36）
                chosen = _exported_definitions(defs, defs)
                if chosen:
                    frame.definitions.setdefault(name, []).extend(chosen)
        frame.values = _ImportedValues(owners)
        return frame

    @staticmethod
    def collect_imported_operators(imports, names):
        """読み込んだ演算子を、import した順に、その中の定義順で並べる（仕様 11）。

        語の名前の演算子は、ファイルどうしの重なりで先のファイルの変数や関数に
        隠れたもの（names にないもの）を除く（#36）。組み込みの記号は名前と重ならない。
        """
        found = {}
        for m in imports:
            for key, defs in m.interp.operators.items():
                if key[0] not in SYMBOL_OPERATORS and key[0] not in names:
                    continue
                chosen = _exported_definitions(defs, defs)
                if chosen:
                    found.setdefault(key, []).extend(chosen)
        return found

    def locate(self, e, line):
        """Error に、どのファイルの何行目かを入れる。いちばん内側で一度だけ決める。"""
        if not e.located:
            if e.line is None:
                e.line = line
            e.file = self.file
            e.located = True

    def register_operators(self, body):
        """演算子の定義を、実行前に書いた順にまとめて登録する（仕様 6）。

        1つの値だけの定義の左辺の引数と右辺も、ここで計算する（仕様 6）。
        """
        for stmt in body:
            try:
                if isinstance(stmt, ast.OperatorDef):
                    if builtin_handles(stmt.symbol, stmt.fixity, stmt.sets):
                        raise LigError(
                            f"the built-in operator {stmt.symbol} already handles "
                            f"({', '.join(stmt.sets)}) and cannot be redefined"
                        )
                    self.operators.setdefault((stmt.symbol, stmt.fixity), []).append(
                        ("function", stmt, self.top)
                    )
                elif isinstance(stmt, ast.OpValueDef):
                    operands = [self.value(e) for e in stmt.operands]
                    if builtin_handles(stmt.symbol, stmt.fixity, [type_name(v) for v in operands]):
                        raise LigError(
                            f"a one-value definition of {stmt.symbol} overlaps the built-in operator"
                        )
                    result = self.value(stmt.value)
                    if stmt.fixity == "comparison" and not isinstance(result, bool):
                        raise LigError(f"a comparison must be bool, got {type_name(result)}")
                    self.operators.setdefault((stmt.symbol, stmt.fixity), []).append(
                        ("value", operands, result)
                    )
            except LigError as e:
                self.locate(e, stmt.line)
                raise

    def operator_definitions(self, key):
        """自分のファイルの定義、次に読み込んだファイルの定義（仕様 11）。"""
        own = self.operators.get(key, ())
        imported = self.imported_operators.get(key, ())
        return [*own, *imported] if imported else own

    def call_operator(self, symbol, fixity, operands):
        """利用者の演算子の定義を選んで使う（仕様 6、#45 の1）。

        まず1つの値だけの定義から値がぴったり合うものを、なければ集合で受ける定義
        から集合が合うものを、それぞれ先に定義したものから探す。
        """
        definitions = self.operator_definitions((symbol, fixity))
        for definition in definitions:
            if definition[0] == "value":
                _, values, result = definition
                if len(values) == len(operands) and all(
                    equal(a, b) for a, b in zip(operands, values)
                ):
                    return result
        for definition in definitions:
            if definition[0] == "value":
                continue
            _, node, frame = definition
            bound = self.bind(node, operands, {})
            if bound is not None:
                return self.invoke(node, frame, bound)
        shown = ", ".join(type_name(v) for v in operands)
        raise LigError(f"no definition of the {fixity} operator {symbol} matches ({shown})")

    def has_operator(self, symbol, fixity):
        key = (symbol, fixity)
        return bool(self.operators.get(key) or self.imported_operators.get(key))

    # 文

    def execute_block(self, body):
        for stmt in body:
            self.execute(stmt)

    def execute(self, stmt):
        try:
            if isinstance(stmt, ast.Assign):
                if stmt.outer:
                    self.assign_outer(stmt.name, self.value(stmt.value))
                else:
                    self.assign(stmt.name, self.value(stmt.value))
            elif isinstance(stmt, ast.ExprStmt):
                self.evaluate(stmt.expr)
            elif isinstance(stmt, ast.If):
                self.execute_if(stmt)
            elif isinstance(stmt, ast.While):
                self.execute_while(stmt)
            elif isinstance(stmt, ast.For):
                self.execute_for(stmt)
            elif isinstance(stmt, ast.Break):
                raise _BreakSignal
            elif isinstance(stmt, ast.Next):
                raise _NextSignal
            elif isinstance(stmt, ast.FunctionDef):
                self.define(stmt.name, ("function", stmt, self.frame))
            elif isinstance(stmt, ast.ValueDef):
                # 左辺の引数も右辺も、その場で計算する（仕様 5）。
                args = self.eval_Vector(stmt.args)
                definition = ("value", args.items, self.value(stmt.value))
                if stmt.outer:
                    self.define_outer(stmt.name, definition)
                else:
                    self.define(stmt.name, definition)
            elif isinstance(stmt, (ast.OperatorDef, ast.OpValueDef)):
                pass  # 実行前に登録済み
            elif isinstance(stmt, ast.Return):
                raise _ReturnSignal(NOTHING if stmt.value is None else self.value(stmt.value))
            else:
                raise LigError(f"unknown statement {type(stmt).__name__}")
        except LigError as e:
            self.locate(e, stmt.line)
            raise
        except (OverflowError, MemoryError):
            e = LigError("the value is too large", stmt.line)
            self.locate(e, stmt.line)
            raise e from None
        except RecursionError:
            e = LigError("the program is nested too deeply", stmt.line)
            self.locate(e, stmt.line)
            raise e from None

    def execute_if(self, stmt):
        for condition, body in stmt.branches:
            if self.truth(self.value(condition), condition.line):
                self.execute_block(body)
                return
        if stmt.orelse is not None:
            self.execute_block(stmt.orelse)

    def execute_while(self, stmt):
        while self.truth(self.value(stmt.condition), stmt.condition.line):
            try:
                self.execute_block(stmt.body)
            except _BreakSignal:
                break
            except _NextSignal:
                continue

    def execute_for(self, stmt):
        target = self.value(stmt.iterable)
        if isinstance(target, Vec):
            pairs = zip(target.names, target.items)
        elif isinstance(target, str):
            pairs = ((None, ch) for ch in target)
        else:
            raise LigError(f"for can go through vec or str, got {type_name(target)}", stmt.iterable.line)
        try:
            for index, (name, item) in enumerate(pairs):
                if stmt.key is not None:
                    # 名前があれば名前の str、なければ番号（仕様 7、#41）
                    key = name if name is not None else index
                    self.frame.values[stmt.key] = key
                self.frame.values[stmt.name] = item
                try:
                    self.execute_block(stmt.body)
                except _BreakSignal:
                    break
                except _NextSignal:
                    continue
        finally:
            # 繰り返しが終わった後は使えない（仕様 7）：値をなくす。
            for n in (stmt.key, stmt.name):
                if n is not None:
                    self.frame.values.pop(n, None)

    def assign(self, name, value):
        if name in RESERVED:
            raise LigError(f"{name!r} is a built-in name and cannot be a variable")
        # outer なしの `=` は今の範囲の変数を定める。外の名前への `=` は、実行前の
        # 検査で Error になっている（仕様 5、#45 の7）。
        self.frame.values[name] = value

    def assign_outer(self, name, value):
        """`outer 名前 = 式`：いちばん近い外側の範囲で名前を定め直す（仕様 5、#45 の7）。"""
        f = self.frame.parent
        while name not in f.scope.variables or name in f.scope.loop_variables:
            f = f.parent
        f.values[name] = value

    def define(self, name, definition):
        """関数の定義を、今の範囲に足す。定義の文を実行した時点で有効になる（仕様 5）。"""
        self.frame.definitions.setdefault(name, []).append(definition)

    def define_outer(self, name, definition):
        """`outer 関数名(値) = 式`：外の関数に定義を足す（メモ化、仕様 5、#45 の7）。"""
        f = self.frame.parent
        while name not in f.scope.functions:
            f = f.parent
        f.definitions.setdefault(name, []).append(definition)

    def definitions_of(self, ref):
        """ref.frame から外へ、その名前の定義を内側の範囲から順に集める。"""
        found = []
        f = ref.frame
        while f is not None:
            if ref.name in f.scope.functions:
                found.extend(f.definitions.get(ref.name, ()))
            f = f.parent
        return found

    # 式

    def value(self, node):
        """式を計算し、値を返す。何も返さない結果を使うと Error。"""
        v = self.evaluate(node)
        if v is NOTHING:
            raise LigError("the expression returned nothing", node.line)
        return v

    def evaluate(self, node):
        try:
            method = getattr(self, "eval_" + type(node).__name__)
        except AttributeError:
            raise LigError(f"cannot evaluate {type(node).__name__}", node.line)
        try:
            return method(node)
        except LigError as e:
            if e.line is None:
                e.line = node.line
            raise

    def eval_Number(self, node):
        return node.value

    def eval_String(self, node):
        return node.value

    def eval_Name(self, node):
        name = node.name
        # 名前の順番（仕様 2）：組み込み → 利用者の演算子 → 関数 → 変数 → 記号
        if name in BUILTIN_FUNCTIONS:
            return BUILTIN_FUNCTIONS[name]
        if name in BUILTIN_CONSTANTS:
            return BUILTIN_CONSTANTS[name]
        if name in SET_NAMES:
            raise LigError(f"the set name {name!r} cannot be used as a value")
        if name in FUTURE_BUILTINS:
            raise LigError(f"{name!r} is not implemented yet")
        f = self.frame
        while f is not None:
            if f is not self.frame and name in f.scope.loop_variables:
                # 外の for の変数は、関数や演算子の中からは見えない（仕様 5、#28）
                f = f.parent
                continue
            if name in f.scope.functions:
                ref = FuncRef(f, name)
                if not self.definitions_of(ref):
                    raise LigError(f"the function {name!r} is not defined yet")
                return ref
            if name in f.scope.variables:
                if name not in f.values:
                    raise LigError(f"the variable {name!r} has no value yet")
                return f.values[name]
            f = f.parent
        return Sym(name)

    def eval_Vector(self, node):
        items, names = [], []
        seen = set()

        def add(value, name=None):
            if name is not None:
                if name in seen:
                    raise LigError(f"duplicate element name {quote_str(name)}")
                seen.add(name)
            items.append(value)
            names.append(name)

        for el in node.elements:
            if isinstance(el, ast.Item):
                name = None
                if el.label is not None:
                    label = self.value(el.label)
                    # 要素の名前は str だけ（仕様 4、#41）
                    if not isinstance(label, str):
                        hint = ""
                        if isinstance(label, Sym):
                            hint = f'; write "{label.name}": to use it as a name'
                        raise LigError(
                            f"an element name must be str, got {type_name(label)}{hint}", el.line
                        )
                    name = label
                add(self.value(el.value), name)
            elif isinstance(el, ast.Spread):
                v = self.value(el.value)
                if isinstance(v, Vec):
                    for item, name in zip(v.items, v.names):
                        add(item, name)
                elif isinstance(v, str):
                    for ch in v:
                        add(ch)
                else:
                    raise LigError(f"... cannot spread {type_name(v)}", el.line)
            elif isinstance(el, ast.Range):
                for d in self.range_values(el):
                    add(d)
        return Vec(tuple(items), tuple(names))

    def range_values(self, el):
        start, end = self.value(el.start), self.value(el.end)
        for v in (start, end):
            if not numbers.is_int(v):
                raise numbers.integer_error("both ends of ..", v, "integers", el.line)
        # 小さい方から大きい方へだけ。始めが終わりより大きければ空（仕様 4、#45 の3）。
        if start > end:
            return []
        if end - start >= 10**9:  # 作れない大きさは、処理系の限界として Error にする
            raise LigError("the range is too large", el.line)
        return list(range(start, end + 1))

    def eval_Index(self, node):
        target = self.value(node.target)
        if not isinstance(target, (Vec, str)):
            raise LigError(f"cannot index {type_name(target)}")
        if isinstance(node.index, ast.Range):
            return self.slice(target, node.index)
        key = self.value(node.index)
        if isinstance(key, str):
            # 名前は str で指す（仕様 4、#41）
            if not isinstance(target, Vec):
                raise LigError(f"a str has no element named {quote_str(key)}")
            i = target.index_of_name(key)
            if i is None:
                raise LigError(f"no element named {quote_str(key)}")
            return target.items[i]
        if type_name(key) != "num":
            hint = ""
            if isinstance(key, Sym):
                hint = f'; write ["{key.name}"] to take an element by name'
            raise LigError(f"an index must be num or str, got {type_name(key)}{hint}")
        i = resolve_position(target, key)
        return target.items[i] if isinstance(target, Vec) else target[i]

    def slice(self, target, rng):
        start, end = self.value(rng.start), self.value(rng.end)
        for v in (start, end):
            if not numbers.is_int(v):
                raise numbers.integer_error("both ends of ..", v, "integers")
        # 後ろから数える番号を直した後で、始めが終わりより大きければ空。このときは
        # 番号が範囲の外でも、どれほど大きくても Error にしない（仕様 4、#45 の3）。
        if slice_is_empty(target, start, end):
            positions = range(0)
        else:
            i = resolve_position(target, start)
            j = resolve_position(target, end)
            positions = range(i, j + 1)
        if isinstance(target, str):
            return "".join(target[p] for p in positions)
        return Vec(
            tuple(target.items[p] for p in positions),
            tuple(target.names[p] for p in positions),
        )

    def eval_Call(self, node):
        func = self.value(node.func)
        args = self.eval_Vector(node.args)
        return self.call(func, args)

    def call(self, func, args):
        if isinstance(func, FuncRef):
            return self.call_user(func, args)
        if not isinstance(func, Builtin):
            if isinstance(func, Sym) and func.name in self.not_exported:
                raise LigError(f"{func.name!r} is not exported by {self.not_exported[func.name]}")
            raise LigError(f"cannot call {type_name(func)}")
        named = {}
        positional = []
        for name, item in zip(args.names, args.items):
            if name is None:
                if named:
                    raise LigError("arguments without names must come before named ones")
                positional.append(item)
            else:
                named[name] = item
        if not func.named:
            if named:
                raise LigError(f"{func.name} does not take named arguments")
            return func.impl(self, positional)
        for name in named:
            if name not in func.named:
                allowed = ", ".join(quote_str(n) for n in func.named)
                raise LigError(f"{func.name} does not take the named argument {quote_str(name)} (it takes {allowed})")
        return func.impl(self, positional, named)

    def call_user(self, ref, args):
        """定義を選んで呼ぶ（仕様 5、#45 の1）。

        まず1つの値だけの定義から値がぴったり合うものを、なければ集合で受ける定義
        から集合が合うものを、それぞれ先に定義したもの（内側の範囲から）から探す。
        """
        positional, named = [], {}
        for name, item in zip(args.names, args.items):
            if name is None:
                if named:
                    raise LigError("arguments without names must come before named ones")
                positional.append(item)
            else:
                named[name] = item
        definitions = self.definitions_of(ref)
        if not named:
            for definition in definitions:
                if definition[0] == "value":
                    _, values, result = definition
                    if len(values) == len(positional) and all(
                        equal(a, b) for a, b in zip(positional, values)
                    ):
                        return result
        for definition in definitions:
            if definition[0] == "value":
                continue
            _, node, frame = definition
            bound = self.bind(node, positional, named)
            if bound is not None:
                return self.invoke(node, frame, bound)
        shown = [type_name(v) for v in positional] + [f"{quote_str(k)}: {type_name(v)}" for k, v in named.items()]
        raise LigError(f"no definition of {ref.name} matches ({', '.join(shown)})")

    @staticmethod
    def bind(node, positional, named):
        """引数を as の名前に当てはめる。数・名前・集合が合わなければ None。"""
        if len(positional) + len(named) != len(node.params):
            return None
        bound = dict(zip(node.params, positional))
        for name, item in named.items():
            if name not in node.params or name in bound:
                return None
            bound[name] = item
        for param, set_name in zip(node.params, node.sets):
            if type_name(bound[param]) != set_name:
                return None
        return bound

    def invoke(self, node, frame, bound):
        if frame.interp is not self:
            # 別のファイルの関数・演算子は、そのファイルの中で実行する（仕様 11）
            return frame.interp.invoke(node, frame, bound)
        saved = self.frame
        self.frame = Frame(node.scope, frame, self)
        self.frame.values.update(bound)
        try:
            self.execute_block(node.body)
        except _ReturnSignal as r:
            return r.value
        finally:
            self.frame = saved
        return NOTHING

    def eval_OpCall(self, node):
        operands = [self.value(e) for e in node.operands]
        return self.call_operator(node.symbol, node.fixity, operands)

    def eval_Unary(self, node):
        v = self.value(node.operand)
        if type_name(v) != "num" and self.has_operator(node.op, "prefix"):
            return self.call_operator(node.op, "prefix", [v])
        if type_name(v) != "num":
            raise LigError(f"prefix {node.op} needs num, got {type_name(v)}")
        return numbers.negate(v) if node.op == "-" else v

    def eval_Binary(self, node):
        a = self.value(node.left)
        b = self.value(node.right)
        return self.binary(node.op, a, b)

    def binary(self, op, a, b):
        ta, tb = type_name(a), type_name(b)
        if not builtin_handles(op, "infix", (ta, tb)) and self.has_operator(op, "infix"):
            return self.call_operator(op, "infix", [a, b])
        if ta == "num" and tb == "num":
            if op == "+":
                return numbers.add(a, b)
            if op == "-":
                return numbers.sub(a, b)
            if op == "*":
                return numbers.mul(a, b)
            if op == "^":
                result = numbers.power(a, b)
                if result is None:
                    raise LigError("0 raised to a negative power (division by zero)")
                return result
            result = numbers.div(a, b) if op == "/" else numbers.mod(a, b)
            if result is None:
                raise LigError("division by zero")
            return result
        if op == "+" and ta == "str" and tb == "str":
            return a + b
        if op == "*" and ta == "str" and tb == "num":
            if not numbers.is_int(b) or b < 0:
                raise numbers.integer_error("the count of str * n", b, "a non-negative integer")
            if len(a) * b > 10**9:
                raise LigError("the str would be too long")
            return a * b
        if op == "*" and ta == "func":
            if tb != "vec":
                raise LigError(f"a func can be multiplied only by vec, got {tb}")
            return self.call(a, b)
        raise LigError(f"no operator {op} for {ta} and {tb}")

    def eval_Compare(self, node):
        left = self.value(node.operands[0])
        for op, operand in zip(node.ops, node.operands[1:]):
            right = self.value(operand)
            if not self.compare(op, left, right):
                return False
            left = right
        return True

    def compare(self, op, a, b):
        if op == "==":
            return equal(a, b)
        if op == "!=":
            return not equal(a, b)
        ta, tb = type_name(a), type_name(b)
        if not builtin_handles(op, "comparison", (ta, tb)) and self.has_operator(op, "comparison"):
            # comparison で定義した比較は、必ず bool を返す（仕様 6）
            result = self.call_operator(op, "comparison", [a, b])
            if not isinstance(result, bool):
                got = "nothing" if result is NOTHING else type_name(result)
                raise LigError(f"the comparison {op} must return bool, got {got}")
            return result
        if op not in ("<", ">", "<=", ">="):
            # 利用者の比較の記号・言葉で、まだ登録していない（#91）
            raise LigError(f"cannot compare {ta} and {tb} with {op}")
        if ta == tb == "num":
            c = numbers.compare(a, b)
        elif ta == tb == "str":
            c = (a > b) - (a < b)
        else:
            raise LigError(f"cannot compare {ta} and {tb} with {op}")
        return {"<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]

    def truth(self, v, line=None):
        """条件に使える値は bool と、0・1 だけ（仕様 7）。"""
        if isinstance(v, bool):
            return v
        if numbers.is_int(v):  # 実数の 0.0・1.0 は使えない（#57）
            if v == 0:
                return False
            if v == 1:
                return True
        raise LigError(f"a condition must be bool, 0 or 1, got {type_name(v)}", line)

    def eval_Logical(self, node):
        left = self.truth(self.value(node.left))
        if node.op == "and" and not left:
            return False
        if node.op == "or" and left:
            return True
        return self.truth(self.value(node.right))

    def eval_Not(self, node):
        return not self.truth(self.value(node.operand))
