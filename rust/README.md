# lig の処理系（Rust 版）

#69 で作り直している処理系である。決まりは AGENTS.md の「Rust 版」にある。

## ビルドとテスト

`rust/` の中で実行する。Rust の版は `rust-toolchain.toml` で 1.100.0 に固定してあり、rustup が自動で入れる。CI は 1.100.0 で動かし、1.97.0 でもビルドとテストを行う。手元に 1.97.0 しかないときは、`RUSTUP_TOOLCHAIN=1.97.0` を付けて実行する（1.98 以降の機能は使わない。AGENTS.md）。

```
timeout 300 cargo fmt --check
timeout 300 cargo clippy --all-targets -- -D warnings
timeout 300 cargo test
timeout 300 cargo build --release
```

## 言語に依存しないテスト

リポジトリの最上位で実行する。`known-failures.txt` は、まだ通らないテストの一覧である。

```
LIG_TEST_COMMAND=rust/target/release/lig timeout 300 python tests/known_failures.py rust/known-failures.txt test_cases test_examples
```

一覧にないテストが失敗したときと、一覧にあるテストが通ったときに、終了コード 1 になる。段階を進めてテストが通るようになったら、`--update` を付けて実行し、一覧を書き直す。

## 差分テスト

同じプログラムを Python 版と Rust 版で動かし、標準出力・エラー出力・終了コードをバイト単位で比べる。Error の文も比べる。リポジトリの最上位で実行する。

```
timeout 300 python tests/difftest.py --candidate rust/target/release/lig --known rust/known-differences.txt
timeout 60 python tests/difftest.py --candidate rust/target/release/lig path/to/prog.lig
```

パスを渡さなければ、`tests/cases/` の全ケース、examples の読み込みだけの使い方、bench のプログラム（大きさは小さくする）を比べる。`known-differences.txt` は、まだ違ってよいプログラムの一覧である。使い方は known-failures.txt と同じで、`--update` で書き直す。

## 今できること

段階2の途中：

- 起動の形（`lig program.lig [引数…]`）と、ファイルの読み込み。
- 字句解析と構文解析（Python 版の lexer.py・parser.py を移したもの）。構文の Error は、Python 版と同じ文と行番号で出す。
- 実行前に作る表：名前を、組み込み・変数の置き場所の番号・記号の定数のどれかに変え、式を実行の手順にする（docs/performance.md の3章）。
- 実行：最上位の `=` と式の文、組み込みの演算子、数（64ビットの整数と double の実数）、str、ベクトル。
- 組み込みの関数：入出力（段階5）を除くもの。`pad` の表示幅は、Python 版と同じ表（`unicode/width.txt`）を使う。`"key":` には、今は組み込みの関数を渡せる（利用者の関数は段階3）。乱数は仕様10の手順（#59）で、同じ種なら Python 版と同じ並びになる。
- ベクトルと str は `Rc` で渡し、`x = append(x, …)`・`x = set(x, …)` では、ほかに同じ置き場所を使うものがなければその場で変える（docs/performance.md の5章）。
- 入れ子は、構文解析も実行も1万段を超えて動き、深すぎるときは Python 版と同じ文の Error にする（正確な段数は処理系ごとに違ってよい。#21 の B9）。

まだ作っていないもの（制御構文・関数・演算子の定義・入出力の関数・import）を使うプログラムは、実行せずに `running programs that use … is not implemented yet` を出して、終了コード 2 で終わる。
