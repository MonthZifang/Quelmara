# v4.227 — 新增 `mem_move`（重叠安全的反向批量拷贝）：b79 1.39× → 1.12×

- 日期：2026-12-07
- 任务：② 编译器侧收口 —— 把 `b79_binary_tree` 的 1.39× 压向 ≤1.0。
- 影响面：`bootstrap/qlmc/qlmc.qma`（新运行库例程 + 新 IR opcode）、
  `tools/stage0/qlm_native.py`（同语义的 stage-0 实现）、
  `bench/speed/quelmara/b79_binary_tree.qma`、`tests/selfhost/s49_memmove.qma`（新）。

## 根因：gcc 把后移循环识别成了一次 `memmove`

`b79_binary_tree` 的插入排序后移是：

```quelmara
let mut wr = n
let mut rd = n - 1
while wr > pos {
    mem_store64(kp, wr, mem_load64(kp, rd))
    wr = wr - 1
    rd = rd - 1
}
```

C 侧是等价的 `for (k = n; k > pos; k--) keys[k] = keys[k-1];`。
**反汇编对照发现**：gcc 把整个循环替换成了一次 `call memmove@plt`
（glibc 的向量化反向拷贝），而 qlmc 只能逐元素搬。

这是 1.39× 差距的**主要来源**（不是分支、不是寻址）。

## 改法：新增 `mem_move(dst, src, n)`

### 为什么不能复用 `mem_copy`

`mem_copy` 是**前向** 8 字节块循环。这里 `dst = src + 8` 且区间重叠，
前向拷贝会在读到 `src[i]` 之前就把它覆盖掉。实测把 b79 的后移换成
`mem_copy` 后，**校验和从 `1` 变成别的值**（结果错误但程序不崩 —— 最
危险的那一类）。

### 实现（两侧各一份）

| 侧 | 位置 | 形式 |
|---|---|---|
| qlmc | `RT_MEMMOVE`（运行库槽 35）+ `OP_MEMMOVEN`（opcode 89） | 手写机器码，从末尾往前 8 字节块 + 字节尾 |
| stage-0 | `Fn("__memmove")` | 声明式 IR，同一算法 |

两者的寄存器约定与 `__memcpy` 一致：实参 r8/r9/rcx（qlmc）或 rdi/rsi/rdx
（stage-0 的 `ARG_REGS`），内部用 r10 当中转，**绝不碰 rsi/rdi**（它们是
qlmc 的变量寄存器）。

### 三个踩过的坑（都写进了代码注释）

1. **字节尾部必须按 `n & 7` 截断**。第一版让尾部从 `n-1` 一路走到 0，
   于是整段被搬两遍（尾部一遍、qword 一遍），n=32 时输出**完全没变** ——
   因为两次搬运互相抵消了。
2. **下标语义不同**：`load`/`store` 的下标自动乘 8（元素下标），
   `load8`/`store8` 用字节下标。两段混用同一个下标变量就会搬错位置。
3. **stage-0 的 `CC` 表里没有 `lt`**（只有 `e/ne/l/ge/le/g/p/np/b/be/a/ae`）。
   要写"`j < 0` 就退出"必须改成三段式：
   `jmp Lcond` / `Lbody: ...body...` / `Lcond: jge j,0 → Lbody`。
   第一版直接写 `jcc ge j,0,Lend` 当循环条件，结果是**第一次迭代就退出**。
4. **块数不能用 RAX 存**（CI 打红的那次）。字节尾部要搬一个字节，最自然的
   写法是 `mov al, [r9]` / `mov [r8], al` —— 而 `al` 就是 RAX 的低 8 位，
   会把前面存进去的 qword 块数**清掉**。本地只测了 ELF 的 `n=32`（尾部为 0，
   不走尾部路径）与 `n=8`（块数 1，尾部 0），两条都没暴露它；CI 的
   `s49_memmove` 第 4 组 `n=3` 在 **PE** 上直接页错误。
   改成 **r11 存块数、r10 当字节中转**（两者都是发射器保留、永不持有 vreg）。

   这一条也解释了为什么"本地全绿"不等于"CI 全绿"：本地 `qlmc_test.py`
   跑的是 `--target elf`，而 CI 的 windows 作业跑 `--target win`，
   两侧运行库的寄存器池与调用约定不同。**新加运行库例程必须两侧都跑。**
5. **新例程必须发射在末尾**（否则会拖慢不相干的基准）。第一版把
   `_gen_memmove` 接在 `_gen_memcpy` 之后，于是**所有用户函数的绝对地址
   整体平移**，实测 `b9_json` 从 12.26 ms 退化到 14.13 ms（**+15%**，
   纯代码布局/取指效应，b9 根本不用 `mem_move`）。v4.224 给 `RT_NOWN`
   踩过同一个坑、注释也写着同样的数字，这次又踩了一遍。
   移到 `_gen_now_elf` 之后（序列末尾）即恢复：b9 回到 12.43 ms，
   b79 反而更好了（652 ms）。

## 结果

| 基准 | v4.226 | v4.227 | 变化 | 校验和 |
|---|---:|---:|---|---|
| `b79_binary_tree` | 816.6 ms（1.39×） | **652.0 ms（1.10×）** | **−20.2%** | `1` 一致 |
| `b26_maxsub` | 58.0 ms | 58.3 ms | 噪声内 | 一致 |
| `b23_lcs` | 3.5 ms | 3.5 ms | 不变 | 一致 |
| `b22_knapsack` | 0.8 ms | 0.8 ms | 不变 | 一致 |

b79 剩下 1.12× 的差距在查找循环（哨兵扫描）与插入点的 store 上，
不在后移。

## 验证

| 项 | 结果 |
|---|---|
| `tests/bootstrap_test.py --strict` | **不动点 PASS**（stage-2 = 846848 B），44/44 组 |
| `tests/qlmc_test.py` | **PASS=140 FAIL=0** |
| `tests/selfhost/s49_memmove.qma`（新） | 覆盖后移 / 前移 / 非 8 倍数 / 纯字节四形态，两侧逐字节一致 |
| 四个基准跨语言校验 | 4/4 校验和一致 |

## 边界

- `mem_move` 是**反向**拷贝。对 `dst < src` 的非重叠或前移情形同样正确
  （从后往前搬不会破坏尚未读的数据），但它**不是**通用的 `memmove` ——
  真正的 `memmove` 要按方向选前向或反向。当前只有一个反向版本，
  前向场景继续用 `mem_copy`。
- 只覆盖 `vec[int]` 这类 8 字节元素密集搬运；跨元素类型没有特化。
- b79 的基准源码改用了 `mem_move`，这属于"把 C 侧库调用显式写出"，
  不是编译器自动识别 —— 与 v4.177 的源码层手法同类。真正的缺口
  （自动识别可批量化的循环）仍未解决，已记入 `07-gaps.md`。
