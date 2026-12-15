# A64-GFX-REGRESSION-REPORT —— arm64 gfx SIGSEGV（LICM 外提值 × STORE8I scratch）

> 工作树 `/root/Quelmara/wt-a64reg`（分支 `a64reg`，基于 master `2adbc94`）。
> 修复提交 `6a2a2ae`；VERSION 未改（仍 `5.58.0`）。
> 环境：Ubuntu + wine-10.0 + Xvfb + qemu-aarch64 10.2.1 + aarch64 binutils。

## 1. 结论

- **现象**：`tests/gfx/gfx_hello.qma --target arm64` 在 Xvfb 下 `SIGSEGV`（qemu 报
  `uncaught target signal 11`，rc=139）；同一份源码的 `--target elf` 正常。
- **回归点**：分阶段自举链定位到 **`f132d20`（merge licm：LICM 窄口径启用）**。
  它之前的 `C0`（`4394cf3` 源）编出的 arm64 产物正常；从 `C1` 起每一级都崩。
- **根因不在 LICM 判据，而在 A64 发射器**：`_emit_ir_a64_store8i` 把**临时池寄存器
  x9** 当下标 scratch 写。LICM 只是第一个制造出"在 `STORE8I` 之前定义、之后还要读"
  的合法临时值（外提值按 `_licm_ranges` 正确钉到 `[循环头, 回边]`，分配器正确
  分到 x9），于是这条指令把外提值覆盖成循环下标；第二轮 `strb` 用错基址
  → `si_addr=1`。该缺陷自 A64 块 3（`09a44e7`）起潜伏，不是 LICM 引入的。
- **修复**：`STORE8I` 的第三个 scratch 从 x9 改成 **x13**（与其它 A64 发射器一致：
  x16 值 / x17 基址 / x13 下标；x13..x15、x16、x17 都不进 `vloc`）。只改
  `bootstrap/qlmc/qlmc.qma` 的一个函数（+10/−3），不动 LICM、不改 x86 发射器、
  不加 A64 目标特判。
- **判据**：`tests/gfx_test.py` 25 PASS / 0 FAIL / 1 SKIP（修复前 17 PASS /
  8 FAIL / 1 SKIP，8 条红全是 arm64 图形）；`run_a64_gates.sh` 8 级全 PASS；
  `a64_mem` 41 PASS、`a64_arch` 22 PASS、`a64_f64` 44 PASS；冷编不动点
  ELF `F1=F2=F3`、PE `F1.pe=G1.pe=G2.pe`；x86 产物 A/B 0 差异；
  `check_docs` / `check_cases` / `check_bad` 全 PASS。

## 2. 复现（修复前）

```bash
cd /root/Quelmara/wt-a64reg
mkdir -p build && cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe  # md5 0fe26360…
wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target arm64 -o /tmp/a64reg/gfx_bad
chmod +x /tmp/a64reg/gfx_bad
Xvfb :91 -screen 0 320x200x24 &
DISPLAY=:91 qemu-aarch64 /tmp/a64reg/gfx_bad
# → Segmentation fault (core dumped)，rc=139
# qemu: uncaught target signal 11 (Segmentation fault) - core dumped
```

对照：同一夹具 `--target elf` 在 Xvfb 下 rc=0，stdout 7 行：

```text
client=64x48
cpu_cs=3375135557
present=0
dc_cs=3375135557
pix=16711935
mismatch=false
close=0
```

起 Xvfb 之前跑 arm64 产物会走"连不上 socket → exit(1)"路径（rc=1），
这是**负向语义**，不是本次回归；起 X 后崩才是。

`-strace` 显示崩溃发生在 `socket(PF_UNIX,…)` 返回之后、`connect` 之前：

```text
openat(AT_FDCWD,"/proc/self/environ",O_RDONLY) = 3
read(3,0x40000000,65536) = 977
socket(PF_UNIX,SOCK_STREAM,0) = 3
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x0000000000000001} ---
```

## 3. 回归定位：分阶段自举链

按任务给定口径，用 `/tmp/lead-master/q13` 逐级编五个提交的源码：

| 步骤 | 编译器 | 编译的源码 | 产物 |
|---|---|---|---|
| 1 | `q13` | `4394cf3`（v5.57 收口） | `C0` |
| 2 | `C0` | `f132d20`（merge licm） | `C1` |
| 3 | `C1` | `bf00a4e`（merge unroll） | `C2` |
| 4 | `C2` | `2faf866`（merge bnorm） | `C3` |
| 5 | `C3` | `7ecdfa6`（merge ifconv） | `C4` |

每个编译器编同一份 `tests/gfx/gfx_hello.qma --target arm64`，在
`DISPLAY=:91` 下用 `qemu-aarch64` 跑：

| 编译器（源码） | arm64 产物 md5 | 运行结果 |
|---|---|---|
| `q13`（旧基线） | — | rc=0 |
| `C0`（`4394cf3`） | `2585d37c…` | **rc=0** |
| `C1`（`f132d20`） | `1761e247…` | **rc=139** |
| `C2`（`bf00a4e`） | `1761e247…` | rc=139 |
| `C3`（`2faf866`） | `1761e247…` | rc=139 |
| `C4`（`7ecdfa6`） | `1761e247…` | rc=139 |
| master PE `0fe26360…` | `1761e247…` | rc=139 |

**第一个崩的提交是 `f132d20`（LICM）**；之后四个提交的产物 md5 完全相同，
说明崩溃形状没有继续变化。`C0` 与 `C1` 的产物差异只在 LICM 插入的那条指令
（见 §4.1），所以下一步把范围收窄到"LICM 外提值 + A64 发射"。

## 4. 根因

### 4.1 IR 形状：`x11_enc_sockaddr_un` 的字节复制循环

`gfx_hello` 建窗时调用 `std/x11.qma` 的 `x11_enc_sockaddr_un(buf, path, path_len)`：

```quelmara
mem_zero(buf, 110)
x11_u16(buf, 0, AF_UNIX)
let mut i = 0
while i < path_len {
    mem_store8(buf + 2 + i, 0, mem_load8(path + i, 0))
    i = i + 1
}
```

`buf + 2` 是循环不变量。用两个编译器的 `irdump` 对比同一函数：

```text
C0（4394cf3 源，ir=49）:
  15  JMP     imm=4
  17  LAB     imm=1
  20  BINI    dst=13(r8)  a=1  b=3  imm=2      ← buf + 2，每轮重算
  26  LOAD8I  dst=19(r9)  a=2  b=10
  28  STORE8I dst=19(r9)  a=13 b=10

C1（f132d20 源，ir=50）:
  15  BINI    dst=33(r8)  a=1  b=3  imm=2      ← 预头新临时值 nv
  16  JMP     imm=4
  18  LAB     imm=1
  21  MOV     dst=13(r9)  a=33
  27  LOAD8I  dst=19(r10) a=2  b=10
  29  STORE8I dst=19(r10) a=13 b=10
```

`C1` 的 IR 本身是正确的：`nv` 在预头算一次，循环体内用 `MOV dst,nv`；
`_licm_ranges` 把 `nv` 的活跃区间钉到 `[h, 回边]`（`vstart=h`、`vend=e+1`），
并断言盖住每个读点。`nv` 是 `vpin=0` 的临时值，`_alloc` 按区间把它分到
**x86 R8**；A64 位置映射 `_a64_reg_of` 把 R8 映射成 **x9**
（`_tmp_reg` 池的第一个：R8/R9/R10/R11 → x9/x10/x11/x12）。

### 4.2 崩溃指令：`STORE8I` 把 x9 当下标 scratch

`_emit_ir_a64_store8i` 的实现（修复前）：

```quelmara
_a64_to_reg(fc, A64_SCR2, ins.dst)   // 值   → x16
_a64_to_reg(fc, A64_SCR,  ins.a)     // 基址 → x17
_a64_to_reg(fc, 9,       ins.b)      // 下标 → x9   ← 与临时池冲突
_a64_put(code, _a64_strb_reg(A64_SCR2, A64_SCR, 9))
```

崩溃产物的反汇编（`x11_enc_sockaddr_un`）：

```asm
406664: mov  x17, x19          ; x19 = buf
406668: add  x16, x17, #2      ; nv = buf + 2（LICM 预头）
40666c: mov  x9,  x16          ; nv → x9（分配器钉的寄存器）
406670: b    4066a4
406674: mov  x10, x9           ; MOV dst,nv（循环体每轮读 nv）
406680: ldrb w16, [x20, x23]   ; path[i]
40668c: mov  x17, x10          ; 基址 = nv
406690: mov  x9,  x23          ; 下标 i → x9   ← 覆盖 nv
406694: strb w16, [x17, x9]    ; *(nv + i) = path[i]
```

第一轮：`x9 = buf+2`，`x10 = buf+2`，写 `buf+2+0` 正确；循环尾
`x9 = x23 = 0`。第二轮回到 `406674` 时 `x10 = x9 = 0`，再执行
`mov x9, x23`（=1）后 `strb` 地址变成 `0 + 1 = 1` ——与 `-strace` 的
`si_addr=1` 完全吻合。

`qemu-aarch64 -one-insn-per-tb -d cpu` 的单步日志证实（PC 偏移 `0x406694`）：

```text
PC=…e690  X09=0 X10=0 X17=0 X19=…04c0 X23=1
PC=…e694  X09=1 X10=0 X17=0 X19=…04c0 X23=1
```

### 4.3 为什么以前没炸（潜伏期）

- `_emit_ir_a64_store8i` 自块 3（`09a44e7`）就写成 x9。在此之前，A64 夹具里
  没有一个 vreg 在 `STORE8I` 处**跨指令活着**并要求住进 x9（`_alloc` 的临时池
  只给"区间不跨调用"的临时值；大多数临时值在 `STORE8I` 之前已死）。
- `f132d20` 启用 LICM 后，`buf+2` 的外提值第一次成为"预头定义、循环体每轮读"
  的临时值，且分配器**按正确的活跃区间**把它钉在 x9 —— 发射器与分配器对
  "x9 里有什么"的约定在这里第一次冲突。
- x86 侧同 opcode 用 **RCX** 做值 scratch（`_emit_ir` 的 `OP_STORE8I` 分支），
  RCX 不在 `_alloc` 的任何池里（变量池 RBX/R12-R15/RSI/RDI、临时池 R8-R11），
  所以 x86 不受影响。A64 侧本来也应选一个"不进 vloc"的 scratch，却选了 x9。

## 5. 修复

`bootstrap/qlmc/qlmc.qma`，`_emit_ir_a64_store8i`：

```diff
-    _a64_to_reg(fc, 9, ins.b)                   // 下标 → x9
-    _a64_put(code, _a64_strb_reg(A64_SCR2, A64_SCR, 9))
+    _a64_to_reg(fc, 13, ins.b)                  // 下标 → x13
+    _a64_put(code, _a64_strb_reg(A64_SCR2, A64_SCR, 13))
```

安全性：`_alloc` 只会把 vreg 分到两类位置 ——
`_cs_reg`（x86 RBX / R12..R15）与 `_tmp_reg`（x86 R8..R11）；x86 编号 0/1/2
在 `_a64_reg_of` 里映射为 x13..x15，文档明确它们"不进 `vloc`，发射器 scratch
可自由用"，同文件的 `LOAD8X` / `STORE8X` / `ADDRX` / `ADDRXN` 等也一直在用
x13/x14/x15。x16/x17（IP0/IP1）同样不在 `vloc`。所以 `STORE8I` 的三个 scratch
（x16 值 / x17 基址 / x13 下标）都不会覆盖任何存活 vreg。

修复后同一段反汇编：

```asm
406690: mov  x13, x23
406694: strb w16, [x17, x13]
406698: …
```

## 6. 判据（修复后，真实输出）

### 6.1 gfx 全套

```bash
cp /tmp/a64reg/F1.pe build/qlmc.exe     # 或 GFX_QLMC=/tmp/a64reg/F3
python3 tests/gfx_test.py
```

```text
== 汇总：25 PASS / 0 FAIL / 1 SKIP ==
```

- 修复前同一命令（GFX_QLMC 指向 master 旧 PE）：
  `17 PASS / 8 FAIL / 1 SKIP`，8 条红全部是 arm64 图形项
  （`[5]`/`[5b]`/`[5c]`/`[6b]`/`[6c]`/`[7b]`/`[8]`/`[8b]`）。
- 唯一 SKIP 是 `[2b] win 无显示设备`：本机 wine 在空 `DISPLAY` 下仍能
  `GetDC(NULL)` 成功，属既有环境边界，与本次修复无关。
- `gfx_hello` 的 arm64 stdout 与 x86-64 **逐字节相同**（7 行，见 §2），
  `cpu_cs == dc_cs`。

### 6.2 8 级 A64 门禁

```bash
bash tools/dev/run_a64_gates.sh --qlmc /tmp/a64reg/F3 --qlmc-elf /tmp/a64reg/F3 \
     --workdir /tmp/a64reg/ci_chain
```

```text
== 汇总：8 PASS / 0 FAIL / 0 SKIP ==（总耗时 113.35s）
  a64_mem       41 PASS / 0 FAIL
  a64_arch      22 PASS / 0 FAIL
  a64_prologue   5 PASS / 0 FAIL
  gfx           25 PASS / 0 FAIL / 1 SKIP
  ucore_parity  10 PASS / 0 FAIL
  a64_str2int   48 PASS / 0 FAIL
  toml_serial   64 PASS / 0 FAIL
  a64_f64       44 PASS / 0 FAIL
```

（同一套门禁用 `build/qlmc.exe`＝修复后的 PE 再跑一次也是 8 PASS；
`gfx` 项同样 25 PASS / 0 FAIL / 1 SKIP。）

### 6.3 冷编不动点 / 自举链

分阶段链继续往下：

```text
C4（7ecdfa6 源）--编 fixed 源--> F1 --编 fixed 源--> F2 --编 fixed 源--> F3
md5: F1 = F2 = F3 = ec30c4801c8ee7f70d8fe8f034550e5b
```

即 stage-1（F1）、stage-2（F2）、stage-3（F3）三级产物逐字节相同：
**stage2 == stage3**（且 stage1 == stage2）。

PE 侧（官方冷编路径）：

```text
md5: F1.pe = G1.pe = G2.pe = f410cc1c200fcefb927f310065d031e7
```

### 6.4 x86 产物逐字节不变

```bash
python3 tools/dev/product_ab.py --base /tmp/a64reg/C4 --new /tmp/a64reg/F3 \
        --targets pe,elf --jobs 8
```

```text
夹具: 118 个 × 目标 pe,elf
[pe]  逐字节相同 111 组、两侧同拒 7 组、差异 0 组
[elf] 逐字节相同 109 组、两侧同拒 9 组、差异 0 组
product_ab: PASS（x86 产物逐字节不变）
```

同一份 `tests/gfx/gfx_hello.qma --target arm64` 用 PE 与 ELF 两个修复后
编译器编出的产物 md5 相同（`5730d892…`）。

### 6.5 仓库门禁

```bash
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
```

```text
check_docs : PASS（无过期断言、索引完整、数字单一来源、版本号同源）
check_cases: RATCHET PASS（108 个已知缺口 <= 基线 108，无新增）
check_bad  : PASS（107 个负向用例两侧全部按预期编不过）
```

`VERSION` 未改：`git diff 2adbc94 -- VERSION` 为空，仍 `5.58.0`。

## 7. 复跑命令（完整）

```bash
# 0) 准备
cd /root/Quelmara/wt-a64reg
mkdir -p build
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # 旧基线（对照）
# 修复后编译器（本报告用分阶段链产物 F3；也可用修复后 PE）
chmod +x /tmp/a64reg/F3

# 1) 回归定位（需要 /tmp/lead-master/q13 与五个提交的源码快照）
/tmp/lead-master/q13 build bootstrap/qlmc/qlmc.qma --target elf -o C0   # 在 4394cf3 源码树
# 之后按 §3 的表格逐级换源码树；每级用它编 gfx_hello 后在 Xvfb 下跑

# 2) 修复后门禁
GFX_QLMC=/tmp/a64reg/F3 python3 tests/gfx_test.py
bash tools/dev/run_a64_gates.sh --qlmc /tmp/a64reg/F3 --qlmc-elf /tmp/a64reg/F3 \
     --workdir /tmp/a64reg/ci_chain
python3 tools/dev/product_ab.py --base /tmp/a64reg/C4 --new /tmp/a64reg/F3
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
```

## 8. 边界与未做

- 只在 `qemu-aarch64` 下验证，没有真实 AArch64 硬件；qemu 的用户态信号号与
  `si_addr` 已足够定位到具体指令与寄存器。
- 修复只动 A64 发射器；没有改 LICM 判据、没有加 `--target arm64` 特判、
  没有为"绕过崩溃"缩小 LICM 的适用范围。
- 审计了 A64 **按函数发射**路径里所有硬编码 `x9..x12` 的使用：只有
  `_emit_ir_a64_store8i` 这一处落进临时池；其余 scratch 都是 x13/x14/x15 或
  x16/x17。运行库例程（`print_int`/`str_cat`/`memcpy` 等）用 x9..x12 是
  **caller-saved ABI 内**的正常行为，不在本问题范围。
- 未新增夹具：`tests/gfx/gfx_hello.qma`（及其 `x11_enc_sockaddr_un` 路径）
  就是这条回归的既有判据；新增夹具会改变 `check_cases` 的棘轮基线。
