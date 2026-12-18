# MEMVEC3-PUSH-REPORT —— v5.66：`vec.push` 快路径（尾部冷块 + 重试，按循环深度分档）

- 任务：`task-34`（b68_bit_matrix 1.48×；目标锚「性能向 C 持平」「系统修复历史遗留缺陷与坑」）。
- 分支：`b68push`（独立 worktree `/root/Quelmara/wt-b68push`），基线 master `c281877b`
  （v5.65.3）。**未改主树、未改 `VERSION`/`RELEASE`，未 push、未合并**（由 lead 定顺序）。
- 基线编译器（冻结口径）：`build/qlmc.exe`，md5 `ddf3c9b0ec9a4b3b647e1354def68bcb`
  （与 `/tmp/gate_v653/summary.json` 记录的 v5.65.3 门禁编译器同一个二进制）。
- 本报告所有数字都是**本机实跑**（Linux x86-64，24 核，gcc 15.2.0，wine 10.0，
  qemu-aarch64 10.2.1）；复跑命令见 §9。

## 0. 结论

| 验收项 | 判据 | 实测 | 结论 |
|---|---|---|---|
| b68 Q/C | ≤1.33×，相对 `ddf3c9b0` 改善 ≥10% | **1.468 → 1.247**（6 轮交替中位，**−15.1%**） | ✅ |
| b68 Q | — | 0.6825 → 0.5689 ms（**−16.7%**） | ✅ |
| b22 一票否决 | 不慢于基线 2% | 产物**逐字节同基线**（md5 相同）；A/B Q −0.6% | ✅ |
| 76 项产物 | 仅命中项变 | **74 项逐字节同基线**；只有 b68、b73 变（= 全部"push 在嵌套循环里"的基准） | ✅ |
| 其它形状 | 无 >2% 真实回退 | 七十四项产物字节相同 → 行为不可能变；A/B 对照项差异 −3.6%..+1.0%（A/A 噪声量级） | ✅ |
| 边界/负向 | `vec_push_edge` 10 组全绿 | 10 checks / **0 fails**；越界/扩容/聚合尾/嵌套 push 全过 | ✅ |
| 三端 | ELF/PE/qemu-aarch64 stdout+rc 一致 | 4 个夹具 × 6 格，全部与 stage-0 同文（§8.5） | ✅ |
| 门禁 | check_docs / check_cases / qlmc_test 子集 | 全 PASS（§8） | ✅ |
| 自举 | 不动点 | q1=`a20b02ce…`，**q2=`4711e332…` == q3**（§8.1） | ✅ |

一句话：`vec.push` 拆成**两条 lowering** —— 嵌套热循环（lowering 期循环深度 ≥ 2）用
「热路径单份顺序流 + 扩容块搬到函数尾部 + 扩容后重试」，其余 push 保持 v3.92 原样。
b68 内层每元素 23 → 19 条、帧访问 4 → 1；b22 等 74 项产物**逐字节同基线**。

## 1. 背景：v5.64.0 为什么 +56%，两条失败路线

`vec.push` 的 lowering 在 v5.64.0 试过 tail duplication（每个调用点发两份尾巴），
b22_knapsack 从 0.79 ms 涨到 1.24 ms（+56%），v5.64.1 整段撤回
（`docs/reports/MEMVEC2-REPORT.md` §9）。§9 已把根因钉在反汇编级：

| 版本 | 形状 | b22 内层 | b68 | 结论 |
|---|---|---|---|---|
| v3.92（撤回后，= 本任务基线） | 扩容体内联在调用点 + 汇合点重读 len | 12 条，`w`/`cand` 在寄存器 | 1.43× | ✅ 安全但慢 |
| v5.64.0 | 快/慢路径各一份尾巴（tail duplication） | 14 条（`w` 落 `[rbp-0x108]`、`cand` 落 `[rbp-0x120]`） | 1.28× | ❌ b22 +56% |
| MEMVEC2 §9.3 方案① | 公共尾 + 快路径不重读 | 12 条 | **+12%（比基线还慢）** | ❌ len/data 跨扩容调用落帧槽 |

四条硬约束因此固定下来：

1. **不复制尾巴**：`x`/句柄的静态使用次数不能翻倍（变量池只有 5 个 callee-saved，
   `_alloc_vars` 按"使用次数 × 4^循环深度"抢位）。
2. **不产生跨扩容调用还活着的 `len`/`data`**：线性扫描分配器对跨调用区间只能给帧槽
   （§9.3 的 b68 +12% 就是这么死的）。
3. **扩容块不能留在调用点所在循环里**：它几乎不执行，但变量按静态位置计权，
   会把真热变量挤出 callee-saved（§9.2 的 b22 教训）。
4. **不改语义**：grow 策略（`cap*2`、下限 4）、越界 fail-fast、聚合元素的 `OP_COPY`
   尾巴、`push` 返回 0 全部保持。

## 2. 第一版（全局）与它引入的回归 —— 本任务最重要的发现

### 2.1 新形状

把扩容块整体搬到函数尾部，调用点只留热路径：

```
Lretry:  len0 = [h+8] ; cap0 = [h+16]
         JCMP jge -> Lgrow          ; 只有满了才跳（热路径不跳）
         data = [h+0] ; addr = data + len0*stride
         STORE [addr] = x
         nl = len0+1 ; STORE [h+8] = nl
         （顺序流继续下一条语句）

...函数尾（`_lower_fn` 末尾统一发）:
Lgrow:   <_vec_grow_body>           ; cap=max(cap*2,4)、__alloc、memcpy、写回头块
         JMP Lretry                 ; 扩容后回到调用点**重试一次**
```

- 调用点**只有一份** store 序列：不复制尾巴 → 约束 1 满足；
- `len0` 一次 load 用到底，不在汇合点重读 → 约束 2 满足；
- 扩容块在函数尾部 = 静态循环深度 0 → 约束 3 满足；
- 扩容后 `cap > len`（`cap*2`、下限 4），重试一次必然成功，不会死循环；
- 队列借用 `fc.send`（lowering 期空闲的复用缓冲），`_lower_fn` 末尾清空、早于 `_alloc`；
- 扩容体改用临时值（`_vnew`），不再往变量池塞 `hp/len/cap/old/ncp/dp` 六个候选；
- 接收者已是变量时不再 `_pin` 一份（省每元素一条 `MOV`）。

**第一版（commit `ac84e049`）的结果**：b68 Q/C 1.436 → **1.214（−15.4%）**，
b22 Q −2.2%；76 项产物 26 项变动（= 26 个含 `.push(` 的基准）。看起来达标。

### 2.2 回归：b23 / b69 / b55 被拖慢 8–21%

按任务口径做 6 轮交替 A/B（min-of-11，Q/C 同轮）复核后，三个基准出现**区间无重叠**
的变慢：

| 基准 | 基线 Q 中位 | 候选 Q 中位 | ΔQ | 逐轮（base … / cand …） |
|---|---:|---:|---:|---|
| `b23_lcs` | 5.6877 ms | 6.1517 ms | **+8.2%** | base 5.76/5.50/5.40/5.68/5.77/5.69；cand 5.99/6.04/6.22/6.16/6.28/6.14 |
| `b69_hash_fib` | 3.7809 ms | 4.5606 ms | **+20.6%** | base 6.47/3.82/3.43/4.03/3.74/3.73；cand 4.59/4.53/4.48/4.66/5.14/4.46 |
| `b55_hash_chain` | 0.7827 ms | 0.8519 ms | **+8.8%** | 同向、幅度略小 |

这三个基准的 push **只出现在初始化循环里**（`prev.push(0)` / `tab.push(0)` /
`buckets.push(0)` 之类，循环深度 1），热循环里根本没有 push —— 所以差异不可能来自
push 语义，只能来自**全局布局/寄存器分配被扰动**。

### 2.3 反汇编根因：热循环 16B 对齐被 max-skip 降档到 8B

b23 的 DP 内层循环（`while c <= n { ... mem_load64/mem_store64 ... }`）逐条比对：

```
基线：  4011d0: imul $0xb,%r13,%r8            ← 循环头 0x...d0，16 字节对齐
        4011d7: add $0x5,%r8
        4011db: mov %r8,%rax
        4011de: and $0x3,%rax
        4011e4: mov %rax,-0xc0(%rbp)
        4011eb: mov -0xb0(%rbp),%rax
        ...（共 21 条，指令流见 /tmp/b68push/b23_base.asm）
候选：  400fd8: imul $0xb,%r13,%r8            ← 循环头 0x...fd8，只有 8 字节对齐
        400fdf: add $0x5,%r8
        400fe3: mov %r8,%rax
        400fe6: and $0x3,%rax
        400fec: mov %rax,-0x50(%rbp)
        400ff3: mov -0x40(%rbp),%rax
        ...（指令**逐条相同**，只有帧槽偏移/地址不同）
```

机制在 `OP_ALIGN` 的 x86 发射里（v5.61 的 max-skip 三值语义）：

```
pad = imm - (len(code) % imm)
if imm == 16 && pad > 8 { pad = 8 - (len(code) % 8) }   // 降档到 8 字节
```

第一版让含 push 的函数整体缩短几十字节，b23 的内层循环头从 `0x...d0`（需要补 3
字节 → 16 对齐）滑到 `0x...d2`（需要补 14 字节 > 8 → **降档成 8 对齐**，补 6 字节）。
b69 同理（它的反汇编几乎只有 RIP 相对偏移整体平移，热循环落位变了）。
这是 v5.61 注释里写明的既有取舍（"8 对齐永远付得起，16 对齐会制造病态落位"），
不是新 bug —— 但**新 lowering 的布局扰动会让它随机翻转**，而收益只属于真正热的 push。

## 3. 最终方案：按循环深度分档

### 3.1 判据与分叉

`_lower_method` 的 push 分支按 **lowering 期的循环嵌套深度** 分叉：

```
if fc.cells.get(C_LD) < 2 {
    <v3.92 原样：_pin(h) + 扩容体内联 + 汇合后重读 len/data>
    return ...
}
<新形状：尾部冷块 + 重试 + 不再 pin 句柄>
```

- `C_LD` 是 `_loop_push` / `_loop_pop` 维护的循环深度（while / for / parfor / for-in
  map / for-in vec 五个入口都会 push），与 `_alloc_vars` 的「使用次数 × 4^深度」
  加权**同源**，不是新造的近似指标。
- 深度 < 2 → 走旧形状，**连扩容体都用旧实现**（`_vec_grow_body_old`，`_pin` 版），
  保证 IR 逐条同基线、产物逐字节同基线。
- 深度 ≥ 2 → 新形状。`vec_push_edge` 第 8 组（嵌套循环 push）与 b68/b73 就是这条。
- 两条 lowering 语义完全等价（同一套 grow 策略 / 越界 fail-fast / 聚合 `OP_COPY` /
  `push` 返回 0），分档只决定镜像。

**为什么按深度分档而不是无条件用新形状**：新形状的收益是"热循环里每元素省 4–5 条
指令 + 不重读头字段"，成本是"整个函数的布局与变量池排序被改写一次"。对 push 只在
初始化里出现的基准，收益≈0、成本是随机翻转热循环对齐（§2.2/§2.3），得不偿失。
嵌套循环是 push 真正热的地方 —— 76 项里恰好只有 b68、b73 两个基准的 push 落在
深度 ≥ 2，产物变动面因此收敛到 2 项。

### 3.2 两份扩容体

| 函数 | 用在哪 | 差别 |
|---|---|---|
| `_vec_grow_body`（新） | 尾部冷块 | 句柄用临时值；`len`/`old` 在 `__alloc` 之后重读；只有 `ncp` 跨调用（落帧槽）；不往变量池塞变量 |
| `_vec_grow_body_old`（v3.92 原样） | 旧形状内联 | `hp/len/cap/old/ncp/dp` 都 `_pin`；与基线逐条相同 |

两份都保持 `ncp = max(cap*2, 4)` 的写回（`shl rax,1` → `cmp 4; setl`），
grow 策略一字未改。

### 3.3 `_vec_field` 的缓存扫描补一条判据（**配套正确性**）

`_vec_field` 的"最近 15 条内复用 ADDRF+LOAD"缓存原来只挡"直接写变量 h"。
新形状直接用源码里的 `v` 当句柄，若 `v.push(x); v.len()` 之间隔着的写头字段
（`ADDRF h,8` + `STORE`）不被识别，`len()` 会复用 **push 之前**的陈旧 len。
判据补全为：看到写同一句柄、同一 `off` 的 `ADDRF+STORE`（或融合后的 `OP_STORED`）
就停。只影响缓存命中率（少复用一次 load），不改任何语义。

> 说明：这条判据同时收掉了"clear/pop 写头字段后立刻 len()"的同类隐患；但基线走
> `_pin(h)` 时缓存天然落不到 h 头上，所以它不是历史已暴露缺陷，而是新形状复用源码
> 句柄后**必须**补的安全网。`push; len` 形状由 `tests/vec_push_edge.qma` 第 2 组
> （`w.push(256); w.push(257); len()==258`）钉住。

## 4. 反汇编前后（x86-64 ELF，与 §6 的产物 diff 同一批二进制）

### 4.1 b68_bit_matrix 内层 push 循环（新路径）

基线（`b.push(a.get(c*n + (n-1-r)))`；每元素 23 条）：

```
1090: mov r8d,0xff
1096: sub r8,[rbp-0x60]        ; n-1-r：r 在帧槽
109d: mov r9,r14
10a0: shl r9,8
10a4: add r9,r8
10a7: mov rax,[rbp-0xa8]       ; a 句柄在帧槽
10ae: mov r8,[rax+0]
10b5: mov rax,[r8+r9*8]        ; 元素
10bd: mov [rbp-0x70],rax       ; x 落帧槽
10c4: mov rbx,[rbp-0x48]       ; b 句柄在帧槽
10cb: mov r8,[rbx+8]           ; len
10d2: mov r9,[rbx+0x10]        ; cap
10d9: cmp r8,r9
10dc: jl 1194                  ; 还有空间 → 跳**过**扩容体（热路径一条 taken 跳转）
...（扩容体内联 10e2..118c）
1194: mov r8,[rbx+8]           ; 汇合后重读 len
119b: mov r9,[rbx+0]           ; data
11a2: mov rcx,[rbp-0x70]       ; x 重新读回
11a9: mov [r9+r8*8],rcx
11b1: add r8,1
11b5: mov [rbx+8],r8
11bc: add r14,1
11c0: cmp r14,0x100
11c7: jl 1090
```

候选（每元素 **19 条**，帧访问 **4 → 1**）：

```
1050: mov r8d,0xff
1056: sub r8,r14               ; r 在寄存器
1059: mov r9,r12
105c: shl r9,0x8
1060: add r9,r8
1063: mov rax,[rbp-0x10]       ; a 句柄（只剩这一处帧访问）
106a: mov r8,[rax+0]
1071: mov r15,[r8+r9*8]        ; 元素直接进 x 的寄存器
1079: mov r8,[rbx+8]           ; len（b 句柄在 rbx）
1080: mov r9,[rbx+0x10]        ; cap
1087: cmp r8,r9
108a: jge 1147                 ; 满了 → 函数尾部冷块（热路径**不跳**）
1090: mov r9,[rbx+0]           ; data
1097: mov [r9+r8*8],r15        ; store 元素
109f: add r8,1
10a3: mov [rbx+8],r8           ; len = len0+1（不重读）
10aa: add r12,1
10ae: cmp r12,0x100
10b5: jl 1050
```

- 23 → **19 条/元素（−4 条，−17.4%）**；帧访问 **4 → 1**（`r`/`x`/`b` 在寄存器）。
- push 段本身：基线 10 条（含 len 重读与 x 重载）→ 候选 8 条。
- `b.push` 满时 `jge 1147`，尾部冷块末尾 `jmp 1050` 回到 `Lretry`；`a.push`（深度 1）
  仍走旧形状（`jc + 内联扩容体 + 汇合重读`）。
- grow 策略在冷块里仍是：`shl rax,1` → `cmp rax,4; setl` → 不足 4 时 `mov ...,4`
  ——**一字未改**；越界 fail-fast 路径未触碰。

### 4.2 b22_knapsack 内层 DP 循环（一票否决项，产物逐字节同基线）

最终候选与基线的 b22 产物 md5 都是 `45ad7e7785796f5c6088e8f943900fc5`，内层循环
就是基线那 12 条（`w`=r14、`cand`=r13、`dp`=r12 全在寄存器）：

```
150d: mov r8,rbx
1510: sub r8,r14
1513: mov r8,[r12+r8*8]        ; dp[c-w]
151b: mov r13,r8               ; cand = ...
151e: add r13,[rbp-0x110]      ; cand += v（v 仍住帧槽，与基线同一性质）
1525: mov r8,[r12+rbx*8]       ; dp[c]
152d: cmp r13,r8
1530: jle 153e
1536: mov [r12+rbx*8],r13      ; dp[c] = cand
153e: sub rbx,1
1542: cmp rbx,r14
1545: jge 150d
```

- 没有任何 `sub r8,[rbp-…]`（w 落槽）/ `mov [rbp-…],rax`（cand 落槽）/ 重载 ——
  与 v5.64.0 的失败形态（MEMVEC2 §9.2 的 14 条）相反。
- MEMVEC2 §9.2 把同一份清单标成「11 条」，但它自己列出的就是 12 条
  （`mov/sub/mov/mov/add/mov/cmp/jle/mov/sub/cmp/jge`），「11 条」是历史笔误；
  本报告以 objdump 为准。**候选与基线逐条一致，且产物字节相同**，所以一票否决项
  不是"接近通过"，而是"没有任何变化"。
- `w` 的寄存器号在不同构建里可能是 r12 或 r14（MEMVEC2 §9.2 当时是 r12），
  判据是"在寄存器、不在帧槽"。

### 4.3 b73_graph_bfs（第二个命中项）

BFS 内层两个 push（`newq.push(queue.get(k))` 与 `queue.push(v)`）都在深度 2，
走新形状：产物 9632 → 9555 B（−77），A/B Q −5.2%（§5）。

## 5. 性能

### 5.1 协议

- 交替 A/B（ABBA，逐轮翻转先后），同一轮里基线/候选紧邻运行；主表 =
  `min-of-11 × 6 轮`（任务要求 ≥3 轮），Q/C 取同轮值；C 侧 `gcc -O2`，
  构建参数与 `bench/speed/run.py` 同源（`--no-bounds-check`、逐基准 `loop_align`：
  b22=0 / b23=16 / b49=8，其余 16；`heap-mb 512`、`hoist-per-head 1`、`hoist-dcnt 5`）。
- 基线 = `/tmp/b68push/qT_base.exe`（md5 `ddf3c9b0…`，== `build/qlmc.exe`）；
  候选 = `/tmp/b68push/boot4/q2.exe`（自举不动点二进制，md5 `4711e332…`）。
- 机器是**共享机**（测量期间另有 agent 跑 `gate_v660` / `qlmc_test`），所以保留
  A/A 噪声地板与三个**产物逐字节相同**的对照项（b22/b48/b61）作为噪声标尺。

### 5.2 六轮交替 A/B（min-of-11，同轮 Q/C）

| 基准 | 产物 | 基线 Q (ms) | 基线 Q/C | 候选 Q (ms) | 候选 Q/C | ΔQ | Δratio |
|---|---|---:|---:|---:|---:|---:|---:|
| `b68_bit_matrix` | 变（−61 B） | 0.6825 | 1.468 | **0.5689** | **1.247** | **−16.7%** | **−15.1%** |
| `b73_graph_bfs` | 变（−77 B） | 0.0363 | 0.650 | 0.0344 | 0.615 | −5.2% | −5.4% |
| `b22_knapsack` | **同** | 0.7913 | 1.316 | 0.7864 | 1.285 | −0.6% | −2.4% |
| `b48_sum_matrix` | **同** | 0.0910 | 0.989 | 0.0892 | 0.953 | −1.9% | −3.6% |
| `b61_cache_scan` | **同** | 3.5268 | 1.027 | 3.4295 | 1.038 | −2.8% | +1.0% |

- **b68 逐轮 Q/C**：基线 `1.422/1.397/1.492/1.475/1.562/1.462`，
  候选 `1.233/1.172/1.338/1.261/1.279/1.195` —— 六轮全部 ≤1.34，中位 **1.247**。
- **b22 一票否决**：产物字节相同 → 性能只可能是测量噪声；实测 Q −0.6%。
- **三个对照项（产物逐字节相同）的 |Δratio| 是 1.0–3.6%**，这就是本机共享负载下
  的噪声量级；b68 的 −15.1% 远在其外，b73 的 −5.4% 也在噪声之上。

### 5.3 复核（min-of-15 × 5 轮）与 A/A 噪声地板（第一版时期测得，仍适用）

| 基准 | 基线 Q 最小 | 候选 Q 最小 | ΔQ(min) | ΔQ(中位) | A/A 噪声地板(min / 中位) | 判定 |
|---|---:|---:|---:|---:|---|---|
| `b68_bit_matrix` | 0.6284 | **0.5078** | **−19.2%** | −16.7% | — | ✅ 真实改善 |
| `b22_knapsack` | 0.7508 | 0.7367 | −1.9% | −4.2% | — | ✅ 不慢于基线 |
| `b48_sum_matrix` | 0.0775 | 0.0814 | +5.1% | +6.0% | **+4.1% / +5.5%** | 噪声内 |
| `b52_io_scan` | 0.4041 | 0.4276 | +5.8% | +2.3% | **+6.1% / −4.5%** | 噪声内 |
| `b61_cache_scan` | 3.1832 | 3.1736 | −0.3% | +0.4% | **+8.0% / +1.5%** | 无回归 |

A/A 噪声地板 = 用**同一个基线编译器**跑两遍交替（各 5 轮、reps 15），把第二组当
"候选"算的 Δ。`bench/speed/run.py` 文件头也写明"本机 VBS 噪声大，只做同表横向比较"；
`perf_gate.py` 对 µs 级项把 FAIL 阈值抬到 50% 也是同一个原因。
（这张表测于第一版时期；最终版把 24/26 个基准变成字节相同，噪声只会更小。）

## 6. 产物 diff（76 项）

方法：同一份源、同一套构建参数（与 `bench/speed/run.py` 的 `build_all` 同源），
用基线编译器与候选编译器各编一次 ELF，逐字节比。

- **76 项里 74 项逐字节相同，2 项变**：`b68_bit_matrix`（7752 → 7691，−61 B）、
  `b73_graph_bfs`（9632 → 9555，−77 B）。
- 变的 2 项**恰好就是全部"push 落在深度 ≥ 2 的循环里"的基准**（机械对照：
  逐文件看 `.push(` 的 enclosing loop 深度，只有 b68 的 `b.push(a.get(...))` 和
  b73 的 `newq.push(queue.get(k))` / `queue.push(v)` 在深度 2）。改动面完全收敛。
- **b22_knapsack 产物 md5 与基线相同**（`45ad7e77…`）—— 一票否决项从"测量"变成
  "字节级证明"。
- 其余 74 项含 `b48_sum_matrix`、`b52_io_scan`、`b61_cache_scan` 等 24 个含 push 但
  深度 < 2 的基准，全部逐字节相同 —— 第一版里它们的布局回归（§2.2）自动消失。

## 7. 边界与负向（`tests/vec_push_edge.qma`）

夹具判据：stdout 打印 `checks` / `FAILS` / `fails`，要求 `checks==10` 且 `fails==0`，
并与 stage-0 逐字节同文（进 `qlmc_test` 的 CASES）。

| # | 形状 | 钉住的语义 |
|---|---|---|
| 1 | `new(0)` 起连续 100 次 push | 跨 6 次扩容（cap 0→4→8→…→128），元素顺序不丢 |
| 2 | 恰好填满 `new(256)` 再 push 两格 | 冷路径扩容后**旧元素完整保留**、`len==258`、`get(255/256/257)` 正确 |
| 3 | push / set / get 交错 | 快路径与 `set` 共享同一数据块 |
| 4 | `clear()` 之后重新 push | 长度归零、数据块保留、从 0 号位开始写 |
| 5 | `vec[str].push` | 句柄元素（非聚合，8 字节值） |
| 6 | `vec[f64].push` | 值住 XMM，push 尾巴走同一路径 |
| 7 | 聚合元素（结构体） | push 尾巴是整体 `OP_COPY`，不是 8 字节 store |
| 8 | 嵌套循环里 push（b68 形状） | 内层 push、外层读另一个 vec（**走新形状**） |

`checks` 计 10：8 个编号形状 + 第 2 组（填满再 push 两格）与第 4 组（clear 后重 push）
各多一项独立的 len 校验。

实测：`10` / `FAILS` / `0`（11 B stdout，rc=0），stage-0 与候选、ELF/PE/A64 六格
逐字节相同（§8.5）。**越界 fail-fast 同口径**：既有负向夹具
`tests/robust_vec_bounds.qma` 在 stage-0 与候选下都是 `rc=1`、stderr 同文
（`quelmara: vec index out of bounds (fail-fast)`），见 §8.5。

## 8. 门禁

### 8.1 自举（PE，与 `gate_all.py` 的 bootstrap 项同一条命令链）

从**当前提交的源码**（`bootstrap/qlmc/qlmc.qma`）：

```
q1 = /tmp/b68push/qT_base.exe build bootstrap/qlmc/qlmc.qma --target pe  -> a20b02ce337993870b8e29daf2a40c91
q2 = q1                        build bootstrap/qlmc/qlmc.qma --target pe  -> 4711e3327e93230299623c55726ada9a
q3 = q2                        build bootstrap/qlmc/qlmc.qma --target pe  -> 4711e3327e93230299623c55726ada9a
cmp q2 q3 -> 相同（不动点成立）
```

- **q2 == q3**：编译器编自己两遍逐字节相同（自举不动点）。
- **q1 ≠ q2 是预期**：本分支改了编译器自身的 lowering，`qlmc.qma` 里也有深度 ≥ 2
  的 push，旧编译器（编出 q1 的那个）与新编译器对同一份源码的 push 降级不同。
  这是任何"改编译器源码"分支的固有过渡态。合并后重建 `build/qlmc.exe`（= q1），
  `gate_all` 的 bootstrap 项变成 `q1' = q1 build 源码 = q2`、`q2' = q2 build 源码 = q3`，
  `q2==q3` 即 PASS。**lead 合并后重建编译器再跑 bootstrap 一项即可复验**。
- ELF 侧同一结论：`--target elf` 的 q1/q2/q3 同样 q2==q3。

### 8.2 check_docs / check_cases

```
python3 tools/dev/check_docs.py
  -> 检查 849 个 Markdown 文件 … PASS（无过期断言、索引完整、版本目录完整、
     数字单一来源、版本号同源）
python3 tools/dev/check_cases.py --strict --max-gap 108
  -> RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增）
```

### 8.3 qlmc_test 相关子集

`cases_subset.py`（vec/mem/push/arr/slice 相关 55 项，复用 `qlmc_test` 的
stage-0 vs qlmc 差分判据）：

```
SUMMARY pass=55 fail=0 total=55
```

含 `vec_push_edge`、`robust_vec_bounds`、`robust_oom_vec_new`、`vec_inline`、
`t183_qlmc_vecpop`、`pit_u02_push_then_read`、`pit_u02_parallel_push_order`、
全部 `auto_vec_*` 等（完整日志 `/tmp/b68push/subset_gated.log`）。

### 8.4 三端夹具矩阵（ELF / PE / qemu-aarch64）

夹具：`vec_push_edge`、`robust_vec_bounds`、`mem_move_overlap`、`mem_copy_edge`
（后两个是相邻的 mem* 形状，用于证明"其它形状产物/行为不变"）。
每格：stage-0 与候选各编 ELF / PE / A64，跑一遍比 stdout+stderr+rc。

```
SAME vec_push_edge      rc=0 stdout=11B stderr=0B   [ELF(s0,q) PE(s0,q) A64(s0,q)]
SAME robust_vec_bounds  rc=1 stdout=0B  stderr=46B  [ELF(s0,q) PE(s0,q) A64(s0,q)]
SAME mem_move_overlap   rc=0 stdout=12B stderr=0B   [ELF(s0,q) PE(s0,q) A64(s0,q)]
SAME mem_copy_edge      rc=0 stdout=12B stderr=0B   [ELF(s0,q) PE(s0,q) A64(s0,q)]
```

- `(s0,q)` = stage-0 与候选编译器各编一份，stdout/stderr/rc 与 stage-0 相同；
- `vec_push_edge` 的 A64 列：候选 A64 的 stdout（`10`/`FAILS`/`0`）与 rc=0 与
  stage-0 ELF 相同（stage-0 的 arm64 后端不发射该夹具时脚本按 ELF 基准比）；
- `robust_vec_bounds` 三端都是 `rc=1` + 46 B 的
  `quelmara: vec index out of bounds (fail-fast)` —— **越界 fail-fast 与 stage-0 同口径**。

### 8.5 附加：ELF 差分全量（stage-0 native vs qlmc elf，354 例）

```
python3 tests/elf_diff.py（把脚本里的 QLMC 指向候选 q2）
  -> PASS 349 / SKIP 4 / KNOWN-RED 0 / FAIL 1（用例 354/354）
  -> FAIL 用例：a64_net_gate（两侧 stdout 都为空、rc 1 vs 3：端口/时序瞬态）
```

`a64_net_gate` 单独复跑 **3/3 PASS**（逐字节一致，56 B / rc=0），首跑失败不是
miscompile：它跑在长套件末尾，两侧都是空 stdout，只有退出码不同 —— 典型的
bind/connect 时序瞬态。基线门禁（`/tmp/gate_v653`，10:16）同一套件是
`PASS 350 / SKIP 4 / FAIL 0`，与本候选只差这一项瞬态。

### 8.6 未触碰

`VERSION` / `RELEASE.md` / `CHANGELOG` / `docs/06-status.md` 均未改；
主树 `/root/Quelmara/Quelmara` 未动；未 push、未合并。

## 9. 复跑命令

```bash
# 0) 基线 / 候选
B=/tmp/b68push/qT_base.exe          # md5 ddf3c9b0…（== build/qlmc.exe）
C=/tmp/b68push/boot4/q2.exe         # md5 4711e332…（自举不动点）

# 1) 自举不动点（PE）
wine $B build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/q1.exe
wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/q2.exe
wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/q3.exe
cmp /tmp/q2.exe /tmp/q3.exe         # 必须相同

# 2) 六轮交替 A/B（min-of-11）
for r in 1 2 3 4 5 6; do
  QLMC=$B CC="gcc -O2" python3 bench/speed/run.py --only b68_bit_matrix b73_graph_bfs \
    b22_knapsack b48_sum_matrix b61_cache_scan --langs quelmara c --reps 11 \
    --json /tmp/ab/base$r.json --output-dir /tmp/ab/base$r
  QLMC=$C CC="gcc -O2" python3 bench/speed/run.py --only b68_bit_matrix b73_graph_bfs \
    b22_knapsack b48_sum_matrix b61_cache_scan --langs quelmara c --reps 11 \
    --json /tmp/ab/cand$r.json --output-dir /tmp/ab/cand$r
done
# 解析：t.quelmara / t.c 是 min-of-reps；Q/C 取同轮，6 轮取中位

# 3) 76 项产物 diff
python3 /tmp/b68push/prod_diff.py --base $B --cand $C --out /tmp/prod2

# 4) 反汇编（产物是 ELF；qlmc 用裸二进制反汇编即可）
objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 /tmp/prod2/cand/qlm_b68_bit_matrix

# 5) 边界/三端
python3 /tmp/b68push/cases_subset.py $C          # 55 项
CAND=$C bash /tmp/b68push/three_end.sh            # 4 夹具 × 6 格
```

## 10. 风险与限制

1. **分档判据是静态启发式**：按 lowering 期循环深度 ≥ 2 选新形状。它把"push 很热"
   近似成"push 在嵌套循环里"，对 b68/b73 成立；如果未来出现"单层循环里 push 极热"
   的基准，它会退到旧形状（不会变慢，只是不享受优化）。反过来，深度 ≥ 2 但实际
   不热的 push 会拿到新形状 —— 语义等价，只有布局差异，且改动面已经被 76 项产物
   diff 限死在 2 项。
2. **两份 lowering 要一起维护**：语义必须永远一致（grow 策略、越界、聚合尾巴、返回
   0）。`vec_push_edge` 10 组 + `qlmc_test` 子集 + 三端矩阵同时覆盖两条路。
3. **`_vec_field` 缓存判据（§3.3）是行为变化点**：它让"写头字段后立即读"少命中
   一次缓存。只影响指令选择（多一次 load），不改语义；`push;len` 由夹具第 2 组钉住。
4. **`fc.send` 借用**：它是 lowering 期的空闲缓冲，`_lower_fn` 末尾清空，早于
   `_alloc` 使用。若未来有人在 lowering 期往 `fc.send` 塞别的东西，会与本队列冲突
   —— 已在代码注释里写明（`_lower_method` push 分支 + `_lower_fn`）。
5. **性能数字是共享机噪声下的**：b68 的 −15% 远大于 A/A 噪声；µs 级项（b73）
   的 −5% 也在对照项噪声（1.0–3.6%）之上。报告已给出对照项噪声标尺。
6. **A64 后端**：`vec.push` 走同一套 lowering（`_vec_grow_body` 的 IR），A64 只是
   编码不同；三端矩阵里 A64 的 stdout/rc 与 ELF/PE 相同。没有单独做 A64 反汇编审计
   （本任务口径只要三端一致）。
7. **第一版的教训值得记住**：编译器 lowering 的形状改动会**全局**扰动布局；
   "一改就全绿"的直觉在 b23/b69/b55 上不成立。产物逐字节 diff 是最便宜的回归探针，
   应该先跑它再跑性能。

## 11. 与任务验收逐条对照

| # | 验收 | 证据 | 结论 |
|---|---|---|---|
| 1 | b68 Q/C ≤1.33×、改善 ≥10% | 1.468→1.247（−15.1%），六轮 1.172–1.338 | ✅ |
| 2 | b22 不慢于基线 2% | 产物 md5 与基线相同；A/B Q −0.6% | ✅ |
| 3 | 76 项无 >2% 真实回退 | 七十四项逐字节同；两项命中（b68 −16.7%、b73 −5.2%）；对照项噪声 1.0–3.6% | ✅ |
| 4 | 不增 vreg、不拆热循环 | b68 热循环 19 条（基线 23），push 段 10→8；b22 产物字节相同、内层 12 条全在寄存器 | ✅ |
| 5 | vec_push_edge 10/0、越界同口径 | 10 checks / 0 fails；robust_vec_bounds rc=1 同文 | ✅ |
| 6 | qlmc_test 相关子集 0 失败 | 55/0 | ✅ |
| 7 | 自举不动点 | q2==q3（`4711e332…`） | ✅ |
| 8 | 三端 stdout+rc 一致 | 4 夹具 × 6 格 SAME | ✅ |
| 9 | 每子步 commit、不 push/不合并 | `git log b68push`：ac84e049（第一版）→ 0008f78f（分档）→ 本文档；未改主树/VERSION/RELEASE | ✅ |
