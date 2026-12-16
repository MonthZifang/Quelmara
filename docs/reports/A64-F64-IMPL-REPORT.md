# A64 块 7（f64）落地报告（v5.57 里程碑）

- 分支：`f64impl`；worktree `/root/Quelmara/wt-f64impl`
- 基线：`a9645ce`（master，v5.57.0）；落地提交：`eef8f1f` / `e998fbf` / `1aba486`（+ 本报告与门禁接线）
- 编译器：`/tmp/sub_c.exe` 冷编 `bootstrap/qlmc/qlmc.qma --target elf`，md5 `a1b02797731a6cf7533a6b28be3f93a0`
- 对照物：`docs/reports/A64-F64-DESIGN.md`（施工图 1091 行）、`docs/reports/A64-BLOCK5-REPORT.md`（门禁口径）
- `VERSION` 保持 `5.57.0`（未改）；未改 `std/`、未改 `docs/`、未碰其它工作树
- 目标锚：MEMORY-BACKLOG `M02` / A64 块 7

**一句话**：块 7 的「14 个浮点编码器 + vloc↔D 寄存器位置模型 + 序言 D6-D15/常量槽 +
6 个 opcode 发射 + `RT_F64FMT` 运行库」全部落地；`print(1.5)` / `1.5+2.5` /
`1.5<2.5` / `to_int(1.5)` / `-1.5` 在 `qemu-aarch64` 与 `--target elf` 上
**stdout/stderr/rc 逐字节相同**。按施工图 §4.2/§4.3，`RT_FPARSE` 与
`RT_FADD..FTOI` 死码**没有实现**（后者无调用点），不可折叠的 f64 字面量在
A64 上**保持**编译期拒绝（M30 缺口，不归块 7）。

---

## 0. 一页结论（验收对照）

| # | 验收（task-23） | 结果 | 证据 |
|---|---|---|---|
| 1 | 浮点编码器族 + vloc↔D 映射（d0-d3 / d4-d5 / d6-d15，≥XLOC）+ 序言保存 D6-D15 与 f64 常量槽写入 | **PASS** | 14 个编码器（§2）；`str d6..d15,[x28,…]` 序言实拍；`mov x17,#0x3ff8000000000000` + `str x17,[x28,#728]` 常量槽实拍（§3.3） |
| 2 | OP_F64IMM/FBIN/FCMP/FNEG/ITOF/FTOI 发射（FTOI 位模式阈值序列、FCMP 专用条件表）；print(f64) 走 RT_F64FMT | **PASS** | 6 个 opcode 全部落地（§4）；`RT_F64FMT` 629 行算法**已移植**（§5），不是"显式拒绝" |
| 3 | 5 条最小夹具 qemu 与 elf 逐字节相同 | **PASS（5/5）** | `tests/a64_f64_test.py`：`mini_print/mini_arith/mini_cmp/mini_toint/mini_neg` 全 PASS；主夹具 64 行精确 golden 同 |
| 4 | x86 A/B 28/28 same；冷编不动点；注释扰动；提交 + 报告 | **PASS** | `SUMMARY tag=b7 {'same':28,...}`；`qlmc5==self1==self2` md5 同；扰动同 md5（§7） |
| — | 额外：既有 A64 门禁全绿 / 非 f64 A64 产物逐字节不变 / 新判据接入总门禁 | **PASS** | 41+22+5+48+44+64 项；A64 产物 14/14 同；`run_a64_gates.sh` 新增 `a64_f64` 级（§7） |

**未达成（如实登记，均非块 7 范围或按设计保持拒绝）**：见 §8。

---

## 1. 交付清单

| 文件 | 变更 | 内容 |
|---|---|---|
| `bootstrap/qlmc/qlmc.qma` | +954 / −59（三提交合计） | 14 个编码器、`_a64_f64_to_d/_from_d`、`_a64_to_reg/_from_reg` 的 D 分支、序言/尾声三段 f64 工作、6 个 opcode 发射、通用路径 f64 落点、`_a64_gen_f64_fmt_a64` + 4 处接线 |
| `tests/a64_f64.qma` | 新增 114 行 | 64 行 golden 差分夹具（五个最小冒烟 + 四则/别名 + 六种比较 + NaN + to_int 边界 + 形参/返回值/10 参栈形参 + 结构体字段 + F64FMT 全套 + 插值/`to_str`） |
| `tests/a64_f64_test.py` | 新增 367 行 | qemu 对拍主判据（三通道 + 精确 golden + 5 条最小夹具 + 容器层 + fdiv 机器码判据 + 缺口负控） |
| `tests/qlmc_test.py` | +7 行 | `a64_f64` 登记进 CASES（2 元组真差分；stage-0 PE 与 qlmc PE 实跑 stdout/stderr/rc 逐字节相同） |
| `tests/a64_arch_test.py` | +39 / −26 | 块 7 棘轮：3f 从"f64 必须编译期拒绝"翻成"必须产出 AArch64 ELF"；负边界前移到 SIMD（3g，块 9） |
| `tools/dev/run_a64_gates.sh` | +40 行 | 新增第 8 级 `a64_f64`（缺 qemu 时降级 `--no-qemu` + SKIP，口径同 a64_str2int） |
| `docs/reports/A64-F64-IMPL-REPORT.md` | 新增 | 本报告 |

**没改**：`VERSION`、`std/*`、`docs/*`、`tools/stage0/*`、`_alloc` / lowering / x86 发射器
（x86 产物因此逐字节不变，见 §7.3）。

---

## 2. 浮点编码器族（14 个，GNU as 逐条对拍）

全部加在 A64 编码器族尾部（`_a64_mrs_cntvct` 之后），风格与既有 `_a64_*` 一致：
`-> int`、入口 `_a64_ck_reg`、返回 32 位字；**D 号直接用 0..31**（不走
`_a64_reg_of` —— 那是 x86 GPR 映射）。

| # | 编码器 | 指令 | 基字 | 位域 |
|---:|---|---|---:|---|
| 1 | `_a64_fmov_d_x(rd,rn)` | `fmov Dd,Xn` | `0x9E670000` | `Rn<<5|Rd` |
| 2 | `_a64_fmov_x_d(rd,rn)` | `fmov Xd,Dn` | `0x9E660000` | `Rn<<5|Rd` |
| 3 | `_a64_fmov_dd(rd,rn)` | `fmov Dd,Dn` | `0x1E604000` | `Rn<<5|Rd` |
| 4 | `_a64_fadd(rd,rn,rm)` | `fadd` | `0x1E602800` | `Rm<<16|Rn<<5|Rd` |
| 5 | `_a64_fsub` | `fsub` | `0x1E603800` | 同上 |
| 6 | `_a64_fmul` | `fmul` | `0x1E600800` | 同上 |
| 7 | `_a64_fdiv` | `fdiv` | `0x1E601800` | 同上 |
| 8 | `_a64_fneg(rd,rn)` | `fneg` | `0x1E614000` | `Rn<<5|Rd` |
| 9 | `_a64_fcmp(rn,rm)` | `fcmp Dn,Dm` | `0x1E602000` | `Rm<<16|Rn<<5` |
| 10 | `_a64_fcmp_zero(rn)` | `fcmp Dn,#0.0` | `0x1E602008` | `Rn<<5` |
| 11 | `_a64_scvtf(rd,rn)` | `scvtf Dd,Xn` | `0x9E620000` | `Rn<<5|Rd` |
| 12 | `_a64_fcvtzs(rd,rn)` | `fcvtzs Xd,Dn` | `0x9E780000` | `Rn<<5|Rd` |
| 13 | `_a64_ldr_d(rt,rn,off)` | `ldr Dt,[Xn,#off]` | `0xFD400000` | `(off/8)<<10|Rn<<5|Rt` |
| 14 | `_a64_str_d(rt,rn,off)` | `str Dt,[Xn,#off]` | `0xFD000000` | 同上 |

> **与施工图的唯一偏差**：施工图列 13 个（只有 D↔X 的 fmov）。`OP_MOV` 的
> D→D 别名（`let b = a` 且两边都落在变量 D）需要 `fmov Dd,Dn`；绕 GPR 要两条，
> 所以补第 14 个。已用 GNU as 验证：`fmov d1,d2 = 0x1E604041`。

实测（`aarch64-linux-gnu-as` + `objdump`，与施工图附录 A 逐字相同）：

```
fmov d0,x17 = 9e670220   fmov x17,d0 = 9e660011   fmov d1,d2 = 1e604041
fadd d1,d2,d3 = 1e632841 fsub = 1e633841  fmul = 1e630841  fdiv = 1e631841
fneg d1,d2 = 1e614041    fcmp d1,d2 = 1e622020  fcmp d1,#0.0 = 1e602028
scvtf d1,x2 = 9e620041   fcvtzs x1,d2 = 9e780041
ldr d0,[x28,#16] = fd400b80   str d0,[x28,#24] = fd000f80
```

**编码器自检**（`qlmc a64-enc-selftest`）仍 180 例全绿 —— 本次**没有**把这 14 个
加进 `tools/dev/a64_enc_diff.py` 的 CASES（不在写作用域，见 §8.2）；编码正确性
由 GNU as 对拍 + 产物反汇编（§6.4 的 `fdiv`/`fmul`/`fmov d6..d11` 实拍）兜底。

---

## 3. 位置模型 / 序言 / 尾声

### 3.1 vloc 三类解码（只映射，不重排）

| `vloc` | x86 含义 | A64 |
|---|---|---|
| `> 0` | GPR `loc-1` | `_a64_reg_of(loc-1)`（x19-x23 / x9-x12 / x13-x15） |
| `< 0` | 帧槽 `-loc-1` | `x28 + (F-8*(slot+1))`，`ldr/str` 8 字节 |
| `>= XLOC(64)` | XMM `loc-64` | **`d(loc-64)`**（本次新增） |

三个池与 x86 一一对应：d0-d3 = 表达式临时（`XMM_TMP0`）、d4/d5 = 恒空闲
scratch（新增 `A64_DSCR/A64_DSCR2`）、d6-d15 = 变量 + 跨调用临时（`XMM_VAR0`）。
`_alloc` / `_new_var` 一行未改。

新增两个搬运原语（x86 `_to_xmm`/`_from_xmm` 的 A64 版）：

* `_a64_f64_to_d(fc, xd, v)`：D→`fmov d,d` / 帧槽→`ldr d` / GPR→`fmov d,x`；
* `_a64_f64_from_d(fc, xd, v)`：D→`fmov d,d` / 帧槽→`str d` / GPR→`fmov x,d`。

并把两个基础函数扩到 D 落点（于是 MOV/STORE/LOAD/LOADD/LOADX/PARAM/ARG/
PARAMSTK/STKARG/CALL*/RET 全部自然支持 f64）：

```quelmara
_a64_to_reg(fc, rd, v):   loc >= XLOC → fmov rd, d(loc-64)      // 位模式进 GPR
_a64_from_reg(fc, dloc, rs): dloc >= XLOC → fmov d(dloc-64), rs // 位模式进 D
```

### 3.2 序言/尾声的三段 f64 工作（**静默错值的源头**）

`_emit_fn` 的 arch 分派在 x86 序言**之前**就 `return _emit_fn_a64(fc)`，所以
x86 序言里的三段"非 IR"工作 A64 原本一段都没有。本次补进
`_a64_emit_prologue/_epilogue`（签名加 `fc`）：

| 段 | 内容 | 不补的后果 |
|---|---|---|
| ① | 保存/恢复用到的 `d6-d15`（查 `C_XSAV0` 槽；**判据是 `fc.vloc` 里有没有 `>= XLOC+XMM_VAR0` 的落点**） | f64 变量跨调用被 callee 踩掉（d6/d7 是 caller-saved） |
| ② | 写 f64 字面量常量槽（`C_F64K0` 的位模式 → `mov_imm x17,bits` + `str x17,[x28,#slot]`） | **`print(1.5)` 打 `0`：编译通过、产物错值** |
| ③ | 清零 `C_FNUM_NF` 标志槽（arm64 恒 0，纯防御） | 无（不可达） |

①的判据用 `fc.vloc` 而不是直接读 `C_XSAV0`：`qlmc a64-fn-selftest` 走
"空 FnCtx"（没跑过 `_alloc`，`C_XSAV0` 区是 0），直接读会把 10 个"槽 0"
都当成用到了 —— 裸函数骨架从 76B 涨到 156B（`a64_fn_prologue_test` 第 1 层
立刻红）。这个坑在实现中实测踩到并修掉。

**实拍证据**（`tests/a64_f64.qma` 的 A64 产物，raw 反汇编）：

```
序言保存 D 变量（C_XSAV0 槽）：
  bd0: str d6,  [x28, #152]      bd4: str d7,  [x28, #144]
  bd8: str d8,  [x28, #136]      bdc: str d9,  [x28, #128]
  be0: str d10, [x28, #120]      be4: str d11, [x28, #112]
  be8: str d12, [x28, #104]      bec: str d13, [x28, #96]
  bf0: str d14, [x28, #88]       bf4: str d15, [x28, #80]
f64 常量槽（1.5 的位模式 0x3FF8000000000000）：
  d24: mov x17, #0x3ff8000000000000
  d28: str x17, [x28, #728]
```

顺带修掉一处**块 7 暴露的**旧坑：`PARAMSTK` 的 `if dloc > 0` 没有排除 `XLOC`
—— f64 栈形参的落点是 `d0..d15`（≥64），会被当成"x86 寄存器 77"，
`_a64_reg_of(77)` 直接编译期 fail（10 个 f64 形参的夹具实测撞到）。
现在是 `dloc > 0 && dloc < XLOC`。

### 3.3 调用约定：**不动**（f64 走整型寄存器）

实参/返回值/栈实参继续走 x0-x7 / x0 / 栈（`fmov x0,d` / `fmov d,x0` 两条），
**不引入 AAPCS64 的 d0-d7** —— qlmc 内部 ABI 一直是"f64 = 8 字节位模式走整型
槽位"，x86 侧就是 `movq`。10 参 f64 夹具（第 9、10 个走 PARAMSTK/STKARG）
实测两端逐字节相同。

---

## 4. 六个 opcode 的发射（语义按 x86 原样）

分派加分派函数族（`_emit_ir_a64_*`，与 `_emit_f64` 同型，不往
`_emit_ir_a64` 塞局部变量）。

| opcode | x86 | A64 落地 | 语义要点 |
|---|---|---|---|
| `OP_F64IMM(76)` | `movabs`+`movq` | `mov_imm x17,bits` + `fmov d,x17`（槽则 `str`） | 死 opcode（v2.56 起 lowering 不发），同构实现保持两后端同形 |
| `OP_FBIN(67)` | `addsd/subsd/mulsd/divsd` | `fadd/fsub/fmul/fdiv`，**imm 0..3 逐个显式判**，无默认值 | 照抄别名规则：dst 在 D 就用 dst，**dst==b 同 D 时换 d4/d5**；a/b 的家 4 种组合统一经 `_a64_f64_to_d` |
| `OP_FCMP(55)` | `ucomisd`+`setcc`+`setnp/setp` | `fcmp` + **专用条件表** + `cset` | 表：`0x94→EQ 0x95→NE 0x92→MI 0x96→LS 0x97→**GT** 0x93→**GE**`；**GT/GE 不能套 HI/HS**（NaN 时 fcmp NZCV=0011，HI/HS 为真、x86 seta/setae 为假）；x86 的 40 行 setnp/setp 修补整段消失 |
| `OP_ITOF(68)` | `cvtsi2sd` | `scvtf` 一条 | 都是 64 位有符号、默认 round-to-nearest-even、不动 MXCSR/FPCR → 逐位一致 |
| `OP_FTOI(69)` | `cvttsd2si` | `fcvtzs` + **位模式阈值修正** | `fcvtzs` 是饱和（NaN→0、+Inf→INT64_MAX），x86 一律 INT64_MIN。修正：`x16=|bits|`（`lsl/ lsr #1`）→ `cmp |bits|,0x43E0000000000000` → `b.lo` 走 `fcvtzs`，否则 `x17=INT64_MIN`。**不是** fcmp，无额外常量槽 |
| `OP_FNEG(75)` | `btc rax,63` | `fneg` 一条 | 只翻符号位，对 NaN/±0.0 与 x86 逐位一致 |

**通用路径的放开**（只改 guard / 收口到 from_reg，不新增语义）：

| opcode | 改法 |
|---|---|
| `OP_MOV` | 任一侧 `>= XLOC` → `fmov d,d` / `ldr d` / `str d` / `fmov` 位模式搬运 |
| `OP_CONST` | dst 是 f64（`vty==TY_F64`）→ `mov_imm` + `scvtf`（0→+0.0，与 x86 xorps 位模式同） |
| `OP_STORE` | 删掉 `vty==TY_F64` 拒绝；`_a64_to_reg` 把 D 位模式 `fmov` 进 GPR 后 8 字节 `str` |
| `OP_LOAD/LOADD/LOADX` | 落点写回统一走 `_a64_from_reg`（D 落点 → `fmov d,x`） |
| `OP_PARAMSTK/STKARG` | 删掉 f64 拒绝（并修 `dloc>0` 的 XLOC 坑） |

**仍保持拒绝**（施工图 §2.5：lowering 从不发射，拒绝是第二道闸）：
`OP_PRINT(TY_F64)`、`OP_TRUNC` 的 f64 源、`OP_SYSARG` 的 f64、`OP_LEA` 的
f64 地址落点、`OP_XMM*`（SIMD，块 9）、白名单外运行库、`@ffi`。

---

## 5. `RT_F64FMT`（唯一的 f64 运行库，**629 行算法已全部移植**）

施工图把这一步标成 L（1.5–2 人日、静默错值风险最高）。本次**没有**走
"先显式拒绝"的退路，`_gen_f64_fmt`（`:24484` 起）的分支结构逐段平移：

| x86 段 | A64 实现 |
|---|---|
| `movsd xmm0,[rdx]` / `movq rax,xmm0` | `ldr d0,[x1]` / `fmov x2,d0` |
| `x==0`（含 -0.0） | `lsl/lsr #1` 得 `|bits|`、`cbz` |
| NaN | `fcmp d0,d0` + `b.vs` |
| Inf / -Inf | `cmp |bits|, DBL_MAX` + `b.hi`；符号位 `cmp x2,#0` + `b.lt` |
| 定点区间 `1e-6<=|x|<1e12` | 两个 `mov_imm+fmov` 常量 + `fcmp` + `b.mi/b.ge` |
| 定点缩放 | `fmul 1e6; fadd 0.5; fcvtzs`（值域 < 2^63，不需要 FTOI 的修正） |
| 科学计数归一 | `fdiv/fmul 10.0` 循环 + `x4` 计指数 |
| 进位 `u==1e7` | `cmp; b.ne` + `mov u,1e6; inc exp` |
| `ip=u/1e6, fp=u%1e6` | `udiv` + `msub` |
| 打 ip / 指数 | `bl __i64_fmt`（A64 版已有，x0/x1 签名正好） |
| 6 位小数 + 去尾零（含孤零零的 `.`） | `udiv/msub` 逐位写 + 倒扫 `'0'`/`'.'` |
| 特殊值 "0"/"nan"/"inf"/"-inf" | `strb` / 一条 `str w`（"nan\0"/"inf\0"） |

**寄存器纪律**（§3.6）：只碰 `x0-x14` 与 `d0-d3`；不碰 x19-x28 / d6-d15；
跨 `bl` 活着的 `buf/pos/fp/exp` 全在 96B 栈帧里（`[sp+0]x30 [sp+8]buf
[sp+16]pos [sp+24]fp [sp+32]exp`），`bl` 前存了 x30。

**接线 4 处（缺一条就是"放行了但 bl 进 x86 死字节"）**：

1. `_emit_ir_a64_callrt` 白名单加 `RT_F64FMT`；
2. `_a64_rt_supported` 加 `RT_F64FMT`；
3. `_a64_emit_late_runtime`：`need_f64fmt = _a64_rt_used(...,RT_F64FMT)` +
   **依赖闭包 `need_f64fmt ⇒ need_i64fmt`**（F64FMT 内部 `bl __i64_fmt` 的
   fix 落在 `ctx.fixes`，与 str2int→eprint 同型）+ 按需发射；
4. `_a64_gen_f64_fmt_a64` 第一句 `ctx.rt_pos.set(RT_F64FMT, len(code))` ——
   覆盖 x86 `_gen_f64_fmt` 写下的 x86 偏移。

诊断文案同步：`_a64_unsupported_rt` 的"已生成"清单加 `F64FMT(23)`；
`_a64_unsupported` 加"已放行（块 7）"一行。

**三处调用点一处未改**（`print(f64)` / f-string 插值 / `.to_str()`）：
都先把 f64 落帧槽再传**地址**，F64FMT 只面对内存槽。三条路径都有实测
（主夹具 6、7 段）。

---

## 6. 判据与实测

### 6.1 五个最小夹具（任务验收原样）

同一个 qlmc 编两份：`--target elf` 本机跑、`--target arm64` qemu-aarch64 跑。

| 夹具源码 | elf stdout | qemu stdout | stderr | rc |
|---|---|---|---|---|
| `fn main() { print(1.5) }` | `1.5\n` | `1.5\n` | 都空 | 0/0 |
| `fn main() { print(1.5 + 2.5) }` | `4\n` | `4\n` | 都空 | 0/0 |
| `fn main() { print(1.5 < 2.5) }` | `true\n` | `true\n` | 都空 | 0/0 |
| `fn main() { print(to_int(1.5)) }` | `1\n` | `1\n` | 都空 | 0/0 |
| `fn main() { print(-1.5) }` | `-1.5\n` | `-1.5\n` | 都空 | 0/0 |

`tests/a64_f64_test.py`：**通过 44 项 失败 0 项 SKIP=0**（主夹具 64 行精确 golden +
5 条最小夹具 × (编译/容器/stdout/stderr/rc/golden/rc值) + 2 条额外判据）。

### 6.2 施工图 §5.1 的 9 组夹具复跑（qemu vs elf，逐字节）

`/tmp/f64p/` 里的设计期夹具直接用最终编译器重跑：

```
fmt1(24 行) arith1(34 行) dreg1 e1 e2 e3 e4 e5 e6
p1_print p2_arith p2b_arith p3_cmp p4_toint p6_neg p7_fn p11_struct
p10_tostr parse_inline
=> DESIGN-FIXTURES 通过 19 项 失败 0 项
```

关键 golden 与施工图附录 C 逐字相同：

* `fmt1`：`999999999999.000064`（x86 `|x|*1e6+0.5` 的双精度丢精度怪值，
  **原样复刻**）、`1e+12`、`9e-7`、`1.234568e-7`、`9.999889e-321`、
  `-2.5e-8`；
* `arith1` 34 行（四则/混合 int 提升/6 种比较/NaN/to_int/to_float/函数/
  f64 字段）；
* `e6`（FTOI 语义）逐字节相同：

```
to_int(nan) / to_int(+Inf) / to_int(-Inf) => -9223372036854775808（三条）
to_int(1.0e-320) => 0
to_int(±2.0e18)  => ±2000000000000000000
```

`parse_inline`（内联 `f64_parse`，**不 import std.f64**）4 行全同；
`parse_bad` 的 stderr `assert failed: f64_parse: 不是十进制数` + rc=1 逐字节同。

### 6.3 额外压力夹具（自测，不入库）

* `stress.qma`：12 个 f64 变量（d6-d15 + 溢出槽）、循环累加、10 参 f64
  （栈形参）、`vec[f64]` push/get、f64 结构体字段、插值、`.to_str()`、
  `±Inf`/NaN/次正规 —— 两端逐字节相同；
* `interp.qma`：`f"v={a} n={n}"` / `f"{a+0.5}"` 两条插值路径 —— 同；
* `big.qma`：`1.0` 连乘 100 次（1e+100）、1/10 连除 20 次（1e-20）、
  2^68、2^-330（次正规）、`to_int(2^-330)` —— 同。

### 6.4 机器码层判据（防"输出对但算术被折叠"）

`tests/a64_f64_test.py` 的 `has_fdiv_word`：主夹具 A64 产物里必须出现
`0x1E601800` 族 `fdiv`。反汇编实拍（raw code bytes）：

```
af8: 1e641800  fdiv d0, d0, d4     ; half(5.0) = v / 2.0
b6c: 1e660800  fmul d0, d0, d6     ; sq(3.0) = x * x
b0:  9e670006  fmov d6, x0
bf8: 9e670006 9e670027 9e670048 …  fmov d6..d11, x0..x5   ; add10 的 6 个寄存器形参
```

### 6.5 负控（保持拒绝，不是回归）

| 负控 | 结果 |
|---|---|
| `print(1e300)`（不可折叠 f64 字面量）在 `--target arm64` | rc=2、**无产物**、stderr `qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 AArch64 后端没有运行时 f64 解析`（M30 / `07-gaps §4.6b`；ELF 侧已由 ELF-strtod 块补齐，A64 按设计不做 `RT_FPARSE`） |
| `tests/a64_arch_test.py` 3g：SIMD `xmm_load` 在 arm64 | rc=2 + 诊断点名 + 无产物（块 9 未实现） |
| `a64_mem_test` 的 `spawn` 负控 | 仍 rc=2 + `尚未实现运行库例程 RT_`（块 8 未接线） |

---

## 7. 门禁

### 7.1 既有 A64 套件 + 新判据（用最终编译器实跑）

```
a64_mem_test.py          通过 41 项 失败 0 项 SKIP=0
a64_arch_test.py         通过 22 项 失败 0 项        （--self-test + 真编译器两段）
a64_fn_prologue_test.py  通过 5 项  失败 0 项 SKIP=0
a64_str2int_test.py      通过 48 项 失败 0 项 SKIP=0
a64_f64_test.py          通过 44 项 失败 0 项 SKIP=0 （新增）
toml_serial_test.py      通过 64 项 失败 0 项
```

汇总门禁（新接的第 8 级 + 既有 5 级）：

```
bash tools/dev/run_a64_gates.sh --only a64_mem,a64_arch,a64_prologue,a64_str2int,toml_serial,a64_f64 \
     --qlmc /tmp/f64w/qlmc5 --workdir /tmp/f64w/ci2
== 汇总：6 PASS / 0 FAIL / 0 SKIP ==（总耗时 2.10s）
  PASS a64_mem       通过 41 项 失败 0 项 SKIP=0
  PASS a64_arch      通过 22 项 失败 0 项
  PASS a64_prologue  通过 5 项 失败 0 项 SKIP=0
  PASS a64_str2int   通过 48 项 失败 0 项 SKIP=0
  PASS toml_serial   通过 64 项 失败 0 项
  PASS a64_f64       通过 44 项 失败 0 项 SKIP=0
```

`run_a64_gates.sh --list`：第 8 级 `a64_f64  A64 块 7：f64（编码/发射/print，x86 vs qemu 三通道）`。

### 7.2 静态门禁

```
check_cases.py --strict --max-gap 108   RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增）
check_docs.py                           PASS（714 个 Markdown；无过期断言/索引完整/数字单一来源）
check_bad.py                            PASS（102 个负向用例两侧按预期编不过）
check_static_words.py                   PASS（std 66 槽 + qlmc 19 个 SW_*）
check_op_names.py                       PASS（92 项）
```

`check_names.py` 有 **2 处红，均为宿主机既有、与本块无关**（HEAD 上就有）：
`docs/reports/GFX-PRESENT-REPORT.md:255` 的"无旧名残留"行本身含旧名 `rosoto`、  <!-- legacy-ok: 历史报告对旧名门禁结果的引用，非代码残留 -->
`docs/reports/GFX-WINTITLE-REPORT.md:258` 引用了它。块 7 未新增任何旧名/路径/符号。

### 7.3 x86-64 零变化（红线）

```
$ /tmp/f64w/ab.sh /tmp/f64w/qlmc0 /tmp/f64w/qlmc5 b7      # 14 夹具 × {win,elf}
SUMMARY tag=b7 {'same':28,'different':0,'both-reject':0,'rc-mismatch':0,'missing':0}
```

`qlmc0` = 改动前 HEAD 冷编的基线编译器（md5 `319cdcda…`）；`qlmc5` = 改动后
（md5 `a1b0279…`）。**28/28 产物逐字节相同**。

**非 f64 的 A64 产物也零变化**（布局红线 §5.4：新编码器/新例程只在用到时出现）：

```
hello / fib / collatz / s6_vec / a64_strcat / a64_assert / a64_eprint × {elf, arm64}
SUMMARY {'same':14,'different':0,'both-reject':0}
```

### 7.4 自举不动点 / 注释扰动

```
/tmp/sub_c.exe build qlmc.qma --target elf -o qlmc5      a1b02797731a6cf7533a6b28be3f93a0
qlmc5   build qlmc.qma --target elf -o self1              a1b02797731a6cf7533a6b28be3f93a0
self1   build qlmc.qma --target elf -o self2              a1b02797731a6cf7533a6b28be3f93a0
=> qlmc_new == self1 == self2（固定点成立）

源尾加一行注释后冷编：qlmc_perturb 同 md5 => PERTURB-IDENTICAL
```

### 7.5 CASES 登记验证（stage-0 与 qlmc 两侧 + PE 容器）

`tests/a64_f64.qma` 以 2 元组（真差分）登记前实测：

```
stage-0 native (ELF) 与 qlmc ELF：stdout 逐字节相同、rc=0
stage-0 PE 与 qlmc PE（wine）：stdout/stderr/rc 逐字节相同，且与 ELF golden 同
```

---

## 8. 未达成 / 卡点（如实登记）

1. **`RT_FPARSE` 没有实现**（按施工图 §4.2 的决策）：A64 上不可折叠的 f64
   字面量（`1e300`、`123456789.123456789`、`9223372036854775808.0` 等）仍是
   编译期 rc=2。连带后果：`import std.f64` 在 A64 上仍编不过（`std/f64.qma:162`
   的 19 位字面量 —— M30，与块 7 无关）。块 7 的解析语义判据改用**内联**
   `f64_parse`（`fmt`/`parse_inline`，实测 4 行 golden 全同）。
   **下一步**：单独一块做 A64 运行时 f64 解析（纯整数/浮点手写，几倍于
   F64FMT 的工作量），或先修掉 `std/f64.qma` 的 19 位字面量让 A64 至少能
   import（`task-24` 已在另一工作树做 ELF 侧）。
2. **编码器自检没扩**：14 个新编码器未加进 `tools/dev/a64_enc_diff.py` 的
   CASES + `tools/stage0/qlm_arm64_enc.py` 的同名纯函数，`_a64_selftest` 仍是
   180 例。原因是 `tools/stage0/*` 与 `tools/dev/a64_enc_diff.py` **不在本任务
   写作用域**。替代证据：GNU as 逐条对拍（§2）+ 产物反汇编（§6.4）。
   **下一步**：按施工图 §2.4 补 Python 侧同名函数 + CASES + `--emit-body`
   重新生成自检（纯机械工作，约 0.5 人日）。
3. **`tests/a64_emu.py`（L4 独立解码器）没有加 FP 指令**：块 7 的判据用
   qemu（L1）+ 容器（L2）+ 反汇编（L3-lite），L4 无 qemu 的 CI 层仍只覆盖
   整数/字符串。**下一步**：按施工图 §5.3 给 `a64_emu.py` 加独立 SIMD&FP
   寄存器堆 + 13 条指令的解码/执行（约 120–180 行 Python）—— 该文件不在本
   任务写作用域。
4. **文档未同步**：`docs/07-gaps.md §4.6b`、`docs/handoff/A64-EMIT-IR-DESIGN.md
   §4 块 7`、`MEMORY-BACKLOG.md M02` 仍写"块 7 未实现"。本报告是唯一新增
   文档；docs 更新留给 Lead 的文档收口（task-25/docs57 只含 RELEASE/06/09）。
5. **性能没有度量**：f64 的 A64 产物比 x86 长（FP 指令没有内存操作数，
   `addsd xmm,[slot]` 退化成 `ldr d + fadd`），本次只保证正确性/逐字节一致，
   没有跑基准。**下一步**：把 `bench/speed` 的 f64 项接进 A64 计时（目前
   bench 只测 ELF/PE）。
6. **多线程下的 f64 未验证**：块 7 只验单线程（spawn/原子属块 8，仍未接线）。

---

## 9. 复现命令

```bash
cd /root/Quelmara/wt-f64impl

# 1) 冷编编译器
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/f64w/qlmc5
chmod +x /tmp/f64w/qlmc5     # 644 时 qemu 会静默 rc=1

# 2) 块 7 主判据（44 项：64 行 golden + 5 条最小夹具 + 容器/fdiv/负控）
python3 tests/a64_f64_test.py --qlmc /tmp/f64w/qlmc5

# 3) 单条最小夹具（原样）
for s in 'print(1.5)' 'print(1.5 + 2.5)' 'print(1.5 < 2.5)' 'print(to_int(1.5))' 'print(-1.5)'; do
  printf 'fn main() { %s }\n' "$s" > /tmp/f64w/m.qma
  /tmp/f64w/qlmc5 build /tmp/f64w/m.qma --target elf   -o /tmp/f64w/m.e
  /tmp/f64w/qlmc5 build /tmp/f64w/m.qma --target arm64 -o /tmp/f64w/m.a
  chmod +x /tmp/f64w/m.e /tmp/f64w/m.a
  /tmp/f64w/m.e; qemu-aarch64 /tmp/f64w/m.a
done

# 4) 既有 A64 套件
python3 tests/a64_mem_test.py        --qlmc /tmp/f64w/qlmc5
python3 tests/a64_arch_test.py       --qlmc /tmp/f64w/qlmc5
python3 tests/a64_fn_prologue_test.py --qlmc /tmp/f64w/qlmc5
python3 tests/a64_str2int_test.py    --qlmc /tmp/f64w/qlmc5

# 5) 汇总门禁（新增第 8 级）
bash tools/dev/run_a64_gates.sh --only a64_f64 --qlmc /tmp/f64w/qlmc5 --workdir /tmp/f64w/ci
bash tools/dev/run_a64_gates.sh --qlmc /tmp/f64w/qlmc5 --workdir /tmp/f64w/ci2

# 6) 静态门禁
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_bad.py

# 7) x86 A/B（28 组合）
/tmp/f64w/ab.sh /tmp/f64w/qlmc0 /tmp/f64w/qlmc5 b7

# 8) 自举不动点 + 注释扰动
/tmp/f64w/qlmc5 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/f64w/self1
/tmp/f64w/self1 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/f64w/self2
md5sum /tmp/f64w/qlmc5 /tmp/f64w/self1 /tmp/f64w/self2
cp bootstrap/qlmc/qlmc.qma /tmp/f64w/p.qma && echo '// 扰动' >> /tmp/f64w/p.qma
/tmp/sub_c.exe build /tmp/f64w/p.qma --target elf -o /tmp/f64w/qlmc_perturb
```

---

## 10. 提交

| 提交 | 内容 |
|---|---|
| `eef8f1f` | 编码器族 + D 映射 + 序言/尾声 + 6 个 opcode + 通用路径 |
| `e998fbf` | `RT_F64FMT`（629 行算法移植）+ 4 处接线 + PARAMSTK XLOC 修复 + 诊断清单 |
| `1aba486` | `tests/a64_f64.qma` + `tests/a64_f64_test.py` + CASES 登记 + arch 棘轮（3f→正向、3g→SIMD） |
| 本报告提交 | `docs/reports/A64-F64-IMPL-REPORT.md` + `tools/dev/run_a64_gates.sh` 第 8 级接线 |

`VERSION` 保持 `5.57.0`；未 push；未修改其它工作树；未改 `std/`、`docs/`、
`tools/stage0/`。

---

## 11. 风险与下一步（按影响排序）

| # | 风险 / 下一步 | 说明 |
|---:|---|---|
| 1 | **A64 运行时 f64 解析缺失**（M30 类） | `1e300` 只能编译期拒绝；`import std.f64` 仍编不过。真实 f64 负载迟早要它（一个独立块） |
| 2 | **编码器自检未扩** | 14 个新编码器只靠 GNU as/反汇编，没有 `a64-enc-selftest` 的常驻回归（施工图 §2.4 的机械工作） |
| 3 | **`a64_emu.py` 无 FP** | 无 qemu 的 CI 层覆盖不到 f64；需要独立解码器扩充 |
| 4 | **性能未量化** | FP 无内存操作数形态，A64 产物略长；正确性已锁，性能待基准 |
| 5 | **文档过期** | `07-gaps §4.6b`、`A64-EMIT-IR-DESIGN §4 块 7`、`MEMORY-BACKLOG M02` 需要改成"已落地（部分）" |
| 6 | **多线程 f64** | 块 8 线程/原子未接线，f64 只在单线程下验证 |
