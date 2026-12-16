# GFX present 分块交付报告 —— 大窗口（> 65529 像素）按行分块

- 任务：共享板 `task-13` / 计划树 `tree-678b6593fbebb660`；分支 `present`，
  工作树 `/root/Quelmara/wt-present`；基线 master `c4e4d3e`
- 日期：2026-12-14（UTC）
- 编译器：`build/qlmc.exe`（主树 PE，按任务要求复制进本工作树；PE 走 wine）
- 环境：Linux 7.0.0-44-generic x86-64；Xvfb（判据 [7] 用 640x480x24）；
  qemu-aarch64 10.2.1（Debian）；Python 3.14.4
- 本报告全部数字来自**真实命令**；没跑的判据不写"应该能跑"

## 0. 一句话结论

320x240（76800 像素，超过 PutImage 单请求 65529 像素上限）的 present 从
**"直接返回 -4（X11_ERR_TOO_BIG）"** 变成 **"按行分 2 块发送、present=0、
X server `GetImage` 读回的整窗校验和与 CPU 缓冲相等"**：elf 与 qemu-aarch64
各跑一次，stdout **逐字节相同**，整窗 `cpu_cs == dc_cs == 88660037`，
15 个设备侧像素探针全对（含第 2 块与跨块缝上的方块）。
64x48 既有单块路径与其余既有判据全部保持 PASS：**18 PASS / 0 FAIL / 1 SKIP**
（SKIP 仍是 win 端"无显示设备"在本机不可复现，原因原样保留）。

## 1. 任务对照表

| 验收项 | 状态 | 证据 |
|---|---|---|
| 1) present 按**行**分块（每块 ≤ 65529 像素），逐块 PutImage，最后同步 | ✅ | `std/x11.qma` `X11_PUT_IMAGE_MAX_PIX=65529` / `x11_put_image_rows` / `x11_enc_put_image_depth_at`；`std/gfx_elf.qma` `_bk_present` 分块循环；每块带 `dst_y`；末尾一次 `GetGeometry` 往返（既有同步机制） |
| 2) 320x240 夹具：clear + 4×4 方块 → present → GetImage 读回，校验和相等；elf 与 arm64 各一次、stdout 逐字节相同；64x48 不回退 | ✅ | `tests/gfx/gfx_bigwin.qma`（[7]/[7b]）；elf `cpu_cs == dc_cs == 88660037`；arm64 同一组数字、11 行 stdout 逐字节相同；64x48 的 [3]/[4]/[5]/[6] 仍 PASS |
| 3) `tests/gfx_test.py` 新增"大窗口分块 present"判据（缺 Xvfb/qemu 时 SKIP 并写原因），既有 16 条不回退 | ✅ | 新增 [7]/[7b]；缺 Xvfb → 两条 SKIP 写原因，缺 qemu-aarch64 → [7b] SKIP 写原因；汇总 18 PASS / 0 FAIL / 1 SKIP（既有 16 PASS 原样） |
| 4) `docs/13-gfx.md` §5 边界更新 | ✅ | §4 单请求长度行、§5 第 9 条重写（"分块后支持大窗口" + 仍存在的边界）、§3 支持矩阵加"大窗口 present"行；`docs/03-stdlib.md` 由 `gen_stdlib_doc.py` 重新生成（文档门禁 PASS） |
| 5) 不改 VERSION、不假绿 | ✅ | `VERSION` 仍 `5.56.0`；X server 拒绝/校验和不符都会有 FAIL 分支；本报告 §5 写明没做到的部分 |
| 6) 提交 + 本报告 | ✅ | 见 git log；报告即本文件 |
| 纪律：不改 `std/gfx.qma` 的零 syscall/零 @ffi 规则 | ✅ | `std/gfx.qma` **未改动**（git diff 无此文件）；syscall 只留在 `std/x11.qma` 传输层、`std/gfx_elf.qma` 走既有路径 |
| 只在 `wt-present` 改动、不碰主树/其它 wt-* | ✅ | 所有写入都在 `/root/Quelmara/wt-present`；主树只读复制了 `build/qlmc.exe`（主树 0 改动） |

## 2. 根因与改法

### 2.1 口径

PutImage 的请求头 `length` 是 **16 位字数**且**含 4 字节请求头**（X11 1.0 §2；
`std/x11.qma` 里 `x11_len_put_image` 的既有口径）：`length = 6 + w*h`。

- 头 24 字节 = 6 字；24bpp 下每像素 1 字；
- 65535 字 − 6 字 = **65529 像素/请求**；
- 320x240 = 76800 像素 → 旧实现 `if npix + 6 > 65535 { return -4 }` 直接失败。

### 2.2 改了什么

`std/x11.qma`（协议层，纯函数）：

- 新增 `pub const X11_PUT_IMAGE_MAX_PIX = 65529`；
- 新增 `pub fn x11_put_image_rows(w) -> int`：`= 65529 / w`（`w <= 0` 或单行
  都放不下时返回 0，调用方显式报错）。320 列 → **204 行 = 65280 像素**；
- 新增 `pub fn x11_enc_put_image_depth_at(..., dst_x, dst_y)`：PutImage 的目标
  位置显式化；既有 `x11_enc_put_image_depth(..., depth)` 改为转发 `(0,0)`
  （**字节输出不变** —— 编码自检夹具 [5d] 的 `put=` 行与 master 相同）；
- 文件头"length 不含请求头"的旧注释纠正为"含"（与正文/代码一致）。

`std/gfx_elf.qma`（present 路径）：

```quelmara
let rows = x11_put_image_rows(w)        // 320 列 → 204 行
if rows < 1 { return X11_ERR_TOO_BIG }  // 只有"单行都放不下"才失败
let raw = _pack_bgrx(gfx_pixels(win), npix)   // 整窗一次打包（既有逻辑）
let mut y = 0
while y < h {
    let mut ch = h - y
    if ch > rows { ch = rows }
    let n = x11_enc_put_image_depth_at(p, wid, gc, w, ch,
                                       raw + y * w * 4, depth, 0, y)  // dst_y = y
    let s = _send(n)
    if s < 0 { mem_free(raw, rawsz); return s }
    y = y + ch
}
mem_free(raw, rawsz)
return _drain_to_geometry(wid)          // 既有同步：GetGeometry 往返
```

- 每块像素数 = `w * ch` ≤ 65529，请求字节数 ≤ 24 + 4×65529 = 262140，
  仍在 `X11_IOBUF`（262144）以内；
- 320x240 实际切法：第 1 块 y=0..203（204 行），第 2 块 y=204..239（36 行）——
  共 2 块。任务说明里的"320 列 → 200 行 = 64000"也是合法切法；实现取
  **最大行数**（204 行 = 65280 ≤ 65529）；
- 同步仍是**一次** `GetGeometry`（排在所有块之后）：它会把前面排队的请求
  先处理完，若某块被 server 拒绝，Error 包会先到，present 返回负值。
  X11 核心协议没有独立的 "Sync" 请求（Xlib 的 `XSync` 也是发 `GetInputFocus`
  等往返请求），本模块既有的同步机制就是 `_drain_to_geometry`，分块后原样
  保留在最后调用一次。

## 3. 真实输出

### 3.1 负向对拍：同一 320x240 窗口，**旧实现** present=-4

方法：把 master `c4e4d3e` 的旧 `std/x11.qma` + `std/gfx_elf.qma` 放到
`/tmp/neg/std/`，同一份最小夹具用本工作树自举的 `/tmp/pres/qlmc_new` 编
（该编译器自举自本工作树的 `bootstrap/qlmc`，未被本任务改过），在 Xvfb :77
（640x480x24）上跑。旧实现编译出的产物返回 -4 本身即证明用的是旧 `std`
（新实现只有 `w > 65529` 才可能返回 -4）：

```text
$ cd /tmp/neg && /tmp/pres/qlmc_new build neg_present.qma --target elf -o /tmp/pres/neg_present2
[qlmc] neg_present.qma -> /tmp/pres/neg_present2  (39951 字节, 子集 S12)  编译 48476 us（进程内）  后端 16573 us  -j2
$ DISPLAY=:77 /tmp/pres/neg_present2
present=-4
err=-4
close=0
```

夹具 `neg_present.qma` 的 main（其余是 import）：

```quelmara
let win = gfx_elf_open(320, 240, "neg", gfx_elf_env("DISPLAY"))
gfx_clear(win, gfx_rgb(1, 2, 3))
print("present=" + gfx_present(win).to_str())
print("err=" + gfx_x11_error().to_str())
```

对应的旧代码（`git show HEAD:std/gfx_elf.qma`，`_bk_present`）：

```quelmara
if npix + 6 > 65535 {          // 76800 + 6 > 65535 → -4
    _x11_set_err(X11_ERR_TOO_BIG)
    return X11_ERR_TOO_BIG
}
```

### 3.2 判据 [7]/[7b] 的原始输出（`python3 tests/gfx_test.py`，默认 PE 编译器）

```text
    $ wine build/qlmc.exe build tests/gfx/gfx_bigwin.qma --target elf -o /tmp/agfx_5zq4ul5o/bigwin_elf
    [qlmc] tests/gfx/gfx_bigwin.qma -> /tmp/agfx_5zq4ul5o/bigwin_elf  (48365 字节, 子集 S12)  编译 72760 us（进程内）  后端 33699 us  -j2
    $ DISPLAY=:90 /tmp/agfx_5zq4ul5o/bigwin_elf
    rc=0
    client=320x240
    chunk_rows=204
    chunk_pix=65280
    chunks=2
    cpu_cs=88660037
    present=0
    readback=0
    dc_cs=88660037
    mismatch=false
    probe_bad=0
    close=0
[PASS] [7] 大窗口分块 present（320x240） —— present=0（旧实现 -4）；2 块、65280 像素/块（≤ 65529）；整窗 cpu_cs == dc_cs == 88660037（DISPLAY=:90）
    $ qlmc build tests/gfx/gfx_bigwin.qma --target arm64 -o /tmp/agfx_5zq4ul5o/bigwin_a64
    [qlmc] tests/gfx/gfx_bigwin.qma -> /tmp/agfx_5zq4ul5o/bigwin_a64  (55008 字节, 子集 S12)  编译 77566 us（进程内）  后端 32291 us  -j2
    $ DISPLAY=:90 qemu-aarch64 /tmp/agfx_5zq4ul5o/bigwin_a64
    rc=0
    client=320x240
    chunk_rows=204
    chunk_pix=65280
    chunks=2
    cpu_cs=88660037
    present=0
    readback=0
    dc_cs=88660037
    mismatch=false
    probe_bad=0
    close=0
[PASS] [7b] arm64 大窗口分块 present（与 x86-64 逐字节相同） —— 11 行 stdout 与 x86-64 逐字节相同；整窗 cpu_cs == dc_cs == 88660037（DISPLAY=:90）
```

（`wine` 在本机偶尔往 stderr 打 `error: XDG_RUNTIME_DIR ...`，与本判据无关，
不影响 rc/像素；上面省略。）

夹具 `tests/gfx/gfx_bigwin.qma` 画的东西：黑底 + 5 个 4×4 方块，
**故意分布在第 1 块、跨块缝、第 2 块与最右列**：

| 方块 | 坐标 | 落在 |
|---|---|---|
| 洋红 | (4, 4) | 第 1 块 |
| 黄 | (312, 4) | 第 1 块，最右列 |
| 青 | (100, 202) 8×4 | **跨块缝**（y=202..205；块 1 末 2 行 + 块 2 头 2 行） |
| 蓝 | (4, 232) | 第 2 块 |
| 白 | (312, 232) | 第 2 块，最右列 |

判据读回后的 15 个设备侧探针（`probe_bad=0`）覆盖以上全部方块 + 5 个背景点
（第 1 块内部、第 2 块内部、缝上下紧邻）。若只发了第 1 块、或 `dst_y` 贴错、
或块边界错一行，整窗校验和与探针都会立刻失败。

### 3.3 协议编码自检（`gfx_x11_enc.qma`，elf 输出；arm64 相同 → [5d]）

```text
put=48020a000100000202000002020002000000000000180000ff000000112200000000000033000000
putat=480208000100000202000002020001000000cc0000180000ff00000011220000
len_cw=9,8
len_put=10
maxpix=65529
rows=204,256,1023,0
len_chunk=65286
```

- `putat` 是新增的分块编码：`length=8` 字（2×1 像素 + 6 字头）、
  `dst-x=0`、`dst-y=204 (0x00cc)`，与 `put=`（dst 0,0）逐字节只差目标位置；
- `rows=204,256,1023,0`：320 列 → 204 行；255 列 → 256 行（257 行会是
  65535 像素，超限）；64 列 → 1023 行；宽 65530 → 0（单行都放不下）；
- `len_chunk=65286` 字 ≤ 65535。

### 3.4 既有路径不回退（64x48，判据 [3]/[4]/[5] 原样 PASS）

```text
    $ DISPLAY=:90 /tmp/agfx_5zq4ul5o/hello_elf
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
```

64x48 在 `x11_put_image_rows(64) = 1023` 下行数被窗口高截断 → **单块**，
编码与 master 相同（[5d] 的 `put=` 行未变）。

### 3.5 判据汇总（`python3 tests/gfx_test.py`，退出码 0）

```text
== 汇总：18 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 10 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 2 个夹具：gfx_hello.qma=50498 字节，gfx_prims.qma=57478 字节
  PASS   [2] win 可跑 —— rc=0 client=64x48
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，本机复现不出'无显示'（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
  PASS   [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
  PASS   [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
  PASS   [5d] arm64 X11 协议编码逐字节相同 —— 12 行 request 字节相同
  PASS   [6] 绘图原语（elf 自证） —— clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败（DISPLAY=:90）
  PASS   [6b] 绘图原语（arm64 自证） —— clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败（DISPLAY=:90）
  PASS   [6c] 原语 stdout elf/arm64 逐字节相同 —— 27 行 stdout 逐字节相同（DISPLAY=:90）
  PASS   [6d] 原语三端 CPU 缓冲一致（win CPU 侧） —— win/elf 的 8 行（cpu_cs+probe_bad）逐字节相同
  PASS   [6e] 原语独立 Python 参考实现对拍 —— 四组 cpu_cs 与独立 Python 参考实现逐字节相同（2438393285 144407525 2309418731 943831786）
  PASS   [7] 大窗口分块 present（320x240） —— present=0（旧实现 -4）；2 块、65280 像素/块（≤ 65529）；整窗 cpu_cs == dc_cs == 88660037（DISPLAY=:90）
  PASS   [7b] arm64 大窗口分块 present（与 x86-64 逐字节相同） —— 11 行 stdout 与 x86-64 逐字节相同；整窗 cpu_cs == dc_cs == 88660037（DISPLAY=:90）
```

既有 17 条记录（16 PASS + 1 SKIP）的状态与 master 基线一致（[1] 的细节计数
因新增夹具从 "9 个组合" 变为 "10 个"）；新增 2 条 PASS。

### 3.6 其它门禁（本工作树，PASS）

```text
$ python3 tools/dev/gen_stdlib_doc.py --check --require-doc
PASS：78 个模块 / 817 个公开函数（内部 590），文档与源码一致
$ python3 tools/dev/check_static_words.py
PASS：std 60 个 static_word 槽位无冲突/无越界/登记一致；...
$ python3 tools/dev/check_docs.py
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
$ python3 tools/dev/check_names.py
PASS：无旧名残留（内容与路径）、无旧扩展名残留、C 运行时符号自洽
$ python3 tools/dev/check_origin.py
PASS：仅依赖标准库、无外部运行时特征、无第三方产物（自有 Python 87800 行）
```

## 4. 判据 [7]/[7b] 怎么判

- 缺 `Xvfb` → [7]/[7b] **SKIP**，原因写 "缺 Xvfb（apt-get install -y xvfb 后复跑）"；
  缺 `qemu-aarch64` → 只 [7b] **SKIP**，原因写 "缺 qemu-aarch64"；
  elf 编译失败时 [7] FAIL、[7b] SKIP（"elf 侧编译失败，无法对拍"）。
- [7]（elf）：`present=0`、`readback=0`、`mismatch=false`、`probe_bad=0`、
  `close=0`、`client=320x240`、`cpu_cs == dc_cs`、`chunk_rows == 65529//320`、
  `chunk_pix == chunk_rows*320 ≤ 65529`、`chunks == ceil(240/chunk_rows) ≥ 2`。
- [7b]（arm64）：同一份源码编 arm64，qemu-aarch64 跑，上述自检全过且
  **stdout 与 x86-64 逐字节相同**。
- Xvfb 用 `-screen 0 640x480x24`（`start_xvfb(screen=...)` 新增参数；既有判据
  仍用 320x200x24），保证整个 320x240 窗口在屏内。

## 5. 诚实边界（没做到 / 没实测）

1. **单次 PutImage 仍有 65529 像素上限** —— 变的只是 present 自动按行切块；
   本版**没启用 BIG-REQUESTS**，也没有用 >65529 像素的单请求。
2. **分块大小没有按 server 报的 `max-request-length` 收敛**：按 16 位 length
   字段算 65529 像素。Xvfb 在 setup 里报 65535 字，与假设一致；**advertise
   更小上限的 X server 未覆盖**（旧实现同样硬编码，不是本任务引入）。
3. **窗口完全在屏内才测过**：判据用 640x480 屏装 320x240 窗口。窗口比屏大、
   或部分在屏外时 X server 对窗口内容的保证（backing store/遮挡）**未测**。
4. **整窗先打包再分块**：present 仍先把整窗转成 4 字节/像素缓冲（320x240 是
   307264 字节），极大窗口的内存峰值**未测**；readback 也是整窗分配。
5. **只测 24bpp 默认 visual**：8/16/32bpp、非默认 visual 未接（既有边界，未变）。
6. **win 端大窗口未测**：本任务只改 X11 present；win 的 `StretchDIBits` 在
   320x240 上没有对应判据。
7. **`probe_bad` 是像素探针不是逐像素全等**：整窗 76800 像素用校验和比较
   （FNV 混合，跨端可复现）+ 15 个设备侧像素探针；没有做"76800 个像素逐个
   比对"的数组比较（校验和相同但像素不同的碰撞概率存在，只是工程上可忽略）。
8. **独立 Python 裁判仍只覆盖 64x48**：`tests/gfx/x11_probe.py`（[4b]）没有
   扩成大窗口/分块版本；[7] 的裁判是 X server 的 `GetImage`（不经过截图），
   分块协议本身没有第二份独立实现交叉验证。
9. **没有做的功能**（既有边界，未变）：光标/键盘事件、字体/文本、缩放、
   双缓冲、多窗口、X11 授权（`~/.Xauthority`）、标题（`ChangeProperty(WM_NAME)`）。

## 6. 复跑

```bash
cd /root/Quelmara/wt-present
python3 tests/gfx_test.py                    # 默认 build/qlmc.exe（PE 走 wine）；期望 18 PASS / 0 FAIL / 1 SKIP
GFX_QLMC=/tmp/pres/qlmc_new python3 tests/gfx_test.py   # 用原生自举编译器（更快）同样 18 PASS
python3 tools/dev/gen_stdlib_doc.py --check --require-doc
```

## 7. 变更文件

| 文件 | 变化 |
|---|---|
| `std/x11.qma` | + `X11_PUT_IMAGE_MAX_PIX`、`x11_put_image_rows`、`x11_enc_put_image_depth_at`；旧 depth 编码转发 (0,0)；文件头 length 口径注释纠正 |
| `std/gfx_elf.qma` | `_bk_present` 按行分块（每块 `dst_y`=块首行），末尾一次 GetGeometry 同步；仅 `w > 65529` 报 `X11_ERR_TOO_BIG` |
| `tests/gfx/gfx_bigwin.qma` | 新增 320x240 分块 present 夹具（5 个方块含跨块缝；整窗校验和 + 15 探针） |
| `tests/gfx_test.py` | `[1]` 编译矩阵加 bigwin；`start_xvfb(screen=...)`；新增 `[7]`/`[7b]` 判据与 `_bigwin_selfcheck`；docstring 同步 |
| `tests/gfx/gfx_x11_enc.qma` | 新增 `putat=`（dst-y=204）、`maxpix=`、`rows=`、`len_chunk=` 的跨端编码自检 |
| `docs/13-gfx.md` | §2.1 present 说明、§3 支持矩阵（大窗口行 + 18 PASS）、§4 单请求长度行、§5 第 9 条重写、§6 复跑说明 |
| `docs/03-stdlib.md` | `gen_stdlib_doc.py` 生成物同步（+2 公开函数；78 模块 / 817 公开函数） |
| `docs/reports/GFX-PRESENT-REPORT.md` | 本报告 |

`VERSION` 未改（`5.56.0`）。
