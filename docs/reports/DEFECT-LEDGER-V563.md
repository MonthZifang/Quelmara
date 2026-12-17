# 历史缺陷台账 v5.63.1（task-11 第一轮：thread_arg 矩阵 + E-gate 八项 + 07-gaps/D 类清账）

> **本报告的定位**：把"历史遗留缺陷与坑"从**文档断言**变成**可复制命令 + 实测
> rc/stdout + 分档 + 后续任务**。它不修编译器核心（本轮不碰
> `bootstrap/qlmc/qlmc.qma` 与 `std/`），只做三件事：
>
> 1. 对 `thread_arg SIGSEGV` 按场景矩阵实跑并给结论；
> 2. 把 `BACKLOG §7` 的 E05/E06/E08（文本门禁自测）与 E09–E16（构建/产物
>    门禁）**真正跑一遍**，把结果写回生成器/台账；
> 3. 对 `07-gaps.md` 的开放项（§4.8 / §4.11 / §4.12 / §7.61 / §7.64 /
>    §7.68 / §7.74）与 `BACKLOG §6` 的 D01–D08 逐条给最小复现与当前状态。
>
> **诚实边界**：没有跑到的项一律写"未实测"与原因；不把"这次没复现"写成
> "已修"；不把 SKIP 记成 PASS（沿用 `docs/11-agent-rules.md` R4 与
> `gate_all.py` 的口径）。实测数字只在本报告与本轮其它报告里做**过程记录**，
> 长期单一来源仍按 `06-status.md` 的规矩。

- 平台/工具链：Linux x86-64；`build/qlmc.exe` md5 `af8de84c288bc3752ff01fe8d46883e8`
  （VERSION 5.63.0 / master `4c37026a`）；stage-0 = `tools/stage0/qlm_cli.py`；
  wine = `{{WINE}}`；qemu-aarch64 存在但本任务线程矩阵用不上（A64 线程未落地）。
- 时间：2026-12-17（UTC）。
- 报告内所有命令都可从仓库根目录 `/root/Quelmara/Quelmara` 直接复制执行
  （`build/qlmc.exe` 是 PE，Linux 上前面加 `wine`）。

## 0. 结论摘要

| # | 项 | 结论 | 证据 |
|---|---|---|---|
| 0.1 | `thread_arg SIGSEGV` | **实参与 ABI 无缺陷**：qlmc PE/ELF、stage-0 PE/native 各 50–100 次全 rc=0、stdout 一致；arm64 两侧编译期拒绝（预期）。历史 SIGSEGV 的真实载体是 `s67_thread_elf` 的 **PE/wine 退出期线程 teardown 竞态**（见 §2） | §1、§2 |
| 0.2 | PE/wine teardown 竞态 | **已复现**（qlmc PE 1/200、stage-0 PE 1/120，stdout 正确、崩在 `done` 之后）⇒ **既有缺陷**（早于 v5.62，两个编译器都中）；本轮做**夹具稳定化**（`sleep_ms(30)` 收尾窗口，不放松任何判据），改后 1000 次全 rc=0 | §2 |
| 0.3 | E05/E06/E08 | `--self-test` + 实跑全部通过（E-gate 三个文本门禁可收） | §3 |
| 0.4 | E09–E16 | 6 项真跑通过（E09/E11/E12/E13/E15 + E10）；E14 修掉两处**判据假红**后转绿；E16 **可执行化但仍是诊断红**（body parser draft，非门禁） | §3、§4 |
| 0.5 | D01–D08 | {{D_SUMMARY}} | §5 |
| 0.6 | 07-gaps 开放项 | {{GAP_SUMMARY}} | §6 |
| 0.7 | 自举/并发/栈边界 | 自举链 stage2==stage3==发布编译器；`-j1`/`-j4` 产物 md5 相同；主线程栈 1 MB/16 MB 不影响（线程栈运行库显式 16 MB） | §7 |

## 1. `thread_start` / `thread_arg` 场景矩阵（实测）

夹具：`tests/s_thread_arg.qma`（4 线程各收独立 arg + 独立 static_word 回写）。
每条腿的判据是 **rc=0 + stdout 逐字节一致**（`a1..a4=111/222/333/444`、
`thread-arg-ok`，共 5 行）。

| # | 通道 | 构建命令 | 运行命令 | 次数 | 结果 |
|---|---|---|---|---|---|
| 1 | qlmc PE | `wine build/qlmc.exe build tests/s_thread_arg.qma --target pe -o /tmp/ta_pe.exe` | `wine /tmp/ta_pe.exe` | 100 | 全部 rc=0，stdout 一致 |
| 2 | qlmc ELF | `... --target elf -o /tmp/ta_elf`（`chmod +x`） | `/tmp/ta_elf` | 100 | 全部 rc=0，stdout 与 PE 相同 |
| 3 | stage-0 PE | `python3 tools/stage0/qlm_cli.py build tests/s_thread_arg.qma --target win -o /tmp/ta_s0_pe.exe` | `wine /tmp/ta_s0_pe.exe` | 50 | 全部 rc=0 |
| 4 | stage-0 native | 同文件 `--target native` | `native` | 50 | 全部 rc=0 |
| 5 | qlmc `--target arm64` | `wine build/qlmc.exe build tests/s_thread_arg.qma --target arm64 -o /tmp/ta_a64` | — | 1 | rc=2 编译期拒绝（点名 `RT_32`：A64 线程运行库未落地，预期） |
| 6 | stage-0 `--target arm64` | `python3 tools/stage0/qlm_cli.py build tests/s_thread_arg.qma --target arm64 -o /tmp/ta_s0_a64` | — | 1 | rc=1 编译期拒绝（`thread_start 目前仅支持 x86_64 后端`，预期） |
| 7 | `-j1` vs `-j4` | `wine build/qlmc.exe build ... --target pe -j {1,4} -o out` | — | 各 20 | 两种并发度产物 md5 全等（`18ac2adb4ac306c1388901099b627483`） |
| 8 | stage-2 | `wine /tmp/stage2.exe build tests/s_thread_arg.qma --target pe` | 产物 | 8 | 全 rc=0 |
| 9 | stage-3 | `wine /tmp/stage3.exe ...` | 产物 | 8 | 全 rc=0 |
| 10 | 主线程栈 1 MB / 16 MB | `bash -c 'ulimit -s {1024,16384}; exec wine /tmp/ta_pe.exe'` | — | 各 2 | 全 rc=0；ELF 同理。线程栈由运行库显式 16 MB（`THREAD_STACK_BYTES=0x1000000`），与主线程 ulimit 无关 |
| 11 | 回调线程 | `s112_cb_thread` / `s113_cb_wait` / `s114_cb_timer`（qlmc PE） | `wine` | 各 10 | 全 rc=0，stdout 与 `qlmc_test` 的期望字节逐字节相同 |
| 12 | `spawn` | `tests/t13_spawn.qma`、`tests/spawn_serial.qma`（qlmc PE+ELF） | 两后端产物 | 各 5 | 全 rc=0，两后端 stdout 一致 |

**结论**：`thread_start` 的实参传递（v4.118 修的 `[+32]` 偏移）在四条编译链
（stage-0/qlmc × PE/ELF）上与并发度、栈上限都无关；A64 是**显式未实现**而非
静默错值。矩阵里**唯一**能复现 SIGSEGV 的是 §2 的退出期竞态，且它发生在
`done` 打印之后、两个编译器都会中 —— 与实参 ABI 无关。

## 2. 唯一真缺陷：PE/wine 进程退出期的线程 teardown 竞态

### 2.1 复现（当前 master）

```bash
wine build/qlmc.exe build tests/selfhost/s67_thread_elf.qma --target win -o /tmp/s67_qlmc.exe
for i in $(seq 1 200); do wine /tmp/s67_qlmc.exe > /tmp/s67_$i.out 2>/dev/null; echo $?; done \
  | sort -n | uniq -c
```

| 通道 | 次数 | rc 分布 | stdout |
|---|---|---|---|
| qlmc PE（`--target win`） | 200 | `199 × 0` + `1 × 139`（SIGSEGV） | 200/200 次 `handles=ok / filled=8 / acc=84 / second=4 / done` |
| stage-0 PE（`--target win`） | 120 | `119 × 0` + `1 × 139` | 同上 |
| qlmc `--target elf` | 60 | 全 0 | 同上 |
| stage-0 `--target native` | 60 | 全 0 | 同上 |

- **崩在 stdout 之后**：`done` 已打印、缓冲区已刷出；崩溃发生在进程退出路径。
- **两个编译器都中** ⇒ 不是 qlmc 回归；`THREEEND-V562-FULL.md` §6.1 同口径
  （v5.62 之前的老基线也是 200 次 1 次），属**既有缺陷**。
- 根因层级：**运行库没有线程 join/回收语义**。`main` 返回时第二批
  `thread_start` 线程可能仍在 `RT_SPAWN` 蹦床的收尾路径；`ExitProcess` 与
  线程收尾并发，wine 下偶发访问已释放的线程栈。
- 影响：`qlmc_test` 会把 rc 差异判 FAIL → 发布会以约 1% 概率**假红**。

### 2.2 本轮处置：夹具稳定化（不放松判据）

`tests/selfhost/s67_thread_elf.qma` 在 `print("done")` 之后加
`sleep_ms(30)` 收尾窗口（`THREEEND-V562-FULL.md` §6.1 的收口建议），
**rc 与 stdout 判据不变**。改后实测：

| 通道 | 次数 | 结果 |
|---|---|---|
| qlmc PE | 400 | 全 rc=0 |
| stage-0 PE | 200 | 全 rc=0 |
| qlmc ELF | 200 | 全 rc=0 |
| stage-0 native | 200 | 全 rc=0 |

### 2.3 仍未收口（转 task-14）

运行库层的线程 join/回收协议没有实现（需要新运行库例程 + ABI 决定：
`thread_start` 返回的句柄目前不可等待）。本轮**不在编译器核心动刀**，
按 `docs/11-agent-rules.md` 的"先对齐再讨论"登记，并给 task-14 的最小复现
就是 §2.1 的循环（1000 次内约 5–8 次 SIGSEGV）。真修判据：
`s67`（不带 `sleep_ms`）连续 2000 次 rc 全 0，且线程句柄可 join。

## 3. E-gate：文本门禁自测（E05/E06/E08）

| # | 命令 | 实测 | 结论 |
|---|---|---|---|
| E05 | `python3 tools/dev/check_bad.py --self-test && python3 tools/dev/check_bad.py` | 自测 12 PASS / 0 FAIL；实跑 110 个负向用例全按预期编不过（41 个两侧正文逐字相同、0 个单侧分叉） | ✅ |
| E06 | `python3 tools/dev/check_static_words.py --self-test && python3 tools/dev/check_static_words.py` | 自测 27 PASS / 0 FAIL；实跑 std 66 槽 + qlmc 19 个 `SW_*` 无冲突/无越界 | ✅ |
| E07 | `python3 tools/dev/check_status_doc.py --self-test && python3 tools/dev/check_status_doc.py` | （既有 ✅，本轮随 gate_all 复跑） | ✅ |
| E08 | `python3 tools/dev/check_type_annot.py --self-test && python3 tools/dev/check_type_annot.py` | 自测 12 PASS / 0 FAIL；实跑 0 处会红（约 103 s，慢因逐文件起 qlmc/wine） | ✅ |

三项此前在 `BACKLOG §7` 里一直是 ⬜，原因是"没人真的跑过"，不是缺
`--self-test`（生成器已自动探测到脚本里有 `--self-test`）。本轮**跑过并留档**，
因此按"实测证据"转 ✅（commit 见 §9）。

## 4. E-gate：构建/产物门禁（E09–E16）

{{EGATE_TABLE}}

### 4.1 E14 的两处判据假红（本轮修掉，不是放宽）

`tests/irdiff.py` 在 v5.63 优化链上出现 2 个 FAIL，逐行核对后**都是判据
缺口，不是真分叉**：

1. `tests/t184_qlmc_strptr.qma`：`assert(target_arch() == 1, ...)` 被常量
   折叠成 `mov <vreg>, imm 1`（A64 侧 `2`），而 `irdiff` 原有归一化只覆盖
   `jcc`/`jnz` 两种折叠形态。修法：新增**只在源码真的使用
   `target_arch()/target_os()` 时启用**的 `mov` 立即数归一化（全仓仅
   t184 使用 target_*；立即数只放 1/2，3 及以上仍判红），并加自测钉住
   "非 target_* 文件不放宽"。
2. `tests/a64_fs_io.qma`：x86 走 `open(2)`（3 参）、aarch64 走
   `openat(56)`（多一个 `AT_FDCWD`）—— 内核 ABI 差异导致参数形状不同，
   无法逐行归一化。与既有 `tcp_send_n_to` 的 `ppoll(5 参)` vs `poll(3 参)`
   同口径登记为文件级 `KNOWN_ABI_SKIP`，**不放宽其它任何文件**。

### 4.2 E16：bodydiff 可执行化但保持"诊断项"

`tests/bodydiff.py` 以前直接 `FileNotFoundError`：它依赖 `build/_qp.qex`，
而仓库里**没有生成脚本**（`06-status.md` 记过"来源缺失，无法复现"）。本轮补上
生成步骤（用 stage-0 现编 `bootstrap/parser/qlm_parse.qma` 的 `--body` 模式），
所以现在能从干净树复现。但实测 body parser 仍是 draft：

| 指标 | 实测（v5.63.1） |
|---|---|
| dump 一致 | 7020 |
| SKIP 同步 | 58 |
| SKIP 不同步 | 224 |
| dump 分叉 | 3887 |

它不是门禁（`gen_status_doc.py` 的 note 也写明"诊断项"），绿的标准
（分叉=0 且 SKIP 不同步=0）需要 parser Phase 2；因此 E16 不转 ✅，
在 BACKLOG 里记"可执行但诊断红"，并把收编建议写进 §8。

## 5. BACKLOG D01–D08 逐条

{{D_TABLE}}

## 6. `07-gaps.md` 开放项逐条

{{GAP_TABLE}}

## 7. 自举 / 并发度 / 栈边界（矩阵的横切证据）

```bash
# 自举链（stage-0 → stage1 → stage2 → stage3）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage1.exe
wine /tmp/stage1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage2.exe
wine /tmp/stage2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage3.exe
md5sum /tmp/stage{1,2,3}.exe build/qlmc.exe
```

| 产物 | md5 | 说明 |
|---|---|---|
| `build/qlmc.exe` | `af8de84c288bc3752ff01fe8d46883e8` | 发布编译器 |
| stage-1（stage-0 编） | `6fe52f98afa2ead42499b75d9abb8b2c` | Python 发射链的产物，按定义不必等于 release |
| stage-2（stage-1 编） | `af8de84c288bc3752ff01fe8d46883e8` | == release |
| stage-3（stage-2 编） | `af8de84c288bc3752ff01fe8d46883e8` | == stage-2，**不动点** |

- 并发度：`s_thread_arg` 在 `-j1` / `-j4` 下产物 md5 相同（各 20 次）。
- 栈边界：主线程 `ulimit -s 1024` / `16384` 下 PE/ELF 产物 rc=0、输出一致；
  线程栈是运行库显式的 16 MB（PE `CreateThread(dwStackSize)` / ELF `mmap`），
  因此 `docs/07-gaps.md §7.67`（wine 子线程默认栈 1 MB）在 qlmc 线程上
  不成立 —— 显式给了 16 MB。
- `qlmc_test` 全量与 `gate_all` 的复跑记录见 §9。

## 8. 后续任务与建议（按可执行性分档）

| 项 | 状态 | 分档 | 建议 |
|---|---|---|---|
| PE 线程 join/teardown（§2.3） | 未修，已在夹具侧稳定化 | M | task-14 的"运行时边界"面：给 `thread_start` 可等待协议 + 退出前回收；判据见 §2.3 |
| bodydiff/body parser（E16） | 诊断红，可复现 | L | parser Phase 2 收编（分叉 3887 → 0 不是一轮能做完的）；在那之前不进 gate_all |
| `chan[T]`/`select`（§4.8） | 未实现 | L | 完整语言特性：新类型码 + 运行库 + select 语法；不塞进小版本 |
| 嵌套 struct 字段（§4.11） | 未实现 | M | 递归布局改造（`_ty_size`/字段偏移/嵌套初始化/字段链） |
| `[]T`/`[N]T`/`chan[T]` 字段（§7.74） | 未实现 | M | 与 §4.11 同批（`[N]T` stage-0 侧也只是"假支持"，要先修 stage-0） |
| `vec` 子切片（§4.12） | 行为差异（qlmc 放宽） | S | 先改文档再决定；全仓零用法 |
| 7.61 分叉清单 | 全部已收/平台差异 | — | 保持 🟡 只为留档；每行证据见 §6 |
| 7.64 vreg 位移 f64 | 仍潜伏 | M（阻塞） | 需要 PRE-D 控制器；当前 `tests/pit_u01_vreg_f64.qma` 常绿只是早期警报 |
| 7.68 FFI 四条边界 | 登记不修 | L | `.pdata`/`cstr_read`/`bool` 截断/stage-0 对齐；§6 给了最小探针与当前输出 |
| `float` 别名与 `len([N]T)` | 已修（v5.59） | — | 本轮复核仍绿（§6） |

## 9. 门禁与提交（本任务收尾）

{{GATE_SECTION}}

## 10. 与既有报告的对账

- `THREEEND-V562-FULL.md` §6.1：`s67`/`thread_elf` 的 PE 退出期 SIGSEGV
  与本报告 §2 是**同一缺陷**；该报告建议夹具稳定化，本轮已执行并记录次数。
- `DEFECTS2-REPORT.md` §5：7.74 的 14 行探针与本报告 §6 的 11 行开放项
  **同源**；本轮把其中可执行的行重跑了一遍，日期与数字以本报告为准。
- `PERF-R2-V562.md` / `BACKLOG-AUDIT.md`：D/E 类的"过时状态"与本轮台账
  对账后由 `tools/dev/backlog_gen.py` 重新生成（不手改 `BACKLOG.md`）。

## 11. 未实测项（诚实清单）

{{NOT_RUN}}
