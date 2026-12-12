"""Issue #33：operator の定義がない1つの値だけの演算子の定義（中置き・前置き・名前どうし）。

後置きは tests/test_issue33_postfix.py。
"""

import unittest

from support import LigTestCase, run_until_error
from test_cli import run_file


class InfixTest(LigTestCase):
    def test_from_review(self):
        # #27 の独立レビューの最小再現
        self.assertOutput("1 dot 2 = 3\nprint(tostr(1 dot 2))", "3\n")

    def test_various_values(self):
        self.assertOutput("[] dot [] = 5\nprint(tostr([] dot []))", "5\n")
        self.assertOutput('"a" cat "b" = "ab"\nprint("a" cat "b")', "ab\n")
        self.assertOutput("[1, [2]] dot (3) = 7\nprint(tostr([1, [2]] dot (3)))", "7\n")
        self.assertOutput("a dot b = 1\nprint(tostr(a dot b))", "1\n")  # 名前は記号

    def test_no_match_is_error(self):
        self.assertLigError("1 dot 2 = 3\nx = 1 dot 3")

    def test_shapes_add_fixities_to_known_symbols(self):
        # 前置きとして見つかった neg も、中置きの形なら中置きとして足す
        src = "neg 1 = 0\n1 neg 2 = 3\nprint(tostr([neg 1, 1 neg 2]))"
        self.assertOutput(src, "[0, 3]\n")
        src = "operator neg (dec) as (n)\n    return 5\n1 neg 2 = 3\nprint(tostr([neg 9, 1 neg 2]))"
        self.assertOutput(src, "[5, 3]\n")

    def test_word_without_comparison_definition_is_operator(self):
        # comparison の定義がなければ、計算の演算子として読む（つながりは使えない）
        self.assertOutput("[] lt [] = true\nprint(tostr([] lt []))", "true\n")
        self.assertLigError("[] lt [] = true\nx = [] lt [] lt []")


class PrefixTest(LigTestCase):
    def test_number_and_str(self):
        self.assertOutput("neg 1 = 0\nprint(tostr(neg 1))", "0\n")
        self.assertOutput('neg "a" = 9\nprint(tostr(neg "a"))', "9\n")


class NamesOnlyTest(LigTestCase):
    def test_both_can_be_operators_is_error(self):
        out, err = run_until_error('print("x")\na b = 1')
        self.assertEqual(out, "")
        self.assertEqual(
            err.message,
            "'a b = 1' cannot tell which name is the operator: "
            "'a' may be a prefix operator, or 'b' may be a postfix operator",
        )
        self.assertEqual(
            err.details,
            [
                "to make 'a' a prefix operator, define it first: operator a (sym) as (x)",
                "to make 'b' a postfix operator, define it first: operator (sym) b as (x)",
            ],
        )
        self.assertEqual(err.line, 2)

    def test_cli_output(self):
        r = run_file("a b = 1\n")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(
            r.stderr,
            "Error: 'a b = 1' cannot tell which name is the operator: "
            "'a' may be a prefix operator, or 'b' may be a postfix operator (line 1):\n"
            "  to make 'a' a prefix operator, define it first: operator a (sym) as (x)\n"
            "  to make 'b' a postfix operator, define it first: operator (sym) b as (x)\n",
        )

    def test_following_the_advice_works(self):
        # 先に定義したものから使うので、1つの値だけの定義を先に書く
        src = "a b = 1\noperator a (sym) as (x)\n    return 0\nprint(tostr(a b))\nprint(tostr(a c))"
        self.assertOutput(src, "1\n0\n")

    def test_only_one_can_be_operator(self):
        # 変数は演算子になれないので、もう片方が前置きになる（変数は実行前に値がなく Error）
        out, err = run_until_error("b = 2\na b = 1")
        self.assertIn("no value", str(err))


class ElementLikeTest(LigTestCase):
    def test_name_with_brackets_is_read_as_element(self):
        out, err = run_until_error('print("x")\nneg [] = 0')
        self.assertEqual(out, "")
        self.assertEqual(err.message, "'neg[]' is read as taking an element of 'neg', so it cannot define an operator")
        self.assertEqual(err.details, ["to make 'neg' a prefix operator, define it first: operator neg (vec) as (x)"])
        self.assertLigError("neg [5] = 0")

    def test_variable_element_keeps_set_message(self):
        out, err = run_until_error("x = [1]\nx[0] = 3")
        self.assertIn("use set", str(err))

    def test_name_with_parentheses_is_function_definition(self):
        self.assertOutput("neg (1) = 0\nprint(tostr(neg(1)))", "0\n")

    def test_with_operator_definition_brackets_work(self):
        src = "neg [] = 0\noperator neg (vec) as (v)\n    return 1\nprint(tostr([neg [], neg [5]]))"
        self.assertOutput(src, "[0, 1]\n")


class UnchangedTest(LigTestCase):
    def test_ordinary_statements(self):
        self.assertOutput("x = 1\ny = x + 1\nprint(tostr(y))", "2\n")
        self.assertOutput("fact(0) = 1\nfunction fact(dec) as (n)\n    return n * fact(n - 1)\nprint(tostr(fact(4)))", "24\n")

    def test_not_at_top_level(self):
        self.assertLigError("function f()\n    1 dot 2 = 3")
        self.assertLigError("if true\n    1 dot 2 = 3")


if __name__ == "__main__":
    unittest.main()
