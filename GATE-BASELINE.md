# Quelmara 门禁基线（master @ acb0516）

> 本文件是一次**如实记录**：在干净的 worktree 上把 8 项门禁全部跑一遍，记下真实
> PASS/FAIL/SKIP、命令与原始输出节选。失败项**没有修**（本任务纪律：只记录，
> 不调判据、不跳过、不碰 VERSION）。复跑用 `python3 tools/dev/gate_all.py`。

## 1. 基线事实

| 项 | 值 |
|---|---|
| 日期（UTC） | 2026-12-14，14:38–14:51（分步手跑）；14:52–15:17 另用 `gate_all.py` 全量复跑一次（§2.1） |
| 工作树 | `/root/Quelmara/wt-gate` |
| 分支 / HEAD | `gate-baseline` / `acb0516f4f31cef48ec5488f8b78e451ea4394f8`（master，v5.55 开发末） |
| 工作树状态 | 开跑时干净（`git status --porcelain` 空）；本次只新增 `tools/dev/gate_all.py` 与本报告 |
| 基线编译器 | `/root/Quelmara/wt-mx/build/qlmc.exe`，9,851,392 B，md5 `3847c17aac58416132a4fcdf386e042d` |
| 编译器来源 | wt-mx 分支 `mx` @ `f6b14c3`（`docs(v5.54): VERSION 5.54.0 + CHANGELOG`），是 acb0516 的**祖先**；v5.55 的改动不在这个二进制里（见 §4.4） |
| 环境 | Ubuntu，kernel `7.0.0-44-generic`，24 核；Python 3.14.4；wine-10.0；`Xvfb`、`qemu-aarch64` 在 PATH；`/tmp/.X11-unix` 里有别的会话的 X server（wine 会连上，见 §4.1） |
| 原始日志 | `/tmp/gate/logs/`（只在本机，**不入库**）；下表逐项给了文件名 |

## 2. 汇总（8 项：4 PASS / 4 FAIL / 0 SKIP）

| # | 项 | 命令（相对工作树根） | 结果 | 耗时 | 退出码 | 原始日志 |
|---|---|---|---|---|---|---|
| 1 | docs | `python3 tools/dev/check_docs.py` | **PASS** | 1.06s | 0 | `check_docs.log` |
| 2 | cases | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **PASS**（棘轮） | 1.20s | 0 | `check_cases.log` |
| 3 | static_words | `python3 tools/dev/check_static_words.py` | **PASS** | 0.73s | 0 | `check_static_words.log` |
| 4 | bad | `python3 tools/dev/check_bad.py` | **FAIL**（5 条红） | ≈6s | 1 | `check_bad.log`、`check_bad_q1.log` |
| 5 | qlmc_test | `python3 tests/qlmc_test.py --qlmc /root/Quelmara/wt-mx/build/qlmc.exe` | **FAIL**（9 条红） | 12m38s | 1 | `qlmc_test.log` |
| 6 | bootstrap | 见 §3.6（q1 → q2 → `cmp`） | **PASS** | ≈9s | 0 | `bootstrap_fixpoint.log` |
| 7 | elf_diff | `python3 tests/elf_diff.py` | **FAIL**（1 条已知红） | 7m46s | 1 | `elf_diff.log` |
| 8 | gfx_test | `python3 tests/gfx_test.py` | **FAIL**（3 PASS / 3 FAIL / 1 SKIP） | ≈5s | 1 | `gfx_test.log` |

> 主表耗时来自分步手跑；`gate_all.py` 自带计时见 §2.1。两者会因 wine 会话
> 冷/热启动、是否并发而不同，以各自日志为准。

18 条失败（check_bad 5 + qlmc_test 9 + elf_diff 1 + gfx 3）的原因**全部可归类**，
没有一条是"本次跑出来的 acb0516 源码回归"：

* **5 条 check_bad + 5 条 qlmc_test = 基线二进制版本差**（v5.54 二进制不认识
  v5.55 源码新增的 5 个检查；换成源码自举的 q1 后 check_bad 全绿，见 §3.4/§4.4）；
* **qlmc_test 的其余失败 = wine 的 `XDG_RUNTIME_DIR` 噪声偶发占 stderr 首行**
  （首次 4 条、全量复跑 1 条；诊断本体在第二行，环境噪声，见 §3.5）；
* **elf_diff 的 1 条 = `s22_f64print`**（已登记的 ELF 后端能力缺口）；
* **gfx 的 3 条 = elf 端建窗失败 + arm64 发射层未实现**（docs 已登记）。

### 2.1 `gate_all.py` 全量复跑（脚本自验）

同一天用一条命令全量复跑（同一编译器、同一工作树）：

```bash
python3 tools/dev/gate_all.py \
    --compiler /root/Quelmara/wt-mx/build/qlmc.exe \
    --workdir /tmp/gate/gate_all --json-out /tmp/gate/gate_all/summary.json
```

| # | 项 | 结果 | 耗时（gate_all 计时） |
|---|---|---|---|
| 1 | docs | PASS | 0.66s |
| 2 | cases | PASS | 1.25s |
| 3 | static_words | PASS | 0.70s |
| 4 | bad | FAIL | 6.51s |
| 5 | qlmc_test | FAIL（PASS=610 FAIL=6） | 16m22s |
| 6 | bootstrap | PASS | 10.82s |
| 7 | elf_diff | FAIL（PASS=243 SKIP=4 FAIL=1） | 7m13s |
| 8 | gfx_test | FAIL（PASS=3 FAIL=3 SKIP=1） | 1m11s |

**汇总：4 PASS / 4 FAIL / 0 SKIP，总耗时 25m06s，exit 1** —— 与主表逐项一致。
唯一波动是 qlmc_test 的 XDG 噪声条数（手跑 9 条 = 5 版本差 + 4 噪声；复跑 6 条
= 5 版本差 + 1 噪声，稳定红项都是 5 条版本差，见 §3.5）。JSON：
`/tmp/gate/gate_all/summary.json`；日志：`/tmp/gate/gate_all/logs/`。

## 3. 逐项：命令 + 真实输出节选

### 3.1 docs — PASS

```text
$ python3 tools/dev/check_docs.py
检查 685 个 Markdown 文件 …
--------------------------------------------------------
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

耗时 1.06s，exit 0。

### 3.2 cases — PASS（带棘轮）

```text
$ python3 tools/dev/check_cases.py --strict --max-gap 108
检查 352 个夹具的注册情况（scope=all）…
  CASES 条目 248 个（真差分 245 / qlmc-only 3）；缺失 0 个
…
FAIL：108 个可执行夹具未进真差分级
…
RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增；--strict 不带 --max-gap 会判红）
```

耗时 1.20s，exit 0。stdout 里的 `FAIL：108 …` 是棘轮**已知缺口**的固定措辞，
由 `--max-gap 108` 放行；不带 `--max-gap` 会判红（这是设计，不是本次新红）。

### 3.3 static_words — PASS

```text
$ python3 tools/dev/check_static_words.py
PASS：std 58 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确（共 128 个可用）
```

耗时 0.73s，exit 0。

### 3.4 bad — FAIL（5 条，全部是基线二进制版本差）

```text
$ python3 tools/dev/check_bad.py
扫描 97 个负向用例（tests/bad/）…
--------------------------------------------------------
FAIL：3 个用例**只有一侧拒绝**，却没在 SINGLE_SIDE_KNOWN 里声明：
  - tests/bad/int_str_cat.qma  | 只有 stage0 拒绝 | 字符串与 int 拼接需 to_str()；指针偏移用 mem_ptr(p, off)
  - tests/bad/int_str_cmp.qma  | 只有 stage0 拒绝 | line 6: 类型不匹配：int 与 str 不能比较（用 <int>.to_str() 或 <str>.to_int
  - tests/bad/parfor_nored.qma  | 只有 stage0 拒绝 | line 18: parfor 的循环体里没有 `+=` 归约变量：没有归约就没有安全的分块语义（循环体可能写任意共享状
      → 只在一侧实现语言级检查 = v5.0 那个 bug 的形状，必须显式记账。
FAIL：2 条 NEGATIVE_BOTH_SIDES 登记已失效（棘轮：修好/改措辞就删条目）：
  - tests/bad/parfor_f64_mixed.qma
  - tests/bad/parfor_f64_red.qma
```

耗时 ≈6s，exit 1。**归因复核**：把 `build/qlmc.exe` 换成 q1（由 acb0516 源码
自举出的编译器，见 §3.6）后，同一条命令：

```text
$ python3 tools/dev/check_bad.py          # build/qlmc.exe = /tmp/gate/q1.exe (md5 b3e6961e…)
PASS：97 个负向用例全部在两侧按预期编不过（其中 31 个两侧正文逐字相同，已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
```

exit 0。这 5 个夹具正是在 `f6b14c3..acb0516` 区间里才加入的（`4548d93` 加
`int_str_*`，`0e662ce` 加 `parfor_*`），v5.54 的基线二进制没有对应检查。
→ **基线口径版本差，不是 acb0516 源码缺陷**。

### 3.5 qlmc_test — FAIL（首次 9 条 = 5 版本差 + 4 wine 噪声；复跑 6 条 = 5 + 1）

```text
$ python3 tests/qlmc_test.py --qlmc /root/Quelmara/wt-mx/build/qlmc.exe
== 使用已构建 qlmc：/root/Quelmara/wt-mx/build/qlmc.exe ==
  [PASS] qlmc.exe 是合法 PE（9851392 字节）
…
PASS=607 FAIL=9
```

耗时 12m38s，exit 1。CASES 共 248 条（与 §3.2 的 `CASES 条目 248 个` 一致），
另有错误路径/诊断/并行确定性等断言段，合计 616 个检查点（607 PASS + 9 FAIL）。
9 条失败分两类：

**(a) 5 条 = 与 §3.4 同一根因（基线二进制 v5.54 vs 源码 v5.55）**：

| 用例 | stage-0（acb0516） | 基线 qlmc（v5.54） |
|---|---|---|
| `parfor_f64_red` | rc=1，说"归约变量必须是 int" | rc=5，`quelmara: vec index out of bounds (fail-fast)` |
| `parfor_f64_mixed` | rc=1，说"归约变量必须是 int" | rc=2，旧消息"多个 += 归约变量…只支持单一归约变量" |
| `parfor_nored` | rc=1，说"没有 `+=` 归约变量" | **rc=0（接受）** |
| `int_str_cmp` | rc=1，说"int 与 str 不能比较…" | **rc=0（接受）** |
| `int_str_cat` | rc=1，说"字符串与 int 拼接需 to_str()…" | **rc=0（接受）** |

单夹具复核（同一份源码）：

```text
$ WINEDEBUG=-all wine /root/Quelmara/wt-mx/build/qlmc.exe build tests/bad/int_str_cmp.qma -o /tmp/gate/x3.exe
[qlmc] tests/bad/int_str_cmp.qma -> /tmp/gate/x3.exe  (6144 字节, 子集 S12) …   # rc=0
$ WINEDEBUG=-all wine /tmp/gate/q1.exe build tests/bad/int_str_cmp.qma -o /tmp/gate/x4.exe
error: line 6: 类型不匹配：int 与 str 不能比较（用 <int>.to_str() 或 <str>.to_int() 显式转换）  # rc=2
```

**(b) 4 条 = wine 噪声占 stderr 首行（环境噪声）**：常量除零 `/ 0`、用户函数
arity（extra / missing）、`substr` UTF-8 边界（cut-start）。这一节
`_diag_body()` 只取 stderr 首行、未做噪声归一化；该次运行里 wine 的
`error: XDG_RUNTIME_DIR …` 正好写在首行，真正的 qlmc 诊断在第二行：

```text
$ WINEDEBUG=-all wine /root/Quelmara/wt-mx/build/qlmc.exe build <src> -o <out>
error: XDG_RUNTIME_DIR is invalid or not set in the environment.   ← wine（首行，偶发）
qlmc: integer division by zero                                     ← qlmc 的真实诊断（第二行）
```

去掉噪声行后逐条复核，4 条正文**逐字正确**（日志
`/tmp/gate/logs/xdg_body_check.log`）：

```text
const_div            qlmc: integer division by zero
arity_extra          qlmc: 函数 f 需要 2 个实参，给了 3 个
arity_missing        qlmc: 函数 f 需要 2 个实参，给了 1 个
substr_cut_start     qlmc: line 2: substr 切在多字节 UTF-8 字符中间（字节 0..1），字符级切片请用 std/utf8
```

该告警是**偶发**的（取决于 wine 会话；上一条复核里没出现，`gfx_elf_q1.log`
里又出现了），所以这 4 条是环境噪声，不是诊断分叉。

**复跑波动（如实记录）**：用 `gate_all.py` 全量复跑一次，qlmc_test 是
`PASS=610 FAIL=6`（16m22s）：稳定的 5 条版本差红项不变，噪声只命中 1 条——
`to_int 边界契约`（两侧 stderr 都多了同一个 XDG 行、正文逐字节相同，因此
与常量 `want_err` 比较失败）。也就是说 qlmc_test 的 PASS/FAIL 总数会被
XDG 噪声左右（首次 607/9、复跑 610/6），**稳定的红项集合 = 5 条版本差**。

### 3.6 bootstrap — PASS（q1 == q2）

```text
$ WINEDEBUG=-all wine /root/Quelmara/wt-mx/build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/gate/q1.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/gate/q1.exe  (1458176 字节, 子集 S12)  编译 4238282 us（进程内）  后端 3244344 us  -j4
$ WINEDEBUG=-all wine /tmp/gate/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/gate/q2.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/gate/q2.exe  (1458176 字节, 子集 S12)  编译 3239470 us（进程内）  后端 2121942 us  -j4
$ cmp /tmp/gate/q1.exe /tmp/gate/q2.exe
（无输出，rc=0）
b3e6961e485966386a8a1f630e014b6f  /tmp/gate/q1.exe
b3e6961e485966386a8a1f630e014b6f  /tmp/gate/q2.exe
```

耗时 ≈9s。判据是 **q1 == q2**（源码比基线二进制新，不要求 q1 的 md5 等于基线
的 md5）。q1/q2 各 1,458,176 B，逐字节相同。

### 3.7 elf_diff — FAIL（仅 `s22_f64print`，已登记已知红）

```text
$ python3 tests/elf_diff.py
[PASS] fib: 逐字节一致（6 字节, rc=0）
…
[SKIP] s12_ffi: 两侧都编不出 ELF（@ffi 只在 Windows PE 后端实现）
…
[FAIL] s22_f64print: 能力分叉（qlmc 编不出）
…
PASS=243 SKIP=4 KNOWN-RED=0 FAIL=1（用例 248/248）
FAIL 用例：s22_f64print
```

耗时 7m46s，exit 1。4 个 SKIP 是 `@ffi` 夹具（`s12_ffi` / `cb_thread` /
`cb_wait` / `cb_timer`）：两侧都编不出 ELF，属预期 SKIP。`s22_f64print` 是脚本
`KNOWN_RED` 表里登记的能力缺口（qlmc ELF 后端没有运行时 strtod，
`docs/07-gaps §4.6b`）。按 CI 口径复跑：

```text
$ python3 tests/elf_diff.py --allow-known-red s22_f64print
[KNOWN-RED] s22_f64print: qlmc ELF 后端没有运行时 strtod：… （登记：07-gaps §4.6b）
PASS=0 SKIP=0 KNOWN-RED=1 FAIL=0（用例 1/248）
```

### 3.8 gfx_test — FAIL（3 PASS / 3 FAIL / 1 SKIP）

```text
$ python3 tests/gfx_test.py
[PASS] [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
[FAIL] [1b] arm64 可编 —— qlmc 拒绝：opcode 53（… opcode 29 …）
[PASS] [2] win 可跑 —— rc=0 client=64x48
[SKIP] [2b] win 无显示设备 → 明确失败 —— rc=0：本机 wine 仍连上了别的会话的 X server…
[FAIL] [3] elf 可跑 —— rc=1
[FAIL] [4] 像素证据（PutImage→GetImage） —— 输出里没有校验和
[PASS] [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
== 汇总：3 PASS / 3 FAIL / 1 SKIP ==
```

耗时 ≈5s，exit 1。elf 侧原始诊断：`gfx: x11 open failed (code=-3 err=0)`（X
server 对 CreateWindow 回 `BadMatch(8)`）。**复核**：用 q1 重编
`tests/gfx/gfx_hello.qma --target elf`，在手动启动的 Xvfb `:91` 下仍是同一个
`code=-3` → 与编译器版本差无关。

## 4. 已知红项清单（逐个核实 + 归类）

### 4.1 环境噪声（不是代码缺陷）

| 项 | 现象 | 核实 |
|---|---|---|
| qlmc_test：常量除零 `/ 0` | wine XDG 告警偶发占 stderr 首行，`_diag_body()` 只取首行 | 去掉该行后 qlmc 正文 = `qlmc: integer division by zero`（`xdg_body_check.log`） |
| qlmc_test：用户函数 arity（extra） | 同上 | 去掉该行后正文 = `qlmc: 函数 f 需要 2 个实参，给了 3 个` |
| qlmc_test：用户函数 arity（missing） | 同上 | 去掉该行后正文 = `qlmc: 函数 f 需要 2 个实参，给了 1 个` |
| qlmc_test：substr UTF-8 cut-start | 同上 | 去掉该行后正文逐字正确（见 §3.5 日志摘录） |
| qlmc_test：to_int 边界契约 | 同上（复跑时命中；两侧 stderr 完全相同，只是都比常量多一行 XDG） | `gate_all` 复跑日志 `/tmp/gate/gate_all/logs/qlmc_test.log` |
| gfx_test [2b] | SKIP：`DISPLAY` 为空时 wine 仍连上别的会话的 X server | docs/13-gfx.md §4.3 已登记"未复现"；本机 `/tmp/.X11-unix` 确有 X99 |

注：wine 的 `error: XDG_RUNTIME_DIR is invalid or not set in the environment.`
只影响 stderr，不影响 rc；`tests/qlm_diag_norm.py` 已在多数差分路径里归一化，
但 qlmc_test 有两处直接比原始 stderr（"运行时诊断一致性"取首行、`to_int`
边界比常量），所以这 5 条检查会随 wine 会话偶发变红。

### 4.2 已知缺陷（有登记、有归属）

| 项 | 现象 | 登记 |
|---|---|---|
| elf_diff `s22_f64print` | qlmc ELF 后端无运行时 strtod，>16 位/次正规/溢出档 f64 字面量编不出 | `docs/07-gaps §4.6b`；`tests/elf_diff.py::KNOWN_RED` |
| gfx_test [3] elf 可跑 | `gfx_elf_open` = `code=-3`：X server 对 CreateWindow 回 `BadMatch(8)`；elf 字节写路径不可信 | `docs/13-gfx.md §3`、§4.4、§4.5 |
| gfx_test [4] 像素证据 | [3] 的后果（没有窗口就没有 GetImage 校验和） | 同上 |

### 4.3 未实现

| 项 | 现象 | 归属 |
|---|---|---|
| gfx_test [1b] arm64 可编 | qlmc 点名 `opcode 53` / `opcode 29` 未实现（`mem_load8`/`mem_store8`/`OP_LOAD`） | A64 发射层另一轨道，`docs/13-gfx.md §3`、`docs/handoff/A64-EMIT-IR-DESIGN.md` |

### 4.4 基线口径版本差（**不是 acb0516 源码缺陷**）

| 项 | 现象 | 证据 |
|---|---|---|
| bad：`int_str_cat` / `int_str_cmp` / `parfor_nored` / `parfor_f64_mixed` / `parfor_f64_red` | v5.54 基线 qlmc 不认识 v5.55 新增检查 | 这 5 个夹具在 `f6b14c3..acb0516` 才加入（`4548d93`、`0e662ce`）；换成 q1（acb0516 自举）后 `check_bad` = PASS 97/97 |
| qlmc_test：上述同样 5 个用例 | 同上（qlmc 接受 / 报旧消息 / 崩溃） | 单夹具复核：`int_str_cmp` 在基线 qlmc 上 rc=0，在 q1 上 rc=2 且诊断一致 |

**口径建议**：合并门禁应以"当前源码自举出的 qlmc"为准（本例是 q1，
md5 `b3e6961e485966386a8a1f630e014b6f`）；`--compiler` 指向固定的历史二进制时，
必须把上表当**已登记版本差**看待，不能当源码回归。本次未用 q1 复跑
`qlmc_test` 全套（时间成本），只做了 `check_bad` 全套与 `int_str_cmp` 单夹具
复核（日志 `/tmp/gate/logs/check_bad_q1.log`、`/tmp/gate/logs/int_str_skew.log`）；
如需 q1 口径的 qlmc_test 数字，复跑：

```bash
python3 tools/dev/gate_all.py --compiler /tmp/gate/q1.exe
```

## 5. 复跑

一条命令跑完全部 8 项（推荐）：

```bash
python3 tools/dev/gate_all.py --compiler /root/Quelmara/wt-mx/build/qlmc.exe
# 机器可读摘要：
python3 tools/dev/gate_all.py --compiler /root/Quelmara/wt-mx/build/qlmc.exe \
    --json --json-out /tmp/gate/summary.json
# 只复跑单项：
python3 tools/dev/gate_all.py --compiler /root/Quelmara/wt-mx/build/qlmc.exe --only qlmc_test
```

`gate_all.py` 的约定：

* 退出码 0 = 没有 FAIL；1 = 有 FAIL；SKIP 单独计数（**SKIP ≠ PASS**）。
* `--compiler` 指定的 PE 会装到 `<worktree>/build/qlmc.exe`（同 md5 不动），
  因为 `check_bad` / `elf_diff` / `gfx_test` 硬编码这个路径；`build/` 已被
  `.gitignore` 忽略，产物不进库。
* 每项日志写 `<workdir>/logs/<id>.log`（默认 `/tmp/gate`）；失败项打印
  stdout / stderr 尾部。`--only` 可按 id 单点复跑，`--list` 列清单。

环境前置与本次踩到的坑：

1. **`build/` 目录必须存在**：`tests/qlmc_test.py` 会写 `build/err_syntax.qma`
   等夹具；干净 worktree 首次没有 `build/` 会直接
   `FileNotFoundError`。`gate_all.py` 会自动 `mkdir`（本次首次手跑就踩到）。
2. `tests/elf_diff.py` 与 `tests/gfx_test.py` 没有 `--compiler` 参数，只认
   `build/qlmc.exe`；用 `gate_all.py` 复跑时不要手工替换该文件。
3. **不要并发跑两套会改 `build/qlmc.exe` 的门禁**：本次为归因曾在中途切换
   二进制，导致一跑 elf_diff 作废（已重跑）。复跑时一次只跑一套。
4. `wine` 的 XDG 告警是环境噪声（rc 不受影响）；Xvfb 存在但 elf X11 建窗仍
   会失败（§4.2 的已知缺陷），不能把 [3]/[4] 当"Xvfb 缺失"记 SKIP。
5. `--target arm64` 的拒绝信息里 `opcode 53/29` 是**点名未实现**，不是崩溃。

## 6. 本次交付 commit

* `54028ee` — `tools/dev/gate_all.py`：一条命令跑全套门禁（`--compiler` /
  `--json` / `--only`），统一 PASS/FAIL/SKIP、耗时、退出码与失败尾部。
* `e281bc2` — `gate_all.py` 失败项同时打印 stdout 尾部（失败正文常在 stdout）。
* `8f87b92` — 子项汇总 `FAIL>0` 时兜底判红（不被工具退出码 0 静默吃掉）。
* 本报告随独立 commit 提交（`git log -- GATE-BASELINE.md` 可查）。
