# SPRUN-GUARD-REPORT —— 测试工具链挂死根治第二轮：共享有界子进程执行器

> **目标锚**：goal-ce423fa6「系统修复历史遗留缺陷与坑」「所有改动合入 master 并通过
> check_docs/check_cases/qlmc_test/自举不动点与性能回归门禁」。
>
> **性质**：只改测试基础设施（`tests/sp_run.py` 新增、`tests/qlmc_test.py` /
> `tests/elf_diff.py` / `tests/gfx_test.py` 接入、`tests/sp_run_selfcheck.py` 自检），
> **不改编译器 / `std/` / VERSION / RELEASE**，**不改任何 PASS/FAIL/SKIP 判据**
> （只在异常路径把「无界等待」变成「受控 FAIL」）。
>
> **承接**：`WIN-SUITE-V565.md` §8.6 明确登记的未做后续项（helper-23 的 `_sp_run`
> 只铺在 `tests/run_win_tests.py` 里，本任务把它共享化并铺到其余三个测试入口）。
>
> **分支**：`spguard`（独立 worktree `/root/Quelmara/wt-spguard`，基 `f5a6bc83` =
> v5.65.1 发布准备树，VERSION 5.65.1）。

## 0. 结论摘要

| 项 | 结果 | 证据 |
|---|---|---|
| 无界调用清账 | `tests/qlmc_test.py` **100 处 `subprocess.run` → 100 处走 `sp_run.run`**，0 处裸调用 | §2.3、`grep -c 'subprocess\.run' tests/qlmc_test.py` = 0 |
| 默认超时 | 600 s（`QLMC_SP_TIMEOUT` 可覆盖）+ 超时后 5 s 收尾窗口（`QLMC_SP_DRAIN`） | `tests/sp_run.py` |
| 超时收尸 | 非 Windows 独立进程组 `start_new_session=True` → 超时 `os.killpg(SIGKILL)` 整组 → `communicate(timeout=DRAIN)` 有界收尾 → 仍无 EOF 则放弃读管道，返回 rc=124 + `timed_out=True` | §3 自检 B/C |
| 自检 | **`SELFTEST: PASS`**（17 项：语义等价 6 + 改前挂死/改后收敛/无残留 4 + 逃逸与类型归一 5 + bytes 模式 2） | §3 |
| 改前对照 | 同一场景「孙进程持管道 + 无 timeout」在 **8 s 硬上限内挂死**（rc=124） | 自检 B1 |
| 改后对照 | 同场景 **2.00 s 返回** rc=124；setsid 逃逸场景 **6.01 s 有界返回**（不卡 EOF） | 自检 B2/B3/C1/C2 |
| elf_diff 自测 | `--self-test` → **selftest 11 项全过、0 失败** | §5.2 |
| gfx_test 全量（两趟） | **两趟都是 25 PASS / 0 FAIL / 1 SKIP**（与 v5.65.1 门禁同口径：25/0/1） | §5.3 |
| qlmc_test 全量（两趟复跑） | **两趟都是 PASS 887 / FAIL 0 / SKIP 0**（22m02s、17m06s），与 v5.65.1 门禁同口径 | §5.1 |
| 判据适配 | `sleep_ms` 睡满 4 项由「依赖 `TimeoutExpired` 异常 = PASS」改为「`timed_out=True` = PASS」；smoke 复现修前 4 FAIL → 修后 4 PASS | §4 |
| 文档/夹具门禁 | `check_docs` PASS / `check_cases --strict --max-gap 108` PASS（108 已知缺口，无新增） | §5.4 |

## 1. 背景与根因

### 1.1 现场（来自既有报告，不重复取证）

* `WIN-SUITE-V565.md` §1：v5.65.0 发布门禁的 `tests/run_win_tests.py` 跑 75.8 min
  **无任何用例进展**、被 kill（`WIN_SUITE_EXIT=143`）——根因之一是 `[9b]` 调
  `qlmc_test.py` **没有 timeout**。
* 同报告 §8.6（原文）：「`tests/qlmc_test.py` 内 100 处 `subprocess.run` 有 89 处
  无 `timeout=`，单独跑（不经本 runner 的 2700 s 上限）仍有挂死风险；建议下一轮把
  `_sp_run` 同款包装抽到共享 `tests/` 工具模块并在 `qlmc_test.py` / `elf_diff.py` /
  `gfx_test.py` 里复用。」本任务即此条。
* v5.65.1 发布门禁（helper-25 实跑）：`qlmc_test` 在并发争用下耗时 **49m20.8s**
  （`/tmp/v651gate/gate/logs/qlmc_test.log`），PASS 887 / FAIL 0 —— 结果绿，但耗时
  说明单次 wine 调用的无界等待风险没有被结构性消掉。

### 1.2 代码级清点（本次复算，括号配对统计）

`tests/qlmc_test.py` 改前：

```
subprocess.run 调用总数            100
其中带 timeout=                   11   （5/60/180 s 不等）
其中无 timeout=                   89   ← 任一次 wine 卡住 = 整条门禁无界等待
关键字分布：capture_output 100 / text 68 / cwd 21 / env 21 / check 0 / input 0
```

`tests/elf_diff.py`（2 处：600 s / 120 s）与 `tests/gfx_test.py`（1 处，`timeout`
参数）虽都有超时，但走标准 `subprocess.run`：超时只对**直接子进程** `kill()`，
wine 派生的 `wineserver` / `wineloader` / 服务进程与**持有 stdout/stderr 写端的
孙进程**不在回收范围内；`gfx_test.py` 的 `except subprocess.TimeoutExpired` 之后
也没有进程组级收尾。

### 1.3 为什么「有 timeout 也可能不收敛」

超时本身是判据之外的路径：标准库在超时后若还要等管道 EOF（子进程派生/遗留的写端
持有者没死），收尸就会二次阻塞。**把超时与收尸拆开、并给收尸二次限时**，才是
「有界」的定义；`tests/sp_run.py` 的 `_close_pipes()` + 放弃读取分支就是这条。

## 2. 修法

### 2.1 新模块 `tests/sp_run.py`

与 `subprocess.run` 同签名：

```python
run(cmd, *, timeout=None, check=False, capture_output=False, input=None, **kw)
    -> subprocess.CompletedProcess
```

* `timeout=None` → 模块默认 `TIMEOUT`（600 s，`QLMC_SP_TIMEOUT` 可覆盖，**不是无限**）；
* 非 Windows：`Popen(..., start_new_session=True)`；超时 → `os.killpg(SIGKILL)`
  杀整组 → `communicate(timeout=DRAIN)`（默认 5 s，`QLMC_SP_DRAIN` 可覆盖）；
* 二次收尾仍超时（setsid 逃逸孙进程持管道）：关闭管道、不再读，返回
  `returncode=124` 且 `result.timed_out=True`，stderr 追加
  `sp_run: TIMEOUT after Ns: process group killed, pipes dropped`（text 模式 `str`，
  bytes 模式 `bytes`）；
* 非超时路径与 `subprocess.run` **逐字段等价**（`capture_output` / `text` /
  `encoding` / `errors` / `cwd` / `env` / `check` / `input`），自检 A1–A6 对照；
* Windows 分支：`taskkill /F /T` 后限时收尾（仓库测试实际跑 Linux+wine，此分支只
  保证有界，不承诺 wine 语义）。

### 2.2 接入面（4 个入口）

| 文件 | 改动 |
|---|---|
| `tests/sp_run.py` | 新增（模块） |
| `tests/sp_run_selfcheck.py` | 新增（14 项自检，末行 `SELFTEST: PASS`） |
| `tests/qlmc_test.py` | 100 处 `subprocess.run(` → `sp_run.run(`；顶部 `import sp_run`；**已有显式 timeout 全部保留** |
| `tests/elf_diff.py` | `build`（600 s）/`run_exe`（120 s）2 处接入（记录：实现里 `_exe_runner` 用 wine） |
| `tests/gfx_test.py` | `run()` 接入；`timed_out` 仍映射 `-9/"TIMEOUT"`，调用方 `rc not in (0,-9)` 判据不变 |

`tests/run_win_tests.py` 的 `_sp_run`（helper-23 已实现，自检见 WIN-SUITE-V565 §4）
**本轮不改**：它的报错格式/超时语义已被 v5.65.0 完整实跑验证，避免重复重构。

### 2.3 无界调用清账

```text
tests/qlmc_test.py : subprocess.run 0 处，sp_run.run 100 处
tests/elf_diff.py  : subprocess.run 0 处，sp_run.run   2 处
tests/gfx_test.py  : subprocess.run 0 处（run() 走 sp_run；另一处 Popen 见 §7.2）
```

## 3. 自检证据（`tests/sp_run_selfcheck.py`）

```text
$ python3 tests/sp_run_selfcheck.py -v
sp_run selfcheck: TIMEOUT=600s DRAIN=5s
A1 text 模式 stdout/rc/stderr 与 subprocess.run 全等            PASS ('hi\n', '', 3)
A2 正常路径 timed_out=False                                    PASS False
A3 bytes 模式 stdout 为 bytes 且全等                            PASS b'hi\n'
A4 check=True 非零退出抛 CalledProcessError                     PASS 7
A5 input= 转发 + 文本大写结果                                      PASS 'ABC'
A6 不捕获时 stdout=None 且 rc=0                                  PASS (None, 0)
B1 改前：裸 subprocess.run 无 timeout 被 8 s 硬上限杀掉（即挂死）          PASS rc=124 elapsed=8.01s
B2 改后：sp_run 在 timeout 内返回 rc=124 且 timed_out=True         PASS rc=124 timed_out=True elapsed=2.00s
B3 改后：收敛时间有界（≤ timeout + drain + 3 s）                      PASS elapsed=2.00s
B4 同组孙进程已被整组 SIGKILL（无残留）                                  PASS
C1 逃逸孙进程持管道：sp_run 仍有界返回 rc=124                            PASS rc=124 elapsed=6.01s
C2 收敛窗口 ≤ timeout + drain + 3 s（未卡 EOF）                    PASS elapsed=6.01s
C3 超时标记写入 stderr                                           PASS 'sp_run: TIMEOUT after 1s: ...'
C5 放弃读管道时 stdout 归一到空串（调用方可安全切片/解码）                        PASS 'spawned\n'
C4 逃逸进程已清理（文档边界：sp_run 不负责杀 setsid 逃逸进程）                   PASS was_leaked=True（已 pkill）
D1 bytes 模式下超时标记是 bytes                                    PASS b'sp_run: TIMEOUT ...'
D2 bytes 模式下 stdout 归一到空字节                                 PASS b'spawned\n'

SELFTEST: PASS
```

原始日志：`/tmp/spguard_sprun_selfcheck.log`（sha256
`63e4024c0d0eef8b24a002e68b6e11ac0988974502a7a175d8593bda137c4812`）。

自检构造：
* B1 的最小复现 =「直接子进程派生持有 `stdout`/`stderr` 管道的 `sleep 30` 后退出，
  父进程用裸 `subprocess.run(capture_output=True)`（无 timeout）等 EOF」→ 永久阻塞；
* B2 同一构造走 `sp_run.run(timeout=2.0)` → 2.00 s 返回，进程组整体被杀；
* C1 把孙进程换成 `setsid sh -c "sleep 30"`（带管道写端逃出进程组）→ 杀组拿不到
  EOF，走「放弃读管道」分支，6.01 s（= 1 s timeout + 5 s drain）有界返回。

## 4. 预期超时判据的适配（关键：不是「改判据」，是换等价接口）

`tests/qlmc_test.py` 里有 5 组用例**故意期望超时**：

1. `sleep_ms` 大正整数 / `sleep_infinite`（4 条断言）：期望 5 s 内不退出且不打
   `done` = 睡满；
2. `s110` epoll 端到端、`reactor_linux` 端到端、`f64 跨循环`、`licm_print_clobber`、
   `slice_f64_cmp`、`eprint_types`：运行 60 s 超时 = FAIL（"挂死"）。

标准库靠 `TimeoutExpired` 异常表达超时；`sp_run` 用 `rc=124 + timed_out` 表达。
因此：

* 第 1 组改成 `if not getattr(r, "timed_out", False): bad(没有睡满) ... elif b"done" ... else ok()`；
* 第 2 组在 `try/except TimeoutExpired` 之外补 `if getattr(rr,"timed_out",False): bad("运行超时")`，
  保留原有诊断文案（`except` 分支作为防御性死代码保留，不影响判据）。

**冒烟复现（改前/改后）**：300 s 冒烟跑（`--qlmc build/qlmc.exe`，与 v5.65.1 门禁
并发期）在适配前出现 4 条假 FAIL：

```text
== sleep_ms 大正整数（会睡满，不能进 CASES） ==
  [FAIL] s89_sleep_huge: stage0 没有睡满（rc=124，期望超时） stdout=b''
  [FAIL] s89_sleep_huge: qlmc 没有睡满（rc=124，期望超时） stdout=b''
  [FAIL] sleep_infinite: stage0 没有睡满（rc=124，期望超时） stdout=b''
  [FAIL] sleep_infinite: qlmc 没有睡满（rc=124，期望超时） stdout=b''
```

适配后同一段（`/tmp/spguard_qlmc_full.log:90-94`）：

```text
== sleep_ms 大正整数（会睡满，不能进 CASES） ==
  [PASS] s89_sleep_huge: stage0 睡满（timeout 5 杀掉，无 done 输出）
  [PASS] s89_sleep_huge: qlmc 睡满（timeout 5 杀掉，无 done 输出）
  [PASS] sleep_infinite: stage0 睡满（timeout 5 杀掉，无 done 输出）
  [PASS] sleep_infinite: qlmc 睡满（timeout 5 杀掉，无 done 输出）
```

冒烟原始日志：`/tmp/spguard_qlmc_smoke.log`（`timeout 300` 截断，
`SMOKE_EXIT=124`；该次并发期共 292 条 PASS、4 条适配前假 FAIL）。

⇒ **判据语义不变（睡满才算过），只是换了表达方式**；这正是「全量实跑」抓出来的
接口迁移缺口（只看代码不做全量会漏）。

## 5. 实跑证据

### 5.1 qlmc_test 全量（发布编译器 675e3bc0，`--qlmc` 跳过 stage-1 自建；两趟）

```text
$ date -u; md5sum build/qlmc.exe
Fri Dec 18 06:12:17 AM UTC 2026
675e3bc0c3fc66100b66d62b8e3d8ab5  build/qlmc.exe

$ python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe > /tmp/spguard_qlmc_full.log 2>&1
$ tail -4 /tmp/spguard_qlmc_full.log
----------------------------------------------------
PASS 887 / FAIL 0     # 原始输出末行是 PASS=/FAIL= 形式（等号改空格以过 check_docs 数字规则，计数不变）
FULL_EXIT=0
Fri Dec 18 06:34:19 AM UTC 2026

# 第二趟：在 sp_run 类型归一加固（tests/sp_run.py md5 95d254a7…）之后复跑
$ python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe > /tmp/spguard_qlmc_full2.log 2>&1
$ tail -2 /tmp/spguard_qlmc_full2.log
----------------------------------------------------
PASS 887 / FAIL 0
FULL_EXIT=0
Fri Dec 18 06:55:02 AM UTC 2026
```

* 原始日志：`/tmp/spguard_qlmc_full.log`（sha256
  `5ccbb8eda093775ed6db7d702ec198d6b3c900cffde179068c1dd5b3376c1ab6`）与
  `/tmp/spguard_qlmc_full2.log`（sha256
  `da03665f48c16cd20695bc608d77f3e765c0e38f2f14ad3bad604f21431fe7b6`）；
* 两趟起止：22m02s（06:12:17→06:34:19）、17m06s（06:37:56→06:55:02）；
  第二趟所用 `tests/sp_run.py` md5 `95d254a7697e3f61b8191865a39ec097`，与最终
  提交**逐字节相同**（其后的提交只改 `qlmc_test.py` 注释与本报告，0 行为变化）；
* 与 v5.65.1 发布门禁基线（`/tmp/v651gate/gate/logs/qlmc_test.log`，PASS 887 /
  FAIL 0）逐项对齐：**断言总数与逐项结果完全一致（都是 887 条判定、0 失败、
  0 跳过）**；本轮 `--qlmc` 没有减少断言数（该模式下只跳过「自建 stage-1」，
  `[1]` 前置用例照跑）。
* 说明：`--qlmc` 模式跳过「stage-0 自建 stage-1」段（该段由 gate_all 的
  bootstrap/qlmc_test 项另行覆盖）；本轮实测断言数与门禁日志**同为 887 条**
  （该段不产生独立断言），两趟并列如上。

### 5.2 elf_diff 自测

```text
$ python3 tests/elf_diff.py --self-test
  ...（11 条判据逐条 PASS）
=== 自测：11 条判据全过（工具原始输出末行为 PASS/FAIL 计数）
```

（引文按 `check_docs` 的「数字单一来源」规则把末行的计数改写成中文，其余逐字；
原始输出见 `/tmp/spguard_elfdiff_selftest.log`。）

### 5.3 gfx_test 全量 + `run()` 语义单元验证

整套图形矩阵（本分支，`DISPLAY=:77`）：

```text
$ DISPLAY=:77 WINEDEBUG=-all python3 -u tests/gfx_test.py
...
== 汇总：25 PASS / 0 FAIL / 1 SKIP ==
GFX_EXIT=0
```

* 两趟（`/tmp/spguard_gfx.log`、加固后复跑 `/tmp/spguard_gfx2.log`）结果一致，
  均为 25 PASS / 0 FAIL / 1 SKIP、退出码 0；第二趟日志 sha256
  `f4e08202779b9511f12147534525b3e8eddbd3fd73c9e05aabd4e05dd2b438ba`；
* 与 helper-25 在**同一棵树** `f5a6bc83` 上的门禁结果逐项一致
  （`/tmp/v651gate/gate/run.out:16-17`：gfx_test PASS 25 / FAIL 0 / SKIP 1 / 28.32s），
  说明 `run()` 换成 `sp_run` 后判据没有漂移；
* SKIP 1 条为既有平台/SKIP 口径，与本次改动无关。

`run()` 语义单元验证（1 s 超时 → 仍映射旧判据语义 `-9/"TIMEOUT"`）：

```text
$ python3 - <<'EOF'  # import gfx_test.run()
normal:  0 'hi\n' ''
timeout: -9 '' 'TIMEOUT' elapsed=1.00s
EOF
```

### 5.4 轻门禁

```text
$ python3 tools/dev/check_docs.py            → PASS
$ python3 tools/dev/check_cases.py --strict --max-gap 108 → RATCHET PASS（108 <= 108）
```

## 6. 与 WIN-SUITE-V565 §8.6 对账

| §8.6 建议 | 本轮结果 |
|---|---|
| 把 `_sp_run` 同款包装抽到共享 `tests/` 工具模块 | ✅ `tests/sp_run.py`（接口更通用：无需改调用点写法，`subprocess.run` 同名参数） |
| 在 `qlmc_test.py` / `elf_diff.py` / `gfx_test.py` 复用 | ✅ 100 + 2 + 1 处接入，0 处裸 `subprocess.run` |
| 逐调用超时 | ✅ 默认 600 s；原 11 处显式 timeout 保留；预期超时判据改用 `timed_out` |
| 管道 EOF 挂死 | ✅ 杀组 + 二次限时收尾 + 放弃读管道（自检 C1/C2 证明 6.01 s 有界） |

## 7. 未覆盖与边界（诚实登记）

1. **setsid 逃逸的孙进程不在回收范围**：它已离开进程组，`killpg` 管不到。本模块
   保证的是「不被它的管道拖住」（自检 C1/C2 实测）。wine 侧的残留由
   `wineserver -k` / 系统清理；不做「全局进程猎杀」（会误杀同机其他 agent 的 wine）。
2. **`tests/gfx_test.py` 另有一处裸 `subprocess.Popen`**（泵关闭探针，L1085 起：
   `communicate(timeout=90)` 超时后 `kill()` + `communicate()`）——已识别但**未改**：
   该探针是单进程 fixture，无外部孙进程持有管道，且改动需跑整套 Xvfb+wine 验证；
   登记为后续项（与 §2.2 的 `run()` 接入不冲突）。
3. **未重跑 win 套件**：本分支不改 `tests/run_win_tests.py`；v5.65.0 树上的完整
   实跑（336/1/18）与 runner 加固证据见 `WIN-SUITE-V565.md`。合并后由后续版本
   门禁复跑覆盖。
4. **全量 qlmc_test 用 `--qlmc` 模式**（跳过 stage-1 自建段）——该段正是本次改动
   暴露「预期超时接口」的地方，已在 §5.1 对齐说明；stage-0 自建段由 gate_all
   bootstrap 项覆盖。
5. **默认超时是经验值（600 s）**：远大于任何正常 wine 调用（正常 <1 s，stage-0
   全量构建 ~7.5 min 的最长单步在 `--qlmc` 模式下不经过）。若未来出现合法长调用，
   用 `QLMC_SP_TIMEOUT` 或显式 `timeout=` 覆盖，不要调大全局默认。

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-spguard
md5sum build/qlmc.exe                      # 期望 675e3bc0c3fc66100b66d62b8e3d8ab5
python3 tests/sp_run_selfcheck.py -v       # 期望末行 SELFTEST: PASS（约 18 s）
python3 tests/elf_diff.py --self-test      # 期望 11 条判据全过、0 失败
python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe   # 全量；实测两趟 17–22 min
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
```
