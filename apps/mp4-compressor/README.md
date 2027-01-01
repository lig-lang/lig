# MP4一括圧縮ツール

複数の MP4 を H.264 と AAC で順に圧縮する、Windows 用のアプリ。LIG の app ライブラリで作った。

1. `ffmpeg.exe` と `ffprobe.exe` を、PATH の通った場所かこのフォルダに置く。
2. `start.cmd` をダブルクリックする。`main.exe` を直接ダブルクリックしても動くが、黒い画面も出る。

出力先は、最初に選んだ動画のフォルダに作る `compressed`。同じ名前のファイルがあればスキップする。元の動画は変更しない。変換後の長さが元より1秒を超えて短ければエラーにし、出力を残さない。`ffprobe.exe` がなくても圧縮できるが、進み具合と長さの確認は出ない。

`main.lig` を直したときは、`lig main.lig --compile` で `main.exe` を作り直す。`main.exe` を消しておけば、PATH にある `lig` で `main.lig` をそのまま動かす。
