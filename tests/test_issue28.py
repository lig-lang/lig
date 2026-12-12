"""Issue #28 の判断（(b)：外の for の変数は、関数や演算子から見た「外の変数」に数えない）。"""

import unittest

from support import LigTestCase, run_until_error


class OuterForVariableTest(LigTestCase):
    def test_argument_name_may_match_outer_for_variable(self):
        src = (
            "function f(dec) as (n)\n"
            "    return n * 2\n"
            "for n in [1, 2]\n"
            "    print(tostr(f(n + 10)))\n"
        )
        self.assertOutput(src, "22\n24\n")

    def test_inner_variable_may_match_outer_for_variable(self):
        src = (
            "function f()\n"
            "    i = 5\n"
            "    return i\n"
            "for i in [1]\n"
            "    print(tostr(f()) + tostr(i))\n"
        )
        self.assertOutput(src, "51\n")

    def test_inner_for_may_reuse_outer_for_name(self):
        src = (
            "function f()\n"
            "    total = 0\n"
            "    for i in [1, 2, 3]\n"
            "        total = total + i\n"
            "    return total\n"
            "for i in [10]\n"
            "    print(tostr(f() + i))\n"
        )
        self.assertOutput(src, "16\n")

    def test_outer_for_variable_is_not_seen_inside(self):
        # 外の変数に数えないので、代入していない名前は関数の中では記号になる
        src = "function f()\n    return x\nfor x in [1]\n    print(tostr(f()))"
        self.assertOutput(src, "x\n")

    def test_assigned_outer_variable_still_counts(self):
        # = で代入する外の変数は、今までどおり「外の変数」
        self.assertLigError("n = 1\nfunction f(dec) as (n)\n    return n")
        self.assertLigError("x = 1\nfunction f()\n    for x in [2]\n        print(\"x\")")

    def test_same_scope_rules_unchanged(self):
        self.assertLigError("for i in [1]\n    i = 2")
        self.assertLigError("for i in [1]\n    for i in [2]\n        print(\"x\")")
        self.assertLigError("function g()\n    return 1\nfor g in [1]\n    print(\"x\")")

    def test_operator_body(self):
        src = (
            "operator (vec) dot (vec) as (a, b)\n"
            "    total = 0\n"
            "    for i in [0 .. count(a) - 1]\n"
            "        total = total + a[i] * b[i]\n"
            "    return total\n"
            "for i in [1]\n"
            "    print(tostr([1, 2] dot [3, 4]))\n"
        )
        self.assertOutput(src, "11\n")


if __name__ == "__main__":
    unittest.main()
