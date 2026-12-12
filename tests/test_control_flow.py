"""仕様 7：制御構文。Issue #21 の A の判断は tests/test_issue21_a.py で固定する。"""

import unittest

from support import LigTestCase, run_until_error


class IfTest(LigTestCase):
    def test_if_elif_else(self):
        src = (
            "for n in [1, 2, 3]\n"
            "    if n == 1\n"
            '        print("one")\n'
            "    elif n == 2\n"
            '        print("two")\n'
            "    else\n"
            '        print("other")\n'
        )
        self.assertOutput(src, "one\ntwo\nother\n")

    def test_if_without_else(self):
        self.assertOutput('if 1 == 2\n    print("no")\nprint("end")', "end\n")

    def test_first_true_branch_only(self):
        src = 'if true\n    print("a")\nelif true\n    print("b")\nelse\n    print("c")'
        self.assertOutput(src, "a\n")

    def test_nested_blocks(self):
        src = (
            "x = 5\n"
            "if x > 0\n"
            "    if x > 3\n"
            '        print("big")\n'
            "    else\n"
            '        print("small")\n'
            '    print("positive")\n'
            'print("done")\n'
        )
        self.assertOutput(src, "big\npositive\ndone\n")

    def test_tab_indentation(self):
        self.assertOutput('if true\n\tprint("a")\n\tprint("b")', "a\nb\n")


class ConditionTest(LigTestCase):
    def test_zero_and_one_are_conditions(self):
        self.assertOutput('if 1\n    print("a")\nif 0\n    print("b")', "a\n")

    def test_other_values_are_error(self):
        for cond in ["2", "-1", "0.5", '"true"', "[]", "[1]", "foo", "print"]:
            with self.subTest(cond=cond):
                self.assertLigError(f'if {cond}\n    print("a")')
                self.assertLigError(f'while {cond}\n    print("a")')

    def test_condition_error_has_line(self):
        out, err = run_until_error('print("a")\nif 2\n    print("b")')
        self.assertEqual(out, "a\n")
        self.assertEqual(err.line, 2)


class WhileTest(LigTestCase):
    def test_while(self):
        src = "i = 0\nwhile i < 3\n    print(tostr(i))\n    i = i + 1"
        self.assertOutput(src, "0\n1\n2\n")

    def test_while_false_runs_zero_times(self):
        self.assertOutput('while false\n    print("a")\nprint("b")', "b\n")

    def test_break_and_next(self):
        src = (
            "i = 0\n"
            "while true\n"
            "    i = i + 1\n"
            "    if i % 2 == 0\n"
            "        next\n"
            "    if i > 7\n"
            "        break\n"
            "    print(tostr(i))\n"
        )
        self.assertOutput(src, "1\n3\n5\n7\n")


class ForTest(LigTestCase):
    def test_for_vec(self):
        self.assertOutput("for x in [5, 2, 9]\n    print(tostr(x))", "5\n2\n9\n")

    def test_for_str(self):
        # for c in s で1文字ずつたどる（仕様 3）
        self.assertOutput('for c in "日本"\n    print(c)', "日\n本\n")

    def test_for_range(self):
        self.assertOutput("total = 0\nfor i in [1 .. 100]\n    total = total + i\nprint(tostr(total))", "5050\n")

    def test_for_empty(self):
        self.assertOutput('for x in []\n    print("a")\nprint("b")', "b\n")

    def test_for_named(self):
        src = 'point = ["x": 3, "y": 4]\nfor k:v in point\n    print(tostr(k) + " " + tostr(v))'
        self.assertOutput(src, "x 3\ny 4\n")

    def test_break_and_next_in_for(self):
        src = (
            "for n in [1 .. 10]\n"
            "    if n == 2\n"
            "        next\n"
            "    if n == 5\n"
            "        break\n"
            "    print(tostr(n))\n"
        )
        self.assertOutput(src, "1\n3\n4\n")

    def test_break_leaves_innermost_loop_only(self):
        src = (
            "for a in [1, 2]\n"
            "    for b in [1, 2, 3]\n"
            "        if b == 2\n"
            "            break\n"
            "        print(tostr(a) + tostr(b))\n"
        )
        self.assertOutput(src, "11\n21\n")

    def test_for_variable_unusable_after_loop(self):
        out, err = run_until_error('for x in [1]\n    print("in")\nprint(tostr(x))')
        self.assertEqual(out, "in\n")
        self.assertEqual(err.line, 3)

    def test_for_needs_vec_or_str(self):
        self.assertLigError("for x in 5\n    print(tostr(x))")
        self.assertLigError("for x in true\n    print(tostr(x))")


class SpecExampleTest(LigTestCase):
    """仕様 12 の例のうち、関数と演算子を使わない部分。"""

    def test_students(self):
        src = (
            "students = [\n"
            '    ["name": "Tanaka", "score": 80],\n'
            '    ["name": "Sato", "score": 92],\n'
            "]\n"
            'students = append(students, ["name": "Suzuki", "score": 74])\n'
            "\n"
            "for s in students\n"
            '    print(s["name"] + ": " + tostr(s["score"]))\n'
        )
        self.assertOutput(src, "Tanaka: 80\nSato: 92\nSuzuki: 74\n")

    def test_fizzbuzz(self):
        src = (
            "for n in [1 .. 15]\n"
            "    if n % 15 == 0\n"
            '        print("FizzBuzz")\n'
            "    elif n % 3 == 0\n"
            '        print("Fizz")\n'
            "    elif n % 5 == 0\n"
            '        print("Buzz")\n'
            "    else\n"
            "        print(tostr(n))\n"
        )
        expected = "1 2 Fizz 4 Buzz Fizz 7 8 Fizz Buzz 11 Fizz 13 14 FizzBuzz".split()
        self.assertOutput(src, "\n".join(expected) + "\n")


class SyntaxTest(LigTestCase):
    def test_elif_else_without_if(self):
        self.assertLigError('elif true\n    print("a")')
        self.assertLigError('else\n    print("a")')

    def test_inconsistent_dedent(self):
        self.assertLigError('if true\n        print("a")\n    print("b")')

    def test_unexpected_indent(self):
        self.assertLigError('print("a")\n    print("b")')


if __name__ == "__main__":
    unittest.main()
