"""構文解析：字句の並びから構文木を作る。"""

from . import ast
from .errors import LigError
from .lexer import tokenize

# 構文の語。名前（変数や記号）には使えない。
KEYWORDS = {
    "if", "elif", "else", "while", "for", "in", "break", "next",
    "return", "function", "operator", "import", "as",
}

# まだ実装していない段階の語（演算子は第3段階、import は第4段階）。
NOT_YET = {"operator", "import"}

# 引数で範囲を示す集合（仕様 3）。
SETS = {"dec", "str", "bool", "func", "vec", "sym"}

COMPARE_OPS = {"==", "!=", "<", ">", "<=", ">="}


def parse(source):
    return Parser(tokenize(source)).parse_program()


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.loop_depth = 0  # break・next を書ける場所か（仕様 7）
        self.function_depth = 0  # return を書ける場所か
        self.control_depth = 0  # if・while・for のブロックの中か（関数を定義できない）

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
                self.error("unexpected indentation")
            line = self.tok.line
            try:
                body.append(self.parse_statement())
            except RecursionError:
                raise LigError("the program is nested too deeply", line) from None
        return ast.Program(body, line=1)

    def parse_statement(self):
        t = self.tok
        if t.kind == "NAME" and t.value in KEYWORDS:
            return self.parse_keyword_statement(t)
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
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
                return self.value_definition(expr, value, line)
            self.error("invalid left side of =", line)
        self.end_statement()
        return ast.ExprStmt(expr, line=t.line)

    def parse_keyword_statement(self, t):
        word = t.value
        if word == "if":
            return self.parse_if()
        if word == "while":
            self.advance()
            condition = self.parse_expression()
            body = self.parse_loop_body()
            return ast.While(condition, body, line=t.line)
        if word == "for":
            return self.parse_for()
        if word in ("break", "next"):
            self.advance()
            if self.loop_depth == 0:
                self.error(f"{word!r} can be used only inside a loop", t.line)
            self.end_statement()
            return (ast.Break if word == "break" else ast.Next)(line=t.line)
        if word == "function":
            return self.parse_function()
        if word == "return":
            self.advance()
            if self.function_depth == 0:
                self.error("'return' can be used only inside a function", t.line)
            value = None
            if not self.at("NEWLINE") and not self.at("EOF"):
                value = self.parse_expression()
            self.end_statement()
            return ast.Return(value, line=t.line)
        if word in ("elif", "else"):
            self.error(f"{word!r} without a matching 'if'")
        if word in NOT_YET:
            self.error(f"{word!r} is not implemented yet")
        self.error(f"unexpected {word!r}")

    def check_definition_place(self, line):
        # 関数は、ファイルの最上位と関数の本体の最上位にだけ書ける（Issue #21 の B2、仮）。
        if self.control_depth > 0:
            self.error("a function cannot be defined inside if, while or for", line)

    def value_definition(self, call, value, line):
        self.check_definition_place(line)
        for el in call.args.elements:
            if not isinstance(el, ast.Item) or el.label is not None:
                self.error("a one-value definition takes only plain arguments", line)
        return ast.ValueDef(call.func.name, call.args, value, line=line)

    def parse_function(self):
        line = self.advance().line  # function
        self.check_definition_place(line)
        t = self.tok
        if t.kind != "NAME" or t.value in KEYWORDS:
            self.error(f"expected a function name, found {self.describe(t)}")
        name = self.advance().value
        sets = self.parse_name_list("a set name (dec, str, bool, func, vec, sym)")
        for s in sets:
            if s not in SETS:
                self.error(f"{s!r} is not a set; use dec, str, bool, func, vec or sym", line)
        params = []
        if self.at("NAME", "as"):
            self.advance()
            params = self.parse_name_list("a name")
        elif sets:
            self.error("the arguments need names: write 'as (…)' after the sets", line)
        if len(params) != len(sets):
            self.error(f"{len(sets)} set(s) but {len(params)} name(s) after 'as'", line)
        if len(set(params)) != len(params):
            self.error("the names after 'as' must differ", line)
        saved = self.loop_depth, self.control_depth
        self.loop_depth, self.control_depth = 0, 0
        self.function_depth += 1
        try:
            body = self.parse_block()
        finally:
            self.loop_depth, self.control_depth = saved
            self.function_depth -= 1
        return ast.FunctionDef(name, sets, params, body, line=line)

    def parse_name_list(self, what):
        """`(a, b)` の形の名前の並びを読む。"""
        self.expect("DELIM", "(")
        names = []
        while not self.at("DELIM", ")"):
            t = self.tok
            if t.kind != "NAME" or t.value in KEYWORDS:
                self.error(f"expected {what}, found {self.describe(t)}")
            names.append(self.advance().value)
            if self.at("DELIM", ","):
                self.advance()
            elif not self.at("DELIM", ")"):
                self.error(f"expected ',' or ')', found {self.describe(self.tok)}")
        self.advance()
        return names

    def parse_control_block(self):
        self.control_depth += 1
        try:
            return self.parse_block()
        finally:
            self.control_depth -= 1

    def parse_if(self):
        line = self.advance().line  # if
        branches = [(self.parse_expression(), self.parse_control_block())]
        orelse = None
        while self.at("NAME", "elif"):
            self.advance()
            branches.append((self.parse_expression(), self.parse_control_block()))
        if self.at("NAME", "else"):
            self.advance()
            orelse = self.parse_control_block()
        return ast.If(branches, orelse, line=line)

    def parse_for(self):
        line = self.advance().line  # for
        first = self.expect_loop_name()
        key = None
        key_line = first.line
        if self.at("DELIM", ":"):
            self.advance()
            key, name = first.value, self.expect_loop_name().value
            if key == name:
                self.error(f"the two names of for must differ, got {key!r} twice", line)
        else:
            name = first.value
        self.expect("NAME", "in")
        iterable = self.parse_expression()
        body = self.parse_loop_body()
        return ast.For(key, key_line, name, iterable, body, line=line)

    def expect_loop_name(self):
        t = self.tok
        if t.kind != "NAME" or t.value in KEYWORDS:
            self.error(f"expected a name after 'for', found {self.describe(t)}")
        return self.advance()

    def parse_loop_body(self):
        self.loop_depth += 1
        try:
            return self.parse_control_block()
        finally:
            self.loop_depth -= 1

    def parse_block(self):
        """行末の後に、字下げした1文以上のブロックを読む（仕様 2・7）。"""
        if not self.at("NEWLINE"):
            self.error(f"expected end of line before the block, found {self.describe(self.tok)}")
        self.advance()
        if not self.at("INDENT"):
            self.error("expected an indented block")
        self.advance()
        body = []
        while not self.at("DEDENT"):
            if self.at("NEWLINE"):
                self.advance()
                continue
            if self.at("INDENT"):
                self.error("unexpected indentation")
            body.append(self.parse_statement())
        self.advance()  # DEDENT
        return body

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
            if t.value in NOT_YET:
                self.error(f"{t.value!r} is not implemented yet")
            if t.value in KEYWORDS:
                self.error(f"unexpected {t.value!r}")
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
