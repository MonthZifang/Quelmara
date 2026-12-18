# v5.65.3 CHANGELOG —— c==1 fib 形自递归 DP 化 + OP_BINI.b 诊断缺陷修复 + 测试执行器收口

> 日期：2026-12-18（UTC）　基线：v5.65.2 → 本版 `VERSION` = **5.65.3**

## 一、版本定位

v5.65.3 把 binrec 的 `c==1` 形状从"累加器循环"再进一步降为 **lag-2 双累加器
DP（调用数 0）**，并修掉 `_ir_emit` 把 `OP_BINI.b`（子操作码）误当 vreg 校验的
潜伏诊断缺陷；顺带收口测试执行器（`run_win_tests._sp_run` 统一走共享
`tests/sp_run.py` + setsid 逃逸管道持有者清扫）。

**重要口径**：b3/b77 在本版变为 **algorithmic（O(2^n)→O(n)）**，不再度量递归
调用开销，Q/C 比值对这两项**没有跨语言意义**，基准表按 `algorithmic(binrec-dp)`
标注。

## 二、c==1 fib 形 DP 化（task-27）

- 实现：`_binrec_try` 对 `c==1` 形状发 lag-2 双累加器（cnt=n-(B-1)；
  a=B-2; b=B-1; while cnt { t=a+b; a=b; b=t; --cnt }; return b），**调用数 0**；
  `c>=2` 原累加器路径一行未动；仍受 `--no-binrec` 开关、A64 不接。
- 数字（交替 min-of-11 ×2 轮）：b3 **4.84–5.00 ms → 210–213 ns**
  （C gcc -O2 2.45–2.52 ms）；b77 **425–427 µs → 187–192 ns**（C 230 µs）。
  stdout 首行 `832040` / `75025`、rc=0 逐字节一致。
- 产物同一性：76 项×{默认,--no-binrec}×{ELF,PE}=304 份，默认仅 b3/b77 变
  （148/148 其余同），`--no-binrec` **152/152 同基线**；c2/c3 irdump 一字不差。
- 全语料 sweep：339 份 tests/*.qma → 270 同 / 7 变（binrec_pos + 6 个既有
  fib 形）/ 62 两侧编不过 / **0 单侧**，7 变份 stdout+rc 全同。
- 三端：pos/neg 的 ELF + wine PE + qemu A64 stdout/rc 全同；A64 产物同基线
  （b3/b77 A64 缺 RT_34，两侧一致编不过，pre-existing）。
- 自举：base `aad8e838` → **q1==q2==q3=`ddf3c9b0`**（1,965,568 B）。
- 夹具/门禁：`binrec_dp_test.py` 31 PASS/0 FAIL；`binrec_ab_test` 5/5；
  `run_win_tests` 接入 `case_binrec_dp`。
- 报告：`docs/reports/BINREC-DP-REPORT.md`（含解读边界与风险：深栈语义变化、
  B≤0 时 n≈INT64_MAX 计数溢出、c≥2 未 DP、A64 未接）。

## 三、`OP_BINI.b` 误判 vreg 的潜伏诊断缺陷修复（同 task-27）

`_ir_emit` 对 `OP_BINI` 的 `b` 字段（子操作码，如 `OP_SUB=4`）误按 vreg 校验，
DP 在函数开头发 BINI 时会被误杀（"OP 57 的 b=4 超出 vreg 表"）。修法：只对
超界 BINI 跳过诊断/vend，`b` 在表内保持原行为。语义/产物对既有程序不变。

## 四、测试执行器收口（spguard2 合入）

`run_win_tests._sp_run` 改为薄包装走共享 `tests/sp_run.py`（rc=124 /
stderr `timeout` 判据不变）；`sp_run` 超时路径新增 Linux「管道 inode 持有者」
清理（杀 setsid 逃逸且持本次管道的孙进程，不按 env、不误杀）；自检升级到
**21 项 PASS**。报告：`docs/reports/SPRUN-GUARD2-REPORT.md`。

## 五、门禁与三端

### 5.1 门禁（发布树 `c281877b`，编译器 `ddf3c9b0`）

`gate_all --compiler build/qlmc.exe` → **24/24 PASS / 0 FAIL / 0 SKIP**
（exit 0，`/tmp/gate_v653/summary.json`，head `c281877b`，dirty 0，72m55s）：
qlmc_test **887/0**（42m33s）、elf_diff **350/4/0**（18m52s）、
bootstrap `q1==q2==ddf3c9b0`、gfx 25/0/1、autovec/autovec_dot、ucore 全 PASS。

### 5.2 自举

q1 = `ddf3c9b0`（v5.65.2 编译器 aad8e838 编本版源码）→ **q2 == q3 == `ddf3c9b0`**
（1,965,568 B）；gate bootstrap `q1==q2` PASS。

### 5.3 性能回归门禁（`perf_gate`，76 项 vs 冻结基线 = v5.64.1 发布编译器）

**PASS**（exit 0，起跑 loadavg 1.79，`/tmp/v653gate/perf/summary.json`）：
**真实回归 0**、改善 7、存疑 2、体积回归 0；体积 556,013 B（+1.38%）。
- 改善：b3 **−100.0%**、b77 **−100.0%**（**algorithmic(binrec-dp)，O(2^n)→O(n)，
  Q/C 对这两项不再有跨语言意义**，表中仅作"不再计时递归"的记录）、
  b33 −75.8%、b61 −17.8%、b23 −15.0%、b52 −13.5%、b48 −13.1%。
- 存疑：b42_matrix_transpose +14.4%（漂移 10.6%）、b86_matrix_diag +15.6%
  （4 趟合并 +12.9%、漂移 43.9%），均在 10–20% 带内，非判定回归。
- 76 项产物：默认仅 b3/b77 变（148/148 其余逐字节同基线）；
  `--no-binrec` **152/152 同基线**。

### 5.4 三端

- **A64 12 级：12 PASS / 0 FAIL / 0 SKIP**（122.33 s，628 子项 PASS + 84 SKIP，
  `/tmp/v653gate/a64.log`）。
- A64 执行级 sweep：**476 例无分叉**（SAME 295 / ENV_DIFF 2 / A64_REJECT 93 /
  SKIP_BOTH 81 / SKIP_TIMEOUT 5；DIFF/TIMEOUT/EXEC_ERR=0，131.9 s）。
- `run_win_tests`（sp_run 加固 runner）：**340 通过 / 1 测试链超时假红 /
  17 平台性跳过**（358 条判定，4156.1 s）；唯一失败为 `[9b]` stage-0 自建 stage-1
  超过 sp_run 默认 600 s（空载冷编 748.6 s、缓存命中 0.22 s，产物同 md5）→ 测试链
  超时阈值不足，非产品失败；同套件自举五级链/parser/并行门禁与 gate_all qlmc_test
  887/0 均 PASS。修复登记 task-42；完整证据 `V653-RELEASE-GATE.md` §6.1/§6.2。


## 六、已知问题

1. b3/b77 为 algorithmic，Q/C 不适用；需要另立"递归开销"基准（非 fib 形状）。
2. b68 push 快路径（不增 vreg 版）、P-D `i*C`、A64 点积 NEON 分块仍待。
3. `07-gaps` D06/D08/§4.8/§4.11/§7.74 等残余仍待缺陷线。
