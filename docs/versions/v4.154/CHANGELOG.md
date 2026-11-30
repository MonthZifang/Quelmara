# v4.154 — `(x & M) == 0` 融合成单条 `test`（qlmc）

- 日期：2026-11-30
- 任务：用户要求"把性能最差的都优化一遍"。本版落地第一个**纯 peephole**、
  零风险收益项：qlmc 一直把 `(x & M) == 0` 发成"`and` 到临时寄存器 + `cmp 0`"
  三条指令，而 C 编译器（gcc / zig cc）早就是一条 `test`。
- 影响面：编译器（stage-1 `bootstrap/qlmc/qlmc.qma` 的优化层 + 发射层）。

## 动机

热循环里判"第几个元素" / 位测试是常见形状：

| 基准 | 形状 |
|---|---|
| `b35_branch` | `if (i & 3) == 0` |
| `b15_loopsum` | `(i & 7) == 0` |
| `b47_bitcount` / `b85_count_ones` | `c + (n & 1)` 后判奇偶 |
| `b81_bit_reverse` | `(v & 1)` |
| `b7_sort` | partition 里的位测试 |

原 IR（优化后、发射前）：

    BINI d = a & M        ; `and` 进一个临时/变量 d
    JCMPI cc, d, 0, L     ; 再拿 d 跟 0 比

C 只要 `test a, M` + `jcc` —— **一条**。

## 改动

| 位置 | 改动 |
|---|---|
| `_opt_and_test`（新增） | 形状级 peephole：`BINI(and, M)` 的结果 `d` 满足 **临时值 + 单定义 + 单使用**、M 在 `[1, 0x7FFFFFFF]`、使用者是同块内紧跟的 `JCMPI cc,d,0,L`（`cc ∈ {e,ne}`）或 `CMPI d,0` + `JZ/JNZ` 时，折成一条 `test a, M` + `jcc` |
| `FLAG_TEST` 标记（`dst \| 0x100`） | 融合形态用 `JCMPI.dst` 的高位当标记。**低位仍是 jcc 码**，所以所有既有 `dst & 0xFF` 的判断、以及"`b` 槽是常量不是 vreg"的判据全部无需改动 |
| `_emit_jcmpi`（新增，从 `_emit_ir` 抽出） | 按标记发 `test` 或 `cmp`。抽成独立函数是**硬要求**：`_emit_ir` 的帧贴着 `SLOT_TEMP`(416) 上限，加局部变量会让 qlmc 编不过自己（v3.90 已踩过一次） |
| `_test_imm`（新增发射器） | `REX.W F7 /0 id` = `test r64, imm32` |
| `_opt` 流水线 | 在 `_opt_empty_jumps` 之后、`_opt_thread_jumps` 之前调用 |

## 安全性

- **只放行 `e`(0x84) / `ne`(0x85)**。`l/g/le/ge` **不能**这样换：`test` 只算
  AND 的标志，SF/OF 语义与"`and` 后跟 `cmp 0`"不同。
- M 限制在 `[1, 0x7FFFFFFF]`：`test r64, imm32` 的 imm32 **符号扩展**，
  高位置 1 的掩码（负数）会把高 32 位也置 1，语义就变了。
- 要求 `d` 是临时值、单定义、单使用，且中间不许夹控制流 —— 全是形状判据，
  不依赖别名/类型推断，**不动点天然安全**。

## 验证

| 项 | 结果 |
|---|---|
| 自举不动点（stage2 == stage3） | **PASS**（820224 B 两代逐字节相同） |
| `python tests/qlmc_test.py` | **PASS=136 FAIL=0**（含全部 selfhost 差分 + 并行确定性） |
| `python tools/dev/qlmc_coverage.py` | **PASS：70 / 70**（基线未动） |
| IR 形状确认 | `b35_branch` 的 `JCMPI dst=389` = `0x185`（JNZ\|FLAG_TEST），
  反汇编为 `test r14, 3` / `jne` |
| `python tools/dev/check_docs.py` | PASS |

## 已知边界

- 本机为共享小机（5.4 GB / 12 核共享），**权威性能数字一律以 CI 的
  `bench` job 为准**（v4.152 的约定）。本版没有新增基准数字。
- 这一条只是"少一条指令"，对 b35 这类**被 gcc 循环展开甩开**的项不构成
  数量级改变 —— 结构性缺口（无循环展开、无自动向量化、寄存器池 7 个）
  仍在 `docs/07-gaps.md` 与 `docs/handoff/PERF-ROADMAP.md` 记着。
