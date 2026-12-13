"""構文解析：字句の並びから構文木を作る。"""

from . import ast
from .builtins import BUILTIN_CONSTANTS, BUILTIN_FUNCTIONS, FUTURE_BUILTINS, SET_NAMES
from .errors import LigError
from .lexer import tokenize

# 構文の語。名前（変数や記号）には使えない。
KEYWORDS = {
    "if", "elif", "else", "while", "for", "in", "break", "next",
    "return", "function", "operator", "comparison", "import", "export", "as",
    "outer",
}

# 引数で範囲を示す集合（仕様 3）。
SETS = {"num", "str", "bool", "func", "vec", "sym"}

COMPARE_OPS = {"==", "!=", "<", ">", "<=", ">="}

# 要素への代入の Error。左辺が要素の取り出しとして読めたときは、演算子の定義を勧める
# 文に差し替えない（#81）。
ELEMENT_ASSIGN_ERROR = "cannot assign to an element; use set(a, n, v)"

# 利用者が定義できる組み込みの記号と置き方（仕様 6）。強さは組み込みのまま。
DEFINABLE_BUILTIN = {
    "infix": {"+", "-", "*", "/", "%", "^"},
    "prefix": {"+", "-"},
    "postfix": set(),
    # 比較は comparison で定義する。== と != はすべての値どうしで組み込みが扱う（仕様 6）。
    "comparison": {"<", ">", "<=", ">="},
}


def parse(source):
    """import のないソースを読む。import は ModuleLoader が扱う。"""
    parser = Parser(tokenize(source))
    if parser.parse_imports():
        raise LigError("import needs a file to import from", 1)
    return parser.parse_program()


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


def scan_operators(tokens, lines=None):
    """実行前の登録のため、最上位の `operator` の定義から、記号と置き方を集める。

    式を読む前に、どの語が演算子かを知る必要がある（`a dot b`）。書き方の誤りは
    ここでは見ず、本来の構文解析で Error にする。

    lines を渡すと、(名前, 置き方) → 最初に定義した行 を入れる（名前の重なりの Error に使う。#88）。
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
        k = i - 1
        if k >= 0 and tokens[k].kind == "NAME" and tokens[k].value == "export":
            k -= 1  # `export operator …`（仕様 11）
        if k >= 0 and tokens[k].kind not in ("NEWLINE", "DEDENT"):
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
            if lines is not None:
                lines.setdefault((sym.value, fixity), t.line)
    return found


# 演算子になれない名前（組み込みの名前・集合の名前・構文の語）
NOT_OPERATOR_NAMES = (
    set(BUILTIN_FUNCTIONS) | SET_NAMES | set(BUILTIN_CONSTANTS) | FUTURE_BUILTINS
    | KEYWORDS | {"and", "or", "not"}
)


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


def _guess_set(token):
    """Error の文に出す定義の例のために、値の書き方から集合を選ぶ。"""
    if token.kind == "NUMBER":
        return "num"
    if token.kind == "STRING":
        return "str"
    if token.kind == "DELIM" and token.value == "[":
        return "vec"
    if token.kind == "NAME":
        return "bool" if token.value in BUILTIN_CONSTANTS else "sym"
    return "num"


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


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        # 利用者が定義した演算子のうち、語や記号の名前のもの（組み込みの記号は含まない）
        self.own_op_lines = {}
        self.own_ops = scan_operators(tokens, self.own_op_lines)
        self.user_ops = {name: set(f) for name, f in self.own_ops.items()}
        # 後置きにも中置きにもなれる記号の読み方（字句の位置 → "postfix" か "infix"）
        self.choices = {}
        self.new_points = []
        # 文の始めの「名前 =」で代入される名前（変数）。演算子の定義を勧める Error の候補にしない
        self.assigned_names = {
            tokens[k].value
            for k in range(len(tokens) - 1)
            if tokens[k].kind == "NAME" and tokens[k + 1].kind == "OP" and tokens[k + 1].value == "="
            and (k == 0 or tokens[k - 1].kind in ("NEWLINE", "INDENT", "DEDENT"))
        }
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

    def parse_imports(self):
        """ファイルの先頭の import を読み、[(パス, 行)] を返す（#36 M2）。"""
        imports = []
        while True:
            while self.at("NEWLINE"):
                self.advance()
            if not self.at("NAME", "import"):
                return imports
            line = self.advance().line
            if not self.at("PATH"):
                self.error("expected a file to import, e.g. import shapes.lig", line)
            path = self.advance().value
            if not self.at("NEWLINE") and not self.at("EOF"):
                self.error("an import takes one file path without spaces", line)
            self.end_statement()
            imports.append((path, line))

    def add_imported_operators(self, ops):
        """読み込んだファイルが export した演算子の名前を、式を読む前に加える（仕様 11）。

        自分のファイルで変数や関数の名前にしたものは、読み込んだ演算子を隠す（#36 M9）。
        """
        own = self.own_names()
        for name, fixities in ops.items():
            if name not in own:
                self.user_ops.setdefault(name, set()).update(fixities)

    def own_names(self):
        """自分のファイルで変数・関数にする名前（`=` の左辺、function、for、as の名前）。"""
        tokens = self.tokens
        names = set(self.assigned_names)
        for k, t in enumerate(tokens[:-1]):
            if t.kind != "NAME":
                continue
            if t.value == "function" and tokens[k + 1].kind == "NAME":
                names.add(tokens[k + 1].value)
            elif t.value == "for":
                # for x in … / for k:v in …
                j = k + 1
                while j < len(tokens) and not (tokens[j].kind == "NAME" and tokens[j].value == "in"):
                    if tokens[j].kind == "NAME":
                        names.add(tokens[j].value)
                    if tokens[j].kind == "NEWLINE":
                        break
                    j += 1
            elif t.value == "as" and tokens[k + 1].kind == "DELIM" and tokens[k + 1].value == "(":
                j = k + 2
                while j < len(tokens) and not (tokens[j].kind == "DELIM" and tokens[j].value == ")"):
                    if tokens[j].kind == "NAME":
                        names.add(tokens[j].value)
                    j += 1
        return names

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
        start = self.pos
        try:
            return self.parse_simple_statement(t)
        except LigError as e:
            if e.message == ELEMENT_ASSIGN_ERROR:
                raise
            better = self.undefined_operator_error(start)
            if better is not None:
                raise better from None
            raise

    def undefined_operator_error(self, start):
        """1つの値だけの演算子の定義に見える文で、演算子が定義されていなければ、定義を勧める。

        利用者の記号・言葉の1つの値だけの定義には、同じ記号・同じ置き方の operator
        （比較なら comparison）の定義が必要（仕様 6、Issue #33）。左辺の形は、Error の文に
        出す定義の例を選ぶためだけに使う（置き方の推測には使わない）。
        """
        tokens = self.tokens
        eq = _top_level_equals(tokens, start)
        if eq is None or eq - start < 2:
            return None

        def one_value(i, j):
            c = _chunks(tokens, i, j)
            return c is not None and len(c) == 1

        def candidate(k, fixity):
            t = tokens[k]
            if t.kind != "NAME" or t.value in NOT_OPERATOR_NAMES or t.value in self.assigned_names:
                return False
            known = self.user_ops.get(t.value, set())
            return not (fixity in known or (fixity == "infix" and "comparison" in known))

        found = None
        for k in range(start + 1, eq - 1):  # 値 名前 値
            if candidate(k, "infix") and one_value(start, k) and one_value(k + 1, eq):
                found = (k, "infix", "operator ({}) {{}} ({}) as (a, b)".format(
                    _guess_set(tokens[start]), _guess_set(tokens[k + 1])))
                break
        if found is None and candidate(start, "prefix") and one_value(start + 1, eq):
            found = (start, "prefix", f"operator {{}} ({_guess_set(tokens[start + 1])}) as (x)")
        if found is None and candidate(eq - 1, "postfix") and one_value(start, eq - 1):
            found = (eq - 1, "postfix", f"operator ({_guess_set(tokens[start])}) {{}} as (x)")
        if found is None:
            return None
        k, fixity, example = found
        name = tokens[k].value
        known = self.user_ops.get(name, set())
        what = "an operator" if not known else f"an {fixity} operator" if fixity == "infix" else f"a {fixity} operator"
        return LigError(
            f"{name!r} is not defined as {what}; define it first, e.g. {example.format(name)}",
            self.tokens[start].line,
        )

    def parse_simple_statement(self, t):
        nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
        if (
            t.kind == "NAME" and t.value in self.user_ops
            and nxt is not None and nxt.kind == "OP" and nxt.value == "="
        ):
            # 演算子の名前は変数にできない（仕様 6、#45 の6）
            self.error(
                f"{t.value!r} is an operator and cannot be a variable{self.operator_origin(t.value)}",
                t.line,
            )
        expr = self.parse_expression()
        if self.at_op("="):
            line = self.tok.line
            self.advance()
            value = self.parse_expression()
            self.end_statement()
            if isinstance(expr, ast.Name):
                return ast.Assign(expr.name, value, line=line)
            if isinstance(expr, ast.Index):
                self.error(ELEMENT_ASSIGN_ERROR, line)
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
                return self.value_definition(expr, value, line)
            op = self.operator_form(expr)
            if op is not None:
                self.check_operator_place(line)
                symbol, fixity, operands = op
                self.check_own_operator(symbol, fixity, line)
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
        if word == "import":
            self.error("import can be written only at the beginning of the file", t.line)
        if word == "export":
            return self.parse_export()
        if word == "outer":
            return self.parse_outer()
        self.error(f"unexpected {word!r}")

    def parse_outer(self):
        """`outer 名前 = 式` と `outer 関数名(値) = 式`（仕様 5、#45 の7）。"""
        line = self.advance().line  # outer
        if self.at_op("=") or self.at("DELIM", "(") or self.at("DELIM", "["):
            self.error("'outer' is a keyword and cannot be used as a name", line)
        if self.function_depth == 0:
            self.error(
                "outer can be used only inside a function, operator or comparison", line
            )
        t = self.tok
        stmt = None
        if t.kind == "NAME" and t.value not in KEYWORDS:
            stmt = self.parse_statement()
        if not isinstance(stmt, (ast.Assign, ast.ValueDef)):
            self.error("outer needs name = value or f(values) = value", line)
        stmt.outer = True
        return stmt

    def parse_export(self):
        """`export` を付けた定義（仕様 11、#36 M7・M8）。"""
        line = self.advance().line  # export
        if self.function_depth > 0 or self.control_depth > 0:
            self.error("export can be used only at the top level of the file", line)
        t = self.tok
        if t.kind == "NAME" and t.value in ("function", "operator", "comparison"):
            stmt = self.parse_keyword_statement(t)
        elif t.kind == "NAME" and t.value not in KEYWORDS:
            stmt = self.parse_statement()
        else:
            stmt = None
        if isinstance(stmt, (ast.ValueDef, ast.OpValueDef)):
            self.error(
                "a one-value definition cannot be exported by itself; it goes with the "
                "exported definition it belongs to", line,
            )
        if not isinstance(stmt, (ast.Assign, ast.FunctionDef, ast.OperatorDef)):
            self.error("export needs name = value, function, operator or comparison", line)
        stmt.exported = True
        return stmt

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
        sets = self.parse_name_list("a set name (num, str, bool, func, vec, sym)")
        for s in sets:
            if s not in SETS:
                self.error(f"{s!r} is not a set; use num, str, bool, func, vec or sym", line)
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

    def check_own_operator(self, symbol, fixity, line):
        """読み込んだ演算子に、1つの値だけの定義は足せない（#36 M8）。"""
        if symbol in self.user_ops and fixity not in self.own_ops.get(symbol, ()):
            self.error(
                f"{symbol!r} is an imported operator; a one-value definition "
                "cannot be added to an imported operator", line,
            )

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
            other = self.operator_origin(symbol, ("comparison",))
            self.error(f"{symbol!r} is a comparison and cannot also be an operator{other}", line)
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
            other = self.operator_origin(symbol, ("infix", "prefix", "postfix"))
            self.error(f"{symbol!r} is an operator and cannot also be a comparison{other}", line)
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
            self.error(f"expected a set (num, str, bool, func, vec, sym), found {self.describe(t)}")
        self.advance()
        self.expect("DELIM", ")")
        return t.value

    def expect_operator_symbol(self):
        t = self.tok
        if t.kind == "OP" or (t.kind == "NAME" and t.value not in KEYWORDS):
            return self.advance()
        self.error(f"expected an operator symbol, found {self.describe(t)}")

    def operator_origin(self, name, fixities=("infix", "prefix", "postfix", "comparison")):
        """演算子 name を、このファイルで最初に定義した所（仕様 8、#88）。

        読み込んだ演算子だけなら、別のファイルなので空にする。
        """
        found = [
            (self.own_op_lines[(name, f)], f) for f in fixities if (name, f) in self.own_op_lines
        ]
        if not found:
            return ""
        at, fixity = min(found)
        kind = "comparison defined" if fixity == "comparison" else "operator defined"
        return f" ({kind} on line {at})"

    def check_plain_name(self, t, what):
        """変数・関数・for の変数・as の名前に、構文の語や演算子の名前は使えない（仕様 2）。"""
        if t.kind != "NAME" or t.value in KEYWORDS:
            self.error(f"expected {what}, found {self.describe(t)}")
        if t.value in self.user_ops:
            self.error(
                f"{t.value!r} is an operator and cannot be used as {what}"
                f"{self.operator_origin(t.value)}"
            )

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
