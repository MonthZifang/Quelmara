# v5.60.1 — 缺陷修复与门禁补强（v5.60 发布后）

- 日期：2026-12-15
- 基线：v5.60.0

## 一、P1 静默错值：CSE 跨调用复用临时值（`OP_PRINT`/`OP_SYSCALL` 不是屏障）

- 最小复现：`fn g(n){ if n<=0 {return 0} let a=n*10; let b=g(n-1); print(a+b); return a+b }`；
  stage-0 打 `10 30 30`，v5.59/v5.60 打 `10 20 0`（PE `10 52`，无诊断）。
- 根因：`_opt_cse` 把 `print(a+b)` 与 `return a+b` 合并为同一临时值；该值跨
  `OP_PRINT` 存活，而 `_alloc` 的跨调用清单漏了 `OP_PRINT`/`OP_SYSCALL`，
  于是没溢出到帧槽，留在 R8–R11 被 `__print_i64→__i64_fmt` 改写。
- 修法（窄、失败方向安全）：`_opt_cse` 把 `OP_PRINT`/`OP_SYSCALL` 也当 CSE
  屏障（清表）。76 项 bench ELF 产物 **76/76 逐字节不变**，性能结论沿用。
- 判据：qlmc_test **756/0**、elf_diff **298/0/4**、A64 8 级 8/8、自举
  `s2==s3=cdd97e5f`；新夹具 `tests/cse_call_barrier.qma` 锁死回归。

## 二、P2 性能回归：b66_integrate +10.5%（leav2 常量左置）

- 定位：`13b957d` 把 `3*x` 从 `CONST+MUL` 变成 `imul r,r,imm`（循环头 + 对齐
  nop），逐指令补丁矩阵证明是**该形态在循环头的前端效应**（不是 imul 本身慢）。
- 修法：`_opt_strength_swap` 只对 MUL 收窄——乘数 0/-1/正 2 的幂才交换；
  其余保留 v5.59 的 `CONST+MUL`；ADD/AND/OR/XOR 与 add/sub→lea 不动。
- 效果：b66 产物恢复为 v5.59 逐字节（Δ **+0.6%**，修复前 +10.5~12.3%）；
  b65 −8.7%、b23 −9.5%、b28 −8.7%、b3 −21.8%、b77 −24.1%、b81 −31.7% 保持。
- 判据：qlmc_test **756/0**、419 夹具 A64 **252 同/0 变**、行为全同、自举
  `q2==q3=0551de4b`；新夹具 `tests/b66_regression.qma`。

## 三、stage-0 聚合判等（07-gaps §7.6 最后一条跨编译器语义分叉）

- stage-0 的 struct/enum/定长数组/切片 `==`/`!=` 由地址比较改为**结构比较**
  （`__memcmp`+`cmpset`），表达式与条件两条路径都接；缺省字段字面量显式清零。
- 修前 `P{x:1}==P{x:1}` 等全 false；修后全 true、`s42_aggeq ok` 与 qlmc 逐字节同；
  `diff_sweep` 四格 ok 4/DIFF 0；run_native **169/0**；qlmc_test **756/0**。

## 四、门禁补强

- `gate_all` 从 18 项扩到 **24 项**：8 main + 10 aux + **6 feat**
  （irdump/bench_gate/tail/auto_vec/auto_vec_dot/ucore）；`--no-feat` 回退 18；
  `--only feat` / `--only docs,feat` 可用；CI 新增独立 `featgates` job。
  feat 层实测 **6 PASS / 0 FAIL**（28.8s）。
- 新增 `tools/dev/a64_exec_sweep.py`：A64 执行级全量差分扫描（420 夹具，
  qlmc ELF vs qlmc arm64，qemu 执行、stdout+rc 逐字节）；`--self-test` 12/12。
- `tests/run_win_tests.py` 支持在 Linux+wine 上真跑 PE 用例（`--no-wine` 回退）。

## 五、新发现、尚未修复（v5.61 候选）

- **P0：A64 内部系统调用号未分叉**（`--target arm64` 的 target 仍为 ELF，
  `_elf_syscall*` 发出 x86-64 号）：`sleep_ms→unlinkat`、`wall_ms→mlock`、
  `thread_yield→dup3`、文件 I/O 全坏、网络静默 exit(2)。扫描 420 夹具出现
  8 DIFF + 2 ENV_DIFF；task-96 修复中（先安全闸点名拒绝网络/epoll 族，
  再实现 nanosleep 101/clock_gettime 113/sched_yield 124/openat 56/read 63/
  write 64/close 57/lseek 62/faccessat 48/mkdirat 34/unlinkat 35）。
- **P2：qlmc 聚合字面量缺省字段未初始化**（PE 读栈垃圾 → 结构比较假阴性）；
  task-93 修复中。
- b3/b77 仍 2.4×（需二层递归内联，L 级）；b23 ~2×（store 端口）；b13 1.4×；
  b28 1.29×（循环级基址强度削减）。
