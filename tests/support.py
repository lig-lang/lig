import io
import unittest

from lig import LigError, run_source
from lig.errors import LigExit


def run(source):
    """lig のプログラムを実行し、画面への出力を返す。"""
    out = io.StringIO()
    run_source(source, stdout=out)
    return out.getvalue()


def run_until_error(source):
    """Error で止まるプログラムを実行し、(止まるまでの出力, LigError) を返す。"""
    out = io.StringIO()
    try:
        run_source(source, stdout=out)
    except LigError as e:
        return out.getvalue(), e
    raise AssertionError("expected a lig Error, but the program finished")


def run_io(source, stdin=b"", args=()):
    """入出力を使うプログラムを実行し、(標準出力, エラー出力, 終了コード) を返す。

    exit(n) で終わったときは n、最後まで実行したときは 0 を返す。
    Error のときは LigError を投げる。
    """
    out, err = io.StringIO(), io.StringIO()
    try:
        run_source(source, stdout=out, stderr=err, stdin=io.BytesIO(stdin), args=args)
        code = 0
    except LigExit as e:
        code = e.code
    return out.getvalue(), err.getvalue(), code


class LigTestCase(unittest.TestCase):
    def assertOutput(self, source, expected):
        self.assertEqual(run(source), expected)

    def assertPrints(self, expr, expected):
        """`print(expr)` の出力が expected（改行なし）になることを確かめる。"""
        self.assertEqual(run(f"print({expr})"), expected + "\n")

    def assertShows(self, expr, expected):
        """`print(tostr(expr))` の出力を確かめる。"""
        self.assertPrints(f"tostr({expr})", expected)

    def assertLigError(self, source):
        with self.assertRaises(LigError):
            run(source)
