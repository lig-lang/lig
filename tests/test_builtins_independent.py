"""Independent black-box tests based on spec chapter 10 and Issue #7."""
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", shlex.quote(sys.executable) + " -m lig"))

# Each row: case, lig expression, expected tostr result.
SUCCESS = [
    ("contains_present", 'contains("日本語", "本")', "true"),
    ("contains_absent", 'contains("abc", "z")', "false"),
    ("contains_empty", 'contains("", "")', "true"),
    ("contains_empty_needle", 'contains("abc", "")', "true"),
    ("find_first", 'find("abababa", "ba")', "1"),
    ("find_unicode", 'find("日😀本😀", "😀")', "1"),
    ("find_empty", 'find("abc", "")', "0"),
    ("find_empty_both", 'find("", "")', "0"),
    ("replace_all", 'replace("aba aba", "aba", "X")', "X X"),
    ("replace_delete", 'replace("a-b-c", "-", "")', "abc"),
    ("replace_absent", 'replace("abc", "z", "X")', "abc"),
    ("replace_unicode", 'replace("日本日本", "日本", "日")', "日日"),
    ("split", 'split("one::two::three", "::")', '["one", "two", "three"]'),
    ("split_unicode", 'split("日😀本😀語", "😀")', '["日", "本", "語"]'),
    ("split_empty_fields", 'split("a,,b,", ",")', '["a", "", "b", ""]'),
    ("split_empty_input", 'split("", ",")', '[""]'),
    ("split_no_match", 'split("abc", ",")', '["abc"]'),
    ("join", 'join(["a", "b", "c"], "::")', "a::b::c"),
    ("join_empty_separator", 'join(["日", "本"], "")', "日本"),
    ("join_empty_vector", 'join([], "-")', ""),
    ("join_single", 'join(["abc"], "-")', "abc"),
    ("upper_unicode", 'upper("Straße")', "STRASSE"),
    ("upper_greek", 'upper("αβ")', "ΑΒ"),
    ("lower_unicode", 'lower("ÉΣ")', "éς"),
    ("lower_dotted_i", 'lower("İ")', "i\u0307"),
    ("trim_unicode", r'trim("\u{3000}\t a b \u{00A0}")', "a b"),
    ("trim_empty", r'trim("\n\t\u{3000}")', ""),
    ("trim_inner", 'trim("  a  b  ")', "a  b"),
    ("startswith_true", 'startswith("日本語", "日本")', "true"),
    ("startswith_false", 'startswith("abc", "bc")', "false"),
    ("endswith_true", 'endswith("日本語", "語")', "true"),
    ("endswith_false", 'endswith("abc", "ab")', "false"),
    ("startswith_empty", 'startswith("abc", "")', "true"),
    ("endswith_empty", 'endswith("abc", "")', "true"),
    ("abs_negative", "abs(-12.5)", "12.5"),
    ("abs_positive", "abs(12.5)", "12.5"),
    ("abs_signed_zero", "abs(-0)", "0"),
    ("floor_positive", "floor(2.9)", "2"),
    ("floor_negative", "floor(-2.1)", "-3"),
    ("ceil_positive", "ceil(2.1)", "3"),
    ("ceil_negative", "ceil(-2.9)", "-2"),
    ("round_ties", "[round(2.5), round(3.5), round(-2.5), round(-3.5)]", "[2, 4, -2, -4]"),
    ("round_negative_zero", "round(-0.4)", "-0"),
    ("sqrt_square", "sqrt(144)", "12"),
    ("sqrt_fraction", "sqrt(0.25)", "0.5"),
    ("sqrt_zero", "sqrt(0)", "0"),
    ("sqrt_precision", "sqrt(2)", "1.414213562373095048801688724209698"),
    ("special_nan", "[floor(1e6145 - 1e6145), ceil(1e6145 - 1e6145), round(1e6145 - 1e6145), sqrt(1e6145 - 1e6145)]", "[NaN, NaN, NaN, NaN]"),
    ("special_infinity", "[floor(1e6145), ceil(-1e6145), round(1e6145), sqrt(1e6145)]", "[Infinity, -Infinity, Infinity, Infinity]"),
    ("count_vector", "count([5, 2, 9])", "3"),
    ("count_nested", "count([[1, 2], []])", "2"),
    ("count_named", 'count(["a": 1, "b": 2])', "2"),
    ("count_string", r'count("日😀e\u{0301}")', "4"),
    ("count_empty", '[count([]), count("")]', "[0, 0]"),
    ("min_dec", "min([4, -2, 3, -1])", "-2"),
    ("max_dec", "max([4, -2, 3, -1])", "4"),
    ("min_string_vector", 'min(["z", "aa", "a"])', "a"),
    ("max_string_vector", 'max(["z", "aa", "a"])', "z"),
    ("min_string", 'min("bca")', "a"),
    ("max_string", 'max("bca")', "c"),
    ("sum_dec", "sum([0.1, 0.2, -0.1])", "0.2"),
    ("sum_empty", "sum([])", "0"),
    ("sum_named", 'sum(["a": 2, "b": 3])', "5"),
    ("sort_dec", "sort([3, -1, 2, 2])", "[-1, 2, 2, 3]"),
    ("sort_str", 'sort(["z", "aa", "a"])', '["a", "aa", "z"]'),
    ("sort_string", 'sort("cba")', "abc"),
    ("sort_empty", "sort([])", "[]"),
    ("sort_named_stable", 'sort(["a": 2, "b": 1, "c": 2, "d": 1])', '["b": 1, "d": 1, "a": 2, "c": 2]'),
    ("sort_named_str_stable", 'sort(["a": "z", "b": "a", "c": "z"])', '["b": "a", "a": "z", "c": "z"]'),
    ("reverse_vector", "reverse([1, 2, 3])", "[3, 2, 1]"),
    ("reverse_mixed", 'reverse([1, "a", true, x])', '[x, true, "a", 1]'),
    ("reverse_string", 'reverse("日😀本")', "本😀日"),
    ("reverse_named", 'reverse(["a": 1, "b": 2, "c": 3])', '["c": 3, "b": 2, "a": 1]'),
    ("reverse_empty", "reverse([])", "[]"),
    ("randint_single", "randint(-5, -5)", "-5"),
]

ERRORS = [
    ("find_missing", 'find("abc", "z")'),
    ("split_empty_separator", 'split("abc", "")'),
    ("replace_empty_old", 'replace("abc", "", "x")'),
    ("contains_vector", "contains([1, 2], 1)"),
    ("contains_non_str_needle", 'contains("abc", 1)'),
    ("find_non_str", 'find(1, "a")'),
    ("replace_non_str", 'replace("a", "a", 1)'),
    ("split_non_str", 'split("abc", 1)'),
    ("join_string", 'join("abc", "-")'),
    ("join_non_str_element", 'join(["a", 1], "-")'),
    ("join_non_str_sep", 'join(["a"], 1)'),
    ("upper_non_str", "upper(1)"),
    ("lower_non_str", "lower([])"),
    ("trim_non_str", "trim(true)"),
    ("startswith_non_str", 'startswith("abc", 1)'),
    ("endswith_non_str", 'endswith(1, "a")'),
    ("min_mixed", 'min([1, "a"])'),
    ("max_mixed", 'max(["a", 1])'),
    ("sort_mixed", 'sort([1, "a"])'),
    ("min_nan", "min([1, 1e6145 - 1e6145])"),
    ("max_nan", "max([1e6145 - 1e6145, 1])"),
    ("sort_nan", "sort([1, 1e6145 - 1e6145])"),
    ("min_empty_str", 'min("")'),
    ("max_empty_str", 'max("")'),
    ("sqrt_negative_infinity", "sqrt(-1e6145)"),
    ("min_empty", "min([])"),
    ("max_empty", "max([])"),
    ("min_bool", "min([true, false])"),
    ("max_sym", "max([x, y])"),
    ("sort_nested", "sort([[1], [2]])"),
    ("sum_string", 'sum("123")'),
    ("sum_mixed", 'sum([1, "2"])'),
    ("sqrt_negative", "sqrt(-1)"),
    ("sqrt_negative_fraction", "sqrt(-0.25)"),
    ("randint_reversed", "randint(3, 1)"),
    ("seed_fraction", "seed(1.5)"),
    ("seed_str", 'seed("1")'),
    ("seed_bool", "seed(true)"),
    ("seed_vec", "seed([])"),
    ("seed_infinity", "seed(1e6145)"),
    ("seed_nan", "seed(1e6145 - 1e6145)"),
]

# No assumed host PRNG, exact seed-to-value mapping or distribution for randint.
MIXED_DRAWS = [
    "random()", "randint(-100, 100)", "random()", "randint(0, 1)",
    "randint(-7, -7)", "random()", "randint(-100, -1)", "random()",
] * 4
DRAW_PROGRAM = "\n".join("print(tostr(" + expr + "))" for expr in MIXED_DRAWS)


class IndependentBuiltinTests(unittest.TestCase):
    def run_lig(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.lig"
            path.write_text(source + "\n", encoding="utf-8")
            r = subprocess.run(
                [*COMMAND, str(path)], cwd=ROOT, capture_output=True,
                timeout=15, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        return r.returncode, r.stdout.decode("utf-8").replace("\r\n", "\n"), r.stderr.decode("utf-8")

    def success(self, source):
        code, out, err = self.run_lig(source)
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        return out

    def error(self, source):
        code, out, err = self.run_lig(source)
        self.assertEqual(code, 1, err)
        self.assertIn("Error:", err)
        self.assertNotIn("Traceback", err)
        return out

    def test_success_cases(self):
        for name, expr, expected in SUCCESS:
            with self.subTest(case=name):
                self.assertEqual(self.success("print(tostr(" + expr + "))"), expected + "\n")

    def test_error_cases(self):
        for name, expr in ERRORS:
            with self.subTest(case=name):
                self.error(expr)

    def test_seed_same_across_processes(self):
        for seed in ("0", "-123", "123", "1e35"):
            with self.subTest(seed=seed):
                source = "seed(" + seed + ")\n" + DRAW_PROGRAM
                first = self.success(source)
                self.assertEqual(len(first.splitlines()), len(MIXED_DRAWS))
                self.assertEqual(self.success(source), first)

    def test_reseed_restores_mixed_sequence(self):
        first = "seed(17)\n" + DRAW_PROGRAM
        out = self.success(first + "\n" + first).splitlines()
        self.assertEqual(len(out), 2 * len(MIXED_DRAWS))
        self.assertEqual(out[:len(MIXED_DRAWS)], out[len(MIXED_DRAWS):])

    def test_unseeded_runs_not_all_identical(self):
        # Long sequences, three fresh processes: accidental equality is negligible.
        outputs = [self.success(DRAW_PROGRAM) for _ in range(3)]
        self.assertTrue(all(len(out.splitlines()) == len(MIXED_DRAWS) for out in outputs))
        self.assertGreater(len(set(outputs)), 1)

    def test_random_bounds_and_randint_integrality(self):
        # Deterministic invariant checks, not probabilistic distribution checks.
        lines = ["seed(315)"]
        for _ in range(80):
            lines.extend([
                "x = random()", "print(tostr(0 <= x and x < 1))",
                "y = randint(-5, 7)", "print(tostr(-5 <= y and y <= 7 and y == round(y)))",
                "z = randint(-2, -2)", "print(tostr(z == -2))",
            ])
        self.assertEqual(self.success("\n".join(lines)), "true\n" * 240)

    def test_seed_no_return(self):
        self.error("x = seed(123)")


if __name__ == "__main__":
    unittest.main()
