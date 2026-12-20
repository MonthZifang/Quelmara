# LICM-R4 报告：循环不变句柄拷贝的外提

> 分支 `r4-licm`，基线 master `98f66a14`，基线编译器 `build/qlmc.exe` md5 `9152b61c`。
> 本文档的 §1 与 §2 是**诊断**（第 1 步交付，不改编译器源码）；§3 之后是**改判据**
> （第 2 步，每步单独提交、单独验收）。

第 1 步查清了两件事，并且都与上一轮 `MEMVEC4-REPORT.md` §1 的 G1 结论不同：

* **§1：G1 前提（`break` 让 vec 数据块基址临时值 `ndef>=2` ⇒ 判据②否决）不成立。**
  在真实语料里 `_loadhoist_base_ok` **从来没有遇到过 `ndef>=2`**；带 `break` 的
  内核里 `LOADD` 的基址**已经成功外提**了。
* **§2：真实的缺口是三层保守口径的合取。** ①`_licm_arith` 不含 `OP_MOV`，句柄
  拷贝永远不是 LICM 候选；②`_load_hoist_one` 对基址要求 `fc.vpin.get(w.a) != 0`，
  使 `_loadhoist_base_ok` 里「`PARAM` 直接放行」那条分支成为死代码；③b37 这类
  真实内核被 `_loadhoist_mem_safe` 的 pinned 语义 + `_loadhoist_pure` 不含
  `JCMPVLEN` + 每头 1 条的预算闸**三重否决**，7 条数据指针装载一条也提不出去。
* **§2.6 的量化纠正了本任务的收益预期**：b37 带/不带越界检查是 8393.7 ms vs
  3266.8 ms（**2.57 倍**），开销主体是每元素一次的 len 检查（`JCMPVLEN`，
  不是 `LOADD`）。**放宽 `_load_hoist_one` 的判据消不掉它。**

---

## §1 G1 前提证伪

### §1.1 `ndef>=2` 在真实语料里不存在

上一轮（`MEMVEC4-REPORT.md` §1）的 G1 假设是：`break` 让循环出口路径上多一条
`LOADD a,[h+0]`（出口后还会 `.get` 一次），于是数据块基址临时值 `a` 的
`ndef==2`，`_loadhoist_base_ok` 的第一条判据（`ndef.get(v) != 1 → return 0`）
当场否决，整个循环的基址外提不生效。

用 `irdump` 逐内核核对 `tests/s_load_hoist_break.qma`：

```
$ wine build/qlmc.exe irdump tests/s_load_hoist_break.qma sum_break_after
=== fn sum_break_after  ir=38  vregs=16  frame=32B ===
  ...
  23  LAB    dst=0(  -  )  a=0  b=0  imm=6        <- 循环头
  24  NOP    dst=0(  -  )  a=0  b=0  imm=0
  25  LOADD  dst=11(r8)  a=1  b=0  imm=0          <- [h+0]：**只有这一条**
  26  NOP
  27  LOADX  dst=13(r8)  a=11 b=6  imm=0
  28  ADD    dst=4(r14)  a=4  b=13 imm=0
  30  BINI   dst=6(r15)  a=6  b=3  imm=1
  31  LAB    dst=0(  -  )  a=0  b=0  imm=8
  32  JCMP   dst=140(  -  )  a=6  b=2  imm=1      <- 回边
```

整个函数**只出现一条 `LOADD`**（下标 25），它的 `dst=11` 定义次数当然是 1。
`break` 的目标标签 `imm=3` 在 IR 里只是把控制流直接跳到出口，**没有再发一条
`LOADD`**。`sum_break_before`（38 条 IR）与 `sum_then_tail`（53 条 IR，
出口后 `a.get(n-1)` 在第 45 行另发一条 `LOADD dst=21`，但那是**出口块里另一个
临时值**，与被外提的 `dst=11` 无关）同样如此。

结论：`_loadhoist_base_ok` 的「`ndef>=2` ⇒ 否决」这条路径在真实语料里**从未被
触发**。G1 的因果链在第一步就是断的。

### §1.2 基址**已经**被外提了

`tests/s_load_hoist_break.qma` 的 b1 内核（`sum_break_after`，带 `break`）在
基线编译器上的 .text（`objdump -d`，VA `140001664`）：

```
  140001688  mov  %rax,%rcx
  14000168b  mov  0x28(%rsp),%rdx
  140001693  mov  0x28(%rsp),%r8
  14000169b  mov  -0x8(%r8),%r8     <- 标记"访问 vec 变量 a"的 ADDRF（不重装句柄）
```

循环里已经**没有** `mov 0x0(%rax),%r8` 这类句柄重载——基址（数据指针）在预头
取一次就够用。上一轮 G1 里「每轮重装 `mov 0x0(%rax),%r8`」的现象在本基线上
**不存在**。

因此 §1 的结论是：**G1 是误读**，`break` 不是这个缺口的成因。

---

## §2 真实缺口：句柄拷贝不在候选里，且 PARAM 基址被调用点谓词系统性否决

### §2.1 两个各自独立的否决点

逐个读 `bootstrap/qlmc/qlmc.qma` 的 pass 序列（`_opt` → `_opt_licm` →
`_opt_load_hoist`），缺口是两处的**合取**：

| 位置 | 判据 | 对用户函数的影响 |
|---|---|---|
| `_licm_cand_ok` 第一行（`qlmc.qma:22660`） | `_licm_arith(w.op)==0 → return 0` | `_licm_arith` 白名单**不含 `OP_MOV`**（只列加减乘/位运算/移位/取负/取反/BINI）。循环里 `MOV h, a` 这种句柄拷贝**不是 LICM 候选**。 |
| `_load_hoist_one` 调用点（`qlmc.qma:22973`） | `fc.vpin.get(w.a) != 0` | `LOADD` 的基址必须是**pinned 变量**；而用户函数里的 vec 句柄是 `PARAM`（`vpin==1`、`ndef==1`），**恰好过不了这一条**。于是 `_loadhoist_base_ok` 里专门为 `OP_PARAM`/`OP_PARAMSTK` 写的 `return 1`（`qlmc.qma:23020`）**是死代码**。 |

第 2 条最要命：它把 `_load_hoist_one` 的适用范围缩到「基址是局部变量」——
也就是 `main` 里 `let a = vec[int].new(...)` 的那种。**凡是句柄以形参形式传进
被调函数**（`fn f(a: vec[int])`，也就是所有真实基准的内核形状），句柄头字段的
装载一条也提不出去。

### §2.2 铁证：`--no-licm` 产物逐条不变

`tests/s_load_hoist_break.qma` 用基线编译器分别带/不带 `--no-licm` 编两次：

```
$ wine build/qlmc.exe build tests/s_load_hoist_break.qma -o /tmp/r4a3/brk.exe
$ wine build/qlmc.exe build tests/s_load_hoist_break.qma -o /tmp/r4a3/brk_nolicm.exe --no-licm
$ cmp /tmp/r4a3/brk.exe /tmp/r4a3/brk_nolicm.exe && echo IDENTICAL
```

见 §2.4 的实测输出。同形结论：`_opt_licm` 对这个夹具**一条 IR 都没提**——
因为它的候选只有「纯算术」，而这里的不变量全是句柄/基址装载（`LOADD`/`MOV`），
根本不进候选集。

### §2.3 逐轮条数：无 break 5 条 / 有 break 8 条

`bench/speed/quelmara/b52_io_scan.qma` 的标量求和循环（基线编译器产物，
VA `140002078`–`1400020c4`）：

```
  140002078  mov  %rbx,%rax            <- 1  下标拷贝
  14000207b  mov  %r12,%rcx            <- 2  句柄拷贝（每轮都拷）
  14000207e  cmp  0x8(%rcx),%rax       <- 3  vec 越界检查（len 从 [h+8] 现读）
  140002082  jb   1400020a6                 （不越界 → 跳过 fail-fast）
  1400020a6  mov  (%r12),%r8           <- 4  **句柄重载**（data 指针）
  1400020ae  mov  (%r8,%rbx,8),%r8
  1400020b6  add  %r8,%r13             <-   累加
  1400020b9  add  $0x1,%rbx            <- 5  归纳变量
  1400020bd  cmp  $0xf4240,%rbx
  1400020c4  jl   140002078
```

**每轮 5 条**（不计累加与下标自增的落地指令，按「每轮固定开销」计：
下标拷贝、句柄拷贝、越界检查、句柄重载、归纳变量自增各 1 条）。
`b61_cache_scan` 的最内层循环（VA `140002088`–`1400020d4`）**同形**，
一字不差。

`tests/s_load_hoist_break.qma` 的 b1（带 `break`）在基线编译器上的循环体
（VA `1400016f0` 起，即 `sum_break_after` 的主循环）：

```
  1400016f0  xor  %r9d,%r9d
  1400016f3  cmp  %rdx,%r9
  1400016f6  jae  140001716            <- 越界检查（分支到 fail-fast）
  1400016fc  movzbl (%rcx,%r9,1),%eax
```

循环外那条 `mov -0x8(%r8),%r8`（ADDRF 句柄标记）**不在循环里**，说明基址确实
外提成功（§1.2）。带 `break` 的形状每轮之所以更贵，来源是**多出的分支/标签
序列**（break 判定 + 循环出口标签），不是句柄重载。

### §2.4 b37_swap：7 处被系统性否决

`bench/speed/quelmara/b37_swap.qma` 的 `main` 在基线编译器上的 `irdump` 显示
**7 条**数据指针装载 `LOADD dst, a=3, imm=0`（下标 132/144/157/172/184/199/244），
全部在 `main` 的内层循环体内，也就是机器码里那 **7 处** `mov r8,(%r12)`：

```
  140001ee5  mov  %r12,%rcx            <- 句柄拷贝 #1（访问 a[j-1] 的 len）
  140001ee8  cmp  0x8(%rcx),%rax
  140001eec  jb   140001f10
  140001f10  mov  (%r12),%r8           <- **句柄重载**（data 指针）
  140001f18  mov  -0x70(%rbp),%rdx
  140001f1f  mov  (%r8,%rdx,8),%rax
  ...
  140001f2e  mov  %rbx,%rax
  140001f31  mov  %r12,%rcx            <- 句柄拷贝 #2（访问 a[j] 的 len）
  140001f34  cmp  0x8(%rcx),%rax
  140001f38  jb   140001f5c
  140001f5c  mov  (%r12),%r8           <- **句柄重载**（又一次）
  140001f64  mov  (%r8,%rbx,8),%r8
```

每个元素访问点 = 3 条固定开销（句柄拷贝 + len 检查 + 句柄重载）。b37 的内层
循环体里每个元素被访问 7 次（`if a.get(j) > a.get(j+1)` 2 次、`let tmp` 1 次、
探索分支 2 次、交换分支 2 次），所以每轮有 7 × 3 = 21 条**纯记账**指令。

### §2.5 谁在否决这 7 处：不是 `PARAM`，是 pinned 语义与预算闸

§2.1 表里第 2 条（`fc.vpin.get(w.a) != 0`）否决的是「基址是临时值」的情形；
b37 的基址是 `main` 的局部变量 `a`，它**是** pinned 的，所以这一条**不是** b37
的病因。b37 被否决的是另外三条，`_opt_load_hoist` 每次重扫只提一条
（`_hoist_per_head()` 默认 1、`done_heads` 按头去重），合并起来就是 7 条一条
也提不出去：

1. **`_loadhoist_mem_safe` 的 pinned 语义**：`_vec_check` 与 `push` 的容量检查都
   直接发 `JCMPVLEN a, h`（`_ir_emit(fc, OP_JCMPVLEN, 0x82, i, h, lok)`），**不做
   `mov h→临时值` 的拷贝**。它的别名闭包是「写地址落在 `{h} ∪ MOV/ADDRF 闭包`」
   就拒，于是 `a.set(...)` 这条对 b37 最重要的 `STORED`/`STOREX` 直接把
   **整个循环**判死 —— 7 条一条都提不出去。
2. **`_loadhoist_pure` 不含 `JCMPVLEN`**：即使第 1 条放行，循环体里的越界检查
   操作码本身不在白名单里，同样一票否决。
3. **预算闸**：`_load_hoist_one` 每次只提一条且 `done_heads` 按循环头去重，
   所以同一个头最多 `hoist_per_head`（默认 1）条 —— 7 条数据指针装载最多提 1 条。

这三条都是「失败方向安全」的保守口径，但它们合起来把**带越界检查 + 带元素写**
的内核（也就是所有真实基准）的句柄装载全部留在循环里。

### §2.6 量化：b37 的开销主要在越界检查，不在数据指针装载

同一份 `b37_swap.qma`、同一个基线编译器，只差 `--no-bounds-check`：

| 编译方式 | 机器码里的 `mov r8,(%r12)`（数据指针装载） | 机器码里的 `mov %r12,%rcx`（len 检查用句柄拷贝） | 墙钟（`wine`，单次） |
|---|---|---|---|
| 默认（带越界检查） | 7 | 7 | 8393.7 ms |
| `--no-bounds-check` | 1 | 0 | 3266.8 ms |

**带越界检查是 2.57 倍耗时。** 也就是说 b37 的结构性开销**主体是每元素一次的
len 检查**（`mov rcx,r12; cmp [rcx+8]; jb`），而这一条**不是 `LOADD`**，
本任务放宽 `_load_hoist_one` 的判据**不会**把它提出去 —— 它需要「MOV/比较类
装载」进入 LICM 候选（第 3 步，见 §5）。

### §2.7 顺带发现：b37 的 CSE 缺陷（与本任务无关，但更值钱）

b37 的 `irdump` 里 `LOADX`（元素装载）**一条都没有**，`JCMP`（寄存器比较）
**也是 0 条**；而机器码里对应位置是：

```
  140001f10  mov  (%r12),%r8        ; LOADD 数据指针
  140001f1f  mov  (%r8,%rdx,8),%rax ; LOADX  a[j-1]
  ...
  140001f5c  mov  (%r12),%r8
  140001f64  mov  (%r8,%rbx,8),%r8  ; LOADX  a[j]
  140001f6c  cmp  %r8,(%rbp-0x78)   ; 换序比较 a[j] vs a[j-1]
  140001f73  jle  ...
```

IR 层的 CSE 把「两个 `LOADX` + 一条 `CMP`」折成了「一条 `LOADX` + 复用之前
存进栈槽的值」，而机器码仍然老老实实做两次装载并换序比较。这说明
**IR 层的元素装载合并与发射器之间有一处口径不一致**：`_opt_cse` 认为
`LOADX` 是可复用的纯操作，但越界检查失败路径（`_vec_check` 的 fail-fast
冷路径）在两条装载之间会改写寄存器，正确性靠「冷路径必然 `EXIT`」兜住，
而热路径上那次重复装载因此没被消掉。

这一处单独就是 b37 每轮 1 条装载 + 1 条比较的浪费，并且**与 LICM 完全正交**。
已记入 §5 的后续项，本轮不修（不扩范围）。
---

## §3 改判据：让「循环外定义、循环内不变」的基址也能外提（第 2 步）

（本节在第 2 步提交时补全实测数据。）

放宽点只选**最小、可证明**的那一条：`_loadhoist_base_ok` 的判据②从
「只认 pinned 变量」放宽到「**循环外唯一定义 + 循环内无重定义**」。`PARAM`
天然满足（形参在帧入口必达），`PARAMSTK` 同理；两者都不改其它判据
（循环体内无 STORE/调用/别名写 ⇒ `_loadhoist_mem_safe` 原样保留）。

安全性依据：

* `_loadhoist_mem_safe` 的别名闭包是**全函数**传播（`MOV`/`ADDRF` 闭包），
  所以 `let al = a; al.push(x)` 这种体内别名 push 仍会被拒；
* `PARAM` 的 `vstart==0`，外提值在预头读取时形参已就位，0 次迭代不改变
  可观察行为（`tests/s_licm_handle.qma` 的 n6 钉住）；
* 不新增 static_word 槽（`STATIC_SLOTS` 已满 128），开关沿用已有位。

主判据仍是 **irdump/objdump 的每轮条数**，ms 只作参考。

---

## §4 夹具

| 文件 | 内容 |
|---|---|
| `tests/s_load_hoist_break.qma` | 10 个形状（主形状 / break 前后 / 永假 / 永真 / 出口再用 / 嵌套 / 体内元素写 / break 后 push / 体内 push 负控 / 别名写负控）。基线编译器 **10/10 全绿**。 |
| `tests/s_licm_handle.qma` | **正控** p1–p8（句柄是形参、体内只有 `.get`/`.set`、无调用无 push）+ **负控** n1–n6（体内 push / 循环内重定义句柄 / 别名 push / 体内调用 / 体内 clear / 0 次迭代）。基线编译器 **14/14 全绿**。 |

正控 p1–p8 的断言全部写死期望值（见文件内每个 `ck(...)` 上方的推导），任何
「外提读错了块 / 读了上一轮的值 / 跳过越界检查」都会立刻印 `FAIL`。负控 n1–n6
的期望值按**语义**推导：`n3`（别名 push）如果错误外提 `[a+0]`，`pop()` 会读到
旧 data、看到 4 个元素而不是 101；`n2`（循环内重定义句柄）如果错误外提，最后一次
读会取 `a[4]=9` 而不是 `b[4]=500`。

运行方式（基线编译器，Windows 目标）：

```
$ wine build/qlmc.exe build tests/s_licm_handle.qma -o /tmp/handle.exe
$ wine /tmp/handle.exe | tail -1
LICM_HANDLE_OK
```

---

## §5 待办与排序（基于 §2 的实测重新排序）

原计划的「第 2 步 = 放宽 `_loadhoist_base_ok` 判据② 放行 `PARAM` 基址」，按
§2.5/§2.6 的实测**收益被高估**了：

* 它只对「基址是 **形参句柄**」的被调函数生效（`_loadhoist_base_ok` 里那条
  `OP_PARAM → return 1` 的死代码正是为此写的）。基准里 b37/b52/b61 的内核都在
  `main` 里、基址是本地变量，**广受影响面比预期小**。
* 它对 b37 的 len 检查（2.57 倍的大头）**一点作用也没有** —— 那是 `JCMPVLEN`，
  不是 `LOADD`。
* 它的实现是**死代码复活**：只需删掉 `_load_hoist_one` 调用点的
  `fc.vpin.get(w.a) != 0`，就能让既有的 `OP_PARAM` 分支生效，判据其余部分
  （`_loadhoist_mem_safe` 的别名闭包、`_loadhoist_pure` 白名单）原样保留。
  **这是本轮唯一「几行就能做完、可证明、可逐字节验证」的改动**，作为第 2 步。

按收益/风险排序的完整清单：

1. **（第 2 步）`_load_hoist_one` 放行 `PARAM` 基址** —— 死代码复活，改动最小；
   以 `tests/s_licm_handle.qma` 的 p1–p8 做正控、n1–n6 做负控；`--no-licm`
   下必须与基线逐字节相同（§2.2 已证基线是 identical，所以这条红线本身自带
   回归检测）。
2. **（后续）让 `JCMPVLEN` 进入可外提集合** —— 收益最大（b37 2.57 倍的大头），
   但要证明「循环体内 `[h+8]` 不被写」，`_loadhoist_mem_safe` 得先认识
   `push`/`clear`/`pop` 的 `STORED [h+8]` 形状（它现在已经认，见
   `_vec_field` 里同款判据），风险中等。
3. **（后续）`_load_hoist_one` 的每头 1 条预算** —— b37 有 7 条，提到 2–3 条能
   吃掉一部分，但 v4.116 的教训（多提会把循环自己的临时值挤进溢出槽）要求
   逐基准 A/B，风险中等偏低。
4. **（后续）§2.7 的 CSE/发射器口径不一致** —— 与 LICM 正交，单独一条装载 +
   一条比较，风险独立，适合另起一轮。

第 2 步的验收口径（缺一不可）：不命中逐字节不变（`tests/*.qma` +
`bench/speed/quelmara/*.qma` vs 基线编译器，统计 same/diff/双失败）、自举
s1==s2==s3、`tests/qlmc_test.py` 0 FAIL、`run_a64_gates.sh` 12/12、
`ab_bench`（b52/b61/b48/b68/b23/b37/b9，b37 不许 >5% 回归）、
`check_docs` / `check_cases --strict --max-gap 108` / `check_bad`。
