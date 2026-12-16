# THREE-END-GATE —— v5.60 合并态三端完整测试（补位 + 独立交叉核对）

- 任务：task-85（helper-goal-418dd742-32）；目标锚 `goal-418dd742`「所有改动合入 master 并通过
  check_docs/check_cases/qlmc_test/自举不动点与性能回归门禁」+「在三端进行完整的测试」。
- 性质：只读验证。本报告是唯一交付物；未改编译器 / std / tests / bench / 门禁脚本 / VERSION。
- 工作树：`/root/Quelmara/wt-threeend`（分支 `threeend`；验证起始提交 `07904de`，收口时快进到
  发布 HEAD `32a10a2`；收口后 master 又前进到 `af83211`——**32a10a2→af83211 只改文档**，
  `git diff --name-only 32a10a2..af83211 -- bootstrap/ std/ tests/ bench/ tools/` 为空，
  `bootstrap/qlmc/qlmc.qma` 两者同 md5 `5900a527…`，故下述三类数字对 `af83211` 同样成立）。
- 与 task-81（`MASTER-HEAD-VERIFY`，已随 `32a10a2` 合入）分工：它已覆盖不动点 s2==s3、`qlmc_test`
  754/0、check_bad/cases/docs/frame/aux、A64 23 夹具 changed=0、b58/b3/b77 性能抽查；其 §7 明确
  **未跑** `tests/elf_diff.py` 与 `tests/gfx_test.py`、未跑 `run_a64_gates.sh`。本条补位这三项
  （三端完整测试），并对核心门禁做一次独立复跑，数字与 task-81 逐项对照（§3）。

## 0. 结论（先看这里）

| # | 项 | 结果 | 关键证据 |
|---|---|---|---|
| 1 | 自举不动点（发布 HEAD 源码冷编） | **PASS** | q1==q2==q3==冻结编译器，md5 `3d4f1fbacf745ba3d775f6f5e5e741c8`，1,777,664 B（§1） |
| 2 | 三端门禁 8 级（`run_a64_gates.sh`） | **PASS** | **8 PASS / 0 FAIL / 0 SKIP**（总 52.97 s；含 gfx 三端矩阵 25/0/1）（§2.1） |
| 3 | gfx 三端矩阵（win / elf / arm64） | **PASS** | **25 PASS / 0 FAIL / 1 SKIP**；SKIP = win「无显示设备负向」本机 wine 复现不出（§2.2） |
| 4 | `elf_diff`（PE vs ELF 差分） | **PASS** | **297 PASS / 4 SKIP / 0 KNOWN-RED / 0 FAIL（用例 301/301）**（§2.3） |
| 5 | `qlmc_test` 全量（发布编译器） | **PASS** | **754 通过 / 0 失败**，≈14.6 min（含并发负载）（§3.1） |
| 6 | 静态门禁 | **PASS** | check_docs 767 文件 / cases RATCHET 104≤108 / check_bad 107 / check_frame_slots / gen_status_doc / check_status_doc --run-fast（§3.2） |
| 7 | aux 辅助门禁 10 项 | **PASS** | **10 PASS / 0 FAIL / 0 SKIP**（45.30 s）（§3.2） |
| 8 | A64 产物红线（vs v5.59 基线） | **PASS** | 24 夹具：**same 22 / both-rejected 2 / changed 0 / 单侧 0**（§4） |
| 9 | recfix 两条 P0 回归 | **PASS** | `test_qlmc_tail.py` 全 PASS（含 deep 1e6、b58 IR 无自 CALL）；RET0 默认==`--no-rec-inline`（§5） |
| 10 | 性能抽查（b3/b77/b58） | **PASS** | b3 **−21.8%**、b77 **−21.6%**（收益保留）、b58 **+0.2%**（≈基线，回归已清）（§6） |

**一句话**：在 v5.60 发布代码（`d6550f0` 内容 = 发布 HEAD `af83211` 的代码）上，**三端完整测试
全绿**：8 级 A64/图形/统一核心门禁 8/8 PASS、PE↔ELF 差分 301/301 无 FAIL、qlmc 差分 754/0、
自举不动点成立；gfx 唯一的 SKIP 是已知的环境边界（win 无显示负向），不是失败。

## 1. 冻结编译器、提交与不动点

- 验证对象（代码承载提交）：`07904de` = `d6550f0` 内容（`bootstrap/qlmc/qlmc.qma` md5
  `5900a527700e5544a8af4076f4ee46a6`，与 `recfix` `23109fc` 逐字节相同）。
  收口时按发布 HEAD `32a10a2`（v5.60.0）复跑不动点与静态门禁；之后 master 仅前进
  `978615d`/`bbcd646`/`af83211`（PERF-V560-RECFIX-VERIFY 与 CHANGELOG 文档），代码零变化。
- 冻结编译器：`/root/Quelmara/wt-threeend/build/qlmc.exe`（从主树 18:01 产物复制；PE，wine 执行）

  | 项 | 值 |
  |---|---|
  | md5 | `3d4f1fbacf745ba3d775f6f5e5e741c8` |
  | sha256 | `0414e00e636503508253e2137210d979eb7fa89128aabfd8924bc1c871f543f7` |
  | 大小 | 1,777,664 B |
  | 基线编译器（v5.59，对照） | `/root/Quelmara/wt-storesel/build/qlmc.exe`，md5 `94e85119fc166f2665741d65f3761897`，1,747,456 B |

- 环境：Linux x86_64，24 逻辑核（Intel Xeon D-1581），python 3.14.4，wine 10.0，
  qemu-aarch64 10.2.1，Xvfb。验证期间 loadavg 2.3–4.4，**另有队友的 qlmc_test/性能任务并发**；
  本报告确定性判据（字节/rc/计数）不受影响，计时项单独标注（§6）。
- 自举不动点（三段冷编，发布 HEAD 源码）：

```text
wine build/qlmc.exe        build bootstrap/qlmc/qlmc.qma --target win -o q1.exe   # 6.43 s 墙钟
wine q1.exe                build bootstrap/qlmc/qlmc.qma --target win -o q2.exe   # 5.42 s
wine q2.exe                build bootstrap/qlmc/qlmc.qma --target win -o q3.exe   # 5.36 s
md5: 3d4f1fbacf745ba3d775f6f5e5e741c8  build/qlmc.exe
      3d4f1fbacf745ba3d775f6f5e5e741c8  q1.exe
      3d4f1fbacf745ba3d775f6f5e5e741c8  q2.exe
      3d4f1fbacf745ba3d775f6f5e5e741c8  q3.exe
cmp q1 q2 && cmp q2 q3 && cmp build/qlmc.exe q1  →  FIXEDPOINT OK
```

- 交叉核对：task-81 用官方 stage-0 链（`qlm_cli.py` → s1=11,798,528 B → s2==s3）得到同一
  `3d4f1fba…`。两条链等价的依据：`qlmc.qma` 自举固定点唯一；本条把冻结编译器也当作 q1，
  验证 q1→q2→q3 与仓库 `build/qlmc.exe` 同字节（若编译器与源码不同步，q1≠frozen 会立刻暴露）。

## 2. 三端完整测试（task-81 §7 明确未跑的三项）

### 2.1 `run_a64_gates.sh` 8 级（一条命令，真实输出）

```text
$ bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/threeend/a64
== 汇总：8 PASS / 0 FAIL / 0 SKIP ==（总耗时 52.97 s）
```

| 级 | 子项 | 通过 | 失败 | 跳过 | 耗时 |
|---|---|---:|---:|---:|---:|
| 1 | a64_mem（A64 运行库接线，qemu-aarch64 对拍） | 41 | 0 | 0 | 2.29 s |
| 2 | a64_arch（A64 指令/arch 轴，含门禁自测） | 22 | 0 | — | 1.94 s |
| 3 | a64_prologue（A64 序言/尾声；逐字 + objdump + GNU as） | 5 | 0 | 0 | 1.56 s |
| 4 | gfx（三端图形接口；wine + Xvfb + qemu-aarch64） | 25 | 0 | 1 | 33.50 s |
| 5 | ucore_parity（统一核心两侧对拍；stage-0 native vs qlmc ELF） | 10 | 0 | — | 8.94 s |
| 6 | a64_str2int（A64 块 5：str.to_int 运行库；三通道） | 48 | 0 | 0 | 0.97 s |
| 7 | toml_serial（统一核心 G5：Quelmara.toml [core] 单核） | 64 | 0 | — | 2.14 s |
| 8 | a64_f64（A64 块 7：f64 编码/发射/print） | 44 | 0 | 0 | 1.52 s |

- 脚本自起 Xvfb `:90`；工具探测：wine / qemu-aarch64 / Xvfb / aarch64 objdump / aarch64 GNU as / strace 全部就绪。
- 逐级日志：`/tmp/threeend/a64/logs/<id>.log`。`a64_mem` 里含负控（`spawn` 在 A64 上编译期点名拒绝：
  `RT_32（CALLRT 的 imm）`），不是静默通过。

### 2.2 gfx 三端矩阵（win / elf / arm64）

`tests/gfx_test.py` 在本机真实跑出 **25 PASS / 0 FAIL / 1 SKIP**，覆盖：

- win：回退屏幕 DC（`client=64x48`）、**真窗口**（hwnd≠0、overlapped+WS_CAPTION、窗口 DC 读回品红）、
  标题 + WM_CLOSE 消息循环（GetWindowTextW 15 码元逐字节、pump 粘滞=1、二次 destroy=0）、
  C 探针（GetWindowTextW 含 é/中文逐字节、DestroyWindow 幂等）、overlapped 外框（client 64x48 /
  outer 72x82 = AdjustWindowRectEx；GetWindowRect−GetClientRect=(4,30,4,4)）；
- elf：跑通、像素证据（PutImage→GetImage，cpu_cs == dc_cs == 3375135557）、独立 Python X11 客户端对拍、
  无 socket 明确失败 rc=1；
- arm64（qemu）：跑通（7 行 stdout 与 x86-64 逐字节相同）、像素证据（同 checksum）、无 socket 明确失败、
  **X11 协议编码 16 行逐字节相同**；
- 绘图原语：clear/fill_rect/line/circle 四组，elf、arm64 自证 + 独立 Python 参考实现 + 三端 CPU 缓冲一致；
- 大窗口分块 present：320x240（76800 像素 > 单请求 65529 上限）→ 2 块、整窗 cpu_cs == dc_cs == 88660037，
  arm64 与 x86-64 逐字节相同；
- 标题 WM_NAME / 关闭语义 WM_DELETE_WINDOW：elf + arm64 均用独立客户端读回/投递验证。

**唯一 SKIP（如实登记，不是失败）**：

```text
[SKIP] [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，
       本机复现不出"无显示"（原因未进一步定位；不动 mount namespace 无法把显示真正藏掉）
```

### 2.3 `elf_diff`（PE vs ELF 差分，301 用例）

```text
$ python3 tests/elf_diff.py
...
[PASS] store_direct: 逐字节一致（6 字节, rc=0）
[PASS] addrfold: 逐字节一致（15 字节, rc=0）
----------------------------------------------------
（末行计数原样：通过 297 项、跳过 4 项、KNOWN-RED 0 项、失败 0 项；用例 301/301）
```

- 转写：**通过 297 项 / 跳过 4 项 / KNOWN-RED 0 项 / 失败 0 项**（用例 301/301）。
- **KNOWN-RED=0**：ELF 运行时 strtod（`s22_f64print`）等历史已知红确已清零，不是被 SKIP 掩盖。
- 4 条 SKIP 全部是同一类**能力边界**（两侧都编不出 ELF，非回归）：
  `s12_ffi`、`cb_thread`、`cb_wait`、`cb_timer` —— `@ffi("user32.dll"/"kernel32.dll")` 只在 Windows PE 后端实现。
- 日志：`/tmp/threeend/logs/elf_diff.log`（本轮 ≈6.0 min，含并发负载；FINAL-GATE 基线约 8 min）。

## 3. 核心门禁独立复跑（与 task-81 逐项对照）

### 3.1 `qlmc_test` 全量

```text
$ python3 tests/qlmc_test.py --qlmc build/qlmc.exe
== 使用已构建 qlmc：/root/Quelmara/wt-threeend/build/qlmc.exe ==
  [PASS] qlmc.exe 是合法 PE（1777664 字节）
...
== RET0：自递归内联不得破坏隐式零返回与尾递归循环（task-78/80 P0） ==
  [PASS] RET0 候选（s_tail_ret0）：默认（自递归内联开）编译 rc=0（P0 不回潮）
  [PASS] RET0 候选（s_tail_ret0）：默认与 --no-rec-inline 产物逐字节相同
  [PASS] 尾递归循环改写（deep 1e6）：默认（自递归内联开）编译 rc=0
  [PASS] 尾递归循环改写（deep 1e6）：默认与 --no-rec-inline 产物逐字节相同
== 并行确定性（-j1 vs -j4，200 个函数） ==
  [PASS] -j1 与 -j4 产物逐字节相同（31744 字节）
  [PASS] -j4 产物运行结果正确（200 个函数的累加）
----------------------------------------------------
（末行计数原样：通过 754 项、失败 0 项）
```

- **通过 754 项 / 失败 0 项**（与 task-81 的 754/0 完全一致；含 recfix 新增的 RET0/deep 回归段）。
- 用时 ≈14.6 min（18:24:07→18:38:45；并发负载下；FINAL-GATE 空载基线约 20 min）。

### 3.2 静态 / 辅助门禁（发布 HEAD `32a10a2` 上复跑）

| 门禁 | 命令 | 本轮实测 | task-81 同项 | 一致？ |
|---|---|---|---|---|
| 文档 | `check_docs.py` | PASS，767 个 Markdown（加本报告后 768 仍 PASS） | PASS，766 个（`6af19fd`） | ✅ 差 1 = 之后新增的报告文件 |
| 夹具注册 | `check_cases.py --strict --max-gap 108` | RATCHET PASS 104≤108 | RATCHET PASS 104≤108 | ✅ |
| 负向 | `check_bad.py` | PASS 107（41 条两侧同文，0 单侧分叉） | PASS 107（41/0） | ✅ |
| 帧槽 | `check_frame_slots.py` | PASS（`_emit_ir` 271 / `_lower_builtin` 69 / lex 74 / parse 346） | PASS（同数字） | ✅ |
| 06-status 结构 | `gen_status_doc.py --check` | PASS（3 个 GENERATED 区块 ↔ JSON 一致） | — | ✅ |
| 06-status 真漂移 | `check_status_doc.py --run-fast` | **PASS：无漂移**（重跑 8 个 fast 套件） | —（task-64/77 修后） | ✅ |
| 辅助层 10 项 | `gate_all.py --only aux` | **10 PASS / 0 FAIL / 0 SKIP**（45.30 s） | 10/0/0（45.95 s） | ✅ |

- 辅助层逐项：names、origin、ledger、ledger_status、stdlib_doc、builtin_arity、op_names、
  status_doc、std_import（20.19 s）、std_elf_lib（12.88 s）。
- `gen_status_doc --check` 的 WARN「采集于 c95e2be，HEAD 是 32a10a2」是采集时点戳，
  `--run-fast` 真跑后确认**无漂移**（不是过期红）。

## 4. A64 产物红线抽查（vs v5.59 基线 `94e85119`）

方法：每个夹具分别用发布编译器与基线编译器 `build <src> --target arm64 -o <exe>`，只统计两端都 rc=0 的，
逐字节 `cmp`。

```text
夹具：a64_strcat a64_strcmp a64_zero a64_memmove a64_memcmp a64_atomic a64_str2int a64_f64
      a64_xchg a64_assert a64_eprint a64_pbool selfhost/s1_basics selfhost/s180_gfx_unicode
      selfhost/s6_vec selfhost/s8_map selfhost/s10_defer selfhost/s13_closure
      rec_inline store_direct addrfold copy_coalesce examples/fib examples/hello

same=22  both_rejected=2  changed=0  oneside=0
BOTH-REJECT tests/selfhost/s180_gfx_unicode.qma
BOTH-REJECT tests/copy_coalesce.qma
```

**changed = 0**（addrfold / storedirect / recfix / coalesce 均未改动 A64 产物）；两个 both-rejected
是基线即拒绝的形状，不参与字节比较。task-81 对另一组 23 个夹具同样得到 changed=0，互为旁证。

## 5. recfix 两条 P0 回归（合并态实测）

```text
$ python3 tests/test_qlmc_tail.py --compiler build/qlmc.exe
PASS: candidate s_tail_self assertions/output
PASS: candidate s_tail_ret0 assertions/output
PASS: stage0 s_tail_self assertions/output
SKIP: stage0 RET0 (known incompatible bare-return semantics)
PASS: candidate million-deep assertions/output
PASS: b58 rec_sum IR: no self CALL; backedges [(16, 2)]
PASS: all tail regression checks (no performance requirement)
```

- `tests/s_tail_ret0.qma`：默认编译 rc=0，运行输出 `tail-ret0-ok`；默认产物 == `--no-rec-inline`
  产物（6283 B，md5 `db707fb4116ebc59f49c6bacc66b6a4a`）——即该形状不再进自递归内联。
- deep 1e6（`rec_sum` + `tail_direct`）：rc=0、输出 `tail-deep-ok`，不再 SIGSEGV（修复前
  task-80 记录 rc=139；task-81 复现为 rc=1，崩溃形态随 wine 变化，判定不变）。
- b58 的循环改写：`test_qlmc_tail.py` 断言 `rec_sum` IR 无自 CALL、backedge `(16, 2)`。

## 6. 性能抽查（发布编译器 vs v5.59 基线，ELF 原生，min-of-10）

口径：`tools/dev/perf_vs_c.py --only b3_recursion b77_rec_fib b58_rec_sum --passes 2 --reps 5`，
Q 侧取两趟各自 min-of-5 再取最小；C 侧同机 `gcc -O2`。验证期间 loadavg 2.4–2.9、另有并发任务；
**只作趋势**，全量门禁见 `docs/reports/PERF-V560-GATE.md` 与 `docs/reports/PERF-V560-RECFIX-VERIFY.md`。

| 基准 | v5.59 `94e85119` | 发布 `3d4f1fba` | new/old | Q/C（旧→新） | 两趟漂移（新/旧） | 结论 |
|---|---:|---:|---:|---:|---:|---|
| `b3_recursion` | 7.591 ms | **5.935 ms** | **0.782（−21.8%）** | 3.07× → 2.43× | 5.0% / 3.2% | M20 自递归内联收益保留 |
| `b77_rec_fib` | 0.689 ms | **0.540 ms** | **0.784（−21.6%）** | 2.84× → 2.32× | 4.4% / 11.6%* | 同上（0.5 ms 量级，旧侧漂移 11.6% 已标） |
| `b58_rec_sum` | 0.854 ms | 0.856 ms | 1.002（+0.2%） | 0.69× → 0.68× | 7.0% / 3.0% | **≈基线水平：+560% 回归已清** |

- 与 task-81 抽查（b3 −18.7%、b77 −19.4%、b58 ≈1.006×）在噪声内一致；与 RECFIX 报告
  （b3 +23.5%、b77 +18.6%、b58 0.881 ms）方向一致。
- 全量性能门禁现状（引用已合入报告，不重复跑）：`docs/reports/PERF-V560-GATE.md` 在 `4ff2549` 上确认
  **2 条确认回归**（b58 ≈+6× → 已由 recfix 修复；b66_integrate +12.7% → 未清）；
  `docs/reports/PERF-V560-RECFIX-VERIFY.md`（af83211）在 recfix 后复核 **75/76 产物相同、新增回归 0、b58 恢复、
  b66 +11.2% 未清**。b66 由 task-83 处理中，是当前唯一未清的性能项。

## 7. 未覆盖边界（如实说明）

1. **win 原生主回归**（`tests/run_win_tests.py`，367 项）需要真实 Windows 执行环境；Linux 上该脚本
   按设计降级为结构/构建检查。win 侧本轮覆盖 = gfx 矩阵（真窗口/GDI/消息循环/C 探针）+ qlmc_test
   的 PE 产物差分 + elf_diff 的 PE 侧，**不是** 367 项原生主回归。
2. **全量 76 项性能门禁**不在本条：`docs/reports/PERF-V560-GATE.md`（4ff2549）与 `docs/reports/PERF-V560-RECFIX-VERIFY.md`
   （recfix 后）已覆盖；本条只做 3 项 spot check。b66 回归由 task-83。
3. **gfx [2b] SKIP**：win 无显示设备负向场景在本机 wine 复现不出（已如实登记，不冒充 PASS）。
4. **不动点链口径**：本条用「冻结编译器 → q1 → q2 → q3」验证固定点；stage-0 的 11.8 MB s1
   冷编链由 task-81 给出（s2==s3==`3d4f1fba`），两条证据互补，本条未重跑 s1。
5. **qemu ≠ 真板**：arm64 侧是 qemu-aarch64 逐字节对拍（含 X11 协议字节），不是物理 AArch64 硬件。
6. **计时项**受共享机并发影响（loadavg 2.3–4.4），只报趋势；判红阈值的噪声闸以全量表为准。
7. 收口后 master 仍可能前进（`af83211` 之后）：只要 `bootstrap/ std/ tests/ bench/` 无变化，
   本报告结论继续成立；若有代码变化，需按 §8 复跑。

## 8. 复跑命令（逐条可执行）

```bash
cd /root/Quelmara/wt-threeend
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/threeend/xdg

# 0) 冻结编译器（发布固定点）
md5sum build/qlmc.exe    # 3d4f1fbacf745ba3d775f6f5e5e741c8

# 1) 自举不动点
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/threeend/q1.exe
wine /tmp/threeend/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/threeend/q2.exe
wine /tmp/threeend/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/threeend/q3.exe
cmp /tmp/threeend/q1.exe /tmp/threeend/q2.exe && cmp /tmp/threeend/q2.exe /tmp/threeend/q3.exe

# 2) 三端完整测试（8 级：A64 运行库/arch/序言 + gfx 三端 + 统一核心 + toml + f64）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/threeend/a64

# 3) PE vs ELF 差分（301 用例）
python3 tests/elf_diff.py

# 4) 核心 / 静态 / 辅助门禁
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
python3 tests/test_qlmc_tail.py --compiler build/qlmc.exe
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/check_frame_slots.py
python3 tools/dev/gen_status_doc.py --check
python3 tools/dev/check_status_doc.py --run-fast
python3 tools/dev/gate_all.py --only aux --compiler build/qlmc.exe --workdir /tmp/threeend/gateaux

# 5) 性能抽查（发布 vs v5.59 基线；--qlmc 换成 94e85119 的路径即得对照）
python3 tools/dev/perf_vs_c.py --only b3_recursion b77_rec_fib b58_rec_sum \
    --passes 2 --reps 5 --qlmc "$PWD/build/qlmc.exe" \
    --out /tmp/threeend/perf_new --report /tmp/threeend/perf_new.md
```

原始日志：`/tmp/threeend/logs/{a64_gates,elf_diff,qlmc_test,tail,aux_release}.log`；
逐级日志：`/tmp/threeend/a64/logs/`；性能 JSON：`/tmp/threeend/perf_{new,old}/summary.json`。
（`/tmp` 为临时目录；复跑命令以本节为准。）
