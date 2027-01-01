# 動画管理ソフト

フォルダの動画を一覧から選んで再生し、フォルダごとにメモを残す、Windows 用のアプリ。LIG の app ライブラリで作った。

`start.cmd` をダブルクリックして使う。`main.exe` を直接ダブルクリックしても動くが、黒い画面も出る。

一覧には mp4、m4v、webm を出す。メモはそのフォルダの `フォルダーのメモ.txt` に保存する。動画は変更しない。

`main.lig` を直したときは、`lig main.lig --compile` で `main.exe` を作り直す。`main.exe` を消しておけば、PATH にある `lig` で `main.lig` をそのまま動かす。
