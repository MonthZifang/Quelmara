# v5.66.1 交付总览 —— 微秒基准自对拍噪底工具

> 日期：2026-12-19　基线：v5.66.0 → 本版 `VERSION` = **5.66.1**

## 这一版做了什么

门禁可信度补丁：新增 `tools/dev/perf_selfcontrol.py`，把"微秒/亚毫秒基准的
SUSPECT/FAIL 是回归还是协议噪声"变成可复现测量（同一编译器重复跑 N 次，
输出 Δratio 分布与判定）。**无编译器/运行时改动，76 项产物零变化。**

## 关键数字（runs=3，编译器 `f2d0f524`）

| bench | min% | med% | max% | 极差% | 判定 |
|---|---:|---:|---:|---:|---|
| b22_knapsack | −6.36 | −1.33 | −1.21 | 5.15 | noise-dominated |
| b42_matrix_transpose | −2.93 | +0.83 | +2.32 | 5.25 | noise-dominated |
| b86_matrix_diag | −28.91 | −17.34 | −10.42 | **18.49** | **noisy-item** |

## 门禁与证据

## 门禁与证据

- 编译器/运行时零改动（仍 `f2d0f524`），复用 v5.66.0 的 gate **24/24**
  证书（`/tmp/gate_v660b`，head 1bead42e，dirty 0）。
- 本树轻门禁 check_docs / check_cases / backlog_gen 全 PASS。
- 新工具实测见 `docs/reports/PERF-SELFCONTROL.md`。


## 已知问题

b86/b42 的真实差距需 task-40 的代码优化来降；本工具只负责分离噪声与信号。
