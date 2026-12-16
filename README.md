# LIG 0.3

LIG は `.lig` ファイルを直接実行でき、x86-64 の Windows と Linux ではネイティブ実行ファイルも生成できる。

## インストール

Windows では `lig-0.3.0-windows-x86_64-setup.exe` を実行し、新しく開いたターミナルから使う。ネイティブコンパイル用の GCC はインストーラーに含まれる。Debian・Ubuntu 系の x86-64 Linux では、ダウンロードしたパッケージを `sudo apt install ./lig_0.3.0_amd64.deb` で入れる。APT が GCC と C の開発用ファイルも解決する。

```text
lig main.lig
lig main.lig --run
lig main.lig --compile
```

`--compile` で生成された `main.exe` は Windows では `.\main.exe`、Linux では `./main.exe` で起動する。Windows では PE、Linux では ELF 形式になる。配布パッケージのビルド手順は [packaging/](packaging/README.md) を参照。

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

## ソースからビルド

```sh
cargo build --release --manifest-path rust/Cargo.toml
./rust/target/release/lig examples/battle.lig
```

ソースからビルドした `lig` で `--compile` と `--run` を使うには、Linux では `cc`、Windows では MinGW-w64 GCC を用意する。`CC` でリンクに使うコマンドを指定できる。コンパイラの仕組みは [compiler/](compiler/README.md) を参照。

## 旧インタプリタの MEMORY.lig の番地指定

起動するソースと同じディレクトリに `MEMORY.lig` を置くと、変数・関数・演算子の名前に LIG 内部のスロット番号を割り当てられる。行番号は１から数える。ヘッダーのパスは `MEMORY.lig` からの相対パスで、起動するソースや、そのソースから import されるファイルを指定できる。

```lig
# "main.lig"
line 2 total @0x4

# "ops.lig"
line 1 double @0x400010020
line 4 plus @0x400010030
```

行番号と名前の組が、ファイルの変数、普通の関数・演算子、その引数やローカル変数の定義に合っていることを確認する。スロットはプログラム内で綴りごとに一つ指定し、同名の変数を区別する規則や関数のオーバーロード選択は通常どおり働く。別の名前に同じスロットを指定すると Error になる。指定がない名前は処理系が空きスロットを割り当てる。コンパイル版では番号を実行ファイルに組み込む。

ファイルスコープのベクトル生成では、同じ行に `.body` を併記すると、変数の参照と数値ベクトルの本体を共通領域のバイト位置に置ける。

```lig
# "main.lig"
line 3 a      @0x1000
line 3 a.body @0x1010 .. @0x1040
```

番地は8バイト境界。本体の終端は含まず、容量は長さ8バイトと各数値の型・値16バイトを合わせた大きさ。指定範囲の重複や容量不足は Error。使用中の本体と同じ行で新しく生成した本体や、キー付きまたは数値以外を含むベクトルには通常の記憶領域を使う。配置後のベクトルにキーや数値以外を代入した場合も、同じベクトルのまま通常の領域に切り替える。領域の先頭から末尾までの幅は16 MiB まで。

`.body` を併記しない `@` 指定は名前のスロット番号として扱う。関数、演算子、インスタンスの本体への指定や `stack / heap / static` は仕様案の [MEMORY.lig](docs/v0.2-draft/spec.md#14-memorylig) を参照。
