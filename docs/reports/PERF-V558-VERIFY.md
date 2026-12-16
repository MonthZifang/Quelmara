# PERF-V558-VERIFY —— v5.58 性能声明独立复核（task-42）

> 执行者：perfver（独立复核，不写编译器代码）
> 工作树：`/root/Quelmara/wt-perfver`（分支 `perfver`，基于 master `2adbc94`）
> 日期：2026-12-15（UTC）
> 范围：只新增本报告；**未改编译器 / std / bench 夹具 / VERSION**。

## 0. 结论摘要

1. **12 项两趟数据可复现、校验和 12/12 全一致**；逐项见 §1。
2. **`b35_branch` 的「0.99× C」在发布编译器上无法复现**：实测两趟
   **2.01× / 2.00×**（21.2 ms vs C 10.58 ms）。用 if-conversion 合入**前**的
   编译器（`/tmp/un/qlmc_new_pe.exe`，sha256 `54ff30ca…`）可复现 0.99×–1.00×。
   交替 A/B 确认：ifconv 版比 pre-ifconv 版**慢 100.6%（2.006×）**；12 项里
   产物字节只有 `b35`/`b65` 两项变化；IR 证据是 b35 主循环 4 条 `CMOVC`
   （pre-ifconv 是 4 条 `JCMPI`）。→ 详见 §2.1、§3。
3. **`b65_random_walk` 的「−16.7%」方向可复现、幅度略小**：交替 A/B
   7.79 ms → 6.79 ms（**−12.8% 时间 = 快 14.6%**）；报告原值是
   −14.3% 时间 / 快 16.7%，差约 2 个百分点（本机噪声内）。
4. **autovec「2.9–3.1×」可复现**：`auto_vec_test.py` **31 项通过 / 0 失败 /
   0 跳过**，同进程向量段/标量段 **2.93×**，对改动前编译器 **2.96×**。
5. **stage-0 一致性全部成立**：`tests/auto_vec_*.qma`、`tests/unroll_*.qma`、
   `tests/ifconv_basic.qma` 等 11 个夹具的 stdout + rc 与 stage-0 逐字节相同。
6. 判定：RELEASE 的 3 条头条性能声明中，**autovec 与 b65 成立，b35 不成立**
   （声明基于 unroll-only 编译器，发布编译器已被后续 ifconv 改坏）。**不假绿：
   b35 一项判 FAIL。**

## 1. 环境与口径

| 项 | 值 |
|---|---|
| 编译器 | 主树 `build/qlmc.exe`，md5 `0fe26360586b48183e6252190f4ab8fb`，sha256 `16ea86fb…bde9`，1,601,536 B（复制到 `/tmp/perfver/qlmc.exe` 使用，避免主树被并发重建） |
| C 侧 | `/usr/bin/gcc` 15.2.0，`-O2`，**无** `-march` |
| 机器 | Intel Xeon D-1581 @1.80GHz，24 逻辑核；共享开发机（同时有其它 worktree 任务） |
| 计时口径 | `run.py` 进程内纳秒、`--reps 7` 取 min-of-7；每轮校验和必须一致才计成绩 |
| 命令 | `QLMC=/tmp/perfver/qlmc.exe WINE=/usr/bin/wine python3 bench/speed/run.py --langs quelmara c --only <12 ids> --reps 7` |
| 构建参数 | `--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`（来自 `Quelmara.toml` 与 runner 默认） |
| 两趟 | 趟1 03:51:01–03:52:04Z（wall 63.1 s）；趟2 04:00:21–04:02:06Z（wall 104.9 s） |
| 负载 | 1 分钟 loadavg：趟1 1.07→1.21，趟2 1.57→1.66；5/15 分钟均值全程 1.0–1.5 |
| 对照编译器 | pre-ifconv：`/tmp/un/qlmc_new_pe.exe`（sha256 `54ff30ca…`，unroll 合入后、ifconv 合入前）；pre-unroll：`/tmp/un/qlmc_base_pe.exe`（sha256 `565dda54…`） |

原始数据留档：`/tmp/perfver/pass1.json`、`pass2.json`、`pass_preifconv.json`、
`pass1.log`、`pass2.log`、`autovec.log`、`ab_ifconv.txt`、`ab_unroll.txt`、
`stage0_results.txt`（/tmp 可能被清理，正文表格已自含全部结论）。

## 2. 逐项表（两趟，min-of-7，毫秒）

漂移 = |趟2−趟1| / min(趟1,趟2)；校验和 = 两趟 × 两语言的输出逐字节比对。

| 基准 | 趟1 Q | 趟1 C | 趟1 Q/C | 趟2 Q | 趟2 C | 趟2 Q/C | Q 漂移 | C 漂移 | 比值漂移 | 校验和 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `b35_branch` | 21.235 | 10.586 | 2.01× | 21.167 | 10.577 | 2.00× | 0.3% | 0.1% | 0.2% | OK |
| `b65_random_walk` | 6.788 | 4.435 | 1.53× | 6.862 | 4.435 | 1.55× | 1.1% | 0.0% | 1.1% | OK |
| `b61_cache_scan` | 5.972 | 2.971 | 2.01× | 6.252 | 2.993 | 2.09× | 4.7% | 0.7% | 3.9% | OK |
| `b48_sum_matrix` | 0.159 | 0.087 | 1.82× | 0.169 | 0.091 | 1.86× | 6.2% | 3.9% | 2.2% | OK |
| `b52_io_scan` | 0.662 | 0.401 | 1.65× | 0.762 | 0.408 | 1.87× | 15.2% | 1.9% | 13.1% | OK |
| `b62_pred_branch` | 15.490 | 8.716 | 1.78× | 15.886 | 8.774 | 1.81× | 2.6% | 0.7% | 1.9% | OK |
| `b13_collatz` | 136.077 | 84.091 | 1.62× | 138.325 | 83.875 | 1.65× | 1.7% | 0.3% | 1.9% | OK |
| `b3_recursion` | 9.121 | 2.434 | 3.75× | 9.172 | 2.456 | 3.73× | 0.6% | 0.9% | 0.4% | OK |
| `b77_rec_fib` | 0.837 | 0.231 | 3.62× | 0.819 | 0.230 | 3.56× | 2.3% | 0.3% | 1.9% | OK |
| `b28_matrix` | 35.294 | 24.880 | 1.42× | 35.508 | 24.727 | 1.44× | 0.6% | 0.6% | 1.2% | OK |
| `b5_string` | 73.102 | 47.088 | 1.55× | 72.486 | 47.001 | 1.54× | 0.8% | 0.2% | 0.7% | OK |
| `b46_strcat` | 15.550 | 10.528 | 1.48× | 15.197 | 10.744 | 1.41× | 2.3% | 2.0% | 4.4% | OK |

稳定项（漂移 ≤2%）两趟结论一致；`b52`（0.4–0.8 ms）与 `b48`（0.09–0.17 ms）
属微秒/百微秒级，漂移主要来自调度噪声，比值只作方向参考。

## 3. 与 RELEASE 声明的一致性

### 3.1 `b35_branch` 0.99× C —— **不复现（FAIL）**

声明位置：`RELEASE.md:14`、`RELEASE.md:24`、`docs/06-status.md:10801`、
`docs/versions/v5.58/CHANGELOG.md:45`（均写 21.1→10.5 ms、2.01×、0.99× C）。

| 编译器 | b35 耗时（交替 7 轮最小值） | 对 C（10.58 ms） |
|---|---:|---:|
| 发布编译器（含 ifconv，md5 `0fe26360…`） | **21.144 ms** | **2.00×**（run.py 两趟 2.01×/2.00×） |
| pre-ifconv（`qlmc_new_pe`，unroll 后） | **10.542 ms** | **1.00×** |
| pre-unroll（`qlmc_base_pe`，cbc91ce） | 19.447 ms | 1.84× |

独立证据链：

1. **交替 A/B**（同一夹具源码、同一构建参数，逐轮 cur/pre 交替，取 min-of-7）：
   pre-ifconv 10,541,835 ns → 当前 21,144,319 ns，**+100.6%（2.006×）**。
2. **产物字节**：12 项里当前 vs pre-ifconv 的 ELF 产物只有 `b35`、`b65`
   两项 sha256 不同，其余 10 项逐字节相同 —— 排除其它 pass。
3. **IR 证据**：`qlmc irdump bench/speed/quelmara/b35_branch.qma main`
   当前编译器主循环有 **4 条 `CMOVC`**、无数据相关分支；pre-ifconv 是
   **4 条 `JCMPI`**（每副本一条条件跳转）。两者都是 4× 展开。
4. **机理解释**（据 IR 与实测时序，非额外实验）：标量/分支版的循环携带链是
   `acc = acc ± 1` 一条 add（1 周期）；cmov 版每副本要同时算 `acc+1`/`acc−1`
   再选择，循环携带链变成 add→cmov 两拍。20M 次 × ~2 周期 / 1.8 GHz ≈ 22 ms，
   与实测 21.2 ms 吻合；分支版 ~1 周期 ≈ 11 ms，与 pre-ifconv 10.5–10.7 ms 吻合。
5. **为何声明过期**：`docs/reports/UNROLL-REPORT.md:218` 的 0.99× 是 unroll-only 编译器
   （md5 `d750c089…`）测的；`docs/reports/IFCONV-REPORT.md` 的产物 A/B 只覆盖
   `b62/b13/b26` 三项 + 4 个自举夹具，**没有把 b35 放进 A/B 清单**，所以
   ifconv 改坏 b35 没被拦住，发布文档继续沿用 0.99×。
   旁证：同一份 `CHANGELOG.md` §七（约 L94）仍写「b35 2.12× 是下一步目标」，
   与 §三的 0.99× 自相矛盾。

### 3.2 `b65_random_walk` −16.7% —— 方向复现，幅度略低

声明：`docs/reports/IFCONV-REPORT.md:231/237`：7,928,853 → 6,793,241 ns（−14.3% 时间，
快 16.7%）；`RELEASE.md:16` 写「−16.7%」。

| 口径 | pre-ifconv | 当前 | 变化 |
|---|---:|---:|---:|
| run.py 两趟（min-of-7） | 7.869 ms | 6.788 / 6.862 ms | −13.7% / −12.8% 时间 |
| 交替 7 轮 A/B | 7.785 ms | 6.792 ms | **−12.8% 时间（快 14.6%）** |

判定：**方向与量级成立**；与报告 −14.3%（快 16.7%）差约 1.5–2.1 个百分点，
落在本机噪声内（当前轮次里出现过 13.2 ms 离群值，min-of-7 已取最小）。
当前 Q/C = 1.53×/1.55×，与基线口径 1.77× 同向。

### 3.3 autovec 2.9–3.1× —— 复现

命令：`python3 tests/auto_vec_test.py --qlmc /tmp/perfver/qlmc.exe
--baseline /tmp/un/qlmc_base_pe.exe`（pre-avx 基线，sha256 `565dda54…`）。

- 结果：**31 项通过、0 失败、0 跳过**（正向夹具、13 个 AVXV 命中、14 个
  负向形状、SSE2 字节、非匹配产物逐字节、stdout A/B、PE、`--check-opt`）。
- 性能：向量段/标量段 **2.93×**（TV=1,744,903 ns，TS=5,109,824 ns）；
  对改动前编译器 **2.96×**（base TV=5,157,199 ns）。与声明区间 2.9–3.1× 一致
  （落在下沿）。
- 非匹配产物：`auto_vec_nomatch` 与 `s1_basics/s4_agg/s6_vec` 对旧编译器
  逐字节相同；`auto_vec_sum/mul/xmm` 的 stdout 与旧编译器逐字节相同。

## 4. 其余 10 项对照（基线口径 vs 本机两趟）

基线取自 `docs/reports/BENCH-NORMALIZE-REPORT.md` 的 after 表（编译器 `036f2e63…`，
归一化后两趟 min-of-5）；RELEASE 的区间见 `RELEASE.md:22–26`。

| 基准 | 基线口径 | 本机（两趟） | 判定 |
|---|---:|---|---|
| `b61_cache_scan` | 1.95×（RELEASE 称 1.5–1.95×） | 2.01× / 2.09× | 略高于上界（+3%…+7%），同向；仍是向量化缺口 |
| `b48_sum_matrix` | 1.81×（1.5–1.95×） | 1.82× / 1.86× | 一致 |
| `b52_io_scan` | 1.57×（1.5–1.95×） | 1.65× / 1.87× | 区间内；µs 级、漂移 13%，仅方向可信 |
| `b62_pred_branch` | 1.79×（C 侧 cmov+归纳变量） | 1.78× / 1.81× | 一致 |
| `b13_collatz` | 1.62× | 1.62× / 1.65× | 一致（ifconv 产物字节未变） |
| `b3_recursion` | 3.66×（RELEASE 3.6×） | 3.75× / 3.73× | 一致（±3%） |
| `b77_rec_fib` | 3.62×（RELEASE 3.6×） | 3.62× / 3.56× | 一致 |
| `b28_matrix` | 1.43× | 1.42× / 1.44× | 一致 |
| `b5_string` | 1.51×（字符串运行时） | 1.55× / 1.54× | 一致（±2%） |
| `b46_strcat` | 1.43×（字符串运行时） | 1.48× / 1.41× | 一致（漂移 4%） |

## 5. stage-0 stdout 一致性复核

方法：每个夹具分别用 `qlmc --target elf --no-bounds-check` 与
`python3 tools/stage0/qlm_cli.py build` 编译成原生 ELF，直接运行后逐字节比较
stdout 与 rc。全部 rc=0、stdout 相同：

| 夹具 | stdout 字节 | 判定 |
|---|---:|---|
| `tests/unroll_basic.qma` | 37 | 相同 |
| `tests/unroll_order.qma` | 37 | 相同 |
| `tests/unroll_probe.qma` | 10 | 相同 |
| `tests/unroll_bench.qma`（无参） | 26 | 相同 |
| `tests/ifconv_basic.qma` | 35 | 相同 |
| `tests/ifconv_nomatch.qma` | 8 | 相同 |
| `tests/auto_vec_sum.qma` | 51 | 相同 |
| `tests/auto_vec_mul.qma` | 172 | 相同 |
| `tests/auto_vec_xmm.qma` | 28 | 相同 |
| `tests/auto_vec_perf.qma`（无参） | 26 | 相同 |
| `tests/auto_vec_nomatch.qma` | 59 | 相同 |

`auto_vec_test.py` 的 31 项与上面的 stage-0 差分互相独立：前者验自动向量化
不改变语义与产物边界，后者验两个编译器（qlmc / stage-0）的最终输出一致。

## 6. 偏差 / 无法复现 / 噪声逐条

1. **`b35` 0.99× 不复现（唯一硬失败）**：发布编译器 2.01×/2.00×；
   根因 ifconv 把 b35 的 `if/else` 转成 `CMOVC`，循环携带依赖链由 1 拍变 2 拍；
   pre-ifconv 编译器能复现 0.99×–1.00×。见 §3.1。**这不是噪声**：
   两趟、交替 A/B、IR、产物字节四条证据一致。
2. **`b65` 幅度差 2 个百分点**：声明 −14.3%（快 16.7%），实测 −12.8%
   （快 14.6%）；当前轮次有 13.2 ms 离群值，min-of-7 交替 A/B 方向稳定。
3. **`b61` 略超声明上界**：2.01×/2.09× vs RELEASE 的 1.5–1.95×；幅度小，
   但「1.95× 上界」这一表述对当前编译器不再准确。
4. **`b52` 漂移 13.1%**：0.66/0.76 ms 的微秒级项，两趟比值 1.65×/1.87×，
   只能给方向；若要当门禁需提高 reps 或固定 CPU。
5. **`b48`/`b61` 的绝对毫秒漂移 6.2%/4.7%**（百微秒级），比值漂移 2–4%；
   对结论无影响，但说明本机共享负载下 µs 级项不可做严格阈值。
6. **两趟 wall time 63 s vs 105 s** 与 pre-ifconv 对照运行的 7 s 差异明显，
   但每轮进程内 ns 的最小值两趟一致；判断为 wine/并发环境开销，不影响
   min-of-7 口径。负载记录见 §1。
7. **横向可比性**：本表只做同机 quelmara/C 比值；报告里的历史绝对毫秒
   （21.1/10.5 ms 等）来自不同编译器与不同负载窗口，不能直接跨表相减。

## 7. 复跑

```bash
cd /root/Quelmara/wt-perfver
cp ../Quelmara/build/qlmc.exe /tmp/perfver/qlmc.exe
export QLMC=/tmp/perfver/qlmc.exe WINE=$(command -v wine)

# 两趟逐项（本报告 §1/§2）
for p in 1 2; do
  python3 bench/speed/run.py --langs quelmara c --reps 7 \
    --only b35_branch b65_random_walk b61_cache_scan b48_sum_matrix \
           b52_io_scan b62_pred_branch b13_collatz b3_recursion \
           b77_rec_fib b28_matrix b5_string b46_strcat \
    --json /tmp/perfver/pass$p.json --output-dir /tmp/perfver/out$p
done

# autovec 31 项（需 pre-avx 基线）
python3 tests/auto_vec_test.py --qlmc /tmp/perfver/qlmc.exe \
  --baseline /tmp/un/qlmc_base_pe.exe

# b35 回归定位（pre-ifconv 编译器）
QLMC=/tmp/un/qlmc_new_pe.exe python3 bench/speed/run.py --langs quelmara c \
  --only b35_branch b65_random_walk --reps 7
```

## 8. 建议（未改代码，供后续任务决策）

1. **文档必须改口**：`RELEASE.md:14/24`、`docs/06-status.md:10801`、
   `docs/versions/v5.58/CHANGELOG.md:45` 的「b35 0.99× C」不再成立；
   应改为当前编译器实测 2.01×/2.00×，或明确标注「unroll-only 编译器」。
2. **ifconv 增加判据**：把 `b35_branch` 纳入 ifconv 的产物/性能 A/B 清单；
   对「同一变量在循环里 `x = x ± 字面量`」的 cmov 形状，要么排除（保护增量
   仍是分支更快），要么只在循环外/非携带依赖处转换。
3. `b61` 的 1.95× 上界表述按本机实测更新为「≈2.0–2.1×」，或写明机器口径。

---

**复核判定**：12 项数据采集与 stage-0 差分全部通过；发布声明的三条头条里
autovec 2.9–3.1×、b65 −16.7% 成立；**b35 0.99× 不成立（判 FAIL）**，
根因与证据见 §3.1。本报告未修改任何代码/夹具/VERSION。
