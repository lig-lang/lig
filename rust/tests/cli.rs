//! 実行ファイルを起動して確かめる。

use std::process::Command;

#[test]
fn usage_without_arguments() {
    let out = Command::new(env!("CARGO_BIN_EXE_lig")).output().unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert_eq!(out.stdout, b"");
    assert_eq!(out.stderr, b"usage: lig program.lig [args...]\n");
}

#[test]
fn syntax_error_like_python() {
    let dir = std::env::temp_dir().join(format!("lig-cli-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let prog = dir.join("bad.lig");
    std::fs::write(&prog, "print(\"a\")\nx = \"\\z\"\n").unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_lig"))
        .arg(&prog)
        .output()
        .unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
    assert_eq!(out.status.code(), Some(1));
    assert_eq!(out.stdout, b"");
    assert_eq!(out.stderr, b"Error: invalid escape \\z (line 2)\n");
}
