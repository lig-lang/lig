# window ライブラリ

LIG でウィンドウアプリを作るためのライブラリ。Windows 用で、画面は Windows 11 に入っている WebView2 で表示する。LIG v0.10 で加わった `calldll` を使う。

`window` フォルダをアプリのフォルダに置き、`import "window/window.lig"` と書く。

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

先にウィンドウを作る。部品は、出したいウィンドウを最初に渡して作ると、そこに出る。中の変数を書き換えると、画面も変わる。最後に `open()` で画面を出す。

場所は 左、上、右、下 の端の順に書く。ウィンドウの左上が `0, 0`、右下が `1, 1`。隣り合う部品には同じ数を書けばよく、間には決まった隙間が空く。

## 部品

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

## ウィンドウ

`Window(題名)` で作る。大きさは `width`、`height`、縮められる限界は `minwidth`、`minheight` に画素数で入れる。題名と大きさは `open()` の前に決める。`closing` に入れた関数は、閉じる前に呼ばれる。

| メソッド | 動作 |
| --- | --- |
| `open()` | 画面を出し、閉じるまで待つ。 |
| `remove()` | ウィンドウを閉じる。今の `action` が終わると、`open()` の次の行に進む。 |
| `notify(文)` | 知らせを出し、閉じるまで待つ。 |
| `confirm(文)` | はい・いいえを聞き、`true` か `false` を返す。 |
| `askfolder(題名)` | フォルダを選ばせ、パスを返す。やめたときは `""`。 |
| `refresh()` | 画面は `action` が終わったときに変わる。長い処理の途中で、ここまでの変更を画面に出す。 |

- 一度に開けるウィンドウは1つ。閉じた後なら、別のウィンドウを開ける。
- 1つの `action` が終わるまで、次の操作は順番を待つ。

`listfolder(パス)` は、中にあるフォルダとファイルの名前を、`["ok": true, "folders": …, "files": …]` で返す。開けなければ `["ok": false, "reason": …]`。隠しファイルは含めない。

## 仕組み

| ファイル | 役割 |
| --- | --- |
| [window.lig](window.lig) | 部品とウィンドウ。変わった部品だけを DLL に伝え、届いた操作に合わせて `action` を呼ぶ。 |
| [window.cpp](window.cpp) | `window.dll` のソース。WebView2 のウィンドウとダイアログを出す。 |
| [page.html](page.html) | 部品の表示。色や形はここで変えられる。 |

アプリを動かすには `window.lig`、`window.dll`、`page.html` が要る。`window.dll` には Microsoft の WebView2 の部品が入っているので、配るときは `WebView2-LICENSE.txt` も一緒に入れる。`lig main.lig --compile` で作った `main.exe` なら、`window.lig` は要らない。

`window.dll` はリポジトリに入れていない。Visual Studio の「C++ によるデスクトップ開発」がある Windows なら、次のコマンドで作れる。

```powershell
powershell -ExecutionPolicy Bypass -File stdlib\window\build.ps1
```

[audit/windows/video-explorer.ps1](../../audit/windows/video-explorer.ps1) が、直接実行とコンパイル後の両方を Windows の画面で確かめる。使ったアプリの例は [動画管理ソフト](../../examples/video-explorer/README.md)。
