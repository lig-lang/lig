"""Black-box tests for spec §§8, 9, 11 and decisions #16, #19, #36."""
import os
from pathlib import Path
import re
import select
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", "")) or [
    sys.executable, "-m", "lig",
]

IO_CASES = [
    (
        "readfile_bom_and_newlines",
        "r = readfile(\"data\")\nprint(tostr(r[\"ok\"]))\nput(r[\"value\"])",
        {"files":{"data":"﻿a\r\nb\rc\n﻿終"}, "out":"true\na\nb\rc\n﻿終"},
    ),
    (
        "readfile_only_one_bom",
        "put(readfile(\"data\")[\"value\"])",
        {"files":{"data":"﻿﻿x"}, "out":"﻿x"},
    ),
    (
        "readlines_mixed",
        "r = readlines(\"data\")\nprint(tostr(r[\"ok\"] and r[\"value\"] == [\"a\",\"\",\"b\\rc\"]))",
        {"files":{"data":"﻿a\r\n\r\nb\rc\n"}, "out":"true\n"},
    ),
    (
        "readlines_empty",
        "r = readlines(\"data\")\nprint(tostr(r[\"ok\"] and r[\"value\"] == []))",
        {"files":{"data":""}, "out":"true\n"},
    ),
    (
        "readlines_only_bom",
        "r = readlines(\"data\")\nprint(tostr(r[\"ok\"] and r[\"value\"] == []))",
        {"files":{"data":"﻿"}, "out":"true\n"},
    ),
    (
        "readlines_last_without_nl",
        "r = readlines(\"data\")\nprint(tostr(r[\"ok\"] and r[\"value\"] == [\"a\",\"b\"]))",
        {"files":{"data":"a\nb"}, "out":"true\n"},
    ),
    (
        "readlines_trailing_blank",
        "r = readlines(\"data\")\nprint(tostr(r[\"ok\"] and r[\"value\"] == [\"a\",\"\"]))",
        {"files":{"data":"a\n\n"}, "out":"true\n"},
    ),
    (
        "write_then_append",
        "w = writefile(\"data\", \"新\\r\\n\")\na = appendfile(\"data\", \"尾\\r\")\nprint(tostr(w == [\"ok\": true] and a == [\"ok\": true]))",
        {"files":{"data":"old content"}, "after":{"data":"新\r\n尾\r"}, "out":"true\n"},
    ),
    (
        "append_creates",
        "print(tostr(appendfile(\"new\", \"先\") == [\"ok\": true]))",
        {"after":{"new":"先"}, "out":"true\n"},
    ),
    (
        "readfile_file_not_found",
        "r = readfile(\"missing\")\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"out":"false\nfile not found\n"},
    ),
    (
        "readlines_is_a_directory",
        "r = readlines(\"dir\")\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"files":{"dir/keep":""}, "out":"false\nis a directory\n"},
    ),
    (
        "readfile_not_valid_UTF-8",
        "r = readfile(\"bad\")\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"hex":{"bad":"61ff"}, "out":"false\nnot valid UTF-8\n"},
    ),
    (
        "readlines_not_valid_UTF-8",
        "r = readlines(\"bad\")\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"hex":{"bad":"610aff"}, "out":"false\nnot valid UTF-8\n"},
    ),
    (
        "writefile_file_not_found",
        "r = writefile(\"missing/file\", \"x\")\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"out":"false\nfile not found\n"},
    ),
    (
        "appendfile_file_not_found",
        "r = appendfile(\"missing/file\", \"x\")\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"out":"false\nfile not found\n"},
    ),
    (
        "working_dir",
        "put(readfile(\"data\")[\"value\"])\nwritefile(\"saved\", \"root\")",
        {"entry":"sub/main.lig", "files":{"data":"root", "sub/data":"sub"}, "after":{"saved":"root"}, "out":"root"},
    ),
    (
        "absolute_paths",
        "put(readfile(\"@ROOT@/data\")[\"value\"])\nwritefile(\"@ROOT@/saved\", \"abs\")",
        {"files":{"data":"absolute"}, "after":{"saved":"abs"}, "out":"absolute"},
    ),
    (
        "exists",
        "print(tostr(exists(\"data\")))\nprint(tostr(exists(\"dir\")))\nprint(tostr(exists(\"none\")))\nprint(tostr(exists(input()[\"value\"])))",
        {"files":{"data":"", "dir/keep":""}, "stdin":"a\u0000b\n", "out":"true\nfalse\nfalse\nfalse\n"},
    ),
    (
        "invalid_path",
        "r = readfile(input()[\"value\"])\nprint(tostr(r[\"ok\"]))\nprint(r[\"reason\"])",
        {"stdin":"a\u0000b\n", "out":"false\ninvalid path\n"},
    ),
    (
        "input_crlf_eof",
        "print(input(\"名前> \")[\"value\"])\nprint(input()[\"value\"])\nr = input()\nprint(tostr(r == [\"ok\": false, \"reason\": \"end of input\"]))",
        {"stdin":"青\r\n末尾", "out":"名前> 青\n末尾\ntrue\n"},
    ),
    (
        "input_invalid_utf8",
        "r = input()\nprint(tostr(r == [\"ok\": false, \"reason\": \"not valid UTF-8\"]))\nprint(input()[\"value\"])",
        {"stdinhex":"ff0a6f6b0a", "out":"true\nok\n"},
    ),
    (
        "args",
        "print(tostr(args() == [\"\", \"引 数\", \"-x\"]))",
        {"args":["", "引 数", "-x"], "out":"true\n"},
    ),
    (
        "args_invalid_utf8",
        "print(tostr(args() == [\"a�\"]))",
        {"argshex":["61ff"], "out":"true\n", "posix": True},
    ),
    (
        "flush_order",
        "put(\"A\")\nwarn(\"B\")\nprint(\"C\")\nput(\"D\")\nexit(255)",
        {"combined": True, "out":"AB\nC\nD", "code":255},
    ),
    (
        "type",
        "print(\"before\")\nreadfile(5)\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "arity",
        "print(\"before\")\nwritefile(\"x\")\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "warn_type",
        "print(\"before\")\nwarn(1)\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "exit_fraction",
        "print(\"before\")\nexit(1.5)\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "exit_negative",
        "print(\"before\")\nexit(- 1)\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "exit_large",
        "print(\"before\")\nexit(256)\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "exit_arity",
        "print(\"before\")\nexit()\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
    (
        "conversion",
        "print(\"before\")\ntodec(\"no\")\nprint(\"after\")",
        {"error":2, "out":"before\n"},
    ),
]

MODULE_CASES = [
    (
        "cross_file_variable_hides_operator",
        "import a.lig\nimport b.lig\nprint(tostr(1 name 2))",
        {"files":{"a.lig":"export name = 1","b.lig":"export operator (num) name (num) as (x, y)\n    return x + y"},"error":3,"out":""},
    ),
    (
        "for_cannot_shadow_imported_variable",
        "import lib.lig\nfunction f()\n    for size in [2]\n        print(tostr(size))",
        {"files":{"lib.lig":"export size = 9"},"error":3,"out":""},
    ),
    (
        "as_cannot_shadow_imported_variable",
        "import lib.lig\nfunction f(num) as (size)\n    return size",
        {"files":{"lib.lig":"export size = 9"},"error":2,"out":""},
    ),
    (
        "imported_function_cannot_write_its_variable",
        "import lib.lig\nprint(\"before\")\nbump()",
        {"files":{"lib.lig":"export size = 1\nexport function bump()\n    size = size + 1"}, "error":3, "where":"lib.lig", "out":""},
    ),
    (
        "cannot_extend_imported_exact_function",
        "import lib.lig\nf(1) = 2",
        {"files":{"lib.lig":"export function f(num) as (x)\n    return 3"},"error":2,"out":""},
    ),
    (
        "relative_depth_first",
        "// header\n\nimport sub/-first.lig // comment\nimport shared.lig\nprint(\"main\")",
        {"entry":"src/main.lig", "files":{"src/sub/-first.lig":"import ../shared.lig\nprint(\"first\")", "src/shared.lig":"print(\"shared\")", "shared.lig":"print(\"wrong\")"}, "out":"shared\nfirst\nmain\n"},
    ),
    (
        "same_real_file",
        "import lib.lig\nimport sub/../lib.lig\nimport alias.lig\nprint(tostr(size))",
        {"files":{"lib.lig":"print(\"once\")\nexport size = 10", "sub/keep":""}, "links":{"alias.lig":"lib.lig"}, "posix": True, "out":"once\n10\n"},
    ),
    (
        "export_whitelist",
        "import lib.lig\nprint(tostr(size))\nprint(tostr(hidden))\nprint(tostr(area(2)))\nprint(tostr([2] dot [3]))\nprint(tostr([] same []))",
        {"files":{"lib.lig":"export size = 10\nsize = 11\nhidden = 90\nexport function area(num) as (w)\n    return w * size\nexport operator (vec) dot (vec) as (a, b)\n    return a[0] * b[0]\nexport comparison (vec) same (vec) as (a, b)\n    return a == b"}, "out":"11\nhidden\n22\n6\ntrue\n"},
    ),
    (
        "direct_visibility",
        "import a.lig\nprint(tostr(size))\nprint(tostr(localfunc()))",
        {"files":{"a.lig":"import b.lig\nexport function localfunc()\n    return size", "b.lig":"export size = 7"}, "out":"size\n7\n"},
    ),
    (
        "import_order",
        "import a.lig\nimport b.lig\nprint(tostr(size))\nprint(tostr(f(1)))\nprint(tostr(f(\"x\")))\nprint(tostr(1 dot 2))",
        {"files":{"a.lig":"export size = 1\nexport function f(num) as (x)\n    return 11\nexport operator (num) dot (num) as (a, b)\n    return 111", "b.lig":"export size = 2\nexport function f(num) as (x)\n    return 22\nexport function f(str) as (x)\n    return 23\nexport operator (num) dot (num) as (a, b)\n    return 222"}, "out":"1\n11\n23\n111\n"},
    ),
    (
        "local_precedence",
        "import lib.lig\narea = 1\nfunction calc()\n    return 2\nprint(tostr(area))\nprint(tostr(calc()))\nprint(tostr(remote()))",
        {"files":{"lib.lig":"export function area()\n    return 99\nexport calc = 3\nexport function remote()\n    return calc"}, "out":"1\n2\n3\n"},
    ),
    (
        "cross_file_kinds_import_order",
        "import a.lig\nimport b.lig\nprint(tostr(name))\nprint(tostr(other()))",
        {"files":{"a.lig":"export name = 21\nexport function other()\n    return 12", "b.lig":"export function name()\n    return 90\nexport other = 99"}, "out":"21\n12\n"},
    ),
    (
        "function_as_and_for",
        "import lib.lig\nfunction f(num) as (size)\n    return size\nfunction g()\n    for size in [2]\n        print(tostr(size))\nprint(tostr(f(1)))\ng()\nprint(tostr(size()))",
        {"files":{"lib.lig":"export function size()\n    return 9"}, "out":"1\n2\n9\n"},
    ),
    (
        "operator_hidden_entire_file",
        "import lib.lig\nx = 4\nprint(tostr(x))\nprint(tostr(use_op()))",
        {"files":{"lib.lig":"export operator (num) x (num) as (a, b)\n    return a + b\nexport function use_op()\n    return 7 x 8"}, "out":"4\n15\n"},
    ),
    (
        "operator_hidden_cannot_parse",
        "import lib.lig\nname = 4\nprint(tostr(1 name 2))",
        {"files":{"lib.lig":"export operator (num) name (num) as (a, b)\n    return a + b"}, "error":3, "out":""},
    ),
    (
        "exact_via_export",
        "import lib.lig\nprint(tostr(f(0)))\nprint(tostr(0 !))",
        {"files":{"lib.lig":"f(0) = 7\nexport function f(num) as (n)\n    return 8\n0 ! = 9\nexport operator (num) ! as (n)\n    return 10"}, "out":"7\n9\n"},
    ),
    (
        "private_function_error",
        "import lib.lig\nprint(\"before\")\nf()",
        {"files":{"lib.lig":"function f()\n    return 1"}, "error":3, "out":"before\n", "reason":"not exported by lib.lig"},
    ),
    (
        "read_import_in_function",
        "import lib.lig\nfunction f()\n    return size\nprint(tostr(f()))",
        {"files":{"lib.lig":"export size = 4"}, "out":"4\n"},
    ),
    (
        "write_import_in_function",
        "import lib.lig\nfunction f()\n    size = 8\nf()",
        {"files":{"lib.lig":"export size = 4"}, "error":3, "out":""},
    ),
    (
        "late",
        "print(\"before\")\nimport lib.lig",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":2, "out":""},
    ),
    (
        "inside_if",
        "if true\n    import lib.lig",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":2, "out":""},
    ),
    (
        "absolute",
        "import /lib.lig",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "backslash",
        "import sub\\lib.lig",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "extension",
        "import lib.txt",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "space",
        "import two words.lig",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "non_ascii",
        "import 日本.lig",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "export_nested",
        "if true\n    export size = 1",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":2, "out":""},
    ),
    (
        "export_exact_function",
        "export fact(0) = 1",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "export_exact_operator",
        "export [] + [] = []",
        {"files":{"lib.lig":"print(\"lib\")"}, "error":1, "out":""},
    ),
    (
        "missing",
        "\nimport nowhere.lig",
        {"error":2, "out":"", "reason":"file not found"},
    ),
    (
        "cycle",
        "import sub/a.lig",
        {"files":{"sub/a.lig":"\nimport ../main.lig"}, "error":2, "where":"sub/a.lig", "out":"", "reason":"main.lig -> sub/a.lig -> main.lig"},
    ),
    (
        "foreign_syntax",
        "import sub/a.lig",
        {"files":{"sub/a.lig":"print(\"before\")\nvalue ="}, "error":2, "where":"sub/a.lig", "out":""},
    ),
    (
        "foreign_runtime",
        "import lib.lig\nfail()",
        {"files":{"lib.lig":"export function fail()\n    return 1 / 0"}, "error":2, "where":"lib.lig", "out":""},
    ),
    (
        "foreign_invalid_utf8",
        "import sub/a.lig",
        {"hex":{"sub/a.lig":"ff"}, "error":1, "where":"sub/a.lig", "out":""},
    ),
    (
        "foreign_bom",
        "import sub/a.lig",
        {"files":{"sub/a.lig":"﻿print(\"x\")"}, "error":1, "where":"sub/a.lig", "out":"", "reason":"BOM"},
    ),
]


class Stage4IndependentTests(unittest.TestCase):
    def check_case(self, source, case):
        if case.get("posix") and os.name != "posix":
            self.skipTest("requires POSIX argument bytes or symlinks")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / case.get("entry", "main.lig")
            paths = {
                **{name: content.encode("utf-8") for name, content in case.get("files", {}).items()},
                **{name: bytes.fromhex(content) for name, content in case.get("hex", {}).items()},
                entry.relative_to(root).as_posix(): (
                    source.replace("@ROOT@", root.as_posix()) + "\n"
                ).encode("utf-8"),
            }
            for name, data in paths.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            for name, target in case.get("links", {}).items():
                (root / name).symlink_to(target)
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join(
                [str(ROOT), *filter(None, [env.get("PYTHONPATH")])]
            )
            argv = case.get("args", [])
            if "argshex" in case:
                argv = [bytes.fromhex(arg) for arg in case["argshex"]]
            stdin = (
                bytes.fromhex(case["stdinhex"]) if "stdinhex" in case
                else case.get("stdin", "").encode("utf-8")
            )
            result = subprocess.run(
                [*COMMAND, str(entry), *argv],
                cwd=root, env=env, input=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT if case.get("combined") else subprocess.PIPE,
                timeout=30,
            )
            diagnostic = (result.stderr or b"").decode("utf-8", errors="replace")
            self.assertNotIn("Traceback", diagnostic)
            if "error" in case:
                self.assertEqual(result.returncode, 1, diagnostic)
                location = f"line {case['error']}"
                if case.get("where"):
                    location += f" in {case['where']}"
                self.assertRegex(diagnostic, rf"^Error: .+ \({re.escape(location)}\)(?:\n|$)")
                if case.get("reason"):
                    self.assertIn(case["reason"], diagnostic)
            else:
                self.assertEqual(result.returncode, case.get("code", 0), diagnostic)
                self.assertEqual(diagnostic, "")
            self.assertEqual(result.stdout, case.get("out", "").encode("utf-8"))
            for name, content in case.get("after", {}).items():
                self.assertEqual((root / name).read_bytes(), content.encode("utf-8"))

    def test_io(self):
        for name, source, case in IO_CASES:
            with self.subTest(case=name):
                self.check_case(source, case)

    def test_import_export(self):
        for name, source, case in MODULE_CASES:
            with self.subTest(case=name):
                self.check_case(source, case)

    @unittest.skipUnless(os.name == "posix", "requires POSIX FIFO and select")
    def test_output_is_flushed_on_each_call(self):
        # I13, changed by #57: stdout may be buffered unless it is a terminal, so
        # stdout is a pseudo-terminal here. A terminal turns "\n" into "\r\n".
        # Block at a file read, where neither input nor exit can flush stdout.
        import pty
        for name, expected in (("print", b"ready\r\n"), ("put", b"ready")):
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                os.mkfifo(root / "gate")
                entry = root / "main.lig"
                entry.write_text(f'{name}("ready")\nreadfile("gate")\n', encoding="utf-8")
                env = dict(os.environ)
                env.pop("PYTHONUNBUFFERED", None)
                env["PYTHONPATH"] = os.pathsep.join(
                    [str(ROOT), *filter(None, [env.get("PYTHONPATH")])]
                )
                master, slave = pty.openpty()
                try:
                    try:
                        process = subprocess.Popen(
                            [*COMMAND, str(entry)], cwd=root, env=env,
                            stdout=slave, stderr=subprocess.PIPE,
                        )
                    finally:
                        os.close(slave)
                    with process:
                        try:
                            received = bytearray()
                            deadline = time.monotonic() + 3
                            while len(received) < len(expected):
                                readable, _, _ = select.select(
                                    [master], [], [], max(0, deadline - time.monotonic())
                                )
                                self.assertTrue(readable, f"{name} buffered its output")
                                chunk = os.read(master, 64)
                                self.assertTrue(chunk, f"{name} closed stdout early")
                                received.extend(chunk)
                            self.assertEqual(received, expected)
                        finally:
                            if process.poll() is None:
                                process.kill()
                finally:
                    os.close(master)
