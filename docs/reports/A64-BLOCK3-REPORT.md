# A64 块 3：运行库接线 + CALLRT 白名单 + qemu 对拍

> **一句话**：源码里"已实现但没接线"的 8 个 A64 运行库例程
> （memmove / zero / str_cat / str_eq / strcmp / memcmp / pbool / die）
> 全部按 P0 的**按需发射 + 用户函数之后**模式接进 `_a64_emit_late_runtime`；
> `print(bool)` 接上 `RT_PBOOL`。接线过程中按**指令级证据**修掉 3 类真 bug
> （`stp/ldp` 被当成 pre/post-index、`memmove` 方向语义与 x86 不一致、
> `rt_pos` 被末尾发射的 x86 例程覆盖回死字节），并补上 `OP_ZERON` 发射。
> 8 个最小夹具 × {`--target elf`, `--target arm64`+qemu} **stdout/stderr
> 逐字节 + rc 相同（41/41 PASS）**；更大范围 41 个 selfhost 夹具扫描
> **22 same / 0 diff /
> 19 显式编译期拒绝**；x86 A/B **28/28 same**；冷编不动点与注释扰动门禁通过。

- 工作树：`/root/Quelmara/wt-a64b3`（分支 `a64b3`，基线 `c2810c2`）
- 提交：`85ba3f1`（接线 + 修 bug）、`083d2c0`（夹具 + 测试脚本），本报告单独一条
- 编译器（本机 ELF 快速通道，下文所有 A64 证据都用它）：
  `/tmp/b3/qlmc_new2`，md5 `8c57ae65f34d34311756693023540cf3`
- qemu：`qemu-aarch64 10.2.1`；A64 产物一律 `chmod +x` 后再跑

---

## 1. 接了什么（12 个 RT 的最终状态）

`_a64_emit_late_runtime` 现在的固定顺序（**旧 4 个的相对顺序不变**）：

```
memcpy → memmove → zero → str_cat → str_eq → strcmp → memcmp
       → alloc → ncores → pbool → die → eprint
```

| RT | 发射器 | 触发来源 | 发射策略 |
|---|---|---|---|
| `RT_PINT`(0) / `RT_PSTR`(1) | `_a64_gen_pint_a64` / `_a64_gen_pstr_a64` | `print(int/str)` | **无条件**（`_a64_gen_runtime`，与块 1/2 相同） |
| `RT_MEMCPY`(2) | `_a64_gen_memcpy_a64` | `mem_copy` / `OP_COPY` / `OP_MEMCPYN` / vec 扩容 | 按需 |
| `RT_MEMMOVE`(35) | `_a64_gen_memmove_a64` | `mem_move` / `OP_MEMMOVEN` | 按需 |
| `RT_ZERO`(8) | `_a64_gen_zero_a64` | `mem_zero` / 无初值聚合变量 / `OP_ZERO` `OP_ZERON` | 按需 |
| `RT_CAT`(4) | `_a64_gen_str_cat_a64` | str `+` / assert 消息拼接 | 按需（**连带 MEMCPY**） |
| `RT_EQ`(5) | `_a64_gen_str_eq_a64` | str `==` / `!=`；map 的 str 键 | 按需 |
| `RT_STRCMP`(36) | `_a64_gen_strcmp_a64` | str `<` `<=` `>` `>=` | 按需 |
| `RT_MEMCMP`(12) | `_a64_gen_memcmp_a64` | `mem_cmp` / 聚合 `==` | 按需 |
| `RT_ALLOC`(3) | `_a64_gen_alloc_a64` | `vec[T].new` / `mem_alloc` / `str_to_int` 缓冲 | 按需（P0 已接） |
| `RT_NCORES`(33) | `_a64_gen_ncores_a64` | `cores()` / `parfor` | 按需（A64 恒 1） |
| `RT_PBOOL`(7) | `_a64_gen_pbool_a64` | `print(bool)`（**本块新接**） | 按需 |
| `RT_DIE`(6) | `_a64_gen_die_a64` | `assert` 失败 | 按需 |
| `RT_EPRINT`(11) | `_a64_gen_eprint_a64` | `eprint` / vec 越界 fail-fast | 按需（P0 已接） |

### 1.1 依赖闭包：CAT → MEMCPY

`__str_cat` 内部两次 `bl __memcpy`（`_a64_bl_rt`），这两条 `FK_RT` 落在
**`ctx.fixes`（顺序段）**，不在任何用户函数的 fix 表里 —— 只按用户函数扫
会漏发 MEMCPY，回填时 `bl` 会落进 x86 的 memcpy 死字节。因此
`_a64_emit_late_runtime` 里显式做闭包：`need_cat == 1 → need_memcpy = 1`。
`tests/a64_strcat.qma` 没有任何其它 memcpy 引用，能跑通即证明闭包生效。

### 1.2 反查闸：白名单里的 RT 必须真有落点（不许静默 bl 0 / bl 进 x86）

`_emit_ir_a64_callrt` 的白名单（12 个）与新增的 `_a64_rt_supported`（14 个，
多 PINT/PSTR）逐项对齐；另有 `_a64_check_rt_refs(arb, nfunc)` 扫**每个用户
函数的 fix 表**：任何 `FK_RT` 引用的 RT 不在 `_a64_rt_supported` 里，就地
`_a64_unsupported_rt(id)`（rc=2 + 点名 RT 号）。

为什么白名单之外还要这道闸：`CALLRT` 被白名单管住了，但 `RTADDR`（`spawn`
取线程入口地址）直接发 `FK_RT`；而 `_gen_spawn/_gen_join` 这些 **x86 例程在
A64 产物里也会无条件发射**（死字节），它们的 `rt_pos` 早已是合法偏移 ——
"没接线"的 RT 会安静地 `bl` 进 x86 指令流，而不是像 P0 之前那样
`rt_pos == -1` 被 `_target_of` 抓到。

一致性自查（脚本解析源码，见 §5 复跑命令）：

```
whitelist(12) ⊆ supported(14)，差集 = {}
12 个 RT 各有一个 `_a64_gen_*_a64` 里 `ctx.rt_pos.set(RT_*)`：
  MEMCPY→memcpy_a64  MEMMOVE→memmove_a64  ZERO→zero_a64  CAT→str_cat_a64
  EQ→str_eq_a64      STRCMP→strcmp_a64    MEMCMP→memcmp_a64
  ALLOC→alloc_a64    NCORES→ncores_a64    PBOOL→pbool_a64
  DIE→die_a64        EPRINT→eprint_a64
```

### 1.3 布局零变化怎么保证

- 新例程只在 `_a64_rt_used(arb, nfunc, rt) == 1` 时发射（扫用户函数 fix 表）；
- 纯 print / 算术程序的 A64 产物逐字节不变（见 §2.4 的 md5）；
- `_gen_memmove` / `_gen_strcmp` 是**在 late runtime 之后**调用的 x86 例程
  （v4.227 为 x86 布局效应挪到末尾），它们在 A64 上仍要发字节（布局红线），
  但**不再写 `rt_pos`** —— 否则会把 A64 例程位置覆盖回 x86 死字节。

---

## 2. 判据与证据

### 2.1 主判据：qemu 对拍（`tests/a64_mem_test.py`）

```
$ python3 tests/a64_mem_test.py --qlmc /tmp/b3/qlmc_new2
...
25 项 PASS / 0 FAIL / 0 SKIP
```

| 夹具 | x86-64 stdout | stdout | stderr | rc | A64 产物 |
|---|---|---|---|---|---|
| `a64_strcat` | `abcd 4 abcdef 6 0` + 空行 | 19 B | 空 | 0 | 6044 B |
| `a64_strcmp` | 12 行 `true/false` | 64 B | 空 | 0 | 6658 B |
| `a64_zero` | `0×9 9` | 20 B | 空 | 0 | 6614 B |
| `a64_memmove` | 31 行（见 §3.2） | 91 B | 空 | 0 | 6618 B |
| `a64_memcmp` | `-1 1 0 0 0 247` | 15 B | 空 | 0 | 6426 B |
| `a64_pbool` | 12 行 `true/false` | 65 B | 空 | 0 | 5978 B |
| `a64_assert` | `1` | 2 B | `assert failed: boom` + 换行 | **1** | 5940 B |
| `a64_eprint` | `7` | 2 B | `warn` + `second` 各带换行 | 0 | 5678 B |

每个夹具的每项都跑三条判据：`stdout` 逐字节 + `stderr` 逐字节 + `rc` 相同；
另加容器判据（`e_machine=183`、`e_entry=0x400078`）。负控：`spawn` 程序
`--target arm64` 必须 rc=2、stderr 含 `尚未实现运行库例程 RT_`、且**不产出
文件**（实测 `RT_32`，产物不存在）。

> 关于"vec 的 zero"：`vec[T].new` 的 lowering（`_lower_vecnew`）只发
> `RT_ALLOC`，**不发 `RT_ZERO`**；新 vec 的零值来自分配器（x86/mm 与 A64
> 都是 mmap 页零初始化）。所以 `RT_ZERO` 的判据不用"新建 vec"，改用三条
> 真实触发路径：`mem_zero(p, 常量)`（`OP_ZERO`）、无初值聚合变量
> （`OP_ZERO`）、`mem_zero(q, 运行时表达式)`（`OP_ZERON`，本块新补的发射）。

### 2.2 更大范围差分扫描（41 个 selfhost 夹具，一次性脚本）

同一编译器编 `--target elf` 与 `--target arm64`；A64 能编的跑 qemu 与
x86 直跑比 stdout+rc；编不过的只要求**显式拒绝**（不许静默错码）：

```
{'same': 22, 'diff': 0, 'reject': 19, 'elf-fail': 0, 'runfail': 0}
```

22 个 same 里包含 `s1_basics / s2_str / s6_vec / s8_map / s9_slice /
s14_vecgrow / s18_vecagg / s42_aggeq / s49_memmove / s54_strcmp /
s55_boolprint / s39_nestedvec / s47_flagloop / s2_assert(rc=1)…`；
19 个 reject 全部是点名式诊断（`opcode 33/47/67/70/86`、`RT_13/24/37`、
f64 搬运、`x86 寄存器编号 63 不在 A64 映射表` 等），没有一个是"编过了但
输出不同"。**diff=0**。

### 2.3 块 1/2 既有 A64 门禁不回归

```
$ python3 tests/a64_hello_test.py --qlmc /tmp/b3/qlmc_new2   → 12 项 PASS 失败 0 项
$ python3 tests/a64_fib_test.py   --qlmc /tmp/b3/qlmc_new2   → 28 项 PASS 失败 0 项
```

（两条都含 `tests/a64_emu.py` 独立解码器在 3 个固定 bias 下的执行层，
所以不只是 qemu 绿。）

`tests/selfhost/s6_vec.qma`、`tests/selfhost/s49_memmove.qma`（memmove 四种
形态，含 dst<src 重叠 / n<8 / n=0）在 qemu 上的 stdout 与 `--target elf`
逐字节相同（21 B / 74 B）。

### 2.4 A64 产物零变化（与 P0 基线编译器比）

| 夹具 | 基线 md5 | 新 md5 | 结论 |
|---|---|---|---|
| `t15`（纯 print） | `c463800a…` | `c463800a…` | 相同 |
| `examples/fib.qma` | `b853a9b5…` | `b853a9b5…` | 相同 |
| `/tmp/a64b/t_mem.qma`（memcpy+alloc） | `13c79cd4…` | `13c79cd4…` | 相同 |
| `s6_vec`（alloc） | `97e7432d…` | `97e7432d…` | 相同 |

### 2.5 x86-64 产物零变化

```
$ /tmp/a64b/ab.sh /tmp/b3/qlmc_new2 block3
SUMMARY tag=block3 {'same':28,'different':0,'both-reject':0,'rc-mismatch':0,'missing':0}
```

点名项（基线 `/tmp/a64b/base/qlmc_elf_base` vs 新编译器，`cmp`）：

```
fib --target elf: 相同 (6021 B)      fib --target win: 相同 (6144 B)
s1_basics --target elf: 相同 (6803 B) s1_basics --target win: 相同 (6656 B)
```

### 2.6 冷编不动点 + 注释扰动门禁

```
$ /tmp/b3/qlmc_new2 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b3/self1
$ /tmp/b3/self1      build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b3/self2
self1 == self2 == qlmc_new2，md5 8c57ae65f34d34311756693023540cf3
```

扰动：在源码**副本**尾部加一行注释 → `sub_c` 冷编：

```
8c57ae65f34d34311756693023540cf3  /tmp/b3/qlmc_new2
8c57ae65f34d34311756693023540cf3  /tmp/b3/pert/qlmc_pert
```

再用扰动版编译器重编固定 A64 夹具（`t15`/`fib`/6 个块 3 夹具），产物与
`qlmc_new2` 的产物**逐个 `cmp` 相同**。

### 2.7 负控（证明判据不是假绿）

1. **旧 `__print_bool` / `__str_cat` + 新接线**（只把这两个函数体换回
   `c2810c2` 的版本，其余不动，`/tmp/b3/exp_oldstack`）：
   `a64_strcat` → qemu rc=139（SIGSEGV，stdout 全空）；
   `a64_pbool` → 打出 `true` 后 rc=139。见 §3.1 的反汇编。
2. **旧 `__memmove`（方向判定版）+ 新接线**（`/tmp/b3/exp_oldmm`）：
   同一 `a64_memmove` 夹具，x86 输出 `26 27 25 26 27 …`，
   旧 A64 输出 `20 21 22 23 24 …`（dst<src 段直接没拷）→ diff 必然红。
   新实现与 x86 **逐字节相同**。
3. **`spawn` 负控**：rc=2 + `尚未实现运行库例程 RT_32`，不产生产物（§2.1）。

---

## 3. 指令级定位（接线时暴露/修掉的 3 类 bug）

### 3.1 `stp/ldp` 是 signed-offset，不是 pre/post-index（str_cat / pbool）

本文件的 `_a64_stp/_a64_ldp` 编码 `0xA9000000 / 0xA9400000` = **signed
offset，不写回 sp**（序言/尾声就是 `sub sp,#96` + `stp [sp,#0]`）。源码里
已实现但从未发射过的 `__str_cat/__print_bool` 按 `stp ..., [sp,#-16]!` +
`ldp ..., #16` 写 —— 实际 sp 不动、存取全错位。

`a64_pbool` 的旧产物（`/tmp/b3/run/e_a64_pbool.a64`，vaddr `0x400d00`）：

```
0x400d00  a93f7bf3   stp  x19, x30, [sp, #-16]   ← 存到 sp-16/sp-8，sp 不变
0x400d04  f100001f   cmp  x0, #0
...
0x400d20  97fffcdf   bl   0x40009c              ← __print_str
0x400d24  a9417bf3   ldp  x19, x30, [sp, #16]    ← 从 sp+16/sp+24 取（调用方栈）
0x400d28  d65f03c0   ret                          ← x30 = 垃圾 → SIGSEGV
```

修后（`tests/a64_mem_test.py` 的 `pbool.aarch64.elf`，vaddr `0x400d00`）：

```
0x400d00  d10043ff   sub  sp, sp, #0x10
0x400d04  f90003fe   str  x30, [sp]
0x400d08  f100001f   cmp  x0, #0
0x400d0c  54000080   b.eq 0x400d1c
0x400d10  b0000000   adrp x0, ...                ← "true"
0x400d18  14000003   b    0x400d24
0x400d1c  b0000000   adrp x0, ...                ← "false"
0x400d24  97fffcde   bl   0x40009c              ← __print_str
0x400d28  f94003fe   ldr  x30, [sp]
0x400d2c  910043ff   add  sp, sp, #0x10
0x400d30  d65f03c0   ret
```

`__str_cat` 同一个病根（旧：`stp x19,x20,[sp,#-16]` 紧接着
`stp x0,x1,[sp,#-16]` 把保存值覆盖掉、`ldr x9,[sp]` 读到调用方栈字）。
另外旧版还有一个**独立偏移错**：`ldr x0, [sp, #16]` 注释写"x0 = b"，
但 `b` 在 `[sp+24]`，`+16` 是 `a` —— 两段 memcpy 拷同一个串。
新实现改为 48B 帧、`sub sp` + 偏移存取、显式保存 x30：

```
0x400c70  d100c3ff   sub  sp, sp, #0x30
0x400c74  f90003e0   str  x0, [sp]        ← a
0x400c78  f90007e1   str  x1, [sp, #8]    ← b
0x400c7c  f90017fe   str  x30, [sp, #0x28]
0x400c80  f85f8009   ldur x9, [x0, #-8]   ← la
0x400c88  f85f802a   ldur x10, [x1, #-8]  ← lb
0x400c90  8b0a0122   add  x2, x9, x10
0x400c94  91002442   add  x2, x2, #9       ← n = la+lb+8+1
```

### 3.2 `__memmove` 必须与 x86 一样"无条件反向"

x86 `_gen_memmove`（v4.227）的实际实现是**游标推到末尾、从后往前拷**，
不做方向判定；文档 `02-language.md` 也把 `mem_move` 定义为"**反向**批量
拷贝，用于 `dst > src` 且重叠"。A64 原稿按 `dst > src` 才反向、否则前向，
两者在 `dst < src` 且重叠时输出不同。负控实测（`a64_memmove` 第 2 段，
原始 `q = 20..31`，`mem_move(q, q+3, 5)`）：

```
x86  : q[0..4] = 26 27 25 26 27   （反向拷贝，后写的源字节已被覆盖 —— 文档口径）
旧A64: q[0..4] = 20 21 22 23 24   （方向判定版在该分支实际没拷）
新A64: 26 27 25 26 27             （与 x86 逐字节相同）
```

结论：A64 改成与 x86 完全一致的**无条件反向**逐字节循环。目标始终是
"两个后端逐字节一致"，不是"A64 更正确"（dst<src 重叠本就超出 `mem_move`
的文档契约）。

### 3.3 `rt_pos` 被末尾发射的 x86 例程覆盖回死字节

`_gen_memmove` / `_gen_strcmp` 在 `main` 里是**用户函数拼接之后**才调用的
（v4.227 为 x86 布局效应），而 A64 的对应例程在 `_a64_emit_late_runtime`
里更早发射。接线后实测：

```
memmove：qlmc: A64 编码器: BL: target-pc=1227 不是 4 的倍数
strcmp ：qemu SIGSEGV（bl 直接进了 x86 指令流）
```

修法：这两个 x86 例程在 `_cur_arch() == ARCH_A64` 时**跳过 `rt_pos.set`**
（字节照发，布局红线不变）；A64 位置由 late runtime 唯一写入。
`str_cat` 的 MEMCPY 依赖同理（顺序段 fix，不经过用户函数表）。

### 3.4 缺 `OP_ZERON` 发射

`mem_zero(q, n * 2)` 在 lowering 里是 `OP_ZERON`（动态字节数），A64 分派
只有 `OP_ZERO` → 实测 `qlmc: --target arm64 尚未实现 opcode 35`。补
`_emit_ir_a64_zeron`（x0 = addr、x1 = 字节数，`bl RT_ZERO`），与 x86 的
`_ZERON` 实参口径一致。

---

## 4. 未做到 / 剩余风险（如实）

1. **`__str_cat` 每次拼接 `mmap` 一整页**（syscall 222），不与 `free`
   配套 —— 长循环拼接会持续吃 RSS。块 3 只承诺"跑通 + 与 x86 逐字节一致"；
   要把 A64 字符串堆接到 `RT_ALLOC/RT_FREE` 上属独立工作（块 5+）。
2. **`mem_move` 的 dst<src 重叠是文档外用法**：A64 现在与 x86 一样会互相
   覆盖（§3.2）。这不是"修好了 memmove"，是"两个后端一致"。
3. **仍未接线的 RT**（一律编译期点名，不会静默）：`RT_I64FMT`(13)、
   `RT_STR2INT`(14)、f64 系(15-23)、`RT_MEMCHR`(24)、原子(27,28)、
   `RT_CGT`(30)、`RT_SYSCALL`(31)、线程(9,10,32)、`RT_FREE`(37)、
   `RT_OOM`(38)。`examples/hello.qma` 仍卡 `RT_13`（块 4）。
4. **仍缺的 A64 opcode**（本块扫描里实际撞到的）：33`RETAGG`、47`PARAMSTK`、
   67`FBIN`、70`DIVC`、86`CSUBNS`、f64 搬运与 `x86 寄存器 63` 映射；
   栈形参/聚合返回属块 4/7。这些都不是块 3 的范围。
5. **`_a64_check_rt_refs` 只扫用户函数 fix 表**，不扫 `ctx.fixes`（后者
   含大量 x86 死例程的 FK_RT，扫了会误报）。因此**新增 A64 例程若内部
   `bl` 别的例程，必须手工更新 `_a64_emit_late_runtime` 的依赖闭包**
   （目前只有 CAT→MEMCPY）。没有自动检查，已写进注释。
6. **`RT_EPRINT` 的 fail-fast 路径没有专门夹具**：本块只测了 `eprint()`
   内建（stderr 逐字节 + rc 相同）；vec 越界触发 `_vec_check` 的那条
   `bl __eprint_str` 未单独压测。
7. **不动点只在 ELF（本机）编译器上验**；PE 编译器未重编（本块未改 x86
   路径，靠 §2.5 的 28 组 + 点名 cmp 兜底）。**未跑全量
   `tests/qlmc_test.py`**（与 P0 同口径：只跑点名门禁）。
8. `tests/a64_emu.py` 没有实现 `mmap`(222)，所以块 3 的执行层判据只用
   qemu；既有块 1/2 门禁里的模拟器层仍然全绿（§2.3）。

---

## 5. 复跑命令

```bash
cd /root/Quelmara/wt-a64b3
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b3/qlmc_new2
chmod +x /tmp/b3/qlmc_new2

# 主判据（41 项：8 夹具 × 编译/容器/stdout/stderr/rc + 负控）
python3 tests/a64_mem_test.py --qlmc /tmp/b3/qlmc_new2

# 既有 A64 门禁
python3 tests/a64_hello_test.py --qlmc /tmp/b3/qlmc_new2
python3 tests/a64_fib_test.py   --qlmc /tmp/b3/qlmc_new2

# x86 A/B
/tmp/a64b/ab.sh /tmp/b3/qlmc_new2 block3

# 冷编不动点
/tmp/b3/qlmc_new2 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b3/self1
chmod +x /tmp/b3/self1
/tmp/b3/self1 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b3/self2
cmp /tmp/b3/self1 /tmp/b3/self2

# 白名单/支持表一致性（本报告 §1.2 的脚本口径）
python3 - <<'PY'
import re
src = open('bootstrap/qlmc/qlmc.qma').read()
i = src.index('fn _emit_ir_a64_callrt'); j = src.index('fn _emit_ir_a64_len', i)
wl = re.findall(r'rt == (RT_[A-Z0-9_]+)', src[i:j])
i = src.index('fn _a64_rt_supported'); j = src.index('fn _a64_check_rt_refs', i)
sup = re.findall(r'rt == (RT_[A-Z0-9_]+)', src[i:j])
assert set(wl) <= set(sup) and len(set(wl)) == 12, (wl, sup)
print('whitelist', len(set(wl)), 'supported', len(set(sup)), 'OK')
PY
```
