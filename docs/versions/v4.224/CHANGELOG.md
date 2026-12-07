# v4.224 — ELF 快速时钟：`now_ns()` 从裸 syscall 换成 rdtsc + 一次性校准

- 日期：2026-12-07
- 任务：消除 ELF 后端 651 ns 的计时下限，让 b75 这类"计时区只有一两微秒"
  的基准能被可信测量。
- 影响面：`bootstrap/qlmc/qlmc.qma` 的 ELF 运行库与 `now_ns` 降低；
  `docs/02-language.md` / `docs/05-toolchain.md` / `tools/dev/isa_gate.py`
  的说明。**stage-0 未改**（见边界）。

## 根因

qlmc 的静态 ELF 没有动态链接器，也就没有 vDSO。`now_ns()` 原来是
`RT_CGT`：一条裸 `clock_gettime` syscall。实测**一对** `now_ns()` 要
**651 ns**；gcc 用 vDSO 的同一对是 **29 ns**。b75 的计时区只有 10 次
2×2 矩阵乘法（绝对 ~0.4 µs），被这个固定开销完全盖住 —— 3.89× 的比值
里大部分不是代码质量。

## 改法：`RT_NOWN` = rdtsc + 首次调用校准

新增运行库例程 `RT_NOWN`（ELF 专属）：

1. 第一次调用时校准：`clock_gettime(t0)` → `rdtsc(t0)` →
   `nanosleep(2 ms)` → `clock_gettime(t1)` → `rdtsc(t1)`
   （`syscall` 会破坏 RCX/R11，所以 t1 必须在第二个 syscall **之后**读）；
2. 算出 `scale = ((t1_ns - t0_ns) << 32) / (t1_tsc - t0_tsc)`
   （32.32 定点，ns/tick），连同 `t0_tsc` 存进 .bss 的 16 字节校准区；
3. 之后每次：`ns = ((tsc - base) * scale) >> 32`（64 位无符号乘取高 64 位，
   用 `mul` + `shrd`）。

`now_ns` 的 IR 降低从"ADDRV + ARG + CALLRT(RT_CGT) + LOAD + MUL + ADD"
收成**一条 CALLRT**。PE 侧继续用 QPC，不受影响。

## 两个实现上的坑（都已写进代码注释）

1. **校准请求不能写在 ts0 的栈位上**：第一版把 nanosleep 的
   `{sec,nsec}` 直接写进 t0 的 timespec，elapsed 用了被覆盖的值，
   比例偏大约三个数量级（两个相邻 `now_ns` 差 192 µs）。
   现在栈布局是 `[rsp]=ts0 / [rsp+16]=ts1 / [rsp+32]=请求`。
2. **新例程不能加在用户函数之前**：运行库例程原本都在函数前发射，
   加一个 RT_NOWN 会让所有用户函数的绝对地址整体平移 —— 实测 b9_json
   从 12.3 ms 退化到 14.1 ms（+15%，代码字节完全相同，纯布局/取指效应）。
   现在 RT_NOWN **追加在用户函数之后**（CALLRT 走 FK_RT 回填，顺序不影响
   正确性），b9 回到 12.2 ms。

## 实测

| 指标 | 改前 | 改后 |
|---|---:|---:|
| 一对 `now_ns()`（min） | 651 ns | **25 ns** |
| b75 qlmc 绝对耗时 | ~1.3 µs | **0.42–0.47 µs**（直接 min-of-30） |
| b75 qlmc/C | 3.89× | **~1.4×**（min-of-30；harness min-of-5 受主机频率漂移在 1.5–1.6 抖动） |
| b9_json 比值 | 1.33× | **1.33×（不变）** |
| b11 / b23 | 0.94× / 1.03× | **不变** |

b75 的"计时下限"已经消失；剩下的 1.4× 是**真实代码生成差距**
（10 次小循环 + 80 次常量取模），不再归因于时钟。校验和全部一致：
b75 `491479`、b9 `4010000`、b11 `184000`、b23 `1498`。

## 边界

- **stage-0 的 ELF `now_ns` 仍是裸 syscall**：它是引导层的参考实现，
  不跑基准；qlmc 编译出的 ELF 才用 RT_NOWN。两者语义一致（单调纳秒），
  但精度/开销不同。差分测试不比较 `now_ns` 的原始数值。
- 校准假设 TSC 是**不变频率**（x86-64 invariant TSC；本机与 CI 都成立）。
  若 TSC 漂移，长跑会有累积误差；2 ms 校准窗口的精度约 0.1%。
- 首次调用多花 ~2 ms（校准），发生在第一个 `now_ns` 返回之前，
  所以在任何 `t1-t0` 计时区之外；但会算进进程启动时间。
- 顺带发现一个**与本次无关的既存 bug**：ELF 目标的 `sleep_ms()` 会
  SIGSEGV（改前改后一样）。本版没有动它，记在 `docs/07-gaps.md` 待修。

## 验证

| 项 | 结果 |
|---|---|
| `python tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win` | 通过（4m12s） |
| qlmc 自举（自身编自身 → PE） | 通过（8.8s），产物可运行 `version` |
| stage-2 编 ELF 并跑 `now_ns` | 通过（相邻两次 25 ns） |
| 全量/子集基准校验和 | b75/b9/b11/b23 全一致 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
