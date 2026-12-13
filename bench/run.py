"""lig の処理系の速さを測る。

使い方（リポジトリの最上位で）:

    python bench/run.py
    python bench/run.py --command "python -m lig" --repeat 5
    python bench/run.py --only fib,memo --json result.json
    python bench/run.py --command rust/target/release/lig --list benchmarks-large.txt

--command には処理系を起動するコマンドを渡す。プログラムのパスと大きさが、
その後ろに引数として付く。どの言語で書いた処理系でも、同じ形で測れる。

benchmarks.txt に書いた各プログラムを、小さい大きさと大きい大きさで実行し、
それぞれ --repeat 回のうちの中央値を記録する。出力は expected.txt の
SHA-256 と比べ、違えば「出力が違う」と示す（速くても誤りなら意味がないため）。
"""

import argparse
import hashlib
import json
import shlex
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read_benchmarks(list_file="benchmarks.txt"):
    items = []
    for line in (HERE / list_file).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, small, large = line.split()
        items.append((name, int(small), int(large)))
    return items


def read_expected():
    expected = {}
    path = HERE / "expected.txt"
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, size, digest = line.split()
        expected[(name, int(size))] = digest
    return expected


def run_once(command, name, size, timeout):
    program = HERE / "programs" / f"{name}.lig"
    args = [*command, str(program)] + ([] if name == "startup" else [str(size)])
    start = time.perf_counter()
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None, None, "timeout"
    elapsed = time.perf_counter() - start
    if r.returncode != 0:
        message = r.stderr.decode("utf-8", "replace").strip().splitlines()
        return elapsed, None, f"exit {r.returncode}: {message[-1] if message else ''}"
    return elapsed, hashlib.sha256(r.stdout).hexdigest(), None


def measure(command, name, size, repeat, timeout, expected):
    times, problem = [], None
    want = expected.get((name, size))
    if want is None:
        # 正しい出力が分からない設定は、測っても比べられないので失敗として示す
        problem = "no expected output"
    for _ in range(repeat if want is not None else 0):
        elapsed, digest, error = run_once(command, name, size, timeout)
        if error:
            problem = error
            break
        if digest != want:
            problem = "wrong output"
            break
        times.append(elapsed)
    return {
        "name": name,
        "size": size,
        "median": statistics.median(times) if times and not problem else None,
        "runs": times,
        "problem": problem,
    }


def growth(small, large, startup):
    """大きさを変えたときの時間の比。起動の時間を引いてから比べる。"""
    if small["median"] is None or large["median"] is None:
        return None
    a = small["median"] - startup
    b = large["median"] - startup
    if a <= 0.005:  # 起動の時間とほとんど変わらないときは、比に意味がない
        return None
    return b / a


def main():
    parser = argparse.ArgumentParser(description="lig の処理系の速さを測る")
    parser.add_argument("--command", default=f"{shlex.quote(sys.executable)} -m lig",
                        help="処理系を起動するコマンド（既定は python -m lig）")
    parser.add_argument("--repeat", type=int, default=3, help="1つの大きさを実行する回数")
    parser.add_argument("--timeout", type=float, default=15, help="1回の実行の上限（秒）")
    parser.add_argument("--only", default="", help="測るプログラムの名前（コンマ区切り）")
    parser.add_argument("--json", help="結果を JSON で書くファイル")
    parser.add_argument("--list", default="benchmarks.txt",
                        help="測るプログラムと大きさの一覧（bench/ の中のファイル。既定は benchmarks.txt）")
    opts = parser.parse_args()
    if opts.repeat < 1:
        parser.error("--repeat must be at least 1")
    if opts.timeout <= 0:
        parser.error("--timeout must be positive")

    command = shlex.split(opts.command)
    expected = read_expected()
    only = {s for s in opts.only.split(",") if s}
    benchmarks = read_benchmarks(opts.list)
    unknown = only - {name for name, _, _ in benchmarks}
    if unknown:
        parser.error("unknown benchmark: " + ", ".join(sorted(unknown)))
    results = []

    startup = measure(command, "startup", 0, opts.repeat, opts.timeout, expected)
    startup_time = startup["median"] or 0.0
    results.append(startup)
    print(f"{'name':<10}{'size':>10}{'time (s)':>12}{'growth':>10}  note")
    print(f"{'startup':<10}{'':>10}{startup_time:>12.3f}{'':>10}  {startup['problem'] or ''}")

    for name, small_size, large_size in benchmarks:
        if name == "startup" or (only and name not in only):
            continue
        small = measure(command, name, small_size, opts.repeat, opts.timeout, expected)
        large = measure(command, name, large_size, opts.repeat, opts.timeout, expected)
        results += [small, large]
        ratio = growth(small, large, startup_time)
        for r, g in ((small, None), (large, ratio)):
            shown = f"{r['median']:.3f}" if r["median"] is not None else "-"
            gshown = f"{g:.2f}" if g is not None else ""
            print(f"{name:<10}{r['size']:>10}{shown:>12}{gshown:>10}  {r['problem'] or ''}")

    if opts.json:
        Path(opts.json).write_text(json.dumps({"command": opts.command, "results": results},
                                              ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if any(r["problem"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
