"""Issue #21 の B（関数）の判断と、#23 のレビューで見つかった名前の衝突を固定するテスト。"""

import unittest

from support import LigTestCase, run_until_error


class B1DefinitionTimeTest(LigTestCase):
    def test_call_before_definition_is_error(self):
        out, err = run_until_error('print("a")\nprint(tostr(f()))\nfunction f()\n    return 1')
        self.assertEqual(out, "a\n")
        self.assertEqual(err.line, 2)
        self.assertIn("not defined yet", str(err))

    def test_mutual_recursion_after_both_defined(self):
        src = (
            "function is_even(dec) as (n)\n"
            "    if n == 0\n        return true\n"
            "    return is_odd(n - 1)\n"
            "function is_odd(dec) as (n)\n"
            "    if n == 0\n        return false\n"
            "    return is_even(n - 1)\n"
            "print(tostr(is_even(10)))\n"
        )
        self.assertOutput(src, "true\n")


class B2DefinitionPlaceTest(LigTestCase):
    def test_inside_control_blocks_is_error(self):
        for header in ["if true", "while false", "for x in [1]"]:
            with self.subTest(header=header):
                out, err = run_until_error(f'print("a")\n{header}\n    function f()\n        return 1')
                self.assertEqual(out, "")
                out, err = run_until_error(f'print("a")\n{header}\n    f(0) = 1')
                self.assertEqual(out, "")

    def test_nested_function_is_visible_only_inside(self):
        src = (
            "function outer(dec) as (n)\n"
            "    function inner()\n"
            "        return n * 2\n"
            "    return inner()\n"
            "print(tostr(outer(21)))\n"
            "print(tostr(inner))\n"
        )
        self.assertOutput(src, "42\ninner\n")


class B3ArgumentNameTest(LigTestCase):
    def test_same_as_outer_variable_is_error_before_running(self):
        out, err = run_until_error('print("a")\nn = 5\nfunction f(dec) as (n)\n    return n')
        self.assertEqual(out, "")

    def test_builtin_names_cannot_be_argument_names(self):
        # #23 のレビュー：as (true) が通り、引数の値が無視されていた。
        for name in ["true", "count", "print", "dec", "put", "in"]:
            with self.subTest(name=name):
                out, err = run_until_error(f'print("a")\nfunction f(dec) as ({name})\n    return 1')
                self.assertEqual(out, "")

    def test_function_names_cannot_be_argument_names(self):
        self.assertLigError("function f(dec) as (f)\n    return 1")
        self.assertLigError("function g()\n    return 1\nfunction f(dec) as (g)\n    return 1")


class NameCollisionTest(LigTestCase):
    """#23 のレビュー：関数の名前を for の変数で隠せていた（仕様 2 の名前の順番に反する）。"""

    def test_outer_function_as_for_variable_is_error(self):
        src = (
            'print("a")\n'
            "function g(dec) as (n)\n    return n\n"
            "function f(dec) as (v)\n    for g in [1]\n        print(tostr(g))\n"
            "f(1)\n"
        )
        out, err = run_until_error(src)
        self.assertEqual(out, "")

    def test_same_scope_function_as_for_variable_is_error(self):
        self.assertLigError('function g()\n    return 1\nfor g in [1]\n    print("x")')
        self.assertLigError('function f()\n    function h()\n        return 1\n    for h in [1]\n        print("x")')

    def test_function_and_variable_names_are_separate(self):
        self.assertLigError("function f()\n    return 1\nf = 2")
        self.assertLigError("f = 2\nfunction f()\n    return 1")
        self.assertLigError("function g()\n    return 1\nfunction f()\n    g = 2")

    def test_builtin_names_cannot_be_functions(self):
        self.assertLigError("function print(str) as (s)\n    return 1")
        self.assertLigError("count(1) = 5")


class B4AsTest(LigTestCase):
    def test_no_arguments(self):
        self.assertOutput('function hello()\n    print("hi")\nhello()', "hi\n")
        self.assertOutput('function hello() as ()\n    print("hi")\nhello()', "hi\n")

    def test_errors(self):
        self.assertLigError("function f(dec)\n    return 1")
        self.assertLigError("function f(dec, str) as (a)\n    return 1")
        self.assertLigError("function f(dec) as (a, b)\n    return 1")
        self.assertLigError("function f(dec, dec) as (a, a)\n    return 1")
        self.assertLigError("function f(number) as (a)\n    return 1")


class B5ReturnTest(LigTestCase):
    def test_comma_return_is_error(self):
        self.assertLigError("function f()\n    return 1, 2")

    def test_bare_return_returns_nothing(self):
        src = 'function f()\n    print("a")\n    return\n    print("b")\nf()'
        self.assertOutput(src, "a\n")
        self.assertLigError("function f()\n    return\nx = f()")

    def test_return_outside_function_is_error_before_running(self):
        out, err = run_until_error('print("a")\nreturn 1')
        self.assertEqual(out, "")
        out, err = run_until_error('print("a")\nfor x in [1]\n    return')
        self.assertEqual(out, "")

    def test_result_may_be_ignored(self):
        self.assertOutput('function f()\n    print("a")\n    return 1\nf()', "a\n")

    def test_no_multiple_assignment(self):
        self.assertLigError("function f()\n    return [1, 2]\nx, y = f()")

    def test_break_in_function_does_not_leave_callers_loop(self):
        self.assertLigError("for i in [1]\n    function f()\n        break")
        self.assertLigError("function f()\n    break\nfor i in [1]\n    f()")


class B6OneValueDefinitionTest(LigTestCase):
    def test_arguments_computed_at_definition(self):
        src = "k = 2\nf(k + 1) = 10\nk = 100\nprint(tostr(f(3)))"
        self.assertOutput(src, "10\n")

    def test_matching_by_equality(self):
        src = (
            'f(0) = "zero"\nf("a", [1]) = "pair"\nf() = "none"\n'
            'print(f(0))\nprint(f(-0))\nprint(f("a", [1]))\nprint(f())\n'
        )
        self.assertOutput(src, "zero\nzero\npair\nnone\n")

    def test_no_match_is_error(self):
        self.assertLigError("f(0) = 1\nx = f(1)")
        self.assertLigError("f(0) = 1\nx = f(0, 0)")

    def test_named_argument_on_left_is_error(self):
        self.assertLigError('f("x": 1) = 2')


class B7FunctionValueTest(LigTestCase):
    def test_new_definitions_are_seen_through_value(self):
        src = (
            "function f(dec) as (n)\n    return 1\n"
            "g = f\n"
            "function f(str) as (s)\n    return 2\n"
            'print(tostr(g("a")))\n'
        )
        self.assertOutput(src, "2\n")

    def test_equality(self):
        src = (
            "function f()\n    return 1\n"
            "function h()\n    return 1\n"
            "g = f\n"
            "print(tostr([g == f, h == f, f == print, print == print]))\n"
        )
        self.assertOutput(src, "[true, false, false, true]\n")


class B8NoMatchTest(LigTestCase):
    def test_errors(self):
        area = "function area(dec, dec) as (w, h)\n    return w * h\n"
        for call in ['area("a", 1)', "area(1)", "area(1, 2, 3)", 'area("w": 1, "x": 2)', 'area(1, "w": 2)']:
            with self.subTest(call=call):
                self.assertLigError(area + f"x = {call}")


class B9RecursionDepthTest(LigTestCase):
    def test_at_least_ten_thousand(self):
        src = (
            "function depth(dec) as (n)\n"
            "    if n == 0\n"
            "        return 0\n"
            "    return 1 + depth(n - 1)\n"
            "print(tostr(depth(10000)))\n"
        )
        self.assertOutput(src, "10000\n")

    def test_beyond_limit_is_error_with_line(self):
        out, err = run_until_error('print("a")\nfunction f(dec) as (n)\n    return f(n + 1)\nx = f(0)')
        self.assertEqual(out, "a\n")
        self.assertIsNotNone(err.line)
        self.assertIn("nested too deeply", str(err))


if __name__ == "__main__":
    unittest.main()
