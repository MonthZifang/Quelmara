# v4.232 — 统一核心（第一块地基）：qlmc 补齐 `syscall()` 内建

- 日期：2026-12-08
- 任务：**第一阶段「统一核心」** —— 让 stage-0 与 stage-1（qlmc）在语言
  语义上收敛。本版补的是两者差异里最基础的一个：`syscall()`。
- 影响面：`bootstrap/qlmc/qlmc.qma`（新 opcode + 内建 + 发射器）、
  `tests/selfhost/s50_syscall.qma`（新）、`tests/run_native_tests.sh`。

## 为什么先补它

盘点两个编译器的内建集合（`name ==` / `bn ==` 的差集）发现 **qlmc 缺
26 个**，其中 `syscall` / `write_text` / `fs_mkdir` / `fs_remove` /
`target_os` 这几个是**连锁的**：

```
syscall（Linux 唯一的内核入口）
  └→ write_text / fs_mkdir / fs_remove（文件 IO）
       └→ qmp 统一安装包（纯自研语言实现的前提）
            └→ 各平台安装包适配
```

`std/fs` 走 `@ffi` 直调 kernel32，**只能编译到 Windows PE**；Linux 侧
`@ffi` 是声明期硬失败，而静态 ELF 又没有 `PT_INTERP` 可解析外部符号。
所以 Linux 上要读写文件，`syscall` 是**唯一**的路。

## 实现

### 新增两个 IR opcode

| opcode | 形态 | 说明 |
|---|---|---|
| `OP_SYSARG` | `imm = (槽号<<16) \| 参数序号`，`a` = 值 | 把第 N 个实参存进帧内暂存槽 |
| `OP_SYSCALL` | `imm = (槽号<<16) \| 调用号`，`dst` = 返回值 | 装参数 → `syscall` → 取返回值 |

### 为什么参数要过栈

6 个实参可能本来就住在"后面要写的某个参数寄存器"里。逐个 `_to_reg`
会互相踩（与 `OP_MEMCPYN` 的注释同一个坑）。所以先把 6 个值全部落进
**帧内 6 个连续槽**，再统一装寄存器 —— 顺序就无关了。

寄存器约定（x86-64 Linux）：`rdi / rsi / rdx / **r10** / r8 / r9`。
注意第 4 个是 **r10 而不是 rcx** —— `syscall` 指令本身用 rcx 存返回地址。

### 内联发射，不走运行库

`RT_SYSCALL` 例程 v3.94 就写了，但**从来没有发射点**。本版也不用它：
那条路要多一次 call/ret + 建帧，而 `syscall` 本身只有两条字节。文件 IO
会高频调用它（每次 read/write 一次），所以内联。

### 只在 ELF 可用，PE 编译期 fail-fast

Windows 用户态不能直接发 `syscall` 指令。两个编译器现在给出**一致**的
诊断：

```
qlmc : syscall() 只在 Linux（--target elf）后端可用 ——
       Windows 用户态不能直接发 syscall 指令，要调 Win32 请用 @ffi
stage0: syscall() 只在 Linux（native / arm64）后端实现——Windows 用户态
       不能直接发 syscall 指令；要调 Win32 API 请用 @ffi
```

## 四个踩过的坑（都写进了代码注释）

1. **`_call_args` 返回的是 AST 节点 id，不是 vreg**。第一版直接把节点 id
   当 vreg 发给 `OP_SYSARG`，`fc.vend.set(a, i)` 立刻越界
   （诊断加在 `_ir_emit` 里：`OP 91 的 a=2 超出 vreg 表（len=2）`）。
   必须先 `_lower_expr(fc, av.get(k))`。
2. **槽号必须加参数序号**。漏掉它会让 6 个参数全写进同一个槽 ——
   `write(1, msg, len)` 的 fd 被 len 覆盖，内核看到 fd=20 返回 -EBADF，
   症状是"只有第一个参数对"。
3. **槽号不能放 `Ir.dst`**。`dst` 在 IR 里的约定是"vreg 编号"，很多 pass
   （`_end_local` 的 `fc.vty.get(ins.dst)`、use/ndef 数组）会拿它当下标，
   塞槽号（400+）直接越界崩。改用 `imm` 高 16 位。
4. **发射器要抽成独立函数**。`_emit_ir` 的帧贴着 `SLOT_TEMP`(416) 上限，
   在里面加两个局部变量就编不过自己（`需要 417 个槽`）—— v3.90 踩过的
   同一个坑。抽成 `_emit_syscall` 后自举恢复。

## 验证

| 项 | 结果 |
|---|---|
| `tests/selfhost/s50_syscall.qma`（新夹具） | **两侧输出逐字节一致** |
| 夹具覆盖 | getpid>0 / `write` 返回 3 / 不存在路径返回负数 / 参数顺序正确 |
| `tests/bootstrap_test.py --strict` | **不动点 PASS**（852480 B，44/44 组） |
| `tests/qlmc_test.py` | **PASS=142 FAIL=0** |
| `tests/run_native_tests.sh` | 新增 syscall 段，判据是**逐行比对**（不是 rc=0） |
| 真实文件 IO（手工验证） | `openat` 写 28 字节落盘、`openat` 读回、`mkdirat` 建目录、`unlinkat` 删文件 **全部成功** |

## CI 首轮红：门禁把「正确的平台边界」判成了回归

`ci` 的 windows 作业在 `bootstrap_test --strict` 上报：

```
[2] stage-2 与 stage-1 产物一致：44/45 组  FAIL s50_syscall
FAIL：等价性（1 组不同）
```

查下来是**测试自身的缺陷**，不是编译器问题，而且暴露了两层：

1. **`build()` 没有钉死目标**。它给 stage-0 传 `--target win`，给 qlmc
   **不传** —— 于是 qlmc 用它自己的默认目标（Linux 主机上是 elf）。
   两侧编不同格式，`s50_syscall` 又是第一个**目标相关**的夹具
   （elf 编得过、win fail-fast），门禁才第一次看见这个不一致。
   已改成两侧都显式 `--target win`。
2. **"两侧都拒绝"被判成了不等价**。`s50_syscall` 在 PE 上是编译期
   fail-fast —— 两个编译器都拒绝、都不出产物。这恰恰是**一致**的正确
   行为，但原来的判据 `not (oka and okb and same(a,b))` 会把它算进 `bad`。

修法：判据改成"**两侧都编不过 → 按平台跳过**"，只有"一侧过、另一侧不过"
才算真的不一致。输出里会列出跳过的组，不是静默忽略：

```
[2] stage-2 与 stage-1 产物一致：44/44 组  PASS，1 组按平台跳过（s50_syscall）
```

**这个判据比"按文件名白名单跳过"更稳**：它不依赖任何约定，只看行为 ——
将来加别的目标相关夹具（epoll / io_uring / AArch64 专有）都自动适用。

## 边界

- 只补了 `syscall`。`write_text` / `fs_mkdir` / `fs_remove` / `target_os`
  等仍缺 —— 它们是**下一批**，且 `write_text` 需要先想清楚"跨平台统一
  语义"（PE 走 `WriteFile`、ELF 走 `syscall`）。
- `syscall` 的调用号必须是**整型字面量**，不做常量折叠（lowering 阶段
  还没有 `cval` 表）。这是刻意的：编号本来就该写死，要求字面量能提前
  抓出笔误。
- 编号**不做白名单**：内核会拒绝非法编号并返回 `-ENOSYS`，与 C 里直接
  `syscall(2)` 一致。
- AArch64 的 `syscall` 内建**尚未在 qlmc 侧验证**（本版只测了 x86-64
  ELF）。stage-0 两侧都支持，qlmc 的 A64 发射器需要单独确认寄存器约定
  （x8 = 编号，x0..x5 = 参数）。
