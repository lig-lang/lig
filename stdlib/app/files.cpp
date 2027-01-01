// files.lig から calldll で呼ばれ、ファイルとフォルダを扱う DLL。
// どの関数も、成功すると ok と値、失敗すると fail と理由を返す。
#include "common.h"
#include <shellapi.h>
#include <shlwapi.h>

namespace {

// 長いパスは、\\?\ の印がないと開けない。
std::wstring full_path(const std::string &given) {
    std::wstring path(32768, L'\0');
    path.resize(std::min<size_t>(GetFullPathNameW(wide(given).c_str(), DWORD(path.size()), path.data(), nullptr), path.size()));
    if (path.size() > 240 && path.compare(0, 4, L"\\\\?\\") != 0)
        path = path.compare(0, 2, L"\\\\") == 0 ? L"\\\\?\\UNC" + path.substr(1) : L"\\\\?\\" + path;
    return path;
}

bool is_folder(const std::wstring &path) {
    DWORD kind = GetFileAttributesW(path.c_str());
    return kind != INVALID_FILE_ATTRIBUTES && (kind & FILE_ATTRIBUTE_DIRECTORY);
}

DWORD make_folder(const std::wstring &path) {
    if (is_folder(path) || CreateDirectoryW(path.c_str(), nullptr)) return 0;
    DWORD error = GetLastError();
    size_t end = path.find_last_of(L'\\');
    if (error != ERROR_PATH_NOT_FOUND || end == std::wstring::npos || end == 0) return error;
    error = make_folder(path.substr(0, end));
    if (error) return error;
    return CreateDirectoryW(path.c_str(), nullptr) ? 0 : GetLastError();
}

// 別のドライブへは、写してから元を消す。MoveFileEx に任せると、元を消せなくても成功になる。
DWORD move_to_other_drive(const std::wstring &from, const std::wstring &to) {
    DWORD kind = GetFileAttributesW(from.c_str());
    if (kind == INVALID_FILE_ATTRIBUTES || !CopyFileW(from.c_str(), to.c_str(), TRUE)) return GetLastError();
    // 読み取り専用のままでは消せない。
    if (kind & FILE_ATTRIBUTE_READONLY) SetFileAttributesW(from.c_str(), kind & ~DWORD(FILE_ATTRIBUTE_READONLY));
    if (DeleteFileW(from.c_str())) return 0;
    DWORD error = GetLastError();
    if (kind & FILE_ATTRIBUTE_READONLY) {
        SetFileAttributesW(from.c_str(), kind);
        SetFileAttributesW(to.c_str(), FILE_ATTRIBUTE_NORMAL);
    }
    DeleteFileW(to.c_str());
    return error;
}

}

// 値は、フォルダの数、フォルダの名前…、ファイルの名前…。隠しファイルは含めない。
EXPORT listfolder(const char *text) {
    std::wstring path = full_path(text);
    if (!path.empty() && path.back() != L'\\') path += L'\\';
    WIN32_FIND_DATAW entry;
    HANDLE search = FindFirstFileW((path + L"*").c_str(), &entry);
    std::vector<std::wstring> names[2];
    DWORD error = search == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    while (!error) {
        std::wstring name = entry.cFileName;
        if (name != L"." && name != L".." && !(entry.dwFileAttributes & FILE_ATTRIBUTE_HIDDEN))
            names[entry.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY ? 0 : 1].push_back(name);
        if (!FindNextFileW(search, &entry)) error = GetLastError();
    }
    if (search != INVALID_HANDLE_VALUE) FindClose(search);
    // 空のドライブの直下では、1つも見つからない。
    if (error != ERROR_NO_MORE_FILES && error != ERROR_FILE_NOT_FOUND) return reply_fail(error);
    std::string result = "ok\t" + std::to_string(names[0].size());
    for (auto &group : names) {
        // 「動画2」を「動画10」より前に並べる。
        std::sort(group.begin(), group.end(), [](const std::wstring &a, const std::wstring &b) { return StrCmpLogicalW(a.c_str(), b.c_str()) < 0; });
        for (const std::wstring &name : group) result += '\t' + encode(utf8(name));
    }
    return reply(result);
}

EXPORT makefolder(const char *text) {
    DWORD error = make_folder(full_path(fields(text)[0]));
    return error ? reply_fail(error) : reply_ok();
}

EXPORT showfolder(const char *text) {
    std::wstring path = full_path(fields(text)[0]);
    // ファイルを渡すと、そのファイルが実行されてしまう。
    if (!is_folder(path)) return reply_fail(ERROR_PATH_NOT_FOUND);
    HRESULT entered = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    INT_PTR result = reinterpret_cast<INT_PTR>(ShellExecuteW(nullptr, L"open", path.c_str(), nullptr, nullptr, SW_SHOWNORMAL));
    if (SUCCEEDED(entered)) CoUninitialize();
    return result > 32 ? reply_ok() : reply_fail(DWORD(result));
}

EXPORT filesize(const char *text) {
    std::wstring path = full_path(fields(text)[0]);
    WIN32_FILE_ATTRIBUTE_DATA data;
    if (!GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &data)) return reply_fail(GetLastError());
    if (data.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) return reply_fail(ERROR_FILE_NOT_FOUND);
    return reply_ok(std::to_string((static_cast<unsigned long long>(data.nFileSizeHigh) << 32) | data.nFileSizeLow));
}

// 移動先にファイルがあれば失敗する。失敗したとき、元のファイルは残る。
EXPORT movefile(const char *text) {
    std::vector<std::string> given = fields(text);
    std::wstring from = full_path(given[0]), to = full_path(given[1]);
    DWORD error = MoveFileExW(from.c_str(), to.c_str(), 0) ? 0 : GetLastError();
    if (error == ERROR_NOT_SAME_DEVICE) error = move_to_other_drive(from, to);
    return error ? reply_fail(error) : reply_ok();
}

EXPORT removefile(const char *text) {
    return DeleteFileW(full_path(fields(text)[0]).c_str()) ? reply_ok() : reply_fail(GetLastError());
}
