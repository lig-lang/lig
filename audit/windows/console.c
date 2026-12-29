/* Runs a program in a new console, sends it keys, and checks the console modes.
 * Usage: console.exe expected-status command-line */
#define WIN32_LEAN_AND_MEAN
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
#include <windows.h>

#define VIRTUAL_TERMINAL 0x4

static HANDLE input, output;

static void check(int ok, const char *what) {
    if (ok)
        return;
    fprintf(stderr, "console: %s (error %lu)\n", what, GetLastError());
    exit(1);
}

static DWORD output_mode(void) {
    DWORD mode;
    check(GetConsoleMode(output, &mode), "cannot read the output mode");
    return mode;
}

static void repeated(int down, WORD key, wchar_t character, DWORD modifiers, WORD repeat) {
    INPUT_RECORD record = {.EventType = KEY_EVENT};
    record.Event.KeyEvent.bKeyDown = down;
    record.Event.KeyEvent.wRepeatCount = repeat;
    record.Event.KeyEvent.wVirtualKeyCode = key;
    record.Event.KeyEvent.uChar.UnicodeChar = character;
    record.Event.KeyEvent.dwControlKeyState = modifiers;
    DWORD count;
    check(WriteConsoleInputW(input, &record, 1, &count) && count == 1, "cannot send a key");
}

static void event(int down, WORD key, wchar_t character, DWORD modifiers) {
    repeated(down, key, character, modifiers, 1);
}

static void press(WORD key, wchar_t character, DWORD modifiers) {
    event(1, key, character, modifiers);
    event(0, key, character, modifiers);
}

static HANDLE open_console(const wchar_t *name) {
    SECURITY_ATTRIBUTES inherit = {sizeof(inherit), NULL, TRUE};
    HANDLE handle = CreateFileW(name, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                &inherit, OPEN_EXISTING, 0, NULL);
    check(handle != INVALID_HANDLE_VALUE, "cannot open the console");
    return handle;
}

int wmain(int argc, wchar_t **argv) {
    check(argc == 3, "expected a status and a command line");
    FreeConsole();
    check(AllocConsole(), "cannot create a console");
    input = open_console(L"CONIN$");
    output = open_console(L"CONOUT$");
    check(SetConsoleMode(output, output_mode() & ~VIRTUAL_TERMINAL), "cannot set the output mode");
    DWORD before = output_mode();

    STARTUPINFOW startup = {.cb = sizeof(startup), .dwFlags = STARTF_USESTDHANDLES,
        .hStdInput = input, .hStdOutput = output, .hStdError = output};
    PROCESS_INFORMATION process;
    check(CreateProcessW(NULL, argv[2], NULL, NULL, TRUE, 0, NULL, NULL, &startup, &process), "cannot start the program");
    /* --run compiles first. */
    for (int i = 0; i < 1200 && !(output_mode() & VIRTUAL_TERMINAL); ++i)
        Sleep(50);
    check(output_mode() & VIRTUAL_TERMINAL, "the program did not enable escape sequences");

    static const WORD named[] = {VK_UP, VK_DOWN, VK_LEFT, VK_RIGHT, VK_RETURN, VK_ESCAPE, VK_BACK, VK_DELETE};
    static const wchar_t characters[] = {0, 0, 0, 0, L'\r', 0x1b, L'\b', 0};
    for (size_t i = 0; i < sizeof(named) / sizeof(*named); ++i)
        press(named[i], characters[i], 0);
    press(VK_SPACE, L' ', 0);
    press('A', L'a', 0);
    press('A', L'A', SHIFT_PRESSED);
    press(0, 0x3042, 0);  /* あ */
    press(0, 0xd83d, 0);  /* 😀 */
    press(0, 0xde00, 0);
    press('Q', L'@', RIGHT_ALT_PRESSED | LEFT_CTRL_PRESSED); /* AltGr on some keyboards */
    event(1, VK_MENU, 0, LEFT_ALT_PRESSED);                  /* Alt and the number pad */
    event(0, VK_MENU, 0xe9, 0);                              /* é */
    /* Skipped: Tab, F1, Home, Shift, Alt+X, Ctrl+A */
    press(VK_TAB, L'\t', 0);
    press(VK_F1, 0, 0);
    press(VK_HOME, 0, 0);
    press(VK_SHIFT, 0, SHIFT_PRESSED);
    press('X', L'x', LEFT_ALT_PRESSED);
    press('A', 1, LEFT_CTRL_PRESSED);
    press(VK_UP, 0, LEFT_CTRL_PRESSED);
    repeated(1, VK_DOWN, 0, 0, 3);        /* held keys, joined into one event */
    repeated(1, 'B', L'b', 0, 2);
    repeated(1, 'Q', L'q', 0, 2);         /* input drops the second q */
    press(0, 0x3042, 0);  /* input: あx, Backspace, い, Enter */
    press('X', L'x', 0);
    press(VK_BACK, L'\b', 0);
    press(0, 0x3044, 0);
    press(VK_RETURN, L'\r', 0);
    press('Z', L'z', 0);

    if (WaitForSingleObject(process.hProcess, 30000) != WAIT_OBJECT_0) {
        TerminateProcess(process.hProcess, 1);
        check(0, "the program did not finish");
    }
    DWORD status, count;
    check(GetExitCodeProcess(process.hProcess, &status), "cannot read the exit status");
    if (status != wcstoul(argv[1], NULL, 10)) {
        fprintf(stderr, "console: exit status %lu\n", status);
        return 1;
    }
    check(output_mode() == before, "the output mode was not restored");
    char line[21] = {0};
    check(ReadConsoleOutputCharacterA(output, line, 20, (COORD){0, 0}, &count), "cannot read the screen");
    check(strncmp(line, "red ", 4) == 0, "an escape sequence was shown as text");
    return 0;
}
