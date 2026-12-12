"""Issue #15 と #17 の判断（docs/spec.md の10章）を固定するテスト。"""

import unittest

from support import LigTestCase, run



class Issue15SplitKeepsEmptyTest(LigTestCase):
    def test_empty_elements_are_kept(self):
        self.assertShows('split("a,,b,", ",") == ["a", "", "b", ""]', "true")
        self.assertShows('count(split("a,,b,", ","))', "4")
        self.assertShows('split(",", ",") == ["", ""]', "true")

    def test_split_empty_str(self):
        self.assertShows('split("", ",") == [""]', "true")

    def test_split_then_join_restores(self):
        self.assertPrints('join(split(",a,,b,", ","), ",")', ",a,,b,")


class Issue15MinMaxEmptyStrTest(LigTestCase):
    def test_empty_str_is_error(self):
        self.assertLigError('x = min("")')
        self.assertLigError('x = max("")')


class Issue15SqrtNegativeTest(LigTestCase):
    # #57 で NaN と Infinity はなくなった。負の数の sqrt が Error であることだけを残す。
    def test_negative_is_error(self):
        self.assertLigError("x = sqrt(-1)")
        self.assertLigError("x = sqrt(-1e300)")


class Issue17RandintRangeTest(LigTestCase):
    # #57 で randint の引数は64ビットの整数になった（#58 の N4）。
    MAX = "9223372036854775807"
    MIN = "(-9223372036854775807 - 1)"

    def test_largest_allowed_arguments(self):
        self.assertShows(f"randint({self.MAX}, {self.MAX})", self.MAX)
        self.assertShows(f"randint({self.MIN}, {self.MIN})", "-9223372036854775808")
        out = run(f"x = randint({self.MIN}, {self.MAX})\nprint(tostr({self.MIN} <= x and x <= {self.MAX}))")
        self.assertEqual(out, "true\n")

    def test_reals_are_error(self):
        self.assertLigError("x = randint(0, 1e3)")
        self.assertLigError("x = randint(1.0, 2)")

    def test_values_are_uniform_integers_in_range(self):
        out = run("seed(7)\n" + "print(tostr(randint(-2, 2)))\n" * 500).split()
        self.assertEqual(set(out), {"-2", "-1", "0", "1", "2"})
        for v in {"-2", "-1", "0", "1", "2"}:
            self.assertGreater(out.count(v), 60)  # 期待値 100。大きな偏りがないこと


if __name__ == "__main__":
    unittest.main()
