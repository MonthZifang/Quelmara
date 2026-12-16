# PERF-RESIDUAL-AUDIT —— v5.59 残余性能缺口逐项根因

> 目标锚：`goal-418dd742`（性能追平 C）。
> 本文件是 **v5.60 排期前的证据审计**：不重复 `docs/reports/PERF-REF-V559.md` 的全量表，
> 只回答"剩下这几项到底差在哪、哪条能窄修、哪条不该再投人"。
> 所有数字均可按 §8 的命令复跑；换机器/换编译器必须重跑。

- 审计时间（UTC）：`2026-12-15`
- 仓库 HEAD：`bba07f7`（`922266d` 之后只有 Markdown 改动，见 §1.2）
- 编译器：`build/qlmc.exe`（1,747,456 B，md5 `94e85119fc166f2665741d65f3761897`，
  sha256 `cecfff496f38fe9765205c253ea34199c087c28da185a7ca2fe155ae5235b02a`）
- 审计范围：b3 / b77 / b74 / b68 / b13 / b28 / b59 七项（v5.59 合并后实测的
  全部 >1.2× 项；b13 已由 task-57 冻结到 v5.60，本审计只复核其定位）
- 不改编译器 / std / tests / bench / 门禁脚本 / VERSION

## 0. 结论（先看这里）

| 基准 | 比值（qlmc/C） | 根因判定 | 可窄修性 | 规模 | v5.60 建议 |
|---|---:|---|---|---|---|
| `b3_recursion` | **3.05×** | C 的 `-O2` 把双重递归**重写**成"单递归 + 循环累加"（每节点分支 4.0 → 1.04）；qlmc 只到 `gcc -O1` 水平（1.23×）。**不是栈帧/调用约定差距** | 只做调用约定/codegen 微调 ≈ 15–25%；追平需递归内联/变换 | M20 = L；窄清理 = S | M20 先做可行性 spike；同时做 §2.5 的 S 级清理 |
| `b77_rec_fib` | **2.96×**（两趟漂移 18.8%，µs 级） | 同 b3 | 同上 | 同上 | 同上（与 b3 同一改动） |
| `b74_accum_poly` | **1.47×** | 内层 `while k<5` codegen：qlmc 9 条/轮（`s*n` 后接 `mov`+`add $1` 两步），gcc 5 条/轮（`imul`+`lea`）；手工完全展开只到 **−13.6%**，展开不是杠杆 | **是**：task-57 的 LEA/常量左置 peephole 正好命中 | S | 已由 task-57 覆盖，不新开 |
| `b68_bit_matrix` | **1.43×** | 热循环 24 条/元素 vs C 6 条；其中 vec `push` 的 len/cap 检查 + 跨语句 spill 占 ~13 条；另有**夹具口径提示**（qlmc 用 `push`，C 用裸下标写） | 部分：push 快路径 + 复算外提可省 ~5–7/24 条 | S–M | 低优先；做也先做 push 快路径 |
| `b13_collatz` | **1.47×** | 常量左置 `3*n` 未做强度削减 + 缺 LEA peephole（task-57 已定位并有实测证据） | **是** | S | 已在 task-57，勿重复排期 |
| `b28_matrix` | **1.42×** | 内层 13 条/轮 vs C 6 条：`ko+j` 每轮重算、`av` 每轮从帧槽重载、store 前多一次 `mov`、无内存目的 ALU；C 也没有向量化（Δ≈1.00） | 需寻址模式/指令选择改进（M） | M | 只在 v5.60 有余量时做；不是 S |
| `b59_mat_vec` | **1.20×**（0.22 ms，读数噪声中） | 内层 9 条/轮 vs C 6 条：gcc 把两个同步归纳变量合并成一个下标并用内存操作数 `imul`；qlmc 两个计数器 + 多一次 `mov` | 理论可窄修，收益绝对值小 | S/M | **不建议**单独排期 |

**一句话**：v5.59 之后还剩的两类差距——(1) **递归调用重写**（b3/b77，C 独有，
是算法/变换级，不是 ABI）；(2) **标量指令选择质量**（b74/b13/b28/b68/b59，
每轮多 2–18 条指令）。第 (2) 类里 b13/b74 已由 task-57 的 LEA/强度削减覆盖，
b28 需要更大的寻址模式工程，b68/b59 收益小；第 (1) 类是剩余最大项，必须
M20（递归内联）而不是继续磨调用约定。

---

## 1. 口径与冻结对象

### 1.1 测量口径

- 每项 `python3 tools/dev/perf_vs_c.py --only <7 项> --passes 2 --reps 5`：
  两趟独立重建，每趟 5 次取最小，两趟再取最小；qlmc 侧 `--target elf` 原生直跑，
  C 侧 `gcc -O2`（无 `-march`）；计时为基准程序自报的进程内 ns。
- 反汇编用 **`objdump -D -b binary`**：qlmc 产出的 ELF 没有 section header，
  `objdump -d` 会得到空结果（这一步是本审计踩到的坑，记在 §8）。

### 1.2 编译器与源码一致性

| 项 | 值 |
|---|---|
| `build/qlmc.exe` 构建时间 | 2026-12-15 13:45 UTC（merge `922266d` 之后 1 分钟） |
| md5 / sha256 | `94e85119fc166f2665741d65f3761897` / `cecfff49…5235b02a` |
| 最后一次动编译器源码的提交 | `922266d`（`bootstrap/qlmc/qlmc.qma` 最后被 `ad7fcde` 改动） |
| 当前 HEAD | `bba07f7`；`git diff --stat 922266d..HEAD` 只有 9 个 Markdown 文件 |

结论：`build/qlmc.exe` 与当前 HEAD 的**编译器源码**一致（HEAD 之后的提交是纯文档）。

### 1.3 两趟实测（7 项，min-of-5 × 2 趟）

| 基准 | Q (ms) | C (ms) | 比值 | 趟1 | 趟2 | 两趟漂移 |
|---|---:|---:|---:|---:|---:|---:|
| `b3_recursion` | 7.608 | 2.493 | **3.05×** | 3.05× | 3.08× | 1.0% |
| `b77_rec_fib` | 0.680 | 0.230 | **2.96×** | 2.55× | 3.03× | 18.8% |
| `b74_accum_poly` | 39.650 | 26.991 | **1.47×** | 1.49× | 1.45× | 3.1% |
| `b13_collatz` | 124.220 | 84.248 | **1.47×** | 1.48× | 1.47× | 0.1% |
| `b68_bit_matrix` | 0.643 | 0.450 | **1.43×** | 1.40× | 1.43× | 1.8% |
| `b28_matrix` | 35.556 | 25.107 | **1.42×** | 1.42× | 1.43× | 0.7% |
| `b59_mat_vec` | 0.218 | 0.181 | **1.20×** | 1.24× | 1.20× | 2.9% |

- 本机为共享开发机（测量时 loadavg 3.6–3.7，同时有其它队友在跑门禁），
  只信"同一次运行内的横向比值"；两趟漂移 p90 ≈ 9.4%，b77 的 18.8% 说明它
  只有 ~0.2–0.7 ms，比值不稳，结论按"约 3×"读。
- 7 项校验和两侧全部一致（`perf_vs_c` 的 checksum 门禁通过）。

### 1.4 向量化探测：这几项都不关 SIMD 的事

用 `gcc -O2` 与 `gcc -O2 -fno-tree-vectorize` 各编一次，min-of-5：

| 基准 | 开向量化 (ns) | 关向量化 (ns) | Δ |
|---|---:|---:|---:|
| `b28_matrix` | 26,187,885 | 25,017,633 | 1.05（噪声内） |
| `b59_mat_vec` | 195,817 | 195,139 | 1.00 |
| `b68_bit_matrix` | 447,396 | 460,783 | 0.97 |
| `b74_accum_poly` | 26,129,801 | 25,864,253 | 1.01 |

**gcc 在这四项上都没有靠自动向量化取胜** → 差距全部在标量代码生成。
这也意味着：继续给这几项加 SIMD 形状**不是**追平 C 的路径（与 b61/b48/b52
相反，那三项已被 v5.59 的 autovec v3 追平）。

---

## 2. b3_recursion / b77_rec_fib：3× 的根因是"递归重写"，不是调用约定

### 2.1 关键实验：qlmc 只到 gcc -O1 水平

`b3_recursion.c` 只改编译标志（同一份 C 源码），min-of-5（自报 ns）：

| C 编译命令 | 时间 (ns) | 相对 `-O2` |
|---|---:|---:|
| `gcc -O0` | 9,793,855 | 3.68× |
| `gcc -O1` | 6,177,608 | 2.32× |
| `gcc -O2`（基准口径） | 2,661,413 | 1.00× |
| `gcc -O2 -fno-inline` | 3,728,148 | 1.40× |
| `gcc -O2 -fno-optimize-sibling-calls` | 8,769 | 0.003× |
| `gcc -O3` | 2,827,190 | 1.06× |
| **qlmc（本次基准）** | **7,608,000** | **2.86×** |

两点结论：

1. **qlmc 7.61 ms ≈ gcc -O1 6.18 ms（1.23×）**。任务 48 的调用开销削减
   （`push r12` 消失、`ADD slot;RET slot` 死往返消失，−17%）之后，qlmc 已经站在
   "朴素代码生成"这一档；它和 `-O2` 的差距**不是多几条序言指令能填的**。
2. **`-O2` 比 `-O1` 快 2.32×**，且与 `-fno-inline` 强相关（→1.40×）。
   打开/关闭 sibling-call 通路会得到两种完全不同的递归重写（见 §2.3），
   时间从 2.66 ms 到 0.0088 ms —— 这是**函数级变换**的差距。

### 2.2 逐指令：qlmc 每节点 18.6 条，gcc -O2 8.6 条

`perf stat` 动态计数（`b3`：fib(30) = 2,692,537 次调用；`b77`：fib(25) = 242,785 次）：

| 二进制 | instructions | branches | branch-misses | 每节点指令 | 每节点分支 |
|---|---:|---:|---:|---:|---:|
| qlmc `b3` | 49,969,341 | 10,797,441 | 3,946 | **18.6** | **4.01** |
| gcc -O1 `b3` | 30,443,913 | 8,229,996 | 8,621 | 11.3 | 3.06 |
| gcc -O2 `b3` | 23,253,833 | 2,812,183 | 18,986 | **8.6** | **1.04** |
| qlmc `b77` | 4,584,567 | 986,917 | 2,053 | **18.9** | **4.07** |
| gcc -O1 `b77` | 3,467,889 | 875,489 | 6,983 | 14.3 | 3.61 |
| gcc -O2 `b77` | 2,879,077 | 391,217 | 9,124 | 11.9 | 1.61 |

> 口径注：本机是虚拟机，`perf stat` 的 `cycles` 与墙钟不成比例（实测
> `cycles/秒` 明显异常），因此这里**只用 instructions / branches 这两个
> 架构计数**做相对比较，不用 cycles 推时间。

### 2.3 gcc -O2 的反汇编证据：双重递归被改成"单递归 + 循环"

`gcc -O2` 的 `fib` 只剩 **1 个自调用**（另一处在 `main`），函数体按 5–6 层
展开成一串 `lea/add`，外面套一个每轮把 `n` 减 2 的循环；这就是每节点分支
4.0 → 1.04 的来源。`-fno-optimize-sibling-calls` 时 GCC 改走另一种重写
（同一份源码 `fib(30)` 只要 8.8 µs；`fib(60)` 也只执行 1.1 亿条指令，
而朴素递归是 ~10^12 量级）——两种都是 qlmc 没有的**递归调用变换**。

### 2.4 qlmc 的 `fib` 函数体：还能捞回 6–7 条静态指令的"窄清理"

`b3` 的 `fib` 在 `0x400cb0`（qlmc 自定义 ABI：实参走 `RCX`），静态 **26 条**
（同源 gcc -O1 的 `fib` 静态 **20 条**、动态每节点 11.3 条；qlmc 动态 18.6 条）：

```asm
400cb0: push rbx ; push rbp ; mov rbp,rsp ; sub rsp,0x38    ; 4 条（gcc -O1：push r14; push rbx; sub $8 = 3 条）
400cbc: mov  rcx,rbx                                        ; 形参落寄存器
400cbf: cmp  $2,rbx ; jge body                              ; 基例判断
400cc9: mov  rbx,rax ; jmp ret                              ; 基例：2 条
body:
400cd1: mov  rbx,r8 ; sub $2,r8 ; mov r8,rcx ; call         ; 第一个调用
400ce0: mov  rax,-0x10(rbp)                                 ; ① 第一个结果 spill 到帧槽
400ce7: mov  rbx,r8 ; sub $1,r8 ; mov r8,rcx ; call         ; 第二个调用
400cf6: mov  rax,r8 ; mov r8,rax                            ; ② 两条冗余 mov
400cfc: add  -0x10(rbp),rax                                 ; ③ 从帧槽重载做加法
400d03: jmp  ret
ret:    mov rbp,rsp ; pop rbp ; pop rbx ; ret               ; 4 条（gcc -O1：add $8; pop rbx; pop r14; ret = 4 条）
```

可窄修的三处（不改 ABI、不改变可观察行为）：

| # | 浪费 | 修法 | 省 |
|---|---|---|---|
| ①③ | 第一个递归结果 `spill → reload` | 放进一个被保存的调用者寄存器（如恢复 `push r12`/`pop r12`）——指令数基本不变（net 0–1），但去掉 store→load 依赖 | net 0–1 条 + 依赖缩短 |
| ② | `mov rax,r8` + `mov r8,rax`（后者可删） | `add -0x10(rbp), r8` 或保留一个 `mov` | 1 条/节点 |
| 序言/尾声 | 4+4 条 | 与 gcc -O1 对齐（3+4；拆掉 `mov rbp,rsp` 或改基址） | 1 条/节点 |

另一处同类浪费在**实参装配**：qlmc 每次调用用 `mov rbx,r8; sub $N,r8; mov r8,rcx`
三条，gcc -O1 用 `lea -N(%rdi),%rdi` 一条（两次调用共多 4 条）。

合计约 **6–7 条静态/节点（动态 18.6 → ~13）**，即 b3 大约 3.05× → **2.5–2.7×**（估计值，
必须实现后按 §8 复测）。**追到 1.0× 需要 M20 递归内联/重写，靠这几条
指令永远追不平。**

> 与 task-48 的关系：task-48 已交付"只保存实际使用的 callee-saved 寄存器 +
> 删掉 `ADD slot;RET slot` 死往返"（−17%）。上表是**剩下的那部分**，
> 与 task-48 不重复；但如果 v5.60 只做这一项，预期 15–25%，不应期待追平。

### 2.5 M20 的最小可行切口（建议先 spike 再排期）

- **形状**：直接自递归、无 `defer`/`Drop`/聚合返回、函数体内 IR ≤ 门槛、
  递归调用点可静态数清（fib 同形）。
- **做法**：在 lowering 期把"一层自调用"就地展开成函数体副本（vreg 重编号、
  帧槽重编号；失败方向安全：不匹配不展开），先做 **1 层**，实测 b3/b77，
  再决定是否做 2 层。
- **预期**：GCC 的 5–6 层递归内联把每节点指令从 ~11 降到 ~8.6（−24%）、
  分支 3.06 → 1.04（−66%）。qlmc 若做 2 层，估计 b3 3.05× → **1.8–2.2×**；
  **做不到 1.0×**（C 的 8.8 µs 那一档还要更强的变换）。
- **风险**：IR 克隆导致 vreg/帧槽爆、自举不动点风险；必须先过
  `--check-opt`、冷编 stage2==stage3、301 夹具 A/B。
- **规模**：L（设计 + 实现 + 自举验证）。**建议 v5.60 先给一个"只做 fib 同形、
  spike 分支"的任务**，别直接当正式交付排。

---

## 3. b74_accum_poly（1.47×）：内层 codegen，展开不是杠杆

内层 `while k < 5 { s = s * n + k * 3 + 1; k = k + 1 }`，bounds-off 反汇编：

**qlmc（9 条/轮）**

```asm
imul $0x3,%r15,%r8      ; k*3（独立）
mov  %r14,%r9
imul %r13,%r9           ; s*n
add  %r8,%r9
mov  %r9,%r14           ; ← 多一次 mov
add  $0x1,%r14          ; ← "+1" 用了第二条指令（应为 lea 1(%r9),%r14）
add  $0x1,%r15          ; k++
cmp  $0x5,%r15
jl
```

**gcc -O2（5 条/轮）**

```asm
imul %rsi,%rcx          ; s*n
lea  0x1(%rax,%rcx,1),%rcx   ; + (k*3) + 1  ← 一条 LEA 吃完
add  $0x3,%rax          ; k*3 用加法随身
cmp  $0xf,%rax
jne
```

- 依赖链：qlmc `imul(3)+add(1)+mov(0)+add(1)=5` 拍；gcc `imul(3)+lea(1)=4` 拍。
- **手工完全展开实验**：把 5 次迭代写死（同源、校验和一致）后 b74
  **40.58 ms → 35.05 ms（−13.6%）**；C 是 26.65–26.99 ms → 仍 **1.31×**。
  说明"只做展开"收益上限就在 14% 左右，不能作主攻。
- **修法**：task-57 已规划 `ADD/SUB imm 且 dst≠src → lea` 与 `MUL K∈{2,3,4,5,8,9} → lea`
  的 peephole，正好命中上表的两处（`mov+add` → `lea`、`imul $3` → `lea`）。
  预计 b74 还能再收 **5–12%**（实现后实测确认）。
- **建议**：由 task-57 顺带覆盖，不新开任务。

---

## 4. b68_bit_matrix（1.43×）：vec `push` 快路径 + 外提，收益有限

### 4.1 先看夹具口径（诚实提示）

- C 版：`int64_t *b = malloc(...); b[r*n+c] = a[c*n + (n-1-r)]` —— 裸下标写。
- qlmc 版：`let b = vec[int].new(sz); b.push(a.get(...))` —— **动态数组 push**。
- 两者"写一个元素"的工作量并不等价：qlmc 每元素多了容量检查/len 更新。
  这不在 task-37 的 ACTIVE 清单里（当时按"push 到预分配向量"处理），
  但读数时必须知道：**这项的比值天然包含容器 API 与裸写的不对称**。

### 4.2 热循环：qlmc 24 条/元素 vs C 6 条

bounds-off 下 qlmc 内层（`0x400fc0`–`0x401100`，no-grow 快路径 + 汇合点）逐段：

| 段 | 指令数 | 内容 |
|---|---:|---|
| 下标计算 | 5 | `$0xff`、`sub r`、`shl 8`、`add`；其中 `255-r` 是**外层不变量却在每周重算** |
| `a` 句柄/data | 3 | 帧槽 load + `[h+0]` + `a[idx]` |
| 值 spill | 1 | `mov r8,-0x70(rbp)` |
| `push` 容量检查 | 5 | 句柄 load、`len`/`cap` 两次 load、`cmp`、`jl` |
| 汇合点 store 路径 | 7 | `len` 重载、`data` load、值重载、`store`、`add $1,len`、`mov`×2 写回 len |
| 循环控制 | 3 | `add c`、`cmp/jl` |
| **合计** | **24** | |

C 对应 6 条：`mov a[...],r; add $0x800,ptr; add $8,ptr; mov r,[dst]; cmp; jne`。

可窄修项（按收益/风险排序）：

1. **push 快路径**：no-grow 路径上 `len` 已经在上一个基本块载入过、汇合点又重载一次；
   结尾 `add $1,r8; mov r8,rcx; mov rcx,8(rbx)` 可折成 `addq $1, 8(rbx)`
   （r8 之后不再使用）。≈ **省 2–3 条/元素**。
2. **外提 `255-r`**：纯整数表达式、无别名疑义，可走 LICM/纯左值外提；
   当前 `_opt_licm` 只覆盖 LOAD 形状（零候选），这条要新写窄规则。≈ **省 2 条/元素**。
3. **值 spill 合并**：`get → push` 两个语句边界之间的 spill 可被 peephole 吃掉。≈ **省 1–2 条/元素**。

合计 24 → ~17–19 条（−21%～−29%），按本机 IPC 估计时间收益 **8–12%**（b68 1.43× → ~1.28–1.32×）。
**规模 S–M，优先级低**（绝对值 0.2 ms，且比值含口径不对称）。若做，
建议只做第 1 项（push 快路径，通用性最好），另两项进 07-gaps 观察。

---

## 5. b28_matrix（1.42×）/ b59_mat_vec（1.20×）：寻址模式与指令选择

### 5.1 b28 内层（13 条/轮 vs C 6 条）

qlmc bounds-off（`0x4014b0`–`0x4014ee`）：

```asm
mov  %r12,%r8          ; ci = ro
add  %rbx,%r8          ; ci += j        ← 每轮重算 ko+j
mov  0x0(%r14,%r8,8),%r8      ; b[ko+j]
mov  -0x128(%rbp),%r9  ; av 从帧槽重载（外层不变量！）
imul %r8,%r9
mov  0x0(%r15,%r13,8),%r8     ; c[ci]
add  %r9,%r8
mov  %r8,%rcx          ; ← 多一次寄存器复制
mov  %rcx,0x0(%r15,%r13,8)    ; c[ci] = ...
add  $0x1,%r13         ; ci++
add  $0x1,%rbx         ; j++
cmp  $0x12c,%rbx
jl
```

C（6 条）：

```asm
mov  (%rsi,%rax,8),%rcx      ; b[j]
imul %rdi,%rcx               ; av*b
add  %rcx,(%rdx,%rax,8)      ; c[i] += ... （内存目的 ALU，1 条指令 2 μops）
add  $0x1,%rax
cmp  $0x12c,%rax
jne
```

差距来自三件**通用 codegen 能力**（都不是 b28 特有）：

- **基址+下标寻址折叠**：`ro+ko`、`ko+j` 应该在外层预计算基址指针，
  内层只用一个递增下标（gcc 对 C 版就是这样）；qlmc 每轮两次 `mov/add`。
- **内存目的 ALU / M 形式操作数**：`add %rcx,(%rdx)`、`imul (%r12),%rdx`
  这类形式 qlmc 不发。
- **跨语句寄存器分配**：`av` 是外层不变量，却被 spill 到帧槽、内层每轮重载；
  store 前还多一次 `mov`。

结论：**M 级**（指令选择 + 线性扫描寄存器分配的改进），不是 S 级窄修；
可能需要单独的"地址模式/寻址折叠"轨道。**不建议 v5.60 直接排**，除非
LEA/强度削减做完后仍有余量。

### 5.2 b59 内层（9 条/轮 vs C 6 条）

```asm
; qlmc（0x400f81–0x400faa）
mov  0x0(%r15,%rbx,8),%r8    ; mp[mi]
mov  %r12,%rdx               ; ← 多余复制
mov  0x0(%r13,%rdx,8),%r9    ; vp[c]
imul %r8,%r9
add  %r9,%r14
add  $0x1,%r12               ; c++
add  $0x1,%rbx               ; mi++
cmp  $0x1f4,%rbx
jl
; gcc（0x11a0–0x11b6）
mov  (%rbx,%rax,8),%rdx      ; mp[mi]
imul (%r12,%rax,8),%rdx      ; * vp[c]（内存操作数）
add  $0x1,%rax               ; ← gcc 证明 mi 与 c 恒等，合成一个下标
add  %rdx,%rcx
cmp  $0x1f4,%rax
jne
```

gcc 能合并两个同步归纳变量（`mi`、`c` 都从 0 每轮 +1）——这需要值相等/
归纳变量合并分析；qlmc 没有，于是多一个计数器、一次复制、一次独立 load。
**b59 只有 0.218 ms（比值两趟漂移 2.9%，绝对值毫秒以下）**，收益太小，
且需要"归纳变量合并"（M）才治本。**建议：不单独排期，不投人。**

---

## 6. b13_collatz（1.47×）：已在 task-57，勿重复

- 本次实测：qlmc **124.220 ms** vs C **84.248 ms**（1.47×，两趟漂移 0.1%）。
- task-57 已有逐指令证据：`3 * n + 1` 被编成 `mov 3; imul; mov; add 1`，
  C 是 `lea`；根因是 `_opt_strength` 只在右操作数为常量时落 BINI + 缺
  `ADD/SUB imm → lea` 与 `MUL K → lea` 的 peephole。
- task-57 已被 Lead 冻结到 v5.60（未开工、未提交），**本审计不重复其范围**；
  §3 的 b74 会被同一 peephole 顺带覆盖。

---

## 7. v5.60 建议（按"收益/风险"排序）

| 优先级 | 工作项 | 覆盖 | 预期 | 规模 | 备注 |
|---|---|---|---|---|---|
| **P0（已在途）** | task-57：常量左置强度削减 + LEA/BINI peephole | b13（主）、b74（顺带） | b13 ≥10%；b74 5–12% | S/M | 已冻结到 v5.60，不新开 |
| **P1（新）** | M20 递归内联 **spike**（fib 同形、先 1 层） | b3、b77 | 3.05× → 1.8–2.2×（估） | L（spike = M） | 最大剩余项；先 spike 再决定正式排期 |
| **P2（新，可并入 P1）** | 调用结果进 callee-saved 寄存器 + 删冗余 `mov`/帧槽重载 + 实参装配用 `lea`（§2.4） | b3、b77 | 15–25% | S | 与 M20 独立、可单独验收；失败方向安全 |
| P3 | vec `push` 快路径（§4 第 1 项） | b68、所有 push 热点 | b68 ~5–8% | S | 通用性最好，收益有限 |
| P4 | 地址模式/寻址折叠 + 内存目的 ALU（§5） | b28、b59、b72/b18 等 | 未知，需设计 | M/L | 只在 P0–P3 完成后有容量再做 |
| — | 归纳变量合并（b59） | b59 | 绝对值 <0.05 ms | M | **不建议** |
| — | 继续调 b3/b77 序言/调用约定 | b3、b77 | 上限 ~20% | — | §2 已证 qlmc≈gcc -O1；**不要再当主攻** |
| — | 给 b28/b59/b68/b74 加 SIMD 形状 | — | — | — | §1.4 已证 C 也没向量化；**不是差距来源** |

---

## 8. 复跑方法

```bash
# 0) 编译器指纹（必须与 §1.2 一致，否则数字不可比）
md5sum build/qlmc.exe ; sha256sum build/qlmc.exe ; git rev-parse HEAD
git log -1 --format='%h %ci %s' -- bootstrap/qlmc/qlmc.qma

# 1) 7 项两趟基线（§1.3）
python3 tools/dev/perf_vs_c.py --only \
  b3_recursion b77_rec_fib b74_accum_poly b68_bit_matrix b13_collatz \
  b28_matrix b59_mat_vec --passes 2 --reps 5 --vec-probe 0 \
  --out build/perf_audit --report build/perf_audit.md

# 2) b3 的 gcc 标志矩阵（§2.1）
for f in "-O0" "-O1" "-O2" "-O2 -fno-inline" "-O2 -fno-optimize-sibling-calls" "-O3"; do
  gcc $f -o /tmp/fib_x bench/speed/c/b3_recursion.c -Ibench/speed/c
  for i in 1 2 3 4 5; do /tmp/fib_x | tail -1; done | sort -n | head -1
done

# 3) 反汇编（qlmc 的 ELF 没有 section header，必须用 -b binary）
wine build/qlmc.exe build bench/speed/quelmara/b68_bit_matrix.qma \
     --target elf --no-bounds-check -o /tmp/b68.elf
chmod +x /tmp/b68.elf
objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 \
        --start-address=0x400078 /tmp/b68.elf | less

# 4) 动态计数（只看 instructions/branches，cycles 在虚拟机上不可信）
perf stat -e instructions,branches,branch-misses /tmp/b3.elf
perf stat -e instructions,branches,branch-misses /tmp/fib_O2

# 5) 向量化探测（§1.4）
gcc -O2 -o /tmp/x1 bench/speed/c/b28_matrix.c -Ibench/speed/c
gcc -O2 -fno-tree-vectorize -o /tmp/x2 bench/speed/c/b28_matrix.c -Ibench/speed/c
for b in /tmp/x1 /tmp/x2; do for i in 1 2 3 4 5; do $b | tail -1; done | sort -n | head -1; done
```

### 本审计踩到的坑（供后续复用）

1. **qlmc ELF 无 section header**：`objdump -d` 直接输出空；必须
   `objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 --start-address=0x400078`。
2. **手工编译要加 `--no-bounds-check`**：基准驱动默认关越界检查，手编不加会多出
   bounds 分支，反汇编结论会跑偏（本审计第一版就踩了）。
3. **虚拟机的 `perf stat cycles` 与墙钟不成比例**：只用 instructions/branches；
   时间一律用基准自报 ns（`perf_vs_c`/`run.py` 口径）。
4. **微秒级项（b59 0.22 ms、b68 0.64 ms）比值有噪声**：看两趟漂移，不要跨天横比。

### 边界

- 本审计**只新增本文件**，没改编译器/std/tests/bench/门禁脚本/VERSION；
  "预期收益"均为按指令数/依赖链的估算，**不是实测收益**，实现后必须按 §8 重跑。
- 没有重新验证 `FINAL-GATE`/门禁——那是 task-53 的范围。
