// この階層の DLL に共通の部分。LIG は calldll で、文字列を1つ渡し、1つ受け取る。
// 渡す文字列は、項目をタブで区切り、項目の中のタブや改行は %09 のように書く。
#pragma once
#ifndef UNICODE
#define UNICODE
#endif
#define NOMINMAX
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <algorithm>
#include <string>
#include <vector>

#define EXPORT extern "C" __declspec(dllexport) const char *

inline std::wstring wide(const std::string &text) {
    int size = MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), nullptr, 0);
    std::wstring result(size, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), result.data(), size);
    return result;
}

inline std::string utf8(const std::wstring &text) {
    int size = WideCharToMultiByte(CP_UTF8, 0, text.data(), int(text.size()), nullptr, 0, nullptr, nullptr);
    std::string result(size, '\0');
    WideCharToMultiByte(CP_UTF8, 0, text.data(), int(text.size()), result.data(), size, nullptr, nullptr);
    return result;
}

inline std::string encode(const std::string &text) {
    std::string result;
    for (char c : text) {
        if (c == '%') result += "%25";
        else if (c == '\t') result += "%09";
        else if (c == '\r') result += "%0D";
        else if (c == '\n') result += "%0A";
        else result += c;
    }
    return result;
}

inline std::string decode(const std::string &text) {
    std::string result;
    for (size_t i = 0; i < text.size(); ++i) {
        std::string code = text.substr(i, text[i] == '%' ? 3 : 1);
        if (code == "%25") result += '%';
        else if (code == "%09") result += '\t';
        else if (code == "%0D") result += '\r';
        else if (code == "%0A") result += '\n';
        else { result += text[i]; continue; }
        i += 2;
    }
    return result;
}

inline std::vector<std::string> fields(const std::string &line) {
    std::vector<std::string> result;
    size_t start = 0;
    while (true) {
        size_t end = line.find('\t', start);
        result.push_back(decode(line.substr(start, end - start)));
        if (end == std::string::npos) return result;
        start = end + 1;
    }
}

inline std::string describe(HRESULT code) {
    wchar_t *text = nullptr;
    DWORD size = FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
        nullptr, DWORD(code), 0, reinterpret_cast<wchar_t *>(&text), 0, nullptr);
    std::wstring result(text ? text : L"", size);
    LocalFree(text);
    while (!result.empty() && result.back() <= L' ') result.pop_back();
    char number[16];
    wsprintfA(number, "0x%08lX", static_cast<unsigned long>(code));
    return result.empty() ? number : utf8(result) + " (" + number + ")";
}

inline const char *reply(std::string text) {
    // 次に呼ばれるまで残す。終わるときに片付けないように、解放しない。
    static std::string &answer = *new std::string;
    answer = std::move(text);
    return answer.c_str();
}

inline const char *reply_ok(const std::string &value = "") { return reply("ok\t" + encode(value)); }

inline const char *reply_fail(const std::string &reason) { return reply("fail\t" + encode(reason)); }

inline const char *reply_fail(DWORD error) { return reply_fail(describe(HRESULT_FROM_WIN32(error))); }

// この DLL があるフォルダ。最後に区切りが付く。
inline std::wstring own_folder() {
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
        reinterpret_cast<const wchar_t *>(&own_folder), &self);
    std::wstring path(32768, L'\0');
    path.resize(GetModuleFileNameW(self, path.data(), DWORD(path.size())));
    return path.substr(0, path.find_last_of(L'\\') + 1);
}
