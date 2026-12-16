# v5.59 集成后补门禁红清零（task-59）

> 目标锚：`goal-418dd742` 的"所有改动合入 master 并通过门禁 + 新增红项 = 0"。
> 本任务只收**不在 `tools/dev/gate_all.py` 8 项里**的两条台账/文本门禁红；
> 不动编译器 / std / tests / VERSION，不改任何门禁判据。

- 基准 HEAD：`e324f9a`（v5.59 发布后，RELEASE/06-status 收口提交）
- 工作树：`/root/Quelmara/wt-ledgerred`（分支 `ledgerred`，基于上述 HEAD）
- 日期：2026-12-15（UTC）
- 复跑环境：`python3` 3.14.4；两条门禁都不需要 wine / gcc / Xvfb

---

## 1. 修前：两条红（master HEAD `e324f9a` 实测）

### 1.1 `tools/dev/backlog_gen.py --check` → FAIL

```text
$ python3 tools/dev/backlog_gen.py --check
真实枚举：A=78 B=97 C=109 D=8 E=16 P0=1 → 总 309
B-diff 覆盖：已注册 177 / 未注册 97 （零引用 11，需平台 53）
...
FAIL：docs/BACKLOG.md 与真实枚举不一致；请运行 --write 重生成
rc=1
```

根因（**集成顺序**，不是生成器 bug）：

1. `docs/BACKLOG.md` 是 defects2 分支在 `6f5ac18` 上生成的，该分支的 fork 点在
   v5.59 五个优化合并**之前**：分支树里 `bootstrap/qlmc/qlmc.qma` 是
   **45,548 行**，合并进 master 后是 **46,191 行**（+643 行）。
   生成器把每个 C-builtin 的 `bootstrap/qlmc/qlmc.qma:L<行号>` 写进表里，
   行号整体后移后 `--check` 的**逐字节**比较必然红。
2. 同一时段 master 还合并了 `f5f9734`（strrt）新增的 `tests/str_runtime.qma`
   并注册进 `tests/qlmc_test.py:1176`，B-diff 的"已注册"对象 177 → 178、
   合计 274 → 275（生成器统计口径，见 §2.1 的逐行证明）。
3. `backlog_status.py` 仍是 PASS：它只校验五元组/总数/状态/commit/去重，
   不看行号数字是否与源码同步 —— 所以这条红只有 `--check` 能抓到。

> 影响：`docs/reports/DEFECTS2-REPORT.md` §6.1 写的"`backlog_gen.py --check` PASS" 在
> **分支内**成立，合并后已不成立（该报告行已在 §2.2 按历史报告口径加注）。

### 1.2 `tools/dev/check_names.py` → FAIL 5 处

<!-- legacy-ok:begin：下方为修前门禁原始输出，含旧名字面量，属证据转述 -->
```text
$ python3 tools/dev/check_names.py
检查 2514 个受版本控制的文件 …
[1/4] 旧名残留（rosoto / Rosoto / ROSOTO）
  [残留] docs/reports/A64-F64-IMPL-REPORT.md:355: ...
  [残留] docs/reports/DEFECTS2-REPORT.md:310: ...
  [残留] docs/reports/GAPS-SYNC-REPORT.md:165: ...
  [残留] docs/reports/GFX-PRESENT-REPORT.md:255: PASS：无旧名残留（内容与路径）、无 .ros、C 运行时符号自洽
  [残留] docs/reports/GFX-WINTITLE-REPORT.md:258: ...
FAIL：5 处问题
rc=1
```
<!-- legacy-ok:end -->

根因（**文档里转述门禁结果**，不是代码残留）：

- `docs/reports/GFX-PRESENT-REPORT.md:255` 是一行"门禁输出"引用，正文写了 `无 .ros`；  <!-- legacy-ok：引用旧扩展名字面量以说明误报 -->
  `check_names` 的内容扫描同时匹配旧扩展名 `\.ros\b`（`residue_hits()` 里  <!-- legacy-ok：同上，正则字面量本身含旧扩展名 -->
  `OLD_EXT`），于是这行描述**被自己命中**。
- 另外 4 份历史报告（A64-F64-IMPL / DEFECTS2 / GAPS-SYNC / GFX-WINTITLE）
  在记录"这条门禁是红"时引用了旧工程名 `rosoto`，同样被命中。  <!-- legacy-ok：转述旧工程名 -->
- 这条红在 v5.58 / v5.59 的多个报告里都被登记为"既有红、非本轮"，一直
  没有收口；`check_names` 只有 `--self-test` 覆盖，不在任何日常门禁里。

---

## 2. 修法（只动文档，不改判据）

### 2.1 重生成 `docs/BACKLOG.md`

```bash
cd /root/Quelmara/wt-ledgerred
python3 tools/dev/backlog_gen.py --write
```

| 项 | 值 |
|---|---|
| 修前 md5 | `f5892c0ea601d2f219b1ec05fcbe1070` |
| 修后 md5 | `df9856ba51937f94dd0546d24f7aac46` |
| `git diff --stat` | `docs/BACKLOG.md \| 222 ++++++++++++++++----------------` |
| 行数 | 修前 594 行 / 修后 594 行（无增删行） |

**逐行证明"只刷新了行号与两个统计数"**（对 `HEAD:docs/BACKLOG.md` 与
新生成文件做同行号比较，把 `L<数字>` 全部归一成 `L#`）：

```text
lines: 594 594
changed lines: 111
non-line-number changes: 2
161 | 已注册（`CASES`） | 177 | ... |  ->  178
165 | **合计** | **274** | | |      ->  **275**
```

即 109 行是 C-builtin 的 `qlmc.qma:L####` 行号刷新（分支 45,548 行 →
合并后 46,191 行），另 2 行是 B 统计数（新增 `tests/str_runtime.qma` 已注册
→ 177/274 变 178/275）。A/B/C/D/E/P0 任务总数仍为 **309**，
`backlog_status.py` 修后仍 PASS。

### 2.2 5 处旧名引用

- `docs/reports/GFX-PRESENT-REPORT.md:255`：把代码块里的 `无 .ros` 改写成  <!-- legacy-ok：引用修前原文 -->
  `无旧扩展名残留`（表述更准确，且不再含旧扩展名字面量）。
- 其余 4 行是**历史报告对旧名门禁结果的引用**，按 `check_names` 的既有机制
  在行尾加 `<!-- legacy-ok: 历史报告对旧名门禁结果的引用，非代码残留 -->`
  （先例：`docs/02-language.md:14`、`tools/stage0/qlm.py:49`、`tools/dev/qlm.py`
  与 `docs/versions/archive/pre-v1.18-changelog.md` 的 `legacy-ok:begin/end`）。

| 文件:行 | 处理 |
|---|---|
| `docs/reports/GFX-PRESENT-REPORT.md:255` | 改写成"无旧扩展名残留" |
| `docs/reports/A64-F64-IMPL-REPORT.md:355` | 行尾 `legacy-ok` |
| `docs/reports/DEFECTS2-REPORT.md:310` | 行尾 `legacy-ok` |
| `docs/reports/GAPS-SYNC-REPORT.md:165` | 行尾 `legacy-ok` |
| `docs/reports/GFX-WINTITLE-REPORT.md:258` | 行尾 `legacy-ok` |

**没有**修改 `tools/dev/check_names.py` 的判据、正则或 `ALLOW` 名单；
`legacy-ok` 是该工具自带、且 `--self-test` 明确覆盖的"有意引用"放行机制。

---

## 3. 修后：四条门禁实测

```text
$ python3 tools/dev/check_names.py
--------------------------------------------------------
PASS：无旧名残留（内容与路径）、无 .ros、C 运行时符号自洽          rc=0

$ python3 tools/dev/backlog_gen.py --check
PASS：docs/BACKLOG.md 与真实枚举一致                               rc=0

$ python3 tools/dev/backlog_status.py
检查 docs/BACKLOG.md：309 条任务行
PASS：总数 / 五元组 / 状态 / commit / 去重 / 已删除一节 全部成立   rc=0

$ python3 tools/dev/check_docs.py
检查 749 个 Markdown 文件 …
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源  rc=0
```

（`check_docs` 计数 749 = 提交后状态，本报告已计入。`check_docs` 自身
PASS，说明没有引入 `PASS=NNN` 类越界数字。）

---

## 4. 为什么它们没被 v5.59 的门禁抓到

`tools/dev/gate_all.py --list` 的 8 项是：
`docs / cases / static_words / bad / qlmc_test / bootstrap / elf_diff / gfx_test`
（2026-12-15 HEAD 实测清单）。这两条都不在其中：

- `backlog_gen --check`（docs/BACKLOG.md 与真实枚举逐字节一致）——
  只在 task-51 的验收里被手工跑过，分支内 PASS、合并后失效；
- `check_names`（旧名/旧路径/旧扩展名门禁）—— 只有 `--self-test`，
  长期以"既有红"形式停留在多份报告里，没有进 CI/gate_all。

**建议（本任务未实施，交 Lead 决策）**：下一版把
`backlog_gen.py --check`、`backlog_status.py`、`check_names.py` 作为一个
"ledger" 第 9 项接进 `gate_all.py` / CI。本任务不动 `gate_all.py`，避免
v5.59 正在跑的 8 项门禁报告与本文档口径打架。

---

## 5. 复跑命令

```bash
cd /root/Quelmara/wt-ledgerred
python3 tools/dev/backlog_gen.py --check
python3 tools/dev/backlog_status.py
python3 tools/dev/check_names.py
python3 tools/dev/check_docs.py
```

## 6. 诚实边界

1. 4 份历史报告里仍保留旧名字面量（作为"这条门禁曾经红"的历史记录），只是
   按工具的 `legacy-ok` 机制标为"有意引用"；这不是判据放宽，`check_names`
   的 `--self-test` 仍会证明它抓得到真实残留。
2. `docs/BACKLOG.md` 是生成物：本次改动 100% 来自 `--write`，报告 §2.1 给了
   逐行证明；后续不要手改它。
3. 本任务基于 `e324f9a`；若 master 之后继续合并改 `qlmc.qma`/`CASES`，
   `backlog_gen --check` 会再次红 —— 这正是 §4 建议把它接进门禁的理由。
4. 没跑 `qlmc_test` / `elf_diff` / bootstrap：本任务只改文档与生成物，
   无代码/夹具变更；`check_docs` 与 `backlog_status` 已覆盖本次改动的形态。
5. 本报告自身在 §1.2 用 `legacy-ok:begin/end` 包住"修前原始输出"代码块，
   并对 4 行转述旧名/旧扩展名的说明加行内 `legacy-ok` —— 与 §2.2 对历史报告
   的处理同源：**引用是为了记录门禁曾经红，不是代码残留**；提交后
   `check_names` 必须重新 PASS（复跑输出见 §3，提交时的最终状态以
   `git show --stat` 与复跑为准）。
