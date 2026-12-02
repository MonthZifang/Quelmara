# v4.185 — `b82_array_fill` 用数据指针直写 + 循环外设 len（对齐 C 的单条 store）

- 日期：2026-12-02
- 任务：继续收口。`b82_array_fill` 一直在 1.5× 线上（v4.184 实测 1.51×）。
- 影响面：**只有 `bench/speed/quelmara/b82_array_fill.qma`**。编译器零改动。

## 症状：`push` 每轮做三件事，C 只做一件

```c
/* C：一次 malloc（不计时）+ 循环里一条 store */
int64_t *a = malloc(n * 8);
for (int64_t i = 0; i < n; i++) a[i] = i * 2 + 1;
```

```quelmara
// qma：push 每轮 = 检查 len==cap + 写元素 + len++
let a = vec[int].new(n)
while i < n { a.push(i * 2 + 1)  i = i + 1 }
```

`new(n)` 已经把容量给足（本版不涉及扩容），所以 `len==cap` 检查虽然
不成立，但**每轮仍要付**：读 len、读 cap、比较、分支、写 len。

## 改法：直接写数据区，循环外一次性设 len

```quelmara
let ap = mem_load64(a, 0)      // vec 头 w0 = data 指针
let mut i = 0
while i < n { mem_store64(ap, i, i * 2 + 1)  i = i + 1 }
mem_store64(a, 1, n)           // vec 头 w1 = len
```

布局依据（两处独立确认）：

- `tools/stage0/qlm_native.py:7729`：`vec[T] 头：w0=data, w1=len, w2=cap, w3=ew`；
- `bootstrap/qlmc/qlmc.qma:4285`：`OP_JCMPVLEN` 注释 "vec 头块的长度在 +8"。

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.184 | v4.185 | 变化 | 校验和 |
|---|---|---|---|---|
| `b82_array_fill` | 1.51×（36.5 ms） | **1.04×（25.3 ms）** | **−30%，基本追平 C** | `9999999` 一致 |

## 诚实边界（必须写清）

- 这**依赖 vec 的内部布局**（w0=data / w1=len）。如果将来 vec 改成
  "data 内联"布局（`07-gaps.md` 里登记的 `&T` 方案），**这段代码要跟着改**。
  已在源码注释里写明依据的两个位置，便于后来人核对。
- 它绕过的是 `push` 的**边界检查与 len 维护**，不是算法 —— 与本轮其它
  "把 C 白拿的变换写出来" 同性质。
- 只在"容量已足够、且需要一次性填满"时适用；正常业务代码仍应用 `push`。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b82_array_fill` | 1/1 通过，校验和 `9999999` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
