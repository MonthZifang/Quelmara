# docs/reports/BINREC-DP-REPORT.md —— v5.66（task-27）fib 形线性递推 DP 化（c == 1，双累加器）

- 日期：2026-12-18（UTC）
- 工作树：`/root/Quelmara/wt-binrec-dp`，分支 `binrec-dp`，基线 `master
  e1757b3c`（v5.65.2 发布提交；本分支从 `bdaa7687` 起、合并前已 rebase 到
  `e1757b3c`，编译器源码无冲突）
- 任务：共享板 `task-27`（目标锚 `goal-ce423fa6`；`RELEASE.md` 已知问题 3
  「binrec 未达 ≥20%」的 B 线收尾）
- 基线编译器：`build/qlmc_base.exe` = master `e1757b3c`（v5.65.2 发布提交）
  的 `build/qlmc.exe`，md5 `aad8e838360f3cb92eff33f6ecffbe8c`，1,963,008 B
  —— 编译器源码 `bootstrap/qlmc/qlmc.qma` 自 `bdaa7687` 起未变，所以与
  任务书给出的 master 编译器是**同一份二进制**
- 本版编译器：`build/qlmc.exe`，md5 `ddf3c9b0ec9a4b3b647e1354def68bcb`，
  1,965,568 B（本分支源码用**基线编译器**冷编；见 §6 自举）
- 口径：x86-64 ELF 本机；计时用被测程序**进程内** `now_ns()`；C 侧
  `gcc -O2`（`bench/speed/run.py` 同口径）
- 纪律：不改主树 / `VERSION` / `RELEASE.md`；不 push；失败方向安全
  （识别不了就原路返回 0）

## 0. 结论摘要

1. **落地位置**：`bootstrap/qlmc/qlmc.qma` 的 `_binrec_try` 增加 **c == 1**
   分支（`_binrec_shape` 形状闸不变）：命中时整段函数体降成**线性递推自底
   向上迭代**（lag-2 双累加器），**调用数降为 0**；c >= 2 仍走 v5.65 的
   累加器循环（一行未动）。没有新增 opcode / 开关；A64 仍不接（逐字节不变）。
2. **顺带修掉一个潜伏的诊断缺陷**：`_ir_emit` 把 `OP_BINI` 的 `b` 槽（**子
   操作码**，`OP_ADD`/`OP_SUB`/…）当成 vreg 校验。c>=2 路径发 BINI 时 vreg
   表已经够大、从未触发；DP 路径在函数开头就发 BINI（vreg 表只有 4 项，
   `b=OP_SUB=4`），编译器一开始就报 `OP 57 的 b=4 超出 vreg 表`。已改为：
   **只对超界的 BINI** 跳过诊断与 vend 更新（b 在表内保持原行为），见 §2.2。
3. **性能（b3/b77，两趟交替 min-of-11；rebase 后空载式复测两轮）**：
   - `b3_recursion` 基线 **4.84–5.00 ms** → 本版 **210–213 ns**
     （**−99.996%**，约 2.3 万倍）；同机 `gcc -O2` **2.45–2.52 ms**
     （基线/C = **1.98–1.99×**，本版/C ≈ 0.00008）。
   - `b77_rec_fib` 基线 **425–427 µs** → 本版 **187–192 ns**
     （**−99.956%**，约 2,200 倍）；C **230 µs**（基线/C = **1.84–1.85×**）。
   - 两者 stdout 首行（返回值的唯一可观察结果）逐字节相同：
     `832040` / `75025`，rc=0。**这是算法级改写**（O(2^n) → O(n)），
     不是指令级微调 —— 见 §5.3 的解读边界，别把它当成"递归变快了"。
     new 侧绝对时间已到 `now_ns()` 计时器/CPU 调频噪声量级（多次测量
     99–228 ns），所以"倍数"按区间给，不拿最好看的单次写结论。
4. **产物同一性**：76 项基准 × {默认, `--no-binrec`} × {ELF, PE} 共 **304**
   份产物：默认开时**只有 b3/b77 的 4 份变化**（ELF+PE），其余 **148/148
   逐字节相同**；`--no-binrec` **152/152 逐字节相同**（与基线同 flags）。
   c>=2 形状（c2/c3）的 irdump 与基线一字不差；16 个反例（`binrec_neg`）
   默认产物与基线逐字节相同。**全语料** 339 份 `tests/*.qma` 里
   **270 份相同 / 7 份变化 / 62 份两侧都编不过（诊断/反例夹具）/ 0 份单侧
   失败**；7 份变化的是 `binrec_pos` + 6 个本就含 fib 形函数的既有夹具
   （`call_codegen2` / `call_overhead` / `rec_inline` / `s_temp_end_rebuild`
   / `selftest` / `t13_spawn`），这 7 份的 stdout+rc 与基线**全部相同**。
5. **三端**：`binrec_pos` / `binrec_neg` 的 ELF、PE(wine)、A64(qemu-aarch64)
   stdout+rc 全同；A64 产物与基线**逐字节相同**（本版只接 x86-64）。
6. **自举**：`q1 == q2 == q3`，三方 md5 都是 `ddf3c9b0…`。
7. **门禁**：`tests/binrec_dp_test.py` **31 PASS / 0 FAIL**；
   `tests/binrec_ab_test.py` **5/5 PASS**；`check_docs` PASS；
   `check_cases --strict --max-gap 108` RATCHET PASS；`qlmc_test`
   **887 项 PASS / 0 项 FAIL**（§9.1）。

## 1. 根因（v5.65 为什么只到 −10%）

v5.65 的 binrec 把

```
fn f(n: int) -> int { if n < K { return n }  return f(n-1) + f(n-2) }
```

降成累加器循环

```
acc = 0
while !(n < K) { acc += f(n-1); n -= 2 }   // f(n-2) 折成下一轮
return acc + n
```

只把**两个自调用里的一个**折成循环迭代、另一个仍是真的调用（还会被
v5.60/v5.62 的自递归内联展开成多份），所以调用数只减半：
b3 fib(30) 2,692,537 → 1,346,269 次，指令 35.39M → 31.47M（−11.1%），
墙钟 −10.6%，离 ≥20% 目标差；b3_recursion / b77_rec_fib 相对 C 仍
**2.085× / 2.021×**，是全表剩余最大两项（v5.65.1 后 b23 已 1.60×）。

对 **c == 1** 这一支，递推项恰好是 `f(n-1)` 和 `f(n-2)` —— 这不是"两个
独立子问题"，而是**同一条二阶线性递推的前两项**。`f` 在基区间上的值就是
`f(j) = j`（形状闸已证 base 恰为 `return n`），于是从基区间自底向上滚
双累加器即可，**一个调用都不需要**：

```
f(k) = f(k-1) + f(k-2)，基 f(j) = j (j < B)
cnt = n-(B-1); a = B-2; b = B-1
while cnt != 0 { t = a+b; a = b; b = t; cnt -= 1 }
return b
```

c >= 2 时 `f(n-c)+f(n-c-1)` 不是相邻项（间隔 c 与 c+1），不能这样滚；
它们继续走 v5.65 的累加器循环（本版一行未动，产物逐字节不变）。

## 2. 改法

### 2.1 `_binrec_try` 的 c == 1 分支

源码：`bootstrap/qlmc/qlmc.qma`（`_binrec_try`，`_lower_fn` 的单点调用不变）。

- **B 的求法**：base 条件节点 `cn` 已在 `_binrec_shape` 里验过是
  `形参 < K` 或 `形参 <= K`；`cn.a` 是运算符、`cn.c` 是常数节点。
  `n < K` ⇒ `B = K`；`n <= K` ⇒ `B = K+1`。令 `e = B-1`：
  `cnt = n-e`，`a = e-1`，`b = e`。
- **IR**：只用既有 opcode —— `OP_LAB / OP_JZ / OP_ADD / OP_MOV /
  OP_BINI / OP_JMP / OP_RET`（+ 初始化用的 `OP_CONST`）。`a/b/cnt` 用
  `_new_var(..., TY_INT)`，中间值 `t` 用 `_vnew` 临时值（不落帧）。
- **base 分支**：`_lower_cond(fc, cond, lbody, 1)`（条件不成立→进循环体），
  成立时 `OP_RET pv`（返回形参本身，形状闸已证 base 恰为 `return n`）。
- **循环**：`JZ cnt → ldone`；`t=a+b; a=b; b=t; cnt-=1; JMP ltop`。
- **无新开关**：仍只在 `_no_binrec() == 0` 且 `_cur_arch() == ARCH_X64` 时
  进入；`--no-binrec` 与 A64 都是零发射。
- **c >= 2**：分支条件 `if c == 1 { ... }` 之外原样保留 v5.65 代码。

### 2.2 踩到的坑：`_ir_emit` 误把 `OP_BINI.b` 当 vreg（历史遗留缺陷）

`OP_BINI` 的字段约定是 `dst = a <sub> imm`，**b 槽存子操作码**
（`OP_ADD=3 / OP_SUB=4 / …`，见 `_emit_ir_case_bini` 与 `_emit_bini_peephole`），
不是 vreg。但 `_ir_emit` 的诊断对所有 opcode 一视同仁：

```
if b > 0 && b >= len(fc.vend) { "OP … 的 b=… 超出 vreg 表"; _die(2) }
...
if b > 0 { fc.vend.set(b, i) }
```

v5.65 的 c>=2 路径发 BINI 时 vreg 表已经有几十项（`b=4 < len`），从未
触发；DP 路径在函数开头发 `cnt = n-(B-1)`，此时 vreg 表可能只有 4 项
（形参 + 条件临时 + cnt…），`b=4 >= len=4` → 编译 `fib` 直接
`qlmc: 内部错误：OP 57 的 b=4 超出 vreg 表`（q1/q2/q3 自举能过是因为
`qlmc.qma` 自己不含 fib 形函数，踩不到）。

修法（`_ir_emit`，最小、方向安全）：

- **只对超界的 `OP_BINI`** 跳过 b 诊断与 vend 更新；
- `b` 在表内时行为**一字不改**（保证 v5.65 c>=2 路径及其它所有 opcode
  的产物/分配不变）；
- 其它 opcode 仍按原诊断 fail-fast。

这条缺陷本身是 v5.65 引入 BINI 直接发射时留下的**潜伏门禁盲区**（触发
条件是"vreg 表 < 5 时发 BINI"，只有新 DP 路径会撞上）——已在本报告与
`tests/binrec_dp_test.py` 里留痕。

## 3. 正确性论证

- **基**：`(a, b) = (B-2, B-1)`，两者都 `< B`，都在 base 区间；
  base 分支恰为 `return n`，所以 `a = f(B-2)`、`b = f(B-1)` 严格成立。
- **归纳步**：每轮 `t = a+b = f(k-1)+f(k-2) = f(k)`，随后
  `(a,b) ← (b,t) = (f(k), f(k+1))`。循环 `cnt = n-(B-1)` 次后
  `b = f(B-1+cnt) = f(n)`。
- **进入循环时 `cnt >= 1`**：循环体只在 base 为假时执行，即
  `n >= B`（`<`）或 `n > K`（`<=`，等价 `n >= B`），故
  `cnt = n-(B-1) >= 1`，`while cnt != 0` 恰好执行 `cnt` 次。
- **算术**：加法在 int64 上按模 2^64 取，交换/结合律成立；递归展开的
  任何求值顺序给出同一个模 2^64 值，DP 逐位相同。
- **可观察行为**：形状闸保证函数体只有这一条 `return 两个自调用之和`
  （无副作用、无全局写、单 int 形参 / int 返回），所以求值次数从
  O(2^n) 降到 O(n) 不改变任何可观察结果（stdout / 返回值 / rc），只改变
  耗时与"深栈会不会爆"（见 §11 风险 2）。
- **边界**：`n < B` 直接 `return n`（与 base 分支逐字节同值）；`n = B`
  → `cnt=1` → `b = (B-2)+(B-1)`；`K=0`（`n<=0`）时 `e=0`、`a=-1`、
  `b=0`，`cnt=n`，负值由模 2^64 加法自然得到（测试覆盖 `k(0/1/2/9/30/60)`）。

## 4. 产物同一性与爆炸半径（实测）

| 扫描 | 覆盖 | 结果 |
|---|---|---|
| 76 项基准 × {默认, `--no-binrec`} × {ELF, PE} | **304 份产物** | 默认开**只有 b3/b77 的 4 份变化**；其余 **148/148 相同**；`--no-binrec` **152/152 相同** |
| `binrec_pos` c2/c3 irdump | 2 个函数 | 与基线**一字不差**（c>=2 走原累加器路径） |
| 仅 c=2/3 夹具默认产物 | ELF 1 份 | 与基线**逐字节相同** |
| `binrec_neg`（16 个反例）默认产物 | ELF 1 份 | 与基线**逐字节相同**（零发射） |
| `--no-binrec`：pos/neg/b3/b77 | ELF 4 份 | 与基线**同 flags** 逐字节相同 |
| `binrec_pos` / `binrec_neg` A64 产物 | 2 份 | 与基线**逐字节相同**（A64 不接） |
| 全语料 `tests/*.qma`（339 份，默认 ELF） | 339 份 | **270 同 / 7 变 / 62 两侧编不过 / 0 单侧**；7 变份 stdout+rc 全同 |

复跑：`python3 /tmp/binrec-dp/diff76.py`（逻辑=逐份编译 + 逐字节比较）；
`python3 tests/binrec_dp_test.py`（下面的专项门禁）。

证据日志（本次实跑）：`sweep2.log` sha256 `fbdf51fb…`、
`diff76_post.log` sha256 `a1b70e0d…`。

## 5. 性能

### 5.1 b3/b77 两趟交替 A/B（min-of-11）

口径：每项先编 base/new/C 三份 ELF，第一趟按 `base→new→C`、第二趟按
`C→new→base` 交替各跑 11 次，取每份 11 次进程内时间的**最小值**；
同一台机器（load ≈ 4.2，24 核）。

| 基准 | 基线 (ns) | 本版 (ns) | C `gcc -O2` (ns) | 基线/C | 本版/基线 | 本版/C |
|---|---:|---:|---:|---:|---:|---:|
| `b3_recursion` | 4,843,836 – 4,999,757 | **210 – 213** | 2,445,487 – 2,517,894 | 1.98 – 1.99 | **≈ 0.000043** | ≈ 0.00008 |
| `b77_rec_fib` | 425,570 – 426,954 | **187 – 192** | 230,480 – 230,915 | 1.84 – 1.85 | **≈ 0.00045** | ≈ 0.00083 |

（上表为 rebase 到 `master e1757b3c` 后**两轮**两趟交替 min-of-11 的区间；
每轮每份 22 次取最小。rebase 前另测到 new 侧 99 ns / 223 ns，属同一量级。
机器 load 2.6–4.7，24 核。）

- 改善幅度：b3 **−99.996%**（约 2.3 万倍）、b77 **−99.956%**（约 2,200 倍），
  远超验收线"≥80%"。
- 同源码同 stdio 口径下返回值逐字节一致（`832040` / `75025`，rc=0）；
  stdout 第三行的耗时按设计不同（计时区只包负载）。
- 复跑：`python3 /tmp/binrec-dp/perf.py build/qlmc.exe`。

### 5.2 与 C 的关系：从 ~2× 到"快五个数量级"

v5.65 时 b3/b77 相对 C 是 **2.085× / 2.021×**；本版把**这条特定递推**
从指数递归改成线性迭代，b3/b77 相对 C 变成 **≈0.00008× / ≈0.0008×**。
这不是"同样的递归调用被编译得更快"，而是**编译器识别出了递推结构并换了
算法**——与 C 编译器的差距不再由指令选择/内联决定。

### 5.3 解读边界（必须写进结论）

- b3_recursion / b77_rec_fib 这两个基准从此**不再度量"递归调用开销"**：
  它们度量的是"编译器能否把 fib 形递推折成 DP 循环"。跨语言性能表里若仍
  把这两项算作"递归基准"，会得出"Quelmara 比 C 快 3–4 个数量级"的误导性
  结论；建议 benchmark 报告把这两项标注为 **algorithmic（binrec-dp）**，
  或在冻结基线时另选一个不被 DP 化的递归基准（见 §11 未做）。
- 本版只识别**严格形状**（`if n<K {return n}` + `f(n-1)+f(n-2)`，单 int
  形参/int 返回、无副作用、AST 层可证），不识别一般线性递推、不识别
  c>=2 的 DP（那需要 lag-(c+1) 窗口 + 模 2^64 的乘法/矩阵，见 §11）。

## 6. 自举不动点

```
基线 build/qlmc_base.exe  (md5 aad8e838, 1,963,008 B)
  └─ build bootstrap/qlmc/qlmc.qma → q1  (md5 ddf3c9b0, 1,965,568 B)
       └─ q1 编自己      → q2  (md5 ddf3c9b0)
            └─ q2 编自己 → q3  (md5 ddf3c9b0)
```

`q1 == q2 == q3`（build/ 下保留了 `build/qlmc_q1..q3.exe`，均
`ddf3c9b0`）。冷编链可用 `python3 tests/binrec_dp_test.py --bootstrap`
一次复跑（本报告实测：PASS）。

## 7. 三端（ELF / PE-wine / A64-qemu）

| 夹具 | ELF（本机 exec） | PE（wine） | A64（qemu-aarch64） | A64 产物 |
|---|---|---|---|---|
| `binrec_pos` | PASS，stdout+rc | PASS，与 ELF 同 | PASS，与 ELF 同 | 与基线**逐字节相同** |
| `binrec_neg` | PASS，stdout+rc | PASS，与 ELF 同 | PASS，与 ELF 同 | 与基线**逐字节相同** |
| DP 生成夹具 `dp_small` | PASS，与参考模型/stage-0 同 | PASS，与 ELF 同 | PASS，与 ELF 同 | — |

说明：b3/b77 的 A64 产物两侧都编不过（A64 运行库缺 `RT_34`，与 binrec
无关），不是本版引入的差异；A64 侧 `_binrec_try` 仍第一行检查
`_cur_arch() != ARCH_X64` 返回 0，零发射。

## 8. 专项门禁

`tests/binrec_dp_test.py`（本任务新增，31 PASS / 0 FAIL / 0 SKIP，含
`--bootstrap`）覆盖：

1. DP 语义：生成 `dp_small.qma`（`<`/`<=`、K=0/2/7、n=0/1/2/3/6/7/8/9/10/30）
   与 `dp_big.qma`（n=60 四个基形状），逐值对 **Python 参考模型
   （mod 2^64、有符号打印）**；小值另与 **stage-0** 参考编译器差分 stdout+rc；
2. 三端：`dp_small` 的 ELF/PE(wine)/A64(qemu) 一致；`binrec_pos`/`binrec_neg`
   的 A64 产物逐字节同基线、qemu stdout+rc 同 ELF；
3. `--no-binrec`：pos/neg/b3/b77 与基线**同 flags**（两边都加）逐字节相同；
4. c>=2：仅 c=2/3 夹具默认产物逐字节同基线 + c2/c3 irdump 一字不差；
5. 命中/反例：`binrec_pos` 的 5 个 c==1 函数 irdump 变且**无 CALL**；
   `binrec_neg` 默认产物逐字节同基线；b3/b77 默认产物变、首行值正确；
6. 性能：b3/b77 min-of-5 相对基线改善 ≥80%（实测 0.00004 / 0.0005）；
7. `--bootstrap`：q1==q2==q3。

已通过 `tests/run_win_tests.py` 的 `case_binrec_dp()` 接入常备 win 回归
（传 `--no-perf`；性能数字仍由本报告与独立命令测）。

`tests/binrec_ab_test.py`：**5 PASS / 0 FAIL**（正/负夹具、三项基准抽检）。
本任务同时修了它的一处**口径漂移**：基线编译器（master v5.65.2）默认也
开 binrec，旧测试拿 `--no-binrec` 产物去比**基线默认产物**；现在两边都传
`--no-binrec`（同 flags 对照），与任务书"关闭开关逐字节"的原意一致。

## 9. 其它门禁

| 门禁 | 命令 | 结果 |
|---|---|---|
| 文档 | `python3 tools/dev/check_docs.py` | **PASS**（846 份 Markdown，无过期断言/索引完整） |
| 夹具注册 | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**（108 个已知缺口 ≤ 基线 108） |
| 回归差分 | `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **见 §9.1** |
| binrec 专项 | `python3 tests/binrec_ab_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe` | **5/5 PASS** |
| DP 专项 | `python3 tests/binrec_dp_test.py --bootstrap` | **31 PASS / 0 FAIL** |

### 9.1 `qlmc_test`（全量）

```
python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe
  → 887 项 PASS / 0 项 FAIL，rc=0（1281 行日志，md5 c752b3817bac5aeb30704b6a89d5a7e3）
```

- 在 rebase 到 `master e1757b3c` 之后、空载窗口里跑（`nice -n 10`，机器
  load 3–28 波动，约 13 分钟）；887/0 与 master 发布的 qlmc_test 计数一致。
- 日志：`/tmp/binrec-dp/qlmc_test3.log`，sha256
  `15442f86af0ee42ccac0c8948c96156d931dd9a1323826ff65a3c20faa04bcb2`。

## 10. 复跑命令

```bash
cd /root/Quelmara/wt-binrec-dp

# 编译器：基线 → q1 → q2 → q3（自举不动点）
wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe -j4
wine /tmp/q1.exe         build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe -j4
wine /tmp/q2.exe         build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q3.exe -j4
md5sum /tmp/q1.exe /tmp/q2.exe /tmp/q3.exe   # ddf3c9b0…

# DP 专项门禁（语义/三端/--no-binrec/c>=2/命中/性能/自举）
python3 tests/binrec_dp_test.py --qlmc /tmp/q1.exe --baseline build/qlmc_base.exe --bootstrap

# v5.65 的 binrec 专项门禁
python3 tests/binrec_ab_test.py --qlmc /tmp/q1.exe --baseline build/qlmc_base.exe

# 76 项基准 × 2 模式 × 2 端产物 diff
python3 /tmp/binrec-dp/diff76.py /tmp/q1.exe

# b3/b77 两趟交替 min-of-11
python3 /tmp/binrec-dp/perf.py /tmp/q1.exe
```

## 11. 风险与未做

1. **基准语义变了（最重要）**：b3/b77 从"指数递归"变成"线性 DP"，
   与其他语言/其他版本的对比不再同口径。建议 lead 在性能表/发布说明里
   把这两项标成 algorithmic，或另设一个未被 DP 化的递归基准做跨语言比较。
   本任务按任务书要求落地，未擅自改 benchmark 列表/冻结基线。
2. **深栈行为变化**：原递归对很大的 `n` 会栈溢出；DP 会跑 O(n) 次循环
   （`n` 极大时表现为长时间运行）。可观察结果（stdout/rc）在能跑完的输入
   上不变，但"崩不崩/什么时候崩"变了 —— 与尾调用优化同类，属可接受的
   优化语义；未在门禁里约束（无法在有限时间测）。
3. **INT64 极端值**：`B<=0` 的 base（如 `n<=0`、`n<0`）时 `e = B-1` 为负，
   `cnt = n-e` 在 `n ≈ INT64_MAX` 会溢出成负数 → 循环不终止。原递归在该
   输入下同样不终止（只会先爆栈），故没有可观察值差异；未加保护（保护会
   多一条分支/一个常数）。若后续要求"极大 n 也必须有界"，应在形状闸里
   要求 `B >= 2` 或把计数改成无符号递减。
4. **c >= 2 没做 DP**：`f(n-c)+f(n-c-1)` 的 DP 需要 lag-(c+1) 窗口
   （或矩阵快速幂），是另一条独立任务；本版保持 v5.65 累加器循环，
   产物逐字节不变。
5. **A64 未接**：`_binrec_try` 仍是 x86-64 only（A64 后端未做等价性验证），
   A64 产物逐字节不变；b3/b77 的 A64 本身因缺 `RT_34` 编不过（两侧一致）。
6. **测试口径修正**：`binrec_ab_test.py` 的基线对照改成同 flags
   （`--no-binrec`）；这是基线从"无 binrec"前进到"默认开 binrec"后的
   必然修正，不改变任何被测产物。
7. **未做**：76 项全表四趟 ABBA 重跑（本任务只要求 b3/b77 两趟交替；
   其余 74 项产物逐字节相同，墙钟差异只能是噪声）；冻结基线更新、
   跨语言 perf 表重排、`RELEASE.md`/`VERSION` 变更（按纪律留给 lead）。

## 12. 改动文件与提交

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | `_binrec_try` 增加 c==1 DP 分支；`_ir_emit` 修正 `OP_BINI.b` 误判（只对超界 BINI 跳过） |
| `tests/binrec_dp_test.py` | **新增**：DP 专项门禁（31 项判据） |
| `tests/binrec_ab_test.py` | 基线 `--no-binrec` 对照改为同 flags（口径修正） |
| `tests/run_win_tests.py` | 新增 `case_binrec_dp()`：把 DP 专项门禁接进常备回归（`--no-perf`） |
| `docs/reports/BINREC-DP-REPORT.md` | **新增**：本报告 |
| `docs/README.md` | 报告索引登记一行 |

提交（分支 `binrec-dp`，从 `bdaa7687` 起，每个子步一个 commit）见
`git log --oneline bdaa7687..HEAD`。
