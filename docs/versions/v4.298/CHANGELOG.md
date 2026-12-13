# v4.298 — 平台矩阵复测（fs / 线程 / 时钟 / 管道）：1 条静默真分叉 + 1 个编译期崩溃

- 日期：2026-12-13
- 版本：v4.298
- 任务：**差分侦察版**。系统复测平台四类矩阵（文件系统 / 线程 / 时钟 /
  管道·IO），每类给"四格是否一致"的实测结论；重点找**静默错值/静默截断**，
  不修（唯一例外：一个一行 bug 顺手修了，见文末）。
- 基线：`v4.294`（`ed4418c`）+ 本版对 **stage-0** 的一行修复（见「附」）。
  冷编 qlmc：`build/impl/qlmc.exe` = 6,645,760 B，md5
  `88f53717389aac7785d2751963643c91`（5m12.8s）。本版**不改 qlmc 源码**，
  所以四格里的 qlmc 格就是 v4.294 的产品链路行为。
- 探针：`build/scout-plat/probes/*.qma`（18 个四格探针，由
  `tools/dev/diff_sweep.py --dir build/scout-plat/probes` 自动跑四格），
  以及 `build/scout-plat/manual4.sh`（带参数 / 分离 stdout-stderr 的手工格）。
  需要真实副作用或跨进程/跨平台的项在 `build/scout-plat/manual/` 下单独记录。

> 判据沿用项目口径：**stdout 逐字节 + 退出码**；PE 走 wine、ELF 直接 execve。
> 定性分四类：✅ 无分叉 / **真分叉**（同平台两编译器不一致，产品链路错）/
> **平台差异**（每侧两个编译器一致，但 PE 与 ELF 语义不同）/
> **实现定义**（文档未承诺、两侧各自自洽）/ 能力缺口。

## 一、结论速览

| 类别 | ✅ 无分叉 | 真分叉 | 平台差异 | 实现定义 / 能力缺口 |
|---|---|---|---|---|
| 文件系统 | 18 项 | **2 项（退出码）** | 3 项 | 0 |
| 线程 | 7 项 | 0 | 1 项 | 1 项（tid 机制） |
| 时钟 | 5 项 | **1 项（now_ns 纪元，静默）** | 0 | 2 项（now_ns 开销、now_cycle 缺失） |
| 管道/IO | 5 项 | 0 | 2 项 | 1 项（真控制台未验证） |

**本轮最重要的发现是 D-298-01：`qlmc → ELF` 的 `now_ns()` 纪元与其余三格
差 6 个数量级（静默错值）。** 其余真分叉都是"退出码不同"的响亮失败。

## 二、四格矩阵（功能 | s0-PE | q-PE | s0-ELF | q-ELF | 结论）

### 2.1 文件系统

探针：`fs_roundtrip` / `fs_dup_mkdir_parent` / `fs_read_missing` /
`fs_readcap` / `fs_unicode` / `fs_abspath` / `fs_write_fail` / `fs_nul_bytes`。

| 功能 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF | 结论 |
|---|---|---|---|---|---|
| `fs_mkdir` 新建 + 幂等（同目录两次） | `0 0` | `0 0` | `0 0` | `0 0` | ✅ 无分叉 |
| `fs_mkdir` 父目录不存在 | `-1` | `-1` | `-1` | `-1` | ✅（v4.257 修的四格一致仍在） |
| `fs_mkdir("")` 空路径 | `-1` | `-1` | `-1` | `-1` | ✅ |
| `fs_mkdir` 目标是已存在的**文件** | `0` | `0` | `0` | `0` | ✅（两侧口径都是"路径已存在"） |
| `fs_remove` 不存在 / 删两次 / 目标是目录 | `-1` / `0,-1` / `-1` | 同 | 同 | 同 | ✅ |
| `file_exists`（文件 / 不存在 / 目录 / 删后） | `1 0 1 0` | 同 | 同 | 同 | ✅ |
| `file_size`（5B / 不存在 / 空文件 / 删后） | `5 -1 0 -1` | 同 | 同 | 同 | ✅ |
| **`file_size`(目录)** | **`-1`** | **`-1`** | **`9223372036854775807`** | **`9223372036854775807`** | **平台差异**：ELF 的 `lseek(SEEK_END)` 在 ext4 目录上返回 `INT64_MAX`；PE 的 `CreateFileA` 打不开目录→`-1` |
| `write_text`（返回值 / 覆盖写 / 空文件） | `5 / 2 / 0` | 同 | 同 | 同 | ✅ |
| `write_text` 内容含 NUL 字节（`"a\0b"`） | `3 3 3` | 同 | 同 | 同 | ✅（str 是长度前缀 ABI，不截断） |
| `write_text` 内容含中文（UTF-8 6 字节） | `6 6 6` | 同 | 同 | 同 | ✅ |
| `read_text` 往返 / 空文件 | `hello` / `len=0` | 同 | 同 | 同 | ✅ |
| **`read_text`(5 MiB+10 文件)** | **`5242890`** | **`5242890`** | **`4194304`** | **`4194304`** | **平台差异（静默截断）**：ELF 固定 4 MiB 缓冲单次 `read`，超出部分**静默丢弃**；PE 按 `GetFileSize` 全读。`02-language.md` §7.4 仍写"1 MiB、两侧一致"——文档过期 |
| **`read_text`(不存在) 的退出码** | `before`, rc=**1** | `before`, rc=**9** | `before`, rc=**1** | `before`, rc=**1** | **真分叉**：qlmc PE 的 `CreateFileA` 失败走 `_net_fail_if_neg1(...,9)`，自家 ELF 却走 `exit(1)` |
| **`write_text`(打开失败, /proc) 的退出码** | `before`, rc=**1** | `before`, rc=**10** | `before`, rc=**1** | `before`, rc=**1** | **真分叉**：同上，qlmc PE 用 10，其余三格 1 |
| 绝对路径 `/tmp/...` | `0 3 3 abc 0` | 同 | 同 | 同 | ✅（wine 的 Z: 映射把 `/tmp` 落到 Linux `/tmp`） |
| 相对路径（`build/scout-plat/tmp/...`） | 全部同上 | 同 | 同 | 同 | ✅ |
| 中文路径 **同进程内**建/读/查/删 | `6 1 6 0` | 同 | 同 | 同 | ✅（进程内自洽） |
| **中文路径的落盘字节** | `c3 a4 c2 b8 c2 ad …`（CP1252 mojibake） | 同 | `e4 b8 ad e6 96 87 e5 90 8d`（UTF-8 原样） | 同 | **平台差异**：PE 的 `CreateFileA` 把路径按 ANSI 代码页解释 |
| **跨平台 UTF-8 文件名互操作**<br>（文件由 Linux 以 `中文名.txt` 建，程序只查/读） | `file_exists=0`, `size=-1`, read **fail-fast** | 同 | `1`, `5`, `5` | 同 | **平台差异（静默 0）**：PE 上看不到一个**确实存在**的文件——`file_exists` 静默返回 0，不是报错 |

> 「无权限」一维：本机以 **root** 运行，`chmod 000` 不生效、无法构造真实
> `EACCES`；用 `/proc/...`（只读伪文件系统）当等价失败形状，四格都
> `write_text` 打开失败（见上表退出码行）。

### 2.2 线程

探针：`th_basic` / `th_sleep` / `th_tid_elf` / `th_tid_pe` /
`th_stack_depth`（+ 手工深递归探针）。

| 功能 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF | 结论 |
|---|---|---|---|---|---|
| `spawn`/`join`（0/2 参、嵌套、先 spawn 后按序 join） | `81 42 61 50` | 同 | 同 | 同 | ✅ |
| `thread_start` 句柄非 0 / 互不相同 / arg 传递 / 并发不串写 | `true×4`, `4`, `60` | 同 | 同 | 同 | ✅ |
| `tid`（PE：`@ffi GetCurrentThreadId`；ELF：`syscall(186) gettid`） | `true true true` | 同 | `true true true` | 同 | ✅（**机制跨平台不同 = 实现定义**：PE 只能 @ffi，ELF 只能 syscall；同一份源码无法两边都编） |
| `sleep_ms(0)` / `sleep_ms(-1)` 立即返回 | `true true` | 同 | 同 | 同 | ✅（v4.266 的负数钳位不受影响） |
| `thread_yield()` 返回值 | `0` | `0` | `0` | `0` | ✅ |
| `now_ns()` 进程内单调（含 `sleep_ms(50)` 前后差） | `true×3` | 同 | 同 | 同 | ✅ |
| **工作线程深递归**（`worker` 内递归；每层 8 元素 vec） | **64000 / 128000 层 OK** | 同 | **6400 层 OK，6600 层 `SIGSEGV`(rc=139)** | 同 | **平台差异**：PE 镜像栈保留 16 MB（v4.293），ELF 线程栈 `stage-0 512 KB` / `qlmc 1 MB`（qlmc 帧略大，两者边界恰好都落在 ~6500 层） |

### 2.3 时钟

探针：`clk_epoch` / `clk_nowcycle` / 手工 `raw_clock`（打印原始值、跑两遍）。

| 功能 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF | 结论 |
|---|---|---|---|---|---|
| `wall_ms()` 量纲（Unix epoch 毫秒） | `1797140162xxx` | 同 | 同 | 同 | ✅ |
| `wall_ms()` 跨进程可比 | 是（同一 epoch） | 是 | 是 | 是 | ✅ |
| **`now_ns()` 的量级/纪元** | `~1.88e12` ns（QPC） | `~1.88e12` | `~1.88e12`（`CLOCK_MONOTONIC`，开机起算） | **`~2.1e6` ns（≈2 ms，进程内首次调用起算）** | **真分叉（静默错值/量纲）** |
| **`now_ns()` 跨进程可比** | 可比（随墙钟增长） | 可比 | 可比 | **每次启动归零 → 不可比** | 真分叉（同一根因） |
| `now_ns()` 单调性（同一进程内） | 单调 | 单调 | 单调 | 单调 | ✅ |
| `now_ns()` 1M 次调用墙钟开销 | 170 ms | 166 ms | **664 ms**（`clock_gettime` syscall） | **12 ms**（rdtsc） | **实现定义**（已登记的 "651 ns vs 29 ns" 就是这项；qlmc ELF 快 55×） |
| `now_ns()` 高频调用堆泄漏（`--heap-mb 8`，1M 次） | ok | ok | n/a | n/a | ✅（v4.282 的帧槽修复有效，无残留） |
| **`now_cycle()`** | `3495855409608` | **`未定义函数 now_cycle`** | `3495951870483` | **`未定义函数 now_cycle`** | **能力缺口**：qlmc 两侧都没有这个内建（stage-0 两侧都是 rdtsc） |
| `now_cycle()` 跨进程（stage-0） | 可比（绝对 TSC） | — | 可比（与 PE 同 TSC 量级） | — | ✅（stage-0 侧） |
| `wall_ms`/`now_ns` 回绕 | int64 毫秒/纳秒，实际不可达回绕 | 同 | 同 | 同 | ✅（无分叉；`now_cycle` 64 位 TSC 同样不回绕） |

> `now_ns` 纪元实测（`raw_clock`，连跑两遍；同一秒内）：

```text
s0-PE  : wall 1797140162035  now_ns 1883764926200 -> 1883813259300（跨进程递增）
q -PE  : wall 1797140162179  now_ns 1883908728700 -> 1884004007700（跨进程递增）
s0-ELF : wall 1797140162282  now_ns 1884002636162 -> 1884008810913（跨进程递增）
q -ELF : wall 1797140162294  now_ns       2079820 ->       2082326（每次启动≈2ms，归零）
```

### 2.4 管道 / IO

探针：`io_streams` / `io_assert` / `io_unicode` / `io_args` / `io_many` +
手工管道关闭 / stdout-stderr 分流。

| 功能 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF | 结论 |
|---|---|---|---|---|---|
| `print`→stdout / `eprint`→stderr 分离 | `out1\n\nout2\n` / `err1\n\nerr2\n` | 同 | 同 | 同 | ✅（字节级分离干净） |
| `print`/`eprint` 换行 | 每条追加 `\n`；`print("")` 打一个空行 | 同 | 同 | 同 | ✅ |
| `assert` 失败（stdout / stderr / rc） | `before\n` / `note\nassert failed: boom\n` / 1 | 同 | 同 | 同 | ✅（v4.292 的"多一个换行"修复有效） |
| UTF-8 输出（中文 / `é` / 手拼 UTF-8），重定向到文件与管道 | `e4 b8 ad e6 96 87 …` 原样 | 同 | 同 | 同 | ✅（重定向路径逐字节一致） |
| **stdout 管道提前关闭**（`prog | head -1`） | **rc=0**（`WriteFile` 失败被忽略，继续跑完 1 万行） | rc=0 | **rc=141**（SIGPIPE） | rc=141 | **平台差异**：Windows 无 SIGPIPE，Unix 有 |
| **`args()`**（参数 `"a b" "" "中文" 'x"y'`） | 3 个：空串**丢弃**、中文→`??`、`x"y`→`x\y` | 注意：qlmc 更短 | 4 个：空串保留、UTF-8 原样、引号原样 | 同 | **平台差异**：PE 两侧都走 `GetCommandLineA`（ANSI）+ 手写切分；两个编译器在 PE 上**一致** |
| **UTF-8 输出到 Windows 真控制台（代码页）** | 未验证 | 未验证 | n/a | n/a | **未验证**：本机 wine 无头、无真控制台，无法判"代码页 936/1252 下是否变 `?`"；重定向路径已证明字节原样 |

## 三、真分叉明细

### D-298-01（最重要，静默）`qlmc → ELF` 的 `now_ns()` 纪元与其余三格不一致

- **现象**：同一份 `print(now_ns() > 1000000000)`：

| | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF |
|---|---|---|---|---|
| 输出 | `true` | `true` | `true` | **`false`** |

  原始值：其余三格 ~1.88e12 ns，qlmc ELF ~2.1e6 ns（≈2 ms）。
- **根因**：`_gen_now_elf`（v4.224 性能优化）用 `rdtsc + 一次性校准`：
  bss 里存 `scale` 与 **`base` = 首次调用时的 TSC**，返回
  `(tsc - base) * scale >> 32` —— 即**进程内相对首次调用**；而
  stage-0 ELF 是 `clock_gettime(CLOCK_MONOTONIC)`（开机起）、两个 PE 是 QPC
  （开机起）。于是同一编译器的 PE 与 ELF 自己都不一致，且 qlmc ELF
  **跨进程不可比**。
- **最小复现**：`build/scout-plat/probes/clk_epoch.qma`（第 5 条布尔）。
- **建议修法**（下一版）：校准阶段本来就读了 `clock_gettime` 的 `t0`
  （`_gen_now_elf` 的校准流程里已有），把 **`t0_ns` 存进 bss**，返回值改成
  `t0_ns + (tsc - base)*scale>>32` —— 一次加常量，**既保持 rdtsc 的 12 ms/1M
  速度，又与 stage-0 ELF 同纪元**、恢复跨进程可比。只需改 ELF 运行库例程，
  不动 IR。
- **严重度**：高（静默错值；任何把 `now_ns` 当时间戳/跨进程比较/日志时间基
  的程序在 qlmc ELF 上都错 6 个数量级）。

### D-298-02（响亮）fail-fast 退出码：qlmc PE 用 9/10，其余三格用 1

- `read_text(不存在的文件)`：q-PE rc=**9**，s0-PE / 两侧 ELF rc=1；
- `write_text(打开失败)`：q-PE rc=**10**，其余 rc=1。
- 根因：qlmc PE 的 `CreateFileA` 失败走 `_net_fail_if_neg1(fc, hp, 9/10)`
  （网络内建那套"每步一个自定义退出码"），而 qlmc 自己的 ELF 实现是
  `exit(1)`。**同一编译器的 PE/ELF 自相矛盾**，也让差分门禁只能比 stdout。
- 严重度：中低（失败不静默，但退出码是脚本契约；CI 已有先例：v4.262 把
  `tcp_connect` 的 2/3/4… 统一回 1，这一批尚未收）。
- 最小复现：`fs_read_missing.qma` / `fs_write_fail.qma`。

## 四、平台差异（每侧两编译器一致，建议只记录/文档化）

| # | 项 | PE | ELF | 说明 |
|---|---|---|---|---|
| P-1 | `read_text` > 4 MiB | 全读 | **静默截断到 4194304** | 文档 §7.4 写"1 MiB 两侧一致"已过期 |
| P-2 | `file_size`(目录) | `-1` | `INT64_MAX` | ext4 `lseek(SEEK_END)` vs `CreateFileA` 拒绝目录 |
| P-3 | 非 ASCII 路径 | ANSI 代码页改写文件名（mojibake 落盘） | UTF-8 原样 | **唯一带静默后果的平台差异**：跨平台互操作时 `file_exists` 对真文件返回 0（见下「⚠ 静默后果」） |
| P-4 | 线程栈 | 16 MB（v4.293） | stage-0 512 KB / qlmc 1 MB | 工作线程深递归 ~6500 层即 SIGSEGV（ELF） |
| P-5 | stdout 管道提前关闭 | rc=0（忽略写失败） | rc=141（SIGPIPE） | Windows 无 SIGPIPE |
| P-6 | `args()` 编码/切分 | ANSI、空串丢弃、引号剥离 | UTF-8、空串保留、引号原样 | 两编译器在各自平台内一致 |
| P-7 | ~~`cores()`~~ / ~~`sleep_ms` 负数/大正数~~ / ~~`tcp_connect` 失败~~ | — | — | 这些已在 v4.264/266/270/262 收掉，本轮复测全部 ✅ |

### ⚠ 平台差异里唯一带**静默后果**的：跨平台 UTF-8 文件名互操作

其余平台差异要么响亮（SIGSEGV / rc=141 / 退出码不同）、要么是"值不同但
自洽"（`file_size(目录)`、`args()` 编码）。**只有 P-3 会让程序"走错分支"**：

- 文件由 Linux（UTF-8 名 `中文名.txt`）创建，**文件确实在**；
- 同一份源码在 Windows PE 上：`file_exists("…/中文名.txt")` **静默返回 0**，
  `file_size` 返回 `-1`，随后 `read_text` fail-fast；
- 也就是说：**"文件明明在，`file_exists` 说没有"** —— 调用方会走
  "文件不存在"的分支（建默认配置、返回 404、重新生成文件……），
  而不是报错。这是"平台差异但有静默后果"，比"路径被改写"严重一档。
- 根因：PE 两侧的 `CreateFileA` 按 **ANSI 代码页**解释 UTF-8 字节，
  文件名被静默改写（落盘 mojibake）；ELF 按 UTF-8 原样。
- **建议**：写进 `02-language.md` 的 gotchas（"非 ASCII 路径在 Windows 上
  语义不同；跨平台数据交换请用 ASCII 路径"），并考虑后续用 `CreateFileW`
  + 宽字符全链路（独立一版）。

## 五、附：顺带修掉的一个「明显一行 bug」（其余只报不修）

**stage-0 ELF 编译期崩溃：函数内含 `spawn`/`thread_start` 且被内联时**

```
AssertionError: _map_ins 缺少指令形态：spawn_child（内联会静默重命名错误）
```

- **触发**：ELF 后端把子线程起点降级成 `spawn_child <trampoline>` 指令；
  内联器的 `_map_ins` 没有这个形态。只要**含 spawn_child 的函数**进入内联
  候选就炸。触发条件窄但常见：**单调用点**的包装函数（多调用点时内联器会因
  `big and counts>1` 拒绝，所以既有夹具一直没踩到）。
- **最小复现**：`tests/selfhost/s97_nested_spawn.qma`（修前 stage-0 ELF 必崩，
  PE 与 qlmc 正常；qlmc PE/ELF 都正常）。
- **定性**：**既有缺陷，不是回归** —— 已实测 v4.254 的 stage-0 同样崩
  （`git archive a8c0d14:tools/stage0` 复跑），也解释了 v4.254 侦察时
  `c8_spawn_nested`（3 个调用点 → 不内联）为什么四格通过。
- **修法（一行）**：`_map_ins` 补 `spawn_child` 形态 —— 操作数是函数名标签，
  内联平移时原样穿过。已加夹具 `s97_nested_spawn` 并注册进 `CASES`
  （自动进入 PE 差分的 `qlmc_test` 与 ELF 差分的 `elf_diff`）。
- **回归**：修后 `s97_nested_spawn` 四格 rc=0 全一致；`s19_spawn` / `s51_fs` /
  `s67_thread_elf` / `s87_sleep_negative` / `s97_nested_spawn` 五个夹具 × 4 格
  = 20 格全 OK（`diff_sweep`）。

### 为什么既有夹具一直没踩到：**"单调用点才触发"是形状覆盖不足**

这条与 **v4.269 的「两连 `parfor` 归约翻倍」是同一族缺陷**：那条要求
"两个 `parfor` 相邻、中间**没有** `print`"，而既有夹具恰好都在两次归约之间
打了 `print`（或只有单个 parfor）—— 形状差一点，坏调度就永远不出现。
本条同理：内联器的拒绝条件是 `big and counts>1`（**多调用点**不内联），
而既有 spawn 夹具（`s19_spawn` / `c8_spawn_nested`）都调用了包装函数 ≥2 次，
于是"多调用点"这个形状把 bug 挡住了；**单调用点**（更常见的写法：
`let h = spawn work(n); return join(h) + 1` 只写一次）才触雷。

**教训**：`v4.298` 的 `s97_nested_spawn` 就是按"单调用点"这一维补的形状；
以后新增"内联/调度相关"夹具时，**同一语义至少要有"单调用点"和"多调用点"
两个形状**（同理：`parfor` 要有"相邻无 print"和"中间有 print"两种）。
这类缺陷的共同点是**触发条件依赖夹具形状而不是源码语义**，只测一种形状的
夹具会制造"已覆盖"的错觉。

## 六、复现命令

```bash
cd <repo>
# 冷编 qlmc（本机 ~5 分钟）
QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \
    --target win -o build/impl/qlmc.exe
cp build/impl/qlmc.exe build/qlmc.exe

# 四格矩阵（18 探针 × 4 格，约 30 s）
python3 tools/dev/diff_sweep.py --dir build/scout-plat/probes --qlmc build/qlmc.exe

# 带参数 / 分离 stdout-stderr 的手工格
bash build/scout-plat/manual4.sh build/scout-plat/probes/io_args.qma io_args "a b" "" "中文" 'x"y'

# 需要外部状态/侧信道的项（中文落盘名、跨平台互操作、管道关闭、深递归、
# now_ns 原始值、now_ns 开销、now_cycle 跨进程）：
#   build/scout-plat/manual/ 下的同名脚本与 .txt 记录（本轮生成）
```

## 七、未验证 / 下一版建议

- **未验证**：UTF-8 输出到 **Windows 真控制台**（代码页 936/1252）是否变
  `?`——wine 无头、无控制台句柄，无法判。重定向路径已证明是原样字节。
- **未验证**：真实 `EACCES`（root 环境无法构造；用 `/proc` 只读替代）。
- **建议下一版优先级**：
  1. **D-298-01**（`qlmc ELF now_ns` 纪元，静默、修法已给出、改动小）；
  2. D-298-02（qlmc PE fail-fast 退出码 9/10 → 统一 1，与 v4.262 同一批）；
  3. P-1 的文档更正（`read_text` 4 MiB / PE 无上限）；
  4. P-3/P-4/P-5 属平台语义，建议**文档化**而非修改（改 Windows ANSI 路径
     要 `CreateFileW` + 宽字符全链路，是独立一版；ELF 线程栈加大有内存代价）。
