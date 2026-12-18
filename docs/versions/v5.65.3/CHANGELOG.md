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

<!-- GATE_SECTION -->

## 六、已知问题

1. b3/b77 为 algorithmic，Q/C 不适用；需要另立"递归开销"基准（非 fib 形状）。
2. b68 push 快路径（不增 vreg 版）、P-D `i*C`、A64 点积 NEON 分块仍待。
3. `07-gaps` D06/D08/§4.8/§4.11/§7.74 等残余仍待缺陷线。
