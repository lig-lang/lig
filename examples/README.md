# lig のサンプルプログラム

docs/spec.md だけを読んで書いたプログラムである。どれもリポジトリの最上位で実行する（入出力のパスはカレントディレクトリが基準のため）。

| ディレクトリ | 内容 | 実行例 |
| --- | --- | --- |
| `wordcount/` | テキストファイルの単語を数え、多い順に表示する | `python -m lig examples/wordcount/wordcount.lig examples/wordcount/sample.txt 10` |
| `kakeibo/` | 家計簿 CSV を読み、月別・分類別に集計して表示・書き出しする。行の追加もできる | `python -m lig examples/kakeibo/kakeibo.lig summary examples/kakeibo/ledger.csv report.txt` |
| `guess/` | 数当てゲーム。種を渡すと同じ数になる | `python -m lig examples/guess/guess.lig 7 < examples/guess/sample-input.txt` |
| `lib/` | 上の3本が `import ../lib/….lig` で使う共通の部品（整形、並べ替え、入力の確認） | — |

家計簿に行を足すときは次のように書く（ファイルがなければ見出しの行から作る）。

```
python -m lig examples/kakeibo/kakeibo.lig add my-ledger.csv 2026-12-01 food lunch 900
```

## CI での確かめ

`tests/test_examples.py` が、上の実行例をリポジトリの最上位から実行し、出力を次のファイルと比べる。CI の全テストと一緒に毎回動く。

- `wordcount/expected-output.txt`
- `kakeibo/expected-summary.txt`（`summary` の画面への出力と、書き出した REPORT の中身の両方）
- `guess/expected-output.txt`（種 7 と `sample-input.txt` で遊んだときの出力）

プログラムの出力をわざと変えたときは、上の実行例で出力を作り直し、これらのファイルも直す。
