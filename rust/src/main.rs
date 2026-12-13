//! lig の処理系（Rust 版）。`lig program.lig [引数…]` で実行する（#69）。
//!
//! 段階2の途中：字句解析・構文解析と、最上位の `=`・式の文・組み込みの演算子・
//! 数・str・ベクトル・一部の組み込みの関数の実行まで作った。まだ作っていないものを
//! 使うプログラムは、実行せずに「まだ実行しない」と出して終わる。

#![forbid(unsafe_code)]

mod ast;
mod builtins;
mod compile;
mod error;
mod frame;
mod interp;
mod lexer;
mod names;
mod num;
mod parser;
mod resolver;
mod rng;
mod value;
mod width;

use std::env;
use std::fs;
use std::io::{self, IsTerminal, Write};
use std::process::ExitCode;

/// 起動の誤り（引数がない、ファイルを読めない）の終了コード。Python 版と同じ。
const EXIT_USAGE: u8 = 2;

/// 深い入れ子を読み、計算するためのスタックの大きさ（使わない分は実際には確保されない）。
/// 入れ子は、構文解析と実行の歩数の上限で、スタックがあふれる前に Error にする。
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
    let compiled = match prepare(&data) {
        Err(e) => {
            let _ = writeln!(err, "Error: {e}");
            return 1;
        }
        Ok(Err(compile::CompileFail::Lig(e))) => {
            let _ = writeln!(err, "Error: {e}");
            return 1;
        }
        Ok(Err(compile::CompileFail::NotImplemented(compile::NotImplemented(what)))) => {
            let _ = writeln!(
                err,
                "lig (Rust): running programs that use {what} is not implemented yet (#69)"
            );
            return EXIT_USAGE;
        }
        Ok(Ok(compiled)) => compiled,
    };
    let stdout = io::stdout();
    // 端末に出すときは print のたびに出し、そうでなければためてよい（仕様 9、#57）
    let flush_each = stdout.is_terminal();
    let mut out = io::BufWriter::new(stdout.lock());
    let result = interp::Interp::new(&mut out, flush_each).run(compiled);
    // ためた出力を、終わる前と Error を書く前に出し切る
    let _ = out.flush();
    match result {
        Ok(()) => 0,
        Err(e) => {
            let _ = writeln!(err, "Error: {e}");
            1
        }
    }
}

/// ソースを読み、構文を確かめ、実行前の表を作る。
fn prepare(data: &[u8]) -> error::LigResult<Result<compile::Compiled, compile::CompileFail>> {
    let source = lexer::decode_source(data)?;
    let tokens = lexer::tokenize(&source)?;
    let program = parser::parse(tokens)?;
    Ok(compile::compile(&program))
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
