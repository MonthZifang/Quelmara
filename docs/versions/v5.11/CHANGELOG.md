# v5.11 — 修 12 条「反向分叉」：qlmc 补回一整族缺失的检查

- 日期：2026-12-14
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/dev/check_bad.py`、`tests/qlmc_test.py`

## 一、背景：这是 v5.0 分叉的**镜像**

`check_bad` 的 `SINGLE_SIDE_KNOWN` 里曾有 12 条**只有 stage-0 拒绝、qlmc 接受**的夹具。

> **作为"产品编译器"，qlmc 接受了一批 stage-0 会拒绝的程序。**

v5.0 的分叉是"qlmc 有、stage-0 没有"；**这次反过来**。两次都是"只改一侧 = 制造新分叉"。

## 二、12 条精确表（族 / qlmc 漏因 / 修点）

| # | 夹具 | 族 | qlmc 为什么没报 | 修点 |
|---|---|---|---|---|
| 1 | `bound_body_exceed` | 泛型约束·声明期 | `_fn` 泛型分支只登记 `[T:…]` 后整段跳签名/体，**约束不校验** | `_chk_bound_body` |
| 2 | `bound_enum_eq` | 泛型约束·实例化 | `_expand_all` 只推类型码，**从不核对约束** | `_chk_bounds_call` |
| 3 | `bound_struct_ord` | 泛型约束·实例化 | 同上 | `_chk_bounds_call` |
| 4 | `bound_unknown` | 泛型约束·声明期 | `_fn` 的约束 while **只 `_adv` 跳过** | `_fn` 约束循环 + `_is_bound_cap` |
| 5 | `ffi_str_param` | FFI | `_fn` **无形参类型闸门**，`@ffi` 行号也丢 | `_chk_ffi_param` |
| 6 | `ffi_struct_param` | FFI | 同上 | `_chk_ffi_param` |
| 7 | `modver_major` | 模块系统 | parse 把 module/import 版本串**一律 `_adv` 丢弃** | `_chk_modver` |
| 8 | `modver_nodecl` | 模块系统 | 同上 | `_chk_modver` |
| 9 | `pub_hidden` | 模块系统 | parse 把 `pub` **当无操作**，无可见性表 | `pub` 位存 `Fn.nbody`；`_fn_index` 唯一跨模块解析点拦截 |
| 10 | `neg_str` | 表达式 | `E_UN` 只按 f64/int 分派，**str 静默落 `OP_NEG`** | `_chk_neg_str` |
| 11 | `nonexhaustive` | 模式匹配 | `_lower_match` 只按 tag 跳转，**无变体覆盖集** | `_chk_match_exh` |
| 12 | `wildfirst` | 模式匹配 | `_match` 解析臂时**没有 wild 位置状态** | `_match` 臂解析 |

**共同模式**：qlmc 的 parser **把信息读进来就丢了**（版本串 `_adv`、`pub` 当无操作、约束 `_adv`、`@ffi` 行号），
于是 lowering 期无信息可查。**这不是"没写检查"，是"信息在 parse 期被丢弃"。**

## 三、改前必红 / 改后逐字一致

| | 结果 |
|---|---|
| **改前**（旧 qlmc，v5.8 冷编产物）编这 12 个夹具 | **全部 rc=0**（静默接受） |
| **改后**（最终 `build/qlmc.exe`，sha256 `4d839f12…`） | 12 个全部 **rc=2**，正文去 CLI 前缀后**与 stage-0 逐字相同** |

## 四、`SINGLE_SIDE_KNOWN` 清零

**已清空（dict 为空，仅留注释）。** 12 条全部登记进 `tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES`；
负向循环改用通用 `neg_msg_body()`（原 `immut_msg_body` 只认「不可变绑定」），
每条断言 stage-0 `rc=1` / qlmc `rc=2` / **正文逐字相同**。

## 五、验收（合并后最终树，全部实测）

| 判据 | 结果 |
|---|---|
| `check_bad` | **83 夹具 PASS**（两侧正文逐字相同 **16** 条，已知单侧分叉 **0**） |
| `qlmc_test` | **PASS=372 FAIL=0** |
| `std -lib` | **72/72** |
| `bootstrap --strict` | **[2] 107/107** + `[2.5]` + **[3] 不动点** + **[3.5] auto==j1** 全 PASS |
| 帧槽门禁 | **PASS**（`_emit_ir` 416 零余量 WARN 是 v5.9 既有；**新增函数最大 `_chk_bound_body` 97 槽**） |
| 文本门禁 | 全 PASS（含 `check_type_annot` / `check_frame_slots` / `backlog_status`） |

## 六、如实偏差

1. **commit 粒度**：六族共享 `_err`/类型名/帧约束，且只有一次冷编窗口，最终落成 **1 个原子实现 commit** + 主线 merge，**没有按 6 族拆 6 个 commit**。
2. **`pub`** 采用 `_fn_index` 精确解析点拦截（夹具 1 处）；stage-0 的"多违例聚合"没有复刻。
3. **`bound_body_exceed`** 的"运算符相邻操作数是 T 形参"是**保守判定**（覆盖 `std/gen` 全部 9 个模板；复杂括号形态可能漏检，**不会误伤**）。

## 七、教训

**"信息在 parse 期被丢弃"是一类系统性缺陷** —— 它和下面的问题同源：

| 版本 | 形状 |
|---|---|
| v4.279 | 两份转义表，改了一份 |
| v4.285 | `use` 计数三 pass 各自判据 |
| v4.317 | `S_IF` 子节点位置，四收集器只递归 `nd.n` |
| v4.320 | 10 处 XMM0 硬编码 scratch |
| v5.4 | 一个槽号被两个不同语义共用 |
| **v5.11** | **parse 期把信息丢掉，lowering 期无信息可查** |

> **判据**：写检查时先问"**这个信息在 lowering 期还在吗**"。
> 不在，就不是"加检查"，是"**先让 parse 期保住它**"。
