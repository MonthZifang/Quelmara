# A64 块 8-b 交付报告 —— 原子交换 mem_xchg（RT_MEMXCHG / 26）与 fence 结论

- 分支 `a64xchg`，工作树 `/root/Quelmara/wt-a64xchg`；基线 master `93e6f92`
- 日期：2026-12-14（UTC）；编译器：`/tmp/sub_c.exe`（原生 ELF，冷编 3.3–3.7 s）
- 本报告全部数字来自**真实命令**；没有跑的判据不写"应该能跑"

## 0. 一句话结论

`mem_xchg` 在 `--target arm64` 上从"**编译期点名拒绝** `RT_26`"变成"**可编、
可跑、与 x86-64 逐字节同输出**"：返回值（旧值）/ 内存结果 / 旧值为 0 /
负值 / 同值交换 / `MAX↔MIN` / 双地址互换 / **连续 100 次交换**，全部在
qemu-aarch64 上与 `--target elf` 的 **stdout + stderr + rc 三通道逐字节相同**；
x86-64 零变化（A/B **28/28 same**、冷编不动点、三个自检输出逐字节相同）；
A64 既有 10 个夹具产物**逐个 `cmp` 相同**。

**fence 专项结论（§6）**：qlmc 的 IR 里**没有** fence opcode / 内建
（`OP_*` 1..91 与 `RT_*` 0..38 都没有 fence；`atomic_fence()` 在 x86 与 A64
两个目标上都是 rc=2 `未定义函数 atomic_fence`），因此本块**不改任何 fence
相关代码、不添加假 API**。`DMB ISH` 的编码器 `_a64_dmb_ish()` 早已存在且被
`a64-enc-selftest` 180 例覆盖，等真正的 fence IR 落地时一行接线即可。

**边界（先写在前面，§7 展开）**：A64 仍没有线程（`spawn` 未接线），
`mem_xchg` 在 Quelmara 程序里目前**只能单线程使用**；LL/SC 的
"`stlxr` 失败 → 回循环头重试"分支在 qemu-user 单线程下不会被动态执行到
—— 它由**精确机器码结构**证明（`cbnz` 的 imm19 = −2 回边指向 `ldaxr`），
但**没有竞争下的动态证据**。本报告区分"实测通过"与"结构性正确、未动态
覆盖"，不假绿。

## 1. 任务对照表

| 项 | 状态 | 证据 |
|---|---|---|
| `_a64_gen_memxchg_a64`（`ldaxr`/`stlxr` 重试循环，返回旧值） | ✅ | `qlmc.qma:35565`；反汇编 §4 |
| 语义与 x86 `_gen_memxchg` 逐条对齐：返回**旧值**、写回 val | ✅ | §3 对拍表；`tests/t182_qlmc_memdiff.qma` 同口径 |
| 接 `_emit_ir_a64_callrt` 白名单 | ✅ | `qlmc.qma:22570`；arm64 编译 rc=0（基线 rc=2） |
| 接 `_a64_rt_supported` + `_a64_check_rt_refs` 反查闸 | ✅ | `qlmc.qma:35778`；`spawn` 负控仍 rc=2 |
| 按需发射（用户函数之后，块 3/4/5/8-a 模式） | ✅ | `qlmc.qma:35862`/`:35943`；plain 程序 LDAXR=0 |
| 诊断清单跟随真实清单（`MEMXCHG(26)` 移入"已生成"） | ✅ | `qlmc.qma:22881`，从"其余"删掉 `memxchg(26)` |
| **fence 调查**（`OP_*` / `RT_*` / builtin） | ✅ 结论：qlmc 无 IR 面，不改 | §6 |
| 夹具 `tests/a64_xchg.qma` | ✅ | 101 行；正向 21 行 + `fail` 阶段 |
| `tests/a64_xchg_test.py`（三通道对拍 + 负向 + 结构 + 棘轮） | ✅ | **33 PASS / 0 FAIL / 0 SKIP** |
| elf vs arm64 stdout/stderr/rc 逐字节相同 | ✅ | §5.1 |
| 非法实参负向（`mem_xchg(p)`） | ✅ | 两目标 rc=2、stderr 逐字节相同、无产物 |
| x86 A/B 28/28 same | ✅ | `SUMMARY tag=b8b {'same':28,...}` |
| 冷编不动点 + 注释扰动 | ✅ | `qlmc_new == self1 == self2`，md5 `d9fffd88...` |
| A64 既有夹具产物零变化 | ✅ | 10/10 `cmp` 相同 |
| A64 既有套件不回退 | ✅ | 10 套全绿（§5.2） |
| 提交 + 报告 | ✅ | 代码 `b986b5e`；本报告随后提交 |
| 不改 VERSION / 不 push / 不碰他人工作树 | ✅ | `VERSION` 仍 `5.57.0`；只在 `wt-a64xchg` 写 |

## 2. 改了什么

### 2.1 `bootstrap/qlmc/qlmc.qma`（+58 / −2）

1. **新例程 `_a64_gen_memxchg_a64(ctx)`**（`qlmc.qma:35565`）——
   `x0 = addr、x1 = val`，返回 `x0 = 旧值`：

   | 步骤 | 指令 | 说明 |
   |---|---|---|
   | 独占读 | `ldaxr x2, [x0]` | 读旧值并**建立独占监视器** |
   | 独占写 | `stlxr w3, x1, [x0]` | 尝试写 val；`w3 = 0` 成功 / `1` 失败 |
   | 重试 | `cbnz w3, .try` | **回循环头重读**（旧值必须是当前值，不能拿旧 `x2` 返回） |
   | 返回 | `mov x0, x2; ret` | 旧值 |

   失败路径**不需要 `clrex`**：ARMv8 规定 `STLXR` 无论成功还是失败都会清掉
   本地监视器；CAS 的"比较不等"出口要 `clrex`，是因为那条路径**没有执行过**
   `STLXR`。寄存器只用 x0–x3（全 caller-saved），不碰临时池/变量池/帧基址，
   无序言、不 `sub sp`。

2. **接线**（三处同改，缺一不可）：
   * CALLRT 白名单：`_emit_ir_a64_callrt` 放行 `RT_MEMXCHG`（`:22570`）；
   * 反查闸：`_a64_rt_supported` 增加 `RT_MEMXCHG`（`:35778`），
     `_a64_check_rt_refs` 自动兜住绕过 CALLRT 的 `FK_RT` 引用；
   * 按需发射：`_a64_emit_late_runtime` 用 `_a64_rt_used` 扫**全部用户函数**
     的 fix 表，只有真引用到 `RT_MEMXCHG` 才在**用户函数之后**追加发射
     （`:35862` / `:35943`）。纯 print 程序 A64 产物保持逐字节不变。

3. **诊断文案跟随真实清单**：`_a64_unsupported_rt` 的"已生成"列表加入
   `MEMXCHG(26)`，从"其余"里删掉 `memxchg(26)`（`:22881`）。基线（块 8-b 前）
   的拒绝输出是：

   ```
   qlmc: --target arm64 尚未实现运行库例程 RT_26（CALLRT 的 imm）
         A64 侧**已生成**：…/STR2INT(14)/AADD(27)/ACAS(28)/…
         其余（f64 系(15-23)/线程(9,10)/memchr(24)/memxchg(26)/网络…）…
   ```

### 2.2 夹具与脚本（新增）

* `tests/a64_xchg.qma`（101 行）：用 `args()` 第一项分阶段 ——
  * 无参：`mem_xchg` 返回值 + 内存结果、新值为 0、旧值为 0、负值对、
    新旧同值、`MAX↔MIN`（整字不截断）、`p↔q` 双地址互换、
    **连续 100 次交换**（收集旧值之和必须 4950、最终内存 100）；
  * `fail`：先证明返回旧值 11、内存已写 22，再 assert 故意失败 →
    `rc=1` + 固定 stderr（fail-fast 通道）。
  地址来自 `mem_alloc(16)` 而不是 `static_word`：后者是登记槽
  （`tools/dev/check_static_words.py` 双向校验），夹具不该占号。
* `tests/a64_xchg_test.py`（537 行）：同一个 qlmc 编 `--target elf` 与
  `--target arm64`，qemu-aarch64 对拍 **stdout + stderr + rc**；除"两侧相等"
  外还断言**精确期望值**（防止两边一致地错）。额外判据：
  1. 正向棘轮：`--baseline` 传给块 8-b 之前的编译器，同一夹具 arm64 必须
     rc=2 + `尚未实现运行库例程 RT_26` 且不产出产物；新编译器 rc=0；
  2. 按需发射：plain 程序 LDAXR=0；只 `mem_alloc` 的程序 LDAXR/STLXR 各 1，
     xchg 夹具必须正好 +1（实测 2/2）；
  3. **指令级结构**：产物里存在精确 5 字序列
     `LDAXR x2,[x0]` / `STLXR w3,x1,[x0]` / `CBNZ w3,−8` / `MOV x0,x2` /
     `RET`（`CBNZ` 的 imm19=−2 就是失败回边）；
  4. 调用点在**用户函数**（非 main）也发射：helper 源里的 `mem_xchg` 在
     A64 上编出并与 x86 同输出；
  5. `spawn`（线程面）仍编译期点名 rc=2；`mem_xchg(p)` 非法实参两目标
     rc=2 + stderr 逐字节相同 + 无产物；
  6. A64 容器 `e_machine=183` / `e_entry≠0`。

### 2.3 `tests/a64_atomic_test.py`（块 8-a 的旧负控更新）

块 8-a 的判据 4 原本断言"`mem_xchg` 在 A64 上 rc=2 + `RT_26`"。块 8-b 放行
后这条**必然过期**，故改成**正向棘轮**（同一源在 A64 上 rc=0 且产物存在），
`spawn` 负控保持不变；断言条目数仍是 29（`通过 29 项 失败 0 项 SKIP=0`）。这是
本块唯一"修改别人测试"的地方，原因与改动都写进了脚本 docstring。

## 3. 语义对拍表（实测）

`legal` 阶段（rc=0，stderr 空）**21 行**精确 stdout：

```
10                          返回旧值 10
99                          内存写入 99
99                          新值为 0：返回 99
0                           内存变 0
0                           旧值为 0：返回 0
7                           内存变 7
-7                          负旧值
-123                        负新值
42                          新旧相同：返回 42
42                          内存仍 42
9223372036854775807         MAX → MIN 交换：返回 MAX
-9223372036854775808        内存 MIN
-9223372036854775808        MIN → MAX 交换：返回 MIN
9223372036854775807         内存 MAX
1234                        双地址互换 p 的旧值
5678                        q 的旧值
5678                        p 变为 q 的值
1234                        q 变为 p 的旧值
4950                        连续 100 次交换的旧值之和（0..99）
100                         连续 100 次交换后的内存
ok
```

`fail` 阶段：stdout `11\n22\n`、stderr
`assert failed: mem_xchg fail-fast probe\n`、rc=1 —— x86 与 A64 三通道逐字节
相同。

**"返回值"口径**：`mem_xchg` 返回**交换前的内存值**（x86 `xchg [mem], reg`
把旧值留在 rax），不是 1/0 成功位。夹具、`tests/t182_qlmc_memdiff.qma`、
stage-0 的 A64 `xchg` lowering（`tools/stage0/qlm_arm64.py:563`）三者同口径；
A64 实现的 `ldaxr→x2` 与 x86 的 `xchg→rax` 一一对应。

## 4. 指令级证据（`build/a64_xchg/xchg.aarch64.elf`）

产物 8794 B，入口 `0x400078`；`mem_xchg` 例程落在用户函数之后，入口
`0x4017a8`：

```
  4017a8: c85ffc02  ldaxr x2, [x0]           ; x2 = 旧值 + 监视器
  4017ac: c803fc01  stlxr w3, x1, [x0]       ; [x0] = val；w3 = 状态
  4017b0: b5ffffc3  cbnz  x3, 0x4017a8       ; 失败 → 回循环头（imm19=-2）
  4017b4: aa0203e0  mov   x0, x2             ; 返回旧值
  4017b8: d65f03c0  ret
```

`bl` 目标计算过：夹具里 11 个静态调用点的 `bl` 全部指向 `0x4017a8`
（例如 `0x40113c`、`0x40120c`、`0x40123c`、`0x40126c`、`0x4012c4` …），
与 `ldaxr` 首字完全对齐。按需发射的计数（只数精确编码、不数 x86 死字节）：

| 程序 | LDAXR(64) | STLXR(64) |
|---|---|---|
| plain（纯 print） | 0 | 0 |
| alloc-only（只 `mem_alloc`） | 1 | 1 |
| `tests/a64_xchg.qma` | 2 | 2 |

差正好各 +1 = mem_xchg 例程，说明"按需发射"不是空话。

## 5. 验收

### 5.1 主判据（本块）

```
$ python3 tests/a64_xchg_test.py --qlmc /tmp/a8x/qlmc_new --baseline /tmp/a8x/qlmc_base
...
通过 33 项 失败 0 项 SKIP=0
```

33 项 = 编译/容器 2 + legal 6 + fail 6 + plain 4 + alloc-only 5（含按需
LDAXR/STLXR 各 1）+ 结构 1 + helper 4 + spawn 负控 1 + 非法实参 3 +
基线棘轮 1；不含基线参数时棘轮记 SKIP（32 PASS / 1 SKIP）。

### 5.2 既有 A64 判据套件（全部重跑）

| 脚本 | 结果 |
|---|---|
| `tests/a64_xchg_test.py`（**本块新增**） | **33 PASS / 0 FAIL / 0 SKIP** |
| `tests/a64_atomic_test.py`（块 8-a） | 29 PASS / 0 FAIL / 0 SKIP |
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
（`/tmp/a8x/qlmc_base`，md5 `6b5490cd520e23bc5d87e7f667f02f79`）；新编译器 =
改动后源码冷编（md5 `d9fffd88bf3fae24b3b2770be15ce450`）。

```
$ bash /tmp/a8x/ab.sh /tmp/a8x/qlmc_base /tmp/a8x/qlmc_new b8b
SUMMARY tag=b8b {'same':28,'different':0,'both-reject':0,'rc-mismatch':0,'missing':0}
```

主树 PE `build/qlmc.exe`（md5 `a0ca29d331541083341a22eef12ef7cc`，含块 8-a、
不含本块）编 `tests/a64_xchg.qma --target elf` 的产物与新 ELF 编译器**逐字节
相同**（8321 B），且该产物实跑 legal 阶段尾部为 `4950 / 100 / ok`。

### 5.4 冷编不动点 + 注释扰动门禁

```
$ /tmp/a8x/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/a8x/self1
$ /tmp/a8x/self1    build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/a8x/self2
new == self1
self1 == self2
d9fffd88bf3fae24b3b2770be15ce450  /tmp/a8x/qlmc_new
d9fffd88bf3fae24b3b2770be15ce450  /tmp/a8x/self1
d9fffd88bf3fae24b3b2770be15ce450  /tmp/a8x/self2
```

扰动：源副本尾部加一行注释 → `/tmp/sub_c.exe` 冷编：

```
PERTURB-IDENTICAL   （qlmc_new 与 qlmc_perturb 逐字节相同）
```

### 5.5 A64 既有产物零变化

同一组 `tests/a64_*.qma` 的 `--target arm64` 产物，基线 vs 新编译器：

```
A64-FIXTURE-AB: same=10 diff=0 both-reject=0
RC-MISMATCH a64_xchg base=2 new=0    （预期：本块放行了 RT_26）
```

10 个既有夹具逐个 `cmp` 相同：`a64_assert / a64_eprint / a64_memcmp /
a64_memmove / a64_pbool / a64_str2int / a64_strcat / a64_strcmp / a64_zero /
a64_atomic`。这是"块 8-b 只追加按需例程"的直接证据。

### 5.6 正向棘轮（证明判据不是假绿）

```
基线 /tmp/a8x/qlmc_base --target arm64 tests/a64_xchg.qma:
  qlmc: --target arm64 尚未实现运行库例程 RT_26（CALLRT 的 imm）
  rc=2，无产物
主树 PE build/qlmc.exe --target arm64 tests/a64_xchg.qma:
  同一诊断，rc=2，无产物（说明 PE 确实是块 8-b 之前的版本）
新   /tmp/a8x/qlmc_new --target arm64:
  rc=0，产物 8794 B，qemu stdout/stderr/rc 与 x86 逐字节相同
```

## 6. fence 专项调查结论（本块**不**实现 fence）

任务要求"查 IR 里是否有对应 opcode/内建；有就 A64 发 `dmb ish` 并接白名单；
没有就只在报告里给结论（不加假 API）"。逐项核查结果：

| 检查 | 结果 |
|---|---|
| `OP_*` 常量 | 1..91（`OP_CONST` … `OP_SYSARG`，`OP_NOP=56`）：**没有** fence / mfence / atomic 类 opcode |
| `RT_*` 常量 | 0..38（`RT_PINT` … `RT_OOM`，`RT_COUNT=39`）：**没有** fence 例程 |
| builtin 名字 | `bootstrap/qlmc/qlmc.qma` 里 `grep atomic_fence` **0 命中**；`_builtin_arity` 也没有 |
| 实测探针 | `fn main() { atomic_fence() ... }` 在 `--target elf` 与 `--target arm64` 上**都是** rc=2，stderr 逐字节相同：`qlmc: 未定义函数 atomic_fence` |
| A64 编码器 | `_a64_dmb_ish()`（`qlmc.qma:7762`）返回 `0xD5033BBF`；`a64-enc-selftest` 的 `enc_dmb_ish` 覆盖它（180/180） |
| stage-0 对照 | `tools/stage0/qlm_native.py:3629` 才接受 `atomic_fence` → 内部 IR `mfence`；`tools/stage0/qlm_arm64.py:620` 发射 `DMB ISH`。这是 **stage-0 的能力**，不是 qlmc |

**结论**：qlmc 侧没有 fence 的 IR 面（既无 opcode 也无别内建），所以本块
**不新增、不接线、不造假 API** —— 加一个 `RT_*` 或假 builtin 只会制造
"两边都能编、语义却没落地"的更大分叉。`DMB ISH` 的发射原语已经存在，
未来真正做 fence 时：加 `OP_FENCE`（或 builtin 内联）+ x86 `mfence` +
A64 `_a64_dmb_ish()` 即可；那会改变 x86 发射面，必须单独过 A/B，不能塞进
本块"x86 零变化"的验收里。

**相关发现（登记，不在本块修）**：`mem_load_acq` / `mem_store_rel` 的内建
**存在**，但 lowering 只发普通 `OP_LOAD` / `OP_STORE`
（`qlmc.qma:29011` / `:29020`），A64 发射器对应 `ldr` / `str`
（`qlmc.qma:22764` / `:22781`）—— 即 **没有 `LDAR`/`STLR`**，与
`docs/02-language.md` §7.3 表里"A64 = LDAR/STLR"不一致；这个缺口与 fence
同源（都需要新的 IR 语义），属后续块。

## 7. 边界 / 未验证（明确登记）

1. **多线程 A64 未验证（qemu 单线程）**：`spawn`（RT_32）与 `parfor` 仍未
   接线，A64 程序里 `mem_xchg` 目前只能**单线程**使用。qemu-user 是单线程
   执行，`stlxr` 在单线程下**恒成功**，所以 `cbnz` 重试分支**没有动态
   证据**；结构性正确性由精确机器码确认（`cbnz` 的 imm19=−2 回边正好指回
   `ldaxr`，§4），语义与 ARMv8 seq_cst RMW 的标准 lowering 同形。竞争场景
   （cache-line ping-pong、LL/SC 窗口被抢占/signal 打断）属块 8 线程面，
   本块不声称覆盖。
2. **对齐**：`LDAXR`/`STLXR` 要求 8 字节自然对齐；x86 `xchg` 容忍未对齐。
   语言层取得地址的途径（`mem_alloc` / `static_word` / vec data）都是
   8 对齐的，夹具只使用 `mem_alloc`。qemu-user **不模拟**对齐异常，这条按
   "qemu 不建模"登记，未当作判据。
3. **内存序**：`ldaxr`(acquire)+`stlxr`(release) 是 ARMv8 上 seq_cst RMW
   的标准 lowering，故未额外插 `DMB`；x86 `lock xchg` 是更强的全屏障实现。
   单线程下两侧无可观测差异；跨线程内存序验证同第 1 条，未做。
4. **fence 仍不存在**：`atomic_fence()` 在 qlmc 上仍是"未定义函数"
   （两目标一致）；§6 已给结论与理由，没有假 API。
5. **`mem_load_acq`/`mem_store_rel` 的 A64 acquire/release 语义未落地**：
   目前是普通 `ldr`/`str`（§6 相关发现）。本块只做 `mem_xchg`，没有顺手
   改它们 —— 那要新增 IR 语义并同时改 x86 映射，属独立验收面。
6. **未重编 PE 编译器**：本块只改 A64 发射路径；`build/qlmc.exe` 是从主树
   复制的**块 8-a 版本**（md5 `a0ca29...`），用它编 A64 的 `mem_xchg` 仍会
   得到 `RT_26` 拒绝（§5.6 正好当基线用）。x86 零变化由 A/B 28/28 + 既有
   套件 + 冷编不动点兜底。新的 A64 能力只在冷编的 `/tmp/a8x/qlmc_new`
   （md5 `d9fffd88...`）里。
7. **A64 未做性能评估**：LL/SC 循环在竞争下的开销、是否值得用 LSE 的
   `SWP`（需要 ARMv8.1+ 且要运行时探测）属性能块，本块只保证正确性。
8. **`tests/a64_atomic_test.py` 被本块修改**：旧负控（mem_xchg 必须被拒绝）
   已过期，改成正向棘轮；改动原因与内容写在脚本 docstring 与提交信息里。

## 8. 复现命令

```bash
cd /root/Quelmara/wt-a64xchg
# 冷编编译器（基线 = 改动前 HEAD 源码；新 = 本分支）
git show 93e6f92:bootstrap/qlmc/qlmc.qma > /tmp/a8x/qlmc_base.qma
/tmp/sub_c.exe build /tmp/a8x/qlmc_base.qma --target elf -o /tmp/a8x/qlmc_base
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/a8x/qlmc_new
chmod +x /tmp/a8x/qlmc_base /tmp/a8x/qlmc_new

# 本块主判据（33 项）
python3 tests/a64_xchg_test.py --qlmc /tmp/a8x/qlmc_new \
        --baseline /tmp/a8x/qlmc_base

# 既有 A64 套件
python3 tests/a64_atomic_test.py --qlmc /tmp/a8x/qlmc_new
python3 tests/a64_mem_test.py     --qlmc /tmp/a8x/qlmc_new
python3 tests/a64_str2int_test.py --qlmc /tmp/a8x/qlmc_new
for t in a64_arch_test a64_fn_prologue_test a64_elf_container_test \
         a64_hello_test a64_iface_test a64_fib_test a64_frame_slot_test; do
  python3 tests/$t.py --qlmc /tmp/a8x/qlmc_new
done

# x86-64 A/B（28 组合）
bash /tmp/a8x/ab.sh /tmp/a8x/qlmc_base /tmp/a8x/qlmc_new b8b

# 冷编不动点 / 注释扰动
/tmp/a8x/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/a8x/self1
chmod +x /tmp/a8x/self1
/tmp/a8x/self1    build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/a8x/self2
cmp /tmp/a8x/qlmc_new /tmp/a8x/self1 && cmp /tmp/a8x/self1 /tmp/a8x/self2
cp bootstrap/qlmc/qlmc.qma /tmp/a8x/qlmc_perturb.qma
printf '\n// comment\n' >> /tmp/a8x/qlmc_perturb.qma
/tmp/sub_c.exe build /tmp/a8x/qlmc_perturb.qma --target elf -o /tmp/a8x/qlmc_perturb
cmp /tmp/a8x/qlmc_new /tmp/a8x/qlmc_perturb

# fence 探针（两目标都必须 rc=2 "未定义函数 atomic_fence"）
printf 'fn main() {\n    atomic_fence()\n}\n' > /tmp/a8x/probe_fence.qma
/tmp/a8x/qlmc_new build /tmp/a8x/probe_fence.qma --target elf   -o /tmp/a8x/pf.elf
/tmp/a8x/qlmc_new build /tmp/a8x/probe_fence.qma --target arm64 -o /tmp/a8x/pf.a64
```

## 9. 提交

| 提交 | 内容 |
|---|---|
| `b986b5e` | 块 8-b：`_a64_gen_memxchg_a64` + 白名单/反查闸/按需发射/诊断 + 夹具 + 测试脚本 + `a64_atomic_test.py` 旧负控更新 |
| （本报告提交） | `docs/reports/A64-BLOCK8B-REPORT.md` |

`VERSION` 保持 `5.57.0`；未 push；未修改其他工作树。
