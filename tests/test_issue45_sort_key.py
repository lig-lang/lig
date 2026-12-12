"""Issue #45 の2：sort に比べるものを渡せる。細部は #46 の判断（推奨案のとおり）で固定する。"""

import unittest

from support import LigTestCase, run_until_error

PEOPLE = (
    "function age(vec) as (p)\n"
    '    return p["age"]\n'
    "people = [\n"
    '    ["name": "A", "age": 30],\n'
    '    ["name": "B", "age": 20],\n'
    '    ["name": "C", "age": 30],\n'
    '    ["name": "D", "age": 10],\n'
    "]\n"
)


def names(expr):
    return PEOPLE + f'for p in {expr}\n    put(p["name"])\nprint("")\n'


class SortKeyTest(LigTestCase):
    def test_issue_example(self):
        self.assertOutput(names('sort(people, "key": age)'), "DBAC\n")

    def test_stable(self):
        # 同じ結果（A と C は 30）は元の順を保つ
        self.assertOutput(names('sort(people, "key": age)'), "DBAC\n")

    def test_without_key_still_works(self):
        self.assertShows("sort([3, 1, 2])", "[1, 2, 3]")

    def test_builtin_function_as_key(self):
        self.assertShows('sort(["bb", "a", "ccc"], "key": count)', '["a", "bb", "ccc"]')
        self.assertPrints('sort("cBa", "key": lower)', "aBc")

    def test_str_results(self):
        src = (
            "function second(str) as (s)\n    return s[1]\n"
            'print(tostr(sort(["az", "by", "cx"], "key": second)))\n'
        )
        self.assertOutput(src, '["cx", "by", "az"]\n')

    def test_names_are_kept(self):
        self.assertShows('sort(["x": -3, "y": 1], "key": abs)', '["y": 1, "x": -3]')

    def test_empty(self):
        self.assertShows('sort([], "key": count)', "[]")

    def test_descending_with_negated_key(self):
        # #46 A4：dec なら f で符号を変えて大きい順に書ける。同じ値の順は保つ
        src = (
            "function neg(vec) as (p)\n    return 0 - p[1]\n"
            'v = [["a", 1], ["b", 3], ["c", 1], ["d", 2]]\n'
            'for p in sort(v, "key": neg)\n    put(p[0])\nprint("")\n'
        )
        self.assertOutput(src, "bdac\n")

    def test_str_is_passed_one_character_at_a_time(self):
        src = 'function k(str) as (c)\n    put(c)\n    return c\nx = sort("cab", "key": k)\nprint("")\nprint(x)\n'
        self.assertOutput(src, "cab\nabc\n")

    def test_key_is_called_once_per_element(self):
        src = (
            "function k(dec) as (n)\n    put(tostr(n))\n    return n\n"
            'x = sort([3, 1, 2], "key": k)\nprint("")\n'
        )
        self.assertOutput(src, "312\n")


class SortKeyErrorTest(LigTestCase):
    def test_mixed_results(self):
        # #46 A1：結果がすべて dec か、すべて str でなければ Error
        src = 'function k(dec) as (n)\n    if n == 1\n        return "a"\n    return n\nx = sort([1, 2], "key": k)'
        out, err = run_until_error(src)
        self.assertIn("all dec or all str", str(err))
        self.assertLigError('function k(dec) as (n)\n    return [n]\nx = sort([1, 2], "key": k)')

    def test_nan_result(self):
        self.assertLigError('function k(dec) as (n)\n    return 0 * Infinity\nx = sort([1, 2], "key": k)')

    def test_function_without_name_is_error(self):
        # #46 A2：名前なしでは渡せない。"key": を勧める
        out, err = run_until_error("x = sort([1], abs)")
        self.assertIn('"key": f', str(err))

    def test_key_must_be_func(self):
        self.assertLigError('x = sort([1], "key": 3)')

    def test_unknown_named_argument(self):
        out, err = run_until_error('x = sort([1], "by": abs)')
        self.assertIn('"by"', str(err))

    def test_key_returning_nothing(self):
        self.assertLigError('function k(dec) as (n)\n    put("")\nx = sort([1], "key": k)')

    def test_error_inside_key_function_is_an_error(self):
        # #46 A4：f の中の Error はそのまま Error
        out, err = run_until_error("function k(dec) as (n)\n    return 1 / 0\nx = sort([1, 2], \"key\": k)")
        self.assertIn("division by zero", str(err))
        self.assertEqual(err.line, 2)

    def test_key_function_must_take_one_argument(self):
        self.assertLigError('function k(dec, dec) as (a, b)\n    return a\nx = sort([1, 2], "key": k)')

    def test_no_descending_option(self):
        # #46 A4：大きい順の指定はない
        self.assertLigError('x = sort([1, 2], "key": abs, "reverse": true)')
        self.assertLigError('x = sort([1, 2], "reverse": true)')

    def test_named_key_before_positional_is_error(self):
        self.assertLigError('x = sort("key": abs, [1, 2])')

    def test_other_builtins_still_reject_named_arguments(self):
        self.assertLigError('x = count([1], "key": abs)')


class MinMaxKeyTest(LigTestCase):
    # #46 A3：min・max にも広げ、結果がいちばん小さい（大きい）要素を返す
    def test_returns_element(self):
        self.assertOutput(PEOPLE + 'print(min(people, "key": age)["name"])', "D\n")
        self.assertOutput(PEOPLE + 'print(max(people, "key": age)["name"])', "A\n")

    def test_tie_takes_first(self):
        self.assertPrints('min(["bb", "aa", "c"], "key": count)', "c")
        self.assertPrints('max(["bb", "aa", "c"], "key": count)', "bb")

    def test_without_key_still_works(self):
        self.assertShows("min([3, 1, 2])", "1")

    def test_empty_is_error(self):
        self.assertLigError('x = min([], "key": abs)')


if __name__ == "__main__":
    unittest.main()
