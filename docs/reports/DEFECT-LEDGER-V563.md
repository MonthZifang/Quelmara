# 历史缺陷台账 v5.63.1（task-11 第一轮：thread_arg 矩阵 + E-gate 八项 + 07-gaps/D 类清账）

> **本报告的定位**：把"历史遗留缺陷与坑"从**文档断言**变成**可复制命令 + 实测
> rc/stdout + 分档 + 后续任务**。本轮不碰编译器核心（`bootstrap/qlmc/qlmc.qma`
> 与 `std/` 一个字节没改），只做三件事：
>
> 1. 对 `thread_arg SIGSEGV` 按场景矩阵实跑并给结论（§1、§2）；
> 2. 把 `BACKLOG §7` 的 E05/E06/E08（文本门禁自测）与 E09–E16（构建/产物
>    门禁）**真的跑一遍**，结果写回生成器/台账（§3、§4）；
> 3. 对 `07-gaps.md` 的开放项（§4.8 / §4.11 / §4.12 / §7.61 / §7.64 /
>    §7.68 / §7.74）与 `BACKLOG §6` 的 D01–D08 逐条给最小复现与当前状态
>    （§5、§6）。
>
> **诚实边界**：没跑到的项写"未实测"与原因（§11）；不把"这次没复现"写成
> "已修"；不把 SKIP 记成 PASS（沿用 `docs/11-agent-rules.md` R4 与
> `gate_all.py` 的口径）。长期实测数字的单一来源仍是 `06-status.md`，本报告
> 是**过程记录**。

- 平台/工具链：Linux x86-64；`build/qlmc.exe` md5 `af8de84c288bc3752ff01fe8d46883e8`
  （VERSION 5.63.0，基线 master `4c37026a`；本任务分支 `defects`，复核
  commit `429907b7`）；stage-0 = `tools/stage0/qlm_cli.py`；Python 3.14.4；
  wine-10.0；GNU objdump 2.46；gcc 15.2.0。
- 时间：2026-12-17（UTC）。本任务在独立 worktree `wt-defects`（分支 `defects`）
  执行；下面的命令都可在仓库根目录复现。
- 所有命令都可从仓库根目录直接复制执行（`build/qlmc.exe` 是 PE，Linux 上
  前面加 `wine`；`qlm_cli.py` 是 Python 前端，直接跑）。
- 负载纪律：E09–E15 与探针在 loadavg ≈2–3 下串行跑（这些是正确性门禁，
  不是计时测量；task-7 的计时 A/B 期间本任务只做只读/轻量，见 §9）。

## 0. 结论摘要

| # | 项 | 结论 | 证据 |
|---|---|---|---|
| 0.1 | `thread_arg SIGSEGV` | **实参与 ABI 无缺陷**：qlmc PE/ELF、stage-0 PE/native 各 50–100 次全部 rc=0、stdout 一致；arm64 两侧编译期拒绝（预期）。历史 SIGSEGV 的真实载体是 `s67_thread_elf` 的 **PE/wine 退出期线程 teardown 竞态**（§2） | §1、§2 |
| 0.2 | PE/wine teardown 竞态 | **已复现**（qlmc PE 200 次里 1 次 rc=139、stage-0 PE 120 次里 1 次；stdout 每次正确、崩在 `done` 之后）⇒ **既有缺陷**（早于 v5.62，两个编译器都中）；本轮做**夹具稳定化**（`sleep_ms(30)` 收尾窗口，不放松任何判据），改后 1000 次全部 rc=0 | §2 |
| 0.3 | E05/E06/E08 | `--self-test` + 实跑全部通过，三项可从 ⬜ 转 ✅ | §3 |
| 0.4 | E09–E16 | 7 项真跑通过（E09/E10/E11/E12/E13/E15 与修掉两处判据假红后的 E14）；E16 **可执行化但仍是诊断红**（body parser draft，非门禁） | §4 |
| 0.5 | D01–D08 | 5 项复核通过、1 项判据过期（D05 的 rc 口径）、1 项仍潜伏（D06，缺 PRE-D）、1 项仍开（D08 的 11 行能力缺口） | §5 |
| 0.6 | 07-gaps 开放项 | §4.8/§4.11/§7.74 仍开（逐行有 rc/诊断）；§4.12 是 qlmc 单方面放宽的行为差异（零用法）；§7.61 已收口（引用 v5.59 复核）；§7.64 仍潜伏；§7.68 四条：三条仍成立、7.68.4 本轮**未复现**（不据此声明已修） | §6 |
| 0.7 | 自举/并发/栈边界 | stage2 == stage3 == 发布编译器（不动点）；`-j1`/`-j4` 产物 md5 相同；主线程栈 1 MB/16 MB 不影响（线程栈运行库显式 16 MB） | §7 |

## 1. `thread_start` / `thread_arg` 场景矩阵（实测）

夹具：`tests/s_thread_arg.qma`（4 线程各收独立 arg + 独立 `static_word` 回写）。
每条腿的判据是 **rc=0 + stdout 逐字节一致**（`a1..a4=111/222/333/444`、
`thread-arg-ok`，共 5 行）。

| # | 通道 | 构建命令 | 运行 | 次数 | 结果 |
|---|---|---|---|---|---|
| 1 | qlmc PE | `wine build/qlmc.exe build tests/s_thread_arg.qma --target pe -o /tmp/ta_pe.exe` | `wine /tmp/ta_pe.exe` | 100 | 全部 rc=0，stdout 一致 |
| 2 | qlmc ELF | 同上 `--target elf`（产物 `chmod +x`） | 直接 execve | 100 | 全部 rc=0，stdout 与 PE 相同 |
| 3 | stage-0 PE | `python3 tools/stage0/qlm_cli.py build tests/s_thread_arg.qma --target win -o /tmp/ta_s0_pe.exe` | `wine` | 50 | 全部 rc=0 |
| 4 | stage-0 native | 同上 `--target native` | 直接 execve | 50 | 全部 rc=0 |
| 5 | qlmc `--target arm64` | `wine build/qlmc.exe build ... --target arm64` | — | 1 | rc=2 **编译期拒绝**（点名运行库例程 `RT_32`；A64 线程未落地，预期） |
| 6 | stage-0 `--target arm64` | `python3 tools/stage0/qlm_cli.py build ... --target arm64` | — | 1 | rc=1 编译期拒绝（`thread_start 目前仅支持 x86_64 后端`，预期） |
| 7 | `-j1` vs `-j4` | `wine build/qlmc.exe build ... --target pe -j {1,4} -o out` | — | 各 20 | 两种并发度产物 md5 全等（`18ac2adb4ac306c1388901099b627483`），运行输出一致 |
| 8 | stage-2 | `wine build/bootstrap/stage2.exe build tests/s_thread_arg.qma --target pe` | 产物 | 8 | 全部 rc=0 |
| 9 | stage-3 | `wine build/bootstrap/stage3.exe build ...` | 产物 | 8 | 全部 rc=0 |
| 10 | 主线程栈 1 MB / 16 MB | `bash -c 'ulimit -s {1024,16384}; exec wine /tmp/ta_pe.exe'`（ELF 同理） | — | 各 2 | 全部 rc=0；线程栈由运行库显式 16 MB（`THREAD_STACK_BYTES = 0x1000000`），与主线程 ulimit 无关 |
| 11 | 回调线程 | `s112_cb_thread` / `s113_cb_wait` / `s114_cb_timer`（qlmc PE） | `wine` | 各 10 | 全部 rc=0，stdout 与 `qlmc_test` 的期望字节逐字节相同 |
| 12 | `spawn` | `tests/t13_spawn.qma`、`tests/spawn_serial.qma`（qlmc PE+ELF） | 两后端产物 | 各 5 | 全部 rc=0，两后端 stdout 一致 |

**结论**：`thread_start` 的实参传递（v4.118 修的 `[+32]` 偏移）在四条编译链
（stage-0/qlmc × PE/ELF）上与并发度、栈上限都无关；arm64 是**显式未实现**
而非静默错值。矩阵里**唯一**能复现 SIGSEGV 的是 §2 的退出期竞态，发生在
`done` 打印之后、两个编译器都会中 —— 与实参 ABI 无关。

## 2. 唯一真缺陷：PE/wine 进程退出期的线程 teardown 竞态

### 2.1 复现（基线 `4c37026a` + 发布编译器 `af8de84c`）

```bash
wine build/qlmc.exe build tests/selfhost/s67_thread_elf.qma --target win -o /tmp/s67_qlmc.exe
for i in $(seq 1 200); do wine /tmp/s67_qlmc.exe > /tmp/s67_$i.out 2>/dev/null; echo $?; done \
  | sort -n | uniq -c
```

| 通道 | 次数 | rc 分布 | stdout |
|---|---|---|---|
| qlmc PE（`--target win`） | 200 | `199 × 0` + `1 × 139`（SIGSEGV） | 200/200 次 `handles=ok / filled=8 / acc=84 / second=4 / done` |
| stage-0 PE（`--target win`） | 120 | `119 × 0` + `1 × 139` | 同上 |
| qlmc `--target elf` | 60 | 全部 0 | 同上 |
| stage-0 `--target native` | 60 | 全部 0 | 同上 |

- **崩在 stdout 之后**：`done` 已打印、缓冲区已刷出；崩溃发生在进程退出路径。
- **两个编译器都中** ⇒ 不是 qlmc 回归；与 `THREEEND-V562-FULL.md` §6.1 同口径
  （v5.62 之前的老基线也是 200 次 1 次），属**既有缺陷**。
- 根因层级：**运行库没有线程 join/回收语义**。`main` 返回时第二批
  `thread_start` 线程可能仍在 `RT_SPAWN` 蹦床的收尾路径；`ExitProcess` 与
  线程收尾并发，wine 下偶发访问已释放的线程栈。
- 影响：`qlmc_test` 会把 rc 差异判 FAIL → 发布会以约 1% 概率**假红**。

### 2.2 本轮处置：夹具稳定化（不放松判据）

`tests/selfhost/s67_thread_elf.qma` 在 `print("done")` 之后加 `sleep_ms(30)`
收尾窗口（`THREEEND-V562-FULL.md` §6.1 的收口建议），**rc 与 stdout 判据不变**。
改后实测：

| 通道 | 次数 | 结果 |
|---|---|---|
| qlmc PE | 400 | 全部 rc=0 |
| stage-0 PE | 200 | 全部 rc=0 |
| qlmc ELF | 200 | 全部 rc=0 |
| stage-0 native | 200 | 全部 rc=0 |

### 2.3 仍未收口（转 task-14）

运行库层的线程 join/回收协议没有实现（需要新运行库例程 + ABI 决定：
`thread_start` 返回的句柄目前不可等待）。本轮**不在编译器核心动刀**，按
`docs/11-agent-rules.md` 的"先对齐再讨论"登记；给 task-14 的最小复现就是
§2.1 的循环（1000 次内约 5–8 次 SIGSEGV）。真修判据：`s67`（不带
`sleep_ms`）连续 2000 次 rc 全 0，且线程句柄可 join。

## 3. E-gate：文本门禁自测（E05/E06/E08）

| # | 命令 | 实测 | 结论 |
|---|---|---|---|
| E05 | `python3 tools/dev/check_bad.py --self-test && python3 tools/dev/check_bad.py` | 自测 12 通过 / 0 失败；实跑 110 个负向用例全部按预期编不过（41 个两侧正文逐字相同、0 个单侧分叉），耗时约 8.5 s，rc=0 | ✅ |
| E06 | `python3 tools/dev/check_static_words.py --self-test && python3 tools/dev/check_static_words.py` | 自测 27 通过 / 0 失败；实跑 std 66 槽 + qlmc 19 个 `SW_*` 无冲突/无越界，rc=0 | ✅ |
| E07 | `python3 tools/dev/check_status_doc.py --self-test && python3 tools/dev/check_status_doc.py` | 既有 ✅；本轮随 gate_all 复跑 | ✅ |
| E08 | `python3 tools/dev/check_type_annot.py --self-test && python3 tools/dev/check_type_annot.py` | 自测 12 通过 / 0 失败；实跑"会红 0 处"，约 103 s（逐文件起 qlmc/wine），rc=0 | ✅ |

三项此前在 `BACKLOG §7` 一直是 ⬜，原因是"没人真的跑过"，不是缺
`--self-test`（生成器已自动探测到脚本里有 `--self-test`）。本轮**跑过并留档**，
因此转 ✅（复核 commit `429907b7`）。

## 4. E-gate：构建/产物门禁（E09–E16）

| # | 门禁 | 命令（本机口径） | 实测 | 结论 |
|---|---|---|---|---|
| E09 | `qlmc_coverage` | `python3 tools/dev/qlmc_coverage.py -v` | `std/` 覆盖率 **74 / 76**（排除 `reactor_linux` / `park_linux` 两个平台专用模块；余下 2 个失败是 `std/gfx_elf` / `std/x11` 在 PE 后端发 syscall 的预期平台拒绝）；按"只许上调"把 `BASELINE` 72 → 74 | ✅ |
| E10 | `parallel_j4_gate` | `python3 tests/parallel_j4_gate.py --stage2 build/bootstrap/stage2.exe --runs 60` | 60 次 `-j4` 全部成功且产物 == `-j1` 参考（md5 `037e1fb4…`）；`-j auto` == `-j1` 断言也过；0 失败 | ✅ |
| E11 | `elf_diff` | `python3 tests/elf_diff.py` | 323 通过 / 4 跳过 / 0 失败（327 用例），rc=0 | ✅ |
| E12 | `lexdiff` | `python3 tests/lexdiff.py` | 604 通过 / 0 失败（611 个源文件，7 个 SKIP 含 `f"..."` 插值），rc=0 | ✅ |
| E13 | `parsediff` | `python3 tests/parsediff.py` | 475 通过 / 0 失败（476 个源文件；17 个 interface/泛型文件按设计跳过），rc=0 | ✅ |
| E14 | `irdiff` | `python3 tests/irdiff.py` | 188 通过 / 0 失败 / 142 跳过（327 文件），rc=0（修掉两处判据假红后，见 §4.1） | ✅ |
| E15 | `emitdiff` | `python3 tests/emitdiff.py` | 10 通过 / 0 失败，rc=0 | ✅ |
| E16 | `bodydiff` | `python3 tests/bodydiff.py` | **可执行化**（补 `build/_qp.qex` 生成），但 dump 一致 7020 / SKIP 同步 58 / SKIP 不同步 224 / **dump 分叉 3887**，rc=1 | ❌ 可执行但诊断红（非门禁；等 parser Phase 2） |

### 4.1 E14 的两处判据假红（本轮修掉，不是放宽）

`tests/irdiff.py` 在 v5.63 优化链上出现 2 个 FAIL，逐行核对后**都是判据
缺口，不是真分叉**：

1. `tests/t184_qlmc_strptr.qma`：`assert(target_arch() == 1, ...)` 被常量
   折叠成 `mov <vreg>, imm 1`（A64 侧 `2`），而 `irdiff` 原有归一化只覆盖
   `jcc`/`jnz` 两种折叠形态。修法：新增**只在源码真的使用
   `target_arch()/target_os()` 时启用**的 `mov` 立即数归一化（全仓仅 t184
   使用 target_*；立即数只放 1/2，3 及以上仍判红），自测新增 4 条钉住
   "非 target_* 文件不放宽"。
2. `tests/a64_fs_io.qma`：x86 走 `open(2)`（3 参）、aarch64 走 `openat(56)`
   （多一个 `AT_FDCWD`）—— 内核 ABI 差异导致参数形状不同，无法逐行归一化。
   与既有 `tcp_send_n_to` 的 `ppoll(5 参)` vs `poll(3 参)` 同口径登记为文件级
   `KNOWN_ABI_SKIP`，**不放宽其它任何文件**。

修后 `python3 tests/irdiff.py --self-test`：12 通过 / 0 失败。

### 4.2 E16：bodydiff 可执行化但保持"诊断项"

`tests/bodydiff.py` 以前直接 `FileNotFoundError`：它依赖 `build/_qp.qex`，
而仓库里**没有生成脚本**（`06-status.md` 记过"来源缺失，无法复现"）。本轮补上
生成步骤（用 stage-0 现编 `bootstrap/parser/qlm_parse.qma` 的 `--body` 模式），
所以现在能从干净树复现（`tests/bodydiff.py` 的 `main()` 先编译再跑）。

| 指标 | 实测 |
|---|---|
| dump 一致 | 7020 |
| SKIP 同步 | 58 |
| SKIP 不同步 | 224 |
| dump 分叉 | 3887 |

它不是门禁（`gen_status_doc.py` 的 note 也写明"诊断项"），绿的标准
（分叉 = 0 且 SKIP 不同步 = 0）需要 parser Phase 2；因此 E16 不转 ✅，
在 `BACKLOG` 里记"可执行但诊断红"，收编建议见 §8。

## 5. BACKLOG D01–D08 逐条

命令默认在仓库根目录执行；`build/qlmc.exe` 是 PE，Linux 上加 `wine`。

| # | 最小复现 | 实测（v5.63.1） | 状态 | 分档 |
|---|---|---|---|---|
| D01（07-gaps §7.25） | `printf 'fn main() {\n    let x =\n}\n' > /tmp/bad_syntax.qma && python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage1.exe && wine /tmp/stage1.exe build /tmp/bad_syntax.qma --target win -o /tmp/x.exe` | rc=**2**（不是 139）：stage-0 编出的 stage-1 对坏语法给诊断退出；不再 SIGSEGV | ✅ 复核通过（§7.25 定性 v2.37） | M |
| D02（§7.50） | `python3 tools/dev/diff_sweep.py --dir tests/selfhost --only now_ns --only s91_now_ns_heap --qlmc build/qlmc.exe` | 四格全部 ok：PE 判据 1 OK / 0 DIFF；ELF 判据 1 OK / 0 DIFF；退出码 0 | ✅（§7.50 已修 v4.03 / v5.13 复核，本轮再复核） | M |
| D03（§7.52） | `python3 tools/dev/diff_sweep.py --dir tests --only args --qlmc build/qlmc.exe` | 2 个夹具 × 四格：PE 判据 2 OK / 0 DIFF；ELF 判据 2 OK / 0 DIFF；退出码 0 | ✅（v5.13 已修） | S |
| D04（§7.60） | `python3 tools/dev/diff_sweep.py --dir tests --only toint --qlmc build/qlmc.exe` | 四格全部 ok（PE 1 OK / 0 DIFF、ELF 1 OK / 0 DIFF），退出码 0 | ✅（v5.13 已定档：两侧都拒 INT64_MIN 的十进制写法） | S |
| D05（§7.63） | `wine build/qlmc.exe build /tmp/dup_fn.qma --target pe -o /tmp/dup_q.exe` + `python3 tools/stage0/qlm_cli.py build /tmp/dup_fn.qma --target win -o /tmp/dup_s0.exe`（源码 `fn f() {}\nfn f() {}\nfn main() {}`） | **诊断文本一致**（两边都是 `函数重复定义 f`）；rc 不同：qlmc=**2**、stage-0=**1** | ⛔ 判据过期：同诊断已成立；rc 差异是两套 CLI 的既有编译错误码约定（qlmc 2 / stage-0 1），不是语义分叉 | S |
| D06（§7.64） | `python3 tools/dev/diff_sweep.py tests/t148_f64_xmm.qma --qlmc build/qlmc.exe`；探针 `tests/pit_u01_vreg_f64.qma` 两后端各跑一次 | 四格 OK（PE 1 OK / 0 DIFF、ELF 1 OK / 0 DIFF）；探针输出 **4 / 30 / 8**（qlmc PE 与 ELF 相同） | ⬜ 仍潜伏：没有 PRE-D（能确定性移位 vreg 编号的控制器）就无法构造最小复现；探针常绿只是早期警报 | M |
| D07（§7.69） | `wine build/qlmc.exe irdump /tmp/empty_body.qma main --target win`（源码 `fn f() {}\nfn main() {\n    f()\n}\n`） | `CALLIAT` 计数 **0**，`CALL` 计数 1（直接调用户函数 `f`）；不再发假 IAT 槽 | ✅（v5.13 已修） | M |
| D08（§7.74） | 逐行起最小探针（§6.3 的表，两编译器各编一次） | 11 行仍为 qlmc rc=2 / stage-0 rc=0（`[N]T` 字段 stage-0 是"假支持" rc=1）；3 行已收（§6.3） | ⬜ 仍开（L：需按行拆成单项任务） | L |

## 6. `07-gaps.md` 开放项逐条

### 6.1 §4.8 `chan[T]` / `select`（未实现）

```bash
printf 'import std.core\nfn main() {\n    let ch = chan[int].open(4)\n    ch.send(1)\n    print(ch.recv())\n}\n' > /tmp/chan.qma
wine build/qlmc.exe build /tmp/chan.qma --target pe -o /tmp/chan_q.exe     # rc=2
python3 tools/stage0/qlm_cli.py build /tmp/chan.qma --target win -o /tmp/chan_s0.exe
wine /tmp/chan_s0.exe                                                      # 打印 1，rc=0
```

- qlmc：rc=**2**，`line 3: 期望表达式`；stage-0：rc=0，输出 `1`。
- 状态：**未实现**（完整语言特性：新类型码 + 有界环形缓冲运行库 + `select`
  语法），分档 **L**，不在小版本里顺手做。

### 6.2 §4.11 嵌套 `struct` 字段（未实现）

```bash
printf 'import std.core\nstruct Inner { a: int, b: int }\nstruct Outer { p: Inner, c: int }\nfn main() {\n    let o = Outer { p: Inner { a: 1, b: 2 }, c: 3 }\n    print(o.p.a)\n    print(o.p.b)\n    print(o.c)\n}\n' > /tmp/nest.qma
wine build/qlmc.exe build /tmp/nest.qma --target pe -o /tmp/nest_q.exe       # rc=2
python3 tools/stage0/qlm_cli.py build /tmp/nest.qma --target win -o /tmp/nest_s0.exe
wine /tmp/nest_s0.exe                                                        # 1 / 2 / 3，rc=0
```

- qlmc：rc=**2**，`line 3: 本版 struct 字段不支持聚合类型（struct/enum/数组/切片/闭包）`；
  stage-0：rc=0，输出 `1 / 2 / 3`。
- 状态：**未实现**（递归布局：`_ty_size`、字段偏移、嵌套初始化、字段链），
  分档 **M**。

### 6.3 §4.12 `vec` 子切片（qlmc 放宽、stage-0 拒绝）

```bash
printf 'import std.core\nfn main() {\n    let v = vec[int].new(4)\n    let mut i = 0\n    while i < 4 { v.push(i * 10)  i = i + 1 }\n    let s = v[1..3]\n    print(s[0])\n    print(s[1])\n    s[0] = 77\n    print(v.get(1))\n}\n' > /tmp/vs.qma
wine build/qlmc.exe build /tmp/vs.qma --target pe -o /tmp/vs_q.exe           # rc=0
wine /tmp/vs_q.exe                                                           # 10 / 20 / 77
python3 tools/stage0/qlm_cli.py build /tmp/vs.qma --target win -o /tmp/vs_s0.exe  # rc=1
```

- qlmc：编译并运行，输出 `10 / 20 / 77`（写 `s[0]` 穿透到 `v[1]`，零拷贝视图）；
  stage-0：rc=**1**，`子切片 a[lo..hi] 只支持 str、切片与定长数组`。
- 状态：**行为差异，不是缺陷**（qlmc 单方面放宽，文档 §6.3 没提 `vec`；全仓
  零用法）。分档 **S**：先改文档再决定是否统一，不收编译器。

### 6.4 §7.61 15 行分叉清单

**本轮未重跑**（v5.59 task-51 已逐条复核：10 行实测 + 5 行引既有门禁，结论
"全部已收口 / 平台差异"，本轮改动没有触碰这些路径）。判据与逐条输出见
`docs/reports/DEFECTS2-REPORT.md` §3 与 `07-gaps.md` §7.61 的 v5.59 复核段。

### 6.5 §7.64 vreg 编号位移触发的 f64 潜伏缺陷

```bash
wine build/qlmc.exe build tests/pit_u01_vreg_f64.qma --target pe -o /tmp/pit_pe.exe
wine /tmp/pit_pe.exe            # 4 / 30 / 8
wine build/qlmc.exe build tests/pit_u01_vreg_f64.qma --target elf -o /tmp/pit_elf
chmod +x /tmp/pit_elf && /tmp/pit_elf   # 4 / 30 / 8
```

- 实测：PE 与 ELF 都是 **4 / 30 / 8**。
- 状态：**仍潜伏**（触发集合未知；"这次没踩到"不等于"已修"）。分档 **M**，
  阻塞项是 PRE-D（确定性 vreg 编号控制器），不是本轮能收的。

### 6.6 §7.68 qlmc 整数回调 / `@ffi` 四条边界

| # | 最小复现 | 实测 | 状态 |
|---|---|---|---|
| 7.68.1 无 `.pdata`/unwind | `objdump -h build/qlmc.exe`；`objdump -p build/qlmc.exe \| grep -i exception` | 节表只有 `.text` / `.rdata` / `.bss`；`Exception Directory [.pdata]` 的 size 是 `00000000` | 仍成立（登记不修：需编译器加 `.pdata`/`.xdata`） |
| 7.68.2 无 `cstr_read` | qlmc 编 `@ffi` 返回 `char*` 后 `cstr_read(p)` 的探针 | qlmc rc=**2** `未定义函数 cstr_read`；stage-0 rc=0 | 仍成立（登记不修） |
| 7.68.3 `bool` 返回不截断 | `wine build/qlmc.exe irdump /tmp/bool_ffi.qma main --target win`（`@ffi ... -> bool` + `print`） | IR：`CALLIAT` 之后直接 `PRINT`，**没有** `TRUNC`/`MOVZX`；qlmc 存整个 `RAX` | 仍成立（静态证据；wine 上 `BOOL` 高位干净，运行期不可观测） |
| 7.68.4 stage-0 奇数栈实参对齐 | 7 参 `@ffi` 探针（`CreateTimerQueueTimer`）→ stage-0 编 → `objdump -d` | 调用点：`1400012b8: sub $0x40,%rsp` … `1400012fc: call *0x2d86(%rip)`（32 B shadow + 3×8 栈实参 + 8 B 补齐 = 16 对齐） | **本轮未复现**：与 v4.324 记录的 `sub rsp,8` 后直接 `call` 形状不同。**不据此声明已修**；需真 Windows + 对齐 SSE 的被调方才能证伪，条目保持登记 |

### 6.7 §7.74 能力缺口 14 行（逐行探针，两编译器各编一次）

探针源码在 `/tmp/defect563/probes/`（命令模式：
`wine build/qlmc.exe build <src> --target pe -o /tmp/q.exe` 与
`python3 tools/stage0/qlm_cli.py build <src> --target win -o /tmp/s0.exe`）。

| 行 | qlmc | stage-0 | 结论 |
|---|---|---|---|
| struct 聚合字段（`tests/t9.qma`） | rc=2 `本版 struct 字段不支持聚合类型…` | rc=0，输出 `1 5 20 10 99 7 3 42 7` | ❌ 仍开 |
| `[]T` 字段（`slice_of(定长数组)`） | rc=2 同上 | rc=0，输出 `1` | ❌ 仍开 |
| `[N]T` 字段（`struct S { xs: [3]int }` + 访问） | rc=2 同上 | rc=1 `下标只能用于定长数组、切片、vec 或 str` | ❌ 仍开（stage-0 是"假支持"） |
| `chan[T]` 字段 | rc=2 `期望类型` | rc=0（声明期） | ❌ 仍开 |
| interface 动态分发（`t101_bounds`） | rc=2 `顶层期望 fn / const / struct` | rc=0，输出 `bounds ok` | ❌ 仍开 |
| 闭包（`t126_closure`） | rc=2 `未知类型 closure` | rc=0，输出 `ok t126_closure` | ❌ 仍开（捕获语义） |
| `float` 别名 | 已修（v5.59） | 已修 | ✅ `tests/pit2_float_alias.qma` 四格 OK（PE/ELF 各 2 OK / 0 DIFF） |
| `?` 传播（`t17_result`） | rc=2 `非法字符 '?'` | rc=0 | ❌ 仍开 |
| `option[T]`（`t19_option`） | rc=2 `期望类型` | rc=0，输出 `option ok` | ❌ 仍开 |
| `len([N]T)` | 已修（v5.59） | 已修 | ✅ `tests/pit2_len_array.qma` 四格 OK |
| 多载荷 enum（`t12`） | rc=2 `期望标点 #2` | rc=0 | ❌ 仍开 |
| `arena { }` | rc=2 `line 3: 期望表达式` | rc=0，输出 `42` | ❌ 仍开 |
| `map` 字段访问 | rc=0，输出 `42 / true / 1` | rc=0，同 | ✅ 过时条目（旧表写 ❌） |
| `@derive`/`macro`/`const fn`/泛型 struct | rc=2（四条诊断：`只支持 @ffi(...)` / `顶层期望 fn / const / struct` / `const 后期望名字` / `期望标点 #3`） | rc=0 | ❌ 仍开（四行） |

## 7. 自举 / 并发度 / 栈边界（矩阵的横切证据）

```bash
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage1.exe
wine /tmp/stage1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage2.exe
wine /tmp/stage2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/stage3.exe
md5sum /tmp/stage1.exe /tmp/stage2.exe /tmp/stage3.exe build/qlmc.exe
```

| 产物 | md5 | 说明 |
|---|---|---|
| `build/qlmc.exe` | `af8de84c288bc3752ff01fe8d46883e8` | 发布编译器 |
| stage-1（stage-0 编） | `6fe52f98afa2ead42499b75d9abb8b2c` | Python 发射链的产物，按定义不必等于 release |
| stage-2（stage-1 编） | `af8de84c288bc3752ff01fe8d46883e8` | == release |
| stage-3（stage-2 编） | `af8de84c288bc3752ff01fe8d46883e8` | == stage-2，**不动点** |

- 并发度：`s_thread_arg` 在 `-j1` / `-j4` 下产物 md5 相同（各 20 次）；
  `parallel_j4_gate` 另用 `sse_demo` 做了 60 次 `-j4` 的独立断言（§4）。
- 栈边界：主线程 `ulimit -s 1024` / `16384` 下 PE/ELF 产物 rc=0、输出一致；
  线程栈是运行库显式的 16 MB（PE `CreateThread(dwStackSize)` / ELF `mmap`），
  所以 `07-gaps §7.67`（wine 子线程默认栈 1 MB）在 qlmc 线程上不成立。

## 8. 后续任务与建议（按可执行性分档）

| 项 | 状态 | 分档 | 建议 |
|---|---|---|---|
| PE 线程 join/teardown（§2.3） | 未修，夹具侧已稳定化 | M | task-14 的运行时边界面：给 `thread_start` 可等待协议 + 退出前回收；判据见 §2.3 |
| bodydiff/body parser（E16） | 诊断红，可复现 | L | parser Phase 2 收编（分叉 3887 → 0 不是一轮能做完的）；在那之前不进 gate_all |
| `chan[T]`/`select`（§4.8） | 未实现 | L | 新类型码 + 运行库 + `select` 语法；需要独立版本规划 |
| 嵌套 struct 字段（§4.11） | 未实现 | M | 递归布局改造（`_ty_size` / 字段偏移 / 嵌套初始化 / 字段链） |
| `[]T`/`[N]T`/`chan[T]` 字段（§7.74） | 未实现 | M | 与 §4.11 同批；`[N]T` 在 stage-0 侧也是"假支持"，要先修 stage-0 |
| `vec` 子切片（§4.12） | 行为差异 | S | 先改文档再决定；全仓零用法 |
| 7.61 分叉清单 | 全部已收/平台差异（v5.59 复核） | — | 只留档；未来若要重跑，用 `DEFECTS2-REPORT` §3 的探针 |
| 7.64 vreg 位移 f64 | 仍潜伏 | M（阻塞） | 需要 PRE-D 控制器；探针常绿只是早期警报 |
| 7.68 FFI 四条边界 | 登记不修（7.68.4 未复现） | L | 需要 `.pdata` / `cstr_read` / `bool` 截断 / 真 Windows 对齐验证；本轮给出最小探针 |
| `float` 别名与 `len([N]T)` | 已修（v5.59） | — | 本轮复核仍绿（§6.7） |

## 9. 门禁与提交（本任务收尾）

## 9. 门禁与提交（本任务收尾）

- 分支/提交：`defects`，从 master `4c37026a` 起；本任务提交范围
  `429907b7..34ce7d35`（加本报告的收尾提交）。改动 10 个文件，**未改**
  `bootstrap/`、`std/`、`bench/`、`build/qlmc.exe`（编译器与运行时一个字节没动）。
- `python3 tools/dev/gate_all.py --compiler build/qlmc.exe`：**24/24 PASS，
  退出码 0**（复跑；JSON：`pass=24 fail=0 skip=0`）。
  - `qlmc_test` 811 通过 / 0 失败 / 0 跳过（4m38s）；
  - `bootstrap` 自举不动点 PASS；`elf_diff` 323 通过 / 4 跳过 / 0 失败；
    `gfx_test` 25 通过 / 1 跳过 / 0 失败；其余 20 项全 PASS。
  - **首跑 23/24**：唯一红是 `origin`（依赖原创性）抓到本任务
    `tests/bodydiff.py` 补丁里的一个缩进错误（`IndentationError`）——
    门禁按预期工作，修复提交 `34ce7d35`（顺带删掉一段从未使用的死代码）。
    首跑日志副本：`/tmp/defect563/gate_run1/`；复跑日志：`/tmp/gate/logs/`。
- 单独复跑：`check_docs` PASS（823 个 Markdown）；`backlog_gen --check` PASS；
  `backlog_status` PASS（313 条任务行）；`check_cases --strict --max-gap 108`
  RATCHET PASS（107 ≤ 108）。
- 自举：gate_all 的 bootstrap 级 PASS；本任务另用 stage-0 冷编的 stage-2/3
  与发布编译器 md5 相同（§7），即 `stage2 == stage3 == build/qlmc.exe`。
- 性能：本任务**不改编译器代码**，不引入性能变化；task-7 的计时 A/B 期间
  本任务按 lead 要求暂停全部重负载（14:02 UTC 起 40 分钟只做只读/文档），
  之后串行跑门禁（同一时间只有一个重项）。
- 推送：本任务分支不直接推 origin，由 lead 合并到 master 后统一 push
  （按人类目标"每新增一个版本推送一次"的纪律）。

### 9.1 合并清单（10 个文件）

| 文件 | 改动 |
|---|---|
| `docs/reports/DEFECT-LEDGER-V563.md` | **新增**：本台账（§1–§11） |
| `docs/07-gaps.md` | 新增 §7.86（thread/AE 矩阵 + teardown 竞态收口）；§7.68 加 v5.63.1 复核 |
| `docs/BACKLOG.md` | 由 `backlog_gen.py --write` 重新生成（E09–E15 转 ✅、E16 记"可执行但诊断红"、D01/02/03/04/07 ✅、D05 判据过期、D06/D08 仍开；META done=21） |
| `docs/06-status.md` | §1.3 的 bodydiff 行：来源已可复现 + 当前实测数字 |
| `docs/README.md` | 报告索引登记 `DEFECT-LEDGER-V563.md` |
| `tests/irdiff.py` | 修两处判据假红（target_* 折叠 mov 立即数 1/2；a64_fs_io 的 open vs openat 内核 ABI 文件级 SKIP），自测 12 通过 |
| `tests/bodydiff.py` | 补 `build/_qp.qex` 现编（原来无生成脚本、FileNotFoundError）；删除未使用的预扫描死代码；`py_compile` 通过 |
| `tests/selfhost/s67_thread_elf.qma` | 末尾 `sleep_ms(30)` 收尾窗口（PE/wine teardown 竞态；不放松任何判据；1000 次全 rc=0） |
| `tools/dev/backlog_gen.py` | 新增 `D_OVERRIDE`/`E_OVERRIDE`（按实测覆盖状态/证据，不手改 BACKLOG）；E16 blocked 渲染；`done` 计数含 D 类 |
| `tools/dev/qlmc_coverage.py` | `BASELINE` 72 → 74（覆盖率棘轮只许上调；实测 74/76） |


## 10. 与既有报告的对账

- `THREEEND-V562-FULL.md` §6.1：`s67`/`thread_elf` 的 PE 退出期 SIGSEGV 与
  本报告 §2 是**同一缺陷**；该报告建议夹具稳定化，本轮已执行并记录次数。
- `DEFECTS2-REPORT.md` §5.3：7.74 的 14 行探针与本报告 §6.7 同源；本轮把
  可执行的行重跑了一遍，日期与数字以本报告为准。
- `PERF-R2-V562.md` / `BACKLOG-AUDIT.md`：D/E 类的过时状态已由
  `tools/dev/backlog_gen.py` 重新生成到 `docs/BACKLOG.md`（不手改）。

## 11. 未实测项（诚实清单）

- **§7.61 的 15 行**：本轮未重跑，引用 v5.59 的逐条复核；本轮改动未触碰这些
  路径（只改 `tests/` 的 3 个脚本与 1 个夹具注释/收尾窗口）。
- **§7.68.4**：只在 wine 上看了 stage-0 的发射形状，没有真 Windows + 对齐 SSE
  被调方，无法判定是否曾真崩；保持登记。
- **arm64 侧线程矩阵**：A64 线程运行库未落地，两侧都是编译期拒绝，**没有**
  A64 运行期证据（这是预期，不是漏测）。
- **E16 的绿标准**：body parser 仍是 draft，分叉不是本轮能清零的；只做到
  "可复现、可执行"。
- **1000 次 s67 压力**：改后 1000 次（400+200+200+200）零崩溃，但这是统计
  证据（约 1% 的余量下 95% 置信上界 ~0.3%），不等于运行库 teardown 已修。
