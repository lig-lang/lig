"""仕様 10：組み込みの関数。"""

import unittest

from support import LigTestCase, run


class StringFunctionTest(LigTestCase):
    def test_contains(self):
        self.assertShows('contains("banana", "nan")', "true")
        self.assertShows('contains("banana", "x")', "false")

    def test_find(self):
        self.assertShows('find("banana", "an")', "1")
        self.assertShows('find("日本語", "語")', "2")

    def test_find_missing_is_error(self):
        self.assertLigError('x = find("banana", "x")')

    def test_replace_all(self):
        self.assertPrints('replace("a-b-c", "-", "+")', "a+b+c")

    def test_split_and_join(self):
        self.assertShows('count(split("a,b,c", ","))', "3")
        self.assertPrints('split("a,b,c", ",")[1]', "b")
        self.assertPrints('join(["a", "b", "c"], "-")', "a-b-c")
        self.assertPrints('join(split("x y z", " "), "")', "xyz")

    def test_upper_lower_trim(self):
        self.assertPrints('upper("abC")', "ABC")
        self.assertPrints('lower("AbC")', "abc")
        self.assertPrints('trim("  a b  ")', "a b")

    def test_startswith_endswith(self):
        self.assertShows('startswith("lig.lig", "lig")', "true")
        self.assertShows('endswith("lig.lig", ".lig")', "true")
        self.assertShows('endswith("lig.lig", ".py")', "false")

    def test_string_functions_need_str(self):
        self.assertLigError("x = upper(1)")
        self.assertLigError('x = contains("a", 1)')


class NumberFunctionTest(LigTestCase):
    def test_abs(self):
        self.assertShows("abs(-2.5)", "2.5")
        self.assertShows("abs(3)", "3")

    def test_floor_ceil(self):
        self.assertShows("floor(2.7)", "2")
        self.assertShows("floor(-2.1)", "-3")
        self.assertShows("ceil(2.1)", "3")
        self.assertShows("ceil(-2.7)", "-2")

    def test_round_half_away_from_zero(self):
        # 四捨五入で、整数を返す（#58 の N7）
        self.assertShows("round(2.5)", "3")
        self.assertShows("round(3.5)", "4")
        self.assertShows("round(2.4)", "2")
        self.assertShows("round(-2.5)", "-3")
        self.assertShows("round(-0.4)", "0")
        self.assertShows("round(7)", "7")

    def test_floor_ceil_return_integers(self):
        self.assertShows("floor(2.7)", "2")
        self.assertShows("floor(-2.1)", "-3")
        self.assertShows("ceil(2.1)", "3")
        self.assertShows("ceil(-2.7)", "-2")
        self.assertShows("floor(5)", "5")
        self.assertLigError("x = floor(1e300)")

    def test_abs_keeps_kind(self):
        self.assertShows("abs(-2)", "2")
        self.assertShows("abs(-2.0)", "2.0")
        self.assertLigError("x = abs(-9223372036854775807 - 1)")

    def test_sqrt(self):
        self.assertShows("sqrt(16)", "4.0")
        self.assertShows("sqrt(2)", "1.4142135623730951")
        self.assertShows("sqrt(0)", "0.0")
        self.assertLigError("x = sqrt(-1)")

    def test_number_functions_need_dec(self):
        self.assertLigError('x = abs("1")')


class VectorFunctionTest(LigTestCase):
    def test_min_max_sum(self):
        self.assertShows("min([5, 2, 9])", "2")
        self.assertShows("max([5, 2, 9])", "9")
        self.assertShows("sum([5, 2, 9])", "16")
        self.assertShows("sum([0.1, 0.2])", "0.30000000000000004")
        self.assertShows("sum([1, 2.0])", "3.0")

    def test_sum_adds_from_the_front(self):
        # 0 から始めて、前から順に + で足す（#68）
        self.assertShows("sum([1e16, 1.0, -1e16])", "0.0")
        self.assertShows("sum([1e16, -1e16, 1.0])", "1.0")
        self.assertShows("sum([9223372036854775807, -1, 0.5])", "9.223372036854776e18")
        self.assertLigError("x = sum([9223372036854775807, 1, 0.0])")
        self.assertShows("sum([0.0, 9223372036854775807, 1])", "9.223372036854776e18")
        self.assertShows("sum([])", "0")
        self.assertShows("min([2, 1.5])", "1.5")
        self.assertShows("max([2, 2.0])", "2")

    def test_sort_reverse(self):
        self.assertShows("sort([5, 2, 9])", "[2, 5, 9]")
        self.assertShows("reverse([5, 2, 9])", "[9, 2, 5]")

    def test_sort_str_elements_by_code_point(self):
        self.assertShows('sort(["b", "a", "C"]) == ["C", "a", "b"]', "true")

    def test_sort_mixed_is_error(self):
        self.assertLigError('x = sort([1, "a"])')


class RandomTest(LigTestCase):
    def test_random_range(self):
        out = run("x = random()\nprint(tostr(0 <= x and x < 1))\n" * 50)
        self.assertEqual(out, "true\n" * 50)

    def test_randint_inclusive(self):
        out = run("print(tostr(randint(1, 3)))\n" * 200)
        self.assertEqual(set(out.split()), {"1", "2", "3"})

    def test_randint_needs_integers(self):
        self.assertLigError("x = randint(1, 2.5)")
        self.assertLigError("x = randint(0.5, 2)")


if __name__ == "__main__":
    unittest.main()
