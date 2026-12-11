"""`python -m lig` でファイルを実行する。ファイルはバイト列のまま書いて渡す。"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ERROR_LINE = r"^Error: .+ \(line {}\)\n$"


def run_file(source):
    """source（str なら UTF-8 にする）をファイルに書き、lig で実行する。"""
    data = source.encode("utf-8") if isinstance(source, str) else source
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "main.lig")
        with open(path, "wb") as f:
            f.write(data)
        return subprocess.run(
            [sys.executable, "-m", "lig", path],
            cwd=ROOT, capture_output=True, encoding="utf-8",
        )


class CliTest(unittest.TestCase):
    def assertLigErrorAt(self, r, line, stdout=""):
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, stdout)
        self.assertRegex(r.stderr, ERROR_LINE.format(line))
        self.assertNotIn("Traceback", r.stderr)

    def test_runs_program(self):
        r = run_file('print("こんにちは")\n')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "こんにちは\n")

    def test_error_stops_program(self):
        r = run_file('print("a")\nx = 1 / 0\nprint("b")\n')
        self.assertLigErrorAt(r, 2, stdout="a\n")

    def test_crlf_is_newline(self):
        r = run_file(b'print("a")\r\nprint("b")\r\n')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "a\nb\n")

    def test_lone_cr_in_file_is_error(self):
        # #6 の再レビュー：テキストとして開くと単独の CR が LF に変わっていた。
        self.assertLigErrorAt(run_file(b'print("ok")\rprint("next")'), 1)
        self.assertLigErrorAt(run_file(b'print("ok")\nx = 1\r\n\rprint("next")\n'), 3)

    def test_invalid_utf8_is_error(self):
        # #6 の再レビュー：UnicodeDecodeError のトレースバックが出ていた。
        self.assertLigErrorAt(run_file(b"\xff"), 1)
        self.assertLigErrorAt(run_file(b'print("a")\nprint("\xe3\x81")\n'), 2)
        self.assertLigErrorAt(run_file(b'print("a")\n\n// \xc0\xaf\n'), 3)

    def test_deep_nesting_has_line_number(self):
        # #6 の再レビュー：(line N) が付いていなかった。
        deep = "(" * 100000 + "1" + ")" * 100000
        self.assertLigErrorAt(run_file(f'print("x")\nprint({deep})\n'), 2)
        self.assertLigErrorAt(run_file("x = " + "[" * 100000 + "]" * 100000), 1)


if __name__ == "__main__":
    unittest.main()
