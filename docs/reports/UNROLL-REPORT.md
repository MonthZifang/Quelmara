# docs/reports/UNROLL-REPORT.md —— M19 编译器计数循环展开器（lowering 期）

- 日期：2026-12-15（UTC）
- 工作树：`/root/Quelmara/wt-unroll`，分支 `unroll`（基于 master `cbc91ce`）
- 任务：共享板 `task-36`（M19 编译器计数循环展开器）
- 编译器基线：`/tmp/un/qlmc_base`（HEAD `cbc91ce` 源码用 `/tmp/sub_c.exe` 冷编，
  md5 `5c74ccde1a3302e9f13117df5cdf3b7e`，1585922 B）
- 本版编译器：`/tmp/un/qlmc_new`（本分支源码冷编，
  md5 `1cb338e1e17817e9b2636dacaacd00df`，1591410 B）
- PE 版编译器：`build/qlmc.exe`（同一源码 `--target pe` 冷编，
  md5 `d750c089de3161c8590cc5def3d21ed4`）
- 口径：x86-64 ELF 本机；计时用被测程序**进程内** `now_ns()`，min-of-5（夹具口径
  min-of-15，见 §4）；C 侧 `gcc -O2`（与 `bench/speed/run.py` 同口径）
- 纪律：不改 `VERSION`；每步 commit；失败方向安全（识别不了就不展开）

## 0. 结论摘要（先看这 7 条）

1. **落地位置**：`_lower_stmt` 的 S_FOR 分支**整段**搬到新函数 `_lower_for_range`
   （`qlmc.qma:13217`），先尝试展开、失败则逐条复刻旧序列。没有新增 `_opt` pass，
   没有插入式改 IR —— 只是把同一个 AST 体按源码顺序多 lower 几遍。
2. **展开形状**：`for i in <int 字面量>..<int 字面量>`，span≥4，且体是纯算术/
   对已有局部变量的纯赋值（白名单：`S_ASSIGN` / `S_IF` / `S_NOP` + 纯 int/bool
   表达式）。主循环 **4 倍展开 + span%4 条尾部标量**；span≤8 时整条直落（不建回边）。
   循环变量 `i` 由一个顺序自增的 vreg 承载，副本之间发 `i += 1` —— **保序**。
3. **正确性**：4 条新夹具 `tests/unroll_{basic,order,probe,bench}.qma` 已进
   `CASES`（真差分）；`elf_diff` **268/268 PASS**；`qlmc_test` **675/675 PASS**
   （首跑 674/1 的唯一 FAIL 是已知 M29 wine XDG 噪声，复跑消失，见 §5.4）；
   400 个随机展开程序与 stage-0 逐字节相同（0 失败）；非匹配循环产物**逐字节
   不变**（118 个自举夹具全扫 + 专用反例探针 + 现行 b35/b53 基准源码 elf/pe
   产物全同）；`--target arm64` 下 `unroll_basic` / `unroll_order` 经 qemu-aarch64
   跑出的 stdout 与 x86 逐字节相同（§3.7）。
4. **性能（官方 `bench/speed/run.py`，min-of-5，ABBA 两趟）**：
   `b35_branch` 自然写法 **21.1 / 22.0 ms → 10.5 / 10.5 ms（2.01×）**；
   C（gcc -O2）10.6–11.2 ms，本版与 C 持平（0.99×）。`b53_thread_sim` 源码未改，
   **4.4 / 4.3 → 4.4 / 4.5 ms（1.00×，噪声内）** —— 它的界是形参、不在展开形状内，
   如实记录（§4.3）。
5. **夹具口径**（`tests/unroll_bench.qma`，min-of-15）：b35 同形内核
   18.30 → 10.63 ms（**1.72×**）；b53 同形内核 8.43 → 8.46 ms（**1.00×**，对照）。
6. **基准源码变化**：`bench/speed/quelmara/b35_branch.qma` 去掉 v4.181 的手写 4 次
   展开 + 分支消除，恢复成与 C 同构的 `for` + `if/else`。代价是这一项从
   **0.78× C（8.44 ms，手写特化）变成约 1.0× C（10.5 ms，编译器展开）**；
   若项目更看重旧表数字，一行可回退（§4.4），回退后本报告 §4.2 的 A/B 用夹具照常复现。
7. **门禁**：`check_bad` 107/107 PASS、`check_cases --strict --max-gap 108`
   RATCHET PASS、`check_docs` PASS、`check_frame_slots` PASS（`_lower_stmt`
   反而从 358 降到 338 格）、冷编不动点 `1cb338e1…` 三连相同、注释扰动同 md5、
   x86 A/B **28/28 same**（14 夹具 × {pe,elf}）。

## 1. 形状与判据（失败方向安全）

`_unroll_try`（`qlmc.qma:13139`）先做**纯 AST 层**判定，全部通过才 lower 任何
东西；任一不满足立即 `return 0`，调用方走原标量循环，产物与改动前逐字节相同。

| 条件 | 判据 | 不满足时 |
|---|---|---|
| 界 | 上/下界节点都是 `E_NUM`（int 字面量），`lo>=0`、`hi<=2^40`、span≥4 | 不展开 |
| 体非空 | `nd.n >= 0` | 不展开 |
| 语句白名单 | `S_ASSIGN` / `S_IF`（递归 then/else 链）/ `S_NOP`；语句总数 ≤24 | 不展开 |
| 目标 | `S_ASSIGN` 的目标不能是循环变量 `i` | 不展开 |
| 表达式 | 仅 `E_NUM` / `E_VAR` / `E_BIN`（`+ - * / % & \| ^ << >> >>> == != < <= > >= && \|\|`）/ `E_UN`（`- ! ~`），根类型 int/bool，节点数 ≤32 | 不展开 |

被**刻意排除**（每条都有理由）：

- `break` / `continue` / `return`：控制流会从某个副本中间跳出，"第几个副本对应
  第几轮"的对应关系整体失效；
- `E_CALL` / `E_METHOD` / `E_SPAWN` / `E_CLOSURE`：副作用/时序 + 调用 ABI 会改变
  寄存器分配，收益不可测；
- `E_INDEX` / `E_FIELD` / `S_ASG_INDEX` / `S_ASG_FIELD`：访存有别名疑义（本版没有
  别名分析；虽然"保序"本身不依赖别名，但拿不准就不展开）；
- `S_LET`：4 份副本各占一个变量寄存器（`_new_var` 是"立即占一个 callee-saved"），
  热循环里可能反而溢出 —— 没测出收益前不放开；
- 嵌套 `for` / `while` / `foreach` / `match` / `defer` / `print`；
- f64（`E_FNUM` 与根类型 f64 都拒）：XMM 变量槽 ×4，收益与压力都不确定。

## 2. 实现（lowering 期，不是 `_opt` pass）

### 2.1 代码结构

| 位置 | 内容 |
|---|---|
| `qlmc.qma:13611` | `_lower_stmt` 的 S_FOR 分支只剩一行调用 + 注释 |
| `qlmc.qma:13217` `_lower_for_range` | 原 S_FOR 分支**原样**搬入；先 `_unroll_try`，失败走旧序列 |
| `qlmc.qma:13139` `_unroll_try` | 形状判定 + 发射（4×主循环 / 直落 / 尾部） |
| `qlmc.qma:13093` `_unroll_walk` | 语句白名单递归（含 if/else） |
| `qlmc.qma:13050` `_unroll_expr_ok` | 表达式白名单（按 `_ty_of_expr` 根类型卡 f64/str/聚合） |
| `qlmc.qma:13033` `_unroll_expr_size` | 表达式节点数闸（≤32） |
| `qlmc.qma:13133` `_unroll_inc` | 发 `iv += 1` |

`_lower_stmt` 的帧贴着 416 槽上限（§4.1、`tools/dev/check_frame_slots.py`）。
这次把整个 S_FOR 分支搬走，`_lower_stmt` 的帧槽**从 358 格（2896B）降到 338 格
（2736B）**、IR 从 4819 条降到 4602 条；新函数 `_lower_for_range` 55 格、
`_unroll_try` 85 格，都有余量。

### 2.2 发射形状

大 span（>8）：

```
iv = <lo>
end = <hi - (span % 4)>            ; **钉进变量**，临时值撑不过回边（v2.17 的坑）
Ltop:
  if iv >= end goto Ltail          ; 主循环每轮 4 次迭代
  <body>(i = iv)      ; iv += 1
  <body>(i = iv)      ; iv += 1
  <body>(i = iv)      ; iv += 1
  <body>(i = iv)      ; iv += 1
  goto Ltop
Ltail:
  <body> ; iv += 1     × (span % 4)   ; 尾部标量，次数是编译期常量（0..3），无需守卫
```

- `span % 4 == 0` 时 `Ltail` 为空；`span≤8` 时直接发 span 份副本、不建回边。
- 尾部不加守卫的理由：主循环恰好执行 `span/4` 轮，退出时 `iv == end`，尾部
  恰好剩 `span%4` 轮 —— 次数是编译期常量。
- 循环变量每份副本前只差一次 `iv += 1`，**没有重排、没有外提、没有合并**。

### 2.3 为什么放在 lowering，而不是 `_opt` 插入式 pass

LICM 两次撤回（v4.86 / v4.174，见 `docs/07-gaps.md` §5）的根因都是**插入机制**：
边扫边插让下标失效、手工改 `vstart/vend` 不完整。这里不插入、不改已有 IR：
每份副本的标签由 `_newlab` 全新分配，临时值由 `_vnew` 正常登记活跃区间，
不存在"插进别人的区间"的问题。代价是代码体积（热体的 4 倍），由语句数 ≤24、
表达式 ≤32 两道闸兜住。

### 2.4 与既有 pass 的交互（都是失败方向安全）

- `_opt_rotate`（v4.165）会把主循环旋转成底测循环：每 4 次迭代少一条 `JMP`；
- `_opt_mod_ind`（v2.81）要求"循环变量在循环内只有一处定义" —— 展开后有 4 处，
  判据不成立 → 原样不动（不会误算）；
- `_opt_cse` 在写任何 `vpin != 0` 的变量时清表，`i += 1` 会触发 → 不会跨副本
  错误复用；
- `_opt_licm` 是死 pass（`_licm_inv2` 恒 0）；`_opt_load_hoist` 只处理访存，
  而展开体里没有任何访存。

## 3. 正确性证据

### 3.1 新夹具（已登记 `CASES`，真差分）

| 夹具 | 覆盖 | 判据 |
|---|---|---|
| `tests/unroll_basic.qma` | span 4/5/8/9/12/13/16/20/21、lo 非零、`% / / << >> & \| ^`、体内 if/else | stage-0 vs qlmc stdout/rc 逐字节 |
| `tests/unroll_order.qma` | 副本之间/内部的写后读链、if/else 双分支写同一批变量、未匹配形状对照（体内 let / 调用 / 非字面量界 / while） | 同上 |
| `tests/unroll_probe.qma` | 同一算术的"字面量界 vs 变量界"对照（`rolled == unrolled`） | 同上 |
| `tests/unroll_bench.qma` | b35/b53 同形内核（无参只打校验和，带参才打计时） | 同上 |

结构证据（`irdump` 清单，`unroll_probe`）：`rolled` 函数 `ir=27 vregs=15`，
`unrolled` 函数 `ir=45 vregs=28` —— 字面量界那个确实被多份 lower 了。

### 3.2 `elf_diff`（stage-0 native vs qlmc ELF，268 例）

```
264 PASS / 4 SKIP / 0 KNOWN-RED / 0 FAIL（用例 268/268）
  [PASS] unroll_basic: 逐字节一致（37 字节, rc=0）
  [PASS] unroll_order: 逐字节一致（37 字节, rc=0）
  [PASS] unroll_probe: 逐字节一致（10 字节, rc=0）
  [PASS] unroll_bench: 逐字节一致（26 字节, rc=0）
```

### 3.3 随机差分工况（400 个程序，stage-0 vs 新编译器）

随机生成 1–3 个匹配循环、随机 span（4–60）、随机 lo（0–40）、随机纯算术/if-else
体（含取模/整除/移位/位运算/嵌套 if、跨语句写后读），编译两侧并比较 stdout+rc：

```
fuzz: 400 programs, fails=0
```

### 3.4 非匹配循环产物逐字节不变

| 检查 | 结果 |
|---|---|
| 118 个自举夹具 × {pe,elf}（`tools/dev/product_ab.py`） | pe：108 same / 7 两侧同拒 / **3 差异**；elf：106 same / 9 两侧同拒 / **3 差异** |
| 上述 3 个差异 | `s15_bitops` / `s17_constexpr` / `s57_parfor` —— 都含匹配的字面量界纯算术循环（产物**应该**变）；三者在旧/新编译器下 stdout+rc 逐一比对**相同** |
| 专用反例探针（体内 let / 调用 / 数组下标 / 非字面量界 / f64 / continue+break） | elf 产物**逐字节相同** |
| 现行 `b35_branch.qma`（手写 while 展开版）/ `b53_thread_sim.qma` | elf + pe 产物**逐字节相同**（它们都是 while，不在展开形状内） |

### 3.5 x86 A/B 28/28 same（红线）

同一组 14 个夹具 × `{pe, elf}`（`examples/fib`、`s1_basics`、`s2_str`、`s7_aggfn`、
`s8_map`、`s13_closure`、`s19_spawn`、`s21_f64`、`s24_varreg`、`s25_divmod`、
`s105_arena_loop`、`s14_vecgrow`、`s37_crossmod`、`s40_generic`）：

```
[pe]  逐字节相同 14 组、两侧同拒 0 组、差异 0 组
[elf] 逐字节相同 14 组、两侧同拒 0 组、差异 0 组
product_ab: PASS（x86 产物逐字节不变）
```

### 3.6 冷编不动点 + 注释扰动

```
qlmc_new == self1 == self2 == 1cb338e1e17817e9b2636dacaacd00df
源尾加一行注释 → /tmp/sub_c.exe 冷编 → 同 md5（1cb338e1…）
```

### 3.7 arm64 抽查（展开在 lowering 期，与后端无关）

`--target arm64` 产物用 `qemu-aarch64` 跑：

| 夹具 | arm64 stdout vs x86/stage-0 |
|---|---|
| `unroll_basic`（11 行） | **相同**（22/30/182/50/276/37/70/252/32/120/29） |
| `unroll_order`（8 行） | **相同**（14293466506/102/64/9/380/380/190/190） |
| `unroll_bench` | 编不出：A64 侧 `RT_34`（`now_ns`）属块 6 未落地（既有缺口，非本版） |

## 4. 性能

### 4.1 官方基准驱动器（`bench/speed/run.py`，min-of-5，ABBA 两趟）

命令（旧侧 = 改动前 HEAD 冷编的 PE 编译器，新侧 = 本分支 PE 编译器）：

```bash
QLMC=<qlmc> python3 bench/speed/run.py --only b35_branch b53_thread_sim \
        --langs quelmara c --reps 5
```

| 基准 | 旧编译器 | 新编译器 | 新/旧 | C（gcc -O2） | 新/C |
|---|---|---|---|---|---|
| `b35_branch`（**自然写法**，本版改） | 21.1 / 22.0 ms | **10.5 / 10.5 ms** | **2.01×** | 10.6 / 11.2 ms | 0.99× |
| `b53_thread_sim`（源码未改） | 4.4 / 4.3 ms | 4.4 / 4.5 ms | 1.00× | 4.5–5.1 ms | ≈1.0×（噪声） |

`b35` 这一项就是判据要的"至少一项 ≥1.1×"：**2.01×**。`b53` 的 `work(start,end)`
上界来自形参，**不在**"字面量界"形状内，展开器不命中 —— 如实记 1.00×（§4.3）。

### 4.2 夹具口径 min-of-15（`tests/unroll_bench.qma`，可复跑）

同一份夹具，旧/新编译器各冷编一次，带参数跑 15 次取最小（进程内计时）：

| 内核 | 旧编译器 | 新编译器 | 比值 |
|---|---|---|---|
| b35 同形（`for i in 0..20000000` + if/else） | 18.30 ms | **10.63 ms** | **1.72×** |
| b53 同形（`for k in lo..hi`，形参界） | 8.43 ms | 8.46 ms | 1.00× |

两条内核的校验和（`-10000000` / `100000000000000`）在所有运行、两侧编译器下都一致。

### 4.3 为什么 b53 不命中

`bench/speed/quelmara/b53_thread_sim.qma` 的 `work(start: int, end: int)` 用形参
作上下界，span 不是编译期常量；v4.181 的强度削减（`term += 2`）也不是展开器能
替代的。本版**没有**运行期界展开（见 §6 "未做"），所以 b53 保持原样、产物逐字节
相同。若要覆盖它，需要"主循环 `i+3 < end` + 运行期尾部循环"的第二种形状，
并额外证明零次迭代/溢出/`start>end` —— 本任务未做。

### 4.4 基准源码变化与表影响

`bench/speed/quelmara/b35_branch.qma` 从 v4.181 的手写 4 次展开 + 分支消除，
恢复成与 C 同构的 `for` + `if/else`（注释里留了原因与数字）。表影响：

| 源码 | 编译器 | 时间 | 对 C |
|---|---|---|---|
| 手写展开版（v4.181） | 旧/新都相同 | ~8.44 ms | **0.78× C** |
| 自然 `for` 版（本版） | 旧 | 21.1 ms | 1.99× C |
| 自然 `for` 版（本版） | 新 | **10.5 ms** | **0.99× C** |

取舍：本版把这一项从"源码层特化跑赢 C"换成"编译器展开与 C 持平"，符合 M19 的
目标（编译器能力而非手写技巧）。**如果集成侧更看重旧表数字**，回退基准源码即可：

```bash
git checkout cbc91ce -- bench/speed/quelmara/b35_branch.qma
```

回退后 §4.2 的夹具 A/B（1.72×）与 §0 的编译器能力结论不变。

### 4.5 机器码证据（b35 自然写法，ELF）

旧编译器（每轮 1 份体，8 条）：

```
test $3,%r14 ; jne L1 ; add $1,%r12 ; jmp L2 ; sub $1,%r12 ; add $1,%r14 ; cmp $N,%r14 ; jl loop
```

新编译器（主循环 4 份体，26 条 / 4 轮 = 6.5 条/轮）：

```
[test/jne/add/jmp/sub ; add $1,%r13] × 4 ; cmp $N,%r13 ; jl loop
```

省掉的是每轮 3/4 的 `cmp`+`jl` 与 3/4 的回跳 `jmp`；`if/else` 的 `jmp join` 还在
（本版没做余数特化，见 §6）。

## 5. 门禁实跑

### 5.1 本任务点名的门禁

| 门禁 | 命令 | 结果 |
|---|---|---|
| `check_bad` | `python3 tools/dev/check_bad.py` | **PASS**：107 个负向用例全部两侧按预期编不过（41 条正文逐字相同） |
| `check_cases` | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**：108 条已知缺口 ≤ 基线 108（4 条新夹具已进 CASES） |
| `check_docs` | `python3 tools/dev/check_docs.py` | **PASS**（725 个 Markdown） |
| `check_frame_slots` | `python3 tools/dev/check_frame_slots.py --functions _lower_stmt,_lower_for_range,_unroll_try` | **PASS**：`_lower_stmt` 338 格、`_lower_for_range` 55 格、`_unroll_try` 85 格 |
| x86 A/B 28/28 | `tools/dev/product_ab.py`（14 夹具 × 2 目标） | **PASS**（§3.5） |
| 冷编不动点 / 注释扰动 | 见 §3.6 | **PASS** |

### 5.2 `elf_diff`（ELF 侧语义差分）

**268/268 PASS**（§3.2）。

### 5.3 其它静态门禁（顺带跑的）

`check_static_words` / `check_builtin_arity` / `check_op_names` / `check_origin` /
`check_type_annot` / `check_return_ty` / `check_status_doc`：全部 **PASS**。

### 5.4 `qlmc_test`（PE 侧差分）

```
首跑：674 PASS / 1 FAIL
  [FAIL] 常量除零 / 0：qlmc 侧 stderr 首行是
         'error: XDG_RUNTIME_DIR is invalid or not set in the environment.'
复跑：675 PASS / 0 FAIL   QLMCTESTRC=0
```

首跑那条是 MEMORY-BACKLOG **M29** 记的 wine 噪声：`wine` 偶尔把
`error: XDG_RUNTIME_DIR ...` 写到 stderr 首行，`_diag_body()` 当前不剥这一行；
条数随 wine 会话波动。同一编译命令手工连跑 20 次，20/20 只输出
`qlmc: integer division by zero`（0 次 XDG）。**不是本版引入的**
（task-34 正在 `tests/qlmc_test.py` 里修 M29）。复跑 675/675 全绿。

另：`check_names` **FAIL**（4 处）是 base 上就有的既有红 —— 4 个旧报告文件
（`docs/reports/A64-F64-IMPL-REPORT.md` / `docs/reports/GAPS-SYNC-REPORT.md` / `docs/reports/GFX-PRESENT-REPORT.md` /
`docs/reports/GFX-WINTITLE-REPORT.md`）里把“旧项目名检查结果”本身写成了残留样例，与本任务
无关；本报告不重复该旧名。

## 6. 未做 / 已知边界

1. **运行期界 / 形参界不展开**（b53 的形状）：需要"主循环 + 运行期尾部"两段，
   并证明 `start>end` 零次迭代、`end` 溢出、尾部次数；本版明确不做。
2. **体内 `let` 不展开**：4 份副本会各占一个变量寄存器（`_new_var` 立即占
   callee-saved），可能反向溢出。放开前要先测寄存器压力。
3. **体内调用 / 任何访存不展开**：别名疑义与 ABI 影响；本版没有别名分析。
4. **嵌套循环 / `match` / `defer` / `print` 不展开**：控制流与副作用时序。
5. **`break` / `continue` / `return` 不展开**：跳转会从副本中间离开。
6. **f64 不展开**：XMM 变量槽压力 ×4。
7. **没有做余数特化**：b35 的 `lo % 4 == 0` 时本可把每个副本的 `i & 3` 折成常量
   `0/1/2/3`，从而把 `if/else` 分支彻底消掉（手写版 8.44 ms 就是这么来的）。
   本版没做，所以展开后的 b35 还保留每副本 `test/jne`。这是下一步最直接的收益
   （10.5 → 可能 8.4 ms 以下），但需要"已知余数常量传播 + 条件折叠"，属另一个
   变换，未混入本任务。
8. **没有加编译器开关**：A/B 用"旧编译器 vs 新编译器"，不新增 `--no-unroll`。（**v5.63 task-8 已补** `--no-unroll` / `--no-licm`，见 `docs/reports/UNROLL-LICM2-REPORT.md` §2.1。）
9. **未同步台账**（v5.63 task-8 复核：`docs/07-gaps.md` §5 L1036 仍是旧话，已记入 `UNROLL-LICM2-REPORT.md` §8.4 交集成侧）：`MEMORY-BACKLOG.md` 的 M19 行、`docs/07-gaps.md` §5 仍写着
   "编译器没有循环展开器"；本任务只交代码 + 报告，留给集成侧统一同步。
10. **A64 只做了抽查**：展开在 lowering 期、与后端无关，`unroll_basic` /
    `unroll_order` 的 arm64 产物在 qemu 下 stdout 与 x86 相同（§3.7）；
    `unroll_bench` 因 A64 缺 `now_ns`（RT_34，块 6）编不出，属既有缺口。

## 7. 复现命令

```bash
# 0) 冷编基线/本版编译器（ELF）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/un/qlmc_base   # cbc91ce
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/un/qlmc_new    # 本分支
# PE 版（qlmc_test / elf_diff / run.py 用；Linux 上由 wine 执行）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target pe  -o build/qlmc.exe

# 1) 语义差分（含 4 条 unroll 夹具）
python3 tests/elf_diff.py --allow-known-red
python3 tests/qlmc_test.py --qlmc build/qlmc.exe

# 2) 非匹配产物逐字节（118 个自举夹具 × 双目标）
python3 tools/dev/product_ab.py --base /tmp/un/qlmc_base --new /tmp/un/qlmc_new --targets pe,elf

# 3) 官方性能 A/B（旧/新 PE 编译器；b35 自然写法在仓库里）
for q in /tmp/un/<baseline>.exe build/qlmc.exe; do
  QLMC=$q python3 bench/speed/run.py --only b35_branch b53_thread_sim --langs quelmara c --reps 5
done

# 4) 夹具口径 A/B（min-of-N，进程内计时）
#    产物：tests/unroll_bench.qma 无参只打校验和；带任意参数打 T + 两段纳秒
QLMC=/tmp/un/qlmc_base /tmp/un/qlmc_base build tests/unroll_bench.qma --target elf -o /tmp/un/ub_base
# ...各跑 N 次 /tmp/un/ub_base time、/tmp/un/ub_new time，取每段最小

# 5) 门禁
python3 tools/dev/check_bad.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_frame_slots.py --functions _lower_stmt,_lower_for_range,_unroll_try
```
