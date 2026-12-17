# v5.63 交付总览 —— 标量 codegen 三pass（P-A/P-B/P-C）+ 自动向量化 v6（Floyd min-plus）

> 日期：2026-12-17　基线：v5.62.0 → 本版 `VERSION` = **5.63.0**

## 这一版做了什么

v5.62.0 之后两条独立验证的优化线合入同一条 master 并升版：**标量 codegen**
（MOV 就地化、链式累加扩到 MUL、LEA 折叠）与**自动向量化 v6**
（Floyd-Warshall min-plus 行更新 → `OP_AVXF`，x86 SSE4.2/SSE2 双路径 + A64
NEON）。每条都有正/负夹具、`--no-*` 回退开关、自举不动点与 76 项产物/性能回归；
失败方向一律"不匹配 = 一行不改"。

### 标量 codegen（task-5）

| 基准 | v5.62.0 | 本版 | 比值 |
|---|---:|---:|---:|
| b45_accumulate | 11.69 ms | 10.09 ms | **0.864** |
| b72_sort_insert | 23.02 ms | 22.29 ms | 0.968 |
| b18_insertion | 1456.41 ms | 1417.69 ms | 0.973 |
| b44_stack_sim | 7.75 ms | 7.60 ms | 0.980 |
| b28_matrix | 34.36 ms | 33.77 ms | 0.983 |
| b14_fibiter | 367.86 ms | 369.48 ms | 1.004 |

几何均值 **0.961**（−3.9%），无 >5% 回退；76 项全表逐项比值见
`docs/reports/PERF-V563.md`。

- **P-A MOV 就地化**：`T = op …; MOV V = T`（T 单定义单使用、int、非聚合）→
  生产者 `dst` 改 `V`、`MOV` 改 `NOP`；`--no-inplace` 关闭。
- **P-B 链式累加扩到 MUL**：`T = V*X; V = T+Y` → `MUL V,V,X; ADD V,V,Y`
  （低 64 位回绕逐位等价）；`--no-inplace` 关闭。
- **P-C LEA 折叠**：`ADD d=a+b`（三者 GPR、`d≠a`、`d≠b`）→ `lea d,[a+b]`。
  **实测 b14 循环携带链 +10.5% 后改为默认关**，`--lea` 显式开启。
- **hotfix**：`use/ndef/vty/vpin/vstart` 长度与 `vloc` 不同步时夹紧，修掉
  `--no-bounds-check` 下 b7/b55 编译期 fail-out（修复前 fail-fast，修复后 76/76 可编）。
- 夹具 `tests/loop_induct_pos.qma` / `loop_induct_neg.qma` 进 CASES；
  报告 `docs/reports/INDUCT-LEA-REPORT.md`。

### 自动向量化 v6（task-6）

- 形状：Floyd 最内层"同一行连续 j 的 min-plus 归约"→ `OP_AVXF`；
- x86-64 运行期 CPUID 选 SSE4.2（`pcmpgtq`）/SSE2 基线，4 块/轮；
  A64 NEON `uqsub/cmeq/bsl` 8 元素/轮；
- 运行期守卫（负起点/空循环/回绕/行重叠）任一不满足交回标量；
- **b49_floyd 1.774→0.802 ms（−55%）**，对 C 从 1.47× 降到 **0.66×**；
  76 项产物 75 同 / 1 变；`--no-avxf` 下 76/76 与基线逐字节相同；
- 夹具 `tests/auto_vec_floyd*.qma` + `auto_vec_floyd_test.py`，fuzz 新增
  floyd 形状；报告 `docs/reports/AUTOVEC6-REPORT.md`。

### 开关位（合入时定案）

两条线各自把首个回退开关放在 `SW_TARGET` bit 19：合入时把 AVXF 挪到
bit 22 —— 19=`--no-induct`、20=`--no-lea`、21=`--no-inplace`、22=`--no-avxf`。

## 门禁

`gate_all` 24 项（8 main + 10 aux + 6 feat）在合入态全绿；自举不动点
（`q2 == q3`，冷编）；`check_docs`、`check_cases --strict --max-gap 108`、
`check_op_names`、`check_frame_slots`、`check_bad`、`auto_vec*`、`elf_diff`
全过。精确计数只写在 `docs/06-status.md` 与
`docs/versions/v5.63.0/CHANGELOG.md`（数字单一来源）。

## 未完成（v5.64 候选）

- P-D：`i*C` 循环内改累加器（设计与判据已写在 INDUCT-LEA-REPORT §0.3，
  本轮未实现）。
- b28/b14/b72/b18/b44 仍未到 ≤1.20× 目标（当前 −1.7%~−3.2%）。
- 自动向量化：AVXM 宽度/步长扩展、`vec[int]` 点积、f64 归约（需逐位论证）
  未做。
- 向量/容器访存：`memmove(dst<src)` 32B、AVX2/NT store、vec push 快路径未做。
- 历史缺陷：三种环境敏感夹具 flake 与 E-gate 待构建 8 项由缺陷线清账。
