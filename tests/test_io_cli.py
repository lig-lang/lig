"""`python -m lig` での入出力（仕様 9）。プログラムはファイルにして、別のプロセスで動かす。"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_in(directory, source, args=(), stdin=b""):
    """directory を作業場所として main.lig を書いて実行する。出力はバイト列で返す。"""
    with open(os.path.join(directory, "main.lig"), "wb") as f:
        f.write(source.encode("utf-8"))
    env = dict(os.environ, PYTHONPATH=ROOT)
    return subprocess.run(
        [sys.executable, "-m", "lig", "main.lig", *args],
        cwd=directory, input=stdin, capture_output=True, env=env,
    )


class IoCliTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = self._dir.name

    def tearDown(self):
        self._dir.cleanup()

    def test_spec_example_chapter9(self):
        with open(os.path.join(self.dir, "numbers.txt"), "wb") as f:
            f.write(b"\xef\xbb\xbf1.5\r\nabc\r\n2\r\n")
        r = run_in(self.dir, """\
// read numbers line by line and print the total
lines = readlines("numbers.txt")
if not lines["ok"]
    warn("could not read: " + lines["reason"])
    exit(1)

total = 0
for line in lines["value"]
    if cantodec(line)
        total = total + todec(line)
    else
        warn("skipped: " + line)

print("total: " + tostr(total))
""")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"total: 3.5\n", b"skipped: abc\n"))

    def test_paths_are_relative_to_working_directory(self):
        # #36 I1
        os.mkdir(os.path.join(self.dir, "sub"))
        r = run_in(self.dir, 'print(tostr(writefile("sub/o.txt", "x")))\nprint(tostr(exists("sub/o.txt")))')
        self.assertEqual(r.stdout, b"[\"ok\": true]\ntrue\n")
        with open(os.path.join(self.dir, "sub", "o.txt"), "rb") as f:
            self.assertEqual(f.read(), b"x")

    def test_args_and_exit(self):
        r = run_in(self.dir, "print(tostr(args()))\nexit(42)", args=["1", "二 三"])
        self.assertEqual(r.returncode, 42)
        self.assertEqual(r.stdout.decode(), '["1", "二 三"]\n')
        self.assertEqual(r.stderr, b"")

    def test_invalid_utf8_argument(self):
        # #36 I11
        if sys.platform.startswith("win"):
            self.skipTest("arguments are not bytes on Windows")
        r = run_in(self.dir, "print(tostr(count(args()[0])))\nprint(args()[0])", args=[b"a\xffb"])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.decode(), "3\na\ufffdb\n")

    def test_input_from_stdin(self):
        r = run_in(self.dir, 'name = input("name? ")\nprint("hi " + name["value"])', stdin="花子\r\n".encode())
        self.assertEqual(r.stdout.decode(), "name? hi 花子\n")

    def test_output_is_utf8(self):
        r = run_in(self.dir, 'put("é")\nwarn("ß")')
        self.assertEqual((r.stdout, r.stderr), ("é".encode(), "ß\n".encode()))

    def test_error_after_output_keeps_order(self):
        r = run_in(self.dir, 'put("a")\nwarn("w")\nx = 1 / 0')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, b"a")
        self.assertTrue(r.stderr.startswith(b"w\nError: "))


if __name__ == "__main__":
    unittest.main()


class ImportCliTest(unittest.TestCase):
    """別のファイルで起きた Error の書き方（#36 M4）。"""

    def test_error_in_imported_file(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "prog", "lib"))
            with open(os.path.join(d, "prog", "lib", "calc.lig"), "w") as f:
                f.write("export function f() as ()\n    return 1 / 0\n")
            with open(os.path.join(d, "prog", "main.lig"), "w") as f:
                f.write('import lib/calc.lig\nprint("a")\nf()\n')
            # 起動した場所ではなく、起動したファイルの場所からのパスで示す
            r = subprocess.run(
                [sys.executable, "-m", "lig", os.path.join("prog", "main.lig")],
                cwd=d, capture_output=True, env=dict(os.environ, PYTHONPATH=ROOT),
            )
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, b"a\n")
        self.assertEqual(r.stderr, b"Error: division by zero (line 2 in lib/calc.lig)\n")


@unittest.skipUnless(hasattr(os, "mkfifo"), "needs a FIFO")
class FlushTest(unittest.TestCase):
    """print・put・warn は呼び出すたびにすぐ出す（仕様 9、#36 I13）。

    出力の後で FIFO の読み込みを待たせ、その間に出力が届いているかを確かめる。
    """

    @staticmethod
    def env():
        # PYTHONUNBUFFERED があると、すぐ出さない誤りが隠れる
        env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
        env["PYTHONPATH"] = ROOT
        return env

    def check(self, call, stream, expected):
        import select
        with tempfile.TemporaryDirectory() as d:
            os.mkfifo(os.path.join(d, "gate"))
            with open(os.path.join(d, "main.lig"), "w") as f:
                f.write(f'{call}\nr = readfile("gate")\nprint(r["value"])\n')
            p = subprocess.Popen(
                [sys.executable, "-m", "lig", "main.lig"], cwd=d,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env(),
            )
            try:
                pipe = p.stdout if stream == "stdout" else p.stderr
                ready, _, _ = select.select([pipe], [], [], 10)
                self.assertTrue(ready, f"{call} was not written before waiting")
                self.assertEqual(os.read(pipe.fileno(), 100), expected)
                with open(os.path.join(d, "gate"), "w") as g:
                    g.write("done")
                out, _ = p.communicate(timeout=10)
                self.assertEqual(p.returncode, 0)
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()

    def test_print(self):
        self.check('print("ready")', "stdout", b"ready\n")

    def test_put(self):
        self.check('put("ready")', "stdout", b"ready")

    def test_warn(self):
        self.check('warn("ready")', "stderr", b"ready\n")
