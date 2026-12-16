# THREE-END-MERGE-VERIFY —— 合入态三端完整测试（master `aef4bcb6` / 编译器 `0a3e920a`）

- 任务：task-113（helper-goal-418dd742-58）；目标锚 `goal-418dd742`「所有改动合入 master」
  +「在三端进行完整的测试」。
- 性质：**只读测量 + 一份报告**。不改编译器 / `std/` / `tests/` / `bench/` / `VERSION` / 门禁脚本；
  独立 worktree `/root/Quelmara/wt-3endverify`（分支 `3endverify`，基于 master HEAD）。
- 为什么需要这份报告：`tools/dev/gate_all.py` 的 24 项**不含三端重项**
  （`run_a64_gates.sh` 九级、`tests/run_win_tests.py`、`a64_exec_sweep.py`）。最近几笔改编译器的
  合入（scope / zerobar / printclob / b9align / a64bss / eprint）之后，三端重项**没有任何合入态证据**；
  上一次钉在 task-102（master `158e1987` / 编译器 `f678bbb4`）与 task-110（`976441be`，eprint 之前）。

## 0. 结论（先看这里）

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 冻结对象 | master `aef4bcb6`；编译器 `0a3e920a`（1,785,344 B）；worktree 干净 | §1 |
| 2 | **A64 九级门禁**（`run_a64_gates.sh`） | **9 PASS / 0 FAIL / 0 SKIP**（96.92 s） | §2 |
| 3 | `a64_bss_align`（master 脚本未接线的第 10 级） | **36 PASS / 0 FAIL / 0 SKIP**（单跑） | §3 |
| 4 | **A64 执行级全量扫描**（429 夹具） | **DIFF=0 / TIMEOUT=0 / EXEC_ERR=0 / NONDET=0**；SAME 247、ENV_DIFF 2、A64_REJECT 98、SKIP_BOTH 81、SKIP_TIMEOUT 1 | §4 |
| 5 | **win 套件（Linux+wine，含两条重步骤）** | **337 通过 / 0 失败 / 17 跳过**（rc=0；与 task-92 的 332/0/20 逐段对账：+5 PASS / −3 SKIP 全部由"两条重步骤真跑"解释） | §5 |
| 6 | A64 产物红线（≥100 夹具 A/B） | 410 夹具中 245 两侧都能编 A64：**243 same / 2 changed / 0 missing**；changed 恰为 `tests/a64_bss_align.qma` + `tests/eprint_types.qma` | §6.1 |
| 7 | x86-64 76 项 bench 产物承接 | **0/76 changed（65f4791c→HEAD）**，性能结论按 task-112 口径承接（本报告不重复计时） | §6.2 |
| 8 | x86-64 功能门禁（并行 agent 的 24 项 gate_all） | **24 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 10 / feat 6；含 qlmc_test 777/0/0、elf_diff、bootstrap） | §7 |

**一句话**：在 master `aef4bcb6` / 编译器 `0a3e920a` 上，三端各有独立真实证据 ——
x86-64 = 并行 agent 的 `gate_all` 24/24（含 `qlmc_test` 777/0/0、`elf_diff`、自举不动点）；
win = `run_win_tests.py` **337 PASS / 0 FAIL / 17 SKIP**（含两条重步骤，比 task-92 的标准表多 5 条断言）；
arm64 = `run_a64_gates.sh` 九级 **9/9 PASS** + 执行级全量扫描 **429 夹具 0 分叉** + `a64_bss_align` 36/36。
A64 产物红线只有 2/245 预期变化（a64bss、eprint 两条夹具），其余逐字节不变。

## 1. 冻结对象与环境

| 项 | 值 |
|---|---|
| 仓库根 | `/root/Quelmara/wt-3endverify`（独立 worktree，分支 `3endverify`） |
| HEAD | `aef4bcb69ca88648e07cedafb3acf36d625c529a`（master：eprint 合入 + 生成台账刷新） |
| 编译器 | 复制自主树 `build/qlmc.exe`：md5 `0a3e920a264520083c174bac3a8f9b7f`、sha256 `1c759a5c4f9b0c3dac2b0be532527eddbcb2e1c2176421c1268a5ee546d7e866`、1,785,344 B |
| 编译器与源码关系 | 与 `aef4bcb6` 提交说明「最终编译器 0a3e920a」一致；主树 `build/qlmc.exe` 构建于 03:30（eprint 合入之后） |
| 工作树状态 | 开跑时 `git status --porcelain` 为空（`build/` 被 gitignore，编译器不入库） |
| 宿主 | Linux 7.0.0-44-generic x86_64，24 逻辑核 |
| wine / qemu / Xvfb | `wine-10.0 (Ubuntu 10.0~repack-12ubuntu1)` / `qemu-aarch64 10.2.1` / `Xvfb`（脚本自起 `:91`） |
| Python | 3.14.4 |
| 负载 | 测量期间 loadavg 约 4–8（同机有队友的 gate_all / 性能任务并发）；本报告判据全是 stdout/rc/字节/计数，**计时不参与判定** |

> 选这个编译器的理由：它是 master HEAD 合入态的产物（eprint 合入后重建），
> 且与同时段并行 agent 的 24 项 `gate_all` 用的是**同一个二进制**
> （`/root/tmp/final561c/summary.json` 的 `compiler_md5 = 0a3e920a…`），两份证据可互相承接。
>
> 可复现性（引用 task-112 的独立实测）：用 HEAD 编译器把 HEAD 源码重编一次，产物与主树
> `build/qlmc.exe` **逐字节相同**（= `0a3e920a`）；用同一链重编 `65f4791c` 源码得到
> `f109342a`、重编 `94da908d` 得到 `0a3e920a`。因此本报告用的二进制不是"来历不明的旧编译器"，
> 而是 HEAD 源码的自举固定点产物（本报告不重复冷编，只引用其指纹结论）。

## 2. A64 九级门禁（`tools/dev/run_a64_gates.sh`）

命令（worktree 内）：

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
    --workdir /tmp/3end/a64 --summary-out /tmp/3end/a64-summary.txt
```

| # | 级 | 判据计数 | 耗时 | 日志 |
|---|---|---|---:|---|
| 1 | `a64_mem` | 41 通过 / 0 失败 / 0 跳过 | 1.74s | `/tmp/3end/a64/logs/a64_mem.log` |
| 2 | `a64_arch` | 22 通过 / 0 失败 | 1.53s | `/tmp/3end/a64/logs/a64_arch.log` |
| 3 | `a64_prologue` | 5 通过 / 0 失败 / 0 跳过 | 0.21s | `/tmp/3end/a64/logs/a64_prologue.log` |
| 4 | `gfx` | 25 通过 / 0 失败 / **1 跳过** | 24.42s | `/tmp/3end/a64/logs/gfx.log` |
| 5 | `ucore_parity` | 10 通过 / 0 失败 | 9.32s | `/tmp/3end/a64/logs/ucore_parity.log` |
| 6 | `a64_str2int` | 48 通过 / 0 失败 / 0 跳过 | 0.62s | `/tmp/3end/a64/logs/a64_str2int.log` |
| 7 | `toml_serial` | 64 通过 / 0 失败 | 2.33s | `/tmp/3end/a64/logs/toml_serial.log` |
| 8 | `a64_f64` | 44 通过 / 0 失败 / 0 跳过 | 1.59s | `/tmp/3end/a64/logs/a64_f64.log` |
| 9 | `a64_exec` | 247 通过 / 0 失败 / 82 跳过 | 54.91s | `/tmp/3end/a64/logs/a64_exec.log` |
| — | **汇总** | **9 PASS / 0 FAIL / 0 SKIP** | **96.92s** | `/tmp/3end/a64gate.log` |

**唯一 SKIP 的原因**（`gfx` 第 2b 条，原始输出）：
`[SKIP] [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，
本机复现不出'无显示'（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）`
—— 环境边界，不是本次合入的问题（与 GFX 系列报告历史口径一致；SKIP ≠ PASS）。

`a64_exec` 这一级包含两个子门禁：`tests/a64_syscall_gate_test.py`（7/7 PASS，A64-3 网络内建编译期
拒绝 + x86-64 仍可编）与 `tools/dev/a64_exec_sweep.py`（429 夹具，见 §4）。

## 3. `a64_bss_align` 单跑（master 未接线的第 10 级）

**事实**：`tests/a64_bss_align.qma` + `tests/a64_bss_align_test.py` 已随 a64bss 合入 master，
但把它接进 `run_a64_gates.sh` 第 10 级的提交 `4782dc5f` **只在未合入的 `bssclose` 分支上**
（master 的 `run_a64_gates.sh` 仍是 9 级）。因此本报告单独跑该测试补上这一格：

```bash
python3 tests/a64_bss_align_test.py --qlmc build/qlmc.exe
```

结果：**36 通过 / 0 失败 / 0 跳过**（rc=0）。覆盖：x86 执行 golden（13 行）、A64 容器结构
（ELF64/`e_machine=183`/PIE/`p_align=0x4000`）、`.bss` 8 字节对齐（8 个 residue 变体全部
`p_filesz % 8 != 0` 且补 pad 后 `p_memsz % 8 == 0`）、`LDAXR` 至少 3 条、纯 print 程序不补 pad。

> 给 Lead 的合并提示：`bssclose` 的 `4782dc5f`（gate 接线）与 `BSS-MERGE-CLOSEOUT.md` 仍是
> 未合入分支；合入后三端门禁才能自动覆盖 a64bss 回归。本报告不代为合并。

## 4. A64 执行级全量扫描（`tools/dev/a64_exec_sweep.py`）

命令（由第 9 级触发，等价于单跑）：

```bash
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4 \
    --workdir /tmp/3end/a64/a64exec --json-out /tmp/3end/a64/a64exec/sweep.json
```

| 状态 | 计数 | 含义 |
|---|---:|---|
| SAME | 247 | rc + stdout 逐字节相同 |
| SAME_TS | 0 | — |
| **DIFF** | **0** | 真分叉（判据红） |
| ENV_DIFF | 2 | rc 相同、命中平台/环境 API，归因环境差异（**不是 PASS**，逐条列在下方） |
| NONDET | 0 | — |
| A64_REJECT | 98 | ELF 编得出、A64 编不出（A64 能力缺口，逐条带首个诊断；不是本合入引入） |
| ELF_REJECT | 0 | — |
| SKIP_BOTH | 81 | 两侧都编不出（已知前端/后端能力缺口，如聚合字段、网络内建、内部 RT 未实现） |
| **SKIP_TIMEOUT** | **1** | `tests/selfhost/s89_sleep_huge.qma`（两侧都超时：夹具本身是长睡眠夹具） |
| **TIMEOUT / EXEC_ERR** | **0 / 0** | — |
| 合计 | 429（54.1 s） | 退出码 0（无分叉） |

**两条 ENV_DIFF**（rc 均为 0、两侧 stdout 不同但归因环境）：

1. `examples/hello.qma` —— 环境 API `cores()`（qemu-user 下 guest 可见核数与宿主不同）；
2. `tests/selfhost/s50_syscall.qma` —— 用户裸 `syscall(`（编号本身与架构相关，
   `docs/02-language.md` 内建表已声明）。

这两条按脚本设计**不计红、也不算 PASS**；它们是"三端环境差异"的既有口径，不是本次合入引入。
A64_REJECT / SKIP_BOTH 是已登记能力缺口（qlmc 前端/后端未实现项），逐条诊断在
`sweep.json` 的 `note` 里，本报告不复制 98+81 行。

**近期修复夹具在 A64 执行级全部 SAME**（从 `sweep.json` 直接取，ELF 与 qemu-A64 的 stdout
sha256 相同、rc 均 0）：`tests/a64_bss_align.qma`、`tests/eprint_types.qma`（+ 既有
`tests/a64_eprint.qma`）、`tests/cse_zero_barrier.qma`、`tests/licm_print_clobber.qma`、
`tests/scope_blocks.qma` —— 即本轮 scope/zerobar/printclob/a64bss/eprint 的修复在三端执行语义上
没有被 A64 侧拉下。

## 5. win 套件（Linux + wine）

命令（worktree 内，编译器即 worktree `build/qlmc.exe`）：

```bash
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/3end/xdg
python3 tests/run_win_tests.py     # 默认 = Linux 有 wine 就真执行
```

口径与期望（`docs/reports/WIN-WINE-EXEC-REPORT.md`，task-92 / v5.60.1）：**332 通过 / 0 失败 / 20 跳过**
（其中 2 条跳过是重步骤；完整全量含重步骤总耗时约 40–50 min）。

**本次结果：337 通过 / 0 失败 / 17 跳过**（脚本返回值 0；原始日志 `/tmp/3end/win.log`，
共 20,810 B，起于约 04:00Z、汇总行 05:01:29Z，**约 61 min**——同机 loadavg 长期 5–9，
`[9b]` 的 qlmc_test 单独就要 35 min；判据全是字节/rc/计数，时长不参与判定）。

逐段真实计数（从日志逐行统计）：

| 段 | PASS | FAIL | SKIP | 备注 |
|---|---:|---:|---:|---|
| [1] PE 结构 | 10 | 0 | 0 | |
| [2] 基础语义 | 8 | 0 | 0 | hello 走 wine 真跑 |
| [3]/[3b]/[3c]/[3d]/[3d2]/[3e]/[3f]/[3g]/[3h]/[3i] | 5/4/15/4/2/7/1/2/4/1 | 0 | 0 | |
| [3k] 标准库 P0 四件套 | 6 | 0 | 0 | |
| [3j] 语言特性 v1.8 | 169 | 0 | 0 | |
| [3i2] FFI | 8 | 0 | 1 | 1 条 ELF 诊断侧 Windows 专属 |
| [3i3] 持久化 / [3i4] 日志 | 3/5 | 0 | 0 | |
| [3j] IOCP reactor | 0 | 0 | 1 | Windows IOCP 专属 |
| [3k] TCP 批量收发 + static_words/uds/ws/iface 等 | 36 | 0 | 8 | **含 `qlmc_coverage` PASS**（task-92 表里是 SKIP，本次真跑） |
| [4] 多核 CreateThread 归约 | 24 | 0 | 0 | |
| [5] 单核降级 / [5b] arena / [5c] 接口装箱 | 4/3/2 | 0 | 0 | |
| [6] 失败路径 | 8 | 0 | 0 | |
| [7] PE×ELF 交叉验证 | 0 | 0 | 1 | 需 Windows+WSL |
| [8] 调试链路 | 0 | 0 | 1 | Windows 调试 API |
| [9] AArch64 接口 vtable | 1 | 0 | 0 | |
| **[9b] stage-1 编译器差分（重步骤，本次真跑）** | **4** | **0** | **0** | `qlmc 差分 777 通过 / 0 失败`、自举五级链 PASS、parser 456/457 PASS、`-j4` 并行编译门禁 PASS |
| [10] 语言服务器 | 1 | 0 | 0 | |
| [11] HTTP 端到端 | 0 | 0 | 5 | Windows 服务端专属 |
| **合计** | **337** | **0** | **17** | |

与 task-92（`docs/reports/WIN-WINE-EXEC-REPORT.md`，v5.60.1，332/0/20）**逐段对账，差异全部可解释**：

| 项 | task-92 | 本报告 | 解释 |
|---|---:|---:|---|
| PASS | 332 | 337 | **+5** = `[9b]` 的 4 条（qlmc 差分 / 自举五级链 / parser 对拍 / `-j4` 并行门禁，task-92 表里整段 SKIP）+ `qlmc_coverage` 1 条 |
| SKIP | 20 | 17 | **−3** = 上述 `qlmc_coverage` 与 `[9b]` 的 2 条对照跳过；17 条 SKIP 与 task-92 §6 的 17 条真 Windows 专属**逐条同名同因**（gzip zlib / IOCP / 网络内建×6 / 跨模块 const / args / 交叉验证 / 调试链路 / http×5） |
| FAIL | 0 | 0 | 一致 |

**本次没有出现 FAIL，也没有新增 SKIP**；`[9b]` 两个重步骤（`qlmc_coverage` 约 18 min、
`test_qlmc` 含 qlmc_test/bootstrap/parser/parallel 约 35 min）都**真跑且全绿**，
比 task-92 的标准表更完整（task-92 当时明确把这它们列为"本表对照跳过"）。

## 6. 三端产物红线与性能承接

### 6.1 A64 产物 A/B（本报告独立复跑）

基线编译器：**`f109342a`**（= 合入 `65f4791c`（printclob）的产物；`/tmp/headverify/base/qlmc_65f4791c.exe`）。
选它的理由：`65f4791c → aef4bcb6` 之间的编译器改动只有 a64bss + eprint（再加只改文档的
`5a33da21`/`aef4bcb6`），能把"本次合入的真实影响"与 scope/printclob 的历史 churn 分开。

- 语料：`tests/*.qma`（292）+ `tests/selfhost/*.qma`（118）= **410** 个夹具，`--target arm64`；
- 基线 `f109342a` 能编出 A64 产物：**245**；被 A64 拒绝/失败：165（已知能力缺口，与 §4 同类）；
- 当前 `0a3e920a` 对同一 245 个夹具全部编出（missing=0）；
- **243 same / 2 changed / 0 missing**；
- changed 两条（逐条可归因）：
  1. `tests/a64_bss_align.qma` —— a64bss 修复本体（`.bss` 8 字节对齐，静态字/原子路径）；
  2. `tests/eprint_types.qma` —— eprint 修复本体（非 str 渲染路径）。
- 原始数据：`/tmp/3end/a64prod/matrix.json`；脚本 `/tmp/3end/a64prod_ab.py`。

**独立交叉验证（task-112，helper-goal-418dd742-57）**：同一对编译器、只取 `tests/*.qma`（292 个）时
157 个两侧都能编 A64：**155 same / 2 changed**，changed 恰为同两条；`only_head=0 / only_pre=0`。
两套独立脚本给出同一结论（我的 selfhost 子集把可编数扩到 245，结论不变）。

### 6.2 x86-64 76 项 bench 产物承接（引用 task-112，不重复）

`docs/reports/PERF-R2-B9ALIGN.md`（76 项性能报告）用的编译器是 `1b79c086`（sha256 `7be86909…`，
= `/root/Quelmara/wt-b9align/build/qlmc.exe`，本次已按 sha256 核对），它**早于 scope / printclob /
a64bss / eprint 四次合入**。task-112 已用四份编译器做逐字节矩阵（本报告不重复）：

| 阶段（源码 → 编译器 md5） | 76 项 ELF 产物变化 |
|---|---|
| `75c59640 → 1f77f044`（scope + b9align，`24f3f32d`） | 41/76 |
| `1f77f044 → 65f4791c`（printclob，`f109342a`） | **76/76**（PRINT/SYSCALL 跨调用屏障全局改变产物） |
| `65f4791c → HEAD aef4bcb6`（a64bss + eprint，`0a3e920a`） | **0/76** |

来源：task-112 / `docs/reports/PERF-HEAD-AEF4BCB6.md`（工件 `/tmp/headverify/bench_matrix.json`）。

**本报告的旁证**（不作为独立性能结论）：`b9_json` 单编产物
R2 编译器（`1b79c086`）14,072 B vs HEAD 14,094 B；HEAD 下 `--loop-align 8` 与 16 产物**等长**
（14,094 B）—— 说明差异来自布局前 churn，而非本次 a64bss/eprint；b9 的时序结论由 task-112 出数。
**结论口径**：`65f4791c → HEAD` 产物 0/76 变化 ⇒ 这一段的性能结论可直接承接；
`1f77f044 → 65f4791c` 的 76/76 churn 决定了**性能基线必须用 HEAD 重新计时**（task-112 正在做）。

## 7. x86-64 侧承接（并行 agent 的 24 项 `gate_all`，非本报告产物）

同时段另一 agent 在**主树同一编译器**（md5 `0a3e920a`）上跑完 `tools/dev/gate_all.py` 全 24 项：

- **24 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 10 / feat 6；总耗时 12m49.1s，退出码 0）；
- 关键子项真实计数：`qlmc_test` **777 通过 / 0 失败 / 0 跳过**（6m40.3s）、`bootstrap` 自举不动点 PASS、
  `elf_diff` PASS（3m38.7s）、`gfx_test` PASS、`bad` PASS、`autovec` 82 通过 / 0 失败 / 5 跳过、
  `autovec_dot` 14 通过 / 0 失败 / 1 跳过、`ucore` 20 通过 / 0 失败 / 0 跳过、`bench_gate` 12 通过 / 0 失败。
- 原始证据：`/root/tmp/final561c/summary.json`、`/root/tmp/final561c/gate.log`、日志目录
  `/root/tmp/final561c/run/logs/`（head `aef4bcb6`、`dirty=0`、编译器 `0a3e920a`）。

因此本报告不重复跑 `qlmc_test`/`elf_diff`/`check_docs` 等 24 项，只做 gate_all **不覆盖**的三端重项。
两套证据的编译器指纹相同（§1），可合并成"master `aef4bcb6` 合入态"的一份证据链。

## 8. 未覆盖边界（诚实边界）

1. **win 套件结果见 §5**：若 FAIL 非 0，按 §5(c) 处理；本报告不会把 SKIP 当 PASS。
2. **A64 九级 ≠ 十级**：master 的 `run_a64_gates.sh` 只有 9 级；`a64_bss_align` 第 10 级接线在
   未合入分支 `bssclose`（`4782dc5f`），本报告用单跑补齐（§3），但**自动门禁仍缺这一级**。
3. **qemu ≠ 真 A64 板**：执行级判据是 qemu-aarch64 user-mode 的 stdout/rc 对拍；真机行为
   （缓存、原子、时序）不在本报告范围。
4. **wine ≠ 真 Windows**：win 套件只证明 Linux+wine 上的执行语义；真 Windows 分支与 CI
   `windows-latest` job 仍未替代。
5. **A64 产物 A/B 只覆盖"两侧都能编 A64"的 245 个夹具**；对 A64 拒绝/失败的 165 个夹具
   只证明当前编译器没有"多编出"（missing=0 于 245 集内）；能力缺口本身是已知项（§4 的
   A64_REJECT/SKIP_BOTH），不在本次合入范围。
6. **性能计时不在本报告**：76 项时序由 task-112 / `docs/reports/PERF-HEAD-AEF4BCB6.md` 出数；本报告只承接
   产物同一性（§6.2）。
7. **ENV_DIFF 2 条不是 PASS**：`examples/hello`（cores()）与 `s50_syscall`（裸 syscall 编号）
   的环境差异按既有脚本口径不计红；若未来要"三端逐字节"，需要夹具侧消除环境依赖。

## 9. 复跑命令（逐条可复制）

```bash
# 0) 准备（只读）
cd <repo> && git rev-parse HEAD && md5sum build/qlmc.exe

# 1) A64 九级门禁
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/3end/a64 \
    --summary-out /tmp/3end/a64-summary.txt

# 2) a64_bss_align（master 未接线的第十级）
python3 tests/a64_bss_align_test.py --qlmc build/qlmc.exe

# 3) A64 执行级全量扫描（429 夹具）
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4 \
    --workdir /tmp/3end/a64/a64exec --json-out /tmp/3end/a64/a64exec/sweep.json

# 4) win 套件（Linux + wine）
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/3end/xdg
python3 tests/run_win_tests.py

# 5) A64 产物 A/B（基线 = f109342a；脚本含夹具枚举与逐字节比较）
python3 /tmp/3end/a64prod_ab.py    # 基线/当前编译器路径写死在脚本头部

# 6) 24 项 gate_all（x86-64 功能门禁，本次由并行 agent 跑）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/gate --json-out /tmp/gate/summary.json
```

## 10. 提交

- 分支 `3endverify`（基于 `aef4bcb6`），单 commit：本报告 `docs/reports/THREE-END-MERGE-VERIFY.md`。
- 原始日志：`/tmp/3end/`（a64gate.log、a64-summary.txt、a64/logs/、a64/a64exec/sweep.json、
  a64prod/matrix.json、win.log）。
- 不假绿：A64 门禁的 SKIP（gfx [2b]）与 ENV_DIFF/SKIP_BOTH 分类逐条写明；win 套件按 §5 实况填写；
  性能计时与 76 项产物矩阵明确标注来源 task-112，不冒充本报告独立复跑。
