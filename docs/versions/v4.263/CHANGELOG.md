# v4.263 — `vec[Struct].pop()` 的 `let` 绑定绑到 vec 头块（收 §7.61 ③）

- 日期：2026-12-12
- 版本：v4.263
- 任务：**第一阶段「统一核心」**，收 `07-gaps.md` §7.61 ③（静默错值，侦察报告
  里排第 3 的严重度）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_ty_of_expr` 的 `E_METHOD` 分支，
  一个条件 + 注释）；新增 `tests/selfhost/s84_struct_pop.qma`；
  `tests/qlmc_test.py`（`CASES` 末尾追加）。

## 缺陷

`let c = vec[Struct].pop()` 在 qlmc 上绑到的是 **vec 头块**，不是元素：

```quelmara
struct P { a: int, b: str }
let mut v = vec[P].new(2)
v.push(P { a: 5, b: "hi" })
let c = v.pop()
print(c.a)   // stage-0: 5      qlmc（修前）: 9175064  ← header[0] = 数据块首地址
print(c.b)   // stage-0: "hi"   qlmc（修前）: ""        ← header[1] = len（pop 后 0）
```

不崩、不报错、编译期零诊断。**只坏在"聚合元素的 `pop` 返回值经 `let` 绑定"
这一条路径**；`take(v.pop())`（直接当实参）、`v.get(0)`、`v[0]`、
标量 `vec[int].pop()` / `vec[str].pop()` 都是对的（原因见下）。
另外还查出同一根因的第二种表现：**`v.pop().a`（对 pop 结果直接取字段）
在修前连编译都过不去** —— `qlmc: 这个表达式不能取地址`。

## 根因：`_ty_of_expr` 的 `E_METHOD` 只列了 `get`，漏了 `pop`

`let c = <表达式>` 无类型标注时，`c` 的类型由 `_ty_of_expr` 推断
（`_lower_stmt` 的 `S_LET`）。而 `_ty_of_expr` 的 vec 方法分支是：

```quelmara
if rty >= TY_VEC && rty < TY_ARRAY {
    if m == "get" {                          // ← 只有 get
        return _vtypes_elem(fc.stt, rty)
    }
}
return TY_INT                                // ← pop 掉到这里
```

于是三级连锁：

1. `pop` 推断成 `TY_INT` → `_new_var(c, TY_INT)` 只给 `c` **1 个帧槽**
   （P 需要 2 槽）；
2. `_lower_into` 看到 `dty` 不是聚合 → 走 `_lower_into_raw` 的兜底
   `MOV dst, t`：把 `pop` 返回的**元素地址**当标量存进那 1 个槽；
3. 之后 `c.a` 按"聚合变量 = 帧区域"去取址（槽 5），读到的就是**槽里那个
   地址值**；`c.b` 读相邻栈槽。实测 `c.a` = 元素地址（1 个元素的 vec 里
   正好等于 `header[0]` 数据块首地址），`c.b` = 相邻槽垃圾（0 → 空串）。

**为什么其它路径不坏**（每条都各自绕开了 `_ty_of_expr`）：

| 路径 | 为什么对 |
|---|---|
| `take(v.pop())` | 形参类型来自 `Fn` 签名（`P`），实参按声明类型降级，不问 `_ty_of_expr` |
| `let a = v.get(0)` | `get` 在推断列表里 → 元素类型正确 |
| `let c = v[0]` | `E_INDEX` 分支本来就按 `_vtypes_elem` 推 |
| `vec[int].pop()` | 落到的 `TY_INT` **恰好就是**正确类型 |
| `vec[str].pop()` | 声明类型错（int），但兜底会把 `vty` 覆盖成表达式的 `TY_STR`，`print` 按 str 打 —— 碰巧对 |
| `let c: P = v.pop()` | 有显式标注 → 不走推断（`s84` 里钉住这条不回归） |
| `p = v.pop()` | 赋值走 `_lower_into`，`dty` 来自 `p` 的 `vdecl`（聚合） |

## IR 对照（`qlmc irdump`，同一个 `main` 的 `let` 绑定 + 读字段段）

修前 `let c = v.pop()`（**错**；`frame=96B`）：

```
  88  LOADD  dst=68 a=1 imm=0      ; data = header[0]
  89  ADDRXN dst=69 a=68 b=65 imm=16   ; 元素地址 = data + (len-1)*16
  90  MOV    dst=70 a=69               ; 元素地址 → 临时
  91  MOV    dst=59(s5) a=70           ; ★ 地址当标量存进 c 的 1 个槽
  92  ADDRV  dst=71 imm=5              ; c 的"区域" = 槽 5（只有 1 槽）
  94  LOADD  dst=73 a=71 imm=0         ; c.a = [槽5+0] = 元素地址
```

同程序 `let c = v.get(0)`（**对**；`frame=104B`）：

```
  85  LOADD  dst=64 a=1 imm=0
  86  ADDRXN dst=65 a=64 b=60 imm=16
  87  MOV    dst=66(s7) a=65
  88  ADDRV  dst=67(s8) imm=6          ; c 的帧区域（2 槽）
  89  COPY   dst=0 a=67 b=66 imm=16    ; ★ 整块拷 16 字节
  90  ADDRV  dst=68 imm=6
  92  LOADD  dst=70 a=68 imm=0         ; c.a = [c 区域+0]
```

修后 `let c = v.pop()` —— **与 `get` 逐条同形**（`frame=104B`）：

```
  88  LOADD  dst=68 a=1 imm=0
  89  ADDRXN dst=69 a=68 b=65 imm=16
  90  MOV    dst=70(s7) a=69
  91  ADDRV  dst=71(s8) imm=6          ; c 的帧区域（2 槽）
  92  COPY   dst=0 a=71 b=70 imm=16    ; ★ 整块拷 16 字节
  93  ADDRV  dst=72 imm=6
  95  LOADD  dst=74 a=72 imm=0
```

差别就是**槽数与那一条 `MOV` → `ADDRV + COPY`**：帧从 96B 回到 104B（c 拿到
元素大小的区域）。

## 修法：在**类型推断**这一处补 `pop`，不动赋值兜底

```quelmara
if m == "get" || m == "pop" {          // v4.263：两者都返回元素值
    return _vtypes_elem(fc.stt, rty)
}
```

只改一处、一行条件 + 注释。**为什么不修 `_lower_into_raw` 的兜底**：那条
`MOV dst, t` 是**标量语义**的公共路径（`let x = <任意表达式>` 都走），改它
会波及每一个标量绑定；而"这个表达式是什么类型"的唯一出处本来就是类型推断。

**顺带修好的第二种表现**：`_addr_of` 对非变量/字段/下标的表达式走
"其余聚合值 = 区域地址"分支，判据正是 `_ty_is_agg(_ty_of_expr(...))`。
`pop` 推断成 int 时它直接 `exit(2)` —— 所以 `v.pop().a` 修前是**编译错误**，
修后自动走通（s84 的 [10] 钉住）。

**影响面评估**：`_ty_of_expr` 的 `pop` 只影响"vec 元素的 `pop` 返回值出现在
需要类型推断的位置"（`let` 无标注、`_addr_of` 的兜底、泛型实参推断）。
所有**本来就走对**的路径（显式标注、赋值、函数实参、`get`、下标、标量 pop）
都不经过这条分支，实测逐字节不回归（见下）。

## 验证

| 判据 | 结果 |
|---|---|
| 冷编（stage-0 → `build/impl/qlmc.exe`，`QLM_NO_CACHE=1`） | **RC=0，293.4 s，6476800 字节，MAXRSS 532 MB** |
| 决定性 repro（`print(c.a)` / `print(c.b)`）PE+wine 与 ELF 双格 | **两侧逐字节一致**：`5` / `hi`（stdout 6 行全同） |
| 五条"不坏路径"（`take(v.pop())` / `get` 绑定 / 下标绑定 / `vec[int]`·`vec[str]` pop 绑定 / pop 后 `len`） | **基线 == stage-0 == 修后**：`7 7 7 42 ok 0`（修前就对、修后不回归） |
| 新夹具 `s84_struct_pop`（10 组 / ~30 条断言）PE+wine 与 ELF | 两侧逐字节一致，`s84 struct_pop ok`；覆盖 struct / 多字段含 f64 / **enum 载荷** / pop→传参→再入容器 / 多元素取最后一个 / 循环 pop / 显式标注 / 赋值 / pop 直接取字段 |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=207 FAIL=0**（本分支基线 205；新夹具贡献 2 条判据） |
| `python3 tests/bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 294.3 s；stage-2 7.7 s / 1046016 字节；**stage-2 与 stage-1 产物 75/75 组逐字节一致**（`s50_syscall` 按平台跳过）；stage-2 错误路径干净退 2；**不动点 stage-2 == stage-3 PASS**（8.3 s） |
| `tests/selfhost/s*.qma` 全编 | **76 个文件，75 编过**；仅 `s50_syscall` 被 PE 拒绝（rc=2，`// qmp:platform elf`，与基线同一设计性拒绝） |
| **零回归字节**（基线 v4.260 qlmc vs 修后 qlmc 编同一夹具的产物 md5） | **74/74 可比夹具逐字节相同**（`s50_syscall` 两侧都拒、无产物可比）—— 改动面只落在"聚合 pop 绑定"这一条路径 |

**修前红证据**（同源根因的几种表现，说明夹具真的抓得住；都在修后消失）：

| 子形状 | stage-0 | 基线 v4.260 qlmc |
|---|---|---|
| `let c = v.pop()`（struct，读 c.a/c.b） | `5` / `hi` | `9175064` / `""`（= header[0] / header[1]） |
| `let e = ve.pop()`（enum 带载荷，match 取载荷） | `42` | `0` |
| `let it = v.pop()`（循环累加 `it.a`） | `10` | `135264146030616`（地址垃圾） |
| `let p = v.pop()` 再 `out.push(p)` 读回 | `7` | `135463941701656` |
| `v.pop().a`（直接取字段） | `3` | **编译期拒绝**：`qlmc: 这个表达式不能取地址` |
| `let c: P = v.pop()`（显式标注） | `6` | `6` ✅（本来就不走推断） |

## 文件

- `bootstrap/qlmc/qlmc.qma`
- `tests/selfhost/s84_struct_pop.qma`（新增，10 组、~30 条断言）
- `tests/qlmc_test.py`（`CASES` 末尾追加 `struct_pop`）

## 教训

- **"两个方法语义相同"的地方，类型推断表要列全**：`get` / `pop` 都返回
  元素值，`_ty_of_expr` 里只写了一个。凡是"新加/漏加方法名"的表格，
  都应该有机械对拍（方法表 vs 推断表）。
- **静默错值往往不是赋值代码错，而是"类型推断错"的上游后果**：`let` 的
  槽分配依赖推断，推断错一个类型，后面所有代码都"合法地"用错布局。
  这种错不会崩，只会把地址当值。
- **`vec[str].pop()` 一直是"碰巧对"**：声明类型错、靠兜底覆盖 `vty` 蒙对。
  这类"碰巧对"在改动 `_lower_into_raw` 时就会翻车，是潜在雷区（本次没动它）。
