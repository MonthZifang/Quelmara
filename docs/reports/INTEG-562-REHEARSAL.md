# INTEG-562-REHEARSAL —— v5.62 集成预演（recinline2 + a64net）

- 任务：task-125（helper-goal-418dd742-70）；目标锚 `goal-418dd742`
  「所有改动合入 master」「性能向 C 持平」「通过门禁」。
- 性质：**独立 worktree 的集成预演**（`/root/Quelmara/wt-int562a`，分支 `int562a`），
  不改主树、不改远端、不改 VERSION。交付分支供 Lead 选用或对照。
- 基线：master `2920de66`（2026-12-16T05:59:09Z，push5611 已合）。
- **预演完成后 Lead 已实际完成合并**（见 §7.2）：recinline2 `0f651a78`（06:28Z）→
  a64net `ff19bab6`（06:29Z）→ autovec4 `204929bb`（06:30Z），avxcopy 已在
  `3236846b`（06:22Z）；合并态编译器 `6d95aa63`（1,812,480 B，`212bd3b9` 重建/重采集）。
  因此本预演是**独立复核证据 + 冲突面/棘轮风险的前置实测**，不是替代 Lead 的合并。

## 0. 结论（先看这里）

| 项 | 结果 | 证据 |
|---|---|---|
| 合入次序 | `recinline2`（a4ea1d50）→ `a64net`（6a7e218d），均 `--no-ff` | §1 |
| 冲突面 | **仅生成物**：`docs/BACKLOG.md`（两次）、`docs/06-status.md` + `docs/status-results.json`（第一次）；`bootstrap/qlmc/qlmc.qma` 与 `tests/qlmc_test.py` 自动合并 | §1.2 |
| 冲突解法 | 全部用生成器重生成（`backlog_gen.py --write`、`gen_status_doc.py --run --tier fast`），手改 0 行 | §1.2 |
| 自举不动点 | q1（de7f3631 编合并后 qlmc.qma）= q2（q1 编自己）= md5 `518caaa9…` / sha256 `46a75dac…` / 1,786,368 B | §2 |
| 快速门禁 | check_docs / check_cases --strict --max-gap 108 / check_bad / check_frame_slots / check_static_words / backlog_gen --check / check_op_names / gen_status_doc --check --run --tier fast 全 rc=0 | §3 |
| a64net 判据 | `tests/a64_net_test.py --qlmc q1`：21 通过 / 0 失败 / 0 跳过；`a64_syscall_gate_test.py`：13 通过 / 0 失败；`run_a64_gates.sh --list` 11 级 | §4 |
| qlmc_test | **783 通过 / 0 失败**（`--qlmc q1`，见 §4.2） | §4.2 |
| 性能 | instructions：b3 **−16.2%**、b77 **−16.2%**（确定性）；b10/b58 产物逐字节相同；墙钟 min-of-11×2：b3 −10.5%、b77 −8.4%（共享机噪声） | §5 |
| 安全阀 | `--no-rec-inline` 下 b3/b77/b10 的 ELF+PE 产物与基线逐字节相同 | §5.3 |
| **棘轮风险** | 合并后 `check_cases` 缺口 **105 → 108**（正好顶到 baseline 108，零余量）；a64net 的 3 个夹具只在 `a64_net_test.py` 里引用。已验证补救：把 `a64_net_udp` + `a64_net_gate` 登记进 CASES → 106（≤108），留出 2 格余量 | §6 |
| 后续分支冲突面 | HEAD + autovec4：仅 `docs/BACKLOG.md` 冲突；HEAD + avxcopy：干净；a64epoll/memvec 分支 tip 当时未推进，未评估 | §7 |
| Lead 实际合并态（复核） | recinline2→a64net→autovec4 已在 master（`0f651a78`/`ff19bab6`/`204929bb`），编译器 `6d95aa63`；master 上 `check_cases` 实测 **108 <= 108 PASS**、a64_net 仍未登记（零余量，与 §6 一致） | §7.2 |

## 1. 合并过程

### 1.1 指令

```bash
cd /root/Quelmara/Quelmara
git worktree add -b int562a /root/Quelmara/wt-int562a 2920de66
cd /root/Quelmara/wt-int562a
git merge --no-ff recinline2 -m "merge recinline2: 二层自递归内联（b3/b77）；生成物按生成器重生成解决冲突"
# 冲突：docs/06-status.md docs/BACKLOG.md docs/status-results.json
git checkout --ours docs/06-status.md docs/BACKLOG.md docs/status-results.json
python3 tools/dev/backlog_gen.py --write
python3 tools/dev/gen_status_doc.py --run --tier fast
git add -A && git commit   # -> 4a4d3961（2026-12-16T06:05:37Z）

git merge --no-ff a64net -m "merge a64net: A64 阻塞 socket 族 + _a64_str_off 未对齐 store 修复；BACKLOG 重生成"
# 冲突：docs/BACKLOG.md
git checkout --ours docs/BACKLOG.md && python3 tools/dev/backlog_gen.py --write
git add -A && git commit   # -> 8fb243de（2026-12-16T06:06:22Z）
python3 tools/dev/gen_status_doc.py --run --tier fast   # 合并 qlmc.qma 行数又变，刷新生成区块
git add -A && git commit   # -> f94590c5（2026-12-16T06:07:22Z）
```

- 基线：`2920de66`（`merge push5611`，2026-12-16T05:59:09Z）。
- 合并 1：`4a4d3961` = recinline2（`a4ea1d50`，8 个提交）。
- 合并 2：`8fb243de` = a64net（`6a7e218d`，8 个提交）。
- 生成物刷新：`f94590c5`。

### 1.2 冲突与解法（全部是生成物）

| 合并 | 冲突文件 | 解法 | 手改行数 |
|---|---|---|---|
| recinline2 | `docs/BACKLOG.md`、`docs/06-status.md`、`docs/status-results.json` | `--ours` 后 `backlog_gen.py --write` + `gen_status_doc.py --run --tier fast` | 0 |
| a64net | `docs/BACKLOG.md` | `--ours` 后 `backlog_gen.py --write`；随后再跑一次 status 生成器 | 0 |

- `bootstrap/qlmc/qlmc.qma`：两次合并都是 **Auto-merging** 成功（recinline2 的 inliner 区
  与 a64net 的 `_a64_sysno`/`_a64_str_off`/socket 区不重叠）。
- `tests/qlmc_test.py`：recinline2 的 CASES 追加自动合并成功。
- 未触碰 `VERSION`；分支 tip 的 `VERSION` 仍为 5.61.2。

## 2. 自举不动点（快编，非 stage-0 冷编）

```bash
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # 基线编译器 de7f3631
WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/int/q1.exe
WINEDEBUG=-all wine build/int/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/int/q2.exe
md5sum build/int/q1.exe build/int/q2.exe; cmp build/int/q1.exe build/int/q2.exe
```

| 产物 | md5 | sha256 | 字节 |
|---|---|---|---|
| 基线编译器（master 2920de66 的 `build/qlmc.exe`） | `de7f36313bebf96cf0210f5ad7cd3297` | `7369d2ac…156a8d69` | 1,785,856 |
| q1（基线编合并后源码） | `518caaa99ef8689ef1204091a7dd4eee` | `46a75dac4cdf1ed842e657c6e31d57582cd1a57f45a360fe1d272524081b2e10` | 1,786,368 |
| q2（q1 编自己） | 同 q1 | 同 q1 | 1,786,368 |

**q1 == q2 逐字节相同**（`cmp` rc=0）。产物比基线大 512 B（recinline2 的二层展开 + a64net 的
socket 运行库）。

## 3. 快速门禁（int562a = f94590c5）

`compiler`：`build/int/q1.exe`（518caaa9）；日志在 `/tmp/int562_*.log`。

| 门禁 | 结果 | 原始计数 |
|---|---|---|
| `check_docs.py` | PASS rc=0 | 804 个 Markdown |
| `check_cases.py --strict --max-gap 108` | PASS rc=0 | **108 <= 108**（无新增；基线曾为 105，见 §6） |
| `check_bad.py` | PASS rc=0 | 110 个负向用例两侧拒绝（41 个两侧同文） |
| `check_frame_slots.py` | PASS rc=0 | lex 74 / parse 346 槽 |
| `check_static_words.py` | PASS rc=0 | std 66 槽 + qlmc 19 个 SW_*（128 可用） |
| `backlog_gen.py --check` | PASS rc=0 | 与真实枚举一致 |
| `check_op_names.py` | PASS rc=0 | 96 项 0..95 |
| `gen_status_doc.py --check --run --tier fast` | PASS rc=0 | 3 个生成区块一致（20 套件） |
| `check_status_doc.py` | PASS rc=0 | 结构档 |
| `bash tools/dev/run_a64_gates.sh --list` | 11 级 | 第 11 级 = `a64_net` |

## 4. 合并后功能判据

### 4.1 a64net（qemu/win/elf 三端）

```bash
WINEDEBUG=-all python3 tests/a64_net_test.py --qlmc build/int/q1.exe
python3 tests/a64_syscall_gate_test.py --qlmc build/int/q1.exe
```

- `a64_net_test`：**21 通过 / 0 失败 / 0 跳过**（tcp/udp 三端 stdout/rc 逐字节、A64 容器
  e_machine=183、负控 poll 在 arm64 rc=2 点名 A64-3 且不产生产物）。
- `a64_syscall_gate_test`：**13 通过 / 0 失败 / 0 跳过**。

### 4.2 qlmc_test（合并编译器，PE+wine）

```bash
WINEPREFIX=/tmp/int562_wine WINEDEBUG=-all python3 -u tests/qlmc_test.py --qlmc build/int/q1.exe
```

- 结果：**783 通过 / 0 失败**（约 45 分钟；同机另有 3 个 qlmc_test/qemu 任务并行；
  日志 `/tmp/int562_qlmc_test.log`）。
- 覆盖 recinline2 新登记的 `tests/rec_inline2.qma` 与全部既有 CASES。

## 5. 性能（合并编译器 q1 vs 基线 de7f3631，共享 24 核机）

### 5.1 确定性判据：`perf stat` instructions（min-of-5，固定核 12）

| 基准 | 旧 min | 新 min | 变化 | 产物 |
|---|---:|---:|---:|---|
| b3_recursion | 42,522,785 | 35,638,474 | **−16.2%** | 变化（预期） |
| b77_rec_fib | 3,901,097 | 3,267,953 | **−16.2%** | 变化（预期） |
| b10_ackermann | 81,453 | 76,731 | 噪声（中位 ~81k） | 逐字节相同 |
| b58_rec_sum | 7,080,586 | 7,081,027 | +0.01% | 逐字节相同 |

### 5.2 墙钟（in-process ns，`bench/speed/run.py --reps 11`，A1 B1 A2 B2 两趟交替）

| 基准 | A min(ms) | B min(ms) | Δmin | A 中位 | B 中位 | Δ中位 |
|---|---:|---:|---:|---:|---:|---:|
| b3_recursion | 6.163 | 5.514 | **−10.5%** | 6.413 | 6.075 | −5.3% |
| b77_rec_fib | 0.526 | 0.482 | **−8.4%** | 0.576 | 0.543 | −5.8% |
| b14_fibiter | 361.454 | 360.250 | −0.3% | 373.138 | 373.417 | +0.1% |
| b58_rec_sum | 0.888 | 0.907 | +2.2% | 0.920 | 1.115 | +21.3%（B1 中位受一轮噪声；产物/指令数相同） |
| b10_ackermann | µs 级 | µs 级 | 噪声 | — | — | — |

结论：确定性指令数 **b3/b77 各 −16.2%**（与 REC-INLINE2-REPORT 的 −15.7%/−11.9% 方向一致，
本预演基线为 v5.61.2 的 de7f3631）；墙钟在共享负载（loadavg 4–8，另有 qlmc_test/qemu/wine
并行）下 b3 −10.5%、b77 −8.4%，b77 的 ≥10% 墙钟在本轮 min-of-11×2 未复现（噪声带内），
以确定性指令数为准。b10/b58/b14 产物逐字节相同，无 x86 回归。

### 5.3 安全阀

`--no-rec-inline` 下用基线与合并编译器各编 b3/b77/b10 的 ELF 与 PE：

| 基准 | ELF | PE |
|---|---|---|
| b3_recursion | 逐字节相同 | 逐字节相同 |
| b77_rec_fib | 逐字节相同 | 逐字节相同 |
| b10_ackermann | 逐字节相同 | 逐字节相同 |

## 6. 棘轮风险：合并后 check_cases 缺口 105 → 108（零余量）

- 合并前 master（`2920de66`）：`check_cases` 缺口 **105**。
- 合入 recinline2：+0（新夹具 `tests/rec_inline2.qma` 已进 CASES 2 元组）。
- 合入 a64net：**+3** —— `tests/a64_net_tcp.qma` / `a64_net_udp.qma` / `a64_net_gate.qma`
  只被 `tests/a64_net_test.py` 引用，计为「仅其它脚本引用」缺口 → **108**（正好 = baseline 108）。
- 之后任何新增未登记的 `tests/*.qma` 都会顶破 108 → `check_cases --strict --max-gap 108` FAIL。
  （a64epoll 的 helper-69 已自行规避：夹具源码内嵌在 `a64_epoll_test.py` 运行时写进
  `build/a64_epoll/`，不落 `tests/*.qma`。）
- **已验证的补救**（在 detached 临时 worktree 上实测，未提交到 int562a）：把
  `("a64_net_udp", "tests/a64_net_udp.qma")` 与 `("a64_net_gate", "tests/a64_net_gate.qma")`
  登记进 `tests/qlmc_test.py` 的 CASES（2 元组）→ `check_cases --strict --max-gap 108`
  缺口 **106 <= 108 PASS**，留出 2 格余量。
  可行性实测（合并编译器 q1）：
  - win (wine)：stage-0 与 qlmc 均编译成功、运行 stdout 逐字节相同（udp 60 B / gate 15 B）；
  - elf：stage-0 native 与 qlmc elf 均编译成功、stdout 逐字节相同（udp 60 B / gate 15 B）。
  - `a64_net_tcp` **不能**登记：stage-0 native 无 `tcp_peer_raw`（「目前只在 Windows PE 后端
    实现」），`elf_diff` 会看到「qlmc elf 能编、stage-0 native 不能编」→ FAIL；它继续留在
    「仅其它引用」缺口里。
- 结论：108 <= 108 当前**不红**，但建议按上面登记两个夹具（或接受零余量并确保后续夹具
  不落 `tests/*.qma`）。本预演不改 `tests/qlmc_test.py`（写域仅报告）。

## 7. 与后续分支的冲突面（`git merge-tree --write-tree`，int562a HEAD 对分支 tip）

| 分支 | tip | 结果 |
|---|---|---|
| autovec4 | `a771fab8`（预演时；之后 helper-64 又有提交） | 仅 `docs/BACKLOG.md` 冲突；`bootstrap/qlmc/qlmc.qma`、`docs/07-gaps.md` 自动合并 |
| avxcopy | `0cb06b74`（已被 Lead 合入 master `3236846b`） | 干净（无冲突） |
| a64epoll | 当时 tip == a64net `6a7e218d`（helper-69 未提交） | 未评估（需在 a64net 之后合，见 task-123） |
| memvec | 当时 tip == `47785dce`（helper-66 未提交） | 未评估 |
| a64net | `6a7e218d` | 已在 int562a 内 |

注意：预演期间 Lead 已把 avxcopy 合入 master（`3236846b`，含 `f63f942b` 报告/台账）。
若 Lead 把 recinline2、a64net 直接合到 `3236846b` 之上，本预演的生成物冲突结论（只有
`docs/BACKLOG.md` 等生成物）仍成立，但 q1 指纹（518caaa9）会因 avxcopy 的代码变化而不同，
需要重跑 q1==q2 与门禁。

### 7.2 Lead 的实际合并（预演完成后的复核事实）

预演期间（06:22–06:36Z）Lead 已直接在 master 上完成合并，合入次序：

| commit | 时间 | 内容 |
|---|---|---|
| `3236846b` | 06:22:44Z | merge avxcopy（+ `f63f942b` 报告/台账） |
| `0f651a78` | 06:28:14Z | merge recinline2（生成物重跑） |
| `ff19bab6` | 06:29:17Z | merge a64net（台账重生成） |
| `204929bb` | 06:30:22Z | merge autovec4（台账重生成） |
| `212bd3b9` | 06:35:47Z | chore(docs)：重建编译器 `6d95aa63` 并重采集 06-status |

- Lead 的 merge 提交信息同样只涉及**生成物重跑/台账重生成**，与本预演观察到的
  「除生成物外无冲突」一致。
- 合入态编译器 `build/qlmc.exe` md5 = `6d95aa632e6b0169b4663cfa474eae6f`（1,812,480 B）；
  因含 avxcopy+autovec4 代码，与本预演 q1（`518caaa9`）不同，**合入态仍需重跑
  q1==q2 冷编不动点与 24 项门禁**（由 Lead/后续任务承接；本预演只证明
  recinline2+a64net 组合的自举与门禁）。
- 在真实 master（`212bd3b9`）上实测 `check_cases --strict --max-gap 108`：
  **108 <= 108 PASS**（`已引用但未差分 105 + 零引用 3`），`tests/a64_net_*.qma`
  未登记进 CASES → 与 §6 的「零余量」判断一致。

## 8. 未覆盖边界

- **未跑完整 gate_all 24 项**（Lead 已在 `/root/tmp/final5612` 对 v5.61.2 / de7f3631 跑出
  24 PASS / 0 FAIL / 0 SKIP，总 27m13.7s）；本预演只跑关键快速门禁 + qlmc_test +
  a64_net_test + a64_syscall_gate_test + perf。
- 未跑 stage-0 冷编链（S1 约 10 分钟）；基线编译器用 de7f3631（v5.61.2 的自举不动点产物）。
- A64 执行级全量扫描（a64_exec_sweep）与 11 级 `run_a64_gates.sh` 未重跑（a64net 分支报告
  自述 432 夹具 DIFF/TIMEOUT/EXEC_ERR=0、11 级 PASS）；本预演只跑 a64_net 与 syscall gate。
- x86 产物爆炸半径未重做（a64net 报告 508 夹具 ×{ELF,PE} 0 changed；recinline2 报告 76 基准
  仅 b3/b77 变化）；本预演抽测 5 个基准：仅 b3/b77 变化，其余逐字节相同。
- 预演里 `q1==q2` 用默认 `-j`；未单独验证 `-j1` 产物一致（bootstrap_test [3.5] 范围）。
- 墙钟受共享负载影响（loadavg 4–8，多队友并行 qlmc_test/qemu/wine）；性能结论以
  `perf stat` instructions 为准。

## 9. 复跑命令

```bash
cd /root/Quelmara/wt-int562a
md5sum build/qlmc.exe build/int/q1.exe build/int/q2.exe
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/backlog_gen.py --check
python3 tools/dev/gen_status_doc.py --check --run --tier fast
WINEDEBUG=-all python3 tests/a64_net_test.py --qlmc build/int/q1.exe
python3 tests/a64_syscall_gate_test.py --qlmc build/int/q1.exe
WINEPREFIX=/tmp/int562_wine WINEDEBUG=-all python3 -u tests/qlmc_test.py --qlmc build/int/q1.exe
QLMC=$PWD/build/qlmc.exe  python3 bench/speed/run.py --langs quelmara --only b3_recursion b77_rec_fib b10_ackermann b58_rec_sum b14_fibiter --reps 11 --output-dir /tmp/int562_ab/A1 --json /tmp/int562_ab/A1.json
QLMC=$PWD/build/int/q1.exe python3 bench/speed/run.py --langs quelmara --only b3_recursion b77_rec_fib b10_ackermann b58_rec_sum b14_fibiter --reps 11 --output-dir /tmp/int562_ab/B1 --json /tmp/int562_ab/B1.json
```
