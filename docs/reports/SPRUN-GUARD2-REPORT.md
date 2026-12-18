# SPRUN-GUARD2-REPORT —— 测试工具链收口：`_sp_run` 统一 + setsid 逃逸管道持有者清扫

> **目标锚**：goal-ce423fa6「系统修复历史遗留缺陷与坑」「所有改动合入 master 并通过
> check_docs/check_cases/qlmc_test/自举不动点与性能回归门禁」「三端完整测试」。
>
> **性质**：只改测试基础设施（`tests/sp_run.py`、`tests/run_win_tests.py`、
> `tests/sp_run_selfcheck.py`），**不改编译器 / `std/` / VERSION / RELEASE**，
> **不改任何 PASS/FAIL/SKIP 判据**（只在超时异常路径增强收尸，方向安全）。
>
> **承接**：`RELEASE.md`（v5.65.2）「已知问题」1「setsid 逃逸孙进程不在 killpg 范围」、
> 2「`run_win_tests.py` 的 `_sp_run` 未并入 `sp_run`」；
> `SPRUN-GUARD-REPORT.md` §0/§8.6 与 `tests/sp_run.py` 原「边界」段
> 「**不保证**杀掉 `setsid` 逃逸到新会话的孙进程」。
>
> **分支/基线**：`spguard2`（独立 worktree `/root/Quelmara/wt-spguard2`），
> 基 `e1757b3c` = v5.65.2 发布 tip（master = origin/master，VERSION 5.65.2，
> 发布编译器 md5 `aad8e838`）。winsuite 加固已由 lead 于 `9513b771` 合入 master，
> **本报告不重复该合入**，只在其上做统一与补强。

## 0. 结论摘要

| 项 | 结果 | 证据 |
|---|---|---|
| `run_win_tests._sp_run` 统一 | 删除本地 `_sp_kill_group`/Popen 实现，改为共享 `tests/sp_run.py` 的**薄包装**；38 处 call site 一行未改 | §2、`tests/run_win_tests.py:47-50,108-117` |
| 超时判据不变 | 超时仍 `rc=124`、`timed_out=True`；stderr 归一 `"timeout"`/`b"timeout"`（与旧本地实现逐字节同口径） | §2.2 对照表、§5.1 |
| 默认超时不再无界 | 未显式给 `timeout=` 时用 `sp_run` 默认 **600 s**（`QLMC_SP_TIMEOUT` 可覆盖；旧本地实现默认 `None`） | `tests/sp_run.py:237-238` |
| setsid 逃逸孙进程 | Linux 超时路径按**本次管道 inode** 清扫持有者：`/proc/<pid>/fd/* -> pipe:[<ino>]`，最多 3 轮有界重扫；不按 env/名字匹配 | §3、`tests/sp_run.py:148-227` |
| 改前/改后（同一场景） | 旧：`rc=124`、**elapsed 6.01 s**、逃逸进程**残留**；新：`rc=124`、**elapsed 1.08 s**、逃逸进程**已杀**（`pgrep` 无命中） | §3.3、`/tmp/spguard2/evidence_escaped.txt` |
| 自检 | **`SELFTEST: PASS`，21 项全过**（A 语义 6 + B 同组收尸 4 + C 逃逸 5 + D bytes 2 + E 负向 3 + F 边界 1） | §4、`/tmp/spguard2/selfcheck2.log` |
| 全量 win 套件 | **（实跑中，完成后回填）** | §5 |
| 轻门禁 | `check_docs` PASS；`check_cases --strict --max-gap 108` PASS（108/108 棘轮）；三文件 `ast.parse` 通过 | §6 |
| 未覆盖/边界 | 不持有本次管道的逃逸进程不杀（不影响 EOF，不是挂死来源）；非 Linux/无 `/proc` 跳过清扫；Windows 分支未改；真 Windows 机仍无 | §7 |

## 1. 背景与证据（为什么还要做这一轮）

### 1.1 v5.65.2 发布树的两个已知问题（原文）

`RELEASE.md`「## 已知问题」：

1. setsid 逃逸孙进程不在 killpg 范围。
2. `run_win_tests.py` 的 `_sp_run` 未并入 sp_run（task-23 已加固）。

`SPRUN-GUARD-REPORT.md` 把第 1 条写成模块边界；`tests/sp_run.py` 原文档
（e1757b3c）第 41–43 行原文：

> **不保证**杀掉 `setsid` 逃逸到新会话的孙进程（那已不在进程组里）；本模块
> 保证的是「不再被它的管道拖住」——这正是挂死的直接原因。逃逸进程由
> `wineserver -k` / 系统清理，`tests/sp_run_selfcheck.py` 有残留检查项。

### 1.2 本轮复核到的两件事（实查）

| # | 事实 | 命令/证据 |
|---|---|---|
| 1 | winsuite 加固**已**在 master（lead `9513b771`） | `git show --stat 9513b771`（3 文件 +505/−60）；`grep -c _sp_run tests/run_win_tests.py` = **44**；`docs/reports/WIN-SUITE-V565.md` 在库且 docs/README 有登记行 |
| 2 | 但 `_sp_run` 仍是 **run_win_tests.py 内的本地实现**（没有走共享 `sp_run.py`），且 `sp_run.py` 仍不杀 setsid 逃逸进程 | `git show e1757b3c:tests/run_win_tests.py \| grep -n "def _sp_run\|def _sp_kill_group"` → 两个本地函数；`tests/sp_run.py` 边界段见 §1.1 |

即：v5.65.2 的 win runner 已经有「有界收尾」，但
① 同一套逻辑在仓库里存在两份（`_sp_run` vs `sp_run.run`），后续修一处漏一处；
② 两份实现都**只 killpg**，setsid 逃逸且继续持有管道的孙进程会一直活到系统清理，
每次超时都要白等一个 `DRAIN`（实测 6.01 s）并留下进程。

### 1.3 本分支的改动面

```text
tests/sp_run.py            | 99 +++++++++++++++++++++++++++++++++++++++++++++--
tests/sp_run_selfcheck.py  | 58 ++++++++++++++++++++++++---
tests/run_win_tests.py     | 88 +++++++++++++----------------------------
3 files changed, 173 insertions(+), 72 deletions(-)
```

两个 commit：

- `4104769` feat(sp_run): 超时后按「本次管道 inode」清扫 setsid 逃逸孙进程
- `2a1e434` refactor(win-tests): `_sp_run` 统一走共享 `tests/sp_run.py`

## 2. 改动一：`_sp_run` → 共享 `tests/sp_run.py`

### 2.1 做法

`tests/run_win_tests.py` 顶部显式把脚本目录插入 `sys.path` 后
`import sp_run as _sp_run_shared`（`:47-50`），并把旧本地实现换成薄包装（`:108-117`）：

```python
def _sp_run(cmd, *, timeout=None, **kwargs):
    """`subprocess.run` 的有界版薄包装（实现统一在 `tests/sp_run.py`）。"""
    result = _sp_run_shared.run(cmd, timeout=timeout, **kwargs)
    if getattr(result, "timed_out", False):
        text = bool(kwargs.get("text") or kwargs.get("encoding")
                    or kwargs.get("errors") or kwargs.get("universal_newlines"))
        result.stderr = "timeout" if text else b"timeout"
        result.returncode = _SP_TIMEOUT_RC
    return result
```

**38 处 call site 一行未改**（`grep -c "_sp_run(" = 38`），因此各用例的判据、
输出格式、`--no-wine` 旧口径、行缓冲/flush、`err:systray:` 噪声键全部原样。

### 2.2 语义对照（旧本地实现 vs 新薄包装）

| 项 | 旧 `_sp_run`（winsuite） | 新薄包装 → `sp_run.run` | 判据是否变化 |
|---|---|---|---|
| 超时返回码 | 124 | 124（`TIMEOUT_RC`） | 否 |
| 超时标记 | `timed_out=True`（自定义属性） | 同（薄包装透传） | 否 |
| 超时 stderr（text） | `"timeout"` | `sp_run` 先写标记，薄包装再归一为 `"timeout"` | 否（逐字节） |
| 超时 stderr（bytes） | `b"timeout"` | 同 | 否（逐字节） |
| 默认超时 | `timeout=None`（**无界**） | `sp_run.TIMEOUT` = 600 s | **变安全**（方向安全，无失败用例依赖无界） |
| 超时收尸 | `killpg` + `communicate(DRAIN=5s)` + 放弃读管道 | 同，**外加**按管道 inode 清扫逃逸持有者 | 增强 |
| `check=` / `input=` | 显式 `ValueError` 拒收 | 透传支持 | 无既有调用，不影响 |
| 进程组 | `start_new_session=True` | 同 | 否 |

实测（同一脚本、同一台机、timeout=1.0 s，text 模式）：

```text
OLD runner._sp_run: rc=124 timed_out=True stderr='timeout' elapsed=6.01s escaped_alive=True
NEW runner._sp_run: rc=124 timed_out=True stderr='timeout' elapsed=1.08s escaped_alive=False
```

## 3. 改动二：setsid 逃逸管道持有者清扫（`tests/sp_run.py`）

### 3.1 原理与匹配键

关键事实（本轮实测，见 `/tmp/spguard2/evidence_escaped.txt` 与本地实验）：
Python 侧 `os.fstat(proc.stdout.fileno()).st_ino` 与子进程
`/proc/<pid>/fd/1 -> pipe:[<ino>]` 是**同一个 inode**。

```text
self fstat inos 19893046 19893047
self readlink out pipe:[19893046]
self readlink err pipe:[19893047]
child fd 0 pipe:[19893043]
child fd 1 pipe:[19893046]      ← 与 self fstat(out) 同 inode
child fd 2 pipe:[19893047]
```

每次 `Popen` 的 stdout/stderr 都是**新管道**，inode 在全系统此刻唯一，因此
「fd 指向本次管道」就是「这个进程继承了本次调用的输出管道」——包括
`setsid` 逃逸出进程组、但没关 fd 的孙进程。**不按环境变量、不按进程名匹配**，
清空 env 的逃逸进程同样能被找到；也不会误杀无关进程/其它并发调用。

### 3.2 算法（`tests/sp_run.py:148-227`）

1. `Popen` 之后立刻取本次 stdout/stderr 的 pipe inode 集合
   （`_pipe_inodes`，`:152-167`；stdin 不进集合——读端被持有不会阻塞我们等 EOF）。
2. 超时路径：`killpg(SIGKILL)` 之后、`communicate(DRAIN)` 之前调
   `_kill_escaped_pipe_holders(inodes)`（`:278`）；二次 `communicate` 再超时则
   再扫一轮（`:284`）后放弃读管道。
3. 扫描：`/proc/<pid>/fd/*` 的 readlink 是 `pipe:[<ino>]` 且 inode 命中 →
   `SIGKILL`（排除自身 pid）。**最多 3 轮**（`_ESCAPED_KILL_ROUNDS=3`），
   每轮后 `sleep(0.05)` 捕获「扫描期间 fork」的竞态，全程有界（`:216-226`）。

### 3.3 改前/改后实测（同一场景）

场景：直接子进程 `setsid sh -c "sleep 30 # <marker>"`（逃逸+持管道）后立刻退出；
`timeout=1.0`。旧实现取 `e1757b3c` 的文件（`/tmp/spguard2/oldrepo/`），新实现取本分支：

```text
== 改前（e1757b3c 的 run_win_tests._sp_run，仅 killpg） ==
OLD runner._sp_run: rc=124 timed_out=True stderr='timeout' elapsed=6.01s escaped_alive=True  pgrep='<pid> sh -c sleep 30 # <marker>'
== 改后（run_win_tests 薄包装 → sp_run.py 管道 inode 清扫） ==
NEW runner._sp_run: rc=124 timed_out=True stderr='timeout' elapsed=1.08s escaped_alive=False pgrep=''
== 共享 sp_run.run 直接调用对照 ==
OLD sp_run.run: rc=124 timed_out=True elapsed=6.01s escaped_alive=True
NEW sp_run.run: rc=124 timed_out=True elapsed=1.09s escaped_alive=False
```

两个收益：① 逃逸进程不再泄漏；② 收尾从 `timeout+DRAIN`（6.01 s）降到
`timeout + ~0.1 s`（1.08 s），挂死门禁的最坏等待时间更短。

### 3.4 安全边界（诚实说明）

* **只杀「仍持有本次 stdout/stderr 管道」的进程**。逃逸后把 stdio 重定向到
  `/dev/null` 的进程不在此列——它不会阻塞我们等 EOF，不是挂死来源；本模块
  不负责「清理用户程序的后台进程」这件事（自检 F1 把这条边界钉成可复跑判据）。
* **非 Linux / 无 `/proc`**：跳过清扫，退回 v5.65.2 的「killpg + 有界收尾」行为。
* **Windows 分支未改**（`taskkill /F /T`）；仓库测试实际跑 Linux+wine。
* 清扫用 `SIGKILL`，不尝试优雅终止；与 `killpg` 同一语义等级。
* 只排除自身 pid；扫描期间被 fork 的进程由 3 轮重扫兜底，极端情况下（持续
  无限 fork）由轮数上限保证有界，之后仍走「关管道 + rc=124」的既有兜底。

## 4. 自检证据（`tests/sp_run_selfcheck.py`）

命令：`python3 tests/sp_run_selfcheck.py` → **`SELFTEST: PASS`**（21 项全过；
原始逐项输出 `/tmp/spguard2/selfcheck2.log`）。

| 组 | 项 | 结果 |
|---|---|---|
| A 语义等价（与 `subprocess.run` 逐字段） | A1–A6：text/bytes/rc/`check=`/`input=`/不捕获 stdout | 6/6 PASS |
| B 同组孙进程持管道 | B1 改前裸 `subprocess.run` 无 timeout 被 8 s 硬上限杀掉；B2 改后 2.02 s 返回 rc=124；B3 有界；B4 无残留 | 4/4 PASS |
| C setsid 逃逸 | C1 有界 rc=124；C2 收敛 1.08 s ≤ timeout+drain+3 s；C3 标记入 stderr；C5 stdout 归一可切片；**C4 逃逸进程已被清扫（pgrep 无命中）** | 5/5 PASS |
| D bytes 模式 | D1 标记是 bytes；D2 stdout 归一到空字节 | 2/2 PASS |
| E 负向（本轮新增） | E1 超时调用仍 rc=124；**E2 无关独立进程存活**；**E3 并发 sp_run 调用子进程 rc=0 不被误杀** | 3/3 PASS |
| F 边界（本轮新增） | F1 逃逸且**不持本次管道**的孙进程不在清扫范围（survived=True；不误杀伤实际 daemonize 语义） | 1/1 PASS |

C4 的口径变化（本轮唯一「自检判据」变化，方向是**更严**）：

```diff
-check("C4 逃逸进程已清理（文档边界：sp_run 不负责杀 setsid 逃逸进程）",
-      _pgrep(marker) is False, "was_leaked=%r（已 pkill）" % leaked)
+check("C4 逃逸孙进程已被 sp_run 清扫（按管道 inode SIGKILL，pgrep 无命中）",
+      leaked is False, "was_leaked_before=%r" % (leaked,))
```

旧版是「先 `pkill` 再断言无残留」，**永远 PASS**，不构成对实现的约束；
新版在 `pkill` 之前断言，实现回退会立刻红。

## 5. 全量 win 套件实跑（本分支 HEAD，发布编译器 aad8e838）

**（实跑中，完成后回填完整计数、逐段表与 FAIL 归因；原始日志 `/tmp/spguard2/win_full.log`）**

## 6. 轻门禁

| 检查 | 命令 | 结果 |
|---|---|---|
| 文档门禁 | `python3 tools/dev/check_docs.py` | **PASS**（844 个 Markdown；索引完整/版本同源） |
| 夹具门禁 | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **PASS**（RATCHET 108 ≤ 108，无新增） |
| 语法 | `python3 -c "import ast; …parse 三文件"` | PASS |
| 本地实现删除 | `grep -n "_sp_kill_group\|_SP_REAP_GRACE" tests/run_win_tests.py` | 0 命中 |
| 统一入口 | `grep -c "def _sp_run" tests/run_win_tests.py` | 1（薄包装） |

## 7. 未覆盖 / 风险 / 合并注意

1. **与 binrec-dp（task-27）的并行改动**：`wt-binrec-dp` 的 `f575940d` 也在
   `tests/run_win_tests.py` 新增 `case_binrec_dp()` 与 main 里的调用点，位置在
   本分支改动（顶部 imports/`_sp_run`）之后，预期 git 可自动合并；若冲突，
   两处都应保留。**本分支基线 `e1757b3c` 不含 binrec-dp**，合并后需在集成树
   重跑 `sp_run_selfcheck` + win 套件轻段。
2. **RELEASE 已知问题 1/2 可结案**（建议 v5.66 版本条目写清）：
   - 1 的余留边界只剩「逃逸且不持本次管道的进程不杀」（文档化、非挂死来源）；
   - 2 已由本分支统一（`_sp_run` 薄包装 → `sp_run.run`）。
3. 未跑/未证：真 Windows 机（历史同口径）；Windows `taskkill` 分支；非 Linux
   平台的逃逸清扫（无 `/proc`，跳过）。
4. `gate_all` 未在本分支全量重跑（约 47 min，且 `qlmc_test`/`elf_diff`/`gfx_test`
   的 sp_run 调用在**正常路径**只多两次 `fstat`，超时路径才走清扫）；由 lead
   在集成树跑 gate_all 做最终判定。

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-spguard2
python3 tests/sp_run_selfcheck.py                 # SELFTEST: PASS（21 项）
python3 -c "import ast;[ast.parse(open(p).read()) for p in
  ('tests/sp_run.py','tests/sp_run_selfcheck.py','tests/run_win_tests.py')]"
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108

# 全量 win 套件（约 43–78 min，硬上限 5400 s；需要 build/qlmc.exe）
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe    # md5 aad8e838
timeout 5400 python3 -u tests/run_win_tests.py | tee /tmp/spguard2/win_full.log
```
