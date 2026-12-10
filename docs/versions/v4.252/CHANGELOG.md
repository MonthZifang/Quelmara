# v4.252 — `thread_start` 的 ELF 分叉：qlmc 在 `--target elf` 上根本编不出

- 日期：2026-12-10
- 任务：**第一阶段「统一核心」** —— 扫内建/语言特性的语义分叉（续 v4.251）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_bi_thread_start`）、新夹具
  `tests/selfhost/s67_thread_elf.qma`、`tests/qlmc_test.py`、`docs/07-gaps.md`。

## 发现

`thread_start(fn, arg)` 是 v2.12 起就在的内建（Win64 IOCP reactor 的线程入口
ABI），但它的实现**无条件**发 `CreateThread`（`OP_CALLIAT I_CREATE`）。在
`--target elf` 上这必然撞 **v4.236 的发射期门禁**：

```
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 4 = CreateThread）
  这通常意味着某个内建缺少 `if fc.target == 1` 的 ELF 分支。
```

于是同一份源在两侧分叉：**stage-0 `--target native` 能编，qlmc `--target elf`
编不出**。这正是 `07-gaps.md` §4.2b 结尾那条纪律要防的形态——"新增内建必须
同时加 ELF 夹具"——它在 v4.236 加门禁时漏了这一条，漂移一直在。

**分叉是真的（用 git HEAD 的旧源实测）**：

| 编译器 | 源 | 命令 | 结果 |
|---|---|---|---|
| 旧 qlmc（`git show HEAD:bootstrap/qlmc/qlmc.qma` 重编） | `tests/t197_qlmc_thread.qma` | `build --target elf` | ❌ 内部错误（槽 4 = CreateThread） |
| 新 qlmc（本版 `build/qlmc.exe`） | 同上 | `build --target elf` | ✅ 8564 字节，子集 S12；连跑 3/3 输出 `handles=ok / bits=15 / cnt=4 / cnt2=3 / done` |

## 修法

在 `_bi_thread_start` 里按 `fc.target` 分流：`fc.target == 1`（ELF）时不再发
`CreateThread`，改走 `spawn` 已经走通的 `RT_SPAWN_ELF`（`clone(CLONE_THREAD)`
+ futex 蹦床）。块布局与 PE 侧一致：

```
[0]=返回值  [8]=入口  [16]=n  [24]=done  [32..]=实参
```

先显式清 `[24]=0`（bump 分配器不保证归零），再 `OP_CALLRT RT_SPAWN_ELF`，
返回其句柄。`thread_start` 没有 `join` 语义，`done` 只为让蹦床收尾一致地置位。
PE 路径逐字节不变（`fc.target == 1` 分支之外原样保留）。

## 新增夹具 `tests/selfhost/s67_thread_elf.qma`

8 个线程各写**独占**的 16 字节槽（共享但不相交、无数据竞争，结果确定），
钉四件事：

1. `thread_start` 返回非 0 句柄；
2. 线程收到**各自的** `arg`（8 个各传不同指针，写回自己那份槽）；
3. 多线程并发写同一块内存的不同槽、不串写；
4. 可重复调用（第二批 4 个仍正确）。

两侧（stage-0 native 与 qlmc elf）实跑输出一致：`handles=ok / filled=8 /
acc=84 / second=4 / done`。注册进 `tests/qlmc_test.py` 的 `CASES`（PE 逐字节
对拍 stage-0），并因位于 `tests/selfhost/` 自动进入 `tests/elf_diff.py`
（ELF 逐字节对拍）——`elf_diff.py thread_elf` → **PASS（逐字节一致，41 字节）**。

## 验证

| 项 | 结果 |
|---|---|
| `tests/check_docs.py` | PASS（索引/版本号同源等） |
| `tests/bootstrap_test.py --strict` | PASS：stage-2 == stage-1 **61/61 组**；不动点 stage-2 == stage-3 **PASS** |
| `tests/qlmc_test.py` | **PASS=148 FAIL=0**（含 `s32_thread` / `thread_arg` / `thread_elf`） |
| 覆盖率 `tools/dev/qlmc_coverage.py` | **70/70** |
| 手测：新 qlmc `build tests/t197_qlmc_thread.qma --target elf` 后执行 | 3/3 输出正确 |

## 遗留（独立、未修，不在本版范围）

**stage-0 的 ELF `thread_start` 本身不可靠**。stage-0 的 `spawn_child` 收尾发的是
裸 `exit(60)`（syscall 60），而 `CLONE_THREAD`（`CLONE_FLAGS = 0x511`）下子线程
退出会**直接终止整个进程组**、不等兄弟线程。**8 次实测**（两侧产物各跑 8 遍）：

| 夹具 | stage-0 ELF 失败 | qlmc ELF 失败 |
|---|---|---|
| `tests/t197_qlmc_thread.qma` | **8/8** | 0/8 |
| `tests/s_thread_arg.qma` | **7/8** | 0/8 |
| `tests/selfhost/s67_thread_elf.qma`（本版新） | 0/8 | 0/8 |

即旧夹具在 stage-0 ELF 上几乎必挂、qlmc ELF 侧稳过。因此 `tests/elf_diff.py` 里
跨 `t197` / `s_thread_arg` 的 ELF 对拍目前会 FAIL（差异来自 **stage-0 侧**）——
属 **stage-0 待办**，与 v4.252（只改 qlmc）无关。修法应是 stage-0 的 `spawn_child`
在 `CLONE_THREAD` 下改用 `exit_group` 语义（或按 `CLONE_THREAD` 是否置位选退出号），
且每个线程要有独立栈——留待后续版本。

> 注：`s67_thread_elf` 在 stage-0 ELF 上反而 0/8 失败，是因为 8 个线程互不依赖
> 彼此的写、主线程 `join` 前轮询到"全部写回"即走；`t197` / `s_thread_arg` 更脆弱
> 的点在于兄弟线程尚未全部起来时首个线程就 `exit(60)` 带走进程组。
