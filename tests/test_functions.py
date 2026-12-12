"""仕様 5：関数と、#19 の 1（関数の中と外の範囲）。Issue #21 の B の判断は tests/test_issue21_b.py で固定する。"""

import unittest

from support import LigTestCase, run_until_error


class DefinitionTest(LigTestCase):
    def test_function_and_return(self):
        src = "function add(num, num) as (x, y)\n    return x + y\nprint(tostr(add(2, 3)))"
        self.assertOutput(src, "5\n")

    def test_str_argument(self):
        src = 'function greet(str) as (name)\n    return "hi " + name\nprint(greet("lig"))'
        self.assertOutput(src, "hi lig\n")

    def test_one_value_definition(self):
        src = (
            "fact(0) = 1\n"
            "function fact(num) as (n)\n"
            "    return n * fact(n - 1)\n"
            "print(tostr(fact(5)))\n"
        )
        self.assertOutput(src, "120\n")

    def test_one_value_definition_computes_right_side_at_once(self):
        src = "x = 2\nf(1) = x * 10\nx = 3\nprint(tostr(f(1)))"
        self.assertOutput(src, "20\n")

    def test_one_value_definition_matches_by_equality(self):
        # 整数と実数も == で比べるので、f(1) の定義は f(1.0) にも使う（#58 の判断）
        src = (
            'f(1) = "one"\n'
            "function f(num) as (n)\n"
            '    return "other"\n'
            "print(f(1))\n"
            "print(f(1.0))\n"
            "print(f(1.5))\n"
        )
        self.assertOutput(src, "one\none\nother\n")

    def test_outer_memo_is_shared_by_integer_and_real(self):
        # outer f(v) で足した定義も == で選ぶ。先に呼んだほうの結果が返る（#58 の判断）
        src = (
            "function f(num) as (n)\n"
            "    answer = n * 2\n"
            "    outer f(n) = answer\n"
            "    return answer\n"
            "print(tostr(f(2)))\n"
            "print(tostr(f(2.0)))\n"
            "print(tostr(f(3.0)))\n"
            "print(tostr(f(3)))\n"
        )
        self.assertOutput(src, "4\n4\n6.0\n6.0\n")

    def test_overloads_by_set_first_match(self):
        src = (
            'function show(num) as (x)\n    return "num"\n'
            'function show(str) as (x)\n    return "str"\n'
            'function show(vec) as (x)\n    return "vec"\n'
            'print(show(1))\nprint(show("a"))\nprint(show([1]))\n'
        )
        self.assertOutput(src, "num\nstr\nvec\n")

    def test_earlier_definition_wins(self):
        src = (
            "f(1) = 100\n"
            "function f(num) as (n)\n    return n\n"
            "print(tostr(f(1)))\nprint(tostr(f(2)))\n"
        )
        self.assertOutput(src, "100\n2\n")

    def test_bool_func_sym_sets(self):
        src = (
            'function kind(bool) as (x)\n    return "bool"\n'
            'function kind(func) as (x)\n    return "func"\n'
            'function kind(sym) as (x)\n    return "sym"\n'
            "print(kind(true))\nprint(kind(print))\nprint(kind(apple))\n"
        )
        self.assertOutput(src, "bool\nfunc\nsym\n")


class CallTest(LigTestCase):
    AREA = "function area(num, num) as (w, h)\n    return w * h\n"

    def test_call_is_func_times_vec(self):
        self.assertOutput(self.AREA + "print(tostr(area * [3, 2] == area(3, 2)))", "true\n")

    def test_named_arguments(self):
        self.assertOutput(self.AREA + 'print(tostr(area("h": 2, "w": 3)))', "6\n")
        self.assertOutput(self.AREA + 'print(tostr(area(3, "h": 4)))', "12\n")

    def test_positional_after_named_is_error(self):
        self.assertLigError(self.AREA + 'x = area("w": 3, 4)')

    def test_named_argument_to_one_value_definition_is_error(self):
        self.assertLigError('f(0) = 1\nx = f("n": 0)')

    def test_function_is_a_value(self):
        self.assertOutput(self.AREA + "g = area\nprint(tostr(g(2, 5)))", "10\n")
        self.assertOutput(self.AREA + "print(tostr([area][0](2, 2)))", "4\n")

    def test_tostr_of_function_is_error(self):
        self.assertLigError(self.AREA + "print(tostr(area))")
        self.assertOutput(self.AREA + "print(tostr(cantostr(area)))", "false\n")


class ReturnTest(LigTestCase):
    def test_multiple_values_as_vector(self):
        src = "function swap(num, num) as (a, b)\n    return [b, a]\nprint(tostr(swap(1, 2)))"
        self.assertOutput(src, "[2, 1]\n")

    def test_no_return_returns_nothing(self):
        src = 'function hello()\n    print("hello")\nhello()'
        self.assertOutput(src, "hello\n")

    def test_using_nothing_is_error(self):
        out, err = run_until_error('function hello()\n    print("hello")\nx = hello()')
        self.assertEqual(out, "hello\n")
        self.assertEqual(err.line, 3)

    def test_return_leaves_loops(self):
        src = (
            "function first_even(vec) as (v)\n"
            "    for x in v\n"
            "        if x % 2 == 0\n"
            "            return x\n"
            "    return -1\n"
            "print(tostr(first_even([1, 3, 4, 6])))\n"
            "print(tostr(first_even([1])))\n"
        )
        self.assertOutput(src, "4\n-1\n")


class ScopeTest(LigTestCase):
    def test_inner_names_are_not_visible_outside(self):
        # #19 の 1 の例：x は関数の中では変数、外では記号
        src = (
            "function f(num) as (n)\n"
            "    x = n\n"
            "    return x\n"
            "\n"
            "p = [x]\n"
            "print(tostr(p))\n"
            "print(tostr(f(5)))\n"
            "print(tostr(x))\n"
        )
        self.assertOutput(src, "[x]\n5\nx\n")

    def test_outer_variable_is_visible(self):
        src = (
            "total = 10\n"
            "function add(num) as (n)\n"
            "    return total + n\n"
            "print(tostr(add(5)))\n"
        )
        self.assertOutput(src, "15\n")

    def test_outer_variable_needs_outer_to_write(self):
        # 外の名前に outer なしで書くと実行前の Error（#45 の7）
        src = (
            'print("a")\n'
            "total = 0\n"
            "function add(num) as (n)\n"
            "    total = total + n\n"
        )
        out, err = run_until_error(src)
        self.assertEqual(out, "")
        self.assertIn("outer total", str(err))

    def test_outer_variable_is_written_with_outer(self):
        src = (
            "total = 0\n"
            "function add(num) as (n)\n"
            "    outer total = total + n\n"
            "add(5)\nadd(6)\n"
            "print(tostr(total))\n"
        )
        self.assertOutput(src, "11\n")

    def test_outer_means_where_the_function_is_written(self):
        # g の中の y は、g を書いた場所（最上位）の外側から探す。呼んだ f の中の y ではない。
        src = (
            "function g()\n"
            "    return y\n"
            "function f()\n"
            "    y = 1\n"
            "    return g()\n"
            "print(tostr(f()))\n"
        )
        self.assertOutput(src, "y\n")

    def test_each_call_has_its_own_variables(self):
        src = (
            "function count_down(num) as (n)\n"
            "    m = n\n"
            "    if m > 0\n"
            "        count_down(m - 1)\n"
            "    print(tostr(m))\n"
            "count_down(2)\n"
        )
        self.assertOutput(src, "0\n1\n2\n")

    def test_function_name_cannot_be_variable(self):
        self.assertLigError("function f()\n    return 1\nf = 2")

    def test_recursion(self):
        src = (
            "function depth(num) as (n)\n"
            "    if n == 0\n"
            "        return 0\n"
            "    return 1 + depth(n - 1)\n"
            "print(tostr(depth(1000)))\n"
        )
        self.assertOutput(src, "1000\n")


class SpecExampleTest(LigTestCase):
    def test_fact_from_example(self):
        src = (
            "fact(0) = 1\n"
            "function fact(num) as (n)\n"
            "    return n * fact(n - 1)\n"
            "print(tostr(fact(5)))\n"
        )
        self.assertOutput(src, "120\n")


if __name__ == "__main__":
    unittest.main()
