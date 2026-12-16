# GFX-WMDELETE-REPORT —— elf / arm64 关闭语义（WM_DELETE_WINDOW）

> 任务：`team_task_get task-20`（gfx elf/arm64：WM_DELETE_WINDOW 关闭语义）。
> 工作树：`/root/Quelmara/wt-wmdel`（分支 `wmdel`，基于 master `e364810`）。
> 编译器：`build/qlmc.exe`（从主树复制；PE32+，md5 `6d48d62799072a2df7995239f4100793`）。
> 环境：Xvfb `2:21.1.22`（320x200x24）、qemu-aarch64 `10.2.1`、wine `10.0`、Python `3.14.4`；
> **未改 VERSION**（仍 `5.56.0`）。

## 0. 结论

`std/gfx_elf` 建窗后现在**无条件**做 ICCCM 关闭协商（与标题是否为空无关）：

1. `InternAtom("WM_PROTOCOLS")` + `InternAtom("WM_DELETE_WINDOW")`；
2. `ChangeProperty(window, WM_PROTOCOLS, type=ATOM(4), format=32, nitems=1,
   data=WM_DELETE_WINDOW)`；
3. `std/x11` 的事件解析新增 `ClientMessage` 分支：
   `message_type == WM_PROTOCOLS && data[0] == WM_DELETE_WINDOW` → 关闭；
4. `gfx_pump` 收到它**置关闭标志并返回 1**（销毁标志幂等；Expose/MapNotify/
   DestroyNotify 既有语义不变）。

验证由**独立纯 Python X11 客户端**完成（不 import qlmc/std）：先从 X server
`GetProperty(WM_PROTOCOLS)` 读回属性（实测 `wm_protocols_hex=e8000000`，
type=ATOM/format=32，含 `WM_DELETE_WINDOW` atom `0xe8`），再按 ICCCM 发
`SendEvent(ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW))`；qlmc 夹具
`gfx_pump` 返回 1，elf 与 qemu-aarch64 arm64 两端 stdout **逐字节相同**：

```
opened=1
pump_close=1
close_requested=1
close=0
```

`tests/gfx_test.py` 整跑：**21 PASS / 0 FAIL / 1 SKIP**（SKIP 是既有的
`[2b]` win 无显示不可复现；既有 20 条全部保持 PASS，新增的正是 `[8b]`）。
同一提交内连跑两次（`/tmp/wmd/gfx_test_after.log`、`/tmp/wmd/gfx_test_final.log`），
汇总均为 21 PASS / 0 FAIL / 1 SKIP、退出码 0。

## 1. 改动清单

### 1.1 `std/x11.qma`（协议编解码，纯函数，架构无关）

| 项 | 说明 |
|---|---|
| `X11_ATOM_ATOM = 4` | 预定义原子 `XA_ATOM`（`WM_PROTOCOLS` 属性的类型） |
| `X11_WM_PROTOCOLS` / `X11_WM_DELETE_WINDOW` | 两个 ICCCM 原子名（字面量只写一处） |
| `x11_ev_client_type(p)` | **修正偏移**：`message_type` 在 `p+8`，旧实现读 `p+4`（那是 window）。该函数此前无调用点，v5.57 接关闭判据才暴露 |
| `x11_ev_is_client_message(p)` | event code == 33 |
| `x11_ev_is_wm_delete(p, wm_protocols, wm_delete)` | 三条判据：ClientMessage + `message_type == wm_protocols` + `data[0] == wm_delete`；atom 是运行期值，函数保持纯函数 |

`ClientMessage` 布局（写进 doc comment，供以后复核）：
`+0 type(33) +1 format +2 sequence +4 window +8 message_type +12 data[0..4]`。

### 1.2 `std/gfx_elf.qma`

| 项 | 说明 |
|---|---|
| static 槽 70/71/72 | `WM_PROTOCOLS` atom、`WM_DELETE_WINDOW` atom、关闭标志；已登记进 `tools/dev/check_static_words.py` 的 `REGISTRY` |
| `_setup_close_negotiation(wid, p)` | 建窗后无条件执行：两次 `InternAtom`（Reply 必须读走，否则会把下一次 `GetGeometry` 的 Reply 顶掉）+ `ChangeProperty`；server 回 Error / 空 atom 都显式返回负错误码 |
| `_bk_open` 第 6 步 | 建窗 + Map + 标题之后调用上面的函数（空标题也执行） |
| `_bk_pump` | 收到 `ClientMessage` 且三条件成立 → 关闭标志置 1、返回 1；标志已置位时后续调用直接返回 1（幂等）。DestroyNotify 分支保持"置标志 + 返回 1" |
| `gfx_elf_close_requested()` | 诊断 getter：关闭标志（0/1） |

### 1.3 判据与夹具

| 文件 | 说明 |
|---|---|
| `tests/gfx/gfx_close.qma`（新） | 开 64×48 窗（默认标题 `gfx close wmdelete`；`GFX_CLOSE_EMPTY=1` 传空标题），`gfx_pump` 忙循环直到非 0；打印 `opened/pump_close/close_requested/close` 后 `exit(last != 1)`。**不打 wid**（每次连接都不同），保证两端 stdout 可逐字节比较 |
| `tests/gfx/x11_close.py`（新） | 独立纯 Python X11 客户端：`InternAtom`(only_if_exists) / `QueryTree` / `GetProperty(WM_PROTOCOLS)` / `SendEvent`；打印 `window=... contains_wm_delete=True`、`sent=1`、`window_gone=1`；退出码 0/1/2/3 |
| `tests/gfx_test.py` | 新增 `[8b]` 判据（缺 Xvfb/qemu-aarch64/探针时 SKIP）：elf、arm64、空标题各一次；要求探针 rc=0、夹具 rc=0、stdout 有 `pump_close=1`/`close_requested=1`/`close=0`、elf 与 arm64 stdout 逐字节相同；`COMPILE_MATRIX` 加 `gfx_close.qma`（elf/arm64） |

### 1.4 文档

| 文件 | 说明 |
|---|---|
| `docs/13-gfx.md` | 状态头（v5.57，关闭语义）、§2.3 关闭协商、§3 支持矩阵新增一行、§3 判据计数 20→21 并补 `[8b]`、§4b 新增三行协议口径（ClientMessage 偏移 / WM_DELETE_WINDOW 协商 / SendEvent）、§5 第 7 条由"未接"改为"已接 + 判据 + 边界"、§6 复跑命令 |
| `docs/03-stdlib.md` | `python3 tools/dev/gen_stdlib_doc.py` 重新生成（78 模块 / 824 公开函数 / 606 内部函数；`--check --require-doc` PASS） |
| `tools/dev/check_static_words.py` | `REGISTRY` 登记 70/71/72 |

## 2. 一个被测出来的解析 bug（不是"顺手改"）

`std/x11` 旧版 `x11_ev_client_type(p)` 读 `p + 4`。按 X11 1.0 的
`ClientMessage` 布局，`+4` 是 **window**，`message_type` 在 **`+8`**：

```
+0 type(1)=33  +1 format(1)  +2 sequence(2)  +4 window(4)
+8 message_type(4)  +12 data[5]×4
```

该函数此前**没有调用点**，所以偏移错误一直没暴露；接上关闭判据后，
`message_type == WM_PROTOCOLS` 会永远不成立（表现为 `pump_close=0`）。
修正后 `[8b]` 才转绿。独立客户端 `tests/gfx/x11_close.py` 的 `struct.pack`
是从 `+8` 写 `message_type` 的，与 X server 实际投递的字节一致。

## 3. 真实输出（可逐条复跑）

### 3.1 编译（elf / arm64）

```
$ wine build/qlmc.exe build tests/gfx/gfx_close.qma --target elf -o /tmp/wmd/close_elf
[qlmc] tests/gfx/gfx_close.qma -> /tmp/wmd/close_elf  (45305 字节, 子集 S12)  编译 65039 us（进程内）  后端 24189 us  -j2
$ wine build/qlmc.exe build tests/gfx/gfx_close.qma --target arm64 -o /tmp/wmd/close_a64
[qlmc] tests/gfx/gfx_close.qma -> /tmp/wmd/close_a64  (53242 字节, 子集 S12)  编译 67980 us（进程内）  后端 23435 us  -j2
```

### 3.2 elf 端（Xvfb :110）

```
$ DISPLAY=:110 /tmp/wmd/close_elf &
$ python3 tests/gfx/x11_close.py --display :110
server: root=0x21f wm_protocols_atom=0xe7 wm_delete_atom=0xe8
window=0x200002 wm_protocols_hex=e8000000 words=0xe8 contains_wm_delete=True
sent=1 wid=0x200002 client_message=ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)
window_gone=1 wid=0x200002
# 夹具 stdout / rc
opened=1
pump_close=1
close_requested=1
close=0
rc=0
```

### 3.3 arm64 端（qemu-aarch64，同一 Xvfb）

```
$ DISPLAY=:110 qemu-aarch64 /tmp/wmd/close_a64 &
$ python3 tests/gfx/x11_close.py --display :110
server: root=0x21f wm_protocols_atom=0xe7 wm_delete_atom=0xe8
window=0x200002 wm_protocols_hex=e8000000 words=0xe8 contains_wm_delete=True
sent=1 wid=0x200002 client_message=ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)
window_gone=1 wid=0x200002
# 夹具 stdout / rc
opened=1
pump_close=1
close_requested=1
close=0
rc=0
$ cmp /tmp/wmd/close_elf.out /tmp/wmd/close_a64.out && echo BYTE-IDENTICAL
BYTE-IDENTICAL
```

### 3.4 空标题端（关闭协商不依赖 WM_NAME 分支）

```
$ DISPLAY=:110 GFX_CLOSE_EMPTY=1 /tmp/wmd/close_elf &
$ python3 tests/gfx/x11_close.py --display :110
window=0x200002 wm_protocols_hex=e8000000 words=0xe8 contains_wm_delete=True
sent=1 wid=0x200002 ...
window_gone=1 wid=0x200002
# 夹具 stdout：opened=1 / pump_close=1 / close_requested=1 / close=0，rc=0
```

### 3.5 `tests/gfx_test.py` 整跑（`[8b]` 段原文）

```
    $ wine build/qlmc.exe build tests/gfx/gfx_close.qma --target elf -o .../close_elf
    [qlmc] ... (45305 字节, 子集 S12)
    $ wine build/qlmc.exe build tests/gfx/gfx_close.qma --target arm64 -o .../close_a64
    [qlmc] ... (53242 字节, 子集 S12)
    $ DISPLAY=:91 .../close_elf
    $ /root/Quelmara/wt-wmdel/tests/gfx/x11_close.py --display :91
    server: root=0x21f wm_protocols_atom=0xe7 wm_delete_atom=0xe8
    window=0x200002 wm_protocols_hex=e8000000 words=0xe8 contains_wm_delete=True
    sent=1 wid=0x200002 client_message=ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)
    window_gone=1 wid=0x200002
    opened=1
    pump_close=1
    close_requested=1
    close=0
    [elf]   夹具 rc=0 探针 rc=0；...
    $ DISPLAY=:91 qemu-aarch64 .../close_a64
    ...（同上四行探针输出）...
    opened=1
    pump_close=1
    close_requested=1
    close=0
    [arm64] 夹具 rc=0 探针 rc=0；...
    $ DISPLAY=:91 .../close_elf          # 空标题（GFX_CLOSE_EMPTY=1）
    ...（同上）...
    [空标题] 夹具 rc=0 探针 rc=0；...
[PASS] [8b] 关闭语义 WM_DELETE_WINDOW（elf + arm64，独立客户端发 ClientMessage） ——
    WM_PROTOCOLS 属性读回为 ATOM[] 且含 WM_DELETE_WINDOW；ClientMessage 投递后
    elf/arm64 的 gfx_pump 均返回 1（pump_close=1、close_requested=1），两端
    stdout 逐字节相同；空标题端同样成立

== 汇总：21 PASS / 0 FAIL / 1 SKIP ==
```

这是**两次独立整跑**的同一结果（改动后一次、提交前一次）；`[8b]` 还单独
重复跑过两次，均为 PASS（不依赖单次时序巧合）。

既有判据逐条仍为 PASS（`[1]` 的 12 个编译组合、`[3]`、`[4]`、`[4b]`、
`[5]/[5b]/[5c]/[5d]`、`[6]/[6b]/[6c]/[6d]/[6e]`、`[7]/[7b]`、`[8]`），
`[2b]` 仍是既有 SKIP（win 无显示不可复现，原因与本次改动无关）。

### 3.6 门禁

```
$ python3 tools/dev/check_static_words.py
PASS：std 63 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确（共 128 个可用）

$ python3 tools/dev/gen_stdlib_doc.py --check --require-doc
PASS：78 个模块 / 824 个公开函数（内部 606），文档与源码一致

$ python3 tools/dev/check_docs.py
FAIL docs/reports/ELF-STRTOD-REPORT.md:17      命中：通过 253 项
FAIL docs/reports/STAGE0-CFIX-REPORT.md:13     命中：通过 166 项
FAIL：2 处文档问题
```

`check_docs.py` 的两条红**是基线既有**：两份报告都来自已合入 master 的其它
任务（`docs/reports/ELF-STRTOD-REPORT.md` / `docs/reports/STAGE0-CFIX-REPORT.md`），本次提交
`git status` 未触碰它们；本次新增/修改的文档与报告没有新增门禁命中。

## 4. 未做到 / 边界（诚实登记）

1. **没有窗口管理器的视觉证据**：本环境无 WM，"用户真的点了标题栏关闭
   按钮"无法复现；判据用独立客户端模拟 WM 的 `SendEvent(event-mask=0)`
   （X11 1.0 §11.2：投给创建窗口的客户端）。真 WM 下的事件字节形态未被覆盖。
2. **只做 `WM_DELETE_WINDOW`**：其它 WM_PROTOCOLS（如 `WM_TAKE_FOCUS`）没做，
   `WM_PROTOCOLS` 属性里只有一个原子。
3. **收到关闭消息不自动 exit**：`gfx_pump` 只把 1 交给调用方；`gfx_close`
   仍然只 FreeGC + 关连接（不发 DestroyWindow）。`_bk_pump` 的关闭标志
   幂等（置位后每次都返回 1，直到下一次建窗清 0）。
4. **arm64 是 qemu-aarch64 用户态**：不是真实 ARM 硬件；X server 仍是 x86 主机上的
   Xvfb。结论限于"同一份源码、两个目标后端、同一协议字节"。
5. **win 端关闭语义不在本任务**（`gfx_pump` 仍恒 0，见 `team_task_get task-17`；
   `docs/13-gfx.md` §3 矩阵里 win 行保持"未接"）。
6. **事件解析只测了 format=32** 的 ClientMessage（ICCCM 只允许 32）。
7. **VERSION 未改**（仍 `5.56.0`），未新建版本目录 —— 与近期同版本补丁
   （wmname / cfix2 / strtod）的提交口径一致。

## 5. 复跑

```bash
# 全量判据（含新增 [8b]）
python3 tests/gfx_test.py

# 只跑 [8b]（不经全量，便于快速回归）
python3 - <<'PY'
import sys, tempfile
sys.path.insert(0, 'tests')
import gfx_test
gfx_test.crit_close(tempfile.mkdtemp())
PY

# 手工端到端（见 §3.2）
Xvfb :110 -screen 0 320x200x24 &
wine build/qlmc.exe build tests/gfx/gfx_close.qma --target elf -o /tmp/gfx_close
chmod +x /tmp/gfx_close
DISPLAY=:110 /tmp/gfx_close & python3 tests/gfx/x11_close.py --display :110
```
