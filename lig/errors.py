class LigError(Exception):
    """lig の Error。プログラムの誤りで、その場で止まる（仕様 8）。"""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self):
        if self.line is None:
            return self.message
        return f"{self.message} (line {self.line})"
