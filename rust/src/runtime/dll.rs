//! Calling functions of DLLs that are made for LIG: `const char *name(const char *text)`, in UTF-8.
//! compiler/runtime_dll.h has the same behavior.
//!
//! A DLL whose function has another form cannot be told apart, so it can stop the whole program.

use std::{
    cell::RefCell,
    collections::HashMap,
    ffi::{CStr, CString, c_char, c_void},
    path::{Path, PathBuf},
};

type Function = unsafe extern "C" fn(*const c_char) -> *const c_char;

thread_local! {
    static FUNCTIONS: RefCell<HashMap<(PathBuf, String), Function>> = RefCell::default();
}

/// Calls `name` in the DLL at `requested`. A relative path starts at the folder of `source`.
pub(super) fn call(source: &Path, requested: &str, name: &str, text: &str) -> Result<String, String> {
    let (Ok(name_c), Ok(text_c), false) = (CString::new(name), CString::new(text), requested.contains('\0')) else {
        return Err("calldll cannot pass \"\\u{0}\"".into());
    };
    let mut path = plain(source).parent().unwrap_or(Path::new("")).join(requested);
    // A program from `lig compile` knows its sources only by their way from the main file.
    if path.is_relative() {
        let program = std::env::current_exe().map_err(|err| format!("cannot find the folder of the program: {err}"))?;
        path = program.parent().unwrap_or(Path::new("")).join(path);
    }
    let key = (path, name.to_owned());
    let known = FUNCTIONS.with_borrow(|functions| functions.get(&key).copied());
    let function = match known {
        Some(function) => function,
        None => {
            if !key.0.is_file() { return Err(format!("cannot open {requested}: file not found")); }
            let module = system::open(&key.0).map_err(|reason| format!("cannot open {requested}: {reason}"))?;
            let address = system::find(module, &name_c);
            if address.is_null() { return Err(format!("{requested} has no function \"{name}\"")); }
            // SAFETY: the rules for DLLs require this form. The DLL is never closed, so the address stays valid.
            let function = unsafe { std::mem::transmute::<*mut c_void, Function>(address) };
            FUNCTIONS.with_borrow_mut(|functions| functions.insert(key, function));
            function
        }
    };
    // SAFETY: `text_c` lives until the function returns. The answer is copied before the next call can change it.
    let answer = unsafe {
        let answer = function(text_c.as_ptr());
        if answer.is_null() { return Err(format!("\"{name}\" in {requested} returned NULL")); }
        CStr::from_ptr(answer)
    };
    answer.to_str().map(str::to_owned)
        .map_err(|_| format!("\"{name}\" in {requested} returned text that is not valid UTF-8"))
}

/// Canonical Windows paths start with \\?\, which turns off "/" and "..".
fn plain(path: &Path) -> PathBuf {
    if cfg!(windows) && let Some(text) = path.to_str() {
        if let Some(share) = text.strip_prefix(r"\\?\UNC\") { return format!(r"\\{share}").into(); }
        if let Some(rest) = text.strip_prefix(r"\\?\") { return rest.into(); }
    }
    path.to_owned()
}

#[cfg(unix)]
mod system {
    use super::*;
    use std::{ffi::c_int, os::unix::ffi::OsStrExt};

    const RTLD_NOW: c_int = 2;

    unsafe extern "C" {
        fn dlopen(path: *const c_char, flags: c_int) -> *mut c_void;
        fn dlsym(module: *mut c_void, name: *const c_char) -> *mut c_void;
        fn dlerror() -> *const c_char;
    }

    pub(super) fn open(path: &Path) -> Result<*mut c_void, String> {
        let path = CString::new(path.as_os_str().as_bytes()).map_err(|_| "invalid path")?;
        // SAFETY: `path` ends with 0. dlerror returns the reason right after a failure of the same thread.
        unsafe {
            let module = dlopen(path.as_ptr(), RTLD_NOW);
            if !module.is_null() { return Ok(module); }
            let reason = dlerror();
            Err(if reason.is_null() { "unknown reason".into() } else { CStr::from_ptr(reason).to_string_lossy().into_owned() })
        }
    }

    pub(super) fn find(module: *mut c_void, name: &CStr) -> *mut c_void {
        // SAFETY: `module` comes from `open`, and `name` ends with 0.
        unsafe { dlsym(module, name.as_ptr()) }
    }
}

#[cfg(windows)]
mod system {
    use super::*;
    use std::{io, os::windows::ffi::OsStrExt, ptr};

    // Other DLLs that it needs come from its own folder or from Windows, never from the working directory.
    const LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR: u32 = 0x100;
    const LOAD_LIBRARY_SEARCH_SYSTEM32: u32 = 0x800;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn LoadLibraryExW(path: *const u16, file: *mut c_void, flags: u32) -> *mut c_void;
        fn GetProcAddress(module: *mut c_void, name: *const c_char) -> *mut c_void;
    }

    pub(super) fn open(path: &Path) -> Result<*mut c_void, String> {
        let path = std::path::absolute(path).map_err(|_| "invalid path")?;
        let path: Vec<u16> = path.as_os_str().encode_wide().chain([0]).collect();
        // SAFETY: `path` ends with 0.
        let module = unsafe {
            LoadLibraryExW(path.as_ptr(), ptr::null_mut(), LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32)
        };
        if !module.is_null() { return Ok(module); }
        Err(match io::Error::last_os_error().raw_os_error() {
            Some(193) => "not a 64-bit DLL".into(),
            Some(126) => "another DLL that it needs was not found".into(),
            error => format!("Windows error {}", error.unwrap_or(0)),
        })
    }

    pub(super) fn find(module: *mut c_void, name: &CStr) -> *mut c_void {
        // SAFETY: `module` comes from `open`, and `name` ends with 0.
        unsafe { GetProcAddress(module, name.as_ptr()) }
    }
}
