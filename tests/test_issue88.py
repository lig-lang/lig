"""#88：名前の重なりの Error に、もう一方の行も書く（仕様 8）。"""

import unittest

from lig.errors import LigError
from lig.interpreter import run_source


def error_of(source):
    try:
        run_source(source)
    except LigError as e:
        return str(e)
    raise AssertionError("no error")


class OverlapLinesTest(unittest.TestCase):
    def check(self, source, line, other):
        message = error_of(source)
        self.assertTrue(message.endswith(f"{other} (line {line})"), message)

    def test_for_variable(self):
        self.check("for item in []\n    print(1)\nitem = 1\n", 1, "(assigned on line 3)")
        self.check("function item()\n    return 1\nfor item in []\n    print(1)\n", 3,
                   "(function defined on line 1)")
        self.check("for a in []\n    for a in []\n        print(1)\n", 2, "(for variable on line 1)")
        self.check("y = 1\nfunction f()\n    for y in []\n        print(1)\n", 3,
                   "(assigned on line 1)")
        self.check("function f(num) as (y)\n    for y in []\n        print(1)\n", 2,
                   "(argument name on line 1)")

    def test_function(self):
        self.check("x = 1\nfunction x()\n    return 1\n", 2, "(assigned on line 1)")
        self.check("function x()\n    return 1\nx = 2\n", 1, "(assigned on line 3)")
        self.check("function f(num) as (n)\n    function n()\n        return 1\n    return 1\n", 2,
                   "(argument name on line 1)")

    def test_assignment_and_arguments(self):
        self.check("function x()\n    return 1\nfunction f()\n    x = 2\n", 4,
                   "(function defined on line 1)")
        self.check("y = 1\nfunction f()\n    y = 2\n", 3, "(assigned on line 1)")
        self.check("function f(num) as (y)\n    function g()\n        y = 2\n    return 1\n", 3,
                   "(argument name on line 1)")
        self.check("y = 1\nfunction f(num) as (y)\n    return 1\n", 2, "(assigned on line 1)")
        self.check("function x()\n    return 1\nfunction f(num) as (x)\n    return 1\n", 3,
                   "(function defined on line 1)")

    def test_outer(self):
        self.check("for z in []\n    print(1)\nfunction f()\n    outer z = 1\n", 4,
                   "(for variable on line 1)")
        self.check("function z()\n    return 1\nfunction f()\n    outer z = 1\n", 4,
                   "(function defined on line 1)")
        self.check("function f(num) as (n)\n    return 1\nfunction g()\n    f(1) = 2\n", 4,
                   "(function defined on line 1)")

    def test_operators(self):
        op = "operator (num) dot (num) as (a, b)\n    return 1\n"
        self.check(op + "dot = 1\n", 3, "(operator defined on line 1)")
        self.check(op + "function dot()\n    return 1\n", 3, "(operator defined on line 1)")
        self.check(op + "for dot in []\n    print(1)\n", 3, "(operator defined on line 1)")
        self.check(
            "comparison (num) lt (num) as (a, b)\n    return true\n"
            "operator (num) lt (num) as (a, b)\n    return 1\n", 1, "(operator defined on line 3)")
        self.check(
            "operator (num) lt (num) as (a, b)\n    return 1\n"
            "comparison (num) lt (num) as (a, b)\n    return true\n", 1,
            "(comparison defined on line 3)")


if __name__ == "__main__":
    unittest.main()
