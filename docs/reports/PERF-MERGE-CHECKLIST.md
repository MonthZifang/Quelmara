# PERF-MERGE-CHECKLIST —— 合入前的性能判定清单（命令 + 判据 + 常见假红）

> 适用：任何改动 `bootstrap/qlmc/qlmc.qma`（中端 IR pass、分配器、发射器、内联）
> 的提交，在合入前必须按本清单逐条跑完并留下证据。
> 依据：`SCALAR3-WIP-NOTE.md`（混合 WIP 崩的教训）与 `PERF-R3-OPTIMIZE.md`（本轮四条
> 路径全部被自己的数字否决）。

## 0. 一句话原则

**一次只上一件事；四条腿（自举不动点 / 全量测试 / A/B 无回归 / 门禁不红）缺一不提交；
<5% 的差异一律当噪声。**

---

## 1. 前置：清空窗口

```bash
uptime            # 1 分钟 loadavg 必须 < 4（门禁硬闸是 8，但 >4 会打出假红/假绿）
pgrep -fa 'perf_gate|ab_bench|run.py|qlmc.exe'   # 确认没有别人的测量/编译在跑
```

- **判据**：`loadavg < 4` 且无他人 bench 进程。
- **常见假红**：别的 agent 正在跑门禁/自举 → 两趟漂移 p90 冲过 20%，
  门禁可能报 `env_noisy` 或把 10–20% 的噪声判成 SUSPECT。**换窗口重跑，不要 `--force`。**

---

## 2. 四条腿（缺一不可）

### 腿 1：自举不动点

```bash
timeout 2400 wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe
timeout 2400 wine build/s1.exe  build bootstrap/qlmc/qlmc.qma --target win -o build/s2.exe
timeout 2400 wine build/s2.exe  build bootstrap/qlmc/qlmc.qma --target win -o build/s3.exe
md5sum build/s1.exe build/s2.exe build/s3.exe
```

- **判据**：`s1 == s2 == s3`（三者 md5 相同），且三次编译退出码都是 0。
- **注意**：`s1`（种子编译器）与 `s2` **可以不同** —— 那是"新优化第一次进入编译器"
  的正常现象；**必须相同的是 s2 与 s3**。
- **常见假红**：
  - 产物大小突然变成 5 万字节级（如 `50,688 B`）→ 那是**静默错产物**，不是布局问题，
    查 `_opt` 之后新造 vreg 的分配（见 `ALLOC-INFRA-REPORT.md`）。
  - s2 能编、s3 栈溢出 → 优化在**更大源码**下才触发，是**真缺陷**，立刻回退二分。

### 腿 2：全量测试

```bash
timeout 3600 python3 tests/qlmc_test.py --qlmc build/qlmc.exe 2>&1 | tail -20
```

- **判据**：**889 通过 / 0 失败**（基线口径）。数量变化也要解释（新增夹具另算）。
- 涉及内联/RET 改写时，**额外确认这两块全绿**：
  ```bash
  grep -nE "RET0|INLINE-CAP" tests/qlmc_test.py     # 看判据定义
  ```
  `--no-rec-inline` / 自递归展开的改动必须让 `RET0`（尾调用返回 0 的改写）与
  `INLINE-CAP`（内联预算上限）两块保持全绿。
- 涉及 ELF/PE 一致性的改动，加跑：
  ```bash
  python3 tests/elf_diff.py     # 判据：355/355（351 通过 / 4 SKIP / 0 KNOWN-RED）
  ```
- **常见假红**：并发跑两条 `qlmc_test` → wine 抢 CPU 导致某些用例超时；
  串行重跑即可确认。

### 腿 3：A/B 同轮对拍（含哨兵）

```bash
python3 tools/dev/ab_bench.py --compiler build/qlmc.exe --compiler build/s1.exe \
    --only <目标项…> b37_swap --reps 9 --c
```

- **判据**：
  1. **每一项校验和一致**（`checksum ok = yes`）。不一致 → 语义变了，时间数字作废；
  2. **没有任何一项 B/A > 1.05**（回退 > 5%）—— 包括 `b37_swap` 哨兵；
  3. 目标项 B/A < 0.95 才算"有改善"；0.95–1.05 之间**按噪声读**。
- **`b37_swap` 为什么是哨兵**：它是本项目历史上被布局/内联改动误伤最灵敏的项
  （v5.67.x 的 `_opt_chain_into_var` 让它的内层 +74% 真回归）。它一旦 >1.05，
  说明改动的影响面超出预期。
- **常见假红**：
  - 单项第一次 >1.05、第二次翻负 → 是噪声。**看到 5% 量级必须复核一轮**
    （`PERF-R3-OPTIMIZE.md` §3.1 有实例：b89 +6.1% → −4.4%）。
  - `ab_bench` 缓存按"编译器 mtime+size"失效；同名覆盖重建时若 mtime 没变会读到旧产物
    → 用 `--no-cache` 或换输出名。

### 腿 4：门禁（不回归）

```bash
python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe --json-out /tmp/perf3/gate.json \
    > /tmp/perf3/gate.log 2>&1
grep -E "PERF_GATE|判定：" /tmp/perf3/gate.log
```

- **判据**：`PERF_GATE: PASS`（退出码 0），且 `fail=0`、`size_fail=0`、`env_noisy=0`。
- **SUSPECT 可以有**（10–20% 带内），但必须在报告里点名并解释方向；
  **一次出现新的 SUSPECT 就要复核一轮**（`--only <该项>` 单独跑 3 次看分布）。
- **常见假红**：
  - 编译器身份变了（sha256 与基线不同）→ **正常**，门禁只打印「编译器已更新」，
    **不 SKIP、也不需要重冻**。只有 CPU/核数/gcc/平台口径不同才 SKIP；
  - `b86_matrix_diag`（20 µs 级）与 `b52_io_scan`/`b10_ackermann`（µs 级）天然高漂移 →
    用 `perf_selfcontrol` 定档（`noisy-item` 就不作判据）；
  - 起跑 loadavg > 4 → 换窗口，**不要 `--force`**。

---

## 3. 单项小基准优化额外要求

- **先定档再优化**：`python3 tools/dev/perf_selfcontrol.py --runs 3 --only <项>`。
  判定 `noise-dominated` / `noisy-item` 的项**不能**用来验收优化（b86 实测 spread 13.35%）。
- **要有绝对值证据**，不能只看 A/B 比值：给 `min-of-5` 的目标项 Q 侧耗时（ms）
  与 C 侧耗时，连同 Q/C 比值一起进报告。
- **要有回退开关**：新 pass / 新分配规则一律留 `--no-<name>`（`SW_TARGET` 的一个 bit，
  只读于编译期、不进产物），并验证"传它时产物与改动前**逐字节相同**"：
  ```bash
  wine build/qlmc.exe build <bench>.qma -o a.exe --target elf … --no-<name>
  wine build/qlmc_old.exe build <bench>.qma -o b.exe --target elf …
  cmp a.exe b.exe && echo "回退路径干净"
  ```
- **不要改基准源码**来迁就编译器（`SCALAR3` 记录里批判过的"基准源码层补偿"）。

---

## 4. 提交前自检表

| # | 项 | 命令/证据 | 判据 |
|---|---|---|---|
| 1 | 窗口干净 | `uptime` | loadavg < 4 |
| 2 | 自举不动点 | 三次 `wine … build bootstrap/qlmc/qlmc.qma` | `s1==s2==s3` |
| 3 | 全量测试 | `tests/qlmc_test.py` | 889/0 |
| 4 | ELF 一致性（涉及代码生成时） | `tests/elf_diff.py` | 355/355 |
| 5 | A/B 含哨兵 | `ab_bench --reps 9 … b37_swap` | 校验和全一致、无 >5% 回退 |
| 6 | 门禁 | `perf_gate.py --qlmc build/qlmc.exe` | PASS / fail=0 / size_fail=0 |
| 7 | 回退开关 | `--no-<name>` vs 旧编译器 | 产物逐字节相同 |
| 8 | 基准源码未改 | `git diff --stat bench/` | 空 |
| 9 | 版本文件未改 | `git diff --stat VERSION RELEASE.md CHANGELOG*` | 空 |
| 10 | 文档登记 | `python3 tools/dev/check_docs.py` | PASS |
| 11 | 报告写入 | `docs/reports/PERF-R3-*.md` | 数字全部来自实跑 + 原始日志路径 |

---

## 5. 数字纪律（本轮踩到的坑）

1. **<5% 一律噪声**：共享机上 min-of-9 复现不出 5% 量级差异。
2. **单轮否定、单轮肯定都不可靠**：本轮 b89 一次 +6.1%、一次 −4.4%。
3. **零命中 ≠ 无害**：`_opt_copy_zero` 在 78 项上 IR 逐项不变（零命中），
   但它仍会改变 `_opt` 的扫描次数与部分函数的布局 —— 没有收益就不该承担任何风险。
4. **自举通过 ≠ 可以合**：`_opt_copy_zero`（`e7a438fe`）与
   `IL_REC_SITES_TOTAL=2`（`7be77e64`）**两个实验版都能自举不动点**，
   否决它们的只有性能数字与收益为零。正确性门槛是必要条件，不是充分条件。
5. **改内联相关逻辑前**先读 `tests/qlmc_test.py` 的 `RET0` 与 `INLINE-CAP` 两块判据，
   跑完必须两块全绿（v5.60 M20 的单层自递归内联带来过 b3 +22%/b77 +23% 的收益，
   关掉它是净亏 —— 本轮实测 b89 关掉后 **+73%**）。

---

## 6. 立项前先算预期命中率（本轮最大的教训）

本轮四条优化路径里，**两条是"动手之后才发现零命中/负收益"**（`_opt_copy_zero` 在 78 项
语料上 IR 逐项不变；砍二层展开让 b89 慢 24%）。这些都能在**动手前 10 分钟**用脚本排除。
把下面三步作为任何优化立项的**前置门**：

### 6.1 三条硬规则

1. **先写"预期命中形状 + 预期 IR 条数变化"，再动手。**
   例：`_opt_copy_zero` 的立项句应该是"预期在 b23/b88 命中 ≥5 处，b23 IR 308→≤300"。
   如果写不出可证伪的预期，说明形状还没确认 —— 先用 `irdump` + grep 数一遍出现次数。
2. **「自举通过 + 门禁 PASS」只证明正确性，不证明收益。**
   本轮 `_opt_copy_zero`（`e7a438fe`）与 `IL_REC_SITES_TOTAL=2`（`7be77e64`）
   **两个实验版都能自举不动点、bench 全部可编可跑**，否决它们的只有性能数字。
   四条腿里"自举/全量测试"是**必要条件**，收益必须由 A/B + IR 级指标单独证明。
3. **噪声项（`b86_matrix_diag` / `b84_pair_swap` / `b42_matrix_transpose`）只能看
   IR 级指标或 `perf_selfcontrol` 定档，不能看单次 ms。**
   b86 自对拍 spread 13.35%、b84 两趟漂移 15.3%、b42 历史漂移 10–17%。
   对这类项的正确证据是"IR 条数下降 / 帧访存次数下降 / 指令条数下降"，
   或 selfcontrol 判定 `separable` 后的大样本分布。

### 6.2 立项前的三步脚本化检查

```bash
# ① 形状真的存在吗？（零命中的最直接排除）
wine build/qlmc.exe irdump bench/speed/quelmara/<bench>.qma <fn> | grep -cE '<目标形态>'
#    预期：>= 立项句里写的出现次数。为 0 ⇒ 立刻停手，不要写 pass。

# ② IR 级指标是否有可下降空间？（作为收益主判据，不依赖 ms）
for f in bench/speed/quelmara/*.qma; do
  wine build/qlmc.exe irdump "$f" | head -1
done > /tmp/ir_before.txt     # 记录每个函数的 ir= / vregs= / frame=
#    改完再跑一遍 → 逐函数对比 IR 条数与 frame 字节数

# ③ 噪声项先定档，再决定要不要碰
python3 tools/dev/perf_selfcontrol.py --runs 3 --only <项>
#    判 noisy-item / noise-dominated ⇒ 该项不得作为收益判据
```

### 6.3 本轮的反面教材（写下来防重犯）

| 立项方向 | 动手前若做的检查 | 会得到的结论 |
|---|---|---|
| `ADD d = a + 0` 拷贝转发 | ① `grep -c 'ADD .* b=0'` 在 78 项 IR 上 | **0 处命中** → 不用写 pass |
| 砍掉二层自递归展开 | ② 先测 `--no-rec-inline` 已显示内联是收益 | 展开深度必然同向 → 不该砍 |
| b86 微秒项优化 | ③ selfcontrol 定档 | `spread 13.35%` → 不作判据 |
