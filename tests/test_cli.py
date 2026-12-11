"""`python -m lig` でファイルを実行する。"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_file(source):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "main.lig")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        return subprocess.run(
            [sys.executable, "-m", "lig", path],
            cwd=ROOT, capture_output=True, encoding="utf-8",
        )


class CliTest(unittest.TestCase):
    def test_runs_program(self):
        r = run_file('print("こんにちは")\n')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "こんにちは\n")

    def test_error_stops_program(self):
        r = run_file('print("a")\nx = 1 / 0\nprint("b")\n')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "a\n")
        self.assertIn("Error", r.stderr)


if __name__ == "__main__":
    unittest.main()
