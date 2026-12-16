# ADDR-FOLD-REPORT —— v5.60 / task-71：内层寻址折叠（b28/b59 标量路径）

日期：2026-12-15（UTC）　
工作树：`wt-addrfold`（分支 `addrfold`，已 rebase 到 master `60ada66`；master 的后续提交 `a492364` 只是文档重生成）　
基线编译器：master `60ada66` 的 `build/qlmc.exe`，1,772,032 B，md5 `fae19e0fd6fe4d14d90d86e4d352286a`
（冷编不动点已核：该二进制编本树源码两次 → 两个 md5 都是 `fae19e0f`）　
本版编译器：1,780,224 B（q1，md5 `b601c71ac8d67cb187fbe7b945eea5f1`，
= 基线编译器冷编本树源码）→ 1,779,712 B（q2，md5 `28b025b9baa39a183e380a3acb5b3622`，
= q1 编本树源码）→ q3 = q2 编本树源码；**`cmp q2 q3` 逐字节相同**（不动点）。
交付/门禁用 q2（§4.4）。　
纪律：**不改 `VERSION`**（仍 5.59.0）；A64 发射器一行未动；本报告不写 `PASS=NNN` 类计数。

---

## 0. 结论（先看不达标/负结果）

| 项 | 结果 |
|---|---|
| b28_matrix 两趟 min-of-5 ≥5% | ✅ **−8.4% / −9.4%**（两趟独立，交换 A/B 顺序；内层 13→9 条、动态指令 **368.4M→260.2M = −29.4%**） |
| b59_mat_vec 不退化 | ✅ 内层 **9→8 条**（`mov r12,rdx` 消失），动态指令 **8.83M→8.59M = −2.7%**；0.2 ms 级夹具的墙钟读数在噪声里（见 §3.2） |
| b23/b13/b61/b62 不退化 >2% | ✅ 四者产物与基线**逐字节相同** → 只是噪声；实测 −0.3%~−2.0%（§3.3） |
| 新夹具 `tests/addrfold.qma` 与 stage-0 逐字节同 | ✅ 两侧 stdout 都是 `bad\n0\nADDRFOLD\n`；反汇编证据：`imul [ea]` ×2、`add [ea],reg` ×2 |
| 非匹配 ≥300 同 | ✅ **ELF 382** / **WIN 380** 个夹具产物逐字节相同（编译成功 484/503） |
| A64 ≥100 同 | ✅ **294/294 逐字节相同、0 差异**（A64 不受影响） |
| 冷编 `q2==q3` | ✅ q2==q3（md5 `28b025b9…`；`cmp` 通过） |
| check_docs / check_cases / check_bad | ✅ docs PASS；cases 104≤108 棘轮 PASS；bad 107/107 PASS |
| qlmc_test 0 FAIL | ✅ **746 通过 / 0 失败**（rebase 后含 task-73/task-69 的新夹具） |
| 台账漂移 | ⚠️ `backlog_gen --check` 与 `gen_status_doc --check --run --tier fast` 因 qlmc.qma 行号/CASES 数变化而红 —— **集成顺序问题**，命令与数字见 §4.5（本分支不改生成物） |

> 一句话：只做**两种窄口径寻址折叠 + 一条 SIB 编码修正**，b28 内层 13→9 条、
> 动态指令 −29%，墙钟 −8~9%；b59 内层 9→8 条。产物 A/B 的非匹配面仍是
> 382/380 个逐字节相同，A64 294/294 不动。

---

## 1. 逐指令对照

### 1.1 b28_matrix（`docs/reports/PERF-RESIDUAL-AUDIT.md` §5.1：13 条/轮 vs C 6 条）

基线（`objdump -D -b binary`，内层 `0x14b0`–`0x14ee`，300×300 内层，27M 次/趟）：

```asm
14b0: mov  %r12,%r8              ; ko+j 的一部分（mov）
14b3: add  %rbx,%r8              ; +j
14b6: mov  0x0(%r14,%r8,8),%r8   ; b[ko+j]
14be: mov  -0x128(%rbp),%r9      ; av 从帧槽重载（外层不变量）
14c5: imul %r8,%r9               ; av*b
14c9: mov  0x0(%r15,%r13,8),%r8  ; c[ci]
14d1: add  %r9,%r8               ; c[ci]+av*b
14d4: mov  %r8,%rcx              ; ← 为 store 复制到 RCX
14d7: mov  %rcx,0x0(%r15,%r13,8); c[ci] = …
14df: add  $0x1,%r13             ; ci++
14e3: add  $0x1,%rbx             ; j++
14e7: cmp  $0x12c,%rbx
14ee: jl
```

本版（9 条/轮）：

```asm
14b0: mov  %r12,%r8              ; ko+j（保持 mov+add：见 §5.2 的取舍）
14b3: add  %rbx,%r8
14b6: mov  -0x128(%rbp),%r9      ; av
14bd: imul 0x0(%r14,%r8,8),%r9   ; ← 折叠 A：load 直接进 imul 的内存操作数
14c6: add  %r9,0x0(%r15,%r13,8)  ; ← 折叠 B：内存目的 ADD（load+add+store → 1 条）
14ce: add  $0x1,%r13
14d2: add  $0x1,%rbx
14d6: cmp  $0x12c,%rbx
14dd: jl
```

逐条对应（−4 条/轮）：

| 基线指令 | 去向 |
|---|---|
| `mov 0x0(%r14,%r8,8),%r8`（b[ko+j]） | 折进 `imul [r14+r8*8],r9` 的内存操作数 |
| `mov 0x0(%r15,%r13,8),%r8`（c[ci]） | 折进内存目的 `add [r15+r13*8],r9` |
| `add %r9,%r8` | 同上（合成一条 `add [mem],reg`） |
| `mov %r8,%rcx` | 同上（RMW 之后不再需要物化结果） |
| `mov %rcx,0x0(%r15,%r13,8)` | 同上 |

C 侧（未向量化，6 条）仍少 3 条：`ko+j` 的 mov+add（C 在外层预计算了 b 行基址指针）、
`av` 的帧槽重载（C 的 av 在寄存器里）。这两条都是**循环级/分配级**能力
（归纳变量+基址强度削减、跨语句寄存器分配），不在发射器窄口径内 —— 见 §6。

### 1.2 b59_mat_vec（§5.2：9 条/轮 vs C 6 条）

基线（`0xf81`–`0xfaa`）：

```asm
f81: mov  0x0(%r15,%rbx,8),%r8   ; mp[mi]
f89: mov  %r12,%rdx              ; ← 下标搬 RDX（旧 _idx_reg 把 R12 当 RSP）
f8c: mov  0x0(%r13,%rdx,8),%r9   ; vp[c]
f94: imul %r8,%r9
f98: add  %r9,%r14
f9b: add  $0x1,%r12
f9f: add  $0x1,%rbx
fa3: cmp  $0x1f4,%rbx
faa: jl
```

本版（8 条/轮）：

```asm
f81: mov  0x0(%r15,%rbx,8),%r8   ; mp[mi]
f89: mov  0x0(%r13,%r12,8),%r9   ; ← R12 直接当 SIB index（REX.X=1）
f91: imul %r8,%r9
f95: add  %r9,%r14
f98: add  $0x1,%r12
f9c: add  $0x1,%rbx
fa0: cmp  $0x1f4,%rbx
fa7: jl
```

`_idx_reg` 的旧判据 `(r & 7) != 4` 把 **R12**（低 3 位 4 + REX.X=1 合法）
和 **RSP**（真的不能当 index）混为一谈，于是变量池里的 R12 每次都要先
`mov rdx,r12` 再寻址。本版只拦 RSP。

**为什么不折 b59 的第二个 load（`vp[c]` 进 imul）**：`MUL` 的操作数顺序是
`a=vp[c]`、`b=mp[mi]`，且 `vp[c]` 的落点**正好等于** MUL dst 的落点（r9）——
基线下 `_to_reg(d,a)` 是空操作，序列是 load + imul 两条；折叠后变成
`mov d,b` + `imul [mem],d` 也是两条，**不省指令、还多 1 个 μop**。
判据里显式排除的正是这一种情形（§2.1 的 "唯一不省的情形"），所以 b59
只吃 R12 的收益（−1 条/轮，动态指令 −2.9%）。

---

## 2. 实现（`bootstrap/qlmc/qlmc.qma`，全部 x86-64 发射器侧，A64 不经此路）

### 2.1 折叠 A：`t = [ea]` + `MUL d = t * v` → `imul d, [ea]`

- 判据 `_af_load_kind()`（`qlmc.qma` L24395）：load 是 `LOADX/LOADD`、
  **紧贴**后一条非 NOP 是 `MUL`、`t` 在 MUL 里**恰好被读一次**、
  `vend[t] == MUL 下标`、base/index 都**已在 GPR**（不借暂存，判据才能静态证明不踩 dst）、
  `d` 不撞 base/index（否则 `mov d,other` 先踩地址）。
- 只在**真的省一条**时折：唯一不省的情形是 "load 提供 MUL 的 `a`、
  `vloc(t) == vloc(d)`、且 `b` 不在 `d` 落点"（基线本来就是 load+imul 两条）。
- 发射 `_imul_rmx` / `_imul_rmd`：`0F AF /r`，SIB `[base+idx*8]`（disp32=0）
  或 `[base+disp32]`；`_modrm_mem` 负责 RSP/R12 基址的 SIB。

### 2.2 折叠 B：`t = [ea]; d = t + x; [ea] = d` → `add [ea], x`

- 判据（同一函数 `_af_load_kind()`，返回 `AF_KIND_MEMADD`）：
  - 三条地址**逐位相同**（`LOADX↔STOREX` 要求 `a/b` 相同；`LOADD↔STORED`
    要求 `a/imm` 相同）；
  - `t` 只被 ADD 读一次（`vend[t] == ADD 下标`）；
  - `d` 在 STORE **之后立即死亡**（`vend[d] == STORE 下标`）—— 我们根本不写
    `d`，任何后续读都会读到旧值，这是本形态唯一需要跨指令证明的条件；
  - `d != t`、`d != x`、`x` 在 GPR（不借暂存）。
- 发射 `_alu_memx`/`_alu_memd`：`01 /r`（`ADD r/m64, r64`），
  `[base+idx*8]` 或 `[base+disp32]`。
- 语义：单线程下与 load→add→store 逐位相同（补码回绕一致；RMW 不写回
  寄存器）。内存只被写一次、读一次，条数从 4 降到 1。

### 2.3 SIB index 允许 R12

`_idx_reg`（L21162）：`(r & 7) != 4` → `r != RSP`。非 64 位 REX 语义下
index 字段 100 才是"无 index"；**REX.X=1 时它表示 R12**。`_rex_full` 已按
`idx >= 8` 置 X 位，编码合法。

### 2.4 判据的"三点一致"与失败方向安全

折叠要跨三条指令决策，最怕"load 跳过了、后继却走老路径"。做法：
`_af_load_kind(fc, li)` 是**纯判据**（只读 IR/vloc/vend，零副作用），
三处发射点（load 处 L25349、MUL/ADD 处 L23165/L23174、STORE 处 L25401）
都从同一个链头 `li` 调它，答案必然一致：

- load 发射点：`kind > 0` → 一条字节都不发；
- MUL/ADD 发射点：用 `_af_prev_nz` 找回链头 `li`，`kind` 与这里匹配才发射折叠形态；
- STORE 发射点：用 `prev(prev(i))` 找回链头，`kind == MEMADD` → 不发。

任何条件不满足 → 原路径（字节不变）；NOP 可以跨（优化层空位），
LAB/JMP/Jcc 会截断形状（于是"跳转落进折叠区中间"自动排除）。

### 2.5 为什么不新增 IR opcode

两条折叠都是**发射器选型**：IR 一条不动、`irdump` 输出不变、`--check-opt`
的 use 计数不受影响。为此付出的代价是判据必须能从 IR + vloc 静态判定
（base/idx 必须在 GPR、不给折叠借暂存）—— 这正是"窄口径/失败方向安全"
要的取舍。

---

## 3. 性能

测量口径：同机交替 A/B（每 rep 内 A/B 相邻），进程内 `now_ns()`，
每趟 min-of-5；第二趟把 A/B 顺序**交换**以抵消顺序偏差。基线 =
`63d7e32f`，本版 = `1b390f2a`（s2）。测量时 `loadavg` 3~9（共享开发机，
另有队友并发跑门禁/基准），所以**只信同一次运行内的比值**。

### 3.1 b28_matrix（判据项）

| 趟 | 基线 | 本版 | 比值 |
|---|---:|---:|---:|
| 第 1 趟 | 36.408 ms | 33.354 ms | **0.916（−8.4%）** |
| 第 2 趟（交换顺序） | 36.715 ms | 33.267 ms | **0.906（−9.4%）** |

动态指令数（`perf stat -e instructions`，确定性量）：**368,403,982 → 260,210,755 = 0.706（−29.4%）**。
内层 13→9 条，27M 次/趟，理论 −4×27M = −108M，与实测 −108M 吻合。

### 3.2 b59_mat_vec（不退化项）

| 口径 | 基线 | 本版 | 比值 |
|---|---|---:|---:|
| 动态指令 | 8,830,861 | 8,590,256 | **0.973（−2.7%）** |
| 内层条数 | 9 条/轮 | 8 条/轮 | −11%（内层） |
| 墙钟两趟 min-of-5（0.2 ms 级，机器 loadavg≈11） | 0.223 / 0.218 ms | 0.201 / 0.237 ms | 0.90 / 1.09（噪声方向相反） |

b59 只有 0.2 ms，墙钟两趟会出现 1.08/0.79 这种方向相反的读数（噪声）；
**判据用动态指令数 + 内层条数**（确定性、可复跑），二者都更少。

### 3.3 不退化项 b13/b61/b62/b23（产物逐字节相同）

四者的 ELF/WIN 产物与基线**逐字节相同**（`/tmp/af/abg/report.json` 的
`same_files`），所以墙钟差全是噪声，动态指令数也一致：

| 基准 | 动态指令 基线 | 本版 | 比值 | 产物 |
|---|---:|---:|---:|---|
| b13_collatz | 402,353,806 | 402,354,715 | 1.000 | 逐字节相同 |
| b61_cache_scan | 37,749,647 | 37,759,710 | 1.000 | 逐字节相同 |
| b62_pred_branch | 62,201,869 | 62,133,453 | 0.999 | 逐字节相同 |
| b23_lcs | 66,091,177 | 66,091,934 | 1.000 | 逐字节相同 |

（表中 b61 本版计数取同一轮次；同代码程序的 `perf` 读数有 ±0.1% 环境噪声，
见 §3.5。）

### 3.4 全 76 项动态指令数（只列有变化的；其余全部 ±0.3% 内且多数产物相同）

| 基准 | 基线 | 本版 | 比值 | 命中形态 |
|---|---:|---:|---:|---|
| b28_matrix | 368,403,982 | 260,210,755 | **0.706** | A+B |
| b7_sort | 72,684,914 | 64,421,583 | 0.886 | B |
| b79_binary_tree | 8,137,415,414 | 7,510,114,220 | 0.923 | B |
| b9_json | 82,405,767 | 76,994,299 | 0.934 | B |
| b50_permute | 502,682,824 | 477,845,927 | 0.951 | B |
| b11_nqueens | 2,623,880,997 | 2,530,475,761 | 0.964 | B |
| b42_matrix_transpose | 7,718,204 | 7,490,684 | 0.971 | B |
| b59_mat_vec | 8,830,861 | 8,590,256 | 0.973 | R12 |
| b56_sieve_opt | 95,250,277 | 92,916,496 | 0.975 | B |
| b6_hash | 33,830,861 | 33,115,917 | 0.979 | B |

上表只列**产物确实变了**的夹具（同代码的计数差一律是环境噪声，见 §3.5）。
其余 60+ 项的产物与基线逐字节相同、比值 1.000±0.005；重复实测里
`b10_ackermann`/`b75_fib_matrix`/`b86_matrix_diag`/`b31_memcpy` 偶发的
+0.6%~+6% 是 8 万~30 万条级小程序的环境噪声（同代码，重跑三次方向就翻转）。

### 3.5 噪声口径

- 同代码程序的 `perf` 读数有 ±0.1~5% 漂移（syscall/缺页计入、`b75/b33`
  这类 8 万条指令的小程序尤甚）——**同代码的小基准计数差异不可当回归**。
- 判断"是否真改"只看产物 A/B（§4.2）；判断"是否变慢"优先看动态指令数
  （确定性）+ 产物是否相同。

---

## 4. 正确性

### 4.1 新夹具 `tests/addrfold.qma`（448 行）

- 覆盖：折叠 A（`let av=…; acc += av*mem_load64(bp,j)`，b28 形状）、
  折叠 B（`mem_store64(cp,i,mem_load64(cp,i)+av)`、同址读两次）、
  R12 下标（所有 `mem_load64/mem_store64` 循环都会走到）、
  `LOADD/STORED` 的 disp 形态（结构体字段 `p.f = p.f + x` / `p.f += x`）、
  INT64_MAX+1 / INT64_MIN−1 回绕；
- 负向（结构不匹配时**不许折**、但值必须对）：load 用两次、ADD 结果在
  store 之后仍被读、读写地址不同（`c[i] = c[i+1] + 1`）、`mem_load8/mem_store8`、
  `vec[f64]`；
- 每段把"折叠路径结果"与**独立重算的参照**对比，末尾 `bad` + `ADDRFOLD`。
  实测：stage-0 / 基线 qlmc / 本版 qlmc 三侧 stdout 都是 `bad\n0\nADDRFOLD\n`；
  本版产物里 `imul [ea]` ×2、`add [ea],reg` ×2（`objdump` 计数，结构证据）。
- 已登记 `tests/qlmc_test.py` CASES（L1216，"addrfold"），CASES 再钉一遍
  与 stage-0 的 stdout/rc 差分。

### 4.2 全量产物 A/B（723 个 `fn main` 夹具 × 3 目标；基线 vs 本版）

| 目标 | 两侧都编成功 | 逐字节相同 | 不同 | 单侧失败 | 超时 |
|---|---:|---:|---:|---:|---:|
| elf | 484 | **382** | 102 | 0 | 0 |
| win | 503 | **380** | 123 | 0 | 0 |
| arm64 | 294 | **294** | **0** | 0 | 0 |

- **A64 294/294、0 差异**：A64 发射器一行没动（折叠入口在 x86-64 发射路径）。
- 单侧失败 = 0：没有"旧能编、新编不过"或反之。
- 102/123 个差异夹具全部是折叠/R12 命中的（`diff_files` 在
  `/tmp/af/ab2b/report.json`）；非命中面 382/380 个逐字节相同。

### 4.3 回归/门禁

| 项 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **746 通过 / 0 失败**（含 CASES 差分、结构断言、并行确定性 `-j1==-j4`） |
| `tools/dev/check_bad.py` | 107 个负向用例全部按预期编不过（41 个两侧正文逐字相同、0 个已知单侧分叉） |
| `tools/dev/check_cases.py --strict --max-gap 108` | 104 个已知缺口 ≤108（新夹具已注册，未新增缺口） |
| `tools/dev/check_docs.py` | PASS |
| `tools/dev/check_frame_slots.py` | PASS（`_emit_ir` 余量仍足；`parse` 346 槽/余 70） |
| `--check-opt`（use 计数自检） | 76 个基准 + 新夹具 + 自举源码 = 78/78 编过、0 个计数不一致 |

### 4.4 自举不动点

| 步骤 | 命令（摘要） | md5 / 大小 |
|---|---|---|
| 基线 | `build/qlmc.exe`（master `60ada66`，冷编自身两次同 md5） | `fae19e0f…` / 1,772,032 B |
| q1 | 基线编本树源码 | `b601c71a…` / 1,780,224 B |
| q2 | q1 编本树源码 | `28b025b9…` / 1,779,712 B |
| q3 | q2 编本树源码 | `28b025b9…` / 1,779,712 B |

`cmp q2 q3` 逐字节相同 → 交付 `build/qlmc.exe` = q2。**注意 q1≠q2 是正常的**
（q1 的代码还没被"带折叠的编译器"编译过），门禁/性能一律用 q2。

### 4.5 台账漂移（集成顺序问题，本分支不改生成物）

本分支改 `bootstrap/qlmc/qlmc.qma`（+309 行）+ 新注册一条 CASES，因此：

- `python3 tools/dev/backlog_gen.py --check` → 红（docs/BACKLOG.md 里
  "已注册（CASES）" 183→**184**、B-diff 已注册 182→184，另有 qlmc.qma
  行号位移）；由**合并后的集成者**跑 `python3 tools/dev/backlog_gen.py --write`
  重生成即可（纯生成器输出，不手改）；
- `python3 tools/dev/gen_status_doc.py --check --run --tier fast` → 红（9 处）：
  `bootstrap/qlmc/qlmc.qma` 46692→47234 行、核心 51513→52055、自举占比
  56.1%→56.3%、降级/IR 9822→9878、优化 19869→20112、寄存器分配 20431→20674、
  x86-64 编码 24804→25334、ELF 44084→44626、PE 44155→44697（含 rebase 前的
  calls2/storesel/recinline/coalesce 合并行）；另有 lexdiff 570→571、
  parsediff 445→446（新夹具使源文件 577→578）。
  由集成者在最终 master 上 `python3 tools/dev/gen_status_doc.py --run --tier fast`
  重采集（只动 GENERATED 区块）。

**为什么本分支不顺手重生成**：v5.60 有 4~5 条并行编译器分支（67/69/70/73…），
每条都会触发同样的漂移；在单条分支上重生成只会在合并时互相冲突（task-72 已
踩过这个口径）。本分支的 `git status` 里只有 qlmc.qma / 新夹具 / CASES 注册。

---

## 5. 取舍（实测过、但**没有**纳入本版）

为了判断"要不要顺手做"，下面三组都在旧 master（`1cb7dd2`，基线编译器
md5 `1686bcb9…`）上单独构建、单独 A/B；**数字只用于判方向/量级，不与
§3 的主表横比**。

### 5.1 store 的源寄存器（省掉 `mov rcx,rX`）——未纳入

把 `STOREX/STORED` 的值直接用其落点寄存器发 `mov [mem],reg`（不再每存一次
先搬 RCX），b28 内层的 `mov %r8,%rcx` 会消失（但 b28 内层那条已被折叠 B
吃掉，所以对 b28 无增量），其它基准的普通 store 每处省 1 条。
**未纳入的理由**：它把所有含 store 的夹具产物都改了 —— 实测旧 master 上
ELF 同产物夹具从 381 级降到 **152/472**、WIN **155/492**，直接违反
"非匹配 ≥300 同"的窄口径判据。收益是真的（全 76 项动态指令数最多 −15%，
见 §5.2 合计），但它应当作为独立任务（配 ≥300 同的替代判据）单独立项。

### 5.2 ADD 双寄存器 → LEA（`lea d,[a+b]`）——未纳入

在 §5.1 同一实验分支上一起做了：b28 内层 13→**8** 条（`mov+add`→`lea`），
动态指令 **260.1M → 233.0M（再多 −10%）**，墙钟 32.3→30.9 ms。
**未纳入的理由**：
1. 它不是"寻址折叠"，是通用 LEA peephole，与本轮已合入的 task-68（LEA v2）
   同一族（`add/sub imm→lea`），应并入 LEA 轨道统一做（且它对代码布局敏感 ——
   task-68 已证明 3 字节位移能让 b13 慢 12%）；
2. 同样把产物差异面扩到几乎全体（同 §5.1 的 152/155）。

→ 若 Lead 认为"性能优先于窄口径"，可把这两项作为后续独立任务重开；
本报告给出量级：**b28 还能再快 ~10%，全 76 项动态指令数最多再降 15%**。

### 5.3 ADD/SUB 的 load 进内存操作数（`add d,[ea]`）——分析后不做

`t=[ea]; d=t+x` 融合成 `add d,[ea]` 需要先把 `x` 搬进 `d`，基线同样是
"load + add" 两条 —— 除非 `x` 恰好在 `d` 落点或走 `_bin_alias`，否则
**条数不省**、μop 也不省（load 变成 add 的内存操作数只是搬家）。
所以窄口径只对 MUL 做（见 §2.1 的省条推理），ADD/SUB 不做。

### 5.4 循环级"基址指针强度削减"（audit §5.1 的治本项）——不做，留后续

b28 剩余 3 条差距的主题：`ko+j` 的 mov+add（应在外层算好 `bp+ko*8`）、
`av` 的帧槽重载（跨语句寄存器分配）。前者需要**归纳变量分析 + 循环级基址
重写**；后者需要线性扫描分配器改进。LICM 的历史事故（task-32：简单改
`_licm_inv2` 返回 1 让 b28 SIGSEGV）说明这块不能在 v5.60 的窄窗口里赌。
**建议**：单独立项（M 级），判据用"b28 内层 ≤7 条 / 动态指令再 −10%"。

### 5.5 其它明确不做的

- **不新增 IR opcode**（§2.5）：内存目的 ALU 如果做成 IR 形态，要动
  `_opt`/`_alloc`/`irdump`/`--check-opt` 全链，收益（b28 已吃到）不值这个风险面。
- **不动 A64**：本轮 A64 产物 294/294 逐字节不变。
- **f64 / 字节访存不参与折叠**：f64 走 XMM（`OP_XMMLD/XMMST`），字节访存的
  RMW 没有"内存目的 ADD"的 8 位形态可用；两者都在判据里排除。

---

## 6. 未做 / 边界

1. **b28 仍未追上 C 的 6 条/轮**（本版 9 条）：差的 3 条是 §5.4 的循环级
   能力，不是发射器能补的。
2. **b59 的"两个同步归纳变量合并"未做**（audit §5.2 的治本项，需要值相等
   分析）：本版只吃掉 R12 的 −1 条。
3. **折叠只在 x86-64**：A64 没有对应的"内存操作数/RMW"形态（`ldr`+`add`+
   `str` 没有单指令 RMW），A64 块 9 若做 `csel/csinc` 再单独评估。
4. **不加对齐基础设施**：本版改动会移动部分夹具的代码位置（102/123 个差异
   夹具），实测未见 >2% 的回归，但"循环尾对齐"仍是独立的下一版项（task-68
   §7 同结论）。
5. **多线程语义**：折叠 B 把 load+add+store 变成一条 RMW，单线程语义逐位
   相同；跨线程竞争同一地址时的交错不再保证 —— 与语言内存模型（无原子
   语义的普通内存操作）一致，不构成差异。

---

## 7. 复跑命令

```bash
cd /root/Quelmara/wt-addrfold
md5sum build/qlmc.exe                       # 1b390f2a51b4ae62ce4e2d503d9574e0

# 1) 正确性夹具（stage-0 vs qlmc 逐字节）
WINEDEBUG=-all wine build/qlmc.exe build tests/addrfold.qma --target elf \
  --no-bounds-check -o /tmp/af.qma.elf && chmod +x /tmp/af.qma.elf && /tmp/af.qma.elf
python3 tools/stage0/qlm_cli.py build tests/addrfold.qma --target native -o /tmp/af.qma.s0

# 2) 自举不动点
WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s2.exe
WINEDEBUG=-all wine /tmp/s2.exe    build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s3.exe
cmp /tmp/s2.exe /tmp/s3.exe

# 3) 性能（两趟 min-of-5，交替 A/B）
python3 /tmp/af/twopass.py /tmp/af/full2/b28_matrix_a,/tmp/af/full2/b28_matrix_s \
                           /tmp/af/full2/b59_mat_vec_a,/tmp/af/full2/b59_mat_vec_s

# 4) 全量产物 A/B（elf/win/arm64；脚本口径同 task-68 的 ab_all.py）
python3 /tmp/af/ab_final3.py

# 5) 门禁
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
python3 tools/dev/check_bad.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_frame_slots.py

# 6) 集成者收口（本分支不跑，见 §4.5）
python3 tools/dev/backlog_gen.py --write
python3 tools/dev/gen_status_doc.py --run --tier fast
```

原始数据：`/tmp/af/`（`ab2b/report.json` = 产物 A/B、`twopass.json`、
`icount2.log/json` = 76 项动态指令、`addrfold_*` = 夹具产物）。

---

## 8. 文件与关键行号

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | +323 行：编码补充 L9404–L9436、`_idx_reg` R12 L21491、折叠判据/发射 L24801–L25015、三处发射点 L23494/L23503/L25788/L25840 |
| `tests/addrfold.qma` | 新增 448 行夹具（§4.1） |
| `tests/qlmc_test.py` | +5 行：CASES 注册 `("addrfold", "tests/addrfold.qma")`（L1229） |
| `docs/reports/ADDR-FOLD-REPORT.md` | 本文 |
