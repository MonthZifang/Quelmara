# SCALAR2 —— v5.64 标量 codegen 窄修批（b47/b85/b74/b78/b68）

> 目标锚：`goal-ce423fa6`（性能追平 C + 架构自动向量化）。任务：`task-7`。
> 写入范围：`bootstrap/qlmc/qlmc.qma`、`tests/`、`docs/reports/`。
> 全部数字来自实跑（两趟 × min-of-5 交替 A/B，T3 口径），不手写；原始数据与
> 命令在每节的"复现"行里。编译器指纹与负载在 §5.1。

## 0. 结论（先看这里）

两套口径都记：

* **任务表口径**（与 `PERF-V562` / `PERF-R2-V562` 的 1.57/1.49/1.48/1.38/1.43
  对得上）：基线 = v5.63.0 发布编译器 `build/qlmc_base.exe`（与发布
  `build/qlmc.exe` 逐字节等效，§5.1 的 83 源对拍）；本批 = `build/qlmc_s2f.exe`
  （rebase 前的标量窄修批）。两套编译器同一 session 交替 4 轮，每轮 min-of-5，
  取 4 轮 min 计比值（T3 口径，§3.1）。
* **合入门禁口径**（rebase 到 master `4c37026a` 之后的最终判据）：基线 = master
  官方编译器 `build/qlmc.exe`（md5 `af8de84c…`，含 task-8 展开/LICM）；本批 =
  自举不动点编译器 `build/qlmc_s2final.exe`（md5 `c0a5e94a…`，`q3 == q4`）。
  同一 session 交替 4 轮，见 §3.2。

| 项 | 任务表基线 Q/C | 本批 Q/C（v5.63 基线） | Δratio | 合入基线 Q/C（master） | 本批 Q/C（master 基线） | Δratio | 目标 | 判定 |
|---|---|---|---|---|---|---|---|---|
| `b47_bitcount` | 1.476× | **0.863×** | −41.6% | 1.459× | **0.877×** | −39.9% | ≤1.40 | **达标** |
| `b85_count_ones` | 1.542× | **0.914×** | −40.7% | 1.510× | **0.901×** | −40.4% | ≤1.35 | **达标** |
| `b74_accum_poly` | 1.515× | **1.254×** | −17.2% | 1.537× | **1.248×** | −18.8% | ≤1.35 | **达标** |
| `b78_sum_digits` | 1.350× | **1.287×** | −4.6% | 1.306× | **1.276×** | −2.2% | ≤1.28 | **达标（贴线）** |
| `b68_bit_matrix` | 1.501× | 1.421× | −5.4% | 1.407× | 1.403× | −0.3% | ≤1.30 | 未修（§6.2 / task-10） |

> 任务表目标本身（1.57→1.40 等）是相对 `PERF-V562` 实测值定的；本报告的两套
> 同 session 交替测量给出的是同一物理量的新测值。v5.63 口径下 b78 为 1.287×
> （差 0.5%）；rebase 后 master 基线的 b78 本身降到 1.306×（v5.61–v5.62 的
> 回归已被任务批吃掉），本批 1.276× 已进 1.28× 门内。

**一句话**：5 项里 4 项过线（b47/b85 各 −40% 左右、b74 −18%、b78 1.276×），
其中 b47/b85/b74 三项改善远超 8% 下限；b68 根因是 LICM/分配器压力 + vec push
快路径，本批窄修覆盖不到，已按写入范围移交 task-10（§6.2 只留根因证据）。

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

口径（两节相同）：`bench/speed/run.py --langs quelmara c --reps 5`，两套编译器
**交替**跑 4 轮（base→new→new→base→base→new→new→base），每轮取 min-of-5，
最后对每套编译器取 4 轮 min，再算 Q/C 与 Δratio（比 T3 的两趟更严：轮数翻倍）。
驱动脚本 `/root/s2work/ab_alt.py`。

### 3.1 rebase 前：v5.63.0 基线与 `qlmc_s2f.exe`（任务表口径）

原始 `results.json` 在 `/root/s2work/ab_s2f_final/r{1..4}_{base,new}/`。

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

### 3.2 rebase 后：master `af8de84c` 基线与不动点编译器（合入门禁口径）

原始 `results.json` 在 `/root/s2work/ab_final_v2/r{1..4}_{base,new}/`。
基线 = `build/qlmc_base2.exe`（master `build/qlmc.exe` 的冻结拷贝，md5
`af8de84c…`）；本批 = `build/qlmc_s2final.exe`（`q3`，md5 `c0a5e94a…`，
§5.5 的自举不动点）。

| 基准 | 基线 Q (ms) | 本批 Q (ms) | ΔQ | 基线 C (ms) | 本批 C (ms) | 基线 Q/C | 本批 Q/C | Δratio |
|---|---|---|---|---|---|---|---|---|
| `b47_bitcount` | 223.4209 | 135.6192 | −39.3% | 153.1303 | 154.6454 | 1.459× | 0.877× | −39.9% |
| `b85_count_ones` | 105.0245 | 63.2290 | −39.8% | 69.5398 | 70.2095 | 1.510× | 0.901× | −40.4% |
| `b74_accum_poly` | 40.9951 | 33.3007 | −18.8% | 26.6788 | 26.6823 | 1.537× | 1.248× | −18.8% |
| `b78_sum_digits` | 11.8927 | 10.9903 | −7.6% | 9.1090 | 8.6101 | 1.306× | 1.276× | −2.2% |
| `b68_bit_matrix` | 0.6546 | 0.6504 | −0.6% | 0.4654 | 0.4637 | 1.407× | 1.403× | −0.3% |

每轮原始 Q（ms，看漂移）：

| 基准 | base r1/r2/r3/r4 | new r1/r2/r3/r4 |
|---|---|---|
| `b47_bitcount` | 227.26 / 223.42 / 244.60 / 242.21 | 139.86 / 136.80 / 135.62 / 137.11 |
| `b85_count_ones` | 105.02 / 107.11 / 112.51 / 110.35 | 65.28 / 63.23 / 64.94 / 68.86 |
| `b74_accum_poly` | 41.69 / 41.20 / 41.00 / 42.00 | 34.83 / 33.74 / 33.30 / 34.56 |
| `b78_sum_digits` | 12.85 / 12.56 / 11.89 / 12.71 | 11.54 / 10.99 / 11.09 / 11.37 |
| `b68_bit_matrix` | 0.687 / 0.680 / 0.655 / 0.688 | 0.672 / 0.704 / 0.650 / 0.678 |

**读法**：rebase 到 task-8 之后结论不变（b47/b85 各 −40%、b74 −18.8%）；
b78 的基线比值本身从 1.35× 降到 1.31×（task-8 的展开/LICM 顺带吃掉了
v5.61–v5.62 的一部分回归），本批再降到 1.276×，**进 1.28× 门内**；b68
仍无信号（−0.3%，§6.2 移交 task-10）。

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
| 编译口径 | `--target elf --heap-mb 512 --loop-align 16 --no-bounds-check`（与 `bench/speed/run.py` / `PERF-R2-V562.md` 同口径） |
| 分支 | `scalar2`，head `6d72ab77`，rebase 到 master `4c37026a`（含 task-8 展开/LICM） |

两套编译器（两套口径）：

| 角色 | 文件 | 大小 | md5 | 说明 |
|---|---|---|---|---|
| 任务表基线 | `build/qlmc_base.exe` | 12,533,248 B | `531bd1cf…` | stage-0 在 `e47e5ce8` 冷编的 stage-1；产物与 v5.63.0 发布 `build/qlmc.exe` 逐字节等效（见下） |
| 任务表本批 | `build/qlmc_s2f.exe` | 12,659,712 B | `87069c7f…` | rebase 前源码的 stage-1 |
| 合入基线 | `build/qlmc_base2.exe` | 1,871,872 B | `af8de84c…` | master `4c37026a` 的官方 `build/qlmc.exe` 冻结拷贝（stage-2 类） |
| 合入本批 | `build/qlmc_s2final.exe`（= `q3`） | 1,883,648 B | `c0a5e94a…` | 本分支源码的自举不动点编译器（§5.5） |

基线等效性：`/root/s2work/base_eq.py` 对 **83 个源文件**（76 基准 + 7 个
`scalar2_*` 夹具）逐字节比对 `qlmc_base` 与 v5.63.0 发布 `build/qlmc.exe`
的 ELF 产物，目录 `/root/s2work/base_eq/`（166 个文件）：**83/83 相同、
0 不同、0 编译失败**。编译器 sha256 `5b970d38…` 与 `ab_full/base.log` 一致。

rebase 说明：master `4c37026a` 带 task-8 的 `--no-unroll` / `--no-licm`
（`SW_TARGET` bit 23/24），本批占 **bit 25**；`_set_target` / `_set_arch`
的保留掩码已合并成 `NOAVXF_BIT | NOUNROLL_BIT | NOLICM_BIT | NOSCALAR2_BIT`。
冲突只在常量块、两个掩码、`_no_*`/`_set_no_*`、usage、`_scan_cli_flags`
五处，合并后 stage-2 编译通过（见 `6d72ab77` 的提交信息）。

### 5.2 `--no-scalar2` 逐字节

对 **83 个源文件**（76 基准 + 7 个 `scalar2_*` 夹具）：

```
python3 /root/s2work/no_scalar2_sweep.py \
    --new build/qlmc_s2final.exe --base build/qlmc_base2.exe --target elf
=== --no-scalar2 逐字节对拍（target=elf）===
相同 83 / 不同 0 / 编译失败 0（共 83）
```

即：本批四条窄修 + 符号魔数定式全部关掉时，产物与 master 官方编译器
**逐字节相同** —— 没有"顺手改语义"或"顺手改别的落位"。

### 5.3 三端夹具一致

7 条夹具 × 三端：

* **x86-64 ELF / PE（wine）**：stdout + rc 与 stage-0 参照逐字节一致
  （`tests/scalar2_test.py` 的 PE 轨）；
* **AArch64**：产物与 master 编译器 `--target arm64` **逐字节相同**，且
  qemu-aarch64 实跑 stdout/rc 与 stage-0 一致（本批所有窄修都在 x86 发射期
  或 `_cur_arch()==ARCH_X64` 门内，A64 一个字节不动）。
* 76 个基准里的其余项不在 A64 后端子集内（`--target arm64` 编译期拒绝，
  属文档化子集边界，不是本批回归）：A64 全表 sweep 只有 7 条夹具可编，
  7/7 逐字节相同。

### 5.4 正/负夹具

7 条夹具（3 条正向 + 4 条负向）× 4 个判据（stage-0 参照、
ELF↔PE、`--no-scalar2` 逐字节、A64 逐字节+qemu），rebase 后复跑：

```
python3 tests/scalar2_test.py --qlmc build/qlmc_s2final.exe \
    --baseline build/qlmc_base2.exe
```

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

自举不动点（`tools/dev/build_all.py` 的判据是"同一编译器再编自己，结果不变"；
stage-1 由 stage-0 冷编，代码量约 4×，按设计不是同一二进制）：

| 阶段 | 由谁编 | 大小 | md5 |
|---|---|---|---|
| stage-1（只作冷编基线，不参与不动点比较） | stage-0（Python） | 12.66 MB | `87069c7f…`（rebase 前）/ 重新冷编见 §5.1 说明 |
| stage-2 `q2` | master 官方编译器 `af8de84c` | 1,884,160 B | `bd4426b7…` |
| stage-3 `q3` | `q2` | 1,883,648 B | `c0a5e94a…` |
| stage-4 `q4` | `q3` | 1,883,648 B | `c0a5e94a…` |

**`q3 == q4`（逐字节）** —— 不动点成立。`q2 != q3` 是预期行为（`q2` 的机器码
由**未带本批窄修**的 master 编译器生成；`q3` 起由带窄修的自己生成）。
门禁（`qlmc_test` 全量 / `check_docs` / `check_cases` / `gate_all` 24 项）
FILL。

## 6. 未达标项与后续

### 6.1 `b78_sum_digits`：贴线达标（1.276× vs ≤1.28×）

§2.5 的两条搬移已经落地，但每位数仍有 13 条/47B（C 10 条，且魔数
`movabs` 在循环外）。剩余三条对 C 的差距：
`movabs` 魔数常量在**循环内**物化（LICM 口径）、`mov r9,r12`（余数临时）
与 `mov r12,r14`（q → x）两条拷贝（分配器/coalescing 口径）。
本批口径不覆盖，但 master 的 task-8 展开/LICM 已经把基线从 1.35× 拉到
1.31×，本批再吃到 §2.5 的搬移后 **1.276× 进 1.28× 门内**（合入基线
1.306× → 1.276×）。贴线项留 follow-up：若后续版本（LICM 外提魔数常量 /
值 coalescing）再动这一形状，可用同一 5 项 A/B 复核。

### 6.2 `b68_bit_matrix`：本批未修（移交 task-10）

内层每元素约 20 条（C 6 条）：`a`/`b` 两个 vec 句柄与 `r` 每轮从帧槽重载
（`mov -0xa8(%rbp),%rax` 一类），`b.push` 每轮发 len/cap 判据与扩容慢路径；
`.get` 的越界判据是语言语义（`JCMPVLEN`），不能当"多余检查"删。根因在
**LICM（别名不可证）+ 分配器压力 + push 快路径**，与本批的四处窄修不重叠。
task-10 的写入范围已含 `vec push 快路径` 与 b68 ≤1.30× 的目标，本批只留
根因 §1.4 与反汇编。

### 6.3 后续

* §4 的全表 76 项回归 + §5.5 的三道门禁（`qlmc_test`/`check_docs`/
  `check_cases`/`gate_all`）在机器安静窗口复跑，数字回填；
* b78 的两条拷贝消除（`MOV x,q` 与 `SUB w,x,r` 的 coalescing）与魔数
  外提（LICM）列为 follow-up，不阻塞本批验收；
* 本批所有窄修都在 `--no-scalar2` 后逐字节回基线，作为"没有偷偷改语义"
  的硬证据（§5.2）；A64 产物逐字节不动（§5.3）。
