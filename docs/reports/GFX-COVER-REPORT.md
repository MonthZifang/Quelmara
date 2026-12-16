# docs/reports/GFX-COVER-REPORT.md —— 三端图形绘图原语回归扩面（gfxcov）

> 分支：`gfxcov`；基线：`41637bed8f1978834e033a97e1015929d8bde1ad`（master HEAD，
> v5.56 块 4 合并态）。
> 代码提交：`13724be`（本报告随后单独提交）。
> 编译器：主树 `build/qlmc.exe`，md5 `f8e81148bd2c3fad0d9fe998b5a77a54`
> （复制到本工作树 `build/qlmc.exe`，`build/` 已 gitignore）。
> 环境：wine 10.0 / Xvfb 320x200x24 / qemu-aarch64，实测日期 2026-12-14。

## 1. 结论

把 v5.56 的"hello 一个 4×4 方块"像素证据，扩成 **clear / fill_rect / line /
circle 四组绘图原语**，并新增 5 条判据（`[6]`…`[6e]`）。**实跑结果：
16 PASS / 0 FAIL / 1 SKIP**（唯一的 SKIP 是原有的 `[2b]` "win 无显示设备不可
复现"，原因原样保留）。原有 12 条判据**全部保留且与基线一致**（11 PASS +
1 SKIP），无回退。

四组原语在三端产出的数字（详见 §4.2）：

| 原语组 | CPU 缓冲 checksum（win / elf / arm64 相同） | 设备侧 checksum（X server GetImage） |
|---|---|---|
| `clear`    | `2438393285` | `2438393285` |
| `fillrect` | `144407525`  | `144407525`  |
| `line`     | `2309418731` | `2309418731` |
| `circle`   | `943831786`  | `943831786`  |

- elf 与 arm64 的完整 stdout **27 行逐字节相同**（`[6c]`）；
- 每组的 `cpu_cs == dc_cs`、`mismatch=false`、`present=0`、`readback=0`
  （`[6]`/`[6b]`，X server 是裁判）；
- 每组的**语义探针** `probe_bad=0`：形状真的画出来了（不是"两端一起画空"）；
- win 端 CPU 侧的 `cpu_cs` 与 elf **逐字节相同**（`[6d]`）——平台无关核心
  的"三端同一块 CPU 缓冲"有了第三个端的数字；
- 独立 Python 参考实现算出同样四个数（`[6e]`）——挡住"两端一起画错但
  彼此一致"的假绿。

手工复跑（`DISPLAY=:99`，`diff` 无输出、stdout sha256 相同
`2ab4ee8166f28980168aa29caa8a26ff3024d65c461ceff72c2cae54cb730c5a`）见 §4.3。

## 2. 改法（只动 tests/；不碰 std / VERSION / bootstrap）

| 文件 | 变更 | 作用 |
|---|---|---|
| `tests/gfx/gfx_prims.qma` | **新增**（201 行） | elf / arm64 **同一份源码**的原语夹具：四组原语，每组 `dump()` 打印 `cpu_cs / present / readback / dc_cs / mismatch`，并在 readback 之后做像素级语义探针 |
| `tests/gfx/gfx_prims_win.qma` | **新增**（131 行） | win 端**只做 CPU 侧**：同一段绘图代码 + 同一组语义探针，输出 `*_cpu_cs` / `*_probe_bad`（设备侧证据仍由 `gfx_hello_win.qma` 的 GetDIBits 通路负责，不动它） |
| `tests/gfx/prims_ref.py` | **新增**（169 行） | 独立 Python 参考实现：不经过 qlmc / std / X server，按同一套算法重画并算同公式 checksum |
| `tests/gfx_test.py` | +245 / −10 行 | `[1]` 编译矩阵 +2 个组合；`[1b]` 扩成编 hello + prims；新增 `crit_prims()`（`[6]`…`[6e]`）；`crit_win`/`crit_elf`/`crit_arm64` 等原有判据的判定逻辑**未改** |

**没有改**：`std/gfx.qma`（"零 syscall、零 @ffi、零平台分支"规则原样）、
`std/gfx_elf.qma`、`std/gfx_win.qma`、`std/x11.qma`、`VERSION`、
`bootstrap/qlmc/qlmc.qma`、`tests/gfx/gfx_hello*.qma`、`tests/gfx/x11_probe.py`。

夹具设计要点：

1. **同一份业务代码**：`gfx_prims.qma` 用 `--target elf` 与 `--target arm64`
   各编一次，绘图序列/输出格式完全是同一份源码（满足"三端同一段业务代码"
   的要求；装配行不同是语言没有条件编译的既有约束，见 `docs/13-gfx.md §1`）。
2. **每原语两侧校验和**：`dump(label)` 先算 CPU 缓冲整窗 checksum，再
   `gfx_present` + `gfx_readback`（X server `GetImage`）把设备像素拷回缓冲后
   再算一次；两次相等才算该组通过。累计绘制（后一组在前一组的 device 回读
   结果上继续画），所以最后一组 checksum 覆盖全部四组形状。
3. **语义探针在 readback 之后取**：`gfx_get_pixel` 读到的是 X server 的裁决
   （不是我们自己的中间缓冲）；`probe_bad` 用固定期望色检查形状，防止
   "两端画出同一块全背景"也通过校验和判据。
4. **边界与端点**：`gfx_fill_rect` 画 4 块（两块窗内、一块左上被裁、一块
   右下越界）；`gfx_line` 画横/竖/45°斜/陡斜 4 条并检查端点像素（端点含）；
   `gfx_circle` 画 r=7、r=9 两个小圆，检查 4 个轴向顶点 + 八分对称点，并
   检查圆心仍是背景（轮廓不填充）。

## 3. 判据语义（新增 5 条）

| 编号 | 判据 | 判定 |
|---|---|---|
| `[6]` | 绘图原语 elf 自证 | 四组 `present=0`、`readback=0`、`mismatch=false`、`probe_bad=0`、`cpu_cs==dc_cs`、`bad_total=0`，且 rc=0 |
| `[6b]` | 绘图原语 arm64 自证 | 同 `[6]`，产物经 `qemu-aarch64` + Xvfb 执行 |
| `[6c]` | 原语 stdout elf/arm64 逐字节相同 | 两端 rc=0 且完整 stdout **逐字节**相等（27 行；不信 rc 只信数字） |
| `[6d]` | 原语三端 CPU 缓冲一致 | win 的 8 行（4 组 `cpu_cs` + 4 组 `probe_bad`）与 elf 逐字节相同（elf==arm64 已由 `[6c]` 证明） |
| `[6e]` | 独立 Python 参考实现对拍 | `prims_ref.py` 的四组 `cpu_cs` 与 elf 输出逐字节相同 |

**SKIP 规则（不假绿）**：缺 Xvfb → `[6]`…`[6e]` 全部 SKIP 并写"缺 Xvfb"
（实测输出见 §4.4）；缺 `qemu-aarch64` → `[6b]`/`[6c]` SKIP 写"缺
qemu-aarch64"，`[6]`/`[6d]`/`[6e]` 仍真跑；缺 wine → `[6d]` SKIP 写"缺
wine"；elf 输出不完整时 `[6d]`/`[6e]` SKIP 并写出缺几行，不判 PASS。

## 4. 实跑输出（真实记录）

### 4.1 `python3 tests/gfx_test.py`（本工作树，默认 `build/qlmc.exe`）

```
$ python3 tests/gfx_test.py
...
== 汇总：16 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 9 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 2 个夹具：gfx_hello.qma=50018 字节，gfx_prims.qma=56998 字节
  PASS   [2] win 可跑 —— rc=0 client=64x48
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，本机复现不出'无显示'（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
  PASS   [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
  PASS   [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
  PASS   [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
  PASS   [6] 绘图原语（elf 自证） —— clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败（DISPLAY=:90）
  PASS   [6b] 绘图原语（arm64 自证） —— clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败（DISPLAY=:90）
  PASS   [6c] 原语 stdout elf/arm64 逐字节相同 —— 27 行 stdout 逐字节相同（DISPLAY=:90）
  PASS   [6d] 原语三端 CPU 缓冲一致（win CPU 侧） —— win/elf 的 8 行（cpu_cs+probe_bad）逐字节相同
  PASS   [6e] 原语独立 Python 参考实现对拍 —— 四组 cpu_cs 与独立 Python 参考实现逐字节相同（2438393285 144407525 2309418731 943831786）
```

用时 3.84s（wall）。前 12 行是原有判据，状态与 v5.56 基线完全一致。
完整日志留档：`/tmp/gfxcov/gfx_test_final.log`（195 行）。

### 4.2 原语夹具的真实输出（elf；arm64 与之逐字节相同）

```
$ wine build/qlmc.exe build tests/gfx/gfx_prims.qma --target elf -o .../prims_elf
[qlmc] tests/gfx/gfx_prims.qma -> .../prims_elf  (50169 字节, 子集 S12)  编译 101931 us（进程内）  后端 62906 us  -j2
$ DISPLAY=:90 .../prims_elf
rc=0
client=64x48
clear_cpu_cs=2438393285
clear_present=0
clear_readback=0
clear_dc_cs=2438393285
clear_mismatch=false
clear_probe_bad=0
fillrect_cpu_cs=144407525
fillrect_present=0
fillrect_readback=0
fillrect_dc_cs=144407525
fillrect_mismatch=false
fillrect_probe_bad=0
line_cpu_cs=2309418731
line_present=0
line_readback=0
line_dc_cs=2309418731
line_mismatch=false
line_probe_bad=0
circle_cpu_cs=943831786
circle_present=0
circle_readback=0
circle_dc_cs=943831786
circle_mismatch=false
circle_probe_bad=0
bad_total=0
close=0
```

arm64 侧同一份源码编译产物（`56998 字节`）在 `qemu-aarch64` + Xvfb 下输出
**27 行完全相同**，`[6b]`/`[6c]` 已判定。

win 端 CPU 侧（`gfx_prims_win.qma`，`wine` 执行）：

```
client=64x48
clear_cpu_cs=2438393285
clear_probe_bad=0
fillrect_cpu_cs=144407525
fillrect_probe_bad=0
line_cpu_cs=2309418731
line_probe_bad=0
circle_cpu_cs=943831786
circle_probe_bad=0
bad_total=0
close=0
```

独立 Python 参考实现（`python3 tests/gfx/prims_ref.py`，不经过 qlmc/std/X）：

```
clear_cpu_cs=2438393285
fillrect_cpu_cs=144407525
line_cpu_cs=2309418731
circle_cpu_cs=943831786
```

### 4.3 手工 `DISPLAY=:99` + `diff` 佐证（单独复跑，不经测试脚本）

本机 `:99` 上已有 X server（另一会话在跑，未新起；`/tmp/.X11-unix/X99` 存在）：

```
$ wine build/qlmc.exe build tests/gfx/gfx_prims.qma --target elf   -o /tmp/gfxcov/manual/prims_elf
[qlmc] tests/gfx/gfx_prims.qma -> /tmp/gfxcov/manual/prims_elf  (50169 字节, 子集 S12)
$ wine build/qlmc.exe build tests/gfx/gfx_prims.qma --target arm64 -o /tmp/gfxcov/manual/prims_a64
[qlmc] tests/gfx/gfx_prims.qma -> /tmp/gfxcov/manual/prims_a64  (56998 字节, 子集 S12)
$ DISPLAY=:99 /tmp/gfxcov/manual/prims_elf            > prims_elf.out 2> prims_elf.err ; echo rc=$?
elf rc=0
$ DISPLAY=:99 qemu-aarch64 /tmp/gfxcov/manual/prims_a64 > prims_a64.out 2> prims_a64.err ; echo rc=$?
arm64 rc=0
$ diff -u prims_elf.out prims_a64.out
(diff 无输出 = 逐字节相同)
$ sha256sum prims_elf.out prims_a64.out
2ab4ee8166f28980168aa29caa8a26ff3024d65c461ceff72c2cae54cb730c5a  prims_elf.out
2ab4ee8166f28980168aa29caa8a26ff3024d65c461ceff72c2cae54cb730c5a  prims_a64.out
$ wc -c prims_elf.err prims_a64.err
0 0
```

产物与日志：`/tmp/gfxcov/manual/`（`evidence.log`、`prims_*.out`、`prims_*.err`）。

### 4.4 SKIP 路径实测（不是"嘴上说 SKIP"）

- 缺 Xvfb（把 `have("Xvfb")` 置假后直接调 `crit_prims`）：`[6]`/`[6b]`/
  `[6c]`/`[6d]`/`[6e]` 五条全部 `SKIP —— 缺 Xvfb（apt-get install -y xvfb
  后复跑）`，无 PASS 记录（日志 `/tmp/gfxcov/skip_no_xvfb.log`）。
- 缺 qemu-aarch64：`[6b]`/`[6c]` `SKIP —— 缺 qemu-aarch64`；`[6]`/`[6d]`/
  `[6e]` 仍真跑并通过（日志 `/tmp/gfxcov/skip_no_qemu.log`）。

## 5. 未做到 / 诚实边界

1. **`gfx_fill_rect` 的边界语义不对称（核心层现状，本任务未改）**：
   `std/gfx.qma` 的实现是"左/上为负 → 从 0 裁；右/下越界 → **整块丢弃**"。
   夹具据此放了一块 `fill_rect(60, 44, 8, 8, c4)` 并探针确认"一个像素都不
   画"（锁住当前行为）。若期望语义是四边都部分裁剪，需要改
   `std/gfx.qma::gfx_fill_rect` —— 那超出本任务的写域（`tests/` + 本报告），
   已在此登记给核心层 owner，**没有偷偷改核心来凑判据**。
2. **win 端只做 CPU 侧**：本次新增的 win 夹具不做 present/设备读回；win 端
   设备像素证据仍只有 `gfx_hello_win.qma` 的 4×4 `GetDIBits` 通路
   （`dc_cs == cpu_cs == 3375135557`），**没有**逐原语的 win 设备读回。
3. **原语只覆盖 4 组 + 小尺寸**：`gfx_clear`（整窗）、`gfx_fill_rect`（4 块）、
   `gfx_line`（4 条，窗内端点）、`gfx_circle`（r=7/9，小半径）；没有测大半径、
   离屏端点（线越界裁剪）、`gfx_pump`、事件/光标等。
4. **`prims_ref.py` 是算法复刻，不是协议级独立裁判**：它抓的是算法/算术/
   常量折叠/窄化层的错（qlmc 历史上有 `xor` 常量折叠丢位的坑，见
   `std/gfx.qma` 校验和注释）；X11 协议层的独立裁判仍是 `[4b]` 的
   `tests/gfx/x11_probe.py`，而它只覆盖 hello 的 4×4，**没有**扩到四组原语。
5. **没有截图级可见性验证**：判据是 X server `GetImage`（server 自己是裁判），
   不是"root window 截图/肉眼可见"；沿用 `docs/13-gfx.md §5` 的边界。
6. **arm64 的覆盖上限继承 qlmc A64 后端**：本夹具只用到已打通的整数/
   栈形参/动态清零路径；f64/SIMD/线程等仍不在 gfx 冒烟范围内。
7. **文档数字已过时但不在本任务写域**：`docs/13-gfx.md §3` 还写着
   "11 PASS / 0 FAIL / 1 SKIP"，现在应为 **16 PASS / 0 FAIL / 1 SKIP**；
   `gfx/REPORT.md` 是 v5.56 的历史记录，本报告是扩面后的新记录。文档
   留给文档 owner 更新（本任务写域：`tests/gfx`、`tests/gfx_test.py`、
   `docs/reports/GFX-COVER-REPORT.md`）。
8. **未改 VERSION、未改 bootstrap/qlmc、未改 std 的零 syscall/零 @ffi 规则**；
   编译器本身没有发现需要修的 bug（本次两目标编译均 rc=0）。

## 6. 复跑

```bash
# 编译器（主树产物）复制到本工作树，build/ 已 gitignore
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe

# 全部判据（缺 Xvfb/wine/qemu 时相应判据 SKIP 并写原因，不假绿）
python3 tests/gfx_test.py

# 只跑独立参考实现（不依赖 Xvfb/wine/qemu）
python3 tests/gfx/prims_ref.py
```

## 7. 提交

gfxcov 分支上两个提交：`13724be`（夹具 + 判据脚本）与本报告（紧随其后）。

```
$ git show --stat 13724be
 tests/gfx/gfx_prims.qma     | 201 ++++++++++++++++++++++++++++++++++
 tests/gfx/gfx_prims_win.qma | 131 +++++++++++++++++++++++
 tests/gfx/prims_ref.py      | 169 +++++++++++++++++++++++++++++++
 tests/gfx_test.py           | 255 ++++++++++++++++++++++++++++++++++++++++++--
 4 files changed, 746 insertions(+), 10 deletions(-)
```
