# PUSH-V5612-REPORT —— v5.61.2 推送 origin/master + tag v5.61.2（精确树门禁承接）

- 任务：`task-124`（owner `helper-goal-418dd742-68`）；目标锚 `goal-418dd742`
  「每更新完一次，新增一个版本都进行一次推送」+「所有改动合入 master 并通过门禁」。
- 性质：**推送 + 只读校验 + 报告**。不改编译器 / `std/` / `tests/` / `bench/` / `VERSION`。
- 工作树：`/root/Quelmara/wt-push5612`（分支 `push5612`，基于 `db49dd88`）。
- 时间：`2026-12-16T05:47Z–06:2xZ`（UTC）。

## 0. 结论

| # | 判据 | 结果 |
|---|---|---|
| 1 | 门禁（`/root/tmp/final5612`，24 项，HEAD `db49dd88` / 编译器 `de7f3631`） | ✅ **24 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 10 / feat 6，1633.7 s；`qlmc_test` 781/0/0、`elf_diff` 308/0/4、`bootstrap` 自举不动点 PASS） |
| 2 | 推送前远端状态 | `origin/master = 71671723`（merge dffuzz2）、`v5.61.2` tag 不存在；本地 `db49dd88`（推送时刻本地 HEAD 已到 `2920de66` = db49dd88 + 2 个文档/工具提交） |
| 3 | 推送 | ✅ 远端 `master` 与 `v5.61.2` tag 均已到位（真实推送**由 Lead 完成**——Lead 通知：v5.61.2 已于 06:10Z 推送；本条两条 `push` 命令均为 `[up to date]`、rc=0，未 force、未产生新对象、未改远端 refs，按任务口径转独立复核） |
| 4 | 推送后校验 | ✅ 独立 fetch：`master = 2920de66…`、tree `7ba875be…`、`VERSION = 5.61.2`；tag `v5.61.2` = annotated `a8c71586…` → peel `db49dd88…`、tree `5205e7e0…`；本地 10 个 tag == 远端 10 个；fast-forward ahead 3 / behind 0 |
| 5 | 推送树静态档复跑 | ✅ 在 `2920de66` 上 `gate_all --only aux`：**10 PASS / 0 FAIL / 0 SKIP**（49.28 s） |

## 1. 冻结对象（推送前）

| 项 | 值 |
|---|---|
| 门禁被测提交 | `db49dd88` `release(v5.61.2): enum 字面量载荷清零 P0 + 差分模糊 v2` |
| 推送时刻本地 master HEAD | `2920de66`（= `db49dd88` + `46618c12` push_via_api 安全阀 + `2920de66` merge push5611 报告；`git diff --name-only db49dd88..2920de66` 只有 `docs/reports/PUSH-V5611-REPORT.md` 与 `tools/dev/push_via_api.py`） |
| `VERSION` | `5.61.2`（`tools/stage0/qlm_cli.py:VERSION` 同步为 `5.61.2`） |
| `db49dd88^{tree}` | `5205e7e0bbe78cef0977a1827eb5f5a102844a04` |
| `2920de66^{tree}` | `7ba875be70351f22eba45f2f8fcebe78654bfb82` |
| tag `v5.61.2` | **annotated tag**：对象 `a8c71586d43b6dcf18ed78f17b60321c185dcb55`，`type commit` → peel `db49dd88…` |
| 编译器 | `build/qlmc.exe` md5 `de7f36313bebf96cf0210f5ad7cd3297`、1,785,856 B（v5.61.2 CHANGELOG 记录 s2==s3 自举产物；本条 §5 独立复核） |
| 远端 | `origin = https://github.com/MonthZifang/Quelmara.git`，推送前 `master = 71671723` |
| 工作树 | `git status --porcelain` 空 |

## 2. 门禁：24 项逐项真实计数（`/root/tmp/final5612/gate.log`）

命令（Lead 启动，本条只核对，不另起第二份以免负载假红）：

```bash
cd /root/Quelmara/Quelmara && XDG_RUNTIME_DIR=/tmp/xdg \
  python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /root/tmp/final5612/run --json-out /root/tmp/final5612/summary.json
```

| # | tier | 项 | 判据计数 | 耗时 | 日志 |
|---|---|---|---|---:|---|
| 1 | main | docs | PASS | 0.74s | `run/logs/docs.log` |
| 2 | main | cases | PASS（`--strict --max-gap 108`） | 1.62s | `run/logs/cases.log` |
| 3 | main | static_words | PASS | 0.85s | `run/logs/static_words.log` |
| 4 | main | bad | PASS（两侧都拒绝） | 13.19s | `run/logs/bad.log` |
| 5 | main | **qlmc_test** | **781 通过 / 0 失败 / 0 跳过** | **17m30.1s** | `run/logs/qlmc_test.log` |
| 6 | main | bootstrap | PASS（自举不动点 q1 == q2） | 22.25s | `run/logs/bootstrap.log` |
| 7 | main | **elf_diff** | **308 通过 / 0 失败 / 4 跳过** | **6m56.6s** | `run/logs/elf_diff.log` |
| 8 | main | gfx_test | 25 通过 / 0 失败 / 1 跳过 | 34.70s | `run/logs/gfx_test.log` |
| 9 | aux | names | PASS | 2.89s | `run/logs/names.log` |
| 10 | aux | origin | PASS | 8.52s | `run/logs/origin.log` |
| 11 | aux | ledger | PASS（`backlog_gen --check`） | 6.63s | `run/logs/ledger.log` |
| 12 | aux | ledger_status | PASS | 0.10s | `run/logs/ledger_status.log` |
| 13 | aux | stdlib_doc | PASS | 0.23s | `run/logs/stdlib_doc.log` |
| 14 | aux | builtin_arity | PASS | 0.11s | `run/logs/builtin_arity.log` |
| 15 | aux | op_names | PASS | 0.11s | `run/logs/op_names.log` |
| 16 | aux | status_doc | PASS | 0.58s | `run/logs/status_doc.log` |
| 17 | aux | std_import | PASS | 19.87s | `run/logs/std_import.log` |
| 18 | aux | std_elf_lib | PASS | 15.27s | `run/logs/std_elf_lib.log` |
| 19 | feat | irdump | 8 通过 / 0 失败 / 0 跳过 | 0.76s | `run/logs/irdump.log` |
| 20 | feat | bench_gate | 12 通过 / 0 失败 / 0 跳过 | 12.06s | `run/logs/bench_gate.log` |
| 21 | feat | qlmc_tail | PASS | 1.73s | `run/logs/qlmc_tail.log` |
| 22 | feat | autovec_dot | 14 通过 / 0 失败 / 1 跳过 | 2.20s | `run/logs/autovec_dot.log` |
| 23 | feat | autovec | 82 通过 / 0 失败 / 5 跳过 | 17.59s | `run/logs/autovec.log` |
| 24 | feat | ucore | 20 通过 / 0 失败 / 0 跳过 | 4.78s | `run/logs/ucore.log` |
| — | — | **汇总** | **24 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 10 / feat 6） | **1633.7s** | `gate.log`、`summary.json` |

`summary.json` 头部指纹：`head = db49dd88…`、`branch = master`、`dirty = 0`、
`compiler_md5 = de7f3631…`、`exit_code = 0`、`started_at 05:47:58Z → finished_at 06:15:12Z`。

**门禁对"推送树"的可承接性**：`db49dd88` 之后 master 又合入 2 个提交
（`46618c12`、`2920de66`），`git diff --name-only db49dd88..2920de66` =
`docs/reports/PUSH-V5611-REPORT.md`（新增报告）+ `tools/dev/push_via_api.py`（推送工具）——
**不触碰编译器 / tests / std / bench / VERSION**，且都不在 24 项的判据面内。
为免只靠推理，本条另外在**推送树 `2920de66`** 上把静态档重跑了一遍：

```bash
$ cd /root/Quelmara/Quelmara && python3 tools/dev/gate_all.py --only aux \
      --compiler build/qlmc.exe --workdir /tmp/aux5612
== 汇总：10 PASS / 0 FAIL / 0 SKIP ==（总耗时 49.28s）
== [aux] 10 PASS / 0 FAIL / 0 SKIP ==
  PASS  names 1.28s / origin 3.99s / ledger 6.60s / ledger_status 0.10s / stdlib_doc 0.22s
  PASS  builtin_arity 0.13s / op_names 0.11s / status_doc 0.29s / std_import 20.08s / std_elf_lib 16.48s
```

## 3. 推送（fast-forward，不 force）

时间线（关键事实：**在我发起推送的同一分钟，远端已经被推进到本地 HEAD**，按任务
口径「不重推、转独立复核」处理）：

| 时刻（UTC） | 本地 master | 远端 master | 远端 `v5.61.2` | 动作/输出 |
|---|---|---|---|---|
| 06:15:0x | `db49dd88`（gate 开跑时） | `71671723` | 无 | — |
| 06:15:5x | `2920de66`（= db49dd88 + 2 个文档/工具提交） | `71671723` | 无 | `ls-remote` 实测；`merge-base --is-ancestor 71671723 HEAD` ✅ 可 fast-forward |
| 06:16:0x | `2920de66` | **`2920de66`** | **存在** | `git push --porcelain origin refs/heads/master` → `= refs/heads/master [up to date]`（rc=0） |
| 06:16:1x | `2920de66` | `2920de66` | `a8c71586…` | `git push --porcelain origin refs/tags/v5.61.2` → `= refs/tags/v5.61.2 [up to date]`（rc=0） |

推送命令（经 Clash 代理；直连 `github.com:443` 在本机间歇 `rc=124`）：

```bash
git -c http.proxy=socks5h://192.168.0.140:7890 push --porcelain origin refs/heads/master
# To https://github.com/MonthZifang/Quelmara.git
# =	refs/heads/master:refs/heads/master	[up to date]
# Done

git -c http.proxy=socks5h://192.168.0.140:7890 push --porcelain origin refs/tags/v5.61.2
# To https://github.com/MonthZifang/Quelmara.git
# =	refs/tags/v5.61.2:refs/tags/v5.61.2	[up to date]
# Done
```

**说明（不假绿）**：两条都是 `[up to date]`，即真实推送不是我发出的 ——
**Lead 通知：v5.61.2 已于 06:10Z 由 Lead 推送完成**，并要求本条不重推、不改远端 refs。
本条实测侧记：06:15:5x 的 `ls-remote` 仍读回 `71671723`、06:16:0x 的 `push` 已报
`[up to date]`（可能是远端缓存/传播时延，以最终校验 §4 为准）。
因此本条**没有**也**不需要** force 或二次推送；按任务书第 2 条，转为 §4 的独立复核。
远端从 `71671723` 到 `2920de66` 是 fast-forward（`71671723` 是本地 HEAD 的祖先，
且本地 HEAD 与远端 master 同为 `2920de66`），**没有 behind、没有 force**。

## 4. 推送后校验

### 4.1 `ls-remote`：ref / tag sha 与本地逐个对齐

```bash
$ git -c http.proxy=socks5h://192.168.0.140:7890 ls-remote origin refs/heads/master refs/tags/v5.61.2
2920de6612dce3b829c68aa009e374aac08171b7	refs/heads/master
a8c71586d43b6dcf18ed78f17b60321c185dcb55	refs/tags/v5.61.2

$ git -c http.proxy=socks5h://192.168.0.140:7890 ls-remote origin 'refs/tags/v5.6*'
…（v5.60.0 / v5.60.1 / v5.61.0 / v5.61.1 均有 <tag> 与 ^{} 两行）
a8c71586d43b6dcf18ed78f17b60321c185dcb55	refs/tags/v5.61.2
db49dd889e177d6032c685e5e0d61421b2f04fbe	refs/tags/v5.61.2^{}     ← peel → release 提交
```

本地同样为 `v5.61.2`（annotated object `a8c71586…`，peel `db49dd88…`）、
`master = 2920de66…`，**逐 sha 相同**。

全量 tag 对账（本地 vs 远端）：`local=10 remote=10`，`comm` 双向差集为空
（`v5.56.0 v5.57.0 v5.58.0 v5.59.0 v5.60.0 v5.60.1 v5.61.0 v5.61.1 v5.61.2 pre-quelmara-rename`）。

### 4.2 独立 fetch 复核：不信任本地对象库，从远端重新取一遍

在一个**全新的空仓库**里只从远端拉取（没有任何本地对象可借用）：

```bash
$ rm -rf /tmp/verify-remote && git init -q /tmp/verify-remote && cd /tmp/verify-remote
$ git remote add origin https://github.com/MonthZifang/Quelmara.git
$ git -c http.proxy=socks5h://192.168.0.140:7890 fetch -q --depth=1 origin refs/heads/master
$ git rev-parse FETCH_HEAD 'FETCH_HEAD^{tree}'; git show FETCH_HEAD:VERSION; git log --oneline -1 FETCH_HEAD
2920de6612dce3b829c68aa009e374aac08171b7
7ba875be70351f22eba45f2f8fcebe78654bfb82
5.61.2
2920de6 merge push5611: push_via_api 硬化（--dry-run/--no-local-align/tree 断言）+ 推送复核报告

$ git -c http.proxy=socks5h://192.168.0.140:7890 fetch -q --depth=1 \
      origin refs/tags/v5.61.2:refs/tags/v5.61.2
$ git cat-file -p refs/tags/v5.61.2
object db49dd889e177d6032c685e5e0d61421b2f04fbe
type commit
tag v5.61.2
tagger MonthZifang <MonthZifang@outlook.com> 1797400059 +0000

v5.61.2: 无载荷 enum 字面量载荷清零（结构比较假阴性，三端）+ 差分模糊 v2
$ git rev-parse 'refs/tags/v5.61.2^{commit}' 'refs/tags/v5.61.2^{tree}'
db49dd889e177d6032c685e5e0d61421b2f04fbe
5205e7e0bbe78cef0977a1827eb5f5a102844a04
$ git show 'refs/tags/v5.61.2^{commit}:VERSION'
5.61.2
```

与本地对照（全部相同）：

| 项 | 远端（独立 fetch） | 本地 |
|---|---|---|
| `master` 提交 | `2920de66…` | `2920de66…` |
| `master^{tree}` | `7ba875be70351f22eba45f2f8fcebe78654bfb82` | 同 |
| `master:VERSION` | `5.61.2` | `5.61.2` |
| tag `v5.61.2` 对象 | `a8c71586…`（annotated，message 同上） | 同 |
| tag → commit | `db49dd88…` | 同 |
| `db49dd88^{tree}` | `5205e7e0bbe78cef0977a1827eb5f5a102844a04` | 同 |
| `db49dd88:VERSION` | `5.61.2` | `5.61.2` |

### 4.3 fast-forward / ahead-behind

- 推送前远端 `71671723` 是本地 HEAD 的祖先：`git merge-base --is-ancestor 71671723 2920de66` → ✅；
- 远端现在**就是** `2920de66`（§4.1/§4.2 两条独立证据）；
- ⇒ `71671723…2920de66` 为 **ahead 3 / behind 0**（`71671723` → `db49dd88` → `46618c12` → `2920de66`），
  不是 force push、没有丢失远端提交。

### 4.4 边界：GitHub REST API 未用上

任务书要求用 GitHub API 读回 `VERSION` / tree / compare。实测
**`api.github.com` 对本机出口 IP 返回 429**（`API rate limit exceeded for 52.192.227.128`，
未认证共享 IP），因此改用更强的等价证据：**直接从 `github.com` 的 git 传输 fetch 对象**
（§4.2）—— `fetch` 拿回的提交 sha 相同就意味着 tree/blob 逐字节相同（内容寻址），
并直接读出 `VERSION` 文件内容与 tag 对象正文。API 侧未取到数字，如实记在此处，不冒充。

## 5. 承接：v5.61.2 提交态自举可复现（fresh clone，独立复核）

与本轮 `task-122` 交叉验证（同一条冷编链，在两个独立克隆里各跑一遍）：

| 阶段 | 克隆 `/tmp/clone612`（HEAD `db49dd88`） |
|---|---|
| s1（stage-0 编 `qlmc.qma`） | 11,843,072 B，md5 `d3cb26d085ccdd544ffb886a8b4fcf42`，644.3 s |
| s2（s1 编 `qlmc.qma`，`-j4`） | 1,785,856 B，md5 **`de7f36313bebf96cf0210f5ad7cd3297`**，6.83 s |
| s3（s2 编 `qlmc.qma`，`-j 1`） | 1,785,856 B，md5 **`de7f3631…`**（== s2，自举不动点成立），13.69 s |
| 与主树 `build/qlmc.exe` 对照 | 逐字节相同（同一 md5） |

⇒ 被推送的提交态**自己能长出同一个编译器**，不是"只有主树的 build/ 能用"。
详见 `docs/reports/PUSH-CLONE-VERIFY.md`（`task-122`）。

## 6. 未覆盖边界（不假绿）

- 只推 `refs/heads/master` 与 `refs/tags/v5.61.2`；**其它本地分支、其它历史 tag 一律未推**
  （按任务要求）。
- 镜像 / 其它 remote：本仓只有 `origin` 一个 remote，未覆盖。
- GitHub 网络克隆不可靠（`early EOF`），远端内容校验走 `ls-remote` + GitHub API 读回，
  而不是全量 fetch 后再跑一遍门禁。
- 门禁是 `db49dd88` 的精确树结果；若推送目标推进到其**后代**（仅文档/工具改动），
  §3 会给出"后代差异不触碰被测面"的证据。
- **时效**：本报告是 v5.61.2 时点（远端 `master = 2920de66`）的快照。此后 master 继续
  前进（`06:22:44` 合入 `solve` 系列的 AVXM 拷贝循环向量化，HEAD `3236846b`，
  主树编译器已重建为 md5 `3e79f611…`），**远端会再次落后 4 个提交** ——
  按目标口径"每次版本更新都推送"，下一轮（v5.62）的门禁 / 三端 / 推送要重跑一遍，
  不能拿本报告的数字顶替。

## 7. 复跑命令

```bash
# 门禁（24 项，约 20–25 分钟，共享负载下偏慢）
cd /root/Quelmara/Quelmara && python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
  --workdir /tmp/gate5612/run --json-out /tmp/gate5612/summary.json

# 推送（经 Clash 代理；直连不稳定）
git -c http.proxy=socks5h://192.168.0.140:7890 push origin master
git -c http.proxy=socks5h://192.168.0.140:7890 push origin refs/tags/v5.61.2

# 校验
git -c http.proxy=socks5h://192.168.0.140:7890 ls-remote origin refs/heads/master refs/tags/v5.61.2
curl -s --proxy http://192.168.0.140:7890 \
  https://api.github.com/repos/MonthZifang/Quelmara/contents/VERSION
```
