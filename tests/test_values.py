"""仕様 3：値と集合（数・str・表示）。"""

import unittest

from support import LigTestCase

# decimal128 で Infinity と NaN を作る式（lig には NaN を直接書く方法がない）。
BIG = "(10 ^ 6144 * 10)"
INF = f"{BIG}"
NAN = f"({BIG} - {BIG})"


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
        self.assertShows("1e5", "100000")
        self.assertShows("0x1F", "31")
        self.assertShows("0b1010", "10")
        self.assertShows("0o17", "15")
        self.assertShows("1_000_000", "1000000")

    def test_decimal128_precision(self):
        # 有効数字34桁で、偶数への丸め。
        self.assertShows("1 / 3", "0.3333333333333333333333333333333333")
        self.assertShows("2 / 3", "0.6666666666666666666666666666666667")
        self.assertShows("12345678901234567890123456789012345", "12345678901234567890123456789012340")
        self.assertShows("12345678901234567890123456789012335", "12345678901234567890123456789012340")


class SpecialNumberTest(LigTestCase):
    def test_division_by_zero_is_error(self):
        self.assertLigError("x = 1 / 0")
        self.assertLigError("x = 0 / 0")
        self.assertLigError("x = 1 % 0")

    def test_nan_is_not_equal_to_itself(self):
        self.assertShows(f"{NAN} == {NAN}", "false")

    def test_zero_equals_negative_zero(self):
        self.assertShows("0 == -0", "true")

    def test_special_numbers_tostr(self):
        self.assertShows(NAN, "NaN")
        self.assertShows(INF, "Infinity")
        self.assertShows(f"- {INF}", "-Infinity")
        self.assertShows("-0", "-0")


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
    def test_dec_strips_extra_zeros(self):
        self.assertShows("0050.500", "50.5")
        self.assertShows("0.5", "0.5")
        self.assertShows("100", "100")
        self.assertShows("1.000", "1")

    def test_dec_writes_all_digits(self):
        self.assertShows("1e40", "1" + "0" * 40)
        self.assertShows("1e-20", "0." + "0" * 19 + "1")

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
        self.assertShows('todec("12.50")', "12.5")
        self.assertShows('todec("12") + 1', "13")

    def test_todec_error(self):
        self.assertLigError('x = todec("abc")')

    def test_cantodec(self):
        self.assertShows('cantodec("12")', "true")
        self.assertShows('cantodec("abc")', "false")


if __name__ == "__main__":
    unittest.main()
