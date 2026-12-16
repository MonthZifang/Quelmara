# docs/reports/COPY-COALESCE-REPORT.md —— v5.60（task-73）shift→op copy coalescing

> 日期：2026-12-15　基线：`1cb7dd2`（master，含 LEA v2）　分支：`coalesce`
> 目标锚：goal-418dd742。只写实测；没做的在「取舍与未做」里列出。

## 一、结论摘要

b81_bit_reverse 的内层循环（bitrev 的 `while i < 32`）每轮从 **10 条降到 8 条**
指令：去掉的是夹着 `shl $1` 的两条 reg-reg `mov`。改法是在 x86-64 发射器里
加一个窄口径 peephole `_shift_coalesce`：`t = v << 1` 紧跟 `v = t | b`（写回
同一变量）且 `t` 只被后者读一次时，**直接在 v 的寄存器上原地发 `add v,v`**，
并让后继 op 也直接在 v 上做 —— 不再经过临时寄存器。

同机 ELF、两趟 min-of-5：**43.0 ms → 30.4 ms（−29.3%）**，对 C 标量
（`gcc -O2 -fno-tree-vectorize`，24.2 ms）从 **1.78× 收窄到 1.26×**；
对 gcc 默认（外层循环向量化，27.2 ms）1.12×。

## 二、反汇编：b81 内层逐指令

### 2.1 IR（`qlmc irdump bench/speed/quelmara/b81_bit_reverse.qma bitrev`）

```
  12  BINI  dst=8(r8)   a=2   b=40  imm=1     ; t1 = v & 1
  14  BINI  dst=10(r9)  a=3   b=43  imm=1     ; t2 = r << 1     ← 形状起点
  15  OR    dst=3(r13)  a=10  b=8   imm=0     ; r  = t2 | t1    ← 写回同一变量
  17  BINI  dst=2(r12)  a=2   b=44  imm=1     ; v  = v >> 1（已经原地，无 mov）
  19  BINI  dst=5(r14)  a=5   b=3   imm=1     ; i  = i + 1
```

`vreg 3` 是变量 `r`（固定在 r13），`vreg 10` 是 shift 的临时值（分到 r9）。
**分配器把 shift 结果放进了临时寄存器**，而变量 `r` 有自己固定的寄存器 ——
于是发射器不得不在两边各搬一次。`vreg 2` 是变量 `v`（r12），`v = v >> 1`
的 dst 与 a 是同一个 vreg，本来就原地，没有 mov。

### 2.2 机器码：改前 / 改后 / C 标量（同机 gcc 15.2）

bitrev 函数体：

| # | 改前（qlmc_base，10 条） | 改后（qlmc_new，8 条） |
|---|---|---|
| 1 | `mov %r12,%r8` | `mov %r12,%r8` |
| 2 | `and $0x1,%r8` | `and $0x1,%r8` |
| 3 | **`mov %r13,%r9`** ← 多余拷贝① | — |
| 4 | `shl $0x1,%r9` | **`add %r13,%r13`** |
| 5 | **`mov %r9,%r13`** ← 多余拷贝② | — |
| 6 | `or %r8,%r13` | `or %r8,%r13` |
| 7 | `sar $0x1,%r12` | `sar $0x1,%r12` |
| 8 | `add $0x1,%r14` | `add $0x1,%r14` |
| 9 | `cmp $0x20,%r14` | `cmp $0x20,%r14` |
| 10 | `jl 0x400cd3` | `jl 0x400cd3` |

原始字节（改前 → 改后，bitrev 内层，地址 0x400cd3 起；base 版多出的两行加粗）：

```
改前                                                改后
4d 89 e0              mov  %r12,%r8                 4d 89 e0   mov  %r12,%r8
49 83 e0 01           and  $0x1,%r8                 49 83 e0 01 and $0x1,%r8
4d 89 e9              mov  %r13,%r9   <-- ①         4d 01 ed   add %r13,%r13
49 c1 e1 01           shl  $0x1,%r9                 4d 09 c5   or  %r8,%r13
4d 89 cd              mov  %r9,%r13   <-- ②         49 c1 fc 01 sar $0x1,%r12
4d 09 c5              or   %r8,%r13                 49 83 c6 01 add $0x1,%r14
49 c1 fc 01           sar  $0x1,%r12                49 83 fe 20 cmp $0x20,%r14
49 83 c6 01           add  $0x1,%r14                0f 8c e1 ff ff ff  jl 0x400cd3
49 83 fe 20           cmp  $0x20,%r14
0f 8c da ff ff ff     jl   0x400cd3
```

gcc 标量参照（`-O2 -fno-tree-vectorize`，bitrev 被内联进 main，7 条/位）：

```
1080: 48 89 ce        mov  %rcx,%rsi      ; t = v
1084: 48 01 c0        add  %rax,%rax      ; r <<= 1 —— 变量寄存器上原地翻倍
1087: 48 d1 f9        sar  $1,%rcx        ; v >>= 1
108a: 83 e6 01        and  $0x1,%esi      ; t &= 1
108d: 48 09 f0        or   %rsi,%rax      ; r |= t
1090: 83 ea 01        sub  $0x1,%edx      ; i--
1093: 75 ec           jne  1080
```

### 2.3 两条多余 `mov` 的来源（逐条）

| mov | 编码 | 谁发的 | 为什么可以省 |
|---|---|---|---|
| ① `mov %r13,%r9` | `4d 89 e9` | shift 的 `_to_reg(fc, d, ins.a)`：`dst=10` 的临时寄存器 r9 ≠ 源变量 r13 | shift 直接写 r13 即可（r 的旧值在 OR 之前没人再读） |
| ② `mov %r9,%r13` | `4d 89 cd` | 后继 OR 的 `_emit_ir_case_bit` → `_to_reg(fc, d, ins.a)`：`a` 是 shift 临时值（r9），`dst` 是变量 r（r13） | t 已经在 r13 里（原地 shift 之后），无需再搬 |

C 的 `add rax,rax` 就是 gcc 版的 copy coalescing：把 `r << 1` 直接算进变量
`r` 的寄存器，省掉 shift 结果→变量的那次拷贝，也省掉"先拷进临时再拷回"的
往返。qlmc 缺的正是这一步。

### 2.4 该形状在 b81 里出现两处

函数 `bitrev`（0x400cd3）与 main 里内联后的副本（0x400d50）各一处。ELF 产物
**6176 → 6153 字节（−23 B）**（每处省 3+4+3→3+3 = 7 字节，另加对齐/填充差异）。

## 三、实现：`bootstrap/qlmc/qlmc.qma` 的 `_shift_coalesce`

### 3.1 形状与发射

IR 相邻两条（中间不得有任何 IR）：

```
i    BINI dst=t, a=v, <SHL|SAR|SHR>, imm=1    ; v 是变量，住寄存器 R
i+1  OR/AND/XOR/ADD/SUB dst=v, a=t, b=...      ; 写回同一个变量 v
     或 BINI dst=v, a=t, <ADD|SUB|AND|OR|XOR>, imm=...（`v = (v<<1)+1` 形态）
```

命中时发射：

* `SHL`：`_alu_rr(code, 0x01, R, R)` → `add R,R`（3 字节；`shl R,1` 是 4 字节）
* `SAR`/`SHR`：`_shift_imm(code, ext, R, 1)` → `sar/shr R,1`（原地，无 add 等价物）
* 然后 `fc.vloc.set(t, R + 1)`：后继发射时 `_to_reg(d, a)` 看到 t 已在 R，
  不再发 `mov R, d`，直接 `or R, b`。

`add R,R` 与 `shl R,1` 对 64 位操作数**语义与全部标志位一致**（CF = 移位前
的 bit63，两指令相同；OF = bit63^bit62，两指令相同；SF/ZF/PF 由结果决定，
相同），且后续指令（OR 等）都会重写标志位，不存在 flag 消费者。

### 3.2 判据（全部满足才动；任一不满足返回 0，原路径一条字节不变）

1. `imm == 1`：`add d,d` 等价性只在这个口径下成立；其它移位量走原路径。
2. `t`、`v` 都在寄存器（`0 < vloc < XLOC`），且 `t` 的寄存器 ≠ R
   （已经原地时没有多余 mov，不做任何事）。
3. `v` 是变量（`vpin == 1`，位置固定、写回语义明确）。
4. **`t` 的活跃区间恰为 `[i, i+1]`**：`vend(t) == i+1`，且定义不晚于 i。
   t 只在紧邻的后继被读一次；改指 R 后没有其它读点会漏值。
5. 后继的 `dst == v`、`a == t`；对三操作数 op 还要求 `b != v && b != t`
   （否则 v 的旧值还要被当第二源读，原地写就错了；BINI 形态没有第三个源）。
6. 后继 op 只认 `OR/AND/XOR/ADD/SUB`（三操作数）与
   `BINI ADD/SUB/AND/OR/XOR`（立即数写回）。

**没有旁路入口**：IR 里所有跳转只落在 `LAB` 上，且 i 与 i+1 在 IR 里相邻
（中间没有任何 IR，含 NOP）—— 不存在从中间进入、把 R 当成"旧 v"读的路径。

**不复用别名寄存器**：写的是 `v` 自己的固定寄存器 R（后继 op 本来就要写它）；
t 的临时寄存器 d 不再被写，也没有任何读点（vend 判据），只是空闲的分配。

### 3.3 失败方向安全

不匹配的形状原样走原路径 —— `_shift_coalesce` 在动手之前只读 `fc.ir` /
`fc.vloc` / `fc.vpin` / `fc.vstart` / `fc.vend`，不修改任何状态；返回 0 时
`_emit_ir_case_bini` 继续执行原来的 `_to_reg + _shift_imm`，产物逐字节不变。
（395 个夹具的 A/B 里只有 7 个含该形状的产物变化，其余全同 —— 见 §五。）

### 3.4 不改的东西

* **A64 一行不动**：`_emit_fn` 在序言之前就按 `_cur_arch()` 分派到
  `_emit_fn_a64`，x86 的 `_emit_ir` / `_emit_ir_case_bini` 根本不参与。
* 分配器、ABI、VERSION、帧槽上限（`SLOT_TEMP = 416`）都没碰。新增的
  `_shift_coalesce` 帧 46 槽；`_emit_ir_case_bini` 54 槽；`_emit_ir` 269 槽
  （余量 147，`check_frame_slots` PASS）。

## 四、夹具 `tests/copy_coalesce.qma`

正例 7 个形状：

| 函数 | 形状 | 命中 op |
|---|---|---|
| `bitrev` | b81 同形 `r = (r<<1) \| (v&1); v = v>>1`（32 轮） | OR |
| `sh_add` | `r = (r<<1) + (v&1)` | ADD |
| `sh_xor` | `r = (r<<1) ^ (v&1)` | XOR |
| `sh_and` | `r = (r<<1) & mask` | BINI AND（立即数写回） |
| `sh_ror` | `y = (y>>>1) \| ((y&1)<<15)` | SHR |
| `sh_inc` | `r = (r<<1) + 1` | BINI ADD（立即数写回） |
| `sar_fold` | `v = (v>>1) \| (v & 0x40000000)`（负数输入） | SAR |

负例（形状不匹配，但行为必须逐字节相同）：

| 函数 | 负例维度 |
|---|---|
| `neg_multi` | **源被多次读**：同一变量连做两次 shift（`a = r<<1; b = r<<2`），第一条 shift 的后继不是 op |
| `neg_keep_temp` | shift 结果 `t` 在写回之后还被读（`acc + (t & 7)`）→ vend 判据拒绝合并 |
| `neg_call` | **跨调用**：`t` 被 `mix(t,i)` 当实参读、CALL 夹在中间 |
| `neg_u32` / `neg_u8` | **不同宽度**：u32/u8（宽度截断 TRUNC 在 op 之后，仍在 v 的寄存器上做） |
| `neg_shift3` | 移位量 ≠ 1（`r = (r<<3) \| (r&7)`）→ 不发 `add d,d` |
| `neg_cl` | 运行时移位计数（CL 路径，不是 BINI） |

**差分判据**（4 格）：stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF 的
stdout + rc **逐字节相同**（本夹具打了 23 行、128 字节输出，覆盖全部形状）。
已登记在 `tests/qlmc_test.py` 的 CASES（`("copy_coalesce", "tests/copy_coalesce.qma")`），
qlmc_test 实测 PASS。

IR 侧分布（`qlmc_base irdump` + 形状预测器）：10 处命中
（7 个正例 + `neg_u32`/`neg_u8` 的窄宽度版本 + main 里内联的 bitrev 副本），
6 个负例**都不命中** —— 负例 1/2/3/5/6 由"后继形状/imm/vend"判据挡下，
负例 4 的 u8/u32 其形状本身是合法的（宽度截断在 OR 之后，不受影响），
输出与 stage-0 相同。

## 五、判据与证据

### 5.1 性能（同机 ELF，两趟 min-of-5，编译器和程序交替运行）

| 基准 | 改前 qlmc | 改后 qlmc | 变化 |
|---|---|---|---|
| **b81_bit_reverse** | 43.92 / 42.98 ms | **30.74 / 30.39 ms** | **0.700× / 0.707×（−29~−30%）** |

（另跑第三趟复核：44.89 / 45.39 → 31.12 / 30.67 ms，0.693× / 0.676×；
三趟结论一致，都在 −29% ~ −32% 区间。）

参照（同机、9 次 min）：C 标量 `-fno-tree-vectorize` **24.2 ms**，gcc 默认
（外层循环向量化）**27.2 ms**。→ 改后 30.4 ms：对 C 标量 **1.26×**（v5.59 时
1.78×）、对 C 向量版 **1.12×**。校验和两侧一致（`0`，与 C 相同）。

回归项（两趟 min-of-5；**产物 md5 改前/改后相同** ⇒ 指令流逐字节相同，
时间差只能是测量噪声）：

| 基准 | 改前 | 改后 | 两趟最小比 | 产物 |
|---|---|---|---|---|
| b35_branch | 11.11 / 11.39 | 11.28 / 11.43 | 1.004× | md5 相同 |
| b62_pred_branch | 9.19 / 9.35 | 9.36 / 9.39 | 1.005× | md5 相同 |
| b57_pow_mod | 124.99 / 120.22 | 121.51 / 120.36 | 0.972× | md5 相同 |
| b61_cache_scan | 4.34 / 4.25 | 4.69 / 4.27 | 1.005× | md5 相同 |
| b13_collatz | 123.72 / 123.64 | 122.69 / 123.51 | 0.992× | md5 相同 |

（b61 第一趟的 +8% 是并发负载噪声：同一份字节的两个可执行文件不可能有
指令级差异；第二趟 +0.5%、第三趟 0.896×/+1.137× 双向跳，且 b61 本身只有
4 ms 量级。其余 4 项第三趟：b35 1.000/1.008、b62 1.001/1.011、
b57 0.974/1.003、b13 0.992/0.994。**五项产物 md5 改前/改后全同**。）

### 5.2 产物 A/B：非匹配夹具逐字节不变

`tests/selfhost/*.qma` + `tests/*.qma` 共 **395 个夹具**，`qlmc_base` 与
`qlmc_new` 各编一遍（PE / ELF / A64），逐字节比对。**串行 + 瞬时失败重试**的
自写驱动（共享机器上 Wine 偶发读不到 Quelmara.toml，见 §七；官方
`tools/dev/product_ab.py` 的差别清单与之一致，只是它的计数会被偶发失败污染）：

| 目标 | 逐字节相同 | 两侧同拒 | 变化 | 说明 |
|---|---|---|---|---|
| pe | **326** | 62 | **7** | 变化 = 含 shift→op 形状的 7 个夹具 |
| elf | **317** | 71 | **7** | 同上（copy_coalesce 夹具本身含多个命中点） |
| arm64 | **242** | 153 | **0** | A64 发射器不参与 ⇒ 一个字节都不变 |

变化的 7 个夹具（全部经 `irdump` 形状预测确认为**命中**，不是误伤）：

| 夹具 | 命中的函数（IR 预测） |
|---|---|
| tests/copy_coalesce.qma | bitrev / sh_add / sh_xor / sh_and / sh_ror / sh_inc / sar_fold / neg_u32 / neg_u8 / main（10 处） |
| tests/unroll_order.qma | main（5 处 `BINI t=v1 SHL 1; ADD v1=t`） |
| tests/t130_router_dispatch.qma | `_crc32_table`（SAR→XOR）、`_rev`（SHL→OR）、`_put_sym`、`_emit_len`×2、`_emit_dist` |
| tests/t176_slot0_share.qma | 同上（导入的压缩库代码，6 处） |
| tests/t47_gzip.qma | 同上（6 处） |
| tests/t63_inflate.qma | 同上（6 处） |
| tests/t95_hash512.qma | `_crc64_table`（SHR→XOR）等 |

### 5.3 A64

`--targets arm64` 对同一批夹具的 base/new 产品比对（串行重试驱动）：
**逐字节相同 242 个、两侧同拒 153 个、变化 0 个**。A64 发射器完全不经过
`_emit_ir_case_bini`（`_emit_fn` 在序言前分派到 `_emit_fn_a64`），所以
"≥100 同"成立且**一个产物都没变**。

### 5.4 自举不动点

`qlmc_new`（stage-0 编出）→ 编 `bootstrap/qlmc/qlmc.qma` 得 q2 → q2 编同一份
得 q3：**q2 == q3 逐字节相同**，md5 `12def9d9b429e000c49c60e91d1c542c`
（1749504 字节；两次自编约 6 s / 5.6 s）。

### 5.5 门禁

| 门禁 | 结果 |
|---|---|
| `check_docs.py` | PASS |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS（104 个已知缺口 ≤ 108，无新增） |
| `check_bad.py` | PASS（107 个负向用例两侧都按预期拒绝；41 个两侧正文逐字相同） |
| `tests/qlmc_test.py`（293 CASES） | **738 项通过、0 项失败** |
| `check_frame_slots.py` | PASS（`_emit_ir` 269 槽，余量 147） |

## 六、取舍与未做

* **只做 imm == 1**：`add d,d` 的等价性只在这个口径下显然成立。`r << 3` 这类
  形状仍是 `mov+shl`（`_emit_bini_peephole` 的 `shl r,3 → lea` 已另有一条，
  本次不碰）。
* **只做 BINI（立即数移位）**：运行时移位计数走 `OP_SHL`（CL 路径），上一级
  没有"shift 结果临时值 + 后继写回"的相邻形状可合并，本次不动。
* **只做相邻 IR**：中间夹 NOP 的形状不匹配（b81/bitrev 的 `i-1` 有 NOP，
  但 shift 与 OR 之间没有）。放宽到"跳过 NOP"可以多覆盖一些形状，但收益小，
  且"哪里有 NOP"依赖优化层 —— 留给后续任务。
* **不做跨基本块**：t 的活跃区间超出紧邻后继（比如分支里再用一次）就放弃。
* **不碰分配器**：临时值仍按原分配得到 d，本次只是**不写**它；这是"发射器
  级 coalescing"，不是寄存器分配级 coalescing。真正让分配器把 t 分到 R，
  需要分配器配合（写 scope 外，纪律不允许）。
* **b81 尚未完全追平 C**：改后 8 条/位 vs C 标量 7 条。剩下的 1 条差在循环
  控制（qlmc `add i; cmp i,32; jl` 三条 vs gcc `sub $1; jne` 两条 —— 循环
  反转/计数消去），不在本任务范围。对 C 向量版（gcc 外层循环向量化）
  还差 1.12×，那是自动向量化任务的目标。

## 七、复现

```bash
cd /root/Quelmara/wt-coalesce
# 基线/新编译器（均为 stage-0 冷编，约 10 分钟/次）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_base.exe
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_new.exe
# b81 反汇编（ELF）
wine build/qlmc_new.exe build bench/speed/quelmara/b81_bit_reverse.qma --target elf -o /tmp/b81.elf
objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 /tmp/b81.elf | sed -n '/400cd3:/,/400cec:/p'
# 形状预测（IR 侧）
wine build/qlmc_base.exe irdump tests/copy_coalesce.qma bitrev
# 自举不动点
wine build/qlmc_new.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/q2.exe
wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/q3.exe
cmp /tmp/q2.exe /tmp/q3.exe && echo OK
```

> 说明：共享机器上 Wine 偶发 `qlmc: 打不开 Quelmara.toml（文件存在但读取失败）`
> （并发 wine 进程多时 ~1%），是环境噪声、与本改动无关；串行重试后不再出现。
