"""仕様 3：値と集合（数・str・表示）。"""

import unittest

from support import LigTestCase, run_until_error



class StringTest(LigTestCase):
    def test_string_literal(self):
        self.assertPrints('"abc"', "abc")

    def test_count_counts_unicode_characters(self):
        self.assertShows('count("日本")', "2")

    def test_index_gives_one_character(self):
        self.assertPrints('"abc"[0]', "a")
        self.assertShows('"abc"[0] == "a"', "true")

    def test_string_is_not_vec(self):
        self.assertShows('"ab" == ["a", "b"]', "false")

    def test_escapes(self):
        self.assertOutput(r'print("a\nb\tc\\d\"e\rf")', 'a\nb\tc\\d"e\rf\n')

    def test_unicode_escape(self):
        self.assertPrints(r'"\u{3042}"', "あ")
        self.assertPrints(r'"\u{41}\u{1F600}"', "A\U0001F600")

    def test_other_escape_is_error(self):
        self.assertLigError(r'print("\q")')
        self.assertLigError(r'print("\x41")')
        self.assertLigError(r'print("\0")')


class NumberLiteralTest(LigTestCase):
    def test_decimal(self):
        self.assertShows("0.5", "0.5")

    def test_leading_dot_is_not_number(self):
        # .5 は名前として読まれ、記号になる（editor.md）。
        self.assertShows(".5", ".5")
        self.assertLigError("print(tostr(.5 + 1))")

    def test_other_forms(self):
        self.assertShows("1e5", "100000.0")
        self.assertShows("0x1F", "31")
        self.assertShows("0b1010", "10")
        self.assertShows("0o17", "15")
        self.assertShows("1_000_000", "1000000")

    def test_integer_or_real_by_literal(self):
        # 小数点か指数があれば実数、なければ整数（#57、#58）
        self.assertShows("1", "1")
        self.assertShows("1.0", "1.0")
        self.assertShows("1e0", "1.0")
        self.assertShows("0x10", "16")

    def test_real_is_double(self):
        self.assertShows("1 / 3", "0.3333333333333333")
        self.assertShows("2 / 3", "0.6666666666666666")
        self.assertShows("0.1 + 0.2", "0.30000000000000004")

    def test_integer_range(self):
        self.assertShows("9223372036854775807", "9223372036854775807")
        self.assertShows("-9223372036854775807 - 1", "-9223372036854775808")
        self.assertLigError("x = 9223372036854775808")
        self.assertLigError("x = 9223372036854775807 + 1")
        self.assertLigError("x = -9223372036854775807 - 2")
        self.assertLigError("x = 4294967296 * 4294967296")

    def test_real_range(self):
        self.assertLigError("x = 1e400")
        self.assertLigError("x = 1e300 * 1e300")

    def test_real_toward_zero_is_not_error(self):
        # 0の側に外れた実数は Error にせず、0か0に近い実数にする（#58 の判断）
        self.assertShows("1e-400", "0.0")
        self.assertShows("-1e-400", "0.0")
        self.assertShows("1e-300 * 1e-300", "0.0")
        self.assertShows("5e-324", "5e-324")
        self.assertShows("5e-324 / 2", "0.0")
        self.assertShows('tonum("1e-400")', "0.0")
        self.assertShows('cantonum("1e-400")', "true")


class IntegerPlaceTest(LigTestCase):
    # 整数が要る場所に実数を渡すと、整数の値でも Error。Error の文で floor などを勧める（#58 の N4）
    PLACES = [
        "x = [1, 2][1.0]",
        "x = [1, 2][0 .. 1.0]",
        "x = [1.0 .. 2]",
        "x = set([1], 0.0, 2)",
        'x = "a" * 2.0',
        "x = randint(1, 2.0)",
        "seed(1.0)",
        "exit(1.0)",
        'x = tostr(1.5, "digits": 2.0)',
        'x = pad("a", 3.0)',
    ]

    def test_every_place_suggests_floor(self):
        for src in self.PLACES:
            with self.subTest(src=src):
                _, err = run_until_error(src)
                self.assertIn("floor, ceil or round", err.message)
                self.assertEqual(err.line, 1)


class SpecialNumberTest(LigTestCase):
    def test_division_by_zero_is_error(self):
        self.assertLigError("x = 1 / 0")
        self.assertLigError("x = 0 / 0")
        self.assertLigError("x = 1 % 0")

    def test_zero_equals_negative_zero(self):
        self.assertShows("0 == -0", "true")

    def test_no_negative_zero(self):
        # -0 はない（#58 の N6）
        self.assertShows("-0", "0")
        self.assertShows("-0.0", "0.0")
        self.assertShows("- 0.0", "0.0")
        self.assertShows("-1.0 * 0", "0.0")

    def test_integer_and_real_are_equal_by_value(self):
        self.assertShows("1 == 1.0", "true")
        self.assertShows("[1, 2] == [1.0, 2.0]", "true")
        self.assertShows("9007199254740993 == 9007199254740992.0", "false")


class PrintTest(LigTestCase):
    def test_print_adds_newline(self):
        self.assertOutput('print("a")\nprint("b")', "a\nb\n")

    def test_print_accepts_only_str(self):
        self.assertLigError("print(1)")
        self.assertLigError("print([1])")
        self.assertLigError("print(true)")
        self.assertLigError("print(foo)")

    def test_print_returns_nothing(self):
        self.assertLigError('x = print("a")')


class ToStrTest(LigTestCase):
    def test_real_is_shortest(self):
        self.assertShows("0050.500", "50.5")
        self.assertShows("0.5", "0.5")
        self.assertShows("100", "100")
        self.assertShows("1.000", "1.0")

    def test_real_exponent_form(self):
        # 絶対値が 10^-4 以上 10^16 未満なら指数を使わない（#58 の N8）
        self.assertShows("1e15", "1000000000000000.0")
        self.assertShows("1e16", "1e16")
        self.assertShows("0.0001", "0.0001")
        self.assertShows("0.00001", "1e-5")
        self.assertShows("1.5e-7", "1.5e-7")
        self.assertShows("-2.5e20", "-2.5e20")

    def test_nearest_of_the_shortest(self):
        # いちばん短い並びが複数あるときは、実際の値にいちばん近いもの（#68）
        self.assertShows("5e-324", "5e-324")
        self.assertShows("4e-324", "5e-324")
        self.assertShows("1e23", "1e23")

    def test_bool(self):
        self.assertShows("1 == 1", "true")
        self.assertShows("1 == 2", "false")

    def test_sym(self):
        self.assertShows("apple", "apple")

    def test_vec(self):
        self.assertShows("[1, 2]", "[1, 2]")

    def test_str(self):
        self.assertShows('"abc"', "abc")

    def test_func_is_error(self):
        self.assertLigError("print(tostr(print))")

    def test_cantostr(self):
        self.assertShows("cantostr(print)", "false")
        self.assertShows("cantostr(1)", "true")
        self.assertShows('cantostr("a")', "true")
        self.assertShows("cantostr([1, 2])", "true")
        self.assertShows("cantostr(foo)", "true")


class ToDecTest(LigTestCase):
    def test_todec(self):
        self.assertShows('tonum("12.50")', "12.5")
        self.assertShows('tonum("12") + 1', "13")

    def test_todec_error(self):
        self.assertLigError('x = tonum("abc")')

    def test_cantodec(self):
        self.assertShows('cantonum("12")', "true")
        self.assertShows('cantonum("abc")', "false")


if __name__ == "__main__":
    unittest.main()
