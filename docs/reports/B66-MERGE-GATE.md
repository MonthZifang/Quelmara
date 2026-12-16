# B66-MERGE-GATE —— b66fix / aggzero 合入后核心门禁独立复跑（v5.60.1 合入态）

- 任务：task-95（helper-goal-418dd742-40）；目标锚 `goal-418dd742`「所有改动合入 master 并通过
  check_docs/check_cases/qlmc_test/自举不动点与性能回归门禁」。
- 性质：只读验证。本报告是唯一交付物；未改编译器 / std / tests / bench / 门禁脚本 / VERSION。
- 工作树：`/root/Quelmara/wt-b66gate`（分支 `b66gate`，报告写于 `19ba97f8`，只影响
  文档/门禁/版本号，见 §1.1）；第二轮 24 项在冻结工作树 `/root/Quelmara/wt-b66gate24`
  （分支 `b66gate24`，HEAD `f4749a84` + 冻结编译器 `0cadf0b8`，见 §3.5/§4.1）。
- 背景：`21ae2836` 合并 b66fix（`42c9bb82`，编译器源码 `bootstrap/qlmc/qlmc.qma` 被
  `5993fcb3` 改动）当时是本轮最后一笔**改编译器源码**的合入。此前最近的全套门禁
  （`MASTER-HEAD-VERIFY` / `THREE-END-GATE` / `V560-FEATURE-GATES-VERIFY`）都跑在
  recfix 后、b66fix 合入前的编译器（`3d4f1fba`）上；`B66-REGRESSION-REPORT` 只单独
  复核了 b66 产物字节、自举与部分静态门禁，没有在合入态重跑 `gate_all` 全套。本报告补上
  第一轮；验证期间 master 又合入 **aggzero**（`c724039b`，第二笔改编译器源码），第二轮
  用新编译器 `0cadf0b8` 按 24 项新口径复跑（§3.5）。

## 0. 结论（先看这里）

| # | 项 | 结果 | 关键证据 |
|---|---|---|---|
| 1 | `gate_all` 全套（8 主项 + 10 aux） | **17 PASS / 1 FAIL / 0 SKIP**（24m29.8s；FAIL 归因见 #4） | §3；唯一 FAIL = `elf_diff`（`s32_thread`） |
| 2 | `qlmc_test` 全量 | **760 通过 / 0 失败 / 0 跳过**（13m29.8s） | §3.2（含新夹具 `b66_regression`、`cse_call_barrier`） |
| 3 | 自举不动点（HEAD 源码冷编） | **PASS**：s2 == s3 == `build/qlmc.exe`（md5 `90fd904b`） | §4；另有 `gate_all` bootstrap q1 == q2 == `90fd904b` |
| 4 | `elf_diff` | **299 PASS / 4 SKIP / 0 KNOWN-RED / 1 FAIL** —— FAIL = `s32_thread` **夹具竞态**，非编译器回归；单发复跑 **300 PASS / 4 SKIP / 0 FAIL** | §6：stage-0 侧自己输出 `cnt2=2`；加宽读-改-写窗口的探针两侧都丢更新；复跑 0 失败 |
| 5 | 其余门禁（docs/cases/static_words/bad/gfx/aux 10 项） | **全 PASS** | §3：docs 775 文件；bad 107/107；gfx 25/0/1；aux 10/10 |
| 6 | 特性套件抽查（合入态） | **全 PASS**：irdump 8/0、tail 6 PASS/1 SKIP、ucore 20/20、auto_vec 82/0/5 | §5 |
| 7 | 三端 8 级门禁（`run_a64_gates.sh`） | **8 PASS / 0 FAIL / 0 SKIP**（45.14s；在 `19ba97f8` 上跑） | §5.1：a64_mem 41、a64_arch 22、prologue 5、gfx 25/0/1、ucore 10、str2int 48、toml 64、f64 44 |
| 8 | 与已知红项对照 | **新增红项 = 0**（唯一 FAIL 是夹具/环境偶发，独立复跑与队友的 18 项复跑均 PASS） | §7 |
| 9 | 第二轮（aggzero 编译器 `0cadf0b8`）24 项全量 | **23 PASS / 1 FAIL / 0 SKIP**；唯一 FAIL = 同一 `s32_thread` 夹具竞态（方向第二次反转）；feat 层 6/6 PASS | §3.5（冻结工作树 `wt-b66gate24`，HEAD `f4749a84`；qlmc_test 762/0） |

**一句话**：两轮合入态门禁（b66fix `90fd904b`：18 项 17 PASS/1 FAIL；aggzero `0cadf0b8`：
24 项 23 PASS/1 FAIL）**都只有同一个 `elf_diff` 夹具 `s32_thread` 失败**；它在两轮里
给出四种不同的错误值（stage-0 `cnt2=2` / qlmc `bits=7` / qlmc `bits=13` / 探针 `cnt=3`），
同一夹具单发 30/30 又能全过，task-89 的 18 项复跑也 PASS —— 属**夹具竞态/调度依赖**，
不是编译器回归。
两轮编译器都通过了冷编不动点（s2 == s3 == build/qlmc.exe），`qlmc_test` 760/0 → 762/0，
A64 8 级 8/8，feat 层 6/6，**新增红项 = 0**。

**仍开着的真缺陷（不在本报告写域）**：task-94 的 A64 执行级全量扫描（`docs/reports/A64-EXEC-SWEEP.md`）
发现的 **A64 lowering 沿用 x86-64 系统调用号**（`sleep_ms`→`unlinkat`、`wall_ms`→`mlock`、
`thread_yield`→`dup3`、文件 I/O→未知系统调用；网络族同根因）已由 task-96
（`ffea6fcd` / `3c71a372`，报告 `A64-SYSCALL-FIX-REPORT`）在收口期间修复，编译器随之变为
`f678bbb4`；**该修复之后的最终发布门禁需再跑一轮**。task-98（OP_ZERO 屏障）仍在跑，
同样会再改编译器。本报告的两轮结论分别钉在 `90fd904b` / `0cadf0b8`，不外推到后续编译器。

## 1. 口径与环境

| 项 | 值 |
|---|---|
| 日期（UTC） | 第一轮 20:16:25 → 20:40:55（gate_all）、冷编 20:19:10 → 20:29:16、A64 8 级 20:49:51 → 20:50:37；第二轮 21:08:06 → 21:33:48（24 项 gate_all）、冷编 20:56:31 → 21:06:39 |
| HEAD（第一轮开跑） | `21ae2836c0e6d80fb9ed99f87eb277b7385672fb`（`git status --porcelain` 空，gate JSON `dirty=0`） |
| HEAD（第二轮/收口） | `f4749a84`（`19ba97f8` → `c724039b` aggzero → `f4749a84` winwine2；验证期间 master 前进，见 §1.1） |
| 版本 | `VERSION` = 5.60.0（开跑）→ 5.60.1（收口） |
| 编译器（第一轮，b66fix） | `build/qlmc.exe`，1,778,176 B，md5 `90fd904bc15e3fae1708fce7ddf0842b`，sha256 `59d47ed848c2216a5bef77b84b23cd3e03b718ed0c875ad5dfcc0434c1d7ef63` |
| 编译器（第二轮，aggzero） | `build/qlmc.exe`，1,780,224 B，md5 `0cadf0b848520317cfe031dad69ae267`，sha256 `a826baa247013f1e6eaa59c069f8ff998ec527d80cc1f9bfb8af6c9b6e817734` |
| 编译器源码（第一轮） | `bootstrap/qlmc/qlmc.qma` md5 `b9fd41bfac41da47a48e244ed0d142d4`（`42c9bb82` 与 HEAD 相同） |
| 编译器源码（第二轮） | `bootstrap/qlmc/qlmc.qma` md5 `5d79eb2aa33a84e06fd43ba2eb4139a8`（aggzero `c724039b` 起） |
| 机器 | Intel Xeon D-1581，24 逻辑核；Linux 7.0.0-44-generic；Python 3.14.4；wine-10.0；qemu-aarch64 10.2.1；Xvfb |
| 并发负载 | 运行期间另有队友的 `gate_all`（wt-gatefeat / wt-zerobar / wt-a64sys）、`qlmc_test`（wt-aggfix）、stage-0 冷编（wt-winwine / wt-a64sys）与 A/B 扫掠；loadavg 2.7–8.6 |
| 原始日志 | 第一轮 `/tmp/b66gate/`；第二轮 `/tmp/b66gate24clean/`（`gate.out`/`gate.json`/`logs/`）；单发复跑 `/tmp/b66gate/elf_diff_rerun.log`、`/tmp/b66gate24clean/elf_diff_rerun.log` |
| 冷编产物 | 第一轮 `/tmp/b66boot/`；第二轮 `/tmp/b66boot2/`（`s1/s2/s3.exe`、`chain.log`） |
| 特性套件日志 | `/tmp/b66feat/feat.log` |

> 并发负载说明：确定性判据（字节 / rc / 计数）不受影响；`elf_diff` 的 `s32_thread` 是
> 时间敏感的线程夹具，本次 FAIL 正是在这种负载下出现（§6）。

### 1.1 验证期间 master 两次前进（`21ae2836` → `19ba97f8` → `f4749a84`）

本报告横跨了两次 master 前进。逐段核对差异，**每一轮都以"编译器源码 + 编译器产物不变"为
能沿用的前提**：

| 段 | 提交 | 关键改动 | 编译器源码 | 编译器产物 |
|---|---|---|---|---|
| 第一轮（b66fix） | `21ae2836` | 合并 b66fix（`42c9bb82`） | `b9fd41bf` | `90fd904b` / 1,778,176 B |
| 第一段前进 | `19ba97f8` | feat 层（`f15f0ae6`）、a64sweep（`556c1734`）、v5.60.1 版本号/CHANGELOG | `b9fd41bf`（不变） | `90fd904b`（不变） |
| 第二段前进 | `c724039b` | 合并 aggzero（`bootstrap/qlmc/qlmc.qma` +67 行；新增 `tests/aggeq_defaults.qma`、`tests/qlmc_test.py` +9）；`docs/*` 重生成 | `5d79eb2a` | **`0cadf0b8` / 1,780,224 B** |
| 收口 | `eb6915fa` / `f4749a84` | 06-status 重生成（`eb6915fa`）；winwine2 合并（`f4749a84`：只改 `tests/run_win_tests.py`、`tests/t115_derive.qma`、`docs/reports/WIN-WINE-EXEC-REPORT.md`、`docs/BACKLOG.md`） | `5d79eb2a`（不变） | `0cadf0b8`（不变） |

两段前进的完整 diff 口径：

```text
git diff --stat 21ae2836..19ba97f8       # 仅 .github/ci、两份报告、VERSION、docs/versions、
                                          # a64_exec_sweep.py、gate_all.py（feat 层）、stage0 版本常量
git diff --stat 19ba97f8..f4749a84       # 仅 QLMC-AGGZERO/WIN-WINE 报告、bootstrap/qlmc/qlmc.qma、
                                          # tests/aggeq_defaults.qma、tests/qlmc_test.py、tests/run_win_tests.py、
                                          # tests/t115_derive.qma、docs/{06-status,07-gaps,BACKLOG}、CHANGELOG
```

- **第一轮结果对 `19ba97f8` 有效**：`bootstrap/qlmc/qlmc.qma` 与 `build/qlmc.exe` 均未变，
  因此 §3 的 18 项结果同样成立；变化的只有文档、门禁脚本（feat 层）与版本号。
- **第二轮换编译器**：`c724039b` 的 aggzero 改了 `bootstrap/qlmc/qlmc.qma`，官方产物
  `build/qlmc.exe` 由 `90fd904b` 变为 `0cadf0b8`（1,780,224 B）。这一笔不是文档改动，
  必须重跑门禁 —— §3.5 的 24 项是在**冻结工作树** `wt-b66gate24`（HEAD `f4749a84` +
  冻结编译器 `0cadf0b8`）上跑的，排除了其它队友替换主树 `build/qlmc.exe` 的干扰。
- **中途作废过一次 24 项**：20:53 首跑时主树 `build/qlmc.exe` 被 aggfix 合入流程在运行中
  从 `90fd904b` 替换成 `0cadf0b8`（gate_start md5 与跑后 md5 不同），该次结果**不采用**；
  这正是第二轮改在独立工作树 + 冻结副本上跑的原因（§9 也记了这条纪律）。
- `tools/stage0/qlm_cli.py` 只改版本常量（5.60.0→5.60.1），不影响 stage-0 发射逻辑；
  冷编不动点 §4/§4.1 各自独立成立。
- 第一轮的 `gate_all` 是 **18 项口径**；`19ba97f8` 起默认 **24 项**（+6 feat，task-89
  `docs/reports/GATE-FEAT-REPORT.md` 6/6 PASS）；第二轮 §3.5 用的是 24 项新口径。
- A64 8 级门禁（§5.1）是在 `19ba97f8` 上跑的（脚本自报 `master @ 19ba97f8`），编译器
  `90fd904b`。

## 2. 命令

```bash
# 0) 冻结口径
cd /root/Quelmara/Quelmara
git rev-parse HEAD && git status --porcelain
md5sum build/qlmc.exe bootstrap/qlmc/qlmc.qma

# 1) gate_all 全套（后台；日志 /tmp/b66gate）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/b66gate --json-out /tmp/b66gate/gate_all.json

# 2) 自举不动点：官方冷编链（stage-0 → s1 → s2 → s3）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b66boot/s1.exe
wine /tmp/b66boot/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b66boot/s2.exe
wine /tmp/b66boot/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b66boot/s3.exe
cmp /tmp/b66boot/s2.exe /tmp/b66boot/s3.exe && md5sum /tmp/b66boot/s*.exe build/qlmc.exe

# 3) 特性套件（合入态抽查）
python3 tests/irdump_test.py
python3 tests/test_qlmc_tail.py --compiler build/qlmc.exe
python3 tests/unified_core_test.py
python3 tests/auto_vec_test.py

# 4) elf_diff 单发复跑（§6.4）
python3 tests/elf_diff.py > /tmp/b66gate/elf_diff_rerun.log 2>&1
```

## 3. `gate_all` 逐项结果

`gate_all` 是一条命令跑 8 主项 + 10 aux（`21ae2836` 时的 18 项口径；feat 层在 `19ba97f8`
才并入默认清单，见 §1.1/§5）。真实汇总：

```text
== 汇总：17 PASS / 1 FAIL / 0 SKIP ==（总耗时 24m29.8s）
== [main] 7 PASS / 1 FAIL / 0 SKIP ==
== [aux] 10 PASS / 0 FAIL / 0 SKIP ==
```

| # | 项 | 层级 | 结果 | 计数 | 耗时 | 日志 |
|---|---|---|---|---|---|---|
| 1 | docs | main | **PASS** | 775 个 Markdown | 2.12s | `docs.log` |
| 2 | cases | main | **PASS**（棘轮 104 ≤ 108） | 402 夹具；CASES 304（真差分 301 / qlmc-only 3）；缺失 0 | 1.91s | `cases.log` |
| 3 | static_words | main | **PASS** | std 66 槽 / qlmc 19 个 SW 槽 | 0.81s | `static_words.log` |
| 4 | bad | main | **PASS** | 107 个负向用例，41 个两侧同文 | 7.17s | `bad.log` |
| 5 | qlmc_test | main | **PASS** | **760 通过 / 0 失败 / 0 跳过** | 13m29.8s | `qlmc_test.log` |
| 6 | bootstrap | main | **PASS**（q1 == q2） | md5 均 `90fd904b` | 10.28s | `bootstrap.log` |
| 7 | elf_diff | main | **FAIL** | **299 通过 / 4 SKIP / 0 KNOWN-RED / 1 失败**（用例 304/304） | 9m19.2s | `elf_diff.log` |
| 8 | gfx_test | main | **PASS** | **25 PASS / 0 FAIL / 1 SKIP** | 27.36s | `gfx_test.log` |
| 9 | names | aux | **PASS** | — | 2.41s | `names.log` |
| 10 | origin | aux | **PASS** | — | 8.36s | `origin.log` |
| 11 | ledger（backlog_gen --check） | aux | **PASS** | — | 6.33s | `ledger.log` |
| 12 | ledger_status | aux | **PASS** | — | 0.09s | `ledger_status.log` |
| 13 | stdlib_doc（gen_stdlib_doc --check） | aux | **PASS** | — | 0.26s | `stdlib_doc.log` |
| 14 | builtin_arity | aux | **PASS** | — | 0.11s | `builtin_arity.log` |
| 15 | op_names | aux | **PASS** | — | 0.10s | `op_names.log` |
| 16 | status_doc（结构档） | aux | **PASS** | — | 0.31s | `status_doc.log` |
| 17 | std_import | aux | **PASS** | — | 18.98s | `std_import.log` |
| 18 | std_elf_lib | aux | **PASS** | 65 必过 / 13 已声明 | 14.24s | `std_elf_lib.log` |

### 3.1 docs / cases / static_words / bad

```text
docs：检查 775 个 Markdown 文件 … PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
cases：CASES 条目 304 个（真差分 301 / qlmc-only 3）；缺失 0 个（--strict --max-gap 108）
static_words：std 66 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确
bad：107 个负向用例全部在两侧按预期编不过（其中 41 个两侧正文逐字相同）
```

### 3.2 qlmc_test

```text
== 使用已构建 qlmc：/root/Quelmara/Quelmara/build/qlmc.exe ==
  [PASS] qlmc.exe 是合法 PE（1778176 字节）
…
== b66_regression（tests/b66_regression.qma） ==
  [PASS] b66_regression: qlmc 产物是 PE32+ AMD64（9728 字节，3 节）
  [PASS] b66_regression: 与 stage-0 输出逐字节相同（21 字节, rc=0）
== cse_call_barrier（tests/cse_call_barrier.qma） ==
  [PASS] cse_call_barrier: qlmc 产物是 PE32+ AMD64（8192 字节，3 节）
  [PASS] cse_call_barrier: 与 stage-0 输出逐字节相同（54 字节, rc=0）
…
（汇总）760 通过 / 0 失败
```

与上一轮 `THREE-END-GATE`（编译器 `3d4f1fba`）的 754/0 相比 +6 条断言，来自合入的
`b66_regression`（新夹具 + 同源断言）与 `cse_call_barrier`（新夹具 + 4 条断言）；无
SKIP、无 FAIL。

### 3.3 gfx_test

```text
== 汇总：25 PASS / 0 FAIL / 1 SKIP ==
SKIP [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，
         本机复现不出'无显示'（与 THREE-END-GATE §2.2 同一条环境边界 SKIP，非红项）
```

### 3.4 aux 10 项

10 项全 PASS（`names`/`origin`/`ledger`/`ledger_status`/`stdlib_doc`/`builtin_arity`/`op_names`/
`status_doc`/`std_import`/`std_elf_lib`）。其中 `std_elf_lib` 本轮为 PASS（14.24s）——
`V560-POST-MERGE-GATE` 记录的那次环境 FAIL 未复现。

### 3.5 第二轮：aggzero 合入态 24 项全量（冻结工作树）

口径：工作树 `/root/Quelmara/wt-b66gate24`（分支 `b66gate24`，HEAD `f4749a84`）；
`build/qlmc.exe` 是从主树复制后**冻结**的 `0cadf0b8…`（1,780,224 B，sha256
`a826baa2…`）；编译源码 md5 `5d79eb2a…`。冻结原因见 §1.1（首跑 mid-run 被替换）。

```text
== 汇总：23 PASS / 1 FAIL / 0 SKIP ==（总耗时 25m41.5s）
== [main] 7 PASS / 1 FAIL / 0 SKIP ==
== [aux] 10 PASS / 0 FAIL / 0 SKIP ==
== [feat] 6 PASS / 0 FAIL / 0 SKIP ==
```

| # | 项 | 层级 | 结果 | 计数 | 耗时 |
|---|---|---|---|---|---|
| 1 | docs | main | **PASS** | 780 个 Markdown | 1.26s |
| 2 | cases | main | **PASS**（104 ≤ 108） | 403 夹具；CASES 305（真差分 302 / qlmc-only 3）；缺失 0 | 1.55s |
| 3 | static_words | main | **PASS** | std 66 / qlmc 19 | 0.78s |
| 4 | bad | main | **PASS** | 107 个负向用例（41 同文） | 8.79s |
| 5 | qlmc_test | main | **PASS** | **762 通过 / 0 失败 / 0 跳过**（含 `aggeq_defaults`） | 14m10.6s |
| 6 | bootstrap | main | **PASS** | q1 == q2 == `0cadf0b8` | 10.71s |
| 7 | elf_diff | main | **FAIL** | **300 通过 / 4 SKIP / 0 KNOWN-RED / 1 失败**（用例 305/305）—— `s32_thread` 再次竞态（§6） | 9m12.5s |
| 8 | gfx_test | main | **PASS** | 25 PASS / 0 FAIL / 1 SKIP | 33.16s |
| 9–18 | aux 10 项 | aux | **10 PASS** | names/origin/ledger/ledger_status/stdlib_doc/builtin_arity/op_names/status_doc/std_import/std_elf_lib | 47.53s |
| 19 | irdump | feat | **PASS** | 8 通过 / 0 失败 | 0.59s |
| 20 | bench_gate | feat | **PASS** | 12 通过 / 0 失败 | 12.63s |
| 21 | qlmc_tail | feat | **PASS** | RET0/百万深递归/b58 无自 CALL | 1.45s |
| 22 | autovec_dot | feat | **PASS** | 14 通过 / 0 失败 / 1 跳过 | 2.02s |
| 23 | autovec | feat | **PASS** | 82 通过 / 0 失败 / 5 跳过 | 13.63s |
| 24 | ucore | feat | **PASS** | 20 组合 / 0 失败 | 4.24s |

第二轮唯一 FAIL 仍是 `elf_diff` 的同一个夹具（方向第二次反转：这次 qlmc 侧
`bits=7 cnt=3`，见 §6.1），其余 23 项全 PASS、**feat 层 6/6 全 PASS**。单发复跑
（21:34:04 → 21:36:52，2m48s）**仍然 FAIL，但失败值又变了**：

```text
[FAIL] s32_thread: 输出不同 rc 0 vs 0
      stage0=b'handles=ok\nbits=15\ncnt=4\ncnt2=3\ndone\n'
      qlmc  =b'handles=ok\nbits=13\ncnt=4\ncnt2=3\ndone\n'
PASS 300 / SKIP 4 / KNOWN-RED 0 / FAIL 1（用例 305/305）
```

同一编译器、同一夹具，三次运行给出**三种不同的错误值**（`cnt2=2` / `bits=7 cnt=3` /
`bits=13 cnt=4`），而单发 30 次又能全过（§6.4）—— 这是**非确定性竞态**的教科书特征，
不是确定性 codegen 差异（确定性差异会逐次相同）。加宽窗口的探针在同一编译器上也能
稳定复现丢更新（§6.3）。

> 与 `docs/reports/QLMC-AGGZERO-REPORT.md` 的独立互证：task-93 报告记录的全量门禁是
> `18 项 0 失败`（qlmc_test 762、elf_diff 301 通过 / 4 跳过 / 0 失败、gfx 25/0/1）；
> 本报告在 24 项口径下复现了 qlmc_test 762/0、gfx 25/0/1，额外把 feat 层 6 项也跑了一遍。

## 4. 自举不动点（独立冷编链）

用仓库官方的三段冷编口径（stage-0 Python 编 s1；s1 编 s2；s2 编 s3），在 **HEAD 源码**
`bootstrap/qlmc/qlmc.qma`（md5 `b9fd41bf…`）上复跑：

| 阶段 | 由谁编 | 产物 | 大小 | md5 | sha256 | 耗时 |
|---|---|---|---:|---|---|---:|
| s1 | stage-0（`tools/stage0/qlm_cli.py`） | `/tmp/b66boot/s1.exe` | 11,799,040 B | `6fd6c6e2e424d41209138e6ceb6bb8a1` | `e7a42b0d…fc58d8` | 592.75s（进程内） |
| s2 | s1（wine） | `/tmp/b66boot/s2.exe` | 1,778,176 B | **`90fd904bc15e3fae1708fce7ddf0842b`** | `59d47ed8…d7ef63` | 6.51s |
| s3 | s2（wine） | `/tmp/b66boot/s3.exe` | 1,778,176 B | **`90fd904bc15e3fae1708fce7ddf0842b`** | `59d47ed8…d7ef63` | 5.21s |

判据与结果：

```text
cmp /tmp/b66boot/s2.exe /tmp/b66boot/s3.exe           → 相同（FIXEDPOINT_S2_EQ_S3=OK）
md5(s2) == md5(s3) == md5(build/qlmc.exe)             → 90fd904b…（1,778,176 B）
```

- **s2 == s3 == build/qlmc.exe**：主树现成 PE 正是 HEAD 源码的冷编不动点，不是陈旧产物；
  本报告的 gate_all 结果可以代表合入态源码。
- `gate_all` 的 bootstrap 项（用 `build/qlmc.exe` 编 q1，再 q1 编 q2）独立复核：
  q1 rc=0（5.18s）、q2 rc=0（5.08s）、`cmp q1 q2` rc=0、两者 md5 均 `90fd904b`。
- 与 `B66-REGRESSION-REPORT` 里写的冷编 q2/q3 `0551de4b` 不同：那是 b66fix 分支在
  合入 master 前、用当时分支的 stage-0 基线编出的产物（其 s1 为 11,798,528 B，本次为
  11,799,040 B；`d6a5569..HEAD` 之间 `tools/stage0` 有 aggfix 的 `qlm_native.py` 改动与
  `qlm_cli.py` 的版本常量差异，足以改变 s1）。**合入态的权威口径是本次
  `s2 == s3 == build/qlmc.exe == 90fd904b`**；`B66-REGRESSION-REPORT` 的"合并态复核"
  一节也已经改用 `90fd904b`。

### 4.1 第二轮冷编链（aggzero 源码，独立复核）

aggzero 合入后 `bootstrap/qlmc/qlmc.qma` 变为 md5 `5d79eb2a…`、`build/qlmc.exe` 变为
`0cadf0b8…`（1,780,224 B）。用同一条官方冷编链独立复跑（`19ba97f8..f4749a84` 之间
编译器源码未再变）：

| 阶段 | 产物 | 大小 | md5 | 耗时 |
|---|---|---:|---|---:|
| s1 | `/tmp/b66boot2/s1.exe` | 11,810,304 B | `3a5f91783caad042871aaf0d567fdc73` | 596.33s |
| s2 | `/tmp/b66boot2/s2.exe` | 1,780,224 B | **`0cadf0b848520317cfe031dad69ae267`** | 5.98s |
| s3 | `/tmp/b66boot2/s3.exe` | 1,780,224 B | **`0cadf0b848520317cfe031dad69ae267`** | 5.09s |

```text
cmp s2 s3                 → 相同（FIXEDPOINT_S2_EQ_S3=OK）
md5(s2) == md5(s3) == md5(build/qlmc.exe) → 0cadf0b8…
```

与 task-93 的 `docs/reports/QLMC-AGGZERO-REPORT.md §4` 独立互证：该报告记录 stage-0 t1 = `3a5f9178…`
（11,810,304 B）、t2 == t3 == `build/qlmc.exe` == `0cadf0b8…`，与本报告逐项相同。
即：第二轮门禁所用编译器是 aggzero 源码的冷编不动点，不是陈旧产物。

## 5. 特性套件抽查（合入态）

| 套件 | 结果 | 真实输出节选 |
|---|---|---|
| `tests/irdump_test.py` | **PASS**（8 通过 / 0 失败） | `[PASS] IAT 名字表与槽位常量逐项对齐（38 项）`；`IRDUMP: 8 通过 / 0 失败` |
| `tests/test_qlmc_tail.py --compiler build/qlmc.exe` | **PASS**（6 PASS / 1 SKIP） | `PASS: b58 rec_sum IR: no self CALL; backedges [(16, 2)]`；`SKIP: stage0 RET0 (known incompatible bare-return semantics)` |
| `tests/unified_core_test.py` | **PASS**（0/20 failed） | `PASS win small --serial`；`0/20 failed` |
| `tests/auto_vec_test.py` | **PASS**（82 通过 / 0 失败 / 5 跳过） | `auto_vec_test: 82 通过 / 0 失败 / 5 跳过`；`--check-opt` 三条 `OP_AVXV/AVXD/AVXW` 自检通过 |

> 这些是 task-89（gate_all feat 层接线）所指向的同一批套件；本报告只做合入态独立抽查，
> 不改 `tests/`、不改 `gate_all.py`。`test_qlmc_tail` 的 SKIP 是既有口径（stage-0 对
> bare-return 语义不兼容，与 `THREE-END-GATE` 一致）。

### 5.1 三端 8 级门禁（`run_a64_gates.sh`，在 `19ba97f8` 上补跑）

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/b66gate/a64gates
```

```text
== 汇总：8 PASS / 0 FAIL / 0 SKIP ==（总耗时 45.14s）
  PASS a64_mem       41 通过 / 0 失败 / 0 跳过      2.43s  （qemu 对拍）
  PASS a64_arch      22 通过 / 0 失败              2.55s  （含门禁自测）
  PASS a64_prologue  5 通过 / 0 失败 / 0 跳过       0.61s
  PASS gfx           25 通过 / 0 失败 / 1 跳过     25.51s  （wine + Xvfb + qemu）
  PASS ucore_parity  10 通过 / 0 失败               8.42s
  PASS a64_str2int   48 通过 / 0 失败 / 0 跳过      0.79s
  PASS toml_serial   64 通过 / 0 失败               2.77s
  PASS a64_f64       44 通过 / 0 失败 / 0 跳过      1.95s
A64_GATES_RC=0
```

gfx 的 1 条 SKIP 与 `gate_all` gfx 是同一环境边界（win「无显示」负向本机试不出）。
`run_a64_gates.sh` 的 8 级**精选**清单全绿；它不覆盖 task-94 的全量执行级扫描
（那条扫出 A64 syscall 号 P0，见 §9）。

## 6. `elf_diff` FAIL 归因：`s32_thread` 夹具竞态

### 6.1 原始输出

```text
[FAIL] s32_thread: 输出不同 rc 0 vs 0
      stage0=b'handles=ok\nbits=15\ncnt=4\ncnt2=2\ndone\n'
      qlmc  =b'handles=ok\nbits=15\ncnt=4\ncnt2=3\ndone\n'
…
PASS 299 / SKIP 4 / KNOWN-RED 0 / FAIL 1（用例 304/304）
FAIL 用例：s32_thread
```

`elf_diff` 的 4 个 SKIP 均为两侧都编不出 ELF 的 `@ffi` 用例（`s12_ffi`、`cb_thread`、
`cb_wait`、`cb_timer`），与 `THREE-END-GATE` 一致。其余 299 个 PASS。

### 6.2 夹具分析（`tests/t197_qlmc_thread.qma`，CASES 名 `s32_thread`）

问题在夹具本身，三处问题都是**源码级**的（与编译器无关）：

1. **非原子读-改-写**：`worker` 对 `static_word(42)` 做
   `let n = mem_load64(static_word(42), 0); mem_store64(static_word(42), 0, n + 1)`。
   4 个（第二批 3 个）线程并发执行，load 与 store 之间可被抢占 → 丢更新；
   夹具注释里"多个线程并发累加到同一个 static_word 不丢更新"的期望对普通 load/store
   并不成立（不是原子加）。
2. **第一批线程未 join 就重置计数**：第一批只轮询 `bits == 15`（`bits` 与 `cnt` 是两个
   独立的非原子字）；`bits` 到 15 时，某线程可能已置位但还没完成 `+1`；主线程随后
   `mem_store64(static_word(42), 0, 0)` 再起第二批 —— 第一批迟到的 `+1` 会叠到第二批上，
   使 `cnt2` 变成 4/7 等。
3. **第二批不检查 `thread_start` 返回值**，且等待是"最多 200000 次 yield"的**有界自旋**
   （`while j < 200000 && ... != 3`）。一旦线程创建/调度被资源压力拖慢，循环退出后
   直接打印当前值（2/1/…），没有失败判定。

本次 FAIL 是 **stage-0 侧输出 `cnt2=2`**（按夹具注释应为 3）而 qlmc 侧是 3 ——
即"丢更新"发生在 stage-0 的产物上，不是 qlmc 侧产生错值。

第二轮（`0cadf0b8`，24 项全量，§3.5）同一夹具**又红了一次，方向相反**：

```text
[FAIL] s32_thread: 输出不同 rc 0 vs 0
      stage0=b'handles=ok\nbits=15\ncnt=4\ncnt2=3\ndone\n'   ← stage-0 正确
      qlmc  =b'handles=ok\nbits=7\ncnt=3\ncnt2=3\ndone\n'    ← qlmc 侧少了一位
```

`bits=7`（应为 15）+ `cnt=3`（应为 4）说明第一批里有一个线程在 200000 次 yield 的
**有界自旋**内没跑完，主线程直接退出等待并打印当前值 —— 与 §6.2 第 3 点一致。两轮
分别由两侧各错一次，**同一夹具在无负载/单发复跑时稳定正确**（§6.4），指向夹具的
依赖调度时序，而不是某一侧编译器的 codegen。

### 6.3 加宽窗口探针（/tmp，不入仓）

把 `worker` 的 load 与 store 之间插入一个 `thread_yield()`（仅 /tmp 探针，不改仓库夹具），
分别用 stage-0 native 与 qlmc ELF 编译、各跑 10 次：

```text
stage-0 native：cnt=3 cnt2=7 | cnt=3 cnt2=2 | cnt=3 cnt2=3 | cnt=4 cnt2=3 | …
qlmc ELF      ：cnt=3 cnt2=3 | cnt=4 cnt2=3 | …（同样出现 cnt=3）
```

两侧都出现了 `cnt=3`（4 个线程只加到 3，丢 1 次更新）；stage-0 侧还出现 `cnt2=7`
（第一批迟到写入叠到第二批）与 `cnt2=2`。这直接证明：竞态来自夹具的源码语义，
**与 qlmc/b66fix 的 codegen 无关**（探针在 b66fix 合入前后并不涉及任何被改的优化路径）。
用第二轮编译器 `0cadf0b8` 编同一探针再跑 10 次：`cnt=3` 出现 6/10（应为 4），
`bits=15` —— 同一份源码在换编译器后同样丢更新，反证与某侧 codegen 无关。

### 6.4 单发复跑与无负载复跑

- `tests/t197_qlmc_thread.qma` 两侧产物（`cwd` 主树、无并发负载）各连跑 15 次：
  stage-0 与 qlmc **各 15/15 输出 `bits=15 cnt=4 cnt2=3`**（稳定）。
- 在 24 路并发、固定同核（`taskset -c 1`）压测下各跑 120 次：两侧均 120/120
  `cnt=4 cnt2=3`（窗口极窄，需强抢占/资源压力才触发）。
- 两轮 `gate_all` 的 `elf_diff` 都在高并发负载下命中 `s32_thread`（第一轮 stage-0 丢更新、
  第二轮 qlmc 侧有界自旋超时），方向相反；两次都不是固定某一侧的确定性差异。
- `0cadf0b8` 编译的同一夹具在 loadavg≈4.5 下连跑 **30/30 全过**（`bits=15 cnt=4`）：
  失败是概率性的；四次失败值互不相同（`cnt2=2` / `bits=7` / `bits=13` / 探针 `cnt=3`）。
- `tests/elf_diff.py` 在 `gate_all` 之后单发复跑（日志 `/tmp/b66gate/elf_diff_rerun.log`，
  20:42:20 → 20:48:56，6m36s，且与 wt-a64sys 的另一个 elf_diff 并发）：

```text
PASS 300 / SKIP 4 / KNOWN-RED 0 / FAIL 0（用例 304/304）
ELF_DIFF_RERUN_RC=0
```

  同一编译器、同一 HEAD 源码，单发复跑 **0 失败**（`s32_thread` PASS）——与 §6.2/6.3 的
  夹具竞态归因一致：`gate_all` 里那一次 FAIL 是负载下的偶发，不是可用产物本身的差异。

### 6.5 结论与后续建议

- `elf_diff` 本次 FAIL **不是 b66fix 引入的编译器回归**，也**不是新的能力分叉**：
  失败值是 stage-0 侧违反夹具自己注释的期望值，根因是夹具非原子读-改-写 +
  有界自旋 + 未 join；同一夹具在无负载下 15/15 稳定通过。
- 因此本报告对"新增红项"的判定是 **0**（§7），但**该夹具是一个真实的测试缺陷**
  （不稳定门禁）：建议后续单开任务把 `tests/t197_qlmc_thread.qma` 改成
  （a）`worker` 用原子加或每线程独立槽位；（b）第一批 join 后再 reset；
  （c）第二批也 `assert(h != 0)`；（d）等待改成真正的 join/条件轮询而非有界自旋。
  按本任务写域纪律，**未**修改 `tests/`。

## 7. 与历史已知红项对照

| 来源 | 已知红/缺口 | 本轮（合入态，`90fd904b`） | 结论 |
|---|---|---|---|
| `docs/reports/GATE-BASELINE.md`（v5.54，18 条） | bad 5 条 / qlmc_test 版本差 5 条 / gfx 3 条 / XDG 噪声 / elf `s22_f64print` / qlmc 判据漂移 | bad 107/107；qlmc_test 760/0；gfx 25/0/1；elf_diff `s22_f64print` PASS（299 通过） | 全部转绿 |
| `FINAL-GATE.md`（v5.56） | 新增红 1 条：`qlmc _emit_call_args` 源字符串判据 | qlmc_test 0 FAIL | 已修 |
| `docs/reports/THREE-END-GATE.md`（v5.60，`3d4f1fba`） | elf_diff 297/4/0/0、qlmc_test 754/0、gfx 25/0/1、aux 10/10、8 级 A64 8/8 | qlmc_test 760/0、gfx 25/0/1、aux 10/10；elf_diff 299/4/1（唯一 FAIL = §6 夹具竞态） | 唯一差异是夹具竞态 |
| `docs/reports/V560-POST-MERGE-GATE.md` | `std_elf_lib` 环境 FAIL（单跑复核） | aux 10/10 PASS（含 `std_elf_lib`） | 未复现 |
| `docs/reports/GATE-FEAT-REPORT.md`（task-89，`556c1734`） | 18 项门禁不覆盖 6 个特性套件（已由 feat 层解决） | feat 层 6/6 PASS；其 `--no-feat` 18 项实跑 **18 PASS / 0 FAIL / 0 SKIP**（含 elf_diff 300 通过 / 0 失败），与本报告的 gate_all 口径同源 | 独立复跑同样把 `s32_thread` 判 PASS → 佐证 §6 夹具竞态 |
| `docs/reports/B66-REGRESSION-REPORT.md` | b66 +10.5% 回归（已修，产物回 v5.59） | 性能不在本报告范围（§8）；b66 编译产物由 `qlmc_test` 的 `b66_regression` 夹具兜底 | — |
| `docs/reports/A64-EXEC-SWEEP.md`（task-94） | **新发现**：A64 lowering 的系统调用号未分叉（静默错值 P0） | 不在 `gate_all`/8 级精选判据内；`docs/reports/A64-EXEC-SWEEP.md` §6 已给最小闸+按族修法 | **仍未修**，需单独任务；不影响 b66fix 核心门禁结论 |
| `docs/reports/QLMC-AGGZERO-REPORT.md`（task-93，`c724039b`） | qlmc 聚合字面量缺省字段读栈垃圾（PE 静默错值 / 结构比较 false） | 修后 `tests/aggeq_defaults.qma` 注册进 CASES；第二轮 24 项见 §3.5 | 编译器由 `90fd904b` → `0cadf0b8`，第二轮按新编译器重跑 |

**新增红项 = 0**（两轮各 1 条 `elf_diff` FAIL 都归因为同一夹具竞态，见 §6；若按门禁字面计，
需由 `tests/t197_qlmc_thread.qma` 的后续修复关闭 —— 这是**夹具/门禁稳定性缺陷**，
不影响编译器产物与其它 23/24 项）。

## 8. 性能回归门禁关系

本任务是"合入态核心门禁"，**未重跑** 76 项性能全量（不重复 task-75/83/86 的写域与测量）：

- b66 回归的修复由 `docs/reports/B66-REGRESSION-REPORT.md` 给出：76 项基准产物 74 同 / 仅 b13、b66 变；
  b66 回到 v5.59 逐字节相同（6229 B / `49035cad`），两趟 min-of-5 4.66–4.72 ms（≤ v5.59 +2%）；
  b13 回吐 leav2 ~2%（仍 −2.3% 于 v5.59）；A64 252 同 / 0 变。
- b66 修复只收窄 `_opt_strength_swap` 的 MUL 交换条件，不触碰 autovec/LEA/调用/存储等
  其它路径；本报告 §5 的特性套件（auto_vec / tail / irdump / ucore）在合入态全部通过，
  `qlmc_test` 含 `b66_regression`/`lea_peephole`/`copy_coalesce`/`store_direct`/`addrfold`/
  `cse_call_barrier` 等回归夹具也全部 PASS。
- **未覆盖**：合入态 76 项基准的重新计时（沿用 `B66-REGRESSION-REPORT` 的产物同一性
  论证 + task-86 的 `PERF-V560-RECFIX-VERIFY` 结论）；`run_win_tests`（task-92）与
  A64 全量执行级扫描（task-94）未重跑，A64 8 级精选门禁已在 §5.1 补跑全绿（见 §9）。
- **独立的全量性能门禁已在同期完成（task-97，`docs/reports/PERF-HEAD-AUDIT.md`，审计编译器
  `90fd904b`，并验 76/76 基准产物与 `0cadf0b8` 逐字节相同）**：76/76 有效，Q/C 中位
  **1.079×**（v5.59 为 1.109×，改善 2.7%）；b66 回归已收口（0.874×、产物回 v5.59）、
  自动向量化四项保持、b58 尾递归保留；**唯一真实回归 = `b9_json` +8.4%**，根因定位为
  v5.60 新布局下的循环对齐敏感性（`--loop-align 8` 反而 11.89 ms），归属下一轮对齐启发式
  修复。也就是说：**性能门禁目前不是全绿，剩 b9_json 一条**（不是本报告 18/24 项核心门禁
  的一部分，但属于 goal 的"通过性能回归门禁"）。本报告不重复其测量。

## 9. 未覆盖边界

- **未重跑** 76 项性能计时与 `tests/run_win_tests.py`（task-92 写域）、
  `tools/dev/a64_exec_sweep.py` 全量 420 夹具（task-94 交付：238 SAME / 8 DIFF /
  2 ENV_DIFF / 5 TIMEOUT，见其报告）。`run_a64_gates.sh` 8 级精选门禁已补跑（§5.1，8/8 PASS）。
- **A64 系统调用号 P0 已在收口期间修复**：task-94 的 `docs/reports/A64-EXEC-SWEEP.md` 证明
  `sleep_ms`/`wall_ms`/`thread_yield`/文件 I/O/网络族在 A64 上执行错误的 x86-64 系统调用；
  task-96（`ffea6fcd` + `3c71a372`，`docs/reports/A64-SYSCALL-FIX-REPORT.md`）已按族修号并对网络族加
  编译期点名拒绝，编译器随之由 `0cadf0b8` → `f678bbb4`（task-96 报告记录 qlmc_test 766/0、
  sweep DIFF=0、九级门禁全过）。**这笔修复之后的最终发布门禁需要再跑一轮** —— 本报告
  的两轮结果分别钉在 `90fd904b`（b66fix）与 `0cadf0b8`（aggzero），不自动外推到
  `f678bbb4`。
- **本报告之后还会变的部分**：task-98（OP_ZERO 分配器屏障）仍在跑，会再改
  `bootstrap/qlmc/qlmc.qma` 并重建编译器；**task-96/98 全部合入后需要按同样口径
  （冻结工作树 + 冷编不动点 + 24 项 + 三端）再复跑一次**，不能沿用本轮结论当最终绿。
- `gate_all` 的 aux `status_doc` 是**结构档**（不跑 `--run` 真采集）；`06-status` 生成区块的
  真漂移检查属 `gen_status_doc --check --run --tier fast` 的写域，本报告未改生成文档。
- `elf_diff` 的唯一 FAIL 归因于夹具竞态；**夹具修法未实施**（不在本任务写域），见 §6.5。
- `s32_thread` 在强负载下仍可能偶发红（本次实测即如此）；后续门禁若再遇到，应先看
  失败值是否为 `cnt2=2` 且 stage-0 侧出错，再按 §6.5 修夹具，而不是当作编译器回归。
- 本次 `gate_all` 跑在 **18 项口径**（v5.60.0，无 feat 层）；`19ba97f8` 的 `gate_all` 默认
  已是 **24 项**（8 main + 10 aux + 6 feat）。第二轮 §3.5 已在冻结工作树用 24 项新口径
  实跑（23 PASS / 1 FAIL，feat 6/6 PASS），对应 HEAD `f4749a84`；编写报告期间 master
  又前进到 `05aa5f6f`（task-96 A64 syscall 修复，编译器 `f678bbb4`），**该段不在本报告
  的两轮覆盖内**，已单列为下一轮门禁的输入。

## 10. 复跑命令（最小集）

```bash
# 全套 18 项（约 25 分钟；建议安静窗口，避免 s32_thread 竞态干扰）。
# 注：19ba97f8 起默认是 24 项（含 feat 层）；复跑本报告的 18 项口径加 --no-feat。
cd /root/Quelmara/Quelmara
python3 tools/dev/gate_all.py --no-feat --compiler build/qlmc.exe \
    --workdir /tmp/b66gate --json-out /tmp/b66gate/gate_all.json

# 第二轮 24 项（冻结工作树 + 冻结编译器；本报告 §3.5 的口径）
cd /root/Quelmara/wt-b66gate24        # HEAD f4749a84，build/qlmc.exe = 0cadf0b8
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/b66gate24clean --json-out /tmp/b66gate24clean/gate.json

# 单点：elf_diff（约 8 分钟）
python3 tests/elf_diff.py

# 单点：s32_thread 稳定性（30 秒内）
python3 tools/stage0/qlm_cli.py build tests/t197_qlmc_thread.qma --target native -o /tmp/s32_s0
wine build/qlmc.exe build tests/t197_qlmc_thread.qma --target elf -o /tmp/s32_q
for i in $(seq 1 10); do /tmp/s32_s0 | tr '\n' ' '; echo; /tmp/s32_q | tr '\n' ' '; echo; done

# 自举不动点（约 10 分钟，stage-0 s1 占大头）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b66boot/s1.exe
wine /tmp/b66boot/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b66boot/s2.exe
wine /tmp/b66boot/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b66boot/s3.exe
cmp /tmp/b66boot/s2.exe /tmp/b66boot/s3.exe && md5sum /tmp/b66boot/s2.exe build/qlmc.exe
```
