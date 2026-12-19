# PERF-SELFCONTROL —— 微秒基准「自对拍噪底」测量（task-39）

> 日期：2026-12-19　归属：v5.66.1　工具：`tools/dev/perf_selfcontrol.py`

## 1. 问题

`perf_gate.py` 对 78 项基准按「Δratio < 10% 噪声 / 10–20% 存疑 / ≥20% 真回归」
判定。但**微秒/亚毫秒项**的协议噪声本身就能到 ±10~25%：task-33 用冻结基线
编译器按同一协议**自对拍**复跑 5 次得 Δratio −11.0%…+25.8%（+25.8% 已复现
主跑的 +26.9%），当前编译器 −6.1%…+10.3%，两个分布完全重叠。⇒ 单跑一次的
SUSPECT/FAIL 对这类项不可信。

## 2. 工具

`python3 tools/dev/perf_selfcontrol.py --runs N [--only ...]`

- 对同一份 `--qlmc` 按 `perf_vs_c.py` 协议重复跑 N 次（默认 3），收集每项
  `delta_pct`，输出 min / 中位 / max / 极差 / σ 与判定：
  - `noise-dominated`：|中位 Δ| ≤ 自对拍极差 → 单跑判定不可信；
  - `separable`：超出极差 → 值得当真信号追。
- **advisory**：只测量与建议，不改门禁判定、退出码 0；opt-in。

## 3. 实测

`python3 tools/dev/perf_selfcontrol.py --runs 3 --only b42_matrix_transpose b86_matrix_diag b22_knapsack`
（编译器 `f2d0f524`、负载 ~1.5、`--passes 1 --reps 5`）：

| bench | n | min% | med% | max% | 极差% | σ% | 判定 |
|---|---:|---:|---:|---:|---:|---:|---|
| b22_knapsack | 3 | −6.36 | −1.33 | −1.21 | 5.15 | 2.40 | noise-dominated |
| b42_matrix_transpose | 3 | −2.93 | +0.83 | +2.32 | 5.25 | 2.21 | noise-dominated |
| b86_matrix_diag | 3 | −28.91 | −17.34 | −10.42 | **18.49** | 7.63 | **noisy-item**（噪底已超 10% 噪声带） |

⇒ b86 的「SUSPECT +15.6~26.9%」与「−10~−29%」是同一分布的不同抽样；b42 同理。
这与 `B86-REGRESSION-REPORT.md` 的冻结编译器自对拍结论一致（+25.8% 复现）。

## 4. 用法与结论

- 门禁报 SUSPECT/FAIL 的微秒项，先跑本工具看噪底；`noise-dominated` 的项
  不应直接当回归（b42/b86 均属此类，见 `B86-REGRESSION-REPORT.md`）。
- 要真降这类项的 Q/C，应做代码优化（task-40 归纳强度削减 + 循环携带量驻留），
  并用本工具 + A/B 双判据复核。
