//! lig の処理系（Rust 版）。`lig program.lig [引数…]` で実行する（#69）。
//!
//! 段階2の途中：字句解析と構文解析まで作った。構文の Error は Python 版と同じ文で
//! 出す。プログラムの実行は、この後の PR で足していく。

#![forbid(unsafe_code)]

mod ast;
mod error;
mod lexer;
mod names;
mod num;
mod parser;

use std::env;
use std::fs;
use std::io::{self, Write};
use std::process::ExitCode;

/// 起動の誤り（引数がない、ファイルを読めない）の終了コード。Python 版と同じ。
const EXIT_USAGE: u8 = 2;

/// 深い入れ子を読むためのスタックの大きさ（使わない分は実際には確保されない）。
/// 入れ子は、構文解析の歩数の上限で、スタックがあふれる前に Error にする。
const STACK_SIZE: usize = 4 << 30;

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    let worker = std::thread::Builder::new()
        .stack_size(STACK_SIZE)
        .spawn(move || run(&args, &mut io::stderr()));
    let code = match worker {
        Ok(handle) => handle.join().unwrap_or(1),
        Err(_) => 1,
    };
    ExitCode::from(code)
}

/// 引数を受け取り、終了コードを返す。エラー出力は `err` に書く。
fn run(args: &[String], err: &mut dyn Write) -> u8 {
    let Some(path) = args.first() else {
        let _ = writeln!(err, "usage: lig program.lig [args...]");
        return EXIT_USAGE;
    };
    // バイト列で読む。テキストとして開くと単独の CR が LF に変わってしまう。
    let data = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(e) => {
            let _ = writeln!(err, "cannot read {path}: {}", describe(&e));
            return EXIT_USAGE;
        }
    };
    match check(&data) {
        Err(e) => {
            let _ = writeln!(err, "Error: {e}");
            1
        }
        Ok(()) => {
            let _ = writeln!(
                err,
                "lig (Rust): running programs is not implemented yet (#69)"
            );
            EXIT_USAGE
        }
    }
}

/// ソースを読み、構文を確かめる。
fn check(data: &[u8]) -> error::LigResult<()> {
    let source = lexer::decode_source(data)?;
    let tokens = lexer::tokenize(&source)?;
    parser::parse(tokens)?;
    Ok(())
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
