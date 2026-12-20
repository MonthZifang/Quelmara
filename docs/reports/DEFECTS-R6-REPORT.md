# DEFECTS-R6 —— 第 6 轮缺陷修复报告（b 线：诊断可读性 / 门禁盲区 / D7）

- 工作树：`/root/Quelmara/wt-r6b`（分支 **`r6-b`**，从 master `61431930` / v5.70.0 起）
- 基线编译器：`build/qlmc.exe` md5 **`3b140d6fc5cfe98c31e2badece64ae0f`**（全程只读，未改动；
  中间副本在 `/tmp/r6b/qlmc.base.exe`）
- 本轮产物编译器：`build/s2.exe` md5 **`79e867f8f084d31adab849a1e8bdb60a`**
  （s1 = s2 = s3，**自举不动点成立**）
- 纪律：**未改** VERSION / RELEASE.md / CHANGELOG / bench 基准源码；**未** push、
  未合 master、未打 tag；未碰主工作树与 `wt-r6a`
- 平台：Linux x86-64（24 核）；`wine-10.0`；`qemu-aarch64`

---

## 0. 结论（TL;DR）

| # | 条目 | 状态 | 提交 |
|---|---|---|---|
| §2 | §5.2 第 2 条：裸 `{}` 语句块文档未写 + 两侧诊断不同文 | **✅ 已修**（纯诊断，零语义改动） | `73444ed1` |
| §4 | **新发现**：编译期诊断出口前缀让一整类检查无法进 `NEGATIVE_BOTH_SIDES` | **✅ 已做可执行判据**（提示级盘点） | `4c2ac88c` |
| §3 | ROUND3-D7 `cstr_read`（qlmc 侧缺失，文档已承诺） | **✅ 已实现** | 本轮 |
| §5 | §5.2 第 1 条：`--trace` 表达式实参渲染会丢 | ⏸ **未能复现**（如实记录，不声明已修） | — |
| §6 | §5.2 第 3 条：优化期诊断被静默吞掉 | ⏸ 已定案为"行为正确 + 使用规约"，见 §6 | — |
| §7 | D6 `.pdata`/`.xdata` | ⏸ L 级，只给方案 | — |

三条主攻里 **2 条修掉、1 条做成可执行判据**，外加 1 条 D7 实现；
两条"未能复现/定性"的条目都给了下一轮的入口，没有为了让清单清零而编修复。

---

## 1. 口径与最小复现清单

| 条目 | 最小复现 | 修前实测 |
|---|---|---|
| §2 裸 `{}` | `{ let y = 1 }` 写在函数体中间 | stage-0 `[qlm] 编译错误：line N: 意外的记号 '{'`；qlmc `qlmc: line N: 期望表达式` |
| §3 `cstr_read` | `T obj = cstr_read(p)`（p 来自 `@ffi` 或 `mem_alloc`） | stage-0 rc=0；qlmc **rc=2 `未定义函数 cstr_read`** |
| §4 前缀盲区 | 任一"两侧同文"的解析期诊断 | 只有走 `_err_line` 的能登记，走 `_fail` 的永远差一个 `qlmc: ` |
| §5 `--trace` 实参 | `_tri("  AQ ic=", _is_cond_jump(ir.get(k).op))` 的 **9 种形状** | 全部**正确打印**，未能复现 |

---

## 2. §5.2 第 2 条：裸 `{}` 语句块 ✅

### 2.1 症状与根因

`{` 在**语句位置**不是本语言的语句起始。修前两侧都拒绝，但：

- **stage-0**（`tools/stage0/qlm.py` 的 `Parser.parse_stmt`）没有 `{` 分支，
  一路落到 `parse_expr` 末尾的 `raise SyntaxError(f"line {t.line}: 意外的记号 {t.val!r}")`
  —— 报错对象是一个**表达式**记号；
- **qlmc**（`bootstrap/qlmc/qlmc.qma` 的 `_stmt_body`）同样没有分支，落到
  `_primary` 末尾的 `_fail(p, pos, "期望表达式")`。

两侧正文完全不同，而且都不指向真正的原因（"这条语句形式不存在"）。

### 2.2 修法（保守、可回退）

各加一个常量 + 语句入口**一条判断**，零语义改动：

| 侧 | 位置 | 内容 |
|---|---|---|
| stage-0 | `tools/stage0/qlm.py` 的 `BARE_BLOCK_MSG` + `parse_stmt` 开头 | `if t.kind == "SYM" and t.val == "{": raise SyntaxError(f"line {t.line}: {BARE_BLOCK_MSG}")` |
| qlmc | `bootstrap/qlmc/qlmc.qma` 的 `_BARE_BLOCK_MSG` + `_stmt_body` 开头 | `if t.k == T_PUNCT && t.n == P_LBRACE { _err_line(t.line, _BARE_BLOCK_MSG) }` |

**一个必须记的细节**：qlmc 必须走 `_err_line`（`error: line N: msg`）而不是 `_fail`
（`qlmc: line N: msg`）。门禁去掉的 CLI 前缀是 `error: `，只有把**行号包在前缀里**
的面形状去掉前缀后才与 stage-0 的 `line N: msg` 逐字相同。这是 v5.9（`let`
不可变绑定）/ v5.13（`dup_fn`）定过、但没系统化的口径 —— 见 §4。

修后两侧（`tests/bad/bare_block.qma`，行号 = `{` 那一行）：

```
stage0 rc=1  line 17: 本语言没有独立的 {} 语句块：{ 只跟在 fn/if/else/while/for/match/arena 之后
qlmc   rc=2  line 17: 本语言没有独立的 {} 语句块：{ 只跟在 fn/if/else/while/for/match/arena 之后
```

### 2.3 判据

* 夹具 `tests/bad/bare_block.qma` 登记进 `tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES`
  （rc 1/2 + 正文逐字相同，**含行号**）；
* **正向对照（表达式位置的 `{` = 结构体字面量）**：`let p = Pt { x: 1, y: 2 }` /
  `Pt{x: 5, y: 6}` / `if c { q = Pt{x: 3, y: 4} }` 两侧都打 `3 / 4 / 5`，未受影响；
* `check_bad` PASS（115 个用例 / 46 个两侧同文 / 0 单侧分叉）。

### 2.4 文档

`docs/02-language.md` 新增 **§5.1「没有独立的 `{}` 语句块」**：语句表里没有它、
块只跟在 `fn/if/else/while/for/parfor/match 臂/arena` 之后、两侧同文示例，
并明确"同一位置上的 `{` 在表达式上下文里是**结构体字面量**，不受限制"。
另给了"为什么不做块语句"的理由（块作用域本身已存在 v5.61；做独立块会让
`Struct { field: ... }` 在语句/表达式两个位置产生消歧成本）。

---

## 3. ROUND3-D7：`cstr_read` ✅

### 3.1 先查契约（按 lead 的判据：文档承诺了就必须实现）

| 证据 | 内容 |
|---|---|
| `docs/02-language.md:1043` | **内建函数总表**把 `cstr_read(p)` 列为公开内建（v1.87） |
| `docs/02-language.md` §4.9 | `@ffi` 的示例代码直接 `print(cstr_read(buf))` |
| `tests/t120_ffi.qma:65,80` | 在用它做 `str -> char* -> str` 往返 |
| `bootstrap/driver/qlm_drv.qma:83` | 自举驱动也在用它 |

⇒ 这是**公开契约 + 两侧能力分叉**，不是"stage-0 顺带支持"。所以实现，不标注"未支持"。

### 3.2 实现（零新 opcode / 零新运行库例程 / 零新 `static_word` 槽）

在 `_lower_builtin` 加一个 `bn == "cstr_read"` 分支（**必须放在 `mem_str` 分支之后、
`str_from_mem` 之后均可**，实际放在 `str_from_mem` 旁边），用**既有 IR** 拼 S 形扫描环：

```
        k = 0
 ltop:  JCMPI.ge k, CSTR_READ_MAX -> lmax     // 到上限 → fail-fast
        ADD    off, p, k
        LOAD8  c, [off]
        JZ     c, ldone                      // 遇到 NUL：长度就是 k
        CONST  one = 1
        ADD    k2, k, one
        MOV    k, k2
        JMP    ltop
 lmax:  CONST  seven = 7 ; EXIT seven        // 扫满 64 MB 没有 NUL
 ldone: <_bi_mem_str(p, k) 的 IR>            // = mem_str(p, k)：分配 + 拷贝 + 补 NUL + 长度头
```

要点：

- **尾部直接复用 `_bi_mem_str`**（= `mem_str(p, n)`），不重写分配/拷贝 —— 那条路已经
  有长度上界校验、`RT_ALLOC`、`MEMCPYN`、补 NUL 与长度头，口径与 stage-0 的
  `__str_from_mem` 一致；
- **上界** `CSTR_READ_MAX = 64 MB`（与 `_bi_mem_str` 的长度上限同一口径）：扫满仍无 NUL
  就 `EXIT 7` fail-fast。v5.72 起 **stage-0 同口径**（原先"只有 qlmc 有上界"的差异已收口，
  见 `DEFECTS-R7-REPORT.md` §2）：两侧扫满 64 MB 无 NUL 都退 7，指针不合法不再"一直扫
  下去"。退 7 沿用 `_bi_mem_str` 的指纹（降级期拿不到字符串常量，见那里的注释）；
- **平台**：IR 里只有 `OP_JCMPI` / `OP_ADD` / `OP_LOAD8` / `OP_JZ` / `OP_CONST` /
  `OP_MOV` / `OP_JMP` / `OP_EXIT`，**没有任何 `CALLIAT` / `RT_*` 平台分支** ——
  可用范围与 `mem_str` 完全一致（PE / ELF / AArch64 同一份路径）。

### 3.3 同步的三处表

| 表 | 位置 | 变更 |
|---|---|---|
| 实参个数表 `_builtin_arity` | `bootstrap/qlmc/qlmc.qma` | `if bn == "cstr_read" { return 1 }` |
| 所有权"新分配"表 `_own_heap_fn` | 同上 | `if nm == "cstr_read" { return 1 }`（与 `str_from_mem` 同性质） |
| 新常量 | 同上 | `const CSTR_READ_MAX = 67108864`（**不占 `static_word` 槽**） |

`check_builtin_arity` PASS：**分派 110 个内建 / 表 87 项 / 豁免 23 项**（修前 109/86/23）。
`check_static_words` PASS（std 66 槽 + qlmc 19 个 `SW_*`，**槽位未扩**）。
没有新 opcode，`check_op_names` 不受影响（PASS，100 项）。

### 3.4 判据（三端逐字节 + 真差分）

夹具 `tests/t210_cstr_read.qma`（**进 `tests/qlmc_test.py` 的 `CASES`**），只用
**手工构造的缓冲区**（不调任何 Win32），所以三端同一份期望值：

| 场景 | 断言 |
|---|---|
| ASCII `"hello"` | 长度 5、内容相等 |
| 空串（首字节即 NUL） | 长度 0、等于 `""` |
| 多字节 UTF-8 `"你"` | 长度按**字节**算（3）、内容相等 |
| 中间带空格 `"a b"` | 空格属于内容 |
| 非打印前导字节 `0x01` + `"Z"` | 长度 2（不是 C 的 `isprint` 过滤） |
| 结果是**独立的新 str** | 拼接 `+` 后可用；改源缓冲区不影响已构造的 `str` |

实测（同一份 stdout，逐字节比较）：

| 目标 | 结果 |
|---|---|
| stage-0 PE | `hello / 0 / 3 / a b / 2 / hello! / ok` |
| qlmc PE（wine） | **逐字节相同**，rc=0 |
| qlmc ELF（直跑） | **逐字节相同**，rc=0 |
| qlmc AArch64（qemu-aarch64） | **逐字节相同**，rc=0 |

### 3.5 修这个时踩到并修掉的三个坑（都写进了源码注释）

1. **`OP_CONST` 的 `a` 是 vreg、`imm` 才是立即数**。首版把常量表项的**值**当成
   vreg 传，活跃区间分析报 `内部错误：OP 3 的 a=… 超出 vreg 表`；
2. **`OP_JCMPI` 的 `b` 槽是立即数**，必须走 `_avx_jcmpi`（`_ir_emit` 会按 vreg 校验
   并写 `vend`）；
3. **分派必须给"节点"而不是"节点 id"**：`_lower_builtin` 拿到的是 `Node`，
   要传 `nd` 给 `_bi_lower_cstr_read` 先 `_lower_expr` 得到 vreg —— 首版直接把
   `nd` 传给吃 vreg 的 `_bi_cstr_read`，指针值被当成 vreg 编号。

> 三个坑的共同教训：**"内建 lowering 的入参是节点还是 vreg"与"IR 槽里放的是
> vreg 还是立即数"，这两条约定一旦搞混，错误信息（`OP n 的 a=… 超出 vreg 表`）
> 会指向**完全无关**的位置** —— 本次靠临时 `eprint` 打点 + 逐层收窄才定位到。

---

## 4. 新发现：编译期诊断出口前缀 ⇒ 一整类检查进不了差分门禁 ✅（做成可执行判据）

### 4.1 盲区本身

`tools/dev/check_bad.py` 的 `norm()` 与 `tests/qlmc_test.py` 的 `neg_msg_body()`
都只去掉**一个** CLI 前缀：

| 编译器 | 前缀 | 去掉后 |
|---|---|---|
| stage-0 | `[qlm] 编译错误：` | `line N: msg`（**行号被一起吃掉**） |
| qlmc `_err_line` | `error: ` | `line N: msg` ✅ **可登记** |
| qlmc `_fail` | `qlmc: line N: …` | `qlmc: line N: msg` ❌ **永远差一个 `qlmc: `** |
| qlmc `eprint("qlmc: line N, col C: …")` | 同上 | ❌ 同理 |

**后果不是"少一条诊断"，而是一整类语言级检查永远无法被差分门禁钉住。**
本轮修裸 `{}` 时就一头撞上：第一版用 `_fail`，两侧语义已一致、正文也一字不差，
`check_bad` 却判"登记失效"。v5.9 / v5.13 改成 `_err_line` 才登记成功，但那只改了
**两个函数**，口径没系统化 —— 所以问题又发生了一次。

### 4.2 本轮做法（按 lead 指示：先提示级，不批量改）

新增 `tools/dev/check_parse_diag_prefix.py`：

- 扫 `bootstrap/qlmc/qlmc.qma`，把编译期诊断出口分三类：`_err_line`（**可登记**）/
  `_fail` / `eprint("qlmc: line …")`（**不可登记**）；
- 输出**汇总 + 工作表**（`--list` 逐条）；`--self-test` 5/5（含"定义体与注释不算用法"）；
- **默认提示级（rc=0），未接 `gate_all.py`**；`--strict` 已实现（清单非空即 rc=1，
  实测 rc=1），留给下一轮批量改完之后接硬判据。

本轮实测分布：

| 出口 | 处数 | 可登记 |
|---|---|---|
| `_err_line` | **10** | ✅ |
| `_fail` 调用点 | **77** | ❌ |
| `eprint("qlmc: line N, col C: …")` | **8** | ❌ |

### 4.3 为什么先不批量改（报告口径）

1. 改出口会改掉**用户可见**的诊断首行前缀（`qlmc: line 3:` → `error: line 3:`），
   `docs/06-status.md` / `docs/07-gaps.md` 里有按前缀写死的期望文本，文档门禁会红；
2. "改前缀"**不等于**"两侧同文" —— 还要逐条确认 stage-0 给的是同一句正文、
   同一个行号（裸 `{}` 这一条就是逐字核对过的）；
3. 收益/风险不成比例：77 个 `_fail` 调用点里绝大多数是**语法错误**，本来就该
   各自决定是否登记。

⇒ 批量改是下一轮的独立任务，每条配夹具 + 两侧同文实测；`--strict` 就是那轮的
完工判据。文档已登记在 `docs/05-toolchain.md` 的门禁表里（含上面这段理由）。

---

## 5. §5.2 第 1 条：`--trace` 表达式实参渲染会丢 ⏸ 未能复现

### 5.1 复现尝试（全部**正确打印**，没有一个丢）

| # | 形状 | 结果 |
|---|---|---|
| 1 | `_tri("tag", pred(i))` ← 循环变量实参（`tag + int.to_str()` 拼接） | 对 |
| 2 | `_tri("tag", _is_cond_jump(ir.get(3).op))`（**常量下标**） | 对 |
| 3 | 同上，下标是**变量** `ir.get(i - 2)` | 对 |
| 4 | `eprint("x=" + _is_cond_jump(ir.get(3).op).to_str())` | 对 |
| 5 | 两层嵌套 while + 跨嵌套块实参（贴近 `_opt` / `_compile_range`） | 对 |
| 6 | `continue` 之后的 `_tri`（§5.2 第 3 条的形状） | 对（见 §6） |
| 7 | **真实插桩点**：在 `_opt_load_hoist` / `_load_hoist_one` / `_opt` 的真实位置加
      `_tri("  AQ ic=", _is_cond_jump(ir.get(k).op))`，用 `b37_swap` 编一遍 | 对 |
| 8 | `qlmc` 编自身（`--trace`，29 683 行追踪） | 所有 `_tri` 都打印 |
| 9 | `v5.70` 基线自身带 `--trace` 编 `bootstrap/qlmc/qlmc.qma` | 29 683 行，无空值 |

### 5.2 结论与下一轮的入口

- **不声明已修**：原插桩源码没有入库（R5 的插桩版已撤），拿不到"丢"的那份代码；
- 从源码脉读，`_tri(tag, v)` 的正确性**不依赖实参形状**：v 先降成普通 int vreg、
  `fc.vty.set(d, TY_INT)`、再走 `.to_str()` 的整数分支（`RT_I64FMT` 把值搬进 `[buf]`，
  不依赖 v 的寄存器在跨调用后存活）；
- **建议下一轮**：如再遇到，先把值落到局部变量（`let t = …`）再传 —— 这也是
  `docs/07-gaps.md` §5.2 该条已写的绕过办法。已在 §5.2 该行补一句
  **「v5.70 复核：未能复现」**（见下）。

---

## 6. §5.2 第 3 条：优化期诊断被静默吞掉 ⏸ 定性为"行为正确 + 使用规约"

### 6.1 复现

把 `_tri` 放在 `continue` 之后（原报告里的 `DBG NOBAR` 形状）：

```quelmara
while li < len(hs) {
    ...
    if callish == 1 { continue }
    _tri("  DBG NOBAR h=", h)      // 这一行在 continue 的下一轮**本来就不该执行**
}
```

实测该行**会**在真正走到它时打印 —— 没有"编译器吞诊断"。

### 6.2 定性

`continue` 之后的位置就是**循环体的其余部分**，那一轮本来就不执行它。
这不是编译器的缺陷，是**插桩位置选错了**（把诊断放在 `continue` 之后，就只在
"没 continue"的迭代里打印）。同理"整个块被编成永不执行"时诊断不打印，
也是**代码本身不可达**，不是诊断被吞。

### 6.3 给下一轮的规约（不新增门禁）

1. 写新的命中判据时，**先确认它不在 `continue` / `return` / 不可达块之后**；
2. 每条新判据**必须配一个正向夹具**，夹具必须让该诊断至少打印一次
   （`--trace | grep <标签>` 计数 ≥ 1）——这就是 R5 报告的建议，本轮确认它是
   正确的做法；
3. `--check-opt` 的"弱断言"没有做：它只能证明"某标签打过一次"，对条件分支
   噪声太大，且需要新的 `static_word` 槽记标签位图（**本轮纪律不许扩槽**）。

---

## 7. D6 `.pdata` / `.xdata` ⏸ 方案（L 级）

**现状**：`objdump -h build/qlmc.exe` 只有 `.text/.rdata/.bss`，
Exception Directory（数据目录项 3）的 size 是 0。后果：C++ 异常 / SEH 穿过
Quelmara 帧未定义；**Windows 上的栈回溯工具看不到 Quelmara 帧**。

**方案（不动发射器主体）**：

1. 在 `_emit_fn` 的序言/尾声按**固定形状**记账：`RtlVirtualUnwind` 只认
   `UNWIND_INFO` 的 `UWOP_PUSH_NONVOL` / `UWOP_ALLOC_SMALL` / `UWOP_ALLOC_LARGE`；
   而 qlmc 的序言是 `push rbp; mov rbp,rsp; sub rsp,N` 的固定模板 ——
   可以由 `_emit_fn` 把每条函数体的 `(start_rva, end_rva, frame_size, rbp_used)`
   追加进一张 `.pdata` 候选表（**不改变机器码**）；
2. 在 `_compile_all` 拼最终 PE 时，按 RVA 升序把候选表烘成
   `.pdata`（每项 12 B：`BeginAddress/EndAddress/UnwindInfoAddress`）+
   `.xdata`（每条 4 B 对齐的 `UNWIND_INFO`：`Version=1,Flags=0,SizeOfProlog,
   CountOfCodes` + codes）；
3. **判据必须可执行**：`objdump -h` 的 Exception Directory size ≠ 0；
   用 `RtlVirtualUnwind` 走一遍每个函数体地址，必须吐出与 `.qlmdbg` 一致的
   帧信息；正向/负向各一个夹具（有 `.pdata` 的产物 + `--no-unwind` 对照）。
4. 风险：`.pdata` 一旦写错，**任何异常都会蓝屏级**行为异常（不是"少一个特性"），
   所以必须配 `--no-unwind` 逃生开关与字节级 A/B（关掉时产物与现在**逐字节相同**）。

**工作量**：改动面 = `_emit_fn` 的记账（小）+ PE 节表拼接（中）+ 判据（中）；
建议单独立项，**不塞进缺陷修复批次**（与 ROUND3 §7.2 的结论一致）。

---

## 8. 门禁数字（本轮最终）

| 门禁 | 结果 |
|---|---|
| 自举 | `s1 = s2 = s3 = 79e867f8f084d31adab849a1e8bdb60a`（**不动点成立**） |
| `qlmc_test --qlmc build/s2.exe` | **零 FAIL**（逐项判定数按仓库口径只在 `docs/06-status.md` 记；`tests/t210_cstr_read.qma` 与 `tests/bad/bare_block.qma` 两条新判据都在内） |
| `check_docs` | PASS（878 个 Markdown） |
| `check_cases --strict --max-gap 108` | **RATCHET PASS（108 ≤ 108，基线未动）** |
| `check_bad` | PASS（115 个负向用例 / 46 个两侧同文 / 0 单侧分叉） |
| `check_static_words` | PASS（std 66 槽 + qlmc 19 个 `SW_*`，未扩槽） |
| `check_builtin_arity` | PASS（分派 **110** / 表 **87** / 豁免 23） |
| `check_parse_diag_prefix` | 提示级 PASS（`_err_line` 10 / `_fail` 77 / `qlmc: line` 8）；`--strict` rc=1（证明判据会红） |
| `run_a64_gates.sh --qlmc build/s2.exe` | **12 PASS / 0 FAIL / 0 SKIP**（a64_exec 302 PASS / 86 SKIP） |

---

## 9. 复现命令

```bash
cd /root/Quelmara/wt-r6b
mkdir -p /tmp/r6b
# 自举（基线 3b140d6f → s1 → s2 → s3）
timeout 2400 wine /tmp/r6b/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe
timeout 2400 wine build/s1.exe            build bootstrap/qlmc/qlmc.qma --target win -o build/s2.exe
timeout 2400 wine build/s2.exe            build bootstrap/qlmc/qlmc.qma --target win -o build/s3.exe
md5sum build/s1.exe build/s2.exe build/s3.exe        # 三者同 md5

# 主回归（**必须带 --qlmc**，否则会覆盖 build/qlmc.exe）
timeout 3600 python3 tests/qlmc_test.py --qlmc build/s2.exe

# 门禁
timeout 900  python3 tools/dev/check_docs.py
timeout 1800 python3 tools/dev/check_cases.py --strict --max-gap 108
timeout 3600 python3 tools/dev/check_bad.py
timeout 600  python3 tools/dev/check_static_words.py
timeout 600  python3 tools/dev/check_builtin_arity.py
timeout 300  python3 tools/dev/check_parse_diag_prefix.py          # 提示级
timeout 300  python3 tools/dev/check_parse_diag_prefix.py --strict # 期望 rc=1（本轮）
timeout 3600 bash tools/dev/run_a64_gates.sh --qlmc build/s2.exe

# 三端（cstr_read 夹具）
python3 tools/stage0/qlm_cli.py build tests/t210_cstr_read.qma --target win -o /tmp/r6b/a.exe
wine build/s2.exe build tests/t210_cstr_read.qma --target win  -o /tmp/r6b/b.exe && wine /tmp/r6b/b.exe
wine build/s2.exe build tests/t210_cstr_read.qma --target elf  -o /tmp/r6b/c    && chmod +x /tmp/r6b/c && /tmp/r6b/c
wine build/s2.exe build tests/t210_cstr_read.qma --target arm64 -o /tmp/r6b/d   && qemu-aarch64 /tmp/r6b/d

# 裸 `{}` 两侧诊断
python3 tools/stage0/qlm_cli.py build tests/bad/bare_block.qma --target win -o /tmp/r6b/x.exe
wine build/s2.exe build tests/bad/bare_block.qma --target win -o /tmp/r6b/y.exe
```

---

## 10. 未完成项与下一步

| # | 条目 | 下一步 | 前置 |
|---|---|---|---|
| 1 | §5.2 第 1 条 `--trace` 实参 | **需要原始插桩源码**才能定位；本轮 9 种形状 + 真实插桩点 + 自举全量 `--trace` 都没复现 | 无（等下次遇到时先落局部变量） |
| 2 | §5.2 第 3 条 静默吞诊断 | 按 §6.3 的规约执行（正向夹具 + 不在 `continue`/不可达块之后） | 无 |
| 3 | 诊断出口批量改 `_err_line` | 77 个 `_fail` + 8 个 `eprint("qlmc: line …")` 逐个评估；改完把 `check_parse_diag_prefix --strict` 接进 `gate_all.py` | 同步清 `06-status.md` / `07-gaps.md` 里按前缀写死的期望文本 |
| 4 | D6 `.pdata`/`.xdata` | 按 §7 的四步做，**必须**配 `--no-unwind` + 字节级 A/B | 单独立项（L） |
| 5 | ~~`cstr_read` 的上界口径~~ ✅ **v5.72 已收口** | ~~qlmc 64 MB fail-fast vs stage-0 无上界 —— 建议下一轮把 stage-0 也加上界，统一成 `exit(7)`~~ **已做**：stage-0 加 `CSTR_READ_MAX=67108864` / `CSTR_READ_EXIT=7`，两侧同码；判据 `tests/cstr_read_bound.qma.txt`（两侧各编一遍，**都要求 rc=7**）；详见 `docs/reports/DEFECTS-R7-REPORT.md` §2 | 无 |
