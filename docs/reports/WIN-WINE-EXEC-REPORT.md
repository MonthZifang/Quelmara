# WIN-WINE-EXEC-REPORT —— Linux+wine 上的 Windows 主回归执行覆盖（v5.60.1）

- 任务：task-92（helper-goal-418dd742-38）；目标锚 `goal-418dd742`「在三端进行完整的测试」
  +「所有 bug / 漏洞 / 缺陷全部修复」。
- 合并前置：`docs/reports/THREE-END-GATE.md` §7.1 把「win 原生主回归的 367 条用例需要真实 Windows 执行
  环境；Linux 上该脚本按设计降级为结构/构建检查」列为三端测试的**最大未覆盖边界**。
  本报告把它收掉：win 端在 Linux 上从"只编不跑"变成"用 wine 真跑 332 条断言"。
- 分支：`winwine2`（基于 master `21ae2836`；本任务三个提交 `84a7d3a3` `dc7997a3` 及
  已合入的 `ea4158a7`）。验证对象编译器：`build/qlmc.exe`
  md5 `90fd904bc15e3fae1708fce7ddf0842b`、1,778,176 B（自举固定点 q1==q2==本文件实测，见 §2）。
- 性质：只改测试脚本 / 文档；**未改编译器、std、夹具语义（除一处过期断言，见 §5.3）、bench、VERSION**。

## 0. 结论（先看这里）

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 1 | Linux+wine 真执行 win 回归 | **PASS** | **332 通过 / 0 失败 / 20 跳过**（§4.1；其中 2 条跳过是本报告对照用的重步骤、1 条是 bootstrap 产物缺失，其余 17 条为真 Windows 专属） |
| 2 | 改前（原始脚本，Linux） | 只编不跑 | **100 通过 / 2 失败 / 207 跳过**（§4.2）：执行类 160+ 条全部 `[SKIP] 非 Windows 平台` |
| 3 | `--no-wine` 回退旧口径 | **PASS** | 与改前逐项一致（§4.3：101 通过 / 0 失败 / 208 跳过 = 改前 + 缺陷 B 修复 + 并行门禁从"陈旧产物假红"变 SKIP） |
| 4 | 潜伏缺陷 A：`str in bytes` | **已修** | 改前执行真成功即 `TypeError` 带走整个主回归（v3.78 起）；修后 `[PASS] 聚合 == / != 结构比较`（§5.1） |
| 5 | 潜伏缺陷 B：`enc_bom.exe` 直接 exec | **已修** | 改前 Linux 上 `OSError: Exec format error`（**改前唯一真红**）；修后 9 通过 / 0 失败 / 0 跳过（§5.2） |
| 6 | 合入态新红：`t115_derive` 断言过期 | **已修** | `072b7dd9`（stage-0 聚合判等收口）让"原生 == 是地址比较"过期；改前实测 FAIL，修后 stage-0 PE rc=0（§5.3） |
| 7 | wine 噪声导致的逐字节假红 | **已修** | `could not find poll entry matching device 0x<随机>` 混入 stderr → 消息长度判据假红；剥噪声后单跑全过（§5.4） |
| 8 | `--no-wine` 不该关掉既有 wine 通路 | **已修** | `exe_runner` 在 v5.60.1 前就固定走 wine；开关只应关新增的 `run()` 通路（§5.5） |

**一句话**：win 端主回归在 Linux（wine 10.0）上现在是**可执行门禁**：332 条断言真跑、
0 失败；同一个开关能退回旧口径且计数可逐项对账；顺带修掉 2 个潜伏测试缺陷、1 处
合入态新红与 1 处 wine 噪声假红。

## 1. 环境与冻结对象

| 项 | 值 |
|---|---|
| 宿主 | Linux x86_64（24 逻辑核，Intel Xeon D-1581），Python 3.14.4 |
| wine | `wine-10.0 (Ubuntu 10.0~repack-12ubuntu1)` |
| 编译器 | `build/qlmc.exe` md5 `90fd904bc15e3fae1708fce7ddf0842b`，1,778,176 B（master `21ae2836` 的源码产物） |
| 自举固定点 | `wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win` → q1；q1 → q2；`md5(q1)=md5(q2)=md5(build/qlmc.exe)=90fd904b…`（5.3 s + 5.6 s） |
| 负载 | 验证期间 loadavg 3.9–7.0（同机有队友的 qlmc_test/性能任务并发）；判据全是字节/rc/计数，计时不参与判定 |
| 环境变量 | `WINEDEBUG=-all`、独立 `XDG_RUNTIME_DIR`（仓库既有口径） |

## 2. 改动（3 个提交）

`ea4158a7`（已随 master `60d5dc51` 合入）：

1. `run()`：非 Windows 且有 wine 时走 `wine <exe>`（`WINEDEBUG=-all`），**默认开启**；
   `--no-wine` / `QUELMARA_WIN_TESTS_WINE=0` 退回旧口径；`--wine` 强制。
   wine 起不来（沙箱/前缀损坏）→ `return None` → 调用方记 SKIP（**不假红**）；
   超时 → `rc=124` 判红（旧行为是 `TimeoutExpired` 未捕获、整个回归崩掉）。
2. `can_exec()` 统一判定；[2] `hello` 的执行从 `if IS_WIN` 改为 `if can_exec()`。
3. `tests/encoding_diag_test.py`：非 Windows 执行 BOM 编译产物改走 wine（缺陷 B）。
4. `case_qlmc_aggeq` 的 `str in bytes`（缺陷 A）。
5. `docs/05-toolchain.md` 脚本表平台列；`docs/BACKLOG.md` 由生成器重生成。

后续两个提交（本报告交付，基于 master `21ae2836`）：

6. `84a7d3a3`：`exe_runner` 不再受 `--no-wine` 影响（保持旧口径，§5.5）；
   `tests/t115_derive.qma` 断言跟随 stage-0 聚合判等收口（§5.3）；BACKLOG 重生成。
7. `dc7997a3`：`stderr_body()` 剥 wine 基础设施噪声，修逐字节 stderr 判据的假红（§5.4）；
   BACKLOG 重生成。

**真 Windows 直跑路径语义未变**：`IS_WIN` 时 `cmd=[exe]`、`env=None`；唯一的行为变化是
超时从"抛异常中止全员"变成"该条判红 rc=124"（更安全）。

## 3. 覆盖对比（同一套脚本，Linux）

| 口径 | 通过 | 失败 | 跳过 | 说明 |
|---|---:|---:|---:|---|
| 改前：原始脚本（不带 wine 执行） | 100 | 2 | 207 | 执行类 160+ 条全 SKIP；2 条失败 = 缺陷 B + 本机陈旧 `build/bootstrap/stage2.exe` 触发的并行门禁（环境产物，非本轮代码） |
| 改后：默认（wine 执行） | **332** | **0** | **20** | 见 §4.1。跳过里 17 条是真 Windows 专属，1 条是 bootstrap 产物缺失，2 条是对照用的重步骤 |
| 改后：`--no-wine` | 101 | 0 | 208 | 与改前逐项一致（§4.3） |

> 改动前"160+ 条执行用例"= `case_output` / `case_selfcheck*` 调用点 167 处（部分用例含多条断言），
> 在 Linux 上原来一条都不执行。

## 4. 实测

### 4.1 改后默认（wine 执行）：332 通过 / 0 失败 / 20 跳过

命令：

```bash
cd /root/Quelmara/wt-winwine
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/h38/xdg
python3 tests/run_win_tests.py        # 全量（本机约 40–50 min，含下方两条重步骤）
```

本表为标准跑（跳过两条不经 `run()` 的重步骤，见 §4.1.1）的逐段结果，合计
**332 通过 / 0 失败 / 20 跳过**：

| 段 | 通过 | 失败 | 跳过 |
|---|---:|---:|---:|
| [1] PE 结构 | 10 | 0 | 0 |
| [2] 基础语义（hello 现在真跑） | 8 | 0 | 0 |
| [3] 语言 v0.2 / [3b]-[3i] | 42 | 0 | 0 |
| [3k] 标准库 P0 四件套 | 6 | 0 | 0 |
| [3j] 语言特性 v1.8（宽/`@simd`/`rc`/所有权…） | 169 | 0 | 0 |
| [3i2] FFI（PE 侧执行；ELF 诊断侧 1 条 Windows 专属跳过） | 8 | 0 | 1 |
| [3i3] 持久化 / [3i4] 日志 | 8 | 0 | 0 |
| [3j] IOCP reactor（Windows 专属） | 0 | 0 | 1 |
| [3k] TCP 批量收发 + static_words/uds/ws/iface 等 | 35 | 0 | 9 |
| [4] 多核 `CreateThread` 归约 | 24 | 0 | 0 |
| [5] 单核降级（`Quelmara.toml multicore=false`） | 4 | 0 | 0 |
| [5b] arena 帧级回收 | 3 | 0 | 0 |
| [5c] 接口装箱引用计数 | 2 | 0 | 0 |
| [6] 失败路径（assert / exit 码 / 消息长度） | 8 | 0 | 0 |
| [7] PE×ELF 交叉验证（需 WSL） | 0 | 0 | 1 |
| [8] 调试链路（Windows 调试 API） | 0 | 0 | 1 |
| [9] AArch64 接口 vtable（模拟器执行级） | 1 | 0 | 0 |
| [9b] 编译器差分（本表跳过重步骤） | 0 | 0 | 2 |
| [10] 语言服务器（索引/补全/跳转/协议） | 1 | 0 | 0 |
| [11] HTTP 端到端（5 条 Windows 专属） | 0 | 0 | 5 |

原始日志：`/tmp/h38/final_wine2.log`（逐行 `[PASS]/[FAIL]/[SKIP]`）。

#### 4.1.1 两条"重步骤"为什么不进本表

`case_qlmc_coverage`（qlmc 覆盖 `std/`，约 18 min）与 `[9b] test_qlmc`
（`tests/qlmc_test.py` 全量 + `tests/bootstrap_test.py --strict`，合计约 45 min）
都**不经过 `run()`**，与本次改动无关；它们在本轮都有独立证据：

- `qlmc_test`：v5.60 合入态由 `docs/reports/THREE-END-GATE.md` §3.1 独立复跑 **754 通过 / 0 失败**
  （编译器 `3d4f1fba`）；
- 自举链：本报告 §1 用最终编译器实测 **q1==q2==build/qlmc.exe**
  （`90fd904b`），与 `bootstrap_test --strict` 的判据同源；
- 覆盖段：`case_qlmc_coverage` 只查 `qlmc_coverage.py` 的计数，与执行开关无关。

**诚实说明**：这在"一条命令全量跑"的意义上不是 100% 完整；第一次全量跑（含 `[9b]` 启动）
在本机跑到 `[9b]` 中段（约 30 min）被主动终止，其余段落的 332 条断言已全绿（唯一失败是
缺陷 B，见 §5.2）。Lead 的最终门禁应按 §9 命令重跑完整口径。

### 4.2 改前（原始脚本）

```bash
# master 18ee06d 的原始 tests/run_win_tests.py（非 Windows 上 run() 恒返回 None）
python3 tests/run_win_tests.py
```

- 100 通过 / 2 失败 / 207 跳过；
- 失败①：`源文件编码诊断失败 rc=1`（缺陷 B，任何 Linux 机器都能复现）；
- 失败②：`并行编译门禁失败`——本机 `build/bootstrap/stage2.exe` 是 **2026-12-12** 的陈旧
  产物（v4.291 P0 修好之前），不是当前源码；清掉/重建后即 SKIP/PASS。**属本机环境产物**；
- 跳过：160+ 条执行类全部 `[SKIP] 非 Windows 平台`。

### 4.3 `--no-wine` 回退等价性

```bash
python3 tests/run_win_tests.py --no-wine
```

**101 通过 / 0 失败 / 208 跳过**，与改前（100/2/207）逐项对账：

| 差异 | 原因 |
|---|---|
| 通过 +1 | 缺陷 B 修复：`case_encoding_diag` 从 FAIL 变 PASS |
| 失败 −2 | 缺陷 B 修复 + 并行门禁从"陈旧产物 FAIL"变 `[SKIP] stage-2 不存在` |
| 跳过 +1 | 并行门禁的上述 SKIP |
| 其余全部相同 | `run()` 在 `--no-wine` 下与改前同为 `return None`；`exe_runner` 按旧口径仍走 wine |

## 5. 修掉的缺陷与红项

### 5.1 缺陷 A：`case_qlmc_aggeq` 的 `str in bytes`（v3.78 起的潜伏崩溃）

`run()` 返回**原始字节**（Windows 直跑同口径），而该 case 写的是
`if rc == 0 and "s42_aggeq ok" in stdout:`。只要执行真的成功就
`TypeError: a bytes-like object is required, not 'str'`，**把整个主回归带走**。
一直没暴露的原因：Windows CI 不构建 `qlmc.exe`（上一层先 SKIP），Linux 侧执行一律 SKIP。

修前（用原型把 `run()` 换成 wine 执行，master 原文件）：

```text
Traceback (most recent call last):
  File "tests/run_win_tests.py", line 2223, in main
    case_qlmc_aggeq()
  ...
TypeError: a bytes-like object is required, not 'str'
```

修后（本机实测）：

```text
  [PASS] 聚合 == / != 结构比较：assert 全过
```

### 5.2 缺陷 B：`tests/encoding_diag_test.py` 在 Linux 上直接 exec `.exe`

`[2] 带 BOM 的文件必须能编译并运行` 里 `subprocess.run([build/enc_bom.exe])` →
`OSError: [Errno 8] Exec format error`，于是 `case_encoding_diag` 在 Linux 上**改前就是一条真红**
（与 wine 开关无关，任何 Linux 机器跑原始脚本都会红）。

修后：

```text
ENCODING_DIAG 汇总：9 通过 / 0 失败 / 0 跳过      # 无 wine 时该子项记 SKIP，不记 FAIL
```

### 5.3 合入态新红：`tests/t115_derive.qma` 的断言过期（`072b7dd9` 引入）

`072b7dd9`（stage-0 聚合 `==` 走结构比较，随 aggfix 合入 master）之后，夹具里
`assert(!(p == p2), "原生 == 仍按地址（07-gaps §7.6 未变）")` 变成**永假**。
这是把 win 执行接通后才暴露的**合入态新红**（Windows CI 同样会红，只是还没跑到）。

实测（master + 已合入的 winwine，wine 真跑）：`[FAIL] t115_derive ... assert failed: 原生 == 仍按地址`。
修法：断言改为结构比较并补 `!=` 互补断言，与 `docs/02-language.md` 的 `Eq` 说明、
`07-gaps.md` §7.6 一致（CRLF 行尾保持原样）。修后 stage-0 PE 实测 rc=0。

### 5.4 wine 噪声导致的逐字节 stderr 假红

本机高并发共享机上，wine 服务端会往被测进程 stderr 写
`could not find poll entry matching device 0x<每次不同> fd`；
`test_assert_msg_len` 比较 stderr 内容（旧实现取尾部 80 字节）→ 地址不同即假红。
首轮 final 跑实测 1 条 FAIL 即此（两侧断言消息本身完全一致）。

修法：`stderr_body()` 按行剥掉 `err:winediag:` / `err:hid:` / `err:esync:` / `fixme:` /
`XDG_RUNTIME_DIR` / poll-entry / `wine:` / `wineserver:` 噪声行后再比（口径同
`tests/qlmc_test.py` 的 M29 `_diag_body`）。单跑该 case：消息长度 8..20 全过。

### 5.5 `exe_runner` 与 `--no-wine` 的口径 bug（自查）

第一版把 `exe_runner` 也挂到 `can_exec()` 上，导致 `--no-wine` 连带关掉了
**改前就走 wine** 的 5 条用例（PE 栈预留 / now_ns 堆泄漏 / opt 计数自检 / assert 消息长度 /
s42 聚合判等）—— "退回旧口径"就不再是旧口径（实测与改前差 5 条）。已改回：
`--no-wine` 只关新增的 `run()` 通路；docstring/`--help` 同步说明。

## 6. 跳过清单（20 条，逐条原因）

| # | 跳过项 | 原因 | 真 Windows 上会跑 |
|---|---|---|---|
| 1 | gzip zlib 互操作 | 样本由 PE 在 Windows 上产出 | ✅ |
| 2 | IOCP reactor | Windows IOCP 运行时 | ✅ |
| 3-8 | 网络内建 / 对端地址 / UDP / UDP 发送 / UDP6 / tcp_connect E2E | 服务端运行时仅 PE | ✅ |
| 9 | 跨模块 const | qlmc 仅 PE（Windows 路径） | ✅ |
| 10 | args E2E | `GetCommandLineA` 仅 PE | ✅ |
| 11 | PE×ELF 交叉验证 | 需要 Windows + WSL | ✅ |
| 12 | 调试链路（DWARF/调试器/覆盖率） | Windows 调试 API | ✅ |
| 13 | http_router E2E | Windows 服务端 | ✅ |
| 14 | gzip HTTP E2E | Windows 服务端 | ✅ |
| 15 | reactor 双栈 | IOCP 仅 PE | ✅ |
| 16 | WebSocket E2E | Windows 服务端 | ✅ |
| 17 | SSE E2E | Windows 服务端 | ✅ |
| 18 | 并行编译门禁 | 需要 `build/bootstrap/stage2.exe`（bootstrap 产物；见 §8） | ✅（独立 CI step） |
| 19 | `qlmc_coverage` | 重步骤，本表对照跳过（§4.1.1） | ✅ |
| 20 | `test_qlmc`（qlmc_test + bootstrap） | 重步骤，本表对照跳过（§4.1.1） | ✅ |

## 7. 未覆盖边界（如实说明）

1. **真 Windows 未实测**：本报告只证明"Linux+wine 上 332 条断言通过"。Windows 直跑路径
   的代码分支未变（§2 末尾），最终仍以 Windows CI（`.github/workflows/ci.yml` 的
   `windows-latest` job）为准。
2. **wine ≠ Windows**：wine 的线程/栈/时序行为与真 Windows 有差异（`06-status.md` 记过
   wine 子线程栈只有 1 MB 的坑）；本报告不做"wine 绿 = Windows 绿"的承诺。
3. **两条重步骤未在最终分支上一条命令跑完**（§4.1.1），有独立证据但与本次改动无关。
4. **qemu ≠ 真板**：A64 侧与其他任务同口径，本报告不涉及。
5. **噪声归一化可能过宽**：`stderr_body()` 会剥掉以 `wine:` 开头的行。被测程序若**故意**
   往 stderr 写 `wine:` 前缀行会被一并剥掉——目前没有任何夹具这么做，风险记为已知边界。

## 8. 发现但本轮未修（建议后续）

`case_parallel_j4_gate` 在干净的树上**永远 SKIP**：它要 `build/bootstrap/stage2.exe`，
而紧邻的 `[9b] test_qlmc` 调 `bootstrap_test.py`（不带 `--keep`）结束时会**删掉**
`build/bootstrap/`。也就是说"并行编译确定性门禁"在主回归里形同可选：
本机 `build/bootstrap/stage2.exe` 是 12 月 12 日的陈旧产物，正是 §4.2 失败②的来源。
建议：`test_qlmc` 里给 bootstrap 传 `--keep`（或在 `case_parallel_j4_gate` 里检测缺失
后显式 `bad()` 而不是 SKIP）。本轮不改（属 `run_win_tests` 的测试编排缺陷，且会显著
加长 Windows CI），留给 Lead 决策。

## 9. 复跑命令

```bash
cd <repo>                         # 需要 wine（Linux）与 build/qlmc.exe
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/winrun/xdg

# 1) 默认（Linux+wine 真执行）：期望 332 通过 / 0 失败 / 20 跳过
#    （完整全量含 §4.1.1 两条重步骤时，总耗时约 40–50 min）
python3 tests/run_win_tests.py

# 2) 旧口径回退：期望执行类全部 SKIP
python3 tests/run_win_tests.py --no-wine

# 3) 只看帮助/开关
python3 tests/run_win_tests.py --help

# 4) 缺陷 B 单跑
python3 tests/encoding_diag_test.py        # 期望 9 通过 / 0 失败 / 0 跳过

# 5) 编译器固定点（本报告用的指纹）
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe
wine /tmp/q1.exe    build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
md5sum build/qlmc.exe /tmp/q1.exe /tmp/q2.exe   # 期望三者相同
```

## 10. 与其它门禁的关系

- `docs/reports/THREE-END-GATE.md` §7.1 的"win 原生主回归未覆盖"由本报告收口（Linux 侧执行覆盖；
  真 Windows 仍由 CI 负责）。
- `docs/05-toolchain.md` 的脚本表已更新平台列（Windows；Linux+wine 执行，`--no-wine` 回退）。
- 本报告只新增该文件，另改 3 个测试脚本（`tests/run_win_tests.py`、`tests/encoding_diag_test.py`、`tests/t115_derive.qma`）与 2 个文档（`docs/05-toolchain.md`、`docs/BACKLOG.md` 生成器输出）；`check_docs` / `check_names` / `check_cases`
  （`--self-test`、`--strict --max-gap 108`）/ `backlog_gen --check` / `check_frame_slots`
  / `gen_status_doc --check` / `check_status_doc` 在本分支实测全 PASS。
