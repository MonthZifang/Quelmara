# 13. 三端图形接口（AGFX）—— `std/gfx` / `std/gfx_win` / `std/x11` + `std/gfx_elf`

> 状态：v5.55 首版。**win 端已实测出像素；elf 端编译通、协议握手通、
> 建窗在服务端被拒（BadMatch），像素证据未达成；arm64 端被 qlmc 的 A64
> 发射层拒绝。** 逐条证据见 [`../gfx/REPORT.md`](../gfx/REPORT.md)，
> 本文只写**接口、支持矩阵、诚实边界**。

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
| `gfx_present(win) -> int` | 整块送到屏幕 |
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
`gfx_win_screen_w/h()`。

失败码：`-1` 无显示设备、`-4` `GetDC` 失败、`-8` 请求尺寸超过屏幕。

**形状说明**：本版**不建 HWND**，而是拿屏幕设备上下文（`GetDC(NULL)`）
当客户区（左上角 (8,8)）。原因见 §4「wine 的窗口创建通路」——那是本环境的
实测事实，不是设计偏好。

### 2.3 elf / arm64 后端（`std/x11` + `std/gfx_elf`）

`gfx_elf_open(w,h,title,disp)`、`gfx_elf_install(disp)`、`gfx_x11_error()`、
`gfx_elf_env(name)`（读环境变量）、`gfx_elf_socket_path(disp)`。

`std/x11` 的编码/解析全是纯函数（`x11_enc_*` / `x11_rd*`），不碰 socket；
传输层只有 `read/write/close/socket/connect/select` 六个系统调用，
它们的编号在 x86-64 与 AArch64 上相同 —— 所以 arm64 与 elf 共用同一份
协议代码（前提是能编出来，见 §3）。

## 3. 三端支持矩阵（**以实测为准**）

| 项 | win（wine 10.0） | elf（Xvfb 320x200x24） | arm64（qemu-aarch64） |
|---|---|---|---|
| 能编译 | ✅ rc=0 | ✅ rc=0 | ❌ `qlmc: --target arm64 尚未实现 opcode 29/53/54`（见下） |
| 能开窗 | ⚠️ 无 HWND，画到屏幕 DC（wine 拒绝建窗，见 §4） | ❌ X server 回 `BadMatch(8)` → `gfx_elf_open` 返回 -3 | — |
| 客户区尺寸 | ✅ `client=64x48` | — | — |
| 清屏/画点/线/圆 | ✅（CPU 缓冲） | ✅（CPU 缓冲） | — |
| present 到设备 | ✅ `StretchDIBits` | ❌（无窗口） | — |
| 设备侧像素证据 | ✅ 内存 DC 的 `GetDIBits`：`dc_cs == cpu_cs == 3375135557` | ❌（未达成） | — |
| 屏幕可见像素 | ⚠️ `GetPixel(screenDC)` 返回 `CLR_INVALID`（wine 无窗口管理器） | ❌ | — |
| 无 socket → 明确失败 | ✅（`DISPLAY=""` 在本机不可复现，见 §4） | ✅ `rc=1` + `gfx: x11 open failed` | — |

arm64 被拒的 opcode（`_a64_unsupported` 点名，原文见 REPORT）：
* `opcode 29`（`OP_LOAD`）、`opcode 53`（`OP_LOAD8`）、`opcode 54`（`OP_STORE8`）
  —— 只要代码里出现一次 `mem_load8`/`mem_store8` 就撞上；
* 另外单独测过：`opcode 18`（`OP_CALLRT`，运行库调用）与 `opcode 54`。
A64 发射层正在被另一条轨道（`docs/handoff/A64-EMIT-IR-DESIGN.md`）补齐；
补齐后本仓的 `tests/gfx/gfx_x11_enc.qma` 可以直接作为"协议编码逐字节与
x86-64 相同"的判据（它只打印十六进制，不连 server）。

## 4. 诚实边界（**没做到 / 没实测**）

1. **win 端不是真窗口**。本机 wine-10.0 + 无窗口管理器上，`CreateWindowExW`
   与 `CreateWindowExA` 恒返回 0、`GetLastError()=1400`；用 **mingw 编译的
   C DLL** 走同一条路（`RegisterClassExW` + `STATIC` 类）**同样 1400** ——
   所以不是 qlmc 的 ABI 问题。而 `GetDC(NULL)` + `StretchDIBits` +
   `MemoryDC/GetDIBits` 通路有像素证据。真 Windows 上应当改成真窗口
   （代码骨架在早期提交里，**未实测通过**，不算交付）。
2. **win 端屏幕可见性未验证**：`GetPixel(screenDC, ...)` 在本环境恒返回
   `CLR_INVALID`（0xFFFFFFFF），屏幕抓图也拍不到（无合成器）。
   "像素进了设备（内存 DC）"是实测的，"用户肉眼能看见"**没有证据**。
3. **win 端"无显示设备"的负向判据未复现**：`DISPLAY=""` / 不设 `DISPLAY`
   时 wine 仍报 `GetSystemMetrics=1024x768` 且 `GetDC(NULL)` 成功 ——
   本机 `/tmp/.X11-unix` 有别的会话的 X server，wine 退回去连上了。
   要真正复现需要独占的 mount namespace（把 `/tmp/.X11-unix` 藏掉），
   本任务没做。
4. **elf 端建窗失败**：X server 对 `CreateWindow` 回 `BadMatch(8)`。
   请求字段已逐项对齐（`x11_enc_create_window` 的 40 字节在纯 Python 复算
   下逐字节正确），怀疑与 qlmc ELF 后端的写路径（§5）或服务端状态有关，
   **没有定位完**。因此 elf 端的 `present`/`GetImage` 像素证据**未达成**。
5. **elf 端的字节写路径不可信**（见 `docs/07-gaps.md` §4.16）：手写字节流
   依赖"连续 store / 值为 0 的 store / 多字节字段"，这些形态在 qlmc ELF
   后端上会被静默丢写。协议编解码改用"字段表 + emit"，但实测 emit 循环里
   仍会丢——所以 elf 侧的 X11 请求**不能当正确产物**用。
6. **X11 的 `length` 口径按实测**：`CreateWindow` 的 `length` **不含** 4 字节
   请求头（实测 L=9 建窗成功、L=10 回 `BadLength`），而 `PutImage` 等按
   "含头"算（协议表口径）。两套口径并存是因为前者是实测结论、后者未
   单独验证，已分别注释。
7. **没有做的功能**：光标/键盘事件、窗口管理器协议（`WM_DELETE_WINDOW`
   只在 `std/x11` 里编了 InternAtom 的编码函数，没有接进帧循环）、
   字体/文本、缩放、双缓冲、多窗口、X11 授权（`~/.Xauthority`）。

## 5. 判据怎么复跑

```bash
python3 tests/gfx_test.py      # 全部判据，缺 Xvfb/wine 时 SKIP 不 FAIL
```

三条命令的输出（含 rc、stdout、stderr）会原样打印，并汇总
`PASS/FAIL/SKIP`。`gfx/REPORT.md` 是同一脚本的一次真实运行记录。
