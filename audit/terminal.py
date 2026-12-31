#!/usr/bin/env python3
"""疑似端末でキー入力を確かめる（Linux）。端末が要るため cases.json とは別に実行する。

使い方: python3 audit/terminal.py rust/target/debug/lig
"""
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 15
# 端末ソフトと同じく、Backspace で UTF-8 の1文字を消す設定。termios モジュールにはない。
IUTF8 = 0o40000
RAW = termios.ICANON | termios.ECHO | termios.ISIG

KEYS = """print("start")
loop true
    key = readkey()
    print("<" + key + ">")
    if key == "q"
        break
"""
INPUT = """print(readkey())
line = & input("name > ")
print("[" + line["value"] + "]")
print(readkey())
"""
MENU = """import "ui.lig"
print("result " + tostr(menu("題名", & ["一", "二", "三"])))
"""
STEP = """function add(num, num) as (a, b)
    c = a + b
    return c
total = 0
for i in [1 .. 2]
    total += add(i, 10)
put("half")
print(total)
"""
# 同じ名前のループ変数、フィールド、ファイルの変数。new は値がまだないフィールド。
STEP_NAMES = """object Box {
    function Box()
        item = 99
    public:
        num item
        num new
        function show()
            for item in [1 .. 2]
                print("used " + tostr(item))
            print("field " + tostr(item))
}
item = 97
new = 95
box = & Box()
box.show()
"""


class Terminal:
    def __init__(self, command, cwd):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(cwd)
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            os.execv(command[0], command)
        self.output = b""
        self.seen = 0
        self.closed = False
        settings = termios.tcgetattr(self.fd)
        settings[0] |= IUTF8
        termios.tcsetattr(self.fd, termios.TCSANOW, settings)
        self.flags = settings[3]

    def wait(self, ready, what):
        deadline = time.monotonic() + TIMEOUT
        while not ready():
            if time.monotonic() > deadline:
                raise AssertionError(f"{what} を待っても起きない: {self.output!r}")
            if self.closed:
                time.sleep(0.01)
            elif select.select([self.fd], [], [], 0.01)[0]:
                try:
                    self.output += os.read(self.fd, 4096)
                except OSError:
                    # プログラムが端末を閉じた。終了コードはこの少し後に読めるようになる。
                    self.closed = True

    def expect(self, text):
        text = text.encode()
        self.wait(lambda: text in self.output[self.seen:], repr(text.decode()))
        self.seen = self.output.index(text, self.seen) + len(text)

    def press(self, data):
        self.wait(lambda: not termios.tcgetattr(self.fd)[3] & termios.ICANON, "キーを待つ状態")
        assert not termios.tcgetattr(self.fd)[3] & RAW, "キーを待つ間に文字表示が残っている"
        os.write(self.fd, data)

    def restored(self):
        return termios.tcgetattr(self.fd)[3] == self.flags

    def finish(self, status):
        done = []

        def exited():
            if done:
                return True
            pid, code = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                done.append(os.waitstatus_to_exitcode(code))
            return bool(pid)

        self.wait(exited, "終了")
        assert done == [status], f"終了コードが {done[0]}: {self.output!r}"

    def close(self):
        os.close(self.fd)


def keys(terminal):
    terminal.expect("start")
    for data, name in [
        (b"\x1b[A", "up"), (b"\x1b[B", "down"), (b"\x1b[C", "right"), (b"\x1b[D", "left"),
        (b"\x1bOA", "up"), (b"\x1b[1;5B", "down"), (b"\x1b[3~", "delete"), (b"\x7f", "backspace"),
        (b"\x08", "backspace"), (b"\r", "enter"), (b"\n", "enter"), (b"\x1b", "esc"), (b" ", " "),
        ("あ".encode(), "あ"), ("😀".encode(), "😀"),
        # 名前のないキーと UTF-8 でないバイトは飛ばす
        (b"\t\x01\x1a\x1c\x00\x1bOP\x1b[H\x1b[15~\x1b[[A\x1bx\xc2\x85\xff\xed\xa0\x80a", "a"),
    ]:
        terminal.press(data)
        terminal.expect(f"<{name}>")
    # まとめて届いたキーは失われない
    terminal.press("x\x1b[Aい\rq".encode())
    for name in ["x", "up", "い", "enter", "q"]:
        terminal.expect(f"<{name}>")
    terminal.finish(0)


def input_after_key(terminal):
    terminal.press(b"k")
    terminal.expect("name > ")
    terminal.wait(terminal.restored, "端末の設定の復元")
    os.write(terminal.fd, "あx\x7f\x7fい\r".encode())
    terminal.expect("[い]")
    terminal.press(b"z")
    terminal.expect("z")
    terminal.finish(0)


def interrupt(terminal):
    terminal.expect("start")
    terminal.press(b"\x03")
    terminal.wait(terminal.restored, "端末の設定の復元")
    terminal.finish(-signal.SIGINT)


def end_of_file(terminal):
    terminal.expect("start")
    terminal.press(b"\x04a")
    terminal.expect("<a>")
    terminal.press(b"q")
    terminal.finish(0)


def menu(*presses, result):
    def check(terminal):
        terminal.expect("三\r\n\x1b[?7h")
        for data in presses:
            terminal.press(data)
            if data not in (b"\r", b"\x1b"):
                terminal.expect("\x1b[3A\x1b[?7l")
                terminal.expect("三")
        terminal.expect(f"result {result}")
        terminal.finish(0)
    return check


def step(terminal):
    for data, *shown in [
        (b"\r", "(line 4)"),
        (b"\r", "total = 0", "(line 5)"),
        (b"\x1b[C", "i = 1", "(line 6)"),
        (b"\r", "a = 1", "b = 10", "(line 2)"),
        (b"v", "c = 11", "(line 3)"),
        (b"\r", "a = 1", "b = 10", "c = 11", "total = 0"),
        # Enter では関数の中に入らない
        (b"\r", "i = 2", "total = 11", "(line 6)"),
        (b"\r", "total = 23", "(line 7)"),
        (b"\r", "half\r\n", "(line 8)"),
    ]:
        for text in shown:
            terminal.expect(text)
        terminal.press(data)
    terminal.expect("23")
    terminal.finish(0)


def step_from_line(terminal):
    terminal.expect("(line 2)")
    terminal.press(b"c")
    terminal.expect("half23")
    terminal.finish(0)
    assert terminal.output.count(b"(line ") == 1, f"c の後にも止まった: {terminal.output!r}"


def step_names(terminal):
    terminal.expect("(line 9)")
    terminal.press(b"v")
    terminal.expect("item = 1\r\n")
    terminal.press(b"\r")
    terminal.expect("used 1")
    terminal.expect("item = 2")
    terminal.expect("(line 9)")
    terminal.press(b"\r")
    terminal.expect("used 2")
    terminal.expect("item = 99")
    terminal.expect("(line 10)")
    terminal.press(b"c")
    terminal.expect("field 99")
    terminal.finish(0)
    for wrong in [b"new = 95", b"item = 97"]:
        assert wrong not in terminal.output, f"隠れている変数を表示した: {terminal.output!r}"


DOWN, UP = b"\x1b[B", b"\x1b[A"
CASES = [
    ("readkey が返すキー", KEYS, keys),
    ("readkey の後の input", INPUT, input_after_key),
    ("Ctrl+C", KEYS, interrupt),
    ("Ctrl+D は飛ばす", KEYS, end_of_file),
    ("menu で決定", MENU, menu(DOWN, DOWN, UP, b"\r", result=1)),
    ("menu を Esc で取り消し", MENU, menu(DOWN, b"\x1b", result=-1)),
]
# 直接実行だけにある
STEPS = [
    ("--step", STEP, ["--step"], step),
    ("--step 2", STEP, ["--step", "2"], step_from_line),
    ("--step で同じ名前の変数", STEP_NAMES, ["--step", "9"], step_names),
]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    lig = str(Path(sys.argv[1]).resolve())
    failed = 0
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copyfile(ROOT / "stdlib/ui.lig", root / "ui.lig")
        programs = {}
        runs = []
        for name, source, check in CASES:
            if source not in programs:
                program = root / f"case{len(programs)}.lig"
                program.write_text(source, encoding="utf-8")
                subprocess.run([lig, program, "--compile"], check=True)
                programs[source] = program
            program = programs[source]
            for label, command in [
                ("直接実行", [lig, str(program)]),
                ("--run", [lig, str(program), "--run"]),
                ("--compile", [str(program.with_suffix(".exe"))]),
            ]:
                runs.append((f"{name} ({label})", command, check))
        for index, (name, source, options, check) in enumerate(STEPS):
            program = root / f"step{index}.lig"
            program.write_text(source, encoding="utf-8")
            runs.append((name, [lig, str(program), *options], check))
        for name, command, check in runs:
            terminal = Terminal(command, root)
            try:
                check(terminal)
                assert terminal.restored(), "端末の設定が元に戻っていない"
                print(f"PASS {name}")
            except AssertionError as error:
                failed += 1
                print(f"FAIL {name}: {error}")
                try:
                    os.kill(terminal.pid, signal.SIGKILL)
                    os.waitpid(terminal.pid, 0)
                except (ProcessLookupError, ChildProcessError):
                    pass
            finally:
                terminal.close()
    print(f"SUMMARY failed={failed}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
