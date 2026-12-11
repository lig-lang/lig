import io
import unittest

from lig import LigError, run_source


def run(source):
    """lig のプログラムを実行し、画面への出力を返す。"""
    out = io.StringIO()
    run_source(source, stdout=out)
    return out.getvalue()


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
