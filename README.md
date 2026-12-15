# LIG 0.2

Rust 製の LIG インタプリタ。ソースを読み込み、構文木を直接実行する。

```sh
cargo run --manifest-path rust/Cargo.toml -- examples/battle.lig
```

言語の規則は [0.2 仕様案](docs/v0.2-draft/spec.md) と [演算子の表](docs/v0.2-draft/operators.md) を参照。

## リポジトリの案内

| やりたいこと | 場所 |
| --- | --- |
| LIG のサンプルを実行する | [examples/](examples/README.md) |
| 数値計算や CSV のライブラリを使う | [stdlib/](stdlib/README.md) |
| 仕様のケースを検証する | [audit/](audit/README.md) |
| LIG と Python の速度を比べる | [audit/bench/](audit/bench/README.md) |
| 処理系のコードを読む | [rust/src/](rust/src/) |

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

生成した実行ファイルは直接実行と同じ評価器を使う。数値演算の機械語への変換や、実行中の式の最適化はこの版の対象外。

## MEMORY.lig の番地指定

起動するソースと同じディレクトリに `MEMORY.lig` を置くと、変数・関数・演算子の名前に LIG 内部のスロット番号を割り当てられる。行番号は１から数える。ヘッダーのパスは `MEMORY.lig` からの相対パスで、起動するソースや、そのソースから import されるファイルを指定できる。

```lig
# "main.lig"
line 2 total @0x4

# "ops.lig"
line 1 double @0x400010020
line 4 plus @0x400010030
```

行番号と名前の組が、ファイルの変数、普通の関数・演算子、その引数やローカル変数の定義に合っていることを確認する。スロットはプログラム内で綴りごとに一つ指定し、同名の変数を区別する規則や関数のオーバーロード選択は通常どおり働く。別の名前に同じスロットを指定すると Error になる。指定がない名前は処理系が空きスロットを割り当てる。コンパイル版では番号を実行ファイルに組み込む。

この試作で使える指定は `line 行番号 名前 @0x番地`。値の格納容量や領域、本体の配置は仕様案の [MEMORY.lig](docs/v0.2-draft/spec.md#14-memorylig) を参照。
