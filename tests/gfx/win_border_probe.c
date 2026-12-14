// tests/gfx/win_border_probe.c —— win 端 overlapped 外框 / 客户区对照探针
// （mingw C，不经过 qlmc/std）
//
// 用途：把 `std/gfx_win` v5.58 的 overlapped 路径钉在 **wine/user32 的原始
// 语义**上。它证明五件事：
//
//   1. `AdjustWindowRectEx(0, WS_OVERLAPPEDWINDOW, FALSE, 0)` 把客户区
//      64×48 算成外框 72×82（本环境：左右各 4 = SM_CXFRAME，上 30 =
//      SM_CYFRAME + SM_CYCAPTION，下 4 = SM_CYFRAME）；
//   2. 按外框尺寸 `CreateWindowExW` + `ShowWindow(SW_SHOWNORMAL)` +
//      `UpdateWindow` 之后，`GetClientRect` **严格** 64×48、
//      `GetWindowRect` 严格 72×82；
//   3. `GetWindowRect - GetClientRect` 的差值就是边框/标题栏（非客户区）：
//      左边框 = 客户区屏幕 x - 窗口左，上边框 = 客户区屏幕 y - 窗口上，
//      右/下同理；四个数必须等于第 1 条里的非客户区度量；
//   4. 生产后端在 `WNDPROC` 里处理 `WM_GETMINMAXINFO`（`ptMinTrackSize`
//      = 1×1）是必需的：**不处理**的同尺寸对照窗口会被 wine 的最小跟踪
//      尺寸夹宽（本机 SM_CXMINTRACK=119，客户区宽度 111 而不是 64）。
//      这一组是**对照/诊断**，不参与 PASS 判定 —— 有真实 WM 的环境里可能
//      不出现夹取；
//   5. `WS_POPUP` 对照窗口的客户区等于外框（64×48），说明"客户区严格
//      w×h"本身不是 overlapped 独有的性质，overlapped 多出来的是非客户区。
//
// 复跑：
//   x86_64-w64-mingw32-gcc -O1 -o /tmp/win_border_probe.exe \
//       tests/gfx/win_border_probe.c -lgdi32 -luser32
//   Xvfb :90 -screen 0 320x200x24 &
//   DISPLAY=:90 WINEPREFIX=<独立前缀> wine /tmp/win_border_probe.exe
//   期望：client=64x48 / outer=72x82 / adjusted=72x82 / border 与非客户区
//         度量相等 / result=ok；无 X 会话时 hwnd=0、rc=3（wine nodrv 1400）。
#include <windows.h>
#include <stdio.h>
#include <string.h>

// 生产后端同款：放开最小跟踪尺寸，overlapped 窗口才不会被夹到最小宽度。
static LRESULT CALLBACK wndproc_minmax(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == WM_GETMINMAXINFO) {
        MINMAXINFO *mi = (MINMAXINFO *)l;
        mi->ptMinTrackSize.x = 1;
        mi->ptMinTrackSize.y = 1;
        return 0;
    }
    return DefWindowProcW(h, m, w, l);
}

static LRESULT CALLBACK wndproc_plain(HWND h, UINT m, WPARAM w, LPARAM l) {
    return DefWindowProcW(h, m, w, l);
}

static int reg_class(const wchar_t *name, WNDPROC proc) {
    WNDCLASSEXW wc;
    memset(&wc, 0, sizeof wc);
    wc.cbSize = sizeof wc;
    wc.style = CS_HREDRAW | CS_VREDRAW;
    wc.lpfnWndProc = proc;
    wc.hInstance = GetModuleHandleW(NULL);
    wc.hCursor = LoadCursorW(NULL, MAKEINTRESOURCEW(32512));
    wc.lpszClassName = name;
    SetLastError(0);
    ATOM a = RegisterClassExW(&wc);
    printf("register %ls: atom=%u err=%lu\n", name, (unsigned)a,
           (unsigned long)GetLastError());
    return a != 0;
}

// 读客户区/外框/边框并打印（单位 = 像素，相对量不是屏幕坐标）。
static void dump_geometry(const char *tag, HWND hwnd) {
    RECT c, wr;
    POINT origin = {0, 0};
    memset(&c, 0, sizeof c);
    memset(&wr, 0, sizeof wr);
    GetClientRect(hwnd, &c);
    GetWindowRect(hwnd, &wr);
    ClientToScreen(hwnd, &origin);
    long cw = c.right - c.left, ch = c.bottom - c.top;
    long ww = wr.right - wr.left, wh = wr.bottom - wr.top;
    long bl = origin.x - wr.left;
    long bt = origin.y - wr.top;
    long br = wr.right - origin.x - cw;
    long bb = wr.bottom - origin.y - ch;
    printf("%s: client=%ldx%ld outer=%ldx%ld window_rect=(%ld,%ld)-(%ld,%ld) "
           "client_origin=(%ld,%ld)\n",
           tag, cw, ch, ww, wh, (long)wr.left, (long)wr.top,
           (long)wr.right, (long)wr.bottom, (long)origin.x, (long)origin.y);
    printf("%s: outer_minus_client=%ldx%ld\n", tag, ww - cw, wh - ch);
    printf("%s: border_l=%ld border_t=%ld border_r=%ld border_b=%ld\n",
           tag, bl, bt, br, bb);
}

int main(void) {
    printf("DISPLAY=%s\n", getenv("DISPLAY") ? getenv("DISPLAY") : "(unset)");
    printf("screen: cx=%d cy=%d\n",
           GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN));
    // 非客户区度量（= 窗口管理器/系统画标题栏+边框的尺寸）。
    int frm_x = GetSystemMetrics(SM_CXFRAME);
    int frm_y = GetSystemMetrics(SM_CYFRAME);
    int cap_y = GetSystemMetrics(SM_CYCAPTION);
    printf("metrics: SM_CXFRAME=%d SM_CYFRAME=%d SM_CYCAPTION=%d "
           "SM_CXMINTRACK=%d SM_CYMINTRACK=%d\n",
           frm_x, frm_y, cap_y,
           GetSystemMetrics(SM_CXMINTRACK), GetSystemMetrics(SM_CYMINTRACK));
    int want_w = 64, want_h = 48;

    if (!reg_class(L"QLBorderProbe", wndproc_minmax) ||
        !reg_class(L"QLBorderProbeCtl", wndproc_plain)) {
        printf("result=reg_fail\n");
        return 3;
    }

    RECT ar;
    SetRect(&ar, 0, 0, want_w, want_h);
    SetLastError(0);
    BOOL adj = AdjustWindowRectEx(&ar, WS_OVERLAPPEDWINDOW, FALSE, 0);
    int ow = ar.right - ar.left, oh = ar.bottom - ar.top;
    printf("adjust: rc=%d outer=%dx%d rect=(%ld,%ld)-(%ld,%ld) err=%lu\n",
           (int)adj, ow, oh, (long)ar.left, (long)ar.top,
           (long)ar.right, (long)ar.bottom, (unsigned long)GetLastError());
    printf("adjusted=%dx%d\n", ow, oh);
    int exp_l = frm_x, exp_t = frm_y + cap_y, exp_r = frm_x, exp_b = frm_y;
    printf("frame_x=%d\n", frm_x);
    printf("frame_y=%d\n", frm_y);
    printf("caption_y=%d\n", cap_y);
    printf("expected_border_l=%d expected_border_t=%d "
           "expected_border_r=%d expected_border_b=%d\n",
           exp_l, exp_t, exp_r, exp_b);

    // ---- 生产路径：WNDPROC 放开 WM_GETMINMAXINFO ----
    SetLastError(0);
    HWND hwnd = CreateWindowExW(0, L"QLBorderProbe", L"gfx winborder probe",
                                WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                                8, 8, ow, oh, NULL, NULL,
                                GetModuleHandleW(NULL), NULL);
    printf("create: hwnd=%p err=%lu\n", (void *)hwnd,
           (unsigned long)GetLastError());
    if (!hwnd) {
        printf("result=nodev\n");
        return 3;                 // 无显示会话（wine nodrv：0 + err=1400）
    }
    ShowWindow(hwnd, SW_SHOWNORMAL);
    UpdateWindow(hwnd);
    dump_geometry("overlapped", hwnd);

    RECT c, wr;
    POINT origin = {0, 0};
    GetClientRect(hwnd, &c);
    GetWindowRect(hwnd, &wr);
    ClientToScreen(hwnd, &origin);
    long cw = c.right - c.left, ch = c.bottom - c.top;
    long ww = wr.right - wr.left, wh = wr.bottom - wr.top;
    long bl = origin.x - wr.left, bt = origin.y - wr.top;
    long br = wr.right - origin.x - cw;
    long bb = wr.bottom - origin.y - ch;
    DWORD style = (DWORD)GetWindowLongW(hwnd, GWL_STYLE);
    // 机器可读摘要（判据脚本按 `key=value` 解析；带 tag 的 dump 留给人工）。
    printf("client=%ldx%ld\n", cw, ch);
    printf("outer=%ldx%ld\n", ww, wh);
    printf("border_l=%ld\n", bl);
    printf("border_t=%ld\n", bt);
    printf("border_r=%ld\n", br);
    printf("border_b=%ld\n", bb);
    printf("outer_minus_client=%ldx%ld\n", ww - cw, wh - ch);
    printf("style=0x%08lx\n", (unsigned long)style);
    printf("client_ok=%d\n", (cw == want_w && ch == want_h) ? 1 : 0);
    printf("outer_ok=%d\n", (ww == ow && wh == oh) ? 1 : 0);
    printf("caption_ok=%d\n",
           ((style & WS_CAPTION) == WS_CAPTION &&
            (style & WS_THICKFRAME) == WS_THICKFRAME) ? 1 : 0);
    printf("border_ok=%d\n",
           (bl == exp_l && bt == exp_t && br == exp_r && bb == exp_b) ? 1 : 0);
    int ok = (cw == want_w && ch == want_h && ww == ow && wh == oh &&
              bl == exp_l && bt == exp_t && br == exp_r && bb == exp_b);
    DestroyWindow(hwnd);

    // ---- 对照 1：同样尺寸、但 WNDPROC **不**处理 WM_GETMINMAXINFO ----
    // 本环境会被最小跟踪尺寸夹宽（客户区 111 而不是 64）；有 WM 的环境
    // 可能不夹。只打印事实，不参与 PASS 判定。
    SetLastError(0);
    HWND ctl = CreateWindowExW(0, L"QLBorderProbeCtl", L"gfx border control",
                               WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                               8, 8, ow, oh, NULL, NULL,
                               GetModuleHandleW(NULL), NULL);
    if (ctl) {
        ShowWindow(ctl, SW_SHOWNORMAL);
        UpdateWindow(ctl);
        dump_geometry("control_no_minmax", ctl);
        RECT cc;
        GetClientRect(ctl, &cc);
        long ccw = cc.right - cc.left, cch = cc.bottom - cc.top;
        printf("control_client=%ldx%ld control_clamped=%d\n", ccw, cch,
               (ccw != want_w || cch != want_h) ? 1 : 0);
        DestroyWindow(ctl);
    } else {
        printf("control_create=fail err=%lu\n", (unsigned long)GetLastError());
    }

    // ---- 对照 2：WS_POPUP 的客户区 = 外框 ----
    SetLastError(0);
    HWND pop = CreateWindowExW(0, L"QLBorderProbe", L"gfx popup control",
                               WS_POPUP | WS_VISIBLE,
                               8, 8, want_w, want_h, NULL, NULL,
                               GetModuleHandleW(NULL), NULL);
    if (pop) {
        dump_geometry("popup", pop);
        DestroyWindow(pop);
    }

    printf("result=%s\n", ok ? "ok" : "bad");
    return ok ? 0 : 4;
}
