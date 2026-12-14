# 実験用の数値計算ライブラリ

`import "../stdlib/ml.lig"` のように、スクリプトからの相対パスで読み込む。

| 関数 | 動作 |
| --- | --- |
| `exp(x)` / `log(x)` | 指数関数と自然対数。対数の入力は正の数。 |
| `dot(a, b)` | 同じ要素数の数値ベクトルの内積。空のベクトルどうしなら `0.0`。 |
| `matvec(matrix, v)` | 行列とベクトルの積。行列は行ベクトルの並びで、各行の要素数を `v` にそろえる。 |
| `sigmoid(x)` | ロジスティック関数。 |
| `binaryentropy(p)` | `0` 以上 `1` 以下の確率の二値エントロピー。単位は nat。 |

内積と行列ベクトル積は Rust 側で一括計算する。ベクトルは格納順で扱い、演算結果は倍精度の実数で返す。入力の型や次元が合わない場合、または演算結果が有限でなくなった場合は Error になる。

`examples/active-learning.lig` はロジスティック回帰を学習し、未ラベル候補から予測エントロピーが最大の点を選ぶ。リポジトリのルートから実行できる。

```sh
cargo run --release --manifest-path rust/Cargo.toml -- examples/active-learning.lig
```

## ベクトル演算子

`vector.lig` を import すると、次の演算子を使える。

| 式 | 動作 |
| --- | --- |
| `a + b` | 要素ごとの加算。 |
| `a - b` | 要素ごとの差。 |
| `a * k` / `k * a` | ベクトルのスカラー倍。 |
| `a hadamard b` | 要素ごとの積。 |
| `a dotprod b` | ベクトルの内積。 |
| `matrix matmul v` | 行列とベクトルの積。 |

要素ごとの演算や内積では、両辺のベクトルの要素数をそろえる。数値要素は格納順で計算する。`dotprod` と `matmul` は `ml.lig` の `dot` と `matvec` と同じ Rust の計算を使う。

```lig
import "../stdlib/vector.lig"

weights = [0.5, 1.0]
gradient = [0.5, -0.5]
weights = weights - 0.5 * gradient
print(weights) // [0.25, 1.25]
print(weights dotprod [2, 4]) // 5.5
print([[1, 2], [3, 4]] matmul weights) // [2.75, 5.75]
```
