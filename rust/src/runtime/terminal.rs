//! Key input and console output modes.
//!
//! The standard library cannot read a key without waiting for Enter, so this file calls the
//! operating system directly. It is the only part of the interpreter that uses `unsafe`.
//! `compiler/runtime_terminal.h` has the same behavior for native executables.

pub(super) use system::{enable_output, forget_repeats, readkey, restore_output};

#[cfg(any(target_os = "linux", target_os = "windows"))]
const NOT_A_TERMINAL: &str = "readkey requires standard input to be a terminal";

#[cfg(target_os = "linux")]
mod system {
    use super::NOT_A_TERMINAL;
    use crate::syntax::Result;
    use std::io;

    #[repr(C)]
    #[derive(Clone, Copy, Default)]
    struct Termios {
        input: u32,
        output: u32,
        control: u32,
        local: u32,
        discipline: u8,
        characters: [u8; 32],
        speeds: [u32; 2],
    }

    #[repr(C)]
    struct Poll {
        descriptor: i32,
        events: i16,
        returned: i16,
    }

    unsafe extern "C" {
        fn tcgetattr(descriptor: i32, settings: *mut Termios) -> i32;
        fn tcsetattr(descriptor: i32, actions: i32, settings: *const Termios) -> i32;
        fn poll(descriptors: *mut Poll, count: usize, timeout: i32) -> i32;
        fn read(descriptor: i32, buffer: *mut u8, count: usize) -> isize;
        fn kill(process: i32, signal: i32) -> i32;
    }

    const STDIN: i32 = 0;
    const ISIG: u32 = 0o1;
    const ICANON: u32 = 0o2;
    const ECHO: u32 = 0o10;
    const VINTR: usize = 0;
    const VTIME: usize = 5;
    const VMIN: usize = 6;
    const SIGINT: i32 = 2;
    const POLLIN: i16 = 1;
    // An escape sequence arrives at once. The Esc key sends one byte with nothing after it.
    const SEQUENCE_TIMEOUT: i32 = 50;

    /// Terminal settings that deliver each key, restored when the wait ends.
    struct KeyMode { saved: Termios, keys: Termios }

    impl KeyMode {
        fn start() -> Result<Self> {
            let mut saved = Termios::default();
            // SAFETY: `saved` has the layout of the C library's termios and is writable.
            if unsafe { tcgetattr(STDIN, &mut saved) } != 0 { return Err(NOT_A_TERMINAL.into()); }
            let mut keys = saved;
            // Without ISIG, Ctrl+C arrives as a byte, so the settings are restored before it ends the program.
            keys.local &= !(ISIG | ICANON | ECHO);
            keys.characters[VMIN] = 1;
            keys.characters[VTIME] = 0;
            let mode = Self { saved, keys };
            mode.apply(&mode.keys)?;
            Ok(mode)
        }

        fn apply(&self, settings: &Termios) -> Result<()> {
            // SAFETY: `settings` is a complete termios obtained from tcgetattr.
            while unsafe { tcsetattr(STDIN, 0, settings) } != 0 {
                let error = io::Error::last_os_error();
                if error.kind() != io::ErrorKind::Interrupted { return Err(error.to_string()); }
            }
            Ok(())
        }

        /// Reads one byte. `more` waits only for the rest of a sequence and returns None without it.
        fn byte(&self, more: bool) -> Result<Option<u8>> {
            loop {
                let mut byte = 0;
                let mut descriptor = Poll { descriptor: STDIN, events: POLLIN, returned: 0 };
                // SAFETY: both calls receive one valid, writable element.
                let count = unsafe {
                    match poll(&mut descriptor, 1, if more { SEQUENCE_TIMEOUT } else { -1 }) {
                        0 => return Ok(None),
                        1 => read(STDIN, &mut byte, 1),
                        _ => -1,
                    }
                };
                if count == 0 { return Err("end of input".into()); }
                if count < 0 {
                    let error = io::Error::last_os_error();
                    if error.kind() == io::ErrorKind::Interrupted { continue; }
                    return Err(error.to_string());
                }
                let interrupt = self.saved.characters[VINTR];
                if self.saved.local & ISIG == 0 || interrupt == 0 || byte != interrupt { return Ok(Some(byte)); }
                self.apply(&self.saved)?;
                // SAFETY: sends the signal that the terminal would have sent to this process group.
                unsafe { kill(0, SIGINT) };
                // The program goes on only when it was started with SIGINT ignored.
                self.apply(&self.keys)?;
            }
        }
    }

    impl Drop for KeyMode {
        fn drop(&mut self) { let _ = self.apply(&self.saved); }
    }

    pub(in crate::runtime) fn readkey() -> Result<String> {
        let mode = KeyMode::start()?;
        loop {
            if let Some(key) = decode(&mut |more| mode.byte(more))? { return Ok(key); }
        }
    }

    /// Reads one key. Keys without a name or a character give None.
    fn decode(byte: &mut impl FnMut(bool) -> Result<Option<u8>>) -> Result<Option<String>> {
        let Some(first) = byte(false)? else { return Ok(None) };
        let length = match first {
            b'\r' | b'\n' => return Ok(Some("enter".into())),
            0x08 | 0x7f => return Ok(Some("backspace".into())),
            0x1b => return Ok(escape(byte)?.map(str::to_owned)),
            0x20..=0x7e => 1,
            0xc2..=0xdf => 2,
            0xe0..=0xef => 3,
            0xf0..=0xf4 => 4,
            _ => return Ok(None),
        };
        let mut bytes = vec![first];
        while bytes.len() < length {
            let Some(next) = byte(true)? else { return Ok(None) };
            bytes.push(next);
        }
        Ok(String::from_utf8(bytes).ok().filter(|text| !text.contains(char::is_control)))
    }

    fn escape(byte: &mut impl FnMut(bool) -> Result<Option<u8>>) -> Result<Option<&'static str>> {
        let mut next = byte(true)?;
        while next == Some(0x1b) { next = byte(true)?; }
        let mut parameters = Vec::new();
        let last = match next {
            None => return Ok(Some("esc")),
            Some(b'O') => byte(true)?,
            Some(b'[') => loop {
                match byte(true)? {
                    // The Linux console sends ESC [ [ A for F1.
                    Some(b'[') if parameters.is_empty() => { byte(true)?; return Ok(None); }
                    Some(next @ 0x20..=0x3f) => parameters.push(next),
                    last => break last,
                }
            },
            Some(_) => return Ok(None),
        };
        Ok(match last {
            Some(b'A') => Some("up"),
            Some(b'B') => Some("down"),
            Some(b'C') => Some("right"),
            Some(b'D') => Some("left"),
            Some(b'~') if parameters.split(|&next| next == b';').next() == Some(b"3") => Some("delete"),
            _ => None,
        })
    }

    pub(in crate::runtime) fn forget_repeats() {}
    pub(in crate::runtime) fn enable_output() {}
    pub(in crate::runtime) fn restore_output() {}

    #[cfg(test)]
    mod tests {
        use super::*;

        // None marks a pause after which the terminal sends the next key.
        fn keys(input: &[Option<u8>]) -> Vec<String> {
            let mut rest = input.iter().copied().peekable();
            let mut keys = Vec::new();
            while rest.peek().is_some() {
                let key = decode(&mut |more| {
                    if !more { while rest.peek() == Some(&None) { rest.next(); } }
                    Ok(if rest.peek() == Some(&None) { None } else { rest.next().flatten() })
                });
                keys.extend(key.unwrap());
            }
            keys
        }

        fn bytes(input: &[u8]) -> Vec<String> {
            keys(&input.iter().copied().map(Some).collect::<Vec<_>>())
        }

        #[test]
        fn named_keys() {
            assert_eq!(bytes(b"\x1b[A\x1b[B\x1b[C\x1b[D\x1b[3~"), ["up", "down", "right", "left", "delete"]);
            assert_eq!(bytes(b"\x1bOA\x1b[1;5B\x1b[3;5~\r\n\x7f\x08"),
                ["up", "down", "delete", "enter", "enter", "backspace", "backspace"]);
            assert_eq!(keys(&[Some(0x1b), None, Some(b'['), None, Some(0x1b), Some(0x1b)]), ["esc", "[", "esc"]);
        }

        #[test]
        fn characters() {
            assert_eq!(bytes("a Aあ😀é".as_bytes()), ["a", " ", "A", "あ", "😀", "é"]);
        }

        #[test]
        fn other_keys_are_skipped() {
            // Tab, Ctrl+A, F1, Home, F5, Shift+Tab, Linux console F1, Alt+x, NUL, C1 control
            assert_eq!(bytes(b"\t\x01\x1bOP\x1b[H\x1b[15~\x1b[Z\x1b[[A\x1bx\x00\xc2\x85z"), ["z"]);
            // Invalid UTF-8, including a surrogate and a truncated character
            assert_eq!(bytes(b"\xff\x80\xed\xa0\x80z"), ["z"]);
            assert_eq!(keys(&[Some(0xe3), None, Some(b'z')]), ["z"]);
        }
    }
}

#[cfg(target_os = "windows")]
mod system {
    use super::NOT_A_TERMINAL;
    use crate::syntax::Result;
    use std::{ffi::c_void, io, os::windows::io::AsRawHandle, sync::Mutex};

    /// INPUT_RECORD holding a KEY_EVENT_RECORD, its largest member.
    #[repr(C)]
    #[derive(Default)]
    struct InputRecord {
        event: u16,
        down: i32,
        repeat: u16,
        key: u16,
        scan: u16,
        character: u16,
        modifiers: u32,
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetConsoleMode(console: *mut c_void, mode: *mut u32) -> i32;
        fn SetConsoleMode(console: *mut c_void, mode: u32) -> i32;
        fn ReadConsoleInputW(console: *mut c_void, records: *mut InputRecord, length: u32, count: *mut u32) -> i32;
    }

    const KEY_EVENT: u16 = 1;
    const ALT_KEY: u16 = 0x12;
    const ALT: u32 = 0x3;
    const CONTROL: u32 = 0xc;
    const PROCESSED_OUTPUT: u32 = 0x1;
    const VIRTUAL_TERMINAL: u32 = 0x4;

    static SAVED_OUTPUT: Mutex<Option<u32>> = Mutex::new(None);

    /// The key being held and how many more times it was pressed.
    /// While a program is busy, the console joins these presses into one event with a count.
    static HELD: Mutex<(String, u16)> = Mutex::new((String::new(), 0));

    fn mode(console: *mut c_void) -> Option<u32> {
        let mut mode = 0;
        // SAFETY: `mode` is writable. The call fails when the handle is not a console.
        (unsafe { GetConsoleMode(console, &mut mode) } != 0).then_some(mode)
    }

    // Key events do not depend on the input mode, so there are no settings to change or restore.
    pub(in crate::runtime) fn readkey() -> Result<String> {
        let console = io::stdin().as_raw_handle();
        if mode(console).is_none() { return Err(NOT_A_TERMINAL.into()); }
        let mut held = HELD.lock().unwrap();
        if held.1 > 0 {
            held.1 -= 1;
            return Ok(held.0.clone());
        }
        let mut press = |key: String, repeat: u16| {
            *held = (key.clone(), repeat.saturating_sub(1));
            Ok(key)
        };
        let mut high = None;
        loop {
            let mut record = InputRecord::default();
            let mut count = 0;
            // SAFETY: the buffer holds one INPUT_RECORD, as the length says.
            if unsafe { ReadConsoleInputW(console, &mut record, 1, &mut count) } == 0 {
                return Err(io::Error::last_os_error().to_string());
            }
            if count == 0 || record.event != KEY_EVENT { continue; }
            if record.down == 0 {
                // A character composed with Alt and the number pad comes with the release of Alt.
                if record.key != ALT_KEY || record.character == 0 { continue; }
            } else {
                let name = match record.key {
                    0x26 => "up",
                    0x28 => "down",
                    0x25 => "left",
                    0x27 => "right",
                    0x0d => "enter",
                    0x1b => "esc",
                    0x08 => "backspace",
                    0x2e => "delete",
                    _ => "",
                };
                if !name.is_empty() { return press(name.into(), record.repeat); }
                // AltGr, which types characters, is reported as Ctrl and Alt together.
                if (record.modifiers & ALT != 0) != (record.modifiers & CONTROL != 0) { continue; }
            }
            if record.character == 0 { continue; }
            // A character outside the basic plane arrives as two events.
            let units = high.take().into_iter().chain([record.character]);
            match char::decode_utf16(units).last() {
                Some(Ok(character)) if !character.is_control() => return press(character.into(), record.repeat),
                Some(Err(error)) if error.unpaired_surrogate() < 0xdc00 => high = Some(record.character),
                _ => {}
            }
        }
    }

    /// Drops the rest of a held key when `input` takes over, so that it does not reach a later `readkey`.
    pub(in crate::runtime) fn forget_repeats() { HELD.lock().unwrap().1 = 0; }

    /// Lets the console interpret escape sequences until `restore_output`.
    pub(in crate::runtime) fn enable_output() {
        let console = io::stdout().as_raw_handle();
        let Some(mode) = mode(console) else { return };
        let enabled = mode | PROCESSED_OUTPUT | VIRTUAL_TERMINAL;
        // SAFETY: `console` is a console handle, because its mode was read above.
        if enabled != mode && unsafe { SetConsoleMode(console, enabled) } != 0 {
            *SAVED_OUTPUT.lock().unwrap() = Some(mode);
        }
    }

    pub(in crate::runtime) fn restore_output() {
        if let Some(mode) = SAVED_OUTPUT.lock().unwrap().take() {
            // SAFETY: a mode is saved only for a console handle.
            unsafe { SetConsoleMode(io::stdout().as_raw_handle(), mode) };
        }
    }
}

#[cfg(not(any(target_os = "linux", target_os = "windows")))]
mod system {
    pub(in crate::runtime) fn readkey() -> crate::syntax::Result<String> {
        Err("readkey requires Linux or Windows".into())
    }
    pub(in crate::runtime) fn forget_repeats() {}
    pub(in crate::runtime) fn enable_output() {}
    pub(in crate::runtime) fn restore_output() {}
}
