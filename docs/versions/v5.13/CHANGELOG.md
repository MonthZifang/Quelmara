# v5.13 — aarch64 `*at` ABI 修复 + `ppoll` 实现（修"号对但参数顺序错"）

- 日期：2026-12-14
- 影响面：`tools/stage0/qlm_native.py`、`tests/at_abi_test.py`（新 335 行）、
  `tests/run_native_tests.sh`、`tests/irdiff.py`

## 一、缺陷：`SYSCALLS["aarch64"]` 号对了，但**发射仍按 x86 参数顺序**

核实结果（我给的描述基本对，但**有两处要修正**）：

| 我的描述 | 实际 |
|---|---|
| 号填对、发射按 x86 顺序 | ✅ 对，精确命中 `qlm_native.py:4088`（access）/ `:4141`（mkdir）/ `:4173`（unlink） |
| 表键是 `"mkdirat"` 等 | ❌ 实际键是 **x86 风格**的 `"mkdir"/"unlink"/"access"`（值 34/35/48） |
| **`poll` 已 gate** | ❌ **gate 根本不够** —— 见下 |
| **`epoll_wait` 待修** | ❌ **stage-0 根本没有 epoll 内建**，没有发射点可修 |

### 🔴 修正 1：`poll` 的 gate 不够 —— 整个 socket 路径在 aarch64 上不可用

> `lower_runtime` 在 `uses_net` 时**无条件**合成 `__tcp_send_n_to`（`qlm_native.py:9832` 发 `self.sc["poll"]`），
> 所以不只是 `tcp_send_n_to` —— **任何 `tcp_*`（tcp_listen/send/recv/connect…）在 aarch64 上都会编译期 `KeyError: 'poll'`**。
>
> **已实测 baseline 复现。**

原来把 `tcp_send_n_to` gate 掉只是**藏起了一个更大的问题**。

### 🔴 修正 2：`epoll_wait` 无可修之处
stage-0 没有 epoll 内建（`std/net/reactor_linux.qma` 在 stage-0 上直接报「未定义函数 epoll_create1」）；
qlmc 的 epoll 表是 x86-64 专用且**qlmc 没有 A64 发射层**。

所以 aarch64 表里**刻意不填 22 号**，并加门禁断言防止未来按 5 参数误发。
**P4/P5 接 epoll 时须按 6 参数 `epoll_pwait` 实现。**

## 二、修法

| 项 | 改法 |
|---|---|
| `AT_FDCWD` | stage-0 原本**没有这个常量**（只有 openat 的字面量 `-100`）→ 新增模块常量 `AT_FDCWD = -100` |
| `file_exists` | aarch64 → `faccessat(-100, path, F_OK, 0)`；x86 仍 `access(path, F_OK)` |
| `fs_mkdir` | aarch64 → `mkdirat(-100, path, 0755)` |
| `fs_remove` | aarch64 → `unlinkat(-100, path, 0)` |
| **`__tcp_send_n_to`** | aarch64 → **`ppoll(fds, 1, timespec*, NULL, 0)`**（ms→`{sec,nsec}`；`ms<=0` 传 NULL；工作区 24 B = pollfd 8 + timespec 16）；**x86 仍 `poll(fds,1,ms)`** |
| `tcp_send_n_to` 的 x86 gate | **删掉** —— 真正实现了 `ppoll`，不是藏起来 |

## 三、证据：`qemu-aarch64 -strace` 修前 / 修后

**修前**（baseline `ded78d1`）—— 正是预测的 `EFAULT`：
```
unlinkat(4210263,NULL,0)              = -1 errno=14 (Bad address)
mkdirat(4210236,0x00000000000001ed,000) = -1 errno=14 (Bad address)
faccessat(4210236,NULL,F_OK,0)        = -1 errno=14 (Bad address)
```

**修后**：
```
unlinkat(AT_FDCWD,"build/at_probe_file.txt",0) = -1 errno=2
mkdirat(AT_FDCWD,"build/at_probe_dir",0755)    = 0
mkdirat(AT_FDCWD,"build/at_probe_dir",0755)    = -1 errno=17 (File exists)
faccessat(AT_FDCWD,"build/at_probe_dir",F_OK,0)= 0
faccessat(AT_FDCWD,"build/at_probe_missing_zzz",F_OK,0) = -1 errno=2
unlinkat(AT_FDCWD,"build/at_probe_file.txt",0) = 0
```

程序输出 `0 0 1 5 1 0 0 -1 0`，**与 x86-64 逐行相同**；目录/文件真实副作用已断言。

**`ppoll` 证据**（本地 TCP 服务端 + qemu）：
```
ppoll(0x75e6dc000020,1,0x75e6dc000028,(nil)) = 1
stdout = "5\nhello\n"；服务端收到 b"hello"
```

## 四、门禁 `tests/at_abi_test.py`（三层）

1. **静态 IR（无 qemu 也跑）**：syscall 指令 args 就是 A64 的 `x0..x5`（`qlm_arm64.py` 的 `ARG_REGS` 契约）。
   断言 34/35/48 的 `args[0] == ("imm",-100)`、`args[1]` 是路径 vreg、`args[2]/args[3]` 正确；
   **x86 的 83/87/21 做反向断言**（`x0` 是路径、不是 -100）；
   `ppoll` 必须 5 参数；**aarch64 表里不得出现 `poll(7)` / `epoll_wait`**。
2. qemu `-strace` fs 探针：三组 `*at` 参数 + 幂等/ENOENT + 真实文件系统效果 + 9 行输出。
3. 本地 TCP 服务端 + qemu：`ppoll(fds,1,timespec,NULL)=1` 且数据送达。

**无 qemu 时第 2/3 层显式 SKIP 并打印原因** —— **不静默假绿**。已接进 `run_native_tests.sh [28]`。

## 五、x86-64 零改动（sha256 逐字节）

11 个 native 产物（9 examples + echo_concurrent + fs 探针）改前/改后 **sha256 逐字节相同**：
```
SAME hello          e9495931…   SAME fib          c0bcf3a6…
SAME fs_at_probe    06006235…
```
源码层 x86 分支只是参数列表换行；**机器码逐字节相同是最终判据**。

## 六、验证汇总

| 判据 | 结果 |
|---|---|
| aarch64 examples | **9 OK / 10 已知不支持**（集合与修前**完全一致**） |
| `irdiff` | PASS=133 FAIL=0 SKIP=117 |
| `emitdiff` | PASS=10 |
| `a64_iface` | PASS=7 |
| a64 模拟器 | t1/dbg/divmod/t97/t122/t171/t9/t11 全过 |
| 文本门禁 | 全 PASS |

## 七、两个如实说明的判断

1. **`epoll_pwait` 未实现** —— 没有可挂的发射点；只做了「不填 22 号 + 门禁断言」。
2. **`irdiff` 加了 4 个 TCP 夹具的 SKIP** —— `ppoll` 比 `poll` 多 timespec 构造（+6 条 IR），内联后 vreg 编号整体位移，无法逐行归一化；这 4 个夹具**修前本来就是 `KeyError: 'poll'` → SKIP**，运行期由 `at_abi_test.py` 的 qemu 断言覆盖。

## 八、教训

> **把错误"gate 掉"不是修复，是把问题藏到下一个调用者身上。**

`tcp_send_n_to` 的 gate 只挡住了那一个内建；`__tcp_send_n_to` 是 `uses_net` 时**无条件合成**的，
所以真正的爆炸面是**所有 `tcp_*`**。**gate 的粒度必须覆盖"哪里真的会发这条 syscall"，而不是"哪个内建名字看起来相关"。**

---

## 门禁补丁（2026-12-13，`ce6129e` / `7fe3d23`）：`check_cases` 差分口径

**P0：门禁以为在验 X，实际只验了 Y（第四个门禁盲区）。**

- 缺陷：`tools/dev/check_cases.py` 把 `tests/run_win_tests.py` 列进
  `DIFF_GATES`，但该文件的 `case_selfcheck` / `case_selfcheck_to` /
  `case_output` 只走 `build()` → `qlm_pe.transpile_win`，**只编 stage-0，
  从未调用 qlmc**；同时扫描范围只到 `tests/selfhost/`，根 `tests/*.qma`
  的 231 个文件完全不可见。
- 修复：差分档只认 `tests/qlmc_test.py` 的 `CASES` **二元组**（`elf_diff.py`
  从它派生）；三元组是 qlmc-only。`run_win_tests.py` 的引用按函数体 AST
  分 stage-0 / qlmc / both 轨。扫描覆盖 `tests/selfhost/` 114 + 根
  `tests/*.qma` 231。
- 真实分布（根 231）：已注册 31 / 已有夹具未注册 200（直接 147 + 需平台 53）/
  无夹具 0；可执行真差分 **134 / 339**（selfhost 103/110，根 31/229）。
  严格缺口 205（已引用未差分 191 + 零引用 14）。
- 自测：`--self-test` 51 条断言，含 "`case_selfcheck`-only 必须判红"、
  `CASES` 二元组 vs 三元组、精确路径 `t2` ≠ `t27_str`、注释/docstring
  不算引用、平台口径一致。
- 用法：`--report` 只报不红；`--strict` 在真实缺口上红；CI 用
  `--strict --max-gap 205` 棘轮（只拦新增缺口）。untouched：`VERSION`
  与 `qlm_cli.py` 版本常量（本补丁不升版本）。
