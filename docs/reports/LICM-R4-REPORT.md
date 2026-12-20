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

## §3 第 2 步：放宽 `_load_hoist_one` 的基址谓词 —— **实测命中数 0，已撤回**

### §3.1 改了什么

只删一条谓词：`_load_hoist_one` 候选判据里的 `fc.vpin.get(w.a) != 0`
（`qlmc.qma:22973`）。这条要求基址是 pinned 变量，于是
`_loadhoist_base_ok` 里专门为 `OP_PARAM`/`OP_PARAMSTK` 写的 `return 1`
（`qlmc.qma:23020`，「形参在帧入口必达」）**从来只是死代码**。

安全性论证（改的时候写进了源码注释）：删掉后并不是「不检查了」，而是回到
`_loadhoist_base_ok` 自己的三条判据 —— ①基址全函数单定义；②定义点在 `h`
之前、且不在任何循环内、不被任何跳转跳过（PARAM 天然满足「无条件可达」）；
③`vstart(base)==0` ⇒ 预头读到的形参已由 prologue 写好，**不存在**「0 次迭代
读到未初始化栈槽」。`_loadhoist_mem_safe`（别名闭包 + `_loadhoist_pure` 白名单）
原样保留。

### §3.2 为什么撤回：命中数 0

用改后源码自举出 s1（`build/s1.exe` md5 `0f186709`，编译 5992 ms），然后在
`_load_hoist_one` 的每个 `continue` 上打 trace，跑**全语料 420 个文件**
（`bench/speed/quelmara/*.qma` 78 项 + `tests/*.qma` 342 项）：

| 环节 | 数量 |
|---|---|
| 语料文件总数 | 420 |
| 走到「候选前门」（`e.pin==0` 且 `ndef==1` 的 `LOADD`）的候选 | **4** |
| 通过 `_loadhoist_mem_safe` 的 | 1 |
| 通过 `_loadhoist_base_ok` 的 | 2 |
| **同时通过两条、真正被外提的** | **0** |

4 个候选的去向：

| 文件 | `h` / `e` | `baseok` | `memsafe` | 结论 |
|---|---|---|---|---|
| `tests/s_ref.qma` | 4 / 12 | 1 | **0** | 体内有写落在基址别名集上 |
| `tests/t156_interp_enum.qma` | 74 / 98 | **0** | 1 | 基址定义点不满足「无条件可达」 |
| `tests/t194_qlmc_syntax.qma` | 1115 / 1148（2 个候选） | **0** | 1 | 同上 |

### §3.3 更关键的一层：越界检查的冷路径把 `callish` 打到 1

`_load_hoist_one` 在候选扫描**之前**有一条 `callish` 一票否决：循环体内出现
任何 `ARG`/`CALLRT`/`COPY`/`MEMCPYN`/`PRINT`/`SYSCALL`… 就整圈跳过。而
`_vec_check` 的越界 fail-fast 冷路径（`_bounds_fail_ir`）恰恰在**循环体内**
发 `LEA + ARG + CALLRT(RT_EPRINT) + EXIT`，所以**任何带越界检查的
`.get/.set` 循环都过不了这一关**。最小形状（`fn s(a: vec[int], n: int)` 里
`while k < n { acc = acc + a.get(k) k = k + 1 }`）的 trace 是：

```
（默认，带越界检查）
DBG LOOP h=26 e=43
DBG REJ callish h=26          <- 冷路径的 ARG/CALLRT 在这里被算进循环体

（--no-bounds-check）
DBG LOOP h=26 e=35
DBG LOADD k=29 dst=19 base=1 baseok=1 memsafe=1 h=26 e=35   <- 命中
```

也就是说：**这个改动只在「循环体内没有越界检查」的前提下才可能生效**，
而默认构建（`Quelmara.toml` 的 `bounds_check = true`）下所有 `vec.get/set`
都带检查。这决定了它的收益面实际是空的。

### §3.4 结论

已按纪律**撤回源码改动**（`git checkout -- bootstrap/qlmc/qlmc.qma`，
工作树对 `bootstrap/qlmc/qlmc.qma` 零 diff），只保留第 1 步的诊断交付
`ca877cd1`。`build/qlmc.exe` 仍是发布基线 `9152b61c`（与主工作树一致）。

**本改动不该进发布版**：命中数 0 = 零收益，而零收益的 pass 改动在
`docs/07-gaps.md` 有明确先例（v5.58 的 LICM 重写被记为「零收益、零回归
（基础设施提交）」）—— 但那一次至少是在为后续铺路。这一次连铺路的价值都
没有：真正的杠杆在 §6 列的三处，不在这条谓词。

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

> **第 2 步结论：实测命中数 0，源码改动已撤回（见 §3.4）。** 本节是据此
> 重新排序的后续路线，§6 是给下一轮的明确靶子。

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

**但 §3.2 的全语料实测证明它其实连这一点的收益都没有：命中数 0。**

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

---

## §6 下一轮的明确靶子：b37 的 2.57×

b37_swap 的开销**不是** LICM 能救的。同一份源码、同一个基线编译器，只差一个开关：

| 编译方式 | `mov r8,(%r12)`（数据指针装载） | `mov %r12,%rcx`（len 检查用句柄拷贝） | 墙钟（`wine`，单次） | 倍数 |
|---|---|---|---|---|
| 默认（`bounds_check = true`） | 7 | 7 | 8393.7 ms | — |
| `--no-bounds-check` | 1 | 0 | 3266.8 ms | **2.57×** |

三种复位后的真实原因，按收益排序，**都比任何 LICM 改动更直接**：

### 靶子 A（最大）：`JCMPVLEN` 不在 `_loadhoist_pure` 白名单里

`_loadhoist_pure`（`qlmc.qma:23111`）的白名单只列 `OP_JCMP`/`OP_JCMPI`，
**没有 `OP_JCMPVLEN`/`OP_JCMPSTR`**，所以循环体里只要有一条越界检查，整个循环
就被判「不纯」⇒ `_loadhoist_mem_safe` 返回 0 ⇒ 这个循环的所有基址装载
**一条都提不出去**。而 `JCMPVLEN` 是 `cmp a, [h+8]; jcc`，读的是**头块**，
和 `LOADD [h+0]` 读同一块 —— 只要同时证明「循环体内不写 `[h+8]`」就能连它一起提。

* **收益**：b37 每元素 1 条 `mov rcx,r12`（→ 提到循环外）+ 装到寄存器的
  `cmp r,[rcx+8]`（仍每轮但省一次装载）。按 2.57× 的量级，这是最大的一块。
* **前置**：`_loadhoist_mem_safe` 已经认 `STORED [h+off]`（`_vec_field` 里同款
  判据），但 push/clear/pop 改 `[h+8]` 的路径要逐个确认；`Bounds_check=false`
  时这条自然不触发。
* **风险**：中。这是「把 has_call 一票否决改成逐条白名单」的另一半。

### 靶子 B：越界检查冷路径的 `ARG`/`CALLRT` 落在循环体内

`_bounds_fail_ir` 在**循环体内**发 `LEA + ARG + CALLRT(RT_EPRINT) + EXIT`，
于是 `_load_hoist_one` 的 `callish` 一票否决、`_licm_has_call` 同款，
**所有带越界检查的 vec 循环**都被整圈跳过（§3.3 的最小形状 trace 已证）。
冷路径必然 `EXIT`，不返回 —— 它不该被当成「体内有调用」。

* **收益**：这一条一旦修好，`PARAM` 基址那条死代码（§3.1）才有可能真正开始
  命中；否则第 2 步永远零命中。
* **风险**：低-中。判据可以从「体内有 `CALLRT`」收紧成「体内有**会返回的**
  `CALLRT`」：`RT_EPRINT` 后面紧跟 `EXIT` 的冷路径是一段**不含回边的直线终止块**，
  可以按「该 `CALLRT` 所在区间内其后唯一的后继是 `EXIT`」来识别。
* **这是靶子 A 的前置**：两条必须一起做，单独做 A 也可能被 `callish` 挡住。

**最小形状 trace（`_load_hoist_one` 每个 `continue` 上的实测输出）**：

```quelmara
fn s(a: vec[int], n: int) -> int {
    let mut acc = 0
    let mut k = 0
    while k < n { acc = acc + a.get(k)  k = k + 1 }
    return acc
}
```

```
（默认构建，bounds_check = true）
DBG LOOP h=26 e=43
DBG REJ callish h=26                       <- 冷路径的 ARG/CALLRT 被算进循环体

（加 --no-bounds-check）
DBG LOOP h=26 e=35
DBG LOADD k=29 dst=19 base=1 baseok=1 memsafe=1 h=26 e=35   <- 命中
```

**因果链（B ⇒ A）**：只要 `callish` 还把这四条冷路径指令算成「体内有调用」，
`_load_hoist_one` 就在**候选扫描之前**整圈 `continue`，于是
`_loadhoist_base_ok` / `_loadhoist_mem_safe` 的**任何**放宽（包括 §3 那条复活
`OP_PARAM` 死代码的改动）都永远看不到候选 —— 这就是 LICM-R4 第 2 步在全语料
420 个文件上**命中数恰好为 0** 的直接原因。所以 **B 必须先做，A 才有意义**。

### 靶子 C：`_load_hoist_one` 的每头 1 条预算

`done_heads` 按循环头去重，`_hoist_per_head()` 默认 1 ⇒ 同一个头最多提 1 条，
而 b37 有 **7 条**数据指针装载。提到 2–3 条能吃掉一部分，但 v4.116 的教训
（多提会把循环自己的临时值挤进溢出槽，b28/b18/b22 实测慢 2.4 倍）要求逐基准
A/B + 复测 `hoist_dcnt` 闸。

* **风险**：中低，但收益远小于 A。

### 靶子 D（正交，独立一轮）：§2.7 的 CSE/发射器口径不一致

`_opt_cse` 认为 `LOADX` 可复用（irdump 里 `LOADX`=0、`JCMP`=0），而机器码
仍做两次元素装载 + 一条换序 `cmp`。每轮 1 条装载 + 1 条比较的浪费，与 LICM
完全正交。已登记到 `docs/07-gaps.md` §5。

**排序建议**：B → A → C → D。B 是 A 的前置，两者合起来才对应 b37 的 2.57×。

---

## §7 门禁与验收（第 2 步撤回后的实测口径）

第 2 步的源码改动已撤回，所以本轮**没有编译器行为变化**。为了让下一轮直接
可用，下面把这一轮跑过的门禁与它们的**真实状态**记清楚，尤其是两条在
master 上**本来就红**的门禁 —— 避免下一轮误以为是自己的改动弄红的。

| 门禁 | 结果 | 说明 |
|---|---|---|
| `python3 tools/dev/check_docs.py` | **PASS** | 871 篇 Markdown，索引完整、无过期断言、数字单一来源 |
| `python3 tools/dev/check_bad.py` | **PASS** | 114 个负向用例两侧都按预期编不过（其中 45 个两侧正文逐字相同） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | ✅ **RATCHET PASS（108 <= 108）** | 见下（初版曾红到 110，已按「108 不许动」修好） |
| `build/qlmc.exe` md5 | `9152b61c` | 与主工作树 `/root/Quelmara/Quelmara/build/qlmc.exe` 一致（撤回后复验） |
| `tests/s_load_hoist_break.qma` | 10/10 全绿 | 基线编译器 |
| `tests/s_licm_handle.qma` | 14/14 全绿，末行 `LICM_HANDLE_OK` | 基线编译器 |
| `--no-licm` vs 默认编译上述夹具 | **逐字节相同**（`cmp` 通过） | §2.2 的铁证 |

### `check_cases --strict --max-gap 108` 的真实状态（**已修正，108 保住**）

这个门禁是**棘轮**（`check_cases.py:633` 的 `exit_code`：`strict and max_gap is not
None and n <= max_gap → 0`）。三组实测：

| 树 | 合计缺口 | 零引用项 | 结果 |
|---|---|---|---|
| master `98f66a14`（`/root/Quelmara/Quelmara`） | **108** | 3 | **RATCHET PASS（108 <= 108）** |
| 本轮初版（两个夹具未登记） | 110 | 5 | ❌ 红 |
| **本轮最终**（两个夹具登记进 `CASES`） | **108** | 3 | **RATCHET PASS（108 <= 108）** |

**更正记录（重要）**：本轮初版报告曾写过「干净 master 上本来就红（110 > 108）」，
**那是错的**。实测干净 master 是 **108 <= 108 PASS**；那 2 项多出来的缺口正是
本轮新增的两个夹具（`s_load_hoist_break.qma` + `s_licm_handle.qma` 都落进
「零引用」组，3 → 5）。这不是基线问题，是本轮自己造成的，已按「108 不许动」
修掉 —— 修法是把两个夹具**登记进 `tests/qlmc_test.py` 的 `CASES`** 做真差分
（(a) 方案），因为 stage-0 对两者的所有形状都能编过且运行结果正确。

### 登记进 CASES 之后暴露的两个真问题

登记后立刻跑了**真差分**（stage-0 `--target win` vs qlmc，比 stdout + rc + 归一化
stderr），抓到两件事 —— 这正是棘轮要求的「真差分」的价值：

1. **`s_load_hoist_break.qma`：两侧能力一致** —— 修前的手工测量用了
   `wine x.exe` 直接跑，而 `qlm_cli.py` 必须带 `--target win`；漏了那个参数时
   stage-0 走的是别的容器路径，读出来的 rc 不可比。按门禁口径（`build_with`
   + `--target win`）重跑：**stage-0 与 qlmc 的 stdout / rc / stderr 全部一致**，
   10/10 ok。
2. **`s_licm_handle.qma`：发现一处求值次序分叉（真缺陷，见 §8）** —— 夹具原本
   写成 `s = s + a.get(k) + bump(a)`，k=0 时 stage-0 与 qlmc 一个读自增前的
   `a[0]=1`、一个读自增后的 `a[0]=2`，于是同一个 n4 一条给 272、一条给 273。
   本夹具的判据是「循环体内有调用 ⇒ 句柄外提必须被拒」，**不该由求值次序
   来当裁判**，所以把那条语句拆成 `s = s + a.get(k)` / `s = s + bump(a)`
   两条（顺序由语句序定死），两侧随后完全一致，14/14 ok。
   分叉本身登记为 §8 的独立缺陷，不吞进 LICM。

**本轮处置**：选了「登记进 `CASES` 做真差分」那条（(a) 方案），棘轮回到 **108 <= 108 RATCHET PASS**，零引用组回到 master 的 3 项。

---

## §8 顺带发现（真缺陷）：二元表达式里「读」与「有副作用的调用」的求值次序两侧不一致

登记 CASES 之后的真差分抓到的，与 LICM 无关，但它**是同一条源码在两个参考实现
上给出两个不同答案**，属于该立项的语义分叉。

**最小复现**（`tests/s_licm_handle.qma` 里 n4 的原始写法）：

```quelmara
fn bump(v: vec[int]) -> int {
    v.set(0, v.get(0) + 1)
    return 1
}

fn call_in_body(a: vec[int], n: int) -> int {
    let mut s = 0
    let mut k = 0
    while k < n {
        s = s + a.get(k) + bump(a)   // 两个操作数：一个读 a，一个有副作用
        k = k + 1
    }
    return s
}
// a = [1,3,5,...,31], n = 16
```

| 编译器 | n4 的值 | k=0 那一轮实际发生的事 |
|---|---|---|
| qlmc | **273** | 先读 `a.get(0)=1`，再调 `bump`（`a[0]` 变 2） |
| stage-0 | **272** | 先调 `bump`（`a[0]` 变 2），再读 `a.get(0)=2` |

两边的 `s` 差 1，`ck` 一条 ok 一条 FAIL，**同一条源码结论相反**。

**性质**：这是 `a + f(a)` 这类「二元表达式的一个操作数读内存、另一个操作数
有副作用」的求值次序没有统一规定造成的。它不崩、不报警，只在**恰好覆盖
同一位置**时才显形 —— 本轮的差分夹具是第一个踩到它的。

**影响面**：凡是「二元表达式里一侧读 vec/str 元素、另一侧调用会改同一块的
函数」都可能分叉。`s_load_hoist.qma` 等既有夹具没踩到，是因为它们的调用
不修改被读的那块。

**建议**：单独立项，先定「自左向右」为规范（qlmc 已经是这个行为，且与
C 未定义但多数实现一致），再让 stage-0 对齐；或者反过来在语言文档里明确
「二元表达式操作数求值次序未定义，用户程序不得依赖」—— 但那需要
`tests/qlmc_test.py` 的差分判据对这种形状豁免，**代价是丢掉一条真差分**。
前者更值。已登记进 `docs/07-gaps.md` §5。

本轮**不修**（不扩范围），夹具已改写成语句序确定的形状，不再被它干扰。
