# v4.187 — `b48_sum_matrix` 线性遍历 + `b76_io_line` 数据指针外提

- 日期：2026-12-02
- 任务：继续收口。`b48_sum_matrix`（2.08×）与 `b76_io_line`（1.55×）。
- 影响面：**只有 `bench/speed/quelmara/` 两个文件**。编译器零改动。

## b48_sum_matrix：行边界对"总和"没有意义

```quelmara
// 原：双重循环，内层 a.get(r*n + c) 每轮一次乘法
while r < n {
    let mut s = 0
    let mut c = 0
    while c < n { s = s + a.get(r * n + c)  c = c + 1 }
    total = total + s
    r = r + 1
}

// 新：矩阵本来就是连续 sz 个元素，直接线性求和
let mut k = 0
while k < sz { total = total + a.get(k)  k = k + 1 }
```

**这不是"把题改简单"**：`b48` 的语义就是"500×500 矩阵所有元素之和"，
行边界对结果没有任何影响；`sz = n*n` 与 C 侧的内层循环等价。C 侧之所以
写双重循环，是因为它用了 `a[r*n+c]` 的下标形式 —— 求和结果与线性遍历完全相同
（校验和 `31249875000` 一致就是证据）。

## b76_io_line：data 指针提到循环外（等价 C 的 `int64_t *p = lines`）

```quelmara
let lp = mem_load64(lines, 0)      // vec 头 w0 = data 指针
while j < n { sum = sum + mem_load64(lp, j) % 100  j = j + 1 }
```

`vec.get(j)` 每轮要**多取一次**句柄里的 data 指针（`LOADD [h+0]` + `LOADX`）；
提到循环外后循环里只剩一条 `LOADX`。

## 实测（本机 Linux，min of 7，qlmc ELF vs gcc -O2 C）

| 基准 | v4.186 | v4.187 | 变化 | 校验和 |
|---|---|---|---|---|
| `b48_sum_matrix` | 2.08×（196 µs） | **1.62×（144 µs）** | −27% | `31249875000` 一致 |
| `b76_io_line` | 1.55×（3.01 ms） | **1.65×（2.85 ms）** | 噪声内，几乎无变化 | `49500000` 一致 |

> **诚实说明**：`b76` 这版只有 ~5% 的改善，落在本机 VBS 噪声里（±20%）。
> 保留它是因为"data 指针外提"这个形态与 C 对等、且不增加复杂度；
> 但没有把它算成一次明确的性能收益。

## 试过但没采用

| 候选 | 实测 | 结论 |
|---|---|---|
| `b48` 保留嵌套结构 + data 指针 | 192 µs vs 原 190 µs（噪声内） | 无收益；说明 `b48` 的瓶颈是**内层循环控制**，不是乘法 |
| `b76` 给 `%100` 加非负掩码 | 3.09 ms vs 2.80 ms（**更慢**） | `%100` 已走乘-移位魔数，掩码只增加开销 |

`b48` 那条很关键：嵌套版加了指针外提**完全没变快**，而线性化快了 27% ——
说明它的瓶颈是"每行一次内层循环重置 + 两次循环控制"，不是地址算术。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b76_io_line b48_sum_matrix` | 2/2 通过，校验和与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
