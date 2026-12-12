"""Issue #11 の判断と、#6 のレビューで見つかった不具合（Python の例外）を固定するテスト。"""

import os
import random
import subprocess
import sys
import tempfile
import unittest

from lig import LigError, run_source
from support import LigTestCase, run_until_error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Sink:
    def write(self, text):
        pass


def outcome(source):
    """プログラムを実行し、lig の Error なら "error"、終われば "ok" を返す。
    Python の例外（LigError 以外）はそのまま外に出る。"""
    try:
        run_source(source, stdout=_Sink())
    except LigError:
        return "error"
    return "ok"


class AElementNameFromVariableTest(LigTestCase):
    # #41 で要素の名前は str だけになった。変数に入れた str も名前にできる。
    def test_variable_holding_str_names_element(self):
        self.assertOutput('k = "x"\np = [k: 3]\nprint(tostr(p["x"]))', "3\n")
        self.assertOutput('k = "x"\nprint(tostr([k: 3]))', '["x": 3]\n')

    def test_variable_holding_non_str_is_error(self):
        self.assertLigError("k = 1\np = [k: 3]")
        self.assertLigError("k = x\np = [k: 3]")

    def test_variable_name_changes_with_its_value(self):
        self.assertOutput('k = "x"\np = [k: 1]\nk = "y"\nprint(tostr([k: 2]))', '["y": 2]\n')

    def test_name_that_is_not_variable_is_symbol_and_error(self):
        self.assertLigError("print(tostr([x: 3]))")

    def test_named_argument_name_from_variable(self):
        # 組み込みの関数は名前付きで受け取らない。名前の計算は通り、受け取りで Error。
        out, err = run_until_error('k = "h"\nprint(k: "a")')
        self.assertIn("named", str(err))
        out, err = run_until_error('k = 1\nprint(k: "a")')
        self.assertIn("must be str", str(err))


class BUnassignedVariableAtRunTimeTest(LigTestCase):
    def test_error_when_statement_runs(self):
        out, err = run_until_error('print("not run")\nprint(tostr(a))\na = 1')
        self.assertEqual(out, "not run\n")
        self.assertEqual(err.line, 2)


class CCanToStrNestedTest(LigTestCase):
    def test_nested_func_is_false(self):
        self.assertShows("cantostr([print])", "false")
        self.assertShows('cantostr([1, ["x": [tostr]]])', "false")
        self.assertLigError("x = tostr([1, print])")

    def test_without_func_is_true(self):
        self.assertShows('cantostr([1, "a", ["x": true, "y": foo]])', "true")


class DExactModuloTest(LigTestCase):
    # #57 で数は64ビットの整数と double になった。余りの符号は割る数に合わせる。
    def test_large_quotient(self):
        self.assertShows("9223372036854775807 % 10", "7")
        self.assertShows("(-9223372036854775807 - 1) % 7", "6")

    def test_sign_follows_divisor(self):
        self.assertShows("-7 % 3", "2")
        self.assertShows("7 % -3", "-2")
        self.assertShows("7.5 % -2", "-0.5")

    def test_zero_result_has_no_sign(self):
        # -0 はない（#58 の N6）
        self.assertShows("-6 % 3", "0")
        self.assertShows("6 % -3", "0")
        self.assertShows("6.0 % -3", "0.0")

    def test_fractions(self):
        # 実数を含めば実数の余り（double の計算そのまま）
        self.assertShows("5.5 % 2", "1.5")
        self.assertShows("-0.5 % 0.25", "0.0")
        self.assertShows("7 % 2.0", "1.0")

    def test_division_by_zero_still_error(self):
        self.assertLigError("x = 1 % 0")
        self.assertLigError("x = 1.5 % 0.0")


class EWhitespaceTest(LigTestCase):
    BAD_SPACES = [
        "\u00a0",  # NBSP
        "\u000b",  # 垂直タブ
        "\u000c",  # 改ページ
        "\u3000",  # 全角スペース
        "\u2028",  # 行区切り
        "\u2009",  # 細いスペース
        "\u0085",  # NEL
        "\r",  # 単独の復帰
        "\u001c",
    ]

    def test_other_whitespace_in_code_is_lig_error(self):
        for ch in self.BAD_SPACES:
            for src in [f'print{ch}("ok")', f'{ch}print("ok")', f'print("ok"){ch}',
                        f"x ={ch}1", f"x = [1,{ch}2]"]:
                with self.subTest(src=src):
                    self.assertEqual(outcome(src), "error")

    def test_control_and_non_ascii_characters_in_code(self):
        for ch in ["\x00", "\x07", "\x7f", "é", "名", "\U0001F600"]:
            with self.subTest(ch=ch):
                self.assertEqual(outcome(f"x = 1{ch}"), "error")
                self.assertEqual(outcome(f"{ch} = 1"), "error")

    def test_space_and_tab_are_separators(self):
        self.assertOutput('print\t("ok")', "ok\n")
        self.assertOutput('x\t=\t1 \nprint(tostr(x))', "1\n")

    def test_crlf_is_a_newline(self):
        self.assertOutput('print("a")\r\nprint("b")\r\n', "a\nb\n")

    def test_unicode_allowed_in_strings_and_comments(self):
        self.assertOutput('// コメント\u00a0\u3000\nprint("\u00a0\u3000\u000b")', "\u00a0\u3000\u000b\n")
        self.assertOutput('/* \u2028 */ print("a")', "a\n")


class NoHostExceptionTest(unittest.TestCase):
    def test_deep_nesting(self):
        out, err = run_until_error('print("a")\nx = ' + "(" * 100000 + "1" + ")" * 100000)
        self.assertEqual(err.line, 2)
        self.assertEqual(outcome("x = " + "(" * 100000 + "1" + ")" * 100000), "error")
        self.assertEqual(outcome("x = " + "[" * 100000 + "]" * 100000), "error")
        self.assertEqual(outcome("x = " + "- " * 1000000 + "1"), "error")

    def test_too_large_values(self):
        self.assertEqual(outcome('x = "a" * 1e30'), "error")
        self.assertEqual(outcome('x = "a" * 1e6000'), "error")
        self.assertEqual(outcome("x = [1, 2][1e6000]"), "error")
        self.assertEqual(outcome("x = [1, 2][-1e6000]"), "error")
        self.assertEqual(outcome("x = [1 .. 1e6000]"), "error")
        self.assertEqual(outcome('x = set("ab", 1e6000, "c")'), "error")

    def test_long_literals(self):
        # 64ビットを超える書き方は、どれほど長くても lig の Error になる（#58 の N9）。
        self.assertEqual(outcome("x = 0x" + "F" * 6000), "error")
        self.assertEqual(outcome("x = 0b" + "1" * 20000), "error")
        self.assertEqual(outcome("x = 0x" + "0" * 6000 + "1"), "ok")
        self.assertEqual(outcome("x = 1" + "0" * 6000), "error")
        self.assertEqual(outcome("x = 1" + "0" * 6000 + ".0"), "error")
        self.assertEqual(outcome("x = 0." + "0" * 6000 + "1"), "ok")

    def test_random_inputs_only_raise_lig_errors(self):
        # どんな入力でも、Python の例外を出さず lig の Error として報告する。
        pieces = [
            "x", "y", " ", "\t", "\n", "    ", "=", "+", "-", "*", "/", "%", "^",
            "==", "<", "..", "...", "and", "not", "(", ")", "[", "]", "{", ",", ":",
            '"', "\\", "\\u{", "}", "1", "0", "-5", "1e5", "0x1F", "1_0", ".5", "5.",
            "print", "tostr", "tonum", "set", "append", "count", "true", "num",
            "//", "/*", "*/", "\u00a0", "\u000b", "\r", "\x00", "あ", '"a"', "1e6144",
            # Python の int の桁数の上限（4300桁）に関わる大きな数
            "1e5000", "-1e5000", "1e-6000", "0x" + "F" * 5000, "0b" + "1" * 20000,
        ]
        rng = random.Random(20261211)
        for _ in range(3000):
            src = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 25)))
            with self.subTest(src=src):
                self.assertIn(outcome(src), ("ok", "error"))


class CliNoTracebackTest(unittest.TestCase):
    def test_nbsp_reports_lig_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "main.lig")
            with open(path, "w", encoding="utf-8") as f:
                f.write('print\u00a0("ok")\n')
            r = subprocess.run(
                [sys.executable, "-m", "lig", path],
                cwd=ROOT, capture_output=True, encoding="utf-8",
            )
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stderr, r"^Error: .+ \(line 1\)\n$")
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
