# v5.56 — A64 块 4 + 三端图形打通 arm64（syscall 编号按架构）

- 日期：2026-12-14
- 基线：v5.55.0

v5.55 让 elf 端 X11 跑通之后，arm64 仍停在"`--target arm64` 未实现 opcode
47/35/87"。本版补上块 4（栈形参/动态清零/窄化截断）与 gfx 所需的发射面，
并修掉一个**跨架构的实质错误**：`std/x11` 曾断言"syscall 编号在 x86-64 与
AArch64 上相同"，这是错的。

## 一、A64 块 4 —— 实参寄存器扩到 x0–x7 + 栈形参

- `OP_ARG` / `OP_PARAM` 扩到 8 个整型实参寄存器；补
  `OP_PARAMSTK`（被调方从栈取形参）、`OP_STKALLOC` / `OP_STKARG` /
  `OP_STKFREE`（A64 没有 Win64 的影子空间，但 IR 面保持同形）。
  被调方 `_lower_fn` 的阈值与调用点同口径。
- `OP_TRUNC` 六编码：`sxtb/sxth/sxtw/uxtb/uxth/mov w`（imm = `(bits<<1)|signed`）。
- `OP_ZERON`：内联 8 字节 `str xzr` 循环 + 尾字节清零。
- gfx 必需面：`CALLV`/`CALLR`、`SYSCALL`/`SYSARG`、`PRINT(bool)`、
  `DIVC`/`CSUBNS`/`RETAGG`/`RETSRET`。
- 运行库：新写 `I64FMT` / `FREE`（+ `__alloc` 空闲链，与 `uses_free` 同门控），
  接线 `ZERO/MEMMOVE/CAT/EQ/STRCMP/MEMCMP/PBOOL/DIE`。

## 二、`std/x11` / `std/gfx_elf`：syscall 编号按 `target_arch()` 分支

原注释写"read/write/close/socket/connect/openat 的编号在 x86-64 与 AArch64
上相同" —— **实测是错的**：

| 系统调用 | x86-64 | AArch64 |
|---|---|---|
| read / write / close | 0 / 1 / 3 | 63 / 64 / 57 |
| socket / connect | 41 / 42 | 198 / 203 |
| openat | 257 | 56 |
| poll | 7 | 无（用 ppoll = 73） |
| recvfrom | 45 | 207 |

于是 `--target arm64` 的 X11 连接 `socket()` 拿到的 41 在 AArch64 上是
`io_setup` → 返回负值，表现为 `gfx: x11 connect failed (code=-1)`；
`gfx_elf_env("DISPLAY")` 也因 openat/read/close 编号错而读到空串。
语言没有条件编译，但 `target_arch()` 是编译期立即数，按
`std/park_linux.qma` 的既有写法用编译期分支选字面量；协议编码/解析仍然
架构无关（判据正是它们逐字节相同）。

## 三、判据（qemu-aarch64 10.2.1 + Xvfb 320x200x24）

| 判据 | 结果 |
|---|---|
| `tests/gfx/*.qma` 三端可编 | win/elf/arm64 全部 rc=0 |
| gfx_hello（arm64）| 7 行 stdout 与 x86-64 逐字节相同：`client=64x48 cpu_cs=3375135557 present=0 dc_cs=3375135557 pix=16711935 mismatch=false close=0` |
| 像素证据 | `cpu_cs == dc_cs == 3375135557`（dc_cs 来自 X server GetImage） |
| `tests/gfx_test.py` | 16 PASS / 0 FAIL / 1 SKIP（SKIP = win 无显示不可复现）；新增 `[5]/[5b]/[5c]/[5d]` 四条 arm64 判据 + `[6]/[6b]/[6c]/[6d]/[6e]` 五条绘图原语判据（clear/fill_rect/line/circle），`[1b]` 由 SKIP 变 PASS |
| A64 套件 | arch 11/11、fn_prologue 5/5、container 7/7、hello 12/12、iface 7/7、fib 28/28、frame_slot 12/12、a64_mem 41/41 |
| x86 A/B | 28/28 逐字节相同；冷编不动点；注释扰动同 md5 |
| 既有 A64 产物 | t15/fib/t_mem/s6_vec 与 master 编译器产物逐字节相同 |

## 四、诚实边界

- f64（块 7）、线程/原子（块 8）、SIMD（块 9）、`RT_STR2INT`/网络/交叉自举
  （块 10）仍为编译期点名拒绝。
- `str_cat` 每次 mmap 一页、不与 `free` 配套；A64 的 sret 走 x0（同源自洽，
  不与 AAPCS64 的 x8 互操作）；A64 OOM 退出码 3 未按 `uses_free` 对齐。
- `t_mem`/`s6_vec` 的 A64 产物因 late-runtime 位置变化而整体平移（stdout 仍
  逐字节相同）。
- win 端仍未解决"无窗口管理器时 wine 拒绝 CreateWindowEx（1400）"，像素证据
  是内存 DC 的 GetDIBits；屏幕可见像素无证据。
