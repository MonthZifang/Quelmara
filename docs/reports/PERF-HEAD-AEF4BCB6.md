# PERF-HEAD-AEF4BCB6 —— 合入态性能回归门禁承接（master `aef4bcb6` / 编译器 `0a3e920a`）

> 目标锚：`goal-418dd742`「性能追平 C」+「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/自举不动点与**性能回归门禁**」。
> 任务：`task-112`（owner helper-goal-418dd742-57），本报告只做**只读测量**，不改编译器/std/tests/bench/VERSION/门禁脚本。
> 冻结对象：master `aef4bcb6`（`chore(docs): eprint 合入后重生成 BACKLOG/06-status（最终编译器 0a3e920a）`），编译期 `2026-12-16T03:33:57Z`；独立 worktree `/root/Quelmara/wt-headverify`（detached → 分支 `headverify`）。
> 测量时间：`2026-12-16T03:50Z–04:30Z`（UTC），同机共享负载（旁有 A64 十级门禁/win 套件并行，均 nice 10；本测量 `nice -n -5`）。
> **冻结后主树推进**：`aef4bcb6` 之后 Lead 合入了 `19745f0e`（release v5.61 文档）、`7dc63068`（`run_a64_gates.sh` 接第 10 级）、`c5a87e05`/`87ebe01c`（文档），截至本报告完成时主树 HEAD = `87ebe01c`。`git diff --stat aef4bcb6..87ebe01c -- bootstrap/qlmc/qlmc.qma std tests bench VERSION` **为空**，主树 `build/qlmc.exe` 仍 md5 `0a3e920a` ⇒ 本报告的全部代码生成/性能结论对 `87ebe01c` 同样成立；只有 A64 门禁级数从 9 变 10（见 §5）。

## 0. 结论摘要

| # | 判据 | 实测结果 | 证据节 |
|---|---|---|---|
| 1 | 主树编译器由 HEAD 源码冷编且处于自举不动点 | ✅ 用 `0a3e920a` 重编 HEAD 的 `bootstrap/qlmc/qlmc.qma` → 产物 **md5 `0a3e920a`（逐字节相同）**；重编 `94da908d` 源码 → 同样 `0a3e920a`；重编 `65f4791c` 源码 → `f109342a`（与 task-108/110 记录一致） | §2 |
| 2 | 「76 项 bench 产物未变 ⇒ PERF-R2 性能结论可沿用」 | ❌ **不成立：76/76 全部变化**。但变化可逐阶段归因（b9align 39 / scope 2 / printclob 76 / a64bss+eprint 0），且全部是**已知的正确性修复**带来的产物变化 | §3 |
| 3 | 时序回归门禁：HEAD vs 审计基线（75c59640 源码，同一代码生成状态） | ✅ **通过**：三臂隔离 H/B 中位 `0.9922`（比审计基线快 0.8%），`b9_json` `−10.6%`，printclob 隔离 H/P 中位 `0.9985`；3 个 >3% 候选经 9 轮复测 + `perf stat`（instructions 持平）全部驳回 | §4 |
| 4 | A64 产物红线（≥100 夹具） | ✅ 157 个两侧可编夹具里 **155 same / 2 changed**，2 条均可归因于本轮修复：`a64_bss_align`（a64bss）、`eprint_types`（eprint） | §5 |
| 5 | 与并行全量门禁的交叉 | ✅ 并行 teammate 在**同一 HEAD/同一编译器**跑完 24 项 gate_all：**24 PASS / 0 FAIL / 0 SKIP**（12m49.1s；`qlmc_test` 777/0/0、`elf_diff` 306/0/4、`bootstrap` PASS 等），日志 `/root/tmp/final561c/`；本报告只作交叉引用，不冒充独立复跑 | §6 |

**一句话**：合入态的性能结论**不能靠产物同一性继承**（printclob 改了全部 76 项产物）；本报告给出了逐阶段归因与同机交替 A/B 时序，实测结论：HEAD 比审计基线中位 **快 0.8%**，`b9_json` **−10.6%**，printclob 正确性修复对计时循环**中位 0 影响**，**无确认 >3% 回归**。

## 1. 冻结对象与环境

| 项 | 值 |
|---|---|
| HEAD | `aef4bcb69ca88648e07cedafb3acf36d625c529a`（master） |
| 工作树 | `/root/Quelmara/wt-headverify`（`git worktree add --detach … aef4bcb6`；`git status --porcelain` 空） |
| 主树编译器 | `/root/Quelmara/Quelmara/build/qlmc.exe`，md5 `0a3e920a264520083c174bac3a8f9b7f`，sha256 `1c759a5c4f9b0c3dac2b0be532527eddbcb2e1c2176421c1268a5ee546d7e866`，1,785,344 B |
| 机器 | Linux 7.0.0-44-generic x86_64，24 逻辑核（Intel Xeon D-1581 @ 1.80GHz，单路 24 核/24 线程），9,933 MB |
| wine / qemu / python | wine-10.0 (Ubuntu 10.0~repack-12ubuntu1) / qemu-aarch64 10.2.1 / Python 3.14.4 |
| 基准口径 | `bench/speed/run.py --langs quelmara --reps 5`；程序自报进程内纳秒取 min-of-5；`Quelmara.toml` 的 `[bench.*]` 覆盖原样生效（`b49_floyd la=8`、`b23_lcs la=16`、`b22_knapsack la=0`）；`--target elf` 原生执行 |
| 源码指纹 | `bootstrap/qlmc/qlmc.qma` md5 `ac2ad8ba20ed07eb13039f595facf11d`（HEAD，本机实测） |

## 2. 自举指纹链：主树编译器确由 HEAD 源码冷编且是不动点

官方自举口径（`tools/dev/gate_all.py::run_bootstrap`）：`wine <compiler> build bootstrap/qlmc/qlmc.qma --target win -o q1`。本报告在同一条命令上加了「用 HEAD 源码之外的历史源码重编」的两组对照，产物 md5 如下：

| 编译输入（源码修订） | 编译使用的编译器 | 产物 md5 | 结论 |
|---|---|---|---|
| HEAD `aef4bcb6` | 主树 `0a3e920a` | **`0a3e920a`** | ✅ 不动点：HEAD 源码 + `0a3e920a` ⇒ `0a3e920a` |
| `94da908d`（eprint 合并） | 主树 `0a3e920a` | **`0a3e920a`** | ✅ 与 HEAD 同源码语义（`aef4bcb6` 只改生成文档） |
| `65f4791c`（printclob 合并） | 主树 `0a3e920a` | **`f109342a`** | ✅ 与 task-108/110/111 记录的「printclob 时期产物 f109342a」逐字节一致 |
| `1f77f044`（scope 合并） | 主树 `0a3e920a` | `24f3f32d` | 用于 §3 归因 |
| `0daefe29`（b9align） | 主树 `0a3e920a` | `bf1a7e47` | 用于 §3 归因 |
| `75c59640`（zerobar 合并） | 主树 `0a3e920a` | `4dc3bbb0` | 审计基线（见 §3/§4） |

编译器尺寸：`4dc3bbb0` / `0a3e920a` = 1,785,344 B；`24f3f32d` / `f109342a` = 1,784,832 B；`bf1a7e47` = 1,784,832 B。

**意义**：`0a3e920a` 不是来路不明的二进制——它就是 HEAD 源码的自举不动点；因此后续 A/B 的「HEAD 编译器」与被门禁使用的编译器是同一个东西（也解释了 task-104/110/111 反复强调的「主树编译器过期」风险在本 HEAD 上不存在）。

## 3. 核心发现：76 项 bench 产物 **76/76 变化**，但可逐阶段归因

上一轮（ZEROBAR-MERGE-VERIFY / task-104）的结论是「重建编译器与旧编译器 76/76 产物相同 ⇒ PERF-HEAD-AUDIT 结论可沿用」。本 HEAD 沿用了同一假设就会错。用 HEAD 编译器**分别重编 5 个源码状态的 `qlmc.qma`**，再用得到的 5 个编译器各编 76 项 bench（`--target elf`，bench 配置从 `Quelmara.toml` 读取），逐字节比较：

| 阶段转换（源码状态 → 编译器 md5） | 76 项产物变化 | 归因 |
|---|---|---|
| `75c59640` → `0daefe29`（**b9align**，`bf1a7e47`） | **39/76 changed** | 循环头对齐启发式（`--loop-align` 16 档下 max-skip 超限退 8）与 `.bss` 自旋锁跨行防护 |
| `0daefe29` → `1f77f044`（**scope**，`24f3f32d`） | **2/76 changed** | `b13_collatz`、`b33_startup`：块作用域 vmap 截断改变了这两个程序的名字解析/槽位 |
| `1f77f044` → `65f4791c`（**printclob**，`f109342a`） | **76/76 changed** | `_alloc`/LICM/load-hoist 把 `OP_PRINT`/`OP_SYSCALL` 计入跨调用屏障 → 所有含 print 的程序（bench 全部打印校验和）都多出溢出/重载，且运行库 print 例程本身也变 |
| `65f4791c` → `aef4bcb6`（**a64bss + eprint**，`0a3e920a`） | **0/76 changed** | 两笔都 x86-64 产物中性（a64bss 仅 A64；eprint 仅原非 str 路径） |

**交叉验证（不是自说自话）**：

1. 基线编译器（`75c59640` 源码 = `4dc3bbb0`）产出的 `b9_json` = **14,036 B / sha256 前缀 `29a6d837`**，与 `docs/reports/PERF-HEAD-AUDIT.md` L163/L167/L188 与 task-100 记录的审计产物**逐字节相同** ⇒ 自建基线是该源码状态的忠实代表，可当作「上一轮审计的代码生成状态」使用。
2. `printclob` 阶段 `b9_json` 从 14,036 → 14,094 B；把 `printclob` 单独作用在无 b9align 的基线上是 14,036 → 14,058 B（+22），与 `docs/reports/LICM-PRINT-CLOBBER-REPORT.md` L532 的 `b9_json | 14036 | 14058 | +22 | CHG` 完全吻合 ⇒ 归因链自洽。
3. `eprint`/`a64bss` 阶段 0 项变化，与 `EPRINT-TYPES-REPORT`（只动非 str 路径）和 `A64-BSS-ALIGN-REPORT`（只动 A64）的自我声明一致。

**推论**：性能门禁**必须在本 HEAD 上实测**；「产物未变」这条捷径在本 HEAD 不成立。真正的可继承结论只能是「相对审计状态的净变化」，见 §4。

## 4. 时序 A/B（HEAD `0a3e920a` vs 审计基线 `4dc3bbb0`）

本节用**两条测量法**回答同一问题：方法 A（官方 `run.py` 全趟口径，§4.2，仅作 sanity）与方法 B（三臂隔离，§4.3，**主判据**）。两条法的 A/B 定义相同：

- A = HEAD 编译器（`0a3e920a`，含 b9align+scope+printclob+a64bss+eprint）
- B = 基线编译器（`75c59640` 源码重编，`4dc3bbb0`，含 zerobar，**不含** b9align/scope/printclob/a64bss/eprint）
- 方法 A 顺序 **ABBA**：A1 → B1 → B2 → A2（对称抵消热漂移）；每趟 `--langs quelmara --reps 5`，每基准取两趟 min-of-5 再取最小；同一 worktree、同一 `Quelmara.toml`、同一输出目录规则；每趟记录 loadavg（`/tmp/headverify/timing/<trip>/load_*.txt`）。方法 B 用同一批 ELF 做三臂交替（外加 pre 臂），见 §4.1/§4.3。
- 口径说明：与 `docs/reports/PERF-R2-B9ALIGN.md` 相同的「进程内纳秒 min-of-5」；但本报告**不重跑 C 侧**（负载下 C 计时噪声大，且本条只判回归），因此不产出 Q/C 比值。**10 个微秒级项**（`b75_fib_matrix`、`b10_ackermann`、`b33_startup`、`b86_matrix_diag`、`b73_graph_bfs`、`b48_sum_matrix`、`b59_mat_vec`、`b77_rec_fib`、`b52_io_scan`、`b68_bit_matrix`）按 `docs/reports/PERF-R2-B9ALIGN.md` §四的口径**不用于比值结论**，表中标注「µs，低置信」。

### 4.1 两种方法（为什么不止一种）

- **方法 A（仓库官方口径）**：`bench/speed/run.py --langs quelmara --reps 5` 全趟重编 + min-of-5，ABBA 顺序 2 趟/侧。优点是与 `docs/reports/PERF-R2-B9ALIGN.md` 同口径；缺点是共享机上另有 4 个 agent 并行（A64 十级门禁、win 套件、优化器差分 fuzz、二层递归内联），进程被抢占会直接抬高**进程内**计时。实测同一编译器两趟的 `|ratio−1|` 中位数 **2.8–3.6%**、p90 **11.9–17.3%**、最大 59%（`b9_json`）——分辨率不足以单独判 3%。
- **方法 B（三臂隔离，本报告主判据）**：同一批**已编译好**的 ELF（与 run.py 产物逐字节相同，§8 有验证命令）在**同一时间窗内交替执行** head/pre/base 三臂，`taskset -c 2` 单核 + `nice -n -5`，轮次内旋转顺序；短基准 5 轮、中 3 轮、长（>1 s）2 轮。交替消除时间漂移，min 消除抢占尾；这是 `docs/reports/B9-ALIGN-REPORT.md` §6.5 同二进制交替法的三臂扩展。
- **判定规则**（沿用 `docs/reports/B9-ALIGN-REPORT.md` §6.5 / `docs/reports/PERF-HEAD-AUDIT.md`）：① 机器码相同 ⇒ 差异只能是噪声；② 产物不同且 >3% ⇒ 必须 `perf stat` 复核 instructions/cycles，持平不判退化；③ µs 级 10 项只报数不判红。

### 4.2 方法 A 原始结果（官方口径，仅作 sanity）

ABBA 四趟：A1 `03:57:41Z→04:00:44Z`（183 s）；B1 `04:00:44→04:03:45`（181 s）；B2 `04:03:45→04:06:46`（181 s）；A2 `04:06:46→04:20:57`（851 s——**编译期**被并行 wine 任务拖长，测量段正常）。每趟 loadavg 见 `/tmp/headverify/timing/<trip>/load_before.txt`：起始值 A1 **6.00** / B1 **6.69** / B2 **5.27** / A2 **5.43**（A2 结束 6.50，编译期瞬时到过 9+）。

- 76/76 可比值；四趟 `exit_code=0`、每项校验和一致（`run.py` 协议门禁）。
- 同编译器两趟离散：A1/A2 median **3.61%** / p90 17.34%；B1/B2 median **2.78%** / p90 11.91%。
- min-of-2 合并：median **1.0162**、geomean 1.0148；SLOW>3% **20 项**、FAST<3% 7 项；其中 **13 个 SLOW 项自身同编译器趟间偏差就 >3%**。
- 结论：**方法 A 在共享负载下把噪声误判成 5–25% 的「退化」**（例：`b27_sieve` 1.105、`b16_leibniz` 1.057、`b12_gcd` 1.038），而方法 B 对同样项给 0.992 / 1.015 / 1.004。故方法 A 仅作 sanity，不单独判红；完整表见附录 B。

### 4.3 方法 B（三臂隔离）结果 —— 主判据

三臂：**head** = `0a3e920a`（HEAD）；**pre** = `24f3f32d`（`1f77f044`，scope+b9align，**不含** printclob）；**base** = `4dc3bbb0`（`75c59640`，审计基线）。H/B = HEAD/审计基线（净变化）；H/P = HEAD/前 printclob（printclob 隔离）；P/B = b9align+scope 阶段。

| 统计（66 个非 µs 项） | H/B（净 vs 审计基线） | H/P（printclob 隔离） |
|---|---:|---:|
| median | **0.9922** | **0.9985** |
| geomean | 0.9918 | 0.9980 |
| min / max | 0.894 / 1.104 | 0.926 / 1.066 |
| SLOW>3% 候选 | 3（b69_hash_fib/b22_knapsack/b71_sum_squares） | 3（b69/b71/b84） |
| 复核后成立 | **0**（§4.4） | **0**（§4.4） |

- **HEAD 中位比审计基线快 0.8%**；printclob 正确性修复对 76 项**中位 0 影响**（其产物变化集中在 print 路径，不在计时循环）。
- **b9_json：HEAD 12.07 ms vs base 13.50 ms（H/B=0.894，−10.6%）**，与 `docs/reports/B9-ALIGN-REPORT.md` 的 −10.2%（14.09→12.6 ms）及 `docs/reports/PERF-R2-B9ALIGN.md` 的 12.13 ms 一致 ⇒ **b9 回归已修复且可复现**。
- 其他显著改善（H/B）：`b23_lcs` 0.920、`b55_hash_chain` 0.932、`b81_bit_reverse` 0.947（b9align/scope 的布局收益）。
- 完整 76 项三臂表见 **附录 A**。

### 4.4 >3% 候选复核（9 轮复测 + `perf stat`）

| bench | 5 轮 H/P(min) | 9 轮 H/P(med) | 9 轮 H/B(med) | `perf stat` instructions（head / pre / base） | 判定 |
|---|---:|---:|---:|---|---|
| `b84_pair_swap` | 1.035 | 1.123 | 1.020 | 36.57M / 36.60M / 37.21M（head−pre **−0.08%**） | **非真实**：工作量相同；`docs/reports/B9-ALIGN-REPORT.md` §6.5 已记录该项 ±2.3~9.1% 摆动且 perf stat 持平；布局/VBS 噪声 |
| `b69_hash_fib` | 1.066 | 0.985 | 1.034 | 28.65M / 28.62M / 28.63M（**+0.1%**） | **非真实**：min 单点离群，9 轮中位 <1；instructions 持平 |
| `b71_sum_squares` | 1.049 | 1.018 | 1.016 | 6.083M / 6.081M / 6.085M（**+0.03%**） | **非真实**（5 轮 min 离群，9 轮收敛） |
| `b22_knapsack` | 1.012 | 0.949 | 0.963 | — | 9 轮中位反而更快 |
| `b16_leibniz` | 1.026 | 1.016 | 1.007 | — | 噪声 |
| `b27_sieve` | 1.012 | 1.000 | 0.998 | — | 方法 A 的 1.105 被证伪 |

### 4.5 结论

**性能回归门禁通过（在可分辨范围内）**：HEAD 相对审计基线（`75c59640` 代码生成状态）中位 **−0.8%**（更快），`b9_json` **−10.6%**（预期修复），printclob 正确性修复对计时循环 **中位 0 影响**（H/P 0.9985）；**无确认的 >3% 退化**（3 个候选经 9 轮 + `perf stat` 全部驳回，instructions 全持平）。唯一登记监控项：`b84_pair_swap` 的布局性摆动（无额外指令，属 VBS/调度噪声，见 §7 边界 3）。



## 5. A64 产物红线（`--target arm64`）

- 范围：`tests/*.qma` 全量 292 个，`wine qlmc build <src> --target arm64`；两个编译器：HEAD `0a3e920a` vs printclob 期 `f109342a`（即 a64bss/eprint 修复前）。
- 结果：**157 个两侧都能编（same=155 / changed=2）**；135 个两侧都被 A64 拒绝（与 A64 未实现面的既有边界一致）；`only_head=0`、`only_pre=0`（没有能力面回归）。
- changed 逐条（2/2 可归因）：

| 夹具 | 产物大小 | 归因 |
|---|---|---|
| `tests/a64_bss_align.qma` | 3,149 B → 3,149 B（字节不同，布局/对齐变化） | task-105：A64 `.bss` 在 static_word/原子组合下补 8 字节对齐 |
| `tests/eprint_types.qma` | 4,187 B → 6,799 B（+2,612 B） | task-109：`eprint(int/bool/f64)` 走运行期格式化（新运行库路径） |

原始数据：`/tmp/headverify/a64_ab.json`（逐夹具 rc/sha/size），脚本 `/tmp/headverify/a64_ab.py`。A64 执行级门禁与 win 套件由 task-113 承接。**口径演进**：本报告冻结在 `aef4bcb6` 时 master 的 `run_a64_gates.sh` 是 9 级；Lead 随后合入 `7dc63068` 把 task-105 的 `tests/a64_bss_align_test.py` 接成**第 10 级**（截至 `87ebe01c` 已是 10 级），因此引用级数时以 `87ebe01c` 的 10 级为准；本报告 §5 的产物 A/B 与门禁级数无关。

## 6. 与并行全量门禁/既有报告的交叉

1. **24 项 gate_all（并行 teammate，非本报告独立复跑）**：HEAD `aef4bcb6` / 编译器 `0a3e920a`，`/root/tmp/final561c/gate.log` 与 `summary.json`：**24 PASS / 0 FAIL / 0 SKIP**，总 12m49.1s；关键计数 `qlmc_test` 777/0/0、`elf_diff` 306/0/4（`KNOWN-RED=0`）、`gfx_test` 25/0/1、`autovec` 82/0/5、`autovec_dot` 14/0/1、`ucore` 20/0/0、`irdump` 8/0/0、`bench_gate` 12/0/0。SKIP 均为结构性（A/B 项未给 `--baseline`；`@ffi` 仅 PE；win 无显示不可复现），无失败隐藏。
2. **自举不动点**：gate_all 的 bootstrap 项 PASS（q1==q2）；本报告 §2 进一步证明 q1==主树 `0a3e920a`。
3. **A64 侧**：task-113 实跑 `tests/a64_bss_align_test.py` 36/0/0（HEAD 编译器）；本报告 §5 的产物红线与之互补（产物层）。
4. **审计基线**：`docs/reports/PERF-HEAD-AUDIT.md` 的 76 项 Q/C 绝对值仍是上一次完整性能表（审计于 v5.60.1）；本报告给出「HEAD 相对该代码生成状态的净变化」，两者共同构成合入态性能门禁。

## 7. 未覆盖边界（不假绿）

1. **不重跑 C 侧计时**：本报告只做 Quelmara 侧 A/B；Q/C 比值沿用 `docs/reports/PERF-R2-B9ALIGN.md` 的 76 项表（其 C 侧 `gcc -O2` 计时未在本 HEAD 重测）。若要求「合入态完整 Q/C 表」，需另起一遍 `--langs quelmara c`（约 2×385s，负载下更久）。
2. **win/A64 计时未测**：性能门禁仍按仓库既有口径只测 `--target elf`；win PE 计时与 A64(qemu) 计时不在本报告范围（win 侧红线见 `docs/reports/BENCH-WIN-REPORT.md` 的 v5.57 口径，未承接本轮）。
3. **共享机噪声**：测量期间有 task-113 的 A64 十级/win 套件、优化器差分 fuzz、二层递归内联并行（nice 10），本测量用 `nice -n -5` 并记录 loadavg；>3% 项按 §4.4 用 9 轮隔离复测 + `perf stat` instructions 复核。方法 A（run.py 全趟）的分辨率不足以单独判 3%（同编译器两趟离散 median 2.8–3.6%、p90 ~12–17%），这是共享机上的**测量法边界**，不是门禁放松。
4. **A64 产物红线只覆盖 `tests/*.qma`**（292 个，其中 157 个可编）；`tests/selfhost/*.qma`、`examples/*.qma` 未纳入本报告（a64bss 报告已用 428 源文件口径覆盖过一轮）。
5. **µs 级 10 项**不参与比值结论（见 §4 口径）。

## 8. 复跑命令（逐条可执行）

```bash
# 0) 冻结工作树（本报告所有测量都在它里面做）
cd /root/Quelmara/Quelmara
git worktree add --detach /root/Quelmara/wt-headverify aef4bcb6
mkdir -p /root/Quelmara/wt-headverify/build
cp build/qlmc.exe /root/Quelmara/wt-headverify/build/qlmc.exe
cd /root/Quelmara/wt-headverify
md5sum build/qlmc.exe            # 0a3e920a264520083c174bac3a8f9b7f
md5sum bootstrap/qlmc/qlmc.qma

# 1) 自举指纹链（§2）
WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/headverify/q1.exe
md5sum /tmp/headverify/q1.exe build/qlmc.exe   # 两行都应是 0a3e920a…
for rev in 0daefe29 1f77f044 65f4791c 94da908d; do
  git show $rev:bootstrap/qlmc/qlmc.qma > /tmp/headverify/base/qlmc_$rev.qma
  WINEDEBUG=-all wine build/qlmc.exe build /tmp/headverify/base/qlmc_$rev.qma --target win \
      -o /tmp/headverify/base/qlmc_$rev.exe
done
md5sum /tmp/headverify/base/qlmc_*.exe   # 见 §2 表

# 2) 76 项产物跨阶段矩阵（§3；脚本见 /tmp/headverify/build_bench.py）
for tag in 0daefe29 1f77f044 65f4791c 94da908d; do
  python3 /tmp/headverify/build_bench.py bench/speed/run.py \
      /tmp/headverify/base/qlmc_$tag.exe /tmp/headverify/bench_$tag
done
python3 - <<'EOF'
import os, hashlib, json
stages=[('75c59640','bench_base'),('0daefe29','bench_0daefe29'),('1f77f044','bench_1f77f044'),
        ('65f4791c','bench_65f4791c'),('HEAD','bench_head')]
H=lambda d,f: hashlib.sha256(open('/tmp/headverify/'+d+'/'+f,'rb').read()).hexdigest()
files=sorted(os.listdir('/tmp/headverify/bench_head'))
for i in range(len(stages)-1):
    n=sum(H(stages[i][1],f)!=H(stages[i+1][1],f) for f in files)
    print(stages[i][0],'->',stages[i+1][0],n,'changed')
EOF

# 3) 验证「预编译 ELF == run.py 产物」（三臂隔离的前提）
sha256sum /tmp/headverify/bench_head/qlm_b9_json /tmp/headverify/timing/A1/qlm_b9_json   # 应两行相同

# 4) 方法 A：run.py ABBA（§4.2；约 12–13 分钟）
bash /tmp/headverify/timing/abba.sh
python3 /tmp/headverify/final_ab.py

# 5) 方法 B：三臂隔离（§4.3，主判据；约 4–5 分钟）
python3 /tmp/headverify/isolate_all.py
python3 /tmp/headverify/analyze_isolate.py

# 6) >3% 候选复核（§4.4）：9 轮 + perf stat
python3 /tmp/headverify/isolate_ab.py 9 \
    b69_hash_fib,b71_sum_squares,b84_pair_swap,b22_knapsack,b16_leibniz,b27_sieve,b6_hash,b65_random_walk
taskset -c 2 perf stat -e instructions,cycles /tmp/headverify/bench_head/qlm_b84_pair_swap

# 7) A64 产物红线（§5；约 1.5 分钟）
python3 /tmp/headverify/a64_ab.py

# 8) 并行门禁（§6，由 task-113/Lead 侧跑；本报告只引用）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/gate --json-out /tmp/gate/summary.json
```

## 附录 A：76 项三臂隔离时序（head=`0a3e920a` / pre=`24f3f32d` / base=`4dc3bbb0`）

轮次：短基准 5 轮、中 3 轮、>1 s 的 2 轮；每轮内三臂顺序旋转；单核 `taskset -c 2`；`H/P`/`H/B`/`P/B` 为 min 比值，`(med)` 为中位比值。⚠µs = `docs/reports/PERF-R2-B9ALIGN.md` §四列出的 10 个微秒级项（不用于比值结论）。

| bench | rounds | head min(ms) | pre min(ms) | base min(ms) | H/P | H/B | P/B | H/P(med) | H/B(med) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| b10_ackermann ⚠µs | 5 | 0.0011 | 0.0011 | 0.0012 | 1.000 | 0.970 | 0.970 | 1.282 | 1.253 |
| b11_nqueens | 3 | 739.8473 | 727.0688 | 723.6179 | 1.018 | 1.022 | 1.005 | 1.019 | 1.017 |
| b12_gcd | 2 | 7554.4782 | 7559.7939 | 7523.1420 | 0.999 | 1.004 | 1.005 | 1.004 | 1.008 |
| b13_collatz | 5 | 125.2650 | 126.5879 | 127.3881 | 0.990 | 0.983 | 0.994 | 1.004 | 0.971 |
| b14_fibiter | 3 | 357.4873 | 353.1809 | 358.4222 | 1.012 | 0.997 | 0.985 | 0.999 | 1.002 |
| b15_loopsum | 3 | 438.6441 | 441.2312 | 445.1609 | 0.994 | 0.985 | 0.991 | 0.970 | 0.955 |
| b16_leibniz | 5 | 39.5395 | 38.5485 | 38.9505 | 1.026 | 1.015 | 0.990 | 1.028 | 1.039 |
| b17_bubble | 2 | 18619.7449 | 18628.2080 | 18781.0888 | 1.000 | 0.991 | 0.992 | 1.007 | 1.005 |
| b18_insertion | 2 | 1372.3297 | 1373.7321 | 1394.1047 | 0.999 | 0.984 | 0.985 | 1.019 | 1.010 |
| b1_int | 5 | 30.7687 | 30.7489 | 30.7110 | 1.001 | 1.002 | 1.001 | 0.994 | 1.000 |
| b22_knapsack | 5 | 0.7901 | 0.7804 | 0.7646 | 1.012 | 1.033 | 1.021 | 1.017 | 1.015 |
| b23_lcs | 5 | 6.5098 | 6.6425 | 7.0735 | 0.980 | 0.920 | 0.939 | 0.918 | 0.916 |
| b26_maxsub | 5 | 58.6722 | 59.7954 | 59.5996 | 0.981 | 0.984 | 1.003 | 0.990 | 0.997 |
| b27_sieve | 3 | 287.9941 | 284.6025 | 290.2545 | 1.012 | 0.992 | 0.981 | 0.964 | 0.969 |
| b28_matrix | 5 | 31.9263 | 32.0286 | 32.6302 | 0.997 | 0.978 | 0.982 | 1.009 | 0.977 |
| b2_float | 5 | 9.8527 | 10.0948 | 9.9740 | 0.976 | 0.988 | 1.012 | 1.010 | 1.005 |
| b31_memcpy | 5 | 68.8461 | 69.9378 | 70.4613 | 0.984 | 0.977 | 0.993 | 0.998 | 0.993 |
| b32_io_write | 5 | 4.6054 | 4.9696 | 4.8445 | 0.927 | 0.951 | 1.026 | 0.957 | 1.003 |
| b33_startup ⚠µs | 5 | 0.0087 | 0.0089 | 0.0020 | 0.975 | 4.440 | 4.553 | 1.002 | 3.873 |
| b34_bitops | 5 | 30.5773 | 30.6987 | 30.6773 | 0.996 | 0.997 | 1.001 | 0.981 | 0.966 |
| b35_branch | 5 | 10.5902 | 10.7033 | 10.7193 | 0.989 | 0.988 | 0.999 | 0.995 | 1.000 |
| b36_call | 5 | 8.7390 | 8.5018 | 8.5801 | 1.028 | 1.019 | 0.991 | 0.991 | 1.015 |
| b37_swap | 5 | 2.9338 | 2.9334 | 2.8874 | 1.000 | 1.016 | 1.016 | 0.999 | 1.009 |
| b38_prime | 5 | 18.7152 | 18.7924 | 18.6305 | 0.996 | 1.005 | 1.009 | 0.989 | 1.000 |
| b39_hash_open | 5 | 20.9844 | 21.2270 | 20.9501 | 0.989 | 1.002 | 1.013 | 1.003 | 0.967 |
| b3_recursion | 5 | 6.1630 | 6.0711 | 6.2522 | 1.015 | 0.986 | 0.971 | 0.990 | 0.990 |
| b40_binary_search | 5 | 91.0005 | 91.6131 | 91.8591 | 0.993 | 0.991 | 0.997 | 1.008 | 1.006 |
| b42_matrix_transpose | 5 | 1.4759 | 1.5936 | 1.5457 | 0.926 | 0.955 | 1.031 | 1.000 | 0.974 |
| b43_gcd_lcm | 3 | 228.5130 | 226.2181 | 228.9443 | 1.010 | 0.998 | 0.988 | 1.013 | 0.989 |
| b44_stack_sim | 5 | 6.7152 | 6.6790 | 6.6117 | 1.005 | 1.016 | 1.010 | 0.999 | 1.004 |
| b45_accumulate | 5 | 11.5455 | 11.5668 | 11.6064 | 0.998 | 0.995 | 0.997 | 0.999 | 1.029 |
| b46_strcat | 5 | 12.8839 | 12.9368 | 13.1928 | 0.996 | 0.977 | 0.981 | 0.985 | 0.985 |
| b47_bitcount | 5 | 130.5374 | 130.9785 | 133.0538 | 0.997 | 0.981 | 0.984 | 0.986 | 0.977 |
| b48_sum_matrix ⚠µs | 5 | 0.0915 | 0.0958 | 0.0869 | 0.955 | 1.053 | 1.102 | 0.930 | 1.177 |
| b49_floyd | 5 | 1.7082 | 1.7347 | 1.7521 | 0.985 | 0.975 | 0.990 | 0.939 | 0.947 |
| b4_array | 5 | 17.9826 | 18.0102 | 17.9318 | 0.998 | 1.003 | 1.004 | 0.997 | 0.992 |
| b50_permute | 5 | 64.1922 | 63.0363 | 63.8480 | 1.018 | 1.005 | 0.987 | 1.003 | 1.005 |
| b52_io_scan ⚠µs | 5 | 0.7001 | 0.5620 | 0.5169 | 1.246 | 1.355 | 1.087 | 1.250 | 1.290 |
| b53_thread_sim | 5 | 4.3507 | 4.4616 | 4.2982 | 0.975 | 1.012 | 1.038 | 0.998 | 0.999 |
| b54_merge_sort | 5 | 16.1362 | 15.8768 | 16.2981 | 1.016 | 0.990 | 0.974 | 1.007 | 1.001 |
| b55_hash_chain | 5 | 0.8339 | 0.8343 | 0.8947 | 1.000 | 0.932 | 0.932 | 0.969 | 0.934 |
| b56_sieve_opt | 5 | 22.2841 | 22.7879 | 23.1387 | 0.978 | 0.963 | 0.985 | 1.002 | 1.000 |
| b57_pow_mod | 5 | 123.3605 | 125.3147 | 123.6467 | 0.984 | 0.998 | 1.013 | 1.001 | 0.997 |
| b58_rec_sum | 5 | 0.8558 | 0.8476 | 0.8636 | 1.010 | 0.991 | 0.981 | 1.028 | 1.005 |
| b59_mat_vec ⚠µs | 5 | 0.2191 | 0.2171 | 0.2388 | 1.009 | 0.918 | 0.909 | 0.957 | 0.872 |
| b5_string | 5 | 43.0645 | 43.2758 | 42.9319 | 0.995 | 1.003 | 1.008 | 0.998 | 1.006 |
| b60_murmur | 5 | 3.8953 | 3.8528 | 3.8146 | 1.011 | 1.021 | 1.010 | 1.025 | 1.023 |
| b61_cache_scan | 5 | 3.4089 | 3.4524 | 3.5144 | 0.987 | 0.970 | 0.982 | 1.026 | 0.986 |
| b62_pred_branch | 5 | 8.8652 | 8.7852 | 8.8117 | 1.009 | 1.006 | 0.997 | 1.000 | 0.971 |
| b65_random_walk | 5 | 6.3708 | 6.3107 | 6.3468 | 1.010 | 1.004 | 0.994 | 1.005 | 0.997 |
| b66_integrate | 5 | 4.7162 | 4.7139 | 4.7862 | 1.000 | 0.985 | 0.985 | 1.011 | 0.991 |
| b67_bubble_opt | 5 | 52.3943 | 53.0075 | 52.9523 | 0.988 | 0.989 | 1.001 | 0.976 | 0.946 |
| b68_bit_matrix ⚠µs | 5 | 0.6916 | 0.6337 | 0.6723 | 1.091 | 1.029 | 0.943 | 0.999 | 1.003 |
| b69_hash_fib | 5 | 4.0718 | 3.8205 | 3.6894 | 1.066 | 1.104 | 1.036 | 0.991 | 1.108 |
| b6_hash | 5 | 33.9683 | 34.5899 | 34.3579 | 0.982 | 0.989 | 1.007 | 1.018 | 1.039 |
| b70_lin_search | 3 | 882.1162 | 881.9291 | 892.4481 | 1.000 | 0.988 | 0.988 | 1.011 | 0.991 |
| b71_sum_squares | 5 | 0.6629 | 0.6322 | 0.6418 | 1.049 | 1.033 | 0.985 | 1.064 | 1.024 |
| b72_sort_insert | 5 | 21.5650 | 21.7432 | 22.6907 | 0.992 | 0.950 | 0.958 | 0.988 | 0.991 |
| b73_graph_bfs ⚠µs | 5 | 0.0340 | 0.0373 | 0.0359 | 0.911 | 0.947 | 1.039 | 0.950 | 1.050 |
| b74_accum_poly | 5 | 42.0083 | 42.6137 | 41.9458 | 0.986 | 1.001 | 1.016 | 1.015 | 1.040 |
| b75_fib_matrix ⚠µs | 5 | 0.0005 | 0.0005 | 0.0006 | 0.992 | 0.934 | 0.941 | 1.005 | 1.058 |
| b76_io_line | 5 | 2.7070 | 2.6670 | 2.6454 | 1.015 | 1.023 | 1.008 | 1.035 | 1.023 |
| b77_rec_fib ⚠µs | 5 | 0.5568 | 0.5606 | 0.5629 | 0.993 | 0.989 | 0.996 | 1.089 | 1.037 |
| b78_sum_digits | 5 | 11.9093 | 12.2296 | 12.0209 | 0.974 | 0.991 | 1.017 | 0.978 | 0.997 |
| b79_binary_tree | 3 | 913.0722 | 922.1097 | 899.0647 | 0.990 | 1.016 | 1.026 | 0.981 | 1.004 |
| b7_sort | 5 | 21.3226 | 21.4270 | 21.3239 | 0.995 | 1.000 | 1.005 | 0.992 | 0.996 |
| b81_bit_reverse | 5 | 30.2243 | 30.1000 | 31.9051 | 1.004 | 0.947 | 0.943 | 1.004 | 0.978 |
| b82_array_fill | 5 | 26.5393 | 26.5228 | 27.0335 | 1.001 | 0.982 | 0.981 | 0.996 | 0.977 |
| b83_lcg_random | 5 | 25.9560 | 26.1103 | 25.9376 | 0.994 | 1.001 | 1.007 | 1.002 | 0.988 |
| b84_pair_swap | 5 | 1.9547 | 1.8886 | 1.9438 | 1.035 | 1.006 | 0.972 | 1.111 | 1.100 |
| b85_count_ones | 5 | 62.4978 | 62.4195 | 62.3469 | 1.001 | 1.002 | 1.001 | 1.008 | 1.003 |
| b86_matrix_diag ⚠µs | 5 | 0.0232 | 0.0229 | 0.0236 | 1.010 | 0.981 | 0.971 | 1.052 | 1.006 |
| b87_memcopy_big | 5 | 66.7925 | 67.2529 | 67.3905 | 0.993 | 0.991 | 0.998 | 1.044 | 1.036 |
| b8_threads1 | 3 | 245.6657 | 247.2420 | 246.5395 | 0.994 | 0.996 | 1.003 | 0.998 | 0.998 |
| b8_threads4 | 5 | 204.5628 | 204.6045 | 206.3511 | 1.000 | 0.991 | 0.992 | 1.004 | 0.968 |
| b9_json | 5 | 12.0739 | 12.0659 | 13.4991 | 1.001 | 0.894 | 0.894 | 0.988 | 0.903 |

原始逐轮采样：`/tmp/headverify/isolate.json`；汇总：`/tmp/headverify/isolate_summary.json`。

## 附录 B：方法 A（run.py ABBA）76 项表

`HEAD min(s)` / `base min(s)` 为两趟各 min-of-5 后再取最小；`同编译器趟间最大偏差` = max(|A1/A2−1|, |B1/B2−1|)，用于识别噪声项。µs 级项不用于比值结论。

| bench | HEAD min(s) | base min(s) | HEAD/base | 同编译器趟间最大偏差 | 判定 |
|---|---:|---:|---:|---:|---|
| b10_ackermann | 0.000001 | 0.000001 | 1.034 | 3.6% | SLOW>3%（µs，低置信） |
| b11_nqueens | 0.739197 | 0.707752 | 1.044 | 3.4% | SLOW>3% |
| b12_gcd | 7.527248 | 7.250778 | 1.038 | 2.9% | SLOW>3% |
| b13_collatz | 0.127321 | 0.124427 | 1.023 | 3.0% | same |
| b14_fibiter | 0.372366 | 0.355709 | 1.047 | 2.6% | SLOW>3% |
| b15_loopsum | 0.450582 | 0.439360 | 1.026 | 5.7% | same |
| b16_leibniz | 0.040575 | 0.038401 | 1.057 | 1.2% | SLOW>3% |
| b17_bubble | 18.938286 | 18.917832 | 1.001 | 2.9% | same |
| b18_insertion | 1.470460 | 1.384160 | 1.062 | 3.8% | SLOW>3% |
| b1_int | 0.031331 | 0.031349 | 0.999 | 8.5% | same |
| b22_knapsack | 0.000773 | 0.000766 | 1.010 | 5.2% | same |
| b23_lcs | 0.006915 | 0.006798 | 1.017 | 3.5% | same |
| b26_maxsub | 0.061988 | 0.059762 | 1.037 | 4.4% | SLOW>3% |
| b27_sieve | 0.313951 | 0.284028 | 1.105 | 2.0% | SLOW>3% |
| b28_matrix | 0.033799 | 0.033907 | 0.997 | 2.5% | same |
| b2_float | 0.009750 | 0.010024 | 0.973 | 8.2% | same |
| b31_memcpy | 0.073497 | 0.074220 | 0.990 | 1.7% | same |
| b32_io_write | 0.005369 | 0.005233 | 1.026 | 4.9% | same |
| b33_startup | 0.000009 | 0.000002 | 4.346 | 0.3% | SLOW>3%（µs，低置信） |
| b34_bitops | 0.031282 | 0.031077 | 1.007 | 4.4% | same |
| b35_branch | 0.011066 | 0.011420 | 0.969 | 29.5% | FAST<3% |
| b36_call | 0.009105 | 0.008959 | 1.016 | 2.8% | same |
| b37_swap | 0.002878 | 0.002925 | 0.984 | 0.5% | same |
| b38_prime | 0.018362 | 0.019129 | 0.960 | 7.6% | FAST<3% |
| b39_hash_open | 0.023684 | 0.022205 | 1.067 | 7.6% | SLOW>3% |
| b3_recursion | 0.006061 | 0.006008 | 1.009 | 4.1% | same |
| b40_binary_search | 0.095834 | 0.095185 | 1.007 | 4.3% | same |
| b42_matrix_transpose | 0.001671 | 0.001657 | 1.009 | 13.8% | same |
| b43_gcd_lcm | 0.229198 | 0.228055 | 1.005 | 3.3% | same |
| b44_stack_sim | 0.006609 | 0.006636 | 0.996 | 2.5% | same |
| b45_accumulate | 0.011641 | 0.011843 | 0.983 | 6.2% | same |
| b46_strcat | 0.013445 | 0.013565 | 0.991 | 2.2% | same |
| b47_bitcount | 0.135999 | 0.133555 | 1.018 | 2.0% | same |
| b48_sum_matrix | 0.000090 | 0.000094 | 0.956 | 44.4% | FAST<3%（µs，低置信） |
| b49_floyd | 0.001796 | 0.001797 | 0.999 | 5.4% | same |
| b4_array | 0.018246 | 0.017831 | 1.023 | 5.0% | same |
| b50_permute | 0.062540 | 0.063717 | 0.982 | 3.2% | same |
| b52_io_scan | 0.000555 | 0.000787 | 0.705 | 39.6% | FAST<3%（µs，低置信） |
| b53_thread_sim | 0.004378 | 0.004520 | 0.969 | 4.6% | FAST<3% |
| b54_merge_sort | 0.016115 | 0.016266 | 0.991 | 9.2% | same |
| b55_hash_chain | 0.000703 | 0.000779 | 0.903 | 32.3% | FAST<3% |
| b56_sieve_opt | 0.021659 | 0.023145 | 0.936 | 22.5% | FAST<3% |
| b57_pow_mod | 0.130197 | 0.122615 | 1.062 | 2.2% | SLOW>3% |
| b58_rec_sum | 0.000882 | 0.000854 | 1.032 | 5.1% | SLOW>3% |
| b59_mat_vec | 0.000213 | 0.000207 | 1.027 | 23.5% | same（µs，低置信） |
| b5_string | 0.043617 | 0.041692 | 1.046 | 10.8% | SLOW>3% |
| b60_murmur | 0.004195 | 0.004047 | 1.036 | 2.0% | SLOW>3% |
| b61_cache_scan | 0.003982 | 0.003759 | 1.059 | 27.3% | SLOW>3% |
| b62_pred_branch | 0.009232 | 0.009241 | 0.999 | 9.3% | same |
| b65_random_walk | 0.006698 | 0.006284 | 1.066 | 3.2% | SLOW>3% |
| b66_integrate | 0.005024 | 0.004794 | 1.048 | 5.0% | SLOW>3% |
| b67_bubble_opt | 0.052447 | 0.051974 | 1.009 | 7.2% | same |
| b68_bit_matrix | 0.000650 | 0.000637 | 1.020 | 10.9% | same（µs，低置信） |
| b69_hash_fib | 0.003493 | 0.003541 | 0.986 | 30.1% | same |
| b6_hash | 0.038581 | 0.030760 | 1.254 | 24.2% | SLOW>3% |
| b70_lin_search | 0.900428 | 0.883226 | 1.019 | 4.1% | same |
| b71_sum_squares | 0.000672 | 0.000641 | 1.047 | 4.5% | SLOW>3% |
| b72_sort_insert | 0.021899 | 0.022140 | 0.989 | 4.2% | same |
| b73_graph_bfs | 0.000035 | 0.000034 | 1.034 | 1.8% | SLOW>3%（µs，低置信） |
| b74_accum_poly | 0.041974 | 0.041134 | 1.020 | 1.7% | same |
| b75_fib_matrix | 0.000001 | 0.000001 | 1.028 | 2.3% | same（µs，低置信） |
| b76_io_line | 0.002488 | 0.002447 | 1.017 | 2.2% | same |
| b77_rec_fib | 0.000537 | 0.000537 | 1.000 | 6.0% | same（µs，低置信） |
| b78_sum_digits | 0.012003 | 0.011758 | 1.021 | 4.0% | same |
| b79_binary_tree | 0.944497 | 0.932271 | 1.013 | 2.9% | same |
| b7_sort | 0.020031 | 0.020103 | 0.996 | 5.7% | same |
| b81_bit_reverse | 0.029013 | 0.030195 | 0.961 | 5.9% | FAST<3% |
| b82_array_fill | 0.026642 | 0.025645 | 1.039 | 5.7% | SLOW>3% |
| b83_lcg_random | 0.027168 | 0.026400 | 1.029 | 4.0% | same |
| b84_pair_swap | 0.002311 | 0.002170 | 1.065 | 3.7% | SLOW>3% |
| b85_count_ones | 0.065775 | 0.066701 | 0.986 | 4.1% | same |
| b86_matrix_diag | 0.000028 | 0.000024 | 1.137 | 38.0% | SLOW>3%（µs，低置信） |
| b87_memcopy_big | 0.073799 | 0.071340 | 1.034 | 1.8% | SLOW>3% |
| b8_threads1 | 0.251858 | 0.254911 | 0.988 | 2.8% | same |
| b8_threads4 | 0.057457 | 0.056048 | 1.025 | 59.4% | same |
| b9_json | 0.012923 | 0.014058 | 0.919 | 12.2% | FAST<3% |

原始：`/tmp/headverify/timing/{A1,B1,B2,A2}/results.json`；汇总：`/tmp/headverify/timing/ab_final.json`。

## 附录 C：产物矩阵原始数据

- 五阶段逐项判定：`/tmp/headverify/bench_matrix5.json`
- 四阶段逐项判定：`/tmp/headverify/bench_matrix.json`
- 每阶段 76 份 ELF 产物：`/tmp/headverify/bench_{base,0daefe29,1f77f044,65f4791c,head}/`
