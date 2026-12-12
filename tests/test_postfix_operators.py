"""仕様 6：後置きの演算子と、すべての読み方を試す決まり。仕様 12 の例。

#26 の O1・O8・O12 の判断は tests/test_issue26_postfix.py で固定する。
"""

import unittest

from support import LigTestCase, run_until_error

FACT = "0 ! = 1\noperator (num) ! as (n)\n    return n * (n - 1) !\n"
BOTH = (
    "operator (num) ! as (n)\n    return n * 10\n"
    "operator (num) ! (num) as (a, b)\n    return a + b\n"
)


class PostfixTest(LigTestCase):
    def test_postfix_with_one_value_definition(self):
        self.assertOutput(FACT + "print(tostr(5 !))", "120\n")

    def test_postfix_chain(self):
        self.assertOutput(FACT + "print(tostr(3 ! !))", "720\n")

    def test_postfix_is_strongest(self):
        # 強さ1：後置きは ^ や前置きより強い
        self.assertOutput(FACT + "print(tostr(2 ^ 3 !))", "64\n")
        self.assertOutput(FACT + "print(tostr(- 3 !))", "-6\n")
        self.assertOutput(FACT + "print(tostr(3 ! * 2))", "12\n")

    def test_postfix_inside_vector(self):
        self.assertOutput(FACT + "print(tostr([1 !, 4 !]))", "[1, 24]\n")


class AllReadingsTest(LigTestCase):
    """同じ記号が後置きにも中置きにもなれるときは、すべての読み方を試す。"""

    def test_single_reading_is_used(self):
        self.assertOutput(BOTH + "print(tostr(1 ! 2))", "3\n")  # 中置きだけが読める
        self.assertOutput(BOTH + "print(tostr(3 !))", "30\n")  # 後置きだけが読める
        self.assertOutput(BOTH + "print(tostr([1 !, 2 ! 3]))", "[10, 5]\n")
        self.assertOutput(BOTH + "print(tostr(1 ! 2 ! 3))", "6\n")

    def test_two_readings_need_parentheses(self):
        out, err = run_until_error('print("a")\n' + BOTH + "x = 1 ! - 2")
        self.assertEqual(out, "")  # 読む段階の Error なので、実行前に止まる
        self.assertIn("parentheses", str(err))

    def test_parentheses_choose_reading(self):
        self.assertOutput(BOTH + "print(tostr((1 !) - 2))", "8\n")


class SpecExampleTest(LigTestCase):
    """仕様 12 の例をそのまま動かす（#28 の判断で、例のままの for n が動く）。"""

    def test_whole_example(self):
        src = (
            "fact(0) = 1\n"
            "function fact(num) as (n)\n"
            "    return n * fact(n - 1)\n"
            "\n"
            "operator (vec) dot (vec) as (a, b)\n"
            "    total = 0\n"
            "    for i in [0 .. count(a) - 1]\n"
            "        total = total + a[i] * b[i]\n"
            "    return total\n"
            "\n"
            "students = [\n"
            '    ["name": "Tanaka", "score": 80],\n'
            '    ["name": "Sato", "score": 92],\n'
            "]\n"
            'students = append(students, ["name": "Suzuki", "score": 74])\n'
            "\n"
            "for s in students\n"
            '    print(s["name"] + ": " + tostr(s["score"]))\n'
            "\n"
            "for n in [1 .. 15]\n"
            "    if n % 15 == 0\n"
            '        print("FizzBuzz")\n'
            "    elif n % 3 == 0\n"
            '        print("Fizz")\n'
            "    elif n % 5 == 0\n"
            '        print("Buzz")\n'
            "    else\n"
            "        print(tostr(n))\n"
            "\n"
            "print(tostr(fact(5)))\n"
            "print(tostr([1, 2, 3] dot [4, 5, 6]))\n"
        )
        fizz = "1 2 Fizz 4 Buzz Fizz 7 8 Fizz Buzz 11 Fizz 13 14 FizzBuzz".split()
        expected = ["Tanaka: 80", "Sato: 92", "Suzuki: 74", *fizz, "120", "32"]
        self.assertOutput(src, "\n".join(expected) + "\n")


if __name__ == "__main__":
    unittest.main()
