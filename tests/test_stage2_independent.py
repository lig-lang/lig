"""第2段階の独立黒箱テスト。docs/spec.md と Issue #19 の判断のみから作成。"""
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", shlex.quote(sys.executable) + " -m lig"))

# (case, source, expected stdout)
SUCCESS = [
    ("if_true", '''
        if true
            print("yes")
        else
            print("no")
        print("end")
    ''', "yes\nend\n"),
    ("if_false", '''
        if false
            print("wrong")
        print("end")
    ''', "end\n"),
    ("elif_first_match", '''
        if false
            print("wrong")
        elif 1
            print("first")
        elif 1 / 0 == 0
            print("wrong")
        else
            print("wrong")
    ''', "first\n"),
    ("else", '''
        if 0
            print("wrong")
        elif false
            print("wrong")
        else
            print("else")
    ''', "else\n"),
    ("nested_if", '''
        if true
            if 0
                print("wrong")
            else
                print("inner")
            print("outer")
        print("end")
    ''', "inner\nouter\nend\n"),
    ("branch_assignment", '''
        if 1
            n = 3
        else
            n = 4
        print(tostr(n))
    ''', "3\n"),
    ("while_count", '''
        i = 0
        while i < 4
            print(tostr(i))
            i = i + 1
    ''', "0\n1\n2\n3\n"),
    ("while_zero", '''
        while 0
            print("wrong")
        print("end")
    ''', "end\n"),
    ("while_next_break", '''
        i = 0
        while true
            i = i + 1
            if i == 2
                next
            if i == 4
                break
            print(tostr(i))
        print(tostr(i))
    ''', "1\n3\n4\n"),
    ("for_value_order", '''
        for elem in [3, 1, 2]
            print(tostr(elem))
    ''', "3\n1\n2\n"),
    ("for_descending_is_empty", '''
        for n in [3 .. 1]
            print(tostr(n))
        for n in reverse([1 .. 3])
            print(tostr(n))
    ''', "3\n2\n1\n"),
    ("for_empty_vector_indices", '''
        a = []
        for i in [0 .. count(a) - 1]
            print("wrong")
        print("end")
    ''', "end\n"),
    ("for_empty", '''
        for item in []
            print("wrong")
        print("end")
    ''', "end\n"),
    ("for_str_unicode", '''
        for ch in "日😀本"
            print(ch)
    ''', "日\n😀\n本\n"),
    ("for_named_order", '''
        p = ["left": 3, "right": 4]
        for k:v in p
            print(tostr(k) + ":" + tostr(v))
    ''', "left:3\nright:4\n"),
    ("for_break_next", '''
        for n in [1 .. 5]
            if n == 2
                next
            if n == 4
                break
            print(tostr(n))
        print("end")
    ''', "1\n3\nend\n"),
    ("nested_loops", '''
        for i in [1, 2]
            for j in [1, 2, 3]
                if j == 2
                    break
                print(tostr(i * 10 + j))
            print("outer")
    ''', "11\nouter\n21\nouter\n"),
    ("fizzbuzz", '''
        for n in [1 .. 15]
            if n % 15 == 0
                print("FizzBuzz")
            elif n % 3 == 0
                print("Fizz")
            elif n % 5 == 0
                print("Buzz")
            else
                print(tostr(n))
    ''', "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz\n"),
    ("function_typed", '''
        function scale(num, str) as (n, s)
            return s * n
        print(scale(3, "ab"))
    ''', "ababab\n"),
    ("function_overload", '''
        function show(num) as (n)
            return tostr(n + 1)
        function show(str) as (s)
            return s + "!"
        print(show(4))
        print(show("ok"))
    ''', "5\nok!\n"),
    ("all_six_types", '''
        function id(num) as (n)
            return n
        function id(str) as (s)
            return s
        function id(bool) as (b)
            return b
        function id(vec) as (v)
            return v
        function id(sym) as (k)
            return k
        function id(func) as (f)
            return f
        print(tostr(id(2)))
        print(id("a"))
        print(tostr(id(true)))
        print(tostr(id([1, 2])))
        print(tostr(id(tag)))
        g = id(count)
        print(tostr(g([1, 2, 3])))
    ''', "2\na\ntrue\n[1, 2]\ntag\n3\n"),
    ("function_first_definition", '''
        function f(num) as (n)
            return 1
        function f(num) as (m)
            return 2
        print(tostr(f(10)))
    ''', "1\n"),
    ("named_args_reorder", '''
        function area(num, num) as (w, h)
            return w * 10 + h
        print(tostr(area("h": 2, "w": 3)))
        print(tostr(area(4, "h": 5)))
    ''', "32\n45\n"),
    ("named_args_calculated", '''
        function f(num, num) as (width, height)
            return width * 10 + height
        key = "height"
        print(tostr(f(key: 2, "width": 7)))
    ''', "72\n"),
    ("function_vector_call", '''
        function f(num, num) as (a, b)
            return a * 10 + b
        print(tostr(f * [2, 3]))
        print(tostr(f(2, 3)))
        print(tostr(f * ["b": 5, "a": 4]))
    ''', "23\n23\n45\n"),
    ("function_is_value", '''
        function double(num) as (n)
            return n * 2
        copy = double
        print(tostr(copy(7)))
        function apply(func, num) as (f, v)
            return f(v)
        print(tostr(apply(double, 9)))
    ''', "14\n18\n"),
    ("function_return_vec", '''
        function pair(num) as (n)
            return [n, n + 1]
        p = pair(4)
        print(tostr(p[0]))
        print(tostr(p[1]))
    ''', "4\n5\n"),
    ("return_early", '''
        function pick(num) as (n)
            if n == 1
                return "one"
            return "other"
        print(pick(1))
        print(pick(2))
    ''', "one\nother\n"),
    ("return_from_loop", '''
        function first(num) as (n)
            for elem in [1 .. n]
                if elem == 2
                    return elem
            return 0
        print(tostr(first(4)))
    ''', "2\n"),
    ("no_return_statement", '''
        function emit(str) as (s)
            print(s)
        emit("ok")
        print("end")
    ''', "ok\nend\n"),
    ("factorial_exact_definition", '''
        fact(0) = 1
        function fact(num) as (n)
            return n * fact(n - 1)
        print(tostr(fact(0)))
        print(tostr(fact(5)))
    ''', "1\n120\n"),
    ("exact_rhs_immediate", '''
        a = 2
        f(0) = a
        a = 9
        print(tostr(f(0)))
    ''', "2\n"),
    ("recursive_locals", '''
        function total(num) as (n)
            if n == 0
                return 0
            saved = n
            rest = total(n - 1)
            return saved + rest
        print(tostr(total(5)))
    ''', "15\n"),
    ("outer_read", '''
        total = 7
        function add(num) as (n)
            return total + n
        print(tostr(add(2)))
        print(tostr(total))
        total = add(3)
        print(tostr(total))
    ''', "9\n7\n10\n"),
    ("local_symbol_outside", '''
        function f(num) as (n)
            x = n
            return x
        p = [x]
        print(tostr(f(7)))
        print(tostr(p[0]))
        print(tostr(x))
    ''', "7\nx\nx\n"),
    ("separate_function_scopes", '''
        function f(num) as (n)
            x = n
            return x
        function g(num) as (n)
            x = n * 10
            return x
        print(tostr(f(3)))
        print(tostr(g(3)))
        print(tostr(x))
    ''', "3\n30\nx\n"),
    ("outer_write_with_outer", '''
        total = 7
        function add(num) as (n)
            outer total = total + n
            return total
        print(tostr(add(2)))
        print(tostr(total))
    ''', "9\n9\n"),
    ("outer_memo", '''
        function fib(num) as (n)
            if n < 2
                return n
            answer = fib(n - 1) + fib(n - 2)
            outer fib(n) = answer
            return answer
        print(tostr(fib(80)))
    ''', "23416728348467685\n"),
    ("outer_declared_later", '''
        function f(num) as (n)
            return x + n
        x = 1
        print(tostr(f(7)))
        print(tostr(x))
    ''', "8\n1\n"),
    ("local_values_not_retained", '''
        function f(num) as (n)
            x = n
            return x
        print(tostr(f(7)))
        print(tostr(f(8)))
    ''', "7\n8\n"),
    ("short_circuit_condition", '''
        if false and (1 / 0 == 0)
            print("wrong")
        elif true or (1 / 0 == 0)
            print("ok")
    ''', "ok\n"),
    ("for_unnamed_key", "for k:v in [1, \"x\": 2]\n    print(tostr(k) + \":\" + tostr(v))", "0:1\nx:2\n"),
    ("for_str_key", "for k:c in \"ab\"\n    print(tostr(k) + c)", "0a\n1b\n"),
    ("for_reuse", "for i in [1]\n    print(tostr(i))\nfor i in [2]\n    print(tostr(i))", "1\n2\n"),
    ("for_snapshot", "v = [1, 2]\nfor i in v\n    v = [9]\n    print(tostr(i))", "1\n2\n"),
    ("no_args", "function f()\n    return 4\nfunction g() as ()\n    return 5\nprint(tostr([f(), g()]))", "[4, 5]\n"),
    ("bare_return", "function f()\n    return\n    print(\"wrong\")\nf()\nprint(\"ok\")", "ok\n"),
    ("unused_return", "function f()\n    return 7\nf()\nprint(\"ok\")", "ok\n"),
    ("exact_args_immediate", "x = 1\nf(x) = 9\nx = 2\nprint(tostr(f(1)))", "9\n"),
    ("exact_no_args", "f() = 3\nprint(tostr(f()))", "3\n"),
    ("alias_updates", "function f(num) as (n)\n    return n\ng = f\nfunction f(str) as (s)\n    return s\nprint(g(\"ok\"))\nprint(tostr(f == g))", "ok\ntrue\n"),
    ("nested_function", "function wrap(num) as (n)\n    function inner(num) as (m)\n        return n + m\n    return inner(2)\nprint(tostr(wrap(3)))\nprint(tostr(inner))", "5\ninner\n"),
    ("deep_recursion", "function f(num) as (n)\n    if n == 0\n        return 0\n    return f(n - 1)\nprint(tostr(f(10000)))", "0\n"),
]

# (case, source, preceding stdout where the specification determines it, else None)
ERRORS = [
    ("if_dec_other", 'if 2\n    print("wrong")', ""),
    ("if_str", 'if "true"\n    print("wrong")', ""),
    ("if_vec", 'if []\n    print("wrong")', ""),
    ("if_sym", 'if tag\n    print("wrong")', ""),
    ("while_negative", 'while -1\n    print("wrong")', ""),
    ("while_fraction", 'while 0.5\n    print("wrong")', ""),
    ("elif_invalid", 'if false\n    print("wrong")\nelif 2\n    print("wrong")', ""),
    ("unassigned_branch", 'print("before")\nif false\n    x = 1\nprint(tostr(x))', "before\n"),
    ("unassigned_while", 'print("before")\nwhile false\n    x = 1\nprint(tostr(x))', "before\n"),
    ("expired_for_variable", 'for n in [1, 2]\n    print(tostr(n))\nprint(tostr(n))', None),
    ("expired_named_key", 'for k:v in ["a": 1]\n    print(tostr(k))\nprint(tostr(k))', None),
    ("expired_named_value", 'for k:v in ["a": 1]\n    print(tostr(v))\nprint(tostr(v))', None),
    ("non_iterable_dec", 'for n in 1\n    print(tostr(n))', ""),
    ("non_iterable_bool", 'for n in true\n    print(tostr(n))', ""),
    ("wrong_argument_type", 'function f(num) as (n)\n    return n\nprint(tostr(f("a")))', ""),
    ("wrong_argument_count", 'function f(num) as (n)\n    return n\nf(1, 2)', ""),
    ("missing_argument", 'function f(num) as (n)\n    return n\nf()', ""),
    ("unknown_named_arg", 'function f(num) as (n)\n    return n\nf("other": 1)', ""),
    ("named_then_positional", 'function f(num, num) as (a, b)\n    return a + b\nf("b": 2, 1)', ""),
    ("duplicate_named_argument", 'function f(num, num) as (a, b)\n    return a + b\nf("a": 1, "a": 2)', ""),
    ("named_argument_not_str", 'function f(num) as (n)\n    return n\nf(n: 1)', ""),
    ("exact_definition_named_arg", 'f(0) = 1\nf("n": 0)', ""),
    ("no_return_as_value", 'function emit(str) as (s)\n    print(s)\nx = emit("before")', "before\n"),
    ("local_unassigned", 'function f(num) as (n)\n    print("before")\n    print(tostr(x))\n    x = n\nf(7)', "before\n"),
    ("outer_unassigned", 'function f(num) as (n)\n    return x\nprint("before")\nf(7)\nx = 1', "before\n"),
    ("no_matching_exact", 'f(0) = 1\nf(1)', ""),
    ("bad_indentation", 'if true\nprint("wrong")', ""),
    ("for_assign", "for i in [1]\n    i = 2", None),
    ("for_nested_same", "for i in [1]\n    for i in [2]\n        print(\"x\")", None),
    ("for_reserved", "for true in [1]\n    print(\"x\")", None),
    ("for_outer_var", "x = 1\nfunction f()\n    for x in [2]\n        print(\"x\")\nf()", None),
    ("for_outer_func", "function g()\n    return 1\nfunction f()\n    for g in [1]\n        print(\"x\")\nf()", None),
    ("break_outside", "break", None),
    ("next_outside", "next", None),
    ("inline_block", "if true print(\"x\")", None),
    ("empty_block", "if true\n    // comment", None),
    ("before_definition", "f()\nfunction f()\n    return 1", None),
    ("conditional_definition", "if true\n    function f()\n        return 1", None),
    ("outer_param", "x = 1\nfunction f(num) as (x)\n    return x", None),
    ("outer_write", 'print("a")\ntotal = 7\nfunction add(num) as (n)\n    total = total + n\n    return total', ""),
    ("outer_write_declared_later", 'print("a")\nfunction f(num) as (n)\n    x = n\n    return x\nx = 1', ""),
    ("outer_write_nested", 'function f()\n    y = 1\n    function g()\n        y = 2\n    return y', ""),
    ("outer_missing_name", 'print("a")\nfunction f()\n    outer y = 2', ""),
    ("outer_top_level", 'print("a")\nx = 1\nouter x = 2', ""),
    ("outer_for_variable", 'print("a")\nfor i in [1]\n    print("b")\nfunction f()\n    outer i = 2', ""),
    ("outer_value_without_outer", 'print("a")\nfib(0) = 0\nfunction fib(num) as (n)\n    fib(n) = 1\n    return 1', ""),
    ("outer_as_name", 'print("a")\nouter = 1', ""),
    ("reserved_param", "function f(num) as (true)\n    return true", None),
    ("missing_as", "function f(num)\n    return 1", None),
    ("param_count", "function f(num) as (x, y)\n    return x", None),
    ("duplicate_param", "function f(num, num) as (x, x)\n    return x", None),
    ("return_outside", "return 1", None),
    ("return_comma", "function f()\n    return 1, 2", None),
    ("destructure", "function f()\n    return [1, 2]\na, b = f()", None),
    ("named_exact_definition", 'f("x": 1) = 2', None),
    ("bare_return_as_value", "function f()\n    return\nx = f()", None),
]


class Stage2IndependentTests(unittest.TestCase):
    def run_lig(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.lig"
            path.write_text(textwrap.dedent(source).strip() + "\n", encoding="utf-8")
            r = subprocess.run(
                [*COMMAND, str(path)], cwd=ROOT, capture_output=True, timeout=15,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        return r.returncode, r.stdout.decode("utf-8").replace("\r\n", "\n"), r.stderr.decode("utf-8")

    def test_success_cases(self):
        for name, source, expected in SUCCESS:
            with self.subTest(case=name):
                code, out, err = self.run_lig(source)
                self.assertEqual(code, 0, err)
                self.assertEqual(err, "")
                self.assertEqual(out, expected)

    def test_error_cases(self):
        for name, source, expected in ERRORS:
            with self.subTest(case=name):
                code, out, err = self.run_lig(source)
                self.assertEqual(code, 1, err)
                self.assertRegex(err, r"^Error: .+ \(line \d+\)\n$")
                self.assertNotIn("Traceback", err)
                if expected is not None:
                    self.assertEqual(out, expected)


if __name__ == "__main__":
    unittest.main()
