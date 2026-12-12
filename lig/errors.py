class LigError(Exception):
    """lig の Error。プログラムの誤りで、その場で止まる（仕様 8）。"""

    def __init__(self, message, line=None, details=()):
        super().__init__(message)
        self.message = message
        self.line = line
        self.details = list(details)  # 次の行から字下げして示すもの（読み方の候補など）

    def __str__(self):
        text = self.message if self.line is None else f"{self.message} (line {self.line})"
        if self.details:
            text += ":\n" + "\n".join("  " + d for d in self.details)
        return text


class LigExit(Exception):
    """exit(n) で終わるときに投げる。Error ではない（仕様 9）。"""

    def __init__(self, code):
        super().__init__(code)
        self.code = code
