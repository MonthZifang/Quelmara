# 10 — Android（aarch64）平台可行性：约束、syscall 对照、路线与最小验证

- 日期：2026-12-13
- 性质：**只做调研，不改代码、不改 `VERSION`、不冷编**
- 基线：`19db3b5`（写作时 HEAD；v5.11.0）。写作期间上游仍在合入 arm64/PIE 实验，行号以该基线为准。
- 结论一句话：**Android 的 aarch64 裸 syscall 路线在技术上是通的，阶段 0 已经有可执行的最小证据；真正的工作量不在“能不能编码”，而在“把 qlmc 产品链补到 aarch64”和“把 Android 的部署形态（adb shell 独立程序 vs APK 内 JNI）定清楚”。**

---

## 0. 先校准三个前提

### 0.1 仓库已经不是“只有 win / elf x86-64”

`--target arm64` 早就存在，不是本次要新建的目标：

| 事实 | 证据 |
|---|---|
| CLI 有 `arm64` 目标，产物扩展名 `.qel` | `tools/stage0/qlm_cli.py:19`、`:99`、`:133` |
| AArch64 发射器 805 行，与 x86-64 共用 QuIR / 优化 / 分配器 | `tools/stage0/qlm_arm64.py:1`、`docs/06-status.md:4953` |
| 它产出 ET_EXEC、单 PT_LOAD、RWE、`e_machine=183`、入口 `0x400078` | `tools/stage0/qlm_arm64.py:745-755` |
| 执行级验证走纯 Python 模拟器，不是真机 | `tests/a64_emu.py`、`docs/05-toolchain.md:1580` |
| 接口 vtable 已有 7 个执行级用例 | `tests/a64_iface_test.py`、`docs/06-status.md:103` |

本机已实际复跑：

```text
$ python3 tools/stage0/qlm_cli.py build examples/hello.qma --target arm64 -o build/hello_a64
$ python3 tests/a64_emu.py build/hello_a64
Hello, Quelmara
...
emu_rc=0
```

### 0.2 但“产品链”仍然只有 x86-64

qlmc（自举后的产品编译器）没有 AArch64 发射层：

| 事实 | 证据 |
|---|---|
| qlmc 的 syscall 常量表仍是 x86-64 编号；**v5.61 起内部运行库按 A64 分叉**（时间/睡眠/让出/文件 I/O 用 AArch64 号，网络/epoll 族编译期点名拒绝） | `bootstrap/qlmc/qlmc.qma` 的 `_a64_sysno` / `_a64_syscall_gate`；`docs/reports/A64-EXEC-SWEEP.md` §4 |
| qlmc 注释明确写“编号来自 x86-64 Linux” | `bootstrap/qlmc/qlmc.qma:5578-5581` |
| 文档明确写“qlmc 只能出 x86-64；A64 仍只有 stage-0 实现” | `docs/06-status.md:4953` |

**这是本任务最重要的成本分界线**：阶段 0 的 Android 验证很便宜；把 Android 变成 qlmc 的产品目标，才是主要工作量。

### 0.3 HEAD 上刚出现的最小 PIE 证据（并发工作，不是本报告实现）

`a623e84` 之前已有两个提交：

| 提交 | 内容 |
|---|---|
| `c60cc39` | `tools/dev/gen_hello_arm64.py`：145 行，手搓 **165 B** 的 AArch64 `ET_DYN` 静态 PIE hello（单 PT_LOAD、RWX、无 PT_INTERP） |
| `6af7175` | `tools/dev/verify_arm64_enc.py`：193 行，23 条编码与 GNU as 逐字节对拍 + qemu 实跑 |
| `49f8a4b` | 独立编码器 `tools/stage0/qlm_arm64_enc.py`（490 行），不依赖旧发射器 |

本机实测（只读复核，未改这些文件）：

```text
$ python3 tools/dev/gen_hello_arm64.py -o build/hello_arm64_probe
[hello-arm64] e_type=ET_DYN(3)  e_machine=EM_AARCH64(183)  e_entry=0x400078
[hello-arm64] 1x PT_LOAD off=0x0 vaddr=0x400000 filesz=memsz=0xa5 flags=RWX align=0x1000
$ qemu-aarch64 build/hello_arm64_probe
hello, arm64
rc=0
```

这证明了三件事：AArch64 指令编码可被独立验证；`ET_DYN` 静态 PIE 的 ELF 布局在 Linux 内核/qemu 下能跑；裸 `_start` + `svc` 不需要 libc。**它还没有证明 Android 真机/模拟器能跑，也没有接入 `--target arm64`。** [E23][E24]

**这条 165 B 证据的边界要说准**：hello 只有 `adr`（PC 相对）和立即数形式的 syscall 号，没有全局变量、函数指针、vtable；它证明的是“ELF 头 + 内核 ET_DYN 装载”这一层，不是“旧后端整体可 PIE”。并发轨已经把这个边界做成了实验：

- `docs/handoff/A64-PIE-MIGRATION.md`：旧后端 805 行里，指令流地址 100% 可换 PC 相对；唯一需要运行期机制的是 **vtable 槽**（数据段里的 8 字节函数绝对地址）。PoC 为 **+61/−27 行（88 行）单文件改动**，27 个程序 ET_EXEC/ET_DYN stdout 逐字节一致。
- `docs/handoff/A64-PIE-BINARY-PATCH-EXPERIMENT.md`：只把 `e_type` 从 2 改成 3 会 SIGSEGV；执行路径上要修 **13 个点**（用户代码只占 2 个，其余来自内联运行库）；修到 12 个时 rc=0 但 stdout 少一个换行（静默错输出）。
- **`tests/a64_emu.py` 对这类 bug 会假绿**：它按固定 `0x400078` 装载、根本不读 ELF 的 `e_type`，也不解析 `PT_LOAD`/BSS；PIE 迁移必须同时补模拟器（+42 行）并用 qemu 的随机 bias 做红线。

**这直接把 A 路线的 PIE 成本从“重写寻址层”降到“2–3 版、约 88 行后端 + 42 行模拟器”**；但它仍然要求 stdout 逐字节对拍，不能只看 rc。

---

## 1. Android 技术约束逐条核对

> 证据编号见 §7。每条都给出“官方文档/源码位置”；查不到的明确标“未证实”，不写成“理论上应该”。

### 1.1 ABI：`arm64-v8a` 是主目标，`x86_64` 只是模拟器

| 项目 | 事实 | 证据 |
|---|---|---|
| 当前 NDK 支持的 ABI | `armeabi-v7a`、`arm64-v8a`、`x86`、`x86_64` | [E1] |
| `arm64-v8a` | 64 位 ARMv8-A，Android 的主 ABI；ABI 基线包含 Neon | [E1] |
| `x86_64` | 主要用于模拟器/Chromebook；不是手机主目标 | [E1] |
| `armeabi-v7a` | 32 位 ARM；仍列在支持表中 | [E1] |
| `x86` | 32 位 x86；仍列在支持表中 | [E1] |
| ARMv5 `armeabi` / MIPS | NDK r17 起移除 | [E1] |
| NDK r26 最低 OS | **API 21（Lollipop）**；r26 changelog 只说 KitKat 19/20 不再支持 | [E2] |
| 用户说的“NDK r26 起弃用 armeabi-v7a” | **未在 r26 官方 changelog 找到对应句子**；r26 的 Announcements 只有最低 API 21 与 libc++ 更新。ABI 页仍把 v7a 列为支持。不要把“Google Play 64 位要求”误读成“NDK 删除 v7a” | [E1][E2] |

**对本项目的取舍**：只承诺 `arm64-v8a`。`x86_64` 仅用于没有 ARM 设备时的模拟器冒烟；`armeabi-v7a` / `x86` 不做，避免 32 位 syscall/ABI 分叉。

### 1.2 Bionic vs glibc；静态链接可用吗

Android 用 **Bionic libc**，不是 glibc；NDK 的 clang/sysroot 是官方支持路径。[E1][E4]

静态链接的事实边界：

| 问题 | 结论 | 依据 |
|---|---|---|
| Bionic 有静态库形态吗 | 有。`libc` 目标带 `static_ndk_lib: true`；bionic 源码里有 `libc_init_static.cpp`，注释明确说“sets up TLS for static executables” | [E4] |
| 静态可执行文件能链接吗 | Bionic 的 `libc` 目标声明了 `static_ndk_lib: true`，因此 NDK sysroot 有静态 libc 形态；但**官方文档没有承诺所有 libc 功能在静态链接下都可用**。依赖 `dlopen`/NSS/动态 linker 的功能本来就不在静态模型里；`-static` 的实际可用范围要按 NDK 版本实测 | [E4][E5] |
| 本项目的裸 syscall 子集需要 libc 吗 | **不需要**。当前 `--target arm64` 的 `_start` 直接 `bl main`，运行库用 `svc`；没有 libc 初始化 | `tools/stage0/qlm_arm64.py:668-679` |
| 如果用 bionic 静态 libc，入口会怎样 | 会走 `libc_init_static`，由它设置 TLS 等；这是“用 libc”的路线（B/C），不是裸 syscall 路线 | [E4] |
| 静态 PIE 有官方承诺吗 | **没有找到明确承诺**。NDK 文档只承诺“API 21 起要求 PIE；Clang 默认产 PIE”。`-static-pie` 的 bionic 行为必须实测，不能写成已知可用 | [E6] |

**关键结论**：静态链接本身不是 Android 的硬障碍；**“静态 PIE + 无 libc”才是需要实测的组合**。当前 HEAD 的 165 B hello 是 `ET_DYN` 静态 PIE，但只在 qemu 上跑过，Android 上还没验证。

### 1.3 Android 10+ 的 PIE / 执行限制

必须区分三个不同的检查点：

| 检查点 | 事实 | 证据 |
|---|---|---|
| Android 动态 linker 的 PIE 检查 | API 21 起，linker 对**经它加载的可执行文件**要求 `e_type == ET_DYN`；非 PIE 直接报 `Android only supports position-independent executables (-fPIE)` | [E6]（`linker_main.cpp` 的注释与判断） |
| NDK 的默认行为 | “Android requires PIE beginning with API 21. Clang builds PIE executables by default.” | [E7] |
| Android 10 的 app home 执行限制 | target API 29 的 app **不能对 app home 目录里的文件直接 `execve()`**；这是 W^X 违规。限制的是 **app home 路径**，不是所有路径 | [E8] |
| 静态 `ET_EXEC` 会怎样 | 它不经过 `/system/bin/linker64`，所以 **linker 的 ET_DYN 检查不适用**；内核可以直接 `execve`。但这不是 Android 官方推荐的发布形态，且 app 域仍受 SELinux/路径限制 | 由 [E6] 的 linker 检查位置 + [E14] 的内核 `elf_entry = e_entry` 路径可推出；**真机行为需 P0 实测** |

**对用户问题的直接回答**：

- “Android 10+ 对静态 PIE 的限制是什么？”——**没有找到一条“Android 10 禁止静态 PIE”的官方条文**。能证实的是：动态 linker 从 API 21 起拒绝非 PIE；Android 10 起 app 不能 exec app home 里的文件。静态 PIE（ET_DYN、无 `PT_INTERP`）没有 interpreter；内核 `load_elf_binary` 会走 `elf_entry = e_entry` 分支，不调用 `load_elf_interp`，因此不会进入 `linker_main.cpp` 的 ET_DYN 检查路径（[E14]）。但 bionic 对 `-static-pie` 的支持没有官方承诺，必须用真机验证。
- **产品策略**：不要依赖“静态 ET_EXEC 在 adb shell 能跑”作为发布形态。要么明确“开发验证路径，仅 `/data/local/tmp`”，要么把 ELF 写成 `ET_DYN` 静态 PIE，并分别验证 API 21/29/35。

### 1.4 可以直接发裸 syscall 吗

可以。AArch64 Linux 的用户态 syscall 约定是：

```text
x8 = 调用号；x0..x5 = 参数；svc #0；返回值 x0；负值 = -errno
```

Android 内核就是 Linux，syscall 编号跟随 AArch64 的 `asm-generic` 表，不因 Android 而改号。[E10][E11]

但“能发”不等于“都能发”：

| 限制 | 说明 | 证据 |
|---|---|---|
| SELinux | app 域、shell 域权限不同；路径标签决定能否执行/读写 | [E9] |
| seccomp | app 进程有 seccomp-bpf 过滤；具体允许集随 Android 版本/架构变化。裸 syscall 必须按目标 Android 版本的策略验证，不能假设“Linux 能发 Android 就能发” | [E12] |
| app home 的 W^X | target API 29 起不能 exec app home 中的文件 | [E8] |
| `/proc/net` | app 域被 `neverallow` 禁止读 `/proc/net/{tcp,tcp6,udp,udp6}`；shell 域例外 | [E9] |
| `io_uring` | 不是所有 Android 内核/策略都允许；MVP 不要依赖它，网络用 epoll | [E12]（策略随版本） |

**结论**：裸 syscall 是可行的，但必须把“Android 版本 + 域（shell/app）+ 路径”作为验证矩阵的一部分。

### 1.5 app 进程的 fork/exec、dlopen、/proc、/sys

用户给的几条需要精确化：

| 说法 | 核对结果 | 证据 |
|---|---|---|
| app 不能 `fork`/`exec` | **`exec` 的限制是明确的**：target API 29 起不能 exec app home 中的文件；SELinux 还禁止敏感 app 域从 `/data` 执行。`fork` 本身不是 AArch64 的独立 syscall（`fork` 由 `clone(SIGCHLD)` 实现），线程创建也走 `clone`；不能简单说“fork 被禁”。 | [E8][E9] |
| 不能 exec 任意二进制 | app 域可以执行部分系统域可执行文件（SELinux 有 `shell_exec`/`toolbox_exec` 规则），但**不能执行 app 自己写的可执行文件**；这是 W^X 的核心 | [E9] |
| `dlopen` 只能加载 `lib*.so` 且从 APK 内 | **太强**。`extractNativeLibs` 对非 debuggable app 只复制 `lib*.so` 命名的文件（API ≤ 35）；`dlopen` 还能直接从 APK 内加载页对齐、未压缩的 `.so`（API 23+），也可以从 app native lib 目录加载。真正的限制是：API 24+ 不能加载非 NDK 的私有平台库；Android 10 起不能把可写文件映射成 `PROT_EXEC` 再改盘。 | [E13] |
| `/proc`、`/sys` 部分受限 | **`/proc/net/{tcp,tcp6,udp,udp6}` 对 app 域是 `neverallow`，shell 域可读**；`/proc/<pid>/maps` 的格式在 Android 10 有变化。`/sys` 没有逐条验证，不要依赖固定路径。 | [E9][E8] |
| app 必须有 `libc` 初始化才能跑裸 syscall | **不需要**。裸 `_start` 由内核直接进入；只有使用 bionic/libc 时才需要 `__libc_init`/TLS。当前 165 B hello 就是反例。 | [E14] |

### 1.6 `_start` 与 libc 初始化：到底需不需要

不需要。内核的 ELF 加载路径是：

1. `fs/binfmt_elf.c` 的 `create_elf_tables()` 把 `argc/argv/envp/auxv` 放到新栈上；[E14]
2. `START_THREAD(elf_ex, regs, elf_entry, bprm->p)` 进入 `e_entry`；[E14]
3. arm64 的 `start_thread()` 设置 `regs->pc = pc`、`regs->sp = sp`，并把通用寄存器清零。[E15]

所以：

- 如果 ELF 没有 `PT_INTERP`，内核直接把 PC 设到 `e_entry`，**不会调用 bionic 的 `__libc_init`**。
- 裸程序只要不访问 TLS、不使用 libc 全局状态，就不需要初始化。
- 反过来，如果走 B/C（bionic 静态或动态），`libc_init_static`/`libc_init_dynamic` 才会设置 TLS/stack protector；这是“用 libc”的成本，不是“跑 syscall”的成本。

**唯一要小心的**：`clone` 出来的线程没有设置 TLS（当前 `--target arm64` 也不支持 `spawn`/线程）。如果以后在 Android 上接线程，必须像 bionic 一样设置 `TPIDR_EL0`，否则任何 TLS 访问都会崩。

### 1.7 PIE、16 KB 页、段权限：当前产物与 Android 的差距

当前 `--target arm64` 的 ELF：

```text
Type: EXEC
Machine: AArch64
1 × PT_LOAD  off=0 vaddr=0x400000  flags=RWE  align=0x1000
```

Android 侧的要求/趋势：

| 项 | 现状 | 需要做什么 | 证据 |
|---|---|---|---|
| PIE | `ET_EXEC`；HEAD 的手搓 hello 是 `ET_DYN`，但没接进编译器 | 产品化改为 `ET_DYN`；全局/函数地址改 `ADRP+ADD`；vtable 槽启动期按链接地址算 load_bias 修正（88 行 PoC） | [E6][E7][E23] |
| 16 KB 页 | `p_align=0x1000` | 至少 `p_align=0x4000`；`p_offset`/`p_vaddr` 同余；GNU_RELRO 结尾 16 KB 对齐（若以后加 RELRO） | [E16] |
| W^X | 单段 `RWE` | 拆成 `R-X` 代码段 + `RW-` 数据段；加 `PT_GNU_STACK`（RW，非执行） | [E13] |
| 段头 | 无 section header | 静态可执行文件不经过 linker，不是硬要求；但若做 JNI `.so`，API 26+ linker 会检查 `e_shentsize` 等 | [E13] |
| BTI/PAC | 未发射 `BTI`/PAC | 独立 adb 程序不强制；JNI `.so` 在 Android 12+ 的 BTI 设备上需要按 linker 的映射属性处理 | [E13] |

**判断**：如果只做 `/data/local/tmp` 的开发验证，当前 `ET_EXEC`/RWE/4 KB 也能先跑；如果要做“Android 产品目标”，PIE + 16 KB + 拆段是必须补的，不是可选项。

### 1.8 可执行文件放哪：`/data/local/tmp` 的边界

`/data/local/tmp` 是 `adb shell` 的开发验证路径，SELinux 明确允许 shell 域执行：

```text
allow shell shell_data_file:file rx_file_perms;
```

[E9]（`shell.te` 的 `/data/local/tmp` 段）

可用流程：

```bash
adb push build/hello_a64 /data/local/tmp/qhello
adb shell chmod 755 /data/local/tmp/qhello
adb shell /data/local/tmp/qhello
adb shell '/data/local/tmp/qhello; echo rc=$?'
```

注意：

- 这不是“装了一个 Android app”，只是 shell 域里的一个原生进程；没有 Activity/APK/JNI。
- 从 app 进程里 `Runtime.exec("/data/local/tmp/qhello")` 不可行：app 域没有该路径的执行权限，且 Android 10+ 对 app home 的 exec 也有限制。[E8][E9]
- 如果产品要求“用户在手机上点开一个 app”，路线 A 的 adb 形态不够，必须走 A3（JNI `.so`）或 C（bionic/JNI）。

### 1.9 相对当前 x86-64 静态 ELF，aarch64 到底要改什么

| 层 | 现状（x86-64 / 当前 A64） | AArch64 需要改 | 是否已具备 |
|---|---|---|---|
| 指令编码 | x86-64 编码器；A64 已有 805 行发射器 + 490 行独立编码器 | 无新增指令集需求；补缺失 IR 形态（f64/map/chan/spawn） | ✅ 基础编码；🟡 特性 |
| ELF 头 | `e_machine=183` 已正确；当前 `ET_EXEC` | 产品化改 `ET_DYN`；`p_align=0x4000`；必要时 section headers | 🟡 头字段有，PIE/16K 未接 |
| 段布局 | 单 PT_LOAD，`RWE`，`align=0x1000` | 拆 `R-X` + `RW-`；加 `PT_GNU_STACK`；16 KB 对齐 | ❌ |
| 重定位 | 无重定位；全局/函数地址是绝对 `movz/movk` | PIE 下要么 PC 相对（`adrp/add`），要么启动时按 load bias 修所有绝对地址 | ❌ |
| syscall | 表已列；`*at` 参数顺序错；`poll`/`epoll_wait` 名字错 | 修 `mkdirat/unlinkat/faccessat`；`ppoll`；`epoll_pwait`；`exit_group` | 🟡 表有，ABI 未修 |
| ABI 约束 | x86-64 调用约定；A64 用 x0-x7 | x18 保留给 shadow call stack（当前池已排除）；SP 16 字节对齐；线程要设 `TPIDR_EL0` | 🟡 部分 |
| 验证 | Python 模拟器 + qemu | 真机 `/data/local/tmp`；API 21/29/35；16 KB 页 | ❌ 未做 |

**一句话**：指令编码和 ELF 头不是从零；**PIE 重定位 + 段权限/16 KB + `*at` ABI + 真机验证**才是 Android 适配的实际改动面。

---

## 2. aarch64 syscall 对照表（Quelmara 实际用到的）

### 2.1 表

编号依据 Linux v6.6 的 `include/uapi/asm-generic/unistd.h`；arm64 的 `arch/arm64/include/uapi/asm/unistd.h` 只是 `#include <asm-generic/unistd.h>` 并打开若干 `__ARCH_WANT_*`。[E10][E11]

| 用途 / Quelmara 名 | x86-64 | aarch64 | aarch64 真实入口 | 备注 |
|---|---:|---:|---|---|
| `read` | 0 | **63** | `read` | 3 参数；stage0 用 |
| `write` | 1 | **64** | `write` | 3 参数；stage0 用 |
| `openat` | 257 | **56** | `openat` | `(dirfd, path, flags, mode)`；stage0 用 `-100` |
| `close` | 3 | **57** | `close` | 1 参数 |
| `lseek` | 8 | **62** | `lseek` | 3 参数；stage0 多传的 0 被忽略 |
| `mmap` | 9 | **222** | `mmap` | 6 参数；offset 单位是字节（不是页） |
| `munmap` | 11 | **215** | `munmap` | qlmc 用；stage0 未用 |
| `brk` | 12 | **214** | `brk` | **Quelmara 未用**；用户表里有，列此备查 |
| `clone` | 56 | **220** | `clone` | 5 参数；stage0 传 6 个，多出的被忽略 |
| `wait4` | 61 | **260** | `wait4` | 4 参数；多传忽略 |
| `sched_yield` | 24 | **124** | `sched_yield` | 0 参数 |
| `nanosleep` | 35 | **101** | `nanosleep` | `struct timespec` 16 B |
| `clock_gettime` | 228 | **113** | `clock_gettime` | `struct timespec` 16 B |
| `getpid` | 39 | **172** | `getpid` | 0 参数 |
| `exit` | 60 | **93** | `exit` | **只结束当前线程**；单线程程序可用 |
| `exit_group` | 231 | **94** | `exit_group` | qlmc 用；多线程/进程退出应改成它 |
| `socket` | 41 | **198** | `socket` | 3 参数 |
| `bind` | 49 | **200** | `bind` | 3 参数 |
| `listen` | 50 | **201** | `listen` | 2 参数 |
| `accept` | 43 | **202** | `accept` | 3 参数；不是 `accept4`（242） |
| `connect` | 42 | **203** | `connect` | 3 参数 |
| `getsockname` | 51 | **204** | `getsockname` | 3 参数 |
| `getpeername` | 52 | **205** | `getpeername` | 3 参数；qlmc 用 |
| `sendto` | 44 | **206** | `sendto` | 6 参数 |
| `recvfrom` | 45 | **207** | `recvfrom` | 6 参数 |
| `setsockopt` | 54 | **208** | `setsockopt` | 5 参数 |
| `mkdir` / `mkdirat` | 83 | **34** | **`mkdirat`** | **ABI 不同**：aarch64 是 `(dirfd, path, mode)`；当前发射是 `(path, mode, 0...)`，会 `EFAULT` |
| `unlink` / `unlinkat` | 87 | **35** | **`unlinkat`** | **ABI 不同**：`(dirfd, path, flags)`；当前发射同样错位 |
| `access` / `faccessat` | 21 | **48** | **`faccessat`** | **ABI 不同**：`(dirfd, path, mode, flags)`；当前发射同样错位 |
| `poll` | 7 | **—** | **`ppoll` = 73** | aarch64 没有 `poll`；`ppoll` 是 5 参数（含 timespec/sigmask） |
| `futex` | 202 | **98** | `futex` | `std/park_linux.qma:49-58` 已按架构分支 |
| `epoll_create1` | 291 | **20** | `epoll_create1` | qlmc 用 |
| `epoll_ctl` | 233 | **21** | `epoll_ctl` | qlmc 用 |
| `epoll_wait` | 232 | **22** | **`epoll_pwait`** | **aarch64 没有独立 `epoll_wait`**；22 是 `epoll_pwait`，6 参数（末尾 sigmask/sigsetsize 传 0） |
| `eventfd2` | 290 | **19** | `eventfd2` | qlmc 用；2 参数 |
| `timerfd_create` | 283 | **85** | `timerfd_create` | qlmc 用 |
| `timerfd_settime` | 286 | **86** | `timerfd_settime` | qlmc 用 |
| `io_uring_setup` | 425 | **425** | `io_uring_setup` | 编号相同；Android 策略可能不允许 |
| `io_uring_enter` | 426 | **426** | `io_uring_enter` | 同上 |
| `io_uring_register` | 427 | **427** | `io_uring_register` | 同上 |

> 行号：kernel v6.6 的 `read` L172、`write` L174、`openat` L158、`epoll_create1` L77、`epoll_ctl` L79、`epoll_pwait` L81、`socket` L522、`clone` L566、`mmap` L570、`exit` L258、`exit_group` L260、`wait4` L631、`futex` L270、`ppoll` L194、`mkdirat` L105、`unlinkat` L107、`faccessat` L142、`io_uring_*` L759-763。[E10]

### 2.2 三个必须纠正的点

1. **`epoll_wait=22` 不准确**：AArch64 的 22 是 `epoll_pwait`。`epoll_wait` 是 libc 包装（内部调 `epoll_pwait(..., NULL, 0)`）；裸 syscall 不能按 5 参数发。qlmc 的 `SYS_EPOLL_WAIT = 232` 是 x86-64 编号，**qlmc v5.62（A64-3b）已改成「22 + 补 sigmask=NULL / sigsetsize=8」**（`_bi_epoll_wait_elf` 的 A64 分支，三端判据 `tests/a64_epoll_test.py`）。
2. **`poll=7` 在 aarch64 不存在**：只有 `ppoll=73`（5 参数）。`tcp_send_n_to` 在 qlmc v5.62（A64-3b）已分叉成 `_a64_poll_ppoll`（毫秒 → `struct timespec*`，补 sigmask/sigsetsize）；stage-0 侧的 A64 仿真后端仍是 x86-64 gate（`tools/stage0/qlm_native.py:4409-4425`），移植时要同样处理。
3. **`mkdir`/`unlink`/`access` 在 aarch64 不存在**：只有 `mkdirat=34`/`unlinkat=35`/`faccessat=48`。qlmc v5.62（A64-3a）已在调用点补 `AT_FDCWD`；`tools/stage0/qlm_native.py:4088-4173` 的 A64 仿真后端仍按 x86 的 2/2/3 参数顺序发，会得到 `EFAULT` —— 属 stage-0 侧未移植项（qlmc 三端判据不覆盖它）。

### 2.3 已用 syscall 的覆盖检查

- 阶段 0 的 `SYSCALLS["aarch64"]` 覆盖了 25 个名字（`tools/stage0/qlm_native.py:12829-12836`）；上表把 qlmc/io_uring 额外用到的也列了。
- 阶段 0 **没有** `exit_group`/`munmap`/`getpeername`/epoll/timerfd；这些是 qlmc 的运行时才需要。
- `brk` 在用户表里出现，但 Quelmara 的分配器走 `mmap`，没有用 `brk`；不要为了“对齐表”去发 `brk`。
- `poll` 在阶段 0 只用于 `tcp_send_n_to`，该内建已 gate 到 x86-64；所以 Android 的 socket 基本收发不受影响，但“发送超时”要另写 `ppoll`。

---

## 3. 三条路线权衡

> 人日按“一个熟悉 Quelmara 后端 + Android 的工程师”估算；版本按“一个版本 1–2 周、可独立验证”估算。数字是区间，不是承诺。
> 前提：**“能跑”= `/data/local/tmp` 独立程序；“能装”= APK 内 JNI `.so`**。两者工作量差一个量级，不能混为一谈。

### 3.1 路线 A：aarch64 裸 syscall 后端

**形态**：与现在 x86-64 ELF 同构；AArch64 指令编码 + ELF 写出 + `svc`；无 libc、无解释器。

**现状**：阶段 0 已有 805 行发射器 + 独立编码器 + 165 B PIE hello；阶段 0 的 `--target arm64` 仍是 ET_EXEC；qlmc 没有 A64 发射层。PIE 迁移已有并发轨的 88 行单文件 PoC（+61/−27）与 27 程序差分，唯一需要运行期机制的是 vtable 槽（`docs/handoff/A64-PIE-MIGRATION.md`）；它不是“重写寻址层”。

**工作量拆分**：

| 阶段 | 内容 | 人日 | 版本 |
|---|---|---:|---:|
| A0 | 阶段 0 的 Android 验证：修 `*at` ABI、`exit_group`、把 `ET_DYN` 接进 `--target arm64`（含 88 行 PIE 迁移 + 42 行模拟器补丁）、16 KB 对齐、拆 R-X/RW、`PT_GNU_STACK`；真机跑 hello/fib/socket | **5–8** | 2–3 |
| A1 | qlmc A64 发射层（子集：整型/字符串/vec/struct/interface；不含线程/网络） | **15–22** | 3–4 |
| A2 | qlmc A64 全量对齐（f64、map/chan/spawn、parfor、socket/epoll、异常边界） | **10–18** | 2–3 |
| A3 | APK 内 JNI `.so`：位置无关、section headers、`JNI_OnLoad`、W^X/16 KB、Android linker 元数据 | **15–25** | 3–4 |
| **A 合计（独立程序，A0+A1+A2）** | 纯 Quelmara 产品链的 Android 独立程序 | **30–48** | **7–10** |
| **A 合计（含 APK，A0–A3）** | 独立程序 + JNI | **45–73** | **10–14** |

**优点**：保持“无 libc、无 LLVM/GCC/CRT”的产品定位；QuIR/优化/分配器 100% 复用；阶段 0 的资产直接可用。
**风险**：qlmc 的 A64 发射层是真正的大头；PIE 需要把全局/函数地址从绝对 `movz/movk` 改成 PC 相对或启动时 relocate；`*at`/`ppoll`/`epoll_pwait` 的 ABI 差异会持续咬人。

### 3.2 路线 B：通过 NDK 编译（生成 C → clang）

**形态**：`--target android` 生成 C99，调用 NDK 的 `aarch64-linux-android21-clang`，产出 bionic 动态/静态可执行文件或 `.so`。

**现状**：仓库有 `--target c`，但文档明确“仅交叉验证/自举对拍，不是产品链路”，且 C 后端不支持 `interface`/`impl`。[E17]

| 阶段 | 内容 | 人日 | 版本 |
|---|---|---:|---:|
| B0 | NDK 探测 + `--target android` + 编译 `hello`/`fib`；把 NDK clang 路径做成配置 | **3–5** | 1–2 |
| B1 | C 后端补到可承载 Android 产物（interface/impl、线程/网络、运行时差异） | **15–25** | 3–5 |
| **B 合计** | Android 可执行 + 可用子集 | **18–30** | **4–7** |

**优点**：最快出可运行产物；bionic 提供 DNS/线程/文件等完整能力；NDK 工具链成熟。
**代价/否决理由**：
- 直接违背 `docs/00-convention.md` §0 的“核心实现必须用 Quelmara 自己写”；C 后端会变成第二条产品链，长期双维护。
- C 后端当前是“对拍参考”，`interface`/`impl` 缺失；把它补成产品后端的工作量并不比 A1 小。
- 生成 C 的运行时语义与自研后端可能分叉；一旦 Android 成为产品目标，测试矩阵要同时覆盖 C 与自研后端。
- **可以作为 CI 的“第二意见”**：用 NDK clang 编同一段语义的 C，做行为对拍；但不发货。

### 3.3 路线 C：aarch64 + 动态链接 Bionic（`libc.so` / linker64）

**形态**：产 `ET_DYN` PIE，带 `PT_INTERP=/system/bin/linker64`、`.dynamic`/`.dynsym`/`.dynstr`/`.rela.dyn`、PLT/GOT，使用 bionic libc；或进一步做成 JNI `.so`。

**现状**：仓库没有动态链接/重定位/PLT 基础设施；当前 ELF 是单段静态。

| 阶段 | 内容 | 人日 | 版本 |
|---|---|---:|---:|
| C0 | 动态 ELF 写出：`.dynamic`、动态符号表、`R_AARCH64_RELATIVE/GLOB_DAT/JUMP_SLOT`、PLT/GOT、`PT_INTERP` | **12–18** | 3–4 |
| C1 | bionic 启动：`__libc_init`/TLS/init_array/stack protector；`linker64` 兼容；section headers、W^X、16 KB、SONAME | **8–12** | 2–3 |
| C2 | JNI/APK 集成与测试（若目标是 app） | **8–15** | 2–3 |
| **C 合计（独立程序，C0+C1）** | 动态 Bionic 可执行 | **20–30** | **5–7** |
| **C 合计（含 JNI，C0–C2）** | APK 内 `.so` | **28–45** | **7–10** |

**优点**：拿到完整 libc（DNS、pthread、stdio）；JNI/APK 路线成熟；不必自己维护 TLS/启动。
**代价**：
- 与“无 libc”的定位冲突；动态 linker 的兼容性（API 21/24/26/29 的不同检查）会成为长期负担。
- 需要实现重定位/PLT/GOT，工作量不比 A1 小；但比 A2 的“全语言特性”更可控。
- 如果只是“在 Android 上跑一个独立程序”，C 的复杂度高于 A0；如果是“装进 APK”，C 反而是正路。

### 3.4 一张表对比

| 维度 | A 裸 syscall | B NDK/C | C 动态 Bionic |
|---|---|---|---|
| 产品纯度 | ✅ 最高 | ❌ 违背 §0 | ⚠️ 引入 libc |
| Android 独立程序 MVP | **5–8 人日** | 3–5 人日 | 20–30 人日 |
| 产品链全量 | 30–48 人日 | 18–30 人日 | 20–30 人日 |
| APK 内 JNI | 15–25 人日（A3） | 10–20 人日（C 后端） | 8–15 人日（C2） |
| 版本数 | 7–14 | 4–7 | 5–10 |
| 主要风险 | qlmc A64 发射层；PIE/ABI 差异 | 双产品链；C 后端不完整 | 重定位/linker 兼容；定位冲突 |
| 建议 | **主路线** | 只做 CI 对拍 | 仅当“APK/JNI”是硬需求 |

**推荐：A。** 但必须按“先独立程序、后产品链、最后 APK”的顺序，不要把 A3 的 JNI 成本藏进 A0。

> 注意：C 的总人日**不一定**比 A 高（上表 C 的 20–30 甚至低于 A 的 29–47）；否决 C 的主要理由是产品定位（引入 libc/动态 linker）与长期兼容性，而不是工程量。如果决策者只按“最快装进 APK”排序，C 可能优于 A3，这一点要单独拍板。

---

## 4. 推荐路线与分阶段计划

### 4.1 推荐

**A（aarch64 裸 syscall）作为唯一产品方向**，理由：

1. 与项目“无 libc/无 LLVM/GCC/CRT”的定位一致；`docs/00-convention.md` §0 要求核心用 Quelmara，B 直接违反。
2. 阶段 0 已有 805 行发射器 + 490 行独立编码器 + 165 B PIE hello；A0 的边际成本最低。
3. Android 的 syscall 差异是**有界**的（表已列全），而 qlmc 的 A64 发射层是**可分解**的；C 的动态 linker 兼容性反而更不可控。
4. 如果未来必须进 APK，A3 仍可复用同一套 A64 编码/运行时，只是加位置无关和 JNI 壳；B 则要永久维护第二条链。

**B 只作为 CI 的“第二实现”**：用 NDK clang 编 C 版对拍，不进入产品链路。
**C 暂不做**：除非“必须装进 APK 且必须用 bionic 的 DNS/线程”成为硬需求；那时 C 比 A3 更现实。

### 4.2 分阶段计划（每阶段都能验证一件事）

| 阶段 | 做什么 | 验证什么 | 人日 | 版本 |
|---|---|---|---:|---:|
| **P0** | 真机跑 HEAD 的 165 B `ET_DYN` hello（`adb push` + `chmod` + `adb shell`） | Android 内核是否接受静态 PIE、SELinux 是否允许 `/data/local/tmp` 执行 | 0.5 | 0（现有资产） |
| **P1** | 跑 `--target arm64` 的 hello/fib（当前 ET_EXEC） | 编译器产物（不只是手搓 ELF）在 Android 上能否跑；`exit`/`write`/`mmap` 是否正确 | 0.5 | 1 |
| **P2** | 修 `*at` ABI、`ppoll`/`epoll_pwait`、`exit_group`；加 socket echo + file IO 用例 | syscall 表/参数顺序在 Android 上正确；网络/文件路径可用 | 2–3 | 1 |
| **P3** | 把 `ET_DYN` 接进 `--target arm64`（88 行 PoC + 42 行模拟器补丁）；16 KB 对齐；拆 R-X/RW；`PT_GNU_STACK`；`pie_sweep` 逐字节红线 | PIE/16 KB/W^X 的 Android 兼容性；API 21/29/35 矩阵 | 2–4 | 1–2 |
| **P4** | qlmc A64 发射层子集：编码 + `_start` + 整型/字符串/vec/struct/interface | 自举产品链能产 AArch64 可执行；与 stage0 行为对拍 | 10–15 | 2–3 |
| **P5** | qlmc A64 全量：f64、map/chan/spawn、parfor、socket/epoll | 产品链功能对齐；Android 上跑真实程序 | 10–18 | 2–3 |
| **P6**（可选） | JNI `.so`：位置无关、section headers、`JNI_OnLoad`、APK 打包 | 能装进 APK；Android linker 接受 | 15–25 | 3–4 |

**建议的版本节奏**：P0–P3 合成 2–3 个版本（先把“Android 能跑”钉死）；P4–P5 用 4–6 个版本；P6 独立 3–4 个版本。

---

## 5. 验证路径：`adb shell /data/local/tmp/xxx` 能跑吗？CI 怎么跑？

### 5.1 真机 / 模拟器手动验证（最快）

```bash
# 0) 设备与探针
adb devices
python3 tools/dev/gen_hello_arm64.py -o build/hello_arm64_probe

# 1) 推入并执行
adb push build/hello_arm64_probe /data/local/tmp/qhello
adb shell chmod 755 /data/local/tmp/qhello
adb shell /data/local/tmp/qhello
adb shell '/data/local/tmp/qhello; echo rc=$?'
```

预期：

```text
hello, arm64
rc=0
```

失败排查：

| 症状 | 可能原因 | 查什么 |
|---|---|---|
| `Permission denied` | `/data/local/tmp` 标签不对，或文件不是 `shell_data_file` | `adb shell ls -Z /data/local/tmp/qhello`；应为 `u:object_r:shell_data_file:s0` |
| `Exec format error` | ELF 头/架构不对；或 `ET_DYN` 没有正确的加载偏移 | `readelf -h/-l`；确认 `e_machine=183`、`e_entry` 与 `PT_LOAD` 匹配 |
| `SIGSYS` / 立即退出 | seccomp 拦截了某个 syscall | `adb logcat -d | grep -i seccomp`；逐条缩小到 write/exit/mmap |
| `avc: denied` | SELinux 域/路径不允许 | `adb logcat -d | grep avc`；确认是 shell 域且路径在 `/data/local/tmp` |
| `No such file` | `adb push` 到了别处 / 32 位 shell 路径 | `adb shell pwd; ls -l /data/local/tmp` |

> 这台开发机当前没有 `adb`/Android 设备；上面是验证步骤，不是已执行结果。**P0 必须在有设备的环境里跑一次，才能把“qemu 能跑”升级为“Android 能跑”。**

### 5.2 qemu（不是 Android，但能挡编码/ELF 错）

```bash
qemu-aarch64 build/hello_arm64_probe
# hello, arm64
```

CI 的 Linux job 可以装 `qemu-user` 跑这一层；它验证指令编码、ELF 布局、syscall ABI，但**不验证 Android 的 SELinux/seccomp/linker**。

**验证陷阱（已实测）**：`tests/a64_emu.py` 固定从 `0x400078` 装载，且不读 ELF 的 `e_type`/`PT_LOAD`；把 `e_type` 改成 `ET_DYN` 它照跑，绝对地址/vtable 槽的 PIE bug 会被判绿。P1 改 `ADRP` 后它还会因“未实现指令”直接报错。PIE 迁移必须：① 同版补 `ADR/ADRP/LDR-literal` 解码 + 读 `e_entry`/`PT_LOAD`/BSS/随机 bias（+42 行）；② 用 `tools/dev/pie_sweep.py` 做 ET_EXEC vs ET_DYN 的 **stdout 逐字节** 红线；③ qemu 做真实 loader 冒烟。见 [E23]。

### 5.3 GitHub Actions 有没有 Android emulator？

有，但“arm64 真机级”的 CI 不是默认就能用：

| 方案 | 可行性 | 依据/限制 |
|---|---|---|
| `reactivecircus/android-emulator-runner@v2` + `arch: x86_64` | ✅ 成熟；但跑不了 arm64 产物 | [E18] |
| 同上 + `arch: arm64-v8a` | ⚠️ 可用，但镜像/API 级别有限（README 举例 API 30）；在 x86_64 host 上无法用 KVM 加速，只能 TCG，慢且不稳 | [E18] |
| GitHub `ubuntu-latest`（x86_64）+ arm64 镜像 | ❌ 不推荐：Google 明确说 ARM 镜像在 Intel/AMD 上不能用 VM acceleration | [E19] |
| GitHub **larger** Linux runner + KVM | ✅ 官方支持硬件加速；需要把 runner 用户加入 kvm 组 | [E20] |
| GitHub `ubuntu-24.04-arm`（标准 arm64 runner，4 vCPU/16 GB） | ⚠️ 原生 arm64；但嵌套虚拟化/KVM 不保证，需 `emulator -accel-check` 实测 | [E21] |
| GitHub `macos-latest`（arm64/M1，3 vCPU/7 GB） | ✅ 可用 Hypervisor.Framework 跑 arm64 镜像；分钟单价高、内存小 | [E19][E21] |
| 自托管真机（`adb` runner） | ✅ 最可靠；推荐作为发布门禁 | 需要设备与供电/USB |

**推荐 CI 分层**：

1. **每个 PR（便宜）**：`tests/a64_emu.py` + `qemu-aarch64` 跑 hello/fib/socket 的 Linux 级用例；不依赖 Android。
2. **每日/发布前（真 Android）**：`ubuntu-24.04-arm` 或 macOS arm64 上启 `arch: arm64-v8a` 的 emulator，`adb push` 后执行；先用 `emulator -accel-check` 确认 KVM/HVF。
3. **发布门禁（最可靠）**：自托管一台 arm64 真机，`adb` 跑同一脚本；覆盖 API 29/34/35 与 16 KB 页设备。

> 注意：GitHub Actions 的 `ubuntu-24.04-arm` 是 2026 年标准 runner 表中的 arm64 规格；它有没有 `/dev/kvm` 取决于宿主嵌套虚拟化，不能从“arm64”直接推出“能跑 emulator”。[E21]

---

## 6. 最小可行性验证计划（MVP）

### 6.1 最小到不能再小：一条命令 + 一个设备

**目标**：证明“AArch64 机器码 + 裸 syscall + Android 内核”这条链能跑，不涉及编译器改动。

**材料**：HEAD 的 `tools/dev/gen_hello_arm64.py` 可生成 165 B、`ET_DYN` 静态 PIE、`write(1, msg, 13)` + `exit(0)` 的 hello（`[E22]`）。先生成再推送：

```bash
python3 tools/dev/gen_hello_arm64.py -o build/hello_arm64_probe
adb push build/hello_arm64_probe /data/local/tmp/qhello
adb shell chmod 755 /data/local/tmp/qhello
adb shell '/data/local/tmp/qhello; echo rc=$?'
```

**判据**：stdout 恰好 `hello, arm64\n`，`rc=0`。

**如果连这个都失败**，先不要碰编译器；按 §5.1 查 SELinux/ELF/架构。**这一步 0.5 人日，是整个任务的 go/no-go。**

### 6.2 第二小：编译器产物（不是手搓 ELF）

```bash
python3 tools/stage0/qlm_cli.py build examples/hello.qma --target arm64 -o build/qhello
adb push build/qhello /data/local/tmp/qhello
adb shell chmod 755 /data/local/tmp/qhello
adb shell '/data/local/tmp/qhello; echo rc=$?'
```

**判据**：输出与模拟器一致；`rc=0`。

**这一步验证**：`--target arm64` 的 `_start`/`main`/`print`/`exit`/`mmap` 在 Android 上真的能跑，而不是只有手搓 ELF 能跑。**1 人日。**

### 6.3 最小 syscall 冒烟：socket + file

用 `examples/echo_server.qma` 或最小夹具：

```bash
# 终端 1：设备上跑
adb shell /data/local/tmp/qecho
# 终端 2：从 host 连
adb forward tcp:9000 tcp:9000
printf 'ping\n' | nc 127.0.0.1 9000
```

同时跑 `file_exists` / `fs_mkdir` / `fs_remove`，专门覆盖 `faccessat`/`mkdirat`/`unlinkat` 的参数顺序。

**判据**：连接成功、回显正确、`fs_*` 返回 0；没有 `EFAULT`/`SIGSYS`。**2–3 人日（含修 ABI）。**

### 6.4 从“能跑”到“能发”：PIE + 16 KB + 拆段

改 `write_elf_a64`（或新写出器）：

- `e_type=ET_DYN`；
- 全局/函数地址从绝对 `movz/movk` 改为 PC 相对（`adrp/add`）或启动时按 load bias 重定位；
- `p_align=0x4000`；`p_offset` 与 `p_vaddr` 同余；
- 代码段 `R-X`、数据段 `RW-`，`PT_GNU_STACK` 非执行；
- 加 section headers（若做 JNI；独立程序可先不加）。

**判据**：`readelf -l` 看不到 `RWE`；在 API 29 与 API 35（含 16 KB 页模拟器）上跑同一套 P0–P3 用例。**3–5 人日。**

### 6.5 qlmc 的最小 spike（产品链）

只做“能产 `print(1+1)` 的 AArch64 ELF”：

- 用 `qlm_arm64_enc.py` 的编码原语（或把它翻成 Quelmara）；
- `_start` + 一个函数 + `write` + `exit`；
- 与 stage0 产物的 stdout/exit code 对拍；
- 不接 f64/map/chan/spawn。

**判据**：qlmc 产出的 ELF 在 qemu + 真机上输出一致；`irdiff` 只对整数子集。**5–8 人日（作为 P4 的入口，不是全量）。**

### 6.6 最小计划的总结

| 级别 | 工作 | 人日 | 证明 |
|---|---|---:|---|
| L0 | 跑 HEAD 的 165 B hello | 0.5 | Android 内核 + SELinux + 静态 PIE |
| L1 | 跑 `--target arm64` hello/fib | 1 | 编译器产物可用 |
| L2 | socket + file + `*at` 修复 | 2–3 | syscall 表/ABI 正确 |
| L3 | PIE + 16 KB + 拆段 | 3–5 | 可发布的独立程序形态 |
| L4 | qlmc A64 spike | 5–8 | 产品链起点 |

**如果只能做一件事：做 L0。** 它不需要改一行代码，却能把“AArch64 能跑”从 qemu 提升到 Android。

---

## 7. 依据索引

| 编号 | 来源 |
|---|---|
| [E1] | Android NDK — Android ABIs：`https://developer.android.google.cn/ndk/guides/abis`（ABI 表、arm64-v8a、x86_64、armeabi-v7a、x86；ARMv5/MIPS r17 移除） |
| [E2] | NDK r26 changelog：`https://android.googlesource.com/platform/ndk/+/refs/heads/main/docs/changelogs/Changelog-r26.md`（Announcements：最低 API 21；未提 v7a 弃用） |
| [E3] | NDK r28 changelog：`https://android.googlesource.com/platform/ndk/+/refs/heads/main/docs/changelogs/Changelog-r28.md`（16 KiB 页默认开启） |
| [E4] | bionic `libc/Android.bp`：`https://android.googlesource.com/platform/bionic/+/refs/heads/main/libc/Android.bp`（`static_ndk_lib: true`；`libc_init_static.cpp` 注释：sets up TLS for static executables，约 L248） |
| [E5] | NDK Build System Maintainers：`https://android.googlesource.com/platform/ndk/+/refs/heads/main/docs/BuildSystemMaintainers.md`（静态库/共享库、PIE 说明约 L305、L472） |
| [E6] | bionic `linker/linker_main.cpp`：`https://android.googlesource.com/platform/bionic/+/refs/heads/main/linker/linker_main.cpp#403`（API 21 起 `e_type != ET_DYN` 报错） |
| [E7] | 同上 [E5] 的 PIE 段：Android requires PIE beginning with API 21；Clang 默认 PIE |
| [E8] | Android 10 behavior changes — “Removed execute permission for app home directory”：`https://developer.android.google.cn/about/versions/10/behavior-changes-10#execution-of-files-in-app-home-directory` |
| [E9] | AOSP SELinux：`platform/system/sepolicy/private/app.te#717`（`neverallow { appdomain -shell } proc_net_tcp_udp:file *`）、`private/shell.te#309`（`shell_data_file:file rx_file_perms`）、`private/app.te#119`（`shell_exec` 规则） |
| [E10] | Linux v6.6 `include/uapi/asm-generic/unistd.h`：`https://github.com/torvalds/linux/blob/v6.6/include/uapi/asm-generic/unistd.h`（行号见 §2.1） |
| [E11] | Linux v6.6 `arch/arm64/include/uapi/asm/unistd.h`：`#include <asm-generic/unistd.h>`（arm64 使用通用表） |
| [E12] | bionic seccomp：`https://android.googlesource.com/platform/bionic/+/refs/heads/main/libc/seccomp/seccomp_bpfs.h`（`arm64_app_filter` / `arm64_app_zygote_filter` / `arm64_system_filter`）；策略内容按 Android 版本生成，本报告未逐条列允许集，需按目标版本实测 |
| [E13] | bionic `android-changes-for-ndk-developers.md`：`https://android.googlesource.com/platform/bionic/+/refs/heads/main/android-changes-for-ndk-developers.md`（W^X API 26、section headers API 26、`lib*.so` extractNativeLibs、APK 内 dlopen、私有平台库 API 24） |
| [E14] | Linux v6.6 `fs/binfmt_elf.c`：`create_elf_tables()` L175、`START_THREAD(...)` L1347（内核直接进入 `e_entry`） |
| [E15] | Linux v6.6 `arch/arm64/include/asm/processor.h`：`start_thread()` L291-298（设置 `pc`/`sp`，清零寄存器） |
| [E16] | Android 16 KB page sizes：`https://developer.android.google.cn/guide/practices/page-sizes`（LOAD `p_align` 至少 2**14；Play 对 API 35+ 的要求） |
| [E17] | 本仓库：`docs/04-compiler.md:370-372`（C99 仅交叉验证，不支持 interface/impl） |
| [E18] | `reactivecircus/android-emulator-runner` README：`https://github.com/ReactiveCircus/android-emulator-runner`（arm64-v8a 镜像可用但 API 有限；x86_64 镜像默认） |
| [E19] | Android Emulator acceleration：`https://developer.android.google.cn/studio/run/emulator-acceleration`（ARM 镜像在 Intel/AMD 上不能用 VM acceleration；Linux 用 KVM） |
| [E20] | GitHub changelog 2023-02-23：`https://blog.github.com/changelog/2023-02-23-hardware-accelerated-android-virtualization-on-actions-windows-and-linux-larger-hosted-runners/`（larger Linux runner 支持 KVM 加速） |
| [E21] | GitHub hosted runners：`https://docs.github.com/en/actions/reference/runners/github-hosted-runners`（`ubuntu-24.04-arm` 4 vCPU/16 GB；`macos-latest` arm64 3 vCPU/7 GB） |
| [E22] | 本仓库 HEAD：`tools/dev/gen_hello_arm64.py`、`tools/dev/verify_arm64_enc.py`；`c60cc39` / `6af7175`。实测 `qemu-aarch64` 输出 `hello, arm64`、rc=0 |
| [E23] | 本仓库并发轨：`docs/handoff/A64-PIE-MIGRATION.md`（805 行旧后端绝对地址清点、A3 vtable 槽、88 行 PoC、27 程序差分、模拟器假绿、+42 行补丁、`pie_sweep.py`） |
| [E24] | 本仓库并发轨：`docs/handoff/A64-PIE-BINARY-PATCH-EXPERIMENT.md`（只翻 `e_type` 的 13 点/静默错输出/关 ASLR 无效） |

### 7.1 本仓库源码索引

| 事实 | 位置 |
|---|---|
| `--target arm64` | `tools/stage0/qlm_cli.py:19`、`:99`、`:133` |
| AArch64 发射器 / ELF 写出 | `tools/stage0/qlm_arm64.py:668-755` |
| 当前 ET_EXEC/单段/RWE | `tools/stage0/qlm_arm64.py:745-755` |
| syscall 表 | `tools/stage0/qlm_native.py:12820-12837` |
| `*at` 错误参数顺序 | `tools/stage0/qlm_native.py:4088`、`:4141`、`:4173` |
| `poll` gate | `tools/stage0/qlm_native.py:4409-4425` |
| A64 能力缺口（chan/map/spawn） | `tools/stage0/qlm_native.py:1849`、`:1859`、`:2892`；`docs/07-gaps.md:85` |
| qlmc 仅 x86-64 | `docs/06-status.md:4953`；`bootstrap/qlmc/qlmc.qma:5553-5589` |
| A64 接口执行级 | `tests/a64_iface_test.py`；`docs/06-status.md:103` |
| Python A64 模拟器 | `tests/a64_emu.py` |
| 独立编码器 + hello + 对拍 | `tools/stage0/qlm_arm64_enc.py`、`tools/dev/gen_hello_arm64.py`、`tools/dev/verify_arm64_enc.py` |

---

## 8. 未决问题（需要实测，不能写成结论）

1. **静态 `ET_EXEC` 在 Android 10+ 的 `adb shell` 下是否仍可执行？** 代码路径上 linker 不检查它，但不同 OEM 的 SELinux/内核配置可能不同；P0 用当前 `--target arm64` 的 ET_EXEC 跑一次即可回答。
2. **静态 PIE（`ET_DYN`、无 interpreter）在 Android 上是否被 linker/SELinux 接受？** HEAD 的 165 B hello 可测；这是 P0 的第二件套。
3. **`-static-pie`（bionic 静态 PIE）是否可用？** 官方文档没有明确承诺；若路线 B/C 要用，先用 NDK r28 编一个最小程序在 API 29/35 上跑。
4. **`/data/local/tmp` 在目标 OEM/Android 版本上的挂载选项**（是否 `noexec`、`nosuid`）：`adb shell mount | grep ' /data '`、`ls -Z`。
5. **Android seccomp 对 `clone(CLONE_VM|CLONE_FS|CLONE_FILES|SIGCHLD)` 的态度**：当前 parfor 用这套 flags；app 域与 shell 域可能不同。P2 用 `parfor_sum` 在真机跑一次。
6. **16 KB 页设备上的 4 KB 对齐静态程序**：Android 15 有 page-size compat 模式，但长期要求 16 KB；P3 必须在 16 KB 模拟器上跑。
7. **`io_uring` 在目标 Android 上是否可用**：MVP 不依赖；若用 `qlm_uring`，先测 `io_uring_setup` 是否 `EPERM/ENOSYS`。

---

## 9. 最终建议（给决策者的一句话）

**批准 A0（5–8 人日）先做 Android 真机 go/no-go；A0 通过后再批 A1/A2（25–40 人日）把 qlmc 的 AArch64 发射层做成产品能力。B 只用于 CI 对拍，不发货；C 暂缓，直到“必须装进 APK 且必须用 bionic”成为硬需求。**
