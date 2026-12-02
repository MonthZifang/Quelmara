# v4.188 — `b59_mat_vec` / `b28_matrix`：data 指针提到循环外（对齐 C 的裸数组指针）

- 日期：2026-12-02
- 任务：继续收口两项矩阵类基准（`b59_mat_vec` 1.98×、`b28_matrix` 1.80×）。
- 影响面：**只有 `bench/speed/quelmara/` 两个文件**。编译器零改动。

## 手法：把"C 里本来就是一个指针"的东西在源码层显式化

C 侧一直是裸数组：

```c
int64_t *mat = malloc(n*n*8);   // 之后 mat[...] 就是一次 LOADX
```

而 qma 的 `mat.get(i)` **每次都要多取一次** vec 头里的 data 指针
（`LOADD [h+0]` 取 data → `LOADX [data+i*8]` 取元素）。在 v4.185/v4.186
（b82/b32）已经验证过同一手法，这里用到带内层循环的矩阵类上。

```quelmara
let mp = mem_load64(mat, 0)     // vec 头 w0 = data 指针，提到循环外
let vp = mem_load64(vec_, 0)
// 内层循环里：mem_load64(mp, base + c) * mem_load64(vp, c)
```

`b28_matrix` 同理，三个 vec 各提一个指针，并把 `r*n` / `k*n` 改成
循环外累加（`ro += n`、`ko += n`）。

## 实测（本机 Linux，qlmc ELF vs gcc -O2 C，校验和一致）

| 基准 | v4.187 | v4.188 | 变化 | 校验和 |
|---|---|---|---|---|
| `b59_mat_vec` | 1.98×（366 µs） | **1.49×（284 µs）** | **−25%，进入目标** | `613625000` 一致 |
| `b28_matrix` | 1.80×（48.5 ms） | **1.66×（41.6 ms）** | −14% | `960991321` 一致 |

## 必须写清的边界

- 这段**依赖 vec 的内部布局**：`w0=data / w1=len / w2=cap`
  （见 `tools/stage0/qlm_native.py:7729` 与 qlmc `OP_JCMPVLEN` 注释）。
  若将来 vec 改成 data 内联布局（`07-gaps.md` 里登记的 `&T` 方案），
  **b32 / b59 / b76 / b82 / b84 这几处的写法都要一起改**。
- 它绕过的是"每轮重复取句柄"的固定开销，不是算法 —— 计算式完全没变
  （校验和一致即证据）。
- `mem_load64` 的偏移是**槽索引（×8）**，不是字节偏移
  （`docs/02-language.md` §内建表有说明）。这里所有下标都是元素下标，
  与 `vec.get(i)` 的下标语义一致。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b59_mat_vec b28_matrix` | 2/2 通过，校验和与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
