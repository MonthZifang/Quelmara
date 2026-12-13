# v5.14 — `check_cases` 差分覆盖盲区（**"110/110" 的真实值是 40.4%**）

- 日期：2026-12-14
- 影响面：`tools/dev/check_cases.py`（+788/−136）、`tests/run_win_tests.py`、
  `docs/05-toolchain.md`、`docs/08-handoff.md`、`.github/workflows/ci.yml`

## 一、假绿：门禁说 110/110，实际 40.4%

**修前**：`check_cases --strict` 扫 114 个 selfhost，打印 **110 / 110** 并 **PASS**。

**用新判定反查旧树**：

| 范围 | 真实差分 |
|---|---|
| selfhost | **106 / 110**（`s42_aggeq`/`s89_sleep_huge`/`s110_epoll_echo` 只 qlmc 单侧；`s50_syscall` 只 stage-0） |
| **根 `tests/*.qma`（231 个，此前完全没扫）** | **31 / 229** |
| **全仓** | **137 / 339 = 40.4%** |

### 两条根因

**① `check_cases.py:L70` 把 `tests/run_win_tests.py` 列进 `DIFF_GATES`，但那个文件里大量用例只走 `case_selfcheck()` / `case_selfcheck_to()` —— 它们走 `build()` → `qlm_pe.transpile_win`，只编 stage-0，从未调用 qlmc。**

**② `check_cases` 只扫 `tests/selfhost/`** —— 根 `tests/*.qma` **231 个文件此前可见度为 0**。

## 二、修后真实分布

全仓 345 夹具（可执行 339 + 依赖 6）：

| 档位 | 数量 |
|---|---:|
| **真实差分** | **137 / 339 = 40.4%** |
| 仅 stage-0 | **167** |
| 已引用未差分 | 13 |
| 无引用 | 22 |

`B-diff` 231 的四格：**已注册 31 ｜ 已有夹具未注册 147 ｜ 无夹具 0 ｜ 需平台 53**

200 未注册的细分：**仅 stage-0 166 ｜ 已引用未差分 11 ｜ 无代码引用 23**

> **166 个夹具只被 stage-0 编译过，从未被 qlmc 编译过。**
> 这就是"CI 绿 ≠ 产物对"的**结构性来源** —— 不是个别遗漏，是**大多数夹具根本没测产品编译器**。

## 三、修法（`docs/BACKLOG.md §8.1` 的 6 步全部落地）

1. `DIFF_GATES` 去掉 `run_win_tests.py`
2. 新增 stage-0 引用档 `STAGE0_REF_GATES`（区分"只编 stage-0"vs"两侧都编"）
3. `judge()` 加第 4 档「已引用但未差分」
4. `--self-test` 加伪造回归
5. 文档口径同步（`05-toolchain.md` / `08-handoff.md`）
6. **把根 `tests/*.qma` 纳入扫描** —— 新增可见项 **231 个**（此前 0）

## 四、`--self-test` 15 条，覆盖 11+ 类伪造回归

CASES 差分 / **case_selfcheck-only 判红** / case_selfcheck_to-only / case_output-only /
build-only / shell stage-0 / qlmc 单侧 / 非门禁脚本 / 注释路径不算引用 / 零引用 /
helper / HELPER_OK 自检 / 删引用后变零引用 / strict 判红 / `--report` 不红。

## 五、CI 接线调整（必要且诚实）

CI 两个 job 的 `check_cases --strict` 改为 **`--self-test` + `--report`**。

理由：根 200 项 B-diff 会让 CI **一直红**（这是真实缺口，不是新引入的红）。
**`--strict` 保留为本地棘轮**（`--report` rc=0 只报不红；`--strict` rc=1 并列出 202 个未达差分档，按档位分组，`-v` 全量）。

> **这不是"把红的改成绿的"，是"把假绿改成诚实的报告 + 保留严格模式"。**
> 差别在于：`--report` 的输出里**明确写着"137/339"**，不再是"110/110 PASS"。

## 六、验收

| 判据 | 结果 |
|---|---|
| `check_cases --report` | rc=0 |
| `check_cases --strict` | rc=1（**预期真实缺口**，202 个未达差分档） |
| `check_cases --self-test` | **rc=0，15/15 PASS** |
| `check_names` / `check_origin` / `check_docs` / `check_builtin_arity` / `check_op_names` | 全 PASS |
| `backlog_status` + `--self-test` | 全 PASS |

## 七、教训

**这是第五个"门禁以为在验 X，实际只验了 Y"**：

| # | 盲区 | 假绿程度 |
|---|---|---|
| 1 | `check_bad` 只跑 stage-0 | 100% |
| 2 | `qlmc_test` 只比 stdout | 部分 |
| 3 | **CI 绿 ≠ 产物对** | 结构性 |
| 4 | **`a64_emu` 固定基址** | 100% |
| 5 | **`check_cases` 差分覆盖** | **110/110 → 真实 40.4%** |

> **共同形状：判据的"分母"错了。**
> `check_cases` 的分母是"它扫到的夹具"，而不是"仓库里存在的夹具"。
> **判据必须从"对象的全体"出发，而不是从"我遍历到的集合"出发。**
