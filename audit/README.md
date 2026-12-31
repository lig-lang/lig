# LIG 0.2 の仕様確認用サンプル

対象は [LIG 0.2 言語仕様案](../docs/v0.2-draft/spec.md)。仕様の例に加え、規則ごとの挙動を確認するケースを用意した。単独で実行できるように、未定義だった変数を補ったり、説明文をコメントにしたりした例もある。

## 個別に実行

リポジトリのルートで実行する。

```sh
cargo build --manifest-path rust/Cargo.toml
./rust/target/debug/lig audit/samples/functions/fibonacci-and-func-value.lig
./rust/target/debug/lig audit/samples/objects/hero-mage-spec-output.lig
```

Windows では `lig.exe` を実行する。`import` の相対パスは `.lig` ファイルの場所が基準。`readfile` などの相対パスは起動したディレクトリが基準なので、付属の入力ファイルを読む例ではその例のディレクトリに移動して実行する。

## まとめて実行

```sh
python3 audit/run.py rust/target/debug/lig audit/cases.json
```

ランナーはケースごとに一時ディレクトリを作り、プロセッサの数だけ並べて実行する。結果は一覧の順に表示する。`FAIL` は期待値との差があった場合。意図的にエラーを起こす例は、期待どおりエラーになれば `PASS` と表示する。

## サンプルの置き方

ケースの一覧は [cases.json](cases.json) にある。サンプルは [samples](samples) に、主題ごとのフォルダに分けて置く。

- 1つのファイルで済む例は `samples/<主題>/<名前>.lig` に置く。
- 読み込むファイルがある例は `samples/<主題>/<名前>/` に置き、最初に実行するファイルを `main.lig` とする。同じフォルダのファイルはすべて実行場所にコピーする。

ケースには `name`、`source`、標準出力の `out` を必ず書き、必要なものだけを加える。

| 項目 | 内容 |
| --- | --- |
| `args`、`stdin` | 実行時の引数と標準入力 |
| `stdlib` | 実行場所にコピーする標準ライブラリのファイル名の一覧 |
| `status` | 終了コード。省略時は 0 |
| `diagnostic` | 標準エラー出力に含まれる文字列 |
| `errorPattern` | 標準エラー出力に一致する正規表現。行番号まで確かめるときに使う |
| `stderr` | 標準エラー出力の全体 |

`status` が 0 以外のケースには、`diagnostic`、`errorPattern`、`stderr` のどれかを書く。関係のない失敗を合格にしないためである。

ケースのないサンプルや、期待する Error を書いていないケースがあると、ランナーは実行前に Error にする。

## 端末のキー入力

`readkey` と `ui.lig` の `menu` は端末がないと試せないので、別のプログラムで確かめる。

```sh
python3 audit/terminal.py rust/target/debug/lig
```

[terminal.py](terminal.py) は Linux の疑似端末でキーを送り、直接実行、`--run`、`--compile` の結果と、終了後の端末の設定を確かめる。`--step` の表示とキーもここで確かめる。Windows では [windows/console.c](windows/console.c) が新しいコンソールを開いてキーを送る。使い方は CI の `windows-native` を参照。

## DLL の呼び出し

`calldll` には C コンパイラで作った DLL が要るので、別のプログラムで確かめる。Linux でも Windows でも動く。

```sh
python3 audit/dll.py rust/target/debug/lig
```

2つめの引数に `--run,--compile` のように書くと、確かめる動かし方を選べる。

## CPython との速度比較

[bench/README.md](bench/README.md) を参照。
