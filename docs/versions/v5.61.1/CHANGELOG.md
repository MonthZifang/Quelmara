# v5.61.1 — stage-0 循环展开行程数静默错值（差分模糊挖出）

- 日期：2026-12-16
- 基线：v5.61.0

## 一、修复：`opt_loop_unroll` 对 `while i <= hi`（jcc 条件 `g`）行程少算 1

- 来源：新增的优化器差分模糊工具（`tools/dev/opt_diff_fuzz.py`）首跑就命中，
  stage-0 当 oracle、qlmc 当被测，stdout+rc 逐字节差分。
- 最小复现：`while i <= 9 { s = s + i / 9; i = i + 1 }`：
  修前 stage-0 打 **4**（正解与 qlmc 都是 **1**）。
- 根因：`opt_loop_unroll` 的行程数对 `<=`（jcc `g`）按 `hi-lo` 算（少 1），
  4x 展开又无尾守卫 → 每次回边最多多跑 3 轮。
- 修法：`ge` 保持 `hi-lo`、`g` 用 `hi-lo+1`，其它退出条件不展开（失败方向安全，
  无 per-bench 特判）。只动 `tools/stage0/qlm_opt.py`；qlmc 编译器零改动
  （`build/qlmc.exe` 仍 `0a3e920a`，冷编 s2==s3 不变）。
- 回归锁：新增 `tests/stage0_unroll_trip.qma`（多种上界/步长/嵌套/空行程，
  旧 stage-0 真红、新 stage-0 与 qlmc 逐字节同）并登记 CASES。

## 二、新增：优化器差分模糊 v1（常备工具）

`tools/dev/opt_diff_fuzz.py`（968 行）：
- 13 个优化器形状模板随机拼装**合法且确定**的程序（LICM/CSE/unroll/autovec v1·v3/
  store-select/inline v1/rec-inline/copy-coalescing/常量除数/if-conversion/
  块作用域/嵌套同名/print-in-loop 采样）；
- stage-0 = 语义 oracle，qlmc = 被测；判据三分类 semantic(红)/capability/timeout，
  另加 both_reject/harness_error；分叉落 `build/optfuzz/fail/` 并 ddmin 最小化；
- `--selfcheck`/`--emit` 跨进程确定性、`--coverage` 覆盖证明、`--n`/`--jobs` 可调；
- 实跑（编译器 `0a3e920a`）：ELF 600 例 seed=0 + PE 100 + A64 100 + print-in-loop 200
  = **1000 例 0 semantic 分叉**；修前编译器回放：task-101 家族 13/20 semantic、
  scope 遮蔽 20/20 semantic（工具非假绿）。

## 三、边界

- fuzz 只覆盖上述形状模板；f64、聚合、IO、线程不在生成器内。
- 修后 stage-0 冷编 s1 不变（`f960bba4`），s2==s3==`0a3e920a`。
