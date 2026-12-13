//! 実行ファイルを起動して確かめる。

use std::process::Command;

#[test]
fn usage_without_arguments() {
    let out = Command::new(env!("CARGO_BIN_EXE_lig")).output().unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert_eq!(out.stdout, b"");
    assert_eq!(out.stderr, b"usage: lig program.lig [args...]\n");
}
