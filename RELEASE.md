# v5.64 交付总览 —— 标量 codegen 窄修批 + 展开/LICM 基础设施 + 缺陷清账第一批

> 日期：2026-12-17　基线：v5.63.0 → 本版 `VERSION` = **5.64.0**

## 这一版做了什么

v5.63.0 发布后，task-4 的低负载三编译器复核（`PERF-R2-V562.md`）给出 3 项
**真实回退**：b47_bitcount / b85_count_ones（32B 取指窗落位）与 b33_startup
（init() 4 点内联落帧槽）。v5.64.0 修掉前两项（b33 留 v5.64.1），同时落地
循环展开/LICM 的 A/B 基础设施，并清掉第一批历史缺陷（线程 teardown 夹具、
irdiff/bodydiff 假红、coverage 基线、07-gaps 台账）。

## 性能（合入态，基线 = master 官方编译器 `af8de84c`）

| 基准 | 基线 Q/C | 本版 Q/C | Δ |
|---|---:|---:|---:|
| b47_bitcount | 1.458× | **0.872×** | **−40.2%** |
| b85_count_ones | 1.532× | **0.907×** | **−40.8%** |
| b74_accum_poly | 1.504× | **1.276×** | −15.2% |
| b78_sum_digits | 1.365× | **1.243×** | −8.9% |
| b68_bit_matrix | 1.514× | 1.417× | −6.4%（归 task-10） |

- 76 项全表：Δratio 中位 −0.1%、p90 +3.8%，**无 >2% 真实回归**（min-of-10 +
  复测收口）；侧收益 b14 −17.4%、b76 −14.2%、b71 −8.5% 等。
- `--no-scalar2` 关闭时 83/83 源产物逐字节同 v5.63 基线。

## 三条线

### 1) 标量 codegen 窄修批（task-7，bit 25 = `--no-scalar2`）

回边短跳、`sar $1` 后 `test` 消除、poly 三链就地化、常数除法搬移收紧、
有符号魔数 gcc 同形（1074 万组模型验证）。b47/b85 内层体 23B→16B，落进
单 32B 取指窗；b74/b78 去掉纯搬移。7 条正/负夹具 + 三端（ELF/PE/A64+qemu）
判据；报告 `SCALAR2-REPORT.md`。

### 2) 循环展开/LICM 基础设施（task-8，bit 23/24）

`--no-unroll` / `--no-licm` 两个 A/B 开关；形参界"上界被写"保守拒绝展开；
展开体 4 份副本复用同一外提值（默认预头 BINI=1、循环体 0 条）；审计脚本
接入常备回归。505 份语料开关一致性 0 不一致；b53 已比 C 快 6.6–11.1%
（任务书 8% 目标前提被实测推翻）。报告 `UNROLL-LICM2-REPORT.md`。

### 3) 缺陷清账第一批（task-11）

s67_thread_elf 线程 teardown flake 夹具稳定化（sleep_ms(30)，判据不放宽，
1000 次 rc=0）；irdiff 两处假红修复；bodydiff 补 `_qp.qex` 生成 + 缩进修复；
qlmc_coverage 基线 72→74；07-gaps §7.80；E-gate 八项实测。台账
`DEFECT-LEDGER-V563.md`。

## 门禁与证据

## 门禁与证据（release 提交 `149be914`，编译器 md5 `c0a5e94a`）

- `gate_all` **24/24 PASS**（exit 0，head `149be914`，dirty=0）：qlmc_test 825/0、
  elf_diff 323/0/4、gfx 25/0/1、bootstrap q1==q2、autovec 82/0/5、ucore PASS。
- 自举：q1==q2（gate）；q2→q3→q4 逐字节（q3==q4=`c0a5e94a`）。
- 76 项 A/B（`PERF-V564.md`）：中位 0.997×、几何 0.976×；b47/b85 0.587、
  b74 0.766、b78 0.940；无 >2% 可判定回归；全表 Q/C 中位 1.095×（v5.63 为 1.131×）。
- 三端：A64 12 级 PASS；A64 执行级全量 455 例 DIFF/TIMEOUT/EXEC_ERR=0；
  elf_diff 323/0/4。win 套件基线证据见 `THREEEND-V562-FULL.md`。


## 已知问题

- **b33_startup**（+348.6%）未修 → task-15（v5.64.1）：init() 4 点内联后
  3 份累加器落帧槽。
- b68_bit_matrix 1.417× → task-10（LICM/分配器 + vec push 快路径）。
- 17 项 +3–9.5% 小位移（13 项两趟同向）→ task-15 复查。
- P-D `i*C` 归纳强度削减未实现（INDUCT-LEA-REPORT §1.4）。
- 版本开关位：`SW_TARGET` 19=`--no-induct`、20=`--no-lea`、21=`--no-inplace`、
  22=`--no-avxf`、23=`--no-unroll`、24=`--no-licm`、25=`--no-scalar2`。
