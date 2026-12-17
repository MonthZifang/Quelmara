# v5.64.1 — b33_startup 多调用点全内联回归修复（v4.118 循环体限流）

- 日期：2026-12-17
- 基线：v5.64.0
- 任务：`task-15`（b33 性能回归）；报告 `docs/reports/B33-INLINE-REPORT.md`

## 一、修复：`init()` 4 调用点全内联 → 3 份累加器落帧槽（b33 +348%）

- 来源：`PERF-R2-V562.md` §5 的低负载复核（v5.60.1 ~2.0 µs → v5.62 ~8.1 µs），
  v5.64.0 移交本版。
- 根因：v4.118 通用叶子内联（`_inline_candidate_gen`，允许 while 体）**没有
  调用点预算**。v5.60.1 只内联 1 处，是 v4.118 不截 `vmap` 的副作用（局部名
  泄漏 → 后续调用点撞"名字碰撞"判据）；v5.61 的 P0 块作用域修复补上
  `_scope_pop` 后副作用消失，4 个调用点全部内联。4 份同构循环体把调用方
  寄存器压力翻 4 倍，3 份累加器落帧槽（`-8/-0x20/-0x38(%rbp)`），内层循环
  由 4 条寄存器指令退化成 load-add-store 依赖链。
- 修法：**同一调用方里，体内含 `while` 的 v4.118 候选最多内联 1 个调用点**，
  其余保持 `OP_CALL`。判据在 AST 层可证（`_inline_has_loop` /
  `_inline_loop_cap_ok`），状态放 `cells` 高位空区（`C_ILLPB0`，20 格位图），
  `_fc_reset` 逐函数清零（`-j` 无关，`-j1` 与 `-j4` 产物逐字节相同）。
  非循环叶子 / v4.117 / v1 / 自递归内联**一律不变**。
- `--no-inline`：整条限流**关闭**（旧路径逐字节不变）。语义仍是
  "关掉新内联后产物回到旧路径"，不新增任何 `--no-*` 开关、不占 `SW_TARGET` 位。
- 夹具：`tests/inline_multisite.qma`（b33 形状 4 调用点正控）、
  `tests/inline_multisite2.qma`（非循环多点内联负控），登记 `CASES`；另加
  `INLINE-CAP` 产物级判据（正控"默认 != --no-inline"，负控"默认 == --no-inline"）。

## 二、数字（两趟交替 A/B，基线 = master 编译器 `20374dcc`）

- `b33_startup`：7.96 µs → **1.89 µs**（min-of-15 进程内口径；交替 A/B 见报告 §4.1），
  产物 6867 B → 6695 B（`cmp $0x3e8` 5 份 → 2 份）。
- 76 项基准产物：**75/76 逐字节相同**，唯 `b33_startup` 变化 → 其余 75 项
  代码生成未变。
- 全表 A/B：见 `B33-INLINE-REPORT.md` §4.2（无 >2% 真实回归）。
- `--no-inline` 逐字节：ELF 440 夹具（369 两侧可编）0 差异；PE 440 夹具
  （378 两侧可编）0 差异。
- 默认产物：440 夹具 352 相同 / 17 变化（全部体积下降，17/17 四格
  stage-0 vs qlmc stdout 一致）。
- 自举：冷编 stage-0 → q1（`7128aa8d`）→ q2 == q3 == **`c836180d`**；
  以 master `20374dcc` 为 seed 时 q1=`879c75e7`、q2 == q3 == `c836180d`
  （q1 是更老 seed 编出来的，与 q2 不同是预期；判据是不动点 q2==q3）。
- 门禁：`qlmc_test` 通过 835 项 / 失败 0 项 / 跳过 0 项、`check_docs` /
  `check_cases` PASS；`gate_all` 分支首跑 23/24（唯一 FAIL = `ledger`：新增夹具后
  `docs/BACKLOG.md` 未重生成，已 `backlog_gen.py --write` 修复并提交），最终
  24/24 由发版方在合并树复跑（编译器 md5 `c836180d`）。
