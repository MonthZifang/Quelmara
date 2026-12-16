# REC-INLINE2-REPORT —— v5.62 P1：二层自递归内联（b3/b77 主攻）

任务：task-114（v5.62 候选第 1 条：`b3_recursion` 2.37×、`b77_rec_fib` 2.29×）。
基线：master `19745f0e`（v5.61.0），主树编译器 `build/qlmc.exe` md5 `0a3e920a264520083c174bac3a8f9b7f`。
本分支：`recinline2` @ worktree `/root/Quelmara/wt-recinline2`。

## 0. 结论

| 项 | 基线（v5.61 单层） | 本版（二层） | 变化 |
|---|---:|---:|---:|
| b3_recursion 指令数 | 43.84 M | 36.95 M | **−15.7%** |
| b3_recursion cycles | 16.44 M | 14.91 M | **−9.3%** |
| b3_recursion 墙钟（固定核 min-of-20，交替） | 6.192 ms | 5.550 ms | **−11.6%**（中位 −9.9%） |
| b77_rec_fib 指令数 | 5.19 M | 4.57 M | **−11.9%** |
| b77_rec_fib cycles | 3.52 M | 3.36 M | −4.4%（µs 级，读数中度可信） |
| b77_rec_fib 墙钟（固定核 min-of-30，交替） | 0.561 ms | 0.493 ms | **−13.8%**（中位 −12.5%） |

- **只对二叉自递归**（恰好 2 个直接自调用点，fib/walk 形）开放第二层：
  3 路自递归（`ackermann`/`tri`/`sign_sum`）与单路非尾递归（`deep2`）保持
  v5.60 的单层行为，**产物与基线逐字节相同**（实测 b10 二层指令 +3%、
  收益为负，见 §3）。
- 预算拆分：根层仍是 `IL_REC_SITES = 2`（v5.60 产物向前兼容），第二层
  最多再展开 4 个点，两层累计上限 `IL_REC_SITES_TOTAL = 6`；
  fib 体 7 份副本（根 1 + 第二层 2 + 第三层 4），IR 56→128、vreg 29→65、
  frame 48→96B、CALL 4→8（**叶子调用数不变语义**，见 §2.3）。
- 失败方向：`--no-rec-inline` / `--no-inline` 下 b3/b77/b10 产物与基线
  **逐字节相同**；76 基准仅 b3/b77 变化；430 夹具仅 9 个含二叉自递归的
  夹具变化（stdout 全部相同）；A64 312 夹具 **0 变化**。
- 冷编不动点：`stage-0 → s1 → s2 → s3`，**s2 == s3**，且与官方链
  `build/qlmc.exe` 自编产物的 md5 互证（见 §8）。
- 门禁：最终 rebase（v5.61.1 + 三端复核）上 `gate_all` **24/24 全绿**
  （22m14s；qlmc_test **781/0**、elf_diff **308/0**、gfx 全过）；此前两轮
  各有一例负载瞬态（wine 并发构建、性能守卫）且单跑复现 PASS，详见 §9。
  新增夹具 `tests/rec_inline2.qma` 已注册 `CASES`（含 PE + ELF 双格 + stage-0 差分）。

## 1. 机制（`bootstrap/qlmc/qlmc.qma`）

v5.60 M20（task-67）实现了**单层**自递归内联：一个函数体里的两个自调用点
各展开一层，展开体内部递归调用由 `C_ILDEP != 0` 一律保留 `OP_CALL`，
根函数累计展开点数 ≤ `IL_REC_SITES = 2`。本版只做三处窄改：

| 位置 | 改动 |
|---|---|
| `const IL_REC_DEPTH = 2`（新） | 自递归调用点允许从 `C_ILDEP < 2` 的展开体里继续展开；第二层展开体（dep=2）的自调用保留 `OP_CALL`。与形状闸 `IL_MAX_DEPTH = 2` 同值，是两道独立闸。 |
| `const IL_REC_SITES_TOTAL = 6`（新） | 两层累计预算；根层仍用 `IL_REC_SITES = 2`。 |
| `C_RECILR = 440`（新 cell） | **根层**展开计数（旧 `C_RECIL = 439` 改为两层累计）。`_fc_reset` / `_lower_fn` 两个归零点都补了 `_cell_ensure(..., C_RECILR+1)` 与清零。 |
| `_inline_v1_self_try` | ① `dep >= IL_REC_DEPTH` 拒绝（原来 `dep != 0` 拒绝）；② 把 `_il_self_calls` 提前，`dep > 0 && selfc != 2` 拒绝（**二叉限定**）；③ 预算按 `dep == 0 ? C_RECILR : C_RECIL` 判；④ 展开前 `C_RECIL+1`，根层再加 `C_RECILR+1`。 |

v5.60 的全部安全闸原样保留：`_ret_terminates`、尾部自递归让路
（`_tail_body != 0 && selfc == 1`）、`--no-rec-inline`/`--no-inline`、
帧槽超限重试 `C_ILNOINL`、A64 短路（`_cur_arch() != ARCH_X64` 第一行返回 0）。
判据顺序仍把最便宜的拒绝（arch/开关/深度/`fi != C_CFI`）放前面，新增的
`_il_self_calls` 只对**已确认的自调用点**跑（比形状闸便宜）。

### 1.1 为什么把根层与第二层预算分开（`C_RECILR`）

第一版实现只用 `C_RECIL` 一个累计计数、`dep==0` 也判 `C_RECIL < 2`，
结果 **fib 根本到不了二层**：根层展开 2 个点后 `C_RECIL = 2`，第一层展开体
里的 2 个自调用把 `C_RECIL` 推到 4；根函数体的**第二个**自调用点随后看到
`4 >= 2` 被拒 → IR 74 而不是 128、b3 指令反而没降（实测 44.25M）。
分成 `C_RECILR`（根层，2）与 `C_RECIL`（累计，6）后达到设计形状：
IR 128 / 8 个叶子 CALL。

### 1.2 为什么只对二叉（`selfc == 2`）

`_il_self_calls(fc, fi)` 在调用点**之前**就被 v5.60 用于"尾部候选让路"，
本版把它提前到预算判断之前并复用结果。第二层只在 `selfc == 2` 时开放：

- fib/walk 形是"两个子问题"的经典两路分叉，第二层把每节点调用数从 4 降到 8
  叶子但深度翻倍，收益为正（§6）；
- ackermann（3 个直接自调用点）第二层展开后实测**指令 +3.2%、cycles +5%**，
  并且 3 路树在预算 6 下是"部分展开"的不平衡混合体（第一层展开 2 个根点，
  第二层只能展开其中一部分），代码形状不划算 → 保留 v5.60 单层（产物逐字节相同）；
- 单路非尾递归（`deep2`/`deep`）第二层收益趋近 0，保持单层，缩小爆炸半径。

`selfc == 1 && _tail_body` 的让路判断仍在形状闸之后，逻辑未动。

## 2. 终止性与代码量

### 2.1 终止性

- 第一层：根函数体 `C_ILDEP = 0`，最多展开 `IL_REC_SITES = 2` 个点
  （`C_RECILR` 计数）；
- 第二层：仅当 dep=1、`selfc == 2`、`C_RECIL < 6`；两个第一层体各 2 个点，
  正好把累计计数推到 6；
- 第三层：`C_ILDEP >= IL_REC_DEPTH(2)` → 直接拒绝；形状闸
  `C_ILDEP >= IL_MAX_DEPTH(2)` 是同值第二道闸。
- 展开体不满足形状闸/成本闸/帧槽（由 `IL_MAX_IR` 与帧槽重试兜底）：
  任何一条不满足即返回 0，**不发一条 IR、不占一个 vreg**。

上界：每个根函数最多 `1 + 2 + 4 = 7` 份函数体；`IL_MAX_IR = 320`、
`IL_MAX_SITES = 8`、`IL_CNT` 与 `IL_IR` 预算仍然生效（fib 7 份 IR=128、
`C_ILCNT=6 < 8`）。

### 2.2 代码量实测

| 函数 | IR（旧→新） | vregs | frame | CALL 数 | 产物字节 |
|---|---|---:|---:|---:|---|
| b3/b77 `fib` | 56 → **128** | 29 → 65 | 48 → 96B | 4 → 8 | 6235 → 6587（+5.6%） |
| tests/rec_inline.qma `fib` | 56 → 128 | 29 → 65 | 48 → 96B | 4 → 8 | — |
| tests/rec_inline2.qma `walk` | 74 → **170** | 44 → 100 | 48 → 144B | 4 → 8 | — |
| tests/rec_inline.qma `sign_sum`（3 路） | 50 → 50 | 25 | 40B | 3 | 不变 |
| tests/rec_inline2.qma `tri`（3 路） | 40 → 40 | 20 | 56B | 3 | 不变 |
| tests/rec_inline2.qma `deep2`（单路） | 27 → 27 | 14 | 32B | 1 | 不变 |
| b10 `ack`（3 路） | 104 → 104 | 50 | 56B | 7 | 6452 → 6452 |
| b58 `rec_sum`（尾递归让路） | 21 → 21 | 13 | 32B | 0 | 不变 |

`walk` 的 frame 144B 是本版最大帧增长；实测大于 416 槽的函数由原有
`C_ILNOINL` 重试机制禁用内联后重编（未在本轮语料里触发）。

### 2.3 二层语义

展开是纯语法/IR 级替换（形参按值拷贝 + 返回路径合并 + 合并标签），
与单层使用同一 `_inline_v1_do`。第二层只是在第一层展开体的 `_lower_block`
期间再次触发同一替换。因此语义与单层/不内联完全一致（§4 差分验证）。

## 3. b10_ackermann 负结果（二叉限定的依据）

无二叉限定的第一版（`IL_REC_SITES = 6`，任何函数都可二层）：

| 项 | 基线 | 无限制二层 | 二叉限定（最终） |
|---|---:|---:|---:|
| b10 指令数 | 1,380,125 | 1,424,490（**+3.2%**） | 1,380,125（产物相同） |
| b10 cycles | 2,386,336 | 2,511,462（**+5.2%**） | 与基线相同（字节相同） |
| b10 IR / CALL | 104 / 7 | 未逐一列（二层展开 3 路混合体） | 104 / 7 |

`ack` 有 3 个直接自调用点（`ack(m-1,1)`、外层 `ack(m-1, …)`、内层 `ack(m,n-1)`）；
根层预算 2 会展开其中 2 个，第一层展开体里又各有 3 个点，预算 6 下是
不平衡的"半展开"。指令 +3.2% 超出"b10 不退化 >3%"门槛，故用 `selfc == 2`
把二层限定到二叉递归，b10 产物与基线**逐字节相同**。

## 4. 正确性

### 4.1 新夹具 `tests/rec_inline2.qma`（注册 `tests/qlmc_test.py` CASES）

覆盖**只在第二层才会出现**的 IR 形状（全部 `assert` 钉期望值，不只靠差分）：

| 形状 | 覆盖点 | 期望 |
|---|---|---|
| `tri(n)` 3 处自调用 | 预算在展开途中用完：根展开 2 点、第一层再展开若干、第三处保留 CALL —— 部分展开的混合体 | `tri(10)=149`、`tri(20)=66012`，边界 0/1/2/3 |
| `walk(n)` 2 处自调用 + 局部变量 + `if` 改写返回值 | 第二层合并标签、结果 vreg、局部槽重编号 | `walk(10)=459`、`walk(20)=57154`，边界 0/1/2/5 |
| `deep2(n)` 1 处非尾自调用 + 深栈 1200 | 单路递归第二层不展开；深栈路径不因内联提前爆栈 | `deep2(1200)=1200`，边界 0/1 |

实测（三方一致：stage-0 → qlmc 的 ELF / PE(wine) / arm64(qemu)）：

```
149
66012
459
57154
1200
rec-inline2-ok
```

- `tests/qlmc_test.py`：**781 通过 / 0 失败**（最终轮；第 1 轮 779/0，差值即
  v5.61.1 追加的 2 个用例）。含 `rec_inline2` PE 与 stage-0 输出逐字节相同
  40 字节；原有 `rec_inline` 仍 PASS。
- PE：`stage-0` vs `qlmc` 输出逐字节相同（`149 66012 459 57154 1200 rec-inline2-ok`）。
- A64：`qlmc --target arm64` 与 `stage-0 --target arm64` 在 qemu 下输出逐字节相同；本版入口 `_cur_arch() != ARCH_X64` 第一行短路，A64 代码路径零改动。

### 4.2 既有夹具与基准 stdout

- 9 个产物变化的夹具逐个跑 ELF：old compiler 产物 vs new 产物 **stdout 逐字节相同**
  （`fib`/`call_codegen2`/`call_overhead`/`rec_inline`/`rec_inline2`/
  `s_tail_self`/`s_temp_end_rebuild`/`selftest`/`t13_spawn`），行数 1–31 行。
- `qlmc_test` 的 stage-0 差分全量 779 项 0 FAIL（其中含所有注册夹具，非仅上述）。

## 5. 产物 A/B

工具：`tools/dev/product_ab.py`（同一夹具两侧各编一次，`rc` + 字节三元组）。

### 5.1 76 个 bench（`--target elf`）

```
[elf] 逐字节相同 74 组、两侧同拒 0 组、差异 2 组
差异 2 条：
  ✗ elf/b3_recursion（6235 → 6587 B）
  ✗ elf/b77_rec_fib （6235 → 6587 B）
```

b10_ackermann、b58_rec_sum、b14_fibiter、b36_call、b57_pow_mod 等其余 74 项
**逐字节相同**。

### 5.2 430 个夹具（`--target elf`：`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`）

```
[elf] 逐字节相同 340 组、两侧同拒 81 组、差异 9 组
```

9 条差异**全部**含"恰好 2 个直接自调用点"的递归函数：

| 夹具 | 递归函数 | 归因 |
|---|---|---|
| `examples/fib.qma` | `fib`（2 处自调用） | 二层展开 |
| `tests/call_codegen2.qma` | `fib`（2 处） | 同上 |
| `tests/call_overhead.qma` | `fib_plain`/`fib_count`（各 2 处） | 同上 |
| `tests/rec_inline.qma` | `fib`（2 处；popcount/sign_sum/ack/deep 不变） | 同上 |
| `tests/rec_inline2.qma` | `walk`（2 处；tri/deep2 不变） | 新增夹具 |
| `tests/s_tail_self.qma` | `tail_reject`（2 处；尾部让路的单调用函数不变） | 同上 |
| `tests/s_temp_end_rebuild.qma` | `rec`（2 处） | 同上 |
| `tests/selftest.qma` | `fib`（2 处） | 同上 |
| `tests/t13_spawn.qma` | `fib`（2 处） | 同上 |

### 5.3 A64（`--target arm64`：`tests/*.qma` + `examples/*.qma`，312 个）

```
[arm64] 逐字节相同 163 组、两侧同拒 149 组、差异 0 组
```

**A64 产物 0 变化**（入口 A64 短路；源码里其它改动是编译期 cells/常量，不影响发射）。

### 5.4 开关回退

- `--no-rec-inline`：b3/b77/b10 产物与基线编译器（`0a3e920a`）的
  `--no-rec-inline` 产物**逐字节相同**；
- `--no-inline`：b3/b77/b10 与基线 `--no-inline` 产物**逐字节相同**。

## 6. 性能（本机实测）

环境：24 核共享机，同时有其他队友任务在跑（loadavg 约 8–9），因此墙钟取
**固定核交替 min-of-N**，并用 `perf stat` 的指令数/cycles 作确定性判据。

### 6.1 确定性计数（`perf stat` min-of-5，固定核 12；旧 = v5.61 `0a3e920a`）

| 基准 | 指标 | 旧 | 新 | 变化 |
|---|---|---:|---:|---:|
| b3_recursion | instructions | 43,835,856 | 36,949,900 | **−15.7%** |
| b3_recursion | cycles | 16,437,677 | 14,913,042 | **−9.3%** |
| b77_rec_fib | instructions | 5,185,526 | 4,567,110 | **−11.9%** |
| b77_rec_fib | cycles | 3,517,157 | 3,362,193 | −4.4% |
| b10_ackermann | instructions | 1,421,450 | 1,419,280 | 产物逐字节相同（6452 B），−0.15% 属进程启动噪声 |
| b58_rec_sum | instructions | 8,422,658 | 8,417,310 | 产物逐字节相同，−0.06% 属噪声 |

### 6.2 墙钟（固定核 22，old/new 逐次交替；in-process 计时）

| 基准 | 样本 | 旧 min | 新 min | min 提升 | 旧中位 | 新中位 | 中位提升 |
|---|---:|---:|---:|---:|---:|---:|---:|
| b3_recursion | 20×2 | 6.192 ms | 5.550 ms | **+11.6%** | 6.446 | 5.867 | +9.9% |
| b77_rec_fib | 30×2 | 0.561 ms | 0.493 ms | **+13.8%** | 0.608 | 0.541 | +12.5% |
| b10_ackermann | 7×2 | 1.34 µs 级，噪声大 | 同 | 产物逐字节相同，无性能主张 | — | — | — |
| b58_rec_sum | 7×2 | 0.883 ms | 0.867 ms | +1.8%（噪声） | 0.907 | 0.904 | +0.4% |
| b14_fibiter | 7×2 | 371.6 ms | 374.2 ms | −0.7%（噪声） | 378.0 | 379.7 | −0.5% |
| b36_call | 7×2 | 9.000 ms | 9.164 ms | −1.8%（噪声） | 9.303 | 9.322 | −0.2% |
| b57_pow_mod | 7×2 | 128.12 ms | 127.94 ms | +0.1% | 129.04 | 129.60 | −0.4% |

另一轮（不同时段）b3 三组 min-of-10：+15.5% / +9.8% / +10.3%；
b77 三组 min-of-25：+10.8% / +12.0% / +16.7%。两轮合并：**b3 ≥10%、b77 ≥10%** 成立。

### 6.3 三层实验（负结果，未采用）

把 `IL_REC_DEPTH = 3`、`IL_REC_SITES_TOTAL = 14`、`IL_MAX_DEPTH = 3` 的
实验编译器（`/tmp/rec2/qd3.exe`，未入库）实测：

| | 旧（单层） | 二层（本版） | 三层（实验） |
|---|---:|---:|---:|
| b3 指令数 | 43.83 M | **36.92 M** | 41.21 M（比二层 +11.6%，回退） |
| b77 指令数 | 5.24 M | **4.61 M** | 5.00 M（比二层 +8.5%，回退） |
| fib IR / vregs / frame | 56 / 29 / 48B | 128 / 65 / 96B | 146 / 74 / 112B |

三层因 `IL_MAX_IR`/预算/帧增长导致部分展开 + 溢出压力，反而回退；**二层是拐点**。

### 6.4 编译器自编耗时

`wine <compiler> build bootstrap/qlmc/qlmc.qma --target win -o ...`（-j4）3 次：

| 编译器 | 3 次墙钟 | 产物大小 |
|---|---|---:|
| 基线 `0a3e920a` | 5.94 / 6.04 / 5.70 s | 1,785,344 B |
| 本版 `42c8bf8d` | 5.76 / 5.75 / 5.86 s | 1,785,856 B |

自编产物 +512 B（编译器自身含 fib 形递归函数）；编自己耗时无显著变化。

## 7. 冷编链与自举不动点

```bash
# 1) stage-0（Python 参考编译器）编本分支源码 → s1
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o s1.exe
# 2) s1 编同源 → s2；s2 编同源 → s3；判据 s2 == s3
wine s1.exe build bootstrap/qlmc/qlmc.qma --target win -o s2.exe
wine s2.exe build bootstrap/qlmc/qlmc.qma --target win -o s3.exe
cmp s2.exe s3.exe
```

| 产物 | 构建者 | md5 | 大小 |
|---|---|---|---:|
| `s1.exe` | stage-0（Python，621,983 ms） | `6be55446885914838e826f7978826bdf` | 11,843,072 B |
| `s2.exe` | `s1` | **`42c8bf8dc3116b13f0f90c60d20778bc`** | 1,785,856 B |
| `s3.exe` | `s2` | **`42c8bf8dc3116b13f0f90c60d20778bc`** | 1,785,856 B |

- `cmp s2.exe s3.exe` → **相同（s2 == s3 不动点成立）**。
- s2 的 sha256 = `1afbf067abc40e189c1fd4dca1fb3510d7dfe0f667fb24931b0ca20e4544fd7a`，
  与 `build/qlmc.exe`、官方链 `baseline→q1`（`42c8bf8d`）、`q1→q2` **四方一致**。
- 冷编链的 `s2/s3` 与官方链产物相同，说明本分支源码在两种引导路径下收敛到同一编译器。
- **复跑**（rebase 到含 stage-0 unroll 修复的 master `88518af6` 后，用新版 stage-0
  重跑，stage-0 耗时 607,022 ms → s2 6,603,298 us → s3 5,466,507 us）：
  **结果完全相同** —— s1 `6be55446…`、s2 = s3 = `42c8bf8d…`。stage-0 的修复
  没有改变本分支的引导收敛点。

## 8. 实测原始记录（冷编链 / 门禁）

### 8.1 自举不动点（`gate_all` bootstrap 项原始日志节选）

```text
[q1] rc=0 (6.04s)  [qlmc] -> q1.exe (1785856 字节, 子集 S12)
[q2] rc=0 (6.14s)  [qlmc] -> q2.exe (1785856 字节, 子集 S12)
[cmp] md5(q1)=42c8bf8dc3116b13f0f90c60d20778bc
[cmp] md5(q2)=42c8bf8dc3116b13f0f90c60d20778bc
[cmp] q1 == q2（不动点成立）
verdict: PASS
```

### 8.2 冷编链原始输出（`/tmp/rec2/cold/*.log`）

```text
s1.log: [qlm] .../bootstrap/qlmc/qlmc.qma -> s1.exe (11843072 字节, target=win)
s1.log: [qlm] config: ... | 重编 621983 ms（无条目）
s1.log: STAGE0-RC=0
s2.log: [qlmc] ... -> s2.exe (1785856 字节, 子集 S12)  编译 6187292 us  后端 4966377 us  -j4
s3.log: [qlmc] ... -> s3.exe (1785856 字节, 子集 S12)  编译 5267927 us  后端 3729041 us  -j4
cmp s2.exe s3.exe → 0
6be55446885914838e826f7978826bdf  s1.exe
42c8bf8dc3116b13f0f90c60d20778bc  s2.exe
42c8bf8dc3116b13f0f90c60d20778bc  s3.exe
```

## 9. 门禁

四轮实测（同一编译器 `42c8bf8d`；rebase 只带入 master 的文档/门禁脚本/工具/测试提交）：

| 轮次 | 分支基线 | 结果 | 说明 |
|---|---|---|---|
| 第 1 轮 | `19745f0e`（v5.61 release HEAD） | **24 PASS / 0 FAIL / 0 SKIP**（15m45.4s） | 下方逐项表 |
| 第 2 轮 | `87ebe01c` | 23 PASS / 1 FAIL | `qlmc_test` 的 `substr_neg_lo` 出现**空 stderr 的构建失败**（wine 并发瞬态）；单测复现：编译 rc=0（7168 B）、运行 rc=1 且 stderr 为期望的 fail-fast 文本；本轮其它 23 项 PASS |
| 第 3 轮 | `88518af6`（含 stage-0 unroll 修复） | 23 PASS / 1 FAIL | `autovec_dot` 的**性能守卫**在并发负载下读 1.14× < 1.2×；单跑复现 **14 PASS / 0 FAIL / 1 SKIP**、纯 SIMD 1.38×（>1.2）；**main 8/8 全 PASS**（qlmc_test **779/0**、elf_diff 307/0、gfx 25/0、bootstrap q1==q2） |
| **第 4 轮（最终）** | `5e3293c4`（v5.61.1） | **24 PASS / 0 FAIL / 0 SKIP**（22m14.4s） | qlmc_test **781/0**（9m51s）、elf_diff **308/0/4 SKIP**（7m35s）、gfx 全过（3m03s）、bootstrap q1==q2==`42c8bf8d`、aux 10/10、feat 6/6（autovec_dot 14/0、autovec 82/0、ucore 20/0） |

第 4 轮之后 master 又合入 `47785dce`（仅新增 `docs/reports/THREE-END-MERGE-VERIFY.md` 报告，
无代码/测试/夹具改动）；本分支已 rebase 到该 HEAD，rebase 后重跑
`check_docs` / `backlog_gen --check` / `check_cases --strict --max-gap 108` /
`check_status_doc` 四项仍全 PASS（无生成物漂移、无新增缺口）。

两例失败均为**负载/环境瞬态**（wine 并发、计时守卫），各自单跑均复现 PASS，
没有改判据、没有跳过、没有代码差异；功能门禁在每一轮都由其余轮次覆盖为绿。

下方是第 1 轮（rebase 前完整绿）的逐项表：

`python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/rec2/gate --json-out /tmp/rec2/gate.json`

```text
== 汇总：24 PASS / 0 FAIL / 0 SKIP ==（总耗时 15m45.4s）
== [main] 8 PASS / 0 FAIL / 0 SKIP ==
== [aux] 10 PASS / 0 FAIL / 0 SKIP ==
== [feat] 6 PASS / 0 FAIL / 0 SKIP ==
```

| # | 门禁 | 层 | 结果 | 耗时 | 关键计数 |
|---:|---|---|---|---:|---|
| 1 | docs | main | PASS | 0.80s | — |
| 2 | cases（--strict --max-gap 108） | main | PASS | 1.60s | 棘轮 105 ≤ 108，无新增缺口 |
| 3 | static_words | main | PASS | 0.82s | — |
| 4 | bad | main | PASS | 5.66s | 110 个负向用例两侧拒绝 |
| 5 | qlmc_test | main | PASS | 7m41.7s | **779 PASS / 0 FAIL**（含 `rec_inline2`） |
| 6 | bootstrap | main | PASS | 12.19s | q1 == q2 == `42c8bf8d` |
| 7 | elf_diff | main | PASS | 5m58.7s | **307 PASS / 0 FAIL / 4 SKIP**（311/311） |
| 8 | gfx_test | main | PASS | 25.62s | **25 PASS / 0 FAIL / 1 SKIP** |
| 9 | names | aux | PASS | 1.65s | — |
| 10 | origin | aux | PASS | 3.45s | — |
| 11 | ledger（backlog_gen --check） | aux | PASS | 6.68s | 生成器一致 |
| 12 | ledger_status | aux | PASS | 0.12s | 五元组/总数 |
| 13 | stdlib_doc | aux | PASS | 0.27s | 78 模块 |
| 14 | builtin_arity | aux | PASS | 0.12s | — |
| 15 | op_names | aux | PASS | 0.11s | — |
| 16 | status_doc | aux | PASS | 0.28s | 06-status 机器区块 |
| 17 | std_import | aux | PASS | 18.95s | 78 模块 |
| 18 | std_elf_lib（--strict --max-gap 13） | aux | PASS | 12.69s | 65 必过 / 13 已声明 |
| 19 | irdump | feat | PASS | 0.42s | 8 PASS |
| 20 | bench_gate | feat | PASS | 11.79s | 12 PASS |
| 21 | qlmc_tail | feat | PASS | 1.50s | 尾递归/RET0/1e6 深递归 |
| 22 | autovec_dot | feat | PASS | 2.31s | 14 PASS / 1 SKIP |
| 23 | autovec | feat | PASS | 14.11s | **82 PASS / 0 FAIL / 5 SKIP** |
| 24 | ucore | feat | PASS | 3.97s | 20 PASS |

附加手动门禁：

- `python3 tools/dev/check_frame_slots.py` → `frame_slots: PASS`（1215 个函数，`_emit_ir` 272 槽 / `parse` 346 槽，均 < 416）。
- `python3 tools/dev/check_cases.py --strict --max-gap 108`、`check_docs.py`、
  `backlog_gen.py --check`、`check_status_doc.py`（结构档）单独复跑均 rc=0。

## 10. 文件清单

| 文件 | 说明 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | `IL_REC_DEPTH`/`IL_REC_SITES_TOTAL`/`C_RECILR` + `_inline_v1_self_try` 二叉限定二层 + 两个归零点；注释同步 |
| `tests/rec_inline2.qma` | 新增二层专项夹具（3 处自调用 / 2 处+局部+if / 单路深栈 1200） |
| `tests/qlmc_test.py` | 注册 `rec_inline2`（PE+ELF 双格） |
| `docs/reports/REC-INLINE2-REPORT.md` | 本报告 |
| `docs/BACKLOG.md` / `docs/06-status.md` / `docs/status-results.json` | `backlog_gen.py --write` 与 `gen_status_doc.py --run --tier fast` 纯生成物刷新 |

## 11. 未做与边界

- **不覆盖**：互递归（跨函数环）、f64/聚合返回递归、带循环/defer/闭包的递归
  （形状闸原样拒绝）；单路非尾递归、3 路以上自递归保持单层（§1.2）。
- **三层**实测负收益（§6.3），未采用。
- b3 剩余差距：二层后指令 −15.7%，但相对 C 仍约 2.1×（C 的 `fib` 被 GCC
  多层递归内联 + 运算合并）；进一步收益不在本任务范围。
- `IL_MAX_DEPTH` 与 `IL_REC_DEPTH` 同为 2：若未来加三层要**同时**评估两道闸
  与 `IL_MAX_IR`/帧槽（§6.3 已给负结果）。
- A64 无递归内联（x86-64 专属优化，入口短路），与本任务目标一致。
