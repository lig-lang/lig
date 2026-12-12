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
