mod compiler;
mod runtime;
mod syntax;

use std::{env, ffi::OsString, path::Path, process::{self, ExitStatus}};

const USAGE: &str = "Usage: lig program.lig [--] [arguments…]\n       lig program.lig --step [line] [--] [arguments…]\n       lig program.lig --compile\n       lig program.lig --run [--] [arguments…]\n       lig --version";

fn main() {
    match run() {
        Ok(0) => {}
        Ok(code) => process::exit(code),
        Err(error) => {
            eprintln!("Error: {error}");
            process::exit(1);
        }
    }
}

fn run() -> syntax::Result<i32> {
    let mut args = env::args_os().skip(1);
    let Some(command) = args.next() else {
        eprintln!("{USAGE}");
        return Ok(1);
    };
    if command == "--help" || command == "-h" {
        println!("{USAGE}");
        return Ok(0);
    }
    if command == "--version" || command == "-V" {
        if args.next().is_some() {
            return Err(USAGE.into());
        }
        println!("lig {}", env!("LIG_VERSION"));
        return Ok(0);
    }
    if command == "compile" {
        compile_command(args.collect())?;
        return Ok(0);
    }

    let source = Path::new(&command);
    let mut args = args.peekable();
    match args.peek().and_then(|arg| arg.to_str()) {
        Some("--compile") => {
            args.next();
            if args.next().is_some() {
                return Err(USAGE.into());
            }
            compiler::compile_native(source, &source.with_extension("exe"))?;
            Ok(0)
        }
        Some("--run") => {
            args.next();
            if args.peek().is_some_and(|arg| arg == "--") {
                args.next();
            }
            compiler::compile_and_run(source, args).map(exit_code)
        }
        option => {
            let step = option == Some("--step");
            let mut line = None;
            if step {
                args.next();
                line = args.peek().and_then(|arg| arg.to_str()?.parse().ok());
                if line.is_some() { args.next(); }
            }
            if args.peek().is_some_and(|arg| arg == "--") {
                args.next();
            }
            let args = args.map(|arg| arg.to_string_lossy().into_owned()).collect();
            runtime::run(source, args, step.then_some(line))?;
            Ok(0)
        }
    }
}

fn exit_code(status: ExitStatus) -> i32 {
    if let Some(code) = status.code() {
        return code;
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::ExitStatusExt;
        if let Some(signal) = status.signal() {
            return 128 + signal;
        }
    }
    1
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
