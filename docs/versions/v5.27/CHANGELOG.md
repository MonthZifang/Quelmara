# v5.27 — 类型系统第 3 条：**返回类型检查（两侧）**

- 日期：2026-12-14

## 一、缺陷

```quelmara
fn f() -> int { return "hello" }
```

| | 之前 |
|---|---|
| stage-0 | **rc=0**，运行打印**垃圾指针** `5368721448` |
| qlmc | **rc=0** |
| **现在** | stage-0 **rc=1** / qlmc **rc=2**，正文**逐字相同** |

**这是 `02-language.md §5` 类型系统承诺的第 3 条。前两条（`let` 不可变、`let` 注解）已在 v5.0/v5.8/v5.6 完成。**

## 二、三处拍板的落实（都不是放行，都是真修）

### (a) `std/json.qma` 4 处 → **零拷贝类型标签**

新增**单字段 struct**：

```quelmara
struct JsonVecRef { v: vec[int] }
struct JsonStrRef { s: str }
```

访问器改为 `return JsonVecRef { v: mem_load64(...) }.v`

**零拷贝**：读写仍是**同一条 8B load**，类型标签来自**字段声明**。
**没有**放行 `mem_load64`。

> **用"单字段 struct"给一个值贴类型标签 —— 这是类型系统该有的解法，不是绕过。**

### (b) `rc[T]` → **修类别判定，不放行**

stage-0 `_actual_annot_kind` 改为 **`rc` 先于 `struct` 判类别**
（`rc_new`/`rc_clone` 句柄同时带 struct 标记供布局用，但**类型类别是 `rc[T]`**）；
`rc_get` 的 payload 走**新 vreg**（一条 mov）只带 struct 标记，所以取回 payload 仍判 `Point`。

**没有放行 `rc[T] ← T`** —— `return p`（`Point`）到 `rc[Point]` 仍被拒。

### (c) `tests/s_tail_ret0.qma` → 排除

collector 新增 `SKIP_FILES` 并注释原因；qlmc 侧裸 return/缺返回**先记待定**，
等 IR 出来跑真正的 `_tail_plan`，`>0`（RET0 自递归候选）就豁免 —— 所以 `test_qlmc_tail` 仍能编它；
stage-0 侧按 `test_qlmc_tail` 的预期拒绝它。

## 三、消息两侧逐字相同

| 场景 | 正文 |
|---|---|
| 类型不匹配 | `返回类型不匹配：函数 f 声明返回 int，实际返回 str` |
| 裸返回 | `…，但 return 没有返回值` |
| 缺返回 | `…，但函数结尾缺少 return` |

三条**都逐字相同**，CLI 前缀各留。

`check_bad` **88 个负向夹具 PASS**，其中 **20 个两侧正文相同**（含新增 3 个，全进 `NEGATIVE_BOTH_SIDES`）。

## 四、collector 重跑：**会红 0 处**

全仓 **598 个 `.qma`**（排除 `s_tail_ret0` / `tests/bad` / 自举源）：
**4374 处 `return expr` + 68 处 `return;`，mismatch/bare/fallthrough 全 0**。
`--self` 扫 `qlmc.qma` **1505 + 225 处，也全 0**。

`--self-test` **25/25 PASS**（新增"collector 与编译器缺返回判据逐形状一致性"断言）。

## 五、顺带修掉 `--dbg-info` 崩溃

**根因**：`lower_for`/`lower_foreach`/`lower_simd_for` **定长解包**
（行号钩子给语句追加了第 5/6 个元素 → `ValueError`）。
**修法**：消费端改索引访问 `s[1]..s[4]`。
**回归**：`tests/dbg_test.py` 新增 `check_dbg_info_loops()`（同一程序含 for/foreach/@simd for，`--dbg-info` 编译）PASS。

> 该脚本其余 39 项在本机改动前同样红（**调试器环境基线**），不是本次回归 —— 如实区分。

## 六、验收

| 判据 | 结果 |
|---|---|
| **改前必红** | 旧 stage-0 rc=0 打印垃圾指针 / 旧 qlmc rc=0 → 新 stage-0 rc=1 / 新 qlmc rc=2，正文同文 |
| `qlmc_test` | **387/0**（基线 383 + 4 条新断言） |
| `std -lib` | **72/72（qlmc）+ 72/72（stage-0）** |
| `bootstrap --strict` | **[2] 109/109 逐字节** + `[3]` 不动点 + `[3.5] auto==j1** 全 PASS |
| `check_bad` | **88 PASS**（20 个两侧同文） |
| collector | **0 处红**（4374 + 68 处） |
| 文本门禁 | 全 PASS |

## 七、类型系统三条全部完成

| # | 承诺（`02-language.md §5`） | 完成于 |
|---|---|---|
| 1 | `let` 不可变性 | v5.0（qlmc）+ **v5.6（stage-0）** |
| 2 | `let x: T = init` 注解检查 | v5.8 |
| 3 | **`fn f() -> T` 返回类型检查** | **v5.27** |

**类型系统从"文档承诺"变成"编译器强制"，三条都成立。**

## 八、教训

**这个任务前两次派发都失败了**（"直接实现返回类型检查"）。
第三次改成 **"只做 collector 报数字"** → 一次成功，而且质量更高：
它顺带发现了 `--dbg-info` 崩溃、给出了三个需要拍板的决策点。

> **拆解不只是"降低难度"，还让 agent 有余力发现旁边的问题。**
