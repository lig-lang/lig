/* Key input and console output modes. rust/src/runtime/terminal.rs has the same behavior. */

#define NOT_A_TERMINAL "readkey requires standard input to be a terminal"

#ifdef _WIN32

static DWORD saved_output_mode;

static void restore_output(void) {
    SetConsoleMode(GetStdHandle(STD_OUTPUT_HANDLE), saved_output_mode);
}

/* Lets the console interpret escape sequences until the program ends. */
static void enable_output(void) {
    HANDLE console = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!GetConsoleMode(console, &saved_output_mode))
        return;
    DWORD enabled = saved_output_mode | ENABLE_PROCESSED_OUTPUT | 0x4; /* ENABLE_VIRTUAL_TERMINAL_PROCESSING */
    if (enabled != saved_output_mode && SetConsoleMode(console, enabled))
        atexit(restore_output);
}

/* The key being held and how many more times it was pressed.
 * While a program is busy, the console joins these presses into one event with a count. */
static struct { char key[16]; size_t length; unsigned repeats; } held;

/* Drops the rest of a held key when input takes over, so that it does not reach a later readkey. */
static void forget_repeats(void) { held.repeats = 0; }

static Value press_key(const void *key, size_t length, unsigned repeats) {
    memcpy(held.key, key, length);
    held.length = length;
    held.repeats = repeats ? repeats - 1 : 0;
    return text_value(key, length);
}

static const char *key_name(WORD key) {
    switch (key) {
    case VK_UP: return "up";
    case VK_DOWN: return "down";
    case VK_LEFT: return "left";
    case VK_RIGHT: return "right";
    case VK_RETURN: return "enter";
    case VK_ESCAPE: return "esc";
    case VK_BACK: return "backspace";
    case VK_DELETE: return "delete";
    }
    return NULL;
}

/* Key events do not depend on the input mode, so there are no settings to change or restore. */
static Value read_key(void) {
    HANDLE console = GetStdHandle(STD_INPUT_HANDLE);
    DWORD mode, count;
    if (!GetConsoleMode(console, &mode))
        fail(NOT_A_TERMINAL);
    if (held.repeats) {
        --held.repeats;
        return text_value(held.key, held.length);
    }
    uint32_t high = 0;
    for (;;) {
        INPUT_RECORD record;
        if (!ReadConsoleInputW(console, &record, 1, &count))
            fail("could not read a key");
        if (!count || record.EventType != KEY_EVENT)
            continue;
        const KEY_EVENT_RECORD *event = &record.Event.KeyEvent;
        uint32_t unit = event->uChar.UnicodeChar;
        if (!event->bKeyDown) {
            /* A character composed with Alt and the number pad comes with the release of Alt. */
            if (event->wVirtualKeyCode != VK_MENU)
                continue;
        } else {
            const char *name = key_name(event->wVirtualKeyCode);
            if (name)
                return press_key(name, strlen(name), event->wRepeatCount);
            /* AltGr, which types characters, is reported as Ctrl and Alt together. */
            int alt = (event->dwControlKeyState & (LEFT_ALT_PRESSED | RIGHT_ALT_PRESSED)) != 0;
            int control = (event->dwControlKeyState & (LEFT_CTRL_PRESSED | RIGHT_CTRL_PRESSED)) != 0;
            if (alt != control)
                continue;
        }
        if (!unit)
            continue;
        /* A character outside the basic plane arrives as two events. */
        uint32_t first = high;
        high = 0;
        if (unit >= 0xd800 && unit < 0xdc00) {
            high = unit;
            continue;
        }
        if (unit >= 0xdc00 && unit < 0xe000) {
            if (!first)
                continue;
            unit = 0x10000 + ((first - 0xd800) << 10) + (unit - 0xdc00);
        }
        if (unit < 0x20 || (unit >= 0x7f && unit < 0xa0))
            continue;
        TextBuffer text = {0};
        append_character(&text, unit);
        Value key = press_key(text.bytes, text.length, event->wRepeatCount);
        free(text.bytes);
        return key;
    }
}

#else

/* An escape sequence arrives at once. The Esc key sends one byte with nothing after it. */
enum { SEQUENCE_TIMEOUT = 50, SEQUENCE_END = -1 };

static struct termios saved_input, key_input;

static void forget_repeats(void) {}

static int set_input(const struct termios *settings) {
    int result;
    while ((result = tcsetattr(STDIN_FILENO, TCSANOW, settings)) != 0 && errno == EINTR)
        ;
    return result;
}

static void apply_input(const struct termios *settings) {
    if (set_input(settings) != 0)
        fail(strerror(errno));
}

static _Noreturn void key_failure(const char *reason) {
    set_input(&saved_input);
    fail(reason);
}

/* Reads one byte. `more` waits only for the rest of a sequence. */
static int key_byte(int more) {
    for (;;) {
        struct pollfd input = {.fd = STDIN_FILENO, .events = POLLIN};
        int ready = poll(&input, 1, more ? SEQUENCE_TIMEOUT : -1);
        if (ready == 0)
            return SEQUENCE_END;
        unsigned char byte;
        ssize_t count = ready < 0 ? -1 : read(STDIN_FILENO, &byte, 1);
        if (count == 0)
            key_failure("end of input");
        if (count < 0) {
            if (errno == EINTR)
                continue;
            key_failure(strerror(errno));
        }
        cc_t interrupt = saved_input.c_cc[VINTR];
        if (!(saved_input.c_lflag & ISIG) || !interrupt || byte != interrupt)
            return byte;
        apply_input(&saved_input);
        /* The signal that the terminal would have sent to this process group.
         * The program goes on only when it was started with SIGINT ignored. */
        kill(0, SIGINT);
        apply_input(&key_input);
    }
}

static const char *escape_key(void) {
    int next;
    while ((next = key_byte(1)) == 0x1b)
        ;
    if (next == SEQUENCE_END)
        return "esc";
    int first = 0, second = 0;
    if (next == 'O') {
        next = key_byte(1);
    } else if (next == '[') {
        next = key_byte(1);
        if (next == '[') { /* The Linux console sends ESC [ [ A for F1. */
            key_byte(1);
            return NULL;
        }
        for (int i = 0; next >= 0x20 && next <= 0x3f; ++i, next = key_byte(1)) {
            if (i == 0)
                first = next;
            else if (i == 1)
                second = next;
        }
    } else {
        return NULL;
    }
    switch (next) {
    case 'A': return "up";
    case 'B': return "down";
    case 'C': return "right";
    case 'D': return "left";
    case '~': return first == '3' && (!second || second == ';') ? "delete" : NULL;
    }
    return NULL;
}

/* Reads one key. Keys without a name or a character store nothing and return 0. */
static size_t decode_key(char *key) {
    int first = key_byte(0);
    const char *name = NULL;
    if (first == '\r' || first == '\n')
        name = "enter";
    else if (first == 0x08 || first == 0x7f)
        name = "backspace";
    else if (first == 0x1b)
        name = escape_key();
    if (name)
        return strlen(strcpy(key, name));
    size_t length = first >= 0x20 && first <= 0x7e ? 1 : first >= 0xc2 && first <= 0xdf ? 2 :
        first >= 0xe0 && first <= 0xef ? 3 : first >= 0xf0 && first <= 0xf4 ? 4 : 0;
    if (!length)
        return 0;
    unsigned char bytes[4] = {first};
    for (size_t i = 1; i < length; ++i) {
        int next = key_byte(1);
        if (next == SEQUENCE_END)
            return 0;
        bytes[i] = next;
    }
    if (!valid_utf8(bytes, length) || (first == 0xc2 && bytes[1] < 0xa0))
        return 0;
    memcpy(key, bytes, length);
    return length;
}

/* The settings change only during the wait, so that input keeps its echo and Backspace. */
static Value read_key(void) {
    if (tcgetattr(STDIN_FILENO, &saved_input) != 0)
        fail(NOT_A_TERMINAL);
    key_input = saved_input;
    /* Without ISIG, Ctrl+C arrives as a byte, so the settings are restored before it ends the program. */
    key_input.c_lflag &= ~(tcflag_t)(ISIG | ICANON | ECHO);
    key_input.c_cc[VMIN] = 1;
    key_input.c_cc[VTIME] = 0;
    apply_input(&key_input);
    char key[16];
    size_t length;
    while (!(length = decode_key(key)))
        ;
    apply_input(&saved_input);
    return text_value(key, length);
}

#endif
