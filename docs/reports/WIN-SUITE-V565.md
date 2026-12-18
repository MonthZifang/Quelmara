# WIN-SUITE-V565 —— win 套件挂死根治 + v5.65.0 发布树 win 端执行级补证

> **目标锚**：goal-ce423fa6「在三端进行完整的测试」「系统修复历史遗留缺陷与坑」
> 「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/自举不动点与
> 性能门禁」。
>
> **为什么有这份报告**：v5.65.0 发布门禁（`docs/reports/V565-RELEASE-GATE.md`
> §6.1/§8）里，win 套件是**唯一的 SKIP**：`tests/run_win_tests.py` 跑 75.8 min
> 无任何用例进展、被 lead kill（`WIN_SUITE_EXIT=143`），按 SKIP 处理、不记 PASS。
> 报告当时给出的收口建议是「分段 + 每段独立超时 + unbuffered 管道」。本任务
> 把这三条落到 runner 里，并在 **v5.65.0 发布树 + 发布编译器**上把整套 win 端
> 执行级用例真跑完、给逐段计数。
>
> **性质**：只改 `tests/run_win_tests.py`（超时/进程回收/进度输出/已知噪声），
> **不改任何判据**（PASS/FAIL/SKIP 语义、断言内容、`--no-wine` 旧口径全部保持）；
> 不改编译器、`std/`、`VERSION`、`RELEASE`。独立 worktree
> `/root/Quelmara/wt-winsuite`（分支 `winsuite`，从 master `c73d6d73` 起）。
>
> **诚实边界**（`docs/11-agent-rules.md` R4）：所有计数来自一次完整实跑的原始日志
> （路径 + sha256 见 §5），FAIL 与 SKIP 分开计数、SKIP 不计入 PASS；「没跑」写
> 「没跑」。wine ≠ 真 Windows（§8 边界）。

## 0. 结论摘要

| 项 | 结果 | 证据 |
|---|---|---|
| 挂死根因 | **已定位**：① `[9b]` 的 `qlmc_test.py` 调用**无 timeout**；② `subprocess.run(timeout=)` 超时后只 kill 直接子进程，第二次 `communicate()` 等管道 EOF，wine 孙进程持有管道时**永久阻塞**；③ stdout 重定向到文件时块缓冲 → 挂死现场 0 进展日志 | §1/§2 |
| runner 加固 | `_sp_run()` 统一包装：独立进程组 + 超时 SIGKILL 整组 + 二次限时收尾 + 管道放弃读取；补齐缺失超时；行缓冲进度；噪声表补 `err:systray:` | §3 |
| 加固自检 | 改前：同一场景 8 s 硬上限内**挂死**（exit 124）；改后：同组持有者 2.00 s 返回、setsid 逃逸持有者 7.01 s 返回，均 rc=124 不阻塞 | §4 |
| **v5.65.0 发布树完整实跑** | **336 通过 / 1 失败 / 18 跳过**（355 条判定，78.8 min） | `/tmp/winsuite/win_suite.log` |
| 失败归因 | 见 §6（逐条：产品失败 vs 环境假红） | §6 |
| 未覆盖 | 真 Windows 原生执行、WSL 交叉验证、IOCP reactor、网络服务端 E2E 等按设计 SKIP | §8 |

## 1. 现象与取证（v5.65.0 发布门禁现场）

`/tmp/relgate/win_suite.log`（sha256 见 §5.4）在 2026-12-18 02:33:42Z 开跑，
03:49:28Z 被 SIGTERM；整份日志只有 455 B，**没有任何 `[PASS]/[FAIL]/[SKIP]` 行**：

```text
Fri Dec 18 02:33:42 AM UTC 2026
compiler_before=61fc589b6daa2d7fdc1d8ac6d1f8a67a  build/qlmc.exe
loadavg_start=2.37 3.02 3.12 4/553 3432250
[qlm] 警告：main: rc 句柄 b 在函数结束时仍存活（泄漏；需要 rc_drop 或 return）
Terminated                 python3 tests/run_win_tests.py
WIN_SUITE_EXIT=143
compiler_after=b3dd50494bd0e44a13547be63cc37328  build/qlmc.exe
```

两个可读信号：① `[qlm] 警告` 是 qlmc 编译子进程的 stderr（继承到文件），说明
套件确实在跑，**但 Python 自己的 stdout 没落盘** —— 重定向到文件时块缓冲；
② `compiler_after` 已变成 12 MB 级 stage-1，说明 `[9b]` 的 `qlmc_test.py`
至少启动过（它会用 stage-0 重建 stage-1 并覆盖 `build/qlmc.exe`，套件自身设计）。

对照历史（同一套件、同口径 Linux+wine）：

| 出处 | 树 / 编译器 | 结果 | 耗时 |
|---|---|---|---|
| `THREE-END-MERGE-VERIFY.md` §5 | `aef4bcb6` | 337 通过 / 0 失败 / 17 跳过 | 约 61 min |
| `THREEEND-V562-FULL.md` §3 | `f2ffc3f2` | 334 通过 / 2 失败 / 17 跳过（2 条均 headless 假红） | 约 68 min |
| `V565-RELEASE-GATE.md` §6.1 | `36342ff7` / 61fc589b | **未完成**（75.8 min 无进展，kill） | — |

⇒ 套件本身健康；问题是 runner 在异常/慢路径上**不可诊断、不可收敛**。

## 2. 根因（代码级）

### 2.1 `[9b]` 的 `qlmc_test.py` 调用没有 timeout

`tests/run_win_tests.py::test_qlmc`（改前 L1316）：

```python
r = subprocess.run([sys.executable, os.path.join(ROOT, "tests/qlmc_test.py")],
                   capture_output=True, text=True, cwd=ROOT)   # ← 无 timeout
```

这是套件里最长的子步骤（stage-0 自建 stage-1 + 约 880 条差分断言）：低争用下
实测 **7.5 min**（§6.1 独立重跑），并发争用下 >45 min 仍未跑完（本次就是）。
它内部任何一次 wine 调用卡住，外层就**无界等待** —— 这是 75.8 min
挂死的首要嫌疑点。**它自己也几乎没有超时防护**：`tests/qlmc_test.py` 全文
100 处 `subprocess.run` 中 **89 处没有 `timeout=`**（2026-12-18 用括号配对统计，
首批行号 1689/1790/1808/1811/1819/1822/1845/1848/1864/1867/1910/1913…）。
因此本任务在套件侧给了 2700 s 上限把整条子步骤兜住；`qlmc_test.py` 自身的
逐调用超时列为后续收口项（§8.6，未在本任务改：写域外，且全量重跑代价高）。

### 2.2 `subprocess.run(timeout=)` 的超时路径自己会卡在管道 EOF

标准库 `subprocess.run(..., timeout=N)` 超时后 `process.kill()` 只杀**直接子进程**，
随后 `communicate()` 再读 stdout/stderr 直到 **EOF**。wine 的 PE 进程可能派生
/残留进程（wineserver 之外的子进程、`wineboot`、应用自己 CreateThread 之外的
辅助进程）继承管道写端；直接子进程死了 EOF 也不到 ⇒ `communicate()` 永久阻塞。
这正是仓库里反复出现的「wine 管道 EOF 挂死坑」（task-19 / V565-RELEASE-GATE §6.1
记的是同一类），而 `run()` 与全部脚本调用都走这条路径。

**最小复现**（`/tmp/winsuite/selftest_oldhang.py`）：直接子进程派生一个
`setsid sleep 23.456` 孙进程（继承 stdout/stderr 管道）后立即退出，再调用
`subprocess.run(capture_output=True)`：

```text
timeout 8 python3 selftest_oldhang.py
# OLD_EXIT=124  ← 8 s 硬上限内没有返回，即"超时机制自己挂死"
```

### 2.3 进度不可见：stdout 块缓冲

Python 的 stdout 重定向到文件/管道时默认块缓冲（8 KiB）。挂死现场 241 B 里没有
任何用例行，无法判断卡在哪一段 —— 这也是为什么这次先做「行缓冲 + 每行 flush」
再跑，宁可慢也不能再盲。

## 3. 修法（`tests/run_win_tests.py`，只动 runner，不动判据）

1. **`_sp_run()` 统一包装**（改后 L105 起），文件内 38 处 `subprocess.run(` 全部改走
   它（`= subprocess.run(` / `return subprocess.run(` 机械替换，文档字符串不动）：
   - `start_new_session=True`：每个子进程独立进程组；
   - 超时 → `os.killpg(pgid, SIGKILL)` 杀**整组**（含同组孙进程）；
   - `communicate(timeout=5)` 二次限时收尾；仍无 EOF → 关闭管道、不再读取，
     合成 `returncode=124` / `stderr="timeout"`（`result.timed_out=True`）；
   - 非超时路径返回 `CompletedProcess`，行为与标准库一致（含 `text=True`）。
2. **补齐缺失超时**：`qlmc_test.py` → 2700 s；`bootstrap_test.py --strict` →
   1800 s（v5.62 报告已记 600 s 在共享机上是假红来源）；WSL 探针 120/300 s；
   `gzip_interop.py` 300 s。超时统一收敛为 FAIL（方向安全），不假绿。
3. **进度可见**：`ok/bad/skip` 逐行 `flush=True`；`cli()` 里
   `sys.stdout.reconfigure(line_buffering=True)`；汇总前多打一行
   `耗时 X s（N 条判定）`，最后一行仍是 `PASS=… FAIL=… SKIP=…`（格式不变）。
4. **噪声归一化补一条**：`_WINE_NOISE_KEYS += (b"err:systray:",)` —— v5.62 报告
   §3 建议① 的 headless wine 假红根因（无 `DISPLAY` 时 wine 打
   `NNNN:err:systray:…`，PID 前缀两侧不同）。只增不减，正常输出判据不变。
5. **运行环境**：用独立 `WINEPREFIX=/tmp/winsuite/wineprefix`（避免与同机其他
   agent 的 wine 争用 default prefix），`DISPLAY=:77`（Xvfb 已起）、
   `WINEDEBUG=-all`、`XDG_RUNTIME_DIR=/tmp/winsuite/xdg`。
6. **硬上限**：外壳 `timeout 5400`（90 min），即使 runner 再退化也不会重演
   「无界 75.8 min」。

## 4. 加固自检（改前挂死 vs 改后收敛）

`/tmp/winsuite/selftest_fixed.log`（导入 worktree 的 `tests/run_win_tests.py`）：

```text
[1] normal rc=3 out=b'hi\n' err=b'err\n' timed_out=False      ← 与标准库一致
[2] text rc=0 out='hi\n'
[3] same-group holder: rc=124 timed_out=True elapsed=2.00s     ← killpg 立即收尾
[4] setsid-escaped holder: rc=124 timed_out=True elapsed=7.01s err=b'timeout'
[5] text timeout: rc=124 timed_out=True err='timeout' elapsed=6.01s
SELFTEST: PASS
```

- 场景 [3]：孙进程持有管道但在同一进程组 → 2.00 s（超时 2 s + 立刻 killpg）；
- 场景 [4]：孙进程 `setsid` 逃逸进程组 → 7.01 s（2 s 超时 + 5 s 收尾宽限后
  放弃管道读取），**有界**；
- 同一场景在改前 `subprocess.run` 上 8 s 硬上限内不返回（§2.2）。

`--no-wine` 旧口径未被破坏（模块导入 + 环境变量验证）：
`can_exec()` 返回 False、`run()` 返回 None；`--help` 正常；未知参数仍 rc=2。

## 5. v5.65.0 发布树完整实跑

### 5.1 冻结对象与环境

| 项 | 值 |
|---|---|
| 仓库根 | `/root/Quelmara/wt-winsuite`（worktree，分支 `winsuite`） |
| HEAD | `c73d6d73`（master = v5.65.0 发布后补丁提交） |
| 编译器 | `build/qlmc.exe` md5 `61fc589b6daa2d7fdc1d8ac6d1f8a67a`、1,950,208 B（v5.65.0 发布编译器） |
| 宿主 | Linux x86-64，24 逻辑核（Xeon D-1581） |
| 工具链 | wine-10.0；qemu-aarch64 10.2.1；gcc 15.2.0；GNU objdump 2.46；Python 3.14.4 |
| 图形 | Xvfb `:77`（320x200x24） |
| wine 环境 | `WINEPREFIX=/tmp/winsuite/wineprefix`（独立前缀，首次 `wineboot --init`）、`WINEDEBUG=-all`、`XDG_RUNTIME_DIR=/tmp/winsuite/xdg`、`WINEDLLOVERRIDES=mscoree,mshtml=` |
| 命令 | `timeout 5400 python3 -u tests/run_win_tests.py` |
| 原始日志 | `/tmp/winsuite/win_suite.log` |
| 开始/结束 | `2026-12-18 04:01:47Z` / `05:20:46Z` |
| 耗时 | 4729.7 s ≈ **78.8 min**（`耗时 4729.7s（355 条判定）`） |
| 编译器变化 | 起 `61fc589b`（1,950,208 B）→ 止 `efb0019ff62ea1f9c3719d96c7a6f7cc`（**PE32+ x86-64**、13,208,064 B、4 节；`file` 识别为 `PE32+ executable for MS Windows 6.00`。`[9b]` 的 `qlmc_test.py` 用 stage-0 `--target win` 重建 stage-1 并覆盖，套件自身设计；**不是** ELF） |

### 5.2 结果（总数）

```text
336 通过 / 1 失败 / 18 跳过（355 条判定；套件退出码 1）
唯一 FAIL：[9b] qlmc 差分 2700 s 上限触发（§6.1，非产品失败信号）
```

### 5.3 逐段计数

| 段 | 通过 | 失败 | 跳过 |
|---|---:|---:|---:|
| `[1]` PE/COFF 结构（自研写出器，无 CRT） | 10 | 0 | 0 |
| `[2]` 基础语义 | 8 | 0 | 0 |
| `[3]` 语言 v0.2：struct / enum / match / break / continue | 5 | 0 | 0 |
| `[3b]` 定长数组 `[N]T`（v0.6） | 4 | 0 | 0 |
| `[3c]` 字符串：len / 字节下标 / 十进制解析（v0.12） | 15 | 0 | 0 |
| `[3d]` 命令行参数 args()/arg()（v1.0） | 4 | 0 | 0 |
| `[3d2]` std/cli flag 解析（v1.29） | 2 | 0 | 0 |
| `[3e]` 读文件 / 子串 / 单字节串（v1.0） | 7 | 0 | 0 |
| `[3f]` 逻辑运算与 let 值语义（v1.0 回归） | 1 | 0 | 0 |
| `[3g]` 位运算 / 子切片 / 字典序（v1.1） | 2 | 0 | 0 |
| `[3h]` vec / 遍历 / 数组参数（v1.2） | 4 | 0 | 0 |
| `[3i]` 函数名作值 + callr 间接调用（v1.4 地基） | 1 | 0 | 0 |
| `[3k]` 标准库 P0 四件套：sha256 / str / url / json（v1.6） | 6 | 0 | 0 |
| `[3j]` 语言特性 v1.8（宽度 / @simd / rc[T] / 所有权） | 169 | 0 | 0 |
| `[3i2]` FFI：@ffi 调用系统库（v1.87） | 8 | 0 | 1 |
| `[3i3]` 持久化：std/fs + std/kv（v1.102） | 3 | 0 | 0 |
| `[3i4]` 日志：std/log 时间戳/通道 + std/logfile 轮转（v2.03） | 5 | 0 | 0 |
| `[3j]` 高并发网络：IOCP reactor + 回调（v1.4） | 0 | 0 | 1 |
| `[3k]` TCP 批量收发与两端超时（v3.06–v3.10） | 39 | 0 | 8 |
| `[4]` 多核：CreateThread + 共享内存归约 | 24 | 0 | 0 |
| `[5]` 单核降级（Quelmara.toml multicore=false） | 4 | 0 | 0 |
| `[5b]` arena 帧级回收（1MB 堆上限 / 4MB 分配量） | 3 | 0 | 0 |
| `[5c]` 接口装箱引用计数（1MB 堆上限 / 19MB 装箱量） | 2 | 0 | 0 |
| `[6]` 失败路径（assert） | 8 | 0 | 0 |
| `[7]` Windows PE × Linux ELF 交叉验证（需 WSL） | 0 | 0 | 1 |
| `[8]` 调试链路（--dbg-info / DWARF / qlm_dbg） | 0 | 0 | 1 |
| `[9]` AArch64 接口 vtable（ELF + 模拟器执行级） | 1 | 0 | 0 |
| `[9b]` stage-1 编译器（qlmc，子集 S2）差分 | 0 | 1 | 1 |
| `[10]` 语言服务器（索引对拍 / 补全 / 跳转 / 重命名 / 协议） | 1 | 0 | 0 |
| `[11]` HTTP 端到端（路由 / 中间件 / chunked / gzip / 双栈） | 0 | 0 | 5 |
| **合计** | **336** | **1** | **18** |

说明：`[9]` 的 7 条 vtable 断言在嵌套脚本里自报通过，套件层记 1 条；
`[9b]` 的 1 条 SKIP 是 `case_parallel_j4_gate` 因超时短路后没有 stage-2 而跳过
（§6.1，已单独补跑通过）。

### 5.4 原始日志指纹

```text
sha256  8717751c698b59359d804f7582bacdda975747f3644ceef015381b63dc93ffb1  /tmp/winsuite/win_suite.log
size    21,587 B
首行    === WIN SUITE RUN (fixed runner) === / Fri Dec 18 04:01:47 AM UTC 2026
末行    loadavg_end: 3.38 3.34 3.22 3/612 3777589（WIN_SUITE_EXIT=1）
```

其他原始日志（sha256）：

| 文件 | 用途 | sha256 |
|---|---|---|
| `/tmp/winsuite/bootstrap_strict.log` | `[9b]` 补跑：bootstrap 五级链 | `21cae311a32126d2788f738fcdda690a2652f9adb62aafc464e2b21b40fd8018` |
| `/tmp/winsuite/parsediff.log` | `[9b]` 补跑：stage-1 parser 对拍 | `18bd1efce7e4242eb9c65b55adb84ecc27177711efa893c20e80db84a3b54056` |
| `/tmp/winsuite/qlmc_standalone.log` | 独立重跑 qlmc_test | `47d1859ef9c180c303143409ff324a223309cb6e5f52fe8da3aa2d9c9634e44b` |
| `/tmp/winsuite/parallel_j4.log` | `[9b]` 补跑：stage-2 -j4 确定性 | `3118968b7b9f10b41214b72e55c825ec07ee0d95c6d21096a3f1215593f3ffb4` |
| `/tmp/winsuite/selftest_fixed.log` | 加固自检 | `aabfe79fdef58e8633d6a30c7e05adbc9b815e043bde552042363c0b3f6bb60b` |
| `/tmp/winsuite/qlmc_confirm.log` | 确认重跑（按 lead 指令停止，**无汇总**，不作 PASS 证据） | `d43557da7b9923f6e9adee4096ec4a35802671014317cd57f21af57d4fc4bf4b` |

## 6. 失败归因

本次完整实跑只有 1 条 FAIL：

```text
[FAIL] qlmc 差分：超时（2700 s 上限，已杀进程组；见 _sp_run 管道 EOF 守卫）
```

**判定：并发争用下守卫按设计触发，不是产品失败信号。**

**发生了什么**：`test_qlmc()` 以 `capture_output=True` 调用 `tests/qlmc_test.py`
（stage-0 自建 stage-1 + 约 880 条差分断言）。本次该子步骤跑满 45 min 仍未完
（到 `t150_flag_loop` 附近，CASES 约 189/351），2700 s 守卫生效：`_sp_run` 杀
进程组、返回 rc=124；`test_qlmc` 记 FAIL 后 `return`，后面的 bootstrap 与
parsediff 两条断言因此没跑到，`[9b]` 的 1 条 SKIP 即 `case_parallel_j4_gate`
（stage-2 不存在）。**这正是加固的价值**：旧 runner 在这里是无 timeout 的永久
挂死（v5.65.0 发布门禁 75.8 min 的现场），新 runner 有界收敛后继续把 `[10]`（语言
服务器 44 条嵌套断言通过）与 `[11]` 跑完。

**不是产品失败的证据**：

1. **独立重跑（同 worktree `c73d6d73`、同发布编译器 61fc589b）**：
   `python3 -u tests/qlmc_test.py`（无上限）**879 通过 / 1 失败**，全程 7.5 min
   （05:24:15→05:31:43，`/tmp/winsuite/qlmc_standalone.log`）—— 说明 qlmc_test
   本身在低争用下只要 ~7.5 min，套件里的 45 min 是并发（helper-22 的 v5.65.1
   集成门禁也在跑自己的 qlmc_test + wine）把它拖慢约 6 倍。唯一失败
   `addrfold 构建失败：qlmc: 打不开 Quelmara.toml（文件存在但读取失败）` 是瞬时
   I/O：立刻用同一编译器手工重跑 `addrfold` **3 次全部 rc=0**（16,896 B），
   `git status` 干净；失败点 `_apply_toml_serial` 是 `file_exists` 成功而
   `file_size` open 失败（`bootstrap_test.py --strict` 同时在跑的时段）。
2. **确认重跑（未完成，如实登记）**：`python3 -u tests/qlmc_test.py --qlmc
   build/qlmc.exe`（跳过自建，直接跑 CASES）跑到 **98 条断言、0 失败**时，按 lead
   的调度指令**主动停止**：该重跑与 lead 的 v5.65.1 发布 gate 的 `qlmc_test`
   并发抢 wine，gate 已被拖到 49 min；lead 要求停止一切 wine 重活、只收报告
   （日志 `/tmp/winsuite/qlmc_confirm.log`，sha256 `d43557da…`，**没有汇总行，
   不作为 PASS 证据**）。
3. **被短路的三条断言单独补齐**（同树、同环境）：
   - `bootstrap_test.py --strict`：**PASS**（`/tmp/winsuite/bootstrap_strict.log`），
     stage-2 与 stage-1 逐字节等价、不动点成立；**stage-2 md5 = 61fc589b =
     v5.65.0 发布编译器**（发布编译器就是该树的固定点产物）；手工耗时 11m40s
     （与 qlmc_test 并发的冷构建）。
   - `parsediff.py`：**PASS**，20.6 s（`/tmp/winsuite/parsediff.log`）。
   - `parallel_j4_gate.py --runs 60`：**60/60 通过**，8.7 s（`/tmp/winsuite/parallel_j4.log`）。
4. **发布门禁交叉证据**：`V565-RELEASE-GATE.md` §1.1 记录同一代码树的 `qlmc_test`
   全量 845 通过 / 0 失败（`abd9e56c` re-gate）；从 `36342ff7` 到 `c73d6d73` 的
   代码差异只有发布收尾与 §5.1 所列三项修复（OOM 发射顺序、mem_copy 夹具重写、
   基线重锚），均在 `V565-RELEASE-GATE.md` 单独验证过。

**结论**：本次 1 条 FAIL 归因于「45 min 上限 × 并发约 6 倍减速」的守卫触发 +
独立重跑里的 1 次瞬态 I/O 假红；两者均非产品语义缺陷。并发来源是双向的：本套件
的 `[9b]` 与同机 v5.65.1 发布 gate 的 `qlmc_test` 互相抢 wine（lead 通报对方被拖到
49 min）。按 lead 调度指令，本任务**不再起任何 wine 重活**：确认重跑在 98 条断言
后停止（§6.1 第 2 点），也未再做第二次全量套件跑 —— 如实登记为未做；空载复跑
命令见 §9，预计 `[9b]` 三条断言全绿。

## 7. 与历史计数对账

| 出处 | 树 / 编译器 | 通过 | 失败 | 跳过 | 耗时 | 说明 |
|---|---|---:|---:|---:|---|---|
| v5.60 `THREE-END-MERGE-VERIFY.md` §5 | `aef4bcb6` / `0a3e920a` | 337 | 0 | 17 | 约 61 min | 含两条重步骤真跑 |
| v5.62 `THREEEND-V562-FULL.md` §3 | `f2ffc3f2` / `def79528` | 334 | 2 | 17 | 约 68 min | 2 条 FAIL 均为 headless 假红（systray 噪声 + bootstrap 600 s 超时） |
| **v5.65.0 本报告** | `c73d6d73` / `61fc589b` | **336** | **1** | **18** | 78.8 min | 1 条 FAIL=qlmc 2700 s 守卫（§6.1）；runner 加固后首次可诊断地跑完 |

- 本次 18 条 SKIP 的构成：**17 条平台/环境专属**（网络服务端 E2E、UDP、args、
  跨模块 const、IOCP reactor、WSL 交叉验证、调试链路、gzip 互操作、HTTP 5 项 ——
  均为套件 `if not IS_WIN: skip(...)` 的既有口径）+ **1 条** `[9b]` 的
  stage-2 依赖（qlmc 守卫短路所致，已单独补跑通过，§6）。
- v5.62 的两条已知假红本次**都没有再出现**：`err:systray:` 已进噪声表（§3.4）；
  bootstrap 超时放宽到 1800 s，且本次 bootstrap 由 §6 单独补跑通过。
- 总判定数 355 条 vs v5.62 的 353 条（334+2+17）：+2 来自 v5.63–v5.65 合入后
  新增的常备回归断言（如 unroll/LICM A/B、binrec A/B 等，逐段见 §5.3）。
- 历史耗时 61–68 min 与本次 78.8 min 的差异来自 `[9b]` qlmc_test 在并发下被
  拖到 45 min 上限（§6）；其余段落合计约 33 min，与历史同量级。

## 8. 未覆盖与边界（如实说明）

1. **wine ≠ 真 Windows**：win 端全部执行语义是 wine 10.0 上的 PE 产物实测，
   不是物理 Windows 主机；Windows 专属通路（IOCP reactor、部分服务端 E2E、
   `GetCommandLineA`、跨模块 const、DWARF/调试器）按设计 SKIP，见逐段表。
2. **WSL 交叉验证**：本机无 WSL，`[7]` 按设计 SKIP（不是产品失败）。
3. **`[9b]` 的 `qlmc_test.py` 会覆盖 `build/qlmc.exe`**：套件自身设计，
   `[1]–[8]` 的全部 PE 产物用的是发布编译器（覆盖发生在其后）；`[9b]` 之后
   的 `[10]/[11]` 用的是 stage-1。md5 前后对比见 §5.1。
4. **网络服务端 E2E** 等仅在真 Windows 上跑的用例按设计 SKIP（`can_exec()` 之外的
   平台语义差异），不是本次引入。
5. 本任务只保证 runner 不再挂死且判据不变；**不修复**任何被暴露的产品缺陷
   （若 §6 判为产品失败，按仓库规矩转 task，不在本任务里改编译器）。
6. **后续收口建议（未做，如实登记）**：`tests/qlmc_test.py` 内 100 处
   `subprocess.run` 有 89 处无 `timeout=`，单独跑（不经本 runner 的 2700 s 上限）
   仍有挂死风险；建议下一轮把 `_sp_run` 同款包装抽到共享 `tests/` 工具模块并
   在 `qlmc_test.py` / `elf_diff.py` / `gfx_test.py` 里复用。

## 9. 复跑命令

```bash
cd /root/Quelmara/wt-winsuite
export WINEPREFIX=/tmp/winsuite/wineprefix WINEDEBUG=-all \
       XDG_RUNTIME_DIR=/tmp/winsuite/xdg DISPLAY=:77 \
       WINEDLLOVERRIDES=mscoree,mshtml=
python3 -u tests/run_win_tests.py          # 建议外壳加 timeout 5400
# 结构/构建检查（旧口径）：
python3 tests/run_win_tests.py --no-wine
# 加固自检（改前/改后对照）：
timeout 8 python3 /tmp/winsuite/selftest_oldhang.py   # 期望 exit 124（挂死）
timeout 90 python3 /tmp/winsuite/selftest_fixed.py    # 期望 SELFTEST: PASS
```
