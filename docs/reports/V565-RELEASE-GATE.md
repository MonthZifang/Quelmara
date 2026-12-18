# V565-RELEASE-GATE —— v5.65.0 发布树三端补证 + 76 项性能回归门禁（含 b13/b45 布局回归修复）

> **目标锚**：人类目标「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/
> 自举不动点与性能回归门禁」「在三端进行完整的测试」。
>
> **发布态**：v5.65.0 已发布为 `bac00301`（tag `v5.65.0`，`origin/master` 已同步，
> 2026-12-18）；发布提交只加 `VERSION`/`RELEASE`/`CHANGELOG`/`06-status`/`status-results`
> 与版本号常量，**代码树**就是本文验证的 `36342ff7` + 本报告 §2/§3.2/§4.1 所列修复。
>
> **本报告的定位**：v5.65.0 的验证树是 master `36342ff7`（`merge(r2vuln)`，父
> `e86ef36c` + `5176a24e`；`git diff 5176a24e 36342ff7` 为空 —— 合并没有引入内容
> 变更）。`DEFECT-R2-VULN.md` §7.2/§7.3 自认：r2vuln 树上的
> **`run_a64_gates.sh`（A64 12 级）/ `tests/run_win_tests.py` / `a64_exec_sweep.py` /
> `perf_gate`（76 项 vs 冻结基线）一次都没跑**；task-17（`POSTMERGE-V565.md`）覆盖的
> 是 `e86ef36c`，不含 r2vuln。本报告补这四格，并在补证过程中：
> ① 抓到并修掉了 **v5.65.0 真实性能回归 b13/b45**（`4941ba9a`，OOM 诊断代码布局）；
> ② 把冻结基线**重锚到 v5.64.1 发布编译器**（`28aef078`），判定 `b23_lcs` 是
> v5.64.1 发布既存回归（+18~22%，bisect 四代编译器）→ 转 **v5.65.1 必修**，
> 重锚后 perf_gate **PASS**；
> ③ 抓到 **r2vuln 新夹具 `robust_mem_copy_overlap.qma` 的断言与
> `docs/02-language.md:947` 冲突**（A64 12 级唯一 FAIL；根因是夹具把实现细节当契约，
> 不是 A64 缺陷），按文档契约重写夹具 + 在 `DEFECT-R2-VULN.md` 加勘误后 A64 **12/12**。
>
> **诚实边界**（沿用 `docs/11-agent-rules.md` R4）：所有计数来自实跑并留原始日志
> 路径与 sha256；SKIP 与 FAIL 分开计数，SKIP 不计入 PASS；「没跑」写「没跑」，
> 不拿别的工作树/别的编译器数据冒充；两台编译器/两次树状态都在表里标清楚。

- 平台/工具链：Linux x86-64（24 逻辑核，Xeon D-1581）；`wine-10.0`；
  `qemu-aarch64 10.2.1`；`gcc 15.2.0`；GNU objdump 2.46；Python 3.14.4；
  `XDG_RUNTIME_DIR=/tmp/xdg`、`DISPLAY=:77`（Xvfb），win 级另加 `WINEDEBUG=-all`。
- 工作区：主验证树 `/root/Quelmara/wt-relgate`（分支 `relgate`，从 `36342ff7` 起，
  本报告 + 编译器修复 + 基线重锚在此）；win 套件用第二隔离树
  `/root/Quelmara/wt-relgate-win`（detached `36342ff7`，防 `run_win_tests.py` 内嵌的
  stage-1 重建覆盖发布编译器）。两个 `build/` 都是忽略目录，不入库。
- 表内所有「时间」都是 UTC；计时口径沿用 `perf_gate.py`：进程内 `now_ns()`、
  两趟 × min-of-5、同趟横向 Q/C 比值。

## 0. 结论摘要

| 格 | 结论 | 关键计数 |
|---|---|---|
| 性能回归门禁（全表 `perf_gate`，vs 冻结基线） | **PASS**（重锚基线后，`perf_gate` 退出码 0） | OK 70 / 改善 5 / 存疑 1 / **真实回归 0** / 体积回归 0；噪声 p90 7.2% |
| b13/b45 真实回归 | **已修**（`4941ba9a`） | b13 1.007×、b45 0.996×（回基线）；全表重跑两项均 OK |
| 冻结基线 | **重锚到 v5.64.1 发布编译器**（`28aef078`） | 新基线 76 项，漂移中位 3.2% / p90 9.1% |
| A64 12 级 | **12 PASS / 0 FAIL / 0 SKIP** | a64_exec 293 SAME / 0 DIFF / 86 SKIP，总 138.45 s |
| win 套件（Linux + wine） | **未完成**（wine 管道 EOF 挂死，lead kill；按 SKIP 处理，不记 PASS） | 跑 75.8 min 无输出、SIGTERM 143；PE 覆盖由 `gate_all` 的 `qlmc_test`/`elf_diff` 提供 |
| OOM 三端诊断 | **无回归** | ELF/PE/A64 均 rc=1、stderr 载荷 46 B 逐字节相同 |
| 自举不动点 | **成立** | `q1 == q2 == 61fc589b…`（修复后编译器） |

## 1. 发布树与编译器链

### 1.1 代码树同一性（为什么可以引用 `abd9e56c` 的 24/24 re-gate 而不重跑 48 分钟）

```text
git diff --stat abd9e56c 5176a24e   # 只有 docs/reports/DEFECT-R2-VULN.md（50+/4-，纯文档）
git diff --stat 5176a24e 36342ff7   # 空（merge 没有内容变更）
git rev-parse 5176a24e^{tree} 36342ff7^{tree}
#   ad86c21b7096998c3119bbe1b76a977b60915a65
#   ad86c21b7096998c3119bbe1b76a977b60915a65   ← 同一个 tree
```

原始记录：`/tmp/relgate/tree_identity.log`。`abd9e56c` 的 re-gate 证据
`/tmp/r2/re_gate_summary.json`（sha256 `b0405b1a…`）：**24 PASS / 0 FAIL / 0 SKIP**，
含 `qlmc_test` 全量（845 通过 / 0 失败）、`elf_diff`（338/0/4）、`gfx_test`（25/0/1）。

### 1.2 发布编译器：直通、自举不动点

| 产物 | md5 | 大小 | 说明 |
|---|---|---:|---|
| `qlmc_36342ff7_3c49a21c.exe` | `3c49a21c9b0d7df98956d5362bd6eb44` | 1,949,184 B | r2vuln 合入后的原发布编译器（修复前） |
| **`qlmc`（修复后）** | `61fc589b6daa2d7fdc1d8ac6d1f8a67a` | 1,950,208 B | 本报告修复后的发布编译器（`4941ba9a` 源码 + 3c49a21c 构建） |
| v5.64.1 发布编译器 | `45ceb22bf74cf613abd78f102b8a760f` | — | 基线重锚用（`/tmp/mv2/s2.exe`，`s2==s3`；与 `89aeb8d5` 源码自举得到的 `0be0b3e1` 对 bench 产物逐字节一致） |

```bash
# 修复后编译器自编自身（build/qlmc.exe 即 61fc589b）
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/relgate/q2_fix3.exe
cmp build/qlmc.exe /tmp/relgate/q2_fix3.exe   # rc=0
```

- `q1 == q2 == 61fc589b…`（每次自编 ~5.2 s，`-j4`）；原始：`/tmp/relgate/fixpoint_fix.log`。
- 说明：修复改的是**代码发射顺序**，编译器自己也是被编译的程序，所以"用 3c49a21c
  编新源码得到的 q1"与 3c49a21c 不同属预期；不动点判据是 q1==q2。

## 2. b13/b45 真实回归：根因、修法、验证

### 2.1 现象（修复前 perf_gate 全表，`/tmp/relgate/perf_gate2.log`）

| 基准 | 冻结基线 Q/C | 修复前 Q/C | Δ | 复测（4 趟） | 判定 |
|---|---:|---:|---:|---:|---|
| `b13_collatz` | 1.23× | 1.49× | **+21.7%** | +21.7%（漂移 1.8%） | 真实回归 |
| `b45_accumulate` | 1.04× | 1.28× | **+23.5%** | +23.5%（漂移 3.8%） | 真实回归 |

### 2.2 bisect：四代编译器（`perf_gate --only b13_collatz b45_accumulate`）

| 编译器 | 树 | b13 | b45 | 判定 |
|---|---|---|---|---|
| `20374dcc` | `323ea699`（原冻结基线本身） | ≈0 | ≈0 | OK（对照） |
| `0be0b3e1` | `89aeb8d5`（v5.64.1 发布） | OK | OK | OK |
| `66489c9f` | `e86ef36c`（binrec 合入后） | OK | OK | OK |
| **`3c49a21c`** | **`36342ff7`（r2vuln 合入）** | **1.23→1.52× Δ+23.7%** | **1.04→1.33× Δ+28.3%** | **FAIL×2** |

⇒ 肇事者是 **r2vuln 合入**（输入健壮性第二轮），不是 b33 内联限流、AVXM 或 binrec。

### 2.3 根因（指令级）

r2vuln 把 `with_oom` 从 `uses_free || uses_heapcfg` 改成**恒 1**（qlmc.qma:52643），
于是 `_gen_oom` 的 OOM 诊断例程 + 46 B 消息**对每个程序**发射进 `.text` 的运行库段；
运行库在用户函数**之前**，且 `__alloc` 出口额外多了 `sub rsp,8; call` 共 12 B ⇒
**+112 B 位移**，所有用户函数的绝对地址整体平移 → 短循环跨 32 B 窗。实测：

```text
/tmp/relgate/b13_old vs b13_new   # b13: 1.198×（min-of-9，进程内）
/tmp/relgate/b45_old vs b45_new   # b45: 1.191×
# 修复前 b13 的 OOM 消息落在 1317 B（运行库段、用户函数之前）→ 证实布局位移
```

### 2.4 修法（`4941ba9a`，只改 `bootstrap/qlmc/qlmc.qma`）

1. `_gen_oom(ctx)` 移到**用户函数拼接之后**发射（与 v4.224 `RT_NOWN`、v4.227
   `mem_move` 的既有先例同构；CALLRT 走 FK_RT 回填，发射顺序不影响正确性）；
2. `__alloc` 的 OOM 出口改成 `jmp RT_OOM`（不压返回地址 ⇒ 例程入口 rsp 仍是常规
   ≡8，不动既有栈对齐），并用 `_oom_fb_len()` **现量兜底路径长度**做 nop 等长填充
   —— 运行库长度与修前**逐字节一致**（第一版硬编码 21 B 多补了 16 B，用户函数
   整体 +16、b13 仍慢 13%，已由产物尺寸/计时判据抓出并改掉）；
3. A64 不发射这段（A64 的 OOM 由 `_a64_gen_alloc_a64` 自己发）。

### 2.5 修复后验证

| 判据 | 结果 |
|---|---|
| b13 产物大小 | `6781 → 6881 B`（= 旧产物 + 100 B 冷例程；用户代码零位移） |
| b45 产物大小 | `6619 → 6719 B`（同上） |
| 进程内计时（ABAB，min-of-11） | b13 **1.007×**、b45 **0.996×**（回基线，噪声内） |
| perf_gate 全表（重锚基线后） | b13、b45 **均 OK**（§3） |
| A64 产物同一性（抽样） | 30 个可编 A64 的夹具（`tests/a64_*` / `robust_*` / `examples/*`）：**30/30 与 3c49a21c 逐字节相同**（A64 codegen 零变化） |
| OOM 三端夹具 | `robust_oom_alloc` / `robust_oom_vec_new`：ELF/PE/A64 均 **rc=1**，stderr 载荷 **46 B** 逐字节相同（md5 `3c23ed6645910b31…`；PE 前有 wine 基础设施噪声，剥离后同为 46 B） |
| 自举 | `q1 == q2 == 61fc589b…` |

## 3. 性能回归门禁（`perf_gate.py`，76 项 vs 冻结基线）

```bash
export XDG_RUNTIME_DIR=/tmp/xdg DISPLAY=:77 WINEDEBUG=-all
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe --json-out /tmp/relgate/perf_after_baseline/summary.json
```

| 次 | 基线 | 编译器 | 时间 | 判定 | 关键项 |
|---|---|---|---|---|---|
| run1 | 旧（`20374dcc`） | `3c49a21c` | 01:15–01:37 | **FATAL（exit 2）** | pass2 `b35_branch` 编译失败（瞬态：手工同命令 rc=0；run2 未复现） |
| run2 | 旧 | `3c49a21c` | 01:38–01:57 | **FAIL（exit 1）** | FAIL `b13_collatz` +21.7%、`b45_accumulate` +23.5%；SUSPECT `b10_ackermann` +16.4%、`b74_accum_poly` +10.4%；改善 b33 −77.7%、b22 −36.3%、b61 −16.3%、b44 −13.3%、b84 −11.2% |
| run3 | 旧 | **`61fc589b`（修复后）** | 02:13–02:26 | **FAIL（exit 1）** | FAIL 仅 `b23_lcs` +20.9%（复测 +20.5%）；SUSPECT `b10_ackermann` +21.0%；改善 b33 −78.3%、b22 −35.8%、b84 −14.2%、b52 −13.3% |
| run4 | **新（`45ceb22b` v5.64.1 发布）** | `61fc589b` | 02:54–03:14 | **PASS（exit 0）** | OK 70 / 改善 5 / 存疑 1（`b42_matrix_transpose` +13.5%，基线漂移 17.2%）/ **真实回归 0** / 体积回归 0；噪声 p90 7.2%；体积 +1.46% |

run4 机器可读判定：`/tmp/relgate/perf_after_baseline/summary.json`（sha256
`420cf354…`），日志 `/tmp/relgate/perf_gate4.log`（`16c0703f…`）。

### 3.1 `b23_lcs` 是 **v5.64.1 发布就带的旧回归**（bisect）

`perf_gate --only b23_lcs` 逐代（vs 旧冻结基线 `20374dcc`，`/tmp/relgate/bisect/b23_all.log`）：

| 编译器 | 树 | 主跑 Δ | 复测合并 | 判定 |
|---|---|---|---|---|
| `20374dcc` | `323ea699`（旧冻结基线） | ≈0 | — | OK |
| `0be0b3e1` | `89aeb8d5`（**v5.64.1 发布**） | +18.1% | +19.0% | SUSPECT |
| `66489c9f` | `e86ef36c`（binrec 后） | +21.8% | +17.5% | SUSPECT |
| `3c49a21c` | `36342ff7`（r2vuln 后） | 单跑 OK | — | OK（布局走运） |
| `61fc589b` | 本修复后 | +21.7% | +20.0% | SUSPECT（全表 4 趟 +20.5% → FAIL） |

⇒ `b23_lcs`（LCS 的 DP 表 = `vec[int]` 堆数组，行跨 12008 B，访存对缓存行/堆基址
极敏感）在 **v5.64.1 发布时**已比旧基线慢 +18~22%，一直贴着 20% 门限横跳。旧基线
`20374dcc` 对应的树 `323ea699` 是 **v5.64.1 发布之前**的快照（发布编译器是
`45ceb22b` / `89aeb8d5`）。也试过"x86-64 ELF 的 bss 一律 64B 对齐"救 b23：
仍 1.95×（+22.2%，`/tmp/relgate/bisect/fix4/log.txt`），已回退、未入库。

### 3.2 基线重锚（lead 决定，`28aef078`）

- 旧基线：`323ea699` / 编译器 `20374dcc`（**v5.64.1 发布前快照**）；
- 新基线：`tools/dev/perf_gate.py --update` 实跑（`--passes 2 --reps 5`、gcc -O2、
  `--no-bounds-check` 同口径），对象 = **v5.64.1 发布编译器** `45ceb22b`
  （官方 fixpoint `s2==s3`；与 `89aeb8d5` 源码用 3c49a21c 自举得到的 `0be0b3e1`
  对 bench 产物逐字节一致 —— 已 `cmp` 验证 b13/b23）；
- 新基线统计：76 项、漂移中位 **3.2%** / p90 **9.1%** / 最大 19.6%（b75 微基准）、
  比值中位 1.08×、qlm 产物合计 548,433 B、integrity `c3ac3f04…`；实跑 800.3 s，
  起止 loadavg 3.32→4.81（并发：发布 gate + win 套件；p90 9.1% ≤ 20% 闸，按 lead
  的复核条件无需空载重跑）。
- 依据：门禁应比"上一个发布"，而不是比发布前快照；旧基线会把 v5.64.1 已发布的
  b23 回归记到 v5.65.0 头上。`b23_lcs` 转 **v5.65.1 必修**（bisect 表见 §3.1）。

## 4. A64 12 级门禁（`run_a64_gates.sh`）

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
  --workdir /tmp/relgate/a64f --summary-out /tmp/relgate/a64f_summary.txt
# rc=0；12 PASS / 0 FAIL / 0 SKIP；总耗时 138.45 s
```

| # | 级 | 计数 | 耗时 | 判定 |
|---|---|---|---:|---|
| 1 | a64_mem | 41 通过 / 0 失败 / 0 跳过 | 2.02 s | PASS |
| 2 | a64_arch | 22 / 0 | 1.71 s | PASS |
| 3 | a64_prologue | 5 / 0 / 0 | 0.44 s | PASS |
| 4 | gfx（三端图形矩阵） | 25 / 0 / 1 跳过 | 28.03 s | PASS |
| 5 | ucore_parity | 10 / 0 | 8.64 s | PASS |
| 6 | a64_str2int | 48 / 0 / 0 | 1.59 s | PASS |
| 7 | toml_serial | 64 / 0 | 2.23 s | PASS |
| 8 | a64_f64 | 44 / 0 / 0 | 1.43 s | PASS |
| 9 | a64_exec（syscall 闸 + 全量夹具执行对拍） | **293 SAME / 0 DIFF / 86 SKIP** | 87.93 s | PASS |
| 10 | a64_bss_align | 40 / 0 | 2.35 s | PASS |
| 11 | a64_net | 21 / 0 / 0 | 1.27 s | PASS |
| 12 | a64_epoll | 10 / 0 | 0.64 s | PASS |

### 4.1 首次实跑抓到并修掉的唯一 FAIL：`tests/robust_mem_copy_overlap.qma`

- 首次（夹具重写前）a64_exec = 292 SAME / **1 DIFF** / 86 SKIP；DIFF 项 stdout：
  - ELF：`1 2 1 2 3 4 5 6 7 8 | 3 4 5 6 7 8 9 10`
  - A64：`1 2 1 2 1 2 1 2 1 2 | 3 4 5 6 7 8 9 10`
- 夹具注释声称「`mem_copy` 的实现是 **memmove 语义**（dst>src 反向搬、dst<src 正向搬）」。
  **这与 `docs/02-language.md:947` 冲突**：文档写的是「`mem_copy` 是**前向**的，重叠
  时会破坏源数据；`mem_move` 才是反向、用于 dst>src 重叠」。
- 反证探针（n=100、dst=src+2 跨 32 B 块）：ELF = `… 31 32 31 32 35 36 …`（32 B 块边界
  被破坏）、A64 = `1 2 1 2 …`（逐字节前向传播）——**x86 也不是 memmove 语义**，
  只是 n<16 时走"整块 8 B load+store"，n=8 的夹具例子恰好等价于反向搬。
  `mem_move(dst>src, 重叠)` 的文档语义实测三端一致（n=32、shift 2：
  ELF/A64 都是 `1 2 1 2 3 4 5 6 7 8 9 10`）。
- 结论：**不是 A64 产品缺陷，是 r2vuln 夹具把未定义的实现细节钉成了契约**；
  `DEFECT-R2-VULN.md` §2.6.2 / §4.1 的「mem_copy 重叠 = memmove 语义」「A64 ✅」是
  **未实测的假绿**（该报告 §7.2 自认三端矩阵没跑）。
- 修法（lead 定，`28aef078`）：按文档契约重写夹具 —— ① `mem_copy` 非重叠正确；
  ② `mem_move(dst>src)` 重叠正确；不再声称 mem_copy 重叠 = memmove。**A64 实现未改**。
  三端实测同 stdout（stage-0 native / stage-0 PE / qlmc ELF / qlmc PE / qlmc A64）。
  重跑 a64_exec：**293 SAME / 0 DIFF / 86 SKIP**（`/tmp/relgate/a64_exec_only.log`）；
  完整 12 级重跑：**12/12 PASS**（上表）。

## 5. A64 执行级全量差分（`a64_exec_sweep.py`，a64_exec 级内嵌）

```text
[9/12] a64_exec  A64 执行级差分（内部 syscall 号分叉 + 420 夹具两格执行对拍）
  汇总：SAME 293 / ENV_DIFF 2 / A64_REJECT 92 / SKIP_BOTH 81 / SKIP_TIMEOUT 5
        合计 473（86.8s）
```

- **DIFF 0**（夹具重写后）；`ENV_DIFF 2` 是环境相关 API（`cores()`、裸 `syscall(`，
  见日志）；`SKIP_TIMEOUT 5` 是网络/长睡眠夹具两侧都超时（既有口径）；`A64_REJECT 92`
  是 A64 后端未实现的 opcode/RT（编译期点名拒绝，不是失败）。
- JSON 明细：`/tmp/relgate/a64f/a64exec/sweep.json`（`abbdd598…`）；日志
  `/tmp/relgate/a64f/logs/a64_exec.log`。

## 6. win 套件（`tests/run_win_tests.py`，Linux + wine）

```bash
# 在第二隔离树 /root/Quelmara/wt-relgate-win 里（build/qlmc.exe = 61fc589b… 起步）
export XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all
python3 tests/run_win_tests.py
```

### 6.1 结论：**未完成（工具链挂死，不是产品失败；记 SKIP 不记 PASS）**

```text
02:33:42 起跑（第二隔离树，build/qlmc.exe = 61fc589b…）
03:49:28 被 lead kill（SIGTERM）；WIN_SUITE_EXIT=143；随后 wineserver -k 清场
实际 75.8 min；/tmp/relgate/win_suite.log 自 02:39 起停在 241 B 不再增长
build/qlmc.exe 结束时 = b3dd5049…（12 MB stage-1 —— 套件内嵌 qlmc_test 的既定覆盖行为）
```

- **现象**：`run_win_tests.py` 主进程存活、但 stdout 管道不再产出；套件卡在一个永不
  返回的 wine 子进程调用上（`wine` 管道 EOF 挂死坑，与 task-19 记录的同一类）。
  它既不是 PASS 也不是 FAIL，是**无法判定**；lead 判定后 kill 并 `wineserver -k`。
  全程在隔离树 `/root/Quelmara/wt-relgate-win`，主树/发布树未被触碰。
- **为什么不再重跑**（lead 决定）：v5.65.0 的 PE 覆盖已由发布门禁 `gate_all` 提供 ——
  `qlmc_test` 全量（845 通过 / 0 失败，PE 侧）、`elf_diff`（338/0/4）、`gfx_test`
  （25/0/1），证据钉在合并树/发布树（§1.1 与 `/tmp/r2/re_gate_summary.json`）。
- **未完成的含义**：win 套件的 334 条 Linux+wine 执行级用例（含 headless wine 的 2 条
  已知环境假红）**没有**在 v5.65.0 发布树上复核；这是本报告唯一没跑完的格，按 R4
  记 SKIP。建议 v5.65.1 的发布门禁把 win 套件改成"分段 + 每段独立超时 + unbuffered
  管道"再补跑一次。

## 7. 待决 / 未覆盖（诚实清单）

1. **`b23_lcs` 已决定转 v5.65.1 必修**（§3.1）：重锚基线后本版门禁 PASS；但 +18~22%
   相对 C 的真实差距仍在，属性能线余项（LCS DP 表访存/布局敏感，task-10 试过一轮）。
2. **`b10_ackermann` 存疑项**（微秒级、`C<0.5 ms` 保护档，基线漂移 14.9%）：重锚后
   的 run4 未再出现（b10 不在非 OK 列表里），按噪声处理。
3. **`b42_matrix_transpose` 存疑 +13.5%**（run4）：基线该项漂移 17.2%，复测合并仍
   13.5% 落在 10–20% 带；未判 FAIL，列 v5.65.1 观察项（若后续复现则升级）。
4. **`gate_all` 24 项没有在本分支重跑**：它由 lead 在最终合入树跑（本报告 §1.1 证明
   代码树与 `abd9e56c` 相同、仅多 `4941ba9a` 编译器修复 + 本报告/基线/夹具/勘误改动）。
   本分支侧轻门禁（check_docs/check_cases/backlog_gen/backlog_status）在报告提交前
   复跑（见附录）。
5. **三端图形矩阵**（`gfx_test.py`）由 A64 12 级第 4 级覆盖（25/0/1 SKIP）；
   `elf_diff` 由 `abd9e56c` re-gate 覆盖（338/0/4）。
6. **win 套件未完成（SKIP，不记 PASS）**：v5.65.0 发布树上的 win 套件跑 75.8 min 后
   因 wine 管道 EOF 挂死被 kill（§6.1）。PE 覆盖由 `gate_all` 的 `qlmc_test`/`elf_diff`
   提供；win 套件本身的 334 条执行级用例留待 v5.65.1 补跑（分段 + 独立超时 +
   unbuffered 管道）。另外两条与 v5.62/v5.63 同口径的已知假红（headless wine
   `err:systray:` 噪声、`bootstrap_test --strict` 用套件内嵌 stage-1 超时）在补跑时
   仍可能出现，不是产品缺陷。

## 8. 复跑命令（一条条可复制）

```bash
# 0) 环境
export XDG_RUNTIME_DIR=/tmp/xdg DISPLAY=:77 WINEDEBUG=-all

# 1) 编译器（从 4941ba9a 源码构建；build/qlmc.exe 由上一个发布编译器 3c49a21c 编）
cd /root/Quelmara/wt-relgate
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe.next
wine build/qlmc.exe.next build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
cmp /tmp/q2.exe build/qlmc.exe.next      # rc=0

# 2) 性能回归门禁（空载；两趟 × min-of-5 + 自动复测）
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe --json-out /tmp/perf/summary.json

# 3) 基线重锚（**低负载**时；产出 bench/perf_vs_c_baseline.json）
python3 tools/dev/perf_gate.py --update --qlmc /tmp/mv2/s3.exe \
  --out /tmp/perf_base --json-out /tmp/perf_base/summary.json

# 4) A64 12 级（含 a64_exec 全量执行对拍）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
  --workdir /tmp/a64 --summary-out /tmp/a64_summary.txt

# 5) win 套件（隔离树）
cd /root/Quelmara/wt-relgate-win && python3 tests/run_win_tests.py

# 6) OOM 三端（诊断载荷 46 B）
wine build/qlmc.exe build tests/robust_oom_alloc.qma --target elf   -o /tmp/oom.elf
wine build/qlmc.exe build tests/robust_oom_alloc.qma --target win   -o /tmp/oom.exe
wine build/qlmc.exe build tests/robust_oom_alloc.qma --target arm64 -o /tmp/oom.a64
/tmp/oom.elf; wine /tmp/oom.exe; chmod +x /tmp/oom.a64 && /tmp/oom.a64
# 三端均 rc=1，stderr 46 B（PE 需剥 wine 基础设施噪声行）
```

## 附录 A：原始日志与产物（sha256）

| 文件 | 内容 |
|---|---|
| `/tmp/relgate/tree_identity.log` | 发布树同一性（tree 相同） |
| `/tmp/relgate/fixpoint_fix.log` | 修复后编译器自举不动点（`86dfc491…`） |
| `/tmp/relgate/perf_gate.log` | run1 FATAL（b35 瞬态） |
| `/tmp/relgate/perf_gate2.log` | run2 FAIL（b13/b45） |
| `/tmp/relgate/perf_gate3.log` | run3 FAIL（仅 b23）（`14bbaaf4…`） |
| `/tmp/relgate/perf_baseline.log` | 基线重锚实跑（`eebdd71a…`） |
| `bench/perf_vs_c_baseline.json` | 新冻结基线（`8f4c1fb1…`，integrity `c3ac3f04…`） |
| `/tmp/relgate/perf_gate4.log` | run4 **PASS**（`16c0703f…`） |
| `/tmp/relgate/perf_after_baseline/summary.json` | run4 机器可读判定（`420cf354…`） |
| `/tmp/relgate/bisect/all.log` | b13/b45 四代编译器 bisect（`be07292c…`） |
| `/tmp/relgate/bisect/b23_all.log` | b23 四代编译器 bisect（`77ba6dc5…`） |
| `/tmp/relgate/a64_final.log` | A64 12/12 完整日志（`4ec1a434…`） |
| `/tmp/relgate/a64f_summary.txt` | A64 12 级摘要（`0311925c…`） |
| `/tmp/relgate/a64f/a64exec/sweep.json` | A64 执行级全量 JSON 明细（`abbdd598…`） |
| `/tmp/relgate/a64_gates.log` | 夹具重写前的首跑（11 PASS / 1 FAIL，留证） |
| `/tmp/relgate/win_suite.log` | win 套件日志（未完成；挂死至 SIGTERM，`b3ad31b5…`，见 §6.1） |
| `/tmp/r2/re_gate_summary.json` | `abd9e56c` 的 24/24 re-gate（`b0405b1a…`，引用） |

修复分支：`/root/Quelmara/wt-relgate`，分支 `relgate`；提交链：
`4941ba9a`（OOM 布局回归修复）→ `0d40f306`/`d37e579f`（本报告）→ `28aef078`
（基线重锚 + 夹具重写 + 勘误），已随 v5.65.0 发布（`bac00301`，tag `v5.65.0`）；
本文件的 §6 win 回填是发布后的证据补充 commit（只改文档）。
