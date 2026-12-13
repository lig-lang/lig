"""差分テスト：同じプログラムを2つの処理系で動かし、出力を比べる（#69）。

基準の処理系（既定は Python 版）と、比べる処理系（Rust 版など）で同じプログラムを
実行し、標準出力・エラー出力・終了コードがバイト単位で同じかを確かめる。
Error の文も比べる（#69：Error の文も Python 版と1文字違わずそろえる）。

    timeout 300 python tests/difftest.py --candidate rust/target/release/lig
    timeout 300 python tests/difftest.py --candidate rust/target/release/lig \\
        --known rust/known-differences.txt
    timeout 60 python tests/difftest.py --candidate rust/target/release/lig prog.lig

比べるプログラムは、パスを渡さなければ次のものである。

- `tests/cases/` の全ケース（`.stdin`・`.args` も使う）
- `examples/` の読み込みだけの使い方（下の EXAMPLES）
- `bench/programs/` の全プログラム（大きさは小さくする）

`--known` を渡すと、まだ違ってよいプログラムの一覧と比べる。一覧にないものが
違えば、また一覧にあるものが同じになれば、終了コード 1 になる。`--update` を
付けると、今の違いで一覧を書き直す。リポジトリの最上位で実行する。

処理系を起動できないときと、時間内に終わらないとき（`--timeout`、既定 15 秒）は、
出力の違いとは分けて「動かせなかった」とし、どちらの処理系で起きても、一覧に
あっても、`--update` を付けても、終了コード 1 にする（一覧は書き直さない）。
起動できないのは処理系の指定の誤りなので、最初の1本で止める。
"""

import argparse
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "cases"
BENCH = ROOT / "bench" / "programs"
TIMEOUT = 15

# examples の、ファイルを書かない使い方（名前、引数、標準入力のファイル）。
# リポジトリの最上位で実行する（examples/README.md の実行例と同じ）。
EXAMPLES = [
    ("wordcount", ["examples/wordcount/wordcount.lig", "examples/wordcount/sample.txt", "10"], None),
    ("wordcount-not-a-number", ["examples/wordcount/wordcount.lig", "examples/wordcount/sample.txt", "ten"], None),
    ("wordcount-missing-file", ["examples/wordcount/wordcount.lig", "examples/wordcount/no-such-file.txt"], None),
    ("kakeibo-summary", ["examples/kakeibo/kakeibo.lig", "summary", "examples/kakeibo/ledger.csv"], None),
    ("guess", ["examples/guess/guess.lig", "7"], "examples/guess/sample-input.txt"),
    ("guess-real-seed", ["examples/guess/guess.lig", "5.0"], None),
]

# bench のプログラムに渡す大きさ。速さではなく出力を比べるので、小さくする。
BENCH_SIZE = "50"
# 素朴な再帰の fib は、大きさに対して指数関数的に遅いので、さらに小さくする
# （50 では Python 版が 15 秒で終わらない）。
BENCH_SIZES = {"fib": "20"}


@dataclass
class Program:
    name: str  # 一覧に書く名前
    args: list  # 処理系のコマンドの後ろに付ける引数
    cwd: Path
    stdin: bytes = b""
    env: dict = field(default_factory=dict)


def parse_command(text):
    """コマンドを分け、相対パスで書いた実行ファイルは、起動した場所を基準にする。"""
    cmd = shlex.split(text)
    if os.sep in cmd[0] and not os.path.isabs(cmd[0]):
        cmd[0] = os.path.abspath(cmd[0])
    return cmd


def read(path):
    return path.read_bytes() if path.exists() else b""


def default_programs():
    programs = []
    for lig in sorted(CASES.rglob("*.lig")):
        base = lig.with_suffix("")
        args = shlex.split(read(base.with_suffix(".args")).decode("utf-8"))
        name = "cases/" + lig.relative_to(CASES).with_suffix("").as_posix()
        programs.append(Program(name, [lig.name, *args], lig.parent, read(base.with_suffix(".stdin"))))
    for name, args, stdin in EXAMPLES:
        programs.append(Program("examples/" + name, args, ROOT, read(ROOT / stdin) if stdin else b""))
    for lig in sorted(BENCH.glob("*.lig")):
        args = [] if lig.stem == "startup" else [BENCH_SIZES.get(lig.stem, BENCH_SIZE)]
        programs.append(Program("bench/" + lig.stem, [str(lig), *args], ROOT))
    return programs


def given_programs(paths):
    programs = []
    for p in paths:
        path = Path(p).resolve()
        if path.is_dir():
            files = sorted(path.rglob("*.lig"))
        else:
            files = [path]
        for lig in files:
            programs.append(Program(str(lig.relative_to(Path.cwd()) if lig.is_relative_to(Path.cwd()) else lig),
                                    [lig.name], lig.parent))
    return programs


@dataclass
class Outcome:
    stdout: bytes
    stderr: bytes
    code: int | None  # 終了コード（動かせなかったときは None）
    failure: str | None = None  # 動かせなかった理由（"timeout …" か "cannot start …"）


class CannotStart(Exception):
    """処理系を起動できない。処理系の指定の誤りなので、比べるのをやめる。"""


def run(command, program, timeout=TIMEOUT):
    env = dict(os.environ, **program.env)
    # Python 版は、どの場所からでも python -m lig で起動できるようにする。
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")]))
    try:
        r = subprocess.run([*command, *program.args], cwd=program.cwd, input=program.stdin,
                           capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return Outcome(b"", b"", None, f"timeout after {timeout:g} s")
    except OSError as e:
        raise CannotStart(f"cannot start {shlex.join(command)}: {e}") from None
    return Outcome(r.stdout, r.stderr, r.returncode)


def broken(ref, cand):
    """どちらかを動かせなかったときの説明の並び。動かせたなら空。"""
    return [f"{side}: {o.failure}" for side, o in (("reference", ref), ("candidate", cand)) if o.failure]


def first_difference(a, b):
    """2つのバイト列で、最初に違う行を短く示す。"""
    la, lb = a.splitlines(keepends=True), b.splitlines(keepends=True)
    for i in range(max(len(la), len(lb))):
        x = la[i] if i < len(la) else b"<none>"
        y = lb[i] if i < len(lb) else b"<none>"
        if x != y:
            return f"line {i + 1}: reference {x[:120]!r}, candidate {y[:120]!r}"
    return "same lines"


def compare(ref, cand):
    """違いの説明の並び。同じなら空。"""
    problems = []
    if ref.code != cand.code:
        problems.append(f"exit code: reference {ref.code}, candidate {cand.code}")
    if ref.stdout != cand.stdout:
        problems.append("stdout " + first_difference(ref.stdout, cand.stdout))
    if ref.stderr != cand.stderr:
        problems.append("stderr " + first_difference(ref.stderr, cand.stderr))
    return problems


def read_list(path):
    if path is None or not path.exists():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")}


def write_list(path, names):
    header = (
        "# Python 版と出力がまだ違ってよいプログラム（tests/difftest.py、AGENTS.md）。\n"
        "# 段階ごとに減らす。同じになったプログラムは、同じ PR で消す。\n"
    )
    path.write_text(header + "".join(f"{n}\n" for n in sorted(names)), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="2つの処理系で同じプログラムを動かし、出力を比べる")
    parser.add_argument("paths", nargs="*", help="比べる .lig ファイルかディレクトリ（なければ既定の一式）")
    parser.add_argument("--candidate", required=True, help="比べる処理系を起動するコマンド")
    parser.add_argument("--reference", default=f"{shlex.quote(sys.executable)} -m lig",
                        help="基準の処理系を起動するコマンド（既定は Python 版）")
    parser.add_argument("--known", type=Path, help="まだ違ってよいプログラムの一覧")
    parser.add_argument("--update", action="store_true", help="今の違いで --known の一覧を書き直す")
    parser.add_argument("--timeout", type=float, default=TIMEOUT,
                        help=f"1本のプログラムを待つ秒数（既定 {TIMEOUT}）")
    opts = parser.parse_args(argv)
    if opts.update and opts.known is None:
        parser.error("--update needs --known")

    reference = parse_command(opts.reference)
    candidate = parse_command(opts.candidate)
    programs = given_programs(opts.paths) if opts.paths else default_programs()

    different = {}
    failures = {}  # 動かせなかったもの。一覧や --update に関係なく失敗にする
    try:
        for program in programs:
            ref = run(reference, program, opts.timeout)
            cand = run(candidate, program, opts.timeout)
            if problems := broken(ref, cand):
                failures[program.name] = problems
            elif problems := compare(ref, cand):
                different[program.name] = problems
    except CannotStart as e:
        print(f"ERROR: {e}")
        return 1

    same = len(programs) - len(different) - len(failures)
    print(f"{len(programs)} programs, {same} same, {len(different)} different, {len(failures)} not run to the end")
    for name in sorted(failures):
        print(f"FAILED TO RUN: {name}")
        for problem in failures[name]:
            print(f"    {problem}")
    if opts.update:
        if failures:
            print(f"did not write {opts.known}: some programs could not be run to the end")
            return 1
        write_list(opts.known, set(different))
        print(f"wrote {len(different)} names to {opts.known}")
        return 0

    known = read_list(opts.known)
    names = {p.name for p in programs}
    failed = bool(failures)
    for name in sorted(different):
        if name in known:
            continue
        failed = True
        print(f"DIFFERENT: {name}")
        for problem in different[name]:
            print(f"    {problem}")
    for name in sorted(known & names - set(different) - set(failures)):
        failed = True
        print(f"NOW SAME (remove it from {opts.known}): {name}")
    if opts.known is not None and not opts.paths:
        for name in sorted(known - names):
            failed = True
            print(f"NOT RUN (remove it from {opts.known}): {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
