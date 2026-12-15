# RECFIX-REPORT —— recinline P0 修复：RET0 隐式零返回 + 尾部自递归循环改写

- 任务：task-78（Lead，已入 master `b7b0a40`）、task-80（本分支 `recfix`，基于 `4ff2549`）；发现于 task-76 独立复核。
- 基线：master `4ff2549`（含 storesel2 / iter2 等）→ 本修正分支 `recfix` `23109fc`。
- 编译器指纹（Windows PE）：
  - 基线 v5.59（pre-v5.60）：`94e85119…`（`/root/Quelmara/wt-storesel/build/qlmc.exe`）
  - 修复前 master `4ff2549`：`0b6faacb…`（1,776,640 B）
  - 修复后 `recfix`（固定点）：**`3d4f1fba…`**（1,777,664 B，q1==q2==q3）
- 相关代码：`bootstrap/qlmc/qlmc.qma`（`_il_self_calls` 新增；`_inline_v1_self_try` 两条 guard）、`tests/qlmc_test.py`（qlmc-only 回归段）、`docs/BACKLOG.md`（行号位移，生成器重生成）。

## 0. 结论

| 症状 | 修复前 | 修复后 | 归属 |
|---|---|---|---|
| RET0 隐式零返回（`tests/s_tail_ret0.qma`） | 编译 rc=2：`函数结尾缺少 return` | rc=0，输出 `tail-ret0-ok`；default == `--no-rec-inline` 产物（`db707fb4…`, 6283 B） | Lead `b7b0a40`（`_ret_terminates==0` guard），本报告复核 |
| 尾部自递归循环改写（deep 1e6） | 编译 rc=0，运行 **SIGSEGV rc=139** | rc=0，输出 `tail-deep-ok`；default == `--no-rec-inline` | 本分支 `23109fc`（`_il_self_calls` + `_tail_body` 单自调用 guard） |
| `b58_rec_sum` 性能 | master 5.947 ms（base 0.901 ms） | **0.881 ms**，产物 == `--no-rec-inline`（`cc57c649…`） | 同上 |
| `b3_recursion` 收益 | base 8.214 ms | **6.282 ms（+23.5%）**；产物 == master `0b6faacb` 产物（`1d39b2f0…`） | 内联保留 |
| `b77_rec_fib` 收益 | base 0.706 ms | **0.575 ms（+18.6%）**；产物 == master 产物（`4c089101…`） | 内联保留 |

两条 P0 同源：自递归内联在 `_lower_block` 期间把自递归 CALL 展开，毁掉了
`_ret_diag` → `_tail_plan`（RET0 候选豁免）与 `_tail_self`（尾部自递归 → 循环）
依赖的 IR 形状。修复原则 = **这两类形状根本不进自递归内联**，其余（两处以上
自调用的 fib / ackermann 等）照旧展开。

## 1. 症状 1（RET0 隐式零返回）——已由 Lead 修复，独立复核

`tests/s_tail_ret0.qma` 的 `tail_implicit_zero`：

```
fn tail_implicit_zero(n: int) -> int {
    if n > 0 { return 3 + tail_implicit_zero(n - 1) }
}
```

- base `94e85119`：rc=0；合并态 `845100c`/`1c2dfc36`：rc=2（`line 7: 返回类型不匹配…函数结尾缺少 return`）；
  逐编译器二分：recinline 分支 `dc5ad52b` 复现；leav2 `e16c7005`、coalesce `70db4d86` 不触发。
- 根因：`_lower_fn` 先 `_lower_block`（内联展开）后 `_ret_diag`→`_tail_plan`；IR 里自递归 CALL
  被展开后 `_tail_plan` 返回 0 → 本应豁免的隐式零返回被误报。
- 修法（Lead，`b7b0a40`）：`_inline_v1_self_try` 在形状闸后加
  `if _ret_terminates(fc, f0.body) == 0 { return 0 }`（`qlmc.qma:11547`）。
- 复核：`b7b0a40`/`6e67415d` 上 rc=0、输出 `tail-ret0-ok`；产物 6283 B `db707fb4…`，
  与 `--no-rec-inline` 逐字节相同；`tests/test_qlmc_tail.py` 的 candidate s_tail_ret0 PASS。

## 2. 症状 2（尾部自递归循环改写被破坏）——本分支修复

### 2.1 复现（`4ff2549` / `0b6faacb`）

deep 夹具 = `tests/test_qlmc_tail.py` 的 `DEEP_SOURCE`（`rec_sum`：`return n + rec_sum(n-1)`，
`tail_direct`：`return tail_direct(n-1)`，均 1e6 深）：

| 编译器 | 编译 | 运行 |
|---|---|---|
| base `94e85119` | rc=0 | rc=0，`tail-deep-ok` |
| master `4ff2549`/`0b6faacb` | rc=0 | **SIGSEGV rc=139** |
| master `--no-rec-inline` | rc=0 | rc=0，`tail-deep-ok` |
| `recfix` `23109fc`/`3d4f1fba` | rc=0 | rc=0，`tail-deep-ok` |

同源的性能症状：`b58_rec_sum`（`return n + rec_sum(n-1)`）base 0.901 ms → master 5.947 ms →
`recfix` 0.881 ms（产物 `cc57c649…` == `recfix --no-rec-inline`）。

### 2.2 根因

`rec_sum` 末句是 return ⇒ `_ret_terminates == 1`，Lead 的 RET0 guard 放行；但它是
`_tail_body` 形状 + **唯一**自调用，本应由 `_tail_plan`/`_tail_self` 改写成循环
（04-compiler.md §6.6）。内联先展开后，IR 变成内层 ADD → 多层累加，`_tail_return`/`_tail_plan`
认不出 → 循环改写失效 → 真递归，1e6 深爆栈；浅层则表现为 b58 的 6.4×。

### 2.3 修法（`bootstrap/qlmc/qlmc.qma`，`recfix` `23109fc`）

- 新增 `_il_self_calls(fc, fi)`（L11279）：复用 `_il_block_walk(..., IL_M_CALLS, ...)`，
  数函数体里**直接自调用**的次数；不可遍历返回 -1。
- `_inline_v1_self_try`（L11529）保留 Lead 的 RET0 guard（L11547），在其后追加：

```
let selfc = _il_self_calls(fc, fi)
if selfc < 0 { return 0 }
if _tail_body(fc, f0.body) != 0 && selfc == 1 { return 0 }
```

- 效果：`_tail_body` + 单自调用 = 尾部自递归/RET0 候选 → 不内联（保留循环改写与
  `_tail_plan` 形状）；fib / ackermann 是两处自调用 → 继续单层内联，b3/b77 收益保留。
- 失败方向：`_il_self_calls < 0` / 任何不确定 → 不内联，回到旧路径（产物与旧路径一致）。
- 与 helper-27 的 `_tail_cand` 对照：本判据是保守超集（可能挡掉「单自调用但不在尾位」的函数，
  仅损失一点点内联机会）；helper-27 的 `_tail_cand` 更精确，可作为后续收紧项，两条 guard
  的语义与回归段不变。

## 3. 回归锁

- `tests/qlmc_test.py` 新增 qlmc-only 专段（L3471 起，随核心 `qlmc_test` 每轮跑）；
  `tests/test_qlmc_tail.py` 保持独立入口：
  1) `tests/s_tail_ret0.qma`：默认编译 rc=0、产物可跑且 stdout = `tail-ret0-ok\n`、
     默认产物 == `--no-rec-inline` 产物（逐字节）；
  2) deep 1e6（`rec_sum` + `tail_direct` 临时夹具）：同样三条判据，stdout = `tail-deep-ok\n`。
- 为什么不用 CASES：stage-0 按设计拒绝这些形状（v5.27），CASES 的 2 元组与 3 元组档都要求
  stage-0 编译成功；故按仓库惯例用 qlmc-only 专段（原 `s_tail_ret0` 由 `test_qlmc_tail.py`
  覆盖、但该脚本此前不在 gate 内 —— 现由 `qlmc_test` 专段真正卡住回归）。
- `tests/qlmc_test.py:749` 的历史注释已更新指向新专段。

## 4. 判据证据（分支 `recfix` `23109fc`，编译器 `3d4f1fba`）

### 4.1 自举不动点（冷编）

```
master 4ff2549 (0b6faacb) 编修复源码 → q1 = 3d4f1fba
q1 编修复源码 → q2 = 3d4f1fba
q2 编修复源码 → q3 = 3d4f1fba
q1 == q2 == q3 == 3d4f1fba  （1777664 B）
```

### 4.2 `tests/test_qlmc_tail.py --compiler 3d4f1fba`

全部 PASS：candidate s_tail_self / candidate s_tail_ret0 / stage0 s_tail_self /
candidate million-deep / b58 rec_sum IR（no self CALL; backedges [(16, 2)]）/
all tail regression checks；stage0 RET0 按设计 SKIP。

### 4.3 性能（`taskset -c 7`，进程内 `now_ns`，两趟 × 7 次取 min，交替；loadavg ≈ 2）

| 基准 | base `94e85119` | `recfix` `3d4f1fba` | master `0b6faacb` | 结论 |
|---|---:|---:|---:|---|
| `b3_recursion` | 8.214 ms | **6.282 ms（+23.5%）** | 6.313 ms（+23.1%） | ≥15% 达成；产物与 master 同（`1d39b2f0…`） |
| `b77_rec_fib` | 0.706 ms | **0.575 ms（+18.6%）** | 0.548 ms（+22.4%） | ≥15% 达成；产物与 master 同（`4c089101…`） |
| `b58_rec_sum` | 0.901 ms | **0.881 ms（+2.3%）** | 5.947 ms（−560%） | 循环改写恢复；产物 == `--no-rec-inline`（`cc57c649…`） |

（b77 为 0.5 ms 量级，读数噪声 ±5%；两趟分别 +17.5% / +19.1%，均 ≥15%。）

### 4.4 产物 A/B（419 夹具：`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`）

| 对照 | 目标 | 相同 | 两侧同拒 | 变化 | 单侧失败 |
|---|---|---:|---:|---:|---:|
| master `0b6faacb` vs `recfix` | pe | 346 | 65 | 8 | 0 |
| master vs `recfix` | elf | 330 | 81 | 8 | 0 |
| master vs `recfix` | arm64 | 252 | 167 | **0** | 0 |
| base `94e85119` vs `recfix` | elf | 78 | 81 | 260 | 0 |
| base vs `recfix` | arm64 | 252 | 167 | **0** | 0 |

- 「非匹配 ≥300 同」：对 master 相同 346（PE）/ 330（ELF），变化仅 8 个尾部自递归夹具
  （`call_codegen2 / inline_small / rec_inline / s_tail_self / selfhost/s16_stackargs /
  selfhost/s1_basics / selfhost/s95_deep_recursion / t153_interp_fn`）——全部是「单自调用
  尾部形状」，逐个实跑 master vs fix 的 ELF 产物：**stdout+rc 逐字节相同**。
- `--no-rec-inline` 关闭路径：s_tail_ret0 / deep 的默认产物 == `--no-rec-inline` 产物；
  b3/b77 的默认产物 != `--no-rec-inline`（内联仍在）。b58/reclare 的循环改写产物与
  `--no-rec-inline` 相同。
- A64：419 夹具 × arm64，fix vs master 与 fix vs base 均 **changed = 0**（252 same / 167 两侧同拒）。

### 4.5 门禁

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc 3d4f1fba` | 见 §4.6 |
| `check_bad.py` | PASS：107 负向用例全部按预期拒绝（41 条两侧正文逐字相同） |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS（104 ≤ 108，无新增） |
| `check_docs.py` | PASS |
| `backlog_gen.py --check` / `backlog_status.py` | PASS（`docs/BACKLOG.md` 由 `--write` 重生成：qlmc.qma 行号位移） |
| `check_frame_slots.py` | PASS（`_emit_ir` 269 槽，余 147） |
| `gate_all.py --only aux` | **10 PASS / 0 FAIL / 0 SKIP**（`/tmp/recfix/gateaux2`，编译器 `3d4f1fba`） |

### 4.6 `qlmc_test` 全量

见提交后的更新（本条在报告提交时点以实测为准；命令：`python3 tests/qlmc_test.py --qlmc /tmp/recfix/q/q2.exe`）。

## 5. 未做 / 边界

- **`docs/06-status.md` GENERATED 区块**：`recfix` 合入 master 后 `qlmc.qma` 行数变化，
  需按既有合并流程 `gen_status_doc.py --run --tier fast` 重采集（本分支未改 06-status；
  `check_status_doc` 结构档在分支上通过）。
- 第二条 guard 是保守近似；更精确的 `_tail_cand`（helper-27）可作为后续收紧，不改变
  两条 guard 的职责划分（RET0 落出末尾 vs 尾部自递归循环）。
- `b3/b77` 计时为共享机单核交替；只作"收益保留（≥15%）"复核，不作为新基准。
- 未改 VERSION；未触碰其它分支/worktree。
