"""実行：構文木をたどって計算する。"""

import random
import sys

from . import ast, numbers
from .builtins import (
    BUILTIN_CONSTANTS,
    BUILTIN_FUNCTIONS,
    FUTURE_BUILTINS,
    SET_NAMES,
    resolve_position,
)
from .errors import LigError
from .parser import KEYWORDS, parse
from .resolver import resolve
from .values import NOTHING, Builtin, Sym, Vec, equal, type_name

class _BreakSignal(Exception):
    """break：いちばん内側の繰り返しを抜ける。"""


class _NextSignal(Exception):
    """next：いちばん内側の繰り返しの次の回へ進む。"""


RESERVED = (
    set(BUILTIN_FUNCTIONS) | SET_NAMES | set(BUILTIN_CONSTANTS)
    | FUTURE_BUILTINS | KEYWORDS | {"and", "or", "not"}
)


def run_source(source, stdout=None):
    """ソースを実行する。Error のときは LigError を投げる。

    入れ子が深すぎるときや値が大きすぎるときに Python が出す例外も、
    lig の Error として報告する（仕様 8）。
    """
    try:
        program = parse(source)
        resolution = resolve(program)
        Interpreter(stdout, resolution.variables).run(program)
    except RecursionError:
        raise LigError("the program is nested too deeply") from None


class Interpreter:
    def __init__(self, stdout=None, variable_names=frozenset()):
        self.stdout = stdout if stdout is not None else sys.stdout
        self.variable_names = variable_names  # 実行前に決めた変数の名前
        self.variables = {}
        self.random = random.Random()

    def run(self, program):
        self.execute_block(program.body)

    # 文

    def execute_block(self, body):
        for stmt in body:
            self.execute(stmt)

    def execute(self, stmt):
        try:
            if isinstance(stmt, ast.Assign):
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
            else:
                raise LigError(f"unknown statement {type(stmt).__name__}")
        except LigError as e:
            if e.line is None:
                e.line = stmt.line
            raise
        except (OverflowError, MemoryError):
            raise LigError("the value is too large", stmt.line) from None
        except RecursionError:
            raise LigError("the program is nested too deeply", stmt.line) from None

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
                    # 名前があれば記号、なければ番号（Issue #21 の A2、仮）
                    key = Sym(name) if name is not None else numbers.CONTEXT.create_decimal(index)
                    self.variables[stmt.key] = key
                self.variables[stmt.name] = item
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
                    self.variables.pop(n, None)

    def assign(self, name, value):
        if name in RESERVED:
            raise LigError(f"{name!r} is a built-in name and cannot be a variable")
        self.variables[name] = value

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
        if name in self.variable_names:
            if name not in self.variables:
                raise LigError(f"the variable {name!r} has no value yet")
            return self.variables[name]
        return Sym(name)

    def eval_Vector(self, node):
        items, names = [], []
        seen = set()

        def add(value, name=None):
            if name is not None:
                if name in seen:
                    raise LigError(f"duplicate element name {name!r}")
                seen.add(name)
            items.append(value)
            names.append(name)

        for el in node.elements:
            if isinstance(el, ast.Item):
                name = None
                if el.label is not None:
                    label = self.value(el.label)
                    if not isinstance(label, Sym):
                        raise LigError(
                            f"an element name must be sym, got {type_name(label)}", el.line
                        )
                    name = label.name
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
            if type_name(v) != "dec" or not numbers.is_integer(v):
                raise LigError("both ends of .. must be integers", el.line)
        a, b = numbers.to_int(start), numbers.to_int(end)
        if a is None or b is None:
            raise LigError("the range is too large", el.line)
        step = 1 if a <= b else -1
        return [numbers.CONTEXT.create_decimal(i) for i in range(a, b + step, step)]

    def eval_Index(self, node):
        target = self.value(node.target)
        if not isinstance(target, (Vec, str)):
            raise LigError(f"cannot index {type_name(target)}")
        if isinstance(node.index, ast.Range):
            return self.slice(target, node.index)
        key = self.value(node.index)
        if isinstance(key, Sym):
            if not isinstance(target, Vec):
                raise LigError(f"a str has no element named {key.name}")
            i = target.index_of_name(key.name)
            if i is None:
                raise LigError(f"no element named {key.name}")
            return target.items[i]
        if type_name(key) != "dec":
            raise LigError(f"an index must be dec or a name, got {type_name(key)}")
        i = resolve_position(target, key)
        return target.items[i] if isinstance(target, Vec) else target[i]

    def slice(self, target, rng):
        start, end = self.value(rng.start), self.value(rng.end)
        for v in (start, end):
            if type_name(v) != "dec":
                raise LigError(f"both ends of .. must be integers, got {type_name(v)}")
        i = resolve_position(target, start)
        j = resolve_position(target, end)
        step = 1 if i <= j else -1
        positions = range(i, j + step, step)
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
        if not isinstance(func, Builtin):
            raise LigError(f"cannot call {type_name(func)}")
        if any(name is not None for name in args.names):
            raise LigError(f"{func.name} does not take named arguments")
        return func.impl(self, list(args.items))

    def eval_Unary(self, node):
        v = self.value(node.operand)
        if type_name(v) != "dec":
            raise LigError(f"prefix {node.op} needs dec, got {type_name(v)}")
        return numbers.negate(v) if node.op == "-" else v

    def eval_Binary(self, node):
        a = self.value(node.left)
        b = self.value(node.right)
        return self.binary(node.op, a, b)

    def binary(self, op, a, b):
        ta, tb = type_name(a), type_name(b)
        if ta == "dec" and tb == "dec":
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
        if op == "*" and ta == "str" and tb == "dec":
            if not numbers.is_integer(b) or b < 0:
                raise LigError("a str can be repeated only by a non-negative integer")
            n = numbers.to_int(b)
            if n is None:
                raise LigError("the value is too large")
            return a * n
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
        if ta == tb == "dec":
            c = numbers.compare(a, b)
            if c is None:
                return False
        elif ta == tb == "str":
            c = (a > b) - (a < b)
        else:
            raise LigError(f"cannot compare {ta} and {tb} with {op}")
        return {"<": c < 0, ">": c > 0, "<=": c <= 0, ">=": c >= 0}[op]

    def truth(self, v, line=None):
        """条件に使える値は bool と、0・1 だけ（仕様 7）。"""
        if isinstance(v, bool):
            return v
        if type_name(v) == "dec" and v.is_finite():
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
