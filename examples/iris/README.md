# アヤメの３クラス分類

[LIG 版](classify.lig)と [Python 版](classify.py)は、同じ４つの特徴量からソフトマックス回帰で品種を分類する。各品種の50件からシード付きで10件ずつを評価用に取り、残り120件で学習する。特徴量は学習用データの平均と標準偏差で標準化する。初期値、学習率、反復回数も共通。Python 版は標準ライブラリで動く。

リポジトリのルートから実行する。

```sh
cargo build --release --manifest-path rust/Cargo.toml
rust/target/release/lig examples/iris/classify.lig
python3 examples/iris/classify.py
python3 examples/iris/compare.py rust/target/release/lig
```

`compare.py` は、CPython、LIG の直接実行、LIG のコンパイル版で出力が一致することを確かめ、実行時間の中央値を出す。コンパイル時間は別に表示する。

混同行列は、行が正解、列が予測。どちらも setosa、versicolor、virginica の順。

## データ

`iris.csv` は UCI Machine Learning Repository の Iris データセットに含まれる `bezdekIris.data` を使用した。末尾の空行を除いた150件で、ヘッダーはない。Fisher, R. A. (1936). Iris. UCI Machine Learning Repository. [DOI 10.24432/C56C76](https://doi.org/10.24432/C56C76) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
