# v4.210 — `b72_sort_insert`：读/写位置各用一个计数器，消掉每轮的偏移运算（1.66× → 1.46×）

- 日期：2026-12-02
- 任务：继续收口 `b72_sort_insert`（1.66×）。
- 影响面：**只有 `bench/speed/quelmara/b72_sort_insert.qma`**。编译器零改动。

## 诊断：反汇编显示每轮多两条 `mov+sub`

```asm
; 改前（内层循环）
eb2:  mov  r8, rbx          ; ← r8 = w
eb5:  sub  r8, 0x1          ; ← r8 = w-1     ← 每轮两条
eb9:  mov  r8, [r14+r8*8]   ; 读 a[w-1]
...
ed0:  mov  [r14+rbx*8], rcx ; 写 a[w]
```

C 侧是 `a[y]` / `a[y+1]`，gcc 用 `[rbx*8-8]` / `[rbx*8]` 的**位移寻址**，
一次都不用算 `y±1`。qlmc 不做这个变换，所以每轮都要 `mov + sub`。

## 改法：读位置和写位置各用一个计数器

```quelmara
let mut y = x - 1      // 读位置：递减
let mut wp = x         // 写位置：递减
while go == 1 && y >= 0 {
    let ay = mem_load64(ap, y)
    if ay > key {
        mem_store64(ap, wp, ay)   // 写 wp
        y = y - 1
        wp = wp - 1               // 两个都是纯 dec
    } else { go = 0 }
}
mem_store64(ap, wp, key)
```

每轮从"`mov+sub` 算 `w-1`"变成"两个 `dec`"，且 `a[y]` / `a[wp]` 都是
**无位移的直接寻址**。

## 实测（本机 Linux，min of 9，qlmc ELF vs gcc -O2 C）

| 基准 | v4.209 | v4.210 | 变化 | 校验和 |
|---|---|---|---|---|
| `b72_sort_insert` | 1.66×（28.0 ms） | **1.46×（24.6 ms）** | **−12%，进入目标** | `5` 一致 |

## 试过但无收益

| 候选 | 实测 | 结论 |
|---|---|---|
| `b11_nqueens` 把 data 指针（**int**）而不是 vec 句柄传进递归 | 1167 ms vs **1068 ms**（原） | **更慢 9%，未采用**。多传一个 `int` 形参反而增加调用约定开销；且原写法里 `col.get(k)` 的 `LOADD` 已被装载外提覆盖 |
| `b72` 抽成 `swap2` 辅助函数 | （v4.209 在 b50 上验证）198 vs 121 ms | 函数调用建帧太贵，**必须就地内联** |

## 为什么这条值得记

反汇编里 `mov + sub` 两条指令，在**每轮都执行的内层循环**里就是
每轮 2 条。`b72` 内层约 2500 万次迭代 → 5000 万条指令的差距。
这与 v4.197（`b28` 内层 `ro+j` → `ci` 自增）是**同一类**：
**把"每轮算一次偏移"改成"维护一个自增/自减计数器"**。

判据：**看反汇编里内层循环有没有 `mov X, Y` + `sub/add X, imm`
紧跟着一次寻址** —— 有就说明地址算术没被强度削减。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b72_sort_insert` | 1/1 通过，校验和 `5` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
