# LIG のサンプル

リポジトリのルートから実行する。たとえば戦闘の例は次のコマンドで動く。

```sh
cargo run --manifest-path rust/Cargo.toml -- examples/battle.lig
```

| サンプル | 内容 |
| --- | --- |
| [battle.lig](battle.lig) | オブジェクトとメソッドを使った戦闘。 |
| [scope-slots.lig](scope-slots.lig) | 変数のスコープと関数の呼び出し。 |
| [active-learning.lig](active-learning.lig) | 二値分類と、次にラベルを付けたいデータの選択。 |
| [アヤメ分類](iris/README.md) | 同じデータでソフトマックス回帰を学習する LIG 版と Python 版。 |
| [MP4 一括圧縮ツール](mp4-compressor/README.md) | FFmpeg を使う Windows 用のウィンドウアプリ。画面の表示と外部プログラムの起動は PowerShell に頼む。 |
| [動画管理ソフト](video-explorer/README.md) | WebView2 で画面を作る Windows 用のウィンドウアプリ。動画の再生とフォルダごとのメモ。 |

使用できるライブラリは [stdlib](../stdlib/README.md)、実行時間の測り方は [ベンチマーク](../audit/bench/README.md) を参照。
