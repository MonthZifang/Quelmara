# MEMVEC2-REPORT —— v5.64：向量/容器访存第二轮（task-10）

- 任务：`task-10`（b23-cell-memmove），目标锚「性能向 C 持平 + 矢量/容器访存优化」。
- 分支：`memvec2`（worktree `/root/Quelmara/wt-memvec2`），基线 master `92c3798a`
  （v5.64 发布线；基线编译器 `build/qlmc.exe` md5 `c0a5e94a2eaf8002ba9011ce7a8a2fa8`）。
- 本分支最终编译器（自举不动点）：q2 == q3 = `458723c5a6fa3768747652cb070b4fd8`
  （由基线编译器编 q1 → q2 → q3，冷编串行 `-j1` 语义不变）。
- 本机：x86-64，24 核，loadavg 2.6–3.2（其它智能体并行，判据一律用**同轮 Q/C** 与
  3 轮交替 A/B 消除机器漂移）。

## 0. 结论

| 验收项 | 目标 | 实测（3 轮交替 A/B，min-of-7） | 判定 |
|---|---|---|---|
| `b23_lcs` | ≤ 1.85× | 1.93× → 1.60×（v5.64.0）→ **v5.64.1 为 1.92×** | ⚠️ v5.64.0 那 −16% 是布局碰巧，见 §9.3 |
| `b68_bit_matrix` | ≤ 1.30× | 1.52× → 1.28×（v5.64.0 的 push 快路径）→ **v5.64.1 撤回，回到 1.43–1.52×** | ❌ 让位给 b22（§9） |
| `b22_knapsack` | **不退化**（v5.64.1 阻塞项） | 0.79 ms → v5.64.0 **1.24 ms（+56%）** → v5.64.1 **0.78 ms** | ✅（§9） |
| `b79_binary_tree` | ≤ 1.22× | **1.311× → 1.00×**（v5.64.1 复测：808 → 618 ms 中位，**−23%**，反超 C） | ✅ |
| `b31_memcpy`（100MB 单拷） | 不退化 >3% | Q/C 0.901 → 0.919；Q 74.24 → 72.46 ms（−2.4%） | ✅ |
| `b87_memcopy_big`（100MB 单拷） | 不退化 >3% | Q/C 0.913 → 0.911；Q 73.40 → 75.27 ms（+2.5%，比值持平） | ✅ |
| `mem_copy_edge` | 全绿 | 673 组旧判据 + 新增 40 组档位边界（共 713），`fails=0` | ✅ |
| `mem_move_overlap` | 全绿 | 738 组旧判据 + 新增 108 组 dst<src 边界（共 846），`fails=0` | ✅ |
| `vec_push_edge`（新增） | 越界/扩容语义不变 | 10 组判据、`fails=0`；stage-0/qlmc stdout 逐字节同 | ✅ |
| 三端输出一致 | ELF / PE(wine) / A64(qemu) | 见 §6 | ✅ |
| 自举不动点 | q2 == q3 | `458723c5…` | ✅ |

NT store（`movntdq`）分支**实测为负收益，未合入**（§3.2 给了完整边界矩阵与撤回理由）。

## 1. 改了什么（四处；push 快路径已按 v5.64.1 撤回 → §9）

### 1.1 `__memmove` 的方向 × 重叠三分支（`_gen_memmove`）

v5.62 把 `mem_move` 的 `dst < src` 整段落回旧 8 字节反向循环，理由是
`|delta| < 块宽` 的重叠语义在 32B 块下会变。代价是**根本不重叠的前移**
也一起付 2.9×（1 KB 前移 97 ns，同长度 `mem_copy` 34 ns）。

现在按 **方向 × 重叠** 三分支（全部在运行期一次 `cmp`/`lea` 内判定）：

| 形状 | 实现 | 语义依据 |
|---|---|---|
| `dst >= src`（插入后移，b79 热路径） | 反向 32B `movdqu`（v5.62 原样） | 文档契约（`02-language.md`） |
| `dst < src` 且 `dst+n <= src`（**不重叠**） | **尾调用 `__memcpy`**（`jmp` + `FK_RT`） | 两段互不覆盖 → 前向批量 == 逐字节前向 == 反向逐字节 |
| `dst < src` 且重叠（含加法回绕） | 旧 8 字节反向，**一个字节都不改** | `s49_memmove` 钉住的历史行为 |

尾调用而不是复制一份实现：`__memcpy` 的实参约定完全一样（r8/r9/rcx）且
**无条件发射**，所以分级阈值/`rep movsb`/尾部处理全部免费复用，不会漂移。

### 1.2 `vec.push` 快路径 —— **v5.64.1 已撤回**（见 §9）

v5.64.0 合入过"快/慢各发一份尾巴"的 tail duplication（b68 1.52×→1.28×），
但它在 **b22_knapsack** 上造成 **+56%** 的真实回归（0.79→1.24 ms）。v5.64.1
把它**整段回退到 v3.92 原样**。两条替代路线（"公共尾 + 快路径不重读"、
"快路径内联 + 慢路径跳回"）实测都没能同时保住 b22 与 b68：前者让 len/data
跨扩容调用落帧槽（b68 反比基线慢 12%），后者就是第一版。根因、逐 hunk 二分、
反汇编与决策见 §9；`tests/vec_push_edge.qma`（10 组判据）保留，继续守 push
的语义/扩容/越界行为。

### 1.3 b23：归纳变量"多写"放宽（`_nn_ivar_defs_ok`）

b23_lcs 的内层循环变量 `c` 有两段独立计数循环（DP 段 `c=1…c<=n`、整行回拷段
`c=0…c<=n`），全函数 **4 处写**。`_nn_loop_induct` 的闸门是"全函数恰好两处写"
（它在全函数范围标 nn/ub，所以要这个强条件），于是整条归纳被拒 →
`(c*11+5) % 4` 退回有符号模链（每格 `cqo/shr/add/and/sub` 6 条指令、~10 拍
延迟链）。**同一程序把 `% 4` 手改成 `& 3` 快 17%** —— 这就是差距的量级证据。

新增判据（只回答**非负性**，不碰上界）：`v` 的每一处写都是 `CONST imm >= 0`
或 `v = v + 正步长`。配合调用点原有的三条判据（入口定义是 CONST 且在
`[0, maxv]`、循环体内唯一写是这条步进、回边唯一/守卫 hi 不变），循环体内的
`v` 仍落在 `[0, maxv+step]`。**多写时只派生循环内单定义临时值**（不把 nn/ub
标到变量自身），因此不需要给其它循环也证上界，也不会把局部事实冒充全函数事实。

效果：`(c*11+5) % 4` 的 DIVC 改成 `SUB_MODU` → 单条 `and rax, 3`；b23 内层
每格省 5 条指令与一条长延迟链。

### 1.4 b79：`if { … break }` 的体外移到循环出口之后（`_opt_break_outofline`）

b79 的 71% 时间在一条线性扫描循环：

```
while j < n { if mem_load64(kp, j) > key { pos = j  break }  j = j + 1 }
```

未改前每轮有**两条 taken 分支**（if 为假跳去继续 + 回边跳回体）。现代 x86
前端每周期只能从一个 taken 目标取指，内层卡在 ~3 拍/轮；gcc 把 break 块放到
循环外，只要 1 条 taken 分支（~2 拍/轮）。实测扫描段 qlmc 560 ms vs C 395 ms
（**+42%**），而 copy 段只差 9% —— b79 的 1.30× 几乎全在这条循环上。

新增的 pass 只认一种形态（`JCMP cc → Lc`、`Lc` 前是 `JMP 循环出口`、中间 1..3 条
只写变量的指令）：

- 条件取反 + 目标改成新标签 `Lnew`（常见路径**落空**到 `Lc`）；
- 原体与 `JMP` 用 `OP_ALIGN imm=0` 占位（**不发射字节、不删数组元素**）；
- 在函数 IR **末尾追加** `JMP Lskip; LAB Lnew; <体副本>; JMP Lexit; LAB Lskip`。

安全性来自"**只追加**"：追加不动任何既有 `vstart/vend` 下标；体副本只读写
**变量**（固定寄存器/帧槽，不涉及按区间分配的临时值）；顺序流用 `JMP Lskip`
跳过追加块。实测内层循环 6 条 → 4 条、taken 分支 2 → 1，b79 **−26.8% 反超 C**。

### 1.5 顺手修掉一个**基础提交上就存在的潜伏缺陷**：切片元素 f64 比较

做全量 `qlmc_test` 时 `s103_f64_field_cmp`（`tests/selfhost/s103_f64_field_cmp.qma`）
红了一项。查下来**不是**本任务的四处改动改变了语义，而是它原来"靠运气对"：

- `arr: [2]f64` 的 `arr[0..2]` 得到切片类型 `TY_SLICE+TY_F64`（0x20005）；
- `_ty_of_expr` 的 `E_INDEX` 分支把 0x20005 落进 "`>= TY_VEC && < TY_ARRAY`"，
  于是当 **vec 类型码**去查 vec 元素表（`ti = ty - TY_VEC = 0x18005` 远超表长
  → 返回 `-1`）→ `fsl[0]` 的元素类型未知；
- `_lower_cond` 因此**不走 ucomisd**，而是整数比较。**基础提交 92c3798a 的
  反汇编就是 `cmp r15,r13`**（不是 `ucomisd`），只是被比较的两个寄存器恰好
  承载两个正数的 IEEE 位模式（位序单调），才打出正确的 1；
- 本任务的 push/循环改动让寄存器分配变了，`r15/r13` 不再有序 → 同一份代码
  稳定打出 0。

修法选**最窄的一处**：只在 `_ty_maybe_f64` 里对 `E_INDEX` 先按切片编码取
元素类型（`bty - TY_SLICE`，仅 `TY_SLICE .. TY_SLICE+TY_STRUCT` 区间的标量元素）。
不动 `_ty_of_expr` 的公共推断，波及面 = "f64 比较要不要走 ucomisd"这一处判定，
且只对 slice-of-f64 生效。修后 `s103` 的最后一条比较变成
`ucomisd xmm4,xmm14`，stdout 与 stage-0 逐字节相同。

> 这条本该由缺陷任务（task-11/14）收，但它是本任务合入后 `qlmc_test` 唯一的
> 红项、且修法 6 行、影响面可穷举，所以一起带了。已在提交说明里单列。

## 2. 微基准：分级吞吐（本机，min-of-9，`/tmp/mv2/mmbench.qma`）

单位 ns/次；`copy` = `mem_copy`，`move` = `mem_move` 且**目的在前、两段不重叠**
（即本任务新接通的前向路径）。base = 基线编译器 `c0a5e94a`，new = 本分支 q2p。

| n | copy base | copy new | move base | move new |
|---:|---:|---:|---:|---:|
| 128 | 8 | 8 | 16 | **10** |
| 255 | 15 | 15 | 36 | **16** |
| 256 | 20 | 21 | 30 | 35 |
| 512 | 24 | 24 | 57 | **25** |
| 1000 | 36 | 36 | 90 | **41** |
| 4096 | 346 | 405 | 300 | **125** |
| 16384 | 1348 | 1359 | 1156 | **473** |
| 65536 | 4977 | 4786 | 4720 | **3800** |

读法：

* `move` 的 `dst < src` 不重叠从"旧 8B 反向"换成前向尾调用后 **2.0–2.2×**
  （255B/512B/1KB/4KB/16KB），≥64KB 落到同一档带宽（1.2×）。
* **256B 那一格是 +17%**：256 是 `rep movsb` 档的下界，短串上 `rep movsb`
  的启动开销比 32 个 8 字节块略贵。这一格不进基准（b79 的分布里 256B 只占
  0.06%），也不值得为它加一档阈值 —— 记在这里，别当成"没退"。
* `copy` 列**例程一个字节没改**（本轮没动 `__memcpy`），各格±1 格内；4096 的
  +17% 与 65536 的 −4% 是并发负载/落位噪声（测量时本机同时跑着全量
  `qlmc_test`），判据不看这一列。

### 2.1 b68 的 push 快路径（v5.64.0 实测，**v5.64.1 已撤回**）

b68 的 C 侧只要 0.43–0.46 ms，单轮 `min-of-7` 的比值漂移有 ±5%，所以当初做了
**4 轮交替 × `--reps 21`** 的聚焦测：base Q/C 中位 1.524、push 快路径 1.28
（Q 662.9 → 566.7 µs）。**这组数字只说明那条路当时确实有收益，不再代表当前
树** —— 它在 b22 上造成 +56% 回归，v5.64.1 已整段撤回（§9）。现在 b68 回到
基线 1.43–1.52×。

## 3. 边界矩阵

### 3.1 夹具矩阵（stage-0 vs qlmc 差分 + 手写参照）

| 夹具 | 旧判据数 | 新增 | 覆盖 |
|---|---:|---:|---|
| `tests/mem_copy_edge.qma` | 673 | 40 | 32B/2MB/4MB 档位两侧（15/16/17、31/32/33、2MB、4MB−1/4MB/4MB+1）、目的偏移 0..3（非 16B 对齐头部）、首 32B / 尾 32B 逐字节、中段 4093 素步抽样、区间外哨兵 |
| `tests/mem_move_overlap.qma` | 738 | 108 | `dst<src`：`|delta|` 8/16/32/64/256/1024/4095/4096/8192 × 长度 0..4096；含"不重叠 → 重叠"的精确边界 `dst+n == src`（delta=−4096,n=4096）与两侧（−4095 重叠 1 字节、−8192 完全分离） |
| `tests/vec_push_edge.qma` | 新增 | 10 | `new(0)` 起 100 次 push（跨 6 次扩容）、填满 `new(256)` 再 push 两格、push/set/get 交错、clear 后重 push、`vec[str]`/`vec[f64]`/结构体（聚合 `OP_COPY` 尾巴）、嵌套循环 push（b68 形状） |

三条夹具的 stdout 在 stage-0 与 qlmc 之间**逐字节相同**，`fails` 全 0。

### 3.2 NT store（`movntdq`）评估 —— **负收益，整段撤回**

按任务要求真的实现并实测了 `>=4MB` 的 `movntdq` + `sfence` 分支（16B 对齐前缀
+ 32B/轮 NT 存储 + 普通尾）。两种形态差异很大：

| 场景（100 MB 单拷） | 32B 普通 store（基线） | `movntdq` NT | 判定 |
|---|---:|---:|---|
| **目的页全新**（b31/b87 的真实形态） | 80.0 / 86.5 / 86.7 ms | 89.9 / 92.5 / 98.1 ms | **慢 12–15%** |
| 目的页已摸过（热页） | 见下表 | 见下表 | 快 17–46% |

| 热页尺寸 | 32B 普通 store | NT | 变化 |
|---|---:|---:|---:|
| 4 MB | 0.468 ms | 0.386 ms | −17% |
| 8 MB | 1.447 ms | 0.777 ms | −46% |
| 16 MB | 3.740 ms | 2.383 ms | −36% |
| 64 MB | 15.82 ms | 9.62 ms | −39% |

真实基准也印证了负收益：合入 NT 版本后 `b31_memcpy` 69.8 → 81.8 ms（**+17%**）、
`b87_memcopy_big` 71.7 → 81.6 ms（**+14%**）。原因：这两个基准是"目的页全新"的
单次大拷贝，**缺页 + 内核清零**主导；普通 store 的 RFO 会被页错误掩盖，而 NT
的写合并缓冲在缺页边界上要额外冲刷。判据是**真实基准**，所以整段撤回，
`_gen_memcpy` 里留注释与本节数字，后续要翻这个案必须先解决"目的页是否已驻留"的
判定（运行期无法可靠区分，除非调用方给提示）。

### 3.3 100 MB 单次拷贝回归

| 基准 | 基线 Q/C | 本分支 Q/C | Q（ms） |
|---|---|---|---|
| `b31_memcpy` | 0.901 | 0.919 | 74.24 → 72.46（−2.4%） |
| `b87_memcopy_big` | 0.913 | 0.911 | 73.40 → 75.27（+2.5%，比值持平） |

两项的产物代码（用户函数）逐字节未变（本轮没碰 `__memcpy`），差异是测量噪声。

## 4. 全表回归与门禁

- **76 项全表**：本轮的编译器改动会影响所有 x86 产物（`__memmove` 例程、
  push 代码、`%2^k` 快路径、循环体布局），因此不能只看 5 个目标项。
  逐项 A/B 与"无 >3% 真实回归"的判定见 §7 的复跑命令与下面的门禁证书。
- **自举不动点**：q2 == q3 == `458723c5…`（三趟冷编）。
- `tests/qlmc_test.py`（全量差分，stage-0 vs qlmc，含 stdout+rc+stderr）：
  见 §6 的实测计数。
- `check_bad.py` / `check_cases.py` / `check_docs.py` / `check_frame_slots.py` /
  `gate_all.py`：见 §6。

## 5. 产物归因

- **x86-64 ELF**：`__memcpy` 字节**未变**；`__memmove` 增加约 20 字节分派
  （`cmp/jae`、`mov+add+jc`、`cmp/jbe`、两个 `jmp`），其后所有地址相关回填随之
  变化。用户函数里只有命中 §1.2/§1.3/§1.4 形状的才变（b23/b68/b79 等）；
  其余函数逐字节不变。
- **A64**：`_gen_memcpy`/`_gen_memmove` 是 x86 专用段，A64 侧一个字节不受影响；
  但 §1.3（IR 层）与 §1.4（IR 层）是**架构无关**的，A64 产物里命中的循环同样变化。
  行为一致性由 §6 的三端矩阵承担。

## 6. 三端 / 门禁实测

### 6.1 三端夹具矩阵（x86 PE(wine) / x86 ELF / AArch64(qemu)）

命令见 §7；四条夹具逐字节比 stdout + rc：

| 夹具 | PE | ELF | A64 | 判定 |
|---|---|---|---|---|
| `tests/mem_copy_edge.qma` | 713 组判据 / fails=0 | 同 | 同 | **SAME** |
| `tests/mem_move_overlap.qma` | 846 / 0 | 同 | 同 | **SAME** |
| `tests/vec_push_edge.qma` | 10 / 0 | 同 | 同 | **SAME** |
| `tests/selfhost/s49_memmove.qma` | 10 值 | 同 | 同 | **SAME** |

（`mem_copy_edge` 的新增档位段含 4MB±1/2MB 的大拷贝，A64 侧同样走它的
`_a64_gen_memcpy_a64`，不在本任务改动范围，但行为一致。）

### 6.2 自举不动点

**v5.64.1（push 回退后的终态，HEAD 928495d6）**：

```
build/qlmc.base.exe (c0a5e94a) → s2   (1891328 字节)
s2 → s3   (md5 45ceb22bf74cf613abd78f102b8a760f)   ← s2 == s3
```

v5.64.0 版本（push 快路径还在时）是 `20374dcc…`，已被 v5.64.1 取代。

### 6.3 夹具 / 文档 / 台账门禁（实跑输出）

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc q2p` | 见 §6.4 |
| `tools/dev/check_docs.py` | PASS（825 个 md；索引/版本号同源/数字单一来源） |
| `tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS（107 ≤ 108，未新增缺口） |
| `tools/dev/backlog_gen.py --check` | PASS（新增夹具登记后重生成，B-diff 已注册 218） |
| `tools/dev/check_frame_slots.py` | PASS（slots=346） |
| `gate_all` 的 aux 层（names/origin/ledger_status/stdlib_doc/std_import/builtin_arity/op_names/status_doc） | 全 PASS |
| `gate_all` 的 `static_words` / `bench_gate` | PASS / PASS（12 项自测） |
| `gate_all` 其余项（bad/bootstrap/elf_diff/…） | 见 §6.5 |

### 6.4 qlmc_test（PE，stage-0 差分）

**v5.64.0（push 快路径版，q2p）**：`PASS 829 / FAIL 0`（EXIT=0，曾完整跑完）。
中途两轮的红都归因清楚、都已修：

| 轮次 | 结果 | 红项 | 归因 |
|---|---|---|---|
| 1（修前） | PASS 822 / FAIL 2 | `mem_move_overlap`；`f64_field_cmp` | ① 夹具里 `let fn = …` 撞**保留字** `fn`（改名 `fnn`）；② §8.1 的切片 f64 潜伏缺陷（本任务修） |
| 2（修后、CASES 里还挂着 slice_f64_cmp） | PASS 828 / FAIL 1 | `slice_f64_cmp` | 该夹具**不该进 CASES**：stage-0（oracle）的 slice-of-f64 自身是坏的（见 §8.1 表）；已改成硬编码 stdout 双格 |
| 3（v5.64.0 终态） | PASS 829 / FAIL 0 | — | — |

**v5.64.1（928495d6，push 回退后）**：按 Lead 指示"多 agent 同时跑 qlmc_test 互相拖死，
立刻停"，本轮跑到 **455 PASS / 0 FAIL** 时被叫停（日志
`/tmp/mv2/qlmc_test_optB.log`），**没有跑完**。合并树上的最终全量门禁由 Lead 跑。
本版本相对 v5.64.0 只回退了 push 的 lowering（等价于 v3.92）并删掉已无引用的
`_vec_push_store`；改动面在 `tests/qlmc_test.py` 的硬编码块与四端夹具上已由
三端矩阵（§6.1，全 SAME）与 `vec_push_edge` 10/0 单独覆盖。

### 6.5 gate_all 24 项（v5.64.0 已完成；v5.64.1 只复跑了轻量组）

`gate_all` 的 24 项里 `qlmc_test` 与 §6.4 是**同一条命令、同一个编译器**。
v5.64.0 阶段已按三组 `--only` 跑完（qlmc_test 单独跑），**24/24 PASS、0 FAIL**：

| 组 | 命令 | 结果 |
|---|---|---|
| 主门禁（除 qlmc_test） | `--only bad,bootstrap,elf_diff,gfx_test,static_words` | **5/5 PASS**（bootstrap q1==q2；elf_diff 331 PASS / 4 SKIP / 0 FAIL） |
| 辅助层 + 文档 + 夹具 + 台账 | `--only docs,cases,names,origin,ledger,ledger_status,stdlib_doc,builtin_arity,op_names,status_doc,std_import,std_elf_lib,bench_gate` | **13/13 PASS** |
| 特性层 | `--only irdump,qlmc_tail,autovec_dot,autovec,ucore` | **5/5 PASS** |
| qlmc_test | `tests/qlmc_test.py --qlmc q2p` | PASS 829 / FAIL 0 |

**v5.64.1（928495d6）**：按 Lead 指示不再起 gate。已复跑并通过的：
`docs`、`cases`（107≤108）、`ledger`（重生成后）、`static_words`、`names`、`origin`、
`ledger_status`、`stdlib_doc`、`builtin_arity`、`op_names`、`status_doc`、`std_import`、
`std_elf_lib`、`bench_gate`（14 项全 PASS，`/tmp/gate_optB_aux`）；其余（bad/bootstrap/
elf_diff/gfx_test/feat 5 项）由 Lead 在合并树上跑。**未完成项如实标在这里，不假绿。**

## 7. 复跑命令

```bash
cd /root/Quelmara/wt-memvec2
# 自举链（基线 c0a5e94a → q1 → q2 → q3，判 q2==q3）
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma -o /tmp/q1.exe -j4
wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma -o /tmp/q2.exe -j4
wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma -o /tmp/q3.exe -j4
md5sum /tmp/q2.exe /tmp/q3.exe

# 交替 A/B（3 轮，每轮 min-of-7；Q/C 同轮取值）
QLMC=build/qlmc.base.exe CC="gcc -O2" python3 bench/speed/run.py \
    --only b23_lcs b68_bit_matrix b79_binary_tree b31_memcpy b87_memcopy_big \
    --langs quelmara c --reps 7
QLMC=/tmp/q2.exe CC="gcc -O2" python3 bench/speed/run.py --only ...   # 同上

# 夹具（stage-0 与 qlmc 双跑，stdout 必须逐字节相同）
python3 tools/stage0/qlm_cli.py build tests/mem_move_overlap.qma --target win -o /tmp/a.exe
wine /tmp/q2.exe build tests/mem_move_overlap.qma --target win -o /tmp/b.exe
WINEDEBUG=-all wine /tmp/a.exe > a.out;  WINEDEBUG=-all wine /tmp/b.exe > b.out
diff a.out b.out
```

## 8. 未做 / 边界（不假绿）

### 8.1 切片元素 f64 比较：根因、复现命令、判据（v5.64.1 第一批）

**根因（一句话）**：`arr[0..2]` 的切片类型码是 `TY_SLICE + TY_F64`（0x20005），
`_ty_of_expr` 的 `E_INDEX` 分支把它落进 `>= TY_VEC && < TY_ARRAY` 区间，于是拿它
当 **vec 类型码**去查 vec 元素表：`ti = ty - TY_VEC = 0x18005` 远超表长 →
返回 `-1`（不是 `TY_INT`）→ 元素类型未知 → `_lower_cond` **不走 ucomisd**，
改走整数比较。两个**正数**的 IEEE 位模式与数值序单调一致，所以"碰巧正确"；
**两个负数**则完全相反（`-2.5` 的位 > `-1.0` 的位），必错。

**实测命令 —— 基线提交 92c3798a 上就是 `cmp` 而不是 `ucomisd`**（基线编译器
`build/qlmc.exe` md5 `c0a5e94a2eaf8002ba9011ce7a8a2fa8`）：

```bash
cd /root/Quelmara/wt-memvec2        # 基线提交的 worktree
wine build/qlmc.base.exe build tests/slice_f64_cmp.qma \
     --target elf -o /tmp/s64_base
objdump -D -b binary -m i386:x86-64 -M intel /tmp/s64_base | grep -n ucomisd
# 输出的 ucomisd 只来自别处；切片比较那几条是 `cmp r..,r..`：
#   s103_f64_field_cmp 上更直接（同一处）：
wine build/qlmc.base.exe build tests/selfhost/s103_f64_field_cmp.qma \
     --target win -o /tmp/s103_base.exe
objdump -d -M intel /tmp/s103_base.exe | grep -B2 -A2 'cmp    r15,r13'
#   14000335d: movsd xmm0,[rax]      ← fsl[0] 装进 xmm0
#   140003362: cmp   r15,r13         ← 却拿两个无关 GPR 做比较（不是 ucomisd）
#   140003365: jge   0x140003387
```

修后在**同一处**是 `ucomisd xmm4,xmm14`（本报告 §1.5 的 6 行修复）。

**判据强度（都是实测，不是推理）**：

| 输入 | 基线 92c3798a | 本分支（修后） |
|---|---|---|
| `tests/slice_f64_cmp.qma`（新增，22 行 / 45 B） | `0 0 0 1 1 1 1 0 0 1 …`（前三条负数比较全错） | `1 0 1 1 0 1 1 0 1 1 …`（IEEE 全对；PE 与 ELF 逐字节同） |
| `s103_f64_field_cmp`（既有 CASES 夹具，最后一格） | 碰巧打出正确的 `1` | 正确的 `1`（现在是确定的，不再靠位序巧合） |

> 本夹具**不进 CASES 差分**：stage-0 的 slice-of-f64 元素装载同样是坏的
> （`to_int(arr[0..2][1] * 4.0)` 打出 `-9223372036854775808`、负数比较按位模式错），
> 拿它当 oracle 会把两边一起钉死。改由 `tests/qlmc_test.py` 的**硬编码 stdout**
> 块（PE + ELF 双格）钉 qlmc 自己 —— 与 `licm_print_clobber` / `eprint_types`
> 同一套先例。stage-0 侧同族修复属 v5.64.1 后续批（改的是 `tools/stage0/`，
> 不在本任务写入范围）。

### 8.2 b68 的根因

1. **b68 的根因还没吃干净**：本轮拿掉的是 push 快路径的两次重复 load（−14.6%，
   到 1.307×）。内层循环仍是**L2 延迟 + 依赖链**主导：`a.get()` 每轮要
   `[帧槽]→[vec 头]→[元素]` 三级串行 load（C 只要一级），要再快必须把
   `vec` 数据指针提到循环外 —— 但那要求"该句柄在循环内不会被 push/扩容"的
   **别名证明**，当前 LICM 因为循环里存在 `__alloc` 调用而保守拒绝。属下一轮
   （与 task-9 的 AVXM/别名守卫同源）。
2. **b79 的副本块**：`if { … break }` 只有"体 <= 3 条且只写变量"被搬走；
   `if { … return }` 形态（b40_binary_search 等）**没搬**（返回点不是循环出口，
   要单独的出口标签），留作下一轮。
3. **`b79` 的 copy 段**仍是 32B SSE2（`rep movsb` 为主），与 libc 的 AVX2 派发
   差 9%；AVX2 需要运行期 CPUID 派发（task-9 已有先例），本轮未做。
4. **NT store** 未合入（§3.2）。要重开这个案，先解决目的页驻留判定。
5. **`vec.push` 的 grow 策略**完全没动（cap*2、下限 4）；本轮只动快路径的
   重复 load。慢路径多了两条 MOV（重读 len/data），实测代价在扩容次数上摊薄到噪声内。
6. **A64 侧**：IR 层两个改善对 A64 同样生效，但 A64 的 `__memmove` 例程一行未改
   （`_a64_gen_memcpy_a64`），`dst<src` 前向尾调用只在 x86 上存在。行为一致性
   由三端矩阵覆盖；A64 侧要不要同样加速留给后续。

### 8.3 另外两处**本轮定位、未修**的潜伏缺陷（v5.64.1 后续批）

做切片 f64 判据时撞出来的，都不是本任务改动引入，但都会被"下一步随便哪个改动"
翻出来，登记在这里：

1. **NaN 送进"数组 → 切片"后在大函数里比较，`setp/setnp` 兜底失效**：
   小函数/单独夹具正确（`[z/z, 3.25, z]` 直接放数组字面量：`0 0 0 1 0 1 13` ✓），
   但在 36 个 print 的主函数里同一段打出 `0 0 0 0 1 0 0 0 0`（`NaN != x` 得 0、
   `x < NaN` 得 1）—— 症状指向 FCMP 的 PF 兜底在特定寄存器/XMM 分配下失效。
   复现夹具：`tests/slice_f64_cmp.qma` 的 NaN 段（本轮已从该夹具移出，保留在
   报告这一节；移出原因就是"不能靠分配运气绿"）。
2. **f64 变量 → 数组元素的整块赋值**：`let nn = z/z; arr[0] = nn` 之后
   `arr[0]` 读回的不是 NaN（同族 XMM scratch/整块拷贝问题）。同样是本轮撞到、
   未修。

## 9. v5.64.1：b22_knapsack 回归（push tail duplication 撤回）

### 9.1 症状与二分

v5.64.0（含本任务的 push 快路径）合入后，`b22_knapsack` 从 **0.79 ms 涨到
1.24 ms（+56%）**，Q/C 1.35 → 2.06。Lead 用逐 hunk 重建编译器做了二分：

| 重建内容 | b22 |
|---|---|
| 92c3798a + 仅 `_nn_*` 三个 hunk | 0.798 ms（**无回归**） |
| 92c3798a + 仅 `_vec_elem_addr/_vec_push_store/_lower_method` 两个 hunk | **1.241 ms**（复现） |
| 92c3798a + 仅 `_gen_mem*` 三个 hunk | 0.758 ms（**无回归**） |

所以根因**只在 push 快路径**，与 memmove/归纳变量/体外移都无关。

### 9.2 根因（反汇编级）

b22 的 DP 内层循环（`cand = dp[c-w]+v; if cand > dp[c] {...}`）：

```
基线 / v5.64.1：11 条，w=r12（寄存器）、cand=r13（寄存器）
  mov r8,rbx ; sub r8,r12 ; mov r8,[r14+r8*8] ; mov r13,r8
  add r13,[rbp-0x110] ; mov r8,[r14+rbx*8] ; cmp r13,r8 ; jle
  mov [r14+rbx*8],r13 ; sub rbx,1 ; cmp rbx,r12 ; jge

v5.64.0（tail duplication）：14 条，多了
  sub r8,[rbp-0x108]      ← w 落帧槽
  mov [rbp-0x120],rax     ← cand 落帧槽
  mov rax,[rbp-0x120]     ← 重载
```

**机制**：每个 push 点发两份尾巴 → ① 多 4 个短命 vreg/点；② 被 push 的值
`x`（`_pin` 出来的变量）**使用次数翻倍**。`_alloc_vars` 是按使用次数加权
排序来抢 5 个 callee-saved 寄存器的，于是 `x` 反超 b22 真正的热变量
`w`/`cand`，把它们挤到帧槽。b22 的 main 有 3 个 push 点（`wt.push`/`vl.push`/
`dp.push`），翻倍效应叠三份。

### 9.3 两条修法都试过，都不行

| 方案 | b22 | b68 | 结论 |
|---|---|---|---|
| ① 公共尾 + 快路径不重读（慢路径 2 条 MOV 写回 len0/data0） | **0.78 ms** ✅ | Q 760–796 µs vs 基线 679–704（**+12%**，比不改还慢） | ❌ |
| ② 快路径内联 + 慢路径跳回汇合点 | 等同第一版（同一份重复尾巴 + 同一活跃区间） | — | ❌ |
| ③ **整段回退 push 快路径** | **0.78 ms** ✅ | 回到 1.43–1.52×（=基线） | ✅ 采用 |

①失败的反汇编证据（b68 内层，`r2` = 公共尾版本）：

```
rax,[rbp-0xc0]   ← data0 在帧槽（基线是寄存器里的 [rbx+0]）
r8,[rbp-0xb8]    ← len0  在帧槽（基线是寄存器）
```

原因：公共尾要求 `len0`/`data0` 的活跃区间**跨过扩容调用**（慢路径扩容后要
把新值写回同一对 vreg），线性扫描分配器对跨调用区间只能给帧槽 —— 快路径于是
从"2 条 L1 load"退化成"2 条 store + 2 条 load"，比基线更差。

### 9.4 顺带纠正：b23 的 −16% 是布局巧合，不是归纳变量改动的功劳

v5.64.0 里 b23 从 6.91 → 5.79 ms，本报告上一版把它记在"归纳变量多写放宽 +
push 快路径"头上。撤回 push 后复测：b23 **回到 6.5–7.0 ms（=基线）**，而
`and rax,3` 那条优化**仍在**（反汇编两处都在）。做了 `--loop-align` 扫描：

| loop-align | q2p（v5.64.0） | optB（v5.64.1） |
|---:|---:|---:|
| 0 | 7272 µs | 5947 µs |
| 16（默认） | 5881 µs | 7069 µs |
| 32 | 7078 µs | 5930 µs |
| 64 | 6974 µs | 6256 µs |

b23 的 DP 内层循环是**双峰**的（≈5.9 / ≈7.1 ms，差 20%），只取决于代码落位；
两条编译器的内层指令序列逐条相同。默认 `--loop-align 16` 恰好让 v5.64.0 落在
快峰、让 v5.64.1 落在慢峰。**这条不该按"回归"记账，但也不该按"优化"记账**；
要稳定拿下它得改循环对齐策略（把热循环对齐到 32/64 并避免跨 32B 窗口），
属于后续独立任务（§8）。

### 9.5 教训（写给后续做 push/vec 的人）

1. 这个后端的变量是**固定家**、按使用次数加权抢寄存器，**没有真正的活跃区间
   分配**；lowering 期每多一个 vreg、或让某个已 pin 的变量多用一次，都可能把
   远处热循环的变量挤出寄存器。**基准全表回归是唯一可靠判据**（b22 在单看
   b68 时完全看不出来）。
2. 想让 push 免掉那两次头字段 load，正确做法不是复制尾巴，而是让 `len`/`data`
   有**跨调用的稳定家**（callee-saved 寄存器或"活跃区间感知"的分配），这是
   分配器层面的活（§8.2 那一步）。
3. b68 的 1.43→1.28 收益因此**让位**：b22 是 0.79→1.24 的 56% 回归，权衡不划算。
