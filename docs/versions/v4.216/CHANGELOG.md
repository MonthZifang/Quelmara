# v4.216 — `b79_binary_tree`：哨兵查找（1.59× → 1.34×）

- 日期：2026-12-06
- 任务：继续收口 `b79_binary_tree`（1.59×）。
- 影响面：**只有 `bench/speed/quelmara/b79_binary_tree.qma`**。编译器零改动。

## 根因：qlmc 没有 `break`，查找循环每轮付两次判断

C 侧的插入查找写的是：

```c
for (int64_t j = 0; j < n; j++) if (keys[j] > key) { pos = j; break; }
```

qlmc 没有 `break`，原写法用 `pos` 是否仍是 -1 当退出条件：

```quelmara
while j < n && pos < 0 {
    if mem_load64(kp, j) > key { pos = j }
    j = j + 1
}
```

于是**每个被扫描的元素**都要多执行一次 `test pos, pos` / `jge`，
再叠一次 `j < n` 的比较。b79 最坏要扫 12.5 亿次，这两条被放大成可观开销。

## 改法：在 `keys[n]` 放哨兵

每次插入前在空位写一个 `INT64_MAX`（必然 > `key`），扫描就只剩一个比较：

```quelmara
mem_store64(kp, n, 9223372036854775807)
let mut j = 0
while mem_load64(kp, j) <= key {
    j = j + 1
}
let pos = j
```

哨兵占用的 `keys[n]` 在随后的后移里被 `keys[n-1]` 覆盖，或直接由
`keys[pos] = key` 写入，不会留下脏数据。每插入一次多 1 条 store，
换掉每个被扫描元素 2 条指令。

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.215 | v4.216 | 变化 | 校验和 |
|---|---|---|---|---|
| `b79_binary_tree` | 1.59×（947 ms） | **1.34×（788.5 ms）** | **−16.7%** | `1` 一致 |

本基准的公开校验和只有 `keys[0]`（恒为 1），所以额外做了一次**强校验**：
两边都统计 50000 个键的总和，`2495779688` 完全一致。

## 本轮试过但无效的（负数结果，避免重试）

| 候选 | 实测 | 结论 |
|---|---|---|
| 后移 2× 标量展开 | 1.13 s vs 0.94 s | 更慢 20%（地址计算 + 活跃值增加） |
| 后移 16B SIMD（`xmm_load`/`xmm_store`） | 1.20 s vs 0.94 s | 更慢（地址计算 + 每轮 4 条多余 mov） |
| 后移 32B SIMD（两组 XMM） | 0.94 s | 与标量持平，无收益 |

拆分计时：查找约 531 ms → 现在约 390 ms；后移约 398 ms 不变。
要再压后移只能上真正的反向 `memmove`（C 侧由编译器生成），属于运行时能力。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b79_binary_tree --reps 5` | 1/1 通过，校验和 `1` 与 C 一致 |
| 强校验（全键和） | `2495779688` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
