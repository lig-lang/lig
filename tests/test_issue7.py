"""Issue #7 の判断（docs/spec.md の10章）を固定するテスト。番号は #7 の項目。"""

import unittest

from support import LigTestCase, run


class Item1EmptyStrTest(LigTestCase):
    def test_split_and_replace_with_empty_are_error(self):
        self.assertLigError('x = split("abc", "")')
        self.assertLigError('x = replace("abc", "", "x")')

    def test_find_and_contains_empty(self):
        self.assertShows('find("abc", "")', "0")
        self.assertShows('contains("abc", "")', "true")
        self.assertShows('contains("", "")', "true")


class Item2NonStrArgumentsTest(LigTestCase):
    def test_contains_on_vec_is_error(self):
        self.assertLigError("x = contains([1, 2], 1)")

    def test_join_needs_vec_of_str(self):
        self.assertLigError('x = join(["a", 1], "-")')
        self.assertLigError('x = join("abc", "-")')
        self.assertLigError('x = join(["a"], 1)')

    def test_other_string_functions_need_str(self):
        for call in ['find(1, "a")', 'replace("a", 1, "b")', 'split(["a"], ",")',
                     "lower(foo)", "trim(1)", 'startswith("a", 1)', 'endswith(1, "a")']:
            with self.subTest(call=call):
                self.assertLigError(f"x = {call}")


class Item3UnicodeCaseAndTrimTest(LigTestCase):
    def test_upper_lower_unicode(self):
        self.assertPrints('upper("straße")', "STRASSE")
        self.assertShows('count(upper("ß"))', "2")
        self.assertPrints('lower("ÀÉ")', "àé")

    def test_trim_unicode_whitespace(self):
        self.assertPrints(r'trim("\u{3000}\t a \n\u{A0}")', "a")


class Item4OrderableElementsTest(LigTestCase):
    def test_mixed_is_error(self):
        self.assertLigError('x = min([1, "a"])')
        self.assertLigError('x = max(["a", 1])')
        self.assertLigError("x = sort([1, foo])")
        self.assertLigError("x = sort([[1], [2]])")

    def test_nan_is_error(self):
        nan = "(10 ^ 6144 * 10 - 10 ^ 6144 * 10)"
        self.assertLigError(f"x = min([1, {nan}])")
        self.assertLigError(f"x = sort([{nan}, 1])")

    def test_empty(self):
        self.assertLigError("x = min([])")
        self.assertLigError("x = max([])")
        self.assertShows("sum([])", "0")
        self.assertShows("sort([])", "[]")

    def test_str_elements(self):
        self.assertPrints('min(["b", "a", "c"])', "a")
        self.assertPrints('max(["b", "a", "c"])', "c")


class Item5StrAsVectorTest(LigTestCase):
    def test_sort_reverse_min_max_on_str(self):
        self.assertPrints('reverse("abc")', "cba")
        self.assertPrints('sort("cba")', "abc")
        self.assertPrints('min("bca")', "a")
        self.assertPrints('max("bca")', "c")
        self.assertPrints('reverse("")', "")

    def test_sum_needs_vec_of_dec(self):
        self.assertLigError('x = sum("123")')
        self.assertLigError('x = sum([1, "2"])')


class Item6NamedElementsTest(LigTestCase):
    def test_sort_keeps_names(self):
        self.assertShows("sort([a: 3, b: 1, c: 2])", "[b: 1, c: 2, a: 3]")

    def test_sort_is_stable(self):
        self.assertShows("sort([a: 1, b: 0, c: 1, d: 0])", "[b: 0, d: 0, a: 1, c: 1]")

    def test_reverse_keeps_names(self):
        self.assertShows("reverse([x: 1, 2, y: 3])", "[y: 3, 2, x: 1]")


class Item7SqrtAndSpecialNumbersTest(LigTestCase):
    INF = "(10 ^ 6144 * 10)"
    NAN = f"({INF} - {INF})"

    def test_sqrt_of_negative_is_error(self):
        self.assertLigError("x = sqrt(-1)")
        self.assertLigError("x = sqrt(-0.0001)")

    def test_sqrt_of_zero(self):
        self.assertShows("sqrt(0)", "0")
        self.assertShows("sqrt(-0)", "-0")

    def test_special_numbers_follow_standard(self):
        self.assertShows(f"floor({self.NAN})", "NaN")
        self.assertShows(f"ceil({self.INF})", "Infinity")
        self.assertShows(f"sqrt({self.INF})", "Infinity")
        self.assertShows(f"sqrt({self.NAN})", "NaN")
        self.assertShows(f"sqrt(- {self.INF})", "NaN")

    def test_round_negative_to_negative_zero(self):
        self.assertShows("round(-0.4)", "-0")


class Item8RandomTest(LigTestCase):
    def test_randint_reversed_is_error(self):
        self.assertLigError("x = randint(3, 1)")

    def test_randint_equal_ends(self):
        self.assertShows("randint(2, 2)", "2")

    def test_seed_makes_sequence_repeatable(self):
        prog = "seed(42)\nprint(tostr([random(), randint(1, 1000000), random()]))\n"
        first = run(prog)
        self.assertEqual(run(prog), first)
        self.assertEqual(run(prog * 2), first * 2)  # seed で並びが最初に戻る

    def test_different_seeds_differ(self):
        a = run("seed(1)\nprint(tostr([random(), random(), random()]))")
        b = run("seed(2)\nprint(tostr([random(), random(), random()]))")
        self.assertNotEqual(a, b)

    def test_seed_by_value(self):
        a = run("seed(1)\nprint(tostr(random()))")
        self.assertEqual(run("seed(1.0)\nprint(tostr(random()))"), a)
        self.assertEqual(run("seed(0)\nprint(tostr(random()))"),
                         run("seed(-0)\nprint(tostr(random()))"))

    def test_seed_accepts_large_integers(self):
        self.assertEqual(run("seed(1e5000)\nprint(tostr(randint(1, 9)))").strip() in set("123456789"), True)

    def test_seed_argument_errors(self):
        self.assertLigError("seed(1.5)")
        self.assertLigError('seed("1")')
        self.assertLigError("seed()")
        self.assertLigError("seed(1, 2)")

    def test_seed_returns_nothing(self):
        self.assertLigError("x = seed(1)")

    def test_without_seed_runs_differ(self):
        prog = "print(tostr([random(), random()]))"
        self.assertNotEqual(run(prog), run(prog))

    def test_seed_is_builtin_name(self):
        self.assertLigError("seed = 1")


if __name__ == "__main__":
    unittest.main()
