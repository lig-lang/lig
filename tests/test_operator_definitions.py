"""仕様 6：演算子の定義（中置き・前置き）。Issue #26 の判断は tests/test_issue26.py で固定する。"""

import unittest

from support import LigTestCase, run_until_error

DOT = (
    "operator (vec) dot (vec) as (a, b)\n"
    "    total = 0\n"
    "    for i in [0 .. count(a) - 1]\n"
    "        total = total + a[i] * b[i]\n"
    "    return total\n"
)


class InfixTest(LigTestCase):
    def test_word_operator_from_spec_example(self):
        self.assertOutput(DOT + "print(tostr([1, 2, 3] dot [4, 5, 6]))", "32\n")

    def test_symbol_operator(self):
        src = "operator (str) <+> (str) as (a, b)\n    return a + \" \" + b\nprint(\"a\" <+> \"b\")"
        self.assertOutput(src, "a b\n")

    def test_builtin_symbol_for_new_sets(self):
        src = "operator (vec) + (vec) as (a, b)\n    return [a ..., b ...]\nprint(tostr([1] + [2, 3]))"
        self.assertOutput(src, "[1, 2, 3]\n")

    def test_builtin_combination_still_builtin(self):
        src = "operator (vec) + (vec) as (a, b)\n    return [a ..., b ...]\nprint(tostr(1 + 2))\nprint(\"a\" + \"b\")"
        self.assertOutput(src, "3\nab\n")

    def test_overloads_by_set(self):
        src = (
            'operator (vec) mix (vec) as (a, b)\n    return "vec vec"\n'
            'operator (str) mix (num) as (a, b)\n    return "str num"\n'
            'print([] mix [])\nprint("a" mix 1)\n'
        )
        self.assertOutput(src, "vec vec\nstr num\n")

    def test_earlier_definition_wins(self):
        src = (
            'operator (vec) pick (vec) as (a, b)\n    return "first"\n'
            'operator (vec) pick (vec) as (c, d)\n    return "second"\n'
            "print([] pick [])\n"
        )
        self.assertOutput(src, "first\n")


class PrefixTest(LigTestCase):
    def test_builtin_symbol_prefix_for_vec(self):
        src = (
            "operator - (vec) as (v)\n"
            "    r = []\n"
            "    for x in v\n"
            "        r = append(r, - x)\n"
            "    return r\n"
            "print(tostr(- [1, 2]))\n"
            "print(tostr(- 3))\n"
        )
        self.assertOutput(src, "[-1, -2]\n-3\n")

    def test_word_prefix(self):
        src = "operator twice (num) as (n)\n    return n * 2\nprint(tostr(twice 4))\nprint(tostr(twice twice 4))"
        self.assertOutput(src, "8\n16\n")


class PrecedenceTest(LigTestCase):
    def test_user_infix_is_weaker_than_plus(self):
        # 強さ：+ -（5）の後に、利用者の中置き（6）
        self.assertOutput(DOT + "print(tostr(([1, 2] dot [3, 4]) + 1))", "12\n")
        self.assertLigError(DOT + "x = [1, 2] dot [3, 4] + 1")  # [1, 2] dot ([3, 4] + 1)

    def test_user_infix_is_stronger_than_comparison(self):
        self.assertOutput(DOT + "print(tostr([1, 2] dot [3, 4] == 11))", "true\n")

    def test_user_prefix_has_prefix_strength(self):
        twice = "operator twice (num) as (n)\n    return n * 2\n"
        self.assertOutput(twice + "print(tostr(twice 3 ^ 2))", "18\n")  # ^ が前置きより強い
        self.assertOutput(twice + "print(tostr(twice 3 * 2))", "12\n")  # 前置きが * より強い
        self.assertOutput(twice + "print(tostr(2 ^ twice 1))", "4\n")  # ^ の右側の前置き


class RegistrationTest(LigTestCase):
    def test_usable_before_definition_in_source(self):
        # 演算子の定義は、実行前にまとめて登録する
        src = "print(tostr([1] dot [2]))\n" + DOT
        self.assertOutput(src, "2\n")

    def test_cannot_define_inside_if_or_function(self):
        self.assertLigError("if true\n    operator (vec) dot (vec) as (a, b)\n        return 1")
        self.assertLigError("function f()\n    operator (vec) dot (vec) as (a, b)\n        return 1")
        self.assertLigError("while false\n    operator - (vec) as (a)\n        return 1")


class BuiltinOverlapTest(LigTestCase):
    def test_redefining_builtin_combination_is_error(self):
        out, err = run_until_error('print("a")\noperator (num) + (num) as (a, b)\n    return 0')
        self.assertEqual(out, "")

    def test_one_value_definition_overlapping_builtin_is_error(self):
        self.assertLigError("1 + 1 = 3")


class NameTest(LigTestCase):
    def test_operator_name_cannot_be_variable_or_function(self):
        self.assertLigError(DOT + "dot = 1")
        self.assertLigError(DOT + "function dot()\n    return 1")

    def test_names_containing_operator_do_not_collide(self):
        src = DOT + "dotty = 1\nx.dot = 2\nprint(tostr(dotty + x.dot))"
        self.assertOutput(src, "3\n")

    def test_operator_body_has_its_own_scope(self):
        src = DOT + "print(tostr([1] dot [1]))\nprint(tostr(total))"
        self.assertOutput(src, "1\ntotal\n")


if __name__ == "__main__":
    unittest.main()
