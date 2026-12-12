"""Issue #45 の4：tostr の "digits"・"sep" と pad。細部は #46 の判断（推奨案のとおり）で固定する。"""

import unittest

from support import LigTestCase, run_until_error


class DigitsTest(LigTestCase):
    def test_issue_examples(self):
        self.assertPrints('tostr(0.5, "digits": 2)', "0.50")
        self.assertPrints('tostr(1234567, "sep": ",")', "1,234,567")

    def test_rounds_half_away_from_zero_like_round(self):
        # #58 の N7：四捨五入。実数は二進数で持った実際の値を丸める
        self.assertPrints('tostr(0.125, "digits": 2)', "0.13")
        self.assertPrints('tostr(-0.125, "digits": 2)', "-0.13")
        self.assertPrints('tostr(2.675, "digits": 2)', "2.67")  # 実際の値は 2.67499…
        self.assertPrints('tostr(2.5, "digits": 0)', "3")
        self.assertPrints('tostr(3.7, "digits": 0)', "4")

    def test_digits_on_integers(self):
        self.assertPrints('tostr(5, "digits": 0)', "5")
        self.assertPrints('tostr(-5, "digits": 1)', "-5.0")
        self.assertLigError('x = tostr(1.5, "digits": 2.0)')

    def test_fills_with_zeros(self):
        self.assertPrints('tostr(3, "digits": 2)', "3.00")
        self.assertPrints('tostr(1e-40, "digits": 3)', "0.000")
        self.assertPrints('tostr(0.0001, "digits": 4)', "0.0001")

    def test_negative_zero_after_rounding_has_no_sign(self):
        self.assertPrints('tostr(-0.001, "digits": 2)', "0.00")
        self.assertPrints('tostr(-0.006, "digits": 2)', "-0.01")

    def test_large_numbers_keep_all_digits(self):
        # 実数の実際の値の桁をすべて書く（1e30 の double は 1000000000000000019884624838656）
        self.assertPrints('tostr(1e30, "digits": 1)', "1000000000000000019884624838656.0")
        self.assertPrints('tostr(9223372036854775807, "digits": 1, "sep": ",")', "9,223,372,036,854,775,807.0")


class SepTest(LigTestCase):
    def test_groups_integer_part_only(self):
        self.assertPrints('tostr(-1234567.891, "sep": "_")', "-1_234_567.891")
        self.assertPrints('tostr(123, "sep": ",")', "123")
        self.assertPrints('tostr(1000, "sep": "\'")', "1'000")

    def test_with_digits(self):
        # #46 B2：先に丸めてから区切る
        self.assertPrints('tostr(-1234.5, "digits": 2, "sep": ",")', "-1,234.50")
        self.assertPrints('tostr(999.996, "digits": 2, "sep": ",")', "1,000.00")


class TostrErrorTest(LigTestCase):
    def test_digits_zero_has_no_point(self):
        self.assertPrints('tostr(12.5, "digits": 0, "sep": ",")', "13")
        self.assertPrints('tostr(1234.5, "digits": 0, "sep": ",")', "1,235")

    def test_any_non_empty_sep(self):
        self.assertPrints('tostr(1234567, "sep": " ")', "1 234 567")
        self.assertPrints('tostr(1234567, "sep": "--")', "1--234--567")
        self.assertPrints('tostr(1234.5678, "sep": ",")', "1,234.5678")

    def test_only_dec(self):
        out, err = run_until_error('x = tostr([1.5], "digits": 2)')
        self.assertIn("only with num", str(err))

    def test_bad_values(self):
        for src in (
            'x = tostr(1, "digits": -1)',
            'x = tostr(1, "digits": 1.5)',
            'x = tostr(1, "digits": "2")',
            'x = tostr(1, "sep": "")',
            'x = tostr(1, "sep": 3)',
            'x = tostr(1, "width": 3)',
            "x = tostr(1, 2)",
        ):
            with self.subTest(src=src):
                self.assertLigError(src)

    def test_without_named_arguments_unchanged(self):
        self.assertPrints("tostr(0050.500)", "50.5")


class PadTest(LigTestCase):
    def test_left_by_default(self):
        self.assertPrints('"[" + pad("ab", 5) + "]"', "[ab   ]")

    def test_right(self):
        self.assertPrints('"[" + pad("ab", 5, "align": "right") + "]"', "[   ab]")
        self.assertPrints('"[" + pad("ab", 5, "align": "left") + "]"', "[ab   ]")

    def test_wide_characters_count_two(self):
        self.assertPrints('"[" + pad("日本", 6) + "]"', "[日本  ]")
        self.assertPrints('"[" + pad("食費", 6, "align": "right") + "]"', "[  食費]")

    def test_combining_and_format_characters_count_zero(self):
        self.assertPrints('"[" + pad("e\\u{0301}", 3) + "]"', "[é  ]")
        self.assertPrints('"[" + pad("a\\u{200D}b", 3) + "]"', "[a‍b ]")

    def test_ambiguous_characters_count_one(self):
        # #46 C2：どちらとも取れる幅（A）は幅1
        self.assertPrints('"[" + pad("①", 3) + "]"', "[①  ]")
        self.assertPrints('"[" + pad("○α", 4) + "]"', "[○α  ]")

    def test_enclosing_marks_count_zero(self):
        self.assertPrints('"[" + pad("a\\u{20DD}", 2) + "]"', "[a\u20dd ]")

    def test_full_width_ascii_counts_two(self):
        self.assertPrints('"[" + pad("ＡＢ", 5) + "]"', "[ＡＢ ]")

    def test_newline_and_tab_count_one(self):
        # #46 C3：改行やタブも Error にせず幅1と数える
        self.assertPrints('tostr(count(pad("a\\tb", 4)))', "4")
        self.assertPrints('tostr(count(pad("a\\nb", 4)))', "4")

    def test_no_width_function(self):
        # #46 C3：表示幅だけを返す関数は、今は足さない
        self.assertLigError('x = width("日本")')

    def test_wider_than_width_is_unchanged(self):
        self.assertPrints('pad("toolong", 3)', "toolong")
        self.assertPrints('pad("", 0)', "")

    def test_lines_up_columns(self):
        src = (
            'for row in [["食費", 1200], ["rent", 72000]]\n'
            '    print(pad(row[0], 6) + pad(tostr(row[1], "sep": ","), 8, "align": "right"))\n'
        )
        self.assertOutput(src, "食費     1,200\nrent    72,000\n")

    def test_errors(self):
        for src in (
            "x = pad(5, 3)",
            'x = pad("a", -1)',
            'x = pad("a", 1.5)',
            'x = pad("a", "2")',
            'x = pad("a", 2, "align": "center")',
            'x = pad("a", 2, "fill": "*")',
            'x = pad("a")',
        ):
            with self.subTest(src=src):
                self.assertLigError(src)


if __name__ == "__main__":
    unittest.main()
