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

    def known_list(self, directory, prog):
        """prog を、まだ違ってよいプログラムとして一覧に書く。"""
        known = Path(directory) / "known.txt"
        bad = wrapper(directory, f'{PYTHON} "$@"; exit 3')
        self.assertEqual(self.run_tool("--candidate", bad, "--known", str(known), "--update", prog)[0], 0)
        self.assertEqual(len(difftest.read_list(known)), 1)
        return known

    def test_candidate_that_cannot_start_fails_even_if_listed(self):
        # ChatGPT Work のレビュー（#74）の再現：一覧にあっても、起動できなければ失敗
        with tempfile.TemporaryDirectory() as d:
            prog = self.program(d, 'print("a")\n')
            known = self.known_list(d, prog)
            missing = str(Path(d) / "no-such-lig")
            code, out = self.run_tool("--candidate", missing, "--known", str(known), prog)
            self.assertEqual(code, 1, out)
            self.assertIn("ERROR: cannot start", out)
            code, out = self.run_tool("--candidate", missing, "--known", str(known), "--update", prog)
            self.assertEqual(code, 1, out)
            self.assertEqual(len(difftest.read_list(known)), 1)  # 一覧は書き直さない

    def test_both_sides_that_cannot_start_are_not_the_same(self):
        # ChatGPT Work のレビュー（#74）の再現：両側が同じく起動できなくても「同じ」にしない
        with tempfile.TemporaryDirectory() as d:
            prog = self.program(d, 'print("a")\n')
            missing = str(Path(d) / "no-such-lig")
            code, out = self.run_tool("--reference", missing, "--candidate", missing, prog)
            self.assertEqual(code, 1, out)
            self.assertIn("ERROR: cannot start", out)
            self.assertNotIn("1 same", out)
            # 基準の処理系だけが起動できないときも同じ
            code, out = self.run_tool("--reference", missing, "--candidate", PYTHON, prog)
            self.assertEqual(code, 1, out)

    def test_timeout_fails_even_if_listed_or_on_both_sides(self):
        # ChatGPT Work のレビュー（#74）の再現：両側とも時間内に終わらなくても「同じ」にしない
        with tempfile.TemporaryDirectory() as d:
            prog = self.program(d, 'print("a")\n')
            known = self.known_list(d, prog)
            slow = wrapper(d, 'echo partial; sleep 5')
            for args in (
                ("--candidate", slow),
                ("--candidate", slow, "--known", str(known)),
                ("--reference", slow, "--candidate", slow),
                ("--reference", slow, "--candidate", slow, "--known", str(known)),
            ):
                with self.subTest(args=args):
                    code, out = self.run_tool(*args, "--timeout", "0.5", prog)
                    self.assertEqual(code, 1, out)
                    self.assertIn("FAILED TO RUN", out)
                    self.assertIn("timeout after 0.5 s", out)
                    self.assertIn("0 same", out)
                    self.assertNotIn("NOW SAME", out)
            code, out = self.run_tool("--candidate", slow, "--known", str(known), "--update",
                                      "--timeout", "0.5", prog)
            self.assertEqual(code, 1, out)
            self.assertIn("did not write", out)
            self.assertEqual(len(difftest.read_list(known)), 1)  # 一覧は書き直さない

    def test_default_programs(self):
        names = {p.name for p in difftest.default_programs()}
        self.assertIn("examples/guess", names)
        self.assertIn("bench/fib", names)
        self.assertTrue(any(n.startswith("cases/numbers/") for n in names))

    def test_default_programs_finish_in_time(self):
        # 基準の Python 版が時間内に終わる大きさにしてある（fib は 50 では終わらない）
        fib = next(p for p in difftest.default_programs() if p.name == "bench/fib")
        self.assertEqual(fib.args[1:], ["20"])


if __name__ == "__main__":
    unittest.main()
