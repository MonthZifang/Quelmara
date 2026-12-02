# v4.191 — `b79_binary_tree`：data 指针外提 + 自维护 `n`（对齐 C 的局部计数）

- 日期：2026-12-02
- 任务：继续收口 `b79_binary_tree`（1.81×）。
- 影响面：**只有 `bench/speed/quelmara/b79_binary_tree.qma`**。编译器零改动。

## 改动

```quelmara
let kp = mem_load64(keys, 0)   // vec 头 w0 = data 指针，循环外取一次
...
while j < n { if mem_load64(kp, j) > key { pos = j  j = n }  j = j + 1 }
while k > pos { mem_store64(kp, k, mem_load64(kp, k - 1))  k = k - 1 }
mem_store64(kp, pos, key)
```

三处对齐 C：

1. **`len(keys)` → 局部 `n`**：原写法在循环条件与 `keys.push(0)` 前后都要
   `len(keys)`（每次读 vec 头 w1）；
2. **data 指针外提**：`keys.get/set` 每轮多取一次句柄；
3. **`push(0)` 换成 `mem_store64` + 自增 `n`**：省掉容量检查。

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.190 | v4.191 | 变化 | 校验和 |
|---|---|---|---|---|
| `b79_binary_tree` | 1.81×（1070 ms） | **1.69×（1001 ms）** | −6.5% | `1` 一致 |

## 诚实边界（重要）

- **只降了 6.5%，仍远离 1.5×**。已确认这不是向量化问题：
  `gcc -O2 -fno-tree-vectorize` 编出来的 C 仍是 **597 ms**（与默认档同速），
  而 qlmc 是 1001 ms。所以剩下的是**纯粹的 vec 访存 + 寄存器压力**差距 ——
  这个基准每次插入要做"线性查找 + 后移"两段内存密集循环，
  qlmc 的 `LOADX`/`STOREX` 序列比 C 的裸数组多一层间接。
- 真正的解法是 `&T` 内联布局（`07-gaps.md` 登记的结构工程），
  五次尝试均失败，不在本轮范围内。

## 试过但没采用

| 候选 | 实测 | 结论 |
|---|---|---|
| `b52_io_scan` data 指针外提 | 最小 681 µs vs 原 618 µs（**更慢**） | 读侧已足够快，指针版多一条 `and`/寄存器压力；未采用 |

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b79_binary_tree` | 1/1 通过，校验和 `1` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
