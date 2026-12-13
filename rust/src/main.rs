//! lig の処理系（Rust 版）。`lig program.lig [引数…]` で実行する（#69）。
//!
//! 段階1では、起動の形とファイルの読み込みだけを作る。プログラムの実行は
//! 段階2から足していく。

#![forbid(unsafe_code)]

use std::env;
use std::fs;
use std::io::{self, Write};
use std::process::ExitCode;

/// 起動の誤り（引数がない、ファイルを読めない）の終了コード。Python 版と同じ。
const EXIT_USAGE: u8 = 2;

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    let code = run(&args, &mut io::stderr());
    ExitCode::from(code)
}

/// 引数を受け取り、終了コードを返す。エラー出力は `err` に書く。
fn run(args: &[String], err: &mut dyn Write) -> u8 {
    let Some(path) = args.first() else {
        let _ = writeln!(err, "usage: lig program.lig [args...]");
        return EXIT_USAGE;
    };
    // バイト列で読む。UTF-8 の確かめと改行の扱いは、字句解析で行う（段階2）。
    let _source = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(e) => {
            let _ = writeln!(err, "cannot read {path}: {}", describe(&e));
            return EXIT_USAGE;
        }
    };
    let _ = writeln!(
        err,
        "lig (Rust): running programs is not implemented yet (#69)"
    );
    EXIT_USAGE
}

/// OS のエラーの説明。Python の `strerror` と同じく、`(os error N)` を付けない。
fn describe(e: &io::Error) -> String {
    let text = e.to_string();
    match text.rfind(" (os error ") {
        Some(i) => text[..i].to_string(),
        None => text,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run_with(args: &[&str]) -> (u8, String) {
        let args: Vec<String> = args.iter().map(|s| s.to_string()).collect();
        let mut err = Vec::new();
        let code = run(&args, &mut err);
        (code, String::from_utf8(err).unwrap())
    }

    #[test]
    fn usage_without_arguments() {
        assert_eq!(
            run_with(&[]),
            (2, "usage: lig program.lig [args...]\n".to_string())
        );
    }

    #[test]
    fn missing_file() {
        let (code, err) = run_with(&["no-such-file.lig"]);
        assert_eq!(code, 2);
        assert_eq!(
            err,
            "cannot read no-such-file.lig: No such file or directory\n"
        );
    }
}
