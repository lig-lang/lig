"""Issue #5 の判断（docs/spec.md に反映）を固定するテスト。番号は #5 の項目。"""

import os
import subprocess
import sys
import tempfile
import unittest

from support import LigTestCase, run_until_error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Item1BoolLiteralTest(LigTestCase):
    def test_true_false(self):
        self.assertShows("true", "true")
        self.assertShows("false", "false")
        self.assertShows("true == (1 == 1)", "true")
        self.assertShows("[true, false]", "[true, false]")

    def test_true_false_are_builtin_names(self):
        self.assertLigError("true = 1")
        self.assertLigError("false = 1")


class Item2VecToStrTest(LigTestCase):
    def test_str_elements_are_quoted(self):
        self.assertShows('["a", "b"]', '["a", "b"]')
        self.assertShows('["name": "Tanaka", "score": 80]', '["name": "Tanaka", "score": 80]')

    def test_quoted_str_escapes(self):
        self.assertShows(r'["a\nb\tc\rd\\e\"f"]', r'["a\nb\tc\rd\\e\"f"]')

    def test_named_elements(self):
        # 名前も "..." で囲む（#41）
        self.assertShows('["x": 3, "y": 4]', '["x": 3, "y": 4]')
        self.assertShows('[1, "x": ["y": 2]]', '[1, "x": ["y": 2]]')
        self.assertShows(r'["a\"b\n": 1]', r'["a\"b\n": 1]')

    def test_top_level_str_is_not_quoted(self):
        self.assertShows('"a"', "a")


class Item3ElementNameTest(LigTestCase):
    def test_name_is_computed_to_str(self):
        self.assertShows('["x": 3]["x"]', "3")

    def test_computed_name_from_expression(self):
        self.assertOutput('v = ["foo"]\nprint(tostr([v[0]: 3]))', '["foo": 3]\n')
        self.assertShows('[("a" + "b"): 1]', '["ab": 1]')

    def test_non_str_name_is_error(self):
        # 要素の名前は str だけ（#41）。記号も Error。
        self.assertLigError("a = [1: 3]")
        self.assertLigError("a = [x: 3]")
        self.assertLigError("a = [(1 + 1): 3]")
        self.assertLigError("a = [true: 3]")
        self.assertLigError("a = [print: 3]")

    def test_named_argument_name_is_computed(self):
        # 組み込みの関数は名前付きで受け取らないが、名前の計算が先に Error になる。
        self.assertLigError('print(1: "a")')

    def test_element_name_that_is_a_variable(self):
        # #11 の A：x は左辺に来るので変数。代入前に [x: 3] を計算すると、
        # 値のない変数として実行時に Error（#11 の B）。
        out, err = run_until_error('print("start")\np = [x: 3]\nx = 1')
        self.assertEqual(out, "start\n")
        self.assertIn("no value", str(err))


class Item4VariableOrSymbolTest(LigTestCase):
    def test_variable_name_on_left_side_of_colon_before_assignment(self):
        # #11 の A・B：k は変数なので、代入前に [k: 1] を計算すると実行時に Error。
        out, err = run_until_error('print("start")\np = [k: 1]\nk = 2')
        self.assertEqual(out, "start\n")

    def test_variable_before_first_assignment_is_error(self):
        self.assertLigError("print(tostr(x))\nx = 1")
        self.assertLigError("x = x + 1")

    def test_name_assigned_later_is_variable_not_symbol(self):
        out, err = run_until_error('print("a")\ny = x\nx = 1')
        self.assertIn("no value", str(err))

    def test_name_never_assigned_is_symbol(self):
        self.assertOutput("a = apple\nprint(tostr(a == apple))", "true\n")

    def test_index_by_symbol_is_error(self):
        # 記号で取り出すことはできない（#41）
        self.assertLigError('p = ["x": 3, "y": 4]\nv = p[y]')

    def test_index_by_variable_holding_str(self):
        self.assertOutput('p = ["x": 3, "y": 4]\nk = "y"\nprint(tostr(p[k]))', "4\n")


class Item5RangeAndSpreadPlacementTest(LigTestCase):
    def test_outside_brackets_is_error(self):
        self.assertLigError("x = 1 .. 3")
        self.assertLigError("a = [1]\nx = a ...")

    def test_weakest_inside_brackets(self):
        self.assertShows("[1 + 1 .. 2 * 2]", "[2, 3, 4]")
        self.assertShows("count([[1, 2] ..., 3])", "3")


class Item6RangeAccessTest(LigTestCase):
    def test_start_after_end_is_empty(self):
        # .. は逆順にしない（#45 の3）。逆順は reverse を使う。
        self.assertPrints('"abcde"[3 .. 1]', "")
        self.assertShows("[1, 2, 3][2 .. 0]", "[]")
        self.assertPrints('reverse("abcde"[1 .. 3])', "dcb")

    def test_negative_ends(self):
        self.assertShows("[1, 2, 3][0 .. -1]", "[1, 2, 3]")
        self.assertPrints('"abcde"[-2 .. -1]', "de")

    def test_names_are_kept(self):
        self.assertShows('["x": 1, "y": 2, "z": 3][1 .. 2]', '["y": 2, "z": 3]')

    def test_out_of_range_is_error(self):
        self.assertLigError("x = [1, 2][0 .. 5]")


class Item7IndexTypeTest(LigTestCase):
    def test_sym_or_other_index_is_error(self):
        self.assertLigError('v = ["x": 1][x]')
        self.assertLigError("x = [1][true]")
        self.assertLigError("x = [1][[0]]")

    def test_name_index_on_str_is_error(self):
        self.assertLigError('x = "abc"["a"]')
        self.assertLigError('x = "abc"[a]')


class Item8SetTest(LigTestCase):
    def test_set_by_name(self):
        self.assertShows('set(["x": 1, "y": 2], "y", 5)', '["x": 1, "y": 5]')

    def test_missing_name_is_error(self):
        self.assertLigError('a = set(["x": 1], "z", 5)')

    def test_name_as_symbol_is_error(self):
        self.assertLigError('a = set(["x": 1], x, 5)')

    def test_negative_position(self):
        self.assertShows("set([1, 2, 3], -1, 9)", "[1, 2, 9]")
        self.assertPrints('set("abc", -1, "z")', "abz")


class Item9NumberFormatTest(LigTestCase):
    def test_upper_case(self):
        self.assertShows("1E5", "100000.0")
        self.assertShows("0X1F", "31")
        self.assertShows("0B11", "3")
        self.assertShows("0O17", "15")

    def test_fraction_with_exponent(self):
        self.assertShows("1.5e3", "1500.0")
        self.assertShows("1e-5", "1e-5")
        self.assertShows("2.5E+2", "250.0")

    def test_underscore_placement(self):
        self.assertShows("1_0", "10")
        self.assertShows("0x1_F", "31")
        self.assertLigError("x = 1__0")
        self.assertLigError("x = 1_")
        self.assertLigError("x = 1_.5")

    def test_leading_underscore_is_a_name(self):
        self.assertShows("_1", "_1")
        self.assertLigError("x = _1 + 1")

    def test_trailing_dot_is_error(self):
        self.assertLigError("x = 5.")


class Item10ToDecTest(LigTestCase):
    def test_accepted_forms(self):
        self.assertShows('tonum("-5")', "-5")
        self.assertShows('tonum("+3")', "3")
        self.assertShows('tonum("0x1F")', "31")
        self.assertShows('tonum("1_000")', "1000")
        self.assertShows('tonum("1.5e3")', "1500.0")
        self.assertShows('tonum("-0")', "0")
        self.assertShows('tonum("1")', "1")
        self.assertShows('tonum("1.0")', "1.0")

    def test_out_of_range(self):
        # 書き方は合っているが範囲を超える：tonum は Error、cantonum は false
        for text in ["9223372036854775808", "1e400", "0x10000000000000000"]:
            with self.subTest(text=text):
                self.assertLigError(f'x = tonum("{text}")')
                self.assertShows(f'cantonum("{text}")', "false")
        self.assertShows('tonum("-9223372036854775808")', "-9223372036854775808")

    def test_rejected_forms(self):
        for text in [" 5", "5 ", "NaN", "Infinity", "-Infinity", ".5", "5.", "", "1__0"]:
            with self.subTest(text=text):
                self.assertLigError(f'x = tonum("{text}")')
                self.assertShows(f'cantonum("{text}")', "false")

    def test_non_str_is_error(self):
        self.assertLigError("x = tonum(5)")
        self.assertLigError("x = cantonum(5)")
        self.assertLigError("x = cantonum([1])")


class Item11StrRepeatTest(LigTestCase):
    def test_zero_times(self):
        self.assertOutput('print("ab" * 0)', "\n")

    def test_errors(self):
        self.assertLigError('x = 3 * "ab"')
        self.assertLigError('x = "ab" * -1')
        self.assertLigError('x = "ab" * 1.5')
        self.assertLigError('x = "ab" * "c"')


class Item12LogicTest(LigTestCase):
    def test_zero_and_one(self):
        self.assertShows("1 and 1", "true")
        self.assertShows("1 and 0", "false")
        self.assertShows("0 or 1", "true")
        self.assertShows("not 0", "true")
        self.assertShows("not 1", "false")

    def test_other_values_are_error(self):
        self.assertLigError("x = 2 and true")
        self.assertLigError('x = "a" or true')
        self.assertLigError("x = not [1]")
        self.assertLigError("x = true and foo")

    def test_short_circuit(self):
        self.assertShows("true or 1 / 0 == 1", "true")
        self.assertShows("false and 1 / 0 == 1", "false")
        self.assertLigError("x = false or 1 / 0 == 1")


class Item13PowerTest(LigTestCase):
    def test_prefix_on_right_side(self):
        self.assertShows("2 ^ - 1", "0.5")
        self.assertShows("2 ^ + 2", "4")

    def test_zero_to_negative_power_is_error(self):
        self.assertLigError("x = 0 ^ -1")
        self.assertLigError("x = 0 ^ -0.5")
        self.assertLigError("x = -0 ^ -2")

    def test_zero_to_positive_power(self):
        self.assertShows("0 ^ 2", "0")


class Item14SetNameTest(LigTestCase):
    def test_set_name_as_value_is_error(self):
        for name in ["num", "str", "bool", "func", "vec", "sym"]:
            with self.subTest(name=name):
                self.assertLigError(f"x = {name}")


class Item15StringLiteralTest(LigTestCase):
    def test_newline_in_string_is_error(self):
        self.assertLigError('x = "a\nb"')

    def test_code_point_range(self):
        self.assertPrints(r'"\u{10FFFF}"', "\U0010FFFF")
        self.assertLigError(r'x = "\u{110000}"')
        self.assertLigError(r'x = "\u{D800}"')
        self.assertLigError(r'x = "\u{DFFF}"')
        self.assertLigError(r'x = "\u{}"')
        self.assertLigError(r'x = "\u{xyz}"')


class Item16ErrorOutputTest(unittest.TestCase):
    def test_message_and_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "main.lig")
            with open(path, "w", encoding="utf-8") as f:
                f.write('print("a")\nx = 1 / 0\n')
            r = subprocess.run(
                [sys.executable, "-m", "lig", path],
                cwd=ROOT, capture_output=True, encoding="utf-8",
            )
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "a\n")
        self.assertRegex(r.stderr, r"^Error: .+ \(line 2\)\n$")


class Item17CommentTest(LigTestCase):
    def test_first_close_ends_comment(self):
        self.assertOutput('/* a /* b */ print("x")', "x\n")

    def test_text_after_first_close_is_code(self):
        self.assertLigError("/* a /* b */ c */")


class Item18SpaceBeforeBracketTest(LigTestCase):
    def test_index_and_call_with_space(self):
        self.assertOutput("a = [5, 6]\nprint(tostr(a [1]))", "6\n")
        self.assertShows("count ([1, 2])", "2")
        self.assertPrints('"abc" [0]', "a")


if __name__ == "__main__":
    unittest.main()
