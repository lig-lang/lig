"""構文解析：字句の並びから構文木を作る。"""

from . import ast
from .errors import LigError
from .lexer import tokenize

# 後の段階で使う語。第1段階では文として受け付けない。
KEYWORDS = {
    "if", "elif", "else", "while", "for", "in", "break", "next",
    "return", "function", "operator", "import", "as",
}

COMPARE_OPS = {"==", "!=", "<", ">", "<=", ">="}


def parse(source):
    return Parser(tokenize(source)).parse_program()


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    # 字句の読み進め

    @property
    def tok(self):
        return self.tokens[self.pos]

    def advance(self):
        t = self.tokens[self.pos]
        self.pos += 1
        return t

    def at(self, kind, value=None):
        t = self.tok
        return t.kind == kind and (value is None or t.value == value)

    def at_op(self, *ops):
        return self.tok.kind == "OP" and self.tok.value in ops

    def expect(self, kind, value=None):
        if not self.at(kind, value):
            self.error(f"expected {value or kind}, found {self.describe(self.tok)}")
        return self.advance()

    def error(self, message, line=None):
        raise LigError(message, self.tok.line if line is None else line)

    @staticmethod
    def describe(t):
        if t.kind in ("NEWLINE", "INDENT", "DEDENT", "EOF"):
            return {"NEWLINE": "end of line", "INDENT": "indentation",
                    "DEDENT": "end of block", "EOF": "end of file"}[t.kind]
        if t.kind == "STRING":
            return "a string"
        if t.kind == "NUMBER":
            return "a number"
        return repr(t.value)

    # 文

    def parse_program(self):
        body = []
        while not self.at("EOF"):
            if self.at("NEWLINE"):
                self.advance()
                continue
            if self.at("INDENT"):
                self.error("unexpected indentation (blocks are not implemented yet)")
            line = self.tok.line
            try:
                body.append(self.parse_statement())
            except RecursionError:
                raise LigError("the program is nested too deeply", line) from None
        return ast.Program(body, line=1)

    def parse_statement(self):
        t = self.tok
        if t.kind == "NAME" and t.value in KEYWORDS:
            self.error(f"{t.value!r} is not implemented yet")
        expr = self.parse_expression()
        if self.at_op("="):
            line = self.tok.line
            self.advance()
            value = self.parse_expression()
            self.end_statement()
            if isinstance(expr, ast.Name):
                return ast.Assign(expr.name, value, line=line)
            if isinstance(expr, ast.Index):
                self.error("cannot assign to an element; use set(a, n, v)", line)
            if isinstance(expr, ast.Call):
                self.error("function definitions are not implemented yet", line)
            self.error("invalid left side of =", line)
        self.end_statement()
        return ast.ExprStmt(expr, line=t.line)

    def end_statement(self):
        if self.at("NEWLINE"):
            self.advance()
        elif not self.at("EOF"):
            self.error(f"unexpected {self.describe(self.tok)}")

    # 式（弱いものから強いものへ。仕様 6 の順番）

    def parse_expression(self):
        return self.parse_or()

    def parse_or(self):
        left = self.parse_and()
        while self.at_op("or"):
            line = self.advance().line
            left = ast.Logical("or", left, self.parse_and(), line=line)
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.at_op("and"):
            line = self.advance().line
            left = ast.Logical("and", left, self.parse_not(), line=line)
        return left

    def parse_not(self):
        if self.at_op("not"):
            line = self.advance().line
            return ast.Not(self.parse_not(), line=line)
        return self.parse_compare()

    def parse_compare(self):
        first = self.parse_additive()
        ops, operands = [], [first]
        while self.tok.kind == "OP" and self.tok.value in COMPARE_OPS:
            ops.append(self.advance().value)
            operands.append(self.parse_additive())
        if not ops:
            return first
        return ast.Compare(ops, operands, line=first.line)

    def parse_additive(self):
        left = self.parse_multiplicative()
        while self.at_op("+", "-"):
            t = self.advance()
            left = ast.Binary(t.value, left, self.parse_multiplicative(), line=t.line)
        return left

    def parse_multiplicative(self):
        left = self.parse_unary()
        while self.at_op("*", "/", "%"):
            t = self.advance()
            left = ast.Binary(t.value, left, self.parse_unary(), line=t.line)
        return left

    def parse_unary(self):
        if self.at_op("+", "-"):
            t = self.advance()
            return ast.Unary(t.value, self.parse_unary(), line=t.line)
        return self.parse_power()

    def parse_power(self):
        base = self.parse_postfix()
        if self.at_op("^"):
            t = self.advance()
            # 右から結合する。右側には前置きの + - も書ける。
            exponent = self.parse_unary()
            return ast.Binary("^", base, exponent, line=t.line)
        return base

    def parse_postfix(self):
        expr = self.parse_primary()
        while True:
            if self.at("DELIM", "["):
                line = self.advance().line
                index = self.parse_index()
                self.expect("DELIM", "]")
                expr = ast.Index(expr, index, line=line)
            elif self.at("DELIM", "("):
                line = self.advance().line
                elements = self.parse_elements(")")
                expr = ast.Call(expr, ast.Vector(elements, line=line), line=line)
            else:
                return expr

    def parse_index(self):
        start = self.parse_expression()
        if self.at_op(".."):
            line = self.advance().line
            return ast.Range(start, self.parse_expression(), line=line)
        return start

    def parse_primary(self):
        t = self.tok
        if t.kind == "NUMBER":
            self.advance()
            return ast.Number(t.value, line=t.line)
        if t.kind == "STRING":
            self.advance()
            return ast.String(t.value, line=t.line)
        if t.kind == "NAME":
            if t.value in KEYWORDS:
                self.error(f"{t.value!r} is not implemented yet")
            self.advance()
            return ast.Name(t.value, line=t.line)
        if t.kind == "DELIM" and t.value == "[":
            self.advance()
            return ast.Vector(self.parse_elements("]"), line=t.line)
        if t.kind == "DELIM" and t.value == "(":
            self.advance()
            expr = self.parse_expression()
            self.expect("DELIM", ")")
            return expr
        if t.kind == "DELIM" and t.value in "{}":
            self.error("{ } is reserved and has no use yet")
        self.error(f"unexpected {self.describe(t)}")

    def parse_elements(self, closer):
        """`[ ]` や `( )` の中の要素を、閉じの記号まで読む（閉じも読む）。"""
        elements = []
        while not self.at("DELIM", closer):
            elements.append(self.parse_element())
            if self.at("DELIM", ","):
                self.advance()
            elif not self.at("DELIM", closer):
                self.error(f"expected ',' or {closer!r}, found {self.describe(self.tok)}")
        self.advance()
        return elements

    def parse_element(self):
        value = self.parse_expression()
        if self.at("DELIM", ":"):
            # 名前付きの要素。`:` の左も式として計算する（仕様 4）。
            line = self.advance().line
            return ast.Item(value, self.parse_expression(), line=line)
        if self.at_op("..."):
            line = self.advance().line
            return ast.Spread(value, line=line)
        if self.at_op(".."):
            line = self.advance().line
            return ast.Range(value, self.parse_expression(), line=line)
        return ast.Item(None, value, line=value.line)
