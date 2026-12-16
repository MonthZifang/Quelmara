# STD-RED-REPORT —— std 门禁两条长期红（gfx 未分档 + X11 跨模块常量）

分支 `stdred`（基于 master `71f1e93`）。共享板 `task-26`。**未改 `VERSION`**（仍 5.57.0）。

## 0. 结论

| 项 | 改前 | 改后 |
|---|---|---|
| `tools/dev/check_std_elf_lib.py` | rc=1（78 = 62 + 12 + **4 未分类**） | **rc=0**（78 = 65 + 13 + 0） |
| `tools/dev/check_std_import.py` | rc=1（2 / 78 不可用） | **rc=0**（78 个模块全部可用） |
| 干净 checkout（无 `build/`） | rc=1，先崩 `FileNotFoundError` | **rc=0** |
| `--strict --max-gap 13`（CI 口径） | 不适用 | **rc=0** |
| `check_std_elf_lib.py --self-test` | — | 32 条断言全过、0 条失败 |

交付：`std/x11.qma`、`std/gfx_elf.qma`、`tools/dev/check_std_elf_lib.py`、
`tools/dev/check_std_import.py`、`.github/workflows/ci.yml`（仅 `--max-gap` 12→13 一处）、
本报告。编译器 `build/qlmc.exe` 从主树拷入（git-ignored），
md5 `2d89b1249dac44696ccf488a1d965f17`，与 `/root/Quelmara/Quelmara/build/qlmc.exe` 同源。

## 1. 复现（改前原始输出）

### A. `check_std_elf_lib.py`（rc=1）

```
ELF 标准库编译门禁（std/**/*.qma）
  qlmc：build/qlmc.exe（经 wine）
  判据：--target elf -lib；rc=0 + 产物非空且 ELF 魔数正确
  分档：必过（棘轮下限）/ 已知不支持（显式声明+原因）/ 其他 → FAIL
--------------------------------------------------------------------
扫描：78 个模块 = 必过 62 + 已知不支持 12 + 未分类 4
必过（下限 62）：62/62 通过
已知不支持（显式声明）：12 个（仍按预期失败 12 个）
...
FAIL（分档完整性）：4 个
  [未分类模块（新模块必须显式分档）] 4 个
    - std/gfx.qma：未分档：新 std 模块必须显式归入必过或已知不支持
    - std/gfx_elf.qma：未分档：新 std 模块必须显式归入必过或已知不支持
    - std/gfx_win.qma：未分档：新 std 模块必须显式归入必过或已知不支持
    - std/x11.qma：未分档：新 std 模块必须显式归入必过或已知不支持
FAIL：分档完整性有 4 个错误（名单与实际不一致）
```

**要点**：必过 62/62 本来就是全过的 —— 红的是"4 个模块根本没进任何一档"，
`REQUIRED_FLOOR` 本身没被破（棘轮下限没被缩小，是分档清单落后于新增模块）。

### B. `check_std_import.py`（rc=1）

```
std 模块可用性检查 FAIL（2/78 个不可用）：
  - std/gfx_elf.qma: 编译失败 —— line 66: const EVC_EXPOSURE 的算术引用了未声明的 'X11_EXPOSURE_MASK'（const 按声明序求值）
  - std/x11.qma: 编译失败 —— line 299: pub 只支持 fn/struct/enum/interface，得到 'const'

修法：语法错误就改源码；缺 pub 就在对外 API 前加 pub。
```

### C. 附带发现（同一脚本，干净 checkout 不可用）

把 `build/` 移走后复跑（`build/` 被 `.gitignore` 忽略，干净 checkout 本来就没有）：

```
FileNotFoundError: [Errno 2] No such file or directory:
  '/root/Quelmara/wt-stdred/build/_std_import_probe.qma'
  at tools/dev/check_std_import.py:70 in check()
```

门口先崩，而不是报"哪些模块不可用" —— 门禁在干净 checkout 上不成立。

## 2. 根因

### A. 4 个 gfx 模块从未进分档名单

`std/gfx`、`std/gfx_elf`、`std/gfx_win`、`std/x11` 是 v5.55–v5.57（AGFX）加进来的，
而 `check_std_elf_lib.py` 的两张表停在 ELF-strtod 那一轮（62 / 12）。门禁的第三档
「未分类」是**判红**的，于是新增模块一进来就红 —— 这是门禁按设计在叫，不是假红。

### B. 两层，且 task 描述里"缺定义"的前提不成立

**第一层（语法）**：`std/x11.qma:299` 是 `pub const X11_PUT_IMAGE_MAX_PIX = 65529`。
stage-0 的 `pub` 只允许 `fn/struct/enum/interface`，`pub const` **连解析都过不去**
（全仓 std 里也只有这一处 `pub const`）。

**第二层（跨模块 const 的可见性）**：把 `pub` 去掉后 `std/x11.qma` 自己就绿了，但
`std/gfx_elf.qma` **仍然红** ——

```
line 66: const EVC_EXPOSURE 的算术引用了未声明的 'X11_EXPOSURE_MASK'（const 按声明序求值）
```

而 `X11_EXPOSURE_MASK` **早就定义在 `std/x11.qma:83`**（`= 0x8000`，与
`X11_STRUCTURE_NOTIFY_MASK = 0x20000`、`X11_PROPERTY_CHANGE_MASK = 0x400000` 相邻）。
所以这不是"缺常量定义"，真正的原因是 stage-0 的口径：

* `const` 的右值**在解析期当场求值**，只认**本文件已声明**的 const（`qlm.py`
  的 `_const_int_expr`，"const 按声明序求值"）；
* 跨模块 const 的种子（`load_program` 的两遍解析）只把全集灌进**第二遍**，
  它救得了**函数体**里的引用，救不了**const 初值**里的引用 —— 第一遍每份文件
  都是空表解析的。

这是语言层已记录的边界：`docs/07-gaps.md` §7.39（"stage-0 本身不支持跨模块 const，
连 `pub const` 都不认"）与 `docs/06-status.md` §3.102。v3.52 修的是 qlmc 侧
（三段式解析），stage-0 侧一直没做，也不在本任务范围（改语言的风险远大于按惯例绕开）。

**旁证**：同一份源码 qlmc `--target elf -lib` 是 rc=0 —— `gfx_elf.qma:66` 在 qlmc 里
能解析到 `std/x11` 的常量，所以这是"qlmc 更宽、stage-0 更窄"的差，不是运行期错误。

## 3. 修法

### 3.1 `std/x11.qma`

* `pub const X11_PUT_IMAGE_MAX_PIX = 65529` → `const ...`（加注释写明**不要再加 `pub`**：
  qlmc 的跨模块 const 在解析期内联、不看 `pub`，所以去掉 `pub` 不改变 qlmc 侧可达性 ——
  `tests/gfx/gfx_x11_enc.qma:79` 仍照旧引用这个名字）。
* 三个事件掩码保持**私有 const**，注释写清对外口径 = 私有 const + 使用方在**函数体内**
  引用（不新增 `pub fn` 访问器：那会多出公开 API 并牵动 `docs/03-stdlib.md` 的生成物，
  而函数体内引用本来就是仓内 std 的既有惯例 —— `std/net/*` 引用 `std/net/core` 的
  `SLOT_*` 就是这个形态）。

### 3.2 `std/gfx_elf.qma`

删掉三个 const 初值：

```qualmara
const EVC_EXPOSURE = X11_EXPOSURE_MASK          // ← 删
const EVC_STRUCTURE = X11_STRUCTURE_NOTIFY_MASK // ← 删
const EVC_PROPERTY = X11_PROPERTY_CHANGE_MASK   // ← 删
```

改成在 `_bk_open` 的 SelectInput 处**函数体内**引用：

```qualmara
let mut evmask = X11_EXPOSURE_MASK | X11_STRUCTURE_NOTIFY_MASK
evmask = evmask | X11_PROPERTY_CHANGE_MASK
let n2 = x11_enc_change_attrs(p, wid, CW_EVENT_MASK, evmask)
```

掩码数值不变（`0x8000 | 0x20000 | 0x400000 = 0x428000`），实测见 §4.3。

### 3.3 `tools/dev/check_std_elf_lib.py`

* `REQUIRED` += `std/gfx.qma`、`std/gfx_elf.qma`、`std/x11.qma`（62 → 65）；
* `KNOWN_UNSUPPORTED` += `std/gfx_win.qma`，新分组 `GROUP_WIN32`
  （12 → 13；坐标仍是"显式声明 + 写清原因"）；
* `REQUIRED_FLOOR` 62 → **65**（只收紧不放宽）；
* 自测断言同步：必过 65 / 已知不支持 13 / PRE-A 11 / udp6 1 / win32 1；
* docstring、argparse description、"--max-gap 13""新增到 14 个就红"等文字同步。

### 3.4 `.github/workflows/ci.yml`

`check_std_elf_lib.py --strict --max-gap 12` → **13**，step 名与注释同步成
"65 必过 / 13 已声明"，并写清 `std/gfx_win` 为什么进已声明档。

> `--max-gap` 是**已声明缺口**的预算，不是必过档的预算：必过回归不受它保护
> （自测里"必过回归不受 --max-gap 保护（99 也红）"那条仍然覆盖）。所以
> 12 → 13 是"声明数跟着 +1"，不是放宽 floor。

### 3.5 `tools/dev/check_std_import.py`

写 probe 前 `os.makedirs(os.path.dirname(probe), exist_ok=True)`；docstring 的模块数
70 → 78。修完在**没有 `build/`** 的树上也 rc=0。

## 4. 实测数字

### 4.1 4 个 gfx 模块（`--target elf -lib`，主树编译器）

| 模块 | rc | 产物 | 判据 | 改后档位 |
|---|---|---|---|---|
| `std/gfx.qma` | 0 | 11918 B（ELF 魔数 OK） | 可编 | 必过 |
| `std/gfx_elf.qma` | 0 | 42638 B（改前源码）/ 42654 B（改后源码） | 可编 | 必过 |
| `std/x11.qma` | 0 | 18986 B | 可编 | 必过 |
| `std/gfx_win.qma` | 2 | 0 B | `qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 48 = ）` | 已知不支持（WIN32） |

对照：同一份 `std/gfx_win.qma` 用 `--target win -lib` 是 **rc=0 / 27136 B** ——
"只有 PE 可用"这条声明与实际一致；`std/gfx_elf.qma --target arm64 -lib`
也是 rc=0 / 50912 B。

### 4.2 棘轮：62 → 65，已声明：12 → 13（理由）

* 必过在盘数 62 → **65**（三个 gfx 模块实测 rc=0 且产物过魔数判据，够格进必过）。
  下限只跟着盘点数**收紧**，不虚高也不留松。
* 已声明缺口 13 = **11** 个 PRE-A `@ffi` 闭包 + **1** 个 `std/net/udp6` +
  **1** 个 `std/gfx_win`（ELF IAT 槽 48，只有 PE 后端）。13 个逐条仍按预期失败
  （名单过期会以 `stale-known` 判红，不会藏失败）。
* CI `--max-gap` 必须与已声明数同源，否则 `--strict` 棘轮会因"多出的那一个"红；
  这就是 12 → 13 的唯一理由。

### 4.3 掩码数值不变（运行期证据）

`tests/gfx/gfx_x11_enc.qma` 编出的 ELF 在**本机原生跑**：

```
maxpix=65529
rows=204,256,1023,0
cwa=02000400010020000008000000804200
```

`cwa` 是 ChangeWindowAttributes 请求：opcode `02`、length `0004`、window `01002000`、
value-mask `00080000`（CWEventMask=0x800）、value `00804200` → **0x00428000**
（Exposure | StructureNotify | PropertyChange）。`maxpix=65529` 说明去掉 `pub` 后
跨模块 const 仍正常内联。

### 4.4 功能 A/B：`gfx_hello` 的 elf 产物在 Xvfb 下跑

改前源码 / 改后源码各编一次（同路径、同一编译器），在**本机既有的 Xvfb `:99`**
（320x200x24，非本任务新起）上各跑一次：

```
改前 rc=0                         改后 rc=0
client=64x48                      client=64x48
cpu_cs=3375135557                 cpu_cs=3375135557
present=0                         present=0
dc_cs=3375135557                  dc_cs=3375135557
pix=16711935                      pix=16711935
mismatch=false                    mismatch=false
close=0                           close=0
```

stdout **逐字节相同**（`diff` 无输出）。`mismatch=false` 是"CPU 缓冲校验和 == X server
`GetImage` 读回校验和"，即建窗 / SelectInput（**本次改动的那一行**）/ PutImage /
GetImage 全链路真跑通了。

## 5. 验收原始输出（改后复跑）

### 5.1 `python3 tools/dev/check_std_elf_lib.py`（默认，rc=0）

```
扫描：78 个模块 = 必过 65 + 已知不支持 13 + 未分类 0
必过（下限 65）：65/65 通过
已知不支持（显式声明）：13 个（仍按预期失败 13 个）
  [PRE-A：@ffi 闭包（11 个；UNIX 需先解 PRE-A）] ... 11 条
  [udp6（1 个；无 ELF 后端）] - std/net/udp6.qma ...
  [win32（1 个；只有 PE 后端）] - std/gfx_win.qma：win32/GDI 图形后端（@ffi
      user32+gdi32），ELF 目标 IAT 槽 48；只有 --target pe 可用（elf/arm64 走
      std/gfx_elf）（仍失败）

PASS：必过 65/65；已声明缺口 13 个（名单内有原因）
```

### 5.2 `python3 tools/dev/check_std_elf_lib.py --strict --max-gap 13`（CI 口径，rc=0）

```
PASS：必过 65/65；已声明缺口 13 <= 上限 13（棘轮：没有新增缺口）
```

### 5.3 `python3 tools/dev/check_std_elf_lib.py --self-test`（rc=0）

自测 32 条断言全过、0 条失败（含"真实名单：必过 65 个""已知不支持 13 个"
"PRE-A 11 / udp6 1 / win32 1""必过回归不受 --max-gap 保护（99 也红）"等）。

### 5.4 `python3 tools/dev/check_std_import.py`（rc=0）

```
PASS：78 个 std 模块全部可单独 import 并构建，且都有 pub 导出
```

把 `build/` 移走（模拟干净 checkout）后同样是这一行、rc=0。

### 5.5 不退化

| 门禁 | rc | 输出末行 |
|---|---|---|
| `check_static_words.py` | 0 | `PASS：std 66 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确（共 128 个可用）` |
| `gen_stdlib_doc.py --check` | 0 | `PASS：78 个模块 / 831 个公开函数（内部 613），文档与源码一致`（未新增公开函数，生成物无漂移） |
| `check_bad.py` | 0 | `PASS：102 个负向用例全部在两侧按预期编不过（其中 36 个两侧正文逐字相同，已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）` |
| `check_docs.py` | 1 | **改前就红，改后同一处**：`FAIL docs/reports/A64-BLOCK8A-REPORT.md:188`（命中「PASS + 等号 + 数字」这一数字单一来源形态，值是 29）。检查数 715 份 md 前后一致，非本轮引入、不在本任务授权写域，未修 |

### 5.6 gfx 编译不受影响

| 夹具 / 目标 | rc | 产物 |
|---|---|---|
| `tests/gfx/gfx_hello.qma --target elf` | **0** | 46953 B（改前源码 46937 B；+16 B） |
| `tests/gfx/gfx_hello.qma --target win` | 2 | —（`syscall() 只在 Linux（--target elf）后端可用`） |
| `tests/gfx/gfx_hello_win.qma --target win` | 0 | 31744 B |
| `tests/gfx/gfx_x11_enc.qma --target elf` | 0 | 25495 B |
| `tests/gfx/gfx_bigwin.qma --target elf` | 0 | 52117 B |

`gfx_hello --target win` 的 rc=2 是**设计如此**，不是本轮引入：主树（未改动）同一份源码
同一命令同样 rc=2，原因写在 `tests/gfx_test.py` 的 `COMPILE_MATRIX` —— `gfx_hello`
只在 `["elf"]` 上编，win 有独立夹具 `gfx_hello_win.qma`（上面 rc=0）。
`gfx_hello` 的 +16 B 来自 `let mut evmask` 的两步 OR（多一条 OR 指令 + 一个栈槽），
§4.4 的 A/B 实跑证明行为逐字节相同。

## 6. 边界与未做

1. **`check_docs` 的既有红未修**：`docs/reports/A64-BLOCK8A-REPORT.md:188` 写了「PASS + 等号 + 数字」形态的实测计数，
   违反"实测数字只写在 `docs/06-status.md` 与 `versions/`"。它来自 a64at 分支的报告、
   在 master `71f1e93` 上就已红，不属于本任务写域，故如实记录不动。
2. **`docs/BACKLOG.md` 的计数未同步**：§3 仍写"A-ports 74 项 / 62 必过 / 12 已声明"，
   与本轮 78 / 65 / 13 对不上。文档不在本次授权写域（Lead 只额外授权 `ci.yml`
   的 `--max-gap` 一处），留给文档收口轮统一改。
3. **stage-0 的语言边界没动**：`const` 初值里跨模块引用仍不支持（`docs/07-gaps.md` §7.39）。
   本任务只按惯例绕开（函数体内引用），没有为了让门禁绿去放宽/弱化 stage-0 的检查。
4. **`std/gfx_win` 的 ELF 缺口没修**：它是 PRE-A 的 `@ffi`/IAT 槽 48 问题（与 11 个
   PRE-A 模块同源），不是本轮范围；已如实放进"已知不支持"并写清原因。
5. **未跑 `tests/gfx_test.py` 全量**（[1]–[8b]，含 arm64 + qemu + wine 真窗口，重）。
   等价的证据用 §5.6 的编译矩阵 + §4.4 的 Xvfb A/B 实跑来给：改动只在一个函数的一条
   掩码表达式上，且实跑输出逐字节相同。
6. **`VERSION`、主树、其它 `wt-*` 一律未碰**；只在 `wt-stdred`（分支 `stdred`）改动，
   `build/` 产物（编译器副本、`build/stdelf/` 产物）均被 `.gitignore` 忽略，未入库。
