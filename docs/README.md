# Quelmara 文档索引

这是**唯一文档入口**。仓库根目录只有一份导航桩 `README.md`，其余文档全部在本目录下。

> 本目录的存放规则见 [`00-convention.md`](00-convention.md)。新增/修改文档前先读它。

## 按用途查找

| 我想…… | 读这份 |
|---|---|
| 知道这个项目是什么、怎么跑第一个程序 | [`01-overview.md`](01-overview.md) |
| 写代码，查语法、类型、内建函数 | [`02-language.md`](02-language.md) |
| 用标准库（HTTP/JSON/加密/容器/网络） | [`03-stdlib.md`](03-stdlib.md) |
| 看懂编译器内部、改优化器或后端 | [`04-compiler.md`](04-compiler.md) |
| 用 CLI、改配置、装依赖、跑测试 | [`05-toolchain.md`](05-toolchain.md) |
| 知道现在到哪了、跑分多少、支持哪些平台 | [`06-status.md`](06-status.md) |
| 知道什么还不能做、下一步做什么 | [`07-gaps.md`](07-gaps.md) |
| 刚接手：现在在哪、下一步、有哪些坑 | [`08-handoff.md`](08-handoff.md) |
| **派任务前必读：并发/判据/协作硬规则** | [`11-agent-rules.md`](11-agent-rules.md) |
| 搞清「统一核心」到底指什么、自动并行要满足什么契约、第一步做什么 | [`09-unified-core.md`](09-unified-core.md) |
| 评估 Android（aarch64）目标：约束、syscall 对照、路线与最小验证 | [`10-platforms.md`](10-platforms.md) |
| 三端图形接口（win / elf / arm64）：`std/gfx` 分层、注入式后端、像素证据与**诚实边界** | [`13-gfx.md`](13-gfx.md) |
| 找还有哪些活没干（404 项真实清单） | [`BACKLOG.md`](BACKLOG.md) |
| 看任务清单之前，先看可执行性分类与取舍（旧 800 项审计） | [`BACKLOG-AUDIT.md`](BACKLOG-AUDIT.md) |
| 领任务 / 查某项状态 / 看五元组格式 | [`BACKLOG.md`](BACKLOG.md) |
| 看 vec 内联布局重启方案（前置 &T 引用语义） | [`handoff/VEC-INLINE-PLAN.md`](handoff/VEC-INLINE-PLAN.md) |
| 看 Android/aarch64 的 ET_DYN(PIE) 迁移判定与 PoC | [`handoff/A64-PIE-MIGRATION.md`](handoff/A64-PIE-MIGRATION.md) |
| 看 qlmc 的 AArch64 发射层（P4）分阶段方案与工作量 | [`handoff/P4-A64-EMISSION-PLAN.md`](handoff/P4-A64-EMISSION-PLAN.md) |
| 想继续降 `_emit_ir` 帧：64 块消融收益排序 + 配方 | [`handoff/EMIT-IR-ABLATION.md`](handoff/EMIT-IR-ABLATION.md) |
| 要做 A64 的 IR→A64 翻译：opcode 排序/分块/判据七层 | [`handoff/A64-EMIT-IR-DESIGN.md`](handoff/A64-EMIT-IR-DESIGN.md) |
| 看 A64-0 地基落地了什么（正交 arch 轴 / 槽位从哪来 / 两道闸 / 接缝清单） | [`handoff/A64-0-ARCH-AXIS.md`](handoff/A64-0-ARCH-AXIS.md) |
| 看 A64-1 第一步（编码器）落地了什么（23 函数、帧预算、三方对拍） | [`handoff/A64-1-ENCODER.md`](handoff/A64-1-ENCODER.md) |
| 看某个版本改了什么 | [`versions/`](versions/) |
| 看 2.x 线（99 次更新）的整体复盘 | [`versions/v3.00/REPORT.md`](versions/v3.00/REPORT.md) |
| 看还剩下哪些任务可按序派发 | [`BACKLOG.md`](BACKLOG.md) 的 §0–§7 |
| 看删掉了哪些项、为什么（489 项） | [`BACKLOG.md`](BACKLOG.md) 的 §9 |

## 文档清单

| 文件 | 职责（只管这件事） | 不管什么 |
|---|---|---|
| `00-convention.md` | 文档目录结构、命名、版本文件夹规则、门禁 | 任何技术内容 |
| `01-overview.md` | 定位、快速开始、仓库结构、最小示例 | 语法细节、性能数字 |
| `02-language.md` | 词法/类型/语句/表达式/特性语义/内建函数 | 标准库 API、实现细节 |
| `03-stdlib.md` | `std/` 下每个模块的公开 API 与边界 | 语言语法、性能对比 |
| `04-compiler.md` | 编译流水线、QuIR、优化 pass、三后端、运行时 | CLI 用法、语言教程 |
| `05-toolchain.md` | CLI、配置、src 布局、qpm、测试与门禁、CI | 语言语义、编译器算法 |
| `06-status.md` | **所有实测数字的唯一出处**：回归/自举/性能/平台 | 能力缺口的论证 |
| `perf/ANALYSIS.md` | 性能对比与差距根因 | 具体优化实现 |
| `handoff/PERF-ROADMAP.md` | 性能优化交接：三大结构阻碍 + 已落地项 + 避坑清单 | vec 内联 5 次失败细节 |
| `handoff/A64-PIE-MIGRATION.md` | Android/aarch64 ET_DYN 迁移判定：5 处绝对地址点、88 行改动、2–3 版；附 PoC 与差分冒烟 | 实测 27 SAME、t54 动态分发 |
| `handoff/A64-PIE-BINARY-PATCH-EXPERIMENT.md` | 反证实验：只翻 e_type 会崩；只修 12/13 点会静默错输出 | qemu si_addr 地址 |
| `handoff/P4-A64-EMISSION-PLAN.md` | qlmc AArch64 发射层：qlmc 后端形状、IR 目标无关性、30 个 x86 形状 opcode、四阶段+地基、**自举硬前置（qlmc 不能编 ELF）**、重估 44–68 人日 | 源码行号 |
| `handoff/EMIT-IR-ABLATION.md` | `_emit_ir` 64 块消融扫描：收益排序、**4 参签名零开销**（前四块的"+1"是传了 `i`）、5 块到 299 / 6 块到 288 / 地址族合并到 277 | 实测 irdump 原型 |
| `handoff/A64-EMIT-IR-DESIGN.md` | A64 的 `_emit_ir_a64` 施工图（983 行）：33/91 opcode 覆盖 hello+fib、四个设计决定、10 块 + 人日、runtime 规模、**判据七层 L0–L7**、opcode×值矩阵 3,400 例 | 实测 irdump |
| `handoff/ELF-HOST-PORTABILITY-PLAN.md` | qlmc 自身宿主层去 Win32：不可移植点全量清单（**3 函数 / 10 调用点**，第一个撞墙的是 `_die`）、最小可用 4 处改动、**3–5 人日**、去 Wine 的三条路与三条风险 | 源码行号 + 实测 |
| `handoff/A64-0-ARCH-AXIS.md` | A64-0 地基实施记录：`--target arm64` = ELF 语义 + arch2（不是 target=3）、arch 打包进 `SW_TARGET` 高位（128 槽已满）、`_emit_fn`/`build_elf` 两道闸、A64-1 接缝清单 | A64 发射器实现（A64-1）、实测数字的长期出处（引用 06-status） |
| `handoff/A64-1-ENCODER.md` | A64-1 第一步实施记录：23 个纯编码函数 + `EncA64` 扩展的 Quelmara 移植、帧预算（97 函数/691 槽）、Quelmara==Python==GNU as 三方对拍、CSEL sf 位修复 | IR→A64 发射 / ELF 容器 / 运行库（A64-1 后半） |
| `handoff/VEC-INLINE-PLAN.md` | vec 内联布局重启的**可执行步骤 + 验证门槛**（前置 &T 引用语义） | 实测数字（引用 06-status） |
| `handoff/PERF-SPRINT-NOTES.md` | 已废止的性能冲刺文档存档（含勘误：自动向量化器从未接入流水线） | 实测数字（引用 06-status） |
| `07-gaps.md` | 缺口清单与优先级路线 | 实测数字（引用 06） |
| `08-handoff.md` | 交接：现状、下一步顺序、反复踩的坑、工作流 | 实测数字（引用 06） |
| `11-agent-rules.md` | **协作硬规则**：并发下限 4–5 路、什么任务会失败、每条 prompt 必须写的六件事、判据纪律（CI 绿≠产物对） | 实测失败/成功记录 |
| `09-unified-core.md` | 「统一核心」= 自动并行的**编程模型**：现状缺口（G1–G7）、契约（P1–P3）、第一步候选、判据、风险 | 实测数字（引用 06）、两侧语义对齐的历史细节（读 07） |
| `10-platforms.md` | Android（aarch64）平台可行性：ABI/Bionic/PIE/syscall 约束、aarch64 对照表、三路线权衡与分阶段/MVP 验证 | 具体实现代码、实测回归数字（引用 06） |
| `BACKLOG.md` | **404 项真实任务清单**：A/B/C/D/E 五类对象由 `tools/dev/backlog_gen.py` 从仓库真实枚举，每项五元组（对象/判据/证据/依赖/规模）；§9 是旧 800 项里删掉的 489 项及原因；结构门禁 `tools/dev/backlog_status.py` | 能力论证、实测数字（引用 06） |
| `BACKLOG-AUDIT.md` | 旧 800 项的**可执行性分类**（可直接执行/需要前置/太大/已过时/不可执行）、证据、改进建议；§7 是重建时的实测更正（漏枚举 / 误判） | 具体执行记录（读 BACKLOG / versions） |
| `versions/vX.Y.Z/CHANGELOG.md` | 该版本的任务、改动、验证 | 当前状态口径 |

## 三条硬规则

1. **数字只写一处**：回归项数、自举行数、基准耗时只允许出现在 `06-status.md` 和 `versions/*/CHANGELOG.md`。其它文档一律写"见 `06-status.md`"。
2. **能力断言必须有证据**：写"支持"要附 `文件:行` 或一条能跑的命令；写不出证据的标 🚧。
3. **一次任务一个版本文件夹**：每次提交前新建 `versions/vX.Y.Z/CHANGELOG.md`，写清任务、改动文件、验证命令与结果。规则细节见 `00-convention.md`。

## 报告归档（docs/reports/）

历次优化/审计/修复/推送的详细报告统一放在 [`reports/`](reports/)。
根目录只保留 `README.md` / `RELEASE.md` / `FINAL-GATE.md` / `MEMORY-BACKLOG.md` 四份。

| 报告 |
|---|
| [`INTEG-562-REHEARSAL.md`](reports/INTEG-562-REHEARSAL.md) |
| [`POSTMERGE-V5.62-A64VERIFY.md`](reports/POSTMERGE-V5.62-A64VERIFY.md) |
| [`A64-BLOCK3-REPORT.md`](reports/A64-BLOCK3-REPORT.md) |
| [`A64-BLOCK4-REPORT.md`](reports/A64-BLOCK4-REPORT.md) |
| [`A64-BLOCK5-REPORT.md`](reports/A64-BLOCK5-REPORT.md) |
| [`A64-BLOCK8A-REPORT.md`](reports/A64-BLOCK8A-REPORT.md) |
| [`A64-BLOCK8B-REPORT.md`](reports/A64-BLOCK8B-REPORT.md) |
| [`A64-BSS-ALIGN-REPORT.md`](reports/A64-BSS-ALIGN-REPORT.md) |
| [`A64-BSS-GATE-VERIFY.md`](reports/A64-BSS-GATE-VERIFY.md) |
| [`A64-EXEC-SWEEP.md`](reports/A64-EXEC-SWEEP.md) |
| [`A64-F64-DESIGN.md`](reports/A64-F64-DESIGN.md) |
| [`A64-F64-IMPL-REPORT.md`](reports/A64-F64-IMPL-REPORT.md) |
| [`A64-GFX-REGRESSION-REPORT.md`](reports/A64-GFX-REGRESSION-REPORT.md) |
| [`A64-EPOLL-REPORT.md`](reports/A64-EPOLL-REPORT.md) |
| [`A64-NET-REPORT.md`](reports/A64-NET-REPORT.md) |
| [`A64-REPORT.md`](reports/A64-REPORT.md) |
| [`A64-SYSCALL-FIX-REPORT.md`](reports/A64-SYSCALL-FIX-REPORT.md) |
| [`ADDR-FOLD-REPORT.md`](reports/ADDR-FOLD-REPORT.md) |
| [`AUDIT-V558-REPORT.md`](reports/AUDIT-V558-REPORT.md) |
| [`AUTOVEC-REPORT.md`](reports/AUTOVEC-REPORT.md) |
| [`AUTOVEC2-REPORT.md`](reports/AUTOVEC2-REPORT.md) |
| [`AUTOVEC3-REPORT.md`](reports/AUTOVEC3-REPORT.md) |
| [`AUTOVEC4-REPORT.md`](reports/AUTOVEC4-REPORT.md) |
| [`AUTOVEC5-REPORT.md`](reports/AUTOVEC5-REPORT.md) |
| [`AUTOVEC6-REPORT.md`](reports/AUTOVEC6-REPORT.md) |
| [`AUTOVEC7-REPORT.md`](reports/AUTOVEC7-REPORT.md) |
| [`AUTOVEC8-A64-REPORT.md`](reports/AUTOVEC8-A64-REPORT.md) |
| [`AUTOVEC9-REPORT.md`](reports/AUTOVEC9-REPORT.md) |
| [`B13-DIV-REPORT.md`](reports/B13-DIV-REPORT.md) |
| [`B33-INLINE-REPORT.md`](reports/B33-INLINE-REPORT.md) |
| [`B66-MERGE-GATE.md`](reports/B66-MERGE-GATE.md) |
| [`B66-REGRESSION-REPORT.md`](reports/B66-REGRESSION-REPORT.md) |
| [`B86-REGRESSION-REPORT.md`](reports/B86-REGRESSION-REPORT.md) |
| [`B9-ALIGN-REPORT.md`](reports/B9-ALIGN-REPORT.md) |
| [`BENCH-AUTO-REPORT.md`](reports/BENCH-AUTO-REPORT.md) |
| [`BENCH-NORMALIZE-REPORT.md`](reports/BENCH-NORMALIZE-REPORT.md) |
| [`BENCH-WIN-REPORT.md`](reports/BENCH-WIN-REPORT.md) |
| [`BINREC-DP-REPORT.md`](reports/BINREC-DP-REPORT.md) |
| [`BINREC-REPORT.md`](reports/BINREC-REPORT.md) |
| [`CALL-CODEGEN-V2-REPORT.md`](reports/CALL-CODEGEN-V2-REPORT.md) |
| [`CALL-OVERHEAD-REPORT.md`](reports/CALL-OVERHEAD-REPORT.md) |
| [`CALLARG-VERIFY.md`](reports/CALLARG-VERIFY.md) |
| [`CHORE-REPORT.md`](reports/CHORE-REPORT.md) |
| [`CI-A64-REPORT.md`](reports/CI-A64-REPORT.md) |
| [`COPY-COALESCE-REPORT.md`](reports/COPY-COALESCE-REPORT.md) |
| [`CSE-CALL-BARRIER-REPORT.md`](reports/CSE-CALL-BARRIER-REPORT.md) |
| [`CSE-ZERO-BARRIER-REPORT.md`](reports/CSE-ZERO-BARRIER-REPORT.md) |
| [`DEFECT-LEDGER-V563.md`](reports/DEFECT-LEDGER-V563.md) |
| [`DEFECTS2-REPORT.md`](reports/DEFECTS2-REPORT.md) |
| [`DEFECT-R2-VULN.md`](reports/DEFECT-R2-VULN.md) |
| [`DEFECTS-ROUND3.md`](reports/DEFECTS-ROUND3.md) |
| [`DEFECTS-R4-REPORT.md`](reports/DEFECTS-R4-REPORT.md) |
| [`DEFECTS-R5-REPORT.md`](reports/DEFECTS-R5-REPORT.md) |
| [`DEFECTS-R6-REPORT.md`](reports/DEFECTS-R6-REPORT.md) |
| [`DIAG-NORMALIZE-R7.md`](reports/DIAG-NORMALIZE-R7.md) — R7-b：85 处诊断出口分类（语法错 74 / stage-0 更宽松 3 / 平台词法 4 / **已对齐 14**）+ `norm()` 剥到稳定的口径修正（`NEGATIVE_BOTH_SIDES` 46 → 55）+ `check_parse_diag_prefix --strict` 三条不变量接进 `gate_all` aux 第 12 项 |
| [`DEFECTS-R7-REPORT.md`](reports/DEFECTS-R7-REPORT.md) —— 第 7 轮：`cstr_read` 上界两侧同口径 + stage-0 展开器提前出口缺陷（DH1） |
| [`DOCS-V557-REPORT.md`](reports/DOCS-V557-REPORT.md) |
| [`ELF-STRTOD-REPORT.md`](reports/ELF-STRTOD-REPORT.md) |
| [`F64-ELF-TEST-FIX-REPORT.md`](reports/F64-ELF-TEST-FIX-REPORT.md) |
| [`FINAL-RELEASE-REPORT.md`](reports/FINAL-RELEASE-REPORT.md) |
| [`GAPS-SYNC-REPORT.md`](reports/GAPS-SYNC-REPORT.md) |
| [`GATE-AUX-REPORT.md`](reports/GATE-AUX-REPORT.md) |
| [`GATE-BASELINE.md`](reports/GATE-BASELINE.md) |
| [`GATE-FEAT-REPORT.md`](reports/GATE-FEAT-REPORT.md) |
| [`GATES-SYNC-REPORT.md`](reports/GATES-SYNC-REPORT.md) |
| [`GFX-COVER-REPORT.md`](reports/GFX-COVER-REPORT.md) |
| [`GFX-PRESENT-REPORT.md`](reports/GFX-PRESENT-REPORT.md) |
| [`GFX-TITLE-REPORT.md`](reports/GFX-TITLE-REPORT.md) |
| [`GFX-WIN-REPORT.md`](reports/GFX-WIN-REPORT.md) |
| [`GFX-WINBORDER-REPORT.md`](reports/GFX-WINBORDER-REPORT.md) |
| [`GFX-WINTITLE-REPORT.md`](reports/GFX-WINTITLE-REPORT.md) |
| [`GFX-WMDELETE-REPORT.md`](reports/GFX-WMDELETE-REPORT.md) |
| [`IFCONV-FIX-REPORT.md`](reports/IFCONV-FIX-REPORT.md) |
| [`IFCONV-REPORT.md`](reports/IFCONV-REPORT.md) |
| [`INLINE-REPORT.md`](reports/INLINE-REPORT.md) |
| [`INDUCT-LEA-REPORT.md`](reports/INDUCT-LEA-REPORT.md) |
| [`LANGDOC-REPORT.md`](reports/LANGDOC-REPORT.md) |
| [`LEA-V2-REPORT.md`](reports/LEA-V2-REPORT.md) |
| [`LEDGER-RED-REPORT.md`](reports/LEDGER-RED-REPORT.md) |
| [`LICM-PRINT-CLOBBER-REPORT.md`](reports/LICM-PRINT-CLOBBER-REPORT.md) |
| [`LICM-REPORT.md`](reports/LICM-REPORT.md) |
| [`LICM-R4-REPORT.md`](reports/LICM-R4-REPORT.md) |
| [`LICM-R5-REPORT.md`](reports/LICM-R5-REPORT.md) |
| [`LICM-R6-REPORT.md`](reports/LICM-R6-REPORT.md) |
| [`LICM-R7-REPORT.md`](reports/LICM-R7-REPORT.md) |
| [`MASTER-HEAD-VERIFY.md`](reports/MASTER-HEAD-VERIFY.md) |
| [`MEMVEC-REPORT.md`](reports/MEMVEC-REPORT.md) |
| [`MEMVEC2-REPORT.md`](reports/MEMVEC2-REPORT.md) |
| [`MEMVEC3-PUSH-REPORT.md`](reports/MEMVEC3-PUSH-REPORT.md) |
| [`MEMVEC4-REPORT.md`](reports/MEMVEC4-REPORT.md) |
| [`MEMVEC5-REPORT.md`](reports/MEMVEC5-REPORT.md) |
| [`NN-NESTED-IVAR-REPORT.md`](reports/NN-NESTED-IVAR-REPORT.md) |
| [`OPT-DIFF-FUZZ-REPORT.md`](reports/OPT-DIFF-FUZZ-REPORT.md) |
| [`OPT-DIFF-FUZZ-V2-REPORT.md`](reports/OPT-DIFF-FUZZ-V2-REPORT.md) |
| [`P0-A64-ROOTCAUSE.md`](reports/P0-A64-ROOTCAUSE.md) |
| [`P0-REPORT.md`](reports/P0-REPORT.md) |
| [`PARFOR-GRAIN-REPORT.md`](reports/PARFOR-GRAIN-REPORT.md) |
| [`PERF-BASELINE-REPORT.md`](reports/PERF-BASELINE-REPORT.md) |
| [`PERF-BASELINE-V653.md`](reports/PERF-BASELINE-V653.md) |
| [`PERF-BASELINE.md`](reports/PERF-BASELINE.md) |
| [`PERF-GATE.md`](reports/PERF-GATE.md) |
| [`PERF-HEAD-AEF4BCB6.md`](reports/PERF-HEAD-AEF4BCB6.md) |
| [`PERF-HEAD-AUDIT.md`](reports/PERF-HEAD-AUDIT.md) |
| [`PERF-R2-B9ALIGN.md`](reports/PERF-R2-B9ALIGN.md) |
| [`PERF-R3-BASELINE.md`](reports/PERF-R3-BASELINE.md) |
| [`PERF-R3-OPTIMIZE.md`](reports/PERF-R3-OPTIMIZE.md) |
| [`PERF-R4-REPORT.md`](reports/PERF-R4-REPORT.md) |
| [`PERF-MERGE-CHECKLIST.md`](reports/PERF-MERGE-CHECKLIST.md) |
| [`PERF-R2-V562.md`](reports/PERF-R2-V562.md) |
| [`PERF-REF-V559.md`](reports/PERF-REF-V559.md) |
| [`PERF-RESIDUAL-AUDIT.md`](reports/PERF-RESIDUAL-AUDIT.md) |
| [`PERF-V558-VERIFY.md`](reports/PERF-V558-VERIFY.md) |
| [`PERF-V559-FINAL.md`](reports/PERF-V559-FINAL.md) |
| [`PERF-V560-GATE.md`](reports/PERF-V560-GATE.md) |
| [`PERF-V560-RECFIX-VERIFY.md`](reports/PERF-V560-RECFIX-VERIFY.md) |
| [`PERF-V563.md`](reports/PERF-V563.md) |
| [`PERF-V564.md`](reports/PERF-V564.md) |
| [`PITFIX-REPORT.md`](reports/PITFIX-REPORT.md) |
| [`POST-MERGE-EVIDENCE.md`](reports/POST-MERGE-EVIDENCE.md) |
| [`PUSH-CLONE-VERIFY.md`](reports/PUSH-CLONE-VERIFY.md) |
| [`PUSH-V5611-REPORT.md`](reports/PUSH-V5611-REPORT.md) |
| [`PUSH-V5612-REPORT.md`](reports/PUSH-V5612-REPORT.md) |
| [`QLMC-AGGZERO-REPORT.md`](reports/QLMC-AGGZERO-REPORT.md) |
| [`REC-INLINE-REPORT.md`](reports/REC-INLINE-REPORT.md) |
| [`REC-INLINE2-REPORT.md`](reports/REC-INLINE2-REPORT.md) |
| [`RECFIX-REPORT.md`](reports/RECFIX-REPORT.md) |
| [`S1-REPORT.md`](reports/S1-REPORT.md) |
| [`S2-M01-REPORT.md`](reports/S2-M01-REPORT.md) |
| [`S2-WIDEN-REPORT.md`](reports/S2-WIDEN-REPORT.md) |
| [`S32-THREAD-REPORT.md`](reports/S32-THREAD-REPORT.md) |
| [`SCALAR-OPT-REPORT.md`](reports/SCALAR-OPT-REPORT.md) |
| [`SCALAR2-REPORT.md`](reports/SCALAR2-REPORT.md) |
| [`SCOPE-BLOCKS-REPORT.md`](reports/SCOPE-BLOCKS-REPORT.md) |
| [`SPRUN-GUARD-REPORT.md`](reports/SPRUN-GUARD-REPORT.md) |
| [`SPRUN-GUARD2-REPORT.md`](reports/SPRUN-GUARD2-REPORT.md) |
| [`QLMC-SELFBUILD-TIMEOUT-REPORT.md`](reports/QLMC-SELFBUILD-TIMEOUT-REPORT.md) |
| [`PERF-SELFCONTROL.md`](reports/PERF-SELFCONTROL.md) |
| [`DIVC-INPLACE-REPORT.md`](reports/DIVC-INPLACE-REPORT.md) |
| [`STAGE0-AGGEQ-REPORT.md`](reports/STAGE0-AGGEQ-REPORT.md) |
| [`STAGE0-CFIX-REPORT.md`](reports/STAGE0-CFIX-REPORT.md) |
| [`STAGE0-UCORE-REPORT.md`](reports/STAGE0-UCORE-REPORT.md) |
| [`STATUS-DOC-REFRESH-REPORT.md`](reports/STATUS-DOC-REFRESH-REPORT.md) |
| [`STATUS-PRINTCLOB-REFRESH-REPORT.md`](reports/STATUS-PRINTCLOB-REFRESH-REPORT.md) |
| [`STD-F64-ELF-REPORT.md`](reports/STD-F64-ELF-REPORT.md) |
| [`STD-RED-REPORT.md`](reports/STD-RED-REPORT.md) |
| [`STORE-DIRECT-REPORT.md`](reports/STORE-DIRECT-REPORT.md) |
| [`STORE-SELECT-REPORT.md`](reports/STORE-SELECT-REPORT.md) |
| [`STR-RUNTIME-REPORT.md`](reports/STR-RUNTIME-REPORT.md) |
| [`SWEEP-V560-REPORT.md`](reports/SWEEP-V560-REPORT.md) |
| [`THREE-END-GATE.md`](reports/THREE-END-GATE.md) |
| [`THREE-END-MERGE-VERIFY.md`](reports/THREE-END-MERGE-VERIFY.md) |
| [`THREEEND-V562-FULL.md`](reports/THREEEND-V562-FULL.md) |
| [`TSTART-TEARDOWN-REPORT.md`](reports/TSTART-TEARDOWN-REPORT.md) |
| [`TOML-SERIAL-REPORT.md`](reports/TOML-SERIAL-REPORT.md) |
| [`TYPE-ALIAS-REPORT.md`](reports/TYPE-ALIAS-REPORT.md) |
| [`UNROLL-REPORT.md`](reports/UNROLL-REPORT.md) |
| [`UNROLL-VAR-REPORT.md`](reports/UNROLL-VAR-REPORT.md) |
| [`UNROLL-LICM2-REPORT.md`](reports/UNROLL-LICM2-REPORT.md) |
| [`V560-FEATURE-GATES-VERIFY.md`](reports/V560-FEATURE-GATES-VERIFY.md) |
| [`V560-MERGE-VERIFY.md`](reports/V560-MERGE-VERIFY.md) |
| [`V560-POST-MERGE-GATE.md`](reports/V560-POST-MERGE-GATE.md) |
| [`V562-PERF.md`](reports/V562-PERF.md) |
| [`V565-RELEASE-GATE.md`](reports/V565-RELEASE-GATE.md) |
| [`V651-INTEGRATION-VERIFY.md`](reports/V651-INTEGRATION-VERIFY.md) |
| [`V651-RELEASE-GATE.md`](reports/V651-RELEASE-GATE.md) |
| [`V652-RELEASE-GATE.md`](reports/V652-RELEASE-GATE.md) |
| [`V653-RELEASE-GATE.md`](reports/V653-RELEASE-GATE.md) |
| [`VEC-INLINE-REPORT.md`](reports/VEC-INLINE-REPORT.md) |
| [`WIN-SUITE-V565.md`](reports/WIN-SUITE-V565.md) |
| [`WIN-WINE-EXEC-REPORT.md`](reports/WIN-WINE-EXEC-REPORT.md) |
| [`XMM-ALLOC-REPORT.md`](reports/XMM-ALLOC-REPORT.md) |
| [`ZEROBAR-MERGE-VERIFY.md`](reports/ZEROBAR-MERGE-VERIFY.md) |
| [`ALLOC-INFRA-REPORT.md`](reports/ALLOC-INFRA-REPORT.md) |
| [`DEFECTS4-REPORT.md`](reports/DEFECTS4-REPORT.md) |
