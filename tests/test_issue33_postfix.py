"""Issue #33 の最新の判断のうち、後置きの演算子の1つの値だけの定義（operator の定義が必要）。"""

import unittest

from support import LigTestCase, run_until_error

BANG = "operator (num) ! as (n)\n    return n * 100\n"


class PostfixNeedsDefinitionTest(LigTestCase):
    def test_from_review_needs_definition(self):
        # #29 の独立レビューの例：operator の定義がなければ、定義を勧める Error
        out, err = run_until_error('print("x")\n0 ! = count([1, 2])')
        self.assertEqual(out, "")
        self.assertEqual(err.message, "'!' is not defined as an operator; define it first, e.g. operator (num) ! as (x)")

    def test_with_definition(self):
        self.assertOutput("0 ! = count([1, 2])\n" + BANG + "print(tostr([0 !, 1 !]))", "[2, 100]\n")

    def test_example_uses_value_sets(self):
        out, err = run_until_error("[] last = 0")
        self.assertIn("e.g. operator (vec) last as (x)", err.message)

    def test_wrong_fixity(self):
        # 中置きの定義しかない記号で後置きの1つの値だけの定義を書く
        src = "operator (num) ! (num) as (a, b)\n    return 0\n0 ! = 1"
        out, err = run_until_error(src)
        self.assertEqual(
            err.message,
            "'!' is not defined as a postfix operator; define it first, e.g. operator (num) ! as (x)",
        )

    def test_postfix_and_infix_value_definitions(self):
        src = (
            "0 ! = 1\n1 ! 2 = 3\n"
            + BANG
            + "operator (num) ! (num) as (a, b)\n    return a + b\n"
            + "print(tostr([0 !, 1 ! 2, 5 !, 5 ! 5]))"
        )
        self.assertOutput(src, "[1, 3, 500, 10]\n")
        out, err = run_until_error(src + "\nx = 1 ! - 2")
        self.assertEqual(err.details, ["1 ! (- 2)", "(1 !) - 2"])


if __name__ == "__main__":
    unittest.main()
