/* Calling functions of DLLs that are made for LIG: const char *name(const char *text), in UTF-8. */

/* lig --run writes this file, because its executable is not in the folder of the program. */
#if __has_include("runtime_base.h")
#include "runtime_base.h"
#endif

typedef const char *(*DllFunction)(const char *text);

typedef struct DllEntry {
    struct DllEntry *next;
    const Text *folder;
    char *path;
    char *name;
    DllFunction function;
} DllEntry;

static _Noreturn void dll_fail(const Text *path, const char *reason) {
    fprintf(stderr, "Error: cannot open %s: %s", path->bytes, reason);
    finish_failure();
}

static char *join_text(const char *a, const char *b, const char *c) {
    size_t size = strlen(a) + strlen(b) + strlen(c) + 1;
    char *result = allocate(size, 1, 0);
    snprintf(result, size, "%s%s%s", a, b, c);
    return result;
}

static int absolute_path(const char *path) {
#ifdef _WIN32
    return path[0] == '/' || path[0] == '\\' || (path[0] && path[1] == ':');
#else
    return path[0] == '/';
#endif
}

/* The folder of the main program, with a separator at the end. */
static char *program_folder(void) {
#ifdef LIG_PROGRAM_FOLDER
    return join_text(LIG_PROGRAM_FOLDER, "/", "");
#else
    char *path;
#ifdef _WIN32
    wchar_t *wide = allocate(32768, sizeof(wchar_t), 0);
    DWORD length = GetModuleFileNameW(NULL, wide, 32768);
    path = length && length < 32768 ? utf8_string(wide) : NULL;
    free(wide);
#else
    path = realpath("/proc/self/exe", NULL);
#endif
    if (!path)
        fail("cannot find the folder of the program");
    size_t end = strlen(path);
    while (end && path[end - 1] != '/' && path[end - 1] != '\\')
        --end;
    path[end] = 0;
    return path;
#endif
}

/* A relative path starts at the folder of the source file that calls calldll. */
static char *dll_path(const Text *folder, const Text *path) {
    const char *requested = (const char *)path->bytes;
    if (absolute_path(requested))
        return join_text(requested, "", "");
    const char *place = folder ? (const char *)folder->bytes : "";
    char *base = absolute_path(place) ? join_text("", "", "") : program_folder();
    char *result = join_text(base, place, requested);
    free(base);
    return result;
}

#ifdef _WIN32
static DllFunction load_function(const Text *path, const char *full, const char *name) {
    size_t length = strlen(full);
    Text *text = allocate(length, 1, sizeof(Text) + 1);
    text->length = length;
    memcpy(text->bytes, full, length + 1);
    wchar_t *wide = wide_path(text);
    free(text);
    if (!wide)
        dll_fail(path, "invalid path");
    /* This removes "..", which LoadLibraryEx does not do for every path. */
    DWORD capacity = GetFullPathNameW(wide, 0, NULL, NULL);
    wchar_t *resolved = allocate(capacity + 1, sizeof(wchar_t), 0);
    if (!capacity || !GetFullPathNameW(wide, capacity, resolved, NULL))
        dll_fail(path, "invalid path");
    free(wide);
    DWORD flags = GetFileAttributesW(resolved);
    if (flags == INVALID_FILE_ATTRIBUTES || (flags & FILE_ATTRIBUTE_DIRECTORY))
        dll_fail(path, "file not found");
    /* Other DLLs that it needs come from its own folder or from Windows, never from the working directory. */
    HMODULE module = LoadLibraryExW(resolved, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    free(resolved);
    if (!module) {
        char reason[64];
        DWORD error = GetLastError();
        snprintf(reason, sizeof(reason), "Windows error %lu", (unsigned long)error);
        dll_fail(path, error == ERROR_BAD_EXE_FORMAT ? "not a 64-bit DLL"
                       : error == ERROR_MOD_NOT_FOUND ? "another DLL that it needs was not found" : reason);
    }
    return (DllFunction)(void (*)(void))GetProcAddress(module, name);
}
#else
static DllFunction load_function(const Text *path, const char *full, const char *name) {
    struct stat info;
    if (stat(full, &info) != 0 || !S_ISREG(info.st_mode))
        dll_fail(path, "file not found");
    void *module = dlopen(full, RTLD_NOW | RTLD_LOCAL);
    if (!module)
        dll_fail(path, dlerror());
    return (DllFunction)dlsym(module, name);
}
#endif

LIG_ABI Value lig_native_options_calldll(const Vector *args, size_t positional, const Class *caller) {
    static DllEntry *entries;
    (void)caller;
    reject_options(args, positional);
    const Text *path = as_text(args->items[0]);
    const Text *name = as_text(args->items[1]);
    const Text *text = as_text(args->items[2]);
    if (memchr(path->bytes, 0, path->length) || memchr(name->bytes, 0, name->length) || memchr(text->bytes, 0, text->length))
        fail("calldll cannot pass \"\\u{0}\"");
    const Text *folder = lig_native_location ? lig_native_locations[lig_native_location - 1].folder : NULL;
    DllEntry *entry = entries;
    while (entry && !(entry->folder == folder && strcmp(entry->path, (const char *)path->bytes) == 0 &&
                      strcmp(entry->name, (const char *)name->bytes) == 0))
        entry = entry->next;
    if (!entry) {
        char *full = dll_path(folder, path);
        DllFunction function = load_function(path, full, (const char *)name->bytes);
        free(full);
        if (!function) {
            fprintf(stderr, "Error: %s has no function \"%s\"", path->bytes, name->bytes);
            finish_failure();
        }
        entry = allocate(1, sizeof(*entry), 0);
        *entry = (DllEntry){entries, folder, join_text((const char *)path->bytes, "", ""),
                            join_text((const char *)name->bytes, "", ""), function};
        entries = entry;
    }
    /* What was printed so far must come before anything that the DLL shows. */
    fflush(stdout);
    const char *answer = entry->function((const char *)text->bytes);
    size_t length = answer ? strlen(answer) : 0;
    if (!answer || !valid_utf8((const unsigned char *)answer, length)) {
        fprintf(stderr, "Error: \"%s\" in %s returned %s", name->bytes, path->bytes, answer ? "text that is not valid UTF-8" : "NULL");
        finish_failure();
    }
    return text_value(answer, length);
}
