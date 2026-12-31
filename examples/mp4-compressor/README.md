# MP4 一括圧縮ツール

複数の MP4 を H.264 と AAC で順に圧縮する、Windows 用のウィンドウアプリ。LIG に外部プログラムの起動やウィンドウがない状態で、どこまで LIG で書けるかを試している。

## 使い方

1. `ffmpeg.exe` と `ffprobe.exe` を PATH の通った場所か、このフォルダに置く。
2. `lig main.lig --compile` で `main.exe` を作る。`lig.exe` が PATH にあれば、作らなくても動く。
3. `start.cmd` をダブルクリックする。

出力先は、最初に選んだ動画のフォルダに作る `compressed`。同じ名前のファイルがあればスキップする。元の動画は変更しない。変換後の長さが元より1秒を超えて短ければエラーにし、出力を残さない。

配布に必要なファイルは `start.cmd`、`host.ps1`、`main.exe` の3つ。

## 仕組み

| ファイル | 役割 |
| --- | --- |
| [main.lig](main.lig) | アプリ本体。画面の部品、変換の順番、FFmpeg の引数、進捗、エラーの扱いを決める。 |
| [window.lig](window.lig) | 画面係とのやり取り。 |
| [host.ps1](host.ps1) | 画面係。ウィンドウの表示、プログラムの起動、ファイル操作を LIG の指示どおりに行う。動画の圧縮のことは知らない。 |

画面係が LIG のプログラムを起動し、標準入出力でつなぐ。LIG は指示を、画面係は出来事を、それぞれ1行ずつ送る。項目はタブで区切り、項目の中の `%`、タブ、改行は `%25`、`%09`、`%0D`、`%0A` と書く。

```text
LIG → 画面係    button  start  一括圧縮を開始  end
画面係 → LIG    click   start
```

## 確認

[audit/windows/mp4-compressor.ps1](../../audit/windows/mp4-compressor.ps1) が Windows の画面を実際に操作し、圧縮、キャンセル、変換中の終了を、直接実行とコンパイル後の両方で確かめる。
