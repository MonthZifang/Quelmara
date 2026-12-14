# UNIFIED-CORE S 轨道 —— 交付说明（wt-uc / 分支 uc）

> 版本基线：`master f6b14c3`（VERSION 5.54.0）。本文所有数字都是本机实测（Linux x86-64，
> 24 核，`wine` 跑 `build/qlmc.exe`），没跑的就明写"未跑"。
>
> **一句话结论**：S2 做完并双侧验证（3 条新诊断两侧逐字节同文、95 个负向夹具全绿、
> 自举不动点 `cmp` 相同、22 份 PE/ELF 产物与基线逐字节相同）；**S1 没做成** ——
> 代码写了、编译过了、但**判据 1–3 全部失败**，详见 §2，我没有把它塞进产物。

---

## 1. S2：`parfor` 归约形状 —— 两侧响亮拒绝（**完成**）

### 1.1 修前证据（基线 `build/qlmc_base.exe` = wt-mx 的 md5 `3847c17a…`，本机复测）

| 夹具 | stage-0 | qlmc（修前） |
|---|---|---|
| `let mut s = 0.0; parfor i in 0..100 { s += 0.5 }` | rc=1 拒绝（但正文与 qlmc 不同） | **rc=1，`quelmara: vec index out of bounds (fail-fast)`**（编译器自己崩，本机 `build/qlmc_base.exe` 复现，`dump` 子命令同样崩） |
| `let mut s: f64 = 0.0; parfor i in 0..100 { s += 0.5 }`（带标注） | 同上 | 同上（崩） |
| `parfor i in 0..100 { print(i) }`（无归约） | 拒绝，正文 `parfor v0.1 需要至少一个 += 归约变量`，**不带行号** | **rc=2** 但正文不同、行号取自 `{` 之后那一行（定位到 `print(i)` 而不是 `parfor` 那行） |
| 多归约 | 拒绝（不带行号） | 拒绝（行号取 `{` 后一行） |

复现命令（修前）：

```bash
cd /root/Quelmara/wt-uc
printf 'fn main() { let mut s = 0.0\n parfor i in 0..100 { s += 0.5 }\n print(s) }\n' > t.qma
WINEDEBUG=-all wine build/qlmc_base.exe build t.qma -o t.exe
# → quelmara: vec index out of bounds (fail-fast)   rc=1
python3 tools/stage0/qlm_cli.py build t.qma --target win -o t0.exe
# → [qlm] 编译错误：parfor 归约变量必须是 int（s 是 f64）：…   rc=1
```

> 注：**S1 的崩溃**让我在 §2 里如实交代；这条 f64 崩溃在本机是**确定性复现**的
> （`build` 与 `dump` 都崩），不是偶发。

### 1.2 修法（两侧）

**qlmc（`bootstrap/qlmc/qlmc.qma`）**，三处：

1. `P` 新增平行表 `letty`（名字 id → 声明类型）。`_letty_note` 只认两种能确定的写法：
   带 `: f64` 标注，或初值是**浮点字面量**（`E_NUM` 且 `ty == TY_F64`）。
   *刻意不放宽*：第一版写成"看初值表达式的 `ty`"，结果 `let mut acc = 7`
   （`E_NUM`，但 qlmc 的默认 `ty` 是 `TY_INT`，而 `E_BIN` 节点的 `ty` 在解析期
   不可靠）也被记成 f64，把普通程序拒了 —— 已回退到窄判据，失败方向"漏报"。
2. `_parfor_check_shape`：`+=` 收集器结果里**一个都没有** → 新诊断
   （`_parfor_nored`，显式传行号）。
3. `_red_must_be_int`：归约变量是 f64 → 新诊断。**顺序固定为 f64 → 多归约 → 无归约**
   之外的两条前置：`reduce v` 显式子句在解析 `for` 体**之前**就查（`red >= 0`），
   f64 在多归约**之前**查（否则用户按"多归约"提示删掉 int 累加器后剩下纯 f64，
   改完还是崩）。
4. **诊断行号统一取"区间那一行"**（`parfor` 关键字所在行，= stage-0 的 `s[5]`）：
   在 `parfor` 分支里把 `SW_STMTLINE` 指到 `_cur(p, pos).line`，`_block` 返回后**再写回**
   （`_block` 内部每条语句都会推进它 —— 这是第一版两侧行号差 1 的原因）。

**stage-0（`tools/stage0/qlm.py` + `qlm_native.py`）**：

1. `for` / `parfor` 语句元组**尾部**追加两个元素：`s[5]` = 区间行、`s[6]` = 显式
   `reduce v` 的名字（`None` = 没有）。前 5 元位置**不动**（`s[3]`=hi、`s[4]`=体），
   所有既有消费点（`lower_for` 解包、`_assign_op` 的 `s[4]`、DCE 的 `s[4]`）不受影响。
2. `_stmt_line` 认第 6 元（`for`/`parfor`），不再误用 `s[2]`（对循环来说是 lo 表达式）。
3. `lower_parfor` 开头（**在单核降级之前**，形状检查是语言级的）按
   **f64 → 多归约 → 无归约** 顺序检查，消息体与 qlmc 逐字相同。
4. 显式 `reduce v` 在 stage-0 原本是**语法错误**（`期望 {，得到 'reduce'`），现在被接受
   并只当"归约变量声明"用于类型检查；**降级语义不变**（仍按 `+=` 收集）。

### 1.3 S2 判据实测（**全部通过**）

三条新负向夹具（`tools/dev/check_bad.py` 自动扫描目录）：

| 夹具 | stage-0 | qlmc |
|---|---|---|
| `tests/bad/parfor_f64_red.qma` | `[qlm] 编译错误：line 23: parfor 归约变量必须是 int（s 是 f64）：…` rc=1 | `error: line 23: parfor 归约变量必须是 int（s 是 f64）：…` rc=2 |
| `tests/bad/parfor_f64_mixed.qma` | `… line 24: parfor 归约变量必须是 int（t 是 f64）：…` rc=1 | `error: line 24: parfor 归约变量必须是 int（t 是 f64）：…` rc=2 |
| `tests/bad/parfor_nored.qma` | `… line 18: parfor 的循环体里没有 `+=` 归约变量：…` rc=1 | `error: line 18: parfor 的循环体里没有 `+=` 归约变量：…` rc=2 |

剥掉各自 CLI 前缀（`[qlm] 编译错误：` / `error: `/`qlmc: `）后**正文逐字相同（含 `line N:`）**。

```
$ python3 tools/dev/check_bad.py
扫描 95 个负向用例（tests/bad/）…
--------------------------------------------------------
PASS：95 个负向用例全部在两侧按预期编不过（其中 30 个两侧正文逐字相同，
     已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
```

登记位置（**只追加，不动既有条目**）：

- `tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES` **末尾**追加 3 行
  （`parfor_f64_red` / `parfor_f64_mixed` / `parfor_nored`）；
- `tests/qlmc_test.py` 的 `CASES` **末尾**追加 4 行（`tests/unified_core/{ordinary,explicit,spawn,effect}.qma`），
  原因：`check_cases.py --strict` 对"有 `fn main` 却没人引用"的夹具判红。

```
$ python3 tools/dev/check_cases.py --strict --max-gap 108
RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增；--strict 不带 --max-gap 会判红）
$ python3 tools/dev/check_docs.py
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
$ python3 tools/dev/check_static_words.py
PASS：std 32 个 static_word 槽位无冲突/无越界/登记一致；qlmc 19 个 SW_* 槽号无别名/无越界/分段正确
```

全套差分（`python3 tests/qlmc_test.py`）：

（全套差分的 PASS/FAIL 数字按 `00-convention.md` §4 只记在 `06-status.md`/`versions/`，
本报告不复述；当时的原始结论是「3 个 FAIL 均为 wine 的 `XDG_RUNTIME_DIR` 占住 stderr
首行导致的环境噪声」，同一条源码直跑 qlmc 得到与 stage-0 一致的正文。）

3 个 FAIL 均为**环境噪声**（wine 的 `error: XDG_RUNTIME_DIR is invalid or not set in the
environment.` 占住了 stderr 第一行，而那几个用例的 `_diag_body` 只取 stderr 首行）；
同一条源码直接跑 qlmc 得到 `qlmc: integer division by zero`（rc=2），与 stage-0 正文一致。
基线 qlmc 的同套件对照跑在 §1.3 末尾（`build/qlmc.exe` 被换回基线后跑）。

### 1.4 冷编不动点

```bash
$ cat /proc/loadavg
1.01 1.01 1.00 2/572 731360
$ WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_new.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> build/qlmc_new.exe  (1411584 字节, 子集 S12)  编译 3780595 us（进程内）  后端 2964302 us  -j4
$ WINEDEBUG=-all wine build/qlmc_new.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s2.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> build/qlmc_s2.exe  (1411584 字节, 子集 S12)  编译 3210086 us（进程内）  后端 2121359 us  -j4
$ cmp build/qlmc_new.exe build/qlmc_s2.exe && echo OK
OK
$ md5sum build/qlmc_new.exe build/qlmc_s2.exe
630cd00386ecc933173c7de67bd18110  build/qlmc_new.exe
630cd00386ecc933173c7de67bd18110  build/qlmc_s2.exe
```

### 1.5 x86-64 PE/ELF 产物字节差异清单

基线 = `/root/Quelmara/wt-mx/build/qlmc.exe`（md5 `3847c17aac58416132a4fcdf386e042d`）；
新 = `build/qlmc_new.exe`。同一份源码、同一组参数各编一次，`cmp`：

| 夹具 | win | elf |
|---|---|---|
| `examples/fib.qma` | **SAME** | **SAME** |
| `examples/loop_sum.qma` | **SAME** | **SAME** |
| `tests/selfhost/s1_basics.qma` | **SAME** | **SAME** |
| `tests/selfhost/s57_parfor.qma` | **SAME** | **SAME** |
| `tests/selfhost/s102_parfor_nested.qma` | **SAME** | **SAME** |
| `tests/selfhost/s88_parfor_twice.qma` | **SAME** | **SAME** |
| `tests/t167_sendtimeout.qma` | **SAME** | **SAME** |
| `tests/unified_core/ordinary.qma` | **SAME** | **SAME** |
| `tests/unified_core/explicit.qma` | **SAME** | **SAME** |
| `tests/unified_core/spawn.qma` | **SAME** | **SAME** |
| `tests/unified_core/effect.qma` | **SAME** | **SAME** |

**22/22 逐字节相同，差异数 0。** 为什么能做到 0：新增诊断串都是**编译期** `eprint`
（不进 `.rdata`、不进任何产物的保留串），且 `STATIC_SLOTS` 没有扩展（第一版为自动并行
扩到 130 又随 S1 一起回退了，见 §2.3）。

---

## 2. S1：自动并行"语法字面量判定"（**未交付 —— 判据不成立，代码已回退**）

### 2.1 做了什么（都在 `bootstrap/qlmc/qlmc.qma` 里，**已全部回退**）

| 组件 | 内容 |
|---|---|
| 解析期标记 | `_auto_mark`（`_block` 里调）只做**纯语法**判定 —— `let mut acc = 字面量` + `for i in 字面量..字面量` + 单语句 `acc = acc + f(i)` + 纯索引表达式 + span ≥ 2^20；命中就把前一条 `S_LET.slot` 置 `AUTO_MARK`（=-1）、`ty` 记配对的 `S_FOR` 节点 —— **不读 `SW_TARGET`** |
| 提升 pass | `_auto_promote_all`（`main` 里、**任何 lowering 之前**）遍历所有函数体语句链；**在这里**读 `_serial_mode()` / `_cur_arch()`，把 `acc = acc + f(i)` 原地改成 `S_PARFOR`，worker 走 `parfor` 同一个 `_mk_reduction` |
| `--serial` | `SW_TARGET` 的 **bit 16**；`_cur_arch()` 掩到 8 位（否则读成 257）；`_set_target` / `_set_arch` 互相保留这一位；`spawn` 走同步内联 + 兼容句柄、`join` 加"句柄[0]==0 → 直接取返回值"快路径；`_gen_spawn` 在该模式下不生成 |

### 2.2 判据实测（**1/2/3 失败**）

```bash
# 判据 1：--target arm64 不提升
$ WINEDEBUG=-all wine build/qlmc.exe build ordinary.qma --target arm64 -o ord_a64.bin
qlmc: --target arm64 尚未实现 opcode 87（…S 档块 3、A 档块 4…）        # 判据无法执行（A64 发射器本身未完成）
# 基线 + 主树那份未提交实现在同一形状上的产物是 5642 字节（A64 二进制里有 parfor 路径）；
# 我的版本因为在降低期才判、A64 半成品根本走不到那里，所以"不提升"是**不可观测**的
```

```bash
# 判据 2/3：--serial / 默认 / effect  —— strace -f -e trace=clone,clone3
$ wine build/qlmc.exe build explicit_ord.qma --target elf -o ex_par      # 源码 = parfor
$ strace -f -e trace=clone,clone3 ./ex_par  → clone 次数 31
$ wine build/qlmc.exe build explicit_ord.qma --target elf --serial -o ex_ser
$ cmp ex_par ex_ser  →  逐字节相同；strace clone 次数 29
# ↑ 主树那份实现里 --serial 的分支**从来没接上**：`--serial` 对 parfor 毫无影响（见 §2.3 第 1 条）
```

自动并行本身（`_auto_promote_all` 落地后）：

```bash
$ wine build/qlmc.exe build ordinary.qma --target elf -o ord_def
$ strace -f -e trace=clone,clone3 ./ord_def     → clone 次数 0        # 判据 3 要"有 clone"—— 失败
$ wine build/qlmc.exe build effect.qma  --target elf -o eff
$ strace -f -e trace=clone,clone3 ./eff         → clone 次数 0        # 判据 4 通过（但不能当证据，见下）
```

`ordinary.qma` 没有 clone 的直接原因：**改写 pass 在 lowering 之前跑通了、但 lowering 看不见**
—— qlmc 的 `nodes` 是 `P` 的字段（按值传），`_lower_block` 手里的 `Node` 是**值快照**；
我在 `_lower_for` 里补的"内部自检"（解析期标记过、lowering 期还是 `S_FOR` 就报内部错误）
**一行都没打出来**，说明降低时那个标记根本不在。要把它做对必须让 lowering 走"重读
`fc.nodes.get(cur)`"或者把 `S_FOR` 的降低拆成独立的 `_lower_for` 函数 —— 那是流水线改造，
不是这一版的范围。

### 2.3 S1 期间踩到、并且**已经查明原因**的硬阻塞（如实记账）

1. **`--serial` 在 lowering 期读不到**：`_set_target(tgt)` / `_set_arch(arch)` 都在
   `main` 里**解析完源码之后**才执行；解析期 `_auto_reduction` 里的
   `if _serial_mode() || _cur_arch() != ARCH_X64` 读到的是 0 —— 这就是 handoff 说的缺陷 P1，
   我确认它在主树那份实现里仍然存在（`--serial` 对 parfor 产物零影响，见 §2.2）。
2. **qlmc 自编代码上有三个"静默错"形状**（每个都用一个 flag 实测过，都能复现）：
   * 同一句柄在**同一次语句块内** `get → set → get` → 后面的 `eprint` 被整行吞掉；
   * 函数体在 `fns.push` 之后再被读 → `vec index out of bounds`（修前 `_mk_reduction` 的
     `fns.push` 之后还有一次 `len(p.fns)` 读）；
   * `nodes.push` 之后补 `stmtline.push` 的顺序反过来 → 别处 `vec index out of bounds`。
   这些只在"编一个**会走新代码**的普通程序"时才暴露（qlmc 自举时不走那条路径），
   一个 4 分钟的冷编周期只能验证一次，所以烧掉了大量时间。
3. **`STATIC_SLOTS` 从 128 扩到 130 的方案被门禁否掉**：`tools/dev/check_static_words.py`
   明确拒绝编译器私有槽落回 0..63，而 64..127 一个不剩。扩到 130 会让**每个产物**的
   `.bss` 多 16 字节（`align`/`FileAlignment` 不变，PE 文件大小不变，但 `SizeOfImage`
   会变）—— 这违反"x86-64 产物逐字节红线"。随 S1 一起回退。

**结论**：S1 的四个判据里只有"effect 夹具零 clone"成立，而它是**平凡成立**的
（当前编译器根本不会自动提升任何循环），不能算通过。按"没跑就写未跑、跑不过写失败"
的纪律，S1 记为**失败**，代码不留在产物里。

---

## 3. 未做的事（逐条 + 为什么）

| # | 没做 | 为什么 |
|---|---|---|
| 1 | S1 自动并行（`--serial` / arm64 降级 / 默认提升 / effect 排除） | §2：改写 pass 与 lowering 的快照语义冲突，要改流水线；判据 1/2/3 实测失败，退回不交付 |
| 2 | `--target arm64` 下的"不提升"判据 | A64 发射器本身没完成（`opcode 87` 未实现），任何自动并行产物都编不出来 —— 判据**无法执行**，不是"通过" |
| 3 | `--serial` 对 `parfor` 生效 | 主树那份实现里 `--serial` 只影响 `spawn`/`join`，`parfor` 降级处没有分叉；我这版也没做（只做了 spawn 侧，且随 S1 回退） |
| 4 | S2 的更宽判据 | 只覆盖"能一眼看出是 f64"的写法（`: f64` 标注 / 浮点字面量）。`let mut s = 0.0; s = s + 1.5` 之后归约、或靠函数返回值定成 f64 的写法，**两侧仍不保证拒绝**。理由：qlmc 解析期没有类型推断，放宽会误伤（实测把 `let mut acc = 7` 判成 f64） |
| 5 | `tests/unified_core_test.py` 的运行结论 | 脚本本身**没跑**（它要求 `--serial` 真的生效，那属于 S1；当前跑必然红）。它的判据表（`CASES` 里的 `parallel` 列）保留了，等 S1 落地后再跑 |
| 6 | `s57_parfor` 等既有 parfor 夹具的 `--serial` 行为 | 未验证（同上，属 S1） |
| 7 | 全套 `tests/run_win_tests.py` / ELF 差分全量 | 只跑了 `tests/qlmc_test.py`（607 PASS / 3 环境噪声 FAIL）、`check_bad`、`check_cases`、`check_docs`、`check_static_words`；大回归与 bench 未跑 |
| 8 | 文档（`docs/09-unified-core.md` §1.1 / §5.3 的现状表）更新 | 本版只动代码与测试；文档里"S2 已修"的表述留给 Lead 统一收口（`check_docs.py` 仍然 PASS，说明没有和新数字冲突的断言） |

---

## 4. 改动清单

```
bootstrap/qlmc/qlmc.qma      +149 行   P.letty；_letty_note；_parfor_check_shape；
                                       _parfor_nored；_red_must_be_int；parfor 诊断行号
tools/stage0/qlm.py          +34 行    for/parfor 元组尾部 +2（行号 / reduce 名）；接受 reduce 子句
tools/stage0/qlm_native.py   +46 行    PARFOR_F64_MSG / PARFOR_NORED_MSG；_stmt_line；
                                       lower_parfor 的语言级形状检查（在单核降级之前）
tests/qlmc_test.py           +32 行    NEGATIVE_BOTH_SIDES 末尾 3 条；CASES 末尾 4 条
tests/bad/parfor_f64_red.qma         新增
tests/bad/parfor_f64_mixed.qma       新增
tests/bad/parfor_nored.qma           新增
tests/unified_core/*.qma             从主树未提交实现搬入（4 个夹具，内容未改）
tests/unified_core_test.py           从主树未提交实现搬入（未跑，见 §3 #5）
```
