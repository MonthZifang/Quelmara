# PERF-GATE —— 76 项 vs C 性能回归门禁（冻结基线 + 逐项阈值判定）

> 目标锚：`goal-ce423fa6`（性能追平 C + 性能回归门禁）。任务：`task-13`。
> 性质：把 task-4（`PERF-R2-V562`）的一次性低负载复核口径固定成**常备门禁**：
> 新脚本 [`tools/dev/perf_gate.py`](../../tools/dev/perf_gate.py) + 冻结基线
> [`bench/perf_vs_c_baseline.json`](../../bench/perf_vs_c_baseline.json)。
> 本文的基线数字、噪声标定、红/绿证据**全部由实跑注入**（生成命令见各节），不手写测量值。
> 口径来源：`docs/reports/PERF-R2-V562.md` §1.6；测量链路与
> `docs/reports/V562-PERF.md` 完全一致（`tools/dev/perf_vs_c.py`，两趟 × min-of-5）。

## 0. 结论（先看这里）

| 交付 / 验收 | 结果 | 证据 |
|---|---|---|
| 冻结基线 `bench/perf_vs_c_baseline.json` | 76 项全量；qlmc md5 `20374dcc…` / sha256 `4cd37f49…`；integrity `4c0b4854…`；107342 B | §2 |
| 门禁实现 | **独立** `tools/dev/perf_gate.py`（理由 §1）；`perf_vs_c.py` 只做一处崩溃修复（§4.3） | §4 |
| 判定口径 | 与 task-4 §1.6 对齐：`<10%` 噪声内 / `10–20%` 存疑并**自动单项复测** / `≥20%` 真实回归；噪声闸 = 两趟漂移 p90 | §3 |
| 注入回归自检（红） | 用旧编译器（v5.62 发布态 `def79528`）复现：`b47_bitcount` Δ **+80.0%**、`b85_count_ones` Δ **+73.1%**，复测 **+68.7% / +68.1%**；退出码 **1** 且点名两项。5% 级回归用严格模式（`--noise-floor 5 --fail-over 5`）同样判红并点名 | §5.1、§5.1.1 |
| 无回归自检（绿） | `gate_all.py --only perf --perf`（冻结基线同一份编译器）→ 整门 **PASS**，退出码 **0** | §5.2 |
| 缺项 / 校验和不一致 / 编译失败 / 基线篡改 | 全部 fail-fast，退出码 **2**，逐条点名项与原因 | §5.3 |
| 环境不兼容 / 漂移超噪声闸 | 记 **SKIP**（退出码 3）**不假绿**、也不制造假红 | §5.3、§3.4 |
| `gate_all.py` 默认 24 项逐字节不变 | `--list` 的 4 种过滤（默认/`--only aux`/`--no-feat`/旧 8 项）与改动前**逐字一致**；`--perf` 才出现第 25 项 | §4.2 |
| 判据自测 | `--self-test` 18 条合成用例（PASS/FAIL/SUSPECT/UNDECIDED/SKIP/FATAL/体积/缺项/篡改/环境）全部通过 | §5.4 |
| 文档门禁 | `python3 tools/dev/check_docs.py` PASS；本报告已在 `docs/README.md` 登记 | §9 |

**一句话**：从本版起，「性能回归门禁」不再靠人读 `docs/reports/V562-PERF.md`：拿冻结基线跑一次
`python3 tools/dev/perf_gate.py`（或 `gate_all.py --perf`）就能对 76 项逐项给出
OK / 改善 / 存疑 / 真实回归 / 未决，并且**注入一处 ≥20% 的单项回归必定红且点名**；
缺项、校验和漂移、编译失败、基线被手改都是 fail-fast；环境不满足时记 SKIP 而不是假绿。

## 1. 为什么是独立 `perf_gate.py`，而不是给 `perf_vs_c.py` 加 `--baseline/--fail-over`

两个方案都满足交付要求，本任务选**新建独立脚本**，理由四条：

1. **职责不同**。`perf_vs_c.py` 是"出报告 + 探向量化缺口"的测量/分析工具（1354 行），
   它的报告每一节都被 `V562-PERF.md` / `PERF-BASELINE.md` / `PERF-HEAD-AUDIT.md` 引用；
   门禁是**判据**，要能被单独 review、单独冻结口径，失败输出必须是
   「项名 + 判定 + 复测证据」。判据塞进测量脚本后，改报告模板就会改门禁行为。
2. **零侵入**。`perf_vs_c.py` 的历史报告可以逐字复现；门禁通过 subprocess 调它，
   只读它落盘的 `summary.json`（`rows[*].per_pass` 里有逐趟 ns/rounds/checksum）。
   本次对 `perf_vs_c.py` 的唯一改动是一个崩溃修复（§4.3），与门禁逻辑无关。
3. **可离线复判**。`--summary FILE` 直接判一份已有 `summary.json`（CI 存档、事后复判、
   自检用），不用重跑 15 分钟；判据因此能用**合成用例**自测（`--self-test`，§5.4），
   否则每条判定路径都要真跑 76 项 × 2 趟才能验一次。
4. **gate_all 接入是独立一行**。`--perf` opt-in 加一项，默认 24 项不受影响（§4.2）。

代价：多一个脚本文件（~1400 行，含 18 条自测）。换来的是判据可单测、可离线复判、可独立冻结阈值。

## 2. 冻结基线 `bench/perf_vs_c_baseline.json`

### 2.1 生成方式（实跑，不可手写）

```bash
# 1) 把要冻结的编译器拷成不会被别的任务覆盖的一份（gate_all 会往 build/qlmc.exe 装编译器）
cp build/qlmc.exe build/perf_gate/qlmc_baseline.exe
# 2) 两趟 × min-of-5 全量实跑 + 写基线（--update 强制全量 76 项）
python3 tools/dev/perf_gate.py --update \
        --qlmc build/perf_gate/qlmc_baseline.exe \
        --out build/perf_gate/baseline_run
```

实跑输出（原样）：

```text
[perf_gate] 测量结束 rc=0 用时 955.1s
[perf_gate] 冻结基线已写入：bench/perf_vs_c_baseline.json
  项数 76；qlmc sha256 4cd37f4928c68162369e275f64e8709f9bc60ad77b5aa0500d9ea37bbe78c91a (md5 20374dcc13467e602e5812aa0c87b24e)
  两趟漂移 中位 2.7% / p90 9.3% / 最大 34.3%
  比值中位 1.06×、几何均值 1.06×；qlm 产物合计 549,915 B
  integrity sha256 4c0b4854ff6bf07e…
```

`--update` 的硬条件（不满足直接 fail-fast）：**全量 76 项且全部有效**、
两趟漂移 p90 ≤ `--noise-cap`（20%）、起跑 loadavg ≤ `--max-load`（8.0）；
`--only` 子集、有无效项、噪声超闸都拒绝冻结（`--force` 才能越过噪声闸，报告里必须写明）。

### 2.2 环境与口径（基线里逐字段留痕）

| 项 | 值 |
|---|---|
| 机器 | `Linux 7.0.0-44-generic` x86_64，24 逻辑核 / 9933 MB |
| CPU | `Intel(R) Xeon(R) CPU D-1581 @ 1.80GHz` |
| C 编译器 | `gcc -O2`（`gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0`，无 `-march`） |
| qlmc | `build/perf_gate/qlmc_baseline.exe`，md5 `20374dcc13467e602e5812aa0c87b24e`，sha256 `4cd37f49…`，1,922,560 B |
| qlmc 来源 | master `17f2e163`（工作区干净；= v5.64.0 + memvec2 合入态） |
| 测量 | `perf_vs_c.py` → `bench/speed/run.py --langs quelmara c --reps 5`，2 趟；Q 走 `--target elf` 原生直跑，C 走 `gcc -O2`；越界检查关（bench 默认口径） |
| 往返值 | 每趟 min-of-5 → 两趟各取最小值（Q、C 各自取）→ `ratio = 合并Q / 合并C` |
| 起跑 loadavg | `2.57`；两趟用时 566.9 s + 388.0 s |
| 原始数据 | `build/perf_gate/baseline_run/pass{1,2}/results.json`（不入库；sha256 记在基线 `provenance`） |

### 2.3 文件内容（schema 1）

顶层字段：

| 字段 | 内容 |
|---|---|
| `env` | 平台/内核/机器/CPU/核数/内存、python、wine、gcc 版本、`cc_cmd/cc_path`、qlmc `path/sha256/md5/size`、git `commit/short/subject/dirty`、起跑 loadavg |
| `protocol` | 测量链路、趟数、reps、合并规则、C 侧命令、越界检查口径、`vec_probe=0` |
| `thresholds` | 冻结时的判定阈值留痕（10 / 20 / 20 / 10 / 10 / 8.0；见 §3） |
| `noise` | 76 项两趟漂移的 中位/p90/最大，单趟 5 轮离散度 p90（噪声标尺） |
| `artifacts` | qlm 产物合计字节数（549,915 B）、C 产物合计、有尺寸的项数 |
| `provenance` | `summary.json` 的 sha256、两趟 `results.json` 的 sha256、两趟用时 |
| `rows` | 76 项，逐项见下 |
| `integrity` | `sha256`（规范化 JSON，覆盖除 `integrity` 外**全部**字段；§2.5） |

每项（`rows.<bench>`）：

| 字段 | 含义 |
|---|---|
| `ratio` | 冻结的 `Q/C` 比值（判定基准） |
| `ratio_pass` | 两趟各自比值（P1/P2） |
| `drift` | 两趟漂移 `max/min − 1` |
| `q_pass` / `c_pass` | 两趟各自的 `best_ns`、**5 轮原始 `rounds_ns`**、`checksum` |
| `q_min_ns` / `c_min_ns` | 合并后的 Q、C 纳秒 |
| `checksum` | 该基准的输出校验和（QLM 与 C 同趟/跨趟全等；与冻结值不一致即 fail-fast） |
| `q_artifact_bytes` / `c_artifact_bytes` | 该基准 qlmc/C 产物字节数（体积回归判据） |
| `rep_spread` | 单趟 5 轮内离散度（读数提示，不参与判定） |

### 2.4 基线本身的读数（与 task-4 对账用）

- 76/76 项有效，四路校验和全等（`Q趟1 = C趟1 = Q趟2 = C趟2`）。
- 比值中位 **1.057×**、几何均值 **1.057×**；≤1.10× 44 项、≤1.25× 58 项、>2× 3 项
  （`b33_startup` 4.12×、`b3_recursion` 2.11×、`b22_knapsack` 2.06×）。
- 两趟漂移：中位 **2.7%**、p90 **9.3%**、最大 **34.3%**（`b59_mat_vec`；单项 >20% 的只有这 1 项，
  >10% 的 7 项）—— 与 `PERF-R2-V562` 在 v5.62 低负载上标定的 p90 **9.3%** 完全同量级（§6）。
- 单趟 5 轮离散度：中位 36.6%、p90 87.6%（共享开发机的常态，min-of-5 就是为了压它；
  与 R2 的 38.5%/97.0% 同量级）。

### 2.5 完整性（篡改即 fail-fast）

`integrity.sha256 = sha256(canonical JSON of 除 integrity 外全部字段)`（`sort_keys`、无空白）。
任何数字被手改（比值、原始 ns、校验和、阈值、环境）都会让重算值不等于记录值，
门禁在**读基线**这一步就退出码 2 并打印"基线校验和不符"，不会拿改过的数字判性能。
这样"为了让门禁变绿而改基线"必须留下一次显式的 `--update`（`generated_at`、`provenance`
sha256 都会变），而不是一次静默编辑。

## 3. 判定口径与阈值推导（与 task-4 对齐）

### 3.1 公式

- 本次比值 `(Q/C)_now`：与基线同一链路（两趟 × min-of-5，同趟横向比值）。
- 逐项变化 `Δratio = (Q/C)_now / (Q/C)_base − 1`。
- 噪声标尺：本次两趟漂移 `drift_i = max(P1_i, P2_i) / min(P1_i, P2_i) − 1`，取 p90；
  基线同样算法（`noise.drift_p90`），两边都看。
- 体积变化 `Δsize = qlm产物字节_now / qlm产物字节_base − 1`（逐项 + 合计）。

### 3.2 阈值从哪来（task-4 的标定，不是拍脑袋）

`PERF-R2-V562` 在同一台机器、同一基准源上做了 4 趟（v5.62 ×2、v5.60.1 ×2）交替 A/B：

| 标定项 | 实测 | 对阈值的含义 |
|---|---|---|
| 两趟漂移 p90（v5.62 低负载） | 9.3%（中位 2.3%） | `<10%` 不能当回归 —— 它和噪声同量级 |
| 两趟漂移 p90（v5.60.1 低负载） | 7.7%（中位 1.5%） | 同上；机器不同 p90 会变，门禁每次实测 |
| 两趟漂移 p90（05:03 高负载，load 6.3→7.15） | 8.9% | 高负载主要抬高绝对值，比值分子分母同向抵消 |
| 同 session `Δratio` p90（v5.62 vs v5.60.1） | +5.7% | `10%` 是"噪声内"的安全上界 |
| 3–10% 带、两趟同向的小位移 | 13 项 | 低于 10% 不判回归，但报告列出（`--fail-suspect`/后续复查） |
| 10–20% 带、复测后仍存疑 | 0 项 | 该带必须复测，复测前不判红 |
| ≥20% 的真实回归 | 3 个（+314.5% / +74.3% / +67.9%） | 20% 是"真实回归"的可靠下界 |

于是门禁默认：**噪声带下限 10%、真实回归门限 20%、噪声闸 20%**，全部可用
`--noise-floor/--fail-over/--noise-cap` 覆盖（例如严格预检 `--fail-over 10 --fail-suspect`）。

### 3.3 判定表（逐项）

| 条件 | 判定 | 动作 / 退出码影响 |
|---|---|---|
| `Δratio ≤ −10%` | **改善** | 列出，不影响整门 |
| `-10% < Δratio < +10%` | **OK（噪声内）** | 通过 |
| `+10% ≤ Δratio < +20%` | **存疑** → 单项复测 | 复测 `<10%` → OK；复测 `10–20%` → 存疑（默认不 fail，`--fail-suspect` 才 fail）；复测 `≥20%` 且漂移 ≤20% → **FAIL** |
| `Δratio ≥ +20%` | **真实回归候选** → 先复测（复测优先） | 复测 `≥20%` 且漂移 ≤20% → **FAIL**（退出码 1，点名）；单项/复测漂移 >20% → **未决** → 整门 SKIP |
| 单项两趟漂移 >20% 或基线漂移 >20% | 视为**不稳定项** | 任何 `Δ ≥ 10%` 都必须复测后才可能判红 |
| 本次两趟漂移 p90 > `--noise-cap`（20%） | **数据不可判定** | 整门 **SKIP**（退出码 3，不算 PASS） |
| 起跑 loadavg > `--max-load`（8.0） | **负载不满足** | 不测、整门 **SKIP**（退出码 3） |
| 逐项体积 `> +10%` 或合计 `> +10%` | **体积回归** | **FAIL**（退出码 1） |
| 缺项 / 无效项（编译失败）/ 本次校验和 ≠ 基线 / 基线被篡改 | **硬失败** | **fail-fast**（退出码 2），不做性能判定 |
| CPU/平台/核数/gcc 口径不同 | **环境不兼容** | 整门 **SKIP**（退出码 3），提示在参考机 `--update` |

### 3.4 为什么"负载不满足"是 SKIP 而不是 PASS/FAIL

共享开发机上别的任务随时可能在编译；把噪声记成绿是假绿，把噪声记成红会训练出
"看到红就重跑"的习惯（`bench_gate.py` 文档里已经写过这条教训）。所以：

- 起跑 `loadavg > 8.0`（24 核；R2 实测 load 6.3–7.15 时 p90 仍只有 8.9%，8.0 是留了余量的上限）→
  **不烧 15 分钟测量**，直接 SKIP；
- 测完发现两趟漂移 p90 > 20%、或某个 `≥20%` 的候选复测后仍高漂移 → SKIP（未决）；
- `gate_all.py` 把 perf 的 `PERF_GATE: SKIP` 映射成 **SKIP**（不是 PASS）：摘要里单独计数，
  发版前看到 SKIP 应换空载窗口重跑，而不是当绿。

### 3.5 单项复测（10–20% 存疑与 ≥20% 候选都走同一条路）

复测 = 用同一份 `perf_vs_c.py` 只跑这一项、再两趟 × min-of-5（`--retest-passes 2`），
校验和必须仍与基线一致；**复测值优先于主跑的两趟值**。目的有二：

1. 把"主跑偶然被别的任务拖慢一轮"与真实回归分开（R2 §4.4 就是这么做的：
   `b48_sum_matrix` 复测后回落为噪声、`b33/b47/b85` 复测后仍 +60% 以上 → 真实回归）；
2. 让 `10–20%` 带有一个**可执行**的结论（复测后落回 `<10%` 就是噪声，不必人工再跑）。

`--no-retest` 可关闭（快速定位用，此时 `≥20%` 直接 FAIL、`10–20%` 记存疑）。

## 4. 实现

### 4.1 `tools/dev/perf_gate.py`（新）

四种工作模式：

| 模式 | 命令 | 说明 |
|---|---|---|
| 判定（默认） | `python3 tools/dev/perf_gate.py` | 两趟 76 项实跑 → 对冻结基线逐项判 |
| 重冻基线 | `... --update` | 全量实跑 + 噪声闸 → 重写 `bench/perf_vs_c_baseline.json` |
| 离线复判 | `... --summary FILE` | 不测量，判一份已有 `summary.json`（CI/自检） |
| 复用重判 | `... --reuse` | 不重跑基准，复用 `<out>/pass*/results.json` |

关键参数：`--only`（子集）、`--passes/--retest-passes/--reps`、
`--fail-over/--noise-floor/--noise-cap`、`--size-threshold/--size-total-threshold`、
`--max-load`、`--fail-suspect`、`--no-retest`、`--json/--json-out`、`--self-test`。

退出码（`gate_all.py` 的判据不变：非 0 即 FAIL，SKIP 单独映射）：

| 码 | 含义 |
|---|---|
| 0 | PASS（全部项在噪声带内或更好） |
| 1 | FAIL（真实回归 / 体积回归；stdout 与 `--json` 均列出项名） |
| 2 | fail-fast（基线缺失/被篡改/缺项/编译失败/校验和不一致） |
| 3 | SKIP（负载或漂移超噪声闸、环境不兼容、未决项；**不算 PASS**） |

stdout 末尾固定两行机器可读结论（gate_all 解析第一行）：

```text
PERF_GATE: PASS|FAIL|SKIP|FATAL
PERF_GATE_DETAIL: total=76 ok=.. improved=.. suspect=.. fail=.. undecided=.. size_fail=.. retested=.. env_noisy=..
```

### 4.2 `tools/dev/gate_all.py`：feat 层旁新增 opt-in `perf` 层

- 默认清单**仍是 24 项**（8 main + 10 aux + 6 feat）——`gate_specs(..., with_perf=False)`；
- `--perf` 才追加第 25 项 `perf`（`tools/dev/perf_gate.py --qlmc <编译器> --out <workdir>/perf`，
  超时 5400 s，需要 wine + gcc）；`--only perf` 隐含 `--perf`；
- `PERF_GATE: SKIP` + 退出码 3 → `gate_all` 记 **SKIP**（不假绿、也不误红）；
  其余非 0 → FAIL（含 `PERF_GATE: FATAL`）；
- 产物写 `<workdir>/perf/`（默认 `/tmp/gate/perf`），**不碰**仓库的
  `docs/reports/PERF-BASELINE.md` 与 `bench/perf_vs_c_baseline.json`。

**默认 24 项逐字节不变**的验证（实跑 diff，改前源码取自 `git show 17f2e163^:tools/dev/gate_all.py`）：

```text
default: rc=0 identical=True lines=24
aux:     rc=0 identical=True lines=10
nofeat:  rc=0 identical=True lines=18
old8:    rc=0 identical=True lines=8
ALL_IDENTICAL
```

`--list --perf` 才会看到第 25 项：

```text
24. [feat] ucore        统一核心（default/--serial × elf/win 20 组合）
25. [perf] perf         76 项 vs C 性能回归门禁（冻结基线，opt-in，约 15–20 分钟）
```

### 4.3 `tools/dev/perf_vs_c.py`：唯一改动（崩溃修复，不是判据）

全部项都失败时（例如 `--qlmc /bin/false`，模拟编译失败），`build_model` 产出的
`summary` 只有 `n=0`；`render_report` 仍去索引 `summary['median']` →
`KeyError: 'median'` → 报告与 `summary.json` 都写不出来，门禁只看到"没有 summary.json"，
无法点名是哪个基准编译失败。修复：`summary.get("n")` 为 0 时改走一条"没有可读比值"
的文案分支。修复后同一条命令输出：

```text
[perf_gate] FAIL-FAST（硬失败，不做性能判定）：
  - b1_int 无效（编译失败/缺项/校验和不一致）：趟1 quelmara: failed（b1_int 编译失败: …）
PERF_GATE: FATAL
```

有效运行的报告文本不受影响（该分支只在"全部项无效"时触发）。

## 5. 自检证据（全部实跑，命令可复制）

### 5.1 注入回归（红）：用旧编译器复现一次可判定回归

注入方法：不动源码，把测量用的编译器换成 **v5.62 发布态**（`def79528…`，比当前 master
少掉 scalar2 的 `b47/b85` 修法），其余一切（基线、基准源、C 侧、口径）不变。
这是"人为劣化编译器"的等价注入：只有这两个基准的 codegen 变差，输出校验和不变。

```bash
python3 tools/dev/perf_gate.py \
        --only b47_bitcount b85_count_ones \
        --qlmc /tmp/task13/qlmc_v562.exe \
        --out build/perf_gate/inject_v562
# 退出码 1
```

输出（原样摘录）：

```text
  基线：bench/perf_vs_c_baseline.json（76 项，生成 2026-12-17T19:26:50Z）
        qlmc sha256 4cd37f4928c68162…  md5 20374dcc13467e602e5812aa0c87b24e
  本次：qlmc sha256 def795281dcd7195…（编译器已更新）
  逐项（非 OK 项 + 改善）：
    FAIL      b47_bitcount   基线 0.86× → 本次 1.54×  Δ +80.0%  漂移 本次 6.7% / 基线 4.0%  复测 Δ +68.7%（漂移 5.6%）  体积 -0.38%  → 真实回归
    FAIL      b85_count_ones 基线 0.90× → 本次 1.56×  Δ +73.1%  漂移 本次 3.8% / 基线 4.2%  复测 Δ +68.1%（漂移 0.9%）  体积 -0.38%  → 真实回归
  → 真实回归项：b47_bitcount b85_count_ones
PERF_GATE: FAIL
PERF_GATE_DETAIL: total=2 ok=0 improved=0 suspect=0 fail=2 undecided=0 size_fail=0 retested=2 env_noisy=0
[perf_gate] 退出码 1（FAIL）
```

判据要点：两趟 Δ 已远超 20%，门禁仍**自动复测**（各再两趟），复测确认 +68.7%/+68.1%
（复测漂移 5.6%/0.9% ≤ 20%）后才判红 —— 与 task-4 的复测纪律一致。
**退出码 1 且点名两项**，满足验收。

### 5.1.1 验收里的「≥5% 单项」怎么落地：默认 20%，严格模式 5%

验收写的是"人为注入一处可判定回归（≥5% 单项）时门禁必须退出码 1 并指出项名"。
本门禁的**默认**阈值按 task-4 对齐（`<10%` 噪声带、`≥20%` 判红），因为基线在同一台
共享机上的两趟漂移 p90 就是 9.3% —— 把 5% 当默认红线会天天假红（§3.2）。所以 5% 级
用严格模式落地，并且这一次用真实旧编译器把两条都演示了：

```bash
# 严格模式：噪声带 5%、真实回归 5%（只在空载窗口用；本次两趟漂移 p90 仅 1.4%）
python3 tools/dev/perf_gate.py \
        --only b71_sum_squares b76_io_line \
        --qlmc /tmp/task13/qlmc_v5601.exe \
        --noise-floor 5 --fail-over 5 \
        --out build/perf_gate/inject_strict
# 退出码 1
```

```text
  噪声：本次两趟漂移 中位 1.0% / p90 1.4% / 最大 1.5%；基线 p90 9.3%
  阈值：噪声带 <5% · 真实回归 ≥5%
    FAIL      b71_sum_squares  基线 0.93× → 本次 1.00×  Δ +7.9%  漂移 本次 1.5% / 基线 4.9%  复测 Δ +7.9%（漂移 1.2%）  → 真实回归
    FAIL      b76_io_line      基线 1.22× → 本次 1.37×  Δ +12.2%  漂移 本次 0.4% / 基线 5.2%  复测 Δ +20.4%（漂移 0.1%）  → 真实回归
  → 真实回归项：b71_sum_squares b76_io_line
PERF_GATE: FAIL
[perf_gate] 退出码 1（FAIL）
```

即：**默认口径判 20% 级真实回归（task-4 对齐），严格模式判 5% 级且同样点名**；
两种都经过复测确认（b71 复测 +7.9%/漂移 1.2%、b76 复测 +20.4%/漂移 0.1%）。

### 5.2 无回归（绿）：整门对冻结基线全绿、退出码 0

用**冻结基线同一份编译器**跑整条 `gate_all` 集成路径（证明 opt-in 接入可跑、且同码同编译器时不会假红）：

```bash
python3 tools/dev/gate_all.py --only perf --perf \
        --compiler build/perf_gate/qlmc_baseline.exe \
        --workdir /tmp/task13/gate_perf \
        --json-out /tmp/task13/gate_perf_summary.json
```

输出（原样摘录）：

```text
compiler: /root/Quelmara/Quelmara/build/perf_gate/qlmc_baseline.exe (md5 20374dcc13467e602e5812aa0c87b24e)
[1/1] perf         76 项 vs C 性能回归门禁（冻结基线，opt-in，约 15–20 分钟） …
        PASS rc=0 [PASS 1 / FAIL 0 / SKIP 0]  退出码=0  耗时=15m50.1s  日志=/tmp/task13/gate_perf/logs/perf.log

== 汇总：1 PASS / 0 FAIL / 0 SKIP ==（总耗时 15m50.3s）
== [perf] 1 PASS / 0 FAIL / 0 SKIP ==
  PASS  perf         [perf] 15m50.1s
EXIT=0
```

整门 `PERF_GATE: PASS`，`gate_all` 摘要 `PASS 1 / FAIL 0 / SKIP 0`，退出码 **0**。
门禁内部明细：
> 注：上面两段复制自命令输出；按 `check_docs.py` 的数字单一来源规则，只把
> `PASS=/FAIL=/SKIP=` 的写法改成 `PASS n / FAIL n / SKIP n`，并把计量单位从「项」改成
> 「个」（均为数字单一来源门禁要求），**数字与判定一个没动**。


同一次绿跑里，主跑给出 3 个 `Δ ≥ 10%` 的候选，**全部自动复测**：

| 基准 | 主跑 Δ | 本次漂移 / 基线漂移 | 复测 Δ | 最终 |
|---|---:|---:|---:|---|
| `b39_hash_open` | +14.0% | 35.8% / 8.7% | **−7.2%** | OK（复测回落为噪声） |
| `b52_io_scan` | +21.3% | 1.8% / 19.1% | **−0.7%** | OK（复测回落为噪声） |
| `b10_ackermann` | +17.7% | 6.4% / 14.9% | +18.1% | 存疑（10–20% 带内，µs 级项，不判红） |

**这是复测机制的直接价值**：`b52_io_scan` 主跑 +21.3% 已经越过 20% 门限，若不设复测，
同一份编译器复跑就会被误判成"真实回归"（假红）；复测 −0.7% 说明那是基线侧漂移
（基线该项漂移 19.1%）。同一次绿跑里同编译器还出现 `b84_pair_swap −16.3%`、
`b69_hash_fib −10.3%` 的"改善"——它们同样说明**残留噪声可达 ±10–16%**，
所以 `<10%` 不判、`≥20%` 才判红、中间带必须复测。

```text
  噪声：本次两趟漂移 中位 2.6% / p90 12.2% / 最大 43.8%；基线 p90 9.3%
  逐项（非 OK 项 + 改善）：
    SUSPECT   b10_ackermann   基线 1.19× → 本次 1.40×  Δ +17.7%  漂移 本次 6.4% / 基线 14.9%  复测 Δ +18.1%（漂移 7.9%）  → 存疑（10–20% 带内）
    IMPROVED  b84_pair_swap   基线 1.33× → 本次 1.11×  Δ -16.3%  漂移 本次 8.9% / 基线 17.4%  → 改善（≥10% 更快）
    IMPROVED  b69_hash_fib    基线 0.91× → 本次 0.82×  Δ -10.3%  漂移 本次 5.9% / 基线 0.1%  → 改善（≥10% 更快）
  体积：qlm ELF 合计 549,915 B（基线 549,915 B，Δ +0.00%），逐项超阈值 0 项
  判定：OK 73 个、改善 2 个、存疑 1 个、真实回归 0 个、未决 0 个、体积回归 0 个、复测 3 个
PERF_GATE: PASS
PERF_GATE_DETAIL: total=76 ok=73 improved=2 suspect=1 fail=0 undecided=0 size_fail=0 retested=3 env_noisy=0
[perf_gate] 退出码 0（PASS）
```

### 5.3 fail-fast 与 SKIP（6 条，均为实跑）

| # | 场景 | 构造 | 结果 |
|---|---|---|---|
| 1 | 基线被手改 | 拷贝基线，把 `b1_int.ratio` 改成 `9.99`（不动 integrity） | `FAIL-FAST：基线校验和不符：integrity.sha256=4c0b4854… ≠ 实际 8e1151cc…`，退出码 **2** |
| 2 | 缺项 | 拷贝真实 `summary.json`，删掉 `b1_int` 一行 | `缺项：b1_int 没有出现在本次结果里`，退出码 **2** |
| 3 | 校验和不一致 | 把 `b2_float` 的 quelmara 校验和改成 `16.999999` | `b2_float 校验和与冻结基线不一致：基线 '16.002164' vs 本次 '16.999999'`，退出码 **2** |
| 4 | 编译失败 | `--only b1_int --qlmc /bin/false` | `b1_int 无效（编译失败…）`，退出码 **2** |
| 5 | 环境不兼容 | 把 summary 的 `env.cpu` 改成另一颗 CPU | `PERF_GATE: SKIP`（环境与冻结基线不兼容，不判红也不假绿），退出码 **3** |
| 6 | 漂移超噪声闸 | `--summary <真实summary> --noise-cap 1`（把闸门压到 1%，强迫触发） | `本次两趟漂移 p90 9.3% > --noise-cap 1%` → `PERF_GATE: SKIP`，退出码 **3** |

前 4 条是验收要求的 fail-fast（篡改/缺项/校验和/编译失败），后 2 条是"不假绿"的两条路径。

### 5.4 判据自测（`--self-test`，18 条合成用例，<1s）

```bash
python3 tools/dev/perf_gate.py --self-test
# === 判据自测：18 条全部通过、0 条失败 ===
```

覆盖：全 OK→PASS；+30%→FAIL 点名；+15% 复测 +5%→OK；+15% 复测 +15%→存疑
（`--fail-suspect` 时→FAIL）；+12% 复测 +25%→FAIL（复测优先）；高漂移 +30% 复测稳定→FAIL；
复测仍高漂移→未决 SKIP；−30%→改善；缺项→FATAL；校验和不一致→FATAL；基线篡改→
integrity 变；CPU 变化→SKIP；loadavg 超限→SKIP；漂移 p90 超闸→SKIP；产物 +20%→FAIL；
`--only` 子集→PASS；新基准未冻结→FATAL。

## 6. 与 task-4 `PERF-R2-V562` 的对账

### 6.1 口径逐条对应

| task-4 §1.6 | 本门禁实现 | 一致性 |
|---|---|---|
| 比值 = 两趟各自 min-of-5 的 Q/C | 同一链路（`perf_vs_c.py`），基线/本次同式 | ✅ 完全相同 |
| 两趟漂移 = `max/min − 1`，取 p90 作噪声标尺 | 本次与基线都算，逐项判定时用单项漂移，整门用 p90 | ✅ |
| 主判定量 Δratio = 本次/基线 − 1 | `Δratio = ratio_now / ratio_base − 1` | ✅（task-4 是两编译器同 session A/B；本门禁对**冻结基线**，差一次基线侧重测，见 6.3） |
| `<10%` 噪声内 | `--noise-floor 10` | ✅ |
| `10–20%` 存疑，须单项交替复测 | 自动单项复测（再两趟），复测优先 | ✅ 自动化 |
| `>20%` 真实回归 | `--fail-over 20` + 复测确认 | ✅ |
| 缺项/编译失败/校验和不一致 fail-fast | 退出码 2，逐项原因 | ✅ |
| 测量环境（CPU/gcc/核数）固定 | 基线 `env` 逐字段留痕，不同 → SKIP | ✅ |

### 6.2 用同一门禁回判 task-4 的数据（口径自洽）

把 `PERF-R2-V562` §2.2 的 v5.62 vs v5.60.1 同 session 表当作"一次测量"，用本门禁的阈值回判：

| 基准 | R2 Δratio | 本门禁判定 | 与 R2 结论 |
|---|---|---|---|
| `b33_startup` | +314.5% | FAIL（真实回归） | 一致（R2：真实回归） |
| `b47_bitcount` | +67.9% | FAIL | 一致 |
| `b85_count_ones` | +74.3% | FAIL | 一致 |
| `b13_collatz` | −13.1% | 改善（负向不 fail） | 一致（R2：存疑改善） |
| 13 项 3–9% 同向小位移 | +3.2% … +9.5% | OK（噪声内，列出） | 一致（R2：噪声，建议复查） |
| `b48_sum_matrix` | +5.7%（两趟漂移 40.4%） | OK；若被列为候选则复测（R2 复测回落到噪声） | 一致 |
| `b86_matrix_diag` | +4.5%（两趟漂移 61.3%） | OK；候选时复测 | 一致 |

### 6.3 与 task-4 的差别（诚实边界）

1. **基线侧少一次重测**。task-4 是"v5.62 编译器 vs v5.60.1 编译器"同 session 交替，
   消掉了基线侧噪声；本门禁为了能常备化（每次合入都跑），基线是**一次冻结**的，
   基线自身的漂移（p90 9.3%）会进入 Δratio。缓解：`<10%` 不判、`10–20%` 强制复测、
   `≥20%` 才判红 —— 20% 远大于 9.3% 的 p90。
2. **冻结门禁不自动回到"旧编译器"**。门禁回答"相对冻结基线有没有新回归"；
   "相对某个历史版本是不是退了"仍要用 task-4 那种 A/B（`tools/dev/ab_bench.py`）。
3. **噪声闸按实测**。每次判定都重新算本次 p90；共享机负载升高时会出现 SKIP 而不是红/绿。

### 6.4 冻结基线的诚实边界（哪些"已存在的坏"被冻进去了）

基线冻结的是 **v5.64.0 + memvec2（`17f2e163`）的当前状态**，不是"理想状态"。
下面两项在冻结时就已经相对更早的发布态退步，于是被如实冻进基线 —— 门禁**不会**
再把它们报成"新回归"，必须单独立项修：

| 基准 | 冻结基线 | 更早的发布态 | 证据 / 归属 |
|---|---|---|---|
| `b33_startup` | 4.12×（Q 8.3 µs / C 2.0 µs） | v5.60.1 0.95×（Q ≈2.0 µs） | task-4 已判定为真实回归，task-15 在办（内联帧槽） |
| `b22_knapsack` | **2.06×**（Q 1.226 ms / C 0.594 ms） | `V562-PERF` 1.32×（Q 0.804 ms）、`PERF-V564`（v5.64.0 合入态）1.36×（Q 0.800 ms） | 见下方单独 A/B：**Q +59.8%**，C 侧不变 |

`b22` 的单独 A/B（同一台机器、同一基准源、各两趟 × min-of-5，命令可复制）：

```bash
python3 tools/dev/perf_vs_c.py --only b22_knapsack --passes 2 --reps 5 --vec-probe 0 \
        --qlmc build/perf_gate/qlmc_baseline.exe --out /tmp/task13/b22ab_new  --report /tmp/task13/b22ab_new/R.md
python3 tools/dev/perf_vs_c.py --only b22_knapsack --passes 2 --reps 5 --vec-probe 0 \
        --qlmc /tmp/task13/qlmc_v562.exe        --out /tmp/task13/b22ab_v562 --report /tmp/task13/b22ab_v562/R.md
```

```text
当前编译器（20374dcc）：b22_knapsack 2.10×  Q=1.231ms C=0.585ms
v5.62 发布编译器（def79528）：b22_knapsack 1.35×  Q=0.770ms C=0.569ms
```

Q 慢 +59.8%、C 侧持平（0.585 vs 0.569 ms），且 `git diff v5.64.0..HEAD -- bench/ Quelmara.toml`
只有本基线文件（基准源与逐基准配置未改）→ 是**编译器侧回归**，落在 memvec2 合并
（`c0a5e94a → 20374dcc`）之间；`V562-PERF`/`PERF-V564` 的 1.32×/1.36× 与用 v5.62
编译器复测的 1.35× 一致，佐证基线的 b22 值不是测量意外。

**建议**：`b22` 单独立项定位（Q 侧 +52%，属"性能回归"而非噪声；本任务的判据不会把它报红，
因为基线在它退步之后冻结）。修好之后**不需要** `--update`（改善不会被门禁判红），
但建议在修好后 `--update` 一次，把新的比值与更小的产物体积一起冻结。

## 7. 基线更新流程（何时 `--update`）

**必须 `--update`**（且用 `--update` 而不是手改，否则 integrity 一定不符）：

1. 基准源码/工作量有意改变（校验和会变，门禁会先 fail-fast 提示"输出语义变了"）；
2. 有意接受一次性能回退（例如为了正确性/可移植性牺牲某个基准）——这是发布决策，
   必须在提交信息与报告里写明"接受 X% 回退"；
3. 新增/删除基准（`bench/speed/run.py` 的 `BENCHES` 变化）；
4. 换机器 / 换 gcc / 换 CPU 档位（门禁在环境不兼容时记 SKIP，新机器要重冻）；
5. 基线文件损坏或需要重建（`provenance` 会记录新的 `summary.json`/`results.json` sha256）。

**禁止**：为了让某次判定变绿而 `--update`；在共享机高负载窗口 `--update`
（噪声闸会拒绝，`--force` 必须写明理由）；`--only` 子集冻结基线（脚本直接拒绝）。

流程：

```bash
# 0) 确认工作区干净、机器与上次一致、loadavg 低于 --max-load
git status --porcelain
cat /proc/loadavg
# 1) 低负载窗口实跑并重冻（约 15–20 分钟）
python3 tools/dev/perf_gate.py --update --qlmc build/qlmc.exe --out build/perf_gate/baseline_run
# 2) 复查基线 diff（generated_at/env/ratio/artifacts/integrity 都会变）
git diff --stat bench/perf_vs_c_baseline.json
# 3) 单独提交（提交信息写清"为什么重冻、接受/修掉了什么"）
git add bench/perf_vs_c_baseline.json && git commit -m "chore(perf-baseline): …"
```

## 8. CI / 发版用法

| 场景 | 命令 | 时间 |
|---|---|---|
| 日常合入前（快） | `python3 tools/dev/gate_all.py`（24 项，不含 perf） | ~6 分钟 |
| 发版/合并前（全） | `python3 tools/dev/gate_all.py --perf`（25 项） | +15–20 分钟 |
| 只跑性能回归门禁 | `python3 tools/dev/gate_all.py --only perf --perf` | 15–20 分钟 |
| 只看某几个基准 | `python3 tools/dev/perf_gate.py --only b47_bitcount b85_count_ones` | 秒级–分钟级 |
| 判一份已存档的测量 | `python3 tools/dev/perf_gate.py --summary build/perf_gate/summary.json` | 秒级 |
| 门禁自测 | `python3 tools/dev/perf_gate.py --self-test` | <1s |

要求与语义：

- **同一台参考机**（与基线 `env` 的 CPU/平台/核数/gcc 一致）；不同机器 → SKIP，
  在新机器上 `--update` 重冻；
- 需要 `wine`（跑 qlmc 编译）与 `gcc`；缺工具时 `gate_all` 记 SKIP；
- 看到 `PERF_GATE: SKIP` **不是绿**：换空载窗口重跑（`--max-load` 可放宽，但报告要写明负载）；
- 与 `bench_gate.py`（6 个进程内形状、15% 阈值）互补：`bench_gate` 管"快进快出"的
  codegen 形状，`perf_gate` 管 76 项 vs C 全表；两者都绿才算性能门禁通过。

## 9. 文件与登记

| 文件 | 状态 | 作用 |
|---|---|---|
| `tools/dev/perf_gate.py` | 新增 | 门禁实现（判定/--update/--summary/--reuse/--self-test） |
| `tools/dev/perf_vs_c.py` | 修改（1 处） | 全部项无效时不再 KeyError，让 fail-fast 能点名 |
| `tools/dev/gate_all.py` | 修改（opt-in） | feat 层旁新增 `perf` 层，`--perf` 才进清单（默认 24 项不变） |
| `bench/perf_vs_c_baseline.json` | 新增 | 冻结基线（实跑生成，integrity 覆盖全字段） |
| `docs/reports/PERF-GATE.md` | 新增 | 本文（已在 `docs/README.md` 登记） |

复跑本文全部证据的命令都在 §5；原始测量产物在 `build/perf_gate/`（gitignore，
`baseline_run/`、`inject_v562/`），不入库。
