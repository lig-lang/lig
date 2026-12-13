"""別のファイルの読み込み（仕様 11）。

起動したファイルから import をたどり、すべてのファイルを実行前に読んで検査する。
実行は、読み込まれたファイルから、import した順に（深さ優先で）行う（#36 M2）。
同じファイルは一度だけ読み、一度だけ実行する。互いに読み込み合うと Error。
"""

import os
import re

from . import ast
from .errors import LigError
from .lexer import SYMBOL_OPERATORS, decode_source, tokenize
from .parser import Parser
from .resolver import imported_scope, resolve

# `/` で区切った相対パス。各部分は ASCII の英数字と _ - . だけ（仕様 11、#36 M1）。
_PATH = re.compile(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*")


class Module:
    """1つのファイル。name は Error に示す名前（起動したファイルは None）。"""

    def __init__(self, path, name):
        self.path = path  # 実際のパス（同じファイルかを比べる。起動したファイルにはないこともある）
        self.name = name
        self.imports = []  # 直接読み込んだ Module（import した順、重なりなし）
        self.program = None
        self.interp = None  # 実行するときに入れる

    def exported_operator_names(self):
        """export した演算子のうち、語の名前のもの（式を読むときに要る）。"""
        names = {}
        for stmt in self.program.body:
            if isinstance(stmt, ast.OperatorDef) and stmt.exported:
                if stmt.symbol not in SYMBOL_OPERATORS:
                    names.setdefault(stmt.symbol, set()).add(stmt.fixity)
        return names

    def exported_names(self):
        """export した変数と関数の名前。"""
        variables, functions = set(), set()
        for stmt in self.program.body:
            if isinstance(stmt, ast.Assign) and stmt.exported:
                variables.add(stmt.name)
            elif isinstance(stmt, ast.FunctionDef) and stmt.exported:
                functions.add(stmt.name)
        return variables, functions


def _locate(e, name):
    if not e.located:
        e.file = name
        e.located = True


def _read_failure(e):
    if isinstance(e, (FileNotFoundError, NotADirectoryError)):
        return "file not found"
    if isinstance(e, IsADirectoryError):
        return "is a directory"
    if isinstance(e, PermissionError):
        return "permission denied"
    return (e.strerror or str(e) or "cannot read").lower()


class ModuleLoader:
    def __init__(self, main_path=None):
        self.main_path = os.path.realpath(main_path) if main_path is not None else None
        self.base = os.path.dirname(self.main_path) if self.main_path else os.getcwd()
        self.modules = {}  # 実際のパス → Module
        self.order = []  # 実行する順
        self.stack = []  # 読んでいる途中の Module（互いに読み込み合うのを見つける）

    def display(self, path):
        """起動したファイルの場所からの相対パス（#36 M4）。"""
        return os.path.relpath(path, self.base).replace(os.sep, "/")

    def load_main(self, source):
        return self.load(source, Module(self.main_path, None))

    def load(self, source, module):
        if module.path is not None:
            self.modules[module.path] = module
        self.stack.append(module)
        try:
            parser = Parser(tokenize(source))
            for path, line in parser.parse_imports():
                child = self.import_file(path, line, module)
                if child not in module.imports:
                    module.imports.append(child)
            variables, functions, operators = self.imported_names(module)
            for child in module.imports:
                parser.add_imported_operators({
                    name: fixities for name, fixities in child.exported_operator_names().items()
                    if name in operators
                })
            program = parser.parse_program()
            program.imports = [m.name for m in module.imports]
            program.imported_operators = operators
            resolve(program, imported_scope(variables, functions))
        except LigError as e:
            _locate(e, module.name)
            raise
        finally:
            self.stack.pop()
        module.program = program
        self.order.append(module)
        return module

    @staticmethod
    def imported_names(module):
        """読み込んだ名前を、変数・関数・演算子に分ける。

        読み込んだファイルどうしで名前が重なったときは、段に関係なく、import した順で
        先のファイルのものを使う（仕様 11、#36）。変数と関数は 名前 → ファイルの名前、
        演算子は語の名前の集まりを返す。同じ種類どうし（関数と関数、演算子と演算子）は、
        集合が違えば別の定義として、import した順に並べて使う。
        """
        first = {}
        for child in module.imports:
            child_vars, child_funcs = child.exported_names()
            for n in sorted(child_vars):
                first.setdefault(n, ("variable", child.name))
            for n in sorted(child_funcs):
                first.setdefault(n, ("function", child.name))
            for n in sorted(child.exported_operator_names()):
                first.setdefault(n, ("operator", child.name))
        variables = {n: f for n, (kind, f) in first.items() if kind == "variable"}
        functions = {n: f for n, (kind, f) in first.items() if kind == "function"}
        operators = {n for n, (kind, _) in first.items() if kind == "operator"}
        return variables, functions, operators

    def import_file(self, path, line, importer):
        if not _PATH.fullmatch(path) or not path.endswith(".lig"):
            raise LigError(
                f"cannot import {path!r}: write a relative path ending in .lig, using "
                "ASCII letters, digits, _ - . and /", line,
            )
        base = os.path.dirname(importer.path) if importer.path is not None else self.base
        # 書いたとおりに先頭から順にたどる。途中の要素がなければ、.. で打ち消す場合でも
        # Error にする（仕様 11、#98）。入出力の関数が OS にパスをたどらせるのと同じである。
        try:
            real = os.path.realpath(os.path.join(base, path), strict=True)
        except (OSError, ValueError) as e:
            raise LigError(f"cannot import {path}: {_read_failure(e)}", line) from None
        for i, m in enumerate(self.stack):
            if m.path == real:
                chain = [self.name_of(x) for x in self.stack[i:]] + [self.name_of(m)]
                raise LigError("import cycle: " + " -> ".join(chain), line)
        if real in self.modules:
            return self.modules[real]
        try:
            with open(real, "rb") as f:
                data = f.read()
        except (OSError, ValueError) as e:
            raise LigError(f"cannot import {path}: {_read_failure(e)}", line) from None
        name = self.display(real)
        try:
            source = decode_source(data)
        except LigError as e:
            _locate(e, name)
            raise
        return self.load(source, Module(real, name))

    def name_of(self, module):
        if module.name is not None:
            return module.name
        return os.path.basename(module.path) if module.path else "main"
