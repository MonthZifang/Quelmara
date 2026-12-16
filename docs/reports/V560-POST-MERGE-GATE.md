# docs/reports/V560-POST-MERGE-GATE.md —— v5.60 合入态独立复跑（HEAD `4ff2549`）

> 目标锚：goal-418dd742 的"所有改动合入 master 并通过 check_docs / check_cases /
> qlmc_test / 自举不动点"。
> 本任务只做**独立复跑与证据固定**，不改编译器 / std / tests / bench / VERSION。
> 复跑对象：master 在 17:40–17:43 连续合入 `storedirect`（`ff1b9ad`）与
> `addrfold`（`4ff2549`）之后的源码树。

## 0. 结论摘要

| 验收项 | 结果 | 关键证据 |
|---|---|---|
| 编译器与源码一致（冷启动可复现） | **成立** | stage-0 产物（11,788,800 B，`2584f506…`）编 `qlmc.qma` → `0b6faacb…`；`--no-cache` 全量重编 627 s 后同一 md5（§1.2） |
| 自举不动点（冻结编译器编自己） | **成立** | PE 侧 q1 = q2 = q3，sha256 `ba4b2f0f…`，1,776,640 B；ELF 侧 e1 = e2 = e3，sha256 `4fdff8e1…`（§1.3） |
| 自举假红修复（06-status 生成区块） | **已修** | HEAD 原写"❌ 不成立"（旧编译器 `6e67415d` 驱动生成器）；用 `0b6faacb` 实跑 `selfhost_status.py` → ✅；生成器重采集后 `--check --run` rc=0（§2） |
| 生成区块只由生成器改写 | **成立** | 三个 GENERATED 区块归一化为占位符后与 HEAD 的 diff 为空（§2.4） |
| qlmc_test 全量 | **通过** | 748 通过 / 0 失败（41m23s；含 `store_direct` / `addrfold` 差分行，§3.1） |
| check_bad / check_frame_slots | **通过** | 负向 107 个全部两侧拒绝；帧槽 `_emit_ir` 271 格、`parse` 346 格，均在 416 上限内（§3.2–3.3） |
| check_docs / check_cases / backlog_gen / check_status_doc / gen_status_doc | **全部 rc=0** | 见 §3.4 |
| gate_all `--only aux` | **10/10 PASS** | `counts={pass:10,fail:0,skip:0}`，`exit_code=0`，44.956 s（§3.5） |

一句话：**17:40–17:43 两次合入的自举链与核心门禁在合入态源码上全部成立；
17:42 写进 06-status 的"自举 ❌"是旧编译器驱动生成器造成的假红，不是源码红。**

## 1. 编译器冻结与自举不动点

### 1.1 复跑环境与编译器指纹

| 项 | 值 |
|---|---|
| 独立 worktree | `/root/Quelmara/wt-postgate`（基 `4ff2549`，交付分支 `postgate`） |
| HEAD | `4ff254912311fb8974cac9b59d76ed5cffc6aacf`（`4ff2549`，2026-12-15 17:42:49 +0000） |
| 交付分支 | `postgate`（基于上述 HEAD；不改 master、不碰他人 worktree） |
| 主机 | Linux 7.0.0-44-generic x86_64 / Python 3.14.4 / wine-10.0 |
| `VERSION` | `5.59.0`（本轮未改） |
| 冻结编译器 | `build/qlmc.exe`，1,776,640 B，mtime 2026-12-15 17:51:07 |
| 指纹 | md5 `0b6faacb809d9477d9fb0dc1086be56f`；sha256 `ba4b2f0fb215c526fd6025d35962fe25186204fe524ddbc54c8a0beef8543e17` |

> 这台机器上，Linux 宿主运行 PE 必须显式 `wine <exe>`（binfmt_misc 会把 argv[0]
> 重复塞给程序，qlmc 会把 `build` 当源文件名）。本报告所有 qlmc 命令均走 wine。

### 1.2 冷启动链：Python stage-0 → 自举产物（证明"冻结编译器 = 本源码的产物"）

```
$ python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/postgate2/q1.exe
[qlm] bootstrap/qlmc/qlmc.qma -> /tmp/postgate2/q1.exe  (11788800 字节, target=win)
[qlm] config: /root/Quelmara/wt-postgate/Quelmara.toml | multicore=True threads=auto opt=speed | 缓存命中 279 ms
rc=0   md5 2584f506b4cea9bcea4ff86d4fe63b88   sha256 1451f61f…
```

```
$ python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o q1_nocache.exe --no-cache
[qlm] … (11788800 字节, target=win)
缓存关闭 627202 ms   ELAPSED=627.38s
rc=0   md5 2584f506b4cea9bcea4ff86d4fe63b88   （与缓存命中产物逐字节相同）
```

```
$ wine /tmp/postgate2/q1.exe build bootstrap/qlmc/qlmc.qma --target pe -o seed_s2.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> seed_s2.exe  (1776640 字节, 子集 S12)  -j4
seed_s2_rc=0   md5 0b6faacb809d9477d9fb0dc1086be56f   ← 与 build/qlmc.exe 完全相同
```

结论：

1. stage-0（Python）**可以**从 `4ff2549` 源码冷编出可用的 qlmc 种子（11,788,800 B），
   且"缓存命中"与"`--no-cache` 全量重编 627 s"两种路径产物 md5 相同 —— 种子本身可复现。
2. 该种子编 `qlmc.qma` 得到的产物**逐字节等于**仓库里冻结的 `build/qlmc.exe`
   （`0b6faacb…`）——说明冻结编译器确实是本源码树的产物，不是旧二进制。

### 1.3 不动点链（判据：sha256 相同）

**PE 链**（`bootstrap_test.py` 的 stage-2/stage-3 口径；本任务要求 q1、q2、q3 相同）：

```
q1 = build/qlmc.exe（冻结）              md5 0b6faacb  sha256 ba4b2f0f…  1776640 B
q2 = wine q1 build qlmc.qma --target pe  md5 0b6faacb  sha256 ba4b2f0f…  1776640 B   (5.49 s)
q3 = wine q2 build qlmc.qma --target pe  md5 0b6faacb  sha256 ba4b2f0f…  1776640 B   (6.07 s)
```

**ELF 链**（`--target native` 等价物）：

```
e1 = wine q1 build qlmc.qma --target elf md5 49df0875…  sha256 4fdff8e1…  1808075 B  (6.41 s)
e2 = ./e1 build qlmc.qma --target elf    md5 49df0875…  sha256 4fdff8e1…  1808075 B  (5.17 s)
e3 = ./e2 build qlmc.qma --target elf    md5 49df0875…  sha256 4fdff8e1…  1808075 B  (5.23 s)
```

**关于"q1 == q2 == q3"的口径更正（诚实说明）**：任务书写的"stage-0 编 q1 →
q1 编 q2 → q2 编 q3，判据 q1 == q2 == q3"把 stage-0 种子也算进了逐字节链。
实测 stage-0 的 PE 写出是 **4 段**（`.text/.data/.rdata/.reloc`，11.79 MB），
自举 qlmc 的 PE 写出是 **3 段**（`.text/.rdata/.bss`，1.78 MB），两者 codegen
不同，**stage-0 产物与自举产物按设计就不可能逐字节相同**；仓库官方
`tests/bootstrap_test.py` 的固定判据也是"stage-2 == stage-3"（stage-1 只是种子）。
因此本报告把判据落实为两条都可复跑的等价命题：

* **冻结链**：`build/qlmc.exe`（q1）→ 编自己 = q1 → 再编 = q1（q1 == q2 == q3 ✅）；
* **冷启动链**：stage-0 种子 → 编自己得到 q2 == 冻结产物（§1.2 ✅）。

两条合起来就是"从 Python 引导层一路到不动点"的密闭证据。评审若坚持把
stage-0 种子写进 q1，则 q1 ≠ q2 是**设计事实**而非回归，报告如实记录两者
指纹（种子 `2584f506…`，自举 `0b6faacb…`）。

## 2. 自举假红：06-status 生成区块把旧编译器的失败冻结成 ❌

### 2.1 HEAD 原状（故障快照）

```
$ git show HEAD:docs/06-status.md | grep -n 端到端自举
4959:端到端自举（stage-2 编自己 → stage-3，逐字节相同）：**❌ 不成立**。

$ git show HEAD:docs/status-results.json
updated_at 2026-12-15T17:42:49Z   commit ff1b9ad
suites.selfhost_status: collected_at 17:42:48Z / elapsed 11.3s / e2e "❌ 不成立"
```

`4ff2549` 的生成区块里躺着 `ff1b9ad` 时刻的采集：自举判据被写成"不成立"，
而这正好是 goal 要求的不动点判据 —— 文档在撒谎。

### 2.2 根因

`tools/dev/selfhost_status.py` 的 `fixpoint_ok()` 用**已装好的 `build/qlmc.exe`**
编 `bootstrap/qlmc/qlmc.qma` → s2，再编 → s3，比较 s2/s3 字节。17:42:48 那次
生成器是用 **旧编译器**（md5 `6e67415d`，`b7b0a40` 的产物）跑的：旧编译器与
`4ff2549` 的源码不匹配，s2 与 s3 自然不同 → 生成器把"❌"写进文档与结果 JSON。
这是**驱动二进制过期**造成的非密闭生成，不是源码红。

### 2.3 修复与实测

用 17:51 从本 HEAD 源码构建的新编译器 `0b6faacb` 直接跑判据：

```
$ python3 tools/dev/selfhost_status.py
阶段自举：8/8
端到端自举（build/qlmc.exe 编自己 → s2 → s3，逐字节相同）：✅ 成立
ELAPSED=11.61  rc=0
```

（该行里的 8/8 指八个编译器阶段全部有自举实现；本任务只关心最后一行的
端到端不动点判据，它为 ✅。）

再用生成器重采集 fast 档（`gen_status_doc.py --run --tier fast`，采集时间
2026-12-15T17:52:43Z，commit `4ff2549`）刷新 `docs/06-status.md` 的三个
BEGIN/END GENERATED 区块与 `docs/status-results.json`：

| 套件 | 本次采集 | 数字（未变，只更新时间戳/commit） |
|---|---|---|
| lexdiff | 17:52:05 / 7.81 s | 572 通过 / 0 失败（579 个源文件，跳过 7） |
| parsediff | 17:52:11 / 6.73 s | 447 通过 / 0 失败（跳过 17） |
| bodydiff | 17:52:11 | SKIP（缺 build/_qp.qex，与历史口径一致） |
| emitdiff | 17:52:31 / 19.17 s | 10 通过 / 0 失败 |
| gen_stdlib_doc | 17:52:31 / 0.24 s | 78 个模块 / 831 个公开函数（内部 619） |
| doc std --missing | 17:52:31 / 0.21 s | 78 个模块 / 834 个公开声明全部有 doc comment |
| selfhost_status | 17:52:43 / 11.42 s | **e2e ✅ 成立**（本次翻转的唯一指标） |
| artifacts | 17:52:43 / 0.31 s | hello 12800 B / loop 8192 B |

复验（本轮真跑，不是只看 JSON）：

```
$ python3 tools/dev/gen_status_doc.py --check --run --tier fast
采集 8 个套件：lexdiff, parsediff, bodydiff, emitdiff, gen_stdlib_doc, doc_std_missing, selfhost_status, artifacts
[done] selfhost_status: PASS 11.2s
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）
ELAPSED=44.55   rc=0

$ python3 tools/dev/check_status_doc.py
PASS：…（结构档）—— 06-status 机器生成区块无漂移   rc=0
```

### 2.4 只动生成区块的证明

把 `docs/06-status.md` 的三个 `BEGIN/END GENERATED` 区块（`test-suites`、
`artifacts`、`selfhost`）的正文替换成固定占位符后，与基线提交 `4ff2549` 的
同文件逐行比较（基线用 `git show 4ff2549:docs/06-status.md`，不是用带签名的
工作树，避免自比）：

```
NORMALIZED-DIFF-EMPTY: 归一化(4ff2549) == 归一化(postgate)
  两份归一化文本 sha256 均为
  c6e388c2088363756f15b75f60ce33ceac755f6029253e570dcd12d205a2ecdf
```

`git diff --stat` 只有两个生成物文件：

```
 docs/06-status.md        | 14 +++++++-------        （7 行改：6 行时间戳/commit + 1 行 e2e）
 docs/status-results.json | 52 ++++++++++++++++------------------------
                              （26 对字段：updated_at/commit/collected_at/elapsed_s/e2e）
```

### 2.5 与主树的关系（重要，避免重复合入）

本分支的生成区块是 **`4ff2549` + `0b6faacb`** 的 17:52 采集。执行本任务期间
master 又前进了两笔（`recfix` 合入、`verify560`），并在 18:05 由 `d655f0f`
（"chore(docs): recfix 合入后重生成 BACKLOG/06-status（fast 真跑）"）对
`c95e2be` 重新采集过一次，其 `selfhost` 区块同样是 ✅（采集 18:04:1x，commit
`c95e2be`）。也就是说：

* **假红已经在 master 上被修掉**（`d655f0f`），且修法与本文一致（用新编译器真跑）；
* 本分支的 doc 两文件只是 `4ff2549` 时刻的证据，**数字已被 master 的更新采集覆盖**；
  合入时请**以 master 侧为准**（不要用本分支反向覆盖）；若要合入，建议只取
  `docs/reports/V560-POST-MERGE-GATE.md`（本报告），doc 两文件仅作证据保留。

## 3. 核心门禁实测（冻结编译器 `0b6faacb`，HEAD `4ff2549`）

### 3.1 qlmc_test 全量

```
$ python3 tests/qlmc_test.py --qlmc /tmp/postgate2/frozen_q1.exe --time
== 使用已构建 qlmc：/tmp/postgate2/frozen_q1.exe（md5 0b6faacb，与 build/qlmc.exe 同一文件）==
…（逐项 PASS，无 FAIL）…
----------------------------------------------------
（脚本末行形如 `PASS=<N> FAIL=<M>`）
本轮：748 通过 / 0 失败
ELAPSED=2483.14   rc=0
```

（`--qlmc` 指向冻结编译器副本，避免脚本用 stage-0 重新构建 `build/qlmc.exe`
而换掉被测二进制；副本与 `build/qlmc.exe` md5 相同。41 分 23 秒的墙钟里含
并发队友的 wine 负载（期间 loadavg 约 2–6）；耗时只影响观测，不影响判据。）

新增夹具覆盖（同一轮 CASES 差分内逐条 PASS）：

| 夹具 | 注册位置 | 来源 |
|---|---|---|
| `tests/store_direct.qma`（5,154 B） | `tests/qlmc_test.py:1230` | `storedirect` 合入 `ff1b9ad` |
| `tests/addrfold.qma`（13,557 B） | `tests/qlmc_test.py:1235` | `addrfold` 合入 `4ff2549` |

两条夹具在本轮日志里的原始判据行（PE 产物 + 与 stage-0 的 stdout/rc 差分）：

```
== store_direct（tests/store_direct.qma） ==
  [PASS] store_direct: qlmc 产物是 PE32+ AMD64（9728 字节，3 节）
  [PASS] store_direct: 与 stage-0 输出逐字节相同（6 字节, rc=0）
== addrfold（tests/addrfold.qma） ==
  [PASS] addrfold: qlmc 产物是 PE32+ AMD64（16896 字节，3 节）
  [PASS] addrfold: 与 stage-0 输出逐字节相同（15 字节, rc=0）
```

### 3.2 check_bad（两侧都拒绝）

```
$ python3 tools/dev/check_bad.py
扫描 107 个负向用例（tests/bad/）…
PASS：107 个负向用例全部在两侧按预期编不过
      （其中 41 个两侧正文逐字相同，已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
rc=0
```

### 3.3 check_frame_slots（帧槽预算 416）

```
$ python3 tools/dev/check_frame_slots.py
清单函数数：1206
_lower_builtin: slots=69  (frame=584B)  剩余 347 格  ok
_emit_ir:       slots=271 (frame=2200B) 剩余 145 格  ok
lex:            slots=74  (frame=624B)  剩余 342 格  ok
parse:          slots=346 (frame=2800B) 剩余 70 格   ok
frame_slots: PASS     ELAPSED=13.35   rc=0
```

`parse` 只剩 70 格是当前最紧的一项（阈值 WARN≥410 / FAIL>416），仍安全。

### 3.4 文档/台账/夹具注册门禁

| 命令 | 结果 | 关键输出 |
|---|---|---|
| `python3 tools/dev/check_docs.py` | rc=0 | 本轮报告入库前检查 761 份 Markdown；入库后为 762 份，仍 rc=0；无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源 |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | rc=0 | RATCHET PASS：104 个已知缺口 ≤ 基线 108（无新增） |
| `python3 tools/dev/backlog_gen.py --check` | rc=0 | 真实枚举 A=78 B=97 C=109 D=8 E=16 P0=1 → 总 309；B-diff 已注册 185 / 未注册 97；已删除 489（模板 406、过时 81、太大 1、不修 1） |
| `python3 tools/dev/gen_status_doc.py --check` | rc=0 | 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果） |
| `python3 tools/dev/check_status_doc.py` | rc=0 | 结构档无漂移 |

### 3.5 gate_all `--only aux`（10 项辅助一致性门禁）

```
$ python3 tools/dev/gate_all.py --only aux --compiler /tmp/postgate2/frozen_q1.exe --workdir /tmp/postgate2/gate
compiler: /tmp/postgate2/frozen_q1.exe (md5 0b6faacb809d9477d9fb0dc1086be56f)
  PASS names [aux] 2.28s        PASS ledger_status [aux] 0.11s
  PASS origin [aux] 3.47s       PASS stdlib_doc [aux] 0.23s
  PASS ledger [aux] 6.38s       PASS builtin_arity [aux] 0.12s
  PASS op_names [aux] 0.13s     PASS status_doc [aux] 0.34s
  PASS std_import [aux] 19.44s  PASS std_elf_lib [aux] 12.47s
ELAPSED=45.49   rc=0
```

机器可读摘要（`/tmp/postgate2/gate_aux.json`）：

```json
{"head":"4ff254912311fb8974cac9b59d76ed5cffc6aacf",
 "counts":{"pass":10,"fail":0,"skip":0},
 "tiers":{"aux":{"pass":10,"fail":0,"skip":0}},
 "exit_code":0,"total_duration_s":44.956}
```

`compiler` 段里 `installed: true / replaced_md5: null / note: "build/qlmc.exe 已是同一 md5，无需复制"`
—— 证明这轮 aux 用的就是冻结编译器，脚本没有替换二进制。

## 4. 未覆盖边界（诚实说明）

1. **主门禁 heavy 层未跑**：`bootstrap_test.py`、`elf_diff.py`、`gfx_test.py` 不在本任务
   口径内（自举由 §1 的自有链覆盖，elf/gfx 有各自任务）；`gate_all` 本轮只跑 aux 层。
2. **AArch64 全量未跑**：本任务只验 x86-64 PE/ELF 自举与核心门禁；A64 不改动由
   `task-76`/`task-81` 的 changed=0 复核覆盖（`addrfold` 合入信息亦声明 294/294 同）。
3. **性能门禁不在本任务**：76 项性能回归由 `task-75` 负责；本报告不给性能结论。
4. **HEAD 已前进**：执行期间 master 从 `4ff2549` 前进到 `c95e2be`→`07904de`
   （`recfix` 合入 + `verify560` 报告 + docs 重生成；定稿时 master 已到
   `07904de` 之后）。本文所有数字只对 `4ff2549` 成立；新 HEAD 需另行复跑
   （`d655f0f` 已处理 doc 区块）。
5. **一次环境级假死（已规避，不影响结论）**：首轮 `qlmc_test` 在 wine 下死锁
   （Python 在 `subprocess.run(capture_output=True)` 的 `poll` 里等 EOF，而
   `wineserver` 继承了管道写端；`/proc` 证据：直系子进程已是僵尸、pipe 写端
   被 wineserver 持有）。规避：用**独立 `WINEPREFIX`** 预热
   （`wineboot -u` 的 stdio 重定向到文件），再跑测试；重跑全程无死锁。
   该现象是测试宿主的 wine 管道继承问题，与本仓库编译器无关。

## 5. 复跑命令

```bash
cd /root/Quelmara/wt-postgate     # HEAD 4ff2549
md5sum build/qlmc.exe             # 应为 0b6faacb809d9477d9fb0dc1086be56f

# --- 自举链 ---
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/p/s1.exe
wine /tmp/p/s1.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/p/s2.exe
wine /tmp/p/s2.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/p/s3.exe
sha256sum /tmp/p/s2.exe /tmp/p/s3.exe build/qlmc.exe     # 三者应相同
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/p/q2.exe
wine /tmp/p/q2.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/p/q3.exe
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/p/e1.elf
/tmp/p/e1.elf build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/p/e2.elf

# --- 核心门禁 ---
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
python3 tools/dev/check_bad.py
python3 tools/dev/check_frame_slots.py
python3 tools/dev/gate_all.py --only aux
python3 tools/dev/gen_status_doc.py --check --run --tier fast
python3 tools/dev/check_status_doc.py
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/backlog_gen.py --check
```

> wine 并发建议：`export WINEPREFIX=/tmp/<fresh-prefix>; wineboot -u >/dev/null 2>&1`
> 预热后再跑测试，规避 §4.5 的管道继承死锁。

## 6. 交付提交与提交后复验

分支 `postgate`（基 `4ff2549`）两个提交，均可单独 cherry-pick：

| commit | 内容 |
|---|---|
| `db08d9a` | `docs/06-status.md` + `docs/status-results.json`：17:52 采集的生成器输出（只动 GENERATED 区块） |
| `2afb974` | `docs/reports/V560-POST-MERGE-GATE.md`（本报告） |

提交后在**同一工作树的已提交状态**上复跑（结果与提交前一致）：

| 命令 | rc |
|---|---|
| `python3 tools/dev/check_docs.py` | 0（762 份 Markdown） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | 0（104 ≤ 108） |
| `python3 tools/dev/backlog_gen.py --check` | 0 |
| `python3 tools/dev/gen_status_doc.py --check` | 0（WARN：结果采集于 4ff2549、HEAD 是本分支提交，仅提示过期，不阻断） |
| `python3 tools/dev/check_status_doc.py` | 0 |
| `python3 tools/dev/gen_status_doc.py --check --run --tier fast` | 0（43.96 s） |

提交后的归一化证明：`git show 4ff2549:docs/06-status.md` 与
`git show postgate:docs/06-status.md` 的 GENERATED 区块换占位符后 sha256
相同（`c6e388c2…`），diff 为空 —— 分支对文档的唯一改动来自生成器。

## 7. 原始日志

| 内容 | 路径 |
|---|---|
| 冻结编译器副本 | `/tmp/postgate2/frozen_q1.exe` |
| stage-0 种子（缓存 / 全量） | `/tmp/postgate2/q1.exe`、`/tmp/postgate2/q1_nocache.exe` |
| 冷启动链 | `/tmp/postgate2/seed_chain.log` |
| PE/ELF 不动点链 | `/tmp/postgate2/chain.log`、`/tmp/postgate2/chain/` |
| selfhost_status 真跑 | `/tmp/postgate2/selfhost_status_new.log` |
| 生成器重采集复验 | `/tmp/postgate2/gen_status_run.log` |
| qlmc_test 全量 | `/tmp/postgate2/qlmc_test2.log` |
| check_bad / frame_slots | `/tmp/postgate2/cg_check_bad.out`、`/tmp/postgate2/frame_slots.log` |
| gate_all aux | `/tmp/postgate2/gate_aux.log`、`/tmp/postgate2/gate_aux.json` |
| 文档归一化证明 | `/tmp/postgate2/normalize_generated.py`（输出见 §2.4） |
