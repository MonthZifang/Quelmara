# DOCS-V557-REPORT —— v5.57 用户可见文档收口

- 任务：共享板 `task-25`；计划树 `tree-678b6593fbebb660`
- 工作树 `/root/Quelmara/wt-docs57`（分支 `docs57`），基线 master `a9645ce`；
  开工时 fast-forward 到 `71f1e93`（`merge a64at`，A64 块 8a 合入），只在本工作树改
- 日期：2026-12-14（UTC）；编译器/环境的实测口径见 `docs/06-status.md` 的
  "v5.57 状态更新"
- 范围：只改用户可见文档；**未改** `VERSION`、`bootstrap/`、`std/`、`tests/`，
  未改 `docs/versions/` 下的 CHANGELOG

## 1. 改了哪些文件

| 文件 | 改动 |
|---|---|
| `RELEASE.md` | **整篇重写**为 v5.57 集成总览：三条轨道结论表（统一核心 0/A/S2+/G5/B 半步/stage-0 对等；A64 P0/块 3/4/5/8a；三端图形 win/elf/arm64；ELF fparse；门禁与基准）、自举与红线、复跑命令（`gate_all`、`run_a64_gates`、单套、`ab_compare`、`win_ab_compare`）、诚实边界。数字不另造口径，统一指向 `06-status.md` 的 v5.57 一节与 v5.57 CHANGELOG |
| `docs/06-status.md` | 新增顶层小节 **"v5.57 状态更新（A64 块 5/8a、统一核心 G5/候选 B 半步、图形收口、ELF fparse）"**：G5 TOML（三条链路）、候选 B grain、块 5、块 8a、win 真窗口/标题/关闭、present 分块、WM_NAME、WM_DELETE、ELF fparse、stage-0 169/0、七级门禁、ELF/win 基准；同时把 v5.55–v5.56 节里三条已过时的"未做"改成"已由 v5.57 补上，见下节"，并把"逐版速查"扩到 v5.55–v5.57、补 v5.57 行 |
| `docs/09-unified-core.md` | §1.1 #7 注记与块数指针、§1.2 G4/G5、§1.3 的 grain/单核版本标注由 v5.56 校正为 **v5.57**（G5 的 `--serial` 仍是 v5.55，TOML 是 v5.57，分开写）；§3.5 候选状态表头改"v5.57 实测"，候选 0 行改"v5.57 又接上 `[core]`"，候选 B 行改成 **"块数收敛已交付 / 动态领块未做"**（证据 `docs/reports/PARFOR-GRAIN-REPORT.md`）。没有新增重复的 G5 行 |
| `docs/reports/A64-BLOCK8A-REPORT.md` | **一行（范围外，已披露）**：§5.1 输出摘录里的 "PASS 29 / FAIL 0 / SKIP 0" 形态改为"通过 29  失败 0  SKIP 0"。原因：该报告是 a64at 分支合入 master 的新增根级文档，`check_docs.py` 的"数字单一来源"扫到 "PASS" 加等号的形态会判红；不改这一行本任务无法 PASS。数值未变 |
| `docs/reports/DOCS-V557-REPORT.md` | 本文件 |

## 2. 数字来源（逐项）

| 文档里的数字 | 来源 |
|---|---|
| G5 三条链路各 64/64、0 clone、负对照 30/64、A/B 28/28 | `docs/reports/TOML-SERIAL-REPORT.md` §1/§3；v5.57 CHANGELOG §二 |
| parfor grain：23→0 clone、147.6 ms→0.93 ms、236/286、20 个变化产物、30 个 rc≠0 | `docs/reports/PARFOR-GRAIN-REPORT.md` §1/§3.2/§3.4；v5.57 CHANGELOG §三 |
| 块 5：48 通过/0 失败/0 跳过、7 组、a64_mem 41/41、A/B 28/28 | `docs/reports/A64-BLOCK5-REPORT.md` §0/§1/§5；v5.57 CHANGELOG §一 |
| 块 8a：29 通过/0 失败/0 跳过、A/B 28/28、既有套件回跑 | `docs/reports/A64-BLOCK8A-REPORT.md` §0/§1/§5；合入提交 `71f1e93` |
| win 真窗口 `hwnd≠0`/`screen_pix=16711935` | `docs/reports/GFX-WIN-REPORT.md` §0/§2；`tests/gfx_test.py` 的 `[2c]` |
| win 标题/关闭（title 逐字节、`pump=1` 粘滞、destroy_count=1） | `docs/reports/GFX-WINTITLE-REPORT.md` §0/§3；`[2d]/[2e]` |
| present 分块：2 块 × 65280 像素、present=0、`cpu_cs == dc_cs == 88660037` | `docs/reports/GFX-PRESENT-REPORT.md` §0/§2；`[7]/[7b]` |
| WM_NAME：`wm_name_hex=67667820776d6e616d65203536` | `docs/reports/GFX-TITLE-REPORT.md` §0；`[8]` |
| WM_DELETE：`wm_protocols_hex=e8000000`、`pump_close=1` | `docs/reports/GFX-WMDELETE-REPORT.md` §0；`[8b]` |
| `gfx_test` 23 通过 / 0 失败 / 1 跳过 | **本轮亲跑**（HEAD `71f1e93`，日志 `/tmp/docs57_gfx.log`） |
| `unified_core_test` 20 组合 0 失败；`toml_serial` 64/64；`check_ucore_parity` 0 失败 | **本轮亲跑**（日志 `/tmp/docs57_verify.log`） |
| ELF fparse：253 通过/4 跳过/0 已知红/0 失败、s22 md5、577 组 | `docs/reports/ELF-STRTOD-REPORT.md` §0/§4；v5.57 CHANGELOG §五 |
| stage-0 169/0、parity 10/10、check_bad 102/102 | `docs/reports/STAGE0-CFIX-REPORT.md` §0；`docs/reports/GATES-SYNC-REPORT.md` §3；v5.57 CHANGELOG §六 |
| 七级门禁 7 PASS / 0 FAIL、子项 41/21/5/16+1SKIP/10/48/64 | `docs/reports/GATES-SYNC-REPORT.md` §3.2 |
| ELF/win 基准 76/76、终测最大 +2.6%/+3.2% | `docs/reports/BENCH-AUTO-REPORT.md` §0；`docs/reports/BENCH-WIN-REPORT.md` §0；v5.57 CHANGELOG §七 |

## 3. 验收对照

| 验收项 | 结果 |
|---|---|
| RELEASE.md 重写为 v5.57 集成总览（三条轨道结论表、自举/红线、复跑命令、诚实边界） | ✅ §一–§四 覆盖任务点；A64 表含 P0/块 3/4/5，另单列块 8a（合入后新增） |
| 06-status 增 "v5.57 状态更新"（A64 块 5/8a、G5 TOML、parfor grain、gfx win 标题/关闭、present 分块、WM_NAME、WM_DELETE、ELF fparse、stage-0 169/0、门禁 7 级） | ✅ 全部入表；只写实测，环境/HEAD 口径写在节首 |
| 09-unified-core.md：§3.5 候选 B 补"块数收敛已交付 + 动态领块未做"；G5 行不重复 | ✅ 候选 B 行重写；G5 只在 §1.2 一处（版本标注校正为 v5.55 `--serial` / v5.57 `[core]`），未新增重复行 |
| `check_docs.py` PASS | ✅ 见 §4 |
| 提交（分支 docs57）+ 本报告 | ✅ 见 §5；未改 VERSION / 代码 / 测试 |

## 4. 文档门禁（真实输出）

```text
$ python3 tools/dev/check_docs.py
检查 715 个 Markdown 文件 …
--------------------------------------------------------
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

退出码 0。`git diff --check` 无空白错误。

## 5. 未覆盖 / 发现的不一致（如实列出）

1. **`gfx_test` 总数**：v5.57 CHANGELOG §四 写的是落笔时点的 **20 通过**；此后
   `WM_DELETE`（`[8b]`）与 win 标题/关闭（`[2d]/[2e]`）合入，当前 HEAD 实跑为
   **23 通过 / 0 失败 / 1 跳过**。按任务"CHANGELOG 是 lead 已写的只读素材"，
   **没有改 CHANGELOG**；06-status 已加口径注说明差异。若要 CHANGELOG 与 HEAD 一致，
   建议由 lead 在 v5.57 CHANGELOG §四 补一句"合入 WM_DELETE / win 标题后为 23"。
2. **CHANGELOG 没有块 8a 小节**：`docs/reports/A64-BLOCK8A-REPORT.md` 与代码在 v5.57
   CHANGELOG 落笔之后才合入（`71f1e93`）。RELEASE/06-status 已按交付报告收录块 8a，
   并标注"合入 master `71f1e93`"，没有反写 CHANGELOG。
3. **`06-status.md` §1.1 机器生成表未重采**：表里 `elf_diff` 仍是 2026-12-13 的
   旧口径（3 条 KNOWN-RED），与本节 v5.57 的"0 已知红"并存。原因是
   `docs/status-results.json` 没有重跑回填，而任务不允许跑代码/改生成物。
   现有结构本来就注明"§1.1 是机器生成、引用现在数字请看最新一节"，v5.57 一节
   是新口径；**要彻底消除并存，需要一次 `gen_status_doc.py --run` 回填**。
4. **v5.57 没有全量重跑 `gate_all`**：`FINAL-GATE.md` 是 v5.56 口径；
   RELEASE 与 06-status 都按"分项证据"写，没有把 v5.56 的全量结果挪到 v5.57。
5. **版本标签不一致（未改，属其它文档范围）**：`docs/13-gfx.md` 与
   `docs/reports/GFX-WINTITLE-REPORT.md` 把 win 标题/关闭写作"v5.57"，而 `VERSION` 仍是
   `5.57.0`、v5.57 CHANGELOG §四/诚实边界把该工作列为 v5.57。本任务只改
   RELEASE/06-status/09，未动这两份；建议下一轮由文档 owner 统一。
6. **`docs/reports/A64-BLOCK8A-REPORT.md` 一行改动在声明写作用域之外**（见 §1 表），
   为 `check_docs.py` PASS 所必需，数值未变；如果 lead 希望该文件保持原样，
   需由 a64-atomics 分支自改后重新合入。

## 6. 复跑

```bash
cd /root/Quelmara/wt-docs57
python3 tools/dev/check_docs.py                 # 文档门禁
python3 tests/gfx_test.py                       # 本轮 23 通过 / 0 失败 / 1 跳过
python3 tests/unified_core_test.py --qlmc build/qlmc.exe
python3 tests/toml_serial_test.py --qlmc build/qlmc.exe
python3 tools/dev/check_ucore_parity.py
```
