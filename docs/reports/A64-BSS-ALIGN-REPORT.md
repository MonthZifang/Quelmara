# A64-BSS-ALIGN-REPORT —— A64 `.bss` 非 8 对齐时 `static_word`/原子的自然对齐缺陷

- 任务：`task-105`；目标锚 goal-418dd742「所有 bug/漏洞/缺陷全部修复」+ 三端正确性。
- 来源：`task-100`（docs/reports/B9-ALIGN-REPORT.md §5.2/§7.2）在修 x86-64 ELF `.bss`
  split-lock 时发现的 A64 侧潜在正确性缺口。
- 分支：`a64bss`，基于 master `65f4791c`（开工点 `cbec09be`，合入前 rebase 到
  `65f4791c`；两次口径下探针布局与结论一致）；改动只在
  `bootstrap/qlmc/qlmc.qma`（1 处条件 + 1 个新 helper）、新增夹具/测试、本报告、
  `docs/07-gaps.md §7.82`。**不改 VERSION、不改 x86/PE 分支。**
- 机器：Intel Xeon D-1581 @1.80GHz，24 逻辑核；Linux 7.0.0-44；wine 10.0；
  `qemu-aarch64 10.2.1`；Python 3.14.4。

## 0. 结论（先看这里）

| 项 | 结果 | 证据 |
|---|---|---|
| 风险是否真实存在 | **是，已实测确认**：只用 `static_word(i)` + 原子、零堆分配的 A64 程序，`.bss` 起点 = `0xc4d`（mod 8 = 5）→ `ldaxr` 非对齐 → qemu **SIGBUS**（rc=135） | §2.2、§2.3 |
| 修复 | A64 ELF `.bss` 的 8 字节对齐判据从「只 `RT_ALLOC`」扩到「`RT_ALLOC` **或**任一原子原语（`RT_AADD`/`RT_ACAS`/`RT_MEMXCHG`）被用户函数引用」 | §3 |
| 探针 A/B | 修前 SIGBUS、stdout 空；修后 qemu rc=0、13 行 stdout 与 x86 逐字节相同 | §4.1 |
| A64 执行级全量扫描 | **428** 夹具：修后 **DIFF=0 / TIMEOUT=0 / EXEC_ERR=0**；修前唯一 DIFF 就是本探针（`rc 0 vs -7`），其余 427 条状态逐条相同 | §4.2 |
| A64 产物爆炸半径 | **只有本探针变**：`p_memsz 0x1095→0x1098` + 3 个 `ADD` 立即数随 `.bss` +3 平移；**文件长度不变**；其余 427 条 A64 产物逐字节相同 | §4.3 |
| x86-64 红线 | `--target elf` **0/428 变**（347 个两侧可编，逐字节相同）；PE 分支源码路径未动 | §4.4 |
| 自举不动点 | ELF `q1==q2==q3` = `6589fadb…`；PE `q1==q2==q3` = `e844c5d3…` | §4.5 |
| 回归门禁 | a64_atomic 29/0、a64_xchg 32/0/1SKIP、a64_arch 12/0、a64_elf_container 7/0；check_cases 105≤108、check_static_words/check_docs PASS | §4.6 |
| 新门禁 | `tests/a64_bss_align_test.py` 36 通过 / 0 失败（含"伪造旧布局必须判红"的判据自检 4/4） | §4.7 |
| 未覆盖边界 | 纯 `static_word` + `mem_load64/mem_store64`（无原子）仍可能非 8 对齐（AArch64 允许非对齐 LDR/STR，实测 qemu 正常）；真机未测；未来新增不经过 RT 表的 8 字节 bss 操作需扩判据 | §5 |

**一句话**：A64 ELF 的 `.bss` 起点 = 代码+rdata 长度，没有对齐保证；原子原语的
操作数可以来自 `static_word(i)`（`&bss[32] + i*8`），而 `ldaxr/stlxr` 要求自然对齐。
"只用静态字 + 原子、不做堆分配"的合法程序因此能拿到非 8 对齐的 `.bss`，
qemu/真机直接 SIGBUS。判据扩到"任何原子原语被用户函数引用"即可修掉，且
**不改变任何既有 A64 产物**。

## 1. 口径与冻结对象

| 项 | 值 |
|---|---|
| 基线源码 | master `65f4791c`（含 task-96/100/101/103/printclob 的合入） |
| 基线编译器（PE，官方构建口径） | `/tmp/a64bss/qbase2.exe` md5 `f109342a…`（1,784,832 B），用 `build/qlmc.exe`（md5 `1b79c086…`）冷编基线源码得到 |
| 候选编译器（PE，本补丁） | `/tmp/a64bss/qnew2.exe` md5 `e844c5d3…`（1,785,344 B），用 `qbase2.exe` 冷编 |
| 候选编译器（ELF 口径，**只用于产物批量扫描**） | `/tmp/a64bss/qnew2.elf` md5 `6589fadb…`（1,816,379 B）；基线 ELF `qbase2.elf` md5 `d84f92df…`（1,816,139 B） |
| ELF 口径可信度 | 同一份源码、同一驱动分别编 `--target elf`/`--target win` 的 qlmc，**显式 target** 下产物逐字节相同（抽检 12 个夹具：7 个两侧可编 → 7/7 同；5 个两侧同拒）。批量 A/B 用 ELF 编译器，执行级判据用官方 PE + wine 扫的 `a64_exec_sweep` |
| 探针 | `tests/a64_bss_align.qma`（新增） |
| 夹具门禁 | `tests/a64_bss_align_test.py`（新增） |
| 原始产物/日志 | `/tmp/a64bss/`、`/tmp/a64bss/fx/`、`/tmp/a64bss/sweep{base,new}.json` |

复现命令：

```bash
# 1) 探针：修前/修后各编一份 A64
wine /tmp/a64bss/qbase.exe build tests/a64_bss_align.qma -o base.elf --target arm64
wine /tmp/a64bss/qnew.exe  build tests/a64_bss_align.qma -o new.elf  --target arm64

# 2) 结构证据
aarch64-linux-gnu-readelf -l base.elf      # FileSiz 0xc4d / MemSiz 0x1095
aarch64-linux-gnu-readelf -l new.elf       # FileSiz 0xc4d / MemSiz 0x1098

# 3) 执行证据
qemu-aarch64 base.elf      # SIGBUS（rc=135）
qemu-aarch64 new.elf       # 13 行，rc=0

# 4) 全量执行级扫描（官方工具）
python3 tools/dev/a64_exec_sweep.py --qlmc /tmp/a64bss/qnew.exe --jobs 6
```

## 2. 风险确认：最小探针 + qemu 实测

### 2.1 为什么探针必须"什么都不做"

A64 ELF 的 `.bss` 布局（`bootstrap/qlmc/qlmc.qma` 的 `BSS_SIZE` 注释）：

```text
[bss+0]  堆游标      [bss+8]  自旋锁
[bss+16] 堆基址      [bss+24] 堆上限
[bss+32..] static_word(0..127)     [bss+1056..] 时钟校准区
[bss+1080] argc      [bss+1088] argv
```

`.bss` 起点 = `rdata_rva + len(rdata)` = `0x78 + 代码长度 + 只读数据长度`，
**没有页对齐、也没有 8 字节对齐**（单 PT_LOAD 布局，见 `build_elf` 注释）。
修复前编译器只在"程序真正引用 `RT_ALLOC`"时才 `align_up(real_bss, 8)`；
所以反例必须满足三个条件（`tests/a64_bss_align.qma` 按此构造）：

1. 用 `static_word(i)`（槽地址 = `&bss[32] + i*8`，对齐性完全继承 `.bss` 起点）；
2. 把槽地址喂给原子原语（A64 的 `atomic_add`/`atomic_cas`/`mem_xchg` 全部是
   `ldaxr/stlxr` 重试循环）；
3. **一个字节的堆分配都不做**（无 `mem_alloc` / `vec` / `to_str` / 字符串拼接）——
   一旦做了，`RT_ALLOC` 就会把 `.bss` 对齐到 8，反例就失效。

夹具还压了 1000 次原子加（LL/SC 重试循环），并在两个槽上分别做 add/cas/xchg。

### 2.2 `.bss` 起点 / `static_word` 槽地址 mod 8（实测）

`tests/a64_bss_align.qma` 的编译期布局（`readelf -l`）：

| 编译器 | `p_filesz`（文件尾） | `p_memsz` | `.bss` 起点 | `static_word(120)` | mod 8 |
|---|---:|---:|---|---|---:|
| 修前 `qbase2` | `0xc4d` = 3149 | `0x1095` = 4245 | `0x400c4d` | `0x40102d` | **5** |
| 修后 `qnew2` | `0xc4d` = 3149 | `0x1098` = 4248 | `0x400c50` | `0x401030` | **0** |

修后的 3 字节 pad 落在 `filesz..memsz` 的零填充区：`build_elf` 的
`p_memsz = total + bss_size` 里，`bss_size` 已由
`bss_sz + real_bss - rdata_rva - len(rdata)` 自动算进这段 pad（`_compile_all` 既有表达式），
所以**文件字节数不变**，只有 `p_memsz` 变大。

指令层证据（`aarch64-linux-gnu-objdump -D` / 手工解码，代码从 `0x400078` 起）：

| 偏移 | 修前 | 修后 | 含义 |
|---|---|---|---|
| `0x68`（phdr `p_memsz`） | `0x1095` | `0x1098` | `.bss` 起点 +3 |
| `0x78/0x7c` | `adrp x16,#0x401000; add x16,x16,#0x85` | `…,#0x88` | 入口写 argc/argv（`bss+1080`，普通 STR） |
| `0x188/0x18c` | `adrp x9,#0x400000; add x9,x9,#0xc6d` | `…,#0xc70` | `static_word(120)` 的 `OP_BSSADDR`（`bss+32`） |
| `0x1a0/0x1a4` | `adrp x9,#0x400000; add x9,x9,#0xc6d` | `…,#0xc70` | `static_word(121)` 的 `OP_BSSADDR`（`bss+32`） |

（3 个变化字节都在 `ADD` 的 imm12 里；指令条数、函数布局、文件长度都不变。）

### 2.3 qemu 结果：SIGBUS（不是静默错值）

```text
$ qemu-aarch64 base.elf ; echo rc=$?
qemu: uncaught target signal 7 (Bus error) - core dumped
rc=135                     # shell 口径；Python subprocess 口径 returncode=-7
# stdout: 空（一条都没打）

$ qemu-aarch64 new.elf ; echo rc=$?
100  105  105  100  100  7  7  7  0  42  42  0  1000
rc=0
```

结论：**qemu-aarch64 与 AArch64 架构规则一致**（非对齐 `ldaxr` = alignment fault），
不是"qemu 容忍、真机才崩"，也不是静默错值。x86-64 侧同一份源码输出 13 行、rc=0。

### 2.4 为什么 x86-64 没有症状

x86-64 的 `lock xadd`/`lock cmpxchg`/`xchg` **容忍非对齐**（只有跨 64B 行的
locked RMW 才有 split-lock 性能悬崖，那是 task-100 修的另一个问题）。
所以同一份源码在 `--target elf` 上一直正确 —— 这也是该缺陷能活到今天的原因：
两边"看起来都正常"，A64 只有在"零堆分配 + static_word + 原子"这个组合下才暴露。

## 3. 修法

`bootstrap/qlmc/qlmc.qma` 新增判据函数（放在 `_a64_rt_used` 之后）：

```quellmara
fn _a64_bss_needs_align8(arb: int, nfunc: int) -> int {
    if _a64_rt_used(arb, nfunc, RT_ALLOC) == 1 { return 1 }
    if _a64_rt_used(arb, nfunc, RT_AADD) == 1 { return 1 }
    if _a64_rt_used(arb, nfunc, RT_ACAS) == 1 { return 1 }
    if _a64_rt_used(arb, nfunc, RT_MEMXCHG) == 1 { return 1 }
    return 0
}
```

ELF 布局分支（`_compile_all`，原来只有 `RT_ALLOC` 一条）：

```text
if _cur_arch() == ARCH_A64 {
    if _a64_bss_needs_align8(arb, nfunc) == 1 {
        real_bss = _align_up(rdata_rva + len(rdata), 8)
    }
} else {
    ... x86 的 split-lock 跨行判据（task-100，未动）
}
```

要点：

- **只认用户函数**的 fix 表（`_a64_rt_used` 同口径）。A64 产物里夹着一批
  x86 共享运行库的**死字节**，它们的 `RT_ALLOC` 引用不能把每个程序都补 pad。
- 判据 4 选"原子原语"而不是"static_word 被引用"：正确性风险只发生在
  `ldaxr/stlxr` 上（普通 LDR/STR 容忍非对齐）；原子原语的实参可以是
  `args()` 区或 static_word 槽，两者都在 `.bss`，所以"原子被引用"是充分条件。
- **x86 与 PE 分支一字未动**；A64 的 `static_word` 槽对齐由 `.bss` 起点保证
  （`STATICW_BSS_OFF=32`、`i*8`）。

### 3.1 被否决的方案与理由

| 方案 | 为什么不选 |
|---|---|
| **A64 ELF 一律 `align_up(8)`** | 能修，但把**所有** `p_filesz % 8 != 0` 的 A64 产物 `p_memsz` 都改掉（本机 428 个夹具里约 7/8），违反"用不到的产物一个字节都不变"的既有纪律；收益为 0 |
| 只对 `static_word` 被引用时对齐 | 纯静态字 + 普通读写（无原子）本来就不需要 8 对齐（AArch64 允许非对齐 LDR/STR，实测 `t190_qlmc_intcall` 在 qemu 上正常）；为它改产物没有正确性收益 |
| 运行时改入口代码把 `.bss` 搬正 | 需要重定位所有 `ADRP+ADD` 常数，爆炸半径远大于 3 字节 pad；且 PIE 下多一层启动期修正 |

## 4. 验证

### 4.1 探针 A/B

| 口径 | 修前 `qbase2` | 修后 `qnew2` |
|---|---|---|
| x86-64 ELF stdout | 13 行 golden | 13 行 golden（同一产物逐字节相同） |
| A64 qemu stdout | **空** | 13 行，与 x86 逐字节相同 |
| A64 qemu rc | **135（SIGBUS）** | 0 |
| A64 `.bss` 起点 | `0x400c4d`（mod 8 = 5） | `0x400c50`（mod 8 = 0） |
| A64 `static_word(120)` | `0x40102d`（mod 8 = 5） | `0x401030`（mod 8 = 0） |
| A64 `p_memsz` | `0x1095` | `0x1098` |

### 4.2 A64 执行级全量扫描（`a64_exec_sweep`，官方工具）

同一份 master 源码，分别用 `qbase.exe` / `qnew.exe` 扫 `tests/*.qma` +
`tests/selfhost/*.qma` + `examples/*.qma`（428 个夹具，含本任务新增的探针；
`-j6`，各 ~51 s）：

| 状态 | 修前 `qbase.exe` | 修后 `qnew.exe` |
|---|---:|---:|
| `SAME` | 245 | **246** |
| `SAME_TS` | 0 | 0 |
| `DIFF` | **1** | **0** |
| `ENV_DIFF` | 2 | 2 |
| `A64_REJECT` | 98 | 98 |
| `SKIP_BOTH` | 81 | 81 |
| `SKIP_TIMEOUT` | 1 | 1 |
| `TIMEOUT` / `EXEC_ERR` | 0 / 0 | 0 / 0 |
| 合计 | 428 | 428 |
| 退出码 | **1**（有 DIFF） | **0** |

逐条对比两份 JSON：**唯一状态变化**是
`tests/a64_bss_align.qma` 从 `DIFF`（`rc 0 vs -7`）→ `SAME`；其余 427 条状态
**逐条相同**（`ENV_DIFF` 仍是 `examples/hello.qma` 的 `cores()` 与
`s50_syscall.qma` 的裸 syscall，均与本改动无关）。没有新增 `A64_REJECT`
（原子/分配例程的可用面没有变化）。

### 4.3 A64 产物变化清单（逐条）

批量 A/B：428 个源文件 × `--target arm64`，`qbase2.elf` vs `qnew2.elf`，
两侧可编 249 条：

| 夹具 | 变化 | 细节 |
|---|---|---|
| `tests/a64_bss_align.qma`（新增探针） | **变**（唯一一条） | 文件长度 3149 不变；`p_memsz 4245→4248`（+3 pad）；4 个字节变化：phdr `p_memsz`（`0x68`）+ 3 个 `ADD` imm12（`0x7d`/`0x18d`/`0x1a5`，`.bss` +3 平移） |
| 其余 248 条可编夹具 | **逐字节相同** | 包括 `a64_atomic` / `a64_xchg`（它们本来就因 `mem_alloc` 走 `RT_ALLOC` 分支，`.bss` 早已 8 对齐）与 `t190_qlmc_intcall`（static_word 无原子，保持非对齐且合法） |

这符合预期：**只有"static_word/原子 + 无堆分配"的产物才需要补 pad**。

### 4.4 x86-64 / PE 红线

| 口径 | 结果 |
|---|---|
| `--target elf`（x86-64）428 个源文件 | 347 个两侧可编 → **0 变**（逐字节相同） |
| PE 分支源码路径 | `tgt == 1` 才进 `.bss` 对齐分支；`build_pe` 的 `SECT_ALIGN=0x1000` 与本次改动无交集，`pe_bss != real_bss` 断言仍成立（自举链已过） |
| x86-64 split-lock 防护（task-100） | 未动：`else` 分支的 `(real_bss + 8) % 64 > 56` 判据保持原样 |

### 4.5 自举不动点

| 口径 | q1 | q2 | q3 | 结论 |
|---|---|---|---|---|
| ELF | `6589fadb…` | `6589fadb…` | `6589fadb…` | **q1 == q2 == q3** |
| PE | `e844c5d3…` | `e844c5d3…` | `e844c5d3…` | **q1 == q2 == q3** |

（q1 = 基线编译器编补丁源码；q2 = q1 编自己；q3 = q2 编自己。）

### 4.6 回归门禁

| 门禁 | 结果 |
|---|---|
| `tests/a64_atomic_test.py` | **29 通过 / 0 失败 / 0 跳过**（含 1000 次原子/负向/fail-fast/按需发射/非法实参） |
| `tests/a64_xchg_test.py` | **32 通过 / 0 失败 / 1 跳过**（跳过 = 未给 `--baseline`） |
| `tests/a64_arch_test.py` | **12 通过 / 0 失败** |
| `tests/a64_elf_container_test.py` | **7 通过 / 0 失败** |
| `tools/dev/check_cases.py --strict --max-gap 108` | **105 ≤ 108**（新增夹具贡献 1 个"已引用未差分"缺口） |
| `tools/dev/check_static_words.py` | PASS（未新增槽位） |
| `tools/dev/check_docs.py` | PASS（无过期断言 / 索引完整 / 版本号同源） |
| `tests/qlmc_test.py` / `tests/elf_diff.py`（全量） | 本任务**未跑**：x86-64 产物 0/428 变、编译器 x86 分支未改，属"产物不变"类；由集成收口的 gate_all 统一跑（见 §5.4） |

### 4.7 新门禁：`tests/a64_bss_align_test.py`

| # | 判据 | 结果 |
|---|---|---|
| 1 | x86-64 ELF rc=0、stdout 精确等于 13 行 golden | PASS |
| 2 | A64 + qemu stdout 与 x86 逐字节相同、rc=0（缺 qemu → SKIP） | PASS |
| 3 | A64 容器：`e_machine=183` / `ET_DYN` / 单 PT_LOAD / `p_align=0x4000` / `p_filesz==文件长度` | PASS |
| 4 | `.bss` 起点 8 对齐：`filesz%8 != 0`（探针锐度）+ `p_memsz % 8 == 0` + pad 恰为 `(-filesz)&7` + `static_word(120)` 绝对地址 `%8==0` | PASS |
| 5 | 产物纪律：纯 `print("hi")` 程序 A64 产物**不补 pad**、`LDAXR=0` | PASS |
| 6 | 夹具 A64 产物 `LDAXR >= 3`（aadd/acas/xchg 各一条，不含 alloc 锁） | PASS |
| 7 | 多 residue 变体：`main` 开头插 `print("x"*k)`（k=0..7）→ **8/8 变体** `filesz%8 != 0`，每个都 `.bss` 对齐且 qemu 输出与 x86 相同 | PASS |
| 8 | `--self-test`：伪造"旧布局（不补 pad）/补错 pad"必须判红，`filesz` 天然对齐不误报 | 4/4 PASS |

修前编译器跑同一脚本：判据 4/2 与变体全部 **FAIL**（打印 qemu 的
`uncaught target signal 7 (Bus error)`），证明门禁不是恒真式。

## 5. 未覆盖边界 / 未做

1. **判据只看"用户函数有没有引用 RT"**。将来若新增不经过 RT 表的 8 字节 bss
   操作（例如新原子原语直接内联机器码），或把 `static_word` 直接喂给内联
   `ldaxr`，需要同步扩 `_a64_bss_needs_align8()`。静态字槽自身的 8 对齐已由
   `.bss` 起点保证（`STATICW_BSS_OFF=32`、`i*8`）。
2. **纯 `static_word` + `mem_load64/mem_store64`（无原子）仍可能非 8 对齐**：
   AArch64 对 Normal memory 的非对齐 LDR/STR 合法（`t190_qlmc_intcall` 的 A64
   产物 `.bss` mod 8 = 7，在 qemu 上 SAME），x86 同样容忍。若以后要求"静态字
   槽一律 8 对齐"（例如为了跨缓存行性能），那是独立的产品决策，会改一批 A64 产物。
3. **真机未测**：只有 qemu-aarch64 10.2.1（AArch64 架构对齐规则同一套）。
   非对齐 `ldaxr` 在真机上同样是 alignment fault，但不能替代硬件实测；
   本轮没有 ARM 板卡。
4. **未跑全量 `qlmc_test` / `elf_diff`**：x86-64 产物 0/428 变、PE 分支未动，
   这两个门禁的输入产物集合不变；集成收口会用 `gate_all` 统一跑（本任务只对
   A64 侧负责，且已用 428 条执行级扫描覆盖）。
5. **性能**：本改动只影响编译期布局（`_align_up` 一次），不新增运行期指令；
   pad 落在零填充区，不需要运行期初始化。没有做性能 A/B（无预期收益/回退）。
6. **未改 VERSION / CHANGELOG**：按仓库分工由最终发布收口统一更新；
   本报告与 `docs/07-gaps.md §7.82` 是唯一记录。

## 6. 建议

1. 本修复与 task-100 的 x86 split-lock 防护是同一处布局问题的两面，建议一起
   留在 master（两者互不依赖，但都建立在"`.bss` 起点无对齐保证"这个事实上）。
2. 把 `tests/a64_bss_align_test.py` 挂进 `tools/dev/run_a64_gates.sh` 的清单
   （本任务写域不含该脚本，故未改）：它是目前唯一会在"零堆分配 + static_word +
   原子"组合上判红的门禁。
3. 若将来把 A64 的 `static_word` 槽对外承诺 8 对齐，建议直接改成
   "A64 ELF 一律 8 对齐"并重跑本报告的 §4.2/§4.3 口径 —— 那时产物变化清单
   会从 1 条扩到约 7/8 条，需要一次正式的产物红线评审。
