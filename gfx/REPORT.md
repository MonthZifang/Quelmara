# AGFX 实测报告 —— 三端图形接口（win / elf / arm64）

> **本文件全部是真实命令与真实输出**，由 `python3 tests/gfx_test.py`
> 一次运行生成（2026-12-14T09:58:00Z）。凡未达成的判据**原样写 FAIL / SKIP 与原始输出**，
> 没有任何"应该能跑"的措辞。分支 `agfx`，工作区（提交前最后一次运行）。

## 判据总表

| 判据 | 结论 | 一句话证据 |
|---|---|---|
| 1. 三端可编（win/elf） | PASS | 7 个 (夹具, 后端) 组合全部 rc=0 且有产物 |
| 1b. arm64 可编 | FAIL | `qlmc: --target arm64 尚未实现 opcode 53`（原文见下；不同夹具撞到的 opcode 不同，见附表） |
| 2. win 在 wine 下可跑 | PASS | `rc=0`，stdout `client=64x48` |
| 2b. win 无显示设备 → rc≠0 | SKIP | 本机复现不出"无显示"（见诚实边界 3） |
| 3. elf 在 Xvfb 下可跑 | FAIL | `rc=1`，`gfx: x11 open failed (code=-3 err=0)` |
| 4. 像素证据（X11 PutImage→GetImage） | FAIL | 没走到 present（第 3 条先失败） |
| 3b. elf 无 socket → 明确失败 | PASS | `rc=1`，`gfx: x11 open failed (code=-1 err=-1)`，用时 0.00 s |
| 5. win 像素证据（DIB→GetDIBits） | PASS（附判据） | `dc_cs == cpu_cs == 3375135557` |

## 逐条：命令 + 原始输出

```text
== 三端图形接口判据（AGFX）==
cwd=/root/Quelmara/wt-agfx
    $ wine build/qlmc.exe build tests/gfx/gfx_core.qma --target elf -o /tmp/agfx_4bt_tsf2/c_gfx_core.qma_elf
    [qlmc] tests/gfx/gfx_core.qma -> /tmp/agfx_4bt_tsf2/c_gfx_core.qma_elf  (15772 字节, 子集 S12)  编译 14740 us（进程内）  后端 8769 us  -j1
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ wine build/qlmc.exe build tests/gfx/gfx_core.qma --target win -o /tmp/agfx_4bt_tsf2/c_gfx_core.qma_win
    [qlmc] tests/gfx/gfx_core.qma -> /tmp/agfx_4bt_tsf2/c_gfx_core.qma_win  (15872 字节, 子集 S12)  编译 14398 us（进程内）  后端 8506 us  -j1
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ wine build/qlmc.exe build tests/gfx/gfx_stub.qma --target elf -o /tmp/agfx_4bt_tsf2/c_gfx_stub.qma_elf
    [qlmc] tests/gfx/gfx_stub.qma -> /tmp/agfx_4bt_tsf2/c_gfx_stub.qma_elf  (18536 字节, 子集 S12)  编译 31328 us（进程内）  后端 20108 us  -j1
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ wine build/qlmc.exe build tests/gfx/gfx_stub.qma --target win -o /tmp/agfx_4bt_tsf2/c_gfx_stub.qma_win
    [qlmc] tests/gfx/gfx_stub.qma -> /tmp/agfx_4bt_tsf2/c_gfx_stub.qma_win  (18432 字节, 子集 S12)  编译 21445 us（进程内）  后端 14666 us  -j1
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ wine build/qlmc.exe build tests/gfx/gfx_x11_enc.qma --target elf -o /tmp/agfx_4bt_tsf2/c_gfx_x11_enc.qma_elf
    [qlmc] tests/gfx/gfx_x11_enc.qma -> /tmp/agfx_4bt_tsf2/c_gfx_x11_enc.qma_elf  (18193 字节, 子集 S12)  编译 17792 us（进程内）  后端 9561 us  -j1
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target elf -o /tmp/agfx_4bt_tsf2/c_gfx_hello.qma_elf
    [qlmc] tests/gfx/gfx_hello.qma -> /tmp/agfx_4bt_tsf2/c_gfx_hello.qma_elf  (39920 字节, 子集 S12)  编译 82183 us（进程内）  后端 36445 us  -j2
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ wine build/qlmc.exe build tests/gfx/gfx_hello_win.qma --target win -o /tmp/agfx_4bt_tsf2/c_gfx_hello_win.qma_win
    [qlmc] tests/gfx/gfx_hello_win.qma -> /tmp/agfx_4bt_tsf2/c_gfx_hello_win.qma_win  (24576 字节, 子集 S12)  编译 35571 us（进程内）  后端 20473 us  -j1
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
[PASS] [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target arm64 -o /tmp/agfx_4bt_tsf2/arm64_hello
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    qlmc: --target arm64 尚未实现 opcode 53（已实现 H 档 LEA/PRINT/CONST/RET/LAB/NOP/EXIT + F 档 PARAM/ARG/CALL/MOV/ADD/SUB/MUL/NEG/NOT/NZ/CMP/JMP/JZ/JNZ/JCMP/CMPI/JCMPI/BINI/AND/OR/XOR/SHL/SAR/SHR/BNOT/ALIGN）
          逐块推进：S 档块 3、A 档块 4、f64 块 7。
           详见 docs/handoff/A64-EMIT-IR-DESIGN.md §2.2/§4。
[FAIL] [1b] arm64 可编 —— qlmc 拒绝：opcode 53（原文见上）
    $ WINEDEBUG=-all wine /tmp/agfx_4bt_tsf2/hello_win.exe
    client=64x48
    cpu_cs=3375135557
    present=0
    dib_rows=48
    dc_cs=3375135557
    pix=16711935
    screen_pix=-1
    close=0
    stderr: error: XDG_RUNTIME_DIR is invalid or not set in the environment.
[PASS] [2] win 可跑 —— rc=0 client=64x48
    $ (无 DISPLAY) wine /tmp/agfx_4bt_tsf2/hello_win.exe   -> rc=0
    stderr: error: XDG_RUNTIME_DIR is invalid or not set in the environment.
[SKIP] [2b] win 无显示设备 → 明确失败 —— rc=0：本机 wine 仍连上了别的会话的 X server，无法在不动 mount namespace 的前提下复现无显示
    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target elf -o /tmp/agfx_4bt_tsf2/hello_elf
    [qlmc] tests/gfx/gfx_hello.qma -> /tmp/agfx_4bt_tsf2/hello_elf  (39920 字节, 子集 S12)  编译 74086 us（进程内）  后端 47464 us  -j2
    error: XDG_RUNTIME_DIR is invalid or not set in the environment.
    $ DISPLAY=:90 /tmp/agfx_4bt_tsf2/hello_elf
    rc=1
    
    stderr: gfx: x11 open failed (code=-3 err=0)
[FAIL] [3] elf 可跑 —— rc=1
[FAIL] [4] 像素证据（PutImage→GetImage） —— 输出里没有校验和
    $ DISPLAY=:199 /tmp/agfx_4bt_tsf2/hello_elf   (期望：rc≠0 且 stderr 有 x11 诊断)
    rc=1 用时=0.00s
    stderr: gfx: x11 open failed (code=-1 err=-1)
[PASS] [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s

== 汇总：3 PASS / 3 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
  FAIL   [1b] arm64 可编 —— qlmc 拒绝：opcode 53（原文见上）
  PASS   [2] win 可跑 —— rc=0 client=64x48
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：本机 wine 仍连上了别的会话的 X server，无法在不动 mount namespace 的前提下复现无显示
  FAIL   [3] elf 可跑 —— rc=1
  FAIL   [4] 像素证据（PutImage→GetImage） —— 输出里没有校验和
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
```

## 附：win 端的像素证据明细（判据 2 的同一次运行 stdout）

```text
client=64x48
cpu_cs=3375135557      # CPU 缓冲里 4x4 方块的校验和（加法混合，见 std/gfx.qma）
present=0
dib_rows=48            # 内存 DC 的 GetDIBits 读回 48 行（成功）
dc_cs=3375135557       # 设备侧读回的同一块区域，与 cpu_cs 逐位相同
pix=16711935           # 0x00FF00FF = 洋红，正是 gfx_rgb(255,0,255)
screen_pix=-1          # 屏幕 DC 的 GetPixel 返回 CLR_INVALID（无窗口管理器）
close=0
```

结论：**"像素进了设备"有证据**（内存 DC 的 `GetDIBits` 是 GDI 自己画的），
**"用户肉眼可见"没有证据**（屏幕 DC 读不出、截图也拍不到）。不能混为一谈。

## 附：arm64 的阻塞点（原文）

```text
qlmc: --target arm64 尚未实现 opcode 53（已实现 H 档 LEA/PRINT/CONST/RET/LAB/NOP/EXIT + F 档 PARAM/ARG/CALL/MOV/ADD/SUB/MUL/NEG/NOT/NZ/CMP/JMP/JZ/JNZ/JCMP/CMPI/JCMPI/BINI/AND/OR/XOR/SHL/SAR/SHR/BNOT/ALIGN）
      逐块推进：S 档块 3、A 档块 4、f64 块 7。
       详见 docs/handoff/A64-EMIT-IR-DESIGN.md §2.2/§4。
```

另单独探过的最小用例（同一台机器、同一个 qlmc）：

| 夹具 | arm64 结果 |
|---|---|
| `fn main() { print("hi") }` | 可编、qemu-aarch64 跑出 `hi`，rc=0 |
| 出现 `mem_alloc` | `尚未实现 opcode 18`（`OP_CALLRT`，运行库调用） |
| 出现 `mem_load8` | `尚未实现 opcode 53`（`OP_LOAD8`） |
| 出现 `mem_store8` | `尚未实现 opcode 54`（`OP_STORE8`） |

X11 协议编解码必须逐字节读写内存，所以 arm64 这条端在 A64 发射层补齐
`OP_LOAD/LOAD8/STORE8/CALLRT` 之前**不可能**通过。已登记
`docs/07-gaps.md` §4.16。

## 附：为什么 elf 端失败（定位到哪一步）

`strace` + 分步打印的结论（每一步都是实测）：

1. `connect(/tmp/.X11-unix/X99)` 成功；第三参必须是 **SUN_LEN
   （2+strlen+1=21）**，不是 `sizeof(sockaddr_un)=110` —— 写 110 时
   connect 返回 0 但 server 在握手阶段静默丢弃（后续 `read` 永不返回）。
2. setup 请求必须先发（12 字节：`'l'` + protoln 11.0 + 0 认证长度），
   漏发则 `read` 永久阻塞。
3. setup 响应解析：`n-screens` 在 +20、`n-formats` 在 +21、Screen 起点
   = `28 + vendor 补齐 + 4 + nformats*8`。拿到 `root=0x21F`、`depth=24`、
   `visual=0x21` —— 与纯 Python 解析结果一致，**正确**。
4. `CreateWindow`：同一组字段用**纯 Python 复算**（length=9，**不含**
   4 字节头）server 回 `GetGeometry = 64x48`（建窗成功）；从 Quelmara 产物
   发出则回 `BadMatch(8)`。逐字节 dump 显示 `p+4` 的 window-id 低字节丢了
   （`docs/07-gaps.md` §4.16 第 2/4 条，qlmc ELF 后端的 store 缺陷）。

结论：elf 端的失败**不在 X11 协议层**（字段与长度口径都验过），
在 qlmc ELF 后端的字节写路径。
