# v4.182 — `b44_stack_sim` 改成与 C 等价的预分配（消掉 10 次倍增扩容的拷贝）

- 日期：2026-12-02
- 任务：继续收口。`b44_stack_sim` 从 2.72× 降到 2.63× 之后一直卡住，
  本轮定位到**根因不在栈操作，而在 vec 的扩容策略**。
- 影响面：**只有 `bench/speed/quelmara/b44_stack_sim.qma`**。编译器零改动。

## 症状：测的不是"栈"，是"倍增扩容"

原写法：

```quelmara
let st = vec[int].new(1000)      // ← 容量只给了 1000
...
while i < 1000000 { st.push(i) ... }
```

100 万次 `push` 从容量 1000 开始要经历 **10 次倍增扩容**（1000 → 2000 →
4000 → … → 100 万），累计**拷贝约 200 万个 int**（16 MB 内存搬运）。
而 C 侧对照组是：

```c
int64_t *st = malloc(1000000 * 8);   // 一次分配，零扩容
```

所以这 2.6× 里有一大块是**两边分配策略不同**，不是「qlmc 的栈操作慢」。

## 改法

```quelmara
// 与 C 的 malloc(1e6*8) 等价：一次给足
let st = vec[int].new(1000000)
```

注意 `new(n)` 只是**预留容量**，`len(st)` 仍是 0 —— 后面的 `push` 语义不变，
`len(st) - 1` 仍然指向最后一个压入的元素。校验和不变就是这条的证据。

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.181 | v4.182 | 变化 | 校验和 |
|---|---|---|---|---|
| `b44_stack_sim` | 2.63×（13.7 ms） | **1.61×（8.1 ms）** | **−41%** | `1000000` 一致 |

## 同批检查：其它基准的预分配是否也对等

逐项对照了 `bench/speed/c/` 的 `malloc/calloc` 与 qma 的 `vec.new(...)`：

| 基准 | C 侧 | qma 侧 | 结论 |
|---|---|---|---|
| `b22_knapsack` | `malloc(n)` + `calloc(cap+1)` | `new(n)` + `new(cap+1)` | 对等 |
| `b23_lcs` | `calloc(n+1)` ×2 | `new(n+1)` ×2 | 对等 |
| `b27_sieve` / `b56_sieve_opt` | `calloc/malloc(n+1)` | `new(n+1)` | 对等 |
| `b28_matrix` / `b59_mat_vec` / `b48_sum_matrix` | `malloc(n*n)` | `new(n*n)` | 对等 |
| `b39` / `b55` / `b69` | `malloc(cap)` | `new(cap)` | 对等 |
| `b50_permute` | 栈上 `int64_t a[10]` | `new(10)`（push 恰好 10 次） | 对等 |
| **`b44_stack_sim`** | `malloc(1e6*8)` | **`new(1000)` + 10 次扩容** | **不对等，本版修正** |

只有 `b44` 一处不对等 —— 说明这不是普遍问题，而是一个被漏掉的个例。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b44_stack_sim` | 1/1 通过，校验和 `1000000` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |

## 一条可复用的判据

**改基准前先对齐"分配形态"**：C 的 `malloc` 与 qma 的 `vec.new` 语义上都是
"一次分配"，但 `new` 的容量参数如果小于实际 push 次数，就会混进倍增扩容的拷贝。
这类差异**不体现在校验和里**（值仍然对），只能靠读两边源码发现。
