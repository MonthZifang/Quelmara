# v4.213 — `b79_binary_tree`：把"循环内 break"改成"循环条件判 pos 未定"（1.69× → 1.59×）

- 日期：2026-12-02
- 任务：继续收口 `b79_binary_tree`（1.69×）。它是剩余 4 项真实差距之一。
- 影响面：**只有 `bench/speed/quelmara/b79_binary_tree.qma`**。编译器零改动。

## 症状：qlmc 没有 `break`，只好用"把循环变量写到上界"来跳出

```quelmara
// 改前：C 的 `if (keys[j] > key) { pos = j; break; }`
while j < n {
    if mem_load64(kp, j) > key { pos = j  j = n }   // ← 每轮都要执行这两条
    j = j + 1
}
```

即使没命中，每轮也要执行 `pos = j` 的**条件跳转**和（命中时）`j = n` 的赋值。
而且 `j = n` 之后**下一轮还要重新比较 `j < n`** 才退出。

## 改法：把"是否已找到"并入循环条件

```quelmara
let mut pos = 0 - 1            // -1 = 未找到
let mut j = 0
while j < n && pos < 0 {       // ← 找到就自然退出（等价 break）
    if mem_load64(kp, j) > key { pos = j }
    j = j + 1
}
if pos < 0 { pos = n }         // 循环外一次性补默认值
```

每轮条件从"`j < n` + 分支内两条赋值"变成"`j < n && pos < 0`"（一次比较），
命中时只写一次 `pos`。

> **计数差异必须核对**：`j = n` 版在命中时会把 `j` 跳过剩余迭代；
> 新版 `pos < 0` 同样立刻退出。两者对 `pos` 的最终值一致，
> **校验和 `1` 一致就是证据**。

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.212 | v4.213 | 变化 | 校验和 |
|---|---|---|---|---|
| `b79_binary_tree` | 1.69×（1005 ms） | **1.59×（941 ms）** | **−6%，接近目标** | `1` 一致 |

## 诚实边界

- 仍未到 1.5×。`b79` 的瓶颈是 **O(n²) 的线性查找 + 后移**（5 万次插入，
> 12 亿次比较），属"数据相关分支 + 访存延迟"，不是再改一行能解决的。
- 本版只是把"跳出循环"这件事从**每轮两条赋值**降到**一次比较**。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b79_binary_tree` | 1/1 通过，校验和 `1` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
