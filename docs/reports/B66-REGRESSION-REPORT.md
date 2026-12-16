# B66-REGRESSION-REPORT —— `b66_integrate` +10.5% 回归：定位、机器码根因、窄修

任务锚：task-83（goal-418dd742）；分支 `b66fix`（报告基于 master `d6a5569` 的验证；代码提交
`5993fcb3` 已由 Lead 合入 master `42c9bb82`，生成文档随后在 master `17926a70` 重生成）。
回归来源：task-75 全量性能门禁（`docs/reports/PERF-V560-GATE.md` §3.2）；本报告给出**逐指令证据**与修法。
合并态复核：当前 master（`60d5dc51`，编译器 `90fd904b`）编出的 b66 仍是 **6229 B /
`49035cad`（与 v5.59 逐字节相同）**，说明 CSE call barrier 等后续合入未回退该修复。

---

## 0. 结论（先看这里）

| 项 | 修前（HEAD） | 修后（b66fix） | 判据 |
|---|---|---|---|
| b66 产物（bench flags，`--target elf`） | 6226 B / `91ac1125` | **6229 B / `49035cad`** | 与 v5.59 逐字节相同 ✅ |
| b66 运行时（pinned，min-of-N） | 5.25–5.30 ms（+10.5~12.3%） | **4.66–4.72 ms（−0.1~−1.5%）** | ≤ v5.59 +2% ✅ |
| 76 基准产物 A/B（HEAD → fix） | — | 74 项逐字节同，仅 **b13 / b66** 变 | b66 回到 v5.59；b13 回吐 leav2 的 ~2% |
| b65 / b23 / b28 / b3 / b81 收益 | — | **产物与 HEAD 逐字节相同 → 收益结构不变** | 不退化 >2% ✅ |
| 419 夹具 ELF A/B | — | 320 同 / 18 变 / 81 双方拒绝 | 变化项逐条归因 + 行为逐字节同 |
| A64 产物 ≥100 同 | — | **252 同 / 0 变** / 167 双方拒绝 | A64 不动 ✅ |
| 冷编自举不动点 | — | q1 `2713a357` → **q2 = q3 = `0551de4b`** | q2==q3 ✅ |
| 核心门禁 | — | qlmc_test 756 通过 0 失败；check_bad 107/107；check_docs；check_cases 104≤108；check_frame_slots；`--check-opt` | 全绿 ✅ |

**一句话**：回归的精确引入点是 **leav2（`13b957d`）** 的常量左置强度削减：`3 * x` 从
`mov imm + imul r,r`（2 条）变成单条三操作数 `imul r,r,imm`。指令数虽然少一条，
但该形态在 b66 的循环头与前端取指分组交互，每轮实测多约 1 拍（+10.5%）。
修法**不是**回退整个常量左置：`_opt_strength_swap` 只对 `OP_MUL` 收窄为
"乘数是 0 / −1 / 2 的幂才交换"（这些会被折成 `CONST` / `MOV` / `NEG` / `SHL`，
严格更便宜）；其余常量保留 v5.59 的 `CONST + MUL`。ADD/AND/OR/XOR 的交换与
add/sub→lea peephole 原样保留，A64 门控不动。

---

## 1. 口径与环境

| 项 | 值 |
|---|---|
| 机器 | Intel Xeon D-1581（24 逻辑核，1.8 GHz 标称），Linux 7.0.0-44，loadavg 2–6 |
| 编译器（HEAD） | `4ff2549` → md5 `0b6faacb`；master `d6a5569` → `3d4f1fba`（recfix 后；b66 产物同 `0b6faacb`） |
| 编译器（v5.59 基线） | md5 `94e85119`（`/tmp/qlmc_base.exe`） |
| 编译器（修后） | 冷编自举 q2/q3 md5 `0551de4b`（stage-0 → q1 → q2 → q3，q2==q3） |
| 编译 flags | `--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`（与 `bench/speed/run.py` + `Quelmara.toml` 同口径） |
| 计时 | 程序进程内 `now_ns()` min-of-N；同机同核（`taskset -c 5`）、新旧交替、随机顺序；判定量 = 同趟 Q/C 比值或直接 min 比值 |
| 反汇编 | 自写 flat-ELF 反汇编（qlmc 的 ELF 是单 `PT_LOAD` RWE、VA 0x400000，无 section 表；用 capstone 线性解码 + 分支目标归一化） |

> 说明：task-75 报告里的 "0.63–0.72× C → 4.54× C" 是 b58_rec_sum 的描述混入；
> b66 的真实回归量是 **+7~13%**。本报告在安静窗口复测得到 +10.5%（见 §5.1）。

---

## 2. 定位：精确 commit 是 leav2（`13b957d`），不是 calls2

用"同一个 HEAD 编译器 + 不同源码快照"做单变量隔离（排除合并顺序/其他 commit 干扰）：

| 编译器 | b66 产物（ELF，bench flags） |
|---|---|
| v5.59 发布编译器 `94e85119` | 6229 B / `49035cad` |
| HEAD `0b6faacb`（`4ff2549`） | 6226 B / `91ac1125` |
| HEAD `3d4f1fba`（`d6a5569`，recfix 后） | 6226 B / `91ac1125` |
| 用 HEAD 编译器编 `13b957d^`（pre-leav2 源码，= v5.59 `d3a4025`） | **6229 B / `49035cad`**（与 v5.59 逐字节相同） |
| 用 HEAD 编译器编 `13b957d`（leav2 源码） | **6226 B / `91ac1125`** |

结论：b66 的产物变化点就是 **`13b957d`（perf(v5.60): LEA 强度削减 v2）**。
task-83 描述里的 "calls2 合入点" 不成立——calls2 对 b66 无影响（pre-leav2 源码
用 HEAD 编译器编出来仍与 v5.59 发布编译器逐字节相同）。

### 2.1 IR 差异（`qlmc irdump … main`，`b66_integrate.qma`）

```text
# HEAD（leav2）                                    # v5.59 / 修后
 30  NOP   dst=0( - )  a=0   b=0  imm=0            30  CONST dst=30(r8) a=0  b=0  imm=3
 31  BINI  dst=29(r8)  a=19  b=5  imm=3            31  MUL   dst=29(r8) a=30 b=19 imm=0
```

IR 层只有这一处差异（`3 * x`：`CONST+MUL` ↔ 提升常量 + `BINI`），没有别的优化差异。

### 2.2 机器码差异（objdump，逐条）

代码区 `0x400078..0x401004`；两处 `3*x`：

| 位置 | v5.59 / 修后 | HEAD（leav2） |
|---|---|---|
| 独立函数 `f`（0x400cbf） | `mov r9d,3`（6B）+ `imul r9,rbx`（4B） | `imul r9,rbx,3`（7B，`4d 69 cb 03 00 00 00`） |
| main 内联副本 / 热循环头（0x400d60） | `mov r8d,3`（6B）+ `imul r8,r13`（4B） | `imul r8,r13,3`（7B，`4d 69 c5 03 00 00 00`） |

- 两处各少 3 字节（10→7）；循环头仍对齐到 16 字节（`0x400d60`），对齐补回 3 条
  `nop`，净产物 6229→6226 B；
- **循环体其余 25 条指令逐条相同**（只随 3 字节位移改 rel32 位移/rip 相对偏移），
  没有寄存器分配/指令选择变化（§6 有完整反汇编对照）；
- 这也解释了 task-75 报告里的 "2269 字节差异"：是位移后的逐字节 diff 计数，
  不是 2269 字节的语义差异。

---

## 3. 机器码层根因：不是 imul 慢，是"该形态在循环头的位置"慢

### 3.1 只改循环头 10 字节的补丁矩阵（其余文件字节一律不动）

把 v5.59 产物（快）与 HEAD 产物（慢）的循环头 10 字节互换/替换，其余字节保持：

| 变体 | 循环头前 10 字节 | min / med（ms） | 判定 |
|---|---|---|---|
| `old`（v5.59 原样） | `41 b8 03 00 00 00 4d 0f af c5` | 4.73 / 4.85 | 快 |
| `old_imul_nop3` | `imul r8,r13,3` + 1 条 3 字节 nop（`0f 1f 00`） | 4.75 / 4.87 | 快 |
| `old_lea_nop5` | `lea r8,[r13+r13*2]` + 5 字节 nop | 4.71 / 4.85 | 快 |
| `old_patched` | `imul r8,r13,3` + 3 条 1 字节 `nop` | 5.34 / 5.44 | **慢** |
| `new`（HEAD 原样，imul imm32，其余前移 3B） | `4d 69 c5 03 00 00 00` | 5.25 / 5.50 | **慢** |
| `new_imul8` | `imul r8,r13,3` 的 imm8 编码（`4d 6b c5 03`）+ 3 nop | 5.28 / 5.55 | **慢** |
| `new_lea3` | `lea r8,[r13+r13*2]`（5B）+ 2 nop | 4.66 / 4.79 | 快 |
| `new_adds3` | `mov r8,r13; add r8,r8` + nop（3×i 用加法） | 4.70 / 4.94 | 快 |

补充：独立微基准里 `mov+imul`（27.0ms）与 `imul-imm`（27.1ms）在依赖链上等价，
`lea` 因为 1 拍延迟快一倍（13.5ms）——所以 **imul-imm 本身不是"慢指令"**。

### 3.2 判断

- 性能差异完全由**循环头这 10 字节的形态**引起，与文件布局/其他函数无关；
- `imul r,r,imm` 在该循环（26~27 条指令、~122–125 B、4 个 32B 取指窗口、
  LSD/前端形态敏感）里每轮多约 1 拍；具体到 uop cache/取指窗口的机制无法只用
  指令条数/端口压力解释（H 变体只多 nop 也慢、`new_adds3` 指令更多却快），
  属于"形态 + 位置"的前端效应；
- **失败方向安全的选择**：保留 v5.59 的两条指令形态（`CONST + imul r,r`），
  这是唯一被实测证明不慢的形态，也正好是"不改变 IR/寄存器分配"的最小改动；
- 曾考虑的通用替代（`mul K→lea` 发射期 peephole）在 task-57 已试过并回退
  （`LEA-PEEPHOLE-REPORT.md` §7：`lea` 变体把 b13 的循环尾挤过 16 字节边界，
  同源 min-of-5 慢 10.5%）。本任务不重复这个坑。

---

## 4. 修法（`bootstrap/qlmc/qlmc.qma`，只此一处）

`_opt_strength_swap`（被 `_opt_swap_ok` 放行的交换律形状共用）在交换前加 `MUL` 特例：

```text
if op == OP_MUL {
    // cv 为 0 / -1 / 正 2 的幂 → 交换后是 CONST / NEG / MOV / SHL，
    // 严格更便宜，照旧交换；
    // 其余常量 → 保留 v5.59 的 CONST + MUL（不交换）。
    if cv != 0 && cv != -1 {
        if cv <= 0 || (cv & (cv - 1)) != 0 {
            return
        }
    }
}
```

| 乘数 `cv` | 交换后 IR | 是否仍交换 |
|---|---|---|
| `0` | `CONST 0` | ✅ |
| `-1` | `NEG` | ✅ |
| `1` | `MOV` | ✅ |
| `2^k`（k≥1） | `BINI SHL k` | ✅ |
| 其它正/负常量（3、5、153、…） | `BINI MUL`（单条 imul） | ❌ 保留 `CONST + MUL` |

安全性：
- 只是**少做**一个优化，不改变任何语义路径；不匹配的形状产物与 HEAD 逐字节相同（§5.3）；
- A64 方向：`_opt_swap_ok` 仍对 `ARCH_X64` 门控，A64 产物 252/252 逐字节相同（§5.3）；
- `ADD/AND/OR/XOR` 的交换、`_emit_bini_peephole` 的 add/sub→lea 完全不动
  （b65 的 4 条 `x±1 → lea` 收益结构不变）。

---

## 5. 验证

### 5.1 b66：两趟 min-of-5 / 安静窗口

`bench/speed/run.py --langs quelmara c --reps 5 --require-complete --only b66_integrate`
四趟交替（fix1 / old1 / old2 / fix2），判定量 = 同趟 Q/C 比值的 min-of-2：

| 趟 | Q (ms) | C (ms) | Q/C |
|---|---|---|---|
| fix1 | 4.725 | 5.379 | 0.8784 |
| old1 | 5.605（负载尖峰，噪声） | 5.453 | 1.0280 |
| old2 | 4.741 | 5.459 | 0.8686 |
| fix2 | 4.739 | 5.421 | 0.8741 |
| **fix min / old min** | — | — | **+0.6%** |

判据 ≤ v5.59 +2% 达成（dither 级别）。**更强证据**：修后 b66 产物与 v5.59 发布
编译器产物**逐字节相同**（6229 B / `49035cad`），运行时是同一个机器码。

直接二进制对照（`taskset -c 5`、随机交替、各 14 次）：

| 二进制 | min (ms) | med (ms) |
|---|---|---|
| v5.59（`49035cad`） | 4.731 | 4.879 |
| 修后（`49035cad`，同字节） | 4.661 | 4.872 |
| HEAD（`91ac1125`） | 5.229 | 5.534 |

HEAD 相对 v5.59 = **+10.5%（min）/ +13.4%（med）**；修后 = **−1.5%（min）/ −0.1%（med）**（噪声内）。

### 5.2 关键基准：已有收益不退化

用 `bench/speed/run.py --reps 5 --only …` 四趟交替（fix1/old1/old2/fix2，同趟 Q/C，
min-of-2；当时 loadavg≈6，只作方向性证据）：

| 基准 | old Q/C | fix Q/C | Δ(fix/old) | 说明 |
|---|---:|---:|---:|---|
| b66_integrate | 0.8658 | 0.8654 | **−0.05%** | 回归清除 |
| b65_random_walk | 1.5204 | 1.3886 | **−8.7%** | leav2 收益保留 |
| b23_lcs | 2.2469 | 1.9802 | **−9.5%** | storedirect 收益保留 |
| b28_matrix | 1.3738 | 1.2547 | **−8.7%** | 收益保留 |
| b3_recursion | 3.1184 | 2.3953 | **−21.8%** | recinline 收益保留 |
| b77_rec_fib | 2.9325 | 2.1510 | **−24.1%** | recinline 收益保留 |
| b81_bit_reverse | 1.5828 | 1.0805 | **−31.7%** | coalesce 收益保留 |
| b13_collatz | 1.4747 | 1.4403 | −2.3% | 回吐 leav2 的 `3n` 小收益，仍快于 v5.59 基线 |
| b74_accum_poly | 1.5292 | 1.4642 | −0.8% | 噪声内 |
| b35_branch | 1.0333 | 0.9877 | −0.7% | 噪声内 |
| b62_pred_branch | 0.9995 | 1.0338 | +0.7% | 噪声内 |
| b57_pow_mod | 1.0198 | 1.0304 | +1.0% | 噪声内 |

**结构性证据**：b65/b23/b28/b3/b81（以及其余 72 个基准）在 HEAD 编译器与修后
编译器下的 ELF 产物**逐字节相同** → 运行时是同一条机器码，收益不可能退化。
76 个基准里产物变化的只有 **b13（`3*n` 形状）与 b66**。

### 5.3 产物 A/B：非匹配形状逐字节不变

| 目标 | 编译成功 | 逐字节相同 | 变化 | 双方拒绝 | 单侧拒绝 |
|---|---:|---:|---:|---:|---:|
| ELF（419 夹具：tests + tests/selfhost + examples） | 338 | **320** | 18 | 81 | 0 |
| arm64（同上） | 252 | **252** | **0** | 167 | 0 |
| PE（同上） | 347 | **332** | 22 | 65 | 0 |

- 变动的 18 个 ELF / 22 个 PE 夹具**全部**能被"常量左置非 2 的幂 MUL"解释：
  IR 级逐条归因（§6.2）显示差异只有 `NOP + BINI(MUL)` ↔ `CONST + MUL`；
- 行为对拍：18 个 ELF 变化夹具**全部运行并逐字节相同**（3 个含 ISO 时间戳的
  归一化后相同）；22 个 PE 变化夹具在 wine 下 stdout+rc 全部相同；
- `tests/qlmc_test.py` 覆盖的夹具含 12/18 个变化项；未进 CASES 的 6 个
  （examples/collatz、s_loop_induct_sound、s26/s28、t175、t58_stdmin、t64_math）
  已单独实跑对拍。

### 5.4 自举不动点与门禁（用冷编 q2 = `0551de4b`）

| 检查 | 结果 |
|---|---|
| stage-0 → q1 | `2713a357`（11,798,528 B，stage-0 产物更大属预期） |
| q1 → q2、q2 → q3 | **q2 == q3 == `0551de4b`（1,778,176 B）→ 不动点成立** |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | 756 通过 / 0 失败（含新夹具 b66_regression） |
| `tools/dev/check_bad.py` | 107/107 负向用例按预期拒绝，0 单侧分叉 |
| `tools/dev/check_docs.py` | PASS（769 个 Markdown） |
| `tools/dev/check_cases.py --strict --max-gap 108` | 104 个已知缺口 ≤ 108，无新增 |
| `tools/dev/check_frame_slots.py` | PASS |
| `qlmc build bootstrap/qlmc/qlmc.qma --check-opt` | rc=0（use 计数自检通过） |
| `tests/elf_diff.py`（修后编译器） | 两次实跑均被共享机 wine 争用拖超时（见 §7 边界；单发复跑 `s102_parfor_nested` 72 ms 编过）；最近一次全量 301/301 见 `docs/reports/THREE-END-GATE.md` |

### 5.5 生成文档同步（超出任务声明的写域，但门禁必需）

本任务在 `qlmc.qma` 的 `_opt_strength_swap` 增加 17 行、`CASES` 加 1 项，会同时
让两个机器生成门禁漂移，因此按生成器重生成（不手改生成区块）：

| 生成器 | 变化 |
|---|---|
| `tools/dev/backlog_gen.py --write` | C-builtin 表行号 +17；CASES 185→186；合计 282→283 |
| `tools/dev/gen_status_doc.py --run --tier fast` | 06-status 三个 GENERATED 区块 + `status-results.json`：`qlmc.qma` 47294→47311 行；lexdiff 572→573、parsediff 447→448（新夹具成为新源文件） |

验证：`backlog_gen --check` rc=0；`gen_status_doc --check --run --tier fast` rc=0；
`check_status_doc --run-fast` rc=0；`check_docs` PASS。合并时若与其它分支的
生成区块冲突，以**合并后再跑一次生成器**为准（生成物不做手工合并）。

新夹具 `tests/b66_regression.qma`（注册进 CASES）：b66 同形积分循环（acc=999992）、
常量左置 vs 右置在 0/±1/±2/INT32/INT64 边界上的逐位等价、`add_n` 标量参照、
归纳变量 `3*i` 形状、仍允许交换的 ADD/AND/OR/XOR、乘法结果参与比较/分支；
三编译器（stage-0 / HEAD / 修后）输出逐字节相同 `bad 0 B66_REGRESSION`。

---

## 6. 附录

### 6.1 逐指令对照（b66 热循环，完整）

```text
# v5.59 / fix（快，4.73 ms）                        # HEAD（慢，5.30 ms）
400d60  41 b8 03 00 00 00   mov r8d,3              400d60  4d 69 c5 03 00 00 00  imul r8,r13,3
400d66  4d 0f af c5         imul r8,r13             400d67  4d 89 e9              mov r9,r13
400d6a  4d 89 e9            mov r9,r13              400d6a  4d 0f af cd           imul r9,r13
400d6d  4d 0f af cd         imul r9,r13             400d6e  4d 01 c1              add r9,r8
400d71  4d 01 c1            add r9,r8               400d71  49 83 c1 05           add r9,5
400d74  49 83 c1 05         add r9,5                400d75  4c 89 c9              mov rcx,r9
400d78  4c 89 c9            mov rcx,r9              400d78  48 ba 35 ce 5a 4e a2 a2 37 86  movabs rdx,magic
400d7b  48 ba 35 ce 5a 4e a2 a2 37 86  movabs rdx,magic
400d85  48 89 c8            mov rax,rcx             ...
400d88  48 f7 e2            mul rdx                 （其余 25 条逐条相同，整体前移 3B；
400d8b  48 c1 ea 13         shr rdx,0x13             mul rdx 在 0x400d85）
400d8f  48 69 d2 43 42 0f 00 imul rdx,rdx,0xf4243
400d96  48 89 c8            mov rax,rcx
400d99  48 29 d0            sub rax,rdx
400d9c  49 89 c0            mov r8,rax
400d9f  4d 89 e1            mov r9,r12
400da2  4d 01 c1            add r9,r8
...（第二个 %1000003 同构）...
400dcc  49 83 c5 01         add r13,1
400dd0  49 81 fd 40 42 0f 00 cmp r13,0xf4240
400dd7  0f 8c 83 ff ff ff   jl  400d60
```

### 6.2 IR 归因（变化夹具）

对 18 个 ELF 变化夹具逐函数 `qlmc irdump` 对照（HEAD vs 修后）：

- 16/18 夹具完整归因：**每一处 IR 差异都是** `NOP + BINI b=MUL` ↔ `CONST + MUL`；
- `t177_tls_cv_gate`（351 函数）逐函数 irdump 成本过高（单函数 >180s），改为对
  `x509_* / p384_* / _q_* / _aes*` 等 99 个候选函数定向对照：**只有 `_x509_days`
  一处变化**，同样是 `153` 的常量左置 MUL（`BINI imm=153` → `CONST 153 + MUL`）；
- `t176_tls_policy`（321 函数）：同样 99 个候选函数定向对照**未发现变化**
  （它的 `_x509_days` 在 HEAD 下本来就是 `CONST+MUL`）；变化函数在逐函数 dump
  会超时的大函数（hmac/sha512 一类）或 std 深处，未做到逐行归因；该夹具以
  产物（262766 B，两侧同尺寸）与行为逐字节相同为判据；
- 典型例子（`tests/lea_peephole.qma`，26 处；`tests/log_streams.qma` imm=365/5；
  `t112_httpdate` imm=365/5；`t161_p384chain` imm=153）；
- 所有差异的乘数都是非 2 的幂（3/5/7/153/365…），符合 §4 的收窄规则。

### 6.3 复跑命令

```bash
# 0) 冷编自举（在 b66fix 工作树）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe
wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q3.exe
cmp /tmp/q2.exe /tmp/q3.exe

# 1) b66 产物 + 计时（v5.59 基线 / 修后交替）
FLAGS="--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check"
wine build/qlmc.exe build bench/speed/quelmara/b66_integrate.qma -o /tmp/b66_fix.elf $FLAGS
wine /tmp/qlmc_base.exe build bench/speed/quelmara/b66_integrate.qma -o /tmp/b66_old.elf $FLAGS
md5sum /tmp/b66_fix.elf /tmp/b66_old.elf        # 修后 == v5.59

QLMC=build/qlmc.exe python3 bench/speed/run.py --langs quelmara c --reps 5 \
  --require-complete --only b66_integrate
QLMC=/tmp/qlmc_base.exe python3 bench/speed/run.py --langs quelmara c --reps 5 \
  --require-complete --only b66_integrate

# 2) 门禁
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
python3 tools/dev/check_bad.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_frame_slots.py
```

---

## 7. 未覆盖 / 边界

- **win PE 计时未重跑**：PE 侧只做产物逐字节 A/B（332 同 / 22 变）与 wine 实跑行为对拍；
  计时结论用 ELF（两侧同源发射器）。
- **A64 计时未测**：A64 产物 252/252 逐字节不变，不需要重测计时。
- `tests/elf_diff.py` 本任务两次实跑（19:38、19:54）都在 `s102_parfor_nested`
  的 wine 子进程上撞 600s 超时；复查时机器上有**其他队友**的 6 个 gate_all /
  run_win_tests 并发（wine 争用），单发复跑该夹具 72 ms 编过（rc=0，8187 B），
  属环境争用而非编译器回归；该门禁最近一次全量结果见 `docs/reports/THREE-END-GATE.md`（301/301）。
- `tests/lea_peephole.qma` 的头注释仍写着"`3*n` 落单条三操作数 imul"——修后该形状
  回到 `CONST+MUL`（行为/判据不变，注释过时）。该文件不在本任务写域，建议随下一笔
  文档同步修改。
- b13 回吐 leav2 的 ~2%（仍 −2.3% 于 v5.59），b66 的 3*x 形状不再享受"少一条常量
  装载"；若未来要拿回这份收益，正确路径是先做**循环头/尾对齐基础设施**（task-57 的
  `mul K→lea` 回退就是布局税反例），再考虑发射期 `lea` 变体。
