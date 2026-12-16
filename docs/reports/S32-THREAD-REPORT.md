# S32-THREAD-REPORT —— `s32_thread` 夹具竞态修复（tests/t197_qlmc_thread.qma）

- 任务：task-99（helper-goal-418dd742-44）；目标锚 `goal-418dd742`「所有 bug / 缺陷全部修复」
  +「三端完整测试」。
- 分支/工作树：`threadfix` @ `/root/Quelmara/wt-threadfix`，基于 master `f4749a84`。
- 编译器（未改）：`build/qlmc.exe` md5 `0cadf0b848520317cfe031dad69ae267`，1,780,224 B；
  `bootstrap/qlmc/qlmc.qma` md5 `5d79eb2aa33a84e06fd43ba2eb4139a8`（与 master 相同）。
- 性质：只改夹具 `tests/t197_qlmc_thread.qma` + 新增本报告；**不改编译器 / std / 其它夹具 /
  门禁脚本 / VERSION**。
- 来源：`docs/reports/B66-MERGE-GATE.md` §6（task-95）在 `gate_all` 负载下实测 `elf_diff` 唯一 FAIL =
  `s32_thread`：`stage0=cnt2=2`、`qlmc=cnt2=3`；单发复跑 0 失败。§6.5 明确建议另开任务修夹具。

## 0. 结论（先看这里）

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 根因 | **夹具自身三处源码级竞态**（不是编译器/产物差异） | §2 |
| 2 | 修法 | 共享累计改 `atomic_add`；等**计数**到 4 再继续；第二批也查句柄；`assert` 钉期望值 | §3 |
| 3 | stdout 兼容 | `handles=ok / bits=15 / cnt=4 / cnt2=3 / done` 格式不变 | §1/§3（`elf_diff` 报 37 字节） |
| 4 | 四格实测 | stage-0 native / qlmc ELF 各 40 次、stage-0 PE / qlmc PE（wine）各 30 次：全 0 异常 | §4.1 |
| 5 | 压力实测 | 32 进程钉单核各 800 次（native/ELF）：全 0 异常 | §4.2 |
| 6 | 放大窗口对照 | 旧夹具在 load/store 之间插 `thread_yield`：丢更新大量出现；新夹具同样插 yield（两次 `atomic_add` 之间）：**0 丢更新** | §2.3 / §4.3 |
| 7 | `elf_diff s32_thread` | **PASS**（37 字节，rc=0） | §4.4 |
| 8 | A64 侧 | 改前/改后同样在 `RT_32`（线程运行库）被点名拒绝（rc=2，同文）；A64 产物无变化 | §4.6 |
| 9 | 完整门禁 | 见 §4.4 / §4.5（`elf_diff`、`qlmc_test`、静态门禁真实计数） | §4 |

**一句话**：`s32_thread` 原来用普通 load/store 做"多线程累加不丢更新"的判据，这在语义上
本来就不成立；把它改成真正的原子累加 + 正确同步后，夹具在压力与放大窗口下都不再丢更新，
输出字节不变，编译器无需任何改动。

## 1. 背景：原始失败与影响

`tests/t197_qlmc_thread.qma`（CASES 名 `s32_thread`）同时进入 `qlmc_test.py`（PE：stage-0 vs
qlmc）与 `elf_diff.py`（ELF：stage-0 native vs qlmc elf）。B66-MERGE-GATE 在 `gate_all` 负载下：

```text
[FAIL] s32_thread: 输出不同 rc 0 vs 0
      stage0=b'handles=ok\nbits=15\ncnt=4\ncnt2=2\ndone\n'
      qlmc  =b'handles=ok\nbits=15\ncnt=4\ncnt2=3\ndone\n'
```

同编译器单发复跑 300 通过 / 0 失败，24 路并发 + 固定单核压测两侧 120/120 通过 —— 典型的
负载相关夹具竞态。它是 gate_all 里那条"偶发红"的来源，也是 `elf_diff` 不能作为干净门禁的原因。

## 2. 根因（夹具源码，三处）

### 2.1 非原子读-改-写

旧 `worker` 对共享 `static_word(41)`（按位或 bits）与 `static_word(42)`（计数）做

```qma
let n = mem_load64(static_word(42), 0)
mem_store64(static_word(42), 0, n + 1)
```

4 个线程并发执行：两个线程读到同一个 n、各写回 n+1 → **丢一次更新**（期望 4 得 3/2，
bits 同理少一位）。这不是编译器 bug，是"用普通 load/store 当原子加"的夹具缺陷。

### 2.2 只等 `bits==15` 就重置计数

旧 `main` 的等待条件是 `while … bits != 15 { thread_yield() }`，随后立刻读 `cnt`、把 `cnt`
清零并起第二批。`bits` 与 `cnt` 是两个独立的非原子字：`bits` 到 15 时某线程可能刚写完
`bits`、还没做 `cnt += 1`；主线程清零后它的迟到 `+1`（或 `+2` 等）就叠到第二批上 →
`cnt2 = 4..7`（实测见 §2.3）。

### 2.3 放大窗口的自证实验（/tmp 探针，不入仓）

把旧夹具的 worker 在两次 load→store 之间各插一次 `thread_yield()`（只改 /tmp 副本；不改
仓库夹具），分别用 stage-0 native 与 qlmc ELF 编译，各并行跑 120 次（8 并发）：

```text
stage-0 native：cnt 期望 4 → 3×19 + 2×1（20/120 错）；bits 错 16/120；
                cnt2 期望 3 → 2×3 + 5 + 6 + 7×4（9/120 错）
qlmc ELF      ：cnt 错 11/120；bits 错 15/120；
                cnt2 错 9/120（2×1 + 7×8）
```

两侧都会丢更新、都会出现第一批迟到写入叠加（`cnt2=7`），**直接证明根因在夹具源码**，
与编译器/优化无关（探针在 b66fix 前后都不涉及被改路径）。

另外在 21:17 UTC 的并发负载下一次未放大窗口的旧夹具实跑直接打出
`bits=13 cnt=3 cnt2=3`（丢了一位 bit 与一次计数；/tmp/tfix/old_out.txt），
与 B66 的 `cnt2=2` 同源 —— 说明这个竞态并非只在放大探针里存在。

### 2.4 第二批次不检查句柄、超时不报错

旧夹具第二批 `thread_start(worker, 0)` 丢弃返回值，不 `assert` 非 0；等待是有界自旋，
超时后直接打印当前值，没有失败判定（只能靠两侧 stdout 恰好不同才被发现）。

## 3. 修法（`tests/t197_qlmc_thread.qma`）

保持被钉的四条语义与 stdout 形状不变，只把"共享累计"与"同步"换成真正正确的做法：

1. `worker`：
   - `atomic_add(static_word(41), arg)` —— `arg` 取互异的 2 的幂 1/2/4/8（第二批为 0），
     和 == 15 等价于按位或 == 15；原子加保证不丢 bit；
   - `atomic_add(static_word(42), 1)` —— 原子计数，不丢更新。
2. 第一批等待条件改为 **计数 == 4**：计数是每个线程的最后一步，所以计数满时 bits 一定
   也写完，不存在"读到 bits 却漏了迟到 +1"的窗口。
3. 第二批：3 个 `thread_start` 的句柄逐个 `assert != 0`；等计数 == 3；同样用原子计数。
4. `assert(bits == 15)`、`assert(cnt == 4)`、`assert(cnt2 == 3)`、`assert(bits 不为第二批改动)`：
   任何丢更新/传参错/句柄 0 都以 rc!=0 显式失败，不只依赖 stdout 差分。
5. 不新增 static_word 槽（仍用 41/42，均非 std 模块槽的运行时冲突；t197 只 `import std.core`）；
   不引入新内建（`atomic_add` 在 stage-0 native/PE 与 qlmc ELF/PE 四格早已可用，见 §4.1）。
6. 注释同步说明 v5.60.1 的修订理由与旧判据为何不成立。

改后 stdout 仍是 37 字节：`handles=ok\nbits=15\ncnt=4\ncnt2=3\ndone\n`（与旧夹具正常时的输出
逐字节相同；`elf_diff` 报 `37 字节, rc=0`）。

## 4. 实测

环境：Linux x86_64，24 逻辑核；wine-10.0；Python 3.14.4；loadavg 约 5–6（同机有队友的
`gate_all` / 自举 / 性能任务并发）。编译器同上（md5 `0cadf0b8…`，未改）。

### 4.1 四格连跑

四个后端分别编译新夹具并重复运行，逐字节比对期望输出 + rc：

```text
s0_native: runs=40 bad_out=0 bad_rc=0     # stage-0 --target native
q_elf:     runs=40 bad_out=0 bad_rc=0     # qlmc --target elf
s0_win:    runs=30 bad_out=0 bad_rc=0     # stage-0 --target win + wine
q_win:     runs=30 bad_out=0 bad_rc=0     # qlmc --target win + wine
```

复跑脚本：`/tmp/tfix/new/verify.py`（见 §6）。

### 4.2 压力（钉单核 + 32 并发进程）

把 32 个进程 `taskset -c 0` 钉到同一核上并发运行，各 800 次：

```text
new/s0_native runs=800  done=800  bad_cnt=0 bad_cnt2=0 bad_bits=0 bad_rc=0
new/q_elf     runs=800  done=800  bad_cnt=0 bad_cnt2=0 bad_bits=0 bad_rc=0
```

（旧夹具在同样强度下 1600 次未丢，说明原竞态窗口很窄；放大窗口实验见 §2.3。）

### 4.3 新夹具的放大窗口对照

在新夹具 `worker` 的两次 `atomic_add` 之间插入一次 `thread_yield()`（/tmp 副本），
stage-0 native 与 qlmc ELF 各 16 并发 × 400 次：

```text
new_wide_s0 runs=400 done=400 bad_cnt=0 bad_cnt2=0 bad_bits=0 bad_rc=0
new_wide_q  runs=400 done=400 bad_cnt=0 bad_cnt2=0 bad_bits=0 bad_rc=0
```

即：即使线程被迫在两次原子加之间被抢占，也不再丢更新/叠加 —— 原子性是真正的修法。

### 4.4 `elf_diff`

```text
$ cd /root/Quelmara/wt-threadfix
$ python3 tests/elf_diff.py s32_thread
[PASS] s32_thread: 逐字节一致（37 字节, rc=0）
结果：1 通过 / 0 跳过 / 0 已知红 / 0 失败（用例 1/305）
```

完整 `elf_diff`：**301 通过 / 4 跳过 / 0 已知红 / 0 失败（用例 305/305）**，`ELF_DIFF_RC=0`；
其中 `[PASS] s32_thread: 逐字节一致（37 字节, rc=0）`。

完整 `qlmc_test`（`--qlmc build/qlmc.exe`，约 15 分钟，当时同机另有 gate_all / 自举 / 性能任务）：

```text
  [PASS] s32_thread: qlmc 产物是 PE32+ AMD64（11264 字节，3 节）
  [PASS] s32_thread: 与 stage-0 输出逐字节相同（37 字节, rc=0）
...
QLMC_TEST_RC=0
```

汇总为 **762 通过 / 0 失败**（原始日志 `/tmp/tfix/qlmc_test_full.log` 末行）。

### 4.5 其它门禁

| 门禁 | 结果 |
|---|---|
| `tools/dev/check_docs.py` | PASS（含本报告；无过期断言、索引完整、数字单一来源） |
| `tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS：103 个已知缺口 ≤ 基线 108 |
| `tools/dev/check_static_words.py` | PASS（std 66 槽位无冲突/无越界；qlmc 19 个 SW_* 无别名） |
| `tools/dev/check_bad.py` | PASS（107 个负向用例全部按预期编不过） |
| `tools/dev/check_frame_slots.py` | PASS（parse: slots=346, frame=2800B, 剩余 70 格 ok） |
| `tools/dev/check_names.py` / `check_origin.py` | PASS |

`git status --short`（提交前）：只含 `M tests/t197_qlmc_thread.qma` 与 `?? docs/reports/S32-THREAD-REPORT.md`；
`build/qlmc.exe` 是从主树拷贝的**未修改**编译器（md5 相同，build/ 被 gitignore）。

### 4.6 A64 侧

`tests/t197_qlmc_thread.qma` 在 `--target arm64` 下改前/改后均 rc=2，诊断逐字相同：

```text
qlmc: --target arm64 尚未实现运行库例程 RT_32（CALLRT 的 imm）
      A64 侧**已生成**：…（除 PINT/PSTR 外均按需发射）。
      其余（f64parse/fadd 系死码(15-22)/线程(9,10)/memchr(24)/网络…）属块 6/7/8 与 A64-3，尚未落地。
```

即 A64 线程运行库（RT_32）本就未实现，本次夹具修改不改变 A64 侧任何可观察行为；
`a64_exec_sweep --only t197` 改前/改后均记 `A64_REJECT`（同一诊断，JSON 见
`/tmp/tfix/a64sw_old.json` 与 `/tmp/tfix/a64sw_new.json`）。旧/新夹具都没有生成 A64 产物。

### 4.7 后续 master 编译器抽检（合入前）

本分支基于 `f4749a84`；验证期间 master 推进到 `05aa5f6f`（合入 A64 syscall 号分叉修复，
编译器 `build/qlmc.exe` md5 `f678bbb47ccef017a59a39280a478529`）。本任务不改编译器，
但用该新编译器对夹具做了抽检：`--target elf` / `--target win` 重新编译后各跑 10 次，
输出全部为 37 字节期望值、rc=0；`python3 tests/elf_diff.py s32_thread` 仍 PASS
（`37 字节, rc=0`）。合入到新 master 后应按 Lead 的最终门禁重跑完整套件。

## 5. 未覆盖边界（不假绿）

1. **没有 join 内建**：语言只有 `thread_start` 返回句柄、没有 `thread_join`/`WaitForSingleObject`
   绑定，所以"等线程结束"只能用原子计数条件轮询；`200000` 次 yield 上限仍是防死循环的兜底
   （超时后 `assert` 失败 rc=1，而不是打印一个貌似正常的值）。本次 4 格 + 压力 + 放大窗口
   实测未触发上限。
2. **wine PE 只做 30 次**（每次启动 wine 开销大）；32 并发/单核压力只在 native/ELF 上做。
   旧夹具的 `CNT2` 故障能在 gate_all 负载下出现，说明"低负载下 1600 次不出现"不能证明没有竞态；
   新夹具的正确性来自原子性本身（放大窗口 0 丢更新），而不是靠跑得次数多。
3. **差分门禁的普遍边界**：如果两侧同时 assert 失败且 stdout/rc 相同，`elf_diff` 会判 PASS。
   本夹具的 assert 是"额外保险"；真正的判据仍是原子计数保证的确定性输出，且 `assert` 让
   任何单侧失败显式化。
4. **未改 `thread_start`/`atomic_add` 实现**：本任务不判断它们的并发语义是否正确（A64 仍拒绝）；
   只修夹具。
5. 未跑 `run_win_tests.py`（它不使用 t197）与真 Windows 直跑（wine 侧已覆盖 qlmc/stage-0 的 PE 产物）。

## 6. 复跑命令

```bash
cd /root/Quelmara/wt-threadfix          # 或合入后的 master
python3 tests/elf_diff.py s32_thread    # 1 PASS
python3 tests/qlmc_test.py --qlmc build/qlmc.exe   # 全量（约 13 分钟）
python3 tests/elf_diff.py               # 全量（约 7 分钟）
python3 tools/dev/check_docs.py
```

探针与原始日志（本机）：`/tmp/tfix/`（`old_out.txt`、`old_wide.qma`、`new_wide.qma`、
`qlmc_test_full.log`、`elf_diff_full.log`）。
