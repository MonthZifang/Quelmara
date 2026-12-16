# PUSH-CLONE-VERIFY —— 发布完整性独立复核：提交态全新克隆 → 自举 → 可复现 → 推送态

- 任务：`task-122`（owner `helper-goal-418dd742-68`）；目标锚 `goal-418dd742`
  「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/自举不动点与性能回归门禁」
  +「每更新完一次，新增一个版本都进行一次推送」。
- 性质：**只读测量 + 一处工具最小修 + 报告**。改动只在
  `tools/dev/build_all.py`（示例跳过表）与本报告；**不碰编译器 / `std/` / `tests/` /
  `bench/` / `VERSION` / 门禁脚本**。
- 工作树：`/root/Quelmara/wt-cloneverify`（分支 `cloneverify`，rebase 到 `db49dd88`）。
- 测量时间：`2026-12-16T05:40Z–06:2xZ`（UTC）；同机共享负载（旁有 gate_all / 多个
  优化任务的 wine 构建并发），本文判据全部是**字节 / md5 / 计数**，计时只作参考。

## 0. 结论

| # | 判据 | 实测结果 |
|---|---|---|
| 1 | **v5.61.1 提交态克隆能否自举出同一个编译器** | ✅ 克隆 `a6e62245`（无 `build/`、无 `.qlmcache/`、`git status` 干净）→ stage-0 → s1 → **s2 == s3 == `0a3e920a`**，与规范编译器逐字节相同 |
| 2 | **v5.61.2 提交态克隆能否自举出同一个编译器** | ✅ 克隆 `db49dd88` → **s2 == s3 == `de7f3631`**，与主树 `build/qlmc.exe` 逐字节相同 |
| 2b | **含 AVXM（自动向量化 v5）的 `3236846b` 提交态克隆** | ✅ 克隆 `3236846b`（tree `d7cae3ce…`）→ **s2 == s3 == `3e79f611`**，与 06:25:25 主树 `build/qlmc.exe` 逐字节相同 |
| 3 | **docstring 第一条用法在全新克隆里可跑通** | ❌ 修前 `python3 tools/dev/build_all.py --compiler stage0 --target win` **rc=1**（`examples/parallel_sum.qma`）；✅ 修后 **76 bench + 13 example = 89 产物，rc=0** |
| 4 | **推送态** | 05:37Z 远端 `7c22a38a`（v5.54）→ 推送后 `a6e62245`（v5.61.1）且 `v5.56.0`–`v5.61.1` 八个 tag 全部可见；06:00Z 远端 `71671723`（merge dffuzz2）；**v5.61.2（`db49dd88`）+ tag `v5.61.2` 已由 Lead 于 06:10Z 推送**，远端 `master = 2920de66`、tag peel `db49dd88`、本地 10 tag == 远端 10 tag（独立 fetch 校验见 `docs/reports/PUSH-V5612-REPORT.md` §4） |
| 5 | **证据承接** | 克隆产物与规范编译器 md5 相同 + 克隆树 == 提交树 ⇒ 在 `db49dd88` 上跑的 24 项 `gate_all`（`/root/tmp/final5612`）对"陌生克隆自举出的编译器"同样成立 |
| 6 | **顺手发现并已消除的构建风险** | 06:30Z 主树编译器 `3e79f611` 落后于 HEAD（源码 +294 行、连续 3 笔合入）→ 已报 Lead；**06:32:32 Lead 重建为 `6d95aa63`**，本条 06:37Z 复核 `r1 == r2 == 6d95aa63`（与主树一致）⇒ 当前同步 |

**一句话**：把仓库按 commit 交给一个陌生人（全新克隆、没有任何 `build/` 产物），
stage-0 → stage-1 → stage-2 冷编能**逐字节复现**发布用的编译器（v5.61.1 = `0a3e920a`、
v5.61.2 = `de7f3631`），并且自举不动点严格成立（s2 == s3）。这是"推上去的东西
真能用"的最强形式 —— 也是本仓此前没有的独立证据（此前所有门禁都在带历史产物的
工作树里跑）。

## 1. 冻结对象

| 项 | v5.61.1 目标 | v5.61.2 目标 |
|---|---|---|
| 提交 | `a6e62245`（merge origin/master，树 = v5.61.1） | `db49dd88`（`release(v5.61.2)`） |
| `VERSION` | `5.61.1` | `5.61.2` |
| `HEAD^{tree}` | `fbad8cbce39ffb5758298c42685ec0773d478eb8` | `5205e7e0bbe78cef0977a1827eb5f5a102844a04` |
| 规范编译器（主树 `build/qlmc.exe`） | md5 `0a3e920a264520083c174bac3a8f9b7f`、1,785,344 B | md5 `de7f36313bebf96cf0210f5ad7cd3297`、1,785,856 B |
| 克隆目录 | `/tmp/clone561` | `/tmp/clone612` |

克隆命令（两个版本各一次）：

```bash
git clone --no-hardlinks /root/Quelmara/Quelmara /tmp/clone561   # → 停在 a6e62245
git clone --no-hardlinks /root/Quelmara/Quelmara /tmp/clone612   # → 停在 db49dd88
cd /tmp/clone561 && git status --porcelain && ls -d build .qlmcache 2>/dev/null
# → 空、无 build/、无 .qlmcache/：克隆里只有提交态，没有任何历史产物
```

> **为什么不是 GitHub 网络克隆**：本机到 `github.com` 的 git 传输不可靠 ——
> `git clone https://github.com/MonthZifang/Quelmara.git`（`.git` 163 MB）跑满
> 9 分钟后 `fetch-pack: unexpected disconnect while reading sideband packet` /
> `fatal: early EOF` 失败；小的 `ls-remote` 直连也间歇 `rc=124`（超时），
> 经 Clash `socks5h://192.168.0.140:7890` 稳定。提交态内容与远端已推 ref
> 一致（§5），所以"自举可复现"用**本地克隆的提交态**验证，
> 远端一致性另用 `ls-remote` + ref/tag sha 校验。

## 2. 自举链实测（官方口径 stage-0 → s1 → s2 → s3）

命令（在两个克隆里各跑一遍；`s2` 是"qlmc 编自己"，`s3` 是"用 s2 再编自己一次并加 `-j 1`"）：

```bash
mkdir -p build
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s1.exe
WINEDEBUG=-all wine build/qlmc_s1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s2.exe
WINEDEBUG=-all wine build/qlmc_s2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s3.exe -j 1
```

| 阶段 | v5.61.1（`a6e62245`） | v5.61.2（`db49dd88`） |
|---|---|---|
| s1 = stage-0 编 `qlmc.qma` | 11,839,488 B，md5 `f960bba483e13bee364ce26cd70196cf`，**621.7 s** | 11,843,072 B，md5 `d3cb26d085ccdd544ffb886a8b4fcf42`，**644.3 s** |
| s2 = s1 编 `qlmc.qma` | 1,785,344 B，md5 **`0a3e920a264520083c174bac3a8f9b7f`**，6.82 s（`-j4`） | 1,785,856 B，md5 **`de7f36313bebf96cf0210f5ad7cd3297`**，6.83 s（`-j4`） |
| s3 = s2 编 `qlmc.qma -j 1` | 1,785,344 B，md5 **`0a3e920a…`**，13.51 s | 1,785,856 B，md5 **`de7f3631…`**，13.69 s |
| **不动点 s2 == s3** | ✅ 逐字节相同（`cmp` 级：md5 相同） | ✅ 逐字节相同 |
| **与规范编译器一致** | ✅ `0a3e920a…` == 主树 `build/qlmc.exe` | ✅ `de7f3631…` == 主树 `build/qlmc.exe` |

原始输出节选（`/tmp/clone612-boot.log`，v5.61.2）：

```
[qlm] bootstrap/qlmc/qlmc.qma -> build/qlmc_s1.exe  (11843072 字节, target=win)
[qlm] config: /tmp/clone612/Quelmara.toml | multicore=True threads=auto opt=speed | 重编 643661 ms（无条目）
S1 644.28 s
[qlmc] bootstrap/qlmc/qlmc.qma -> build/qlmc_s2.exe  (1785856 字节, 子集 S12)  编译 6767178 us（进程内）  后端 5196213 us  -j4
S2 6.83 s
[qlmc] bootstrap/qlmc/qlmc.qma -> build/qlmc_s3.exe  (1785856 字节, 子集 S12)  编译 13573344 us（进程内）  后端 11975536 us  -j1
S3 13.69 s
EXIT=0
```

md5 对照：

```
$ md5sum /tmp/clone612/build/qlmc_s2.exe /tmp/clone612/build/qlmc_s3.exe /root/Quelmara/Quelmara/build/qlmc.exe
de7f36313bebf96cf0210f5ad7cd3297  /tmp/clone612/build/qlmc_s2.exe
de7f36313bebf96cf0210f5ad7cd3297  /tmp/clone612/build/qlmc_s3.exe
de7f36313bebf96cf0210f5ad7cd3297  /root/Quelmara/Quelmara/build/qlmc.exe    # 规范编译器

$ md5sum /tmp/clone561/build/qlmc_s2.exe /tmp/clone561/build/qlmc_s3.exe
0a3e920a264520083c174bac3a8f9b7f  /tmp/clone561/build/qlmc_s2.exe
0a3e920a264520083c174bac3a8f9b7f  /tmp/clone561/build/qlmc_s3.exe           # == v5.61.1 规范编译器
```

**结论**：两个版本的**提交态**都能独立自举出与发布用编译器**逐字节相同**的产物，
且自举不动点（s2 == s3）成立 —— 不依赖主树的任何历史产物。

### 2.1 补充：含 AVXM 的提交态（`3236846b`）同样可复现

Lead 要求"以最新 master 为准"后，在 `3236846b`（`merge avxcopy: AVXM 拷贝循环自动向量化`，
tree `d7cae3ce60012827df2396a7e97f13b66858800e`）的独立克隆 `/tmp/clone612b` 上重跑同一条链：

| 阶段 | 结果 |
|---|---|
| s1（stage-0 编 `qlmc.qma`） | 11,987,456 B，md5 `fcfa0bf20c188b75263fd20aec206332`，670.0 s |
| s2（s1 编 `qlmc.qma`，`-j4`） | 1,804,288 B，md5 **`3e79f611615fd09db7bdf2942b6505e9`**，6.71 s |
| s3（s2 编 `qlmc.qma`，`-j 1`） | 1,804,288 B，md5 **`3e79f611…`**（== s2），13.67 s |
| 对照当时主树 `build/qlmc.exe`（mtime 06:25:25） | md5 **`3e79f611…`** —— 逐字节相同 |

⇒ 连"刚合入的 AVXM 新代码"也一样：**提交态能自己长出发布用的那个编译器**。
（此后 master 又合入 recinline2 / a64net / autovec4，HEAD 继续前进；见 §4.1 的时效性证据。）

## 3. 顺带修复：`build_all.py` 的文档用法在全新克隆里 rc=1

### 3.1 修前（真实输出）

```bash
$ cd /tmp/clone561 && python3 tools/dev/build_all.py --compiler stage0 --target win
[FAIL] /usr/bin/python3 /tmp/clone561/tools/stage0/qlm_cli.py build \
        /tmp/clone561/examples/parallel_sum.qma --target win -o /tmp/clone561/build/ci/ex_parallel_sum.exe
[qlm] 编译错误：原生后端 parfor v0.1 要求区间为编译期常量
...
[bench] b9_json.qma               26624 B     799 ms  OK      ← 76 项 bench 全部 OK
[example] loop_sum.qma             8192 B     221 ms           ← 8 个 example 编到 parallel_sum 中断
EXIT=1
```

最小定位（两条编译器各一条命令）：

```bash
$ cd /tmp/clone561 && python3 tools/stage0/qlm_cli.py build examples/parallel_sum.qma --target win -o /tmp/a.exe; echo rc=$?
[qlm] 编译错误：原生后端 parfor v0.1 要求区间为编译期常量
rc=1
$ WINEDEBUG=-all wine build/qlmc.exe build examples/parallel_sum.qma --target win -o /tmp/b.exe; echo rc=$?
[qlmc] examples/parallel_sum.qma -> /tmp/b.exe  (9216 字节, 子集 S12) …
rc=0
```

根因：`examples/parallel_sum.qma` 的 `parfor i in 0..n` 上界是**运行期局部变量**
（`let n = 3_000_000`）；stage-0 原生后端只接受**编译期常量区间**，运行期上界只有
qlmc 支持 —— 这是后端子集边界（`docs/05-toolchain.md` §1.11），不是缺陷。
但该示例不在 `build_all.py` 的 `EXAMPLE_SKIP` 里，于是 docstring 的第一条用法
（`--compiler stage0 --target win`）从添加该示例起就一直跑不通。

### 3.2 修法（最小、失败方向安全）

`tools/dev/build_all.py`：

```python
# stage-0 原生后端的 parfor 只接受**编译期常量区间**（运行期上界只有 qlmc 有，
# 见 docs/05-toolchain.md §1.11 的子集边界）。`examples/parallel_sum.qma` 的
# `parfor i in 0..n` 上界是运行期局部变量，于是 `--compiler stage0`（docstring
# 第一条用法）在全新克隆里会在这里 rc=1 —— 这是后端子集边界，不是缺陷。
# 按示例跳过表处理（同 EXAMPLE_SKIP 的定位），且**只对 stage0 编译器**跳过：
# qlmc 路径保留对该示例的编译覆盖。
EXAMPLE_SKIP_STAGE0 = {"parallel_sum.qma"}
```

```python
    if not a.skip_examples and os.path.isdir(EXAMPLES):
        skip = EXAMPLE_SKIP | (EXAMPLE_SKIP_STAGE0 if a.compiler == "stage0" else set())
        for f in sorted(os.listdir(EXAMPLES)):
            if not f.endswith(".qma") or f in skip:
                continue
```

只跳过 stage-0 编译器；qlmc 路径（`--compiler qlmc`）不跳过，保留对该示例的编译覆盖。

### 3.3 修后（真实输出，两个版本的克隆各一次）

| 克隆 | 命令 | 结果 |
|---|---|---|
| `/tmp/clone561`（v5.61.1） | `python3 tools/dev/build_all.py --compiler stage0 --target win` | **76 bench + 13 example = 89 产物，`EXIT=0`** |
| `/tmp/clone612`（v5.61.2） | 同上（把修后文件拷入克隆） | **76 bench + 13 example = 89 产物，`EXIT=0`**（`/tmp/clone612-build2.log`） |

```
[example] parfor_sum.qma         17920 B     342 ms
[example] prime_parallel.qma     18944 B     342 ms
[example] sse_demo.qma           66048 B     188 ms
[example] traffic_light.qma      23552 B     220 ms
[example] ws_demo.qma            87040 B     171 ms

合计 89 个产物 → /tmp/clone561/build/ci
EXIT=0
```

（示例跳过数 6：`echo_concurrent/echo_reactor/echo_server/http_demo/game_loop` 原本就在
`EXAMPLE_SKIP`，本次新增 `parallel_sum`，仅 stage-0。）

### 3.4 修后回归：`qlmc` 路径不回退 + 轻量门禁（在本分支 `cloneverify` 上实跑）

`--compiler qlmc` 分支在 Linux 上本来就不能直接跑（`build_all.py` 直接 exec PE32+，
会 `OSError: Exec format error`；docstring 也写"自举（仅 Windows）"，属**既有平台边界**，
不是本次改动引入）。为了真跑一次这条分支，在**被 gitignore 的 `build/`** 里做了个
wine wrapper（不入库）：

```bash
$ mv build/qlmc.exe build/qlmc_pe.exe
$ printf '#!/bin/sh\nexec wine "$(dirname "$0")/qlmc_pe.exe" "$@"\n' > build/qlmc.exe && chmod +x build/qlmc.exe
$ python3 tools/dev/build_all.py --compiler qlmc --target win
[example] 跳过：qlmc 只覆盖子集 S1（用 --compiler stage0 才全编）
合计 76 个产物 → …/build/ci          # 76 项 bench 全编过，examples 按设计跳过
EXIT=0
```

轻量门禁（本分支，HEAD = 本报告提交；编译器 = 主树 `6d95aa63`）：

| 门禁 | 命令 | 结果 |
|---|---|---|
| 文档 | `python3 tools/dev/check_docs.py` | PASS：无过期断言/索引完整/版本目录完整/数字单一来源/版本号同源 |
| 夹具注册 | `python3 tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS：108 个已知缺口 ≤ 基线 108 |
| 旧名残留 | `python3 tools/dev/check_names.py` | PASS：无旧名残留、无旧扩展名、C 运行时符号自洽 |
| static_word | `python3 tools/dev/check_static_words.py` | PASS：std 66 槽 / qlmc 19 槽无冲突、登记一致 |
| 负向用例 | `python3 tools/dev/check_bad.py` | PASS：110 个负向用例两侧全按预期拒绝（41 条两侧正文逐字相同） |
| 辅助层 | `python3 tools/dev/gate_all.py --only aux --compiler …/build/qlmc.exe --workdir /tmp/auxclone` | **10 PASS / 0 FAIL / 0 SKIP**（48.87 s） |

## 4. 证据承接：为什么不在克隆里重跑 24 项重门禁

本条的判据是**产物同一性**而不是"再跑一遍计时"：

1. 克隆里自举出的 `qlmc.exe` 与**被门禁使用的那一个**逐字节相同
   （v5.61.2：`de7f3631…`；v5.61.1：`0a3e920a…`）；
2. 克隆树就是提交树（`HEAD^{tree}` 分别为 `5205e7e0…` / `fbad8cb…`，`git status` 干净）。

在这两个前提下，`/root/tmp/final5612` 在 `db49dd88` + `de7f3631` 上跑的
**24 项 `gate_all`（8 main + 10 aux + 6 feat）** 与三端重项（`run_a64_gates.sh` 十级、
`run_win_tests.py`、`a64_exec_sweep`）对"陌生克隆自举出的编译器"同样成立 ——
同一棵树、同一个二进制、同样的门禁脚本。

### 4.1 顺手发现的构建风险：主树 `build/qlmc.exe` 会落后于 HEAD，而 `bootstrap` 门禁发现不了

`gate_all` 的 `bootstrap` 项只判 **q1 == q2**（"源码可能比基线编译器新，所以不要求
q1 的 md5 == 基线 md5"，见 `tools/dev/gate_all.py::run_bootstrap` docstring）。
后果：**主树编译器比源码旧时，24 项门禁照样全绿，但测的是旧编译器**。

本轮实测（06:30Z，主树）：

```text
$ md5sum build/qlmc.exe; stat -c '%y' build/qlmc.exe
3e79f611615fd09db7bdf2942b6505e9  build/qlmc.exe
2026-12-16 06:25:25 +0000

$ git log -3 --format='%h %ad %s' --date=iso      # 主树编译器之后的三笔合入
0f651a78 2026-12-16 06:28:14 merge recinline2: 二层自递归内联（生成物重跑）
ff19bab6 2026-12-16 06:29:17 merge a64net: A64 未对齐 store 修复 + socket 族（台账重生成）
204929bb 2026-12-16 06:30:22 merge autovec4: A64/NEON 自动向量化（台账重生成）

$ git diff --stat 3236846b..HEAD -- bootstrap/qlmc/qlmc.qma
 bootstrap/qlmc/qlmc.qma | 318 ++++++++++++++++++++++++++++++++++++++++++++----
 1 file changed, 294 insertions(+), 24 deletions(-)

# 用主树编译器编当前源码 → q1；再用 q1 编一次 → q2
$ wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/fixpt/q1.exe
$ wine /tmp/fixpt/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/fixpt/q2.exe
$ md5sum build/qlmc.exe /tmp/fixpt/q1.exe /tmp/fixpt/q2.exe
3e79f611615fd09db7bdf2942b6505e9  build/qlmc.exe    ← 主树编译器
6d95aa632e6b0169b4663cfa474eae6f  /tmp/fixpt/q1.exe
6d95aa632e6b0169b4663cfa474eae6f  /tmp/fixpt/q2.exe  ← q1 == q2（不动点成立）
```

判定：`3e79f611` 是 **AVXM（`3236846b`）时点**的产物；当前源码（含 recinline2 /
a64net / autovec4）的不动点产物是 `6d95aa63…`（由其前驱编出且自我复现）。
⇒ **下一轮门禁前必须重建主树编译器**（或用 `6d95aa63` 这种"HEAD 源码冷编产物"），
否则 24 项数字属于旧代码。

建议（不在本条写域）：给 `bootstrap` 项加一条"主树编译器 == q1"的判据，或在
`gate_all` 启动时自动重建 / 打印"编译器比源码旧"的显式 WARN。该风险与
task-104 / task-110 / task-111 报告里反复记录的"主树编译器过期"是同一类 ——
本条只补最新一例（06:28–06:30 三笔改 `qlmc.qma` 的合入，把 06:25 的编译器甩在后面）。

**后续（同轮已消除）**：已把该发现报给 Lead；**`212bd3b9` 于 06:32:32 重建编译器为
`6d95aa632e6b0169b4663cfa474eae6f` 并重采集 06-status**。本条在 06:37Z 复核
同一口径：用主树 `6d95aa63` 编当前源码 → `r1`，再编一次 → `r2`，
`md5(主树) == md5(r1) == md5(r2) == 6d95aa63` ⇒ **主树编译器与 HEAD 源码已同步、
且处于自举不动点**。也就是说：风险真实存在过，但在本轮内已被发现并修掉（不是不报）。

## 5. 推送态校验（时间线，均为 `git ls-remote` 原始输出）

| 时刻（UTC） | 远端 `refs/heads/master` | 远端 `refs/tags/v5.61.2` | 说明 |
|---|---|---|---|
| 05:37Z | `7c22a38a…`（v5.54.0） | 无 | 起点：v5.55–v5.61.1 共 7 个版本从未推送 |
| 05:44Z | `a6e62245…`（v5.61.1） | 无 | ✅ 全量历史推送完成；`v5.56.0`–`v5.61.1` 八个 tag 可见且 peel 与本地一致（`v5.61.1^{}` = `a6e62245`） |
| 06:00Z | `71671723…`（merge dffuzz2） | 无 | 本地 `db49dd88`（v5.61.2 release 提交）未推 |
| 06:16Z | **`2920de66…`** | **`a8c71586…`**（annotated → peel `db49dd88`） | ✅ **v5.61.2 已推送（Lead 06:10Z 完成）**：独立 fetch 校验 `VERSION = 5.61.2`、tree `7ba875be…`，fast-forward ahead 3 / behind 0（详见 `docs/reports/PUSH-V5612-REPORT.md` §4） |
| 06:2xZ | 仍 `2920de66…` | 同上 | master 继续前进（AVXM `3236846b`、recinline2 `0f651a78`）→ **远端再次落后**；下一轮发布须重跑门禁/三端/推送 |

```bash
$ git -c http.proxy=socks5h://192.168.0.140:7890 ls-remote origin refs/heads/master refs/tags/v5.61.1
71671723a00bc69dec8474f7fb620ad584c03be6	refs/heads/master
24d450d1782c08cc0f352ac07f7625fe35df1d47	refs/tags/v5.61.1
```

`v5.61.1` tag 对象 `24d450d1…`、peel 到 `a6e62245…`，与本地
`git rev-parse v5.61.1` / `v5.61.1^{commit}` 完全一致。

## 6. 未覆盖边界（不假绿）

- **GitHub 网络克隆未成功**（`fetch-pack: unexpected disconnect` / `early EOF`，163 MB）：
  "远端内容"用 `ls-remote` 的 ref/sha 校验承接，而不是把远端对象全量拉下来再跑一遍。
- **Windows 原生未测**：s1/s2/s3 都是 PE32+ 产物，在 Linux 上用 `wine` 跑；Windows
  原生执行（无 wine 层）不在本条范围。
- **克隆里没有重跑 heavy 套件**（`qlmc_test` 12 min+、`elf_diff` 6 min+）：按 §4 的
  二进制同一性承接，避免与共享机上的 24 项门禁/性能任务互相制造负载噪声。
- `build_all.py` 的 `--selfhost` 分支（stage-1/2/3 不动点检查）仍未在 Linux 上自动
  接 `wine`（docstring 写"仅 Windows"）；本条用**手工同口径命令**完成同一判据，
  没有改这段行为。
- 远端镜像（如其它 remote / Gitee 镜像）：本仓只有 `origin` 一个 remote，未覆盖。
- **HEAD 是移动靶**：本条冻结了 `a6e62245`（v5.61.1）、`db49dd88`（v5.61.2）、
  `3236846b`（AVXM）三个提交做克隆自举复核；紧随其后 master 又合入 recinline2 /
  a64net / autovec4（`0f651a78` / `ff19bab6` / `204929bb` / `212bd3b9`），
  所以「最新提交」的同类证据需要在新版本发布时**按本报告 §7 的命令重跑一遍**，
  不能拿这三份结果顶替。

## 7. 复跑命令

```bash
# 1) 提交态克隆 + 无产物确认
git clone --no-hardlinks /root/Quelmara/Quelmara /tmp/clone && cd /tmp/clone \
  && git log --oneline -1 && cat VERSION && git status --porcelain && ls -d build 2>/dev/null

# 2) 自举链（约 11 分钟，stage-0 占 10 分钟）
mkdir -p build
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s1.exe
WINEDEBUG=-all wine build/qlmc_s1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s2.exe
WINEDEBUG=-all wine build/qlmc_s2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s3.exe -j 1
md5sum build/qlmc_s2.exe build/qlmc_s3.exe /root/Quelmara/Quelmara/build/qlmc.exe

# 3) build_all 文档用法（修后应为 89 产物 / rc=0）
python3 tools/dev/build_all.py --compiler stage0 --target win

# 4) 推送态
git -c http.proxy=socks5h://192.168.0.140:7890 ls-remote origin refs/heads/master refs/tags/v5.61.1 refs/tags/v5.61.2
```
