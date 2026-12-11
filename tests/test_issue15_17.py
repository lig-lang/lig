"""Issue #15 と #17 の判断（docs/spec.md の10章）を固定するテスト。"""

import unittest

from support import LigTestCase, run

INF = "(10 ^ 6144 * 10)"
NAN = f"({INF} - {INF})"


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


class Issue15SqrtNegativeInfinityTest(LigTestCase):
    def test_negative_infinity_is_error(self):
        self.assertLigError(f"x = sqrt(- {INF})")

    def test_nan_and_positive_infinity_follow_standard(self):
        self.assertShows(f"sqrt({NAN})", "NaN")
        self.assertShows(f"sqrt({INF})", "Infinity")


class Issue17RandintRangeTest(LigTestCase):
    MAX = "9999999999999999999999999999999999"  # 10^34 - 1（34桁）

    def test_largest_allowed_arguments(self):
        self.assertShows(f"randint({self.MAX}, {self.MAX})", self.MAX)
        self.assertShows(f"randint(-{self.MAX}, -{self.MAX})", "-" + self.MAX)
        out = run(f"x = randint(-{self.MAX}, {self.MAX})\nprint(tostr(-{self.MAX} <= x and x <= {self.MAX}))")
        self.assertEqual(out, "true\n")

    def test_exact_integers_near_the_limit(self):
        # 34桁の整数の両端が同じなら、その値をそのまま返す（丸めない）。
        n = "1234567890123456789012345678901234"
        self.assertShows(f"randint({n}, {n})", n)

    def test_ten_to_the_34_is_error(self):
        self.assertLigError("x = randint(0, 1e34)")
        self.assertLigError("x = randint(-1e34, 0)")
        self.assertLigError("x = randint(1e1001, 1e1001)")
        self.assertLigError(f"x = randint(0, {INF})")
        self.assertLigError(f"x = randint({NAN}, 1)")

    def test_values_are_uniform_integers_in_range(self):
        out = run("seed(7)\n" + "print(tostr(randint(-2, 2)))\n" * 500).split()
        self.assertEqual(set(out), {"-2", "-1", "0", "1", "2"})
        for v in {"-2", "-1", "0", "1", "2"}:
            self.assertGreater(out.count(v), 60)  # 期待値 100。大きな偏りがないこと


if __name__ == "__main__":
    unittest.main()
