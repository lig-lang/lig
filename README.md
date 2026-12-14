# LIG 0.2

Rust 製の LIG インタプリタ。ソースを読み込み、構文木を直接実行する。

```sh
cargo run --manifest-path rust/Cargo.toml -- examples/battle.lig
```

言語の規則は [0.2 仕様案](docs/v0.2-draft/spec.md) と [演算子の表](docs/v0.2-draft/operators.md) を参照。

## 処理系の補足

- デストラクタは `function ~Hero()` の形で宣言する。正常にファイルの末尾に到達した時点で、インスタンスの生成順を逆にたどり、各インスタンスで子から親の順に呼ぶ。実行中、ベクトルとインスタンスは参照を保つため処理系の格納領域に残す。
- 0.2 案で詳細が定められていない範囲式、名前付き引数、文字列・数・入出力の組み込み関数は 0.1 の規則を参考にした。ベクトルとインスタンスの等価比較は 0.2 の参照比較を使う。
- `pad` の表示幅の表は Unicode 15.0.0。大文字・小文字や空白の判定には Rust 標準ライブラリの Unicode データを使う。

## コンパイル

```sh
cargo build --release --manifest-path rust/Cargo.toml
./rust/target/release/lig compile examples/active-learning.lig -o active-learning
./active-learning
```

`-o` を省くと、入力と同じディレクトリに拡張子を除いた名前で実行ファイルを作る。Windows での既定の拡張子は `.exe`。コンパイルには実行環境向けに利用できる `rustc` が必要。環境変数 `RUSTC` でコンパイラを指定できる。

コンパイル時に構文解析と `import` の解決を行い、得られた構文木と実行時処理を実行ファイルに組み込む。出力ファイルは LIG のソース、インポート元のファイル、LIG 処理系の別途インストールなしで起動できる。実行時に `readfile` などで読むデータは、起動したディレクトリから参照する。

生成した実行ファイルは直接実行と同じ評価規則を使う。対応する内積ループは、実行時の条件を確かめたうえで Rust 側で一括計算する。

### 内積ループの最適化

コンパイラは、次のような１文の内積ループを見つけると、一括計算に変換する。`count(a) - 1` の代わりに非負の整数定数も使える。

```lig
total = 0
for i in [0 .. count(a) - 1]
    total = total + a[i] * b[i]
```

実行時にベクトル、添字の範囲、累積する値の型を確かめる。条件を満たせば範囲ベクトルを作らずに Rust のループで計算する。整数の範囲超過や独自の `count` などがある場合は、元の LIG ループに戻る。加算の順序は左から順で、整数と実数の扱いも通常の演算に合わせる。

```sh
CARGO_PROFILE_RELEASE_OPT_LEVEL=2 cargo build --release --manifest-path rust/Cargo.toml
python3 audit/bench/dot_codegen.py rust/target/release/lig
```
