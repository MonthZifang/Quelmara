# V565-RELEASE-GATE —— v5.65.0 发布树三端补证 + 76 项性能回归门禁（含 b13/b45 布局回归修复）

> **目标锚**：人类目标「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/
> 自举不动点与性能回归门禁」「在三端进行完整的测试」。
>
> **本报告的定位**：v5.65.0 的发版树一度是 master `36342ff7`（`merge(r2vuln)`，父
> `e86ef36c` + `5176a24e`；`git diff 5176a24e 36342ff7` 为空 —— 合并没有引入内容
> 变更）。`DEFECT-R2-VULN.md` §7.2/§7.3 自认：r2vuln 树上的
> **`run_a64_gates.sh`（A64 12 级）/ `tests/run_win_tests.py` / `a64_exec_sweep.py` /
> `perf_gate`（76 项 vs 冻结基线）一次都没跑**；task-17（`POSTMERGE-V565.md`）覆盖的
> 是 `e86ef36c`，不含 r2vuln。本报告补这四格，并在补证过程中：
> ① 抓到并修掉了 **v5.65.0 真实性能回归 b13/b45**（`4941ba9a`，OOM 诊断代码布局）；
> ② 判定 **perf_gate 剩余唯一 FAIL `b23_lcs` 是 v5.64.1 发布就带的旧回归**（bisect 四代编译器）；
> ③ 抓到 **r2vuln 新夹具 `robust_mem_copy_overlap.qma` 的断言与
> `docs/02-language.md:947` 冲突**（A64 12 级唯一 FAIL；根因是夹具把实现细节当契约，不是 A64 缺陷）。
>
> **诚实边界**（沿用 `docs/11-agent-rules.md` R4）：所有计数来自实跑并留原始日志
> 路径与 sha256；SKIP 与 FAIL 分开计数，SKIP 不计入 PASS；「没跑」写「没跑」，
> 不拿别的工作树/别的编译器数据冒充。

- 平台/工具链：Linux x86-64（24 逻辑核，Xeon D-1581）；`wine-10.0`；
  `qemu-aarch64 10.2.1`；`gcc 15.2.0`；GNU objdump 2.46；Python 3.14.4；
  `XDG_RUNTIME_DIR=/tmp/xdg`、`DISPLAY=:77`（Xvfb），win 级另加 `WINEDEBUG=-all`。
- 工作区：主验证树 `/root/Quelmara/wt-relgate`（分支 `relgate`，从 `36342ff7` 起，
  本报告 + 编译器修复提交在此）；win 套件用第二隔离树
  `/root/Quelmara/wt-relgate-win`（detached `36342ff7`，防 `run_win_tests.py` 内嵌的
  stage-1 重建覆盖发布编译器）。两个 `build/` 都是忽略目录，不入库。
- 表内所有「时间」都是 UTC；计时口径沿用 `perf_gate.py`：进程内 `now_ns()`、
  两趟 × min-of-5、同趟横向 Q/C 比值。

## 0. 结论摘要

<!-- TBD-SUMMARY -->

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
| `qlmc_36342ff7_3c49a21c.exe` | `3c49a21c9b0d7df98956d5362bd6eb44` | 1,949,184 B | r2vuln 合入后的原发布编译器（修复前，取自 `wt-r2vuln/build/`） |
| **`qlmc`（修复后）** | `61fc589b6daa2d7fdc1d8ac6d1f8a67a` | 1,950,208 B | **本报告修复后的发布编译器**（`4941ba9a` 源码 + 3c49a21c 构建） |

```bash
# 不动点（修复后的编译器自编自身）
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/relgate/q2_fix3.exe
cmp build/qlmc.exe /tmp/relgate/q2_fix3.exe   # rc=0（md5 61fc589b…）
```

- `q1 == q2 == 61fc589b…`（每次自编 ~5.2 s，`-j4`）；原始：`/tmp/relgate/fixpoint_fix.log`。
- 说明：修复前的 `3c49a21c` 由 r2vuln 分支自举得到（`q2==q3=3c49a21c`，其分支侧
  re-gate 证据在 `abd9e56c`）。本修复改的是**代码发射顺序**，所以"用 3c49a21c 编新
  源码得到 q1、q1 再编得到 q2"时 `q1 == q2` 成立（q1 与修复前编译器不同属预期：
  编译器自己也是被编译的程序，发射顺序变了）。

## 2. b13/b45 真实回归：根因、修法、验证

### 2.1 现象（修复前 perf_gate 全表，`/tmp/relgate/perf_gate2.log`）

| 基准 | 冻结基线 Q/C | 修复前 Q/C | Δ | 复测（4 趟） | 判定 |
|---|---:|---:|---:|---:|---|
| `b13_collatz` | 1.23× | 1.49× | **+21.7%** | +21.7%（漂移 1.8%） | 真实回归 |
| `b45_accumulate` | 1.04× | 1.28× | **+23.5%** | +23.5%（漂移 3.8%） | 真实回归 |

### 2.2 bisect：四代编译器（`perf_gate --only b13_collatz b45_accumulate`）

| 编译器 | 树 | b13 | b45 | 判定 |
|---|---|---|---|---|
| `20374dcc` | `323ea699`（冻结基线本身） | ≈0 | ≈0 | OK（对照） |
| `0be0b3e1` | `89aeb8d5`（v5.64.1 发布） | OK | OK | OK |
| `66489c9f` | `e86ef36c`（binrec 合入后） | OK | OK | OK |
| **`3c49a21c`** | **`36342ff7`（r2vuln 合入）** | **1.23→1.52× Δ+23.7%** | **1.04→1.33× Δ+28.3%** | **FAIL×2** |

⇒ 肇事者是 **r2vuln 合入**（`tools/stage0/qlm.py` 与 `bootstrap/qlmc/qlmc.qma` 的
输入健壮性第二轮），不是 b33 内联限流、AVXM 或 binrec。

### 2.3 根因（指令级）

r2vuln 把 `with_oom` 从 `uses_free || uses_heapcfg` 改成**恒 1**（qlmc.qma:52643），
于是 `_gen_oom` 的 OOM 诊断例程 + 46 B 消息**对每个程序**发射进 `.text` 的运行库段；
运行库在用户函数**之前**，且 `__alloc` 出口额外多了 `sub rsp,8; call` 共 12 B ⇒
**+112 B 位移**，所有用户函数的绝对地址整体平移 → 短循环跨 32 B 窗。实测：

```bash
# 旧编译器 vs 修复前编译器编同一份 b13/b45（ELF）
/tmp/relgate/b13_old  vs  /tmp/relgate/b13_new   # b13: 1.198×（min-of-9，进程内）
/tmp/relgate/b45_old  vs  /tmp/relgate/b45_new   # b45: 1.191×
# b13 的 OOM 消息落在 1317 B 处（运行库段，用户函数之前）→ 证实布局位移
```

### 2.4 修法（`4941ba9a`，只改 `bootstrap/qlmc/qlmc.qma`）

1. `_gen_oom(ctx)` 移到**用户函数拼接之后**发射（与 v4.224 `RT_NOWN`、v4.227
   `mem_move` 的既有先例同构；CALLRT 走 FK_RT 回填，发射顺序不影响正确性）；
2. `__alloc` 的 OOM 出口改成 `jmp RT_OOM`（不压返回地址 ⇒ 例程入口 rsp 仍是常规
   ≡8，不动既有栈对齐），并用 `_oom_fb_len()` **现量兜底路径长度**做 nop 等长填充
   —— 运行库长度与修前**逐字节一致**（第一版硬编码 21 B 多补了 16 B，用户函数
   整体 +16，b13 仍慢 13%，已由 `cmp` 判据抓出并改掉）；
3. A64 不发射这段（A64 的 OOM 由 `_a64_gen_alloc_a64` 自己发）：A64 产物与
   `3c49a21c` **逐字节相同**（`hello` / `robust_oom_alloc` / `robust_oom_vec_new`
   三例 `cmp` rc=0）。

### 2.5 修复后验证

| 判据 | 结果 |
|---|---|
| b13 产物大小 | `6781 → 6881 B`（= 旧产物 + 100 B 冷例程；用户代码零位移） |
| b45 产物大小 | `6619 → 6719 B`（同上） |
| 进程内计时（ABAB，min-of-11） | b13 **1.007×**、b45 **0.996×**（回基线，噪声内） |
| perf_gate 全表 | b13、b45 **均 OK**（见 §3） |
| OOM 三端夹具 | `robust_oom_alloc` / `robust_oom_vec_new`：ELF/PE/A64 均 **rc=1**，stderr 载荷 **46 B** 逐字节相同（md5 `3c23ed6645910b31…`；PE 前有 wine 基础设施噪声，与既往口径一致，剥离后同为 46 B） |
| 自举 | `q1 == q2 == 61fc589b…` |

## 3. 性能回归门禁（`perf_gate.py`，76 项 vs 冻结基线）

```bash
export XDG_RUNTIME_DIR=/tmp/xdg DISPLAY=:77 WINEDEBUG=-all
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe --json-out /tmp/relgate/perf_fix/summary.json
```

| 次 | 编译器 | 时间 | 判定 | 关键项 |
|---|---|---|---|---|
| run1 | `3c49a21c` | 01:15–01:37 | **FATAL（exit 2）** | pass2 `b35_branch` 编译失败（瞬态：手工同命令 rc=0；run2 未复现） |
| run2 | `3c49a21c` | 01:38–01:57 | **FAIL（exit 1）** | FAIL `b13_collatz` +21.7%、`b45_accumulate` +23.5%；SUSPECT `b10_ackermann` +16.4%、`b74_accum_poly` +10.4%；改善 b33 −77.7%、b22 −36.3%、b61 −16.3%、b44 −13.3%、b84 −11.2% |
| run3 | **`61fc589b`（修复后）** | 02:13–02:26 | **FAIL（exit 1）** | **FAIL 仅 `b23_lcs` +20.9%**（复测 4 趟 +20.5%）；SUSPECT `b10_ackermann` +21.0%；改善 b33 −78.3%、b22 −35.8%、b84 −14.2%、b52 −13.3%；OK 70 / 改善 4 / 存疑 1 / 真实回归 1 / 未决 0 / 体积回归 0 |

run3 细节（`/tmp/relgate/perf_fix/summary.json`，sha256 `fc36b999…`）：
- 噪声：本次两趟漂移 中位 2.1% / **p90 8.0%** / 最大 39.1%；基线 p90 9.3%（≤20% 闸）；
- 体积：qlm ELF 合计 556,445 B（基线 549,915 B，**+1.19%**），逐项超阈值 0 项；
- 环境：CPU/kernel/gcc/核数与冻结基线一致，`env_reasons=[]`（未 SKIP）。

### 3.1 `b23_lcs` 是 **v5.64.1 发布就带的旧回归**，不是本修复引入

`perf_gate --only b23_lcs` 逐代（vs 冻结基线 `20374dcc`，`/tmp/relgate/bisect/b23_all.log`）：

| 编译器 | 树 | 主跑 Δ | 复测合并 | 判定 |
|---|---|---|---|---|
| `20374dcc` | `323ea699`（冻结基线） | ≈0 | — | OK |
| `0be0b3e1` | `89aeb8d5`（**v5.64.1 发布**） | +18.1% | +19.0% | SUSPECT |
| `66489c9f` | `e86ef36c`（binrec 后） | +21.8% | +17.5% | SUSPECT |
| `3c49a21c` | `36342ff7`（r2vuln 后） | 单跑 OK | — | OK（布局走运） |
| `61fc589b` | 本修复后 | +21.7% | +20.0% | SUSPECT（全表 4 趟合并 +20.5% → FAIL） |

⇒ `b23_lcs`（LCS 的 DP 表 = `vec[int]` 堆数组，但行跨 12008 B、访存对缓存行/堆基址
极敏感）在 **v5.64.1 发布时**已经比冻结基线慢 +18~22%，一直贴着 20% 门限横跳；冻结
基线 `20374dcc` 对应的树 `323ea699` 是 **v5.64.1 发布之前**的快照（发布编译器是
`0be0b3e1` / `89aeb8d5`）。因此这道门在 v5.65.0 上检出的 `b23` 不是新回归，而是
**基线锚点选错了发布态**。处理建议见 §7（待 lead 拍板，本报告不擅自重冻基线：
重冻必须由发布负责人在同一协议下 `--update` 重跑并写清"旧基线=发布前快照"）。

也试过"x86-64 ELF 的 bss 一律 64B 对齐"（让堆基址不随 `.text` 漂移）来救 b23：
`b23` 仍 1.95×（+22.2%，`/tmp/relgate/bisect/fix4/log.txt`），已回退、未入库。

## 4. A64 12 级门禁（`run_a64_gates.sh`）

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
  --workdir /tmp/relgate/a64 --summary-out /tmp/relgate/a64_summary.txt
# rc=1；11 PASS / 1 FAIL / 0 SKIP；总耗时 225.60 s
```

| # | 级 | 计数 | 耗时 | 判定 |
|---|---|---|---:|---|
| 1 | a64_mem | 41 通过 / 0 失败 / 0 跳过 | 1.84 s | PASS |
| 2 | a64_arch | 22 / 0 | 1.65 s | PASS |
| 3 | a64_prologue | 5 / 0 / 0 | 0.22 s | PASS |
| 4 | gfx（三端图形矩阵） | 25 / 0 / 1 跳过 | 35.80 s | PASS |
| 5 | ucore_parity | 10 / 0 | 8.57 s | PASS |
| 6 | a64_str2int | 48 / 0 / 0 | 0.60 s | PASS |
| 7 | toml_serial | 64 / 0 | 2.04 s | PASS |
| 8 | a64_f64 | 44 / 0 / 0 | 1.49 s | PASS |
| **9** | **a64_exec**（syscall 闸 + 全量夹具执行对拍） | **292 SAME / 1 DIFF / 86 SKIP** | 98.57 s | **FAIL** |
| 10 | a64_bss_align | 40 / 0 | 44.72 s | PASS |
| 11 | a64_net | 21 / 0 / 0 | 28.41 s | PASS |
| 12 | a64_epoll | 10 / 0 | 1.43 s | PASS |

### 4.1 唯一 FAIL：`tests/robust_mem_copy_overlap.qma`（r2vuln 新夹具）断言与文档冲突

- 实测（`/tmp/relgate/a64/a64exec/tests_robust_mem_copy_overlap.qma/`）：
  - ELF：`1 2 1 2 3 4 5 6 7 8 | 3 4 5 6 7 8 9 10`
  - A64：`1 2 1 2 1 2 1 2 1 2 | 3 4 5 6 7 8 9 10`
- 夹具注释声称「`mem_copy` 的实现是 **memmove 语义**（dst>src 反向搬、dst<src 正向搬）」。
  **这与 `docs/02-language.md:947` 冲突**：文档写的是「`mem_copy` 是**前向**的，重叠
  时会破坏源数据；`mem_move` 才是反向、用于 dst>src 重叠」。
- 反证探针（n=100、dst=src+2 跨 32 B 块）：ELF = `… 31 32 31 32 35 36 …`（32 B 块边界
  处被破坏）、A64 = `1 2 1 2 …`（逐字节前向传播）——**x86 也不是 memmove 语义**，
  只是 n<16 时走"整块 8 B load+store"，n=8 的夹具例子恰好等价于反向搬。
- `mem_move(dst>src, 重叠)` 的文档语义经实测三端一致（n=32、shift 2：
  ELF/A64 都是 `1 2 1 2 3 4 5 6 7 8 9 10`）。
- 结论：**不是 A64 产品缺陷，是 r2vuln 夹具把未定义的实现细节钉成了契约**；
  `DEFECT-R2-VULN.md` §2.6.2 / §4.1 的「mem_copy 重叠 = memmove 语义」「A64 ✅」是
  **未实测的假绿**（该报告 §7.2 已自认三端矩阵没跑）。修法待 lead 拍板：A) 修夹具钉
  文档语义（+ errata），零产品风险；B) 改 A64 `mem_copy` 为 8 B 块前向（产品改动）。

## 5. A64 执行级全量差分（`a64_exec_sweep.py`，a64_exec 级内嵌）

```text
[9/12] a64_exec  A64 执行级差分（内部 syscall 号分叉 + 420 夹具两格执行对拍）
  汇总：SAME 292 / DIFF 1 / ENV_DIFF 2 / A64_REJECT 92 / SKIP_BOTH 81 / SKIP_TIMEOUT 5
        合计 473（97.3s）
```

- **DIFF 1 = §4.1 的 `robust_mem_copy_overlap.qma`**（同上）；`ENV_DIFF 2` 是环境相
  关 API（`cores()`、裸 `syscall(`，见日志）；`SKIP_TIMEOUT 5` 是网络/长睡眠夹具
  两侧都超时（既有口径）；`A64_REJECT 92` 是 A64 后端未实现的 opcode/RT（编译期点
  名拒绝，不是失败）。
- JSON 明细：`/tmp/relgate/a64/a64exec/sweep.json`；日志
  `/tmp/relgate/a64/logs/a64_exec.log`。

## 6. win 套件（`tests/run_win_tests.py`，Linux + wine）

```bash
# 在第二隔离树 /root/Quelmara/wt-relgate-win 里（build/qlmc.exe = 61fc589b… 起步）
export XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all
python3 tests/run_win_tests.py
```

<!-- TBD-WIN -->

## 7. 待决 / 未覆盖（诚实清单）

1. **`b23_lcs` 的处置未定**（§3.1）：它是 v5.64.1 发布的旧回归。建议把冻结基线重锚到
   v5.64.1 发布编译器（`0be0b3e1`/`89aeb8d5`，同机同协议 `--update` 实跑），并把
   `b23` 转 v5.65.1 跟踪；不重冻就等于用"发布前快照"当基线、v5.65 永远红。
2. **A64 12 级的 1 FAIL 处置未定**（§4.1）：建议修 r2vuln 夹具（钉文档语义）+ 在
   `DEFECT-R2-VULN.md` 加 errata；修完只需重跑 `--only a64_exec` 得到 12/12。
3. **`b10_ackermann` +21.0% 存疑**：基线漂移 14.9%（微秒级、`C<0.5 ms` 保护档），
   按门禁口径不判 FAIL；未做进一步复测。
4. **`gate_all` 24 项没有在本分支重跑**：它由 lead 在最终合入树跑（本报告 §1.1 证明
   代码树与 `abd9e56c` 相同、仅多本修复）。本分支侧的轻门禁（check_docs/check_cases/
   ledger/status_doc）在报告提交前复跑，见附录。
5. **三端图形矩阵**（`gfx_test.py`）由 A64 12 级第 4 级覆盖（25/0/1 SKIP，实战同
   `gate_all` 的 gfx 项）；`elf_diff` 由 `abd9e56c` re-gate 覆盖（338/0/4）。
6. **win 套件已知环境假红**（与 v5.62/v5.63 报告同口径）：headless wine 的
   `err:systray:` 噪声未被 `_WINE_NOISE_KEYS` 过滤 → assert 失败路径可能 1 条假红；
   `bootstrap_test --strict` 五级链用套件内嵌 stage-1 可能超时 1 条。均给最小复现。

## 8. 复跑命令（一条条可复制）

```bash
# 0) 环境
export XDG_RUNTIME_DIR=/tmp/xdg DISPLAY=:77 WINEDEBUG=-all

# 1) 编译器（从 36342ff7 + 4941ba9a 源码构建；build/qlmc.exe 由上一个发布编译器 3c49a21c 编）
cd /root/Quelmara/wt-relgate
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe.next
wine build/qlmc.exe.next build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
cmp /tmp/q2.exe build/qlmc.exe.next      # rc=0

# 2) 性能回归门禁（空载；两趟 × min-of-5 + 自动复测）
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe --json-out /tmp/perf/summary.json

# 3) A64 12 级（含 a64_exec 全量执行对拍）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
  --workdir /tmp/a64 --summary-out /tmp/a64_summary.txt

# 4) win 套件（隔离树）
cd /root/Quelmara/wt-relgate-win && python3 tests/run_win_tests.py

# 5) OOM 三端（诊断载荷 46 B）
wine build/qlmc.exe build tests/robust_oom_alloc.qma --target elf   -o /tmp/oom.elf
wine build/qlmc.exe build tests/robust_oom_alloc.qma --target win   -o /tmp/oom.exe
wine build/qlmc.exe build tests/robust_oom_alloc.qma --target arm64 -o /tmp/oom.a64
/tmp/oom.elf; wine /tmp/oom.exe; chmod +x /tmp/oom.a64 && /tmp/oom.a64
# 三端均 rc=1，stderr 46 B（PE 需剥 wine 基础设施噪声行）
```

## 附录 A：原始日志与产物（sha256）

| 文件 | 内容 |
|---|---|
| `/tmp/relgate/fixpoint_fix.log` | 修复后编译器自举不动点（`86dfc491…`） |
| `/tmp/relgate/perf_gate.log` | run1 FATAL（b35 瞬态） |
| `/tmp/relgate/perf_gate2.log` | run2 FAIL（b13/b45）（`14bbaaf4…` 是 run3） |
| `/tmp/relgate/perf_gate3.log` | run3 FAIL（仅 b23）（`14bbaaf4c83d…`） |
| `/tmp/relgate/perf_fix/summary.json` | run3 机器可读判定（`fc36b999…`） |
| `/tmp/relgate/bisect/all.log` | b13/b45 四代编译器 bisect |
| `/tmp/relgate/bisect/b23_all.log` | b23 四代编译器 bisect（`77ba6dc5…`） |
| `/tmp/relgate/a64_gates.log` | A64 12 级完整日志（`707ef630…`） |
| `/tmp/relgate/a64_summary.txt` | A64 12 级摘要（`1fde783c…`） |
| `/tmp/relgate/a64/a64exec/sweep.json` | A64 执行级全量 JSON 明细 |
| `/tmp/relgate/win_suite.log` | win 套件完整日志（见 §6） |
| `/tmp/r2/re_gate_summary.json` | `abd9e56c` 的 24/24 re-gate（`b0405b1a…`，引用） |

修复分支：`/root/Quelmara/wt-relgate`，分支 `relgate`；提交 `4941ba9a`
（compiler 修复）+ 本报告提交。主树 / `VERSION` / `RELEASE.md` 全程未动。
