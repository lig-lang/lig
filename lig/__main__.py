"""`python -m lig program.lig [引数…]` で lig のプログラムを実行する。"""

import os
import sys

from .errors import LigError, LigExit
from .interpreter import run_source
from .lexer import decode_source


def _arg_text(arg):
    # UTF-8 として正しくないバイトは U+FFFD にする（#36 I11）。
    return os.fsencode(arg).decode("utf-8", "replace")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 1:
        print("usage: python -m lig program.lig [args...]", file=sys.stderr)
        return 2
    try:
        # バイト列で読む。テキストとして開くと単独の CR が LF に変わってしまう。
        with open(argv[0], "rb") as f:
            data = f.read()
    except OSError as e:
        print(f"cannot read {argv[0]}: {e.strerror}", file=sys.stderr)
        return 2
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        run_source(decode_source(data), args=[_arg_text(a) for a in argv[1:]], path=argv[0])
        sys.stdout.flush()  # ためた出力を、終わる前に出し切る（仕様 9、#57）
    except LigExit as e:
        sys.stdout.flush()
        return e.code
    except LigError as e:
        sys.stdout.flush()
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
