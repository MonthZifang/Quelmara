# GFX-WINTITLE-REPORT —— win 端窗口标题 + 关闭消息循环（v5.57，task-17）

> 工作树 `/root/Quelmara/wt-wintitle`（分支 `wintitle`，基于 master `4fb49d7`）。
> 日期 2026-12-14。环境：wine-10.0（Ubuntu 重打包）、Xvfb `:90`/`:91`/`:92`
> 320x200x24、mingw-w64 `x86_64-w64-mingw32-gcc`、qlmc = 主树 PE 复制到
> `build/qlmc.exe`（sha256 `30355c2eb0bf82c3f17dadae94f5fb49e42e252774b6952f04155849bd5d38db`）。
> **本文件里的输出都是真实命令的真实输出**，没有"应该能跑"的措辞；没做到的写在 §4。

## 0. 结论（一句话版）

win 端真窗口路径现在**标题生效**（`SetWindowTextW` → `GetWindowTextW` 读回按
UTF-16LE 逐字节等于传入 title，ASCII 与非 ASCII 都验了）且**关闭语义接通**
（`PeekMessageW/TranslateMessage/DispatchMessageW` 最小消息循环 + 自研
`WNDPROC` 的 `WM_CLOSE/WM_DESTROY`；`PostMessageW(hwnd, WM_CLOSE)` 之后
`gfx_pump` 返回 1 且粘滞，窗口仍活着；`gfx_close` 幂等 —— close 三连之后
`WM_DESTROY` 仍只发生 1 次）。`tests/gfx_test.py` 从 **20 PASS / 0 FAIL / 1 SKIP**
变成 **22 PASS / 0 FAIL / 1 SKIP**（新增 [2d]/[2e]，既有 20 条不回退）。

## 1. 改动清单

| 文件 | 改了什么 |
|---|---|
| `std/gfx_win.qma` | ① 新增 `SetWindowTextW / GetWindowTextW / GetWindowTextLengthW / PeekMessageW / TranslateMessage / DispatchMessageW / IsWindow` 的 `@ffi` 声明；② `_utf16_at` 从"逐字节扩 2 字节"改成**真 UTF-8 → UTF-16 解码**（含代理对与 U+FFFD 容错）；③ `_gfx_wndproc` 处理 `WM_CLOSE`/`WM_DESTROY`；④ `_try_real_window` 建窗后显式 `SetWindowTextW`；⑤ `_bk_pump` 从"恒 0"改成最小消息循环；⑥ `_bk_close` 幂等（只真正 `DestroyWindow` 一次，并回收内存 DC/位图）；⑦ 新增 7 个读回/诊断公开函数（见 §2.4） |
| `tests/gfx/gfx_title_win.qma` | **新增** win 标题 + 关闭语义夹具（ASCII 标题 + 非 ASCII 标题两个窗口；`PostMessageW(hwnd,WM_CLOSE)` 注入；close 三连 + `destroy_count` 证据） |
| `tests/gfx/win_title_probe.c` | **新增** mingw C 对照探针（不经过 qlmc/std）：`GetWindowTextW` 逐字节、`WM_CLOSE` 消息循环、`DestroyWindow` 幂等语义 |
| `tests/gfx_test.py` | `COMPILE_MATRIX` 加 `gfx_title_win.qma@win`；新增 **[2d]**（qlmc 夹具判据）与 **[2e]**（C 探针判据），缺 Xvfb/mingw 时 SKIP 并写原因；`_win_title_selfcheck` / `_c_probe_selfcheck` 两个判据函数 |
| `docs/13-gfx.md` | §2.2 补标题/关闭语义与新增读回口；§3 矩阵"窗口标题"行改成实测 ✅、新增"`gfx_pump` 关闭语义"行；汇总数字 20 → 22 PASS；§5.1/§5.4 更新边界；§6 补复跑命令 |
| `tools/dev/check_static_words.py` | 登记新增的静态字槽 70/71/72（`check_static_words` 本来就会红在"未登记"） |
| `docs/03-stdlib.md` | **生成物**：`gen_stdlib_doc.py` 重新生成（新增公开函数后 `check_docs` 会红）。这个文件不在任务书写明的写作用域里，但不改它 `check_docs` 必红 —— 见 §3.5 |
| `VERSION` / `std/gfx.qma` | **没动**（版本号与平台无关层规则保持不变） |

## 2. 实现要点

### 2.1 `WNDPROC`（`std/gfx_win.qma:395`）

| 消息 | 处理 | 返回值 |
|---|---|---|
| `WM_CLOSE` (16) | `GW_STATE` 置关闭位（粘滞） | **0** —— 不让 `DefWindowProcW` 顺手 `DestroyWindow`；窗口生死由 `gfx_close` 决定 |
| `WM_DESTROY` (2) | `GW_STATE` 置销毁位 + `GW_DESTROY_CNT` 加一 | 0 |
| 其余（含 `WM_NCCREATE/WM_CREATE`） | `DefWindowProcW` | 原样（`WM_NCCREATE` 的返回值是"要不要建窗"开关，不能吞） |

C 探针实测（§3.3）：`WM_CLOSE` 返回 0 时 `IsWindow=1`、`WM_DESTROY` 只在
`DestroyWindow` 时到一次 —— 这个"返回 0 不自动销毁"的语义是按实测定的，不是猜的。

### 2.2 `gfx_pump` 最小消息循环（`std/gfx_win.qma:703`）

```text
hwnd == 0（回退屏幕 DC 路径）           → return 0      （没有窗口就没有队列，不伪造关闭语义）
已置关闭位 / 已销毁                     → return 1      （粘滞）
loop: PeekMessageW(msg, NULL, 0, 0, PM_REMOVE)
      r == 0                            → break
      msg.message == WM_QUIT            → 置关闭位, break   （不派发，它没有窗口）
      TranslateMessage + DispatchMessageW                  （后者进 _gfx_wndproc）
      关闭位已置                        → break
return 1 if 关闭位 else 0
```

`MSG` 结构体缓冲存在静态槽 `GW_MSG` 里**惰性分配一次**、之后复用（每帧 pump
零分配）。消息位置口径：x86-64 的 `MSG` 是 48 字节，`message` 在偏移 8
（`_w32r(msg, 8)`）。

### 2.3 `gfx_close` 幂等（`std/gfx_win.qma:829`）

* 槽位里的 HWND/DC 放掉后立刻清零 → 第二次进来 `hwnd=0/dc=0`，不再 `DestroyWindow`；
* 若窗口是外部销毁的（`WM_DESTROY` 已到、销毁位已置），跳过
  `DestroyWindow`/`ReleaseDC`（窗口 DC 已随窗口失效），只清槽位；
* 同时 `DeleteObject` 掉内存 DC 与兼容位图（v5.57 遗留的 GDI 泄漏）；
* 返回 0 = "这个后端已经没有窗口资源了"（重复调用也 0）；核心层 `gfx_close`
  第二次调用按 `GFX_ERR_NOT_OPEN` 拒绝（平台无关层行为，没改）。

证据（§3.2）：`close_bk1=0 / close_bk2=0 / core_close=0` 之后
`destroy_count_after_bk=1`、`destroy_count_after_core=1` —— `WM_DESTROY` 只到 1 次。

### 2.4 标题与读回口

* `_utf16_at`（`std/gfx_win.qma:319`）：UTF-8 → UTF-16。合法序列解码（拒绝
  overlong / 代理区 / >U+10FFFF / 截断），BMP 外按代理对拆，非法字节写 U+FFFD
  并前进 1 字节；输出 ≤ `n*2+4` 字节。
* `_try_real_window`（`std/gfx_win.qma:418`）：`CreateWindowExW` 成功后
  `SetWindowTextW(hwnd, title16)`，返回值记进 `GW_STATE` bit2。
* 新增公开函数：`gfx_win_title_hex()`（`GetWindowTextW` 读回后按 UTF-16LE 打
  十六进制）、`gfx_win_title_len()`、`gfx_win_title_set_rc()`、
  `gfx_win_is_window()`、`gfx_win_destroy_count()`、`gfx_win_close_requested()`、
  `gfx_win_destroyed()`。
  `title_hex` 的期望值就是 Python 侧 `title.encode("utf-16-le").hex()`
  （`str_alloc(n)` 的长度前缀就是 n，所以分配 `got*4` 而不是 `got*4+1` ——
  多一个字节会多打一个 NUL，实测让比对差一个字符）。

### 2.5 静态字槽（新增 3 个，登记后门禁 PASS）

| 槽 | 用途 |
|---|---|
| 70 | `GW_STATE`：bit0 关闭请求 / bit1 已销毁 / bit2 标题设成功（每次 open 重建窗口时清零） |
| 71 | `GW_DESTROY_CNT`：进程内 `WM_DESTROY` 累计次数（close 幂等证据；**不**随 close 清零） |
| 72 | `GW_MSG`：`MSG` 结构体缓冲指针（pump 复用） |

取 70–72 是"下一个空号"（64–69 已被 `std/gfx_win` 的 64–68 与 `std/gfx_elf`
的 69 占），并同时登记在 `tools/dev/check_static_words.py` 的 `REGISTRY`；
`std/gfx.qma`（平台无关层）一行没改。

## 3. 证据（真实命令 + 真实输出）

### 3.1 全套判据：`22 PASS / 0 FAIL / 1 SKIP`

`python3 tests/gfx_test.py`（真实运行；日志 `/tmp/gfx_full.log`）：

```text
== 汇总：22 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 11 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 2 个夹具：gfx_hello.qma=50018 字节，gfx_prims.qma=56998 字节
  PASS   [2] win 可跑（回退屏幕 DC） —— rc=0 client=64x48 hwnd=0
  PASS   [2c] win 真窗口（hwnd 非 0） —— hwnd=131156 client=64x48 screen_pix=16711935
  PASS   [2d] win 标题 + 关闭消息循环（GetWindowTextW / WM_CLOSE） —— hwnd=131150
  PASS   [2e] C 探针：GetWindowTextW 逐字节 + WM_CLOSE→pump=1
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0（原因见 §4.5）
  PASS   [3] elf 可跑 … [4] … [4b] … [3b] … [5] … [5b] … [5c] … [5d] …
  PASS   [6] … [6b] … [6c] … [6d] … [6e] … [7] … [7b] … [8]
```

（`[1]` 从 10 个组合变 11 个 = 新增 `gfx_title_win.qma@win`；其余 20 条与
`docs/reports/GFX-WIN-REPORT.md`/`docs/reports/GFX-PRESENT-REPORT.md` 里的数字逐项相同 —— 既有判据没回退。）

### 3.2 [2d] qlmc 夹具原始输出（`gfx_title_win.qma`，Xvfb :90 + 独立轻量前缀）

```text
$ wine build/qlmc.exe build tests/gfx/gfx_title_win.qma --target win -o /tmp/wt_ev/title_win.exe
[qlmc] tests/gfx/gfx_title_win.qma -> /tmp/wt_ev/title_win.exe  (35328 字节, 子集 S12)  编译 71524 us（进程内）  后端 29923 us  -j2
$ DISPLAY=:90 WINEPREFIX=/tmp/wtpfx wine /tmp/wt_ev/title_win.exe
opened=1
hwnd=65626
hwnd_ok=true
title_set_rc=1
title_len=15
title_hex=6700660078002000770069006e007400690074006c006500200035003700
pump_idle=0
close_posted=1
pump_after_close=1
pump_again=1
destroy_count_after_pump=0
is_window_after_close=1
close_bk1=0
close_bk2=0
destroy_count_after_bk=1
is_window_after_bk=0
core_close=0
destroy_count_after_core=1
wide_hwnd_ok=true
wide_title_set_rc=1
wide_title_len=11
wide_title_hex=6700660078002000977ae35307689898200035003700
core_close_wide=0
destroy_count_final=2
```

与 Python 侧独立算出的期望值**逐字节相同**：

```text
$ python3 -c 'for t in ("gfx wintitle 57", "gfx 窗口标题 57"): print(t, t.encode("utf-16-le").hex())'
gfx wintitle 57  -> 6700660078002000770069006e007400690074006c006500200035003700
gfx 窗口标题 57  -> 6700660078002000977ae35307689898200035003700
```

读法（每一行都是判据）：
* `title_set_rc=1`：`SetWindowTextW` 成功；`title_len=15`/`11`：`GetWindowTextLengthW`；
  `title_hex`：`GetWindowTextW` 读回的 UTF-16LE 字节（ASCII 15 码元；非 ASCII
  11 码元 = 19 个 UTF-8 字节 → 真解码，不是"每字节扩一倍"）；
* `pump_idle=0`：没有关闭请求时消息循环返回 0；
* `close_posted=1` → `pump_after_close=1` → `pump_again=1`：`WM_CLOSE` 派发到
  WNDPROC、`pump` 返回 1 且**粘滞**；
* `destroy_count_after_pump=0` + `is_window_after_close=1`：pump 只是**报告**
  关闭请求，**没有**顺手销毁窗口；
* `close_bk1=0` / `close_bk2=0` / `destroy_count_after_bk=1` /
  `is_window_after_bk=0` / `core_close=0` / `destroy_count_after_core=1`：
  close 三连，`WM_DESTROY` 只到 1 次（不重复销毁）；
* `destroy_count_final=2`：第二个窗口关闭后累计 2 次 —— 每个窗口恰好一次。

### 3.3 [2e] mingw C 探针原始输出（不经过 qlmc/std）

```text
$ x86_64-w64-mingw32-gcc -O1 -o /tmp/wt_ev/win_title_probe.exe tests/gfx/win_title_probe.c -lgdi32 -luser32
$ DISPLAY=:90 WINEPREFIX=/tmp/wtpfx wine /tmp/wt_ev/win_title_probe.exe
DISPLAY=:90
screen: cx=320 cy=200
RegisterClassExW: atom=49196 err=0
CreateWindowExW: hwnd=000000000001005a err=0
title1: get_window_text_w_len=15 want_len=15 match=1
title_utf16le_hex=51004c00570069006e005400690074006c006500500072006f0062006500
title1_bytes_ok=1
create_title_match=1
SetWindowTextW: rc=1 err=0
title2: get_window_text_w_len=14 want_len=14 match=1
title_utf16le_hex=770069006e002000e90020002d4e876520007400690074006c006500
title2_bytes_ok=1
settext_title_match=1
get_window_text_length_w=14 want_len=14
PostMessageW(WM_CLOSE)=1 err=0
pump_after_close=1 close_msgs=1
is_window_after_close=1
destroy_rc=1 err=0
is_window_after_destroy=0
destroy_twice=0 err=5
destroy_msgs=1
result=ok
```

`title2 = L"win \x00e9 \x4e2d\x6587 title"` 的读回里 `e900`（U+00E9 é）与
`2d4e 8765`（U+4E2D 中 / U+6587 文）逐字节都在 —— W 通路没有被 ANSI 截断。
`destroy_twice=0 err=5`（`ERROR_INVALID_HANDLE`）是"第二次 `DestroyWindow`
本来就失败"的原始事实，也是 qma 侧 close 必须先看销毁位的原因。

### 3.4 回退路径（显式无 DISPLAY）：**不伪造**关闭语义

```text
$ env -u DISPLAY WINEPREFIX=/tmp/wtpfx2 wine /tmp/wt_ev/title_win.exe
opened=1
hwnd=0
hwnd_ok=false
title_set_rc=0
title_len=-1
title_hex=
pump_idle=0
...
pump_after_close=0
pump_again=0
...
close_bk1=0
close_bk2=0
destroy_count_after_bk=0
core_close=0
destroy_count_final=0
```

没有真窗口（`gfx_win_hwnd()=0`）时：`title_len=-1`、`title_hex=""`（不假装 0
长度）、`title_set_rc=0`（根本没调用）、`pump` 恒 0（没有消息队列）。同一环境里
C 探针给出 `CreateWindowExW: hwnd=0 err=1400`（wine nodrv），与 §4 的旧结论一致。

### 3.5 门禁（真实输出）

```text
$ python3 tools/dev/check_static_words.py
PASS：std 63 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确（共 128 个可用）

$ python3 tools/dev/gen_stdlib_doc.py --check
PASS：78 个模块 / 828 个公开函数（内部 612），文档与源码一致

$ python3 tools/dev/check_origin.py            → PASS（无外部运行时特征）
$ python3 tools/dev/check_builtin_arity.py     → PASS（109 个内建 / 表 86 项 / 豁免 23）
$ python3 tools/dev/check_op_names.py          → PASS（92 项 0..91）
$ python3 tools/dev/check_type_annot.py        → 会红：0 处
$ python3 tools/dev/check_ucore_parity.py      → PASS：0 个失败
```

**预先存在的红（不是本分支引入；相关文件我没改过，`git diff` 为空）**：

| 门禁 | 命中 | 说明 |
|---|---|---|
| `check_docs` | `docs/reports/STAGE0-CFIX-REPORT.md:13` 的 `PASS` 计数 166 | base `4fb49d7` 就有的"实测数字外溢"；任务-18（chore2）负责把 166/3 更新成 169/0 |
| `check_names` | `docs/reports/GFX-PRESENT-REPORT.md:255` 含旧名 `rosoto` | base 上就有，与 gfx 标题/关闭无关 |  <!-- legacy-ok: 历史报告对旧名门禁结果的引用，非代码残留 -->
| `check_cases --strict --max-gap 108` | `FAIL：109 个可执行夹具未进真差分级` | base 上就有，任务-18 的棘轮项；`tests/gfx/` 不在 CASES 覆盖面内 |

`check_docs` 的另一条 `docs/03-stdlib.md 与 std/ 源码不一致` 是**本分支引入**的
（新增公开函数），已用 `tools/dev/gen_stdlib_doc.py` 重新生成修掉（生成物：
78 模块 / 821→828 公开函数），重跑 `check_docs` 只剩上表那 1 条预先存在的红。

## 4. 未做到 / 边界（**不假绿**）

1. **没有"用户真的点关闭"的端到端证据**：本环境没有窗口管理器，真窗口是
   `WS_POPUP`（无边框、无标题栏），所以既没有关闭按钮也没有标题栏。
   关闭语义是用 `PostMessageW(hwnd, WM_CLOSE)` 注入验证的（这正是 WM 给窗口
   发关闭时用的同一条消息，C 探针与 qma 夹具同口径）；"鼠标点击 → 关闭"没有验证。
2. **标题栏"看得见"没有视觉证据**：`SetWindowTextW` 生效、`GetWindowTextW`
   读得回来，但 `WS_POPUP` 没有 `WS_CAPTION`，所以标题文本**不会画在标题栏上**；
   真桌面上要标题栏需要换 overlapped + `AdjustWindowRectEx` + `SetWindowPos`
   （v5.57 的旧结论不变：本环境无 WM 时 overlapped 的客户区计算不正常）。
3. **消息循环只处理 `WM_CLOSE/WM_DESTROY/WM_QUIT`**：键盘/鼠标/绘制消息全部
   交给 `DefWindowProcW`；没有 `WM_PAINT` 重绘、没有输入事件队列 API。
   `gfx_pump` 只做"抽干 + 派发 + 报告关闭请求"。
4. **UTF-8 标题的边界**：解码器支持到 U+10FFFF（4 字节 → 代理对），但判据只
   覆盖 ASCII 与 BMP（é / 中文）；4 字节码点（emoji）与超长标题（UTF-16 >
   32k 码元）**没有实测**。
5. **`[2b]`（win 无显示 → 明确失败）仍是 SKIP**：`DISPLAY=""` 时 wine 仍能
   `GetDC(NULL)` 成功（本机有别的 X server 兜底），复现不出"无显示"；这条
   与 v5.57 的登记一致，且不在本任务范围内（没有改它，也没把它写成 PASS）。
6. **`docs/06-status.md` 的 AGFX 表仍是旧口径**（"win 不是真窗口 / 未做：标题
   WM_NAME"）—— 该文件被任务-18（chore2）持有写作用域，本任务按验收只改了
   `docs/13-gfx.md`；建议文档同步任务一并更新，否则两处口径不一致。
7. **`check_docs` / `check_names` / `check_cases` 的 3 条预先存在的红**（§3.5）
   不是本分支引入，本任务没有修（避免越界改别人的文件）。

## 5. 复跑方法

```bash
python3 tests/gfx_test.py                    # 全套；缺 Xvfb/wine/mingw 时 SKIP 不 FAIL
# 只看 win 标题 + 关闭语义（[2d]/[2e]）：
python3 -c 'import sys,tempfile; sys.path.insert(0,"tests"); import gfx_test as g; g.crit_win(tempfile.mkdtemp())'
# 手工复跑（真窗口需要 X server + 独立 wineserver 会话，见 docs/13-gfx.md §4.2）：
Xvfb :90 -screen 0 320x200x24 &
WINEPREFIX=<独立前缀> DISPLAY=:90 wine build/qlmc.exe build tests/gfx/gfx_title_win.qma --target win -o /tmp/title_win.exe
WINEPREFIX=<独立前缀> DISPLAY=:90 wine /tmp/title_win.exe
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_title_probe.exe tests/gfx/win_title_probe.c -lgdi32 -luser32
WINEPREFIX=<独立前缀> DISPLAY=:90 wine /tmp/win_title_probe.exe
```

判据口径：`title_hex` 必须等于 `title.encode("utf-16-le").hex()`；
`pump_after_close` / `pump_again` 必须 1；`destroy_count_after_bk` /
`destroy_count_after_core` 必须 1（close 三连不重复销毁）。

## 6. 与 task-20（wmdel，elf/arm64 WM_DELETE_WINDOW）的重叠提示

task-20 的写作用域与本任务在 `tests/gfx`、`tests/gfx_test.py`、`docs/13-gfx.md`
三处重叠（`std/x11.qma` / `std/gfx_elf.qma` 不重叠）。本分支的落点：
* `tests/gfx_test.py`：新增函数在 `crit_win` 之前（约 L213–L310），`[2d]/[2e]`
  执行块在 `crit_win` 的 `try/else` 内、`[2c]` 之后（约 L390–L450）；
* `docs/13-gfx.md`：§2.2 末尾两段、§3 的"窗口标题"行与新增"`gfx_pump` 关闭
  语义"行、§3 汇总数字、§5.1/§5.4 的措辞、§6 复跑命令。
合并时若冲突，以"两边的新增行都保留"为准（task-20 的是 elf/arm64 列与
§5.7，本任务的是 win 列与 §5.1/§5.4）。
