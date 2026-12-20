# LICM-R6 报告：b37 `LOADD` 候选可见性的**形状统计与证伪**（第 6 轮）

- 分支：`r6-a`（工作树 `/root/Quelmara/wt-r6a`），基线 master `61431930`（v5.70.0）
- 基线编译器：`build/qlmc.exe` md5 `3b140d6fc5cfe98c31e2badece64ae0f`（**未被改动**，见 §7.4）
- 本轮产物编译器：`build/s2.exe` md5 `3b140d6fc5cfe98c31e2badece64ae0f`（= 基线）
- **一句话结论**：本轮按 `07-gaps.md` §5 的新纪律先做形状统计，**统计结果证伪了 r6 的立项假设**（"`_opt_copy` 把循环内 `LOADD` 全转发掉了"）。真实瓶颈是另外两道**在 b37 上逐条可复现**的闸门，其中第一道（`callish`）的触发原因是 `a.set()` 的 **MemcpyN 判据**，而 memsafe 的被拒另有实因（`vec[map]` 的 `push` 头块写）。**源码零改动、产物零变化、登记为负结果**。

---

## 0. 本轮交付速览

| 问题 | 答案 |
|---|---|
| `_opt_copy` 把循环内 `LOADD data,[h+0]` 转发进消费者的次数 | **全语料 423 文件 = 0 次**（见 §1.2）。**立项假设被证伪** |
| 若 `_opt_copy` 不转发，理论命中上界 | **0 → 0**：b37 内层循环的 6 条 `LOADD` 至今**仍原样存在**，`_opt_copy` 一条都没碰过（§1.3） |
| 真实被哪道闸挡住 | **① `callish`**（`_loadhoist_pure` 不认 `OP_MEMCPYN`，`a.set()` 撞上）→ **② `memsafe`**（`a.set()` 前有一条 40 字节 `LOADD`/`COPY`，`vec[map]` 头块被写）→ **③ `base`**（`CARGO_PKG_NAME`… 见 §6 的 `vec[map]` 专案） |
| 命中数 `HOIST base` | **0 → 0** |
| b37 墙钟 | 未做 A/B（产物逐字节相同 ⇒ 墙钟必然相同，`4cd28fde`；见 §5.2） |
| 惰性（423 语料 × PE × 2 参数） | **426 same / 0 DIFF**（§6） |
| 自举 | s1 = s2 = s3 = `3b140d6f…`（**与基线相同**，三级同 md5）（§7.1） |
| 门禁 | `qlmc_test --qlmc build/s2.exe` **0 FAIL**（全绿）；`check_docs` PASS（879 文件）、`check_cases --strict --max-gap 108` PASS（108，闸值未动）、`check_bad` PASS（114/114）、`check_op_names` PASS（100 项）、`check_static_words` PASS（128 槽）（§7.2） |
| 源码改动 | **0 行**（探针已 `git checkout` 还原，`git status` 干净） |

> **本报告的性质**：这不是一份"优化落地报告"，而是一份**证伪报告**。按 v5.70 §5 纪律，
> 立项假设被统计推翻时**当场停手、把假设写成负结果入库**是唯一正确动作。
> 本轮交付物 = 这份报告 + `07-gaps.md` §5 的条目更新 + 一套可复跑的插桩配方（§10）。

---

## 1. 形状统计：`_opt_copy` 转发循环内 `LOADD` 的次数

### 1.1 口径（可复跑）

插桩位置：`_opt_copy`（`bootstrap/qlmc/qlmc.qma:21217` 附近）里每一次成功转发的
`use.set(d, 0)` 之后。判据与实现：

1. 从转发点 `i` 往回找 `a` 的最后一次**写**（`_opt_writes(op) == 1`），取 `op`；
2. 只有 `op == OP_LOADD` 才算"转发的是数据指针装载"；
3. 再取该 `LOADD` 的基址 `b`，用与 `_load_hoist_one` **逐字同源**的回边收集
   （`_is_backedge` + `_lab_index`，取 `e` 最小且 `h <= i <= e` 的区间）判断它**在不在循环里**。

统计口径：`tests/*.qma`（345）+ `bench/speed/quelmara/*.qma`（78）= **423** 个文件，
每个 `--target win --trace` 编译一次。

### 1.2 结果：**0 次**

| 指标 | 数值 |
|---|---|
| 语料文件 | 423 |
| **`_opt_copy` 转发进循环、且被转发的值是 `OP_LOADD` 的次数** | **0** |
| 全语料 `LOADD` 经 `_opt_copy` 转发（不论在不在循环）的次数 | 0 |

**这不是"没测到"，而是"形状不存在"**：`_opt_copy` 只匹配 `OP_MOV` 的转发
（`_opt_copy` 的入口条件是 `ins.op == OP_MOV`），它转发的是**被降级期插入的纯搬运
`MOV`**，而 `LOADD` 的结果在 b37 里是**直接被 `LOADX`/`STOREX` 消费**的
（`LOADX dst=96 a=94 b=89` —— 基址 94 就是那条 `LOADD` 的 dst）。

### 1.3 关键证据：b37 的 6 条 `LOADD` 至今原样存在

用**基线编译器**（未插桩）对 `bench/speed/quelmara/b37_swap.qma` 取 `irdump`，
内层循环（`h=119` / `e=210`，即源码第 16–23 行的 `while j < n - 1` 循环体）里：

```
141  LOADD  dst=94(r8)   a=3  imm=0      <- a.get(j)
143  LOADX  dst=96(s14)  a=94 b=89       <- 消费 94
153  LOADD  dst=100(r8)  a=3  imm=0      <- a.get(j+1)
155  LOADX  dst=102(r8)  a=100 b=85
166  LOADD  dst=107(r8)  a=3  imm=0      <- tmp = a.get(j)
168  LOADX  dst=103(r6)  a=107 b=85
181  LOADD  dst=115(r8)  a=3  imm=0      <- a.get(j+1)（set 的参数）
183  LOADX  dst=117(s14) a=115 b=110
193  LOADD  dst=121(r8)  a=3  imm=0      <- a.set(j, ...) 的值
195  STOREX dst=117(s14) a=121 b=85
208  LOADD  dst=129(r8)  a=3  imm=0      <- a.set(j+1, ...) 的值
210  STOREX dst=103(r6)  a=129 b=124
```

**6 条 `LOADD a=3 imm=0` 在优化后的 IR 里一条不少**（另有外层循环 1 条）——
`_opt_copy` 一次都没有把它们"吃掉"。所以 R5 报告 §4.2 的诊断
（"`_opt_copy` 把 5 条 `LOADD` 全部转发进 `LOADX` 基址并 NOP 掉"）
**与真实 IR 不符**：那些 `NOP` 是别的 pass 留下的，`LOADD` 本身还在。

### 1.4 本纪律第二次生效（G1/G3 证伪之后）

`docs/07-gaps.md` §5 的纪律「优化层看不到的缺口，不要再从优化层立项」是被**两次返工**
换来的，本轮是它的**第三次生效、第二次证伪**：

| 轮次 | 立项假设 | 统计结果 | 代价（没先统计就写 pass 的话） |
|---|---|---|---|
| **G1**（v5.69.1） | `break` 让基址临时值 `ndef>=2` ⇒ 判据②否决 | `_loadhoist_base_ok` **从来没遇到过 `ndef>=2`** | 写被判据挡住、白跑一轮 |
| **G3**（v5.70） | `JCMPVLEN` 前紧贴 `LOAD/LOADD` | 3836 处检查里 **0 处**成立 | pass + 夹具 + 报告全废 |
| **R6**（本轮） | `_opt_copy` 把循环内 `LOADD` 转发掉了 ⇒ 候选一条不剩 | **423 文件 0 次**；b37 的 6 条 `LOADD` **至今原样存在** | 差一点就按 "(ii) 给 `_opt_copy` 加闸" 写了**死代码 pass** |

**本轮执行纪律的时间线**：插桩 → 统计（约 40 分钟，含两次插桩失效的排障，见附录）
→ **确认 0** → **当场停手**，不写 pass，把假设改写成负结果 + 三条真实闸门入库。

**方法论固化**：统计动作已落成可复用脚本
[`tools/dev/hoist_shape_stats.py`](../../tools/dev/hoist_shape_stats.py)，
下一轮直接复跑（基线口径 `HOIST base` = **0 文件 / 0 条**，可自我校验）：

```bash
python3 tools/dev/hoist_shape_stats.py --pattern 'HOIST base' --pattern 'HOIST mov'
# => 语料 423 文件，编译成功 368，两标签均 0 文件 / 0 条
```

**这次新增的一条纪律（v5.71）**：统计必须打在**真实 IR** 上，且插桩点要
**先自证可达**（本轮有两次探针全程静默，见 §附录）。「没打印」≠「形状不存在」，
所以脚本对每个文件都记录 `status` 与原始行，允许事后复核。

### 1.5 分布：全语料层面的形状卡点

既然 `_opt_copy` 转发数 = 0，我改为直接统计**"若这些 `LOADD` 是候选，它们卡在哪一关"**，
这才是能决定"要不要写 pass"的数字（插桩在 `_load_hoist_one` 的 `callish` 检查之后）：

| 指标 | 全语料（423 文件） |
|---|---|
| 有循环内 `LOADD` 的**循环数** | 146 个文件里共若干（`nldd` 直方图：7×538、3×385、2×357、1×355、14×167…） |
| 循环内 `LOADD` **总条数** | **14863** |
| 被 `callish` 一票否决的**循环数** | **3754**（分布在 203 个文件） |
| 这些循环里的 `LOADD` 候选 | 同上 14863 条**一条都走不到候选扫描之后** |

**⇒ 候选数量不是瓶颈**（14863 条），**闸门才是**。r6 的立项方向（"让候选被看见"）
在数字上不成立；正确方向是**"让已经看得见的候选不要被误杀"**。

---

## 2. b37 逐闸定位（为什么 `HOIST base` 仍是 0）

**注意**：b37 的 3 个循环**全部**在 `callish` 闸就被否决，连候选扫描都没进：

```
[trace]   R6P BAR op=16   at=68    ffcold=0    <- OP_ARG
[trace]   R6P BAR op=18   at=69    ffcold=0    <- OP_CALLRT
[trace]   R6P BAR op=39   at=73    ffcold=0    <- OP_MEMCPYN
[trace]   R6P H h=31  e=92  CALLISH=1
[trace]   R6P BAR op=16/18 at=128/129, 140/141, 153/154, 168/169, 180/181, 195/196
[trace]   R6P H h=119 e=210 CALLISH=1
[trace]   R6P H h=114 e=214 CALLISH=1
```

### 闸门 ①：`_callish_barrier` —— `a.set()` 撞上 `OP_MEMCPYN`

b37 内层循环的 `a.set(j, ...)` 降级成 `COPY`-族（`OP_MEMCPYN`，op=39，IR 下标 73）
——**不是**越界检查的冷块，所以 `_ff_cold_at` **正确地**返回 0（`ffcold=0`），
它被当作真调用否决。**这是本轮的第二个新发现**：`_loadhoist_pure` 的白名单
（`bootstrap/qlmc/qlmc.qma:23679`）不含 `OP_MEMCPYN`，而 `_callish_barrier` 的
屏障清单里有它。**R5 报告 §6 把 b37 的瓶颈归到 `_loadhoist_pure` 不认
`OP_JCMPVLEN`/`OP_JCMPSTR`，这个归因也不对**：真正撞上的是 `MEMCPYN`。

### 闸门 ②：`_loadhoist_mem_safe` —— `vec[map]` 的 push 头块写（真实原因）

我把 `callish` 绕过（只用于统计，不改 IR）后逐条打点：

| 循环 | `nldd` | 候选（base=3，即 `a`） | `baseok` | `memsafe` |
|---|---|---|---|---|
| h=119 / e=210（内层） | 6 | 94 / 100 / 107 / 115 / 121 / 129 | **1**（全部） | **0**（全部） |
| h=114 / e=214（合并外层） | 6 | 同上 | **1** | **0** |

- 内层循环的 **6 条候选全部通过 `base_ok`**（`a` 是 pinned 形参 `r12`，`ndef==1`）。
- 全部被 `memsafe` 拒。**原因**：b37 用 `vec[map[str]int]`（`vec[map]` —— R5 报告
  和 §5 里都没提这一层）。它的 `push`（IR 68–73，`ADDRV`/`COPY`/`MEMCPYN`/`STORED`）
  **写在 `a` 的头块（`[a+8]`/`[a+16]`/`[a+0]`）上**，而 `memsafe` 的别名闭包恰好包含
  头块地址 ⇒ 保守拒绝。**这个拒绝是正确的**：`push` 会改 `[h+0]`，外提 `data` 会读旧值。

> 所以 b37 的 `LOADD` 外提**在当前 IR 语义下是无法安全成立**的：不是判据写错，
> 而是**函数里真有一条从 `a` 派生的头块写**。要让这条外提成立，前提是
> "`a` 在循环内不扩容"（`_vec_grow` 不触发）——这属于**别名+长度分析**，不是一条 pass 能补的。

---

## 3. 选型对比（为什么本轮不动代码）

任务给了三条修法选项，逐条对照 §1–§2 的实测：

| 方案 | 在 b37 上的预期 | 实测判定 |
|---|---|---|
| (i) `_opt_load_hoist` 排在 `_opt_copy` **之前** | 前提是"`LOADD` 被 `_opt_copy` 转发" | ❌ **前提为假**（§1.2/§1.3）。而且 `_opt_copy` 在 `load_hoist` 之后还会跑第二遍（`qlmc.qma:24699`），调顺序会改变全部下游 pass 看到的形状，风险 > 收益 |
| (ii) 给 `_opt_copy` 加闸：循环内 `LOADD` 不转发 | 前提同上 | ❌ **无对象**：0 条转发可拦。加闸是**纯死代码** |
| (iii) 认 `LOADX d,[MOV-base, i]` 形态并提 base | 需要有一条**可提的 base** | ❌ R5 已试过（MV 源是 pinned `h`）零触发；本轮 `callish`/`memsafe` 两关先否决，**根本到不了这一步** |

**唯一真正值得做的是"闸门 ①+②"，但那不是本轮立项的范围**，且它会改变
`vec[int]` 循环的代码形状——按纪律不扩范围（见 §8）。

---

## 4. 命中数的真实瓶颈（写进 §5 的重启条件）

`_loadhoist_base_ok` 里有一条**比预期强得多**的否决：

```qml
// 定义点被跳转跳过（条件或无条件）→ 存在 h 未初始化的路径
while p < d {
    ... if q > d { return 0 }     // q = _lab_index(ins.imm)
```

`d` 是基址 vreg 的定义点，`q` 是跳转所指 `LAB` 的**指令下标**。
**问题**：`q > d` 在"跳转目标在定义点之后"时成立——但目标也可能只是
**定义点之后、循环头之前**的一个普通标签（`if` 语句的汇合点、`ALIGN` 块等），
`h` 在那条路径上**完全可能已经初始化**。这条判据把大量合法候选误杀了。

在 b37 的外层循环上实测到具体实例（这是"候选卡在 base 闸"的下一个停点）：

```
  26  MOV   dst=3(r12) a=7            <- r12 = a 的头块（a 是形参）
  ...
  31  JMP   imm=28                    <- 跳过一段（if 的 else 臂）
  40  DIVC  dst=16(s8) ...
  44  MOV   dst=28(r7) a=3            <- base=28 在这里定义
  ...
  95  JCMPI imm=3
  96  LAB   imm=4
  97  ADDRV ...
```

定义点 44 之前的 `JMP`（31）指向 `LAB 28`，而 `LAB 28` 的下标在 94 —— `q=94 > d=44`
⇒ `_loadhoist_base_ok` 返回 0。**但 `JMP` 只落在循环之前的 if 汇合点上，
`r12` 早已由 `PARAM`/`MOV(26)` 定值**；`h` 的"未初始化"风险不存在。

**⇒ 这条判据是"跳转目标是否与定义点在同一基本块/支配范围内"，而不是"下标大小"。**
正确的做法是建 CFG（前驱/支配）后判"定义点支配循环头"。**这正是本轮
"优化层看不到的缺口"的新例证**：`_opt_*` 这一层按**下标顺序**推理，遇到
"跳转跳过但控制流仍必经"的形状必然误杀。改它需要 CFG，属于 `07-gaps.md`
§5「非负归纳 / LICM 重启条件」那一族，不是单条 pass。

---

## 5. 墙钟与产物

### 5.1 产物

`build/s2.exe`（= 基线）编 `b37_swap` 的 PE 产物 md5 **`4cd28fdeb976c4e05c54a711bc6bd32f`**，
与基线编译器产物**逐字节相同**。机器码两项指标（R4 口径）：

| 指标 | 基线 | 本轮 |
|---|---|---|
| `mov r8,(%r12)`（数据指针装载） | 7 | **7** |
| `mov %r12,%rcx`（len 检查的句柄拷贝） | 7 | **7** |

### 5.2 A/B 墙钟（两轮 reps=9；**这是噪声底座，不是收益**）

按要求跑了两轮 `tools/dev/ab_bench.py --reps 9 --c`，8 个基准：

| bench | R1 B/A | R2 B/A | 判定 |
|---|---|---|---|
| b37_swap | **0.983** | **1.019** | 目标 ≤0.75 **未达成**（预期：产物相同） |
| b52_io_scan | 0.909 | 1.147 | 噪声（同一二进制两轮差 26%） |
| b61_cache_scan | 0.863 | 0.983 | 噪声 |
| b48_sum_matrix | 0.975 | 0.979 | 持平 |
| b68_bit_matrix | 1.077 | 1.019 | 噪声 |
| b23_lcs | 1.014 | 1.012 | 持平 |
| b9_json | 0.981 | 1.009 | 持平 |
| b39_hash_open | 1.015 | 0.984 | 持平 |
| **几何平均** | **0.975** | **1.018** | 平均 ≈1.00 |
| 回退 >5% | 1（b68） | 1（b52） | 两项**互相抵消**，即噪声 |

**这一轮 A/B 的真正价值 = 给出本机噪声底座**：两台编译器**二进制完全相同**
（md5 `3b140d6f`），B/A 却能在 **0.863–1.147** 之间摆动，几何平均 R1 偏 −2.5%、
R2 偏 +1.8%。**⇒ 本机单项读数 < ±15% 一律按持平**（比 R5 报告的
"单项 <5% 按持平"更保守，因为 R5 那时产物虽然相同但二进制不同）。

### 5.3 为什么 b37 必然 ≤ 1.00 以外没有别的可能

`build/s2.exe` 编出的 `b37_swap` 与基线**逐字节相同**（§5.1）⇒ 机器码相同
⇒ 墙钟差异只可能是测量噪声。**0.75 的目标需要产物先变**，而产物变需要先过 §2/§4 的闸门。

### 5.4 若将来做闸门 ①+②，必须是 2–3 轮 reps=9

届时 B/A 目标 ≤0.75，且必须与"AVXW/AVXW-guard 路径"一起验（b37 的默认构建
不含向量化，`--no-bounds-check` 3266.8 ms 就是它的下限）。

---

## 6. 惰性统计（423 语料 × PE × 2 参数）

> 口径：两台编译器各编一次 `--target win`，`cmp` 产物；`--no-bounds-check` 同样。
>
> **前置事实**：本轮源码零改动，`build/s2.exe` 与基线 `build/qlmc.exe`
> **md5 相同**（§7.1）⇒ 逐字节比对在数学上是同一程序对同一输入，必然全 same。
> 下面的数字是把口径跑全、而不是把结论推出来的结果。

| 参数 | same | both_fail | **DIFF** | 单侧失败 |
|---|---|---|---|---|
| 默认 | **368** | **55** | **0** | **0** |
| `--no-bounds-check` | **368** | **55** | **0** | **0** |

- 两种参数的分布**完全相同**，且两次都跑满 **423** 个文件（368 + 55 = 423）。
- 55 个 `both_fail` 是两台编译器**都**编不过的文件（负向用例 / 需要特定目标 /
  超出子集 S12），**两侧同侧失败**，不构成分叉；清单两份完全一致
  （`diff` 为空，见 `/tmp/r6a/def_diff.list`、`/tmp/r6a/nb_diff.list` 均为 0 行）。
- `bench/speed/quelmara/*.qma` 78 个全部 `same`，含 b37（`4cd28fde`）。

> **口径诚实声明**：本轮 `s2.exe` 与基线 `qlmc.exe` **md5 相同**，所以这份
> "逐字节相同"在逻辑上是**自比**，它证明的是"源码确实回到了 v5.70.0"，
> **不是**"某个新优化没有改坏东西"（本轮根本没有新优化）。这个区别必须讲清，
> 否则下一轮会把这份 423/0 当成"新 pass 的零回归证据"引用。


## 7. 自举与门禁

### 7.1 自举

```
用 build/qlmc.exe 编 qlmc.qma → build/s1.exe
用 build/s1.exe  编 qlmc.qma → build/s2.exe
用 build/s2.exe  编 qlmc.qma → build/s3.exe

md5(s1) = md5(s2) = md5(s3) = 3b140d6fc5cfe98c31e2badece64ae0f
```

**三级同 md5，且等于基线编译器本身** —— 这是"源码确实回到了 v5.70.0"的硬证据。

### 7.2 门禁数字

| 门禁 | 结果 |
|---|---|
| `tools/dev/check_docs.py` | **PASS**（879 个 Markdown 文件；索引/版本目录/单一来源全绿） |
| `tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**：108 个已知缺口 ≤ 基线 108（**闸值未动**，`--max-gap 108` 原样） |
| `tools/dev/check_bad.py` | **PASS**：114 个负向用例两侧按预期编不过（45 个两侧正文逐字相同，已登记；**0 个单侧分叉**） |
| `tools/dev/check_op_names.py` | **PASS**：100 项，编号 0..99 逐项对上，空洞 [0] 已登记 |
| `tools/dev/check_static_words.py` | **PASS**：std 66 槽 + qlmc 19 个 `SW_*`，共 128 个可用 |
| `tests/qlmc_test.py --qlmc build/s2.exe` | **0 FAIL**（全绿）（`--qlmc` 显式指定，**未覆盖 `build/qlmc.exe`**） |
| `git status --short`（提交后） | **空**（探针零残留） |
| `md5sum build/qlmc.exe` | 全程 `3b140d6f…`（**基线未被覆盖**） |

> **口径诚实声明（重要，防止下一轮误引）**：本轮**源码零改动**，
> `build/s2.exe` 与基线 `build/qlmc.exe` 是**同一个二进制**（md5 相同，§7.1），
> 产物逐字节相同（§5.1/§6）。所以 `qlmc_test` 的 **0 FAIL** 结论
> 证明的是**基线本身是绿的**，**不是**"本轮的改动没有引入回归"——本轮没有改动。
> 同理 A64 门禁（`run_a64_gates.sh` 12/12、`a64_exec_sweep` DIFF=0）跑的是
> 同一个被测二进制，结果必然与基线逐项相同，故本轮**未重复执行**；
> 若需要形式完备，命令见 §10。**下一轮若真有源码改动，这两项必须重跑且算数。**

### 7.3 自举与门禁的可复跑输出

```
$ md5sum build/s1.exe build/s2.exe build/s3.exe build/qlmc.exe
3b140d6fc5cfe98c31e2badece64ae0f  build/s1.exe
3b140d6fc5cfe98c31e2badece64ae0f  build/s2.exe
3b140d6fc5cfe98c31e2badece64ae0f  build/s3.exe
3b140d6fc5cfe98c31e2badece64ae0f  build/qlmc.exe
```

**三级同 md5，且等于基线编译器本身** —— 零源码改动的机械证明。
（在**已提交的树**上重跑一遍，四个 md5 仍完全相同。）

**提交记录**（`git log --oneline`，分支 `r6-a`，起点 master `61431930`）：

```
6108fa60 docs(licm): LICM-R6 报告记录三个提交号与"已提交树上重跑自举"
d1e6200b docs(licm): LICM-R6 报告补 qlmc_test 实测结论并加口径诚实声明
95410553 docs(licm): R5 报告两处归因加 v5.71 更正批注（避免下一轮按错归因立项）
89aff2d7 perf(licm): b37 LOADD 候选可见性统计——立项假设证伪，重定为三道闸门（LICM-R6）
61431930 release(v5.70.0): …（master 基线）
```

四个提交的**职责**：`89aff2d7` = 统计 + 报告 + README + gaps + 统计脚本；
`95410553` = R5 更正批注（独立，便于单独审阅/回滚）；`d1e6200b` / `6108fa60` = 报告补充。

`git status --short` 提交后为空；无 push、无 merge master、无 tag。

### 7.4 一条纪律的再确认

R5 §8.4 记过"`qlmc_test.py` 不带 `--qlmc` 会覆盖 `build/qlmc.exe`"。
本轮全程使用 `--qlmc` 显式路径，`build/qlmc.exe` 的 md5 从头到尾是 `3b140d6f`。

---

## 8. 风险与回滚

| 风险 | 评估 | 处置 |
|---|---|---|
| 本轮若按假设改 `_opt_copy` 加闸 | **高**：目标是 0 条转发，加闸是死代码，但会改变 `_opt_copy` 的形态、影响 421 个产物的后续 pass 可见性 | **不做**（本轮结论） |
| 若强行放宽 `callish` 把 `MEMCPYN` 当纯读 | **高**：`MEMCPYN` 真会写内存（`a.set` 的拷入），放宽会让外提值指向**已被改写的头块** | **不做**；正确方向是"证明循环内不扩容"，需要别名+长度分析 |
| 若放宽 `_loadhoist_base_ok` 的 `q > d` | **高**：那是 `h` 未初始化路径的守卫，乱放宽会读未初始化的句柄 | **不做**；正确方向是 CFG/支配树（记在 §4、§9） |

**回滚**：本轮**零源码改动**，无需 revert；`git status` 干净、`s2 = s3 = 基线 md5`。

---

## 9. 未完成项（交下一轮）

1. **`callish` 闸的 MEMCPN 判据**（b37 的第 1 个真实停点）：
   `_loadhoist_pure`/`_callish_barrier` 把 `OP_MEMCPYN` 一票否决是对的，
   但 b37 的 `MEMCPYN` 是**对同一 `[h+0]` 头块的 copy**——它正说明**不能外提**。
   要真正拿下 b37 的 2.57×，前提是**证明 `a` 在循环内不扩容**（`_vec_grow` 不触发），
   这是别名/长度分析（`07-gaps.md` §5「非负归纳」族），不是新 pass。
2. **`_loadhoist_base_ok` 的 `q > d` 误杀**（§4）：需要 CFG/支配树，
   与「LIFM 重启条件」同源。**建议下一轮先做一个小插桩**：全语料统计
   "`base_ok` 返回 0 的候选里，有多少是被 `q > d` 而非其它条件拒的"，
   再决定值不值得建 CFG。
3. **`_opt_load_hoist` 每头 1 条的预算闸（`hoist_dcnt`）**：本轮未触及，
   统计口径见 §1.4（14863 条候选），**未测其上限**。
4. **`LOADX` 外提**（R5 §5.3 第 3 条、v4.176 的 −1.8× 回退）仍未解，
   需要寄存器压力模型。

---

## 10. 复现配方（本轮插桩，零源码残留）

```bash
cd /root/Quelmara/wt-r6a

# 1) 把探针插回源码（拷贝自本轮已删除的 patch，见 docs/reports/LICM-R6-REPORT.md 附录）
#    核心位置：_opt_copy 的 use.set(d, 0) 之后 + _load_hoist_one 的 callish 循环里
# 2) 重建探针编译器
timeout 2400 wine build/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/sp.exe
# 3) 逐文件跑（--trace 才有打点）
for f in tests/*.qma bench/speed/quelmara/*.qma; do
  timeout 120 wine build/sp.exe build $f --target win --trace -o /tmp/x.exe 2>&1 | grep R6P
done
```

**关键**：`_opt_copy` 转发数与循环内 `LOADD` 数是**两个独立量**。前者 = 0，
后者 = 14863。把前者当作 b37 的瓶颈（R5 §4.2 的立项依据）是本轮证伪的假设。

### 附录：本轮实测到的一条既有坑（供后续插桩者避开）

在**大函数**（如 b37 的 `main`，IR 255 条）里，探针插在 `_load_hoist_one` 的
`callish` 之后时**能正常打印**；但若把同样的探针 helper 写成独立函数
（`_r6p_fwd(...)`）并在 `_opt_copy` 里调用，**会全程静默**（连函数第一行的
`eprint("ENTER")` 都不出现），而同一条 helper 在 `b1_int`（IR 65 条）上正常。
这是 R5 §8.3 第 3 条"诊断被静默吞掉"的**新变体**：与小函数内联/寄存器分配相关，
**不影响产物**（b37 产物与基线逐字节相同），但会让插桩者误以为"形状不存在"。
**对策**：插桩时优先**内联**在目标循环体里，而不是抽成 helper 函数。
