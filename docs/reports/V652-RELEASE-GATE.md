# V652-RELEASE-GATE —— v5.65.2 发布树门禁证据（1ea26ae7 / qlmc aad8e838）

> 口径：2026-12-18 UTC，主树 `master` = `1ea26ae7`（v5.65.2 prep，
> `git status --porcelain` 空），发布编译器 `build/qlmc.exe` = **aad8e838**
> （1,963,008 B）。本报告所有数字均来自下表列出的实跑日志，未手写。
>
> 分工：`gate_all` 24 项由 lead 在主树实跑（`/tmp/gate_v652`）；A64 12 级 /
> sweep / perf_gate 由 lead 在空载窗口复跑并回填（`/tmp/a64_v652.log`、
> `/tmp/sweep_v652.log`、`/tmp/perf_v652/`）；本分支同时保留一份**并行实跑
> 对照**（A64/sweep/autovec 专项，日志 `/tmp/v652gate/`），两份一致即互证。
> **标注「待回填」的格子由 lead 填。**

## 0. 结论

**可发 v5.65.2（`perf_gate` 与 lead 复跑数字回填后定稿）。** 已实跑证据：

- `gate_all` **24/24 PASS**（47m31s，`dirty 0`，编译器 aad8e838）：
  `qlmc_test` **887/0**、`elf_diff` **350/4 SKIP/0**、自举不动点
  **q1 == q2 == `aad8e838`**；
- A64/三端图形/统一核心 **12/12 PASS**（并行实跑 230.17s，子项 625 PASS）；
- A64 执行级 sweep **476 夹具无分叉**（`DIFF=TIMEOUT=EXEC_ERR=0`，112.5s）；
- 本版核心形状专项：`auto_vec_a64_test` **63/0/0**、`auto_vec_ext_test`
  **26/0/2**（AVXM/AVXDP 的 A64 发射器与 `--no-avxm/--no-avxv` 回退）；
- x86 产物零变化：**76/76 bench ELF 逐字节同 v5.65.1 基线编译器**
  （AUTOVEC8-A64-REPORT §3.2；`qlmc.qma` 与分支 tip `5661bf10` 逐字节相同，
  故该证据对发布编译器直接成立）；
- `perf_gate` 76 项 vs 冻结基线：**（待回填：lead `/tmp/perf_v652/`）**。

唯一未覆盖格：**win 全量套件不在本版重跑（记 SKIP）**，理由见 §8.1；
PE 面由 gate_all #5/#7/#8（qlmc_test 887/0、elf_diff、gfx）兜底。

## 1. 树指纹与环境

| 项 | 值 |
|---|---|
| git HEAD | `1ea26ae70ad87d7804f4c98453f0cafe7f66f256`（master，工作区干净） |
| VERSION | 5.65.2 |
| 编译器 | `build/qlmc.exe`，md5 **aad8e838360f3cb92eff33f6ecffbe8c**，sha256 `520782bb4baae43b4cc416dcfa6e1f9deef8886f8cabe6e3a444333ef6ed06d7`，1,963,008 B |
| 基线编译器（A/B 参照） | `675e3bc0c3fc66100b66d62b8e3d8ab5`（v5.65.1 发布编译器，1,957,888 B） |
| 编译器来源 | 本版 `v5.65.1 → A64 AVXM/AVXDP` 合并树自举不动点 q1==q2==q3；本报告 §2 在发布树上复验 q1==q2==发布编译器同 md5 |
| 分支 / 工作区 | `v652gate`（从 `1ea26ae7` 起）+ `/root/Quelmara/wt-v652gate`；门禁在前瞻树同 HEAD 上跑 |
| OS / kernel | Linux 7.0.0-44-generic x86_64 |
| CPU | Intel Xeon D-1581 @ 1.80 GHz，24 逻辑核 |
| 内存 | 9,933 MB |
| gcc | gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0 |
| wine | wine-10.0 (Ubuntu 10.0~repack-12ubuntu1) |
| qemu | qemu-aarch64 10.2.1 (Debian 1:10.2.1+ds-1ubuntu3.4) |
| binutils | aarch64-linux-gnu-objdump 2.46 |
| Python | 3.14.4 |
| gate_all 起跑 loadavg | 2.90 2.60 3.01（07:04 UTC）；A64/sweep 并行段 2.3–4.5 |
| perf_gate 起跑 loadavg | （待回填：lead 空载窗口） |

## 2. gate_all 24 项（lead 主树实跑，本报告引用原始日志）

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
  --workdir /tmp/gate_v652 --json-out /tmp/gate_v652/summary.json
```

原始证据：`/tmp/gate_v652/summary.json`（head `1ea26ae7`、compiler md5
`aad8e838`、`dirty 0`、`exit_code 0`、`total_duration_s 2851.482`）、
逐项日志 `/tmp/gate_v652/logs/*.log`。

**24/24 PASS / 0 FAIL / 0 SKIP**（main 8 + aux 10 + feat 6）。

| # | 项 | 结果 | 计数 / 耗时 | 日志 |
|---|---|---|---|---|
| 1 | docs | PASS | 843 个 Markdown / 0.78 s | `logs/docs.log` |
| 2 | cases | PASS | RATCHET `108<=108`、CASES 354（真差分 351 + qlmc-only 3）/ 6.54 s | `logs/cases.log` |
| 3 | static_words | PASS | std 66 + qlmc 19 槽 / 1.02 s | `logs/static_words.log` |
| 4 | bad | PASS | 112 负向 / 43 两侧同文 / 11.18 s | `logs/bad.log` |
| 5 | qlmc_test | PASS | **887 通过 / 0 失败 / 0 跳过** / 1535.61 s | `logs/qlmc_test.log` |
| 6 | bootstrap | PASS | **q1 == q2 == aad8e838**（1,963,008 B）/ 10.68 s | `logs/bootstrap.log` |
| 7 | elf_diff | PASS | **350 通过 / 4 跳过 / 0 失败**（354/354）/ 1032.19 s | `logs/elf_diff.log` |
| 8 | gfx_test | PASS | 25 通过 / 0 失败 / 1 跳过 / 161.03 s | `logs/gfx_test.log` |
| 9 | names | PASS | 旧名/旧扩展名 0 残留 / 2.68 s | `logs/names.log` |
| 10 | origin | PASS | 依赖原创性 / 13.53 s | `logs/origin.log` |
| 11 | ledger | PASS | BACKLOG 生成器一致 / 7.33 s | `logs/ledger.log` |
| 12 | ledger_status | PASS | 台账五元组 / 0.10 s | `logs/ledger_status.log` |
| 13 | stdlib_doc | PASS | std 文档同源 / 0.35 s | `logs/stdlib_doc.log` |
| 14 | builtin_arity | PASS | 内建实参表 / 0.13 s | `logs/builtin_arity.log` |
| 15 | op_names | PASS | opcode 名字表 / 0.11 s | `logs/op_names.log` |
| 16 | status_doc | PASS | 06-status 机器区块 / 0.32 s | `logs/status_doc.log` |
| 17 | std_import | PASS | std 模块单独可导入 / 17.86 s | `logs/std_import.log` |
| 18 | std_elf_lib | PASS | 65 必过 / 13 已声明 / 13.64 s | `logs/std_elf_lib.log` |
| 19 | irdump | PASS | 8 / 0 / 0 / 0.49 s | `logs/irdump.log` |
| 20 | bench_gate | PASS | 12 / 0 / 0 / 11.24 s | `logs/bench_gate.log` |
| 21 | qlmc_tail | PASS | 尾递归/RET0/百万深递归 / 1.18 s | `logs/qlmc_tail.log` |
| 22 | autovec_dot | PASS | 14 / 0 / 1 / 2.14 s | `logs/autovec_dot.log` |
| 23 | autovec | PASS | 82 / 0 / 5 / 15.54 s | `logs/autovec.log` |
| 24 | ucore | PASS | 20 / 0 / 0 / 3.83 s | `logs/ucore.log` |

## 3. A64 / 三端图形 / 统一核心 12 级

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
  --workdir <workdir> --summary-out <summary.txt>
```

### 3.1 本分支并行实跑（已完成，可复核）

原始证据：`/tmp/v652gate/a64/run.out`（逐项 stdout）、
`/tmp/v652gate/a64/summary.txt`、逐项日志 `/tmp/v652gate/a64/logs/*.log`。
工作区 `/root/Quelmara/wt-v652gate`（branch `v652gate @ 1ea26ae7`），编译器
md5 `aad8e838`，Xvfb `:90`（脚本自起）。

**12 PASS / 0 FAIL / 0 SKIP，总耗时 230.17 s**；PASS 子项 625，SKIP 1
（gfx 的 Windows 专属项）+ a64_exec 内 86。

| # | 项 | 结果 | 计数 | 耗时 |
|---|---|---|---|---|
| 1 | a64_mem | PASS | 41/0 | 2.53 s |
| 2 | a64_arch | PASS | 22/0 | 1.64 s |
| 3 | a64_prologue | PASS | 5/0/0 | 0.25 s |
| 4 | gfx（三端图形） | PASS | 25/0/1 SKIP | 33.63 s |
| 5 | ucore_parity | PASS | 10/0 | 9.09 s |
| 6 | a64_str2int | PASS | 48/0/0 | 1.40 s |
| 7 | toml_serial | PASS | 64/0 | 2.18 s |
| 8 | a64_f64 | PASS | 44/0/0 | 1.49 s |
| 9 | a64_exec（含内部 sweep） | PASS | 295/0/86 SKIP | 103.09 s |
| 10 | a64_bss_align | PASS | 40/0 | 45.19 s |
| 11 | a64_net | PASS | 21/0/0 | 21.97 s |
| 12 | a64_epoll | PASS | 10/0/0 | 7.53 s |

### 3.2 lead 空载复跑（回填）

- 命令与日志：**（待回填：`/tmp/a64_v652.log`）**
- 结果：**（待回填：12/12 逐项 PASS/FAIL/SKIP 计数）**
- 与 §3.1 对照：**（待回填：一致 / 差异项）**

## 4. A64 执行级全量 sweep（476 夹具）

```bash
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4 \
  --workdir <workdir> --json-out <sweep.json>
```

### 4.1 本分支并行实跑（已完成，可复核）

原始证据：`/tmp/v652gate/sweep/run.out`、`/tmp/v652gate/sweep/sweep.json`。

| 档 | 计数 |
|---|---:|
| SAME | 295 |
| ENV_DIFF | 2 |
| A64_REJECT | 93 |
| SKIP_BOTH | 81 |
| SKIP_TIMEOUT | 5 |
| **合计** | **476** |

**硬判据 `DIFF / TIMEOUT / EXEC_ERR = 0` 成立，退出码 0（无分叉，112.5 s）。**
JSON 明细：`{"SAME":295,"SAME_TS":0,"DIFF":0,"ENV_DIFF":2,"NONDET":0,
"A64_REJECT":93,"ELF_REJECT":0,"SKIP_BOTH":81,"SKIP_TIMEOUT":5,"TIMEOUT":0,
"EXEC_ERR":0}`。A64_REJECT 为编译期已明确拒绝（缺运行库例程/opcode，
与 v5.65.1 同因），SKIP_BOTH 为两侧都编不出，均非红（口径见
`A64-EXEC-SWEEP.md`）。

### 4.2 lead 空载复跑（回填）

- 命令与日志：**（待回填：`/tmp/sweep_v652.log`）**
- 结果：**（待回填：SAME/DIFF/TIMEOUT/EXEC_ERR 计数与退出码）**

## 5. 本版核心形状专项：A64 自动向量化判据

本版唯一编译器功能改动是 A64 侧接 `OP_AVXM` / `OP_AVXDP` 发射器（x86 路径
一字未动），因此除 12 级外另跑两组专项判据（既有门禁不含 `auto_vec_a64_test`）：

```bash
python3 tests/auto_vec_a64_test.py --qlmc build/qlmc.exe --baseline build/qlmc.base.exe
python3 tests/auto_vec_ext_test.py --qlmc build/qlmc.exe --baseline build/qlmc.base.exe
```

原始日志：`/tmp/v652gate/autovec_a64.log`、`/tmp/v652gate/autovec_ext.log`。

| 判据 | 结果 | 关键断言 |
|---|---|---|
| `auto_vec_a64_test` | **63 PASS / 0 FAIL / 0 SKIP**（退出 0） | AVXM/AVXDP 的 A64 产物含对应 NEON 编码（`ldr q/str q`、点积展开）；x86 ELF/PE 与基线逐字节同；A64(qemu) 与 x86 stdout/rc 逐字节同；`--no-avxm --no-avxv` 回同基线 |
| `auto_vec_ext_test` | **26 PASS / 0 FAIL / 2 SKIP**（退出 0） | 2 SKIP 为 x86-only 夹具的 A64 格 + 缺 XMM 相（历史同口径） |

配套证据（分支侧，AUTOVEC8-A64-REPORT.md）：`a64_enc_diff --run` **180/180**
一致；A64 AVXM 连续拷贝 **1.62×**、AVXDP 点积 **2.86×**（qemu，min-of-5，
相对标量产物）。

## 6. perf_gate 76 项 vs 冻结基线（lead 空载窗口，待回填）

命令：

```bash
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe \
  --json-out /tmp/perf_v652/summary.json
```

冻结基线：`bench/perf_vs_c_baseline.json`（76 项，v5.64.1 发布编译器
`45ceb22b` 口径；与 v5.65.1 门禁同一参照系）。

| 项 | 值 |
|---|---|
| 起跑 loadavg | **（待回填）** |
| 退出码 / 判定 | **（待回填：PASS 0 / FAIL 1 / SKIP 3）** |
| OK / 改善 / 存疑 / 真实回归 / 未决 | **（待回填）** |
| 两趟漂移 中位 / p90 / 最大 | **（待回填）** |
| 体积回归 | **（待回填）** |
| 3 个存疑项复核（b42_matrix_transpose / b71_sum_squares / b86_matrix_diag） | **（待回填：回落 / 仍存疑 / 回归）** |

注：上轮 v5.65.1（编译器 675e3bc0）判定为 OK 68 / 改善 5 / 存疑 3 /
真实回归 0（噪声 p90 9.3%，`V651-RELEASE-GATE.md` §4）；本版 x86 代码零变化，
预期落在同一噪声带。

## 7. 覆盖矩阵

| 面 | 本版证据 | 状态 |
|---|---|---|
| 编译器功能（PE 差分全量） | gate_all #5 `qlmc_test` 887/0 + #4 bad 112 | PASS |
| 自举不动点 | gate_all #6 `q1==q2==aad8e838` | PASS |
| ELF 差分（stage-0 native vs qlmc） | gate_all #7 `elf_diff` 350/4/0 | PASS |
| 三端图形（win/elf/arm64） | gate_all #8 `gfx` 25/0/1 + §3 a64 #4 25/0/1 | PASS |
| A64 运行库/指令/执行级 | §3 12/12 + §4 sweep 476 无分叉 | PASS |
| 本版 A64 向量化形状 | §5 `auto_vec_a64_test` 63/0/0 + `auto_vec_ext_test` 26/0/2 | PASS |
| x86 产物零变化（相对 v5.65.1 编译器） | AUTOVEC8-A64-REPORT §3.2 76/76 ELF 逐字节同基线；源 `qlmc.qma` 同 `5661bf10`（`git diff` 0 行） | PASS |
| 测试工具链有界执行器 | gate_all #5/#7/#8 全走 `tests/sp_run.py` 实跑无挂死；`tests/sp_run_selfcheck.py` 17/17（SPRUN-GUARD-REPORT） | PASS |
| 台账/文档/静态一致性 | gate_all #1–4、#9–18 | PASS |
| 特性专项（autovec/tail/ucore/irdump/bench） | gate_all #19–24 | PASS |
| perf_gate（76 项 vs 冻结基线） | **（待回填）** | **待回填** |
| win 全量套件（v5.65.2） | 未跑，SKIP（§8.1） | SKIP（有兜底） |
| Windows 原生（真 Windows 机） | 无 | 未覆盖（wine 口径，历史同） |

## 8. 未覆盖与风险

### 8.1 win 全量套件记 SKIP

本版改动只有两处：A64 发射器（`_emit_ir_a64_avxm/_avxdp` + 闸门）与测试
工具链（`tests/sp_run.py` 及三个 runner 接入）。**x86/PE 代码零变化**
（§7 逐字节证明），而 PE 面已被 gate_all 的 qlmc_test（887/0，PE 差分全量）、
elf_diff、gfx_test 直接覆盖；win 全量套件单轮 60–80 min 且其价值在 runner
健壮性而非本版回归信号，故按 v5.65.1 同口径记 SKIP。历史计数参考：v5.65.0
树 336 PASS/1 FAIL/18 SKIP（唯一 FAIL 为 qlmc_test 2700 s 超时，非产品失败，
见 V565/WIN-SUITE 报告）。

### 8.2 其余

- `auto_vec_ext_test` 2 SKIP：x86-only 夹具的 A64 格 + 缺 XMM 相（历史同）。
- A64 sweep 的 93 A64_REJECT / 81 SKIP_BOTH 为既有平台边界，与 v5.65.1 同因。
- 真 Windows 机执行仍无（wine 口径）；历史版本同。

## 9. 复跑清单（一条命令一份证据）

```bash
# 0) 发布编译器
md5sum build/qlmc.exe   # aad8e838360f3cb92eff33f6ecffbe8c（1,963,008 B）

# 1) 24 项门禁（约 47 min；lead 实跑）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/gate_v652 --json-out /tmp/gate_v652/summary.json

# 2) A64 12 级（约 230 s）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe \
    --workdir /tmp/v652gate/a64 --summary-out /tmp/v652gate/a64/summary.txt

# 3) 476 夹具执行级 sweep（约 113 s）
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4 \
    --workdir /tmp/v652gate/sweep --json-out /tmp/v652gate/sweep/sweep.json

# 4) 本版 A64 形状专项（约 3 min）
python3 tests/auto_vec_a64_test.py --qlmc build/qlmc.exe --baseline build/qlmc.base.exe
python3 tests/auto_vec_ext_test.py --qlmc build/qlmc.exe --baseline build/qlmc.base.exe

# 5) perf_gate（约 17 min，空载）
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe \
    --json-out /tmp/perf_v652/summary.json
```

## 10. 回填清单（lead）

| # | 位置 | 来源 |
|---|---|---|
| 1 | §0 `perf_gate` 结论行、§6 全表、§7 覆盖矩阵 perf 行 | `/tmp/perf_v652/summary.json` |
| 2 | §3.2 A64 复跑 | `/tmp/a64_v652.log` |
| 3 | §4.2 sweep 复跑 | `/tmp/sweep_v652.log` |
| 4 | RELEASE.md §「门禁与证据」、CHANGELOG §四（`<!-- GATE_SECTION -->`） | 本报告 + 上述日志 |
