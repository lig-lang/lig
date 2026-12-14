# LIG と CPython の速度比較

整数のループ、関数呼び出し、ベクトル内積の3本を比較する。どちらもスクリプトとして実行する。

```sh
cargo build --release --manifest-path rust/Cargo.toml
python3 audit/bench/compare.py rust/target/release/lig
```

同じマシンで出力の一致を確認し、起動から終了までをウォームアップ各1回の後に5回ずつ測る。測定順は交互に入れ替え、中央値を出す。ビルド時間は計測外。

第2引数に比較元の LIG バイナリを渡すと、最適化前の LIG も同じ計測に含められる。
