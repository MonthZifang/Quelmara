# AUDIT-V558-REPORT —— v5.58 文档与门禁台账独立审计（task-43）

> 执行者：`audit`（独立审计，不写编译器代码）
> 工作树：`/root/Quelmara/wt-audit`（分支 `audit`，基于 master `2adbc94`）
> 日期：2026-12-15（UTC）
> 目标锚：`goal-418dd742` 的文档一致性
> 范围：**只改文档**；未改 `VERSION`、编译器、夹具、门禁脚本。

## 0. 结论（TL;DR）

1. **门禁实测 8 项：7 PASS / 1 FAIL**（`gfx_test` 的 8 条 FAIL 全部是 arm64 在
   qemu 下的运行期回归，task-39 修复中；x86-64/ELF 侧全过）。`qlmc_test`
   **通过 706 项 / 失败 0 项**；`elf_diff` 280 例：276 通过 + 4 SKIP + 0 失败；
   `bootstrap` q1 == q2（md5 `0fe26360…`）；`bad` 107 个负向用例。
2. **数字核对**：逐条比对 8 份报告与 `RELEASE.md` / `docs/06-status.md` /
   `docs/versions/v5.58/CHANGELOG.md`，发现并修正 **14 处**不一致（§2），其中
   2 处会直接误导：`b35` 的 0.99× C 只在 unroll-only 编译器成立（发布编译器上
   2.01×/2.00×，task-44 修复中）；`b65` 把"快 16.7%"写成了"−16.7%"。
3. **文档结构补全**：CHANGELOG 缺 if-conversion v1 一节（已补，原 §六/§七
   顺延为 §七/§八）；`07-gaps` 新增 §5.1 登记 5 类新缺口；`BACKLOG` 新增 §11
   收口对照（**不改变 404 项计数**）；`FINAL-GATE` 追加附录 B（v5.58 实测）。
4. **门禁自检**：`check_docs` PASS（734 个 Markdown）；`backlog_status.py` PASS；
   `backlog_gen.py --check` 仍有**先于本任务存在**的红（`07-gaps 7.73` 未分类），
   与本轮改动无关（§4.2）。
5. 提交在分支 `audit`，只含文档（§5 清单）。

## 1. 环境与口径

| 项 | 值 |
|---|---|
| 工作树 / 分支 | `/root/Quelmara/wt-audit`，`audit`，HEAD `2adbc94…`（= master HEAD） |
| 编译器 | release PE 冻结副本：1,601,536 B，md5 `0fe26360…`，sha256 `16ea86fb…` |
| 环境 | Linux `7.0.0-44-generic` x86-64，24 核；Python 3.14.4；wine-10.0；gcc 15.2.0；Xvfb；qemu-aarch64 10.2.1 |
| 门禁命令 | `python3 tools/dev/gate_all.py --compiler <frozen>/qlmc.exe --workdir /tmp/audit-v558`（两轮：5 轻项 + 3 重项） |
| 日志 | `/tmp/audit-v558/logs/`、`/tmp/audit-v558/qlmc_test_frozen.log`（`/tmp` 可能被清理，FINAL-GATE 附录 B 自含结论） |
| 口径 | 报告级数字（RELEASE / FINAL-GATE / 06-status 的合并门禁行）用**发布编译器 final 实测**；逐特性报告的数字保留其**当时编译器快照**并标时点，跨表不横比 |

**编译器来源插曲（如实记录）**：主树 `/root/Quelmara/Quelmara/build/qlmc.exe`
在 04:14Z 被其它任务重建（md5 → `f410cc1c…`）。本轮 `qlmc_test` 在
03:51–04:11 跑完（早于重建）；`elf_diff` / `gfx_test` 用本工作树
`build/qlmc.exe` 的冻结副本；随后又用冻结副本把 `qlmc_test` 复核了一遍
（04:27–04:33，结果一致）。**所有门禁结论都出自 `0fe26360…`**，没有混入
task-39 / task-44 的新编译器。

## 2. 数字核对与修正（逐条）

### 2.1 发现并修正的不一致

| # | 位置 | 原文（问题） | 报告口径 | 处理 |
|---|---|---|---|---|
| A1 | `RELEASE.md` §二 | "≤1.50× 约 60 项" | `docs/reports/BENCH-NORMALIZE-REPORT.md` §3：归一化后 ≤1.50× **57 项** | 改为 57 项 |
| A2 | `RELEASE.md` §二 | "已经打平/接近：b23/b59 ~1.0×（v4.177 源码外提）" | 归一化后 `b23` **2.20×**、`b59` **1.21×**（§3.1 全表）；v4.177 源码外提是"基准源码补偿"，不是编译器能力 | 换成实测接近项：`b2_float` 0.99×、`b6_hash` 0.99×、`b71_sum_squares` 1.00×、`b7_sort` 1.04×（另有 `b36_call` 0.67× 等快于 C 的项） |
| A3 | `RELEASE.md` §一/§二、`06-status` M19、CHANGELOG §三/§八 | "`b35_branch` 0.99× C" 当成发布结论 | `docs/reports/PERF-V558-VERIFY.md` §3.1：发布编译器 **2.01×/2.00×**（21.2 vs C 10.6 ms）；0.99× 只在 pre-ifconv/unroll-only 成立；IR 是 4 条 `CMOVC`（pre-ifconv 是 4 条 `JCMPI`） | 统一改为"**unroll-only 上曾达 0.99×；final 上被 ifconv 回归到约 2.0×，task-44 修复中/待复测**" |
| A4 | `RELEASE.md` §一、`06-status` ifconv 行 | "`b65_random_walk` **−16.7%**" | `docs/reports/IFCONV-REPORT.md` §5：时间 **−14.3%**（即"快 16.7%"）；`docs/reports/PERF-V558-VERIFY.md` §3.2 交替 A/B：时间 **−12.8%（快 14.6%）** | 改为"时间 −12.8%（快 14.6%；IFCONV 原测 −14.3%/快 16.7%，差在噪声内）" |
| A5 | `RELEASE.md` §二 | "b61/b48/b52 向量化缺口 1.5–1.95×……这三项用的是 vec/点积/字符串路径" | `docs/reports/PERF-V558-VERIFY.md` §4：b61 2.01/2.09、b48 1.82/1.86、b52 1.65/1.87；`docs/reports/PERF-BASELINE.md`：三项都是整数循环，走 `vec.get` 路径，不是点积/字符串 | 改为"约 1.6–2.1×（本机两趟 …）；只覆盖数组下标归约的三种写法，三项走 `vec.get` 未命中" |
| A6 | `RELEASE.md` §二/§五、CHANGELOG §八 | "b3/b77 3.6×（C 侧尾调用/内联）" | 报告归因是**调用约定/栈帧开销**（`docs/reports/BENCH-NORMALIZE-REPORT.md` §3 Top-10；`docs/handoff/PERF-ROADMAP.md` 记"ABI/调用开销"）；无报告支持"尾调用" | 改为报告归因；尾调用标注为"候选、未验证" |
| A7 | `RELEASE.md` §三 | "unroll 114/118 + 3 含匹配循环" | `docs/reports/UNROLL-REPORT.md` §3.4：pe 108 相同 / 7 两侧同拒 / 3 差异；elf 106 相同 / 9 两侧同拒 / 3 差异 | 改为 pe 108 / elf 106 逐字节相同 + 各 3 个含匹配循环为预期差异 |
| A8 | CHANGELOG §五 | "`elf_diff` 264/264" | `docs/reports/PITFIX-REPORT.md` §C：**264 通过 + 4 SKIP + 0 失败**（共 268 例） | 改为"268/268（264 通过 + 4 SKIP + 0 FAIL）" |
| A9 | CHANGELOG §八 | "b23 2.20×、b35 2.12×、b61 1.95× 等仍是下一步目标" | 与本文件 §三的 b35 0.99× 自相矛盾；且 b61 在发布编译器上是 2.01/2.09 | 改为"b23 2.20×、b61 2.0× 等；b35 注明 ifconv 回归 + task-44" |
| A10 | CHANGELOG 全篇 | **缺 if-conversion v1 一节**（RELEASE / 06-status / IFCONV-REPORT 都把它算 v5.58 交付） | `docs/reports/IFCONV-REPORT.md` | 新增 §六（窄形状、三个静默错值坑、114/118 + 4、b65 数据、未做项），原 §六/§七 顺延为 §七/§八 |
| A11 | `RELEASE.md` §三 | `qlmc_test` 678/0、`elf_diff` 268/268 | 本轮实测：`qlmc_test` 706/0；`elf_diff` 280 例=276 通过+4 SKIP（CASES 从 257 增到 280） | 改为合并后实测值，并注明用例数增长原因 |
| A12 | `RELEASE.md` §三 | 未写 `gfx_test` 状态 | 本轮实测 17 PASS / 8 FAIL / 1 SKIP，8 条 FAIL 全在 arm64/qemu SIGSEGV | 新增 gfx 行，注明 task-39 修复中、不按全绿计 |
| A13 | `06-status` M31 行 | "`elf_diff` 264/264" | 同 A8 | 改为 268/268（264 通过 + 4 SKIP + 0 FAIL） |
| A14 | `RELEASE.md` §二、CHANGELOG §一、`06-status` 基线行 | 把"归一化前 1.13×/1.08×"与"归一化后 1.25×/1.22×"并排，暗示同一编译器 | `docs/reports/BENCH-NORMALIZE-REPORT.md` §0 明说：before 用新编译器重跑为 **1.14×/1.08×**，`docs/reports/PERF-BASELINE.md` 是旧编译器历史快照，**不能横比** | 数字保留但加口径注（历史快照 vs 同编译器复跑；不横比） |

### 2.2 核对通过、无需改动的主要声明

| 声明 | 报告出处 | 结果 |
|---|---|---|
| autovec：8 元素/轮（4×movdqu+4×paddq）+ 4 元素块 + 标量尾；向量段 2.93–3.09×；31/31；既有 290/290 产物不变；`elf_diff` 268/268 | `docs/reports/AUTOVEC-REPORT.md` §2/§5 | 一致（`docs/reports/PERF-V558-VERIFY.md` §3.3 复现 31 项与 2.93×/2.96×） |
| unroll：4× 展开 + 标量尾；21.1→10.5 ms（2.01×）；400 随机程序 0 失败；4 条 `unroll_*.qma` 进 CASES；冷编不动点 `1cb338e1…` | `docs/reports/UNROLL-REPORT.md` §3 | 一致（0.99× C 的适用范围问题见 A3） |
| LICM：四夹具 13 个函数 irdump 相同；76/76 bench（152/152 pe+elf）字节不变；反事实 955→1277；`qlmc_test` 669/0 | `docs/reports/LICM-REPORT.md` §1/§6 | 一致 |
| ifconv：`cmp+cmovcc` 窄形状 + 保护增量；114/118 相同 + 4 命中形状；`b62`/`b13`/`b26` 产物不变 | `docs/reports/IFCONV-REPORT.md` §2–§5 | 一致（幅度口径见 A4） |
| M44：bounds-off 下 `v.get` 与 gcc 同形；三项计时区无 vec 操作（b23 仅 0.1% push）；不改编译器 | `docs/reports/VEC-INLINE-REPORT.md` §3 | 一致 |
| XMM6-15：46→43；M31：t62 连跑十次 PASS | `docs/reports/PITFIX-REPORT.md` §A/§C | 一致 |
| 性能基线：76 项 × 两趟 min-of-5、校验和全一致；归一化后中位 1.25×/几何 1.22× | `docs/reports/PERF-BASELINE.md`、`docs/reports/BENCH-NORMALIZE-REPORT.md` §3 | 一致（前后口径见 A14） |

## 3. 门禁实测（摘要，逐项见 `FINAL-GATE.md` 附录 B）

| # | 项 | 结果 | 子项计数 | 耗时 |
|---|---|---|---|---|
| 1 | docs | PASS | 734 个 Markdown | 1.03s |
| 2 | cases | PASS（棘轮） | 383 个夹具；CASES 280 条（真差分 277 / qlmc-only 3）；缺口 108 = 基线 108 | 2.09s |
| 3 | static_words | PASS | std 66 槽位 + qlmc 19 个 `SW_*` | 0.81s |
| 4 | bad | PASS | 107 个负向用例；41 个两侧正文逐字相同；0 个单侧分叉 | 6.44s |
| 5 | qlmc_test | PASS | 通过 706 项 / 失败 0 项 | 19m32.4s（冻结复核 5m24s） |
| 6 | bootstrap | PASS | q1 == q2，md5 `0fe26360…` | 7.60s |
| 7 | elf_diff | PASS | 280 例：276 通过 + 4 SKIP + 0 失败 | 13m01.8s |
| 8 | gfx_test | **FAIL** | 17 PASS / 8 FAIL / 1 SKIP | 1m10.7s |

- 轻项为**编辑后复跑**（04:39:51→04:40:09，总 17.96s）；重项 03:51:24→04:25:09
  （总 33m45s）。
- **gfx 的 8 条 FAIL**：`[5] [5b] [5c] [6b] [6c] [7b] [8] [8b]`，全部是 arm64 产物
  在 qemu 下 `rc=-11`（`qemu: uncaught target signal 11 (Segmentation fault)`）；
  `[5d]`（arm64 X11 协议编码）仍 PASS ⇒ 编码层没坏，坏在 arm64 运行期。
  **task-39 修复中**，本轮**如实计 FAIL**（不是 SKIP、不是已知红）。
- **性能口径**：`b35` 发布编译器 2.01×/2.00×（task-44）；`b65` 时间 −12.8%；
  autovec 31/31、2.93×/2.96× —— 依据 `docs/reports/PERF-V558-VERIFY.md`（分支 `perfver`，
  commit `20c2d80`）。

## 4. 门禁自检与单一来源

### 4.1 `check_docs`

- 编辑后复跑：**PASS**（734 个 Markdown；过期断言 / 索引完整 / 索引无死链 /
  版本目录 / **数字单一来源** / 版本号同源）。
- 本轮修改的 4 个 root 级文件（`RELEASE.md`、`FINAL-GATE.md`、本报告、
  `MEMORY-BACKLOG.md`）都遵守"`PASS=` 只出现在 `06-status.md` 与
  `versions/`"：门禁数字写成"通过 706 项 / 失败 0 项"，没有
  `PASS＝数字`、没有"N 项全绿"、没有"自举 N/N"这类被门禁拦的写法。

### 4.2 `backlog_status.py` 与 `backlog_gen.py --check`

| 命令 | 结果 | 说明 |
|---|---|---|
| `python3 tools/dev/backlog_status.py` | **PASS** | 404 条任务行；总数 / 五元组 / 状态 / commit / 去重全部成立；§11 对照表是 3 列表，不参与计数 |
| `python3 tools/dev/backlog_status.py --self-test` | （按 §10 复核命令应跑） | 本轮未跑自测（只做结构校验）；门禁口径以 CI 为准 |
| `python3 tools/dev/backlog_gen.py --check` | **红（先于本任务存在）** | `07-gaps 7.73 仍是开放状态但未分类：🟡 A64 块 1 的三条残余风险`；本轮**没有**新增/修改 7.73，也没有改生成器与枚举源 |

> 说明：`backlog_gen.py --check` 是"生成物逐字节比对"型门禁，它在本任务开始
> **之前**就已经红（同一句报错），因此 `docs/BACKLOG.md` 本轮只能做**不新增
> 行计数**的 §11 收口对照；新增缺口登记在 `07-gaps.md` §5.1（不是 7.x 编号节，
> 不进 D-gaps 枚举）。这条既有红已在本报告登记，未硬修（修它需要给 7.73 定
> D_RETAIN/D_DELETE 分类，超出 task-43 的文档一致性范围）。

### 4.3 数字的写入位置

- **实测数字**写入 `docs/06-status.md` 的「v5.58 性能线状态更新」（新增"合并后
  全套门禁"行）与 `docs/versions/v5.58/CHANGELOG.md`（版本目录豁免）。
- `RELEASE.md` / `FINAL-GATE.md` / 本报告只作为**证据汇总**引用这些数字；
  `07-gaps.md` 新缺口表**不重复**逐项实测数字，统一指向 06-status 与报告。
- 逐特性报告的"当时点"数字（M19 675/675、M29 678/0、M31 264 通过等）保留，
  但都加了时点/口径限定，不再与 final 数字并排比较。

## 5. 改动文件

| 文件 | 改动 |
|---|---|
| `RELEASE.md` | 修正 5 处数字口径（≤1.50× 项数、打平项、b35、b65、b61/b48/b52 区间与路径）、b3/b77 归因、门禁节换成实测（706/0、280 例、gfx 状态）、诚实边界新增 b35 回归条 |
| `docs/06-status.md` | v5.58 节：基线口径注、自动向量化三种写法、b35 限定、b65 修正、M31 的 268/268、M29 时点注、新增"合并后全套门禁"行、仍缺项补 b61/b48/b52 与 b35 |
| `docs/versions/v5.58/CHANGELOG.md` | 新增 §六 if-conversion（原 §六/§七 → §七/§八）；补基线 before/after 不可横比注；M31 的 268/268；§八 b35/b61 修正与自相矛盾消除 |
| `docs/07-gaps.md` | 新增 §5.1「v5.58 新增缺口」5 类（autovec 广度 / 标量 codegen / 递归 / 展开器形状 / ifconv 广度）；§5 的 b35 与 LICM/autovec 注补 final 口径 |
| `docs/BACKLOG.md` | 新增 §11「v5.58 收口对照」（M19/M21/M29/M31/M44），**不改 404 项与 BACKLOG-META**；新缺口指向 07-gaps §5.1 |
| `MEMORY-BACKLOG.md` | §6 账本的 M19 行加"final 上被 ifconv 回归，task-44"限定（原写 0.99× 会被当发布结论） |
| `FINAL-GATE.md` | 追加附录 B：v5.58 门禁口径、8 项实测、qlmc_test 冻结复核、gfx arm64 8 条 FAIL 明细、性能口径、复跑命令 |
| `docs/reports/AUDIT-V558-REPORT.md` | 本报告（新增） |

## 6. 剩余风险 / 未决

1. **gfx arm64 回归（task-39）**：本轮如实计 8 条 FAIL；修好后必须重跑
   `tests/gfx_test.py` 与 `tools/dev/run_a64_gates.sh`，并把 06-status 的
   "合并后全套门禁"行与 FINAL-GATE 附录 B 更新为全绿。
2. **b35 回归（task-44）**：发布编译器 2.01×/2.00×；修复后需重测
   `b35_branch` + 回归红线（b35/b65 之外 10 项产物应逐字节不变）。
3. **b65 幅度**：−12.8%～−14.3% 的两组测量都写在文档里（差 1.5–2 个百分点，
   在本机噪声内）；若要当门禁用，需要更高 reps 或固定 CPU。
4. **b61 超过旧上界**：旧文档写"1.5–1.95×"，发布编译器实测 2.01/2.09；
   已按实测改写，但"上界"这种写法以后尽量少用。
5. **既有红未修**：`backlog_gen.py --check` 的 7.73 分类（§4.2）；不属本轮。
6. **用例数会随合并继续涨**：本轮 706/280 是 `2adbc94` 时点，后续合并要重测，
   不要把本报告的数字当永久基线。

## 7. 复跑

```bash
cd /root/Quelmara/wt-audit
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe    # 冻结 release PE
python3 tools/dev/gate_all.py --compiler "$PWD/build/qlmc.exe" --workdir /tmp/audit-v558
python3 tools/dev/check_docs.py
python3 tools/dev/backlog_status.py
python3 tools/dev/backlog_gen.py --check                     # 既有红：07-gaps 7.73
python3 tests/qlmc_test.py --qlmc "$PWD/build/qlmc.exe"      # 约 20 分钟
python3 tests/elf_diff.py                                    # 约 13 分钟
python3 tests/gfx_test.py                                    # 约 1 分钟
```

## 8. 证据

- 门禁日志：`/tmp/audit-v558/logs/{docs,cases,static_words,bad,bootstrap,qlmc_test,elf_diff,gfx_test}.log`；
  冻结复核：`/tmp/audit-v558/qlmc_test_frozen.log`；JSON 摘要：
  `/tmp/audit-v558/summary-fast.json`、`summary-heavy.json`。
- 报告：`docs/reports/AUTOVEC-REPORT.md`、`docs/reports/UNROLL-REPORT.md`、`docs/reports/LICM-REPORT.md`、`docs/reports/IFCONV-REPORT.md`、
  `docs/reports/PITFIX-REPORT.md`、`docs/reports/PERF-BASELINE.md`、`docs/reports/BENCH-NORMALIZE-REPORT.md`、
  `docs/reports/VEC-INLINE-REPORT.md`、`docs/reports/PERF-V558-VERIFY.md`（分支 `perfver`，`20c2d80`）。
