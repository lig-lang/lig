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
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", "")) or [sys.executable, "-m", "lig"]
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
        stderr = r.stderr.decode("utf-8", "replace")
        self.assertEqual(r.stdout.decode("utf-8", "replace"),
                         read(base.with_suffix(".stdout")).decode("utf-8"), stderr)
        error = base.with_suffix(".error")
        if error.exists():
            line = int(error.read_text(encoding="utf-8").strip())
            self.assertEqual(r.returncode, 1, stderr)
            first = stderr.splitlines()[0] if stderr else ""
            self.assertRegex(first, rf"^Error: .+ \(line {line}\):?$")
        else:
            code = int(read(base.with_suffix(".exit"), b"0").decode("utf-8").strip())
            self.assertEqual(r.returncode, code, stderr)
            if not base.with_suffix(".stderr").exists():
                self.assertEqual(stderr, "")
            else:
                self.assertEqual(stderr, base.with_suffix(".stderr").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
