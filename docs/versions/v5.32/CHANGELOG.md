# v5.32 — 清单第四批 12 项 + **棘轮从 205 收紧到 176**

- 日期：2026-12-14

## 一、12 项 B-diff 注册（真实差分 39.5% → **48.5%**）

每项都先用 `diff_sweep` 跑**四格**（stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF），
确认 **stdout + rc 全一致**后才注册进 `CASES`：

`t128_mainret` / `t14` / `t141_vecindex` / `t142_exitcode` / `t151_interp_arith` / `t29_args` /
`t31_logic` / `t32_bits` / `t33_subslice` / `t35_iter` / `t37_vecagg` / `t38_callr`

| 判据 | 结果 |
|---|---|
| 全量 `qlmc_test` | **PASS=449 FAIL=0** |
| `elf_diff` 这 12 条 | **PASS=12 FAIL=0** |
| `check_cases` 真差分 | **166/342 = 48.5%**（v5.15 时是 39.5%） |
| 零引用夹具 | **7**（v5.15 时 14） |
| 直接可差分缺口 | **116** |

## 二、🔴 棘轮从 205 收紧到 176

**发现：`205` 是 v5.13 的基线，bl2–bl4 注册了新夹具后没跟着收紧。**

本批注册 12 条后：**188 → 176**。

- `--strict --max-gap 176`：**RATCHET PASS**
- CI 两处 + `check_cases.py` 文档示例 + `BACKLOG §8/P0` 的数字**全部从 205 收紧到 176**
- `205` 只作为 v5.13 历史注记保留

> **棘轮的价值在于"只能更严，不能更松"** —— 但如果注册了新夹具后不收紧上限，
> 它就会**慢慢变成摆设**。**棘轮的更新必须是注册动作的一部分。**

## 三、4 条判 ❌（能力分叉，不是夹具问题）

| 项 | 原因 |
|---|---|
| **B074** `t154_interp_vec` | **stage-0 不支持 `vec` 下标赋值**（硬失败），qlmc 可编可跑 —— **能力分叉** |
| **B077** `t157_interp_closure` | qlmc 前端**没有 `closure` 类型**（报"未知类型 closure"） |
| **B095** `t175_rand_cs` | `import std/rand_cs` 是 `@ffi`，**ELF 两侧都编不过**（PRE-A）；四格判据不成立 |
| **B097** `t176_slot0_share` | qlmc ELF 撞 **IAT 槽 48**，四格 ELF 判据失败 |

## 四、✅ **独立确认了 v5.31 的修正**

`bl5` 按指示复测了 bl4 遗留的 12 条，**逐条报出了和 v5.31 完全相同的 8 个不同原因**：

| 夹具 | 原因 |
|---|---|
| t9 / t11 | struct 聚合字段 |
| t12 / t13 | 期望标点 #2（多载荷 enum） |
| t16 / t36 | `len(array)` 不支持 |
| t17 / t20 | 非法字符 `?` |
| t19 | 期望类型（`option[T]`） |
| t21 | **qlmc 运行期 SIGSEGV** |
| t22 | 期望表达式（`arena {}`） |
| t23 | 未知类型 `float` |

**并且它明确写了一句**：

> **下次别统一按"struct 聚合"派这 12 条。**

**这是对 v5.31 修正的独立验证** —— 两条独立的实测得到同一结论。

## 五、验收

| 判据 | 结果 |
|---|---|
| `backlog_status` | **PASS**（404 行，**done 39 → 51**，B 类 20 → 32） |
| `check_cases --strict --max-gap 176` | **RATCHET PASS** |
| `check_cases --self-test` | **51/51** |
| `check_docs` / `check_names` / `check_origin` / `check_status_doc` | 全 PASS |

**用的编译器**：wt-bl4 的 v5.29 批次自举 qlmc（md5 `e70fb159…`），
**不是主树陈旧的 v4.260** —— R4 纪律执行到位。

## 六、进度

| 项 | 值 |
|---|---|
| 清单 done | **51 / 404** |
| `check_cases` 缺口 | **205 → 176** |
| 真实差分 | **48.5%**（39.5% → 48.5%） |
| 零引用夹具 | **14 → 7** |
