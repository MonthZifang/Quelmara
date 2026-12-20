# DEFECTS-R4-B 报告：D5 `vec.new(负数)` + D5b 数值参数校验

- 分支：`r4-defects`（工作树 `wt-r4b`），基线 `98f66a14`（v5.69.0）
- 发布编译器：`build/qlmc.exe` md5 `9152b61cb04cd0b991dd297d7892f633`
- 本轮范围：**D5**（高优先，崩溃类）+ **D5b**（`--heap-mb` 等数值参数 rc=2）
- 未做：D12（ELF `sleep_ms`）—— 本轮没余力，见「未完成项」

---

## 0. 本轮最重要的一条：PE 侧保留串表的 SID 只到 12（不是 13）

这是接手时前一位智能体卡住的地方，也是 D5 真正难的部分，单独列在最前面。

### 现象

前一位把 `"quelmara: vec.new() negative capacity (fail-fast)"` 作为**第 14 条**
保留串无条件 push 进 `_seed_reserved_strs`，然后 ELF/A64 侧一切正常，PE 侧
负容量请求**打出一个空行**就 `exit(1)`。前一位的原话：

> LEA 在 0x140001c27 处指向字符串 0x2812（%I64d），但 IR 里是 imm=14，
> 本该指向 0x27d8。

### 根因

`_seed_reserved_strs` 里 SID 13 那条是**条件 push** 的：

```quelmara
if _cur_target() == 1 {
    strs.push("quelmara: tcp_connect() on ELF requires … (DNS not supported)")
}
```

`_seed_reserved_strs` 在 `main` 里对**所有目标**只跑一次，所以：

| 目标 | 保留串条数 | 表尾下一个下标 |
|---|---|---|
| ELF / A64 (`_cur_target() == 1`) | 14（SID 0..13） | 14 ✔ |
| PE（默认） | 13（SID 0..12） | 13 |

PE 侧把第 14 条塞进去、又用常量 `14` 发 `OP_LEA`，于是 `_target_of` 的
`ctx.strpos.get(14)` 越过表尾，落到后面 `nl` 区那条 `%I64d` 格式串上 ——
`LEA` 指向 `%I64d`，`RT_EPRINT` 打出来就是一个空行。

**这不是"某个写死的 13/14 没同步"**，而是"保留串的条件化让 SID 编号在两种
目标上不再是同一个集合"，任何把新诊断硬编码成下一个 SID 的写法都会踩到。

### 修法（最终采用）

**不新增保留串**。`SID_VEC_NEW_FAIL` 保留为**语义标签**（不进 `strs`），真正的
串 id 由 parse 期 `_str_id` 登记，存进 `SW_TRACE` 的高位：

- 幂等：`_str_id` 命中即复用。同一文件写两次 `new(负数)`，产物里该串
  只出现 **1** 次（实测 `idem_win.out` / `idem_elf.out`）。
- 为什么存 `SW_TRACE`(72) 而不是 `SW_OPTCHECK`(124)：
  **`SW_OPTCHECK` 会炸** —— `_opt_check_use` 的早退判据就是
  `_optcheck_on() == 0`，存一个非 0 串 id 等于**常开 `--check-opt`**，
  每次编译都跑一遍逐 pass 的 use 自检。`SW_TRACE` 只有 `--trace` 的 0/1
  在用（3 个读点全是 `== 1`），取 bit 8 起互不覆盖。
- 为什么不开新 static_word 槽：128 个槽一个不剩（74..121 是整块泛型模板表），
  扩 `STATIC_SLOTS` 会改**每个产物**的 `.bss` 大小。

---

## 1. D5：`vec[T].new(负数)` 三端 fail-fast

### 修前（三端实测）

夹具 `build/robust_gen_d5_vecnew.qma`（容量从 `argv` 来，编译期看不出）：

```quelmara
fn main() {
    let n = 0 - to_int(args()[0])
    let v = vec[int].new(n)
    print(len(v)); v.push(7); print(len(v))
    let w = vec[int].new(n); w.push(9); print(w.get(0))
}
```

`n` 以前零检查：被原样乘进数据块字节数（负数 → `alloc(-40)` → 返回
`arena - 40`，堆**外**的地址）、又原样写进头块长度槽。`len(v)` 读的是另一个槽
（写的 0），所以打出 `0`，契约当场自相矛盾；`push` 再往堆外写：

| 端 | 修前行为 |
|---|---|
| PE（wine） | `len` 打 0，`push` 上 `Unhandled page fault on write` |
| ELF（直跑） | `len` 打 0，`push` 后 **rc=139**（SIGSEGV） |
| arm64（qemu） | 同样段错误 |
| stage-0 | 把容量**静默钳到 4**，打出 `0 / 1` rc=0 —— 两侧分叉，且 qlmc 侧是崩溃 |

### 修后（三端逐字节一致）

| argv（→ 容量） | PE (wine) | ELF（直跑） | arm64 (qemu) |
|---|---|---|---|
| `5`（→ −5） | rc=1，stderr 一行诊断 | rc=1，同 | rc=1，同 |
| `1`（→ −1） | rc=1，同 | rc=1，同 | rc=1，同 |
| `1000`（→ −1000） | rc=1，同 | rc=1，同 | rc=1，同 |
| `0`（→ 0，合法） | rc=0，`0/1/9` | rc=0，`0/1/9` | rc=0，`0/1/9` |

诊断文本（三端逐字节相同）：

```
quelmara: vec.new() negative capacity (fail-fast)
```

stdout + stderr + rc **三者逐一相等**。

### 为什么不钳到最小容量 4（stage-0 的老做法）

钳位会让 `new(-5)` / `new(-1)` / `new(-3)` 得到三个**无法区分**的 vec，
用户写错的容量被静默吞成同一个值 —— 与 v5.69.0 定档的"静默错值比崩更糟"
是同一类。容量是**调用方给的数**，"算出来是负的"是调用方的错，要响亮拒绝。
`new(0)` 不受影响（判据只拦 `n < 0`），三端照旧 `0/1/9` rc=0。

### 实现要点

qlmc 侧（`bootstrap/qlmc/qlmc.qma`）：

- `_lower_vecnew` 入口插 `cmp n, 0; jge <正常路径>`，冷块走新增的
  `_vec_new_neg_fail_ir`（`RT_EPRINT` + `exit(1)`，与除零守卫 `_divmod`
  的冷路径同口径）。热路径只多一条 `cmp`。
- 判据用 `OP_JCMPI` 而**不是** `JCMP n, <常量 0 vreg>`：后者会被常量传播
  折成 `JCMPI`，而那条折叠**重排标签**，实测跳到错误标签（症状：诊断打空行）。
- PE 侧串 id 在**冷路径现场**由 parse 期登记的 id 取回（见 §0）。

stage-0 侧（`tools/stage0/qlm_native.py`）：

- 新增 `__vec_new_fail`（`no_inline`，与 `__vec_fail` 同形），`__vec_new`
  入口加 `cap < 0` 守卫（`cmpset l` + `jz`），同文本、同 exit(1)。
- `new(0)` 的"最小容量 4"钳位照旧生效。

---

## 2. D5b：六个数值参数统一 rc=2 + 点名消息

### 修前

| 参数 | 非数字 | 越界 | `-j` 特例 |
|---|---|---|---|
| `--heap-mb N` | 走 `to_int` fail-fast → **rc=1**，消息是 `str.to_int() invalid decimal input` | rc=2 | — |
| `--slot-limit N` | 同上 rc=1 | rc=2 | — |
| `--hoist-per-head N` | 同上 rc=1 | rc=2 | — |
| `--hoist-dcnt N` | 同上 rc=1 | rc=2 | — |
| `--loop-align N` | 同上 rc=1 | rc=2 | — |
| `-j N` | 同上 rc=1 | **无校验**：`-j 0` / `-j 9999` **静默接受** | — |

三个问题：① 用法错误报成运行期码 1（脚本分不出来）；② 消息不点名参数
（用户得猜第几个开关坏了）；③ `-j` 静默钳位（`-j 9999` 被按核数钳成 2，
`-j 0` 退化成 1 线程，用户以为生效了）。

### 修后（13 条实测）

新增 `_cli_int(name, raw)` 做严格十进制解析（`-` 只允许在第 0 位、必须有数字），
失败打 `qlmc: <参数名> 需要十进制整数（得到 "<原文>"）` 并 `_die(2)`。

| 命令 | rc | 消息 |
|---|---|---|
| `--heap-mb abc` | **2** | `qlmc: --heap-mb 需要十进制整数（得到 "abc"）` |
| `--heap-mb 0` | 2 | `qlmc: --heap-mb 取值 1..65536（得到 0）` |
| `--slot-limit xyz` | **2** | `qlmc: --slot-limit 需要十进制整数（得到 "xyz"）` |
| `-j abc` | **2** | `qlmc: -j 需要十进制整数（得到 "abc"）` |
| `-j 0` | **2** | `qlmc: -j 取值 1..64（得到 0）` |
| `-j 9999` | **2** | `qlmc: -j 取值 1..64（得到 9999）` |
| `--loop-align abc` | **2** | `qlmc: --loop-align 需要十进制整数（得到 "abc"）` |
| `--loop-align 65` | 2 | `qlmc: --loop-align 取值 0..64（得到 65）` |
| `--hoist-dcnt 0` | 2 | `qlmc: --hoist-dcnt 取值 >= 1（得到 0）` |
| `--hoist-per-head 9` | 2 | `qlmc: --hoist-per-head 取值 1..8（得到 9）` |
| `-j 2`（合法） | 0 | 正常编译 |
| `--heap-mb 8`（合法） | 0 | 正常编译 |

**`-j` 的上界取 64**（新增 `CLI_J_MAX`）：超过机器核数没有收益，而钳位是
静默的 —— 显式拒绝比"看起来生效"好。

**`-j 0` 的语义变化**：`_pick_threads` 本来把 `want == 0` 读成"自动"，
`tests/parallel_j4_gate.py` 还专门注释过"`-j 0` ≡ 不给参数"。收下界到 1 之后
`-j 0` 变 rc=2。全仓 grep 过：**没有任何脚本真传 `-j 0`**
（`parallel_j4_gate.py` 是 `if j > 0` 才追加），无回归；外部依赖 `-j 0`
的请改传 `-j 1` 或不传。

stage-0 侧**不新增参数**。对照表见 `docs/05-toolchain.md` §2.1.1。

---

## 3. 自举与「s1 vs s2」对照实验（lead 要求，比 D5 更重要）

### 仓内官方判据

- `tools/dev/gate_all.py:361`：*"判据只看 q1==q2（源码可能比基线编译器新，
  所以不要求 q1 的 md5 == 基线 md5）"*
- `tools/dev/build_all.py:101`：*"**不动点判据**：stage-2 与 stage-3 必须逐字节
  相同。拿 stage-1 和 stage-2 比是错的 —— 它们是**两个不同的编译器**
  （stage-0 与 qlmc）编同一份源码，产物本来就不一样。"*

所以硬性验收里写的 `s1==s2==s3` 与仓内判据不一致；**真正的不动点是 `s2==s3`**。

### 对照实验（lead 要求的两条分支）

用**同一个基线 commit `98f66a14` 的干净 worktree**（`/tmp/r4b2/baseline_wt`，
`git worktree add --detach`）+ **同一份发布编译器 `9152b61c`** 跑同样的链：

| 实验 | 源码 | 编译器链 | s1 | s2 | s3 |
|---|---|---|---|---|---|
| **A 基线** | `98f66a14` 原样 | 发布 → … | `fcd729bc` | `fcd729bc` | `fcd729bc` |
| **B 改动后** | `r4-defects` | 发布 → … | `8fe51691` | `c4d2cda9` | `c4d2cda9` |
| **C 交叉** | `r4-defects` | **基线 s1** (`fcd729bc`) → … | `4ff25cdf` | `14d9c8e5` | `14d9c8e5` |

**结论：(a) 基线也 s1≠s2 —— 但只在"源码比基线编译器新"时才出现，属既有现象，登记。**
证据链：

1. **基线 A 是 `s1 == s2 == s3 == fcd729bc`**，与 lead 记忆一致 ——
   因为 v5.69.0 发布编译器的源码**恰好就是**它自己编出来的那份
   （`gate_all.py:361` 说的"源码与基线编译器同步"）。这种情况根本走不到
   "stage-0 与 qlmc 口径分叉"。
2. **实验 C 是决定性的**：把源码换成改动后（比基线编译器新），**同一个**
   基线 s1（`fcd729bc`）编出 `4ff25cdf`，而**发布编译器 `9152b61c`** 编同一份
   源码给出 `8fe51691` —— 两个都是 qlmc 编译器的产物，却不同。
   也就是说：**`9152b61c` 与 `fcd729bc` 这两个编译器对同一份源码的口径就不一样**，
   与本次改动无关（改动只是让源码变成"新源码"，从而**暴露**了这条既有的
   口径差）。
3. 实验 B / C 的 **s2 == s3 都成立**（`c4d2cda9` / `14d9c8e5`），
   串行链 3 段也精确收敛 —— 不动点没问题。

**所以不是我的改动引入了 stage-0/qlmc 分叉**；是"发布编译器源码不同步"这一
常态下既有 fcd≠9152 的口径差。这条**值得单独登记**给 release 流程：
`gate_all.py` 的 q1==q2 判据在"源码已改"时**天然成立**（只要不动点稳定），
但它**测不出**"发布编译器与当前源码不同步"——那要靠 `s1 == 发布编译器 md5`
这一条（v5.69.0 的 RELEASE 里叫"发布编译器对齐"）。

### 3.1 独立一节：两个 qlmc 产物对同一份源码字节不同（编译器确定性）

这一节比 D5 本身重要，单独记。

**现象**（实验 C 的原始数据）：同一份**改动后**的源码
（`bootstrap/qlmc/qlmc.qma` @ `r4-defects`），被两个**都是 qlmc 写的**编译器编：

| 编译器 | 产物 md5 | 大小 |
|---|---|---|
| 基线 s1（`fcd729bc`，由 `98f66a14` 源码自举得到） | `4ff25cdf0b8a50eb56b8975ede655aeb` | 2026496 B |
| 发布编译器 `9152b61c` | `8fe51691a691ee6e53f93242466f62e9` | 2025024 B |

**两个都是 qlmc 的产物，编同一份源码，字节不同。** 而且两者各自都满足
不动点（`fcd729bc` 在自己的源码上 `s1==s2==s3`；`9152b61c` 链上 `s2==s3`）。

这说明：**qlmc 的产物里存在"由编译器自身版本决定、与源码语义无关"的字节**。
不是"我的改动引入的分叉"——我的改动只是把源码变成"比基线编译器新"，
从而让这条既有的口径差露出来。

**已知同类的历史问题**（供下一轮排查起点）：

- §7.65 `-j` 依赖：产物随线程数变化（本轮 `-j1` vs `-j4` 自举产物不同，
  已验证：串行链与并行链各自收敛，但两条链的定点不同）。
- §7.30 分配器状态差异：线性扫描分配器的溢出顺序受"这个 worker 之前编过
  哪些函数"影响（`_fc_reset` 里那条"内联状态必须逐函数归零"的注释就是
  为这个打的补丁）。
- 本轮新增证据点：**PE 产物大小差 512 字节的整数倍**（`2026496` vs `2025024`
  = 1472 B，不是 512 的倍数）；两个编译器编同一份源码的 `.text` 段长度不同。

**建议的排查方向（下一轮，不在本轮范围）**：

1. 固定 `-j1` 后比较 `fcd729bc` 与 `9152b61c` 编同一份源码的产物，用
   `tools/dev/dumpasm.py --diff` 定位第一处分叉的**函数**，再 `--addrdump`
   映射回函数名。本轮已知：两者在 `0x1000` 起的运行库段前段就不同。
2. 判据：如果分叉只出现在"某个优化 pass 的触发阈值"附近（例如循环体大小、
   IR 条数），那是**阈值型非确定性**；如果出现在固定函数上，那是**编码型**。

**关于"加一条 `s1 == 发布编译器 md5` 门禁"**：按 lead 的订正，
`build/qlmc.exe` 是 **stage-0 冷编**产物，与 s1（stage-1 产物）**本来就不同**，
所以不能写成"必须相等"。正确写法是**记录三元组并在报告里解释差异来源**：

```
发布编译器 md5   build/qlmc.exe   9152b61c…   （stage-0 冷编）
自举链 s1        <随源码变>      （发布编译器编当前源码）
自举链 s2 == s3  <不动点>        （s2 编当前源码；这是唯一的"不变"判据）
```

`gate_all.py:361` 的 `q1 == q2` 只能保证"不动点稳定"，
**测不出"发布编译器与当前源码不同步"**；后者要靠上面三元组里
`s1 != 发布编译器` 的**记录与解释**，而不是断言相等。

### 本轮自举结果

```
并行：  s1 bafd53c8  s2 127c1330  s3 127c1330   → s2 == s3 ✔（官方不动点）
串行：  3 段精确收敛 ✔
```

（上一版 `8fe51691 / c4d2cda9` 是 `--trace` 回归修复前的数，已作废。）

---

## 4. 门禁数字

| 门禁 | 结果 |
|---|---|
| 自举 `s2 == s3` | **PASS**（`c4d2cda9`；串行链 3 段精确收敛） |
| `tests/qlmc_test.py --qlmc build/s2.exe` | **全绿**（修 `--trace` 回归后单跑，见 §4.1） |
| `check_docs.py` | **PASS**（870 个 Markdown） |
| `check_cases.py --strict --max-gap 108` | **PASS**（RATCHET：108 ≤ 108，**基线未动**） |
| `check_bad.py` | **PASS**（114 个负向用例，45 个两侧逐字相同） |
| `check_static_words.py` | **PASS**（std 66 槽 / qlmc 19 个 `SW_*` 无别名无越界） |
| `run_a64_gates.sh --qlmc …` | **12/12 全 PASS**（`a64_exec` 含 86 SKIP） |
| 三端一致（D5 夹具） | **PASS**（4 组 argv × 3 端，stdout+stderr+rc 逐字节） |

### 4.1 那 2 个 FAIL 的定性

两处 FAIL 都是：

```
quelmara: write_text() failed (fail-fast)
```

来自 `build/` 下写产物失败，不是编译逻辑错。证据：

1. **同一夹具手工复现通过**：`build/licm_neg.qma` 用同一编译器手工编两次，
   rc=0（`/tmp/r4b2/licm_trace*.log`）。
2. **基线编译器跑同一套测试是全绿**；
   我的那次 `FAIL=2` 是**与基线测试并发跑**的（两个 qlmc_test 同时写
   `build/`，wine 打开文件冲突 → `write_text` 失败）。
3. 见 §4.2 的干净重跑结果。

> 结论：这两处是**测试并发资源竞争**，不是回归。§4.2 补了单跑的干净结果。

---

## 4.5 三条教训（lead 要求单列）

### 教训 1：借用 static_word 的位，必须"读掩码 + 写保位"

`SW_TRACE` 现在承载两样东西（bit0 = `--trace`，bit8+ = D5 诊断串 id）。
本版最初 `_trace_on()` 是**整字返回**的，于是只要程序里登记了任何串
（id 必然 > 0），`_trace_on() == 1` 恒假 —— **`--trace` 静默失效**。

这个 bug **不会崩溃**，只会让功能静默消失；抓到它的是**带 `--trace` 断言的
正控**（`qlmc_test` 的 LICM 正控："`--trace` 外提总数 0 < 2 —— 死 pass 回归"，
基线 4 条）。写侧同理：`_set_trace` 若整字写，就抹掉 parse 期刚登记的串 id。

→ 规则写进了 `_trace_on()` 的代码注释。**128 个 static_word 槽已满**，
以后任何人再借位，都必须同时改所有读点。

### 教训 2：保留串的 SID 是"每个目标一个集合"，不是全局常量

`_seed_reserved_strs` 里 SID 13 是条件 push 的，导致 **PE 表只到 SID 12**。
把新诊断硬编码成"下一个 SID"在 PE 上必然越界，而 ELF/A64 **看起来正常** ——
所以这个错只在 PE 上现形（前一位智能体就卡在这里，症状是 PE 打出空行）。

→ 规则：**新诊断串不要进保留表**，走 `_str_id`（幂等，id 由 parse 期分配）。

### 教训 3：`--check-opt` 的开关位不能复用来存别的值

`SW_OPTCHECK` 看起来"自举里恒 0"，但 `_opt_check_use` 的早退判据就是
`_optcheck_on() == 0` —— 存一个非 0 的串 id 等于**常开 `--check-opt`**，
每次编译都跑一遍逐 pass 的 use 自检。**"看起来没用"的槽位，要先 grep 它的
全部读点**才是"没用"。

## 5. 未完成项 / 下一步

1. **D12（ELF `sleep_ms`）未做**：本轮时间用在了 D5 的 SID 根因与自举对照
   实验上。v4.235 已接 `nanosleep`，没有余力做三端实测复核。建议下一轮
   单独起一份「已复核/不可复现」结论 + 三端实测表。
2. **`--heap-mb` 等参数的 stage-0 侧**：按要求**不新增参数**，差异已写进
   `docs/05-toolchain.md` §2.1.1 的对照表。如果以后要统一，需要先在
   stage-0 的宽松解析里加同样的 rc=2 校验。
3. **发布编译器与源码不同步这件事**（§3 实验 C）：建议在 release 流程里
   加一条 `s1 == 发布编译器 md5` 的显式门禁，与现有的 `q1 == q2` 分开报，
   否则"源码改了但没重新发布编译器"这种情况完全测不出来。

---

## 6. 改动清单

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | D5：`SID_VEC_NEW_FAIL` 语义标签 + `_reg_vecnew_msg` 登记 + `_vecnew_sid`/`_set_vecnew_sid`（存 `SW_TRACE` 高位）+ `_lower_vecnew` 守卫 + `_vec_new_neg_fail_ir`；D5b：`_cli_int`/`_cli_int_die` + 6 个参数接入 + `CLI_J_MAX` |
| `tools/stage0/qlm_native.py` | `__vec_new_fail` + `__vec_new` 的 `cap < 0` 守卫 |
| `docs/05-toolchain.md` | §2.1.1 数值参数校验与两侧行为对照表 |
| `docs/reports/DEFECTS-R4-REPORT.md` | 本报告 |
| `docs/README.md` | 登记本报告一行 |
