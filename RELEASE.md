# v5.65.3 交付总览 —— c==1 fib 形自递归 DP 化 + OP_BINI.b 诊断缺陷修复 + 测试执行器收口

> 日期：2026-12-18　基线：v5.65.2 → 本版 `VERSION` = **5.65.3**

## 这一版做了什么

binrec 的 `c==1` 形状从累加器循环再降为 **lag-2 双累加器 DP（调用数 0）**；
修掉 `_ir_emit` 把 `OP_BINI.b` 误当 vreg 的潜伏诊断缺陷；测试执行器收口
（`run_win_tests._sp_run` → 共享 `tests/sp_run.py` + setsid 逃逸管道清扫）。

**口径**：b3/b77 自本版起是 **algorithmic（O(2^n)→O(n)）**，不再度量递归调用
开销，Q/C 对这两项无跨语言意义，基准表标注 `algorithmic(binrec-dp)`。

## 关键数字

| 项 | 前 | 本版 |
|---|---:|---:|
| b3_recursion（algorithmic） | 4.84–5.00 ms | **210–213 ns** |
| b77_rec_fib（algorithmic） | 425–427 µs | **187–192 ns** |
| 76 项产物（默认） | — | **148/148 其余逐字节同基线** |
| `--no-binrec` | — | **152/152 同基线** |
| 自举 | — | **q1==q2==q3==`ddf3c9b0`** |

## 三条线

1. **c==1 fib 形 DP 化**（task-27）：`_binrec_try` lag-2 双累加器；c≥2 路径
   未动；`--no-binrec` 门控；A64 不接。报告 `BINREC-DP-REPORT.md`。
2. **OP_BINI.b 诊断修复**：子操作码不再被当 vreg 校验，DP 函数开头可正常发
   BINI；既有程序产物不变。
3. **测试执行器收口**（spguard2）：`_sp_run` 统一 + 逃逸管道清理，自检 21 项。

## 门禁与证据

## 门禁与证据（发布树 `c281877b`，编译器 `ddf3c9b0`）

- `gate_all` **24/24 PASS**（dirty 0，72m55s）：qlmc_test 887/0、elf_diff 350/4/0、
  bootstrap q1==q2==ddf3c9b0、gfx 25/0/1。
- `perf_gate` **PASS**（真实回归 0、改善 7、存疑 2）：b3/b77 **algorithmic
  −100%**（O(2^n)→O(n)，Q/C 不适用）、b33 −75.8%、b23 −15.0%、b48 −13.1% 等；
  存疑 b42 +14.4%、b86 +15.6%（带内）。
- A64 12 级 **12/12**；sweep **476 例无分叉**。
- win 全量：发布后补证（v5.65.1 树同 runner 340/0/17）。
- 报告：`docs/reports/BINREC-DP-REPORT.md`、`SPRUN-GUARD2-REPORT.md`。


## 已知问题

1. b3/b77 algorithmic，Q/C 不适用；需另立递归基准。
2. b68/P-D/A64 NEON 点积分块仍待；`07-gaps` 残余待缺陷线。
