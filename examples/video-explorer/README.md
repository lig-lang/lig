# 動画管理ソフト

フォルダの動画を一覧から選んで再生し、フォルダごとにメモを残す、Windows 用のウィンドウアプリ。画面は Windows 11 に入っている WebView2 で表示する。

## 使い方

`lig.exe` を PATH に置き、`start.cmd` をダブルクリックする。初回だけ、WebView2 につなぐ部品を Microsoft の配布元（nuget.org）から `window/webview2` に取得する。取得した後はインターネット接続は要らない。

`lig main.lig --compile` で `main.exe` を作ると、`lig.exe` がなくても動く。コンパイルに失敗するときは、英数字だけの名前のフォルダで試す。配布するときは `start.cmd`、`main.exe`、`window` フォルダをまとめる。

一覧には mp4、m4v、webm を出す。メモはそのフォルダの `フォルダーのメモ.txt` に保存する。動画は変更しない。

## window.lig の書き方

部品を作って名前を付け、画面と同じ形に並べる。

```lig
import "window/window.lig"

function greet()
    answer.text = "こんにちは、" + name.text

name = textbox()
answer = label("名前を入れてください")

window("あいさつ", & [
    name,
    [button("あいさつする", greet), answer]
])
```

- 並びは、外側が縦、その中の `[ ]` が横、さらに中が縦、と交互に変わる。文字列はそのまま文として出る。
- ボタンや一覧には、選んだときに呼ぶ関数を渡す。
- `answer.text = …` のように部品の箱へ入れると、関数が終わったときに画面が変わる。人が入力した内容も同じ箱に入っている。
- `window` は閉じるまで戻らないので、最後に書く。3つ目に関数を渡すと、閉じる前に呼ぶ。

| 部品 | 箱 |
| --- | --- |
| `label(文)` | `text` |
| `button(文, 関数)` | `text`、`enabled` |
| `list(関数)` | `items`（文字列の並び）、`selected`（選んだ文字列） |
| `textbox()` | `text`、`enabled` |
| `video()` | `file`（動画のパス） |

| 関数 | 動作 |
| --- | --- |
| `notify(文)` | 知らせを出し、閉じるまで待つ。 |
| `confirm(文)` | はい・いいえを聞き、`true` か `false` を返す。 |
| `askfolder(題名)` | フォルダを選ばせ、パスを返す。やめたときは `""`。 |
| `listfolder(パス)` | 中にあるフォルダとファイルの名前を、`["ok": true, "folders": …, "files": …]` で返す。 |
| `refresh()` | 長い処理の途中で、ここまでの変更を画面に出す。 |

## 仕組み

| ファイル | 役割 |
| --- | --- |
| [main.lig](main.lig) | アプリ本体。 |
| [window/window.lig](window/window.lig) | 部品と、画面とのやり取り。 |
| [window/page.html](window/page.html) | 部品の表示。 |
| [window/host.ps1](window/host.ps1) | LIG のプログラムと WebView2 をつなぐ。フォルダの選択と一覧も受け持つ。 |

[audit/windows/video-explorer.ps1](../../audit/windows/video-explorer.ps1) が、直接実行とコンパイル後の両方を Windows の画面で確かめる。
