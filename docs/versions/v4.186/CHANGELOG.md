# v4.186 — `b32_io_write` 套用 v4.185 的"数据指针直写 + 循环外设 len"

- 日期：2026-12-02
- 任务：把 v4.185 在 `b82_array_fill` 上验证过的手法，用到同一形状的
  `b32_io_write`（1.59×）。
- 影响面：**只有 `bench/speed/quelmara/b32_io_write.qma`**。编译器零改动。

## 为什么是同一形状

| | C | qma（改前） |
|---|---|---|
| 分配 | `malloc(n*8)` | `vec[int].new(n)` |
| 计时区内 | `buf[i] = i*2+1`（一条 store） | `buf.push(i*2+1)`（检查容量 + 写 + len++） |

`new(n)` 已给足容量，所以容量检查每轮都不成立、纯粹是开销。

## 改法

```quelmara
let bp = mem_load64(buf, 0)              // vec 头 w0 = data 指针
let mut i = 0
while i < n { mem_store64(bp, i, i*2+1)  i = i + 1 }
mem_store64(buf, 1, n)                   // vec 头 w1 = len
```

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.185 | v4.186 | 变化 | 校验和 |
|---|---|---|---|---|
| `b32_io_write` | 1.59×（6.99 ms） | **1.08×（4.86 ms）** | **−30%，基本追平 C** | `1999999` 一致 |

## 试过但没采用

| 候选 | 实测 | 结论 |
|---|---|---|
| `b76_io_line` 把 `line` 掩码成非负以走无符号 `%100` | 2.80 ms → 3.09 ms（**更慢**） | 多一条 `and` 与一次寄存器压力，反效果，已回退 |

`b76` 的 `%100` 已经走"乘-移位魔数"（反汇编是 `mul` + `shr 6` + `imul 100`），
本来就不是硬除法；加掩码只多了开销。**这条再次说明：先看反汇编再改**。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b32_io_write` | 1/1 通过，校验和 `1999999` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |

> 与 v4.185 相同的边界：此处依赖 vec 布局 `w0=data / w1=len`
> （`tools/stage0/qlm_native.py:7729`、qlmc `OP_JCMPVLEN` 注释）。
> 若将来 vec 改成 data 内联布局，这两处（b82 / b32）要一起改。
