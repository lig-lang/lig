# 動画管理ソフト

フォルダの動画を一覧から選んで再生し、フォルダごとにメモを残す、Windows 用のウィンドウアプリ。画面は Windows 11 に入っている WebView2 で表示する。

## 使い方

`lig.exe` を PATH に置き、`start.cmd` をダブルクリックする。このフォルダで `lig main.lig` を実行してもよい。初回だけ、WebView2 につなぐ部品を Microsoft の配布元（nuget.org）から `window/webview2` に取得する。取得した後はインターネット接続は要らない。

`lig main.lig --compile` で `main.exe` を作ると、`lig.exe` がなくても動く。コンパイルに失敗するときは、英数字だけの名前のフォルダで試す。配布するときは `start.cmd`、`main.exe`、`window` フォルダをまとめる。`main.exe` を直接ダブルクリックしても動くが、黒い画面も出る。

一覧には mp4、m4v、webm を出す。メモはそのフォルダの `フォルダーのメモ.txt` に保存する。動画は変更しない。

## window.lig の書き方

先にウィンドウを作る。部品は、出したいウィンドウを最初に渡して作ると、そこに出る。中の変数を書き換えると、画面も変わる。

```lig
import "window/window.lig"

function greet()
    answer.text = "こんにちは、" + name.text

app = & Window("あいさつ")

name = & Textbox(app, 0, 0, 1, 0.5)
answer = & Label(app, "名前を入れてください", 0.3, 0.5, 1, 1)

hello = & Button(app, "あいさつする", 0, 0.5, 0.3, 1)
hello.action = greet

app.open()
```

場所は 左、上、右、下 の端の順に書く。ウィンドウの左上が `0, 0`、右下が `1, 1`。隣り合う部品には同じ数を書けばよく、間には決まった隙間が空く。

表示するものはすべて `Unit` を継承する。

| `Unit` | 内容 |
| --- | --- |
| `left`、`top`、`right`、`down` | 端の場所。 |
| `visible` | `false` にすると隠れる。 |
| `move(横, 縦)` | 今の場所から動かす。 |
| `remove()` | 画面から完全に消す。戻せない。 |

| 部品 | 独自の変数 |
| --- | --- |
| `Label(ウィンドウ, 文, 左, 上, 右, 下)` | `text` |
| `Button(ウィンドウ, 文, 左, 上, 右, 下)` | `text`、`color`（`"#46587d"` など。`""` なら標準の色）、`enabled`、`action`（押されたときに呼ぶ関数） |
| `List(ウィンドウ, 左, 上, 右, 下)` | `items`（文字列の並び）、`selected`（選んだ文字列）、`action`（選ばれたときに呼ぶ関数） |
| `Textbox(ウィンドウ, 左, 上, 右, 下)` | `text`（人が入力した内容も入る）、`enabled` |
| `VPlayer(ウィンドウ, 左, 上, 右, 下)` | `file`（動画のパス） |

`Button` を継承して `press()` を上書きすると、押されたときの動きを変えられる。`super.press()` が `action` を呼ぶ。

ウィンドウは `Window(題名)`。`open()` は閉じるまで戻らないので、最後に書く。大きさは `width`、`height`、縮められる限界は `minwidth`、`minheight` に画素数で入れる。`closing` に入れた関数は、閉じる前に呼ばれる。

| ウィンドウのメソッド | 動作 |
| --- | --- |
| `notify(文)` | 知らせを出し、閉じるまで待つ。 |
| `confirm(文)` | はい・いいえを聞き、`true` か `false` を返す。 |
| `askfolder(題名)` | フォルダを選ばせ、パスを返す。やめたときは `""`。 |
| `remove()` | ウィンドウを閉じる。`open()` の次の行に進む。 |
| `refresh()` | 画面は `action` が終わったときに変わる。長い処理の途中で、ここまでの変更を画面に出す。 |
| `eachframe(関数)` | 毎フレーム（1秒に数十回）呼ぶ関数を登録する。関数は、前のフレームからの秒数を受け取る。 |
| `stopframe(関数)` | `eachframe` の登録をやめる。 |
| `later(関数)` | 1回だけ呼ぶ関数を順番待ちに加える。1フレームに1つずつ、加えた順に呼ぶ。 |

`open()` は、ゲームのように「操作を受け取る、登録された関数を呼ぶ、画面を更新する」を繰り返す。1つの関数が終わるまで次へ進まないので、長い仕事は小さく分けて `later` で順に加えると、途中でも操作できる。

```lig
function fall(num) as (seconds)
    ball.move(0, 0.5 * seconds)
    if ball.down >= 1
        app.stopframe(fall)

app.eachframe(fall)
```

`listfolder(パス)` は、中にあるフォルダとファイルの名前を、`["ok": true, "folders": …, "files": …]` で返す。

## 仕組み

| ファイル | 役割 |
| --- | --- |
| [main.lig](main.lig) | アプリ本体。 |
| [window/window.lig](window/window.lig) | 部品と、画面とのやり取り。 |
| [window/page.html](window/page.html) | 部品の表示。 |
| [window/host.ps1](window/host.ps1) | WebView2 のウィンドウを出す。フォルダの選択と一覧も受け持つ。 |

`window.lig` が最初の指示を出すときに、`runprogram` で `host.ps1` を裏で起動する。その後は、`host.ps1` が作る名前付きパイプに `writefile` で指示を書き、`readfile` で操作を読む。標準入出力は使わないので、`print` は普段どおり黒い画面に出る。LIG のプログラムが終わると、ウィンドウも閉じる。

[audit/windows/video-explorer.ps1](../../audit/windows/video-explorer.ps1) が、直接実行とコンパイル後の両方を Windows の画面で確かめる。
