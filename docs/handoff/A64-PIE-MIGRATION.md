# AArch64 后端：ET_EXEC → ET_DYN(PIE) 迁移判定

> 问题：旧后端 `tools/stage0/qlm_arm64.py`（805 行）产 `ET_EXEC`，Android 5.0+
> 强制 PIE。迁 `ET_DYN` 是**改参数**（小）还是**重写寻址层**（大）？
>
> 结论：**中等偏小（2–3 版）**。指令流里的地址 100% 可换 PC 相对（机械替换），
> 唯一需要新机制的是**数据段里的函数指针槽（vtable）**——而它每程序只有
> 1–7 个槽，用「启动期算一次 load_bias 再修槽」十几个指令就能解决。
> 不需要碰 lowering / 优化器 / 寄存器分配器。
>
> 证据：`tools/dev/gen_pie_bss_arm64.py` + `tools/dev/pie_demo.py`（qemu 实跑 6/6）。

---

## 1. 旧后端的绝对地址面（逐个清点）

编码器 `EncA64`（`qlm_arm64.py:62-263`）**没有 ADR / ADRP / LDR-literal**，
所有符号地址一律 `movz + 3×movk` 拼 64 位**绝对地址**（`mov_imm`，L75-81，
固定 4 字窗口）。全文件**无一处**写 `target - pc`。

| # | 产生点 | 行号 | 现在怎么产生 | ET_DYN 下 | 能否 PC 相对 |
|---|---|---|---|---|---|
| A1 | 全局变量地址（`'ga'`） | 发射 L307-310 / L392-398 / L511-518；回填 **L708-718** | `BASE + ENTRY_OFF + code_len + off` | 指向 `0x400xxx`，实际映像在随机 bias | ✅ `ADRP+ADD` |
| A2 | 函数地址（`'fnaddr'`） | 发射 L301-306 / L399-407；回填 **L719-728** | `BASE + ENTRY_OFF + label*4` | 同上（间接调用直接飞） | ✅ `ADRP+ADD` |
| A3 | **vtable 槽** | 占位 L697-701；回填 **L729-734** | 代码段尾部 8 字节**数据**写绝对地址 | 槽里是 `0x400xxx`，`BLR` 跳到未映射页 | ❌ **需运行期 image_base** |
| A4 | `e_entry` | **L748-750** | `BASE + ENTRY_OFF` | ✅ 正确：PIE 的 e_entry 本来就是链接口径，内核加 bias | 不改 |
| A5 | `p_vaddr` | **L751** | `BASE`，`p_align=0x1000` | ✅ 正确；`p_align` 是否升 0x4000 见 §5 | 不改 |
| — | `B/BL` (imm26) | L180-186，`resolve` L265-272 | 字索引差 → 相对位移 | ✅ 天然 PIC | 已相对 |
| — | `B.cond/CBZ/CBNZ` (imm19) | L208-218 | 同上 | ✅ | 已相对 |
| — | `frameaddr` | L519-528 | `x29 - disp` | ✅ 栈相对 | 已 PIC |
| — | `mov_imm` 立即数 | L75-81 | MOVZ/MOVK | ✅ 与基址无关（syscall 号等） | 无关 |
| — | 重定位表 / `.dynamic` | `write_elf_a64` L745-754 | **完全没有**（无节头、无 PT_DYNAMIC、无 PT_INTERP） | 内核不会替我们修，必须自己修 | — |

**A3 容易误判的地方**（实测确认）：接口值 `{data, vt}` 里存的 vtable *基址*
走的是 A2（`'fnaddr'`，`qlm_native.py:5818`）——A2 换成 ADRP+ADD 后，
运行期写进结构体的指针自动是正确地址。**真正烤死的是槽内容**。

**另一个反直觉点**：旧后端**根本没有 bss**。`globals` 直接追加进唯一 PT_LOAD
（L735-736），`p_filesz == p_memsz`。所以不存在"loader 另外映射零页"的问题，
只是那个地址值变。

### 实例计数（纯内存 transpile，未落盘）

| 程序 | 代码字节 | A1 `ga` | A2 `fnaddr` | A3 vtable 槽 | 可 PC 相对 : 需 bias |
|---|---|---|---|---|---|
| `examples/fib.qma` | 7.7 KB | 34 | 0 | 0 | 34 : 0 |
| `examples/hello.qma` | 12.0 KB | 67 | 0 | 0 | 67 : 0 |
| `tests/t52_iface.qma` | 11.9 KB | 42 | 0 | 6 | 42 : 6 |
| `tests/iface_lowheap_a64/iface_rc_a64.qma` | 23.2 KB | 116 | 5 | 1 | 121 : 1 |
| `tests/t54_iface_dyn.qma` | 48.0 KB | 269 | 10 | 7 | **279 : 7**（97.6% : 2.4%） |
| `tests/t118_iface_own.qma` | 65.3 KB | 405 | 21 | 1 | 426 : 1 |

结论比例：**指令流里的地址引用 100% 可 PC 相对**；只有 vtable 槽（数据）需要
运行期 base，占地址点 0–12%（有接口的程序），且总量只有个位数。

---

## 2. 实证：ET_DYN 到底怎么坏、怎么不坏

`tools/dev/gen_pie_bss_arm64.py` 产四个**单 PT_LOAD、无 PT_INTERP、无 .dynamic**
的最小 PIE 程序，差别只在寻址方式：

```
$ python3 tools/dev/pie_demo.py       # 需要 qemu-aarch64
ok   pie_dyn        rc=0    5 行输出符合预期
ok   abs_dyn        rc=139  （errno=14 + SIGSEGV）
ok   vtable_dyn     rc=139  （SIGSEGV）
ok   vtable-fix_dyn rc=0    6 行输出符合预期
ok   abs_exec       rc=0    ← 同一份绝对地址代码，ET_EXEC 下完全正常
ok   pie_exec       rc=0
PASS 6/6
```

### (a) 绝对地址：`write` 直接 EFAULT，符合任务里报的现象

```
$ qemu-aarch64 -strace build/pie_abs_dyn
write(1,0x400264,15) = -1 errno=14 (Bad address)
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x000000000040029c} ---
```

`0x400264` 是链接期算死的字符串地址；qemu/内核把 ET_DYN 映射到
`0x13c47000` / `0xcc1ed000` / `0xfc14b000` 之类**每次不同的 load_bias**（三次连跑）：

```
$ for i in 1 2 3; do qemu-aarch64 -strace build/pie_pie_dyn | head -1; done
write(1,0x13c47204,15)
write(1,0xcc1ed204,15)
write(1,0xfc14b204,15)
```

### (b) 换成 ADRP+ADD：同一个程序、同一份 `.data`/`.bss`，跑通

```
$ qemu-aarch64 build/pie_pie_dyn
hello, pie-a64
bss0=0          ← bss（p_memsz > p_filesz）由内核零初始化，读得到
 val=5          ← ADRP+ADD 取到 bss 地址，store/load 往返正确
 data=7         ← .data 初始化全局同样正确
ok
rc=0
```

**这就是「bss 在 ET_DYN 下怎么访问」的答案**：和访问 `.data` 完全一样，
`ADRP+ADD` 即可——因为在单 PT_LOAD 模型里它们同属一个连续映像，
地址差是编译期常量，与 load_bias 无关。

### (b2) 只翻 `e_type`：旧后端真实产物当场崩，模拟器却判绿

拿旧后端（**一个字节都不改**）产出的 `t1`，只把 ELF 头 offset 16 的 `e_type`
从 2 改成 3：

```
$ qemu-aarch64 /tmp/t1_orig           # ET_EXEC
1                                     rc=0
$ python3 -c "只改 e_type=3" && qemu-aarch64 /tmp/t1_dyn
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x401c60} ---   rc=139
$ python3 tests/a64_emu.py /tmp/t1_dyn     # 固定基址模拟器
1                                     rc=0   ← 假绿
```

这条把两件事同时钉死：**旧后端的产物不能只翻字段**；**固定基址模拟器对这类
bug 100% 假绿**（详见 §6）。

### (c) vtable 槽：唯一真正需要 image_base 的地方

`.data` 里放一个 8 字节函数绝对地址槽、用 `BLR` 调用：

```
$ qemu-aarch64 -strace build/pie_vtable_dyn
...（前面输出正常）...
--- SIGSEGV {si_signo=SIGSEGV, si_code=1, si_addr=0x000000000040025c} ---
```
`0x40025c` 正是链接期的函数地址——槽里烤死的值没有跟着 bias 走。

启动期加几条指令（`ADR` 取自身运行期地址 → 减去自身链接地址 = load_bias
→ 逐个槽值加上；实测每槽 3 条、每张表 2 条）：

```
$ qemu-aarch64 build/pie_vtable-fix_dyn
hello, pie-a64 / bss0=0 / val=5 / data=7 / blr=1 / ok      rc=0
```

### (d) 真实后端 PoC：改 88 行，`t54_iface_dyn` 就能跑

把上面 ①②③④⑤ 真做了一遍（`docs/handoff/a64-pie-poc.diff`，**+61 / −27 行，
单文件，未提交到 `tools/stage0/`**），用**旧后端自己的 lowering / 优化 / 分配器**
产出 ET_DYN，qemu 实跑：

| 程序 | 规模 | ET_DYN 结果 | 与同二进制改回 ET_EXEC 对比 |
|---|---|---|---|
| `examples/fib.qma` | 7.9 KB | `75025` rc=0 | 输出一致 |
| `examples/hello.qma` | 12 KB | 全量输出 rc=0 | **sha256 一致** |
| `examples/collatz.qma` | 9.9 KB | `77031 / 350 / 111` rc=0 | **sha256 一致** |
| `tests/t52_iface.qma` | 11.9 KB | `iface ok` rc=0 | — |
| `tests/t104_generic_enum_impl.qma` | — | `generic enum impl ok` rc=0 | — |
| **`tests/t54_iface_dyn.qma`** | 48 KB，7 个 vtable 槽 | **`iface dyn ok` rc=0** | — |

同一份产物在随机 load_bias 下（`0x44000008` / `0x60000008` / `0xc0000008`，每跑一次不同）
输出不变，改回 `e_type=2` 输出仍一致 → **PC 相对 + 启动期修正 = bias 无关**。

**更大范围的差分**（`tools/dev/pie_sweep.py`，同一 diff 自动打补丁后逐程序比对）：
**27 个程序 SAME / 0 DIFF**，含递归、字符串、数组边界、atomic(LL/SC)、接口静态与
动态分发、泛型 enum 装箱、`args()` 启动路径、1 MB 低堆回收压测（`iface_rc_a64`）。
`tools/dev/pie_sweep.py` 默认跑 12 个代表程序，`--all` 跑 27 个。

> 不加 A3 的中间态实测：`t54_iface_dyn`（真动态分发）rc=139 SIGSEGV，
> 而 `t52_iface`（编译器把它做成了**静态分发**）rc=0 —— 这也解释了为什么
> 只用 t52 做冒烟会误判"迁移完成"。

**两个踩过的坑（写进代码注释了）**：
1. 算 load_bias 的基准必须是**链接地址**（`BASE + offset`），不是"镜像内偏移"。
   槽里存的是链接地址，拿偏移去减会多算出 `0x400000`，表现为跳到 `image_base+0x400000+...`。
2. `ADRP+ADD` 的回填可以**只用偏移**：`target-page − pc-page` 在两边同时加同一个
   常数时不变。所以 A1/A2 的回填循环删掉 `BASE` 是对的；只有 A3 的 bias 计算需要 `BASE`。
3. 初始化例程用 `X19–X21`，**不要用 X18**：Android 上 X18 是 ShadowCallStack 保留寄存器。

### (e) 反证：同一个旧产物「只改 e_type」要修 13 个点

`docs/handoff/A64-PIE-BINARY-PATCH-EXPERIMENT.md`（脚本 `tools/dev/pie_probe.py`）
用**二进制逐点改写**回答「只翻 e_type、代码不动会坏多少」：

- 镜像里**静态 48 个**绝对地址窗口（全部 `movz+3×movk`）；另有 370 个普通常量
  窗口长得一样，**不能无脑改**（没有节头/符号/重定位，定位本身就是难点）。
- **执行路径上必须修 13 个**才会与 ET_EXEC 逐字节一致；其中用户代码只产生 2 个，
  另外 11 个来自内联的运行库（`__alloc` / `__str_concat` / `__print_cstr`）。
- **修到 12 个时 rc=0、stdout 只少一个换行**，strace 里
  `write(1,0x402c45,1) = -1 errno=14 (Bad address)` —— 部分迁移会**静默错输出**，不崩。
- `setarch -R` 把 bias 固定成非零 `0x7ffff7b73000`，仍在同址 SIGSEGV →
  失败来自 **load bias 本身**，关 ASLR 不会"偶然能跑"。
- 全量修 48 个后，5 个不同 bias 下输出与 ET_EXEC 逐字节一致。

这条给落地加了一条硬要求：**验收不能只看 rc，必须 stdout 逐字节比对**
（`tools/dev/pie_sweep.py` 就是这么判的）。

---

## 3. 工作量判定：**中等偏小（2–3 版）**

改动全部落在 `qlm_arm64.py` 一个文件，**不碰** lowering / 优化器 / 分配器 / 共享 IR：

| 改动 | 位置 | 量级 |
|---|---|---|
| ① 加 `EncA64.adrp`/`adrp_add_words` | L62-263 | ~15 行（`add_imm` 已有，L87） |
| ② A1/A2 发射点改「2 字 ADRP+ADD 占位」 | L303-310 / L392-398 / L511-518 | ~15 行（把 `mov_imm(0)` 换掉 + fixup 加 kind） |
| ③ A1/A2 回填口径改 `target_off - pc_off` | L708-728 | ~10 行（删 `BASE + ENTRY_OFF`） |
| ④ A3 vtable 启动期修正 | `_start`（L674-680 附近）+ L694-701 | ~25 行（每张表 5 条指令，槽数已知） |
| ⑤ `e_type = 3`（+ `p_align` 视 Android 需求） | L748-751 | 1–2 行 |

**实测 88 行改动（+61/−27），单文件。** 判定为「中等偏小」而不是「小」的唯一原因是 A3：
它需要一个新的启动期机制（不是改口径）。但它也**不是重写寻址层**——
不需要两遍布局、不需要重定位表、不需要常驻 base 寄存器。

### 为什么不建议「常驻 image_base 寄存器」

`X28` 当前在 `POOL_A64`（L39）和 `CALLEE_A64`（L40）里。要拿它常驻 bias
必须从池里摘出来 → 少一个可用寄存器 → 波及分配器与全部已有产物（x86 也共享
分配器接口）。收益却只是省掉十几条启动期指令。**不值得**。

### 为什么不用 `R_AARCH64_RELATIVE` + `.dynamic`

无 `PT_INTERP` 时内核**不处理**重定位；静态 PIE 的重定位是**启动代码自己**应用的
（glibc/bionic 的 `_dl_relocate_static_pie`）。要做得先有动态段、再有自应用循环，
比十几个指令的启动期修正贵一个数量级，且对当前「无节头、无动态段」的产物是倒退。

### 顺带收益

`ADRP+ADD` 是 2 字，现有 `movz+3×movk` 是 4 字。按实测计数，产物能小：
fib −272B、t54 −2,232B、t118 −3,408B。

### 分阶段落地（如果按版本切）

- **P1（1 版）**：②③ + `e_type=3`，A1/A2 全 PC 相对；**同版必须补 `a64_emu`**
  （ADR/ADRP/LDR-literal + loader 读 `e_entry`/零填 BSS/随机 bias，+42 行），
  否则 CI 里所有 a64 产物第一条就是 ADRP、全红（见 §6）。
  A3 暂缺 → `t54_iface_dyn` 这类**真动态分发**会 SIGSEGV；
  红线用 `tools/dev/pie_sweep.py`（12 程序，ET_EXEC vs ET_DYN 差分）而不是
  `a64_iface_test.py`（它固定基址，A3 在它下面**假绿**）。
- **P2（1 版）**：④ 启动期 vtable 修正；`t54/t118/iface_rc` 恢复。
- **P3（可选）**：`p_align=0x4000`（16KB 页）、`docs/04-compiler.md` §6.3 三处同步、
  `QEMU` 进 CI（真 loader 冒烟）。

---

## 4. 复现方法

```bash
python3 tools/dev/gen_pie_bss_arm64.py -o build/x --mode pie        # ADRP+ADD
python3 tools/dev/gen_pie_bss_arm64.py -o build/x --mode abs        # 绝对地址
python3 tools/dev/gen_pie_bss_arm64.py -o build/x --mode vtable     # 数据段指针槽
python3 tools/dev/gen_pie_bss_arm64.py -o build/x --mode vtable-fix # + 启动期修正
python3 tools/dev/pie_demo.py -v                                    # 六种组合断言

# 真实后端：把 docs/handoff/a64-pie-poc.diff 打进临时副本，逐程序差分
python3 tools/dev/pie_sweep.py            # 12 个代表程序（ET_EXEC vs ET_DYN）
python3 tools/dev/pie_sweep.py --all -v   # 27 个
```

---

## 5. Android 侧硬约束

> ⚠ **本会话环境无外网**（DNS 能解析，HTTPS 全部失败，`web_search` 无凭据），
> 因此本节是**文档知识 + 本机 qemu 实测**，**没有现场抓取的一手 URL**。
> 标了「待核实」的条目请在能联网时按给出的文件/路径复核，不要当已证结论引用。

### 5.1 `adb shell /data/local/tmp/x` 能不能跑

| 前提 | 结论 | 置信度 |
|---|---|---|
| PIE 强制 | Android 5.0（API 21）起官方要求可执行文件为 PIE；`ET_EXEC` 不再被支持 | 高（官方长期口径） |
| 静态 `ET_EXEC` 是否**一定**被拒 | **不一定**：拒绝发生在 linker（动态可执行）与厂商内核策略层；纯静态 `ET_EXEC` 在部分设备的内核上仍可能被 `execve` 接受，但**不受支持、跨设备不可依赖** | 中 —— 待核实 `bionic/linker/linker.cpp`、各厂商内核 |
| `/data/local/tmp` 可执行 | 是。它在 `/data`（ext4，无 `noexec`），`adb push` + `chmod 755` 后 `adb shell` 可直接执行；这是官方调试路径 | 高 |
| 权限 | 以 `shell` uid 运行，不需要 root；SELinux 域 `shell`/`shell_data_file` 允许执行 | 高 |
| Android 10+ 的 W^X | 限制的是**应用数据目录**里的 `execve`（`untrusted_app`），`/data/local/tmp` 不受影响 | 中高 |
| arm64 | 64 位设备直接跑 aarch64 ELF；我们**没有 `PT_INTERP`**，根本不经过 `/system/bin/linker64`，反而少一层 | 高 |

对我们最有利的一点：**无 `PT_INTERP` 的静态 PIE 根本不进 linker**，所以
"Android linker 拒绝非 PIE" 这条对我们只在新旧格式上有意义——真正要满足的是
**内核 binfmt_elf 的 ET_DYN 装载**，而它我们已经用 qemu 验证过（qemu-user 复刻的
就是这套逻辑）。

### 5.2 `ET_DYN` + 无 `.dynamic` 有没有兼容问题

- 内核 `fs/binfmt_elf.c` 对 `ET_DYN` 且无 `PT_INTERP` 的处理是标准路径：
  选一个 `ELF_ET_DYN_BASE` 附近的**页对齐随机基址**，`load_bias = map_addr − (p_vaddr & ~(align−1))`，
  然后按 `p_filesz` 拷、把 `p_memsz` 多出来的部分**清零**（BSS）。→ 与我们的实测一致
  （`bss0=0` 读得到、`p_memsz > p_filesz` 正常）。
- **不需要 `.dynamic`**：没有 `PT_INTERP` 就没有任何东西去读它。反过来说，
  **也没有任何东西会替我们应用重定位** —— 这正是 A3 必须自己修的原因。
- load_bias 粒度：页对齐（4 KB；16 KB 设备是 16 KB）。实测每次不同
  （`0x13c47000` / `0xcc1ed000` / `0xfc14b000` 量级），说明随机化范围很大，
  **不能假设低地址**。

### 5.3 16 KB 页（Android 15+）

- Google Play 从 2025-11 起要求新应用/更新支持 16 KB 页（官方 "16 KB page sizes" 文档）。
- 对我们的手写 ELF：**单 `PT_LOAD`、`p_offset=0`、`p_vaddr=0x400000`（16 KB 对齐）**
  在 16 KB 内核上仍能装载；但规范做法是把 `p_align` 写成 **`0x4000`**。
- 代价为零（一个常量），建议**直接改成 `0x4000`**，别等踩坑。
  待核实：`developer.android.com/guide/practices/page-sizes` 与 NDK 的
  `-Wl,-z,max-page-size=16384` 口径。

### 5.4 验证路径

`qemu-aarch64`（本机已有，10.2.1）→ 真机 `adb`（最快确认 `/data/local/tmp` 与
SELinux 口径）→ Android 模拟器（Cuttlefish，可跑 16 KB 页镜像）。
**没有真机时 16 KB 页无法验证**：本机 `qemu-aarch64 10.2.1` 没有页大小开关
（`-p` 报 unknown option，实测），qemu-user 固定按 4 KB 页模拟。
16 KB 页只能靠真机或 Cuttlefish 镜像验证 —— 这也是为什么建议**直接把
`p_align` 写成 `0x4000`**：写对了就不需要验证。

## 6. `tests/a64_emu.py` 还能不能用

模拟器 `tests/a64_emu.py` 把 blob **按固定地址装载**（`img_base = ENTRY = 0x400078`，
L18-19/L54-60；文件偏移 `0x78` 映射到 `0x400078`，`BASE=0x400000` 只是个没被引用的死常量），
且**不解析 ELF 头**（`self.img = bytearray(blob)`，直接用 `ENTRY=0x400078` 当 PC）。
两个后果：

1. **它抓不到 PIE 类 bug**：不管 `e_type` 是 2 还是 3，它都按固定基址跑，
   绝对地址永远"是对的"。ET_DYN 迁移在它下面会**假通过**。
2. **它跑不了 ADRP**：指令分发表（L18-19 注释列的支持集）里没有 ADR / ADRP /
   LDR-literal。A1/A2 改成 ADRP+ADD 后，模拟器会直接判非法指令。

实测（本机）：

```
$ python3 tests/a64_emu.py build/pie_pie_dyn
RuntimeError: 未实现指令 0x90000013 @ pc=0x400078      ← ADRP 直接判非法
$ python3 tests/a64_emu.py build/pie_abs_dyn
RuntimeError: 非法地址 0x40029c (pc=0x4000c0)          ← 固定基址下"绝对地址"看似合法
$ python3 tests/a64_emu.py build/pie_abs_exec          ← 连 ET_EXEC 也挂
RuntimeError: 非法地址 0x40029c (pc=0x4000c0)          ← 因为 bss 区（p_memsz>p_filesz）没映射
```

第二条同时暴露：模拟器只把 blob 装到 `ENTRY`，**没有按 p_memsz 零填充**。
旧后端恰好没有 bss（`p_filesz==p_memsz`）所以从没撞上；新后端一旦有 bss 就会。

**更糟的是它的"装载"根本不看 ELF 头**：`a64_emu.py:441-443` 只校验 magic 和
`e_machine`（offset 18），然后 `blob = elf[0x78:]` 硬装到 `ENTRY=0x400078`。
所以：

- 把 `e_type` 从 2 改 3，模拟器**毫无反应**（照跑）→ ET_DYN 迁移在它下面**假绿**；
- 固定基址还正好**放过 A3（vtable 绝对槽）这个唯一的迁移难点**：把 PoC 的
  随机 bias 关掉（等效于模拟器），`--mode abs` 与 `--mode vtable` 两个在 qemu 下
  必坏的程序在模拟器里 rc=0 全对。

### 结论：模拟器要"能当回归"，得两件事一起做

| 补什么 | 量（实测） | 不补的后果 |
|---|---|---|
| `ADR` / `ADRP` / `LDR-literal` 解码 | 19 行（5 / 6 / 5，含注释） | P1 把 A1/A2 换成 ADRP+ADD 后，**所有 a64 产物第一条就是 ADRP**，`run_native_tests`、`a64_iface_test`、`qlm_cli test --targets all` 立刻全红 |
| loader：读 `e_entry`/`PT_LOAD`、按 `p_memsz` 零填 BSS、**随机 load_bias** | 22 行 | 前两项：`p_memsz>p_filesz` 的产物报 `非法地址`；第三项：PIE 类 bug 永远测不出 |
| 合计 | **+42 / −1 行** | |

补充（已实测）：补完之后 7/7 现有 a64 接口产物 + `hello` + ADRP 程序 + LDR-literal
全过，且 `abs`/`vtable` 两个坏样本与 qemu 一致地失败——这时模拟器才算"能当红线"。
另一个坑：`a64_emu.py:348-350` 的 `ADD/SUB (imm)` **忽略 LSL#12**，迁移中若用
`add_imm(..., lsl12=True)` 会算错。

### 所以：模拟器补丁必须是 **P1 前置**，不是 P3

CI 目前**没有 qemu**（`ci.yml` 只 `apt install wine`，arm64 段全走 `a64_emu`）。
P1 一改 ADRP，CI 就断。两个选项，建议都做：

1. 同一版补 `a64_emu`（+42 行，如上），保住"无 qemu 也能跑";
2. CI 加装 `qemu-user-static`，对 3 个产物做真 PIE 冒烟（bias 无关性只有真 loader 能证）。

**边界要说准**：给模拟器补「随机 load_bias」之后，它在 `--mode abs` / `--mode vtable`
两类上**与 qemu 同址失败**（实测：`0x401c60` / `0x40029c` / `0x40025c` 逐字节一致），
所以它能当 PIE 类 bug 的红线。但 **qemu 仍是唯一验证真实 ELF/loader/页权限的**手段
（模拟器连 `e_type` 都不读，页权限、`PT_INTERP`、16 KB 页一律无从谈起）。两者定位不同，
不能互相替代。
