# v4.147 — 比较—分支折叠（CMPI + JZ/JNZ → JCMPI）：76 项产物合计 −832 B

- 日期：2026-11-28
- 任务：`if a < k` / `while a >= k` 这类形状每条都发 **7 条指令**：
  `cmp / setcc al / movzx rax,al / store v / load rax,v / test rax,rax / jcc`。
  折叠成 `cmp + jcc` 只要 **2 条**。
- 影响面：编译器（stage-1 新增优化 pass `_opt_cmpi_branch`）

## 改动

新增 `_opt_cmpi_branch(fc, use, ndef)`，接在流水线**最后**（`_opt_thread_jumps`
之后、非负分析之前）—— 它依赖刚重算过的精确 `use`/`ndef` 单定义单使用判定。

**变换**：
```
CMPI dst=v, a=x, b=<setcc cc>, imm=k
<NOP…>
JZ   a=v                                  ; v==0 就跳
```
→
```
JCMPI dst=<jcc inv(cc)>, a=x, b=k, imm=<原分支目标>
<NOP>
```

**等价性**：
- `JZ` 在 `v == 0` 时跳，`v == 0` 恰好是 `(x cc k)` 为假 → 目标码 `inv(cc)`；
- `JNZ` 在 `v != 0` 时跳 → 目标码保持 `cc`；
- setcc(0x90..0x9F) 与 jcc(0x80..0x8F) 一一对应（差 0x10），`inv(cc) = cc ^ 1`
  对全部 8 组成立（e/ne l/ge le/g b/ae be/a s/ns p/np）；
- 要求 `v` **单定义、单使用、非 pinned** —— `use[v]==1` 保证唯一读者就是这条
  分支，删掉 CMPI 不影响任何其它读者。

## 收益：**体积收益，速度中性**

| 项 | 结果 |
|---|---|
| 全量 76 个 ELF 产物 | **412023 → 411191 字节（−832 B）** |
| b22_knapsack / b28 / b23 / b44 / b18 交错 A/B 各 5 轮 | **全部区间重叠（噪声）** |
| b79_binary_tree | 首轮看着像回退，**7 轮复测确认区间重叠**（旧 1158.8–1170.8 vs 新 1155.1–1164.4） |

即：**测不出速度收益，判体积收益**（与 v4.129 / v4.136 / v4.137 同口径）。

## 验证

| 项 | 结果 |
|---|---|
| `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=136 FAIL=0**（含 selfhost 42、-j1==-j4 并行确定性） |
| `python3 tests/bootstrap_test.py --strict` | **PASS**：stage-2 == stage-1 逐字节（42/42 组）、stage-2 == stage-3 不动点、错误路径退 2 |
| `build/qlmc.exe` sha256 | `1c9c8eb7…b83918ee8`（即实测用的那个二进制） |

## 已知边界 / 遗留

- 只处理**紧邻**（中间只允许 NOP，窗口 8 条）的 `CMPI` → `JZ/JNZ`。跨基本块
  的比较—分支不折叠（那条路径上 `v` 可能还有别的读者，单使用判据会挡住）。
- 只折叠 `JZ`/`JNZ`；`CMPI` 后接 `JCMP`（与另一变量比）的不在此列。
- 正确性由 `use/ndef` 保证，不依赖任何别名推理。
