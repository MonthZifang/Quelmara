# v4.302 — `args()` 与 stage-0 同口径返回切片（收 §7.52）+ `--check-opt` 覆盖并行路径

- 日期：2026-12-13
- 任务：**统一核心** —— 收掉 v4.299 审计列出的**最后一条诊断分叉**（§7.52）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`（args 预置实现 ×2、`_ty_of_expr`、新增 `_bi_args`、
    `--check-opt` 去掉强制 `-j1`）
  - `tests/qlmc_test.py`（`KNOWN_DIAG_DIFF` 清空，棘轮机制保留）
  - `tests/run_win_tests.py`（`case_opt_check` 注释更新）
  - `docs/06-status.md` §0（补"parallel_j4_gate 至今 60/60 常绿"现状）
  - `docs/08-handoff.md` §5.4（补 wine 噪声两层处理）
- **未改 VERSION/`qlm_cli.py`**：按 Lead 约定由合并方统一 bump。

## 〇、背景

v4.299 审计（`docs/versions/v4.299/CHANGELOG.md` §3/§8.3）发现的最后一条真实分叉：

| | stage-0 | qlmc（v4.301 之前） |
|---|---|---|
| `args()` 类型 | 切片 `[]str` | `vec[str]` |
| `a[999]` 越界 stderr | `quelmara: index out of bounds (fail-fast)` | `quelmara: vec index out of bounds (fail-fast)` |

v4.300 加了 stderr 判据后，这条是 118 条 CASES 里**唯一**的 `STDERR-DIFF`
（其余 4 条 `str.to_int` 静默已在 v4.300 修掉），当时以
`KNOWN_DIAG_DIFF["rt_elf"]` 暂记 + 棘轮。

## 一、修法：qlmc 侧改成 slice（不把 stage-0 改成 vec）

理由（同 v4.299 审计 §4.12 的原则：**语言表面取交集，不取并集**）：
命令行参数本来就不可增长，返回可增长容器在语义上是错的。

### 三处改动

1. **`ARGS_PRELUDE`（PE）/ `ARGS_PRELUDE_ELF`**：返回类型
   `vec[str]` → `[]str`；`return out` → `return out[0..len(out)]`
   （零拷贝视图 —— vec 数据在堆上，返回视图安全；v4.253/v4.299 都实证过这个写法）。
2. **`_ty_of_expr` 的 args 特判**：`TY_VEC + _vtypes_str(...)` → `TY_SLICE + TY_STR`
   （元素类型直接编码在类型码里，不再需要 parse 期 `_vtypes_str` 预登记）。
3. **`_lower_builtin` 的 args 分支**：从"直接 `OP_CALL` + 当 vec 句柄"改成
   **sret 路径**（切片是 2 字聚合）—— 与 `_lower_expr` 里普通"聚合返回调用"
   逐句同构：开 2 槽结果区域 → `OP_ADDRV` + `_pin` → 作为隐藏第 0 个实参
   `OP_ARG` → `OP_CALL` → 返回区域地址。
   **抽成独立函数 `_bi_args`**：`_lower_builtin` 贴着 `SLOT_TEMP(416)` 上限
   （`08-handoff.md` §4.1；v4.256 `_bi_substr` 的同一教训），在它体内加
   ~8 个局部变量会让自举 stage-2 编不过自己。

### 与其它聚合返回的一致性（Lead 特别提醒 E_MATCH v4.278 的坑）

`_bi_args` 的收尾与 `_lower_expr` 的通用聚合返回调用（`E_CALL` 的
`_ty_is_agg(fret)` 分支）**逐句同构**：
- 结果区域用 `_new_var(fc, -1, fret)` 开（`vloc = -(u+units)` 帧槽）；
- 地址用 `OP_ADDRV dst, 0, 0, -fc.vloc.get(tmp) - 1` 取（`base_imm = -vloc(dst)-1` 同一约定）；
- `_pin` 后再 `OP_ARG`（隐藏第 0 实参）；
- **返回 `sret` 变量本身**（不是 `OP_CALL` 的 dst）—— 所以消费方
  `_lower_into_agg` 的"其余（变量/字段/下标）：整块拷贝"分支能按 `vty==dty`
  走 `OP_COPY` 16 字节。`let a = args()` / `len(args())` / `a[i]` 全部实测通过。

### `KNOWN_DIAG_DIFF` 清空

`tests/qlmc_test.py` 里 `KNOWN_DIAG_DIFF = {}`；棘轮机制保留（以后新增条目
必须写原因、修好必须删）。

## 二、顺带：`--check-opt` 不再强制 `-j1`

v4.287 当时在参数解析后强制 `want = 1`，理由是"`-j>1` 下自检会与并行 worker
执行交错，实测 sse_demo 20 次里 4 次出现计数/内部状态异常；`-j1` 40/40 稳定"。

v4.302 复核：那个不稳定的**真因就是 v4.289 登记、v4.291 修复的 P0**
（`_gen_alloc` 把 `mov r8,1` 编成 `mov rax,1` → 并行 worker 的自旋锁失效 →
bump 分配器重叠 → IR/arena 被写脏）。P0 修复后并行编译已 60/60 常绿。

**压测（本轮实测，3 个自检文件 × 3 档）**：

| 夹具 | `-j1` ×10 | `-j4` ×60 | 默认 auto ×20 |
|---|---|---|---|
| `tests/t64_math.qma` | 10/10 | **60/60** | 20/20 |
| `tests/selfhost/s93_opt_copy_use.qma` | 10/10 | **60/60** | 20/20 |
| `tests/t44_str.qma` | 10/10 | **60/60** | 20/20 |

合计 **270 次全绿（其中 `-j4` 180 次）**，无一次计数/内部状态异常 →
**去掉强制 `-j1`**，让自检也覆盖并行路径（`-j4` 才是 CI 的真实路径）；
需要单线程时调用方自己传 `-j1`。`case_opt_check` 的 docstring 同步改写。

## 三、验证

| 项 | 结果 | 证据 |
|---|---|---|
| 冷编（`QLM_NO_CACHE=1`） | **RC=0 / 298.44 s / 535 MB / md5 `cbb88592e1b0badea5e7463bd080ee25`**（6,662,656 B） | `build/impl/v4302_build.{log,time}` |
| §7.52 定向：`s52_rtelf`（PE） | stdout+**stderr**+rc **逐字节一致**；越界消息 = `index out of bounds`（不再需要任何豁免） | `build/impl/probes/v4302_check.py` |
| §7.52 定向：自定义 `args()` 程序（PE，传参 `alpha "b c"`） | 全一致（含越界 stderr） | 同上 |
| §7.52 定向：同一程序 **ELF 四格**（stage-0 native vs qlmc elf） | 全一致（sret 调用约定两侧都验证） | 同上 |
| `std/cli.qma -lib` 用新 qlmc 编译 | **OK**（11776 B） | 同上 |
| `t200_qlmc_args.qma` 真程序带参运行 | 两边输出逐字节一致（`n=2 / a0=alpha / a1=b c / n2=2 / done`），rc=0 | 同上 |
| **stderr 扫描（118 CASES）** | **118 SAME / 0 STDERR-DIFF / 0 BEHAVIOR-DIFF**（v4.300 是 117/1） | `build/impl/diag/stderr_scan_v4302.log` |
| `qlmc_test --qlmc qlmc_v302`（KNOWN 为空） | **PASS=264 FAIL=0**（73.07 s） | `build/impl/v4302_qlmc_test.*` |
| `qlmc_coverage` | **70/70 PASS**（311.93 s） | `build/impl/v4302_coverage.*` |
| selfhost 全编（96 个） | **95/96**；唯一失败 `s50_syscall`（PE 按设计拒绝 syscall） | 同 v4.300 的扫描脚本 |
| `bootstrap --strict` | **PASS**：[0] 304.6 s 冷编、[1] 7.6 s（1,064,960 B）、**[2] 91/91 组逐字节一致**（1 组平台跳过）、[2.5] rc=2、**[3] 不动点 8.7 s PASS**（总 337.79 s） | `build/impl/v4302_bootstrap.*` |
| `parallel_j4_gate --runs 60`（stage-2） | **PASS 60/60**（7.31 s；stage2 md5 `edc67fad9283cdd0ec2acaf108230add`） | `build/impl/v4302_parallel.*` |
| `--check-opt` 压测（3 文件 × 3 档） | **270/270 全绿**（-j4 180 次），见 §二 | `build/impl/v4302_checkopt.*` |
| 快速文本门禁 | `check_cases --strict` 92/92、`check_names`、`check_origin`、`check_static_words`、`check_builtin_arity`、`check_op_names` 全 PASS；`check_docs` 仅剩**预期的版本号同源红**（v4.302 目录 vs VERSION 4.294，合并时 bump 即绿） | — |

### `bootstrap --strict [2]` 组数说明（Lead 要求写清）

**[2] 是 91/91，与 v4.300 相同（没有变多）。** 为什么：`[2]` 统计的是
`tests/selfhost/*.qma` 里**有 `fn main` 的夹具数**再减平台跳过（s50_syscall），
本版**没有增删夹具**；args 的类型变化只影响"同名夹具的产物字节是否一致"，
不改变夹具集合。所以组数不变**不是**坏信号 —— 本版对 `[2]` 的验证价值在于
**91 个组全部仍逐字节一致**（若 `_bi_args` 的 sret 约定有任何偏差，
用到 args() 的 `s52_rtelf` 会在这里/差分里红）。

## 四、改动文件

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | args 预置 ×2 / `_ty_of_expr` / 新增 `_bi_args` / `--check-opt` 去掉强制 `-j1` |
| `tests/qlmc_test.py` | `KNOWN_DIAG_DIFF` 清空（棘轮保留） |
| `tests/run_win_tests.py` | `case_opt_check` docstring 更新 |
| `docs/06-status.md` | §0 补"至今 60/60 常绿"现状 |
| `docs/08-handoff.md` | §5.4 补 wine 噪声两层处理 |

## 五、备注

- **07-gaps §7.52 的状态行未改**（仍标 🟡）—— 留给文档批次统一改成
  「✅ 已修（v4.302）」，避免与 harness 的文档修正冲突。
- **既有能力缺口（非本版引入，已核实）**：`import std.cli` 的程序仍报
  `内部错误：args 预置实现缺失` —— args() 的源码级预置**只注入主 token 流**
  （`qlmc.qma:28210`），不注入 import 的子模块；`std/cli.qma` 单独 `-lib`
  编译 OK，但被 import 时其内部 `args()` 找不到预置实现。t77_cli 在 v4.299
  审计的 65 个"子集边界"里，属同一类；要修得把预置注入做到模块级（独立一版）。
- 本版之后 `06-status` 的"CI 绿 ≠ 产物对"历史提示只剩 v4.289 CHANGELOG
  里的历史记录（§0 口径正确）。
