# v4.246 — `let x: f64 = <int 表达式>` 的静默错误值

- 日期：2026-12-09
- 任务：**第一阶段「统一核心」** —— 类型强制转换里的静默错误。
- 影响面：`bootstrap/qlmc/qlmc.qma` + 新夹具 `tests/selfhost/s59_f64coerce.qma`。

## 症状

```quelmara
let a = 7
let b: f64 = a
print(b)          // stage-0: 7      qlmc: 4619567317775286272
```

**不崩溃，只是打出一个荒谬的数。** 而那个数正好是 `7.0` 的 IEEE-754 位模式
（`0x401C000000000000` = 4619567317775286272）—— `print` 把它当整数打了出来。

程序能跑、结果错，比崩溃危险得多。

## 根因

`_lower_into` 的职责是「把表达式求值写进 dst」。它的实现是：

```quelmara
let dty = fc.vdecl.get(dst)      // 声明类型 = f64
_lower_into_raw(fc, nid, dst)    // ← 这里把声明类型覆盖掉了
let bits = _ty_narrow_bits(dty)  // 只管窄整数类型，f64 不在此列
```

而 `_lower_into_raw` 有两条路径都会**把 dst 的 `vty` 改成 int**：

| 表达式形态 | 走哪个分支 | 结果 |
|---|---|---|
| `let b: f64 = a`（a 是 int） | 末尾默认分支 | `fc.vty.set(dst, fc.vty.get(t))` → TY_INT |
| `let c: f64 = a + 1`（两个 int） | `E_BIN` 分支 | `_emit_bin` 只看**操作数**类型，走整数加法、返回 TY_INT |

于是 `dst` 的声明类型 f64 被覆盖成 int。值本身其实是对的（`OP_ITOF`
从没被发出来，但 `7` 这个整数位模式解出来恰好是 `7.0`，纯属巧合 ——
对 `8`、`14`、`-7` 也都巧合成立，因为小整数的 f64 位模式高位是 `0x401C...`，
解出来正好等于那个整数），但**类型错了**，`print` 就按 int 打。

## 做法

在 `_lower_into` 的最前面加一条：**声明类型是 f64** 时，先求值、再按需
`OP_ITOF` 转成 f64 写进 dst：

```quelmara
if dty == TY_F64 {
    let t = _lower_expr(fc, nid)
    let et = fc.vty.get(t)
    if et == TY_F64 {
        _ir_emit(fc, OP_MOV, dst, t, 0, 0)
    } else {
        let cv = _to_f64(fc, t)
        _ir_emit(fc, OP_MOV, dst, cv, 0, 0)
    }
    fc.vty.set(dst, TY_F64)
    return
}
```

**为什么放在 `_lower_into` 而不是 `_lower_into_raw`**：这一层的语义就是
"写进**有声明类型**的目标"，所以按声明类型做强制转换是它的职责。
`_lower_into_raw` 是"纯求值"，它不该关心目标类型 —— 那是 v3.91 那次的
结论（`u8` 的截断也必须在这里做，不能靠 `_lower_into_raw` 的 `vty` 传播）。

**为什么不干脆改 `_emit_bin`**：让它看 dst 的类型去提升操作数，会改变
"两个 int 相加结果就是 int"这条基本规则 —— `let x = a + 1`（无类型标注）
必须继续产出 int。差别只在**有声明类型**时，所以判据属于 `_lower_into`。

## 一个巧合，值得记下来

修之前那些错误值 `4619567317775286272` / `4620693217682128896` /
`4624070917402656768` 解码出来**正好是 `7.0` / `8.0` / `14.0`**。

这不是巧合的巧合：小非负整数的 f64 位模式高位固定在 `0x401C...` 附近，
其低 52 位恰好等于有效数字，于是 `int(bits)` 解码回 f64 仍然等于原值。
**所以这个 bug 只在"打印"时暴露，做算术时完全正常：**

```quelmara
let b: f64 = a
print(b / 2.0)     // 3.5 —— 正确！
print(b)           // 4619567317775286272 —— 错误
```

这也是它藏得深的原因：只看算术结果永远发现不了，必须看 `print` 的输出。

## 验证

| 项 | 结果 |
|---|---|
| `let b: f64 = a`（int 变量） | `7` |
| `let c: f64 = a + 1`（两个 int） | `8` |
| `let d: f64 = a * 2` | `14` |
| `let e: f64 = 7`（int 字面量） | `7` |
| `let f: f64 = 1.5`（本来就是 f64） | `1.5`（不重复转换） |
| `g / 2.0`（转换后参与 f64 运算） | `3.5` |
| `let h: f64 = 0 - a`（负数） | `-7` |
| 新夹具 `s59_f64coerce`（7 组） | 两侧**逐行一致** |
| `run_native_tests.sh` | **PASS=148 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（898048 B，51/51 组） |
| 覆盖率 | **70/70** |

## 同类但**本版未改**的

`let n: int = 3.7`（f64 表达式赋给 int 变量）在**两侧都输出 `3.7`** ——
即 stage-0 也不做 f64→int 的隐式截断，两边一致。按「先对齐再讨论」的原则
不动它。（要做也是两个编译器一起改，并先更新文档。）
