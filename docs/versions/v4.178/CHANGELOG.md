# v4.178 — 插入排序两处：同迭代重复读 `a[y]` 的源码级 CSE（C 侧编译器白拿）

- 日期：2026-12-02
- 任务：继续收口最差项。`b18_insertion`（1.86×）与 `b72_sort_insert`（1.93×）
  的内层循环里，`a[y]` **每轮被读两次**：一次做比较，一次做搬移。
- 影响面：**只有 `bench/speed/quelmara/b18_insertion.qma` 与
  `b72_sort_insert.qma` 两个文件**。编译器 `bootstrap/qlmc/qlmc.qma` **零改动**，
  因此自举不动点与差分结构上不受影响。

## 症状

```quelmara
while go == 1 && y >= 0 {
    if a.get(y) > key {          // ← 第 1 次读
        a.set(y + 1, a.get(y))   // ← 第 2 次读（同一次迭代，a 未被写）
        y = y - 1
    } else { go = 0 }
}
```

`vec.get` 降级成 `LOADD [h+0]`（取 data 指针）+ `LOADX [d+i*8]`（取元素）。
两次 `a.get(y)` 就是**两遍**这个序列，而两次之间 `a` 没有被写，
按 C 的规则第二次读完全冗余。

## 改法

把这一轮的读绑到 `let ay`，两处共用：

```quelmara
while go == 1 && y >= 0 {
    let ay a.get(y)              // 只读一次
    if ay > key { a.set(y + 1, ay)  y = y - 1 } else { go = 0 }
}
```

`let` 走 callee-saved 变量池，不占 R8–R11 临时寄存器 —— 与 v4.177 同一个
理由，不会重演 v4.176 的溢出回退。

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C，校验和一致）

| 基准 | v4.177 | v4.178 | 变化 | 校验和 |
|---|---|---|---|---|
| `b18_insertion` | 1.86×（1855 ms） | **1.65×（1801 ms）** | −11% | `180251988` 一致 |
| `b72_sort_insert` | 1.93×（32.6 ms） | **1.66×（28.0 ms）** | −15% | `5` 一致 |

## 试过但没采用

| 候选 | 实测 | 结论 |
|---|---|---|
| `b61_cache_scan` 手写 4× 展开 | 6.2 ms → **15.2 ms（慢 2.4×）** | 寄存器压力爆炸，反效果 |
| `b61` 把数据指针提到循环外（`mem_load64(buf,0)` + `mem_load64(dp,j)`） | 6.2 ms → **8.0 ms（慢 29%）** | 内建访存路径比 `vec.get` 更差 |
| `b44_stack_sim` 用 `top` 计数替代 `len(st)` | 13.7 → 13.6 ms（噪声内） | 无收益 |
| `b84_pair_swap` 调整读写顺序 | 2.83 → 2.82 ms（噪声内） | 无收益 |

## 一条重要的口径发现

`b61_cache_scan` 的 1.95× **不是 qlmc 代码质量问题**：本机把 C 侧关掉
自动向量化（`gcc -O2 -fno-tree-vectorize`）后，C 是 **6.2 ms**，与 qlmc 的
**6.2 ms 完全相同**；默认 `-O2` 的 3.1 ms 全部来自 AVX2 向量化。
这与 v4.157/v4.158 对 `b70_lin_search` 的定性是同一类：
**qlmc 是标量编译器，C 侧被自动向量化**。想得到同 ISA 表的口径，
用 `--c-march x86-64-v2`（v4.158 已接好的开关）。

## 验证

| 项 | 结果 |
|---|---|
| 全量基准 | 76/76 跨语言校验通过，校验和与 C 全一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
