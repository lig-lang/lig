"""Issue #33 の最新の判断：利用者の記号・言葉の1つの値だけの演算子の定義には、
同じ記号・同じ置き方の operator（比較なら comparison）の定義が必要（仕様 6）。

後置きは tests/test_issue33_postfix.py、比較は tests/test_comparison.py。
"""

import unittest

from support import LigTestCase, run_until_error
from test_cli import run_file

DOT = "operator (dec) dot (dec) as (a, b)\n    return 0\n"


class NeedsDefinitionTest(LigTestCase):
    def test_from_spec(self):
        out, err = run_until_error('print("x")\n1 dot 2 = 3')
        self.assertEqual(out, "")
        self.assertEqual(
            err.message,
            "'dot' is not defined as an operator; define it first, "
            "e.g. operator (dec) dot (dec) as (a, b)",
        )
        self.assertEqual(err.line, 2)

    def test_cli_output(self):
        r = run_file("1 dot 2 = 3\n")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(
            r.stderr,
            "Error: 'dot' is not defined as an operator; define it first, "
            "e.g. operator (dec) dot (dec) as (a, b) (line 1)\n",
        )

    def test_prefix_needs_definition(self):
        out, err = run_until_error("neg 1 = 0")
        self.assertEqual(err.message, "'neg' is not defined as an operator; define it first, e.g. operator neg (dec) as (x)")
        out, err = run_until_error("neg [] = 0")
        self.assertEqual(err.message, "'neg' is not defined as an operator; define it first, e.g. operator neg (vec) as (x)")

    def test_example_uses_value_sets(self):
        out, err = run_until_error('"a" cat [1] = 1')
        self.assertIn("e.g. operator (str) cat (vec) as (a, b)", err.message)

    def test_names_only(self):
        out, err = run_until_error("a b = 1")
        self.assertEqual(err.message, "'a' is not defined as an operator; define it first, e.g. operator a (sym) as (x)")
        # 組み込みの名前は演算子になれないので、もう片方を示す
        out, err = run_until_error("true b = 1")
        self.assertIn("'b' is not defined as an operator", err.message)

    def test_wrong_fixity(self):
        src = "operator neg (dec) as (n)\n    return 5\n1 neg 2 = 3"
        out, err = run_until_error(src)
        self.assertEqual(
            err.message,
            "'neg' is not defined as an infix operator; define it first, "
            "e.g. operator (dec) neg (dec) as (a, b)",
        )


class WithDefinitionTest(LigTestCase):
    def test_definition_after_value_definition(self):
        # 演算子は実行前にまとめて登録するので、operator の定義は後ろでもよい
        self.assertOutput("1 dot 2 = 3\n" + DOT + "print(tostr([1 dot 2, 5 dot 5]))", "[3, 0]\n")

    def test_definition_before_value_definition(self):
        # 1つの値だけの定義を先に探すので、operator が先に書いてあっても値の定義が使われる（#45 の1）
        self.assertOutput(DOT + "1 dot 2 = 3\nprint(tostr(1 dot 2))", "3\n")

    def test_prefix_with_brackets_is_prefix(self):
        src = "neg [] = 0\noperator neg (vec) as (v)\n    return 1\nprint(tostr([neg [], neg [5]]))"
        self.assertOutput(src, "[0, 1]\n")

    def test_names_only_with_definition(self):
        src = "a b = 1\noperator a (sym) as (x)\n    return 0\nprint(tostr([a b, a c]))"
        self.assertOutput(src, "[1, 0]\n")


class BuiltinSymbolsTest(LigTestCase):
    def test_no_definition_needed(self):
        self.assertOutput("[] + [] = [9]\nprint(tostr([] + []))", "[9]\n")
        self.assertOutput("- [] = 7\nprint(tostr(- []))", "7\n")
        self.assertOutput('"a" * "b" = 2\nprint(tostr("a" * "b"))', "2\n")

    def test_builtin_combinations_still_error(self):
        self.assertLigError("1 + 1 = 3")
        self.assertLigError("- 1 = 2")


class UnchangedTest(LigTestCase):
    def test_ordinary_statements(self):
        self.assertOutput("x = 1\ny = x + 1\nprint(tostr(y))", "2\n")
        self.assertOutput("f(0) = 1\nfunction f(dec) as (n)\n    return 2\nprint(tostr([f(0), f(1)]))", "[1, 2]\n")

    def test_element_assignment_keeps_set_message(self):
        out, err = run_until_error("x = [1]\nx[0] = 3")
        self.assertIn("use set", str(err))

    def test_not_at_top_level(self):
        self.assertLigError(DOT + "function f()\n    1 dot 2 = 3")
        self.assertLigError(DOT + "if true\n    1 dot 2 = 3")


if __name__ == "__main__":
    unittest.main()
