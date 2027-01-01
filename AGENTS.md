# LIG 開発の決まり

## 対象

- 言語の動作は [言語仕様](docs/v0.2-draft/spec.md) を正とする。[演算子の表](docs/v0.2-draft/operators.md) と [DLL の作り方](docs/v0.2-draft/dll.md) はその補足。
- 仕様には今の決まりだけを書く。追加したい機能、未決のこと、決めた理由は [設計メモ](docs/v0.2-draft/design-notes.md)、0.1 との違いは [0.1 からの変更点](docs/v0.2-draft/changes-from-0.1.md) に分ける。取りやめた案は、残すと決めたものだけを書く。
- 使う人への説明は LIG Wiki（`lig-lang/wiki`）に書く。動作を変えたら、仕様を先に直し、Wiki を合わせる。
- 旧処理系と旧仕様はタグ `v0.1` を参照する。
- 設計者が仕様を決める。仕様の穴や矛盾は、具体例・選択肢・影響をまとめて設計者に確認する。

## 開発と検証

- 処理系は Rust で実装する。通常の起動は `lig program.lig [引数…]`。コンパイルは `lig compile program.lig [-o executable]`。
- 構文解析、実行、実行ファイルの生成を分ける。直接実行とコンパイル後の実行で評価規則を共有する。
- 標準ライブラリだけで書く。外部の crate や `unsafe` を使う場合は Issue で合意する。
- `timeout 300 cargo build --manifest-path rust/Cargo.toml` でビルドする。
- リポジトリのルートで `timeout 180 python3 audit/run.py rust/target/debug/lig audit/cases.json` を実行する。仕様例と代表的な境界ケースは [audit](audit/README.md) に置く。
- コンパイラや import を変更したら、CI の単体実行ファイルの確認も見る。計測は [ベンチマーク](audit/bench/README.md) を使う。
- 未確認の結果を成功として扱わない。シェルでは `set -euo pipefail` を使う。

## GitHub の運用

- 作業ブランチを `main` から分ける。AI のブランチ名は `claude/…`、`chatgpt/…` のように担当を先頭に付ける。
- PR には目的、変更点、実行した検証と結果、未検証事項を書く。対象コミットを確かめてから報告する。
- PR は作者とは別の AI に独立レビューを依頼する。レビュー記録には AI 名、対象 SHA、実行した検証と結果、合否を書く。
- 新しい差分が入ったら再レビューする。独立レビューと CI の両方が通った PR をマージする。
- 公開範囲や共有範囲の変更、外部への送信、定期実行、強制 push、履歴の書き換え、タグの移動は行わない。
- コミットの作者は `ebinoshippo <208101979+ebinoshippo@users.noreply.github.com>`。個人情報、作業環境のパス、セッションの識別子をファイルやコミットに書かない。
