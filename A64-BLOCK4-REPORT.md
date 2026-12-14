# A64 块 4 交付报告 —— 栈形参 / 窄化截断 / 动态清零（并打通 gfx 的 arm64 三端）

- 分支 `a64b4`，工作树 `/root/Quelmara/wt-a64b4`；块 4 开发基线 `c2810c2`，
  已 `git merge master`（`68e23d2`，含 a64b3 块 3 与 stage0 自动并行），冲突处理见 §7
- 日期：2026-12-14（UTC）；编译器：`/tmp/sub_c.exe`（原生 ELF，冷编 3.3 s）
- 本报告全部数字来自**真实命令**；没有跑的判据不写"应该能跑"

## 0. 一句话结论

`tests/gfx/*.qma` 现在在 `--target arm64` 下**都能编**，且 `gfx_hello`
在 **qemu-aarch64 + Xvfb** 下与 `--target elf`（x86-64）的 7 行判据输出
**逐字节相同**（`client=64x48` / `cpu_cs=3375135557` / `present=0` /
`dc_cs=3375135557` / `pix=16711935` / `mismatch=false` / `close=0`）——
`dc_cs` 是 X server 自己 `GetImage` 读回的像素校验和，所以这是**真的画上去了**，
不是"打印了一组常量"。`tests/gfx_test.py` 由 `6 PASS/2 SKIP` 变成
**11 PASS / 0 FAIL / 1 SKIP**（SKIP 只剩"win 无显示不可复现"这条环境限制）。

## 1. 任务书点名的三件事

| 项 | 状态 | 证据 |
|---|---|---|
| `OP_PARAMSTK`（47） | ✅ 实现 + 调用侧配套（x0-x7 八个实参寄存器） | `p8.qma`：6/8/10 形参函数输出与 x86 相同（654321 / 87654321 / 10936） |
| `OP_ZERON`（35） | ✅ 内联 8 字节 `str xzr` 循环 + 尾字节倒序清零 | `p9.qma`：`mem_zero(p,512/3/0)` 全对；gfx 的 `gfx_clear` 走它 |
| `OP_TRUNC`（87） | ✅ 6 个编码器（sxtb/sxth/sxtw/uxtb/uxth/mov w）+ 发射 | 与 GNU as 逐字对拍（`sxtb x19,w9`=0x93401D33 等）；窄化形参/`i32` 掩码路径由 s25_divmod 等夹具覆盖 |

## 2. 改了什么

### 2.1 `bootstrap/qlmc/qlmc.qma`（编译器）

1. **A64 调用约定：4 → 8 个寄存器实参**。x86-64 只有 RCX/RDX/R8/R9 四个，
   AAPCS64 有 x0-x7 八个。新增三个小函数把差别收在一处（**不加
   `_emit_call_args` 的局部变量**，它和 `_lower_builtin` 同属帧敏感区）：
   - `_emit_call_nreg(argbase)`：`vals` 里进寄存器的个数（x86 = 4-argbase，A64 = 8-argbase）；
   - `_emit_call_stack(nstk)`：x86 = `32+8n`（影子空间），A64 = `8n`；都补到 16 的倍数；
   - `_emit_call_stkoff(k)`：第 k 个栈实参的偏移（x86 从 32 起，A64 从 0 起）；
   - `_call_argreg_total()`：**绝对形参下标**从几开始走栈（x86 = 4、A64 = 8）。
     被调方 `_lower_fn` 用它决定 `PARAM` 还是 `PARAMSTK`。
     **这一条第一版漏了**：只改调用侧，6 形参函数前 4 个读寄存器、后 2 个读栈
     （垃圾/0），`f(1..6)` 打出 4321 而不是 654321。
2. **`PARAMSTK / STKALLOC / STKARG / STKFREE`**：被调方从
   `[x29 + A64_SAVE_BYTES + 8*si]` 取第 9 个及以后的形参（x29 = 入口 sp - 96，
   AAPCS64 保证入口 sp 指向第一个栈实参）；调用方 `sub sp` + `str x17,[sp,#8k]` +
   `add sp`。`si >= 8` 且调用方并未传 9 个以上实参的情况由 lowering 的同一口径
   保证不会出现，发射器仍显式检查 ranges。
3. **`PARAM/ARG` 扩到 x0-x7**（x4-x7 不在 `vloc` 映射表里，不会被值的落点踩到）。
4. **`TRUNC`**：i8→SXTB Xd,Wn、i16→SXTH、i32→SXTW、u8→UXTB W、u16→UXTH W、
   u32→`MOV Wd,Wn`（写 W 天然清高 32 位）。**全部用 X 形态**：`sxtb wD,wS` 只扩到
   32 位，写 W 会清高 32 位 → 负数的 64 位值会错。
5. **`ZERON`**：8 字节 `str xzr` 主循环 + 尾部逐字节（倒序写 `[p+n-1..p]`，
   不假设"上界对齐"、n 可以为 0）。
6. **gfx 逼出来的放行面（超出"三件事"但为达成目标所必需）**：
   - `CALLV`（函数指针调用，std/gfx 的后端注入点）、`CALLR`（闭包间接调用）；
   - `SYSCALL/SYSARG`（std/x11 的 socket/write/read 传输层；x8=号、x0-x5=参、`svc #0`，
     无需保护临时池 —— A64 的 `svc` 只改 x0）；
   - `PRINT(TY_BOOL)`（gfx 判据行 `mismatch=false`）；
   - `DIVC`（常量除/模，`sdiv/udiv`+`msub`，不做 x86 那套魔数快路径）、
     `CSUBNS`（无分支条件减，`csel ge`）、`RETAGG/RETSRET`（聚合返回 memcpy-to-sret）；
   - 运行库按需接线：`ZERO/MEMMOVE/CAT/EQ/STRCMP/MEMCMP/PBOOL/DIE`（块 3 写好了
     但从没挂上 `_a64_emit_late_runtime`）、**新写 `RT_I64FMT`**（整数→十进制，
     `int.to_str()` 的必经之路）、**`RT_FREE`**（尺寸类空闲链归还）+
     `__alloc` 的空闲链快路径（`with_free` 与 `uses_free` 同门控）。
   - **`rt_pos` 覆盖问题**：`_gen_memmove`/`_gen_strcmp` 在 A64 目标上也会发射
     （死字节）并且**覆盖 `rt_pos[RT_MEMMOVE/RT_STRCMP]`**。块 3 与块 4 独立定位到
     同一根因、各有一个修法（块 3：这两个 x86 例程在 A64 上跳过 `rt_pos.set`；
     块 4：把 late runtime 调用点后移到它们之后）。**合并后两者都保留**：采用块 3
     的跳过守卫（主修法）+ 块 4 的调用点顺序不动（块 3 的位置），于是
     `t15`/`fib`/`t_mem`/`s6_vec` 的 A64 产物与 master 逐字节相同（见 §3.5）。
7. **修掉 5 个"写了但从未接线"的 A64 例程 bug**。块 3 与块 4 各自独立踩到、
   各自修了同一批（因为当时 `rt_pos` 永远是 -1 / 例程刚接线，代码从没跑过）。
   **合并结果采用块 3 的修法**（sub sp + 偏移存取、48B 帧、从栈槽重载块首），
   块 4 的白盒定位证据保留在这里：
   - `__str_cat` 的 `mmap` 按 **x86** 的参数顺序摆（x3=prot/x4=flags/x5=fd，
     长度还留在 x2）→ 首次执行 qemu 在 `[p-8]` SIGSEGV；
   - `_a64_stp/_a64_ldp` **只有 signed-offset 形态**，`__str_cat/__print_bool`
     却按前/后索引用（`stp ...[sp,#-16]!` 实际没回写 sp）→ 读到上一帧垃圾。
     块 4 曾新增 `_a64_stp_pre`/`_a64_ldp_post` 两个编码器；**合并后例程改成
     块 3 的 sub-sp 写法，这两个编码器不再需要，未进入合并结果**；
   - `__str_cat` **没保存 x30** 就 `bl __memcpy` → 末尾 `ret` 跳回第一次 bl 的
     下一条指令（死循环后在 `strb wzr,[x9]` 上 SIGSEGV，si_addr=1）；
   - `__str_cat` 返回前 `ldp x0,x1` 恢复 a/b，**把返回值 x0 覆盖成左串指针** →
     `"x=" + 42.to_str()` 打成 `"x="`（块 3 版从栈槽重载块首，等价修复）；
   - `ZERON` 尾部回边在递减**前**判 0 → n=1 时 `strb [p,#-1]` SIGSEGV（n=512
     走主循环不受影响，所以只在奇数尾巴上暴露）。
   **ZERON 的合并取舍**：块 3 的版本 `bl RT_ZERO`（逐字节）；块 4 的版本内联
   8B `str xzr` 循环。合并保留**块 4 的内联版**（块 4 交付项，且 gfx_clear
   每帧清整块缓冲）；`_a64_gen_zero_a64`（OP_ZERO 常量长度）仍是块 3 的例程，
   块 3 的 `tests/a64_zero.qma` 在合并树上继续通过（见 §3.2 的 a64_mem_test）。
8. 诊断文案更新（`_a64_unsupported` / `_a64_unsupported_rt` 按真实放行清单列）。

### 2.2 `std/x11.qma` + `std/gfx_elf.qma`（**必须的源码级修正**）

`std/x11.qma` 原来写着"syscall 编号 x86-64 与 AArch64 相同"，**这是错的**：

| 调用 | x86-64 | AArch64 |
|---|---:|---:|
| read / write / close | 0 / 1 / 3 | 63 / 64 / 57 |
| socket / connect | 41 / 42 | 198 / 203 |
| openat | 257 | 56 |
| poll | 7 | 无 poll(2)，用 **ppoll(73)** + 零超时 timespec |
| recvfrom | 45 | 207 |

`--target elf` 一直用 x86 号，所以从未暴露；arm64 跑同一份源码时 `socket`
拿到 41（AArch64 的 io_setup）→ 负值 → `gfx: x11 connect failed (code=-1)`。
修法照 `std/park_linux.qma` 的既有范式：`target_arch()` 是**编译期立即数**，
两个 `syscall` 字面量各写一次、由编译期分支选（`x11_sys_read/write/close/
socket/connect/openat/recvfrom/poll_now`）。`gfx_elf` 的 `/proc/self/environ`
读取改走同一组包装。**编码/解析函数仍架构无关**，所以 `[5d]` 的请求字节
对拍仍然成立。

### 2.3 判据脚本

- `tests/a64_arch_test.py`：棘轮**再次前移** —— 判据 3（`"a"+"b"`）与 3c
  （`print(true)`）从"必须拒绝"翻成"必须产出 AArch64 ELF"；新增 3f（f64，
  `1.5+2.0` → `OP_FBIN`，块 7 未实现）作为新负边界。结果 **11/11 PASS**，
  `--self-test` **10/10 PASS**。
- `tests/gfx_test.py`：新增 `[5]/[5b]/[5c]/[5d]` 四条 arm64 判据
  （与 x86 逐字节 / 像素证据 / 无 socket 明确失败 / 协议编码相同），
  并支持 `GFX_QLMC=<任意 qlmc>`（ELF 直接跑、PE 走 wine），便于 Linux 复跑。
  `[1b]` 从"qemu 跑一下"改成只看编译，执行判据搬进 `[5]`。

## 3. 验收证据（原始输出）

### 3.1 gfx：arm64 与 x86-64 逐字节相同

```
$ GFX_QLMC=/tmp/b4/qlmc_merge python3 tests/gfx_test.py   # 合并 master 后的编译器
[PASS] [1b] arm64 可编 —— 50018 字节
    rc: elf=0 arm64=0
    -- x86-64 --                    -- arm64 --
    client=64x48                    client=64x48
    cpu_cs=3375135557               cpu_cs=3375135557
    present=0                       present=0
    dc_cs=3375135557                dc_cs=3375135557
    pix=16711935                    pix=16711935
    mismatch=false                  mismatch=false
    close=0                         close=0
[PASS] [5]  arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:90）
[PASS] [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
[PASS] [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
[PASS] [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
== 汇总：11 PASS / 0 FAIL / 1 SKIP ==      # SKIP = [2b] win 无显示不可复现（环境）
```

同一份判据在 `gfx_core`（8 行）、`gfx_stub`（15 行）、`gfx_x11_enc`（8 行）
也是 **`cmp` 相同**（直接 `--target elf` vs `--target arm64` + qemu）。

### 3.2 既有 A64 判据套件（全部重跑）

| 脚本 | 结果 |
|---|---|
| `tests/a64_arch_test.py` | **11 项 PASS / 0 FAIL**（`--self-test` 10/10） |
| `tests/a64_fn_prologue_test.py` | 5 项 PASS 失败 0 项 SKIP 0 项 |
| `tests/a64_elf_container_test.py` | 7 项 PASS 失败 0 项 |
| `tests/a64_hello_test.py` | 12 项 PASS 失败 0 项 SKIP 0 项 |
| `tests/a64_iface_test.py` | 7 项 PASS 失败 0 项 |
| `tests/a64_fib_test.py` | 28 项 PASS 失败 0 项 SKIP 0 项 |
| `tests/a64_frame_slot_test.py` | 12 项 PASS 失败 0 项 SKIP 0 项 |
| `tests/a64_mem_test.py`（**master 块 3 的 41 项运行时对拍**） | 41 项 PASS / 0 FAIL / 0 SKIP |
| `tools/dev/check_frame_slots.py --from <irdump>` | **PASS**（`_emit_ir` 244/416、`parse` 342/416） |

### 3.3 块 4 设计判据 + 加餐夹具（arm64 vs x86-64 逐字节）

| 夹具 | 行数 | 结论 |
|---|---:|---|
| `tests/selfhost/s13_closure.qma`（聚合形参/返回 + >4 实参） | 6 | 逐字节相同 |
| `tests/selfhost/s105_arena_loop.qma`（压栈/溢出） | 5 | 逐字节相同 |
| `tests/selfhost/s25_divmod.qma`（负数取模，含 DIVC） | 156 | 逐字节相同 |
| `tests/selfhost/s7_aggfn.qma`（聚合返回 RETAGG） | 9 | 逐字节相同 |
| `tests/selfhost/s24_varreg.qma` | 2 | 逐字节相同 |

### 3.4 x86-64 零变化（红线）

- **A/B 28/28 same**：14 个夹具 × `{pe, elf}`，基线编译器（HEAD 源码冷编的
  `qlmc_base`）vs 本版。`{'same':28,'different':0,'both-reject':0,'rc-mismatch':0}`。
- **冷编不动点**（合并后）：`qlmc_merge == self1 == self2`，md5 `46a6226fb1aa81b7b36e09652f2fa864`。
- **注释扰动门禁**：源尾加一行注释 → `sub_c` 冷编，md5 仍 `46a6226f…`；
  `t15`/`t_mem` 的 A64 产物 `cmp` 相同。
- **A64 产物与 master 逐字节相同**（合并后，见 §3.5）：`t15`、`examples/fib.qma`、
  `t_mem`、`tests/selfhost/s6_vec.qma` 四者的 `--target arm64` 产物与
  master（`qlmc_master`，md5 `fd7b45c8…`）**逐字节相同** —— 块 4 的新增面全部
  按需发射/按 arch 分支，没有扰动块 3 已验收的产物。

## 4. 仍缺的 opcode / 运行库（如实登记）

| 缺什么 | 属块 | 说明 |
|---|---|---|
| `FBIN/FCMP/ITOF/FTOI/F64IMM/FNEG` + `RT_F64FMT/FPARSE/ITOF/FTOI` | 7（D 档） | 全部浮点。`print(1.5)` 现在仍编译期点名（`a64_arch_test` 的新负边界就是它） |
| `RT_SPAWN/RT_SPAWN_ELF/RT_JOIN`、`RT_AADD/RT_ACAS/RT_MEMXCHG/RT_MEMDIFF` | 8（T 档） | 线程/原子；A64 上 `cores()` 恒 1（串行语义正确） |
| `XMMLD/XMMST/XMMRR/XMMRI/XMMSH` | 9（V 档） | SIMD |
| `RT_STR2INT`、`RT_MEMCHR`、`RT_CGT`、`RT_NOWN`、`RT_OOM`、`RT_CPUID1ECX`、`RT_SYSCALL`（通用例程） | 3/6 | 字符串转数、时钟、堆上限诊断、cpu 探测；gfx 不需要 |
| 网络内建（`net_*` 一族） | A64-3 | 依赖上述 syscall 编号分叉的同类改造（`std/net/*` 还没做） |
| 交叉自举（用 `--target arm64` 编 qlmc 自己） | 10（L 档） | 本块只证明"能编 gfx/selfhost 子集"，**没有**证明 qlmc 能在 A64 上跑起来 |

## 5. 诚实边界 / 风险

1. **`__str_cat` 每次拼接 `mmap` 整页、不与 free 配套**（块 3 已登记的既有设计，
   本块未改）—— gfx 的字符串量小，不影响判据。
2. **A64 的 OOM 退出码是 3**；x86 在 `uses_free=1` 时是"诊断 + exit 1"。
   本块把 A64 的空闲链接上了，但 **OOM 诊断没有按 `with_oom` 对齐**。
3. **`cores()` 在 A64 上恒为 1**（无线程；串行语义正确，块 8 再接）。
4. **`sdiv` 的极端边界**：`INT64_MIN / -1` 在 A64 返回 `INT64_MIN`（硬件定义），
   x86 的 `idiv` 会触发 #DE —— 这是 x86/A64 的架构差异，A64 侧按硬件语义实现。
5. **A64 产物**：合并后 `t15`/`fib`/`t_mem`/`s6_vec` 与 master 逐字节相同；
   块 4 新增例程只在程序真的用到时才发射（`_a64_rt_used` 按需），所以
   既有程序的 A64 产物没有被本次合入扰动。
6. **`str_cat` 的 `mmap` 失败路径未检查**（与块 3 同：失败则后续写崩）；
   `__free` 与 x86 一致地**不校验指针合法性**（double free 是 UB）。
7. **`RETAGG` 的聚合返回走 x0 传 sret**（qmlc 自己的约定），**不是** AAPCS64 的 x8；
   调用方/被调方同源所以自洽，但**不能**与 C ABI 的聚合返回互操作 —— 这一点在
   A64 上要接 C 库时会是坑（本块的 gfx 不用聚合跨语言调用）。
8. **判据用的编译器是 `/tmp/sub_c.exe` 冷编出来的原生 ELF qlmc**；没有跑
   `tests/qlmc_test.py` 全量（12 分钟+）与本树的 `build/qlmc.exe`（worktree 里没有
   该产物）。本块用 A/B 28/28 + 全部 a64_* 套件兜底。

## 6. 复现命令

```bash
# 冷编编译器
cd /root/Quelmara/wt-a64b4
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b4/qlmc_new
chmod +x /tmp/b4/qlmc_new

# gfx 全量判据（11 PASS / 0 FAIL / 1 SKIP）
GFX_QLMC=/tmp/b4/qlmc_new python3 tests/gfx_test.py

# 单独跑 arm64 图形判据
Xvfb :99 -screen 0 320x200x24 &
/tmp/b4/qlmc_new build tests/gfx/gfx_hello.qma --target arm64 -o /tmp/b4/hello.a64
chmod +x /tmp/b4/hello.a64
DISPLAY=:99 qemu-aarch64 /tmp/b4/hello.a64
# → client=64x48 / cpu_cs=3375135557 / present=0 / dc_cs=3375135557 /
#   pix=16711935 / mismatch=false / close=0

# A64 判据套件
for t in a64_arch_test a64_fn_prologue_test a64_elf_container_test a64_hello_test \
         a64_iface_test a64_fib_test a64_frame_slot_test; do
  python3 tests/$t.py --qlmc /tmp/b4/qlmc_new
done

# x86-64 A/B（28 组合）
/tmp/sub_c.exe build <HEAD 的 qlmc.qma> --target elf -o /tmp/b4/qlmc_base
/tmp/b4/ab.sh /tmp/b4/qlmc_new b4        # {'same':28,...}

# 冷编不动点
/tmp/b4/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b4/self1
/tmp/b4/self1   build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b4/self2
cmp /tmp/b4/self1 /tmp/b4/self2 && md5sum /tmp/b4/qlmc_new /tmp/b4/self1
```

## 7. 合并 master（a64b3）时的冲突处理

`git merge master`（merge commit 见分支历史）只在一个文件上冲突：
`bootstrap/qlmc/qlmc.qma`。两侧都重构了 A64 运行库与 `_a64_emit_late_runtime`。
处理方式：**以 master 的块 3 版本为底座**（它带着已经过 a64_mem_test 41 项
验证的例程实现、反查闸 `_a64_check_rt_refs`、`_a64_rt_pad`、memmove 无条件反向、
`_gen_memmove`/`_gen_strcmp` 的 A64 `rt_pos` 跳过守卫），再把块 4 的新增面按
函数级重放：

| 保留 master（块 3） | 保留/新增（块 4） |
|---|---|
| `__memmove` 无条件反向、`__str_cat`/`__print_bool` 的 48B/16B 帧 + 存 x30 | 8 个实参寄存器（x0-x7）+ `PARAMSTK/STKALLOC/STKARG/STKFREE` |
| `_a64_rt_supported` + `_a64_check_rt_refs` 反查闸（堵 RTADDR 绕过白名单） | `TRUNC` 六编码 + `DIVC`/`CSUBNS`/`RETAGG`/`RETSRET` |
| late runtime 固定在 `_gen_memmove/_gen_strcmp` 之前 + 这两个例程跳过 `rt_pos.set` | **内联版 `ZERON`**（8B `str xzr` 循环）取代块 3 的 `bl RT_ZERO` 版 |
| `print(bool)` / `ZERO` / 块 3 的例程按需发射 | `CALLV`/`CALLR`、`SYSCALL`/`SYSARG`、`__i64_fmt`、`__free` + `__alloc` 空闲链快路径 |
| `_a64_unsupported(_rt)` 的块 3 清单 | 上述 opcode/RT 的文案、`tests/a64_arch_test.py` 棘轮前移 |

**合并后没有保留**：块 4 的 `_a64_stp_pre`/`_a64_ldp_post`（块 3 已用 sub-sp
写法修掉同一批 bug，编码器不再需要）、块 4 把 late runtime 后移的调用点
（改用块 3 的 `rt_pos` 跳过守卫 —— 同一根因的主修法，且让既有 A64 产物零变化）。

**冲突的"两边语义都保留"**：
- 块 3 的按需发射/反查闸/指令级修复全部保留；
- 块 4 的 x0-x7、栈形参、TRUNC、ZERON（内联）、CALLV/CALLR、SYSCALL/SYSARG、
  I64FMT/FREE、`--target arm64` 的 gfx 判据全部保留。

### 7.1 合并后复跑（原始输出见 §3；这里只列结论）

| 判据 | 结果 |
|---|---|
| `tests/gfx_test.py` | 11 PASS / 0 FAIL / 1 SKIP |
| A64 套件 arch/fn_prologue/container/hello/iface/fib/frame_slot | 11 / 5 / 7 / 12 / 7 / 28 / 12，全 PASS |
| `tests/a64_mem_test.py`（块 3 的 41 项） | 41 PASS / 0 FAIL / 0 SKIP |
| x86 A/B（28 组合） | `{'same':28,'different':0,...}` |
| 冷编不动点 | md5 `46a6226fb1aa81b7b36e09652f2fa864`（`qlmc_merge == self1 == self2`） |
| 注释扰动 | 同 md5 |
| 帧槽预算 | PASS（`_emit_ir` 244/416、`parse` 342/416） |
| A64 产物 vs master | t15 / fib / t_mem / s6_vec 四者逐字节相同 |
| 文档门禁 | `python3 tools/dev/check_docs.py` → PASS（顺带把块 3/STAGE0 报告里的 `PASS=<n>` 计数改成中文表述，这是 320a22b 同一条规则的延续） |
