# lig 開発の決まり

このリポジトリで作業する AI（Claude、ChatGPT Work など）が守る決まり。作業を始める前に必ず読む。

## 資料

- 仕様の正本は [docs/spec.md](docs/spec.md) である。仕様はここ1か所だけに置く。
- エディタが警告する決まりは [docs/editor.md](docs/editor.md) にある。
- 設計の経緯は設計者の Notion にある。実装に必要なことはすべて docs/ に書かれている前提で作業する。

## 役割

- **設計者**：仕様を決める。方向は Issue で示す。
- **Claude**：実装を担当する。
- **ChatGPT Work**：PR の独立レビューと、仕様だけを読んで書くテストを担当する。テストを書くときは実装を見ない。
- 役割は固定しない。入れ替えるときは Issue に記録する。

## 仕様の扱い

- 仕様にない動きを勝手に決めない。疑問や矛盾を見つけたら、Issue に選択肢・影響・推奨案を書いて設計者に判断を求め、ほかの作業を進める。
- 普段の使い方では起きない端の場合（権限、OS の特殊なファイル、極端なパスなど）は、仕様で決めず、処理系ごとに違ってよいものとして扱う。ただし、Python の内部の例外（Traceback）を出したり、処理系が落ちたりせず、lig の Error か正常な結果になることだけは守る。こうした場合を見つけたときは、Issue にせず、PR のコメントや作業の報告に書くだけでよい。仕様の方針に関わると判断したときだけ Issue にする（#100）。
- 仕様の変更は設計者の判断を得てから docs/spec.md に反映する。
- 担当外の実装には、合意なしに着手しない。

## 実装の方針

処理系は2つある。Python 版（`lig/`）と Rust 版（`rust/`）である。仕様・テスト・bench・examples は2つで共有する（#69）。

### Python 版

- Python（CPython 3.15、最新の安定版）で書く。
- Rust 版ができた後も、「正しい答えを出す処理系」として残す。Rust 版の出力は、Python 版と比べて確かめる。
- 字句解析・構文解析・実行を分ける。実行は構文木をたどる形である。
- 数（num）は、整数を Python の int（64ビットの範囲を確かめる）、実数を Python の float（IEEE 754 の double）で表す。

### Rust 版（#69）

- `rust/` に置く Cargo のパッケージで、実行ファイルの名前は `lig` とする。起動の形は `lig program.lig [引数…]` である。
- Rust の版は `rust/rust-toolchain.toml` で 1.100.0 に固定し、CI はこの版で動かす。edition は 2024 とする。版を上げるときは、それだけの PR にする。
- 手元の環境では 1.97.0 しか使えないことがある。どちらでも動くよう、1.98 以降で入った言語の機能と標準ライブラリの関数は使わない。`rust/Cargo.toml` の `rust-version = "1.97"` により、clippy が新しい関数の使用を警告する。CI でも 1.97.0 でビルドとテストを行って確かめる。手元で 1.97.0 を使うときは、`RUSTUP_TOOLCHAIN` で版を指す（例：`RUSTUP_TOOLCHAIN=1.97.0 timeout 300 cargo test`）。
- 標準ライブラリだけで書く。外部の crate と `unsafe` は、Issue で合意してから使う。
- 出力（標準出力・エラー出力・終了コード）は、Python 版と1文字違わずそろえる。Error の文も同じである。Python 版と仕様の文が食い違うのを見つけたら、どちらにも合わせず、Issue にまとめる。
- 処理系ごとに違ってよいもの（実行の深さや括弧の入れ子の深さの限界など）は、Python 版とそろえなくてよい。仕様の「少なくとも1万段までは動く」を守り、超えたときの Error の文だけをそろえる。差分テストでも、限界の境目そのものは比べない。
- #69 の段階の順に進める。1つの段階の PR が main に入ってから、次の段階に進み、PR を長く積み重ねない。
  1. 土台と CI、差分テストの仕組み
  2. 数・str・ベクトル・`print`（実行前に作る表と、必要なときだけ写す仕組みを含む）
  3. 制御構文と関数
  4. 演算子の定義
  5. 入出力と import
  6. bench で比べ、docs/performance.md に書く
- `rust/known-failures.txt` には、Rust 版でまだ通らないテストの名前を置く。段階ごとに減らす。通るようになったテストは、同じ PR で一覧から消す（CI は、一覧にないテストが失敗しても、一覧にあるテストが通っても失敗する）。
- コマンドには timeout を付ける（ビルドとテストは 300 秒を目安とする）。`rust/` の中で次を実行する。
  - `timeout 300 cargo fmt --check`
  - `timeout 300 cargo clippy --all-targets -- -D warnings`
  - `timeout 300 cargo test`
  - `timeout 300 cargo build --release`
- Rust 版の出力は、差分テスト（`tests/difftest.py`）で Python 版と比べる。まだ違ってよいプログラムは `rust/known-differences.txt` に置き、`rust/known-failures.txt` と同じく段階ごとに減らす。例：`timeout 300 python tests/difftest.py --candidate rust/target/release/lig --known rust/known-differences.txt`。
- Rust 版で言語に依存しないテストと examples を動かすときは、リポジトリの最上位で `LIG_TEST_COMMAND` に実行ファイルを指す。例：`LIG_TEST_COMMAND=rust/target/release/lig timeout 60 python -m unittest tests/test_cases.py`。

### 作り直しの間の決まり（#69）

- 仕様を凍結する。新しい機能や仕様の変更は入れない。
- 仕様の穴は Issue にまとめる。判断が出たら、仕様・Python 版・Rust 版を同じ PR の流れでそろえる。

### テスト

- テストは `tests/` に置く。仕様の各項目の例をテストにする。
- 新しいテストは、できるだけ言語に依存しない形（`tests/cases/`。形式は tests/cases/README.md）で書く。Python の関数を直接呼ぶテストは、Rust 版には使えない。
- lig の処理系やテストを実行するコマンドには、終わらない処理で長く止まらないよう、timeout を付ける（1本のプログラムは 15 秒、全テストは 60 秒を目安とする）。例：`timeout 15 python -m lig prog.lig`、`timeout 60 python -m unittest discover -s tests`。

## GitHub の運用

- ブランチは `main` と作業ブランチだけを使う。作業ブランチの名前は `claude/…`、`chatgpt/…` のように担当を先頭に付ける。
- PR は小さく分ける。目的・変更点・テストのコマンドと結果・未検証のことを書く。
- PR は、書いた本人とは別の AI の独立レビューを受けてからマージする。同じ GitHub アカウントで正式な承認ができないときは、PR のコメントに AI 名、対象のコミット SHA、実行したテストと結果、合否を書く。
- 新しい差分が加わったら、前のレビューは古くなったものとして確認し直す。
- CI（GitHub Actions）で全テストを毎回実行する。CI が通らない PR はマージしない。
- 作業の開始時は、`main` の最新 SHA、開いている Issue と PR を確かめる。終了時は、やったこと・次の作業・止まっている理由を Issue か PR に書く。別の AI に直接伝わったと仮定しない。
- 確かめていないことを成功として扱わない。
- シェルのコマンドは `set -euo pipefail` を付けて実行する。途中のコマンドが失敗したら、そこで止まるようにするためである（出力を絞るパイプの失敗で、後のコマンドが黙って飛ばされたことがある。#64、#75）。
- push、PR の作成・更新、Issue や PR へのコメントの後は、GitHub 上で実際に反映されたこと（ブランチの SHA、PR の本文、コメントの URL など）を確かめてから報告する。

## 禁止すること

- 公開範囲や共有範囲の変更、外部への送信、定期実行。
- 強制 push、履歴の書き換え、タグの移動。
- 独立レビューのないマージ。

## 匿名性

- コミットの作者は `ebinoshippo <208101979+ebinoshippo@users.noreply.github.com>` にする。
- AI の名前と `Co-Authored-By` は書いてよい。セッションの識別子は書かない。
- ファイルやコミットに、個人の情報や手元のパスを書かない。
