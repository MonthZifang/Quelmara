# v4.293 — PE `SizeOfStackReserve` 从 1 MB 对齐到 stage-0 的 16 MB

- 日期：2026-12-13
- 版本：v4.293（base `3d5ac66` = v4.291）
- 任务：**产物正确性** —— 两侧 PE 头必须同代（栈预留）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（PE 可选头**一个 u64 字段**）、
  `tests/selfhost/s95_deep_recursion.qma`（新夹具）、`tests/qlmc_test.py`（CASES）、
  `tests/run_win_tests.py`（新增 `test_stack_reserve` 头对拍）。

## 现象：两侧产物头不一致

```
stage-0 产物: SizeOfStackReserve = 0x1000000 (16 MB)   SizeOfStackCommit = 0x1000 (4 KB)
qlmc   产物: SizeOfStackReserve = 0x100000  ( 1 MB)   SizeOfStackCommit = 0x1000 (4 KB)
```

## stage-0 写 16 MB 的确切位置与理由（源码为准）

`tools/stage0/qlm_pe.py:424`：

```python
# Reference-codegen frames are larger than qlmc's. Recursive lowering of
# the compiler itself exceeds the Windows 1MB default (STACK_OVERFLOW).
# Reserve virtual address space only; commit remains demand-paged at 4KB.
struct.pack_into("<Q", o, 72, 0x1000000)            # stack reserve 16MB
struct.pack_into("<Q", o, 80, 0x1000)               # stack commit 4KB
```

**理由原文**：参考实现（stage-0 自己的 C 运行时产物）**帧比 qlmc 大**，
**编译器自身的递归 lowering 超过 Windows 默认 1 MB 栈 → STACK_OVERFLOW**；
所以只预留**虚拟地址空间**（commit 仍 4 KB，按需分页，不浪费物理内存）。

qlmc 侧的历史包袱正好相反：它早期做过"按实际帧用量给栈"的优化
（`qlmc.qma` 里那段 `MAX_SLOT*8 = 4096` 的注释），但**PE 头的 reserve
一直写 1 MB** —— 于是 qlmc 产物的递归深度上限 = 1 MB / 每帧字节数，
深递归程序在 qlmc 产物上更早栈溢出，而 stage-0 产物正常。这是**产物头**
决定的差异，跟程序本身对不对无关。

## 修法

只改 SSE 头里那**一个 u64**：`0x100000` → `0x1000000`；commit 保持 `0x1000`
（与 stage-0 一致）。改动面 = 一行 + 注释。

## 为什么"改前必红"用**头对拍**而不是深递归

Wine **不按 PE 的 `SizeOfStackReserve` 限制栈增长**：实测 1 MB 与 16 MB 产物
在**同一深度**（N=600000）一起崩 —— 运行时在本地量不出差异。所以：

* **判据**：读产物 PE 可选头 offset 72/80 的两个 u64，与 stage-0 逐字段比；
* **运行时夹具**：`s95_deep_recursion.qma`（递归 10000 层，钉住
  `sum(1..10000) = 50005000`）—— 它保证"16 MB 下深递归能跑"，但**不能**
  作为改前必红的证据（wine 不强制 reserve）。

## 验证

| 项 | 结果 |
|---|---|
| PE 头对拍（`objdump -p`） | qlmc 与 stage-0 **逐字段一致**：reserve `0x1000000`、commit `0x1000` |
| 改前必红 | 基线 v4.291 产物 `SizeOfStackReserve = 0x100000`（1 MB） |
| s95 四格 | PE **IDENTICAL**、ELF **IDENTICAL**（`deep recursion ok`） |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=264 FAIL=0**（基线 262 + s95 的 2 条） |
| `std/**/*.qma -lib` | 70/71（仅 `std/park_linux`） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | 92 个，失败集合不变（仅 `s50_syscall`） |
| `bootstrap_test.py --strict` | PASS —— **`[2]` 90/90 组仍绿**（所有 PE 产物头一起变、变一致） |
| `run_win_tests.py`（含 `case_parallel_j4_gate`） | 见验收汇报（P0 门禁比的是 `-j1` vs `-j4`，两侧一起变） |

## 一般化

> **凡"两侧产出同一种容器格式"，就要有一条"容器头逐字段对拍"的门禁。**
> 程序行为对拍抓不到头字段差异（栈/堆预留、子系统版本、DllCharacteristics）——
> 它们只在**特定负载**（深递归、大堆）下才表现出行为差异，而且往往先在
> 真实 Windows 上暴露，本地 Wine 复现不出来。
>
> **判据放哪儿**：放进现有的产物结构测试（`run_win_tests.py` 的 PE 段），
> 读魔数后面的固定 offset —— 比"跑一个深递归看会不会崩"稳定得多。
