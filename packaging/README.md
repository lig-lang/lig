# LIG の配布パッケージ

GitHub Actions の **LIG release packages** は、Windows x86-64 のセットアップ用 EXE と Linux amd64 の DEB をビルドする。成果物は CI の Artifacts に保存する。

- Windows はユーザー単位で LIG をインストールして、ユーザーの PATH に追加する。新しいターミナルから `lig` を実行できる。インストーラーは MSYS2 UCRT64 の GCC と関連ファイルを同梱し、LIG はインストール先の GCC を使う。環境変数 `CC` で別のコンパイラを指定できる。
- Linux は Debian 12 の環境でビルドする。DEB を `sudo apt install ./lig_0.3.0_amd64.deb` でインストールすると、APT がネイティブコンパイルの依存パッケージもインストールする。サンプルとライブラリは `/usr/share/lig` に置かれる。

CI はインストール済みのコマンドで直接実行、`--run`、`--compile`、生成ファイルの単独実行を確認する。

## WinGet への登録

テスト済みインストーラーを、ホームページからたどれるバージョン固有の公開 HTTPS URL に置く。WinGetCreate の `wingetcreate new` にその URL を入力すると、ファイルの SHA-256 を含むマニフェストを作成できる。パッケージ ID の候補は `LigLang.LIG`。リポジトリで ID が使えることを確認してからマニフェストを提出する。

Windows のビルドは、同梱した MSYS2 パッケージのバージョン一覧を `toolchain/packages.txt` に保存する。公開インストーラーを配布するときは、その一覧に対応するソースの配布場所も用意する。パッケージの情報とソースは [MSYS2 Packages](https://packages.msys2.org/repos/ucrt64) で確認できる。
