# 13. 三端图形接口（AGFX）—— `std/gfx` / `std/gfx_win` / `std/x11` + `std/gfx_elf`

> 状态：v5.57（块 4 + 大窗口 present 分块 + 窗口标题 WM_NAME + 关闭语义
> WM_DELETE_WINDOW）。**win 端已实测出
> 像素；elf 端自 v5.56 在 Xvfb 下实测跑通（建窗 + PutImage → GetImage 像素证据）；
> arm64 端自 v5.56 块 4 起**也能编也能跑** —— `--target arm64` 产物经 qemu-aarch64
> + Xvfb，stdout 与 x86-64 **逐字节相同**（`tests/gfx_test.py` 的 [5]/[5b]/[5c]/[5d]）。
> 大窗口 present 自本版起**按行分块**（320x240 由 [7]/[7b] 实测）；elf/arm64 的
> **窗口标题（WM_NAME）**已接（建窗 + Map 后发 InternAtom + ChangeProperty，
> 独立 Python 客户端 GetProperty 读回，[8]）；elf/arm64 的**关闭语义**
> 也已接（v5.57：WM_PROTOCOLS/ATOM[] 协商，收到 ClientMessage 后
> `gfx_pump` 返回 1，独立 Python 客户端发包验证，[8b]）。逐条原始输出见
> [`../gfx/REPORT.md`](../gfx/REPORT.md)、
> [`../GFX-PRESENT-REPORT.md`](../GFX-PRESENT-REPORT.md)、
> [`../GFX-TITLE-REPORT.md`](../GFX-TITLE-REPORT.md)、
> [`../GFX-WMDELETE-REPORT.md`](../GFX-WMDELETE-REPORT.md)，本文只写**接口、
> 支持矩阵、诚实边界**。

## 1. 分层

```
std/gfx.qma        平台无关核心：句柄/画布语义、绘图原语、颜色、帧循环、
                   校验和。**零 syscall、零 @ffi、零平台分支。**
std/gfx_win.qma    win 后端：user32 + gdi32 via @ffi（--target win）
std/x11.qma        X11 协议编解码（纯函数）+ 裸 socket 传输（syscall）
std/gfx_elf.qma    elf / arm64 后端：把 std/x11 接进 std/gfx 的注入点
```

上层永远只 `import std.gfx`；平台差异通过**注入**进来（与 `std/sync`
的 park 注入是同一套范式，见 `std/sync.qma` 文件头）：

```quelmara
// 三端共用的业务代码（这段在 win / elf / arm64 上是同一份）
import std.gfx
...
gfx_clear(win, gfx_rgb(0, 0, 0))
gfx_fill_rect(win, 4, 4, 4, 4, gfx_rgb(255, 0, 255))
gfx_present(win)
```

后端装配（每个可执行文件只写一次）：

```quelmara
// --target win
import std.gfx_win
let win = gfx_win_open(64, 48, "GfxHello")

// --target elf / arm64
import std.gfx_elf
let win = gfx_elf_open(64, 48, "gfx", gfx_elf_env("DISPLAY"))
```

**为什么不是一份源码**：语言没有条件编译；`@ffi` 在 ELF 后端是声明期
硬失败、`syscall` 在 PE 后端也是声明期硬失败（`docs/02-language.md` §7）。
所以"装配"那两行只能分成两份夹具（`tests/gfx/gfx_hello.qma` /
`tests/gfx/gfx_hello_win.qma`），**绘图与判据部分逐行相同**。

## 2. 接口

### 2.1 核心（`std/gfx`，三端同一份）

| 函数 | 说明 |
|---|---|
| `gfx_open(w, h, title) -> int` | 开窗口，返回句柄（> 0）或**负错误码** |
| `gfx_width / gfx_height / gfx_stride / gfx_pixels` | 客户区几何 |
| `gfx_rgb(r,g,b) -> int` | 打包 0x00BBGGRR（低位 R，与 X11/GDI 的 32bpp 一致） |
| `gfx_red/green/blue(c)` | 拆包 |
| `gfx_clear(win, color)` | 清屏（只写 CPU 缓冲） |
| `gfx_pixel(win,x,y,c)` / `gfx_get_pixel(win,x,y)` | 画点 / 读点（越界裁掉） |
| `gfx_fill_rect(win,x,y,w,h,c)` | 填充矩形 |
| `gfx_line(win,x0,y0,x1,y1,c)` | 画线（Bresenham，端点含） |
| `gfx_circle(win,cx,cy,r,c)` | 画圆轮廓（中点画圆，八分对称） |
| `gfx_present(win) -> int` | 送到屏幕（X11 后端**按行分块**；win 后端整块 `StretchDIBits`） |
| `gfx_pump(win) -> int` | 处理挂起事件（1 = 收到关闭请求） |
| `gfx_readback(win) -> int` | **设备侧**像素读回进 CPU 缓冲 |
| `gfx_close(win) -> int` | 关窗 |
| `gfx_checksum(win) / gfx_checksum_rect(...)` | 缓冲校验和（像素证据用） |
| `gfx_set_backend(...)` / `gfx_has_backend()` / `gfx_backend()` | 注入点 |

错误码：`-1` 未注入后端、`-2` 后端初始化失败、`-3` 尺寸非法、
`-4` 句柄未打开、`-5` 像素回读失败。**后端失败一律返回负值**，
不会"返回 0 假装成功"。

### 2.2 win 后端（`std/gfx_win`）

`gfx_win_open(w,h,title)`、`gfx_win_client_w/h()`、`gfx_win_error()`、
`gfx_win_readback_dib(win)`（`GetDIBits` 行数）、`gfx_win_get_pixel(x,y)`、
`gfx_win_screen_w/h()`、`gfx_win_hwnd()`（真窗口句柄；0 = 回退屏幕 DC）。

v5.57 新增（标题 + 关闭语义的读回口）：`gfx_win_title_hex()`（`GetWindowTextW`
读回后按 UTF-16LE 字节打十六进制）、`gfx_win_title_len()`、
`gfx_win_title_set_rc()`（`SetWindowTextW` 的返回值）、`gfx_win_is_window()`
（`IsWindow`）、`gfx_win_destroy_count()`（`WM_DESTROY` 累计次数 = 真正
`DestroyWindow` 的次数）、`gfx_win_close_requested()` / `gfx_win_destroyed()`。

失败码：`-1` 无显示设备、`-4` `GetDC` 失败、`-8` 请求尺寸超过屏幕。

**形状说明（v5.58）**：**优先建真窗口，且默认是 `WS_OVERLAPPEDWINDOW`**
（真桌面上就是有标题栏/可拖拽边框的窗口）—— `RegisterClassExW`（自研类
`QuelmaraGfx` + 4 参数 `WNDPROC`，类名/标题走 UTF-16）→
`AdjustWindowRectEx(客户区 w×h)` 算外框 → `CreateWindowExW`
（`WS_OVERLAPPEDWINDOW | WS_VISIBLE`）→ `SetWindowTextW` →
`ShowWindow(SW_SHOWNORMAL)` → `UpdateWindow` → **`GetClientRect` 实测
客户区严格 w×h** → `GetDC(hwnd)`。`WNDPROC` 处理 `WM_GETMINMAXINFO`
（`ptMinTrackSize=1×1`），否则 wine 会把小窗口夹到最小跟踪尺寸（§4.4）。
绘图仍由 `std/gfx` 写 CPU 缓冲，`present` 用 `StretchDIBits` 贴到窗口 DC，
同一块位图也贴到内存 DC 供 `GetDIBits` 做设备侧像素证据。

**回退链（v5.58）**：overlapped 建窗失败、或建出来后 `GetClientRect`
实测不是 w×h → `DestroyWindow` 候选窗口、回滚它留下的状态位与 `WM_DESTROY`
计数 → 改 `WS_POPUP | WS_VISIBLE`（v5.57 形态，客户区天然严格 w×h）；
两条真窗口路径都失败才退回屏幕 DC。判定方法是**实测客户区**，不是
"探测有没有 WM"的启发式；回退分支只在本环境不成立的环境里启用
（本机实测 overlapped 一路通过，回退分支未触发，见 §4.4/§5.1）。

**真窗口失败才回退**：wine 在无图形驱动的会话里 `CreateWindowExW` 返回 0 /
`GetLastError()=1400`，此时退回 v5.55 的屏幕 DC 路径（`GetDC(NULL)` +
左上角 (8,8) 客户区），`gfx_win_hwnd()` 返回 0。两条路径的像素语义相同。
实测矩阵与原始错误码见 §4。

**标题与关闭语义（v5.57）**：真窗口建出来后调 `SetWindowTextW(hwnd, title16)`；
`title` 来自 `gfx_open(w,h,title)` 的 `str`，`_utf16_at` 做**完整 UTF-8 →
UTF-16 解码**（BMP 外按代理对拆、非法字节写 U+FFFD），所以中文/`é` 都逐码元
对得上。`gfx_pump` 是标准非阻塞消息循环：`PeekMessageW(PM_REMOVE)` →
`TranslateMessage` → `DispatchMessageW`，直到队列空；自研 `WNDPROC` 把
`WM_CLOSE` 记成**粘滞**关闭请求（返回 0，**不**让 `DefWindowProcW` 顺手销毁
窗口）、把 `WM_DESTROY` 记成销毁次数。于是关闭请求之后 `gfx_pump` 返回 1；
`gfx_close` 幂等 —— 后端 close 连调多次只真正 `DestroyWindow` 一次
（判据 [2d] 用 `gfx_win_destroy_count()` 证明：close 三连之后仍是 1）。

### 2.3 elf / arm64 后端（`std/x11` + `std/gfx_elf`）

`gfx_elf_open(w,h,title,disp)`、`gfx_elf_install(disp)`、`gfx_x11_error()`、
`gfx_elf_env(name)`（读环境变量）、`gfx_elf_socket_path(disp)`。

`std/x11` 的编码/解析全是纯函数（`x11_enc_*` / `x11_rd*`），不碰 socket；
传输层只用 `read/write/close/socket/connect` 五个系统调用（0/1/3/41/42），
`pump` 再额外用 `poll`（7）与 `recvfrom`（45），`gfx_elf_env` 用
`openat`（257）读 `/proc/self/environ`。这些编号在 x86-64 与 AArch64 上
相同 —— 所以 arm64 与 elf 共用同一份协议代码（前提是能编出来，见 §3/§5）。

**句柄与资源**：后端在 setup 里从 server 拿 `resource-id-base/mask`，
窗口/GC 的 id 由 `base | (seq & mask)` 派生（X11 1.0 §8.2）。**不能**用
固定 id —— 实测 server 会对越界 id 回 `IDChoice(14)`。

**窗口标题**：`gfx_elf_open` 的 `title` **生效**（v5.56）。建窗 + Map
之后依次发 `InternAtom("WM_NAME")`、`InternAtom("STRING")`、
`ChangeProperty(window, WM_NAME, STRING, format=8, title 字节)`；`title`
为空则**跳过**（窗口没有 WM_NAME）。编码器是 `std/x11` 的纯函数
`x11_enc_intern_atom` / `x11_enc_change_property`（长度口径：
InternAtom `2+pad4(name)/4`，ChangeProperty `6+pad4(nbytes)/4`）。
判据见 §3 的 [7] 与 §5 第 4 条。

**关闭语义（ICCCM `WM_DELETE_WINDOW`）**：v5.57 接通。建窗 + Map 之后
**无条件**（与标题是否为空无关）依次发
`InternAtom("WM_PROTOCOLS")`、`InternAtom("WM_DELETE_WINDOW")`、
`ChangeProperty(window, WM_PROTOCOLS, ATOM[], format=32, [WM_DELETE_WINDOW])`；
两个 atom id 存进后端私有槽（70/71），关闭标志在槽 72。`gfx_pump` 收到
`ClientMessage(message_type=WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)` 时置
关闭标志并**返回 1**（DestroyNotify 语义不变；Expose/MapNotify 仍然只读走
丢弃）。判据见 §3 的 [8b] 与 §5 第 7 条。

## 3. 三端支持矩阵（**以实测为准**）

| 项 | win（wine 10.0） | elf（Xvfb 320x200x24） | arm64（qemu-aarch64 + Xvfb） |
|---|---|---|---|
| 能编译 | ✅ rc=0 | ✅ rc=0 | ✅ rc=0（v5.56 块 4；此前报未实现 opcode 47/35） |
| 能开窗 | ✅ **有 X 会话时真窗口**（`CreateWindowExW` → hwnd≠0 → `GetDC(hwnd)`）；无 X 会话回退屏幕 DC（hwnd=0，见 §4/§5） | ✅ `CreateWindow` + `MapWindow`，`GetGeometry` 回 64×48 | ✅ 同 elf（X11 协议与架构无关；`gfx_elf_open` 实连 Xvfb） |
| 窗口标题 | ✅ **生效（v5.56 起）**：真窗口路径 `SetWindowTextW(hwnd,title)` 后 `GetWindowTextW` 读回按 UTF-16LE 逐字节等于传入 title（判据 [2d]：ASCII 与非 ASCII「gfx 窗口标题 57」都测；C 探针 [2e] 同口径含 `é`/中文）。✅ v5.58 起窗口是 `WS_OVERLAPPEDWINDOW`（样式含 `WS_CAPTION`/`WS_THICKFRAME`），但**本机无 WM，X server 不画标题栏**，"标题栏看得见"仍无视觉证据（§5.1） | ✅ `GetProperty` 读回 `wm_name_hex=67667820776d6e616d65203536`（= `gfx wmname 56`，STRING） | ✅ 同 elf：同一组十六进制字节（qemu-aarch64 实跑） |
| 关闭语义 WM_DELETE_WINDOW | ✅ **已接**：`PeekMessageW/TranslateMessage/DispatchMessageW` 最小消息循环；`WM_CLOSE` → 关闭位 → `pump` 返回 1 且**粘滞**（`pump_after_close=1`、`pump_again=1`），此时窗口**仍活着**（`is_window_after_close=1`、`destroy_count=0`）；`gfx_close` 幂等（close 三连后 `destroy_count` 仍 1）。判据 [2d] 用 `PostMessageW(hwnd,WM_CLOSE)` 注入（本环境无 WM，没有真实"点关闭"输入，见 §5.1） | ✅ `GetProperty(WM_PROTOCOLS)` 读回 `ATOM[]` 含 `WM_DELETE_WINDOW`；独立客户端发 ClientMessage 后 `gfx_pump` 返回 1（判据 [8b]） | ✅ 同 elf：`pump_close=1`/`close_requested=1`，stdout 与 x86-64 逐字节相同 |
| 客户区尺寸 | ✅ `client=64x48`（v5.58 overlapped 路径：`GetClientRect` 实测严格等于请求值；外框 72×82） | ✅ `client=64x48` | ✅ `client=64x48`（与 x86-64 逐字节相同） |
| 外框/边框（v5.58 新增） | ✅ `GetWindowRect`=72×82、`GetClientRect`=64×48，四边差值 = (4,30,4,4) = `SM_CXFRAME` / `SM_CYFRAME+SM_CYCAPTION` / `SM_CXFRAME` / `SM_CYFRAME`；qma 夹具 [2f]（qlmc）与 C 探针 [2g]（mingw）各自独立取证。⚠️ 非客户区是 user32 的**计算值**，本机无 WM → X 层不绘制装饰，见 §5.1 | —（X11 端没有"外框/边框"概念，窗口尺寸即客户区） | — |
| 清屏/画点/线/圆 | ✅（CPU 缓冲） | ✅（CPU 缓冲） | ✅（CPU 缓冲；`mem_zero` 走 A64 内联 8B 循环） |
| present 到设备 | ✅ `StretchDIBits` | ✅ `PutImage`（ZPixmap 24bpp；大窗口按行分块） | ✅ 同 elf（X11 协议与架构无关） |
| 大窗口 present（320x240 = 76800 像素 > 65529/请求） | 🟡 未测（本任务只改 X11 路径） | ✅ 按行分 2 块（204 + 36 行，每块 ≤ 65529 像素）；`present=0`、整窗 `cpu_cs == dc_cs == 88660037`（旧实现 `-4`） | ✅ **同一组数字**（stdout 与 x86-64 逐字节相同） |
| 设备侧像素证据 | ✅ 内存 DC 的 `GetDIBits`：`dc_cs == cpu_cs == 3375135557` | ✅ X server 的 `GetImage`：`dc_cs == cpu_cs == 3375135557`，`pix=16711935`(0x00FF00FF) | ✅ **同一组数字**：`cpu_cs == dc_cs == 3375135557`、`pix=16711935`、`mismatch=false` |
| 屏幕可见像素 | ✅ 真窗口 DC 的 `GetPixel(4,4)=16711935`（0x00FF00FF）；回退屏幕 DC 上仍 `CLR_INVALID` | 🟡 未单独验证（窗口已 Map；`pump` 实测收到 MapNotify/Expose）；判据是 server `GetImage` | 🟡 同 elf（判据是 server `GetImage`，不做截图级验证） |
| 无显示/socket → 明确失败 | ⚠️ `gfx_win_open` 回退屏幕 DC 仍 `rc=0`（判据 [2b] 记 SKIP）；但 `CreateWindowExW` 本身返回 `0` + `GetLastError()=1400`（§4 原始输出） | ✅ `rc=1` + `gfx: x11 connect failed (code=-1 err=-1)`，用时 0.00s，不死等 | ✅ 同 elf（`DISPLAY=:199` → rc=1 + 同一诊断） |

判据脚本一次真实运行（`GFX_QLMC=<native qlmc> python3 tests/gfx_test.py`）：
**25 PASS / 0 FAIL / 1 SKIP**（SKIP = win 无显示不可复现，写原因）；其中
`[2]` 是回退屏幕 DC 路径（无 DISPLAY，`hwnd=0`）、`[2c]` 是 Xvfb + 独立
轻量前缀下的**真窗口判据**（`hwnd≠0`、`client=64x48`、样式含
`WS_OVERLAPPEDWINDOW`/`WS_CAPTION`、`title_hex` 逐字节、`screen_pix=16711935`）；`[2d]` 是
**标题 + 关闭消息循环**（`title_hex` 与 Python 侧 `encode("utf-16-le").hex()`
逐字节相同；`PostMessageW(WM_CLOSE)` → `pump 1/1` 粘滞；close 三连后
`destroy_count` 仍 1）、`[2e]` 是**同一环境的 C 探针**校准
（`tests/gfx/win_title_probe.c`，不经过 qlmc/std）；`[2f]` 是 **overlapped
客户区/外框/边框**（`tests/gfx/gfx_winborder.qma` 自己调 user32：
`GetClientRect` 严格 64×48、实际外框 == `AdjustWindowRectEx` 预测 72×82、
四边差值 == 非客户区度量、样式含 `WS_CAPTION`）、`[2g]` 是**同一组几何的
C 探针**（`tests/gfx/win_border_probe.c`，含"不处理 `WM_GETMINMAXINFO`"
对照组，记录 wine 的最小跟踪尺寸夹取）；`[8]` 是
窗口标题 WM_NAME（elf/arm64 各一次，独立 Python 客户端 GetProperty 读回）；
另有
[6]/[6b]/[6c]/[6d]/[6e] 是绘图原语扩面（clear/fill_rect/line/circle 的
三端 CPU 校验和、elf/arm64 设备侧 GetImage 校验和、独立 Python 参考对拍）；
`[7]/[7b]` 是大窗口分块 present（320x240 分 2 块；整窗 CPU/设备校验和、
两端 stdout 都对上；负向对拍见 §5.9 与 `docs/reports/GFX-PRESENT-REPORT.md`）；
`[4b]` 是与 qlmc/std 无关的**纯 Python X11 客户端对拍**（`tests/gfx/x11_probe.py`），
`[5]/[5b]/[5c]/[5d]` 是 arm64 的四条判据（与 x86 逐字节、像素证据、负向、协议编码）；
`[7]` 是窗口标题：elf 与 arm64 各一次，独立 Python 客户端
（`tests/gfx/x11_wmname.py`）用 `GetProperty(WM_NAME)` 从 X server 读回，
逐字节等于传入 title，另测空标题时窗口没有 WM_NAME。
`[8b]` 是关闭语义：独立 Python 客户端（`tests/gfx/x11_close.py`）从
X server 读回 `WM_PROTOCOLS` 属性（ATOM[]、format=32、含 WM_DELETE_WINDOW）
后按 ICCCM 发 ClientMessage；ELF 与 arm64 夹具的 `gfx_pump` 均返回 1
（`pump_close=1`/`close_requested=1`，rc=0），两端 stdout 逐字节相同，
空标题端同样成立。

## 4. win 端真窗口实测口径（v5.57 修正，别再踩）

**结论：`GetLastError()=1400` 是"这个 wine 会话没有图形驱动"的环境限制，
可以绕过 —— 只要有 X server（Xvfb 即可）且 wine 会话是在有 `DISPLAY` 时
创建的。** 真窗口路径已接进 `std/gfx_win`（`CreateWindowExW` →
`GetDC(hwnd)` → `StretchDIBits`），旧的屏幕 DC 路径保留为回退。

### 4.1 实验矩阵（每项都是真实命令 + 原始输出）

环境：wine-10.0（Ubuntu 重打包）、Xvfb `:88` = 320x200x24、mingw
`x86_64-w64-mingw32-gcc`（C 探针源码 `tests/gfx/win_probe.c`）、
`WINEDEBUG=-all`。各组都用**独立轻量前缀**（`drive_c` 软链到默认前缀 +
复制注册表）避免别的 wine 会话干扰（原因见 §4.2）。

| # | 命令 | `CreateWindowExW` | `GetLastError` | 判定 |
|---|---|---|---|---|
| A | `env -u DISPLAY wine win_probe.exe`（独立前缀、无会话） | `0` | `1400 (0x578)` | 无显示驱动 → nodrv |
| C | `WINEPREFIX=… DISPLAY=:88 wine win_probe.exe`（会话清掉后） | `0x1005a` | `0` | **真窗口** |
| D | 先 `wine explorer /desktop=gfx,320x200`，再单独跑 exe | `0x1007c` | `0` | 虚拟桌面里同样建真窗口 |
| E1 | `WINEDLLOVERRIDES=winex11.drv=b DISPLAY=:88 …` | `0x20082` | `0` | 强制 builtin 驱动正常 |
| E2 | `WINEDLLOVERRIDES=winex11.drv=d DISPLAY=:88 …` | `0` | `1400 (0x578)` | 禁用 `winex11.drv` → 复现 1400 |
| A′ | 同一前缀先跑无 DISPLAY 的 A，再立刻跑 C | `0` | `1400 (0x578)` | 会话被 nodrv 桌面"粘住" |

原始输出（节选；完整日志见 `docs/reports/GFX-WIN-REPORT.md` §2）：

```text
# A（无 DISPLAY）
DISPLAY=(unset)
screen: cx=1024 cy=768
RegisterClassExW: atom=49188
CreateWindowExW: hwnd=0000000000000000
CreateWindowExW: err=1400 (0x578)

# C（独立前缀 + DISPLAY=:88）
DISPLAY=:88
screen: cx=320 cy=200
RegisterClassExW: atom=49196
CreateWindowExW: hwnd=000000000001005a
CreateWindowExW: err=0 (0x0)
client: 64x48
GetDC(hwnd): 000000000b01004c
StretchDIBits: rows=48
GetPixel(4,4): 0x00FF00FF
```

### 4.2 结论

* `1400`（`ERROR_INVALID_WINDOW_HANDLE`）**不是 qlmc 的 ABI/结构体问题**：
  mingw C 探针在同样条件下同样 1400；`WINEDLLOVERRIDES=winex11.drv=d` 也能
  在**有 DISPLAY** 时复现它 —— 它等于"这个进程没有图形驱动"。
* **可以绕过**：Xvfb（或任何 X server）+ 有 `DISPLAY` 的 wine 会话，真窗口
  完全可用（客户区 64×48、`GetDC(hwnd)`、`StretchDIBits` 48 行、窗口 DC 的
  `GetPixel = 0x00FF00FF`）。
* `wine explorer /desktop=gfx,320x200` **不是**绕过手段本身：它同样需要 X
  server；有 X 时它能建出 320x200 的虚拟桌面（`xwininfo` 可见
  `"gfx - Wine Desktop" 320x200`），桌面里/外的 exe 都能建真窗口。
* 真正会"粘住"的是 **wineserver 会话**：同一前缀先在无显示下建了会话
  （nodrv 桌面），后续带 DISPLAY 的进程也只会拿到 1400，直到该会话消失。
  判据脚本用独立轻量前缀（自己的 wineserver 会话）规避；手工复跑时用
  `WINEPREFIX=… wineserver -k` 或换前缀。

### 4.3 判据脚本怎么接的

`tests/gfx_test.py` 的 **[2c]**：起 Xvfb + 建独立轻量前缀
（`make_win_prefix`：`drive_c` 软链到默认前缀、复制注册表），要求
`hwnd≠0`、客户区 64×48、样式含 `WS_OVERLAPPEDWINDOW`/`WS_CAPTION`、
标题读回逐字节正确，且 `screen_pix=16711935`（从**窗口 DC** 逐点读回的品红）。
**[2f]** 用 qma 夹具 `tests/gfx/gfx_winborder.qma` 自己声明 user32 FFI，
读回客户区/外框/边框/样式/标题（期望值由 Python 侧从系统度量推导）；
**[2g]** 用 mingw C 探针 `tests/gfx/win_border_probe.c` 在同一环境复算同一
组几何关系，并留"不处理 `WM_GETMINMAXINFO`"的对照组（§4.4）。
**[2]** 仍用无 DISPLAY 的默认前缀跑回退屏幕 DC 路径（`hwnd=0`），确保没有
X 的环境也 PASS。两条都真跑，不互相顶替。

### 4.4 overlapped 外框：v5.57"装饰/客户区计算不正常"的真正原因（v5.58 定位）

v5.57 的 C 探针记录过"请求 64×48 的 `WS_OVERLAPPEDWINDOW` 得到客户区
111×14"，当时归因为"无 WM 时装饰计算不正常"，于是把窗口定成 `WS_POPUP`。
v5.58 用新探针 `tests/gfx/win_border_probe.c` 复现并把根因拆成两个：

1. `CreateWindowExW` 的 w/h 是**外框**尺寸，不是客户区 —— 不换算就少了
   非客户区的 8/34 像素；
2. wine 对 overlapped 窗口套用**最小跟踪尺寸**：本机
   `SM_CXMINTRACK=119` / `SM_CYMINTRACK=34`，请求外框 64×48 会被夹成
   119×48（客户区 111×14）；宽度被夹才是 111 的来源。

在 `WNDPROC` 里处理 `WM_GETMINMAXINFO`（`ptMinTrackSize = 1×1`）后夹取
消失。实测矩阵（Xvfb 320x200x24，无 WM）：

| 实验 | 请求 | `GetClientRect` | `GetWindowRect` | 结论 |
|---|---|---|---|---|
| A 不调整外框、不处理 minmax | 64×48（外框） | 111×14 | 119×48 | 宽度被 `SM_CXMINTRACK` 夹 |
| B `AdjustWindowRectEx`、不处理 minmax | 72×82（外框） | 111×48 | 119×82 | 高度恢复、宽度仍被夹 |
| C `AdjustWindowRectEx` + 处理 `WM_GETMINMAXINFO` | 72×82（外框） | **64×48** | **72×82** | **采用（v5.58 生产路径）** |
| D `WS_POPUP`（v5.57 形态） | 64×48 | 64×48 | 64×48 | 回退保底 |
| E C 同尺寸、但 WNDPROC 不处理 minmax | 72×82 | 111×48 | 119×82 | 对照；[2g] 打印 `control_clamped=1` |

C 的非客户区四边：l=4、t=30、r=4、b=4，分别等于
`SM_CXFRAME=4`、`SM_CYFRAME+SM_CYCAPTION=30`、`SM_CXFRAME=4`、
`SM_CYFRAME=4` —— **`GetWindowRect - GetClientRect` 的差值就是边框/
标题栏**，两个判据（[2f]/[2g]）各自独立算一遍。

复跑：

```bash
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_border_probe.exe \
    tests/gfx/win_border_probe.c -lgdi32 -luser32
DISPLAY=:90 WINEPREFIX=<独立前缀> wine /tmp/win_border_probe.exe
# 期望 client=64x48 / outer=adjusted=72x82 / border 与非客户区度量相等 / result=ok
wine build/qlmc.exe build tests/gfx/gfx_winborder.qma --target win -o /tmp/winborder.exe
DISPLAY=:90 WINEPREFIX=<独立前缀> wine /tmp/winborder.exe
# 期望同上 + style 含 WS_CAPTION/WS_THICKFRAME + title_hex 逐字节
```

**仍未验证**：有真实 WM 的桌面（本机没装 WM）。真桌面上标题栏/边框由 WM
绘制，本路径给出的样式/外框/客户区关系应当被 WM 接受；但"装饰真的画出来"
没有本机视觉证据（§5.1）。这也意味着 §5.1 的"回退到 `WS_POPUP`"分支在本机
**未触发**：本环境 C 一路通过；触发条件是 `GetClientRect` 实测不等于请求值
（例如别的桌面策略改写外框），此时 [2f] 的样式断言会红 —— 不会假绿。

**回退分支演练（v5.58，只在工作副本里临时改、没有提交）**：把
`WM_GETMINMAXINFO` 处理临时关掉（等价于"overlapped 客户区被改写"），
overlapped 候选窗口的 `GetClientRect` 立刻变成 111×48 → 后端销毁候选、
把 `GW_STATE`/`GW_DESTROY_CNT` 回滚到创建前的值、改走 `WS_POPUP`。
实测：`gfx_hello_win` 仍 `client=64x48`、`hwnd≠0`、标题逐字节、窗口 DC
品红；`style=0x94000000`（`WS_POPUP|WS_VISIBLE`，[2f] 会据此判红 —— 正是
"没做成 overlapped 就不许假绿"的闸门）；`gfx_title_win` 的 `pump`/close
幂等/`destroy_count_final=2` 全部与生产分支相同。第一次演练还暴露过
"回滚时把累计销毁计数清零"的 bug（第二个窗口的 `destroy_count_final`
少 1），已修成恢复创建前的值。

## 4b. X11 协议层实测口径（v5.56 修正，别再踩）

v5.55 的 elf 端失败**全部**在这张表里，不是 qlmc 的内存写路径。证据见
`gfx/REPORT.md`（纯 Python X11 客户端 + `strace -xx` 抓产物字节）。

| 项 | 正确值 | v5.55 错在哪 |
|---|---|---|
| CreateWindow `length` | `8 + n_vals`（**含** 4 字节头） | 把 title 也算进来 → 10 字；实际请求体 40 字节里含 title |
| CreateWindow 名字 | **协议里没有名字字段**（标题走 `ChangeProperty(WM_NAME)`） | 把 title 字节写进请求体尾部 |
| SelectInput | `ChangeWindowAttributes`（opcode **2**）+ `CWEventMask(0x800)` | 用 opcode 43（实为 `GetInputFocus`）→ `BadLength(16)` |
| 资源 id | `resource-id-base \| (自选 & resource-id-mask)`，Xvfb 实测 base=`0x200000` | 固定 `0x00100000` 起 → `IDChoice(14)` |
| CreateWindow value-mask | `CWBackPixel=0x2` | 写成 `0x800`（那是 `CWEventMask`），背景实际没设 |
| GetImage Reply 数据量 | Reply 头 32 字节定长，数据 = `reply.length * 4` | 读 `p+20`（不存在的 size 字段）恒 0 |
| PutImage 像素流 | `std/gfx` 8 字节/像素 → 逐像素取低 4 字节的连续 BGRX | 直接 `mem_copy` 4 字节/像素 → 像素错位 |
| Setup 的 Screen 偏移 | `32 + pad4(vendor_len) + n_formats*8` | 硬编码 `28+24`，只在 Xvfb vendor=20 时巧合正确 |
| ChangeProperty 请求头 | 24 字节 = 6 字：`format` 之后 3 pad + **`data_len(4)`（偏移 20）**，数据从 `+24` 起 | 第一版把 `+20` 当 pad（写 0）→ server 按 `data_len=0` 校验请求长度 → `BadLength(16)`，后续请求错位 |
| ClientMessage 字段偏移 | `+0 type(33)` `+1 format` `+2 seq` `+4 window` `+8 message_type` `+12 data[0..4]`（每个 CARD32） | `std/x11` 旧解析把 message_type 读成 `+4`（那是 window）—— 该函数此前无调用点，v5.57 接关闭判据时修正（`x11_ev_client_type`） |
| `WM_DELETE_WINDOW` 协商 | `ChangeProperty(window, WM_PROTOCOLS, type=ATOM(4), format=32, nitems=1, data=WM_DELETE_WINDOW)` | v5.56 前**完全没做**：窗口没有 WM_PROTOCOLS 属性，`gfx_pump` 也不可能收到关闭消息 |
| 投递 ClientMessage | `SendEvent(opcode 25, propagate=0, length=11, event-mask=0)` + 32 字节 ClientMessage；event-mask=0 = 投给**创建窗口的客户端**（X11 1.0 §11.2） | 判据脚本（`tests/gfx/x11_close.py`）用这一形态，不需要客户端额外订阅（ClientMessage 也不是可订阅事件） |
| 单请求长度 | ≤ 65535 字（未启用 BIG-REQUESTS）；PutImage **单请求** ≤ 65529 像素 → present 按行分块（320 列 → 204 行 = 65280 像素/块） | 未检查，大图会写穿 256 KiB I/O 缓冲；v5.56 前单块硬上限 65529，320x240 直接返回 `-4` |

## 5. 诚实边界（**没做到 / 没实测**）

1. **win 端真窗口只在"有 X 会话"时成立**（v5.57）：无 X server 时
   `CreateWindowExW` 仍返回 0 + `GetLastError()=1400`，此时后端回退屏幕
   DC 路径（`gfx_win_hwnd()=0`）。有 X 时自 **v5.58** 起真窗口是
   `WS_OVERLAPPEDWINDOW`（标题栏/可拖拽边框样式）：`AdjustWindowRectEx`
   算外框、`WM_GETMINMAXINFO` 放开最小尺寸、`ShowWindow(SW_SHOWNORMAL)` +
   `UpdateWindow`，最后 `GetClientRect` **实测客户区严格 w×h** 才接受。
   **边界（没做到 / 没实测）**：本机**没有窗口管理器**，X server 不会画
   标题栏/边框（非客户区由 WM 画），所以"标题栏看得见"仍**没有视觉证据**；
   判据止于 `GetWindowRect - GetClientRect = (4,30,4,4)`（user32 的
   **计算值**，与 `SM_CXFRAME`/`SM_CYFRAME`/`SM_CYCAPTION` 一致）+ 样式含
   `WS_CAPTION`/`WS_THICKFRAME`。真桌面（有 WM）下同一路径应显示系统装饰，
   本任务**没有在真 WM 下实测**（机器上没装 WM）。
   **回退**：建窗失败或客户区实测不是 w×h → 销毁候选窗口、回滚状态位与
   `WM_DESTROY` 计数，改 `WS_POPUP`（v5.57 形态）；两条真窗口路径都失败
   才回退屏幕 DC。判定方法是**建窗后 `GetClientRect` 实测**（不是探测
   "有没有 WM"的启发式）；本机 overlapped 一路通过，回退分支**未触发**
   （触发时 [2f] 的样式断言会红，所以不会假绿）。**v5.57 起 `gfx_pump`
   有最小消息循环**（`WM_CLOSE` → 返回 1，粘滞；`gfx_close` 幂等），
   但本环境没有 WM，也就没有"用户点右上角关闭"的真实输入 —— 关闭判据用
   `PostMessageW(hwnd, WM_CLOSE)` 注入（与 WM 发给窗口的是同一条消息，
   C 探针 `tests/gfx/win_title_probe.c` 与 qma 夹具都这么注入）。
2. **win 端屏幕可见性只到"窗口 DC 像素"级**：真窗口路径 `GetPixel(hwndDC,
   4, 4)=0x00FF00FF` 是实测的（窗口已 Map/Show），但**没有做截图级验证**
   （无 WM/合成器）；"用户肉眼能看见"仍无证据。回退屏幕 DC 路径的
   `GetPixel(screenDC)` 在本环境恒 `CLR_INVALID`。
3. **win 端"无显示设备 → 明确失败"的负向判据仍未复现**：`DISPLAY=""` 时
   `gfx_win_open` 回退屏幕 DC 仍 `rc=0`（这条在 `gfx_test.py` 记 SKIP，不是
   PASS）。不过 v5.57 有了更直接的原始证据：`CreateWindowExW` 本身返回
   `0` + `GetLastError()=1400`（§4.1 A 组），以及禁用 `winex11.drv` 能复现
   同一错误（§4.1 E2 组）。
4. **elf / arm64 标题已接（WM_NAME，v5.56）**：`gfx_elf_open` 的 `title`
   不再"收了不用"—— 建窗 + Map 之后发 `InternAtom(WM_NAME)`、
   `InternAtom(STRING)`、`ChangeProperty(WM_NAME, STRING, format=8)`；
   空标题按约定跳过（窗口没有 WM_NAME）。判据（§3 [8]）：elf 与
   qemu-aarch64/arm64 各一次，由**独立纯 Python X11 客户端**
   （`tests/gfx/x11_wmname.py`，不 import qlmc/std）向 X server 发
   `QueryTree` + `GetProperty(WM_NAME)`，读回字节必须与传入 title
   **逐字节相同**（实测 `wm_name_hex=67667820776d6e616d65203536` =
   `gfx wmname 56`，type=STRING/format=8）；空标题端实测 `absent=True`。
   **边界（未做到）**：只设 ICCCM 的 `WM_NAME`（STRING），**没有**设 EWMH 的
   `_NET_WM_NAME`（UTF8_STRING）；本环境没有窗口管理器，所以"标题栏真的显示
   出来"**没有视觉证据**，判据止于 X server 的属性值。标题长度 > 65500 字节
   时显式返回 `X11_ERR_TOO_BIG(-4)`（不写穿 I/O 缓冲），没有做超长标题的
  截断/分段（未实测该负向）。**win 后端的 `title` v5.57 起生效**（真窗口路径
   `SetWindowTextW`，`GetWindowTextW` 读回逐字节相同，判据 [2d]/[2e]）；
   v5.58 起窗口有 `WS_CAPTION`（overlapped 路径），但本机无 WM → X server
   不画标题栏，所以"标题栏真的显示出来"仍无视觉证据，判据止于窗口文本 +
   样式位；超长标题（UTF-16 > 32k 码元）未测。
5. **elf 端只支持默认 visual/depth**：直接采用 setup 里 root 的
   visual/depth（本环境 24bpp TrueColor）。8/16/32bpp 或非默认 visual 的
   选择、colormap 协商**没做**。
6. **elf 端屏幕可见像素未单独验证**：判据是 server 侧 `GetImage`（X server
   是裁判），没有做"root window GetImage / 截图"级别的可见性验证。
   窗口已成功 Map，`pump` 实测收到 MapNotify/Expose。
7. **elf / arm64 关闭语义已接（`WM_DELETE_WINDOW`，v5.57）**：建窗 + Map
   之后**无条件**发 `InternAtom(WM_PROTOCOLS)`、
   `InternAtom(WM_DELETE_WINDOW)`、
   `ChangeProperty(WM_PROTOCOLS, ATOM[], format=32)`；`gfx_pump` 收到
   `ClientMessage(message_type=WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)`
   时置关闭标志并返回 1（幂等；DestroyNotify 语义不变）。判据（§3 [8b]）：
   独立纯 Python X11 客户端（`tests/gfx/x11_close.py`，不 import qlmc/std）
   先从 server 用 `GetProperty(WM_PROTOCOLS)` 读回属性（实测
   `wm_protocols_hex=e8000000` = `WM_DELETE_WINDOW` atom `0xe8`，type=ATOM、
   format=32），再按 ICCCM 发 ClientMessage；`tests/gfx/gfx_close.qma` 在
   elf 与 qemu-aarch64 arm64 上各跑一次，两端 stdout 逐字节相同
   （`opened=1` / `pump_close=1` / `close_requested=1` / `close=0`，rc=0），
   空标题端同样成立（关闭协商不依赖 WM_NAME 分支）。**边界（未做到 /
   未验证）**：本环境**没有窗口管理器**，"用户真的点了标题栏关闭按钮"
   没有视觉证据（判据用独立客户端模拟 WM 的 `SendEvent(event-mask=0)`，
   投给创建窗口的客户端）；`WM_DELETE_WINDOW` 之外的其它 WM_PROTOCOLS
   （如 `WM_TAKE_FOCUS`）没做；收到关闭消息后**不会自动 exit** ——
   由调用方决定（`gfx_close` 仍然只 FreeGC + 关连接，不发 DestroyWindow）。
8. **arm64 端已接入判据**（v5.56 块 4）：`--target arm64` 的 gfx_hello 在
   qemu-aarch64 + Xvfb 下与 x86-64 输出逐字节相同。**仍未实现**的部分在 qlmc
   的 A64 后端本身：f64（块 7）、线程 spawn/join（块 8）、SIMD（块 9）、
   字符串转数/网络相关运行库 —— 用到它们的程序仍是**编译期点名拒绝**
   （不是静默错编）。
9. **elf 端 present 的请求长度边界是"按行分块"，不是"无上限"**：单次
   PutImage 仍受 16 位 `length` 限制（头 6 字 + 每像素 1 字 → 65529 像素），
   且本版**没启用 BIG-REQUESTS**。`_bk_present` 现在按行切块
   （每块行数 = 65529 / 宽；320 列 → 204 行 = 65280 像素/块），每块带自己的
   `dst_y`，最后一次 `GetGeometry` 往返同步。于是 320x240（76800 像素）
   present 返回 0、整窗 `cpu_cs == dc_cs == 88660037`（[7]/[7b]）；
   对照：master 的旧实现对同一 320x240 窗口 `present=-4`（原始输出见
   `docs/reports/GFX-PRESENT-REPORT.md` §3）。分块大小按 16 位 `length` 字段算
   （65529 像素），**没有**再按 setup 里 server 报的 `max-request-length`
   收敛 —— Xvfb 报 65535 字，与这个假设一致；advertise 更小上限的
   server 未被覆盖。**仍未验证/未做**：把窗口放到屏幕外
   （本判据用 640x480 屏装 320x240 窗口，窗口完全在屏内）、极大窗口的
  整窗打包内存峰值（present 仍先把整窗打成 4 字节/像素缓冲）、非 24bpp、
   用 BIG-REQUESTS 发 >65529 像素的单请求、win 端大窗口。
10. **没有做的功能**：光标/键盘事件、字体/文本、缩放、双缓冲、多窗口、
   X11 授权（`~/.Xauthority`；setup 用空认证，需要授权的 server 连不上）。

## 6. 判据怎么复跑

```bash
python3 tests/gfx_test.py      # 全部判据，缺 Xvfb/wine 时 SKIP 不 FAIL
python3 tests/gfx/x11_probe.py --display :99   # 独立裁判（纯协议，不经过 qlmc）
python3 tests/gfx/x11_probe.py --display :99   # 独立裁判（纯协议，不经过 qlmc）
python3 tests/gfx/x11_wmname.py --display :99 --expect "gfx wmname 56"  # 标题读回
python3 tests/gfx/x11_wmname.py --display :99 --absent                 # 空标题跳过
# 关闭语义：先编夹具（保持窗口 + pump 循环），再让独立客户端读 WM_PROTOCOLS
# 并投 ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)
wine build/qlmc.exe build tests/gfx/gfx_close.qma --target elf -o /tmp/gfx_close
chmod +x /tmp/gfx_close
DISPLAY=:99 /tmp/gfx_close & python3 tests/gfx/x11_close.py --display :99
# 期望：window=0x... contains_wm_delete=True → sent=1 → window_gone=1；
#       夹具 stdout：opened=1 / pump_close=1 / close_requested=1 / close=0
# win 真窗口对照探针（mingw C，不经过 qlmc/std）
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_probe.exe tests/gfx/win_probe.c -lgdi32 -luser32
env -u DISPLAY wine /tmp/win_probe.exe             # 期望 hwnd=0 err=1400
Xvfb :90 -screen 0 320x200x24 & DISPLAY=:90 wine /tmp/win_probe.exe  # 期望 hwnd≠0
# win 标题 + 关闭消息循环对照探针（v5.57；[2e] 就是它）
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_title_probe.exe \
    tests/gfx/win_title_probe.c -lgdi32 -luser32
DISPLAY=:90 wine /tmp/win_title_probe.exe   # 期望 title1/title2 match=1、
                                            # pump_after_close=1、destroy_twice=0
# win 标题 + 关闭消息循环的 qlmc 夹具（[2d]；需要真窗口环境，见下面的注意事项）
wine build/qlmc.exe build tests/gfx/gfx_title_win.qma --target win -o /tmp/title_win.exe
DISPLAY=:90 wine /tmp/title_win.exe         # 期望 title_hex == title 的 UTF-16LE hex
# win overlapped 外框 / 客户区（v5.58；[2f]/[2g]）
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_border_probe.exe \
    tests/gfx/win_border_probe.c -lgdi32 -luser32
DISPLAY=:90 wine /tmp/win_border_probe.exe  # 期望 client=64x48 / outer=72x82 /
                                            # border=(4,30,4,4) / result=ok
wine build/qlmc.exe build tests/gfx/gfx_winborder.qma --target win -o /tmp/winborder.exe
DISPLAY=:90 wine /tmp/winborder.exe         # 期望同一组几何 + style 含
                                            # WS_CAPTION/WS_THICKFRAME
```

脚本把每条命令（编译、运行、负向、独立对拍）的 rc / stdout / stderr 原样打印，并汇总
`PASS/FAIL/SKIP`。`gfx/REPORT.md` 是同一脚本的一次真实运行记录。
win 端（v5.57 起）：`[2]` 判回退屏幕 DC 路径，`[2c]` 判 Xvfb + 独立轻量
前缀下的真窗口（`hwnd≠0`、`client=64x48`、样式含 `WS_CAPTION`、
`screen_pix=16711935`）；v5.57 追加 `[2d]`（标题
逐字节读回 + `WM_CLOSE` → pump=1 + close 幂等，用 `gfx_win_destroy_count()`
取证）与 `[2e]`（同一环境的 mingw C 探针校准；缺 mingw 时 SKIP）；v5.58
追加 `[2f]`（qma 夹具用 user32 原始调用读回客户区/外框/边框/样式）与
`[2g]`（mingw C 探针复算同一组几何关系 + 最小跟踪尺寸对照组）。**注意**：wine 的图形
驱动绑定在 wineserver 会话上；手工复跑真窗口时若机器上已有"无显示会话"，
先 `WINEPREFIX=<你的前缀> wineserver -k`（或用脚本的独立前缀），否则
`CreateWindowExW` 仍会 1400（§4.2）。
arm64 那一条（v5.56 块 4 起）：不再是 SKIP —— `[1b]` 判"能编"，`[5]/[5b]/
[5c]/[5d]` 判"能跑 + 与 x86-64 逐字节相同 + 负向明确失败 + 协议编码相同"。
大窗口那一条（v5.56 增量）：`[7]` 判 320x240 分块 present（`present=0` +
整窗 `cpu_cs == dc_cs` + 跨块缝/第 2 块的像素探针），`[7b]` 判 arm64 与
x86-64 的 stdout 逐字节相同。夹具是 `tests/gfx/gfx_bigwin.qma`，Xvfb 用
640x480x24；缺 Xvfb / qemu-aarch64 时记 SKIP 并写原因。
