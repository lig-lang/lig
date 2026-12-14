# XOR を Python と LIG で書く

入力 `00`、`01`、`10`、`11` に対して `0`、`1`、`1`、`0` を出す、小さなニューラルネット。入力２つ、隠れ層２ユニット、出力１つで、シグモイドと確率的勾配降下法を使う。４件を固定順で回し、１件ごとに重みを更新する。

| ソース | 数値計算 |
| --- | --- |
| [xor.py](xor.py) | Python 標準ライブラリ。内積と隠れ層を Python で記述。 |
| [xor.lig](xor.lig) | LIG の実験用数値ライブラリ。内積と行列ベクトル積は Rust 側で実行。 |

実行時に同じ初期値と学習回数を使い、４件の出力確率を小数点以下９桁の表示まで照合する。Python 側は NumPy や PyTorch を使わない。

## 実行と計測

リポジトリのルートで実行する。

```sh
CARGO_PROFILE_RELEASE_OPT_LEVEL=2 cargo build --release --manifest-path rust/Cargo.toml
python3 audit/ai-comparison/xor.py
./rust/target/release/lig audit/ai-comparison/xor.lig
python3 audit/ai-comparison/compare.py rust/target/release/lig
```

計測スクリプトはコンパイル済みの LIG を一度作り、学習０・3,000・20,000回で３種類を比較する。０回は起動と推論４件。各条件で１回ウォームアップした後、計測順を入れ替えながら９回ずつ起動し、プロセスの起動から終了までの中央値を出す。`XOR_TIMING` の列順は「学習回数、Python、LIG 直接実行、LIG コンパイル済み」。単位はミリ秒。`COMPILE_MS` は一度だけ測った生成時間。

直接実行版と生成した実行ファイルの Rust 最適化レベルは２に合わせる。両 LIG モードは同じ評価器を使う。実行時間にはスクリプトの読み込みや標準出力が含まれ、ビルドや実行ファイルの生成は別計測。
