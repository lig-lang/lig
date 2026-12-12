"""examples/ の3本を、README に書いたとおりリポジトリの最上位から実行して確かめる。

期待する出力は examples/ の中の expected-*.txt に置く。プログラムの出力を
わざと変えたときは、README の実行例で出力を作り直して、そのファイルも直す。

LIG_TEST_COMMAND で、python -m lig 以外のコマンドを選べる（独立テストと同じ）。
"""

import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", "")) or [sys.executable, "-m", "lig"]


def run_example(*args, stdin=b""):
    """リポジトリの最上位をカレントディレクトリにして実行する（入出力のパスの基準、仕様 9）。"""
    return subprocess.run(
        [*COMMAND, *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        timeout=120,
    )


def expected(path):
    return (EXAMPLES / path).read_bytes()


class ExamplesTest(unittest.TestCase):
    def assertSucceeds(self, r, stdout):
        self.assertEqual(r.stderr.decode("utf-8"), "")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.decode("utf-8"), stdout.decode("utf-8"))

    def test_wordcount(self):
        r = run_example("examples/wordcount/wordcount.lig", "examples/wordcount/sample.txt")
        self.assertSucceeds(r, expected("wordcount/expected-output.txt"))

    def test_wordcount_explicit_limit(self):
        # README の実行例どおり、件数 10 を明示しても既定値と同じ出力になる
        r = run_example("examples/wordcount/wordcount.lig", "examples/wordcount/sample.txt", "10")
        self.assertSucceeds(r, expected("wordcount/expected-output.txt"))

    def test_wordcount_limit_not_a_number(self):
        r = run_example("examples/wordcount/wordcount.lig", "examples/wordcount/sample.txt", "ten")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout.decode("utf-8"), "")
        self.assertIn("LIMIT must be a whole number: ten", r.stderr.decode("utf-8"))

    def test_wordcount_missing_file(self):
        r = run_example("examples/wordcount/wordcount.lig", "examples/wordcount/no-such-file.txt")
        self.assertEqual(r.returncode, 1)
        self.assertIn("file not found", r.stderr.decode("utf-8"))

    def test_kakeibo_summary(self):
        r = run_example("examples/kakeibo/kakeibo.lig", "summary", "examples/kakeibo/ledger.csv")
        self.assertSucceeds(r, expected("kakeibo/expected-summary.txt"))

    def test_kakeibo_report_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.txt"
            r = run_example(
                "examples/kakeibo/kakeibo.lig", "summary", "examples/kakeibo/ledger.csv", str(report)
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(report.read_bytes(), expected("kakeibo/expected-summary.txt"))

    def test_kakeibo_add_then_summary_with_zero_spending(self):
        # #40 のレビュー：支出0円の台帳で summary が0除算で止まらないこと
        with tempfile.TemporaryDirectory() as tmp:
            ledger = str(Path(tmp) / "zero-ledger.csv")
            r = run_example(
                "examples/kakeibo/kakeibo.lig", "add", ledger, "2026-12-01", "food", "lunch", "0"
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(
                Path(ledger).read_text(encoding="utf-8"),
                "date,category,item,amount\n2026-12-01,food,lunch,0\n",
            )
            r = run_example("examples/kakeibo/kakeibo.lig", "summary", ledger)
            self.assertEqual(r.stderr.decode("utf-8"), "")
            self.assertEqual(r.returncode, 0)
            self.assertIn("food", r.stdout.decode("utf-8"))

    def test_guess(self):
        r = run_example(
            "examples/guess/guess.lig", "7", stdin=expected("guess/sample-input.txt")
        )
        self.assertSucceeds(r, expected("guess/expected-output.txt"))


if __name__ == "__main__":
    unittest.main()
