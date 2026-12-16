# STATUS-DOC-REFRESH-REPORT —— `06-status` 机器生成区块漂移清零（task-64）

> 日期：2026-12-15（UTC）
> 工作树：`/root/Quelmara/wt-gatestat`（分支 `gatestat`，基于 master `60bd286`）
> 编译器：worktree `build/qlmc.exe`，md5 `94e85119fc166f2665741d65f3761897`（从主树原样复制，未重建/未改动）
> 宿主：`Linux-7.0.0-44-generic-x86_64 / Python 3.14.4`
> 定级：**文档真实性缺陷 + 门禁完整性缺口**（不是格式问题）

## 0. 一句话结论

`gate_all` 收的 8 项全部通过**并不等于**"所有门禁全绿"。`gate_all` 之外的
`check_status_doc.py --run-fast`（真漂移档）在本轮 master 上 **rc=1**：
`docs/06-status.md` 的自称"全部实测数字的唯一出处"的三个机器生成区块，
连同其输入 `docs/status-results.json`，**停留在 2026-12-13（`3cf7658`/`121f404`）**，
把编译器规模少报了 17 469 行（`bootstrap/qlmc/qlmc.qma` 文档 28 723 行 vs 实测 46 192 行）。

本轮用**真跑采集**（8 个 fast 档套件，约 59 s）重生成三个区块并刷新结果 JSON：

| 门禁 | 修前 | 修后 |
|---|---|---|
| `python3 tools/dev/check_status_doc.py` | rc=0（结构档，看不到漂移） | **rc=0** |
| `python3 tools/dev/check_status_doc.py --run-fast` | **rc=1（14 处）** | **rc=0** |
| `python3 tools/dev/gen_status_doc.py --check` | rc=0 | **rc=0** |
| `python3 tools/dev/gen_status_doc.py --check --run --tier fast` | **rc=1（14 处）** | **rc=0** |
| `python3 tools/dev/check_docs.py` | rc=0 | **rc=0** |

生成区块之外的人工文字**一个字节都没动**（§5 有机器证明）。heavy 档套件本轮**没有重跑**，
其表格行保留旧采集与其真实 commit 戳（§6 说明原因与下次口径）。

## 1. 修前复现（原始输出）

在 master `de40727`（当时的 HEAD）上，两条等价命令都红：

```bash
python3 tools/dev/check_status_doc.py --run-fast ; echo "RC=$?"
python3 tools/dev/gen_status_doc.py --check --run --tier fast ; echo "RC=$?"
```

真实输出（节选，日志 `/tmp/sweep11/status_drift.log`）：

```
FAIL：docs/06-status.md 的机器生成区块与 docs/status-results.json 不一致（14 处）
      文档：**71 个模块 / 660 个公开声明全部有 doc comment**
      结果：**78 个模块 / 834 个公开声明全部有 doc comment**
      文档：**PASS 354 条**（354 个源文件，跳过 17）
      结果：**PASS 440 条**（440 个源文件，跳过 17）
      文档：| 语法 | ✅ 自举 | 2424 | 记号 → AST（Node 表） |
      结果：| 语法 | ✅ 自举 | 3578 | 记号 → AST（Node 表） |
      …（更多差异已省略）
WARN：结果采集于 commit 121f404，HEAD 是 60bd286 —— 数字可能过期
RC=1
```

结构档（不带 `--run-fast`）在同一份文档上是 **rc=0**：它只比"文档区块 ↔ 结果 JSON"，
而两者是**一起过期**的，所以它发现不了这种漂移。这正是本缺陷长期存在的原因：
`gate_all` 收的是结构档，CI 也只跑结构档。

## 2. "14 处"的真实构成与逐行对照

`_check_block()` 的计数口径不是"逐行"：`test-suites` 按每套件的
「结果 / 命令」两列各计一次（采集时间戳列不参与门禁），`selfhost`/`artifacts`
按行计且到 8 条就截断。所以 **14 = 4（套件结果列）+ 1（artifacts）+ 9（selfhost 8 行 + 省略行）**。
对生成区块做真正的逐行 diff 是 **19 行**（其中 17 行是数字变化，2 行只变采集时间戳）。
下面按块列全（`git show HEAD:docs/06-status.md` → 修复后）：

### 2.1 `test-suites` 区块（数字 4 处 + 采集戳 2 处）

| 套件 | 文档（2026-12-13） | 实测（2026-12-15） |
|---|---|---|
| 词法器对拍 | 447 / 453 文件 / SKIP 6 | **565 / 572 文件 / SKIP 7** |
| 声明级 AST 对拍 | 354 / 354 文件 / 跳过 17 | **440 / 440 文件 / 跳过 17** |
| 文档生成门禁 | 71 模块 / 657 公开函数（内部 548） | **78 模块 / 831 公开函数（内部 619）** |
| doc comment 覆盖 | 71 模块 / 660 公开声明 | **78 模块 / 834 公开声明** |
| 函数体 dump 对拍 | SKIP，`3cf7658` | SKIP（数字不变，仅采集戳更新） |
| 发射层确定性对拍 | 10 通过，`3cf7658` | 10 通过（数字不变，仅采集戳更新） |

### 2.2 `artifacts` 区块（1 处）

| 程序 | 文档 | 实测 |
|---|---|---|
| `examples/hello.qma` → `hello.exe` | 12,288 B | **12,800 B** |

### 2.3 `selfhost` 区块（数字 12 处）

| 项 | 文档 | 实测 | 差 |
|---|---|---|---|
| 词法 起始行 | 486 | **498** | +12 |
| 语法 起始行 | 2424 | **3578** | +1154 |
| 降级/IR 起始行 | 6501 | **9778** | +3277 |
| 优化 起始行 | 12391 | **19535** | +7144 |
| 寄存器分配 起始行 | 12957 | **20093** | +7136 |
| x86-64 编码 起始行 | 15816 | **24310** | +8494 |
| ELF64 写出 起始行 | 27521 | **43590** | +16069 |
| PE32+ 写出 起始行 | 27573 | **43661** | +16088 |
| AArch64 后端（仅 Python） | 805 行 | **854 行** | +49 |
| C99 交叉验证后端（仅 Python） | 8203 行 | **8736 行** | +533 |
| stage-0 参考编译器（仅 Python） | 14383 行 | **15383 行** | +1000 |
| 汇总行 | 核心 33544 / stage-0 38264 / 自举占比 46.7% / qlmc.qma 28723 行 | **核心 51013 / stage-0 40352 / 自举占比 55.8% / qlmc.qma 46192 行** | 编译器少报 17 469 行 |

> 注意方向：文档数字**全部偏小**，说明不是"某次改动忘了更新一行"，而是
> 三个区块从 2026-12-13 起就没再重采集过。v5.55→v5.59 期间编者一直在写
> `06-status.md` 的人工节（版本状态、性能、门禁叙述），但生成区块的
> `--run` 采集没跟上——结构档永远绿，所以一直没被发现。

## 3. 修法（真跑采集，不手改）

唯一改动方式：让生成器**真跑**8 个 fast 档套件并重渲染，人工文字不碰。

```bash
cd /root/Quelmara/wt-gatestat
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/xdg
python3 tools/dev/gen_status_doc.py --run --tier fast
```

本轮真实采集（日志 `/tmp/sweep11/regen.log`）：

| 套件 | 结果 | 耗时 |
|---|---|---|
| lexdiff | 565 通过 / 0 失败（572 文件，跳过 7） | 8.0 s |
| parsediff | 440 通过 / 0 失败（440 文件，跳过 17） | 19.3 s |
| bodydiff | SKIP（缺前置产物 `build/_qp.qex`，与修前同因） | 0.0 s |
| emitdiff | 10 通过 / 0 失败 | 18.4 s |
| gen_stdlib_doc | 78 模块 / 831 公开函数（内部 619） | 0.2 s |
| doc_std_missing | 78 模块 / 834 公开声明 | 0.2 s |
| selfhost_status | 阶段自举：8 个阶段全部成立；端到端自举不动点成立；核心 51013 行 / stage-0 40352 行；qlmc.qma 46192 行 | 10.3 s |
| artifacts | `hello.exe` 12,800 B；`ls.exe` 8,192 B | 0.4 s |

写入结果：`已写入 docs/status-results.json`、`已更新 docs/06-status.md 的 3 个机器生成区块`。

变更规模：

```
 docs/06-status.md        | 20 ++++++++++----------
 docs/status-results.json | 55 +++++++++++++++++++++++------------------------
 2 files changed, 75 insertions(+), 75 deletions(-)   # 行数不变（10793 → 10793）
```

## 4. 修后验收（逐条 rc=0，真实输出）

```bash
$ python3 tools/dev/gen_status_doc.py --check                                    # RC=0
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）

$ python3 tools/dev/check_status_doc.py                                         # RC=0
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）
PASS：check_status_doc（结构档）—— 06-status 机器生成区块无漂移

$ python3 tools/dev/check_status_doc.py --run-fast                               # RC=0（真漂移档）
PASS：check_status_doc（重跑 fast 档）—— 06-status 机器生成区块无漂移

$ python3 tools/dev/gen_status_doc.py --check --run --tier fast                  # RC=0
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）

$ python3 tools/dev/check_docs.py                                               # RC=0
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

相关回归（同工作树）：

```bash
$ python3 tools/dev/check_names.py                                               # RC=0
PASS：无旧名残留（内容与路径）、无旧扩展名残留、C 运行时符号自洽
$ python3 tools/dev/backlog_gen.py --check                                       # RC=0
PASS：docs/BACKLOG.md 与真实枚举一致
$ python3 tools/dev/check_cases.py --strict --max-gap 108                        # RC=0
RATCHET PASS：104 个已知缺口 <= 基线 108
```

> `check_status_doc --run-fast` 与 `gen_status_doc --check --run --tier fast`
> 都会**重跑** fast 档（各约 40–60 s）。本报告在修复后各跑了一次，两次都
> rc=0；这两条是本缺陷的**唯一能发现它的档位**。

## 5. 机器证明：只动了生成区块

把两份 `docs/06-status.md`（HEAD 版与修复后版）的三个
`<!-- BEGIN GENERATED: ... -->` / `<!-- END GENERATED: ... -->` 区块
同时替换成固定占位符后逐字节比较，结果：

```
masked_equal: True
old_lines: 10793 new_lines: 10793
```

即：**区块外人工文字 0 字节变化**，行数完全相同。脚本 `/tmp/sweep11/mask.py`，
复跑方式：

```bash
git show HEAD:docs/06-status.md > /tmp/old.md
python3 /tmp/sweep11/mask.py    # 断言：区块外文本相等
```

`docs/status-results.json` 的改动同理：它由生成器在 `--run` 后整体写入，
差异只有 fast 档 8 个套件的结果与其 provenance（`updated_at`/`commit`/`host`）；
heavy 档 12 个套件的 `commit: 121f404` 记录**原样保留**。

## 6. 未重跑 heavy 档（如实说明）

本轮**没有**重跑 heavy 档（`qlmc_test`、`elf_diff`、`gfx_test`、`bootstrap_test`、
`run_win_tests` 等），原因两点：

1. 耗时：heavy 档是数十分钟级，且 `qlmc_test`/`elf_diff` 需要独占负载才可信；
   当时机器上还有两个编译器优化任务在跑基准（loadavg ≈ 8.75/24 核），
   重跑既慢又会反过来污染它们的 min-of-5。
2. 本缺陷的 14 处漂移**全部**来自 fast 档 8 个套件（§2 已逐项对上），
   heavy 档不在这次 FAIL 的构成里。为了不制造"半新半旧还自称全量"的假象，
   heavy 行**保留旧采集与其 commit 戳**（表格 `采集` 列可见 `3cf7658`/`121f404`），
   文档读者能一眼分辨哪一行是哪天采的。

下次全量采集（由 Lead 在独占机器时执行，约数十分钟）：

```bash
python3 tools/dev/gen_status_doc.py --run --tier all
python3 tools/dev/check_status_doc.py --run-fast   # 复验
```

> 现状提示：heavy 行里的 `qlmc_test` 仍是 2026-12-13 采集的 282 条，
> 而 v5.59 的 FINAL-GATE 记录为 734 通过。这是"未重采集"而不是"回归"，
> 报告与 JSON 的 commit 戳都写明来源；本轮不把它改成别人的数字（不借用未复核数据）。

## 7. 根因与建议（防止再次发生）

**根因**：`06-status.md` 的生成区块有两个档位——结构档（<0.1 s，只比文档 ↔ JSON）
与真漂移档（`--run-fast`，约 40–60 s，真跑再比）。`gate_all` 与 CI 都只接了结构档；
当"文档 + JSON 一起过期"时，结构档恒绿，漂移只能靠人肉发现。历史上
`check_status_doc` 被登记为 E07 门禁（BACKLOG），但没人定期跑它的真漂移档。

建议（按优先级）：

1. **（低成本，推荐）** 在 `gate_all` 的 aux 层之外再加一条 **opt-in** 的
   `status_run` 项（只在 `--deep`/`--tier deep` 时跑，约 40 s），不要塞进默认秒级层——
   默认层要保证 <1 min。这条不建议由本任务改 `gate_all.py`（写域属 task-63）。
2. **每个版本收口时**（发版/最终门禁）固定执行
   `python3 tools/dev/gen_status_doc.py --run --tier all`，把 heavy 行也刷新，
   避免重现"结构档绿、数字过期"的组合。
3. 若要更早发现，可在 CI 的 nightly（而非每个 PR）跑 `--run-fast`。

**与 task-63 的边界**：task-63 负责把 `names/origin/ledger/ledger_status/stdlib_doc/
builtin_arity/op_names/status_doc/std_import/std_elf_lib` 接进 `gate_all` 的 aux 层
（`tools/dev/gate_all.py`、ci.yml、docs/reports/GATE-AUX-REPORT.md），其 aux 的 `status_doc`
是结构档（当前 rc=0）。本任务**不碰** `gate_all.py`/`ci.yml`/`docs/reports/GATE-AUX-REPORT.md`，
只修它看不到的真漂移数据；任务分工已与 helper-10 互相确认。
`docs/06-status.md` 与 task-57/62 的写域有重叠，但本条只动 `BEGIN GENERATED` 区块，
合并时以生成器输出为准（§5 已证明区块外 0 字节变化）。

## 8. 复跑清单（全部真实可跑）

```bash
cd /root/Quelmara/wt-gatestat
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/xdg

# 1) 修前漂移（在 master 旧 HEAD 上）：期望 rc=1、14 处
python3 tools/dev/gen_status_doc.py --check --run --tier fast

# 2) 重采集 + 重渲染
python3 tools/dev/gen_status_doc.py --run --tier fast

# 3) 修后验收：四条都应为 rc=0
python3 tools/dev/gen_status_doc.py --check
python3 tools/dev/check_status_doc.py
python3 tools/dev/check_status_doc.py --run-fast
python3 tools/dev/check_docs.py

# 4) 区块外未改动（机器证明）
git show HEAD:docs/06-status.md > /tmp/old.md && python3 /tmp/sweep11/mask.py
```

## 9. 文件清单

| 文件 | 变更 |
|---|---|
| `docs/06-status.md` | 只改 3 个 `BEGIN/END GENERATED` 区块（20 行；区块外 0 字节） |
| `docs/status-results.json` | fast 档 8 套件结果 + provenance 刷新（heavy 12 套件的记录原样保留） |
| `docs/reports/STATUS-DOC-REFRESH-REPORT.md` | 本报告（新增） |

未改：`bootstrap/`、`std/`、`tests/`、`bench/`、`tools/dev/gate_all.py`、`VERSION`、任何他人工作树。
