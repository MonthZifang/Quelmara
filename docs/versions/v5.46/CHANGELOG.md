# v5.46 — 修 CI 一个**从 v5.28 就存在**的随机红：`elf_diff` 缺时间戳归一化

- 日期：2026-12-14

## 一、缺陷

v5.42 发现：**B009 的时间戳归一化只加在 `diff_sweep` / `qlmc_test` 的 stdout 判据里，`elf_diff` 没有。**

**但真相比这更严重** —— 本版实测：

> **`log_streams`（v5.28 起已在 CASES，CI 的 `elfdiff` job 一直在跑它）
> 在旧判据下同样随机红 —— 6 次里 2 PASS / 4 FAIL。**
>
> **基线那次"逐字节一致"是运气；`bl7` 的"12/12 elf_diff 一致"也是运气。**

**⇒ 这个缺陷不是"新发现"，是 CI 上已经存在了 18 个版本的随机红。**

## 二、先搞清 `elf_diff` 到底比什么

> `judge_run(name, rca, outa, rcb, outb)` 里的 `outa/outb` 来自
> `run_exe()` → `subprocess.run([path])` 的 **`r.stdout`**；
> **`judge_build` 只检查产物存在，从不读产物字节。**
>
> **⇒ 它比的是"产物跑出来的输出"，可以归一化。**
> （两侧目标是 native vs elf，**产物字节本来就不可能相等**，"比产物字节"这个设计根本不成立。）

**`bl7` 说的"裸字节比较"字面容易误读，但结论一致：该接归一化。**

## 三、修法

**归一化接在 `tests/elf_diff.py` 的 `judge_run`（唯一判定点）**：
- `from qlm_stdout_norm import compare_stdout` —— **与 `diff_sweep:109`、`qlmc_test:45` 同一份表，没有新写**
- 三态：`same` → PASS（原消息不变）；`ts_same` → PASS 并标 **"stdout 仅 ISO 时间戳不同（归一化后一致）"**；`diff` 或 rc 不同 → FAIL
- **rc 仍严格比较，时间戳不豁免 rc**

> **"没有新写一份归一化表"很重要** —— 那正是 v4.279 的教训（两份转义表）。

## 四、自测 7 → 11 条，钉住两个方向

| 用例 | 期望 |
|---|---|
| 仅 ISO 时间戳不同（`.617` vs `.813`） | **PASS** |
| **普通数字 `1\n` vs `2\n`** | **FAIL**（不被抹） |
| 时间戳不同 + 正文 `out-line`→`err-line` | **FAIL** |
| 时间戳不同但 **rc 不同** | **FAIL** |

**另跑 `qlm_stdout_norm.py --self-test`：PASS=9 FAIL=0**（未改动，复用它自己的证明）。

## 五、`t62_pool_log`：从"硬币"变成"稳定"

| 判据 | 10 次结果 |
|---|---|
| **旧裸字节判据** | **6 PASS / 4 FAIL** ← **随机红的实证** |
| **新判据** | **10/10 PASS**（5 次 `same` + 5 次 `ts_same`，`diff`=0）|

**真实输出（145 B 两侧）**：
```
[NET] 2026-12-14T02:03:00.627+00:00 conn accepted id=7 user=quelmara
[NET] 2026-12-14T02:03:00.851+00:00 conn accepted id=7 user=quelmara
```
归一化后 `<TIMESTAMP> conn accepted id=7 user=quelmara` 完全一致，
**`id=7` / `user=quelmara` / `ok t62_pool_log` 一个字节没动。**

**四格加固**：`diff_sweep` ×5 次，PE OK / ELF OK / 横向 same；
**PE 与 ELF 两侧 stderr 均 0 字节**（所以 `qlmc_test` 的 `compare_diag` 判据也是 same）。

## 六、`elf_diff` 全量（200 例）：**逐例判定完全相同**

| | 结果 |
|---|---|
| 改前 | `PASS=195 SKIP=4 FAIL=1`（`s22_f64print`，既有能力缺口）|
| 改后 | `PASS=195 SKIP=4 FAIL=1`，**逐例判定与改前完全相同**（case-level diff 为空）|
| CI 口径 `--allow-known-red` | **PASS=195 SKIP=4 KNOWN-RED=1 FAIL=0，exit 0** |
| 分布 | **194 例 `逐字节一致` + 1 例 `ts_same`**（`log_streams`）|

**用的是同一个二进制**（拷 `wt-a641b/build/base/qlmc.exe`，`a8ec02d` 源）⇒ **delta 可归因**。

## 七、✅ 它还更正了一条会误导下一个人的注释

> `tests/qlmc_test.py` 里 `bl7` 留的 t62 注释写的是
> **"elf_diff 不做归一化故不登记"** —— 现在这个前提**已经失效**，
> **留着会让下一个智能体照抄错误结论。**

**只改注释、未注册 t62**（按范围）。

**⇒ 这是"注释过期会误导人"的第 N 次** —— 而这次是**同一天内造出来的过期注释**。

## 八、验收

| 判据 | 结果 |
|---|---|
| `elf_diff` 自测 | **11/11** |
| `qlm_stdout_norm` 自测 | **9/9** |
| `elf_diff` 全量 | **逐例判定与改前完全相同** |
| 文本门禁（13 项） | **全 rc=0** |
| `check_cases --self-test` | 51/51 |
| `backlog_status --self-test` | 8/8 |

**`backlog_gen.py --check` 红（B-diff 200 vs 143）是既有红** —— 已在主树同 commit 复现，与本次无关。

## 九、建议的下一步（它没越界做）

> **把 `("t62_pool_log", "tests/t62_pool_log.qma")` 登记进 `CASES`，B160 置 ✅。**
> 理由已写进 `qlmc_test.py:859-868` 注释，附实测数据。

**我认同** —— 10/10 稳定 + 四格 ×5 全 OK，已经够格注册。
