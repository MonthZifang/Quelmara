# V651-INTEGRATION-VERIFY —— v5.65.1 合并候选（b23nn + join-fix）集成树独立复核

> **目标锚**：`goal-ce423fa6`「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/
> 自举不动点与性能回归门禁」「系统修复历史遗留缺陷与坑」。
>
> **本报告定位**：v5.65.0 发布树 `add54fae` 之后，两个已完成但未合入的编译器分支
> —— `b23nn`（task-21：b23 多写归纳修复）与 `join-fix`（task-19：PE `thread_start`
> 退出期回收）—— 都基于 `f4d1ecfe`（relgate2/3 之前）。合入 master 前需要一次
> **独立集成验证**：两分支能否干净合并、合起来的自举编译器是否仍有不动点、两份改动
> 是否互相干扰、文档/计数是否漂移。本报告在独立 worktree 完成上述验证，**不改主树、
> 不 push、不合并 master**，结论供 lead 决定 v5.65.1 合入。
>
> **诚实边界**（`docs/11-agent-rules.md` R4）：所有数字来自实跑并留原始日志路径；
> `SKIP`/未跑不写成 `PASS`；本报告**没有**跑 76 项 `perf_gate`（需空载 15–20 分钟，
> 且本机同期有 helper-18 的 win 套件在跑），也**没有**跑 qlmc_test 全量（相关性由
> 子集差分 + autovec 两套专项覆盖），理由与替代判据见 §5。

- 集成 worktree：`/root/Quelmara/wt-v651prep`（分支 `v651prep`，从 `add54fae` 起）
- 基线编译器：发布树 `build/qlmc.exe` = md5 `61fc589b6daa2d7fdc1d8ac6d1f8a67a`
  （1,950,208 B，sha256 `4d07c258…`），拷为 `build/qlmc.base.exe`
- 集成编译器（自举不动点）：md5 `675e3bc0c3fc66100b66d62b8e3d8ab5`
  （1,957,888 B，sha256 `f983a7af…`），`q1 == q2 == q3`
- 平台/工具链：Linux 7.0.0-44-generic x86-64，24 逻辑核；`wine-10.0`；
  `qemu-aarch64 10.2.1`；`gcc 15.2.0`；GNU objdump 2.46；Python 3.14.4
- 时间：2026-12-18 03:40–03:58 UTC。测量期间 loadavg 2.7–4.0（helper-18 的
  win 套件与发布收尾并行），性能结论只用**同机交替 A/B 比值**。

## 0. 结论摘要

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 0.1 | 两分支合并 | **无冲突自动合并**（两次 `--no-ff` 均 clean） | §1 |
| 0.2 | 自举不动点 | **q1 == q2 == q3 = `675e3bc0…`**（1,957,888 B） | §2 |
| 0.3 | 新夹具三端 | pos `385 1656` / neg `48 7 27` / tstart_longrun 两行；PE/ELF/A64（thread 仅 x86_64）一致，且同 stage-0 | §3.1 |
| 0.4 | PE thread teardown | **2000 次全部 rc=0**（230.5 s）；长活线程 0.12 s 正常退出 | §3.2 |
| 0.5 | b23 性能 | 交替 A/B **−17.3%**（3 轮 min-of-11，轮比值 0.8272/0.8266/0.8275）；`cqo` 1→0 | §3.3 |
| 0.6 | 76 项基准产物 | **75/76 逐字节相同**，只有 `b23_lcs` 变（与 b23nn 报告完全对上） | §3.4 |
| 0.7 | CASES 相关子集 | 26 条：25 差分全过 + `cb_thread` 三元组按 qlmc-only 期望通过 | §3.5 |
| 0.8 | 不用 thread_start 的产物 | spawn/parfor 夹具 PE 产物**逐字节相同**；thread_start 用户的 PE 产物按设计变化 | §3.6 |
| 0.9 | autovec 两套专项 | `auto_vec_test` **82/0/5**；`auto_vec_dot_test` **14/0/1** | §3.7 |
| 0.10 | 轻门禁 | check_docs PASS（838 md）；check_cases RATCHET PASS（108<=108）；BACKLOG 重生成后 gen/status PASS | §3.8 |
| 0.11 | 需 lead 注意 | 合并后 **BACKLOG 必须重生成**（CASES 236→237）；两份报告内 "885/236" 等分支侧计数是历史快照 | §4 |

**一句话**：`b23nn` 与 `join-fix` 可无冲突合并为 `v651prep` 分支；集成树自举三连同一、
2000 次 teardown 压力全绿、b23 −17.3%、76 项仅 b23 产物变化、相关 CASES 子集与
autovec 两套专项全绿、轻门禁全绿。唯一需要合入后做的一步是把 BACKLOG 按生成器
重生成（本分支已做并提交），以及由 lead 在合入树跑全量 `perf_gate` / `gate_all` / 三端。

## 1. 集成方式与冲突

```bash
git worktree add /root/Quelmara/wt-v651prep -b v651prep add54fae
cd /root/Quelmara/wt-v651prep
git merge --no-ff --no-edit b23nn     # 976c4c56  clean（ort）
git merge --no-ff --no-edit join-fix  # 01a49ca9  clean（ort；qlmc.qma/README/qlmc_test.py 自动合并）
```

- 两次合并都**没有冲突**：`bootstrap/qlmc/qlmc.qma` 的两处改动相距很远
  （b23nn：`_avxm_pre`/`_nn_*`；join-fix：寄存器常量/PE 入口/运行库/`_bi_thread_start`/`main`），
  `docs/README.md` 两行自动合并，`tests/qlmc_test.py` 两段 CASES 自动合并。
- 合并后 `git diff add54fae..HEAD --stat` 覆盖两分支全部文件（11 个）：
  `bootstrap/qlmc/qlmc.qma` +311、`docs/07-gaps.md` +35、`docs/BACKLOG.md`（重生成）、
  `docs/README.md` +2、`docs/reports/NN-NESTED-IVAR-REPORT.md`、
  `docs/reports/TSTART-TEARDOWN-REPORT.md`、`tests/nn_nested_ivar_{pos,neg}.qma`、
  `tests/tstart_longrun.qma`、`tests/tstart_teardown_test.py`、`tests/qlmc_test.py` +15。
- **BACKLOG 漂移（集成才暴露）**：`git merge` 后 `python3 tools/dev/backlog_gen.py --check`
  **FAIL**（"与真实枚举不一致"）——join-fix 把 `tstart_longrun` 加进 CASES，
  `B-diff` 注册数 236→237，`std/core.qma` 调用方 43→44，`qlmc.qma` 行号位移；
  b23nn 单独重生成过的 BACKLOG 对集成树已经过时。按生成器 `--write` 重生成
  （不手改），重生成后 `backlog_gen.py --check` 与 `backlog_status.py` 均 PASS。见 §3.8。

## 2. 自举不动点

```bash
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/xdg
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.base.exe   # 61fc589b（发布编译器）
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q1.exe -j4
wine build/qlmc.q1.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q2.exe -j4
wine build/qlmc.q2.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q3.exe -j4
cmp build/qlmc.q1.exe build/qlmc.q2.exe && cmp build/qlmc.q2.exe build/qlmc.q3.exe
```

| 产物 | md5 | 大小 |
|---|---|---:|
| q1（61fc589b 编集成源码） | `675e3bc0c3fc66100b66d62b8e3d8ab5` | 1,957,888 |
| q2（q1 编自己） | `675e3bc0c3fc66100b66d62b8e3d8ab5` | 1,957,888 |
| q3（q2 编自己） | `675e3bc0c3fc66100b66d62b8e3d8ab5` | 1,957,888 |

`q1 == q2 == q3`：发布编译器 61fc589b 编集成树源码得到的编译器已自稳定，再无漂移。
（与两分支各自报告里的 md5 不同属预期：单分支 37acadce / 36e5b89d 是各自树；集成树
同时含两份改动，得到 675e3bc0。）

## 3. 语义与产物验证

### 3.1 新夹具三端（PE / ELF / A64 + stage-0）

脚本 `/tmp/v651prep/fixtures.py`；**stage-0 PE、stage-0 A64（nn 两夹具）、q2 PE、
q2 ELF、q2 A64** 各编一份后运行比对（原始日志 `/tmp/v651prep/fixtures.log`）：

| 夹具 | 各端 stdout（逐字节相同） | rc |
|---|---|---|
| `tests/nn_nested_ivar_pos.qma` | `385\n1656\n` | 0 |
| `tests/nn_nested_ivar_neg.qma` | `48\n7\n27\n` | 0 |
| `tests/tstart_longrun.qma` | `tstart-longrun started\ntstart-longrun bye\n` | 0 |

- `nn_nested_ivar_pos/neg`：stage-0 PE、stage-0 A64、q2 PE、q2 ELF、q2 A64 **五路**一致。
- `tstart_longrun`：PE（stage-0 与 q2）与 q2 ELF 一致；**A64 不适用** ——
  `thread_start` 仅支持 x86_64 后端，stage-0 与 qlmc 均编译期拒绝（"thread_start 目前
  仅支持 x86_64 后端"），属既有能力边界，不是本次改动引入（§5）。

### 3.2 PE thread teardown 压力（`tests/tstart_teardown_test.py`）

```bash
python3 tests/tstart_teardown_test.py --qlmc build/qlmc.exe --runs 2000
python3 tests/tstart_teardown_test.py --qlmc build/qlmc.exe --baseline-qlmc build/qlmc.base.exe --runs 300
```

| 项 | 结果 | 原始日志 |
|---|---|---|
| 缺陷形状 `tstart_exit` × 2000（q2） | **rc 分布 `{0: 2000}`**（230.5 s） | `/tmp/v651prep/tstart_2000.log` |
| 缺陷形状 `tstart_exit` × 300（q2 / 基线 61fc589b） | 都是 `{0: 300}`（34.6 s） | `/tmp/v651prep/tstart_300.log` |
| 长活线程 + main 返回（`tstart_longrun`） | rc=0，0.12 s 内退出，stdout 两行一致 | 同上 |

- 修后 2000 次全 rc=0，满足 task-19 验收（连续 2000 次）。
- 修前对照 300 次本次**没有**抽到非 0 rc（缺陷率 ~1%，300 次全 0 的概率约 5%）——
  不构成反证，只如实记录；缺陷复现证据在 `TSTART-TEARDOWN-REPORT.md` §2（修前
  2/300、600 次 3 次等）。

### 3.3 b23_lcs 交替 A/B（基线 61fc589b 产物 vs q2 产物）

同一组 bench flags（`--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1
--hoist-dcnt 5 --no-bounds-check`），3 轮 × 每轮各 11 次交替，取进程内 `T` 的 min
（脚本 `/tmp/v651prep/ab_b23.py`，原始 `/tmp/v651prep/ab_b23.txt`）：

| 轮 | 旧 min (ns) | 新 min (ns) | min 比 | 旧中位 | 新中位 |
|---|---:|---:|---:|---:|---:|
| 1 | 6,761,452 | 5,593,086 | 0.8272 | 7,015,599 | 5,744,426 |
| 2 | 6,693,645 | 5,533,299 | 0.8266 | 7,009,782 | 5,783,886 |
| 3 | 6,861,098 | 5,677,894 | 0.8275 | 7,142,444 | 5,860,502 |
| — | 轮最小 6,693,645 | 轮最小 5,533,299 | **0.8266（−17.3%）** | | |

- 校验和：两侧 stdout 前两行都是 `1498` / `T`（逐字节一致），rc=0。
- 反汇编（`objdump -D -b binary -m i386:x86-64 -M intel`）：`cqo` 计数 **旧 1 → 新 0**。
- 与 b23nn 报告（−18.2%）同向、量级一致（负载 2.7–4.0 下同机交替比）。

### 3.4 76 项基准产物逐字节对照

对 `bench/speed/quelmara/*.qma` 全部 76 项，用同一组逐基准 flags（Quelmara.toml
overrides：b49_floyd=8、b23_lcs=16、b22_knapsack=0，其余 16；脚本
`/tmp/v651prep/build76.py`，明细 `/tmp/v651prep/build76.json`）：

```text
total=76  same=75  diff=1  failed=0
DIFF b23_lcs: old (8390, b8de256d45a46c5551a5d5541027a593)
             new (8374, 3a28ee442c08c29ce352938885fea065)
```

- 与 b23nn 报告 §4.4 **完全一致**（同样 md5/大小）⇒ join-fix 没有改变任何 benchmark
  产物（76 项都不以 `thread_start` 为 PE 目标；ELF 后端不受 join-fix 影响），
  集成后仍只有 b23 一项变化。
- 没有做 76 项 `perf_gate`：见 §5。

### 3.5 CASES 相关子集差分（stage-0 PE vs q2 PE）

脚本 `/tmp/v651prep/cases_subset.py`（26 条相关 CASES：本次新增 3 条 + 线程族
`thread_elf/thread_arg/s32_thread/cb_thread` + `binrec_pos/neg` + 全部 `auto_vec*` 15 条 +
`vec_push_edge` + `robust_vec_bounds/robust_oom_vec_new`），原始日志
`/tmp/v651prep/cases_subset.log`：

```text
SUMMARY: 通过 25 条 / 待按三元组语义复核 1 条（cb_thread）/ 共 26 条
```

- 25 条为 stage-0 与 qlmc 的 stdout+rc 逐字节相同。
- 唯一 "FAIL" 是 `cb_thread`：它是 CASES 三元组（stage-0 结构性不可执行的 qlmc-only
  回调夹具），我的通用脚本误让 stage-0 侧运行 → 按已知能力边界 page fault；
  qlmc 侧 stdout `1\n0\n123\n1\n` 与三元组期望**逐字节相同**、rc=0 —
  单独复核 PASS（`/tmp/v651prep/cb_thread_check.log`）。
- 线程族四条（`thread_elf`、`thread_arg`、`s32_thread`、`tstart_longrun`）与
  `nn_nested_ivar_pos/neg`、`binrec_pos/neg` 在 q2 下全部与 stage-0 一致（含
  PE thread teardown 修复后的 s67：`handles=ok/filled=8/acc=84/second=4/done`）。

### 3.6 不用 `thread_start` 的产物逐字节不变（join-fix 的 gating 判据）

同一源码 base vs q2 各编 PE：

| 夹具 | 是否用 thread_start | 产物 |
|---|---|---|
| `tests/t55_sync.qma` | 否 | **SAME**（10c22df7） |
| `tests/t143_parshard.qma` | 否 | **SAME**（591cb701） |
| `tests/unified_core/spawn.qma` | 否 | **SAME**（56a01ce6） |
| `tests/selfhost/s88_parfor_twice.qma` | 否 | **SAME**（23,552 B） |
| `tests/selfhost/s97_nested_spawn.qma` | 是（4 处） | DIFF（7,168→7,680 B，按设计） |
| `tests/t197_qlmc_thread.qma` | 是 | DIFF（12,288→13,312 B，按设计） |
| `tests/selfhost/s67_thread_elf.qma` | 是 | DIFF（MD5 变，大小同，按设计） |
| `examples/echo_reactor.qma`（经 `std.net.reactor` 间接调用） | 是（模块内） | DIFF（MD5 变，按设计；证明模块内的 `thread_start` 也被 `_ast_uses_thread_start` 识别，bss 头/包装一致启用） |

### 3.7 autovec 两套专项（b23nn 改了 `_avxm_pre` 的 w=8 推进形态）

```bash
python3 tests/auto_vec_test.py --qlmc build/qlmc.exe      # 82 通过 / 0 失败 / 5 跳过，rc=0
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc.exe  # 14 通过 / 0 失败 / 1 跳过，rc=0
```

原始日志 `/tmp/v651prep/auto_vec.log`、`/tmp/v651prep/auto_vec_dot.log`；与 b23nn
报告数字一致（SKIP 是未给 `--baseline` 的 A64 产物 A/B 项）。

### 3.8 轻门禁

| 命令 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | **PASS**（838 个 Markdown；过期断言/索引/版本号同源全过） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**（108 <= 108） |
| `python3 tools/dev/backlog_gen.py --write` → `--check` | 重生成后 **PASS**（B-diff 237、CASES 236→237） |
| `python3 tools/dev/backlog_status.py` | **PASS**（314 条任务行，五元组/状态/commit 成立） |

## 4. 需 lead 注意 / 合入步骤

1. **`v651prep` 可直接合入**：`git merge --no-ff v651prep` 在 `add54fae` 之后应快进式
   干净合入；本分支已含 `BACKLOG.md` 重生成（这是集成后才需要的修复，单独合任一分支持
   都不会暴露）。
2. **两份分支报告里的计数是分支侧快照**：`NN-NESTED-IVAR-REPORT.md` 写 "CASES 234→236 /
   qlmc_test 885"，合入后真实值为 CASES 237（加 join-fix 的 `tstart_longrun`），
   全量 qlmc_test 断言数也会 +1。这是历史证据，不改写原报告；若 lead 要求数字
   单一来源同步，可在发布 CHANGELOG 用集成树实测值。
3. **本分支没跑全量 `perf_gate` / `gate_all` / 三端 12 级**：按项目惯例由 lead 在
   最终合入树跑；替代判据是 §3.4（75/76 产物逐字节同 + b23 单项 A/B）× §3.5–§3.7
   （子集差分 + autovec 专项 + 2000 次 teardown 压力）。合入后 b23 应作为**改善项**
   出现在 `perf_gate`（冻结基线仍按 v5.64.1 记账，不需重锚）。
4. **A64 的 `thread_start` 仍不支持**（既有能力边界，stage-0/qlmc 都编译期拒绝），
   因此 `tstart_longrun` 没有 A64 产物；join-fix 的代码路径只在 `tgt != 1` 时启用。
5. **有界等待 2000 ms**：`_gen_entry` 回收循环对"已返回"线程用
   `WaitForSingleObject(h, 2000)` 而非 `INFINITE`（TSTART 报告 §5.2 记录初版
   INFINITE 在 2000 次里 1 次卡死）；本分支 2000 次 0 超时。极端情况退化为
   "超时后按原语义杀线程"，不是语义契约。
6. **`_nn_step_nonneg` 的溢出口径**与既有 `ivar + 正 CONST` 判据一致（不做溢出闸）；
   当前只有 AVXM w=8 生成该形状，扩大使用时需重新论证（b23nn 报告 §7.3 已写明）。

## 5. 未做 / 未覆盖（诚实清单）

1. **76 项 `perf_gate` 全表**：需空载 15–20 分钟；测量期间本机有 helper-18 的
   win 套件（`/tmp/relgate/run_win.sh`）在跑，loadavg 2.7–4.0。未跑；替代判据为
   §3.4 的产物全等（75/76 逐字节同，b23 单项 A/B −17.3%）。**合入树由 lead 补跑。**
2. **`qlmc_test.py` 全量**：未跑（带 `--qlmc` 的全量在共享机负载下需较长时间，且
   与 helper-18 的 win 套件争 wine）。已跑 §3.5 的 26 条相关子集 + §3.7 两套 autovec
   专项 + §3.2 的 teardown 压力。**合入树由 lead 的 gate_all 补跑。**
3. **A64 12 级 / `elf_diff` / `gfx` / `a64_exec_sweep`**：未在本树重跑；集成树的
   A64 语义面只验证了 §3.1 三夹具（含 pos/neg 的 A64 产物）与 §3.4 中 76 项
   ELF 产物（A64 不在其中）。**合入树由 lead 补跑。**
4. **修前 300 次基线对照未复现非 0 rc**（概率 ~5%），不构成对缺陷的否证；缺陷
   修前复现数据见 TSTART 报告。
5. **未重冻 `bench/perf_vs_c_baseline.json`**：本分支不改基线；b23 改善应在下次
   重锚时体现（或保留为改善项）。

## 6. 复跑命令

```bash
export XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all
cd /root/Quelmara/wt-v651prep

# 1) 自举不动点
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.base.exe
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q1.exe -j4
wine build/qlmc.q1.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q2.exe -j4
wine build/qlmc.q2.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q3.exe -j4
cmp build/qlmc.q1.exe build/qlmc.q2.exe && cmp build/qlmc.q2.exe build/qlmc.q3.exe
cp build/qlmc.q2.exe build/qlmc.exe

# 2) 76 项产物 diff / b23 A/B
python3 /tmp/v651prep/build76.py
python3 /tmp/v651prep/ab_b23.py
objdump -D -b binary -m i386:x86-64 -M intel /tmp/v651prep/build76/new_b23_lcs.elf | grep -c cqo   # 0

# 3) 三端夹具 / teardown / 子集 / autovec
python3 /tmp/v651prep/fixtures.py
python3 tests/tstart_teardown_test.py --qlmc build/qlmc.exe --runs 2000
python3 /tmp/v651prep/cases_subset.py
python3 tests/auto_vec_test.py --qlmc build/qlmc.exe
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc.exe

# 4) 轻门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/backlog_gen.py --check
python3 tools/dev/backlog_status.py
```

## 附录 A：原始日志与产物

| 文件 | 内容 | sha256 |
|---|---|---|
| `/tmp/v651prep/build76.json` | 76 项产物 md5/大小对照 | `c8c6eafb…` |
| `/tmp/v651prep/ab_b23.txt` | b23 交替 A/B 3 轮 × 11 次 | `cd2a5b04…` |
| `/tmp/v651prep/fixtures.log` | 三端夹具 stdout/rc | `1fd6286d…` |
| `/tmp/v651prep/tstart_2000.log` | 2000 次 teardown 压力 | `d8e42e0f…` |
| `/tmp/v651prep/tstart_300.log` | 300 次 + 修前对照 | `2f42e68a…` |
| `/tmp/v651prep/cases_subset.log` | 26 条 CASES 子集差分 | `508cc1a1…` |
| `/tmp/v651prep/cb_thread_check.log` | cb_thread 三元组期望复核 | — |
| `/tmp/v651prep/auto_vec.log` | auto_vec 82/0/5 | `23b33c21…` |
| `/tmp/v651prep/auto_vec_dot.log` | auto_vec_dot 14/0/1 | `dde709bf…` |
| `/tmp/v651prep/backlog_check.log`、`backlog_status.log` | 重生成后的轻门禁 | — |
| `/tmp/v651prep/build76/{old,new}_*.elf` | 76 项产物（集成编译器 q2 与基线） | — |

分支：`v651prep`（worktree `/root/Quelmara/wt-v651prep`）；集成提交 `976c4c56`
（merge b23nn）、`01a49ca9`（merge join-fix）→ 本报告 + BACKLOG 重生成提交。
主树 / `VERSION` / `RELEASE.md` 未动；未 push；合入与版本号由 lead 决定。
