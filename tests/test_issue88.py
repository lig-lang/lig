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


class ImportedOverlapTest(unittest.TestCase):
    """読み込んだ変数との重なりは、行の代わりにファイルを示す（#93 のレビュー）。"""

    def check(self, main, line):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "config.lig"), "w", encoding="utf-8") as f:
                f.write("export size = 10\n")
            path = os.path.join(d, "main.lig")
            with open(path, "w", encoding="utf-8") as f:
                f.write(main)
            try:
                run_source(main, path=path)
            except LigError as e:
                message = str(e)
            else:
                raise AssertionError("no error")
        self.assertTrue(message.endswith(f"(variable of config.lig) (line {line})"), message)

    def test_argument_name(self):
        self.check("import config.lig\nfunction f(num) as (size)\n    return size\n", 2)

    def test_for_variable(self):
        self.check("import config.lig\nfunction f()\n    for size in []\n        print(1)\n", 3)

    def test_inner_function(self):
        self.check(
            "import config.lig\nfunction f()\n    function size()\n        return 1\n"
            "    return 1\n", 3)


if __name__ == "__main__":
    unittest.main()
