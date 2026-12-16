# ZEROBAR-MERGE-VERIFY —— 合入态（zerobar 后 master `75c59640`）独立复核

- 任务：task-104（`helper-goal-418dd742-48`）；目标锚：`goal-418dd742` 的
  「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/自举不动点与
  性能回归门禁」+「三端完整测试」。
- 分支：`f48verify`（基于 master `75c59640`）；worktree `/root/Quelmara/wt-f48verify`。
- 性质：**只读测量**。唯一交付物是本报告（写域 `docs/reports/ZEROBAR-MERGE-VERIFY.md`）；
  运行产物与原始日志落 `/tmp/f48/`（不入库）。
- 复核对象：`75c59640`（merge zerobar，**最近一笔改编译器的合入**）。最近一次
  全套门禁（task-102 / `wt-mergefinal`）钉在 `158e1987`，不含 zerobar；且主树
  `build/qlmc.exe` 仍是修前编译器。本条把「合入态 HEAD」重新钉一遍。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 合入完整性 | `75c59640` = `158e1987`（第一父）+ `4d0476b0`（zerobar tip，第二父）；`bootstrap/qlmc/qlmc.qma` 的 blob 与 zerobar 分支 tip 逐字节相同（`2216732e…`），无冲突处理残留 |
| 编译器重建 | 修前官方编译器 `f678bbb4` 编 HEAD 源码 → **`bd6663bc`**（1,784,320 B），与 zerobar 报告 §6.1.1 的 r2 完全一致；说明 master 合入源码 = zerobar 已验源码 |
| 自举不动点 | **q1 == q2 == `bd6663bc`**（独立复跑 + `gate_all` 的 bootstrap 项双重确认） |
| 三端复现判据 | `tests/cse_zero_barrier_test.py`：新编译器 **3 PASS / 0 FAIL / 0 SKIP**（ELF 原生 / PE+wine / arm64+qemu，期望 stdout 逐字节 `23 23 60 23 23 0`）；修前 `f678bbb4` 对照 **1 PASS / 2 FAIL**（仅 A64 恰好正确，与报告口径一致） |
| gate_all 24 项（8 main + 10 aux + 6 feat） | **24 PASS / 0 FAIL / 0 SKIP**（总 28m19.8s，gate rc=0） |
| 性能承接 | 76 项 `bench/speed/quelmara` 的 ELF 产物：`f678bbb4` vs `bd6663bc` **76/76 逐字节相同、0 变化** ⇒ zerobar 未 churn 任何基准机器码；`PERF-HEAD-AUDIT` 的性能结论可沿用（见 §5 的证据链） |
| A64 / 三端门禁 | `run_a64_gates.sh` **9 PASS / 0 FAIL / 0 SKIP**（417.10s）：a64_mem 41、arch 22、prologue 5、gfx 25+1SKIP、ucore 10、str2int 48、toml 64、f64 44、a64_exec SAME 243 / DIFF 0（425 夹具） |
| 其它门禁 | `check_frame_slots` PASS（1211 函数）；`check_status_doc --run-fast` PASS（fast 8 套件无真漂移，仅采集 commit 戳 WARN，见 §7） |
| 新增红项 | **0**（与 B66-MERGE-GATE / FINAL-MERGE-VERIFY 的已知红对照；本轮 0 FAIL / 0 SKIP） |
| ⚠️ 发现 | **主树 `/root/Quelmara/Quelmara/build/qlmc.exe` 仍是修前 `f678bbb4`**，未随 zerobar 合入重建 → 用默认 `build/qlmc.exe` 跑门禁/出包会静默测**旧编译器**。建议见 §9.1 |

## 1. 合入与源码同一性

```bash
cd /root/Quelmara/wt-f48verify
git show -s --format='%H%n%P%n%s' HEAD
git rev-parse HEAD:bootstrap/qlmc/qlmc.qma 4d0476b0:bootstrap/qlmc/qlmc.qma
git diff --stat 158e1987 HEAD
```

```text
75c59640de8cee7398e97a823b40fa9550cf6fd2
158e1987efaecffa22586f4d624fd0efea4d20be 4d0476b0a5a5c455d5b0b4cbd7879253cc813f67
merge zerobar: OP_ZERO 进分配器/LICM 跨调用屏障（聚合零初始化 CSE 静默错值修复）

HEAD:bootstrap/qlmc/qlmc.qma   = 2216732ee50444d7ddc46cd85f54b6d4c1ac6b71
4d0476b0:bootstrap/qlmc/qlmc.qma = 2216732ee50444d7ddc46cd85f54b6d4c1ac6b71
```

zerobar 相对 `158e1987` 带来的变化（8 文件 +830/−268；含修前/修后报告、夹具、
生成物重采集）：

```text
 docs/reports/CSE-ZERO-BARRIER-REPORT.md     | 237 ++++++++++++++++++++++
 bootstrap/qlmc/qlmc.qma        |  15 +-
 docs/06-status.md              |  24 +--
 docs/07-gaps.md                |  55 ++++++
 docs/BACKLOG.md                | 440 ++++++++++++++++++++--------------------
 docs/status-results.json       |  68 +++----
 tests/cse_zero_barrier.qma     |  88 +++++++++
 tests/cse_zero_barrier_test.py | 171 ++++++++++++++++++++
```

`bootstrap/qlmc/qlmc.qma`：md5 `3d1f00422a9ea4179f56420c488e2e52`、
sha256 `261eab3c7c0858194a021577d69de218638db1fe89bbb24ccad44e9c54cc83bd`，
与 `/root/Quelmara/wt-zerobar/bootstrap/qlmc/qlmc.qma` 逐字节相同。

## 2. 编译器重建与自举不动点

| 项 | 值 |
|---|---|
| 修前官方编译器（主树 `build/qlmc.exe`） | md5 `f678bbb47ccef017a59a39280a478529`；sha256 `bcf9471c25e0ef26981be9b35aae9bfd926f2080e0fb9967952149d853e46f9b`；1,784,320 B |
| 重建编译器（HEAD 源码，官方编译器编） | md5 `bd6663bcc84d9017fb1dd9ea58dc1541`；sha256 `911edb53053c8647d3bda1308c162faeaf1fbce377206414fba807e98f9a70d2`；1,784,320 B |
| 自举 q2（重建编译器再编同源） | md5 同为 `bd6663bc…`；`cmp q1 q2` → 相同 |
| `gate_all` bootstrap（q1 由本次编译器编出，q2 由 q1 编出） | md5 均 `bd6663bc…`，`q1 == q2（不动点成立）` |

```bash
# 在 worktree 内，用主树官方编译器（修前）编 HEAD 源码
WINEDEBUG=-all wine /tmp/f48/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/f48/q1.exe
WINEDEBUG=-all wine /tmp/f48/q1.exe      build bootstrap/qlmc/qlmc.qma --target win -o /tmp/f48/q2.exe
cmp /tmp/f48/q1.exe /tmp/f48/q2.exe && md5sum /tmp/f48/q1.exe
```

```text
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/f48/q1.exe  (1784320 字节, 子集 S12)  编译 5394253 us（进程内）  后端 3827904 us  -j4
FIXED-POINT q1==q2 OK
bd6663bcc84d9017fb1dd9ea58dc1541  /tmp/f48/q1.exe
bd6663bcc84d9017fb1dd9ea58dc1541  /tmp/f48/q2.exe
```

`gate_all` 的 bootstrap 项原始日志（`/tmp/f48/gate/logs/bootstrap.log`）：

```text
[cmp] md5(q1)=bd6663bcc84d9017fb1dd9ea58dc1541
[cmp] md5(q2)=bd6663bcc84d9017fb1dd9ea58dc1541
[cmp] q1 == q2（不动点成立）
```

> 说明：本次未重跑 10 分钟级的 **stage-0** 冷编链（s1），但两条链收敛点一致：
> (a) 官方 PE 编译器 `f678bbb4` 编 HEAD 源码 → `bd6663bc`；(b) zerobar 报告
> §6.1.1 的冷编链 stage-0 `r1` → `r2`（=`bd6663bc`）→ `r3` 且 r2==r3。
> 加上本条的 q1==q2，`bd6663bc` 是三方一致的收敛产物。

## 3. 三端回归判据（`tests/cse_zero_barrier_test.py`）

```bash
python3 tests/cse_zero_barrier_test.py --qlmc /tmp/f48/q1.exe       # 修后
python3 tests/cse_zero_barrier_test.py --qlmc /tmp/f48/qlmc_base.exe # 修前对照
```

| 编译器 | ELF 原生 | PE(wine) | arm64(qemu) | 汇总 |
|---|---|---|---|---|
| 修后 `bd6663bc` | PASS（`23\n23\n60\n23\n23\n0\n`，两次一致） | PASS（同左） | PASS（同左） | **3 PASS / 0 FAIL / 0 SKIP** |
| 修前 `f678bbb4` | FAIL（大整数 + 两次运行不一致） | FAIL（`16908008` 等栈垃圾） | PASS（A64 的 `RT_ZERO` 恰好不清临时池） | **1 PASS / 2 FAIL / 0 SKIP** |

修前实测截取：

```text
[FAIL] ELF：两次运行不一致 b'140723786239920\n...\n23\n0\n' vs b'140728751411424\n...\n23\n0\n'
[FAIL] PE(wine)：期望 b'23\n23\n60\n23\n23\n0\n'，实得 b'16908008\n16908008\n16908008\n16907992\n23\n0\n'
[PASS] arm64(qemu)：stdout 逐字节 = b'23\n23\n60\n23\n23\n0\n'
```

## 4. gate_all 24 项（合入态 HEAD）

```bash
cp /tmp/f48/q1.exe build/qlmc.exe
python3 tools/dev/gate_all.py --compiler /tmp/f48/q1.exe \
    --workdir /tmp/f48/gate --json-out /tmp/f48/gate.json
```

**汇总：24 PASS / 0 FAIL / 0 SKIP —— main 8/8、aux 10/10、feat 6/6，总耗时 28m19.8s，gate rc=0。**
原始日志：`/tmp/f48/gate/logs/*.log`；JSON：`/tmp/f48/gate.json`（`compiler_md5 = bd6663bc…`）。

| # | 项 | 层 | 结果 | 关键计数 | 耗时 |
|---|---|---|---|---|---:|
| 1 | docs | main | PASS | 785 个 Markdown 文件（本报告入库后 786，复跑 PASS） | 1.91s |
| 2 | cases | main | PASS（棘轮 104 ≤ 108） | 406 夹具；CASES 307（真差分 304 / qlmc-only 3）；缺失 0 | 1.83s |
| 3 | static_words | main | PASS | std 66 槽 / qlmc 19 个 SW 槽 | 0.87s |
| 4 | bad | main | PASS | 107 个负向用例，41 个两侧同文，0 个单侧分叉 | 19.37s |
| 5 | qlmc_test | main | PASS | **766 通过 / 0 失败 / 0 跳过** | 9m44.3s |
| 6 | bootstrap | main | PASS | q1 == q2 == `bd6663bc` | 12.27s |
| 7 | elf_diff | main | PASS | **303 通过 / 0 失败 / 4 SKIP**（307 用例） | 8m16.7s |
| 8 | gfx_test | main | PASS | **25 通过 / 0 失败 / 1 SKIP** | 2m32.9s |
| 9 | names | aux | PASS | 2567 个受控文件无旧名残留 | 4.48s |
| 10 | origin | aux | PASS | 176 个 .py 仅标准库 | 4.45s |
| 11 | ledger | aux | PASS | BACKLOG 与真实枚举一致 | 6.03s |
| 12 | ledger_status | aux | PASS | 310 条任务行五元组成立 | 0.10s |
| 13 | stdlib_doc | aux | PASS | 78 模块 / 831 公开函数 | 0.33s |
| 14 | builtin_arity | aux | PASS | 109 内建 / 表 86 / 豁免 23 | 0.11s |
| 15 | op_names | aux | PASS | 96 项 0..95 对上 | 0.11s |
| 16 | status_doc | aux | PASS（结构档） | 3 个 GENERATED 区块与 JSON 一致 | 0.31s |
| 17 | std_import | aux | PASS | 78 个 std 模块可单独 import | 17.89s |
| 18 | std_elf_lib | aux | PASS | 65 必过 / 13 已声明 / 0 未分类 | 5m56.2s† |
| 19 | irdump | feat | PASS | 清单/单函数/报错/标注 | 7.17s |
| 20 | bench_gate | feat | PASS | 基线/校验和/体积/A-B | 12.62s |
| 21 | qlmc_tail | feat | PASS | 尾递归/RET0 全组 | 1.81s |
| 22 | autovec_dot | feat | PASS | 点积（含 1 SKIP） | 2.22s |
| 23 | autovec | feat | PASS | v1/v2/v3 全组（含 5 SKIP） | 12.40s |
| 24 | ucore | feat | PASS | ELF/win 两侧 clone 计数 | 3.44s |

† `std_elf_lib` 单项在 76 个模块 × wine 编译时与队友的 `perf_vs_c.py` 全量跑分
并发，wine 竞争使其从常态 14–25s 拉长到 5m56s（**是负载变慢，不是失败**）；
单项判据本身 PASS（65/65 必过、13/13 已声明仍按预期失败、0 未分类）。

## 5. 性能承接：76 项基准产物 A/B（旧 vs 新编译器）

为什么做产物同一性而不是重跑计时：共享机同时段有队友在跑 76 项全量计时
（`/tmp/b9task/perf_R2`），并发计时不可比；而 **机器码逐字节相同 ⇒ 性能结论可沿用**。

```bash
# 两个编译器各自用仓库默认配置编全部 76 项（run.py 的实际编译参数：--target elf、
# --loop-align 16（逐基准覆盖 b49=8/b23=16/b22=0）、--no-bounds-check、--heap-mb 512、
# --hoist-per-head 1 --hoist-dcnt 5）
QLMC=/tmp/f48/qlmc_base.exe python3 bench/speed/run.py --langs quelmara --reps 1 --output-dir /tmp/f48/ab_old
QLMC=/tmp/f48/q1.exe        python3 bench/speed/run.py --langs quelmara --reps 1 --output-dir /tmp/f48/ab_new
# 再对 /tmp/f48/ab_{old,new}/qlm_* 逐项 sha256 比较
```

**结果：`old=76 new=76 both=76 same=76 changed=0`**（明细 `/tmp/f48/ab_compare.txt`）。

证据链（为什么 zerobar 不影响 `PERF-HEAD-AUDIT` 的 76 项结论）：
1. `PERF-HEAD-AUDIT` §8 已实测「76/76 基准产物与审计编译器（`0cadf0b8`）逐字节相同」；
2. A64 syscall 号分叉（`ffea6fcd`，产出 `f678bbb4`）是 target 门控的编译期改动，
   x86-64 产物不变（A64-SYSCALL-FIX-REPORT 的 x86 零影响证据）；
3. 本条实测 `f678bbb4 → bd6663bc` 的 76 项 ELF 产物 **0 变化**。
⇒ 合入态 HEAD 的基准机器码 = 审计时机器码，`PERF-HEAD-AUDIT` 的中位 1.079× / b9
回归 / b66fix 收口等结论对 `75c59640` 成立。

## 6. A64 / 三端图形 / 统一核心门禁（`run_a64_gates.sh` 9 级）

```bash
bash tools/dev/run_a64_gates.sh --qlmc /tmp/f48/q1.exe --workdir /tmp/f48/a64gate
```

**汇总：9 PASS / 0 FAIL / 0 SKIP（417.10s，rc=0）。**

| 级 | 项 | 结果 | 耗时 |
|---|---|---|---:|
| 1 | a64_mem | PASS 41 / 0 / 0 | 44.97s |
| 2 | a64_arch | PASS 22 / 0 | 3.96s |
| 3 | a64_prologue | PASS 5 / 0 / 0 | 0.47s |
| 4 | gfx（wine + Xvfb + qemu） | PASS 25 / 0 / 1 SKIP | 87.78s |
| 5 | ucore_parity | PASS 10 / 0 | 2.92s |
| 6 | a64_str2int | PASS 48 / 0 / 0 | 9.24s |
| 7 | toml_serial | PASS 64 / 0 | 99.16s |
| 8 | a64_f64 | PASS 44 / 0 / 0 | 30.55s |
| 9 | a64_exec（syscall 闸 + 执行级全量扫描） | PASS 243 / 0 / 82 SKIP | 137.70s |

`a64_exec` 的 `tools/dev/a64_exec_sweep.py` 明细（`/tmp/f48/a64gate/a64exec/sweep.json`）：

```text
SAME 243 / ENV_DIFF 2 / A64_REJECT 98 / SKIP_BOTH 81 / SKIP_TIMEOUT 1 = 425；DIFF = 0
ENV_DIFF: examples/hello.qma（cores()：qemu guest 核数与宿主不同）
           tests/selfhost/s50_syscall.qma（用户裸 syscall：编号与架构相关，已声明）
SKIP_TIMEOUT: tests/selfhost/s89_sleep_huge.qma（两侧都超时）
```

即：ELF 与 A64 两侧的**执行级** stdout/rc 差分在合入态 HEAD 为 **0 分叉**。

## 7. 其它门禁（不在 gate_all 清单里的补位）

| 项 | 命令 | 结果 |
|---|---|---|
| 帧槽 | `python3 tools/dev/check_frame_slots.py --qlmc /tmp/f48/q1.exe` | **PASS**（1211 个函数；`_emit_ir` 271 / `parse` 346 / `_lower_builtin` 69 / `lex` 74，均未超 416） |
| 06-status 真漂移 | `python3 tools/dev/check_status_doc.py --run-fast` | **rc=0 PASS**（8 个 fast 套件重跑无漂移：lexdiff 565、parsediff 440、stdlib doc 78/831、selfhost 行数等） |

`check_status_doc --run-fast` 的尾部输出（1m12s）：

```text
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）
WARN：结果采集于 commit 05aa5f6f，HEAD 是 75c59640 —— 数字可能过期；需要真校验请用 --check --run 或重新采集
PASS：check_status_doc（重跑 fast 档）—— 06-status 机器生成区块无漂移
```

> WARN 的口径：生成物是 zerobar 在 rebase 基点 `05aa5f6f` 上用
> `gen_status_doc.py --run --tier fast` 重采集的；合入后 HEAD 变为 `75c59640`
> 但 `bootstrap/qlmc/qlmc.qma` 的 blob 未再变（同一 blob），行数类数字仍成立。
> **heavy 套件（qlmc_test/elf_diff/gfx）的采集行沿用旧采集**（task-64 既有约定），
> 其真实性由本轮 §4 的实跑覆盖，而非生成区块。

## 8. 已知红对照

| 来源 | 已知红 | 本轮 75c59640 |
|---|---|---|
| B66-MERGE-GATE（`90fd904b` / `0cadf0b8`） | 唯一 FAIL = `elf_diff` 的 `s32_thread` 夹具竞态（已在 `158e1987` 去竞态） | **无**：elf_diff 303 / 0 / 4 PASS |
| GATE-BASELINE（v5.55 历史） | check_bad 5 + qlmc_test 9 + elf_diff 1 + gfx 3，全部已归因/已修 | **无**：对应 4 项全 PASS |
| 本轮新发现 | — | **新增红项 = 0**（24 项 0 FAIL / 0 SKIP；A64 9 级 0 FAIL） |

## 9. 未覆盖边界与建议

### 9.1 主树 `build/qlmc.exe` 与源码不同步（**需要 Lead 决策**）

- 事实：`/root/Quelmara/Quelmara/build/qlmc.exe` = `f678bbb4`（修前），mtime
  `2026-12-15 21:32`，早于 zerobar 修复提交（`4d0476b0`，22:33）与合并（22:35）。
  该二进制**不含** OP_ZERO 屏障修复（§3 已实测其 1 PASS / 2 FAIL）。
- 影响：任何**不显式传 `--compiler`** 的门禁/构建（`gate_all` 默认用
  `<worktree>/build/qlmc.exe`；`bench/speed/run.py` 用 `QLMC` 或 `build/qlmc.exe`）
  会静默测旧编译器；出包若直接取主树 `build/qlmc.exe` 则修复不在产物里。
- 本任务**没有**改主树 `build/qlmc.exe`（避免与在跑的 task-100/101/102/103 冲突）。
  建议重建（7 秒即可，产物确定）：

  ```bash
  cd /root/Quelmara/Quelmara
  WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/qlmc_rebuilt.exe
  # 期望 md5 = bd6663bcc84d9017fb1dd9ea58dc1541（= 本轮重建值；不同即源码漂移）
  cmp /tmp/qlmc_rebuilt.exe build/qlmc.exe || cp /tmp/qlmc_rebuilt.exe build/qlmc.exe
  ```

  若出于「冻结官方编译器做性能对照」的考虑要保留 `f678bbb4`，则**最终门禁必须
  显式 `--compiler <重建编译器>`**，不能吃默认值。

### 9.2 其它边界

1. 本轮门禁钉在 **`75c59640`**；task-100（b9 对齐）/ task-101（PRINT/SYSCALL 屏障）/
   task-103（块作用域）合入后，需按同口径**再复跑一次**（本条不能当最终绿）。
2. **性能计时未重跑**：由 §5 的产物同一性承接；实际计时结论仍以 `PERF-HEAD-AUDIT`
   为准（同时段有队友全量计时在跑，避免并发污染）。
3. **win 原生端全量套件（`tests/run_win_tests.py`）未在本轮重跑**：本条的 PE 覆盖 =
   qlmc_test（PE 差分）+ bad（PE）+ zero_barrier PE + gfx_test 的 win 项；win 全量
   套件口径沿用 task-92（WIN-WINE-EXEC-REPORT 332/0/20）与 task-102 的复跑。
4. A64 侧是 **qemu-aarch64**；win 侧是 **wine**；真机未测（既有边界，非本轮引入）。
5. `a64_exec` 的 2 条 `ENV_DIFF` + 1 条 `SKIP_TIMEOUT` 是环境/API 语义项（已列
   §6），不参与「DIFF=0」判据。
6. 06-status 的 heavy 采集行仍为旧采集（§7 WARN 的口径），未重采集。

## 10. 复跑命令

```bash
cd /root/Quelmara/wt-f48verify
# 0) 编译器（也可直接用 /tmp/f48/q1.exe，md5 bd6663bc）
WINEDEBUG=-all wine /tmp/f48/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/f48/q1.exe
WINEDEBUG=-all wine /tmp/f48/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/f48/q2.exe
cmp /tmp/f48/q1.exe /tmp/f48/q2.exe && md5sum /tmp/f48/q1.exe   # 期望 bd6663bc…

# 1) 三端 zerobar 判据
python3 tests/cse_zero_barrier_test.py --qlmc /tmp/f48/q1.exe

# 2) 全套门禁（24 项）
cp /tmp/f48/q1.exe build/qlmc.exe
python3 tools/dev/gate_all.py --compiler /tmp/f48/q1.exe \
    --workdir /tmp/f48/gate --json-out /tmp/f48/gate.json

# 3) A64 9 级 + 三端图形 + 执行级扫描
bash tools/dev/run_a64_gates.sh --qlmc /tmp/f48/q1.exe --workdir /tmp/f48/a64gate

# 4) 76 项产物 A/B（旧 vs 新）
QLMC=/tmp/f48/qlmc_base.exe python3 bench/speed/run.py --langs quelmara --reps 1 --output-dir /tmp/f48/ab_old
QLMC=/tmp/f48/q1.exe        python3 bench/speed/run.py --langs quelmara --reps 1 --output-dir /tmp/f48/ab_new

# 5) 补位门禁
python3 tools/dev/check_frame_slots.py --qlmc /tmp/f48/q1.exe
python3 tools/dev/check_status_doc.py --run-fast
```
