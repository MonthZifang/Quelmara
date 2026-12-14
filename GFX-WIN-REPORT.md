# GFX-WIN-REPORT —— win 端"真窗口"实测（v5.57，task-9）

> 工作树 `/root/Quelmara/wt-gfxwin`（分支 `gfxwin`，基于 master `3825ac8`）。
> 日期 2026-12-14。环境：wine-10.0（Ubuntu 重打包）、Xvfb 320x200x24、
> mingw-w64 `x86_64-w64-mingw32-gcc`、qlmc = 主树 PE
> `/root/Quelmara/Quelmara/build/qlmc.exe`（md5 `f8e81148…`，复制到
> `build/qlmc.exe`）。**本文件里的输出都是真实命令的真实输出**，没有"应该
> 能跑"的措辞；没做到的写在 §4。

## 0. 结论（一句话版）

`GetLastError()=1400` **不是 qlmc 的 ABI/结构体问题，而是"这个 wine 会话
没有图形驱动"的环境限制**（无 X server / 会话是在无 `DISPLAY` 时创建的）。
它**可以绕过**：起一个 Xvfb（或任何 X server），让 wine 会话在有 `DISPLAY`
时创建 —— mingw C 探针和 qlmc 产物都能建出真窗口（`hwnd≠0`、
`GetDC(hwnd)`、`StretchDIBits` 48 行、窗口 DC 的 `GetPixel=0x00FF00FF`）。
真窗口路径已接进 `std/gfx_win`，旧屏幕 DC 路径保留为回退；`gfx_test.py`
新增 `[2c] hwnd≠0` 判据，win 项仍全 PASS。

## 1. 复现基线

### 1.1 `gfx_test.py` 的 win 项（回退屏幕 DC 路径，无 DISPLAY）

```text
    $ (无 DISPLAY) WINEDEBUG=-all wine /tmp/agfx_0hfvxx98/hello_win.exe
    client=64x48
    hwnd=0
    cpu_cs=3375135557
    present=0
    dib_rows=48
    dc_cs=3375135557
    pix=16711935
    screen_pix=-1
    close=0
[PASS] [2] win 可跑（回退屏幕 DC） —— rc=0 client=64x48 hwnd=0
```

与 v5.55 的基线一致（多出的 `hwnd=0` 是 v5.57 新增判据输出）；`screen_pix=-1`
是回退屏幕 DC 路径的 `CLR_INVALID`，如实保留。

### 1.2 全套判据一次真实运行（`python3 tests/gfx_test.py`）

```text
== 汇总：17 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 9 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 2 个夹具：gfx_hello.qma=50018 字节，gfx_prims.qma=56998 字节
  PASS   [2] win 可跑（回退屏幕 DC） —— rc=0 client=64x48 hwnd=0
  PASS   [2c] win 真窗口（hwnd 非 0） —— hwnd=65626 client=64x48 screen_pix=16711935
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：……（原因见 §4）
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
  PASS   [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同
  PASS   [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
  PASS   [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
  PASS   [6] 绘图原语（elf 自证） —— 四组 cpu_cs==dc_cs、探针 0 失败
  PASS   [6b] 绘图原语（arm64 自证） —— 四组 cpu_cs==dc_cs、探针 0 失败
  PASS   [6c] 原语 stdout elf/arm64 逐字节相同 —— 27 行 stdout 逐字节相同
  PASS   [6d] 原语三端 CPU 缓冲一致（win CPU 侧） —— win/elf 的 8 行逐字节相同
  PASS   [6e] 原语独立 Python 参考实现对拍 —— 四组 cpu_cs 与参考实现逐字节相同
```

`[2c]` 的完整原始输出：

```text
    $ WINEPREFIX=/tmp/agfx_0hfvxx98/winprefix DISPLAY=:90 wine /tmp/agfx_0hfvxx98/hello_win.exe
    client=64x48
    hwnd=65626
    cpu_cs=3375135557
    present=0
    dib_rows=48
    dc_cs=3375135557
    pix=16711935
    screen_pix=16711935
    close=0
[PASS] [2c] win 真窗口（hwnd 非 0） —— hwnd=65626 client=64x48 screen_pix=16711935（窗口 DC 读回品红；DISPLAY=:90）
```

## 2. 实验矩阵（原始输出）

探针：`tests/gfx/win_probe.c`（mingw C，`RegisterClassExW` + `CreateWindowExW`
+ `GetDC(hwnd)` + `StretchDIBits` + `GetPixel`，**不经过 qlmc/std**）。
编译：

```bash
x86_64-w64-mingw32-gcc -O1 -o /tmp/gwin/win_probe.exe tests/gfx/win_probe.c -lgdi32 -luser32
```

隔离用的"轻量前缀"：`drive_c` 软链到默认前缀、复制 `system.reg/user.reg/
userdef.reg/.update-timestamp`、`dosdevices/c:` 指向它 —— 3 MB，不是完整
wineboot（本机一份完整前缀要 1.1 GB / 11 分钟，不适合放判据）。

| # | 条件 | `CreateWindowExW` | `GetLastError` | 结论 |
|---|---|---|---|---|
| A | 独立前缀、无会话、无 `DISPLAY` | `0` | `1400 (0x578)` | 无图形驱动 → nodrv |
| A′ | 同一前缀先跑 A，再带着 `DISPLAY=:88` 跑 | `0` | `1400 (0x578)` | 会话被 nodrv 桌面粘住 |
| C | 独立前缀、会话清掉后 `DISPLAY=:88` | `0x1005a` | `0` | **真窗口** |
| C2 | C 的重复运行（同会话） | `0x2005c` | `0` | 稳定可复现 |
| D | 先 `wine explorer /desktop=gfx,320x200`，再单独跑 exe | `0x1007c` | `0` | 虚拟桌面里同样真窗口 |
| E1 | `WINEDLLOVERRIDES=winex11.drv=b` + `DISPLAY=:88` | `0x20082` | `0` | 强制 builtin 驱动正常 |
| E2 | `WINEDLLOVERRIDES=winex11.drv=d`（禁用）+ `DISPLAY=:88` | `0` | `1400 (0x578)` | 没有 `winex11.drv` 就复现 1400 |

### A：无 `DISPLAY`（独立前缀、无会话）

```text
$ WINEPREFIX=/tmp/gwin/wp2 env -u DISPLAY wine /tmp/gwin/win_probe.exe
DISPLAY=(unset)
screen: cx=1024 cy=768
RegisterClassExW: atom=49188
RegisterClassExW: err=0 (0x0)
CreateWindowExW: hwnd=0000000000000000
CreateWindowExW: err=1400 (0x578)
CreateWindowExW(STATIC): hwnd=0000000000000000 err=1400
[rc=3]
```

### A′：同一前缀、先建了无显示会话，再带 DISPLAY

```text
$ WINEPREFIX=/tmp/gwin/wp2 DISPLAY=:88 wine /tmp/gwin/win_probe.exe
DISPLAY=:88
screen: cx=1024 cy=768
RegisterClassExW: atom=49188
RegisterClassExW: err=0 (0x0)
CreateWindowExW: hwnd=0000000000000000
CreateWindowExW: err=1400 (0x578)
CreateWindowExW(STATIC): hwnd=0000000000000000 err=1400
[rc=3]
```

`screen=1024x768` 是 nodrv 的默认虚拟屏幕；`CreateWindowExW` 仍然是 1400 ——
**这是"会话粘住"的直接证据**（同一前缀、同一 DISPLAY，换个干净会话就成功，见 C）。

### C：独立前缀 + `DISPLAY=:88`（会话清掉后）

```text
$ WINEPREFIX=/tmp/gwin/wp2 DISPLAY=:88 wine /tmp/gwin/win_probe.exe
DISPLAY=:88
screen: cx=320 cy=200
RegisterClassExW: atom=49196
RegisterClassExW: err=0 (0x0)
CreateWindowExW: hwnd=000000000001005a
CreateWindowExW: err=0 (0x0)
client: 64x48
GetDC(hwnd): 000000000b01004c
StretchDIBits: rows=48
GetPixel(4,4): 0x00FF00FF
[rc=0]
```

### D：`wine explorer /desktop=gfx,320x200`（先启桌面，再跑 exe）

```text
$ WINEPREFIX=/tmp/gwin/wp2 DISPLAY=:88 wine explorer /desktop=gfx,320x200
$ DISPLAY=:88 xwininfo -root -tree | grep 'Wine Desktop'
     0x1400004 "gfx - Wine Desktop": ("explorer.exe" "explorer.exe")  320x200+0+0  +0+0
$ WINEPREFIX=/tmp/gwin/wp2 DISPLAY=:88 wine /tmp/gwin/win_probe.exe
DISPLAY=:88
screen: cx=320 cy=200
RegisterClassExW: atom=49200
RegisterClassExW: err=0 (0x0)
CreateWindowExW: hwnd=000000000001007c
CreateWindowExW: err=0 (0x0)
client: 64x48
GetDC(hwnd): 000000000b01004c
StretchDIBits: rows=48
GetPixel(4,4): 0x00FF00FF
[rc=0]
```

### E1/E2：`WINEDLLOVERRIDES`

```text
# E1: WINEDLLOVERRIDES=winex11.drv=b
DISPLAY=:88
screen: cx=320 cy=200
RegisterClassExW: atom=49200
CreateWindowExW: hwnd=0000000000020082
CreateWindowExW: err=0 (0x0)
client: 64x48
GetDC(hwnd): 000000000b01004c
StretchDIBits: rows=48
GetPixel(4,4): 0x00FF00FF
[rc=0]

# E2: WINEDLLOVERRIDES=winex11.drv=d（禁用）
DISPLAY=:88
screen: cx=320 cy=200
RegisterClassExW: atom=49200
CreateWindowExW: hwnd=0000000000000000
CreateWindowExW: err=1400 (0x578)
CreateWindowExW(STATIC): hwnd=0000000000000000 err=1400
[rc=3]
```

### 默认前缀上的干扰（也如实记录）

本机默认 `~/.wine` 当时有别的 wine 会话（服务进程在跑），带 `DISPLAY=:88`
直接跑 C 探针也是 1400/1024x768：

```text
$ DISPLAY=:88 wine /tmp/gwin/win_probe.exe
DISPLAY=:88
screen: cx=320 cy=200
CreateWindowExW: hwnd=0000000000000000
CreateWindowExW: err=1400 (0x578)
```

这与 A′ 是同一件事：**驱动绑定在 wineserver 会话上，不是进程环境变量**。
判据脚本因此用独立轻量前缀（`make_win_prefix`），不去杀别人的 wine 会话。

## 3. 代码改动

### 3.1 `std/gfx_win.qma`

* `_bk_open` 改为**两段式**：
  1. `_try_real_window(w, h, title)`：`RegisterClassExW`（`WNDCLASSEXW`，
     80 字节，自研类名 `QuelmaraGfx` + 4 参数 `WNDPROC`，类名/标题用
     UTF-16）→ `CreateWindowExW(WS_POPUP|WS_VISIBLE, 8, 8, w, h)` →
     `ShowWindow`/`UpdateWindow` → `GetDC(hwnd)`；HWND 存 `static_word(58)`，
     视口偏移 = (0,0)；
  2. 真窗口失败（`hwnd==0`）才退回 v5.55 的 `GetDC(NULL)` 屏幕 DC 路径
     （视口 (8,8)），`gfx_win_hwnd()` 返回 0。
* `_bk_present`/`_bk_readback`/`gfx_win_readback_dib` 两条路径共用：窗口 DC
  或屏幕 DC 上 `StretchDIBits`，同一块位图贴到内存 DC 供 `GetDIBits` 回读。
* `_bk_close` 先 `ReleaseDC(hwnd/0, dc)`，真窗口再 `DestroyWindow`。
* 新增 `pub fn gfx_win_hwnd() -> int`。
* 只新增 FFI 声明，**没有新增 static_word 槽**（57/58/62–68 仍是 REGISTRY
  里 gfx_win 的那一段；`tools/dev/check_static_words.py` 不受影响）。

**两个实测坑（已写进文件头注释）**：

1. `mem_store64(p, w, v)` 的第二参数是 **8 字节字索引**，不是字节偏移。
   写 `WNDCLASSEXW.hInstance`（偏移 24）必须 `mem_store64(wc + 24, 0, inst)`；
   写成 `mem_store64(wc, 24, inst)` 会写到 `wc + 192`，把相邻堆块写穿。
   症状非常有欺骗性：`RegisterClassExW` 返回类原子（成功），
   `CreateWindowExW` 却返回 `0` + `GetLastError()=1411`
   （`ERROR_CLASS_DOES_NOT_EXIST`）。本文件统一用 `_put64(p, off, v)` 包装。
2. `WNDPROC` 是 4 个整数形参；qlmc 的 `@ffi` 整数 ABI 与 Win64 同构，
   **裸函数名作为实参传进去就是代码地址**（`_put64(wc, 8, _gfx_wndproc)`）。
   实测 `CreateWindowExW` 期间的 `WM_NCCREATE/WM_CREATE` 回调不崩，
   `RegisterClassExW` 返回 49200、窗口创建成功。所以**不需要**退回内置
   `STATIC` 类（那也是可行的对照路径，见探针）。

### 3.2 `tests/gfx/gfx_hello_win.qma`

* 新增一行 `hwnd=`（`gfx_win_hwnd()`），判据 [2c] 用它；其余输出格式不变。

### 3.3 `tests/gfx_test.py`

* `[2]` win 可跑：**显式无 DISPLAY** 跑默认前缀，判 `rc=0` + `client=WxH`
  （回退屏幕 DC 路径，`hwnd=0`），保持"没有 X 也能 PASS"。
* `[2c]`（新增）：起 Xvfb + `make_win_prefix()` 建**独立轻量前缀**（`drive_c`
  软链到默认前缀 + 复制注册表，约 3 MB），要求 `hwnd≠0` 且
  `screen_pix=16711935`；缺 Xvfb 时 SKIP。独立前缀 = 独立 wineserver 会话，
  避免被机器上别的无显示 wine 会话粘住（§2 A′）。
* `[2b]` 无显示负向：保持原样（本机仍 `rc=0`，记 SKIP，见 §4）。

### 3.4 `tests/gfx/win_probe.c`

mingw C 对照探针（不经过 qlmc/std），§2 的全部矩阵都用它；文件头写了复跑
命令。保留在仓库里是为了让"1400 是环境还是 qlmc"这个问题下次可以直接重测。

## 4. 没做到 / 诚实边界

1. **真窗口是无边框的 `WS_POPUP`**：本环境无窗口管理器，
   `WS_OVERLAPPEDWINDOW` 的装饰/客户区计算不正常（C 实测：请求 64×48，
   `GetClientRect` 回 111×14）。要标题栏/边框应在真桌面换成 overlapped +
   `AdjustWindowRectEx` + `SetWindowPos`，本版没做。
2. **没有消息循环**：`gfx_pump` 恒返回 0；`WM_CLOSE`/退出语义未接。
   窗口只在进程存活期间存在（`gfx_close` 里 `DestroyWindow`）。
3. **可见性只到"窗口 DC 像素"级**：`GetPixel(hwndDC, 4, 4)=0x00FF00FF` 是
   实测的，窗口也 `ShowWindow` 了；但**没有截图级证据**（无 WM/合成器，
   本版也没接 X 抓图）。"用户肉眼能看见"仍然没有证据。
4. **"无显示 → gfx_win_open 明确失败"仍未复现**：`DISPLAY=""` 时回退屏幕
   DC 路径仍 `rc=0`，`[2b]` 继续记 SKIP。比之前强的是：`CreateWindowExW`
   本身在无驱动时返回 `0` + `1400` 有原始输出（§2 A/E2），且
   `gfx_win_hwnd()=0` 能明确区分当前走的是回退路径。
5. **wine 会话粘性是环境事实，不是代码能修的**：同一前缀只要已经存在一个
   nodrv 桌面，后续带 `DISPLAY` 的进程也会 1400，直到会话消失。判据脚本
   用独立前缀规避；手工复跑时需要 `WINEPREFIX=… wineserver -k` 或换前缀。
6. **没有用 `wine explorer /desktop` 来"绕过无显示"**：它本身也要 X server。
   本任务验证的是"有 X 时真窗口可行"，不是"没有显示设备也能建窗"——
   后者在 wine 里就是 nodrv/1400，没有可行路径。

## 5. 复跑

```bash
# 全套判据（win 回退 + win 真窗口 + elf/arm64）
python3 tests/gfx_test.py

# 单独看 win 真窗口（独立轻量前缀 + Xvfb）
python3 - <<'PY'
import importlib.util, tempfile, shutil
spec = importlib.util.spec_from_file_location("g", "tests/gfx_test.py")
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
t = tempfile.mkdtemp()
try: g.crit_win(t)
finally: shutil.rmtree(t, ignore_errors=True)
PY

# C 探针（不经过 qlmc/std）
x86_64-w64-mingw32-gcc -O1 -o /tmp/win_probe.exe tests/gfx/win_probe.c -lgdi32 -luser32
env -u DISPLAY wine /tmp/win_probe.exe                       # hwnd=0 err=1400
Xvfb :90 -screen 0 320x200x24 & DISPLAY=:90 wine /tmp/win_probe.exe   # hwnd≠0
```
