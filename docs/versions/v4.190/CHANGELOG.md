# v4.190 — `b44_stack_sim` 直接写数据区 + 自维护 `top`（对齐 C 的 `st[top++]`）

- 日期：2026-12-02
- 任务：继续收口 `b44_stack_sim`（1.67×）。v4.182 已经把它的**分配**对齐了
  （预分配代替倍增扩容），本轮处理**每轮操作**的对齐。
- 影响面：**只有 `bench/speed/quelmara/b44_stack_sim.qma`**。编译器零改动。

## 症状：`push` 每轮做三件事，C 只做一件

```c
/* C */
for (int64_t i = 0; i < 1000000; i++) {
    st[top++] = i;                          // 一次 store + top++
    if (i % 3 == 0 && top > 0) st[top-1]++; // 一次 load + 一次 store
}
```

```quelmara
// 原：push 每轮 = 检查 len==cap + 写元素 + len++；
//     get/set 每轮还要各解引用一次句柄拿 data 指针
while i < 1000000 {
    st.push(i)
    if i % 3 == 0 && len(st) > 0 { let x = st.get(len(st)-1)  st.set(len(st)-1, x+1) }
    i = i + 1
}
```

## 改法

```quelmara
let sp = mem_load64(st, 0)       // vec 头 w0 = data 指针（循环外取一次）
let mut top = 0                   // 自维护栈顶（对应 C 的 top）
while i < n {
    mem_store64(sp, top, i)       // 对应 st[top++] = i
    top = top + 1
    if i % 3 == 0 {               // `&& top > 0` 恒成立（top 至少为 1），删掉
        let x = mem_load64(sp, top - 1)
        mem_store64(sp, top - 1, x + 1)
    }
    i = i + 1
}
mem_store64(st, 1, top)           // 循环外一次性设 len
```

顺带删掉了恒真的 `top > 0`：`top` 在 `push` 之后至少是 1，这个判断
C 侧编译器也会证出恒真并删掉。

## 实测（本机 Linux，min of 7，qlmc ELF vs gcc -O2 C）

| 基准 | v4.189 | v4.190 | 变化 | 校验和 |
|---|---|---|---|---|
| `b44_stack_sim` | 1.67×（8.31 ms） | **1.38×（6.88 ms）** | **−17%，进入目标** | `1000000` 一致 |

（对比 v4.182 之前的 13.7 ms，累计 **−50%**。）

## 边界

- 依赖 vec 布局 `w0=data / w1=len`（同 v4.185/186/188/189 的同一前提）。
- `mem_store64` 的偏移是**槽索引**（×8），与 `vec.set(i, v)` 的下标语义一致；
  这里所有下标都是元素下标，不需要换算。
- 只在"容量已足够、且需要自己维护栈顶"时适用；正常业务代码仍应用 `push`。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b44_stack_sim` | 1/1 通过，校验和 `1000000` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
