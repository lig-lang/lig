"""Issue #33：operator の定義がない1つの値だけの後置きの演算子の定義。"""

import unittest

from support import LigTestCase, run_until_error


class PostfixTest(LigTestCase):
    def test_from_review(self):
        # #29 の独立レビューの最小再現
        self.assertOutput("0 ! = count([1, 2])\nprint(tostr(0 !))", "2\n")

    def test_various_values(self):
        self.assertOutput("[] last = 0\nprint(tostr([] last))", "0\n")
        self.assertOutput('"a" ? = 1\nprint(tostr("a" ?))', "1\n")
        self.assertOutput("count([1]) ! = 2\nprint(tostr(count([1]) !))", "2\n")

    def test_names_when_only_second_can_be_operator(self):
        # true は演算子になれないので、b が後置き
        self.assertOutput("true b = 1\nprint(tostr(true b))", "1\n")

    def test_no_match_is_error(self):
        self.assertLigError("0 ! = 1\nx = 1 !")

    def test_with_infix_value_definition_all_readings(self):
        # ! が後置きにも中置きにもなる：すべての読み方を試す決まりがそのまま使われる
        src = "0 ! = 1\n1 ! 2 = 3\nprint(tostr(0 !))\nprint(tostr(1 ! 2))"
        self.assertOutput(src, "1\n3\n")
        out, err = run_until_error("0 ! = 1\n1 ! 2 = 3\nx = 1 ! - 2")
        self.assertEqual(err.details, ["1 ! (- 2)", "(1 !) - 2"])


if __name__ == "__main__":
    unittest.main()
