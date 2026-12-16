// MyCursor Spatial Engine for NVDA - v2.8.0
// Author: Martin Balaz
// License: GNU General Public License v3.0 (GPLv3)

#include <windows.h>
#include <dwmapi.h>
#include <UIAutomation.h>
#include <algorithm>
#include <atomic>
#include <cstring>
#include <memory>
#include <new>
#include <string>
#include <utility>
#include <vector>

#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "oleaut32.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "dwmapi.lib")

#ifndef PW_RENDERFULLCONTENT
#define PW_RENDERFULLCONTENT 0x00000002
#endif

// Must match RawSpatialItem in __init__.py.
#pragma pack(push, 4)
struct RawSpatialItem {
    wchar_t text[1024];
    int controlType;
    int depth;
    int x, y, width, height;
};
#pragma pack(pop)

using MapInvalidatedCallback = void(__stdcall*)();

constexpr UINT DEBOUNCE_DELAY_MS = 80;
constexpr size_t MAX_SPATIAL_ITEMS = 1500;
constexpr int MAX_ALLOWED_DEPTH = 128;
constexpr LONG MAX_RUNNING_CAPTURES = 8;

static HANDLE g_hWatcherThread = nullptr;
static DWORD g_watcherThreadId = 0;
static std::atomic<DWORD> g_watchedProcessId{ 0 };
static std::atomic<bool> g_isDirty{ false };
static std::atomic<ULONGLONG> g_lastEventTick{ 0 };
static std::atomic<MapInvalidatedCallback> g_pythonCallback{ nullptr };
static std::atomic<LONG> g_runningCaptures{ 0 };

// ---------------------------------------------------------------- geometry

static RECT VirtualScreenRect()
{
    RECT r;
    r.left = GetSystemMetrics(SM_XVIRTUALSCREEN);
    r.top = GetSystemMetrics(SM_YVIRTUALSCREEN);
    r.right = r.left + GetSystemMetrics(SM_CXVIRTUALSCREEN);
    r.bottom = r.top + GetSystemMetrics(SM_CYVIRTUALSCREEN);
    return r;
}

// Visible part of the window, without the invisible resize borders that
// GetWindowRect includes (they show whatever lies behind the window).
static bool VisibleWindowRect(HWND hwnd, RECT& out)
{
    const RECT screen = VirtualScreenRect();
    if (!hwnd) {
        out = screen;
        return true;
    }
    RECT r{};
    if (FAILED(DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, &r, sizeof(r))) &&
        !GetWindowRect(hwnd, &r))
        return false;
    return IntersectRect(&out, &r, &screen) != FALSE;
}

// Menus, drop-downs and similar windows of the same application lying above hwnd.
static std::vector<std::pair<HWND, RECT>> FindPopups(HWND hwnd, const RECT& view)
{
    std::vector<std::pair<HWND, RECT>> result;
    if (!hwnd) return result;
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    int guard = 0;
    for (HWND w = GetWindow(hwnd, GW_HWNDPREV); w && guard < 2000; w = GetWindow(w, GW_HWNDPREV), ++guard) {
        if (!IsWindowVisible(w) || IsIconic(w)) continue;
        DWORD otherPid = 0;
        GetWindowThreadProcessId(w, &otherPid);
        if (otherPid != pid && GetAncestor(w, GA_ROOTOWNER) != hwnd) continue;
        if (GetWindowLongPtrW(w, GWL_EXSTYLE) & WS_EX_TRANSPARENT) continue;
        DWORD cloaked = 0;
        if (SUCCEEDED(DwmGetWindowAttribute(w, DWMWA_CLOAKED, &cloaked, sizeof(cloaked))) && cloaked) continue;
        wchar_t cls[64]{};
        GetClassNameW(w, cls, _countof(cls));
        if (!_wcsicmp(cls, L"tooltips_class32") || !_wcsicmp(cls, L"SysShadow")) continue;
        RECT r{}, clipped{};
        if (!VisibleWindowRect(w, r) || !IntersectRect(&clipped, &r, &view)) continue;
        if (clipped.right - clipped.left < 8 || clipped.bottom - clipped.top < 8) continue;
        result.emplace_back(w, clipped);
        if (result.size() >= 16) break;
    }
    return result;
}

// ---------------------------------------------------------------- UIA capture

// These only wrap other elements; with children they carry no information of their own.
static bool IsContainerType(CONTROLTYPEID type)
{
    switch (type) {
    case UIA_WindowControlTypeId: case UIA_PaneControlTypeId: case UIA_GroupControlTypeId:
    case UIA_CustomControlTypeId: case UIA_DocumentControlTypeId: case UIA_ListControlTypeId:
    case UIA_TreeControlTypeId: case UIA_TabControlTypeId: case UIA_TableControlTypeId:
    case UIA_DataGridControlTypeId: case UIA_ToolBarControlTypeId: case UIA_MenuBarControlTypeId:
    case UIA_MenuControlTypeId: case UIA_StatusBarControlTypeId: case UIA_HeaderControlTypeId:
        return true;
    }
    return false;
}

static bool IsNoiseType(CONTROLTYPEID type)
{
    return type == UIA_ScrollBarControlTypeId || type == UIA_ThumbControlTypeId ||
           type == UIA_SeparatorControlTypeId;
}

static void TraverseCachedTree(IUIAutomationElement* element, std::vector<RawSpatialItem>& items,
                               int depth, int maxDepth, const RECT& view,
                               const std::vector<RECT>& covered, CONTROLTYPEID parentType = 0)
{
    if (!element || depth > maxDepth || items.size() >= MAX_SPATIAL_ITEMS) return;

    CONTROLTYPEID type = 0;
    element->get_CachedControlType(&type);
    if (IsNoiseType(type)) return; // including its arrows and thumbs
    if (type == UIA_MenuBarControlTypeId && parentType == UIA_TitleBarControlTypeId) return; // system menu

    IUIAutomationElementArray* children = nullptr;
    int childCount = 0;
    if (SUCCEEDED(element->GetCachedChildren(&children)) && children)
        children->get_Length(&childCount);

    BOOL offscreen = TRUE;
    RECT rect{}, visible{};
    if (depth > 0 && !(childCount > 0 && IsContainerType(type)) &&
        SUCCEEDED(element->get_CachedIsOffscreen(&offscreen)) && !offscreen &&
        SUCCEEDED(element->get_CachedBoundingRectangle(&rect)) &&
        IntersectRect(&visible, &rect, &view))
    {
        const POINT centre{ (visible.left + visible.right) / 2, (visible.top + visible.bottom) / 2 };
        const bool hidden = std::any_of(covered.begin(), covered.end(),
            [&](const RECT& c) { return PtInRect(&c, centre) != FALSE; });
        if (!hidden) {
            BSTR name = nullptr;
            VARIANT value;
            VariantInit(&value);
            element->get_CachedName(&name);
            element->GetCachedPropertyValue(UIA_ValueValuePropertyId, &value);

            std::wstring text;
            if (name) text.assign(name, SysStringLen(name));
            if (value.vt == VT_BSTR && value.bstrVal && SysStringLen(value.bstrVal)) {
                std::wstring valueText(value.bstrVal, SysStringLen(value.bstrVal));
                if (text.empty())
                    text = std::move(valueText);
                else if (type != UIA_HyperlinkControlTypeId && text != valueText) // a link's value is its URL
                    text += L": " + valueText;
            }
            VariantClear(&value);
            if (name) SysFreeString(name);

            if (!text.empty()) {
                RawSpatialItem item{};
                wcsncpy_s(item.text, _countof(item.text), text.c_str(), _TRUNCATE);
                item.controlType = static_cast<int>(type);
                item.depth = depth;
                // Clipped to the visible part, so that a click never lands outside the window.
                item.x = visible.left;
                item.y = visible.top;
                item.width = visible.right - visible.left;
                item.height = visible.bottom - visible.top;
                items.push_back(item);
            }
        }
    }

    // A parent's rectangle need not contain its descendants, so never prune by it.
    if (children) {
        for (int i = 0; i < childCount && items.size() < MAX_SPATIAL_ITEMS; ++i) {
            IUIAutomationElement* child = nullptr;
            if (SUCCEEDED(children->GetElement(i, &child)) && child) {
                TraverseCachedTree(child, items, depth + 1, maxDepth, view, covered, type);
                child->Release();
            }
        }
        children->Release();
    }
}

static void CaptureTree(IUIAutomation* automation, IUIAutomationCacheRequest* cache, HWND hwnd,
                        std::vector<RawSpatialItem>& items, int maxDepth, const RECT& view,
                        const std::vector<RECT>& covered)
{
    IUIAutomationElement* root = nullptr;
    const HRESULT hr = hwnd ? automation->ElementFromHandle(hwnd, &root) : automation->GetRootElement(&root);
    if (FAILED(hr) || !root) return;
    IUIAutomationElement* cachedRoot = nullptr;
    if (SUCCEEDED(root->BuildUpdatedCache(cache, &cachedRoot)) && cachedRoot) {
        TraverseCachedTree(cachedRoot, items, 0, maxDepth, view, covered);
        cachedRoot->Release();
    }
    root->Release();
}

// Shared by the caller and the worker: whoever finishes last frees it, so a worker
// that overruns the timeout never touches released memory.
struct CaptureJob {
    HWND hwnd = nullptr;
    int maxDepth = 0;
    RECT view{};
    HMODULE module = nullptr;
    std::vector<RawSpatialItem> items;
};

static void RunCapture(CaptureJob& job)
{
    if (FAILED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))) return;
    IUIAutomation* automation = nullptr;
    if (SUCCEEDED(CoCreateInstance(__uuidof(CUIAutomation), nullptr, CLSCTX_INPROC_SERVER,
                                   __uuidof(IUIAutomation), reinterpret_cast<void**>(&automation))) && automation) {
        IUIAutomationCacheRequest* cache = nullptr;
        if (SUCCEEDED(automation->CreateCacheRequest(&cache)) && cache) {
            cache->AddProperty(UIA_NamePropertyId);
            cache->AddProperty(UIA_ValueValuePropertyId);
            cache->AddProperty(UIA_ControlTypePropertyId);
            cache->AddProperty(UIA_BoundingRectanglePropertyId);
            cache->AddProperty(UIA_IsOffscreenPropertyId);
            cache->put_TreeScope(TreeScope_Subtree);
            cache->put_AutomationElementMode(AutomationElementMode_None);
            try {
                const auto popups = FindPopups(job.hwnd, job.view);
                std::vector<RECT> covered;
                for (const auto& p : popups) covered.push_back(p.second);
                CaptureTree(automation, cache, job.hwnd, job.items, job.maxDepth, job.view, covered);
                for (const auto& p : popups)
                    CaptureTree(automation, cache, p.first, job.items, job.maxDepth, p.second, {});
            } catch (const std::bad_alloc&) {
                job.items.clear();
            }
            cache->Release();
        }
        automation->Release();
    }
    CoUninitialize();
}

static DWORD WINAPI CaptureThreadProc(LPVOID param)
{
    HMODULE module = nullptr;
    {
        std::unique_ptr<std::shared_ptr<CaptureJob>> holder(static_cast<std::shared_ptr<CaptureJob>*>(param));
        module = (*holder)->module;
        RunCapture(**holder);
    }
    g_runningCaptures.fetch_sub(1);
    // The thread holds its own reference to the DLL, so it cannot be unloaded under it.
    FreeLibraryAndExitThread(module, 0);
}

// ---------------------------------------------------------------- pixels

static bool IsUniform(const DWORD* px, size_t count)
{
    const DWORD first = px[0] & 0x00FFFFFF;
    for (size_t i = 1; i < count; ++i)
        if ((px[i] & 0x00FFFFFF) != first) return false;
    return true;
}

struct Canvas {
    HDC dc = nullptr;
    HBITMAP bitmap = nullptr;
    HGDIOBJ old = nullptr;
    void* bits = nullptr;

    Canvas(HDC screen, int width, int height)
    {
        BITMAPINFO bi{};
        bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
        bi.bmiHeader.biWidth = width;
        bi.bmiHeader.biHeight = -height;
        bi.bmiHeader.biPlanes = 1;
        bi.bmiHeader.biBitCount = 32;
        bi.bmiHeader.biCompression = BI_RGB;
        dc = CreateCompatibleDC(screen);
        if (dc) bitmap = CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
        if (bitmap) old = SelectObject(dc, bitmap);
    }
    ~Canvas()
    {
        if (old) SelectObject(dc, old);
        if (bitmap) DeleteObject(bitmap);
        if (dc) DeleteDC(dc);
    }
    Canvas(const Canvas&) = delete;
    Canvas& operator=(const Canvas&) = delete;
    explicit operator bool() const { return bits != nullptr; }
};

// ---------------------------------------------------------------- watcher

static void CALLBACK WinEventProc(HWINEVENTHOOK, DWORD event, HWND hwnd, LONG idObject, LONG, DWORD, DWORD)
{
    // The mouse pointer and the blinking caret are not changes of the content.
    if (!hwnd || idObject == OBJID_CURSOR || idObject == OBJID_CARET) return;
    DWORD eventPid = 0;
    GetWindowThreadProcessId(hwnd, &eventPid);
    if (event == EVENT_SYSTEM_FOREGROUND) {
        if (g_watchedProcessId.load()) g_watchedProcessId.store(eventPid);
    } else {
        const DWORD targetPid = g_watchedProcessId.load();
        if (targetPid && eventPid != targetPid) return;
    }
    g_lastEventTick.store(GetTickCount64());
    g_isDirty.store(true);
}

static DWORD WINAPI WatcherThreadProc(LPVOID readyEvent)
{
    MSG msg{};
    PeekMessage(&msg, nullptr, WM_USER, WM_USER, PM_NOREMOVE); // create the message queue
    SetEvent(static_cast<HANDLE>(readyEvent));

    const HWINEVENTHOOK foregroundHook = SetWinEventHook(
        EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, nullptr, WinEventProc,
        0, 0, WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS);
    const HWINEVENTHOOK objectHook = SetWinEventHook(
        EVENT_OBJECT_CREATE, EVENT_OBJECT_VALUECHANGE, nullptr, WinEventProc,
        0, 0, WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS);
    // Without a window SetTimer ignores the requested id; only the returned one is valid.
    const UINT_PTR timerId = SetTimer(nullptr, 0, 30, nullptr);

    while (GetMessage(&msg, nullptr, 0, 0) > 0) {
        if (msg.message == WM_TIMER && msg.wParam == timerId && g_isDirty.load() &&
            GetTickCount64() - g_lastEventTick.load() >= DEBOUNCE_DELAY_MS) {
            g_isDirty.store(false);
            if (const auto callback = g_pythonCallback.load()) callback();
        }
        DispatchMessage(&msg);
    }

    if (timerId) KillTimer(nullptr, timerId);
    if (foregroundHook) UnhookWinEvent(foregroundHook);
    if (objectHook) UnhookWinEvent(objectHook);
    return 0;
}

// ---------------------------------------------------------------- exports

extern "C" {

__declspec(dllexport) bool __cdecl InitSpatialEngine() { return true; }

__declspec(dllexport) void __cdecl StartWatching(HWND hwnd, MapInvalidatedCallback callback)
{
    DWORD pid = 0;
    if (hwnd) GetWindowThreadProcessId(hwnd, &pid);
    g_watchedProcessId.store(pid);
    g_pythonCallback.store(callback);
    if (g_hWatcherThread) return;
    const HANDLE ready = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (!ready) return;
    g_hWatcherThread = CreateThread(nullptr, 0, WatcherThreadProc, ready, 0, &g_watcherThreadId);
    if (g_hWatcherThread) WaitForSingleObject(ready, INFINITE);
    CloseHandle(ready);
}

__declspec(dllexport) void __cdecl StopWatching()
{
    g_pythonCallback.store(nullptr);
    if (!g_hWatcherThread) return;
    PostThreadMessage(g_watcherThreadId, WM_QUIT, 0, 0);
    // The callback only queues work, so the thread always ends promptly.
    WaitForSingleObject(g_hWatcherThread, INFINITE);
    CloseHandle(g_hWatcherThread);
    g_hWatcherThread = nullptr;
    g_watcherThreadId = 0;
    g_isDirty.store(false);
}

// Visible rectangle of the window; hwnd == null means all monitors.
__declspec(dllexport) bool __cdecl GetViewRect(HWND hwnd, RECT* out)
{
    return out && VisibleWindowRect(hwnd, *out);
}

// Fills out (width * height BGRA pixels, top-down) with the given screen area.
// Returns 1 = the window's own content, 2 = copied from the screen, 0 = failure,
// -1 = the image has a single colour.
__declspec(dllexport) int __cdecl CaptureWindowPixels(HWND hwnd, int left, int top, int width, int height, void* out)
{
    if (!out || width <= 0 || height <= 0) return 0;
    const size_t count = static_cast<size_t>(width) * height;
    const HDC screen = GetDC(nullptr);
    if (!screen) return 0;
    int result = 0;
    {
        Canvas canvas(screen, width, height);
        if (canvas) {
            RECT wr{};
            if (hwnd && !IsHungAppWindow(hwnd) && GetWindowRect(hwnd, &wr)) {
                // The window draws itself, without anything showing through or lying over it.
                Canvas window(screen, wr.right - wr.left, wr.bottom - wr.top);
                if (window && PrintWindow(hwnd, window.dc, PW_RENDERFULLCONTENT)) {
                    BitBlt(canvas.dc, 0, 0, width, height, window.dc, left - wr.left, top - wr.top, SRCCOPY);
                    GdiFlush();
                    if (!IsUniform(static_cast<DWORD*>(canvas.bits), count)) result = 1;
                }
            }
            if (result == 1) {
                const RECT view{ left, top, left + width, top + height };
                for (const auto& p : FindPopups(hwnd, view)) {
                    const RECT& r = p.second;
                    BitBlt(canvas.dc, r.left - left, r.top - top, r.right - r.left, r.bottom - r.top,
                           screen, r.left, r.top, SRCCOPY | CAPTUREBLT);
                }
            } else if (BitBlt(canvas.dc, 0, 0, width, height, screen, left, top, SRCCOPY | CAPTUREBLT)) {
                result = 2;
            }
            GdiFlush();
            if (result) {
                if (IsUniform(static_cast<DWORD*>(canvas.bits), count)) result = -1;
                std::memcpy(out, canvas.bits, count * 4);
            }
        }
    }
    ReleaseDC(nullptr, screen);
    return result;
}

// Doubles a BGRA image with bicubic interpolation; OCR reads small UI fonts far better this way.
__declspec(dllexport) void __cdecl Upscale2x(const BYTE* src, int width, int height, BYTE* dst)
{
    if (!src || !dst || width <= 0 || height <= 0) return;
    // Weights (sum 128) for the two output samples lying a quarter pixel from each source pixel.
    static const int W[2][4] = { { -3, 29, 111, -9 }, { -9, 111, 29, -3 } };
    const auto clampIndex = [](int v, int n) { return v < 0 ? 0 : (v >= n ? n - 1 : v); };
    const auto clampByte = [](int v) { return static_cast<BYTE>(v < 0 ? 0 : (v > 255 ? 255 : v)); };
    try {
        std::vector<BYTE> wide(static_cast<size_t>(width) * 2 * height * 4);
        const size_t srcStride = static_cast<size_t>(width) * 4, stride = srcStride * 2;
        for (int y = 0; y < height; ++y) {
            const BYTE* in = src + y * srcStride;
            BYTE* out = wide.data() + y * stride;
            for (int x = 0; x < width * 2; ++x, out += 4) {
                const int first = x / 2 - 2 + (x & 1);
                const BYTE* p[4];
                for (int k = 0; k < 4; ++k) p[k] = in + static_cast<size_t>(clampIndex(first + k, width)) * 4;
                const int* w = W[x & 1];
                for (int c = 0; c < 3; ++c)
                    out[c] = clampByte((p[0][c] * w[0] + p[1][c] * w[1] + p[2][c] * w[2] + p[3][c] * w[3] + 64) >> 7);
                out[3] = 255;
            }
        }
        for (int y = 0; y < height * 2; ++y) {
            const int first = y / 2 - 2 + (y & 1);
            const BYTE* p[4];
            for (int k = 0; k < 4; ++k) p[k] = wide.data() + clampIndex(first + k, height) * stride;
            const int* w = W[y & 1];
            BYTE* out = dst + y * stride;
            for (size_t i = 0; i < stride; ++i)
                out[i] = clampByte((p[0][i] * w[0] + p[1][i] * w[1] + p[2][i] * w[2] + p[3][i] * w[3] + 64) >> 7);
        }
    } catch (const std::bad_alloc&) {
        std::memset(dst, 0, static_cast<size_t>(width) * height * 16);
    }
}

// Waits at most timeoutMs. Returns the item count, 0 when there is none or it took too long.
__declspec(dllexport) int __cdecl CaptureWindowMap(HWND hwnd, RawSpatialItem** outBuffer, int maxDepth, int timeoutMs)
{
    if (!outBuffer) return 0;
    *outBuffer = nullptr;
    if (maxDepth < 0 || g_runningCaptures.load() >= MAX_RUNNING_CAPTURES) return 0;
    try {
        auto job = std::make_shared<CaptureJob>();
        job->hwnd = hwnd;
        job->maxDepth = (std::min)(maxDepth, MAX_ALLOWED_DEPTH);
        if (!VisibleWindowRect(hwnd, job->view)) return 0;
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,
                                reinterpret_cast<LPCWSTR>(&CaptureThreadProc), &job->module))
            return 0;
        auto* holder = new (std::nothrow) std::shared_ptr<CaptureJob>(job);
        g_runningCaptures.fetch_add(1);
        const HANDLE thread = holder ? CreateThread(nullptr, 0, CaptureThreadProc, holder, 0, nullptr) : nullptr;
        if (!thread) {
            delete holder;
            g_runningCaptures.fetch_sub(1);
            FreeLibrary(job->module);
            return 0;
        }
        const DWORD wait = WaitForSingleObject(thread, static_cast<DWORD>((std::max)(timeoutMs, 0)));
        CloseHandle(thread);
        if (wait != WAIT_OBJECT_0 || job->items.empty()) return 0;

        const size_t bytes = sizeof(RawSpatialItem) * job->items.size();
        auto* buffer = static_cast<RawSpatialItem*>(CoTaskMemAlloc(bytes));
        if (!buffer) return 0;
        std::memcpy(buffer, job->items.data(), bytes);
        *outBuffer = buffer;
        return static_cast<int>(job->items.size());
    } catch (const std::bad_alloc&) {
        return 0;
    }
}

__declspec(dllexport) void __cdecl FreeSpatialMap(RawSpatialItem* buffer)
{
    if (buffer) CoTaskMemFree(buffer);
}

} // extern "C"
