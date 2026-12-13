# v5.3 — 类型系统第 2 条：`let x: T = init` 的注解检查生效

> v5.0 让第 1 条（`let` 不可变）生效；本版让第 2 条（类型注解）生效。
> 判据是**两侧都得对**：`tools/stage0/**`（参考实现）与 `bootstrap/qlmc/qlmc.qma`（产品）。

- 日期：2026-12-13
- 影响面：`tools/stage0/qlm.py`、`tools/stage0/qlm_native.py`、
  `bootstrap/qlmc/qlmc.qma`、`tests/bad/type_annot_mismatch.qma`（新）、
  `tests/qlmc_test.py`、`tools/dev/check_type_annot.py`（新，collector）

## 一、语义

```quelmara
let x: int = "hello"      // v5.3 起：编译期错误
```
```
error: line 4: 类型不匹配：注解为 int，实际为 str（`let x: int = ...`）
```

两侧消息正文**逐字节相同**；CLI 前缀各留（stage-0：`[qlm] 编译错误：`，
qlmc：直接打印）；退出码沿用各自约定（stage-0 rc=1、qlmc rc=2）。

## 二、注解存在哪（实现定位）

| 侧 | 有无注解 | 注解类型 |
|---|---|---|
| qlmc | `S_LET` 节点的 **`Node.slot`（0/1）** —— 第 253 行的旧注释"帧槽号"是过期的 | **`Node.ty`**（TY_* 类型码） |
| stage-0 | AST 元组的 **`s[4]` 存在**（`("as", anno)`） | `s[4][1]`（parse_type 的类型元组）；v5.3 起补 `s[4][2] = 声明行号` |

> stage-0 的语句元组平时不带行号（只有 `--dbg-info` 会在末尾追加 `__line__`），
> 而注解检查在 lowering 期才跑 —— 所以把行号塞进**已经存在**的 `("as", anno)`
> 元组，而不是新增第 6 个元素。所有既有消费点只读 `s[4][0]`/`s[4][1]`。

## 三、检查在两侧的形状

| 侧 | 位置 | 做法 |
|---|---|---|
| qlmc | `S_LET` 降级分支 | 一行调用 **独立函数** `_check_type_annot(fc, sid, line)`；`_ty_annot_actual` / `_annot_compat` / `_annot_text` 全是独立函数（`_lower_stmt` 帧贴 416，§4.1） |
| stage-0 | `Lower._stmt` 的 `let` 分支 | 一行调用 **独立方法** `Lower._check_type_annot(name, anno, init, spec, fn, line)`；实际类型取自**降级后值的标签**（str/float/bool/struct/array/vec/map/slice/chan/rc） |

**不改** `_ty_of_expr` / `Infer` / `_ast_scalar_ty` / `_lower_builtin`：这是**一条独立检查**，
关闭/回退只动这两个函数与它们的调用点。

## 四、`_ty_of_expr` 的已知漏项（**本版按要求只报不修**）

v5.3 审计确认（这些形态会让"直接 `_ty_of_expr == 注解`"产生假阳性）：

| 形态 | `_ty_of_expr` 结果 | 实际 | 后果 |
|---|---|---|---|
| `E_BIN` 比较/逻辑（`a < b`） | `TY_INT` | `bool` | `let ok: bool = a < b` 误报 |
| `E_BIN` 字符串拼接（`"a" + s`） | `TY_INT` | `str` | `let s: str = "a" + b` 误报 |
| `E_METHOD` str 接收者（`s.substr(…)` 等） | `TY_INT` | 方法返回类型 | 标量注解误报 |
| `E_NUM` 的 `true`/`false`（`ty=TY_BOOL`） | `TY_INT` | `bool` | `let b: bool = true` 误报 |
| `E_ARRLIT` 元素类型 | 硬编码 `TY_INT` | 元素实际类型 | `let a: [2]f64 = [...]` 误报 |
| `E_STRUCTLIT` 对接口注解 | 具体 struct | 接口（隐式装箱） | stage-0 侧误报 |

因此检查函数**不裸比类型码**，而是做"只判能确定"的保守分类：
`_ty_annot_actual` 对上述形态给出显式分支，其余（内建函数调用、str 方法、
未知字段/下标）返回 `-1` 放行。**宁可漏报，不能误报**（与 v3.31
`_check_arg_types` 同取向）。

## 五、放行表（两侧同表）

| 注解 | 实际 | 判定 |
|---|---|---|
| 任意整数宽度（int/u8/u16/u32/i8/i16/i32/byte） | 任意整数宽度 | 放行（存储点截断，v3.91） |
| `f64` | `int` | 放行（v4.246 的 `let x: f64 = <int 表达式>` 强制） |
| `int` / `bool` | `bool` / `int` | 放行（0/1 当 bool，与 v3.31 同口径） |
| 具体 struct/enum | 接口 | 放行（v1.81 隐式装箱；仅 stage-0 支持接口） |
| vec/map/slice/array/chan/rc | 同类 | 放行（只比类别，不比元素类型） |
| `&T` | 任意 | 放行（引用无运行期标签） |
| **`int`（或窄整数）** | **`f64`** | **报错**（以前静默把 double 位模式当整数） |
| `str` / `bool` / `f64` | 其它标量 | 报错 |
| struct/enum（不同名） | struct/enum | 报错 |

## 六、collector（先报数字再动手修）

新增 `tools/dev/check_type_annot.py`：非退出式，靠 `QLM_ANNOT_REPORT=1` 让
stage-0 的检查**只打印不失败**（一个文件吐出全部违例，不只看第一条）。

**实测（实现完成时）**：扫 586 个 `.qma`（排除 `archive/` `build/` `tests/bad/`），
**会红 0 处 / 0 文件** —— 全仓 189 条注解 `let` 全落在合法隐式转换里，
不需要修任何存量代码。`bootstrap/qlmc/qlmc.qma` 自举源也是 0
（只有 `let code/labs/rd: vec[int] = ctx.x` 这类字段装载）。

## 七、验收

（见文末实测表。）
