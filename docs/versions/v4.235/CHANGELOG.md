# v4.235 — 统一核心（第四步）：Linux 侧最后四个"隐式 PE 依赖"

- 日期：2026-12-08
- 任务：**第一阶段「统一核心」** 收掉 Linux 后端上剩下的最后几个
  "无条件发 Win32 IAT 调用"的内建。
- 影响面：**只有 `bootstrap/qlmc/qlmc.qma`**（+ 两个夹具、一个测试脚本）。

## 起点：文档里记着的一条债

`docs/07-gaps.md` §5 有一句：

> `thread_yield`/`sleep_ms`/`read_text`/`args` 在 ELF 后端 segfault（走 Win32 IAT）

四个内建，同一个病根：**lowering 无条件发 `OP_CALLIAT <IAT 槽>`，
而 ELF 的 IAT 表里根本没有那些槽**。Linux 上编译出来的程序一调就
SIGSEGV —— 不是"不支持"，是**编译期说能编、运行期直接崩**。这是最坏的一种
平台差异形态，所以「统一核心」必须收掉它。

## 做了什么

| 内建 | 以前（ELF） | 现在（ELF） |
|---|---|---|
| `read_text` | SIGSEGV（`CreateFileA`） | `openat` / `read` / `close` |
| `thread_yield` | SIGSEGV（`SwitchToThread`） | `sched_yield`(24) |
| `sleep_ms` | SIGSEGV（`Sleep`） | `nanosleep`(35) + `timespec` |
| `args` | SIGSEGV（`GetCommandLineA`） | 内核给的 `argc` / `argv` |

### `read_text`

**照抄 stage-0 的口径**：固定 1 MiB 缓冲 + **单次 `read`**。

v4.233 那版以为这里必须"两趟扫描"或者给 IR 加 `vec` 一族 opcode，其实
不必 —— stage-0 的 POSIX 分支从 v3.x 起就是固定缓冲单次读，语义上限是
1 MiB。统一核心要的是**两侧行为一样**，所以**没有**顺手做成"更好"的
可增长版本：那会让差分测试在 >1 MiB 的文件上两侧分叉。截断语义记在
`07-gaps.md` §4.3，要真修得等第二阶段（vec 进 IR）。

顺带修了一个**死代码 bug**：v4.233 写了 `_bi_read_text_dispatch`（ELF fail-fast），
但 `_lower_builtin` 里**更早**有一条 `if bn == "read_text"` 直接把它拦走了 ——
那个 dispatch 从来没被调用过。本版删掉了那条提前拦截，四个文件内建真正
统一走 `_lower_fs_builtin`。

### `thread_yield` / `sleep_ms`

两条都是 `_lower_builtin` 里加一个 `if fc.target == 1` 分支的事情，但
那个函数的帧**贴着 `SLOT_TEMP`(416) 上限** —— 直接内联展开会「需要 4xx 个槽」
编不过自己。所以抽成 `_bi_thread_yield_elf` / `_bi_sleep_ms_elf` 两个独立函数。
这是第五、第六次撞同一个墙。

`sleep_ms` 的毫秒拆分用 `/1000` 与 `%1000`：**除数是常量 1000，走魔数乘法**
（v2.48 的 `OP_DIV` 常量优化），不是一条真 `div`。

### `args`

Linux 内核在 `_start` 栈顶已经给了 `(argc, argv)`，**不需要**再像 PE 那样
拿一整行命令行自己按空白/引号切分。做法：

1. `_gen_entry_elf` 在**调 `main` 之前**（`sub rsp` 之前！）把两个值存进
   `.bss` 的两个新槽（`ARGC_BSS_OFF` / `ARGV_BSS_OFF`，跟在时钟校准区之后）；
2. 预置实现按 target 二选一：PE 用 `ARGS_PRELUDE`，ELF 用
   `ARGS_PRELUDE_ELF`；
3. `ARGS_PRELUDE_ELF` 通过两个**内部内建** `_qlm_argc()` / `_qlm_argv_at(i)`
   取值 —— 它们发 `OP_BSSADDR`，而 `.bss` 地址只有编译器内部能算，
   用户源码写不出来（名字带 `_qlm_` 前缀，PE 上直接 fail-fast）。

返回值口径与 PE 侧一致：**跳过 `argv[0]`**，`prog a "b c"` 两边都返回
长度 2 的 `["a", "b c"]`。

## 四个坑

### 1. `mov [disp32], rax` 是绝对寻址，不是 RIP 相对

第一版用 `48 89 04 25 <disp32>` 写 bss 槽，但 `FK_BSS` 的回填口径是
`target - (pos + 4)`（**RIP 相对**的位移量）。两者混用会写到完全无关的
地址上 —— 症状是 **ELF 程序在入口就崩，连 `print("a")` 都不输出**。

改成 `_mov_bss_store`（`48 89 05 <disp32>` = `mov [rip+disp], rax`）。

### 2. `argv` 是 `rsp + 8` 这个地址本身，不是 `[rsp + 8]`

内核的启动栈是 `argc | argv[0] | argv[1] | … | NULL | envp…`，
所以 `argv`（`char**`）等于 `rsp + 8`；`[rsp+8]` 是 `argv[0]`，
也就是程序名那个 `char*`。

第一版多解了一层，症状很隐蔽：`args()[0]` 拿到的是**程序名头 8 个字节的
内容**当指针 —— 打印出来是 `0x615f742f706d742f`（小端读作 `/tmp/t_a`），
看起来像个数，一解引用就 SIGSEGV。

### 3. 文档里的"两趟扫描"是个假问题

v4.233 的边界说明推导得很认真，但结论错在前提：它假设 `read_text` 必须
支持任意长度。实际上 stage-0 早就有 1 MiB 上限，两侧本来就该一致。
**统一核心的第一步应该是去读另一侧的实现，而不是先想"正确的做法是什么"。**

### 4. `OP_ADDRXN` 的 `imm` 是比例系数

我按 `OP_ADDRXN, dst, base, idx, 8` 的直觉写过，但它的 `imm` 是
`imul rcx, rcx, imm32` 的乘数，传 0 就恒等于 `base`。指针数组本来固定
8 字节，直接 `shl 3` + `add` 更短也更清楚。

## 验证

| 项 | 结果 |
|---|---|
| `s51_fs`（扩到 16 组，含 `read_text` 往返/空文件/参与字符串运算） | stage-0 与 qlmc **逐行一致** |
| 新夹具 `s52_rtelf`（11 组：yield / sleep 真实耗时 / args 三种形态） | stage-0 与 qlmc **逐行一致** |
| `run_native_tests.sh` | **PASS=134 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（876544 B，45/45 组，2 组跳过） |

## 顺带修的：`run_win_tests.py` 在非 Windows 上直接崩

`case_qlmc_aggeq` 以前直接 `subprocess.run([build/qlmc.exe, ...])` ——
在 Linux 上抛 `OSError: [Errno 8] Exec format error`，**整个主回归当场崩在
那条**，后面 300 多项一条都跑不到。CI 的 Linux job 不跑这个脚本，所以这个
洞一直没被暴露（Windows 上 `os.name == "nt"`，走的是另一条路，看不出问题）。

修法与其他三个测试脚本同口径：加 `exe_runner()`，非 Windows 上走 wine，
没有 wine 就记 SKIP 而不是崩。

## 边界（更新）

- `read_text` **1 MiB 上限**（两侧同口径），见 `07-gaps.md` §4.3。
- `fs_mkdir` / `fs_remove` 的 **PE 侧仍未接入**（要新占两个 IAT 槽会让
  ws2_32 整组后移），仍是显式 fail-fast。
- `.bss` 从 600 字节扩到 616 字节（+16：`argc` / `argv` 两个槽）。
  重新排列 bss 槽位前先看 `STATICW_BSS_OFF` / `CLOCK_BSS_OFF` /
  `ARGC_BSS_OFF` 那张表 —— 这几个偏移是硬编码的。
