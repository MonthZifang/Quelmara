# SCALAR2 —— v5.64 标量 codegen 窄修批（b47/b85/b74/b78/b68）

> 目标锚：`goal-ce423fa6`（性能追平 C + 架构自动向量化）。任务：`task-7`。
> 写入范围：`bootstrap/qlmc/qlmc.qma`、`tests/`、`docs/reports/`。
> 全部数字来自实跑（两趟 × min-of-5 交替 A/B，T3 口径），不手写；原始数据与
> 命令在每节的"复现"行里。编译器指纹与负载在 §5.1。

## 0. 结论（先看这里）

| 项 | 基线 Q/C | 本批 Q/C | Δ | 目标 | 判定 |
|---|---|---|---|---|---|
| `b47_bitcount` | FILL | FILL | FILL | ≤1.40 | FILL |
| `b85_count_ones` | FILL | FILL | FILL | ≤1.35 | FILL |
| `b74_accum_poly` | FILL | FILL | FILL | ≤1.35 | FILL |
| `b78_sum_digits` | FILL | FILL | FILL | ≤1.28 | FILL |
| `b68_bit_matrix` | FILL | FILL | FILL | ≤1.30 | FILL |

**一句话**：FILL

## 1. 根因（逐项反汇编；qlmc ELF 无 section header，用 `objdump -D -b binary`）

基线 = v5.63.0 发布编译器（`build/qlmc.exe`，sha256 `c3d21e46…`，与
`docs/reports/PERF-R2-V562.md` 记录的 v5.63 合入态同一份）。编译口径与
`bench/speed/run.py` 一致：`--heap-mb 512 --loop-align 16 --no-bounds-check
--target elf`。

### 1.1 b47_bitcount / b85_count_ones —— 内层循环跨 32B 取指窗

两者的热循环是**同一条**（内联后的 `popcount` 逐位循环，6 条指令/23B）：

```
e10: 49 89 f0        mov    %r14,%r8
e13: 49 83 e0 01     and    $0x1,%r8
e17: 4d 01 c7        add    %r8,%r15
e1a: 49 c1 fe 01     sar    $0x1,%r14
e1e: 4d 85 f6        test   %r14,%r14
e21: 0f 8f e9 ff ff ff  jg  0xe10          ← 6 字节
```

起址 `0xe10`（`mod 32 = 16`），23B 的体跨过 `0xe20` 的 32B 边界。
`PERF-R2-V562.md` §5 记录了对**同一编译器**只改 `--loop-align` 的扫描：
0/32/64 → 133–134 ms，8/16 → 223–225 ms，而**机器码逐字节相同** —— 所以
这 66–88% 的差距只来自落位；v5.60.1 的同一循环落在 `0xd40`（`mod 32 = 0`）。
层级 = **布局/对齐（32B 取指窗 / DSB）**，不是指令数。

### 1.2 b74_accum_poly —— 多项式内层 3 条临时链 + 常数取模定式

内层 `s = s*n + k*3 + 1`（字面量界 5）的 IR（`qlmc irdump` 实测）：

```
MUL  t, s, n
ADD  w, t, u        ; u = k*3
BINI s, w, ADD, 1
```

三条全用临时值，每条都要一次 `mov` 来满足 x86 的两地址约束：

```
dc0: 4d 69 c7 03 00 00 00  imul $0x3,%r15,%r8
dc7: 4d 89 f0              mov  %r14,%r9      ← 纯搬移
dca: 4d 0f af cd           imul %r13,%r9
dce: 4d 01 c8              add  %r8,%r9
dd1: 4d 8d b1 01 00 00 00  lea  0x1(%r9),%r14
dd8: 49 83 c7 01           add  $0x1,%r15
ddc: 49 83 ff 05           cmp  $0x5,%r15
de0: 0f 8c da ff ff ff     jl   0xdc0
```

8 条/38B。C（gcc -O2）把 `k*3` 归纳成累加器后是 4 条/16B、循环携带链 4 拍
（`imul` 3 + `lea` 1），qlmc 是 5 拍（`imul` 3 + `add` 1 + `add` 1）。
另一处大差距在外层 `s % 1000003` 的**有符号常数取模定式**：qlmc 15 条
（abs + 符号还原 + 从 RAX 搬两次），gcc 8 条（有符号魔数 + 修正）。
对照实验（把取模换成纯加，其余不变）：Q/C 从 1.42 降到 **1.11** ——
所以本项的大部分差距在取模定式，其次在内层链。

### 1.3 b78_sum_digits —— 无符号魔数除法链里的两条搬移

`x/10` 已经走 `_opt_divc_unsigned` 的无符号快路径（IR 里是 `SUB_DIVU`），
但发射器仍按"x 先装约定寄存器 RCX、再搬进 RAX 给 `mul`"的老套路，且
`mul` 之后商在 RDX 却先 `mov rax,rdx` 再落 dst：

```
e18: 4c 89 f1              mov  %r14,%rcx     ← 多装一次
e1b: 48 ba cd cc …         movabs $0xcccccccccccccccd,%rdx
e25: 48 89 c8              mov  %rcx,%rax     ← 搬
e28: 48 f7 e2              mul  %rdx
e2b: 48 c1 ea 03           shr  $0x3,%rdx
e2f: 48 89 d0              mov  %rdx,%rax     ← 搬
e32: 48 89 c3              mov  %rax,%rbx     ← 落 dst
```

13–15 条/86B（C：11 条/47B，且魔数常量在**循环外**物化）。本批只修搬移；
`movabs` 的外提要 LICM 看见"发射期常量"，不在本批口径内（见 §6）。

### 1.4 b68_bit_matrix —— 帧槽重载 + `push` 容量判据（本批未修）

内层体约 20 条/元素（C 6 条）：`a`/`b` 两个 vec 句柄与 `r` 每轮从帧槽
重载（`mov -0xa8(%rbp),%rax` 一类），`b.push` 每轮发 `len/cap` 判据与
慢路径（扩容）代码；`.get` 越界判据是语言语义（`JCMPVLEN`），不能当
"多余检查"删。根因在 **LICM（别名不可证）+ 分配器压力**，不是本批的
"窄修"能覆盖的量级（见 §6.2）。

## 2. 修法（一个总开关 + 四处窄修）

### 2.1 `--no-scalar2`（`SW_TARGET` bit 25）

新增 `NOSCALAR2_BIT = 33554432`、`_no_scalar2()` / `_set_no_scalar2()`，
两个 CLI 解析点（`_scan_cli_flags` 与 `main` 的参数循环）都认
`--no-scalar2`；`_set_target` / `_set_arch` 的保留掩码加上该位。
**默认 0 = 四处窄修全开；传 `--no-scalar2` ⇒ 产物与基线逐字节相同**
（§5.2 是 83 个源文件的实测）。

### 2.2 回边短跳（`_jcc_lab` / `_jmp_lab`）

`_jmp`/`_jcc` 原来恒发 `E9 rel32`（5B）/`0F 8x rel32`（6B）。后向跳的目标
标签在发射当刻**已经定义**（代码只追加、不改写中间字节），所以 rel8 装不装
得下当场就知道 —— 不需要整段长度松弛：装得下发 `EB rel8` / `7x rel8`，
否则退回近跳 + `FK_LAB` 回填。向前跳保持 4 字节回填（要改它得两趟布局）。
配套：`_setlab` 把标签编码改成 **1 基**（`len(code)+1`，0 = 未定义），
否则"未定义"的 0 与"标签恰好落在函数偏移 0"撞车，向前跳会被误当成回边；
两个读点（函数记录写出、`_target_of`）各减 1，产物不变。

### 2.3 `sar $1` 之后置空 `test`（`_sar_guard_ok`）

`JCMPI jg/jle v, 0` 紧跟在 `v = v sar 1` 之后时，`test v,v` 是多余的：
SAR 计数为 1 时 `OF := 0`、SF/ZF 是结果的符号/零标志，于是
`jg` ⟺ `v > 0`、`jle` ⟺ `v <= 0`，与 `test v,v; jcc` 逐位等价（不依赖
"v 非负"，用的是移位结果自己的符号位）。
判据还要求**这条守卫只有回边一个入口**：循环旋转会把入口判断和回边判断
压成同一条 `JCMPI`（入口 `JMP L_test` 共用），入口那次没有 sar 的标志 ——
v5.64 第一版漏了这条，b47/b85 直接算成 0（夹具当场抓住，见 §5.4）。
配套在 `_opt_rotate`：命中"尾守卫紧跟 `sar $1`"形状时给入口复制一份守卫
（`JMP L_entry; …; L_entry: <守卫>`），入口副本每进一次循环只执行一次。

**合起来**：b47/b85 的内层体 23B → **16B**（`test` 3B + 近 jg 6B→2B
+ 入口副本净 +2B/循环），16 字节的体在任何 16B 对齐落点（`mod 32 = 0` 或
`16`）都整体落在一个 32B 取指窗内 —— 这才是"不靠布局运气"的修法。

### 2.4 三条链就地化（`_opt_chain_add` 第三段）

`MUL t,v,x; ADD w,t,y; BINI v,w,ADD,imm`（b74 内层）三条都是临时值，
改写成 `MUL v,v,x; ADD v,v,y; BINI v,v,ADD,imm`：发射成
`imul v,x; add v,y; add v,imm`，零搬移、循环携带链少一拍。判据：两个临时值
`vpin=0` 且单定义单使用、`d2.b`/`d3.a` 不读 v 的旧值、只放行 x86-64 与
`--no-scalar2` 关闭时（A64 产物必须逐字节不变）。

### 2.5 常数除法/取模定式的搬移收紧（`_emit_divc` / `_emit_divc_umagic`）

* 无符号 DIV（`SUB_DIVU`）：x 直接装 RAX（省 `mov rax,rcx`），`mul` 之后
  商在 RDX 上直接算完并 `_store_reg(dst, RDX)`（省 `mov rax,rdx`）；
* 无符号 MOD（`SUB_MODU`）：`imul rdx,rdx,d` 后 `sub rcx,rdx` 直接从 RCX 落 dst；
* 有符号（`R11` 存符号的路径）：`mul` 之后不再绕 RAX，在 RDX 上做符号还原，
  MOD 的余数在 RCX 上落 dst（省 `mov rax,rdx` / `mov rax,rcx` 两条）。
* 三者都由 `--no-scalar2` 关闭，关掉时逐字节回到基线。

## 3. 两趟 A/B（5 项，T3 口径）

FILL

## 4. 76 项全表回归

FILL

## 5. 判据

### 5.1 编译器指纹与环境

FILL

### 5.2 `--no-scalar2` 逐字节

FILL

### 5.3 三端夹具一致

FILL

### 5.4 正/负夹具

FILL

### 5.5 自举不动点与门禁

FILL

## 6. 未达标项与后续

FILL
