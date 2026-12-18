# v5.65.0 CHANGELOG —— fib 形自递归累加器循环化（binrec）+ 编译器输入健壮性第二轮

> 日期：2026-12-18（UTC）　基线：v5.64.1 → 本版 `VERSION` = **5.65.0**
> 发布开关位新增：30=`--no-binrec`（x86-64；A64 零改动）。

## 一、版本定位

v5.65.0 交付两条线：**递归热路径**（task-16：fib 形二叉自递归 → 累加器循环，
`--no-binrec` 门控）与**编译器输入健壮性第二轮**（task-14：嵌套深度上限、
整型字面量越界、非法 UTF-8、堆耗尽三端统一、`--out` 目录诊断）。
合入顺序：`e86ef36c`（binrec merge，v5.64.1 之后）→ task-14 rebase 后合并。

## 二、fib 形自递归累加器循环化（task-16，`--no-binrec` = bit 30）

- 形状（窄口径、纯 AST 判据，失败零发射）：`if n<K { return n }`（`<`/`<=`）
  + `return f(n-c) + f(n-c-1)`，单 int 形参/返回 → `acc=0; while !base
  { acc+=f(n-c); n-=c+1 }; return acc+n`；循环体调用仍走既有 `_lower_expr`。
- 实测（四趟 ABBA，min-of-5）：**b3 `5.335 → 4.771 ms（−10.6%）`**，指令
  35.39M→31.47M（−11.1%）；**b77 `0.475 → 0.455 ms（−4.2%）`**，指令
  3.26M→2.90M（−11.2%）；源码级调用 2,692,537→1,346,269（恰一半）。
- **未达 ≥20% 目标**：调用减半但每次调用体量摊薄、循环控制占回收益；gcc 的
  23.28M 来自多级内联 + 纯调用 CSE。已按"如实交付"处理，B 线（窄 CSE）另立。
- 产物同一性：`--no-binrec` 76 项 × {ELF,PE} **152/152 逐字节同基线**；
  默认开 76 项只有 b3/b77 的 4 份变化（148/148 其余同基线）；327 份夹具
  `--no-binrec` 下 0 差异（默认 7 份变化，stdout/rc 全同）。
- 自举：q1==q2==q3=`66489c9f`（分支）；冷编链 s2==s3==q1。
- 夹具：`tests/binrec_pos.qma`（7 命中）/`binrec_neg.qma`（15 类反例）+
  `binrec_ab_test.py`（接 `run_win_tests.case_binrec_ab`）。
- 报告：`docs/reports/BINREC-REPORT.md`。

## 三、编译器输入健壮性第二轮（task-14）

- **嵌套过深**：qlmc 静默 rc=1 / stage-0 RecursionError → 两侧同一条
  「嵌套层次过深（括号/前缀运算符，上限 512 层）」。
- **超 64 位整型字面量**：静默回绕（10^38 → 687399551400673279）→ 拒绝
  「整数常量超出 64 位范围（最大 18446744073709551615）」，uint64 边界内仍
  按 int64 重解释。
- **非法 UTF-8 源码**：qlmc 收 / stage-0 拒 → qlmc 补严格 UTF-8 校验，
  正文与 stage-0 逐字相同（含行列号与字节说明）。
- **堆耗尽三端统一**：PE 页故障 / ELF 静默 exit 3 / A64 静默 exit 3 →
  三端统一「一条消息 + exit 1」，**ELF 与 A64 的 stderr 逐字节相同**。
- **`--out` 指向目录**：stage-0 traceback → 一条诊断 + rc=1。
- 新增 27 条健壮性用例（9 个文件 + 16 条运行期生成断言），登记
  `CASES`/`NEGATIVE_BOTH_SIDES` 与 check_bad 扫描。
- 报告：`docs/reports/DEFECT-R2-VULN.md`。

## 四、门禁与三端

### 4.1 门禁（发布树 `f4d1ecfe`，编译器 `61fc589b`）

`gate_all --compiler build/qlmc.exe` → **24/24 PASS / 0 FAIL / 0 SKIP**
（exit 0，`/tmp/gate_v650b`，head `f4d1ecfe`，dirty 0，1864 s）：qlmc_test 全量、
elf_diff、gfx、bootstrap 不动点、autovec/autovec_dot、ucore 全 PASS。
`qlmc_test` 在 r2vuln 分支 rebase 后 881/0（task-14 实测），本树 gate 内同样通过。

### 4.2 自举

q1 = `8aa50831`（旧编译器 3c49a21c 编本版源码）→ **q2 == q3 == `61fc589b`**
（1,950,208 B）；gate bootstrap `q1==q2` PASS。

### 4.3 性能回归门禁（`perf_gate`，基线重锚到 v5.64.1 发布编译器）

基线重锚（`28aef078`）：旧基线 `20374dcc/323ea699` 是 v5.64.1 **发布前**快照，
`b23_lcs` 的 +18~22% 回归在 v5.64.1 发布时已带入，故按"对上一个发布"口径
重锚到 v5.64.1 编译器（同协议两趟×min-of-5）。
- 重锚后全表：**PASS**（OK 70 / 改善 5 / 存疑 1 / **真实回归 0** / 体积回归 0；
  噪声 p90 7.2%）。
- 改善项：b33 **−78.3%**、b22 **−35.8%**、b84 −14.2%、b52 −13.3%、b61 −16.3%
  （v5.64.1 修复在本版保持）。
- **b13/b45 真实回归已修**（`4941ba9a`）：r2vuln 把 OOM 诊断块无条件下沉到
  运行库段、位于用户函数之前（+112 B）→ 热循环落位偏移（b13 +21.7%、
  b45 +23.5%）；修法 = OOM 诊断块移到 `.text` 末尾 + 分配出口等长填充，
  用户代码零位移；复测 b13 **1.007×**、b45 **0.996×**。
- `b23_lcs`：v5.64.1 既存回归（+18~22%），**转 v5.65.1 必修**（已立 task-21）。

### 4.4 三端

- **A64 12 级：12 PASS / 0 FAIL / 0 SKIP**（`/tmp/relgate/a64_gates.log`；
  修掉 r2vuln 夹具把 `mem_copy` 实现细节当契约造成的 a64_exec 唯一 DIFF：
  293 SAME / 0 DIFF / 86 SKIP，overall 138.45 s）。
- `mem_copy` 语义勘误：`docs/02-language.md:947` 契约为准（mem_copy 仅非重叠；
  dst>src 重叠用 mem_move），夹具重写 + `DEFECT-R2-VULN.md` errata。
- OOM 三端诊断：PE / ELF / A64 均 rc=1，stderr 载荷 46 B 逐字节相同。
- elf_diff（gate 内）PASS；`run_win_tests` 与 `a64_exec_sweep`：见 §4.5。


## 五、已知问题

1. binrec 只接 x86-64；A64 产物与基线逐字节相同（文档化边界）。
2. binrec 未达 ≥20% 目标；B 线（窄 CSE/记忆化）待后续。
3. `b68_bit_matrix` 1.43–1.52×（push 快路径让位）、`b23_lcs` 布局敏感仍未解。
4. `07-gaps` 的 D06/D08/§4.8/§4.11/§7.74 等残余由后续缺陷线继续。
