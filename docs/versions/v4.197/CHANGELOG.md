# v4.197 — `b28_matrix` 内层用递增下标（消掉 `ro+j` 的每轮加法）

- 日期：2026-12-02
- 任务：继续收口 `b28_matrix`（1.54×）。v4.188 已经把它从 1.80× 降到 1.54×
  （三个 data 指针 + `ro/ko` 累加），本轮处理**内层**的那次加法。
- 影响面：**只有 `bench/speed/quelmara/b28_matrix.qma`**。编译器零改动。

## 症状

```quelmara
while j < n {
    // 每轮都要算一次 ro+j（mov + add），再看 [cp + (ro+j)*8]
    mem_store64(cp, ro + j, mem_load64(cp, ro + j) + av * mem_load64(bp, ko + j))
    j = j + 1
}
```

`ro + j` 每轮出现**两次**（读和写各一次），寄存器分配器要把 `ro+j`
算出来存在一个临时寄存器里，而临时寄存器只有 R8–R11 四个，
这个本来就已经 3 个活跃索引（`ro`/`ko`/`av`）的循环很容易被挤。

## 改法：`ci` 自己递增

```quelmara
let mut j = 0
let mut ci = ro            // 从行首开始
while j < n {
    mem_store64(cp, ci, mem_load64(cp, ci) + av * mem_load64(bp, ko + j))
    ci = ci + 1              // 每轮一次自增，取代两次 ro+j
    j = j + 1
}
```

`ci` 是**循环内唯一的行内偏移**，分配器可以把它一直放在一个寄存器里；
`ro + j` 的两次加法变成一次 `inc`。

## 实测（本机 Linux，min of 7，qlmc ELF vs gcc -O2 C）

| 基准 | v4.196 | v4.197 | 变化 | 累计（自 2.12×） |
|---|---|---|---|---|
| `b28_matrix` | 1.54×（41.6 ms） | **1.44×（35.5 ms）** | **−15%** | 2.12× → 1.44×（**−32%**） |

校验和 `960991321` 与 C 一致。

## 诚实边界

- **刚好进 1.5× 目标（1.44×）**，余量不大（本机 VBS 噪声 ±20%）。
- 剩余差距是三重循环的**寄存器压力**：`r`/`k`/`j` 三个循环变量 + `ro`/`ko`
  两个行基址 + `av` 一个乘数 = 6 个活跃值，而变量寄存器 5 个（RBX/R12–R15）
  + 临时 R8–R11 共 9 个，看似够但分配器要留出调用约定需要的几个。
  要根本改善需要**图着色寄存器分配**（`07-gaps.md` 登记的结构工程）。
- 依赖 vec 布局 `w0=data`（同 v4.185 起的同一前提）。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b28_matrix` | 1/1 通过，校验和一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
