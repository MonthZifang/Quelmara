# v5.65.1 交付总览 —— b23_lcs 嵌套归纳变量放宽 + PE 线程 teardown 竞态真修

> 日期：2026-12-18　基线：v5.65.0 → 本版 `VERSION` = **5.65.1**

## 这一版做了什么

两项 v5.65.0 遗留：`b23_lcs` 的 v5.64.1 既存回归（+18~22%）与 PE 线程 teardown
竞态（s67 去 sleep 后 ~1% rc=139）。无新增开关位。

## 关键数字

| 项 | 前 | 本版 |
|---|---:|---:|
| b23_lcs（AB 3 轮 × min-of-11） | 6.69 ms（Q/C 1.81×） | **5.53 ms（−17.3~18.2%，Q/C 1.60×）** |
| b23 内层 `%4` 指令 | 9 条有符号模链 | **5 条（`and rax,3`）** |
| s67 去 sleep（PE teardown） | 300 次 ~2/300 rc=139 | **2000/2000 rc=0** |
| 76 项产物 | — | **75/76 逐字节相同，仅 b23 变** |
| 自举 | — | **q1==q2==q3==`675e3bc0`** |

## 两条线

### 1) b23_lcs 嵌套归纳变量放宽（task-21）

多写路径放宽「入口定义不能落在回边区间」闸门 + AVXM w=8 的 k 推进改为两次
加法 + `_nn_step_nonneg` 证明非负。`ivar_two==1` 逐字节不变。
夹具 `nn_nested_ivar_{pos,neg}.qma`（四路一致）；报告
`NN-NESTED-IVAR-REPORT.md`。

### 2) PE 线程 teardown 竞态真修（task-19）

`RT_TSTART_WRAP` 线程入口置 teardown 标志 + `thread_start` 记录链表 +
`_gen_entry` 有界（2000ms）等待收尾线程。仅 PE + 用到 `thread_start` 生效。
夹具 `tstart_longrun.qma` + 统计脚本 `tstart_teardown_test.py`；报告
`TSTART-TEARDOWN-REPORT.md`。

## 门禁与证据

<!-- GATE_SECTION -->

## 已知问题

1. `join(thread_start(...))` 仍不支持；stage-0 运行库未改。
2. `b68_bit_matrix` 1.43–1.52×、A64 侧 AVXM/AVXDP 新形状、P-D `i*C` 仍待。
3. binrec 未达 ≥20%（B 线窄 CSE 待）；`07-gaps` 残余待缺陷线。
