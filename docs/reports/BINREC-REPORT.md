# docs/reports/BINREC-REPORT.md —— v5.65（task-16）二叉加法自递归（fib 形）累加器循环化

- 日期：2026-12-17（UTC）
- 工作树：`/root/Quelmara/wt-binrec`，分支 `binrec`，基线 master `250567f2`
- 任务：共享板 `task-16`
- 基线编译器：`/tmp/binrec/base/qlmc_base.exe`（= master `250567f2` 的
  `bootstrap/qlmc/qlmc.qma` 用主树 `build/qlmc.exe` 冷编），md5
  `c865425d882c05879828b14caf776456`，1,932,288 B
- 本版编译器：`/tmp/binrec/new/qlmc_c2.exe`（本分支源码用**基线编译器**冷编），
  md5 `66489c9fe35d3d08034fad9bbdb90947`，1,940,992 B
- 口径：x86-64 ELF 本机；计时用被测程序**进程内** `now_ns()`，min-of-5；
  C 侧 `gcc -O2`（`bench/speed/run.py` 同口径）
- 纪律：不改 `VERSION` / `RELEASE.md`；失败方向安全（识别不了就原路径）

## 0. 结论摘要

1. **落地位置**：`bootstrap/qlmc/qlmc.qma` 新增三个函数
   `_binrec_call_c` / `_binrec_shape` / `_binrec_try`（`_lower_fn` 里替换
   `_lower_block` 的那一处单点调用），以及 `--no-binrec`（`SW_TARGET` bit 30）。
   没有新增 IR pass、没有动寄存器分配 / 发射器：**只改 AST→IR 这一层**，
   所以自举不动点安全（产物只由源码决定）。
2. **形状（全部 AST 层可证）**：函数体恰为
   `if n < K { return n }`（或 `<=`）+ `return f(n-c) + f(n-c-1)`（c ≥ 1，
   两个操作数次序任意），单 int 形参、int 返回、无副作用。命中时整段函数体
   降成
   `acc = 0; while !(base) { acc += f(n-c); n -= c+1 }; return acc+n`。
   循环体内的 `f(n-c)` 仍走既有 `_lower_expr`（v5.60/v5.62 自递归内联照常生效）。
3. **性能**（`bench/speed/ab_compare.py` 四趟 ABBA，min-of-5，两侧各取两趟最小）：
   `b3_recursion` 指令 **35.39M → 31.47M（−11.1%）**、墙钟见 §5；
   `b77_rec_fib` 指令 **3.26M → 2.90M（−11.2%）**；墙钟（同一 ABBA 口径）
   b3 **5.335 → 4.771 ms（−10.6%）**、b77 0.475 → 0.455 ms（−4.2%）；
   `b10_ackermann` 产物与基线**逐字节相同**（0 变化）。**未达到任务书要求的「改善 ≥20%」**——如实记录，
   归因与后续见 §6（按 lead 定夺，本版不为此加 CSE，B 另立任务）。
4. **源码级调用数**：朴素 fib(30) **2,697,170 → 1,350,758**（含进程启动 ~4.6k
   次库调用；净函数调用 **2,692,537 → 1,346,269**，恰为一半，与任务背景一致）。
5. **产物同一性（关闭开关即零发射）**：`--no-binrec` 时 76 项基准 × {ELF, PE}
   **152/152 份产物与基线编译器逐字节相同**；327 份 `.qma` 夹具在
   `--no-binrec` 下 **265 份可编译产物 0 差异**（62 份本就编不过，是诊断/反例
   夹具，两侧一致 SKIP）。
6. **爆炸半径（默认开）**：76 项基准里只有 **b3_recursion / b77_rec_fib** 两项
   产物变化（其余 74 项 × 2 端 **148/148 逐字节相同**）；327 份夹具里只有 7 份
   产物变化，且这 7 份的 stdout + rc 与基线**逐字节相同**。
7. **三端**：`binrec_pos` / `binrec_neg` 的 ELF、PE(wine)、A64(qemu-aarch64)
   三份产物 stdout + rc 全同；A64 产物与基线**逐字节相同**（本版只接 x86-64）。
8. **自举**：`q1 == q2 == q3`（三方 md5 都是 `66489c9f…`）；
   用基线编译器编本分支源码 = 用本版编自己 = 再用自己编一次。
   冷编链 `stage-0 → s1 → s2 → s3` 同样收敛：`s2 == s3 == q1`。
9. **门禁**：`tests/binrec_ab_test.py` 5/5 PASS；`check_cases --strict`
   RATCHET PASS；`check_docs` PASS；`check_frame_slots` PASS；`qlmc_test` /
   `gate_all` 见 §9。

## 1. 形状判据（失败方向安全）

`_binrec_shape` 是**纯函数**，全部判据在 AST 层，一条不满足就返回 0、
**不发一条 IR / 不占一个 vreg / 不占一个帧槽**，调用方原样走 `_lower_block`：

| 判据 | 实现 | 为什么必须有 |
|---|---|---|
| 单 int 形参 / int 返回 | `f.np == 1 && f.ret_t == TY_INT && _param_type(...) == TY_INT` | 多形参 / 非 int 的递推语义不同 |
| 语句链恰两条 | 首语句 `S_IF`，其 `nx` 是 `S_RETURN` 且 `nx < 0` | 多语句可能带副作用 / 改形参 |
| `S_IF` 无 else、then 恰一条 `return n` | `nth.n < 0`、`nth.b.nx < 0`、`th.a` 是形参 `E_VAR` | 循环退出时 `f(param)=param` 依赖 base 恰返回 n |
| 条件 `n < K` 或 `n <= K`（形参在左、常数在右） | `P_LT / P_LE`，左 `E_VAR`=形参、右 `E_NUM` | 循环变量单调递减必须可证 |
| 返回表达式恰为两个自调用之和 | 顶层 `E_BIN(P_PLUS)`，两操作数各是 `E_CALL` 到**自己** | 三项或 `n+f(...)` 不是本递推 |
| 实参恰为 `n - c`（c ≥ 1 的字面量） | `_binrec_call_c`：`E_BIN(P_MINUS, E_VAR(形参), E_NUM)` | 非常数减数无法在 lowering 期定步长 |
| 两个减数相差恰 1 | `k1 + 1 == k2` 或 `k2 + 1 == k1` | 恒等式 `f(n)=f(n-c)+f(n-c-1)` 要求这一步 |
| x86-64 后端 | `_cur_arch() == ARCH_X64` | A64 后端未验证，保持逐字节不变 |
| 开关 | `_no_binrec() == 0` | `--no-binrec` 逐字节 A/B 判据 |

**正确性论证**（写进 `qlmc.qma` 注释与夹具注释的同一份）：

```
f(n) = f(n-c) + f(n-c-1) = f(n-c) + f(n-(c+1))
f(n-(c+1)) 仍是同一条递推（把 n 换成 n-(c+1) 形状不变）
⇒ 循环不变量 f(n_orig) = acc + f(n_cur)
   while !base(n_cur): acc += f(n_cur - c); n_cur -= c + 1
   退出时 base(n_cur) 成立，而 base 分支恰 return n ⇒ f(n_cur) = n_cur
⇒ return acc + n_cur
```

- **终止性**：每轮 `n_cur -= c+1`（c ≥ 1 ⇒ 至少 −2），且条件只接 `<` / `<=`，
  有限步必达 base；递归调用 `f(n-c)` 的实参严格小于 `n`，子调用终止。
- **溢出**：int64 加法是模 2^64 的交换/结合运算，`acc` 累加与原来的
  `f(n-c)+f(n-c-1)` 同余；`n -= c+1` 只在 n 上做，不参与取模假设。
- **纯度**：形状已排除一切语句（无赋值 / 调用外的副作用 / 无全局 —— 本语言
  没有模块级可变变量），所以"把第二个子调用折叠成下一轮迭代"不改变可观察行为。
- **求值次数**：原式每个 n 调 `f` 两次；循环化后核心递推链上的
  `f(n-(c+1))` **不再调用**（改为下一轮），这正是调用数减半的来源。

## 2. lowering 机制

`_binrec_try` 在 `_lower_fn` 的同一个位置替换 `_lower_block(fc, f.body, ep)`：

```
acc = 0
Ltop:  _lower_cond(fc, cond, Lbody, 1)     // base 成立则落下去 return
       rv = acc + n
       RET rv
Lbody: cv = _lower_expr(fc, calln)         // f(n-c)：仍走既有内联路径
       acc = acc + cv
       n   = n - (c+1)
       JMP Ltop
```

`b3_recursion` 的 `fib` 前后对照（`qlmc irdump`）：

| 项 | 基线 | 本版 |
|---|---:|---:|
| IR 条数 | 128 | **73** |
| vreg 数 | 65 | **37** |
| 帧 | 96 B | **48 B** |
| ELF 产物 | 7,100 B | **6,828 B** |
| 源码级调用数 | 2,692,537 | **1,346,269** |

帧反而**变小**了：基线根层要展开 2 个自调用点（7 份体），本版循环体只有
1 个自调用点（3 份体 + 4 个叶子 CALL）——循环化把"第二个子问题"从
**代码复制**换成了**循环迭代**。

## 3. 夹具（正 / 负向）与判据

### 3.1 `tests/binrec_pos.qma`（7 个必须命中的形状）

| 函数 | 形状 | 边界 |
|---|---|---|
| `fib` | `if n<2{return n}` + `f(n-1)+f(n-2)` | 0/1/2/3/5/10/20/25/**30** |
| `fib_le` | base 用 `<=` | 0/1/2/10/20 |
| `fib_swapped` | 两个自调用点交换次序 `f(n-2)+f(n-1)` | 0/1/2/10/20 |
| `c2` | `f(n-2)+f(n-3)`（c=2，负数落基） | 0..7/10/15 |
| `c3` | `f(n-3)+f(n-4)`（c=3 且 base `<=2`） | 0..6/9/12 |
| `k0` | base `n <= 0`（K=0，负 n 落基） | 0..5/9 |
| `k7` | base `n < 7`（K=7，base 返回 n 但 n 非 0/1） | 0/6/7/8/9/12/15 |

判据：`assert` 钉死手算值（如 `fib(30)==832040`、`c2(2)==-1`、`k7(7)==11`）
+ stage-0 vs qlmc 的 stdout/rc 逐字节差分 + `irdump` 逐函数确认**确实变了**。

### 3.2 `tests/binrec_neg.qma`（15 类必须被拒的形态）

`neg3`（三路自递归）、`neg_extra`（多一条 assert 语句）、`neg_base0`
（base 返回 0）、`neg_cond_rev`（`2 > n`）、`neg_cond_ge`（`n >= 2` + then
是递归）、`neg_varoff`（减数是 `one()` 返回值，非常数）、`neg_nonadj`
（`f(n-1)+f(n-3)` 减数差 2）、`neg_plus_n`（`n + f + f`）、
`neg_two_params`（两形参）、`neg_f64`（f64 形参/返回）、`neg_tail`
（`return n + f(n-1)`，归 `_tail_self`）、`neg_mr`（多条 return）、
`neg_then2`（then 块两条语句）、`neg_callee`（两个自调用的是别的函数）、
`neg_nested`（`f(n-1-1)`，右侧不是直接减法）。外加 `helper`（三项相加，
也不是形状）。

判据：默认产物必须与 `--no-binrec` **逐字节相同**、与基线编译器逐字节相同，
且 16 个函数的 `irdump` 一字未改；stdout/rc 与 stage-0 逐字节相同。

### 3.3 专项门禁 `tests/binrec_ab_test.py`（5/5 PASS）

```
python3 tests/binrec_ab_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
  → PASS binrec_pos / PASS binrec_neg
  → 基准抽检：b3_recursion 变、b77_rec_fib 变、b10_ackermann 不变
  → 结论：5 PASS / 0 FAIL
```

它一次覆盖：语义差分、PE 三端、A64 逐字节 + qemu 实跑、`--no-binrec` 逐字节、
正向/反向 irdump 逐函数形状信号、3 项基准抽检。已接入
`tests/run_win_tests.py`（`case_binrec_ab`，gate_all 的 feat 层会跑到）。

## 4. 产物同一性与爆炸半径（实测，可复跑）

| 扫描 | 覆盖 | 结果 |
|---|---|---|
| `--no-binrec`：76 项基准 × {ELF, PE} | 152 份产物 | **152/152 与基线逐字节相同** |
| 默认开：76 项基准 × {ELF, PE} | 152 份产物 | 只有 b3/b77 的 4 份变化；**148/148 其余逐字节相同** |
| `--no-binrec`：327 份 `.qma` 夹具 | 265 份可编译 | **0 差异**（62 份双侧都编不过：诊断/反例夹具） |
| 默认开：327 份 `.qma` 夹具 | 265 份可编译 | 7 份产物变化，**7 份 stdout+rc 与基线全同** |
| 默认开：夹具 A64 产物 | `binrec_pos` / `binrec_neg` | 与基线逐字节相同 |

默认开会变的 7 份夹具：`binrec_pos`（本任务新夹具）+ 6 份本来就含 fib 形函数
的既有夹具（`call_codegen2` / `call_overhead` / `rec_inline` /
`s_temp_end_rebuild` / `selftest` / `t13_spawn`）——语义差分逐份复跑，全部一致。

复跑命令（把编译器路径换成你的两份构建）：

```bash
# 1) 76 项基准 × 两端 的产物同一性（0 差异才是 PASS）
python3 tests/binrec_ab_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
# 2) 全语料扫（上面的表是这样得到的；脚本在 /tmp，逻辑=逐份编译+md5）
#    for f in bench/speed/quelmara/*.qma tests/*.qma; do
#      qlmc build "$f" --target elf ... -o /tmp/a; \
#      qlmc build "$f" --target elf --no-binrec ... -o /tmp/b; \
#      qlmc_base build "$f" ... -o /tmp/c; cmp ...
```

## 5. 性能

### 5.1 指令数与调用数（perf，整进程，含启动）

| 项 | 基线 | 本版 | 变化 |
|---|---:|---:|---:|
| b3_recursion `instructions` | 35,390,825 | **31,465,804** | **−11.1%** |
| b3_recursion `br_inst_retired.near_call` | 901,444 | 747,129 | −17.1% |
| b3_recursion 源码级 f 调用数（`--no-inline` 两侧实测） | 2,697,170 | **1,350,758** | **−49.9%** |
| b77_rec_fib `instructions` | 3,261,521 | **2,896,824** | **−11.2%** |
| b77_rec_fib `near_call` | 82,961 | 68,827 | −17.0% |
| b10_ackermann | 产物逐字节相同 | 产物逐字节相同 | 0（不适用） |

C 参照（同源码 `gcc -O2`）：b3 `instructions` 23,282,659 / `near_call` 143,905；
b77 2,858,288 / 29,073。gcc 的调用数比我们低一个量级，是因为它对**纯递归
函数做了多级内联 + 相同纯调用 CSE**（`fib` 里只剩 1 个递归 call 点），
本版按任务书要求走 `_lower_expr`，没有这一步（§6）。

### 5.2 两趟交替 A/B（`bench/speed/ab_compare.py`，四趟 ABBA，min-of-5）

口径：`base1 → new1 → new2 → base2` 四趟，每趟 76 项 × min-of-5；两侧各取
两趟最小；产物 sha256 逐项核对；初测 ≥1.03 的 12 项自动交替复测。
**门禁结果：PASS（无基准比基线慢 ≥5%）**；有效 76/76，产物逐字节相同 74/76
（只有 b3/b77 不同）。

关键三项（`ab.md` 原始表，`复测` = 自动复测后的合并值）：

| 基准 | 基线 (ms) | 本版 (ms) | 本版/基线 | 差 | 产物 |
|---|---:|---:|---:|---:|---|
| `b3_recursion` | 5.335 | 4.771 | 0.894 | **−10.6%** | 异 |
| `b77_rec_fib` | 0.475 | 0.455 | 0.958 | **−4.2%** | 异 |
| `b10_ackermann`（复测） | 0.001 | 0.001 | 0.987 | −1.3% | **同** |

- b77 的指令数是 −11.2%，但墙钟只有 −4.2%：它是 0.5 ms 级负载，
  且循环形态的分支/IPC 与 `b3` 不同（`b3` 是 5 ms 级，墙钟与指令同步）。
  两种口径都如实列在这里，不挑好看的写。
- 全表 74 项**产物逐字节相同**，机器码一字未改，因此墙钟差异只能是共享机
  噪声：这 74 项的"本版/基线"中位数 **0.9965（−0.35%）**，复测后最大
  **+3.0%**（`b44_stack_sim`，产物也逐字节相同，纯噪声）。
  **代码生成层面的真实回归为零**（没有一项的产物变了却变慢）。

### 5.3 试过但没采用的加深内联（归因证据）

循环体里 `f(n-c)` 的内联深度（`IL_REC_DEPTH` 临时放宽后的实测）：

| 循环体内联深度 | b3 指令数 | b3 IR | 帧 | 结论 |
|---|---:|---:|---:|---|
| 2（本版，= 既有策略） | 31,465,804 | 73 | 48 B | **采用**（代码最小） |
| 3 | 31,415,738 | 145 | 112 B | 只再快 0.16%，代码翻倍 |
| 4（预算放到 15 份体） | 30,647,116 | 289 | 240 B | 再快 2.6%，代码/帧继续翻倍 |

三层与二层几乎同速的原因：内联展开把**重复子调用**（`f(n-3)` 在不同副本里
各算一次）重新引进来，而每多一层，叶子 CALL 数与溢出都跟着涨——收益递减。
按 lead 定夺，本版保留"不动 `_lower_expr`、不加深度"的窄口径实现，加深内联
与 CSE 留给后续任务 B。

## 6. 为什么没到「≥20%」——归因（如实记录）

任务书的目标是 b3/b77 相对 v5.64.1 基线改善 ≥20%。**实测只到 −11%**，
拆开看是两件事：

1. **调用数确实减半**（2.69M → 1.35M，§5.1 实测），这部分是实打实的。
2. **但默认配置下"每次硬件 CALL 摊到的活"反而变少**：基线每个 `fib` 函数体
   里 2 个自调用点各内联 2 层（7 份体 / 8 个叶子 CALL），本版循环体只有
   1 个自调用点（3 份体 / 4 个叶子 CALL），也就是每次硬件 CALL 覆盖的
   工作从 7 份体降到 3 份体；循环本身又给每个"节点"加了
   `cmp/jcc + add acc + sub n + jmp` 4 条控制指令。
   净效果：源码级节点 −49.9%、每节点指令数 +12%（13.1 → 17.2 量级），
   合计 −11%。
3. **gcc 的 23.28M 不是我这种变换能到的**：它对纯递归函数做了多级递归内联
   （`fib` 里只剩 **1 个** 递归 call 点、265 条指令）并对相同纯调用做 CSE，
   每次 CALL 覆盖 18+ 个源节点。要追上它需要"多级内联 + 纯调用 CSE"，
   不是本任务书的"窄口径 accumulator loop"。

**后续（lead 已定：B 另立任务，不阻塞 v5.64.1 发布）**：
- B1：`_binrec_try` 循环体内**窄 CSE/记忆化**（形状闸已保证 f 是单形参纯函数，
  同一展开里的 `f(n-k)` 只该算一次），预计能把 b3/b77 从 −11% 推到 −20% 以上；
- B2：多级递归内联 + 累加器（gcc 的形态），代码量/帧压力大，单独评估；
- 两者都必须落在同一个 `--no-binrec` 开关下，并保持"非命中形状逐字节相同"。

## 7. 自举不动点

```
q1 = build/qlmc_base.exe 编 bootstrap/qlmc/qlmc.qma  -> 66489c9f…
q2 = q1 编同一份源码                                  -> 66489c9f…
q3 = q2 编同一份源码                                  -> 66489c9f…
```

stage-0 冷编链（另一种引导路径，与官方链互证）：

| 产物 | 构建者 | md5 | 大小 |
|---|---|---|---:|
| `s1.exe` | stage-0（Python，768,946 ms） | `0996591785acc83b71dcfeba9da003ae` | 13,151,744 B |
| `s2.exe` | `s1` | **`66489c9fe35d3d08034fad9bbdb90947`** | 1,940,992 B |
| `s3.exe` | `s2` | **`66489c9fe35d3d08034fad9bbdb90947`** | 1,940,992 B |

- `s2 == s3`（`cmp` 相同）→ 冷编链不动点成立；
- `s2 == q1` → **两条独立的引导路径（官方基线编译器 / stage-0）收敛到同一个
  编译器二进制**，这正是"编译器的产物只由源码决定"的实测证据。

- `q1 == q2 == q3`，md5 `66489c9fe35d3d08034fad9bbdb90947`，1,940,992 B。
- 自编耗时（`-j4`）：基线编译器 4.98–5.13 s，本版 4.99–5.16 s（无回退）。
- 自举链**没有**新增时间维度：binrec 只看源码 AST，产物只由源码决定
  （不是"编译器的历史"决定），所以不动点成立。
- 附：本分支源码自身不含命中形状（否则 q1→q2 会因编译器变强而改变产物）；
  q2 == q3 就是这条性质的实测判据。

## 8. 三端

| 端 | `binrec_pos` | `binrec_neg` |
|---|---|---|
| ELF（本机 exec） | PASS，stdout+rc 与 stage-0 同 | PASS |
| PE（wine） | PASS，stdout+rc 与 ELF 同 | PASS |
| A64（qemu-aarch64） | PASS，stdout+rc 与 ELF 同；产物与基线逐字节相同 | PASS |

A64 产物逐字节相同是设计使然：`_binrec_try` 第一行 `_cur_arch() != ARCH_X64`
就返回 0（A64 后端未验证），所以对 A64 是**零改动**。

## 9. 门禁

| 门禁 | 结果 |
|---|---|
| `tests/binrec_ab_test.py`（专项，5 项） | **5 PASS / 0 FAIL** |
| `tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**（108/108） |
| `tools/dev/check_docs.py` | PASS |
| `tools/dev/check_frame_slots.py` | PASS（`lex` 74 槽、`parse` 346 槽） |
| `tools/dev/check_bad.py` | PASS（110 个负向用例两侧按预期编不过） |
| `tools/dev/check_names.py` | PASS |
| `tools/dev/check_op_names.py` | PASS（99 项，编号 0..98） |
| `tools/dev/check_origin.py` | PASS |
| `tools/dev/check_static_words.py` | PASS（`SW_*` 槽位无别名/无越界；bit 30 属 `SW_TARGET` 的合法空位） |
| `tools/dev/check_builtin_arity.py` | PASS |
| `tools/dev/check_std_import.py` | PASS（78 个 std 模块） |
| `tests/qlmc_test.py`（含新登记 `binrec_pos` / `binrec_neg`） | **845 项 PASS / 0 项 FAIL** |
| `tools/dev/gate_all.py`（分支侧 24 项，`--no-perf`） | 见 §9.1 |

说明（如实记录）：本任务验证曾中途暂停一次 —— v5.64.1 发布门禁在同一台机器
上跑全量 `gate_all`（load 4.7），lead 要求暂停重负载以免互相拖慢；恢复后
补跑了 `qlmc_test` 全量、`gate_all` 分支侧与 stage-0 冷编链的 s2→s3。

### 9.1 `gate_all`（分支侧，24 项；perf 层 opt-in 未跑）

- 运行：`python3 tools/dev/gate_all.py --compiler build/qlmc.exe
  --workdir /tmp/binrec/gate --json-out /tmp/binrec/gate/summary.json`
  （24m36.9s）
- 首轮：**22 PASS / 2 FAIL**，两项都不是功能回归，且都已收口：
  1. `bad`（`tools/dev/check_bad.py`，默认 `--jobs 8` 并行跑 wine）：5 条
     `NEGATIVE_BOTH_SIDES` 报"登记失效"，qlmc 侧实际输出是
     `qlmc: 打不开 Quelmara.toml（文件存在但读取失败）` —— 这是**共享机上
     并发 wine 的 IO 瞬态**（当轮 release 门禁在跑多路 wine）。单跑复判：
     `check_bad.py --jobs 1` **PASS 110/110**；随后 `--jobs 8` 连跑三次
     **全 PASS**（基线编译器在同一时刻 `--jobs 8` 也 PASS，不构成差异）。
  2. `ledger`（`backlog_gen.py --check`）：本任务新增 2 条 `CASES` 与 2 份
     夹具，`docs/BACKLOG.md` 的枚举（CASES 223→225、合计 325→327）与
     `run_win_tests.py` 的行号引用需要重生成 —— 运行
     `python3 tools/dev/backlog_gen.py --write` 后 `--only ledger` **PASS**，
     重生成产物随本任务一起提交（与 master 的 "chore(backlog): 合并后
     重生成" 同一手法）。
- 两项收口后的**定向复跑**（`gate_all --only bad` / `--only ledger`）：
  **2/2 PASS**（bad 4.94s、ledger 7.02s）；即分支侧 24 项最终全 PASS。
- 其余 22 项一轮全 PASS，含 `qlmc_test`（845/0，5m38.8s）、`bootstrap`
  （自举 q1==q2）、`elf_diff`（16m44.3s）、`gfx_test`、feat 层 6 项。
- 性能层（76 项 vs C 冻结基线）以 §5.2 的四趟 ABBA 代替：同一台机器、
  同一冻结基线口径的判据更直接。

## 10. 复跑命令

```bash
# 编译器（基线 / 本版）
wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/base.exe -j4
wine /tmp/base.exe       build bootstrap/qlmc/qlmc.qma --target win -o /tmp/new.exe  -j4

# 专项门禁（语义 / 三端 / --no-binrec 逐字节 / 形状信号 / 基准抽检）
python3 tests/binrec_ab_test.py --qlmc /tmp/new.exe --baseline /tmp/base.exe

# 四趟 ABBA 全表 A/B
python3 bench/speed/ab_compare.py --base /tmp/base.exe --new /tmp/new.exe \
    --reps 5 --workdir /tmp/binrec/ab --json-out /tmp/binrec/ab.json

# 指令数 / 调用数
perf stat -e instructions,br_inst_retired.near_call /tmp/b3_recursion.elf

# 自举不动点
wine /tmp/base.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe -j4
wine /tmp/q1.exe   build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe -j4
wine /tmp/q2.exe   build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q3.exe -j4
md5sum /tmp/q1.exe /tmp/q2.exe /tmp/q3.exe   # 三者相同
```

## 11. 遗留与风险

- **未达 20% 目标**（§6），后续任务 B 承接；本版按 lead 定夺先交付 A。
- 形状闸是**故意窄**的：`n - c - 1` 写成 `n - 1 - c`、或减数来自常量名，
  都不命中（走原路径、产物逐字节不变）。放宽收益未知，不建议在 B 之前动。
- 只接 x86-64：A64/PE(ARM) 侧保持零改动；若后续要接 A64，需要单独跑三端
  且重新评估 A64 的调用约定/帧。
- `--no-binrec` 是编译期开关（`SW_TARGET` bit 30），不进产物；与
  `--no-inline` / `--no-rec-inline` 正交。
