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

/// 構文解析の入れ子の深さ。仕様は「少なくとも1万段までは動く。超えたら Error」とだけ
/// 決めている（#21 の B9）。1万段が読めることと、深すぎるときの Error の文（Python 版と
/// 同じ）だけを確かめる。
#[test]
fn parse_nesting_depth() {
    let dir = std::env::temp_dir().join(format!("lig-cli-depth-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let prog = dir.join("deep.lig");
    let run = |n: usize| {
        let src = format!("print(\"a\")\nx = {}1{}\n", "(".repeat(n), ")".repeat(n));
        std::fs::write(&prog, src).unwrap();
        Command::new(env!("CARGO_BIN_EXE_lig"))
            .arg(&prog)
            .output()
            .unwrap()
    };
    let ok = run(10_000);
    // 構文に誤りはないので、構文解析は通る（実行はまだしない）
    assert_eq!(ok.status.code(), Some(2));
    let deep = run(100_000);
    std::fs::remove_dir_all(&dir).unwrap();
    assert_eq!(deep.status.code(), Some(1));
    assert_eq!(
        deep.stderr,
        b"Error: the program is nested too deeply (line 2)\n"
    );
}
