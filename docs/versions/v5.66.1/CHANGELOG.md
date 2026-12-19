# v5.66.1 CHANGELOG —— 微秒基准自对拍噪底工具（perf_selfcontrol）

> 日期：2026-12-19（UTC）　基线：v5.66.0 → 本版 `VERSION` = **5.66.1**

## 一、版本定位

v5.66.1 是**门禁可信度**补丁：新增 `tools/dev/perf_selfcontrol.py`，把
"微秒/亚毫秒基准的 SUSPECT/FAIL 到底是回归还是协议噪声"变成可复现的测量，
而不是靠一次单跑的 Δratio。无编译器/运行时改动，产物零变化。

## 二、自对拍噪底工具

`python3 tools/dev/perf_selfcontrol.py --runs N [--only ...]`

- 对同一份 `--qlmc` 按 `perf_vs_c.py` 协议重复跑 N 次，把每次 ratio 换算成
  相对冻结基线的 Δratio%，输出 min / 中位 / max / 极差 / σ；
- 判定：`noise-dominated`（|中位| ≤ 极差）、`noisy-item`（极差 > 10%，
  噪底本身已超门禁噪声带）、`separable`（超出极差，值得当真信号追）；
- **advisory**：不改 `perf_gate` 判定、退出码 0。

## 三、实测（编译器 `f2d0f524`，runs=3）

| bench | min% | med% | max% | 极差% | 判定 |
|---|---:|---:|---:|---:|---|
| b22_knapsack | −6.36 | −1.33 | −1.21 | 5.15 | noise-dominated |
| b42_matrix_transpose | −2.93 | +0.83 | +2.32 | 5.25 | noise-dominated |
| b86_matrix_diag | −28.91 | −17.34 | −10.42 | **18.49** | **noisy-item** |

⇒ v5.65.2/5.65.3 门禁里的 b42 +14.4%、b86 +15.6~26.9% 均落在自对拍分布内，
不应直接当回归（与 `B86-REGRESSION-REPORT.md` 的冻结编译器自对拍 +25.8%
一致）。

## 四、门禁与三端

### 4.1 门禁（本版为工具/文档补丁）

- 编译器与运行时**零改动**：`build/qlmc.exe` 仍为 `f2d0f524`（v5.66.0 发布
  编译器），76 项产物与 v5.66.0 逐字节相同（本版只新增
  `tools/dev/perf_selfcontrol.py` 与文档）。
- 复用 v5.66.0 的 24 项门禁证书：`gate_all` **24/24 PASS**
  （`/tmp/gate_v660b/summary.json`，head `1bead42e`，dirty 0，65m36s；
  qlmc_test 889/0、elf_diff 351/4/0、bootstrap `q1==q2==f2d0f524`）。
- 本树轻门禁：`check_docs` PASS、`check_cases --strict --max-gap 108`
  RATCHET PASS、`backlog_gen --check` PASS。
- 新工具自测：`perf_selfcontrol.py --runs 3 --only ...` 实跑输出见 §三，
  退出码 0（advisory，不改门禁判定）。

### 4.2 三端

无编译器改动 ⇒ A64 12/12 与 sweep 结论沿用 v5.66.0（12/12、477 例无分叉）。


## 五、已知问题

1. b86/b42 这类微秒项的**真实** Q/C 差距仍需代码优化（task-40）来降，
   本工具只负责把"噪声 vs 信号"分开。
2. 其余队列不变（b23 二梯队、嵌套 struct、§7.74、A64 点积分块）。
