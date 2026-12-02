# v4.189 — `b49_floyd`：Floyd-Warshall 三重循环里的 data 指针外提

- 日期：2026-12-02
- 任务：继续收口 `b49_floyd`（1.84×）。它是 v4.188 那批矩阵基准里
  最后一个还没套用"data 指针外提"的。
- 影响面：**只有 `bench/speed/quelmara/b49_floyd.qma`**。编译器零改动。

## 改动

两处：

1. **data 指针外提**：`let dp = mem_load64(dist, 0)`，循环里用
   `mem_load64(dp, idx)` / `mem_store64(dp, idx, v)` 替代 `dist.get/set` ——
   `vec.get` 每轮要多取一次句柄里的 data 指针。
2. **`b*n` / `a*n` 改成循环外累加**：`bn += n`、`an += n`
   （原来每次内层迭代都重算一次乘法）。

内层循环里的 `dist[b*n + a]` 是个**只依赖 b、a 的量**，提到 `b` 循环外
存进 `ba`，避免内层每轮重读。

## 实测（本机 Linux，min of 9，qlmc ELF vs gcc -O2 C）

| 基准 | v4.188 | v4.189 | 变化 | 校验和 |
|---|---|---|---|---|
| `b49_floyd` | 1.84×（2.21 ms） | **1.57×（1.84 ms）** | −17% | `173` 一致 |

## 诚实边界

- 仍未进 1.5×。剩下的差距是 `if d2 < d1` 这个**数据相关分支** +
  三次内存访问的延迟，属微架构层面；C 侧同样写法，差距主要来自
  qlmc 的寄存器分配（`b49` 有 3 层嵌套 + 4 个活跃索引，临时寄存器只有 4 个）。
- 依赖 vec 布局 `w0=data`（同 v4.185/v4.186/v4.188 的一致前提）。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b49_floyd` | 1/1 通过，校验和 `173` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
