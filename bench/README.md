# bench：処理系の速さを測る

docs/performance.md の「測定」の節に沿って、処理系の速さを同じ形で測るための置き場である。どの言語で書いた処理系でも、起動するコマンドを替えるだけで測れる。

## 使い方

リポジトリの最上位で実行する。

```
python bench/run.py
python bench/run.py --command "python -m lig" --repeat 5
python bench/run.py --only fib,memo --json result.json
```

- `--command`：処理系を起動するコマンド。後ろにプログラムのパスと大きさが付く。
- `--repeat`：1つの大きさを実行する回数（1以上）。時間は中央値を示す。
- `--timeout`：1回の実行の上限（秒）。既定は 15 秒。
- `--json`：結果を JSON で残す。
- `--list`：測るプログラムと大きさの一覧（`bench/` の中のファイル）。既定は `benchmarks.txt`。速い処理系を測るときは `benchmarks-large.txt`（10倍の大きさ）を使う。

CPython と比べるときは、同じ計算を Python で直接書いた `cpython.py` を処理系の代わりに渡す。

```
python bench/run.py --command "python bench/cpython.py"
```

## 示すもの

- `startup`：何もしないプログラムの時間。起動と終了にかかる時間である。
- 各プログラムの時間：小さい大きさと大きい大きさの2つで測る。
- `growth`：起動の時間を引いた上で、大きい大きさの時間を小さい大きさの時間で割った値。大きさを2倍にしたとき、2前後なら大きさに比例し、4前後なら大きさの2乗に比例している。`fib` は呼び出しの回数が約2.6倍になる。

出力が正しいかも確かめる。正しい出力の SHA-256 を `expected.txt` に置き、違えば `wrong output` と示す。`benchmarks.txt` にあって `expected.txt` にない設定は、測らずに `no expected output` と示す。どれか1つでも問題があれば、終了コード 1 で終わる。この値は、処理系を使わずに Python で同じ計算をして求めた。

## ファイル

- `benchmarks.txt`：測るプログラムと、2つの大きさ。
- `programs/*.lig`：測るプログラム。大きさは `args()` の1つ目で受け取る。
- `expected.txt`：正しい出力の SHA-256。
- `run.py`：測る道具。Python の標準ライブラリだけを使う。
- `benchmarks-large.txt`：`benchmarks.txt` の10倍の大きさ。Python 版では時間がかかりすぎるので、Rust 版や CPython を測るときに使う。
- `cpython.py`：各プログラムと同じ計算を、Python で直接書いたもの。出力も同じで、`expected.txt` で確かめられる。

## プログラム

| 名前 | 測るもの |
|---|---|
| fib | 関数の呼び出しと整数の計算 |
| loop | 範囲の for と整数の計算 |
| memo | `outer f(v) = …` による定義の追加 |
| append | vec を1つずつ伸ばす |
| strcat | str を1つずつ伸ばす |
| print | 出力の行数 |
| sort | 整数の並べ替え（並べる前に vec を伸ばす分を含む） |
| lookup | 名前と番号による要素の取り出し |
| real | 実数の `/` と `sqrt` |

乱数は使わない。乱数の作り方が決まる前でも、どの処理系でも同じ出力になるようにするためである。

## 注意

- 時間は機械によって変わる。比べるときは、同じ機械で続けて測る。
- CI では測らない。テストの時間を延ばさないためである。
