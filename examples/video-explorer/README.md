# 動画管理ソフト

フォルダの動画を一覧から選んで再生し、フォルダごとにメモを残す、Windows 用のウィンドウアプリ。[window ライブラリ](../../stdlib/window/README.md)で作った。

## 使い方

`stdlib/window` をこのフォルダにコピーし、`start.cmd` をダブルクリックする。`main.exe` がなければ、PATH にある `lig` で動かす。`lig main.lig` を実行してもよい。

配布するときは、`lig main.lig --compile` で作った `main.exe` と、`start.cmd`、`window` フォルダをまとめる。`main.exe` を直接ダブルクリックしても動くが、黒い画面も出る。

一覧には mp4、m4v、webm を出す。メモはそのフォルダの `フォルダーのメモ.txt` に保存する。動画は変更しない。
