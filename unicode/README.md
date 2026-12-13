# unicode：表示幅の表

`width.txt` は、`pad` が使う表示幅の表である（仕様10、#69）。Python 版（`lig/width.py`）と Rust 版（`rust/src/width.rs`）が同じ表を使うので、どちらの処理系でも幅が食い違わない。

## 幅の決まり

- 一般カテゴリが Mn・Me・Cf の文字は 0
- それ以外で、East Asian Width が F・W の文字は 2（`# @missing:` の行で決まる既定の値を含む）
- それ以外は 1

## 作り方

Unicode 17.0.0 の次の2つのファイルから作る。表の先頭に、ファイルの版と SHA-256 を書いてある。

- `EastAsianWidth.txt`
- `extracted/DerivedGeneralCategory.txt`

公式の置き場所は `https://www.unicode.org/Public/17.0.0/ucd/` である。同じファイルは、Unicode Consortium の GitHub のリポジトリ `unicode-org/unicodetools` の `unicodetools/data/ucd/17.0.0/` にもある（この表はそこから取って作った）。

```
python unicode/gen_width.py EastAsianWidth.txt DerivedGeneralCategory.txt > unicode/width.txt
```

Unicode の版を上げるときは、新しい版のファイルで作り直し、それだけの PR にする（仕様の凍結の間は、上げない）。

## 確かめたこと

作ったとき（2026-12-13）、この表の幅は、Python 3.15 の `unicodedata`（Unicode 17.0.0）で決めていた今までの幅と、すべてのコードポイント（サロゲートを除く）で一致した。
