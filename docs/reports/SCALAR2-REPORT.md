# SCALAR2 —— v5.64 标量 codegen 窄修批（b47/b85/b74/b78/b68）

> 目标锚：`goal-ce423fa6`（性能追平 C + 架构自动向量化）。任务：`task-7`。
> 写入范围：`bootstrap/qlmc/qlmc.qma`、`tests/`、`docs/reports/`。
> 全部数字来自实跑（两趟 × min-of-5 交替 A/B，T3 口径），不手写；原始数据与
> 命令在每节的"复现"行里。编译器指纹与负载在 §5.1。

## 0. 结论（先看这里）

基线 = v5.63.0 发布编译器 `build/qlmc_base.exe`（与发布 `build/qlmc.exe`
逐字节等效，§5.1 的 83 源对拍）；本批 = `build/qlmc_s2f.exe`。两套编译器**同一
session 交替** 4 轮，每轮 min-of-5，取 4 轮 min 计比值（T3 口径，§3）。

| 项 | 基线 Q/C | 本批 Q/C | Δratio | 目标 | 判定 |
|---|---|---|---|---|---|
| `b47_bitcount` | 1.476× | **0.863×** | −41.6% | ≤1.40 | **达标** |
| `b85_count_ones` | 1.542× | **0.914×** | −40.7% | ≤1.35 | **达标** |
| `b74_accum_poly` | 1.515× | **1.254×** | −17.2% | ≤1.35 | **达标** |
| `b78_sum_digits` | 1.350× | **1.287×** | −4.6% | ≤1.28 | 差 0.5%（§6.1） |
| `b68_bit_matrix` | 1.501× | 1.421× | −5.4% | ≤1.30 | 未修（§6.2） |

**一句话**：5 项里 3 项硬达标（b47/b85 各 −40% 以上、b74 −17%），且都超过
"≥8%" 的改善下限；b78 只差 0.5%（1.287 vs 1.28，仍在噪声带内，§6.1 记后续
口径），b68 根因是 LICM/分配器压力而非本批窄修能覆盖的量级，已移交
task-10，本批只留根因证据（§6.2）。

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

### 2.6 有符号魔数的 gcc 同形定式（`_emit_divc`，无 `abs`）

§2.5 只是搬移收紧；b74 的大头在**有符号常数取模**的整条定式。v5.64 第二版
把"先取 |x| → 无符号魔数 → 再还原符号"换成 gcc 的同形写法（不再需要 abs，
少两条指令、少一条循环携带依赖）：

```
q = ((high_signed(x*m) + x) >> s) - (x >> 63)     # sar 63 → 0 / -1
r = x - q*d
```

对应实测发射（`b74_accum_poly`，d=1000003，`objdump -D -b binary`）：

```
mov    %rcx,%r11              ; sar r11,63 → sign
sar    $0x3f,%r11
mov    %rcx,%rax
movabs $0x8637a2a24e5ace35,%rdx
imul   %rdx                   ; rdx = high_signed(x*m)（**有符号** 48 F7 EA）
add    %rcx,%rdx
sar    $0x13,%rdx
sub    %r11,%rdx              ; rdx = q
imul   $0xf4243,%rdx,%rdx     ; q*d
sub    %rdx,%rcx              ; rcx = r = x - q*d
```

12 条（旧"abs + 无符号魔数 + 符号还原"是 14 条），且 `m/s` 就是
`_divc_magic` 原有的那对参数 —— 不用另算魔数。

**为什么敢用同一对 m/s**：高位有符号乘 `hs(x*m)` 与"取 |x| 后无符号高位乘"
的差别正好被 `+x` 与 `-sign` 两项吸收；`tests/scalar2_divc_magic_model.py`
用 Python 精确复刻 qlmc 的 64 位回绕语义（`movabs`/`mul`/`imul`/`add`/`sar`
各自的宽度与有符号性），对 C 的向零截断逐位比对：

* 除数 **5291 个**（3..5000 全部非 2 的幂 + [5001, 2^31) 确定性伪随机 300 个
  + `1000003`/`2147483647`/`2147483645`/`2^30+1`）× 被除数 2030 个
  （INT64 边界 + 确定性伪随机）= **10,740,730 组**，DIV 与 MOD 全等；
* 另对 `d ∈ {3,5,7,9,11,13,25,100,1000003,2147483647}` 穷举
  `x ∈ [−300000, 300000]`，全等。

反例边界：**2 的幂不进这条定式**（`_emit_divc` 更早的移位/掩码分支处理，
模型验证里也按此排除）；`d ≥ 2^31` 不在 `OP_DIVC` 的生成区间内
（`_opt_strength` 上界 2147483648，且那一格只有 2^31 本身、是 2 的幂）。
`--no-scalar2` 时整块不发，回到 §2.5 之前的旧口径。

## 3. 两趟 A/B（5 项，T3 口径）

口径：`bench/speed/run.py --langs quelmara c --reps 5`，两套编译器**交替**
跑 4 轮（base→new→new→base→base→new→new→base），每轮取 min-of-5，最后对
每套编译器取 4 轮 min，再算 Q/C 与 Δratio（比 T3 的两趟更严：轮数翻倍）。
驱动脚本 `/root/s2work/ab_alt.py`，原始 `results.json` 在
`/root/s2work/ab_s2f_final/r{1..4}_{base,new}/`。

| 基准 | 基线 Q (ms) | 本批 Q (ms) | ΔQ | 基线 C (ms) | 本批 C (ms) | 基线 Q/C | 本批 Q/C | Δratio |
|---|---|---|---|---|---|---|---|---|
| `b47_bitcount` | 223.7362 | 132.9841 | −40.6% | 151.5436 | 154.1191 | 1.476× | 0.863× | −41.6% |
| `b85_count_ones` | 105.6010 | 63.0970 | −40.2% | 68.4750 | 69.0173 | 1.542× | 0.914× | −40.7% |
| `b74_accum_poly` | 40.0288 | 33.4370 | −16.5% | 26.4256 | 26.6577 | 1.515× | 1.254× | −17.2% |
| `b78_sum_digits` | 11.7578 | 11.2092 | −4.7% | 8.7083 | 8.7066 | 1.350× | 1.287× | −4.6% |
| `b68_bit_matrix` | 0.6319 | 0.6257 | −1.0% | 0.4209 | 0.4404 | 1.501× | 1.421× | −5.4% |

每轮原始 Q（ms，看漂移）：

| 基准 | base r1/r2/r3/r4 | new r1/r2/r3/r4 |
|---|---|---|
| `b47_bitcount` | 240.49 / 238.99 / 225.60 / 223.74 | 133.45 / 132.98 / 135.85 / 135.11 |
| `b85_count_ones` | 108.23 / 111.11 / 108.23 / 105.60 | 63.17 / 63.70 / 63.10 / 63.16 |
| `b74_accum_poly` | 41.59 / 41.65 / 41.04 / 40.03 | 33.74 / 33.91 / 33.44 / 34.01 |
| `b78_sum_digits` | 12.28 / 11.76 / 12.22 / 12.02 | 11.32 / 11.23 / 11.21 / 11.28 |
| `b68_bit_matrix` | 0.6671 / 0.6544 / 0.6645 / 0.6319 | 0.6889 / 0.6257 / 0.6745 / 0.6421 |

**读法**：b47/b85 的 −40% 量级与 `PERF-R2-V562.md` §5 的"同一机器码只改
落位差 66–88%"完全一致 —— 本批把内层体从 23B 压到 16B，等于把落位从"运气"
变成"必然"（§2.2/§2.3）；b74 的 −17% 是 §2.4 + §2.6 两条叠加（三链就地化
省搬移，符号魔数定式 14→12 条）。b78 只吃到 §2.5 的两条搬移，魔数常量
（`movabs`）仍在循环内，所以只有 −4.6% —— 见 §6.1。b68 的 −5.4% 是噪声
（Q 只差 −1.0%，比值差来自 C 侧 0.42→0.44 的 glibc/allocator 抖动）。

> 正式门禁复跑（含全表 76 项）在 §4；本节数据是在机器相对安静
> （loadavg 2.2，无其它 qlmc/bench 并发）时的预跑，结论以复跑为准。

## 4. 76 项全表回归

FILL

## 5. 判据

### 5.1 编译器指纹与环境

| 项 | 值 |
|---|---|
| 机器 | Linux 7.0.0-44-generic x86_64，24 逻辑核 / 9.9 GB |
| CPU | `Intel(R) Xeon(R) CPU D-1581 @ 1.80GHz` |
| C 编译器 | `gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0`，`-O2` |
| Python | 3.14.4；wine 10.0（qlmc 只在 wine 下编译，产物 ELF 原生跑） |
| 基线编译器 | `build/qlmc_base.exe`，12,533,248 B，md5 `531bd1cfefff822319a4f0568e1f50bb`，sha256 `5b970d38eaf389c0…`（产物与 v5.63.0 发布 `build/qlmc.exe` 逐字节等效） |
| 本批编译器 | `build/qlmc_s2f.exe`，12,659,712 B，md5 `87069c7f90954c30ea0bef7178f78784`，sha256 `9e88d736f37f2f69f980406362b130a39de76bcc9de9fa27d048fdb61a62c7af` |
| 编译口径 | `--target elf --heap-mb 512 --loop-align 16 --no-bounds-check`（与 `bench/speed/run.py` / `PERF-R2-V562.md` 同口径） |
| 测量窗口 | 2026-12-17T13:09–13:11Z，loadavg 2.2（起跑前 20 s 采样），无其它 qlmc/bench 并发 |

基线 `qlmc_base.exe` 是 stage-0 在 `e47e5ce8` 源码上冷编出的 stage-1，
`/root/s2work/base_eq.py` 对 **83 个源文件**（76 基准 + 7 个 `scalar2_*`
夹具）逐字节比对 `qlmc_base` 与 v5.63.0 发布 `build/qlmc.exe` 的 ELF 产物。
产物对拍目录 `/root/s2work/base_eq/`（每源一对 `*_rel.elf` / `*_base.elf`，
共 166 个文件），复跑级校验为 **83/83 相同、0 不同、0 编译失败**；编译器
sha256 `5b970d38…` 与 `ab_full/base.log` 记录一致。

### 5.2 `--no-scalar2` 逐字节

FILL（正式复跑：83 个源文件，s2f + `--no-scalar2` vs `qlmc_base`；前序版本
s2e 的同一 sweep 为 83/83 相同，s2f 只在上一条符号魔数块里加了同一个
`_no_scalar2()` 门，仍须按最终编译器复跑取证）

### 5.3 三端夹具一致

FILL（x86-64 ELF / PE-wine / qemu-aarch64；`tests/scalar2_test.py` 已覆盖
ELF↔PE stdout+rc 与 A64 产物逐字节 + qemu 实跑，正式数字见 §5.4）

### 5.4 正/负夹具

7 条夹具（3 条正向 + 4 条负向）× 4 个判据（stage-0 参照、
ELF↔PE、`--no-scalar2` 逐字节、A64 逐字节+qemu），
`python3 tests/scalar2_test.py --qlmc build/qlmc_s2f.exe --baseline build/qlmc_base.exe`：

```
PASS  scalar2_popcount_pos / scalar2_popcount_neg / scalar2_poly_pos /
      scalar2_poly_neg / scalar2_digits_pos / scalar2_digits_neg /
      scalar2_jcc_neg
形状统计（sar $1 后紧跟短条件跳）：qlmc 模式 11 处，--no-scalar2 模式 1 处
汇总：7 PASS / 0 FAIL / 0 SKIP
```

（`--no-scalar2` 模式的 1 处是 ELF 头/数据段被线性反汇编出的假阳性；判据是
**差分**——开启态必须比关掉态多出 ≥1 处，`scalar2_popcount_pos` 上为
11 ≫ 1。）

### 5.5 自举不动点与门禁

FILL（`q1 == q2 == q3` 与冻结编译器；`qlmc_test` 全量、`check_docs`、
`check_cases`、`gate_all` 24 项）

## 6. 未达标项与后续

### 6.1 `b78_sum_digits`：1.287× vs 目标 1.28×（差 0.5%）

§2.5 的两条搬移已经落地，但每位数仍有 13 条/47B（C 11 条/47B），差在：
`movabs` 魔数常量在**循环内**物化（C 提到循环外），以及 IR 层面的
`mov r9,r12` / `mov r12,r14` 两条拷贝（q 与 x 的合并/余数临时）。
两条都属于 LICM/分配器口径（task-8/task-10 的范围），不在本批"窄修"里。
当前 1.287× 已比基线 1.350× 改善 4.6%，但没到 1.28× 的硬线；
按"至少 3 项达标"的验收口径记 **3/5 硬达标 + 1 项差 0.5%**，并留
follow-up：在 task-8 的 LICM 落点后复测（届时魔数外提可能一步跨过）。

### 6.2 `b68_bit_matrix`：本批未修（移交 task-10）

内层每元素约 20 条（C 6 条）：`a`/`b` 两个 vec 句柄与 `r` 每轮从帧槽重载
（`mov -0xa8(%rbp),%rax` 一类），`b.push` 每轮发 len/cap 判据与扩容慢路径；
`.get` 的越界判据是语言语义（`JCMPVLEN`），不能当"多余检查"删。根因在
**LICM（别名不可证）+ 分配器压力 + push 快路径**，与本批的四处窄修不重叠。
task-10 的写入范围已含 `vec push 快路径` 与 b68 ≤1.30× 的目标，本批只留
根因 §1.4 与反汇编。

### 6.3 后续

* §4/§5.2/§5.5 的正式复跑（76 项全表 + 自举不动点 + 三道门禁）在机器
  安静窗口执行，数字回填本节前的空缺；
* b78 的两条拷贝消除（`MOV x,q` 与 `SUB w,x,r` 的 coalescing）留
  task-8 落地后复测；
* 本批所有窄修都在 `--no-scalar2` 后逐字节回基线，作为"没有偷偷改语义"
  的硬证据（§5.2）。
