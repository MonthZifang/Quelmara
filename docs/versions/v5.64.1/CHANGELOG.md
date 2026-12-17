# v5.64.1 CHANGELOG —— b33/b22 回归修复 + 自动向量化第三轮 + 性能回归门禁常备化

> 日期：2026-12-17（UTC）　基线：v5.64.0 → 本版 `VERSION` = **5.64.1**
> 发布开关位（`SW_TARGET`）：19=`--no-induct`、20=`--no-lea`、21=`--no-inplace`、
> 22=`--no-avxf`、23=`--no-unroll`、24=`--no-licm`、25=`--no-scalar2`、
> 26=`--no-avxm`、27=`--no-avxv`、28=`--no-avx2`、29=`--avx2-dp`。

## 一、版本定位

v5.64.1 修掉 v5.64.0 之后暴露/遗留的三个问题（b33 内联回归、b22 因 push 快路径
引入的回归、s103 切片 f64 比较潜伏缺陷），交付自动向量化第三轮（AVXM 宽度/步长、
AVXDP 点积、AVX2 加宽），并把**性能回归门禁**（task-13）常备化入库。

合入顺序：`92eb2a8b`（task-13 perf-gate）→ `323ea699`（memvec2 v5.64.1：
撤 push 快路径）→ `f26436c9`（b33 内联限流）→ `cfdaea2d`（avxm 第三轮）→
`250567f2`（BACKLOG 重生成）。

## 二、b33_startup 内联回归修复（task-15）

- 根因：v4.118 通用叶子内联没有调用点预算；v5.61 的块作用域修复后 4 个
  `init()` 调用点全部内联，4 份同构循环体把寄存器压力翻 4 倍，3 份累加器
  落帧槽（`-8/-0x20/-0x38(%rbp)`）。
- 修法：**同一调用方里，体内含 `while` 的 v4.118 候选最多内联 1 个调用点**
  （`_inline_has_loop` / `_inline_loop_cap_ok`，状态放 `C_ILLPB0` 位图，
  `_fc_reset` 逐函数清零）。`--no-inline` 下限流关闭、旧路径逐字节不变。
- 数字：进程内 T **7.96 µs → 1.887 µs（−76.3%）**；产物 6867 B → 6695 B；
  76 项全表 **75/76 产物逐字节相同**（唯 b33 变化），无 >2% 真实回归。
- 夹具：`tests/inline_multisite.qma`（正控）+ `inline_multisite2.qma`（负控）
  + `INLINE-CAP` 产物级判据；`--no-inline` 逐字节 ELF 440 夹具 0 差异、
  PE 440 夹具 0 差异。
- 自举：冷编 stage-0 → q1 `7128aa8d` → **q2==q3=`c836180d`**；master-seed
  q1 `879c75e7` → q2==q3 `c836180d`。
- 报告：`docs/reports/B33-INLINE-REPORT.md`。

## 三、b22_knapsack 回归修复（撤回 push 快路径）

- 现象：v5.64.0 之后 `b22_knapsack` Q 0.79 → 1.24 ms（+56%）。
- 逐 hunk 二分：`_nn_*` 与 `_gen_mem*` 无回归；**push tail-duplication 两个
  hunk 复现**。反汇编：同函数内寄存器压力上升，把 DP 内层循环的 `w`/`cand`
  挤到帧槽，内层 11 条 → 14 条。
- 修法：**push 快路径整段回退**（`928495d6`，push 回到 v3.92 形态）。
  ① 公共尾方案实测让 b68 反慢 12%（帧槽），不采用。
- 结果：b22 回到 **0.78 ms（−39% vs v5.64.0）**；b79 −23% 保留；b68 的
  v5.64.0 收益让位（回到 1.43–1.52×）；**b23 更正**：v5.64.0 的 −16% 是
  `--loop-align 16` 下的落位双峰巧合（5.9 vs 7.1 ms，两条内层指令逐条相同），
  不是归纳变量改动的功劳（MEMVEC2-REPORT §9.4）。
- 保留：memmove(dst<src) 前向尾调用、b23 归纳多写放宽、b79 break 体外移、
  **s103 切片 f64 比较修复**（`_ty_maybe_f64` 认 E_INDEX(slice)，
  `cmp` → `ucomisd`，负/NaN 边界夹具 `tests/slice_f64_cmp.qma`）。

## 四、自动向量化第三轮（task-9）

- **AVXM 宽度/步长扩展**：8 位元素连续拷贝 8MB×10 趟 53.9 → 14.4 ms
  （**3.75×**）；stride=2/4 的 L1 驻留 +19%，跨度 ≥1MB 交回标量（运行期闸）。
- **`OP_AVXDP`（vec[int] 点积）**：47.9 → 22.8 ms（**2.10×**，SSE2 3×pmuludq
  逐位 mod 2^64）；AVX2 分支本机慢 ~6% → `--avx2-dp` 默认关。
- **AVXW 的 AVX2 加宽**：b52 **−12.4%**、b48 **−8.5%**、b61 **−8.2%**
  （交替 min-of-31）；新增"小块闸"（<131072 元素走 SSE2），修掉 CPUID 探测
  4µs 把小块热循环拖慢 16× 的问题。
- 产物同一性：76 项 **72/76 与基线逐字节相同**（仅 4 项 AVXW 命中）；
  `--no-avx2` 时 76/76 同基线；`--no-avxm` 只额外动 b23_lcs。
- f64 归约/点积**显式拒绝**（加法不满足结合律，违反逐位等价判据）。
- 夹具：`auto_vec_ext{,_neg,_a64}.qma` + 26 项驱动；fuzz 300 例 semantic=0。
  自举 q1==q2==q3 = `0625542f`（分支侧）。
- 报告：`docs/reports/AUTOVEC7-REPORT.md`。

## 五、性能回归门禁常备化（task-13，随本版出库）

- `bench/perf_vs_c_baseline.json`（76 项冻结基线，实跑生成，`integrity.sha256`
  覆盖除自身外全部字段）；
- `tools/dev/perf_gate.py`（默认 / `--update` / `--summary` / `--reuse` /
  `--self-test`；阈值与 task-4 对齐：<10% 噪声、10–20% 复测、≥20% 真回归；
  µs 级项 FAIL 门限 50%；缺项/编译失败/校验和/基线篡改 fail-fast；
  环境不兼容/漂移超闸 → SKIP 不假绿）；
- `tools/dev/gate_all.py` 新增 opt-in `perf` 层（`--perf`，第 25 项）；
- 报告：`docs/reports/PERF-GATE.md`。基线在本合并树上、以 v5.64.1 编译器重冻。

## 六、门禁与三端

### 6.1 门禁（代码头 `250567f2`，编译器 md5 `c865425d`）

`gate_all --compiler build/qlmc.exe` → **24/24 PASS / 0 FAIL / 0 SKIP**（exit 0；
`/tmp/gate_v641b`，head `250567f2`，总 4191 s；`dirty=2` 仅 `RELEASE.md` 与
`CHANGELOG.md` 两个发布文档在写，代码/编译器为干净状态）。关键项：qlmc_test
全量 0 失败、elf_diff PASS=333 SKIP=4、gfx 25/1/0、bootstrap q1==q2 PASS、
autovec_dot PASS、autovec/ucore PASS。
说明：首轮 `/tmp/gate_v641` 唯一红为 `autovec_dot` 的负载敏感守卫（纯 SIMD
1.12× < 1.2×）；单独复跑 4/4 PASS（比值 2.61×）后复跑全套 24/24。

### 6.2 自举

`q1`（master 旧编译器 20374dcc 编本版源码）= `6c5732bd` → **q2==q3==`c865425d`**；
gate bootstrap `q1==q2` PASS（`/tmp/gate_v641b/logs/bootstrap.log`）。

### 6.3 9 项定向 A/B（vs v5.64.0 编译器 `c0a5e94a`，min-of-15）

b33 **0.238**、b79 **0.774**、b22 0.965、b23 1.005、b47 1.000、b68 1.025、
b48 0.984、b52 0.925、b61 0.928；几何 **0.813**；**无 >5% 回退**。

### 6.4 三端

- A64 12 级：**12 PASS / 0 FAIL**（`/tmp/a64_v641.log`，含 gfx 三端矩阵）。
- A64 执行级全量：462 例，**SAME 283 / ENV_DIFF 2 / A64_REJECT 91 /
  SKIP_BOTH 81 / SKIP_TIMEOUT 5，DIFF=0 / TIMEOUT=0 / EXEC_ERR=0**
  （`/tmp/sweep_v641.log`，退出码 0）。
- elf_diff：333 PASS / 4 SKIP / 0 FAIL（gate 内）。


## 七、已知问题

1. `b68_bit_matrix` 1.43–1.52×（push 快路径让位；需要不增 vreg 的实现）。
2. `b23_lcs` 布局敏感（`--loop-align` 双峰）；不作为优化记账。
3. `b33` 之外的 17 项 +3–9.5% 小位移仍待 task-15 后续复查（v5.64.0 遗留）。
4. P-D `i*C` 归纳强度削减、A64 侧 AVXM/AVXDP 新形状、16/32 位元素拷贝内建
   仍待（task-14/后续）。
5. `07-gaps` 仍有 D06/D08/§4.8/§4.11/§7.74 等未清项（task-14 在办）。
