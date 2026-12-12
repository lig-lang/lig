"""Issue #45 の3：`..` は小さい方から大きい方への範囲だけを表し、逆順にしない。"""

import unittest

from support import LigTestCase


class RangeTest(LigTestCase):
    def test_start_after_end_is_empty(self):
        self.assertShows("[3 .. 1]", "[]")
        self.assertShows("[-1 .. -3]", "[]")
        self.assertShows("[2 .. 2]", "[2]")

    def test_reverse_gives_descending(self):
        self.assertShows("reverse([1 .. 3])", "[3, 2, 1]")

    def test_loop_over_empty_vector_indices_runs_zero_times(self):
        src = 'a = []\nfor i in [0 .. count(a) - 1]\n    print("never")\nprint("end")'
        self.assertOutput(src, "end\n")

    def test_ends_must_still_be_integers(self):
        self.assertLigError("x = [2.5 .. 1]")

    def test_huge_start_after_end_is_empty(self):
        # #49 のレビュー：空になるかを、大きさの検査より先に決める
        self.assertShows("[9223372036854775807 .. 1]", "[]")
        self.assertShows("[-1 .. -9223372036854775807]", "[]")

    def test_reals_are_error(self):
        # 両端は整数だけ（#58 の N4）
        self.assertLigError("x = [1.0 .. 3]")
        self.assertLigError("x = [1 .. 3.0]")

    def test_huge_ascending_range_is_still_an_error(self):
        self.assertLigError("x = [1 .. 9223372036854775807]")


class SliceTest(LigTestCase):
    def test_start_after_end_is_empty(self):
        self.assertShows("[1, 2, 3][2 .. 0]", "[]")
        self.assertPrints('"abc"[2 .. 0]', "")

    def test_start_equal_to_length_is_empty(self):
        # #45：a[i .. -1] で i が長さと同じときは空
        self.assertShows("[1, 2, 3][3 .. -1]", "[]")
        self.assertPrints('"abc"[3 .. -1]', "")

    def test_empty_vector_whole_slice_is_empty(self):
        self.assertShows("[][0 .. -1]", "[]")
        self.assertPrints('""[0 .. -1]', "")

    def test_out_of_range_is_not_an_error_when_empty(self):
        self.assertShows("[1, 2, 3][10 .. 2]", "[]")

    def test_out_of_range_is_an_error_when_not_empty(self):
        self.assertLigError("x = [1, 2, 3][1 .. 5]")
        self.assertLigError("x = [1, 2, 3][-5 .. 1]")

    def test_negative_numbers_are_converted_first(self):
        self.assertShows("[1, 2, 3][-2 .. -1]", "[2, 3]")
        self.assertShows("[1, 2, 3][-1 .. -2]", "[]")

    def test_ends_must_still_be_integers(self):
        self.assertLigError("x = [1, 2, 3][1.5 .. 0]")

    def test_huge_start_after_end_is_empty(self):
        # #49 のレビュー：番号がどれほど大きくても、始めが後なら空
        big = "9223372036854775807"
        self.assertOutput(f"a = [1, 2, 3]\nprint(tostr(a[{big} .. 2]))", "[]\n")
        self.assertShows(f"[1, 2, 3][{big} .. -1]", "[]")
        self.assertShows(f"[1, 2, 3][-1 .. -{big}]", "[]")
        self.assertPrints(f'"abc"[{big} .. 0]', "")

    def test_huge_positions_are_an_error_when_not_empty(self):
        self.assertLigError("x = [1, 2, 3][1 .. 9223372036854775807]")
        self.assertLigError("x = [1, 2, 3][-1e1000 .. 1]")
        self.assertLigError("x = [1, 2, 3][1e1000]")

    def test_names_are_kept(self):
        self.assertShows('["x": 1, "y": 2, "z": 3][1 .. -1]', '["y": 2, "z": 3]')

    def test_rest_of_vector_in_a_merge(self):
        # 残りをまとめて足す書き方が、最後まで取り出した後でも使える
        src = (
            "function rest(vec, num) as (v, i)\n"
            "    return v[i .. -1]\n"
            "a = [1, 2, 3]\n"
            "print(tostr([rest(a, 1) ..., rest(a, 3) ...]))\n"
        )
        self.assertOutput(src, "[2, 3]\n")


if __name__ == "__main__":
    unittest.main()
