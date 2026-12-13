# v5.9 — `_lower_builtin` 帧 410 → 63 槽（解容量红线）+ 帧大小门禁 + 800 项清单重建

- 日期：2026-12-13
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/dev/check_frame_slots.py`（新）、
  `tools/dev/backlog_gen.py` / `backlog_status.py`（新）、`docs/BACKLOG.md`（重建）、
  `tests/run_win_tests.py`、`docs/05-toolchain.md`、`docs/08-handoff.md`

## 一、我算错了槽数，也找错了墙

**之前所有人（包括我）都以为 `_lower_builtin` 是 414/416。实测是 410。**

> **`3312 / 8 = 414` 是漏减 32 B Win64 影子空间。正确公式：`slot = (frame - 32) / 8`。**

**而且真正贴墙的不是它**：

| 函数 | frame | 槽 | 余量 |
|---|---:|---:|---:|
| `_lower_builtin`（改前） | 3312 B | **410** | 6 |
| **`_emit_ir`** | 3360 B | **416** | **0 —— 零余量** |
| `lex` | 496 B | 58 | 358 |
| `parse` | 2688 B | 332 | 84 |

> **`_emit_ir` 才是真正的容量红线。** 下次改它就会撞。

## 二、`_lower_builtin`：410 → 63 槽（-347）

### 为什么选 A（抽函数）而不是 B（表驱动）

B 需要"函数名 → 处理函数"的表，但**在 Quelmara 里裸函数名不是闭包**
（`docs/02 §6.5` 直接报错），closure 是 `{code, env}` 两个字，每个 handler 都要同签名 wrapper
→ **分派变成间接调用，放大 vreg 顺序审计面**；
而"名字 → int tag"的数据表**只换分派写法、不减帧**。

### 做法：43 个**带局部变量**的分支体逐字搬进 `_bi_lower_*`

- **只重缩进**，分支体逻辑一行未改
- 分派行保留 `if bn == "..." { return _bi_lower_xxx(...) }`（**分支零局部变量、零槽**）
- 因此 `check_builtin_arity.py` 的静态名字集合仍能比对

### vreg 顺序未变的证据（这是本任务最关键的证明）

`vreg` 分配顺序是**隐式契约**：v4.307 把 `d = _vnew()` 从求值前挪到求值后
→ 整程序 vreg 编号位移 → 触发 f64 潜伏缺陷（`s21_f64` 4→3）。

三条证据：
1. 同一编译器对比 baseline/新源的 irdump：**除 `_lower_builtin` 外 677 个函数 ir/vregs/frame 全同**
2. ref 编译器 vs 新编译器对 `tests/selfhost/*.qma`：**107/107 产物逐字节相同**
3. 独立审计：**43/43 分支体逐字一致**，289 个 `_lower_expr`/`_vnew`/… 调用序列**零重排**

## 三、帧大小门禁 `tools/dev/check_frame_slots.py`

- 跑 `qlmc irdump <src>` 清单，按 `slot = (frame - 32) / 8` 查
  `_lower_builtin` / `_emit_ir` / `lex` / `parse`
- 缺函数 / 坏帧 / irdump 非零 → FAIL
- 支持 `--from`（离线清单）与 `--self-test`
- **判定：WARN ≥ 410 槽；FAIL > 416 槽（严格超过）**

### 这里我给的阈值是错的，agent 修正了它

我建议"≥416 就 FAIL"。**但那会让门禁在健康树上永久红** ——
因为 `416` 是 `_st_units` 的**合法上限**（只在 `>416` 时才 `_die(2)`），
而基线 `_emit_ir` **正好 416**。

改为：**`>416` 才 FAIL，`≥410` 打 WARN**。这样零余量仍然可见（`_emit_ir` 416 会 WARN）。

**真红已验证**：417 槽样本 rc=1，打印
`slots=417 ... 剩余 -1 格 FAIL(>416) [已超 SLOT_TEMP=416]`；`--self-test` **8/8 PASS**
（含 416 绿/WARN、417 红、坏帧、缺函数、4KB guard）。

## 四、800 项清单重建为 404 项（我在上一个版本里的三个枚举错误）

旧清单不仅 F/G/H 三类是模板填充，**连 A/B/C 三类的总数都数错了**：

| 对象 | 旧表 | 实际 | 错因 |
|---|---:|---:|---|
| 根 `tests/*.qma` | 140 | **231** | 生成器用 `t1*` 前缀，**漏掉 t3–t9、t20–t99、t200–t203、win_\*** |
| `std` 模块 | 73 | **74** | 且有 **6 个是不存在的扁平路径**（`std/net_addr` 实为 `std/net/addr.qma`） |
| 内建 | 96 | **106** | 缺 v5.8 合入的 10 个 epoll/eventfd/timerfd |

**重建结果 404 项**（311 保留 + 92 补录 + 1 P0）：A-ports 74 / B-diff 200 / C-builtin 106 /
D-gaps 7 / E-gate 16 / P0 1。**删掉 489 项**（406 模板 + 81 过时 + 1 太大 + 1 不修），
原因留档；**旧 800 行冻结在 `tools/dev/backlog-800-archive.md`，不静默删除**。

> **教训**：生成脚本必须**先算对象总数再写表**，而不是先定数量再找对象填。

## 五、发现第四类门禁盲区（P0）

> `check_cases.py` 把 `tests/run_win_tests.py` 列进 `DIFF_GATES`（L70），
> 但该文件的 `case_selfcheck()` 走 `build()` → `qlm_pe.transpile_win` ——
> **只编 stage-0，从未调用 qlmc**。
>
> ⇒ `check_cases --strict` 仍打印 **109/109 差分覆盖**，其中大量只是 stage-0 自检。

**更严重**：`check_cases` **只扫 `tests/selfhost/`** —— 根 `tests/*.qma` 的 **200 项它根本看不到**。

修法写进 `docs/BACKLOG.md §8.1`（6 步）。

### 四个门禁盲区的完整账

| # | 盲区 | 状态 |
|---|---|---|
| 1 | `check_bad` 只跑 stage-0 | ✅ v5.6 修 |
| 2 | `qlmc_test` 只比 stdout | ✅ 已比 rc + 归一化 stderr |
| 3 | **CI 绿 ≠ 产物对** | ⚠️ 仍开（已四次实例） |
| 4 | **`check_cases` 绿 ≠ 差分覆盖** | ❌ **新发现，P0** |

## 六、验收

| 判据 | 结果 |
|---|---|
| `qlmc_test` | **PASS=360 FAIL=0** |
| `std -lib` | **72/72** |
| `bootstrap --strict` | **[2] 107/107 逐字节** + `[2.5]` + **[3] 不动点** + **[3.5] auto==j1** 全 PASS |
| `parallel_j4_gate --self-compile --runs 100` | **100/100** |
| 新门禁 | live PASS（63 / 416 WARN / 58 / 332）+ self-test 8/8 + 417 真红 |
| 文本门禁 | 全 PASS |

## 七、下一步

**`_emit_ir` 现在 416/416，零余量 —— 这是新的容量红线，需要单独立项。**

## 八、合入：类型系统第 3 条前置 —— 修 `_ty_of_expr` 的五类漏项（07-gaps §7.70）

v5.8 让第 2 条（`let x: T = init` 注解检查）生效，但靠 `_ty_annot_actual`
的显式分支 + 放行表绕开了 `_ty_of_expr` 的五类漏项。本版把根因修掉，
并把数组放行从"只比是数组"收窄为"元素类别必须一致"。**这是类型系统
第 3 条的前置**；只改一侧会制造新分叉，所以 qlmc 与 stage-0 同步。

- 任务：修 `_ty_of_expr` 的五类漏项（§7.70.1–7.70.5）。
- 影响面：编译器（`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`）、
  测试（`tests/qlmc_test.py`、`tests/selfhost/s115_tyinfer_gaps.qma`、
  `tests/bad/type_annot_array_mismatch.qma`）、文档（`docs/07-gaps.md` §7.70）。

## 一、五类各改成什么

| # | 形态 | 修改前 | v5.9 |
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

冷编（`QLM_NO_CACHE=1`，**365.4 s**）：`build/qlmc.exe` **8 376 320 B**，
md5 **`1d12fb20305f929336725b105ee5b81e`**。

| 判据 | 结果 |
|---|---|
| **v5.8 九条定向验证**（6 条不得误判 + 2 条负向 + 1 条数组元素收窄） | **9/9 PASS**（两侧接受/拒绝，负向正文逐字相同） |
| `tests/selfhost/s115_tyinfer_gaps.qma` | 两侧都接受，stdout 逐字节相同（`true/true/true/ab/xy/n=1/n=3/3!/true/false/1.5/2.5/3/true/false/44/2`） |
| `tests/bad/type_annot_array_mismatch.qma` | 两侧都拒（stage-0 rc=1 / qlmc rc=2），正文逐字相同 |
| `tools/dev/check_type_annot.py`（全仓） | 扫描 598 个 `.qma`，会红 **0 处**（EXIT=0） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=365 FAIL=0**（含新增 s115 差分与收窄/接口断言） |
| `tests/bootstrap_test.py --strict` | **[0] PASS 357.8 s（stage-1 md5 与独立冷编相同）** + **[1] PASS 5.7 s** + **[2] 108/108 PASS**（2 组平台跳过；比基线 107 多 1 组 = 新增 s115） + **[2.5] PASS** + **[3] 不动点 PASS 4.7 s**（stage2==stage3 md5 `483e797a…`） + **[3.5] `-j auto` == `-j1` PASS 8.5 s** |
| `std -lib`（qlmc / stage-0） | **72/72 / 72/72**（74 模块，排除 `park_linux` + `net/reactor_linux` 两个平台专用） |
| `tools/dev/check_bad.py` | **84/84 负向用例两侧按预期编不过**（PASS） |
| `tools/dev/check_docs.py` / `check_cases.py --strict` | PASS（版本目录/版本号同源；114 个 selfhost 夹具全部登记，差分覆盖 110/110） |

冷编可复现：独立再跑 `bootstrap_test.py --strict` 的 stage-1 产物 md5 与
上面的 `build/qlmc.exe` **完全相同**（`1d12fb20…`）。

> 收窄前实测：`let a: [2]f64 = [1, 2]` 两侧都接受，运行读成
> `4.940656e-324` / `9.881313e-324`（int 位模式）；收窄后两侧都在编译期拒绝。

## 四、为什么只改 `_ty_of_expr` 不够 / 为什么必须两侧改

`_ty_annot_actual` 只覆盖 qlmc 的注解检查；`_ty_of_expr` 还决定
`let` 无标注时的布局类型（标量 vs 聚合）、`E_INDEX` 的元素类型、f64 判定
（`_ty_maybe_f64`）等。修完后 `let ok = a < b` / `let s = "a" + "b"` /
`let a = [1.5, 2.5]` 的**推断**与运行输出才与 stage-0 一致（s115 钉住）。
stage-0 侧若不同步收窄，会出现"qlmc 拒绝、stage-0 接受"的新分叉。
