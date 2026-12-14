# v5.57 交付总览 —— 统一核心 / A64 三端 / 三端图形 / ELF 运行时

> 日期：2026-12-15　基线：v5.56.0 → 本版 `VERSION` = **5.57.0**
>
> 本文是**集成后的总览**；每条轨道的完整证据在各自的交付报告与
> `docs/versions/v5.56/CHANGELOG.md`、`docs/versions/v5.57/CHANGELOG.md`。
> 只写实测；没做的在"诚实边界"里逐条列出。
> **数字不在本文另造口径**：实测数字统一看 `docs/06-status.md` 的
> "v5.57 状态更新"一节与 v5.57 CHANGELOG，本文只引用结论。

## 一、三条轨道的结论

| 轨道 | 本版交付 | 结论 | 证据入口 |
|---|---|---|---|
| **统一核心 · 候选 0**（`--serial`） | v5.55 交付；**v5.57 接上 G5**：qlmc 读 `Quelmara.toml [core]` | ✅ `multicore = false` / `threads = 1` 等价 `--serial`；单核产物与 `--serial` 产物逐字节相同；无配置时行为与旧版逐字节相同 | `TOML-SERIAL-REPORT.md`、`tests/toml_serial_test.py` |
| **统一核心 · 候选 A**（普通归约 `for` 自动提升） | v5.55 交付，本版无行为变化 | ✅ 只有形状匹配才提升；失败方向恒为"不提升"；`--serial` / `--target arm64` / 小 span / 带副作用都不提升 | `S1-REPORT.md`、`tests/unified_core_test.py` |
| **统一核心 · S2+**（归约形状拒绝） | v5.54 首版 / v5.55 扩宽 | ✅ f64 归约、多归约、无归约在两侧**响亮拒绝**，诊断同文、带行号 | `S2-WIDEN-REPORT.md`、`tools/dev/check_bad.py` |
| **统一核心 · 候选 B 半步**（parfor 块数收敛） | **v5.57**：`nch = clamp(ceil(span/4096), 1, min(cores,64))` | ⚠️ **只做块数收敛**：小 span 不再白开线程、大 span 块数不变；**动态领块 / 窃取未做** | `PARFOR-GRAIN-REPORT.md`、`tests/unified_core_test.py` |
| **统一核心 · stage-0 对等** | **v5.57**：C 后端 `gen_parfor` 兼容 5/7 元组（cfix2） | ✅ 三条历史已知红清零；统一核心两侧对拍全过 | `STAGE0-CFIX-REPORT.md` |
| **A64 · P0**（qlmc 非确定性） | v5.55 | ✅ 根因 = fix-kind 二次编码（不是未初始化内存） | `P0-A64-ROOTCAUSE.md` |
| **A64 · 块 3**（运行库接线） | v5.55 | ✅ 8 个例程 + `print(bool)` + 反查闸；A64 运行库套件全过 | `A64-BLOCK3-REPORT.md` |
| **A64 · 块 4**（栈形参 / 窄化 / 清零） | v5.56 | ✅ 三端 gfx 可编；A64 既有套件全绿 | `A64-BLOCK4-REPORT.md` |
| **A64 · 块 5**（`RT_STR2INT`） | **v5.57** | ✅ `str_to_int` / `str.to_int()` 在 arm64 上可编可跑；与 `--target elf` 的 stdout + stderr + rc 逐字节相同 | `A64-BLOCK5-REPORT.md` |
| **A64 · 块 8a**（原子加 / CAS） | **v5.57**（合入 master `71f1e93`） | ✅ `atomic_add` / `atomic_cas` 可编可跑，返回旧值口径与 x86 相同；**A64 仍无线程，只能单线程使用** | `A64-BLOCK8A-REPORT.md` |
| **A64 · 块 7**（f64 标量） | **v5.57** | ✅ 14 个 FP 编码器 + 6 个 opcode + 移植 `F64FMT`；`a64_f64_test` 44 通过 / 0 失败；`RT_FPARSE` 按设计仍拒 | `A64-F64-IMPL-REPORT.md` |
| **A64 · 块 8b**（`mem_xchg`） | **v5.57** | ✅ `a64_xchg_test` 32 通过 / 0 失败 / 1 跳过；fence 无 IR 支撑只给结论 | `A64-BLOCK8B-REPORT.md` |
| **std 门禁红清零** | **v5.57** | ✅ `check_std_elf_lib` 65/13、`check_std_import` 78/78；std/f64 去 19 位残差 | `STD-RED-REPORT.md`、`STD-F64-ELF-REPORT.md` |
| **win 真窗口外框** | **v5.57** | ✅ overlapped + `AdjustWindowRectEx` + `WM_GETMINMAXINFO`；`gfx_test` 25 通过 / 1 跳过 | `GFX-WINBORDER-REPORT.md` |
| **三端图形 · win** | **v5.57**：真窗口 + 窗口标题 + 关闭消息循环 | ✅ 有 X 会话时 `hwnd≠0`；`SetWindowTextW` 后 `GetWindowTextW` 逐字节读回；`PostMessageW(WM_CLOSE)` → `gfx_pump` 返回 1 且粘滞；`gfx_close` 幂等 | `GFX-WIN-REPORT.md`、`GFX-WINTITLE-REPORT.md` |
| **三端图形 · elf / arm64** | **v5.57**：大窗口 present 分块 + `WM_NAME` + `WM_DELETE` | ✅ 320x240（76800 像素）present 按行分 2 块且整窗校验和相等；标题从 X server `GetProperty` 读回逐字节相同；关闭协商后 `gfx_pump` 返回 1 | `GFX-PRESENT-REPORT.md`、`GFX-TITLE-REPORT.md`、`GFX-WMDELETE-REPORT.md` |
| **ELF 运行时 f64** | **v5.57**：手写 `__fparse`（`bootstrap/qlmc/fparse_elf.S`） | ✅ `elf_diff` 的**最后一条已知红清零**；`s22_f64print` 在 stage-0 native / qlmc PE / qlmc ELF 三链路 stdout 逐字节相同 | `ELF-STRTOD-REPORT.md` |
| **门禁 / 基准** | **v5.57**：A64 门禁扩到七级；ELF 与 win PE 两侧基准红线 | ✅ `run_a64_gates.sh` 七级一次运行全过；两组基准都验了"产物不变 + 不许变慢" | `GATES-SYNC-REPORT.md`、`BENCH-AUTO-REPORT.md`、`BENCH-WIN-REPORT.md` |

## 二、合并后的自举与红线

- **自举不动点**：块 5、G5、parfor grain、ELF fparse 四份交付报告各自都做了
  "冷编自己两次逐字节相同"（`q1 == q2`）；本版不新建自举链。
- **x86-64 产物红线**：所有不针对 x86-64 的改动都做了 A/B —— 块 5 / 块 8a /
  G5 各自逐字节相同；parfor grain 的 143 条夹具 × 2 目标里，除 10 条 parfor
  夹具（×2）的产物因块划分变化外全部逐字节相同，且这 20 个变化产物的
  ELF + WIN stdout 全部相同；ELF fparse 的 577 组两侧都能编的产物逐字节相同，
  仅 2 条预期差异都是"从编不出 → 可编"。
- **基准红线**：ELF `ab_compare` 与 win `win_ab_compare` 都 PASS ——
  四趟 ABBA 的产物逐字节全同、校验和一致，终测没有任何一项慢 ≥ +5%
  （具体比值见 v5.57 CHANGELOG §七）。
- **语义红线**：单核（`--serial` / `[core] multicore=false`）与默认产物的
  stdout / rc 逐字节相同；`elf_diff` 现在**没有已知红**。
- **文档红线**：`tools/dev/check_docs.py` PASS；数字只在 `docs/06-status.md`
  与 `docs/versions/` 维护，其它文档引用不复制。

## 三、复跑命令（本版证据对应的入口）

```bash
# 全套门禁：docs / cases / static_words / bad / qlmc_test / bootstrap / elf_diff / gfx
python3 tools/dev/gate_all.py --compiler build/qlmc.exe

# A64 七级门禁：a64_mem / a64_arch / a64_prologue / gfx / ucore_parity / a64_str2int / toml_serial
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe

# 单套（按需）
python3 tests/a64_mem_test.py --qlmc build/qlmc.exe
python3 tests/a64_str2int_test.py --qlmc build/qlmc.exe
python3 tests/gfx_test.py
python3 tests/unified_core_test.py --qlmc build/qlmc.exe
python3 tests/toml_serial_test.py --qlmc build/qlmc.exe
python3 tools/dev/check_ucore_parity.py

# 基准 A/B：基线编译器用 v5.54 的 build/qlmc.exe，本版用 master 的 build/qlmc.exe
python3 bench/speed/ab_compare.py --base /root/Quelmara/wt-mx/build/qlmc.exe --new build/qlmc.exe
python3 tools/win_ab_compare.py    --base /root/Quelmara/wt-mx/build/qlmc.exe --new build/qlmc.exe
```

> 缺 wine / Xvfb / qemu-aarch64 / strace 时，对应门禁按既有约定记 SKIP 并写原因，
> **SKIP 不算 PASS**；不要为了"全绿"把它们当通过。

## 四、诚实边界（未做到 / 未实测）

1. **A64 块 7（f64）只有施工图**（`A64-F64-DESIGN.md`），未实现；块 8 只落地
   8a 的原子加 / CAS 最小面，`spawn` 线程面、SIMD（块 9）、网络 / 交叉自举
   （块 10）仍是编译期点名拒绝。原子例程在 A64 上只能单线程使用；LL/SC 的
   `stlxr` 失败重试分支只有反汇编证据，qemu-user 单线程下**没有竞争下的动态证据**。
2. **候选 B 只做了块数收敛**：动态领块 / 原子计数器窃取未做；`nch == 1` 时仍
   分配 512 B 句柄数组；没有"每块至少 X µs"的代价模型。
3. **win 端**：真窗口只在有 X 会话时成立；无窗口管理器时 overlapped 客户区
   计算异常；`[2b]`"无显示设备 → 明确失败"在本机仍不可复现（SKIP）；没有
   屏幕可见像素证据。
4. **elf 端**：只支持默认 visual / depth；没有 BIG-REQUESTS；没有窗口管理器时
   "标题栏可见"没有视觉证据（标题本身由独立 X11 客户端从 server 读回验证）。
5. **ELF fparse 精度边界**：x87 80 位扩展精度的二次舍入使 0.008–0.027% 的
   随机 / 边界对拍差 1 ulp（最大 1 ulp）；超过 19 位有效数字截断；次正规边界
   可能 1 ulp；nan / inf / hex 浮点词法层不可达。
6. **全套 `gate_all` 的 v5.57 重跑不在本版证据里**：`FINAL-GATE.md` 是 v5.56
   口径；v5.57 的集成证据是七级 A64 门禁 + 分项套件 + 两组基准。
   `qlmc_test` 的 5 条版本差与 wine `XDG_RUNTIME_DIR` 噪声已知红仍在，
   **不是本轮引入**，逐条归类见 `GATE-BASELINE.md`。

## 三、最终门禁（HEAD，编译器 md5 `7ab13158…`）

| 门禁 | 结果 |
|---|---|
| `check_docs` / `check_static_words` / `check_bad` | 全 PASS（107 条负向用例、41 条两侧同文） |
| `check_cases --strict --max-gap 108` | PASS（108/108，无新增缺口） |
| 自举不动点 | PASS（新 qlmc 编自己两次逐字节相同） |
| `elf_diff` | 259 通过 / 4 跳过 / 0 已知红 / 0 失败（263/263） |
| `qlmc_test` | 657 通过 / 8 失败（8 条全是 wine 无显示 stderr 噪声，非回归） |
| `tests/gfx_test.py` | 25 通过 / 0 失败 / 1 跳过（SKIP = win 无显示不可复现） |
| `tools/dev/run_a64_gates.sh`（8 级） | 8 通过 / 0 失败 / 0 跳过 |
| 复跑 | `python3 tools/dev/gate_all.py --compiler build/qlmc.exe` |
