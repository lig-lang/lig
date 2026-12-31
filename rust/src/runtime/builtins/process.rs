use super::*;
use std::process::{Command, ExitStatus, Stdio};

// compiler/runtime_process.h has the same behavior.
impl Vm {
    pub(super) fn run_program(&self, program: &str, arguments: &Entries) -> Result<Value> {
        let mut texts = Vec::with_capacity(arguments.len());
        for (_, value) in arguments {
            let Value::Str(text) = value else { return Err("runprogram arguments must be str".into()) };
            texts.push(text.as_ref());
        }
        if program.is_empty() {
            return Ok(self.io_result(Err(io::ErrorKind::NotFound.into())));
        }
        if texts.iter().any(|text| text.contains('\0')) || program.contains('\0') {
            return Ok(self.io_result(Err(io::ErrorKind::InvalidInput.into())));
        }
        // cmd.exe reads the arguments of a batch file by its own rules, so they cannot be passed safely.
        let lower = program.to_ascii_lowercase();
        if cfg!(windows) && (lower.ends_with(".bat") || lower.ends_with(".cmd")) {
            return Ok(self.io_result(Err(io::Error::other("batch files must be run with cmd"))));
        }
        let output = match Command::new(program).args(texts).stdin(Stdio::null()).output() {
            Ok(output) => output,
            Err(err) if err.raw_os_error() == Some(if cfg!(windows) { 193 } else { 8 }) =>
                return Ok(self.io_result(Err(io::Error::other("not a program")))),
            Err(err) => return Ok(self.io_result(Err(err))),
        };
        let text = |bytes: &[u8]| Value::string(String::from_utf8_lossy(bytes).replace("\r\n", "\n"));
        Ok(Value::vector(vec![
            (Some("ok".into()), Value::Bool(true)),
            (Some("value".into()), text(&output.stdout)),
            (Some("error".into()), text(&output.stderr)),
            (Some("code".into()), Value::Int(exit_code(output.status))),
        ]))
    }
}

#[cfg(unix)]
fn exit_code(status: ExitStatus) -> i64 {
    use std::os::unix::process::ExitStatusExt;
    status.code().unwrap_or_else(|| 128 + status.signal().unwrap_or(0)).into()
}

#[cfg(not(unix))]
fn exit_code(status: ExitStatus) -> i64 { status.code().unwrap_or(1).into() }
