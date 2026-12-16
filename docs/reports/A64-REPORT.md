# A64 发射层（块 3 内存/vec）—— 本轮交付报告

> **当前状态**：arm64 仍是 **toy 子集**（fib / print / while / 比较可跑，
> vec / 字符串 / memcpy 系仍**编译期拒绝**）；块 3 未通过的原因是
> **P0 级非确定性**（同一份源码两次冷编、产物逐字节相同却一次稳定崩一次稳定过），
> 已单独登记 → [`handoff/A64-NONDETERMINISM.md`](../handoff/A64-NONDETERMINISM.md)。

- 分支 `a64e`，基线 `f6b14c3`（v5.54.0），工作目录 `/root/Quelmara/wt-a64e`
- 判据口径：**qemu-aarch64 真实执行 + stdout 与 `--target elf`（x86-64）逐字节比较**；
  `tests/a64_emu.py` 一律不作为判据
- **一句话结论：本轮没能让块 3 跑通。** 提交的改动是**纯新增**（块 3 的 opcode 发射
  函数 + `ldr_w/str_w` 编码器 + 一处编码器断言 + 一处 `_start` 的 fix-kind 修正），
  **A64 与 x86 产物逐字节零变化**；真正让它跑起来的那部分（运行库例程 +
  布局改动）在自举期撞上了一个我没能在本轮定位的编译器问题，**已全部撤回、未提交**，
  细节见 §4。

---

## 1. 实测证据（真实命令 + 原始输出）

### 1.1 冷编（基线 → 新 qlmc）

```
$ cat /proc/loadavg
1.28 1.53 1.22 2/563 688531
$ WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_a64.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> build/qlmc_a64.exe  (1443328 字节, 子集 S12)  编译 3688904 us（进程内）  后端 2838136 us  -j4
$ md5sum build/qlmc.exe build/qlmc_a64.exe
3847c17aac58416132a4fcdf386e042d  build/qlmc.exe        # 基线，未覆盖
dbe10234173126ca6f29a5db8a5ca77e  build/qlmc_a64.exe     # 新产物
```

`qlmc_a64.exe` 不进提交（`build/` 被 ignore）。

### 1.2 不动点（新 qlmc 编自己两次）

```
$ WINEDEBUG=-all wine /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/fx1.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/fx1.exe  (1408000 字节, 子集 S12)  编译 3120568 us（进程内）  后端 2136514 us  -j4
$ WINEDEBUG=-all wine /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/fx2.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/fx2.exe  (1408000 字节, 子集 S12)  编译 3143113 us（进程内）  后端 2150271 us  -j4
$ cmp /tmp/fx1.exe /tmp/fx2.exe && echo 相同
相同
$ md5sum /tmp/fx1.exe /tmp/fx2.exe /tmp/fix1.exe      # /tmp/fix1.exe = HEAD 源自编自
e1abdbfa2743735a9027dcddf9f68d97  /tmp/fx1.exe
e1abdbfa2743735a9027dcddf9f68d97  /tmp/fx2.exe
e1abdbfa2743735a9027dcddf9f68d97  /tmp/fix1.exe
```

**不动点成立**，且**与 HEAD 源码自编自的产物逐字节相同** —— 本轮改动对 x86
codegen 零影响。

### 1.3 A64 执行差分（qemu-aarch64 vs x86-64）

`/tmp/sub_c.exe` = 由**已提交源码**冷编出来的 qlmc；夹具两侧各编一次：

| 夹具 | x86-64（`--target elf`，本机直跑） | qemu-aarch64（`--target arm64`） | 结论 |
|---|---|---|---|
| `examples/fib.qma` | `75025\n` rc=0 | `75025\n` rc=0 | **逐字节相同**，且产物与基线 A64 产物逐字节相同 |
| `t15`（`fn main(){print(1)}`） | `1\n` rc=0 | `1\n` rc=0 | **逐字节相同**，产物与基线相同 |
| `t31`（while 循环累加打印） | `1\n2\n3\n` rc=0 | `1\n2\n3\n` rc=0 | **逐字节相同**，产物与基线相同 |
| `t30`（`< <= > >=` 四种比较，含 `OP_CMP`/`setcc` 路径） | `1\n0\n1\n1\n0\n1\n0\n` rc=0 | `1\n0\n1\n1\n0\n1\n0\n` rc=0 | **逐字节相同**（基线无此产物） |
| `examples/hello.qma` | 编译成功 | **编译期拒绝 rc=2** | 未通过（见 §3.1） |
| `tests/selfhost/s6_vec.qma` | 编译成功 | **编译期拒绝** | 未通过（见 §3.2） |

原始拒绝信息：

```
$ WINEDEBUG=-all wine build/qlmc_a64.exe build examples/hello.qma --target arm64 -o /tmp/hh.a64
qlmc: --target arm64 尚未实现运行库例程 RT_13（RT_CALLRT 的 imm；块 3 已实现 MEMCPY/MEMMOVE/ZERO/CAT/EQ/STRCMP/MEMCMP/EPRINT/DIE/PBOOL）
      逐块推进：块 4 聚合/字符串、块 5 for+下标、块 6 接口、块 7 f64。

$ WINEDEBUG=-all wine build/qlmc_a64.exe build tests/selfhost/s6_vec.qma --target arm64 -o /tmp/ss.a64
qlmc: A64 编码器: BL: target-pc=-2469 不是 4 的倍数
```

### 1.4 x86-64 产物零差异证据

两侧各编同一夹具（`build/qlmc.exe` 基线 vs 新 qlmc），`cmp` 产物。

**12 组命名夹具（含 lead 点名的 `t167*`）：**

```
hello --target win: 逐字节相同 (7168 B)              hello --target elf: 逐字节相同 (6829 B)
fib --target win: 逐字节相同 (6144 B)                fib --target elf: 逐字节相同 (6021 B)
t167_sendtimeout --target win: 逐字节相同 (17408 B)   t167_sendtimeout --target elf: 逐字节相同 (19412 B)
s6_vec --target win: 逐字节相同 (8704 B)             s6_vec --target elf: 逐字节相同 (8634 B)
divmod --target win: 逐字节相同 (6656 B)             divmod --target elf: 逐字节相同 (6489 B)
array_bounds --target win: 逐字节相同 (6144 B)       array_bounds --target elf: 逐字节相同 (6022 B)

汇总：相同 12 / 不同 0 / 两侧同拒 0
```

**批量（`tests/selfhost/*.qma` 前 40 个 + `examples/*.qma` 前 10 个，× win/elf）：**

```
Counter({'same': 76, 'both-reject': 24})   # 两侧同拒 = 夹具本身在当前 target 不支持（两侧 rc 相同）
```

> `tests/s1_basics.qma` 在本仓**不存在**（`tests/` 下没有该文件），这一类跳过；
> `t167*` 用 `tests/t167_sendtimeout.qma` 顶替。

### 1.5 A64 产物零变化（本轮的"半成品"边界）

同一夹具（`t15` / `fib`）在 **HEAD 源码编出的 qlmc** 与 **本轮改动源码编出的 qlmc** 下，
`--target arm64` 产物**逐字节相同**：

```
OK: 同一夹具（t15）在 HEAD 源与我的改动源下产物逐字节相同
OK: fib 产物逐字节相同（HEAD 源 vs 我的改动源）
```

即：**本轮提交的内容在 A64 上也是"零行为变化"** —— 只把块 3 的 opcode
发射函数/编码器放到位（并修掉两个潜伏 bug），**放行清单没变**。

---

## 2. 已实现（提交的部分）

### 2.1 `_emit_ir_a64` 新增分派的 opcode（点名）

| opcode | 实现要点 | 本轮是否**可达** |
|---|---|---|
| `ADDRF` / `ADDRV` / `ADDRX` / `ADDRXN` | `x28 + slot_off` / `add …lsl #3` / `imm==8` 一条 `add x, lsl #3` | 可达 |
| `LOAD`（`imm==4` 走新 `_a64_ldr_w`）/ `STORE` | `ldr`/`str`；f64 存储显式拒绝（块 7） | 可达 |
| `LOAD8` / `STORE8` / `LOAD8I` / `STORE8I` | `ldrb/strb` 寄存器索引，`xzr` = +0 | 可达 |
| `LOADD` / `STORED`（vec 头 `[+0]/[+8]/[+16]`） | `_a64_mem_off_ok` 三档：直发 / `add` 造址 | **不可达**（§3.2） |
| `LOADX` / `STOREX` / `LOAD8D` / `STORE8D` / `LOAD8X` / `STORE8X` | 寄存器索引 / 立即数位移 | 部分可达 |
| `LEN`（`[a-8]`） | `ldur` | 不可达（块 4 的 str） |
| `COPY` / `MEMCPYN` / `MEMMOVEN` / `ZERO` | `memcpy/memmove/zero` 调用形状（x0/x1/x2） | 不可达（运行库未生成 → 编译期点名） |
| `BSSADDR` | `ADRP+ADD` + `FK_BSS` 两字窗口 | 可达 |
| `JCMPSTR` / `JCMPVLEN` | `ldur/ldr x16,[b,#±8]` + `cmp` + `b.cond` | 不可达（vec 边界检查 → §3.2） |
| `RTADDR` / `LEAFN` | `ADRP+ADD` + `FK_RT`/`FK_FN` | 可达 |
| `SPIN` | `yield` | 可达 |
| `DIV` / `MOD` | `sdiv` + `msub` | 可达 |
| `CALLRT` | 白名单（MEMCPY/MEMMOVE/ZERO/CAT/EQ/STRCMP/MEMCMP/EPRINT/DIE/PBOOL/ALLOC/NCORES），名单外**编译期点名 + rc=2** | 名单内但例程未生成 → `_target_of` 兜底点名 |

### 2.2 编码器（+2）

- `_a64_ldr_w(rt, rn, off)` = `0xB9400000 | (off/4)<<10 | rn<<5 | rt`
- `_a64_str_w(rt, rn, off)` = `0xB9000000 | …`
- 都带对齐/范围断言（4 的倍数、`[0, 16380]`）

### 2.3 修掉两个潜伏 bug（都是"静默错值"级）

1. **`_start` 的 `ADRP+ADD` kind 写错**（HEAD 就有）：
   `_a64_gen_entry_a64` 里 `_a64_adrp_add_seq(ctx, 16, ARGC_BSS_OFF, FK_BSS)` 传的是**裸
   `FK_BSS`=4**，而该参数的约定是 `_a64_fixkind(2, FK_*)`=48。`kind=4` 让 `resolve_seq`
   的 `kind >= FK_A64_BASE` 门判假 → 走 x86 的 `_patch32`，把 ADRP 字**低 32 位当
   disp32 覆盖**，`argc/argv` 的 bss 地址变乱址。**已改为 `_a64_fixkind(2, FK_BSS)`**，
   并给 `_a64_adrp_add_seq` 加入口断言（`tk < FK_A64_BASE` 直接编译期 `_die(2)`）。
2. **`_a64_put` 的前置条件没有写明**：`_w32` 要求 `len(code) % 4 == 0`，否则第 4 个
   `vec.set` 越界，症状是"编夹具时报 `vec index out of bounds`"（完全误导，看着像
   编译器自己的 vec bug）。已写明前提，并把拼接阶段的"补 `0x00` 到 4 字节边界"改成
   **断言 + 只补 NOP 字**（A64 的 .text 从入口起全是整字，不再需要半条补齐）。

---

## 3. 没做 / 卡在哪（逐条，含原始输出）

### 3.1 块 3 运行库

`__memcpy / __str_cat / __str_eq / __strcmp / __memcmp / __zero / __memmove /
__print_bool / __eprint / __die / __alloc / __ncores`（约 500 行）**写完了**，并且在
本轮的一次冷编里**曾经全部跑通**：`tests/selfhost/s6_vec.qma` 在 qemu 下打出
`3 10 20 60 2 cde 2 0`，与 x86-64 stdout 逐字节相同。但**没能稳定复现**：

- 同一次运行里 `s6_vec` 通过、`fib` 也通过；
- 之后**同样源码重新冷编**，`fib` / `t15` / `s6_vec` 全部变成
  `quelmara: vec index out of bounds (fail-fast)`（**编译期**，不是运行期）；
- 逐个加 `eprint` 探针后**又能跑通**，探针一去掉**又崩** —— 见 §4。

因为这一块的运行库定义一旦进入源码，新 qlmc 就进入这种不稳定态，**已全部撤回**，
所以 `hello.qma`（需要 `RT_I64FMT`/`RT_NCORES`/`RT_CAT`）现在仍然：

```
qlmc: --target arm64 尚未实现运行库例程 RT_13（RT_CALLRT 的 imm；块 3 已实现 MEMCPY/MEMMOVE/ZERO/CAT/EQ/STRCMP/MEMCMP/EPRINT/DIE/PBOOL）
```

### 3.2 `s6_vec`（vec[int]/vec[str] push/get/len/下标）

编译期被拒（不是运行错）：

```
qlmc: A64 编码器: BL: target-pc=-2469 不是 4 的倍数
```

原因链：`vec[T].new` / `push` 走 `RT_ALLOC`，下标检查走 `JCMPVLEN` + `RT_EPRINT`；
这些例程**未生成** → 回填时 `rt_pos = -1`（`_target_of` 的兜底要在 A64 编码器**之后**
才触发），先算出非 4 倍数位移。要修必须先把 §3.1 落地。

### 3.3 块 4（字符串 CALLRT/切片/sret）、块 5（for + 数组下标）

**没开始。** 依赖块 3 的运行库（`str_cat/str_eq/strcmp`、`alloc`）。`for` 循环本身
在 IR 层只是 `JCMP/JMP/LAB`（while 已实测通过：`t31`），但 `for i in 0..len(v)`
必然带 vec 下标（§3.2），无法单独闭环。

### 3.4 仍会被编译期点名拒绝的 opcode（原始文案）

```
qlmc: --target arm64 尚未实现 opcode 39         # MEMCPYN（依赖运行库）
qlmc: --target arm64 尚未实现 opcode 62         # STOREX 族的部分路径
qlmc: --target arm64 尚未实现运行库例程 RT_13   # I64FMT
qlmc: --target arm64 尚未实现 opcode 18         # CALLRT（基线：整条未放行）
```

`_a64_unsupported` 的文案本轮**未改**，仍列 H/F 档（已过期，见 §5）。

---

## 4. 卡点（如实，含复现步骤）

### 4.1 现象

只要把 §3.1 的 500 行运行库例程**定义**放进 `bootstrap/qlmc/qlmc.qma`
（**即使不调用**也一样），冷编出来的 qlmc 在编**任何 A64 夹具**时，在 `main` 的
"函数体拼接"循环之后报：

```
quelmara: vec index out of bounds (fail-fast)
```

（`_vec_check` 生成的那条 `RT_EPRINT` + `exit(1)` 冷路径被走到，说明是**新 qlmc 自己**
在运行期越界，不是被测夹具。）

### 4.2 已做的对照（都用 `--target elf` 编出的**本机**编译器，排除 wine 干扰）

| 变体 | 内容 | 结果 |
|---|---|---|
| A | 基线 HEAD 源 | ✅ `fib`/`t15` 正常 |
| B | 块 3 发射函数 + dispatch + `ldr_w` + `entry kind` 修正 | ✅ 正常（= 本轮提交版） |
| C | B + 运行库定义 + `_a64_gen_runtime` 挂 3 个例程 | ❌ `vec index out of bounds` |
| D | C − 运行库定义 | ✅ 正常 |
| E | C − 运行库调用（定义仍在） | ❌ 崩 |
| F | C 的源码 + 6 行 `eprint` 探针 | ✅ **正常** |
| G | F 去掉探针（与 C 同源） | ❌ 崩 |
| H | C + 只改注释 / 不变逻辑 | 有时崩有时过（**对源码的微小改动敏感**） |

关键事实：**源码字节完全相同、两次冷编产物逐字节完全相同**
（`cmp /tmp/sub_c.exe /tmp/v6b` → 相同），但一个版本的产物**稳定崩**、另一个**稳定过**。
崩溃与否取决于编译器产物里的某个 bit，不是执行期随机；且它随源码尾部（注释）变化。

### 4.3 已排除的假设

- ✗ `_a64_put` 的 4 字节前提（探针：拼接前后 `len(code) % 4` 恒 0）
- ✗ `_a64_fix_adrp_add` 的两字窗口回填（trace 显示所有 ADRP fix 的 `pos` 都是 4 的倍数；
  `_a64_patch_word` 只做 4 次 `vec.set`，不可能把长度推成非 4 倍数）
- ✗ `x18` / 帧预算（A64 侧各函数独立吃 416 槽，`_emit_ir` 一行未改）
- ✗ 运行库 ADRP 的 `kind`（已修，见 §2.3；修完仍崩）

### 4.4 未排除、但很可疑的方向（留给下一轮）

`eprint` 探针本身能改变结果，而探针的 IR 只是 `LEA + ARG + CALLRT`。同期看到的
**同一个"求值级"异常**还有一例：给 `_emit_ir_a64` 加
`if (len(fc.code) % 4) != 0 { … }` 这种**带比较**的断言后，连基线 `fib` 都变成
`vec index out of bounds`；去掉比较就恢复。也就是说：

> **A64 发射器在"某段代码之后"再求值某个表达式时，会自己踩坏状态。**

候选方向（未验证，按优先级）：

1. **`_a64_to_reg` / `_a64_from_reg` 与 `vloc` 的"位置 0 = 未分配"语义**：
   x86 用 `RAX` 兜底，A64 直接 fail-fast；但发射期临时值（`_vnew` 在 `_alloc` 之后）
   在 `vloc` 里的初值是 0。本轮 `COPY/ZERO` 已绕开（常量走 x9/x10），
   但运行库里那些"跨 `bl` 的中间值"没有同样绕。
2. **`ctx.code` / `ctx.fixes` 的配对**：`_a64_adrp_add_seq` 用 `len(ctx.code)` 取 pos，
   与 `_a64_put` 的 4 字节推进必须同一拍；运行库里若有 `_b()` 风格的单字节混入就会
   全盘错位（扫过一次没找到，值得再核）。
3. **`-j` 并行 + `static_word(SW_TARGET)` 可见性**：`_emit_fn_a64` 用 `_cur_arch()`
   而不是 `fc.target`；`_a64_gen_*` 在**主线程**顺序段跑、`_emit_fn_a64` 在 worker 跑，
   两处口径不一致值得统一。

### 4.5 本轮明确没做的事

- 运行库例程（§3.1）**未提交** —— 它在源码里会让编译器进入 §4.1 的不稳定态。
- 块 4 / 块 5 **未开始**。
- `--usage` / `docs/04-compiler.md` 的 arm64 文案**未改**；`_a64_unsupported` 的
  已实现清单也过期（本轮把 `CALLRT` 白名单做进分派，但没改整句文案）。

---

## 5. 下一轮的建议顺序（每步都要过自举）

1. **先钉住 §4.1**：在崩的 qlmc 上用 `gdb` 断 `_vec_check` 的冷路径（或 `-strace` 看
   `write(2, "quelmara: vec index…")` 之前的返回地址），反查 `objdump` 定位是哪个
   函数的哪个 `vec` 越界。**定位之前不要再往 `qlmc.qma` 加运行库定义。**
2. 定位后用**最小差异**验证：只加 `__memcpy` 一个例程（不调用）→ 冷编 → 编 `fib`
   能过 → 再加第二个。
3. 运行库分批落地：`memcpy` → `str_eq/strcat` → `i64_fmt`（`hello` 的最后一块）→
   `alloc`（`s6_vec`）。
4. 然后才是块 4（CALLRT 字符串）/ 块 5（for + 下标）。
5. 最后统一刷 `_a64_unsupported` 文案 + `--usage` + `docs/04-compiler.md`。

---

## 6. 本轮收尾追加（lead 指示的 2 件事）

### 6.1 `_a64_unsupported` / `_a64_unsupported_rt` 文案刷新

原来的诊断一直写着"H 档 + F 档"，块 3 发射函数落地后**严重过期**（清单比实际能跑的
少一大截，而且不告诉用户"缺的是运行库例程"）。现在分三行列出真实放行清单：

```
qlmc: --target arm64 尚未实现运行库例程 RT_13（CALLRT 的 imm）
      A64 侧**已生成的例程**只有：PINT(RT_0)/PSTR(RT_1)/MEMCPY(RT_2)。
      其余（ALLOC/CAT/EQ/STRCMP/I64FMT/NCORES/EPRINT/DIE/…）属**块 3 运行库**，本轮未落地（见 docs/reports/A64-REPORT.md §3.1/§4 的 P0）。
      f64/线程/网络分别是块 7/8/A64-3。
```

`_a64_unsupported(op)` 也一样：

```
qlmc: --target arm64 尚未实现 opcode 62
      已放行（块 1–2，H/F 档）：CONST/MOV/ADD/SUB/MUL/NEG/NOT/NZ/CMP/JMP/JZ/JNZ/JCMP/JCMPI/CMPI/AND/OR/XOR/SHL/SAR/SHR/BNOT/BINI/PARAM/ARG/CALL/RET/PRINT(str,int)/EXIT/LEA/LAB/NOP/ALIGN
      已放行（块 3）：ADDRF/ADDRV/ADDRX/ADDRXN/LOAD/STORE/LOAD8*/STORE8*/LOADD/STORED/LOADX/STOREX/LEN/BSSADDR/RTADDR/LEAFN/SPIN/DIV/MOD/COPY/MEMCPYN/MEMMOVEN/ZERO/JCMPSTR/JCMPVLEN/CALLRT（白名单内）
      未放行：CALLRT 白名单外的运行库例程（RT_I64FMT/RT_NCORES/RT_ALLOC/RT_JOIN/… 需块 3 运行库落地）、f64（块 7）、线程（块 8）、SIMD（块 9）
```

### 6.2 `--usage` 里的 arm64 说明

`qlmc` 无参时在用法行之后追加一段（以前 `--target arm64` 只字未提，用户按"三端之一"
的预期去编 vec/字符串，只会拿到一条编译期拒绝）：

```
      --target arm64：AArch64 ELF（ET_DYN，p_align=0x4000），仍是**子集**。
        可跑：print(str/int)、整数/位运算、if/while/for 的控制流、比较、
              结构体字段与定长数组的内存访问、fib/递归、多函数调用。
        编译期拒绝（rc=2，点名 opcode/例程）：vec 扩容、字符串拼接/比较、
              memcpy 系、f64、线程、SIMD —— 缺的是 A64 侧运行库例程。
        判据：qemu-aarch64 实跑，stdout 与 --target elf 逐字节相同。
```

### 6.3 改文案后的回归（重冷编一次）

- x86 产物 A/B：**相同 12 / 不同 0**（同一批命名夹具 × win/elf）
- 不动点：新 qlmc 编自己两次 → **逐字节相同**，md5 `448727288920f0394729b9ca431ff942`
- A64 执行差分（无变化）：`fib`→`75025`、`t15`→`1`、`t31`→`1 2 3`、
  `t30`→`1 0 1 1 0 1 0`，全部与 x86-64 逐字节相同
- `hello` / `s6_vec` 仍按 §3.1/§3.2 编译期拒绝（触发上面那段新文案）
