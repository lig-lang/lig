"""`python -m lig program.lig` で lig のプログラムを実行する。"""

import sys

from .errors import LigError
from .interpreter import run_source
from .lexer import decode_source


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python -m lig program.lig", file=sys.stderr)
        return 2
    try:
        # バイト列で読む。テキストとして開くと単独の CR が LF に変わってしまう。
        with open(argv[0], "rb") as f:
            data = f.read()
    except OSError as e:
        print(f"cannot read {argv[0]}: {e.strerror}", file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        run_source(decode_source(data))
    except LigError as e:
        sys.stdout.flush()
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
