# v4.278 — 函数返回 enum（经 `match`）+ 结果赋回局部变量：qlmc 崩溃

- 日期：2026-12-12
- 版本：v4.278
- 任务：修「聚合类型的 `match` 表达式」违反"聚合值 = 区域地址"约定导致的崩溃
  （PE page fault / ELF SIGSEGV，两条后端同一个 lowering 缺陷）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_lower_expr` 的 `E_MATCH` 分支）；
  新增 `tests/selfhost/s90_enum_ret.qma`；`tests/qlmc_test.py`（`CASES` 末尾追加）。

## 缺陷

最小复现（`examples/traffic_light.qma` 的同类形状）：

```quelmara
enum Light { Red
    Green }

fn next(l: Light) -> Light {
    return match l {
        Light.Red => Light.Green
        Light.Green => Light.Red
    }
}

fn main() {
    let mut l = Light.Red
    l = next(l)            // ← 崩在这条路径上
    print("once ok")
}
```

| 格 | 修前 |
|---|---|
| stage-0 → PE / ELF | `once ok` ✅ |
| **qlmc → PE** | **page fault `read access to 0x1`**（`movq (%r9),%r10`，r9=1） |
| **qlmc → ELF** | **SIGSEGV（零输出）** |

**最小化结论**（二分确认）：不需要 enum 载荷、不需要循环、不需要赋值/`let` 绑定
（`print(match next(l) {...})` 同样崩）—— 触发点是「**函数里 `return match` 一个
聚合类型的值**」。两个后端都坏 ⇒ **lowering 层**缺陷，与 PE 专用无关。

## 根因：`E_MATCH` 是唯一一个不遵守"聚合值 = 区域地址"的表达式形式

qlmc 的聚合值约定：**值 = 它所在区域的地址**。`_lower_expr` 对每一种"能返回聚合值"
的表达式都必须返回一个 **`OP_ADDRV` 出来的地址 vreg**。逐个核对如下表 —— 只有
`E_MATCH` 漏了：

| 表达式形式 | 聚合返回值怎么给 | 遵守约定？ |
|---|---|---|
| `E_VAR`（聚合变量） | `OP_ADDRV` 取变量区域地址 | ✅ |
| `E_STRUCTLIT` | `OP_ADDRV` 取临时区域地址 | ✅ |
| `E_ENUMCTOR` | `OP_ADDRV` 取临时区域地址 | ✅ |
| `E_FIELD` / `E_INDEX`（聚合元素） | `_addr_of` 返回地址 vreg | ✅ |
| `E_METHOD`（`get`/`pop` 聚合元素） | 元素地址 vreg | ✅ |
| `E_CALL`（函数返回聚合） | 调用方先开 sret 区域、`OP_ADDRV` 后返回地址 | ✅ |
| `E_ARRLIT` | `OP_ADDRV` 取临时区域地址 | ✅ |
| **`E_MATCH`（match 作为表达式）** | **返回 match 结果临时变量本身** | **❌ 本版修** |

修前 `E_MATCH` 分支（`qlmc.qma`）：

```quelmara
let ty = _ty_of_expr(fc, fc.nodes.get(nd.b).c)   // enum → 聚合类型（推断是对的）
let d = _new_var(fc, -1, ty)                     // 正确分配 2 槽区域
_lower_match(fc, nid, d, fc.cells.get(C_EP))     // 各臂把 tag/载荷写进 d 的区域
return d                                          // ← 少了 OP_ADDRV
```

`d` 是**变量**，它的"值"在 IR 里没有定义；但下游把它当值用：

```
arm 写 tag:  ADDRV imm=3 ; CONST 1 ; STORE      ; d 的区域首字 = tag = 1
MOV 17 ← 5                                      ; 把 d 的首字（= 1）当值搬走
RETAGG 17, 16                                   ; 把 1 当地址解引用 16 字节
→ PE: page fault read 0x1 ／ ELF: SIGSEGV
```

**注意：类型推断本身是对的** —— 帧大小 72 B、`RETAGG imm=16` 都证明 `d` 确实按
16 字节聚合布局分配。**错的只是返回值少了取址**。这与 v4.263（`vec[Struct].pop()`
的 let 绑定）的**病根不同**：那条是 `_ty_of_expr` 漏了 `pop` **导致类型推断错**、
变量只分 1 槽。**同一个症状（聚合值坏了）可能来自"推断错类型"或"取值少了取址"
两处，先分清再改** —— 本版的 IR 证据（帧大小/`RETAGG` 大小/`MOV` 源）正是用来分清的。

## 修法：只在 `_ty_is_agg(ty)` 时补 `OP_ADDRV`，标量 match 一行不动

```quelmara
_lower_match(fc, nid, d, fc.cells.get(C_EP))
if _ty_is_agg(ty) {
    let a = _vnew(fc)
    fc.vty.set(a, ty)
    _ir_emit(fc, OP_ADDRV, a, 0, 0, -fc.vloc.get(d) - 1)
    return a
}
return d        // 标量 match（int/str/bool/f64）保持原样
```

**为什么不改 `_lower_into` / 调用方 / 赋值路径**：修在 `E_MATCH` 是唯一正确的收口点
—— `let l2 = next(l)`、`print(match …)`、`return match …` 三种用法都崩，说明缺陷在
"match 表达式怎么产出值"这一处；给调用方打补丁会变成"给症状打补丁"。

**`_lower_match` 不需要动**：它只用 `dst` 的**区域**（`_lower_into_agg` 里
`base_imm = -vloc(dst)-1` 写字段/写 tag），从不发 `MOV dst, …` 把 dst 当值用。
所以 `d` 是"区域变量"、`OP_ADDRV d` 取到的就是这块区域的地址，语义完全对得上。

## 验证

| 判据 | 结果 |
|---|---|
| 冷编（stage-0 → `build/impl/qlmc.exe`，`QLM_NO_CACHE=1`） | **RC=0，295.7 s，MAXRSS 534 MB**（md5 `2bc64924…`） |
| 最小复现（`l = next(l)`，PE+wine / ELF 双格） | **两侧逐字节一致**，`once ok` |
| 完整形状（`build/v278/full.qma`：单次/while/载荷 int·str/通配/形参往返/直接当值/`vec[Light]` get·pop/链式） | **PE 与 ELF 四格全 PASS**，10 行输出逐字节一致 |
| **`examples/traffic_light.qma`**（发现源头） | **PE 与 ELF 两侧都跑通且逐字节一致**（10 行，末行 `ok traffic_light`，rc=0）—— 修前 qlmc 在这条夹具的第一步 `next()` 就崩 |
| 新夹具 `s90_enum_ret`（8 组断言 + 标量 match 对照组） | PE/ELF 四格逐字节一致、rc=0（9 行，末行 `s90 enum_ret ok`） |
| **改前必红** | 基线 qlmc（`build/qlmc.exe`，md5 `00494018…`）编 s90：**PE `page fault read 0x1`（rc=5）、ELF SIGSEGV（rc=139、零输出）**；修复后 rc=0 |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=240 FAIL=0**（本分支基线 238；s90 贡献 +2）。**零回归基线**：`s5_enum` 的 10 处标量 match 全过 |
| `std/**/*.qma` 全量 `-lib` | **70/70 编过**（共 71 个文件；`std/park_linux` 是平台专属，按 `qlmc_coverage.py` 的 `PLATFORM_SPECIFIC` 不计入分母） |
| `tests/selfhost/s*.qma` 全编 | **84 个文件，83 编过**；仅 `s50_syscall` 被 PE 拒绝（`// qmp:platform elf`，基线行为） |
| **零回归字节**（基线 qlmc vs 修后 qlmc，selfhost 产物 md5） | 83 个可比夹具中 **82 个产物逐字节相同**，唯一不同是 `s90_enum_ret` 本身；`s5_enum`（10 处标量 match）、`s2_assert`、`s1_basics` 产物与基线**完全相同** —— 标量 match 路径零改动 |
| `python3 tests/bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 295.7 s；**stage-2 6.8 s / 1054720 字节**；**stage-2 与 stage-1 产物 83/83 组逐字节一致**（`s50_syscall` 按平台跳过）；错误路径干净退 2；**不动点 stage-2 == stage-3 PASS**（8.5 s） |

**修前/修后 IR 对照**（`next()`，`qlmc irdump`；只列尾部，`frame=72B` 两边相同）：

```python
# ── 修前（v4.277 及以前）：第 24 条是把 d 的区域首字当值搬走 ──
 22  LAB    dst=0(  -  ) a=0 b=0 imm=3
 23  LAB    dst=0(  -  ) a=0 b=0 imm=1
 24  MOV    dst=17(r13) a=5 b=0 imm=0     # ← d(vreg 5) 的"值"= 区域首字 = tag 1
 25  RETAGG dst=0(  -  ) a=17 b=0 imm=16  # ← 把 1 当地址解引用 16 字节
 26  RETSRET dst=0(  -  ) a=0 b=0 imm=0

# ── 修后（v4.278）：第 24 条换成取 d 的区域地址 ──
 22  LAB    dst=0(  -  ) a=0 b=0 imm=3
 23  LAB    dst=0(  -  ) a=0 b=0 imm=1
 24  ADDRV  dst=17(s4) a=0 b=0 imm=3      # ← v4.278：聚合 match 结果 = 区域地址
 25  RETAGG dst=0(  -  ) a=17 b=0 imm=16  # ← 从合法区域读 16 字节
 26  RETSRET dst=0(  -  ) a=0 b=0 imm=0
```

两边的 arm 写入完全一样（`ADDRV imm=3; CONST 1; STORE` —— 把 tag 写进 d 的区域），
且 `frame=72B`/`RETAGG imm=16` 相同 —— **再次说明错的不是类型/槽位分配，只是返回值取址**。

## 为什么现有 `s5_enum` 没抓到

`s5_enum` 有 10 处 `match`，但**结果全是标量**（`print(match f { … => rate*3 })`、
`let n = match … { => n+1 }`、`match` 作语句）—— **聚合类型的 `match` 表达式从来没被
当值用过**。s90 之前，全仓没有任何夹具同时满足"函数返回 enum"+"结果被当值使用"。

这是"**形状覆盖 vs 功能覆盖**"的又一例（与 v4.254 的 `s51_fs` 只测成功路径、
v4.269 的"两连 parfor 被 `print` 切开危险块"同族）：功能上"match"早就有夹具，
但"match 的结果类型是聚合"这个**形状**没有。

### 可复用的检查表（一般化，建议后续落到 `04-compiler.md`/handoff）

> **同一个语法结构在"结果是标量"和"结果是聚合"两条路径上的取值约定可能不一致，
> 而夹具往往只覆盖标量那条。**

**通用判据**：任何"能返回聚合值"的表达式形式，都要逐个核对是否遵守
「**聚合值 = 区域地址**」（即返回 `OP_ADDRV` 出来的地址 vreg，而不是变量本身）。
当前清单见上面的表：`E_VAR` / `E_STRUCTLIT` / `E_ENUMCTOR` / `E_FIELD` / `E_INDEX` /
`E_METHOD` / `E_CALL` / `E_ARRLIT` / **`E_MATCH`**。新加一种聚合表达式形式时，
先问两个问题：
1. 它的返回值是"区域地址"还是"变量/临时值本身"？
2. 它的结果被 `RETAGG` / `COPY` / `push` / 再赋值时，下游会把它当什么用？

（v4.263 的 `vec[Struct].pop()`、本条的 `E_MATCH` 都是这张表上漏掉的一行。）

## 文件

- `bootstrap/qlmc/qlmc.qma`
- `tests/selfhost/s90_enum_ret.qma`（新增，8 组断言 + 标量 match 对照组）
- `tests/qlmc_test.py`（`CASES` 末尾追加 `enum_ret`）
