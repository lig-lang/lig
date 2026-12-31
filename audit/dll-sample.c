/* DLL for audit/dll.py. */
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

static char answer[1 << 20];

EXPORT const char *greet(const char *text) {
    snprintf(answer, sizeof(answer), "こんにちは、%s", text);
    return answer;
}

EXPORT const char *count(const char *text) {
    static int calls;
    (void)text;
    snprintf(answer, sizeof(answer), "%d", ++calls);
    return answer;
}

EXPORT const char *echo(const char *text) { return text; }

EXPORT const char *nothing(const char *text) {
    (void)text;
    return NULL;
}

EXPORT const char *broken(const char *text) {
    (void)text;
    return "\x83\x81";
}
