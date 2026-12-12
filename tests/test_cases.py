"""tests/cases/ の、言語に依存しない形のテストを実行する（#57）。

形式は tests/cases/README.md に書いた。処理系はコマンドとして起動するので、
LIG_TEST_COMMAND で python -m lig 以外の処理系も確かめられる。
"""

import os
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

CASES = Path(__file__).resolve().parent / "cases"
ROOT = CASES.parents[1]


def command():
    """処理系を起動するコマンド。相対パスで書いた実行ファイルは、テストを起動した場所を基準にする。

    各ケースはそのケースの置き場所で実行するので、`./lig-other` のような相対パスを
    そのまま渡すと見つからない。
    """
    cmd = shlex.split(os.environ.get("LIG_TEST_COMMAND", "")) or [sys.executable, "-m", "lig"]
    if os.sep in cmd[0] or (os.altsep and os.altsep in cmd[0]):
        cmd[0] = os.path.abspath(cmd[0])
    return cmd


COMMAND = command()
# 各ケースはその置き場所で実行するので、python -m lig が見つかるようにする。
ENV = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")])))


def read(path, default=b""):
    return path.read_bytes() if path.exists() else default


def find_cases():
    return sorted(CASES.rglob("*.lig"))


class CasesTest(unittest.TestCase):
    def test_cases(self):
        cases = find_cases()
        self.assertTrue(cases, "no cases found")
        for program in cases:
            name = program.relative_to(CASES).with_suffix("").as_posix()
            with self.subTest(case=name):
                self.check(program)

    def check(self, program):
        base = program.with_suffix("")
        args = shlex.split(read(base.with_suffix(".args")).decode("utf-8"))
        r = subprocess.run(
            [*COMMAND, program.name, *args],
            cwd=program.parent,
            input=read(base.with_suffix(".stdin")),
            capture_output=True,
            timeout=15,
            env=ENV,
        )
        shown = r.stderr.decode("utf-8", "replace")  # 失敗したときに示すためだけに使う
        # 標準出力はバイト単位で比べる（README）
        self.assertEqual(r.stdout, read(base.with_suffix(".stdout")), shown)
        error = base.with_suffix(".error")
        if error.exists():
            line = int(error.read_text(encoding="utf-8").strip())
            self.assertEqual(r.returncode, 1, shown)
            self.check_error_output(r.stderr, line)
        else:
            code = int(read(base.with_suffix(".exit"), b"0").decode("utf-8").strip())
            self.assertEqual(r.returncode, code, shown)
            self.assertEqual(r.stderr, read(base.with_suffix(".stderr")), shown)

    def check_error_output(self, stderr, line):
        """Error のときのエラー出力（仕様 8、README）。

        1行目は `Error: <内容> (line N)`。2行目からは、字下げした補足（読み方の候補など）
        だけを許す。処理系の内部の例外やトレースバックが出たら失敗にする。

        `<内容>` には利用者が書いた名前や文字列が入りうる（`no element named "Traceback"`）。
        そのため単語では判断せず、行の形で判断する。トレースバックは、字下げのない行
        （`Traceback (most recent call last):`、`ZeroDivisionError: …`、`thread 'main' panicked …`）
        か、Python の呼び出し元の行（`  File "…", line N`）を含むので、そこで見分ける。
        """
        try:
            text = stderr.decode("utf-8")
        except UnicodeDecodeError:
            self.fail(f"stderr is not UTF-8: {stderr!r}")
        lines = text.splitlines()
        self.assertTrue(lines, "nothing was written to stderr")
        self.assertRegex(lines[0], rf"^Error: .+ \(line {line}\):?$", text)
        for rest in lines[1:]:
            self.assertRegex(rest, r"^[ \t]+\S", f"unexpected line after the Error:\n{text}")
            self.assertNotRegex(rest, r'^[ \t]+File ".*", line \d+', f"a traceback after the Error:\n{text}")
        self.assertTrue(text.endswith("\n"), text)



class ErrorOutputCheckTest(unittest.TestCase):
    """check_error_output が、正しい Error とトレースバックを見分けること（#64 のレビュー）。"""

    def check(self, text, line=1):
        CasesTest("test_cases").check_error_output(text.encode("utf-8"), line)

    def test_accepts_lig_errors(self):
        self.check("Error: division by zero (line 1)\n")
        self.check('Error: no element named "Traceback" (line 1)\n')
        self.check('Error: no element named "  File \\"x\\", line 1" (line 1)\n')
        self.check("Error: unknown name prnt (line 1):\n  did you mean print?\n")
        self.check("Error: division by zero (line 2)\n", 2)

    def test_rejects_tracebacks(self):
        bad = [
            "Error: division by zero (line 1)\nTraceback (most recent call last):\n"
            '  File "x.py", line 1, in <module>\nZeroDivisionError: division by zero\n',
            'Error: division by zero (line 1)\n  File "x.py", line 1, in <module>\n',
            "Error: division by zero (line 1)\nthread 'main' panicked at src/main.rs:1:1\n",
            "Traceback (most recent call last):\nError: division by zero (line 1)\n",
            "Error: division by zero (line 2)\n",
            "Error: division by zero (line 1)",
        ]
        for text in bad:
            with self.subTest(text=text):
                with self.assertRaises(AssertionError):
                    self.check(text)


if __name__ == "__main__":
    unittest.main()
