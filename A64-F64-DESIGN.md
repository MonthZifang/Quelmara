# A64 块 7（f64）施工图（**只出方案，不含实现**）

- 基线：分支 `f64plan`，worktree `/root/Quelmara/wt-f64plan`，HEAD `4fb49d7`（master 合入 cfix2），`VERSION` = 5.56.0
- 范围：A64 后端（`--target arm64`）的 **f64（D 档，块 7）**——opcode 发射、寄存器/槽位约定、运行库、判据
- 本文**不含实现**：没改代码、没改 `VERSION`、没提交除本文之外的文件
- 行号约定：不加文件名的行号一律指 `bootstrap/qlmc/qlmc.qma`（HEAD `4fb49d7`，40694 行）
- 人日口径：一名熟悉 Quelmara 后端 + AArch64 的工程师，含自测，不含跨团队等待
- 关联：MEMORY-BACKLOG `M02`（A64 块 7 f64）、`M30`（ELF 无运行时 strtod）、`docs/07-gaps.md §4.6b`、`docs/handoff/A64-EMIT-IR-DESIGN.md §3.5/§4 块 7`

---

## 0. 一页结论

| 问题 | 结论 | 证据 |
|---|---|---|
| 现在能编 f64 吗 | **一条都不能**。`print(1.5)` / 加法 / 比较 / `to_int` / 取负 / `f64_parse` 全部 `rc=2` 编译期点名（§1.2） | 六条夹具实测 stderr |
| 停在哪个环节 | 停的是 **A64 发射层 + A64 运行库**，不是 lowering：x86/ELF 的 IR 已经是对的（§1.5 逐条 IR），`--target elf` 同一夹具都能编能跑（§1.3） | `irdump` + ELF 实跑 |
| 缺哪些 opcode | `OP_FCMP(55)`、`OP_FBIN(67)`、`OP_ITOF(68)`、`OP_FTOI(69)`、`OP_FNEG(75)`、`OP_F64IMM(76)`；另有 10 处 `f64 ... 属块 7` 的发射期 guard（§1.4） | 分派表 `:22959` 与 fail-fast 清单 |
| 缺哪些 A64 编码器 | **0 个浮点编码器**：`_a64_*` 编码器族（`:6897-:7661`）里 `fmov/fadd/fsub/fmul/fdiv/fcmp/scvtf/fcvtzs` 零命中。需补 **13 个**（§2.4） | grep + `A64-1-ENCODER.md:23` |
| 寄存器怎么放 | **f64 仍是 8 字节标量**：`vloc >= XLOC(64)` → 映射 `d(loc-64)`，`d0-d3` 临时池、`d4/d5` scratch、`d6-d15` 变量池；**值可以随时经 GPR 位模式搬运**（`fmov x,d` / `fmov d,x`） | `:8218-:8221`、`_alloc :17780`、x86 `_to_reg :18045` |
| 调用约定动不动 | **不动**。qlmc 内部 f64 实参/返回值本来就走**整型寄存器**（x86 是 RCX/RDX/…、RAX；A64 对应 x0-x7/x0），不用 AAPCS64 的 d0-d7 | `_to_reg :18045`、`_store_rax :18158`、`_from_reg :18114`；`irdump` p7 |
| 运行库要写什么 | **只写 `RT_F64FMT`**（十进制格式化，移植 x86 `_gen_f64_fmt :24489`）。`RT_FPARSE` **不需要**（arm64 与 ELF 同语义，不可折叠字面量编译期拒绝）；`RT_FADD..FDIV/FNEG/ITOF/FTOI` 在两边都是**死码**（lowering 只引用 `RT_F64FMT`/`RT_FPARSE`） | `:11327`、`:13370`、`:29355`、`:34079`；`_gen_fop :25157` 只写 `rt_pos` |
| 最容易静默错的一处 | **A64 序言没有写 f64 字面量常量槽**（x86 在 `_emit_fn` 序言 `:21650-:21658` 写，A64 在 `:21586` 就分派走了）。不补这一条，`print(1.5)` 会打 `0`——编译通过、产物错值 | 代码路径对比（§3.3） |
| 语义对齐的关键差异 | ① `FCMP` 的 `imm` 是 **setcc（0x92-0x97）**，且 **GT/GE 不能走通用条件码表**（`HI/HS` 对 NaN 为真，x86 的 `seta/setae` 为假）；② `FTOI` 的 x86 `cvttsd2si` 对 NaN/正溢出给 **INT64_MIN**，A64 `fcvtzs` 是**饱和**——必须按 §2.2 的 8 条序列修正 | qemu 探针实测（附录 B） |
| 判据 | 9 组夹具（F1-F9：打印 golden、算术/比较、边界值、D 寄存器路径、形参返回、结构体字段、最小冒烟、内联 `f64_parse`、缺口保持）+ 现有 A64 回归；qemu stdout 与 `--target elf` **逐字节相同**（§5） | §5.1 的 golden 输出均已在 x86 ELF 上实跑得到 |
| 工作量 | **M–L（约 4–5 人日）**：编码器 S、搬运/序言 M、6 个 opcode S-M、`F64FMT` **L**、判据/a64_emu 扩展 M | §5.5 分解 |
| 落地顺序 | 编码器 → vloc 搬运 + 序言 → 简单 opcode（ITOF/FNEG/F64IMM/FTOI）→ FBIN/FCMP → STORE/LOAD/参数/返回 → **F64FMT** → 判据与回归（风险递增） | §5.5 |

**一句话**：块 7 是**纯后端块**——lowering/IR 一行不用改（改了反而会动 x86 产物），
要做的是「13 个浮点编码器 + 一套 D 寄存器位置映射 + 6 个 opcode 发射 + 1 个运行库例程
+ 一次序言补写」，最后用 qemu 与 `--target elf` 逐字节对拍钉死。

---

## 1. 现状实测

### 1.1 方法与基线（可复现）

```bash
# 冷编 master 源码得到"当前编译器"
cd /root/Quelmara/wt-f64plan
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/f64p/qlmc_new
# => [qlmc] ... (1522856 字节, 子集 S12) 编译 3327899 us（进程内） 后端 2228183 us -j4

chmod +x /tmp/f64p/qlmc_new            # 产物默认 644，qemu-aarch64 会静默 rc=1
sha256(/tmp/f64p/qlmc_new) = 1ae9124cbf32357759cce0469ed16ede24d413887894c78a9374e99aef3d9f81
qemu-aarch64 --version = 10.2.1
```

基线自检（证明"工具链 + qemu + 容器"这一层是好的，后面的失败全部来自 f64）：

```bash
printf 'fn main() { print(7) }\n' > /tmp/f64p/hi.qma
/tmp/f64p/qlmc_new build /tmp/f64p/hi.qma --target arm64 -o /tmp/f64p/hi.a64   # rc=0
chmod +x /tmp/f64p/hi.a64 && qemu-aarch64 /tmp/f64p/hi.a64                     # 输出 "7"，rc=0
```

> `/tmp/sub_c.exe` 是预置的原生 qlmc（`version` 自报 “qlmc 0.5 …子集 S20”），
> 用它冷编 HEAD 源码得到的是与源码同版的 A64 后端（本节的 `qlmc_new`）。

### 1.2 六条 f64 夹具：`--target arm64` 的真实 stderr（逐字）

夹具都在 `/tmp/f64p/`，每条都用
`/tmp/f64p/qlmc_new build <夹具> --target arm64 -o /tmp/f64p/<名>.a64` 执行；
**六条全部 `rc=2`，且都没有产物**。stderr 第一行逐字如下：

| # | 夹具源码 | stderr（逐字，只取第一行） | 撞的点 |
|---|---|---|---|
| F1 | `fn main() { print(1.5) }` | `qlmc: A64 编码器: A64 上 f64 存储尚未实现（属块 7）` | `OP_STORE(30)` 的 f64 guard `:22674` |
| F2 | `fn main() { print(1.5 + 2.5) }` | `qlmc: --target arm64 尚未实现 opcode 67` | `OP_FBIN`；落在 `_a64_unsupported :22938` |
| F3 | `fn main() { print(1.5 < 2.5) }` | `qlmc: --target arm64 尚未实现 opcode 55` | `OP_FCMP` |
| F4 | `fn main() { print(to_int(1.5)) }` | `qlmc: --target arm64 尚未实现 opcode 69` | `OP_FTOI` |
| F5 | `fn main() { print(-1.5) }` | `qlmc: --target arm64 尚未实现 opcode 75` | `OP_FNEG` |
| F6 | `import std.f64` + `print(f64_parse("2.5"))` | `qlmc: --target arm64 尚未实现 opcode 68` | `OP_ITOF`（`f64_parse` 里 `to_float(mant)`，std/f64.qma:120） |

`opcode 55/67/68/69/75` 之后跟的是 `_a64_unsupported` 的五行清单（原文见
`:22938-:22951`），其中明确写着「f64（块 7）、SIMD（块 9）」——**诊断没有骗人，
这些 opcode 确实一条都没实现**。

另有四条探针用来区分"**搬运**层"和"**运算**层"的缺口（同样 `rc=2`）：

| # | 夹具源码 | stderr（逐字） | 撞的点 |
|---|---|---|---|
| F7 | `fn main() { let a = 1.5; let b = 2.25; print(a * b) }` | `qlmc: A64 编码器: A64 上 f64 搬运尚未实现（属块 7）` | `OP_MOV(2)` 的 f64 guard `:23339` |
| F8 | `fn half(v: f64) -> f64 { return v / 2.0 }` + `print(half(5.0))` | `qlmc: A64 编码器: A64 上 f64 落点尚未实现（属块 7）` | `OP_PARAM(24)` → `_a64_from_reg :21927` |
| F9 | `fn main() { print(1e300) }` | `qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 ELF 后端没有运行时 strtod` | lowering 的 ELF/A64 共用语义闸 `:11285` |
| F10 | `struct V { x: f64 }` + `let v = V { x: 1.5 }; print(v.x)` | `qlmc: A64 编码器: A64 上 f64 存储尚未实现（属块 7）` | `OP_STORE(30)`（字段初始化） |

**结论**：F1/F7/F8/F10 说明"**把 f64 值搬来搬去**"这条最基础的路都不通
（`_a64_to_reg :21907` / `_a64_from_reg :21927` 遇到 `vloc >= XLOC` 直接 `_die`），
F2/F3/F4/F5 说明"**算**"也不通（6 个 opcode 不在分派表里），F6 说明
"**解析**"不通是因为它内部先撞 `OP_ITOF`。F9 是**已有的 ELF 能力缺口**
（不是块 7 引入，见 §1.7）。

### 1.3 同一批夹具在 `--target elf` 上的真实输出（判据的 golden）

`--target elf` 下同一批语义都能编能跑（x86 后端），这就是块 7 要复刻的字节：

| 夹具（/tmp/f64p） | ELF stdout（逐字节） |
|---|---|
| `p1_print`（`print(1.5)`） | `1.5` |
| `p2_arith`（`print(1.5 + 2.5)`） | `4` |
| `p2b_arith`（变量 `a*b`） | `3.375` |
| `p3_cmp`（`print(1.5 < 2.5)`） | `true` |
| `p4_toint`（`print(to_int(1.5))`） | `1` |
| `p6_neg`（`print(-1.5)`） | `-1.5` |
| `p5_parse`（`import std.f64`；**ELF 也编不过**，见 §1.7） | —（与 f64 语义无关，是字面量折叠缺口） |
| `p7_fn`（`half(5.0)`） | `2.5` |
| `p11_struct`（f64 字段） | `1.5` |

边界值（`/tmp/f64p/e1..e6`，ELF 实跑）：

| 夹具 | 源码 | ELF stdout |
|---|---|---|
| e1 | `print(0.0 / 0.0)` | `nan` |
| e2 | `print(1.0 / 0.0)` | `inf` |
| e3 | `print(-1.0 / 0.0)` | `-inf` |
| e4 | `print(1.0e-320)`（次正规） | `9.999889e-321` |
| e5 | `print(-0.0)` | `0` |
| e6 | `to_int(0.0/0.0)`、`to_int(1.0/0.0)`、`to_int(-1.0/0.0)`、`to_int(1.0e-320)`、`to_int(2.0e18)`、`to_int(-2.0e18)` | `-9223372036854775808`、`-9223372036854775808`、`-9223372036854775808`、`0`、`2000000000000000000`、`-2000000000000000000` |

注意最后三个：**x86 的 `cvttsd2si` 对 NaN/±Inf/越界一律给 INT64_MIN**（整数不定值），
而 A64 `fcvtzs` 是**饱和**（NaN→0、+Inf→INT64_MAX）。这是块 7 唯一必须"主动修"
的语义差（§2.2 FTOI）。

### 1.4 A64 侧现状代码盘点（只读结论）

| 面 | 现状 | 行号 |
|---|---|---|
| 编码器族 | 97 个（`A64-1-ENCODER.md:23` 的合计口径；`:22619` 注释写 101，差在自检/打印辅助是否计入），**浮点 0 个**：`:6897-:7661` 段内 `fmov/fadd/fsub/fmul/fdiv/fcmp/scvtf/fcvtzs` 零命中 | `:6897-:7661`、`A64-1-ENCODER.md:23` |
| 分派 | `_emit_ir_a64` 的 if 链里**没有** 55/67/68/69/75/76，落到 `_a64_unsupported` 点名 | `:22959-:23090`、`:22938` |
| f64 发射期 guard | 10 处（值/落点/窄化/存储/syscall 实参/常量/栈形参/栈实参/搬运/地址落点） | `:21910`、`:21929`、`:22324`、`:22674`、`:22887`、`:23196`、`:23264`、`:23301`、`:23339`、`:23375` |
| 位置模型 | `_a64_reg_of :21876` 只映射 GPR；`_a64_to_reg :21907` / `_a64_from_reg :21927` 遇 `>=XLOC` 直接 fail | 同上 |
| 帧/槽 | `x28` = 帧基址，槽偏移 `F - 8*(slot+1)`（非负，`ldr/str` imm12 直达） | `:21897` |
| 序言/尾声 | `_a64_emit_prologue :21750` / `_a64_emit_epilogue :21782`：`sub sp,#96` + `stp x29..x28` + `sub sp,#F`；**不保存 D 寄存器**，**不写 f64 字面量常量槽** | 同上、`:23737` |
| 运行库白名单 | `_emit_ir_a64_callrt :22448` 只放行 PINT/PSTR/MEMCPY/ALLOC/CAT/EQ/DIE/PBOOL/ZERO/EPRINT/MEMCMP/I64FMT/STR2INT/NCORES/MEMMOVE/STRCMP/FREE；**没有 RT_F64FMT** | `:22448-:22470` |
| 运行库实做表 | `_a64_rt_supported :35346` 同上，**没有 RT_F64FMT** | `:35346` |
| 运行库接线 | `_a64_emit_late_runtime :35428` 按需发 15 个例程（另有 PINT/PSTR 无条件发），**没有 F64FMT 分支** | `:35428-:35520` |
| x86 运行库残留 | `_gen_f64_fmt` 等 x86 例程在 A64 产物里也**无条件发射成死字节**，并把 `rt_pos[RT_F64FMT]` 写成 x86 偏移 → 必须在 late runtime 覆盖 | `:24489`、`:40469-:40477` |
| 运行库已有可复用件 | A64 版 `__i64_fmt`（F64FMT 要 `bl` 它）、`__eprint_str`、`__die`、`__alloc`、`__pstr` | `:34605`、`:35229`、`:35248`、`:34878`、`:35547` |

### 1.5 lowering 已经是对的：逐条 IR（`irdump` 实测）

`/tmp/f64p/qlmc_new irdump <夹具> main`（F1/F2/F3/F4/F7）：

```
# F1 print(1.5)            # F2 print(1.5+2.5)            # F3 print(1.5<2.5)
ADDRV dst=2(s2) imm=1      FBIN dst=1(r63) a=3 b=2 imm=0   FCMP dst=1(r8) a=3 b=2 imm=146
STORE a=2 b=1 imm=8        ADDRV dst=4(s3) imm=2           PRINT a=1 imm=1(TY_BOOL)
CONST dst=3(r8) imm=96     STORE … b=1 imm=8                …
CALLRT dst=4 imm=3(ALLOC)  … ALLOC(3) → F64FMT(23) …
ARG a=4 imm=0              # F4 print(to_int(1.5))          # F7 a*b
ARG a=2 imm=1              FTOI dst=2(r8) a=1 imm=0         FBIN dst=1(r63) …
CALLRT dst=5 imm=23        PRINT a=2 imm=0(TY_INT)          ADDRV … STORE …
PRINT a=… imm=2(TY_STR)
```

三个要点：

1. **`print(f64)` 不经过 `OP_PRINT(TY_F64)`**：lowering 已把它拆成
   `ALLOC(96) + RT_F64FMT + _bi_mem_str + PRINT(TY_STR)`（`:13355-:13375`、
   插值串 `:29340-:29357`、`.to_str()` `:34060-:34091`）。A64 只需实现
   `PRINT(TY_STR)`（已有）+ `RT_ALLOC`（已有）+ **`RT_F64FMT`（要新写）**；
   `print(f64)` 的运行库签名是 `(x0=buf, x1=&f64槽) -> x0=len`，**传地址**。
2. `r63`/`r69`/`r70` 这类名字是 `irdump` 的显示口径：`vloc=64` 显示成 `r63`，
   `vloc=70` 显示成 `r69` —— 也就是 **XMM0 / XMM6**。f64 表达式的临时值住
   `XMM0-3`，f64 变量住 `XMM6-15`（`_alloc :17950-:17981`）。
3. `F1` 的 f64 字面量在 **帧槽**（`a=2` 是 `ADDRV` 的地址 vreg；`b=1` 是字面量值，
   `vloc = -(slot+1)`）。**它不占 D 寄存器**，只占一个 8 字节帧槽 —— A64 上就是
   `ldr/str` 8 字节位模式，一条 FP 指令都不用。

### 1.6 f64 在 x86 侧的"值/槽/池"约定（A64 必须照抄的部分）

| 约定 | x86 实现 | 证据 |
|---|---|---|
| f64 是 8 字节标量（不是聚合、不是指针） | `XLOC=64` 编码 XMM；`_to_reg` 用 `movq r,xmm` 位模式搬运 | `:8218`、`:18045` |
| 三个池 | `XMM0-3` 表达式临时（区间不跨调用）、`XMM4/5` 恒空闲 scratch、`XMM6-15` 变量 + 跨调用临时 | `:6185`、`:6190`、`:8219-:8221` |
| 变量寄存器保存槽 | `C_XSAV0..C_XSAV0+9`，由 `_alloc` 在临时池**之前**分配 | `:8483`、`:17787-:17798` |
| 序言保存 / 尾声恢复 | 只用到的 XMM6-15 才保存 | `:21639-:21646`、`:21667-:21675` |
| 字面量常量槽 | 编译期算好的位模式写进 `C_F64K0` 登记的帧槽（序言写一次） | `:8487`、`:21650-:21658` |
| "运行期解析"标志槽 | `C_FNUM_FLAG0`（只给 `RT_FPARSE` 兜底路径用） | `:8457`、`:21659-:21664` |
| 实参 / 返回值 / 栈实参 | **走整型寄存器 + 帧槽位模式**：`OP_ARG`/`OP_PARAM`/`OP_RET`/`OP_CALL` 都经 `_to_reg`/`_from_reg`/`_store_rax`，f64 只是 `movq` 位模式 | `:18045`、`:18114`、`:18158`、`:20866`、`:20941` |
| 运算 | 内联 SSE（`addsd/subsd/mulsd/divsd/ucomisd/cvtsi2sd/cvttsd2si/movq`） | `_emit_f64 :19791-:20030` |
| 取负 | 翻符号位（`btc rax,63`），不是 `0-x` | `:19910` |

**关键结论**：qlmc 内部 ABI **不是** Win64/AAPCS64 的浮点 ABI，而是
“f64 = 8 字节位模式，走整型槽位”。所以 A64 上：

- 实参/返回值/栈实参**继续用 x0-x7 / x0 / 栈槽**（`fmov x0,d` / `fmov d,x0` 两条就够），
  **不需要**动 AAPCS64 的 d0-d7 分配，也不需要处理“第 9 个浮点实参”的特例；
- `sret`（聚合返回）与 f64 无交集（f64 不是聚合）——`RETAGG/RETSRET` 一行不改；
- 只有真正“算”的地方才需要用 D 寄存器。

### 1.7 已有的两个**非块 7**缺口（必须在判据里写清"未实测/不归本块"）

**(a) 不可折叠 f64 字面量在 ELF/arm64 上编译期拒绝（`07-gaps §4.6b`，M30）**

`1e300`、`123456789.123456789`、`9223372036854775808.0` 这类字面量编译期算不出
IEEE 位模式，`fc.target == 1`（ELF 与 arm64 共用）时在 `:11285-:11299` 直接 `_die(2)`：

```
qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 ELF 后端没有运行时 strtod
qlmc: 剩余三类：① 有效数字超过约 16 位（|m| > 2^53，如 123456789.123456789）
...
```

实测：`print(1e300)` 在 **arm64 与 elf 上都 `rc=2`，同一条消息**（F9）——所以
**arm64 的 target 语义确实是 ELF 那一条**（`:39938` “`--target arm64` = 容器 ELF（tgt=1）
+ arch=2”），块 7 不需要、也不应该为 A64 单独实现 `RT_FPARSE`。

**(b) `import std.f64` 目前在 ELF 上编不过（同属 §4.6b）**

`std/f64.qma:162` 有一句 `while v >= 9223372036854775808.0`，这个 19 位有效数字
字面量不可折叠 → **任何 import std.f64 的程序在 ELF/arm64 上都会在任何发射之前
`_die(2)`**（实测：`import m.helper` 里有一个未被调用的 `1e300` 函数也会被编到
→ 模块函数是**全量编译**的）。这意味着：

- `f64_parse("2.5")` 的**完整**判据在块 7 落地后仍会被 (b) 挡住，**这不是 A64 回归**；
- 块 7 的判据改用**内联解析器夹具**（把 `_pow10/_is_digit/_is_space/f64_parse` 抄进
  夹具，不 import std）——本文已实测该夹具在 ELF 上可编可跑（§5.1 F8），
  它才是"f64 解析语义"的判据；(b) 的修复归 M30，不归块 7。

---

## 2. 施工图 a：opcode 发射层

### 2.1 文件组织（照抄现有 A64 风格，避免 `_emit_ir_a64` 长胖）

`_emit_ir_a64`（`:22959`）是 if 链，**加 6 个分支**；每个分支调用独立函数，
新函数统一放 `_emit_ir_a64_*` 家族（与 `_emit_f64 :19791` 同一模式：**每个 opcode 族
各吃自己的 416 槽**，不往 `_emit_ir_a64` 里塞局部变量）：

```
新函数                                  行数量级  说明
_emit_ir_a64_f64_lane(fc, ins)          ~40    选 D 工作寄存器（dst/b 别名处理）
_emit_ir_a64_f64imm(fc, ins)            ~25    OP_F64IMM
_emit_ir_a64_fbin(fc, ins)              ~70    OP_FBIN
_emit_ir_a64_fcmp(fc, ins)              ~60    OP_FCMP
_emit_ir_a64_itof(fc, ins)              ~25    OP_ITOF
_emit_ir_a64_ftoi(fc, ins)              ~50    OP_FTOI（含 cvttsd2si 语义修正）
_emit_ir_a64_fneg(fc, ins)              ~25    OP_FNEG
```

分派增量（放在块 2 的 `OP_SUB/OP_MUL` 分支附近）：

```quelmara
if op == OP_FBIN { return _emit_ir_a64_fbin(fc, ins) }
if op == OP_FCMP { return _emit_ir_a64_fcmp(fc, ins) }
if op == OP_ITOF { return _emit_ir_a64_itof(fc, ins) }
if op == OP_FTOI { return _emit_ir_a64_ftoi(fc, ins) }
if op == OP_FNEG { return _emit_ir_a64_fneg(fc, ins) }
if op == OP_F64IMM { return _emit_ir_a64_f64imm(fc, ins) }
```

### 2.2 逐 opcode 的 A64 指令选择（**imm 语义按 x86 原样**）

#### `OP_F64IMM(76)`：`dst(f64) = imm 的位模式`

x86：`movabs rax,bits` + `movq xmm,rax`（`:19896-:19908`）。
A64：位模式就是整数，**不需要 FP 指令**：

```
_a64_mov_imm(code, x17, imm)          ; 1..4 条 movz/movk
fmov d(n), x17                        ; dst 在 D 寄存器
str  x17, [x28, #slot_off]            ; dst 在帧槽（直接存位模式）
```

> **现状**：当前 lowering **不再发射** `OP_F64IMM`（`grep OP_F64IMM` 只有常量定义、
> x86 发射分支、A64 guard 三处）——v2.56 起字面量走"帧常量槽 + `OP_LOAD`"。
> 它属于**死 opcode**，但 x86 发射器仍支持；块 7 建议同样实现（约 25 行，
> 保持两后端同构），代价极低。

#### `OP_FBIN(67)`：`dst = a <op> b`，`imm ∈ {0:+ 1:- 2:* 3:/}`

x86：`addsd/subsd/mulsd/divsd`，含 `dst==b` 的别名换 scratch（`:19842-:19895`）。
A64：同构，把 `XMM n → d n`：

| `imm` | x86 | A64 |
|---:|---|---|
| 0 | `addsd` | `fadd dW, dW, dX` → `0x1E602800` |
| 1 | `subsd` | `fsub` → `0x1E603800` |
| 2 | `mulsd` | `fmul` → `0x1E600800` |
| 3 | `divsd` | `fdiv` → `0x1E601800` |

发射序列（**必须照抄 x86 的别名规则**，`A64-EMIT-IR-DESIGN.md §3.5` 已提醒）：

```
dW = dst 在 D ? d(dst-64) : d4          ; dst 不在 D → 用恒空闲 scratch d4
dB = b 在 D ? d(b-64) : —               ; 只在 b 在 D 时才有
if dB == dW: dW = d4                    ; dst 与 b 同一 D → 必须换 scratch（`v = 0.0 - v` 形状）
a → dW:  a 在 D ? fmov dW,d(a) : ldr dW,[x28,#slot]        ; a 在帧槽
b → d5/direct:
  b 在 D 且 d(b) != dW → fop dW,dW,d(b)                    ; 直接第二操作数
  b 在帧槽 → ldr d5,[x28,#slot]; fop dW,dW,d5
  b 在 GPR（防御分支） → fmov d5,x(b); fop dW,dW,d5
回写 dst:
  dst 在 D 且 dW == d(dst) → 什么都不发
  dst 在 D → fmov d(dst),dW
  dst 在帧槽 → str dW,[x28,#slot]
```

> A64 **没有**"FP 指令直接吃内存操作数"的形态（只有 `ldr d` literal 与标量访存），
> 所以 x86 的 `addsd xmm,[rbp+slot]` 快路径在 A64 上退化成 `ldr d5,...; fadd`，
> 多一条指令——这是 ISA 差异，不是设计缺陷。

#### `OP_FCMP(55)`：`dst(int) = a <cc> b`，`imm` = **setcc 码**（0x92-0x97）

`_fcmp_cc :10633` 产出的是 **setcc** 而不是 jcc：
`EQ=0x94, NE=0x95, LT=0x92, LE=0x96, GT=0x97, GE=0x93`。

**这是本块最容易写错的一处**：A64 的 `cset` 条件必须用一张**专用表**，
不能套 `_a64_cond_of_setcc :22075`（那张表是给整数 `CMP` 的，把 `0x97 → HI`、
`0x93 → HS`；而 `FCMP` 在 NaN 时 `C=1`，`HI/HS` 都会**为真**，x86 的
`seta/setae` 在 NaN 时为**假**）：

| x86 setcc | `imm` | 含义 | A64 cond | 数值 | NaN 时 | 依据 |
|---|---|---:|---|---:|---|---|
| `sete` | 0x94 | `==` | EQ | 0 | 假（Z=0） | `fcmp` 无序 NZCV=0011 |
| `setne` | 0x95 | `!=` | NE | 1 | **真**（Z=0；x86 靠 `setp` 补成真） | 同上 |
| `setb` | 0x92 | `<` | MI | 4 | 假（N=0） | 有序小于 N=1 |
| `setbe` | 0x96 | `<=` | LS | 9 | 假（C=1,Z=0） | |
| `seta` | 0x97 | `>` | **GT** | 12 | 假（N≠V） | **不能用 HI** |
| `setae` | 0x93 | `>=` | **GE** | 10 | 假（N≠V） | **不能用 HS** |

发射序列：

```
a → d4     (a 在 D: fmov d4,d(a)；a 在帧槽: ldr d4,[x28,#slot])
b → dX     (b 在 D 且 d(b) != d4: 直接用 d(b)；否则 ldr d5,[x28,#slot])
fcmp d4, dX                 ; dX = d(b) 或 d5
cset x17, cond(上表)
_a64_from_reg(dst, 17)                  ; int 落点（GPR / 帧槽），已有
```

x86 那 40 行 `setnp/setp` 修补（`:19954-:19967`）在 A64 上**整段消失**
（A64 的 8 个条件码已天然区分有序/无序，附录 B 已 qemu 实测）。

#### `OP_ITOF(68)`：`dst(f64) = (f64)a(int)`

x86：`cvtsi2sd`（`:19795-:19820`）。A64：**`scvtf d, x`（有符号 64 位）一条**。

```
a → x17     (a 在 GPR: mov；a 在帧槽: ldr)
scvtf dW, x17          ; 0x9E620000 | Rn<<5 | Rd
回写 dst（D / 帧槽）
```

`scvtf` 与 `cvtsi2sd` 都是 64 位有符号 → IEEE-754 双精度、默认 round-to-nearest-even
（两者都受各自 FP 控制寄存器控制，qlmc 不改 MXCSR/FPCR）→ 逐位一致。

#### `OP_FTOI(69)`：`dst(int) = (int)a(f64)`，**向零截断**

x86：`cvttsd2si rax,xmm`（`:19822-:19840`）。A64 的 `fcvtzs` 语义**不相等**：

| 输入 | x86 `cvttsd2si` | A64 `fcvtzs` |
|---|---|---|
| `NaN` | INT64_MIN（整数不定值） | **0** |
| `+Inf` / `x >= 2^63` | INT64_MIN | **INT64_MAX** |
| `-Inf` / `x <= -2^63` | INT64_MIN | INT64_MIN（一致） |
| 正常范围 | trunc(x) | trunc(x)（一致） |

**必须加语义修正**（否则 `to_int(nan)` 在两端一个打 `-9223372036854775808`、
一个打 `0`，差分必红）。修正不用 `fcmp`——**用位模式阈值**，8 条指令、无额外常量槽：

```
a → d0                                  ; d0 = x（帧槽 ldr d0 / D 则 fmov d0,d(a)）
fmov  x16, d0                           ; 0x9E660000 | ...
lsl   x16, x16, #1
lsr   x16, x16, #1                      ; x16 = |bits|（丢符号位）
movz  x17, #0x43E0, lsl #48             ; x17 = 2^63 的 f64 位模式 0x43E0000000000000
cmp   x16, x17
b.lo  .fast                             ; |x| < 2^63 → 正常截断
movz  x17, #0x8000, lsl #48             ; INT64_MIN = 0x8000000000000000
b     .done
.fast:
fcvtzs x17, d0                          ; 0x9E780000 | ...
.done:
_a64_from_reg(dst, 17)
```

**为什么等价**：

- `|bits| >= 0x43E0000000000000` 恰好覆盖 `NaN / ±Inf / |x| >= 2^63`（`|bits|` 去掉符号位后，
  有限值的指数/尾数单调；`NaN/Inf` 的指数是 0x7FF 必然更大）；
- 这些情况 x86 全给 INT64_MIN，修正分支也全给 INT64_MIN；
- `|x| < 2^63` 时 `trunc(x)` 一定在 `[-2^63, 2^63)` 内，`fcvtzs` 不饱和、与 `cvttsd2si` 相同
  （`x == -2^63` 正好走修正分支，结果同样是 INT64_MIN）。

`b.lo` 用的是**无符号比较**（`cmp` 后 `C=0`），`|bits|` 与常量都非负，方向正确；
附录 B 的 9 例 qemu 探针已把 `fcvtzs` 的饱和行为逐条钉住。

> **决策（登记）**：选"修成与 x86 完全一致"（方案 a），而不是"接受 A64 饱和语义并
> 在判据里豁免 NaN"（方案 b）。理由：块 7 的硬判据就是 qemu 与 `--target elf`
> 逐字节相同；差分会覆盖 `to_int(0.0/0.0)`（真实代码里 `to_int` 前不做 NaN 检查的
> 情况很常见），豁免会把一个**真实的跨端分叉**留成"已知红"。

#### `OP_FNEG(75)`：`dst(f64) = -a`

x86：翻符号位（`:19910-:19930`，`btc rax,63`）。A64：`fneg dW, dA` 一条
（`0x1E614000 | Rn<<5 | Rd`），对 NaN 同样只翻符号位、对 `-0.0` 得 `+0.0`，
与 x86 逐位一致：

```
a → d4（D: fmov；帧槽: ldr）
fneg dW, d4
回写 dst（D / 帧槽）
```

#### 通用搬运 opcode：**不改语义，只放开 f64 落点**

这类 opcode 在 A64 上已有实现，只是被 `>= XLOC` 的 guard 挡住；块 7 的改法是
**扩展两个基础函数**，让所有既有分支自然支持 f64：

```
_a64_to_reg(fc, rd, v)    : loc >= XLOC → fmov rd, d(loc-64)      ; 位模式进 GPR
_a64_from_reg(fc, dloc, rs): dloc >= XLOC → fmov d(dloc-64), rs   ; 位模式进 D
```

于是下列路径**不用逐条写新代码**（只要删掉对应 guard）：

| opcode | 现状 guard | 扩展后行为 |
|---|---|---|
| `OP_MOV(2)` | `:23339` | D↔D `fmov`；D↔槽 `str/ldr d`；GPR↔D `fmov` |
| `OP_STORE(30)` | `:22674` | 值在 D → `str d,[x17]`；在帧槽 → `ldr x16` 再 `str x16` |
| `OP_STORED(61)` / `OP_STOREX(62)` | 无（走 `_a64_to_reg`） | 同 STORE（f64 字段/元素） |
| `OP_LOAD(29)` / `OP_LOADD(59)` / `OP_LOADX(60)` | 无 | 落点 D 时 `ldr d(dst),[...]`（可优化）或 `ldr x16` + `fmov` |
| `OP_CONST(1)` | `:23196` | 防御分支：`imm==0` → `fmov d,xzr`；否则 `mov_imm x17,imm` + `scvtf d,x17`（与 x86 `:20519-:20536` 同口径；当前 lowering 不发射 f64-dst 的 CONST，见 §2.5） |
| `OP_PARAM(24)` | `:23264`（PARAMSTK） | `_a64_from_reg` 扩展即通 |
| `OP_ARG(16)` | 无（走 `_a64_to_reg`） | `fmov x<arg>,d` —— 实参位模式走 x0-x7 |
| `OP_STKARG(49)` | `:23301` | 同上，位模式写栈实参槽 |
| `OP_CALL(17)` / `OP_CALLRT(18)` / `OP_CALLV(79)` / `OP_CALLR(38)` | 无（走 `_a64_from_reg`） | 返回值 `x0` → `fmov d,x0` |
| `OP_RET(19)` | 无（走 `_a64_to_reg`） | `fmov x0,d` —— f64 返回值走 x0 |
| `OP_PRINT(20)` | `:23418` 明确拒绝 TY_F64 | **保持拒绝**（lowering 从不发 TY_F64，见 §1.5；拒绝文案已点名块 7） |
| `OP_TRUNC(87)` | `:22324` | **保持拒绝**（`_ty_narrow_bits(TY_F64)=0 :9344`，lowering 不会发；防御位） |
| `OP_SYSARG(91)` | `:22887` | **保持拒绝**（`syscall` 实参是 int 语义；f64 传内核没有定义） |

`OP_STORE/LOAD` 的**最小实现**可以先只用 GPR 位模式（`_a64_to_reg`/`_a64_from_reg`
扩展即够，正确性优先）；`ldr d / str d` 是**可选优化**（每个 f64 访存省 1 条指令），
建议放在编码器落地之后、与 `F64FMT` 一起做。

### 2.3 imm 语义对齐表（x86 → A64）

| opcode | `imm` 含义 | x86 消费方式 | A64 要求 |
|---|---|---|---|
| `OP_F64IMM` | f64 位模式（有符号 64 位） | `movabs rax,imm` | `mov_imm` 按 64 位位模式原样搬（负数由 movz/movk 分段天然正确，`:7017`） |
| `OP_FBIN` | 0/1/2/3 = `+ - * /` | `addsd/subsd/mulsd/divsd` | **逐个显式判**，不设默认值（`_emit_ir_case_bini :20224` 的血泪注释：默认 0 曾把 `%` 变成 `+`） |
| `OP_FCMP` | **setcc** 码 0x92-0x97 | `ucomisd` + `setcc` + `setnp/setp` | 专用表（§2.2），**不是** `_a64_cond_of_jcc/_a64_cond_of_setcc` |
| `OP_ITOF` | 无 | `cvtsi2sd`（REX.W） | `scvtf`（64 位有符号） |
| `OP_FTOI` | 无 | `cvttsd2si`（向零截断、越界给 INT64_MIN） | `fcvtzs` + §2.2 的修正序列 |
| `OP_FNEG` | 无 | 翻符号位 | `fneg` |
| `OP_CONST`（f64 落点） | 整数值 | `xorps`（0）/`cvtsi2sd` | `fmov d,xzr`（0）/`scvtf`（其余） |

### 2.4 需要新增的 A64 编码器（13 个，**全部已用 GNU as 验证编码**）

统一风格：`fn _a64_xxx(...) -> int`、入口 `_a64_ck_reg`、返回 32 位字；
编码器自检走**既有生成流程**：`tools/dev/a64_enc_diff.py` 的 CASES 加用例
（Python 侧 `tools/stage0/qlm_arm64_enc.py` 同步加同名纯函数），
`--emit-body` 重新生成 `_a64_selftest`（`:8045`，180 例），
`--run <qlmc>` 逐字对拍。**不要手写 selftest 用例**——那组函数是生成的。
`D` 寄存器编号直接用 `n`（= `vloc-64`，`0..15`），不需要 `_a64_reg_of`。

| # | 编码器 | 形态 | 基字（32 位常量，已扣掉寄存器位） | 位域 |
|---:|---|---|---|---|
| 1 | `_a64_fmov_d_x(rd, rn)` | `fmov Dd, Xn` | `0x9E670000` | `Rn<<5 | Rd` |
| 2 | `_a64_fmov_x_d(rd, rn)` | `fmov Xd, Dn` | `0x9E660000` | `Rn<<5 | Rd` |
| 3 | `_a64_fadd(rd, rn, rm)` | `fadd Dd,Dn,Dm` | `0x1E602800` | `Rm<<16 | Rn<<5 | Rd` |
| 4 | `_a64_fsub(rd, rn, rm)` | `fsub` | `0x1E603800` | 同上 |
| 5 | `_a64_fmul(rd, rn, rm)` | `fmul` | `0x1E600800` | 同上 |
| 6 | `_a64_fdiv(rd, rn, rm)` | `fdiv` | `0x1E601800` | 同上 |
| 7 | `_a64_fneg(rd, rn)` | `fneg Dd,Dn` | `0x1E614000` | `Rn<<5 | Rd` |
| 8 | `_a64_fcmp(rn, rm)` | `fcmp Dn,Dm` | `0x1E602000` | `Rm<<16 | Rn<<5` |
| 9 | `_a64_fcmp_zero(rn)` | `fcmp Dn,#0.0` | `0x1E602008` | `Rn<<5` |
| 10 | `_a64_scvtf(rd, rn)` | `scvtf Dd,Xn` | `0x9E620000` | `Rn<<5 | Rd` |
| 11 | `_a64_fcvtzs(rd, rn)` | `fcvtzs Xd,Dn` | `0x9E780000` | `Rn<<5 | Rd` |
| 12 | `_a64_ldr_d(rt, rn, off)` | `ldr Dt,[Xn,#off]` | `0xFD400000` | `(off/8)<<10 | Rn<<5 | Rt`；`off` 8 对齐、`0..32760` |
| 13 | `_a64_str_d(rt, rn, off)` | `str Dt,[Xn,#off]` | `0xFD000000` | 同上 |

可选（本块不需要，列出来避免重复造）：`_a64_fabs`（`0x1E60C000`）、
`_a64_fcsel`（`0x1E600C00 | cond<<12`）、`_a64_fmin/fmax`（`0x1E605800/0x1E604800`）。

**实测编码样本**（`aarch64-linux-gnu-as` 汇编 + `objdump` 反汇编，全文见附录 A）：

```
fmov d0, x17        = 0x9E670220      fadd d1,d2,d3  = 0x1E632841
fmov x17, d0        = 0x9E660011      fsub           = 0x1E633841
fmul d1,d2,d3       = 0x1E630841      fdiv           = 0x1E631841
fneg d1,d2          = 0x1E614041      fcmp d1,d2     = 0x1E622020
fcmp d1,#0.0        = 0x1E602028      scvtf d1,x2    = 0x9E620041
fcvtzs x1,d2        = 0x9E780041      ldr d0,[x28,#16] = 0xFD400B80
str d0,[x28,#24]    = 0xFD000F80      str d1,[x28,#32760] = 0xFD3FFF81
```

> **两个流传的误解，逐条澄清**（会影响实现者的选择）：
> ① `A64-EMIT-IR-DESIGN.md §1.3` 说“f64 不要用 d16/d17，它们与 x16/x17 同体”——
> **AArch64 的 GPR 与 SIMD&FP 是两个独立寄存器堆**，`fmov d16,xzr` 不会改 x16。
> 本文用 qemu 探针实测确认（附录 B.3）。不过映射表本来只用 `d0-d15`（`XLOC+15` 上限），
> 这条误解**不影响本设计**；只是别拿它当“不能用 d16”的依据。
> ② A64 **没有**“FP 运算直接吃内存操作数”的形态，x86 的 `addsd xmm,[rbp+slot]`
> 快路径必须拆成 `ldr d + fadd`（§2.2 FBIN）。

### 2.5 明确**不做**的 opcode（附理由，防止"顺手实现一半"）

| opcode | 结论 | 理由 |
|---|---|---|
| `OP_PRINT(TY_F64)` | 不做 | lowering 从不发射（`:13355` 已拆成 F64FMT+PSTR）；留着 fail-fast 是**第二道闸** |
| `OP_TRUNC` 的 f64 源 | 不做 | `_ty_narrow_bits(TY_F64)=0`（`:9344`），窄化只可能是整数；guard 是防御位 |
| `OP_SYSARG` 的 f64 | 不做 | `syscall(n, a0..a5)` 是整数语义；f64 传内核没有定义 |
| `OP_XMMLD/ST/RR/RI/SH`（SIMD） | 不做（块 9） | 与 f64 标量是两件事；A64 上继续编译期点名 |
| `OP_CALLIAT`（`@ffi`） | 不做 | A64 无 IAT；`_fail_iat_on_elf :20182` 的 ELF fail-fast 已覆盖 |
| `RT_FADD..RT_FDIV/FNEG/ITOF/FTOI` | 不做 | 两边都是死码（§4.3）；实现了也没人调用，白增运行库体积 |

---

## 3. 施工图 b：寄存器 / 槽位约定（读代码后的结论）

### 3.1 位置模型：`vloc` 的三类解码 + A64 的 D 映射

`_alloc`（`:17780`）产出的 `vloc` 是 **x86 形状**的，A64 **只映射、不重排**
（R4：vreg 分配顺序是隐式契约；`docs/11-agent-rules.md:36`）：

| `vloc` | x86 含义 | A64 解码 | 代码 |
|---|---|---|---|
| `> 0` | GPR `loc-1` | `_a64_reg_of(loc-1)`（x19-x23 变量 / x9-x12 临时 / x13-x15 scratch） | `:21876` |
| `< 0` | 帧槽 `-loc-1`，`rbp-8*(slot+1)` | `x28 + (F-8*(slot+1))`，`ldr/str` 8 字节 | `:21897` |
| `>= 64 (XLOC)` | XMM `loc-64` | **`d(loc-64)`**（`0..15`） | 本文新增 |

f64 值的落点有**三种**，全部要支持：

1. **D 寄存器**（`loc >= XLOC`）：变量 `d6-d15`、表达式临时 `d0-d3`；
2. **帧槽**（`loc < 0`）：字面量常量槽、溢出变量/临时 —— 就是 8 字节位模式；
3. **GPR**（`loc > 0`）：**只在跨 opcode 搬运时短暂出现**（`fmov x,d` 的位模式），
   不是稳定的 f64 家。所有 `_a64_to_reg` 的调用点都接受它。

### 3.2 三个池 + scratch：与 x86 一一对应

| 池 | x86 | A64 | 性质 | 说明 |
|---|---|---|---|---|
| 表达式临时 | `XMM0-3`（`:8221`） | `d0-d3` | caller-saved | `_alloc :17968-:17976` 只给**区间不跨调用**的 f64 临时 |
| 恒空闲 scratch | `XMM4/5`（`:6185`/`:6190`） | `d4/d5` | 不参与分配 | FBIN/FCMP/FNEG/FTOI 的工作寄存器 |
| 变量 + 跨调用临时 | `XMM6-15`（`:8219`） | `d6-d15` | 必须保存 | `_alloc :17950-:17966`（跨调用）/ `_new_var :9483-:9489`（变量） |

**为什么不是“全用栈槽”**：可以（正确性上完全可行，f64 值在帧槽就是 8 字节位模式），
但 `FBIN`/`FCMP` 每次都要多两次 `ldr/str`，与 x86 的“变量住 XMM”差距明显；
而且 `vloc` 已经由 `_alloc` 决定，A64 若把 `>=XLOC` 一律当槽，等于**私自改变
分配决策**（会让跨调用临时值落到 `d0-3` 语义上不存在的地方）——属于 R4 禁止的
“重排”。所以：**照抄映射**。

### 3.3 序言/尾声：三件事（其中第一件是**静默错值**风险）

`_emit_fn_a64`（`:23737`）在 `_emit_fn` 的 arch 分派（`:21586`）里**先于** x86 序言执行，
所以 x86 `_emit_fn` 序言里的三段“非 IR”工作 A64 **一段都没有**：

| x86 序言做的事 | 行号 | A64 现状 | 后果 |
|---|---|---|---|
| 保存用到的 XMM6-15 | `:21639-:21646` | **没有** | f64 变量/跨调用临时在调用后**被 callee 踩掉**（d6/d7 还是 caller-saved） |
| 写 f64 字面量常量槽（位模式） | `:21650-:21658` | **没有** | `print(1.5)` 会打 `0`（槽里是垃圾/零）——**编译通过、错值** |
| 清零 FPARSE 标志槽 | `:21659-:21664` | 没有（但 `C_FNUM_NF` 在 arm64 恒 0，见 §4.2） | 无（不可达） |

**改法**（三处都加在 `_a64_emit_prologue/_epilogue`，需要把 `fc` 传进去）：

```
// ---- 序言：在 x28 建好之后（伪代码，逐条对应上面 3 处 x86 循环）----
k = 0
while k < N_XMMVAR:
    sl = fc.cells.get(C_XSAV0 + k)
    if sl >= 0:  str d(6+k), [x28, _a64_slot_off(fc, sl)]     // 只保存用到的
    k = k + 1
fk = 0
while fk < fc.cells.get(C_F64K_N):                            // f64 字面量常量槽
    _a64_mov_imm(x17, bits); str x17, [x28, _a64_slot_off(fc, slot)]
    fk = fk + 1
fz = 0
while fz < fc.cells.get(C_FNUM_NF):                           // 防御（arm64 恒 0）
    movz(x17, 0); str x17, [x28, _a64_slot_off(fc, flag_slot)]
    fz = fz + 1

// ---- 尾声：在 frame_adjust 之前（x28 还指着帧区）----
k = 0
while k < N_XMMVAR:
    sl = fc.cells.get(C_XSAV0 + k)
    if sl >= 0:  ldr d(6+k), [x28, _a64_slot_off(fc, sl)]
    k = k + 1
```

顺序约束（照抄现有结构）：

- **序言**：`sub sp,#96` → `stp x29,x30` → `add x29,sp` → `stp x19..x28` →
  `sub sp,#F` → `add x28,sp` → **D 保存 + 常量槽写值**（都在 x28 建好之后）；
- **尾声**：**D 恢复** → `add sp,#F` → `ldp x27,x28 …` → `ldp x29,x30` → `ret`。
  （x28 在 `ldp x27,x28` 里被恢复，所以 D 恢复必须发生在它之前。）
- `frame == 0` 时 `x28` 没有被设置（`:21761` 的 `if frame > 0`）——但只要有 D 保存
  或常量槽就一定有帧（`C_XSAV0` 槽/常量槽都是 `_st_slot` 分配的），所以不受影响；
  实现时建议断言“有 D 保存/常量槽 ⇒ frame > 0”。

**代价**：每个函数 `2*(nxf_used + nconst)` 条指令（`nxf ≤ 10`、`nconst ≤ 40`）。
常见 f64 程序 `nxf` 1-4、`nconst` 1-8 → 序言/尾声各多 2-24 条，可接受；
不写 D 保存的话正确性直接崩（d6/d7），**没有取舍空间**。

### 3.4 调用约定：f64 走整型寄存器（**不改**）

| 位置 | x86-64（qlmc 内部） | A64 | 证据 |
|---|---|---|---|
| 实参 1-8 | RCX/RDX/R8/R9 + 栈 | **x0-x7**（位模式） | `OP_ARG :20866` → `_out_arg_reg`；`irdump` p7 |
| 第 9 个起 | `[rsp+…]` | `[sp/帧]`（`STKARG`） | `_emit_ir_a64_stkarg :23295` |
| 返回值 | **RAX**（位模式） | **x0**（位模式） | `_emit_ir_case_ret :20302`、`_store_rax :18158`、A64 `:23429` |
| 形参 | `_from_reg(dloc, argreg)` | 同（`fmov d, x<k>`） | `_emit_ir_a64_param :23219` |
| 聚合返回 sret | 隐式指针 | 同（`RETAGG :22403`） | 与 f64 无交集 |

**所以 A64 不引入 AAPCS64 的 d0-d7 浮点实参**：`print(f64)` 走 F64FMT、`f64` 函数
实参/返回值走整型寄存器。这既是现状决定的（x86 已如此），也更简单（不用处理
“浮点实参与整型实参混排时寄存器序号怎么分配”）。

### 3.5 与既有 A64 约定的共存（逐条核对）

| 约定 | 是否受影响 | 说明 |
|---|---|---|
| 帧基址 `x28`（`:21847`） | 不受影响 | D 保存/常量槽全部用 `x28 + slot_off` 访问，偏移恒非负且 ≤ 32760 |
| 帧槽布局 `F - 8*(slot+1)`（`:21897`） | 不受影响 | f64 槽与 int 槽同尺寸（8 字节） |
| `x29` = 入口 sp - 96（栈形参） | 不受影响 | D 保存在帧区（96B ABI 保存区之下），不夹在 `x29+96` 与 `x28` 之间 |
| ABI 保存区 96B（`:21750`） | 不够用 → **D 保存进帧区** | 96B 已被 x19-x28+x29/x30 占满，不能在保存区挤 |
| 16 字节栈对齐 | 不受影响 | 帧 `F` 已是 16 的倍数（`:21858`） |
| `d16/d17` 与 x16/x17 | **无冲突**（也不需要使用） | 两个寄存器堆独立（附录 B.3）；映射上限 `d15` |
| SIMD `XMM*` 内建 | 不受影响 | A64 仍编译期拒绝（块 9） |
| `x18` | 不使用 | 平台保留寄存器（Android ShadowCallStack；`docs/handoff/A64-EMIT-IR-DESIGN.md §1.3` 已登记） |
| 运行库寄存器 | 见 §3.6 | 新例程必须守纪律 |

### 3.6 运行库的寄存器纪律（**给 F64FMT 和后续例程的硬约束**）

生成代码的调用屏障（`_alloc` 把 `CALL`/`CALLRT`/`CALLV`/`CALLR` 都算跨调用，
`:17817-:17823`）保证：**调用点上活着的值只在 callee-saved（x19-x23、d6-d15）
或帧槽里**。因此运行库例程可以自由破坏：

- `x0-x18`（含 IP0/IP1 x16/x17、临时池 x9-x12、scratch x13-x15）；
- `d0-d5`（临时池 + scratch）。

但**必须不碰** `x19-x28`、`d6-d15`、`x29`、`x30` 的“调用方版本”；
若确实要用，必须自己保存/恢复（现有 A64 例程全部只用 x0-x11，`:35091` 的
`__str_to_int` 注释就是这条纪律的样板）。

`F64FMT` 的具体纪律：

- 用 `d0-d2` 做工作寄存器、`x0-x17` 做整数/寻址；
- 自己的状态（buf/pos/fp/exp）放**自己的栈帧**，跨 `bl __i64_fmt` 的值只放栈；
- `bl` 前必须保存 `x30`（否则 F64FMT 自己的返回地址被 I64FMT 的 `bl` 盖掉）；
- 栈帧 16 字节对齐（建议 96B，见 §4.1）。

---

## 4. 施工图 c：运行库

### 4.1 `RT_F64FMT`（**唯一需要新写的例程**）

**签名**（与 x86 同口径，`:24489-:24520` 的 `movsd xmm0,[rdx]`）：

```
x0 = 输出缓冲（调用方分配 96 B）
x1 = &f64 源槽（8 字节位模式；**传地址不是传值**）
返回 x0 = 文本长度（不含 NUL）
```

调用点三处（都已存在，**一行不改**）：`S_PRINT`（`:13370`）、插值串（`:29355`）、
`.to_str()`（`:34079`）。它们都先 `ADDRV + STORE` 把 f64 落进帧槽再传地址，
所以 F64FMT 永远只面对**内存槽**。

**算法**：逐条移植 x86 `_gen_f64_fmt`（`:24489-:25118`，629 行 / 511 次 `_b/_w32/_w64` 调用 / 21 标签 /
27 回填 / 1 次 `bl __i64_fmt`）。步骤与 A64 映射：

| 步骤 | x86 指令 | A64 指令 |
|---|---|---|
| 取源 | `movsd xmm0,[rdx]` | `ldr d0,[x1]` |
| 位模式 | `movq rax,xmm0` | `fmov x2,d0` |
| `x == 0`（含 -0.0） | `and rax,0x7fff…; test; jz .zero` | `lsl x2,#1; lsr x2,#1; cbz x2,.zero` |
| NaN | `ucomisd xmm0,xmm0; jp .nan` | `fcmp d0,d0; b.vs .nan`（NZCV=0011，附录 B.2） |
| Inf | `cmp rax, DBL_MAX; ja .inf` | `mov_imm x17,0x7FEFFFFFFFFFFFFF; cmp x2,x17; b.hi .inf` |
| 符号 | `test rax,rax; js` | `fmov x3,d0; cmp x3,#0; b.lt .sign` |
| `\|x\|` | `and rax,0x7fff…` | 同上（lsl/lsr 或 `fabs d0,d0`，二选一；`fabs` 需编码器 14） |
| 定点区间 | `ucomisd 1e-6; jb .sci` / `ucomisd 1e12; jae .sci` | 先把 1e-6 / 1e12 各 `mov_imm x17,bits + fmov d1/d2,x17`，再 `fcmp d0,d1; b.mi .sci` / `fcmp d0,d2; b.ge .sci`（A64 的 `fcmp` 只有 `#0.0` 立即数；NaN 已排除，`mi/lo` 等价） |
| 定点缩放 | `mulsd 1e6; addsd 0.5; cvttsd2si` | 常量先装 `d1=1e6`、`d2=0.5`：`fmul d0,d0,d1; fadd d0,d0,d2; fcvtzs x2,d0`（此处值域 < 2^63，**不需要** FTOI 的修正） |
| 科学计数归一 | `divsd/mulsd 10` 循环 + `r11` 计数 | 同构（`fdiv`/`fmul` + 栈上 exp） |
| 进位 | `cmp rax,1e7; jne; mov rax,1e6; inc exp` | `cmp x2,#10000000; b.ne; mov_imm x2,1000000; inc exp` |
| 拆 ip/fp | `xor edx,edx; div r9(1e6)` | `mov_imm x3,1000000; udiv x4,x2,x3; msub x5,x4,x3,x2`（`udiv`/`msub` 编码器已有 `:7454/:7465`） |
| 打 ip | `bl __i64_fmt(rcx=buf+pos, rdx=ip)` | `bl __i64_fmt(x0=buf+pos, x1=ip)`（A64 版已有 `:34605`，签名正好 x0/x1） |
| `.` + 6 位小数 | 逐位除 10 写缓冲，去尾零（含孤零零的 `.`） | `udiv/msub` 同构 |
| 指数 | `e` / `e+` / `e-` + `__i64_fmt` | `strb` 直接写 + `bl __i64_fmt` |
| 特殊值 | `"0"` / `"nan"` / `"inf"` / `"-inf"` | `strb` 逐字节（4 字节可一条 `str w` 写 `nan\0`） |
| 返回 | `rax = len` | `x0 = len` |

**常量**（x86 直接 `movabs` + `movq xmm`，A64 用 `mov_imm x17,bits` + `fmov dN,x17`）：

```
1e-6   0x3EB0C6F7A0B5ED8D      1e12  0x426D1A94A2000000
1e6    0x412E848000000000      0.5   0x3FE0000000000000
10.0   0x4024000000000000      1.0   0x3FF0000000000000
DBL_MAX 0x7FEFFFFFFFFFFFFF（整数比较用）  INT64 符号位 0x8000000000000000
```

**栈帧建议**（96 B，16 对齐；只放“跨 `bl` 活着的值”）：

```
[sp+0]  x30（返回地址）        [sp+8]  buf（x0 原值）
[sp+16] pos（已写长度）        [sp+24] fp（小数 6 位整数）
[sp+32] exp（科学计数指数）    [sp+40] 原始位模式 / 符号
[sp+48..95] 备用
```

> `d0`（|x|）**不需要**跨 `bl` 保存：x86 的算法在算出 `u` 并把 `ip/fp` 拆开之后
> 就不再需要 |x|；`exp/fp/pos/buf` 都在栈上，`__i64_fmt` 不碰任何一个。
> （仍建议在序言注释里写死“F64FMT 不依赖 callee 保 d0”，免得将来改算法时踩到。）

**接线清单**（4 处，缺一条就会"放行了但 bl 进 x86 死字节"）：

1. `_emit_ir_a64_callrt :22448` 白名单加 `RT_F64FMT`；
2. `_a64_rt_supported :35346` 加 `RT_F64FMT`；
3. `_a64_emit_late_runtime :35428` 加 `need_f64fmt = _a64_rt_used(...,RT_F64FMT)`，
   并加**依赖闭包**：`if need_f64fmt == 1 { need_i64fmt = 1 }`（F64FMT 内部
   `bl __i64_fmt`，那条 fix 落在 `ctx.fixes` 而不是任何函数的 fix 表里 —— 与
   `str2int → eprint` 的既有先例 `:35451-:35453` 完全同型），然后
   `if need_f64fmt == 1 { _a64_rt_pad(code); _a64_gen_f64_fmt_a64(ctx) }`；
4. 新函数 `_a64_gen_f64_fmt_a64(ctx)` 里第一句 `ctx.rt_pos.set(RT_F64FMT, len(code))`
   —— **必须覆盖** x86 `_gen_f64_fmt :24492` 写下的 x86 偏移（`:35282-:35287` 的注释）。

**判据**：`print(f64)` / `.to_str()` / 插值串三条路径都要与 `--target elf` 逐字节相同；
`F64FMT` 的输出集要覆盖 `s22_f64print` 的**可折叠子集**（含 `fmt1` 里
`999999999999.000064` 这种“x86 的怪值”）—— **不要顺手“修好”格式化算法**：
两端要的是逐字节相同，不是“更正确的十进制”。（`s22` 整份夹具本身因 §1.7(b)
在 ELF/arm64 上都编不过，不能直接拿来当块 7 的判据。）

### 4.2 `RT_FPARSE`（**不需要**，结论 + 证据）

| 问题 | 结论 | 证据 |
|---|---|---|
| arm64 会不会发 `RT_FPARSE` | **不会**：不可折叠字面量在 lowering 就被 `:11285` 挡下（`fc.target==1`；arm64 = ELF 容器 + arch 轴，`:39938`） | F9 实测：arm64 与 elf 同一条消息、同 `rc=2` |
| `std/f64.qma` 的 `f64_parse` 需要它吗 | 不需要：那是**纯 Quelmara** 实现（十进制 → 整数尾数 + `to_float` + 乘除 10^k），只用 `ITOF/FBIN/FCMP` 等普通 opcode | `std/f64.qma:53-134` |
| 非法输入 fail-fast 怎么走 | `assert(seen, "f64_parse: 不是十进制数")` → `RT_CAT` + `RT_DIE`（**A64 都已实现**），实测 ELF 打 `assert failed: f64_parse: 不是十进制数` + rc=1 | `:11426-:11470`、ELF 实测（§5.1 F8b） |
| 未来若要运行期解析 | 不能照抄 x86：`_gen_fparse :25118` 是 `call [rip+I_STRTOD]`（msvcrt），ELF/A64 都没有 strtod；要做就得写纯整数/浮点解析（几倍于 F64FMT 的工作量），另立块 | `:25118-:25155`、`:3978-:3980` |

> **落地建议**：块 7 **不碰** `RT_FPARSE`、不碰 `_gen_fparse`；把
> “ELF/A64 无运行时 strtod” 留给 M30（它同时卡住 14 个 A-ports 的 ELF 编译，
> 见 `docs/BACKLOG.md` A11/A27）。否则块 7 会被一个**跨端公共缺口**拖成 L+。

### 4.3 `RT_FADD/FSUB/FMUL/FDIV/FNEG/ITOF/FTOI`（**死码，不实现**）

- 这 6 个 x86 例程在 `:40469-:40477` 被无条件发射，但**没有任何 lowering 发射
  `CALLRT` 指向它们**：`grep 'OP_CALLRT.*RT_F'` 只有 `RT_FPARSE`（`:11327`）与
  `RT_F64FMT`（`:13370`/`:29355`/`:34079`）。运算早就是内联的（v2.55 起）。
- A64 若实现它们：白增代码体积、白占 `rt_pos` 槽，且**永远没有调用点**。
- 唯一要留意的是 `_a64_check_rt_refs :35381`：它按**用户函数实际引用**逐个判，
  死码不引用 → 不会误报。

### 4.4 失败路径（与 x86 同口径，全部已可达）

| 场景 | 行为 | A64 现状 |
|---|---|---|
| `f64_parse("abc")` | `assert` → `RT_CAT` + `RT_DIE`：stderr `assert failed: …`、rc=1 | ✅（两例程已实现 `:34687`/`:35248`） |
| `f64 / 0.0` | IEEE：`inf` / `-inf` / `nan`（不陷阱） | 实现后与 x86 相同（`fdiv`） |
| `to_int(±Inf/NaN)` | INT64_MIN（x86 口径） | 靠 §2.2 FTOI 修正 |
| f64 字面量不可折叠 | 编译期 `rc=2` + 4 行诊断 | ✅（`:11285`，F9 实测） |
| `print(f64)` 的 `RT_ALLOC` 失败 | 与 int/str 同一套 OOM fail-fast | ✅（`:34878`/`_a64_gen_free_a64` 同型） |

---

## 5. 判据设计（qemu 与 `--target elf` **逐字节相同**）

### 5.1 夹具矩阵（全部已在 x86 ELF 上实跑，golden 见 §1.3 / 附录 C）

| # | 夹具 | 覆盖 | 期望 stdout（qemu 必须逐字节等于 elf） |
|---|---|---|---|
| F1 | `/tmp/f64p/fmt1.qma`（24 行打印） | F64FMT：定点/科学/去尾零/边界 | 见附录 C.2（`1.5` … `-2.5e-8`） |
| F2 | `/tmp/f64p/arith1.qma`（34 行） | FBIN 四则 + 混合 int 提升 + 比较 6 种 + NaN 比较 + `to_int`/`to_float` + 函数传参/返回 + f64 字段 | 见附录 C.3 |
| F3 | `/tmp/f64p/e1..e6`（边界） | NaN/±Inf/次正规/-0.0/INT64 往返/FTOI 语义 | §1.3 表 |
| F4 | `/tmp/f64p/dreg1.qma`（D 寄存器路径） | f64 变量住 `d6-15`、`MOV`、`FBIN` 的 D 操作数、`FNEG` | `3.75 / 7.5 / true / true / true / -7.5 / 0.125` |
| F5 | `/tmp/f64p/p7_fn.qma` | f64 形参/返回值（`x0` 位模式约定） | `2.5` |
| F6 | `/tmp/f64p/p11_struct.qma` | f64 结构体字段（`OP_STORED/LOADD`） | `1.5` |
| F7 | `/tmp/f64p/p1_print.qma`、`p2_arith`、`p3_cmp`、`p4_toint`、`p6_neg` | 六条 opcode 的最小冒烟 | `1.5` / `4` / `true` / `1` / `-1.5` |
| F8 | `/tmp/f64p/parse_inline.qma`（**内联** `f64_parse`，不 import std） | ITOF + FBIN + 比较 + f64 返回 + 打印 | `2.5 / -12.75 / 1000 / 0.000001` |
| F8b | `/tmp/f64p/parse_bad.qma`（同上 + `f64_parse("abc")`） | 失败路径 fail-fast | stderr `assert failed: f64_parse: 不是十进制数`、rc=1 |
| F9 | `fn main(){print(1e300)}` | 编译期缺口**保持**拒绝（不是回归） | `rc=2` + 同一条 4 行诊断 |

F8 的夹具是**128 行内联解析器**（把 `std/f64.qma` 的 `_pow10/_is_digit/_is_space/f64_parse`
原样抄出，去掉 `pub`/import），已实测 ELF 可编可跑 —— 这样即使 M30 的字面量缺口
没修，块 7 也有一个**真正的 `f64_parse` 判据**。

### 5.2 边界矩阵（每条都是"两端必须相同"）

| 类别 | 输入 | x86 ELF 行为（golden） |
|---|---|---|
| NaN | `0.0/0.0` 的打印 / 比较 / `to_int` | `nan`；`==`假、`!=`真、`< <= > >=` 全假；`to_int` → `-9223372036854775808` |
| +Inf / -Inf | `±1.0/0.0` 打印 / 比较 / `to_int` | `inf`/`-inf`；`to_int` → INT64_MIN |
| 次正规 | `1.0e-320` 打印 / `to_int` | `9.999889e-321`；`to_int` → `0` |
| `-0.0` | 打印 / `== 0.0` / `to_int` | `0`；真；`0` |
| INT64 往返 | `to_int(to_float(2^62))`、`to_int(2.0e18)`、`to_int(-2.0e18)` | `4611686018427387904`、`2000000000000000000`、`-2000000000000000000` |
| 定点/科学边界 | `1.0e-6`、`1.0e12`、`999999999999.0`、`9.99e11` | `0.000001`、`1e+12`、`999999999999.000064`、`999000000000` |
| 进位 | `1.000001`、`0.0000009` | `1.000001`、`9e-7` |
| 极小/极大 | `1.0e-20`、`2.0e19` | `1e-20`、`2e+19` |

`999999999999.000064` 这条**必须原样复刻**：它是 x86 `|x|*1e6+0.5` 在双精度下
丢精度的结果（算法性怪值），A64 只要照抄同样的 `fmul/fadd/fcvtzs` 序列就**必然**
得到同样的字符串；若为了“好看”改算法，差分立刻红。

### 5.3 执行判据（照抄现有 A64 门禁的分层）

| 层 | 判据 | 抓什么 |
|---|---|---|
| L1 | `qemu-aarch64 <产物>` 的 **stdout + rc** 与 `--target elf` 产物**逐字节相同**（含 stderr，用于 F8b） | 语义错（本次的主判据） |
| L2 | `chmod +x`：644 时 qemu **静默 rc=1**（`tests/a64_hello_test.py` 头注释的血泪） | 环境陷阱 |
| L3 | 反汇编抽检：F1（fmt1 含 `1.0/3.0`）里出现 `fdiv`；`bl` 的目标落在 `__f64_fmt`；f64 返回处出现 `fmov x0,d` | 翻译错/回填错 |
| L4 | `tests/a64_emu.py` **独立解码器**跑同一产物（三个固定 load_bias） | 无 qemu 的 CI 层 |
| L5 | `qemu-aarch64 -strace`：只见 `write(64,…)`/`exit_group(94)` | 系统调用号映射（防止"输出对了但写错地方"） |

**L4 有额外工作量**：`a64_emu.py` 目前只有**一个** `self.r` 寄存器数组（`:66`），
不支持任何浮点指令。块 7 要给它加：

- 独立的 32×64 位 SIMD&FP 寄存器堆（**不能复用 `self.r`**，AArch64 两个堆独立）；
- 13 条新指令的解码/执行（`fmov d/x`、`fadd/fsub/fmul/fdiv`、`fneg`、`fcmp`、`scvtf`、`fcvtzs`、
  `ldr/str d`）——约 120-180 行 Python；
- 一个 NaN 语义断言（无序 `fcmp` 置 NZCV=0011）。

### 5.4 负判据（保持拒绝 / 无回归）

- **保持拒绝**：`print(f64)` 的 `OP_PRINT(TY_F64)` 分支、`OP_TRUNC` f64、`OP_SYSARG` f64、
  `OP_XMM*`（SIMD）、线程/`@ffi` —— 原有 `_a64_unsupported`/`_a64_unsupported_rt` 的
  文案与 `rc=2` 不变（**不要为了块 7 放松这些闸**）。
- **无回归**：现有 A64 门禁（`tests/a64_*_test.py`、`tools/dev/run_a64_gates.sh`）全绿；
  **纯 print(int/str) 程序的 A64 产物逐字节不变**（新编码器/新例程只在用到时出现 ——
  这是 `:35282-:35287` 的布局红线）。
- **x86 产物逐字节不变**：块 7 一行 `_emit_ir`/`_alloc`/lowering 都不改（只加 A64 侧
  函数与分支）——`product_ab` 红线。

### 5.5 工作量分解与**按风险排序**的落地顺序

| 步 | 内容 | 产出行数（估） | 工作量 | 风险 | 闸门 |
|---:|---|---:|---|---|---|
| 1 | 13 个编码器 + `a64_enc_diff.py` 用例 + 重新生成 `_a64_selftest` | ~180 | **S**（0.5 d） | 低（每条都能用 GNU as 对拍） | 自检全绿 |
| 2 | vloc 搬运（`_a64_to_reg`/`_a64_from_reg` 扩展 + D 槽 helpers）+ 删 4 处 guard | ~120 | **M**（0.75 d） | 中（别名/池边界） | F5/F6/F7 能编过 |
| 3 | 序言/尾声：D 保存恢复 + f64 常量槽写值 + FNUM 清理（签名改动） | ~60 | **M**（0.5 d） | **中高**（漏了就是静默 `0`/错值） | F1 打 `1.5` |
| 4 | `ITOF/FNEG/F64IMM/CONST(f64)` | ~110 | **S**（0.5 d） | 低 | F4/F7 |
| 5 | `FTOI`（含 §2.2 修正序列） | ~60 | **S**（0.25 d） | 中（NaN/溢出语义） | F3 `e6` |
| 6 | `FBIN` / `FCMP`（含专用条件表、别名） | ~140 | **S-M**（0.5 d） | 中（GT/GE 的 NaN 陷阱） | F2/F4 |
| 7 | 通用 opcode 放开：STORE/STORED/STOREX/LOAD/LOADD/LOADX/PARAM/ARG/CALL*/RET/STKARG/PARAMSTK | ~150（多为改 guard） | **M**（0.5 d） | 中（地址 vs 值、别名） | F1/F6/F7 |
| 8 | **`RT_F64FMT`**（移植 x86 `_gen_f64_fmt`：629 行 / 511 次发射调用）+ 接线 4 处 | ~700 | **L**（1.5-2 d） | **高**（数字/进位/科学计数，静默错值） | F1/F2/F3 逐字节 |
| 9 | 判据夹具 + `a64_emu` FP 支持 + 文档 | ~400 | **M**（0.75 d） | 低-中 | §5.1-5.3 全绿 |

合计 **≈ 4–5 人日（M–L）**，其中第 8 步单独就是 **L**。

**落地顺序不变**：1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9。
理由：每步都能独立编译/跑出可观测结果，且**风险从低到高**——第 3 步的“序言漏写”
与第 8 步的“格式化错一位”都是**静默错值**，放在前面能更早被夹具照到；
把 F64FMT 放最后是因为它体量最大、且有 `s22_f64print` 的既有语义可对照。

---

## 6. 风险清单（按影响排序）

| # | 风险 | 后果 | 缓解 |
|---:|---|---|---|
| 1 | **序言不写 f64 常量槽**（§3.3） | `print(1.5)` 打 `0`，编译通过 | 第 3 步与 D 保存一起做；F1 必须最先跑 |
| 2 | **FTOI 用裸 `fcvtzs`** | NaN/±Inf 两端分叉（`0` vs INT64_MIN） | §2.2 的 8 条修正序列；F3 的 `e6` |
| 3 | **FCMP 走通用条件码表** | `NaN > x` / `NaN >= x` 在 A64 为真、x86 为假 | 专用表；附录 B.1 的 qemu 探针 |
| 4 | **D6-D15 未保存** | 调用后 f64 变量被 callee 踩掉（d6/d7 还是 caller-saved） | 序言/尾声保存 `C_XSAV0` 槽里有的；第 3 步 |
| 5 | **F64FMT 进位/去尾零写错** | 打印差 1 位/多 `.`，静默 | 移植时**逐条对照** x86 行号；F1/F2 的 24+34 行 golden |
| 6 | **`bl __i64_fmt` 依赖未发射** | F64FMT 的 `bl` 落进 x86 死字节 → SIGILL | `need_f64fmt ⇒ need_i64fmt`（§4.1 接线 3） |
| 7 | **`rt_pos[RT_F64FMT]` 没被覆盖** | 同上 | `_a64_gen_f64_fmt_a64` 第一句 `rt_pos.set` |
| 8 | **`d16/d17` 误解** | 若为了实现“省寄存器”去用 d16，被 x16/x17 踩（**实际不会**，两堆独立） | 映射只用 d0-d15；不要用 d16+（`vloc` 也到不了） |
| 9 | **`_a64_to_reg` 的 f64 分支被误当成“取地址”** | 语义错（地址 vs 位模式） | 全文只有 `fmov x,d` 位模式；f64 取地址只经 `ADDRV` + 帧槽（lowering 已如此） |
| 10 | **FP 指令没有内存操作数** | 按 x86 形状写会多一次 `ldr`，性能略差（正确性不受影响） | 接受；`ldr d` 优化可选 |
| 11 | **`std/f64` 字面量缺口（M30）** | `import std.f64` 在 ELF/A64 仍编不过（与块 7 无关） | 判据用内联 F8；M30 另立 |
| 12 | **vreg 编号位移（`07-gaps §7.64`，M01）** | 改分配顺序会让 `v.x + v.y` 等静默错值 | 块 7 **不碰 `_alloc`/lowering**；只加 A64 侧函数 |

---

## 7. 附录

### A. 已验证的 A64 指令编码（GNU as 2.46 汇编 + objdump 反汇编）

汇编源 `/tmp/f64p/enc.s`（节选），反汇编输出逐字：

```
0000: 9e670220  fmov  d0, x17
0004: 9e660011  fmov  x17, d0
0008: 1e632841  fadd  d1, d2, d3
000c: 1e633841  fsub  d1, d2, d3
0010: 1e630841  fmul  d1, d2, d3
0014: 1e631841  fdiv  d1, d2, d3
0018: 1e614041  fneg  d1, d2
001c: 1e60c041  fabs  d1, d2
0020: 1e622020  fcmp  d1, d2
0024: 1e602028  fcmp  d1, #0.0
0028: 9e620041  scvtf d1, x2
002c: 9e780041  fcvtzs x1, d2
0030: 1e635841  fmin  d1, d2, d3
0034: 1e634841  fmax  d1, d2, d3
0038: 1e630c41  fcsel d1, d2, d3, eq
```

`ldr/str d`（`/tmp/f64p/ldr_probe.s`）：

```
0000: fd400b80  ldr d0, [x28, #16]
0004: fd000f80  str d0, [x28, #24]
0008: fd400381  ldr d1, [x28]
000c: fd3fff81  str d1, [x28, #32760]
```

FTOI 修正序列（`/tmp/f64p/ftoi_seq.s`，8 条）：

```
0000: 9e660010  fmov  x16, d0
0004: 9240fa10  and   x16, x16, #0x7fffffffffffffff
0008: d2e87c11  mov   x17, #0x43e0000000000000
000c: eb11021f  cmp   x16, x17
0010: 54000063  b.cc  …                   ; = b.lo
0014: d2f00001  mov   x1, #0x8000000000000000
0018: 14000002  b     …
001c: 9e780001  fcvtzs x1, d0
```

> 注意 `and #0x7fff…` 是**逻辑立即数**编码（`0x9240FA10`），不是随便就能拼的立即数；
> 本设计改用 `lsl #1; lsr #1` 两条（编码器已有），避免为它新增一个“逻辑立即数”编码器。

### B. qemu-aarch64 语义探针（本设计的条件码/饱和/FTOI 依据）

**B.1 `fcmp + cset` 对 NaN/有序的 6 种条件**（`/tmp/f64p/fcmp_probe.s`）：

| 用例 | 期望（x86 ucomisd 口径） | 结果位掩码 | 实测 |
|---|---|---|---|
| NaN vs 1.0 | 只有 `!=` 真 | `0b10` = 2 | ✅ rc=0 |
| 1.0 vs 2.0 | `!= < <=` 真 | `0b01110` = 14 | ✅ |
| 1.0 vs 1.0 | `== <= >=` 真 | `0b101001` = 41 | ✅ |
| 0.0 vs -0.0 | 相等 | `0b101001` = 41 | ✅ |

（结果位：bit0 EQ、bit1 NE、bit2 LT(MI)、bit3 LE(LS)、bit4 GT(GT)、bit5 GE(GE)；
程序对每个用例 `cmp` 期望值，全对才 `exit 0`。）

**B.2 `FCMP` 后的 NZCV 原始值**：

| 用例 | NZCV（N Z C V） | 数值 |
|---|---|---|
| `fcmp NaN, NaN` | 0 0 1 1 | 3 |
| `fcmp 1.0, 2.0` | 1 0 0 0 | 8 |
| `fcmp 2.0, 2.0` | 0 1 1 0 | 6 |

→ 无序时 `Z=0,C=1,V=1`：`NE` 真、`EQ/MI/LS/GT/GE` 假；`HI(C=1&Z=0)` 为真、`HS(C=1)` 为真
——这就是“GT/GE 不能映射成 HI/HS”的实测依据。

**B.3 GPR 与 SIMD&FP 是否同体**（`/tmp/f64p/alias_probe.s`）：
`x16=0x5151; fmov d16,xzr; x16 仍 = 0x5151`；反向 `fmov d16,x9`（x9=0x1234<<48）后 `x16` 不变
→ **两个寄存器堆独立**（AArch64 无 AArch32 那种 x↔d 别名）。

**B.4 `fcvtzs` 的饱和行为**（`/tmp/f64p/fcvtzs_probe.s`，9 例全对，rc=0）：

| 输入 | `fcvtzs` 结果 | x86 `cvttsd2si` |
|---|---|---|
| `+Inf` | INT64_MAX | INT64_MIN |
| `-Inf` | INT64_MIN | INT64_MIN |
| `NaN` | 0 | INT64_MIN |
| `2^63` | INT64_MAX | INT64_MIN |
| `-2^63` | INT64_MIN | INT64_MIN |
| `±1.5` | `±1` | `±1` |
| `+1e19` / `-1e19` | `INT64_MAX` / `INT64_MIN` | INT64_MIN |

### C. 实测输出（供判据直接抄）

**C.1 arm64 失败夹具的 stderr（F1-F10）**：见 §1.2 两张表（逐字）。

**C.2 `fmt1.qma` 的 ELF golden（24 行）**：

```
1.5
2.25
100
0.1
3
250
-1.5
0
0
0.333333
0.000001
0.5
0.25
1.000001
9e-7
999999999999.000064
1e+12
0.000001
15000000000
999000000000
1.234568e-7
1e-20
2e+19
-2.5e-8
```

**C.3 `arith1.qma` 的 ELF golden（34 行）**：

```
3.75
0.75
6
0.75
11.5
8.5
4.5
-1.5
true
false
true
true
true
true
false
3
2
2.5
9
4
1.5
false
true
false
false
false
false
true
true
true
7
-3
3
-3
```

**C.4 `parse_inline.qma`（内联 f64_parse）的 ELF golden**：

```
2.5
-12.75
1000
0.000001
```

`parse_bad.qma`：stderr `assert failed: f64_parse: 不是十进制数`，rc=1。

### D. 关键位置索引（HEAD `4fb49d7`）

| 主题 | 位置 |
|---|---|
| opcode 常量（55/67/68/69/75/76/87） | `:8156`、`:8181`、`:8183`、`:8184`、`:8222`、`:8225`、`:8274` |
| XMM/XLOC/池/scratch | `:6185`、`:6190`、`:8218-:8221` |
| `C_XSAV0` / `C_F64K_N` / `C_FNUM_*` | `:8483`、`:8487`、`:8457` |
| `_alloc`（f64 落点决策） | `:17780`、`:17950-:17981`、`:9483-:9489` |
| x86 f64 发射（对着抄） | `_emit_f64 :19791-:20030` |
| x86 f64 运行库 | `_gen_f64_fmt :24489`、`_gen_fparse :25118`、`_gen_fop :25157`、`_gen_itof :25179`、`_gen_ftoi :25197`、`_gen_fneg :24454` |
| x86 运行库发射点 | `:40469-:40477` |
| f64 字面量 lowering / ELF 闸 | `:11250-:11305` |
| `print(f64)` / 插值 / `to_str` | `:13355-:13375`、`:29340-:29357`、`:34060-:34091` |
| `_fcmp_cc` / `_emit_bin` / `_lower_cond` | `:10633`、`:10755`、`:12555` |
| A64 分派 / unsupported / RT 闸 | `:22959`、`:22938`、`:22765`、`:22448`、`:35346` |
| A64 位置/槽/序言/尾声 | `:21876`、`:21897`、`:21750`、`:21782`、`:23737` |
| A64 运行库（可复用） | `_a64_gen_i64_fmt_a64 :34605`、`_a64_gen_alloc_a64 :34878`、`_a64_gen_pstr_a64 :35547`、`_a64_gen_die_a64 :35248` |
| A64 运行库接线 | `:35428-:35520`、`_a64_rt_used :35316`、`_a64_check_rt_refs :35381` |
| `_emit_fn` 的 arch 分派 | `:21586` |
| `--target arm64` = ELF 容器 + arch 轴 | `:39938`、`:9136` |

> 探针源码（`fcmp_probe.s` / `fcvtzs_probe.s` / `alias_probe.s` / `ldr_probe.s` /
> `ftoi_seq.s` / `enc.s`）与夹具都在会话目录 `/tmp/f64p/`，**不入库**；
> 关键指令字与期望值已逐条抄在附录 A/B，复现时按下面的命令重建即可。

### E. 复现清单（本文所有实测的最小命令集）

```bash
# 1) 当前编译器
cd /root/Quelmara/wt-f64plan
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/f64p/qlmc_new
chmod +x /tmp/f64p/qlmc_new

# 2) 现状（全部 rc=2）
for f in p1_print p2_arith p3_cmp p4_toint p6_neg; do
  /tmp/f64p/qlmc_new build /tmp/f64p/$f.qma --target arm64 -o /tmp/f64p/$f.a64
done

# 3) golden（ELF 能编能跑）
/tmp/f64p/qlmc_new build /tmp/f64p/fmt1.qma  --target elf -o /tmp/f64p/fmt1.e  && chmod +x /tmp/f64p/fmt1.e  && /tmp/f64p/fmt1.e
/tmp/f64p/qlmc_new build /tmp/f64p/arith1.qma --target elf -o /tmp/f64p/arith1.e && chmod +x /tmp/f64p/arith1.e && /tmp/f64p/arith1.e

# 4) 语义探针（全部 rc=0 才通过）
cd /tmp/f64p
aarch64-linux-gnu-as -o fcmp_probe.o fcmp_probe.s && aarch64-linux-gnu-ld -o fcmp_probe fcmp_probe.o && qemu-aarch64 ./fcmp_probe
aarch64-linux-gnu-as -o fcvtzs_probe.o fcvtzs_probe.s && aarch64-linux-gnu-ld -o fcvtzs_probe fcvtzs_probe.o && qemu-aarch64 ./fcvtzs_probe
aarch64-linux-gnu-as -o alias_probe.o alias_probe.s && aarch64-linux-gnu-ld -o alias_probe alias_probe.o && qemu-aarch64 ./alias_probe
```
