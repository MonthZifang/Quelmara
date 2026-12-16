# 最终全套门禁（v5.56 master @ 41637be）

> 本文件是 v5.56 合并后的**最终门禁如实记录**：8 项门禁一条命令跑完，逐项对照
> `docs/reports/GATE-BASELINE.md`（v5.54 基线，18 条红项）。纪律：**不改判据、不跳过、不假绿**；
> 除本文件外未改动仓库其它文件（`build/` 已 gitignore，产物不入库）。

## 1. 口径事实

| 项 | 值 |
|---|---|
| 日期（UTC） | 2026-12-14 17:19:11 → 17:48:43 |
| 工作树 | `/root/Quelmara/wt-finalgate`（分支 `finalgate`） |
| HEAD | `41637bed8f1978834e033a97e1015929d8bde1ad`（= master HEAD；开跑时 `git status --porcelain` 为空，JSON `dirty=0`） |
| 编译器 | `build/qlmc.exe`，1,490,432 B，md5 `f8e81148bd2c3fad0d9fe998b5a77a54`（复制自主树 `/root/Quelmara/Quelmara/build/qlmc.exe`，md5 一致，跑前装好、全程未替换） |
| 编译器自举 | q1 == q2，两者 md5 都是 `f8e81148…` → 该 PE 是 `41637be` 源码的**自举不动点** |
| 环境 | Ubuntu，kernel `7.0.0-44-generic`，24 核；Python 3.14.4；wine-10.0；Xvfb / qemu-aarch64 10.2.1 |
| 原始日志 | `/tmp/finalgate/run/logs/`（gate_all 写的逐项日志）；副本在 `/tmp/finalgate/logs/` |
| JSON 摘要 | `/tmp/finalgate/summary.json` |
| 总耗时 | **29m32.6s**（本机同时有其它会话的 bench/CI 负载，逐项耗时不可与基线逐秒对比） |

**版本号口径（如实记录）**：工作树是 master HEAD `41637be` 的干净检出，**git 内**
`VERSION` 仍是 `5.54.0`；主工作区 `/root/Quelmara/Quelmara` 的工作区里有**未提交**的
`VERSION=5.56.0`、`docs/06-status.md`、`tools/stage0/qlm_cli.py` 与
`docs/versions/v5.55|v5.56`（`git status` 可见）。按任务纪律**未把版本号改动带进工作树、
也未改 VERSION**；docs 门禁的"版本号同源"按 git 内 `5.54.0` ↔ `docs/versions/v5.54/`
判定，PASS。

## 2. 命令

```bash
cd /root/Quelmara/wt-finalgate
mkdir -p build
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # md5 f8e81148bd2c3fad0d9fe998b5a77a54

python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/finalgate/run --json-out /tmp/finalgate/summary.json
# 本条命令的 stdout+stderr 另存：/tmp/finalgate/logs/gate_all.out
```

## 3. 汇总（8 项：6 PASS / 2 FAIL / 0 SKIP，gate_all 退出码 1）

| # | 项 | 结果 | 子项计数 | 退出码 | 耗时 | 日志 |
|---|---|---|---|---|---|---|
| 1 | docs | **PASS** | — | 0 | 1.09s | `docs.log` |
| 2 | cases | **PASS**（棘轮 108 <= 108） | — | 0 | 1.23s | `cases.log` |
| 3 | static_words | **PASS** | — | 0 | 0.70s | `static_words.log` |
| 4 | bad | **PASS** | — | 0 | 8.39s | `bad.log` |
| 5 | qlmc_test | **FAIL** | 通过 630 项 失败 9 项 | 1 | 20m20.5s | `qlmc_test.log` |
| 6 | bootstrap | **PASS**（q1 == q2） | — | 0 | 20.43s | `bootstrap.log` |
| 7 | elf_diff | **FAIL** | 通过 252 项 SKIP 4 项 KNOWN-RED 0 项 失败 1 项 | 1 | 8m05.3s | `elf_diff.log` |
| 8 | gfx_test | **PASS** | 通过 11 项 失败 0 项 SKIP 1 项 | 0 | 34.90s | `gfx_test.log` |

gate_all 的真实汇总行：

```text
== 汇总：6 PASS / 2 FAIL / 0 SKIP ==（总耗时 29m32.6s）
```

## 4. 逐项真实输出节选

### 4.1 docs — PASS（1.09s）

```text
检查 691 个 Markdown 文件 …
--------------------------------------------------------
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

基线 685 个文件 → 本次 691（v5.56 新增文档），PASS。

### 4.2 cases — PASS（棘轮，1.23s）

```text
检查 360 个夹具的注册情况（scope=all）…
  CASES 条目 257 个（真差分 254 / qlmc-only 3）；缺失 0 个
FAIL：108 个可执行夹具未进真差分级
RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增；--strict 不带 --max-gap 会判红）
```

`FAIL：108 …` 是棘轮**已知缺口**的固定措辞，由 `--max-gap 108` 放行（基线口径相同）。
基线 352 个夹具 / 248 个 CASES → 本次 360 / 257（v5.56 新增 8 夹具、9 个 CASES 条目），
缺口数仍是 108，没有新增。

### 4.3 static_words — PASS（0.70s）

```text
PASS：std 60 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确（共 128 个可用）
```

基线 std 58 个槽位 → 本次 60（v5.56 新增 2 个）。

### 4.4 bad — PASS（8.39s）← 基线 5 条红项全部转绿

```text
扫描 102 个负向用例（tests/bad/）…
--------------------------------------------------------
PASS：102 个负向用例全部在两侧按预期编不过（其中 36 个两侧正文逐字相同，已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
```

基线 97 个用例 / 31 个双侧同文 / **FAIL 5 条（基线二进制版本差）** → 本次 102 / 36 /
**PASS 全绿**。v5.56 编译器已包含 `int_str_*`、`parfor_*` 的新检查，版本差消失。

### 4.5 qlmc_test — FAIL（通过 630 项 失败 9 项，20m20.5s）

9 条失败 = **8 条 wine XDG 环境噪声**（基线同类）+ **1 条源字符串判据漂移**（新增，见 §6）：

```text
[FAIL] 常量除零 / 0：…实际 s0 rc=1 'integer division by zero' / qlmc rc=2 'error: XDG_RUNTIME_DIR is invalid or not set in the environment.'
[FAIL] 常量除零 % 0：同上
[FAIL] 用户函数 arity（extra）：… qlmc rc=2 'error: XDG_RUNTIME_DIR is invalid or not set in the environment.'
[FAIL] 用户函数 arity（missing）：同上
[FAIL] substr UTF-8 边界（cut-start）：… qlmc rc=2 'error: XDG_RUNTIME_DIR is invalid or not set in the environment.'
[FAIL] substr UTF-8 边界（cut-end）：同上
[FAIL] lexer 列号：… qlmc rc=2 'error: XDG_RUNTIME_DIR is invalid or not set in the environment.'
[FAIL] to_int 边界不符：stage0 err=b'error: XDG_RUNTIME_DIR …\nquelmara: str.to_int() invalid decimal input (fail-fast)\n' / qlmc 同文
[FAIL] qlmc _emit_call_args 的 Win64 布局代码不见了：缺 ['32 + 8 * k', 'stk = 32 + 8 * nstk']
```

基线 qlmc_test 的 **5 条"版本差"红项**（`int_str_cmp` 等）本次全部转绿；CASES 257
（基线 248）与新增 v5.56 断言使 PASS 数从基线 607/610 升到 630。XDG 噪声命中条数
随 wine 会话波动（基线手跑 4 条、复跑 1 条；本次 8 条，在任务给定的 4–9 已知范围内）。

### 4.6 bootstrap — PASS（q1 == q2，20.43s）

```text
[q1] [qlmc] bootstrap/qlmc/qlmc.qma -> …/q1.exe  (1490432 字节, 子集 S12) … -j4
[q2] [qlmc] bootstrap/qlmc/qlmc.qma -> …/q2.exe  (1490432 字节, 子集 S12) … -j4
[cmp] rc=0
[cmp] md5(q1)=f8e81148bd2c3fad0d9fe998b5a77a54
[cmp] md5(q2)=f8e81148bd2c3fad0d9fe998b5a77a54
[cmp] q1 == q2（不动点成立）
```

q1/q2 与主树最终 PE **同 md5** —— 不仅不动点成立，本次 PE 就是 `41637be` 源码
自举出的最终二进制。q1/q2 的 stderr 里各有一条 XDG 噪声（不影响 rc，见 §7.1）。

### 4.7 elf_diff — FAIL（1 条已登记已知红，8m05.3s）

```text
[SKIP] s12_ffi: 两侧都编不出 ELF（@ffi 只在 Windows PE 后端实现）
[FAIL] s22_f64print: 能力分叉（qlmc 编不出）
…（另 3 个 @ffi SKIP：cb_thread / cb_wait / cb_timer）
通过 252 项 SKIP 4 项 KNOWN-RED 0 项 失败 1 项（用例 257/257）
FAIL 用例：s22_f64print
```

与基线**同一根因**（qlmc ELF 后端没有运行时 strtod，`docs/07-gaps §4.6b`），不是新增。
gate_all 不传 `--allow-known-red`，所以如实计 FAIL；CI 口径 `--allow-known-red` 下它是
`KNOWN-RED 1 项 失败 0 项`（基线 §3.7 已记录）。用例数从基线 248 增至 257，PASS 从 243 增至 252。

### 4.8 gfx_test — PASS（11 PASS / 0 FAIL / 1 SKIP，34.90s）← 基线 3 条红项全部转绿

```text
== 汇总：11 PASS / 0 FAIL / 1 SKIP ==
  PASS   [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
  PASS   [1b] arm64 可编 —— 50018 字节
  PASS   [2] win 可跑 —— rc=0 client=64x48
  SKIP   [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，本机复现不出'无显示'
  PASS   [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:90）
  PASS   [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
  PASS   [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
  PASS   [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
  PASS   [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
  PASS   [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
  PASS   [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
```

基线 3 PASS / 3 FAIL / 1 SKIP → 本次 11 PASS / 0 FAIL / 1 SKIP：`[1b]` arm64 发射层、
`[3]` elf 建窗、`[4]` 像素证据全部转绿，并新增 `[4b]/[5]/[5b]/[5c]/[5d]` 五条 v5.56 判据。
`[2b]` SKIP 与基线同一条（环境复现不出"无显示"，不是红项）。

## 5. 与 docs/reports/GATE-BASELINE.md 的差异表

| 基线红项（18 条） | 基线现象 | 本次结果 | 结论 |
|---|---|---|---|
| bad：`int_str_cat` / `int_str_cmp` / `parfor_nored` / `parfor_f64_mixed` / `parfor_f64_red`（5） | v5.54 基线二进制不认识 v5.55 新增检查 | bad PASS 102/102 | **转绿（5）** |
| qlmc_test：同上 5 个用例（5） | 版本差（接受 / 旧消息 / 崩溃） | 全部 PASS | **转绿（5）** |
| qlmc_test：XDG 噪声（基线 4 条手跑 / 1 条复跑） | wine `XDG_RUNTIME_DIR` 占 stderr 首行 | 本次 8 条（同类） | 仍在（环境噪声，非新增类别） |
| elf_diff：`s22_f64print`（1） | ELF 后端无运行时 strtod | 仍 1 条 | 仍在（已登记缺口） |
| gfx：`[1b]` arm64 可编（1） | qlmc 拒绝 opcode 53/29 | PASS（50018 B） | **转绿（1）** |
| gfx：`[3]` elf 可跑（1） | `x11 open failed (code=-3)` | PASS rc=0 client=64x48 | **转绿（1）** |
| gfx：`[4]` 像素证据（1） | [3] 的后果，没有校验和 | PASS cpu_cs==dc_cs==3375135557 | **转绿（1）** |
| gfx：`[2b]`（非红，SKIP） | 环境复现不出"无显示" | 仍 SKIP | 不变 |
| **新增**：qlmc_test `_emit_call_args` 源字符串判据（1） | — | FAIL（确定性） | **新增红项 1 条**（§6；判定非功能回归） |

**汇总：基线 18 条红项中 13 条转绿**（bad 5 + qlmc_test 版本差 5 + gfx 3）；4 条
XDG 类仍在（本次 8 个实例）；1 条 elf 已知红仍在；**新增红项 1 条**。

## 6. 新增红项（唯一一条）：判据漂移，非功能回归

### 6.1 原文

```text
[FAIL] qlmc _emit_call_args 的 Win64 布局代码不见了：缺 ['32 + 8 * k', 'stk = 32 + 8 * nstk']
```

### 6.2 最小复现

判据来源 `tests/qlmc_test.py:2427-2435`（该段自基线 `acb0516` 以来**未改**）：
它只读 `_emit_call_args` 的函数体，要求其中出现这两个字面量。逐字复现（证据全文
`/tmp/finalgate/logs/new-red-audit-repro.log`）：

```text
acb0516 (基线) missing = NONE (audit would PASS)
HEAD 41637be  missing = ['32 + 8 * k', 'stk = 32 + 8 * nstk']
```

### 6.3 根因

v5.56 块 4 的 `c87280c`（"a64 块 4：栈形参/窄化/动态清零 + 8 个实参寄存器"）把
`_emit_call_args` 里的两条 Win64 布局算术**原样搬进**两个 helper：

```diff
-        stk = 32 + 8 * nstk
+        stk = _emit_call_stack(nstk)          # 新增 helper 内含 32 + 8 * nstk
-        _ir_emit(fc, OP_STKARG, 0, vals.get(ai), 0, 32 + 8 * k)
+        _ir_emit(fc, OP_STKARG, 0, vals.get(ai), 0, _emit_call_stkoff(k))   # 含 32 + 8 * k
```

HEAD 源码事实：`bootstrap/qlmc/qlmc.qma:10492-10493`（`_emit_call_stack` 里的
`let mut stk = 32 + 8 * nstk`）、`10506-10510`（`_emit_call_stkoff` 里的
`return 32 + 8 * k`）、`10525`/`10549`（`_emit_call_args` 调用这两个 helper）。
字面量都还在文件里，只是不在判据盯着的那个函数体里。块 4 报告 §5.8 自述
**没有跑 `tests/qlmc_test.py` 全量**（`docs/reports/A64-BLOCK4-REPORT.md:212`），所以该漂移
没有在块内被发现。

### 6.4 判定：**不是源码功能回归**，也不是环境噪声

* 布局代码没丢：`_emit_call_args` 现在通过 `_emit_call_stack(nstk)` /
  `_emit_call_stkoff(k)` 取值，x86 分支的算术与基线逐字相同（`32 + 8*nstk`、
  `32 + 8*k`，且 16 对齐补 8 的逻辑也在 helper 里）；
* 同一次 qlmc_test 的 IR/运行期判据全 PASS：
  `s109/main: frame=40B（32 B shadow 在）`、`s110/main: frame=80B`、
  `s111/main: frame=48B`、`出向 @ffi 实参装载是 Win64` 全 PASS、
  `qlmc _arg_reg_of` / `_out_arg_reg: RCX→RDX→R8→R9` PASS；
* 依赖 Win64 ABI 的 gfx `[2]`（wine 跑 Windows API）与 `[5]`（arm64 对拍）也 PASS；
* 判据自己的注释写着"**故意不做模糊匹配**：改顺序/改名字都必须让门禁红，提醒作者
  同步更新这里与 07-gaps §7.68"——即这条检查本来就是"重构后要人同步"的哨兵。

### 6.5 建议修法（不在本任务改动范围，需 test 维护者执行）

只同步判据文本、不改判据意图（`tests/qlmc_test.py`）：
`_emit_call_args` 要含 `_emit_call_stack(nstk)` / `_emit_call_stkoff(k)`（保留现有
`OP_STKALLOC` / `OP_STKARG` / `OP_ARG` / `argbase + ai`）；`_emit_call_stack` 里要含
`32 + 8 * nstk`，`_emit_call_stkoff` 里要含 `32 + 8 * k`；顺手同步 `docs/07-gaps §7.68`
里对内联布局的描述。改完单点复跑（约 20 分钟）：

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --only qlmc_test \
    --workdir /tmp/finalgate/rerun
```

## 7. 已知红项最终归类

### 7.1 环境噪声（8 条，全部在 qlmc_test）

| # | 检查 | 现象 |
|---|---|---|
| 1 | 常量除零 `/ 0` | `_diag_body()` 取 stderr 首行，首行是 wine 的 XDG 告警 |
| 2 | 常量除零 `% 0` | 同上 |
| 3 | 用户函数 arity（extra） | 同上 |
| 4 | 用户函数 arity（missing） | 同上 |
| 5 | substr UTF-8 边界（cut-start） | 同上 |
| 6 | substr UTF-8 边界（cut-end） | 同上 |
| 7 | lexer 列号 | 同上 |
| 8 | to_int 边界契约 | 比原始 stderr 字节；两侧都多一行相同的 XDG |

机制复现（`/tmp/finalgate/logs/xdg_probe.err`）：

```text
$ WINEDEBUG=-all wine build/qlmc.exe build build/v4307_const_div.qma -o /tmp/finalgate/logs/xdg_probe.exe
rc=2
stderr:
error: XDG_RUNTIME_DIR is invalid or not set in the environment.   ← wine 噪声（首行）
qlmc: integer division by zero                                     ← qlmc 的真实诊断（第二行）
```

qlmc 正文逐字正确、**rc 不受影响**；只影响 qlmc_test 里两处"直接比原始 stderr"的
检查（`_diag_body()` 取首行 + `to_int` 比常量）。条数随 wine 会话波动：基线 1–4 条，
本次 8 条（任务给定已知范围 4–9）。与基线同属一类，不是新增红项类别。

### 7.2 已登记缺陷（1 条）

| 项 | 现象 | 登记 |
|---|---|---|
| elf_diff `s22_f64print` | qlmc ELF 后端无运行时 strtod，>16 位/次正规/溢出档 f64 字面量编不出 | `docs/07-gaps §4.6b`；`tests/elf_diff.py::KNOWN_RED` |

### 7.3 功能已转绿（13 条）

bad 5 条（`int_str_cat` / `int_str_cmp` / `parfor_nored` / `parfor_f64_mixed` /
`parfor_f64_red`）+ qlmc_test 同 5 个用例 + gfx `[1b]` / `[3]` / `[4]`。

### 7.4 新增（1 条）

qlmc_test `_emit_call_args` 源字符串判据漂移（§6）。

## 8. 结论

* 8 项门禁：**6 PASS / 2 FAIL / 0 SKIP**（gate_all 退出码 1）。FAIL = qlmc_test
  （8 条环境噪声 + 1 条新增判据漂移）、elf_diff（1 条已登记能力缺口）。
* 任务给定口径**全部符合**：`cases` 用 `--max-gap 108` 棘轮 PASS；`bad` PASS
  （102/102，v5.56 新诊断生效）；`gfx` = 11 PASS / 0 FAIL / 1 SKIP；`bootstrap`
  q1 == q2（且 md5 `f8e81148…` = 最终 PE）；`docs` / `static_words` PASS。
* **新增红项 = 1**（qlmc_test 源字符串判据未随 v5.56 块 4 的 `c87280c` 重构同步；
  确定性、非环境、非功能回归）。若验收要求"新增红项 = 0"，需先按 §6.5 同步
  `tests/qlmc_test.py` 再单点复跑 qlmc_test；本任务纪律不允许改 tests/，故如实留红。

## 9. 复跑方法

```bash
cd /root/Quelmara/wt-finalgate
# 全量（约 30 分钟，qlmc_test ≈20 分钟、elf_diff ≈8 分钟）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/finalgate/run --json-out /tmp/finalgate/summary.json
# 单项
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --only qlmc_test --workdir /tmp/finalgate/rerun
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --only elf_diff --workdir /tmp/finalgate/rerun
# ELF 已知红的 CI 口径（不改判据，只把 KNOWN_RED 记账）
python3 tests/elf_diff.py --allow-known-red s22_f64print
```

注意事项：

1. `build/` 必须存在（`gate_all.py` 会自动建）；`build/` 已被 `.gitignore` 忽略。
2. `tests/elf_diff.py` / `tests/gfx_test.py` 只认 `build/qlmc.exe`；**一次只跑一套**，
   不要在跑的过程中替换该文件。
3. wine 的 XDG 告警是环境噪声（rc 不受影响）；qlmc_test 的 8 条同类红项会随 wine 会话波动，
   不要当成源码回归。
4. `s22_f64print` 是 `KNOWN_RED` 表内条目；gate_all 不传 `--allow-known-red`，所以计 FAIL。
5. 本机若有其它会话在跑 bench/CI，耗时会被拉长，以各自日志为准。

---

**证据文件**：`/tmp/finalgate/logs/`（`gate_all.out`、8 项日志、`xdg_probe.err`、
`new-red-audit-repro.log`、`qlmc_acb0516.qma` 基线源码快照）；JSON 摘要
`/tmp/finalgate/summary.json`。


---

## 附录 A：合并后的最终 HEAD 复验（lead，2026-12-14）

本报告的 8 项是在 `41637be` 上跑的。之后 master 又合入 5 个分支，但**编译器源码
（`bootstrap/qlmc/qlmc.qma`）零变化**，变化只在 docs / tests / CI：

| 合并 | 对门禁的影响 |
|---|---|
| `gfxcov`（绘图原语判据） | `tests/gfx_test.py` 从 11 条扩到 **16 条**（clear/fill_rect/line/circle 三端对拍 + Python 参考），本报告 §5 的 gfx 行已被取代 |
| `ci-a64`（CI 接线） | 新增 `tools/dev/run_a64_gates.sh` + `.github/workflows/ci.yml` 的 `a64gates` job |
| `langdoc`（语言参考） | docs/02-language.md §8.5.1；另把 09-unified-core §1.1 表标注为 v5.54 及以前 |
| `bench-core`（基准门禁） | 76/76 基准四趟产物 sha256 全同、无一 ≥+5% 慢项 |
| `finalgate` | 本报告 |

在最终 HEAD 上重跑/补跑的判据：

- `check_docs` PASS（含本轮新增报告的数字写法修正）；
- `check_cases --strict --max-gap 108` PASS（108/108，无新增缺口）；
- `check_bad` PASS（102 个负向用例，36 个两侧逐字同文）；
- `tests/gfx_test.py` **16 通过 / 0 失败 / 1 跳过**；
- `tools/dev/run_a64_gates.sh`：**5 项 PASS / 0 FAIL**（a64_mem 41、a64_arch 21、
  a64_prologue 5、gfx 16、ucore_parity 10）；
- 冷编 + 不动点：新 qlmc 编自己两次逐字节相同；
- `qf` 静态源码契约的**唯一新增红项已按"判据漂移"修正**：v5.56 块 4 把
  `32 + 8 * k` / `stk = 32 + 8 * nstk` 两条布局字面量搬进
  `_emit_call_stack` / `_emit_call_stkoff`（A64 无影子空间需要分叉），
  `tests/qlmc_test.py` 的源码契约检查同步改为在 helper 里钉住；
- 修正后 `qlmc_test` 全量复跑（clean run：`XDG_RUNTIME_DIR=/tmp/xdg`，
  `2026-12-14T18:38Z` 起约 23 分钟）：**通过 631 项、失败 8 项**，8 条
  **全部**是 wine 无显示环境把 `err:winediag:nodrv_CreateWindow` /
  `err:hid:*` 写进 stderr 首行的环境噪声（7 条诊断一致性 + 1 条 to_int），
  与基线归类一致；源码契约检查已 PASS，Darwin 旧产物假红已由
  `tests/qlmc_test.py` 的跑前清理修掉；
- `elf_diff` 仍是 1 条已知红 `s22_f64print`（ELF 无 strtod，07-gaps §4.6b），
  未新增。

---

## 附录 B：v5.58 收口门禁实测（2026-12-15，`audit` 工作树）

> 本节接在 v5.56 记录之后，登记 **v5.58.0（master `2adbc94`）** 的实测结果。
> 纪律同前：不改判据、不跳过、不假绿。原始日志在 `/tmp/audit-v558/logs/`
> （`/tmp` 可能被清理，本节自含结论与复跑命令）。

### B.1 口径

| 项 | 值 |
|---|---|
| 日期（UTC） | 2026-12-15 03:46 → 04:40 |
| 工作树 | `/root/Quelmara/wt-audit`（分支 `audit`，HEAD `2adbc94…` = master HEAD；跑门禁时只改了本任务文档） |
| 编译器 | 冻结副本 `build/qlmc.exe`：1,601,536 B，md5 `0fe26360…`，sha256 `16ea86fb…`（= v5.58 发布 PE；**不含** task-44 的 b35 修复与 task-39 的 gfx arm64 修复） |
| 环境 | Linux `7.0.0-44-generic` x86-64，24 核；Python 3.14.4；wine-10.0；gcc 15.2.0；Xvfb；qemu-aarch64 10.2.1 |
| 负载 | 共享开发机。主树 `build/qlmc.exe` 在 04:14Z 被其它任务重建过一次（md5 → `f410cc1c…`），发生在本轮 `qlmc_test` 结束**之后**；`elf_diff` / `gfx_test` 用 `wt-audit/build/qlmc.exe` 的冻结副本，不受影响 |
| 命令 | `python3 tools/dev/gate_all.py --compiler <frozen>/qlmc.exe --workdir /tmp/audit-v558 [--only …]`（三轮：轻项预跑 → 3 个重项 → 轻项编辑后复跑；本表轻项取**复跑**，重项取中轮） |

### B.2 汇总（8 项：7 PASS / 1 FAIL / 0 SKIP）

| # | 项 | 结果 | 子项计数 | 耗时 |
|---|---|---|---|---|
| 1 | docs | PASS | 734 个 Markdown；过期断言 / 索引 / 版本目录 / 数字单一来源 / 版本号同源全过 | 1.03s |
| 2 | cases | PASS（棘轮） | 383 个夹具；CASES 280 条（真差分 277 / qlmc-only 3）；已知缺口 108 = 基线 108（无新增） | 2.09s |
| 3 | static_words | PASS | std 66 个槽位 + qlmc 19 个 `SW_*`（共 128 个可用） | 0.81s |
| 4 | bad | PASS | 107 个负向用例；41 个两侧正文逐字相同；0 个已知单侧分叉 | 6.44s |
| 5 | qlmc_test | PASS | 通过 706 项 / 失败 0 项（冻结副本重跑复核，见 B.3） | 19m32.4s |
| 6 | bootstrap | PASS | q1 == q2，md5 都是 `0fe26360…`，1,601,536 B | 7.60s |
| 7 | elf_diff | PASS | 280 例：通过 276 + SKIP 4 + KNOWN-RED 0 + 失败 0 | 13m01.8s |
| 8 | gfx_test | **FAIL** | 17 PASS / **8 FAIL** / 1 SKIP；8 条 FAIL 全在 arm64（见 B.4） | 1m10.7s |

轻项复跑 04:39:51 → 04:40:09（总 17.96s；编辑前预跑为 25.22s，判定相同）；
重项 03:51:24 → 04:25:09（总 33m45s）。

**与 v5.56 附录 A 的规模差异**（同一判据，用例随合并增长）：CASES 257 → **280**、
夹具 360 → **383**、`qlmc_test` 通过 631 → **706**、`elf_diff` 用例 257 → **280**、
gfx 判据 16 → **26**（v5.57 的 gfxcov / 标题 / 关闭语义）。x86-64/ELF 侧新增判据
全过；arm64 侧出现运行期回归（B.4）。

### B.3 qlmc_test 的编译器口径（如实记录）

- 正式项：`tests/qlmc_test.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe` 跑
  19m32，**通过 706 项 / 失败 0 项**；起止 03:51:24 → 04:10:56，全程该路径 md5
  未变（主树 04:14Z 的重建在它结束之后）。
- 复核项：把 `0fe26360…` 冻结到 `/tmp/audit-v558/` 后再跑一遍
  （04:27:32 → 04:32:57，5m24s；缓存已热），**同样通过 706 项 / 失败 0 项**。
- stderr 里仍有 wine 的 `XDG_RUNTIME_DIR` 噪声；M29 的
  `tests/qlm_diag_norm.py` 已剥掉前导噪声行，不影响判定。

### B.4 gfx_test：arm64/qemu SIGSEGV 回归（task-39 修复中）

真实汇总：**17 PASS / 8 FAIL / 1 SKIP**。8 条 FAIL 全部是 arm64 产物在
qemu 下运行崩（`rc=-11`；`qemu: uncaught target signal 11 (Segmentation fault)`）：

| 判据 | 现象 |
|---|---|
| `[5]` arm64 可跑（与 x86-64 逐字节相同） | `rc elf=0 / arm64=-11` |
| `[5b]` arm64 像素证据 | arm64 输出里没有相等的校验和 |
| `[5c]` arm64 无 socket → 明确失败 | `rc=-11`（期望非 0 且有诊断） |
| `[6b]` 绘图原语（arm64 自证） | `rc=-11`；clear/fillrect/line/circle 全部缺 checksum/present/readback |
| `[6c]` 原语 stdout elf/arm64 逐字节相同 | 左 `client=64x48` / 右 `<EOF>` |
| `[7b]` arm64 大窗口分块 present | `rc=-11`；缺分块参数与校验和 |
| `[8]` 窗口标题 WM_NAME（elf + arm64） | elf 探针 rc=0；arm64 夹具 `rc=-11`、`qemu: uncaught target signal 11` |
| `[8b]` 关闭语义 WM_DELETE_WINDOW | elf 两侧 rc=0；arm64 夹具提前退出 `rc=-11` |

x86-64/ELF 侧全过（`[1] [1b] [2] [2g] [3] [4] [4b] [3b] [5d] [6] [6d] [6e] [7]`），
`[2b]` 仍是"环境复现不出无显示"的既有 SKIP。`[5d]`（arm64 X11 协议编码逐字节）
也 PASS ⇒ 编码层没坏，坏在 **arm64 产物的运行期**。**task-39 修复中**；修好后需
重跑 `tests/gfx_test.py` 与 `tools/dev/run_a64_gates.sh`，本节**不按全绿计**。

### B.5 本版性能口径（引用独立复核，不在本文件重复实测）

- `b35_branch`：unroll-only 编译器上 21.1→10.5 ms、0.99× C；**发布编译器上实测
  2.01×/2.00×**（21.2 vs C 10.6 ms，ifconv 把循环携带 `acc` 转 `CMOVC`）→
  **task-44 修复中/待复测，本文件不按 0.99× 计**。
- `b65_random_walk`：交替 A/B 时间 −12.8%（快 14.6%；IFCONV 原测 −14.3% /
  快 16.7%，差在噪声内）。
- autovec：31 项通过 / 0 失败；同进程向量段 2.93×、对旧编译器 2.96×。
- 逐项两趟表与偏差清单见 `docs/reports/PERF-V558-VERIFY.md`（分支 `perfver`，commit `20c2d80`）。

### B.6 复跑

```bash
cd /root/Quelmara/wt-audit
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # 先把 release PE 冻结
python3 tools/dev/gate_all.py --compiler "$PWD/build/qlmc.exe" --workdir /tmp/audit-v558
python3 tests/qlmc_test.py --qlmc "$PWD/build/qlmc.exe"    # 约 20 分钟（缓存热时约 5 分钟）
python3 tests/elf_diff.py                                 # 约 13 分钟
python3 tests/gfx_test.py                                 # 约 1 分钟，arm64 需 qemu-aarch64
```

## 附录 C：v5.58+fixes 最终 HEAD 实测（task-52 参考基线，2026-12-15）

> 工作树 `/root/Quelmara/wt-refbase`（分支 `refbase`，基于 master `f00a341`；
> 与 `0e5a7c2` **代码逐字节相同** —— 其后 4 个提交只改 Markdown）。
> 冻结编译器 `/tmp/refbase/qlmc.exe`：从主树 `build/qlmc.exe` 复制，
> 1,621,504 B，md5 `8b5bf64e74fd0eab246b917749883580`，
> sha256 `b01bda6c5cdc1205cbf56ad04cbc9540320e5178866546d35df14a834c248af3`，
> 构建时间 2026-12-15 05:51:27Z。开跑时间 09:15:00Z，结束 09:30:44Z。
> 原始日志 `/tmp/refbase/gate/logs/`；JSON 摘要 `/tmp/refbase/gate.json`。
> 纪律同前：不改判据、不跳过、不假绿。

```bash
python3 tools/dev/gate_all.py --compiler /tmp/refbase/qlmc.exe \
        --workdir /tmp/refbase/gate --json-out /tmp/refbase/gate.json
```

### C.1 汇总（8 项：8 PASS / 0 FAIL / 0 SKIP，总耗时 15m44s）

| # | 门禁 | 结果 | 真实计数 | 耗时（gate_all 计时） |
|---|---|---|---|---|
| 1 | docs | PASS | 740 个 Markdown（开跑时点）；本任务报告入库后复跑 741，仍 PASS | 1.84s |
| 2 | cases | PASS | 386 个夹具；CASES 283 条（真差分 280 / qlmc-only 3）；已知缺口 108 ≤ 基线 108 | 5.12s |
| 3 | static_words | PASS | std 66 个槽位 + qlmc 19 个 `SW_*`（共 128 可用） | 1.16s |
| 4 | bad | PASS | 107 个负向用例全部两侧拒绝；41 个两侧正文逐字相同；0 个已知单侧分叉 | 9.29s |
| 5 | qlmc_test | PASS | **712 通过 / 0 失败 / 0 跳过** | 10m05s |
| 6 | bootstrap | PASS | q1 == q2 == `8b5bf64e…`（1,621,504 B；q1 3.74s、q2 3.58s） | 7.34s |
| 7 | elf_diff | PASS | **279 通过 / 4 跳过 / 0 失败 / 0 KNOWN-RED**（用例 283/283） | 4m43s |
| 8 | gfx_test | PASS | **25 通过 / 0 失败 / 1 跳过**（arm64 已恢复） | 30.73s |

编译器与源码同步的判据：冻结二进制编 q1、q1 编 q2，**q1 与 q2 都是
`8b5bf64e…`，且等于冻结二进制本身**（`/tmp/refbase/gate/logs/bootstrap.log`）。
因此本轮 8 项门禁用的就是当前源码的自举不动点编译器；`dirty=1` 仅是未跟踪的
`docs/reports/PERF-REF-V559.md`（`build/` 已被 gitignore）。

### C.2 与已知红对照：新增红项 = 0

GATE-BASELINE（`acb0516`，4 PASS / 4 FAIL）登记的 18 条红项逐类复核：

| 历史红项 | 当时原因 | 本 HEAD 实测 |
|---|---|---|
| bad 5 条（int_str_* / parfor_*） | 基线二进制 v5.54 不认识 v5.55 新检查（版本差） | **PASS**：107/107 两侧拒绝（源码自举编译器） |
| qlmc_test 5 条版本差 | 同上 | **PASS**：712 通过 / 0 失败 |
| qlmc_test XDG 噪声（偶发 4–5 条） | wine 告警占 stderr 首行 | **PASS**：`tests/qlm_diag_norm.py` 归一化生效，0 失败 |
| elf_diff `s22_f64print` | ELF 后端无运行时 strtod | **PASS**：KNOWN-RED 0（ELF-STRTOD-REPORT） |
| gfx 3 条（elf 建窗/arm64 未实现/像素证据） | 旧能力缺口 | **PASS**：25 通过 / 0 失败 / 1 跳过 |
| gfx arm64 8 条 SIGSEGV（v5.58 新回归） | `_emit_ir_a64_store8i` 的 x9 scratch 撞临时池 | **PASS**：[1b] [5] [5b] [6b] [6c] [7b] [8] [8b] 全部逐字节对拍通过 |

即：历史已知红已全部清零，本轮**新增红项 = 0**。

### C.3 与同日更早一次全量门禁交叉核对

同一 md5 的编译器 06:24Z 曾在主树 `/tmp/final-gate5` 跑出 8 PASS / 0 FAIL
（qlmc_test 712/0、elf_diff 279 通过 + 4 SKIP、gfx 25/0/1，总耗时 37m10s）；
本轮为独立工作树重跑，结论一致。本轮 qlmc_test 10m05s、elf_diff 4m43s 明显
更短，是增量编译缓存已热（`build/` 与缓存目录复用），不是判据变化。
**勘误**：早前文档写的 docs 735 / CASES 285 两个数字与日志不符；
真实值是 **740 个 Markdown / CASES 283 条**（见 C.1，日志 `docs.log`、`cases.log`）。

### C.4 性能（同一冻结编译器，详见 `docs/reports/PERF-REF-V559.md`）

- 冻结编译器含 task-44 修复的 IR 证据：`wine /tmp/refbase/qlmc.exe irdump
  bench/speed/quelmara/b35_branch.qma main` → 主循环 **4×`JCMPI`**（imm=3/5/7/9）
  + 1 条回边 `JCMPI`、**0×`CMOVC`**；`b65_random_walk` 仍保留 4×`CMOVC`
  （与 `docs/reports/IFCONV-FIX-REPORT.md` §2.2 的判据同形）。IR 原文 `/tmp/refbase/b35.ir`。
- 全量 76 项 × 两趟 min-of-5：**76/76 有效、四路校验和全等**；比值中位
  **1.28×**、几何均值 **1.21×**；>2× 3 项（最大 b3 3.69×）。
- `b35_branch` **10.564 ms** vs C 10.707 ms（**0.99×**，判据 ≤11.0 ms ✓）；
  `b65_random_walk` **6.785 ms**（判据 ≤7.3 ms ✓；对 pre-ifconv 0.885×/0.889×）。
- 交替 A/B 两趟 min-of-5：b35 vs v5.58 发布 PE（md5 `0fe26360…`）
  0.491×/0.501×、vs pre-ifconv（sha256 `54ff30ca…`）0.950×/1.006×；
  b65 vs pre-ifconv 0.885×/0.889×、vs 发布 PE 0.999×/1.006×。其余 7 项
  vs pre-unroll（`565dda54…`）在 ±10% 噪声内持平（b77/b52 各有一趟受并发负载，
  逐趟数据与噪声锚见 `docs/reports/PERF-REF-V559.md` §10.2）。
- autovec 两套（`--baseline /tmp/perfver/qlmc.exe`）：`tests/auto_vec_test.py`
  **55 通过 / 0 失败 / 0 跳过**；`tests/auto_vec_dot_test.py`
  **19 通过 / 0 失败 / 0 跳过**。

### C.5 夹具对 stage-0 的 stdout/rc（qlmc_test 日志逐项）

qlmc_test 的 CASES 同时覆盖自动向量化、展开器与 ifconv 修复的 stage-0 差分；
本轮逐项 PASS（节选自 `/tmp/refbase/gate/logs/qlmc_test.log`）：

| 夹具 | 判据行 |
|---|---|
| `auto_vec_sum` | qlmc 产物 PE32+；与 stage-0 输出逐字节相同（51 字节, rc=0） |
| `auto_vec_mul` | 与 stage-0 输出逐字节相同（172 字节, rc=0） |
| `auto_vec_xmm` | 与 stage-0 输出逐字节相同（28 字节, rc=0） |
| `auto_vec_nomatch` | 与 stage-0 输出逐字节相同（82 字节, rc=0） |
| `auto_vec_perf` | 与 stage-0 输出逐字节相同（26 字节, rc=0） |
| `auto_vec_dot` | 与 stage-0 输出逐字节相同（151 字节, rc=0） |
| `unroll_basic` / `unroll_order` / `unroll_bench` | 与 stage-0 输出逐字节相同（37 / 37 / 26 字节, rc=0） |
| `unroll_probe` | 与 stage-0 输出逐字节相同（10 字节, rc=0；stderr 归一化后一致） |
| `unroll_var` | 与 stage-0 输出逐字节相同（389 字节, rc=0） |
| `ifconv_b35like` | 与 stage-0 输出逐字节相同（15 字节, rc=0） |

### C.6 复跑

```bash
cp /root/Quelmara/Quelmara/build/qlmc.exe /tmp/refbase/qlmc.exe   # 冻结（md5 8b5bf64e…）
cd /root/Quelmara/wt-refbase
python3 tools/dev/gate_all.py --compiler /tmp/refbase/qlmc.exe \
        --workdir /tmp/refbase/gate --json-out /tmp/refbase/gate.json
python3 tools/dev/perf_vs_c.py --qlmc /tmp/refbase/qlmc.exe \
        --out build/perf_ref --report docs/reports/PERF-REF-V559.md
python3 tests/auto_vec_test.py --qlmc /tmp/refbase/qlmc.exe --baseline /tmp/perfver/qlmc.exe
python3 tests/auto_vec_dot_test.py --qlmc /tmp/refbase/qlmc.exe --baseline /tmp/perfver/qlmc.exe
```

## 附录 D：v5.59 最终 HEAD 实测（task-53 最终收口，2026-12-15）

> 工作树：`/root/Quelmara/Quelmara`（master）。门禁口径 HEAD `922266d`
> （开跑时；其后 `e324f9a` / `d4c9cfe` / `bba07f7` / `68560c6` / `400d773` 均为
> 文档与台账工具提交，`bootstrap/qlmc/qlmc.qma` 未变，编译器 md5 一致）。
> 编译器：`build/qlmc.exe`，1,747,456 B，md5 `94e85119fc166f2665741d65f3761897`，
> sha256 `cecfff496f38fe9765205c253ea34199c087c28da185a7ca2fe155ae5235b02a`，
> 构建时间 2026-12-15T13:45:21Z。环境：Linux 7.0.0-44-generic x86_64 24 核，
> Python 3.14.4，wine-10.0，Xvfb/qemu-aarch64/aarch64-binutils 在 PATH。
> 纪律：不改判据、不跳过、不假绿；同一时间只跑一个门禁/基准实例（唯一例外
> 见 D.2，且已用串行复跑归零）。

### D.1 命令与汇总

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
        --workdir /tmp/finalgate559/gate --json-out /tmp/finalgate559/gate.json
```

开跑 2026-12-15T13:47:50Z、结束 14:19:14Z，gate_all 计时总耗时 **31m18.2s**；
原始日志 `/tmp/finalgate559/gate/logs/`，JSON 摘要 `/tmp/finalgate559/gate.json`。

| # | 门禁 | 结果 | 真实计数（日志原文口径） | 耗时 | 日志 |
|---|---|---|---|---|---|
| 1 | docs | PASS | 检查 748 个 Markdown；过期断言/索引/版本目录/数字单一来源/版本号同源全过 | 0.71s | `docs.log` |
| 2 | cases | PASS（棘轮） | 检查 393 个夹具；CASES 294 条（真差分 291 / qlmc-only 3）；已知缺口 104 ≤ 108 | 1.60s | `cases.log` |
| 3 | static_words | PASS | std 66 个槽位 + qlmc 19 个 `SW_*`（共 128 可用） | 0.78s | `static_words.log` |
| 4 | bad | PASS | 107 个负向用例两侧都拒绝；41 个两侧正文逐字相同；0 个已知单侧分叉 | 5.74s | `bad.log` |
| 5 | qlmc_test | 首跑 FAIL → 串行复跑 PASS | 首跑 727 通过 / 4 失败（并发假红，见 D.2）；串行复跑 **734 通过 / 0 失败** | 15m51.2s / 9m39s | `qlmc_test.log`；`/tmp/finalgate559/qlmc_test_serial.log` |
| 6 | bootstrap | PASS | q1 == q2 == `94e85119…`（1,747,456 B；q1 5.10s、q2 5.01s） | 10.03s | `bootstrap.log` |
| 7 | elf_diff | PASS | 290 通过 / 4 跳过 / 0 KNOWN-RED / 0 失败（用例 294/294） | 13m25.7s | `elf_diff.log` |
| 8 | gfx_test | PASS | 25 通过 / 0 失败 / 1 跳过（arm64 8 项全恢复；跳过为既有 win 无显示不可复现项） | 1m42.4s | `gfx_test.log` |

**结论：8/8 通过；新增红项 = 0。**

### D.2 qlmc_test 首跑 4 条假红 → 串行复跑 734 通过 / 0 失败

- **首跑**：727 通过 / 4 失败。4 条为 `ifconv_nomatch`、`str_runtime`、
  `t36_arrparam`（"qlmc 产物不是 PE"）、"数组实参 → []T"（`write_text() failed`）。
- **同一时段第二份实例**：另一 agent 于 14:00:13 在同一主树启动
  `tests/qlmc_test.py`（输出 `/var/tmp/lea/qlmc_test_base.log`），两份进程共用
  `build/qlmc_*.exe` 产物路径。对方同样 727 通过 / 4 失败，但**失败夹具集合不同**
  （`ifconv_basic` / `ifconv_b35like` / `pit2_float_alias` / `to_int` 边界）。
  判定：**非确定性的产物路径覆盖竞态**（一方删除/截断另一方正在写的产物），
  不是源码回归；失败形态（`write_text() failed`、"产物不是 PE"）与磁盘无关
  （开跑时 `/tmp` 有 3.6G、`/` 有 6.7G 可用）。首跑日志保留为证据。
- **串行复跑**（唯一负载，`XDG_RUNTIME_DIR=/tmp/xdg`，`WINEDEBUG=-all`）：
  **734 通过 / 0 失败**，EXIT=0，9m39s（14:20:45→14:30:24），
  日志 `/tmp/finalgate559/qlmc_test_serial.log`。
- 计数差 734−731 = 3：首跑里 4 个夹具构建失败后其后续断言被跳过，串行复跑补回
  3 条断言；本 HEAD 总用例 734。

### D.3 与已知红对照：新增红项 = 0

逐类复核 GATE-BASELINE（`acb0516`）登记的 18 条：bad 5 条 → 107/107 两侧拒绝；
qlmc_test 5 条版本差 → 0 失败；XDG/wine 噪声 → 0 失败；elf_diff `s22_f64print`
→ KNOWN-RED 0；gfx 3 条 → 25/0/1；gfx arm64 8 条 SIGSEGV → `[1b] [5] [5b] [6b]
[6c] [7b] [8] [8b]` 全过。
与 task-52 参考基线（附录 C，8/0/0）对照：**无新增红、无判据变化**；
本 HEAD 用例数更多（elf_diff 294 例、CASES 294 条）仍全过。

### D.4 自举/冷编不动点与编译器内容

| 项 | 值 |
|---|---|
| stage1 | `build/qlmc.exe`，1,747,456 B，md5 `94e85119…` |
| stage2 | build 编 `bootstrap/qlmc/qlmc.qma --target win` → `q1.exe`，md5 `94e85119…` |
| stage3 | q1 编同一源码 → `q2.exe`，md5 `94e85119…` |
| 判据 | **stage1 == stage2 == stage3**（`cmp` 逐字节相同） |
| IR 抽样 | `b35_branch` main：**5×`JCMPI` / 0×`CMOVC`**（`/tmp/finalgate559/ir_b35.txt`） |

产物 `/tmp/finalgate559/bootstrap/{q1,q2}.exe`；门禁内 bootstrap 项独立复跑 q1==q2
（`bootstrap.log`），同 md5。

### D.5 性能验收（13 项关键基准 × 两趟交替 ABBA，min-of-5）

口径：new = `build/qlmc.exe`；ref = `/tmp/refbase/qlmc.exe`（v5.58+fixes 冻结二进制，
sha256 `b01bda6c5cdc1205cbf56ad04cbc9540320e5178866546d35df14a834c248af3`）；
pass1 = new→ref、pass2 = ref→new；每趟 `--langs quelmara c --reps 5`；合成值 =
两趟最小（等价 min-of-10）；C 为同表 `gcc -O2`。日志
`/tmp/finalgate559/perf/{new1,new2,ref1,ref2}.{log,json}`，合成表
`/tmp/finalgate559/perf/ab13_final.json`。

| 基准 | ref（v5.58） | new（v5.59） | C（-O2） | new/C | 提速（ref/new） | 耗时降幅 |
|---|---:|---:|---:|---:|---:|---:|
| b35_branch | 10.7632 | **10.5441** | 10.6454 | **0.99×** | 1.021× | −2.0% |
| b65_random_walk | 6.9759 | **6.7735** | 4.4496 | 1.52× | 1.030× | −2.9% |
| b61_cache_scan | 6.2115 | **3.3972** | 3.1670 | 1.07× | **1.828×** | −45.3% |
| b48_sum_matrix | 0.1803 | **0.0958** | 0.0892 | 1.07× | **1.883×** | −46.9% |
| b52_io_scan | 0.8084 | **0.5432** | 0.4529 | 1.20× | **1.488×** | −32.8% |
| b62_pred_branch | 15.6673 | **8.6888** | 8.7245 | **1.00×** | **1.803×** | −44.5% |
| b57_pow_mod | 167.4488 | **118.0128** | 115.2545 | 1.02× | 1.419× | −29.5% |
| b3_recursion | 9.2320 | **7.6195** | 2.4464 | 3.11× | 1.212× | −17.5% |
| b77_rec_fib | 0.8543 | **0.6854** | 0.2312 | 2.96× | 1.247× | −19.8% |
| b5_string | 72.6915 | **42.4792** | 47.0328 | **0.90×** | 1.711× | −41.6% |
| b46_strcat | 14.8214 | **12.7065** | 10.4870 | 1.21× | 1.166× | −14.3% |
| b28_matrix | 35.5713 | 35.3509 | 24.7384 | 1.43× | 1.006× | −0.6% |
| b13_collatz | 135.8363 | **122.3390** | 83.9261 | 1.46× | 1.110× | −9.9% |

- **13/13 四路校验和一致**（new1 == new2 == ref1 == ref2 的 stdout 校验和；同趟
  quelmara == C）。
- **无 >5% 退化**：最小 ref/new = **1.006×**（`b28_matrix`，漂移 0.2%/0.4%，
  噪声内）；13 项全部 ≥ 1.0×，无一项变慢。
- **绝对阈值**：`b35_branch` **10.54 ms ≤ 11.0 ms**；`b65_random_walk`
  **6.77 ms ≤ 7.3 ms**。
- **收益复现**（相对 v5.58 参考二进制）：vec3 声称 ≥15% → b61 **−45.3%**、
  b48 **−46.9%**、b52 **−32.8%**（三项均 ≥20%）；scalar 声称 b62 ≥10% →
  **−44.5%**；callopt 声称 b3/b77 ≥10% → **−17.5% / −19.8%**；inline 声称 b57
  ≥10% → **−29.5%**（对 C 1.02×）；strrt 声称 b5/b46 ≥10% → **−41.6% /
  −14.3%**（b5 对 C 0.90×）。
- **噪声**：共享开发机开跑 loadavg 2.05–2.10、结束约 2.7；`b61` 两趟漂移 12.5%
  （内存带宽型），`b48`/`b52` 是 0.09–0.81 ms 的微秒级项，比值只作同表横向参考。

### D.6 回归红线复核

1. **冷编/自举不动点**：见 D.4（stage1==stage2==stage3）。
2. **A64 行为门禁**：`bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe
   --workdir /tmp/finalgate559/a64` —— **8 项全部 PASS / 0 失败 / 0 跳过**，
   总耗时 47.60s；计数 a64_mem 41、a64_arch 22、a64_prologue 5、gfx 25（+1
   跳过）、ucore_parity 10、a64_str2int 48、toml_serial 64、a64_f64 44；
   日志 `/tmp/finalgate559/a64_gates.log`。
3. **A64 产物字节的如实说明**：相对 v5.58 参考二进制，A64 产物**并非**逐字节
   不变 —— 差异来自 defects2 的 §7.73.2 死字节修复（A64 不再发射整段 x86
   运行库）：`a64_zero` 6414→3417 B、v3 `a64src` 6634→3637 B，**都是 −2997 B**
   （与 `docs/reports/DEFECTS2-REPORT.md` 的 hello 5578→2581 同值），公共前缀 96 B / 公共
   后缀 1351 B 同形。各优化任务（vec3/scalar/callopt/inline/strrt）的「A64 产物
   不变」声明按各自报告口径成立（vec3 234 产物全同；scalar 482 夹具 0 差异；
   callopt 16/16；inline 入口短路；strrt 270/270），本轮以 A64 行为门禁 8 级 +
   gfx 25/0/1 复核。
4. **非匹配产物（x86）与自动向量化零泄漏**：用最终源码把 `_avx_try` /
   `_avxw_pre` 首行强制 `return 0` 编出消融对照 `qlmc_noavx.exe`
   （md5 `961267c2c6c272719f1f8518bbf12baf`），对 6 个夹具做产物三分对照
   （日志 `/tmp/finalgate559/ablate/`）：
   - 对照有效性：最终 PE 编译器与「源码原样 ELF 编译器」的产物 6/6 逐字节相同；
   - `auto_vec_nomatch` / `selfhost/s1_basics` / `selfhost/s4_agg`：最终编译器
     产物 **== 消融编译器产物**（自动向量化对这些产物零影响）；
   - `auto_vec_sum` / `auto_vec_dot` / `auto_vec_vec`：产物不同（向量段确实生成）。
   它们与 v5.58 参考的字节差经 IR 对照归因到 callopt 的 `ADD slot; RET slot`
   往返消除（IR/vreg 少 1 条、寄存器分配 r7→r6 等），非自动向量化。

### D.7 auto_vec 两套判据

- **对 v5.58 参考基线**（含 v1/v2、不含 v3）：`auto_vec_test` 95 通过 / 5 失败，
  `auto_vec_dot_test` 17 通过 / 2 失败。7 条失败**全部**是「与 v5.58 产物逐字节
  不同」的跨版本 A/B 项（非匹配夹具 / s1_basics / s4_agg / 点积夹具 / v3 arm64）；
  正向夹具、IR 层（AVXV/AVXD/AVXW 命中与负向不命中）、机器码
  （movdqu/paddq/pmuludq/pshufd）、stdout 与标量版、性能（v3 向量段 4.05×；
  点积 2.63×、纯 SIMD 1.51×）、PE、`--check-opt`、fail-fast 全程 PASS。
- **对消融对照**（同一 HEAD 源码、仅把 `_avx_try` / `_avxw_pre` 首行强制
  `return 0`，即只关自动向量化本身）：`auto_vec_test` **100 通过 / 0 失败 /
  0 跳过**（EXIT=0，日志 `/tmp/finalgate559/autovec_ablation_full.log`）、
  `auto_vec_dot_test` **19 通过 / 0 失败 / 0 跳过**（EXIT=0，日志
  `/tmp/finalgate559/autovec_dot_ablation.log`）；D.6 的 4 条非匹配/点积/A64
  A/B 项全部转 PASS。同趟性能段实跑：v1/v2 向量段 2.97× / 2.71×、
  v3 3.81×、点积纯 SIMD 1.57×。消融对照与最终编译器只差自动向量化本身，
  是 auto_vec 套件 A/B 的正确控制。
- **结论**：自动向量化的正确性判据全过；对 v5.58 的 7 条字节 A/B 红是
  「基线与后续 v5.59 codegen 变更」的跨版本口径差，不是自动向量化泄漏
  （消融对照 + IR 归因双重证据）。

### D.8 复跑

```bash
# 0) 编译器
md5sum build/qlmc.exe                     # 94e85119fc166f2665741d65f3761897

# 1) 八项门禁（约 31 分钟；qlmc_test/elf_diff 较重）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
        --workdir /tmp/finalgate559/gate --json-out /tmp/finalgate559/gate.json

# 2) qlmc_test 串行唯一负载复跑（正式口径）
XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe \
  > /tmp/finalgate559/qlmc_test_serial.log 2>&1; echo "EXIT=$?"

# 3) 13 项两趟交替 A/B（驱动脚本 /tmp/finalgate559/ab13.py；单趟命令示例）
QLMC=$PWD/build/qlmc.exe WINE=$(command -v wine) python3 bench/speed/run.py \
  --langs quelmara c --reps 5 --require-complete \
  --only b35_branch b65_random_walk b61_cache_scan b48_sum_matrix b52_io_scan \
         b62_pred_branch b57_pow_mod b3_recursion b77_rec_fib b5_string \
         b46_strcat b28_matrix b13_collatz \
  --json /tmp/finalgate559/perf/new1.json --output-dir /tmp/finalgate559/perf/new1/build

# 4) A64 8 级行为门禁
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/finalgate559/a64

# 5) auto_vec 两套（v5.58 参考基线；消融对照命令见 D.6）
python3 tests/auto_vec_test.py     --qlmc build/qlmc.exe --baseline /tmp/refbase/qlmc.exe
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc.exe --baseline /tmp/refbase/qlmc.exe
```

## 附录 E：v5.60 发布 HEAD 实测（2026-12-15，编译器 md5 `3d4f1fba…`）

`gate_all`（默认 18 项：8 main + 10 aux）在 HEAD 上跑出 **17 PASS / 1 FAIL**，
唯一 FAIL 是 `std_elf_lib` 的 `std/serialize.qma` 在并发负载下 >60s 超时；
**单跑 `check_std_elf_lib --strict --max-gap 13` = 65/65 PASS、rc=0**，属环境假红。

| 项 | 结果 |
|---|---|
| docs / cases / static_words / bad | PASS（cases 104≤108；bad 107/107，41 条两侧同文） |
| qlmc_test | **754 通过 / 0 失败** |
| bootstrap | PASS（build == s2 == s3，`3d4f1fba…`） |
| elf_diff | **297 通过 / 4 跳过 / 0 失败**（301 例，0 已知红） |
| gfx_test | **25 通过 / 0 失败 / 1 跳过** |
| aux 10 项 | 9 PASS + std_elf_lib 单跑 PASS（见上） |
| A64 聚合 A/B | 252/252 逐字节相同、0 变化；run_a64_gates 8/8 PASS |

性能与归因见 `docs/reports/PERF-V560-GATE.md`、`docs/reports/V560-MERGE-VERIFY.md`、
`docs/reports/POST-MERGE-EVIDENCE.md` 与 `docs/versions/v5.60/CHANGELOG.md`。

## 附录 F：v5.61.0 发布门禁（2026-12-16，编译器 md5 `0a3e920a…`）

v5.61 的发布门禁口径比 v5.60 更宽：`gate_all` 已扩到 **24 项**
（8 main + 10 aux + 6 feat），另加 `run_a64_gates`（10 级，含 A64 执行级差分与 `.bss` 原子对齐判据）
与 Linux+wine 的 PE 主回归。精确计数只写在 `docs/06-status.md` 与
`docs/versions/v5.61.0/CHANGELOG.md`（数字单一来源），本附录只记口径与结论：

- `gate_all` 24 项：main（docs/cases/static_words/bad/qlmc_test/bootstrap/
  elf_diff/gfx）+ aux 10 项 + feat 6 项（irdump/bench_gate/qlmc_tail/
  auto_vec/auto_vec_dot/ucore）。
- 自举不动点：官方冷编链 stage-0→s1→s2→s3，判据 s2==s3，且与
  `build/qlmc.exe` 同 md5；`gate_all` 的 bootstrap 项另判 q1==q2。
- 三端：`run_a64_gates` 10 级（a64_mem/arch/prologue/gfx/ucore/str2int/
  toml_serial/f64/a64_exec/a64_bss_align）全过；`a64_exec_sweep` 全量夹具 DIFF=0、
  TIMEOUT=0、EXEC_ERR=0；`run_win_tests.py`（Linux+wine）0 失败。
- 历史红项：`s32_thread` 夹具竞态已修（elf_diff 不再偶发红）；
  `std_elf_lib` 的 std/serialize 超时属并发负载环境项，单跑复核通过。
- 已知未修：b3/b77 2.4×（二层递归内联）、b23 2.0×（store 端口）、
  b13 1.4×、b28 1.29×；A64 网络族仍是显式拒绝（A64-3 待移植）。

性能回归门禁的合入态承接见 `docs/reports/PERF-HEAD-AEF4BCB6.md`：HEAD（0a3e920a）相对
审计代码生成状态（75c59640）三臂隔离中位 −0.8%、b9_json −10.6%、printclob
阶段中位 0 影响、无确认 >3% 退化；76 项产物变化按 b9align 39/76、scope 2/76、
printclob 76/76、a64bss+eprint 0/76 分段归因（产物不跨阶段继承）。

结论：v5.61.0 发布态门禁全绿（口径见上），性能回归门禁无确认新增红。
