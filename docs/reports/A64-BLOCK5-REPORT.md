# A64 块 5 交付报告 —— RT_STR2INT（`str_to_int` / `str.to_int`）

- 分支 `a64b5`，工作树 `/root/Quelmara/wt-a64b5`；基线 master `3825ac8`
- 日期：2026-12-14（UTC）；编译器：`/tmp/sub_c.exe`（v5.54 基线，冷编 3.3–3.6 s）
- 本报告全部数字来自**真实命令**；没有跑的判据不写"应该能跑"

## 0. 一句话结论

`str_to_int` / `str.to_int()` 在 `--target arm64` 上从"**编译期点名拒绝**"
变成"**可编、可跑、与 x86-64 逐字节同输出**"：合法值 / 符号 / 前导零 /
INT64_MAX 与 MAX÷10 边界 / to_str 往返 / 非法字面量 / 运行期非法串 /
INT64_MIN / INT64_MAX+1 / 空串 / 只有符号，全部在 qemu-aarch64 上与
`--target elf` 的 **stdout + stderr + rc 三通道逐字节相同**。
x86-64 零变化：A/B **28/28 same**、冷编不动点、注释扰动同 md5；
A64 既有套件全部重跑全绿（arch 11 / fn_prologue 5 / container 7 /
hello 12 / iface 7 / fib 28 / frame_slot 12 / mem 41）。

## 1. 任务对照表

| 项 | 状态 | 证据 |
|---|---|---|
| A64 版 `__str_to_int`（同 x86 语义） | ✅ `_a64_gen_str_to_int_a64`（`qlmc.qma:35055`） | 反汇编 §4.4；7 个阶段对拍 §4.1 |
| 十进制 / 可选符号 / 非法/溢出 fail-fast（rc=1 + 同文 stderr） | ✅ | `bad-lit`/`bad-rt`/`min`/`overflow`/`empty`/`sign-only` 六阶段 |
| 接 `_a64_rt_supported`（`qlmc.qma:35328`） | ✅ | arm64 编译 rc=0；负控 spawn 仍 rc=2 |
| 接 CALLRT 白名单（`_emit_ir_a64_callrt`，`qlmc.qma:22424`） | ✅ | 同上 |
| 接反查闸闭包（依赖 RT_EPRINT） | ✅ | `need_str2int ⇒ need_eprint`（`qlmc.qma:35416`）；失败路径 `bl __eprint_str` 实测可达 |
| 夹具 tests/a64_str2int.qma（合法/非法/边界） | ✅ | 合法 11 行 + 6 个 fail-fast 阶段 |
| elf vs arm64 stdout/stderr/rc 逐字节相同 | ✅ | `tests/a64_str2int_test.py`：**48 PASS / 0 FAIL / 0 SKIP** |
| x86 A/B 28/28 same | ✅ | `SUMMARY tag=b5final {'same':28,...}` |
| 冷编不动点 | ✅ | `qlmc_new == self1 == self2`，md5 `d6e345174b70…` |
| 注释扰动门禁 | ✅ | 源尾加一行注释冷编，md5 相同 |
| 提交 + 报告 | ✅ | 代码提交 `aee0966`；本报告随下一次提交落库 |
| 不改 VERSION / 不 push / 不碰他人工作树 | ✅ | `VERSION` 仍 `5.56.0`；无 push；只在 `wt-a64b5` 写 |

## 2. 改了什么

### 2.1 `bootstrap/qlmc/qlmc.qma`（+137 / −3）

1. **新例程 `_a64_gen_str_to_int_a64(ctx)`**（块 5 段，`qlmc.qma:35023` 起）
   —— `x0 = str` 入、`x0 = 值` 回。语义与 x86 `_gen_str_to_int`
   （`qlmc.qma:25182`）**逐条对齐**：

   | 环节 | x86（`_gen_str_to_int`） | A64（本块） |
   |---|---|---|
   | 符号 | 读首字节：`-` → neg=1 并 `rcx+1`；`+` → `rcx+1`；否则直接进循环 | 同（`x1`=neg，`x0` 前进） |
   | 数字个数 | `r8` 只在**读到一个数字后** `inc`（符号分支不改它） | `x3` 同口径 |
   | 结束 | 逐字节读，NUL → `.done` | 同（`ldrb w4,[x0,#0]` + `cmp+b.eq`） |
   | 非法字符 | `< '0'` 或 `> '9'` → `.fail` | 同（`b.lt`/`b.gt`） |
   | 溢出前置检查 | `cmp r10, 922337203685477580; jg .fail` | `cmp x2, x5`（x5=MAX/10）；`b.gt .fail` |
   | 累加 | `imul r10, r10, 10` + `add r10, digit`（64 位回绕） | `mul x2,x2,x6` + `add x2,x2,x4`（同样回绕） |
   | 回绕检查 | `test r10,r10; js .fail` | `cmp x2,#0; b.lt .fail` |
   | 空串/只有符号 | `cmp r8,0; je .fail` | `cmp x3,#0; b.eq .fail` |
   | 符号应用 | `neg rax` | `sub x0, xzr, x2` |
   | 失败 | `RT_EPRINT(SID_STR2INT_FAIL)` + `exit_group(1)`（ELF） | `adrp/add x0,&串` + `bl __eprint_str` + `svc exit_group(1)` |
   | INT64_MIN | 末位 8/9 回绕成负 → 拒 | 同（**不**在 A64 上单方面"修"成接受，§7.60 同口径） |

   寄存器纪律：只用 **x0–x6**（caller-saved）；x9–x12 临时池、x19–x23
   变量池、x28 调用方帧基址、x30 全不碰。**不 `sub sp`**：成功路径不嵌套
   调用，失败路径 `bl` 之后 `exit_group` 不返回，所以无需存 x30。

2. **按需发射**：`_a64_emit_late_runtime` 扫描用户函数 fix 表
   （`_a64_rt_used(..., RT_STR2INT)`），只有真的用过才在**用户函数之后**
   发射（`qlmc.qma:35476`）。两个理由与块 3/4 相同：
   * x86 共享例程 `_gen_str_to_int` 在 A64 目标上也会发射（死字节）并把
     `rt_pos[RT_STR2INT]` 写成 x86 偏移 —— 必须后发覆盖；
   * 纯 print / 不碰 `.to_int()` 的程序的 A64 产物保持逐字节不变。

3. **白名单/反查闸**：
   * `_emit_ir_a64_callrt` 放行 `RT_STR2INT`（`qlmc.qma:22424`）；
   * `_a64_rt_supported` 增加 `RT_STR2INT`（`qlmc.qma:35328`）——
     `_a64_check_rt_refs` 的闭包判据就是这张表，自动生效；
   * **依赖闭包**：失败路径的 `bl __eprint_str` 是顺序段 fix（不在任何
     用户函数 fix 表里），所以 `need_str2int == 1` 时**强制**
     `need_eprint = 1`（`qlmc.qma:35416`）—— 否则回填时 RT_EPRINT 的
     `rt_pos` 仍是 x86 偏移，qemu 会跳进 x86 死字节。

4. **诊断文案跟随真实清单**：`_a64_unsupported_rt` 的"已生成"列表加入
   `STR2INT(14)`，从"其余"里删掉；`_a64_unsupported` 的"未放行"示例
   里删掉 `RT_STR2INT`。

### 2.2 夹具与脚本（新增）

* `tests/a64_str2int.qma`：一个程序按 `args()` 第一项分阶段（fail-fast
  会终止进程，一组非法输入必须单独跑一次）。阶段：无参（合法）、
  `bad-lit`（非法**字面量** `"12abc"`）、`bad-rt`（运行期拼接
  `"12" + "abc"`）、`min`（INT64_MIN）、`overflow`（运行期
  `"922337203685477580" + "8"`）、`empty`（`""`）、`sign-only`（`"-"`）。
  合法段覆盖：`0`/`-0`/`+5`/`007`/`12`/`-12`/INT64_MAX/
  `-9223372036854775807`/MAX÷10/`(-987654).to_str().to_int()` 往返。
* `tests/a64_str2int_test.py`：同一个 qlmc 编 `--target elf` 与
  `--target arm64`，用 qemu-aarch64 对拍 **stdout + stderr + rc**；
  除"两侧相等"外还断言**精确期望值**（防止两边一致地错），校验 A64
  容器 `e_machine=183`，并有两条额外判据：
  * 调用点在**用户函数**（非 main）时也按需发射（`_a64_rt_used` 扫全部
    函数，不只 main）；
  * `--target arm64` 现在必须 rc=0 产出容器（块 5 之前这里必 rc=2，
    这是棘轮的正向面）。

## 3. 语义对拍表（实测）

| 输入 | x86-64 / A64 输出 | rc | 说明 |
|---|---|---:|---|
| `"0"` | `0` | 0 | 零 |
| `"-0"` | `0` | 0 | 负零 |
| `"+5"` | `5` | 0 | 正号 |
| `"007"` | `7` | 0 | 前导零 |
| `"12"` / `"-12"` | `12` / `-12` | 0 | 基本值 |
| `"9223372036854775807"` | `9223372036854775807` | 0 | **INT64_MAX** |
| `"-9223372036854775807"` | `-9223372036854775807` | 0 | MIN+1 |
| `"922337203685477580"` | `922337203685477580` | 0 | MAX÷10（前置检查边界） |
| 约 100 位的前导零串 + `"1"` | `1` | 0 | 长串不误判溢出（临时探针，两侧相同） |
| `(-987654).to_str().to_int()` | `-987654` | 0 | 与 I64FMT 往返 |
| `"12abc"`（字面量） | `before\n`（stdout） | 1 | 非法字符 |
| `"12" + "abc"`（运行期） | `before\n` | 1 | 同上，绕过折叠 |
| `"-9223372036854775808"` | （空） | 1 | **INT64_MIN 同拒**（§7.60） |
| `"922337203685477580" + "8"` | （空） | 1 | MAX+1，乘法回绕检查 |
| `""` | （空） | 1 | 一位数字都没有 |
| `"-"` | （空） | 1 | 同上 |
| `"…5807x"`（临时探针） | 先打 MAX，再拒 | 1 | 读过合法前缀后遇非法字符 |

非法输入的 stderr 两侧逐字节相同（57 B，含 RT_EPRINT 补的换行）：

```
quelmara: str.to_int() invalid decimal input (fail-fast)
```

## 4. 验收证据（原始输出）

### 4.1 块 5 主判据：`tests/a64_str2int_test.py`

```
$ python3 tests/a64_str2int_test.py --qlmc /tmp/b5/qlmc_new
[setup] qlmc = /tmp/b5/qlmc_new
[setup] qemu = /usr/bin/qemu-aarch64
== 编译夹具（同一个 qlmc 编两份） ==
  [PASS] 夹具: arm64 编译（RT_STR2INT 已放行） —— rc=0
  [PASS] 夹具: A64 容器 —— e_type=3 e_machine=183 e_entry=0x400078
== legal ==
  [PASS] legal: stdout 逐字节 —— x86 rc=0 86B / qemu rc=0 86B
  [PASS] legal: stderr 逐字节 —— x86 0B / qemu 0B
  [PASS] legal: 退出码一致 —— x86 rc=0 86B / qemu rc=0 86B
  [PASS] legal: stdout 精确值 —— 得到 b'0\n0\n5\n7\n12\n-12\n9223372036854775807\n-9223372036854775807\n922337203685477580\n-987654\nok\n' 期望 …
  [PASS] legal: stderr 精确值 —— 得到 b''
  [PASS] legal: rc 精确值 —— 得到 0 期望 0
== bad-lit ==
  [PASS] bad-lit: stdout 逐字节 —— x86 rc=1 7B / qemu rc=1 7B
  [PASS] bad-lit: stderr 逐字节 —— x86 57B / qemu 57B
  [PASS] bad-lit: 退出码一致 —— x86 rc=1 7B / qemu rc=1 7B
  [PASS] bad-lit: stdout 精确值 —— 得到 b'before\n' 期望 b'before\n'
  [PASS] bad-lit: stderr 精确值 —— 得到 b'quelmara: str.to_int() invalid decimal input (fail-fast)\n'
  [PASS] bad-lit: rc 精确值 —— 得到 1 期望 1
== bad-rt == …（同上 6 项 PASS）
== min == … == overflow == … == empty == … == sign-only == …（各 6 项 PASS）
== 额外判据：调用点在用户函数（非 main）也按需发射 ==
  [PASS] helper: 两目标编译 —— rc x86=0 arm64=0
  [PASS] helper: stdout 逐字节 —— x86=b'123\n-4\n' a64=b'123\n-4\n'
  [PASS] helper: stdout 精确值 —— 得到 b'123\n-4\n' 期望 b'123\n-4\n'
  [PASS] helper: rc 一致 —— x86=0 a64=0
-----------------------------------------------------
48 项通过 / 0 项失败 / 0 项跳过
```

`--no-qemu` 的 CI 层同样可跑（3 项通过 / 0 项失败 / 8 项跳过，只跳过执行对拍）。

### 4.2 既有 A64 判据套件（全部重跑）

| 脚本 | 结果 |
|---|---|
| `tests/a64_str2int_test.py`（**本块新增**） | **48 PASS / 0 FAIL / 0 SKIP** |
| `tests/a64_mem_test.py`（块 3 的 41 项运行时对拍） | 41 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_arch_test.py` | 11 PASS / 0 FAIL |
| `tests/a64_fn_prologue_test.py` | 5 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_elf_container_test.py` | 7 PASS / 0 FAIL |
| `tests/a64_hello_test.py` | 12 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_iface_test.py` | 7 PASS / 0 FAIL |
| `tests/a64_fib_test.py` | 28 PASS / 0 FAIL / 0 SKIP |
| `tests/a64_frame_slot_test.py` | 12 PASS / 0 FAIL / 0 SKIP |

`a64-enc-selftest` / `a64-fn-selftest` / `a64-elf-selftest` 均 rc=0，
产物与基线编译器**逐字节相同**（`fn.bin` 76 B、空 ELF 120 B、enc 日志同文）。

### 4.3 x86-64 零变化（红线）

```
$ bash /tmp/a64b/ab.sh /tmp/b5/qlmc_new b5final
SUMMARY tag=b5final {'same':28,'different':0,'both-reject':0,'rc-mismatch':0,'missing':0}
```

* **冷编不动点**（`/tmp/sub_c.exe` 冷编 -> 自举两轮）：

```
new == self1
self1 == self2
d6e345174b70e03ca998eec50d93daae  /tmp/b5/qlmc_new
d6e345174b70e03ca998eec50d93daae  /tmp/b5/self1
d6e345174b70e03ca998eec50d93daae  /tmp/b5/self2
```

* **注释扰动门禁**：源尾加一行注释后 `/tmp/sub_c.exe` 冷编：

```
d6e345174b70e03ca998eec50d93daae  /tmp/b5/qlmc_new
d6e345174b70e03ca998eec50d93daae  /tmp/b5/qlmc_perturb
PERTURB-IDENTICAL
```

* **A64 / x86 产物零变化**（相对基线源码冷编的编译器；14 个组合全同）：

```
IDENT hello.elf / hello.arm64 / fib.elf / fib.arm64 / collatz.elf /
      collatz.arm64 / s6_vec.elf / s6_vec.arm64 / a64_strcat.elf /
      a64_strcat.arm64 / a64_assert.elf / a64_assert.arm64 /
      a64_eprint.elf / a64_eprint.arm64
```

* 另外 `s75/s76/s77/s78/t28_toint` 的 `{elf, pe}` 产物与基线编译器
  **逐字节相同**（x86 `to_int` 路径零变化）；PE 侧 `t28_toint.qma` 在
  wine 下 rc=0、输出 `to_int ok`。

### 4.4 独立反汇编证据（`build/a64_str2int/str2int.aarch64.elf`）

例程入口 **0x40185c**，16 个调用点（`bl 0x40185c`）全部落在它上面；
失败路径的字符串地址 **0x402059** 正好是 SID_STR2INT_FAIL（长度前缀 56）：

```
  40185c: d2800001  mov  x1, #0x0        ; neg
  401860: d2800002  mov  x2, #0x0        ; acc
  401864: d2800003  mov  x3, #0x0        ; digits
  401868: d2999985  mov  x5, #0xcccc     ; INT64_MAX/10 = 0x0CCCC…CCC
  40186c: f2b99985  movk x5, #0xcccc, lsl #16
  401870: f2d99985  movk x5, #0xcccc, lsl #32
  401874: f2e19985  movk x5, #0xccc,  lsl #48
  401878: d2800146  mov  x6, #0xa        ; 10
  40187c: 387f6804  ldrb w4, [x0, xzr]
  401880: f100b49f  cmp  x4, #0x2d       ; '-'
  401884: 54000081  b.ne 401894
  401888: d2800021  mov  x1, #0x1
  40188c: 91000400  add  x0, x0, #0x1
  401890: 14000004  b    4018a0
  401894: f100ac9f  cmp  x4, #0x2b       ; '+'
  401898: 54000041  b.ne 4018a0
  40189c: 91000400  add  x0, x0, #0x1
  4018a0: 387f6804  ldrb w4, [x0, xzr]    ; .loop
  4018a4: f100009f  cmp  x4, #0x0
  4018a8: 540001e0  b.eq 4018e4           ; .done（NUL）
  4018ac: f100c09f  cmp  x4, #0x30
  4018b0: 5400028b  b.lt 401900           ; .fail
  4018b4: f100e49f  cmp  x4, #0x39
  4018b8: 5400024c  b.gt 401900           ; .fail
  4018bc: eb05005f  cmp  x2, x5            ; acc > MAX/10 ?
  4018c0: 5400020c  b.gt 401900           ; .fail（再乘必溢）
  4018c4: d100c084  sub  x4, x4, #0x30
  4018c8: 9b067c42  mul  x2, x2, x6
  4018cc: 8b040042  add  x2, x2, x4
  4018d0: f100005f  cmp  x2, #0x0
  4018d4: 5400016b  b.lt 401900           ; .fail（回绕成负）
  4018d8: 91000463  add  x3, x3, #0x1
  4018dc: 91000400  add  x0, x0, #0x1
  4018e0: 17fffff0  b    4018a0
  4018e4: f100007f  cmp  x3, #0x0          ; .done
  4018e8: 540000c0  b.eq 401900           ; 一位数字都没有 -> .fail
  4018ec: aa0203e0  mov  x0, x2
  4018f0: f100003f  cmp  x1, #0x0
  4018f4: 54000040  b.eq 4018fc
  4018f8: cb0203e0  neg  x0, x2
  4018fc: d65f03c0  ret
  401900: b0000000  adrp x0, 0x402000     ; .fail
  401904: 91016400  add  x0, x0, #0x59     ; -> 0x402059
  401908: 97ffffa3  bl   0x401794          ; __eprint_str
  40190c: d2800bc8  mov  x8, #0x5e         ; exit_group(94)
  401910: d2800020  mov  x0, #0x1
  401914: d4000001  svc  #0x0
  401918: d65f03c0  ret                     ; 不可达
```

字符串数据实测：`0x402059` 处 `len=56` + `"quelmara: str.to_int()
invalid decimal input (fail-fast)"` + NUL。整段只用 **x0–x6**，没有任何
x19–x28 / sp / x30 的写入。

### 4.5 额外边界探针（两侧逐字节相同）

```
$ ./edge.x86; echo rc=$?          $ qemu-aarch64 ./edge.a64; echo rc=$?
9223372036854775807                9223372036854775807
1                                  1
-1                                 -1
quelmara: str.to_int() …           quelmara: str.to_int() …
rc=1                               rc=1
```

（`"+9223372036854775807"`、约 100 位前导零 + `"1"`、`"-000…0001"`、合法
MAX 后跟非法 `x`：前三项成功、最后一项在已读前缀之后 fail-fast。）

## 5. 未做到 / 边界（如实登记）

1. **f64 解析（`RT_FPARSE`）不做** —— 属块 7；`to_int(f64)` 走的是
   `OP_FTOI`（cvttsd2si 的 A64 版），同样属块 7。本块只做**字符串→整数**。
2. **INT64_MIN 仍被拒**（`"-9223372036854775808"` → rc=1）：这不是 A64
   的缺口，而是 **stage-0 / x86 qlmc 的既有行为**（乘法回绕成负即拒），
   A64 刻意与两侧同口径。要接受 INT64_MIN 必须两侧一起改（07-gaps §7.60）。
3. **`RT_STR2INT` 之外**，`RT_MEMCHR`、`RT_CGT`、`RT_NOWN`、`RT_OOM`、
   `RT_CPUID1ECX`、`RT_SYSCALL`、f64 系、线程/原子/网络等仍未接线；
   `_a64_unsupported_rt` 的清单已按真实放行面更新，未接线例程仍编译期点名。
4. **`docs/06-status.md` 未改** —— 任务 write scope 只含编译器/夹具/脚本/
   报告；该文件的状态表仍写 `RT_STR2INT` 属块 10。本报告与
   `_a64_unsupported_rt` 的新清单是块 5 的权威记录，建议由协调者在合并
   块 5–8 时统一更新状态表，避免多块并行时互相覆盖。
5. **文档门禁有 1 条基线红**：`python3 tools/dev/check_docs.py` 报
   `FINAL-GATE.md:48 命中 PASS 计数 630`。该文件在本分支**未修改**（`git show
   HEAD:FINAL-GATE.md` 的同一行即含该计数），是基线 `3825ac8` 已有的
   红项，不由块 5 引入。块 5 自身新增的文档（本报告）不含被禁的计数格式。
6. **`tests/qlmc_test.py` 全量套件未跑**（12 分钟+，块 5 只动 A64 发射
   路径与诊断文案）：用 x86 A/B 28/28 + `s75–s78/t28` 的 `{elf,pe}` 产物
   逐字节相同 + `a64_mem_test` 41 项兜底；编译器自举 + 冷编不动点已证明
   源码可被自身稳定编译。
7. **磁盘环境事故（已恢复）**：第一次跑 `/tmp/a64b/ab.sh` 时共享 `/tmp`
   （tmpfs）被**其他并行工作的 `wine` 前缀**占满（`/tmp/gwin` 3.7 GB），
   28 个组合全部写成 0 字节并被误计为 both-reject。等对方清理出 3.7 GB
   后原命令重跑，得到真实结果 **28/28 same**（本报告 §4.3 只引用重跑结果）。
   这不是编译器问题，但复现时若见"全 both-reject"应先 `df -h /tmp`。
8. **`tools/dev/run_a64_gates.sh` 尚未加一行接线**：新的
   `tests/a64_str2int_test.py` 已独立可跑，但该总门禁脚本不在块 5 的
   write scope 内（多块并行时改它容易互相覆盖）。建议协调者在合并
   块 5–8 时把 `run_log … tests/a64_str2int_test.py --qlmc …` 加进
   "A64 运行库"那一组，与 `a64_mem_test.py` 并列。

## 6. 复现命令

```bash
cd /root/Quelmara/wt-a64b5
# 冷编编译器
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b5/qlmc_new
chmod +x /tmp/b5/qlmc_new

# 块 5 主判据（48 项）
python3 tests/a64_str2int_test.py --qlmc /tmp/b5/qlmc_new

# 既有 A64 套件
python3 tests/a64_mem_test.py    --qlmc /tmp/b5/qlmc_new
for t in a64_arch_test a64_fn_prologue_test a64_elf_container_test \
         a64_hello_test a64_iface_test a64_fib_test a64_frame_slot_test; do
  python3 tests/$t.py --qlmc /tmp/b5/qlmc_new
done

# x86-64 A/B（28 组合）
bash /tmp/a64b/ab.sh /tmp/b5/qlmc_new b5final

# 冷编不动点
/tmp/b5/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b5/self1
/tmp/b5/self1    build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/b5/self2
cmp /tmp/b5/qlmc_new /tmp/b5/self1 && cmp /tmp/b5/self1 /tmp/b5/self2

# 注释扰动
cp bootstrap/qlmc/qlmc.qma /tmp/b5/qlmc_perturb.qma
printf '\n// comment\n' >> /tmp/b5/qlmc_perturb.qma
/tmp/sub_c.exe build /tmp/b5/qlmc_perturb.qma --target elf -o /tmp/b5/qlmc_perturb
cmp /tmp/b5/qlmc_new /tmp/b5/qlmc_perturb
```

## 7. 提交

| 提交 | 内容 |
|---|---|
| `aee0966` | 块 5：`_a64_gen_str_to_int_a64` + 白名单/反查闸/按需发射 + 夹具 + 测试脚本 |
| （本报告提交） | `docs/reports/A64-BLOCK5-REPORT.md` + 诊断文案按数值顺序整理 |

`VERSION` 保持 `5.56.0`；未 push；未修改其他工作树。
