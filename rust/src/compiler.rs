mod emit;

use crate::{runtime, syntax::Result};
use std::{
    env, ffi::OsString, fs, io,
    path::{Path, PathBuf},
    process::{Command, ExitStatus},
    time::{SystemTime, UNIX_EPOCH},
};

const RUNTIME_SOURCES: &[(&str, &str)] = &[
    ("syntax.rs", include_str!("syntax.rs")),
    ("runtime.rs", include_str!("runtime.rs")),
    ("runtime/memory.rs", include_str!("runtime/memory.rs")),
    ("runtime/names.rs", include_str!("runtime/names.rs")),
    ("runtime/builtins.rs", include_str!("runtime/builtins.rs")),
    ("runtime/builtins/ml.rs", include_str!("runtime/builtins/ml.rs")),
    ("runtime/builtins/width.rs", include_str!("runtime/builtins/width.rs")),
];

pub fn compile(source: &Path, output: &Path) -> Result<()> {
    let output = env::current_dir().map_err(|err| err.to_string())?.join(output);
    if fs::symlink_metadata(&output).is_ok() {
        return Err(format!("output already exists: {}", output.display()));
    }

    let generated = runtime::compile_modules(source, emit::programs)?;
    let parent = output.parent().ok_or("invalid output path")?;
    let scratch = BuildDirectory::create(parent).map_err(|err| {
        format!("cannot create build directory in {}: {err}", parent.display())
    })?;
    let root = &scratch.0;
    for (path, contents) in RUNTIME_SOURCES {
        let path = root.join(path);
        fs::create_dir_all(path.parent().unwrap_or(root))
            .and_then(|()| fs::write(&path, contents))
            .map_err(|err| format!("cannot write runtime source {}: {err}", path.display()))?;
    }
    fs::write(root.join("main.rs"), generated).map_err(|err| err.to_string())?;

    let executable = root.join(format!("program{}", env::consts::EXE_SUFFIX));
    let rustc = env::var_os("RUSTC").unwrap_or_else(|| "rustc".into());
    let result = Command::new(&rustc)
        .current_dir(root)
        .args(["--edition=2024", "--crate-name", "lig_compiled", "-C", "opt-level=2", "main.rs", "-o"])
        .arg(&executable)
        .output().map_err(|err| format!("cannot run Rust compiler {rustc:?}: {err}"))?;
    if !result.status.success() {
        let diagnostics = String::from_utf8_lossy(&result.stderr);
        return Err(format!("Rust compilation failed ({}):\n{}", result.status, diagnostics.trim_end()));
    }

    // Build beside the destination and publish only a finished executable.
    // The hard link fails if another process has already created the output.
    fs::hard_link(&executable, &output)
        .map_err(|err| format!("cannot create {}: {err}", output.display()))
}

#[cfg(all(any(target_os = "linux", target_os = "windows"), target_arch = "x86_64"))]
pub fn compile_native(source: &Path, output: &Path) -> Result<()> {
    const SOURCES: &[(&str, &[u8])] = &[
        ("native.lig", include_bytes!("../../compiler/native.lig")),
        ("frontend.lig", include_bytes!("../../compiler/frontend.lig")),
        ("modules.lig", include_bytes!("../../compiler/modules.lig")),
        ("runtime.s", include_bytes!("../../compiler/runtime.s")),
        ("runtime_support.c", include_bytes!("../../compiler/runtime_support.c")),
        ("runtime_width.h", include_bytes!("../../compiler/runtime_width.h")),
        ("runtime_unicode.h", include_bytes!("../../compiler/runtime_unicode.h")),
    ];
    let output = env::current_dir().map_err(|err| err.to_string())?.join(output);
    if fs::symlink_metadata(&output).is_ok() {
        return Err(format!("output already exists: {}", output.display()));
    }
    let parent = output.parent().ok_or("invalid output path")?;
    let scratch = BuildDirectory::create(parent).map_err(|err| {
        format!("cannot create build directory in {}: {err}", parent.display())
    })?;
    for (name, bytes) in SOURCES {
        fs::write(scratch.0.join(name), bytes)
            .map_err(|err| format!("cannot write compiler source {name}: {err}"))?;
    }

    let assembly = scratch.0.join("program.s");
    let bootstrap = env::current_exe().map_err(|err| err.to_string())?;
    let mut generator = Command::new(bootstrap);
    generator.arg(scratch.0.join("native.lig"))
        .arg("--")
        .arg(source)
        .arg(&assembly)
        .arg(scratch.0.join("runtime.s"));
    if cfg!(windows) {
        generator.arg("windows");
    }
    let result = generator.output().map_err(|err| format!("cannot start LIG compiler: {err}"))?;
    if !result.status.success() {
        let diagnostic = String::from_utf8_lossy(&result.stderr);
        let diagnostic = diagnostic.trim_end();
        return Err(diagnostic.strip_prefix("Error: ").unwrap_or(diagnostic).to_owned());
    }

    let executable = scratch.0.join(format!("program{}", env::consts::EXE_SUFFIX));
    let mut linker = native_linker()?;
    if cfg!(windows) {
        linker.args(["-municode", "-mno-red-zone", "-Wl,--no-insert-timestamp"]);
    }
    let result = linker.arg(&assembly)
        .arg(scratch.0.join("runtime_support.c"))
        .arg("-o").arg(&executable)
        .arg("-lm")
        .output().map_err(|err| format!("cannot run C compiler {:?}: {err}", linker.get_program()))?;
    if !result.status.success() {
        return Err(format!("native link failed ({}):\n{}", result.status,
            String::from_utf8_lossy(&result.stderr).trim_end()));
    }
    fs::hard_link(&executable, &output)
        .map_err(|err| format!("cannot create {}: {err}", output.display()))
}

#[cfg(all(any(target_os = "linux", target_os = "windows"), target_arch = "x86_64"))]
fn native_linker() -> Result<Command> {
    if let Some(cc) = env::var_os("CC") {
        return Ok(Command::new(cc));
    }
    if cfg!(windows) {
        let lig = env::current_exe().map_err(|err| err.to_string())?;
        if let Some(directory) = lig.parent() {
            let toolchain = directory.join("toolchain");
            let bin = toolchain.join("bin");
            let gcc = bin.join("gcc.exe");
            if gcc.is_file() {
                let inherited = env::var_os("PATH").unwrap_or_default();
                let search_path = std::iter::once(bin).chain(env::split_paths(&inherited));
                let path = env::join_paths(search_path).map_err(|err| err.to_string())?;
                let mut libraries = toolchain.join("lib").into_os_string();
                libraries.push("/");
                let mut command = Command::new(gcc);
                command.env("PATH", path)
                    .arg("-idirafter").arg(toolchain.join("include"))
                    .arg("-B").arg(libraries);
                return Ok(command);
            }
        }
        return Ok(Command::new("gcc"));
    }
    Ok(Command::new("cc"))
}

#[cfg(not(all(any(target_os = "linux", target_os = "windows"), target_arch = "x86_64")))]
pub fn compile_native(_source: &Path, _output: &Path) -> Result<()> {
    Err("native compilation requires x86-64 Linux or Windows".into())
}

pub fn compile_and_run(source: &Path, args: impl IntoIterator<Item = OsString>) -> Result<ExitStatus> {
    let temp = env::current_dir().map_err(|err| err.to_string())?.join(env::temp_dir());
    let scratch = BuildDirectory::create(&temp)
        .map_err(|err| format!("cannot create temporary directory in {}: {err}", temp.display()))?;
    let executable = scratch.0.join(format!("run{}", env::consts::EXE_SUFFIX));
    compile_native(source, &executable)?;
    Command::new(&executable)
        .args(args)
        .status()
        .map_err(|err| format!("cannot run compiled program: {err}"))
}

pub fn default_output(source: &Path) -> Result<PathBuf> {
    let stem = source.file_stem().ok_or("invalid source path")?;
    let mut filename = stem.to_os_string();
    filename.push(env::consts::EXE_SUFFIX);
    Ok(source.with_file_name(filename))
}

struct BuildDirectory(PathBuf);

impl BuildDirectory {
    fn create(parent: &Path) -> io::Result<Self> {
        let timestamp = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        for attempt in 0..32 {
            let path = parent.join(format!(".lig-build-{}-{timestamp}-{attempt}", std::process::id()));
            match builder.create(&path) {
                Ok(()) => return Ok(Self(path)),
                Err(err) if err.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(err) => return Err(err),
            }
        }
        Err(io::Error::new(io::ErrorKind::AlreadyExists, "no available build-directory name"))
    }
}

impl Drop for BuildDirectory {
    fn drop(&mut self) { let _ = fs::remove_dir_all(&self.0); }
}
