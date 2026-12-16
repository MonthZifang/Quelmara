# PITFIX-REPORT —— 历史坑批次：XMM 保存 / 噪声 / 探针（task-34）

- 工作树：`/root/Quelmara/wt-pit`（分支 `pit`，基于 master `4394cf3`）
- 共享板任务：**task-34**（claim → 本次交付）
- 编译器基线：主树 PE `build/qlmc.exe`（md5 `7ab13158f1b851f4b96c5270d6266f86`）
  → 复制到 `build/qlmc.exe`；冷编用 `/tmp/sub_c.exe`（ELF 构建的 qlmc）
- 产物目录：`/tmp/pit/`；**VERSION 未改（5.57.0）**；未 push；未碰主树 / 其它 `wt-*`
- 提交（`git log --oneline`）：`0210d85`（A）→ `1636e55`（D 夹具）→
  `b7bf962`（B）→ 本文档提交（C 的文档复核 + 报告）

## 0. 结论（TL;DR）

| 项 | 修前 | 修后 | 判据 |
|---|---|---|---|
| A. XMM6-15 无保存槽 | stage-0 **43** / qlmc **46**（PE+ELF） | **43 / 43**（PE+ELF） | 最小复现 `tests/pit_xmm_save.qma` 入 CASES + 精确 43 断言 |
| B. M29 wine 噪声 | `_diag_body` 类 **0/8 PASS** | **8/8 PASS** | 8 条逐条实跑（见 §B）；`qlmc_test` 全量 0 FAIL |
| C. M31 时间戳归一化 | **基线已修**（v5.46 `32e5b60`） | 复核 10/10 + 全量 0 FAIL | `ef_diff t62_pool_log` ×10；全量 `通过 264 项 SKIP 4 项 失败 0 项` |
| D. U01 / U02 探针 | 历史记录为"静默错" | U01 **未复现**、U02 三条**均未复现** | 夹具入 CASES；另做 vreg 移位实验编译器（不提交） |
| 冷编不动点 | — | **PASS**（ELF `9cf9decd…` / PE `2e00521d…`） | stage-2 == stage-3（两目标） |
| 全量门禁 | — | 见 §E：qlmc_test `通过 678 项 失败 0 项`、elf_diff `264/4/0`、bootstrap `--strict` 全 PASS | — |

## A. XMM6-15 无保存槽（docs/reports/XMM-ALLOC-REPORT.md §6）

### A.1 最小复现（修前实测）

`tests/pit_xmm_save.qma`：`inner` 里 `let d = 2.0*3.0` 的临时值跨 `h()` 调用，
调用方 `caller` 有 8 个 f64 变量（1..8）。期望 43（36 + inner 的 1+6）。

| 编译器 | ELF | PE |
|---|---|---|
| stage-0 native | **43** | （stage-0 golden，native 43） |
| qlmc 修前（`7ab13158`） | **46**（6782 B） | **46**（7168 B） |
| qlmc 修后 | **43**（6814 B） | **43**（7168 B） |

IR 证据（修前 `irdump`）：

- `caller`：`MOV dst=5(r71)` —— 第 3 个 f64 变量 `c = 3.0` 在 **XMM8**；
- `inner`：`FBIN dst=2(r71)` —— `d` 的临时值也在 **XMM8**；
- 修后：`inner` 帧 **64 B → 72 B**（多出一个 8 字节保存槽），序言/尾声
  因此保存/恢复 XMM8；两台目标产物都从 46 变 43。

### A.2 根因与修法

`_alloc`（`bootstrap/qlmc/qlmc.qma`）先在**临时值放置之前**按当时的 `vloc`
扫描 `C_XSAV0` 保存槽（"保存槽必须在临时池基址 `tbase` 之前分配"的硬约束）；
而 `crosses > 0 && TY_F64` 的临时值是随后才在 `_temp_start_order` 循环里拿到
`XMM6+n` 的 —— 它没有保存槽。序言/尾声只保存 `C_XSAV0 >= 0` 的寄存器，
于是被调函数不保存就改写调用方的 callee-saved XMM 变量。

修法（v5.58）：

1. 在 `_alloc` 开头、保存槽扫描**之前**，用**同一份** `_temp_start_order` 与
   同一 `crosses` 判据预演一遍"会占用 XMM6-15 的 f64 临时值"，只写
   `vloc` / `C_NXF`（不占槽）；
2. 保存槽扫描随后就能看见这些临时值，按需 `_st_slot`；
3. 主循环跳过已放置的；没抢到 XMM 的落临时槽池 —— 不会出现"用了寄存器却
   没有保存槽"的组合（原来那段放置代码已删除，避免双重真相）。

### A.3 x86 A/B（旧/新编译器，全 CASES × ELF）

`elf_diff.cases()` 的 268 条：**same=258，diff=6，skip=4**（4 条 skip 是
`s12_ffi` / `s112_cb_thread` / `s113_cb_wait` / `s114_cb_timer` —— 两侧都
编不出 ELF，@ffi）。

6 条 diff **全部含 f64**（预期：新增保存槽/序言尾声）：

| 夹具 | 旧 | 新 | 为什么变 |
|---|---|---|---|
| `s46_containerelem` | 21415 B | 21523 B | `vec[f64]` / `map[int]f64` |
| `vec_elem_types`（s82） | 23720 B | 23756 B | `vec[f64]` 三条路径 |
| `f64_field_cmp` | 11492 B | 11618 B | f64 结构体字段相加 |
| `t155_interp_struct` | 9689 B | 9705 B | `Item{price:f64}` 求和 |
| `f64_elf` | 21238 B | 21256 B | std/f64 |
| `pit_xmm_save` | 6782 B | 6814 B | 本次回归夹具 |

**"不相关产物逐字节相同"成立**：258/258 个非 f64 夹具逐字节一致。

### A.4 回归

- `tests/pit_xmm_save.qma` 登记进 `tests/qlmc_test.py` 的 `CASES`（PE 差分 +
  `elf_diff` 自动派生），并在 `qlmc_test` 加专项段：stage-0 golden 当场编出
  **43**，qlmc ELF/PE 都必须是 43；46 会立即红（注释写明 46 = 调用方 XMM8 被踩）。
- 既有 f64 夹具不退化：`s21_f64`、`f64_elf`、`s46_containerelem`、
  `vec_elem_types` 等在全量 `qlmc_test` / `elf_diff` 中 0 FAIL；
  `f64_elf_test.py` 13 PASS / 1 FAIL（FAIL 是 arm64 qemu 实跑，**旧编译器同样
  失败** → 环境/既有问题，不是本修复引入）。

## B. M29：wine 环境噪声归一化

### B.1 修前实测（真实 stderr）

wine 把环境噪声写在 stderr 首行，`_diag_body()` 取 `splitlines()[0]` →
拿噪声当诊断正文；`to_int` 边界用 `stderr == want_err` 逐字节比较也被击穿：

```text
qlmc stderr = 'error: XDG_RUNTIME_DIR is invalid or not set in the environment.\n…'
修前 body  = 'error: XDG_RUNTIME_DIR is invalid or not set in the environment.'
```

逐条实跑（`/tmp/pit/m29_before_after.py`，8 条全覆盖）：

```text
常量除零 / 0:   修前=FAIL 修后=PASS
常量除零 % 0:   修前=FAIL 修后=PASS
arity extra:    修前=FAIL 修后=PASS
arity missing:  修前=FAIL 修后=PASS
substr cut-start: 修前=FAIL 修后=PASS
substr cut-end:   修前=FAIL 修后=PASS
lexer 列号:       修前=FAIL 修后=PASS
to_int 边界:      修前=FAIL 修后=PASS
=== M29 汇总：修前 通过 0 项/8 修后 通过 8 项/8
```

### B.2 修法

- `tests/qlm_diag_norm.py`：抽出 `strip_noise_lines()`，与
  `normalize_diag()` 第 2 步**共用同一份** `_WINE_NOISE` 正则（`err:*/wine:*/
  error: XDG_RUNTIME_DIR…`；`err:winediag:nodrv_*` / `err:hid:*` 都被
  `(err|fixme|warn|trace):` 覆盖）——不新写第二张表；
- `tests/qlmc_test.py`：`_diag_body()` 先剥噪声再取正文；`to_int` 边界改用同一
  剥噪比较（`_err_body()`）。

> 说明：`WINEDEBUG=-all` 不能消掉 `error: XDG_RUNTIME_DIR …`（那是 wine 启动
> 期的环境诊断），所以必须走归一化，不能靠环境变量"修"。

## C. M31：elf_diff 时间戳归一化（基线已修，本次复核）

**结论：这条在基线 `4394cf3` 上已经修好，不是本轮新增代码。** 证据：

- `tests/elf_diff.py` 的 `judge_run` 已用 `qlm_stdout_norm.compare_stdout`：
  `same` / `ts_same`（仅 ISO 墙钟不同）/`diff`（其余逐字节），对应提交
  `32e5b60`（v5.46，已是 HEAD 祖先），不是只留在 `eld` 分支；
- `t62_pool_log` 已按 B160 登记进 `CASES`（`fc14281`），`qlmc_test` 的
  stdout 判据也用同一份归一化（`compare_stdout`）；
- **复核实测**：`python3 tests/elf_diff.py t62_pool_log` 连跑 **10 次 =
  10/10 PASS**（3 次 `same` + 7 次 `ts_same`，0 FAIL）——"随机红"不再出现；
- 全量 `python3 tests/elf_diff.py`：**通过 264 项 SKIP 4 项 KNOWN-RED=0 失败 0 项**
  （268 条；SKIP 全是两侧编不出 ELF 的 @ffi 夹具）。

本轮**不改归一化实现**（避免第二张表），只把 `docs/07-gaps.md` §7.71 从
"🟡 未修"按棘轮改成 ✅ 并写回复核数字（见 §F）。MEMORY-BACKLOG 里的 M31 行
是历史生成结果，未手改（生成器 `tools/dev/memory_mine.py` 仍是旧文案）。

## D. U01 / U02 探针（结论：均未复现，但都不算已修）

### D.1 U01（§7.64 vreg 编号位移 → f64 字段相加 4→3）

夹具 `tests/pit_u01_vreg_f64.qma`（`V{x:1.5,y:2.5}.x+.y` + 字段顺序/乘法变体）：

```text
stage-0 native: 4 / 30 / 8
qlmc PE/ELF:    4 / 30 / 8        （入 CASES，作为早期警报）
```

**移位实验**：把 `bootstrap/qlmc/qlmc.qma` 的 E_BIN 分支按 v4.307 首版写法
改成"先求值 `r/l`、再 `let d = _vnew(fc)`"（临时源文件
`/tmp/pit/qlmc_u01exp.qma`，不提交），用 `sub_c.exe` 冷编 → 用它编同一夹具
仍是 **4 / 30 / 8**；s21_f64 也正常。

结论：**用文档记载的移位手法在当前源码上未复现**。这不等于"已修"：触发集合
未知，也可能已被 v4.296/v5.58 等分配器改动掩盖。判定仍需"能确定性扫 vreg
编号的控制器 / 分配器顺序断言"（PRE-D），故 `docs/07-gaps.md` §7.64 保持 🟡，
只加 v5.58 复核注。

### D.2 U02（S1-BLOCKERS C-1/C-2/C-3 三个"静默错"形状）

| 形状 | 最小夹具 | 结果（stage-0 / qlmc PE、ELF） |
|---|---|---|
| C-1 同块 `get → set → get` 吞掉后续 eprint | `tests/pit_u02_same_handle_get_set_get.qma` | **未复现**：`[probe1]` `[probe2]` 都在，stdout 7/1 两侧相同 |
| C-2 `fns.push` 后再读同一句柄越界 | `tests/pit_u02_push_then_read.qma` | **未复现**：push 后读 fns/names/nodes 正常，rc=0，7/1/3/17 两侧相同 |
| C-3 平行表 `nodes.push` / `stmtline.push` 反序崩 | `tests/pit_u02_parallel_push_order.qma` | **未复现**：反序/正序都 1/1/12 与 1/1/13，两侧相同 |

三条都登记进 `CASES`（永久差分防护）。**诚实边界**：原症状出现在 qlmc
**编译自己**的上下文（大函数/寄存器压力/`P` 句柄），独立最小夹具复现不了；
本轮的正面证据是冷编链路本身：`bootstrap_test --strict` 全 PASS（stage-2 与
stage-1 的 111/111 组产物逐字节相同、不动点成立），说明三个形状在自编时
**这一次**没有发作。仍不能判"根因已修"；若要定案，需要在自编路径里插
形状级自检（`SW_*` 标记）而不是靠外部夹具。

## E. 门禁实测

| 门禁 | 结果 |
|---|---|
| `check_bad.py` | **PASS：107/107**（41 条双侧同文，0 单侧分叉） |
| `check_docs.py` | **PASS**（724 个 Markdown，无过期断言/索引完整/版本同源） |
| `check_cases.py --strict --max-gap 108` | **RATCHET PASS：108 ≤ 108**（新增 5 条已登记差分，缺口数不变） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **通过 678 项 失败 0 项**（含 8 条 noise 修复、5 条新夹具、XMM 专项段） |
| `tests/elf_diff.py` | **通过 264 项 SKIP 4 项 KNOWN-RED=0 失败 0 项** |
| `tests/bootstrap_test.py --strict` | **全 PASS**：`[0]` stage-1 535.2s；`[1]` stage-2 5.0s / 1563136 B；`[2]` 111/111 组逐字节相同；`[2.5]` 错误路径 rc=2；`[3]` 不动点 PASS；`[3.5]` `-j auto == -j1` PASS |
| 冷编不动点（本任务命令） | **PASS**：`sub_c` → ELF md5 `9cf9decd025e2e33bc8f131edab68d08`（1,586,802 B）；该 ELF 再编自己 = 同 md5。PE：`2e00521dd29b071c55a907be7377677b`，自编 = 同 md5 |
| `tests/f64_elf_test.py` | 13 PASS / **1 FAIL**（arm64 qemu 实跑）；**旧编译器同样 13/1**，非本修复引入 |

## F. 文件与提交

```text
 M bootstrap/qlmc/qlmc.qma     （_alloc：f64 跨调用临时值先定 XMM6-15 再分保存槽）
 M tests/qlm_diag_norm.py      （strip_noise_lines，normalize_diag 复用）
 M tests/qlmc_test.py          （CASES +5 / XMM 专项段 / _diag_body / to_int）
 M docs/07-gaps.md             （§7.71 → ✅ 附复核；§7.64 加 v5.58 探针注）
 + tests/pit_xmm_save.qma
 + tests/pit_u01_vreg_f64.qma
 + tests/pit_u02_same_handle_get_set_get.qma
 + tests/pit_u02_push_then_read.qma
 + tests/pit_u02_parallel_push_order.qma
 + docs/reports/PITFIX-REPORT.md
```

- 分支：`pit`；VERSION 未动（5.57.0）；std/ 未动；未 push；未冷编进 `build/`
  作为提交内容（`build/qlmc.exe` 仅为实测用，不入库）。
- 残余/未做：U01 与 U02 都**不能判已修**（见 §D）；M31 的
  `MEMORY-BACKLOG` 旧文案未重生成；f64 夹具的 6 个 ELF 产物变化是修复的
  直接后果（§A.3），已由 stdout 差分与 `check_*` 兜住。
