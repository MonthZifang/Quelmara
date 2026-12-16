# PUSH-V5611-REPORT —— v5.61.1 推送复核 + 精确树 24 项门禁证书 + 推送工具硬化

- 任务：task-121（helper-goal-418dd742-67）；目标锚 `goal-418dd742`
  「每更新完一次，新增一个版本都进行一次推送」+「所有改动合入 master 并通过门禁」。
- 性质：**只读复核 + 一份报告 + 一个工具硬化 commit**。不重推、不改远端 ref、
  不改 `VERSION` / `bootstrap/` / `std/` / `tests/` / 本地历史。
- 独立 worktree：`/root/Quelmara/wt-push5611`（分支 `push5611`，基于 `a6e62245`）。

## 0. 结论（先看这里）

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 1 | v5.61.1 推送（Lead 执行） | **已在远端**：master `a6e62245`（`7c22a38a..a6e62245`，1072 个提交的**完整历史**，不是快照） | §1.2 |
| 2 | 远端完整性独立复核 | 远端 tree sha `fbad8cb…` == 本地 `HEAD^{tree}`；远端 `VERSION` 内容为 `5.61.1`；8 个版本 tag 的 tag 对象 sha 与本地逐一相同；仅 master 一个分支 | §1.3 |
| 3 | **精确树 24 项门禁证书** | **24/24 通过**（main 8 / aux 10 / feat 6；总耗时 16m37.6s；编译器 md5 `0a3e920a`；worktree `dirty=0`） | §2 |
| 4 | 推送工具硬化 | `tools/dev/push_via_api.py` 新增 `--dry-run` / `--no-local-align`，并记录 socks5h 直推通道（快照工具降为备选） | §3 |

**一句话**：Lead 于 2026-12-16T05:38Z 把本地 v5.61.1 以**快进**方式推上 origin/master
（完整 1072 提交 + 8 个版本 tag，远端 v5.23–v5.54 历史保留）；本报告独立复核了推送后的
远端指纹，并在**推送 commit 的同一 SHA** 上跑出 24 项门禁全绿（含 `qlmc_test`、
自举不动点 `q1 == q2 == build/qlmc.exe`、`elf_diff`、`gfx_test`），为该推送留下精确树证书。
复核期间远端已被 Lead 继续推进（见 §4 时间线），后续 HEAD 不在本条范围。

## 1. 推送事实与独立复核

### 1.1 推送前（2026-12-16T05:28Z 实测）

| 项 | 值 |
|---|---|
| 远端 master | `7c22a38a`（v5.54.0，`2026-12-14T04:45:13Z`） |
| 本地 master（= 推送 commit） | `a6e62245320907bf70e2d46b2b88c34eaa67e5e8`（v5.61.1，tag `v5.61.1` 指向它） |
| 本地树 sha | `fbad8cbce39ffb5758298c42685ec0773d478eb8` |
| 领先提交数 | 1072（`git rev-list --count 7c22a38a..HEAD`），落后 0 |
| 变更文件数 | 315（`git diff --name-only 7c22a38a HEAD`） |
| 本地 tag | `v5.56.0 v5.57.0 v5.58.0 v5.59.0 v5.60.0 v5.60.1 v5.61.0 v5.61.1`（全部为 master 祖先）+ `pre-quelmara-rename` |

直连 `git push` / `git ls-remote` 超时（此前结论是"代理只放行 api.github.com"）；
实测 **Clash mixed-port 的 socks5h 通道能直通 github.com:443**，
`git -c http.proxy=socks5h://<proxy>:<port> ls-remote origin` 正常，`push --dry-run`
给出干净的快进 `7c22a38a..a6e62245 master -> master`（无 force）。
本地 master 已把远端 `7c22a38a` 合入为祖先（merge `a6e62245`），
所以这次推送是**历史补齐**而不是快照覆盖。

### 1.2 推送（Lead 执行）

Lead 于 **2026-12-16T05:38Z** 完成推送（含分块推送后清理临时 ref），本报告不重推。
GitHub API 侧旁证：仓库 `pushed_at = 2026-12-16T05:39:30Z`。

### 1.3 推送后复核（2026-12-16T05:39:43Z / 05:47:15Z 两次独立读数）

```text
$ git -c http.proxy=socks5h://<proxy>:<port> ls-remote origin refs/heads/master
a6e62245…  refs/heads/master          # 第一次读数（05:39:43Z）

$ gh api repos/MonthZifang/Quelmara/commits/master
sha   = a6e62245…（date 2026-12-16T05:18:07Z）
tree  = fbad8cbce39ffb5758298c42685ec0773d478eb8   # == 本地 HEAD^{tree}
parents = [47785dce…, 7c22a38a…]                    # 远端 v5.54 历史保留

$ gh api repos/MonthZifang/Quelmara/compare/7c22a38a...a6e62245
status = ahead，ahead_by = 1072，behind_by = 0，total_commits = 1072   # 完整历史
```

- 远端 `contents/VERSION?ref=master` 读回 `5.61.1`；
- 远端 tag 对象 sha 与本地逐一相同：`v5.56.0 bdbf4a1d…`、`v5.57.0 514a041c…`、
  `v5.58.0 b01cab88…`、`v5.59.0 9ba14cde…`、`v5.60.0 1c952193…`、`v5.60.1 9fcce54c…`、
  `v5.61.0 69cb49f0…`、`v5.61.1 24d450d1…`（另 `pre-quelmara-rename ca3cc93f…` 原本就在）；
- 远端只有 `master` 一个分支（未推开发分支，符合"推送 master"口径）。

## 2. 精确树 24 项门禁证书

### 2.1 冻结对象与环境

| 项 | 值 |
|---|---|
| worktree | `/root/Quelmara/wt-push5611`（分支 `push5611`，HEAD = **`a6e62245`**，与推送 commit 同一 SHA；不占主树，避开并行 agent 的重建/改动） |
| 工作树状态 | 开跑 `git status --porcelain` 为空（JSON `dirty=0`；门禁产物都在 `build/`、`/tmp`，已 gitignore） |
| 编译器 | `build/qlmc.exe`，1,785,344 B，md5 `0a3e920a264520083c174bac3a8f9b7f` |
| 编译器来源 | 与主树 `build/qlmc.exe` 同一 md5；`bootstrap` 项实测 `md5(q1) == md5(q2) == 0a3e920a` ⇒ 它是 HEAD 源码的**自举不动点**，不是来历不明的旧编译器 |
| 宿主 / 工具 | Linux x86_64 24 核；Python 3.14.4；wine-10.0；Xvfb；qemu 不参与本档 |
| 负载 | 同机有其它 agent 的 fuzz/bench/门禁并发（loadavg 约 4–8）；本档判据全是 stdout/rc/字节/计数，**计时不做判定** |
| 原始日志 | `/tmp/push5611/run/logs/`（24 个逐项日志）；汇总是 `/tmp/push5611/summary.json` |

### 2.2 命令

```bash
cd /root/Quelmara/wt-push5611
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # md5 0a3e920a
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/push5611/run --json-out /tmp/push5611/summary.json
```

### 2.3 逐项结果（脚本原始汇总行：`24 PASS / 0 FAIL / 0 SKIP`，总耗时 16m37.6s）

| # | 层 | 门禁 | 结果 | 子项计数 | 耗时 |
|---|---|---|---|---|---|
| 1 | main | docs | PASS | 799 个 Markdown 全绿 | 1.31s |
| 2 | main | cases | PASS | 棘轮 108 未新增 | 1.72s |
| 3 | main | static_words | PASS | — | 0.83s |
| 4 | main | bad | PASS | 两侧同文拒绝 | 7.30s |
| 5 | main | qlmc_test | PASS | **779 通过 / 0 失败 / 0 跳过** | 9m10.8s |
| 6 | main | bootstrap | PASS | **q1 == q2 == build/qlmc.exe**（md5 `0a3e920a`） | 11.19s |
| 7 | main | elf_diff | PASS | **307 通过 / 0 失败 / 4 跳过**（311/311 计入；4 跳过全是"两侧都编不出 ELF 的 `@ffi` 用例"，环境/后端边界，非失败） | 5m19.6s |
| 8 | main | gfx_test | PASS | **25 通过 / 0 失败 / 1 跳过**（跳过项是 `[2b]` wine 无显示设备无法复现，既有诚实边界） | 26.64s |
| 9 | aux | names | PASS | — | 1.96s |
| 10 | aux | origin | PASS | — | 3.40s |
| 11 | aux | ledger | PASS | `backlog_gen --check` 一致 | 6.09s |
| 12 | aux | ledger_status | PASS | 台账五元组 | 0.10s |
| 13 | aux | stdlib_doc | PASS | — | 0.40s |
| 14 | aux | builtin_arity | PASS | — | 0.12s |
| 15 | aux | op_names | PASS | — | 0.11s |
| 16 | aux | status_doc | PASS | 06-status 机器区块无漂移 | 0.30s |
| 17 | aux | std_import | PASS | — | 18.28s |
| 18 | aux | std_elf_lib | PASS | 棘轮 13 未新增 | 13.33s |
| 19 | feat | irdump | PASS | 8 通过 | 0.47s |
| 20 | feat | bench_gate | PASS | 12 通过（假绿必须被抓） | 12.36s |
| 21 | feat | qlmc_tail | PASS | 尾递归/RET0/百万深度 | 1.40s |
| 22 | feat | autovec_dot | PASS | 14 通过 / 1 跳过 | 1.99s |
| 23 | feat | autovec | PASS | 82 通过 / 5 跳过（v1/v2/v3 端到端） | 13.86s |
| 24 | feat | ucore | PASS | 20 个 default/`--serial` × elf/win 组合 | 3.93s |

口径：默认 24 项（8 main + 10 aux + 6 feat），**不改判据、不跳过、不假绿**；
跳过项都带原始原因（见上表），不是被隐藏的失败。

## 3. 推送工具硬化（`tools/dev/push_via_api.py`）

**问题**：这是个"直连 git 不通时的 Git Data API 快照通道"。它推送后默认执行
`git update-ref refs/heads/master <快照提交>` —— 在本地 master 已有 1000+ 条详细提交
（当前就是 1072 条）的情况下，这会把本地 master **换成单亲快照提交**，等于把详细历史
从 master 上摘掉（对象还在，但分支指向变了）。在 master 正被主工作树检出的场景里，
这个 update-ref 还会直接失败。

**改动**：

1. `--dry-run`：只做 GET 与本地统计，打印"远端已有 blob / 待上传 / 本地树 / 提交消息"，
   不 POST、不 PATCH、不动本地 ref。实测（锚点 `a6e62245`、远端 `7c22a38a`）：
   远端已有 blob 2339 个、本地文件 2591 个、待上传/更新 blob 315 个、
   计划快照 tree = `fbad8cb{\ldots}`（== 本地树，dry-run 可验证不变式）。
2. `--no-local-align`：推完**不**改本地 ref（保留旧默认行为以兼容旧工作流，
   但文档写明"本地 master 有详细历史或正被检出时必须加"）。
3. 推送后自动 `GET /git/commits/<新 sha>` 断言 `tree.sha == 本地 HEAD^{tree}`，
   不一致返回 rc=2，不把"上传成功"误当"内容一致"。
4. docstring 记录 **2026-12-16 复核**：优先用 socks5h 直推完整历史
   （`git -c http.proxy=socks5h://<host>:<port> push origin master`），
   快照工具降为 socks5h/直连都不通时的备选。

`--help` 与 `python3 -m py_compile` 均通过；本 commit 不含 `VERSION`/历史/远端改动。

## 4. 未覆盖边界与时间线（不假绿）

1. **远端已继续前进**：05:39:43Z 复核时 master = `a6e62245`；05:47:15Z 再读数时
   远端已是 `71671723`（Lead 随后合入 dffuzz2 并推送），本地 master 到 `db49dd88`
   （v5.61.2 发布提交）。本报告的锚点是**已推送的 v5.61.1 commit `a6e62245`**；
   `71671723`/`db49dd88` 改动了编译器源码（enum 载荷清零等），**需要它们自己的门禁**，
   不能继承本报告的 24/24。
2. **三端重项不重复跑**：`gate_all` 不含 `run_a64_gates` 十级、`run_win_tests.py`、
   `a64_exec_sweep`。同一棵树（`47785dce` 与 `a6e62245` 的 tree 都是 `fbad8cb`）
   的三端证据见 `docs/reports/THREE-END-MERGE-VERIFY.md`（A64 九级 9/9 + `a64_bss_align` 第 10 级、
   429 夹具执行级 DIFF=0、win 337 通过 / 0 失败 / 17 跳过）；本报告不重复、也不改写其数字。
3. **性能不重测**：76 项计时与产物结论见 `docs/reports/PERF-HEAD-AEF4BCB6.md`
   （相对审计基线三臂隔离中位 −0.8%，无确认 >3% 退化）。本轮只做门禁，不做计时。
4. **CI 未跑**：GitHub Actions 不在本机范围；`.github/workflows/ci.yml` 的正确性
   由既有 `GATES-SYNC`/`CI-A64` 报告承接。
5. **GitHub Release notes 未建**：只推了分支与 tag，没有创建 Release 页面。
6. **推送通道依赖本机代理**：socks5h 通道是环境能力（Clash mixed-port），
   仓库里只记录通用用法，不写死地址；`push_via_api.py` 仍是 API 备选通道。

## 5. 复跑命令

```bash
# 1) 远端指纹（经代理；不设代理时直连会超时）
cd /root/Quelmara/Quelmara
git -c http.proxy=socks5h://<proxy-host>:<mixed-port> ls-remote origin refs/heads/master 'refs/tags/*'
gh api repos/MonthZifang/Quelmara/commits/master --jq '{sha,tree:.commit.tree.sha}'
gh api 'repos/MonthZifang/Quelmara/compare/7c22a38a...a6e62245' --jq '{status,ahead_by,behind_by}'

# 2) 精确树门禁（在 a6e62245 的冻结检出上）
git worktree add --detach /tmp/wt-push5611 a6e62245
cd /tmp/wt-push5611 && cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe
md5sum build/qlmc.exe     # 期望 0a3e920a264520083c174bac3a8f9b7f
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
    --workdir /tmp/push5611/run --json-out /tmp/push5611/summary.json

# 3) 推送工具自检（不发写）
cd /root/Quelmara/wt-push5611
python3 tools/dev/push_via_api.py --dry-run --no-local-align
```
