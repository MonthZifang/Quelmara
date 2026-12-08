# v4.241 — `print(bool)` 在 ELF 上读错了寄存器

- 日期：2026-12-09
- 任务：**第一阶段「统一核心」** —— 修 v4.240 建档的 `map.has()` 缺陷。
- 影响面：`bootstrap/qlmc/qlmc.qma` + 新夹具 `tests/selfhost/s55_boolprint.qma`。

## 一个比 `map.has` 严重得多的 bug

v4.240 里我把 `map.has()` 在 ELF 上恒返回 `true` 记成了"未修缺陷"，
排查记录如下（每一条都实测过）：

| 假设 | 怎么排除的 | 结果 |
|---|---|---|
| `_vec_field` 的极窄缓存命中错了 | 禁用缓存重编 | 仍错 |
| `map` 数据区没被 `OP_ZERON` 清零 | 直接逐槽读 data | 全 0，正确 |
| `_map_slot_of` 返回的槽里键非零 | 把 `_map_has` 改成直接 `return [slot]` | 两侧都是 0 |
| 常量 vreg 被优化层折叠 | `_map_const` 换 `_vnew` | 无效 |
| `_map_has` 控制流结构 | 照 `_map_get` 骨架重写 | 无效 |
| `OP_ZERON` 本身不生效 | 弄脏堆再开 map | 清零正确 |

**关键矛盾**：运行时 `[slot]` 确实是 0，反汇编出来的控制流也正确
（`test` → `je` → 跳过 `mov $1`），但实测打印 `true`。

这一对矛盾指向一个我一开始没想到的方向：**打印函数本身可能读错了值**。
于是去反汇编 `__print_bool`：

```
0x154: 48 85 c0    test %rax,%rax        ← 读 RAX
```

而 `OP_PRINT` 的 bool 分支发的是 **`_to_reg(fc, RCX, ins.a)`** —— 值在 `RCX`。

**PE 版的 `_gen_print_bool` 读的正是 `RCX`，ELF 版读的是 `RAX`。**
两边的运行库例程从一开始就不一致，而没有任何夹具比过它们的输入寄存器。

## 为什么藏了这么久

绝大多数情况下 `RAX` 里恰好是 0 或与 bool 同值，所以 `print(x > 1)`、
`print(a == b)` 这类最常见的写法**完全正常**。只有在 bool 值之前刚做过
一次"让 RAX 变成非零"的操作时才会暴露。

`map.has()` 恰好是这样一个路径：

```
mov 0x0(%rax),%r9     ← RAX 此时是 slot 地址（非零）
...
mov %r8,%rcx          ← bool 值进 RCX（被 __print_bool 忽略）
call __print_bool     ← 读的是 RAX = slot 地址 → 恒 true
```

所以症状看起来极具误导性：`map.has()` 恒 `true`、`get`/`set`/`len`/`del`
全都正常，而且**只在 ELF 上错**。我因此一路往"map 实现"和"ELF 后端
指令发射"两个方向查，六个假设全部排除。

## 教训

**"能读回来的数据是对的"和"打印出来的结果是对的"是两回事。**

我做了非常扎实的数据侧验证 —— 直接逐槽读 map 的内存布局，两侧完全一致。
那一步是对的，但它只能证明"数据没问题"，不能证明"输出没问题"。
真正的分界点是：**该去读另一侧对应实现的第一行**（PE 版 `_gen_print_bool`
读 `RCX`），而不是继续在数据侧和发射侧找。

这与 v4.237 的教训是同一条：**别拿自己的推断当基准，去读另一侧的实现。**

## 验证

| 项 | 结果 |
|---|---|
| `map.has()` 全部 6 组 | stage-0 与 qlmc **逐行一致**（修前恒 true） |
| 新夹具 `s55_boolprint`（13 组） | 两侧**逐行一致** |
| `run_native_tests.sh` | **PASS=140 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（892416 B，47/47 组） |

`s55_boolprint` 专挑"先弄脏 RAX、再打印已知 bool"的路径：
函数返回值、结构体取字段、字符串比较（`RT_STRCMP` 的返回值进 RAX）、
map 查询（`[slot]` 地址进 RAX）、位运算。每一组都是 `true`/`false` 成对，
任何一侧读错寄存器都会立刻暴露。

## 边界

`__print_int` 读 `RAX`、`__print_str` 读 `RCX`，与 `OP_PRINT` 的
`_to_reg(fc, RAX/RBX, ...)` 对应 —— 那两条**是对的**，本版只改了 bool。

值得记一笔：三个打印例程的输入寄存器**各不相同**（`RAX` / `RCX` / `RCX`），
这种"每个例程各自约定"的形状本身就是 bug 的温床。将来若再加打印通道，
应当在 `docs/02-language.md` 或 `qlmc` 的常量表里显式登记。
