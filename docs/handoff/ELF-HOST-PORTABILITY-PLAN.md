# qlmc 自身宿主层可移植性（Linux 原生 ELF，去 Wine）—— 方案与实测

> 基线：worktree `/root/Quelmara/wt-host`，分支 `host`，HEAD `de0ddc0`，VERSION `5.13.0`。
> 行号除另注外均指 `bootstrap/qlmc/qlmc.qma`（33,170 行 / 716 个函数）。
> 范围：**让 qlmc 自己被编成 x86-64 ELF 并在 Linux 上跑通「读源文件 → 编译 → 写产物 → 退出」**。
> §0–§7 是**方案**（写于 `de0ddc0`）：当时未改一行实现代码、未冷编、未动 `VERSION` /
> `tools/stage0/qlm_cli.py` 的版本常量。**M1 的实施与实测结果见 §8**（2026-12-13 落地）。
> 与 `handoff/P4-A64-EMISSION-PLAN.md` §1.6 的关系：那篇把这条列成 A64 的"隐藏前置"但只点了文件 I/O；
> 本文补全清单，并给出成本。

---

## 0. 一页结论

| 问题 | 结论 | 关键证据 |
|---|---|---|
| qlmc 今天能编出 ELF 版的自己吗 | **不能。第 43 号 IAT 槽（`GetCurrentProcess`）就 fail-fast**，也就是第一个撞墙的是 `_die`，**不是文件 I/O** | 实测见 §1；`_die` :2222、`_fail_iat_on_elf` :17269、门禁 :18108-18125 |
| 不可移植点有多少 | **3 类 / 10 个调用点 / 3 个源码函数**（外加只服务它们的 2 个辅助函数）；另有 **8 处 `@ffi` 声明** | §2 总表 |
| 内存 / 时间 / 控制台 / 线程要不要改 | **不要**。这四类 qlmc 自己的 ELF 运行库**早已具备**（v3.94–v4.323），`tests/elf_diff.py` 已经在 CI 里跑 127 例（qlmc 自身不用网络） | :30286、:29204、:32961-33014、:19108、docs/06-status.md:68 |
| 最小可用要改几个点 | **4 个**：`_die`（新增 1 个内部内建）+ `_read_text` / `write_file` / `_args`（各 1 行，复用现成内建） | §3.2-§3.4 |
| 人日 | **最小可用 4–7 人日（中位 5）**；含 `-j` 并行 + 自举门禁的完整版 **5.5–10 人日（中位 7.5）** | §3.6 |
| 有没有更省的路 | 有替代路线，**均不推荐**：继续 Wine（0 人日，但外部依赖 & 挡 A64）；一次性本地 patch（~2 人日，但把源码分成两份 = 毁掉自举判据）；详见 §4 | §4 |
| 推荐 | **方案 A：1 个内部内建 + 3 处一行改写**；先 `-j1` 打通，再补 `-jN` | §3 / §4.5 |
| 最大风险 | ① 第一个 ELF qlmc 由谁产出（stage-0 ELF 后端能否吃下 qlmc 自身）② ELF 侧自举不动点 / `-j` 确定性 ③ 8 MB 主栈 + 语义差异（`exit_group`、错误码、`args` 类型） | §5 |

**一句话**：`@ffi` 是唯一的硬墙，而墙很薄——**10 个调用点里 7 个是"qlmc 自己读写文件"，2 个是"退出"，1 个是"取命令行"**；
文件/退出/命令行这三件事 qlmc 的 ELF 后端**全都会**（`_bi_read_text_elf` / `OP_EXIT` / `_qlm_args_elf`），
只是 qlmc 自己的源码没走它们，而是绕去 Win32 了。真正的工作量在"证明它能自举"，不在"改多少行"。

---

## 1. 实测：今天编不出 ELF 版的自己

用 HEAD 源码的 stage-2（`wt-bl2/build/qlmc.exe`，PE，`wine` 跑）：

```bash
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target elf -j 1 -o /tmp/qlmc_self_elf
# qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 43 = ）
#  这通常意味着某个内建缺少 `if fc.target == 1` 的 ELF 分支。
# rc=2，无产物
```

槽号可解码：`I_USER = 38`（:5695），用户 `@ffi` 槽 = `I_USER + nlocals`（:9493）；
43 − 38 = 5 → **第 6 个 `@ffi` 声明 = `_GetCurrentProcess`（:2203）**，它唯一的调用点在
`_die`（:2223）。函数按源码序编译，`_die` 在 :2222，早于 :31590 的 `_read_text`，
所以 `-j1` 下**第一次失败落在 `_die` 上**（下标更小的函数都不含 `@ffi` 调用）。

（对照：同一个二进制的 ELF 后端本身是好的——`wine build/qlmc.exe build tests/selfhost/s1_basics.qma --target elf`
产出 6,803 B 的 `ELF 64-bit LSB executable, x86-64, statically linked`，可直接执行。）

这条实测同时修正了 `P4-A64-EMISSION-PLAN.md:118` 的三处口径：

- 那里写"6 个调用点在 `_read_text` / `write_file`（:31591、:31599、:31603、:31609、:31623、:31627）"——
  **漏了 `_GetFileSize`（:31596），实际是 7 个**；
- 那里只列了文件 I/O，**漏了 `_die`（:2223）和 `_args`（:32016）**，而 `_die` 才是第一个撞墙的。
- "41 处 `@ffi`"是 grep 命中数（含注释/字符串）；**真声明只有 8 处**，调用点 10 个。

---

## 2. 不可移植点全量分类

### 2.1 总表

| 类别 | 调用点 | 行号 | 所在函数 | 复用它自己的 ELF 路径？ |
|---|---:|---|---|---|
| 文件 I/O | 7 | 31591、31596、31599、31603、31609、31623、31627 | `_read_text`(:31590) / `write_file`(:31608) | ✅ 现成：`_bi_read_text_elf`(:25852) / `_bi_write_text_elf`(:26836) |
| 进程退出 | 2 | 2223（同一行的两个调用） | `_die`(:2222) | ✅ 现成：`OP_EXIT` 的 ELF 分支(:17708-17715) |
| 命令行 | 1 | 32016 | `_args`(:32015) | ✅ 现成：`ARGS_PRELUDE_ELF`(:31934) + `_bi_argc_elf`(:26494) / `_bi_argv_at_elf`(:26508)（内建 `_qlm_argc`/`_qlm_argv_at`） |
| **合计** | **10** | — | **3 个函数** | — |

另有 **8 处 `@ffi` 声明**（不直接 fail，但每个都占一个 IAT 槽，且是上面 10 个调用的来源）：

| # | 声明 | 行 | 槽 | 用途 | 处置 |
|---|---|---:|---|---|---|
| 1 | `_CreateFileA` | 58-60 | 38 | 读/写文件 | 随 P2/P3 一起删 |
| 2 | `_WriteFile` | 62-63 | 39 | 写文件 | 删 |
| 3 | `_CloseHandle` | 65-66 | 40 | 关句柄 | 删 |
| 4 | `_GetFileSize` | 68-69 | 41 | 读文件 | 删 |
| 5 | `_ReadFile` | 71-72 | 42 | 读文件 | 删 |
| 6 | `_GetCurrentProcess` | 2203-2204 | 43 | 退出 | **保留**（PE 侧 `_die` 还要用） |
| 7 | `_TerminateProcess` | 2206-2207 | 44 | 退出 | **保留**（同上） |
| 8 | `_GetCommandLineA` | 31884-31885 | 45 | 取命令行 | 随 P4 一起删 |

> 说明：`ARGS_PRELUDE`（:31916，PE 用）里还内嵌了一条 `@ffi("kernel32.dll","GetCommandLineA")`，
> 但它只在 `_cur_target() == 0` 时 lex 进 token 流（:31947-31951），ELF 目标上走
> `ARGS_PRELUDE_ELF`（:31934，无 `@ffi`），**不构成 ELF 阻塞**。

### 2.2 文件 I/O（7 个调用点，2 个函数）

`_read_text`（:31590-31606）4 个：`_CreateFileA`(:31591)、`_GetFileSize`(:31596)、`_ReadFile`(:31599)、`_CloseHandle`(:31603)；
`write_file`（:31608-31629）3 个：`_CreateFileA`(:31609)、`_WriteFile`(:31623)、`_CloseHandle`(:31627)。
调用方只有 3 处：`_read_text` 在 :32687 / :32776，`write_file` 在 :33165。

**这两件事 qlmc 本来就会做 ELF 版**：`read_text` / `write_text` 是公开内建，
PE 走 `CreateFileA/ReadFile/WriteFile/CloseHandle`（:25930、:26213），ELF 走
`openat(257) / lseek(8) / read(0) / write(1) / close(3)`（:25852、:26836），
并且 `tests/elf_diff.py` 已在 CI 里对 127 例做过差分（docs/06-status.md:68）。
**不需要去 `tools/stage0/qlm_native.py` 抄**（那边的 POSIX 实现在 :4112、:4235、:8832、:8926，语义与 qlmc 的 ELF 版一致）。

> **已实测（2026-12-13）**：`write_text` → `read_text` → `file_exists` 三件套在 ELF 上端到端可用——
> 同一份夹具分别由 `stage-0 --target native` 与 `qlmc --target elf`（PE/Wine 跑）编译，都输出
> `12 / hello-rw-123 / 1`、rc=0。即 P2/P3 要复用的那条路不是纸面推断。

### 2.3 进程退出（2 个调用点，1 个函数）

`_die`（:2222-2225）= `_TerminateProcess(_GetCurrentProcess(), code)` + `exit(code)` 兜底；
`:2223` 一行两个 `@ffi` 调用。**全仓 136 个 `_die(...)` 调用点（另有函数定义 1 处）**，
所以修这一个函数收益最大。

为什么不能简单改成 `exit(code)`：PE 上 `exit` = `ExitProcess`，会走 loader 关闭流程；
:2209-2221 记录 v2.85 的实测——从深层解析/lowering 调 `ExitProcess` 会 AV/自旋（rc=124），
所以必须保留 `TerminateProcess` 这条 PE 路径。

### 2.4 命令行（1 个调用点 + 3 个辅助）

`_args`（:32015-32059）在 :32016 调 `_cmdline()`（`:31884` 声明的 `GetCommandLineA`），
另有 `_strlen_c`(:32001)、`_is_blank`(:31887)、手写切分循环(:32022-32057)。
调用方只有 :32546（`main`）。

qlmc 的 ELF 参数通道**已经完整存在**，只是走的是"预置源码注入"：
`_bi_argc_elf`(:26494) / `_bi_argv_at_elf`(:26508)（内建 `_qlm_argc`/`_qlm_argv_at`）、入口把 `argc/argv` 存进 bss(:28985/:28996)、
`ARGS_PRELUDE_ELF`(:31934)、注入点 `_prepend_args_prelude`(:31943) 与触发 `_toks_use_args`(:31978)，
降级 `_bi_lower_args`(:22856) / `_bi_args`(:22300)。也就是说：**只要 qlmc 自己的源码调用语言内建 `args()`，
ELF 侧自动走这条现成路**。

### 2.5 已经可移植、**不要动**的部分（负面证据）

这一节是本文最重要的"省下来的人日"：这些类别看起来像"宿主层"，实际都已经双后端。

| 类别 | 现状 | 证据 |
|---|---|---|
| 内存 `mem_alloc` | `_gen_alloc` 内部按 `ctx.target` 分叉：PE `VirtualAlloc` / ELF `mmap(9)` | :30286、:30470-30520；`mem_alloc` 降级 :22890 |
| 时间 `now_ns` | `_bi_now_ns_pe`(QPC) / `_bi_now_ns_elf`(clock_gettime) 在降级处分派 | :22519-22521、:21989、:22060、:29204；qlmc 自用 4 处（:32545、:33031、:33064、:33166） |
| 控制台 `print`/`eprint` | 入口按 `tgt` 选 `_gen_print_str_elf`/`_gen_print_i64_elf`/`_gen_eprint_str_elf` | :32961-33014、:29005、:29479、:29519 |
| 线程 `spawn`/`join` | `_gen_spawn`/`_gen_join` 内部 `ctx.target == 1` → ELF `clone` 蹦床 | :18828-18834、:19108、:19056；qlmc 自用 :33054、:33060 |
| 文件存在 `file_exists` | `_bi_lower_file_exists` 有 ELF `access(21)` 分支 | :23197-23218；qlmc 自用 :31675、:32683 |
| 容器 | `build_elf` 已自成一路 | :31404；主流程 :33153-33157 |
| 字符串/`to_int`/f64 | 纯机器码或 `ctx.target` 内部已分叉 | :20274-20306（`to_int` 失败的 ELF 分支）等 |

结论：**除 §2.1 的 10 个 `@ffi` 调用，qlmc 自己的源码在 x86-64 ELF 上没有别的宿主依赖**
（`std` 依赖也干净：qlmc 只 `import std.core` / `std.mem`（:51-52），这两个模块没有 `import`、也没有 `@ffi`）。

---

## 3. 最小可用（M1）：改动点 + 人日

**M1 定义**（按任务口径）：qlmc 被编成 x86-64 ELF、在 Linux 上**不经 Wine** 跑完
`build <src> --target elf -o <out>`，读源文件 → 编译 → 写产物 → 退出。
**不要求**：`-jN` 线程、网络、TLS、`--target pe` 的运行时（PE 产物仍由 PE 版 qlmc 负责）。

### 3.1 方案 A（推荐）：1 个内部内建 + 3 处一行改写

| 点 | 现在 | 改成 | 复用 |
|---|---|---|---|
| **P1 `_die`**（:2222-2225） | `_TerminateProcess(_GetCurrentProcess(), code)`（:2223）+ `exit(code)` | 函数体改成 `_qlm_die(code)`；新增**内部内建** `_qlm_die`：`if fc.target == 1 → OP_EXIT`（:17708 已是 `exit_group(231)`），否则发原来的两条 `CALLIAT`（槽 43/44，绑定 :2203/:2206 两条声明）+ `OP_EXIT` 兜底 | `OP_EXIT` 的 ELF 分支现成；PE 路径与今天逐指令等价 |
| **P2 `_read_text`**（:31590-31606） | 4 个 Win32 调用 | 函数体一行：`return read_text(path)` | `_lower_fs_builtin`(:26485-26486) → `_bi_read_text_dispatch`(:25822) → `_bi_read_text_elf`(:25852) / `_bi_read_text`(:25930) |
| **P3 `write_file`**（:31608-31629） | 3 个 Win32 调用 + 手写拷贝循环(:31617-31621) | 函数体一行：`return write_text(path, str_from_bytes(buf))` | `write_text` 内建(:26478-26481)、ELF 实现 :26836、`str_from_bytes`(:23565, 纯机器码) |
| **P4 `_args`**（:32015-32059） | `GetCommandLineA` + 手写切分 | 签名改 `-> []str`，函数体一行：`return args()` | `args` 内建(:22417/:22856) + 预置注入(:32694) + `ARGS_PRELUDE_ELF`(:31934) |
| **P5 收尾** | 8 条 `@ffi` 声明 + `cstr` 用法 | 删掉文件 I/O 的 5 条（:58-72）与命令行 1 条（:31884-31885）；删 `_strlen_c`/`_is_blank`；**保留** :2203-2207 两条（P1 的 PE 路径要用，槽号 43/44 固定） | — |

**为什么 P1 非要新内建**：语言没有条件编译，qlmc 自己的源码里**无法**按目标"只编一个分支"。
`if target_os() == 1 { exit(code) } else { ... }` 不行——`target_os()` 只是 `OP_CONST`(:26294)，
`_opt` 的 pass 表(:13825-14033)里**没有常量分支删除**（只有 JCMP→JCMPI 的立即数折叠 :13944-13958），
**两个分支的 CALLIAT 都会发射**，照样撞 :18108 的门禁。
所以"按目标选代码"必须发生在**降级期**，即 `fc.target` 分支——也就是 `_bi_*` 内建的老套路
（:22575-22581 记录了这个模式的由来，也记录了"为什么必须抽成独立函数"）。

**P1 的 PE 兼容性**：新内建在 `fc.target == 0` 时发出的 IR 与今天 `_die` 的 IR 完全同形
（`CALLIAT 43` → `ARG` → `CALLIAT 44` → `OP_EXIT`），所以 PE 侧行为不变。
代价是引入一个**隐式耦合**：槽 43/44 由 :2203/:2206 的声明顺序决定。
缓解：在 `_bi_host_die` 里按名字查 `_TerminateProcess` / `_GetCurrentProcess` 的 `nlocals` 再拼槽号
（:9493 同款算法），或加一条断言门禁（可选）。

**改动量**：`qlmc.qma` 约 **−105 / +55 行**（删 5 条声明、3 个函数体、2 个辅助函数；加 1 个内建）。
**门禁要同步**：`tools/dev/check_builtin_arity.py` 的名字集合（新内建必须同时进
`_lower_builtin` 分派与 `_builtin_arity` 表，否则该门禁 FAIL——见该脚本头注释判据 1/2/3）。

### 3.2 方案 A'（保 PE 侧诊断字节）：多 2 个内建、+0.5–1 人日

方案 A 的 P2/P3 直接调公开内建，会让 qlmc 自己的 I/O 失败诊断从
`qlmc: 打不开源文件 <p>` + `rc=2`（:31593-31594）变成
`quelmara: read_text() failed (fail-fast)` + `rc=1`（保留串 :2405-2406，ELF/PE 同款）。
主源文件缺文件这一路已被 `file_exists` 预检（:32683）挡住，只剩"权限/IO 错误"才会看到差别，
所以**建议先用 A**；若要求 qlmc 的 stderr/rc 契约逐字节不变，再加
`_qlm_read_file` / `_qlm_write_file` 两个内部内建，按 `fc.target` 派到
`_bi_read_text`(:25930) / `_bi_read_text_elf`(:25852) 与 `_bi_write_text`(:26213) / `_bi_write_text_elf`(:26836)——
这两组函数签名已经完全对齐，各约 8 行，不产生任何新机器码。

### 3.3 P3 的一个副作用（可接受）

`str_from_bytes` 会**整份拷贝**产物映像（stage-2 PE 1,158,656 B → 多 1.1 MB 瞬时堆；ELF 同量级），
换来"不新写一个 `write_file` 机器码例程"。若在意，可加 `_qlm_write_bytes(path, ptr, n)` 内建省掉拷贝（+0.5 人日）。
`write_file` 的返回值（0）与写入字节数不同，但唯一调用点 :33165 忽略返回值。

### 3.4 P4 的两个细节

1. **类型从 `vec[str]` 变 `[]str`**：`args()` 的公开语义是切片（:10151-10156 有专门特判）。
   唯一调用点 `main`（:32546）只用 `len(a)` / `a[i]`，切片都支持。
2. **注入是自洽的**：qlmc 自己源码里出现 `args()` 后，编 qlmc 时 `_toks_use_args`(:31978) 命中、
   注入 `ARGS_PRELUDE_ELF`；QLMC-ELF 再编自己时同样命中。PE 目标仍注入 `ARGS_PRELUDE`（:31916）。
   注意预置函数必须**排在主文件 token 之前**（:31943-31970 已如此），且 import 模块的 token 流不参与注入
   （现状如此；qlmc 只 import `std.core`/`std.mem`，它们不调用 `args()`）。

### 3.5 其它已确认不需要改的点

- 路径分隔符：`_dir_of`(:31689)、`_dir_up`(:31637)、`_base_name`(:32071) 都同时认 `/` 与 `\`。
- 默认输出名 `build/qlmc_out.exe`（:32561）：只是名字难看；要改就 2 行（`tgt==1` 时改后缀），**不算必需**。
- 产物执行位：编译器不设 `+x`（今天 Wine 下也不设），`tests/elf_diff.py:129` 负责 `chmod 755`。
- `build_rdata`(:30870-30934) 在 ELF 上仍会无条件生成 IAT 字符串块（几十字节冗余），无害；
  真要清可以顺手做，但不属于可移植性阻塞。

### 3.6 人日拆解（一名熟悉本后端的工程师，含自测）

| # | 工作项 | 人日 |
|---|---|---:|
| A1 | `_qlm_die` 内建（降级分派 + `_bi_host_die` + arity 表 + 416 槽复核） | 0.5 |
| A2 | P2/P3/P4 三处改写 + 删 `@ffi`/`cstr`/死函数 | 0.5 |
| A3 | 门禁同步（`check_builtin_arity.py`）、`check_frame_slots.py` 过 | 0.25 |
| B1 | **第一个 ELF qlmc**：stage-0 `--target native` 直接编 qlmc（不靠 Wine）；若 stage-0 ELF 后端有缺口则改走"stage-1 PE(Wine) → `--target elf`" | 0.5–2 |
| C1 | ELF qlmc 跑通 selfhost 夹具，产物与 PE 版 qlmc 的 ELF 产物**逐字节**比对 | 0.5–1 |
| C2 | 运行时缺陷修复（mmap/alloc、`exit_group`、i64 格式化、argv、栈）——**不确定项** | 1–2 |
| C3 | ELF 侧自举：QLMC-ELF 编自己 → stage2/stage3 逐字节 | 0.5–1 |
| D1 | `tests/bootstrap_test.py` 加 `--target elf`（或新脚本）+ CI 接线 | 0.5–1 |
| D2 | PE 回归：`qlmc_test.py` / `qlmc_coverage.py` / `bootstrap_test.py --strict` / `elf_diff.py` | 0.25 |
| D3 | 文档 + CHANGELOG + 判据落地 | 0.25–0.5 |
| | **最小可用合计（A1-A3 + B1 + C1-C2 + D2-D3）** | **4–7（中位 5）** |
| | **完整版再加 C3 + D1 + `-jN` 线程验证** | **5.5–10（中位 7.5）** |

对照：`P4-A64-EMISSION-PLAN.md` 的 44–68 人日里，这一项只按 **2–3 人日**算进 A64-4a
（该文 §5.1 的注：*"A64-4a 的 8–12 里含 4a-1「qlmc 自编 x86-64 ELF」"*）。
按上表应改成 **4–7（最小）/ 5.5–10（完整）**，所以 A64 总盘子相对 44–68 的增量是
**+1~+5（最小口径）/ +2.5~+8（完整口径）**，即 **约 45–73 / 47–76 人日**——量级上仍是"几十人日"，不是"一周能顺手做掉"的事。

---

## 4. 能不能不做？有没有更省的路

### 4.1 现状：保留 PE + Wine（0 人日）

- 事实：`tests/bootstrap_test.py:36-48` 在 Linux 上强制 `wine`；`tests/elf_diff.py:22` 明说"qlmc 本身只有 PE 产物"。
- 好处：0 成本，今天就能用。
- 代价：① Wine 是**外部依赖**，与"全链路自写"的目标直接冲突；② **挡 A64**——A64 版 qlmc 是 ELF，
  Wine 跑不了 A64 ELF；而 A64 qlmc 自己也要读写文件，`@ffi` 在 A64 上同样无处解析
  （`@ffi` 的 IAT 只有 PE 有：:17269、:18108-18125；stage-0 侧同样在声明期拒绝：
  `tools/stage0/qlm_native.py:12145-12153`）。所以"不做"等于"放弃 A64 自举"。

### 4.2 只做一个 Linux 专用最小 driver（像 stage-0 的 `qlm_cli.py`）

- stage-0 的 driver 是 Python（`tools/stage0/qlm_cli.py`），它**已经**能在 Linux 上编 ELF/A64。
- 但它不是 qlmc。用它替代 = 自举链里没有 qlmc，与"A64 版 qlmc 自举"的目标无关。
- 语言层面也做不出"把 qlmc 的编译核心链接进一个小 driver"：qlmc 的 `-lib` 模式（:32563-32567）
  只产出一个入口桩 PE，**没有链接器**。
- 结论：不成立。

### 4.3 一次性本地 patch（~2 人日）

- 做法：复制一份 `qlmc.qma`，把 `@ffi` 换掉，只用来产出第一个 ELF/A64 qlmc；主线的 PE+Wine 管线不动。
- 代价：**源码分成两份**。ELF qlmc 编自己时编的是 patched 源码，产物与主线 qlmc 不是同一个程序，
  "stage-2 == stage-3"这类不动点判据失去意义；两份源码必然漂移。
- 结论：省 1–2 人日，换来长期双源，**不推荐**。

### 4.4 在后端做 Win32→ELF thunk（5–8 人日）

- 做法：`build_elf` 里给白名单符号（CreateFileA/ReadFile/WriteFile/GetFileSize/CloseHandle/
  GetCurrentProcess/TerminateProcess/GetCommandLineA）生成 x86-64 桩，把 Win64 调用约定桥到 syscall。
- 好处：qlmc 源码一行不改，PE 产物字节不变。
- 代价：比方案 A 多 3–5 人日；`GetCommandLineA` 需要在启动时把 `argv[]` 拼成一条命令行（要分配 + 拷贝），
  是这堆桩里最脏的一个；而且它是**永久兼容层**，A64 上还得再做一套。
- 结论：不推荐。

### 4.5 推荐

**方案 A**，理由按权重：

1. **改的是"接线"不是"能力"**：三件事的 ELF 实现全都在（§2.5），差的只是 qlmc 自己的源码没调用它们；
2. **爆炸半径最小**：只碰 3 个函数 + 1 个内建，PE 路径行为不变，`build_rdata`/容器/发射器一行不动；
3. **对 A64 是同一笔投资**：A64 上要的也是"用内建而不是 `@ffi`"，这份改动在 A64 上原样成立；
4. **判据清晰**：`stage-0 --target native` 一次编过 + ELF qlmc 编自己逐字节不动点，两条就能证明"不靠 Wine"。

需要说清边界：**去 Wine ≠ 去 Python**。改完后 `tools/stage0`（Python）仍会出现一次——它是引导种子，
与 Rust/Go 的 bootstrap 同构，不在**运行时链**上；而 Wine 会从整条链里消失。
若要求"连种子也不能是 Python"，那是另一个量级的工程（得先有能自举的 stage-0），不在本文范围。

先做 **`-j1` 的 M1**（4–7 人日），把 `-jN`（ELF `clone` 线程）留到第二阶段：
它不影响"能跑"，只会影响"编得多快"，而 ELF 线程栈/`clone` 是另一类风险（§5 风险 2）。

---

## 5. 最大风险三点

### 风险 1：**第一个 ELF qlmc 由谁产出**——决定"彻底去 Wine"成不成立

- 现状：stage-0 的 ELF 后端对 `@ffi` 是**声明期硬失败**（`tools/stage0/qlm_native.py:12145-12153`），
  所以今天连"stage-0 直接编 ELF 版 qlmc"都做不到。改完 P1–P5 后理论上可以：
  `python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target native`。
- 不确定：stage-0 的 ELF 后端从未编过 **qlmc 自身**这种体量/形状（`spawn`、单调用点内联、
  f64 栈槽、700+ 函数）。已知它有过"含 `spawn_child` 的函数被内联时断言失败"一类缺陷
  （`docs/06-status.md:9926-9935` 记录，v4.298 已修）。
- **已实测（部分消解）**：stage-0 `--target native` 能编并跑通 spawn 形状的夹具——
  `s19_spawn`（17,063 B，rc=0）与 `s97_nested_spawn`（10,851 B，rc=0），
  即"ELF 后端遇 spawn/嵌套 spawn 就断言失败"这条已知坑不再是黑盒。剩下的未知只在**体量**（33k 行）。
- 退路：先走 `stage-1 PE(Wine)` → `--target elf` 产出第一个 ELF qlmc（这一步今天就能做，只是产物不能自举）；
  等 ELF qlmc 能自举后，再回头要求 stage-0 直出。
- **判据**：`stage-0 --target native` 的产物能编 `tests/selfhost/s1_basics.qma` 且 stdout/rc 与 PE 版一致；
  做不到就明确记"仍需 Wine 产第一个 ELF qlmc"，不要含糊。

### 风险 2：**ELF 侧自举不动点 / `-j` 确定性**

- 自举判据是 `stage-2 == stage-3` 逐字节（`tests/bootstrap_test.py:3-8`、:197-230），
  不是"能编出来"。PE 侧的 `-j1` vs `-jN` 差 5 字节问题刚在 v4.323 收口
  （`tests/bootstrap_test.py:10-16`、:211-230），ELF 侧**从未验证过**。
- ELF 线程路径本身有历史包袱：`_cs_index`(:6903-6918) 记录"ELF 下 RSI/RDI 不进变量池，
  否则 `spawn`/`join` SIGSEGV"，且子线程栈在 PE 是 16 MB（`CreateThread` 显式值）、
  ELF 侧"6400 层"（`docs/06-status.md:9936`）。
- 缓解：M1 只要求 `-j1` 自举；`-j auto` 作为 M2 的硬门禁（照 PE 侧 `[3.5]` 的写法：
  `-j1` 产物 == `-j auto` 产物）。**不要**为了跑通先偷偷写死 `-j1` 就算完——那正是
  v4.305–v4.322 踩过的"掩盖不是修复"。

### 风险 3：**语义差异 + 两个隐形上限**

1. `TerminateProcess` → `exit_group(231)`：都是"立即终止、不跑 atexit"，语义等价；
   但 PE 的 `TerminateProcess` 返回 BOOL、`OP_EXIT` 不返回——若 `_die` 之后还有代码（当前 :2224 的 `exit` 兜底），
   新内建必须保证"终止"在 IR 上也是终结指令（`OP_EXIT` 是，:17708）。
2. I/O 错误码/消息：方案 A 会把 qlmc 自己的 `rc=2 + "打不开源文件"` 换成 `rc=1 + read_text() failed`
   （§3.2）。这不是崩溃，但**是用户可见契约变化**；若测试/脚本依赖 rc=2，需要 A'。
3. **8 MB 主栈**：qlmc 的 PE 头显式申请 16 MB（:31508-31520，理由是"编译器自身的递归 lowering
   超过 Windows 默认 1 MB"）。ELF 产物没有栈头字段，主线程吃 `ulimit -s`（默认 8 MB）。
   qlmc 编自己时的递归深度（`_lower_expr`/`_opt`/`_emit_ir`）从未在 8 MB 下量过。
   这是 M1 最可能"编到一半 SIGSEGV"的地方；判据就是"能编完 `qlmc.qma`"，不是"能编 hello"。

（另有一个**低风险但会浪费轮次**的点：`_lower_builtin` 的帧贴着 `SLOT_TEMP = 416`
（:6642、:17266-17268 记录了第 7 次撞墙）。P1 新增的 `if` 必须按仓库惯例只做
`return _bi_host_die(fc, _lower_expr(fc, nd.b))` 这种零局部变量的转发，**不要在 `_lower_builtin` 里写 `let`**。
`tools/dev/check_frame_slots.py:108-109` 会点名它。）

---

## 6. 验收判据（M1，可复制执行）

```bash
# 1) 不靠 Wine 产出 ELF qlmc（改完后应成立；做不到就见 §5 风险 1 的退路）
mkdir -p build/host
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target native -o build/host/qlmc_elf
file build/host/qlmc_elf        # ELF 64-bit LSB executable, x86-64
build/host/qlmc_elf version     # 不经过 wine

# 2) 它能编、产物与今天 PE 版 qlmc 的 ELF 产物逐字节相同
wine build/qlmc.exe build tests/selfhost/s1_basics.qma --target elf -o /tmp/pe_elf
build/host/qlmc_elf  build tests/selfhost/s1_basics.qma --target elf -o /tmp/elf_elf
cmp /tmp/pe_elf /tmp/elf_elf

# 3) 自举（M1 只要求 -j1；注意 qlmc 的 CLI 只认 pe|elf|macho，不认 native）
build/host/qlmc_elf build bootstrap/qlmc/qlmc.qma --target elf -j 1 -o /tmp/s2
/tmp/s2             build bootstrap/qlmc/qlmc.qma --target elf -j 1 -o /tmp/s3
cmp /tmp/s2 /tmp/s3

# 4) PE 侧不许回归
python3 tools/dev/check_builtin_arity.py
python3 tools/dev/check_frame_slots.py          # 需要 build/qlmc.exe（wine）
python3 tests/bootstrap_test.py --strict
python3 tests/qlmc_test.py
python3 tests/elf_diff.py --allow-known-red
```

**判据纪律**（R4）：`stage-0 --target native` 编过 ≠ 产物对；`cmp` 不过就是不过。
另外必须有一条"链里没有 wine"的显式断言（例如新测试里 `assert shutil.which("wine")` 不被调用），
否则"去 Wine"只是口号。

---

## 7. 附：本文引用行号索引

| 主题 | 行号 |
|---|---|
| `@ffi` 声明（文件 I/O） | :58、:62、:65、:68、:71 |
| `@ffi` 声明（进程） | :2203、:2206 |
| `@ffi` 声明（命令行） | :31884 |
| `_die` | :2222-2225（136 个调用点） |
| `_read_text` | :31590-31606；调用 :32687、:32776 |
| `write_file` | :31608-31629；调用 :33165 |
| `_args` / `_cmdline` / `_strlen_c` / `_is_blank` | :32015-32059 / :31884 / :32001 / :31887 |
| IAT 槽推导 | :5695（`I_USER=38`）、:9493（`I_USER + nlocals`）、:18387（槽名表） |
| CALLIAT 的 ELF 门禁 | :17269、:18108-18125 |
| `OP_EXIT` 的 ELF 分支 | :17708-17720 |
| `read_text`/`write_text` 降级分派 | :26471-26486、:25822、:25930、:26213、:26836 |
| `str_from_bytes` | :23565 |
| `args` 内建 / 预置注入 | :22300、:22417、:22856、:31934、:31943、:31978、:32694、:26494（`_bi_argc_elf`）、:26508（`_bi_argv_at_elf`）、:28985、:28996 |
| alloc / now_ns / spawn / join 的分派 | :30286、:30470-30520、:22519-22521、:18828-18834、:19108、:19056 |
| main 的运行库接线 | :32961-33014、:33048-33063、:33153-33165 |
| 416 槽 | :6642、:17266-17268、:22578-22581 |
| PE 栈 16 MB | :31508-31520 |
| stage-0 的 ELF `@ffi` 拒绝 | `tools/stage0/qlm_native.py:12145-12153` |
| 现有自举判据 / Wine | `tests/bootstrap_test.py:3-8`、:36-48、:197-230 |
| ELF 差异分覆盖 | `docs/06-status.md:68` |

---

## 8. M1 实施记录（2026-12-13，**已落地**）

> 本节是**实施结果**，不是方案。§0–§7 保留原文（行号指 `de0ddc0`）。
> 分支 `h1`（worktree `wt-h1`），提交见 `git log --grep 'M1 宿主层'`。

### 8.1 实际改了 5 处（不是 4 处）

§3.1 的 P1–P4 与 P5 收尾全部按方案落地；**多出一处前提**：

**`tools/stage0/qlm_native.py`（+24 行）：`_qlm_die` 内建**。

方案漏了自举链的第一环：**stage-1 是 stage-0（Python）编出来的**。
所以"qlmc 自己认识 `_qlm_die`"不够 —— stage-0 不认识就停在
`未定义函数 _qlm_die`。也不能退化成源码里的 `exit(code)`：PE 侧
ExitProcess 从 lowering 深处调用会 AV / loader 自旋（v2.85 / v5.0 两次
实测），`qlmc_test` 的错误路径用例（要求干净退 2）会挂死。
stage-0 侧发 `GetCurrentProcess` + `TerminateProcess`（winapi），
与 qlmc 发出的两条 CALLIAT 同义。

### 8.2 方案里被修正的两点

1. **"槽号 43/44 固定"不成立**。删掉 5 条文件 I/O 声明、又由
   `ARGS_PRELUDE` 注入 1 条 `GetCommandLineA` 之后，用户 @ffi 槽号
   整体挪位 —— 写死会打到**别的导入项**。实现改成按声明名字查
   `I_USER + nlocals`（`_fn_slot_by_name`）：PE 侧行为不变，且与声明
   顺序解耦。
2. **`_lower_builtin` 的 416 帧不是本版的瓶颈**：`check_frame_slots.py`
   实测它只占 63 格（`_emit_ir` 才是 416）。零局部的转发
   （`_bi_host_die`）仍按仓库惯例做，但这里不是"必须"。

### 8.3 验收（`-j1`）

| 判据 | 结果 |
|---|---|
| 第一个 ELF qlmc | PE 版 qlmc（Wine）跑 `--target elf -j 1` 编自己 → `build/host/qlmc_elf`，1,253,352 B，`ELF 64-bit LSB executable, x86-64, statically linked`。**stage-1 与 stage-2 产出的这一份逐字节相同** |
| 不经 Wine 运行 | `build/host/qlmc_elf version` 直接跑通 |
| 编夹具 | `tests/selfhost/s1_basics.qma` → 6,803 B ELF；运行输出与 stage-0 版产物逐行一致 |
| ELF 产物一致性 | 105 组 selfhost 夹具：ELF qlmc 与 PE qlmc 的 **ELF 产物逐字节相同**（0 差异；另 9 组两侧同时拒绝） |
| ELF 自举 | ELF qlmc 编自己 → 与 PE qlmc 的产物**逐字节相同**；再编一次仍相同（不动点成立） |
| ELF `-j` | `-j 2/4/8` 的产物都与 `-j1` 逐字节相同（M2 的判据顺带成立） |
| PE 回归 | 116 组夹具（`tests/selfhost` + examples）：改前 / 改后 qlmc 的 **PE 产物逐字节相同**（0 差异，6 组两侧同时拒绝） |
| `qlmc_test` | 基线（改前）与改后同为 377 项 / 0 FAIL |
| `std -lib` | 72 / 72（基线 72，未退化） |
| `bootstrap --strict` | `[2]` 108 组全部逐字节相同；`[3]` 不动点 PASS；`[3.5]` `-j auto` == `-j1` PASS |
| 文本门禁 | `check_names` / `check_origin` / `check_docs` / `check_cases`（两档）/ `backlog_status`（两档）/ `check_builtin_arity` / `check_op_names` / `check_frame_slots` 全 PASS |

### 8.4 三个风险的实际结果

1. **第一个 ELF qlmc 由谁产出**：走了 §5 的**退路**（stage-0 编 PE →
   Wine 跑一次 `--target elf`）。stage-0 `--target native` 直出**仍然不行**，
   原因不是缺内建 —— qlmc 源码里还留着 `GetCurrentProcess` /
   `TerminateProcess` 两条 `@ffi`（PE 的 `_die` 要用），而 stage-0 在
   非 Windows 目标是**声明期硬失败**。要彻底去 Wine，得把这两条也变成
   内置 IAT 槽（`I_USER` 前移，牵动 `build_rdata` / `_iat_names_str`），
   属于下一阶段。
2. **8 MB 主栈**：**没发生**。ELF qlmc 自编在 `ulimit -s` = 128 KB 下仍成功
   （64 KB 才 SIGSEGV），8 MB 是约 100 倍余量；PE 头的 16 MB 是 v2.19
   那代递归 lowering 的历史遗留。
3. **I/O 错误码 / 消息**：**发生了，但正常路径不可见**。`read_text()` /
   `write_text()` 的失败诊断替换了原来的 `打不开源文件` / `打不开输出文件`
   （rc 2 → 1）。实测"源文件不存在"仍被 `file_exists` 预检挡住
   （`qlmc: 找不到 ...` + rc=2，与改前逐字相同），只有权限 / IO 错误才会
   看到差别。要逐字节保持旧契约需 §3.2 的 A'（未做）。
