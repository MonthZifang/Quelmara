# MEMORY-BACKLOG — 两层项目记忆全量挖掘与剩余项核对

> 生成：`python3 tools/dev/memory_mine.py`（只读脚本，标准库；不含第三方依赖）。
> 基准：生成时 HEAD `40ae410`（VERSION 5.56.0，HEAD 提交日 2026-12-14）。
> 输入：`/root/Quelmara/.dsh-project-memory`（第一层）与 `/root/Quelmara/Quelmara/.dsh-project-memory`（第二层）。
> 判定只有三种：**已解决**（有 commit/报告/测试的可复跑证据）、**仍缺**（最新文档/源码仍登记未做）、**无法判定**（证据不足或环境不可复现）。
> 纪律：不把“文档说支持”当证据；每条“已解决”都由脚本校验 commit 与文件/测试，校验不过会自动降级为“无法判定”。

## 0. 输入与解析量

### 0.1 两层记忆

| 层 | 路径 | 桶文件 | 条目（去重） | doc 条目 | symbol 条目 | 文档路径 | 归一化路径 |
|---|---|---:|---:|---:|---:|---:|---:|
| L1 | `/root/Quelmara/.dsh-project-memory` | 1391 | 72698 | 43212 | 29486 | 5453 | 630 |
| L2 | `/root/Quelmara/Quelmara/.dsh-project-memory` | 117 | 9426 | 5872 | 3554 | 684 | 684 |

注意：L1 的 `wt-*` 前缀是工作树隔离，不是不同内容；归一化后同一份文档只算一次。

### 0.2 状态词抽取（全量 doc 条目）

| 层 | 桶 | 条目 | doc 条目 | 含未完成标记的 doc 条目 | 归一化文档路径 |
|---|---:|---:|---:|---:|---:|
| L1 | 1391 | 72698 | 43212 | 4967 | 378 |
| L2 | 117 | 9426 | 5872 | 666 | 407 |

类别关键词命中（“未完成语境”的 doc 条目数；同一份文档在多个工作树会贡献多次，所以它只表示记忆里的热度，不是待办数）：

| 类别 | L1 + L2 命中 | 说明 |
|---|---:|---|
| parfor / 统一核心 | 265 | 关键词 + 未完成状态词同时命中 |
| A64 / arm64 | 324 | 关键词 + 未完成状态词同时命中 |
| gfx / X11 / wine | 121 | 关键词 + 未完成状态词同时命中 |
| 性能优化手法 | 1632 | 关键词 + 未完成状态词同时命中 |
| CI / 门禁 | 959 | 关键词 + 未完成状态词同时命中 |
| 已知 P0 | 211 | 关键词 + 未完成状态词同时命中 |
| 语言 / 运行时能力 | 862 | 关键词 + 未完成状态词同时命中 |

### 0.3 任务 / 洞察 / 向量 / 注入审计

| 项 | 值 |
|---|---|
| tasks.json 任务 | 4 |
| 任务步骤 | 19（completed 13，in_progress 2，pending 4） |
| insights.json 条目 | 17 |
| vectors.json | L1 `l1:1ff422912ad61231:88915968` dim=256 ids=13；L2 dim=256 ids=4 |
| injection-audit 事件 | L1 22；L2 2 |
| 注入 / 丢弃记账 | injected 21；dropped 81 |

### 0.4 判定总账

| 类别 | 已解决 | 仍缺 | 无法判定 |
|---|---:|---:|---:|
| parfor / 统一核心 | 3 | 9 | 1 |
| A64 / arm64 | 4 | 6 | 3 |
| gfx / X11 / wine | 3 | 9 | 3 |
| 性能优化手法 | 1 | 11 | 0 |
| CI / 门禁 | 4 | 6 | 0 |
| 已知 P0 | 1 | 1 | 1 |
| 语言 / 运行时能力 | 0 | 2 | 2 |
| **合计** | **16** | **44** | **10** |

来源校验：102/102 条来源能在两层索引/任务/洞察里点到；证据校验：167/167 条证据命中。

## 1. 已解决（逐条证据）

口径：`来源` 是记忆里登记该问题的位置；`证据` 是 v5.55/v5.56 及更早的交付物。每条都给了可复跑命令或判据脚本。

### 1.1 parfor / 统一核心

**R01 S1 自动并行形状提升 + `--serial`（候选 0 / A）**

- 来源：`handoff/UC-HANDOFF.md`；`handoff/S1-BLOCKERS.md`；`wt-uc/RELEASE.md`；`wt-s1b/S1-REPORT.md`
- 记忆登记：S1 的三条判据实测失败、代码整体回退：`--serial` 在解析期读不到（B-B），降级开关对 `parfor` 零影响；自动提升做在 lowering 之前，而 lowering 手里是 `Node` 值快照（B-A），改 AST pass 看不见。
- 判定：**已解决**
- 证据：commit `f97d7da`；commit `171f8b6`；commit `5c6767e`；`docs/versions/v5.55/CHANGELOG.md`（命中：## 一、统一核心 S1）；`docs/reports/S1-REPORT.md`（命中：## 2. 验收逐条）；`tests/unified_core_test.py`（命中：ordinary）；`tools/dev/check_ucore_parity.py`
- 复核：`python3 tests/unified_core_test.py --qlmc <qlmc>; python3 tools/dev/check_ucore_parity.py --qlmc <qlmc>`
- 边界：修法利用解析期语法字面量判定，避开 B-A；B-A 仍是 L2/L3 的前置（见 M15）。

**R02 S2 / S2+ 归约形状两侧响亮拒绝**

- 来源：`handoff/UC-HANDOFF.md`；`wt-uc/RELEASE.md`；`docs/09-unified-core.md`
- 记忆登记：f64 归约在 stage-0 静默输出 0、在 qlmc 让编译器自己 `vec index out of bounds`；两个归约变量在 stage-0 静默错值、qlmc 诊断错位。
- 判定：**已解决**
- 证据：commit `c46e04a`；commit `8fe4daf`；`docs/versions/v5.55/CHANGELOG.md`（命中：## 二、统一核心 S2+）；`docs/reports/S2-WIDEN-REPORT.md`（命中：两侧同文）；`tests/bad/parfor_f64_red.qma`
- 复核：`python3 tools/dev/check_bad.py`
- 边界：残差：数组元素/struct 字段初值仍可能漏报（M01）。

**R16 stage-0 自动并行对等（同一判据两侧）**

- 来源：`tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`；`handoff/UC-HANDOFF.md`
- 记忆登记：S1 的自动提升只有 qlmc 侧，stage-0 没有同口径判定/降级，`unified_core_test` 的差分无法在三方（stage-0 / qlmc 默认 / qlmc --serial）成立。
- 判定：**已解决**
- 证据：commit `171f8b6`；`docs/reports/STAGE0-UCORE-REPORT.md`（命中：check_ucore_parity）；`tools/dev/check_ucore_parity.py`；`tests/unified_core_test.py`（命中：ordinary）
- 复核：`python3 tools/dev/check_ucore_parity.py --qlmc <qlmc>`
- 边界：两侧同文判定 + 同形状不提升；残差见 M12（@serial 函数级 / toml / 循环变量作用域）。

### 1.2 A64 / arm64

**R03 A64 P0：自举产物“非确定性”根因**

- 来源：`handoff/A64-NONDETERMINISM.md`；`handoff/A64-HANDOFF.md`
- 记忆登记：登记为“同一份源两次冷编产物相同、其中一版编 A64 夹具稳定崩，且注释/探针会改变结果”，怀疑未初始化内存；实际根因是 A64 fix-kind 被二次编码，`kind=48` 被解成 FK_STR。
- 判定：**已解决**
- 证据：commit `c2810c2`；commit `ec999a4`；`docs/reports/P0-A64-ROOTCAUSE.md`（命中：A64 fix-kind 被二次编码）；`docs/versions/v5.55/CHANGELOG.md`（命中：## 三、A64 P0）
- 复核：`用修好的 qlmc 编 t15/fib/t_mem，qemu-aarch64 与 --target elf 逐字节对拍`
- 边界：修法是 12 个调用点改回裸 FK_* + 入口断言；旧 /tmp 崩源本身不在本谱系（U10）。

**R04 A64 块 3：运行库全接线 + 反查闸**

- 来源：`handoff/A64-HANDOFF.md`；`handoff/A64B-NOTES.md`
- 记忆登记：A64 运行库只接了少数例程，CALLRT 未放行；vec/print(bool)/eprint/断言等程序在编译期被点名拒绝，A64 仍是 toy 子集。
- 判定：**已解决**
- 证据：commit `31f1092`；commit `85ba3f1`；commit `083d2c0`；`docs/reports/A64-BLOCK3-REPORT.md`（命中：反查闸）；`tests/a64_mem_test.py`；`docs/versions/v5.55/CHANGELOG.md`（命中：## 四、A64 块 3）
- 复核：`python3 tests/a64_mem_test.py --qlmc <qlmc>`
- 边界：8 个例程接线 + OP_ZERON；反查闸让未接线的 RT_* 编译期点名，不再静默 bl 进 x86 死字节。

**R05 A64 块 4：栈形参 / 窄化截断 / 动态清零 + 8 个实参寄存器**

- 来源：`handoff/A64-HANDOFF.md`；`wt-a64e/A64-REPORT.md`；`handoff/AGFX-HANDOFF.md`
- 记忆登记：实参寄存器只有 x0–x3、无栈形参、无窄化截断/动态清零；gfx 所需的 opcode 47/35 未实现，`--target arm64` 仍被拒。
- 判定：**已解决**
- 证据：commit `c87280c`；commit `41637be`；commit `78d1ed2`；`docs/reports/A64-BLOCK4-REPORT.md`（命中：栈形参）；`docs/versions/v5.56/CHANGELOG.md`（命中：## 一、A64 块 4）；`tests/a64_arch_test.py`
- 复核：`python3 tests/a64_arch_test.py --qlmc <qlmc>; python3 tests/gfx_test.py`
- 边界：块 4 同时把 gfx 必需面（CALLV/CALLR/SYSCALL/DIVC/CSUBNS/RETAGG/RETSRET）放行。

**R11 A64B 死字节的有害部分：`rt_pos` 不再被 x86 例程覆盖**

- 来源：`handoff/A64B-NOTES.md`
- 记忆登记：A64 产物里仍发射整串 x86 运行库（约 5.1 KB 死字节）；更危险的是 late runtime 之后调用的 x86 例程会把 `rt_pos` 覆盖回死字节，`_a64_text_end` 顺序一旦被破坏就 bl 到空处。
- 判定：**已解决**
- 证据：commit `31f1092`；`docs/reports/A64-BLOCK3-REPORT.md`（命中：不再写 `rt_pos`）；`docs/reports/A64-BLOCK3-REPORT.md`（命中：仍要发字节）
- 复核：`python3 tests/a64_mem_test.py --qlmc <qlmc>（含布局零变化与负控）`
- 边界：死字节的体积残留仍在（M07），但不再影响正确性。

### 1.3 gfx / X11 / wine

**R06 AGFX elf 端：X11 建窗 BadMatch 与像素证据**

- 来源：`handoff/AGFX-HANDOFF.md`；`wt-agfx/gfx/REPORT.md`；`wt-agfx/docs/13-gfx.md`
- 记忆登记：elf 端 X11 建窗被 server 回 BadMatch(-3)，像素证据未达成；一度被登记为 qlmc 内存写路径问题，实际是 5 处 X11 协议错（资源 id、CreateWindow 长度、SelectInput、GetImage、PutImage）。
- 判定：**已解决**
- 证据：commit `5e310b0`；`docs/versions/v5.55/CHANGELOG.md`（命中：## 五、三端图形 AGFX）；`docs/07-gaps.md`（命中：4.16 🟡）；`tests/gfx_test.py`
- 复核：`python3 tests/gfx_test.py（需 Xvfb；无 Xvfb 时按脚本 SKIP）`
- 边界：判据是 X server 自己 GetImage：`cpu_cs == dc_cs`；不是“应该能画”。

**R07 AGFX arm64 端：三端图形打通**

- 来源：`wt-agfx/docs/13-gfx.md`；`handoff/AGFX-HANDOFF.md`
- 记忆登记：arm64 端因 A64 发射层未实现 opcode 29/53/54 而编译失败；X11 协议本身架构无关，但 syscall 编号在 x86-64 与 AArch64 上不同。
- 判定：**已解决**
- 证据：commit `78d1ed2`；commit `c5938de`；`docs/versions/v5.56/CHANGELOG.md`（命中：## 三、判据）；`docs/13-gfx.md`（命中：arm64 端自 v5.56）；`tests/gfx_test.py`
- 复核：`QF=qemu-aarch64 python3 tests/gfx_test.py（Xvfb 320x200x24）`
- 边界：[5]/[5b]/[5c]/[5d] 判“能跑 + 与 x86-64 逐字节相同 + 负向明确失败 + 协议编码相同”。

**R08 跨架构 syscall 编号修正（std/x11）**

- 来源：`wt-agfx/docs/13-gfx.md`
- 记忆登记：`std/x11` 注释断言 read/write/close/socket/connect/openat 的编号在 x86-64 与 AArch64 上相同；v5.56 实测为假（41 在 AArch64 上是 io_setup），arm64 连接直接失败。
- 判定：**已解决**
- 证据：commit `c5938de`；`docs/versions/v5.56/CHANGELOG.md`（命中：syscall 编号按 `target_arch()`）；`std/x11.qma`（命中：target_arch()）
- 复核：`同 R07；协议编码仍逐字节相同，变的是 syscall 字面量`
- 边界：代码已修；`docs/13-gfx.md §2.3` 仍留着旧表述，见 M43。

### 1.4 性能优化手法

**R10 基准源码层对齐 gcc 白拿的变换（v4.176–v4.186）**

- 来源：`ins_9cce92e9-c172-4972-a922-b85594d7875a`；`ins_4ee30b4a-6540-40dd-958b-3f74c657dc2e`；`ins_43a7d4ba-7896-43b2-a44e-9f23f8907053`；`ins_8380c264-faef-4af6-9294-ae742a8006ad`；`docs/handoff/PERF-ROADMAP.md`
- 记忆登记：基准与 C 差 1.5–4×，根因是 gcc -O2 自动做 LICM/强度削减/展开/CSE/SWAR，qlmc 不做；当时的解法是在基准 `.qma` 源码层显式写出，并在 `insights.json` 记下“必须用 let 走 callee-saved，临时寄存器不够会回退”的边界。
- 判定：**已解决**
- 证据：commit `08fb0dc`；`docs/versions/v4.177/CHANGELOG.md`（命中：基准源码层）；`docs/versions/v4.181/CHANGELOG.md`（命中：循环展开与强度削减）；`docs/versions/v4.186/CHANGELOG.md`（命中：数据指针直写）；`docs/versions/v4.195/CHANGELOG.md`（命中：恒等式）；`docs/reports/BENCH-AUTO-REPORT.md`（命中：76 项）
- 复核：`WINE=... QLMC=... python3 bench/speed/run.py --langs quelmara c --only <id> --reps 5`
- 边界：只在基准源码层兑现，编译器级 LICM/展开/向量化/vec 布局仍未做（M19–M23、M44）。

### 1.5 CI / 门禁

**R12 统一门禁入口 + 基线红项归类 + 最终门禁报告**

- 来源：`tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`；`docs/05-toolchain.md`
- 记忆登记：门禁只能逐项手跑，基线红项（bad / qlmc_test 版本差、XDG 噪声、elf_diff 已知红、gfx 三红）没有统一归类；Lead 合并阶段要跑 check_docs / check_cases / qlmc_test / selfhost。
- 判定：**已解决**
- 证据：commit `1ae17fc`；commit `b425c3a`；commit `aa829a8`；`tools/dev/gate_all.py`；`docs/reports/GATE-BASELINE.md`（命中：门禁基线）；`FINAL-GATE.md`（命中：最终全套门禁）
- 复核：`python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/gate`
- 边界：FINAL-GATE 记录 6 PASS / 2 FAIL / 0 SKIP，并逐条对照基线 18 条红项；没有改判据。

**R13 A64 / 图形 / 统一核心门禁接进 CI**

- 来源：`tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`；`handoff/A64-HANDOFF.md`
- 记忆登记：A64、gfx、统一核心的判据只在本地零散脚本里，没有 CI job，也没有一条可复跑的本地命令；跨机器回归无法发现。
- 判定：**已解决**
- 证据：commit `7dfb37e`；commit `1c097df`；`.github/workflows/ci.yml`（命中：a64gates）；`tools/dev/run_a64_gates.sh`；`docs/reports/CI-A64-REPORT.md`（命中：a64gates）
- 复核：`bash tools/dev/run_a64_gates.sh --qlmc <qlmc>`
- 边界：CI 里 a64gates 只是“本地可复跑”的镜像；真实 GitHub Actions 首跑仍未发生（M33）。

**R14 最终门禁唯一新增红项：`_emit_call_args` 判据漂移**

- 来源：`tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`；`docs/05-toolchain.md`
- 记忆登记：块 4 把 `32 + 8 * k` / `stk = 32 + 8 * nstk` 两条 Win64 布局字面量搬进 helper，而 qlmc_test 的源码契约仍在原函数体里找它们，导致确定性红项。
- 判定：**已解决**
- 证据：commit `db5b34a`；`tests/qlmc_test.py`（命中：_emit_call_stack）；`FINAL-GATE.md`（命中：判据漂移）
- 复核：`python3 tools/dev/gate_all.py --only qlmc_test --compiler build/qlmc.exe`
- 边界：只同步判据文本、不改判据意图；判据漂移不是源码功能回归。

**R15 每版本 CHANGELOG / 06-status / 门禁的交付流程**

- 来源：`tsk_b93f4579_establish-fast-build-ver_mx4xyksh_ee8689`
- 记忆登记：任务书把“每版本 docs/versions/<ver>/CHANGELOG.md + 06-status + commit + push + CI”列为 pending；当时只有 in_progress 的构建闭环，文档流程还没成形。
- 判定：**已解决**
- 证据：commit `cdac440`；`docs/versions/v5.56/CHANGELOG.md`；`tools/dev/check_docs.py`（命中：版本目录完整性）；`docs/README.md`
- 复核：`python3 tools/dev/check_docs.py`
- 边界：版本目录与索引现在由 check_docs 硬门禁；流程本身已可复跑。

### 1.6 已知 P0

**R09 AGFX 七类“静默错值”：1 条真实、5 条复测不成立、其余归协议层**

- 来源：`wt-agfx/docs/07-gaps.md`；`wt-agfx/gfx/REPORT.md`
- 记忆登记：AGFX 报告 elf 端七类静默错值（`int == str` SIGSEGV、连续 mem_store8 丢写等），一度准备按七类排期；v5.55 复测只有第 1 条真实，第 2–6 条复现不出，BadMatch 类归 X11 协议。
- 判定：**已解决**
- 证据：commit `4548d93`；commit `5e310b0`；`docs/07-gaps.md`（命中：复测不成立）；`docs/reports/P0-REPORT.md`（命中：七类静默错值）；`tests/bad/int_str_cmp.qma`
- 复核：`python3 tools/dev/check_bad.py（int_str_cmp / int_str_cat 两侧同文）`
- 边界：教训：把“库层观察”直接登记成“编译器缺陷”会误导排期；先抓产物实际字节。


## 2. 仍缺（按类别）

口径：来自记忆/最新文档的登记，且没有找到可复跑的交付证据。“入口”是建议动手的位置；规模 S ≤ 半天、M 1–2 天、L > 2 天。

### 2.1 parfor / 统一核心

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M01 | 仍缺 | **S2 残差：f64 初值来自数组元素 / struct 字段**：`let mut s = a[0]`（f64 元素）或 struct 字段做初值时，解析期没有元素类型信息，qlmc 保守放行，产物打印 0（应为归约结果）；stage-0 拒绝。方向为“漏报”的静默错值。 | `handoff/UC-HANDOFF.md` | `docs/reports/S2-WIDEN-REPORT.md`（命中：仍有一条静默错值）；`docs/versions/v5.55/CHANGELOG.md`（命中：S2+ 仍放行）；`bootstrap/qlmc/qlmc.qma` | bootstrap/qlmc/qlmc.qma（解析期 `_expr_f64` / 归约候选）+ tests/bad/ | M |
| M08 | 仍缺 | **G1：worker 没有上下文实参（候选 C）**：合成 worker 签名是 `(lo, hi) -> int`，循环体除下标/常量什么都读不到；任何“对容器做 map/reduce”的负载都写不成 `parfor`。 | `docs/09-unified-core.md`<br>`handoff/UC-HANDOFF.md` | `docs/09-unified-core.md`（命中：**G1**）；`docs/09-unified-core.md`（命中：候选 C）；`bootstrap/qlmc/qlmc.qma` | bootstrap/qlmc/qlmc.qma（`_mk_reduction` / `_lower_for`）+ 解析期捕获检查 | L |
| M09 | 仍缺 | **G2：归约形状过窄（f64 / 非 + 算子 / 多归约）**：可用的归约只有“单变量 + 整型 + `+=`”；f64 求和、其他算子、多归约仍不支持，S2+ 只做了“响亮拒绝”，没有扩大可接受形状。 | `docs/09-unified-core.md` | `docs/09-unified-core.md`（命中：**G2**）；`docs/09-unified-core.md`（命中：现在做不了） | bootstrap/qlmc/qlmc.qma（`S_PARFOR` 归约合成）+ tools/stage0/qlm_native.py | L |
| M10 | 仍缺 | **G3：没有“可并行”的判据（纯/别名/写集合）**：没有别名分析、没有内存写集合、没有循环信息；`_opt_pure` 只覆盖不碰内存的算术操作码，`call/store/load` 一律不纯，编译器无法自己判断一段循环能不能拆。 | `docs/09-unified-core.md` | `docs/09-unified-core.md`（命中：**G3**）；`docs/09-unified-core.md`（命中：要改流水线） | bootstrap/qlmc/qlmc.qma（`_opt_pure` / 优化层）+ docs/09 §1.2 | L |
| M11 | 仍缺 | **G4：没有开销模型（候选 B：grain + 动态领块）**：块数 = `cores()` 1:1，无 grain、无“太小就别并行”的门槛；小 span/忙机器上并行是净亏，而候选 A 在中等负载上正需要它兜住经济性。 | `docs/09-unified-core.md` | `docs/09-unified-core.md`（命中：**G4**）；`docs/09-unified-core.md`（命中：候选 B） | bootstrap/qlmc/qlmc.qma（`S_PARFOR` 降低，块数/领块）+ tools/stage0/qlm_mt.py | M |
| M12 | 仍缺 | **G5 + 残差：`@serial` / `Quelmara.toml` / 循环变量作用域**：CLI `--serial` 有了，但函数级 `@serial`、`[core] multicore=false` 未接进 qlmc；串行 `for` 的循环变量在循环后仍可读（提升版按块作用域，--serial 仍是旧 bug）。 | `docs/reports/S1-REPORT.md`<br>`docs/09-unified-core.md` | `docs/reports/S1-REPORT.md`（命中：`@serial` 函数级属性）；`docs/reports/S1-REPORT.md`（命中：循环变量的既有作用域缺陷）；`docs/09-unified-core.md`（命中：**G5**） | bootstrap/qlmc/qlmc.qma（CLI 开关 / `vmap` 作用域）+ Quelmara.toml | M |
| M13 | 仍缺 | **G6/G7：数据竞争与并行区 IO 没有规则**：rc 只拦“rc 句柄/栈视图跨线程”，vec/map 是句柄语义、无所有权检查；`print` 在 parfor 体里能编过但顺序无定义，也没有禁止。 | `docs/09-unified-core.md` | `docs/09-unified-core.md`（命中：**G6**）；`docs/09-unified-core.md`（命中：**G7**） | docs/09 §1.2 / §5.1 + 02-language.md §8.3（规范先行） | L |
| M14 | 仍缺 | **C4：自动并行没有 `--explain-auto` 通道**：“自动并行生效了”和“把一段本该串行的代码拆错了”在测试里长得一样，缺少“为什么提升/为什么不提升”的解释输出。 | `docs/09-unified-core.md` | `docs/09-unified-core.md`（命中：**C4**） | bootstrap/qlmc/qlmc.qma（解析期判定点）+ qlmc CLI | S |
| M15 | 仍缺 | **B-A：lowering 拿的是 `nodes` 值快照（L2/L3 前置）**：任何“解析期打标记 + 降低期生效”的改造都会撞上：`_lower_stmt` 第一句 `fc.nodes.get(id)` 是值拷贝，pass 改完 AST 后 lowering 仍按旧 `Node` 降级。S1 用纯解析期方案绕开了它；L2/L3 绕不开。 | `handoff/S1-BLOCKERS.md` | `docs/09-unified-core.md`（命中：要改流水线）；`docs/09-unified-core.md`（命中：L2） | bootstrap/qlmc/qlmc.qma（`_lower_block` / `_lower_stmt`） | L |

### 2.2 A64 / arm64

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M02 | 仍缺 | **A64 块 7：f64（D 档）**：FBIN/FCMP/ITOF/FTOI/F64IMM/FNEG 与 RT_F64FMT/FPARSE/ITOF/FTOI 全部未实现；`print(1.5)` 在 arm64 仍是编译期点名拒绝，std/math 与 f64 程序无法编到 arm64。 | `wt-a64e/docs/handoff/A64-EMIT-IR-DESIGN.md`<br>`wt-a64e/A64-REPORT.md` | `docs/reports/A64-BLOCK4-REPORT.md`（命中：FBIN/FCMP/ITOF/FTOI）；`docs/versions/v5.56/CHANGELOG.md`（命中：f64（块 7））；`docs/reports/A64-BLOCK4-REPORT.md`（命中：全部浮点） | bootstrap/qlmc/qlmc.qma（`_emit_ir_a64` + `_a64_gen_runtime`） | L |
| M03 | 仍缺 | **A64 块 8：线程 / 原子（T 档）**：RT_SPAWN/RT_SPAWN_ELF/RT_JOIN、RT_AADD/RT_ACAS/RT_MEMXCHG/RT_MEMDIFF 未接线；A64 上 `cores()` 恒 1，自动并行与 spawn 在 arm64 无法验证。 | `handoff/A64-HANDOFF.md`<br>`docs/09-unified-core.md` | `docs/reports/A64-BLOCK4-REPORT.md`（命中：RT_SPAWN/RT_SPAWN_ELF/RT_JOIN）；`docs/versions/v5.56/CHANGELOG.md`（命中：线程/原子（块 8））；`docs/09-unified-core.md`（命中：A64 无线程） | bootstrap/qlmc/qlmc.qma（A64 运行库）+ std/park / std/sync 的 A64 注入 | L |
| M04 | 仍缺 | **A64 块 9：SIMD（V 档）**：XMMLD/XMMST/XMMRR/XMMRI/XMMSH 未实现；`@simd` 形状在 arm64 上仍是编译期拒绝。 | `wt-a64e/docs/handoff/A64-EMIT-IR-DESIGN.md` | `docs/reports/A64-BLOCK4-REPORT.md`（命中：XMMLD）；`docs/versions/v5.56/CHANGELOG.md`（命中：SIMD（块 9）） | bootstrap/qlmc/qlmc.qma（A64 XMM 槽映射） | M |
| M05 | 仍缺 | **A64 块 10：RT_STR2INT / 网络 / 交叉自举**：字符串转数、`net_*` 一族的 A64 运行库与“用 --target arm64 编 qlmc 自己”均未做；网络还依赖 `std/net/*` 的同类 syscall 编号分叉改造。 | `handoff/A64-HANDOFF.md`<br>`wt-a64e/A64-REPORT.md` | `docs/reports/A64-BLOCK4-REPORT.md`（命中：交叉自举）；`docs/reports/A64-BLOCK4-REPORT.md`（命中：网络内建）；`docs/versions/v5.56/CHANGELOG.md`（命中：RT_STR2INT） | bootstrap/qlmc/qlmc.qma（RT 表）+ std/net/* + qlmc 自举链 | L |
| M06 | 仍缺 | **A64 运行库语义缺口（str_cat / OOM / sret / free）**：`str_cat` 每次 mmap 一页且不与 free 配套；A64 OOM 退出码 3 未按 `uses_free` 对齐；聚合返回 sret 走 x0 而非 AAPCS64 的 x8；`__free` 不校验指针。 | `wt-a64e/A64-REPORT.md` | `docs/versions/v5.55/CHANGELOG.md`（命中：str_cat` 每次 mmap 一页）；`docs/versions/v5.56/CHANGELOG.md`（命中：sret 走 x0）；`docs/reports/A64-BLOCK4-REPORT.md`（命中：A64 的 OOM 退出码是 3） | bootstrap/qlmc/qlmc.qma（`_a64_gen_runtime` / `__alloc` / `RETAGG`） | M |
| M07 | 仍缺 | **A64 产物体积：x86 late runtime 死字节残留**：`_gen_memmove` / `_gen_strcmp` 为了 x86 布局仍在 A64 产物里发字节；无害但让 .text 变长，`START_OFF` 的顺序约束仍需人记住。 | `handoff/A64B-NOTES.md` | `docs/reports/A64-BLOCK3-REPORT.md`（命中：仍要发字节）；`docs/reports/A64-BLOCK3-REPORT.md`（命中：布局零变化） | bootstrap/qlmc/qlmc.qma（A64 拼装循环 / `_a64_gen_runtime`） | S |

### 2.3 gfx / X11 / wine

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M35 | 仍缺 | **win 端不是真窗口（CreateWindowEx 恒 1400）**：本机 wine-10.0 + 无窗口管理器上 `CreateWindowExW/A` 恒返回 0、`GetLastError=1400`，mingw C DLL 同样 1400；当前实现拿 `GetDC(NULL)` 当客户区，没有 HWND。 | `wt-agfx/docs/13-gfx.md`<br>`handoff/AGFX-HANDOFF.md` | `docs/13-gfx.md`（命中：win 端不是真窗口）；`docs/13-gfx.md`（命中：1400） | std/gfx_win.qma（`gfx_win_open` 只有 DC 路径） | L |
| M36 | 仍缺 | **X11 标题：WM_NAME 未接**：`gfx_elf_open` 的 title 参数不生效；X11 核心协议 CreateWindow 没有名字字段，正确做法是建窗后发 ChangeProperty(WM_NAME)，本版没接。 | `wt-agfx/docs/13-gfx.md` | `docs/13-gfx.md`（命中：elf 端标题未实现） | std/x11.qma（WM_NAME / visual / BIG-REQUESTS 协商）+ std/gfx_elf.qma | S |
| M37 | 仍缺 | **X11 visual / depth：只支持默认 24bpp**：直接采用 setup 里 root 的 visual/depth（本环境 24bpp TrueColor）；8/16/32bpp 或非默认 visual 的选择、colormap 协商没做。 | `wt-agfx/docs/13-gfx.md` | `docs/13-gfx.md`（命中：只支持默认 visual/depth） | std/x11.qma + std/gfx_elf.qma（`gfx_elf_open`） | M |
| M38 | 仍缺 | **X11 关闭语义：WM_DELETE_WINDOW 未协商**：`pump` 已实测收到事件且不阻塞，但无窗口管理器环境；“用户点关闭 → gfx_pump 返回 1”的端到端语义未验证。 | `wt-agfx/docs/13-gfx.md` | `docs/13-gfx.md`（命中：关闭语义只测到 pump 非阻塞） | std/x11.qma（`WM_DELETE_WINDOW` / ClientMessage）+ std/gfx_elf.qma | S |
| M39 | 仍缺 | **X11 单请求长度上限：未启用 BIG-REQUESTS**：本服务端 max-request-length=65535 字，PutImage 头 6 字 + 每像素 1 字，单次 present 最多 65529 像素；256×256 会返回负值，大窗口不可用。 | `wt-agfx/docs/13-gfx.md` | `docs/13-gfx.md`（命中：没启用 BIG-REQUESTS） | std/x11.qma（BIG-REQUESTS 协商 + PutImage 分片） | M |
| M40 | 仍缺 | **`gfx_fill_rect` 边界裁剪语义不对称**：左/上为负 → 从 0 裁；右/下越界 → 整块丢弃。当前夹具锁的是现状，若期望四边部分裁剪需要改核心层。 | `wt-agfx/docs/13-gfx.md` | `docs/reports/GFX-COVER-REPORT.md`（命中：边界语义不对称） | std/gfx.qma（`gfx_fill_rect`） | S |
| M41 | 仍缺 | **gfx 功能面：光标 / 键盘 / 字体 / 缩放 / 双缓冲 / 多窗口 / Xauthority**：这些是 AGFX 明确没做的功能；当前只覆盖最小可用子集（开窗、清屏、点/线/矩形/圆、present、读回）。 | `wt-agfx/docs/13-gfx.md` | `docs/13-gfx.md`（命中：没有做的功能） | std/gfx.qma + std/gfx_win.qma + std/x11.qma | L |
| M42 | 仍缺 | **win 端逐原语设备读回未覆盖**：GFX-COVER 的 win 新夹具只做 CPU 侧；win 设备像素证据仍只有 `gfx_hello_win` 的 4×4 GetDIBits，没有逐原语（clear/fill_rect/line/circle）的 win 设备读回。 | `wt-agfx/gfx/REPORT.md` | `docs/reports/GFX-COVER-REPORT.md`（命中：win 端只做 CPU 侧） | tests/gfx_test.py + tests/gfx/ 夹具（win 路径） | S |
| M43 | 仍缺 | **文档漂移：`docs/13-gfx.md §2.3` 仍称 syscall 编号两架构相同**：v5.56 已把 `std/x11` 改成按 `target_arch()` 分支，但 13-gfx 的传输层说明仍写着“这些编号在 x86-64 与 AArch64 上相同”，与 §5 的 arm64 支持矩阵自相矛盾。 | `wt-agfx/docs/13-gfx.md` | `docs/13-gfx.md`（命中：这些编号在 x86-64 与 AArch64 上）；`docs/versions/v5.56/CHANGELOG.md`（命中：syscall 编号按 `target_arch()`） | docs/13-gfx.md §2.3（只改文档，不动代码） | S |

### 2.4 性能优化手法

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M19 | 仍缺 | **编译器没有循环展开器**：v4.159 逐项反汇编确认 qlmc 完全没有展开器；b35/b53 的差距来自 C 侧 4× 展开。v4.181 只是在基准源码层手写展开，编译器零改动。 | `docs/07-gaps.md`<br>`docs/handoff/PERF-ROADMAP.md` | `docs/versions/v4.159/CHANGELOG.md`（命中：完全没有循环展开器）；`docs/07-gaps.md`（命中：真正的缺口（LICM / 展开器 / 向量化 / vec 内联布局）） | bootstrap/qlmc/qlmc.qma（优化层 / 展开 pass） | M |
| M20 | 仍缺 | **编译器没有递归内联**：b3/b77 的 3.7×/3.4× 来自 C 侧递归内联 + 5 层展开；qlmc 朴素发两次递归调用。v4.195 用算法恒等式在基准源码层反超 C，但“编译器变强”没有发生。 | `docs/versions/v4.177/CHANGELOG.md`<br>`docs/versions/v4.195/CHANGELOG.md` | `docs/versions/v4.177/CHANGELOG.md`（命中：递归内联）；`docs/versions/v4.195/CHANGELOG.md`（命中：编译器侧要补递归内联） | bootstrap/qlmc/qlmc.qma（lowering / inline pass） | L |
| M21 | 仍缺 | **LICM 是死 pass；插入机制不安全**：`_licm_inv2` 恒返回 0，一条也提不出去；直接改 `return 1` 会让 b28 SIGSEGV。根因是插入机制（边扫边插 + 手工改活跃区间）不可靠，不是判据本身。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：`_licm_inv2` 恒返回 0）；`docs/07-gaps.md`（命中：SSE2 自动向量化） | bootstrap/qlmc/qlmc.qma（`_opt_licm` / `_ir_insert`） | L |
| M22 | 仍缺 | **自动向量化（b61/b48/b52 的 ISA 例外）**：三个基准的差距全部来自 gcc 的 AVX2 自动向量化；qlmc 的标量代码与 gcc 标量版同速。上界 1.7–2.0×，但成本与风险不匹配，暂不做。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：SSE2 自动向量化） | bootstrap/qlmc/qlmc.qma（优化层 + SSE 发射器） | L |
| M23 | 仍缺 | **ELF 变量寄存器只有 5 个（剩余三项性能差距的共同根因）**：b9_json / b22_knapsack / b79_binary_tree 未压到 ≤1.0 的共同根因是变量池 5 个、临时池 4 个；扩池/改用 RSI/RDI 的尝试要么零收益要么 SIGSEGV。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：## 11. 剩余三项性能差距） | bootstrap/qlmc/qlmc.qma（寄存器分配）+ 运行库 ABI | L |
| M24 | 仍缺 | **`-jN` 与 `-j1` 编自己产物不一致**：同一份 qlmc 源码，stage-2 多线程、stage-3 `-j1`，产物差 5 字节（R8/R9 对调）；多线程本身确定性，是两条路径的分配器状态差异。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：## 10. 待修：`-jN`） | bootstrap/qlmc/qlmc.qma（`_compile_range` / 分配器 baked/sent/vpin） | M |
| M25 | 仍缺 | **ELF 目标 `sleep_ms` SIGSEGV**：`--target elf` 的程序调用 `sleep_ms(n)` 会 SIGSEGV（PE 正常）；待查 ELF 侧 nanosleep 封装的参数指针/栈槽与 std/time、std/timer 的 Linux 可用性。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：## 9. 待修：ELF 目标的 `sleep_ms`） | bootstrap/qlmc/qlmc.qma（ELF nanosleep 运行库）+ std/park_linux.qma | S |
| M26 | 仍缺 | **非负归纳证明的三条保守闸**：`hi` 只认字面量、`<=` 形态整类拒绝、需要 `ndef == 2`；放开后能覆盖 while/len 上界/`<=` 三类常见循环，但要各自证明非负与溢出。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：非负归纳：`hi` 只认字面量常量）；`docs/07-gaps.md`（命中：非负归纳：需要 `ndef == 2`） | bootstrap/qlmc/qlmc.qma（`_nn_loop_induct`） | M |
| M27 | 仍缺 | **vec 窄元素槽压缩（降级项）**：`vec[u8]` 仍按 8 字节槽；真实代码里窄 vec 只有 3 处，收益吃不到，除非将来出现字节缓冲密集的库。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：vec 窄元素槽压缩） | bootstrap/qlmc/qlmc.qma（vec 布局）+ 全部 vec 内建 + A64/C 后端 | L |
| M28 | 仍缺 | **SHA-NI 64 轮序列**：SHA-256 65 ms → ~3 ms（20×）；基础设施已有，但本机 CPU 无该扩展，必须先写 mini-emulator 验证 8 条 xmm 指令语义。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：SHA-NI 64 轮序列） | std/sha256.qma + bootstrap/qlmc/qlmc.qma（xmm 发射） | M |
| M44 | 仍缺 | **vec 内联布局（`[len][cap][data...]`）**：`v.get(i)` 生成 LOADD + 越界检查 + LOADX，C 是一条；每元素多 4–5 条指令。5 次尝试全部失败，最后一次 stage-2 死在 FnCtx 构造；是“跑赢 C”的最大杠杆。 | `docs/handoff/PERF-ROADMAP.md`<br>`docs/perf/ANALYSIS.md` | `docs/handoff/PERF-ROADMAP.md`（命中：vec 双重访存）；`docs/07-gaps.md`（命中：vec 内联布局） | bootstrap/qlmc/qlmc.qma（vec 布局 / `_vec_field` / grow）+ std 容器 | L |

### 2.5 CI / 门禁

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M29 | 仍缺 | **qlmc_test 的 wine XDG 噪声**：wine 把 `error: XDG_RUNTIME_DIR ...` 写到 stderr 首行，而 qlmc_test 有 8 处只比首行/原始 stderr；条数随 wine 会话波动（基线 1–4，最终跑 8），诊断正文与 rc 不受影响。 | `tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`<br>`docs/05-toolchain.md` | `FINAL-GATE.md`（命中：XDG 环境噪声）；`tests/qlmc_test.py`（命中：XDG_RUNTIME_DIR） | tests/qlmc_test.py（`_diag_body()` / to_int 常量比较） | S |
| M30 | 仍缺 | **ELF 后端没有运行时 strtod（`s22_f64print` 已知红）**：qlmc ELF 后端没有运行时 strtod，>16 位/次正规/溢出档的 f64 字面量编不出；`tests/elf_diff.py` 的 KNOWN_RED 里只剩这一条，std/f64 与 std/math 也因此无法编到 ELF。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：ELF 后端没有运行时 strtod）；`tests/elf_diff.py`（命中：s22_f64print）；`FINAL-GATE.md`（命中：已登记缺陷） | bootstrap/qlmc/qlmc.qma（ELF f64 运行库）+ tests/elf_diff.py | M |
| M31 | 仍缺 | **elf_diff 裸字节比较没有时间戳归一化**：B009 时间戳归一化只进了 diff_sweep/qlmc_test 的 stdout 判据；elf_diff 走裸字节比较，任何带 ISO 时间戳的 ELF 夹具都会随机红；`t62_pool_log` 因此拒绝注册。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：7.71 🟡 未修） | tests/elf_diff.py + tests/qlm_stdout_norm.py | S |
| M32 | 仍缺 | **check_cases 的 108 个已知差分缺口**：棘轮门禁以 `--max-gap 108` 放行：108 个可执行夹具未进真差分级；数字不涨也不降，缺口本身没有排期。 | `tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`<br>`docs/BACKLOG.md` | `FINAL-GATE.md`（命中：108 个已知缺口）；`docs/reports/GATE-BASELINE.md`（命中：108） | tests/qlmc_test.py 的 CASES + tools/dev/check_cases.py | L |
| M33 | 仍缺 | **CI 没在真实 GitHub Actions 上跑过；平台矩阵只有 linux**：A64 门禁只在本地等价链路跑过，runner 的 wine 版本/行为未验证；Windows/macOS runner 的 A64 行为不在矩阵里。 | `docs/05-toolchain.md` | `docs/reports/CI-A64-REPORT.md`（命中：没在真实 GitHub Actions 上跑）；`docs/reports/CI-A64-REPORT.md`（命中：CI 里仍未覆盖的边界） | .github/workflows/ci.yml + tools/dev/run_a64_gates.sh | M |
| M34 | 仍缺 | **CI 的 A64 执行路径不覆盖线程/TLS/parfor**：qemu-aarch64 是用户态模拟，只覆盖单线程运行库语义；A64 的 spawn 线程库未接线，线程/TLS/信号/parfor 的 A64 执行路径没有覆盖。 | `docs/09-unified-core.md` | `docs/reports/CI-A64-REPORT.md`（命中：线程/TLS/信号/`parfor` 的 A64 执行路径仍未覆盖） | tests/a64_*.py + .github/workflows/ci.yml（a64gates） | L |

### 2.6 已知 P0

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M16 | 仍缺 | **qlmc 完全没有 `chan[T]` / `select`**：`chan` 在 qlmc 里只是关键字（`K_CHAN`），parse 阶段没有分支；stage-0 可用，qlmc 报“期望表达式”。这是完整语言特性，不是小补丁。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：4.8 🟠 未实现）；`bootstrap/qlmc/qlmc.qma`（命中：K_CHAN） | bootstrap/qlmc/qlmc.qma（parse / TY_CHAN / 运行库 / select） | L |

### 2.7 语言 / 运行时能力

| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |
|---|---|---|---|---|---|---|
| M17 | 仍缺 | **qlmc 聚合字段：嵌套 struct / enum / []T / [N]T / chan 字段**：qlmc 明确拒绝聚合字段（“本版 struct 字段不支持聚合类型”）；需要递归布局、字段偏移累加、嵌套初始化、`o.p.a` 地址链四处改造。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：4.11 🟠 未实现）；`docs/07-gaps.md`（命中：7.74 🟡 qlmc 能力缺口） | bootstrap/qlmc/qlmc.qma（`_ty_size` / struct 布局 / `E_STRUCTLIT`） | L |
| M18 | 仍缺 | **qlmc 语言特性分叉簇（interface / 闭包捕获 / `?` / option 等）**：v5.45 汇总的 qlmc 能力缺口：interface 动态分发、闭包捕获、`float` 别名、`?` 传播、`option[T]`、`len([N]T)`、多载荷 enum、`arena {}`、map 字段、@derive/macro/const fn/泛型 struct 等；多数是“stage-0 支持、qlmc 拒绝”。 | `docs/07-gaps.md` | `docs/07-gaps.md`（命中：7.74 🟡 qlmc 能力缺口） | bootstrap/qlmc/qlmc.qma（parser / 类型系统 / lowering，按特性拆分） | L |

## 3. 仍缺 top-15（供 Lead 决策）

排序口径：先看“错的后果”（静默错值 > 产品后端缺块 > 已知能力红 > 性能 > 稳定性），再看是否卡住其它工作；S/M/L 是纯工程量估计。

| # | ID | 项目 | 为什么现在做 | 入口 | 规模 |
|---:|---|---|---|---|---|
| 1 | M01 | S2 残差：f64 聚合初值的静默错值 | 本清单里仍可复现的“编译器算错但程序继续跑”类缺陷；错值比崩溃更危险，且参考实现 stage-0 也会错。 | bootstrap/qlmc/qlmc.qma（解析期 `_expr_f64` / 归约候选）+ tests/bad/ | M |
| 2 | M02 | A64 块 7：f64 | arm64 后端不能跑任何 f64 程序；std/math、f64 打印与大量真实负载被编译期点名拒绝，三端只完成整型/字符串子集。 | bootstrap/qlmc/qlmc.qma（`_emit_ir_a64` + `_a64_gen_runtime`） | L |
| 3 | M03 | A64 块 8：线程 / 原子 | 不仅补 A64 产品能力，也是“自动并行在 arm64 上可验证”的唯一路径；当前 A64 `cores()` 恒 1。 | bootstrap/qlmc/qlmc.qma（A64 运行库）+ std/park / std/sync 的 A64 注入 | L |
| 4 | M30 | ELF 运行时 strtod（s22_f64print） | 唯一已知的 elf_diff 能力红；同时卡住 std/f64、std/math 等 14 个 A-ports 的 ELF 编译。 | bootstrap/qlmc/qlmc.qma（ELF f64 运行库）+ tests/elf_diff.py | M |
| 5 | M05 | A64 块 10：STR2INT / 网络 / 交叉自举 | 三端产品后端的最后一大块；不做则 arm64 只能跑离线小节目，网络程序仍需 x86。 | bootstrap/qlmc/qlmc.qma（RT 表）+ std/net/* + qlmc 自举链 | L |
| 6 | M04 | A64 块 9：SIMD | 补齐最后一类 opcode；不做会让 `@simd` 在 arm64 上始终是编译期拒绝。 | bootstrap/qlmc/qlmc.qma（A64 XMM 槽映射） | M |
| 7 | M44 | vec 内联布局 | `v.get` 多 4–5 条指令是“跑赢 C”的最大杠杆；5 次失败已把坑摸清，重启成本比新开一项低。 | bootstrap/qlmc/qlmc.qma（vec 布局 / `_vec_field` / grow）+ std 容器 | L |
| 8 | M19 | 编译器循环展开器 | b35/b53 的结构性差距；目前只在基准源码手写展开，编译器能力没有增长。 | bootstrap/qlmc/qlmc.qma（优化层 / 展开 pass） | M |
| 9 | M20 | 编译器递归内联 | b3/b77 的结构性差距；v4.195 的算法恒等式只改了基准，编译器仍朴素发两次递归调用。 | bootstrap/qlmc/qlmc.qma（lowering / inline pass） | L |
| 10 | M21 | LICM / 循环分析 + 插入机制 | LICM 是死 pass，插入机制不安全；不修它，展开与向量化都会复用同一套不可靠的插入。 | bootstrap/qlmc/qlmc.qma（`_opt_licm` / `_ir_insert`） | L |
| 11 | M11 | 自动并行候选 B：grain + 动态领块 | 候选 A 已交付，但中等负载上 24 块打不满会变慢；B 是 A 的经济性前提。 | bootstrap/qlmc/qlmc.qma（`S_PARFOR` 降低，块数/领块）+ tools/stage0/qlm_mt.py | M |
| 12 | M08 | 自动并行候选 C：worker 上下文实参 | 解锁“对容器做 map/reduce”的真实负载；不做则自动并行只覆盖纯索引循环。 | bootstrap/qlmc/qlmc.qma（`_mk_reduction` / `_lower_for`）+ 解析期捕获检查 | L |
| 13 | M29 | qlmc_test 的 XDG 噪声归一化 | 最便宜的 CI 稳定性修复：8 条红项与源码无关，却让每次门禁都要人工归因。 | tests/qlmc_test.py（`_diag_body()` / to_int 常量比较） | S |
| 14 | M31 | elf_diff 时间戳归一化 | 同一约定只贯彻了两个消费点；修完才能把 t62_pool_log 注册进差分，止住随机红。 | tests/elf_diff.py + tests/qlm_stdout_norm.py | S |
| 15 | M36 | gfx X11 完整度（M36–M39）：标题 / 关闭 / visual / BIG-REQUESTS | 三端图形已打通，但“能开窗”之外的产品细节仍缺；256×256 present 直接失败是可见功能洞。 | std/x11.qma（WM_NAME / visual / BIG-REQUESTS 协商）+ std/gfx_elf.qma | M |

## 4. 无法判定（单独列表）

这些条目不能写“已解决”，也不能直接排期：要么证据互相矛盾，要么环境不可复现。每条给出“唯一能定案的方法”。

| ID | 判定 | 条目 | 来源 | 为什么无法判定 | 定案所需证据 |
|---|---|---|---|---|---|
| U01 | 无法判定 | **vreg 编号位移触发 f64 潜伏缺陷（§7.64）** | `docs/07-gaps.md` | 改变 E_BIN 的 vreg 分配顺序会让 `v.x + v.y` 从 4 变成 3；恢复顺序即恢复。无法构造独立最小复现，v5.18 判“不可执行”，v5.45 复核仍未修。<br>缺少能确定性移位 vreg 编号的控制器（PRE-D），现有复现依赖“改编译器内部顺序”。 | 先实现 vreg 编号控制器；或在寄存器分配器里加“编号顺序”断言，证明不再依赖隐式契约。 |
| U02 | 无法判定 | **B-C：qlmc 自编时的三个“静默错”形状** | `handoff/S1-BLOCKERS.md` | S1 实施时记录：同块 `get → set → get` 吞掉后续 eprint；`fns.push` 后再读同一句柄 `vec index out of bounds`；`nodes.push` 与 `stmtline.push` 顺序错会崩。当时只能规避（拆独立函数/立即 return/走 `_node`），没有修根因。<br>S1 之后没有再次触发；当前源码里也没有对应回归夹具，无法判断是已消失还是潜伏。 | 为三个形状各写一个最小 qlmc 自编探针（不依赖 AGFX/parfor），在冷编后逐条验证。 |
| U03 | 无法判定 | **win 端“屏幕可见像素”没有证据** | `wt-agfx/gfx/REPORT.md` | `GetPixel(screenDC)` 恒 `CLR_INVALID`，屏幕抓图也拍不到（无合成器）；“像素进了内存 DC”是实测的，“用户肉眼能看见”没有证据。<br>本机 wine 无窗口管理器/无合成器，无法做截图级验证。 | 在有窗口管理器的真 Windows 或 wine 桌面里跑一次屏幕 GetPixel/截图，并给出像素证据。 |
| U04 | 无法判定 | **win “无显示设备”负向判据不可复现（[2b] SKIP）** | `wt-agfx/docs/13-gfx.md` | `DISPLAY=""` 时 wine 仍报 `rc=0`（`GetDC(NULL)` 成功）；本机无法在不动 mount namespace 的前提下真正藏掉显示，具体回退路径没有定位。<br>环境限制：不是脚本跳过，而是本机无法构造该条件。 | 在 mount namespace 里隐藏 `/tmp/.X11-unix` 后重跑；或在真无显示的 Windows runner 上跑。 |
| U05 | 无法判定 | **win 真窗口在真 Windows 上是否可用** | `wt-agfx/docs/13-gfx.md` | wine 上 `CreateWindowEx` 恒 1400，已证明不是 qlmc ABI 问题（mingw C DLL 同样 1400）；但“代码骨架在真 Windows 上能建窗”没有实测，不算交付。<br>本机只有 wine-10.0，没有真 Windows runner；真窗口代码也未接回主路径。 | 在真 Windows 上跑一次 `CreateWindowExW` + `SetPixel` + `GetPixel`，给出 HWND 与像素读数。 |
| U06 | 无法判定 | **A64 `__alloc` 的原子语义未在多线程下验证** | `handoff/A64-HANDOFF.md` | `__alloc` 的自旋/对齐按单线程 A64 目标验证；A64 的 spawn/join 属块 8，多线程下的原子语义没有验证条件。<br>A64 无接线线程运行库，无法构造多线程 A64 用例。 | M03（块 8）落地后，用多线程 alloc/free 压测 + qemu 对拍，验证自旋与 bss 对齐。 |
| U07 | 无法判定 | **`option[T]` / `result[T,E]` 的状态自相矛盾** | `docs/07-gaps.md` | §4.15 写“✅ 已修（v4.249）：option[T]/result[T,E] 在 qlmc 上完全缺失”已收口；§7.74 的 v5.45 汇总表却仍把 `option[T]` 标成 ❌。两处不能同时为真。<br>文档两处冲突，且没有 v5.45 的 option 专项夹具结果；可能是 §7.74 沿用了旧表。 | 用当前 qlmc 跑 t19/t20 的 option/result 夹具，记录 rc/stdout；再修 §7.74 或 §4.15。 |
| U08 | 无法判定 | **stage-0 回调 ABI 与真 Windows 对齐** | `docs/07-gaps.md` | §7.68 登记四条风险：无 `.pdata`/unwind、qlmc 无 `cstr_read`、bool 返回不截断、stage-0 奇数栈实参时 call 点 rsp≡8。Wine 容忍，真 Windows 不保证。<br>本机只有 Wine；7.68.1/7.68.4 没有运行期判据，无法判定真 Windows 行为。 | 真 Windows 上跑 7 参回调探针并反汇编 call 点；给 PE 加 `.pdata` 后再验异常展开。 |
| U09 | 无法判定 | **A64 `x28` 溢出槽访存路径的覆盖** | `docs/07-gaps.md` | §7.73 登记 `ldr/str [x28,#off]` 代码存在但从未执行；块 2 的第一条判据应是“6 个变量 + print”。后续 a64_frame_slot 套件是否覆盖到 x28 这条路径，文档没有明确结论。<br>后续 A64 套件（frame_slot 12 条）没有逐条说明覆盖的是 s0 还是 x28。 | 在 a64_frame_slot 里加“>5 个变量 + 溢出 + print”并用 objdump 确认命中 x28 槽。 |
| U10 | 无法判定 | **旧 A64 P0 崩源（qlmc_with_block3_runtime.qma）仍会崩** | `handoff/A64-NONDETERMINISM.md` | P0 报告如实记录：那份含二次编码的源用任何编译器编出来都带错 kind，编 t15 仍 `vec index out of bounds`；修复只覆盖 wt-p0a 的源码谱系。该旧源是否还需要迁移，没有结论。<br>旧源只是 /tmp 复现材料，不是仓库分支；是否要修取决于是否还有人当作基线。 | 确认该产物已废弃即关闭；若要保留，按 P0 报告 S5 的 13 处只改 kind。 |

## 5. 任务板交叉核对（tasks.json）

| 任务 | 步骤状态 | 结论 / 去向 |
|---|---|---|
| `tsk_b93f4579_establish-fast-build-ver_mx4xyksh_ee8689`<br>Establish fast build+verify loop (qlmc self-buil | completed 0/5；未完成：Establish fast build+verify loop (qlmc self-build via wine, bench subset, gates)；v4.163: loop unroller for counted loops (b35 3.6x, b62 2.0x, b1, b85, b81)；v4.164+: vec access / double-indirection (b28, b23, b22, b49, b61, b79) | 构建闭环已成形（gate_all + bench + bootstrap）；四个 pending 步骤中，文档流程已交付，但“展开器 / vec 访问 / 递归开销”仍是编译器缺口——转 M19 / M44 / M20。 |
| `tsk_b93f4579_摸清性能基线-找出与-c-对比最差的基准及测量-_mx68mbub_e8f1c1`<br>摸清性能基线：找出与 C 对比最差的基准及测量/对拍工具 | completed 5/5；未完成：全部完成 | 已完成；它交付的是“能测”的基线，不是“已经追平 C”。 |
| `tsk_b93f4579_解析两层项目记忆并核实未完成清单与验收口径_mxmtwnt4_c30cae`<br>解析两层项目记忆并核实未完成清单与验收口径 | completed 3/3；未完成：全部完成 | 解析/补齐动作已完成；任务完成不等于缺口清零，剩余项见 §2。 |
| `tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d`<br>解析项目记忆与文档，核实三条轨道的未完成项（统一核心 / A64 发射层 / 图形接口） | completed 5/6；未完成：Lead：合并、门禁（check_docs/check_cases/qlmc_test/selfhost）、CHANGELOG 与最终验证 | S1/S2+/A64 块 3·4/gfx 已交付；Lead 合并门禁已由 FINAL-GATE/CI 报告收口，但 A64 块 7–10、候选 B/C、gfx 细节仍在 §2。 |

> 读法：任务板的 `completed` 表示“这一步的动作做完了”，不表示“对应缺口清零”。本文件 §2 的剩余项就是任务板之外仍需排期的部分。

## 6. 复跑方法与边界

```bash
python3 tools/dev/memory_mine.py            # 生成本文件
python3 tools/dev/memory_mine.py --strict   # 任一条“已解决”证据校验失败则退出码 1
python3 tools/dev/check_docs.py             # 文档门禁（本文件不写 PASS=NNN 类计数）
```

边界：

1. 本脚本只读记忆目录与仓库；唯一写入是 `MEMORY-BACKLOG.md`，不碰编译器/std/tests/VERSION。
2. shard 里的 doc 条目是**分块摘要**，不是原文全文；因此“记忆登记”只用于定位，最终判定以仓库里的最新报告/源码为准。
3. 记忆索引停在 v5.55 之前（L1 最晚文档 v5.2，L2 最晚 v5.54），所以 v5.55/v5.56 的交付物只能作为**证据**，不能作为来源；来源仍取记忆里的登记。
4. “已解决”依赖 commit 在当前仓库历史可达（`git log --all`）；若仓库被裁剪或 shallow clone，脚本会把条目降级为“无法判定”。
5. 本文件只引用已登记/报告中的判据计数，不新造门禁计数；具体数字以 `FINAL-GATE.md` 与 `docs/06-status.md` 为准。
6. 工作树基线：任务下达时为 `3825ac8`；该提交的 `FINAL-GATE.md` 仍含 `PASS` 计数，`check_docs` 会判红。master 的 `40ae410` 是同一份报告的 docs-only 修正，本工作树已快进到它，再新增本文件与脚本；除这 1 个文档提交外没有其它基线变化。

## 附录 A：记忆抽取样本（归一化来源，至多 20 条）

| 来源（归一化路径:行） | 标题 | 摘要片段 | 命中状态词 |
|---|---|---|---|
| `docs/06-status.md:18` | 1. 回归与对拍 | `t118_iface_own` / `t119_drop` / `t123_derive_enum` / `t124_macro` / `t125_refl_dyn`——自举 parser 未做 interface/impl/泛型单态化、类型约束、泛型 impl 与泛型 enum，v1.96 的 enum 派生 /… | 未做 |
| `docs/06-status.md:35` | 1. 回归与对拍## 1. 回归与对拍 | `t118_iface_own` / `t119_drop` / `t123_derive_enum` / `t124_macro` / `t125_refl_dyn`——自举 parser 未做 interface/impl/泛型单态化、类型约束、泛型 impl 与泛型 enum，v1.96 的 enum 派生 /… | 未做 |
| `docs/06-status.md:86` | 1.2 历史口径（v3.49 及以前，人工记录，已冻结） | `t103_generic_enum` / `t104_generic_enum_impl` / `t116_iface_multi` / `iface_rc` / `iface_rc_a64` / `t118_iface_own` / `t119_drop` / `t123_derive_enum` / `t124… | 未做 |
| `docs/07-gaps.md:1` | 能力缺口与路线 | 能力缺口与路线 > 本文只登记**做不到什么**和**先做什么**。实测数字见 [`06-status.md`](06-status.md)， > 不在此重复。每条尽量给出复核方式或前置条件。 > > 标记：✅ 已可用 ｜ 🟡 部分可用（边界见右栏） ｜ 🚧 规范已定、实现未做 ｜ ❌ 未做 | 未做 / 缺口 |
| `docs/07-gaps.md:44` | 2. 标准库 | `/etc/resolv.conf` 取 nameserver（v3.05 起全部轮询）、自己拼 A 查询、UDP 发 53 端口、自己解析应答（含名字压缩指针），不依赖 glibc/NSS。实测 `example.com` / `cloudflare.com` 真实解析成功。差分测试 `tests/dns_test… | 未做 |
| `docs/07-gaps.md:49` | 2. 标准库 | v1.19 已补） \| 仍缺 Unicode 规范化与大小写折叠；**f64 打印已修（v1.51）**：定点/科学计数按 C 后端口径逐位一致（`__f64_to_str` 有限值路径漏长度前缀已补），仍缺最短往返表示（grisu/ryu） \| \| 数学 \| ✅ v1.47：`exp`/`log`/`log… | 仍缺 |
| `docs/07-gaps.md:360` | 4.8 🟠 未实现：`chan[T]` / `select` 在 qlmc 上**完全缺失** | 4.8 🟠 未实现：`chan[T]` / `select` 在 qlmc 上**完全缺失** ```quelmara let ch = chan[int].open(4) ch.send(1) print(ch.recv()) ``` \| \| 结果 \| \|---\|---\| \| stage-0 \| ✅… | 未实现 |
| `docs/07-gaps.md:426` | 仍未实现：闭包**捕获**外部变量 | 仍未实现：闭包**捕获**外部变量 ```quelmara let base = 100 let g = fn(x: int) -> int { x + base } // qlmc: 未定义变量 base ``` stage-0 输出 `101`。文档 §6.5 完整描述了捕获语义（按值快照、堆上环境、 可逃逸），… | 仍未 / 未实现 |
| `docs/07-gaps.md:471` | 4.11 🟠 未实现：`struct` 嵌套 `struct` 字段（stage-0 支持、qlmc 拒绝） | 4.11 🟠 未实现：`struct` 嵌套 `struct` 字段（stage-0 支持、qlmc 拒绝） ```quelmara struct Inner { a: int, b: int } struct Outer { p: Inner, c: int } let o = Outer { p: Inner {… | 未实现 |
| `docs/handoff/PERF-ROADMAP.md:229` | 为什么是内联 | 为什么是内联 剩余最大比值项的根因是**没有函数内联 / 跨函数常量传播（IPA-CP）**： - b36_call：`add3(a,b,c){return a+b+c}` 小叶子，C 内联成 `acc+=i+1`。 **v4.117 已内联，−78.5%，跌出最大比值榜。** - b57_pow_mod：`pow_… | 未做 |
| `handoff/A64-HANDOFF.md:36` | 交付物 | 交付物 1. `wt-a64e` 代码改动 + 提交 2. `docs/reports/A64-REPORT.md`：每块实现了哪些 opcode / 哪些夹具在 qemu 下逐字节一致 / x86 产物零差异证据 / 未做的块 3. `--target arm64` 的 CLI 使用说明更新（`qlmc --usage` 文案 + `doc… | 未做 |
| `handoff/A64B-NOTES.md:1` | A64-B 交接笔记（a64b-dev，分支 a64b，基线 f6b14c3） | A64-B 交接笔记（a64b-dev，分支 a64b，基线 f6b14c3） > **状态：本轮没有交付代码。** wt-a64b 工作树已还原干净（`git status` 空）， > 分支停在 `f6b14c3`。写了一半的 `_a64_gen_alloc_a64` + `_a64_text_end` **未冷… | 未验证 |
| `handoff/A64B-NOTES.md:32` | 3. `mem_store8 / mem_load8` 目标程序：**没跑通（arm64 侧未跑）** | 3. `mem_store8 / mem_load8` 目标程序：**没跑通（arm64 侧未跑）** - 目标程序 `/tmp/a64b/t_mem.qma`（就任务书那 6 行）：x86-64 `--target elf` stdout = `65\n66\n`（`od -c` 核对），`--target win… | 未实现 / 未跑 |
| `handoff/AGFX-HANDOFF.md:61` | 交付物 | 交付物 1. `std/gfx.qma` + `std/gfx_win.qma` + `std/x11.qma` + `std/gfx_elf.qma`（或你实测更合理的四件划分，但**必须分层**） 2. `tests/gfx/` 夹具 + `tests/gfx_test.py`（可复跑的判据脚本，缺 Xvfb 时… | 没做 |
| `handoff/S1-BLOCKERS.md:1` | S1（自动并行）的硬阻塞 —— 三条，供 `docs/07-gaps.md` 登记 | S1（自动并行）的硬阻塞 —— 三条，供 `docs/07-gaps.md` 登记 > 来源：`wt-uc` 分支 S1 实施记录（实施者 ucore-dev）。S1 的判据 1/2/3 **实测失败**， > 代码已整体回退，不是"没做完"，而是**在现有 pipeline 上按 handoff 的方案做不出来**… | 没做 |
| `handoff/S1-BLOCKERS.md:203` | 附：S1 判据实测汇总（全部失败/不可执行） | 附：S1 判据实测汇总（全部失败/不可执行） \| 判据 \| 期望 \| 实测 \| 结论 \| \|---\|---\|---\|---\| \| 1 `--target arm64` 不提升 \| 产物无 parfor 路径 \| `--target arm64` 编译期就报 `尚未实现 opcode 87` … | 未实现 |
| `handoff/UC-HANDOFF.md:81` | 交付物 | 交付物 1. `wt-uc` 里的代码改动 + 提交（`git add -A && git commit -m "feat(ucore): ..."`）。 2. `/root/Quelmara/wt-uc/RELEASE.md`：改了什么 / 判据逐条实测输出 / 产物字节差异清单 / 未做的事。 3. 提交前跑：`… | 未做 |

## 附录 B：关键词与判定规则

- 未完成状态词：`未做/未实现/仍未/仍缺/仍潜伏/待做/待修/待查/未接/未覆盖/未验证/未实测/未跑/没做/没有证据/无法/缺口/遗留/残余/不支持/暂不/风险/没启用`。
- 类别关键词：parfor / 统一核心：parfor/统一核心/自动并行/归约/ucore/grain/worker/串行；A64 / arm64：a64/arm64/aarch64/qemu/发射层/块 3/块 4/块 7/块 8；gfx / X11 / wine：gfx/x11/图形/窗口/wine/createwindow/putimage/xvfb；性能优化手法：性能/基准/bench/licm/展开/向量化/寄存器/vec 内联/优化；CI / 门禁：门禁/ci/gate/差分/check_docs/qlmc_test/elf_diff/cases；已知 P0：p0/静默错值/崩溃/非确定/sigsegv/错值；语言 / 运行时能力：chan/闭包/interface/泛型/option/聚合字段/嵌套 struct/语言特性。
- 已解决硬条件：来源全部可达 + 至少 1 个 commit + 至少 1 个文件/测试 + 全部证据命中；任何一条不满足即自动降级为“无法判定”。
- 仍缺硬条件：来源可达 + 登记锚点（最新文档/源码）命中；锚点消失则降级，要求人工复核“是不是已经修了但没更新本账本”。

---

本文件由脚本生成：L1 1391 个桶 / 72698 条去重条目，L2 117 个桶 / 9426 条；未完成状态词命中 5633 条 doc 条目；账本共 70 条（已解决 16 / 仍缺 44 / 无法判定 10）。

## 6. v5.58 收口对照（2026-12-15）

| 旧 ID | 原条目 | 本版状态 |
|---|---|---|
| M01 | S2 残差：f64 聚合初值静默错值 | ✅ v5.57 已修（容器来源解析期同文拒绝，check_bad 107/107） |
| M02 | A64 块 7：f64 | ✅ v5.57 已修（14 编码器 + 6 opcode + F64FMT，a64_f64 44/44） |
| M19 | 编译器循环展开器 | ✅ v5.58（4× 展开；b35 在 unroll-only 上 21.1→10.5 ms、0.99× C；**final 上被 ifconv 回归到约 2.0×，task-44 修复中**） |
| M21 | LICM / 循环分析 + 插入机制 | ✅ v5.58（机制重写、零候选零回归；LOAD 外提仍等别名分析） |
| M29 | qlmc_test 的 XDG 噪声归一化 | ✅ v5.58（8 条环境假红转 PASS，678/0） |
| M30 | ELF 运行时 strtod（s22_f64print） | ✅ v5.57（fparse_elf，elf_diff 0 已知红） |
| M31 | elf_diff 时间戳归一化 | ✅ v5.58 复核（v5.46 已修，t62 连跑 PASS） |
| M36–M39 | gfx X11 完整度（标题/关闭/visual/BIG-REQUESTS） | ✅ 标题/关闭已接（v5.57）；visual/BIG-REQUESTS 仍缺 |
| M44 | vec 内联布局 | ⬜ 已审计：bounds-off 下与 gcc 同形、计时区无 vec 操作；判据改靶 `tests/vec_inline_test.qma`，待新形状 |
| U01/U02 | vreg 移位 / 自编静默错形状 | ⬜ 未复现；三条探针已进 CASES 作永久防护 |
| — | **新增：自动向量化广度** | ⬜ vec[int]（句柄语义）、点积 `a[i]*b[i]`、f64、A64 NEON |
| — | **新增：标量 codegen** | ⬜ 归纳变量强度削减、常量除数零守卫、内联 + 常量传播、字符串运行时 |
| — | **新增：递归差距** | ⬜ b3/b77 3.6×，需尾调用/内联 |
| — | **新增：展开器广度** | ⬜ 形参界循环（b53）、`--no-unroll` 开关 |

## 7. v5.58 最终实测（HEAD `0e5a7c2`，编译器 md5 `8b5bf64e…`）

- 门禁：`gate_all` **8 PASS / 0 FAIL / 0 SKIP**；`qlmc_test` 712/0；
  `elf_diff` 279 通过 / 4 跳过 / 0 失败（283 例）；`gfx_test` 25/0/1（arm64 恢复）；
  自举不动点 q1==q2；check_docs/check_cases(108)/check_bad(107) PASS。
- 性能（同机 min-of-5）：b35 10.5 vs C 10.6（0.99×）；b65 6.8（较 pre-ifconv −12.8%）；
  b62 15.9 vs 8.7（1.83×）；b13 136.5 vs 84.2（1.62×）；自动向量化向量段
  归约 2.93–3.09×、点积 2.83–2.86×；归一化全表中位 1.25×/几何 1.22×。
- **v5.59 待办（共享任务板 task-46..52，均已建好待派）**：
  1) vec[int] 运行期上界归约（b61/b48/b52，预计最大 SIMD 缺口）；
  2) 归纳变量强度削减 + 常量除数守卫消除（b62）；
  3) 递归调用开销削减（b3/b77 3.6×）；
  4) 窄内联 v1（b57）；
  5) 字符串运行时快路径（b5/b46）；
  6) 历史缺陷批次 2（backlog_gen 7.73 + 7.61/7.64/7.74 复核，至少修 1 项）；
  7) 参考基线重跑（本版已完成，可作 v5.59 的对照）。

## 8. v5.59 WIP 分支（已提交、**未合并**，供下一轮复验）

> 2026-12-15 晚：并行 agent 在验证阶段遇到基础设施中断（PI_AI_ERROR），
> 成果已按分支落盘，均未合并 master；master 保持 v5.58 的 8/0/0 门禁状态。

| 分支 | 内容 | 已验证证据 | 未完成 |
|---|---|---|---|
| `callopt`（`c010bd2`+`c52f565`） | `return <变量>` 无 defer 不 pin + `ADD slot;RET slot` 死往返消除；A64 保持不变的安全门 | b3 9.105→7.501ms（−17.6%）、b77 0.827→0.674（−18.5%）、b36/b57 ±1%；不动点 | 全量 qlmc_test/elf_diff、A64 逐字节 A/B、报告 |
| `inline`（`14f1fe7`+`9de6c6f`） | 内联 v1（多返回/for/调用链/形参拷贝 + `--no-inline`）；非负归纳补丁草稿 | b57 反事实 166→120ms（−28%，校验和 288251 不变） | sound 性审计、不动点、全量门禁、报告 |
| `vec3`（`43afe08`） | vec[int] 运行期上界归约草稿（b61/b48/b52） | 尚无可信判据 | 几乎全部（形状匹配/语义/性能/门禁） |
| `scalaropt`（`a8ee4b6`） | 模归纳 + 常量除数零守卫草稿（b62） | 上一轮 qlmc_test 714/0（build/qE.exe） | 不动点、两趟性能、非匹配 A/B、报告 |

下一轮建议顺序：callopt 复验收合并 → scalaropt → inline（b57 最大单点收益）→ vec3（最大 SIMD 缺口）。

## 9. v5.60 backlog（v5.59 收口时冻结，均有实测数据/报告）

| 项 | 结论/数据 | 证据入口 |
|---|---|---|
| b13/b74 LEA 强度削减（常量左置 + ADD/SUB→lea + MUL 2/3/4/5/8/9→lea） | `3*n+1` 现为 `mov+imul+mov+add`（4 条，imul 在串行链）；C 一条 lea。b13 122ms vs C 84（1.45×）；b74 内层 9 条 vs C 5 条 | `docs/reports/PERF-RESIDUAL-AUDIT.md` §b74/b13；task-57 描述含施工图 |
| 单实参 var±const 折叠进实参寄存器（b3/b77） | 实现后静态 3 条→1 条 lea、动态指令 −10.8%，但 b3/b77 墙钟 **+7.6%/+7.2%**（指令更少反而更慢，疑布局/BTB 或 VM 计时效应）→ 未采用 | `wt-callarg`（分支 callarglea，commit 13612e2，未合并）、`/var/tmp/callarglea/` |
| 条件存储选择（store-select cmov，b23） | b23 2.27× 是真实 codegen 差距：qlmc 保留 `cmp+jle` 双路径，C 同源写法 gcc -O2 也 if-convert；补丁已在 `wt-ifstore`（未验证） | `wt-ifstore`、task-61 记录 |
| 递归重写/内联（b3/b77 3.0×） | 3.0× = ×2.14（每调用 codegen vs C -fno-inline）× ×1.42（gcc 递归内联）；需 M20 递归内联，非调用约定 | `docs/reports/PERF-V559-FINAL.md` 附录 E、`docs/reports/PERF-RESIDUAL-AUDIT.md` |
| gate_all aux tier（backlog_gen/backlog_status/check_names 进第 9 项） | 两条台账红曾因不在 8 项里漏到发布 HEAD；已人工清零（ledgerred） | `docs/reports/LEDGER-RED-REPORT.md`、task-63 |

## 10. v5.60 收口（2026-12-15）

- 新增：自递归单层内联（b3 +22%/b77 +23%）、条件存储选择（b23 −15%）、
  64 位 store 值直出（b72 −15%/b18 −13%）、内层寻址折叠（b28 −11%）、
  shift→op copy coalescing（b81 −29%）、LEA v2（b65 −7.6%）。
- P0 修复：条件取反静默错值、recinline RET0、recinline deep 爆栈（b58 0.89ms）。
- 门禁：gate_all 17 PASS + std_elf_lib 环境超时（单跑 65/65）；qlmc_test 754/0；
  elf_diff 297/4/0；gfx 25/0/1；A64 252/252 同；不动点 3d4f1fba。
- 未修：b66_integrate +7~13%（task-83，常量左置 `3*x` 指令选择）；
  b3/b77 二层递归内联（L）；b23 store 端口；b13/b28 循环级重写。
- vec push 快路径实测 −0.8%，已从 backlog 划掉（POST-MERGE-EVIDENCE §6）。
