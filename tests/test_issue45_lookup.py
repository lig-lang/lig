"""Issue #45 の1・5・6・7：定義を探す順番、演算子の後の ( )、演算子の名前への =、
外の名前に書くときの outer（メモ化を含む）。"""

import unittest

from support import LigTestCase, run_until_error
from test_import import ImportTestCase


class ExactDefinitionFirstTest(LigTestCase):
    def test_issue_example(self):
        src = (
            "function suffix(dec) as (n)\n"
            '    return "th"\n'
            'suffix(1) = "st"\n'
            "print(suffix(1))\n"
            "print(suffix(2))\n"
        )
        self.assertOutput(src, "st\nth\n")

    def test_order_written_does_not_matter(self):
        before = 'suffix(1) = "st"\nfunction suffix(dec) as (n)\n    return "th"\nprint(suffix(1))'
        after = 'function suffix(dec) as (n)\n    return "th"\nsuffix(1) = "st"\nprint(suffix(1))'
        self.assertOutput(before, "st\n")
        self.assertOutput(after, "st\n")

    def test_set_definitions_keep_their_order(self):
        src = (
            "function f(dec) as (n)\n    return 1\n"
            "function f(dec) as (n)\n    return 2\n"
            "print(tostr(f(5)))\n"
        )
        self.assertOutput(src, "1\n")

    def test_operators_try_one_value_definitions_first(self):
        src = (
            "operator (dec) dot (dec) as (a, b)\n    return a - b\n"
            "3 dot 2 = 99\n"
            "print(tostr(3 dot 2))\nprint(tostr(5 dot 2))\n"
        )
        self.assertOutput(src, "99\n3\n")

    def test_postfix_one_value_after_operator(self):
        src = "operator (dec) ! as (n)\n    return n * (n - 1) !\n0 ! = 1\nprint(tostr(5 !))\n"
        self.assertOutput(src, "120\n")

    def test_named_arguments_skip_one_value_definitions(self):
        src = (
            "f(1) = 100\nfunction f(dec) as (n)\n    return n\n"
            'print(tostr(f(1)))\nprint(tostr(f("n": 1)))\n'
        )
        self.assertOutput(src, "100\n1\n")


class MemoizationTest(LigTestCase):
    # outer 関数名(値) = 式 で外の関数に1つの値だけの定義を足す（#45 の7）
    def test_issue_example(self):
        src = (
            "function fib(dec) as (n)\n"
            "    if n < 2\n"
            "        return n\n"
            "    answer = fib(n - 1) + fib(n - 2)\n"
            "    outer fib(n) = answer\n"
            "    return answer\n"
            "print(tostr(fib(80)))\n"
        )
        # 覚えた答えを使うので、fib(80) がすぐに終わる（覚えなければ終わらない）
        self.assertOutput(src, "23416728348467685\n")

    def test_definition_is_added_to_outer_function(self):
        src = (
            "function g(dec) as (m)\n    return 0\n"
            "function f(dec) as (n)\n    outer g(n) = 5\n    return g(n)\n"
            "print(tostr(g(1)))\nprint(tostr(f(1)))\nprint(tostr(g(1)))\nprint(tostr(g(2)))\n"
        )
        self.assertOutput(src, "0\n5\n5\n0\n")

    def test_without_outer_outer_function_is_error(self):
        src = "fib(0) = 0\nfunction fib(dec) as (n)\n    fib(n) = 1\n    return 1\n"
        out, err = run_until_error(src)
        self.assertIn("outer fib(", str(err))

    def test_without_outer_new_name_is_local(self):
        # 外にない名前の1つの値だけの定義は、その関数の中だけ（呼び出しが終わると消える）
        src = "function f(dec) as (n)\n    h(1) = 9\n    return h(n)\nprint(tostr(f(1)))\nprint(tostr(h))\n"
        self.assertOutput(src, "9\nh\n")

    def test_local_function_keeps_local_definitions(self):
        src = (
            "function f(dec) as (n)\n"
            "    function h(dec) as (m)\n        return m\n"
            "    h(1) = 9\n"
            "    return h(n)\n"
            "print(tostr(f(1)))\nprint(tostr(f(2)))\n"
        )
        self.assertOutput(src, "9\n2\n")

    def test_no_outer_function_is_error(self):
        self.assertLigError("function f()\n    outer h(1) = 2\n    return 0")


class ImportedFunctionTest(ImportTestCase):
    def test_cannot_add_to_imported_function_with_outer(self):
        files = {
            "lib.lig": "export function f(dec) as (x)\n    return 3\n",
            "main.lig": "import lib.lig\nfunction g()\n    outer f(1) = 2\n    return 0\n",
        }
        message, line, _ = self.error(files)
        self.assertIn("imported function", message)
        self.assertEqual(line, 3)

    def test_cannot_define_imported_variable_with_outer(self):
        files = {
            "lib.lig": "export size = 1\n",
            "main.lig": "import lib.lig\nfunction g()\n    outer size = 2\n",
        }
        message, line, _ = self.error(files)
        self.assertIn("read-only", message)
        self.assertEqual(line, 3)

    def test_imported_one_value_definition_is_tried_first(self):
        files = {
            "lib.lig": "export function f(dec) as (x)\n    return 3\nf(1) = 100\n",
            "main.lig": "import lib.lig\nprint(tostr(f(1)))\nprint(tostr(f(2)))\n",
        }
        self.assertRuns(files, "100\n3\n")

    def test_own_set_definition_comes_after_imported_one_value_definition(self):
        # 1つの値だけの定義（読み込んだものも）を、集合で受ける定義より先に探す
        files = {
            "lib.lig": "export function f(dec) as (x)\n    return 3\nf(1) = 100\n",
            "main.lig": "import lib.lig\nfunction f(dec) as (y)\n    return 7\nprint(tostr(f(1)))\nprint(tostr(f(2)))\n",
        }
        self.assertRuns(files, "100\n7\n")


class OuterVariableTest(LigTestCase):
    def test_issue_example(self):
        src = (
            "tries = 0\n"
            "function playround()\n"
            "    outer tries = tries + 1\n"
            "playround()\nplayround()\n"
            "print(tostr(tries))\n"
        )
        self.assertOutput(src, "2\n")

    def test_writing_outer_name_without_outer_is_error_before_running(self):
        src = 'print("a")\ntries = 0\nfunction f()\n    tries = tries + 1\n'
        out, err = run_until_error(src)
        self.assertEqual(out, "")
        self.assertIn("outer tries", str(err))
        self.assertEqual(err.line, 4)

    def test_outer_variable_assigned_later_is_still_outer(self):
        self.assertLigError("function f()\n    x = 1\n    return x\nx = 2")
        src = "function f()\n    outer x = 1\nx = 2\nf()\nprint(tostr(x))"
        self.assertOutput(src, "1\n")

    def test_outer_name_is_not_a_local_variable(self):
        # outer を付けた名前を読むと、外の名前の値になる
        src = (
            "count_ = 0\n"
            "function f()\n"
            "    outer count_ = count_ + 1\n"
            "    return count_\n"
            "print(tostr(f()))\nprint(tostr(f()))\n"
        )
        self.assertOutput(src, "1\n2\n")

    def test_outer_inside_if_and_while(self):
        src = (
            "x = 0\n"
            "function f()\n"
            "    while x < 3\n"
            "        outer x = x + 1\n"
            "    if true\n"
            "        outer x = x * 10\n"
            "f()\nprint(tostr(x))\n"
        )
        self.assertOutput(src, "30\n")

    def test_operator_and_comparison_bodies(self):
        self.assertLigError("n = 0\noperator bump (dec) as (x)\n    n = x\n    return x")
        src = (
            "total = 100\n"
            "operator bump (dec) as (n)\n    outer total = total + n\n    return total\n"
            "comparison (vec) lt (vec) as (a, b)\n    outer total = total + 1\n    return true\n"
            "x = bump 5\ny = [1] lt [2]\nprint(tostr(total))\n"
        )
        self.assertOutput(src, "106\n")

    def test_nested_function_writes_enclosing_function_with_outer(self):
        src = (
            "function f()\n    y = 1\n"
            "    function g()\n        outer y = y + 1\n"
            "    g()\n    g()\n"
            "    return y\n"
            "print(tostr(f()))\nprint(tostr(f()))\n"
        )
        self.assertOutput(src, "3\n3\n")

    def test_nested_function_without_outer_is_error(self):
        self.assertLigError("function f()\n    y = 1\n    function g()\n        y = 2\n    return y")

    def test_outer_defines_the_nearest_outer_name(self):
        # 関数 f の中の y と最上位の y があるとき、g の outer y は f の y を定め直す
        src = (
            "y = 100\n"
            "function f()\n"
            "    function g()\n        outer y = y + 1\n"
            "    g()\n"
            "    return y\n"
            "print(tostr(f()))\nprint(tostr(y))\n"
        )
        self.assertOutput(src, "101\n101\n")

    def test_nested_function_can_read_enclosing_function(self):
        src = (
            "function f()\n    y = 1\n"
            "    function g()\n        return y + 1\n"
            "    return g()\n"
            "print(tostr(f()))\n"
        )
        self.assertOutput(src, "2\n")

    def test_new_names_inside_function_are_fine(self):
        src = "function f(dec) as (n)\n    total = n\n    total = total + 1\n    return total\nprint(tostr(f(1)))"
        self.assertOutput(src, "2\n")

    def test_outer_for_variable_is_not_outer(self):
        # 外の for の変数は「外の変数」に数えない（仕様 5、#28）
        src = (
            "function f(dec) as (a)\n    n = a + 1\n    return n\n"
            "for n in [1, 2]\n    print(tostr(f(n)))\n"
        )
        self.assertOutput(src, "2\n3\n")


class OuterErrorTest(LigTestCase):
    # #45 の7：Error になる4つの場合と、outer が構文の語であること
    def test_name_that_is_not_outside(self):
        out, err = run_until_error('print("a")\nfunction f()\n    outer y = 2\n')
        self.assertEqual(out, "")
        self.assertIn("no outer variable 'y'", str(err))

    def test_top_level(self):
        out, err = run_until_error("x = 1\nouter x = 2")
        self.assertIn("only inside a function", str(err))

    def test_outer_for_variable(self):
        src = 'for i in [1]\n    print("a")\nfunction f()\n    outer i = 2\n'
        out, err = run_until_error(src)
        self.assertIn("for variable", str(err))

    def test_enclosing_function_for_variable(self):
        self.assertLigError("function f()\n    for i in [1]\n        function_ = 1\n    function g()\n        outer i = 2\n    return 0")

    def test_function_name(self):
        self.assertLigError("function g()\n    return 1\nfunction f()\n    outer g = 2")

    def test_outer_is_a_keyword(self):
        for src in (
            "outer = 1",
            "function f()\n    outer = 1",
            "function outer()\n    return 1",
            "x = [outer]",
            'for outer in [1]\n    print("a")',
            "function f(dec) as (outer)\n    return 1",
        ):
            with self.subTest(src=src):
                self.assertLigError(src)
        out, err = run_until_error("outer = 1")
        self.assertIn("keyword", str(err))

    def test_only_name_or_one_value_definition(self):
        for src in (
            'function f()\n    outer print("a")',
            "function f()\n    outer if true",
            "operator (dec) ! as (n)\n    return n\nfunction f()\n    outer 0 ! = 1",
            "a = [1]\nfunction f()\n    outer a[0] = 2",
        ):
            with self.subTest(src=src):
                self.assertLigError(src)


class OperatorNameTest(LigTestCase):
    def test_prefix_operator_takes_parenthesized_operand(self):
        src = "operator neg (dec) as (x)\n    return 0 - x\nprint(tostr(neg (1 + 2)))"
        self.assertOutput(src, "-3\n")

    def test_assigning_operator_name_says_it_cannot_be_a_variable(self):
        src = "operator (vec) where (vec) as (a, b)\n    return a\nwhere = 1"
        out, err = run_until_error(src)
        self.assertIn("'where' is an operator and cannot be a variable", str(err))

    def test_assigning_operator_name_inside_function(self):
        src = (
            "operator (vec) where (vec) as (a, b)\n    return a\n"
            "function f()\n    where = 1\n    return where"
        )
        out, err = run_until_error(src)
        self.assertIn("cannot be a variable", str(err))


if __name__ == "__main__":
    unittest.main()
