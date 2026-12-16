# PERF-V560-RECFIX-VERIFY —— recfix 合入后性能门禁复核（76 个基准产物同一性 + 关键项 A/B）

- 任务：task-86（`helper-goal-418dd742-33`）；目标锚 `goal-418dd742` 的“所有改动合入 master 并通过性能回归门禁”。
- 复核时间（UTC）：2026-12-15 18:26–18:31。
- 复核对象：master `07904de` 源码构建的编译器 `3d4f1fbacf745ba3d775f6f5e5e741c8`（`build/qlmc.exe`，18:01 构建；即 `recfix` 合入 `c95e2be` 后的产物）。测量期间 master 前进到 `32a10a2`（全部为发布文档/报告合入），`bootstrap/qlmc/qlmc.qma` 的 md5 `5900a527…` 未变、`build/qlmc.exe` 仍是 `3d4f1fba`，故结论同样适用于发布 HEAD `32a10a2`。
- 对照：
  - v5.60 合并态（**预 recfix**）编译器 `0b6faacb809d9477d9fb0dc1086be56f`（`/tmp/v560gate2/qlmc_4ff2549.exe`，HEAD `4ff2549`；task-75 的门禁就是用它测的）；
  - v5.59 发布编译器 `94e85119fc166f2665741d65f3761897`（`/tmp/qlmc_base.exe`）。
- 环境：Linux 7.0.0-44-generic x86_64，24 逻辑核（Intel Xeon D-1581），共享开发机；A/B 期间 loadavg 1m 3.34–4.43（另有队友任务并发）。C 侧 `gcc -O2`（无 `-march`）。
- 纪律：**只读测量**；不改编译器 / `std` / `tests` / `bench` / `VERSION`，不碰他人 worktree。写域仅本文件。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| recfix 是否带来新的产物差异 | **只有 `b58_rec_sum` 一项**：76 个基准里 75 个 ELF 产物在 `0b6faacb → 3d4f1fba` 间**逐字节相同**，唯一变化是 `b58_rec_sum`（6138 B → 6090 B，回到 v5.59 的 6090 B） |
| 产物未变的 75 项性能判定 | **沿用 task-75 的 76 项门禁结论**（同源码、同编译参数、同机器码 ⇒ 无新增回归；task-75 的 12 项确认提速与 9 项噪声判定继续成立） |
| `b58_rec_sum`（P0） | **已恢复**：绝对耗时 877.7 µs（v5.59）→ 880.0 µs（HEAD），**+0.3%**；且 HEAD 的默认产物与 `--no-rec-inline` 产物**逐字节相同**（尾递归循环改写保留） |
| `b66_integrate`（P2） | **仍红**：4837.0 µs → 5379.0 µs（**+11.2%**；同趟 Q/C 比值 0.871 → 0.982，+12.8%），与 task-75 的 +12.7% 一致；修复归 **task-83**（在跑），本报告只给修复前基线 |
| 关键锚复核 | `b81` −30.9%、`b77` −24.3%、`b3` −22.5%、`b72` −12.0%、`b44` −14.0%、`b18` −13.9%、`b28` −11.6%、`b23` −10.2%、`b37` −10.2%、`b65` −9.0%、`b7` −7.1%、`b42` −6.6%（绝对耗时，HEAD vs v5.59），与 task-75 的确认提速一致 |
| 新增回归 | **0**（`b66` 是已登记、已归 task-83 的既有回归，不是本次 recfix 引入） |

**一句话**：`recfix` 的代码改动只命中 `b58_rec_sum` 这一项，且把 task-75 判定的 P0 回归修回 v5.59 水平；其余 75 项机器码逐字节不变，性能门禁结论原样成立。v5.60 收口前唯一未清的性能红是 `b66_integrate`（task-83）。

## 1. 编译器冻结

```bash
md5sum /root/Quelmara/Quelmara/build/qlmc.exe
# 3d4f1fbacf745ba3d775f6f5e5e741c8  1777664 B   （HEAD 07904de / recfix 已合入）
cp /root/Quelmara/Quelmara/build/qlmc.exe /tmp/perfrf/qlmc_head.exe
cp /tmp/v560gate2/qlmc_4ff2549.exe /tmp/perfrf/qlmc_prev.exe
# 0b6faacb809d9477d9fb0dc1086be56f  1776640 B   （HEAD 4ff2549，预 recfix）
cp /tmp/qlmc_base.exe /tmp/perfrf/qlmc_base.exe
# 94e85119fc166f2665741d65f3761897  1747456 B   （v5.59 发布）
```

测量全部使用 `/tmp/perfrf` 下的**冻结副本**，避免测量中途主树重新构建换掉二进制。bench 源码与 `Quelmara.toml` 取独立 worktree `/root/Quelmara/wt-perfrf`（分支 `perfrf`，基于 `07904de`，测量期间无并发写）。

## 2. 方法与复跑命令

### 2.1 产物同一性论证（省掉 76 项重跑噪声）

思路：同一份源码 + 同一套编译参数 + 同一编译器源码 ⇒ 产物逐字节相同 ⇒ 运行期机器码相同 ⇒ 性能不可能有编译器层面的差异。于是把 `recfix` 的影响范围缩到“产物变了的项”，只对它们重新计时。

```bash
# 76 个基准 × 3 个编译器，参数与 bench/speed/run.py 的 build_all() 完全一致：
#   wine <qlmc> build <src> -o <out> --target elf --heap-mb 512 --loop-align <逐项覆盖/16>
#        --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check
cd /tmp/perfrf && python3 compile_products.py
# 228/228 编译成功；prev==head 逐字节相同 75/76；changed: ['b58_rec_sum']
```

参数口径的交叉验证：把本脚本产物与 task-75 那次 `bench/speed/run.py` 自己编出的产物对比（`/tmp/v560gate2/{mnew1,knew1}/build/qlm_*`），抽样 `b58_rec_sum`、`b66_integrate`、`b3_recursion`、`b23_lcs`、`b81_bit_reverse` 五项**逐字节相同**，证明参数复现无偏差。

### 2.2 关键项 4 趟 A/B

```bash
cd /root/Quelmara/wt-perfrf
LIST="b58_rec_sum b66_integrate b3_recursion b77_rec_fib b81_bit_reverse b23_lcs b28_matrix \
      b10_ackermann b18_insertion b37_swap b44_stack_sim b65_random_walk b72_sort_insert \
      b7_sort b42_matrix_transpose"
# new1 → old1 → old2 → new2 交替；每趟 reps=5 取最小；--require-complete（校验和必须与 C 一致）
QLMC=/tmp/perfrf/qlmc_head.exe python3 bench/speed/run.py --langs quelmara c --reps 5 \
      --require-complete --only $LIST --json /tmp/perfrf/new1.json --output-dir /tmp/perfrf/new1/build
# old 侧换 QLMC=/tmp/perfrf/qlmc_base.exe，重复两趟；最后再跑一趟 new
# 驱动脚本：/tmp/perfrf/run_focus.sh
```

- 4 趟全部 rc=0（`/tmp/perfrf/ab_status.txt`），15 项 × 4 趟校验和全部与 C 侧一致（`cross_language_pass`）。
- 判定量：同趟 Q/C 比值（消除机器漂移）+ 绝对 Q 耗时（同一台机、同一趟）。`b58` 的 C 侧存在双峰（C 轮次 1.24 ms 与 2.15 ms 两簇，见 §4），比值不可靠，故 `b58` 用**绝对 Q 耗时**判定。

## 3. 76 项产物同一性结果（核心证据）

| 比较 | 逐字节相同 | 说明 |
|---|---:|---|
| `prev 0b6faacb` vs `head 3d4f1fba` | **75 / 76** | 唯一变化：`b58_rec_sum`（6138 B → 6090 B）。即 recfix 的 guard 只命中尾部自递归形状，没有波及其它基准 |
| `base 94e85119` vs `head 3d4f1fba` | 23 / 76 | 其余 53 项是 v5.60 已合入的多笔 codegen 改动命中（leav2 / storesel(storesel2) / recinline / coalesce / storedirect / addrfold），与 task-75 的命中集合同源；不代表回归 |

`b58_rec_sum` 的变化细节（recfix 的直接效果）：

```text
base v5.59      6090 B   sha256 d8cfb4d1…     尾递归已改写成循环（v5.59 口径）
prev 4ff2549    6138 B   sha256 7ca8fe6a…     循环改写被 recinline 破坏（task-75 判 P0）
head 07904de    6090 B   sha256 02154c71…     与 base 同尺寸；默认 == --no-rec-inline（sha256 1e441cb9…）
```

`head` 的 `b58` 默认产物与 `--no-rec-inline` 产物**逐字节相同**（`1e441cb9322c6d5db4b73831610058c6`，6090 B）——这是“tail-self 形状让位给循环变换、不再内联”的直接产物证据；`b3/b77` 则相反（默认产物仍与非内联版不同，内联收益保留，见 task-76/task-80 报告）。

## 4. 关键项 A/B 结果（4 趟交替，reps=5，min-of-5）

同趟 Q/C 与绝对 Q 耗时（`Q_old` / `Q_new` 各取两趟最小值；负值 = HEAD 更快）：

| 基准 | Q_old µs | Q_new µs | ΔQ | Q/C old | Q/C new | Δ比值 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---|
| `b58_rec_sum` | 877.7 | 880.0 | **+0.3%** | 0.708 | 0.409\* | −42.3%\* | ✅ P0 已修复（恢复 v5.59） |
| `b66_integrate` | 4837.0 | 5379.0 | **+11.2%** | 0.871 | 0.982 | +12.8% | ❌ 既有回归，task-83 |
| `b81_bit_reverse` | 42868.3 | 29600.6 | −30.9% | 1.572 | 1.105 | −29.7% | ✅ coalesce 收益保持 |
| `b77_rec_fib` | 695.2 | 526.3 | −24.3% | 2.872 | 2.270 | −20.9% | ✅ recinline 收益保持 |
| `b3_recursion` | 7859.9 | 6092.4 | −22.5% | 3.050 | 2.255 | −26.0% | ✅ recinline 收益保持 |
| `b72_sort_insert` | 24922.1 | 21925.0 | −12.0% | 1.468 | 1.242 | −15.4% | ✅ |
| `b44_stack_sim` | 8105.7 | 6967.8 | −14.0% | 1.319 | 1.156 | −12.4% | ✅ |
| `b18_insertion` | 1633621.6 | 1406412.6 | −13.9% | 1.431 | 1.235 | −13.7% | ✅ |
| `b28_matrix` | 37521.2 | 33180.0 | −11.6% | 1.434 | 1.235 | −13.9% | ✅ addrfold/lea 收益保持 |
| `b23_lcs` | 7798.9 | 7007.2 | −10.2% | 2.243 | 1.978 | −11.8% | ✅ storesel 收益保持 |
| `b37_swap` | 3127.9 | 2808.8 | −10.2% | 0.375 | 0.340 | −9.2% | ✅ |
| `b65_random_walk` | 6915.3 | 6295.5 | −9.0% | 1.545 | 1.356 | −12.2% | ✅ |
| `b7_sort` | 21593.0 | 20052.6 | −7.1% | 1.057 | 0.987 | −6.7% | ✅ |
| `b42_matrix_transpose` | 1906.1 | 1780.7 | −6.6% | 1.114 | 1.064 | −4.4% | ✅（与 task-75 复测口径一致） |
| `b10_ackermann` | 1.2 | 1.0 | −14.3% | 1.071 | 1.097 | +2.4% | 微秒级项，噪声内（两侧均 ~1 µs） |

\* `b58` 的 C 侧双峰导致 Q/C 比值失真：C 轮次在不同趟落在 1.24 ms 与 2.15 ms 两簇（同一编译产物、同一台机）；而 Q 侧四趟 min-of-5 稳定在 877.7–898.6 µs。以绝对 Q 判定：**HEAD 与 v5.59 相等（+0.3%）**，且相对预 recfix 的 5.58 ms（task-75）恢复约 6.3×。

`b66` 的 C 侧正常（5.31–5.65 ms，四趟一致），Q 侧 4837→5379 µs 的 +11.2% 是真实回归；与 task-75 的 +12.7% 比值结论、产物 6229→6226 B（leav2 命中）一致。

## 5. 对 task-75 全量性能门禁的更新结论

task-75 的 76 项门禁是在预 recfix 编译器上做的，判定两条回归（`b58` P0、`b66` P2）。本复核后：

1. **`b58` 已修复**：recfix 合入后产物回到 v5.59 形态（6090 B、默认==非内联），绝对耗时不劣于 v5.59（+0.3%，噪声内）；预 recfix 的 ≈+6× 消失。
2. **其余 75 项无新增差异**：这 75 项的 ELF 产物与预 recfix 编译器逐字节相同，机器码未变；task-75 对这 75 项的判定（12 项确认提速、9 项判噪声、其余持平）原样成立。说明：发布 `CHANGELOG` 的“16 项提速”= task-75 的 12 项确认提速 + 4 项漂移存疑项（`b42` 复测定为提速，`b55`/`b59`/`b86` 本轮未重测，仍按存疑口径），与本报告不矛盾。
3. **`b66_integrate` 仍是唯一未清的性能红**（+11.2% / +12.8%），归属 task-83；它的产物在 `prev`/`head` 间未变（6226 B），说明与 recfix 无关。
4. task-83 的修复若按验收要求只对 `b66` 形状生效（非匹配产物逐字节不变），则合入后只需重测 `b66` 一项即可更新本门禁；其余 75 项产物同一性论证继续成立（届时需复核该修复对 76 项产物的不变式）。

## 6. 边界与未覆盖

- **产物同一性 ≠ 运行时行为的充分证明**：本报告只用它论证“机器码相同 ⇒ 编译器性能无差异”。正确性/行为由 `qlmc_test`、`elf_diff`、A64 套件与 task-81/task-82 的门禁复核覆盖，不在本报告范围。
- 计时是进程内 `now_ns` min-of-5；共享机负载 3.34–4.43，另有 5 个队友任务并发。微秒级项（`b10`）只作参考；其余项四趟方向一致。
- 只测 x86-64 ELF 后端（`bench/speed/run.py` 的 Linux 口径）；win PE / arm64 的产物不变性由各合并分支报告与 task-76/task-81 的 A/B 覆盖。
- `b58` 的 C 基线双峰是 C 程序自身的计时/缓存行为（同一 C 产物、同一轮次内不同 reps），不是编译器问题；报告据实给出两簇数值，不掩饰。
- task-75 的 `docs/reports/PERF-V560-GATE.md` 已合入 master（`870f656`），`docs/versions/v5.60/CHANGELOG.md`（`6af19fd` 发布）已把 `b66` 记为“已确认、task-83 跟踪、尚未修复”。本报告给出的是**合入 recfix 之后的增量复核**：它把发布记录里“b58 恢复 / 无新增回归”的结论从单点实测升级为“75 项产物同一性 + 关键锚 A/B”的完整证据。三份文档合并阅读即为 v5.60 的完整性能门禁记录。

### 6.1 附：全量 `gate_all` 唯一 FAIL 的独立复核（`std_elf_lib`）

发布记录（CHANGELOG §三）与 `FINAL-GATE` 把 `gate_all` 的 `std_elf_lib` 记为“并发负载下 `std/serialize` >60s 超时、单跑通过”。本任务在同一 HEAD 上独立复跑一次：

```bash
cd /root/Quelmara/Quelmara && WINEDEBUG=-all python3 tools/dev/check_std_elf_lib.py --strict --max-gap 13
# PASS：必过 65/65；已声明缺口 13 <= 上限 13（棘轮：没有新增缺口）   real 0m14.25s
```

结论：该 FAIL 是**负载引起的超时**，不是代码回归（单跑 65/65、14.25s，远低于 60s 阈值）。与发布记录的“环境 FAIL”一致，此处补上独立实测。

## 7. 附录：76 项逐项产物尺寸（base / prev / head）

> `✅` = prev 与 head 的 ELF 产物 sha256 逐字节相同；唯一 `❌ changed` 为 `b58_rec_sum`。
> 尺寸相同不等于字节相同（v5.60 有 53 项“同尺寸不同字节”的命中），本表的 ✅ 列才是判定依据（逐字节比较）。

| 基准 | base 94e85119 | prev 0b6faacb | head 3d4f1fba | prev==head |
|---|---:|---:|---:|---|
| `b10_ackermann` | 6158 | 6430 | 6430 | ✅ |
| `b11_nqueens` | 6882 | 6882 | 6882 | ✅ |
| `b12_gcd` | 6190 | 6190 | 6190 | ✅ |
| `b13_collatz` | 6189 | 6173 | 6173 | ✅ |
| `b14_fibiter` | 6089 | 6089 | 6089 | ✅ |
| `b15_loopsum` | 6041 | 6041 | 6041 | ✅ |
| `b16_leibniz` | 6481 | 6478 | 6478 | ✅ |
| `b17_bubble` | 6858 | 6849 | 6849 | ✅ |
| `b18_insertion` | 6682 | 6668 | 6668 | ✅ |
| `b1_int` | 6026 | 6026 | 6026 | ✅ |
| `b22_knapsack` | 8031 | 8028 | 8028 | ✅ |
| `b23_lcs` | 7414 | 7292 | 7292 | ✅ |
| `b26_maxsub` | 6123 | 6123 | 6123 | ✅ |
| `b27_sieve` | 6692 | 6667 | 6667 | ✅ |
| `b28_matrix` | 8335 | 8318 | 8318 | ✅ |
| `b2_float` | 6357 | 6357 | 6357 | ✅ |
| `b31_memcpy` | 6098 | 6095 | 6095 | ✅ |
| `b32_io_write` | 6190 | 6188 | 6188 | ✅ |
| `b33_startup` | 6153 | 6153 | 6153 | ✅ |
| `b34_bitops` | 6037 | 6037 | 6037 | ✅ |
| `b35_branch` | 6111 | 6111 | 6111 | ✅ |
| `b36_call` | 6070 | 6070 | 6070 | ✅ |
| `b37_swap` | 6731 | 6725 | 6725 | ✅ |
| `b38_prime` | 6260 | 6260 | 6260 | ✅ |
| `b39_hash_open` | 7158 | 7151 | 7151 | ✅ |
| `b3_recursion` | 6085 | 6213 | 6213 | ✅ |
| `b40_binary_search` | 6702 | 6701 | 6701 | ✅ |
| `b42_matrix_transpose` | 6524 | 6518 | 6518 | ✅ |
| `b43_gcd_lcm` | 6186 | 6186 | 6186 | ✅ |
| `b44_stack_sim` | 6291 | 6286 | 6286 | ✅ |
| `b45_accumulate` | 6110 | 6110 | 6110 | ✅ |
| `b46_strcat` | 6681 | 6681 | 6681 | ✅ |
| `b47_bitcount` | 6125 | 6125 | 6125 | ✅ |
| `b48_sum_matrix` | 6743 | 6740 | 6740 | ✅ |
| `b49_floyd` | 7433 | 7422 | 7422 | ✅ |
| `b4_array` | 6799 | 6799 | 6799 | ✅ |
| `b50_permute` | 7065 | 7040 | 7040 | ✅ |
| `b52_io_scan` | 6738 | 6738 | 6738 | ✅ |
| `b53_thread_sim` | 6312 | 6312 | 6312 | ✅ |
| `b54_merge_sort` | 7702 | 7658 | 7658 | ✅ |
| `b55_hash_chain` | 6544 | 6541 | 6541 | ✅ |
| `b56_sieve_opt` | 6738 | 6719 | 6719 | ✅ |
| `b57_pow_mod` | 6404 | 6404 | 6404 | ✅ |
| `b58_rec_sum` | 6090 | 6138 | 6090 | ❌ changed |
| `b59_mat_vec` | 6790 | 6787 | 6787 | ✅ |
| `b5_string` | 6960 | 6960 | 6960 | ✅ |
| `b60_murmur` | 6272 | 6272 | 6272 | ✅ |
| `b61_cache_scan` | 6778 | 6775 | 6775 | ✅ |
| `b62_pred_branch` | 6039 | 6039 | 6039 | ✅ |
| `b65_random_walk` | 6136 | 6138 | 6138 | ✅ |
| `b66_integrate` | 6229 | 6226 | 6226 | ✅ |
| `b67_bubble_opt` | 6737 | 6731 | 6731 | ✅ |
| `b68_bit_matrix` | 7115 | 7106 | 7106 | ✅ |
| `b69_hash_fib` | 6922 | 6919 | 6919 | ✅ |
| `b6_hash` | 6381 | 6376 | 6376 | ✅ |
| `b70_lin_search` | 6638 | 6638 | 6638 | ✅ |
| `b71_sum_squares` | 6064 | 6064 | 6064 | ✅ |
| `b72_sort_insert` | 6528 | 6519 | 6519 | ✅ |
| `b73_graph_bfs` | 9027 | 9021 | 9021 | ✅ |
| `b74_accum_poly` | 6182 | 6182 | 6182 | ✅ |
| `b75_fib_matrix` | 6873 | 6873 | 6873 | ✅ |
| `b76_io_line` | 6287 | 6287 | 6287 | ✅ |
| `b77_rec_fib` | 6085 | 6213 | 6213 | ✅ |
| `b78_sum_digits` | 6211 | 6211 | 6211 | ✅ |
| `b79_binary_tree` | 6499 | 6493 | 6493 | ✅ |
| `b7_sort` | 7029 | 7013 | 7013 | ✅ |
| `b81_bit_reverse` | 6176 | 6153 | 6153 | ✅ |
| `b82_array_fill` | 6190 | 6188 | 6188 | ✅ |
| `b83_lcg_random` | 6063 | 6063 | 6063 | ✅ |
| `b84_pair_swap` | 6485 | 6472 | 6472 | ✅ |
| `b85_count_ones` | 6125 | 6125 | 6125 | ✅ |
| `b86_matrix_diag` | 6558 | 6558 | 6558 | ✅ |
| `b87_memcopy_big` | 6195 | 6189 | 6189 | ✅ |
| `b8_threads1` | 6234 | 6234 | 6234 | ✅ |
| `b8_threads4` | 6788 | 6740 | 6740 | ✅ |
| `b9_json` | 14131 | 14036 | 14036 | ✅ |
