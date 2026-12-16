# v5.61.0 — 三端收口与静默错值清剿（v5.60.1 之后）

- 日期：2026-12-15
- 基线：v5.60.1

本版的主线不是新优化，而是**把三端与优化器里的静默错值成批清掉**：块作用域、
LICM/print、CSE×OP_ZERO、聚合字面量缺省字段、A64 内部系统调用号。全部修复都
带三端差分夹具与旧编译器对照（旧编译器在夹具上真红、新编译器转绿）。

## 一、P0 静默错值（全部修完）

### 1. qlmc 没有块作用域（M12 根修）
- 症状：块内 `let` 遮蔽外层后**静默读错**（`let x=1; if true {let x=2}; print(x)`
  打 `2 2` 应为 `2 1`）；`for` 循环变量泄漏到块外；块内绑定块外可见（接受非法
  程序）；`let x = x + 1` 初值自引用。
- 修法：qlmc `_scope_pop` 接入 `_lower_block`（defer 之后）/`_lower_for_range`/
  `S_FOREACH`/内联体；`S_LET` 改先降初值后登记名字；stage-0 `_ImmutCheck`
  同步改块作用域栈（两侧同口径）。
- 夹具：`tests/scope_blocks.qma`（21 段 assert）+ 3 条 bad 反例；旧反例
  `let_rebind_shadow.qma` 改成真反例。

### 2. LICM 外提值跨 `print` 未溢出（task-101）
- 症状：`let t=k*3+1; print(t); s+=t` 的 while 循环：LICM 外提的 `t` 落在 R8，
  活跃区间跨 `OP_PRINT`，运行库 call 改写 R8 → 第二轮起读到垃圾：
  ELF 打 `22 1 1 24`、PE 打 `22 33 33 88`（正确 `22 22 22 66`）。
- 修法：`_alloc` 的 cp[] + `_licm_has_call` + `_load_hoist_one` 三处跨调用
  屏障清单补 `OP_PRINT`/`OP_SYSCALL`（与既有的 OP_ZERO 并集）。
- 夹具：`tests/licm_print_clobber.qma`（156 B stdout，PE/ELF/A64 与 stage-0 逐字节同）。

### 3. `OP_ZERO` 不在跨调用屏障 → CSE 跨聚合零初始化错值（task-98）
- `let s: S` 发 `call RT_ZERO`，`__zero` 用 r8 当实参；CSE 跨它复用的临时值
  留在 r8 被清：ELF 打 `140735352588912`、PE 打 `16908008`（应 `23`）。
- 修法：三处清单补 `OP_ZERO`（同 §2 的三处）。

### 4. `OP_PRINT` 不在 CSE 屏障 → `print(a+b); return a+b` 错值（task-91）
- 修法：`_opt_cse` 把 `OP_PRINT`/`OP_SYSCALL` 当屏障（清表）。

### 5. 聚合字面量缺省字段未初始化（task-93）
- `Q { a: 7 }` 的 `b` 在 PE 读到栈垃圾（8064/639），`q1 == q2` 假阴性；
  ELF 干净栈碰巧为零。
- 修法：`_lower_into_agg` 对 E_STRUCTLIT 缺失字段发 `OP_ADDRF+OP_STORE 0`；
  E_ENUMCTOR 载荷字显式清零。夹具 `tests/aggeq_defaults.qma`。

### 6. A64 内部系统调用号未分叉（task-96）
- `--target arm64` 的 target 仍为 ELF，`_elf_syscall*` 发出 x86-64 号：
  `sleep_ms→unlinkat`、`wall_ms→mlock`（返回 0）、`thread_yield→dup3`、
  文件 I/O 全坏、网络族无消息 exit(2)。
- 修法：① 网络/epoll/eventfd/timerfd 族在 A64 上**编译期点名拒绝**（rc=2）；
  ② 时间/睡眠/让出/文件 I/O 按 AArch64 号分叉（nanosleep 101/clock_gettime 113/
  sched_yield 124/openat 56/read 63/write 64/close 57/lseek 62/faccessat 48/
  mkdirat 34/unlinkat 35 + AT_FDCWD 归一）。
- 结果：`a64_exec_sweep` 424 夹具 **DIFF 0 / TIMEOUT 0 / EXEC_ERR 0**
  （修前 8 DIFF + 2 ENV_DIFF）；x86-64 产物 **0 变**。

## 二、性能回归修复

- **b66_integrate +10.5%**（leav2 常量左置）：`_opt_strength_swap` 只对 MUL
  收窄到乘数 0/-1/正 2 的幂；b66 产物恢复 v5.59 逐字节（Δ+0.6%）。
- **b9_json +8.4%**（循环对齐敏感性）：`OP_ALIGN` max-skip 超限时从"放弃对齐"
  改为"退到 8 字节边界"（通用规则）；b9 **14.09→12.13 ms（Q/C 1.464→1.316）**。
- **ELF `.bss+8` 自旋锁跨 64B 行**（历史缺陷）：某布局下 `xchg` 被 split-lock
  串行化，b5 **45 ms→2.5 s（55×）**；修复后 44.9 ms（仅 `(bss+8)%64>56`
  时把 bss 起点补到 8 字节，不跨行程序产物逐字节不变）。

## 三、门禁与测试基建

- `gate_all` 从 18 项扩到 **24 项**（8 main + 10 aux + 6 feat：
  irdump/bench_gate/tail/auto_vec/auto_vec_dot/ucore）；CI 增 `featgates` job。
- `run_a64_gates.sh` 增 **a64_exec**（第 9 级，A64 执行级差分，qemu 逐字节）与
  **a64_bss_align**（第 10 级，A64 `.bss` 原子对齐）；
  `tools/dev/a64_exec_sweep.py`（`--self-test` 12/12）。
- `tests/run_win_tests.py` 在 Linux+wine 真跑 PE 用例：**332 通过/0 失败/20 跳过**
  （旧行为 100 通过/2 失败/207 跳过）；修 `str in bytes`、encoding exec、
  t115 derive 断言、wine stderr 噪声过滤。
- `tests/emitdiff.py` 并发非重入（固定 `build/_emit_a|b` → 多 agent 同时跑
  假红"构建不确定"）：改为 pid+随机目录；3 份错峰并发全部 PASS。
- `tests/t197_qlmc_thread.qma` 竞态修复（atomic_add/等计数/查句柄）：
  elf_diff 唯一偶发红清零。
- stage-0 聚合 `==`/`!=` 改结构比较（07-gaps §7.6 收口）：`P{x:1}==P{x:1}`、
  `[1,2,3]==[1,2,3]`、`Circle(5)==Circle(5)` 全部正确；`diff_sweep` 四格 0 分叉。

## 四、性能（合入态，同机 ELF）

| 项 | v5.59 | 本版 | 变化 |
|---|---|---|---|
| b81_bit_reverse | 43.9 ms | 29.7–30.8 | −30~32% |
| b77_rec_fib | 0.70 | 0.54 | −23% |
| b3_recursion | 7.63 | 5.95 | −22% |
| b18_insertion | 1.63 s | 1.39 | −15% |
| b72_sort_insert | 25.7 | 21.5 | −14% |
| b23_lcs | 8.05 | 7.0–7.1 | −12% |
| b28_matrix | 38.0 | 33.6–33.8 | −8~11% |
| b66_integrate | 5.4 ms | 4.7–4.9 | 恢复（0.87–0.89× C） |
| b9_json | 12.2 | 12.13 | 恢复（1.316×） |
| b58_rec_sum | 0.85 | 0.89 | 持平（0.73× C） |

全量对照（task-97/100）：中位 **1.07×**、几何 **1.08×**；≤1.10× 40 项；
>2× 仅 b3 2.4×、b77 2.3×、b23 2.0×。

## 五、未完成（v5.62 候选）

1. b3/b77 仍 2.4×：gcc -O2 对 fib 只剩 1 个自调用点（qlmc 4 个），差距是
   **递归重写层级**，需二层递归内联（L 级）。
2. b23 ~2.0×（store 端口受限）；b13 1.4×（循环/归纳重写）；b28 1.29×
   （剩余 3 条为循环级基址强度削减 + 跨语句分配）。
3. A64 `.bss` 非 8 对齐时 static_word/原子的自然对齐风险（task-105）。
4. A64 网络族（A64-3：socket 198/…/ppoll 73、epoll_wait→epoll_pwait）仍是显式拒绝。
5. 优化器差分模糊（task-107）作为常备工具继续猎捕残余静默错值。
6. 自动向量化仍只覆盖整数归约/点积/vec[int]；A64/NEON、f64、AVX2 未做。
