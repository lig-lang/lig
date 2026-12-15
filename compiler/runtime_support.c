#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { INTEGER = 1, BOOLEAN = 2, TEXT = 3, VECTOR = 4 };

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

_Static_assert(sizeof(Value) == 16, "assembly value layout");
_Static_assert(offsetof(Vector, items) == 8, "assembly vector layout");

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

static Vector *new_vector(size_t capacity) {
    Vector *vector = allocate(1, sizeof(*vector), 0);
    if (!capacity)
        capacity = 1;
    *vector = (Vector){0, allocate(capacity, sizeof(Value), 0), NULL, capacity};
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
        Value *items = allocate(capacity, sizeof(*items), 0);
        memcpy(items, vector->items, vector->length * sizeof(*items));
        free(vector->items);
        vector->items = items;
        if (vector->keys) {
            const Text **keys = allocate(capacity, sizeof(*keys), 0);
            memcpy(keys, vector->keys, vector->length * sizeof(*keys));
            free(vector->keys);
            vector->keys = keys;
        }
        vector->capacity = capacity;
    }
    if (key && !vector->keys) {
        vector->keys = allocate(vector->capacity, sizeof(*vector->keys), 0);
        for (size_t i = 0; i < vector->length; ++i)
            vector->keys[i] = NULL;
    }
    if (vector->keys)
        vector->keys[vector->length] = key;
    vector->items[vector->length++] = value;
}

Value lig_native_literal(size_t capacity) {
    return vector_value(new_vector(capacity));
}

void lig_native_literal_entry(Vector *vector, const Text *key, Value value) {
    if (key && find_key(vector, key) != vector->length)
        fail("duplicate key");
    push_entry(vector, key, value);
}

Value lig_native_vec_from_stack(const Value *items, size_t count) {
    Vector *vector = new_vector(count);
    for (size_t i = 0; i < count; ++i)
        push_entry(vector, NULL, items[count - 1 - i]);
    return vector_value(vector);
}

Value lig_native_vec_range(int64_t first, int64_t last) {
    if (first > last)
        return lig_native_literal(0);
    uint64_t span = (uint64_t)last - (uint64_t)first;
    if (span >= 10000000)
        fail("range is too large");
    Vector *vector = new_vector(span + 1);
    for (uint64_t i = 0; i <= span; ++i)
        push_entry(vector, NULL, (Value){(uint64_t)first + i, INTEGER});
    return vector_value(vector);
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

Value lig_native_vec_get(const Vector *vector, Value index) {
    size_t slot = entry_index(vector, index);
    if (slot == vector->length)
        fail("unknown key");
    return vector->items[slot];
}

void lig_native_vec_set(Vector *vector, Value index, Value value) {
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

Value lig_native_veccopy(const Vector *source) {
    return vector_value(copy_vector(source, 0, source->length, 0));
}

Value lig_native_vec_append(const Vector *source, Value item) {
    Vector *copy = copy_vector(source, 0, source->length, 1);
    push_entry(copy, NULL, item);
    return vector_value(copy);
}

Value lig_native_vec_slice(const Vector *source, int64_t first, int64_t last) {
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
    push_entry(result, (const Text *)text_value("ok", 2).payload, (Value){ok, BOOLEAN});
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

Value lig_native_args(size_t count, char **arguments) {
    Vector *result = new_vector(count);
    for (size_t i = 0; i < count; ++i) {
        size_t length = strlen(arguments[i]);
        if (!valid_utf8((const unsigned char *)arguments[i], length))
            fail("argument is not valid UTF-8");
        push_entry(result, NULL, text_value(arguments[i], length));
    }
    return vector_value(result);
}

Value lig_native_text_snapshot(const Text *text) {
    Vector *result = new_vector(0);
    for (size_t i = 0; i < text->length;) {
        unsigned char lead = text->bytes[i];
        size_t length = lead < 0x80 ? 1 : lead < 0xe0 ? 2 : lead < 0xf0 ? 3 : 4;
        push_entry(result, NULL, text_value(text->bytes + i, length));
        i += length;
    }
    return vector_value(result);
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

    Vector *result = new_vector(count);
    part = text->bytes;
    for (size_t i = 0; i + 1 < count; ++i) {
        next = memmem(part, end - part, separator->bytes, separator->length);
        push_entry(result, NULL, text_value(part, next - part));
        part = next + separator->length;
    }
    push_entry(result, NULL, text_value(part, end - part));
    return vector_value(result);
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
