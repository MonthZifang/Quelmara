# v4.295 — `mem_free` 空闲链：方案定稿 + 两个架构级发现（**不改编译器**）

- 日期：2026-12-13
- 版本：v4.295（base `ed4418c` = v4.294b）
- 任务：`07-gaps §7.62` 的最后一条已知语义分叉（`mem_free` 不回收 vs stage-0 空闲链）。
- **交付方式：方案 + 契约 + 实现期发现的完整留档，未合入编译器改动。**
  原因见 §四（实现到一半踩到两个硬问题，按"改动面大先审、不硬推"的纪律收口）。

## 一、方案（下一版可直接照做）

**语义（照 stage-0 的 `__alloc`/`__free`）**：仅当程序用过 `mem_free` 时启用 ——
所有分配按 **32 字节上取整**；`cls = n/32 - 1`；仅 `1 <= cls < FREE_CLASSES(32)`
（64..1024 B）进空闲链（头插/弹链），其它尺寸丢弃；`__free` 与 `__alloc`
**共用同一把自旋锁**（bss+8）；空闲链头 32×8B 放 `.bss`（`BSS_SIZE += 256`）。

**RT_ALLOC 生产点分类（关键边界）**：空闲链是**分配器级**的，不是调用点级 ——
50+ 处 `RT_ALLOC` **没有一处需要"选择进链"**，需要分类的是**谁会去 free**：

| 类别 | 站点 | 进链？ |
|---|---|---|
| 用户显式分配 `mem_alloc` | `bn == "mem_alloc"` | ✅ **唯一"生产"回收块的来源**（由 `mem_free` 配对） |
| std 里成对 alloc/free（slab 等） | 走同一个 `mem_free` | ✅ 生产 |
| **返回值 / arena 语义**（所有权交给调用方/程序，运行时不再持有） | substr、str_cat、vec/map 头与数据、`args()`、`print(f64)` 格式化缓冲、`parfor` 句柄数组、spawn 记录、`read_text`/`tcp_recv`/`udp_recvfrom` 缓冲 | ❌ **不生产**（没人释放它们的指针）；但会**消费**回收块 —— 安全（块是程序自己声明死亡的） |
| **网络/系统内建临时**（sockaddr/timeval/WSA/getaddrinfo ~40 处） | `_bi_tcp_*`/`_bi_udp_*`/`tcp_peer_raw`/`tcp_connect`… | ❌ 暂不生产（现状是泄漏；成对 free 属独立优化） |
| `now_ns` | v4.282 已改帧槽 | — 不再分配 |

**判据一句话**：只有 `mem_free(p,n)` 的 `p` 进链；**所有权交出去的块永不进链**。

## 二、发现 1（架构级，必须记住）：运行库在 lowering **之前**发射

`main()` 的固定顺序：先发「入口 + 运行库」，**再** spawn worker 做 lowering + 发函数体
（函数体必须接在运行库之后）。因此：

> **任何"按 lowering 期信息决定要不要发射运行库"的设计都行不通**，
> 必须在发射运行库**之前扫 AST**（或 parse 期记录）判定。

`_ast_uses_free(nodes, names)` 就是正解形状：`E_CALL` 的 `nd.a` 是名字 id
（与 `assert` 的识别方式一致），线性扫一遍即可。

**第一版的失败形态（比 bug 本身值钱）**：
从 `mem_free` 降级里置 `uses_free` → `_gen_alloc` 发射时读不到 → 快路径和 `__free`
都没发射，而 IR 里已经有 `CALLRT RT_FREE` → 修复表把 `rt_pos[RT_FREE]` 的初值
**0** 填进 rel32 → **`call 0` = 跳回入口点、重入 main** → 无限分配 → **栈溢出**。
**与 v4.254 完全同一失败形态**（那次是 `parfor` 无条件发 `CALLRT RT_NCORES`
而 PE 侧没生成该例程）。⇒ 加运行库例程时，**发射点与引用点必须同时存在**，
且要检查 `rt_pos` 初值语义（本仓三条编译路径里两条用 -1 哨兵、`main()` 那条用 0，
本身就是隐患）。已写进 `04-compiler.md` §7.1。

## 三、发现 2：手写机器码的 REX 位方向（**同类错误第二次**）

v4.295 实现时把 `lea rdx,[rip+bss]` 写成 `_b(0x4C)`（REX.**R**）→ 实际编成
**`lea r10`**，后续仍按 `rdx` 取基址 → 空闲链写到垃圾地址。

**这与 v4.291 的 P0 一模一样**：`mov r8,1` 写成 `4C C7 C0`（REX.R）→ 实为 `mov rax,1`
→ 自旋锁的 r8 从未初始化 → 锁失效。**同一个根因：REX 位的方向/扩展对象搞错。**

规则（已写进 `04-compiler.md` §10）：

```
REX = 0x40 | (W<<3) | (R<<2) | (X<<1) | B
  R 扩展 ModRM.reg（寄存器操作数）；opcode 扩展位（C7 /0 的 /0）**不受它影响**，此时 R 必须 0
  B 扩展 ModRM.r/m、ModRM.base、或 opcode 里的 reg 低 3 位
  X 扩展 SIB.index
⇒ "用 r8–r15 作 r/m 或 base"要的是 **B（0x41）**，不是 R（0x44）
```

**更好的做法**：别手写 `lea`/`mov reg,imm` —— 用现成助手（`_mov_imm`、`_mov_rr`、
`OP_BSSADDR`/`OP_LEA`/`_lea_*`）。**每多一次手写，就多一次 REX 风险**；
手写时先注释出 ModRM 三段与 REX 位，改完**反汇编核对**。

## 四、为什么这一版不改编译器

实现到第二版时仍有两个未定位/未修的点：① `lea` 的 REX 位（已定位，1 行）；
② **uses_free 路径下连续 `mem_alloc(64)` 返回同一地址**（bump 游标不前进）——
反汇编里游标的 load/store 都对，根因未定位。这条改动动的是**所有分配**的路径
（编译器自身构建 + `std` 全部容器），在没把 ② 定位前合入风险过高。
按纪律：**只交方案与留档，不硬推。**

## 五、契约（`07-gaps §7.62.1`，以此为准）

`qlmc` 与 stage-0 在 `mem_free` 上**唯一保证的是接口形状**：

| 项 | 契约 |
|---|---|
| 签名 | `mem_free(p, n)`，两个实参都必须给 |
| 副作用 | **允许**空操作（qlmc）；stage-0 会真回收。二者都**不**保证 `p` 可再读写 |
| 复用 | **不保证** `mem_alloc(同尺寸)` 返回同一块（qlmc 不保证、stage-0 保证） |
| 可移植写法 | 释放后**不再使用**该块；**任何依赖复用地址的程序都不可移植** |

⇒ `t40_mem` 的 `assert(b == a, "free list reuse")` 是**不可移植断言**（钉的是
stage-0 实现细节），`t40_mem` **不进** `CASES`。可移植写法：改成"释放后不再读写"，
或只检查 `mem_alloc` 返回非 0 且不与在用块重叠。

## 六、本版留下的资产（下一版直接用）

- `build/qlmc_base.exe`：从 HEAD 冷编的**改前基线**（5m13s）——改前必红与 bench 对比用。
- **改前必红已确认**：基线产物跑 `tests/t40_mem.qma` → `assert failed: free list reuse`。
- **bench 基线（8 项，min of 5，ms）**：`b5_string 71.6 / b6_hash 36.6 / b31_memcpy 69.4 /
  b46_strcat 15.0 / b52_io_scan 0.7 / b61_cache_scan 6.2 / b79_binary_tree 658.7 /
  b87_memcopy_big 71.9`。**必须在同窗口重测改后值**（当时有其他 agent 冷编干扰）。
- 完整实现路径（4 处改动）见 §一 + `04-compiler.md` §7.1/§10。

## 七、验收状态

本版**不改编译器**：`bootstrap --strict` / `parallel_j4_gate` / `qlmc_test` /
`std -lib` / selfhost 的基线数字不受影响（工作树对编译器零改动，HEAD 仅 +3 个文档）。
下一版实现后需按原验收清单跑：`t40_mem` 四格 → 进 CASES → `qlmc_test` →
`std -lib` → selfhost → `bootstrap --strict`（不动点）→ `parallel_j4_gate --runs 60`
→ bench 同窗口对比（>5% 报停）。
