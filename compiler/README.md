# LIG 製ネイティブコンパイラ

LIG 0.2 全体をコンパイルし、コンパイラ自身を再ビルドできることを目指す。コンパイラの構文解析とコード生成を LIG で書く。ターゲットは x86-64 Linux と System V ABI。現在は LIG 製コンパイラを Rust 製 LIG で起動し、出力した GNU アセンブリをシステムの `cc` でアセンブル・リンクする。生成した実行ファイルは libc を使う。

## 実行

リポジトリのルートから、ビルド済みの `lig` を使う。

```sh
compiler/build-native.sh ./rust/target/release/lig examples/native-sum.lig /tmp/lig-native-sum
/tmp/lig-native-sum
bash audit/native/check.sh ./rust/target/release/lig
```

直接実行との比較では、`native-sum.lig` は `60` を出力する。`CC` でアセンブリをリンクするコマンドを指定できる。

## コンパイラの再ビルド

x86-64 Linux で、リポジトリのルートから実行する。

```sh
work=$(mktemp -d)
compiler/build-native.sh ./rust/target/release/lig compiler/native.lig "$work/lig-stage1"
compiler/build-native.sh --native "$work/lig-stage1" compiler/native.lig "$work/lig-stage2"
compiler/build-native.sh --native "$work/lig-stage2" compiler/native.lig "$work/lig-stage3"
```

Rust 製 LIG を使うのは最初のビルドだけ。各世代のコード生成は LIG 製コンパイラが行う。システムの `cc` は、生成したアセンブリと、入出力などのランタイムをリンクして実行ファイルを作る。

## 現段階の対象

- 符号付き64ビットの十進整数、真偽値、変数、`print`。
- UTF-8 文字列リテラルと Unicode エスケープ、連結、内容による比較、添字と範囲での読み取り、`count` と表示。文字列中の NUL も１文字として扱う。import のファイル名に Unicode を使う場合は文字をそのまま書く。
- 位置と文字列キーを混在できるベクトル。リテラル `["name": "LIG", 3]`、整数と文字列キーでの読み書き、未登録キーの追加、範囲の読み取り、`count`、`veccopy` と参照同一性。範囲だけでベクトルを作る `[first .. last]` も扱う。
- 整数の `+`、`-`、`*` と対応する複合代入、２項の比較、短絡の `and` / `or`、単項の `not`。
- `/` と `/=` は実数を返す。`floor` で整数に戻せる。整数の `%` は右辺に符号を揃える。実数のリテラル、一般の算術・比較、表示形式の一致は後続の実装範囲。
- `args`、`contains`、`startswith`、`endswith`、ベクトルや文字列への `append`、整数・真偽値・文字列の `tostr` と `warn`、`exit`。
- `split`、`join`、十進整数の `tonum` と `cantonum`。
- `readfile` と `writefile`。戻り値は `ok`、`value` または `reason` をキーで読み取れる。
- `if` / `else`、`loop`、ベクトルや文字列を巡回する `for`、`num`・`bool`・`str`・`vec` を引数に取る関数、再帰、`return`。
- `import` で依存ファイルを読み、`export` した変数や関数を直接のインポート元から使える。ファイルの初期化は依存順で１回ずつ実行する。ファイルの同一性は、`.` と `..` を整理したパスで判定する。
- 代入前のローカル名から外側の値を読む挙動、巡回変数の一時的な隠蔽、範囲の両端の評価順と大きさの上限を確認している。

文字列・ベクトルの残りの操作（リテラル内の範囲の混在や展開など）、オブジェクト、独自演算子、オーバーロード、関数値を経由した呼び出し、シンボリックリンクを通した同一ファイルの識別、アセンブリ側のソース行診断は後続の実装範囲。コンパイラの再ビルドは可能。仕様全体との照合は今後の実装と検証の対象。

## 到達条件

直接実行と同じ仕様監査を、生成した実行ファイルでも通す。さらに、LIG 製コンパイラのソースをコンパイルして生成した実行ファイルで、同じコンパイラをもう一度生成する。その再生成したコンパイラでも仕様監査を通せば、最初の起動に使った Rust 製 LIG 処理系なしでビルドできることが確認できる。
