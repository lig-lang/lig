# lig

自作プログラミング言語 lig。

- [仕様](docs/spec.md)
- [エディタの決まり](docs/editor.md)

## 実行

Python 3.15 で、リポジトリの最上位から実行する。

```
python -m lig program.lig [引数…]
python -m unittest discover -s tests -v
```

引数は、プログラムの中で `args()` で受け取れる。`readfile` などのパスは、実行した場所からの相対パスとして扱う。

## Python 版の処理系について

- 文字の性質（大文字・小文字、表示幅など）は、Python の `unicodedata` が持つ Unicode の版による。CPython 3.15 では Unicode 17.0.0 である（仕様 10）。`trim` が除く White_Space の文字は、処理系の中に一覧として持つ。
- 標準出力が端末でないとき（パイプやファイル）は、`print`・`put` の出力をためる。`input` で読む前、`warn` で書く前、終了するとき、Error で止まるときに出し切る（仕様 9）。環境変数 `PYTHONUNBUFFERED` があると、ためずに出す。
