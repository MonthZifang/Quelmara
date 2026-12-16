# GATE-AUX-REPORT —— gate_all 补齐"台账/一致性"辅助门禁（task-63）

> 日期：2026-12-15（UTC）　分支 `gateaux`（基于 master `dd1e99b`）　写入域：`tools/dev/gate_all.py`、`.github/workflows/ci.yml`、本报告
> 一句话：`gate_all` 从 **8 项** 扩到 **8 项主门禁 + 10 项 aux**（默认同跑，`--no-aux` 回退旧口径）；
> `--only aux` 实跑 **10 PASS / 0 FAIL / 0 SKIP**（39.65s，rc=0）；CI 补上 `backlog_gen.py --check`。
> 本任务**不改任何判据、不加任何豁免**；第一次真跑就抓到一条红并当场修掉（见 §3.3）。

## 0. 结论

| 项 | 修前 | 修后 |
|---|---|---|
| `gate_all --list` 项数 | 8（`docs`…`gfx_test`） | 18（8 `[main]` + 10 `[aux]`） |
| 默认一条命令覆盖 | 门禁主体（编译/差分/图形） | 门禁主体 **+ 台账/静态一致性** |
| `--only aux` 实跑 | （不存在） | **10 PASS / 0 FAIL / 0 SKIP**，rc=0，39.65s |
| CI 生成器一致性 | 只跑 `backlog_status`（查台账自身） | 增加 `backlog_gen.py --check`（查生成器 ↔ 真实枚举） |
| 判据/豁免 | — | **未改判据、未加豁免、未跳过任何项** |

## 1. 为什么需要（证据）

v5.59 发布 HEAD 之后，`docs/reports/LEDGER-RED-REPORT.md` 记录了两条**不在 gate_all 8 项里**的红：

1. `backlog_gen.py --check` FAIL：`docs/BACKLOG.md` 没有随源码行号（+70 行）与 CASE 注册数（177→178）重生成。
   DEFECTS2 分支上的"PASS"在 master HEAD 上已不成立。
2. `check_names.py` FAIL 5 处：历史报告里对旧工程名/旧扩展名的**有意引用**触发了字面量匹配（不是代码残留）。

后果很具体：

- `FINAL-GATE.md` 附录 D 的"8/8 PASS"与"台账/静态一致性全绿"**不是同一件事**；主层全部通过时，集成后仍能出现台账红，
  只能靠人肉复跑发现（v5.58 审计的 docs 红、v5.59 的 ledger/names 红，已经连续两次）。
- 其中第 1 条**连 CI 也没有**：CI 的台账步骤只跑 `backlog_status.py`（它只查台账**自身**：总数/五元组/✅ commit/去重），
  生成器与真实枚举不一致时它仍然是绿的。
- `docs/reports/LEDGER-RED-REPORT.md` §3 给出了"接进 CI/gate_all"的建议，但该任务按其 write scope 只做了建议、没有实施。本任务实施。

## 2. 改动

### 2.1 `tools/dev/gate_all.py`：新增 aux 层（10 项，默认同跑）

| # | id | 命令 | 依赖 | 本机耗时 |
|---:|---|---|---|---|
| 9 | `names` | `python3 tools/dev/check_names.py` | — | 0.75s |
| 10 | `origin` | `python3 tools/dev/check_origin.py` | — | 3.12s |
| 11 | `ledger` | `python3 tools/dev/backlog_gen.py --check` | — | 5.42s |
| 12 | `ledger_status` | `python3 tools/dev/backlog_status.py` | — | 0.09s |
| 13 | `stdlib_doc` | `python3 tools/dev/gen_stdlib_doc.py --check --require-doc` | — | 0.21s |
| 14 | `builtin_arity` | `python3 tools/dev/check_builtin_arity.py` | — | 0.11s |
| 15 | `op_names` | `python3 tools/dev/check_op_names.py` | — | 0.10s |
| 16 | `status_doc` | `python3 tools/dev/check_status_doc.py` | — | 0.27s |
| 17 | `std_import` | `python3 tools/dev/check_std_import.py` | — | 18.41s |
| 18 | `std_elf_lib` | `python3 tools/dev/check_std_elf_lib.py --strict --max-gap 13` | `build/qlmc.exe` + wine | 11.17s |

设计取舍：

- **默认同跑**：目的就是消灭"漏跑"，所以不做成 opt-in；`--no-aux` 精确回退旧口径（只跑 8 项主门禁），
  历史文档里的"8 项门禁"是 v5.59 快照口径，本脚本现在默认 18 项。
- `--only aux` 一次跑全 10 项；`--only names,ledger` 等显式列表语义不变。
- `--list` 每行标 `[main]`/`[aux]`；JSON 摘要每个 item 带 `tier` 字段，顶层 `tiers` 给 main/aux 分组计数
  （便于 CI/宿主脚本消费，不破坏既有 `counts`/`items` 结构）。
- `COMPILER_GATES` 增加 `std_elf_lib`：该项用 `build/qlmc.exe` 编 ELF，`--compiler` 会被装到该路径；
  缺编译器时 gate_all 按既有逻辑 rc=2 明确报错，**不静默 SKIP**。
- 判据完全沿用主层：rc=0 才 PASS、超时 FAIL、SKIP≠PASS 且单独计数；aux 项只是"补跑"，不是放宽/替代 CI。

为什么选这 10 项：① 都有"集成后才红 / 长期红"的历史（`ledger`、`names`、`std_elf_lib`、`std_import` 都得过红）；
② 秒级、只读、无副作用；③ 不依赖 Xvfb/qemu。

### 2.2 `.github/workflows/ci.yml`

在两个 job 的"门禁（改名残留 / 原创性 / 文档漂移 / 夹具注册）"步骤里，`backlog_status.py` 之后各补一行：

```yaml
          python tools/dev/backlog_gen.py --check
```

`yaml.safe_load` 语法校验通过；本机无法执行 GitHub Actions，因此 CI 的实跑结论留待下次 push 观察（见 §6）。

## 3. 实跑证据

### 3.1 清单：修前 8 → 修后 18

修前（`git show master:tools/dev/gate_all.py --list`）：

```
1. docs         文档门禁（过期断言/索引/版本号同源）
2. cases        夹具注册门禁（--strict --max-gap 108）
3. static_words static_word 槽位登记门禁
4. bad          负向用例门禁（两侧都拒绝）
5. qlmc_test    qlmc 全套差分（PE，wine）
6. bootstrap    自举不动点（q1 == q2）
7. elf_diff     ELF 差分（stage-0 native vs qlmc elf）
8. gfx_test     三端图形接口判据（AGFX）
```

修后（`python3 tools/dev/gate_all.py --list`，18 行）：

```
 1. [main] docs         文档门禁（过期断言/索引/版本号同源）
 2. [main] cases        夹具注册门禁（--strict --max-gap 108）
 3. [main] static_words static_word 槽位登记门禁
 4. [main] bad          负向用例门禁（两侧都拒绝）
 5. [main] qlmc_test    qlmc 全套差分（PE，wine）
 6. [main] bootstrap    自举不动点（q1 == q2）
 7. [main] elf_diff     ELF 差分（stage-0 native vs qlmc elf）
 8. [main] gfx_test     三端图形接口判据（AGFX）
 9. [aux ] names        旧名/旧扩展名残留（check_names）
10. [aux ] origin       依赖原创性（check_origin）
11. [aux ] ledger       BACKLOG 生成器一致性（backlog_gen --check）
12. [aux ] ledger_status BACKLOG 台账五元组（backlog_status）
13. [aux ] stdlib_doc   std 文档与源码一致（gen_stdlib_doc --check）
14. [aux ] builtin_arity 内建实参个数表（check_builtin_arity）
15. [aux ] op_names     opcode 名字表（check_op_names）
16. [aux ] status_doc   06-status 机器区块漂移（check_status_doc 结构档）
17. [aux ] std_import   std 模块单独可导入（check_std_import）
18. [aux ] std_elf_lib  std ELF 库覆盖棘轮（65 必过 / 13 已声明）
```

### 3.2 aux 真跑：10/10（39.65s，rc=0）

```bash
python3 tools/dev/gate_all.py --only aux \
  --compiler /root/Quelmara/Quelmara/build/qlmc.exe \
  --workdir /tmp/gateaux
```

摘要（工具原输出）：

```
== 汇总：10 PASS / 0 FAIL / 0 SKIP ==（总耗时 39.65s）
== [aux] 10 PASS / 0 FAIL / 0 SKIP ==
  PASS  names        [aux] 0.75s
  PASS  origin       [aux] 3.12s
  PASS  ledger       [aux] 5.42s
  PASS  ledger_status [aux] 0.09s
  PASS  stdlib_doc   [aux] 0.21s
  PASS  builtin_arity [aux] 0.11s
  PASS  op_names     [aux] 0.10s
  PASS  status_doc   [aux] 0.27s
  PASS  std_import   [aux] 18.41s
  PASS  std_elf_lib  [aux] 11.17s
```

各项工具原文结论（日志 `/tmp/gateaux/logs/<id>.log`）：

| id | 工具原文结论 |
|---|---|
| `names` | PASS：无旧名残留（内容与路径）、无旧扩展名残留、C 运行时符号自洽 |
| `origin` | PASS：仅依赖标准库、无外部运行时特征、无第三方产物（自有 Python 94689 行） |
| `ledger` | PASS：docs/BACKLOG.md 与真实枚举一致 |
| `ledger_status` | PASS：总数 / 五元组 / 状态 / commit / 去重 / 已删除一节 全部成立（309 条，A=78 B=97 C=109 D=8 E=16 P0=1） |
| `stdlib_doc` | PASS：78 个模块 / 831 个公开函数（内部 619），文档与源码一致 |
| `builtin_arity` | PASS：分派 109 个内建，表 86 项，豁免 23 项 |
| `op_names` | PASS：96 项，编号 0..95 逐项对上，空洞 [0] 已登记 |
| `status_doc` | PASS（结构档）：06-status 机器生成区块无漂移（另有非阻断 WARN，见 §6.3） |
| `std_import` | PASS：78 个 std 模块全部可单独 import 并构建，且都有 pub 导出 |
| `std_elf_lib` | PASS：必过 65/65；已声明缺口 13 <= 上限 13（棘轮：没有新增缺口） |

### 3.3 第一次真跑就抓到一条红（证明 aux 不是橡皮章）

aux 层第一次实跑时，`names` 项 **rc=1**：本任务第一版 docstring 里，把 aux 的 `names` 项注释成了
"旧名/`.<旧扩展名>` 残留"——其中旧扩展名的字面量触发了 `check_names` 的旧扩展名匹配（与本仓库
`LEDGER-RED-REPORT` 里"历史报告措辞触发匹配"是**同一类坑**）。日志原文（触发串在本报告中刻意不重复，
避免再次触发同一匹配）：

```
[1/4] 旧名残留（...）
  [残留] tools/dev/gate_all.py:21: 9. names  python3 tools/dev/check_names.py ...（该行命中旧扩展名字面量）
...
FAIL：1 处问题
```

同一 commit 内把措辞改成"旧扩展名"后转绿（check_names PASS）。这条现场记录同时说明两件事：

1. aux 层是**真跑判据**，不是把命令接上就完事；
2. `check_names` 的旧扩展名匹配是字面量级的，写文档时必须避开原串（本报告与 docstring 均已处理）。

### 3.4 主层未破坏（回归）

```bash
python3 tools/dev/gate_all.py --only docs,cases,static_words
# == 汇总：3 PASS / 0 FAIL / 0 SKIP ==（3.02s）  rc=0

python3 tools/dev/gate_all.py --no-aux --only docs
# == 汇总：1 PASS / 0 FAIL / 0 SKIP ==（0.66s）  只跑 docs 一项，旧口径生效
```

JSON 摘要结构（`--only names,ledger,stdlib_doc --json`）：

```
counts {'pass': 3, 'fail': 0, 'skip': 0}
tiers  {'aux': {'pass': 3, 'fail': 0, 'skip': 0}}
items  [('names', 'aux', 'PASS'), ('ledger', 'aux', 'PASS'), ('stdlib_doc', 'aux', 'PASS')]
exit   0
```

其它校验：`python3 -m py_compile tools/dev/gate_all.py` OK；`.github/workflows/ci.yml` 的 `yaml.safe_load` OK；
`grep -c "backlog_gen.py --check" .github/workflows/ci.yml` = 2（两个 job 各一条）。

## 4. 复跑命令

```bash
# 清单（8 main + 10 aux）
python3 tools/dev/gate_all.py --list

# 只跑 aux 层（约 40s；需要编译器的那项用 --compiler 指定）
python3 tools/dev/gate_all.py --only aux --compiler build/qlmc.exe --workdir /tmp/gateaux

# 旧口径（只跑 8 项主门禁）
python3 tools/dev/gate_all.py --no-aux --compiler build/qlmc.exe

# 全量（18 项；qlmc_test/elf_diff/... 约 30 分钟）并落 JSON 摘要
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --json-out /tmp/gate.json
```

原始日志：`/tmp/gateaux/logs/*.log`（aux 10 项）。

## 5. 文件与提交

| 文件 | 改动 |
|---|---|
| `tools/dev/gate_all.py` | aux 层 10 项、`--no-aux`/`--only aux`、`--list` 分层、JSON `tier`/`tiers`、`COMPILER_GATES` 加 `std_elf_lib`、docstring 同步 |
| `.github/workflows/ci.yml` | 两个 job 的台账步骤各补 `python tools/dev/backlog_gen.py --check` |
| `docs/reports/GATE-AUX-REPORT.md` | 本文件 |

commit：分支 `gateaux` 的 tip（本任务单 commit，`git log -1 --format=%H gateaux` 可查；基于 master `dd1e99b`）。不改编译器/`std`/`tests`/`bench`/`VERSION`，不碰他人工作树。

## 6. 边界与未做（如实）

1. **CI 未真跑**：本机没有 GitHub Actions runner，`ci.yml` 只做了 YAML 语法校验；实际 CI 结论要等下一次 push 观察。
   这一步不能写"已验证"。
2. **aux ≠ 全部门禁**：本任务只消除"台账/静态一致性"的漏跑。以下重项仍是独立命令，**没有**并入 `gate_all`：
   `tools/dev/run_a64_gates.sh`（A64/图形/统一核心 8 级，含 `check_ucore_parity`）、
   `tests/auto_vec_test.py`、`tests/auto_vec_dot_test.py`、`tests/run_win_tests.py`、`tools/dev/check_frame_slots.py`、
   `tools/dev/bench_gate.py` / `tools/dev/perf_vs_c.py`（性能）。把它们塞进快层会破坏"秒级、无 Xvfb/qemu"的选材前提。
3. **`status_doc` 的非阻断 WARN 不在本任务修**：`check_status_doc` 结构档 PASS，但打印
   "结果采集于 commit `121f404`，HEAD 是 `dd1e99b` —— 数字可能过期"。队友（helper-11，task-64 / 分支 `gatestat`）
   已实测到更深一层：`--run-fast` 真跑档 rc=1、14 处数字不一致（机器区块停在 2026-12-13），正在独立工作树重采集
   `docs/status-results.json` 与 `docs/06-status.md` 生成区块。**本任务不碰那两个文件**（避免冲突），
   aux 层仍用结构档（<0.1s，检查"区块↔结果 JSON"一致性）；等 task-64 落地后结构档即可反映新数字。
   这是"数字采集时点"问题，不是判据问题；本任务不掩盖、如实留在日志里。
4. **全量 18 项未在本任务重跑**：主门禁的 `qlmc_test`/`elf_diff` 约 30 分钟，且当前有队友正在跑性能基线与编译器改造
   （避免计时污染）。主层最近一次实测见 `FINAL-GATE.md` 附录 D（8/8 PASS）；本任务只回归了 3 个纯文本项（§3.4），
   没有改动任何主层命令或判据。
5. **不假绿**：本任务没有放宽/删除任何判据，没有新增 `legacy-ok` 之类的豁免；第一次真跑红的项是改代码修掉的，
   不是改门禁绕过的。
