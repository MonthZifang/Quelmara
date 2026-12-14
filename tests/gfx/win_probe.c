// tests/gfx/win_probe.c —— win 端"真窗口"对照探针（mingw C，不经过 qlmc/std）
//
// 用途：把 wine 的窗口创建通路和 qlmc 的 @ffi 通路分开。同一台机器上：
//   * 没有 X server / DISPLAY 未设置 → `CreateWindowExW` 返回 0，
//     `GetLastError()=1400`（ERROR_INVALID_WINDOW_HANDLE）—— 这是 wine 的
//     `nodrv`（null driver）路径，不是 qlmc 的 ABI/结构体问题；
//   * 有 X server（Xvfb 即可）且 wine 会话是在有 DISPLAY 时创建的 →
//     真窗口建出来（hwnd≠0），`GetDC(hwnd)` + `StretchDIBits` + `GetPixel`
//     拿到 `0x00FF00FF`。
//
// 复跑：
//   x86_64-w64-mingw32-gcc -O1 -o /tmp/win_probe.exe tests/gfx/win_probe.c -lgdi32 -luser32
//   env -u DISPLAY wine /tmp/win_probe.exe            # 期望 hwnd=0 err=1400
//   Xvfb :90 -screen 0 320x200x24 & DISPLAY=:90 wine /tmp/win_probe.exe
//                                                      # 期望 hwnd≠0 err=0
//
// 注意：wine 的图形驱动在 **wineserver 会话创建时**绑定桌面。如果机器上已有
// 别的 wine 进程在无显示环境下建了会话，新进程会沿用 nodrv；排除方法见
// GFX-WIN-REPORT.md §2（独立 WINEPREFIX / wineserver -k）。
//
// 标题/关闭语义的对照探针是同目录的 `win_title_probe.c`（v5.58）：这个文件只
// 校准"能不能建窗 + 像素进没进窗口 DC"，那个文件校准 `SetWindowTextW` 之后
// `GetWindowTextW` 的逐字节读回与 `WM_CLOSE` 的消息循环/销毁幂等。
#include <windows.h>
#include <stdio.h>
#include <string.h>

static LRESULT CALLBACK wndproc(HWND h, UINT m, WPARAM w, LPARAM l) {
    return DefWindowProcW(h, m, w, l);
}

static void show_err(const char *what) {
    DWORD e = GetLastError();
    printf("%s: err=%lu (0x%lX)\n", what, (unsigned long)e, (unsigned long)e);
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
    wc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
    wc.lpszClassName = L"QLWinProbe";
    SetLastError(0);
    ATOM atom = RegisterClassExW(&wc);
    printf("RegisterClassExW: atom=%u\n", (unsigned)atom);
    show_err("RegisterClassExW");

    /* WS_POPUP|WS_VISIBLE：无窗口管理器时客户区严格 w×h */
    SetLastError(0);
    HWND hwnd = CreateWindowExW(0, L"QLWinProbe", L"QLWinProbe",
                                WS_POPUP | WS_VISIBLE, 8, 8, 64, 48,
                                NULL, NULL, inst, NULL);
    DWORD e = GetLastError();
    printf("CreateWindowExW: hwnd=%p\n", (void *)hwnd);
    printf("CreateWindowExW: err=%lu (0x%lX)\n", (unsigned long)e, (unsigned long)e);
    if (!hwnd) {
        /* 对照：内置 STATIC 类同样走 user32 的窗口创建通路 */
        SetLastError(0);
        HWND hw2 = CreateWindowExW(0, L"STATIC", L"QLWinProbe",
                                   WS_POPUP | WS_VISIBLE, 8, 8, 64, 48,
                                   NULL, NULL, inst, NULL);
        printf("CreateWindowExW(STATIC): hwnd=%p err=%lu\n",
               (void *)hw2, (unsigned long)GetLastError());
        return 3;
    }

    RECT r;
    GetClientRect(hwnd, &r);
    printf("client: %ldx%ld\n", (long)(r.right - r.left), (long)(r.bottom - r.top));
    ShowWindow(hwnd, SW_SHOW);
    UpdateWindow(hwnd);

    HDC dc = GetDC(hwnd);
    printf("GetDC(hwnd): %p\n", (void *)dc);
    if (dc) {
        int w = 64, h = 48;
        unsigned char *bits = (unsigned char *)calloc((size_t)w * h * 4, 1);
        for (int y = 4; y < 8; y++)
            for (int x = 4; x < 8; x++) {
                unsigned char *p = bits + ((size_t)y * w + x) * 4;
                p[0] = 0xFF; p[1] = 0x00; p[2] = 0xFF; p[3] = 0;
            }
        BITMAPINFO bi;
        memset(&bi, 0, sizeof bi);
        bi.bmiHeader.biSize = 40;
        bi.bmiHeader.biWidth = w;
        bi.bmiHeader.biHeight = -h;
        bi.bmiHeader.biPlanes = 1;
        bi.bmiHeader.biBitCount = 32;
        bi.bmiHeader.biCompression = BI_RGB;
        bi.bmiHeader.biSizeImage = w * h * 4;
        int rows = StretchDIBits(dc, 0, 0, w, h, 0, 0, w, h, bits, &bi,
                                 DIB_RGB_COLORS, SRCCOPY);
        printf("StretchDIBits: rows=%d\n", rows);
        COLORREF c = GetPixel(dc, 4, 4);
        printf("GetPixel(4,4): 0x%08lX\n", (unsigned long)c);
        free(bits);
        ReleaseDC(hwnd, dc);
    }
    DestroyWindow(hwnd);
    return 0;
}
