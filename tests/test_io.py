"""入出力（仕様 8・9）。

「#36」と書いたテストは、#36 の判断（仕様 8・9 章に反映）を確かめる。
"""

import os
import tempfile
import unittest

from lig import LigError
from support import LigTestCase, run, run_io


def lit(s):
    """Python の str を lig の str の書き方にする。"""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


class FileTestCase(LigTestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = self._dir.name

    def tearDown(self):
        self._dir.cleanup()

    def path(self, name):
        return os.path.join(self.dir, name)

    def put_bytes(self, name, data):
        with open(self.path(name), "wb") as f:
            f.write(data)
        return lit(self.path(name))

    def get_bytes(self, name):
        with open(self.path(name), "rb") as f:
            return f.read()

    def show(self, expr):
        return run(f"print(tostr({expr}))")


class OutputTest(LigTestCase):
    def test_put_does_not_add_newline(self):
        self.assertEqual(run_io('put("a")\nput("b")\nprint("c")'), ("abc\n", "", 0))

    def test_warn_writes_to_error_output(self):
        # 改行を足す（#36 I9）
        self.assertEqual(run_io('warn("oops")\nprint("x")'), ("x\n", "oops\n", 0))

    def test_output_functions_return_nothing(self):
        for call in ('put("a")', 'warn("a")'):
            with self.subTest(call=call):
                with self.assertRaises(LigError):
                    run_io(f"x = {call}\nprint(tostr(x))")

    def test_output_needs_str(self):
        # 集合の誤りは Error（#36 I3）
        for call in ("put(1)", "warn([1])", "put()", 'put("a", "b")'):
            with self.subTest(call=call):
                with self.assertRaises(LigError):
                    run_io(call)


class ReadTest(FileTestCase):
    def test_readfile_returns_whole_text(self):
        p = self.put_bytes("a.txt", "一\n二\n".encode())
        self.assertEqual(self.show(f"readfile({p})"), '["ok": true, "value": "一\\n二\\n"]\n')

    def test_spec_example_chapter8(self):
        p = self.put_bytes("scores.txt", b"80\n")
        src = (
            f"result = readfile({p})\n"
            "if result[\"ok\"]\n    put(result[\"value\"])\nelse\n"
            '    print("could not read: " + result["reason"])\n'
        )
        self.assertOutput(src, "80\n")

    def test_missing_file_is_a_failure_not_an_error(self):
        p = lit(self.path("none.txt"))
        out = run(f'r = readfile({p})\nprint(tostr(r["ok"]))\nprint("after")')
        self.assertEqual(out, "false\nafter\n")

    def test_missing_file_reason(self):
        # 理由の文（#36 I2）
        p = lit(self.path("none.txt"))
        self.assertEqual(self.show(f"readfile({p})"), '["ok": false, "reason": "file not found"]\n')
        self.assertEqual(self.show(f"readlines({p})"), '["ok": false, "reason": "file not found"]\n')

    def test_directory_reason(self):
        # #36 I2
        self.assertEqual(
            self.show(f"readfile({lit(self.dir)})"), '["ok": false, "reason": "is a directory"]\n'
        )

    def test_failure_has_no_value(self):
        p = lit(self.path("none.txt"))
        self.assertLigError(f"r = readfile({p})\nprint(r[\"value\"])")

    def test_crlf_lines(self):
        p = self.put_bytes("a.txt", b"a\r\nb\nc")
        self.assertEqual(self.show(f"readlines({p})"), '["ok": true, "value": ["a", "b", "c"]]\n')

    def test_readlines_splitting(self):
        # 最後の改行の後ろに空の行を作らない（#36 I5）
        cases = [
            (b"a\nb\n", '["a", "b"]'),
            (b"a\nb", '["a", "b"]'),
            (b"a\n\nb", '["a", "", "b"]'),
            (b"a\n\n", '["a", ""]'),
            (b"\n", '[""]'),
            (b"", "[]"),
            (b"a\rb\n", '["a\\rb"]'),
        ]
        for data, shown in cases:
            with self.subTest(data=data):
                p = self.put_bytes("a.txt", data)
                self.assertEqual(self.show(f"readlines({p})"), f"[\"ok\": true, \"value\": {shown}]\n")

    def test_readfile_crlf_becomes_lf(self):
        # #36 I4
        p = self.put_bytes("a.txt", b"a\r\nb\rc\n")
        self.assertEqual(self.show(f"readfile({p})"), '["ok": true, "value": "a\\nb\\rc\\n"]\n')

    def test_invalid_utf8_is_a_failure(self):
        # #36 I6
        p = self.put_bytes("a.txt", b"ok\n\xff\n")
        self.assertEqual(self.show(f"readfile({p})"), '["ok": false, "reason": "not valid UTF-8"]\n')
        self.assertEqual(self.show(f"readlines({p})"), '["ok": false, "reason": "not valid UTF-8"]\n')

    def test_arguments_must_be_str(self):
        # #36 I3
        for call in ("readfile(1)", "readlines([])", "readfile()", 'readfile("a", "b")'):
            with self.subTest(call=call):
                self.assertLigError(call)


class BomTest(FileTestCase):
    """#16：先頭の BOM だけを取り除いて読み、書くときは付けない。"""

    def test_leading_bom_is_removed(self):
        p = self.put_bytes("a.csv", b"\xef\xbb\xbfname,score\r\nsato,92\r\n")
        self.assertEqual(
            self.show(f"readlines({p})"), '["ok": true, "value": ["name,score", "sato,92"]]\n'
        )
        self.assertEqual(
            self.show(f"readfile({p})"), '["ok": true, "value": "name,score\\nsato,92\\n"]\n'
        )

    def test_first_value_converts_after_bom(self):
        p = self.put_bytes("n.txt", b"\xef\xbb\xbf12\n")
        self.assertOutput(f"print(tostr(todec(readlines({p})[\"value\"][0]) + 1))", "13\n")

    def test_only_one_leading_bom_is_removed(self):
        p = self.put_bytes("a.txt", b"\xef\xbb\xbf\xef\xbb\xbfa")
        self.assertOutput(f"print(tostr(count(readfile({p})[\"value\"])))", "2\n")

    def test_bom_elsewhere_is_kept(self):
        p = self.put_bytes("a.txt", b"a\n\xef\xbb\xbfb\n")
        self.assertOutput(
            f"lines = readlines({p})[\"value\"]\nprint(tostr(count(lines[1])))\n"
            'print(tostr(lines[1] == "\\u{feff}b"))',
            "2\ntrue\n",
        )

    def test_file_with_only_bom_is_empty(self):
        p = self.put_bytes("a.txt", b"\xef\xbb\xbf")
        self.assertEqual(self.show(f"readlines({p})"), "[\"ok\": true, \"value\": []]\n")
        self.assertEqual(self.show(f"readfile({p})"), '["ok": true, "value": ""]\n')

    def test_write_and_append_add_no_bom(self):
        p = lit(self.path("o.txt"))
        run(f'writefile({p}, "a")\nappendfile({p}, "b")')
        self.assertEqual(self.get_bytes("o.txt"), b"ab")

    def test_text_starting_with_feff_is_written_as_is(self):
        p = lit(self.path("o.txt"))
        run(f'writefile({p}, "\\u{{feff}}a")')
        self.assertEqual(self.get_bytes("o.txt"), b"\xef\xbb\xbfa")


class WriteTest(FileTestCase):
    def test_writefile_overwrites(self):
        p = self.put_bytes("o.txt", b"old old old")
        out = run(f'print(tostr(writefile({p}, "新")))')
        self.assertEqual(out, "[\"ok\": true]\n")
        self.assertEqual(self.get_bytes("o.txt"), "新".encode())

    def test_writes_text_as_is(self):
        p = lit(self.path("o.txt"))
        run(f'writefile({p}, "a\\nb\\r\\nc")')
        self.assertEqual(self.get_bytes("o.txt"), b"a\nb\r\nc")

    def test_appendfile_adds_to_end(self):
        p = self.put_bytes("o.txt", b"a\n")
        self.assertOutput(f'print(tostr(appendfile({p}, "b\\n")))', "[\"ok\": true]\n")
        self.assertEqual(self.get_bytes("o.txt"), b"a\nb\n")

    def test_appendfile_creates_missing_file(self):
        # #36 I7
        p = lit(self.path("new.txt"))
        self.assertOutput(f'print(tostr(appendfile({p}, "x")))', "[\"ok\": true]\n")
        self.assertEqual(self.get_bytes("new.txt"), b"x")

    def test_missing_directory_is_a_failure(self):
        # 理由の文（#36 I2・I7）
        p = lit(self.path("no/dir/o.txt"))
        for f in ("writefile", "appendfile"):
            with self.subTest(f=f):
                self.assertEqual(
                    self.show(f'{f}({p}, "x")'), '["ok": false, "reason": "file not found"]\n'
                )
        self.assertFalse(os.path.exists(self.path("no")))

    def test_writing_to_directory_is_a_failure(self):
        self.assertOutput(f'print(tostr(writefile({lit(self.dir)}, "x")["ok"]))', "false\n")

    def test_round_trip(self):
        p = lit(self.path("o.txt"))
        self.assertOutput(
            f'writefile({p}, "α\\nβ\\n")\nprint(tostr(readlines({p})))',
            '["ok": true, "value": ["α", "β"]]\n',
        )

    def test_arguments_must_be_str(self):
        p = lit(self.path("o.txt"))
        for call in (f"writefile({p}, 1)", 'writefile(1, "a")', f"appendfile({p})"):
            with self.subTest(call=call):
                self.assertLigError(call)
        self.assertFalse(os.path.exists(self.path("o.txt")))


class ExistsTest(FileTestCase):
    def test_exists(self):
        p = self.put_bytes("a.txt", b"")
        self.assertOutput(f"print(tostr(exists({p})))", "true\n")
        self.assertOutput(f"print(tostr(exists({lit(self.path('b.txt'))})))", "false\n")

    def test_directory_is_not_a_file(self):
        # #36 I8
        self.assertOutput(f"print(tostr(exists({lit(self.dir)})))", "false\n")

    def test_strange_paths_are_false(self):
        self.assertOutput('print(tostr(exists("a\\u{0}b")))\nprint(tostr(exists("")))', "false\nfalse\n")

    def test_nul_in_path_is_a_failure(self):
        # #36 I2
        self.assertOutput(
            'print(tostr(readfile("a\\u{0}b")))', '["ok": false, "reason": "invalid path"]\n'
        )

    def test_needs_str(self):
        self.assertLigError("exists(1)")


class InputTest(LigTestCase):
    def test_reads_lines(self):
        src = "print(tostr(input()))\nprint(tostr(input()))"
        self.assertEqual(
            run_io(src, stdin="あ\nい\n".encode())[0],
            '["ok": true, "value": "あ"]\n["ok": true, "value": "い"]\n',
        )

    def test_end_of_input_is_a_failure(self):
        out = run_io("r = input()\nprint(tostr(r[\"ok\"]))", stdin=b"")[0]
        self.assertEqual(out, "false\n")

    def test_end_of_input_reason(self):
        # #36 I2
        self.assertEqual(run_io("print(tostr(input()))")[0], '["ok": false, "reason": "end of input"]\n')

    def test_crlf_and_last_line_without_newline(self):
        # #36 I10
        src = "for i in [1 .. 3]\n    print(tostr(input()))"
        self.assertEqual(
            run_io(src, stdin=b"a\r\nb\n\nc")[0],
            '["ok": true, "value": "a"]\n["ok": true, "value": "b"]\n["ok": true, "value": ""]\n',
        )
        self.assertEqual(
            run_io("input()\nprint(tostr(input()))", stdin=b"a\nb")[0], '["ok": true, "value": "b"]\n'
        )

    def test_prompt(self):
        out = run_io('print(input("name? ")["value"])', stdin=b"taro\n")[0]
        self.assertEqual(out, "name? taro\n")

    def test_invalid_utf8_line(self):
        # #36 I10
        src = "print(tostr(input()))\nprint(tostr(input()))"
        self.assertEqual(
            run_io(src, stdin=b"\xff\nok\n")[0],
            '["ok": false, "reason": "not valid UTF-8"]\n["ok": true, "value": "ok"]\n',
        )

    def test_arguments(self):
        for call in ("input(1)", 'input("a", "b")'):
            with self.subTest(call=call):
                self.assertLigError(call)


class ArgsAndExitTest(LigTestCase):
    def test_args(self):
        self.assertEqual(run_io("print(tostr(args()))", args=["a", "b c"])[0], '["a", "b c"]\n')
        self.assertEqual(run_io("print(tostr(args()))")[0], "[]\n")

    def test_args_takes_nothing(self):
        self.assertLigError("args(1)")

    def test_exit_stops_with_code(self):
        self.assertEqual(run_io('print("a")\nexit(3)\nprint("b")'), ("a\n", "", 3))
        self.assertEqual(run_io("exit(0)\nprint(1 / 0)"), ("", "", 0))

    def test_exit_inside_function(self):
        src = "function stop(dec) as (n)\n    exit(n)\n    return 1\nstop(7)\nprint(\"no\")"
        self.assertEqual(run_io(src), ("", "", 7))

    def test_spec_example_chapter9_failure(self):
        out, err, code = run_io(
            'lines = readlines("no-such-dir/numbers.txt")\n'
            "if not lines[\"ok\"]\n"
            '    warn("could not read: " + lines["reason"])\n'
            "    exit(1)\n"
            'print("not reached")'
        )
        self.assertEqual((out, code), ("", 1))
        self.assertTrue(err.startswith("could not read: "))

    def test_exit_code_range(self):
        # #36 I12
        self.assertEqual(run_io("exit(255)")[2], 255)
        for call in ("exit(256)", "exit(-1)", "exit(1.5)", 'exit("1")', "exit()", "exit(1, 2)"):
            with self.subTest(call=call):
                self.assertLigError(call)


class NamesTest(LigTestCase):
    def test_io_names_are_builtin(self):
        for name in ("put", "warn", "input", "readfile", "readlines", "writefile",
                     "appendfile", "exists", "args", "exit"):
            with self.subTest(name=name):
                self.assertLigError(f"{name} = 1")
                self.assertOutput(f"f = {name}\nprint(tostr(f == {name}))", "true\n")


if __name__ == "__main__":
    unittest.main()
