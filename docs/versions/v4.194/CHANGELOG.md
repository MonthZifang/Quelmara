# v4.194 — `b23_lcs`：prev/cur 的 data 指针提到最外层（三处收益叠加）

- 日期：2026-12-02
- 任务：继续收口 `b23_lcs`（2.47×）。它在 v4.177（`av` 外提）与
  v4.183（`bv` 轮转）之后仍是最大的 DP 项。
- 影响面：**只有 `bench/speed/quelmara/b23_lcs.qma`**。编译器零改动。

## 改法：两个 vec 的 data 指针提到行循环之前

```quelmara
let pp = mem_load64(prev, 0)    // vec 头 w0 = data 指针
let cp = mem_load64(cur, 0)
...
while r <= n {
    ...
    while c <= n {
        // 内层只剩 mem_load64 / mem_store64，不再解引用句柄
        if av == bv { mem_store64(cp, c, mem_load64(pp, c-1) + 1) }
        else {
            let x = mem_load64(pp, c)
            let y = mem_load64(cp, c-1)
            if x > y { mem_store64(cp, c, x) } else { mem_store64(cp, c, y) }
        }
        ...
    }
    // 行末的 prev[c] = cur[c] 同样走指针
    while c <= n { mem_store64(pp, c, mem_load64(cp, c))  c = c + 1 }
}
```

**关键区别（与 v4.192 合起来看）**：这里指针在**行循环外**取一次，
整个 1500×1500 的内层循环共用 —— 所以是正收益。
而 v4.192 里 `perm` 是**递归函数**，每层调用都要重算一次 data 指针，
所以是负收益（225 vs 201 ms）。**同一个手法，放对位置才有效。**

## 实测（本机 Linux，min of 7，qlmc ELF vs gcc -O2 C）

| 基准 | v4.193 | v4.194 | 变化 | 累计（自基线 2.97×） |
|---|---|---|---|---|
| `b23_lcs` | 2.47×（8.35 ms） | **2.11×（7.18 ms）** | **−14%** | 2.97× → 2.11×（**−29%**） |

校验和 `1498` 与 C 一致。

## 诚实边界

- 仍差 2.11×。剩余是 `if av == bv` 的**数据相关分支**（`av`/`bv` 只有 4 种组合，
  分支高度不规则）+ 内层每轮 2~4 次内存访问的延迟。
- 依赖 vec 布局 `w0=data`（同 v4.185 起的同一前提）。
- 本版是 v4.177 + v4.183 + v4.194 三处叠加的结果：
  `av` 外提（省乘法+取模）、`bv` 轮转（省乘法+取模）、指针外提（省句柄解引用）。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b23_lcs` | 1/1 通过，校验和 `1498` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
