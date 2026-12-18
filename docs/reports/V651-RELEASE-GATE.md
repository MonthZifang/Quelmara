# V651-RELEASE-GATE —— v5.65.1 发布树门禁证据（f5a6bc83 / qlmc 675e3bc0）

> 口径：2026-12-18 UTC，主树 `master` = `f5a6bc83`（v5.65.1 prep，`git status --porcelain` 空），
> 发布编译器 `build/qlmc.exe` = **675e3bc0**（V651 集成树自举不动点编译器，1,957,888 B）。
> 所有数字均来自本报告列出的实跑日志，未手写。

## 0. 结论

**可发 v5.65.1。** 在发布树 `f5a6bc83`/编译器 `675e3bc0` 上：

- `gate_all` **24/24 PASS**（67m20s，dirty 0）；
- 自举不动点 **q1 == q2 == `675e3bc0`**（q3 亦为同一 md5，见 §3）；
- A64/三端图形/统一核心 **12/12 PASS**，A64 执行级 sweep **476 夹具无分叉**；
- `perf_gate` 76 项 vs 冻结基线：**PASS**（真实回归 0、改善 5、存疑 3，噪声 p90 9.3%）；
- PE 线程 teardown 缺陷形状 **2000/2000 rc=0**（232.3 s），长活线程不挂死（0.12 s 自然退出）。
- **win 全量套件在 v5.65.1 树实跑：PASS 340 / FAIL 0 / SKIP 17（357 条判定，
  2595.0 s，06:48–07:31 UTC）**，SKIP 全部为平台性（非 Windows 的 PE 服务端/调试 API），
  见 §5.4。

三端覆盖已闭合：ELF（stage-0 差分）/ PE（wine）/ A64（qemu）三面均有发布树实跑证据；
仍无真 Windows 机器，Windows 原生执行维持历史未覆盖口径（见 §6）。

## 1. 树指纹与环境

| 项 | 值 |
|---|---|
| git HEAD | `f5a6bc83f71d933021e4d1c33740f9b4f941d1ff`（master，工作区干净） |
| VERSION | 5.65.1 |
| 编译器 | `build/qlmc.exe`，md5 **675e3bc0c3fc66100b66d62b8e3d8ab5**，sha256 `f983a7af5c46ac0cb00266728ca68bd5f6791acc0f00616e47a2fabed73b6439`，1,957,888 B |
| 编译器来源 | V651 集成树（`v651prep`）自举不动点 q1==q2==q3；本报告 §3 在发布树上复验 q1==q2==发布编译器同 md5 |
| OS / kernel | Linux 7.0.0-44-generic x86_64 |
| CPU | Intel Xeon D-1581 @ 1.80 GHz，24 核 |
| 内存 | 9,933 MB |
| gcc | gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0 |
| wine | wine-10.0 (Ubuntu 10.0~repack-12ubuntu1) |
| qemu | qemu-aarch64 10.2.1 (Debian 1:10.2.1+ds-1ubuntu3.4) |
| binutils | aarch64-linux-gnu-objdump 2.46 |
| Python | 3.14.4 |
| gate_all 起跑 loadavg | 2.90 2.60 3.01；全表期间 1.9–4.4 波动（win 套件同机尾部重叠，见 §5.4） |
| perf_gate 起跑 loadavg | 1.57 1.57 2.19（06:10 UTC） |
| win 套件起跑 loadavg | 2.71 2.75 2.87（06:48 UTC）；[9b] 期间 spguard/gate_v652 并发，峰值 ~4.5，结束 3.47 |
| win 套件 runner | winsuite 分支加固版 `tests/run_win_tests.py`，md5 `ddb8bf9254bda34991982026773e14b9`，硬上限 5400 s |

工作区：`/root/Quelmara/wt-v651gate`（分支 `v651gate`，从 `f5a6bc83` 起；
`build/` 为忽略目录），`gate_all`/`perf_gate` 均在此跑，主树只读。

## 2. gate_all 24 项（命令、rc、逐项计数）

命令：

```bash
cd /root/Quelmara/wt-v651gate
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # md5 675e3bc0 先行核对
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/v651gate/gate \
    --json-out /tmp/v651gate/gate/summary.json
```

原始日志：`/tmp/v651gate/gate/run.out`（逐项）、`/tmp/v651gate/gate/logs/<item>.log`、
机器摘要 `/tmp/v651gate/gate/summary.json`。**24/24 PASS，退出码 0**（dirty 0，总耗时 67m20.0s）。

| # | 项 | 结果 | 计数 / 耗时 |
|---|---|---|---|
| 1 | docs | PASS | 1.28 s |
| 2 | cases（--strict --max-gap 108） | PASS | 108/108 棘轮 1.90 s |
| 3 | static_words | PASS | 0.86 s |
| 4 | bad | PASS | 8.80 s |
| 5 | qlmc_test | PASS | **887 条全过（FAIL 0 / SKIP 0）**，2960.8 s |
| 6 | bootstrap | PASS | **q1==q2==675e3bc0**，14.18 s |
| 7 | elf_diff | PASS | **350 通过 / 4 SKIP / 0 已知红 / 0 FAIL（354/354 用例）**，949.9 s |
| 8 | gfx_test | PASS | **25 PASS / 0 FAIL / 1 SKIP**，28.32 s |
| 9 | names | PASS | 0.90 s |
| 10 | origin | PASS | 3.58 s |
| 11 | ledger（backlog_gen --check） | PASS | 7.12 s |
| 12 | ledger_status | PASS | 314 条任务行；0.09 s |
| 13 | stdlib_doc（--check --require-doc） | PASS | 78 模块 / 831 函数；0.24 s |
| 14 | builtin_arity | PASS | 0.12 s |
| 15 | op_names | PASS | 0.11 s |
| 16 | status_doc（06-status 机器区块） | PASS | 0.28 s |
| 17 | std_import（78 模块单独导入） | PASS | 18.67 s |
| 18 | std_elf_lib（--strict --max-gap 13） | PASS | **必过 65/65；已声明缺口 13 ≤ 13**；11.95 s |
| 19 | irdump | PASS | **8 通过 / 0 FAIL**；0.43 s |
| 20 | bench_gate | PASS | **12 通过 / 0 FAIL**；11.42 s |
| 21 | qlmc_tail（尾递归/RET0/百万深） | PASS | 1.37 s |
| 22 | autovec_dot | PASS | **14 通过 / 0 FAIL / 1 SKIP**；1.70 s |
| 23 | autovec | PASS | **82 通过 / 0 FAIL / 5 SKIP**；12.67 s |
| 24 | ucore（20 组合） | PASS | **0/20 failed**；3.18 s |

## 3. 自举不动点（gate_all #6 原始输出，`/tmp/v651gate/gate/logs/bootstrap.log`）

```
[q1] wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o q1.exe   rc=0 7.11s
[q2] wine q1.exe        build bootstrap/qlmc/qlmc.qma --target win -o q2.exe   rc=0 7.05s
[cmp] md5(q1)=675e3bc0c3fc66100b66d62b8e3d8ab5
[cmp] md5(q2)=675e3bc0c3fc66100b66d62b8e3d8ab5
[cmp] q1 == q2（不动点成立）
```

即：发布编译器编自己 = 自己编自己 = 发布编译器本身（q1==q2==`675e3bc0`），
且与 V651 集成树 `q1==q2==q3=675e3bc0` 一致 —— v5.65.1 的编译器是稳定不动点。
（本树源码与基线编译器同源，故 q1 与基线 md5 相同；gate_all 判据本身只要求 q1==q2。）

## 4. 性能回归门禁 perf_gate（76 项 vs 冻结基线）

命令：

```bash
cd /root/Quelmara/wt-v651gate
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe \
    --json-out /tmp/v651gate/perf/summary.json
```

原始证据：`/tmp/v651gate/perf/run.out`、`/tmp/v651gate/perf/summary.json`、
测量报告 `build/perf_gate/PERF-VS-C.md`（worktree 忽略目录）。

- **PERF_GATE: PASS**（退出码 0）。起跑 loadavg **1.57 1.57 2.19**；测量 1022.3 s
  （两趟 × min-of-5），复测 4 项。
- 冻结基线：`bench/perf_vs_c_baseline.json`（76 项，2026-12-18T02:53:13Z，
  **v5.64.1 发布编译器 `45ceb22b`（v5.65.0 发版时重锚）**；gcc 15.2.0 /
  Xeon D-1581 / 24 核 / wine 10.0，与本机一致）——即本门禁的参照系是
  "v5.64.1 → v5.65.1"，不是"v5.65.0 → v5.65.1"。
- 噪声：本次两趟漂移 中位 2.6% / p90 9.3% / 最大 33.2%（基线 p90 9.1%，
  噪声闸 ≤20%，通过）。
- 判定：OK 68、改善 5、存疑 3、**真实回归 0**、未决 0、体积回归 0、复测 4。
- 改善（≥10% 更快）：
  **b33_startup −75.2%**（3.78×→0.94×）、**b23_lcs −16.2%**（1.89×→1.58×）、
  **b48_sum_matrix −16.2%**（1.09×→0.91×；本次漂移 33% 只影响幅度不改方向）、
  **b61_cache_scan −15.4%**（1.22×→1.03×）、**b77_rec_fib −13.0%**（2.11×→1.84×）。
- 存疑（10–20% 带内，复测后仍存疑，按口径不判 FAIL）：b42_matrix_transpose
  +15.6%（复测合并 4 趟）、b71_sum_squares +10.6%、b86_matrix_diag +11.8%。
  三项都是矩阵/求和类且基线漂移 7–17%，列为 v5.65.2 复核项；b87_memcopy_big
  主跑 +10.2% 经复测合并 +3.4% → OK。
- 体积：qlm ELF 合计 **556,429 B**（基线 548,433 B，Δ +1.46%），逐项超 10% 阈值 **0 项**。
- 与 v5.65.0 发布门禁（V565-RELEASE-GATE §3.2 run4，同一冻结基线）对账：
  v5.65.0 = OK 70 / 改善 5 / 存疑 1（b42 +13.5%）/ 真实回归 0 / 噪声 p90 7.2%；
  本版 = OK 68 / 改善 5 / 存疑 3（b42 +15.6%、b71 +10.6%、b86 +11.8%）/
  真实回归 0 / 噪声 p90 9.3%。b42 两版都存疑（v5.65.0 已记录），b71/b86 新增存疑；
  b23 从 v5.64.1 的 1.89× 降到 1.58×（−16.2%，与 V651 集成复核 −17.3% 同向），
  b33 保持 v5.64.1 修复后的 0.94×。三项存疑一起列为 v5.65.2 复核清单。


## 5. 三端证据

### 5.1 A64 / 三端图形 / 统一核心 12 级（发布树实跑）

日志：`/tmp/a64_v651.log`（04:06–04:14 UTC，workdir `/tmp/ci`，Xvfb :90，
root=`/root/Quelmara/Quelmara`、branch=`master @ f5a6bc83`、compiler md5
`675e3bc0`、`/tmp/ci/qlmc_ref.md5` 同 md5 —— 与本报告 HEAD/编译器同一，故可直接引用）。

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci
```

| # | 项 | 结果 | 计数 | 耗时 |
|---|---|---|---|---|
| 1 | a64_mem | PASS | 41/0 | 36.71 s |
| 2 | a64_arch | PASS | 22/0 | 28.26 s |
| 3 | a64_prologue | PASS | 5/0 | 2.86 s |
| 4 | gfx（三端图形） | PASS | 25/0/1 SKIP | 102.80 s |
| 5 | ucore_parity | PASS | 10/0 | 10.70 s |
| 6 | a64_str2int | PASS | 48/0 | 8.69 s |
| 7 | toml_serial | PASS | 64/0 | 40.63 s |
| 8 | a64_f64 | PASS | 44/0 | 27.75 s |
| 9 | a64_exec（含 sweep） | PASS | 295/0/86 SKIP | 232.67 s |
| 10 | a64_bss_align | PASS | 40/0 | 3.85 s |
| 11 | a64_net | PASS | 21/0 | 1.78 s |
| 12 | a64_epoll | PASS | 10/0 | 1.04 s |

**12/12 PASS**；PASS 子项合计 625，SKIP 1（gfx 的 Windows 专属项）+ a64_exec 内 86。

### 5.2 A64 执行级全量 sweep（476 夹具）

日志：`/tmp/sweep_v651.log`（04:15–04:20 UTC）。

```bash
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4
```

结果：**SAME=295、ENV_DIFF=2、A64_REJECT=93、SKIP_BOTH=81、SKIP_TIMEOUT=5，
合计 476（117.8 s），退出码 0（无分叉）**。
硬判据 `DIFF / TIMEOUT / EXEC_ERR = 0` 成立；A64_REJECT（编译期已明确拒绝）与
SKIP_BOTH（两侧都编不出）不是红（口径见 `docs/reports/A64-EXEC-SWEEP.md`）。

### 5.3 PE 线程 teardown 2000 次压测（v5.65.1 新修，直接证据）

命令：

```bash
python3 tests/tstart_teardown_test.py --qlmc build/qlmc.exe --runs 2000
```

原始日志：`/tmp/v651gate/win/tstart2000.log`（06:32–06:36 UTC）。

- [1] **缺陷形状**（= `s67_thread_elf` 去掉收尾 `sleep_ms` 的形状：4 个
  `thread_start` 线程各写独占槽，主线程轮询到结果后**不等 join 直接返回**）：
  **2000/2000 rc=0**（232.3 s，rc 分布 `{0: 2000}`；修前同形状 ~2/300 rc=139）。
- [2] `tests/tstart_longrun.qma`（长活线程 + main 返回）：进程 **0.12 s 自然退出**，
  rc=0，stdout 逐字节 `tstart-longrun started\ntstart-longrun bye\n`
  —— 未引入"等长活线程而挂死"的回归。
- 结论 **PASS**：退出期回收 + 长活线程不挂死。


### 5.4 win 全量套件（v5.65.1 发布树实跑，06:48–07:31 UTC）

命令（worktree 从 `winsuite` 分支取 helper-23 加固 runner，跑完 `git checkout --`
还原，不把 runner 差异带进证据分支）：

```bash
cd /root/Quelmara/wt-v651gate
md5sum build/qlmc.exe                    # 675e3bc0c3fc66100b66d62b8e3d8ab5
git show winsuite:tests/run_win_tests.py > tests/run_win_tests.py
md5sum tests/run_win_tests.py            # ddb8bf9254bda34991982026773e14b9（_sp_run 加固版）
timeout 5400 python3 -u tests/run_win_tests.py \
    > /tmp/v651gate/win/win_suite_v651.log 2>&1
git checkout -- tests/run_win_tests.py
```

原始日志：`/tmp/v651gate/win/win_suite_v651.log`（21,533 B，sha256
`8a28932eab57beab14afae2b3f900ce1c6b68de602f94328f4a4536ca8fbd270`）。

**结果：PASS 340 / FAIL 0 / SKIP 17（357 条判定），耗时 2595.0 s（43m15s），
WIN_SUITE_EXIT=0，无超时、无产品失败。**

- `[9b]` stage-1 编译器差分：**qlmc_test 887/0**；自举五级链 PASS
  （stage-2 可用且与 stage-1 逐字节等价）；parser 声明级对拍 **503/0**（504 源文件）；
  并行编译门禁 stage-2 `-j4 × 60` 全成功且产物 `== -j1`。
  v5.65.0 同一步曾因与发布 gate 双重并发撞 2700 s 上限记 FAIL（环境假红），
  本版未复现（[9b] 在 2700 s 上限内完成）。
- 起跑编译器 **675e3bc0**（日志表头核对）；结束时 `build/qlmc.exe` = `ff19d808`
  （13,283,328 B）是 `[9b]` 内 `bootstrap_test.py --strict` 内建 stage-1 的既定覆盖
  行为（与 v5.65.0 门禁相同），不是发布编译器被替换的证据。
- **17 条 SKIP 全部为平台性**（非 Windows 环境无 PE 服务端运行时/调试 API）：
  gzip zlib 互操作、IOCP reactor、网络内建 E2E、对端地址 E2E、UDP 内建 E2E、
  UDP 发送 E2E、UDP6 发送 E2E、跨模块 const、tcp_connect E2E、args E2E、
  交叉验证（需 Windows+WSL）、调试链路、http_router E2E、gzip HTTP E2E、
  reactor 双栈、WebSocket E2E、SSE E2E。无产品失败被记为 SKIP；无 FAIL 需归因。
- 并发背景（如实记录）：起跑 loadavg 2.71；`[9b]` 与 helper-26 的 spguard
  qlmc_test（06:37–06:55）及 `/tmp/gate_v652` 的 gate_all qlmc_test（07:04 起）
  同机重叠，全程 loadavg 2.7–4.5、结束 3.47；该负载下仍 0 FAIL。
- 与 v5.65.0 树（winsuite 分支 c73d6d73 / 编译器 61fc589b，同一加固 runner）对账：
  **336 PASS / 1 FAIL / 18 SKIP（355 判定，4729.7 s）** → 本版
  **340 / 0 / 17（357 判定，2595.0 s）**：唯一 FAIL（[9b] 并发超时假红）消失，
  `并行编译门禁` 由 SKIP 转 PASS；判定数 +2 即 v5.65.0 因 [9b] 超时提前 return
  而未执行的「自举五级链」「parser 声明级对拍」两项（本版各计 1 条 PASS）。
  v5.65.0 数据仅作历史对照，不作 v5.65.1 证据。

## 6. 覆盖矩阵（哪一格由哪次实跑覆盖 / 未覆盖及原因）

| 面 | v5.65.1 证据 | 状态 |
|---|---|---|
| 编译器功能（PE 差分全量） | gate_all #5 qlmc_test 887/0 + #4 bad | PASS |
| 自举不动点 | gate_all #6 q1==q2==675e3bc0 | PASS |
| ELF 差分（stage-0 native vs qlmc） | gate_all #7 elf_diff 350/0/4 | PASS |
| 三端图形（win/elf/arm64） | gate_all #8 gfx 25/0/1 + A64 12 级 #4 gfx 25/0/1 | PASS |
| A64 运行库/指令/执行级 | A64 12 级 12/12 + sweep 476 无分叉 | PASS |
| 台账/文档/静态一致性 | gate_all #1–4、#9–18 | PASS |
| 特性专项（autovec/tail/ucore/irdump/bench） | gate_all #19–24 | PASS |
| perf_gate（76 项 vs 冻结基线） | PASS（真实回归 0、改善 5、存疑 3、噪声 p90 9.3%） | PASS |
| PE 线程 teardown | tstart 2000/2000 rc=0 + longrun 0.12 s 退出 | PASS |
| win 全量套件（v5.65.1） | 340 PASS / 0 FAIL / 17 SKIP（357 判定，2595.0 s，§5.4） | PASS |
| Windows 原生（真 Windows 机） | 无 | 未覆盖（wine 口径，历史同） |

## 7. 与 v5.65.0 发布门禁的差异

- v5.65.0 gate_all 1864 s → 本树 **4040 s**：qlmc_test 2960.8 s（同机同日
  两次 win 套件/qmlc_test 重叠 + 本机较慢），elf_diff 949.9 s；全项 24/24 无红。
- win 套件：v5.65.0 树 336/1/18（4729.7 s，唯一 FAIL 为 [9b] 并发超时假红，
  由加固 runner 的进程组收尾可见）→ v5.65.1 树 **340/0/17（2595.0 s）**，
  0 超时 0 FAIL；runner 加固（`_sp_run` 进程组 + 超时收敛）在两棵树均验证有效。
- v5.65.1 新增的 b23 归纳放宽与 PE teardown 修在本门禁内全部可见：
  qlmc_test/elf_diff 无新增回归，tstart 压测直接验证 teardown。

## 8. 复跑清单（一条命令一份证据）

```bash
# 0) 拿发布编译器
md5sum build/qlmc.exe   # 675e3bc0c3fc66100b66d62b8e3d8ab5

# 1) 24 项门禁（约 67 min）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/v651gate/gate --json-out /tmp/v651gate/gate/summary.json

# 2) 性能回归门禁（约 25 min）
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe \
    --json-out /tmp/v651gate/perf/summary.json

# 3) A64 / 三端图形 12 级（约 8 min）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci

# 4) A64 执行级 sweep（约 2 min）
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4

# 5) PE teardown 2000 次（约 5–8 min）
python3 tests/tstart_teardown_test.py --qlmc build/qlmc.exe --runs 2000

# 6) win 全量套件（约 43 min；winsuite 分支加固 runner，跑完还原）
git show winsuite:tests/run_win_tests.py > tests/run_win_tests.py
timeout 5400 python3 -u tests/run_win_tests.py \
    > /tmp/v651gate/win/win_suite_v651.log 2>&1
git checkout -- tests/run_win_tests.py
```
