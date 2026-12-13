# v5.25 — 🎯 **A64-1 编码器完成：Quelmara 自己有了 aarch64 编码器**（97 个 `_a64_*`）

- 日期：2026-12-14
- 影响面：`bootstrap/qlmc/qlmc.qma`（+1066）、`tools/dev/a64_enc_diff.py`（新）、
  `tools/dev/a64_enc_gnu_as.py`（新）、`tools/stage0/qlm_arm64.py`（仅 CSEL 一处）、
  `docs/handoff/A64-1-ENCODER.md`（新）

## 一、结果：**三方对拍 180/180**

| 验证 | 结果 |
|---|---|
| **Python 23/23 vs GNU as** | ✅（原 `verify_arm64_enc.py`） |
| **Python 扩展 42/42 vs GNU as** | ✅（新 `a64_enc_gnu_as.py`，含 `adrp_add` 两字） |
| **Quelmara 180/180 vs Python** | ✅（新 `a64_enc_diff.py`，`qlmc a64-enc-selftest`） |

**而且**：stage-0 编出的新 qlmc **180/180**；**新 qlmc 自编的 stage2 跑同一命令，输出与 stage-0 版逐字节相同**（5828 B），再对拍仍 **180/180**。

覆盖：23 核心边界（0 / 最大 / 负位移 / `x0`/`x30`/`x31` / `mov_imm` 0 与全 1 与 `INT64_MIN`）、
**16 个条件码**、`ADRP` 页差极值、branch 正负极限、`LDR` offset 边界、38 个扩展指令、4 组"占位→回填"整段字节。

## 二、97 个 `_a64_*` 函数

| 组 | 数量 | 槽数合计 | 单函数最大 |
|---|---:|---:|---:|
| 23 核心编码 | 23 | **46** | 8（`_a64_mov_imm`） |
| 38 扩展指令 | 38 | **38** | 6 |
| 11 原语/回填 | 11 | **51** | 16（`_a64_pc_rel`） |
| 25 自检 | 25 | 556 | 69 |
| **合计 97** | | **691** | |

**核心编码函数平均 2.0 槽、最大 8** —— 符合方案估计的 2–5 槽。

**热函数帧全部不变**：`_emit_ir` **364**、`_lower_builtin` **63**、`lex` 58、`parse` 335、
`_emit_fn` 56、`main` 256、`_emit_fn_a64` 28（仍 stub）。`check_frame_slots.py` PASS。

**自检的帧问题值得记**：186 个 case 塞一个函数要 **417 槽（qlmc 自己编不过）**，
已按 20 个一组切成 9 个分组函数 + 1 个分发。

## 三、🔴 靠 GNU as 对拍抓到的一个真错

> `EncA64.csel` 原来发 `0x1A800000`（**sf=0，W 形态**），
> 而 GNU as 对 `csel x0,x1,x2,eq` 是 `0x9A800000`（**X 形态**）。

**W 形态会清高 32 位** —— stage-0 用它做 `sdiv` 余数选择，**大数/负数会算错**。

已在 **Python 与 Quelmara 两侧同步修正**，并加入 GNU as 用例。

> **这就是"三方对拍"的价值** —— 如果只对比 Quelmara vs Python，两边的同一个错误会互相印证。
> **GNU as 是唯一独立判据。**

## 四、其他回归

| 判据 | 结果 |
|---|---|
| **x86 产物逐字节不变** | `product_ab.py`：115 selfhost × {pe,elf} → PE 109 相同 / 6 两侧同拒 / **0 差异**；ELF 106 / 9 / **0 差异** |
| **自举不动点**（ELF 链 stage2 vs stage3） | **sha256 相同** `01810612…`（1,319,742 B） |
| **`a64_arch_test.py`** | **7/7 PASS** —— `--target arm64` 仍 **rc=2、无产物、诊断齐全** |
| stage-0 A64 执行级 | `a64_iface_test.py` 全量 **7/7 PASS** |
| 文本门禁 | 全 PASS |

## 五、边界（没做的事，如实）

- **没有 `_emit_ir_a64`、没有 A64 序言/尾声** —— `_emit_fn_a64` 仍是 rc=2 stub，`--target arm64` 行为不变
- **没有 A64 ELF 容器、运行库、syscall 层**
- **没有新增 `FK_A64_*`**；回填原语目前只被自检调用，**尚未接 `FnCtx.fixes`**
  （这是 A64-1 后半与 `resolve_seq`/`resolve_fn` 一起做的接缝）

**接缝清单写进 `docs/handoff/A64-1-ENCODER.md`。**

## 六、意义

| 之前 | 现在 |
|---|---|
| aarch64 只有 stage-0（Python）的编码器 | **qlmc（产品）自己也有 aarch64 编码器** |
| 改编码器只能靠 6 分钟冷编验证 | **`qlmc a64-enc-selftest` 秒级验证，180 组** |
| 编码正确性只对过 Python | **三方对拍（Quelmara / Python / GNU as）** |

> **`a64-enc-selftest` 会成为 A64 发射层的永久判据** ——
> 每次改编码器都能秒级验证，不用等冷编。**这比"完成本任务"更有价值。**

## 七、下一步（A64-1 后半）

1. **A64 ELF 容器**（`e_machine=183`、PIE、单 PT_LOAD）
2. **A64 序言/尾声 + 寄存器分配对接**
3. **`_emit_ir_a64`**（IR → A64，最小子集约 27 个 opcode → hello/fib）
4. **最小 runtime**（entry / print_str / print_i64 / exit）
5. **把回填原语接进 `FnCtx.fixes`**

判据：qemu 实跑，`-strace` 仅 `write(64)` / `exit_group(94)`。
