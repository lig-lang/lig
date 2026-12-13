"""まだ通らないテストの一覧と比べて、テストを実行する（#69）。

Rust 版は段階ごとに作るので、初めは言語に依存しないテストの多くが通らない。
この道具は、指定したテストを実行し、失敗したテストの名前を一覧と比べる。

    LIG_TEST_COMMAND=rust/target/release/lig \\
        timeout 300 python tests/known_failures.py rust/known-failures.txt test_cases test_examples

- 一覧にないテストが失敗したら、終了コード 1（新しく壊れた）。
- 一覧にあるテストが通ったら、終了コード 1（一覧から消し忘れている）。
- どちらもなければ、終了コード 0。

`--update` を付けると、比べずに、今の失敗で一覧を書き直す。

テストの名前は、`<モジュール>.<クラス>.<メソッド>` に、subTest の引数があれば
` [名前=値の repr, …]` を続けたものである（1行に収まる）。リポジトリの最上位で実行する。
"""

import argparse
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def name_of(test, subtest=None):
    name = test.id()
    if subtest is not None:
        params = getattr(subtest, "params", {})
        if params:
            name += " [" + ", ".join(f"{k}={v!r}" for k, v in sorted(params.items())) + "]"
    return name


class Collector(unittest.TestResult):
    """失敗したテストの名前と、通ったテストの名前を集める。"""

    def __init__(self):
        super().__init__()
        self.failed = {}
        self.passed = set()
        self.with_subtests = set()

    def _record_failure(self, name, err):
        # 理由は、例外の文の最初の行だけを示す（長い出力は切る）
        lines = str(err[1]).strip().splitlines() or [err[0].__name__]
        self.failed[name] = f"{err[0].__name__}: {lines[0][:200]}"

    def addFailure(self, test, err):
        self._record_failure(name_of(test), err)

    def addError(self, test, err):
        self._record_failure(name_of(test), err)

    def addSuccess(self, test):
        if test.id() not in self.with_subtests:
            self.passed.add(name_of(test))

    def addSubTest(self, test, subtest, err):
        self.with_subtests.add(test.id())
        if err is None:
            self.passed.add(name_of(test, subtest))
        else:
            self._record_failure(name_of(test, subtest), err)


def read_list(path):
    if not path.exists():
        return set()
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.add(line)
    return names


def write_list(path, names):
    header = (
        "# Rust 版でまだ通らないテスト（tests/known_failures.py、AGENTS.md）。\n"
        "# 段階ごとに減らす。通るようになったテストは、同じ PR で消す。\n"
    )
    path.write_text(header + "".join(f"{n}\n" for n in sorted(names)), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="まだ通らないテストの一覧と比べてテストを実行する")
    parser.add_argument("list", type=Path, help="まだ通らないテストの一覧のファイル")
    parser.add_argument("modules", nargs="+", help="実行するテストのモジュール（test_cases など）")
    parser.add_argument("--update", action="store_true", help="今の失敗で一覧を書き直す")
    opts = parser.parse_args(argv)

    sys.path.insert(0, str(TESTS))
    suite = unittest.defaultTestLoader.loadTestsFromNames(opts.modules)
    result = Collector()
    suite.run(result)

    failed = set(result.failed)
    if opts.update:
        write_list(opts.list, failed)
        print(f"wrote {len(failed)} names to {opts.list}")
        return 0

    known = read_list(opts.list)
    new = sorted(failed - known)
    fixed = sorted(known & result.passed)
    unknown = sorted(known - failed - result.passed)
    print(f"{len(result.passed)} passed, {len(failed)} failed ({len(failed & known)} known)")
    for name in new:
        print(f"NEW FAILURE: {name}\n    {result.failed[name]}")
    for name in fixed:
        print(f"NOW PASSES (remove it from {opts.list}): {name}")
    for name in unknown:
        print(f"NOT RUN (remove it from {opts.list}): {name}")
    return 1 if new or fixed or unknown else 0


if __name__ == "__main__":
    sys.exit(main())
