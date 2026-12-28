#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <inttypes.h>
#include <stddef.h>
#include <float.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#ifdef _WIN32
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0600
#endif
#include <fcntl.h>
#include <io.h>
#include <process.h>
#include <wchar.h>
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#define LIG_ABI __attribute__((sysv_abi))
#else
#include <unistd.h>
#define LIG_ABI
#endif

/* RAW tags distinguish freshly produced bodies from stored pointer values.
 * The payload, object layout and vector storage remain unchanged. */
enum { INTEGER = 1, LIG_BOOL = 2, TEXT = 3, VECTOR = 4, REAL = 5, OBJECT = 6, CALLABLE = 7, CLASS = 8, METHOD = 9, SUPER = 10, RAW_VECTOR = 11, RAW_OBJECT = 12 };

typedef struct {
    uintptr_t payload;
    uint64_t tag;
} Value;

typedef struct {
    size_t length;
    unsigned char bytes[];
} Text;

typedef struct {
    size_t length;
    Value *items;
    const Text **keys;
    size_t capacity;
} Vector;

typedef struct Class Class;
typedef Value (LIG_ABI *NativeBody)(const Value *arguments);
typedef Value (LIG_ABI *OptionBuiltin)(const Vector *args, size_t positional, const Class *caller);

typedef struct {
    const Text *name;
    uint64_t tag;
    const Class *object_type;
} Parameter;

typedef struct {
    NativeBody body;
    size_t arity;
    const Parameter *parameters;
    uint64_t allows_special;
} Signature;

typedef struct SpecialValue {
    const Vector *arguments;
    Value result;
    struct SpecialValue *next;
    struct SpecialValue *registered; /* definitions of all functions */
} SpecialValue;

typedef struct Callable {
    const struct Callable *identity;
    size_t count;
    NativeBody builtin;
    const struct Callable *fallback;
    const Text *name;
    SpecialValue **special;
    OptionBuiltin options;
    Signature signatures[];
} Callable;

typedef struct Object Object;
typedef Value (LIG_ABI *MethodBody)(const Value *arguments, Object *receiver);

typedef struct {
    const Text *name;
    uint64_t tag;
    uint64_t public;
    const Class *object_type;
} Field;

typedef struct {
    const Text *name;
    MethodBody body;
    size_t arity;
    const Parameter *parameters;
    uint64_t public;
    uint64_t override;
    uint64_t role;
} Method;

struct Class {
    const Class *parent;
    const Text *name;
    size_t field_count;
    const Field *fields;
    size_t method_count;
    const Method *methods;
};

struct Object {
    const Class *type;
    Object *previous;
    Value fields[];
};

typedef struct {
    Object *receiver;
    const Class *start;
    const Text *name;
    uint64_t constructor; /* set only for a direct super.Parent(...) call */
} Member;

enum { REGULAR_METHOD, CONSTRUCTOR, DESTRUCTOR };

_Static_assert(sizeof(Class) == 48 && sizeof(Field) == 32 && sizeof(Method) == 56, "assembly object layout");

_Static_assert(offsetof(Callable, signatures) == 56, "assembly callable layout");
_Static_assert(sizeof(Signature) == 32 && sizeof(Parameter) == 24, "assembly signature layout");

_Static_assert(sizeof(Value) == 16, "assembly value layout");
_Static_assert(offsetof(Vector, items) == 8, "assembly vector layout");

typedef struct {
    const Text *path;
    uint64_t line;
    const Text *source;
} SourceLocation;

const SourceLocation *lig_native_location;

static size_t display_width(const Text *text, int diagnostic);

static size_t diagnostic_indent(const Text *text, size_t *first, size_t *last) {
    size_t indent = 0;
    while (*first < text->length && (text->bytes[*first] == ' ' || text->bytes[*first] == '\t')) {
        indent += text->bytes[*first] == '\t' ? 4 : 1;
        ++*first;
    }
    *last = text->length;
    while (*last > *first && (text->bytes[*last - 1] == ' ' || text->bytes[*last - 1] == '\t'))
        --*last;
    return indent;
}

static _Noreturn void finish_failure(void) {
    fputc('\n', stderr);
    if (lig_native_location) {
        const SourceLocation *location = lig_native_location;
        const Text *source = location->source;
        int prefix = fprintf(stderr, "(line %" PRIu64 ") ", location->line);
        for (size_t i = 0; i < source->length; ++i) {
            if (source->bytes[i] == '\t')
                fputs("    ", stderr);
            else
                fputc(source->bytes[i], stderr);
        }
        fputc('\n', stderr);
        size_t first = 0, last = 0;
        size_t indent = diagnostic_indent(source, &first, &last);
        size_t width = display_width(source, 1) - indent;
        for (size_t i = last; i < source->length; ++i)
            width -= source->bytes[i] == '\t' ? 4 : 1;
        for (size_t i = 0; i < (prefix > 0 ? (size_t)prefix : 0) + indent; ++i)
            fputc(' ', stderr);
        for (size_t i = 0; i < (width ? width : 1); ++i)
            fputc('^', stderr);
        fputs("\n(", stderr);
        fwrite(location->path->bytes, 1, location->path->length, stderr);
        fputs(")\n", stderr);
    }
    exit(1);
}

LIG_ABI _Noreturn void lig_native_fail(const char *reason) {
    fprintf(stderr, "Error: %s", reason);
    finish_failure();
}

static _Noreturn void fail(const char *reason) {
    lig_native_fail(reason);
}

/* The functions below run only after a program has failed, so they may be slow. */
static int text_matches(const Text *a, const Text *b);

static void write_text(const Text *text) {
    fwrite(text->bytes, 1, text->length, stderr);
}

/* A name may contain operator characters, so a missing space joins an operator to its operands.
 * Only a sign can start an operand. */
static void write_spacing_hint(const Text *name) {
    static const char *const operators[] = {"==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "=", "+", "-", "*", "/", "%", "^", "<", ">"};
    for (size_t at = 0; at < name->length; ++at)
        for (size_t i = 0; i < sizeof(operators) / sizeof(*operators); ++i) {
            const char *op = operators[i];
            size_t length = strlen(op);
            if (length > name->length - at || memcmp(name->bytes + at, op, length) != 0)
                continue;
            if (length == name->length || (at == 0 && strcmp(op, "+") != 0 && strcmp(op, "-") != 0))
                return;
            const char *place = at == 0 ? "a space after" : at + length == name->length ? "a space before" : "spaces around";
            fprintf(stderr, "; if \"%s\" is an operator, put %s it", op, place);
            return;
        }
}

LIG_ABI _Noreturn void lig_native_undefined(const Text *name) {
    fputs("Error: \"", stderr);
    write_text(name);
    fputs("\" is not defined", stderr);
    write_spacing_hint(name);
    finish_failure();
}

static void write_kind(uint64_t tag, const Class *type) {
    static const char *const kinds[] = {
        "no value", "num", "bool", "str", "*vec", "num", "", "func", "func", "func", "func", "vec", ""
    };
    if (tag == OBJECT)
        fputc('*', stderr);
    if (tag == OBJECT || tag == RAW_OBJECT)
        write_text(type->name);
    else
        fputs(kinds[tag], stderr);
}

static void write_value_kind(Value value) {
    int instance = value.tag == OBJECT || value.tag == RAW_OBJECT;
    write_kind(value.tag, instance ? ((const Object *)value.payload)->type : NULL);
}

typedef struct Definition {
    const struct Definition *previous;
    const Text *name;
    size_t arity;
    const Parameter *parameters;
} Definition;

static int same_definition(const Definition *a, const Definition *b) {
    if (a->arity != b->arity || (a->name && !text_matches(a->name, b->name)))
        return 0;
    for (size_t i = 0; i < a->arity; ++i) {
        const Parameter *left = &a->parameters[i], *right = &b->parameters[i];
        if (left->tag != right->tag ||
            (left->object_type && !text_matches(left->object_type->name, right->object_type->name)))
            return 0;
    }
    return 1;
}

/* An override or a local definition can repeat an earlier signature. */
static void write_definition(const Definition **written, const Text *name, size_t arity, const Parameter *parameters) {
    Definition definition = {*written, name, arity, parameters};
    for (const Definition *previous = *written; previous; previous = previous->previous)
        if (same_definition(&definition, previous))
            return;
    fputs(*written ? ", " : "; defined: ", stderr);
    Definition *saved = malloc(sizeof(*saved));
    if (saved) {
        *saved = definition;
        *written = saved;
    }
    if (name)
        write_text(name);
    fputc('(', stderr);
    for (size_t i = 0; i < arity; ++i) {
        if (i)
            fputs(", ", stderr);
        write_kind(parameters[i].tag, parameters[i].object_type);
    }
    fputc(')', stderr);
}

static void write_operands(const char *operator_name, size_t length, const Value *operands, size_t count) {
    fputs("Error: \"", stderr);
    fwrite(operator_name, 1, length, stderr);
    fputs("\" does not accept ", stderr);
    write_value_kind(operands[0]);
    if (count == 1)
        return;
    fputs(" and ", stderr);
    write_value_kind(operands[1]);
    uint64_t left = operands[0].tag, right = operands[1].tag;
    if (length == 1 && *operator_name == '+' &&
        ((left == TEXT && (right == INTEGER || right == REAL)) || (right == TEXT && (left == INTEGER || left == REAL))))
        fputs("; use tostr to convert the num to str", stderr);
}

static _Noreturn __attribute__((noinline, cold)) void fail_operands(const char *operator_name, Value left, Value right) {
    Value operands[] = {left, right};
    write_operands(operator_name, strlen(operator_name), operands, 2);
    finish_failure();
}

static void write_call(const char *kind, const Text *name, const Vector *args) {
    fprintf(stderr, "Error: no matching %s ", kind);
    write_text(name);
    fputc('(', stderr);
    for (size_t i = 0; i < args->length; ++i) {
        if (i)
            fputs(", ", stderr);
        if (args->keys && args->keys[i]) {
            fputc('"', stderr);
            write_text(args->keys[i]);
            fputs("\": ", stderr);
        }
        write_value_kind(args->items[i]);
    }
    fputc(')', stderr);
}

static _Noreturn __attribute__((noinline, cold)) void fail_call(const Callable *callable, const Vector *args, int is_operator) {
    if (callable->builtin || callable->options) {
        fputs("Error: invalid arguments to ", stderr);
        write_text(callable->name);
        finish_failure();
    }
    const Definition *written = NULL;
    if (is_operator)
        write_operands((const char *)callable->name->bytes, callable->name->length, args->items, args->length);
    else
        write_call("function", callable->name, args);
    for (const Callable *group = callable; group; group = group->fallback)
        for (size_t i = 0; i < group->count; ++i)
            write_definition(&written, is_operator ? NULL : callable->name, group->signatures[i].arity, group->signatures[i].parameters);
    finish_failure();
}

#include "runtime_heap.h"

static const unsigned char *find_bytes(const void *haystack, size_t length,
                                       const void *needle, size_t needle_length) {
#ifndef _WIN32
    return memmem(haystack, length, needle, needle_length);
#else
    if (!needle_length)
        return haystack;
    if (needle_length > length)
        return NULL;
    size_t candidates = length - needle_length + 1;
    const unsigned char *cursor = haystack;
    while (candidates) {
        const unsigned char *match = memchr(cursor, *(const unsigned char *)needle, candidates);
        if (!match)
            return NULL;
        if (memcmp(match, needle, needle_length) == 0)
            return match;
        candidates -= (size_t)(match - cursor) + 1;
        cursor = match + 1;
    }
    return NULL;
#endif
}

LIG_ABI void *lig_native_malloc(size_t bytes) { return new_cell(bytes, 1, 0, UNSCANNED); }
LIG_ABI void *lig_native_memcpy(void *dest, const void *source, size_t bytes) {
    return memcpy(dest, source, bytes);
}
LIG_ABI int lig_native_memcmp(const void *a, const void *b, size_t bytes) {
    return memcmp(a, b, bytes);
}
LIG_ABI const void *lig_native_memmem(const void *text, size_t length, const void *key, size_t size) {
    return find_bytes(text, length, key, size);
}
LIG_ABI _Noreturn void lig_native_exit(int status) { exit(status); }

/* Temporary storage that holds no LIG values. */
static void *allocate(size_t count, size_t unit, size_t overhead) {
    if (count > (SIZE_MAX - overhead) / unit)
        fail("memory allocation failed");
    void *memory = malloc(overhead + count * unit);
    if (!memory)
        fail("memory allocation failed");
    return memory;
}

static Text *new_text(size_t length) {
    Text *text = new_cell(length, 1, sizeof(Text) + 1, UNSCANNED);
    text->length = length;
    text->bytes[length] = 0;
    return text;
}

static Value text_value(const void *bytes, size_t length) {
    Text *text = new_text(length);
    memcpy(text->bytes, bytes, length);
    return (Value){(uintptr_t)text, TEXT};
}

static Vector *new_vector(size_t capacity) {
    Vector *vector = new_cell(1, sizeof(*vector), 0, SCANNED);
    if (!capacity)
        capacity = 1;
    vector->items = new_cell(capacity, sizeof(Value), 0, SCANNED);
    vector->capacity = capacity;
    return vector;
}

static Value vector_value(Vector *vector) {
    return (Value){(uintptr_t)vector, VECTOR};
}

static const Text *entry_key(const Vector *vector, size_t index) {
    return vector->keys ? vector->keys[index] : NULL;
}

static size_t find_key(const Vector *vector, const Text *key) {
    if (vector->keys)
        for (size_t i = 0; i < vector->length; ++i) {
            const Text *other = vector->keys[i];
            if (other && key->length == other->length && memcmp(key->bytes, other->bytes, key->length) == 0)
                return i;
        }
    return vector->length;
}

static void push_entry(Vector *vector, const Text *key, Value value) {
    if (vector->length == vector->capacity) {
        if (vector->capacity > SIZE_MAX / 2)
            fail("memory allocation failed");
        size_t capacity = vector->capacity * 2;
        Value *items = new_cell(capacity, sizeof(*items), 0, SCANNED);
        memcpy(items, vector->items, vector->length * sizeof(*items));
        release_cell(vector->items);
        vector->items = items;
        if (vector->keys) {
            const Text **keys = new_cell(capacity, sizeof(*keys), 0, SCANNED);
            memcpy(keys, vector->keys, vector->length * sizeof(*keys));
            release_cell(vector->keys);
            vector->keys = keys;
        }
        vector->capacity = capacity;
    }
    if (key && !vector->keys)
        vector->keys = new_cell(vector->capacity, sizeof(*vector->keys), 0, SCANNED);
    if (vector->keys)
        vector->keys[vector->length] = key;
    vector->items[vector->length++] = value;
}

LIG_ABI Value lig_native_raw(Value value) {
    if (value.tag == VECTOR) value.tag = RAW_VECTOR;
    else if (value.tag == OBJECT) value.tag = RAW_OBJECT;
    return value;
}

LIG_ABI Value lig_native_materialize(Value value) {
    if (value.tag == RAW_VECTOR) value.tag = VECTOR;
    else if (value.tag == RAW_OBJECT) value.tag = OBJECT;
    return value;
}

LIG_ABI Value lig_native_address(Value value) {
    if (value.tag != RAW_VECTOR && value.tag != RAW_OBJECT)
        fail("& requires a vector or instance body");
    return lig_native_materialize(value);
}

LIG_ABI Value lig_native_storable(Value value) {
    if (value.tag == RAW_VECTOR || value.tag == RAW_OBJECT)
        fail("vector or instance body requires &");
    return value;
}

LIG_ABI Value lig_native_literal(size_t capacity) {
    return vector_value(new_vector(capacity));
}

LIG_ABI void lig_native_literal_entry(Vector *vector, const Text *key, Value value) {
    if (key && find_key(vector, key) != vector->length)
        fail("duplicate key");
    push_entry(vector, key, value);
}

LIG_ABI Value lig_native_vec_from_stack(const Value *items, size_t count) {
    Vector *vector = new_vector(count);
    for (size_t i = 0; i < count; ++i)
        push_entry(vector, NULL, items[count - 1 - i]);
    return vector_value(vector);
}

LIG_ABI void lig_native_literal_range(Vector *vector, Value first, Value last) {
    if (first.tag != INTEGER || last.tag != INTEGER)
        fail("range endpoints must be integers");
    if ((int64_t)first.payload > (int64_t)last.payload)
        return;
    uint64_t span = last.payload - first.payload;
    if (span >= 10000000)
        fail("range is too large");
    for (uint64_t i = 0; i <= span; ++i)
        push_entry(vector, NULL, (Value){first.payload + i, INTEGER});
}

static int64_t relative_index(const Vector *vector, int64_t index) {
    return index < 0 ? index + (int64_t)vector->length : index;
}

static size_t checked_index(const Vector *vector, int64_t index) {
    if (index < 0 || (uint64_t)index >= vector->length)
        fail("index out of range");
    return (size_t)index;
}

static size_t entry_index(const Vector *vector, Value index) {
    if (index.tag == INTEGER)
        return checked_index(vector, relative_index(vector, (int64_t)index.payload));
    if (index.tag != TEXT)
        fail("operand type mismatch");
    return find_key(vector, (const Text *)index.payload);
}

LIG_ABI Value lig_native_vec_get(const Vector *vector, Value index) {
    size_t slot = entry_index(vector, index);
    if (slot == vector->length)
        fail("unknown key");
    return vector->items[slot];
}

LIG_ABI void lig_native_vec_set(Vector *vector, Value index, Value value) {
    size_t slot = entry_index(vector, index);
    if (slot == vector->length)
        push_entry(vector, (const Text *)index.payload, value);
    else
        vector->items[slot] = value;
}

static Vector *copy_vector(const Vector *source, size_t first, size_t count, size_t extra) {
    Vector *copy = new_vector(count + extra);
    for (size_t i = first; i < first + count; ++i)
        push_entry(copy, entry_key(source, i), source->items[i]);
    return copy;
}

LIG_ABI Value lig_native_veccopy(const Vector *source) {
    return vector_value(copy_vector(source, 0, source->length, 0));
}

LIG_ABI Value lig_native_vec_append(const Vector *source, Value item) {
    Vector *copy = copy_vector(source, 0, source->length, 1);
    push_entry(copy, NULL, item);
    return vector_value(copy);
}

LIG_ABI Value lig_native_vec_slice(const Vector *source, int64_t first, int64_t last) {
    first = relative_index(source, first);
    last = relative_index(source, last);
    if (first > last)
        return lig_native_literal(0);
    size_t start = checked_index(source, first);
    size_t end = checked_index(source, last);
    return vector_value(copy_vector(source, start, end - start + 1, 0));
}

static Value io_result(int ok, Value data) {
    Vector *result = new_vector(2);
    const char *name = ok ? "value" : "reason";
    push_entry(result, (const Text *)text_value("ok", 2).payload, (Value){ok, LIG_BOOL});
    push_entry(result, (const Text *)text_value(name, strlen(name)).payload, data);
    return vector_value(result);
}

static Value io_error(int error) {
    const char *message;
    switch (error) {
    case ENOENT: case ENOTDIR: message = "file not found"; break;
    case EACCES: case EPERM: message = "permission denied"; break;
    case EISDIR: message = "is a directory"; break;
    case EILSEQ: message = "not valid UTF-8"; break;
    case EINVAL: message = "invalid path"; break;
    default: message = strerror(error); break;
    }
    Value reason = text_value(message, strlen(message));
    Text *text = (Text *)reason.payload;
    for (size_t i = 0; i < text->length; ++i)
        if (text->bytes[i] >= 'A' && text->bytes[i] <= 'Z')
            text->bytes[i] += 'a' - 'A';
    return io_result(0, reason);
}

static int valid_utf8(const unsigned char *bytes, size_t length) {
    size_t i = 0;
    while (i < length) {
        unsigned char lead = bytes[i++];
        if (lead <= 0x7f)
            continue;
        if (lead < 0xc2 || lead > 0xf4)
            return 0;
        size_t trailing = lead < 0xe0 ? 1 : lead < 0xf0 ? 2 : 3;
        if (length - i < trailing)
            return 0;
        unsigned char first = bytes[i];
        if ((lead == 0xe0 && first < 0xa0) || (lead == 0xed && first >= 0xa0) ||
            (lead == 0xf0 && first < 0x90) || (lead == 0xf4 && first >= 0x90))
            return 0;
        while (trailing--)
            if ((bytes[i++] & 0xc0) != 0x80)
                return 0;
    }
    return 1;
}

#ifdef _WIN32
static wchar_t *wide_path(const Text *path) {
    int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, (const char *)path->bytes, -1, NULL, 0);
    if (!count) {
        errno = EILSEQ;
        return NULL;
    }
    wchar_t *result = allocate(count, sizeof(wchar_t), 0);
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, (const char *)path->bytes, -1, result, count)) {
        free(result);
        errno = EILSEQ;
        return NULL;
    }
    for (int i = 0; i < count; ++i)
        if (result[i] == L'/')
            result[i] = L'\\';
    return result;
}

static char *utf8_string(const wchar_t *wide) {
    int count = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide, -1, NULL, 0, NULL, NULL);
    if (!count) {
        errno = EILSEQ;
        return NULL;
    }
    char *text = allocate(count, 1, 0);
    if (!WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide, -1, text, count, NULL, NULL)) {
        free(text);
        errno = EILSEQ;
        return NULL;
    }
    return text;
}

static int path_error(DWORD error) {
    switch (error) {
    case ERROR_FILE_NOT_FOUND: case ERROR_PATH_NOT_FOUND: return ENOENT;
    case ERROR_ACCESS_DENIED: case ERROR_SHARING_VIOLATION: return EACCES;
    case ERROR_INVALID_NAME: return EINVAL;
    default: return EIO;
    }
}

static char *canonical_path(const Text *path) {
    wchar_t *wide = wide_path(path);
    if (!wide)
        return NULL;
    HANDLE handle = CreateFileW(wide, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE |
                                FILE_SHARE_DELETE, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    DWORD error = GetLastError();
    free(wide);
    if (handle == INVALID_HANDLE_VALUE) {
        errno = path_error(error);
        return NULL;
    }
    DWORD capacity = GetFinalPathNameByHandleW(handle, NULL, 0, FILE_NAME_NORMALIZED);
    if (!capacity) {
        error = GetLastError();
        CloseHandle(handle);
        errno = path_error(error);
        return NULL;
    }
    wide = allocate(capacity, sizeof(wchar_t), 0);
    DWORD length = GetFinalPathNameByHandleW(handle, wide, capacity, FILE_NAME_NORMALIZED);
    error = GetLastError();
    CloseHandle(handle);
    if (!length || length >= capacity) {
        free(wide);
        errno = path_error(error);
        return NULL;
    }
    char *result = utf8_string(wide);
    free(wide);
    if (result)
        for (char *p = result; *p; ++p)
            if (*p == '\\')
                *p = '/';
    return result;
}

static FILE *open_text_path(const Text *path, const char *mode) {
    wchar_t *wide = wide_path(path);
    if (!wide)
        return NULL;
    wchar_t wide_mode[] = {mode[0], L'b', 0};
    FILE *file = _wfopen(wide, wide_mode);
    int error = errno;
    free(wide);
    errno = error;
    return file;
}

static int regular_file(const Text *path) {
    wchar_t *wide = wide_path(path);
    if (!wide)
        return 0;
    DWORD flags = GetFileAttributesW(wide);
    free(wide);
    return flags != INVALID_FILE_ATTRIBUTES && !(flags & FILE_ATTRIBUTE_DIRECTORY);
}
#else
static char *canonical_path(const Text *path) {
    return realpath((const char *)path->bytes, NULL);
}

static FILE *open_text_path(const Text *path, const char *mode) {
    return fopen((const char *)path->bytes, mode);
}

static int regular_file(const Text *path) {
    struct stat info;
    return stat((const char *)path->bytes, &info) == 0 && S_ISREG(info.st_mode);
}
#endif

static Value read_text_file(const Text *path, int lines, int keep_bom) {
    if (memchr(path->bytes, 0, path->length))
        return io_error(EINVAL);
    FILE *file = open_text_path(path, "rb");
    if (!file)
        return io_error(errno);
    size_t capacity = 4096;
    size_t length = 0;
    Text *text = allocate(capacity, 1, sizeof(Text) + 1);
    int error = 0;
    for (;;) {
        length += fread(text->bytes + length, 1, capacity - length, file);
        if (ferror(file)) {
            error = errno ? errno : EIO;
            break;
        }
        if (feof(file))
            break;
        if (capacity > (SIZE_MAX - sizeof(Text) - 1) / 2)
            fail("memory allocation failed");
        capacity *= 2;
        Text *grown = realloc(text, sizeof(Text) + capacity + 1);
        if (!grown)
            fail("memory allocation failed");
        text = grown;
    }
    if (fclose(file) != 0 && !error)
        error = errno;
    if (!error && !valid_utf8(text->bytes, length))
        error = EILSEQ;
    if (error) {
        free(text);
        return io_error(error);
    }
    size_t input = !keep_bom && length >= 3 && memcmp(text->bytes, "\xef\xbb\xbf", 3) == 0 ? 3 : 0;
    size_t output = 0;
    while (input < length) {
        if (text->bytes[input] == '\r' && input + 1 < length && text->bytes[input + 1] == '\n')
            ++input;
        text->bytes[output++] = text->bytes[input++];
    }
    text->length = output;
    text->bytes[output] = 0;
    if (!lines) {
        Value contents = text_value(text->bytes, output);
        free(text);
        return io_result(1, contents);
    }

    Vector *result = new_vector(0);
    size_t start = 0;
    for (size_t i = 0; i < output; ++i)
        if (text->bytes[i] == '\n') {
            push_entry(result, NULL, text_value(text->bytes + start, i - start));
            start = i + 1;
        }
    if (start < output)
        push_entry(result, NULL, text_value(text->bytes + start, output - start));
    free(text);
    return io_result(1, vector_value(result));
}

LIG_ABI Value lig_native_readfile(const Text *path) {
    return read_text_file(path, 0, 0);
}

LIG_ABI Value lig_native_readlines(const Text *path) {
    return read_text_file(path, 1, 0);
}

LIG_ABI Value lig_native_exists(const Text *path) {
    int exists = !memchr(path->bytes, 0, path->length) && regular_file(path);
    return (Value){exists, LIG_BOOL};
}

static Value write_text_file(const Text *path, const Text *text, const char *mode) {
    if (memchr(path->bytes, 0, path->length))
        return io_error(EINVAL);
    FILE *file = open_text_path(path, mode);
    if (!file)
        return io_error(errno);
    int error = fwrite(text->bytes, 1, text->length, file) == text->length ? 0 : (errno ? errno : EIO);
    if (fclose(file) != 0 && !error)
        error = errno;
    return error ? io_error(error) : io_result(1, (Value){1, LIG_BOOL});
}

LIG_ABI Value lig_native_writefile(const Text *path, const Text *text) {
    return write_text_file(path, text, "wb");
}

LIG_ABI Value lig_native_appendfile(const Text *path, const Text *text) {
    return write_text_file(path, text, "ab");
}

LIG_ABI Value lig_native_args(size_t count, char **arguments) {
    Vector *result = new_vector(count);
    for (size_t i = 0; i < count; ++i) {
        size_t length = strlen(arguments[i]);
        if (!valid_utf8((const unsigned char *)arguments[i], length))
            fail("argument is not valid UTF-8");
        push_entry(result, NULL, text_value(arguments[i], length));
    }
    return vector_value(result);
}

static void append_characters(Vector *result, const Text *text) {
    for (size_t i = 0; i < text->length;) {
        unsigned char lead = text->bytes[i];
        size_t length = lead < 0x80 ? 1 : lead < 0xe0 ? 2 : lead < 0xf0 ? 3 : 4;
        push_entry(result, NULL, text_value(text->bytes + i, length));
        i += length;
    }
}

LIG_ABI void lig_native_literal_spread(Vector *result, Value value) {
    value = lig_native_materialize(value);
    if (value.tag == TEXT) {
        append_characters(result, (const Text *)value.payload);
        return;
    }
    if (value.tag != VECTOR)
        fail("expansion needs a vec or str");
    const Vector *source = (const Vector *)value.payload;
    for (size_t i = 0; i < source->length; ++i)
        lig_native_literal_entry(result, entry_key(source, i), source->items[i]);
}

LIG_ABI Value lig_native_text_snapshot(const Text *text) {
    Vector *result = new_vector(0);
    append_characters(result, text);
    return vector_value(result);
}

LIG_ABI Value lig_native_split(const Text *text, const Text *separator) {
    if (!separator->length)
        fail("invalid arguments to split");
    const unsigned char *end = text->bytes + text->length;
    size_t count = 1;
    const unsigned char *part = text->bytes;
    const unsigned char *next;
    while ((next = find_bytes(part, end - part, separator->bytes, separator->length))) {
        ++count;
        part = next + separator->length;
    }

    Vector *result = new_vector(count);
    part = text->bytes;
    for (size_t i = 0; i + 1 < count; ++i) {
        next = find_bytes(part, end - part, separator->bytes, separator->length);
        push_entry(result, NULL, text_value(part, next - part));
        part = next + separator->length;
    }
    push_entry(result, NULL, text_value(part, end - part));
    return vector_value(result);
}

LIG_ABI Value lig_native_join(const Vector *vector, const Text *separator) {
    size_t length = 0;
    for (size_t i = 0; i < vector->length; ++i) {
        Value value = vector->items[i];
        if (value.tag != TEXT)
            fail("join expects a vector of strings");
        const Text *piece = (const Text *)value.payload;
        if (i) {
            if (separator->length > SIZE_MAX - length)
                fail("memory allocation failed");
            length += separator->length;
        }
        if (piece->length > SIZE_MAX - length)
            fail("memory allocation failed");
        length += piece->length;
    }
    Text *result = new_text(length);
    unsigned char *output = result->bytes;
    for (size_t i = 0; i < vector->length; ++i) {
        const Text *piece = (const Text *)vector->items[i].payload;
        if (i) {
            memcpy(output, separator->bytes, separator->length);
            output += separator->length;
        }
        memcpy(output, piece->bytes, piece->length);
        output += piece->length;
    }
    return (Value){(uintptr_t)result, TEXT};
}

_Static_assert(sizeof(double) == sizeof(uint64_t) && DBL_MANT_DIG == 53, "binary64 layout");

static Value real_value(double number) {
    if (!isfinite(number))
        fail("non-finite result");
    Value value = {0, REAL};
    if (number != 0.0)
        memcpy(&value.payload, &number, sizeof(number));
    return value;
}

static int is_number(Value value) {
    return value.tag == INTEGER || value.tag == REAL;
}

static double as_real(Value value) {
    if (value.tag == INTEGER)
        return (double)(int64_t)value.payload;
    if (value.tag != REAL)
        fail("operand type mismatch");
    double number;
    memcpy(&number, &value.payload, sizeof(number));
    return number;
}

static int digit_value(unsigned char byte) {
    if (byte >= '0' && byte <= '9')
        return byte - '0';
    if (byte >= 'a' && byte <= 'f')
        return byte - 'a' + 10;
    if (byte >= 'A' && byte <= 'F')
        return byte - 'A' + 10;
    return 16;
}

static int digit_run(const unsigned char **cursor, const unsigned char *end, int base) {
    const unsigned char *start = *cursor;
    while (*cursor < end && digit_value(**cursor) < base) {
        ++*cursor;
        if (*cursor < end && **cursor == '_') {
            ++*cursor;
            if (*cursor == end || digit_value(**cursor) >= base)
                return 0;
        }
    }
    return *cursor != start;
}

static int parse_number(const Text *text, Value *result) {
    const unsigned char *p = text->bytes;
    const unsigned char *end = p + text->length;
    int negative = p < end && *p == '-';
    if (p < end && (*p == '+' || *p == '-'))
        ++p;
    int base = 10;
    if (end - p >= 2 && *p == '0') {
        if (p[1] == 'x' || p[1] == 'X')
            base = 16;
        else if (p[1] == 'b')
            base = 2;
        else if (p[1] == 'o')
            base = 8;
        if (base != 10)
            p += 2;
    }
    const unsigned char *digits = p;
    if (!digit_run(&p, end, base))
        return 0;
    int real = 0;
    if (base == 10 && p < end && *p == '.') {
        real = 1;
        ++p;
        if (!digit_run(&p, end, 10))
            return 0;
    }
    if (base == 10 && p < end && (*p == 'e' || *p == 'E')) {
        real = 1;
        ++p;
        if (p < end && (*p == '+' || *p == '-'))
            ++p;
        if (!digit_run(&p, end, 10))
            return 0;
    }
    if (p != end)
        return 0;

    if (real) {
        char *clean = allocate(text->length, 1, 1);
        size_t written = 0;
        for (size_t i = 0; i < text->length; ++i)
            if (text->bytes[i] != '_')
                clean[written++] = text->bytes[i];
        clean[written] = 0;
        double value = strtod(clean, NULL);
        free(clean);
        if (!isfinite(value))
            return 0;
        *result = real_value(value);
        return 1;
    }

    uint64_t limit = (uint64_t)INT64_MAX + negative;
    uint64_t number = 0;
    for (p = digits; p < end; ++p) {
        if (*p == '_')
            continue;
        unsigned digit = digit_value(*p);
        if (number > (limit - digit) / base)
            return 0;
        number = number * base + digit;
    }
    *result = (Value){negative ? 0 - number : number, INTEGER};
    return 1;
}

LIG_ABI Value lig_native_cantonum(const Text *text) {
    Value result;
    return (Value){parse_number(text, &result), LIG_BOOL};
}

LIG_ABI Value lig_native_tonum(const Text *text) {
    Value result;
    if (!parse_number(text, &result))
        fail("invalid number");
    return result;
}

static int64_t integer_product(int64_t left, int64_t right) {
    int64_t result;
    if (__builtin_mul_overflow(left, right, &result))
        fail("integer out of range");
    return result;
}

static int64_t integer_power(int64_t base, uint64_t exponent) {
    int64_t result = 1;
    while (exponent) {
        if (exponent & 1)
            result = integer_product(result, base);
        exponent >>= 1;
        if (exponent)
            base = integer_product(base, base);
    }
    return result;
}

static Value repeat_text(const Text *text, int64_t count) {
    if (count < 0)
        fail("invalid repetition count");
    if (text->length != 0 && (uint64_t)count > (SIZE_MAX - sizeof(Text) - 1) / text->length)
        fail("result too large");
    Text *result = new_text(text->length * (size_t)count);
    if (text->length != 0)
        for (size_t i = 0; i < (size_t)count; ++i)
            memcpy(result->bytes + i * text->length, text->bytes, text->length);
    return (Value){(uintptr_t)result, TEXT};
}

static _Noreturn __attribute__((noinline, cold)) void fail_arithmetic(Value left, Value right, int operation) {
    const char name[] = {(char)operation, 0};
    fail_operands(name, left, right);
}

static _Noreturn __attribute__((noinline, cold)) void fail_unary(Value value, int operation) {
    switch (operation) {
    case 'a': fail("invalid arguments to abs");
    case 'c': fail("invalid arguments to ceil");
    case 'f': fail("invalid arguments to floor");
    case 'r': fail("invalid arguments to round");
    case 's': fail("invalid arguments to sqrt");
    }
    const char name[] = {(char)operation, 0};
    write_operands(name, 1, &value, 1);
    finish_failure();
}

LIG_ABI Value lig_native_arithmetic(Value left, Value right, int operation) {
    if (operation == '*' && left.tag == TEXT && right.tag == INTEGER)
        return repeat_text((const Text *)left.payload, (int64_t)right.payload);
    if (left.tag == INTEGER && right.tag == INTEGER && operation != '/') {
        int64_t a = (int64_t)left.payload;
        int64_t b = (int64_t)right.payload;
        int64_t n;
        switch (operation) {
        case '+':
            if (__builtin_add_overflow(a, b, &n))
                fail("integer out of range");
            return (Value){(uint64_t)n, INTEGER};
        case '-':
            if (__builtin_sub_overflow(a, b, &n))
                fail("integer out of range");
            return (Value){(uint64_t)n, INTEGER};
        case '*':
            return (Value){(uint64_t)integer_product(a, b), INTEGER};
        case '%':
            if (b == 0)
                fail("division by zero");
            n = b == -1 ? 0 : a % b;
            if (n != 0 && ((n < 0) != (b < 0)))
                n += b;
            return (Value){(uint64_t)n, INTEGER};
        case '^':
            if (b >= 0)
                return (Value){(uint64_t)integer_power(a, b), INTEGER};
            break;
        }
    }

    /* Reading the operands here avoids two calls on every operation. */
    double a, b;
    if (left.tag == REAL)
        memcpy(&a, &left.payload, sizeof(a));
    else if (left.tag == INTEGER)
        a = (double)(int64_t)left.payload;
    else
        fail_arithmetic(left, right, operation);
    if (right.tag == REAL)
        memcpy(&b, &right.payload, sizeof(b));
    else if (right.tag == INTEGER)
        b = (double)(int64_t)right.payload;
    else
        fail_arithmetic(left, right, operation);
    if ((operation == '/' || operation == '%') && b == 0)
        fail("division by zero");
    switch (operation) {
    case '+': return real_value(a + b);
    case '-': return real_value(a - b);
    case '*': return real_value(a * b);
    case '/': return real_value(a / b);
    case '^': return real_value(pow(a, b));
    case '%': {
        double n = fmod(a, b);
        return real_value(n != 0 && ((n < 0) != (b < 0)) ? n + b : n);
    }
    default: fail("invalid numeric operator");
    }
}

LIG_ABI Value lig_native_numeric_unary(Value value, int operation) {
    if (!is_number(value))
        fail_unary(value, operation);
    if (operation == '+')
        return value;
    if (value.tag == INTEGER && operation != 's') {
        int64_t number = (int64_t)value.payload;
        if (operation != '-' && operation != 'a')
            return value;
        if (operation == 'a' && number >= 0)
            return value;
        if (number == INT64_MIN)
            fail("integer out of range");
        return (Value){(uint64_t)-number, INTEGER};
    }
    double number = as_real(value);
    switch (operation) {
    case '-': return real_value(-number);
    case 'a': return real_value(fabs(number));
    case 's': return real_value(sqrt(number));
    case 'f': number = floor(number); break;
    case 'c': number = ceil(number); break;
    case 'r': number = round(number); break;
    default: fail("invalid numeric operator");
    }
    if (number < -0x1p63 || number >= 0x1p63)
        fail("integer out of range");
    return (Value){(uint64_t)(int64_t)number, INTEGER};
}

static int compare_mixed(int64_t integer, double real) {
    if (real >= 0x1p63)
        return -1;
    if (real < -0x1p63)
        return 1;
    int64_t whole = (int64_t)real;
    if (integer != whole)
        return (integer > whole) - (integer < whole);
    double fraction = real - (double)whole;
    return (fraction < 0) - (fraction > 0);
}

static int matches_parameter(uint64_t expected, Value value) {
    if (expected == CALLABLE)
        return value.tag >= CALLABLE && value.tag <= SUPER;
    return value.tag == expected || (expected == INTEGER && value.tag == REAL);
}

static size_t parameter_rank(const Parameter *parameter, Value value) {
    if (!matches_parameter(parameter->tag, value))
        return SIZE_MAX;
    if (!parameter->object_type)
        return parameter->tag == OBJECT ? SIZE_MAX - 1 : 0;
    const Object *object = (const Object *)value.payload;
    size_t distance = 0;
    for (const Class *type = object->type; type; type = type->parent, ++distance)
        if (type == parameter->object_type)
            return distance;
    return SIZE_MAX;
}

static int bind_arguments(size_t arity, const Parameter *parameters, const Vector *args,
                          Value *bound, size_t *ranks) {
    memset(bound, 0, args->length * sizeof(*bound));
    for (size_t i = 0; i < args->length; ++i) {
        size_t slot = i;
        const Text *key = entry_key(args, i);
        if (key) {
            for (slot = 0; slot < arity; ++slot) {
                const Text *name = parameters[slot].name;
                if (name->length == key->length && memcmp(name->bytes, key->bytes, key->length) == 0)
                    break;
            }
        }
        if (slot == arity || bound[slot].tag)
            return 0;
        size_t rank = parameter_rank(&parameters[slot], args->items[i]);
        if (rank == SIZE_MAX)
            return 0;
        bound[slot] = args->items[i];
        if (ranks)
            ranks[i] = rank;
    }
    return 1;
}

typedef struct Overload {
    struct Overload *next;
    size_t index;
    size_t ranks[];
} Overload;

static int dominates(const size_t *a, const size_t *b, size_t arity) {
    int closer = 0;
    for (size_t i = 0; i < arity; ++i) {
        if (a[i] > b[i])
            return 0;
        closer |= a[i] < b[i];
    }
    return closer;
}

static void consider_overload(Overload **choices, size_t index, const Parameter *parameters,
                              const Vector *args, Value *bound, size_t *ranks) {
    if (!bind_arguments(args->length, parameters, args, bound, ranks))
        return;
    for (const Overload *match = *choices; match; match = match->next)
        if (dominates(match->ranks, ranks, args->length))
            return;
    for (Overload **link = choices; *link;) {
        Overload *match = *link;
        if (dominates(ranks, match->ranks, args->length)) {
            *link = match->next;
            free(match);
        } else {
            link = &match->next;
        }
    }
    Overload *match = allocate(args->length, sizeof(*ranks), sizeof(*match));
    match->index = index;
    memcpy(match->ranks, ranks, args->length * sizeof(*ranks));
    match->next = *choices;
    *choices = match;
}

static size_t take_overload(Overload *choices) {
    if (!choices)
        return SIZE_MAX;
    if (choices->next)
        fail("ambiguous overload");
    size_t index = choices->index;
    free(choices);
    return index;
}

static const Signature *select_signature(const Callable *group, const Vector *args, Value *bound) {
    if (!group->count)
        return NULL;
    if (group->count == 1) {
        const Signature *signature = &group->signatures[0];
        return signature->arity == args->length &&
            bind_arguments(signature->arity, signature->parameters, args, bound, NULL) ? signature : NULL;
    }
    Overload *choices = NULL;
    size_t *ranks = allocate(args->length ? args->length : 1, sizeof(*ranks), 0);
    for (size_t i = 0; i < group->count; ++i) {
        const Signature *signature = &group->signatures[i];
        if (signature->arity == args->length)
            consider_overload(&choices, i, signature->parameters, args, bound, ranks);
    }
    free(ranks);
    size_t index = take_overload(choices);
    if (index == SIZE_MAX)
        return NULL;
    const Signature *signature = &group->signatures[index];
    bind_arguments(signature->arity, signature->parameters, args, bound, NULL);
    return signature;
}

LIG_ABI int lig_native_compare(Value left, Value right, int ordered);

static const SpecialValue *find_special(const Callable *group, const Value *values, size_t count) {
    if (!group->special)
        return NULL;
    for (const SpecialValue *entry = *group->special; entry; entry = entry->next) {
        if (entry->arguments->length != count)
            continue;
        size_t index = 0;
        while (index < count && lig_native_compare(entry->arguments->items[index], values[index], 0) == 0)
            ++index;
        if (index == count)
            return entry;
    }
    return NULL;
}

LIG_ABI void lig_native_register_special(const Callable *group, Vector *args, Value result) {
    Value *bound = new_cell(args->length ? args->length : 1, sizeof(Value), 0, SCANNED);
    int matches = 0;
    for (size_t i = 0; i < group->count; ++i) {
        const Signature *signature = &group->signatures[i];
        if (signature->allows_special && signature->arity == args->length && bind_arguments(signature->arity, signature->parameters, args, bound, NULL)) {
            matches = 1;
            break;
        }
    }
    release_cell(bound);
    if (!matches)
        fail("no matching function signature for one-value definition");
    if (find_special(group, args->items, args->length))
        fail("duplicate one-value definition");
    SpecialValue *entry = new_cell(1, sizeof(*entry), 0, SCANNED);
    *entry = (SpecialValue){args, result, *group->special, special_values};
    special_values = entry;
    *group->special = entry;
}

static int text_matches(const Text *a, const Text *b) {
    return a->length == b->length && memcmp(a->bytes, b->bytes, a->length) == 0;
}

static const Field *lookup_field(const Class *type, const Text *name, const Class **owner, size_t *slot) {
    *slot = 0;
    for (; type; type = type->parent)
        for (size_t i = 0; i < type->field_count; ++i, ++*slot)
            if (text_matches(type->fields[i].name, name)) {
                *owner = type;
                return &type->fields[i];
            }
    return NULL;
}

static int same_method(const Method *a, const Method *b) {
    if (a->arity != b->arity || !text_matches(a->name, b->name))
        return 0;
    for (size_t i = 0; i < a->arity; ++i)
        if (a->parameters[i].tag != b->parameters[i].tag ||
            a->parameters[i].object_type != b->parameters[i].object_type)
            return 0;
    return 1;
}

LIG_ABI void lig_native_validate_class(const Class *type) {
    const Class *fast = type, *slow = type;
    while (fast && fast->parent) {
        fast = fast->parent->parent;
        slow = slow->parent;
        if (fast == slow)
            fail("inheritance cycle");
    }
    for (size_t i = 0; i < type->field_count; ++i) {
        const Class *owner;
        size_t slot;
        lookup_field(type, type->fields[i].name, &owner, &slot);
        if (slot != i || lookup_field(type->parent, type->fields[i].name, &owner, &slot))
            fail("duplicate field");
    }
    for (size_t i = 0; i < type->method_count; ++i) {
        const Method *method = &type->methods[i];
        for (size_t j = 0; j < method->arity; ++j) {
            const Class *owner;
            size_t slot;
            if (lookup_field(type, method->parameters[j].name, &owner, &slot))
                fail("method argument conflicts with an object field");
        }
        for (size_t j = 0; j < i; ++j)
            if (same_method(method, &type->methods[j]))
                fail("duplicate object method");
        if (method->role != REGULAR_METHOD)
            continue;
        int inherited = 0;
        for (const Class *base = type->parent; base && !inherited; base = base->parent)
            for (size_t j = 0; j < base->method_count; ++j)
                if (base->methods[j].role == REGULAR_METHOD && same_method(method, &base->methods[j])) {
                    inherited = 1;
                    break;
                }
        if (inherited != (int)method->override)
            fail("invalid @override");
    }
}

static Object *new_object(const Class *type, const Object *copied) {
    size_t count = 0;
    int destructor = 0;
    for (const Class *owner = type; owner; owner = owner->parent) {
        count += owner->field_count;
        for (size_t i = 0; i < owner->method_count; ++i)
            destructor |= owner->methods[i].role == DESTRUCTOR;
    }
    Object *object = new_cell(count, sizeof(Value), sizeof(Object), SCANNED);
    object->type = type;
    /* Destructors run when the program ends, so their instances are kept until then. */
    if (destructor) {
        object->previous = objects;
        objects = object;
    }
    if (copied)
        memcpy(object->fields, copied->fields, count * sizeof(Value));
    return object;
}

LIG_ABI Value lig_native_objcopy(const Object *object) {
    return (Value){(uintptr_t)new_object(object->type, object), OBJECT};
}

static Value member_value(Object *object, const Class *start, const Text *name, uint64_t tag, uint64_t constructor) {
    Member *member = new_cell(1, sizeof(*member), 0, SCANNED);
    *member = (Member){object, start, name, constructor};
    return (Value){(uintptr_t)member, tag};
}

LIG_ABI Value lig_native_read_field(Object *object, const Class *caller, const Text *name, int optional) {
    const Class *owner;
    size_t slot;
    const Field *field = lookup_field(object->type, name, &owner, &slot);
    if (!field) {
        if (optional)
            return (Value){0, 0};
        fail("unknown object field");
    }
    if (!field->public && owner != caller)
        fail("object field is private");
    if (!object->fields[slot].tag)
        fail("object field is uninitialized");
    return object->fields[slot];
}

static Value read_member(Object *object, const Class *start, const Text *name,
                         const Class *caller, int fields) {
    if (fields) {
        Value field = lig_native_read_field(object, caller, name, 1);
        if (field.tag)
            return field;
    }
    for (const Class *owner = start; owner; owner = owner->parent)
        for (size_t i = 0; i < owner->method_count; ++i) {
            const Method *method = &owner->methods[i];
            if (method->role == REGULAR_METHOD && text_matches(method->name, name) &&
                (method->public || owner == caller))
                return member_value(object, start, name, METHOD, 0);
        }
    return (Value){0, 0};
}

LIG_ABI Value lig_native_implicit(Object *object, const Class *caller, const Text *name) {
    if (name->length == 5 && memcmp(name->bytes, "super", 5) == 0) {
        if (!caller->parent)
            fail("super has no parent");
        return member_value(object, caller->parent, NULL, SUPER, 0);
    }
    return read_member(object, object->type, name, caller, 1);
}

LIG_ABI Value lig_native_member(Value base, const Text *name, const Class *caller) {
    Value result = {0, 0};
    if (base.tag == OBJECT) {
        Object *object = (Object *)base.payload;
        result = read_member(object, object->type, name, caller, 1);
    } else if (base.tag == SUPER) {
        const Member *member = (const Member *)base.payload;
        result = read_member(member->receiver, member->start, name, caller, 0);
    }
    if (!result.tag)
        fail("unknown object member");
    return result;
}

/* Reads the target of super.name(...) written inside a constructor. Programs
 * never hold the constructor itself as a value. */
LIG_ABI Value lig_native_super_target(Value base, const Text *name, const Class *caller, Object *receiver) {
    if (base.tag == SUPER) {
        const Member *member = (const Member *)base.payload;
        if (member->receiver == receiver && member->start == caller->parent && text_matches(name, member->start->name))
            return member_value(receiver, member->start, name, METHOD, 1);
    }
    return lig_native_member(base, name, caller);
}

LIG_ABI int lig_native_field_set(Object *object, const Class *caller, const Text *name,
                         Value value, int optional) {
    const Class *owner;
    size_t slot;
    const Field *field = lookup_field(object->type, name, &owner, &slot);
    if (!field) {
        if (optional)
            return 0;
        fail("unknown object field");
    }
    if (!field->public && owner != caller)
        fail("object field is private");
    Parameter expected = {field->name, field->tag, field->object_type};
    if (parameter_rank(&expected, value) == SIZE_MAX) {
        static const char *const errors[] = {
            [INTEGER] = "field expects num", [LIG_BOOL] = "field expects bool",
            [TEXT] = "field expects str", [VECTOR] = "field expects *vec",
            [OBJECT] = "field expects the declared instance pointer type", [CALLABLE] = "field expects func"
        };
        fail(errors[field->tag]);
    }
    object->fields[slot] = value;
    return 1;
}

/* Tells whether a method accepts all the positional arguments that another one accepts. */
static int accepts_all(const Method *method, const Method *other) {
    if (method->arity != other->arity)
        return 0;
    for (size_t i = 0; i < method->arity; ++i) {
        const Parameter *expected = &method->parameters[i], *narrower = &other->parameters[i];
        if (expected->tag != narrower->tag)
            return 0;
        const Class *type = narrower->object_type;
        while (type && type != expected->object_type)
            type = type->parent;
        if (expected->object_type && !type)
            return 0;
    }
    return 1;
}

/* A call selects the nearest class that accepts the arguments before it checks access,
 * so an inaccessible method also hides the ancestors' methods whose arguments it accepts. */
static int method_usable(const Class *type, const Class *owner, const Method *method, const Class *caller) {
    if (!method->public && owner != caller)
        return 0;
    for (; type != owner; type = type->parent)
        for (size_t i = 0; i < type->method_count; ++i) {
            const Method *nearer = &type->methods[i];
            if (nearer->role == REGULAR_METHOD && !nearer->public && type != caller &&
                text_matches(nearer->name, method->name) && accepts_all(nearer, method))
                return 0;
        }
    return 1;
}

static _Noreturn __attribute__((noinline, cold)) void fail_method(const Class *type, const Text *name, const Vector *args, const Class *caller) {
    const Definition *written = NULL;
    write_call(name ? "method" : "constructor", name ? name : type->name, args);
    for (const Class *owner = type; owner; owner = owner->parent)
        for (size_t i = 0; i < owner->method_count; ++i) {
            const Method *method = &owner->methods[i];
            if (name ? method->role == REGULAR_METHOD && text_matches(name, method->name) && method_usable(type, owner, method, caller) : method->role == CONSTRUCTOR)
                write_definition(&written, method->name, method->arity, method->parameters);
        }
    finish_failure();
}

/* Construction runs on a new instance, or on the existing one when a child
 * constructor names its parent's constructor through super. */
static Value call_object(Value target, const Vector *args, const Class *caller) {
    const Member *member = target.tag == METHOD ? (const Member *)target.payload : NULL;
    const Class *type = member ? member->start : (const Class *)target.payload;
    int constructing = !member || member->constructor;
    uint64_t role = constructing ? CONSTRUCTOR : REGULAR_METHOD;
    int has_constructor = 0;
    Value *bound = new_cell(args->length ? args->length : 1, sizeof(Value), 0, SCANNED);
    size_t *ranks = allocate(args->length ? args->length : 1, sizeof(*ranks), 0);
    for (const Class *owner = type; owner; owner = owner->parent) {
        Overload *choices = NULL;
        for (size_t i = 0; i < owner->method_count; ++i) {
            const Method *method = &owner->methods[i];
            if (method->role != role || (!constructing && !text_matches(member->name, method->name)))
                continue;
            has_constructor = 1;
            if (method->arity == args->length)
                consider_overload(&choices, i, method->parameters, args, bound, ranks);
        }
        size_t index = take_overload(choices);
        if (index == SIZE_MAX)
            continue;
        const Method *method = &owner->methods[index];
        if (!constructing && !method->public && owner != caller)
            fail("object method is private");
        bind_arguments(method->arity, method->parameters, args, bound, NULL);
        free(ranks);
        Object *object = member ? member->receiver : new_object(type, NULL);
        Value result = method->body(bound, object);
        release_cell(bound);
        if (!member)
            return (Value){(uintptr_t)object, OBJECT};
        return constructing ? (Value){0, 0} : result;
    }
    free(ranks);
    release_cell(bound);
    if (!constructing || has_constructor || args->length)
        fail_method(type, constructing ? NULL : member->name, args, caller);
    return member ? (Value){0, 0} : (Value){(uintptr_t)new_object(type, NULL), OBJECT};
}

LIG_ABI void lig_native_finalize(void) {
    for (Object *object = objects; object; object = object->previous)
        for (const Class *owner = object->type; owner; owner = owner->parent)
            for (size_t i = 0; i < owner->method_count; ++i)
                if (owner->methods[i].role == DESTRUCTOR)
                    owner->methods[i].body(NULL, object);
}

static Value call_value(Value target, const Vector *args, int use_special, const Class *caller) {
    int named = 0;
    size_t positional = args->length;
    for (size_t i = 0; i < args->length; ++i) {
        if (entry_key(args, i)) {
            if (!named)
                positional = i;
            named = 1;
        } else if (named)
            fail("positional arguments must precede named arguments");
    }

    if (target.tag == CLASS || target.tag == METHOD) {
        Value result = call_object(target, args, caller);
        return target.tag == CLASS ? lig_native_raw(result) : result;
    }
    if (target.tag == SUPER)
        fail("super must name a method");
    if (target.tag != CALLABLE)
        fail("value is not callable");
    const Callable *callable = (const Callable *)target.payload;

    int builtin = callable->builtin || callable->options;
    Vector normalized = *args;
    Value *normalized_items = NULL;
    if (builtin) {
        for (size_t i = 0; i < args->length; ++i) {
            if (args->items[i].tag != RAW_VECTOR && args->items[i].tag != RAW_OBJECT)
                continue;
            normalized_items = new_cell(args->length, sizeof(Value), 0, SCANNED);
            for (size_t j = 0; j < args->length; ++j)
                normalized_items[j] = lig_native_materialize(args->items[j]);
            normalized.items = normalized_items;
            args = &normalized;
            break;
        }
    }
    int returns_existing = builtin && callable->name &&
        ((callable->name->length == 3 && memcmp(callable->name->bytes, "min", 3) == 0) ||
         (callable->name->length == 3 && memcmp(callable->name->bytes, "max", 3) == 0));

    if (callable->options && (named || !callable->builtin)) {
        if (callable->count != SIZE_MAX && positional != callable->count)
            fail_call(callable, args, !use_special);
        Value result = callable->options(args, positional, caller);
        release_cell(normalized_items);
        return returns_existing ? result : lig_native_raw(result);
    }

    NativeBody body = NULL;
    Value *bound = NULL;
    if (callable->builtin) {
        if (named || callable->count != args->length)
            fail_call(callable, args, !use_special);
        body = callable->builtin;
    } else {
        bound = new_cell(args->length ? args->length : 1, sizeof(Value), 0, SCANNED);
        for (const Callable *group = callable; group && !body; group = group->fallback) {
            const Signature *signature = select_signature(group, args, bound);
            if (!signature)
                continue;
            if (use_special && !named && signature->allows_special) {
                const SpecialValue *entry = find_special(group, bound, args->length);
                if (entry) {
                    release_cell(bound);
                    return entry->result;
                }
            }
            body = signature->body;
        }
    }
    if (!body)
        fail_call(callable, args, !use_special);

    Value result = body(bound ? bound : args->items);
    release_cell(bound);
    if (builtin) {
        release_cell(normalized_items);
        if (!returns_existing) result = lig_native_raw(result);
    }
    return result;
}

LIG_ABI Value lig_native_operator(const Callable *callable, size_t arity, Value left, Value right) {
    Value values[] = {left, right};
    Vector args = {arity, values, NULL, arity};
    return call_value((Value){(uintptr_t)callable, CALLABLE}, &args, 0, NULL);
}

LIG_ABI Value lig_native_call(Value target, Vector *args, const Class *caller) {
    Value result = call_value(target, args, 1, caller);
    release_cell(args->items);
    release_cell(args->keys);
    release_cell(args);
    return result;
}

static Value reference_text(Value value) {
    const Text *name;
    const char *prefix;
    switch (value.tag) {
    case OBJECT:
        name = ((const Object *)value.payload)->type->name;
        prefix = "<";
        break;
    case CLASS:
        name = ((const Class *)value.payload)->name;
        prefix = "<object ";
        break;
    case METHOD:
        name = ((const Member *)value.payload)->name;
        prefix = "<function ";
        break;
    case CALLABLE:
        name = ((const Callable *)value.payload)->name;
        prefix = "<function ";
        break;
    case SUPER:
        return text_value("<super>", 7);
    default:
        fail("operand type mismatch");
    }
    size_t length = strlen(prefix);
    Text *display = new_text(length + name->length + 1);
    memcpy(display->bytes, prefix, length);
    memcpy(display->bytes + length, name->bytes, name->length);
    display->bytes[length + name->length] = '>';
    return (Value){(uintptr_t)display, TEXT};
}

LIG_ABI int lig_native_compare(Value left, Value right, int ordered) {
    left = lig_native_materialize(left);
    right = lig_native_materialize(right);
    if (left.tag == INTEGER && right.tag == INTEGER)
        return ((int64_t)left.payload > (int64_t)right.payload) -
               ((int64_t)left.payload < (int64_t)right.payload);
    if (is_number(left) && is_number(right)) {
        if (left.tag == INTEGER)
            return compare_mixed((int64_t)left.payload, as_real(right));
        if (right.tag == INTEGER)
            return -compare_mixed((int64_t)right.payload, as_real(left));
        double a = as_real(left), b = as_real(right);
        return (a > b) - (a < b);
    }
    if (left.tag == TEXT && right.tag == TEXT) {
        const Text *a = (const Text *)left.payload, *b = (const Text *)right.payload;
        size_t length = a->length < b->length ? a->length : b->length;
        int result = memcmp(a->bytes, b->bytes, length);
        return result ? result : (a->length > b->length) - (a->length < b->length);
    }
    if (ordered) {
        static const char *const operators[] = {"", "<", "<=", ">", ">="};
        fail_operands(operators[ordered], left, right);
    }
    if (left.tag == CALLABLE && right.tag == CALLABLE) {
        const Callable *a = (const Callable *)left.payload, *b = (const Callable *)right.payload;
        return a->identity != b->identity;
    }
    if (left.tag == right.tag && (left.tag == METHOD || left.tag == SUPER)) {
        const Member *a = (const Member *)left.payload, *b = (const Member *)right.payload;
        return a->receiver != b->receiver || a->start != b->start ||
               (left.tag == METHOD && !text_matches(a->name, b->name));
    }
    return left.tag != right.tag || left.payload != right.payload;
}

/* A power of two can have unequal gaps to its neighboring doubles.
 * The closest decimal may round away while its neighbor rounds back. */
static int try_neighbor(char *scientific, size_t size, double number) {
    const char *marker = strchr(scientific, 'e');
    int exponent = (int)strtol(marker + 1, NULL, 10);
    uint64_t significand = 0;
    int digits = 0;
    for (const char *p = scientific; p < marker; ++p)
        if (*p >= '0' && *p <= '9') {
            significand = significand * 10 + (*p - '0');
            ++digits;
        }
    int scale = exponent - digits + 1;
    const char *sign = number < 0 ? "-" : "";
    for (int direction = -1; direction <= 1; direction += 2) {
        if (significand <= 1 && direction < 0)
            continue;
        uint64_t neighbor = direction < 0 ? significand - 1 : significand + 1;
        char candidate[32];
        snprintf(candidate, sizeof(candidate), "%s%" PRIu64 "e%d", sign, neighbor, scale);
        if (strtod(candidate, NULL) != number)
            continue;

        char decimal[DBL_DECIMAL_DIG + 2];
        int length = snprintf(decimal, sizeof(decimal), "%" PRIu64, neighbor);
        int normalized = scale + length - 1;
        while (length > 1 && decimal[length - 1] == '0')
            decimal[--length] = 0;
        if (length == 1)
            snprintf(scientific, size, "%s%ce%d", sign, decimal[0], normalized);
        else
            snprintf(scientific, size, "%s%c.%se%d", sign, decimal[0], decimal + 1, normalized);
        return 1;
    }
    return 0;
}

static Value format_real(Value value, int fixed) {
    double number = as_real(value);
    char scientific[32];
    for (int precision = 0; precision < DBL_DECIMAL_DIG; ++precision) {
        snprintf(scientific, sizeof(scientific), "%.*e", precision, number);
        if (strtod(scientific, NULL) == number || try_neighbor(scientific, sizeof(scientific), number))
            break;
    }

    char *marker = strchr(scientific, 'e');
    int exponent = (int)strtol(marker + 1, NULL, 10);
    *marker = 0;
    char formatted[384];
    double magnitude = fabs(number);
    if (!fixed && magnitude != 0 && (magnitude < 1e-4 || magnitude >= 1e16)) {
        int length = snprintf(formatted, sizeof(formatted), "%se%d", scientific, exponent);
        return text_value(formatted, length);
    }

    char digits[DBL_DECIMAL_DIG + 1];
    size_t count = 0;
    const char *mantissa = scientific;
    char *out = formatted;
    if (*mantissa == '-')
        *out++ = *mantissa++;
    while (*mantissa) {
        if (*mantissa != '.')
            digits[count++] = *mantissa;
        ++mantissa;
    }
    int point = exponent + 1;
    if (point <= 0) {
        *out++ = '0';
        *out++ = '.';
        for (int i = point; i < 0; ++i)
            *out++ = '0';
    }
    for (size_t i = 0; i < count; ++i) {
        if (point > 0 && i == (size_t)point)
            *out++ = '.';
        *out++ = digits[i];
    }
    if (point > 0 && count <= (size_t)point) {
        for (size_t i = count; i < (size_t)point; ++i)
            *out++ = '0';
        *out++ = '.';
        *out++ = '0';
    }
    return text_value(formatted, out - formatted);
}

static int key_is(const Text *key, const char *literal) {
    size_t length = strlen(literal);
    return key->length == length && memcmp(key->bytes, literal, length) == 0;
}

static size_t option_length(Value value) {
    if (value.tag != INTEGER || value.payload > 1000000)
        fail("size out of range");
    return (size_t)value.payload;
}

/* Every finite binary64 has at most 1074 fractional decimal digits. */
static Text *fixed_digits(Value value, size_t digits) {
    char exact[1390];
    int negative;
    if (value.tag == INTEGER) {
        int64_t integer = (int64_t)value.payload;
        negative = integer < 0;
        uint64_t magnitude = negative ? 0 - (uint64_t)integer : (uint64_t)integer;
        snprintf(exact, sizeof(exact), "%" PRIu64, magnitude);
    } else {
        double number = as_real(value);
        negative = number < 0;
        snprintf(exact, sizeof(exact), "%.1074f", fabs(number));
    }

    char *point = strchr(exact, '.');
    size_t whole = point ? (size_t)(point - exact) : strlen(exact);
    const char *fraction = point ? point + 1 : "";
    size_t available = strlen(fraction);
    size_t kept = digits < available ? digits : available;
    size_t length = whole + digits;
    char *rounded = allocate(length, 1, 1);
    rounded[0] = '0';
    memcpy(rounded + 1, exact, whole);
    memcpy(rounded + 1 + whole, fraction, kept);
    memset(rounded + 1 + whole + kept, '0', digits - kept);

    if (digits < available && fraction[digits] >= '5')
        for (size_t i = length + 1; i != 0;) {
            --i;
            if (rounded[i] == '9')
                rounded[i] = '0';
            else {
                ++rounded[i];
                break;
            }
        }

    const char *start = rounded;
    if (rounded[0] == '0')
        ++start;
    else {
        ++whole;
        ++length;
    }
    size_t index = 0;
    while (index < length && start[index] == '0')
        ++index;
    negative = negative && index != length;
    Text *text = new_text(length + negative + (digits != 0));
    unsigned char *out = text->bytes;
    if (negative)
        *out++ = '-';
    memcpy(out, start, whole);
    if (digits) {
        out[whole] = '.';
        memcpy(out + whole + 1, start + whole, digits);
    }
    free(rounded);
    return text;
}

static Text *group_decimal(const Text *text, const Text *separator) {
    size_t first = text->bytes[0] == '-';
    const unsigned char *point = memchr(text->bytes, '.', text->length);
    size_t end = point ? (size_t)(point - text->bytes) : text->length;
    size_t groups = (end - first - 1) / 3;
    if (groups && separator->length > (SIZE_MAX - text->length) / groups)
        fail("result too large");
    Text *result = new_text(text->length + groups * separator->length);
    unsigned char *out = result->bytes;
    for (size_t i = 0; i < end; ++i) {
        if (i > first && (end - i) % 3 == 0) {
            memcpy(out, separator->bytes, separator->length);
            out += separator->length;
        }
        *out++ = text->bytes[i];
    }
    memcpy(out, text->bytes + end, text->length - end);
    return result;
}

static Value display_value(Value value, int convert);

LIG_ABI Value lig_native_options_tostr(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    Value value = args->items[0];
    if (args->length == positional)
        return display_value(value, 1);
    if (!is_number(value))
        fail("tostr formatting needs a number");
    const Text *separator = NULL;
    size_t digits = 0;
    int fixed = 0;
    for (size_t i = positional; i < args->length; ++i) {
        const Text *key = entry_key(args, i);
        Value option = args->items[i];
        if (key_is(key, "digits") && option.tag == INTEGER) {
            digits = option_length(option);
            fixed = 1;
        } else if (key_is(key, "sep") && option.tag == TEXT && ((const Text *)option.payload)->length) {
            separator = (const Text *)option.payload;
        } else {
            fail("invalid tostr option");
        }
    }

    Text *text;
    if (fixed)
        text = fixed_digits(value, digits);
    else if (value.tag == REAL)
        text = (Text *)format_real(value, 1).payload;
    else {
        char decimal[32];
        int length = snprintf(decimal, sizeof(decimal), "%" PRId64, (int64_t)value.payload);
        text = (Text *)text_value(decimal, length).payload;
    }
    if (separator) {
        Text *grouped = group_decimal(text, separator);
        release_cell(text);
        text = grouped;
    }
    return (Value){(uintptr_t)text, TEXT};
}

typedef struct { uint32_t first, last; } CodeRange;
#include "runtime_width.h"

static int in_ranges(const CodeRange *ranges, size_t count, uint32_t code) {
    size_t start = 0;
    while (start < count) {
        size_t middle = start + (count - start) / 2;
        if (ranges[middle].last < code)
            start = middle + 1;
        else if (ranges[middle].first > code)
            count = middle;
        else
            return 1;
    }
    return 0;
}

static uint32_t decode_character(const Text *text, size_t *index);

static size_t display_width(const Text *text, int diagnostic) {
    size_t width = 0;
    for (size_t i = 0; i < text->length;) {
        uint32_t code = decode_character(text, &i);
        if (diagnostic && code == '\t')
            width += 4;
        else if (!in_ranges(width_zero, sizeof(width_zero) / sizeof(*width_zero), code))
            width += in_ranges(width_wide, sizeof(width_wide) / sizeof(*width_wide), code) ? 2 : 1;
    }
    return width;
}

LIG_ABI Value lig_native_options_pad(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    if (args->items[0].tag != TEXT)
        fail("pad expects text");
    const Text *text = (const Text *)args->items[0].payload;
    int right = 0;
    if (args->length != positional) {
        Value option = args->items[positional];
        if (args->length != positional + 1 || !key_is(entry_key(args, positional), "align") || option.tag != TEXT)
            fail("pad expects align: left or right");
        const Text *alignment = (const Text *)option.payload;
        right = key_is(alignment, "right");
        if (!right && !key_is(alignment, "left"))
            fail("pad expects align: left or right");
    }
    size_t requested = option_length(args->items[1]);
    size_t width = display_width(text, 0);
    if (requested <= width)
        return args->items[0];
    size_t padding = requested - width;
    if (padding > SIZE_MAX - text->length)
        fail("result too large");
    Text *result = new_text(text->length + padding);
    memset(result->bytes + (right ? 0 : text->length), ' ', padding);
    memcpy(result->bytes + (right ? padding : 0), text->bytes, text->length);
    return (Value){(uintptr_t)result, TEXT};
}

typedef struct {
    Value value;
    Value rank;
    const Text *key;
    size_t index;
} Ranked;

static int compare_ranked(const void *left, const void *right) {
    const Ranked *a = left, *b = right;
    int order = lig_native_compare(a->rank, b->rank, 1);
    return order ? order : (a->index > b->index) - (a->index < b->index);
}

static void free_vector(Vector *vector) {
    release_cell(vector->keys);
    release_cell(vector->items);
    release_cell(vector);
}

static Value rank_values(const Vector *args, size_t positional, const Class *caller, int select) {
    Value key_function = {0, 0};
    if (args->length != positional) {
        key_function = args->items[positional];
        if (args->length != positional + 1 || !key_is(entry_key(args, positional), "key") ||
            !matches_parameter(CALLABLE, key_function))
            fail("expected a function passed as a named key argument");
    }
    Value target = args->items[0];
    Vector *snapshot;
    if (target.tag == VECTOR) {
        const Vector *source = (const Vector *)target.payload;
        snapshot = copy_vector(source, 0, source->length, 0);
    } else if (target.tag == TEXT) {
        snapshot = (Vector *)lig_native_text_snapshot((const Text *)target.payload).payload;
    } else {
        fail("expected vec or str");
    }
    size_t count = snapshot->length;
    if (select && !count)
        fail("cannot select from an empty sequence");
    Ranked *ranking = new_cell(count ? count : 1, sizeof(*ranking), 0, SCANNED);
    uint64_t kind = 0;
    for (size_t i = 0; i < count; ++i) {
        Value value = snapshot->items[i];
        Value rank = value;
        if (key_function.tag) {
            Vector single = {1, &value, NULL, 1};
            rank = call_value(key_function, &single, 1, caller);
        }
        uint64_t current = is_number(rank) ? INTEGER : rank.tag;
        if ((current != INTEGER && current != TEXT) || (i && current != kind))
            fail("ordering keys must be all num or all str");
        kind = current;
        ranking[i] = (Ranked){value, rank, entry_key(snapshot, i), i};
    }
    free_vector(snapshot);

    Value result;
    if (select) {
        size_t best = 0;
        for (size_t i = 1; i < count; ++i) {
            int order = lig_native_compare(ranking[i].rank, ranking[best].rank, 1);
            if ((select < 0 && order < 0) || (select > 0 && order > 0))
                best = i;
        }
        result = ranking[best].value;
    } else {
        qsort(ranking, count, sizeof(*ranking), compare_ranked);
        Vector *sorted = new_vector(count);
        for (size_t i = 0; i < count; ++i)
            push_entry(sorted, ranking[i].key, ranking[i].value);
        if (target.tag == TEXT) {
            Text *empty = new_text(0);
            result = lig_native_join(sorted, empty);
            release_cell(empty);
            free_vector(sorted);
        } else {
            result = vector_value(sorted);
        }
    }
    release_cell(ranking);
    return result;
}

LIG_ABI Value lig_native_options_sort(const Vector *args, size_t positional, const Class *caller) {
    return rank_values(args, positional, caller, 0);
}

LIG_ABI Value lig_native_options_min(const Vector *args, size_t positional, const Class *caller) {
    return rank_values(args, positional, caller, -1);
}

LIG_ABI Value lig_native_options_max(const Vector *args, size_t positional, const Class *caller) {
    return rank_values(args, positional, caller, 1);
}

static void reject_options(const Vector *args, size_t positional) {
    if (args->length != positional)
        fail("unexpected named argument");
}

static const Text *as_text(Value value) {
    if (value.tag != TEXT)
        fail("expected str");
    return (const Text *)value.payload;
}

static const Vector *as_vector(Value value) {
    if (value.tag != VECTOR)
        fail("expected vec");
    return (const Vector *)value.payload;
}

typedef struct {
    unsigned char *bytes;
    size_t length;
    size_t capacity;
} TextBuffer;

static void buffer_append(TextBuffer *out, const void *bytes, size_t length) {
    if (length > SIZE_MAX - out->length)
        fail("result too large");
    size_t needed = out->length + length;
    if (needed > out->capacity) {
        size_t capacity = out->capacity <= SIZE_MAX / 2 ? out->capacity * 2 : SIZE_MAX;
        if (capacity < needed)
            capacity = needed;
        unsigned char *grown = realloc(out->bytes, capacity);
        if (!grown)
            fail("memory allocation failed");
        out->bytes = grown;
        out->capacity = capacity;
    }
    if (length)
        memcpy(out->bytes + out->length, bytes, length);
    out->length = needed;
}

static Value buffer_text(TextBuffer *out) {
    Value text = out->length ? text_value(out->bytes, out->length) : text_value("", 0);
    free(out->bytes);
    return text;
}

static uint32_t decode_character(const Text *text, size_t *index) {
    uint32_t code = text->bytes[(*index)++];
    if (code < 0x80)
        return code;
    size_t extra = code < 0xe0 ? 1 : code < 0xf0 ? 2 : 3;
    code &= (1u << (6 - extra)) - 1;
    for (size_t i = 0; i < extra; ++i)
        code = (code << 6) | (text->bytes[(*index)++] & 0x3f);
    return code;
}

typedef struct DisplayStack {
    const Vector *vector;
    const struct DisplayStack *previous;
} DisplayStack;

static int is_active(const DisplayStack *stack, const Vector *vector) {
    for (; stack; stack = stack->previous)
        if (stack->vector == vector)
            return 1;
    return 0;
}

static int convertible(Value value, const DisplayStack *stack) {
    if (matches_parameter(CALLABLE, value))
        return 0;
    if (value.tag != VECTOR)
        return 1;
    const Vector *vector = (const Vector *)value.payload;
    if (is_active(stack, vector))
        return 1;
    DisplayStack frame = {vector, stack};
    for (size_t i = 0; i < vector->length; ++i)
        if (!convertible(vector->items[i], &frame))
            return 0;
    return 1;
}

static void append_quoted(TextBuffer *out, const Text *text);

static void render_value(TextBuffer *out, Value value, const DisplayStack *stack, int quoted) {
    if (value.tag == VECTOR) {
        const Vector *vector = (const Vector *)value.payload;
        if (is_active(stack, vector)) {
            buffer_append(out, "[…]", sizeof("[…]") - 1);
            return;
        }
        DisplayStack frame = {vector, stack};
        buffer_append(out, "[", 1);
        for (size_t i = 0; i < vector->length; ++i) {
            if (i)
                buffer_append(out, ", ", 2);
            const Text *key = entry_key(vector, i);
            if (key) {
                append_quoted(out, key);
                buffer_append(out, ": ", 2);
            }
            render_value(out, vector->items[i], &frame, 1);
        }
        buffer_append(out, "]", 1);
    } else if (value.tag == TEXT) {
        const Text *text = as_text(value);
        if (quoted)
            append_quoted(out, text);
        else
            buffer_append(out, text->bytes, text->length);
    } else if (value.tag == INTEGER) {
        char decimal[32];
        int length = snprintf(decimal, sizeof(decimal), "%" PRId64, (int64_t)value.payload);
        buffer_append(out, decimal, length);
    } else if (value.tag == LIG_BOOL) {
        const char *word = value.payload ? "true" : "false";
        buffer_append(out, word, strlen(word));
    } else if (value.tag) {
        Value formatted = value.tag == REAL ? format_real(value, 0) : reference_text(value);
        Text *text = (Text *)formatted.payload;
        buffer_append(out, text->bytes, text->length);
        release_cell(text);
    }
}

static Value display_value(Value value, int convert) {
    if (convert && !convertible(value, NULL))
        fail("cannot convert a function to str");
    if (value.tag == TEXT)
        return value;
    TextBuffer out = {0};
    render_value(&out, value, NULL, 0);
    return buffer_text(&out);
}

static Value write_display(const Vector *args, size_t positional, FILE *stream, int newline) {
    reject_options(args, positional);
    Value value = display_value(args->items[0], 0);
    const Text *text = as_text(value);
    if (fwrite(text->bytes, 1, text->length, stream) != text->length ||
        (newline && fputc('\n', stream) == EOF) || fflush(stream) == EOF)
        fail("could not write output");
    if (args->items[0].tag != TEXT)
        release_cell((Text *)value.payload);
    return (Value){0, 0};
}

LIG_ABI Value lig_native_options_print(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    return write_display(args, positional, stdout, 1);
}

LIG_ABI Value lig_native_options_put(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    return write_display(args, positional, stdout, 0);
}

LIG_ABI Value lig_native_options_warn(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    return write_display(args, positional, stderr, 1);
}

LIG_ABI Value lig_native_options_cantostr(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return (Value){convertible(args->items[0], NULL), LIG_BOOL};
}

LIG_ABI Value lig_native_options_input(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    if (positional > 1)
        fail("invalid arguments to input");
    if (positional) {
        as_text(args->items[0]);
        write_display(args, positional, stdout, 0);
    }
    TextBuffer line = {0};
    int next;
    while ((next = fgetc(stdin)) != EOF && next != '\n') {
        unsigned char byte = next;
        buffer_append(&line, &byte, 1);
    }
    if (ferror(stdin)) {
        int error = errno;
        free(line.bytes);
        return io_error(error ? error : EIO);
    }
    if (next == EOF && !line.length) {
        free(line.bytes);
        return io_result(0, text_value("end of input", sizeof("end of input") - 1));
    }
    if (next == '\n' && line.length && line.bytes[line.length - 1] == '\r')
        --line.length;
    if (!valid_utf8(line.bytes, line.length)) {
        free(line.bytes);
        return io_error(EILSEQ);
    }
    return io_result(1, buffer_text(&line));
}

LIG_ABI Value lig_native_options_veckeys(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Vector *source = as_vector(args->items[0]);
    Vector *result = new_vector(0);
    for (size_t i = 0; i < source->length; ++i) {
        const Text *key = entry_key(source, i);
        if (key)
            push_entry(result, NULL, (Value){(uintptr_t)key, TEXT});
    }
    return vector_value(result);
}

LIG_ABI Value lig_native_options_haskey(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Vector *source = as_vector(args->items[0]);
    return (Value){find_key(source, as_text(args->items[1])) != source->length, LIG_BOOL};
}

LIG_ABI Value lig_native_options_find(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Text *text = as_text(args->items[0]), *needle = as_text(args->items[1]);
    const unsigned char *match = find_bytes(text->bytes, text->length, needle->bytes, needle->length);
    if (!match)
        fail("text not found");
    uint64_t index = 0;
    for (const unsigned char *p = text->bytes; p < match; ++p)
        if ((*p & 0xc0) != 0x80)
            ++index;
    return (Value){index, INTEGER};
}

LIG_ABI Value lig_native_options_replace(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Text *text = as_text(args->items[0]), *from = as_text(args->items[1]), *to = as_text(args->items[2]);
    if (!from->length)
        fail("invalid arguments to replace");
    TextBuffer out = {0};
    const unsigned char *cursor = text->bytes, *end = cursor + text->length, *match;
    while ((match = find_bytes(cursor, end - cursor, from->bytes, from->length))) {
        buffer_append(&out, cursor, match - cursor);
        buffer_append(&out, to->bytes, to->length);
        cursor = match + from->length;
    }
    buffer_append(&out, cursor, end - cursor);
    return buffer_text(&out);
}

LIG_ABI Value lig_native_options_set(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    Value target = args->items[0], index = args->items[1], item = args->items[2];
    if (target.tag == VECTOR) {
        const Vector *source = as_vector(target);
        size_t slot = entry_index(source, index);
        if (slot == source->length)
            fail("unknown key");
        Vector *copy = copy_vector(source, 0, source->length, 0);
        copy->items[slot] = item;
        return vector_value(copy);
    }
    const Text *text = as_text(target), *replacement = as_text(item);
    size_t length = 0, replacement_end = 0;
    if (index.tag != INTEGER || !replacement->length)
        fail("invalid arguments to set");
    decode_character(replacement, &replacement_end);
    if (replacement_end != replacement->length)
        fail("invalid arguments to set");
    for (size_t i = 0; i < text->length; ++length)
        decode_character(text, &i);
    int64_t location = (int64_t)index.payload;
    if (location < 0)
        location += (int64_t)length;
    if (location < 0 || (uint64_t)location >= length)
        fail("index out of range");
    size_t start = 0;
    for (int64_t i = 0; i < location; ++i)
        decode_character(text, &start);
    size_t end = start;
    decode_character(text, &end);
    TextBuffer out = {0};
    buffer_append(&out, text->bytes, start);
    buffer_append(&out, replacement->bytes, replacement->length);
    buffer_append(&out, text->bytes + end, text->length - end);
    return buffer_text(&out);
}

LIG_ABI Value lig_native_options_reverse(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    if (args->items[0].tag == VECTOR) {
        const Vector *source = as_vector(args->items[0]);
        Vector *result = new_vector(source->length);
        for (size_t i = source->length; i != 0; --i)
            push_entry(result, entry_key(source, i - 1), source->items[i - 1]);
        return vector_value(result);
    }
    const Text *text = as_text(args->items[0]);
    Text *result = new_text(text->length);
    size_t position = text->length;
    for (size_t i = 0; i < text->length;) {
        size_t start = i;
        decode_character(text, &i);
        position -= i - start;
        memcpy(result->bytes + position, text->bytes + start, i - start);
    }
    return (Value){(uintptr_t)result, TEXT};
}

LIG_ABI Value lig_native_options_sum(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Vector *source = as_vector(args->items[0]);
    Value result = {0, INTEGER};
    for (size_t i = 0; i < source->length; ++i) {
        if (!is_number(source->items[i]))
            fail("sum expects numbers");
        result = lig_native_arithmetic(result, source->items[i], '+');
    }
    return result;
}

typedef struct {
    uint32_t first, last, stride;
    int32_t difference;
} CaseRange;

typedef struct {
    uint32_t source, mapped[3];
} CaseExpansion;

#include "runtime_unicode.h"

#define ARRAY_LENGTH(a) (sizeof(a) / sizeof(*(a)))

static void append_character(TextBuffer *out, uint32_t code) {
    unsigned char bytes[4];
    size_t count;
    if (code < 0x80) {
        bytes[0] = code;
        count = 1;
    } else {
        count = code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
        for (size_t i = count - 1; i != 0; --i) {
            bytes[i] = 0x80 | (code & 0x3f);
            code >>= 6;
        }
        static const unsigned char lead[] = {0, 0, 0xc0, 0xe0, 0xf0};
        bytes[0] = lead[count] | code;
    }
    buffer_append(out, bytes, count);
}

static void append_quoted(TextBuffer *out, const Text *text) {
    buffer_append(out, "\"", 1);
    for (size_t i = 0; i < text->length;) {
        size_t start = i;
        uint32_t code = decode_character(text, &i);
        const char *escape = NULL;
        switch (code) {
        case 0: escape = "\\0"; break;
        case '\t': escape = "\\t"; break;
        case '\r': escape = "\\r"; break;
        case '\n': escape = "\\n"; break;
        case '"': escape = "\\\""; break;
        case '\\': escape = "\\\\"; break;
        }
        if (escape)
            buffer_append(out, escape, 2);
        else if (in_ranges(debug_escape, ARRAY_LENGTH(debug_escape), code)) {
            char encoded[16];
            int length = snprintf(encoded, sizeof(encoded), "\\u{%" PRIx32 "}", code);
            buffer_append(out, encoded, length);
        } else {
            buffer_append(out, text->bytes + start, i - start);
        }
    }
    buffer_append(out, "\"", 1);
}

static int has_cased_after(const Text *text, size_t index) {
    while (index < text->length) {
        uint32_t code = decode_character(text, &index);
        if (!in_ranges(case_ignorable, ARRAY_LENGTH(case_ignorable), code))
            return in_ranges(effective_cased, ARRAY_LENGTH(effective_cased), code);
    }
    return 0;
}

static void convert_character(TextBuffer *out, uint32_t code, int upper) {
    const CaseRange *ranges = upper ? upper_ranges : lower_ranges;
    size_t high = upper ? ARRAY_LENGTH(upper_ranges) : ARRAY_LENGTH(lower_ranges);
    size_t low = 0;
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        CaseRange range = ranges[middle];
        if (code < range.first)
            high = middle;
        else if (code > range.last)
            low = middle + 1;
        else {
            if ((code - range.first) % range.stride == 0) {
                append_character(out, (uint32_t)((int32_t)code + range.difference));
                return;
            }
            break;
        }
    }
    const CaseExpansion *expansions = upper ? upper_expansions : lower_expansions;
    size_t count = upper ? ARRAY_LENGTH(upper_expansions) : ARRAY_LENGTH(lower_expansions);
    for (size_t i = 0; i < count; ++i)
        if (expansions[i].source == code) {
            for (size_t j = 0; j < ARRAY_LENGTH(expansions[i].mapped) && expansions[i].mapped[j]; ++j)
                append_character(out, expansions[i].mapped[j]);
            return;
        }
    append_character(out, code);
}

static Value change_case(const Text *text, int upper) {
    TextBuffer out = {0};
    int previous_cased = 0;
    for (size_t i = 0; i < text->length;) {
        uint32_t code = decode_character(text, &i);
        if (!upper && code == 0x03a3 && previous_cased && !has_cased_after(text, i))
            append_character(&out, 0x03c2);
        else
            convert_character(&out, code, upper);
        if (!in_ranges(case_ignorable, ARRAY_LENGTH(case_ignorable), code))
            previous_cased = in_ranges(effective_cased, ARRAY_LENGTH(effective_cased), code);
    }
    return buffer_text(&out);
}

LIG_ABI Value lig_native_options_upper(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return change_case(as_text(args->items[0]), 1);
}

LIG_ABI Value lig_native_options_lower(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return change_case(as_text(args->items[0]), 0);
}

LIG_ABI Value lig_native_options_trim(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Text *text = as_text(args->items[0]);
    static const CodeRange whitespace[] = {
        {0x09, 0x0d}, {0x20, 0x20}, {0x85, 0x85}, {0xa0, 0xa0}, {0x1680, 0x1680},
        {0x2000, 0x200a}, {0x2028, 0x2029}, {0x202f, 0x202f}, {0x205f, 0x205f}, {0x3000, 0x3000}
    };
    size_t first = text->length, last = text->length;
    for (size_t i = 0; i < text->length;) {
        size_t start = i;
        uint32_t code = decode_character(text, &i);
        if (!in_ranges(whitespace, ARRAY_LENGTH(whitespace), code)) {
            if (first == text->length)
                first = start;
            last = i;
        }
    }
    return text_value(text->bytes + first, last - first);
}

static uint64_t random_state[4];
static int random_initialized;

static void seed_random(uint64_t seed) {
    for (size_t i = 0; i < ARRAY_LENGTH(random_state); ++i) {
        seed += UINT64_C(0x9e3779b97f4a7c15);
        uint64_t mix = (seed ^ (seed >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
        mix = (mix ^ (mix >> 27)) * UINT64_C(0x94d049bb133111eb);
        random_state[i] = mix ^ (mix >> 31);
    }
    random_initialized = 1;
}

static uint64_t rotate_left(uint64_t value, unsigned shift) {
    return (value << shift) | (value >> (64 - shift));
}

static uint64_t process_id(void) {
#ifdef _WIN32
    return (uint64_t)_getpid();
#else
    return (uint64_t)getpid();
#endif
}

static uint64_t draw_random(void) {
    if (!random_initialized) {
        struct timespec now = {0, 0};
        timespec_get(&now, TIME_UTC);
        seed_random(((uint64_t)now.tv_sec * UINT64_C(1000000000) + now.tv_nsec) ^ process_id());
    }
    uint64_t result = rotate_left(random_state[1] * 5, 7) * 9;
    uint64_t shifted = random_state[1] << 17;
    random_state[2] ^= random_state[0];
    random_state[3] ^= random_state[1];
    random_state[1] ^= random_state[2];
    random_state[0] ^= random_state[3];
    random_state[2] ^= shifted;
    random_state[3] = rotate_left(random_state[3], 45);
    return result;
}

LIG_ABI Value lig_native_options_seed(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    if (args->items[0].tag != INTEGER)
        fail("seed expects an integer");
    seed_random(args->items[0].payload);
    return (Value){0, 0};
}

LIG_ABI Value lig_native_options_random(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return real_value((double)(draw_random() >> 11) * 0x1p-53);
}

LIG_ABI Value lig_native_options_randint(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    Value first = args->items[0], last = args->items[1];
    if (first.tag != INTEGER || last.tag != INTEGER || (int64_t)first.payload > (int64_t)last.payload)
        fail("invalid arguments to randint");
    uint64_t span = last.payload - first.payload + 1;
    if (!span)
        return (Value){draw_random(), INTEGER};
    uint64_t discarded = (0 - span) % span;
    uint64_t draw;
    do {
        draw = draw_random();
    } while (discarded && draw > UINT64_MAX - discarded);
    return (Value){first.payload + draw % span, INTEGER};
}

LIG_ABI Value lig_native_options_exp(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return real_value(exp(as_real(args->items[0])));
}

LIG_ABI Value lig_native_options_log(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    double value = as_real(args->items[0]);
    if (value <= 0)
        fail("log requires a positive number");
    return real_value(log(value));
}

static Value dot_product(const Vector *left, const Vector *right) {
    if (left->length != right->length)
        fail("vector dimension mismatch");
    double result = 0;
    for (size_t i = 0; i < left->length; ++i)
        result += as_real(left->items[i]) * as_real(right->items[i]);
    return real_value(result);
}

LIG_ABI Value lig_native_options_dot(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return dot_product(as_vector(args->items[0]), as_vector(args->items[1]));
}

LIG_ABI Value lig_native_options_matvec(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Vector *matrix = as_vector(args->items[0]), *input = as_vector(args->items[1]);
    for (size_t i = 0; i < input->length; ++i)
        if (!is_number(input->items[i]))
            fail("matvec requires numeric values");
    Vector *result = new_vector(matrix->length);
    for (size_t i = 0; i < matrix->length; ++i)
        push_entry(result, NULL, dot_product(as_vector(matrix->items[i]), input));
    return vector_value(result);
}

LIG_ABI Value lig_native_options_lig_compiler_scalar(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    Value scalar = args->items[0];
    if (scalar.tag != INTEGER || scalar.payload > 0x10ffff ||
        (scalar.payload >= 0xd800 && scalar.payload <= 0xdfff))
        fail("invalid Unicode scalar");
    TextBuffer text = {0};
    append_character(&text, (uint32_t)scalar.payload);
    return buffer_text(&text);
}

LIG_ABI Value lig_native_options_lig_compiler_path(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    const Text *path = as_text(args->items[0]);
    if (memchr(path->bytes, 0, path->length))
        return io_error(EINVAL);
    char *canonical = canonical_path(path);
    if (!canonical)
        return io_error(errno);
    size_t length = strlen(canonical);
    if (!valid_utf8((const unsigned char *)canonical, length)) {
        free(canonical);
        return io_error(EILSEQ);
    }
    Value value = text_value(canonical, length);
    free(canonical);
    return io_result(1, value);
}

/* The compiler reads sources with their BOM so that it can reject them. */
LIG_ABI Value lig_native_options_lig_compiler_source(const Vector *args, size_t positional, const Class *caller) {
    (void)caller;
    reject_options(args, positional);
    return read_text_file(as_text(args->items[0]), 0, 1);
}

LIG_ABI int lig_native_main(int argc, char **argv);

#ifdef _WIN32
int wmain(int argc, wchar_t **wide_argv) {
    heap_start(__builtin_frame_address(0));
    SetConsoleCP(CP_UTF8);
    SetConsoleOutputCP(CP_UTF8);
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    _setmode(_fileno(stderr), _O_BINARY);
    char **argv = allocate((size_t)argc + 1, sizeof(char *), 0);
    for (int i = 0; i < argc; ++i) {
        argv[i] = utf8_string(wide_argv[i]);
        if (!argv[i])
            fail("argument is not valid UTF-8");
    }
    argv[argc] = NULL;
    int status = lig_native_main(argc, argv);
    for (int i = 0; i < argc; ++i)
        free(argv[i]);
    free(argv);
    return status;
}
#else
int main(int argc, char **argv) {
    heap_start(__builtin_frame_address(0));
    return lig_native_main(argc, argv);
}
#endif
