# v5.61 交付总览 —— 三端收口与静默错值清剿

> 日期：2026-12-16　基线：v5.60.1 → 本版 `VERSION` = **5.61.1**

## 这一版做了什么

主线不是新优化，而是**把三端与优化器里的静默错值成批清掉**，并把三端测试补齐。
每一条修复都带三端差分夹具 + 旧编译器对照（旧编译器在夹具上真红、新编译器转绿）。

### P0 静默错值（全部修完）

| 缺陷 | 症状 | 修法 |
|---|---|---|
| qlmc 无块作用域（M12） | 块内 `let` 遮蔽后读错外层；循环变量泄漏；`let x=x+1` 自引用 | lowering 接入 `_scope_pop`；`S_LET` 先降初值后登记；stage-0 同步块作用域 |
| LICM 外提值跨 `print` 未溢出 | `print(t); s+=t` 循环第二轮起读垃圾（`22 1 1 24`） | cp[]/LICM/load-hoist 三处清单补 `OP_PRINT`/`OP_SYSCALL` |
| `OP_ZERO` 不在跨调用屏障 | CSE 跨聚合零初始化复用临时值（大整数） | 三处清单补 `OP_ZERO` |
| `OP_PRINT` 不在 CSE 屏障 | `print(a+b); return a+b` 错值 | `_opt_cse` 把 PRINT/SYSCALL 当屏障 |
| 聚合字面量缺省字段未初始化 | PE 读栈垃圾、结构比较假阴性 | 缺失字段显式 `STORE 0`；enum 载荷清零 |
| A64 内部系统调用号未分叉 | sleep→unlinkat、wall→mlock、文件 I/O 全坏、网络静默 exit(2) | 网络族编译期拒绝；时间/文件 I/O 按 AArch64 号分叉 |
| `eprint(int/bool/f64)` | 三端全部段错误/页错误 | 按运行期类型渲染后再走 `RT_EPRINT` |

### 性能回归修复

- **b66_integrate +10.5%**（leav2 常量左置）：MUL 交换收窄到 0/-1/2 的幂。
- **b9_json +8.4%**（循环对齐敏感性）：max-skip 超限时退到 8 字节边界。
- **ELF `.bss+8` 自旋锁跨 64B 行**（历史缺陷）：split-lock 让 b5 慢 55×，
  按 `(bss+8)%64` 补 8 字节对齐，b5 恢复。
- **A64 `.bss` 非 8 对齐**：static_word+原子（ldaxr/stlxr）在 qemu 上 SIGBUS，
  按需补 pad（只影响需要原子且无 alloc 的程序）。

### 测试与门禁基建

- `gate_all` 从 18 项扩到 **24 项**（新增 feat 层 6 项：irdump/bench_gate/tail/
  auto_vec/auto_vec_dot/ucore）；CI 增 `featgates` job。
- `run_a64_gates.sh` 增 `a64_exec`（第 9 级，A64 执行级差分，qemu 逐字节）与
  `a64_bss_align`（第 10 级，A64 `.bss` 原子对齐判据）。
- `tests/run_win_tests.py` 在 Linux+wine 真跑 PE 用例（332 通过 / 0 失败 / 20 跳过）。
- `tests/emitdiff.py` 并发非重入修复（pid+随机目录，3 份并发全过）。
- `tests/t197_qlmc_thread.qma` 竞态修复（elf_diff 唯一偶发红清零）。
- stage-0 聚合 `==`/`!=` 改结构比较（07-gaps §7.6 收口）。

## 性能（合入态，同机 ELF；详见 docs/versions/v5.61.0/CHANGELOG.md 与 docs/reports/PERF-HEAD-AEF4BCB6.md）

b81 −30~32%、b77 −23%、b3 −22%、b18 −15%、b72 −14%、b23 −12%、b28 −8~11%；
b66/b9/b5 回归全部收口；全量对照中位 1.07×、几何 1.08×；>2× 仅 b3 2.4×、
b77 2.3×、b23 2.0×。

合入态性能门禁（`docs/reports/PERF-HEAD-AEF4BCB6.md`）：HEAD（0a3e920a）相对审计代码生成
状态（75c59640）**三臂隔离中位 −0.8%（HEAD 更快）**；`b9_json` **−10.6%**；
printclob 阶段中位 0 影响；**无确认 >3% 退化**（3 个候选经 9 轮复测 + perf stat
instructions 持平）。76 项 bench 产物按阶段归因为 b9align 39/76、scope 2/76、
printclob 76/76、a64bss+eprint 0/76——**产物不能跨阶段继承，性能结论以该报告的
三臂隔离为准**。

## 门禁

`gate_all` 24 项（8 main + 10 aux + 6 feat）、`run_a64_gates` 10 级、A64 执行级
扫描（`a64_exec_sweep`，DIFF=0）、Linux+wine 的 PE 套件、自举不动点
（s2==s3）、`check_docs/check_cases/check_bad/check_frame_slots` 全绿；
精确计数只写在 `docs/06-status.md` 与 `docs/versions/v5.61.0/CHANGELOG.md`
（数字单一来源）。

## 未完成（v5.62 候选）

- b3/b77 仍 2.4×：需二层递归内联（L 级，形状闸与 recfix 同源）。
- b23 2.0×（store 端口受限）；b13 1.4×；b28 1.29×（循环级基址强度削减）。
- A64 网络族（A64-3：socket 198/…/ppoll 73、epoll_wait→epoll_pwait）仍是显式拒绝。
- 优化器差分模糊（task-107）作为常备工具继续猎捕残余静默错值。
- 自动向量化仍只覆盖整数归约/点积/vec[int]；A64/NEON、f64、AVX2 未做。

详见 `docs/versions/v5.61.0/CHANGELOG.md`、`FINAL-GATE.md` 附录 F、
`docs/reports/PERF-HEAD-AUDIT.md`、`docs/reports/B9-ALIGN-REPORT.md`、`docs/reports/THREE-END-GATE.md` 等。

## v5.61.1 补丁（stage-0 循环展开行程数）

差分模糊工具（`tools/dev/opt_diff_fuzz.py`，本版同时加入）首跑即发现 stage-0
`opt_loop_unroll` 对 `while i <= hi` 少算 1 轮行程且无尾守卫 → 静默错值
（`while i<=9 { s+=i/9 }` 旧 stage-0 打 4，正解 1）。修法：`g` 条件用
`hi-lo+1`、其它退出条件不展开；qlmc 编译器零改动（`0a3e920a` 不变）。
回归夹具 `tests/stage0_unroll_trip.qma` 已登记 CASES。详见
`docs/versions/v5.61.1/CHANGELOG.md` 与 `docs/reports/OPT-DIFF-FUZZ-REPORT.md`（1000 例
0 semantic 分叉，修前编译器回放可复现旧红）。
