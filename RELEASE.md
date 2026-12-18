# v5.65.2 交付总览 —— A64 侧自动向量化（AVXM/AVXDP）+ 测试工具链有界执行器

> 日期：2026-12-18　基线：v5.65.1 → 本版 `VERSION` = **5.65.2**

## 这一版做了什么

补齐三端向量化最后一块：**AArch64 发射器接 AVXM（连续/stride 拷贝）与
AVXDP（`vec[int]` 点积）**，qemu 实测 1.62× / 2.86×，x86 路径零变化；
同时把测试工具链挂死根治到公共层（`tests/sp_run.py` 有界子进程执行器）。

## 关键数字

| 项 | 值 |
|---|---|
| A64 AVXM 连续拷贝（32 MiB） | **1.62×**（285.3→176.2 ms，qemu） |
| A64 AVXDP 点积 | **2.86×**（226.6→79.3 ms，qemu） |
| x86 76 项 bench ELF | 与基线**逐字节相同** |
| 自举 | **q1==q2==q3==`aad8e838`** |
| 测试工具链自检 | 17/17 PASS；挂死场景 8 s→2.00 s 收敛 |

## 两条线

### 1) A64 AVXM/AVXDP 发射器（task-24）

16 B/块 `ldr q/str q` 循环 + stride 2/4 偏移寻址；点积 4 对/轮展开（NEON 无
64×64→64 乘）。架构闸 X64|A64，Mach-O 短路；x86 一字未动。
报告 `AUTOVEC8-A64-REPORT.md`。

### 2) 测试工具链有界执行器（task-26）

`tests/sp_run.py`（start_new_session + killpg + 有界收尾 + rc=124/timed_out），
qlmc_test 100 处/elf_diff/gfx 全接入；自检 17/17。
报告 `SPRUN-GUARD-REPORT.md`。

## 门禁与证据

## 门禁与证据（发布树 `1ea26ae7`，编译器 `aad8e838`）

- `gate_all` **24/24 PASS**（dirty 0，47m31s）：qlmc_test 887/0、elf_diff 350/4/0、
  bootstrap q1==q2==aad8e838、gfx 25/0/1。
- `perf_gate` **PASS**（真实回归 0、改善 6、存疑 1）：b33 −75.7%、b52 −24.4%、
  b23 −16.5%、b77 −11.4% 等；x86 代码零变化（qma diff 0 行、76 项产物同基线）。
- A64 12 级 **12/12**；sweep **476 例无分叉**；auto_vec_a64_test 63/0/0。
- win runner 加固已入库；v5.65.1 树 win 全量 340/0/17（2595 s）。
- 报告：`docs/reports/V652-RELEASE-GATE.md`、`AUTOVEC8-A64-REPORT.md`、
  `SPRUN-GUARD-REPORT.md`、`WIN-SUITE-V565.md`。


## 已知问题

1. setsid 逃逸孙进程不在 killpg 范围。
2. `run_win_tests.py` 的 `_sp_run` 未并入 sp_run（task-23 已加固）。
3. b68/push 快路径、P-D `i*C`、binrec 窄 CSE 仍待。
