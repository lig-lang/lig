"""Independent CLI conformance tests for the numeric decisions in #58 and #59."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", "")) or [
    sys.executable, "-m", "lig",
]


def run_lig(source):
    with tempfile.TemporaryDirectory() as directory:
        script = Path(directory) / "numeric.lig"
        script.write_text(source + "\n", encoding="utf-8")
        return subprocess.run(
            [*COMMAND, str(script)], cwd=ROOT, capture_output=True,
            encoding="utf-8", timeout=15,
        )


class NumberRules(unittest.TestCase):
    def test_values_and_result_kinds(self):
        cases = {
            "limits": (
                '[-9223372036854775808, 9223372036854775807, tonum("-0x8000000000000000")]',
                "[-9223372036854775808, 9223372036854775807, -9223372036854775808]",
            ),
            "arithmetic": (
                "[6 / 2, 2 * 1.0, 2 ^ 3, 2 ^ -1, 2 ^ 3.0, -7 % 3, 7 % -3, 7.5 % -2]",
                "[3.0, 2.0, 8, 0.5, 8.0, 2, -2, -0.5]",
            ),
            "signed_boundary_remainder": ("-9223372036854775808 % -1", "0"),
            "comparison_without_coercion": (
                "[1 == 1.0, 9007199254740993 == 9007199254740992.0, "
                "9007199254740993 > 9007199254740992.0, "
                "9223372036854775807 < 9223372036854775808.0]",
                "[true, false, true, true]",
            ),
            "real_edges": (
                "[-0.0, -1e-400, 1e-300 * 1e-300, 5e-324 > 0, 0.1 + 0.2]",
                "[0.0, 0.0, 0.0, true, 0.30000000000000004]",
            ),
            "display_thresholds": (
                "[0.0001, 0.00001, 9999999999999998.0, 1e16, -1.5e-7]",
                "[0.0001, 1e-5, 9999999999999998.0, 1e16, -1.5e-7]",
            ),
            "rounding": (
                '[round(-2.5), round(2.5), tostr(-0.125, "digits": 2), '
                'tostr(2.675, "digits": 2), tostr(-0.001, "digits": 2)]',
                '[-3, 3, "-0.13", "2.67", "0.00"]',
            ),
            "sum_rounds_in_element_order": ("sum([1e16, 1.0, -1e16])", "0.0"),
            "shortest_nearest": ("4e-324", "5e-324"),
            "builtin_result_kinds": (
                "[floor(-2.1), ceil(-2.1), abs(-2.0), sqrt(4), sum([2, 3]), sum([2, 3.0])]",
                "[-3, -2, 2.0, 2.0, 5, 5.0]",
            ),
            "mixed_sort": (
                "[sort([2.0, 1, 2]), min([2.0, 1]), max([1, 2.0])]",
                "[[1, 2.0, 2], 1, 2.0]",
            ),
            "conversion": (
                '[tonum("0x1e"), tonum("1E+2"), cantonum("9223372036854775808"), '
                'cantonum("1e400"), cantonum("1e-400"), cantonum(" 1")]',
                "[30, 100.0, false, false, true, false]",
            ),
        }
        for name, (expression, expected) in cases.items():
            with self.subTest(name=name):
                result = run_lig(f"print(tostr({expression}))")
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (0, expected + "\n", ""))

    def test_exact_definition_uses_numeric_value_but_general_definition_keeps_kind(self):
        result = run_lig(
            'function f(num) as (x)\n'
            '    return tostr(x)\n'
            'f(1) = "one"\n'
            'print(tostr([f(1.0), f(2), f(2.0)]))'
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, '["one", "2", "2.0"]\n', ""))

    def test_numeric_errors_keep_prior_output(self):
        lines = (
            "x = 9223372036854775807 + 1",
            "x = -9223372036854775808 - 1",
            "x = abs(-9223372036854775808)",
            "x = 2 ^ 63",
            "x = sum([9223372036854775807, 1, 0.0])",
            "x = floor(9223372036854775808.0)",
            "x = 1.0 / -0.0",
            "x = 1 % 0.0",
            "x = 1e308 * 10",
            "x = (-1) ^ 0.5",
            "x = [10, 20][1.0]",
            "x = [1 .. 2.0]",
            "x = [10, 20][0.0 .. 1]",
            'x = "a" * 2.0',
            'x = tostr(1.25, "digits": 1.0)',
            'x = pad("a", 2.0)',
            "x = randint(1.0, 2)",
            "seed(1.0)",
            "exit(0.0)",
            "x = 1.0 and true",
            "if 1.0\n    print(\"unreachable\")",
        )
        for statement in lines:
            with self.subTest(statement=statement):
                result = run_lig(f'print("before")\n{statement}')
                self.assertEqual((result.returncode, result.stdout), (1, "before\n"))
                self.assertRegex(result.stderr, r"^Error: .+ \(line 2\)\n?\Z")

    def test_true_integer_indices_and_conditions(self):
        result = run_lig(
            'if 1\n'
            '    print(tostr([10, 20][floor(3 / 2)]))'
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "20\n", ""))


class RandomRules(unittest.TestCase):
    def test_rejection_and_shared_stream(self):
        # For seed(-7), the first two words are >= 2**63 + 1 and must
        # be rejected by randint(minimum, 0). The next calls use words 4 and 5.
        result = run_lig(
            "seed(-7)\n"
            "print(tostr(randint(-9223372036854775808, 0)))\n"
            "print(tostr(random()))\n"
            "print(tostr(randint(-9223372036854775808, 9223372036854775807)))\n"
            "seed(-7)\n"
            "print(tostr(randint(-9223372036854775808, 9223372036854775807)))"
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, "-905642195762927943\n0.41427071416920513\n"
                          "8307406274391941071\n-935278008730389822\n", ""))

    def test_spec_vectors(self):
        result = run_lig(
            "seed(1)\n"
            "print(tostr([randint(1, 100), randint(1, 100), randint(1, 100), "
            "randint(1, 100), randint(1, 100)]))\n"
            "seed(1)\n"
            "print(tostr(random()))"
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, "[58, 23, 1, 84, 72]\n0.7029218331588505\n", ""))
