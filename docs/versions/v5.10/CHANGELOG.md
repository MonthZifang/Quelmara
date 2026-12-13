# v5.10 — 修 `_ty_of_expr` 五类漏项（`§7.70`）+ 类型注解放行表收窄

- 日期：2026-12-14
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  `tests/selfhost/s115_tyinfer_gaps.qma`（新）、`tests/bad/type_annot_array_mismatch.qma`（新）、
  `tests/qlmc_test.py`

## 一、五类漏项逐条修

| # | 表达式 | 改前 | 改后 | 修法 |
|---|---|---|---|---|
| 7.70.1 | `E_BIN` 比较/逻辑（`==`/`!=`/`<`/`<=`/`>`/`>=`/`&&`/`\|\|`） | `TY_INT` | **`TY_BOOL`** | 比较码 `_fcmp_cc != 0` 与 `&&`/`\|\|` 分支 |
| 7.70.2 | `E_BIN` 字符串拼接 | `TY_INT` | **`TY_STR`** | `+` 两侧都是 str |
| 7.70.3 | `E_NUM` 的 `true`/`false` | `TY_INT`（**无 E_NUM 分支**） | **`TY_BOOL`** | 新增 `E_NUM` 分支，`nd.ty == TY_BOOL` |
| 7.70.4 | `E_ARRLIT` 元素类型 | **硬编码** `TY_INT` | **元素实际类型** | 独立函数 `_arrlit_elem_ty` 取第一个 `E_AINIT` 的元素类型；`_ty_of_expr` 与 `_lower_expr` 共用 |
| 7.70.5 | `E_STRUCTLIT` 接口装箱 | 具体 struct | 同（qlmc 不支持 interface，parse 期拒绝） | **stage-0 侧**原本已由 `_is_iface(aex)` 放行，补回归断言 |

**7.70.4 的 stage-0 侧**：per-Fn `arr_elem_kind`（int/f64/bool，**不并进有 codegen 消费方的 `arr_elem`**）；
`_annot_kind_of` / `_actual_annot_kind` / `_annot_compatible` 三处联动；
let 复制 / 数组形参 / 数组返回 / 闭包返回都传播类别；下标读取补 f64/bool 标签（**bool 数组 `print` 不再打 1/0**）。
**按第一个元素定类别，与 qlmc 严格同口径**（混合字面量也不分叉）。

## 二、放行表收窄 —— 这是"修对了"的证明

`_check_type_annot` 里有一张放行表绕开 §7.70 的漏项。**修好 `_ty_of_expr` 后能删掉 4 条：**

| 删/收窄 | 原因 |
|---|---|
| `E_NUM` bool 分支 | §7.70.3 已修 |
| `E_BIN` 比较/逻辑分支 | §7.70.1 已修 |
| `E_BIN` str 拼接分支 | §7.70.2 已修 |
| `E_ARRLIT` 硬编码元素 | §7.70.4 已修 |
| 定长数组 | 从"只比是数组"**收窄为比元素类别**（长度仍不比，整数宽度仍归 int） |

**必须留（真语言规则，未动）**：任意整数宽度↔int、int→f64（v4.246 强制）、int↔bool（0/1 当 bool）、
具体 struct/enum→接口（stage-0）、`vec`/`map`/`slice`/`chan`/`rc` 只比类别、`&T` 无运行期标签、
`slice←array`、closure 放行。

**一处保留的保守处理**：`E_BIN` 的 `+` 保留"任一侧已确定 str 就报 str" ——
因为 `E_METHOD` 的 str 接收者仍是 §7.70 **之外**的已知漏项，否则 `let s: str = "a" + n.to_str()` 会误报。

**已知剩余边界（本版不扩，如实登记）**：数组的 call 实参/返回/赋值仍只比长度；
数组长度本身不比；`[2]int = [true,false]` 按元素类别会拒（标量 int↔bool 未下放到元素，仓库无此写法）；
**`E_METHOD` str 接收者仍未修**。

## 三、九条定向验证：9/9 PASS

6 条"不得误判"（`let ok: bool = a < b` / `let s: str = "a" + "b"` / `let f: f64 = 1` /
`let b: bool = true` / `let a: [2]f64 = [1.0, 2.0]` / `let v: vec[int] = vec[int].new(4)`）
两侧接受且输出一致；负向 2 条两侧拒绝且正文逐字相同；新增负向 `let a: [2]f64 = [1,2]` 两侧拒绝。

## 四、验收

| 判据 | 结果 |
|---|---|
| 冷编 | 365.4 s，8,376,320 B，md5 `1d12fb20`；bootstrap 独立 stage-1 md5 相同 |
| `qlmc_test` | **PASS=365 FAIL=0**（基线 349；新增 s115 + 数组收窄正/负向 + 接口装箱） |
| `bootstrap --strict` | **[2] 108/108**（比 107 多 1 = s115）+ **[3] 不动点 4.7 s** + **[3.5] auto==j1 8.5 s** 全 PASS |
| `std -lib` | **72/72（qlmc）+ 72/72（stage-0）** |
| `check_type_annot` collector | 598 个 `.qma`，**会红 0 处** |
| `check_bad` | **84/84** |
| 文本门禁 | 全 PASS（含 `check_frame_slots`） |

## 五、意义

**这是做类型系统第 3 条（返回类型检查）的前置。**
`_ty_of_expr` 修准之后，新的类型检查才能直接比类型码，而不必再写一张放行表绕开漏项。

> **教训**：`§7.70` 的漏项存在了**几百个版本**，而它造成的第一个 P0（v4.320 的 `v.x < v.y` 返回 false）
> 是通过 `_ty_maybe_f64` 的白名单修的 —— **`_ty_of_expr` 本身一直没修**。
> **修"绕开"，不等于修"根因"。**
