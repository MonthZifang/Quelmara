# v4.269 — stage-0 ELF 的 fork 窗口：两连 parfor 归约翻倍（分叉 ⑫）

- 日期：2026-12-12
- 版本：v4.269
- 任务：**stage-0 代码生成正确性**（独立版本；调查记录见
  `build/impl/INVESTIGATION.md`，本版只做修复与门禁）。
- 影响面：`tools/stage0/qlm_native.py`（三处 ELF `clone` 发射点前加
  `forkguard` label；`gen_clone_jz` 的融合条件升级成编译期断言）；
  新增 `tests/selfhost/s88_parfor_twice.qma`；`tests/qlmc_test.py`
  （`CASES` 末尾追加）；`tests/run_native_tests.sh`（新增 [4b] 段）。

## 缺陷

stage-0 → native/ELF，**同一函数里两个连续 `parfor`** 时，第一个归约被算成 2 倍：

```quelmara
let mut a = 0
parfor i in 0..12 { a += i }
let mut b = 0
parfor i in 0..5 { b += i }
print(a)   // 应为 66；修前 native 打 132
print(b)   // 10，正确
```

| 格 | 修前实测 |
|---|---|
| stage-0 → native/ELF | **132, 10**（错） |
| stage-0 → PE | 66, 10 ✅ |
| qlmc → PE / ELF | 66, 10 ✅ |

不崩、不报错、无诊断；PE 与 qlmc 都不受影响（见「平台范围」）。

## 根因：`clone` 的 fork 窗口被 `opt_schedule` 撑开

`clone` 系统调用**返回两次**：父子线程从同一条指令流继续跑；`CLONE_VM` 下
子线程还**继承父线程的 `rbp`** —— 所以 `clone` 与父子分流 `jz` 之间出现的任何
指令，子线程都会再执行一遍，其中写帧槽的指令直接写进**父线程**的帧。

正确性因此依赖一条**从未写下来、也无机制保证**的不变量：

> `clone` → 父子分流 `jz` 之间不得有任何指令。

三处 lowering 用"`clone` 后立刻发 `jz`"的书写顺序凑出了这个窗口，但
`opt_schedule`（`opt_all` 的**最后一个** pass）按关键路径高度做基本块内重排：
- `clone` 与前面的归约合并链**无数据依赖**，且 `_LAT["syscall"]=20` 使它高度更高；
- 于是 `clone` 被提前发射，归约链（`T=12` 条 `load out[t] → add`）整体落到
  `clone` 之后、`jz` 之前。

子线程执行这 12 条 read-modify-write 时，读到的父线程 `a` 已经是 66，再加一遍
→ 父线程帧槽变 **132 = 2×66**（本机 20/20 稳定；机制上是竞态，父线程抢在子线程
启动前跑完，所以看起来确定）。

**顺带回归的已修缺陷**：v4.253 的 `gen_clone_jz` 融合要求 IR 里 `clone` **紧邻**
`jz`；窗口被撑开后融合不触发，退回朴素发射 → "pid commit 在分流之前"回归
（子线程会把 0 写进父线程的 pid 槽），且该重排还让 `jz` 的操作数从槽里重载
（子线程写 0 → 父线程有走错分支的竞态）。

## 修法：把 fork 窗口变成**结构性**的基本块边界 + 编译期断言

1. **三处 ELF `clone` 发射点前插 `forkguard` label**：
   `lower_parfor` / `lower_spawn` / `thread_start`（`qlm_native.py`）。
   于是 IR 是 `[..., label, clone, jz, ...]` —— `opt_schedule` 按 label 切块，
   **任何指令都不可能再被调度进 clone→jz 窗口**；同时 `gen_clone_jz` 的
   "clone 紧邻 jz"融合条件**结构性永真**（v4.253 的修复重新被保证）。
   label 不产生机器码，只在 clone 前后切出冷路径的基本块。
2. **`gen_clone_jz` 融合条件升级成编译期断言**：发射时若发现 `clone` 的下一条
   不是同一 vreg 的 `jz`，直接 `raise SyntaxError("clone 后必须紧跟同一 vreg 的
   jz（fork 窗口非空，编译器内部错误）…")`。以前这个契约只存在于注释里，
   被撑开时静默退回朴素发射 → 静默错编；现在**要么结构正确，要么编译报错**。
3. **arm64 自动同修**：`qlm_arm64.py` 复用 `qlm_native` 的 lowering +
   optimizer（`lower_and_optimize`），三处 label 与优化器行为完全共享；A64
   回归由 `run_native_tests.sh` 的 A64 段覆盖。

**为什么修 lowering 而不是修 `opt_schedule`**：调度的算法对普通指令是正确的一般
调度，它**无法知道 `clone` 会返回两次**（IR 里它只是一条普通 `syscall`）。
把"fork 是块边界"写进 lowering 的结构，风险面比改调度器大一个数量级。

## 验证

| 判据 | 结果 |
|---|---|
| 复现矩阵 12 项（默认 vs `QLM_SKIP_PASSES=opt_schedule` 对照的 12 个变体） | **12/12 全绿**：两连/perfor 三连/区间 5/5、3/2/spawn+赋值/`if` 对照/纯语句对照/不同函数/单 spawn |
| 新夹具 `s88_parfor_twice` 修前/修后（stage-0 native） | **修前 rc=1 `assert failed: [1] 两连 parfor：第一个归约 66`；修后四格（stage-0/qmlc × PE/ELF）stdout 全部 `s88 parfor_twice ok` 且 md5 相同** |
| `tests/run_native_tests.sh` 全量 | **PASS=168 FAIL=0**（新增 [4b] 段 3 条：assert 全过 / 归约全对 / 3 连跑哨兵；A64 段同轮覆盖） |
| `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=215 FAIL=0**（本分支基线 213；`s88` 贡献 +2） |
| **stage-1 逐字节对比**（最强零影响证据） | 修前 stage-0 冷编 → `afb16543d05ab358598fbf36ee764ff4`（296.9 s）；修复后 stage-0 冷编 → **同一个 md5 `afb16543…`**（294.6 s），且与预置的 v4.264 基线编译器一致：qlmc 的 PE 构建路径不经过 ELF clone 点，产物**零变化** |
| `tests/bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 0.3 s（缓存命中）；stage-2 8.3 s / 1047552 字节；**stage-2 与 stage-1 产物 79/79 组逐字节一致**（`s50_syscall` 按平台跳过）；stage-2 错误路径干净退 2；**不动点 stage-2 == stage-3 PASS**（10.7 s） |
| **78 个公共 selfhost 夹具 A/B**（修前 vs 修后 stage-0，native） | **运行结果 78/78 相同**；产物逐字节相同 **76** 个，不同的只有 **2** 个（`s57_parfor`/`s85_cores`，都含 parfor）——改动面只落在含 clone 的函数；`s12_ffi` 是 PE-only，两侧都编不出（本来如此） |
| **stage-0 codegen A/B**（修前 stage-0 vs 修后 stage-0，native 产物 md5） | `bench/*.qma`：**25/25 逐字节相同**（其余 23 个两侧都编不出：网络/PE-only）；`examples/*.qma`：8 相同、**3 不同**（`game_loop`/`parfor_sum`/`prime_parallel`，都含 spawn/parfor）——**非 clone 代码零变化** |
| `chan_bench` A/B（含 spawn 的可本地运行 bench） | 产物 **md5 相同**、输出相同（18 ms / 929 vs 936 ns per round trip，噪声级） |
| `isa_gate.py` 棘轮（本地子集 b1_int/b7_sort/b61_cache_scan，`--baseline isa_baseline.json`） | **PASS**：b61 判为 ISA 限制（qlmc/标量C=1.00），17 项基线未退化。注：ISA 基线测的是 **qlmc 产物**，本版未改 qlmc（二进制 md5 未变，见 stage-1 行）；权威数字仍以 CI 为准 |
| `--no-opt` 产物 | 修前/修后**逐字节相同**（label 不发机器码），输出 66,10 |
| **断言负向验证** | 用 monkeypatch 把 `forkguard` label 在发射时丢掉（模拟"没有修复"）→ 编译期报 `clone 后必须紧跟同一 vreg 的 jz（fork 窗口非空，编译器内部错误）`，不再静默错编 |

## 平台范围（为什么只有 stage-0 ELF 中招）

| 路径 | 有 inline clone 吗 | 受影响 |
|---|---|---|
| stage-0 → native/ELF（x86-64） | 有（parfor / spawn / thread_start） | 修前红 |
| stage-0 → arm64 | **共享同一 lowering + 优化器** | 潜在同缺陷（本版随 label 一并修好，A64 段回归通过） |
| stage-0 → PE | 无：线程走 `CreateThread`/`winapi`，子线程是独立函数 | 不受影响 |
| qlmc → PE / ELF | 无：ELF spawn 走运行库例程 `RT_SPAWN_ELF`，clone 在运行库内部，调用方 IR 没有 fork 窗口 | 不受影响 |
| stage-0 → C（`qlm.py`） | 独立 AST→C 路径，不经 IR | 不适用 |

## 教训（两条，必须记住）

1. **"`--no-opt` 对"是巧合，不是契约。** 正确性依赖一条没写下来的顺序不变量
   （"clone→分流窗口为空"）时，任何"合法"的优化/调度都可能把它撑开；这次
   `opt_schedule` 只是按高度正常重排就触发了。**把不变量写成断言**（本版
   `gen_clone_jz` 的编译期检查）才能在下一次被撑开时 fail-fast，而不是静默错编。
   `--no-opt` / `QLM_SKIP_PASSES` 是排查工具，不是正确性论据。
2. **现有夹具没有一条覆盖"同函数两连 parfor"** —— `s57_parfor` / `s85_cores`
   的 parfor 之间**恰好有 `print(...)`**，把危险基本块切开了，所以这条分叉
   在全部门禁里躲了很久。**夹具的"形状覆盖"比"功能覆盖"更隐蔽**：
   功能上"parfor 归约"早就有夹具，但"两条 clone 相邻 + 中间无块边界"这个
   **形状**没有。`s88` 因此把 6 种形状全部内联在 `main` 里（含 label 对照与
   纯语句对照），并同步注册进 `run_native_tests.sh`（这条分叉只在 stage-0
   native 上，进那个脚本才对）。

## 文件

- `tools/stage0/qlm_native.py`
- `tests/selfhost/s88_parfor_twice.qma`（新增）
- `tests/qlmc_test.py`（`CASES` 末尾追加 `parfor_twice`）
- `tests/run_native_tests.sh`（新增 [4b] 两连 parfor 回归段）
