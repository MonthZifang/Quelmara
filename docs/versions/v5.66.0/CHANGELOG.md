# v5.66.0 CHANGELOG —— 类型别名补齐 + 性能门禁口径重锚（78 项）+ 测试链假红修复

> 日期：2026-12-18（UTC）　基线：v5.65.3 → 本版 `VERSION` = **5.66.0**

## 一、版本定位

v5.66.0 收口三类"基础可信度"问题：**类型关键字自举一致性**（i64/byte/`-> void`
与 stage-0 对齐，u64/f32 给明确诊断）、**性能回归门禁口径**（b3/b77 标
algorithmic 出 Q/C 判定、补两个非 fib 递归基准、冻结基线重锚 78 项）、
**测试链假红**（冷编 748.6 s > sp_run 默认 600 s，[9b] 误报）。

## 二、类型别名补齐（typealias）

- `i64` → `int`（stage-0 的 CTYPE 就是 int64_t）、`byte` → `int`（关键：参考
  实现里 byte **不是 u8**，`let b: byte = 300` / `vec[byte].push(300)` /
  `255+1` 三端均为 300/400/256 无截断）、返回位 `-> void` → `void`（只在返回
  位放开，`let x: void` 仍拒绝）。
- `u64` / `f32` 是真语义缺口（无符号 64 位比较/div/mod/右移、真 32 位浮点）→
  **不别名**，改给明确诊断并登记 `07-gaps §7.74`。
- 夹具 `tests/pit3_type_alias.qma`（71 B stdout）五路逐字节相同：stage-0 PE /
  stage-0 native ELF / qlmc PE / qlmc ELF / qlmc A64(qemu)；修前 rc=2「未知类型 i64」。
- 产物零变化：76/76 bench ELF + 76/76 bench PE 与基线逐字节相同。
- 自举：q1==q2==q3=`6ede1055`（1,966,592 B）。
- 报告：`docs/reports/TYPE-ALIAS-REPORT.md`。

## 三、性能回归门禁口径重锚（78 项）

- **algorithmic 口径**：`bench/speed/run.py::ALGORITHMIC={b3_recursion,b77_rec_fib}`
  为唯一来源；`perf_vs_c.py` 把两项排除出比值/中位/几何/Top-15/向量化探测，
  报告单列"algorithmic 不参与比值"表与理由；`perf_gate.py` 判据把两项排除出
  Δratio/复测/噪声/体积判定（校验和/编译/缺项/退出码仍是硬失败）。
- **两个非 fib 递归基准**：
  - `b88_tree_recwalk`：二叉树后序递归 120 万节点 ×10 轮（子调用+访存），
    C 44.962 ms / Q 129.173 ms，校验和 `60000010`，漂移 5.02%。
  - `b89_grid_recursion`：二维递归 `paths(12,12)`（约 270 万调用），
    C 3.516 ms / Q 10.838 ms，校验和 `2704156`，漂移 5.43%。
- **冻结基线重锚**：以 v5.65.3 发布编译器 `ddf3c9b0` 重冻 **78 项**
  （gcc 15.2.0、两趟 378.7/377.2 s、漂移中位 2.83%/p90 12.32%、
  integrity `f148364a…`、每项 5 轮原始值+校验和+provenance）；旧 76 项基线
  归档于 git `c281877b` + `/tmp/perfbase/perf_vs_c_baseline_old76_45ceb22b.json`。
- 验收：`perf_gate` **PASS**（78 项、ok 73 / improved 2 / suspect 1 / fail 0）；
  `--self-test` **26/26**；**注入 b88 劣化 → FAIL 点名 b88、退出码 1**（主跑
  +35.5%、复测合并 +40.5%），校验和不变。
- 报告：`docs/reports/PERF-BASELINE-V653.md`。

## 四、测试链假红修复（task-42）

- 现象：v5.65.3 win 全量唯一 FAIL 为 `[9b]` `sp_run: TIMEOUT after 600s`
  （stage-0 自建 stage-1）。
- 定量：**冷编 748.57 s（rc=0）**、热缓存 0.22 s（产物同 md5）；600 s < 冷编
  ⇒ 任何缓存未命中的新 worktree 必假红。
- 修法：`tests/qlmc_test.py::build_with()` 显式 `timeout=1800`（与
  `bootstrap_test --strict` 同口径），超时仍 rc=124 失败（不假绿）；判据/输出
  格式不变。冷缓存自检实测 **731.85 s / rc=0**。
- 报告：`docs/reports/QLMC-SELFBUILD-TIMEOUT-REPORT.md`。

## 五、证据与口径修正

- b86_matrix_diag「+26.9%」定档**协议噪声**：冻结基线编译器自对拍复现
  +25.8%、PE 零差异窗口仍 +10.7%、热循环 48B/9 条两代逐字节相同
  （`B86-REGRESSION-REPORT.md`）；真差距（9 条 vs C 4 条）转后续优化任务。
- v5.65.3 win 全量回填：340 通过 / 1 测试链超时假红 / 17 平台性跳过。

## 六、门禁与三端

### 6.1 门禁（发布树 `1bead42e`，编译器 `f2d0f524`）

`gate_all --compiler build/qlmc.exe` → **24/24 PASS / 0 FAIL / 0 SKIP**
（exit 0，`/tmp/gate_v660b/summary.json`，head `1bead42e`，dirty 0，65m36s）：
qlmc_test 889/0、elf_diff 351/4/0、bootstrap `q1==q2==f2d0f524`、gfx 25/0/1、
autovec/autovec_dot、ucore 全 PASS。

### 6.2 自举

q1 = `5513f415`（v5.65.3 编译器 6ede1055 编本版源码）→ **q2 == q3 == `f2d0f524`**
（1,974,784 B）；gate bootstrap `q1==q2` PASS。

### 6.3 性能回归门禁（`perf_gate`，78 项 vs 冻结基线 = v5.65.3 发布编译器）

**PASS**（exit 0，`/tmp/perf_v660/summary.json`，漂移中位 3.0%/p90 10.4%）：
**真实回归 0**、改善 4、存疑 0、体积回归 0、algorithmic 2。
- 改善：**b52 −19.5%**、**b68 −16.2%**（push 分档）、b55 −13.7%、b69 −11.0%。
- b3/b77 按 `algorithmic(binrec-dp)` 出判定（仅校验和/编译/退出码）。
- 体积 570,986 B（−0.02%），逐项超阈值 0。
- b68 合并证据：76 项产物 **74/76 逐字节同基线**（仅 b68/b73 变），
  b22 产物 md5 与基线相同（一票否决项字节级通过）。

### 6.4 三端

- **A64 12 级：12 PASS / 0 FAIL / 0 SKIP**（538.35 s，`/tmp/a64_v660.log`；
  a64_exec 296 PASS / 0 FAIL / 86 SKIP）。
- A64 执行级 sweep：**477 例无分叉**（SAME 296 / ENV_DIFF 2 / A64_REJECT 93 /
  SKIP_BOTH 81 / SKIP_TIMEOUT 5；DIFF/TIMEOUT/EXEC_ERR=0，170.8 s）。
- `run_win_tests`：v5.65.3 树同 runner 为 340/0/17（2595 s）；本版 x86 路径
  仅 push 分档命中 b68/b73 两项，PE 面由 gate 内 qlmc_test 889/0 + elf_diff
  351/4/0 + gfx 25/0/1 覆盖。



## 七、已知问题

1. b3/b77 algorithmic，Q/C 不适用；递归开销由 b88/b89 度量。
2. b68 push 快路径（不增 vreg 版）、b23 ≤1.40×、b86 真优化、嵌套 struct、
   §7.74 剩余行等 6 项仍在队列（见 board task-34..40）。
3. A64 点积 NEON 分块仍无实测结论；`07-gaps` D06/D08 等残余待缺陷线。
