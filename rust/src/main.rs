mod runtime;
mod syntax;

use std::{env, path::Path, process::ExitCode};

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let Some(path) = args.next() else {
        eprintln!("Usage: lig program.lig [arguments…]");
        return ExitCode::FAILURE;
    };

    match runtime::run(Path::new(&path), args.map(|arg| arg.to_string_lossy().into_owned()).collect()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("Error: {error}");
            ExitCode::FAILURE
        }
    }
}
