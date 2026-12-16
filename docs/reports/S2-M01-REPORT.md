# S2 残差 M01：**容器来源的 f64 归约初值**响亮拒绝（两侧同文）

> 工作树 `wt-m01` / 分支 `m01`，基线 `master 5bf12a4`（`VERSION` = 5.57.0，本版**不动**）。
> 本机 Linux x86-64 / 24 核；PE 侧用 `wine`，冷编走原生快速通道（`/tmp/sub_c.exe`）。
> 本文所有数字都是**本机实测**，没跑的明写"未跑"。
>
> **一句话结论**：S2-WIDEN §4.1 登记的最后一条"方向为漏报"的静默错值 ——
> `let mut s = v[0]`（`vec[f64]`）/ `a[0]`（`[2]f64`）/ `p.x`（struct 的 f64 字段）
> / `v.get(0)` / `m.get(1)`（`map[K]f64`）做 `parfor` 归约初值 —— 现在 qlmc
> 在**解析期**用既有三张表（`let` 声明类型 / vec 元素类型表 / struct 字段表）
> 判定为 f64 并用既有诊断同文拒绝。5 条新负向夹具两侧正文逐字相同、
> `check_bad.py` **107/107 PASS**（两侧同文 41 条），全套差分 `通过 639 项 / 失败 7 项`（7 条全是既有 wine 噪声 M29），int 容器的**正向对照**
> 继续能编且两侧产物输出一致；全仓 744 个 `.qma` 在修前/修后编译器上的
> rc+stderr **0 差异**，无关产物 **34/34 逐字节相同**，自举不动点三连 md5 相同。
> stage-0 **一行未改**（它本来就拒绝这几类形状）。仍未覆盖的"拿不准"形状
> 在 §4 逐条列出（不假绿）。

---

## 1. 修前证据（基线 = `HEAD:bootstrap/qlmc/qlmc.qma` 冷编的编译器）

基线编译器（本机实测）：

```bash
git show HEAD:bootstrap/qlmc/qlmc.qma > /tmp/m01/qlmc_base.qma
/tmp/sub_c.exe build /tmp/m01/qlmc_base.qma --target elf -o /tmp/m01/qlmc_base   # 1 555 250 B
md5 319cdcda071bd8b1a7eed99f834c9e1d
```

五条新夹具在**修前编译器**上（ELF，直接跑产物）：

| 夹具（形状） | 修前 qlmc | stage-0（参考实现） |
|---|---|---|
| `parfor_f64_vecelem`：`let v = vec[f64].new(2); let mut s = v[0]` | **编过 rc=0，打印 `1.5`**（应为 `4951.5`） | 拒绝，line 22 |
| `parfor_f64_arrelem`：`let a: [2]f64 = [1.5, 2.5]; let mut s = a[0]` | **编过 rc=0，打印 `1.5`**（应为 `4951.5`） | 拒绝，line 16 |
| `parfor_f64_field`：`let p = P { x: 1.5, … }; let mut s = p.x` | **编过 rc=0，打印 `1.5`**（应为 `4951.5`） | 拒绝，line 21 |
| `parfor_f64_get`：`let mut s = v.get(0)`（`vec[f64]`） | **编过 rc=0，打印 `1.5`**（应为 `4951.5`） | 拒绝，line 18 |
| `parfor_f64_mapget`：`let mut s = m.get(1)`（`map[int]f64`） | **编过 rc=0，打印 `2.5`**（应为 `4952.5`） | 拒绝，line 17 |

即：归约初值是 f64、合成出的 worker 累加器是 int，**f64 值被塞进整型归约槽，
归约整段丢失**，程序继续跑并打印初值本身 —— 这是 `docs/reports/S2-WIDEN-REPORT.md` §4.1
逐字登记的那条洞（"解析期没有表达式元素类型信息，`_expr_f64` 不认
`E_INDEX`/`E_FIELD` → qlmc 保守放行"）。

## 2. 修法

### 2.1 qlmc（`bootstrap/qlmc/qlmc.qma`，唯一的代码改动）

| # | 改动 | 作用 |
|---|---|---|
| 1 | 新增 `_decl_ty(p, e)`：解析期**能确定**的"声明/取值类型"，拿不准返回 `-1`。判据面全是**既有表**，不做类型推断：`E_VAR` → `p.letty`（`let` 声明类型）；`E_VECNEW` → `a`（parse 期算好的 `TY_VEC+ti`）；`E_MAPNEW` → `TY_MAP+(K<<8)+V`；`E_STRUCTLIT` → `TY_STRUCT+si`；`E_INDEX` → vec 查元素类型表 / 定长数组取低 8 位元素位；`E_FIELD` → struct 字段表（可递归，`o.in.x`）；`E_METHOD` → vec 的 `get`/`pop`、map 的 `get` 取元素/值类型 | 回答"这个表达式是不是 f64"的**容器版**问题 |
| 2 | `_expr_f64` 增加 `E_INDEX` / `E_FIELD` / `E_METHOD` 分支：`_decl_ty == TY_F64` → 1，否则 0 | `let mut s = v[0]` / `s = p.f` 的初值判定；也覆盖 `s = v[0]` 的后续赋值传播 |
| 3 | `_letty_note`：不带标注时，除 `_expr_f64` 外再记**容器类型码**（`_decl_ty(init) >= TY_STRUCT` 时）。标量维持原口径（一律 `TY_INT`） | `let v = vec[f64].new(…)` / `let p = P { … }` 的声明类型要进 `p.letty`，否则 `v[i]` / `p.f` 的基址类型无从查 |
| 4 | 普通赋值 `v = <容器>`：右侧类型确定就换成它，拿不准就**擦成 int**（只在原记录是容器时擦） | `v = vec[int].new(…)` 之后不能拿旧 `vec[f64]` 继续判 —— 防**误拒** int 容器（失败方向"拿不准不拒"） |

`_letty_put` 的"每次 `let` 声明都回写"（S2-WIDEN #3）原样保留；名字 id 是
编译期全局的，声明处回写就是擦除点。

### 2.2 stage-0（`tools/stage0/qlm_native.py`）—— **未改**

参考实现本来就拒绝这五类形状：`var` 的 `let` 处 `spec` 的 vreg 带 f64 浮点
标记（vec/数组元素装载、struct 字段装载、`vec.get`/`map.get` 都会把元素的
f64 标记挂到 vreg 上），`lower_parfor` 的 ①`env` 现行 vreg 判据直接命中，
消息体沿用既有 `PARFOR_F64_MSG`、行号取 `s[5]`（`parfor` 区间行）。实测五条
夹具全部 rc=1 + 同文（见 §3.1），**不需要**扩 `fn.f64vars` 或静态扫描。
`git diff tools/stage0` 为空。

## 3. 判据实测（全部在最终产物上跑）

最终产物：ELF `/tmp/m01/qlmc_new`（1 557 922 B，md5 `7f773eff…`）、
PE `build/qlmc.exe`（1 534 976 B，md5 `57056571…`），由基线编译器
`/tmp/sub_c.exe` 冷编得到（PE 比基线 `1 532 416 B` 大 2 560 B，即本版新增判据）。

### 3.1 两侧同文（5 条新负向夹具）

```bash
$ python3 tools/dev/check_bad.py
扫描 107 个负向用例（tests/bad/）…
--------------------------------------------------------
PASS：107 个负向用例全部在两侧按预期编不过（其中 41 个两侧正文逐字相同，
     已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
```

（修前是 102 个 / 36 条同文；本版 **+5**。）

| 夹具 | stage-0 | qlmc | 剥 CLI 前缀后正文 |
|---|---|---|---|
| `parfor_f64_vecelem.qma` | rc=1，line 22 | rc=2，line 22 | 逐字相同 |
| `parfor_f64_arrelem.qma` | rc=1，line 16 | rc=2，line 16 | 逐字相同 |
| `parfor_f64_field.qma` | rc=1，line 21 | rc=2，line 21 | 逐字相同 |
| `parfor_f64_get.qma` | rc=1，line 18 | rc=2，line 18 | 逐字相同 |
| `parfor_f64_mapget.qma` | rc=1，line 17 | rc=2，line 17 | 逐字相同 |

正文即既有诊断（`_red_must_be_int` / `PARFOR_F64_MSG`）：
`parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，并行分块会让结果与串行不逐位相同——请改成 \`for\` 串行，或把累加器改成 int`。
前缀只有既有 CLI 风格差异（stage-0 `[qlm] 编译错误：` / qlmc `error: `）。
登记位置：`tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES` **末尾追加** 5 行。

### 3.2 正向对照（int 容器**不许误伤**）

新夹具 `tests/selfhost/s117_parfor_container_init.qma` 覆盖同一批判据面的
int 版本，登记进 `CASES`（**末尾追加**）：定长 `[2]int` 元素 / `vec[int]`
元素 / `vec[int].get` / struct 的 int 字段 / `map[int]int.get` / 容器元素的
**表达式**初值 / 形参进函数的容器。判据 = 两侧 PE 各编一次、运行，
**stdout+rc 逐字节相同**（期望值手算）：

```
stage-0 : 4957 50 51 54 48 4955 4957 51   rc=0
基线 qlmc: 4957 50 51 54 48 4955 4957 51   rc=0
新  qlmc: 4957 50 51 54 48 4955 4957 51   rc=0（PE）/ 同（ELF）
```

`let w = v`（容器拷贝变量）后 `w[i]` 做初值的 f64 版本也两侧同文拒绝
（临时夹具实测：`vec[f64]` line 8、`[2]f64` line 6，均为同一诊断）。

### 3.3 全仓"不该变"的回归

修前编译器 vs 新编译器，同仓 **744 个 `.qma`**（`archive/`、`build/` 除外）
各编一次 `--target elf`，比 `rc + stderr`：

```
total=744 mismatches=0
```

（全仓没有一处 f64-容器归约初值的既有写法，所以一条都不该变；实际上一条都没变。）

无关产物逐字节相同（基线 qlmc vs 新 qlmc，`elf`/`win` 两格，11 个源码 ×2 = 22 格）：

| 源码 | elf | win |
|---|---|---|
| `examples/fib.qma` | ✅ cmp | ✅ cmp |
| `examples/loop_sum.qma` | ✅ | ✅ |
| `tests/selfhost/s57_parfor.qma` | ✅ | ✅ |
| `tests/selfhost/s102_parfor_nested.qma` | ✅ | ✅ |
| `tests/parfor_serial.qma` | ✅ | ✅ |
| `tests/unified_core/{effect,explicit,ordinary,small,spawn}.qma` | ✅ | ✅ |
| `tests/selfhost/s117_parfor_container_init.qma`（新增正向对照） | ✅ | ✅ |

另加全部"带 `parfor` 的真实源码"：`examples/{parallel_sum,parfor_sum,prime_parallel}.qma`、
`tests/selfhost/{s85_cores,s88_parfor_twice}.qma`、`std/ucore.qma`（`-lib`）——
**12/12 逐字节相同**。合计 **34/34 逐字节相同**（本版只改解析期判据，不碰
降低/发射路径）。

（`examples/game_loop.qma` 在 qlmc 上本来就编不过 —— `struct` 字段嵌套聚合
类型是既有能力边界；修前/修后编译器给出的 rc+stderr **完全相同**，不是本版
引入，也进不了产物对比。）

### 3.4 冷编 + 不动点

```bash
$ /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m01/qlmc_new
[qlmc] -> /tmp/m01/qlmc_new  (1557922 字节, 子集 S12)  编译 3275237 us  后端 2123060 us  -j4
$ /tmp/m01/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m01/p_new3   # 3.41 s
$ /tmp/m01/p_new3  build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m01/p_new4   # 3.35 s
$ md5sum /tmp/m01/qlmc_new /tmp/m01/p_new3 /tmp/m01/p_new4
7f773eff016d6fb60427cddd137294a8  /tmp/m01/qlmc_new
7f773eff016d6fb60427cddd137294a8  /tmp/m01/p_new3
7f773eff016d6fb60427cddd137294a8  /tmp/m01/p_new4
```

冷编 3.29 s wall；自编 3.41 s / 3.35 s（基线的同一通道冷编约 3.28 s
—— 新增判据的开销在噪声内，不是严格同负载 A/B）。

### 3.5 全套差分（`tests/qlmc_test.py`，跑完了）

```bash
$ XDG_RUNTIME_DIR=/tmp/xdg python3 tests/qlmc_test.py --qlmc build/qlmc.exe
...
通过 639 项 失败 7 项
```

**7 条 FAIL 全部是既有的 wine 环境噪声（M29，与源码无关）**，不是本版引入：
它们只比 `stderr` 的**首行**，而首行被 wine 的
`err:winediag:nodrv_CreateWindow Application tried to create a window, but no
driver could be loaded.` 占住（这套检查的 `_try_build` 没传 `WINEDEBUG=-all`）。
7 条是：常量除零 `/`、`%`，用户函数 arity `extra`/`missing`，substr UTF-8
`cut-start`/`cut-end`，lexer 列号 —— 与 `docs/reports/S2-WIDEN-REPORT.md` §4.7 在**修前
编译器**上实测到的同 7 条同因；qlmc 的 rc=2 与真实诊断本身都是对的（诊断
在噪声行之后）。**没有一条**与 `parfor` / f64 / 容器判据有关。

与本版直接相关的用例全部 PASS：

```
[PASS] parfor_f64_vecelem：两侧都拒绝（stage0 rc=1 / qlmc rc=2），消息体逐字相同
[PASS] parfor_f64_arrelem：…
[PASS] parfor_f64_field：…
[PASS] parfor_f64_get：…
[PASS] parfor_f64_mapget：…
[PASS] parfor_int_container: 与 stage-0 输出逐字节相同（30 字节, rc=0）
[PASS] parfor / parfor_twice / parfor_nested / parfor_serial / unified_core_*：逐字节相同
```

`python3 tools/dev/check_cases.py`：新增夹具已进 `CASES`；报错仍是
**基线就有的** 3 个零引用夹具（`tests/t13.qma` / `tests/t140_net6.qma` /
`tests/t200_ucore.qma`），在 `git worktree add` 出来的干净 HEAD 工作树上跑
同样的命令同样报这 3 条 —— 与本改动无关。

## 4. 仍放行 / 已知分叉（**拿不准不拒**的诚实清单）

判据面只覆盖"解析期既有表能确定"的形状。下面每条都实测过（除标注"未验证"）：

1. **函数返回的容器**（最值得注意的残余）：
   `fn mk() -> vec[f64]` / `-> [2]f64` / `-> P{x:f64}` 之后
   `let v = mk(); let mut s = v[0]; parfor … { s += i }` ——
   新 qlmc **放行**（ELF 实测打印 `1.5`，即静默错值），stage-0 **拒绝**
   （line 10 / 9 / 11，同文诊断）。原因：`_decl_ty(E_CALL)` 不在判据面里；
   `_prescan_f64_fns` 只记"返回 f64"的**标量**签名，扩到容器返回类型要在
   预扫描里算 `TY_VEC+ti`，而预扫描发生在 parse 期且各模块并发 ——
   `_vtypes_add` 会写共享 `stt`（数据竞争，见 `qlmc.qma:4590` 的 parse 期登记注释），
   本轮不做。
2. **切片元素**：`let fsl = a[0..2]; let mut s = fsl[0]` —— **两侧都放行**；
   实测 qlmc 打印 `1.5`，stage-0 打印 `4609434218613707606`（它自己的
   slice 元素浮点标签 bug）。这是两侧**都错**的既有残差，不在 M01 判据面
   （要动 slice 的元素类型链）。
3. **同函数同名遮蔽**：`let a: [2]f64` 之后在 `if` 块里 `let a: [2]int`
   遮蔽，块后 `let mut s = a[0]` 归约 —— 新 qlmc **放行**（实测打印 `4951`，
   静默错值），stage-0 拒绝（line 10）。`p.letty` 是"名字 id → 类型"的
   扁平表，块作用域结束不恢复（S2-WIDEN §4.3 已登记的同类边界）。
4. **`let` 重赋值的方向分叉**（两条都**没有**进 `tests/bad`，否则门禁会
   要求登记单侧分叉；这里显式记账）：
   * `let v = vec[f64]; v = vec[int].new(2); s = v[0]` → 新 qlmc **放行**
     （按当前声明判 int，运行时 `4955` 正确），stage-0 **拒绝**
     （它的元素标签停在声明处）；
   * `let v = vec[int]; v = vec[f64].new(2); s = v[0]` → 新 qlmc **拒绝**
     （line 10，f64），stage-0 **放行**（同一 stale 标签 → 静默错值）。
   即：两边的"重赋值后类型"口径不同；qlmc 顺序更贴近语言语义，但这是
   一个已知的单侧分叉，未扩判据面去对齐。
5. **归约体里写容器元素**：`parfor { s += a[0] }`（`a` 是外层容器）——
   两侧都拒绝，但**正文不同**：qlmc 报 f64（f64 判据在 capture 检查之前）、
   stage-0 报"循环体不能引用外部变量 `a`"。本版把 `_expr_f64` 扩到
   `E_INDEX` 之后这条形状的**归类**从 capture 变成 f64（两侧 rc 都非 0，
   不是"放行"）；未登记（没有对应夹具）。
6. **显式 `reduce v` + 函数返回容器**：同第 1 条（f64 候选集合来自
   `reduce` 时也走 `_letty_note`，但类型来源仍是 let 声明）。
7. **泛型实例化的容器**（`fn f[T]` 形参 `vec[T]` 实例化成 `vec[f64]`）：
   **未验证**（没写夹具；`_decl_ty` 只看 let 声明处记录的类型，模板实例化
   后的形参类型不保证进 `p.letty`）。不假绿。
8. **enum 的 f64 载荷**（`match` 绑定变量）做归约初值：**未验证**
   （`_type` 允许 f64 载荷，但 `match` 绑定变量不进 `p.letty`）。
9. 其它"拿不准"表达式形态（用户方法返回容器、`match`/enum 载荷、
   引用类型 `&[2]f64`——后者两侧语法都不支持）一律返回 -1 → **不拒**。

顺带覆盖（不在 5 条夹具里，临时夹具实测）：**嵌套容器链**
`let vv = vec[vec[f64]].new(2); vv.push(v); let mut s = vv[0][0]` ——
`_decl_ty` 递归两次 E_INDEX 得到 f64，两侧同文拒绝（line 9）。未单独
入 `tests/bad`（本轮夹具面已按任务清单+2 条 get 变体锁定）。

## 5. 复现命令

```bash
cd /root/Quelmara/wt-m01
# 冷编（基线通道 → 新编译器）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m01/qlmc_new
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target win  -o build/qlmc.exe
chmod +x /tmp/m01/qlmc_new
# 两侧同文 + 全量负向门禁
python3 tools/dev/check_bad.py
# 单条夹具手工对照（剥前缀后 diff）
python3 tools/stage0/qlm_cli.py build tests/bad/parfor_f64_vecelem.qma --target win -o /tmp/a.exe
WINEDEBUG=-all wine build/qlmc.exe build tests/bad/parfor_f64_vecelem.qma -o /tmp/b.exe
# 正向对照（两侧 PE 跑出来的 8 行 stdout 必须逐字节相同）
python3 tools/stage0/qlm_cli.py build tests/selfhost/s117_parfor_container_init.qma --target win -o /tmp/p0.exe
WINEDEBUG=-all wine build/qlmc.exe build tests/selfhost/s117_parfor_container_init.qma -o /tmp/p1.exe
WINEDEBUG=-all wine /tmp/p0.exe; WINEDEBUG=-all wine /tmp/p1.exe
# 不动点
/tmp/m01/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m01/p_new3
/tmp/m01/p_new3  build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/m01/p_new4
md5sum /tmp/m01/qlmc_new /tmp/m01/p_new3 /tmp/m01/p_new4   # 三行必须相同
```

## 6. 文件与提交

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | 新增 `_decl_ty`；`_expr_f64` 加 `E_INDEX`/`E_FIELD`/`E_METHOD` 分支；`_letty_note` 记容器类型码；普通赋值处容器类型换/擦（+113 −6 行） |
| `tools/stage0/qlm_native.py` | **未改**（既有 `PARFOR_F64_MSG` 判据已覆盖；两侧 rc/正文实测一致） |
| `tests/bad/parfor_f64_{vecelem,arrelem,field,get,mapget}.qma` | 5 条新负向夹具（新增） |
| `tests/selfhost/s117_parfor_container_init.qma` | 正向对照夹具（新增；int 容器必须继续能编） |
| `tests/qlmc_test.py` | `CASES` 末尾 +1（正向对照）、`NEGATIVE_BOTH_SIDES` 末尾 +5（不动既有条目） |
| `MEMORY-BACKLOG.md` | **未改**（不在本任务写入范围；M01 行的"已解决"由集成方定稿） |
