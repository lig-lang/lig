mod compiler;
mod runtime;
mod syntax;

use std::{env, ffi::OsString, path::Path, process::ExitCode};

const USAGE: &str = "Usage: lig program.lig [arguments…]\n       lig compile program.lig [-o executable]";

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let Some(command) = args.next() else {
        eprintln!("{USAGE}");
        return ExitCode::FAILURE;
    };
    if command == "--help" || command == "-h" {
        println!("{USAGE}");
        return ExitCode::SUCCESS;
    }

    let result = if command == "compile" {
        compile_command(args.collect())
    } else {
        runtime::run(
            Path::new(&command),
            args.map(|arg| arg.to_string_lossy().into_owned()).collect(),
        )
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("Error: {error}");
            ExitCode::FAILURE
        }
    }
}

fn compile_command(args: Vec<OsString>) -> syntax::Result<()> {
    match args.as_slice() {
        [source] if source == "--help" || source == "-h" => {
            println!("{USAGE}");
            Ok(())
        }
        [source] => {
            let source = Path::new(source);
            compiler::compile(source, &compiler::default_output(source)?)
        }
        [source, option, output] if option == "-o" => compiler::compile(Path::new(source), Path::new(output)),
        _ => Err(USAGE.into()),
    }
}
