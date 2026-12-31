# LIG 製ネイティブコンパイラ

LIG 0.2 全体をコンパイルし、コンパイラ自身を再ビルドできることを目指す。コンパイラの構文解析とコード生成を LIG で書く。ターゲットは x86-64 の Linux と Windows。生成したコードとランタイムの間では System V ABI を使い、Windows の起動と標準ライブラリには MinGW-w64 の C ランタイムを使う。現在は LIG 製コンパイラを Rust 製 LIG で起動し、出力した GNU アセンブリをシステムの `cc` でアセンブル・リンクする。生成した実行ファイルは libc を使う。

## 実行

x86-64 の Linux と Windows では `lig main.lig --compile` で `main.exe` を生成し、`lig main.lig --run` で一時的にコンパイルして実行できる。どちらも LIG 製コンパイラを使う。`main.exe` が既にあれば、コンパイルに成功したときに置き換える。拡張子は `.exe` で、ファイル形式は Linux では ELF、Windows では PE。リンクには Linux で `cc`、Windows で MinGW-w64 GCC が必要で、`CC` で変更できる。Windows では `.\main.exe` で起動できる。

アセンブリ生成とリンクを明示的に行う場合は、リポジトリのルートから次を実行する。

```sh
compiler/build-native.sh ./rust/target/release/lig examples/native-sum.lig /tmp/lig-native-sum
/tmp/lig-native-sum
bash audit/native/check.sh ./rust/target/release/lig
```

直接実行との比較では、`native-sum.lig` は `60` を出力する。`CC` でアセンブリをリンクするコマンドを指定できる。

## コンパイラの再ビルド

x86-64 Linux または Windows の MSYS2 UCRT64 シェルで、リポジトリのルートから実行する。Windows では下の実行ファイル名に `.exe` を付ける。

```sh
work=$(mktemp -d)
compiler/build-native.sh ./rust/target/release/lig compiler/native.lig "$work/lig-stage1"
compiler/build-native.sh --native "$work/lig-stage1" compiler/native.lig "$work/lig-stage2"
compiler/build-native.sh --native "$work/lig-stage2" compiler/native.lig "$work/lig-stage3"
```

Rust 製 LIG を使うのは最初のビルドだけ。各世代のコード生成は LIG 製コンパイラが行う。システムの `cc` は、生成したアセンブリと、入出力などのランタイムをリンクして実行ファイルを作る。

## 現段階の対象

- 符号付き64ビット整数、倍精度の実数、真偽値、変数、`print`。整数リテラルは十進・二進・八進・十六進、実数リテラルは小数と指数表記に対応。
- UTF-8 文字列リテラルと Unicode エスケープ、連結、内容による比較、添字と範囲での読み取り、`count` と表示。文字列中の NUL も１文字として扱う。ブロックコメント `/* … */` と行コメント `//` にも対応する。
- 位置と文字列キーを混在できるベクトル。生成 `& ["name": "LIG", 3]`、整数と文字列キーでの読み書き、未登録キーの追加、範囲の読み取り、`count`、`veccopy`、`veckeys`、`haskey` と参照同一性。`( )` と `[ ]` の中では改行できる。リテラルでは範囲 `first .. last` とベクトル・文字列の展開 `value...` を混在できる。
- 整数・実数の `+`、`-`、`*`、`/`、`%`、`^` と、複合代入の `+=`、`-=`、`*=`、`/=`。連鎖比較、短絡の `and` / `or`、文字列の繰り返し `str * num`（右辺は整数）、単項の `+`、`-` と `not`。
- `/` と `/=` は実数を返す。`%` は右辺に符号を揃える。整数対実数の比較では整数の精度を保つ。`floor`、`ceil`、`round`、`abs`、`sqrt` と実数の表示・文字列化。
- `args`、`contains`、`startswith`、`endswith`、ベクトルや文字列への `append`、数値・真偽値・文字列の `tostr` と `warn`、`exit`。
- `split`、`join`、整数と実数の `tonum` と `cantonum`。
- `put`、`input`、`readkey`、`cantostr`、`find`、`replace`、`upper`、`lower`、`trim`、`set`、`reverse`、`sum`、乱数、`exp`、`log`、`dot`、`matvec`。文字列の大文字・小文字変換は Unicode 15.0 のデータを使用する。
- 組み込みの名前付きオプションは `tostr` の `"digits"`・`"sep"`、`pad` の `"align"`、`sort`・`min`・`max` の `"key"` に対応する。
- `readfile`、`readlines`、`writefile`、`appendfile`。戻り値は `ok`、`value` または `reason` をキーで読み取れる。`exists` は通常のファイルの有無を返す。
- `runprogram`。処理は [runtime_process.h](runtime_process.h) にある。直接実行の処理系では [process.rs](../rust/src/runtime/builtins/process.rs) が同じ動作をする。
- `if` / `else`、`loop`、ベクトルや文字列を巡回する `for`、`break`、`next`、再帰、`return`。
- `num`・`bool`・`str`・`*vec`・`*クラス名`・`func` を引数に取る関数、関数値、オーバーロード。関数呼び出しには位置引数と名前付き引数、範囲、展開を使える。対応済みの組み込み関数も関数値として使え、位置引数を受け取る。
- 関数の一値定義。定義本体の後に書いた `fib(0) = 0` などのリテラルを、位置引数の呼び出しで通常の本体より先に照合する。
- 独自演算子の前置・中置・後置、二項の独自比較、型によるオーバーロード。定義より前でも使え、独自比較も連鎖できる。
- `object`、型付きフィールドと公開範囲、コンストラクタ、継承、`@override`、`super`（親のコンストラクタの呼び出しを含む）、メソッドの関数値、`objcopy`。通常終了時は生成の逆順にインスタンスをたどり、子から親の順にデストラクタを呼ぶ。
- `import` で依存ファイルを読み、`export` した変数・関数・演算子・オブジェクトを直接のインポート元から使える。ファイルの初期化は依存順で１回ずつ実行する。シンボリックリンクを解決したパスで同一性を判定し、ファイル名の Unicode エスケープも扱う。
- 代入前のローカル名から外側の値を読む挙動、巡回変数の一時的な隠蔽、範囲の両端の評価順と大きさの上限を確認している。

実行時のエラーは理由と元のファイル・行番号・ソース行を出す。重複する関数シグネチャの診断は両方の定義位置を出す。仕様監査と世代間の再ビルドを CI で確認する。

## 端末

`readkey` と、Windows で画面制御を有効にする処理は [runtime_terminal.h](runtime_terminal.h) にある。直接実行の処理系では [terminal.rs](../rust/src/runtime/terminal.rs) が同じ動作をする。片方を変えたら、もう片方も合わせる。

## メモリの解放

名前や型を示す実行時の Error は [runtime_errors.h](runtime_errors.h) で組み立てる。`--run` は実行時の速度を優先するので、ここの処理は失敗したときだけ呼び出す。

文字列、ベクトル、インスタンスは [runtime_heap.h](runtime_heap.h) の GC が管理する。確保量がしきい値に達すると、スタック、レジスタ、大域変数から到達できる領域に印を付け、残りを解放する。スタックの値がポインタかどうかは区別せず、領域を指す値があれば生きているとみなす。領域は移動しない。

C のヘルパーで LIG の値を入れる領域は `new_cell` で確保する。`malloc` した領域は走査されないので、そこだけに LIG の値を置かない。デストラクタを持つインスタンスは終了時まで残す。

直接実行の処理系は参照カウントで解放する。互いを参照し合うベクトルやインスタンスは、直接実行では終了時まで残る。

## 到達条件

第2世代と第3世代の実行ファイルが一致することを `cmp "$work/lig-stage2" "$work/lig-stage3"` で確認する。

`python3 audit/run.py "$work/lig-stage3" audit/cases.json --native` は、生成したプログラムの出力、終了コード、対象のエラー診断を仕様監査で確認する。
