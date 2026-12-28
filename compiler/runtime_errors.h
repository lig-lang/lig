/* Messages for runtime errors that describe names, operands and signatures.
 * Included by runtime_support.c. These functions run only after a program has failed,
 * so they may be slow. Keep their work out of the callers: the C runtime is built without optimization. */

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
