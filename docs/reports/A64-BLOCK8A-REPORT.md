# A64 块 8-a 交付报告 —— 原子加 / 原子 CAS（RT_AADD / RT_ACAS）

- 分支 `a64at`，工作树 `/root/Quelmara/wt-a64at`；基线 master `288b672`
- 日期：2026-12-14（UTC）；编译器：`/tmp/sub_c.exe`（原生 ELF，冷编 3.3–3.5 s）
- 本报告全部数字来自**真实命令**；没有跑的判据不写"应该能跑"

## 0. 一句话结论

`atomic_add` / `atomic_cas` 在 `--target arm64` 上从"**编译期点名拒绝**"
变成"**可编、可跑、与 x86-64 逐字节同输出**"：返回值 / 内存结果 / 负增量 /
64 位回绕、CAS 成功与失败两条路径、1000 次 add 累加、1000 次 CAS 累加，
全部在 qemu-aarch64 上与 `--target elf` 的 **stdout + stderr + rc 三通道
逐字节相同**；x86-64 零变化（A/B **28/28 same**、冷编不动点、注释扰动同
md5）；A64 既有套件全部重跑全绿（arch 11 / fn_prologue 5 / container 7 /
hello 12 / iface 7 / fib 28 / frame_slot 12 / mem 41 / str2int 48）。

**边界（先写在前面，§6 展开）**：A64 仍没有线程（`spawn` 未接线），所以
`atomic_add`/`atomic_cas` 在 Quelmara 程序里目前**只能单线程使用**；
LL/SC 的"`stlxr` 失败 → 回循环头重试"分支在 qemu-user 单线程下不会被
执行到 —— 它由反汇编证明（`cbnz` 回边指向循环头），但**没有竞争下的动态
证据**。这不算假绿：本报告明确区分"实测通过"与"结构性正确、未动态覆盖"。

## 1. 任务对照表

| 项 | 状态 | 证据 |
|---|---|---|
| `_a64_gen_aadd_a64` / `_a64_gen_acas_a64`（`ldaxr`/`stlxr` 重试循环） | ✅ | `qlmc.qma:35378` / `:35406`；反汇编 §4 |
| 语义与 x86 一致：add 返回**旧值**、CAS 返回**旧值**（cmpxchg 口径，非 1/0 成功位） | ✅ | §3 对拍表；`docs/02-language.md` §7.3 同文 |
| 接 `_emit_ir_a64_callrt` 白名单 | ✅ | `qlmc.qma:22443`；arm64 编译 rc=0（基线 rc=2） |
| 接 `_a64_rt_supported` + `_a64_check_rt_refs` | ✅ | `qlmc.qma:35599`；负控 `mem_xchg`/`spawn` 仍 rc=2 |
| 按需发射 + 用户函数之后（块 3/4/5 模式） | ✅ | `qlmc.qma:35685`/`:35703`/`:35775`；plain 程序 LDAXR=0 |
| 失败路径继续编译期点名 | ✅ | `RT_26`/`RT_32` rc=2 + 点名文案；非法实参两目标同文 rc=2 |
| 夹具 `tests/a64_atomic.qma` | ✅ | 103 行；正向 18 行 + `fail` 阶段 |
| `tests/a64_atomic_test.py`（三通道对拍 + 负向） | ✅ | **29 PASS / 0 FAIL / 0 SKIP** |
| elf vs arm64 stdout/stderr/rc 逐字节相同 | ✅ | §5.1 |
| x86 A/B 28/28 same | ✅ | `SUMMARY tag=b8a {'same':28,...}` |
| 冷编不动点 | ✅ | `qlmc_new == self1 == self2`，md5 `54f52484020d716bd7326f3fcd48dd86` |
| 注释扰动门禁 | ✅ | 源尾加注释冷编，同 md5 |
| A64 既有套件不回退 | ✅ | mem 41、str2int 48、其余 7 套全绿 |
| 提交 + 报告 | ✅ | 代码 `e660e1a`；本报告随后提交 |
| 不改 VERSION / 不 push / 不碰他人工作树 | ✅ | `VERSION` 仍 `5.56.0`；未 push；只在 `wt-a64at` 写 |

## 2. 改了什么

### 2.1 `bootstrap/qlmc/qlmc.qma`（+109 / −2）

1. **新例程 `_a64_gen_aadd_a64(ctx)`**（`qlmc.qma:35378`）——
   `x0 = addr、x1 = delta`，返回 `x0 = 旧值`：

   | 步骤 | 指令 | 说明 |
   |---|---|---|
   | 独占读 | `ldaxr x2, [x0]` | 读旧值并**建立独占监视器** |
   | 算新值 | `add x3, x2, x1` | 64 位回绕，与 `xadd` 同 |
   | 独占写 | `stlxr w4, x3, [x0]` | `w4 = 0` 成功 / `1` 失败 |
   | 重试 | `cbnz w4, .try` | **回循环头重读重算**，不是拿旧 `x2` 再写 |
   | 返回 | `mov x0, x2; ret` | 旧值 |

2. **新例程 `_a64_gen_acas_a64(ctx)`**（`qlmc.qma:35406`）——
   `x0 = addr、x1 = new、x2 = expect`，返回 `x0 = 旧值`：

   | 步骤 | 指令 | 说明 |
   |---|---|---|
   | 独占读 | `ldaxr x3, [x0]` | 旧值 + 监视器 |
   | 比较 | `cmp x3, x2` + `b.ne .out` | 不等：**一个字节都不写** |
   | 独占写 | `stlxr w4, x1, [x0]` | 只写 new；`x1` 全程未被踩 |
   | 重试 | `cbnz w4, .try` | 失败回循环头重读重比 |
   | 收尾 | `.out: clrex; mov x0, x3; ret` | 释放监视器 + 无论成败返回旧值 |

   两条出口都走 `clrex`：CAS 比较不等时监视器还开着，不放弃就可能让
   后续普通访存落进一个"仍有效的独占窗口"。

3. **接线**（三处同改，缺一不可）：
   * CALLRT 白名单：`_emit_ir_a64_callrt` 放行 `RT_AADD` / `RT_ACAS`
     （`qlmc.qma:22458`）；
   * 反查闸：`_a64_rt_supported` 增加两项（`qlmc.qma:35620`），
     `_a64_check_rt_refs` 自动兜住 `RTADDR` 等绕过 CALLRT 的引用；
   * 按需发射：`_a64_emit_late_runtime` 用 `_a64_rt_used(arb, nfunc, ...)`
     扫**全部用户函数的 fix 表**（`qlmc.qma:35703`），只有真的引用到
     `RT_AADD`/`RT_ACAS` 才在**用户函数之后**追加发射（`qlmc.qma:35775`）。
     两个理由与块 3/4/5 相同：x86 的 `_gen_atomic_add`/`_gen_atomic_cas`
     在 A64 目标上也会无条件发射（死字节）并把 `rt_pos` 写成 x86 偏移，
     后发才能覆盖；纯 print / 不碰原子的程序 A64 产物保持逐字节不变。

4. **诊断文案跟随真实清单**：`_a64_unsupported_rt` 的"已生成"列表加入
   `AADD(27)/ACAS(28)`，从"其余"里删掉 `原子(27,28)`、补上
   `memxchg(26)`（`qlmc.qma:22764` 起）。现在拒绝 `mem_xchg` 的输出是：

   ```
   qlmc: --target arm64 尚未实现运行库例程 RT_26（CALLRT 的 imm）
         A64 侧**已生成**：…/I64FMT(13)/STR2INT(14)/AADD(27)/ACAS(28)/…
         其余（f64 系(15-23)/线程(9,10)/memchr(24)/memxchg(26)/网络…）…
   ```

### 2.2 夹具与脚本（新增）

* `tests/a64_atomic.qma`（103 行）：用 `args()` 第一项分阶段 ——
  * 无参：`atomic_add` 返回值 + 内存结果、负增量、**64 位回绕**
    （MAX+1→MIN、MIN−1→MAX）、CAS 成功 / 失败两条路径、负值 CAS、
    **1000 次 add 累加**、**1000 次 CAS 累加**（偶数轮先做一次期望值
    故意错的失败 CAS，再走成功 CAS；`mism` 统计所有返回/内存不符，正常 0）；
  * `fail`：CAS 失败返回当前值且不写内存，随后 assert 故意失败 →
    `rc=1` + 固定 stderr（fail-fast 通道）。
  地址来自 `mem_alloc(16)` 而不是 `static_word`：后者是登记槽
  （`tools/dev/check_static_words.py` 双向校验），夹具不该占号。
* `tests/a64_atomic_test.py`（465 行）：同一个 qlmc 编 `--target elf` 与
  `--target arm64`，qemu-aarch64 对拍 **stdout + stderr + rc**；除"两侧相等"
  外还断言**精确期望值**（防止两边一致地错）。额外判据：
  1. 正向棘轮（块 8-a 之前 arm64 必 rc=2，现在 rc=0）；
  2. 按需发射（plain 程序 A64 产物 LDAXR=0；原子夹具 ≥2；
     实测 3 = `__alloc` 自旋锁 1 + aadd 1 + acas 1）；
  3. 调用点在**用户函数**（非 main）也发射（helper 源，`atomic_add` 与
     `atomic_cas` 都在 helper 里）；
  4. 未放行的 RT 继续编译期点名（`mem_xchg`→RT_26、`spawn`→RT_32，
     均 rc=2 且**不产出产物**；同一个 mem_xchg 源在 x86 上必须能编）；
  5. 非法实参 `atomic_add(p)` 两目标 rc=2 且 stderr 逐字节相同；
  6. A64 容器 `e_machine=183` / `e_entry≠0`。

## 3. 语义对拍表（实测）

`legal` 阶段（rc=0，stderr 空）**18 行**精确 stdout；下表为便于对照，
把"同一语义组"的旧值/内存两行合并展示：

```
10 / 15                     add 返回旧值 + [p] += 5
15 / 12                     add 负增量：旧值 + [p] += -3
50 / 99                     CAS 成功：返回旧值 50、写入 99
99 / 99                     CAS 失败（expect=50）：返回当前 99、不写
99 / -7                     CAS 负值成功：返回 99、写入 -7
9223372036854775807         MAX + 1 -> 返回 MAX
-9223372036854775808        回绕成 MIN
-9223372036854775808        MIN + (-1) -> 返回 MIN
9223372036854775807         回绕回 MAX
1000                        1000 次 atomic_add 累加的结果
0                           CAS 循环里"返回/内存不符"次数
2000                        1000 次 CAS 累加（半数轮夹一次失败 CAS）后的值
ok
```

`fail` 阶段：stdout `7\n8\n8\n8\n`、stderr
`assert failed: atomic fail-fast probe\n`、rc=1 —— x86 与 A64 三通道
逐字节相同。

**注意"返回值"口径**：`atomic_cas` 返回的是**旧值**（x86 `lock cmpxchg`
把被观察值留在 `rax`），不是 1/0 成功位。任务书里"返回 1/0 表示是否交换"
与 x86 实现、`docs/02-language.md` §7.3、既有夹具 `tests/t97_a64atomic.qma`
都不一致；本块按**与 x86 同口径**落地（验收第 1 条也是这么写的），
并把这一点写进 `qlmc.qma:35339` 的块头注释，避免下一个人按错误口径"修"。

## 4. 指令级证据（`build/a64_atomic/atomic.aarch64.elf`）

两个例程都落在用户函数之后；`main` 里 6 个 `bl` 指向 atomic_add
（`0x4018fc`）、6 个指向 atomic_cas（`0x401914`）：

```
  401140: f9409b80  ldr  x0, [x28, #304]     ; addr（帧槽）
  401144: f9405381  ldr  x1, [x28, #160]     ; delta
  401148: 940001ed  bl   0x4018fc            ; __aadd
  40114c: aa0003e9  mov  x9, x0              ; 返回值落帧
  ...
  4018fc: c85ffc02  ldaxr x2, [x0]           ; atomic_add 例程入口
  401900: 8b010043  add   x3, x2, x1
  401904: c804fc03  stlxr w4, x3, [x0]
  401908: b5ffffa4  cbnz  x4, 0x4018fc       ; 失败回循环头（同一地址）
  40190c: aa0203e0  mov   x0, x2
  401910: d65f03c0  ret
  401914: c85ffc03  ldaxr x3, [x0]           ; atomic_cas 例程入口
  401918: eb02007f  cmp   x3, x2             ; 旧值 vs expect
  40191c: 54000061  b.ne  0x401928           ; 不等 -> .out
  401920: c804fc01  stlxr w4, x1, [x0]       ; 写 new
  401924: b5ffff84  cbnz  x4, 0x401914       ; 失败回循环头（同一地址）
  401928: d5033f5f  clrex
  40192c: aa0303e0  mov   x0, x3
  401930: d65f03c0  ret
```

`bl` 目标计算过：例程入口 = `0x4018fc/0x401914`，与 `ldaxr` 首字完全对齐；
plain 程序（不用原子）的 A64 产物 LDAXR=0，说明"按需发射"不是空话。
`__alloc` 自旋锁（`0x401788`，`ldaxr x2,[x1]`）是块 3 已有的 LL/SC 用法，
本块没有动它。

## 5. 验收

### 5.1 主判据（本块）

```
$ python3 tests/a64_atomic_test.py --qlmc /tmp/at/qlmc_new
...
通过 29 项、失败 0 项、SKIP 0
```

含 legal / fail 两阶段的 6 项（stdout/stderr/rc 各自逐字节 + 各自精确值）
共 12 项、编译与容器 2 项、额外判据 15 项。

### 5.2 既有 A64 判据套件（全部重跑）

| 脚本 | 结果 |
|---|---|
| `tests/a64_atomic_test.py`（**本块新增**） | **29 PASS / 0 FAIL / 0 SKIP** |
| `tests/a64_mem_test.py`（块 3） | 41 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_str2int_test.py`（块 5） | 48 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_arch_test.py` | 11 PASS / 0 FAIL |
| `tests/a64_fn_prologue_test.py` | 5 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_elf_container_test.py` | 7 PASS / 0 FAIL |
| `tests/a64_hello_test.py` | 12 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_iface_test.py` | 7 PASS / 0 FAIL |
| `tests/a64_fib_test.py` | 28 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_frame_slot_test.py` | 12 PASS / 0 FAIL / 0 SKIP |

编译器自检：`a64-enc-selftest`（180 行）、`a64-fn-selftest`、
`a64-elf-selftest` 均 rc=0，且输出与基线编译器**逐字节相同**。

### 5.3 x86-64 零变化（红线）

基线编译器 = 由**改动前的 HEAD 源码**用 `/tmp/sub_c.exe` 冷编
（`/tmp/at/qlmc_base`，md5 `319cdcda071bd8b1a7eed99f834c9e1d`）；新编译器 =
改动后源码冷编（md5 `54f52484020d716bd7326f3fcd48dd86`）。

```
$ bash /tmp/at/ab.sh /tmp/at/qlmc_base /tmp/at/qlmc_new b8a
SUMMARY tag=b8a {'same':28,'different':0,'both-reject':0,'rc-mismatch':0,'missing':0}
```

### 5.4 冷编不动点 + 注释扰动门禁

```
$ /tmp/at/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/at/self1
$ /tmp/at/self1    build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/at/self2
new == self1
self1 == self2
54f52484020d716bd7326f3fcd48dd86  /tmp/at/qlmc_new
54f52484020d716bd7326f3fcd48dd86  /tmp/at/self1
54f52484020d716bd7326f3fcd48dd86  /tmp/at/self2
```

扰动：源副本尾部加一行注释 → `/tmp/sub_c.exe` 冷编：

```
54f52484020d716bd7326f3fcd48dd86  /tmp/at/qlmc_new
54f52484020d716bd7326f3fcd48dd86  /tmp/at/qlmc_perturb
PERTURB-IDENTICAL
```

### 5.5 A64 既有产物零变化

同一组 14 个夹具的 `--target arm64` 产物，基线 vs 新编译器：

```
A64 A/B: same=11 diff=0 both-reject=3
BOTH-REJECT t167_sendtimeout / s19_spawn / s21_f64   （两版都拒绝，属块 6/7/8 未接面）
```

既有 A64 夹具（9 个 `tests/a64_*.qma`）的 arm64 产物**逐个 `cmp` 相同**：
`a64_assert / a64_eprint / a64_memcmp / a64_memmove / a64_pbool /
a64_str2int / a64_strcat / a64_strcmp / a64_zero`。
这正是"块 8-a 只追加按需例程"的直接证据：不用原子的程序产物一个字节不变。

### 5.6 正向棘轮（证明判据不是假绿）

同一份 `tests/a64_atomic.qma`：

```
基线 /tmp/at/qlmc_base --target arm64:
  qlmc: --target arm64 尚未实现运行库例程 RT_27（CALLRT 的 imm）   rc=2，无产物
新   /tmp/at/qlmc_new  --target arm64:
  rc=0，产物 9162 B，qemu stdout 与 x86 逐字节相同
```

x86 侧另外实跑：`--target win` 编出 PE，wine 下 rc=0、尾部输出
`0 / 2000 / ok` 与 ELF 一致（x86 路径本块未改，仅作冒烟）。

## 6. 边界 / 未验证（明确登记）

1. **多线程 A64 未验证（qemu 单线程）**：`spawn`（RT_32）与 `parfor` 仍未
   接线，A64 程序里 `atomic_add`/`atomic_cas` 只能**单线程**使用。qemu-user
   是单线程执行，`stlxr` 在单线程下**恒成功**，所以两个例程的
   `cbnz` 重试分支**没有动态证据**；结构性正确性由反汇编确认（`cbnz`
   的 imm19 回边正好指回 `ldaxr` 那条），语义与 AAPCS/C++ seq_cst RMW
   的标准 lowering 同形。竞争场景（多核 cache-line ping-pong、LL/SC
   窗口被抢占/signal 打断）属块 8 线程面，本块不声称覆盖。
2. **本块只做 `RT_AADD`(27) / `RT_ACAS`(28)**：`mem_xchg`(26)、
   `atomic_fence`、`mem_load_acq`/`mem_store_rel` 仍未接线（前两者在 A64
   上仍是编译期点名 / 无 builtin），属块 8 后续。
3. **对齐**：`LDAXR`/`STLXR` 要求 8 字节自然对齐；x86 `lock` 容忍未对齐。
   语言层取得地址的途径（`mem_alloc` / `static_word` / vec data）都是
   8 对齐的，夹具只使用 `mem_alloc`。qemu-user **不模拟**对齐异常（实测
   `mem_ptr(p,1)` 上原子操作在 qemu 上"成功"且写到 p+1），真硬件会
   `SIGBUS` —— 这条按"qemu 不建模"登记，未当作判据。
4. **内存序**：`ldaxr`(acquire)+`stlxr`(release) 是 ARMv8 上 seq_cst RMW
   的标准 lowering，故未额外插 `DMB`；x86 `lock` 是更强的 TSO 全屏障实现。
   单线程下两侧无可观测差异；跨线程的内存序验证同第 1 条，未做。
5. **未重编 PE 编译器**：本块只改 A64 发射路径；x86 零变化由 A/B 28/28 +
   既有套件 + 冷编不动点兜底，未重新构建 `build/qlmc.exe`。
6. **A64 未做性能评估**：LL/SC 循环在竞争下的开销、以及是否值得在
   `__alloc` 之外做 8 字节块化，属性能块，本块只保证正确性。

## 7. 复现命令

```bash
cd /root/Quelmara/wt-a64at
# 冷编编译器
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/at/qlmc_new
chmod +x /tmp/at/qlmc_new

# 本块主判据（29 项）
python3 tests/a64_atomic_test.py --qlmc /tmp/at/qlmc_new

# 既有 A64 套件
python3 tests/a64_mem_test.py     --qlmc /tmp/at/qlmc_new
python3 tests/a64_str2int_test.py --qlmc /tmp/at/qlmc_new
for t in a64_arch_test a64_fn_prologue_test a64_elf_container_test \
         a64_hello_test a64_iface_test a64_fib_test a64_frame_slot_test; do
  python3 tests/$t.py --qlmc /tmp/at/qlmc_new
done

# x86-64 A/B（28 组合；基线 = 改动前 HEAD 源码冷编）
bash /tmp/at/ab.sh /tmp/at/qlmc_base /tmp/at/qlmc_new b8a

# 冷编不动点 / 注释扰动
/tmp/at/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/at/self1
/tmp/at/self1    build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/at/self2
cmp /tmp/at/qlmc_new /tmp/at/self1 && cmp /tmp/at/self1 /tmp/at/self2
cp bootstrap/qlmc/qlmc.qma /tmp/at/qlmc_perturb.qma
printf '\n// comment\n' >> /tmp/at/qlmc_perturb.qma
/tmp/sub_c.exe build /tmp/at/qlmc_perturb.qma --target elf -o /tmp/at/qlmc_perturb
cmp /tmp/at/qlmc_new /tmp/at/qlmc_perturb
```

## 8. 提交

| 提交 | 内容 |
|---|---|
| `e660e1a` | 块 8-a：`_a64_gen_aadd_a64` / `_a64_gen_acas_a64` + 白名单/反查闸/按需发射 + 夹具 + 测试脚本 |
| （本报告提交） | `docs/reports/A64-BLOCK8A-REPORT.md` |

`VERSION` 保持 `5.56.0`；未 push；未修改其他工作树。
