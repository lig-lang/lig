// window.lig から calldll で呼ばれ、WebView2 のウィンドウとダイアログを出す DLL。
// 画面のことは専用のスレッドで行う。LIG が計算している間も、ウィンドウは固まらない。
#include "common.h"
#include <dwmapi.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <functional>
#include <mutex>
#include "WebView2.h"

namespace {

const BYTE BACKGROUND = 32;     // 赤、緑、青とも同じ明るさ。page.html に合わせる。

struct Window {
    HWND frame = nullptr;
    ICoreWebView2Controller *controller = nullptr;
    ICoreWebView2 *page = nullptr;
    std::wstring title;
    std::wstring units;     // ページの準備ができたら渡す、最初の部品。
    int least_width = 0;
    int least_height = 0;
    bool ready = false;
};

enum class Opening { waiting, done, failed };

struct State {
    std::mutex lock;
    std::condition_variable changed;
    std::deque<std::string> events;     // ここから3つは lock で守る。
    Opening opening = Opening::waiting;
    std::string reason;
    Window window;          // 画面のスレッドだけが使う。
    HWND desk = nullptr;    // 画面のスレッドへ仕事を渡す、見えないウィンドウ。
};
// プログラムが終わるとき、画面のスレッドは先に止められている。後始末が動かないように、解放しない。
State &state = *new State;

// ---- LIG への知らせ ----

void notice(const std::string &event) {
    std::lock_guard<std::mutex> guard(state.lock);
    state.events.push_back(event);
    state.changed.notify_all();
}

void finish_opening(Opening result, const std::string &reason) {
    std::lock_guard<std::mutex> guard(state.lock);
    if (state.opening != Opening::waiting) return;
    state.opening = result;
    state.reason = reason;
    state.changed.notify_all();
}

void fail(const std::string &reason) {
    if (state.window.ready) notice("broken\t" + encode(reason));
    else finish_opening(Opening::failed, reason);
}

// ---- WebView2 ----

// WebView2 は、終わった仕事や操作を、この形の物を呼んで知らせる。
template <class Interface, class... Arguments>
struct Handler final : Interface {
    explicit Handler(std::function<void(Arguments...)> action) : action(std::move(action)) {}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **result) override {
        if (id != __uuidof(IUnknown) && id != __uuidof(Interface)) { *result = nullptr; return E_NOINTERFACE; }
        *result = static_cast<Interface *>(this);
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ++count; }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG left = --count;
        if (left == 0) delete this;
        return left;
    }
    HRESULT STDMETHODCALLTYPE Invoke(Arguments... arguments) override {
        action(arguments...);
        return S_OK;
    }
private:
    std::function<void(Arguments...)> action;
    std::atomic<ULONG> count{1};
};

// 画面の確認でページの中を見るときだけ使う。WebView2 が用意する環境変数は、管理者として動かすと無視される。
struct DebugOptions final : ICoreWebView2EnvironmentOptions {
    explicit DebugOptions(const std::wstring &port) : arguments(L"--remote-debugging-port=" + port) {}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **result) override {
        if (id != __uuidof(IUnknown) && id != __uuidof(ICoreWebView2EnvironmentOptions)) { *result = nullptr; return E_NOINTERFACE; }
        *result = static_cast<ICoreWebView2EnvironmentOptions *>(this);
        return S_OK;
    }
    // プログラムが終わるまで残す。
    ULONG STDMETHODCALLTYPE AddRef() override { return 1; }
    ULONG STDMETHODCALLTYPE Release() override { return 1; }
    HRESULT STDMETHODCALLTYPE get_AdditionalBrowserArguments(LPWSTR *value) override { return SHStrDupW(arguments.c_str(), value); }
    HRESULT STDMETHODCALLTYPE get_Language(LPWSTR *value) override { *value = nullptr; return S_OK; }
    HRESULT STDMETHODCALLTYPE get_TargetCompatibleBrowserVersion(LPWSTR *value) override { return SHStrDupW(L"86.0.616.0", value); }
    HRESULT STDMETHODCALLTYPE get_AllowSingleSignOnUsingOSPrimaryAccount(BOOL *allow) override { *allow = FALSE; return S_OK; }
    HRESULT STDMETHODCALLTYPE put_AdditionalBrowserArguments(LPCWSTR) override { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE put_Language(LPCWSTR) override { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE put_TargetCompatibleBrowserVersion(LPCWSTR) override { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE put_AllowSingleSignOnUsingOSPrimaryAccount(BOOL) override { return E_NOTIMPL; }
private:
    std::wstring arguments;
};

DebugOptions *debug_options() {
    wchar_t port[8];
    DWORD size = GetEnvironmentVariableW(L"LIG_WINDOW_DEBUG_PORT", port, 8);
    return size > 0 && size < 8 ? new DebugOptions(port) : nullptr;
}

// 渡した相手が持つので、こちらの分はすぐ手放す。
template <class Handler, class Action, class Call>
HRESULT with_handler(Action action, Call call) {
    Handler *handler = new Handler(action);
    HRESULT result = call(handler);
    handler->Release();
    return result;
}

std::wstring page_address() {
    std::wstring path = own_folder() + L"page.html";
    std::wstring result = path.compare(0, 2, L"\\\\") == 0 ? L"file:" : L"file:///";
    for (unsigned char c : utf8(path)) {
        if (c == '\\') result += L'/';
        else if (c == ':' || c == '.' || c == '-' || c == '_' || (c < 0x80 && isalnum(c))) result += wchar_t(c);
        else {
            wchar_t code[4];
            wsprintfW(code, L"%%%02X", c);
            result += code;
        }
    }
    return result;
}

void fit_page() {
    if (!state.window.controller) return;
    RECT area;
    GetClientRect(state.window.frame, &area);
    state.window.controller->put_Bounds(area);
}

void receive_message(ICoreWebView2WebMessageReceivedEventArgs *arguments) {
    LPWSTR text = nullptr;
    if (FAILED(arguments->TryGetWebMessageAsString(&text))) return;
    std::wstring message = text;
    CoTaskMemFree(text);
    Window &window = state.window;
    if (message != L"ready") { notice(utf8(message)); return; }
    if (window.ready) return;
    window.ready = true;
    window.page->PostWebMessageAsString(window.units.c_str());
    window.units.clear();
    SetWindowLongPtrW(window.frame, GWL_EXSTYLE, GetWindowLongPtrW(window.frame, GWL_EXSTYLE) & ~WS_EX_LAYERED);
    RedrawWindow(window.frame, nullptr, nullptr, RDW_ERASE | RDW_INVALIDATE | RDW_FRAME | RDW_ALLCHILDREN);
    SetForegroundWindow(window.frame);
    finish_opening(Opening::done, "");
}

HRESULT prepare_page() {
    Window &window = state.window;
    ICoreWebView2Controller2 *colors = nullptr;
    if (SUCCEEDED(window.controller->QueryInterface(__uuidof(ICoreWebView2Controller2), reinterpret_cast<void **>(&colors)))) {
        colors->put_DefaultBackgroundColor({255, BACKGROUND, BACKGROUND, BACKGROUND});
        colors->Release();
    }
    ICoreWebView2Settings *settings = nullptr;
    HRESULT result = window.page->get_Settings(&settings);
    if (FAILED(result)) return result;
    settings->put_IsStatusBarEnabled(FALSE);
    ICoreWebView2Settings3 *keys = nullptr;
    if (SUCCEEDED(settings->QueryInterface(__uuidof(ICoreWebView2Settings3), reinterpret_cast<void **>(&keys)))) {
        // F5 で読み直すと、部品が消える。
        keys->put_AreBrowserAcceleratorKeysEnabled(FALSE);
        keys->Release();
    }
    settings->Release();

    EventRegistrationToken token;
    using Message = Handler<ICoreWebView2WebMessageReceivedEventHandler, ICoreWebView2 *, ICoreWebView2WebMessageReceivedEventArgs *>;
    result = with_handler<Message>([](ICoreWebView2 *, ICoreWebView2WebMessageReceivedEventArgs *arguments) { receive_message(arguments); },
        [&](auto handler) { return window.page->add_WebMessageReceived(handler, &token); });
    if (FAILED(result)) return result;
    using Loaded = Handler<ICoreWebView2NavigationCompletedEventHandler, ICoreWebView2 *, ICoreWebView2NavigationCompletedEventArgs *>;
    result = with_handler<Loaded>([](ICoreWebView2 *, ICoreWebView2NavigationCompletedEventArgs *arguments) {
        BOOL loaded = FALSE;
        arguments->get_IsSuccess(&loaded);
        if (!loaded) fail("page.html を開けません。");
    }, [&](auto handler) { return window.page->add_NavigationCompleted(handler, &token); });
    if (FAILED(result)) return result;
    using Broken = Handler<ICoreWebView2ProcessFailedEventHandler, ICoreWebView2 *, ICoreWebView2ProcessFailedEventArgs *>;
    result = with_handler<Broken>([](ICoreWebView2 *, ICoreWebView2ProcessFailedEventArgs *arguments) {
        COREWEBVIEW2_PROCESS_FAILED_KIND kind;
        arguments->get_ProcessFailedKind(&kind);
        // ほかの種類は、WebView2 が自分で立て直す。
        if (kind == COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED || kind == COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED)
            fail("WebView2 が途中で終了しました。");
    }, [&](auto handler) { return window.page->add_ProcessFailed(handler, &token); });
    if (FAILED(result)) return result;
    fit_page();
    return window.page->Navigate(page_address().c_str());
}

void check(HRESULT result) {
    if (FAILED(result)) fail("WebView2 を起動できません。\n" + describe(result));
}

void start_page() {
    LPWSTR version = nullptr;
    HRESULT installed = GetAvailableCoreWebView2BrowserVersionString(nullptr, &version);
    CoTaskMemFree(version);
    if (installed == HRESULT_FROM_WIN32(ERROR_FILE_NOT_FOUND)) {
        fail("WebView2 ランタイムが入っていません。\nhttps://developer.microsoft.com/microsoft-edge/webview2/ から入れてください。");
        return;
    }
    wchar_t *local = nullptr;
    HRESULT found = SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr, &local);
    std::wstring data = local ? local : L"";
    CoTaskMemFree(local);
    if (FAILED(found)) { check(found); return; }
    data += L"\\LIG\\WebView2";

    HWND frame = state.window.frame;
    using Controller = Handler<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler, HRESULT, ICoreWebView2Controller *>;
    using Environment = Handler<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler, HRESULT, ICoreWebView2Environment *>;
    check(with_handler<Environment>([frame](HRESULT result, ICoreWebView2Environment *environment) {
        if (state.window.frame != frame) return;    // 待つ間に閉じた。
        if (FAILED(result)) { check(result); return; }
        check(with_handler<Controller>([frame](HRESULT result, ICoreWebView2Controller *controller) {
            if (FAILED(result)) { check(result); return; }
            if (state.window.frame != frame) { controller->Close(); return; }
            controller->AddRef();
            state.window.controller = controller;
            result = controller->get_CoreWebView2(&state.window.page);
            check(FAILED(result) ? result : prepare_page());
        }, [&](auto handler) { return environment->CreateCoreWebView2Controller(frame, handler); }));
    }, [&](auto handler) { return CreateCoreWebView2EnvironmentWithOptions(nullptr, data.c_str(), debug_options(), handler); }));
}

// ---- ウィンドウ ----

// 大きさは、拡大表示をしない画面での画素数で受け取る。画面より大きいと、端の部品を操作できない。
SIZE outer_size(HWND frame, int width, int height, const RECT &area) {
    UINT dpi = GetDpiForWindow(frame);
    RECT size = {0, 0, MulDiv(width, dpi, 96), MulDiv(height, dpi, 96)};
    AdjustWindowRectExForDpi(&size, WS_OVERLAPPEDWINDOW, FALSE, 0, dpi);
    return {std::min(size.right - size.left, area.right - area.left), std::min(size.bottom - size.top, area.bottom - area.top)};
}

RECT work_area(HWND frame) {
    MONITORINFO monitor = {};
    monitor.cbSize = sizeof monitor;
    GetMonitorInfoW(MonitorFromWindow(frame, MONITOR_DEFAULTTONEAREST), &monitor);
    return monitor.rcWork;
}

LRESULT CALLBACK frame_message(HWND frame, UINT message, WPARAM first, LPARAM second) {
    Window &window = state.window;
    switch (message) {
    case WM_CLOSE:
        // 閉じてよいかは LIG が決める。
        notice("close");
        return 0;
    case WM_SIZE:
        if (first != SIZE_MINIMIZED) fit_page();
        return 0;
    case WM_MOVE:
        if (window.controller) window.controller->NotifyParentWindowPositionChanged();
        return 0;
    case WM_SETFOCUS:
        if (window.controller) window.controller->MoveFocus(COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);
        return 0;
    case WM_GETMINMAXINFO: {
        SIZE least = outer_size(frame, window.least_width, window.least_height, work_area(frame));
        reinterpret_cast<MINMAXINFO *>(second)->ptMinTrackSize = {least.cx, least.cy};
        return 0;
    }
    case WM_DPICHANGED: {
        const RECT *place = reinterpret_cast<const RECT *>(second);
        SetWindowPos(frame, nullptr, place->left, place->top, place->right - place->left, place->bottom - place->top,
            SWP_NOZORDER | SWP_NOACTIVATE);
        return 0;
    }
    }
    return DefWindowProcW(frame, message, first, second);
}

void open_frame(const std::vector<std::string> &options, const std::string &units) {
    static const ATOM frame_kind = [] {
        WNDCLASSW kind = {};
        kind.lpfnWndProc = frame_message;
        kind.hInstance = GetModuleHandleW(nullptr);
        kind.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        kind.hIcon = LoadIconW(nullptr, IDI_APPLICATION);
        kind.hbrBackground = CreateSolidBrush(RGB(BACKGROUND, BACKGROUND, BACKGROUND));
        kind.lpszClassName = L"LigWindow";
        return RegisterClassW(&kind);
    }();
    Window &window = state.window;
    window.title = wide(options[0]);
    window.units = wide(units);
    HWND frame = CreateWindowExW(WS_EX_LAYERED, MAKEINTATOM(frame_kind), window.title.c_str(), WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
        CW_USEDEFAULT, CW_USEDEFAULT, CW_USEDEFAULT, CW_USEDEFAULT, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!frame) { check(HRESULT_FROM_WIN32(GetLastError())); return; }
    window.frame = frame;
    window.least_width = std::stoi(options[3]);
    window.least_height = std::stoi(options[4]);
    BOOL dark = TRUE;
    DwmSetWindowAttribute(frame, 20 /* DWMWA_USE_IMMERSIVE_DARK_MODE */, &dark, sizeof dark);
    // 隠したウィンドウの中では、WebView2 が描画を始めない。部品がそろうまでは透明にして出す。
    SetLayeredWindowAttributes(frame, 0, 0, LWA_ALPHA);
    RECT area = work_area(frame);
    SIZE size = outer_size(frame, std::stoi(options[1]), std::stoi(options[2]), area);
    // ShowWindow だと、黒い画面を隠して起動したときに、このウィンドウも隠れる。
    SetWindowPos(frame, nullptr, (area.left + area.right - size.cx) / 2, (area.top + area.bottom - size.cy) / 2, size.cx, size.cy,
        SWP_NOZORDER | SWP_SHOWWINDOW);
    start_page();
}

void close_frame() {
    Window closed = std::move(state.window);
    state.window = Window();
    if (closed.controller) closed.controller->Close();
    if (closed.page) closed.page->Release();
    if (closed.controller) closed.controller->Release();
    if (closed.frame) DestroyWindow(closed.frame);
}

// ---- 画面のスレッド ----

struct Job {
    std::function<void()> action;
    HANDLE done;
};

LRESULT CALLBACK desk_message(HWND desk, UINT message, WPARAM first, LPARAM second) {
    if (message != WM_APP) return DefWindowProcW(desk, message, first, second);
    Job *job = reinterpret_cast<Job *>(second);
    job->action();
    SetEvent(job->done);
    return 0;
}

DWORD WINAPI screen_thread(void *started) {
    SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    WNDCLASSW kind = {};
    kind.lpfnWndProc = desk_message;
    kind.hInstance = GetModuleHandleW(nullptr);
    kind.lpszClassName = L"LigWindowDesk";
    RegisterClassW(&kind);
    state.desk = CreateWindowExW(0, kind.lpszClassName, L"", 0, 0, 0, 0, 0, HWND_MESSAGE, nullptr, kind.hInstance, nullptr);
    bool ready = state.desk != nullptr;
    SetEvent(started);
    if (!ready) return 1;
    MSG message;
    while (GetMessageW(&message, nullptr, 0, 0) > 0) {
        TranslateMessage(&message);
        DispatchMessageW(&message);
    }
    return 0;
}

// 画面のスレッドで action を行い、終わるまで待つ。仕事を渡せなければ、待たずに false を返す。
bool on_screen(std::function<void()> action) {
    HANDLE done = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!done) return false;
    if (!state.desk) {
        HANDLE thread = CreateThread(nullptr, 0, screen_thread, done, 0, nullptr);
        if (thread) {
            WaitForSingleObject(done, INFINITE);
            CloseHandle(thread);
        }
    }
    Job job = {std::move(action), done};
    // SendMessage で呼ばれている間は、WebView2 を呼べない。
    bool sent = state.desk && PostMessageW(state.desk, WM_APP, 0, reinterpret_cast<LPARAM>(&job));
    if (sent) WaitForSingleObject(done, INFINITE);
    CloseHandle(done);
    return sent;
}

// 押されたボタン。出せなければ 0。
int message_box(const std::string &text, UINT kind) {
    int answer = 0;
    on_screen([&] {
        const Window &window = state.window;
        HWND owner = window.ready ? window.frame : nullptr;
        answer = MessageBoxW(owner, wide(text).c_str(), window.title.empty() ? L"LIG" : window.title.c_str(),
            kind | (owner ? 0 : MB_SETFOREGROUND));
    });
    return answer;
}

// patterns は "*.mp4;*.m4v" のような形。複数のファイルを選ばせる。nullptr なら、フォルダを1つ選ばせる。
HRESULT pick(const std::wstring &title, const std::wstring *patterns, std::vector<std::wstring> &paths) {
    IFileOpenDialog *dialog = nullptr;
    HRESULT result = CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, __uuidof(IFileOpenDialog), reinterpret_cast<void **>(&dialog));
    if (FAILED(result)) return result;
    FILEOPENDIALOGOPTIONS options = 0;
    dialog->GetOptions(&options);
    dialog->SetOptions(options | FOS_FORCEFILESYSTEM | (patterns ? FOS_ALLOWMULTISELECT | FOS_FILEMUSTEXIST : FOS_PICKFOLDERS));
    dialog->SetTitle(title.c_str());
    if (patterns && !patterns->empty()) {
        COMDLG_FILTERSPEC filter = {patterns->c_str(), patterns->c_str()};
        dialog->SetFileTypes(1, &filter);
    }
    result = dialog->Show(state.window.ready ? state.window.frame : nullptr);
    IShellItemArray *items = nullptr;
    if (SUCCEEDED(result)) result = dialog->GetResults(&items);
    DWORD size = 0;
    if (SUCCEEDED(result)) result = items->GetCount(&size);
    for (DWORD i = 0; SUCCEEDED(result) && i < size; ++i) {
        IShellItem *item = nullptr;
        wchar_t *name = nullptr;
        result = items->GetItemAt(i, &item);
        if (SUCCEEDED(result)) result = item->GetDisplayName(SIGDN_FILESYSPATH, &name);
        if (name) paths.push_back(name);
        CoTaskMemFree(name);
        if (item) item->Release();
    }
    if (items) items->Release();
    dialog->Release();
    return result;
}

// 選ばれたものをタブで区切って返す。やめたときは空。
const char *ask_paths(const std::string &title, const std::wstring *patterns) {
    std::vector<std::wstring> paths;
    HRESULT result = S_OK;
    if (!on_screen([&] { result = pick(wide(title), patterns, paths); })) return nullptr;
    if (FAILED(result)) {
        if (result != HRESULT_FROM_WIN32(ERROR_CANCELLED) && !message_box("選ぶ画面を出せません。\n" + describe(result), MB_OK | MB_ICONERROR))
            return nullptr;
        return reply("");
    }
    std::string all;
    for (const std::wstring &path : paths) all += (all.empty() ? "" : "\t") + encode(utf8(path));
    return reply(all);
}

}

// どの関数も、画面のスレッドに仕事を渡せないときは nullptr を返す。LIG では Error になる。

// ウィンドウを出す。1行目は題名、横、縦、横の下限、縦の下限。2行目からは部品。出せなければ理由を返す。
EXPORT openwindow(const char *text) {
    std::string all = text;
    size_t end = all.find('\n');
    std::vector<std::string> options = fields(all.substr(0, end));
    std::string units = end == std::string::npos ? "" : all.substr(end + 1);
    bool busy = false;
    if (!on_screen([&] { busy = state.window.frame != nullptr; })) return nullptr;
    if (busy) return reply("ウィンドウは、もう開いています。");
    {
        std::lock_guard<std::mutex> guard(state.lock);
        state.opening = Opening::waiting;
        state.events.clear();
    }
    if (!on_screen([&] { open_frame(options, units); })) return nullptr;
    std::unique_lock<std::mutex> guard(state.lock);
    state.changed.wait(guard, [] { return state.opening != Opening::waiting; });
    if (state.opening == Opening::done) return reply("");
    std::string reason = state.reason;
    guard.unlock();
    on_screen(close_frame);
    return reply(reason);
}

EXPORT closewindow(const char *) {
    return on_screen(close_frame) ? reply("") : nullptr;
}

// 部品の変更を画面に伝える。1行が1つの部品。
EXPORT sendunits(const char *text) {
    std::wstring units = wide(text);
    return on_screen([&] { if (state.window.page) state.window.page->PostWebMessageAsString(units.c_str()); }) ? reply("") : nullptr;
}

// 操作を1つ返す。なければ、起きるまで待つ。ミリ秒を渡すと、その間だけ待ち、何もなければ空を返す。
EXPORT nextevent(const char *text) {
    std::unique_lock<std::mutex> guard(state.lock);
    auto happened = [] { return !state.events.empty(); };
    if (*text == '\0') state.changed.wait(guard, happened);
    else if (!state.changed.wait_for(guard, std::chrono::milliseconds(std::stoi(text)), happened)) return reply("");
    std::string event = std::move(state.events.front());
    state.events.pop_front();
    return reply(event);
}

EXPORT notify(const char *text) {
    return message_box(text, MB_OK) ? reply("") : nullptr;
}

EXPORT confirm(const char *text) {
    int answer = message_box(text, MB_YESNO | MB_ICONQUESTION);
    return answer ? reply(answer == IDYES ? "yes" : "no") : nullptr;
}

// 選ばれたフォルダ。やめたときは空。
EXPORT askfolder(const char *text) { return ask_paths(text, nullptr); }

// 題名、"*.mp4;*.m4v" のような形。選ばれたファイルをタブで区切って返す。やめたときは空。
EXPORT askfiles(const char *text) {
    std::vector<std::string> given = fields(text);
    std::wstring patterns = wide(given[1]);
    return ask_paths(given[0], &patterns);
}
