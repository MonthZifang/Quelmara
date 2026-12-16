# REC-INLINE-REPORT —— v5.60 M20：自递归单层内联（b3/b77 主攻）

任务：task-67（v5.60 P1，`docs/reports/PERF-RESIDUAL-AUDIT.md` §b3/b77）。
目标锚：goal-418dd742 的"性能向 C 持平"。

结论：**b3_recursion +22%（7.63 → 5.95 ms）、b77_rec_fib +23%（0.698 → 0.537 ms）**
（固定核交替 A/B、min-of-15/30，两轮独立测量分别 +20.3%/+21.4% 与 +22.0%/+23.1%）；
本机并发负载下墙钟会漂 ±10%，确定性计数（分支 −31%、指令 −9.4%）见 §7.3。
安静窗口里的未固定核两趟 min-of-5 为 b3 +17.4%/+18.0%、b77 +16.1%/+14.2%（§7.1）。
76 项基准只有 4 项产物变化（b3/b77/b10/b58，全部是自递归形状），
其余 72 项与本任务前逐字节相同；A64 产物逐字节不变；冷编固定点成立；
`--no-rec-inline` 回到旧路径逐字节一致；qlmc_test 736/0（通过/失败）。

---

## 1. 现状与根因（改前）

`docs/reports/PERF-RESIDUAL-AUDIT.md` §b3/b77 已把 3.0× 拆成两部分：

- **×2.14**：qlmc 每次调用比 `gcc -O2 -fno-inline` 多约 10 条指令
  （实参搬运 + 序言/尾声 + 寄存器保存恢复）；这部分 v5.59 的 task-48 已收过一轮；
- **×1.42**：gcc -O2 把 `fib` **递归内联**了一层
  （`fib` 函数体 0x3ff 字节 vs `-fno-inline` 时 0x3e；`-fopt-info-inline` 有
  "Inlined fib into fib"）。qlmc 完全没有任何递归内联能力 —— v5.59 的内联 v1
  有一条 `_il_cycle` 判据，**故意**把任何环都拒绝（`_inline_v1_ok`）。

所以剩下这一步不是"再磨序言"，而是补上**递归内联**这一种变换。

## 2. 机制（改后）

`bootstrap/qlmc/qlmc.qma` 的新增能力全部在 lowering 期，不新增 opcode、
不加 IR pass、不碰寄存器分配器：

| 位置 | 内容 |
|---|---|
| `_inline_v1_shape_ok` | 由 v5.59 的 `_inline_v1_ok` **拆出**：形状判据（模块/返回类型/形参/成本/变量封闭/无循环/defer/闭包）与"是否递归"分开。普通内联 = 形状 + 无递归（`_inline_v1_ok` 保持原语义）；自递归内联 = 形状 + **允许**递归。拆开避免两份判据漂移。 |
| `_inline_v1_self_try` | 自递归调用点入口。生效条件：x86-64、非 `--no-inline`、非 `--no-rec-inline`、非帧槽超限重试、**内联深度 0**（`C_ILDEP == 0`）、被调函数 == 当前函数（`fi == C_CFI`）、预算 `C_RECIL < IL_REC_SITES`、形状闸通过。 |
| `_inline_v1_do(..., is_rec)` | 复用 v1 的"形参按值拷贝 + 返回路径合并 + 合并标签"机制；`is_rec=1` 时**体内顶层末条语句是 S_RETURN 就省掉隐式返回 0**（见 §3）。`is_rec=0` 路径逐字节不变。 |
| `IL_REC_SITES = 2` | 每个根函数最多展开 **2** 个自递归调用点（fib 的 `n-1` 与 `n-2`），**每个只展开一层**。 |
| `RECINLINE_BIT` / 开关 | `SW_TARGET` 的 bit 18（与 `NOINLINE_BIT` bit 17 同一手法，只在编译期读、不进产物；`_set_target`/`_set_arch` 的保留掩码同步扩）。新增 `--no-rec-inline`；`--no-inline` 扩展为同时关掉 v1 与自递归内联（v4.117 / v4.119 旧路径仍不受影响）。 |
| `C_RECIL` | 每根函数的展开计数，`_fc_reset` 与 `_lower_fn` 都归零（跨函数复用状态必须清，否则产物依赖 `-j`）。 |

### 2.1 终止性（单层、不会指数展开）

- 展开体内部：`C_ILDEP != 0` → `_inline_v1_self_try` 直接拒绝，递归调用原样发 `OP_CALL`；
- 根函数体里预算用完后：`C_RECIL >= IL_REC_SITES` → 拒绝；
- 形状闸要求函数体**无 while/for**、AST 估算 ≤ `IL_COST_LIMIT`（40），所以每个
  能进来的函数体都很小；代码量上界 = "函数体 ≤ 3 份"（2 个展开副本 + 原体）。

### 2.2 失败方向

判据任何一条不满足 → 返回 0：**不发一条 IR、不占一个 vreg、不改调用方作用域**，
调用点原样发 `OP_CALL`。实测见 §5：`--no-rec-inline` 下 568 个夹具/76 个基准的
产物与基线编译器**逐字节相同**（0 例外）。

### 2.3 与任务书原始口径的差异（如实记录）

任务书写的是"两处递归调用中的**第一处**内联一层，第二处保留"。标定实测
（§7.2，固定核、min-of-15）：

| 档 | b3 | b77 |
|---|---|---|
| 只展开第一处（`IL_REC_SITES=1`） | **+14.6%** | **+15.2%** |
| 两处各展开一层（`IL_REC_SITES=2`，本版） | **+22.0%** | **+23.1%** |

只展开一处卡在 15% 验收线边缘（b3 未达），因此本版取 2。两处**各自都只展开一层**
（展开体内不再展开），终止性论证与"只展开一层"完全相同，代码量上界仍是
"函数体 ≤ 3 份"。这是对任务书机制描述的偏离，数据与理由在此存档。

## 3. 一个反直觉的微优化（踩坑记录）

自递归内联的隐式返回 0（`CONST 0; MOV rv,0`）原本在体内之前发射（v1 的老顺序）。
尝试把它挪到体内之后：IR 少了 2 条、`fib` 反汇编热路径也确实少了一条 `xor`，
但 **b3 实测慢 12%**（6.26 → 7.10 ms，固定核 min-of-30，见下）：

```
# 挪到之后的产物（q1d）
0x400d27  jmp 0x400d2f      # 慢路径多一条 taken jmp 跳过零代码
0x400d2c  xor r12d, r12d    # 隐式 0（只有 fall-through 才到）
0x400d2f  ...第二段展开...
# 挪到之前 / 省掉（q1c / q1e）
0x400d27  mov r12, r8       # 慢路径直接落到合并标签，JMP 被发射器消掉
0x400d2a  ...第二段展开...
```

根因：合并标签紧贴体内末尾时，发射器的"JMP 到下一条"优化会把
`JMP ml` 删掉；中间插了零代码就把这条消除破坏了。最终实现改成
**体内顶层末条语句是 S_RETURN 时整条省掉隐式 0**（可证明不可达），
既不多 jmp 也不白跑 xor：比"挪到之后"快 5.4%/5.0%，比 v1 老顺序快 5.6%/4.9%。

## 4. 正确性证据

### 4.1 新夹具 `tests/rec_inline.qma`（已注册 CASES）

覆盖：fib 同形双调用递归（两处各展开一层）/ 单处自递归 + 位运算（popcount）/
多返回 + if-else + 局部变量（sign_sum）/ 嵌套在实参里的递归（ack 的
`ack(m-1, ack(m, n-1))`）/ 含 while 的递归反例 / 含 defer 的递归反例 / 深栈 1500。
输出（stage-0 / 基线编译器 / 新编译器三者逐字节相同）：

```
6765 0 1 1 8 16 0 35 -4 5 5 9 61 20 d d d d 6 defer-done 1500 rec-inline-ok
```

`tests/elf_diff.py rec_inline call_overhead inline_small fib`：4/4 通过
（`rec_inline` ELF vs stage-0 native 逐字节一致，76 字节）。

### 4.2 IR 证据（`qlmc irdump`）

| 函数 | 改前 IR / vregs / frame | 改后 IR / vregs / frame | 说明 |
|---|---|---|---|
| `bench/speed/quelmara/b3_recursion.qma: fib` | 20 / 11 / 48B | **60 / 31 / 48B** | 两个展开副本，各含 2 条 `CALL`；帧大小**不变** |
| `bench/speed/quelmara/b10_ackermann.qma: ack` | 36 / 18 / 40B | 108 / 52 / 56B | 3 个调用点里前两个各展开一层 |
| `tests/rec_inline.qma: loop_rec / defer_rec` | — | 不变 | 形状闸拒绝（while / defer），保持 `OP_CALL` |

产物大小：b3/b77 6085 → 6213B（+2.1%）；b10 6158 → 6446B；b36/b57 逐字节不变。

### 4.3 全量产物 A/B（`--target elf`）

- **76 个基准**：产物变化 **4 项** —— b3_recursion、b77_rec_fib、b10_ackermann、
  b58_rec_sum（都是直接自递归形状）；其余 72 项与基线编译器逐字节相同；
  4 个变化项的**运行输出（校验和行）全部一致**。
- **568 个夹具**（`tests/` + `examples/` 全部 `.qma`）：
  - 205 个负向夹具两侧都编不过（行为一致）；
  - 基线编得过而新编译器编不过：**0**；
  - **`--no-rec-inline` 产物与基线逐字节不同：0**（568 个里没有例外）；
  - 默认产物变化 13 个：`fib / call_overhead / inline_small / rec_inline /
    s_tail_self / s_temp_end_rebuild / s16_stackargs / s1_basics /
    s95_deep_recursion / selftest / t13_spawn / t153_interp_fn`（t13_spawn 在两个
    目录各一份）；13 个的 stdout/rc **全部与基线一致**。
- **`--no-inline`**：13 个变化夹具上，新编译器 `--no-inline` 产物与
  基线 `--no-inline` 产物**逐字节相同**（完整关掉新内联 = 回到旧路径）。

### 4.4 A64 产物

`_inline_v1_self_try` 第一行就是 `_cur_arch() != ARCH_X64 → 0`。实测 14 个
A64 可编夹具（`tests/a64_*.qma` 12 个 + 3 个通用夹具）base vs new
`--target arm64` 产物 **14/14 逐字节相同**。

### 4.5 自举不动点（冷编）

```
base(94e85119) ──编 qlmc.qma──> q1(dc5ad52b)
q1 ──编 qlmc.qma──> q2(dc5ad52b)
q2 ──编 qlmc.qma──> q3(dc5ad52b)
```
`md5(q1) == md5(q2) == md5(q3) = dc5ad52b7973e121b2840ad3fbe31062`
（sha256 `350819bc…`，1,748,992 B）。即新编译器编自己两次仍逐字节相同 ——
自递归内联没有命中 qlmc 自身的函数（qlmc 的递归 walker 基本都带方法调用/循环，
被形状闸拒掉），所以 stage2/stage3 与 stage1 一致。

## 5. 门禁

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py`（新编译器） | **736 项通过 / 0 失败**（v5.59 基线 734/0，+2 来自新夹具 1 例 ×2 判据） |
| `tools/dev/check_docs.py` | PASS |
| `tools/dev/check_cases.py --strict --max-gap 108` | PASS（104 个已知缺口 ≤ 108；新夹具已注册，CASES 295 条） |
| `tools/dev/check_bad.py` | PASS（107 个负向用例两侧一致） |
| `tools/dev/backlog_gen.py --check` | PASS（注册数 178→179、合计 275→276，由 `--write` 重生成，手改 0 行） |
| `tests/elf_diff.py rec_inline call_overhead inline_small fib` | 4 项通过 / 0 失败 |
| 冷编不动点 | q1==q2==q3（§4.5） |

全量 `tests/elf_diff.py --allow-known-red`（295 用例）：290 通过 / 4 跳过 /
0 已知红 / 1 例 `sendtimeout` 在 8 路并发负载下的环境性抖动（单独复跑 3/3
通过，该用例测 socket 发送超时，与代码生成无关）。

说明：`docs/06-status.md` 的机器生成区块（selfhost 行数 46192 → 46328 等）会因本轮
`qlmc.qma` +136 行而**真漂移**（`gen_status_doc.py --check --run --tier fast`）。
结构档 `check_status_doc.py` 仍 PASS（区块 ↔ 结果 JSON 一致）。本轮**不重采集**：
v5.60 还有多个并行任务都会改 `qlmc.qma`，每次合并行数都会再变；统一留到 v5.60
集成收口时跑一次 `gen_status_doc.py --run --tier fast`（与 task-64 同一做法）。

## 6. 复跑命令

```bash
# 1) 构建新编译器（基线编译器编补丁后的源码）
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe
# 2) 冷编不动点（q1 -> q2 -> q3，比较 md5）
wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q3.exe
md5sum /tmp/q1.exe /tmp/q2.exe /tmp/q3.exe
# 3) 正确性：新夹具 + 全量差分
python3 tests/qlmc_test.py --qlmc /tmp/q1.exe
python3 tests/elf_diff.py rec_inline
# 4) 失败方向：关掉开关 = 旧路径
wine /tmp/q1.exe build bench/speed/quelmara/b3_recursion.qma --target elf \
     --no-rec-inline -o /tmp/b3_ni   # md5 必须等于基线编译器默认产物
# 5) 性能（同机交替 A/B，min-of-5，两趟）
QLMC=/tmp/q1.exe python3 bench/speed/run.py --langs quelmara \
     --only b3_recursion b77_rec_fib --reps 5
```

## 7. 性能

### 7.1 两趟 min-of-5（同机交替 A/B）

编译器：基线 `build/qlmc.exe` md5 `94e85119` vs 新编译器 md5 `dc5ad52b`。
每趟 7 次交替取 min（b10 40 次）。本机同时有 4 个队友任务在跑，墙钟噪声很大，
下面按"安静窗口"和"并发负载"分开记录，**主要判据是 §7.2 的固定核对照**。

**(a) 安静窗口（loadavg 3.6–4.9，微优化前的 q1c 构建；最终 q1e 只在固定核下测）**

| 项 | 基线 (ms) | 新 (ms) | 加速 | 结论 |
|---|---:|---:|---:|---|
| b3_recursion | 7.93 / 8.20 | 6.55 / 6.73 | **1.21× / 1.22×** | +17.4% / +18.0% |
| b77_rec_fib | 0.711 / 0.709 | 0.597 / 0.608 | **1.19× / 1.17×** | +16.1% / +14.2% |
| b36_call | 8.77 / 9.00 | 8.91 / 9.03 | 0.98 / 1.00× | 产物逐字节相同 = 噪声 |
| b57_pow_mod | 122.3 / 122.3 | 122.0 / 123.6 | 1.00 / 0.99× | 产物逐字节相同 = 噪声 |
| b10_ackermann | 1.11 µs | 1.00 µs | 1.11×（min-of-40） | µs 级噪声，方向为正 |

**(b) 最终构建 q1e、并发负载下（loadavg 6.7–13.9）**

| 项 | 第 1 趟（load 13） | 第 2 趟（load 6.7） |
|---|---:|---:|
| b3_recursion | +6.6% | +10.7% |
| b77_rec_fib | +13.5% | +7.7% |
| b36_call | +1.6%（产物相同） | −11.5%（产物相同！） |
| b57_pow_mod | −0.3%（产物相同） | −0.9%（产物相同） |

**b36 的产物与基线逐字节相同（代码生成完全没变），却在同一轮里测出 −11.5%** ——
这就是本机并发负载下的噪声量级。因此并发窗口里的未固定核墙钟不构成验收依据；
固定核 + 交替 + min-of-15/30（§7.2）与确定性计数（§7.3）才是。

### 7.2 主要判据：固定核交替 A/B（`taskset -c 7`，min-of-15/30）

| 档 | b3 (ms) | 对基线 | b77 (ms) | 对基线 |
|---|---:|---:|---:|---:|
| 基线编译器 | 7.629 | — | 0.698 | — |
| 只展开第一处（`IL_REC_SITES=1`） | 6.514 | **+14.6%** | 0.592 | **+15.2%** |
| 两处各一层（本版 `IL_REC_SITES=2`） | 5.952 | **+22.0%** | 0.537 | **+23.1%** |
| 本版 vs 基线（另一轮独立测量） | 7.832 → 6.241 | **1.255×** | 0.679 → 0.534 | **1.273×** |

### 7.3 硬指标：动态指令/分支计数（`perf stat`，本机负载无关）

| 基准 | 指令 retired | 分支 retired | branch-miss |
|---|---:|---:|---:|
| b3 基线 | 49,980,251 | 10,799,929 | 3,216 |
| b3 本版 | 45,279,130（**−9.4%**） | 7,436,239（**−31.1%**） | 2,820 |
| b77 基线 | 4,576,795 | 986,021 | 1,544 |
| b77 本版 | 4,148,299（**−9.4%**） | 681,843（**−30.9%**） | 1,690 |

分支数正是"每节点 2 次调用 → 平均 ~1.4 次"的量化（递归进入/返回分支消失），
指令数 −9.4% 则对应被省掉的 `call/ret`、实参搬运与序言/尾声。这两个计数
是确定性的（同一产物多次运行不变），可以直接作为"收益不是测量噪声"的硬证据：
即使墙钟在并发负载下漂 ±10%，这组数字也不会变。

## 8. 边界（没做/不做）

1. **只做直接自递归**（同一函数调用自己）。互递归、跨模块递归、间接递归都不做
   （跨模块本来就被 `_inline_v1_shape_ok` 的模块闸挡住）。
2. **只有一层**：展开体里的递归调用保持 `OP_CALL`；不做 gcc 那种多层
   recursive inlining，不做尾调用消除（b3/b77 不是尾递归形状）。
3. **形状闸沿用 v1**：体内含 while/for/defer/match/foreach/parfor/exit/闭包/
   容器字面量/方法调用 → 不内联；返回 f64 / 聚合 / void → 不内联；形参含
   f64/聚合 → 不内联；AST 估算 > 40 → 不内联。深栈那次 `deep(1500)` 之所以
   走的是普通 `OP_CALL` 路径（但输出仍正确），就是因为它的形状不在本条覆盖里
   也无需覆盖。
4. **A64/NEON 不做**：`_cur_arch() != ARCH_X64` 直接短路，A64 产物 14/14 不变。
5. **不改 ABI / 寄存器分配器**：展开复用调用方帧，若撞帧槽上限走既有
   "禁用内联重试"机制（`C_ILNOINL`，自递归内联同样读它）。
6. 代码量代价：命中形状的函数体 ≤ 3 份；76 基准只有 4 项产物变化，
   b3/b77 各 +2.1%（6085→6213B）。
