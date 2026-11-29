# v4.151 — 修复 v4.132 引入的编译期越界崩溃（qlmc 覆盖率 49 → 70）

- 日期：2026-11-30
- 任务：CI 的 Windows job 自 v4.132 起一直红：`qlmc 覆盖率低于基线：
  失败原因分布：21 quelmara: vec index out of bounds (fail-fast)`，
  `覆盖率 49 低于基线 70（退化了）`。本版定位并修掉。
- 影响面：编译器（stage-1 优化 pass `_nn_loop_induct` 的一处判据顺序）

## 缺陷

`_nn_loop_induct` 里判断"循环步长是不是常量"时写成：

```quelmara
} else if w.op == OP_ADD && w.a == ivar && w.b > 0 &&
           w.b < nv && ndef.get(w.b) == 1 &&
           ir.get(_nn_safe_def(ndef, safe, w.b)).op == OP_CONST {
```

`_nn_safe_def` 在两种情况下**返回 -1**：

- `safe[v] == 0`（该 vreg 的定义落在回边区间内，被保守标记为不安全）
- `ndef[v] != 1`（不是单定义）

而它的返回值**先被当成下标传给 `ir.get()`**，再在下一行才判 `si >= 0`。
于是 `ir.get(-1)` → 编译期 `vec index out of bounds (fail-fast)`。

## 为什么现在才发现

这条路径只在"计数器循环 + 步长是个不安全/多定义的 vreg"这一形状上命中。
`std/regex.qma` 等 21 个模块有这个形状，其余基准没有 —— 所以：

- 全量 76 个 speed 基准**一直是绿的**；
- `qlmc_test`（136 条）也一直是绿的（它们的源码没这个形状）；
- 只有 `qlmc_coverage.py`（扫 `std/**` 全量）会踩到。

而 `qlmc_coverage.py` 需要 `wine` 才能在 Linux 上跑，本机长期没有 `wine`，
所以**本地从未跑到这条门禁**，只有 CI 的 Windows job 能暴露。这是"验证矩阵
少一格，那一格就烂掉"的又一例（`08-handoff.md` §4.6 记的同一类）。

## 修复

把判据拆成"先取下标并验 >=0，再解引用"：

```quelmara
} else if w.op == OP_ADD && w.a == ivar && w.b > 0 &&
           w.b < nv && ndef.get(w.b) == 1 &&
           _nn_safe_def(ndef, safe, w.b) >= 0 {
    let si = _nn_safe_def(ndef, safe, w.b)
    if si >= 0 && ir.get(si).op == OP_CONST && ir.get(si).imm > 0 {
```

**语义不变**：原来能进分支的情形（`_nn_safe_def >= 0` 且该定义是 `OP_CONST`）
与现在完全一致；只是把"不满足"的情形从"越界崩溃"变成"正常跳过该候选"。

## 验证

| 项 | 结果 |
|---|---|
| `python3 tools/dev/qlmc_coverage.py` | **70 / 70，PASS：覆盖率 70 达到基线**（修前 49） |
| `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=136 FAIL=0** |
| 直接编 `std/regex.qma` / `std/json.qma` / `std/csv.qma`（`-lib`） | 全部成功（修前 regex 报 `vec index out of bounds`） |
| 二分定位 | v4.131 OK → **v4.132 FAIL** → 之后全失败，确认是本缺陷而非后续改动 |

## 已知边界 / 遗留

- 这是**既有缺陷**（v4.132 引入），不是本次会话的改动造成；本次会话的
  v4.144/v4.145/v4.146 都是在它之上叠加的。
- 建议后续在 `qlmc_coverage.py` 之外再补一条"编译期不得 panic"的负向用例，
  让这类"某个形状触发编译器自身越界"能在不依赖 wine 的路径上被抓到。
