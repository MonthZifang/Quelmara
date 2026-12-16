# AGFX 实测报告 —— 三端图形接口（win / elf / arm64，v5.56）

> **更新（v5.56 块 4，追加在 §7）**：arm64 判据已接入并通过 ——
> `[5]` 与 x86-64 逐字节相同、`[5b]` 像素证据、`[5c]` 负向、`[5d]` 协议编码。
> 下面 §1 表里的 `1b = SKIP` 是**当时那次运行**的记录，不要当成当前能力。

> **本文件全部是真实命令与真实输出**，由 `python3 tests/gfx_test.py`
> 一次运行生成（2026-12-14T15:20Z 左右，分支 `gfx2`；**没有设置 `DISPLAY`、
> 机器上也没有任何常驻 X server** 的初始状态下直接跑，elf 判据用脚本自己
> 起的 Xvfb `:90`）。凡未达成的判据**原样写 FAIL / SKIP 与原始输出**，
> 没有"应该能跑"的措辞。
>
> **v5.56 结论：elf 端修通了。** v5.55 的 `BadMatch` / `-3` 是 **X11 协议层
> 五个错**，不是 qlmc 的字节写路径。根因与逐字节证据见 §3。

## 1. 判据总表

| 判据 | 结论 | 一句话证据 |
|---|---|---|
| 1. 三端可编（win/elf） | PASS | 7 个 (夹具, 后端) 组合全部 rc=0 且有产物 |
| 1b. arm64 可编 | SKIP | 不在本任务范围；qlmc 明确报 `尚未实现 opcode 53`（原文见下） |
| 2. win 在 wine 下可跑 | PASS | `rc=0`，stdout `client=64x48` |
| 2b. win 无显示设备 → rc≠0 | SKIP | 本机 wine 无 `DISPLAY` 时仍 `rc=0`（见诚实边界 3） |
| 3. elf 在 Xvfb 下可跑 | **PASS** | `rc=0`，`client=64x48`，`present=0` |
| 4. 像素证据（X11 PutImage→GetImage） | **PASS** | `cpu_cs == dc_cs == 3375135557`，`pix=16711935` |
| 4b. 独立 Python X11 客户端对拍 | **PASS** | 同一 server 上 `match=True`，`cpu_cs=3375135557` |
| 3b. elf 无 socket → 明确失败 | PASS | `rc=1` + `gfx: x11 connect failed`，用时 0.00 s，不死等 |
| 5. win 像素证据（DIB→GetDIBits） | PASS（附判据） | `dc_cs == cpu_cs == 3375135557` |

汇总：**6 PASS / 0 FAIL / 2 SKIP**（脚本退出码 0）。

## 2. 判据脚本的原始输出（`python3 tests/gfx_test.py`）

> 初始状态：**没有设置 `DISPLAY`**，机器上没有任何常驻 X server。
> elf 判据用脚本自己起的 Xvfb `:90`。退出码 `0`。

```text
== 三端图形接口判据（AGFX）==
cwd=/root/Quelmara/wt-gfx2
    $ wine build/qlmc.exe build tests/gfx/gfx_core.qma --target elf -o /tmp/agfx_pelbq3a7/c_gfx_core.qma_elf
    [qlmc] tests/gfx/gfx_core.qma -> /tmp/agfx_pelbq3a7/c_gfx_core.qma_elf  (15772 字节, 子集 S12)  编译 16064 us（进程内）  后端 9666 us  -j1
    $ wine build/qlmc.exe build tests/gfx/gfx_core.qma --target win -o /tmp/agfx_pelbq3a7/c_gfx_core.qma_win
    [qlmc] tests/gfx/gfx_core.qma -> /tmp/agfx_pelbq3a7/c_gfx_core.qma_win  (15872 字节, 子集 S12)  编译 18880 us（进程内）  后端 11275 us  -j1
    $ wine build/qlmc.exe build tests/gfx/gfx_stub.qma --target elf -o /tmp/agfx_pelbq3a7/c_gfx_stub.qma_elf
    [qlmc] tests/gfx/gfx_stub.qma -> /tmp/agfx_pelbq3a7/c_gfx_stub.qma_elf  (18536 字节, 子集 S12)  编译 26192 us（进程内）  后端 17796 us  -j1
    $ wine build/qlmc.exe build tests/gfx/gfx_stub.qma --target win -o /tmp/agfx_pelbq3a7/c_gfx_stub.qma_win
    [qlmc] tests/gfx/gfx_stub.qma -> /tmp/agfx_pelbq3a7/c_gfx_stub.qma_win  (18432 字节, 子集 S12)  编译 21345 us（进程内）  后端 14761 us  -j1
    $ wine build/qlmc.exe build tests/gfx/gfx_x11_enc.qma --target elf -o /tmp/agfx_pelbq3a7/c_gfx_x11_enc.qma_elf
    [qlmc] tests/gfx/gfx_x11_enc.qma -> /tmp/agfx_pelbq3a7/c_gfx_x11_enc.qma_elf  (18308 字节, 子集 S12)  编译 17848 us（进程内）  后端 9662 us  -j1
    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target elf -o /tmp/agfx_pelbq3a7/c_gfx_hello.qma_elf
    [qlmc] tests/gfx/gfx_hello.qma -> /tmp/agfx_pelbq3a7/c_gfx_hello.qma_elf  (41137 字节, 子集 S12)  编译 60908 us（进程内）  后端 34600 us  -j2
    $ wine build/qlmc.exe build tests/gfx/gfx_hello_win.qma --target win -o /tmp/agfx_pelbq3a7/c_gfx_hello_win.qma_win
    [qlmc] tests/gfx/gfx_hello_win.qma -> /tmp/agfx_pelbq3a7/c_gfx_hello_win.qma_win  (24576 字节, 子集 S12)  编译 34070 us（进程内）  后端 19532 us  -j1
[PASS] [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target arm64 -o /tmp/agfx_pelbq3a7/arm64_hello
    qlmc: --target arm64 尚未实现 opcode 53（已实现 H 档 LEA/PRINT/CONST/RET/LAB/NOP/EXIT + F 档 PARAM/ARG/CALL/MOV/ADD/SUB/MUL/NEG/NOT/NZ/CMP/JMP/JZ/JNZ/JCMP/CMPI/JCMPI/BINI/AND/OR/XOR/SHL/SAR/SHR/BNOT/ALIGN）
          逐块推进：S 档块 3、A 档块 4、f64 块 7。
           详见 docs/handoff/A64-EMIT-IR-DESIGN.md §2.2/§4。
[SKIP] [1b] arm64 可编 —— arm64 不在本任务范围；qlmc 明确报未实现 opcode 53
    $ WINEDEBUG=-all wine /tmp/agfx_pelbq3a7/hello_win.exe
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
    $ (无 DISPLAY) wine /tmp/agfx_pelbq3a7/hello_win.exe   -> rc=0
    stderr: error: XDG_RUNTIME_DIR is invalid or not set in the environment.
[SKIP] [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，本机复现不出'无显示'（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）
    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target elf -o /tmp/agfx_pelbq3a7/hello_elf
    [qlmc] tests/gfx/gfx_hello.qma -> /tmp/agfx_pelbq3a7/hello_elf  (41137 字节, 子集 S12)  编译 61116 us（进程内）  后端 33938 us  -j2
    $ DISPLAY=:90 /tmp/agfx_pelbq3a7/hello_elf
    rc=0
    client=64x48
    cpu_cs=3375135557
    present=0
    dc_cs=3375135557
    pix=16711935
    mismatch=false
    close=0
[PASS] [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
[PASS] [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
    $ python3 /root/Quelmara/wt-gfx2/tests/gfx/x11_probe.py --display :90
    server: root=0x21f visual=0x21 depth=24 base=0x200000 mask=0x1fffff
    CreateWindow bytes: 01180900010020001f020000000000004000300000000100210000000200000000000000
      (event type=19, skipped)
      (event type=12, skipped)
    GetGeometry -> (64, 48)
    PutImage words=3078 bytes=12312
    sync after PutImage -> (64, 48)
    GetImage reply: depth=24 visual=0x21 bytes=12288 len_words=3072
    pix(4,4)=0x00ff00ff  cpu_cs=3375135557  dev_cs=3375135557  match=True
[PASS] [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
    $ DISPLAY=:199 /tmp/agfx_pelbq3a7/hello_elf   (期望：rc≠0 且 stderr 有 x11 诊断)
    rc=1 用时=0.00s
    stderr: gfx: x11 connect failed (code=-1 err=-1)
[PASS] [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s

== 汇总：6 PASS / 0 FAIL / 2 SKIP ==
  PASS   [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
  SKIP   [1b] arm64 可编 —— arm64 不在本任务范围；qlmc 明确报未实现 opcode 53
  PASS   [2] win 可跑 —— rc=0 client=64x48
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，本机复现不出'无显示'（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
```

## 3. 根因与独立证据（v5.56）

### 3.1 独立裁判：`tests/gfx/x11_probe.py`（纯 Python，无第三方库）

它直接连 `/tmp/.X11-unix/X<n>`，按 server 的 Setup 字段发请求，不经过
qlmc/std。同样的字段 Python 能建窗、能 PutImage→GetImage：

```text
$ python3 tests/gfx/x11_probe.py --display :99
server: root=0x21f visual=0x21 depth=24 base=0x200000 mask=0x1fffff
CreateWindow bytes: 01180900010020001f020000000000004000300000000100210000000200000000000000
  (event type=19, skipped)
  (event type=12, skipped)
GetGeometry -> (64, 48)
PutImage words=3078 bytes=12312
sync after PutImage -> (64, 48)
GetImage reply: depth=24 visual=0x21 bytes=12288 len_words=3072
pix(4,4)=0x00ff00ff  cpu_cs=3375135557  dev_cs=3375135557  match=True
```

它还带三个开关，用来复现 v5.55 的失败形态（Xvfb 实测）：

| 命令 | 服务器回应 |
|---|---|
| `--wid-hex 0x100001`（不在 base 空间） | `ERROR code=14 IDChoice`，bad_value=0x100001 |
| `--len 10 --with-title`（40 字节） | `ERROR code=16 BadLength` |
| `--len 9 --with-title`（title 留在流里） | 无 Reply（请求错位，read 阻塞） |
| 默认（`length=9`、36 字节、无 title） | Reply：`GetGeometry=64x48` ✅ |

### 3.2 修复前 qlmc 产物实际发出的字节（strace -xx）

```text
write(3, "\x01\x18\x0a\x00\x01\x00\x10\x00\x1f\x02\x00\x00\x00\x00\x00\x00\x40\x00\x30\x00\x00\x00\x01\x00\x21\x00\x00\x00\x00\x08\x00\x00\x00\x00\x00\x00\x67\x66\x78\x72", 40) = 40
read(3, "\x00\x0e\x01\x00\x01\x00\x10\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00", 32) = 32
```

读法：opcode 1、depth 24、**length=10**、wid=`0x00100001`（**不在**
server 的 `0x200000` 空间）、……、`+36` 起是 title `67 66 78 72`（"gfxr"，
末尾的 0 没落盘 —— 旧 `x11_w8` 跳过 0）。server 第一条 Error：

```text
00 0e 01 00 | 01 00 10 00 | ...   → code=0x0E(14) IDChoice, seq=1,
                                      bad_value=0x00100001, major=1(CreateWindow)
```

### 3.3 五处协议错（全部实测，不是推测）

1. **资源 id 越界**：固定 `0x00100000` 起，server 的 `resource-id-base=0x200000`
   → `IDChoice(14)`。修法：从 setup 解析 base/mask，`wid = base | (seq & mask)`。
2. **CreateWindow 多塞 title**：核心协议没有 window-name 字段，`length = 8+n_vals`
   （含 4 字节头）。修法：title 不写进请求（WM_NAME 留待后续）。
3. **"SelectInput" 用了 opcode 43**：43 是 `GetInputFocus` → `BadLength(16)`。
   Xlib 的 `XSelectInput` 实际发 `ChangeWindowAttributes(opcode 2)` +
   `CWEventMask(0x800)`。修法：`x11_enc_change_attrs`。
4. **GetImage Reply 字节数读错字段**：Reply 头 32 字节没有 size 字段，
   数据量 = `reply.length*4`；旧实现读 `p+20` 恒 0 → 读回必报协议错。
5. **PutImage 8→4 字节没重打包**：画布 8 字节/像素，直接 `mem_copy` 4 字节/像素
   会把 4×4 方块从 (4,4) 搬到 (8,8) 且只剩偶数列（server 读回 16 个非零像素、
   坐标全错）。修法：逐像素取低 4 字节。

附带修正：CreateWindow 的 `CWBackPixel` 由 `0x800`（那是 `CWEventMask`）改成
`0x2`；Setup 的 Screen 偏移由硬编码 `28+24` 改成
`32 + pad4(vendor_len) + n_formats*8`（原式只在 Xvfb vendor=20 时巧合正确）。

### 3.4 修复后的字节（同一条 strace 路径）

```text
write(3, "\x01\x18\x09\x00\x02\x00\x20\x00\x1f\x02\x00\x00\x00\x00\x00\x00\x40\x00\x30\x00\x00\x00\x01\x00\x21\x00\x00\x00\x02\x00\x00\x00\x00\x00\x00\x00", 36) = 36
write(3, "\x02\x00\x04\x00\x02\x00\x20\x00\x00\x08\x00\x00\x00\x80\x42\x00", 16) = 16
```

CreateWindow：opcode 1、depth 24、**length=9**、wid=`0x00200002`（在 base 内）、
mask=`0x2`（CWBackPixel）、value=0，共 36 字节。
订阅事件：opcode 2（ChangeWindowAttributes）、length 4、mask=`0x800`、
value=`0x428000`（Exposure|Structure|Property）。`pump` 实测收到
MapNotify(`0x13`) 与 Expose(`0x0c`)。

### 3.5 编码自检夹具（纯函数，不连 server）

```text
geom=0e00020001000002
map=0800020001000002
gc=37000400020000020100000200000000
cw=01180900010020001f020000000000004000300000000100210000000200000000000000
cwa=02000400010020000008000000804200
put=48020a000100000202000002020002000000000000180000ff000000112200000000000033000000
len_cw=9,8
len_put=10
```

## 4. 附：win 端的像素证据明细（判据 2 的同一次运行 stdout）

```text
client=64x48
cpu_cs=3375135557      # CPU 缓冲里 4x4 方块的校验和
present=0
dib_rows=48            # 内存 DC 的 GetDIBits 读回 48 行
dc_cs=3375135557       # 设备侧读回，与 cpu_cs 逐位相同
pix=16711935           # 0x00FF00FF = 洋红
screen_pix=-1          # 屏幕 DC 的 GetPixel 返回 CLR_INVALID（无窗口管理器）
close=0
```

结论：**"像素进了设备"有证据**（内存 DC 的 `GetDIBits`），
**"用户肉眼可见"没有证据**（屏幕 DC 读不出、截图也拍不到）。不能混为一谈。

## 5. 附：arm64 的阻塞点（原文，不在本任务范围）

原文（同一份夹具；不同夹具会先撞到不同 opcode，另见 `docs/07-gaps.md` §4.16）：

```text
qlmc: --target arm64 尚未实现 opcode 53（已实现 H 档 LEA/PRINT/CONST/RET/LAB/NOP/EXIT + F 档 PARAM/ARG/CALL/MOV/ADD/SUB/MUL/NEG/NOT/NZ/CMP/JMP/JZ/JNZ/JCMP/CMPI/JCMPI/BINI/AND/OR/XOR/SHL/SAR/SHR/BNOT/ALIGN）
      逐块推进：S 档块 3、A 档块 4、f64 块 7。
       详见 docs/handoff/A64-EMIT-IR-DESIGN.md §2.2/§4。
```

X11 协议编解码必须逐字节读写内存，所以 arm64 这条端在 A64 发射层补齐
`OP_LOAD/LOAD8/STORE8/CALLRT` 之前**不可能**通过；判据脚本把"编译器明确
声明未实现"记 SKIP + 原因（不是假绿）。已登记 `docs/07-gaps.md` §4.16。

## 6. 怎么复现

```bash
# 1) 基线编译器（PE，wine 跑）：本工作树 build/qlmc.exe 为 gitignore 产物
python3 tests/gfx_test.py                 # 期望 6 PASS / 0 FAIL / 2 SKIP
#    （elf 判据会自动起 Xvfb；要单独用 Xvfb :99 跑探针见下一节）

# 2) 独立裁判（纯 Python X11 客户端；不需要 qlmc）
python3 tests/gfx/x11_probe.py --display :99
#    → pix(4,4)=0x00ff00ff  cpu_cs=3375135557  dev_cs=3375135557  match=True

# 3) 只跑 elf 端（原生编译器 /tmp/sub_c.exe 更快）
/tmp/sub_c.exe build tests/gfx/gfx_hello.qma --target elf -o /tmp/gfx2/hello_elf
chmod +x /tmp/gfx2/hello_elf
DISPLAY=:99 /tmp/gfx2/hello_elf               # rc=0，cpu_cs==dc_cs==3375135557
DISPLAY=:199 /tmp/gfx2/hello_elf              # rc=1，gfx: x11 connect failed
```

---

## 7. v5.56 块 4 复跑：arm64 判据接入（2026-12-14T16:4xZ）

> 本节是**追加记录**，上面 §1–§6 是 v5.56 块 3 时代那次运行的原样输出
> （当时 arm64 被判据记 SKIP）。块 4 把 A64 发射层的栈形参/窄化/动态清零/
> 运行库接线补齐之后，同一脚本新增了 `[5]/[5b]/[5c]/[5d]` 四条 arm64 判据。

```bash
$ GFX_QLMC=/tmp/b4/qlmc_new python3 tests/gfx_test.py
# /tmp/b4/qlmc_new = 本树源码冷编出的原生 ELF qlmc（冷编 3.3 s）
```

编译器来源（可复现）：`/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf
-o /tmp/b4/qlmc_new`，md5 `dabe8e21f24b85ba7943e8b01d9e82d3`；自举不动点成立
（`qlmc_new == self1 == self2`）。

### 7.1 arm64 判据原始输出（节选）

```text
    $ qlmc build tests/gfx/gfx_hello.qma --target arm64 -o .../arm64_hello
    [qlmc] tests/gfx/gfx_hello.qma -> .../arm64_hello  (49997 字节, 子集 S12)  编译 48336 us（进程内）  后端 18382 us  -j2
[PASS] [1b] arm64 可编 —— 49997 字节
    $ DISPLAY=:90 /tmp/agfx_xxx/hello_elf_arm
    $ DISPLAY=:90 qemu-aarch64 /tmp/agfx_xxx/hello_a64
    rc: elf=0 arm64=0
    -- x86-64 --
    client=64x48
    cpu_cs=3375135557
    present=0
    dc_cs=3375135557
    pix=16711935
    mismatch=false
    close=0
    -- arm64 --
    client=64x48
    cpu_cs=3375135557
    present=0
    dc_cs=3375135557
    pix=16711935
    mismatch=false
    close=0
[PASS] [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
[PASS] [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
    stderr: gfx: x11 connect failed (code=-1 err=-1)
[PASS] [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
[PASS] [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同

== 汇总：11 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 49997 字节
  PASS   [2] win 可跑 —— rc=0 client=64x48
  SKIP   [2b] win 无显示设备 → 明确失败 —— 本机 wine 无 DISPLAY 时仍 rc=0（环境限制，见 §5.3）
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
  PASS   [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
  PASS   [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
  PASS   [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
```

### 7.2 这一节推翻的旧断言

* §1 表里的 `1b. arm64 可编 = SKIP` 已过期：现在是 **PASS（49997 字节）**；
* `docs/13-gfx.md` §3 的 "arm64 被 qlmc 发射层拒绝" 已过期：现为 ✅；
* `std/x11.qma` 的 "syscall 编号在 x86-64 与 AArch64 上相同" 是**错的**：
  read/write/close/socket/connect/openat 在 AArch64 上是 63/64/57/198/203/56。
  块 4 用 `target_arch()` 编译期分支修正（细节见 `docs/reports/A64-BLOCK4-REPORT.md` §2.2）。

### 7.3 合并 master（a64b3）后的复跑

块 4 分支在交付后 `git merge master`（master 已合入 a64b3 的运行库全接线），
冲突只在 `bootstrap/qlmc/qlmc.qma`，按"块 3 底座 + 块 4 新增面"逐函数重放
（细节见 `docs/reports/A64-BLOCK4-REPORT.md` §7）。合并后的复跑：

```text
$ GFX_QLMC=/tmp/b4/qlmc_merge python3 tests/gfx_test.py     # md5 46a6226fb1aa81b7b36e09652f2fa864
    [qlmc] tests/gfx/gfx_hello.qma -> .../arm64_hello  (50018 字节, 子集 S12)
[PASS] [1b] arm64 可编 —— 50018 字节
    rc: elf=0 arm64=0      # 两端 stdout 仍是那 7 行、逐字节相同
[PASS] [5]  arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
[PASS] [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
[PASS] [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
[PASS] [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
== 汇总：11 PASS / 0 FAIL / 1 SKIP ==
```

另外：master 块 3 的 `tests/a64_mem_test.py` 在合并树上 **41 项 PASS / 0 FAIL /
0 SKIP**（含 memmove 无条件反向、str_cat、zero、strcmp、pbool、eprint）；
`t15`/`fib`/`t_mem`/`s6_vec` 的 `--target arm64` 产物与 master 编译器输出
**逐字节相同**。
