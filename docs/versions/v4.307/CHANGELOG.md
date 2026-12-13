# v4.307 — 整数除零 fail-fast（两侧）+ stage-0 用户函数实参个数检查

- 日期：2026-12-13
- 任务：**统一核心**（运行时诊断类缺口）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`（常量除零编译期拒绝 + 运行期 IR 守卫 + `SID_DIV_FAIL=12`）
  - `tools/stage0/qlm_native.py`（常量除零编译期拒绝 + `gen_bin` 运行期守卫 + `__div0_fail` + 用户函数 arity 检查）
  - `bootstrap/parser/qlm_parse.qma`（6 处少传 `ks` 修正）
  - `tests/qlmc_test.py`（6 条新判据：常量除零 / arity / 运行期除零）
  - `docs/08-handoff.md` §5.4（登记 s52_rtelf 时间敏感 flake）
- **未改 VERSION/`qlm_cli.py`**：按 Lead 约定由合并方统一 bump。

## 一、`10 / 0` 从"静默崩"改成"响亮 fail-fast"（两侧）

### 改前

| | 行为 |
|---|---|
| stage-0 | 硬件 `idiv` → PE `0xC0000094` / ELF SIGFPE，**零输出** |
| qlmc | 同上（`_emit_ir` 的 `_cqo`+`_idiv` 无任何检查） |

### 改后（三层）

1. **字面量常量除零 → 编译期拒绝**（两侧）：
   - qlmc：`_lower_expr` 的 E_BIN 用 `_node_const_zero` 判断右操作数（含 `-0`）；
   - stage-0：`arith` 入口判断除数是否为 `("imm", 0)`。
   - 消息体两侧逐字节一致：`integer division by zero`
     （CLI 前缀各自保留：`qlmc: ` / `[qlm] 编译错误：` —— 强行统一前缀会制造新分叉）。
2. **优化器能看见的常量除零 → 编译期拒绝**（qlmc `_fold_bin`）：
   字面量之外的"常量传播后才变成 0"的 `x / 0`，只要 x/y 都被折成常量就走这里。
   stage-0 的常量折叠在 `arith` 内完成，同一入口已拦。
3. **运行期除零 → 诊断 + `exit(1)`**（两侧）：
   - qlmc：在 lowering 发 `OP_JCMP je` 守卫 + `_bounds_fail_ir(SID_DIV_FAIL)`；
     **不碰 `_emit_ir`**（贴 416 槽，v3.91/v4.256 的教训），并抽 `_lower_divmod`
     独立函数保护 `_lower_expr` 帧。
   - stage-0：`arith` 里 `fn.emit("jz", ...)` + 新运行库 `__div0_fail`
     （照 `__bounds_fail`：写 stderr + exit 1）。
   - 两侧消息：`quelmara: integer division by zero (fail-fast)`。
   - `%` 与 `/` 同路径。
   - 常量非零除数走强度削减/魔数路径，不加守卫；运行期除数的守卫是
     `cmp`+`jz` 两条指令。
   - **只对整数除法**：`f64` 的 `/` 是 IEEE 除法（`1.0/0.0` → `inf`），
     绝不能套整数零守卫。**首版就踩过**：无条件加守卫后 `s21_f64` 的
     `to_int(b / 3.0)` 出现 4→3 的静默错值（f64 vreg 被整数比较强制进 GPR，
     类型标记被破坏）；`qlmc_test` 差分当场抓到。修复 = 按 lowering 后的
     `vty` 判 `TY_F64` 跳过，编译期常量检查同样跳过 f64。

### 一个**有意保留的两侧差异**（诚实记录）

`let z = 0; a / z` 这种"常量传播后才变 0"的除数：
- **qlmc**：优化器（`_fold_bin`）能看到两个常量 → **编译期拒绝**（`qlmc: integer division by zero`，
  rc=2 类编译错误）；
- **stage-0**：原生后端没有常量传播，`z` 是普通 vreg → 编得过，**运行期守卫**打消息 + exit(1)。

两者都 fail-fast、都安全，只是"发现时机"不同。Lead 明确要求 qlmc 在能折出来时抓
（"这比只抓字面量更有价值"），并同意 stage-0 **不要为此改优化器**。本差异已在此登记，
不视为需要消除的分叉（静态诊断能力更强的一侧可以先拒）。

## 二、stage-0 用户函数实参个数检查（补齐 v4.267）

qlmc 在 v4.267 有内建 arity 门禁 + 用户函数实参检查；stage-0 一直没有用户函数检查
（`add(1,2,3)` 静默忽略多余实参、`add(1)` 缺的传 0）。本版在
`qlm_native.py::lower_call` 的用户函数分支加上与 qlmc **同一条消息**：

```
函数 add 需要 2 个实参，给了 4 个
```

**预扫结果**：全仓 632 个 `.qma` 里只有 **6 处**会红，全部在
`bootstrap/parser/qlm_parse.qma`（5 处 `parse_brace` + 1 处 `parse_unary`
少传第 4 个实参 `ks`）；std/tests/examples/bench 零处。已机械修复（补传 `ks`），
`tests/parsediff.py` 修复后 PASS=354 FAIL=0。

> **教训（Lead 要求记一句）**：`qlm_parse.qma` 少传第 4 个实参 `ks` 而从未被发现 ——
> 说明 qlmc 的 arity 检查（v4.267）**只覆盖产品链路**，而 `bootstrap/parser/`
> 这个门禁脚本用的解析器**一直没被它检查过**。
> **"检查加了但覆盖不到自己"** 是这次发现的形状。

## 三、验证

| 项 | 结果 |
|---|---|
| 冷编（`QLM_NO_CACHE=1`，最终版） | **RC=0 / 299.22 s / 536 MB / md5 `6e459b27f58394bdf46452f5e39b9446`** |
| 冷编次数 | 本版共 **4 次**（首版含 f64 误伤回归 ×2 次定位修复，见 §三b；每次都在 pgrep 空窗口后启动） |
| `qlmc_test --qlmc qlmc_v307d` | **PASS=288 FAIL=0**（282 基线 + 6 条 v4.307 新判据；77.37 s） |
| 新判据明细 | 常量除零 `/`、`%` 两侧编译期拒绝且消息体一致；用户函数 arity extra/missing 两侧消息体一致；运行期除零 `/`、`%` 两侧 rc=1 + 同一条 stderr —— **6/6 PASS** |
| stderr 扫描（127 CASES） | **127 SAME / 0 STDERR-DIFF / 0 BEHAVIOR-DIFF** |
| `bootstrap --strict` | **PASS**：[0] 301.4 s 冷编、[1] 6.9 s（1,074,688 B）、**[2] 97/97 组逐字节一致**（1 组平台跳过）、[2.5] rc=2、**[3] 不动点 8.6 s PASS**（总 332.68 s） |
| `qlmc_coverage` | **70/70 PASS**（304.88 s） |
| `parallel_j4_gate --runs 60` | **PASS 60/60** |
| selfhost 全编（102 个） | **101/102**；唯一失败 `s50_syscall`（PE 按设计拒绝 syscall） |
| 快速文本门禁 | `check_cases --strict`、`check_names`、`check_origin`、`check_static_words`、`check_builtin_arity`、`check_op_names` **全 PASS**；`check_docs` 仅剩**预期的版本号同源红**（v4.307 目录 vs VERSION 4.301，合并时 bump 即绿） |
| `tests/parsediff.py`（恢复 parser 缺失实参后） | **PASS=354 FAIL=0** |

### bench（quelmara，min of 10，两轮交替，ms）

| 基准 | 改动前（合并版 `1867cdc1…`） | 改动后（`6e459b27…`） | 结论 |
|---|---|---|---|
| b12_gcd（30M 次 `%` 变量除数） | 7040.6 / 7043.7 | 7037.3 / 7041.3 | **0%** |
| b38_prime（`n % d` 变量除数） | 17.3 / 17.3 | 18.1 / 18.1 | **+4.6%（<5% 阈值）**，守卫 2 条指令/idiv 的真实开销 |
| b39_hash_open（`% cap`） | 21.0 / 21.8 | 23.0 / 20.3 | **两轮方向不一致**（±6% 噪声），无稳定退化 |
| b43_gcd_lcm | 217.7 / 218.0 | 217.7 / 218.1 | 0% |
| b57_pow_mod | 166.2 / 166.3 | 166.1 / 166.2 | 0% |

> **判定**：**没有稳定 >5% 的退化**（最大 b38 +4.6% 且低于阈值；b39 的 ±6% 是
> 两轮方向相反的噪声，本机 VBS 噪声大、以同表横向比较为准）。
> `/`/`%` 的运行期守卫是 `test`+`jz` 两条指令；34M 次变量取模的 b12_gcd
>（idiv 主导）测不到差异，符合预期。

## 三b、开发过程中抓到并修掉的两个**自伤回归**（都记进方法教训）

### 1) f64 的 `/` 被整数守卫误伤（`s21_f64` 4→3）

首版把零守卫无条件套在 **所有** `/` 上：f64 除法的两个 vreg 被整数比较
（`OP_JCMP`）强制进 GPR，类型标记被破坏 → `to_int(b / 3.0)` 出静默错值。
**修复**：按 lowering 后的 `vty` 判 `TY_F64` 跳过守卫；常量除零检查同样跳过 f64
（`1.0/0.0` 是 IEEE `inf`，不是错误）。

### 2) **vreg 分配顺序是隐式契约**（同一个 `s21_f64`，第二次回归）

为了"先求值再决定是否守卫"，首版把 E_BIN 的 `let d = _vnew(fc)` 从**求值前**
挪到了**求值后**。这只对 `/`/`%` 有逻辑意义，但 `d` 的分配位置变化让**整程序
的 vreg 编号整体位移**，触发了既有寄存器分配器在特定编号下对
"两个 f64 结构体字段相加"的潜伏缺陷（`v.x + v.y` 从 4 变 3）。

**修复**：**恢复原有 vreg 分配顺序**（`d` 先分配、再求值 r/l），守卫只在
整数 div/mod 分支生效。

> **教训**：给任意表达式加降低逻辑时，**不能改变无关表达式的 vreg 编号
> 顺序**。这与 v4.287（use 计数配对）、v4.296（活跃区间起点跟随定义点）
> 是同一类"看起来无关、实际是全局契约"的坑。
> 判据：`qlmc_test` 的 `s21_f64` 一红就立刻暴露 —— **差分门禁的价值就在这**。
>
> **已按要求单独立项**：这条潜伏缺陷**只是被绕开、没有被修掉**，已登记进
> `docs/07-gaps.md` **§7.64**（最小可观察形态、触发条件、定位线索、
> "无法稳定构造最小复现"的诚实判定）。任何未来改变 vreg 编号顺序的改动
> 都必须跑 `qlmc_test` 看 `s21_f64` 是否仍为 4。

## 四、已知未做

- **空指针静默 SIGSEGV**（`mem_load64(0,0)` 两侧都 page fault）—— 与除零同属
  "运行时诊断"类，本版未做，登记待办（Lead 已记录）。
- `INT64_MIN / -1` 仍会 #DE（硬件溢出异常）：优化器注释里已登记，本版只收
  除零这一条；同类但不同根因，留独立一版。

## 五、合并到主线时发现的两个 mainline 侧问题（记录）

### 5.1 v4.306 的 Darwin 门禁在主线丢失过一次

`v4.306`（`76d046f`）在 `tools/stage0/qlm_cli.py` 里加了 16 行
`--target native` 的 Darwin fail-fast，但主线后续合并只带进了后续 docs 提交
（`ec32554` 6 行）、**漏了 fix 提交的 16 行**，而 `tests/qlmc_test.py` 的门禁测试还在。

> **发现方式**：合并后跑**纯主线门禁**，`qlmc_test` 有 2 条红（stage-0 Darwin
> 应拒绝却 rc=0 且留产物），`grep` 关键符号才发现实现不在主线。
>
> **教训**：`v4.306` 的 Darwin 门禁在主线丢失过一次（合并时只带了后续 docs 提交、
> 漏了 fix 提交），靠"纯主线跑 `qlmc_test` 有 2 条红"才被发现。
> **合并后必须跑一次纯主线门禁，不能只看分支上的绿。**
>
> 本版已按 `76d046f` 原文恢复（`368da86`），恢复后 sim 实测 rc=1、诊断含
> `--target native`/`ELF`/`macOS`、无产物。

### 5.2 `bootstrap --strict [3]` 的 `-j` 依赖（既有缺陷，非本版）

`[3]` 原来拿 `-j auto` 编出的 stage-2 比 `-j1` 编出的 stage-3 —— 两侧本来就该不同
（v4.305 §4.2 已定性：`-j` 依赖、差 5 字节 r8↔r9），所以 `[3]` 从建立起
**就没真正验证过不动点**。本版按 Lead 决定：

- **`bootstrap_test.py` 的 stage-2 也改用 `-j 1`**（`bootstrap_test.py` 注释写清了
  "这不是修好了 -j 依赖，而是让 [3] 先变得有意义"）；
- `-j` 依赖本身**单独立项**：`07-gaps §7.65`（含本次的独立复验证据链）；
- 修好后应加一条更强断言：**`-j auto` 产物 == `-j1` 产物**。

### 5.3 2026-12-13 windows CI 的 `[FAIL] qlmc 差分失败` 的真实身份（**不是** stderr 判据）

CI run `49087225350`（windows job）报了两条红：

```
[9b] stage-1 编译器（qlmc，子集 S2）差分
[FAIL] qlmc 差分失败： 输出逐字节相同（12 字节, rc=0）
[FAIL] 自举五级链失败：FAIL：不动点  ...
```

第一眼像"stdout+rc 相同、只有 stderr 不同 ⇒ v4.300 的 stderr 判据抓到东西"。
**逐行核对后不是**：

1. `run_win_tests.py::test_qlmc` 当时只把 qlmc_test stdout 的**最后 500 字节**贴出来；
   这段 tail 恰好从一条 PASS 行中间开始（`...: 与 stage-0 输出逐字节相同（12 字节, rc=0）`），
   而**真实失败行在更前面、被截掉了**。日志里的 `PASS=291 FAIL=2` 才是全貌。
2. 用**纯主线树**（`68cca51`）+ **纯主线冷编编译器**（`1a02079b…`）在本机复跑
   `qlmc_test`：**正好 `PASS=291 FAIL=2`**，两条 FAIL 是：
   ```
   [FAIL] stage-0 Darwin --target native 应明确拒绝：...
   [FAIL] stage-0 Darwin --target native 被拒绝后仍留下了产物 —— 必须不产出
   ```
   ⇒ 与 CI 的两条红**逐条对上**，就是 §5.1 那条"v4.306 门禁实现被主线弄丢"，
   **与 stderr 判据无关**。
3. 本版已修：`368da86` 恢复门禁；`run_win_tests.py::test_qlmc` 失败时**优先打印
   qlmc_test 的 `[FAIL]` 行与 `PASS=` 汇总**（没有 FAIL 行才退回 tail），下次不会再
   靠 tail 猜。

> **结论**：v4.300 的 stderr 判据**还没有在真实 CI 上抓到过东西**（这次不是它）；
> 但盲区仍然存在、判据仍然必要 —— 它第一次真正抓到的会是一条"stdout+rc 相同、
> 只有诊断不同"的分叉，届时本节的误读不会再发生（失败清单现在直接给 `[FAIL]` 行）。
