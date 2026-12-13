"""仕様 6：組み込みの演算子（第1段階で使う分）。"""

import unittest

from support import LigTestCase


class ArithmeticTest(LigTestCase):
    def test_basic(self):
        self.assertShows("1 + 2", "3")
        self.assertShows("5 - 7", "-2")
        self.assertShows("3 * 4", "12")
        self.assertShows("7 / 2", "3.5")
        self.assertShows("2 ^ 10", "1024")

    def test_prefix(self):
        self.assertOutput("x = 5\nprint(tostr(- x))\nprint(tostr(+ x))", "-5\n5\n")

    def test_modulo_follows_python(self):
        self.assertShows("-7 % 3", "2")
        self.assertShows("7 % 3", "1")
        self.assertShows("7 % -3", "-2")

    def test_real_is_double(self):
        # 丸めの誤差はそのまま（#57）
        self.assertShows("0.1 + 0.2", "0.30000000000000004")
        self.assertShows("0.1 + 0.2 == 0.3", "false")

    def test_kinds_of_results(self):
        # #58 の N1・N2・N5
        self.assertShows("1 + 0.5", "1.5")
        self.assertShows("2 * 1.0", "2.0")
        self.assertShows("7 / 2", "3.5")
        self.assertShows("6 / 2", "3.0")
        self.assertShows("2 ^ 10", "1024")
        self.assertShows("2 ^ -1", "0.5")
        self.assertShows("2.0 ^ 2", "4.0")
        self.assertShows("4 ^ 0.5", "2.0")
        self.assertLigError("x = 2 ^ 63")
        self.assertShows("(-2) ^ 63", "-9223372036854775808")
        self.assertLigError("x = 0 ^ -1")
        self.assertLigError("x = (-8) ^ 0.5")
        self.assertLigError("x = 1 / 0.0")

    def test_integer_compare_with_real(self):
        self.assertShows("1 < 1.5", "true")
        self.assertShows("9007199254740993 > 9007199254740992.0", "true")

    def test_arithmetic_needs_num(self):
        self.assertLigError('x = 1 - "a"')
        self.assertLigError("x = [1] + [2]")


class StringOperatorTest(LigTestCase):
    def test_too_large_is_error(self):
        # 処理系の上限を超える大きさは、行番号付きの Error（#66）
        self.assertLigError('x = "ab" * 9223372036854775807')
        self.assertLigError("x = [1 .. 9223372036854775807]")
        self.assertLigError("x = [-9223372036854775807 - 1 .. 9223372036854775807]")

    def test_concat(self):
        self.assertPrints('"ab" + "cd"', "abcd")

    def test_repeat(self):
        self.assertPrints('"ab" * 3', "ababab")

    def test_str_plus_other_is_error(self):
        self.assertLigError('x = "a" + 1')
        self.assertLigError('x = 1 + "a"')


class FuncOperatorTest(LigTestCase):
    def test_func_times_vec_is_call(self):
        self.assertOutput('print * ["hi"]', "hi\n")
        self.assertShows("count * [[1, 2, 3]]", "3")


class CompareTest(LigTestCase):
    def test_dec(self):
        self.assertShows("1 < 2", "true")
        self.assertShows("2 <= 2", "true")
        self.assertShows("3 > 4", "false")
        self.assertShows("3 >= 4", "false")
        self.assertShows("1 != 2", "true")

    def test_chain(self):
        self.assertOutput("x = 5\nprint(tostr(1 < x < 10))", "true\n")
        self.assertOutput("x = 50\nprint(tostr(1 < x < 10))", "false\n")

    def test_equality_between_any_values(self):
        self.assertShows('1 == "1"', "false")
        self.assertShows("[1, [2, 3]] == [1, [2, 3]]", "true")
        self.assertShows("[1, 2] == [1, 3]", "false")
        self.assertShows('"abc" == "abc"', "true")
        self.assertShows("foo == 1", "false")

    def test_named_vector_equality(self):
        # 長さ、位置ごとの名前の有無と名前、値をすべて比べる（#70）
        self.assertShows('["x": 1] == ["y": 1]', "false")
        self.assertShows('["x": 1] == [1]', "false")
        self.assertShows('[1] == ["x": 1]', "false")
        self.assertShows('["x": 1, "y": 2] == ["y": 2, "x": 1]', "false")
        self.assertShows('["x": 1, 2] == ["x": 1, 2]', "true")
        self.assertShows('["x": 1, 2] == ["x": 1.0, 2]', "true")
        self.assertShows('["x": ["y": 1]] == ["x": ["z": 1]]', "false")
        self.assertShows('["x": 1] != ["y": 1]', "true")

    def test_one_value_definition_uses_named_equality(self):
        # 値1つの定義を選ぶときの == も同じ基準（#70）
        src = (
            'f(["x": 1]) = "named"\n'
            "function f(vec) as (v)\n"
            '    return "other"\n'
            "print(f([\"x\": 1]))\n"
            "print(f([1]))\n"
            "print(f([\"y\": 1]))\n"
        )
        self.assertOutput(src, "named\nother\nother\n")

    def test_str_order_by_code_point(self):
        self.assertShows('"a" < "b"', "true")
        self.assertShows('"Z" < "a"', "true")
        self.assertShows('"あ" > "z"', "true")

    def test_order_needs_same_dec_or_str(self):
        self.assertLigError('x = 1 < "a"')
        self.assertLigError("x = [1] < [2]")


class LogicTest(LigTestCase):
    def test_and_or_not(self):
        self.assertShows("1 == 1 and 2 == 2", "true")
        self.assertShows("1 == 2 or 2 == 2", "true")
        self.assertShows("not 1 == 2", "true")


class PrecedenceTest(LigTestCase):
    def test_order(self):
        self.assertShows("1 + 2 * 3", "7")
        self.assertShows("(1 + 2) * 3", "9")
        self.assertShows("2 * 3 ^ 2", "18")
        self.assertShows("10 - 4 - 3", "3")

    def test_power_is_right_associative(self):
        self.assertShows("2 ^ 3 ^ 2", "512")

    def test_power_binds_tighter_than_prefix(self):
        self.assertOutput("x = 2\nprint(tostr(- x ^ 2))", "-4\n")

    def test_comparison_below_arithmetic(self):
        self.assertShows("1 + 1 == 2", "true")

    def test_not_and_or(self):
        self.assertShows("not 1 == 1 or 1 == 1", "true")
        self.assertShows("1 == 2 and 1 == 1 or 1 == 1", "true")


if __name__ == "__main__":
    unittest.main()
