# LICM-PRINT-CLOBBER-REPORT —— LICM 外提值跨 print 未溢出（P0 静默错值，x86-64 ELF/PE 双后端）

- 任务：task-101（goal-418dd742「所有 bug / 漏洞 / 缺陷全部修复」）。
- 分支 / worktree：`printclob`，基于 master `158e1987`，工作树
  `/root/Quelmara/wt-printclob`。
- 被测旧编译器（master 官方构建）：`build/qlmc_old.exe`，md5
  `f678bbb47ccef017a59a39280a478529`（1,784,320 B）。
- 修复后编译器（官方冷编链 s2；s3 与 s2 逐字节相同）：
  md5 `b8d4c47b83bcacaf3c4006cc7a39f7cf`（1,784,320 B）。
- 本机：Linux x86-64，24 核 / 9 GiB，wine 跑 PE、qemu-aarch64 `qemu-aarch64`
  跑 A64；实测日期 2026-12-15。
- 不变量：`VERSION` 仍为 `5.60.1`（本任务不改版本号）。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 缺陷 | **静默错值**：`_opt_licm` 把循环体内单次使用的不变量算术外提到循环头之前，外提值住在临时寄存器 R8-R11；循环体内的 `OP_PRINT` 调运行库（`__print_i64` → `__i64_fmt`）改写 R8-R11，而 `_alloc` 的 `cp[]` 屏障清单、`_licm_has_call`、`_load_hoist_one` 的 callish 清单都不含 `OP_PRINT`/`OP_SYSCALL` → 外提值不溢出到帧槽 → **第二轮起读到垃圾**。rc=0、无诊断、无崩溃。 |
| 影响范围 | ELF 与 PE **双后端**（同一份 `_alloc`）；A64 的 print 运行库恰好不碰 x9-x12，所以修前 A64 是正确的（缺陷是 x86-64 分配器清单缺口，不是 A64 独有形状） |
| 最小复现 | `licm1.qma`（见 §1）：stage-0 native `22 22 22 66`；qlmc 修前 **ELF `22 1 1 24`**、**PE `22 33 33 88`** |
| 修法 | 三处调用族清单同步补 `OP_PRINT`/`OP_SYSCALL`（`_alloc` 的 `cp[]` 根修 + `_licm_has_call` + `_load_hoist_one`），失败方向安全 |
| 回归夹具 | `tests/licm_print_clobber.qma`（9 组形状，全 assert 钉值；注册 `CASES`，PE+ELF 双格；另加 156 字节硬编码 stdout 判据） |
| 产物爆炸半径 | 76/76 基准 ELF 产物变化（每个 +22~44 B，**已逐条统计**，见 §7）；425 个 x86 夹具 ELF：36 同 / 308 变（306 个含字面 print + 2 个 test 块合成 main 打印）/ 81 两侧同拒 / 0 rc 分叉；425 个 A64 夹具：27 同 / 219 变（217 + 2 个 test 块）/ 179 两侧同拒 / 0 rc 分叉 |
| 性能 | 两趟 × min-of-5、old/new/C 逐 rep 交替：**new/old 几何平均 1.0003**；Q/C 几何平均 old 1.0763 → new 1.0767；无 >3% 真回退（4 个粗测 >3% 项逐条复核后均 <3%，见 §8） |
| 门禁 | 自举不动点 s2=s3；`qlmc_test` 770/0；`elf_diff` 304/0/4 SKIP；`check_bad` 107；`check_cases` RATCHET PASS（103≤108）；文本/帧槽/台账全 PASS；feat 6/6；A64 执行级 DIFF=0 |
| 状态 | **已修**（三处清单 + 夹具 + 文档；未改 VERSION） |

## 1. 症状与最小复现

`licm1.qma`：

```quelmara
fn f(n: int, k: int) -> int {
    let mut i = 0
    let mut s = 0
    while i < n {
        let t = k * 3 + 1
        print(t)
        s = s + t
        i = i + 1
    }
    return s
}
fn main() { print(f(3, 7)) }
```

| 编译器 / 后端 | stdout | rc |
|---|---|---|
| stage-0 native（参考实现） | `22 22 22 66` | 0 |
| qlmc 修前 ELF（md5 `f678bbb4`） | **`22 1 1 24`** | 0 |
| qlmc 修前 PE（同上） | **`22 33 33 88`** | 0 |
| qlmc 修前 A64（qemu） | `22 22 22 66` | 0 |
| qlmc 修后 ELF / PE / A64 | `22 22 22 66` | 0 |

- 旧 qlmc 编新夹具 `tests/licm_print_clobber.qma`：ELF / PE 均在 `assert failed:
  licm_min` 处 rc=1（ELF 实测 `A / 22 / 1 / 1`）；新编译器 PE/ELF/A64 全部
  rc=0 且 stdout 与 stage-0 逐字节相同（156 B）。
- 同类形状（旧 qlmc 实测；正确值见括号）：
  - 只被 print 使用：`21 0 0`（应为 `21 21 21`，ELF）/ `21 32 32`（PE）；
  - print(str)+print(int)+print(bool)：`v 22 true / v 1 true / v 1 true`（应为三组 `v 22 true`）；
  - if/else 两侧 print：`22 1 1 1`（应为 `22 22 22 22`）；
  - 嵌套循环：`22 22 1 1`（应为四个 `22`）；
  - 连续两个 print：`22 22 1 1`（应为四个 `22`）；
  - 外提值参与相等比较：`eq 0 ne 1 ne 2 ne 3`（应为 `eq 0 eq 1 eq 2 eq 3`）；
  - 对照（不变量先落命名局部）：修前也正确（变量住 callee-saved，不进临时池）。

## 2. IR 证据（`qlmc irdump`）

修前（旧编译器）`f` 的 IR（节选，行号为 irdump 序号）：

```text
  6  BINI  dst=13(r8)  a=2  b=5  imm=3    ; k*3 —— 被 _opt_licm 外提到循环头之前
  7  JMP   dst=0( - )  a=0  b=0  imm=4
  9  LAB   ...                            ; 循环头
 14  BINI  dst=7(r15) a=13 b=3  imm=1     ; t = k*3 + 1（每轮读 r8）
 15  PRINT dst=0( - ) a=7   b=0  imm=0    ; __print_i64 → __i64_fmt 改写 R8-R11
 16  ADD   dst=5(r14) a=5   b=7  imm=0
```

`dst=13` 的活跃区间从循环头之前覆盖到第 14 条（每轮），第 15 条 `PRINT`
把 R8 改写成运行库的临时值；第二轮第 14 条读到的 `r8` 已不是 `k*3`。

修后同一函数（`_licm_has_call` 把含 PRINT 的循环一票否决，`k*3` 不再外提）：

```text
 12  BINI  dst=9(r8)  a=2  b=5  imm=3     ; k*3 留在循环体内
 13  BINI  dst=7(r15) a=9  b=3  imm=1     ; t = k*3 + 1
 14  PRINT dst=0( - ) a=7   b=0  imm=0
```

`_alloc` 的 `cp[]` 同时把 PRINT 当屏障：即使将来有别的 pass 生成"跨 print
存活"的临时值（CSE 已在 task-91 侧收口、load-hoist 本次同步补上），也会溢出
到帧槽/非易失寄存器，不再留在 R8-R11。

## 3. 根因

三处"调用族"清单都只收真发 `call` 的 opcode：

```
CALL CALLRT CALLIAT CALLR CALLV ARG STKARG COPY MEMCPYN MEMMOVEN ZERON RETAGG
```

漏了：

- `OP_PRINT`：发射期 `_to_reg(...)` 后 `call RT_PINT / RT_PSTR / RT_PBOOL`
  （f64 走 `RT_F64FMT`），被调方按调用约定可改写 R8-R11（临时值池）。ELF 的
  `__print_i64` 链在 `__i64_fmt` 里直接使用 R8/R9/R10/R11（task-91 的
  `docs/reports/CSE-CALL-BARRIER-REPORT.md` §2 有反汇编证据）。
- `OP_SYSCALL`：`syscall` 指令本身破坏 RCX/R11（R11 在临时池里）。x86 发射器
  当前对 `OP_SYSCALL` 有 push/pop 保护 R8-R11（`_emit_syscall`），所以它目前
  不是可复现入口；把它与 PRINT 一起补进屏障是"与 A64 口径统一 + 防御"，
  失败方向只多溢出。
- 受影响的三处清单：
  1. **`_alloc` 的 `cp[]` 跨调用前缀和** —— 判断临时值区间 "(st,en] 是否跨
     调用"，`crosses==0` 才允许用 R8-R11。这是**根修**：跨 print 的临时值
     必须溢出。
  2. **`_licm_has_call`** —— 循环体内有任何调用族就拒绝 LICM 外提。修前它
     漏了 PRINT，于是 `k*3` 被提出来整段占用 R8。
  3. **`_load_hoist_one` 的 callish 扫描** —— 装载外提同样不得跨 print。

task-91 当时只修了 CSE 侧（`_opt_cse` 把 PRINT/SYSCALL 当表屏障），并在
`docs/reports/CSE-CALL-BARRIER-REPORT.md` §3.1/§7 明确把 `_alloc` cp[] 的 PRINT/SYSCALL
缺口登记为"潜在缺陷、留给后续版本"；本节即补上该缺口。两者同属"坑表 #20"
（调用族清单漏项），但入口不同：task-91 是**求值复用**跨 print，本次是
**LICM 外提**跨 print。

## 4. 修法

`bootstrap/qlmc/qlmc.qma` 三处条件行同步补 `OP_PRINT` / `OP_SYSCALL`：

1. `_alloc` 的 `cp[]` 构造：
   `... || ins.op == OP_COPY || ins.op == OP_RETAGG || ins.op == OP_PRINT || ins.op == OP_SYSCALL`
2. `_licm_has_call`：
   `... || x.op == OP_RETAGG || x.op == OP_PRINT || x.op == OP_SYSCALL`
3. `_load_hoist_one` 的 callish：
   `... || x.op == OP_RETAGG || x.op == OP_PRINT || x.op == OP_SYSCALL`

每个入口加了一行注释说明"PRINT 发 `__print_i64` 调用、SYSCALL 破坏 R11，
二者都算跨调用屏障"。不做 per-bench 特判、不新增 opcode、不改帧槽上限、
不改 VERSION。

**失败方向**：这些清单只用于"保守地禁止优化/强制溢出"。不在清单里的指令流
只可能多溢出、不会少溢出；不会出现"本该溢出却没溢出"的方向。PRINT 的
`print(f64)` 走 `RT_F64FMT` 同样是调用，也被全覆盖。

**取舍（与最小方案）**：只补 `_licm_has_call` + `_load_hoist_one` 也能修
最小复现（不做外提就没有跨 print 的临时值），但 `_alloc` cp[] 的缺口会留给
其它 pass/未来的形状。先按根修实现并实测性能：new/old 几何平均 1.0003、无
真回退（§8），因此**保留 cp[] 根修**，不退回"仅补 LICM/hoist 清单"的最小方案。
代价是产物字节 churn（§7）：所有含 print 的函数里，print 操作数临时值多一次
溢出/重载（每函数 +22~44 B）——这些都在计时区间之外，性能无可测影响。

## 5. 回归夹具与判据

`tests/licm_print_clobber.qma`（新增，注册进 `tests/qlmc_test.py` 的 `CASES`，
因此自动进入 `elf_diff.py` 的 ELF 差分）：

| 函数 | 形状 | 期望返回值 |
|---|---|---|
| `licm_min` | 最小复现（外提 `k*3`，跨 print + 累加） | 66 |
| `hoist_print_only` | 不变量只被 print 使用 | 4（循环次数） |
| `hoist_three_prints` | 循环内 print(str) / print(int) / print(bool) 三种运行库 | 66 |
| `hoist_ifelse` | 循环内 if/else 两侧各一次 print | 88 |
| `hoist_nested` | 嵌套循环（内层 print，外层不变量） | 44 |
| `hoist_zero` | 0 次循环（预头算不变量、体内不执行） | 0 |
| `hoist_double_print` | 连续两个 print 同一轮 | 44 |
| `hoist_cmp` | 外提值参与相等比较，另有 int print 制造 clobber | 4 |
| `named_control` | 对照：不变量先落命名局部 | 66 |

- 每个函数返回值都用 `assert` 钉绝对值，不依赖"两个编译器一起错"。
- `tests/qlmc_test.py` 另加专项：用**硬编码 156 字节期望 stdout** 对
  PE 与 ELF 两格逐字节比对（print 的每个字面量都在判据里），修前 ELF
  `22 1 1 24`、PE `22 33 33 88` 会立即翻红。
- 旧编译器编该夹具 rc=1（`assert failed: licm_min`）；新编译器 PE/ELF/A64
  均 rc=0 且与 stage-0 逐字节相同。

## 6. 自举链（stage-0 → s1 → s2 → s3）

| 阶段 | 产物 | 大小 | md5 |
|---|---|---:|---|
| s1（stage-0 编修后源码） | `/tmp/pc/chain/s1.exe` | 11,828,736 B | `a224821cecdd7d858eae3631b13abd9a` |
| s2（s1 编修后源码） | `/tmp/pc/chain/s2.exe` | 1,784,320 B | `b8d4c47b83bcacaf3c4006cc7a39f7cf` |
| s3（s2 编修后源码） | `/tmp/pc/chain/s3.exe` | 1,784,320 B | `b8d4c47b83bcacaf3c4006cc7a39f7cf` |

判据：`cmp s2 s3` → 逐字节相同，**不动点成立**；`build/qlmc.exe` 安装为 s2。
s1 ≠ s2 属预期（stage-0 与 qlmc 的发射/优化不同，与本缺陷无关）。

另外两条对照：
- `gate_all --only bootstrap`（q1 = 本编译器编自己，q2 = q1 再编自己）：
  `q1 == q2` PASS（18.21 s）。
- 用**旧编译器**直接编修后源码得到 `bd8a9199d9d58c916ee81d2d7e0564aa`
  （与 s2 不同）：旧/新编译器本身不同，同一份源码的代码生成可以不同，属预期；
  该产物的最小复现实测正确（`22 22 22 66`）。官方判据仍是 s2 == s3。

## 7. 产物爆炸半径（旧 `f678bbb4` vs 新 `b8d4c47b`）

### 7.1 76 个基准 ELF 产物

| 统计 | 值 |
|---|---|
| 总数 | 76 |
| 逐字节相同 | 0 |
| 变化 | **76**（全部含 `print`） |
| 大小变化 | +22 B ×54、+33 B ×19、+30 B ×2、+44 B ×1；均值 +25.25 B；合计 505,307 → 507,226 B（+1,919 B） |

变化原因（可解释，不是热路径）：基准在计时区间之后 `print(结果)`，print 的
操作数是一个临时值（如 b56 的 `print(t1 - t0)`）；`cp[]` 现在把这个 PRINT
算作屏障，该临时值改为"先落帧槽、print 前重载"，于是每个含 print 的函数
+22~44 B。计时区间内的 IR/机器码不变（基准源码在 T0/T1 之间没有 print），
性能门禁实测也证明无回退（§8）。逐条列表见附录 A。

### 7.2 425 个夹具：x86-64 ELF

| 分类 | 数量 |
|---|---:|
| 逐字节相同 | 36 |
| 变化 | **308** |
| 两侧都编不过（平台/能力边界） | 81 |
| rc 分叉 | 0 |

308 个变化项中 **306** 个源码含 `print(`；另外 2 个
`tests/selftest.qma`、`tests/t119_doc.qma` 不含字面 `print(`，但它们含
`test "..." { ... }` 块，编译器合成的 `main` 会 `PRINT` 测试结果（`irdump`
可见 `main` 里 3 条 PRINT），因此同样属于"含 print"。**没有**任何不含
print/syscall 的夹具变化。逐条列表见附录 B。

### 7.3 425 个夹具：A64（`--target arm64`）

| 分类 | 数量 |
|---|---:|
| 逐字节相同 | 27 |
| 变化 | **219** |
| 两侧都编不过（A64 能力边界） | 179 |
| rc 分叉 | 0 |

A64 有产物的夹具共 246 个（27+219，≥100），变化 219 个中 217 个源码含
`print(`，另 2 个是 `test` 块合成 main 的那种（同上）。逐条列表见附录 C。

> A64 修前不受该缺陷影响（`__print_i64` 只用 x0-x8，不碰 x9-x12 临时池），
> 但修复后 `cp[]` 把 PRINT 当屏障，含 print 的 A64 函数也会多溢出/使用非易失
> 寄存器，所以产物变化是**预期的保守代价**；执行级扫描证明行为未变（§9）。

### 7.4 为什么接受"76/76 基准产物变化"

task-91 的 CSE 侧收口之所以选"只在 CSE 清表"，就是因为给 cp[] 补 PRINT 会让
**全部**基准产物变化（见 `docs/reports/CSE-CALL-BARRIER-REPORT.md` §3.1）。本任务要求
**根修**（cp[] 补全），并给出了"若 >3% 真回退则退回最小方案"的闸门。实测
76 项性能无真回退（§8），所以接受产物 churn；所有 76 项变化已逐条登记，
且变化只发生在 print 附近（计时区间外），不存在"无法解释"的字节差异。

## 8. 性能门禁（两趟 × min-of-5，old/new/C 逐 rep 交替）

方法：`/tmp/pc/abqc.py`（复用 `ab_bench.py` 的编译/执行协议）
- 76 个基准，`qlmc --target elf --no-bounds-check`；C 参考 `gcc -O2`；
- 每个 rep 依次跑 **old → new → C**；第二趟交换成 **new → old → C**，
  抵消固定顺序/热噪声；
- 每趟每实现跑 5 次取 min，两趟合并 = 各自最小值再取最小（min-of-10）；
- 校验和门禁：old/new/C 三方逐字节一致（**76/76 一致，0 mismatch**）。
- 环境：共享机，两趟期间 loadavg 约 4.5–13.5（其他 agent 并行），
  首先看 new/old 同 rep 交替比值，再看 Q/C 锚定。

### 8.1 汇总

| 指标 | 值 |
|---|---:|
| 有效项 | 76/76 |
| new/old 几何平均 | **1.0003**（+0.03%，持平） |
| Q/C 几何平均（old） | 1.0763 |
| Q/C 几何平均（new） | 1.0767 |
| Q/C 中位数（old → new） | 1.0700 → 1.0734 |
| 分布（new/old） | ±1% 内 39；+1~3% 14；>+3% 4；-1~-3% 12；<-3% 7 |

### 8.2 >3% 项逐条复核

粗测（§8.1）有 4 项 >3%，逐条复核（聚焦 3 趟 × 15 rep，old/new/C 交替）：

| 基准 | 粗测 new/old | 聚焦复核 new/old | 结论 |
|---|---:|---:|---|
| `b4_array` | 1.0341 | 1.0217 | <3%，噪声 |
| `b56_sieve_opt` | 1.0574 | 1.0361 | 仍偏高 → 追加严格复核（下表） |
| `b73_graph_bfs` | 1.0946 | 1.0009 | 粗测噪声（该基准仅 0.03 ms，最易被抢占干扰） |
| `b84_pair_swap` | 1.0559 | 0.9834 | 实际更快 |

`b56_sieve_opt` 追加 **taskset 单核 + 300 次严格交替**（150 次 old、150 次
new 交错；每次取进程内 ns）：

| 指标 | old | new | new/old |
|---|---:|---:|---:|
| min | 22.059 ms | 21.947 ms | **0.9949** |
| p10 | 23.046 ms | 23.113 ms | 1.0029 |

结论：`b56` 的 3.6% 来自共享机负载（该轮复核时 loadavg 从 11 降到 4.5），
**不是真回归**。`b56` 源码在 T0/T1 之间没有 print，计时循环的 IR 不变，只
在计时结束后多几条溢出/重载指令 —— 与"无可测影响"一致。

**判据结论**：没有任何一项 >3% 无法解释的退化；cp[] 根修保留，不启用
"仅补 LICM/hoist 清单"的回退方案。

### 8.3 76 项 Q/C 完整表

（old = 修前编译器，new = 修后编译器，C = gcc -O2；毫秒为 min-of-10；比值越小越快。）

| bench | old ms | new ms | C ms | old/C | new/C | new/old |
|---|---:|---:|---:|---:|---:|---:|
| b10_ackermann | 0.00 | 0.00 | 0.00 | 1.3472 | 1.2809 | 0.9508 |
| b11_nqueens | 692.28 | 690.71 | 720.50 | 0.9608 | 0.9587 | 0.9977 |
| b12_gcd | 7156.28 | 7208.33 | 7082.45 | 1.0104 | 1.0178 | 1.0073 |
| b13_collatz | 122.52 | 122.87 | 85.04 | 1.4407 | 1.4449 | 1.0029 |
| b14_fibiter | 353.84 | 354.65 | 257.83 | 1.3724 | 1.3755 | 1.0023 |
| b15_loopsum | 439.74 | 436.29 | 516.81 | 0.8509 | 0.8442 | 0.9922 |
| b16_leibniz | 39.03 | 39.52 | 38.29 | 1.0196 | 1.0322 | 1.0124 |
| b17_bubble | 18454.83 | 18517.56 | 22747.66 | 0.8113 | 0.8140 | 1.0034 |
| b18_insertion | 1373.62 | 1402.22 | 1121.00 | 1.2254 | 1.2509 | 1.0208 |
| b1_int | 31.22 | 30.94 | 27.31 | 1.1430 | 1.1329 | 0.9911 |
| b22_knapsack | 0.75 | 0.73 | 0.61 | 1.2307 | 1.2029 | 0.9774 |
| b23_lcs | 6.88 | 6.85 | 3.47 | 1.9807 | 1.9715 | 0.9954 |
| b26_maxsub | 58.19 | 58.20 | 69.56 | 0.8364 | 0.8367 | 1.0003 |
| b27_sieve | 295.73 | 297.13 | 250.18 | 1.1821 | 1.1877 | 1.0047 |
| b28_matrix | 32.43 | 32.09 | 24.76 | 1.3097 | 1.2961 | 0.9896 |
| b2_float | 9.67 | 9.73 | 9.81 | 0.9851 | 0.9917 | 1.0068 |
| b31_memcpy | 69.13 | 70.47 | 73.74 | 0.9375 | 0.9557 | 1.0195 |
| b32_io_write | 4.91 | 4.91 | 4.77 | 1.0295 | 1.0287 | 0.9993 |
| b33_startup | 0.00 | 0.00 | 0.00 | 0.9491 | 0.9515 | 1.0026 |
| b34_bitops | 29.69 | 29.78 | 25.88 | 1.1470 | 1.1504 | 1.0030 |
| b35_branch | 10.71 | 10.62 | 10.56 | 1.0145 | 1.0065 | 0.9921 |
| b36_call | 8.62 | 8.53 | 12.83 | 0.6721 | 0.6648 | 0.9892 |
| b37_swap | 2.77 | 2.73 | 7.96 | 0.3486 | 0.3427 | 0.9831 |
| b38_prime | 18.05 | 18.50 | 16.78 | 1.0753 | 1.1026 | 1.0254 |
| b39_hash_open | 20.19 | 19.94 | 25.43 | 0.7943 | 0.7844 | 0.9875 |
| b3_recursion | 6.07 | 6.03 | 2.53 | 2.4003 | 2.3819 | 0.9924 |
| b40_binary_search | 91.35 | 92.01 | 72.94 | 1.2525 | 1.2614 | 1.0071 |
| b42_matrix_transpose | 1.68 | 1.68 | 1.57 | 1.0724 | 1.0708 | 0.9986 |
| b43_gcd_lcm | 218.93 | 219.47 | 213.12 | 1.0273 | 1.0298 | 1.0024 |
| b44_stack_sim | 6.42 | 6.48 | 5.31 | 1.2095 | 1.2194 | 1.0083 |
| b45_accumulate | 11.64 | 11.95 | 8.51 | 1.3670 | 1.4033 | 1.0266 |
| b46_strcat | 13.25 | 13.07 | 10.90 | 1.2153 | 1.1988 | 0.9864 |
| b47_bitcount | 130.97 | 129.64 | 152.11 | 0.8610 | 0.8523 | 0.9898 |
| b48_sum_matrix | 0.09 | 0.09 | 0.09 | 1.0338 | 1.0586 | 1.0239 |
| b49_floyd | 2.06 | 2.06 | 1.19 | 1.7313 | 1.7372 | 1.0034 |
| b4_array | 18.05 | 18.67 | 14.71 | 1.2272 | 1.2691 | 1.0341 |
| b50_permute | 61.35 | 60.68 | 73.15 | 0.8386 | 0.8295 | 0.9891 |
| b52_io_scan | 0.43 | 0.41 | 0.46 | 0.9332 | 0.8899 | 0.9536 |
| b53_thread_sim | 4.28 | 4.28 | 4.67 | 0.9168 | 0.9160 | 0.9991 |
| b54_merge_sort | 15.69 | 15.63 | 11.54 | 1.3601 | 1.3549 | 0.9962 |
| b55_hash_chain | 0.73 | 0.72 | 1.89 | 0.3861 | 0.3836 | 0.9934 |
| b56_sieve_opt | 20.85 | 22.05 | 18.84 | 1.1070 | 1.1706 | 1.0574 |
| b57_pow_mod | 118.15 | 119.29 | 115.93 | 1.0192 | 1.0290 | 1.0096 |
| b58_rec_sum | 0.84 | 0.85 | 1.17 | 0.7117 | 0.7205 | 1.0123 |
| b59_mat_vec | 0.21 | 0.20 | 0.18 | 1.1846 | 1.1261 | 0.9506 |
| b5_string | 43.95 | 43.99 | 47.77 | 0.9200 | 0.9209 | 1.0010 |
| b60_murmur | 3.90 | 3.91 | 3.08 | 1.2675 | 1.2697 | 1.0017 |
| b61_cache_scan | 3.57 | 3.66 | 3.21 | 1.1095 | 1.1378 | 1.0254 |
| b62_pred_branch | 8.75 | 8.65 | 8.71 | 1.0051 | 0.9939 | 0.9889 |
| b65_random_walk | 6.24 | 6.40 | 4.46 | 1.4009 | 1.4364 | 1.0253 |
| b66_integrate | 4.66 | 4.71 | 5.31 | 0.8778 | 0.8877 | 1.0113 |
| b67_bubble_opt | 52.43 | 51.93 | 81.93 | 0.6399 | 0.6339 | 0.9905 |
| b68_bit_matrix | 0.66 | 0.66 | 0.44 | 1.5122 | 1.5050 | 0.9952 |
| b69_hash_fib | 3.52 | 3.37 | 4.11 | 0.8568 | 0.8211 | 0.9583 |
| b6_hash | 35.86 | 36.25 | 38.61 | 0.9288 | 0.9390 | 1.0110 |
| b70_lin_search | 882.73 | 889.46 | 828.66 | 1.0652 | 1.0734 | 1.0076 |
| b71_sum_squares | 0.65 | 0.64 | 0.63 | 1.0341 | 1.0114 | 0.9781 |
| b72_sort_insert | 21.82 | 22.13 | 17.55 | 1.2428 | 1.2607 | 1.0144 |
| b73_graph_bfs | 0.03 | 0.04 | 0.05 | 0.6215 | 0.6803 | 1.0946 |
| b74_accum_poly | 41.13 | 41.42 | 27.59 | 1.4909 | 1.5013 | 1.0070 |
| b75_fib_matrix | 0.00 | 0.00 | 0.00 | 1.6149 | 1.5463 | 0.9575 |
| b76_io_line | 2.45 | 2.45 | 1.70 | 1.4432 | 1.4414 | 0.9987 |
| b77_rec_fib | 0.55 | 0.53 | 0.23 | 2.3674 | 2.2794 | 0.9628 |
| b78_sum_digits | 12.03 | 11.88 | 9.02 | 1.3342 | 1.3169 | 0.9870 |
| b79_binary_tree | 907.81 | 916.65 | 607.62 | 1.4940 | 1.5086 | 1.0097 |
| b7_sort | 19.74 | 19.89 | 19.68 | 1.0031 | 1.0109 | 1.0078 |
| b81_bit_reverse | 30.00 | 30.24 | 27.12 | 1.1063 | 1.1152 | 1.0080 |
| b82_array_fill | 26.01 | 25.73 | 25.04 | 1.0387 | 1.0276 | 0.9893 |
| b83_lcg_random | 25.58 | 26.24 | 23.91 | 1.0700 | 1.0973 | 1.0255 |
| b84_pair_swap | 1.82 | 1.93 | 1.61 | 1.1300 | 1.1932 | 1.0559 |
| b85_count_ones | 64.00 | 63.92 | 69.71 | 0.9181 | 0.9169 | 0.9988 |
| b86_matrix_diag | 0.02 | 0.02 | 0.02 | 1.0678 | 1.0201 | 0.9553 |
| b87_memcopy_big | 76.13 | 77.09 | 78.99 | 0.9638 | 0.9759 | 1.0126 |
| b8_threads1 | 251.53 | 249.39 | 215.64 | 1.1664 | 1.1565 | 0.9915 |
| b8_threads4 | 54.53 | 54.18 | 58.50 | 0.9321 | 0.9261 | 0.9936 |
| b9_json | 13.41 | 13.28 | 9.42 | 1.4239 | 1.4104 | 0.9905 |

## 9. 门禁计数（全部实跑，新编译器 `b8d4c47b`）

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **770 通过 / 0 失败**（含新夹具 3 项：硬编码 PE、硬编码 ELF、CASES 差分） |
| `tests/elf_diff.py` | **304 通过 / 4 SKIP / 0 失败**（用例 308/308；新夹具 ELF 逐字节一致 156 B） |
| `tools/dev/check_bad.py` | **PASS**：107 个负向用例两侧按预期编不过（41 条两侧正文相同） |
| `tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**：103 个已知缺口 ≤ 108（新增夹具使已注册 190→191） |
| `tools/dev/check_docs.py` | **PASS**（无过期断言 / 索引完整 / 数字单一来源 / 版本同源） |
| `tools/dev/check_frame_slots.py` | **PASS**：`_lower_builtin` 69 / `_emit_ir` 271 / `lex` 74 / `parse` 346 槽（上限 416） |
| `tools/dev/backlog_gen.py --check` | **PASS**（已按新枚举重生成 `docs/BACKLOG.md`） |
| aux 一致性 9 项 | `check_names` / `check_origin` / `backlog_status` / `gen_stdlib_doc --check --require-doc` / `check_builtin_arity` / `check_op_names` / `check_status_doc` / `check_static_words` / `check_std_import` 全部 **PASS** |
| `gate_all --only feat`（6 项） | **6 项全 PASS / 0 FAIL / 0 SKIP**：irdump 8/0/0、bench_gate 12/0/0、qlmc_tail PASS、autovec_dot 14/0/1 SKIP、autovec 82/0/5 SKIP、ucore 20/0/0 |
| `gate_all --only bootstrap` | **PASS**：q1 == q2（18.21 s） |
| `gate_all --only gfx_test` | **25 通过 / 0 失败 / 1 SKIP**（2m16s） |
| A64 执行级扫描 `a64_exec_sweep.py --qlmc build/qlmc.exe` | **退出码 0（无分叉）**：SAME 243、ENV_DIFF 2、A64_REJECT 98、SKIP_BOTH 81、SKIP_TIMEOUT 1、**DIFF 0 / TIMEOUT 0 / EXEC_ERR 0** |

`ENV_DIFF` 两条（按工具既定口径不计红，但逐条登记）：
`examples/hello.qma`（`cores()`：qemu-user 下 guest 可见核数与宿主不同）、
`tests/selfhost/s50_syscall.qma`（用户裸 syscall：编号本身与架构相关）。

`SKIP_TIMEOUT` 一条：`tests/selfhost/s89_sleep_huge.qma`（两侧都超时，故意
长睡眠夹具，无差分可测）。

## 10. 未覆盖边界 / 如实声明

- **A64 修前不中招**：该缺陷是 x86-64 分配器清单缺口，A64 的 print 运行库
  只用 x0-x8、不碰 x9-x12；修后 A64 只增加保守溢出，执行级 DIFF=0。A64 的
  219 个产物变化是预期的保守代价，不是新缺陷。
- **`OP_SYSCALL` 是防御项**：x86 发射器当前对 `OP_SYSCALL` 已有 push/pop
  保护 R8-R11，A64 的 `svc` 也不破坏 x9-x12，所以清单补它目前不可复现错值；
  补它是为了与"调用族清单"口径一致 + 未来发射器变化时的安全网。用户自己写的
  `syscall` 循环若跨 syscall 存活临时值，修后一律走溢出（保守但正确）。
- **print 操作数临时值的保守溢出**：print 的最后一个使用点也算"跨屏障"，
  导致 `print(tmp)` 的 tmp 会落帧槽/非易失寄存器，每函数 +22~44 B。这是
  cp[] 前缀和的保守性（与 `OP_ARG imm>=2` 屏障同一取舍），已由 §8 证明无可测
  性能影响；若要消掉这 +22 B，需要区分"最后使用恰为屏障"与"真正跨屏障"
  （会牵动 `OP_ARG` 的既有修复，风险大于收益，本任务不做）。
- **未做全量 stage-0 冷编 `bootstrap_test.py --strict`**：它内部会再跑一遍
  stage-0 冷编（本机共享负载下约 39 分钟）；本任务已按官方判据手工完成
  stage-0 → s1 → s2 → s3 且 s2==s3，并用 `gate_all --only bootstrap`
  复核 q1==q2。这是"测得了、用了等价且更强的判据"，不是假绿。
- **未改 VERSION（5.60.1）**；未做 per-bench 特判；未触碰其他 worktree。
- 共享机噪声：性能数字是 min-of-10 + 严格交替，>3% 项已逐条复核；绝对值
  （Q/C 几何平均 1.076）只用于同机 A/B，不与其它机器的历史基线直接比。

## 11. 复现命令

```bash
# 1) 最小复现（旧编译器）
WINEDEBUG=-all wine build/qlmc_old.exe build /tmp/pc/licm1.qma --target elf -o /tmp/pc/licm1.old.elf
chmod +x /tmp/pc/licm1.old.elf && /tmp/pc/licm1.old.elf      # 22 1 1 24
WINEDEBUG=-all wine build/qlmc_old.exe build /tmp/pc/licm1.qma -o /tmp/pc/licm1.old.exe
chmod +x /tmp/pc/licm1.old.exe && WINEDEBUG=-all wine /tmp/pc/licm1.old.exe   # 22 33 33 88

# 2) 修后（PE / ELF / A64）
WINEDEBUG=-all wine build/qlmc.exe build tests/licm_print_clobber.qma --target elf -o /tmp/pc/lpc.elf
chmod +x /tmp/pc/lpc.elf && /tmp/pc/lpc.elf              # 156 B，与 stage-0 相同
WINEDEBUG=-all wine build/qlmc.exe build tests/licm_print_clobber.qma --target arm64 -o /tmp/pc/lpc.a64
chmod +x /tmp/pc/lpc.a64 && qemu-aarch64 /tmp/pc/lpc.a64 # 156 B，与 stage-0 相同

# 3) 性能门禁（两趟 × min-of-5，old/new/C 交替；需先备好 build/qlmc_old.exe）
python3 /tmp/pc/abqc.py && sed -n '1,120p' /tmp/pc/abqc/ABQC.md

# 4) 产物爆炸半径
python3 /tmp/pc/sweep_ab.py --target elf   --out /tmp/pc/sweep_elf.json
python3 /tmp/pc/sweep_ab.py --target arm64 --out /tmp/pc/sweep_a64.json
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 6 \
        --workdir /tmp/pc/a64work --json-out /tmp/pc/a64_exec.json
```

## 附录 A：76 个基准 ELF 产物逐字节统计（全部变化）

| bench | old B | new B | Δ B | 判定 |
|---|---:|---:|---:|---|
| b10_ackermann | 6430 | 6452 | +22 | CHG |
| b11_nqueens | 6882 | 6904 | +22 | CHG |
| b12_gcd | 6190 | 6212 | +22 | CHG |
| b13_collatz | 6189 | 6222 | +33 | CHG |
| b14_fibiter | 6089 | 6111 | +22 | CHG |
| b15_loopsum | 6041 | 6063 | +22 | CHG |
| b16_leibniz | 6478 | 6500 | +22 | CHG |
| b17_bubble | 6849 | 6871 | +22 | CHG |
| b18_insertion | 6668 | 6690 | +22 | CHG |
| b1_int | 6026 | 6048 | +22 | CHG |
| b22_knapsack | 8039 | 8072 | +33 | CHG |
| b23_lcs | 7292 | 7325 | +33 | CHG |
| b26_maxsub | 6123 | 6145 | +22 | CHG |
| b27_sieve | 6667 | 6689 | +22 | CHG |
| b28_matrix | 8318 | 8340 | +22 | CHG |
| b2_float | 6357 | 6379 | +22 | CHG |
| b31_memcpy | 6095 | 6128 | +33 | CHG |
| b32_io_write | 6188 | 6221 | +33 | CHG |
| b33_startup | 6153 | 6186 | +33 | CHG |
| b34_bitops | 6037 | 6059 | +22 | CHG |
| b35_branch | 6111 | 6133 | +22 | CHG |
| b36_call | 6070 | 6092 | +22 | CHG |
| b37_swap | 6725 | 6758 | +33 | CHG |
| b38_prime | 6260 | 6282 | +22 | CHG |
| b39_hash_open | 7151 | 7173 | +22 | CHG |
| b3_recursion | 6213 | 6235 | +22 | CHG |
| b40_binary_search | 6701 | 6723 | +22 | CHG |
| b42_matrix_transpose | 6518 | 6551 | +33 | CHG |
| b43_gcd_lcm | 6186 | 6208 | +22 | CHG |
| b44_stack_sim | 6286 | 6319 | +33 | CHG |
| b45_accumulate | 6110 | 6132 | +22 | CHG |
| b46_strcat | 6681 | 6703 | +22 | CHG |
| b47_bitcount | 6125 | 6147 | +22 | CHG |
| b48_sum_matrix | 6740 | 6762 | +22 | CHG |
| b49_floyd | 7414 | 7447 | +33 | CHG |
| b4_array | 6799 | 6821 | +22 | CHG |
| b50_permute | 7040 | 7062 | +22 | CHG |
| b52_io_scan | 6738 | 6760 | +22 | CHG |
| b53_thread_sim | 6312 | 6345 | +33 | CHG |
| b54_merge_sort | 7658 | 7691 | +33 | CHG |
| b55_hash_chain | 6541 | 6563 | +22 | CHG |
| b56_sieve_opt | 6719 | 6741 | +22 | CHG |
| b57_pow_mod | 6404 | 6426 | +22 | CHG |
| b58_rec_sum | 6090 | 6112 | +22 | CHG |
| b59_mat_vec | 6787 | 6809 | +22 | CHG |
| b5_string | 6960 | 6982 | +22 | CHG |
| b60_murmur | 6272 | 6294 | +22 | CHG |
| b61_cache_scan | 6775 | 6797 | +22 | CHG |
| b62_pred_branch | 6039 | 6061 | +22 | CHG |
| b65_random_walk | 6138 | 6171 | +33 | CHG |
| b66_integrate | 6229 | 6251 | +22 | CHG |
| b67_bubble_opt | 6731 | 6764 | +33 | CHG |
| b68_bit_matrix | 7106 | 7139 | +33 | CHG |
| b69_hash_fib | 6919 | 6941 | +22 | CHG |
| b6_hash | 6376 | 6398 | +22 | CHG |
| b70_lin_search | 6638 | 6660 | +22 | CHG |
| b71_sum_squares | 6064 | 6094 | +30 | CHG |
| b72_sort_insert | 6519 | 6552 | +33 | CHG |
| b73_graph_bfs | 9021 | 9043 | +22 | CHG |
| b74_accum_poly | 6182 | 6212 | +30 | CHG |
| b75_fib_matrix | 6873 | 6895 | +22 | CHG |
| b76_io_line | 6287 | 6309 | +22 | CHG |
| b77_rec_fib | 6213 | 6235 | +22 | CHG |
| b78_sum_digits | 6211 | 6233 | +22 | CHG |
| b79_binary_tree | 6493 | 6526 | +33 | CHG |
| b7_sort | 7013 | 7057 | +44 | CHG |
| b81_bit_reverse | 6153 | 6175 | +22 | CHG |
| b82_array_fill | 6188 | 6221 | +33 | CHG |
| b83_lcg_random | 6063 | 6085 | +22 | CHG |
| b84_pair_swap | 6472 | 6505 | +33 | CHG |
| b85_count_ones | 6125 | 6147 | +22 | CHG |
| b86_matrix_diag | 6558 | 6580 | +22 | CHG |
| b87_memcopy_big | 6189 | 6211 | +22 | CHG |
| b8_threads1 | 6234 | 6256 | +22 | CHG |
| b8_threads4 | 6740 | 6762 | +22 | CHG |
| b9_json | 14036 | 14058 | +22 | CHG |

## 附录 B：x86-64 ELF 变化夹具（308 个，逐条）

```text
examples/collatz.qma
examples/fib.qma
examples/prime_parallel.qma
examples/traffic_light.qma
tests/a64_assert.qma
tests/a64_atomic.qma
tests/a64_eprint.qma
tests/a64_f64.qma
tests/a64_fs_io.qma
tests/a64_memcmp.qma
tests/a64_memmove.qma
tests/a64_pbool.qma
tests/a64_str2int.qma
tests/a64_strcat.qma
tests/a64_syscall_time.qma
tests/a64_xchg.qma
tests/a64_zero.qma
tests/addrfold.qma
tests/aggeq_defaults.qma
tests/array_bounds.qma
tests/auto_vec_dot.qma
tests/auto_vec_mul.qma
tests/auto_vec_nomatch.qma
tests/auto_vec_perf.qma
tests/auto_vec_sum.qma
tests/auto_vec_vec.qma
tests/auto_vec_xmm.qma
tests/b66_regression.qma
tests/call_codegen2.qma
tests/call_overhead.qma
tests/copy_coalesce.qma
tests/cse_call_barrier.qma
tests/divmod.qma
tests/f64_elf.qma
tests/ifconv_b35like.qma
tests/ifconv_basic.qma
tests/ifconv_nomatch.qma
tests/inline_small.qma
tests/lea_peephole.qma
tests/licm_print_clobber.qma
tests/log_streams.qma
tests/map_bounds.qma
tests/net_echo_linux.qma
tests/pit2_float_alias.qma
tests/pit2_len_array.qma
tests/pit_u01_vreg_f64.qma
tests/pit_u02_parallel_push_order.qma
tests/pit_u02_push_then_read.qma
tests/pit_u02_same_handle_get_set_get.qma
tests/pit_xmm_save.qma
tests/rec_inline.qma
tests/s_inline.qma
tests/s_inline_gen.qma
tests/s_load_endpoints.qma
tests/s_load_hoist.qma
tests/s_nonneg_sound.qma
tests/s_pow2_mod.qma
tests/s_ref.qma
tests/s_tail_ret0.qma
tests/s_tail_self.qma
tests/s_temp_end_rebuild.qma
tests/s_thread_arg.qma
tests/s_unsigned_scope.qma
tests/scalar_opt_b62like.qma
tests/selfhost/s100_read_text_fail.qma
tests/selfhost/s101_write_text_fail.qma
tests/selfhost/s103_f64_field_cmp.qma
tests/selfhost/s104_empty_body.qma
tests/selfhost/s105_arena_loop.qma
tests/selfhost/s106_heapcfg.qma
tests/selfhost/s107_udp_loopback.qma
tests/selfhost/s108_tcp_loopback.qma
tests/selfhost/s109_gen_oob.qma
tests/selfhost/s10_defer.qma
tests/selfhost/s110_epoll_echo.qma
tests/selfhost/s115_tyinfer_gaps.qma
tests/selfhost/s116_cbpub.qma
tests/selfhost/s117_parfor_container_init.qma
tests/selfhost/s11_import.qma
tests/selfhost/s13_closure.qma
tests/selfhost/s14_vecgrow.qma
tests/selfhost/s15_bitops.qma
tests/selfhost/s16_stackargs.qma
tests/selfhost/s17_constexpr.qma
tests/selfhost/s18_vecagg.qma
tests/selfhost/s1_basics.qma
tests/selfhost/s20_mem.qma
tests/selfhost/s21_f64.qma
tests/selfhost/s23_map_grow.qma
tests/selfhost/s24_varreg.qma
tests/selfhost/s25_divmod.qma
tests/selfhost/s26_alias.qma
tests/selfhost/s27_modind.qma
tests/selfhost/s28_compound.qma
tests/selfhost/s2_assert.qma
tests/selfhost/s2_const.qma
tests/selfhost/s2_str.qma
tests/selfhost/s37_crossmod.qma
tests/selfhost/s38_modscope.qma
tests/selfhost/s39_nestedvec.qma
tests/selfhost/s40_generic.qma
tests/selfhost/s41_f64stk.qma
tests/selfhost/s42_aggeq.qma
tests/selfhost/s43_boolprint.qma
tests/selfhost/s44_wideargs.qma
tests/selfhost/s45_aesmain.qma
tests/selfhost/s46_containerelem.qma
tests/selfhost/s47_flagloop.qma
tests/selfhost/s48_csub.qma
tests/selfhost/s49_memmove.qma
tests/selfhost/s4_agg.qma
tests/selfhost/s50_syscall.qma
tests/selfhost/s51_fs.qma
tests/selfhost/s52_rtelf.qma
tests/selfhost/s53_interp.qma
tests/selfhost/s55_boolprint.qma
tests/selfhost/s58_closure.qma
tests/selfhost/s5_enum.qma
tests/selfhost/s60_assert.qma
tests/selfhost/s61_str2int.qma
tests/selfhost/s62_optres.qma
tests/selfhost/s63_strconst.qma
tests/selfhost/s64_boundsfail.qma
tests/selfhost/s65_f64_toint.qma
tests/selfhost/s67_thread_elf.qma
tests/selfhost/s68_fs_mkdir_fail.qma
tests/selfhost/s6_vec.qma
tests/selfhost/s70_f64lit_scale.qma
tests/selfhost/s71_defer_exit.qma
tests/selfhost/s72_substr_oob.qma
tests/selfhost/s73_substr_neg_len.qma
tests/selfhost/s74_substr_neg_lo.qma
tests/selfhost/s75_to_int_ok.qma
tests/selfhost/s76_to_int_empty.qma
tests/selfhost/s77_to_int_overflow.qma
tests/selfhost/s78_to_int_trailing.qma
tests/selfhost/s79_map_get_missing.qma
tests/selfhost/s7_aggfn.qma
tests/selfhost/s80_map_cap_runtime.qma
tests/selfhost/s81_map_key0.qma
tests/selfhost/s82_vec_elem_types.qma
tests/selfhost/s83_tcp_connect_fail.qma
tests/selfhost/s84_struct_pop.qma
tests/selfhost/s85_cores.qma
tests/selfhost/s86_foreach_elem.qma
tests/selfhost/s87_sleep_negative.qma
tests/selfhost/s88_parfor_twice.qma
tests/selfhost/s89_sleep_huge.qma
tests/selfhost/s8_map.qma
tests/selfhost/s90_enum_ret.qma
tests/selfhost/s90_str_escapes.qma
tests/selfhost/s91_csubns_spill.qma
tests/selfhost/s91_now_ns_heap.qma
tests/selfhost/s92_modind_arg.qma
tests/selfhost/s93_map_str_key.qma
tests/selfhost/s93_opt_copy_use.qma
tests/selfhost/s94_zero_copy_len.qma
tests/selfhost/s95_deep_recursion.qma
tests/selfhost/s96_read_text_big.qma
tests/selfhost/s97_nested_spawn.qma
tests/selfhost/s98_interval_hoist.qma
tests/selfhost/s99_now_epoch.qma
tests/selfhost/s9_slice.qma
tests/selftest.qma
tests/slice_bounds.qma
tests/store_select.qma
tests/str_bounds.qma
tests/str_runtime.qma
tests/t1.qma
tests/t10.qma
tests/t100_interp.qma
tests/t105_strorder.qma
tests/t106_weblib.qma
tests/t107_staticfile.qma
tests/t108_staticserve.qma
tests/t109_cookie.qma
tests/t110_session.qma
tests/t111_multipart.qma
tests/t112_httpdate.qma
tests/t113_csv.qma
tests/t114_path.qma
tests/t115_uuid.qma
tests/t119_doc.qma
tests/t121_syncmpmc.qma
tests/t122_syncport.qma
tests/t128_mainret.qma
tests/t129_ds.qma
tests/t130_router_dispatch.qma
tests/t132_timer.qma
tests/t13_spawn.qma
tests/t14.qma
tests/t140_net6.qma
tests/t141_vecindex.qma
tests/t142_exitcode.qma
tests/t144_licm_bytes.qma
tests/t145_licm_multiedge.qma
tests/t146_const_div.qma
tests/t147_itoa_magic.qma
tests/t148_f64_xmm.qma
tests/t149_store_back.qma
tests/t150_flag_loop.qma
tests/t151_interp_arith.qma
tests/t152_interp_control.qma
tests/t153_interp_fn.qma
tests/t154_interp_vec.qma
tests/t155_interp_struct.qma
tests/t156_interp_enum.qma
tests/t158_chunk.qma
tests/t161_p384chain.qma
tests/t163_recvbatch.qma
tests/t164_sendall.qma
tests/t165_recvtimeout.qma
tests/t166_recvbulk.qma
tests/t167_sendtimeout.qma
tests/t169_spin_wait.qma
tests/t16_arrays.qma
tests/t171_syscall.qma
tests/t172_park_linux.qma
tests/t174_peer_ip.qma
tests/t175_static_words.qma
tests/t176_slot0_share.qma
tests/t176_tls_policy.qma
tests/t177_tls_cv_gate.qma
tests/t177_ws_sse.qma
tests/t178_phi_copy.qma
tests/t179_arg_types.qma
tests/t180_qlmc_builtins.qma
tests/t181_qlmc_lib.qma
tests/t182_qlmc_memdiff.qma
tests/t183_qlmc_vecpop.qma
tests/t184_qlmc_strptr.qma
tests/t186_qlmc_tcp.qma
tests/t187_qlmc_peer.qma
tests/t188_qlmc_udp.qma
tests/t189_qlmc_time.qma
tests/t190_qlmc_intcall.qma
tests/t191_qlmc_fileio.qma
tests/t192_qlmc_udp_send.qma
tests/t194_qlmc_syntax.qma
tests/t196_qlmc_strslice.qma
tests/t197_qlmc_thread.qma
tests/t198_qlmc_tcp_connect.qma
tests/t199_qlmc_mapiter.qma
tests/t200_qlmc_args.qma
tests/t200_ucore.qma
tests/t201_qlmc_mapnew.qma
tests/t202_qlmc_simd.qma
tests/t203_qlmc_aes.qma
tests/t21_slice.qma
tests/t23_float.qma
tests/t27_str.qma
tests/t28_toint.qma
tests/t29_args.qma
tests/t3.qma
tests/t30_io.qma
tests/t31_logic.qma
tests/t32_bits.qma
tests/t33_subslice.qma
tests/t34_vec.qma
tests/t35_iter.qma
tests/t36_arrparam.qma
tests/t37_vecagg.qma
tests/t38_callr.qma
tests/t40_mem.qma
tests/t41_mem_lib.qma
tests/t42_crypto.qma
tests/t43_sha256.qma
tests/t44_str.qma
tests/t45_url.qma
tests/t46_json.qma
tests/t47_gzip.qma
tests/t48_aes.qma
tests/t49_width.qma
tests/t53_regress.qma
tests/t55_sync.qma
tests/t57_vecnest.qma
tests/t58_stdmin.qma
tests/t6.qma
tests/t61_udp.qma
tests/t62_pool_log.qma
tests/t63_inflate.qma
tests/t64_math.qma
tests/t65_x25519.qma
tests/t66_tls13.qma
tests/t67_ecdsa.qma
tests/t68_x509.qma
tests/t69_tls_client.qma
tests/t70_times.qma
tests/t71_rsa.qma
tests/t72_rsa2048.qma
tests/t73_ghash.qma
tests/t74_set_deque.qma
tests/t75_utf8.qma
tests/t76_codec.qma
tests/t78_lru.qma
tests/t79_sse.qma
tests/t80_md5.qma
tests/t85_narrowstore.qma
tests/t87_callrelax.qma
tests/t94_slice_narrow.qma
tests/t95_hash512.qma
tests/t97_blake2b.qma
tests/t99_regex.qma
tests/unroll_bench.qma
tests/unroll_var.qma
tests/vec_inline_test.qma
tests/win_assert.qma
tests/win_utf8.qma
```

## 附录 C：A64 变化夹具（219 个，逐条）

```text
examples/collatz.qma
examples/fib.qma
examples/hello.qma
examples/traffic_light.qma
tests/a64_assert.qma
tests/a64_atomic.qma
tests/a64_eprint.qma
tests/a64_f64.qma
tests/a64_fs_io.qma
tests/a64_memcmp.qma
tests/a64_memmove.qma
tests/a64_pbool.qma
tests/a64_str2int.qma
tests/a64_strcat.qma
tests/a64_syscall_time.qma
tests/a64_xchg.qma
tests/a64_zero.qma
tests/addrfold.qma
tests/aggeq_defaults.qma
tests/array_bounds.qma
tests/auto_vec_mul.qma
tests/auto_vec_nomatch.qma
tests/auto_vec_sum.qma
tests/b66_regression.qma
tests/call_codegen2.qma
tests/call_overhead.qma
tests/cse_call_barrier.qma
tests/f64_elf.qma
tests/ifconv_b35like.qma
tests/ifconv_basic.qma
tests/ifconv_nomatch.qma
tests/inline_small.qma
tests/lea_peephole.qma
tests/licm_print_clobber.qma
tests/map_bounds.qma
tests/pit2_float_alias.qma
tests/pit2_len_array.qma
tests/pit_u01_vreg_f64.qma
tests/pit_u02_parallel_push_order.qma
tests/pit_u02_push_then_read.qma
tests/pit_u02_same_handle_get_set_get.qma
tests/pit_xmm_save.qma
tests/rec_inline.qma
tests/s_inline.qma
tests/s_inline_gen.qma
tests/s_load_endpoints.qma
tests/s_load_hoist.qma
tests/s_nonneg_sound.qma
tests/s_pow2_mod.qma
tests/s_ref.qma
tests/s_tail_ret0.qma
tests/s_tail_self.qma
tests/s_temp_end_rebuild.qma
tests/scalar_opt_b62like.qma
tests/selfhost/s100_read_text_fail.qma
tests/selfhost/s101_write_text_fail.qma
tests/selfhost/s103_f64_field_cmp.qma
tests/selfhost/s104_empty_body.qma
tests/selfhost/s105_arena_loop.qma
tests/selfhost/s106_heapcfg.qma
tests/selfhost/s109_gen_oob.qma
tests/selfhost/s10_defer.qma
tests/selfhost/s116_cbpub.qma
tests/selfhost/s11_import.qma
tests/selfhost/s13_closure.qma
tests/selfhost/s14_vecgrow.qma
tests/selfhost/s15_bitops.qma
tests/selfhost/s16_stackargs.qma
tests/selfhost/s17_constexpr.qma
tests/selfhost/s18_vecagg.qma
tests/selfhost/s1_basics.qma
tests/selfhost/s21_f64.qma
tests/selfhost/s23_map_grow.qma
tests/selfhost/s24_varreg.qma
tests/selfhost/s26_alias.qma
tests/selfhost/s27_modind.qma
tests/selfhost/s28_compound.qma
tests/selfhost/s2_assert.qma
tests/selfhost/s2_const.qma
tests/selfhost/s2_str.qma
tests/selfhost/s37_crossmod.qma
tests/selfhost/s38_modscope.qma
tests/selfhost/s39_nestedvec.qma
tests/selfhost/s40_generic.qma
tests/selfhost/s41_f64stk.qma
tests/selfhost/s42_aggeq.qma
tests/selfhost/s43_boolprint.qma
tests/selfhost/s44_wideargs.qma
tests/selfhost/s46_containerelem.qma
tests/selfhost/s47_flagloop.qma
tests/selfhost/s48_csub.qma
tests/selfhost/s49_memmove.qma
tests/selfhost/s4_agg.qma
tests/selfhost/s50_syscall.qma
tests/selfhost/s51_fs.qma
tests/selfhost/s53_interp.qma
tests/selfhost/s55_boolprint.qma
tests/selfhost/s58_closure.qma
tests/selfhost/s5_enum.qma
tests/selfhost/s60_assert.qma
tests/selfhost/s61_str2int.qma
tests/selfhost/s62_optres.qma
tests/selfhost/s63_strconst.qma
tests/selfhost/s64_boundsfail.qma
tests/selfhost/s65_f64_toint.qma
tests/selfhost/s68_fs_mkdir_fail.qma
tests/selfhost/s6_vec.qma
tests/selfhost/s70_f64lit_scale.qma
tests/selfhost/s71_defer_exit.qma
tests/selfhost/s72_substr_oob.qma
tests/selfhost/s73_substr_neg_len.qma
tests/selfhost/s74_substr_neg_lo.qma
tests/selfhost/s75_to_int_ok.qma
tests/selfhost/s76_to_int_empty.qma
tests/selfhost/s77_to_int_overflow.qma
tests/selfhost/s78_to_int_trailing.qma
tests/selfhost/s79_map_get_missing.qma
tests/selfhost/s7_aggfn.qma
tests/selfhost/s80_map_cap_runtime.qma
tests/selfhost/s81_map_key0.qma
tests/selfhost/s82_vec_elem_types.qma
tests/selfhost/s84_struct_pop.qma
tests/selfhost/s87_sleep_negative.qma
tests/selfhost/s89_sleep_huge.qma
tests/selfhost/s8_map.qma
tests/selfhost/s90_enum_ret.qma
tests/selfhost/s91_csubns_spill.qma
tests/selfhost/s92_modind_arg.qma
tests/selfhost/s93_map_str_key.qma
tests/selfhost/s93_opt_copy_use.qma
tests/selfhost/s94_zero_copy_len.qma
tests/selfhost/s95_deep_recursion.qma
tests/selfhost/s96_read_text_big.qma
tests/selfhost/s98_interval_hoist.qma
tests/selfhost/s9_slice.qma
tests/selftest.qma
tests/slice_bounds.qma
tests/store_select.qma
tests/str_bounds.qma
tests/str_runtime.qma
tests/t1.qma
tests/t100_interp.qma
tests/t105_strorder.qma
tests/t110_session.qma
tests/t112_httpdate.qma
tests/t119_doc.qma
tests/t122_syncport.qma
tests/t128_mainret.qma
tests/t129_ds.qma
tests/t14.qma
tests/t141_vecindex.qma
tests/t142_exitcode.qma
tests/t144_licm_bytes.qma
tests/t145_licm_multiedge.qma
tests/t146_const_div.qma
tests/t147_itoa_magic.qma
tests/t148_f64_xmm.qma
tests/t149_store_back.qma
tests/t150_flag_loop.qma
tests/t151_interp_arith.qma
tests/t152_interp_control.qma
tests/t153_interp_fn.qma
tests/t154_interp_vec.qma
tests/t155_interp_struct.qma
tests/t156_interp_enum.qma
tests/t158_chunk.qma
tests/t161_p384chain.qma
tests/t16_arrays.qma
tests/t171_syscall.qma
tests/t178_phi_copy.qma
tests/t179_arg_types.qma
tests/t180_qlmc_builtins.qma
tests/t183_qlmc_vecpop.qma
tests/t184_qlmc_strptr.qma
tests/t189_qlmc_time.qma
tests/t190_qlmc_intcall.qma
tests/t191_qlmc_fileio.qma
tests/t194_qlmc_syntax.qma
tests/t196_qlmc_strslice.qma
tests/t199_qlmc_mapiter.qma
tests/t200_qlmc_args.qma
tests/t201_qlmc_mapnew.qma
tests/t205_strcmp_branch_only.qma
tests/t21_slice.qma
tests/t23_float.qma
tests/t27_str.qma
tests/t28_toint.qma
tests/t29_args.qma
tests/t3.qma
tests/t30_io.qma
tests/t31_logic.qma
tests/t32_bits.qma
tests/t33_subslice.qma
tests/t34_vec.qma
tests/t35_iter.qma
tests/t36_arrparam.qma
tests/t37_vecagg.qma
tests/t38_callr.qma
tests/t41_mem_lib.qma
tests/t42_crypto.qma
tests/t43_sha256.qma
tests/t46_json.qma
tests/t49_width.qma
tests/t57_vecnest.qma
tests/t65_x25519.qma
tests/t67_ecdsa.qma
tests/t68_x509.qma
tests/t71_rsa.qma
tests/t72_rsa2048.qma
tests/t74_set_deque.qma
tests/t75_utf8.qma
tests/t76_codec.qma
tests/t78_lru.qma
tests/t85_narrowstore.qma
tests/t87_callrelax.qma
tests/t94_slice_narrow.qma
tests/unroll_var.qma
tests/win_assert.qma
tests/win_utf8.qma
```
