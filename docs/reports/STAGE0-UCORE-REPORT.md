# stage-0 统一核心 S1 交付：普通 `for` 整数归约自动提升为 parfor

> 工作树 `wt-stage0`，分支 `stage0auto`，基于 master `c2810c2`。
> 提交：`f97d7da`（实现）、`5c6767e`（差分门禁脚本）。
> 未改 `VERSION`（5.54.0）、未 push、未动其它工作树、未改 qlmc 侧任何文件。
> 证据日志：`/tmp/s0/UCORE-S1-EVIDENCE.log`（可复跑：`/tmp/s0/run_evidence.sh`）。

## 0. 先纠正一条环境事实（否则判据会假绿）

任务书说“`/tmp/sub_c.exe` 已含 S1，可直接对照”。**实测不成立**：

```text
$ /tmp/sub_c.exe dump tests/unified_core/ordinary.qma   # 基线编译器
fns      : 1        # ordinary 没有被提升（含 S1 时应为 2：多一个 worker）
$ /tmp/s0/qlmc_ref dump tests/unified_core/ordinary.qma  # 用基线编本树 qlmc 源码
fns      : 2
```

`/tmp/sub_c.exe` 是 docs/reports/S1-REPORT.md 里那台**未含 S1 的基线编译器**；qlmc 的 S1
只存在于 `bootstrap/qlmc/qlmc.qma` 源码中。正确做法（与 S1-REPORT 一致）：

```bash
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s0/qlmc_ref
```

本次判据全部用这台**含 S1 的 qlmc ELF**（md5 `e95f1c1c…`，1,486,480 B）做对照。
`tools/dev/check_ucore_parity.py` 内置了这条 preflight：给 `--qlmc /tmp/sub_c.exe`
会直接以退出码 2 拒绝，并打印上面的复现命令；缺省自动冷编参照编译器（约 6 s）。

## 1. 改法（全部在 stage-0 Python 侧；qlmc 零改动）

### 1.1 判定：`tools/stage0/qlm.py`

与 qlmc 的 `_pure_index` / `_auto_reduction` / `AUTO_MIN_SPAN` 逐条同口径，
只做**语法字面量**判定（不依赖类型推断，宁可漏提升、不许错提升）：

| 位置 | 内容 |
|---|---|
| `qlm.py:8571` `_strip_line_marker` | 兼容 `--dbg-info` 钩子给每条语句追加的 `("__line__", n)`，避免调试模式把形状判错 |
| `qlm.py:8592` `AUTO_MIN_SPAN = 1048576` | 与 qlmc 同值（2^20） |
| `qlm.py:8597` `auto_pure_index(e, iv)` | 只接受 iv / 整数字面量 / `+ - * & \| ^` 的递归组合；bool 不算整数字面量 |
| `qlm.py:8613` `auto_reduction_candidate(prev, cur)` | `let` 必须 mut 且**无类型标注**；初值/上下界必须整数字面量；`lo>=0`、`hi>=lo`、`hi-lo>=2^20`；acc 与 iv 不同名；体必须**单条** `acc = acc + <纯 i 表达式>`；显式 `reduce v` 不提升 |

### 1.2 降级：`tools/stage0/qlm_native.py`（复用既有 parfor 路径，不新造 AST）

| 位置 | 内容 |
|---|---|
| `block()` @6936 | 记同块内**紧邻上一条语句**，对应 qlmc `_block` 里的 `_auto_reduction(p, prev, …)` 位置；命中时不再走 `stmt`，改走既有 `lower_parfor` |
| `_auto_parfor_enabled()` @7160 | 与 qlmc 同一条闸：`arch == "x86_64"` 且 `not is_serial()`（`[core] multicore=false` / `threads=1`）。arm64 后端共用同一 `lower_and_optimize`，在这里被 `arch` 挡住 |
| `_lower_auto_reduction()` @7171 | 命中后按 `lower_parfor(var, ("imm",lo), ("imm",hi), body, …, auto=True)` 降级；`QLM_AUTO_PARFOR_LOG=1` 打印提升/跳过原因 |
| `lower_parfor()` @7251 | 新增 `auto=False` 参数；`auto=True` 时接受 `acc = acc + expr`（worker 里 acc 是本地累加器，与显式 `acc += expr` 等价）。**显式 parfor 路径一字未改**（`want="+="` 默认） |

**为什么提升后逐位相同**：worker 用独立累加器从 0 起累加、写共享 out 槽
（每线程一个槽），父线程逐线程 `env[acc] += out[t]` —— 分块和加回用户原有的
`let mut acc = 7`，与 qlmc `_make_reduction` 合成的 worker + 父侧 `OP_ADD` 同构。
形状只允许 iv / 字面量 / `+ - * & | ^`，每一项独立，模 2^64 下加法可交换/结合。
单核模式下**根本不提升**（与 qlmc `--serial` 一致：不合成 worker），产物与改前
逐字节相同；显式 parfor 的单核降级行为不变。

## 2. 判据逐条实测

### a. ordinary：stage-0 native vs qlmc elf，stdout+rc 逐位相同

```text
$ python3 tools/dev/check_ucore_parity.py --qlmc /tmp/s0/qlmc_ref --workdir /tmp/s0/final
case       s0_rc qlmc_rc stdout  clones(s0/qlmc)  expect  result
ordinary       0       0   SAME            24/23      >0  PASS
```

stdout 两侧都是 `2666664666667000007`，rc=0；20 连跑结果不一致 0 次。

### b. 线程确实起来；单核模式 0 clone

`strace -f -e trace=clone,clone3`（第一批 clone 的 flags 是 stage-0 parfor 的
`CLONE_VM|CLONE_FILES|SIGCHLD`，即 raw clone worker，不是 libc pthread）：

```text
default  ordinary: clones=24 stdout=[2666664666667000007]
default  explicit: clones=26 stdout=[2666664666667000007]
default  spawn:    clones=1  stdout=[144]
default  effect:   clones=0  stdout=[1000000|2666664666667000007]
default  small:    clones=0  stdout=[499503]

ordinary 单核（[core] multicore=false）: clones=0 stdout=[2666664666667000007]
threads=1 同：clones=0，stdout 相同
单核产物与改前 c2810c2 串行产物逐字节：SAME（4473 B）
arm64 产物与改前逐字节：SAME（--target arm64 不提升，日志：arch=aarch64 跳过）
```

### c. effect / small：0 clone，stdout 与 qlmc 相同

见上表与差分门禁；提升日志对两者命中行数均为 0（effect 体有 `if+print` 不是
单条；small 的 span=1000 < 2^20）。

### d. explicit / spawn 行为不变

改前（c2810c2 完整树）与改后原生/PE 产物逐字节：

```text
explicit.s0/exe  SAME      spawn.s0/exe  SAME
effect.s0/exe    SAME      small.s0/exe  SAME
ordinary.s0/exe  DIFF      ← 唯一有意的差异（自动提升）
```

### e. `tools/dev/check_ucore_parity.py`：PASS/FAIL 表，可复跑

对 `tests/unified_core/{ordinary,explicit,spawn,effect,small}.qma` 跑 stage-0
native 与 qlmc elf，比较 stdout+rc，同时数 clone；另加单核模式一张表
（`[core] multicore=false`，0 clone + stdout 与 qlmc 相同）。

```text
== 摘要 ==
PASS：0 个失败；产物目录 /tmp/s0/final
```

10/10 PASS。用法：

```bash
python3 tools/dev/check_ucore_parity.py                 # 自动冷编 qlmc 参照
python3 tools/dev/check_ucore_parity.py --qlmc /tmp/s0/qlmc_ref
python3 tools/dev/check_ucore_parity.py --no-strace     # 只对 stdout+rc
```

## 3. 回归

| 项 | 结果 |
|---|---|
| `tests/run_native_tests.sh`（cfix2 后，当前口径） | **169 项 PASS / 0 FAIL**（UCORE 交付时为 166 项 PASS / 3 FAIL；3 条红已由 cfix2 清零，证据 `docs/reports/STAGE0-CFIX-REPORT.md` §4.2） |
| 同脚本改前基线（`git archive c2810c2` 完整树复跑，历史） | **166 项 PASS / 3 FAIL，红项完全相同** |
| 3 条历史红项（已修） | `t10 双后端不一致`、`C 后端 game_loop`、`C 后端 prime_parallel`；根因是 C 后端 `qlm.py:8152 gen_parfor` 仍按 5 元解包 `for`（S2 把它扩成 7 元）——`ValueError: too many values to unpack (expected 5, got 7)`，与自动提升无关（已在基线直接复现）。**已修**：cfix2 `6bd30e6` 改为按位置取 `s[1]..s[4]`，三条转绿、整脚本 169/0（见 `docs/reports/STAGE0-CFIX-REPORT.md`） |
| `tools/dev/check_static_words.py` | rc=0 |
| `tools/dev/check_type_annot.py` | rc=0 |
| `tools/dev/check_return_ty.py` | rc=0 |
| `tools/dev/check_cases.py --strict --max-gap 108` | rc=0（棘轮 PASS；UCORE 时 108；v5.56 补登 `a64_str2int` 后仍 108，见 `docs/reports/CHORE-REPORT.md`） |
| `tools/dev/check_bad.py --stage0-only` | rc=0（97/97 负向用例仍按预期编不过） |
| `examples/fib.qma --target native` | rc=0，输出 `75025` |
| 全仓夹具形状扫描（std/tools/dsl/benchmarks/examples/tests，590 个 `.qma`） | 命中自动提升形状的只有 `tests/unified_core/ordinary.qma`；`bootstrap/qlmc/qlmc.qma` 扫描命中 0（编译器源码不自噬） |

## 4. 未做到 / 边界（如实）

1. **`/tmp/sub_c.exe` 不含 S1**：已按 S1-REPORT 的方法冷编参照编译器；脚本内置
   preflight 防假绿。参照编译器由**本工作树**源码编出（与 stage-0 同 commit）。
2. **stage-0 没有 `--serial` CLI**：等价开关是 `Quelmara.toml [core] multicore=false`
   或 `threads=1`。自动提升按 `is_serial()` **不提升**（产物与改前逐字节相同），
   与 qlmc `--serial` 同口径。
3. **`--target arm64` 不提升**：已实测（产物与改前逐字节相同、日志 `arch=aarch64`）。
   A64 产品构建仍受既有第二道闸限制，不在本轮范围。
4. **`--target win` 会提升**（x86_64 同 arch，qlmc 侧也提升 PE：qlmc 编 ordinary
   `--target win` 的 dump fns=2）。ordinary 的 win 产物与改前 DIFF，wine 下
   stage-0 与 qlmc 的 stdout 都是 `2666664666667000007`；`--dbg-info` 路径也抽测
   通过（形状判定已剥掉 `("__line__", n)` 尾元素）。但没有跑全量 win 回归（只抽测）。
5. **`@simd for` 不提升**：stage-0 AST 是 `("annot", …)` 包装，判定只看裸
   `("for", …)`；qlmc 解析期可能提升该形状。不在验收夹具内，且两者 stdout 相同；
   如需完全同文需要另改 `annot` 路径（本轮未做）。
6. **C 后端不参与**：自动提升只在原生/PE 共用的 `Lower` 里；C99 转译后端。
   `qlm.transpile` 本轮未改，其 `gen_parfor` 的 7 元解包 bug 当时未修（不是本轮范围）；
   cfix2 已修（`6bd30e6`，见 `docs/reports/STAGE0-CFIX-REPORT.md`），本报告 §3 的 3 条红随之转绿。
7. **未跑 `tests/qlmc_test.py` / gate_all 全量**：前者是 qlmc PE 侧门禁（与本轮
   stage-0 无关且需 wine 长跑）；本轮用 `run_native_tests.sh` + 5 个 dev check
   + 逐字节对照覆盖。增量缓存（`--incr`）未专项测：`qlm_cache`/`compiler_fingerprint`
   覆盖 `tools/stage0/*.py` 全内容哈希，本改动会自动使旧档案/缓存失效。

## 5. 复现命令

```bash
cd /root/Quelmara/wt-stage0

# 1) 参照编译器（含 S1）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s0/qlmc_ref
chmod +x /tmp/s0/qlmc_ref

# 2) 差分门禁（stdout+rc + clone + 单核）
python3 tools/dev/check_ucore_parity.py --qlmc /tmp/s0/qlmc_ref

# 3) 手动 strace
python3 tools/stage0/qlm_cli.py build tests/unified_core/ordinary.qma \
    --target native -o /tmp/s0/ord --no-cache
strace -f -e trace=clone,clone3 -o /tmp/s0/ord.trace /tmp/s0/ord
grep -cE '(^| )clone3?\(' /tmp/s0/ord.trace        # >0

QLM_AUTO_PARFOR_LOG=1 python3 tools/stage0/qlm_cli.py build \
    tests/unified_core/ordinary.qma --target native -o /tmp/s0/ord2 --no-cache
# [auto-parfor] line 3: `acc` 提升为 parfor（i in 0..2000000 span=2000000，workers=24）

# 4) 单核（0 clone）
mkdir -p /tmp/s0/single && cp tests/unified_core/ordinary.qma /tmp/s0/single/
printf '[core]\nmulticore = false\nthreads = 0\n' > /tmp/s0/single/Quelmara.toml
python3 tools/stage0/qlm_cli.py build /tmp/s0/single/ordinary.qma \
    --target native -o /tmp/s0/single/ord --no-cache

# 5) 全套回归
bash tests/run_native_tests.sh
```
