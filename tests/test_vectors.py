"""仕様 4：ベクトル。"""

import unittest

from support import LigTestCase


class VectorLiteralTest(LigTestCase):
    def test_literals(self):
        self.assertShows("[5, 2, 9]", "[5, 2, 9]")
        self.assertShows('["x": 3, "y": 4]', '["x": 3, "y": 4]')
        self.assertShows("[[1, 2], [3]]", "[[1, 2], [3]]")
        self.assertShows("[]", "[]")

    def test_multiline_with_trailing_comma(self):
        src = (
            "students = [\n"
            '    ["name": "Tanaka", "score": 80],\n'
            '    ["name": "Sato", "score": 92],\n'
            "]\n"
            "print(tostr(count(students)))"
        )
        self.assertOutput(src, "2\n")

    def test_duplicate_names_are_error(self):
        self.assertLigError('a = ["x": 1, "x": 2]')


class AccessTest(LigTestCase):
    def test_index_from_zero(self):
        self.assertShows("[5, 2, 9][0]", "5")
        self.assertShows("[5, 2, 9][2]", "9")

    def test_named_access(self):
        self.assertOutput('point = ["x": 3, "y": 4]\nprint(tostr(point["y"]))', "4\n")

    def test_named_elements_have_numbers(self):
        self.assertOutput('point = ["x": 3, "y": 4]\nprint(tostr(point[1]))', "4\n")

    def test_negative_index(self):
        self.assertShows("[5, 2, 9][-1]", "9")
        self.assertPrints('"abc"[-1]', "c")

    def test_range_access(self):
        self.assertPrints('"abcdef"[1 .. 3]', "bcd")
        self.assertShows("[10, 20, 30, 40][1 .. 2]", "[20, 30]")

    def test_out_of_range_is_error(self):
        self.assertLigError("x = [1, 2][2]")
        self.assertLigError('x = "ab"[5]')
        self.assertLigError('x = ["x": 1]["y"]')

    def test_non_integer_index_is_error(self):
        self.assertLigError("a = [1, 2]\nx = a[1.5]")


class SetAppendTest(LigTestCase):
    def test_set(self):
        self.assertOutput("a = [1, 2, 3]\na = set(a, 1, 7)\nprint(tostr(a))", "[1, 7, 3]\n")

    def test_append(self):
        self.assertOutput("a = [1, 2]\na = append(a, 3)\nprint(tostr(a))", "[1, 2, 3]\n")

    def test_append_is_spread_shorthand(self):
        self.assertOutput("a = [1, 2]\nprint(tostr(append(a, 3) == [a ..., 3]))", "true\n")

    def test_set_and_append_on_str(self):
        self.assertPrints('set("abc", 1, "x")', "axc")
        self.assertPrints('append("ab", "c")', "abc")

    def test_str_takes_only_one_character(self):
        self.assertLigError('x = append("ab", "cd")')
        self.assertLigError('x = set("abc", 0, "xy")')
        self.assertLigError('x = append("ab", 1)')

    def test_set_out_of_range_is_error(self):
        self.assertLigError("x = set([1], 3, 0)")


class SpreadRangeTest(LigTestCase):
    def test_spread(self):
        self.assertOutput("a = [1, 2]\nprint(tostr([0, a ..., 3]))", "[0, 1, 2, 3]\n")

    def test_range(self):
        self.assertShows("[1 .. 5]", "[1, 2, 3, 4, 5]")
        self.assertShows("count([1 .. 100])", "100")

    def test_descending_range_is_empty(self):
        # #45 の3
        self.assertShows("[3 .. 1]", "[]")
        self.assertShows("reverse([1 .. 3])", "[3, 2, 1]")

    def test_range_with_expressions(self):
        self.assertOutput("a = [5, 6, 7]\nprint(tostr([0 .. count(a) - 1]))", "[0, 1, 2]\n")

    def test_range_ends_must_be_integers(self):
        self.assertLigError("x = [1 .. 2.5]")
        self.assertLigError("x = [0.5 .. 2]")


if __name__ == "__main__":
    unittest.main()
