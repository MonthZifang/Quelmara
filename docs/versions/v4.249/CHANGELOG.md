# v4.249 — `option[T]` / `result[T,E]` 在 qlmc 上完全缺失

- 日期：2026-12-10
- 任务：**第一阶段「统一核心」** —— 又一处"文档说支持、qlmc 只有关键字"。
- 影响面：`bootstrap/qlmc/qlmc.qma` + 新夹具 `tests/selfhost/s62_optres.qma`。

## 发现

扫容器/类型特性时，测了 `option`：

```quelmara
let a = option[int].some(42)
match a {
    Option.Some(x) => { print(x) }
    Option.None => { print(0) }
}
```

| | 结果 |
|---|---|
| stage-0 | ✅ `42` / `0` |
| qlmc | ❌ `期望表达式` |

而 `02-language.md` §6.2 的内建方法表里明确写着：

> `option[T]` | 构造 `option[int].some(x)` / `.none()`；T 可为具名
> struct/enum（v1.38）；解构走 `match Option.Some/None`

`07-gaps.md` §1 也标着 ✅。

**qlmc 里 `option` 只出现一次**：

```
$ grep -n "option" bootstrap/qlmc/qlmc.qma
659:    if w == "option" { return K_OPTION }     ← 只有关键字定义
```

`result` 完全一样（`K_RESULT = 27`，除关键字表外零处使用）。

这与 v4.244 的 `chan` 是同一类：**文档说支持、qlmc 连 parse 分支都没有。**

## 做法：脱糖成合成具名枚举

与 stage-0 完全一致（`qlm.py:3027` 的 `ensure_option_enum`）：

```
option[int]  →  __opt_int{Some(value: int), None}
result[int,str] → __res_int_str{Ok(value: int), Err(error: str)}
```

在**解析期**把合成枚举插进 enum 表（`stt` 的 `EN_HDR` 起，每条 `EN_STRIDE=26`
格，可容 8 个变体）。之后：

- 构造 → 普通 `E_ENUMCTOR`
- 解构 → 普通 `match`
- 传参/返回 → 复用 enum 的聚合 ABI

**不需要新类型码，不需要改 lowering。** 这是这个方案最大的好处 ——
`qlmc` 的 enum 通路已经完整，合成只是喂一个现成的枚举进去。

### 为什么必须在解析期

`stt` 的 enum 表在 lowering 之前就要定长 —— `_compile_range` 是 `spawn`
并行的，多线程写 `stt` 会数据竞争。这与 v3.65 的 `vec[T].new` 必须前置
登记元素类型是同一条理由。

## 三个坑

### 1. `option` 是**关键字**，不是 `T_NAME`

第一版判据写成 `t.k == T_NAME && t.s == "option"` —— 永远不命中，
落到 `T_KW` 的通用分支报"期望表达式"。

正确判据：`t.k == T_KW && t.n == K_OPTION`。

### 2. `match Option.Some(x)` 里的 `Option` 不是真实 enum 名

合成出的枚举叫 `__opt_int`，而用户写的是 `Option.Some`。需要在 match 模式
解析处做改写。

**第一版尝试按 scrutinee 类型反查**（`_ty_of_expr(p, scrut)`）—— 失效，
因为**解析期没有类型信息**（`_ty_of_expr` 要 `FnCtx`，那是 lowering 期的）。

**实际采用**：按**模式里的变体名**反查。`Option.Some/None` 找含 `Some`
变体的 `__opt_*`，`Result.Ok/Err` 找含 `Ok` 的 `__res_*`。

**已知边界**：同一程序里同时用 `option[int]` 和 `option[str]` 再去 match 时，
会解析到**先合成的那个**。实际代码几乎不会这么写（stage-0 靠真正的类型
信息，没这个限制）。真需要时应在 `P` 里维护一份"变量名 → 类型"的解析期
表 —— 那是独立的一步。

### 3. `EN_STRIDE = 26` 只够 8 个变体

`option` 用 2 个、`result` 用 2 个，都够。但 enum 总数上限是 64
（`p.stt.get(EN_HDR) >= 64` 就报错），合成枚举会占名额。超了会给明确诊断。

## 验证

| 项 | 结果 |
|---|---|
| `option[int].some(7)` / `.none()` | `7` / `-1` |
| `option[str].some("hi")` | `hi` |
| `option[bool].some(true)` | `true` |
| `result[int,str].ok(99)` | `99` |
| `result[int,str].err("bad")` | `bad` |
| 新夹具 `s62_optres`（6 组） | 两侧**逐行一致** |
| `run_native_tests.sh` | **PASS=154 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（910336 B，54/54 组） |
| 覆盖率 | **70/70** |

## 剩下的同类

`chan[T]` / `select` 仍缺（`07-gaps.md` §4.8）。它比 `option` 难得多：
要新增类型码 `TY_CHAN`、运行库环形缓冲 + 自旋锁、`select` 语法 ——
不是一个"脱糖成既有类型"能解决的。

`option` / `result` 能一版做完，正是因为它们**真的只是语法糖**，
底层就是 enum。
