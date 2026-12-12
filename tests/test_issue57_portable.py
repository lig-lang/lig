"""#57 の本文の2〜5（#61 の仕様）：乱数の手順、Unicode の扱い、出力をためる決まり。

乱数の期待する値は、仕様 10 の例と、処理系とは別に C で書いた同じ手順で求めた。
出力をためる決まりは tests/test_io_cli.py の FlushTest で確かめる。
"""

import unittest

from support import LigTestCase, run


class RandomSequenceTest(LigTestCase):
    def test_spec_example(self):
        src = (
            "seed(1)\n"
            "print(tostr([randint(1, 100), randint(1, 100), randint(1, 100), randint(1, 100), randint(1, 100)]))\n"
            "seed(1)\n"
            "print(tostr(random()))\n"
        )
        self.assertOutput(src, "[58, 23, 1, 84, 72]\n0.7029218331588505\n")

    def test_negative_seed(self):
        src = "seed(-7)\nprint(tostr([randint(-3, 3), randint(-3, 3), randint(-3, 3), randint(-3, 3), randint(-3, 3), randint(-3, 3)]))"
        self.assertOutput(src, "[-2, -2, 0, 1, 2, -3]\n")

    def test_two_values(self):
        src = "seed(0)\nprint(tostr([randint(0, 1), randint(0, 1), randint(0, 1), randint(0, 1), randint(0, 1), randint(0, 1), randint(0, 1), randint(0, 1)]))"
        self.assertOutput(src, "[0, 0, 0, 0, 1, 0, 0, 1]\n")

    def test_whole_int64_range(self):
        # m が 2^64 なら、次の64ビットを2の補数で整数にして返す
        src = "seed(1)\nprint(tostr(randint(-9223372036854775807 - 1, 9223372036854775807)))"
        self.assertOutput(src, "-5480124913605472059\n")

    def test_largest_seed(self):
        self.assertOutput("seed(9223372036854775807)\nprint(tostr(random()))", "0.05511732667483482\n")

    def test_random_and_randint_share_one_sequence(self):
        a = run("seed(1)\nx = random()\nprint(tostr(randint(1, 100)))")
        b = run("seed(1)\nx = randint(1, 100)\nprint(tostr(randint(1, 100)))")
        self.assertEqual(a, b)
        self.assertEqual(a, "23\n")

    def test_random_is_in_range(self):
        out = run("seed(3)\n" + "x = random()\nprint(tostr(0.0 <= x and x < 1.0))\n" * 200)
        self.assertEqual(set(out.split()), {"true"})


class CaseMappingTest(LigTestCase):
    def test_special_casing(self):
        self.assertPrints('upper("ß")', "SS")
        self.assertPrints('upper("ﬁ")', "FI")
        self.assertShows('count(upper("straße"))', "7")

    def test_final_sigma(self):
        self.assertPrints('lower("ΟΔΟΣ")', "οδος")
        self.assertPrints('lower("ΟΔΟΣ ΑΣ")', "οδος ας")
        self.assertPrints('lower("Σ")', "σ")


class TrimWhiteSpaceTest(LigTestCase):
    def test_removes_white_space(self):
        self.assertPrints('trim("\\u{3000}\\t a \\n\\u{A0}\\u{2028}")', "a")
        self.assertPrints('trim("\\u{85}\\u{1680}a\\u{202F}\\u{205F}")', "a")

    def test_keeps_characters_that_are_not_white_space(self):
        # U+001C〜U+001F は White_Space ではない。U+200B（幅のない空白）と U+FEFF も残す
        self.assertShows('count(trim("\\u{1C}a\\u{1F}"))', "3")
        self.assertShows('count(trim("\\u{200B}a\\u{FEFF}"))', "3")


if __name__ == "__main__":
    unittest.main()
