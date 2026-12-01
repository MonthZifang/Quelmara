# v4.161 — qlmc 补上 `static_word(<字面量>)` 的编译期越界检查（与 stage-0 同口径）

- 日期：2026-12-01
- 任务：修一个**两个编译器不一致**的真实缺口 —— 同一份源码在 stage-0 下
  编译期报错，在 qlmc 下却编过并**静默**越界。
- 影响面：编译器（stage-1 `qlmc.qma` 的 `static_word` 内建）+ 回归
  （`tests/qlmc_test.py` 新增 2 条断言）。

## 缺口

`static_word(i)` 返回进程级第 i 个 8 字节静态字地址，**没有运行期边界检查**
（实现就是 `&bss[32] + i*8`）。所以越界下标会直接写到静态区之外。

stage-0 早在 v3.23 就加了字面量下标检查，注释写得很清楚：

> v3.23：字面量下标做编译期越界检查。以前越界是**静默**的，
> 会写到静态区之外踩别的全局数据 —— v3.22 的测试夹具就这么崩过一次。

**qlmc 从来没加过这条。** 实测（加检查之前）：

| 编译器 | `static_word(64)` |
|---|---|
| stage-0（`--target native`） | `编译错误：static_word(64) 越界…` |
| qlmc（`--target elf`） | **编过**，产物静默算出界外地址 |

这违反了本仓库"两个编译器必须同口径"的差分原则：`tests/qlmc_test.py` 只比对
**成功编译**的产物，编不过的用例两边都编不过才算一致 —— 而这里是一边过一边不过，
恰好落在差分的盲区里。

## 改动

`_lower_builtin` 的 `static_word` 分支开头加 12 行（**对齐 stage-0 的判据**）：

```quelmara
if nd.b >= 0 {
    let ic = fc.nodes.get(nd.b)
    if ic.op == E_NUM && (ic.a < 0 || ic.a >= STATIC_SLOTS) {
        eprint("qlmc: static_word(" + ic.a.to_str() + ") 越界：槽位下标必须在 " +
               "0.." + (STATIC_SLOTS - 1).to_str() + " 之间（共 " +
               STATIC_SLOTS.to_str() + " 个槽位）")
        exit(2)
    }
}
```

只认 `E_NUM` 字面量；运行期变量放行（静态判不了，与 stage-0 完全一致）。
手法抄的是既有的 `_xmm_slot`（XMM 槽号 `0..7` 的编译期检查）。

## 回归

`tests/qlmc_test.py` 新增一段"static_word 越界（与 stage-0 同口径）"，
**同时**钉两个方向：

1. `static_word(64)`：两个编译器都必须**拒绝**（越界拦住）；
2. `static_word(63)`：两个编译器都必须**接受**（边界值不误伤）。

只钉方向 1 会把"上限写小一位"这种 bug 放过去；只钉方向 2 则等于没测。

## 验证

| 项 | 结果 |
|---|---|
| 自举不动点（stage2 == stage3） | **OK**（824832 B 两代逐字节相同） |
| `python tests/qlmc_test.py` | **PASS=138 FAIL=0**（原 136 + 新增 2） |
| `python tools/dev/qlmc_coverage.py` | **PASS：70 / 70** |
| `python tools/dev/check_static_words.py` | PASS（32 槽无冲突，64 可用） |
| 手工对照 | `static_word(64)` 两边都报同一句 `0..63`；`static_word(63)` 两边都编过 |
| 三套文档/命名/原创性门禁 | 全 PASS |

## 已知边界

- 只覆盖**字面量**下标。运行期变量构造的越界仍然静默（stage-0 也放行）——
  这是设计取舍：`static_word` 是给协议库放状态的底层通道，加运行期检查
  会给每个热路径调用点多两条指令。
- 顺带记录了 `tools/dev/check_static_words.py` 的现状：它检查的是
  **std/ 内部的槽位冲突与登记表一致性**（32 个槽，64 可用），与本次的
  "下标越界"是两件事，两者互为补充。
