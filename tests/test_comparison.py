"""仕様 6：comparison による比較の定義（Issue #26 の判断）。"""

import unittest

from support import LigTestCase, run_until_error

SUM_LT = "comparison (vec) < (vec) as (a, b)\n    return sum(a) < sum(b)\n"
SUBSET = (
    "comparison (vec) subset (vec) as (a, b)\n"
    "    for x in a\n"
    "        found = false\n"
    "        for y in b\n"
    "            if x == y\n"
    "                found = true\n"
    "        if not found\n"
    "            return false\n"
    "    return true\n"
)


class DefinitionTest(LigTestCase):
    def test_example_from_spec(self):
        self.assertOutput(SUM_LT + "print(tostr([1, 2] < [5]))\nprint(tostr([9] < [1, 2]))", "true\nfalse\n")

    def test_all_order_symbols(self):
        for sym in ["<", ">", "<=", ">="]:
            with self.subTest(sym=sym):
                src = f'comparison (vec) {sym} (vec) as (a, b)\n    return true\nprint(tostr([] {sym} []))'
                self.assertOutput(src, "true\n")

    def test_new_word(self):
        self.assertOutput(SUBSET + "print(tostr([1] subset [1, 2]))\nprint(tostr([3] subset [1]))", "true\nfalse\n")

    def test_builtin_combinations_still_builtin(self):
        self.assertOutput(SUM_LT + 'print(tostr(1 < 2))\nprint(tostr("b" < "a"))', "true\nfalse\n")

    def test_other_sets(self):
        src = 'comparison (str) < (dec) as (s, n)\n    return count(s) < n\nprint(tostr("ab" < 3))'
        self.assertOutput(src, "true\n")


class BoolOnlyTest(LigTestCase):
    def test_non_bool_result_is_error(self):
        out, err = run_until_error('comparison (vec) lt (vec) as (a, b)\n    return 1\nprint("x")\ny = [] lt []')
        self.assertEqual(out, "x\n")
        self.assertEqual(err.line, 4)
        self.assertLigError("comparison (vec) lt (vec) as (a, b)\n    return 0\nx = [] lt []")
        self.assertLigError('comparison (vec) lt (vec) as (a, b)\n    print("no return")\nx = [] lt []')

    def test_one_value_definition_must_be_bool(self):
        self.assertLigError("comparison (vec) lt (vec) as (a, b)\n    return true\n[] lt [] = 1")
        self.assertOutput("[] lt [] = true\ncomparison (vec) lt (vec) as (a, b)\n    return false\n"
                          "print(tostr([[] lt [], [1] lt []]))", "[true, false]\n")


class StrengthTest(LigTestCase):
    def test_same_strength_as_builtin_comparison(self):
        dot = "operator (vec) dot (vec) as (a, b)\n    return [a ..., b ...]\n"
        # 利用者の中置き（6）は比較（7）より強い。比較は not（8）より強い。
        self.assertOutput(dot + SUM_LT + "print(tostr([1] dot [2] < [9]))", "true\n")
        self.assertOutput(SUM_LT + "print(tostr(not [5] < [1]))", "true\n")
        self.assertOutput(SUM_LT + "print(tostr([1] < [2] and true))", "true\n")


class ChainTest(LigTestCase):
    def test_chain_of_user_comparisons(self):
        self.assertOutput(SUM_LT + "print(tostr([1] < [2] < [3]))\nprint(tostr([1] < [3] < [2]))", "true\nfalse\n")

    def test_mixed_with_builtin(self):
        src = SUM_LT + SUBSET + "print(tostr([1] subset [1, 2] < [9] == [9]))"
        # ([1] subset [1, 2]) and ([1, 2] < [9]) and ([9] == [9])
        self.assertOutput(src, "true\n")

    def test_middle_is_computed_once(self):
        src = (
            SUM_LT
            + "n = 0\n"
            + "function mid()\n    n = n + 1\n    return [2]\n"
            + "print(tostr([1] < mid() < [3]))\nprint(tostr(n))\n"
        )
        self.assertOutput(src, "true\n1\n")

    def test_stops_when_false(self):
        src = (
            SUM_LT
            + "n = 0\n"
            + "function last()\n    n = n + 1\n    return [9]\n"
            + "print(tostr([5] < [1] < last()))\nprint(tostr(n))\n"
        )
        self.assertOutput(src, "false\n0\n")


class RestrictionTest(LigTestCase):
    def test_equality_cannot_be_defined(self):
        self.assertLigError("comparison (vec) == (vec) as (a, b)\n    return true")
        self.assertLigError("comparison (vec) != (vec) as (a, b)\n    return true")
        self.assertLigError("[] == [] = true")
        self.assertLigError("[] != [] = true")

    def test_builtin_combinations_cannot_be_defined(self):
        self.assertLigError("comparison (dec) < (dec) as (a, b)\n    return true")
        self.assertLigError("comparison (str) >= (str) as (a, b)\n    return true")
        self.assertLigError("1 < 2 = false")

    def test_non_comparison_symbols(self):
        for sym in ["+", "*", "and", "or", "..", "..."]:
            with self.subTest(sym=sym):
                self.assertLigError(f"comparison (vec) {sym} (vec) as (a, b)\n    return true")

    def test_comparison_symbols_cannot_be_operators(self):
        self.assertLigError("operator (vec) < (vec) as (a, b)\n    return true")

    def test_same_symbol_for_operator_and_comparison(self):
        self.assertLigError(
            "operator (vec) dot (vec) as (a, b)\n    return 1\n"
            "comparison (vec) dot (vec) as (a, b)\n    return true"
        )
        self.assertLigError(
            "comparison (vec) dot (vec) as (a, b)\n    return true\n"
            "operator dot (vec) as (a)\n    return 1"
        )

    def test_infix_only(self):
        self.assertLigError("comparison lt (vec) as (a)\n    return true")
        self.assertLigError("comparison (vec) lt as (a)\n    return true")

    def test_only_at_top_level(self):
        self.assertLigError("if true\n    comparison (vec) lt (vec) as (a, b)\n        return true")
        self.assertLigError("function f()\n    comparison (vec) lt (vec) as (a, b)\n        return true")

    def test_name_rank(self):
        lt = "comparison (vec) lt (vec) as (a, b)\n    return true\n"
        for src in ["lt = 1", "x = lt", "function lt()\n    return 1"]:
            with self.subTest(src=src):
                self.assertLigError(lt + src)


class SameRulesAsOperatorTest(LigTestCase):
    def test_no_matching_definition(self):
        self.assertLigError(SUM_LT + 'x = [1] < "a"')
        self.assertLigError("x = [1] < [2]")

    def test_as_errors(self):
        self.assertLigError("comparison (vec) lt (vec) as (a)\n    return true")
        self.assertLigError("comparison (vec) lt (vec)\n    return true")

    def test_registered_before_running(self):
        self.assertOutput("print(tostr([1] < [2]))\n" + SUM_LT, "true\n")

    def test_earlier_definition_wins(self):
        src = "[] < [] = true\n" + SUM_LT + "print(tostr([] < []))"
        self.assertOutput(src, "true\n")


class OneValueDefinitionKindTest(LigTestCase):
    """Issue #33 の最新の判断：言葉の1つの値だけの定義は、operator か comparison の定義で種類が決まる。"""

    def test_builtin_comparison_symbol_needs_no_definition(self):
        self.assertOutput("[] < [] = true\nprint(tostr([] < []))", "true\n")
        self.assertOutput("[] < [] = true\nprint(tostr([] < [] < []))", "true\n")

    def test_word_with_comparison_definition_is_comparison(self):
        src = "[] lt [] = true\ncomparison (vec) lt (vec) as (a, b)\n    return false\nprint(tostr([] lt [] lt []))"
        self.assertOutput(src, "true\n")

    def test_word_with_operator_definition_is_operator(self):
        # 計算の演算子なので、比較のつながりには使えない
        src = "[] lt [] = true\noperator (vec) lt (vec) as (a, b)\n    return false\n"
        self.assertOutput(src + "print(tostr([] lt []))", "true\n")
        self.assertLigError(src + "x = [] lt [] lt []")

    def test_word_without_definition_is_error(self):
        out, err = run_until_error("[] lt [] = true")
        self.assertEqual(
            err.message,
            "'lt' is not defined as an operator; define it first, e.g. operator (vec) lt (vec) as (a, b)",
        )

    def test_operator_and_comparison_on_same_symbol_is_error(self):
        self.assertLigError("operator neg (dec) as (n)\n    return 1\ncomparison (vec) neg (vec) as (a, b)\n    return true")


if __name__ == "__main__":
    unittest.main()
