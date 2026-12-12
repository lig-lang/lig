"""CLI conformance tests for decisions #45 and #46."""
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

DEFINITIONS = [
    (
        "function_priority",
        "function f(num) as (n)\n    return 9\nf(1) = 2\nf(1) = 3\nprint(tostr([f(1), f(0)]))",
        "[2, 9]\n",
        {},
    ),
    (
        "operator_priority",
        "operator (num) dot (num) as (x, y)\n    return 9\n1 dot 2 = 3\n1 dot 2 = 4\nprint(tostr([1 dot 2, 2 dot 1]))",
        "[3, 9]\n",
        {},
    ),
    (
        "comparison_priority",
        "comparison (num) lt (num) as (x, y)\n    return false\n1 lt 2 = true\nprint(tostr([1 lt 2, 2 lt 1]))",
        "[true, false]\n",
        {},
    ),
    (
        "imported_exact_before_local_general",
        "import a.lig\nimport b.lig\nfunction f(num) as (n)\n    return 99\nprint(tostr([f(1), f(2)]))",
        "[4, 99]\n",
        {"a.lig":"export function f(num) as (n)\n    return 10\nf(1) = 4","b.lig":"export function f(num) as (n)\n    return 20\nf(1) = 5"},
    ),
    (
        "imported_operator_exact_before_local_general",
        "import a.lig\noperator (num) dot (num) as (x, y)\n    return 90\nprint(tostr([1 dot 2, 2 dot 1]))",
        "[7, 90]\n",
        {"a.lig":"export operator (num) dot (num) as (x, y)\n    return 1\n1 dot 2 = 7"},
    ),
    (
        "operator_parenthesized_operand",
        "operator neg (num) as (n)\n    return - n\nprint(tostr(neg (1 + 2)))",
        "-3\n",
        {},
    ),
]

OUTER = [
    (
        "import_reads_live_value_changed_by_defining_file",
        "import lib.lig\nprint(tostr(n))\nbump()\nprint(tostr(n))",
        "0\n1\n",
        {"lib.lig": "export n = 0\nexport function bump()\n    outer n = n + 1"},
    ),
    (
        "outer_assignment",
        "n = 2\nfunction change()\n    outer n = n + 3\nchange()\nprint(tostr(n))",
        "5\n",
        {},
    ),
    (
        "outer_nearest_parameter",
        "function wrap(num) as (n)\n    function bump()\n        outer n = n + 1\n    bump()\n    return n\nprint(tostr([wrap(4), wrap(8)]))",
        "[5, 9]\n",
        {},
    ),
    (
        "outer_operator_and_comparison",
        "n = 0\noperator twice (num) as (x)\n    outer n = n + x\n    return x * 2\ncomparison (num) less (num) as (x, y)\n    outer n = n + 1\n    return x < y\nprint(tostr([twice 3, 1 less 2, n]))",
        "[6, true, 4]\n",
        {},
    ),
    (
        "outer_memo",
        "calls = 0\nfunction f(num) as (n)\n    outer calls = calls + 1\n    answer = n * 2\n    outer f(n) = answer\n    return answer\nprint(tostr([f(3), f(3), f(4), calls]))",
        "[6, 6, 8, 2]\n",
        {},
    ),
    (
        "outer_fibonacci",
        "function fib(num) as (n)\n    if n < 2\n        return n\n    result = fib(n - 1) + fib(n - 2)\n    outer fib(n) = result\n    return result\nprint(tostr(fib(80)))",
        "23416728348467685\n",
        {},
    ),
    (
        "outer_read_and_local",
        "n = 7\nfunction f()\n    m = n + 2\n    return m\nprint(tostr([f(), n, m]))",
        "[9, 7, m]\n",
        {},
    ),
    (
        "bare_outer_write",
        "print(\"before\")\nfunction f()\n    n = 2\nn = 1",
        {"out":""},
        {},
    ),
    (
        "bare_outer_nested",
        "print(\"before\")\nfunction f(num) as (n)\n    function g()\n        n = 2",
        {"out":""},
        {},
    ),
    (
        "unknown_outer",
        "print(\"before\")\nfunction f()\n    outer n = 1",
        {"out":""},
        {},
    ),
    (
        "top_level_outer",
        "print(\"before\")\nn = 0\nouter n = 1",
        {"out":""},
        {},
    ),
    (
        "imported_outer",
        "import lib.lig\nprint(\"before\")\nfunction f()\n    outer n = 1",
        {"out":""},
        {"lib.lig":"export n = 0"},
    ),
    (
        "outer_for_not_captured",
        "print(\"before\")\nfor n in [1]\n    print(tostr(n))\nfunction f()\n    outer n = 2",
        {"out":""},
        {},
    ),
    (
        "outer_reserved",
        "print(\"before\")\nfunction outer()\n    return 1",
        {"out":""},
        {},
    ),
    (
        "bare_outer_exact",
        "print(\"before\")\nfunction f(num) as (n)\n    f(1) = 2",
        {"out":""},
        {},
    ),
]

RANGES = [
    (
        "large_descending_range_is_empty",
        "print(tostr([9223372036854775807 .. 1]))",
        "[]\n",
        {},
    ),
    (
        "large_descending_slice_is_empty",
        'a = [1, 2, 3]\nprint(tostr(a[9223372036854775807 .. 2]))',
        "[]\n",
        {},
    ),
    (
        "ranges",
        "print(tostr([[3 .. 1], [1 .. 3], [2 .. 2], reverse([1 .. 3]), [0 .. -1]]))",
        "[[], [1, 2, 3], [2], [3, 2, 1], []]\n",
        {},
    ),
    (
        "normalized_slices",
        "a = [\"x\": 1, \"y\": 2, \"z\": 3]\nprint(tostr([a[0 .. -1], a[-1 .. 0], a[3 .. -1], a[10 .. 2], a[1 .. -1]]))",
        "[[\"x\": 1, \"y\": 2, \"z\": 3], [], [], [], [\"y\": 2, \"z\": 3]]\n",
        {},
    ),
    (
        "string_slices",
        "s = \"日本語\"\nprint(tostr([s[2 .. 1], s[3 .. -1], s[-2 .. -1], s[10 .. 2]]))",
        "[\"\", \"\", \"本語\", \"\"]\n",
        {},
    ),
    (
        "empty_loop",
        "a = []\nfor i in [0 .. count(a) - 1]\n    print(\"bad\")\nprint(\"ok\")",
        "ok\n",
        {},
    ),
    (
        "ascending_out_of_bounds",
        "a = [1, 2]\nprint(tostr(a[0 .. 2]))",
        {"out":None},
        {},
    ),
    (
        "fractional_range",
        "print(tostr([3.5 .. 1]))",
        {"out":None},
        {},
    ),
]

KEY = [
    (
        "stable_preserve_names_and_call_once",
        "calls = 0\nfunction age(vec) as (p)\n    outer calls = calls + 1\n    return p[\"age\"]\npeople = [\"a\": [\"age\": 3], \"b\": [\"age\": 1], \"c\": [\"age\": 3]]\nprint(tostr(sort(people, \"key\": age)))\nprint(tostr(calls))",
        "[\"b\": [\"age\": 1], \"a\": [\"age\": 3], \"c\": [\"age\": 3]]\n3\n",
        {},
    ),
    (
        "stable_without_outer",
        "function age(vec) as (p)\n    return p[\"age\"]\npeople = [\"a\": [\"age\": 3], \"b\": [\"age\": 1], \"c\": [\"age\": 3]]\nprint(tostr(sort(people, \"key\": age)))",
        "[\"b\": [\"age\": 1], \"a\": [\"age\": 3], \"c\": [\"age\": 3]]\n",
        {},
    ),
    (
        "builtins_and_ties",
        "v = [\"aaa\", \"z\", \"b\", \"aa\"]\nprint(tostr([sort(v, \"key\": count), min(v, \"key\": count), max(v, \"key\": count)]))",
        "[[\"z\", \"b\", \"aa\", \"aaa\"], \"z\", \"aaa\"]\n",
        {},
    ),
    (
        "string_characters",
        "print(tostr([sort(\"bCaA\", \"key\": lower), min(\"zBaA\", \"key\": lower), max(\"aZz\", \"key\": lower), sort([3, 1, 2])]))",
        "[\"aAbC\", \"a\", \"Z\", [1, 2, 3]]\n",
        {},
    ),
    (
        "empty_sort",
        "function never(num) as (n)\n    return 1 / 0\nprint(tostr([sort([], \"key\": never), sort(\"\", \"key\": lower)]))",
        "[[], \"\"]\n",
        {},
    ),
    (
        "mixed_keys",
        "function mixed(num) as (x)\n    if x == 0\n        return x\n    return \"x\"\nsort([0, 1], \"key\": mixed)",
        {"out":None},
        {},
    ),
    (
        "overflow_inside_key",
        "print(\"before\")\nfunction bad(num) as (n)\n    return n * 10\nmax([1e308], \"key\": bad)",
        {"out":"before\n", "line":3},
        {},
    ),
    (
        "bool_key",
        "function bad(num) as (n)\n    return true\nmin([0], \"key\": bad)",
        {"out":None},
        {},
    ),
    (
        "no_return_key",
        "function bad(num) as (n)\n    return\nsort([0], \"key\": bad)",
        {"out":None},
        {},
    ),
    (
        "error_key",
        "function bad(num) as (n)\n    return 1 / 0\nsort([0], \"key\": bad)",
        {"out":None},
        {},
    ),
    (
        "positional_key",
        "sort([\"x\"], count)",
        {"out":None},
        {},
    ),
    (
        "non_callable_key",
        "sort([1], \"key\": 1)",
        {"out":None},
        {},
    ),
    (
        "unknown_sort_option",
        "sort([1], \"reverse\": true)",
        {"out":None},
        {},
    ),
    (
        "empty_min",
        "min([], \"key\": count)",
        {"out":None},
        {},
    ),
]

FORMATTING = [
    (
        "digits_rounding_padding",
        "print(tostr([tostr(0.125, \"digits\": 2), tostr(0.135, \"digits\": 2), tostr(2.5, \"digits\": 0), tostr(3, \"digits\": 2), tostr(-0.001, \"digits\": 2)]))",
        "[\"0.13\", \"0.14\", \"3\", \"3.00\", \"0.00\"]\n",
        {},
    ),
    (
        "sep_and_digits",
        "print(tostr([tostr(1234567.125, \"sep\": \"_\"), tostr(-1234.5, \"digits\": 2, \"sep\": \",\"), tostr(999.996, \"sep\": \",\", \"digits\": 2), tostr(1234, \"sep\": \"語 \")]))",
        "[\"1_234_567.125\", \"-1,234.50\", \"1,000.00\", \"1語 234\"]\n",
        {},
    ),
    (
        "digits_on_integers_and_reals",
        "print(tostr([tostr(1234567, \"digits\": 2, \"sep\": \",\"), tostr(-2.5, \"digits\": 0)]))",
        "[\"1,234,567.00\", \"-3\"]\n",
        {},
    ),
    (
        "pad_widths",
        "print(tostr([pad(\"Ａ日a\", 7), pad(\"○①Ω\", 5, \"align\": \"right\"), pad(\"e\\u{0301}\\u{200D}\", 3), pad(\"広\", 1), pad(\"\", 2)]))",
        "[\"Ａ日a  \", \"  ○①Ω\", \"é‍  \", \"広\", \"  \"]\n",
        {},
    ),
    (
        "pad_controls",
        "print(tostr([pad(\"a\\n\\t\", 5), pad(\"a\", 3, \"align\": \"left\")]))",
        "[\"a\\n\\t  \", \"a  \"]\n",
        {},
    ),
    (
        "negative_digits",
        "tostr(1, \"digits\": -1)",
        {"out":None},
        {},
    ),
    (
        "fractional_digits",
        "tostr(1, \"digits\": 0.5)",
        {"out":None},
        {},
    ),
    (
        "empty_sep",
        "tostr(1234, \"sep\": \"\")",
        {"out":None},
        {},
    ),
    (
        "non_dec_with_digits",
        "tostr([1.5], \"digits\": 2)",
        {"out":None},
        {},
    ),
    (
        "non_dec_with_sep",
        "tostr(\"1234\", \"sep\": \",\")",
        {"out":None},
        {},
    ),
    (
        "positional_digits",
        "tostr(0.5, 2)",
        {"out":None},
        {},
    ),
    (
        "unknown_tostr_option",
        "tostr(1, \"width\": 2)",
        {"out":None},
        {},
    ),
    (
        "numeric_sep",
        "tostr(1234, \"sep\": 1)",
        {"out":None},
        {},
    ),
    (
        "pad_align",
        "pad(\"x\", 4, \"align\": \"center\")",
        {"out":None},
        {},
    ),
    (
        "pad_fill",
        "pad(\"x\", 4, \"fill\": \".\")",
        {"out":None},
        {},
    ),
    (
        "pad_negative",
        "pad(\"x\", -2)",
        {"out":None},
        {},
    ),
    (
        "pad_fraction",
        "pad(\"x\", 2.5)",
        {"out":None},
        {},
    ),
    (
        "pad_not_str",
        "pad(2, 4)",
        {"out":None},
        {},
    ),
]


class Issue45And46IndependentTests(unittest.TestCase):
    def check_cases(self, cases):
        for name, source, expected, files in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                entry = root / "main.lig"
                for filename, content in {**files, entry.name: source}.items():
                    (root / filename).write_text(content + "\n", encoding="utf-8")
                env = dict(os.environ)
                env["PYTHONPATH"] = os.pathsep.join(
                    [str(ROOT), *filter(None, [env.get("PYTHONPATH")])]
                )
                result = subprocess.run(
                    [*COMMAND, str(entry)], cwd=root, env=env,
                    capture_output=True, encoding="utf-8", timeout=10,
                )
                if isinstance(expected, dict):
                    self.assertEqual(result.returncode, 1, result.stderr)
                    line = expected.get("line", r"\d+")
                    self.assertRegex(result.stderr, rf"^Error: .+ \(line {line}(?: in [^)]+)?\)")
                    self.assertNotIn("Traceback", result.stderr)
                    if expected["out"] is not None:
                        self.assertEqual(result.stdout, expected["out"])
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.stdout, expected)

    def test_definitions(self):
        self.check_cases(DEFINITIONS)

    def test_outer(self):
        self.check_cases(OUTER)

    def test_ranges(self):
        self.check_cases(RANGES)

    def test_key(self):
        self.check_cases(KEY)

    def test_formatting(self):
        self.check_cases(FORMATTING)

