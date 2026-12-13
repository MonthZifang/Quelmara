# qlmc AArch64 发射层（P4）分阶段方案

> 基线：worktree `/root/Quelmara/wt-p4`，分支 `p4`，HEAD `5f5ac07`，VERSION `5.13.0`。
> `bootstrap/qlmc/qlmc.qma` 共 **33,170 行 / 716 个函数**（本文行号均指该文件，除非另注）。
> 范围：**P4 + P5 的发射层**（qlmc 产 AArch64 产物 → 全量 → 自举）；**不含 P6 JNI**（旧估 15–25 人日不重估）。
> 本文只做方案与实测评估，不含实现；未改代码、未改 `VERSION` / `qlm_cli.py` 的版本常量、未冷编。

---

## 0. 一页结论

| 问题 | 结论 | 关键证据 |
|---|---|---|
| qlmc 后端是什么形状 | **单 ISA（x86-64）+ 多容器（PE / ELF64 / Mach-O 骨架）**；`_emit_ir` 把 IR 直接发成 x86 字节，`build_pe` / `build_elf` 只换外层容器 | `:17277`、`:31404`、`:31456`、`:31312`；`:31276` 注释明确「机器码本身（x86-64）是同一套」 |
| IR 是否目标无关 | **语义层基本无关，操作层不是**：91 个 `OP_*` 中约 30 个携带 x86 ABI/寻址/条件码语义；lowering 3,405 行约 80–90% 可复用，但 A64 仍要重解释约 1/3 opcode | `:6236-6461`、`:6857`、`:17277` |
| x86 硬编码量级 | **约 6.5k–7.5k 行**（编码原语 523 + 发射 2,533 + 运行库 3,592 + 网络 ABI 约 0.5k + 容器 186），占 33k 行的 20–23%；含 x86 寄存器名的行 775 行 | `:5713-6235`、`:17207-18386`、`:18699-30765`；统计见 §1.3 |
| 416/416 会不会挡路 | **不会挡，但不能塞进 `_emit_ir`**；在 `_emit_fn` 的循环处按 arch 分派，A64 发射器独立成函数族，各自吃 416 槽预算；`_lower_builtin` 用现成的 `-2` 委托模式 | `:18673`、`:6642`、`:22340-22360`、`docs/06-status.md:4698` |
| 自举怎么跨 | **交叉自举**：x86 qlmc 编出 A64 qlmc → qemu 跑 → A64 qlmc 再编自己 → 逐字节比对；但**前置条件是 qlmc 先能编成 Linux ELF**，今天做不到（自己的文件 IO 走 Win32 `@ffi`） | `:31590`、`:31608`、`:17269`、`:18108`、`tests/elf_diff.py:22` |
| 修正工作量 | **最小可用（hello/fib）12–17 人日；产品级（全量+网络+自举）44–68 人日**（中位约 54）。旧 P4+P5 的 20–33 人日，中位约 26.5，偏乐观约 2 倍 | §5 |

**一句话**：qlmc 不是「没有后端」，而是「**只有一个 ISA 后端**」。容器层、IR、优化器、分配器都能复用；真正要新写的是 **A64 指令编码 + IR→A64 发射 + A64 运行库 + A64 syscall/ABI + 宿主层可移植性**。最后一项是旧估算里完全没算的隐藏前提。

---

## 1. qlmc 后端现状（实测）

### 1.1 形状：`IR → _emit_ir(x86 字节) → 容器`

```
源 .qma
  → lex / parse（目标无关）
  → _lower_*  → 线性 IR（Ir{op,dst,a,b,imm}，91 个 OP_*，:6236-6461）
  → _opt      （目标无关；寄存器分配前的优化）
  → _alloc    （x86 池：变量 RBX/R12-R15，ELF 下 5 个；临时 R8-R11；跨调用溢出到帧槽）
  → _emit_fn  （x86 序言/尾声 + 逐条 _emit_ir，:18597）
  → _emit_ir  （1,110 行，按 opcode 发 x86 机器码，:17277-18386）
  → build_pe / build_elf / build_macho（只换容器，:31456 / :31404 / :31312）
```

任务描述里的 `_emit_ir → _emit_x86 → PE 写出` 需要校正两点：

- **没有 `_emit_x86` 这个函数**。`_emit_ir` 本身就是 x86 发射器，另有 17 个 `_emit_*` 辅助函数（`_emit_binop` / `_emit_f64` / `_emit_xmm` / `_emit_syscall` / `_emit_jcc` 等，合计 2,533 行，:16658-18386）。
- **没有 `_emit_pe`**。PE 写出叫 `build_pe`（:31456，134 行），ELF 写出叫 `build_elf`（:31404，52 行），Mach-O 是 `build_macho`（:31312，79 行，目标被明确拒绝 :32674）。

**容器层已经参数化，ISA 层没有。** `build_elf` 的注释把边界写得很清楚：*「两种容器格式的头完全不同，而机器码本身（x86-64）是同一套。所以 `_emit_fn` / 优化器 / 分配器全部共用，只有外层容器 + 运行库的 syscall 版本按平台分叉」*（:31276-31286）。这句话就是 A64 工作量的分界线：**容器可复用，运行库和 ISA 不可复用**。

目标开关只有容器维度：

- `SW_TARGET`（:1198）、`_cur_target()`（:7255）、`_set_target()`（:7260）；
- CLI `--target pe|elf|macho`（:32638-32650），`--target elf` 与 `linux` 等价（:32639）；
- `target_arch()` 内建本该返回架构，但 lowering **硬编码返回 1**（:23405-23411），注释还写着「qlmc 只产 x86-64 PE，所以恒为 1」（:22733-22740）。这是 A64 必须改的第一处 compile-time 语义。

### 1.2 IR 是不是目标无关的？

**结论：语义层是，操作层不是。** 不能简单说「IR 无关，所以只写 IR→A64 + ELF 写出」——那会漏掉运行库、ABI 和 syscall；也不能说「要重构」——lowering 不需要重写。

91 个 `OP_*`（:6236-6461）里，约 30 个携带 x86 形状，分五类：

| 类别 | opcode（行号） | 耦合点 |
|---|---|---|
| 调用/帧 ABI（8） | `OP_ARG`(:6254)、`OP_PARAM`(:6262)、`OP_PARAMSTK`(:6289)、`OP_STKALLOC`(:6290)、`OP_STKARG`(:6291)、`OP_STKFREE`(:6292)、`OP_RETAGG`(:6271)、`OP_RETSRET`(:6272) | 实参寄存器 RCX/RDX/R8/R9；`[rbp+48+8*nsaved+8*imm]`；Win64 shadow space；sret 走 RAX |
| 重定位/地址（6） | `OP_LEA`(:6260)、`OP_BSSADDR`(:6375)、`OP_CALLIAT`(:6274)、`OP_CALLRT`(:6256)、`OP_LEAFN`(:6275)、`OP_RTADDR`(:6297) | RIP 相对、IAT、运行库/函数绝对地址回填 |
| f64 / SIMD（11） | `OP_F64IMM`(:6371)、`OP_FNEG`(:6368)、`OP_ITOF`(:6329)、`OP_FTOI`(:6330)、`OP_FBIN`(:6327)、`OP_FCMP`(:6302)、`OP_XMMLD`(:6398)、`OP_XMMST/RR/RI/SH` | XMM 槽位、`XLOC` 编码、SSE 指令 |
| 条件码（5） | `OP_CMP`(:6246)、`OP_JCMP`(:6263)、`OP_BINI`(:6306)、`OP_CMPI`(:6307)、`OP_JCMPI`(:6374) | `imm` 里存的是 x86 `setcc`/`jcc` 机器码（如 0x8D），A64 要映射到 `b.cond` |
| syscall / 自旋（3） | `OP_SYSCALL`(:6457)、`OP_SYSARG`(:6461)、`OP_SPIN`(:6387) | `syscall` 指令、rdi/rsi/rdx/r10/r8/r9、`pause` |

其余约 60 个是通用三地址算术/访存/分支，可逐条映射。

**因此 A64 的边界是：**

- **不用重写**：`_lower_expr` / `_lower_stmt` / `_lower_fn`（合计 3,405 行，`_lower_*` 22 个函数）90% 可复用；`_opt`、`_alloc` 的骨架可复用（寄存器池要换）。
- **必须新写**：A64 发射器解释这 30 个 opcode；A64 运行库；A64 syscall 层；A64 帧/ABI。
- **必须加 arch 分支的 lowering 点**：`target_arch()`（:23405）、`syscall`/网络内建（:22993、:27909、:28260）、SIMD 内建（:23699）、线程内建（:19056-19327）、文件 IO 内建（:25852-26890）。这些分支应走「独立函数 + 返回 -2」模式，不增加 `_lower_builtin` 的帧。

### 1.3 x86 硬编码量级

用「函数区间 + 关键字统计」量化（脚本按 `^fn` 切分，注释计入）：

| 组件 | 行号区间 | 行数 | x86 特化 | A64 可复用性 |
|---|---|---:|---|---|
| 编码原语（`_b/_w32/_rex/_modrm/_mov_*` 等） | :5713-6235 | 523 | 100% | 不可复用；A64 定长 32 位编码，需新写 |
| `_emit_ir` + 17 个 `_emit_*` | :16658-18386 | 2,533 | 100% | 不可复用；按 opcode 重写 |
| 运行库生成 `_gen_*`（45 个） | :18699-30765 | 3,592 | 100% | 不可复用；A64 需 45 个对应例程 |
| `_lower_builtin` | :22329-22845 | 517 | 中（IR 为主） | 约 80% 可复用；A64 内建走委托 |
| 网络/文件 IO `_bi_*_elf` + lowering | :25852-28323 | 约 1.3k | 业务 60% / ABI 40% | 约 6–7 成可复用（见 §3.4） |
| 容器 PE/ELF/Mach-O | :31312-31589 | 186 | 头字段 | ELF 写出可参数化 |
| **x86 特化合计** | | **约 6.5k–7.5k** | | 占 33k 行 20–23% |

其他量级指标：

- 含 x86 寄存器名（RAX/RBX/.../RIP/REX）的源码行 **775 行**（`grep -cE`）；
- `fc.target == 1` 17 处、`_cur_target() == 1` 16 处、`ctx.target == 1` 8 处，合计 **33 处容器判断**（这是「不要把 A64 做成 target=3」的直接理由，见 §4.2/§4.3）；
- 内建名字 **96 个**（`_lower_builtin` 区间内 `bn == "..."` 去重；任务里说的 63 是旧数字）；
- `_gen_*` **45 个**，最大的三个：`_gen_f64_fmt` 629 行（:19395）、`_gen_alloc` 333 行（:30287）、`_gen_i64_fmt_elf` 145 行（:29335）。

### 1.4 `_emit_ir` 416/416 与 `_lower_builtin` 的真实约束

- `SLOT_TEMP = 416`、`MAX_SLOT = 512`（:6642-6643）。416 是**每个函数的帧槽上限**，不是全局寄存器数；`_st_units()` 超过 416 就 `_die(2)`。
- `_emit_ir` 帧**正好 416**：`docs/06-status.md:4698` 记录 CI 报错 `当前函数：_emit_ir / 需要 417 个槽（已用 416，本次要 1）`；源码里至少 7 处注释解释「为什么把分支抽成独立函数」（:16654-16657、:16716-16720、:16809-16812、:17266-17272、:18300-18305）。
- `_lower_builtin` 也贴线：`docs/06-status.md:8098` 记录 `已用 415，本次要 22 → 437 > 416`；因此 TCP/epoll 整批委托（:22340-22360）。`tools/dev/check_frame_slots.py:108-109` 把 `_lower_builtin`、`_emit_ir`、`lex`、`parse` 列为默认点名函数。
- `--slot-limit N` 可放宽到 512（:32600 附近、:6643），但**不要依赖**：它改的是自举编译器的全局帧预算，会改变 stage-2/stage-3 的代码生成，容易破不动点（见 §5.3 风险 3）。

### 1.5 容器/目标现状

| 容器 | 函数 | 关键字段 | A64 要改 |
|---|---|---|---|
| PE32+ | `build_pe` :31456 | `0x8664`、三节 `.text/.rdata/.bss` | A64 不需要（Linux/Android 不产 PE） |
| ELF64 | `build_elf` :31404 | `e_type=ET_EXEC`(:31420)、`e_machine=0x3E`(:31421)、单 PT_LOAD RWX、`p_align=0x1000`(:31441) | `e_machine=0xB7`、入口/ADRP 回填、PIE 可选 |
| Mach-O | `build_macho` :31312 | x86-64 骨架 | 明确拒绝 :32674；A64 不涉及 |

`build_elf` 只有 52 行，说明**容器不是瓶颈**；瓶颈在它前面 4 千多行的 ISA 相关代码。

### 1.6 自举链现状（旧估算漏掉的隐藏前提）

- qlmc 产物默认是 **PE32+**；Linux 上跑 qlmc 要 `wine`（`tests/bootstrap_test.py:37-48`；`tools/dev/build_all.py:5-6` 写「自举（仅 Windows）」）。
- 自举判据是 **stage-1 与 stage-2 逐字节相同**（`docs/05-toolchain.md` / `tests/bootstrap_test.py` 头注释），不是「能编出来」。
- `--target elf` 只用于**用户程序**：`tests/elf_diff.py:22` 明确写「本文件运行需要 `build/qlmc.exe` + wine —— qlmc 本身只有 PE 产物」。
- qlmc 自己的源码有 **41 处 `@ffi`**，其中 6 个调用点在 `_read_text` / `write_file`（:31591、:31599、:31603、:31609、:31623、:31627），**没有 target 分支**。ELF/A64 目标上 `OP_CALLIAT` 会撞 `_fail_iat_on_elf`（:17269）或发射期门禁（:18108）。
- 结论：**qlmc 今天连「x86-64 ELF 版的自己」都编不出来**，更不用说 A64。A64-4 的自举必须先补「宿主服务可移植性」这一层。这是旧 20–33 人日估算里没有的成本项。

> **勘误 + 实测补充（`handoff/ELF-HOST-PORTABILITY-PLAN.md`，同时也回答了 §8 未决问题 1）**：
> 用 HEAD 源码的 stage-2 实跑 `build bootstrap/qlmc/qlmc.qma --target elf`，**第 43 号 IAT 槽（`GetCurrentProcess`）就 fail-fast**——
> **第一个撞墙的是 `_die`（:2223），不是文件 I/O**。完整清单是 **3 个函数 / 10 个调用点**：
> 文件 I/O 实际 **7 个**（上一条漏了 `_GetFileSize` :31596），外加 `_die`（:2223，2 个）与 `_args`（:32016，1 个）。
> 内存/时间/控制台/线程/`file_exists` 的 ELF 实现**都已存在**，不需要改。成本另计 **4–7 人日（最小）/ 5.5–10 人日（完整）**（原文 §5.1 只按 2–3 人日算，故总盘子约 45–73 / 47–76）。

---

## 2. 「qlmc 里 A64 缺什么」完整清单

| # | 层 | 现状（位置） | A64 缺什么 | 复用度 |
|---|---|---|---|---|
| 1 | 架构/目标轴 | `SW_TARGET` 只有容器 0/1/2（:1198、:7255）；`target_arch()` 恒 1（:23405） | 新增 arch 轴（1=x86-64 / 2=AArch64）；`--target arm64` 映射为 ELF+arch2；`target_arch()` 返回 2 | 高 |
| 2 | 指令编码 | x86 变长编码原语 523 行（:5713-6235） | A64 32 位定长编码器（movz/movk/add/sub/ldr/str/b.cond/bl/adrp/svc…） | 低（需新写） |
| 3 | IR→ISA 发射 | `_emit_ir` 1,110 行 + 17 个 helper（:16658-18386） | `_emit_ir_a64` + 按 opcode 族的 helper；约 30 个 x86 形状 opcode 的重解释 | 低 |
| 4 | 帧/ABI | x86 序言/尾声、RBX/R12-R15 变量池、R8-R11 临时池、RCX/RDX/R8/R9 实参、shadow space（:18597、:6857-6935） | A64 序言/尾声（x29/x30、16B 对齐）、x19-x28 变量、x9-x15 临时、x0-x3 实参、栈实参布局 | 低 |
| 5 | 运行库 | 45 个 `_gen_*`，3,592 行（:18699-30765） | 45 个 A64 例程：entry/print/alloc/memcpy/str/f64/thread/atomic/… | 低（可参考结构） |
| 6 | ELF 容器 | `build_elf` e_machine=0x3E、ET_EXEC、p_align=0x1000（:31404-31441） | e_machine=0xB7；A64 入口；ADRP+ADD 回填；PIE/16KB（A64-4） | 高（改参数+fixup） |
| 7 | syscall 层 | 25 个 `SYS_*` + 17 处裸数字（:5553-5589 等）；`_emit_syscall` 用 rdi/rsi/rdx/r10/r8/r9（:17207-17268） | x8 号 + x0-x5 参 + `svc #0`；A64 号表；`*at`/`ppoll`/`epoll_pwait` 签名；epoll_event 12/4→16/8 | 中（号可中心映射） |
| 8 | 内建 | 96 个名字（:22329-22845）；SIMD 是 XMM 专属（:23699） | A64 版 mem/str/vec/fs/net/thread；SIMD 映射 NEON 或明确 fail-fast | 中 |
| 9 | 宿主服务 | qlmc 自身文件 IO 走 Win32 `@ffi`（:31590、:31608） | target-neutral 的 read/write 文件；先让 qlmc 自编 x86-64 ELF | 低（但量小） |
| 10 | 验证 | stage-0 A64 有模拟器/qemu/编码对拍；qlmc 无 A64 差分 | `tests/a64_diff.py`：同源 stage-0 a64 vs qlmc a64 stdout/rc 对拍；qemu `-strace` 门禁 | 中 |

---

## 3. 分阶段计划

> 人日口径：一名熟悉 Quelmara 后端 + AArch64 的工程师；含自测，不含跨团队等待。
> 每阶段都要求 **x86 侧回归不红**（`bootstrap_test.py --strict`、`qlmc_test.py`、`check_frame_slots.py`），这是硬门禁。

### 3.0 A64-0：地基（2–3 人日）

**目标**：把「架构」做成与「容器」正交的轴，且默认 x86 路径逐字节不变；后续四个阶段不再为 plumbing 返工。

> **实施勘误（v5.21，A64-0 已落地；详见 `docs/handoff/A64-0-ARCH-AXIS.md`）**
>
> 1. 下面「改动点 1」建议的 **槽 73 在实施时已被 `SW_LOOPALIGN` 占用**，
>    而且编译器私有段 64..127 **一个空位都没有**（74..121 是整块泛型模板表）。
>    实际做法是**不开新槽**：把 `arch` 打包进 `SW_TARGET` 的 bit 8 起，
>    `_cur_target()` 只取低 8 位 —— 于是 33 处 `target == 1` 的 ELF 分支
>    一行都不用改，也不用扩 `STATIC_SLOTS`（扩了会改每个产物的 .bss 大小，
>    直接破"x86 产物逐字节不变"）。
> 2. 「改动点 2/3」里的 `FnCtx` / `Ctx` 加字段**没有采用**：`_emit_ir(fc: FnCtx)`
>    是按值收结构体，加字段会让 `_emit_ir` 的帧 +1 格（本阶段要求帧不动）。
> 3. 「改动点 4」已做：`target_arch()` 的降级从硬编码 1 改成读 arch 轴，
>    x86 上产生的 IR 与改动前逐条相同。
> 4. 编码器骨架（改动点 6）与差分 harness（改动点 7）**没做**：它们属于
>    A64-1 的实质发射。A64-0 的 harness 只判边界
>    （`tests/a64_arch_test.py`：`--target arm64` 必须明确报未实现、rc=2、
>    不产出任何文件；另有 `tools/dev/product_ab.py` 判"x86 产物逐字节不变"）。
> 5. `build_elf` 已收 `e_machine` 参数，但**只实现 x86-64**：183 在入口就被
>    明确拒绝（这是`_emit_fn` 之外的第二道闸，拦"没有函数可发射"的输入）。

**改动点**

1. 新增 `SW_ARCH`（建议槽 73；64–127 已用表见 :1180-1230，74–121 是模板表，73 空闲）。同步 `tools/dev/check_static_words.py` 的槽名表（该门禁要求三处一致）。
2. CLI：`--target arm64|aarch64` → `tgt=1`（ELF 语义）+ `arch=2`；`--target elf` 保持 `arch=1`。解析点 :32638，发布点 :32663。
3. `FnCtx` / `Ctx` 加 `arch` 字段；`_new_fc` 复制；`_set_arch()` 与 `_set_target()` 同手法（:7260）。
4. `target_arch()` lowering 改为返回 `arch`（:23405-23411）。
5. `build_elf` 加 arch 参数：`e_machine` 0xB7、入口/基址、`Fix` 新增 A64 重定位 kind（ADRP+ADD 两字窗口），默认 x86 分支不变（:31404-31441）。
6. 编码器骨架 + 单测表：先落 20–30 条最小指令，用 `tools/dev/verify_arm64_enc.py` 的 23 条 GNU as 期望字（:39-60）做逐字节断言；Quelmara 侧测试可以先离线比对常量。
7. `tests/a64_diff.py` 骨架：同一 `.qma` 分别用 stage-0 `--target arm64` 与 qlmc `--target arm64` 编，qemu 跑，比 stdout/rc（参考 `tests/elf_diff.py` 的结构）。

**验收判据**

- `--target arm64` 被接受；未实现的 opcode 必须**编译期 `_die(2)`**，绝不产出半成品；
- x86 PE/ELF 夹具产物与基线**逐字节相同**（沿用 v4.323 的 `cmp` 方法）；`bootstrap_test.py --strict` 绿；
- 编码器 20+ 条与 GNU as 期望字一致；`check_frame_slots.py` 绿。

**风险**：`static_word` 槽冲突（v4.155 曾把 69 写进模板表，自举当场 FAIL，:1210-1215 有记录）；target/arch 语义混淆导致 33 处 `target==1` 分支误判。缓解：arch 与 target 严格正交，A64 复用 `target==1` 的全部 ELF 分支。

---

### 3.1 A64-1：最小 IR 子集 → A64 ELF（10–14 人日）

**目标**：`hello` / `fib` / `print(1+1)` 级别，qlmc 产出的 AArch64 ELF 在 qemu 上跑通，并与 stage-0 的 A64 产物**行为对拍**。

**改动点**

1. **编码器**（新 `_a64_*` 函数，约 600–800 行）：`movz/movk/mov`、`add/sub`（imm12 / 寄存器）、`mul`、`sdiv`、`msub`（取模）、`and/orr/eor`、`lslv/lsrv/asrv` + 立即数移位、`cmp`、`cset`、`b/b.cond/cbz/cbnz`、`bl/blr/ret`、`ldr/str`（scaled 与 `ldur/stur` 负偏移）、`ldrb/strb`、`adrp/add`、`svc #0`、`nop`。参考 stage-0 `qlm_arm64_enc.py:66-483` 的 **23 个公开纯函数**（核心编码逻辑约 114 行，490 行里大部分是位域注释）与 `EncA64` 的 **58 个方法 / 236 行**标签/fixup 状态机（`qlm_arm64.py:62-292`），**不要照搬 `CodegenA64`**（IR 不同）。
2. **发射器**（新 `_emit_ir_a64` + 按族 helper，约 700–900 行）：先覆盖约 27 个 opcode——`CONST/MOV/ADD/SUB/MUL/DIV/MOD/NEG/NOT/NZ/CMP/LAB/JMP/JZ/JNZ/JCMP/ARG/CALL/RET/PRINT/EXIT/LEA/PARAM/LOAD/STORE/ADDRV/ADDRF/BSSADDR`。
3. **分派点**：`_emit_fn` 的循环 :18673 改为 `if arch == 2 { _emit_ir_a64(fc,i) } else { _emit_ir(fc,i) }`；**`_emit_ir` 一行不动**（保 x86 自举逐字节）。序言/尾声新写 `_a64_emit_fn`（参考 `_emit_fn:18597` 与 stage-0 `emit_prologue:663`）。
4. **帧/ABI**：变量 x19-x28、临时 x9-x15、scratch x16/x17、实参 x0-x3、fp x29/lr x30、sp 16B 对齐；帧槽 `[x29 - 8*(slot+1)]`。>4 实参照旧走栈（可保留 32B 影子区以复用现有 lowering，A64-2 再收紧）。
5. **ELF**：`build_elf_a64`（或 `build_elf` 的 arch 分支）——ET_EXEC、基址 0x400000、入口 0x400078、单 PT_LOAD RWX、`e_machine=183`；`Fix` 回填 ADRP+ADD（`FK_STR/FK_BSS/FK_FN/FK_RT`），分支/label 用字索引相对位移。**注意：现有重定位层只认 4 字节 rel32**——`resolve_seq`/`resolve_fn`（:31222-31276）与 `_patch32`（:6193）不能直接复用，A64 的 ADRP+ADD（两字）、`B imm26`、`B.cond imm19` 需要新的 Fix kind 与回填器；容器可参数化，重定位层不能。
6. **运行库最小值**：`_a64_gen_entry`（`[sp]=argc`、`sp+8=&argv`、`bl main`、`exit_group 94`）、`_a64_gen_print_str`（`write 64`）、`_a64_gen_print_i64`（除 10 循环，或先复用 i64_fmt 思路）、`_a64_gen_exit`。参考 `_gen_entry_elf:28971`、`_gen_print_str_elf:29005`、`_gen_print_i64_elf:29479`。
7. **syscall 最小集**：`write=64`、`exit_group=94`；`_a64_emit_syscall` 只做这两个，但接口按 x8/x0-x5 设计好，A64-3 直接扩。

**验收判据**

- `readelf -h`：`Machine: AArch64`、`Type: EXEC`、入口 `0x400078`；`readelf -l` 单 PT_LOAD；
- `qemu-aarch64 ./hello_a64` 输出与 x86 qlmc / stage-0 `--target arm64` **逐字节一致**；
- `fib(20)`、`print(42)`、`exit(42)` 的 stdout/rc 一致；
- `qemu-aarch64 -strace` 只看到 `write(64,...)` / `exit_group(94)`，没有 x86 号；
- 未覆盖 opcode → 编译期明确报错；`_emit_ir` 帧仍 ≤416；x86 自举不动点绿。

**风险**：编码立即数/移位/寻址模式错（用 GNU as 逐条对拍兜底）；ADRP 页差与 `p_vaddr` 不一致；`print_i64` 的负数/INT64_MIN；16B 栈对齐；qemu-only 验证掩盖真机差异（Android 不在本阶段）。

---

### 3.2 A64-2：内存/字符串/vec/struct/聚合（10–14 人日）

**目标**：数据模型打通；`tests/selfhost/` 中不依赖 f64/线程/网络的用例在 qemu 上输出与 x86 qlmc 一致。

**改动点**

1. **opcode**（新增约 30 个）：`ADDRX/ADDRXN/LOADX/STOREX/LOADD/STORED/LOAD8D/STORE8D/LOAD8X/STORE8X/LOAD8I/STORE8I/COPY/ZERO/ZERON/MEMCPYN/MEMMOVEN/LEN/BINI/CMPI/JCMPI/JCMPVLEN/JCMPSTR/DIVC/CALLRT/RETAGG/RETSRET/CALLR/CALLV/LEAFN/RTADDR/ALIGN/TRUNC`。
2. **聚合/字符串布局**：str 长度在 `[p-8]`；vec 头块长度在 `+8`（`OP_JCMPVLEN` 注释 :6350）；struct 字段偏移；数组元素 ×8；切片视图。保持与 x86 完全相同的内存布局，才能做差分。
3. **帧/栈实参**：>4 实参正式接栈（16B 对齐、无 shadow space 或保留 32B 均可，但 `OP_PARAMSTK` 偏移要按 A64 帧重算）；聚合形参/返回的 sret 约定（x0 = sret，argbase=1）。
4. **运行库**（约 12 个例程，1,200–1,600 行）：`memcpy/memmove/zero/alloc/free/oom/str_cat/strcmp/str_eq/i64_fmt/str_to_int` + 字符串常量。`alloc` 用 `mmap 222`；`free` 可先不做（bump），但 `_gen_free` 的接口要留。
5. **内建委托**：`_lower_builtin_a64`（返回 -2 模式，:22340-22360）承接 `mem_*`、`str_*`、`substr`、`to_int/to_str`、`vec[].*`、`file_exists/file_size/read_text/write_text`（文件 IO 的 syscall 号 A64 化可放本阶段末或 A64-3）。
6. **边界检查**：`OP_JCMP` 的 x86 `cc` 映射到 A64（`b.lo` 无符号越界、`b.ge` 有符号）；`OP_DIVC` 的 magic 乘法用 `umulh` 重实现（算法可复用 `_emit_divc_umagic:16337`）。

**验收判据**

- 25–30 个 selfhost 用例通过 qemu：至少 `s1_basics`、`s6_vec`、`s7_struct`、`s13_closure`、`s14_vecgrow`、`s18_vecagg`、`s24_varreg`、`s25_divmod`、`s26_alias`、`s28_compound`；
- 每个用例 stdout + rc 与 x86 qlmc 产物**逐字节一致**；`irdiff` 只对不支持的形态 SKIP，且 SKIP 清单显式登记；
- `alloc` 压力（`s105_arena_loop`）不崩；字符串边界/负索引/越界检查有专门用例；
- x86 回归绿；`_lower_builtin` 帧不涨（超过 410 就 WARN）。

**风险**：allocator/mmap 的 16MB 堆与页对齐；sret/聚合拷贝的别名；栈实参偏移；字符串 `-8` 长度前缀；`_cs_index` 那种「ELF 只 5 个变量寄存器」的历史坑（:6897-6920）在 A64 上会以不同形式重现——A64 有更多 callee-saved，但运行库若踩 x19-x28 就会静默改值。

---

### 3.3 A64-3：网络 / 文件 IO / epoll（5–8 人日）

**目标**：UDP/TCP/epoll 回环在 qemu 上跑通；`-strace` 证明 syscall 号与参数正确；文件 IO 可用。

**改动点**（网络 lowering 是 IR 级，复用度高，详见 §4.1 的调用链）

1. **`_emit_syscall_a64`**（约 50–70 行）：`OP_SYSARG` 把值存帧槽；`OP_SYSCALL` 装 x0-x5、x8=num、`svc #0`、保存 x0。x86 版的 push/pop 保护 r8-r11 在 A64 不需要（x9-x15 由发射器自己保护）。
2. **syscall 号中心映射**：在 `_elf_syscall`（:26890）入口把 x86 号翻译成 A64 号（25 个 `SYS_*` + 17 处裸数字）；调用点尽量不改。A64 号表见 `docs/10-platforms.md:249-291`。
3. **ABI 形状不同的 6 处**（必须逐点改）：
   - `_bi_epoll_wait_elf`（:28051）：5 参 `epoll_wait(232)` → 6 参 `epoll_pwait(22)`，末尾 `sigmask=NULL, sigsetsize=8`；
   - `_bi_tcp_send_n_to_elf`（:27681）：`poll(7)` → `ppoll(73)`，3 参 → 5 参（timespec 指针 + sigmask/sigsetsize）；
   - `mkdir`（:26698）→ `mkdirat(34)`，首参 `AT_FDCWD=-100`；
   - `unlink`（:26790）→ `unlinkat(35)`，首参 `-100`、flags=0；
   - `faccessat(48)`（:23213），首参 `-100`、mode 在第 3 参；
   - `clock_gettime` 228→113、`nanosleep` 35→101、`sched_yield` 24→124、`mmap` 9→222、`munmap` 11→215、`clone` 56→220、`futex` 202→98、`exit_group` 231→94、`write` 1→64、`read` 0→63、`openat` 257→56、`close` 3→57。
4. **epoll_event 布局**：`EPOLL_EV_BYTES=12` / `DATA_OFF=4`（:5593-5594）在 A64 上必须是 **16 / 8**（Linux UAPI 的 `EPOLL_PACKED` 只对 `__x86_64__` 生效）。改成 `_epoll_ev_bytes()` / `_epoll_ev_data_off()` 按 arch 返回，所有使用点（:28041、:28064、:28091、:28095）自动跟随。
5. **运行库**：`_elf_exit`(:28933) 改 `exit_group 94`；`_elf_write`(:28942) 改 `write 64`；`_gen_now_elf`(:29204) 的 `rdtsc` 改 `mrs cntvct_el0` 或 `clock_gettime 113`（硬编码 228/35 一并改，:29225/:29239）；`_gen_syscall_elf`(:29300) 改 A64 版。
6. **文件 IO 内建**：`_bi_read_text_elf`(:25852)、`_bi_file_size_elf`(:26167)、`_bi_write_text_elf`(:26836)、`fs_mkdir/fs_remove/file_exists` 的 A64 号与 `*at` 签名。

**验收判据**

- `s107_udp_loopback`、`s108_tcp_loopback`、`s110_epoll_echo` 在 qemu 上通过；stdout/rc 与 x86 qlmc 一致；
- `qemu-aarch64 -strace` 断言：`write(64)`、`socket(198)`、`bind(200)`、`sendto(206)`、`recvfrom(207)`、`epoll_pwait(22, ..., 6 args)`、`ppoll(73, 5 args)`、`mkdirat(34, -100, ...)`；
- 超时/错误路径：`epoll_wait` 超时返回 0、无效 fd 返回 -EBADF（不是 -1）；`tcp_send_n_to` 超时正确；
- 16KB 页 qemu 变体可跑（`p_align` 至少 0x4000 时）。

**风险**（按静默错误概率排序）：
1. **只改 12→16 忘改 4→8**：events 对、data 错，第二条事件起错位（:5593-5594、:28041；`std/net/reactor_linux.qma:48` 的注释还写着 12，会误导）。
2. **ppoll/epoll_pwait 参数错位**：把 ms 整数当 timespec 指针，或缺 sigmask/sigsetsize；症状 EFAULT 或恒超时，无编译诊断（:27720、:28057）。
3. **`*at` 首参错位**：把 `-100` 当路径（:26698/:26790），或 `faccessat` 的 mode 放错（:23213）。
4. 次风险：`_elf_syscall` 只有 4 参，`sendto/recvfrom` 走 `_elf_syscall6`（:26921）；混用会截断第 5/6 参。

---

### 3.4 A64-4：全量 + 自举（13–20 人日，拆 4a/4b）

#### A64-4a：全语言覆盖（8–12 人日）

**目标**：f64、线程、原子、SIMD、接口/vtable、PIE 全部可用；qlmc 自身源码用到的特性无缺口。

**改动点**

1. **f64**：`OP_F64IMM/FNEG/ITOF/FTOI/FBIN/FCMP` 映射到 V 寄存器；`N_XMMVAR`/`XLOC` 的槽位编码要改成 A64 的 V 槽；`_gen_f64_fmt`（629 行，:19395）重写为整数算法（stage-0 的 print 可参考）；f64 比较的 NaN/±0 语义要与 x86 一致。
2. **线程/并行**：`clone(220)` + `futex(98)` 的 A64 版；`_gen_spawn`/`_gen_join`/`_gen_spawn_elf_caller`(:19109)/`_gen_join_elf`(:19057)；`thread_start` 内建；`parfor` 的 worker 入口。qemu-user 对 clone/futex 支持可用，但要测。
3. **原子/内存序**：`ldaxr/stlxr`（`_gen_atomic_add/cas`）、`ldar/stlr`（`mem_load_acq/mem_store_rel`）、`yield`（`spin_hint`）、`dmb ish`。
4. **SIMD**：`xmm_load/store/mov/pxor` 与 `aesenc/aesenclast/pclmulqdq/pshufb/psll*/psrl*` 是 x86 专属（:23699）。A64 要么映射 NEON（AESE/PMULL/EXT 等），要么在 A64 目标上**明确 fail-fast**；qlmc 自身源码不用它们，但 std/tests 可能用，产品级要给出策略。
5. **接口/vtable**：`OP_LEAFN`/`OP_CALLR` 的函数指针槽；ET_EXEC 下可直接绝对地址；若做 ET_DYN/PIE，按 stage-0 的 `__qlm_pie_init`（`qlm_arm64.py:697-735`）在启动期修 vtable 槽（load_bias + 每槽加）。
6. **PIE/16KB**：`ET_DYN`、`p_align=0x4000`、拆 R-X/RW、`PT_GNU_STACK`；Android 必需，Linux/qemu 可后置。建议 A64-4 先 ET_EXEC 打通，再把 PIE 作为独立开关。
7. **宿主服务可移植性**：把 `_read_text`(:31590)/`write_file`(:31608) 从 Win32 `@ffi` 改为 target-neutral 的内建（`read_text`/`write_text` 或新 `read_bytes`/`write_bytes`），使 **qlmc 能编成 x86-64 ELF** 并自举。这是 A64 自举的前置，单独作为一个里程碑（4a-1）。

**验收判据**

- `tests/selfhost/s21_f64`、`s22_f64print`、`s103_f64_field_cmp`、`s19_spawn`、`s102_parfor_nested`、`s112/s113/s114` 在 qemu 上通过；
- f64 的 `print` 输出与 x86 逐字节一致（含 `-0.0`、`nan`、`inf`、大数）；
- 线程 100 次 spawn/join 无泄漏/无崩溃；`parfor` 结果与串行一致；
- SIMD：A64 上「支持清单 / fail-fast 清单」明确，无静默错码；
- **qlmc 自编 x86-64 ELF 成功，stage-A == stage-B 逐字节相同**（4a-1 门禁）。

**风险**：f64 格式化（629 行 x86 算法）是单点最大；线程/futex 在 qemu 下的行为与真机差异；SIMD 映射范围失控；PIE 的 vtable 槽（stage-0 已证明只有个位数槽需要 bias）。

#### A64-4b：交叉自举（5–8 人日）

**目标**：A64 qlmc 能在 qemu 里编自己，且两次产物逐字节相同；「qlmc 能产 A64 产物」升级为「qlmc 自身是 A64 二进制」。

**步骤（每步都是可验证的）**

1. **x86 侧准备**：用 4a-1 的 ELF 版 qlmc（或 Wine 下的 PE 版）编 `bootstrap/qlmc/qlmc.qma --target arm64 -o build/qlmc_a64`；
2. **qemu 冒烟**：`qemu-aarch64 build/qlmc_a64 version`、`build hello`、`build fib`；确认文件 IO/args/now/thread 在 qemu 下可用；
3. **自编**：`qemu-aarch64 build/qlmc_a64 build bootstrap/qlmc/qlmc.qma --target arm64 -o build/qlmc_a64_2`；
4. **不动点**：`sha256(qlmc_a64) == sha256(qlmc_a64_2)`；先 `-j1`，再 `-j auto` 复验（qlmc 有过 `-j` 依赖 5 字节差的历史，`bootstrap_test.py` 头注释）；
5. **功能回归**：A64 qlmc 跑 selfhost 子集 + 网络三件 + `std -lib`；与 x86 qlmc 产物对拍；
6. **可选真机**：有 Android 设备时 `adb push` + `/data/local/tmp` 跑同一套；本机当前无 adb，标为未验证。

**验收判据**

- `sha256` 相等（交叉不动点）；
- A64 qlmc 的 `version` / `build` / `-j1` / `-j auto` 都可用；
- selfhost 通过率 ≥90%（允许明确登记的 fail-fast）；网络三件通过；
- x86 侧 `bootstrap_test.py --strict` 仍绿（A64 改动不得破坏 x86 不动点）。

**风险**：不动点对代码生成变化极敏感（记忆：在 `_emit_ir` 热路径加一个不可内联的辅助调用，导致 stage-2/-j1 与 -jN 产物差 5 字节，R8/R9 对调）；qemu 跑 33k 行编译器的内存/时间（建议 `--heap-mb` 与 `-j1` 起步）；f64/线程缺口会让自编在某个函数才炸。

---

## 4. 三条关键判断

### 4.1 能不能复用 `qlm_arm64_enc.py`？

**结论：复用「纯编码函数」，复用「有状态标签/fixup 设计」，但不要复用它之外的 `CodegenA64`；不要走纯表驱动重写。**

- `qlm_arm64_enc.py` 是 **490 行、无状态、纯函数**的编码器：但 490 行里大部分是位域注释，**实际只有 23 个公开函数、约 114 行编码逻辑**（:66-483）；PC 相对指令显式收 `pc/target` 绝对地址。`tools/dev/verify_arm64_enc.py` 用 **23 条 GNU as 逐字节对拍**（:39-60）。这类代码可以 1:1 翻成 Quelmara 的 `_a64_*` 函数：位运算、`vec[int]`、整数参数就够，不需要 Python 的 dict/异常。预计 **600–800 行、4–6 人日**（其中 enc.py 1–2 天，`EncA64` 的 58 个方法/236 行再补 3–4 天）。
- `qlm_arm64.py` 的 `EncA64`（:62-292）多了**标签、分支 fixup、ADRP+ADD 两字窗口、BSS 回填**——这些正是 qlmc 需要的状态机；可以复用它的问题分解，但代码要按 qlmc 的 `Fix`/`labs` 结构重写。qlmc 现有 `_patch32` 只写 4 字节（:6193），A64 的两字 ADRP+ADD 与 imm26/imm19 分支要新回填器。
- **表驱动重写不划算**：A64 的立即数/移位/缩放寻址/分支/literal 特例很多，通用表会变成「半个汇编器」；而 23 个纯函数的每条都有 GNU as 金标准，可逐条验证。表驱动预计 **6–9 人日**，且调试时没有逐指令对拍。**推荐：纯函数移植 + 状态机重写（4–6 人日），不要表驱动。**
- **不要复用 `CodegenA64`**（`qlm_arm64.py:300-783`，489 行）：它只处理约 15 种 stage-0 IR 指令，且 `>8 实参` 直接 fail-fast（:470/:480/:555），f64/SIMD/spawn/map/@ffi 均无（stage-0 的 `CodegenA64` 不覆盖这些）；qlmc 的 IR 有 91 个 opcode、聚合/sret/闭包/f64，形状不同。stage-0 A64 连 `_compile_range`（9 参，qlmc.qma:20657）都编不了，所以它不能用来编 qlmc 自身。

### 4.2 `_emit_ir` 416/416 会不会挡路？

**结论：不挡路，但必须「绕开」而不是「塞进去」。**

- `_emit_ir` 的帧正好 416（:6642；`docs/06-status.md:4698` 的 417 报错）。往里加一个 `if arch==2` 分支本身可能只多 0–1 个局部变量，但**只要多 1 个就编不过自己**；历史上 v3.90/v4.232–v4.236/v5.3 都是因为这个把代码抽出去（:16654-16657、:17266-17272）。
- **推荐分派点放在 `_emit_fn` 的循环**（:18673）：`if fc.arch == 2 { _emit_ir_a64(fc, i) } else { _emit_ir(fc, i) }`。`_emit_fn` 只有 102 行、有充足帧预算；这样 `_emit_ir` **一行不改**，x86 自举产物逐字节不变。
- A64 发射器自身也会很大（约 2,000 行）；按 opcode 族拆成 `_a64_emit_load` / `_a64_emit_call` / `_a64_emit_f64` 等，每个函数独立吃 416 槽预算——这正是现有 `_emit_binop`/`_emit_f64`/`_emit_syscall` 的模式。
- `_lower_builtin` 同理：A64 内建走 `_lower_builtin_a64(fc, nd, bn)`，返回 `-2` 表示「不归我管」，主函数只加一行调用（模式 :22340-22360）。**不要在主函数里展开 A64 内建**。
- `--slot-limit 512` 是逃生口，但会改全局帧预算、影响自举不动点；**不建议**作为主方案。
- 门禁：每次提交跑 `python tools/dev/check_frame_slots.py --functions _emit_ir,_lower_builtin,lex,parse`（:108-109）。

### 4.3 自举：qlmc 编出 aarch64 版的自己，怎么跨？

**结论：走「交叉自举」，不要等 AArch64 主机；但先补一个旧估算没算的前置——让 qlmc 能编成 Linux ELF。**

三层要分开：

| 层 | 含义 | 是否是 P4 的必要条件 |
|---|---|---|
| L1 | qlmc（x86 宿主）**能产 AArch64 产物** | **是**（A64-1..3 的门禁；产品能给用户编 A64） |
| L2 | qlmc 能把自己**交叉编译**成 AArch64 ELF | A64-4 的目标 |
| L3 | AArch64 qlmc 能**在 A64 上编自己**（不动点） | A64-4 的最终验收 |

**路径**：

1. 先做 **4a-1 宿主服务可移植性**：`_read_text`/`write_file` 目前无条件走 Win32 `@ffi`（:31590、:31608；6 个调用点 :31591-31627），ELF 上会撞 `OP_CALLIAT` fail-fast（:17269、:18108）。改成 target-neutral 内建后，先让 qlmc 自编 **x86-64 ELF** 并达到 stage-A==stage-B——这一步独立有价值，且把「自举」风险从 A64 后端里剥离。
2. x86 qlmc（PE/Wine 或 ELF）`--target arm64` 编 `qlmc.qma` → `qlmc_a64`。
3. `qemu-aarch64 qlmc_a64` 跑 version/hello/fib（验证 A64 运行库 + 文件 IO + args + 线程）。
4. `qlmc_a64` 编 `qlmc.qma --target arm64` → `qlmc_a64_2`；`sha256` 相等 = 交叉不动点。
5. 可选：Android 真机跑同一套（本机无 adb，标未验证）。

**关键判断**：
- **「qlmc 能产 AArch64 产物」≠「qlmc 自身是 AArch64 二进制」**。前者是 P4 的产品能力（用户程序可以跑），后者是 A64-4 的自举证明。不要把 L2/L3 塞进 A64-1 的验收，否则 P4 永远交不了。
- **不做「等 AArch64 主机」**：交叉自举不需要 A64 宿主；qemu 足够验证指令/ELF/syscall。真机只影响 Android 的 SELinux/linker，不影响「qlmc 自举」这件事本身。
- **不动点是硬判据**：stage-A == stage-B，不是「能编出来」。qlmc 的历史教训（`-j` 差 5 字节、热路径辅助调用改变寄存器分配）说明这一步必须用 `-j1` 先钉死，再开 `-j auto`。

---

## 5. 工作量重估（基于实测，不沿用旧表）

### 5.1 分阶段

| 阶段 | 内容 | 人日 | 累计 |
|---|---|---:|---:|
| A64-0 | 架构轴、CLI、ELF 参数、编码器骨架、差分 harness | 2–3 | 2–3 |
| A64-1 | 最小 IR 子集 → hello/fib/print/exit | 10–14 | 12–17 |
| A64-2 | 内存/字符串/vec/struct/聚合 | 10–14 | 22–31 |
| A64-3 | syscall/文件 IO/网络/epoll | 5–8 | 27–39 |
| A64-4a | f64/线程/原子/SIMD/接口/PIE + 宿主可移植 | 8–12 | 35–51 |
| A64-4b | 交叉自举 + 不动点 + 回归 | 5–8 | 40–59 |
| 集成/CI/调试缓冲 | 约 10–15% | 4–9 | **44–68** |
| **中位/区间** | | | **约 54（44–68）** |

> 说明：A64-4a 的 8–12 里含 4a-1「qlmc 自编 x86-64 ELF」；如果只做「qlmc 能产 A64 产物」而不做自举，可减掉 4a-1 的 2–3 天和 4b 的 5–8 天。

### 5.2 最小可用 vs 产品级

| 目标 | 包含 | 人日 | 能证明什么 |
|---|---|---:|---|
| **最小可用**（hello/fib） | A64-0 + A64-1 | **12–17** | qlmc 能产 AArch64 ELF，qemu 上行为与 stage-0 一致；产品链的第一个 A64 产物 |
| **可用子集**（无网络/f64/线程） | + A64-2 | 22–31 | vec/struct/str/聚合可用；能编大部分 selfhost 用例 |
| **产品级**（全量+网络+自举） | + A64-3 + A64-4 | **44–68**（中位约 54） | 网络/文件 IO/f64/线程/接口可用；A64 qlmc 自举不动点 |
| 含 P6 JNI | 产品级 + 15–25 | 57–87 | APK 内 `.so` / JNI_OnLoad（本文不展开） |

**与旧估算的差异**：

- 旧分项 P4 10–15 + P5 10–18 = **20–33**（中位 26.5）；本文发射层主体（A64-1..3）= **25–36**，加 A64-0 地基（2–3）与 A64-4 自举/宿主层（13–20）= **40–59**，加缓冲 **44–68**（中位 54）。**中位约 2 倍。**
- 旧总 35–58（含 P6 15–25）如果保留 JNI 数字，全项目应为 **59–93**（44–68 + 15–25）。
- 低估的三个原因（按贡献排序）：
  1. **运行库被当成「顺带」**：45 个 `_gen_*`、3,592 行 x86 机器码，A64 要逐例程重写；旧估算只提「指令编码 + ELF 写出」。
  2. **自举前置没算**：qlmc 自己不能编 ELF（`_read_text`/`write_file` 的 Win32 FFI），这是 A64 自举的硬前提。
  3. **网络 ABI 的静默错误成本**：`epoll_event` 12→16、`*at`、`ppoll`/`epoll_pwait` 都是「编得过、跑错」的形态，调试人日高于代码行数。

### 5.3 风险最高的三点

1. **A64 运行库的静默寄存器/ABI 错误**（概率最高、定位最贵）。
   - 证据：x86 侧已经踩过多次——`_cs_index` 的 ELF 5 寄存器结论（:6897-6920，7 个时 spawn/join SIGSEGV）；`_gen_print_i64_elf` 必须 push/pop RSI/RDI（:29480-29500）；`_gen_syscall_elf` 保护 RSI/RDI（:29300-29321）。
   - A64 上同类问题会以「x19-x28 被运行库踩」「x0-x7 被 syscall 踩」「16B 对齐」的形式出现；qemu 只能抓崩，抓不到「值错但没崩」。缓解：运行库每个例程的 clobber 清单 + 逐例程单测 + 与 x86 产物差分。

2. **自举前置：qlmc 不能编 ELF**（最容易被漏、影响关键路径）。
   - 证据：`_read_text`:31590、`write_file`:31608 的 6 个 Win32 FFI 调用点；`@ffi` 在 ELF 上 fail-fast（:17269、:18108）；`tests/elf_diff.py:22` 明确 qlmc 只有 PE 产物。
   - 如果 A64-4 才开始处理，会发现「A64 后端已经能产 A64 产物，但产不出 A64 版的 qlmc」；必须在 A64-4a 先做，或提前到 A64-1 之后。

3. **416 槽 + 不动点的脆弱性**（影响所有阶段，尤其是自举）。
   - 证据：`_emit_ir` 417 就编不过自己（`docs/06-status.md:4698`）；`_lower_builtin` 415+22 溢出（:8098）；`--slot-limit` 只是逃生口（:6642-6643）。
   - 任何 A64 改动若碰到共享的 `_emit_ir`/`_alloc`/`_opt`，都可能改变 x86 产物的寄存器分配，破坏 stage-2==stage-3；记忆中的「热路径加辅助调用导致 R8/R9 对调、差 5 字节」就是实例。
   - 缓解：A64 发射器完全独立函数族；`_emit_ir` 零改动；每步用 `cmp`/`bootstrap_test.py --strict` 做 x86 逐字节红线；`-j1` 先钉死再开并行。

次高风险：f64 格式化（629 行 x86，:19395）与 SIMD 映射范围；qemu 下 33k 行编译器的内存/时间；Android 真机未验证（无 adb）。

### 5.4 不建议的「省法」

- **不要**把 A64 塞进 `_emit_ir` 的分支：省 1–2 天，换来 416 爆帧 + x86 自举破裂风险。
- **不要**用 `--slot-limit 512` 全局放宽：会把「局部超限」变成「全局预算变化」，不动点更难守。
- **不要**只做「IR→A64 指令 + ELF 写出」：这只覆盖 L1 的一半；运行库/ABI 不做，hello 都跑不起来（print/exit 就是运行库）。
- **不要**为了省事让 A64 走 stage-0 的 Python 运行时：违背「qlmc 是产品、Python 是参照」的定位，也会把 Python 依赖带进产品链。
- **不要**在 A64-1 就做 PIE/16KB/JNI：先把 ET_EXEC + qemu 行为对拍打通；PIE 是 A64-4 的独立开关，JNI 是 P6。

---

## 6. 验收矩阵（建议直接落成 CI job）

| 阶段 | 判据 | 命令（计划） | 通过标准 | 现有支持 |
|---|---|---|---|---|
| A64-0 | x86 不回归 | `python tests/bootstrap_test.py --strict`；`cmp` 夹具 | 逐字节相同/不动点 PASS | ✅ 现有 |
| A64-0 | 编码正确 | `python tools/dev/verify_arm64_enc.py` | 23/23 GNU as 一致 | ✅ stage-0 资产 |
| A64-1 | hello/fib | `qemu-aarch64 build/hello_a64` | stdout/rc 与 x86/stage-0 一致 | 🟡 需新 harness |
| A64-1 | ELF 结构 | `readelf -h -l` | AArch64/EXEC/entry 0x400078/单 PT_LOAD | 🟡 |
| A64-1 | syscall ABI | `qemu-aarch64 -strace` | write=64/exit_group=94 | 🟡 |
| A64-2 | 数据模型 | 25–30 个 selfhost 用例 | stdout/rc 逐字节一致 | 🟡 `elf_diff.py` 可扩 |
| A64-3 | 网络 | `s107/s108/s110` + `-strace` | 回环通过 + 号/参数正确 | 🟡 qemu 网络 |
| A64-4a | 全量 | f64/spawn/parfor/iface 用例 | 与 x86 一致；SIMD 清单明确 | 🟡 |
| A64-4a | 宿主可移植 | qlmc 自编 x86-64 ELF | stage-A==stage-B | ❌ 需新做 |
| A64-4b | 交叉自举 | `sha256(qlmc_a64)==sha256(qlmc_a64_2)` | 相等（-j1 与 -j auto） | ❌ 需新做 |
| 全程 | 帧预算 | `python tools/dev/check_frame_slots.py --functions _emit_ir,_lower_builtin,lex,parse` | 无 FAIL | ✅ 现有 |

**测试资产现状**：`tests/a64_emu.py`（Python 模拟器）、`tests/a64_iface_test.py`、`tools/dev/pie_sweep.py`、`tools/dev/verify_arm64_enc.py`、`tests/elf_diff.py` 都可复用/扩展；`qemu-aarch64` 与 `wine` 在本机可用（`/usr/bin/qemu-aarch64`、`/usr/bin/wine`），但没有 `adb`/Android 设备。**模拟器有已知假绿**（固定 0x400078、不读 e_type/PT_LOAD；`docs/10-platforms.md:465`、`docs/handoff/A64-PIE-MIGRATION.md:108`），A64 验收必须以 qemu + `-strace` 为主，模拟器只做快速预检。

---

## 7. 源码索引（本文引用）

| 结论 | 位置 |
|---|---|
| qlmc 规模 33,170 行 / 716 函数 | `bootstrap/qlmc/qlmc.qma`（`wc -l` / `grep -c '^fn '`） |
| IR 91 个 opcode | `bootstrap/qlmc/qlmc.qma:6236-6461` |
| ARG/PARAM/STK* 的 x86 ABI | `:6254`、`:6262`、`:6289-6292`、`:6271-6272` |
| LEA/BSSADDR/CALLIAT/CALLRT | `:6260`、`:6375`、`:6274`、`:6256` |
| f64/XMM opcode | `:6302`、`:6327-6330`、`:6368-6371`、`:6398` |
| SYSCALL/SYSARG/SPIN | `:6457-6461`、`:6387` |
| 寄存器池/ABI | `:6857-6935` |
| `_emit_ir` 1,110 行 | `:17277-18386` |
| `_emit_*` 17 个 / 2,533 行 | `:16658-18386`（脚本按 `^fn` 统计） |
| `_emit_fn` / 分派点 | `:18597`、`:18673` |
| `_gen_*` 45 个 / 3,592 行 | `:18699-30765` |
| 最大运行库：f64_fmt/alloc/i64_fmt_elf | `:19395`、`:30287`、`:29335` |
| `_lower_builtin` 517 行 / 96 内建 | `:22329-22845` |
| 416 槽 / 512 上限 | `:6642-6643`；`docs/06-status.md:4698`、`:8098` |
| `check_frame_slots` 默认函数 | `tools/dev/check_frame_slots.py:108-109` |
| 目标开关/CLI | `:1198`、`:7255-7260`、`:32638-32650` |
| `target_arch()` 恒 1 | `:22733-22740`、`:23405-23411` |
| PE/ELF/Mach-O 写出 | `:31456`、`:31404`、`:31312` |
| ELF e_machine=0x3E / ET_EXEC / p_align | `:31420-31421`、`:31441` |
| Mach-O 明确拒绝 | `:32674` |
| 网络 lowering 复用链 | `:22340-22360`、`:27909`、`:28260`、`:26890-26949` |
| epoll_event 12/4 | `:5593-5594`、`:28041`、`:28064`、`:28091` |
| syscall 号表 | `:5553-5589`；`docs/10-platforms.md:249-291` |
| 裸 syscall 号/`*at` | `:23213`、`:25746`、`:26698`、`:26790`、`:26849`、`:27720`、`:28051`、`:28057` |
| x86 syscall 发射 | `:17207-17268`、`:6138-6140` |
| `_elf_exit`/`_elf_write`/`_gen_now_elf` | `:28933`、`:28942`、`:29204` |
| 线程运行时 | `:19057-19327` |
| 宿主文件 IO 的 Win32 FFI | `:31590-31631`、`:17269`、`:18108` |
| qlmc 自举是 PE/Wine | `tests/bootstrap_test.py:37-48`、`tools/dev/build_all.py:5-6`、`tests/elf_diff.py:22` |
| stage-0 A64 架构/编码器/Codegen | `tools/stage0/qlm_arm64.py:20-31`、`:62-292`、`:300-783`、`:790-799` |
| stage-0 独立编码器 23 函数 / 23 例 | `tools/stage0/qlm_arm64_enc.py:66-483`、`tools/dev/verify_arm64_enc.py:39-60` |
| stage-0 >8 实参 fail-fast | `tools/stage0/qlm_arm64.py:470`、`:480`、`:555` |
| qlmc 重定位只认 4 字节 rel32 | `:31222-31276`（`resolve_seq`/`resolve_fn`）、`:6193`（`_patch32`） |
| 旧估算 | `docs/10-platforms.md:324-329`、`:405-415`、`:560`、`:637` |
| PIE 迁移结论 | `docs/handoff/A64-PIE-MIGRATION.md:6`、`:198-244`、`:313-361` |

---

## 8. 未决问题（需要实测，不能写成结论）

1. **qlmc 能否在不改 `_read_text`/`write_file` 的情况下编成 ELF？** 本文判断不能（6 个 FFI 调用点无 target 分支），但需要一次真实 `--target elf` 自编来确认；如果某条路径能绕过，A64-4b 可减 2–3 天。
2. **A64 上采用「4 实参 + 栈」还是「8 实参」内部 ABI？** 本文建议先保持 4 实参（复用 `_emit_call_args` :8336 的 lowering），但 A64 天然有 x0-x7；改成 8 会减少栈实参、提高性能，但要改 `_emit_call_args` 与所有运行库的入参约定。建议 A64-1 用 4，A64-2 评估 8。
3. **f64 格式化能否直接复用 stage-0 的整数算法？** `_gen_f64_fmt` 629 行（:19395）是 x86 实现；需要确认它的算法层（不是指令层）可平移多少。
4. **qemu-user 对 qlmc 规模的自举是否足够？** 33k 行源码、`-j auto`、16MB 堆；需要实测 qemu 的时间/内存；如果不够，A64-4b 需要真机或更长的 CI 超时。
5. **SIMD 内建在 A64 上的产品策略**：NEON 映射（AESE/PMULL/EXT）还是 fail-fast？这影响 std/aes 等模块的 A64 可用性，但不影响 qlmc 自举（qlmc 自身不用）。
6. **Android 真机验证**：本机无 `adb`；P0/P1 的「Android 能跑」仍未验证（`docs/10-platforms.md:454` 明确标注），A64-4 的真机门禁要单列，不能由 qemu 代替。

---

*本文是方案，不是实现；所有「人日」是估算区间，不是承诺。下一步若批准，建议先做 A64-0 + A64-1 的 hello/fib 闭环（12–17 人日），用真实产物校准后续估算。*
