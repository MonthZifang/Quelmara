# v5.8.1 — 类型系统第 3 条前置：修 `_ty_of_expr` 的五类漏项（07-gaps §7.70）

> v5.8 让第 2 条（`let x: T = init` 注解检查）生效，但靠 `_ty_annot_actual`
> 的显式分支 + 放行表绕开了 `_ty_of_expr` 的五类漏项。本版把根因修掉，
> 并把数组放行从"只比是数组"收窄为"元素类别必须一致"。
> **硬约束：本版不动 `VERSION` / `tools/stage0/qlm_cli.py` 的 VERSION 常量**
> （仍为 5.8.0），目录用补丁级 `v5.8.1`。

- 日期：2026-12-13
- 任务：修 `_ty_of_expr` 的五类漏项（§7.70.1–7.70.5），这是做类型系统
  第 3 条的前置；只改一侧会制造新分叉，所以 qlmc 与 stage-0 同步。
- 影响面：编译器（`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`）、
  测试（`tests/qlmc_test.py`、`tests/selfhost/s115_tyinfer_gaps.qma`、
  `tests/bad/type_annot_array_mismatch.qma`）、文档（`docs/07-gaps.md` §7.70）。

## 一、五类各改成什么

| # | 形态 | 修改前 | v5.8.1 |
|---|---|---|---|
| 7.70.1 | `E_BIN` 比较 / 逻辑（`==` `!=` `<` `<=` `>` `>=` `&&` `\|\|`） | 落到末尾 `TY_INT` | 比较码（`_fcmp_cc != 0`）与 `&&`/`\|\|` 返回 `TY_BOOL` |
| 7.70.2 | `E_BIN` `+`（两侧都是 `str`） | `TY_INT` | `TY_STR`；单侧 str 不认（`str + int` 在 stage-0 是显式错误） |
| 7.70.3 | `E_NUM` 的 `true`/`false`（`ty=TY_BOOL`） | 没有 `E_NUM` 分支 → `TY_INT` | `nd.ty == TY_BOOL` → `TY_BOOL`，否则 `TY_INT` |
| 7.70.4 | `E_ARRLIT` 元素类型 | 硬编码 `TY_ARRAY + (len<<8) + TY_INT` | 独立函数 `_arrlit_elem_ty`：取第一个 `E_AINIT` 的元素类型（空数组仍 int；聚合元素兜底 int） |
| 7.70.5 | `E_STRUCTLIT` 对接口注解 | qlmc 不支持 interface；stage-0 原本就靠 `_is_iface(aex)` 放行 + let 降级装箱 | **无需改代码**；补 stage-0-only 回归断言（`let i: Iface = make()` → 输出 42） |

qlmc 的 `_lower_expr` 的 `E_ARRLIT` 也改走同一个 `_arrlit_elem_ty`
（原先注释写"从第一个元素推"，代码却硬编码 int）；`_ty_annot_actual` 里
E_NUM / E_BIN / E_ARRLIT 的显式绕行分支改为直接委托 `_ty_of_expr`。

> `_ty_annot_actual` 的 E_BIN `+` 仍保留一条**保守放行**：任一侧已确定是
> `str` 就报 `str`。这不是 §7.70 的漏项，而是 `E_METHOD` 的 str 接收者
> （`s.substr(…)`）仍是已知漏项、`_ty_of_expr` 会报 int；若只认"两侧都
> str"，`let s: str = "a" + n.to_str()` 这类合法写法会被误报。s115 里钉了
> 两条这样的注解写法。

stage-0 没有字面上的 `_ty_of_expr`，它的 7.70.1/2/3 一直由降级标签
（`boolv` / `strv` / AST bool）正确分类；7.70.4 是真实缺口：
- `_annot_kind_of` 的 array 分支补元素类别（`int`/`f64`/`bool`/`str`）；
- `_actual_annot_kind` 从 `fn.arr_elem_kind` 取实际元素类别（字面量
  `f64`/`bool`/`int`；未知返回 None → 放行）；
- `_annot_compatible` 增加 array 分支：元素类别必须一致，任一侧未知放行；
- 同函数内的 let 复制、数组形参、数组返回/闭包返回把声明类别带进元数据；
- 数组下标读取按元素类别补 `f64`/`bool` 标签（否则 `print(ba[0])` 打 1/0）。
- **不并进 `arr_elem`**：那张表的 `"f64"`/窄类型名有 codegen 消费方
  （`make_slice` / 下标读 / simd），塞 `"int"` 会改变切片元素标签。

## 二、放行表收窄：删了什么 / 留了什么

qlmc `_annot_compat` 与 stage-0 `_annot_compatible` 同表。

**因 §7.70 漏项才加的、本版收窄/删除：**

| 项 | 处理 |
|---|---|
| `_ty_annot_actual` 的 E_NUM bool 分支 | 删（委托 `_ty_of_expr`，§7.70.3） |
| `_ty_annot_actual` 的 E_BIN 比较/逻辑分支 | 删（委托，§7.70.1） |
| `_ty_annot_actual` 的 E_BIN str 拼接分支 | 删（委托，§7.70.2） |
| `_ty_annot_actual` 的 E_ARRLIT 硬编码元素 | 删（委托，§7.70.4；空数组仍返回 -1 放行） |
| 定长数组"只比是数组" | 收窄为**比元素类别**（整数宽度仍归 int；长度仍不比） |

**真正的语言规则、必须留（未动）：**

| 项 | 理由 |
|---|---|
| 任意整数宽度 ↔ int | 存储点截断（v3.91）；`[3]u8 = [300,1,258]` 依赖它 |
| int → f64 | v4.246 `let x: f64 = <int 表达式>` 强制 |
| int ↔ bool | 0/1 当 bool 的既成写法，与 v3.31 `_check_arg_types` 同口径 |
| 具体 struct/enum → 接口 | v1.81 隐式装箱（仅 stage-0 支持 interface） |
| vec/map/slice/chan/rc 只比类别 | 元素推断口径不同，比下去会假阳性；数组是唯一编码了元素位的容器 |
| `&T` 任意 | 引用没有运行期标签 |
| `slice` ← array | `slice_of(数组)` 是合法来源 |
| `closure` 放行 | 闭包已有更具体的专项检查 |

**已知剩余边界（本版不扩，登记在案）：**
数组的 call 实参 / 返回 / 赋值目前仍只比长度；长度本身不在注解检查里比；
`[2]int = [true,false]` 按元素类别会拒（标量 int↔bool 的 0/1 约定没有下放到
数组元素；仓库无此写法）。`E_METHOD` 的 str 接收者仍返回 -1 放行（不在五类里）。

## 三、验证

冷编（`QLM_NO_CACHE=1`，**375.7 s**）：`build/qlmc.exe` **8 357 376 B**，
md5 **`dc38eaf57e1f015fc5ebceee8841bafb`**。

| 判据 | 结果 |
|---|---|
| **v5.8 九条定向验证**（6 条不得误判 + 2 条负向 + 1 条数组元素收窄） | **9/9 PASS**（两侧接受/拒绝，负向正文逐字相同） |
| `tests/selfhost/s115_tyinfer_gaps.qma` | 两侧都接受，stdout 逐字节相同（`true/true/true/ab/xy/n=1/n=3/3!/true/false/1.5/2.5/3/true/false/44/2`） |
| `tests/bad/type_annot_array_mismatch.qma` | 两侧都拒（stage-0 rc=1 / qlmc rc=2），正文逐字相同 |
| `tools/dev/check_type_annot.py`（全仓） | 扫描 598 个 `.qma`，会红 **0 处**（EXIT=0） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=365 FAIL=0**（含新增 s115 差分与收窄/接口断言） |
| `tests/bootstrap_test.py --strict` | **[0] PASS 392.9 s（stage-1 md5 与独立冷编相同）** + **[1] PASS 7.2 s** + **[2] 108/108 PASS**（2 组平台跳过；比基线 107 多 1 组 = 新增 s115） + **[2.5] PASS** + **[3] 不动点 PASS 6.1 s**（stage2==stage3 md5 `a89eb8dc…`） + **[3.5] `-j auto` == `-j1` PASS 9.7 s** |
| `std -lib`（qlmc / stage-0） | **72/72 / 72/72**（74 模块，排除 `park_linux` + `net/reactor_linux` 两个平台专用） |
| `tools/dev/check_bad.py` | **84/84 负向用例两侧按预期编不过**（PASS） |
| `tools/dev/check_docs.py` / `check_cases.py --strict` | PASS（版本目录/版本号同源；114 个 selfhost 夹具全部登记，差分覆盖 110/110） |

冷编可复现：独立再跑 `bootstrap_test.py --strict` 的 stage-1 产物 md5 与
上面的 `build/qlmc.exe` **完全相同**（`dc38eaf5…`）。

> 收窄前实测：`let a: [2]f64 = [1, 2]` 两侧都接受，运行读成
> `4.940656e-324` / `9.881313e-324`（int 位模式）；收窄后两侧都在编译期拒绝。

## 四、为什么只改 `_ty_of_expr` 不够 / 为什么必须两侧改

`_ty_annot_actual` 只覆盖 qlmc 的注解检查；`_ty_of_expr` 还决定
`let` 无标注时的布局类型（标量 vs 聚合）、`E_INDEX` 的元素类型、f64 判定
（`_ty_maybe_f64`）等。修完后 `let ok = a < b` / `let s = "a" + "b"` /
`let a = [1.5, 2.5]` 的**推断**与运行输出才与 stage-0 一致（s115 钉住）。
stage-0 侧若不同步收窄，会出现"qlmc 拒绝、stage-0 接受"的新分叉。
