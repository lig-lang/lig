/* Running other programs. rust/src/runtime/builtins/process.rs has the same behavior. */

/* Replaces each malformed sequence with U+FFFD and reads CRLF as LF. */
static Value program_text(TextBuffer *raw) {
    TextBuffer text = {0};
    size_t i = 0;
    while (i < raw->length) {
        const unsigned char *bytes = raw->bytes + i;
        size_t left = raw->length - i;
        unsigned char lead = bytes[0];
        if (lead == '\r' && left > 1 && bytes[1] == '\n') {
            ++i;
            continue;
        }
        size_t size = lead <= 0x7f ? 1 : lead < 0xc2 || lead > 0xf4 ? 0 : lead < 0xe0 ? 2 : lead < 0xf0 ? 3 : 4;
        size_t valid = size > 0;
        while (valid && valid < size && valid < left) {
            unsigned char low = 0x80, high = 0xbf;
            if (valid == 1) {
                if (lead == 0xe0) low = 0xa0;
                if (lead == 0xed) high = 0x9f;
                if (lead == 0xf0) low = 0x90;
                if (lead == 0xf4) high = 0x8f;
            }
            if (bytes[valid] < low || bytes[valid] > high)
                break;
            ++valid;
        }
        if (size && valid == size)
            buffer_append(&text, bytes, size);
        else
            buffer_append(&text, "\xef\xbf\xbd", 3);
        i += valid ? valid : 1;
    }
    free(raw->bytes);
    return buffer_text(&text);
}

static Value program_failure(const char *reason) {
    return io_result(0, text_value(reason, strlen(reason)));
}

static Value program_result(TextBuffer *output, TextBuffer *diagnostics, int64_t code) {
    Value result = io_result(1, program_text(output));
    Vector *entries = (Vector *)result.payload;
    push_entry(entries, (const Text *)text_value("error", 5).payload, program_text(diagnostics));
    push_entry(entries, (const Text *)text_value("code", 4).payload, (Value){(uint64_t)code, INTEGER});
    return result;
}

#ifdef _WIN32
static int program_exists(const wchar_t *path) {
    DWORD flags = GetFileAttributesW(path);
    return flags != INVALID_FILE_ATTRIBUTES && !(flags & FILE_ATTRIBUTE_DIRECTORY);
}

static wchar_t *wide_text(const Text *text) {
    int count = MultiByteToWideChar(CP_UTF8, 0, (const char *)text->bytes, -1, NULL, 0);
    wchar_t *wide = allocate(count, sizeof(wchar_t), 0);
    MultiByteToWideChar(CP_UTF8, 0, (const char *)text->bytes, -1, wide, count);
    return wide;
}

/* Does not look in the working directory, where a downloaded file could take the place of a program. */
static wchar_t *find_program(const wchar_t *name) {
    size_t length = wcslen(name);
    int suffixed = wcsrchr(name, L'.') != NULL;
    if (wcspbrk(name, L"\\/:")) {
        wchar_t *path = allocate(length + 5, sizeof(wchar_t), 0);
        wcscpy(path, name);
        if (length < 4 || _wcsicmp(name + length - 4, L".exe") != 0) {
            wcscat(path, L".exe");
            if (!program_exists(path))
                path[length] = 0;
        }
        return path;
    }
    DWORD variable = GetEnvironmentVariableW(L"PATH", NULL, 0);
    size_t capacity = 3 * 32768 + 4 + variable;
    wchar_t *folders = allocate(capacity, sizeof(wchar_t), 0);
    size_t used = GetModuleFileNameW(NULL, folders, 32768);
    while (used && folders[used - 1] != L'\\')
        --used;
    folders[used++] = L';';
    used += GetSystemDirectoryW(folders + used, 32768);
    folders[used++] = L';';
    used += GetWindowsDirectoryW(folders + used, 32768);
    folders[used++] = L';';
    folders[used] = 0;
    if (variable)
        GetEnvironmentVariableW(L"PATH", folders + used, variable);
    wchar_t *found = NULL;
    for (wchar_t *start = folders; !found && *start;) {
        size_t size = wcscspn(start, L";");
        wchar_t *next = start + size + (start[size] != 0);
        if (size >= 2 && start[0] == L'"' && start[size - 1] == L'"') {
            ++start;
            size -= 2;
        }
        if (size) {
            wchar_t *path = allocate(size + length + 6, sizeof(wchar_t), 0);
            wmemcpy(path, start, size);
            path[size] = 0;
            if (path[size - 1] != L'\\' && path[size - 1] != L'/')
                wcscat(path, L"\\");
            wcscat(path, name);
            if (!suffixed)
                wcscat(path, L".exe");
            if (program_exists(path))
                found = path;
            else
                free(path);
        }
        start = next;
    }
    free(folders);
    return found;
}

static void append_wide(TextBuffer *line, wchar_t character, size_t times) {
    while (times--)
        buffer_append(line, &character, sizeof(character));
}

/* Quotes by the rules that CommandLineToArgvW and the C runtime use to split a command line. */
static void append_argument(TextBuffer *line, const wchar_t *text) {
    if (line->length)
        append_wide(line, L' ', 1);
    int quoted = !*text || wcspbrk(text, L" \t\n\v\"");
    if (quoted)
        append_wide(line, L'"', 1);
    size_t slashes = 0;
    for (; *text; ++text) {
        if (*text == L'\\') {
            ++slashes;
            continue;
        }
        append_wide(line, L'\\', *text == L'"' ? slashes * 2 + 1 : slashes);
        append_wide(line, *text, 1);
        slashes = 0;
    }
    append_wide(line, L'\\', quoted ? slashes * 2 : slashes);
    if (quoted)
        append_wide(line, L'"', 1);
}

typedef struct {
    HANDLE pipe;
    TextBuffer output;
} ProgramReader;

static DWORD WINAPI read_program(void *argument) {
    ProgramReader *reader = argument;
    unsigned char bytes[4096];
    DWORD count;
    while (ReadFile(reader->pipe, bytes, sizeof(bytes), &count, NULL) && count)
        buffer_append(&reader->output, bytes, count);
    return 0;
}

static Value run_program(const Text *program, const Vector *arguments) {
    size_t length = program->length;
    if (length >= 4) {
        const char *end = (const char *)program->bytes + length - 4;
        if (_stricmp(end, ".bat") == 0 || _stricmp(end, ".cmd") == 0)
            return program_failure("batch files must be run with cmd");
    }
    wchar_t *name = wide_text(program);
    wchar_t *path = find_program(name);
    if (!path) {
        free(name);
        return io_error(ENOENT);
    }
    TextBuffer line = {0};
    append_argument(&line, name);
    free(name);
    for (size_t i = 0; i < arguments->length; ++i) {
        wchar_t *text = wide_text((const Text *)arguments->items[i].payload);
        append_argument(&line, text);
        free(text);
    }
    append_wide(&line, 0, 1);

    SECURITY_ATTRIBUTES inherit = {sizeof(inherit), NULL, TRUE};
    ProgramReader readers[2] = {{0}};
    HANDLE writers[2];
    for (int i = 0; i < 2; ++i)
        if (!CreatePipe(&readers[i].pipe, &writers[i], &inherit, 0) ||
            !SetHandleInformation(readers[i].pipe, HANDLE_FLAG_INHERIT, 0))
            fail("cannot create a pipe");
    HANDLE empty = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherit, OPEN_EXISTING, 0, NULL);
    STARTUPINFOW startup = {.cb = sizeof(startup), .dwFlags = STARTF_USESTDHANDLES,
                            .hStdInput = empty, .hStdOutput = writers[0], .hStdError = writers[1]};
    PROCESS_INFORMATION process;
    BOOL started = CreateProcessW(path, (wchar_t *)line.bytes, NULL, NULL, TRUE, 0, NULL, NULL, &startup, &process);
    DWORD error = GetLastError();
    CloseHandle(empty);
    CloseHandle(writers[0]);
    CloseHandle(writers[1]);
    free(path);
    free(line.bytes);
    DWORD code = 1;
    if (started) {
        HANDLE thread = CreateThread(NULL, 0, read_program, &readers[1], 0, NULL);
        if (!thread)
            fail("cannot create a thread");
        read_program(&readers[0]);
        WaitForSingleObject(thread, INFINITE);
        CloseHandle(thread);
        WaitForSingleObject(process.hProcess, INFINITE);
        GetExitCodeProcess(process.hProcess, &code);
        CloseHandle(process.hProcess);
        CloseHandle(process.hThread);
    }
    CloseHandle(readers[0].pipe);
    CloseHandle(readers[1].pipe);
    if (!started)
        return error == ERROR_BAD_EXE_FORMAT ? program_failure("not a program") : io_error(path_error(error));
    return program_result(&readers[0].output, &readers[1].output, (int32_t)code);
}
#else
static Value run_program(const Text *program, const Vector *arguments) {
    char **argv = allocate(arguments->length + 2, sizeof(char *), 0);
    argv[0] = (char *)program->bytes;
    for (size_t i = 0; i < arguments->length; ++i)
        argv[i + 1] = (char *)((const Text *)arguments->items[i].payload)->bytes;
    argv[arguments->length + 1] = NULL;

    int output[2], diagnostic[2], failure[2];
    if (pipe(output) != 0 || pipe(diagnostic) != 0 || pipe(failure) != 0)
        fail("cannot create a pipe");
    fcntl(failure[1], F_SETFD, FD_CLOEXEC);
    pid_t child = fork();
    if (child < 0)
        fail("cannot start a process");
    if (child == 0) {
        int empty = open("/dev/null", O_RDONLY);
        /* The parent may have been started with some of 0 to 2 closed, so the pipes can overlap them. */
        int out = fcntl(output[1], F_DUPFD_CLOEXEC, 3);
        int err = fcntl(diagnostic[1], F_DUPFD_CLOEXEC, 3);
        int report = fcntl(failure[1], F_DUPFD_CLOEXEC, 3);
        dup2(empty, 0);
        dup2(out, 1);
        dup2(err, 2);
        for (int i = 0; i < 2; ++i) {
            if (output[i] > 2) close(output[i]);
            if (diagnostic[i] > 2) close(diagnostic[i]);
            if (failure[i] > 2) close(failure[i]);
        }
        if (empty > 2) close(empty);
        execvp(argv[0], argv);
        int error = errno;
        ssize_t ignored = write(report, &error, sizeof(error));
        (void)ignored;
        _exit(127);
    }
    close(output[1]);
    close(diagnostic[1]);
    close(failure[1]);
    free(argv);

    int error = 0;
    ssize_t received;
    do
        received = read(failure[0], &error, sizeof(error));
    while (received < 0 && errno == EINTR);
    close(failure[0]);

    TextBuffer buffers[2] = {{0}};
    struct pollfd streams[2] = {{output[0], POLLIN, 0}, {diagnostic[0], POLLIN, 0}};
    int open_streams = 2;
    while (open_streams) {
        if (poll(streams, 2, -1) < 0) {
            if (errno == EINTR)
                continue;
            fail("cannot read from a process");
        }
        for (int i = 0; i < 2; ++i) {
            if (streams[i].fd < 0 || !streams[i].revents)
                continue;
            unsigned char bytes[4096];
            ssize_t count = read(streams[i].fd, bytes, sizeof(bytes));
            if (count > 0) {
                buffer_append(&buffers[i], bytes, count);
            } else if (count == 0 || errno != EINTR) {
                close(streams[i].fd);
                streams[i].fd = -1;
                --open_streams;
            }
        }
    }
    int result = 0;
    while (waitpid(child, &result, 0) < 0 && errno == EINTR) { }
    if (received == sizeof(error)) {
        free(buffers[0].bytes);
        free(buffers[1].bytes);
        return error == ENOEXEC ? program_failure("not a program") : io_error(error);
    }
    return program_result(&buffers[0], &buffers[1],
                          WIFEXITED(result) ? WEXITSTATUS(result) : 128 + WTERMSIG(result));
}
#endif

LIG_ABI Value lig_native_options_runprogram(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Text *program = as_text(args->items[0]);
    const Vector *arguments = as_vector(args->items[1]);
    int invalid = memchr(program->bytes, 0, program->length) != NULL;
    for (size_t i = 0; i < arguments->length; ++i) {
        Value item = lig_native_materialize(arguments->items[i]);
        if (item.tag != TEXT)
            fail("runprogram arguments must be str");
        const Text *text = (const Text *)item.payload;
        invalid |= memchr(text->bytes, 0, text->length) != NULL;
    }
    if (!program->length)
        return io_error(ENOENT);
    if (invalid)
        return io_error(EINVAL);
    return run_program(program, arguments);
}
