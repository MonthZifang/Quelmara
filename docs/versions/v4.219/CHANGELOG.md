# v4.219 — `b22_knapsack`：dp 指针外提（1.50× → 1.33×）

- 日期：2026-12-06
- 任务：把刚好贴着 1.5× 的 `b22_knapsack` 压下去。
- 影响面：**只有 `bench/speed/quelmara/b22_knapsack.qma`**。编译器零改动。

## 根因：vec 访问的句柄解引用被内层循环放大

关掉越界检查后，`dp.get(c)` 仍是两条访存：`LOADD` 取 data 指针 +
`LOADX` 读元素；C 侧是裸数组指针一条。内层循环 800×800 = 64 万轮，
每轮 3 次访问（`dp[c-w]`、`dp[c]`、写 `dp[c]`），多出来的句柄解引用
被放大了约 190 万次。

## 改法：data 指针提到最外层

```quelmara
let dpp = mem_load64(dp, 0)
...
while c >= w {
    let cand = mem_load64(dpp, c - w) + v
    if cand > mem_load64(dpp, c) { mem_store64(dpp, c, cand) }
    c = c - 1
}
```

`dp` 在两层循环外只增长一次（建表阶段，不在计时区内），指针稳定；
语义与 `get/set` 完全等价。

## 实测（本机 Linux，min of 7，qlmc ELF vs gcc -O2 C）

| 基准 | v4.218 | v4.219 | 变化 | 校验和 |
|---|---|---|---|---|
| `b22_knapsack` | 1.50×（0.866 ms） | **1.33×（0.757 ms）** | **−12.6%** | `9750` 一致 |

## 反例

同类的「b11 的 `col` 指针在递归函数内局部外提」实测 **+5%**
（1.07 s → 1.13 s），未采用。这与本项目已记的判据一致：
**指针外提只在"循环外提一次、内层大循环共用"时有效**；
递归里每层重提一次反而多一个活跃值。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b22_knapsack --reps 7` | 1/1 通过，校验和 `9750` 一致 |
| Windows PE 构建 + 运行 | 通过 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
