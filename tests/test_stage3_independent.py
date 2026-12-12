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
    "print(tostr([2] + [3]))\noperator (vec) + (vec) as (a, b)\n    return a[0] + b[0]\n",
    "5\n"
  ],
  [
    "builtin_precedence",
    "operator (vec) + (vec) as (a, b)\n    return [a[0] + b[0]]\noperator (vec) * (vec) as (a, b)\n    return [a[0] * b[0]]\nprint(tostr(([2] + [3] * [4])[0]))",
    "14\n"
  ],
  [
    "builtin_right_power",
    "operator (vec) ^ (vec) as (a, b)\n    return [a[0] ^ b[0]]\nprint(tostr(([2] ^ [3] ^ [2])[0]))",
    "512\n"
  ],
  [
    "postfix",
    "operator (dec) ! as (n)\n    return n + 10\nprint(tostr(2 !))",
    "12\n"
  ],
  [
    "postfix_chain",
    "operator (dec) ! as (n)\n    return n + 10\nprint(tostr(2 ! !))",
    "22\n"
  ],
  [
    "postfix_precedence",
    "operator (dec) ! as (n)\n    return n + 10\nprint(tostr(2 ^ 1 !))",
    "2048\n"
  ],
  [
    "prefix",
    "operator neg (dec) as (a)\n    return a + 1\nprint(tostr(neg neg 2))",
    "4\n"
  ],
  [
    "prefix_power",
    "operator neg (dec) as (a)\n    return a + 1\nprint(tostr(neg 2 ^ 3))",
    "9\n"
  ],
  [
    "custom_infix_left",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(tostr(10 dot 3 dot 2))",
    "5\n"
  ],
  [
    "custom_infix_mixed",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\noperator (dec) cross (dec) as (a, b)\n    return a * b\nprint(tostr(10 dot 3 cross 2))",
    "14\n"
  ],
  [
    "custom_infix_low",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(tostr(10 dot 2 + 3))",
    "5\n"
  ],
  [
    "symbol_name",
    "operator (dec) <+> (dec) as (a, b)\n    return a + b\nprint(tostr(2 <+> 3))",
    "5\n"
  ],
  [
    "str_dec_add",
    "operator (str) + (dec) as (a, b)\n    return b + 1\nprint(tostr(\"a\" + 2))",
    "3\n"
  ],
  [
    "dec_str_mul",
    "operator (dec) * (str) as (a, b)\n    return a + 1\nprint(tostr(2 * \"a\"))",
    "3\n"
  ],
  [
    "first_overload",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\noperator (dec) dot (dec) as (a, b)\n    return 99\nprint(tostr(8 dot 3))",
    "5\n"
  ],
  [
    "different_overload",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\noperator (str) dot (str) as (a, b)\n    return a + b\nprint(tostr(\"a\" dot \"b\"))",
    "ab\n"
  ],
  [
    "exact_first",
    "[] + [] = 7\noperator (vec) + (vec) as (a, b)\n    return a[0] + b[0]\nprint(tostr([] + []))",
    "7\n"
  ],
  [
    "exact_after_general",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\n3 dot 2 = 99\nprint(tostr(3 dot 2))",
    "1\n"
  ],
  [
    "exact_postfix",
    "0 ! = 1\noperator (dec) ! as (n)\n    return n + 10\nprint(tostr(0 !))\nprint(tostr(2 !))",
    "1\n12\n"
  ],
  [
    "exact_prefix",
    "- [] = 9\nprint(tostr(- []))",
    "9\n"
  ],
  [
    "exact_computed",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\n(3 dot 1) cross 4 = 8\noperator (dec) cross (dec) as (a, b)\n    return 0\nprint(tostr(2 cross 4))",
    "8\n"
  ],
  [
    "exact_builtin",
    "0 ! = count([1, 2])\noperator (dec) ! as (x)\n    return 99\nprint(tostr(0 !))",
    "2\n"
  ],
  [
    "unambiguous_infix",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (dec) as (a, b)\n    return a * 10 + b\nprint(tostr(2 ! 3))\nprint(tostr(2 ! (- 3)))",
    "23\n17\n"
  ],
  [
    "unambiguous_postfix",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (dec) as (a, b)\n    return a * 10 + b\nprint(tostr((2 !) - 3))\nprint(tostr(2 ! !))",
    "9\n22\n"
  ],
  [
    "postfix_index",
    "operator (dec) ! as (n)\n    return [n, n + 1]\nprint(tostr((2 !)[0]))",
    "2\n"
  ],
  [
    "infix_vector_rhs",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (vec) as (a, b)\n    return a + b[0]\nprint(tostr(2 ! [3]))",
    "5\n"
  ],
  [
    "operator_function_body",
    "operator (dec) dot (dec) as (a, b)\n    return helper(a, b)\nfunction helper(dec, dec) as (x, y)\n    return x + y\nprint(tostr(2 dot 3))",
    "5\n"
  ],
  [
    "operator_nested_function",
    "operator (dec) dot (dec) as (a, b)\n    function helper(dec) as (x)\n        return x + 1\n    return helper(a) + b\nprint(tostr(2 dot 3))",
    "6\n"
  ],
  [
    "operator_recursion",
    "operator (dec) dot (dec) as (a, b)\n    if a == 0\n        return b\n    return (a - 1) dot (b + 1)\nprint(tostr(3 dot 4))",
    "7\n"
  ],
  [
    "comparison_custom",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nprint(tostr([1] < [2]))\nprint(tostr([2] < [1]))",
    "true\nfalse\n"
  ],
  [
    "comparison_word",
    "comparison (dec) smaller (dec) as (a, b)\n    return a < b\nprint(tostr(1 + 2 smaller 4 and true))",
    "true\n"
  ],
  [
    "comparison_mixed_chain",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\ncomparison (vec) smaller (dec) as (a, b)\n    return a[0] < b\nprint(tostr([1] < [2] smaller 3 < 4))",
    "true\n"
  ],
  [
    "comparison_once",
    "calls = 0\nfunction middle()\n    calls = calls + 1\n    return [2]\ncomparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nprint(tostr([1] < middle() < [3]))\nprint(tostr(calls))",
    "true\n1\n"
  ],
  [
    "comparison_short_circuit",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nfunction late()\n    print(tostr(99))\n    return [3]\nprint(tostr([2] < [1] < late()))",
    "false\n"
  ],
  [
    "comparison_exact",
    "1 smaller 2 = true\ncomparison (dec) smaller (dec) as (a, b)\n    return false\nprint(tostr(1 smaller 2))\nprint(tostr(2 smaller 1))",
    "true\nfalse\n"
  ],
  [
    "outer_for_param",
    "operator (dec) dot (dec) as (n, b)\n    return n + b\nfor n in [1, 2]\n    print(tostr(n dot 3))",
    "4\n5\n"
  ],
  [
    "outer_for_local",
    "operator (dec) dot (dec) as (a, b)\n    n = a + b\n    return n\nfor n in [1, 2]\n    print(tostr(n dot 3))\n    print(tostr(n))",
    "4\n1\n5\n2\n"
  ],
  [
    "outer_for_inner_loop",
    "operator (dec) dot (dec) as (a, b)\n    total = 0\n    for n in [a, b]\n        total = total + n\n    return total\nfor n in [1, 2]\n    print(tostr(n dot 3))",
    "4\n5\n"
  ],
  [
    "outer_for_function_param",
    "function f(dec) as (n)\n    return n + 1\nfor n in [1, 2]\n    print(tostr(f(n)))",
    "2\n3\n"
  ],
  [
    "outer_for_function_local",
    "function f(dec) as (a)\n    n = a + 1\n    return n\nfor n in [1, 2]\n    print(tostr(f(n)))\n    print(tostr(n))",
    "2\n1\n3\n2\n"
  ],
  [
    "element_name_same_as_operator",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\np = [\"dot\": 1]\nprint(tostr(p[\"dot\"] dot 1))\nprint(tostr(p))",
    "0\n[\"dot\": 1]\n"
  ]
]
ERRORS = [
  [
    "builtin_dec_add",
    "print(tostr(9))\noperator (dec) + (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_str_add",
    "print(tostr(9))\noperator (str) + (str) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_sub",
    "print(tostr(9))\noperator (dec) - (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_div",
    "print(tostr(9))\noperator (dec) / (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_mod",
    "print(tostr(9))\noperator (dec) % (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_pow",
    "print(tostr(9))\noperator (dec) ^ (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_dec_mul",
    "print(tostr(9))\noperator (dec) * (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_str_mul",
    "print(tostr(9))\noperator (str) * (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "builtin_func_mul",
    "print(tostr(9))\noperator (func) * (vec) as (a, b)\n    return 0\n",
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
    "print(tostr(9))\noperator * (vec) as (a)\n    return 0\n",
    ""
  ],
  [
    "wrong_postfix",
    "print(tostr(9))\noperator (vec) + as (a)\n    return 0\n",
    ""
  ],
  [
    "plus_start",
    "print(tostr(9))\noperator (dec) ++ (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "minus_start",
    "print(tostr(9))\noperator (dec) -- (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "reserved",
    "print(tostr(9))\noperator (dec) print (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "set_name",
    "print(tostr(9))\noperator (dec) dec (dec) as (a, b)\n    return 0\n",
    ""
  ],
  [
    "missing_as",
    "print(tostr(9))\noperator (dec) dot (dec)\n    return 0",
    ""
  ],
  [
    "wrong_as",
    "print(tostr(9))\noperator (dec) dot (dec) as (a)\n    return 0\n",
    ""
  ],
  [
    "duplicate_as",
    "print(tostr(9))\noperator (dec) dot (dec) as (a, a)\n    return 0\n",
    ""
  ],
  [
    "if_definition",
    "print(tostr(9))\nif true\n    operator (dec) dot (dec) as (a, b)\n        return 0",
    ""
  ],
  [
    "function_definition",
    "print(tostr(9))\nfunction f()\n    operator (dec) dot (dec) as (a, b)\n        return 0",
    ""
  ],
  [
    "comparison_eq",
    "print(tostr(9))\ncomparison (vec) == (vec) as (a, b)\n    return true\n",
    ""
  ],
  [
    "comparison_builtin",
    "print(tostr(9))\ncomparison (dec) < (dec) as (a, b)\n    return true\n",
    ""
  ],
  [
    "comparison_str",
    "print(tostr(9))\ncomparison (str) >= (str) as (a, b)\n    return true\n",
    ""
  ],
  [
    "comparison_prefix",
    "print(tostr(9))\ncomparison foo (vec) as (a)\n    return true\n",
    ""
  ],
  [
    "comparison_both",
    "print(tostr(9))\noperator (dec) dot (dec) as (a, b)\n    return a - b\ncomparison (dec) dot (dec) as (a, b)\n    return true\n",
    ""
  ],
  [
    "variable_collision",
    "print(tostr(9))\noperator (dec) dot (dec) as (a, b)\n    return a - b\ndot = 3",
    ""
  ],
  [
    "function_collision",
    "print(tostr(9))\noperator (dec) dot (dec) as (a, b)\n    return a - b\nfunction dot()\n    return 1",
    ""
  ],
  [
    "for_collision",
    "print(tostr(9))\noperator (dec) dot (dec) as (a, b)\n    return a - b\nfor dot in [1]\n    print(tostr(1))",
    ""
  ],
  [
    "as_collision",
    "print(tostr(9))\noperator (dec) dot (dec) as (a, b)\n    return a - b\nfunction f(dec) as (dot)\n    return 1",
    ""
  ],
  [
    "exact_builtin_overlap",
    "print(tostr(9))\n0 / 0 = 1",
    ""
  ],
  [
    "exact_variable",
    "print(tostr(9))\nzero = 0\n[] + [] = zero",
    ""
  ],
  [
    "exact_function",
    "print(tostr(9))\nfunction one()\n    return 1\n[] + [] = one()",
    ""
  ],
  [
    "exact_late_operator",
    "print(tostr(9))\n[] + [] = 2 dot 1\noperator (dec) dot (dec) as (a, b)\n    return a - b\n",
    ""
  ],
  [
    "outer_regular_param",
    "print(tostr(9))\nn = 1\noperator (dec) dot (dec) as (n, b)\n    return n + b\n",
    ""
  ],
  [
    "operator_not_value",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(tostr(dot))",
    None
  ],
  [
    "no_match",
    "operator (dec) dot (dec) as (a, b)\n    return a - b\nprint(tostr(\"a\" dot \"b\"))",
    None
  ],
  [
    "comparison_no_match",
    "comparison (vec) < (vec) as (a, b)\n    return a[0] < b[0]\nprint(tostr([1] < 2))",
    None
  ],
  [
    "comparison_dec_return",
    "comparison (vec) less (vec) as (a, b)\n    return 1\nprint(tostr([1] less [2]))",
    None
  ],
  [
    "comparison_str_return",
    "comparison (vec) less (vec) as (a, b)\n    return \"yes\"\nprint(tostr([1] less [2]))",
    None
  ],
  [
    "comparison_exact_nonbool",
    "1 smaller 2 = 1\ncomparison (dec) smaller (dec) as (a, b)\n    return false\nprint(tostr(1 smaller 2))",
    None
  ],
  [
    "postfix_unparenthesized_index",
    "operator (dec) ! as (n)\n    return [n]\nprint(tostr(2 ! [0]))",
    None
  ],
  [
    "ambiguous",
    "operator (dec) ! as (n)\n    return n + 10\noperator (dec) ! (dec) as (a, b)\n    return a * 10 + b\nprint(tostr(2 ! - 3))",
    ""
  ]
]


# §6 / #33. Use observable CLI output to distinguish the three fixities.
EXACT_DEFINITION_CASES = [
    ("infix", "1 dot 2 = 3\noperator (dec) dot (dec) as (a, b)\n    return 99\nprint(tostr(1 dot 2))", "3\n"),
    ("infix_vec", "[] dot [] = 5\noperator (vec) dot (vec) as (a, b)\n    return 99\nprint(tostr([] dot []))", "5\n"),
    ("prefix_dec", "neg 1 = 0\noperator neg (dec) as (x)\n    return 99\nprint(tostr(neg 1))", "0\n"),
    ("prefix_str", 'neg "a" = 9\noperator neg (str) as (x)\n    return 99\nprint(tostr(neg "a"))', "9\n"),
    ("postfix_dec", "0 ! = 1\noperator (dec) ! as (x)\n    return 99\nprint(tostr(0 !))", "1\n"),
    ("postfix_vec", "[] last = 0\noperator (vec) last as (x)\n    return 99\nprint(tostr([] last))", "0\n"),
    ("postfix_call", "count([1]) ! = 2\noperator (dec) ! as (x)\n    return 99\nprint(tostr(1 !))", "2\n"),
    (
        "declared_prefix_vector",
        "neg [] = 0\noperator neg (vec) as (x)\n"
        "    return 99\nprint(tostr(neg []))",
        "0\n",
    ),
    ("ordinary_assignment", "x = 1\nprint(tostr(x))", "1\n"),
    ("ordinary_function", "f(0) = 1\nprint(tostr(f(0)))", "1\n"),
    ("spaced_function", "neg (1) = 0\nprint(tostr(neg(1)))", "0\n"),
    ("builtin_exact_comparison", "[] < [] = true\nprint(tostr([] < []))", "true\n"),
    ("exact_with_calculation", "[] lt [] = true\noperator (vec) lt (vec) as (a, b)\n    return false\nprint(tostr([] lt []))", "true\n"),
    (
        "exact_with_comparison",
        "[] lt [] = true\ncomparison (vec) lt (vec) as (a, b)\n"
        "    return false\nprint(tostr([] lt [] lt []))",
        "true\n",
    ),
    (
        "outer_for_is_symbol_in_function",
        "function label()\n    return n\nfor n in [42]\n"
        "    print(tostr(label() == 42))\n    print(tostr(label()))",
        "false\nn\n",
    ),
    (
        "outer_for_is_symbol_in_operator",
        "operator (dec) dot (dec) as (a, b)\n    return n\n"
        "for n in [42]\n    print(tostr(1 dot 2))",
        "n\n",
    ),
    (
        "outer_for_reused_by_function_loop",
        "function f(dec) as (a)\n    total = 0\n    for n in [a, 2]\n"
        "        total = total + n\n    return total\n"
        "for n in [1, 3]\n    print(tostr(f(n)))\n    print(tostr(n))",
        "3\n1\n5\n3\n",
    ),
    (
        "mixed_chain_side_effects",
        "calls = 0\nfunction middle()\n    calls = calls + 1\n    return [2]\n"
        "comparison (dec) lt (vec) as (a, b)\n    return a < b[0]\n"
        "comparison (vec) lt (dec) as (a, b)\n    return a[0] < b\n"
        "print(tostr(1 lt middle() lt 3 < 4))\n"
        "print(tostr(5 lt middle() lt 3 < 1 / 0))\nprint(tostr(calls))",
        "true\nfalse\n2\n",
    ),
]

AMBIGUOUS_OPERATOR_DECLARATIONS = (
    'operator (dec) ! as (n)\n    return n\n'
    'operator (dec) ! (dec) as (a, b)\n    return a + b\n'
    'print("before")\n'
)

# Error cases carry the offending source line and the output before that line.
NUMBERED_ERRORS = [
    ("missing_infix", "print(\"before\")\n1 dot 2 = 3", 2, "", ("dot", "operator (dec) dot (dec)")),
    ("missing_prefix", "print(\"before\")\nneg 1 = 0", 2, "", ("neg", "operator neg (dec)")),
    ("missing_postfix", "print(\"before\")\n0 ! = 1", 2, "", ("!", "operator (dec) !")),
    ("missing_calculation_or_comparison", "print(\"before\")\n[] lt [] = true", 2, "", ("lt", "operator", "define")),
    ("wrong_infix_fixity", "print(\"before\")\noperator neg (dec) as (x)\n    return x\n1 neg 2 = 0", 4, "", ("neg", "infix", "operator")),
    ("wrong_postfix_fixity", "print(\"before\")\noperator (dec) ! (dec) as (a, b)\n    return a\n0 ! = 1", 4, "", ("!", "postfix", "operator")),
    ("bare_prefix_vector", 'print("before")\nneg [] = 0', 2, "", ("operator", "neg")),
    ("index_assignment", 'print("before")\nx = [0]\nx[0] = 1', 3, "", ("set",)),
    (
        "arithmetic_exact_has_no_comparison_chain",
        '[] lt [] = true\noperator (vec) lt (vec) as (a, b)\n    return false\nprint("before")\nprint(tostr([] lt [] lt []))',
        5, "before\n", (),
    ),
    (
        "comparison_bare_return",
        'comparison (vec) lt (vec) as (a, b)\n    return\n'
        'print("before")\nprint(tostr([] lt []))',
        4, "before\n", (),
    ),
    (
        "comparison_fallthrough",
        'comparison (vec) lt (vec) as (a, b)\n    print("body")\n'
        'print("before")\nprint(tostr([] lt []))',
        4, "before\nbody\n", (),
    ),
    (
        "comparison_number",
        'comparison (vec) lt (vec) as (a, b)\n    return 0\n'
        'print("before")\nprint(tostr([] lt []))',
        4, "before\n", (),
    ),
    (
        "malformed_postfix_header",
        'print("before")\noperator (dec) ! as (x, y)\n    return x',
        2, "", (),
    ),
    (
        "malformed_exact_rhs",
        'print("before")\noperator (dec) ! as (x)\n    return x\ncount([1]) ! = )',
        4, "", (),
    ),
    (
        "comparison_missing_as_comma",
        'print("before")\ncomparison (vec) lt (vec) as (a b)',
        2, "", (),
    ),
    (
        "operator_missing_rhs",
        'operator (dec) dot (dec) as (a, b)\n    return a\n'
        'print("before")\nprint(tostr(1 dot ))',
        4, "", (),
    ),
    (
        "operator_inside_loop",
        'print("before")\nfor n in [1]\n'
        '    operator (dec) ! as (x)\n        return x',
        3, "", (),
    ),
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


    def assert_numbered_error(self, source, line, prior_output):
        result = self.run_program(source)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        self.assertRegex(result.stderr, rf"^Error: .+ \(line {line}\)(?::)?\n")
        self.assertEqual(result.stdout, prior_output)
        return result.stderr

    def test_exact_definitions_and_scope(self):
        for name, source, output in EXACT_DEFINITION_CASES:
            with self.subTest(case=name):
                result = self.run_program(source)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, output)
                self.assertEqual(result.stderr, "")

    def test_numbered_errors(self):
        for name, source, line, output, fragments in NUMBERED_ERRORS:
            with self.subTest(case=name):
                error = self.assert_numbered_error(source, line, output)
                for fragment in fragments:
                    self.assertIn(fragment, error)

    def test_all_parenthesized_readings(self):
        cases = [
            ("two_occurrences", "1 ! - 2 ! - 3", 4, ()),
            ("index_call_and_string", '[1][0] ! - count(["!"])', 2, ('[1][0]', 'count(["!"])')),
        ]
        for name, expression, count, fragments in cases:
            with self.subTest(case=name):
                source = AMBIGUOUS_OPERATOR_DECLARATIONS + f"print(tostr({expression}))"
                diagnostic = self.assert_numbered_error(source, 6, "")
                candidates = diagnostic.splitlines()[1:]
                self.assertEqual(len(candidates), count, diagnostic)
                self.assertTrue(all(candidate.startswith("  ") for candidate in candidates))
                compact = [re.sub(r"\s+", "", candidate) for candidate in candidates]
                self.assertEqual(len(set(compact)), count, diagnostic)
                if name == "two_occurrences":
                    # Distinguish each pair of choices independently of formatting/order.
                    choices = {
                        (("1!)" in item), ("2!)" in item))
                        for item in compact
                    }
                    self.assertEqual(choices, {(False, False), (False, True), (True, False), (True, True)})
                for candidate in compact:
                    for fragment in fragments:
                        self.assertIn(fragment, candidate)


if __name__ == "__main__":
    unittest.main()
