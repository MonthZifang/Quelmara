# v4.301 — qlmc ELF 的 `now_ns()` 纪元对齐 + `read_text`/`write_text` 失败口径统一

- 日期：2026-12-13
- 版本：v4.301
- 任务：收 **v4.298 平台矩阵侦察**的两条真分叉（同一版，§7.61 新登记项）：
  ①（本条不涉及）`spawn_child` 内联崩溃已在 v4.298 修；
  **② `qlmc → ELF` 的 `now_ns()` 纪元差 6 个数量级（静默错值）**；
  **③ `read_text`/`write_text` 的 PE 失败退出码（9/10/11）→ 统一成 1**。
- 基线：`v4.298`（`9bdfd9b`）；本版改 `bootstrap/qlmc/qlmc.qma`（qlmc 两侧），
  **不动 stage-0**（stage-0 的 ELF `now_ns` 用 `clock_gettime`、两份 PE 用 QPC，
  本来就是基准口径）。

## ② `now_ns()` 的纪元：qlmc ELF 曾以"进程内首次调用"为 0 点

### 缺陷（v4.298 侦察实测）

同一句 `print(now_ns() > 1000000000)`：

| 格 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF |
|---|---|---|---|---|
| 修前 | `true` | `true` | `true` | **`false`** |

原始值（`raw_clock`，连跑两遍）：

```text
s0-PE  : now_ns 1883764926200 -> 1883813259300   （QPC，开机起算、跨进程递增）
q -PE  : now_ns 1883908728700 -> 1884004007700   （QPC，同上）
s0-ELF : now_ns 1884002636162 -> 1884008810913   （CLOCK_MONOTONIC，开机起算）
q -ELF : now_ns       2079820 ->       2082326   （进程内首次调用起算，≈2 ms）
```

**根因**：v4.224 为速度把 ELF 的 `now_ns` 换成 `rdtsc + 一次性校准`
（`_gen_now_elf`）：bss 存 `scale` 与 `base = 首次调用时的 TSC`，返回
`(tsc - base) * scale >> 32`。于是它读到的是**进程内相对值**：
- 与同一个编译器的 PE 侧（QPC，开机起算）**自相矛盾**；
- 与 stage-0 ELF（`clock_gettime(CLOCK_MONOTONIC)`，开机起算）**差 6 个数量级**；
- **跨进程不可比**：每个进程启动都重新定 base，第一次调用永远 ≈0。

这是"用性能换语义"换过头的典型：**rdtsc 快 55× 是对的，但丢掉纪元是错的**。
任何把 `now_ns()` 当时间戳、日志时间基或跨进程比较的程序，在 qlmc ELF
上都静默错 6 个数量级。

### 修法：**两个都要** —— 保留 rdtsc 快路径，把校准点的绝对时间当纪元

校准流程本来就读了一次 `clock_gettime(CLOCK_MONOTONIC, t0)`（为了算
ns/tick 比例），只是没保存 `t0_ns`。本版：

1. bss 的时钟区 **16 → 24 字节**：
   `[CLOCK_BSS_OFF+0]` = `scale`（32.32 定点，不变）
   `[CLOCK_BSS_OFF+8]` = `base`（TSC，不变）
   **`[CLOCK_BSS_OFF+16]` = `t0_ns`（v4.301 新增：校准点的绝对单调纳秒）**
   —— 后续 bss 区整体后移 8 字节：`ARGC_BSS_OFF = CLOCK_BSS_OFF+24`、
   `ARGV_BSS_OFF = ARGC_BSS_OFF+8`、`BSS_SIZE += 8`（576 → 584）。
2. 校准段在算完 `scale/base` 之后把 `t0_ns = sec0*1e9 + nsec0` 存进
   `[CLOCK_BSS_OFF+16]`（`ts0` 就在校准栈帧的 `[rsp+0]/[rsp+8]`，不加新 syscall）。
3. 快路径返回值改成 **`t0_ns + ((tsc-base)*scale>>32)`**（多一条 `load` +
   一条 `add`，纳秒级）。

**效果**：与 stage-0 ELF 同纪元（`CLOCK_MONOTONIC`，开机起算）、跨进程可比；
速度**不退化**（1M 次调用仍 ~12 ms；stage-0 ELF 的 `clock_gettime` 是 664 ms）。

### 验收（实测）

| 项 | 结果 |
|---|---|
| 四格 `print(now_ns() > 1000000000)` | **四格全 `true`**（修前 q-ELF `false`） |
| 跨进程递增（同一二进制连跑两次，第二次 > 第一次） | ✅ q-ELF `3193652731754 -> 3193659574343`（+6.8 ms），与 s0-ELF 同量级（~3.19e12） |
| 1M 次 `now_ns()` 调用的墙钟毫秒 | **q-ELF 12 ms**（修前同，未退化；s0-ELF 668 ms） |
| 自举不动点 | **stage-3 == stage-4 逐字节相同**（`cd8f93fa…`）；备注：用旧编译器编新源码得到的 hot 与新编译器编出的 stage-3 不必相同（保留串表多了 2 条，属预期） |

**回归夹具**：`tests/selfhost/s99_now_epoch.qma`（注册进 `CASES`，自动同时进入
PE 差分 `qlmc_test` 与 ELF 差分 `elf_diff`）。**改前必红**已用 v4.294 基线
编译器实测：`diff_sweep` 报 `s99_now_epoch ELF DIFF`（stage-0 ELF 23 字节 vs
qlmc ELF 24 字节——第 3 行 `now_ns() > 1e9` 由 `true` 变 `false`）。

## ③ `read_text` / `write_text` 失败：qlmc 的退出码与 stderr 和 stage-0 不一致

### 缺陷（v4.298 侦察实测）

| 格 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF |
|---|---|---|---|---|
| `read_text(不存在)` | rc=1 + 一条 stderr 消息 | **rc=9**，**无消息** | rc=1 + 消息 | **rc=1，无消息** |
| `write_text(打开失败)` | rc=1 + 一条 stderr 消息 | **rc=10**，**无消息** | rc=1 + 消息 | **rc=1，无消息** |

- qlmc PE 走的是网络内建那套 `_net_fail_if_neg1(fc, hp, 9/10/11)`
  —— **每步一个自定义退出码、什么都不打**；
- qlmc ELF 则是手写的 `OP_EXIT 1` —— 同样静默；
- stage-0 两侧都是 `__read_fail` / `__write_fail`：打
  `"quelmara: read_text() failed (fail-fast)\n"` 然后 `exit(1)`。

这与 v4.262 收 `tcp_connect`（把 11/12/13 自定义码改成"消息 + exit(1)"）
是**同一批**，那批只改了 connect、漏了这两处。**同类一次收干净**。

### 修法

1. 新增两条**保留串**（串表末尾追加，前面的 SID 一个都不位移）：

   ```quelmara
   const SID_READ_TEXT_FAIL = 10    // "quelmara: read_text() failed (fail-fast)"
   const SID_WRITE_TEXT_FAIL = 11   // "quelmara: write_text() failed (fail-fast)"
   ```

   与 stage-0 的 `__read_fail`/`__write_fail` **逐字节一致**（不带末尾换行：
   `RT_EPRINT` 会补）。
2. 新增两个失败出口 helper（PE 用），复用 v4.262 的
   `_bounds_fail_ir(fc, sid)`（发「`LEA 保留串` → `RT_EPRINT` → `OP_EXIT 1`」）：
   - `_fail_msg_if_neg1(fc, v, sid)`：`shl 32 / sar 32` 符号扩展后与 -1 比
     （Win64 的 `int` 返回值只写 EAX —— 与 `_net_fail_if_neg1` 同一段，只是
     那边不打印）；
   - `_fail_msg_if_zero(fc, v, sid)`：`ReadFile` 的 BOOL 判据。
3. 调用点替换：
   - qlmc PE `read_text`：`_net_fail_if_neg1(hp, 9)` → `_fail_msg_if_neg1(hp, SID_READ_TEXT_FAIL)`；
     `_net_fail_if_zero(okp, 10)` → `_fail_msg_if_zero(okp, SID_READ_TEXT_FAIL)`；
   - qlmc PE `write_text`：两处 10/11 → `_fail_msg_if_neg1(..., SID_WRITE_TEXT_FAIL)`；
   - qlmc ELF `read_text` / `write_text`：4 处 `OP_EXIT 1` → `_bounds_fail_ir(..., SID_...)`
     （**从"静默退 1"改成"一条消息 + 退 1"**）。

### 验收（实测）

| 探针 | s0-PE | q-PE | s0-ELF | q-ELF |
|---|---|---|---|---|
| `read_text(不存在)` | rc=1 / `quelmara: read_text() failed (fail-fast)` | **同** | 同 | **同** |
| `write_text(打开失败)` | rc=1 / `quelmara: write_text() failed (fail-fast)` | **同** | 同 | **同** |

四格 **rc 全 1、stderr 逐字节一致、stdout 一致**。

**回归夹具**：`tests/selfhost/s100_read_text_fail.qma` /
`s101_write_text_fail.qma`（两个失败点各一个程序——fail-fast 会退出进程，
不能塞进同一夹具；均注册进 `CASES`）。**改前必红**（v4.294 基线）：
`diff_sweep` 报 `s100 PE DIFF`（stage-0 rc=1 vs qlmc PE **rc=9**）、
`s101 PE DIFF`（rc=1 vs **rc=10**）。

## 验证

| 项 | 结果 |
|---|---|
| 冷编（stage-0 编新 qlmc，`-o build/impl/qlmc.exe`） | **PASS，5m02.0 s**，6,641,152 字节，md5 `306d75d4e58eb615b4c907af1f9d3358` |
| 四格 `now_ns() > 1e9`（冷编 qlmc 复跑） | **四格全 true**（`diff_sweep` 无分叉；修前 q-ELF `false`） |
| ② 跨进程递增 | ✅ q-ELF `3915538319784 → 3915538326692`（+6.7 ms）；与 s0-ELF 同量级 |
| ② 性能 1M 次 `now_ns()` | **冷编 q-ELF 13 ms**（热链 12 ms；s0-ELF 668 ms）—— 未退化 |
| ③ 四格 `read_text(不存在)` / `write_text(打开失败)` | **rc 全 1，stderr 逐字节一致**：`quelmara: read_text() failed (fail-fast)` / `quelmara: write_text() failed (fail-fast)` |
| ③ 另测 ELF 的 **read 失败**路径（`read_text(目录)`，PE 是打开失败、ELF 是 `EISDIR` 读失败） | 四格 **rc=1 + 同一条消息**（ELF 侧从"静默退 1"变成有消息） |
| 自举不动点（stage-3 编自己 → stage-4） | **PASS**（`cd8f93fa…`，逐字节相同） |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=272 FAIL=0**（含本版新增 `now_epoch` / `read_text_fail` / `write_text_fail` 三例 × 2 项 = +6） |
| `std/**/*.qma` 全量 `-lib`（分母 70） | **70 / 70 PASS** |
| `tests/selfhost/s*.qma` 全编（PE，冷编 qlmc） | 96 可执行：**95 PASS + 1 按设计拒绝**（`s50_syscall`）；4 个依赖模块跳过 |
| `tests/elf_diff.py --allow-known-red`（CI 口径） | **PASS=118 SKIP=1 KNOWN-RED=3 FAIL=0**（122 例；+3 为本版新夹具。3 条已知红均为 ELF 网络能力缺口/既有 `s22_f64print`，与 v4.294 基线同） |
| `bootstrap_test.py --strict` | **PASS**：stage-1 303.0 s / stage-2 7.2 s（1,065,984 B）/ 等价 **92/92**（+1 平台跳过）/ 错误路径 rc=2 / **不动点 stage-2 == stage-3** 8.8 s |
| 文本门禁 | `check_names` / `check_origin` / `check_cases --strict` PASS；`check_docs` 只剩 VERSION 未对齐（按分工不动） |

## 边界 / 未做

- **只收 `read_text`/`write_text` 两处**。qlmc 其余网络内建（`tcp_*`/`udp_*`）
  仍是自定义退出码（2/3/4/…），与 v4.262 之后的 connect 不同口径 ——
  属网络运行时那一批，留给后续版本（本版不夹带）。
- PE 的 `now_ns` 本来就是 QPC（开机起算），**未改**；stage-0 ELF/PE 都未改。
- `now_ns` 的第一次调用仍含一次性校准（~2 ms），这是 v4.224 的既定行为
  （`06-status` 有登记），本版不改变。
- bss 布局 +8 字节只影响 `_gen_entry_elf`（argc/argv 写入点）与新纪元槽；
  `BSS_SIZE` 常量同步，PE/Mach-O 的 bss 布局一并对齐（同一常量）。
- `VERSION` / `tools/stage0/qlm_cli.py` 按分工不动（主树合入时统一 bump）。
