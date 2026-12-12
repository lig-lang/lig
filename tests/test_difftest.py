"""tests/difftest.py（差分テスト）のテスト（#69）。"""

import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

import difftest

PYTHON = f"{sys.executable} -m lig"


def wrapper(directory, body):
    """Python 版を起動し、出力を body のとおりに変える仮の処理系。"""
    path = Path(directory) / "candidate"
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


@unittest.skipUnless(os.name == "posix", "needs /bin/sh")
class DiffTestTest(unittest.TestCase):
    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = difftest.main(list(args))
        return code, out.getvalue()

    def program(self, directory, source):
        path = Path(directory) / "prog.lig"
        path.write_text(source, encoding="utf-8")
        return str(path)

    def test_same_implementation_has_no_differences(self):
        with tempfile.TemporaryDirectory() as d:
            prog = self.program(d, 'print("a")\nx = 1 / 0\n')
            code, out = self.run_tool("--candidate", PYTHON, prog)
        self.assertEqual(code, 0, out)
        self.assertIn("1 same, 0 different", out)

    def test_detects_stdout_stderr_and_exit_code(self):
        cases = {
            "stdout": f'{PYTHON} "$@"; code=$?; echo extra; exit $code',
            "stderr": f'{PYTHON} "$@"; code=$?; echo extra >&2; exit $code',
            "exit code": f'{PYTHON} "$@"; exit 3',
        }
        for what, body in cases.items():
            with self.subTest(what=what), tempfile.TemporaryDirectory() as d:
                prog = self.program(d, 'print("a")\n')
                code, out = self.run_tool("--candidate", wrapper(d, body), prog)
                self.assertEqual(code, 1, out)
                self.assertIn("DIFFERENT", out)
                self.assertIn(what, out)

    def test_error_text_must_match(self):
        # Error の文も1文字違わずそろえる（#69）
        with tempfile.TemporaryDirectory() as d:
            prog = self.program(d, "x = 1 / 0\n")
            body = f'{PYTHON} "$@" 2>/dev/null; code=$?; echo "Error: divided by zero (line 1)" >&2; exit $code'
            code, out = self.run_tool("--candidate", wrapper(d, body), prog)
        self.assertEqual(code, 1, out)
        self.assertIn("stderr line 1", out)

    def test_known_list(self):
        with tempfile.TemporaryDirectory() as d:
            prog = self.program(d, 'print("a")\n')
            known = Path(d) / "known.txt"
            bad = wrapper(d, f'{PYTHON} "$@"; exit 3')
            self.assertEqual(self.run_tool("--candidate", bad, "--known", str(known), "--update", prog)[0], 0)
            listed = difftest.read_list(known)
            self.assertEqual(len(listed), 1)
            code, out = self.run_tool("--candidate", bad, "--known", str(known), prog)
            self.assertEqual(code, 0, out)
            # 同じになったのに一覧に残っていれば失敗
            code, out = self.run_tool("--candidate", PYTHON, "--known", str(known), prog)
            self.assertEqual(code, 1, out)
            self.assertIn("NOW SAME", out)

    def test_default_programs(self):
        names = {p.name for p in difftest.default_programs()}
        self.assertIn("examples/guess", names)
        self.assertIn("bench/fib", names)
        self.assertTrue(any(n.startswith("cases/numbers/") for n in names))


if __name__ == "__main__":
    unittest.main()
