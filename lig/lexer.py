"""字句解析：ソースを字句（トークン）の並びに分ける。"""

from dataclasses import dataclass

from .errors import LigError
from .numbers import parse_number

# 区切りの記号（仕様 2）。前後にスペースを置かなくてよい。
DELIMITERS = set('()[]{},:"')

# 組み込みの演算子（仕様 4・6）。前後をスペースで区切って書く。
SYMBOL_OPERATORS = {
    "+", "-", "*", "/", "%", "^",
    "==", "!=", "<", ">", "<=", ">=",
    "..", "...", "=",
}
WORD_OPERATORS = {"and", "or", "not"}

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"'}


@dataclass(slots=True)
class Token:
    kind: str  # NUMBER STRING NAME OP DELIM NEWLINE INDENT DEDENT EOF
    value: object
    line: int
    text: str = ""  # ソースでの書き方（Error で式を示すときに使う）


def _is_word_char(c):
    """名前・数・演算子に使える文字：ASCII の表示できる文字のうち、区切りの記号以外。"""
    return "!" <= c <= "~" and c not in DELIMITERS


def _describe_char(c):
    kind = "whitespace character" if c.isspace() else "character"
    return f"{kind} U+{ord(c):04X}"


def decode_source(data):
    """ファイルのバイト列を UTF-8 として読む。改行は変えない（単独の CR も残す）。

    UTF-8 として読めないときは、その位置の行番号を付けて Error にする。
    """
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        line = data.count(b"\n", 0, e.start) + 1
        raise LigError(f"the file is not valid UTF-8 (byte 0x{data[e.start]:02X})", line) from None


def tokenize(source):
    if source.startswith("\ufeff"):
        # 見えない文字として Error にする。BOM だと分かる文にする（仕様 2）。
        raise LigError("the file starts with a BOM; save it as UTF-8 without BOM", 1)
    return _Lexer(source).run()


class _Lexer:
    def __init__(self, source):
        self.src = source.replace("\r\n", "\n")
        self.pos = 0
        self.line = 1
        self.tokens = []
        self.depth = 0  # 括弧の深さ。括弧の中では改行と字下げを無視する。
        self.indents = [""]
        self.at_line_start = True

    def error(self, message):
        raise LigError(message, self.line)

    def peek(self, offset=0):
        i = self.pos + offset
        return self.src[i] if i < len(self.src) else ""

    def add(self, kind, value=None, text=None):
        if text is None:
            text = value if isinstance(value, str) else ""
        self.tokens.append(Token(kind, value, self.line, text))

    def run(self):
        while self.pos < len(self.src):
            if self.at_line_start and self.depth == 0:
                self.handle_indent()
                continue
            c = self.peek()
            if c == "\n":
                if self.depth == 0:
                    self.add("NEWLINE")
                    self.at_line_start = True
                self.pos += 1
                self.line += 1
            elif c in " \t":
                self.pos += 1
            elif self.src.startswith("//", self.pos):
                self.skip_line_comment()
            elif self.src.startswith("/*", self.pos):
                self.skip_block_comment()
            elif c == '"':
                self.read_string()
            elif c in DELIMITERS:
                self.read_delimiter(c)
            elif _is_word_char(c):
                self.read_word()
            else:
                # コードの区切りに使える空白は ASCII のスペースとタブだけ（仕様 2）。
                self.error(f"{_describe_char(c)} cannot be used in code")
        if self.tokens and self.tokens[-1].kind not in ("NEWLINE", "DEDENT"):
            self.add("NEWLINE")
        while len(self.indents) > 1:
            self.indents.pop()
            self.add("DEDENT")
        self.add("EOF")
        return self.tokens

    def handle_indent(self):
        """行頭の字下げを調べ、空行とコメントだけの行は飛ばす。"""
        start = self.pos
        while self.peek() in (" ", "\t") and self.peek() != "":
            self.pos += 1
        indent = self.src[start:self.pos]
        rest = self.peek()
        if rest == "\n":
            self.pos += 1
            self.line += 1
            return
        if rest == "":
            return
        if self.src.startswith("//", self.pos):
            self.skip_line_comment()
            return
        if self.src.startswith("/*", self.pos):
            self.skip_block_comment()
            # コメントの後に同じ行で何か続くときは、その字下げで行を始める。
            while self.peek() in (" ", "\t") and self.peek() != "":
                self.pos += 1
            if self.peek() in ("\n", ""):
                return
        self.at_line_start = False
        current = self.indents[-1]
        if indent == current:
            return
        if indent.startswith(current):
            self.indents.append(indent)
            self.add("INDENT")
            return
        while self.indents[-1] != indent:
            if not self.indents[-1].startswith(indent) or len(self.indents) == 1:
                self.error("inconsistent indentation")
            self.indents.pop()
            self.add("DEDENT")

    def skip_line_comment(self):
        while self.peek() not in ("\n", ""):
            self.pos += 1

    def skip_block_comment(self):
        start_line = self.line
        end = self.src.find("*/", self.pos + 2)
        if end == -1:
            raise LigError("unterminated comment /* */", start_line)
        self.line += self.src.count("\n", self.pos, end)
        self.pos = end + 2

    def read_delimiter(self, c):
        if c in "([{":
            self.depth += 1
        elif c in ")]}":
            self.depth = max(0, self.depth - 1)
        self.add("DELIM", c)
        self.pos += 1

    def read_string(self):
        start = self.pos
        self.pos += 1  # 開きの "
        chars = []
        while True:
            c = self.peek()
            if c == "":
                self.error("unterminated string")
            if c == "\n":
                self.error("newline in string")
            if c == "\r":
                # 文字列の中の生の CR も行を変えるものとして Error（仕様 3）。
                self.error("a CR (U+000D) cannot be written as is in a string; write \\r")
            if c == '"':
                self.pos += 1
                break
            if c == "\\":
                chars.append(self.read_escape())
                continue
            chars.append(c)
            self.pos += 1
        self.add("STRING", "".join(chars), text=self.src[start:self.pos])

    def read_escape(self):
        nxt = self.peek(1)
        if nxt in _ESCAPES:
            self.pos += 2
            return _ESCAPES[nxt]
        if nxt == "u" and self.peek(2) == "{":
            end = self.src.find("}", self.pos + 3)
            digits = self.src[self.pos + 3:end] if end != -1 else ""
            if end == -1 or not digits or any(
                ch not in "0123456789abcdefABCDEF" for ch in digits
            ):
                self.error("invalid \\u{...} escape")
            code = int(digits, 16)
            if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                self.error(f"invalid character number \\u{{{digits}}}")
            self.pos = end + 1
            return chr(code)
        self.error(f"invalid escape \\{nxt}")

    def read_import_path(self):
        """`import` の後ろのパス（#36 M1）。パスの文字は ModuleLoader が確かめる。"""
        start = self.pos
        while self.pos < len(self.src) and _is_word_char(self.peek()):
            if self.src.startswith("//", self.pos) or self.src.startswith("/*", self.pos):
                break
            self.pos += 1
        word = self.src[start:self.pos]
        self.add("PATH", word)

    def after_import(self):
        """直前の字句が、行の始めに書いた `import` か。"""
        t = self.tokens
        return (
            self.depth == 0 and t and t[-1].kind == "NAME" and t[-1].value == "import"
            and (len(t) == 1 or t[-2].kind in ("NEWLINE", "INDENT", "DEDENT"))
        )

    def read_word(self):
        if self.after_import():
            self.read_import_path()
            return
        start = self.pos
        while self.pos < len(self.src) and _is_word_char(self.peek()):
            if self.src.startswith("//", self.pos) or self.src.startswith("/*", self.pos):
                if self.pos > start:
                    break
            self.pos += 1
        word = self.src[start:self.pos]
        first = word[0]
        starts_like_number = first.isdigit() or (
            first in "+-" and len(word) > 1 and word[1].isdigit()
        )
        if starts_like_number:
            try:
                value = parse_number(word)
            except LigError as e:
                self.error(e.message)
            if value is None:
                self.error(f"invalid number {word!r}")
            self.add("NUMBER", value, text=word)
        elif word in SYMBOL_OPERATORS or word in WORD_OPERATORS:
            self.add("OP", word)
        elif first in "+-":
            self.error(f"a name cannot start with {first!r}: {word!r}")
        else:
            self.add("NAME", word)
