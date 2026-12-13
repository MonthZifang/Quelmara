# A64-1 第一步 —— AArch64 编码器移植（实施记录）

- 日期：2026-12-14
- 分支：`a641`（worktree `/root/Quelmara/wt-a641`），基线 `b8ad8d3`（v5.22.0）
- 方案：`docs/handoff/P4-A64-EMISSION-PLAN.md` §3.1 改动点 1（编码器，4–6 人日）
- 提交：`7ef92e3`（编码器 + 自检）、`317c9eb`（CSEL 修复 + GNU as 对拍）
- **本步只做编码器**：不含 `_emit_ir_a64`、序言/尾声、A64 ELF 容器、运行库

---

## 一、范围与形状

把 `tools/stage0/qlm_arm64_enc.py` 的 **23 个公开纯函数**（约 114 行核心）
和 `tools/stage0/qlm_arm64.py` 里 `EncA64` 的**纯指令方法**移植成
`bootstrap/qlmc/qlmc.qma` 的独立 `_a64_*` 函数族：

| 组 | 函数数 | 说明 |
|---|---:|---|
| 23 个核心纯函数 | 23 | `_a64_movz` … `_a64_nop`，与 Python 一一对应 |
| `EncA64` 纯指令扩展 | 38 | 逻辑/乘除/移位/访存/原子/屏障/`mrs`/`csel` 等 |
| 校验/缓冲区/回填原语 | 11 | `_a64_ck_*`、`_a64_put`、`_a64_patch_word`、`_a64_fix_*` |
| 自检 | 25 | 9 个分组函数 + 1 个分发 + 15 个打印辅助（**不参与产品发射**） |
| **合计** | **97** | 全部 `_a64_*`，独立吃各自的 416 槽预算 |

设计决定：

1. **单字函数返回 `int`（32 位指令字）**，与 Python 纯函数一一对应；写缓冲
   统一走 `_a64_put(code, w)` → 现有 `_w32`（4 字节小端）。这样每个函数
   可以独立和 Python/GNU as 对拍，不需要 vec 参数。
2. 多字函数只有两个：`_a64_mov_imm(code, rd, value)`（1–4 条 MOVZ/MOVK）
   和 `_a64_adrp_add(code, rd, pc, target)`（固定两字窗口）。
3. PC 相对指令继续显式收 **绝对地址 `pc` / `target`**（与 Python 同设计）：
   编码函数无状态，布局/标签解析留给 A64-1 后半。
4. **不塞进 `_emit_ir`**：`_emit_ir` 一行没改（帧 364 未变）。A64-1 后半
   的分派点仍在 `_emit_fn` 的 `arch == ARCH_A64` 分支。
5. 状态机只落"整字回填"原语（`_a64_patch_word` / `_a64_fix_b26` /
   `_a64_fix_b19` / `_a64_fix_ldr19` / `_a64_fix_adrp_add`）。**没有**新增
   `FK_A64_*` 或新的 `Fix` 解析器 —— 那些必须与 `resolve_seq` / `resolve_fn`
   一起设计，属于 A64-1 后半。

---

## 二、23 个核心函数清单（与 Python 签名对照）

| Python | Quelmara | 说明 |
|---|---|---|
| `movz(rd, imm16, shift=0)` | `_a64_movz(rd, imm16, shift)` | MOVZ |
| `movk(rd, imm16, shift=0)` | `_a64_movk(rd, imm16, shift)` | MOVK |
| `mov(rd, rm)` | `_a64_mov(rd, rm)` | ORR Xd, XZR, Xm |
| `mov_imm(rd, value)` | `_a64_mov_imm(code, rd, value)` | 1–4 字，写入 code |
| `add_imm(rd, rn, imm12, lsl12=False)` | `_a64_add_imm(rd, rn, imm12, lsl12)` | ADD imm12 |
| `add_reg(rd, rn, rm, shift=0)` | `_a64_add_reg(rd, rn, rm, shift)` | ADD 寄存器 |
| `sub_imm(...)` | `_a64_sub_imm(...)` | SUB imm12 |
| `sub_reg(...)` | `_a64_sub_reg(...)` | SUB 寄存器 |
| `add(...)` / `sub(...)` | `_a64_add` / `_a64_sub` | 寄存器形态别名 |
| `cmp(rn, rm, shift=0)` | `_a64_cmp(rn, rm, shift)` | SUBS XZR |
| `cmp_imm(rn, imm12, lsl12=False)` | `_a64_cmp_imm(rn, imm12, lsl12)` | SUBS XZR imm |
| `ldr(rt, rn, offset)` | `_a64_ldr(rt, rn, offset)` | 无符号缩放 |
| `str(rt, rn, offset)` | `_a64_str(rt, rn, offset)` | 无符号缩放 |
| `ldr_literal(rt, pc, target)` | `_a64_ldr_literal(rt, pc, target)` | imm19 |
| `adr(rd, pc, target)` | `_a64_adr(rd, pc, target)` | imm21 |
| `adrp(rd, pc, target)` | `_a64_adrp(rd, pc, target)` | 页差 21 位 |
| `b(pc, target)` | `_a64_b(pc, target)` | imm26 |
| `bl(pc, target)` | `_a64_bl(pc, target)` | imm26 |
| `b_cond(pc, target, cond)` | `_a64_b_cond(pc, target, cond)` | cond 用 0..15 整数 |
| `ret(rn=LR)` | `_a64_ret(rn)` | RET |
| `svc(imm16=0)` | `_a64_svc(imm16)` | SVC |
| `nop()` | `_a64_nop()` | NOP |

Python 的字符串条件码（`"eq"/"ne"/...`）在 Quelmara 侧用 0..15 整数；
`_a64_cset` 的取反直接 `cond ^ 1`（A64 条件码取反恰好是异或 1）。

---

## 三、帧预算（实测，`irdump` 口径 `slots=(frame-32)/8`）

| 组 | 函数数 | 槽数合计 | 单函数最大 |
|---|---:|---:|---:|
| 23 个核心 | 23 | **46** | 8（`_a64_mov_imm`） |
| `EncA64` 纯指令扩展 | 38 | **38** | 6 |
| 校验/回填原语 | 11 | **51** | 16（`_a64_adrp_add`） |
| 自检 | 25 | **556** | 69（`_a64_selftest_g1`） |
| **全部 `_a64_*`** | **97** | **691** | 69 |

- 每个编码函数 0–8 槽，平均 2 槽；与方案估算的 2–5 槽一致。
- 自检 186 个 case 如果塞进一个函数会要 **417 槽**（实测，qlmc 自己都编
  不过），所以按 **20 个 case 一组**切成 9 个函数 + 1 个分发函数；最大 69
  槽，远低于 416。
- **热函数帧不变**（`irdump` 实测）：

  | 函数 | 帧槽 |
  |---|---:|
  | `_emit_ir` | **364**（与 HEAD 一致） |
  | `_lower_builtin` | **63** |
  | `lex` | **58** |
  | `parse` | **335** |
  | `_emit_fn` | **56** |
  | `main` | **256**（加自检分支后不变） |
  | `_emit_fn_a64` | **28**（仍是 stub） |

- **没有新增 static 槽 / `STATIC_SLOTS` 不变**；`check_static_words` PASS。

---

## 四、验证（为什么可信）

### 4.1 三方对拍：Quelmara == Python == GNU as

| 证据链 | 数量 | 结果 | 工具 |
|---|---:|---|---|
| Python 23 个核心 vs GNU as | 23 | **23/23** | `tools/dev/verify_arm64_enc.py`（原有） |
| Python `EncA64` 扩展 vs GNU as | 42 | **42/42** | `tools/dev/a64_enc_gnu_as.py`（本步新增） |
| Quelmara 编码 vs Python 编码 | 180 | **180/180** | `tools/dev/a64_enc_diff.py`（本步新增） |

180 组差分覆盖：23 个核心函数的边界参数（0 / 最大 / 负位移 / x0 / x30 /
x31 / `mov_imm` 的 0、全 1、INT64_MIN）、16 个条件码、ADRP 页差最大/最小、
branch 的正负极限、LDR 偏移边界、38 个扩展指令、4 组"占位 → 回填"整段
字节对拍。

### 4.2 真编译器（不是探针）

- `qlmc a64-enc-selftest` 由 **stage-0 编出的新 qlmc** 跑：`180/180`。
- 用**新 qlmc 自编的 stage2** 跑同一命令：输出与 stage-0 版**逐字节相同**
  （5828 B），再与 Python 对拍仍 `180/180`。

### 4.3 x86 侧不回归

| 判据 | 结果 |
|---|---|
| `tools/dev/product_ab.py` 115 个 selfhost × `{pe,elf}` | PE：109 相同 / 6 两侧同拒 / **0 差异**；ELF：106 / 9 / **0 差异** |
| `qlmc` 自举不动点（本步用 ELF 链验证） | stage2 == stage3，`sha256=018106129345…`，1,319,742 B |
| `tests/a64_arch_test.py --qlmc 新 qlmc` | **7/7 PASS**（`--target arm64` 仍 rc=2、无产物、诊断齐全） |
| `check_frame_slots.py` | **PASS**（上述四个热函数帧不变） |
| 文本门禁 | `check_names` / `check_origin` / `check_docs` / `check_builtin_arity` / `check_op_names` / `check_static_words` / `check_type_annot` / `check_std_import` 全 PASS；`check_cases` 的 14 个"零引用夹具"是基线就有的失败，与本步无关 |

### 4.4 顺带修掉的真错：CSEL 的 sf 位

`EncA64.csel` 原来写 `0x1A800000`（sf=0，W 形态）。GNU as 对
`csel x0, x1, x2, eq` 给的是 `0x9A800000`。W 形态会清掉高 32 位，而
`CodegenA64` 用它做 `sdiv` 的余数选择（`qlm_arm64.py:503`），大数/负数
会算错。已在 Python 与 Quelmara 两侧同步修正，并加入
`a64_enc_gnu_as.py` 的对拍用例。

---

## 五、怎么跑

```bash
# Quelmara 自检（需要先编出 qlmc；本步用 stage-0，不冷编）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \
        --target native -o build/a641/qlmc_new_elf -j 8

# 180 组 Quelmara vs Python（逐字节）
python3 tools/dev/a64_enc_diff.py --run build/a641/qlmc_new_elf

# 42 条扩展指令 vs GNU as（23 条核心仍走 verify_arm64_enc.py）
python3 tools/dev/a64_enc_gnu_as.py

# 帧 / 边界 / x86 产物
./build/a641/qlmc_new_elf irdump bootstrap/qlmc/qlmc.qma > /tmp/irdump.txt
python3 tools/dev/check_frame_slots.py --from /tmp/irdump.txt
python3 tests/a64_arch_test.py --qlmc build/a641/qlmc_new_elf
python3 tools/dev/product_ab.py --base <旧 qlmc> --new build/a641/qlmc_new_elf
```

`a64_enc_diff.py --emit-body` 会重新生成 `_a64_selftest_g*` 的函数体
（用例表在同一文件的 `CASES`；加/改用例后必须重跑，否则两侧用例集合
会不一致，`--run` 会报 `MISSING`/`EXTRA`）。

---

## 六、边界（本步**没有**做的事）

- 没有 `_emit_ir_a64`、没有 `_emit_fn_a64` 的序言/尾声（仍是 rc=2 的 stub）；
- 没有 A64 ELF 容器（入口/ADRP 回填/`e_machine=183` 写出）；
- 没有新增 `FK_A64_*`，`resolve_seq` / `resolve_fn` / `_patch32` 未动；
  状态回填原语目前只被自检调用，**尚未接 `FnCtx.fixes`**；
- 没有 A64 运行库 / syscall 层 / 栈 ABI；
- 不动 `VERSION` / `tools/stage0/qlm_cli.py` 的 VERSION 常量。

## 七、A64-1 后半的接缝

1. `_emit_fn_a64(fc)`：x29/x30 序言、x19-x28 保存、16B 对齐 → `_emit_ir_a64`
   → 尾声；逐条用本步的 `_a64_*`。
2. `_emit_ir_a64(fc, i)`：按 opcode 族拆 helper，各吃自己的 416 槽预算。
3. 重定位：给 `Fix` 加 `FK_A64_B26/B19/LDR19/ADRP_ADD`，在
   `resolve_seq` / `resolve_fn` 旁边写 A64 回填器；`_a64_fix_*` 已经就位。
4. A64 ELF 写出与最小运行库（entry/print/exit）→ qemu 行为对拍。
