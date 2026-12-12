"""Stage 3 black-box conformance: spec §6 and designer decisions #26/#28.

No implementation internals are imported. Run against any CLI via LIG_TEST_COMMAND.
"""
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", "")) or [sys.executable, "-m", "lig"]

SUCCESS = [
  [
    "forward_registration",
    "print([2] + [3])\noperator (vec) + (vec) as (a, b)\n    return a[0] + b[0]\n",
    "5\n"
  ],
  [
    "builtin_precedence",
    "operator (vec) + (vec) as (a, b)\n    return [a[0] + b[0]]\noperator (vec) * (vec) as (a, b)\n    return [a[0] * b[0]]\nprint(([2] + [3] * [4])[0])",
    "14\n"
  ],
  [
    "builtin_right_power",
    "operator (vec) ^ (vec) as (a, b)\n    return [a[0] ^ b[0]]\nprint(([2] ^ [3] ^ [2])[0])",
    "512\n"
  ],
  [
    "postfix",
    "operator (dec) ! as (n)\n    return n + 10\nprint(2 !)",
    "12\n"
  ],
  [
    "postfix_chain",
    "operator (dec) ! as (n)\n    return n + 10\nprint(2 ! !)",
    "22\n"
  ],
  [
    "postfix_precedence",
    "operator (dec) ! as (n)\n    return n + 10\nprint(2 ^ 1 !)",
    "2048\n"
  ],
  [
    "prefix",
    "operator neg (dec) as (a)\n    return a + 1\nprint(neg neg 2)",
    "4\n"
  ],
  [
    "prefix_power",
    "operator neg (dec) as (a)\n    return a + 1\nprint(neg 2 ^ 3)",
    "9\n"
  ],
  [
    "custom_infix_left",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(10 dot 3 dot 2)",
    "5\n"
  ],
  [
    "custom_infix_mixed",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\noperator (dec) cross (dec) as (a, b)\n    return a * b\nprint(10 dot 3 cross 2)",
    "14\n"
  ],
  [
    "custom_infix_low",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(10 dot 2 + 3)",
    "5\n"
  ],
  [
    "symbol_name",
    "operator (dec) <+> (dec) as (a, b)\n    return a + b\nprint(2 <+> 3)",
    "5\n"
  ],
  [
    "str_dec_add",
    "operator (str) + (dec) as (a, b)\n    return b + 1\nprint(\"a\" + 2)",
    "3\n"
  ],
  [
    "dec_str_mul",
    "operator (dec) * (str) as (a, b)\n    return a + 1\nprint(2 * \"a\")",
    "3\n"
  ],
  [
    "first_overload",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\noperator (dec) dot (dec) as (a, b)\n    return 99\nprint(8 dot 3)",
    "5\n"
  ],
  [
    "different_overload",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\noperator (str) dot (str) as (a, b)\n    return a + b\nprint(\"a\" dot \"b\")",
    "ab\n"
  ],
  [
    "exact_first",
    "[] + [] = 7\noperator (vec) + (vec) as (a, b)\n    return a[0] + b[0]\nprint([] + [])",
    "7\n"
  ],
  [
    "exact_after_general",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\n3 dot 2 = 99\nprint(3 dot 2)",
    "1\n"
  ],
  [
    "exact_postfix",
    "0 ! = 1\noperator (dec) ! as (n)\n    return n + 10\nprint(0 !)\nprint(2 !)",
    "1\n12\n"
  ],
  [
    "exact_prefix",
    "- [] = 9\nprint(- [])",
    "9\n"
  ],
  [
    "exact_computed",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\n(3 dot 1) cross 4 = 8\noperator (dec) cross (dec) as (a, b)\n    return 0\nprint(2 cross 4)",
    "8\n"
  ],
  [
    "exact_builtin",
    "0 ! = count([1, 2])\nprint(0 !)",
    "2\n"
  ],
  [
    "unambiguous_infix",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (dec) as (a, b)\n    return a * 10 + b\nprint(2 ! 3)\nprint(2 ! (- 3))",
    "23\n17\n"
  ],
  [
    "unambiguous_postfix",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (dec) as (a, b)\n    return a * 10 + b\nprint((2 !) - 3)\nprint(2 ! !)",
    "9\n22\n"
  ],
  [
    "postfix_index",
    "operator (dec) ! as (n)\n    return [n, n + 1]\nprint((2 !)[0])",
    "2\n"
  ],
  [
    "infix_vector_rhs",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (vec) as (a, b)\n    return a + b[0]\nprint(2 ! [3])",
    "5\n"
  ],
  [
    "operator_function_body",
    "operator (dec) dot (dec) as (a, b)\n    return helper(a, b)\nfunction helper(dec, dec) as (x, y)\n    return x + y\nprint(2 dot 3)",
    "5\n"
  ],
  [
    "operator_nested_function",
    "operator (dec) dot (dec) as (a, b)\n    function helper(dec) as (x)\n        return x + 1\n    return helper(a) + b\nprint(2 dot 3)",
    "6\n"
  ],
  [
    "operator_recursion",
    "operator (dec) dot (dec) as (a, b)\n    if a == 0\n        return b\n    return (a - 1) dot (b + 1)\nprint(3 dot 4)",
    "7\n"
  ],
  [
    "comparison_custom",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nprint([1] < [2])\nprint([2] < [1])",
    "true\nfalse\n"
  ],
  [
    "comparison_word",
    "comparison (dec) smaller (dec) as (a, b)\n    return a < b\nprint(1 + 2 smaller 4 and true)",
    "true\n"
  ],
  [
    "comparison_mixed_chain",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\ncomparison (vec) smaller (dec) as (a, b)\n    return a[0] < b\nprint([1] < [2] smaller 3 < 4)",
    "true\n"
  ],
  [
    "comparison_once",
    "calls = 0\nfunction middle()\n    calls = calls + 1\n    return [2]\ncomparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nprint([1] < middle() < [3])\nprint(calls)",
    "true\n1\n"
  ],
  [
    "comparison_short_circuit",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nfunction late()\n    print(99)\n    return [3]\nprint([2] < [1] < late())",
    "false\n"
  ],
  [
    "comparison_exact",
    "1 smaller 2 = true\ncomparison (dec) smaller (dec) as (a, b)\n    return false\nprint(1 smaller 2)\nprint(2 smaller 1)",
    "true\nfalse\n"
  ],
  [
    "outer_for_param",
    "operator (dec) dot (dec) as (n, b)\n    return n + b\nfor n in [1, 2]\n    print(n dot 3)",
    "4\n5\n"
  ],
  [
    "outer_for_local",
    "operator (dec) dot (dec) as (a, b)\n    n = a + b\n    return n\nfor n in [1, 2]\n    print(n dot 3)\n    print(n)",
    "4\n1\n5\n2\n"
  ],
  [
    "outer_for_inner_loop",
    "operator (dec) dot (dec) as (a, b)\n    total = 0\n    for n in [a, b]\n        total = total + n\n    return total\nfor n in [1, 2]\n    print(n dot 3)",
    "4\n5\n"
  ],
  [
    "outer_for_function_param",
    "function f(dec) as (n)\n    return n + 1\nfor n in [1, 2]\n    print(f(n))",
    "2\n3\n"
  ],
  [
    "outer_for_function_local",
    "function f(dec) as (a)\n    n = a + 1\n    return n\nfor n in [1, 2]\n    print(f(n))\n    print(n)",
    "2\n1\n3\n2\n"
  ]
]
ERRORS = [
  [
    "builtin_dec_add",
    "print(9)\noperator (dec) + (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_str_add",
    "print(9)\noperator (str) + (str) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_sub",
    "print(9)\noperator (dec) - (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_div",
    "print(9)\noperator (dec) / (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_mod",
    "print(9)\noperator (dec) % (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_pow",
    "print(9)\noperator (dec) ^ (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_mul",
    "print(9)\noperator (dec) * (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_str_mul",
    "print(9)\noperator (str) * (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_func_mul",
    "print(9)\noperator (func) * (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_prefix_+",
    "operator + (dec) as (a)\n    return 0\n",
    ""
  ],
  [
    "builtin_prefix_-",
    "operator - (dec) as (a)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_==",
    "operator (vec) == (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_!=",
    "operator (vec) != (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_<",
    "operator (vec) < (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_>",
    "operator (vec) > (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_<=",
    "operator (vec) <= (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_>=",
    "operator (vec) >= (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_and",
    "operator (vec) and (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_or",
    "operator (vec) or (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_..",
    "operator (vec) .. (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_...",
    "operator (vec) ... (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "forbidden_operator_=",
    "operator (vec) = (vec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "wrong_fixity",
    "print(9)\noperator * (vec) as (a)\n    return 0\n",
    ""
  ],
  [
    "wrong_postfix",
    "print(9)\noperator (vec) + as (a)\n    return 0\n",
    ""
  ],
  [
    "plus_start",
    "print(9)\noperator (dec) ++ (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "minus_start",
    "print(9)\noperator (dec) -- (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "reserved",
    "print(9)\noperator (dec) print (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "set_name",
    "print(9)\noperator (dec) dec (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "missing_as",
    "print(9)\noperator (dec) dot (dec)\n    return 0",
    ""
  ],
  [
    "wrong_as",
    "print(9)\noperator (dec) dot (dec) as (a)\n    return 0\n",
    ""
  ],
  [
    "duplicate_as",
    "print(9)\noperator (dec) dot (dec) as (a, a)\n    return 0\n",
    ""
  ],
  [
    "if_definition",
    "print(9)\nif true\n    operator (dec) dot (dec) as (a, b)\n        return 0",
    ""
  ],
  [
    "function_definition",
    "print(9)\nfunction f()\n    operator (dec) dot (dec) as (a, b)\n        return 0",
    ""
  ],
  [
    "comparison_eq",
    "print(9)\ncomparison (vec) == (vec) as (a, b)\n    return true\n",
    ""
  ],
  [
    "comparison_builtin",
    "print(9)\ncomparison (dec) < (dec) as (a, b)\n    return true\n",
    ""
  ],
  [
    "comparison_str",
    "print(9)\ncomparison (str) >= (str) as (a, b)\n    return true\n",
    ""
  ],
  [
    "comparison_prefix",
    "print(9)\ncomparison foo (vec) as (a)\n    return true\n",
    ""
  ],
  [
    "comparison_both",
    "print(9)\noperator (dec) dot (dec) as (a, b)\n    return a - b\ncomparison (dec) dot (dec) as (a, b)\n    return true\n",
    ""
  ],
  [
    "variable_collision",
    "print(9)\noperator (dec) dot (dec) as (a, b)\n    return a - b\ndot = 3",
    ""
  ],
  [
    "function_collision",
    "print(9)\noperator (dec) dot (dec) as (a, b)\n    return a - b\nfunction dot()\n    return 1",
    ""
  ],
  [
    "for_collision",
    "print(9)\noperator (dec) dot (dec) as (a, b)\n    return a - b\nfor dot in [1]\n    print(1)",
    ""
  ],
  [
    "as_collision",
    "print(9)\noperator (dec) dot (dec) as (a, b)\n    return a - b\nfunction f(dec) as (dot)\n    return 1",
    ""
  ],
  [
    "element_collision",
    "print(9)\noperator (dec) dot (dec) as (a, b)\n    return a - b\nprint([dot: 1])",
    ""
  ],
  [
    "exact_builtin_overlap",
    "print(9)\n0 / 0 = 1",
    ""
  ],
  [
    "exact_variable",
    "print(9)\nzero = 0\n0 ! = zero",
    ""
  ],
  [
    "exact_function",
    "print(9)\nfunction one()\n    return 1\n0 ! = one()",
    ""
  ],
  [
    "exact_late_operator",
    "print(9)\n0 ! = 2 dot 1\noperator (dec) dot (dec) as (a, b)\n    return a - b\n",
    ""
  ],
  [
    "outer_regular_param",
    "print(9)\nn = 1\noperator (dec) dot (dec) as (n, b)\n    return n + b\n",
    ""
  ],
  [
    "operator_not_value",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(dot)",
    None
  ],
  [
    "no_match",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(\"a\" dot \"b\")",
    None
  ],
  [
    "comparison_no_match",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nprint([1] < 2)",
    None
  ],
  [
    "comparison_dec_return",
    "comparison (vec) less (vec) as (a, b)\n    return 1\nprint([1] less [2])",
    None
  ],
  [
    "comparison_str_return",
    "comparison (vec) less (vec) as (a, b)\n    return \"yes\"\nprint([1] less [2])",
    None
  ],
  [
    "comparison_exact_nonbool",
    "1 smaller 2 = 1\ncomparison (dec) smaller (dec) as (a, b)\n    return false\nprint(1 smaller 2)",
    None
  ],
  [
    "postfix_unparenthesized_index",
    "operator (dec) ! as (n)\n    return [n]\nprint(2 ! [0])",
    None
  ],
  [
    "ambiguous",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (dec) as (a, b)\n    return a * 10 + b\nprint(2 ! - 3)",
    ""
  ]
]


class Stage3IndependentTests(unittest.TestCase):
    def run_program(self, source):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "program.lig"
            path.write_text(source + "\n", encoding="utf-8")
            return subprocess.run(
                [*COMMAND, str(path)], cwd=ROOT, capture_output=True,
                text=True, encoding="utf-8", timeout=60,
            )

    def test_success_cases(self):
        for name, source, output in SUCCESS:
            with self.subTest(case=name):
                result = self.run_program(source)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, output)
                self.assertEqual(result.stderr, "")

    def test_error_cases(self):
        for name, source, prior_output in ERRORS:
            with self.subTest(case=name):
                result = self.run_program(source)
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, r"^Error:")
                self.assertNotIn("Traceback", result.stderr)
                if prior_output is not None:
                    self.assertEqual(result.stdout, prior_output)
                if name == "ambiguous":
                    compact = re.sub(r"\s+", "", result.stderr)
                    self.assertIn("2!(-3)", compact)
                    self.assertIn("(2!)-3", compact)
                else:
                    self.assertRegex(result.stderr, r"\(line \d+\)")


if __name__ == "__main__":
    unittest.main()
