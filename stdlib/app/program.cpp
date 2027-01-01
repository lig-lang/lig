// program.lig から calldll で呼ばれ、ほかのプログラムを動かす DLL。
#include "common.h"
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <thread>

namespace {

// Windows のプログラムが引数を分ける規則に合わせて囲む。
std::wstring quoted(const std::wstring &text) {
    if (!text.empty() && text.find_first_of(L" \t\r\n\"") == std::wstring::npos) return text;
    std::wstring result = L"\"";
    size_t slashes = 0;
    for (wchar_t c : text) {
        // " の前と最後にある \ だけは、2つ書いて1つになる。
        if (c == L'"') result.append(slashes + 1, L'\\');
        slashes = c == L'\\' ? slashes + 1 : 0;
        result += c;
    }
    return result.append(slashes, L'\\') + L'"';
}

struct Program {
    HANDLE job = nullptr;       // 中から起動されたものもまとめて止める。LIG が途中で終わったときも、Windows が止める。
    HANDLE process = nullptr;
    std::thread watcher;        // 出力と終了を events に入れる。
    std::atomic<bool> stopped{false};
    std::mutex lock;
    std::condition_variable changed;
    std::deque<std::string> events;     // lock で守る。1文字目は種類。o は標準出力、e は標準エラーの1行、x は終了コード。
};

// 番号で引く。LIG のスレッドだけが使う。LIG が終わるときに片付けが動かないように、解放しない。
std::map<std::string, std::unique_ptr<Program>> &programs = *new std::map<std::string, std::unique_ptr<Program>>;

void notice(Program &program, const std::string &event) {
    std::lock_guard<std::mutex> guard(program.lock);
    program.events.push_back(event);
    program.changed.notify_all();
}

// 終わりまで読み、1行ずつ知らせる。
void read_lines(Program &program, HANDLE pipe, char kind) {
    std::string line;
    auto finish = [&] {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        std::replace(line.begin(), line.end(), '\0', ' ');
        // UTF-8 でない文字は、LIG に渡せる文字に置き換わる。
        notice(program, kind + utf8(wide(line)));
        line.clear();
    };
    char buffer[4096];
    DWORD size;
    while (ReadFile(pipe, buffer, sizeof buffer, &size, nullptr)) {
        for (DWORD i = 0; i < size; ++i) {
            if (buffer[i] == '\n') finish();
            else line += buffer[i];
        }
    }
    if (!line.empty()) finish();
    CloseHandle(pipe);
}

void watch(Program &program, HANDLE output, HANDLE error) {
    std::thread errors([&program, error] { read_lines(program, error, 'e'); });
    read_lines(program, output, 'o');
    errors.join();
    WaitForSingleObject(program.process, INFINITE);
    // 止めたときは、中から起動されたものがファイルを手放すまで待つ。
    JOBOBJECT_BASIC_ACCOUNTING_INFORMATION counts = {};
    while (program.stopped && QueryInformationJobObject(program.job, JobObjectBasicAccountingInformation, &counts, sizeof counts, nullptr)
        && counts.ActiveProcesses > 0) Sleep(10);
    DWORD code = 0;
    GetExitCodeProcess(program.process, &code);
    notice(program, "x" + std::to_string(code));
}

// 始められなければ、Windows の Error の番号を返す。
DWORD start(Program &program, const std::wstring &path, std::wstring command) {
    SECURITY_ATTRIBUTES shared = {sizeof shared, nullptr, TRUE};
    // 入力、出力、エラーの順。子に渡す側と、こちらに残す側。
    HANDLE given[3] = {}, kept[3] = {};
    HANDLE thread = nullptr;
    DWORD error = 0;
    auto check = [&](bool done) { if (!done) error = GetLastError(); return done; };

    given[0] = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &shared, OPEN_EXISTING, 0, nullptr);
    if (given[0] == INVALID_HANDLE_VALUE) { given[0] = nullptr; check(false); }
    for (int i = 1; i < 3 && !error; ++i)
        check(CreatePipe(&kept[i], &given[i], &shared, 0) && SetHandleInformation(kept[i], HANDLE_FLAG_INHERIT, 0));
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!error) check((program.job = CreateJobObjectW(nullptr, nullptr)) != nullptr);
    if (!error) check(SetInformationJobObject(program.job, JobObjectExtendedLimitInformation, &limits, sizeof limits));

    // ほかのプログラムのパイプまで渡すと、そちらの終わりが分からなくなる。
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &size);
    std::vector<char> memory(size);
    auto list = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(memory.data());
    if (!error && check(InitializeProcThreadAttributeList(list, 1, 0, &size))) {
        STARTUPINFOEXW options = {};
        options.StartupInfo.cb = sizeof options;
        options.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
        options.StartupInfo.hStdInput = given[0];
        options.StartupInfo.hStdOutput = given[1];
        options.StartupInfo.hStdError = given[2];
        options.lpAttributeList = list;
        PROCESS_INFORMATION process = {};
        // 動き出す前に job へ入れるため、止めた状態で作る。
        if (check(UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, given, sizeof given, nullptr, nullptr))
            && check(CreateProcessW(path.c_str(), command.data(), nullptr, nullptr, TRUE,
                CREATE_NO_WINDOW | CREATE_SUSPENDED | EXTENDED_STARTUPINFO_PRESENT, nullptr, nullptr, &options.StartupInfo, &process))) {
            program.process = process.hProcess;
            thread = process.hThread;
            if (!check(AssignProcessToJobObject(program.job, program.process))) TerminateProcess(program.process, 1);
        }
        DeleteProcThreadAttributeList(list);
    }
    for (HANDLE handle : given) if (handle) CloseHandle(handle);
    if (error) {
        for (HANDLE handle : kept) if (handle) CloseHandle(handle);
    } else {
        ResumeThread(thread);
        program.watcher = std::thread([&program, output = kept[1], errors = kept[2]] { watch(program, output, errors); });
    }
    if (thread) CloseHandle(thread);
    return error;
}

void close(Program &program) {
    if (program.watcher.joinable()) program.watcher.join();
    if (program.process) CloseHandle(program.process);
    if (program.job) CloseHandle(program.job);
}

}

// 名前からパスを求める。この DLL があるフォルダの隣、次に PATH などから探す。
EXPORT findprogram(const char *text) {
    std::wstring name = wide(fields(text)[0]);
    std::wstring folder = own_folder();
    std::wstring near_by = folder.substr(0, folder.find_last_of(L'\\', folder.size() - 2) + 1) + name + L".exe";
    if (GetFileAttributesW(near_by.c_str()) != INVALID_FILE_ATTRIBUTES) return reply_ok(utf8(near_by));
    std::wstring path(32768, L'\0');
    path.resize(SearchPathW(nullptr, name.c_str(), L".exe", DWORD(path.size()), path.data(), nullptr));
    return path.empty() ? reply_fail(ERROR_FILE_NOT_FOUND) : reply_ok(utf8(path));
}

// パス、引数…。始めると、ok と番号を返す。
EXPORT startprogram(const char *text) {
    static unsigned long long last = 0;
    std::vector<std::string> given = fields(text);
    std::wstring path = wide(given[0]);
    std::wstring command = quoted(path);
    for (size_t i = 1; i < given.size(); ++i) command += L' ' + quoted(wide(given[i]));
    auto program = std::make_unique<Program>();
    DWORD error = start(*program, path, command);
    if (error) {
        close(*program);
        return reply_fail(error);
    }
    std::string id = std::to_string(++last);
    programs[id] = std::move(program);
    return reply_ok(id);
}

// 番号、待つミリ秒。空なら、起きるまで待つ。たまっている出来事を返す。なければ空。x を返した後は、その番号は使えない。
EXPORT readprogram(const char *text) {
    std::vector<std::string> given = fields(text);
    auto found = programs.find(given[0]);
    if (found == programs.end()) return nullptr;
    Program &program = *found->second;
    std::string result;
    bool ended = false;
    {
        std::unique_lock<std::mutex> guard(program.lock);
        auto happened = [&] { return !program.events.empty(); };
        if (given[1].empty()) program.changed.wait(guard, happened);
        else program.changed.wait_for(guard, std::chrono::milliseconds(std::stoi(given[1])), happened);
        // 出力が多くても、ほかの仕事が長く待たされないようにする。
        for (int i = 0; i < 1000 && happened(); ++i) {
            ended = program.events.front()[0] == 'x';
            result += (result.empty() ? "" : "\t") + encode(program.events.front());
            program.events.pop_front();
        }
    }
    if (ended) {
        close(program);
        programs.erase(found);
    }
    return reply(result);
}

// 中から起動したものも含めて止める。終わりは readprogram から届く。もう終わっていれば、何もしない。
EXPORT stopprogram(const char *text) {
    auto found = programs.find(text);
    if (found != programs.end()) {
        found->second->stopped = true;
        TerminateJobObject(found->second->job, 1);
    }
    return reply("");
}
