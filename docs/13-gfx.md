# 13. 三端图形接口（AGFX）—— `std/gfx` / `std/gfx_win` / `std/x11` + `std/gfx_elf`

> 状态：v5.56（块 4 之后）。**win 端已实测出像素；elf 端自 v5.56 在 Xvfb 下
> 实测跑通（建窗 + PutImage → GetImage 像素证据）；arm64 端自 v5.56 块 4 起**
> 也能编也能跑 —— `--target arm64` 产物经 qemu-aarch64 + Xvfb，stdout 与
> x86-64 **逐字节相同**（`tests/gfx_test.py` 的 [5]/[5b]/[5c]/[5d]）。
> elf/arm64 的**窗口标题（WM_NAME）**本轮已接：建窗 + Map 后发
> InternAtom + ChangeProperty，独立 Python 客户端用 GetProperty 从 X server
> 读回（[7]）。逐条原始输出见 [`../gfx/REPORT.md`](../gfx/REPORT.md) 与
> `GFX-TITLE-REPORT.md`，本文只写**接口、支持矩阵、诚实边界**。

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
当客户区（左上角 (8,8)）。原因见 §5「wine 的窗口创建通路」——那是本环境的
实测事实，不是设计偏好。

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

## 3. 三端支持矩阵（**以实测为准**）

| 项 | win（wine 10.0） | elf（Xvfb 320x200x24） | arm64（qemu-aarch64 + Xvfb） |
|---|---|---|---|
| 能编译 | ✅ rc=0 | ✅ rc=0 | ✅ rc=0（v5.56 块 4；此前报未实现 opcode 47/35） |
| 能开窗 | ⚠️ 无 HWND，画到屏幕 DC（wine 拒绝建窗，见 §5） | ✅ `CreateWindow` + `MapWindow`，`GetGeometry` 回 64×48 | ✅ 同 elf（X11 协议与架构无关；`gfx_elf_open` 实连 Xvfb） |
| 窗口标题 WM_NAME | ⚠️ 未验证：本版 win 后端没有 HWND，`title` 参数不生效 | ✅ `GetProperty` 读回 `wm_name_hex=67667820776d6e616d65203536`（= `gfx wmname 56`，STRING） | ✅ 同 elf：同一组十六进制字节（qemu-aarch64 实跑） |
| 客户区尺寸 | ✅ `client=64x48` | ✅ `client=64x48` | ✅ `client=64x48`（与 x86-64 逐字节相同） |
| 清屏/画点/线/圆 | ✅（CPU 缓冲） | ✅（CPU 缓冲） | ✅（CPU 缓冲；`mem_zero` 走 A64 内联 8B 循环） |
| present 到设备 | ✅ `StretchDIBits` | ✅ `PutImage`（ZPixmap 24bpp） | ✅ `PutImage` |
| 设备侧像素证据 | ✅ 内存 DC 的 `GetDIBits`：`dc_cs == cpu_cs == 3375135557` | ✅ X server 的 `GetImage`：`dc_cs == cpu_cs == 3375135557`，`pix=16711935`(0x00FF00FF) | ✅ **同一组数字**：`cpu_cs == dc_cs == 3375135557`、`pix=16711935`、`mismatch=false` |
| 屏幕可见像素 | ⚠️ `GetPixel(screenDC)` 返回 `CLR_INVALID`（wine 无窗口管理器） | 🟡 未单独验证（窗口已 Map；`pump` 实测收到 MapNotify/Expose）；判据是 server `GetImage` | 🟡 同 elf（判据是 server `GetImage`，不做截图级验证） |
| 无显示/socket → 明确失败 | ⚠️ SKIP：本机 wine 无 `DISPLAY` 时仍 `rc=0`，无法复现无显示 | ✅ `rc=1` + `gfx: x11 connect failed (code=-1 err=-1)`，用时 0.00s，不死等 | ✅ 同 elf（`DISPLAY=:199` → rc=1 + 同一诊断） |

判据脚本一次真实运行（`GFX_QLMC=<native qlmc> python3 tests/gfx_test.py`）：
**17 PASS / 0 FAIL / 1 SKIP**（SKIP = win 无显示不可复现，写原因）；其中
[6]/[6b]/[6c]/[6d]/[6e] 是绘图原语扩面（clear/fill_rect/line/circle 的
三端 CPU 校验和、elf/arm64 设备侧 GetImage 校验和、独立 Python 参考对拍）；
`[4b]` 是与 qlmc/std 无关的**纯 Python X11 客户端对拍**（`tests/gfx/x11_probe.py`），
`[5]/[5b]/[5c]/[5d]` 是 arm64 的四条判据（与 x86 逐字节、像素证据、负向、协议编码）；
`[7]` 是窗口标题：elf 与 arm64 各一次，独立 Python 客户端
（`tests/gfx/x11_wmname.py`）用 `GetProperty(WM_NAME)` 从 X server 读回，
逐字节等于传入 title，另测空标题时窗口没有 WM_NAME。

## 4. X11 协议层实测口径（v5.56 修正，别再踩）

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
| 单请求长度 | ≤ 65535 字（未启用 BIG-REQUESTS）；PutImage ≤ 65529 像素 | 未检查，大图会写穿 256 KiB I/O 缓冲 |

## 5. 诚实边界（**没做到 / 没实测**）

1. **win 端不是真窗口**。本机 wine-10.0 + 无窗口管理器上，`CreateWindowExW`
   与 `CreateWindowExA` 恒返回 0、`GetLastError()=1400`；用 **mingw 编译的
   C DLL** 走同一条路（`RegisterClassExW` + `STATIC` 类）**同样 1400** ——
   所以不是 qlmc 的 ABI 问题。而 `GetDC(NULL)` + `StretchDIBits` +
   `MemoryDC/GetDIBits` 通路有像素证据。真 Windows 上应当改成真窗口
   （代码骨架在早期提交里，**未实测通过**，不算交付）。
2. **win 端屏幕可见性未验证**：`GetPixel(screenDC, ...)` 在本环境恒返回
   `CLR_INVALID`（0xFFFFFFFF），屏幕抓图也拍不到（无合成器）。
   "像素进了设备（内存 DC）"是实测的，"用户肉眼能看见"**没有证据**。
3. **win 端"无显示设备"的负向判据未复现**：`DISPLAY=""` 时 wine 仍报
   `rc=0`（`GetDC(NULL)` 成功）—— 本机无法在不动 mount namespace 的前提下
   真正把显示藏掉；具体走了哪条回退路径**没有定位**。这条判据在报告里
   记 SKIP，不是 PASS。
4. **elf / arm64 标题已接（WM_NAME，v5.56）**：`gfx_elf_open` 的 `title`
   不再"收了不用"—— 建窗 + Map 之后发 `InternAtom(WM_NAME)`、
   `InternAtom(STRING)`、`ChangeProperty(WM_NAME, STRING, format=8)`；
   空标题按约定跳过（窗口没有 WM_NAME）。判据（§3 [7]）：elf 与
   qemu-aarch64/arm64 各一次，由**独立纯 Python X11 客户端**
   （`tests/gfx/x11_wmname.py`，不 import qlmc/std）向 X server 发
   `QueryTree` + `GetProperty(WM_NAME)`，读回字节必须与传入 title
   **逐字节相同**（实测 `wm_name_hex=67667820776d6e616d65203536` =
   `gfx wmname 56`，type=STRING/format=8）；空标题端实测 `absent=True`。
   **边界（未做到，不算交付）**：只设 ICCCM 的 `WM_NAME`（STRING），
   **没有**设 EWMH 的 `_NET_WM_NAME`（UTF8_STRING）；本环境没有窗口管理器，
   所以"标题栏真的显示出来"**没有视觉证据**，判据止于 X server 的属性值。
   标题长度 > 65500 字节时显式返回 `X11_ERR_TOO_BIG(-4)`（不写穿 I/O 缓冲），
   没有做超长标题的截断/分段（标题实际远小于此，未实测该负向）；
   win 后端的 `title` 同样不生效（本版没有 HWND，见第 1 条）。
5. **elf 端只支持默认 visual/depth**：直接采用 setup 里 root 的
   visual/depth（本环境 24bpp TrueColor）。8/16/32bpp 或非默认 visual 的
   选择、colormap 协商**没做**。
6. **elf 端屏幕可见像素未单独验证**：判据是 server 侧 `GetImage`（X server
   是裁判），没有做"root window GetImage / 截图"级别的可见性验证。
   窗口已成功 Map，`pump` 实测收到 MapNotify/Expose。
7. **elf 端关闭语义只测到 pump 非阻塞**：`pump` 已实测收到事件且不阻塞；
   但 `WM_DELETE_WINDOW` 协商未接（本环境无窗口管理器），"用户点关闭 →
   `gfx_pump` 返回 1"的端到端语义**未验证**。
8. **arm64 端已接入判据**（v5.56 块 4）：`--target arm64` 的 gfx_hello 在
   qemu-aarch64 + Xvfb 下与 x86-64 输出逐字节相同。**仍未实现**的部分在 qlmc
   的 A64 后端本身：f64（块 7）、线程 spawn/join（块 8）、SIMD（块 9）、
   字符串转数/网络相关运行库 —— 用到它们的程序仍是**编译期点名拒绝**
   （不是静默错编）。
9. **elf 端单次 present 有请求长度上限**：本服务端 `max-request-length`
   = 65535 字，且本版**没启用 BIG-REQUESTS**；PutImage 头 6 字 + 每像素 1 字，
   所以单次 present 最多 65529 像素（255×256 可以，256×256 会返回 `-4`）。
   `_bk_present` 在越界时**显式报错**，不会写穿 I/O 缓冲。
10. **没有做的功能**：光标/键盘事件、字体/文本、缩放、双缓冲、多窗口、
   X11 授权（`~/.Xauthority`；setup 用空认证，需要授权的 server 连不上）。

## 6. 判据怎么复跑

```bash
python3 tests/gfx_test.py      # 全部判据，缺 Xvfb/wine 时 SKIP 不 FAIL
python3 tests/gfx/x11_probe.py --display :99   # 独立裁判（纯协议，不经过 qlmc）
python3 tests/gfx/x11_wmname.py --display :99 --expect "gfx wmname 56"  # 标题读回
python3 tests/gfx/x11_wmname.py --display :99 --absent                 # 空标题跳过
```

脚本把每条命令（编译、运行、负向、独立对拍）的 rc / stdout / stderr 原样打印，并汇总
`PASS/FAIL/SKIP`。`gfx/REPORT.md` 是同一脚本的一次真实运行记录。
arm64 那一条（v5.56 块 4 起）：不再是 SKIP —— `[1b]` 判"能编"，`[5]/[5b]/
[5c]/[5d]` 判"能跑 + 与 x86-64 逐字节相同 + 负向明确失败 + 协议编码相同"。
