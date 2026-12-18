# PERF-BASELINE-V653 —— v5.65.3 性能基线重锚（78 个基准，b3/b77 改 algorithmic）

> 任务：task-32（分支 `perfbase`，从 `c281877b` 起）。目标锚：「性能向 C 持平 / 性能回归门禁」。
> 本文所有测量数字都来自本机实跑（命令与原始日志在正文与 `/tmp/perfbase/` 留档），
> 没有任何手写读数。冻结文件：`bench/perf_vs_c_baseline.json`。

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 口径 | `b3_recursion` / `b77_rec_fib` 标为 **algorithmic**：退出 Δratio / 中位 / 几何 / Top-15 / 噪声统计，仍做编译、运行、两侧校验和、退出码检查；`--only` 仍可单独跑 |
| 补位基准 | 新增 `b88_tree_recwalk`（二叉树后序遍历，120 万节点 × 10 轮；C 侧 44.96 ms）与 `b89_grid_recursion`（二维网格路径计数 12×12；C 侧 3.52 ms） |
| 新基线 | **78 项**；qlmc md5 `ddf3c9b0ec9a4b3b647e1354def68bcb` / sha256 `21ccaf27937d8e2cfb762fc199ddb5bc615b81e04edeebcc222429f8144339b1` / 1,965,568 B；gcc 15.2.0；生成时间 `2026-12-18T13:42:31Z` |
| 重冻窗口 | 起跑 loadavg `3.06 3.72 3.62`；两趟各 378.7 s / 377.2 s；76 个非 algorithmic 项两趟漂移 中位 2.83% / p90 12.32%（噪声闸 ≤20% 通过） |
| 新基准稳定性 | C 耗时均 ≥1 ms；两趟漂移 `b88` 5.02%、`b89` 5.43%（均 ≤10%）；两侧 stdout 校验和逐字节一致 |
| 门禁验收 | 两次独立窗口都 `PERF_GATE: PASS`（退出码 0）：total=**78**、fail=**0**、size_fail=**0**、algorithmic=2；正式证据那跑为 ok=73 / improved=2 / suspect=1（`b39_hash_open` +14.1%，10–20% 带内、复测 4 趟仍同值 → 有结论的 SUSPECT，不 FAIL）；b3/b77 在报告里单列排除理由 |
| 自检 | 自测：26 条断言全部 PASS；人为劣化 b88 后门禁 FAIL 并点名 `b88_tree_recwalk`（退出码 1，主跑 Δ +35.5%、复测合并 +40.5%） |
| 旧基线归档 | 76 项旧基线 sha256 `8f4c1fb170e918bcf55a997611981de762912fd8f8beed583a17749811fdd4ba`；git 历史 `c281877b:bench/perf_vs_c_baseline.json` 即原件，另有 `/tmp/perfbase/perf_vs_c_baseline_old76_45ceb22b.json` 副本 |
| 既有 76 项 | 源码/配置一行未改：`bench/speed/{quelmara,c}` 相对 `c281877b` **只有 4 个新增文件**（b88/b89 各两份），`Quelmara.toml` 零改动 |

---

## 1. 为什么必须改口径：b3/b77 的 Q/C 比值已经失去跨语言意义

v5.65.3 的 binrec c==1 DP 化把 fib 形自递归从指数递归降成 O(n) 双累加器，
两个基准的绝对耗时和比值发生了**算法级**变化（见 `docs/reports/BINREC-DP-REPORT.md`）：

| 基准 | 旧基线 Q（v5.64.1 编译器） | v5.65.3 Q（ddf3c9b0） | 旧基线 Q/C | 新基线 Q/C（仅供参考） |
|---|---:|---:|---:|---:|
| `b3_recursion` | 5.229 ms | **206 ns** | 2.122× | 0.000081× |
| `b77_rec_fib` | 485 µs | **206 ns** | 2.112× | 0.000846× |

三条数字理由：

1. **比值方向反了**：这两项的分子已经是 O(1) 量级（一次 DP 循环），分母 C 侧
   仍是朴素递归（2.54 ms / 0.244 ms）。Q/C 从 2.1× 变成 0.0001× 不是"代码生成
   变强"，而是**算法复杂度不同**；继续参与门禁只会每次报 −99.99% 的假"改善"。
2. **会污染统计**：中位/几何均值/Top-15/噪声 p90 都是跨项汇总。把一个 0.0001×
   的项和中位数 1.07× 的表混在一起，汇总值不再代表"编译器差距"；它的两趟
   漂移（12.5% / 9.4%）还会掩盖真实回归项的噪声。
3. **掩盖真实差距**：真正要守的"递归代码生成"这条线（每调用序言/传参/返回、
   子调用 + 访存混合）在 b3/b77 上已经不存在了，必须另设基准补位（§2）。

### 1.1 落地方式（语料层唯一来源）

`bench/speed/run.py` 增加语料元数据表：

```python
ALGORITHMIC = {
    "b3_recursion": "binrec c==1 DP 化：O(2^n)→O(n)，调用数 0；Q/C 无跨语言意义",
    "b77_rec_fib":   "binrec c==1 DP 化：O(2^n)→O(n)，调用数 0；Q/C 无跨语言意义",
}
```

- `perf_vs_c.py`：`load_run_corpus()` 从 run.py 读 `(BENCHES, ALGORITHMIC)`；行上标
  `algorithmic`；`summarize()` / 向量化探测 / Top-15 / 附录统计全部排除；报告第二节
  单列"algorithmic 项（不参与比值）"并给理由，全表里比值加括号、状态写
  `algorithmic（不计比值）`；`--only b3_recursion` 仍可单独跑（只展示原始耗时）。
- `perf_gate.py`：判据里把 algorithmic 项从 Δratio / 复测 / 噪声标尺 / 产物体积阈值
  中排除；**校验和 / 编译失败 / 缺项 / 退出码仍是硬失败**（段 18b 自测：校验和
  不一致 → FATAL）。结果 JSON 的 `counts.total` 仍计 78，`counts.algorithmic`=2，
  algorithmic 行的 `delta_pct` 为 `null` 并带排除理由，报告单列"排除项"。
- 基线文件：顶层 `algorithmic` 记录项名与理由，行上 `algorithmic: true`；
  `integrity.sha256` 覆盖这些字段（改口径与改数字一样会触发 fail-fast）。

---

## 2. 非 fib 递归补位基准（新增 2 项）

### 2.1 设计约束

- 避开已被 DP 化的 fib 形状：**不能**是 `f(n-c)+f(n-c-1)`（单参数、相邻两项）。
- 覆盖两类递归：① 子调用 + 访存混合的树遍历；② 二维递归（两个独立下标的
  双递归，gcc 与 qlmc 都无法折成闭式/DP）。
- C 侧耗时 ≥1 ms（避免 µs 级无意义比值）；两侧 stdout 校验和逐字节一致；
  程序自报 `T` + 纳秒，与 `bench/speed/run.py` 既有协议完全同口径。
- C 侧不加 `__asm__` 屏障也能让 `gcc -O2` 保留递归：两个子调用都在非尾位置，
  求和无法被折叠。

### 2.2 两个基准的实测（新基线，v5.65.3 编译器）

| 基准 | 说明 | 递归调用量/轮 | C 合并耗时 | Q 合并耗时 | Q/C | 两侧校验和 | 两趟漂移 |
|---|---|---|---:|---:|---:|---:|---:|
| `b88_tree_recwalk` | 堆形完全二叉树后序遍历，left/right/val 三列平铺；计时区内固定 10 轮 | 2×120 万次/轮 | **44.962 ms** | 129.173 ms | 2.873× | `60000010` | **5.02%** |
| `b89_grid_recursion` | `paths(12,12)`：`paths(r-1,c)+paths(r,c-1)`，无记忆化 | 约 270 万次 | **3.516 ms** | 10.838 ms | 3.082× | `2704156` | **5.43%** |

两趟漂移都 ≤10%，C 耗时都 ≥1 ms；`b88` 的 10 轮计时区设计是为了把共享机
调度瞬态摊薄——第一版设计（80 万节点 × 1 轮，C 2.84 ms）实测两趟漂移
15.5%，按验收口径不合格，已弃用（弃用基线副本
`/tmp/perfbase/perf_vs_c_baseline_78_attempt1.json`，sha256 `b93db288…`）。

### 2.3 源码与协议

- `bench/speed/quelmara/b88_tree_recwalk.qma` ↔ `bench/speed/c/b88_tree_recwalk.c`
  （逐行对应：同样的 2i+1/2i+2 建树、同样的后序递归、同样的 10 轮计时区）
- `bench/speed/quelmara/b89_grid_recursion.qma` ↔ `bench/speed/c/b89_grid_recursion.c`
- 两侧都在计时区外建数据、计时区内只跑递归、之后 `print(结果) / T / ns`；
  C 侧走 `bench.h` 的 `T0()/T1()/TPRINT()`，与其余 76 项同一时钟与打印协议。
- 已登记进 `bench/speed/run.py::BENCHES`（顺序在 b26_maxsub 之后），
  `run.py --only b88_tree_recwalk b89_grid_recursion` 可独立复跑。

---

## 3. 重冻证据（`perf_gate.py --update`）

### 3.1 身份与环境

| 项 | 值 |
|---|---|
| 命令 | `python3 tools/dev/perf_gate.py --update --qlmc build/qlmc.exe --out /tmp/perfbase/update2 --baseline bench/perf_vs_c_baseline.json` |
| 编译器 | `build/qlmc.exe`：md5 `ddf3c9b0ec9a4b3b647e1354def68bcb`，sha256 `21ccaf27937d8e2cfb762fc199ddb5bc615b81e04edeebcc222429f8144339b1`，1,965,568 B（与 v5.65.3 发布编译器一致） |
| 机器 | Linux x86_64 / Intel Xeon D-1581 @ 1.80GHz / 24 核 / 9,933 MB |
| gcc | `gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0`，命令 `gcc -O2` |
| 起跑 loadavg | `3.0649 3.7153 3.6221`（1/5/15 分钟） |
| 协议 | 2 趟 × min-of-5；每趟 `bench/speed/run.py --langs quelmara c --require-complete --no-bounds-check`；合并值 = 两趟各自最小值再取最小 |
| 耗时 | 趟1 378.68 s、趟2 377.20 s |
| 生成时间 | `2026-12-18T13:42:31Z` |
| 基线文件 | 112,513 B，文件 sha256 `4afdb2a076fbc5ffa03c98fc67741b5cd379f1fa4299b1ebb89a1ed5dd601d13`；`integrity.sha256` `f148364addd2b5287c2696af4db9cb1e780326d151c8f3a29663c0c7af5b19dc` |

### 3.2 基线的 protocol 与 provenance（都在文件内，不靠本文转述）

- `protocol`：passes=2、reps=5、aggregate=min-of-min、c_compiler=`gcc -O2`、
  bounds_check=关、vec_probe=0；`thresholds` 记默认判定阈值。
- `noise`：n=76（algorithmic 项不计入）、drift_median 2.83%、drift_p90 12.32%、
  drift_max 39.06%（`b52_io_scan`，µs 级项）。
- `provenance`：测量 summary `/tmp/perfbase/update2/summary.json`
  （sha256 `6c57bb7a35db82df758520c4db5d069ca610c4897be89676448227a8b3071a8e`），
  两趟 results.json sha256 `228f2107…` / `d6fc59be…`，pass_elapsed_s [378.679, 377.197]。
- `env.git`：commit `0d917237`（分支 `perfbase`）+ 3 个待提交文件；这 3 个文件
  即本次新增/修改的 `b88` 源码与基线本身，随后提交为 `79210e7a`，内容与测量时一致。
- 每项原始值：`rows.< bench >` 内保留 `q_pass`/`c_pass` 各趟 `best_ns` + `rounds_ns`
  （5 轮原始值）+ `checksum` + `ratio`/`ratio_pass`/`drift` + `q_artifact_bytes`。

### 3.3 旧基线如何归档

- 旧基线 = 76 项、生成 `2026-12-18T02:53:13Z`、编译器 md5 `45ceb22b`
  （v5.64.1 发布编译器，见 `docs/reports/V651-RELEASE-GATE.md` §4），
  文件 sha256 `8f4c1fb170e918bcf55a997611981de762912fd8f8beed583a17749811fdd4ba`。
- **权威归档 = git 历史**：`git show c281877b:bench/perf_vs_c_baseline.json`
  可逐字节取回；本次重冻提交 `79210e7a` 的父提交即 `c281877b`。
- 现场副本：`/tmp/perfbase/perf_vs_c_baseline_old76_45ceb22b.json`（与 git 原件同 sha256）。
- 为什么不把旧文件留在 `bench/`：`perf_gate.py` 只认 `--baseline` 指定的一份；
  把旧基线并列入库会让"当前参照系"产生歧义。需要对照时从 git/报告取，不看第二名。

---

## 4. 验收：门禁对冻结基线全绿

验收命令（在 `wt-perfbase`、commit `79210e7a` 上实跑；两次独立窗口）：

```bash
python3 tools/dev/perf_gate.py \
    --baseline bench/perf_vs_c_baseline.json \
    --qlmc build/qlmc.exe \
    --json-out /tmp/perfbase/summary.json
```

第一次（有并发门禁，`/tmp/perfbase/accept.log`）与第二次（空载窗口，
`/tmp/perfbase/accept2/`）都是 **PASS / 退出码 0**；第二次保留完整两趟原始
`results.json`、重测目录与运行报告，作为本节的正式证据：

| 项 | 第一次（13:43Z，有并发） | 第二次（14:06Z，空载，正式证据） |
|---|---|---|
| 结论 / 退出码 | **PASS / 0** | **PASS / 0** |
| 起跑 loadavg | `2.65 3.33 3.52`（另一 agent 的 gate_all 同段运行） | `2.13 2.39 2.93` |
| 测量耗时 | 966.5 s | 1064.7 s（趟1 537.4 s / 趟2 527.1 s） |
| 两趟漂移 | 中位 2.53% / p90 **8.63%** / 最大 21.43% | 中位 1.38% / p90 **8.38%** / 最大 83.67%（µs 级 b52） |
| 计数 | total=78、ok=74、improved=2、suspect=**0**、fail=**0**、size_fail=**0**、algorithmic=2 | total=**78**、ok=73、improved=2、suspect=**1**、fail=**0**、undecided=0、size_fail=**0**、retested=1、algorithmic=**2**、env_noisy=0 |
| 存疑结论 | 无 | `b39_hash_open`：基线 0.73×→本次 0.84×，Δ +14.1%，复测合并 4 趟仍 +14.1%（漂移 13.8%）→ **10–20% 带内，SUSPECT 不 FAIL**（单项复测 5.69%，主跑的高值未回落，按口径保留存疑） |
| 改善 | b10_ackermann −11.2%、b69_hash_fib −10.3% | b86_matrix_diag −30.4%、b52_io_scan −18.2%（两项本次漂移 36%，方向不作结论；b86 是已知伪影，见 §5） |
| 体积 | 571,124 B，Δ 0.00%，逐项超阈值 0 | 571,124 B，Δ 0.00%，逐项超阈值 0 |
| 新基准 | — | b88 Q/C 2.9008×、两趟漂移 **0.59%**；b89 Q/C 3.2016×、漂移 **1.09%**；C 分别 43.20 ms / 3.37 ms，校验和 `60000010` / `2704156` |
| algorithmic 排除 | b3/b77 单列，Delta `—`，理由同 §1；校验和一致（832040 / 75025） | 同左；`counts.algorithmic=2`，两者不在 Δratio 判定里 |

原始证据：`/tmp/perfbase/accept.log` + `/tmp/perfbase/summary.json`
（sha256 `90b3b07e5bb13cc3b0099b919838d09336094aa6abcf39aeed7d6e663d6d3754`，第一次）；
`/tmp/perfbase/accept2.log` + `/tmp/perfbase/summary2.json`
（sha256 `cc7e284bca060eebecdb94806caccddb8a081b64e4c6a5cbb224c634512abf3d`）、
`/tmp/perfbase/accept2/{pass1,pass2}/results.json`、`/tmp/perfbase/accept2/PERF-GATE-RUN.md`
（第二次）。第一次的 worktree 内 `build/perf_gate/` 是忽略目录，后来被单项自检覆盖，
因此不拿它当证据；重冻的原始两趟数据在 `/tmp/perfbase/update2/`。

`--only b3_recursion` 单独跑（同一冻结基线）也是 PASS（退出码 0，
`total=1 algorithmic=1 ok=0 fail=0`），说明 algorithmic 标记不阻塞单项调试。

---

## 5. 新旧基线逐项对比（algorithmic 项除外）

### 5.1 汇总

| 指标 | 旧基线（76 项，v5.64.1 编译器 `45ceb22b`） | 新基线（78 项，v5.65.3 编译器 `ddf3c9b0`） |
|---|---:|---:|
| 参与比值的项 | 74（排除 b3/b77 algorithmic 项） | 76（排除 b3/b77） |
| 比值中位 | 1.0642× | 1.0732× |
| 比值几何均值 | 1.0480× | 1.0512× |
| ≤1.10× | 41 项 | 45 项 |
| >2× | 1 项 | 2 项（新增的 b88/b89） |
| 最大缺口 | 3.7838× | 3.0824×（`b89_grid_recursion`） |

74 个共同项（新旧都有、未标 algorithmic）的逐项 Δratio 分布：

- 60/74 在 ±5% 内、66/74 在 ±10% 内、72/74 在 ±20% 内；
- 10–20% 带 6 项：`b48_sum_matrix` −17.8%、`b23_lcs` −17.3%、
  `b61_cache_scan` −11.4%、`b39_hash_open` −11.1%、
  `b42_matrix_transpose` +11.4%、`b55_hash_chain` +12.4%；
- >20% 只有 2 项：`b33_startup` −75.5%、`b86_matrix_diag` +22.7%。

**这些差异不是同一身份编译器之间的纯噪声**：旧基线是 v5.64.1 编译器 `45ceb22b`
（v5.65.0 发版时重锚），新基线是 v5.65.3 `ddf3c9b0`，中间合入了 v5.65.1/v5.65.2
的 x86 改动（r2vuln 修复、NN-NESTED-IVAR、binrec/OP_BINI 等）。逐项归因：

- `b33_startup` −75.5%（3.78×→0.93×）：与 `V651-RELEASE-GATE.md` §4 记录的
  "b33 −75.2%（3.78×→0.94×）" 同一方向同一量级；该项 C 只有 2.1 µs，
  属 µs 级项，`perf_gate` 对它本就采用 50% 的抬升门限。
- `b23_lcs` −17.3%（1.886×→1.559×）：与 V651 记录的 −16.2%（1.89→1.58）
  一致，对应 NN-NESTED-IVAR 的无符号取模/嵌套归纳变量修复。
- `b48_sum_matrix` −17.8%、`b61_cache_scan` −11.4%：与 V651 的 −16.2%/−15.4%
  同向（v5.59 自动向量化 v3 的后续收口）。
- `b86_matrix_diag` +22.7%：**已知测量伪影**，不是编译器回归。证据见
  `docs/reports/B86-REGRESSION-REPORT.md`：用与冻结基线**同一份字节**的编译器
  自对拍，按门禁协议 --only 复跑 5 次得到 Δratio −11.0%…+25.8%，+25.8% 已复现
  +26.9% 量级；A/A 噪底 ±3–5%，热循环 48 B/9 条指令逐字节相同。
- `b42_matrix_transpose` +11.4%：V651/V652 连续记录为存疑项（基线/本次漂移
  10–17%），属微秒-毫秒边界的高漂移项，本次未把它当因果。
- `b86_matrix_diag` 在新基线里的 1.638× 本身就落在该基准的 A/A 噪底里（任务 33
  用冻结编译器自对拍得到 −11.0%…+25.8%），所以第二次验收跑它显示 −30.4% 并带
  36% 漂移，同样不能当改善。门禁对它的真实回归判定要等 task-39 的 self-control
  机制增强；本次重冻不手改这一项的数字，避免"为了让 b86 好看"而改基线。
- `b39_hash_open` 在第二次验收跑里 +14.1%（SUSPECT，复测合并 4 趟仍 +14.1%，
  漂移 13.8%）：两腿都小于 1.0×（基线 0.73× → 本次 0.84×），落在 10–20%
  存疑带内按口径不 FAIL，报告保留数字并点名为后续复核项。

结论：新基线相对旧基线的**系统性**变化都能对上已有报告；本任务只换参照系，
不把这些一次性差值当新的性能结论。门禁从此对新基线判，历史报告仍按旧基线读。

### 5.2 全表（74 个共同非 algorithmic 项）

<details>
<summary>展开逐项对照（旧基线 → 新基线；Δratio = 新/旧 − 1）</summary>

| 基准 | 旧基线 Q/C | 新基线 Q/C | Δratio | 判定 |
|---|---:|---:|---:|---|
| `b33_startup` | 3.78× | 0.93× | -75.5% | 超噪声带 |
| `b86_matrix_diag` | 1.34× | 1.64× | +22.7% | 超噪声带 |
| `b48_sum_matrix` | 1.09× | 0.89× | -17.8% | 需说明 |
| `b23_lcs` | 1.89× | 1.56× | -17.3% | 需说明 |
| `b55_hash_chain` | 0.39× | 0.44× | +12.4% | 需说明 |
| `b61_cache_scan` | 1.22× | 1.08× | -11.4% | 需说明 |
| `b42_matrix_transpose` | 0.97× | 1.08× | +11.4% | 需说明 |
| `b39_hash_open` | 0.82× | 0.73× | -11.1% | 需说明 |
| `b6_hash` | 0.97× | 0.88× | -8.8% | 噪声带内 |
| `b7_sort` | 0.99× | 1.08× | +8.8% | 噪声带内 |
| `b71_sum_squares` | 0.95× | 1.03× | +8.8% | 噪声带内 |
| `b32_io_write` | 1.09× | 1.02× | -6.1% | 噪声带内 |
| `b58_rec_sum` | 0.73× | 0.69× | -6.0% | 噪声带内 |
| `b52_io_scan` | 1.15× | 1.08× | -5.9% | 噪声带内 |
| `b84_pair_swap` | 1.26× | 1.20× | -4.9% | 噪声带内 |
| `b31_memcpy` | 0.94× | 0.89× | -4.7% | 噪声带内 |
| `b87_memcopy_big` | 0.90× | 0.94× | +4.5% | 噪声带内 |
| `b67_bubble_opt` | 0.63× | 0.60× | -4.4% | 噪声带内 |
| `b53_thread_sim` | 0.97× | 0.92× | -4.4% | 噪声带内 |
| `b75_fib_matrix` | 1.32× | 1.26× | -4.4% | 噪声带内 |
| `b56_sieve_opt` | 1.19× | 1.24× | +4.3% | 噪声带内 |
| `b8_threads4` | 0.95× | 0.99× | +4.3% | 噪声带内 |
| `b37_swap` | 0.35× | 0.34× | -4.2% | 噪声带内 |
| `b72_sort_insert` | 1.30× | 1.24× | -4.1% | 噪声带内 |
| `b5_string` | 0.96× | 0.92× | -4.0% | 噪声带内 |
| `b8_threads1` | 1.16× | 1.12× | -3.7% | 噪声带内 |
| `b13_collatz` | 1.24× | 1.28× | +3.7% | 噪声带内 |
| `b47_bitcount` | 0.87× | 0.90× | +3.6% | 噪声带内 |
| `b10_ackermann` | 1.45× | 1.40× | -3.5% | 噪声带内 |
| `b74_accum_poly` | 1.29× | 1.25× | -3.4% | 噪声带内 |
| `b22_knapsack` | 1.28× | 1.32× | +3.4% | 噪声带内 |
| `b4_array` | 1.31× | 1.27× | -3.4% | 噪声带内 |
| `b27_sieve` | 1.10× | 1.13× | +2.9% | 噪声带内 |
| `b44_stack_sim` | 1.28× | 1.24× | -2.8% | 噪声带内 |
| `b46_strcat` | 1.20× | 1.23× | +2.7% | 噪声带内 |
| `b26_maxsub` | 0.86× | 0.84× | -2.7% | 噪声带内 |
| `b16_leibniz` | 1.03× | 1.00× | -2.6% | 噪声带内 |
| `b18_insertion` | 1.21× | 1.24× | +2.5% | 噪声带内 |
| `b40_binary_search` | 1.27× | 1.30× | +2.5% | 噪声带内 |
| `b83_lcg_random` | 1.10× | 1.08× | -2.4% | 噪声带内 |
| `b50_permute` | 0.80× | 0.82× | +2.3% | 噪声带内 |
| `b14_fibiter` | 1.14× | 1.16× | +2.3% | 噪声带内 |
| `b49_floyd` | 0.68× | 0.70× | +2.2% | 噪声带内 |
| `b82_array_fill` | 1.01× | 1.03× | +2.1% | 噪声带内 |
| `b62_pred_branch` | 1.00× | 1.02× | +2.1% | 噪声带内 |
| `b45_accumulate` | 1.06× | 1.04× | -2.0% | 噪声带内 |
| `b85_count_ones` | 0.89× | 0.91× | +2.0% | 噪声带内 |
| `b1_int` | 1.17× | 1.15× | -2.0% | 噪声带内 |
| `b69_hash_fib` | 0.90× | 0.92× | +2.0% | 噪声带内 |
| `b2_float` | 0.99× | 0.97× | -1.9% | 噪声带内 |
| `b38_prime` | 1.07× | 1.09× | +1.9% | 噪声带内 |
| `b43_gcd_lcm` | 1.01× | 1.03× | +1.8% | 噪声带内 |
| `b81_bit_reverse` | 1.05× | 1.07× | +1.7% | 噪声带内 |
| `b34_bitops` | 1.14× | 1.15× | +1.7% | 噪声带内 |
| `b79_binary_tree` | 0.99× | 1.01× | +1.5% | 噪声带内 |
| `b15_loopsum` | 0.84× | 0.85× | +1.5% | 噪声带内 |
| `b17_bubble` | 0.82× | 0.81× | -1.4% | 噪声带内 |
| `b73_graph_bfs` | 0.63× | 0.64× | +1.3% | 噪声带内 |
| `b28_matrix` | 1.29× | 1.28× | -1.1% | 噪声带内 |
| `b70_lin_search` | 1.09× | 1.08× | -0.9% | 噪声带内 |
| `b9_json` | 1.45× | 1.44× | -0.9% | 噪声带内 |
| `b36_call` | 0.68× | 0.67× | -0.9% | 噪声带内 |
| `b78_sum_digits` | 1.26× | 1.25× | -0.9% | 噪声带内 |
| `b68_bit_matrix` | 1.49× | 1.47× | -0.9% | 噪声带内 |
| `b60_murmur` | 1.27× | 1.26× | -0.8% | 噪声带内 |
| `b59_mat_vec` | 1.13× | 1.13× | -0.8% | 噪声带内 |
| `b76_io_line` | 1.19× | 1.20× | +0.6% | 噪声带内 |
| `b65_random_walk` | 1.40× | 1.41× | +0.5% | 噪声带内 |
| `b66_integrate` | 0.88× | 0.88× | +0.3% | 噪声带内 |
| `b11_nqueens` | 0.93× | 0.93× | +0.2% | 噪声带内 |
| `b54_merge_sort` | 1.35× | 1.34× | -0.2% | 噪声带内 |
| `b57_pow_mod` | 0.98× | 0.98× | -0.2% | 噪声带内 |
| `b35_branch` | 0.98× | 0.98× | -0.2% | 噪声带内 |
| `b12_gcd` | 1.02× | 1.02× | +0.2% | 噪声带内 |

</details>

---

## 6. 注入回归自检（门禁必须红）

### 6.1 判据自测

`python3 tools/dev/perf_gate.py --self-test` → 26 条断言全部 PASS、0 条 FAIL（退出码 0）。
新增的 algorithmic 相关断言：

- algorithmic 项 −99.95% → 不判 improved、不参与统计、`total` 仍计入；
- 基线同时记录顶层与行级 algorithmic 元数据；
- algorithmic 项校验和不一致 → FATAL（不是性能豁免）；
- algorithmic 项两趟漂移 500% → 不进噪声闸，整门仍 PASS；
- `--only b3_recursion` → PASS 且 `total=1 algorithmic=1`。

日志：`/tmp/perfbase/selftest.log`。

### 6.2 人为劣化 → 门禁红并点名

在 `bench/speed/quelmara/b88_tree_recwalk.qma` 的 `walk()` 里注入 6 次空转
（不改变输出，只增加工作量），保留同一冻结基线与同一编译器：

```bash
python3 tools/dev/perf_gate.py --baseline bench/perf_vs_c_baseline.json \
    --qlmc build/qlmc.exe --only b88_tree_recwalk \
    --out /tmp/perfbase/inject2 --json-out /tmp/perfbase/inject2.json
```

| 项 | 实测 |
|---|---|
| 门禁结论 / 退出码 | **FAIL / 1** |
| 点名项 | `b88_tree_recwalk` |
| Δratio | 主跑 **+35.5%**；复测合并 4 趟后 **+40.5%**（合并漂移 5.6%） |
| 校验和 | 未变（`60000010`），证明不是语义变化而是性能回归 |
| 体积 | +0.42%（未超 10%，不干扰判据） |

重新 `git checkout` 后 `md5sum` 与注入前逐字节相同，工作区干净。日志：
`/tmp/perfbase/inject2.log`、`/tmp/perfbase/inject2.json`。这条证据回答
"门禁是不是只会绿"：同一命令在无劣化时 PASS（§4），有劣化时 FAIL 并点名。

---

## 7. 以后每次发布的基线更新流程

1. **先确认身份**：记录 `build/qlmc.exe` 的 md5/sha256/大小，确认它就是本版
   发布编译器（自举不动点 q1==q2==q3）；换编译器/换机/换 gcc 必须重冻。
2. **选窗口**：等前一道发布门禁（`gate_all`/`qlmc_test`/win 套件）结束，
   loadavg 降到与上一条基线记录的起跑值同量级（本机基线是 3.06；门禁硬闸是 8）。
   不要和别的 agent 的编译/bench 并行——本任务第一次 b88 设计就是被并发干扰
   打出 15.5% 漂移而废弃的。
3. **先判当前基线**：`perf_gate.py --qlmc build/qlmc.exe` 必须 PASS，确认没有
   待判回归；有 FAIL/SUSPECT 先定位，不能靠重冻"洗掉"。
4. **重冻**：`python3 tools/dev/perf_gate.py --update --qlmc build/qlmc.exe`。
   硬条件：全量 78 项且全部有效、起跑 loadavg ≤8、两趟漂移 p90 ≤20%。
   新增/改过的基准要额外体检：C ≥1 ms、两趟漂移 ≤10%、两侧校验和一致。
5. **审文件**：检查 `env`（qlmc sha256/md5/大小、gcc、loadavg、生成时间）、
   `protocol`、`noise`、`provenance`（summary/results sha256 + 耗时）、
   `algorithmic` 与 `integrity.sha256`；`git diff` 逐行看数字变化，不手改。
6. **写发布报告**：按本文件模板给"新基准/口径/漂移/新旧对比/注入自检"；
   `docs/README.md` 登记；`check_docs` / `check_cases --strict --max-gap 108` 通过。
7. **同 commit 提交**：基线 + 报告 + 脚本改动一起提交（避免"基线换了但证据
   没进库"）；旧基线自动保留在父提交的 git 历史里，报告里记 sha256 即可。
8. **`--force` 纪律**：只有窗口实在压不下来才用，且必须在报告里写明起跑 loadavg、
   漂移与被忽略的闸；连续两次 --force 视为基线不可信，需要换窗口重来。

---

## 8. 轻门禁、改动清单与边界

| 项 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | **PASS**（本文件已登记 `docs/README.md`） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | **PASS**（RATCHET PASS：108 个已知缺口 ≤ 基线 108，无新增） |
| `perf_gate.py --self-test` | 26 条断言全部 PASS / 0 FAIL |
| 既有 76 项源码/配置 | 未改（`git diff c281877b -- bench/speed/quelmara bench/speed/c` 只有 4 个新增文件；`Quelmara.toml` 零 diff） |
| 写入范围 | `wt-perfbase/bench/speed/{quelmara,c}/b88*,b89*`、`bench/perf_vs_c_baseline.json`、`bench/speed/run.py`、`tools/dev/perf_vs_c.py`、`tools/dev/perf_gate.py`、本报告、`docs/README.md`；日志 `/tmp/perfbase/` |

边界与已知风险：

- 本节验收是在**共享开发机**上跑的：acceptance 期间另一 agent 的 `gate_all` 在跑，
  测量耗时 966.5 s（重冻窗口约 756 s），但两趟漂移 p90 仍 8.63%（≤20% 噪声闸），
  结果判定 PASS。以后复跑同样要避开并发，否则可能得到 SKIP 而不是假红/假绿。
- `b10_ackermann`、`b69_hash_fib` 在 acceptance 里分别 −11.2%/−10.3%（improved），
  属 µs 级项的方向性波动；门禁对 improved 不判红，报告保留数字但不据此下结论。
- 本任务只重锚基线、不改编译器；新基线里 b88/b89 的 2.87×/3.08× 是**如实记录**
  的递归代码生成差距（不是待修回归），它为后续递归/调用约定优化提供可判定的
  参照；b3/b77 的"递归差距"由 b88/b89 接棒。
- `docs/reports/PERF-GATE.md` 是 v5.65.0 时期"76 项 vs C"的历史口径说明；
  从本报告起门禁语料是 78 项（b3/b77 标 algorithmic）。读旧报告时注意口径差，
  当前参照系以 `bench/perf_vs_c_baseline.json` 与本报告为准。
