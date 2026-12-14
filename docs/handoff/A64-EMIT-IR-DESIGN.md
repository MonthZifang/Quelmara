# A64 发射层主体：`_emit_ir_a64` 施工图（**只出方案，不含实现**）

- 基线：分支 `a64d`，worktree `/root/Quelmara/wt-a64d`，HEAD `fdd9119`（v5.35.0）
- 范围：A64-1 后半的**主体**——`_emit_ir_a64` + 帧/ABI + 重定位回填 + 最小运行库 + 判据
  （A64-0 的 arch 轴、A64-1 的编码器、A64-C 的容器、序言/尾声都已落地，本文不再重做）
- 本文**不含实现**：没改代码、没改 `VERSION`、没冷编。所有结论都附 `文件:行号`；
  未加文件名的行号一律指 `bootstrap/qlmc/qlmc.qma`
- 人日口径：一名熟悉 Quelmara 后端 + AArch64 的工程师，含自测，不含跨团队等待

---

## 0. 一页结论

| 问题 | 结论 | 证据 |
|---|---|---|
| 接缝在哪 | `_emit_fn` 在**序言之前**按 arch 分派，`_emit_ir` 一行不用改 | `:20184-20187`（`if _cur_arch() == ARCH_A64 { _emit_fn_a64(fc); return }`） |
| 现在 `_emit_fn_a64` 有什么 | 序言 8 条 + 尾声 8 条 + **空函数体**，共 16 条 / 64 B；`a64-fn-selftest` 可产容器 | `:20381`、`:20331`、`:20358`、`:33628` |
| 帧预算够不够 | 够。`_emit_ir` 实测 **244 槽 / 余 172**；`_emit_fn_a64` 只 **30 槽**、`_a64_emit_prologue` **3 槽**；A64 发射器完全独立成函数族，各吃自己的 416 槽 | §1.2（实测 `irdump`）、`:7898`（`SLOT_TEMP=416`） |
| 必须先做哪些 opcode | **hello 只要 6 个**（`LEA/PRINT/CONST/RET/LAB`+`NOP`），**fib 再加 7 个**（`PARAM/ARG/CALL/MOV/ADD/BINI/JCMPI`）+ `JMP` 用于循环 | §2.1（实测 IR dump） |
| 编码器够不够 | 块 1 **一个都不用补**；块 2 补 **1 个**（`udiv`，`i64_fmt` 要能吃 `INT64_MIN`）；块 3–4 再补 **3–5 个**（`msub`/`ldr_w`/`str_w`，可选 `ldrb/strb` 立即数形态）；f64 要补 **10 个**（现有 101 个 `_a64_*` 里**没有任何浮点编码**） | §1.4、grep `fmov\|fadd\|fcmp` = 0 命中 |
| 最大的结构差异 | ① 地址常量从「1 条 `lea rip`」变「ADRP+ADD 两字窗口」；② 重定位层只认 4 字节 `disp32`，A64 要新回填器；③ 拼装阶段补的是 **`0x90` 字节**，A64 上等于插入非法指令 | `:35117`、`:33161`、`:6386` |
| 最大的静默风险 | 立即数超 12 位（`BINI/CMPI/JCMPI` 到处都是，实测 fib 的 `imm=67108864`）、帧槽寻址（`ldur` 只有 ±256B）、`FTOI` 的 NaN 语义与 x86 不同 | §3.8 |
| 代价 | **A64-1 主体（块 1–2 + 运行库 + 判据）11–14 人日**；全量发射器 35–51 人日（见 §4 表） | §4 |

**一句话**：A64 不是「把 x86 指令换成 A64 指令」，而是**四件事一起做**——
（1）位置模型换成 A64 寄存器/帧基址，（2）常量与地址换成 ADRP+ADD/立即数装载，
（3）重定位层加一套整字回填器，（4）运行库换成 AAPCS64 + `svc`。
`_emit_ir` 本身一行不动，x86 产物逐字节不变仍是硬红线。

---

## 1. 接缝、预算与可复用的东西（实测）

### 1.1 分派点与函数族边界

```
_lower_*  →  _opt  →  _alloc  →  _emit_fn(fc)                     :20169
                                   ├─ if _cur_arch()==ARCH_A64 → _emit_fn_a64(fc)   :20184
                                   │                              ├─ _a64_emit_prologue :20331
                                   │                              ├─ ⟵ _emit_ir_a64(fc, i) 循环（本文）
                                   │                              └─ _a64_emit_epilogue :20358
                                   └─ 否则 → x86 序言 + _emit_ir(fc,i) :19203 + x86 尾声
```

`_emit_fn` 的分派在**序言之前**（`:20184`），理由是 A64 换的是整个帧/ABI 而不是逐条指令
（`docs/handoff/A64-0-ARCH-AXIS.md:93-101`）。这条设计现在帮了大忙：
**A64 的帧可以完全独立设计，不必迁就 x86 的 `push rbp` / shadow space。**

`_emit_ir`（x86）当前形状：`:19203` 起 756 行，已拆成 **14 个 `_emit_ir_case_*` + 10 个 `_emit_*` 分块 helper**（共 24 块，
`:17849-19178`），合计约 **2,032 行**。这就是 A64 的「移植面」。

### 1.2 帧预算（实测，`irdump` 清单模式；`槽 = (frame-32)/8`）

| 函数 | frame | 槽 | 余量(416) |
|---|---:|---:|---:|
| `main` | 2080 B | **256** | 160 |
| `_emit_ir` | 1984 B | **244** | **172** |
| `_emit_fn` | 496 B | 58 | 358 |
| `_emit_fn_a64` | 272 B | **30** | 386 |
| `_a64_emit_prologue` | 56 B | 3 | 413 |
| `_lower_builtin` | 552 B | 65 | 351 |
| `parse` | 2712 B | 335 | 81 |
| `build_elf` | 176 B | 18 | 398 |
| `resolve_fn` / `resolve_seq` | 320 / 232 B | 36 / 25 | 380 / 391 |

结论：**A64 发射器没有任何帧压力**，但**不要往 `_emit_ir` / `_lower_builtin` 里塞**
（`:7898` `SLOT_TEMP=416`；历史上 417 就编不过自己，`docs/06-status.md:4698`）。
A64 这边按 opcode 族拆函数，每个函数独立吃 416 槽——这正是现有 `_emit_f64` / `_emit_syscall`
的模式。

### 1.3 位置模型（`vloc`）与寄存器映射

`_alloc` 的产物 `fc.vloc` 是 **x86 形状**的，A64 只能**映射**，不能重排（R4：vreg 分配顺序是
隐式契约，`docs/11-agent-rules.md:36`）：

| `vloc` 取值 | 含义 | 解码函数 |
|---|---|---|
| `> 0` | 通用寄存器 `loc-1` | `:16644` `_to_reg` |
| `< 0` | 帧槽 `-loc-1`，地址 `rbp - 8*(slot+1)` | `:8070` `_slot_disp` |
| `>= 64`（`XLOC`） | XMM `loc-64` | `:7614` |

**ELF 目标下变量池只有 5 个**（`:8153` `_cs_index`：`RSI/RDI` 在 `target==1` 时返回 -1），
临时池 4 个（`:8178` `_tmp_reg`）。实测出现的寄存器编号：`3,12,13,14,15`（变量）+ `8,9,10,11`（临时），
`0/1/2`（RAX/RCX/RDX）是**发射器保留**、永不出现在 `vloc` 里。

**A64 映射表（建议，1:1，不改分配器）**

| x86 编号 | 角色 | A64 | 依据 |
|---|---|---|---|
| 3 (RBX) | 变量 0 | **x19** | callee-saved |
| 12/13/14/15 | 变量 1–4 | **x20–x23** | callee-saved |
| 8/9/10/11 | 临时 0–3 | **x9–x12** | caller-saved（区间跨调用的值不进临时池，`:8177` 注释） |
| 0/1/2 (RAX/RCX/RDX) | 发射器 scratch | **x13/x14/x15** | 不进 `vloc`，可自由用 |
| — | 帧基址 | **x28** | callee-saved；序言 `:20331` 的循环把 x19..x28 **全集**保存，x28 已在内 |
| — | 编址 scratch | **x16/x17** | IP0/IP1，序言不保存，只用在一两条指令内 |
| — | 实参/返回 | **x0–x3 / x0** | AAPCS64 |
| — | 帧指针 / 返回地址 | **x29 / x30** | 序言已建（`:20334` 的 `add x29, sp, #0`） |

**不要用 x18**：Android 上它是 ShadowCallStack 保留寄存器（`tools/stage0/qlm_arm64.py:729`
的注释已经踩过这个坑）。**f64 不要用 d16/d17**：它们与 x16/x17 同体，映射表里 XMM 只到 15。

**为什么不扩到 9–10 个变量寄存器**：A64 有 10 个 callee-saved（x19–x28），看着比 x86-ELF 的 5 个
宽裕，但 `N_VARREG`（`:8141`）与 `_cs_reg`（`:8143`）是**共享**的，改池会改 `_alloc` 的决策 →
改 x86 产物 → 破 `product_ab` 红线。要做必须 arch 条件化，属于独立性能块，不进 A64-1。

### 1.4 编码器覆盖（现有 101 个 `_a64_*`，`:6398-7460`）

| 组 | 数量 | 覆盖 |
|---|---:|---|
| 23 核心 + 38 扩展 + 11 校验/回填 | 72 | movz/movk/mov_imm、add/sub（imm/reg）、cmp、ldr/str（无符号缩放）、ldur/stur、ldr_reg/str_reg、ldrb/strb（**寄存器索引**）、stp/ldp、adr/adrp/adrp_add、b/bl/b.cond/cbz/cbnz、ret、svc、nop、and/orr/eor/orn、mul、umulh、sdiv、lslv/lsrv/asrv、lsl/lsr/asr（imm）、cset、blr、csel、subs、ldaxr/stlxr/ldar/stlr/clrex、dmb ish、yield、mrs cntvct、5 个 fix 原语 |
| 序言/尾声/自检 | 29 | `_a64_emit_prologue`、`_a64_emit_epilogue`、`a64-enc-selftest` 180 例（`:34542`）、2 个容器自检（`:33594`、`:33628`） |

> **97 vs 101 的口径**：`docs/handoff/A64-1-ENCODER.md:23` 记的是 **97**（23+38+11+25 自检）。
> `grep -c '^fn _a64_'` 现在是 **101**，多出来的 4 个正是 A64-1 后半第一块加的：
> `_a64_emit_prologue`（`:20331`）、`_a64_emit_epilogue`（`:20358`）、
> `_a64_fn_selftest`（`:33628`）、`_a64_elf_selftest`（`:33594`）。

**缺口（按块）**

| 缺什么 | 为什么必须 | 块 | 规模 |
|---|---|---|---|
| `_a64_msub`（`0x9B008000`） | `a % b` = `a - (a/b)*b`；`DIVC` 取余、`i64_fmt` 的除 10 余数 | 3 | 6 行 |
| `_a64_udiv`（`0x9AC00800`） | `i64_fmt` 的无符号除 10（要能吃 `INT64_MIN`，与 x86 `div` 同口径，`:31262` 的 145 行是这么写的） | **2** | 6 行 |
| `_a64_ldr_w` / `_a64_str_w`（`0xB9400000`/`0xB9000000`） | `OP_LOAD imm==4`（`mem_load32`，`:6154` `_mov_load32`） | 3 | 12 行 |
| `_a64_ldrb_imm` / `_a64_strb_imm`（可选） | `LOAD8D/STORE8D` 的 `[base+imm]`；**已有 2 条替代路径**（见 §3.7），不补也行 | 3 | 12 行 |
| f64 全套：`fmov d,x` / `fmov x,d` / `fadd` / `fsub` / `fmul` / `fdiv` / `fcmp` / `fcmp #0` / `scvtf` / `fcvtzs` / `fneg` | 一个都没有（grep `fmov\|fadd\|fcmp` 零命中） | 7 | 60–75 行 |
| `_a64_madd`（带累加器的 MADD） | `OP_ADDRXN`（`a + b*imm`）一条搞定，否则要两条 | 4 | 6 行 |
| `_a64_ubfm` 族 / `uxtb/uxth/sxtb/sxth/sxtw` | `OP_TRUNC` 的 6 种窄化 | 4 | 20–30 行 |

### 1.5 容器已就位，但**重定位层没就位**

A64-C 已经把容器做对：`build_elf` 收 `e_machine` 参数，183 轨写
**ET_DYN + `p_align=0x4000`**（`:33355`、`:33378-33382`、`:33407-33411`）。实测
`readelf -h` = `DYN` / `AArch64` / entry `0x400078`，`qemu-aarch64` 能装载执行
（本机 qemu 10.2.1；**注意：文件必须 `chmod +x`，否则 qemu 静默 rc=1**，`tests/elf_diff.py:130`
已经有这个动作）。

**但三处必须新做：**

1. **重定位只认 4 字节 `disp32`**：`_patch32`（`:6386`）写的是「目标 - (pos+4)」，
   `resolve_seq`（`:33150`）/ `resolve_fn`（`:33161`）只做这一件事。A64 的三种回填都是**整字**：
   `B/BL` 的 imm26、`B.cond/CBZ/CBNZ` 的 imm19、`ADRP+ADD` 的**两字窗口**。
   好消息：`_a64_patch_word` / `_a64_fix_b26` / `_a64_fix_b19` / `_a64_fix_adrp_add`
   **已经存在**（`:6471-6490`、`:7070-7090`），A64-1 记录里明确说「尚未接 `FnCtx.fixes`」
   （`docs/handoff/A64-1-ENCODER.md:177`）。本文的工作就是**把它们接上**。

   **`Fix` 结构不扩字段**（`struct Fix` 只有 `pos/id/kind`，`:7721-7726`）：把「形式」编进 `kind`——
   `kind = 6 + form*8 + tk`，`form ∈ {0:B26, 1:B19, 2:ADRP_ADD}`，`tk` 是原来的 `FK_*`（0..5）。
   回填器里 `form = (kind-6)/8`、`tk = (kind-6)%8`，再用 `_target_of(ctx, id, tk, …)`（`:33081`）
   取目标。这样 x86 的 `resolve_seq`/`resolve_fn` 只需加一个 `if fx.kind >= 6` 的前置分支
   （两函数分别只 25/36 槽，余量充足），**不用改结构体、不用改 x86 回填路径**。
   备选方案是「读占位字的 opcode 位来判断形式」（B/BL=0x14/0x94、B.cond=0x54、CBZ/CBNZ=0xB4/0xB5），
   更省一种 kind，但把语义藏进了字节里，不推荐。
2. **拼装阶段补的是 `0x90` 字节**：`:35117-35119` 为了 16 字节对齐往 `code` 里 `push(0x90)`。
   x86 的 `0x90` 是单字节 NOP；在 A64 上它把后续 instruction stream **整体错位 1 字节**，
   第一条指令立刻非法。A64 必须改成补 **NOP 字**（`0x1F2003D5` 小端 = `D5 03 20 1F`），
   且函数起点只对齐到 4/16 的倍数。同一处逻辑也管 `OP_ALIGN`（`:19382-19414`）。
3. **第二道闸要拆**：`:35197-35204` 现在无条件拒绝 `--target arm64`。拆闸必须**按块**拆，
   不是一次性删——见 §6.8 的棘轮。

### 1.6 为什么这套做法对 x86 零风险

A64 的三处改动全在 `_emit_ir` **外面**：分派（`:20184`，已存在）、拼装对齐（`:35109`，加 arch 判断）、
重定位（新增 arch 分支）。`_emit_ir`（244 槽，贴线）与 `_lower_*`、`_opt`、`_alloc` 一行不动，
`product_ab` 的「x86 产物逐字节不变」才能在每一步都成立。

---

## 2. 91 个 opcode 的分档（按「先能跑什么」）

### 2.1 实测：最小程序的 IR（`irdump`，基线 `fdd9119`）

用 stage-2 的 `qlmc irdump` 跑四个最小夹具，拿到**真实**的 opcode 集合：

**h1 = `fn main(){ print("hi") }`**（5 条 IR）
```
LEA(dst,str 13) → PRINT(a,TY_STR) → CONST 0 → RET → LAB
```

**h2 = `fn main(){ print(42); exit(3) }`**（7 条 IR）
```
CONST 42 → PRINT(TY_INT) → CONST 3 → EXIT → CONST 0 → RET → LAB
```

**fib = `examples/fib.qma`**（`fib` 21 条 + `main` 7 条）
```
PARAM → JCMPI(cc=0x8D) → MOV → RET → LAB → BINI(op=SUB,imm=2) → ARG → CALL
→ BINI(op=SUB,imm=1) → ARG → CALL → ADD → RET → CONST → RET → LAB
```

**l1 = while 循环累加**（19 条 IR）
```
CONST → JMP → ALIGN(16) → LAB → ADD → BINI(ADD 1) → LAB → JCMPI(0x8D) → PRINT → RET → LAB
```

**`examples/hello.qma`**（84 条 IR，含 `std.core`）：在 h1 的基础上多出
`CALLRT`（`str_cat`/`i64_fmt`/`cores`）、`STORED`、`ADDRF`、`MEMCPYN`、`STORE8I`、
`BINI(imm=9)`、`JCMPI(imm=67108864)`、`EXIT(7)` —— 这些是**块 3** 的门票。

### 2.2 档位定义

| 档 | 含义 | 判据（能跑什么） |
|---|---|---|
| **H** | hello 必需 | `print("hi")` 在 qemu 上输出 `hi\n` |
| **F** | fib/循环/整数算术必需 | `fib(25)=75025`、`while` 累加、`collatz` |
| **S** | 字符串/全局数据/内存原语 | `examples/hello.qma`（拼接 + `to_str` + `cores()`） |
| **A** | 聚合/数组/vec/切片/结构体 | `tests/selfhost/s6_vec`、`s7_struct` 等 |
| **I** | 间接调用/闭包/接口 | `s13_closure`、`s24_varreg` |
| **Y** | syscall 层 | `t171_syscall`、文件 IO |
| **D** | f64 | `s21_f64`、`s22_f64print` |
| **T** | 线程/原子 | `s19_spawn`、`s102_parfor_nested` |
| **V** | SIMD（XMM） | 只有 `std/simd` 类，策略是 fail-fast |
| **L** | 自举 | `qlmc_a64` 编自己，sha256 相等 |

### 2.3 全表（91 个 opcode，编号/行号/档位）

| # | opcode | 定义行 | 档 | # | opcode | 定义行 | 档 |
|---:|---|---|:-:|---:|---|---|:-:|
| 1 | `CONST` | `:7486` | **H** | 47 | `PARAMSTK` | `:7539` | **A** |
| 2 | `MOV` | `:7487` | **F** | 48 | `STKALLOC` | `:7540` | **A** |
| 3 | `ADD` | `:7488` | **F** | 49 | `STKARG` | `:7541` | **A** |
| 4 | `SUB` | `:7489` | **F** | 50 | `STKFREE` | `:7542` | **A** |
| 5 | `MUL` | `:7490` | **F** | 51 | `ADDRXN` | `:7545` | **A** |
| 6 | `DIV` | `:7491` | S | 52 | `RTADDR` | `:7547` | I |
| 7 | `MOD` | `:7492` | S | 53 | `LOAD8` | `:7549` | S |
| 8 | `NEG` | `:7493` | **F** | 54 | `STORE8` | `:7550` | S |
| 9 | `NOT` | `:7494` | **F** | 55 | `FCMP` | `:7552` | D |
| 10 | `NZ` | `:7495` | **F** | 56 | `NOP` | `:12960` | **H**（零发射） |
| 11 | `CMP` | `:7496` | **F** | 57 | `BINI` | `:7556` | **F** |
| 12 | `LAB` | `:7500` | **H** | 58 | `CMPI` | `:7557` | **F** |
| 13 | `JMP` | `:7501` | **F** | 59 | `LOADD` | `:7563` | S |
| 14 | `JZ` | `:7502` | F | 60 | `LOADX` | `:7564` | A |
| 15 | `JNZ` | `:7503` | F | 61 | `STORED` | `:7565` | S |
| 16 | `ARG` | `:7504` | **F** | 62 | `STOREX` | `:7566` | A |
| 17 | `CALL` | `:7505` | **F** | 63 | `LOAD8D` | `:7567` | S |
| 18 | `CALLRT` | `:7506` | **S**¹ | 64 | `LOAD8X` | `:7568` | A |
| 19 | `RET` | `:7507` | **H** | 65 | `STORE8D` | `:7569` | S |
| 20 | `PRINT` | `:7508` | **H** | 66 | `STORE8X` | `:7570` | A |
| 21 | `EXIT` | `:7509` | **H**¹ | 67 | `FBIN` | `:7577` | D |
| 22 | `LEA` | `:7510` | **H** | 68 | `ITOF` | `:7579` | D |
| 23 | `LEN` | `:7511` | S | 69 | `FTOI` | `:7580` | D |
| 24 | `PARAM` | `:7512` | **F** | 70 | `DIVC` | `:7584` | S |
| 25 | `JCMP` | `:7513` | F | 71 | `LOAD8I` | `:7595` | A |
| 26 | `ADDRV` | `:7514` | S | 72 | `STORE8I` | `:7596` | A |
| 27 | `ADDRF` | `:7515` | **S** | 73 | `JCMPVLEN` | `:7600` | A |
| 28 | `ADDRX` | `:7516` | A | 74 | `JCMPSTR` | `:7601` | S |
| 29 | `LOAD` | `:7517` | S | 75 | `FNEG` | `:7618` | D |
| 30 | `STORE` | `:7518` | S | 76 | `F64IMM` | `:7621` | D |
| 31 | `COPY` | `:7519` | S | 77 | `JCMPI` | `:7624` | **F** |
| 32 | `ZERO` | `:7520` | S | 78 | `BSSADDR` | `:7625` | S |
| 33 | `RETAGG` | `:7521` | A | 79 | `CALLV` | `:7635` | I |
| 34 | `RETSRET` | `:7522` | A | 80 | `SPIN` | `:7637` | T |
| 35 | `ZERON` | `:7523` | S | 81–85 | `XMMLD/ST/RR/RI/SH` | `:7648-7656` | V |
| 36 | `CALLIAT` | `:7524` | —（A64 上 fail-fast，复用 `:18781`） | 86 | `CSUBNS` | `:7663` | A |
| 37 | `LEAFN` | `:7525` | I | 87 | `TRUNC` | `:7670` | A |
| 38 | `CALLR` | `:7526` | I | 88 | `ALIGN` | `:7682` | F |
| 39 | `MEMCPYN` | `:7529` | S | 89 | `MEMMOVEN` | `:7691` | S |
| 40 | `AND` | `:7531` | F | 90 | `SYSCALL` | `:7707` | Y |
| 41 | `OR` | `:7532` | F | 91 | `SYSARG` | `:7711` | Y |
| 42 | `XOR` | `:7533` | F | | | | |
| 43 | `SHL` | `:7534` | F | | | | |
| 44 | `SAR` | `:7535` | F | | | | |
| 45 | `SHR` | `:7536` | F | | | | |
| 46 | `BNOT` | `:7537` | F | | | | |

¹ `CALLRT`/`EXIT` 出现在 h1/h2 的**运行库侧**：`EXIT` 是 `exit(3)` 那条语句，`CALLRT` 是
`print(str)` 的实现方式（走 `RT_PSTR`）——它们不是「语言层多出来的 feature」，而是**块 1
就绕不过去的运行库出口**。

**按档统计（逐个数过，合计 91）**

| 档 | 个数 | 明细 |
|---|---:|---|
| **H** | **7** | CONST, LAB, RET, PRINT, EXIT, LEA, NOP |
| **F** | **26** | MOV, ADD, SUB, MUL, NEG, NOT, NZ, CMP, JMP, JZ, JNZ, ARG, CALL, PARAM, JCMP, AND, OR, XOR, SHL, SAR, SHR, BNOT, BINI, CMPI, JCMPI, ALIGN |
| **S** | 22 | DIV, MOD, CALLRT, LEN, ADDRV, ADDRF, LOAD, STORE, COPY, ZERO, ZERON, MEMCPYN, LOAD8, STORE8, LOADD, STORED, LOAD8D, STORE8D, DIVC, JCMPSTR, BSSADDR, MEMMOVEN |
| **A** | 17 | ADDRX, RETAGG, RETSRET, PARAMSTK, STKALLOC, STKARG, STKFREE, ADDRXN, LOADX, STOREX, LOAD8X, STORE8X, LOAD8I, STORE8I, JCMPVLEN, CSUBNS, TRUNC |
| **I** | 4 | RTADDR, LEAFN, CALLR, CALLV |
| **D** | 6 | FCMP, FBIN, ITOF, FTOI, FNEG, F64IMM |
| **Y / T / V / —** | 2 / 1 / 5 / 1 | SYSCALL+SYSARG；SPIN；XMMLD/ST/RR/RI/SH；CALLIAT |

**块 1 只做 7 个（H），块 2 再加 26 个（F）** —— 这就是「hello / fib 闭环」的全部 opcode 面，
占 91 的 **36%**。

---

## 3. 逐 opcode 的 A64 方案

### 3.1 先立三件套（所有 opcode 共用）

| helper（建议） | 作用 | 实现要点 |
|---|---|---|
| `_a64_to_reg(fc, rd, v)` | `v` → A64 寄存器 `rd` | `loc>0` → `_a64_mov(rd, map(loc-1))`；`loc<0` → `_a64_ldr(rd, 28, fram_off(slot))`；`loc>=XLOC` → `_a64_fmov_x_d`（需新编码）；`loc==0` → **fail-fast 点名 opcode** |
| `_a64_from_reg(fc, dloc, rs)` | 寄存器 → `v` 的位置 | 三种落点对称；`loc==0` fail-fast |
| `_a64_val_reg(fc, v)` | `v` 已在哪个 A64 寄存器？否则 -1 | 对应 x86 `:16635` `_reg_hint`，省一条 mov |
| `fram_off(slot)` | 帧槽字节偏移 | **`F - 8*(slot+1)`**，见下 |

**帧布局（关键决定）**

```
入口 sp ──────────────► [x29+96 .. )  调用方的栈实参（第 5 个起）
                         [x29+88]     saved x28        ┐
                         ...                          │ 序言 96B，已在 :20331 落地
                         [x29+16]     saved x19        │
                         [x29+8]      saved x30(lr)    │
                         [x29+0]      saved x29        ┘
              x29 ─────►
        (sub sp, sp, #F)
               x28 = sp   ─► [x28+0 .. x28+F)  函数帧槽（slot i 在 F-8*(i+1)）
```

- **为什么用 x28 当帧基址**：A64 的 `LDR/STR` 无符号偏移是 `imm12×8`（0..32760，`:6642`/`:6655`），
  负偏移只有 `LDUR/STUR` 的 `imm9`（**−256..255，只够 32 个槽**，`:6680`）。
  而 `parse` 要 335 槽、`_emit_ir` 244 槽。用 `x28 = sp` 后**所有槽偏移都是非负且 ≤ 4096**，
  一条 `ldr/str` 直达，不需要每次重算地址，也不需要新编码器。
- `F = align16(_frame_bytes(fc))`（`:20137`，已含 4KB fail-fast）；`F` 一定是 16 的倍数，
  满足 AAPCS64 的 SP 16 字节对齐。`sub sp,sp,#F` 在 `F==4096` 时要用 `imm12<<12` 形态
  （`_a64_sub_imm(..., 1, 1)`）。
- **`mov x28, sp` 必须用 `add x28, sp, #0`**，不能用 `_a64_mov(28,31)`——后者是
  `orr x28, xzr, xzr`，帧基址会变成 0。这与序言里 `mov x29, sp` 的坑**完全同型**
  （`:20331-20358` 的注释，`tests/a64_fn_prologue_test.py` 第 3 层专门盯它）。
- `OP_ADDRV` 要「槽的地址」→ `_a64_add_imm(rd, 28, fram_off(imm), 0)`。

**调用点（4 实参口径，`_emit_call_args:9803` 一行不改）**

| x86 | A64 |
|---|---|
| `OP_ARG imm=k` → `RCX/RDX/R8/R9`（`:8121`） | `x{k}`（k=0..3；sret 占 k=0，`argbase` 机制原样复用） |
| `OP_STKALLOC stk` → `sub rsp, stk` | `sub sp, sp, #stk`（**照抄**，`stk=32+8n` 已 16 对齐） |
| `OP_STKARG imm=32+8k` → `[rsp+imm]` | `_a64_str(x, 31, imm-32)` —— **减掉 Win64 的 32B shadow space** |
| `OP_PARAMSTK imm=m` → `[rbp+48+8*nsaved+8m]`（`:19544`） | `[x29 + 96 + 8*m]`（96 = 保存区，BL 不压返回地址，无 shadow space） |

> 为什么不改成 8 实参（x0–x7）：`_emit_call_args` 是**共享 lowering**，改阈值会改 x86 的 IR。
> 4 实参口径让「IR 逐条不变」这条判据继续成立（§6.3），代价只是多几条 `str/ldr`。
> 8 实参是 A64-2 之后的独立优化，必须 arch 条件化。

### 3.2 块 1（H 档）：`LEA / PRINT / CONST / RET / LAB / NOP`

| opcode | x86 怎么发 | A64 怎么发 | 难点 |
|---|---|---|---|
| `LEA` | `lea r, [rip+disp]`（7 字节）+ `FK_STR`（`:19070`） | **ADRP+ADD 两字**：先 `_a64_put(0x90000000 \| rd)` 占位、再 `_a64_put(0x91000000 \| (rd<<5) \| rd)` 占位，记 `Fix{pos=首字, id, kind=FK_A64_ADRP+FK_STR}`；回填走 `_a64_fix_adrp_add`（`:7085`） | **结构差异最大**：x86 一条变两条、回填从 1 字变 2 字。ET_DYN 下 PC 相对天然正确（load_bias 抵消），**不需要** `__qlm_pie_init` 那种 bias 修正 |
| `PRINT` | 按 `imm`(TY_*) 三选一：STR→`RCX`+`RT_PSTR`、BOOL→`RCX`+`RT_PBOOL`、其余→`RAX`+`RT_PINT`（`:19053`） | 统一 **x0** 传参 + `_a64_bl` 到运行库（`FK_A64_B26+FK_RT`）；三个例程各自从 x0 取 | 低。注意 f64 **不走** `OP_PRINT`：`print(1.5)` 在 lowering 里已被拆成 `f64_fmt`+`mem_str`+`PRINT(TY_STR)`（`:12576-12584`），A64 只需实现 TY_STR/BOOL/INT |
| `CONST` | `_mov_imm` 到寄存器，或 `mov qword [rbp+slot], imm`（`:19116`） | 寄存器 → `_a64_mov_imm(rd, imm)`（1–4 字，`:6520`）；帧槽 → `_a64_mov_imm(x17,imm)` + `_a64_str(x17,28,off)` | 立即数 64 位：`_a64_mov_imm` 已覆盖；**注意 `imm` 可能为负**（Quelmara 的 int 是有符号 64 位），实现是取 16 位分段，负值天然正确 |
| `RET` | `mov rax, a` + `jmp [C_EP]`；若尾声紧随其后则**不发 jmp**（`:18901`） | `_a64_mov(0, src)`（或 `movz x0,#0`）+ `_a64_b` 到 `C_EP`；同样可以吃掉「落到尾声」的那条分支 | 低。`C_EP` 在共享 lowering 里已分配（`:12818`），A64 只需在 `_emit_fn_a64` 的 body 之后 `_setlab(C_EP)` |
| `LAB` | `_setlab(labs, code, imm)`，不发字节（`:19378`） | **一行不改** | 隐含约束：所有指令 4 字节 → 标签必须 4 对齐。见 §1.5 的 `0x90` 坑 |
| `NOP` | 直接 `return`（`:19207`） | 同 | — |

**块 1 的运行库最少三件**：`_a64_gen_entry`、`_a64_gen_print_str`、`exit`（内联）。见 §5。

### 3.3 块 2（F 档）：控制流 + 调用 + 整数算术

| opcode | x86 怎么发 | A64 怎么发 | 难点 |
|---|---|---|---|
| `PARAM` | `_from_reg(dst, _arg_reg_of(imm))`（`:19540`） | `_a64_from_reg(fc, dloc, imm)`（x0–x3） | 低 |
| `ARG` | `_to_reg(_out_arg_reg(imm))`（`:19465`） | `_a64_to_reg(fc, imm, a)` | 低 |
| `CALL` | `call rel32` + `FK_FN`，返回值 `_store_rax`（`:19469`） | `_a64_bl` 占位 + `FK_A64_B26+FK_FN`；返回值从 **x0** 落 dst | 低。`BL` 的 ±128MB 足够（单 PT_LOAD 全在 2MB 内） |
| `JMP` | `jmp rel32` + `FK_LAB`（`:19415`） | `_a64_b(pc,target)` 回填 imm26 | 低 |
| `JZ/JNZ` | `cmp a,0` + `jcc` + `FK_LAB`（`:19453`） | **`cbz/cbnz` 一条**（`_a64_cbz:6832`），省掉 cmp | 低。但 `cbz` 与 `b.cond` 的 imm19 位域相同（23:5），可用**同一个回填器** |
| `JCMP` | `cmp a,b` + `jcc` + `FK_LAB`（`:19430`） | `_a64_cmp`/`_a64_cmp_imm` + `_a64_bcond_ph(cond)` + imm19 回填 | **条件码映射**（§3.4）；操作数在帧槽时先 `ldr x17` 再 `cmp` |
| `JCMPI` | `cmp a, imm32` + `jcc`；另有 `FLAG_TEST` 融合形态 `(a&b)==0` → `test`（`:18289`） | `cmp a,#imm`（≤4095）否则 `mov_imm x17`+`cmp`；`FLAG_TEST` 形态 → `mov_imm x17,b`+`and`+`cmp #0` | **立即数 >12 位是高频形态**（实测 `examples/hello.qma` 的 `JCMPI imm=67108864`，`fib` 的 `JCMPI imm=1`）。这是最容易「编得过、跑错」的一处 |
| `CMPI` | `cmp a,imm` + `setcc` + `movzx`（`:19237`） | `cmp` + `_a64_cset(d, cond)`（`:6975`，内部 `CSINC` 带取反条件，已对拍过） | 低。`cset` 是 64 位宽，不需要 x86 的 `movzx` |
| `CMP` | `cmp a,b` + `setcc` + `movzx`（`:19352`） | `_a64_cmp` + `_a64_cset` | 低 |
| `ADD/SUB/MUL` | `_emit_binop`：`add/sub r,r` 或 `imul`（`:18170`） | `_a64_add_reg/_a64_sub_reg/_a64_mul`（各一条） | 低。**别名情形**（`dst==b`）要照抄 x86 的处理（`:16734` `_bin_alias` 用 RAX 中转 → A64 用 x13） |
| `NEG` | `neg r64`（`:19282`） | `_a64_sub_reg(rd, 31, ra)`（`sub xd, xzr, xm`） | 低。**不能用 `_a64_mov` 传 31**（31 在移位寄存器形态里是 XZR，这里正好要 XZR） |
| `NOT/NZ` | `cmp a,0` + `sete/setne`（`:19340`） | `_a64_cmp_imm(ra,0)` + `_a64_cset(d, 0/1)` | 低 |
| `AND/OR/XOR` | `_emit_ir_case_bit`：`and/or/xor r,r` 或 `r,[mem]`（`:19025`） | `_a64_and_rr/_a64_orr/_a64_eor`；帧槽操作数先 `ldr x17` | 低 |
| `BNOT` | `not r64`（`:19325`） | `_a64_orn(rd, 31, ra)`（`mvn`） | 低 |
| `SHL/SAR/SHR` | 计数**必须在 CL**，`D3 /4,/7,/5`（`:19302`） | `_a64_lslv/_a64_asrv/_a64_lsrv`（**任意源寄存器**，比 x86 宽） | 低，但**语义要对齐**：x86 的 64 位移位把 CL 掩成 6 位，`x<<64 == x<<0`；AArch64 的 `LSLV` 用 `Rm mod 64`，**天然一致** |
| `BINI` | 子操作码在 `ins.b`：add/sub/and/or/xor 用 `_alu_imm`，shl/sar/shr 用 `_shift_imm`，mul 用 `imul r,r,imm32`（`:18789`） | 算术：`_a64_add_imm/_a64_sub_imm`（≤4095）否则 `mov_imm+reg`；逻辑：**A64 没有 `and imm` 的简单形态**（bitmask immediate 编码复杂且现有编码器没有）→ 一律 `mov_imm(x17,imm)` + `_a64_and_rr`；移位：`_a64_lsl_i/_a64_asr_i/_a64_lsr_i`（一条）；乘：`mov_imm+_a64_mul` | **本块最脏的一格**：`x & 0xffff`、`x \| 4096` 这类高频形态在 x86 上是一条，在 A64 上视实现是 2 条。建议 A64-1 先做通用路径（mov_imm+reg），把 peephole 留给后面 |
| `ALIGN` | 补 `0x90` 到 16，>8 就跳过（`:19382-19414`） | 补 **NOP 字**（`0x1F2003D5`），4 字节粒度；`pad ≤ 12` 才补 | 中等：`len(code)%16` 的前提（函数起点 16 对齐）在 A64 上要求拼装阶段补的是 NOP 字（§1.5） |
| `SPIN`（T 档） | `pause`（`F3 90`，`:19510`） | `_a64_yield()`（`:7052`，`YIELD`） | 低。虽然属 T 档，实现只有一条，可随块 2 一起做 |

### 3.4 条件码映射（x86 `cc` → A64 `cond`）

lowering 里实际出现的 `cc` 只有 **9 个 jcc + 10 个 setcc**（grep `OP_JCMP/OP_CMP/OP_CMPI` 全部调用点）：

| x86 cc | 助记符 | 来源 | A64 cond（4 位） | 说明 |
|---|---|---:|---|---|
| `0x84` | `JE` | `_cmp_cc(P_EQ)` `:9503`、`:10464`、`:22855` | **EQ = 0** | — |
| `0x85` | `JNE` | `:9504`、`:11252`、`:23006` | **NE = 1** | — |
| `0x82` | `JB`（unsigned <） | `:10337`、`:10419`、`:13791`、`:22472`、`:23258` | **LO/CC = 3** | 越界检查全用它（一条覆盖负数） |
| `0x83` | `JAE`（unsigned ≥） | `:22837`、`:22864` | **HS/CS = 2** | — |
| `0x87` | `JA`（unsigned >） | `:22510`、`:22603` | **HI = 8** | `std/str` 区间检查 |
| `0x8C` | `JL` | `:9505`、`:11891`、`:23888` | **LT = 11** | 有符号 |
| `0x8D` | `JGE` | `:9508`、`:12192`、`:12352` | **GE = 10** | 循环上界 |
| `0x8E` | `JLE` | `:9506`、`:12200` | **LE = 13** | — |
| `0x8F` | `JG` | `:9507` | **GT = 12** | — |
| `0x92/0x93` | `SETB/SETAE` | `_fcmp_cc`（f64 用）；`_setcc` 表 `:9913` 附近 | LO / HS | f64 侧见 §3.5 |
| `0x94/0x95` | `SETE/SETNE` | `:9913`、`:10221`、`:22908` | EQ / NE | — |
| `0x96/0x97` | `SETBE/SETA` | `:9922`、`:9925` | LS = 9 / HI = 8 | — |
| `0x9C/0x9D` | `SETL/SETGE` | `:10104`、`:23362` | LT / GE | — |
| `0x9E/0x9F` | `SETLE/SETG` | `:10105`、`:10106` | LE / GT | — |

**三条要点**

1. **没有奇偶标志**。x86 的 `JP/JNP`（`0x8A/0x8B`、`0x9A/0x9B`）在 A64 上**无对应**；
   但 lowering 从不发它们——它们只出现在 `_emit_f64` 的 FCMP 序列内部（`:18554-18565`），
   而那段在 A64 上整段重写（§3.5）。所以**映射表是完备的**，实现里仍要保留
   「未知 cc → 编译期 `_die(2)`」的断言（x86 侧有先例：`:19357`、`:19433`）。
2. **`cset` 的取反是 `cond ^ 1`**（`_a64_cset:6975` 已实现，A64 的条件码取反恰好是异或 1，
   `docs/handoff/A64-1-ENCODER.md:70-71`）。
3. **标志不被普通指令破坏**：`cmp` 与 `b.cond` 之间的 `ldr/mov/add`（不带 S）都不改 NZCV，
   比 x86 更安全（x86 的 `_to_reg` 是 mov，同样安全；但 A64 连 `add` 都不改标志，可少写中间搬运）。

### 3.5 f64（D 档）

x86 侧：XMM 槽位由 `XLOC=64` 编码（`:7614`），f64 走 `_emit_f64`（`:18390`，210 行），
`movsd/movq/xorps/cvtsi2sd/cvttsd2si/addsd/ucomisd` + **PF 修正**。

A64 侧：**d0–d31**，映射 `XMM n → d n`（`n ≤ 15`，避开 d16/d17）。

| opcode | x86 | A64 | 难点 |
|---|---|---|---|
| `F64IMM` | `movabs rax,bits` + `movq xmm,rax`（`:18495`） | `_a64_mov_imm(x17,bits)` + `_a64_fmov_d_x`（新） | 低 |
| `FBIN` | `addsd/sub/mul/div` + XMM_SCR/XMM_SCR2 别名处理（`:18441-18493`） | `_a64_fadd/fsub/fmul/fdiv`（d 形态） | 低。**别名处理要照抄**：`dst==b` 时 x86 会换 scratch（`:18465-18467`），A64 同样要先算到 scratch |
| `FCMP` | `ucomisd` + `setcc` + **`setnp`/`setp` 修正**（`:18531-18595`） | `_a64_fcmp(d_dst?, ...)` + `_a64_cset(cond)` —— **一段搞定，不需要 PF** | 见下 |
| `ITOF` | `cvtsi2sd`（`:18394`） | `_a64_scvtf`（新） | 低（`abs(x) < 2^53` 精确，大数都是「就近舍入」，两侧一致） |
| `FTOI` | `cvttsd2si`（`:18421`） | `_a64_fcvtzs`（新） | **语义有真实差异，见下** |
| `FNEG` | `btc rax,63` 翻符号位（`:18509`） | `_a64_fneg`（新） | 低 |

**FCMP 在 A64 上更简单（这是好消息）**：AArch64 的 `FCMP` 置 NZCV 后，
`EQ/NE/LT/LE/GT/GE` 六个条件**对 NaN 的语义与 IEEE 一致**：

| 比较 | A64 cond | NaN 时的结果 | 与 x86 一致？ |
|---|---|---|---|
| `a == b` | EQ | false | ✅（x86 要 `sete`+`setnp`+`and` 才对） |
| `a != b` | NE | true | ✅ |
| `a < b` | LT（N≠V） | false | ✅ |
| `a <= b` | LE | false | ✅ |
| `a > b` | GT | false | ✅ |
| `a >= b` | GE | false | ✅ |

所以 x86 那段 40 行的「setnp/setp 修补」在 A64 上**整段消失**，`FCMP` 只剩
`fcmp` + `cset` + 落点 = 2–4 条指令。**但**：`FCMP` 的 `imm` 是 **setcc 码**（0x92–0x97），
映射表要按 §3.4 走，不要照抄整数表（x86 的 f64 用 `setb/setbe/seta/setae` 而不是 `setl/setle`）。

**`FTOI` 的 NaN/溢出差异（必须显式决策）**

| 输入 | x86 `cvttsd2si` | A64 `fcvtzs` |
|---|---|---|
| `NaN` | `INT64_MIN`（0x8000…，integer indefinite） | **0**（ARM 的 FP→int 是饱和转换，NaN→0） |
| `+1e30` | `INT64_MIN` | `INT64_MAX`（饱和） |
| `-1e30` | `INT64_MIN` | `INT64_MIN` |

`(int)nan`、`(int)1e30` 在两侧**输出不同**。三条路：
（a）A64 上补 3 条指令（`fcmp` 判 NaN/范围 + `csel`）复刻 x86 —— 最贵但差分门禁干净；
（b）接受差异并在判据里**显式登记**这个 SKIP；
（c）改语言语义（不可能）。
建议 **（a）**：只影响 `OP_FTOI` 一处，+6 行，换来「f64 差分零豁免」。若选（b），
`tests/a64_run_diff.py` 的 known-red 表里必须有一条具名条目（棘轮，见 §6.10）。

### 3.6 系统调用层（Y 档）

x86：`rax`=号、`rdi/rsi/rdx/r10/r8/r9`、`syscall`；并且**必须 push/pop r8–r11**
（临时池，`:18742-18775`，v4.233 的「syscall 恒返回 0」就是这么来的）。
A64：**x8**=号、**x0–x5**=参、`svc #0`、返回值 **x0**。

| 项 | x86 | A64 |
|---|---|---|
| 参数暂存 | 6 个连续帧槽，`imm=(base<<16)\|idx` | **完全相同**（`OP_SYSARG` 的 imm 语义不动，`:18721`） |
| 装参数 | `_mov_load` 6 次到 rdi/rsi/rdx/r10/r8/r9 | `_a64_ldr(x0..x5, 28, off)` 6 次 |
| 号 | `_mov_imm(RAX, num)` | `_mov_imm(x8, num)` |
| 陷入 | `syscall`（`0F 05`，`:6331`） | `_a64_svc(0)`（`:6853`） |
| **保护临时池** | `push r8/r9/r10/r11` + `pop`（4 对） | **不需要**：Linux arm64 的系统调用 ABI **只改 x0**（其余寄存器内核保存/恢复），所以 x9–x12（我们的临时池）天然安全。这一格 A64 比 x86 简单 8 条指令 |
| 返回值 | `mov rdx,rax` → pop → `_store_rax`（顺序有讲究，`:18765`） | `_a64_from_reg(fc, dloc, 0)` 一条 |

**号表**：IR 里的 `num` 是 **x86 号**（lowering 共享）。两种做法：
（a）在 A64 发射器入口 `_a64_sysno(n)` 做翻译（**推荐**：一个函数，未知号 fail-fast，
x86 一行不动）；（b）改 lowering 按 arch 发不同号（会动共享路径，收益为零）。
号表直接抄 `docs/10-platforms.md:249-291`（已有 45 行对照，含 ABI 差异标注）：

```
write 1→64   read 0→63   exit_group 231→94   exit 60→93
mmap 9→222   munmap 11→215   clone 56→220   futex 202→98
clock_gettime 228→113   nanosleep 35→101   sched_yield 24→124
openat 257→56   close 3→57   getpid 39→172
socket 41→198   bind 49→200   listen 50→201   accept 43→202
connect 42→203   getpeername 52→205   sendto 44→206   recvfrom 45→207
setsockopt 54→208   poll 7→ppoll 73   epoll_create1 291→20
epoll_ctl 233→21   epoll_wait 232→epoll_pwait 22   eventfd2 290→19
timerfd_create 283→85   timerfd_settime 286→86
mkdir 83→mkdirat 34   unlink 87→unlinkat 35   access 21→faccessat 48
```

**六个 ABI 形状不同的（不能只换号）**：`mkdirat`/`unlinkat`/`faccessat` 首参要插
`AT_FDCWD=-100`；`ppoll` 3 参→5 参；`epoll_pwait` 5 参→6 参；`epoll_event` 布局
`12/4 → 16/8`（`:5786-5787`）。这些属于 A64-3，但**发射层的 syscall 必须一开始就把
「6 参」留够**（`OP_SYSARG` 的 imm 已是 0..5，够用）。

### 3.7 块 3/4（S/A 档）的简表

| opcode | A64 发法 | 备注 |
|---|---|---|
| `LEN` | `_a64_ldur(rd, ra, -8)` | str 长度在 `[p-8]`（`:30932`）；simm9 正好覆盖 -8 |
| `LOAD` | `_a64_ldr`；`imm==4` 时 `_a64_ldr_w`（新） | `mem_load32` 要零扩展（`:6154`） |
| `STORE` | `_a64_str`；f64 值走 `str d` | x86 用 `movsd`（`:19824`），A64 同理要看 `fc.vty` |
| `LOADD/STORED` | `_a64_ldr/_a64_str` + `imm` | **`imm` 必须在 [0,32760] 且 8 对齐**，否则要拆成 `mov_imm+add+ldr`；结构体字段偏移一般没问题 |
| `LOADX/STOREX` | `_a64_ldr_reg/_a64_str_reg`（`[Xn, Xm, LSL #3]`） | **一条**，x86 也是靠 SIB 一条 |
| `LOAD8D/STORE8D` | `_a64_add_imm(x17, base, imm)` + `_a64_ldrb_reg(rt, x17, 31)`（索引用 XZR = +0） | 2 条；补 `_a64_ldrb_imm` 后 1 条 |
| `LOAD8X/STORE8X` | `_a64_ldrb_reg/_a64_strb_reg` | 一条 |
| `LOAD8/STORE8` | 同上（地址在寄存器） | — |
| `LOAD8I/STORE8I` | 同上（`[a+b]`） | — |
| `ADDRF` | `_a64_add_imm(rd, ra, imm)` | imm ≤ 4095，否则 `mov_imm+add` |
| `ADDRV` | `_a64_add_imm(rd, 28, fram_off(imm))` | 帧基址技巧 |
| `ADDRX` | `_a64_add_reg(rd, ra, rb, 3)`（`add xd, xa, xb, lsl #3`） | **一条**，比 x86 的 `shl+add` 少一条 |
| `ADDRXN` | `mov_imm(x17, imm)` + **MADD**（`xd = xb*x17 + xa`） | 需新编码 `_a64_madd` |
| `COPY/ZERO/ZERON/MEMCPYN/MEMMOVEN` | `x0/x1/x2` + `bl RT_MEMCPY/ZERO/MEMMOVE` | 与 x86 同构（x86 是 `R8/R9/RCX`，`:19839`、`:19852`） |
| `DIV/MOD` | `_a64_sdiv` + `_a64_msub` | **x86 是 cqo+idiv（有陷阱）**；A64 两条、无陷阱。除零已在 lowering 显式拦（`:10464`），所以无行为差异；**唯一残留**是 `INT64_MIN / -1`（x86 触发 #DE，A64 得 `INT64_MIN`），要登记或用前置判据 |
| `DIVC` | 2 的幂：`asr+and+add`（`:17937` 的序列 1:1 平移）；非幂：`umulh`+`mul`+移位 | 算法层完全可复用（`_a64_umulh:6908` 就是为它准备的） |
| `CSUBNS` | `subs` + `csel(GE)` | stage-0 已证同构（`tools/stage0/qlm_arm64.py:494-505`） |
| `TRUNC` | `uxtb/uxth/ubfm` / `sxtb/sxth/sxtw` | 需新编码（或 `lsl+asr` 两条） |
| `JCMPVLEN/JCMPSTR` | `ldr/ldur x17,[b,#±8]` + `cmp` + `b.cond` | `+8`/`-8` 分开 |
| `RETAGG/RETSRET` | `x0=sret` + `bl memcpy` + `b C_EP` | 与 x86 同构（`:19160`） |
| `BSSADDR` | ADRP+ADD + `FK_A64_ADRP+FK_BSS` | 与 LEA 同构 |
| `RTADDR/LEAFN` | ADRP+ADD + `FK_A64_ADRP+FK_RT/FK_FN` | **PIE 安全**：纯 PC 相对，不需要启动期 bias 修正 |
| `CALLR` | `ldr x17,[ra]` + `blr x17` | 闭包值第一个字是 code |
| `CALLV` | `blr x17`（x17 = 代码地址） | — |
| `STKALLOC/STKARG/STKFREE` | `sub sp`/`str x,[sp,#imm-32]`/`add sp` | 见 §3.1 |
| `PARAMSTK` | `ldr xd,[x29,#96+8*m]` | 见 §3.1 |
| `XMM*`（5 个） | **A64 上编译期 `_die(2)`**，诊断点名「SIMD 在 A64 未实现」 | 与 `_fail_iat_on_elf`（`:18781`）同型的 fail-fast，绝不静默 |

### 3.8 难点清单（按「静默错值」概率排序）

| # | 难点 | 为什么危险 | 缓解 |
|---:|---|---|---|
| 1 | **立即数 > 12 位** | `BINI/CMPI/JCMPI/DIVC` 的 `imm` 是 64 位；A64 的 `ADD/SUB/CMP` 立即数只有 12 位（或 12<<12）。写成 `_a64_add_imm(rd,rn,imm&0xFFF,0)` 就是静默截断。实测 `examples/hello.qma` 的 `JCMPI imm=67108864`（= 0x4000000，movz #0x400,lsl #16 一条） | 统一 `_a64_imm_op(ra, imm)` helper：≤4095 → 1 条；`imm&0xFFF==0 && imm>>12≤4095` → 1 条带 lsl12；否则 `mov_imm(x17)`+reg。**禁止**任何 `& 0xFFF` 手写截断 |
| 2 | **帧槽寻址** | `ldur` 只有 ±256B（32 槽）；`parse` 335 槽、`_emit_ir` 244 槽 | 统一 x28 帧基址 + 非负 `ldr/str`（§3.1）；`fram_off` 里断言 `0 ≤ off ≤ F` |
| 3 | **拼装补 `0x90`** | A64 指令 4 字节对齐，插 1 字节就整段错位（症状：第一条指令非法，qemu 报 SIGILL） | `:35117` 与 `OP_ALIGN` 都按 arch 补 NOP 字；门禁断言「函数起点 4 对齐」 |
| 4 | **ADRP 的两字窗口** | 只回填第一字 → `ADD` 的 imm12 是 0，地址落在页首；且 `pos+4` 没有 fix 记录 | 一个 `Fix` 表两项（pos / pos+4），或一个「窗口」项由回填器写两字（推荐后者，`_a64_fix_adrp_add:7085` 就是两字） |
| 5 | **`mov xD, sp` 写成 ORR** | 31 在移位寄存器形态是 XZR；`mov x28, sp` 写成 `_a64_mov` → 帧基址变 0，所有槽访问落到地址 0 附近（qemu 里是 SIGSEGV，真机可能命中可映射页 = 静默错值） | 用 `_a64_add_imm(28,31,0,0)`；`tests/a64_fn_prologue_test.py` 已有同类断言（针对 x29），把它扩到 x28 |
| 6 | **`FTOI` 的 NaN/饱和** | x86 → `INT64_MIN`，A64 → 0（§3.5） | 补 3 条 `fcmp+csel` 或显式 SKIP |
| 7 | **x86 `setcc` 到 A64 `cset` 的 cc 表** | `OP_CMP` 的 imm 是 setcc（0x90–0x9F），`OP_JCMP` 是 jcc（0x80–0x8F）；差 0x10。混用就是「条件整个反过来」 | 复用 x86 的断言（`:19357`、`:19433`），并在 A64 侧再加一遍；映射表用 `cc & 0x0F` 索引一张 16 项常量表 |
| 8 | **`OP_STKARG` 的 32B shadow space** | IR 的 imm 里含 Win64 的 32，A64 上不减就是「实参写到了栈顶 +32」——被调方读到垃圾 | `imm-32` 写死在一处并加注释；判据用「>4 实参」的专门夹具 |
| 9 | **`op_align` 的前提** | `OP_ALIGN` 用 `len(code)%16` 当真实地址模 16，前提是函数起点 16 对齐（`:19382-19384`）。A64 改变补丁方式后前提必须重验 | 门禁：随机取 10 个函数，用 `readelf`/符号表核对「函数起点 % 16 == 0」 |
| 10 | **f64 寄存器 d16/d17** | 与 x16/x17（IP0/IP1）同体；映射若越界到 d16 就会在编址时被踩 | 映射表硬限 `n ≤ 15`，越界 fail-fast |
| 11 | **`cset` 的 64 位宽** | x86 要 `movzx`（`:19302`），A64 `cset` 直接写 X 寄存器；但 `PRINT(bool)` 之类若假定「高 32 位脏」就会读到垃圾 | A64 上 `cset/cbz/cbnz` 都是 X 形态，无此问题；只要别照抄 x86 的 `movzx` |
| 12 | **`B.cond` 的 ±1MB** | 单个函数体一般 <1MB；但若把「入口 + 运行库」也算进同一函数（不可能）。忽略 | `_a64_pc_rel:6450` 已做范围检查 |

---

## 4. 分块顺序与每块判据

**排序原则：按「能跑什么」排，不按 IR 编号排。** 每块是一个小版本、一条独立可红的判据。

| 块 | 内容（opcode / 子系统） | 改哪些函数 | 行数 | 人日 | 判据（能跑什么 + 怎么验） |
|---:|---|---|---:|---:|---|
| **1** | H 档：`LEA/PRINT/CONST/RET/LAB/NOP` + 位置模型 + A64 重定位层 + `_start`/`print_str` | 新 `_a64_to_reg/_a64_from_reg/_a64_store/_fram_off`、`_emit_ir_a64` + 5 个 case、`resolve_seq_a64/resolve_fn_a64`、`_a64_gen_entry/_a64_gen_print_str`、`:35117` 对齐、`:35197` 拆闸（只放 H 档） | 520–620 | **4–5** | `print("hi")` 在 qemu 输出 `hi\n`；`readelf -h` = AArch64/DYN/0x400078；`qemu -strace` 只见 `write(64,...)`；`a64-enc-selftest` 仍 180/180 |
| **2** | F 档：`PARAM/ARG/CALL/JMP/JZ/JNZ/JCMP/JCMPI/CMPI/CMP/MOV/ADD/SUB/MUL/NEG/NOT/NZ/SHL/SAR/SHR/AND/OR/XOR/BNOT/BINI/ALIGN` + `print_i64`/`i64_fmt`/`print_bool` | `_emit_ir_a64` 分派 + 8 个 case（沿用 x86 的 `_emit_ir_case_*` 分法）、`_emit_a64_bcond`、`_a64_imm_op`、`_a64_gen_print_i64/_a64_gen_i64_fmt`、`_a64_udiv` | 620–720 | **4–5** | `fib(25)==75025`、while 累加、`collatz`；`qemu -strace` 见 `exit_group(94)`；x86 产物逐字节不变（`product_ab`） |
| **3** | S 档：`CALLRT/LEN/DIV/MOD/DIVC/BSSADDR/RTADDR/JCMPSTR/COPY/ZERO/ZERON/MEMCPYN/MEMMOVEN/ADDRF/ADDRV/LOAD/STORE/LOAD8/STORE8/LOADD/STORED/LOAD8D/STORE8D` + 运行库 `memcpy/str_cat/str_eq/strcmp/die/alloc(mmap)/zero` | 8 个 case + `_a64_gen_{memcpy,str_cat,str_eq,die,alloc,zero}`、`_a64_msub/_a64_ldr_w/_a64_str_w` | 700–900 | **5–6** | `examples/hello.qma` 端到端（拼接 + `to_str` + `cores()`）；`s6_vec`/`s7_struct` 能编；`_strace` 见 `mmap(222)` |
| **4** | A 档：`ADDRX/ADDRXN/LOADX/STOREX/LOAD8X/STORE8X/LOAD8I/STORE8I/JCMPVLEN/RETAGG/RETSRET/PARAMSTK/STKALLOC/STKARG/STKFREE/CSUBNS/TRUNC` | 6 个 case + `_a64_madd/_a64_{uxtb,uxth,sxtb,sxth,sxtw}` | 350–450 | **3–4** | `s13_closure`（聚合形参/返回 + >4 实参）、`s105_arena_loop`（压栈/溢出）、`s25_divmod`（负数取模） |
| **5** | I 档：`LEAFN/CALLR/CALLV` | 3 个 case | 100–140 | **1.5–2** | `s24_varreg`、接口派发（`t54/t104` 那批） |
| **6** | Y 档：`SYSCALL/SYSARG` + `_a64_sysno` + 文件 IO 内建 | `_a64_emit_syscall`、`_a64_sysno`、`_bi_*_a64` 委托 | 180–260 | **2–3** | `t171_syscall`；`-strace` 断言号与参数（write(64) / exit_group(94) / openat(56,-100) …） |
| **7** | D 档：`FBIN/FCMP/ITOF/FTOI/F64IMM/FNEG` + f64 运行库 | 1 个 case 族 + 10 个编码器 + `_a64_gen_f64_fmt/_a64_gen_fop/_a64_gen_{itof,ftoi,fneg}` | 650–850 | **5–7** | `s21_f64`/`s22_f64print`；`print(-0.0/nan/inf/1e300)` 与 x86 **逐字节**相同；`FTOI` 的 NaN 决策落地 |
| **8** | T 档：`SPIN` + `spawn/join` 运行库 + 原子 | `_a64_gen_spawn/_a64_gen_join`、`ldaxr/stlxr` 序列 | 450–600 | **3–4** | `s19_spawn`、`s102_parfor_nested`；100 次 spawn/join 无泄漏 |
| **9** | V 档：`XMM*` 5 个 | 1 个 fail-fast 分支（NEON 映射作为可选项） | 30 / 400 | **0.5–3** | A64 上「明确拒绝」+ 诊断点名；`std/simd` 夹具登记为 SKIP |
| **10** | L 档：交叉自举 | 无新发射（调试 + 补齐） | — | **5–8** | `sha256(qlmc_a64) == sha256(qlmc_a64_2)`，先 `-j1` 再 `-jauto` |
| | **合计** | | **~3,500–4,100** | **35–51** | 与 P4 方案 §5.1 的 44–68（含宿主可移植 4–7 + 缓冲）一致 |

**块内节奏（每块都必须做）**

1. 先写**判据**（含负控），再写发射——判据先红后绿；
2. 每块结束跑：`product_ab`（x86 逐字节不变）、`check_frame_slots`、`a64-enc-selftest`、
   `a64_arch_test`（闸门仍拒绝未实现的档）、以及本块的 `a64_run_diff`；
3. 每块 commit（R3-2：被杀时未提交 = 全白做）；
4. **不提前做**：块 1 不碰 PIE/16KB 之外的容器细节（已就位），不碰 f64/线程/网络。

---

## 5. 最小运行库设计 + 规模

### 5.1 形状：一条分派 + 一族 `_a64_gen_*`

现有运行库发射在 `main` 里按 `tgt == 1` 分叉（`:34992-35005`），其中 8 个 ELF 例程是
x86 专用（`_gen_*_elf`）。A64 的接法**不在这 8 个里加 `if`**，而是：

```
if tgt == 1 {
    if _cur_arch() == ARCH_A64 { _a64_gen_runtime(ctx) }   // 新：一个调用，内部按 arch 分派
    else { ... 现有 8 个 _gen_*_elf ... }
}
```

理由：`main` 有 256 槽、余 160，加一行判断没问题；但**逐例程加分支**会把 `main` 的帧推高，
也会让「哪些例程 A64 有」变得不可枚举。`_a64_gen_runtime` 内部按 block 用
「先查表、缺就 fail-fast」的方式，和 `_lower_builtin` 的 `-2` 委托模式同型（`:24169`）。

**约定（A64 运行库的统一 ABI）**

- 入参 **x0–x3**，返回 **x0**；可以用 x0–x17 自由；**必须保存 x19–x28/x29/x30**
  （`_a64_emit_prologue/epilogue` 现成可复用，`:20331`/`:20358`）。
- **绝不碰 x28**：它是调用方的帧基址（虽然 x28 是 callee-saved，只要按 AAPCS64 保存就安全，
  但 A64-1 的例程最好干脆不碰，减少一类 bug）。
- `RT_*` 的编号表（`:7988-8068`）**不增不减**：A64 复用同一组编号，`rt_pos` 仍按同一张表。
- clobber 清单**每个例程都写一行注释**（x86 侧的血泪：`:31415-31416` 的 `push rsi/rdi`、`:31237-31238` 的 syscall 保护）。

### 5.2 例程清单与规模

| `RT_*` | 例程 | x86 行数 | A64 估算 | 块 | 备注 |
|---|---|---:|---:|---:|---|
| — | `_start`（`_a64_gen_entry`） | 34（`:30899`） | 30–40 | 1 | `bl main` → `mov x8,#94; svc`；`argc/argv` 存 bss（`:30899-30931` 的同构逻辑） |
| `RT_PSTR` | `print_str` | 31（`:30933`） | 30–40 | 1 | `write(1, p, [p-8])` + 换行；两条 `svc` |
| `RT_PINT` | `print_i64` | 40（`:31407`） | 30–40 | 2 | 转调 `RT_I64FMT` + `write` |
| `RT_PBOOL` | `print_bool` | 64（`:30964`） | 40–55 | 2 | 两次 `call RT_PSTR`，注意栈对齐 |
| `RT_I64FMT` | `i64_fmt` | 145（`:31262`） | 110–140 | 2 | 除 10 循环（`udiv`+`msub`），符号位，`INT64_MIN` |
| `RT_DIE` | `die` | 96（`:31505`） | 70–90 | 3 | eprint + `exit_group 1` |
| `RT_MEMCPY` | `memcpy` | 102（`:31601`） | 80–100 | 3 | 8 字节块 + 尾字节 |
| `RT_ZERO` | `zero` | 130（`:20390`） | 90–110 | 3 | 逐字节 → 建议 8 字节块 |
| `RT_CAT` | `str_cat` | 83（`:31797`） | 60–80 | 3 | 走 `alloc` |
| `RT_EQ` | `str_eq` | 62（`:31971`） | 45–60 | 3 | — |
| `RT_STRCMP` | `strcmp` | 91（`:31880`） | 60–80 | 3 | — |
| `RT_ALLOC` | `alloc` | 333（`:32214`） | 240–300 | 3 | `mmap 222`（16MB arena）、自旋锁（`ldaxr/stlxr` 已有） |
| `RT_MEMMOVE` | `memmove` | 94（`:31703`） | 70–90 | 3 | 正反向 |
| `RT_FREE/RT_OOM` | free/oom | 60+68 | 90–120 | 3 | 可选（`with_oom` 同门控） |
| `RT_EPRINT` | `eprint_str` | 26（`:31447`） | 25–35 | 3 | `write(2,...)` |
| `RT_MEMCMP/MEMCHR/MEMDIFF/MEMXCHG` | 4 个 | 47+47+164+19 | 180–240 | 4 | — |
| `RT_STR2INT/FPARSE` | `str_to_int` / `f_parse` | 187+39 | 150–190 | 6 | 十进制/浮点解析 |
| `RT_FADD..FDIV/F64FMT/FNEG/ITOF/FTOI` | f64 运算 + 格式化 | 22+629+35+18+18 | 400–520 | 7 | `f64_fmt` 是**单点最大**（x86 629 行） |
| `RT_SYSCALL` | 通用 syscall | 34（`:31228`） | 25–35 | 6 | 大部分场景已内联（`OP_SYSCALL`） |
| `RT_NCORES/NOWN` | `ncores` / `now` | 93+96 | 70–90 | 3/6 | `sched_getaffinity` / `clock_gettime 113` |
| `RT_SPAWN_ELF/RT_JOIN` | `spawn` / `join` | 102+52 | 100–130 | 8 | `clone 220` |
| `RT_AADD/ACAS` | `atomic_add` / `atomic_cas` | 22+14 | 30–40 | 8 | `ldaxr/stlxr` |

**规模结论**

- **A64-1（块 1–2）运行库**：entry + pstr + pint + pbool + i64_fmt ≈ **300–370 行**
  （x86 对照 314 行）；
- **全量（块 1–8）**：x86 侧 ELF 运行库约 **2,100 行**（45 个 `_gen_*` 里 ELF 相关的部分），
  A64 估 **1,600–2,000 行**；
- 每个例程都自带 416 槽预算，**不要**写成一个巨型函数（`_gen_f64_fmt` 629 行就是反面教材）。

---

## 6. 判据设计（**本任务最重要的产出**）

### 6.0 先划清「哪一层能钉住什么」

`_emit_ir_a64` 的正确性有四个互相独立的失效面，**没有一个门禁能同时覆盖**：

| 失效面 | 例子 | 只有哪层能抓 |
|---|---|---|
| A. 编码错（指令字不对） | `stp` 的 imm7 拆错 | L0（已有 180/180）+ L1 反汇编 |
| B. 翻译错（用对了指令、选错了寄存器/偏移/条件） | `fram_off` 少减一、cc 差 0x10 | **L1 逐 opcode 反汇编** + **L3 执行差分** |
| C. 语义错（指令和翻译都对，但与 x86 行为不同） | `FTOI` 的 NaN、移位计数、`INT64_MIN/-1` 的溢出 | **L3 + L4（第二实现）** |
| D. 结构错（布局/重定位/对齐/ABI） | `0x90` 补丁、ADRP 只回填一字、shadow space | L6 结构断言 + **执行时崩** |

**关键判断**：`a64-enc-selftest` 只能覆盖 A，**覆盖不了 B/C/D**——它验的是「编码器函数返回的字」，
而不是「IR 被翻译成了正确的指令序列」。所以必须有 L1（看序列）和 L3（看行为）。

### 6.1 L0 编码层（**已有，不动**）

```bash
qlmc a64-enc-selftest                       # 180 行，实测 5 ms，与 Python 逐字节对拍
python3 tools/dev/verify_arm64_enc.py       # 23 条 vs GNU as
python3 tools/dev/a64_enc_gnu_as.py         # 42 条扩展 vs GNU as
python3 tools/dev/a64_enc_diff.py --run <qlmc>   # 180 组 Quelmara vs Python
```

**钉住**：编码器与 ISA 手册一致。
**钉不住**：任何 IR 层的东西。块 1–2 期间每块都要跑（它是「没把已有资产弄坏」的红线）。

### 6.2 L1 指令序列层（**新工具：`tests/a64_emit_test.py`**）

做法：给每个 opcode 造一个**最小 IR 场景**（源程序 1–3 行），用 `qlmc build --target arm64`
产出 ELF，用 `aarch64-linux-gnu-objdump -d` 反汇编，**逐条比对助记符 + 操作数**（期望表进仓库）。

```
形状： fn f(a: int, b: int) -> int { return a <op> b }   # 每个 opcode 一条
期望： 0x4000a8:  cmp  x19, x20
       0x4000ac:  cset x0, lt          # LT = 11
       0x4000b0:  ret
```

为什么它是**必须**的一层：
- 执行差分（L3）只能告诉你「输出不对」，定位要靠人肉反汇编；L1 直接把「第几条指令错」钉死；
- 它还能钉住**执行差分抓不到的死代码**：比如 `OP_ALIGN` 补的字节、`OP_LAB` 的对齐、
  函数尾声的 `ret`——这些没有输出。
- 反汇编器是**第三方**（`aarch64-linux-gnu-objdump`，本机已验证可用），不信自写解码器
  （`tests/a64_fn_prologue_test.py` 的第 4 层就是这个纪律）。

**规模**：块 1 约 8 例、块 2 约 25 例、块 3–4 约 35 例，合计 **60–70 例**，跑一次 < 2 s。
**负控**：把期望表里任意一行的 `x19` 改成 `x20` 必须 FAIL（工具自己会红，这是 R4 的纪律）。

### 6.3 L2 IR 不变量层（**新工具：`tests/a64_ir_invariant.py`**）

判据：**同一个源，`--target elf` 与 `--target arm64` 的 `irdump` 必须逐行相同**
（`irdump` 打的是「优化 + 分配之后、发射之前」的 IR，`:20126`）。

```bash
qlmc irdump X.qma --target elf    > /tmp/ir_x86.txt
qlmc irdump X.qma --target arm64 > /tmp/ir_a64.txt
diff /tmp/ir_x86.txt /tmp/ir_a64.txt                 # 必须空
```

**为什么这是前提而不是装饰**：L3 的推理是「同一份 IR，两套发射，输出必须相同」。
如果 IR 变了，L3 绿了也说明不了发射器对（可能两侧都错在同一个 lowering 上）。
这条判据同时是 A64 工作**不污染共享层**的守卫（`_lower_*`/`_opt`/`_alloc` 一行不动）。

**两个例外必须显式登记**（不要偷偷放过）：
1. 源里调用 `target_arch()` 的夹具：A64 上它降级成 `CONST 2`（`:8554`、`A64-0` 改动点 6），
   IR 必然差一行 —— 这类夹具单独列表，断言「差异只在这一行」；
2. 将来 `_lower_builtin_a64` 走委托的夹具（`:24169` 模式）：IR 会少几条 `CALLIAT`。

另外把**帧**也纳入（`:20137` `_frame_bytes`）：`irdump` 每行都带 `frame=NB`，
两侧必须相同 → 顺带证明 `_alloc` 没被扰动、`SLOT_TEMP` 没被逼近。

### 6.4 L3 执行差分层（**主判据：`tests/a64_run_diff.py`**）

同源两目标，四路对拍：

```
                 ┌── --target elf   → x86 本机跑      → (stdout, rc)   ← 已信任的参考
X.qma ───────────┤
                 └── --target arm64 → qemu-aarch64 跑   → (stdout, rc)   ← 被测
                                   → qemu -strace      → syscall 序列
```

判据三件套（缺一不可）：
1. **stdout 逐字节相同**（`print` 的十进制/字符串输出就是语义探针）；
2. **rc 相同**（`exit(3)`、越界 `exit(7)`、`die` 的 rc=1）；
3. **`-strace` 的调用号序列相同**（把 x86 号映射成 A64 号后比较）：
   `qemu-aarch64 -strace` 的输出形如 `559637 write(1,0x400098,6)hello = 6`，
   归一化（去 pid/指针/地址）后与 x86 侧 `strace -e trace=...` 的调用序对拍。
   这一条抓的是「stdout 碰巧对了但 syscall 打到了别的地方」（比如 `write(2,...)` vs `write(1,...)`）。

**用例来源**：`tests/elf_diff.py` 已经有一套「从 `tests/qlmc_test.py` 的 `CASES` 抓夹具」的机制
（`tests/elf_diff.py:26-40`），A64 直接用同一张表 + 自己的 SKIP 表。

**成本**：每个夹具 ~30 ms（qemu 启动 + 程序），115 个 selfhost 全量 < 10 s；
x86 侧 ~5 ms/个。**这是性价比最高的一层**，应该进 CI 的每个 PR。

**这一层钉不住什么**（必须在文档里写清楚，否则会「以为在验 X，实际只验了 Y」）：
- 只打印不出来的中间值（比如某个 opcode 的结果被丢弃）→ 见 §6.5 的矩阵；
- 两侧同时错（IR 层错）→ 见 L2；
- 只在特定寄存器压力下出现的错 → 需要**压力夹具**（见下）。

**压力补充**：`fc.vloc` 的三类落点（寄存器/帧槽/XMM）要都跑到。
矩阵里必须有：① 20+ 个同时活跃的变量（强制溢出到帧槽，`s105_arena_loop` 那种）；
② 递归 300+ 层（帧基址 + 栈实参）；③ 一个函数 >32 个槽（`x28` 帧基址的关键区间，
`ldur` 的 ±256B 边界正好是 32 槽）。

### 6.5 **钉住「IR 语义正确」的核心：opcode × 值矩阵（`tests/a64_op_matrix.py`）**

L3 是整程序级的，失败了只能知道「这个程序错了」。**要钉住「每个 opcode 的翻译语义」，
需要一个按 opcode 定位的矩阵。** 做法：

```
对每个 opcode ∈ {ADD,SUB,MUL,DIV,MOD,AND,OR,XOR,SHL,SAR,SHR,BNOT,NEG,NOT,NZ,
                 CMP×{6 个比较},JCMP×{6},JCMPI×{6},CMPI×{6},DIVC,
                 LOAD/STORE/LOADD/STORED/LOAD8*/STORE8*/LOADX/STOREX,
                 ADDRF/ADDRV/ADDRX/ADDRXN, TRUNC, CSUBNS,
                 FBIN×{4},FCMP×{6},ITOF,FTOI,F64IMM,FNEG }：
    对每个 (a,b) ∈ 值集：            # 见下
        生成 `fn main(){ print(EXPR(a,b)) }`（或 `exit(EXPR)` 让 rc 承载结果）
        两侧编译 → x86 本机 + qemu → 比 stdout/rc
```

**值集（每个 opcode 都跑，不许裁剪）**

```
0, 1, -1, 2, -2, 3, 7, 8, 10, 63, 64, 65, 4095, 4096, 65535, 65536,
0x7FFFFFFF, 0x80000000, 0x7FFFFFFFFFFFFFFF (INT64_MAX),
0x8000000000000000 (INT64_MIN), -0.0, 0.0, 1.0, -1.5, nan, inf, -inf, 1e300
```

选择理由（每条都对着一个已知坑）：
- `4095/4096/65535/65536`：12 位立即数边界与 `movz/movk` 分段（难点 #1）；
- `INT64_MIN`：`NEG`/`DIV`/`MOD`/`i64_fmt`（x86 `neg` 溢出、`div` 的无符号技巧）；
- `63/64/65`：移位计数（x86 掩 6 位，A64 取模 64，`x<<64` 的语义必须一致）；
- `-1` 与 `INT64_MIN` 一起：`DIVC` 的 magic 与 `FTOI` 的符号；
- `nan/inf/-0.0`：`FCMP` 的六个条件、`FTOI` 的饱和差异（§3.5）；
- 帧槽侧再跑一遍（用「先塞 20 个变量」的包装函数），覆盖 `vloc<0` 的路径。

**为什么它才钉得住「IR 语义」**：配合 L2（IR 逐行相同），这条矩阵的每一格都是
「同一份 IR → 两套发射 → 结果相同」。它把「发射器的语义」变成了**可定位的断言**：
红了就知道是哪个 opcode 的哪个值域，而不是「115 个夹具里第 7 个输出不对」。

**成本**：约 60 opcode × 28 值 × 2 通道 ≈ 3,400 次编译 + 运行。实测 qlmc 编一个 5 行程序 **5–9 ms**（本机 ELF 版、`-j1`、含进程启动），
qemu 启动 + 跑完 ≈ 30 ms，3,400 × (9+30) ms ≈ **2.2 分钟**，`-j8` 压到 **20–30 秒**。每天跑一次、每次改发射器跑一次，成本可接受。

**砍一版**（如果嫌大）：值集保留 `{0,1,-1,2,INT64_MAX,INT64_MIN,4095,4096}`（8 个）→ ~1000 次 → 10 秒。

### 6.6 L4 第二实现差分（stage-0 的 A64 后端）

**先纠正口径（原文与代码不符）**：P4 方案说「stage-0 用 `ET_EXEC` + 绝对地址回填」，
实测**不是**：`tools/stage0/qlm_arm64.py:798` 写的是 `type=3`（**ET_DYN**）、`tools/stage0/qlm_arm64.py:800` 的
`p_align=0x1000`，并且代码里用 `adrp/add` 做 PC 相对（`tools/stage0/qlm_arm64.py:86-100`），另有
`__qlm_pie_init` 在启动期修 vtable 槽的 bias（`tools/stage0/qlm_arm64.py:697-735`）。
真正的口径差异是这四条：

| 维度 | stage-0 A64 | qlmc A64（本文） |
|---|---|---|
| `p_align` | `0x1000` | **`0x4000`**（`:33407-33411`，Android 15+） |
| 实参 | **x0–x7（8 个）**，>8 直接 `SyntaxError`（`tools/stage0/qlm_arm64.py:473`/`:483`/`:558`） | **x0–x3 + 栈**（4 实参口径，复用 `_emit_call_args`） |
| 帧 | 自己的 `allocate(pool=POOL_A64)` + `nslots` | **x86 分配器的 `vloc`** + x28 帧基址 |
| 重定位 | 一遍式、字索引、发射后 patch | `Fix` 表 + 布局后回填 |
| 能力 | 无 f64 / 无 spawn / 无网络 / 无 `@ffi` | 目标全量 |

**所以 stage-0 只能当「行为对拍的第二实现」，不能当逐字节 oracle。**
它的价值恰恰在「四个维度都不同」：同一份源、两套 ABI、两套帧、两套重定位，
**输出相同**才说明「A64 发射的语义」对，而不是「我们自己和自己一致」。

**可用命令（本机实测通过）**

```bash
python3 tools/stage0/qlm_cli.py build examples/fib.qma --target arm64 -o /tmp/fib_s0
chmod +x /tmp/fib_s0 && qemu-aarch64 /tmp/fib_s0        # → 75025
python3 tests/a64_emu.py /tmp/fib_s0                    # → 75025（第三方解码器，见 L5）
```

**覆盖边界**：stage-0 的 A64 只覆盖「无 f64 / ≤8 实参 / 无 spawn / 无 @ffi」的子集，
所以它在块 1–4 用得上，块 6–8 用不上。**SKIP 必须显式登记**（不是静默跳过）。

### 6.7 L5 模拟器三方（`tests/a64_emu.py`）

`tests/a64_emu.py` 是**独立的按位解码器**（与编码器互为校验，`tests/a64_emu.py:9-14`），
已支持本文要用的全部指令类（含 `stp/ldp`、`adrp`、`ldrb/strb`、`svc`），
并且**按 ELF 装载**（ET_DYN 取随机页对齐 load_bias，旧版「固定 0x400078 假绿」已修，
`tests/a64_emu.py:17-18`）。三方关系：

```
qlmc --target arm64 → ELF ─┬─ qemu-aarch64   （真内核 ABI，权威）
                          ├─ tests/a64_emu.py（独立解码器，快，可 CI 无 qemu）
                          └─ objdump 反汇编   （第三方汇编器，验编码/序列）
```

**口径**：`a64_emu` 与 qemu 的 `(stdout, rc)` 必须相同。它抓的是「指令语义」层面的错
（寄存器编号、偏移、标志），比 qemu **快 100 倍**，适合每次提交跑；qemu 留给 PR/CI。

**必须先补一个洞**：`tests/a64_emu.py:424-441` 只实现了 `write(64)`、`exit(93)`、`mmap(222)`。
A64 运行库要用 **`exit_group(94)`**（与 x86 的 `SYS_EXIT_GROUP` 对应，`:30861`），
**模拟器会把它当 `-ENOSYS`**（`_KNOWN_UNIMPL` 未列时返回负数，`tests/a64_emu.py:38-46`）。
→ 块 1 的第一步是给模拟器加 `exit_group`（4 行），否则 L5 整层不可用。
块 3/6 还需要 `read(63)`/`openat(56)`/`close(57)`（各 3–5 行）。

### 6.8 L6 容器 / ABI / syscall 断言（**纯静态，最快**）

| 断言 | 命令 | 抓什么 |
|---|---|---|
| 机器/类型/入口/对齐 | `readelf -h -l` → `AArch64` / `DYN` / `0x400078` / 单 `PT_LOAD` RWX / `p_align=0x4000` | 容器回归 |
| 代码从 0x78 起且与「裸字节」相同 | `a64-fn-selftest -o a.bin --elf a.elf` + `cmp` 偏移切片 | 容器与发射的一致性（已有工具，`:33628`） |
| 序言/尾声 16 条逐字 + 字段解码 + objdump | `tests/a64_fn_prologue_test.py` | 已有 4 层门禁，扩到 x28 |
| syscall 号 | `qemu-aarch64 -strace` → 断言 `write(64`、`exit_group(94`、`mmap(222`，且 **不出现 x86 号** `write(1,` | A64 号映射（`_a64_sysno`） |
| **文件必须可执行** | 产物 `chmod +x` 后再喂 qemu | 本机实测：`chmod 644` 时 qemu **静默 rc=1**（不报错），会被误判成「发射器错」 |
| 函数起点 4/16 对齐 | 用 `-o` 分函数产出 + `readelf`/符号表核对 | `0x90` 补丁坑（难点 #3） |
| 帧预算 | `python3 tools/dev/check_frame_slots.py --functions _emit_ir,_lower_builtin,lex,parse` | 共享热函数没涨 |
| x86 逐字节不变 | `python3 tools/dev/product_ab.py --base <旧> --new <新>` | A64 改动没污染 x86 |

### 6.9 负控：**每个门禁都必须能红**（R4 纪律）

`product_ab.py` 自己做过这件事（把 A 侧换成 stage-0，2/2 判「字节不同」，
`docs/handoff/A64-0-ARCH-AXIS.md:146-149`）。A64 的每一层都要有同样的证明：

| 门禁 | 负控做法（在临时分支上做，不提交） | 期望 |
|---|---|---|
| L1 反汇编 | 期望表里把一个 `x19` 改成 `x20` | FAIL（证明它真的在比操作数） |
| L2 IR 不变 | 往 `_lower_expr` 里插一条 `OP_NOP` | FAIL（证明它真在比 IR） |
| L3 执行差分 | `_a64_to_reg` 里把 RBX→x19 改成 x20 | FAIL，且点名是哪个夹具（证明它真在比 stdout） |
| L5 模拟器 | 把 `write(64)` 改成 `write(63)` | FAIL（证明模拟器真在跑） |
| L6 `-strace` | `_a64_sysno` 里 write 返回 1 | FAIL（证明它在比调用号） |
| 闸门 | 放开一个未实现的 opcode 到 A64 路径 | 编译期 `_die(2)` + 无产物（不是「编出一个跑不动的 ELF」） |

### 6.10 棘轮：**不产出半成品** + SKIP 表必须跟着现实走

1. **闸门按块拆**：`:35197` 现在无条件拒绝 `--target arm64`。每个块只放行本块的 opcode 集合；
   集合外的 opcode 走 `_a64_unsupported(op)` → `eprint` 点名 opcode + `_die(2)` + **不写文件**
   （与 `_fail_iat_on_elf`（`:18781`）同型）。**绝不允许「实现了一半就产出 ELF」**。
2. **SKIP 表进仓库**：每个第 6.x 层的 SKIP 都要写「为什么跳过 / 哪个块会补」。
   一旦某个 SKIP 通过，测试要记 `[FIXED]` 并 **FAIL**，逼着把条目删掉
   （`tests/elf_diff.py:33-38` 的 `--allow-known-red` 就是这个纪律，抄它）。
3. **不许静默降级**：A64 上 `CALLIAT`（`@ffi`）、`XMM*`（SIMD）、未覆盖的 `_a64_sysno`
   一律**编译期**报错，绝不发 `nop` 或 `x0=0` 糊过去。
   x86 侧已有两例血泪：`call [rip+0]`（`:18781`）与 `call 0` 跳回入口点（`:33141`）。

### 6.11 CI 编排（建议）

| 频率 | 跑什么 | 时间 |
|---|---|---|
| 每次 commit / PR | L0（180 例）+ L1（60 例）+ L2（IR 不变）+ L5（模拟器，**无 qemu**） | < 60 s |
| 每个 PR | L3（x86↔A64 差分，selfhost 子集 30 例）+ L6（readelf/-strace/product_ab/帧） | 3–5 min |
| 每晚 / 里程碑 | L3 全量（115 例）+ L4（stage-0 子集）+ 矩阵（§6.5） | 15–25 min |
| 发版前 | L7：x86 `bootstrap_test.py --strict` + A64 交叉自举 sha256 | 30–60 min（qemu 下编 33k 行） |

**L7（不动点）**：`sha256(qlmc_a64) == sha256(qlmc_a64_2)`，先 `-j1` 再 `-jauto`。
这是「发射器稳定」的最终判据，但它**不能替代** L1–L6：不动点只证明「自己和自己一致」，
一个稳定错掉的发射器也能过不动点（`docs/11-agent-rules.md:33` 的「CI 绿 ≠ 产物对」）。

---

## 7. 风险与不建议的做法

1. **不要往 `_emit_ir` 里加 A64 分支**（省 1–2 天，换来 244→>416 爆帧 + x86 自举破裂）。
2. **不要为了 A64 改 `_emit_call_args` / `_alloc` / `_cs_reg`**（共享决策，一改 x86 产物就变）。
   8 实参、9 个变量寄存器都是**独立优化块**，必须 arch 条件化 + `product_ab` 兜底。
3. **不要用 `--slot-limit 512` 当逃生口**（改全局帧预算，最伤不动点）。
4. **不要用「固定基址」的模拟器门禁**（`docs/10-platforms.md:465` 记录过假绿）。
5. **不要在块 1 就做 PIE/16KB 的新花样**（已就位，别动；`p_align=0x4000` 已被验证）。
6. **不要相信「stdout 对了就完了」**：`-strace` 的号、`rc`、以及 §6.5 的矩阵是三个独立面。
7. **不要照抄 x86 的 `movzx` / `setnp` / `push r8-r11`**：这三处在 A64 上要么多余、要么有坑。
8. **不要在 qemu 上验完就宣布 Android 可用**：SELinux/linker/16KB 真机差异本机无 `adb`
   （`docs/handoff/P4-A64-EMISSION-PLAN.md:508`），必须单列「未验证」。

---

## 8. 源码索引（本文引用）

| 结论 | 位置 |
|---|---|
| arch 分派点（`_emit_fn`） | `:20184-20187` |
| `_emit_ir`（x86，756 行） | `:19203-20136` |
| 14 个 `_emit_ir_case_*` + 10 个 `_emit_*` helper（24 块） | `:17849-19178` |
| `_emit_f64` / `_emit_xmm` / `_emit_syscall` | `:18390` / `:18600` / `:18719` |
| `_emit_divc`（magic） | `:17937` |
| `_emit_fn_a64`（序言+尾声+空体） | `:20381` |
| `_a64_emit_prologue` / `_a64_emit_epilogue` | `:20331` / `:20358` |
| `A64_SP/A64_FP/A64_LR/A64_SAVE_BYTES` | `:20295-20300` |
| `_frame_bytes`（`units*8+32`、4KB 闸） | `:20137` |
| `SLOT_TEMP=416` / `MAX_SLOT=512` | `:7898-7899` |
| `vloc` 编码（`>0/<0/>=XLOC`） | `:7614`、`:16644`、`:16665`、`:8070` |
| 变量池 `N_VARREG` / `_cs_reg` / `_cs_index` | `:8141` / `:8143` / `:8153` |
| 临时池 `_tmp_reg` | `:8178` |
| `_out_arg_reg` / `_arg_reg_of` / `_emit_call_args` | `:8121` / `:8113` / `:9803` |
| 91 个 `OP_*` | `:7486-7711`，`OP_NOP` `:12960` |
| `Fix` / `FK_*` / `_addfix` | `:7721-7732` / `:8083` |
| `_patch32`（只认 disp32） | `:6386` |
| `resolve_seq` / `resolve_fn` / `_target_of` | `:33150` / `:33161` / `:33081` |
| `build_elf`（183 轨：ET_DYN + 0x4000） | `:33355`、`:33378-33382`、`:33407-33411` |
| 拼装补 `0x90`（**A64 必须改**） | `:35109-35122` |
| 第二道闸（`--target arm64` 拒绝） | `:35197-35204` |
| 运行库发射顺序（`tgt==1` 分叉） | `:34992-35005` |
| `_gen_entry_elf` / `_elf_write` / `_elf_exit` | `:30899` / `:30870` / `:30861` |
| `_gen_print_str_elf` / `_gen_print_i64_elf` / `_gen_i64_fmt_elf` | `:30933` / `:31407` / `:31262` |
| `_gen_alloc`（mmap） | `:32214` |
| `RT_*` 编号表（39 个） | `:7988-8068` |
| `SYS_*`（x86 号） | `:5746-5782` |
| A64 syscall 号对照（45 行） | `docs/10-platforms.md:249-291` |
| A64 编码器（101 个 `_a64_*`） | `:6398-7460` |
| `_a64_fix_b26/b19/ldr19/adrp_add` | `:7070-7090` |
| `_a64_patch_word` / `_a64_put` | `:6471` / `:6466` |
| `_a64_cset`（`cond^1`） | `:6975` |
| `_a64_ldr/str`（imm12×8，0..32760） | `:6642` / `:6655` |
| `_a64_ldur/stur`（simm9，±256） | `:6680` / `:6688` |
| `_a64_ldr_reg/ldrb_reg`（LSL #3 / 不缩放） | `:6696` / `:6712` |
| `_a64_svc` / `_a64_ret` / `_a64_nop` | `:6853` / `:6846` / `:6859` |
| `a64-enc-selftest` / `a64-fn-selftest` / `a64-elf-selftest` | `:34542` / `:34549` / `:34555` |
| `_a64_fn_selftest` / `_a64_elf_selftest` | `:33628` / `:33594` |
| `C_EP`（尾声标签，共享 lowering 分配） | `:7823`、`:12818` |
| `print(f64)` 的 lowering（拆成 f64_fmt+mem_str+PRINT） | `:12576-12584` |
| 除零的 lowering 显式拦截 | `:10464` |
| `_fail_iat_on_elf`（fail-fast 先例） | `:18781` |
| stage-0 A64：`ARG_REGS`(x0–x7) / >8 实参 fail | `tools/stage0/qlm_arm64.py:44` / `:473` |
| stage-0 A64：ET_DYN + p_align 0x1000 | `tools/stage0/qlm_arm64.py:798-800` |
| stage-0 A64：`__qlm_pie_init` | `tools/stage0/qlm_arm64.py:697-735` |
| 模拟器已实现的 syscall（64/93/222，**缺 94**） | `tests/a64_emu.py:424-441` |
| 模拟器按 ELF 装载（ET_DYN 随机 bias） | `tests/a64_emu.py:17-18` |
| `elf_diff.py` 的夹具来源与 known-red 棘轮 | `tests/elf_diff.py:26-40`、`tests/elf_diff.py:130` |
| 序言/尾声 4 层门禁 | `tests/a64_fn_prologue_test.py:8-30` |
| 帧门禁 | `tools/dev/check_frame_slots.py:1-40` |
| x86 产物 A/B | `tools/dev/product_ab.py`（用法见 `docs/handoff/A64-0-ARCH-AXIS.md:248-257`） |

---

## 9. 未决问题（需要实测，不能写成结论）

1. **`_a64_cset` 在 X 形态下高 32 位是否全写**：`CSINC` 是 64 位运算，理论上全写。
   需要在真机/qemu 上验一次（`print(1 == 1)` 之类不会暴露，要用「先写脏高位再 cset」的探针）。
2. **`epoll_event` 12/4→16/8 的使用点**（`:5786-5787`、`:29992`、`:30019`）：
   属于块 6/A64-3，但要确认**发射层**是否还有别处硬编码 12。
3. **`OP_ALIGN` 的 max-skip 阈值**（x86 是 8 字节，`:19405`）在 A64 上取 12 还是 8：
   需要实测循环体落位（`b78_sum_digits` 那类病态落位在 A64 上是否重现）。
4. **qemu 与真机的 16KB 页差异**：本机 qemu 10.2.1 能装载 `p_align=0x4000` 的 ET_DYN
   （已验证），但**真机 Android 15 的 16KB 页**与 `mmap` 对齐仍要单列验证（无 `adb`）。
5. **`_a64_mov_imm` 的最坏情况**：4 条 `movz/movk`，对 `CONST` 密集的函数（`parse` 那种）
   会显著增码。是否要加「常量池 + `ldr` literal」是一个独立的性能决策，不进 A64-1。
6. **`tests/a64_emu.py` 补 `exit_group(94)` 后，`exit(93)` 的语义**（只退当前线程）要不要保留：
   单线程程序两者等价，但模拟器最好两个都实现，避免「门禁只测了 94」。
7. **`argc/argv` 的 A64 入口**：x86 入口在 `[rsp]`/`rsp+8`（`:30899-30931`），
   AArch64 的启动栈布局**相同**（`sp` 指向 argc），但需要一次实测确认
   （stage-0 用的是 `ldr x0,[sp]` + `add x1,sp,#8`，`qlm_arm64.py:702-706`，可作参照）。

---

*本文是方案，不是实现。所有「行数/人日」是估算区间，不是承诺；所有「能跑」都是指
在 qemu-user 10.2.1 + 本机交叉工具链下可验证，不代表 Android 真机。*
