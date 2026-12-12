"""構文解析：字句の並びから構文木を作る。"""

from . import ast
from .builtins import BUILTIN_CONSTANTS, BUILTIN_FUNCTIONS, FUTURE_BUILTINS, SET_NAMES
from .errors import LigError
from .lexer import tokenize

# 構文の語。名前（変数や記号）には使えない。
KEYWORDS = {
    "if", "elif", "else", "while", "for", "in", "break", "next",
    "return", "function", "operator", "comparison", "import", "as",
}

# まだ実装していない段階の語（import は第4段階）。
NOT_YET = {"import"}

# 引数で範囲を示す集合（仕様 3）。
SETS = {"dec", "str", "bool", "func", "vec", "sym"}

COMPARE_OPS = {"==", "!=", "<", ">", "<=", ">="}

# 利用者が定義できる組み込みの記号と置き方（仕様 6）。強さは組み込みのまま。
DEFINABLE_BUILTIN = {
    "infix": {"+", "-", "*", "/", "%", "^"},
    "prefix": {"+", "-"},
    "postfix": set(),
    # 比較は comparison で定義する。== と != はすべての値どうしで組み込みが扱う（仕様 6）。
    "comparison": {"<", ">", "<=", ">="},
}


def parse(source):
    return Parser(tokenize(source)).parse_program()


def tokens_text(tokens):
    """字句の並びを、ソースに近い形の文字列にする（Error で式を示すため）。"""
    out = []
    prev = None
    for t in tokens:
        text = t.text or str(t.value)
        if prev is not None:
            no_space = (
                prev.kind == "DELIM" and prev.value in "(["
                or t.kind == "DELIM" and t.value in ")],:"
                or t.kind == "DELIM" and t.value in "(["
                and (prev.kind in ("NAME", "NUMBER", "STRING") or prev.kind == "DELIM" and prev.value in ")]")
            )
            if not no_space:
                out.append(" ")
        out.append(text)
        prev = t
    return "".join(out)


OPERATOR_NODES = (ast.Binary, ast.Unary, ast.OpCall, ast.Compare, ast.Logical, ast.Not)


def render_reading(node, tokens, top=True):
    """読み方の1つを、演算子のまとまりごとに括弧を付けて文字列にする（仕様 6）。"""
    if not isinstance(node, OPERATOR_NODES):
        if node.span is not None:
            return tokens_text(tokens[node.span[0]:node.span[1]])
        return "…"
    r = lambda child: render_reading(child, tokens, top=False)
    if isinstance(node, ast.Binary):
        text = f"{r(node.left)} {node.op} {r(node.right)}"
    elif isinstance(node, ast.Unary):
        text = f"{node.op} {r(node.operand)}"
    elif isinstance(node, ast.OpCall):
        if node.fixity == "infix":
            text = f"{r(node.operands[0])} {node.symbol} {r(node.operands[1])}"
        elif node.fixity == "prefix":
            text = f"{node.symbol} {r(node.operands[0])}"
        else:
            text = f"{r(node.operands[0])} {node.symbol}"
    elif isinstance(node, ast.Compare):
        parts = [r(node.operands[0])]
        for op, operand in zip(node.ops, node.operands[1:]):
            parts += [op, r(operand)]
        text = " ".join(parts)
    elif isinstance(node, ast.Logical):
        text = f"{r(node.left)} {node.op} {r(node.right)}"
    else:
        text = f"not {r(node.operand)}"
    return text if top else f"({text})"


def scan_operators(tokens):
    """実行前の登録のため、最上位の `operator` の定義から、記号と置き方を集める。

    式を読む前に、どの語が演算子かを知る必要がある（`a dot b`）。書き方の誤りは
    ここでは見ず、本来の構文解析で Error にする。
    """
    found = {}
    level = 0
    for i, t in enumerate(tokens):
        if t.kind == "INDENT":
            level += 1
        elif t.kind == "DEDENT":
            level -= 1
        if level != 0 or not (t.kind == "NAME" and t.value in ("operator", "comparison")):
            continue
        if i > 0 and tokens[i - 1].kind not in ("NEWLINE", "DEDENT"):
            continue
        def at(k, kind, value=None):
            if k >= len(tokens):
                return False
            tk = tokens[k]
            return tk.kind == kind and (value is None or tk.value == value)
        if at(i + 1, "DELIM", "(") and at(i + 3, "DELIM", ")"):
            sym = tokens[i + 4] if i + 4 < len(tokens) else None
            if sym is None or sym.kind not in ("NAME", "OP"):
                continue
            fixity = "infix" if at(i + 5, "DELIM", "(") else "postfix"
            if t.value == "comparison":
                fixity = "comparison"
        elif i + 1 < len(tokens) and tokens[i + 1].kind in ("NAME", "OP") and at(i + 2, "DELIM", "("):
            sym, fixity = tokens[i + 1], "prefix"
        else:
            continue
        if sym.kind == "NAME" and sym.value not in KEYWORDS:
            found.setdefault(sym.value, set()).add(fixity)
    return found


# 演算子になれない名前（組み込みの名前・集合の名前・構文の語）
NOT_OPERATOR_NAMES = (
    set(BUILTIN_FUNCTIONS) | SET_NAMES | set(BUILTIN_CONSTANTS) | FUTURE_BUILTINS
    | KEYWORDS | {"and", "or", "not"}
)


def _statement_starts(tokens):
    """最上位の文の始まりの位置を返す。"""
    level = 0
    for i, t in enumerate(tokens):
        if t.kind == "INDENT":
            level += 1
        elif t.kind == "DEDENT":
            level -= 1
        elif level == 0 and t.kind not in ("NEWLINE", "EOF") and (
            i == 0 or tokens[i - 1].kind in ("NEWLINE", "DEDENT")
        ):
            yield i


def _chunks(tokens, start, end):
    """左辺を値のまとまりに分ける。まとまりは (始め, 終わり, 名前だけか)。

    値のまとまりは、数・str・名前・`[ ]`・`( )` と、その直後に続く `[ ]` `( )`。
    分けられないもの（組み込みの演算子など）があれば None。
    """
    chunks = []
    i = start
    while i < end:
        t = tokens[i]
        first = i
        if t.kind in ("NUMBER", "STRING", "NAME"):
            i += 1
        elif t.kind == "DELIM" and t.value in "([":
            i = _skip_group(tokens, i, end)
            if i is None:
                return None
        else:
            return None
        while i < end and tokens[i].kind == "DELIM" and tokens[i].value in "([":
            i = _skip_group(tokens, i, end)
            if i is None:
                return None
        chunks.append((first, i, t.kind == "NAME" and i == first + 1))
    return chunks


def _skip_group(tokens, i, end):
    depth = 0
    while i < end:
        t = tokens[i]
        if t.kind == "DELIM" and t.value in "([":
            depth += 1
        elif t.kind == "DELIM" and t.value in ")]":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return None


def scan_value_definitions(tokens, found):
    """operator の定義がない1つの値だけの演算子の定義を、左辺の形から見分ける（Issue #33）。

    最上位の `左辺 = 右辺` の左辺に、次の形を当てはめる（値は、数・str・名前・
    `[ ]`・`( )` と、その直後に続く `[ ]` `( )` のまとまり）。
    - 値 名前 値：中置き（`1 dot 2`、`[] dot []`）
    - 名前 数か str：前置き（`neg 1`）
    - 名前だけでない値 名前：後置き（`0 !`、`count([1]) !`）
    - 名前 名前：演算子になれるのが片方だけならその置き方、両方なら Error
    置き方が決まれば found（記号 → 置き方）に足す。Error は、その文の位置 → Error で返す。
    """
    errors = {}
    starts = list(_statement_starts(tokens))
    # = で代入する名前（文の始めの「名前 =」）は変数なので、演算子にはなれない
    assigned = set()
    for k in range(len(tokens) - 1):
        if (
            tokens[k].kind == "NAME" and tokens[k + 1].kind == "OP" and tokens[k + 1].value == "="
            and (k == 0 or tokens[k - 1].kind in ("NEWLINE", "INDENT", "DEDENT"))
        ):
            assigned.add(tokens[k].value)

    def can_be_operator(name):
        return name not in NOT_OPERATOR_NAMES and name not in assigned

    def one_value(i, j):
        c = _chunks(tokens, i, j)
        return c is not None and len(c) == 1

    def lone_name(i):
        return tokens[i].kind == "NAME"

    for start in starts:
        if tokens[start].kind == "NAME" and tokens[start].value in KEYWORDS:
            continue
        eq = _top_level_equals(tokens, start)
        if eq is None or eq - start < 2:
            continue
        # 値 名前 値（中置き）
        infix = [
            k for k in range(start + 1, eq - 1)
            if lone_name(k) and can_be_operator(tokens[k].value)
            and one_value(start, k) and one_value(k + 1, eq)
        ]
        if infix:
            sym = tokens[infix[0]].value
            if "comparison" not in found.get(sym, ()):  # comparison の定義があれば比較として読む
                found.setdefault(sym, set()).add("infix")
            continue
        if eq - start == 2 and lone_name(start) and lone_name(start + 1):
            x, y = tokens[start].value, tokens[start + 1].value
            if x in found or y in found:
                continue  # 定義済みの演算子があれば、ふつうの読み方で決まる
            x_ok, y_ok = can_be_operator(x), can_be_operator(y)
            if x_ok and y_ok:
                text = tokens_text(tokens[start:_line_end(tokens, eq)])
                errors[start] = LigError(
                    f"{text!r} cannot tell which name is the operator: "
                    f"{x!r} may be a prefix operator, or {y!r} may be a postfix operator",
                    tokens[start].line,
                    details=[
                        f"to make {x!r} a prefix operator, define it first: operator {x} (sym) as (x)",
                        f"to make {y!r} a postfix operator, define it first: operator (sym) {y} as (x)",
                    ],
                )
            elif x_ok:
                found.setdefault(x, set()).add("prefix")
            elif y_ok:
                found.setdefault(y, set()).add("postfix")
            continue
        # 名前 数か str（前置き）
        if (
            lone_name(start) and can_be_operator(tokens[start].value)
            and tokens[start + 1].kind in ("NUMBER", "STRING") and one_value(start + 1, eq)
        ):
            found.setdefault(tokens[start].value, set()).add("prefix")
            continue
        # 名前だけでない値 名前（後置き）
        last = eq - 1
        if (
            lone_name(last) and can_be_operator(tokens[last].value)
            and one_value(start, last) and not (last - start == 1 and lone_name(start))
        ):
            found.setdefault(tokens[last].value, set()).add("postfix")
            continue
        # neg [] = 0：名前の直後の [ ] は取り出しとして読まれるので、前置きにはならない
        first = tokens[start]
        if (
            lone_name(start) and can_be_operator(first.value) and first.value not in found
            and tokens[start + 1].kind == "DELIM" and tokens[start + 1].value == "["
            and one_value(start, eq)
        ):
            errors[start] = LigError(
                f"{tokens_text(tokens[start:eq])!r} is read as taking an element of {first.value!r}, "
                f"so it cannot define an operator",
                first.line,
                details=[
                    f"to make {first.value!r} a prefix operator, define it first: "
                    f"operator {first.value} (vec) as (x)",
                ],
            )
    return errors


def _top_level_equals(tokens, start):
    depth = 0
    k = start
    while tokens[k].kind not in ("NEWLINE", "EOF"):
        t = tokens[k]
        if t.kind == "DELIM" and t.value in "([{":
            depth += 1
        elif t.kind == "DELIM" and t.value in ")]}":
            depth -= 1
        elif depth == 0 and t.kind == "OP" and t.value == "=":
            return k
        k += 1
    return None


def _line_end(tokens, i):
    while tokens[i].kind not in ("NEWLINE", "EOF"):
        i += 1
    return i


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        # 利用者が定義した演算子のうち、語や記号の名前のもの（組み込みの記号は含まない）
        self.user_ops = scan_operators(tokens)
        # 後置きにも中置きにもなれる記号の読み方（字句の位置 → "postfix" か "infix"）
        self.choices = {}
        self.new_points = []
        # operator の定義がない1つの値だけの定義の左辺から、置き方を見分ける（Issue #33）
        self.definition_errors = scan_value_definitions(tokens, self.user_ops)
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
        if self.pos in self.definition_errors:
            raise self.definition_errors[self.pos]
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
            op = self.operator_form(expr)
            if op is not None:
                self.check_operator_place(line)
                symbol, fixity, operands = op
                return ast.OpValueDef(symbol, fixity, operands, value, line=line)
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
        if word == "operator":
            return self.parse_operator()
        if word == "comparison":
            return self.parse_comparison()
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
        # 関数は、ファイルの最上位と関数の本体の最上位にだけ書ける（仕様 5）。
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
        self.check_plain_name(self.tok, "a function name")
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

    @staticmethod
    def operator_form(expr):
        """1つの値だけの演算子の定義の左辺なら (記号, 置き方, 引数の式) を返す。"""
        if isinstance(expr, ast.OpCall):
            return expr.symbol, expr.fixity, expr.operands
        if isinstance(expr, ast.Binary) and expr.op in DEFINABLE_BUILTIN["infix"]:
            return expr.op, "infix", [expr.left, expr.right]
        if isinstance(expr, ast.Unary) and expr.op in DEFINABLE_BUILTIN["prefix"]:
            return expr.op, "prefix", [expr.operand]
        if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
            # 1つの値だけの比較の定義（[] < [] = false）
            return expr.ops[0], "comparison", list(expr.operands)
        return None

    def check_operator_place(self, line):
        # 演算子の定義は実行前にまとめて登録する。条件分岐や関数の中では作れない（仕様 6）。
        if self.control_depth > 0 or self.function_depth > 0:
            self.error("an operator can be defined only at the top level of the file", line)

    def parse_operator(self):
        line = self.advance().line  # operator
        self.check_operator_place(line)
        sets = []
        if self.at("DELIM", "("):
            sets.append(self.parse_single_set())
            symbol_token = self.expect_operator_symbol()
            if self.at("DELIM", "("):
                fixity = "infix"
                sets.append(self.parse_single_set())
            else:
                fixity = "postfix"
        else:
            symbol_token = self.expect_operator_symbol()
            fixity = "prefix"
            sets.append(self.parse_single_set())
        symbol = symbol_token.value
        if symbol_token.kind == "OP" and symbol not in DEFINABLE_BUILTIN[fixity]:
            hint = "; define comparisons with 'comparison'" if symbol in COMPARE_OPS else ""
            self.error(f"the built-in operator {symbol!r} cannot be defined as {fixity}{hint}", line)
        if "comparison" in self.user_ops.get(symbol, ()):
            self.error(f"{symbol!r} is a comparison and cannot also be an operator", line)
        return self.finish_operator(symbol, fixity, sets, line)

    def parse_comparison(self):
        """`comparison (vec) < (vec) as (a, b)`：比較の定義。中置きだけ（仕様 6）。"""
        line = self.advance().line  # comparison
        self.check_operator_place(line)
        sets = [self.parse_single_set()]
        symbol_token = self.expect_operator_symbol()
        sets.append(self.parse_single_set())
        symbol = symbol_token.value
        if symbol_token.kind == "OP" and symbol not in DEFINABLE_BUILTIN["comparison"]:
            self.error(f"the built-in operator {symbol!r} cannot be defined as a comparison", line)
        if {"infix", "prefix", "postfix"} & self.user_ops.get(symbol, set()):
            self.error(f"{symbol!r} is an operator and cannot also be a comparison", line)
        return self.finish_operator(symbol, "comparison", sets, line)

    def finish_operator(self, symbol, fixity, sets, line):
        """`as (…)` と本体を読む（operator と comparison で共通）。"""
        if not self.at("NAME", "as"):
            self.error("the operands need names: write 'as (…)' after the sets", line)
        self.advance()
        params = self.parse_name_list("a name")
        if len(params) != len(sets):
            self.error(f"{len(sets)} set(s) but {len(params)} name(s) after 'as'", line)
        if len(set(params)) != len(params):
            self.error("the names after 'as' must differ", line)
        self.function_depth += 1
        try:
            body = self.parse_block()
        finally:
            self.function_depth -= 1
        return ast.OperatorDef(symbol, fixity, sets, params, body, line=line)

    def parse_single_set(self):
        """演算子の定義の `(vec)`：丸括弧の中の集合は1つ。"""
        self.expect("DELIM", "(")
        t = self.tok
        if t.kind != "NAME" or t.value not in SETS:
            self.error(f"expected a set (dec, str, bool, func, vec, sym), found {self.describe(t)}")
        self.advance()
        self.expect("DELIM", ")")
        return t.value

    def expect_operator_symbol(self):
        t = self.tok
        if t.kind == "OP" or (t.kind == "NAME" and t.value not in KEYWORDS):
            return self.advance()
        self.error(f"expected an operator symbol, found {self.describe(t)}")

    def check_plain_name(self, t, what):
        """変数・関数・for の変数・as の名前に、構文の語や演算子の名前は使えない（仕様 2）。"""
        if t.kind != "NAME" or t.value in KEYWORDS:
            self.error(f"expected {what}, found {self.describe(t)}")
        if t.value in self.user_ops:
            self.error(f"{t.value!r} is an operator and cannot be used as {what}")

    def parse_name_list(self, what):
        """`(a, b)` の形の名前の並びを読む。"""
        self.expect("DELIM", "(")
        names = []
        while not self.at("DELIM", ")"):
            self.check_plain_name(self.tok, what)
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
        self.check_plain_name(self.tok, "a for variable")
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
        return self.parse_with_choices(self.parse_or)

    # 式の終わりとして読めるもの（すべての読み方を試すときに、終わりまで読めたかを見る）
    END_DELIMS = {",", "]", ")", ":"}
    END_OPS = {"=", "..", "..."}

    def at_expression_end(self):
        t = self.tok
        return (
            t.kind in ("NEWLINE", "EOF", "DEDENT")
            or (t.kind == "DELIM" and t.value in self.END_DELIMS)
            or (t.kind == "OP" and t.value in self.END_OPS)
        )

    def parse_with_choices(self, parse):
        """後置きにも中置きにもなれる記号があれば、すべての読み方を試す（仕様 6）。

        構文として式の終わりまで読めた読み方が1通りならそれを使い、2通り以上なら
        括弧を求める Error にする（仕様 6）。そのような記号がなければ、
        今までどおり1回だけ読む。
        """
        start = self.pos
        saved = self.choices, self.new_points
        try:
            stack = [{}]
            successes = []
            first_error = None
            ambiguous = False
            while stack:
                choices = stack.pop()
                self.choices, self.new_points, self.pos = choices, [], start
                try:
                    result = parse()
                    error = None
                except LigError as e:
                    result, error = None, e
                points = self.new_points
                if points or choices:
                    ambiguous = True
                if not ambiguous:
                    if error is not None:
                        raise error
                    return result
                if error is None and not self.at_expression_end():
                    error = LigError(f"unexpected {self.describe(self.tok)}", self.tok.line)
                if error is None:
                    successes.append((result, self.pos))
                elif first_error is None:
                    first_error = error
                fixed = dict(choices)
                for p in points:
                    alt = dict(fixed)
                    alt[p] = "infix"
                    stack.append(alt)
                    fixed[p] = "postfix"
            if len(successes) == 1:
                result, self.pos = successes[0]
                return result
            if len(successes) > 1:
                # 括弧を付けた読み方の候補をすべて示す（仕様 6）
                text = tokens_text(self.tokens[start:successes[0][1]])
                readings = []
                # 試した順の逆（中置きとして読んだものが先）に並べる
                for result, _ in reversed(successes):
                    shown = render_reading(result, self.tokens)
                    if shown not in readings:
                        readings.append(shown)
                raise LigError(
                    f"{text!r} can be read in more than one way; add parentheses",
                    self.tokens[start].line,
                    details=readings,
                )
            raise first_error
        finally:
            self.choices, self.new_points = saved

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
        first = self.parse_user_infix()
        ops, operands = [], [first]
        # 組み込みの比較と、comparison で定義した比較（強さ7）。混ぜてつなげられる。
        while (self.tok.kind == "OP" and self.tok.value in COMPARE_OPS) or self.at_user_op("comparison"):
            ops.append(self.advance().value)
            operands.append(self.parse_user_infix())
        if not ops:
            return first
        return ast.Compare(ops, operands, line=first.line)

    def at_user_op(self, fixity):
        t = self.tok
        return t.kind == "NAME" and fixity in self.user_ops.get(t.value, ())

    def parse_user_infix(self):
        """強さ6：利用者が定義した中置きの演算子。すべて同じ強さで左から結合する（仕様 6）。"""
        left = self.parse_additive()
        while self.at_user_op("infix"):
            t = self.advance()
            left = ast.OpCall(t.value, "infix", [left, self.parse_additive()], line=t.line)
        return left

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
        if self.at_user_op("prefix"):
            # 強さ3：利用者が定義した前置きの演算子（組み込みの前置きと同じ強さ）
            t = self.advance()
            return ast.OpCall(t.value, "prefix", [self.parse_unary()], line=t.line)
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
        start = self.pos
        expr = self.parse_primary()
        after_postfix_op = False
        while True:
            if after_postfix_op and (self.at("DELIM", "[") or self.at("DELIM", "(")):
                # 後置きの演算子の直後に、括弧なしで取り出しや呼び出しは続けない（仕様 6）
                return expr
            if self.at("DELIM", "["):
                line = self.advance().line
                index = self.parse_index()
                self.expect("DELIM", "]")
                expr = ast.Index(expr, index, line=line, span=(start, self.pos))
            elif self.at("DELIM", "("):
                line = self.advance().line
                elements = self.parse_elements(")")
                expr = ast.Call(expr, ast.Vector(elements, line=line), line=line, span=(start, self.pos))
            elif self.at_user_op("postfix") and self.read_as_postfix():
                # 強さ1：利用者が定義した後置きの演算子（左から結合する）
                t = self.advance()
                expr = ast.OpCall(t.value, "postfix", [expr], line=t.line)
                after_postfix_op = True
            else:
                return expr

    def read_as_postfix(self):
        """後置きにも中置きにもなれる記号なら、今の読み方の選び方に従う。"""
        if "infix" not in self.user_ops.get(self.tok.value, ()):
            return True
        choice = self.choices.get(self.pos)
        if choice is None:
            self.new_points.append(self.pos)
            return True
        return choice == "postfix"

    def parse_index(self):
        start = self.parse_expression()
        if self.at_op(".."):
            line = self.advance().line
            return ast.Range(start, self.parse_expression(), line=line)
        return start

    def parse_primary(self):
        t = self.tok
        here = (self.pos, self.pos + 1)
        if t.kind == "NUMBER":
            self.advance()
            return ast.Number(t.value, line=t.line, span=here)
        if t.kind == "STRING":
            self.advance()
            return ast.String(t.value, line=t.line, span=here)
        if t.kind == "NAME":
            if t.value in NOT_YET:
                self.error(f"{t.value!r} is not implemented yet")
            if t.value in KEYWORDS:
                self.error(f"unexpected {t.value!r}")
            if t.value in self.user_ops:
                # 演算子は値ではない（仕様 6）
                self.error(f"the operator {t.value!r} cannot be used as a value")
            self.advance()
            return ast.Name(t.value, line=t.line, span=here)
        if t.kind == "DELIM" and t.value == "[":
            start = self.pos
            self.advance()
            elements = self.parse_elements("]")
            return ast.Vector(elements, line=t.line, span=(start, self.pos))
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
