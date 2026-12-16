# PERF-BASELINE-REPORT —— Quelmara vs C 全量性能基线（task-31）

> 目标锚：`goal-418dd742`（性能追平 C / 自动向量化）。
> 交付：可复跑基线工具 + 全量表 + top-15 缺口分类。
> 分支：`perfbase`（基于 master `4394cf3`）；编译器未被修改。

---

## 1. 交付物

| 文件 | 作用 |
|---|---|
| [`tools/dev/perf_vs_c.py`](tools/dev/perf_vs_c.py) | 跑 76 项 × quelmara/c × 两趟 × min-of-5，校验和门禁 + 向量化探测 + 自动生成报告 |
| [`docs/reports/PERF-BASELINE.md`](docs/reports/PERF-BASELINE.md) | 全表（76 项）、Top-15 缺口、分类/投入/S-M-L、噪声、逐项校验和附录 |
| `docs/reports/PERF-BASELINE-REPORT.md` | 本文件：做法、验证、结论与后续建议 |

未改 `bootstrap/`、`bench/`、`std/` 任何源码；`git status` 只多出上述新增文件。

## 2. 做法（与验收口径逐条对应）

1. **全 76 项 × 两趟 × min-of-5**：`perf_vs_c.py` 对每趟调用
   `bench/speed/run.py --langs quelmara c --reps 5 ... --require-complete`，
   两趟各自取 5 次最小值；逐项比值取“两趟各自最小值再取最小”
   （等价 min-of-10，分子分母各自取最小，避免把慢轮算进比值）。
2. **ELF 本机直跑**：qlmc 用 wine 执行，产物 `--target elf` 原生 `exec`；
   C 固定 `gcc -O2`（不加 `-march`，默认基线 ISA）。
3. **校验和门禁**：每趟 quelmara/C 输出逐字节一致，且两趟之间一致；
   **76/76 全部一致**（逐项见 docs/reports/PERF-BASELINE.md 附录 A）。
4. **向量化探测**：对差距最大的 15 项额外把 C 编一份
   `gcc -O2 -fno-tree-vectorize`，与 `gcc -O2` 背靠背各跑 min-of-5，
   用 Δ=关向量化耗时/开向量化耗时 作为“该项是否靠 SIMD”的直接证据。
5. **报告自动生成**：`python3 tools/dev/perf_vs_c.py --reuse` 可复用
   `build/perf_vs_c/pass*/results.json` 重出报告，不再跑基准。

## 3. 环境与编译器身份

| 项 | 值 |
|---|---|
| 机器 | Linux 7.0.0-44-generic x86_64，Intel Xeon D-1581 @1.80GHz，24 逻辑核 |
| qlmc | `build/qlmc.exe`，sha256 `565dda54…e925`，1,562,624 字节 |
| qlmc 来源 | stage-0 冷编 `bootstrap/qlmc/qlmc.qma` 得 seed，再让 qlmc 编自己得 stage-2；**stage-2 与 master 主树 `build/qlmc.exe` 逐字节相同** |
| wine | wine-10.0（只用于跑 qlmc 编译） |
| C | gcc 15.2.0，`gcc -O2` |
| 基准规模 | 76 项 × 2 语言 × 2 趟 × 5 轮 |
| 总耗时 | 两趟各 368.8 s / 367.7 s（共享开发机，含 wine 冷启动/争用） |

## 4. 核心结果

**76 项校验和全部一致；73 项有效且可比**（3 项因源级工作量/协议不同排除，
见 §5）。比值 = quelmara/C（>1 表示 Quelmara 慢）：

- 中位数 **1.13×**，几何均值 **1.08×**；
- ≤1.10× **34 项**、≤1.50× **66 项**、>2× **0 项**；
- 最大缺口 `b61_cache_scan` **1.98×**。

### 4.1 Top-15 缺口（完整表见 docs/reports/PERF-BASELINE.md §六）

| # | 基准 | 比值 | 分类 | 投入 | 关键证据 |
|---|---|---:|---|---|---|
| 1 | b61_cache_scan | 1.98× | 向量化（结构性） | L | Δ=1.89×；qlmc 6.210ms ≈ C 关向量化 6.269ms |
| 2 | b48_sum_matrix | 1.83× | 向量化（结构性） | L | Δ=1.71×；qlmc 0.160ms ≈ C 关向量化 0.154ms |
| 3 | b62_pred_branch | 1.80× | 标量 codegen | M | Δ=1.00；C 用 cmov + 归纳变量，qlmc 每轮 imul+分支 |
| 4 | b75_fib_matrix | 1.76× | 噪声（µs 级） | — | 0.6µs vs 0.3µs，5 轮离散 65%，不作依据 |
| 5 | b65_random_walk | 1.76× | 标量 codegen | M | Δ=1.00；C 把 %2^31/%4 变 and + 部分 cmov |
| 6 | b52_io_scan | 1.68× | 向量化（结构性） | L | Δ=1.46×；qlmc 0.745ms ≈ C 关向量化 0.698ms |
| 7 | b13_collatz | 1.65× | 标量 codegen | M | Δ=1.04；分支密集，qlmc 每步指令更多 |
| 8 | b5_string | 1.49× | 运行时（字符串） | M | Δ=0.95；libc snprintf/strtoll vs 自带运行时 |
| 9 | b76_io_line | 1.47× | 标量 codegen | M | Δ=0.99；顺序扫描 + %100 |
| 10 | b72_sort_insert | 1.47× | 访存/分支 codegen | M | Δ=1.00；插入排序内层分支+移动 |
| 11 | b18_insertion | 1.45× | 访存/分支 codegen | M | Δ=1.01；同 b72（8 万规模） |
| 12 | b57_pow_mod | 1.45× | 标量 codegen | M | Δ=1.00；qlmc 仍有 3 处 div（未内联/常量传播） |
| 13 | b46_strcat | 1.44× | 运行时（字符串） | M | Δ=0.99；snprintf 常量格式 vs 拼接运行时 |
| 14 | b45_accumulate | 1.42× | 标量 codegen | M | Δ=0.98；内层 10 次循环两侧都未展开 |
| 15 | b28_matrix | 1.42× | 访存/循环 codegen | M | Δ=0.99；C 也未向量化，差在寻址/循环开销 |

> 注意：PASSIVE 手工补偿项（b18/b22/b23/b28/b42/b44/b48/b49/b53/b57/b59/b72/
> b76/b78/b79/b82/b84）使差距**偏保守**；ACTIVE 项（b35/b47/b74/b81/b85）使
> `qlmc 更快` 偏乐观。详见 docs/reports/PERF-BASELINE.md §二“源级手工补偿”。

### 4.2 结论（给优化排期）

1. **最大的三块差距（b61/b48/b52）全部是自动向量化，而且 qlmc 的标量循环
   已经与 C 的标量循环同速**（关掉 C 的 `-ftree-vectorize` 后差距消失）。
   这三项不要用零散标量优化去追，收益全在自动向量化器；这是与总目标
   “实现架构自动向量化”直接对齐的部分。
   本机 C 是 `gcc -O2`（默认 x86-64/SSE2）——已是最保守的向量化口径，
   换 AVX2 差距只会更大（历史 CI 上 b1_int 曾 4.3×）。
2. **第二大块是标量 codegen 的可优化差距**（1.4–1.8×，Δ≈1.00）：
   - if-conversion / 分支转 cmov（b62/b65/b13）；
   - 归纳变量强度削减（b62 的 `i*7` 每轮重新 imul）；
   - 内联 + 常量传播（b57：`mod` 作为函数参数，qlmc 仍有 `div`；C 内联后
     1000003 变成魔法乘）；
   - 内层循环/寻址开销（b28/b72/b18/b45/b76）。
3. **字符串运行时**（b5/b46，1.44–1.49×）：C 用 libc，qlmc 用自带
   int↔str / 拼接运行时；属运行时工程，非 codegen 单点。
4. **递归/线程目前不是最大头**：b8_threads4 1.28×、b58 0.68×；b3/b77 源级
   不可比、b10 协议不可比。先做 1/2/3 收益更大。

## 5. 数据可信度与已知坑（重要）

1. **源级不可比（3 项，已排除排名/汇总）**：
   - `b3_recursion`、`b77_rec_fib`：qlmc 版手工展开一层递归，
     `fib(n)=2fib(n-2)+fib(n-3)`，调用数比 C 的朴素 fib 少约 19×；
   - `b10_ackermann`：C 版把校验和 `printf` 放在 `T0()/T1()` 内、qlmc 在
     `t1` 之后，且负载只有 189 次递归（34µs 量级）——比值 0.03× 无意义。
2. **计时协议差异（15 项）**：C 版把校验和 printf 放进计时区，qlmc 全部在
   时间戳之后。毫秒级项影响 <0.1%，只有 µs 级的 b10 是决定性的。
   清单与逐项说明见 docs/reports/PERF-BASELINE.md §二。
3. **夹具源码手工调优（22 项）**：17 项 PASSIVE（外提指针/LICM/div-mod 融合
   等，gcc 免费做、qlmc 靠源码补），5 项 ACTIVE（SWAR/展开/每轮多处理几位）。
   → 本表的“差距”对 PASSIVE 项是**剩余差距**（真实编译器差距更大），
   对 ACTIVE 项的“qlmc 更快”**不能**当作代码生成更强的证据。
4. **微秒级项**：b75（0.3–0.6µs）、b33、b86、b73、b48、b59、b52、b68 的
   比值受计时/调度噪声支配；报告有“可信度”列，微秒级表单独列出。
5. **噪声**：两趟比值漂移中位数 2.2%、p90 7.8%、最大 20.2%（b86）。建议
   读表阈值：<10% 当噪声、10–20% 存疑、>20% 才判真实差距。本机为共享开发机，
   跑分期间有别的任务在编译，已用两趟 × min-of-5 压制。

## 6. 复跑（与 CI/后续门禁可直接复用）

```bash
# 1) stage-2 编译器（已有与 master 一致的 build/qlmc.exe 可跳过）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \
        --target win -o build/qlmc_seed.exe
wine build/qlmc_seed.exe build bootstrap/qlmc/qlmc.qma \
        --target win -o build/qlmc.exe

# 2) 全量基线：两趟 × min-of-5 + top-15 向量化探测 + 写 docs/reports/PERF-BASELINE.md
python3 tools/dev/perf_vs_c.py

# 3) 只重出报告（复用 build/perf_vs_c/pass*/results.json）
python3 tools/dev/perf_vs_c.py --reuse

# 4) 子集快速回归（例：只跑 vectorization 三兄弟 + 向量探测）
python3 tools/dev/perf_vs_c.py --only b61_cache_scan b48_sum_matrix b52_io_scan \
        --reps 5 --passes 2 --vec-probe 3
```

输出在 `build/perf_vs_c/`（gitignored）：`pass{1,2}/results.json`、
`pass{1,2}/run.log`、`pass{1,2}/meta.json`、`summary.json`（含全部逐轮数据）。

## 7. 验证清单

| 检查 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | **PASS**（724 个 Markdown，无过期断言/索引完整/数字单一来源/版本同源） |
| 76 项校验和（同趟 + 两趟） | **76/76 一致**（附录 A 逐项 ✓） |
| 两趟均成功、两侧均有有效数字 | 76/76（3 项为源级不可比，不是失败） |
| qlmc 身份 | stage-2 sha256 与 master 主树 `build/qlmc.exe` 逐字节一致 |
| 修改范围 | 仅新增 3 个文件；编译器/bench/std 源码 0 改动 |
| 复跑幂等 | `--reuse` 用 pass JSON + meta 重出报告，不重跑基准 |

## 8. 后续建议（按投入产出排序）

| 优先级 | 事项 | 预期投入 | 验收指标（本表可测） |
|---|---|---|---|
| P0 | **夹具归一化**：b3/b77 恢复朴素递归；统一 15 项 C 的 printf 位置；ACTIVE 项恢复等价工作量；PASSIVE 项保留但标注 | S–M | 表内“不可比/源级调优”清零或全部有注释 |
| P1 | **自动向量化器（首版）**：归约求和 + 连续访存 fill/copy | L | b61 ≤1.10×、b48 ≤1.10×、b52 ≤1.20× |
| P2 | **if-conversion（分支→cmov）+ 归纳变量强度削减** | M | b62/b65/b13 至少各降 20% |
| P3 | **内联 + 常量传播**（小热函数、常量除数魔法乘） | M | b57 从 1.45× → ≤1.20× |
| P4 | **字符串运行时**（int↔str、拼接） | M | b5/b46 各降 15% |
| P5 | **内层循环/寻址 codegen**（b28/b72/b18/b45/b76） | M | 五项整体降 15% |
| P6 | 递归调用约定 / 线程运行时 | M/L | b8_threads4 1.28× → ≤1.15×（递归类待夹具归一化后再评） |

> 建议 P1 与 P2 并行：P1 吃三项 1.7–2.0×，P2 吃六七项 1.4–1.8×，
> 两者覆盖 Top-15 的大头，且互不依赖。

---

*本报告由 task-31 产出；数字以 docs/reports/PERF-BASELINE.md 为准（同一次运行、同一编译器）。*
