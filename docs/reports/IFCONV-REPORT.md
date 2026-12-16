# IFCONV-REPORT —— 标量 if-conversion（cmov）+ 归纳变量强度削减

> 任务：`task-38`（标量优化：if-conversion/cmov + 强度削减）。
> 目标锚：`goal-418dd742` 性能追平 C（标量 codegen）。
> 本版实现 **if-conversion/cmov**；**归纳变量强度削减未做**（见 §7）。

## 1. 现状证据：改动前的 `if c { x = a } else { x = b }` 走 jcc

夹具 `tests/ifconv_basic.qma` 的 `choose()` 就是任务书里的形状：

```quelmara
fn choose(c: bool, a: int, b: int) -> int {
    let mut x = -7
    if c { x = a } else { x = b }
    return x
}
```

**改动前编译器**（`build/qlmc_base.exe`，master `8d0f7a9` 的产物）编出的
`--target elf` 反汇编（`tests/ifconv_basic.qma` 的 `choose`）：

```asm
mov    r14, -7            ; x = -7
mov    rax, rbx           ; c
test   rax, rax
je     0x400ce8           ; ← 条件分支（jcc），不是 cmov
mov    r14, r12           ; x = a
jmp    0x400ceb
0x400ce8:
mov    r14, r13           ; x = b
```

即 **`test` + `je` + 两条 `mov` + `jmp`**。旧编译器产物里 `cmov` 出现 **0 次**。

**改动后**（同一函数、同一编译选项）：

```asm
mov    r14, -7            ; x = -7
mov    r8, r12            ; 真值 a
mov    r14, r13           ; x = 假值 b
test   rbx, rbx           ; 条件直接定标志
mov    rdx, r8
cmovne r14, rdx           ; ← 条件传送，无 jcc
```

动的是**控制流**：`je/jmp` 消失，循环/分支密度下降；`ifconv_basic` 里
`cmov*` 从 **0 → 8**。

## 2. 实现（只改 `bootstrap/qlmc/qlmc.qma`）

### 2.1 接入点

`_lower_stmt` 的 `S_IF` 分支只加一行钩子（`_lower_stmt` 帧贴着 416 槽上限，
不能加局部变量）：

```quelmara
if nd.op == S_IF {
    if _ifconv_try(fc, nd) == 1 { return }
    ... 原 lowering ...
}
```

### 2.2 新 IR：`OP_CMOVC`（编号 93，x86-64 专用）

```text
OP_CMOVC  dst = (a <cc> C) ? b : dst     ; dst 读—改—写
          imm = (cc << 32) | (C & 0xFFFFFFFF)   ; cc 是 cmovcc 条件码 0..15
```

发射器 `_emit_cmovc`（独立成函数，避免顶爆 `_emit_ir` 的帧）：

```asm
cmp    a, C          ; 左操作数已在寄存器就直接 cmp，否则装保留暂存 RAX
cmovcc dst, b        ; 真值装保留暂存 RDX
```

- `dst` 在寄存器：`cmp + cmovcc`（2 条）；
- `dst` 在帧槽：`cmp` 定标志 → `mov rax,[slot]`（**不改标志**）→ `cmovcc rax,rdx`
  → `mov [slot],rax`。
- RAX/RDX 是发射器保留、不参与分配的暂存（与 `_emit_csubns` 同一约定）。

**为什么不用"先物化 bool 再 test+cmov"**：首版是通用形状
（`OP_CMOVNZ dst, cond, val`，`test+cmovne`），语义正确但要多
`setcc+movzx+mov+test` 四条指令；实测 **b62 反而慢 13%**。现在把"比较 +
选择"合成一条，条件直接吃 `cmp` 的标志，与 gcc 的 `cmp+cmov` 同形。

### 2.3 形状（失败方向安全：任一条不满足就返回 0，一行 IR 都不发）

```quelmara
if c { x = a } else { x = b }     →  x = c ? a : b
if c { x = x + K }                →  x = c ? x + K : x      （"保护增量"）
```

| 条件 | 要求 |
|---|---|
| 分支体 | then 体恰好**一条** `S_ASSIGN`；有 else 时 else 也恰好一条、目标**同一变量** |
| 目标 | 8 字节 `int` 标量（非 bool/f64/聚合/窄类型/引用），`let mut`（不可变走原路径，诊断逐字不变） |
| 条件 | ① **`<纯 int 表达式> <比较> <int32 字面量>`**（常量在左自动翻转方向；6 种有符号比较）→ `cmp+cmovcc`；② **`bool` 变量**（`if flag {...}`）→ `test+cmovne`（bool 已是 0/1，零成本） |
| 分支值 | **无副作用且不陷入**：字面量、int 变量、`-`/`~`、`+ - * & \| ^ << >> >>>`；**不含** `/` `%`（见 §6）、调用、下标/字段/解引用、`&&`/`||`、f64 |
| 无 else | 只认 `x = x ± K`（"保护增量"，见 §6 的 b26 反例） |
| 目标 | 仅 `_cur_arch() == ARCH_X64`；**AArch64 一行未改**（A64 后端永远见不到 `OP_CMOVC`） |

语义等价性：原代码只执行一条分支；这里把两边的值都算出来再条件传送。两边
都是纯表达式、不读内存、不调用、不会陷入，所以"多算另一边"不可观察、也不
增加故障面；求值顺序调整同样不可观察。

### 2.4 改动清单（`bootstrap/qlmc/qlmc.qma`）

| 位置 | 改动 |
|---|---|
| `const OP_CMOVC = 93` | 新 opcode + 语义注释 |
| `_ifconv_try` / `_ifconv_pure` / `_ifconv_guard_inc` / `_ifconv_lit32` / `_ifconv_lit_val` / `_ifconv_cc` / `_ifconv_inv` | lowering 期形状匹配与降级（新函数，帧都 < 80 槽） |
| `_lower_stmt` | `S_IF` 分支一行钩子 |
| `_cmovcc` | `cmovcc dst,src`（0F 40+cc）编码器 |
| `_emit_cmovc` | 独立发射器 + `_emit_ir` 分派 |
| `_opt_pure` / `_opt_mark` / `_rebuild_temp_ends` / `_alloc_vars` / `_end_local` | 把 `OP_CMOVC` 的 `dst` 记为**读—改—写**（漏了会静默错值：DCE 会删前置定义、分配器会提前回收寄存器） |
| `_op_names_str` | 登记 `CMOVC`（`check_op_names` 判 94 项 / 0..93 逐项对上） |

## 3. 夹具

| 文件 | 作用 |
|---|---|
| `tests/ifconv_basic.qma` | **正形状**：if/else 两端纯表达式、无 else 的保护增量、常量在左（`5 < 7`、`-3 < w`）、条件读目标自身、目标溢出到帧槽、真/假值为变量或复合算术 |
| `tests/ifconv_nomatch.qma` | **负形状**：两变量比较、两端目标不同、分支值含 `/` `%`、无 else 且非保护增量、分支值含调用、条件含 `&&` —— 产物必须逐字节不变 |

两者都登记进 `tests/qlmc_test.py` 的 `CASES`（stage-0 PE vs qlmc PE，stdout +
rc 逐字节比较）：

- `ifconv_basic`：stdout **10 行、与 stage-0 逐字节相同**（`1734/42/99/13/10/123/3/8/130/239/0`，见 §4.1）；
- `ifconv_nomatch`：stdout **2 行、相同**（`200/397`）。

## 4. 判据与证据

### 4.1 新夹具 stdout 与旧编译器逐字节相同

| 夹具 | 旧编译器（基线的行为） | 新编译器 | stdout | rc |
|---|---|---|---|---|
| `ifconv_basic` | `1734 42 99 13 10 123 3 8 130 239 0` | 同左 | 逐字节相同 | 0 / 0 |
| `ifconv_nomatch` | `200 397` | 同左 | 逐字节相同 | 0 / 0 |

### 4.2 正夹具确实生成了 cmov

| 产物 | `cmov*` 指令数（capstone 反汇编） |
|---|---:|
| `tests/ifconv_basic.qma`，**旧**编译器 | **0** |
| `tests/ifconv_basic.qma`，**新**编译器 | **8** |
| `tests/ifconv_nomatch.qma`，新编译器 | **0** |

覆盖的 8 条里包含：`if/else` 两端纯表达式（`choose`，bool 变量条件）、
`if/else` 目标溢出到帧槽（`slot_target`，`cmovl/cmovg` + load/store）、
无 else 的保护增量、常量在左（`5 < 7`）、条件读目标自身（`z < 2`）、
负字面量（`-3 < w` → `cmovg`）。

### 4.3 非匹配产物逐字节不变（x86 A/B）

**负夹具**：`tests/ifconv_nomatch.qma` 的 ELF 产物新旧 sha256 相同
（`b273ec05…7decc2b`）。

**既有夹具 A/B**（`tests/selfhost/*.qma` **118 个**，`--target elf
--no-bounds-check`，旧/新编译器各编一次、sha256 逐字节比较）：

| 结果 | 数量 | 说明 |
|---|---:|---|
| 逐字节相同 | **114 / 118** | 非匹配形状，产物一位不差 |
| 不同 | 4 / 118 | `s3_manyfns`、`s45_aesmain`（经 `std/aes`）、`s88_parfor_twice`、`s92_modind_arg` —— 源码里都有 `if <cmp 字面量> { 单条赋值 }` 形状，**命中即预期变化**；4 个里都能在产物中找到 `cmov*` |
| 无法对照 | 0 | —— |

（`tests/a64_*.qma` 的目标是 `--target arm64`，本任务不改 A64，未纳入
x86 ELF 的逐字节 A/B。）

**76 个基准**里可以逐字节对照的三项（未命中形状 → 产物必须相同）：

| 基准 | 旧/新 ELF sha256 | 是否命中形状 | 说明 |
|---|---|---|---|
| `b62_pred_branch` | **相同** | 否 | 条件 `(i*7+3)%5 < 2` 的左侧含 `%`，按 §2.3 不做 → 产物逐字节不变 |
| `b13_collatz` | **相同** | 否 | 分支值含 `/` → 不做 |
| `b26_maxsub` | **相同** | 否 | `if cur < 0 { cur = 0 }` 不是保护增量 → 不做 |

命中的基准（产物按预期变化，行为由 stdout 校验）：

| 基准 | 旧/新 ELF | 命中形状 | 校验和（stdout 语义值） |
|---|---|---|---|
| `b65_random_walk` | 不同（预期） | 4 处 `if d==K { x = x±1 }` | `x*1e6+y` 两侧一致 |
| `b23_lcs` | 不同（预期） | `if d > 3 { d = d - 4 }` | 一致 |

### 4.4 反汇编：b65 的主循环从 4 个 jcc 变成 4 条 cmove

`bench/speed/quelmara/b65_random_walk.qma`（`--target elf --no-bounds-check`）。

**旧编译器**（每轮 4 条条件分支 + 1 条循环分支）：

```asm
test   rbx, rbx
jne    0x400d1a
add    r12, 1
0x400d1a: cmp rbx, 1
jne    0x400d28
sub    r12, 1
0x400d28: cmp rbx, 2
jne    0x400d36
add    r13, 1
0x400d36: cmp rbx, 3
jne    0x400d44
sub    r13, 1
```

**新编译器**（4 条 `cmove`，**循环里 0 条数据相关分支**）：

```asm
mov    r8, r12
add    r8, 1
test   rbx, rbx
mov    rdx, r8
cmove  r12, rdx        ; d == 0 → x += 1
...
cmp    rbx, 1
cmove  r12, rdx        ; d == 1 → x -= 1
...
cmove  r13, rdx        ; d == 2 → y += 1
...
cmove  r13, rdx        ; d == 3 → y -= 1
```

## 5. 性能（min-of-5，进程内 `now_ns`，与 bench 框架同口径）

本机：Xeon D-1581 @1.80GHz，同时有其它 agent 在跑门禁；下表是**旧/新编译器
交替各跑 5 轮取最小**（`--target elf --no-bounds-check`）。

| 基准 | 旧编译器 (ns) | 新编译器 (ns) | 变化 | 是否命中 |
|---|---:|---:|---:|---|
| **`b65_random_walk`** | **7,928,853** | **6,793,241** | **−14.3%（快 16.7%）** | 是 |
| `b23_lcs` | 3,310,658 | 3,300,621 | −0.3%（噪声内） | 是 |
| `b62_pred_branch` | — | — | 产物逐字节相同，无差 | 否 |
| `b13_collatz` | — | — | 产物逐字节相同，无差 | 否 |
| `b26_maxsub` | — | — | 产物逐字节相同，无差 | 否 |

**验收判据**：`b62/b65/b13` 至少一项 min-of-5 ≥ 2% 提速 —— **b65 快 16.7%，
成立**（三选一即达标）。b62/b13 的产物逐字节未变，没有回归面。

> `b65` 的加速来源：主循环 4 个 `jne` 变成 4 条 `cmove`（§4.4）。虽然新循环
> **指令数更多**（每处保护增量多 2 条），但循环里只剩 1 条分支（回边），
> 分支密度从 5 条/轮降到 1 条/轮 —— 本机实测稳定快 14%~17%。

## 6. 开发中踩到的坑（都已被判据钉住）

1. **通用形状（物化 bool + `test+cmov`）是净损失**：语义正确、b62 的 `cmov`
   也确实生成了，但每轮多 4~6 条指令，实测 b62 **慢 13%**。改成
   "比较 + 选择"合成一条 `OP_CMOVC` 后回到与 gcc 同形（`cmp+cmovcc`）。
2. **b13（`n%2==0 ? n/2 : 3n+1`）慢 61%**：两边都含除法，`_lower_expr` 会
   给每个 `/`/`%` 先发"除数零守卫"（`test/je/jmp`），且两边值的活跃区间把
   条件顶到帧槽。**结论：分支值含 `/`、`%` 一律不转换**（`_ifconv_pure` 白名单）。
3. **b26（`if cur < 0 { cur = 0 }`）慢 14%**：这种"偶尔清零"的形态原分支
   几乎从不失败、代价≈0；无条件求值 + cmov 反而每轮多一条常量装载。
   **结论：无 else 只认 `x = x ± 字面量` 的"保护增量"**。
4. **`OP_CMOVC` 的 dst 是读—改—写**：`_opt_mark` / `_rebuild_temp_ends` /
   `_alloc_vars` 三处都要把 dst 记成"被读"，否则 DCE 会删掉前置的假值定义、
   分配器会在条件传送前回收 dst 的寄存器 —— 两者都是**静默错值**。
5. **真值不能用 `_lower_expr` 降**：正常赋值路径（`_lower_into_raw` →
   `_emit_bin`）对 `/`、`%` **不发**零守卫，而 `_lower_expr` 会发。if-conversion
   的真值必须走 `_lower_into`，否则凭空多一条守卫（坑 2 的放大器）。

## 7. 未做 / 边界（如实记录）

1. **归纳变量强度削减（b62 每轮 `imul`）未做**：任务书把它列为可选项
   （"同判据，独立提交"）。本版只交付 if-conversion。b62 的 1.80× 差距里，
   除分支外还有：`i*7` 每轮 `imul`（缺归纳变量）、`% 5` 的**常量除数零守卫**
   （`mov r8d,5; test r8,r8; je; jmp` 每轮 4 条，属另一处可优化点，且改动会
   波及所有 `x % 常量` 的产物，未在本任务内动）、以及 `i*7+3` 的常量折叠。
2. **条件形状有限**：只认"比较 + int32 字面量"；两个变量相比、`&&`/`||`、
   函数调用条件都不转换（`else if` 链也不转换 —— else 体是 `S_IF` 不是
   `S_ASSIGN`）。
3. **AArch64 未做**：`_cur_arch() != ARCH_X64` 直接返回 0，A64 产物逐字节不变。
4. **测量口径**：本机是共享开发机（其它 agent 同时在跑编译/门禁），
   `b65` 的 −13.7%/−15.9% 是交替 5 轮最小值，方向与幅度都稳定；`b62`/`b13`
   ±1% 属噪声。全量 76 项性能门的正式数字要等 Lead 的 bench 门禁（本报告
   只对命中/未命中的代表项做了 min-of-5 对照）。
5. **本工作树已跑的门禁**（Lead 合并后仍应统一跑全量）：
   - `tools/dev/check_op_names.py`：PASS（94 项，0..93 逐项对上，`CMOVC` 已登记）；
   - `tools/dev/check_cases.py --strict --max-gap 108`：RATCHET PASS（108 <= 108，
     新夹具已进 CASES，未新增缺口）；
   - `tools/dev/check_docs.py`：PASS（729 个 Markdown，无过期断言/数字单一来源）；
   - `tools/dev/check_frame_slots.py`：PASS（`_lower_stmt` 358 槽、
     `_emit_ir` 244 槽、`_emit_cmovc` 46 槽、`_ifconv_try` 72 槽，均远低于 416）；
   - `tools/dev/check_bad.py`：PASS（107 个负向用例全部在两侧按预期编不过，
     41 个两侧正文逐字相同，0 个已知单侧分叉）；
   - 自举不动点：`new` 编自己 → `new3`，`sha256(new2) == sha256(new3)` 成立
     （`sha256 197218e9…`）；
   - 夹具差分：`ifconv_basic` / `ifconv_nomatch` 的 stage-0 PE vs qlmc PE
     stdout + rc 逐字节相同。
6. **未跑（交给 Lead 合并后统一跑）**：`tests/qlmc_test.py` 全量（数小时）、
   `tests/elf_diff.py` 全量（268 例）、`bench/speed/run.py` 76 项全量性能门禁、
   `tests/bootstrap_test.py --strict` 全链（本树只做了 `stage-2 == stage-3`
   的单点不动点）。
