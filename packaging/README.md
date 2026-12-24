# リリースのバージョン

正式リリースのバージョンは GitHub のタグを正本とする。
`vMAJOR.MINOR`（例: `v0.5`）または `vMAJOR.MINOR.PATCH` のタグを作成すると、
パッケージ生成ワークフローがそのタグを Rust のビルドに渡す。

- `v0.5` → `0.5.0`
- `v1.2.3` → `1.2.3`

インストール後は `lig --version` で確認できる。Windows と Debian の
パッケージは、ビルド済みの LIG 本体が返すバージョンを使用する。
Cargo.toml のバージョンは開発用の固定メタデータであり、リリース番号としては参照しない。

タグ以外の通常の開発ビルドは `0.0.0-dev` と表示する。ローカルでリリース
ビルドを再現する場合は、リリース対象のタグをチェックアウトして
`LIG_RELEASE_TAG=v0.5 cargo build --release --manifest-path rust/Cargo.toml`
のようにタグを渡す。
