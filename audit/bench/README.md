# LIG と CPython の速度比較

## ループ・関数呼び出し・内積

整数のループ、関数呼び出し、ベクトル内積の3本を比較する。どちらもスクリプトとして実行する。

```sh
cargo build --release --manifest-path rust/Cargo.toml
python3 audit/bench/compare.py rust/target/release/lig
```

同じマシンで出力の一致を確認し、起動から終了までをウォームアップ各1回の後に5回ずつ測る。測定順は交互に入れ替え、中央値を出す。ビルド時間は計測外。

第2引数に比較元の LIG バイナリを渡すと、最適化前の LIG も同じ計測に含められる。

## アヤメの３クラス分類

[アヤメ分類のサンプル](../../examples/iris/README.md)を、CPython、LIG の直接実行、LIG のコンパイル版で比較する。リポジトリのルートから実行する。

```sh
cargo build --release --manifest-path rust/Cargo.toml
python3 audit/bench/compare_iris.py rust/target/release/lig
```

３方式の出力が一致することを確かめ、起動から終了までの中央値を出す。コンパイル時間は別に表示する。
