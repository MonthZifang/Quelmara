# v4.253 — stage-0 ELF `thread_start`：标志用错 + 句柄丢失（两个独立缺陷）

- 日期：2026-12-11
- 任务：**第一阶段「统一核心」** —— 收掉 v4.252 遗留的 stage-0 ELF 线程分叉。
- 影响面：`tools/stage0/qlm_native.py`（`CLONE_THREAD_FLAGS` / `gen_clone_jz`）、
  `docs/07-gaps.md` §4.15b、`docs/06-status.md`。

## 发现

v4.252 把 stage-0 的 ELF `thread_start` 缺陷记成「`spawn_child` 收尾发裸
`exit(60)`，`CLONE_THREAD` 下子线程退出会终止整个进程组」。**这条归因是错的**，
实测后拆成两个互相独立的缺陷。

先验第一半：Linux 上 `exit(2)`（syscall 60）**只结束调用线程**，
`exit_group(231)` 才终止整个线程组。`spawn_child` 发的正是
`mov rax,60; syscall`，本身没有「带走进程组」的问题。所以
`t197` / `s_thread_arg` 的失败另有原因。

### 缺陷一：标志用错 —— 造的是子进程，不是线程

`thread_start` 走的是 `CLONE_FLAGS = 0x511`：

```
0x001 VM  0x010 FILES  0x100 SIGCHLD  0x400 FS
```

**没有 `CLONE_THREAD`（0x10000）**。于是每次 `thread_start` 实际 `clone` 出一个
**独立子进程**，而不是线程。`thread_start` 从无 `join` 语义，没人 `wait4`，
子进程退出即变僵尸。

实测（每次 40 次 `thread_start`）：

| 指标 | `0x511`（旧） | `0x50F00`（新） |
|---|---|---|
| `/proc/$pid/task/*` 线程数 | **1** | **= 启动数** |
| `/proc/$pid/task/$pid/children` | 列出全部子进程 | **空** |
| 僵尸（`Z` 态）进程 | **40** | **0** |

`0x50F00` = `VM|FS|FILES|SIGHAND|THREAD|SYSVSEM`，与 qlmc 的
`CLONE_THR_FLAGS` 同构。`SIGCHLD` 必须去掉（线程不是子进程，置位会让
`SIGHAND` 冲突），`SIGHAND`/`THREAD`/`SYSVSEM` 是 `CLONE_THREAD` 的强制配套。

### 缺陷二：句柄丢失 —— clone 后的发射顺序（与标志无关）

clone 父子从**同一条指令流**续跑，靠返回值区分。朴素的发射序列是：

```
syscall            ; clone → rax = 子 pid（父）或 0（子）
mov [slot], rax    ; 先写回栈槽
test rax, rax
jz  child
```

在 `CLONE_VM` 下父子共享该栈槽，**子线程会把 0 写进去**，父线程随后读回 0 ——
于是 `thread_start` 返回 0，`t197` 的 `assert(h1 != 0)` 当场失败。
这个缺陷**独立于标志**：只把 `0x511` 换成 `0x50F00` 而不修发射顺序，
`t197` / `s_thread_arg` 仍 rc=1（已实测）。

修法：`clone` 与紧随的 `jz` **融合发射**（`gen_clone_jz`），先按**活的 rax**
分流，只在**父路径**上 commit 到栈槽：

```
syscall
test rax, rax
jz  child          ; 子：rax==0，跳去跑入口
mov [slot], rax    ; 父：此刻 rax 是活的子 pid，commit
jmp after
child: ...
after: ...
```

## 修法

| 位置 | 改动 |
|---|---|
| `tools/stage0/qlm_native.py` | 新增 `CLONE_THREAD_FLAGS = 0x50F00`；`thread_start` 用它，`spawn`/`parfor` 保持 `0x511` |
| `tools/stage0/qlm_native.py` | 新增 `gen_clone_jz`：`clone`+`jz` 融合，先分流后 commit |
| `docs/07-gaps.md` §4.15b | 把「独立、未修」的错归因改成两个缺陷的实测记录 |

**`spawn` / `parfor` 故意不动 `0x511`**：它们靠 `wait4` 回收、有 join 语义，
而 `wait4` 在**真线程**上返回 `ECHILD`（非子进程不可 wait）。两者语义不同，
不能一并改 —— 这是修这块最容易踩的坑。

## 验证

| 项 | 结果 |
|---|---|
| `tests/elf_diff.py`（改前 / 改后） | **FAIL=3 → FAIL=1**；`s32_thread` / `thread_arg` 由 FAIL 转 PASS |
| `t197_qlmc_thread` stage-0 ELF 连跑 8 次 | **8/8 PASS**（改前按 v4.252 记录 8/8 败） |
| `s_thread_arg` stage-0 ELF 连跑 8 次 | **8/8 PASS** |
| 僵尸 / 线程数实测 | 僵尸 40 → **0**；`Threads` 1 → **= 启动数** |
| `check_docs.py` | **PASS** |
| `bootstrap_test.py --strict` | **PASS**：stage-2 == stage-1 **61/61 组**；不动点 stage-2 == stage-3 **PASS** |
| `qlmc_test.py` | **PASS=148 FAIL=0** |
| 覆盖率 `tools/dev/qlmc_coverage.py` | **70/70** |

`elf_diff.py` 剩下的 `FAIL=1` 是 **`s22_f64print`**，与本次改动无关：qlmc 的
ELF 后端不支持需要 19 位以上小数的 f64 字面量（编译期算不出位模式时落到
运行库 `strtod`，而 ELF 没有 IAT 表）。** stash 掉本次改动后实测同样是 FAIL=1
（该项），可确认为既有的 ELF f64 能力分叉**，留待后续版本。

## 附带：`s51_fs` 的过期平台标记（v4.253 一并收掉）

`s51_fs.qma` 头部标着 `// qmp:platform elf   ← 只在 Linux 上可编译（PE 侧
fs_mkdir/fs_remove 未接）`。**从 v4.250 起就过期了**：那一版已经给 qlmc 的 PE
侧接上 `CreateDirectoryA` / `DeleteFileA`（`docs/02-language.md:986` 有记）。
标记留在原地，于是这条夹具在 Windows 上被 `bootstrap_test.py` 整条跳过，
**一条早就能跑的交叉验证被白扔掉**。

实测（本机 wine，`--target win` + `--target native` 各编一次）：

| 侧 | 输出 |
|---|---|
| PE（wine 跑） | 16 行 |
| ELF（native 跑） | 16 行 |

**逐行一致**（`diff` 无差异）；stage-1 与 stage-2 编出的 PE 产物
`cmp` **逐字节相同**。因此移除标记不会把平台边界误判成回归，
反而让这条夹具在 Windows 矩阵里重新参与编译期等价比对。

## 附带：`fs_mkdir` 头部注释与实现自相矛盾

`tools/stage0/qlm_native.py:3829` 的注释写「已存在也算失败，与 POSIX 同」，
而同一函数体（`:3854` 起）的实现是 v4.233 的**幂等**语义（`-EEXIST` 算成功）。
代码与文档（`docs/02-language.md:986`「mkdir 幂等」）都站在实现这一侧 ——
是注释没跟着 v4.233 改。已订正注释。

## 遗留

- `s22_f64print` 的 ELF f64 精度能力分叉（既有，独立于本版）。
- stage-0 的 `thread_start` 在 ELF 上现在能用，但仍无 `join` 语义 —— 与 Win32
  `CreateThread` 侧同口径（要 join 请用 `spawn`/`join`）。