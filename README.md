# LIG 0.2

Rust 製の LIG インタプリタ。ソースを読み込み、構文木を直接実行する。

```sh
cargo run --manifest-path rust/Cargo.toml -- examples/battle.lig
```

言語の規則は [0.2 仕様案](docs/v0.2-draft/spec.md) と [演算子の表](docs/v0.2-draft/operators.md) を参照。

0.2 の基本構文と対戦サンプルを動かすための初版。0.1 の組み込み関数全体、名前付き引数、範囲の式、デストラクタは今後の対象。インスタンスとベクトルの格納領域はプログラムの実行中保持する。
