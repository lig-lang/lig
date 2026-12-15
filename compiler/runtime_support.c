#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { INTEGER = 1, BOOLEAN = 2, TEXT = 3, VECTOR = 4, IO_RESULT = 6 };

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
    Value items[];
} Vector;

typedef struct {
    Value ok;
    Value data;
} IoResult;

static _Noreturn void fail(const char *reason) {
    fprintf(stderr, "Error: %s\n", reason);
    exit(1);
}

static void *allocate(size_t count, size_t unit, size_t overhead) {
    if (count > (SIZE_MAX - overhead) / unit)
        fail("memory allocation failed");
    void *memory = malloc(overhead + count * unit);
    if (!memory)
        fail("memory allocation failed");
    return memory;
}

static Text *new_text(size_t length) {
    Text *text = allocate(length, 1, sizeof(Text) + 1);
    text->length = length;
    text->bytes[length] = 0;
    return text;
}

static Value text_value(const void *bytes, size_t length) {
    Text *text = new_text(length);
    memcpy(text->bytes, bytes, length);
    return (Value){(uintptr_t)text, TEXT};
}

static int equals(const Text *text, const char *literal) {
    size_t length = strlen(literal);
    return text->length == length && memcmp(text->bytes, literal, length) == 0;
}

static Value io_result(int ok, Value data) {
    IoResult *result = allocate(1, sizeof(*result), 0);
    result->ok = (Value){ok, BOOLEAN};
    result->data = data;
    return (Value){(uintptr_t)result, IO_RESULT};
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

Value lig_native_readfile(const Text *path) {
    if (memchr(path->bytes, 0, path->length))
        return io_error(EINVAL);
    FILE *file = fopen((const char *)path->bytes, "rb");
    if (!file)
        return io_error(errno);
    size_t capacity = 4096;
    size_t length = 0;
    Text *text = new_text(capacity);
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
    size_t input = length >= 3 && memcmp(text->bytes, "\xef\xbb\xbf", 3) == 0 ? 3 : 0;
    size_t output = 0;
    while (input < length) {
        if (text->bytes[input] == '\r' && input + 1 < length && text->bytes[input + 1] == '\n')
            ++input;
        text->bytes[output++] = text->bytes[input++];
    }
    text->length = output;
    text->bytes[output] = 0;
    return io_result(1, (Value){(uintptr_t)text, TEXT});
}

Value lig_native_writefile(const Text *path, const Text *text) {
    if (memchr(path->bytes, 0, path->length))
        return io_error(EINVAL);
    FILE *file = fopen((const char *)path->bytes, "wb");
    if (!file)
        return io_error(errno);
    int error = fwrite(text->bytes, 1, text->length, file) == text->length ? 0 : errno;
    if (fclose(file) != 0 && !error)
        error = errno;
    return error ? io_error(error) : io_result(1, (Value){1, BOOLEAN});
}

Value lig_native_io_field(const IoResult *result, Value index) {
    if (index.tag == INTEGER) {
        int64_t offset = (int64_t)index.payload;
        if (offset == 0 || offset == -2)
            return result->ok;
        if (offset == 1 || offset == -1)
            return result->data;
        fail("index out of range");
    }
    if (index.tag != TEXT)
        fail("operand type mismatch");
    const Text *key = (const Text *)index.payload;
    if (equals(key, "ok"))
        return result->ok;
    if (equals(key, result->ok.payload ? "value" : "reason"))
        return result->data;
    fail("unknown key");
}

Value lig_native_split(const Text *text, const Text *separator) {
    if (!separator->length)
        fail("invalid arguments to split");
    const unsigned char *end = text->bytes + text->length;
    size_t count = 1;
    const unsigned char *part = text->bytes;
    const unsigned char *next;
    while ((next = memmem(part, end - part, separator->bytes, separator->length))) {
        ++count;
        part = next + separator->length;
    }

    Vector *result = allocate(count, sizeof(Value), sizeof(Vector));
    result->length = count;
    part = text->bytes;
    for (size_t i = 0; i + 1 < count; ++i) {
        next = memmem(part, end - part, separator->bytes, separator->length);
        result->items[i] = text_value(part, next - part);
        part = next + separator->length;
    }
    result->items[count - 1] = text_value(part, end - part);
    return (Value){(uintptr_t)result, VECTOR};
}

Value lig_native_join(const Vector *vector, const Text *separator) {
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

static int parse_decimal(const Text *text, uint64_t *value) {
    size_t i = 0;
    int negative = text->length && text->bytes[0] == '-';
    if (negative || (text->length && text->bytes[0] == '+'))
        ++i;
    if (i == text->length)
        return 0;
    uint64_t limit = (uint64_t)INT64_MAX + negative;
    uint64_t number = 0;
    for (; i < text->length; ++i) {
        unsigned char digit = text->bytes[i];
        if (digit < '0' || digit > '9')
            return 0;
        digit -= '0';
        if (number > (limit - digit) / 10)
            return 0;
        number = number * 10 + digit;
        if (i + 1 < text->length && text->bytes[i + 1] == '_') {
            ++i;
            if (i + 1 == text->length)
                return 0;
        }
    }
    *value = negative ? 0 - number : number;
    return 1;
}

Value lig_native_cantonum(const Text *text) {
    uint64_t value;
    return (Value){parse_decimal(text, &value), BOOLEAN};
}

Value lig_native_tonum(const Text *text) {
    uint64_t value;
    if (!parse_decimal(text, &value))
        fail("invalid number");
    return (Value){value, INTEGER};
}
