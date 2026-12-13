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
    assert_eq!(ok.status.code(), Some(0));
    let deep = run(100_000);
    std::fs::remove_dir_all(&dir).unwrap();
    assert_eq!(deep.status.code(), Some(1));
    assert_eq!(
        deep.stderr,
        b"Error: the program is nested too deeply (line 2)\n"
    );
}

/// プログラムを一時ファイルに書いて実行し、(終了コード, 標準出力, エラー出力) を返す。
fn run_program(name: &str, source: &str) -> (Option<i32>, String, String) {
    let dir = std::env::temp_dir().join(format!("lig-cli-{}-{name}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let prog = dir.join("prog.lig");
    std::fs::write(&prog, source).unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_lig"))
        .arg(&prog)
        .output()
        .unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
    (
        out.status.code(),
        String::from_utf8_lossy(&out.stdout).into_owned(),
        String::from_utf8_lossy(&out.stderr).into_owned(),
    )
}

/// 実行の入れ子の深さ。1万段が計算できることと、深すぎるときの Error の文（Python 版と
/// 同じ）だけを確かめる（#21 の B9）。
#[test]
fn eval_nesting_depth() {
    let n = 10_000;
    let cases = [
        (
            "parens",
            format!("x = {}1{}\nprint(tostr(x))\n", "(".repeat(n), ")".repeat(n)),
            "1\n",
        ),
        (
            "vector",
            format!(
                "x = {}{}\nprint(tostr(count(x)))\n",
                "[".repeat(n),
                "]".repeat(n)
            ),
            "1\n",
        ),
        (
            "negate",
            format!("x = {}1\nprint(tostr(x))\n", "- ".repeat(n)),
            "1\n",
        ),
        (
            "calls",
            format!(
                "x = {}1{}\nprint(tostr(x))\n",
                "count([".repeat(n),
                "])".repeat(n)
            ),
            "1\n",
        ),
        (
            "power",
            format!("x = {}1\nprint(tostr(x))\n", "1 ^ ".repeat(n)),
            "1\n",
        ),
    ];
    for (name, source, expected) in cases {
        let (code, out, err) = run_program(name, &source);
        assert_eq!(
            (code, out.as_str(), err.as_str()),
            (Some(0), expected, ""),
            "{name}"
        );
    }
    // 構文解析は通り、実行で上限に当たる深さ（前の文の出力は出る）
    let deep = format!("print(\"a\")\nx = {}1\n", "- ".repeat(300_000));
    let (code, out, err) = run_program("deep", &deep);
    assert_eq!(
        (code, out.as_str(), err.as_str()),
        (
            Some(1),
            "a\n",
            "Error: the program is nested too deeply (line 2)\n"
        )
    );
}
