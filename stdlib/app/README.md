# app ライブラリ

LIG で Windows のアプリを作るためのライブラリ。LIG v0.10 以降で使える。

**試用版。** 関数の名前や動きは、今後のリリースで変わることがある。

| ライブラリ | できること |
| --- | --- |
| `app/window.lig` | ウィンドウと部品、ダイアログ。画面は Windows 11 に入っている WebView2 で表示する。 |
| `app/program.lig` | ほかのプログラムを動かし、出力を受け取る。 |
| `app/files.lig` | フォルダの一覧と作成、ファイルの大きさ、移動、削除。 |

3つは互いに独立していて、要るものだけを import する。

## 用意する

1. [リリース](https://github.com/lig-lang/lig/releases)から `lig-app-…-windows-x86_64.zip` をダウンロードして展開する。
2. 中の `app` フォルダを、アプリのフォルダに置く。アプリごとに置くので、ほかのアプリのライブラリを新しくしても影響を受けない。`main.lig` をそのまま動かすアプリは、LIG を更新すると新しい LIG で動く。コンパイルしたアプリは変わらない。

DLL には署名がないので、Windows が警告を出したり、止めたりすることがある。

## ウィンドウを出す

```lig
import "app/window.lig"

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
| `Choice(ウィンドウ, 項目, 左, 上, 右, 下)` | 1つを選ぶ欄。`items`（文字列の並び）、`selected`（選んだ文字列）、`enabled`、`action`（選ばれたときに呼ぶ関数） |
| `Table(ウィンドウ, 見出し, 左, 上, 右, 下)` | 表。`titles`（見出しの並び）、`rows`（1行ごとの、文字列の並び）、`widths`（列の幅の割合。空なら同じ幅） |
| `Bar(ウィンドウ, 左, 上, 右, 下)` | 進み具合の棒。`value`（0 から 1） |
| `VPlayer(ウィンドウ, 左, 上, 右, 下)` | `file`（動画のパス） |

`Button` を継承して `press()` を上書きすると、押されたときの動きを変えられる。`super.press()` が `action` を呼ぶ。

## ウィンドウ

`Window(題名)` で作る。大きさは `width`、`height`、縮められる限界は `minwidth`、`minheight` に画素数で入れる。題名と大きさは `open()` の前に決める。`closing` に入れた関数は、× などで閉じる前に呼ばれる。その中で `stay()` を呼ぶと、閉じるのをやめる。

| メソッド | 動作 |
| --- | --- |
| `open()` | 画面を出し、閉じるまで待つ。 |
| `remove()` | ウィンドウを閉じる。今の `action` が終わると、`open()` の次の行に進む。 |
| `notify(文)` | 知らせを出し、閉じるまで待つ。 |
| `confirm(文)` | はい・いいえを聞き、`true` か `false` を返す。 |
| `askfolder(題名)` | フォルダを選ばせ、パスを返す。やめたときは `""`。 |
| `askfiles(題名, 拡張子)` | ファイルを選ばせ、パスの並びを返す。拡張子は `& ["mp4", "m4v"]` のように書き、空の並びならすべてのファイルを出す。やめたときは空の並び。 |
| `watch(関数)` | 開いている間、くり返し呼ぶ関数を登録する。ほかのプログラムを動かすときに使う。 |
| `refresh()` | 画面は `action` が終わったときに変わる。長い処理の途中で、ここまでの変更を画面に出す。 |

- 一度に開けるウィンドウは1つ。閉じた後なら、別のウィンドウを開ける。
- 1つの `action` が終わるまで、次の操作は順番を待つ。

## ほかのプログラムを動かす

```lig
import "app/program.lig"

function show(str) as (text)
    print(text)

found = findprogram("ffmpeg")
if found["ok"]
    ffmpeg = & Program(found["value"], & ["-version"])
    ffmpeg.output = show
    ffmpeg.start()
    ffmpeg.wait()
    print(ffmpeg.code)
```

`Program(パス, 引数の並び)` で作る。引数は1つずつ渡すので、空白や記号を囲む必要はない。

| `Program` | 内容 |
| --- | --- |
| `path`、`arguments` | パスと引数。次の `start()` から効く。 |
| `output` | 1行出すたびに呼ぶ関数。その行を渡す。 |
| `action` | 終わったときに呼ぶ関数。 |
| `running` | 動いているか。 |
| `code` | 終了コード。 |
| `error` | 標準エラーに最後に出た、空でない行。 |
| `start()` | 始める。`["ok": true, …]` か `["ok": false, "reason": …]` を返す。終わった後なら、また始められる。 |
| `stop()` | 中から起動されたものも含めて止める。止まると `action` を呼ぶ。もう終わっていれば、何もしない。 |
| `wait()` | 終わるまで待つ。 |
| `update()` | 届いていた出力と終了を受け取る。待たない。 |

ウィンドウのあるアプリでは、`wait()` の代わりに `app.watch(ffmpeg.update)` と書く。プログラムが動いている間も、ウィンドウを操作できる。

- 出力は UTF-8 として読む。プログラムへの入力は空になる。
- LIG が終わると、動いていたプログラムも止まる。

`findprogram(名前)` は、`app` フォルダの隣、PATH の順に `名前.exe` を探し、`["ok": true, "value": パス]` を返す。なければ `["ok": false, "reason": …]`。

## ファイル

`import "app/files.lig"` で使う。成功すると `["ok": true, …]`、失敗すると `["ok": false, "reason": …]` を返す。

| 関数 | 動作 |
| --- | --- |
| `listfolder(パス)` | 中にあるフォルダとファイルの名前を、`"folders"` と `"files"` に返す。隠しファイルは含めない。 |
| `makefolder(パス)` | フォルダを、途中のものも含めて作る。もうあるときも成功とする。 |
| `showfolder(パス)` | フォルダをエクスプローラーで開く。 |
| `filesize(パス)` | 大きさをバイト数で `"value"` に返す。 |
| `movefile(元, 先)` | 移動する。名前の変更にも使う。別のドライブへも移せる。先に同じ名前のファイルがあれば失敗する。失敗したとき、元のファイルは残る。 |
| `removefile(パス)` | 削除する。ごみ箱には入らない。 |

## 仕組み

| ファイル | 役割 |
| --- | --- |
| [window.lig](window.lig)、[window.cpp](https://github.com/lig-lang/lig/blob/main/stdlib/app/window.cpp) | 部品とウィンドウ。変わった部品だけを DLL に伝え、届いた操作に合わせて `action` を呼ぶ。 |
| [page.html](page.html) | 部品の表示。色や形はここで変えられる。 |
| [program.lig](program.lig)、[program.cpp](https://github.com/lig-lang/lig/blob/main/stdlib/app/program.cpp) | ほかのプログラム。 |
| [files.lig](files.lig)、[files.cpp](https://github.com/lig-lang/lig/blob/main/stdlib/app/files.cpp) | ファイルとフォルダ。 |
| [fields.lig](fields.lig)、[common.h](https://github.com/lig-lang/lig/blob/main/stdlib/app/common.h) | DLL とやり取りする文字列の形。 |

`.cpp` から、同じ名前の DLL ができる。DLL どうしはつながっておらず、LIG がそれぞれを呼ぶ。

アプリを動かすには、使うライブラリの `.lig` と `.dll`、それに `fields.lig` が要る。`window.lig` を使うなら `page.html` も要る。`window.dll` には Microsoft の WebView2 の部品が入っているので、配るときは `WebView2-LICENSE.txt` も一緒に入れる。`lig main.lig --compile` で作った `main.exe` なら、`.lig` は要らない。

自分で作ったアプリも、フォルダごと zip にすれば、LIG を入れていない人に渡せる。

DLL はリポジトリに入れていない。Visual Studio の「C++ によるデスクトップ開発」がある Windows なら、次のコマンドで作れる。

```powershell
powershell -ExecutionPolicy Bypass -File stdlib\app\build.ps1
```

[audit/windows/app.ps1](https://github.com/lig-lang/lig/blob/main/audit/windows/app.ps1) が、直接実行とコンパイル後の両方を Windows の画面で確かめる。
