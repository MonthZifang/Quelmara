// tests/gfx/win_title_probe.c —— win 端"窗口标题 + 关闭消息循环"对照探针
// （mingw C，不经过 qlmc/std）
//
// 用途：把 **wine/user32 的真实语义** 从 qlmc 的实现里分出来，给
// `std/gfx_win` 的标题/关闭路径做校准。它测的四件事，正是 qma 后端要做的：
//
//   1. `CreateWindowExW` 之后 `SetWindowTextW(hwnd, title)`，再用
//      `GetWindowTextW` **读回来**，逐字节（UTF-16LE 码元）等于传入的串；
//      另测一个非 ASCII 标题（U+00E9 / 中文）证明走的是 W 通路；
//   2. `PostMessageW(hwnd, WM_CLOSE)` 是模拟"用户点关闭"的正确注入点：
//      消息循环 `PeekMessageW → TranslateMessage → DispatchMessageW` 派发到
//      WNDPROC，WNDPROC 置关闭标志并**返回 0**（不让 DefWindowProc 顺手
//      销毁窗口）—— 探针据此打印 `pump_after_close=1`；
//   3. `WM_DESTROY` 只在 `DestroyWindow` 时到来一次；
//   4. `DestroyWindow` 是**幂等语义的一半**：第一次返回 1，之后
//      `IsWindow(hwnd)=0`，再调一次返回 0 —— 所以 `gfx_close` 必须先看
//      "已销毁"标志再决定要不要再 DestroyWindow。
//
// 复跑：
//   x86_64-w64-mingw32-gcc -O1 -o /tmp/win_title_probe.exe
//       tests/gfx/win_title_probe.c -lgdi32 -luser32
//   Xvfb :90 -screen 0 320x200x24 &
//   DISPLAY=:90 WINEPREFIX=<独立前缀> wine /tmp/win_title_probe.exe
//   期望：title_readback=1 / title2_readback=1 / pump_after_close=1 /
//         close_msgs=1 / destroy_rc=1 / IsWindow=0 / destroy_twice=0 /
//         destroy_msgs=1 / rc=0
//
// 无 X 会话时 `CreateWindowExW` 返回 0 + `GetLastError()=1400`（wine 的
// nodrv 路径，见 docs/13-gfx.md §4），探针打印 `hwnd=0` 后 rc=3。
#include <windows.h>
#include <stdio.h>
#include <string.h>

static int g_close = 0;      // WNDPROC 收到的 WM_CLOSE 次数
static int g_destroy = 0;    // WNDPROC 收到的 WM_DESTROY 次数

static LRESULT CALLBACK wndproc(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == WM_CLOSE) {
        g_close++;
        return 0;             // 置标志，不让 DefWindowProc 销毁窗口
    }
    if (m == WM_DESTROY) {
        g_destroy++;
        return 0;
    }
    return DefWindowProcW(h, m, w, l);
}

// 把宽串按 UTF-16LE 逐字节打成十六进制（判据脚本按同一口径比对）。
static void print_wide_hex(const char *tag, const wchar_t *s) {
    printf("%s=", tag);
    for (const wchar_t *p = s; *p; p++) {
        unsigned v = (unsigned)*p;
        printf("%02x%02x", v & 0xFF, (v >> 8) & 0xFF);
    }
    printf("\n");
}

// 读回标题并与期望串**逐字节**（按 UTF-16 码元）比较；返回 1 = 相同。
static int check_title(HWND hwnd, const char *tag, const wchar_t *want) {
    wchar_t got[256];
    memset(got, 0, sizeof got);
    int n = GetWindowTextW(hwnd, got, 256);
    int len_ok = (n == (int)wcslen(want));
    int bytes_ok = (memcmp(got, want, (size_t)n * sizeof(wchar_t)) == 0);
    int match = (len_ok && bytes_ok && got[n] == 0);
    printf("%s: get_window_text_w_len=%d want_len=%d match=%d\n",
           tag, n, (int)wcslen(want), match);
    print_wide_hex("title_utf16le_hex", got);
    printf("%s_bytes_ok=%d\n", tag, bytes_ok);
    return match;
}

int main(void) {
    printf("DISPLAY=%s\n", getenv("DISPLAY") ? getenv("DISPLAY") : "(unset)");
    printf("screen: cx=%d cy=%d\n",
           GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN));

    HINSTANCE inst = GetModuleHandleW(NULL);
    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof wc);
    wc.cbSize = sizeof wc;
    wc.style = CS_HREDRAW | CS_VREDRAW;
    wc.lpfnWndProc = wndproc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursorW(NULL, MAKEINTRESOURCEW(32512));
    wc.lpszClassName = L"QLWinTitleProbe";
    SetLastError(0);
    ATOM atom = RegisterClassExW(&wc);
    printf("RegisterClassExW: atom=%u err=%lu\n", (unsigned)atom,
           (unsigned long)GetLastError());

    // 标题 1：建窗串（ASCII）。标题 2：SetWindowTextW 换上去，含非 ASCII
    // 码点（U+00E9 é 与 U+4E2D 中 / U+6587 文）—— 证明不是 ANSI 截断。
    const wchar_t *T1 = L"QLWinTitleProbe";
    const wchar_t *T2 = L"win \x00e9 \x4e2d\x6587 title";

    SetLastError(0);
    HWND hwnd = CreateWindowExW(0, L"QLWinTitleProbe", T1,
                                WS_POPUP | WS_VISIBLE, 8, 8, 64, 48,
                                NULL, NULL, inst, NULL);
    printf("CreateWindowExW: hwnd=%p err=%lu\n", (void *)hwnd,
           (unsigned long)GetLastError());
    if (!hwnd) {
        printf("result=nodev\n");
        return 3;
    }
    printf("create_title_match=%d\n", check_title(hwnd, "title1", T1));

    // ---- 标题 2：SetWindowTextW 之后读回（qma 后端走的就是这条）----
    SetLastError(0);
    BOOL st = SetWindowTextW(hwnd, T2);
    printf("SetWindowTextW: rc=%d err=%lu\n", (int)st,
           (unsigned long)GetLastError());
    printf("settext_title_match=%d\n", check_title(hwnd, "title2", T2));
    printf("get_window_text_length_w=%d want_len=%d\n",
           GetWindowTextLengthW(hwnd), (int)wcslen(T2));

    // ---- 关闭语义：PostMessageW(WM_CLOSE) → 消息循环 → WNDPROC ----
    SetLastError(0);
    BOOL posted = PostMessageW(hwnd, WM_CLOSE, 0, 0);
    printf("PostMessageW(WM_CLOSE)=%d err=%lu\n", (int)posted,
           (unsigned long)GetLastError());

    int pump_after_close = 0;
    MSG msg;
    DWORD t0 = GetTickCount();
    while (GetTickCount() - t0 < 2000) {
        int got_any = 0;
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) {
            got_any = 1;
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if (g_close) {
            pump_after_close = 1;
            break;
        }
        if (!got_any)
            Sleep(1);
    }
    printf("pump_after_close=%d close_msgs=%d\n", pump_after_close, g_close);
    printf("is_window_after_close=%d\n", IsWindow(hwnd) ? 1 : 0);

    // ---- 销毁：第一次 1、之后 IsWindow=0、再调一次 0 ----
    SetLastError(0);
    BOOL d1 = DestroyWindow(hwnd);
    DWORD e1 = GetLastError();
    int isw = IsWindow(hwnd) ? 1 : 0;
    SetLastError(0);
    BOOL d2 = DestroyWindow(hwnd);
    DWORD e2 = GetLastError();
    printf("destroy_rc=%d err=%lu\n", (int)d1, (unsigned long)e1);
    printf("is_window_after_destroy=%d\n", isw);
    printf("destroy_twice=%d err=%lu\n", (int)d2, (unsigned long)e2);
    printf("destroy_msgs=%d\n", g_destroy);
    printf("result=ok\n");
    return 0;
}
