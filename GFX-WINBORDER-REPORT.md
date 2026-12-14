# GFX-WINBORDER-REPORT —— win 真窗口：overlapped 外框 + AdjustWindowRectEx（v5.58，task-29）

> 工作树 `/root/Quelmara/wt-winborder`（分支 `winborder`，基于 master
> `93e6f92837bc80d280be95e9c2bb18fc4fbae3dc`）。日期 2026-12-14。
> 环境：wine-10.0（Ubuntu 重打包 `10.0~repack-12ubuntu1`）、Xvfb
> `:90`/`:91`/`:95` 320x200x24、mingw-w64 `x86_64-w64-mingw32-gcc` 13-win32、
> qlmc = 主树 PE（sha256 `62cfa212d9ff2203b81d997059ac23ff93a6ea44d6a639b1ef5a65887806b608`）。
> **本文件里的输出都是真实命令的真实输出**，没有"应该能跑"的措辞；没做到的写在 §4。

## 0. 结论（一句话版）

win 端真窗口从 `WS_POPUP`（无边框）改成 **`WS_OVERLAPPEDWINDOW` +
`AdjustWindowRectEx` + `WM_GETMINMAXINFO` + `ShowWindow(SW_SHOWNORMAL)` +
`UpdateWindow`**，并用 **`GetClientRect` 实测客户区严格 w×h** 作为接受条件；
不满足就销毁候选窗口、回滚状态并把 `WS_POPUP` 作为保底。v5.57 记录的
"无 WM 时装饰/客户区计算不正常（请求 64×48 得到客户区 111×14）"被定位为
**wine 的最小跟踪尺寸夹取**（`SM_CXMINTRACK=119`/`SM_CYMINTRACK=34`），
不是装饰计算错误 —— `WNDPROC` 处理 `WM_GETMINMAXINFO` 把
`ptMinTrackSize` 放到 1×1 后夹取消失。实测：客户区 **64×48**、外框
**72×82**、`GetWindowRect - GetClientRect` 四边差值 **(4,30,4,4)** =
`SM_CXFRAME` / `SM_CYFRAME+SM_CYCAPTION`。qlmc 夹具与 mingw C 探针各自独立
取证；`tests/gfx_test.py` 从 **23 PASS / 0 FAIL / 1 SKIP** 变成
**25 PASS / 0 FAIL / 1 SKIP**（新增 [2f]/[2g]，既有 23 条全部不回退）。

## 1. 改动清单

| 文件 | 改了什么 |
|---|---|
| `std/gfx_win.qma` | ① `WNDPROC` 新增 `WM_GETMINMAXINFO` 处理（`ptMinTrackSize=1×1`）；② 新增 `AdjustWindowRectEx` / `GetClientRect` 的 `@ffi` 声明与 `RECT` 辅助（`_i32` 有符号读、`_overlapped_outer`、`_client_size_ok`）；③ `_try_real_window` 改成 overlapped 优先 + `GetClientRect` 实测复核 + `WS_POPUP` 回退（`_try_popup_window`）；④ 回退时回滚 `GW_STATE` 并把 `GW_DESTROY_CNT` **恢复到创建前的值**（不污染 close 幂等判据）；⑤ `gfx_win_client_w/h` 注释改为"实测复核后的请求值" |
| `tests/gfx/gfx_winborder.qma` | **新增** qma 夹具：open 64×48 后**自己声明 user32 FFI**（GetClientRect / GetWindowRect / ClientToScreen / GetWindowLongW / GetSystemMetrics / AdjustWindowRectEx）读回客户区、外框、四边、样式、标题 |
| `tests/gfx/win_border_probe.c` | **新增** mingw C 对照探针（不经过 qlmc/std）：证明 `GetWindowRect - GetClientRect` 差值 = 非客户区度量；含"不处理 `WM_GETMINMAXINFO`"对照组与 `WS_POPUP` 对照组 |
| `tests/gfx/gfx_hello_win.qma` | 增两行：`title_hex`（GetWindowTextW 读回）与 `style`（GWL_STYLE，夹具自己的 FFI），[2c] 用它们确认 overlapped/标题 |
| `tests/gfx_test.py` | `COMPILE_MATRIX` 加 `gfx_winborder.qma@win`；[2c] 增加 overlapped 样式 + 标题逐字节断言；新增 **[2f]**（qma 夹具）与 **[2g]**（C 探针）；新增 `_winborder_selfcheck` / `_border_probe_selfcheck` / `_parse_wh` / `_int_field` / `_border_expected`；缺 wine/Xvfb/mingw 时 SKIP 并写原因 |
| `docs/13-gfx.md` | §2.2 形状说明改成 overlapped + 回退链；§3 矩阵"窗口标题"更新、新增"外框/边框"行；汇总数字 23→25；§4.3 接 [2f]/[2g]；**新增 §4.4**（minmax 定位、实验矩阵、复跑命令、回退演练）；§5.1/§5.4 更新诚实边界；§6 补复跑命令 |
| `docs/03-stdlib.md` | **生成物**：`gen_stdlib_doc.py` 重新生成（`gfx_win_client_w/h` 的文档注释变了，不改它 `check_docs` 会红）。这个文件不在任务书写明的写作用域里 —— 见 §4.6 |
| `VERSION` / `std/gfx.qma` / qlmc 编译器 | **没动** |

## 2. 实现要点

### 2.1 窗口创建选路（`std/gfx_win.qma::_try_real_window`）

```text
RegisterClassExW(QuelmaraGfx, _gfx_wndproc)
  → AdjustWindowRectEx(0,0,64,48, WS_OVERLAPPEDWINDOW, FALSE, 0) = 72×82
  → CreateWindowExW(WS_OVERLAPPEDWINDOW | WS_VISIBLE, 8,8, 72,82)
  → SetWindowTextW(hwnd, title16)
  → ShowWindow(SW_SHOWNORMAL) → UpdateWindow
  → GetClientRect 实测 == 64×48 ?  ── 是 → GetDC(hwnd)，采用 overlapped
                                     └ 否 → DestroyWindow + 回滚状态
                                            → WS_POPUP | WS_VISIBLE（v5.57 保底）
                                                └ 也失败 → 屏幕 DC（无显示会话）
```

回退时用 `destroyed_before` 恢复 `GW_DESTROY_CNT`：候选窗口被销毁会触发一次
`WM_DESTROY`，但它是**后端内部试窗**、不是调用方窗口的生命周期事件，不能
让 [2d] 的"close 三连后 destroy_count 仍为 1"变成假红/假绿。

### 2.2 `WM_GETMINMAXINFO`（`std/gfx_win.qma::_gfx_wndproc`）

`MINMAXINFO.ptMinTrackSize` 在偏移 24（`ptReserved(8)+ptMaxSize(8)+
ptMaxPosition(8)`），x/y 各 4 字节；写成 1×1 后返回 0。这是 v5.57
"装饰计算不正常"的真正修复点：

| 实验（Xvfb 320x200x24，无 WM） | 请求 | `GetClientRect` | `GetWindowRect` |
|---|---|---|---|
| 不调整外框、不处理 minmax | 64×48（外框） | 111×14 | 119×48 |
| `AdjustWindowRectEx`、不处理 minmax | 72×82（外框） | 111×48 | 119×82 |
| `AdjustWindowRectEx` + 处理 minmax（生产） | 72×82（外框） | **64×48** | **72×82** |
| `WS_POPUP`（保底） | 64×48 | 64×48 | 64×48 |

本机 `SM_CXMINTRACK=119` / `SM_CYMINTRACK=34` —— 111 的来源是宽度被夹到
119 外框（119-8=111），不是"标题栏算错"。

## 3. 证据（真实命令 + 原始输出）

### 3.1 mingw C 探针（不经过 qlmc/std；[2g] 就是它）

```bash
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_border_probe.exe \
    tests/gfx/win_border_probe.c -lgdi32 -luser32
DISPLAY=:95 WINEPREFIX=<独立轻量前缀> wine /tmp/win_border_probe.exe
```

```text
DISPLAY=:95
screen: cx=320 cy=200
metrics: SM_CXFRAME=4 SM_CYFRAME=4 SM_CYCAPTION=26 SM_CXMINTRACK=119 SM_CYMINTRACK=34
register QLBorderProbe: atom=49196 err=0
register QLBorderProbeCtl: atom=49197 err=0
adjust: rc=1 outer=72x82 rect=(-4,-30)-(68,52) err=0
adjusted=72x82
frame_x=4
frame_y=4
caption_y=26
expected_border_l=4 expected_border_t=30 expected_border_r=4 expected_border_b=4
create: hwnd=000000000001005a err=0
overlapped: client=64x48 outer=72x82 window_rect=(8,8)-(80,90) client_origin=(12,38)
overlapped: outer_minus_client=8x34
overlapped: border_l=4 border_t=30 border_r=4 border_b=4
client=64x48
outer=72x82
border_l=4
border_t=30
border_r=4
border_b=4
outer_minus_client=8x34
style=0x14cf0000
client_ok=1
outer_ok=1
caption_ok=1
border_ok=1
control_no_minmax: client=111x48 outer=119x82 window_rect=(8,8)-(127,90) client_origin=(12,38)
control_no_minmax: outer_minus_client=8x34
control_no_minmax: border_l=4 border_t=30 border_r=4 border_b=4
control_client=111x48 control_clamped=1
popup: client=64x48 outer=64x48 window_rect=(8,8)-(72,56) client_origin=(8,8)
popup: outer_minus_client=0x0
popup: border_l=0 border_t=0 border_r=0 border_b=0
result=ok
```

读法：
* `border_ok=1` = `GetWindowRect - GetClientRect` 的四边差值分别等于
  `SM_CXFRAME` / `SM_CYFRAME+SM_CYCAPTION` / `SM_CXFRAME` / `SM_CYFRAME`；
* `style=0x14cf0000` = `WS_OVERLAPPEDWINDOW | WS_VISIBLE`（含
  `WS_CAPTION`/`WS_THICKFRAME`）；
* `control_clamped=1` 是**对照**：同样请求 72×82、但 `WNDPROC` 不处理
  `WM_GETMINMAXINFO` 时客户区宽度被夹到 111 —— 这正是 v5.57 误判的来源；
  该组不参与 PASS 判定（有真实 WM 的环境可能不夹）。

### 3.2 qma 夹具（`std/gfx_win` 的真实路径；[2f] 就是它）

```bash
wine build/qlmc.exe build tests/gfx/gfx_winborder.qma --target win -o /tmp/winborder.exe
DISPLAY=:95 WINEPREFIX=<独立轻量前缀> wine /tmp/winborder.exe
```

```text
hwnd_ok=true
client=64x48
outer=72x82
adjusted=72x82
client_rc=1
window_rc=1
client_to_screen_rc=1
adjust_rc=1
border_l=4
border_t=30
border_r=4
border_b=4
outer_minus_client=8x34
frame_x=4
frame_y=4
caption_y=26
style=349110272
title_hex=6700660078002000770069006e0062006f007200640065007200200035003800
close=0
result=ok
```

`style=349110272=0x14CF0000`；`title_hex` = `"gfx winborder 58"` 的 UTF-16LE
（16 码元）。夹具的这些数字来自它**自己的** user32 FFI 调用，不是后端的
`gfx_win_*` 读回口。

### 3.3 `gfx_hello_win`（[2] / [2c]）

```text
client=64x48
hwnd=65626
title_hex=470066007800480065006c006c006f00
style=349110272
cpu_cs=3375135557
present=0
dib_rows=48
dc_cs=3375135557
pix=16711935
screen_pix=16711935
close=0
```

* `title_hex` = `"GfxHello"` 的 UTF-16LE；
* `style=0x14CF0000` → overlapped/caption；
* `client=64x48` 与 v5.57 一致，`screen_pix=16711935` 说明品红仍真的进了
  窗口 DC（overlapped 没有把客户区坐标系搞坏）。

### 3.4 回退分支演练（临时关掉 `WM_GETMINMAXINFO`，没有提交）

把 `WM_GETMINMAXINFO` 分支临时改成永不命中（只在工作副本，随后恢复并比
md5），同一份夹具的实测：

```text
# gfx_hello_win：候选 overlapped 被否决 → WS_POPUP 保底
client=64x48
hwnd=131162
title_hex=470066007800480065006c006c006f00
style=2483027968            # 0x94000000 = WS_POPUP|WS_VISIBLE
present=0
pix=16711935
screen_pix=16711935
close=0

# gfx_title_win：close 幂等/关闭语义在回退路径上不变
destroy_count_after_pump=0
destroy_count_after_bk=1
destroy_count_after_core=1
destroy_count_final=2       # 两个窗口各销毁一次
```

演练还暴露过一个真 bug：回退时把累计销毁计数清零，导致第二个窗口的
`destroy_count_final=1`（[2d] 会红）；已改成恢复"候选窗创建前"的值，上面
`final=2` 是修复后的输出。回退路径下 `gfx_winborder` 的 `style=0x94000000`
（不是 overlapped），[2f] 会因此判红 —— 这正是"没做成 overlapped 就不许
假绿"的闸门。

### 3.5 全量判据（`tests/gfx_test.py`）

```bash
GFX_QLMC=/root/Quelmara/Quelmara/build/qlmc.exe python3 tests/gfx_test.py
```

```text
== 汇总：25 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 14 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 2 个夹具：gfx_hello.qma=54538 字节，gfx_prims.qma=61518 字节
  PASS   [2] win 可跑（回退屏幕 DC） —— rc=0 client=64x48 hwnd=0
  PASS   [2c] win 真窗口（hwnd 非 0） —— hwnd=65626 client=64x48 style=0x14cf0000（overlapped+WS_CAPTION） title_hex=470066007800480065006c006c006f00 screen_pix=16711935（窗口 DC 读回品红；DISPLAY=:91）
  PASS   [2d] win 标题 + 关闭消息循环（GetWindowTextW / WM_CLOSE） —— hwnd=65626 title_hex=6700660078002000…（15 码元逐字节相同）；WM_CLOSE→pump 1/1（粘滞）、窗口仍活着；close 三连后 destroy_count 仍为 1（不重复销毁）；非 ASCII 标题 11 码元逐字节相同
  PASS   [2e] C 探针：GetWindowTextW 逐字节 + WM_CLOSE→pump=1 —— C 探针：title1/title2 的 GetWindowTextW 读回与字面量逐字节相同（含 é/中文）；WM_CLOSE→pump=1、窗口未自动销毁；DestroyWindow 幂等（第二次 rc=0 err=5）
  PASS   [2f] win overlapped 外框（AdjustWindowRectEx / GetClientRect） —— client=64x48（GetClientRect 实测）、outer=72x82 == adjusted=72x82；border=(4,30,4,4) = SM_CXFRAME/SM_CYFRAME+SM_CYCAPTION；style=0x14cf0000 含 WS_CAPTION/WS_THICKFRAME；GetWindowTextW 标题 16 码元逐字节相同
  PASS   [2g] C 探针：外框-客户区差值 = 非客户区度量 —— C 探针：client=64x48、outer=adjusted=72x82；GetWindowRect-GetClientRect = border=(4,30,4,4) 与 SM_CXFRAME/SM_CYFRAME/SM_CYCAPTION 一致
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，本机复现不出'无显示'（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:91）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
  PASS   [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:91）
  PASS   [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
  PASS   [5d] arm64 X11 协议编码逐字节相同 —— 16 行 request 字节相同
  PASS   [6] 绘图原语（elf 自证） —— clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败（DISPLAY=:91）
  PASS   [6b] 绘图原语（arm64 自证） —— clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败（DISPLAY=:91）
  PASS   [6c] 原语 stdout elf/arm64 逐字节相同 —— 27 行 stdout 逐字节相同（DISPLAY=:91）
  PASS   [6d] 原语三端 CPU 缓冲一致（win CPU 侧） —— win/elf 的 8 行（cpu_cs+probe_bad）逐字节相同
  PASS   [6e] 原语独立 Python 参考实现对拍 —— 四组 cpu_cs 与独立 Python 参考实现逐字节相同（2438393285 144407525 2309418731 943831786）
  PASS   [7] 大窗口分块 present（320x240） —— present=0（旧实现 -4）；2 块、65280 像素/块（≤ 65529）；整窗 cpu_cs == dc_cs == 88660037（DISPLAY=:91）
  PASS   [7b] arm64 大窗口分块 present（与 x86-64 逐字节相同） —— 11 行 stdout 与 x86-64 逐字节相同；整窗 cpu_cs == dc_cs == 88660037（DISPLAY=:91）
  PASS   [8] 窗口标题 WM_NAME（elf + arm64，GetProperty 读回） —— elf/arm64 的 WM_NAME 读回均为 wm_name_hex=67667820776d6e616d65203536（STRING，逐字节等于 title）；空标题→无 WM_NAME
  PASS   [8b] 关闭语义 WM_DELETE_WINDOW（elf + arm64，独立客户端发 ClientMessage） —— WM_PROTOCOLS 属性读回为 ATOM[] 且含 WM_DELETE_WINDOW；ClientMessage 投递后 elf/arm64 的 gfx_pump 均返回 1（pump_close=1、close_requested=1），两端 stdout 逐字节相同；空标题端同样成立
```

**既有 23 条全部保留**（名字与判据不变，[2c] 只是在原判据上增加了
overlapped 样式 + 标题断言；[1] 的组合数因新夹具从 13 变 14）。
新 SKIP 仍是原来那条 [2b]（本机复现不出"无显示"），不是新引入的。

## 4. 诚实边界（没做到 / 没实测）

1. **本机没有窗口管理器**：`WS_OVERLAPPEDWINDOW` 的样式/外框/客户区关系是
   user32 的**计算值**；Xvfb 不会画标题栏/边框（装饰由 WM 画）。所以
   "标题栏肉眼可见"仍**没有视觉证据**，判据止于 `GetWindowRect -
   GetClientRect` + 样式位。真桌面（有 WM）下同一路径应显示系统装饰，但
   **本任务没有在真 WM 下实测**（机器上没装 WM，也没有安装）。
2. **回退分支在生产环境未触发**：本机 `WM_GETMINMAXINFO` 修好后 overlapped
   一路通过。回退是安全网；演练（§3.4）证明它可用且 [2d] 语义不变，但
   "某个真实 WM 会改写外框"的场景没测。
3. **只有 wine-10.0 / mingw 13 / Xvfb 320x200x24**：没有原生 Windows 桌面、
   没有高 DPI、没有 64×48 以外的尺寸矩阵。`AdjustWindowRectEx` 的
   非客户区数字（4/30/4/4）依赖本环境度量；判据从 `GetSystemMetrics` 推导，
   不写死（但也没在别的 DPI 下跑过）。
4. **窗口位置固定在 (8,8)**：`ShowWindow` 后的实际位置由 wine 决定；
   没有做居中/多显示器/屏幕外放置。
5. **无视觉/截图级证据**：`screen_pix=16711935` 是窗口 DC 的 `GetPixel`，
   不是屏幕抓图；与 v5.57 相同的边界。
6. `docs/03-stdlib.md` 是**生成物**（`gen_stdlib_doc.py`）：本任务改了
   `gfx_win_client_w/h` 的文档注释，不重新生成 `check_docs` 必红。它不在
   任务书写明的写作用域里，但生成物必须与源码一致；diff 只含 `gfx_win`
   的文档注释与内部函数计数。合并时若别的轨道也动了这个文件，按
   `python3 tools/dev/gen_stdlib_doc.py` 重新生成即可。
7. `check_cases.py` 在本分支与 master 上**同样**红（`tests/t13.qma`、
   `tests/t140_net6.qma`、`tests/t200_ucore.qma` 三个零引用夹具），不是本
   任务引入；本任务没有改 `tests/qlmc_test.py` 的 `CASES`（`tests/gfx/*`
   不在 check_cases 扫描范围）。
8. **没有改 VERSION**（仍是 `5.57.0`）、没有改 `std/gfx.qma` 平台无关层、
   没有改 qlmc 编译器。

## 5. 复跑

```bash
cd /root/Quelmara/wt-winborder
# 全量判据（PE qlmc 走 wine；也可 GFX_QLMC=<native qlmc>）
GFX_QLMC=/root/Quelmara/Quelmara/build/qlmc.exe python3 tests/gfx_test.py

# 只跑 [2f]/[2g] 的最后一段：C 探针
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_border_probe.exe \
    tests/gfx/win_border_probe.c -lgdi32 -luser32
Xvfb :95 -screen 0 320x200x24 &
DISPLAY=:95 WINEPREFIX=<独立前缀> wine /tmp/win_border_probe.exe

# qma 夹具
wine build/qlmc.exe build tests/gfx/gfx_winborder.qma --target win -o /tmp/winborder.exe
DISPLAY=:95 WINEPREFIX=<独立前缀> wine /tmp/winborder.exe
```

> 注意：wine 的图形驱动绑在 wineserver 会话上；若机器上已有"无显示会话"，
> 先 `WINEPREFIX=<你的前缀> wineserver -k`（或用脚本的独立前缀），否则
> `CreateWindowExW` 仍会 1400（`docs/13-gfx.md` §4.2）。

## 6. 门禁（本分支实跑）

| 门禁 | 结果 |
|---|---|
| `python3 tests/gfx_test.py` | 退出码 0，`25 PASS / 0 FAIL / 1 SKIP`（SKIP 是既有的 [2b]） |
| `python3 tools/dev/check_static_words.py` | PASS（没有新增静态字槽） |
| `python3 tools/dev/check_docs.py` | PASS（含 `gen_stdlib_doc.py --check` 的生成物一致性） |
| `python3 tools/dev/check_cases.py` | 退出码 1，与 master 相同（3 个零引用夹具是既有状态，见 §4.7） |
| `VERSION` | 未改（`5.57.0`） |
