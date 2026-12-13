"""別のファイルの読み込み（仕様 11、#19 の 2）。

「#36」と書いたテストは、#36 の判断（仕様 11 章に反映）を確かめる。
"""

import io
import os
import tempfile
import unittest

from lig import LigError, run_source


class ImportTestCase(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = self._dir.name

    def tearDown(self):
        self._dir.cleanup()

    def write(self, files):
        for name, source in files.items():
            path = os.path.join(self.dir, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(source)

    def run_files(self, files, main="main.lig"):
        """files（名前 → ソース）を書き、main を実行して出力を返す。"""
        self.write(files)
        path = os.path.join(self.dir, main)
        with open(path, encoding="utf-8") as f:
            source = f.read()
        out = io.StringIO()
        run_source(source, stdout=out, path=path)
        return out.getvalue()

    def error(self, files, main="main.lig"):
        """Error で止まることを確かめ、(文, 行, ファイル) を返す。"""
        with self.assertRaises(LigError) as cm:
            self.run_files(files, main)
        e = cm.exception
        return e.message, e.line, e.file

    def assertRuns(self, files, expected):
        self.assertEqual(self.run_files(files), expected)


CONFIG = "export size = 10\n"


class ExportTest(ImportTestCase):
    def test_spec_example(self):
        shapes = (
            "export size = 10\n"
            "export function area(num, num) as (w, h)\n"
            "    return w * h\n"
            "export operator (vec) dot (vec) as (a, b)\n"
            "    total = 0\n"
            "    for i in [0 .. count(a) - 1]\n"
            "        total = total + a[i] * b[i]\n"
            "    return total\n"
            "localcount = 0       // only usable inside this file\n"
        )
        main = (
            "import shapes.lig\n"
            "print(tostr(size))\n"
            "print(tostr(area(2, 3)))\n"
            "print(tostr([1, 2, 3] dot [4, 5, 6]))\n"
            "print(tostr(localcount))\n"
        )
        self.assertRuns({"shapes.lig": shapes, "main.lig": main}, "10\n6\n32\nlocalcount\n")

    def test_names_without_export_are_not_visible(self):
        lib = (
            "hidden = 1\n"
            "function f() as ()\n"
            "    return 1\n"
            "export function g() as ()\n"
            "    return hidden + f()\n"
        )
        self.assertRuns(
            {"lib.lig": lib, "main.lig": "import lib.lig\nprint(tostr(hidden))\nprint(tostr(g()))\n"},
            "hidden\n2\n",
        )

    def test_calling_function_without_export(self):
        # 知らせの文は #36 M11
        lib = "function secret() as ()\n    return 1\n"
        msg, line, file = self.error({"lib.lig": lib, "main.lig": "import lib.lig\nsecret()\n"})
        self.assertEqual((msg, line, file), ("'secret' is not exported by lib.lig", 2, None))

    def test_operator_without_export_is_not_visible(self):
        lib = "operator (vec) dot (vec) as (a, b)\n    return 0\n"
        self.error({"lib.lig": lib, "main.lig": "import lib.lig\nx = [1] dot [2]\n"})

    def test_builtin_symbol_operator(self):
        lib = "export operator (vec) + (vec) as (a, b)\n    return [a ..., b ...]\n"
        self.assertRuns(
            {"lib.lig": lib, "main.lig": "import lib.lig\nprint(tostr([1] + [2]))\n"}, "[1, 2]\n"
        )
        hidden = "operator (vec) + (vec) as (a, b)\n    return [a ..., b ...]\n"
        self.error({"lib.lig": hidden, "main.lig": "import lib.lig\nprint(tostr([1] + [2]))\n"})

    def test_exported_comparison(self):
        lib = (
            "export comparison (vec) < (vec) as (a, b)\n"
            "    return count(a) < count(b)\n"
        )
        self.assertRuns(
            {"lib.lig": lib, "main.lig": "import lib.lig\nprint(tostr([1] < [1, 2]))\n"}, "true\n"
        )

    def test_imported_function_uses_its_own_file(self):
        # 読み込んだファイルの関数の中では、そのファイルの名前と演算子を使う（仕様 11）
        lib = (
            "operator (vec) + (vec) as (a, b)\n"
            "    return [a ..., b ...]\n"
            "base = [0]\n"
            "export function join2(vec) as (v)\n"
            "    return base + v\n"
        )
        self.assertRuns(
            {"lib.lig": lib, "main.lig": "import lib.lig\nbase = 5\nprint(tostr(join2([1])))\n"},
            "[0, 1]\n",
        )

    def test_one_value_definitions_go_with_export(self):
        # #36 M8
        lib = (
            "fact(0) = 1\n"
            "export function fact(num) as (n)\n"
            "    return n * fact(n - 1)\n"
            "[] dot [] = 0\n"
            "export operator (vec) dot (vec) as (a, b)\n"
            "    return 99\n"
        )
        self.assertRuns(
            {"lib.lig": lib, "main.lig": "import lib.lig\nprint(tostr(fact(5)))\nprint(tostr([] dot []))\n"},
            "120\n0\n",
        )

    def test_functions_as_values_across_files(self):
        lib = (
            "function inner(num) as (n)\n"
            "    return n + 100\n"
            "export function apply(func, num) as (f, x)\n"
            "    return f * [x]\n"
            "export function getinner() as ()\n"
            "    return inner\n"
        )
        main = (
            "import lib.lig\n"
            "function sq(num) as (n)\n"
            "    return n * n\n"
            "print(tostr(apply(sq, 7)))\n"
            "g = getinner()\n"
            "print(tostr(g(1)))\n"
        )
        self.assertRuns({"lib.lig": lib, "main.lig": main}, "49\n101\n")


class LookupOrderTest(ImportTestCase):
    def test_own_file_first_then_imports_in_order(self):
        a = "export function f(num) as (n)\n    return \"a\"\nexport function g() as ()\n    return \"a\"\n"
        b = "export function f(str) as (s)\n    return \"b\"\nexport function g() as ()\n    return \"b\"\n"
        main = (
            "import a.lig\nimport b.lig\n"
            "function f(vec) as (v)\n    return \"main\"\n"
            "print(f([]))\nprint(f(1))\nprint(f(\"x\"))\nprint(g())\n"
        )
        self.assertRuns({"a.lig": a, "b.lig": b, "main.lig": main}, "main\na\nb\na\n")

    def test_operators_own_file_first(self):
        lib = "export operator (vec) dot (vec) as (a, b)\n    return \"lib\"\n"
        main = (
            "import lib.lig\n"
            "operator (vec) dot (vec) as (a, b)\n    return \"main\"\n"
            "print([] dot [])\n"
        )
        self.assertRuns({"lib.lig": lib, "main.lig": main}, "main\n")

    def test_variables_first_import_wins(self):
        self.assertRuns(
            {"a.lig": "export x = 1\n", "b.lig": "export x = 2\n",
             "main.lig": "import b.lig\nimport a.lig\nprint(tostr(x))\n"},
            "2\n",
        )

    def test_indirect_imports_are_not_visible(self):
        files = {
            "deep.lig": "export function double(num) as (n)\n    return n * 2\nexport y = 5\n",
            "mid.lig": "import deep.lig\nexport function twice(num) as (n)\n    return double(n)\n",
            "main.lig": "import mid.lig\nprint(tostr(twice(4)))\nprint(tostr(y))\nprint(tostr(double))\n",
        }
        self.assertRuns(files, "8\ny\ndouble\n")


class VariableTest(ImportTestCase):
    def test_spec_example_hiding(self):
        main = (
            "import config.lig   // config.lig has: export size = 10\n"
            "\n"
            "size = 20           // a new variable in this file; config's size is hidden here\n"
            "print(tostr(size))\n"
        )
        self.assertRuns({"config.lig": CONFIG, "main.lig": main}, "20\n")

    def test_imported_value_is_unchanged_by_hiding(self):
        lib = "export size = 10\nexport function get() as ()\n    return size\n"
        main = "import lib.lig\nsize = 20\nprint(tostr(get()))\n"
        self.assertRuns({"lib.lig": lib, "main.lig": main}, "10\n")

    def test_hidden_name_is_own_variable_before_assignment(self):
        main = "import config.lig\nprint(tostr(size))\nsize = 20\n"
        msg, line, _ = self.error({"config.lig": CONFIG, "main.lig": main})
        self.assertEqual(line, 2)
        self.assertIn("no value", msg)

    def test_imported_variable_inside_function(self):
        main = "import config.lig\nfunction f() as ()\n    return size + 1\nprint(tostr(f()))\n"
        self.assertRuns({"config.lig": CONFIG, "main.lig": main}, "11\n")

    def test_assigning_imported_variable_in_function_is_an_error(self):
        # #36 M10
        main = "import config.lig\nfunction f() as ()\n    size = 1\n    return size\n"
        msg, line, _ = self.error({"config.lig": CONFIG, "main.lig": main})
        self.assertEqual(line, 3)
        self.assertIn("read-only", msg)

    def test_imported_file_function_cannot_write_its_variable(self):
        # 関数の中から外の変数は書き換えられない（#45 の7）。読み込まれるファイルでも同じ。
        lib = (
            "export counter = 0\n"
            "export function bump() as ()\n"
            "    counter = counter + 1\n"
            "    return counter\n"
        )
        main = "import lib.lig\nbump()\nprint(tostr(counter))\n"
        self.error({"lib.lig": lib, "main.lig": main})

    def test_imported_variable_reads_value_after_import(self):
        lib = "export counter = 0\ncounter = counter + 2\n"
        main = "import lib.lig\nprint(tostr(counter))\n"
        self.assertRuns({"lib.lig": lib, "main.lig": main}, "2\n")

    def test_imported_name_is_not_a_symbol(self):
        main = "import config.lig\np = [size]\nprint(tostr(p))\n"
        self.assertRuns({"config.lig": CONFIG, "main.lig": main}, "[10]\n")

    def test_parameter_with_imported_variable_name_is_an_error(self):
        # 読み込んだ変数は、関数の中では外の変数と同じ（仕様 11、5 章）
        for main in (
            "import config.lig\nfunction f(num) as (size)\n    return size\n",
            "import config.lig\nfunction f() as ()\n    for size in [1]\n        print(\"a\")\n    return 1\n",
        ):
            with self.subTest(main=main):
                self.error({"config.lig": CONFIG, "main.lig": main})


class CrossFileNameTest(ImportTestCase):
    """名前の段はファイルの中で当てはめ、ファイルをまたぐ重なりは自分のファイルを優先する（#36 M9）。"""

    AREA = "export function area(num, num) as (w, h)\n    return w * h\n"

    def test_variable_hides_imported_function(self):
        main = "import lib.lig\narea = 1\nprint(tostr(area))\n"
        self.assertRuns({"lib.lig": self.AREA, "main.lig": main}, "1\n")

    def test_top_level_for_variable_hides_imported_function(self):
        main = "import lib.lig\nfor area in [7]\n    print(tostr(area))\n"
        self.assertRuns({"lib.lig": self.AREA, "main.lig": main}, "7\n")

    def test_hidden_function_is_not_callable_in_this_file(self):
        main = "import lib.lig\narea = 1\nfunction f() as ()\n    return area\nprint(tostr(f()))\nx = area(2, 3)\n"
        msg, line, _ = self.error({"lib.lig": self.AREA, "main.lig": main})
        self.assertEqual(line, 6)

    def test_names_inside_function_hide_imported_function(self):
        main = (
            "import lib.lig\n"
            "function f(num) as (area)\n    return area + 1\n"
            "function g() as ()\n    area = 5\n    return area\n"
            "function h() as ()\n    for area in [9]\n        return area\n"
            "print(tostr(f(1)))\nprint(tostr(g()))\nprint(tostr(h()))\n"
            "print(tostr(area(2, 3)))\n"
        )
        self.assertRuns({"lib.lig": self.AREA, "main.lig": main}, "2\n5\n9\n6\n")

    def test_own_function_hides_imported_variable(self):
        main = "import config.lig\nfunction size() as ()\n    return 99\nprint(tostr(size()))\n"
        self.assertRuns({"config.lig": CONFIG, "main.lig": main}, "99\n")

    def test_own_names_hide_imported_operator(self):
        lib = "export operator (num) dot (num) as (a, b)\n    return a * b\n"
        cases = [
            ("import lib.lig\ndot = 3\nprint(tostr(dot))\n", "3\n"),
            ("import lib.lig\nfunction dot() as ()\n    return 4\nprint(tostr(dot()))\n", "4\n"),
            ("import lib.lig\nfunction f(num) as (dot)\n    return dot\nprint(tostr(f(5)))\n", "5\n"),
            ("import lib.lig\nfor dot in [6]\n    print(tostr(dot))\n", "6\n"),
        ]
        for main, expected in cases:
            with self.subTest(main=main):
                self.assertRuns({"lib.lig": lib, "main.lig": main}, expected)
        self.assertRuns({"lib.lig": lib, "main.lig": "import lib.lig\nprint(tostr(2 dot 3))\n"}, "6\n")

    def test_operator_hidden_in_whole_file(self):
        # 演算子は式を読む前にファイルごとに決まるので、関数の中の名前でもファイル全体で隠れる
        lib = "export operator (num) dot (num) as (a, b)\n    return a * b\n"
        main = "import lib.lig\nfunction f() as ()\n    dot = 1\n    return dot\nprint(tostr(f()))\nprint(tostr(dot))\n"
        self.assertRuns({"lib.lig": lib, "main.lig": main}, "1\ndot\n")

    OP = "export operator (num) name (num) as (x, y)\n    return x + y\n"

    def test_earlier_variable_hides_later_operator(self):
        # ChatGPT Work のレビュー（#38）の再現：先の変数が後の演算子を隠し、実行前に Error
        files = {"a.lig": "export name = 1\n", "b.lig": self.OP,
                 "main.lig": 'import a.lig\nimport b.lig\nprint("start")\nprint(tostr(1 name 2))\n'}
        self.write(files)
        out = io.StringIO()
        with self.assertRaises(LigError) as cm:
            with open(os.path.join(self.dir, "main.lig")) as f:
                run_source(f.read(), stdout=out, path=os.path.join(self.dir, "main.lig"))
        self.assertEqual((cm.exception.line, cm.exception.file, out.getvalue()), (4, None, ""))
        self.assertRuns({**files, "main.lig": "import a.lig\nimport b.lig\nprint(tostr(name))\n"}, "1\n")

    def test_earlier_function_hides_later_operator(self):
        files = {"a.lig": "export function name() as ()\n    return 5\n", "b.lig": self.OP,
                 "main.lig": "import a.lig\nimport b.lig\nprint(tostr(name()))\n"}
        self.assertRuns(files, "5\n")
        self.error({**files, "main.lig": "import a.lig\nimport b.lig\nx = 1 name 2\n"})

    def test_earlier_operator_hides_later_variable_and_function(self):
        for other in ("export name = 1\n", "export function name() as ()\n    return 5\n"):
            with self.subTest(other=other):
                files = {"a.lig": self.OP, "b.lig": other,
                         "main.lig": "import a.lig\nimport b.lig\nprint(tostr(1 name 2))\n"}
                self.assertRuns(files, "3\n")
                # 演算子は値ではない
                self.error({**files, "main.lig": "import a.lig\nimport b.lig\nx = name\n"})

    def test_operators_from_several_files_are_used_in_import_order(self):
        a = "export operator (num) name (num) as (x, y)\n    return \"a\"\n"
        b = ("export operator (num) name (num) as (x, y)\n    return \"b\"\n"
             "export operator (str) name (str) as (x, y)\n    return \"b-str\"\n")
        self.assertRuns(
            {"a.lig": a, "b.lig": b,
             "main.lig": 'import a.lig\nimport b.lig\nprint(1 name 2)\nprint("p" name "q")\n'},
            "a\nb-str\n",
        )

    def test_between_imports_first_file_wins(self):
        var = "export x = 1\n"
        fn = "export function x() as ()\n    return 2\n"
        self.assertRuns(
            {"a.lig": var, "b.lig": fn, "main.lig": "import a.lig\nimport b.lig\nprint(tostr(x))\n"}, "1\n"
        )
        self.assertRuns(
            {"a.lig": var, "b.lig": fn, "main.lig": "import b.lig\nimport a.lig\nprint(tostr(x()))\n"}, "2\n"
        )

    def test_one_value_definition_for_imported_function(self):
        # #36 M8
        lib = "export function area(num, num) as (w, h)\n    return w * h\n"
        msg, line, _ = self.error({"lib.lig": lib, "main.lig": "import lib.lig\narea(0, 0) = 5\n"})
        self.assertEqual(line, 2)
        op = "export operator (vec) dot (vec) as (a, b)\n    return 1\n"
        msg, line, _ = self.error({"lib.lig": op, "main.lig": "import lib.lig\n[] dot [] = 5\n"})
        self.assertEqual(line, 2)


class LoadingTest(ImportTestCase):
    def test_runs_once_in_import_order(self):
        files = {
            "d.lig": 'print("d")\n',
            "a.lig": 'import d.lig\nprint("a")\n',
            "b.lig": 'import d.lig\nprint("b")\n',
            "main.lig": 'import a.lig\nimport b.lig\nimport a.lig\nprint("main")\n',
        }
        self.assertRuns(files, "d\na\nb\nmain\n")

    def test_path_is_relative_to_importing_file(self):
        files = {
            "lib/util.lig": "export u = 1\n",
            "lib/shapes.lig": "import util.lig\nexport s = u + 1\n",
            "other/x.lig": "import ../lib/shapes.lig\nexport x = s + 1\n",
            "main.lig": "import other/x.lig\nimport lib/./shapes.lig\nprint(tostr(x + s))\n",
        }
        self.assertRuns(files, "5\n")

    def test_same_file_through_different_paths_runs_once(self):
        # #36 M5
        files = {
            "lib/a.lig": 'print("a")\n',
            "lib/b.lig": "import a.lig\n",
            "main.lig": "import lib/a.lig\nimport lib/b.lig\nimport lib/../lib/a.lig\n",
        }
        self.assertRuns(files, "a\n")

    @unittest.skipUnless(hasattr(os, "symlink"), "needs symlinks")
    def test_symlink_is_the_same_file(self):
        self.write({"a.lig": 'print("a")\n'})
        try:
            os.symlink(os.path.join(self.dir, "a.lig"), os.path.join(self.dir, "link.lig"))
        except OSError:
            self.skipTest("cannot make a symlink")
        self.assertRuns({"main.lig": "import a.lig\nimport link.lig\n"}, "a\n")

    def test_cycle_is_an_error(self):
        files = {
            "a.lig": "import b.lig\n",
            "b.lig": "\nimport a.lig\n",
            "main.lig": "import a.lig\n",
        }
        msg, line, file = self.error(files)
        self.assertEqual((line, file), (2, "b.lig"))
        self.assertIn("cycle", msg)
        self.assertIn("a.lig -> b.lig -> a.lig", msg)  # #36 M6

    def test_importing_itself_is_a_cycle(self):
        msg, line, file = self.error({"main.lig": "import main.lig\n"})
        self.assertIn("cycle", msg)
        self.assertEqual((line, file), (1, None))

    def test_imports_run_before_own_code_and_after_checks(self):
        # #36 M2：読み込んだファイルを先に実行する。検査はすべて実行の前に行う
        files = {"lib.lig": 'print("lib")\n', "main.lig": 'import lib.lig\nprint("main")\n'}
        self.assertRuns(files, "lib\nmain\n")
        out = io.StringIO()
        self.write({"main.lig": 'import lib.lig\nprint("main")\nx = (\n'})
        with self.assertRaises(LigError):
            with open(os.path.join(self.dir, "main.lig")) as f:
                run_source(f.read(), stdout=out, path=os.path.join(self.dir, "main.lig"))
        self.assertEqual(out.getvalue(), "")


class ImportErrorTest(ImportTestCase):
    def test_missing_file(self):
        msg, line, file = self.error({"main.lig": "\nimport nope.lig\n"})
        self.assertEqual((line, file), (2, None))
        self.assertEqual(msg, "cannot import nope.lig: file not found")  # #36 M3

    def test_directory(self):
        os.mkdir(os.path.join(self.dir, "d.lig"))
        msg, _, _ = self.error({"main.lig": "import d.lig\n"})
        self.assertIn("d.lig", msg)

    def test_import_only_at_beginning(self):
        # #36 M2
        for main in (
            'print("a")\nimport lib.lig\n',
            "if true\n    import lib.lig\n",
            "function f() as ()\n    import lib.lig\n    return 1\n",
        ):
            with self.subTest(main=main):
                self.error({"lib.lig": "", "main.lig": main})

    def test_comments_and_blank_lines_before_import(self):
        self.assertRuns(
            {"lib.lig": 'print("lib")\n', "main.lig": "// head\n\n/* x */\nimport lib.lig\n"}, "lib\n"
        )

    def test_bad_paths(self):
        # #36 M1
        for path in ("/abs.lig", "lib.txt", "lib", "a\\b.lig", "a//b.lig", "a b.lig", "lib.lig/", "é.lig"):
            with self.subTest(path=path):
                self.error({"main.lig": f"import {path}\n"})

    def test_file_names_starting_with_digit(self):
        self.assertRuns({"2d.lig": "export n = 2\n", "main.lig": "import 2d.lig\nprint(tostr(n))\n"}, "2\n")

    def test_import_needs_a_path(self):
        self.error({"main.lig": "import\n"})
        self.error({"main.lig": "import // x\n"})

    def test_errors_in_imported_file_name_the_file(self):
        # #36 M4
        cases = [
            ({"lib/e.lig": "x = (\n"}, "lib/e.lig"),
            ({"lib/e.lig": "﻿x = 1\n"}, "lib/e.lig"),
            ({"lib/e.lig": "x = 1 / 0\n"}, "lib/e.lig"),
        ]
        for files, name in cases:
            with self.subTest(files=files):
                _, _, file = self.error({**files, "main.lig": "import lib/e.lig\n"})
                self.assertEqual(file, name)

    def test_runtime_error_inside_imported_function(self):
        lib = "\nexport function f() as ()\n    return 1 / 0\n"
        msg, line, file = self.error({"lib.lig": lib, "main.lig": "import lib.lig\nf()\n"})
        self.assertEqual((msg, line, file), ("division by zero", 3, "lib.lig"))

    def test_invalid_utf8_in_imported_file(self):
        path = os.path.join(self.dir, "bad.lig")
        with open(path, "wb") as f:
            f.write(b"x = 1\n\xff\n")
        msg, line, file = self.error({"main.lig": "import bad.lig\n"})
        self.assertEqual((line, file), (2, "bad.lig"))


class ExportSyntaxTest(ImportTestCase):
    def test_export_only_on_top_level_definitions(self):
        # #36 M7・M8
        bad = [
            "if true\n    export x = 1\n",
            "function f() as ()\n    export y = 1\n    return y\n",
            'export print("a")\n',
            "export f(0) = 1\n",
            "export\n",
            "export = 1\n",
            "export for i in [1]\n    x = i\n",
            "export export x = 1\n",
        ]
        for src in bad:
            with self.subTest(src=src):
                self.error({"main.lig": src})

    def test_export_is_a_keyword(self):
        # #36 M7
        for src in ("export = 1\n", "x = export\n", "function export() as ()\n    return 1\n"):
            with self.subTest(src=src):
                self.error({"main.lig": src})

    def test_export_in_main_file_is_allowed(self):
        self.assertRuns({"main.lig": 'export x = 1\nprint(tostr(x))\n'}, "1\n")

    def test_any_export_on_the_name_exports_it(self):
        # #36 M7
        lib = "x = 1\nexport x = 2\nx = 3\n"
        self.assertRuns({"lib.lig": lib, "main.lig": "import lib.lig\nprint(tostr(x))\n"}, "3\n")


class PathWalkTest(ImportTestCase):
    """パスは先頭から順にたどる（仕様 11、#98）。"""

    def test_missing_folder_cancelled_by_dotdot_is_an_error(self):
        message, line, file = self.error({
            "actual.lig": 'print("loaded")\n',
            "main.lig": 'import missing/../actual.lig\nprint("main")\n',
        })
        self.assertEqual(message, "cannot import missing/../actual.lig: file not found")
        self.assertEqual(line, 1)

    def test_readfile_walks_the_same_way(self):
        self.write({"data.txt": "x"})
        old = os.getcwd()
        os.chdir(self.dir)
        try:
            out = self.run_files({"main.lig": (
                'print(tostr(readfile("missing/../data.txt")))\n'
                'print(tostr(exists("missing/../data.txt")))\n'
                'print(tostr(readfile("data.txt")))\n'
            )})
        finally:
            os.chdir(old)
        self.assertEqual(out, (
            '["ok": false, "reason": "file not found"]\nfalse\n'
            '["ok": true, "value": "x"]\n'
        ))

    def test_dotdot_after_a_link_goes_above_the_link_target(self):
        self.write({
            "x.lig": 'print("top x")\n',
            "sub/x.lig": 'print("sub x")\n',
            "sub/inner/keep.txt": "",
            "sub/data.txt": "sub data",
        })
        try:
            os.symlink(os.path.join(self.dir, "sub", "inner"), os.path.join(self.dir, "link"))
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available")
        old = os.getcwd()
        os.chdir(self.dir)
        try:
            out = self.run_files({"main.lig": (
                "import link/../x.lig\n"
                'print(readfile("link/../data.txt")["value"])\n'
            )})
        finally:
            os.chdir(old)
        self.assertEqual(out, "sub x\nsub data\n")


if __name__ == "__main__":
    unittest.main()
