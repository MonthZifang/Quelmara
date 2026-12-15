# V560-MERGE-VERIFY —— v5.60 合并态聚合红线独立复核

- 任务：task-76（独立复核，不重做任何已 owned 任务）；后续 P0 修复分别在 task-78（Lead，已入 master `b7b0a40`）与 task-80（`recfix` 分支 `f0c1a55`）。
- 复核时间（UTC）：2026-12-15
- 复核对象：
  - 合并态 HEAD `845100c`（leav2 → storesel → calls2 → recinline → coalesce 五笔叠加），官方编译器 `1c2dfc36c…`；
  - 最新 master `4ff2549`（含 storesel2 P0、Lead 的 RET0 guard、storedirect、addrfold），编译器 `0b6faacb…`（中间态 `b7b0a40`/`6e67415d` 的复核保留）；
  - 待合分支 `recfix` `23109fc`（基于 `4ff2549`，task-80 扩展修法），编译器 `3d4f1fba…`（rebase 前 `a6d41ec8` 的复核结果一致）。
- 基线编译器：`94e85119…`（v5.59 官方，pre-v5.60，`/root/Quelmara/wt-storesel/build/qlmc.exe`）。
- 夹具集：`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma` = **417** 个。
- 环境：共享开发机（复核期间 loadavg 5–9，另有队友任务并发）；结论只用确定性字节/退出码，计时项单独标注。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 自举不动点 | ✅ `845100c`：q1==q2==q3==frozen=`1c2dfc36`；`b7b0a40`：q1==q2==q3=`6e67415d`；`recfix`：q1==q2==q3=`a6d41ec8` |
| A64 产物红线 | ✅ 三个 HEAD 上均为 **changed = 0**（417 夹具；arm64 250 same / 167 两侧同拒，同拒 stderr 167/167 逐字相同） |
| 非匹配产物 | ✅ `recfix` 对 master：PE same 344、ELF same 328（+ 两侧同拒 65/81），只有 8 个尾部自递归夹具按预期改变，行为全部逐字节一致 |
| 核心测试门 | ⚠️→✅ `845100c` 上 `qlmc_test` **740 PASS / 2 FAIL**（2 条均为并发重负载下 Wine 读文件瞬时失败，重跑消失）；最新 master `b7b0a40` **744 PASS / 0 FAIL** |
| 聚合 A/B（845100c vs base） | PE: same 134 / changed 217 / 同拒 65 / **新拒 1**；ELF: 129/206/81/**1**；arm64: 250/0/167/0 |
| 发现 P0 | **2 条**，均 recinline（task-67）引入、均不在 gate_all/CASES 覆盖内（见 §2） |

**结论**：合并态的两条硬红线（自举不动点、A64 不变）成立；但独立复核抓到 2 条 P0 编译/运行回归，都由 recinline 在 `_lower_block` 期间提前展开自递归 CALL、毁掉 `_tail_plan`/`_tail_self` 依赖的 IR 形状引起。第一条已由 Lead 在 `b7b0a40` 修复并复核；第二条在 `recfix`（`f0c1a55`）修复，待合入。**两条修复合入后 v5.60 才满足"合并后门禁全绿"**。

## 1. 编译器冻结与自举不动点

```bash
# 845100c
cp /root/Quelmara/Quelmara/build/qlmc.exe /tmp/v560verify/qlmc_frozen.exe   # md5 1c2dfc36…
wine /tmp/v560verify/qlmc_frozen.exe build bootstrap/qlmc/qlmc.qma --target win -o q1.exe
wine q1.exe build bootstrap/qlmc/qlmc.qma --target win -o q2.exe
wine q2.exe build bootstrap/qlmc/qlmc.qma --target win -o q3.exe
# q1 == q2 == q3 == frozen == 1c2dfc36173b0c5e532896440d1de19f (1761792 B)

# b7b0a40 / recfix 同上；分别得到 6e67415db704f6dc8b9c141bed741de4 (1772032 B)
# 与 a6d41ec8cde86a6a4cde43215e7e33a9 (1772544 B)，均 q1==q2==q3。
```

三次编译在 b7b0a40 上约 5.1s/5.0s/5.0s（进程内），recfix 同量级。

## 2. 发现的两条 P0（都在 gate 覆盖之外）

### P0-1：RET0 隐式零返回被误报"缺少 return"（已由 Lead 在 `b7b0a40` 修）

- 夹具 `tests/s_tail_ret0.qma`（qlmc 独有 RET0 语义；v5.27 起因 stage-0 按设计拒绝而**不在 CASES**，所以 `qlmc_test` 不会红）：
  - base `94e85119`：rc=0，运行 `tail-ret0-ok`；
  - 合并态 `845100c` / `1c2dfc36`：**rc=2**，`error: line 7: 返回类型不匹配：函数 tail_implicit_zero 声明返回 int，但函数结尾缺少 return`；
  - `--no-rec-inline`：rc=0，产物与 base 逐字节相同；分支二分：recinline 分支编译器 `dc5ad52b` 复现，leav2 `e16c7005`、coalesce `70db4d86` 不触发。
- 根因：`_lower_fn` 先 `_lower_block`（期间自递归内联展开），后 `_ret_diag` → `_tail_plan` 识别 RET0 候选；展开后 IR 形状变了，豁免失效。
- 修复：`_inline_v1_self_try` 形状闸后加 `_ret_terminates(fc, f.body) == 0 → return 0`（Lead，`b7b0a40`）。
- 复核：在 `b7b0a40` / `6e67415d` 上 `s_tail_ret0.qma` 编译 rc=0（6283B）、输出 `tail-ret0-ok`；产物与 `--no-rec-inline` 逐字节相同（`db707fb4…`）。另：`test_qlmc_tail.py` 的 candidate s_tail_ret0 PASS。

### P0-2：尾部自递归循环改写被破坏 → deep 1e6 爆栈 rc=139 + b58 6.4×（`recfix` `f0c1a55` 待合）

- 夹具来自 `tests/test_qlmc_tail.py` 的 `DEEP_SOURCE`：`fn rec_sum(n){ if n<=0 {return 0} return n + rec_sum(n-1) }`，1e6 深；
  - base `94e85119`：rc=0，输出 `tail-deep-ok`；
  - 最新 master `b7b0a40` / `6e67415d`：编译 rc=0，运行 **SIGSEGV rc=139**（`--no-rec-inline` rc=0 输出 `tail-deep-ok`）；
  - 同源性能症状：`b58_rec_sum` base 0.859 ms → master 5.582 ms（−550% 退化），`--no-rec-inline` 恢复。
- 根因：`rec_sum` 末句是 return ⇒ `_ret_terminates==1`，Lead 的 RET0 guard 放行；但它 `_tail_body` 形状 + **单**自调用，本应由 `_tail_plan`/`_tail_self` 改写成循环；内联展开后循环改写失效 → 真递归爆栈。
- 修复（`recfix` `f0c1a55`）：
  - 新增 `_il_self_calls(fc, fi)`（复用 `_il_block_walk(..., IL_M_CALLS, ...)`，`bootstrap/qlmc/qlmc.qma:11235`）；
  - `_inline_v1_self_try` 两条 guard：`_ret_terminates==0 → 0`（Lead，L11503）+ `_tail_body(...) != 0 && _il_self_calls(...) == 1 → 0`（L11512–11514）。
  - fib / ackermann 是**两处**自调用 → 不在尾部候选内，照旧内联；b3/b77 收益保留。
- 回归锁（`tests/qlmc_test.py:3460` 起，qlmc-only 专段，随核心门禁跑）：① `s_tail_ret0`；② deep 1e6（`rec_sum` + `tail_direct`）；每个都断言默认编译 rc=0、运行 stdout 固定、且默认产物 == `--no-rec-inline` 产物（RET0/尾递归形状不再进内联）。`tests/test_qlmc_tail.py` 保持独立入口（含 b58 IR 检查）。

## 3. 聚合产物 A/B（845100c vs base `94e85119`，417 夹具 × 3 目标）

| 目标 | 逐字节相同 | 变化 | 两侧同拒 | base 成/新拒 | base 拒/新成 |
|---|---:|---:|---:|---:|---:|
| pe | 134 | 217 | 65 | **1**（`tests/s_tail_ret0.qma`） | 0 |
| elf | 129 | 206 | 81 | **1**（同上） | 0 |
| arm64 | 250 | **0** | 167 | 0 | 0 |

- 变化的 206/217 个 ELF/PE 夹具是 v5.60 四笔已合入改动（leav2、storesel、recinline、coalesce）的命中集合；各报告已分别给出归属，本次不再逐夹具重归因（leav2 单项就命中 205 个，逐条解释不可行）。
- 唯一的"旧能编、新编不过"就是 P0-1；arm64 同拒 167 组的 stderr **167/167 逐字相同**。
- 瞬态：首轮归因（并发写同一 base 产物）有竞态，已废弃；其暴露出的 `t140_net6`/`t6`/`t199` 等"异常"经逐条重跑均为并发/瞬时失败，不是回归。

### qlmc_test 与门禁

- `845100c`：`PASS=740 FAIL=2`。两条 FAIL 均为 **Wine 读文件瞬时失败**，且发生在 8 路 A/B 编译并发期间：
  - `pit_u02_parallel_push_order 构建失败：quelmara: read_text() failed (fail-fast)`
  - `t23_float 构建失败：qlmc: 打不开 Quelmara.toml（文件存在但读取失败）`
  - 降载后在最新 master `b7b0a40` 重跑：**`PASS=744 FAIL=0`**（`/tmp/v560verify/logs/qlmc_test_master.log`）。
- `845100c` 上 `check_cases --strict --max-gap 108`：RATCHET PASS（104 ≤ 108）；`check_frame_slots` PASS；aux 结构项（docs/names/origin/ledger/status_doc）在并发重生成状态下未作为本报告依据，`recfix` 分支上重跑为 10/10 PASS。

## 4. `recfix` `f0c1a55`（task-80）复核证据

- 对 master `6e67415d` 的 A/B（417 夹具）：
  - pe：same 344 / both_rejected 65 / **changed 8** / 单侧失败 0；
  - elf：same 328 / both_rejected 81 / **changed 8** / 单侧失败 0；
  - arm64：same 250 / both_rejected 167 / **changed 0**。
  - changed 8 = `call_codegen2 / inline_small / rec_inline / s_tail_self / selfhost/s16_stackargs / selfhost/s1_basics / selfhost/s95_deep_recursion / t153_interp_fn`，全部是"单自调用尾部形状"（本应走循环改写）；逐个实跑 master vs fix 的 ELF 产物：**stdout+rc 逐字节相同**。
- 对 base `94e85119`：elf same 129 / changed 207 / 同拒 81 / 单侧 0；arm64 same 250 / changed 0 / 同拒 167。
- `tests/test_qlmc_tail.py --compiler a6d41ec8`：全 PASS（candidate s_tail_self / s_tail_ret0 / million-deep / b58 rec_sum IR: no self CALL; backedges [(16,2)]；stage0 RET0 按设计 SKIP）。
- 性能（`taskset -c 7`，内部 `now_ns`，两趟 × 7 次取 min，交替）：
  - `b3_recursion`：base 7.689 ms → fix 6.012 ms（**+21.8%**；master 5.995 ms = +22.0%）；
  - `b77_rec_fib`：base 0.679 ms → fix 0.534 ms（**+21.4%**；pass2 +22.7%）；
  - `b58_rec_sum`：base 0.859 ms → fix 0.855 ms（+0.5%，恢复）；master 5.582 ms（−549.8%）。
- b58 产物：fix `cc57c649…` == fix `--no-rec-inline` `cc57c649…`（6090B，循环改写保留）；b3/b77/b10 的 default 与 `--no-rec-inline` 产物不同（内联保留）；s_tail_ret0 deep 的 default == `--no-rec-inline`（`db707fb4…` / deep 同）。
- 门禁：`check_bad` PASS（107 负向全按预期拒绝）；`check_cases --strict --max-gap 108` RATCHET PASS；`check_docs` PASS；`check_frame_slots` PASS；`gate_all --only aux` **10 PASS / 0 FAIL / 0 SKIP**（42.06 s，编译器 `a6d41ec8`）；`qlmc_test` 见 §5。
- `docs/BACKLOG.md`：新增 helper 使 `qlmc.qma` 行号位移，已用 `backlog_gen.py --write` 重生成（纯生成器输出），`--check` PASS。

## 5. 未覆盖 / 交接

- **`docs/06-status.md` 的 GENERATED 区块**：`recfix` 合入后 `qlmc.qma` 行数会变，需在合并后 `gen_status_doc.py --run --tier fast` 重采集（本分支未改 06-status，按既有合并流程由 Lead 处理）。
- 归因的逐夹具覆盖：只对 `recfix` vs master 的 8 个变化做了逐项行为核对；对 base 的 206/217 个变化依赖各任务报告 + `qlmc_test` 行为门 + arm64/单侧失败=0 三条硬判据。
- 计时项受共享机并发影响（loadavg 5–9），b3/b77 只作"收益保留"复核（≥15% 判据达成），不是新的基准数字。
- `recfix` 的第二条 guard 是保守近似（`_tail_body` + 单自调用）；helper-27 另有更精确的 `_tail_cand`（b58 证据），如后续需要可把宽判据收紧为 `_tail_cand` 而保留两条症状的回归段。


## 6. 终态更新（master `4ff2549`，2026-12-15 17:50 UTC 后）

Lead 在复核期间继续合入 storedirect（`ff1b9ad`）与 addrfold（`4ff2549`）；`recfix` 随之 rebase 到 `4ff2549`（`23109fc`，编译器固定点 **`3d4f1fba…`**，1777664 B，q1==q2==q3）。复核期间 loadavg 降到 ≈2，计时更干净。

| 项 | 终态结果 |
|---|---|
| master `4ff2549` 编译器 | `0b6faacb…`；`a0db26e` 记录合入门禁 `qlmc_test` 746/0 |
| `recfix` 不动点 | q1==q2==q3 = `3d4f1fba…` |
| `tests/test_qlmc_tail.py --compiler 3d4f1fba` | 全 PASS（candidate s_tail_self / s_tail_ret0 / million-deep / b58 IR no self CALL；stage0 RET0 SKIP） |
| `s_tail_ret0.qma` | rc=0，`tail-ret0-ok`，6283 B `db707fb4…` == `--no-rec-inline` |
| deep 1e6 | rc=0，`tail-deep-ok` == `--no-rec-inline` |
| `b3_recursion` | base 8.214 → fix **6.282 ms（+23.5%）**；产物 == master `0b6faacb`（`1d39b2f0…`） |
| `b77_rec_fib` | base 0.706 → fix **0.575 ms（+18.6%）**（两趟 +17.5/+19.1%）；产物 == master（`4c089101…`） |
| `b58_rec_sum` | base 0.901 → fix **0.881 ms**；master 5.947 ms（−560%）；产物 `cc57c649…` == `--no-rec-inline` |
| A/B（419 夹具）master vs fix | pe 346 same / 65 同拒 / **8 changed** / 0 单侧；elf 330 / 81 / **8** / 0；arm64 252 / 167 / **0** |
| A/B base vs fix | elf 78 same / 81 同拒 / 260 changed / 0 单侧；arm64 252 / 167 / **0** |
| 8 changed 夹具行为 | 逐个 master vs fix 实跑：stdout+rc 逐字节相同（8/8） |
| `check_bad` / `check_cases` / `check_docs` / `backlog_gen` / `check_frame_slots` | 全 PASS（check_cases RATCHET 104≤108；`docs/BACKLOG.md` 生成器重生成） |
| `gate_all --only aux`（fix 编译器） | **10 PASS / 0 FAIL / 0 SKIP** |
| `qlmc_test --qlmc 3d4f1fba`（recfix 全量） | 见 RECFIX-REPORT §4.6（随后回填；无 FAIL 才会合并） |

结论不变：两条 P0 以 `recfix` `23109fc` 合入后，v5.60 合并态的红线（不动点、A64 不变、非匹配不变、行为等价、核心测试门）才完整成立；合并后按流程重采集 `docs/06-status.md` 的 GENERATED 区块。
