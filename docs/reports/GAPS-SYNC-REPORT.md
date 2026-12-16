# GAPS-SYNC-REPORT —— 07-gaps / BACKLOG 台账同步（v5.57 之后）

- 共享板：`task-28`（“07-gaps/BACKLOG 台账同步（已修项与 XMM 缺陷）”）
- 工作树：`/root/Quelmara/wt-gapsafe`（分支 `gapsafe`，基于 master `93e6f92`）
- 写域：`docs/07-gaps.md`、`docs/BACKLOG.md`、本报告
- **未改** `VERSION`（仍 `5.57.0`），未改 `bootstrap/` / `std/` / `tests/` /
  `tools/` / `.github/`；未 push；未碰主检出与其它 `wt-*`
- 数字口径：实测数字引用 `docs/06-status.md`、`docs/versions/v5.57/CHANGELOG.md`
  与既有报告，本报告不重造数；`check_docs.py` 的数字单一来源规则 PASS

## 1. 交付摘要

| # | 文件 | 改动 |
|---|---|---|
| 1 | `docs/07-gaps.md` | §4.6b 标题补 v5.57 与入口 `bootstrap/qlmc/fparse_elf.S`，正文补 M30/std/f64 残差收口与 AArch64 仍受块 7 限制；新增 §4.17 登记 qlmc f64 局部跨循环的 XMM 分配缺陷（最小复现、PE/ELF 双后端、`_alloc`/`vloc >= XLOC` 入口、状态“已知未修”）；§7.39 补正 stage-0 跨模块 const 的三形态边界（函数体内 ✅ / const 初值 ❌ / `pub const` ❌）并反向引用 v3.52 CHANGELOG |
| 2 | `docs/BACKLOG.md` | §3 从“60 必过 / 14 已声明”（落后两轮）同步到门禁实扫的“78 个模块 = 65 必过 / 13 已声明”，并写清 A-ports 自身 74 项 = 62 + 12、加上 4 个 gfx 模块才是 65/13；A11（`std/f64`）、A27（`std/math`）从 ❌ 改“⬜ 由门禁覆盖”；B162（`tests/t64_math.qma`）从“❌ 无法差分”改“⬜ 待注册”（v5.57 ELF 运行期 f64 解析后四格已一致） |
| 3 | `docs/reports/GAPS-SYNC-REPORT.md` | 本报告 |

## 2. 逐节改动

### 2.1 `docs/07-gaps.md` §4.6b（ELF 无 strtod）

- 标题：`✅ 已修（v5.57 / ELF-strtod 分支，x86-64）`，并直接点名入口
  `bootstrap/qlmc/fparse_elf.S`；
- 新增 **M30 / std/f64 字面量残差** 段：`_decompose` 阈值从
  `9223372036854775808.0`（19 位、ELF 折不出）改成
  `4294967296.0 * 2147483648.0`（2^32 × 2^31，编译期可折、乘积精确），
  IR 里 `RT_FPARSE` 调用点为 0；判据 `tests/f64_elf_test.py`，细节指
  `docs/reports/STD-F64-ELF-REPORT.md`；
- 原“AArch64 仍按旧口径在 lowering 期拒绝”保留，另补当前边界：std/f64
  不再触发 19 位字面量诊断，但块 7（A64 f64 opcode/运行库）未落地，
  `--target arm64` 停在 `尚未实现 opcode 68`（夹具记 SKIP，不是通过）；
- 指针：`docs/reports/ELF-STRTOD-REPORT.md`、`docs/versions/v5.57/CHANGELOG.md` §五、
  `docs/reports/A64-F64-DESIGN.md`。

### 2.2 `docs/07-gaps.md` 新增 §4.17（🟡 已知未修）

- **最小复现**：`let big = 4294967296.0 * 2147483648.0` 后跨循环使用；
  stage-0 native 得 934，qlmc ELF/PE 都得 -1（循环 1101 轮不退出），
  同值内联则两后端都正确；
- **根因**：`big`（vreg 6，跨循环活跃）与循环体临时值（vreg 10）被分到
  同一物理位置（`--irdump` 同标 `r63`，即 XMM0 档）；
- **入口**：`bootstrap/qlmc/qlmc.qma` 的 `_alloc`（`qlmc.qma:17882`），
  位置编码 `vloc >= XLOC`（`const XLOC = 64`，`qlmc.qma:8329`，注释
  `:8324`），f64 临时池 XMM0-XMM3（`_alloc` 内 `:17967` 一带）；
- **影响面**：PE / ELF 两个 x86-64 后端同病，stage-0 正常；A64 尚未实现
  f64（块 7），落地后必须一起验；
- **状态**：`🟡 已知未修`。修复由共享板 `task-27` 进行，修完本节应改 ✅
  并指向 `docs/reports/XMM-ALLOC-REPORT.md`；`std/f64.qma` 当前的“阈值内联 + 注释”
  是绕开，不是修复。

为什么放 §4 而不是新增 §7.x：`backlog_gen.py` 的 D-gaps 枚举只认
`### 7.N` 标题，且开放状态的节必须在 `D_RETAIN` / `D_DELETE_REASON`
里显式分类；本次写域不含生成器，新增 §7.x 会让 `backlog_gen.py --check`
再多一条“未分类”红（它本来就有既有红，见 §4）。§4.16 也是“平台工作
挖出的编译器缺陷”，同节放置与先例一致。

### 2.3 `docs/07-gaps.md` §7.39（跨模块 const）

- 标题补 ✅；原文“stage-0 本身不支持跨模块 const（连 `pub const` 都不认）”
  **范围写宽了**（v5.57 的 std 收口正是按真实边界绕开的），本次改成三形态表：
  - `fn` 体内引用别的模块 const：stage-0 ✅（`load_program` 两遍解析，
    第二遍把全集灌进 `Parser(consts=…)`）；
  - `const` 初值里引用别的模块 const：stage-0 ❌（第一遍 `_consts_of`
    逐文件独立解析，报“const A 的算术引用了未声明的 'K'”）；
  - `pub const`：stage-0 ❌（`pub` 只支持 fn/struct/enum/interface）；
- 指向 `docs/reports/STD-RED-REPORT.md` §6.3、`docs/06-status.md` §3.102、
  `std/x11.qma` 的 const 段注释（模块私有 + 函数体内引用），并补
  `docs/versions/v3.52/CHANGELOG.md`；
- qlmc 的强项口径不变：不为“能差分”把 qlmc 弄坏。

### 2.4 `docs/BACKLOG.md`

- §3 标题与说明：`60 必过 / 14 已声明` → **78 模块 = 65 必过 / 13 已声明**
  （与 `tools/dev/check_std_elf_lib.py` 的 `REQUIRED_FLOOR = 65` 和 CI 的
  `--max-gap 13` 同源）；写清为什么 74 与 78 不矛盾：
  - A-ports 74 项自身 = 62 必过 + 12 已声明；
  - 门禁扫描集多出的 4 个 gfx 模块：`std/gfx` / `std/gfx_elf` / `std/x11`
    进必过，`std/gfx_win`（win32/GDI 只有 PE 后端）进已声明。
- A11（`std/f64`）与 A27（`std/math`）：原证据写“ELF 无运行时 strtod，
  编译期硬失败”，v5.57 后已不成立；改成“`--target elf -lib` 可编 + 由
  必过档覆盖”，状态按 A-ports 惯例写“⬜ 由门禁覆盖”（不逐条标 ✅）。
- B162（`tests/t64_math.qma`）：原判 ❌“ELF 无 strtod，四格无法全一致，
  不能注册差分”；复测四格已全一致（见 §3.4），改判 **⬜ 待注册差分**
  （登记 `CASES` 属测试写域，本次不做）。
- 其余 grep 核对：`docs/BACKLOG.md` 内已无 `62/12`、`60/60`、`14/14`、
  “无运行时 strtod”“待修”一类过时断言；`60/60 PASS` 只出现在 E10 行是
  `--runs 60` 的夹具输出，与 std 分档无关。

## 3. 验证（真实输出）

### 3.1 `check_docs.py`（验收门禁）

```console
$ python3 tools/dev/check_docs.py
检查 719 个 Markdown 文件 …
--------------------------------------------------------
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

退出码 0。`--self-test` 退出码 0（伪造过期断言 / 缺标题 / 未进索引 /
索引死链四类都被抓出）。

### 3.2 `backlog_status.py`（BACKLOG 结构门禁）

```console
$ python3 tools/dev/backlog_status.py
检查 docs/BACKLOG.md：404 条任务行
  声明总数 404；分类 A=74 B=200 C=106 D=7 E=16 P0=1
PASS：总数 / 五元组 / 状态 / commit / 去重 / 已删除一节 全部成立
```

退出码 0。

### 3.3 std ELF 库门禁（用当前编译器复跑，独立验证 65/13）

本工作树没有 `build/`，借用 `wt-f64std` 的同一编译器
（md5 `6d48d627…`，与 `docs/reports/STD-F64-ELF-REPORT.md` §4.3 冷编 stage-2 相同；
`std/` 源仍取本工作树）：

```console
$ python3 tools/dev/check_std_elf_lib.py \
    --qlmc /root/Quelmara/wt-f64std/build/qlmc.exe --strict --max-gap 13
扫描：78 个模块 = 必过 65 + 已知不支持 13 + 未分类 0
必过（下限 65）：65/65 通过
已知不支持（显式声明）：13 个（仍按预期失败 13 个）
PASS：必过 65/65；已声明缺口 13 <= 上限 13（棘轮：没有新增缺口）
```

退出码 0。这一条同时证明 A11/A27 改判与 §3 的 65/13 不是抄报告，而是
当前树实测。

### 3.4 `tests/t64_math.qma` 四格复测（B162 改判依据）

```console
$ python3 tools/dev/diff_sweep.py tests/t64_math.qma \
    --qlmc /root/Quelmara/wt-f64std/build/qlmc.exe
[1/1] tests/t64_math.qma   PE OK   ELF OK   13.6s
== 四格结果 ==
tests/t64_math.qma  rc0  rc0  OK   rc0  rc0  OK   same
== 分叉详情 ==
  （无分叉）
退出码 0（全一致）
```

### 3.5 stage-0 跨模块 const 进 const 初值（§7.39 补正依据）

```console
$ printf 'const K = 42\n' > m.qma
$ printf 'import m\nconst A = K + 1\nfn main() {\n    print(A)\n}\n' > main.qma
$ python3 tools/stage0/qlm_cli.py build main.qma --target win -o main.exe
[qlm] 编译错误：line 2: const A 的算术引用了未声明的 'K'（const 按声明序求值）
```

退出码 1。

## 4. 未覆盖 / 留给后续

1. **`backlog_gen.py --check` 基线即红（不是本分支引入）**：`enum_gaps()`
   先在 §7.71（`🟡 未修`）上报“仍是开放状态但未分类”并退出；其后
   `enum_std()` 还有 `A-ports == 74` 的断言与当前 `std/**/*.qma`（78 个）
   不一致。两者都要改 `tools/dev/backlog_gen.py`，本任务写域外；建议单开
   任务。本次只保证不新增 §7.x 开放节，不把红扩大。
2. **`check_names.py` 既有红**：`docs/reports/GFX-PRESENT-REPORT.md` /
   `docs/reports/GFX-WINTITLE-REPORT.md` 里作为“旧名检查结果”被引用的 `rosoto` 被  <!-- legacy-ok: 历史报告对旧名门禁结果的引用，非代码残留 -->
   当成残留命中；主检出 master 同样红（属报告文本，不是旧名代码），
   本任务未动。
3. **`docs/06-status.md` 的 60/60 + 14/14 历史行**：位于 “v5.28” 与
   “当前基线（v5.45）”快照，属历史值不是当前台账；06-status 有独立
   写域与数字单一来源，本次不改。若要更新当前口径，应在 06-status 的
   “当前基线”段重算，而不是在 BACKLOG 里造第二份数字。
4. **§9.1 的行号列**（`07-gaps.md:L…`）是 v5.9 生成期快照，已随文档
   演进而漂移；本次插入 §4.17 / §7.39 内容会继续推移，未重算（属生成器
   职责）。
5. **§4.17 只登记不修**：修复由共享板 `task-27` 进行；修好后本节应改
   ✅ 并指向 `docs/reports/XMM-ALLOC-REPORT.md`，同时把 `b1`/`b2` 两条形态加进 PE/ELF
   回归。
6. **A64 的 std/f64 运行时**仍受块 7 限制，本报告不声称它能在 arm64 上跑。
7. 未跑与文档无关的编译类门禁（`check_bad` / `qlmc_test` / `bootstrap`
   等）——本任务只改两份文档，验收只要求 `check_docs.py`；已额外跑
   `backlog_status.py`、`check_std_elf_lib.py`、`diff_sweep.py t64_math`
   作交叉证据。

## 5. 合规

- `git diff --stat`（提交前）：只有 `docs/07-gaps.md`、`docs/BACKLOG.md`
  两份文档 + 本报告；
- `VERSION` 未改（`5.57.0`）；未 push；只在 `wt-gapsafe` 分支 `gapsafe` 提交；
- 数字单一来源：新增文本只写“65 必过 / 13 已声明”“78 个模块”“62 + 12”
  这类**分档结构数**与引用，不写 `PASS=…` 类的实测计数。
