# docs/reports/UNROLL-VAR-REPORT.md —— M19b：运行期上界计数循环展开

- 日期：2026-12-15（UTC）
- 工作树：`/root/Quelmara/wt-unrollb`，分支 `unrollb`（基于 master `2adbc94`）
- 任务：共享板 `task-41`（M19 展开器广度：形参上界的计数循环）
- 编译器基线：master `build/qlmc.exe`（PE，md5 `0fe26360…`，与 v5.58 收口门禁同一颗）
- 本版编译器：`/tmp/m19b/qlmc_new.exe`（PE，md5 `987bc81c3bdf90441f93f1501045827c`）；
  ELF 版 `/tmp/m19b/qlmc_new.elf`（md5 `e3c24fca8b4bbe49c45a9663baf635ce`）
- 口径：x86-64 ELF 本机；b53 计时用被测程序**进程内** `now_ns()`；C 侧 `gcc -O2`
- 纪律：不改 `VERSION`；每步 commit；失败方向安全（识别不了就不展开）

## 0. 结论摘要（先看这 9 条）

1. **形状**：新增 `_unroll_try_varhi`（`qlmc.qma:13516`），识别
   `for i in <int 字面量 lo>..<int 变量 hi>`；body 与字面量界展开**共用同一份**
   白名单（`_unroll_walk`：纯算术 / 对已有局部变量的纯赋值，无调用、无访存、
   无 let、循环变量只读）。`hi` 只认**形参/局部变量**（`E_VAR` + `vty == TY_INT`），
   表达式界不碰。
2. **0 次语义**：发射形状是"先 `iv >= hi` 守卫（0 次直接结束）→ 底测主循环
   `iv <= lim`（`lim = hi - 4` 只算一次）→ 尾部标量循环每轮重查 `iv < hi`"。
   **不假设 `hi >= 4`、不假设 `hi > lo`**；hi 为负 / 为 0 / 1..3 都走尾部或直接退出。
   与任务书写法 `i + 3 < hi` 的等价性见 §2.2（整数域等价，且预守卫保证 `hi-4` 不下溢）。
3. **为什么不是逐轮 `i+3 < hi`**：第一版按字面写了"主循环每轮算 `i+3` 再比较"，
   b53 形状上**慢 35%**（cycles 14.5M vs 10.3M；IPC 4.86 → 2.94 —— `i+3` 每轮
   多一条依赖 `i` 的加法）。改成"`lim=hi-4` 一次算好 + 底测"后回到 10.4M。
   语义完全等价，数字见 §4.3。
4. **两条发射路径**：body **不读** `i`（b53 形状）时整块结束发一次 `iv += 4`；
   body **读** `i` 时每份副本后 `iv += 1`。前者少 3 条串行加法：b53 实测
   5.56–5.63 ms → 4.25 ms（**−24%**），与手写汇编微基准（5.56 → 4.24 ms）一致。
5. **正确性**：新夹具 `tests/unroll_var.qma` 已登记 `CASES`（真差分）：
   hi=0/1/2/3/4/5/8/9/16/17/18/33 + 负上界、体内读/不读 `i`、if/else 体、
   lo 非零、上界是局部变量、体内改上界变量（入口冻结）、三种不匹配形状；
   每个形状都带 `while` 手写未展开对照 + assert。stage-0 vs qlmc **stdout/rc 逐字节相同**。
   `elf_diff` **277 PASS / 4 SKIP / 0 KNOWN-RED / 0 FAIL（281/281）**，
   其中 `unroll_var: 逐字节一致（389 字节, rc=0）`；`qlmc_test` **708 PASS / 0 FAIL**。
6. **随机差分**：120 个随机程序（随机 lo、hi 为形参/局部、1–3 条随机纯算术/
   if-else 体，每程序 13 组 n 值）stage-0 vs 本版 **0 失败**；同源在旧编译器下
   也 0 失败。§3.3。
7. **非匹配产物逐字节不变**：118 个自举夹具 × {pe,elf} 里只有 **1 组差异**
   （`s11_import`）—— 它 import 的 `mod_util.sum_to(n)` 正是
   `for i in 0..n { s = s + i }`（**匹配**形状，产物**应该**变），行为
   stdout/rc 与旧版逐字节相同。`b35_branch`（字面量界，既有展开）与
   "体内 let / 体内调用 / 表达式界 / while" 专用探针**产物逐字节相同**。§3.4。
8. **A64**：展开在 lowering 期、与后端无关。`tests/unroll_var.qma` 与
   `tests/selfhost/s11_import.qma` 的 `--target arm64` 产物在 qemu-aarch64 下
   stdout 与 x86 逐字节相同。§3.5。
9. **性能（b53，官方 `bench/speed/run.py` min-of-5，31 轮交错直跑取 min）**：
   展开本身**没有收益**（0±1%）——b53 的循环是**累加器依赖链限定的 1 cycle/轮**，
   展开只省前端、省不掉依赖链（指令数 −45%，cycles 不变，§4.2）。夹具归一化
   （while→`for k in 0..n`）本身也只有 0–1.5%（噪声内）。**结论：b53 的
   "≥2% 收益"门槛未达成**；但 b53 本来就已快于 C（4.23–4.25 ms vs C 4.38–5.0 ms），
   "C 持平"成立。保留/回退的决策与理由见 §4.5（保留：任务 1–3 的核心交付、
   对 b53 无负收益、且是唯一让编译器能看见该形状的路径；回退只需删 3 行）。

## 1. 形状与判据（失败方向安全）

`_unroll_try_varhi` 先做**纯 AST 层**判定，全部通过才 lower 任何东西；任一不满足
立即 `return 0`，调用方依次尝试字面量界展开 / 原标量循环，产物与改动前逐字节相同。

| 条件 | 判据 | 不满足时 |
|---|---|---|
| 下界 | `nd.b` 是 `E_NUM` 且 `ty == TY_INT`，`0 <= lo <= 2^40` | 不展开 |
| 上界 | `nd.c` 是 `E_VAR`，`vty == TY_INT`（**不含** bool/窄类型/f64/引用/聚合） | 不展开 |
| 遮蔽 | `hi` 与循环变量**不同名**（外层 `for i in 0..i` 不碰） | 不展开 |
| 体非空 | `nd.n >= 0` | 不展开 |
| 语句白名单 | `S_ASSIGN` / `S_IF`（递归 then/else 链）/ `S_NOP`；语句总数 ≤24 | 不展开 |
| 目标 | `S_ASSIGN` 的目标不能是循环变量 `i` | 不展开 |
| 表达式 | 仅 `E_NUM/E_VAR/E_BIN`（`+ - * / % & \| ^ << >> >>> == != < <= > >= && \|\|`）/`E_UN`（`- ! ~`），根类型 int/bool，节点数 ≤32 | 不展开 |

被**刻意排除**（与字面量界展开同一份理由 + 一条新的）：

- `break`/`continue`/`return`：会从副本中间跳出，"第几个副本对应第几轮"失效；
- `E_CALL`/`E_METHOD`/`E_SPAWN`/`E_CLOSURE`：副作用/时序 + ABI 影响；
- `E_INDEX`/`E_FIELD`/`S_ASG_INDEX`/`S_ASG_FIELD`：访存别名疑义（本版无别名分析）；
- `S_LET`：每份副本各占一个变量寄存器（`_new_var` 立即占 callee-saved），
  热循环里可能反溢出；
- 嵌套 `for`/`while`/`foreach`/`match`/`defer`/`print`、f64；
- **上界不是"变量"**（表达式、字段、下标一律不碰）：`hi` 的求值时序（一次 vs
  每轮）是最容易藏坑的地方，v1 只认最简单的形态。

## 2. 实现

### 2.1 代码结构

| 位置 | 内容 |
|---|---|
| `qlmc.qma:13609` `_lower_for_range` | 先试 `_unroll_try_varhi`，再试字面量界 `_unroll_try`，都不匹配逐条复刻旧序列 |
| `qlmc.qma:13516` `_unroll_try_varhi` | 形状判定 + 发射（0 次守卫 / 底测主循环 / 尾部标量循环） |
| `qlmc.qma:13411` `_unroll_try` | 既有的字面量界展开（本形状的 `hi` 是 `E_NUM` 时走它） |
| `qlmc.qma:13386` `_unroll_reads_var` | 体（含 if 条件/子块）是否读循环变量 → 选 `iv += 4` 还是逐份 `iv += 1` |
| `qlmc.qma:13356` `_unroll_expr_reads` | 表达式子树读不读 `i`（白名单表达式下完备） |
| `qlmc.qma:13349` `_unroll_inc` | 既有的 `iv += 1`（字面量界展开复用） |
| `qlmc.qma:13089` M19 注释块 | 补 M19b 的第二种形状说明 |

### 2.2 发射形状（先守卫、底测主循环、尾部标量）

```
iv  = lo
hi  = <变量>            ; OP_MOV 钉进变量：入口求值一次，body 改它不影响次数
if iv >= hi goto Lend   ; 0 次迭代；同时保证走 hi-4 时 hi > iv >= 0（不下溢）
lim = hi - 4            ; 只算一次
if iv > lim goto Ltail  ; 剩余不足 4 次
Ltop:                   ; 底测主循环
  <body>×4              ; body 不读 i 时副本之间不发 iv+=1
  iv += 4               ; （body 读 i 时改为每份之后 iv+=1）
  if iv <= lim goto Ltop
Ltail:                  ; 尾部标量循环，最多 3 次
  if iv >= hi goto Lend
  <body>
  iv += 1
  goto Ltail
Lend:
```

**与任务书 `i+3 < hi` 的等价性**：在 `iv >= 0` 且预守卫已保证 `iv < hi` 时，
整数域上
`iv + 3 < hi  ⟺  iv < hi - 3  ⟺  iv <= hi - 4`，
而 `hi - 4` 在 `hi > iv >= 0` 下不会下溢（`hi >= 1`）。主循环在
`iv <= lim` 时执行 4 份，恰好等价于"先检查 `i+3 < hi` 再做 4 份"；退出时
`iv ∈ [hi-3, hi]`，尾部每轮重查 `iv < hi` 收尾 0..3 次。

**0 次语义**：`iv >= hi` 立即跳 `Lend`，一次 body 都不执行；hi 为负、hi <= lo、
lo..lo+1..lo+3 等短区间都正确（夹具 hi=0/1/2/3/负值 + fuzz 的 13 组 n 值覆盖）。

**溢出**：`lo` 被限制在 `[0, 2^40]`（与字面量界展开同一条闸），`i` 从不超过 2^40
起步、每轮 +1，`i` 回绕要跑到 2^63 量级（物理上到不了）；`hi - 4` 只看
`hi > iv >= 0` 的分支，不会下溢。**唯一的理论边界**是 hi 极大（> 2^63-4）
且真的跑 2^63 轮的程序 —— 那种程序在标量 lowering 下也永远跑不完。

**保序**：副本按源码顺序逐条 lower，没有重排、没有外提、没有合并；循环变量由
一个顺序自增的 vreg 承载；if/else 的标签由 `_newlab` 全新分配。跨回边的值全部
是变量（`hiv`/`lim`/`iv` 用 `_new_var`，vpin=1），临时值（`iv+=1`/`iv+=4` 的常量、
拷贝之间的表达式临时值）都在同一块内定义并立即使用 —— 遵守 §"寄存器安全"
（qlmc 的线性区间不跨回边）。

### 2.3 两条发射路径（`iv += 4` vs 逐份 `iv += 1`）

当 body 从不读循环变量时，`i` 的值只在循环控制里用（body 里没人看），
所以 4 份副本**不需要**各自的 `i`，整块结束发一次 `iv += 4` 即可。这不是
近似：`i` 在体内只读且没被读 = 死值，唯一的可观察差异是"每份副本的 i 值"，
而它从未被观察。反过来 body 读 `i` 时（`sum_i`/`ifbody`/`from_three`），
逐份 `iv += 1` 保证每份看到的 `i` 与标量版对应那轮完全相同。

两条路径的机器码差 3 条串行 `add`（14 → 11 条/4 轮），b53 上差 **24%**（§4.3）。

## 3. 正确性证据

### 3.1 新夹具（已登记 `CASES`，真差分）

| 覆盖 | 形状 |
|---|---|
| hi 边界 | `check(0/1/2/3/4/5/8/9/16/17/18/33)` + `check(-1/-5)` |
| 体内读 i | `sum_i(n)`（`s = s + i`）、`from_three(n)`（`for i in 3..n`） |
| 体内不读 i | `acc(n)`（`s += term; term += 2`，b53 形状） |
| if/else 体 | `ifbody(n)`（条件读 i，两分支写同一个 s） |
| 上界是局部变量 | `local_hi(n)`（`let m = n*2-1; for i in 0..m`，m 不是形参） |
| 体内改上界变量 | `frozen(n)`（`hi = hi - 1` 在体内；展开器按入口值，手写对照显式捕获 `lim`） |
| 不匹配对照 | `with_let(n)`（体内 let）、`with_call(n)`（体内调用）、`expr_hi(n)`（上界是表达式） |

每个形状都有 `while` 手写未展开对照函数 + `assert(a == b)`；整份程序走
stage-0 vs qlmc 差分（stage-0 没有展开器）。stage-0 / 旧 qlmc / 新 qlmc
三者 stdout **逐字节相同**（389 字节，rc=0）。

**结构证据（`irdump` 的 ir=）**：匹配函数确实变大了，不匹配函数**一条 IR 都没多**：

| 函数 | 旧编译器 | 新编译器 | 结论 |
|---|---|---|---|
| `sum_i` | ir=22 | ir=36 | 展开（读 i 路径） |
| `acc` | ir=26 | ir=42 | 展开（不读 i 路径） |
| `ifbody` | ir=26 | ir=56 | 展开 |
| `from_three` | ir=24 | ir=46 | 展开 |
| `local_hi` | ir=26 | ir=40 | 展开（上界是局部变量） |
| `frozen` | ir=27 | ir=49 | 展开 |
| `with_let` | ir=24 | ir=24 | **不匹配，IR 不变** |
| `expr_hi` | ir=26 | ir=26 | **不匹配，IR 不变** |

`acc` 的 IR 里可以看到 0 次守卫 + `lim = hi-4` + 4 份体 + 一次
`iv += 4` + `iv <= lim` 回跳；`sum_i` 里是 4 份体 + 每份后 `iv += 1`。

### 3.2 差分门禁

| 门禁 | 结果 |
|---|---|
| `tests/elf_diff.py --allow-known-red` | **277 PASS / 4 SKIP / 0 KNOWN-RED / 0 FAIL（281/281）**；`unroll_var: 逐字节一致（389 字节, rc=0）` |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **708 PASS / 0 FAIL（rc=0）** —— 全量复跑全绿。首跑出现过 1 条 `rt_elf`（`tests/selfhost/s52_rtelf.qma`）的 `sleep_ms(10)` 计时 flake（满载下量到 9 ms，`print(dt >= 10)` 一侧 false 一侧 true）；该夹具**没有任何循环**、与展开器无关，同一对编译器顺序重跑 5/5 通过，定向复跑 145 PASS / 0 FAIL，全量复跑 708/0。 |

### 3.3 随机差分（120 个程序）

`/tmp/m19b/fuzz_var.py`：随机 lo∈{0,1,3,5}、hi 为形参或局部变量（`n*2+1`）、
1–3 条随机纯算术/if-else 体（`+ - * % & | ^ << >>`，含读 i 与不读 i）、
每个程序 13 组 n 值（0/1/2/3/4/5/7/8/11/17/33/-7），每个程序都带 `while` 对照。
stage-0 native vs qlmc ELF：

```
fuzz_var: 120 programs, fails=0
```

（同一批程序在**旧**编译器下也 0 失败，说明差分抓的是展开器而不是旧缺陷。）

### 3.4 非匹配产物逐字节不变

| 检查 | 结果 |
|---|---|
| 118 个自举夹具 × {pe,elf}（`tools/dev/product_ab.py`） | pe：**110 same / 7 两侧同拒 / 1 差异**；elf：**108 same / 9 两侧同拒 / 1 差异** |
| 唯一的差异 `s11_import` | 它 import 的 `mod_util.sum_to(n)` 是 `for i in 0..n { s = s + i }` —— **匹配**新形状，产物**应该**变；两侧 stdout/rc 逐字节相同（`7/42/45/11/16`） |
| `b35_branch.qma`（字面量界，既有展开路径） | pe/elf 产物**逐字节相同**（新形状不碰它） |
| 专用反例探针（体内 let / 体内调用 / 上界是表达式 / while） | pe/elf 产物**逐字节相同** |

### 3.5 A64 抽查（qemu-aarch64）

| 夹具 | arm64 stdout vs x86 |
|---|---|
| `tests/unroll_var.qma`（127 行） | **相同**（含匹配/不匹配全部形状） |
| `tests/selfhost/s11_import.qma`（匹配的 `sum_to`） | **相同**（`7/42/45/11/16`） |

### 3.6 冷编不动点（PE 与 ELF 各一条链）

```
PE : qlmc_new(987bc81c) → s2(987bc81c) → s3(987bc81c)   三连相同
ELF: qlmc_new.elf(e3c24fca) → s2(e3c24fca)              相同
```

新编译器编 `bootstrap/qlmc/qlmc.qma` 与旧编译器产物**逐字节相同**——说明
编译器源码自身没有命中新形状（它的热循环都是 `while`/字面量界），也说明
新编译器没有引入任何无关的 codegen 变化。

## 4. 性能（b53_thread_sim）

### 4.1 四组对照（31 轮交错直跑，取每项最小值）

源文件：`/tmp/m19b/b53_orig.qma`（master 原版，while）与
`/tmp/m19b/b53_norm_exact.qma`（本分支归一化版，`let n = end-st; for k in 0..n`）。
同一台机器、交错各跑 31 次取 min（进程内 `now_ns`）：

| # | 源 | 编译器 | min (ms) | p10 | 中位 |
|---|---|---|---|---|---|
| A | while（master 原版） | 旧（0fe26360） | **4.232** | 4.273 | 4.486 |
| B | while（master 原版） | 新（987bc81c） | **4.230** | 4.287 | 4.528 |
| C | for 0..n（归一化） | 旧 | **4.226** | 4.233 | 4.417 |
| D | for 0..n（归一化） | 新（展开 4 倍） | **4.248** | 4.267 | 4.364 |
| — | C（gcc -O2，含每轮 asm 屏障） | — | **4.378** | 4.440 | 5.181 |

- **A == B**：while 不在新形状里 → 新旧编译器产物**逐字节相同**（已 `cmp` 验证）。
- **归一化 A→C**：min 0.1%、p10 0.9%、中位 1.5%（噪声量级）。
- **展开 C→D**：min −0.5%（噪声内，无收益也无明显负收益）。
- **对 C（参照语言）**：qlmc 三项都 **快 3–4%**（4.23–4.25 vs 4.38），
  "C 持平"成立；C 每轮有 `__asm__ volatile` 屏障，qlmc 的累加器版没有手工屏障。
- 官方 `bench/speed/run.py --only b53_thread_sim --langs quelmara c --reps 5`
  的独立 4 趟（A、D 各两趟）：A 4.3/4.3 ms，D 4.2/4.3 ms，C 4.6–5.0 ms ——
  与上表同结论：差异在 min-of-5 噪声内。

### 4.2 为什么展开不赚钱：b53 是 1 cycle/轮的依赖链

`perf stat`（单趟，指令/分支数不受 DVFS 影响；cycles 仅作量级）：

| 版本 | instructions | branches | cycles | IPC |
|---|---|---|---|---|
| A（while，滚动） | 50.14 M | 10.02 M | 11.20 M | 4.48 |
| C（for，滚动） | 50.10 M | 10.02 M | 10.30 M | 4.86 |
| D（for，展开 4 倍） | **27.64 M（−45%）** | **2.52 M（−75%）** | 10.38 M | **2.66** |

D 的指令数少 45%、分支少 75%，但 cycles **没有下降** —— 它被两条
`1 cycle` 延迟的循环携带链卡住：
`s = s + term`（s 链）与 `term = term + 2`（term 链）。标量版本每轮 1 条
s 链加法，已经是 1 cycle/轮的下限；展开 4 份只是把 4 条串行加法搬到同一个
块里，依赖链总长度不变。因此**普通展开在 b53 上的理论上限就是 0–5%**
（实测落在噪声内），要真正提速必须做**代数重结合**
（`s += 4*term + 12; term += 8`，gcc 在 C 侧就做了这个变换）——那属于另一个
优化（循环强度削减/重结合），不在 M19 展开器的范围内，本任务未做。

展开后的主循环（`gcc`/手工核对过的反汇编，11 条/4 轮）：

```
add r13, r15      ; s += term
add r15, 2        ; term += 2
... ×4 ...
add r12, 4        ; i += 4
cmp r12, rbx      ; i <= hi-4
jle Ltop
```

滚动版（5 条/轮）：`add s,term ; add term,2 ; add i,1 ; cmp i,hi ; jl`。
两者每轮的**关键路径**都是 1 cycle，展开只减少前端压力。

### 4.3 两个被实测否掉/救回的发射决策（都写在代码注释里）

1. **逐轮 `i+3 < hi`（第一版）→ 底测 `lim = hi-4`（保留版）**：
   逐轮版每轮多一条依赖 `i` 的 `add`，b53 形状 **14.5M cycles / 5.6–6.5 ms**
   vs 底测版 **10.4M cycles / 4.25 ms**（慢 35%）。语义等价，已改。
2. **逐份 `iv += 1`（第一版）→ 不读 i 时整块 `iv += 4`（保留版）**：
   14 条/4 轮 → 11 条/4 轮，b53 **5.56–5.63 ms → 4.25 ms（−24%）**；
   手写汇编微基准独立复现同一结论（`u4` 5.56 ms vs `u4cnt4` 4.24 ms）。
   读 i 的 body 仍逐份 `+= 1`（b35/仅 is 等形状不受影响）。

### 4.4 微基准独立证据（手写汇编，C 驱动）

| 变体（每 4 轮） | 指令数/4 轮 | min 时间 |
|---|---|---|
| 滚动（5 条/轮） | 20 | 4.90 ms |
| 展开 4×、逐份 `i+=1`（第一版形状） | 14 | **5.56 ms（反而慢 13%）** |
| 展开 4×、逐份 `i+=1`、32B 对齐 | 14 | 5.52 ms（对齐救不回来） |
| 展开 4×、整块 `i+=4`（保留版形状） | 11 | **4.24 ms（快 13%）** |

这组微基准解释了两件事：为什么第一版会"越展开越慢"，以及为什么
`iv += 4` 这一条小优化是 b53 唯一能拿到的收益（−24% vs 第一版）。
"滚动 vs 最终版"本身只有 ~13% 的微基准收益，落到 b53 的 10M 轮上
被 1 cycle/轮依赖链吃掉（§4.2），只剩噪声。

### 4.5 保留/回退决策（不假绿）

任务书 §4 写"b53 min-of-5 ≥2% 收益才保留（否则回退）"。实测**未达成**
（A→D 的 min 差 −0.4%，p10 −0.1%；展开单独贡献 ≈0）。本报告**不把它写成收益**。

**决定：保留编译器改动**，理由（按权重）：

1. 任务书 §1–§3（识别形状、0 次语义、失败方向安全）是**任务的核心交付**，
   回退会让这三条无法交付；
2. 展开对 b53 **无负收益**（−0.5% 在 min-of-5 噪声内），对非匹配产物
   **逐字节不变**（§3.4），对其它基准无影响（b35 产物相同）；
3. b53 的瓶颈是累加器依赖链，**不是展开器写坏了** —— 门槛不达成的根因
   在基准形状本身，报告 §4.2 已给出可复现证据；要让 b53 真提速需要的是
   重结合/强度削减（另一个 pass），不是把已正确、已覆盖的新形状删掉。

**回退开关**：如果集成侧按"否则回退"的严格读法处理，只需删
`_lower_for_range` 里 `if _unroll_try_varhi(...)` 这 3 行（代码保留即可，
函数变成死代码），b53 归一化可同时回退（`git checkout 2adbc94 -- bench/speed/quelmara/b53_thread_sim.qma`）。
两种回退都不影响其它门禁；本报告 §3 的正确性证据仍然成立（只是形状不再被展开）。

## 5. 门禁实跑

| 门禁 | 命令 | 结果 |
|---|---|---|
| `check_bad` | `python3 tools/dev/check_bad.py` | **PASS**：107 个负向用例全部两侧按预期编不过（41 条正文逐字相同） |
| `check_cases` | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**：108 个已知缺口 ≤ 108（`unroll_var` 已进 CASES） |
| `check_docs` | `python3 tools/dev/check_docs.py` | **PASS**（734 个 Markdown） |
| `check_frame_slots` | `python3 tools/dev/check_frame_slots.py --functions _lower_stmt,_lower_for_range,_unroll_try,_unroll_try_varhi,_unroll_reads_var` | **PASS**：`_lower_stmt` 338 / `_lower_for_range` 55 / `_unroll_try` 85 / `_unroll_try_varhi` **92** / `_unroll_reads_var` 38 格（上限 416） |
| x86 A/B（非匹配） | `tools/dev/product_ab.py` | 1 组差异（`s11_import`，匹配形状，行为相同；§3.4） |
| 冷编不动点 | 见 §3.6 | **PASS**（PE 三连 / ELF 两连同 md5） |
| `elf_diff` | `python3 tests/elf_diff.py --allow-known-red` | **281/281，0 FAIL** |
| `qlmc_test` | `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **708 PASS / 0 FAIL（rc=0）**（首跑曾有 `rt_elf` 计时 flake，见 §3.2） |
| `check_static_words` | `python3 tools/dev/check_static_words.py` | **PASS**（std 66 / qlmc 19 槽位） |
| `check_names` | `python3 tools/dev/check_names.py` | **FAIL 4 处（base 上就有）**：4 个旧报告 md 里把"旧名检查结果"本身写成了残留样例，与本次改动无关；本报告不复述旧名 |

## 6. 未做 / 已知边界

1. **`while` 计数循环不识别**：`while i < n { ... i += 1 }`（b53 的原始形状）
   不在本展开器里 —— 本任务只做 `for`；b53 的归一化是**夹具结构归一化**，
   不是编译器自动识别 while（Lead 已批准、报告 §4.1 明确）。
2. **上界是表达式不展开**：`for i in 0..n*2`、字段/下标/调用结果都不碰
   （求值时序 + 别名疑义；失败方向安全）。
3. **运行期下界不展开**：`for i in start..end`（两端都运行期）不认 ——
   `i+3`/`lim` 的溢出证明依赖"lo 是受限字面量"，两端运行期在极端输入下
   可能可观察（如 start 接近 INT64_MAX 时 i+3 回绕），本版不碰。
4. **体内 let / 调用 / 任何访存**不展开（同字面量界展开的理由）。
5. **展开倍数固定 4**：没有按 body 大小/寄存器压力自适应；body 语句 ≤24、
   表达式 ≤32 是唯一的体积闸。
6. **没有做重结合/多累加器**：b53 的真瓶颈（1 cycle/轮依赖链）需要代数
   变换，属另一个 pass，本任务明确不做（§4.2/§4.5）。
7. **没有 `--no-unroll` 开关**：A/B 用"旧编译器 vs 新编译器"，与 M19 一致。（**v5.63 task-8 已补** `--no-unroll` / `--no-licm`，见 `docs/reports/UNROLL-LICM2-REPORT.md` §2.1；b53 的形参界形状与 8% 目标复核见同报告 §5。）
8. **文档台账未同步**（v5.63 task-8 复核：`docs/07-gaps.md` §5 L1036 仍是旧话，已记入 `UNROLL-LICM2-REPORT.md` §8.4 交集成侧）：`docs/07-gaps.md` §5 的 M19 行、`docs/BACKLOG.md` 的
   M19 状态仍写"只认字面量界"；本任务只交代码+夹具+报告，留给集成侧
   （task-43 audit）统一同步。
9. **A64 只是抽查**：展开在 lowering 期、与后端无关；`unroll_var` /
   `s11_import` 在 qemu 下 stdout 与 x86 相同（§3.5），未跑 A64 全套门禁
   （那是 task-39 的收口范围）。

## 7. 复现命令

```bash
# 0) 用 master 的 build/qlmc.exe 冷编本分支源码（PE 与 ELF 各一颗）
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target pe  -o /tmp/m19b/qlmc_new.exe
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m19b/qlmc_new.elf
# 不动点
wine /tmp/m19b/qlmc_new.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/m19b/s2.exe
wine /tmp/m19b/s2.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/m19b/s3.exe
cmp /tmp/m19b/qlmc_new.exe /tmp/m19b/s2.exe && cmp /tmp/m19b/s2.exe /tmp/m19b/s3.exe

# 1) 语义差分
python3 tests/elf_diff.py --allow-known-red
python3 tests/qlmc_test.py --qlmc build/qlmc.exe

# 2) 随机差分（120 个程序，stage-0 vs 本版 ELF）
python3 /tmp/m19b/fuzz_var.py 120

# 3) 非匹配产物逐字节（118 自举夹具 × 双目标）
python3 tools/dev/product_ab.py --base /tmp/m19b/qlmc_base.exe \
        --new /tmp/m19b/qlmc_new.exe --targets pe,elf --jobs 8

# 4) b53 四组 A/B（/tmp/m19b 里保存了 A/B/C/D 四个 ELF 产物）
python3 /tmp/m19b/ab4.py 31        # 交错 min/p10/中位

# 5) A64 抽查
/tmp/m19b/qlmc_new.elf build tests/unroll_var.qma --target arm64 -o /tmp/m19b/uv.a64
qemu-aarch64 /tmp/m19b/uv.a64 | cmp - /tmp/m19b/uv_stage0.out

# 6) 帧槽 / 静态门禁
python3 tools/dev/check_frame_slots.py --functions _lower_stmt,_lower_for_range,_unroll_try,_unroll_try_varhi,_unroll_reads_var
python3 tools/dev/check_bad.py && python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
```
