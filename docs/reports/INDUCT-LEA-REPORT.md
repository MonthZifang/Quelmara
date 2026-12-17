# INDUCT-LEA-REPORT —— 归纳变量强度削减 + LEA/内存操作数寻址（task-5）

> 目标锚：`goal-418dd742`（性能追平 C）。本文件是 **v5.63 施工报告**：
> 逐项两趟 A/B、76 项全表回归、根因、判据与反例。
>
> 分支：`licm-lea-17`（基于 master `01f17508`）→ 合入 master `8f69fe7a`，随
> **v5.63.0**（发布提交 `650b7523`）出库。本文件 §2/§3/§5/§6 的数字是**合入态
> 复测**（2026-12-17 09:19–09:30 UTC；§6 的 gate 记录为 08:12–08:33Z，冷编自举 09:08Z）。　
> 基线编译器（A）：v5.62.0 发布编译器 `/tmp/qlmc_v562_release.exe`
> （1,828,864 B，sha256
> `def795281dcd719572ea749d207dc598e72ba5395d6485fa9b8078f533756c32`，
> 与 `docs/reports/V562-PERF.md` 的测量用编译器逐字节一致；冻结副本
> `/tmp/licm-lea/base/qlmc_base.exe`）。　
> 新编译器（B）：合入态 `build/qlmc.exe`（1,868,288 B，sha256
> `276aabd62206fb026b4341ace278c2bec6478739f6fd3617409c38c94597026e`，
> 冷编 `q1 == q2 == q3`）。　
> 测量环境：同 `V562-PERF.md`（Linux 7.0.0-44 x86_64，Xeon D-1581，gcc 15.2.0）
> 纪律：不改 `VERSION`（发版统一改）、不改 `tools/stage0/**`（stage-0 是差分
> 基线，本任务只让 qlmc 更强，不改参考实现）。

---

## 0. 方案（先写方案再改编译器，R2）

### 0.1 起点证据：差距是"每轮多 2–7 条"，不是算法

`PERF-RESIDUAL-AUDIT.md` §0 第 (2) 类"标量指令选择质量"。本任务开工前用
基线编译器把五个目标基准重新 `--target elf` 编出、`objdump` 逐条数内层循环
（`tools/dev/dumpasm.py` 不支持 ELF，本次用 `capstone` 按 program header
反汇编，脚本口径见 §7）：

| 基准 | qlmc 内层/轮 | C(-O2) 内层/轮 | 多出来的是哪几条 |
|---|---:|---:|---|
| `b28_matrix` | 9 | 6 | `mov r8,r12; add r8,rbx`（`ko+j` 每轮重算）+ `mov r9,[rbp-0x128]`（`av` 落槽后每轮重载） |
| `b14_fibiter` | 17 | 11 | `mov rbx,r13; add rbx,r14`（`t=a+b` 的 2-address 搬移）+ DIVC 序列的符号分离 |
| `b72_sort_insert` | 10 | 8 | `mov r12,r8`（`let ay = ap[y]` 的"临时值→变量"搬移） |
| `b18_insertion` | 10 | 8 | 同 `b72`（同一形状） |
| `b45_accumulate` | 7 | 5 | `mov r8,r14` / `mov r14,r8`（`s = s*n + k` 的两次搬移） |
| `b44_stack_sim` | 12 | 10 | `movabs magic` 在循环内（常数除法序列）+ `mov r15,r8` |

IR 层证据（`qlmc irdump <src> main`，与上表一一对应）：

```
b45: 36 MUL  dst=27(r8)  a=22(r14) b=19   ; t = s*n
     37 ADD  dst=22(r14) a=27     b=24   ; s = t + k     ← 消费者写的就是生产者读的变量
b72: 90 LOADX dst=67(r8) a=14 b=58        ; ay
     91 MOV   dst=65(r7) a=67             ; 变量 ← 临时值（单定义单使用）
b28: 303 ADD  dst=225(r8) a=210(r12) b=220(r3)   ; ko+j
     305 LOADX dst=227(r8) a=198 b=225
b14: 30 ADD  dst=25(r6) a=19(r13) b=21(r14)      ; t = a + b（dst≠a）
```

### 0.2 三条窄口径 pass + 一条发射器选择

按"**先证形状、再改一个字节**"的最小化原则，本任务只动四个点：

| # | 名字 | 位置 | 做什么 | 关掉它 |
|---|---|---|---|---|
| P-A | `_opt_inplace`（MOV 就地化 / 生产者重定向） | 优化期，`_opt_and_test` 之后 | `T = op ...` 后面紧跟 `MOV V = T`（T 临时值、单定义、单使用）→ 把生产者的 `dst` 直接改成 `V`，`MOV` 改 `NOP` | `--no-inplace` |
| P-B | `_opt_chain_add` 扩到 MUL | 优化期，链式累加融合 | `T = V * X` → `V = T + Y` 两条变 `V = V * X` → `V = V + Y`，零搬移 | `--no-inplace` |
| P-C | LEA 折叠 `base+index` | **发射期**，`_emit_binop` | `ADD d = a + b`（三者都在寄存器、`d != a`）→ `lea d, [a + b]` 一条 | `--no-lea` |
| P-D | `i*C` 累加器 | 优化期，`_opt_mod_ind` 之后 | 见 §0.3 | `--no-induct` |

**定稿状态（不要误读上表）**：P-A / P-B / P-C 已实现并生效（P-C 因 b14 回退
改为**默认关**、`--lea` 显式开）；**P-D 未实现** —— 只落了开关位（bit 19）与
§0.3 的设计/安全闸，`_induct_on()` 当前**零调用点**。本版交付的是三条 pass，
`i*C` 累加器留作增量（§1.4、§2.4）。

**为什么 P-C 在发射期而不是 IR 期**：IR 是 3 地址的，`ADD d,a,b` 本身没错；
多出来的那一条是"x86 是 2 地址"造成的。在发射期选 `lea` 既不改 IR、不改
寄存器分配、也不改 `use/ndef`，是这条优化唯一不引入新风险的位置
（与 `_emit_bini_peephole` 同一先例）。

**P-C 的对齐口径**（LEA-V2 的血泪）：task-68 实测 `disp8` 短编码把 b13 的
循环尾推过 16 字节边界，慢 12–14%。但本条的 `lea [base+index]` 是
**3–5 字节 vs `mov`+`add` 6 字节**，缩短是必然的；缓解手段是仓库默认
`[build] loop_align = 16`（`run.py` 逐基准传给 qlmc），循环头仍按 16 对齐
填充。实测定论见 §3：**全表无 >2% 真实回归**才收，否则回退。

### 0.3 P-D：`i*C` → 累加器（窄口径）

只认这一形状（就是审计点名的 `i*2+1`）：

```
LAB head
  q : BINI t = i, OP_MUL, C          ; t = i*C        （t 临时值/单定义/单使用）
  q2: BINI u = t, OP_ADD, K          ; u = t + K      （u 临时值/单定义）
  ...   u 的全部使用都在 [head, backedge)
      BINI i = i, OP_ADD, S          ; 归纳变量自增（S 常量）
      JMP head                       ; 回边
```

→

```
CONST acc, i0*C + K                  ; i0 = i 在 head 之前的 CONST 定义值（编译期算）
LAB head
  q : BINI acc = acc, OP_ADD, C*S    ; 一条顶原来两条
  ...
```

`i0` 由 `_const_before(ir, i, head)` 取 —— 只认"循环前最后一条定义 i 的指令是
`CONST`"，否则不做（保守）。**安全闸**（任一不满足就不做）：

① 回边 `JMP` 的目标标签**只能被这一条回边引用**（与 `_rotate_one` ③ 同一判据）
   —— 有 `continue` 时会多一条 `JMP head`，那条路径上累加器没被加过，
   会静默错值；
② `i` 在整个循环里**只被 `BINI i += S` 这一处写**（循环内写 `i` 的负向夹具靠这条拒绝）；
③ `i*C` 的溢出语义不可等价的情形不做：`C*S`、`i0*C+K` 必须都在
   `[-2^62, 2^62)` 内（乘 4 之后仍不越 64 位，编译期可判）；
④ `t`/`u` 都是临时值（`vpin==0`）、单定义、`u` 的使用全在循环内；
⑤ 循环内**没有调用/`MEMCPYN`/`STORE*` 写别名**需要重算的依赖（本 pass 只改
   纯算术的 vreg，不碰内存，故这条只用于排除"`u` 被跨迭代保存"的情形：
   要求 `u` 的 `vend` 落在回边之前）。

### 0.4 负向（必须逐字节不变）

P-D 若实现，需要拒绝的不可等价（**设计约束，本版未落代码**）：

1. **循环内写 i**：步长不是常量；
2. **别名**：`i*C` 的结果跨迭代保存，累加器会少加一次；
3. **溢出语义**：`C*S` 或 `i0*C+K` 越界（`C` 极大 / `S` 为负）；
4. **回边多入口**：`continue` 直接跳 `head`。

已落地的负向夹具 `tests/loop_induct_neg.qma` 覆盖 P-A/P-B/P-C 侧的不可等价
形状（与夹具头注释一一对应）：

1. **取址逃逸**：`&x` 传进被调后，读点不能沿用旧常量/旧临时值；
2. **循环内二次写**：归纳量/累加量在循环体里被额外写（单定义单使用被打破）；
3. **溢出回绕**：`s = s*C + k` 在 2^64 回绕下必须逐位等值（链融合不能改序）；
4. **别名**：两个句柄指向同一底层内存，写穿后读必须看到新值；
5. **条件写**：同一临时值在不同分支被复用，不能把生产者 dst 直接重定向。

负向夹具（`tests/loop_induct_neg.qma`）的判据分两层：

① **全关 = 基线**（硬判据）：三个开关全关（脚本里再叠 `--no-avxf`，把另
   一条线的 AVXF 也关掉）时产物与 v5.62 基线**逐字节相同** ——
   `loop_induct_pos` sha256 `d724e339ba09…`、`loop_induct_neg`
   `593278631a7b…`，两边都等于基线（§5.2）。
② **默认开启时的语义判据**（2026-12-17 定稿修正）：原方案写的"默认开启时
   夹具产物与基线逐字节相同"**不成立，也不应该成立** —— P-A/P-B 是**通用**
   形状 pass，负向夹具里 `let x = mem_load64(p, 0)`（`alias_reads`）与
   `main` 的装载本身就有合法的"LOAD 临时值 + MOV 变量"P-A 形状。逐函数
   `irdump` 对比（§5.3）证明五类**不可等价形状本体** IR 逐条相同；发生改写
   的两处都是**同位置拷贝消除**（LOAD 的 `dst` 直接改成变量 + MOV→NOP），
   不改装载/存储次序，与别名语义无关。语义判据因此落成
   **三端 stdout/rc 与基线逐字节相同 + 夹具自带 assert 全过**。

---

## 1. 实现

### 1.1 P-A：`_opt_inplace`（`bootstrap/qlmc/qlmc.qma:21332`）

形状：`p: T = op ...` 紧跟 `MOV V = T`，且 `T` 只有这一个读者。判据（任一
不满足就不改写）：

- `T` 是临时值（`vpin == 0`）、单定义（`ndef == 1`）、单使用（`use == 1`）、
  `TY_INT` 且非聚合；`V` 也是 `TY_INT` 非聚合；
- 生产者 op 在 `_ip_op_ok` 白名单：`LOAD/LOADD/LOADX/LOAD8D/LOAD8X/LOAD8I`、
  `BINI`、`TRUNC`、`ADD/SUB/MUL`、`AND/OR/XOR`。刻意**不含** `SHL/SAR/SHR`
  （变量移位借 `CL`）、`DIV/MOD`（隐式 `RAX/RDX`）、`CALL*`（跨调用）；
- 生产者若是二地址且 `b == V`（自读），不改写（否则把 `V` 的旧值读没了）；
- 改写：生产者 `dst := V`，`MOV` 改 `NOP`，`use[T]=0`、`ndef[T]=0`（让后续
  `use==1` 判据仍然准），`vstart[V]` 前移到生产者位置 —— 活跃区间必须覆盖
  前移后的读点（LICM `vend` 记错使用点是同一类坑）。

**Hotfix（`545eff3e`）**：`use/ndef/vty/vpin/vstart` 与 `vloc` 的长度在个别
IR（`--no-bounds-check` 下的 `b7_sort`/`b55_hash_chain`）**不同步**，直接
下标会让编译器自己 fail-fast（`vec index out of bounds`）。现在所有下标先
比长度、不同步就"这一处不改写"；两个基准恢复编译。

### 1.2 P-B：`_opt_chain_add` 扩到 MUL（`qlmc.qma:21391`）

`T = V * X` 紧跟 `V = T + Y` → `V = V * X; V = V + Y`。MUL 分支**受
`_inplace_on()` 闸**（ADD/SUB 分支是 v4.157 既有行为，不受闸，否则"全关 =
基线"会关掉基线本来就有的优化）。语义：低 64 位乘法有/无符号逐位相同
（mod 2^64 回绕），与 C 的 `int64_t` 一致；`d1.a == V`、`d2.b != V` 保证两条
读的仍是同一个旧值。同函数里 v4.170 的 `ADD r,V,t; BINI V,r,ADD,imm` 形态
不变。

### 1.3 P-C：`_emit_lea_add`（`qlmc.qma:25143`，**默认关**）

发射期：`ADD d = a + b`，`a`/`b` 都在寄存器（`vloc` 落在 `1..XLOC-1`）、
`d != a`，发 `lea d, [a + b]`（`_lea_rm_bi`）。三条硬闸：① `d == a` 不做
（`add` 本来就短）；② 若 `b` 的寄存器编码低 3 位是 RSP/RBP/R12/R13
（`&7 == 4`）则交换 base/index，两者都不行就放弃（x86 SIB 无 index=RSP）；
③ `--lea` 显式开、`--no-lea` 幂等关。

**为什么默认关**：`d23b604a` 实测 b14 的循环携带链 `t = a + b` 换成 `lea`
后 **+11%**（编码变化把循环尾推出 16 字节取指窗），全表没有别的项 >2%
收益，故整体回退成 opt-in。

### 1.4 P-D：`i*C` → 累加器（**未实现**，设计见 §0.3）

`NOINDUCT_BIT`（`SW_TARGET` bit 19）与 `_induct_on()` 已就位
（`_induct_on` 当前**零调用点**）；pass 本体、`_const_before`、回边单入口/
溢出窗口等五条安全闸只到设计。理由：本版合入窗口里 P-A/P-B 已有实测收益，
P-D 需要新正/负夹具与特殊形态证明，按"先证形状再动一个字节"的纪律留作
增量。**验收因此有缺口**：目标"至少 3 项 ≤1.20×/1.25× 且改善 ≥8%"只达成
1 项（b45），见 §2.4。

### 1.5 开关

三个开关落在 `SW_TARGET` 的 bit 19/20/21（`NOINDUCT/NOLEA/NOINPLACE`），
默认 = P-A/P-B 开、P-C 关。不新开 static_word 槽：128 槽已满，扩槽会改每个
产物的 `.bss`，直接撞"全关 = 基线逐字节"红线。读侧集中在
`_set_noinduct/_set_nolea/_set_noinplace` 与 `_induct_on/_lea_fold_on/
_inplace_on`（掩码只写一处，避免漏掩导致开关静默失效）。

---

## 2. 逐项两趟 A/B

口径：`tools/dev/ab_bench.py`（进程内 `now_ns()`、每项 min-of-15、A/B 同趟、
`--no-bounds-check`）；基线 A = v5.62.0 发布编译器，B = 合入态 `build/qlmc.exe`。
两趟**交换编译器顺序**（A→B、B→A），排除"先跑的那趟占便宜"。两趟测量时
loadavg 3.12 / 2.95（24 逻辑核，另有 agent 在跑 wine 三端套件）。

### 2.1 两趟结果（2026-12-17 09:21 / 09:24 UTC）

| 基准 | 第 1 趟 基线/新 (ms) | 第 1 趟 新/基线 | 第 2 趟 基线/新 (ms) | 第 2 趟 新/基线 | 判读 |
|---|---:|---:|---:|---:|---|
| `b45_accumulate` | 11.29 / 9.91 | **0.878** | 11.23 / 9.80 | **0.873** | **−12.5%~−12.7%，真实** |
| `b72_sort_insert` | 22.31 / 21.63 | 0.970 | 22.16 / 22.71 | 1.025 | 噪声（跨趟摆动 5.5%） |
| `b28_matrix` | 33.01 / 31.81 | 0.964 | 32.56 / 31.84 | 0.978 | −2~3.6%，边缘（全表 1.007） |
| `b18_insertion` | 1409.04 / 1406.77 | 0.998 | 1391.17 / 1397.65 | 1.005 | 持平 |
| `b44_stack_sim` | 7.31 / 7.41 | 1.015 | 7.16 / 7.19 | 1.004 | 持平 |
| `b14_fibiter` | 358.00 / 358.57 | 1.002 | 358.18 / 358.89 | 1.002 | 持平（LEA 关 ⇒ 产物同基线） |

6 项几何平均：第 1 趟 **0.970**、第 2 趟 **0.980**（原始 ms 重算 0.9797）。

### 2.2 全表同趟数（`docs/reports/PERF-V563.md`，min-of-5）

| 基准 | v5.62 (ms) | v5.63 (ms) | B/A |
|---|---:|---:|---:|
| `b45_accumulate` | 11.62 | 10.01 | **0.862（−13.8%）** |
| `b72_sort_insert` | 21.52 | 21.44 | 0.996 |
| `b28_matrix` | 32.33 | 32.57 | 1.007 |
| `b18_insertion` | 1388.56 | 1399.26 | 1.008 |
| `b44_stack_sim` | 7.51 | 7.35 | 0.980 |
| `b14_fibiter` | 350.61 | 352.46 | 1.005 |
| `b49_floyd`（task-6 AVXF，另行归因） | 1.89 | 0.85 | 0.448 |

### 2.3 候选分支预检（历史记录，min-of-5）

分支上最早的 6 目标 A/B 是 b45 −13.6%、b72 −3.2%、b18 −2.7%、b44 −2.0%、
b28 −1.7%、b14 持平。**复测结论：除 b45 外都不成立** —— b72 两趟摆动
5.5%、其余两趟/全表都回到 ±1%，是"毫秒级基准 + min-of-5"的噪声。报告不把
它们当收益（否则等于拿噪声发版）。

### 2.4 验收对账

| 验收项 | 目标 | 实测 | 判定 |
|---|---|---|---|
| 目标基准 ≤1.20×/1.25× 且改善 ≥8% | ≥3 项 | **1 项**（b45 −12.5%~−13.8%） | **未达成（1/3）** |
| 76 项无 >2% 真实回归 | 硬判据 | 无（§3.1） | 达成 |
| 全关逐字节同基线 | 硬判据 | 76/76（§3.2） | 达成 |
| 三端夹具一致 | 硬判据 | 一致（§5.1） | 达成 |
| 自举不动点 / check_docs / check_cases / gate_all | 硬判据 | 全 PASS（§6） | 达成 |

P-D（`i*C` 累加器）是补齐"3 项 ≥8%"的直接候选路径（`i*C+K` 形状出现在计数
循环里，审计点名的是 `i*2+1`），留作后续增量任务，本版不虚报。

---

## 3. 76 项全表回归

### 3.1 性能（`PERF-V563.md`，A/B 同趟 min-of-5，08:52 UTC）

- **76/76 有效**：校验和全部一致、无编译失败/缺项；
- **B/A：中位 1.000×、几何 0.991×**；改善 >5% 4 项（b49 0.448、b45 0.862、
  b32 0.931、b77 0.939）；min-of-5 初筛回退 >5% 7 项；
- 7 项初筛红项用 min-of-15/30 交替复测后**全部落回噪声带**（b68 1.042→
  0.996、b86 1.108→0.957、b48 1.083→0.961 等，逐项表见 `PERF-V563.md` §二）；
- 结论：**无 >2% 可判定真实回归**。B/C 中位 1.131×、几何 1.099×，与 v5.62
  发布态（1.13/1.11）持平，差距分布没有整体漂移。

### 3.2 产物逐字节（2026-12-17 09:19 UTC，本报告复测）

脚本：76 个 `bench/speed/quelmara/*.qma` × 3 种配置，`--target elf
--no-bounds-check`，逐文件 sha256（命令见 §7）。

| 配置 | 与 v5.62 基线逐字节相同 | 说明 |
|---|---:|---|
| 三条开关全关（AVXF 默认开） | **75/76** | 唯一不同是 `b49_floyd`（task-6 的 `OP_AVXF`，属另一条线） |
| 三条开关全关 + `--no-avxf`（四条线全关） | **76/76** | 硬判据成立 |
| 默认（三条全开、LEA 关） | 32/76 同、**44/76 不同** | pass 命中面很广；性能上只有 b45 >5%（§2） |

`b14_fibiter` 默认产物与基线**逐字节相同** —— 与"LEA 默认关、P-A/P-B 在该
形状不命中"一致，也和 b14 持平（1.002）互证。

> 44/76 命中 ≠ 44 项收益：P-A/P-B 消的是"同位置拷贝"，大多数循环的多余
> `mov` 不在关键路径上，乱序执行把它吃掉了（§4.1）。

`--no-avxf` 单独作用时 75/76 与默认产物相同、仅 `b49_floyd` 变化 ——
AVXF 在 76 项里只命中 b49，这一条也是 task-6 的"未命中形状逐字节不变"证据。

---

## 4. 根因结论

### 4.1 为什么只有 b45 真的变快

- b45 内层是**循环携带依赖链** `s = s*3 + k`：每轮的 `s` 是下一轮输入，
  多出来的两条 `mov` 直接串在这条链上（§0.1 的 IR：`MUL t=s*n; ADD s=t+k`），
  没有指令级并行可遮盖。P-B 合成 `imul s,3; add s,k`，链上少一拍 →
  11.3 → 9.9 ms（−12.5%，两趟一致）。
- b72/b18/b44/b28 的拷贝同样被消掉了（产物逐字节不同可证 pass 命中），但
  搬移**不在循环携带链上**：数据流里有多条独立链/访存可重叠执行，前端本来
  就吃不紧，去掉一条整数 `mov` 不改变 retire 上限，实测回到噪声（b28 两趟
  −2~3.6% 是唯一候选，全表 min-of-5 是 1.007，判噪声）。
- 这解释了 §0.1"每轮多 2–7 条"为什么只在 b45 兑现：**指令条数差距 ≠ 时间
  差距**，只有落在关键路径上的条数才是性能。

### 4.2 LEA（P-C）为什么回退

b14 的 `t = a + b` 是循环携带链（fib 三元赋值）。`lea` 少一条 `mov`，但
3 字节编码把循环尾推出 16 字节取指窗，实测 +11%（`d23b604a`）；b13 的历史
教训（LEA-V2 慢 12–14%）同型。保留 `--lea` 供后续与 `loop_align` 联合评估，
不进默认。

### 4.3 和 C 的差距还剩什么

本版之后 76 项 B/C 中位 1.131×、几何 1.099×。b45 已到 1.127×（PERF-V563
§二），b28 1.267×、b14 1.357×、b18 1.241× 等剩余差距**不是"每轮多 2–7 条
搬移"这一类**（本版已证伪其时间收益），而是除法序列/运行时/向量化等结构性
缺口。继续压标量搬移的边际收益很低，下一个结构性收益点应在 P-D
（`i*C` 累加器，减少乘加链）与向量化/运行时。

---

## 5. 三端夹具

两个夹具已登记 `tests/qlmc_test.py`（CASES 第 1360/1361 行；PE 走 wine 差分，
`elf_diff.py` 从 CASES 抓 ELF 差分 = stage-0 native vs qlmc）：

- `tests/loop_induct_pos.qma`：P-A/P-B/P-C 命中形状 + 期望值 assert
  （`chain_accumulate` b45 形、`fib_iter` b14 形、`move_loop` b72/b18 形、
  `address_sum` `ko+j` 形）；
- `tests/loop_induct_neg.qma`：五类不可等价反例（取址逃逸、循环内二次写、
  回绕链、别名、条件写）+ 期望值 assert。

### 5.1 三端执行（09:19–09:20 UTC，合入态编译器）

`--target elf`（x86-64 原生）/ `--target pe`（wine 10.0）/
`--target arm64`（qemu-aarch64）：

| 夹具 | 端 | rc | stdout md5 |
|---|---|---:|---|
| loop_induct_pos | x86-64 ELF | 0 | `7291b51004ab232b831386449f6a879b` |
| loop_induct_pos | PE / wine | 0 | `7291b51004ab232b831386449f6a879b` |
| loop_induct_pos | A64 / qemu | 0 | `7291b51004ab232b831386449f6a879b` |
| loop_induct_neg | x86-64 ELF | 0 | `e79f4dd07161130b6df1a062d4695c39` |
| loop_induct_neg | PE / wine | 0 | `e79f4dd07161130b6df1a062d4695c39` |
| loop_induct_neg | A64 / qemu | 0 | `e79f4dd07161130b6df1a062d4695c39` |

v5.62 基线编译器编出的同名产物执行 stdout 与上表**逐字节相同**（同一 md5、
rc=0）：三端 × 两编译器共 6 份输出一致。

### 5.2 产物逐字节矩阵

| 夹具 | 基线 sha256 | 全关（三条 + `--no-avxf`） | 默认 |
|---|---|---|---|
| loop_induct_pos | `d724e339ba09…` | `d724e339ba09…`（相同） | `d5fa4b870dee…`（命中形状，预期不同） |
| loop_induct_neg | `593278631a7b…` | `593278631a7b…`（相同） | `ece75771c65c…`（差异见 §5.3） |

### 5.3 负向夹具 IR 逐函数核对（§0.4 定稿修正的证据）

`qlmc irdump tests/loop_induct_neg.qma <fn>`，默认 vs `--no-inplace`：

| 函数 | 是否改写 | 改写内容 |
|---|---|---|
| `escaped`（取址逃逸） | 否 | — |
| `write_again`（循环内二次写） | 否 | — |
| `wrap_chain`（回绕链） | 否 | — |
| `conditional`（条件写） | 否 | — |
| `alias_reads`（别名） | 是（2 处） | `LOAD t,[p+8]; MOV x,t` → `LOAD x,[p+8]; NOP` |
| `main` | 是（3 处） | 同上，`let x = mem_load64(...)` 装载就地化 |

改写全部满足"生产者是紧邻前一条、目标变量单定义、MOV 无其它读者"，**不改
装载/存储次序**，与别名语义无关；两夹具运行输出与 assert 全部通过（§5.1）。
原 §0.4 "默认开启时负向夹具产物与基线逐字节相同"判据由此修正为"IR 形状级
+ 三端 stdout"（见 §0.4 定稿修正）。

---

## 6. 门禁

| 项 | 命令 | 结果 |
|---|---|---|
| 文档门禁 | `python3 tools/dev/check_docs.py` | **PASS**（rc=0；820 份 Markdown：无过期断言/索引完整/版本号同源） |
| 夹具注册 | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**（rc=0；107 个已知缺口 ≤ 108，无新增） |
| qlmc 全套差分 | `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **通过，失败 0**（合入前分支日志 `/tmp/licm_qlmc_test2.log`；精确计数只写在 `docs/06-status.md`；合入态由 gate_all 第 5 项复跑） |
| 全套门禁 | `python3 tools/dev/gate_all.py --compiler build/qlmc.exe` | **24/24 PASS**（exit 0；`/tmp/gate_v563/summary.json`，编译器 md5 `c3d21e46`，08:33Z 跑完） |
| 自举不动点 | `python3 tools/dev/build_all.py`（stage-1 == stage-2 口径） | **q1 == q2 == q3**（1,868,288 B；`/tmp/bootstrap_v563.log`：111/111 组一致、stage-2==stage-3、`-j auto` == `-j1`） |
| 全关产物 | §3.2 脚本 | **76/76 逐字节同基线**（四条线全关） |

---

## 7. 复跑命令

```bash
# 逐项两趟 A/B（§2.1；两趟交换编译器顺序）
python3 tools/dev/ab_bench.py \
  --compiler /tmp/qlmc_v562_release.exe --compiler build/qlmc.exe \
  --only b45_accumulate b72_sort_insert b18_insertion b44_stack_sim \
         b28_matrix b14_fibiter --reps 15
python3 tools/dev/ab_bench.py \
  --compiler build/qlmc.exe --compiler /tmp/qlmc_v562_release.exe \
  --only b45_accumulate b72_sort_insert b18_insertion b44_stack_sim \
         b28_matrix b14_fibiter --reps 15

# 76 项全表 A/B + vs C（§3.1）
python3 tools/dev/ab_bench.py \
  --compiler /tmp/qlmc_v562_release.exe --compiler build/qlmc.exe --c --reps 5

# 76 项"全关 = 基线"逐字节（§3.2）
for f in bench/speed/quelmara/*.qma; do
  n=$(basename "$f" .qma)
  wine /tmp/qlmc_v562_release.exe build "$f" -o /tmp/a.$n --target elf --no-bounds-check
  wine build/qlmc.exe build "$f" -o /tmp/b.$n --target elf --no-bounds-check \
       --no-induct --no-lea --no-inplace --no-avxf
  cmp -s /tmp/a.$n /tmp/b.$n || echo "DIFF $n"
done

# 三端夹具（§5.1；qlmc 输出的 ELF/A64 需要 chmod +x）
for t in elf pe arm64; do
  wine build/qlmc.exe build tests/loop_induct_pos.qma -o /tmp/pos.$t --target $t
  wine build/qlmc.exe build tests/loop_induct_neg.qma -o /tmp/neg.$t --target $t
done
chmod +x /tmp/pos.elf /tmp/neg.elf /tmp/pos.arm64 /tmp/neg.arm64
/tmp/pos.elf | md5sum; wine /tmp/pos.pe | md5sum; qemu-aarch64 /tmp/pos.arm64 | md5sum
/tmp/neg.elf | md5sum; wine /tmp/neg.pe | md5sum; qemu-aarch64 /tmp/neg.arm64 | md5sum

# 门禁（§6）
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/gate_all.py

# 负向夹具 IR 逐函数核对（§5.3）
for fn in escaped write_again wrap_chain conditional alias_reads main; do
  wine build/qlmc.exe irdump tests/loop_induct_neg.qma $fn > /tmp/$fn.def 2>/dev/null
  wine build/qlmc.exe irdump tests/loop_induct_neg.qma $fn --no-inplace > /tmp/$fn.noip 2>/dev/null
  diff -q /tmp/$fn.def /tmp/$fn.noip >/dev/null || echo "CHANGED: $fn"
done
```

### 7.1 未做 / 遗留

- **P-D（`i*C` 累加器）未实现**：开关位与设计已就位（§0.3、§1.4），是补齐
  "3 项 ≥8%"验收缺口的直接候选；需要新正/负夹具 + 回边单入口/溢出窗口证明。
- `tools/dev/opt_diff_fuzz.py` **未新增标量形状**：三条 pass 的差分覆盖由
  `loop_induct_pos/neg` + `qlmc_test` 全量（合入态通过、0 失败；精确计数见 `docs/06-status.md`）承担；模糊器目前只覆盖 autovec
  形状（AVXV/AVXM/AVXDP/AVXF/avxcopy）。
- LEA 的取指窗/对齐交互（b14 +11%）只做了回退，没做"LEA + `loop_align`
  32/64"的联合评估；与布局线（task-15 同域）相关。
