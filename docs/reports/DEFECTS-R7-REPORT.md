# DEFECTS-R7-REPORT —— 第 7 轮缺陷修复（分支 `r7-c`）

> 工作树 `wt-r7c`，基线 master `15e18bac`（v5.71.0），发布编译器
> `build/qlmc.exe` md5 `79e867f8f084d31adab849a1e8bdb60a`。
> 本轮只做"文档承诺 vs 实现"的分叉类缺陷；**不改** `VERSION` / `RELEASE.md` /
> `CHANGELOG` / bench 基准源码，不 push、不合 master、不打 tag。

---

## 0. 清单

| # | 条目 | 级别 | 状态 | 提交 |
|---|---|---|---|---|
| 1 | `cstr_read` 的 64 MiB 上界：qlmc 有、stage-0 无 | M | **✅ 已修**（两侧同口径，`exit(7)`） | `fix(defects): cstr_read 上界两侧同口径（stage-0 补 64 MiB fail-fast）` |
| 2 | DH1：stage-0 循环展开器对**提前出口**（`break`/`return`）生成悬空跳转 | **M（编译期崩溃）** | **✅ 已修**（保守闸 `_drop_unrenamed_exits`），见 §3 / `07-gaps.md` §7.89 | `fix(defects): stage-0 展开器提前出口闸（DH1）` |
| 3 | `read_text` 的 4 MiB 上限（`07-gaps.md` §4.3 历史条目） | — | **未做**（现况已不是 4 MiB，见 §6 第 3 条） | — |
| 4 | `vec` 超大容量的整数溢出路径（`vec.new(1<<40)` 等） | — | **未做**（本轮只侦察，见 §6 第 2 条） | — |
| 5 | D6 `.pdata/.xdata`（PE 展开信息） | L | **未做**（维持"方案"级，见 §6 第 4 条） | — |

---

## 1. 方法：每条都走同一条链

**最小复现 → 根因（文件:行）→ 修法（保守、可回退）→ 夹具/判据**。

本轮所有结论都在本机实跑过，命令与输出见各节的"证据"块。三端口径统一为：

| 端 | 编译 | 执行 |
|---|---|---|
| stage-0 x86-64 | `python3 tools/stage0/qlm_cli.py build X.qma --target native -o OUT` | `OUT`（静态 ELF，直接 execve） |
| qlmc PE→ELF | `wine build/s2.exe build X.qma --target elf -o OUT` | `OUT` |
| qlmc PE→A64 | `wine build/s2.exe build X.qma --target arm64 -o OUT` | `chmod +x OUT && qemu-aarch64 OUT`（**不 chmod 会静默 rc=1**，见 `tests/a64_hello_test.py` 的"已知陷阱"） |

---

## 2. 条 1：`cstr_read` 的上界 —— 文档承诺了什么，然后统一到更安全的一侧

### 2.1 契约（先查文档，再动手）

| 出处 | 原文要点 |
|---|---|
| `docs/02-language.md:1043`（内建总表） | 把 `cstr_read(p)` 列为公开内建；修前写的是"**stage-0 无上界保护；qlmc 扫满 64 MB 仍无 NUL 就 `exit(7)`**" |
| `docs/02-language.md:756`（`@ffi` 字符串行） | "两侧都有…… qlmc 扫满 64 MB 无 NUL 就 `exit(7)` fail-fast" |
| `docs/07-gaps.md:5311`（§7.68.2） | "上界 64 MB，扫满无 NUL 就 `exit(7)` fail-fast（**stage-0 无上界**）" |
| `docs/reports/DEFECTS-R6-REPORT.md` §3.2 / §10 第 5 条 | 把这条差异登记为"**有意的差异**"，并明确"建议下一轮把 stage-0 也加上界，统一成 `exit(7)`" |

⇒ 文档**承诺**了"扫到首个 NUL"，同时**自己承认**两侧对"没有 NUL 时怎么办"分叉。
这不是"文档没说"，而是"文档说了两个不同的行为" —— 同一份源码在台架
（stage-0）和发布编译器（qlmc）上，一边**有诊断**、一边**静默**。

### 2.2 现状证据（三端 + stage-0 行为对照表）

探针：分配 64 MiB、逐字节填 `65`（`'A'`，非零）、**不写 NUL**，然后 `cstr_read`。

```
probe_nul2.qma:  let big = mem_alloc(67108864); 填 65; print("alloc ok"); print(len(cstr_read(big)))
```

| 编译器 → 产物 | 末端 | stdout | rc | 结论 |
|---|---|---|---|---|
| stage-0 `--target native`（**修前**） | x86-64 ELF 直跑 | `alloc ok` + `READ BACK` + `67108864` | **0** | ❌ 无上界：扫了整块 64 MiB，返回 64 MiB 的 str |
| qlmc `--target elf`（v5.71 发布） | x86-64 ELF 直跑 | `alloc ok` | **7** | ✅ 扫满 64 MiB 无 NUL → `EXIT 7` |
| qlmc `--target arm64`（v5.71 发布） | A64 ELF + qemu | `alloc ok` | **7** | ✅ 同上 |
| stage-0 `--target native`（**修后**） | x86-64 ELF 直跑 | `alloc ok` | **7** | ✅ 与 qlmc 逐字节一致 |
| qlmc `--target win` | PE（wine） | — | — | 同一份 IR，不单独列（`_bi_cstr_read` 无平台分叉） |

补充（8 MiB 无 NUL，**低于**上界）：stage-0 / qlmc-PE→ELF / qlmc-PE→A64 三端都是
`8388608`、rc=0 —— 证明新加的闸**只在上界这一处**生效，正常扫描没被误伤。

**"更安全的一侧"为什么是 stage-0 加上界**：

- 无上界 + 指针不合法（C 返回未初始化 / 已 free 的 buffer）时，**越界页通常
  SIGSEGV，但块尾剩余字节里若恰好有 NUL 就静默返回一段短串** —— 这比崩溃更难查，
  同一类事故在 `07-gaps.md` §4.3（`read_text` 4 MiB 静默截断）已经咬过一次。
- 反向（把 qlmc 的上界去掉）是**放弃已有的 fail-fast**，没有理由。
- stage-0 改动是纯增量（一条 `jcc` + 一段 `label/exit`），风险面只在
  "扫到 64 MiB 才触发"的路径。

### 2.3 修法（改动只有 stage-0，产物字节只在命中上界的路径上变化）

`tools/stage0/qlm_native.py`：

| 位置 | 改动 |
|---|---|
| 模块常量（`FREE_CLASSES` 旁） | 新增 `CSTR_READ_MAX = 67108864`、`CSTR_READ_EXIT = 7`，注释写明**必须与 qlmc 的 `CSTR_READ_MAX` 逐字节一致** |
| `Lower.eval` 的 `cstr_read` 分支（原 :4033） | 扫描环加一条 `jcc ge k, CSTR_READ_MAX -> l_max`；`l_max:` 先 `emit_exit(fn, ("imm", 7))` 再落 `l_done`（**不**汇合到正常返回路径，与 qlmc `_bi_cstr_read` 的形状一致） |

形状（与 qlmc 的 `_bi_cstr_read` 一一对应）：

```
        k = 0
 lscan: jcc ge k, 67108864 -> lmax      // 扫满上界 → fail-fast
        load8 ch, [p + k]
        jz ch, ldone                   // 遇到 NUL：长度 = k
        k = k + 1
        jmp lscan
  lmax: exit(7)                        // 与 _bi_mem_str / _bi_cstr_read 同一个指纹
 ldone: call __str_from_mem(p, k)      // 与 qlmc 复用 _bi_mem_str 同构
```

**没有**新 opcode、没有新运行库例程、没有新 `static_word` 槽 —— 全部用既有
`jcc` / `load8` / `jz` / `bin add` / `exit` 表达，与 qlmc 侧的"零新 opcode"同一条纪律。

### 2.4 判据（夹具）

`tests/cstr_read_bound.qma.txt`（`.qma.txt` = 模板；`tests/qlmc_test.py` 在运行时
复制成 `build/cstr_read_bound.qma` 再编译）：

- 两个编译器**各编一遍**：stage-0（`--target native`）+ qlmc（`--target elf`）；
- 两侧都要求 **rc=7** 且 **stdout 恰为 `"alloc ok\n"`**（`alloc ok` 在 `cstr_read`
  之前打印 —— 它同时证明这是**运行期** fail-fast，不是编译期拒绝；后面那句
  `print(len(s))` 必须**没有**执行到）。

> **为什么不进 `CASES`**：`CASES` 的判据是"两侧 stdout 逐字节相同"。这条夹具在
> **修前**的差分窗里恰好是"stage-0 打出 `67108864`、qlmc 不打" —— 那会**红**；
> 但**修好之后**两侧都是"`alloc ok` 然后死"，差分窗只能证明"一样"，钉不住
> "到底是 7 还是 0"。所以判据必须由 `qlmc_test` 直接断言 rc，`.qma.txt` 不注册
> 进 `CASES`，`check_cases --strict` 的 108 基线不动。

---

## 3. 条 2（DH1）：stage-0 循环展开器的**提前出口**缺陷

> 本轮最值钱的发现。它不是"文档 vs 实现"的分叉，而是 **stage-0 独有的编译期
> 缺陷**：一种循环形状能让 stage-0 **抛 Python 异常**（编译失败），或者更糟 ——
> 若同名标签恰好存在，则**编得过但少跑迭代、静默错值**。

### 3.1 最小复现（`KeyError: 'main.cstrd.5.u1'`）

`tests/dh1_break_unroll.qma.txt`（`qlmc_test` 运行时复制成 `build/dh1_break_unroll.qma`）：

```quelmara
module dh1_break_unroll
fn main() {
    let big = mem_alloc(67108864)
    let mut i = 0
    while i < 67108864 {
        mem_store8(big, i, 65)
        i = i + 1
    }
    let s = cstr_read(big)      // cstr_read 的扫描环 = while + break
    print(len(s))
}
```

```
$ python3 tools/stage0/qlm_cli.py build build/dh1_break_unroll.qma --target native -o /tmp/dh1
Traceback (most recent call last):
  File "/root/Quelmara/wt-r7c/tools/stage0/qlm_native.py", line 15499, in transpile_native
    blob = cg.gen_all()
  ...
  File "/root/Quelmara/wt-r7c/tools/stage0/qlm_native.py", line 13323, in allocate
    succs[i] = [label_pos[ins[2]], i + 1]
                ~~~~~~~~~^^^^^^^^^^^^^^^
KeyError: 'main.cstrd.5.u1'
[exit 1]
```

同一份源码 qlmc 编 elf → `rc=0`，产物跑起来 `rc=7`。即**只有 stage-0 编不出来**。

### 3.2 为什么"普通源码形状"触发不了 —— 必须借 `cstr_read` 的 IR

这条闸**不是**只影响一个内建。它影响的是 **stage-0 展开器面对的 IR 形状**：

- 想让展开器**愿意展开**一个循环，必须同时满足：`lo` / `hi` 是编译期常量、
  `hi - lo` 能被 4 整除、行程 ≥ `min_trip`(8)、体长 ≤ 64、**且体里不能有
  label**（`opt_loop_unroll` 对"体内含 label"直接 `continue`，见
  `qlm_opt.py` 里那条"嵌套循环不展开"的既有闸）；
- 而**用户源码**写的 `while k < N { if … { break } k = k + 1 }` 降级后，循环体
  里**一定**有 `label`（`lower_if` 的 `ibody/ielse/iend`），并且是
  `jcc e … / jmp … / label` 这种"体内跳转"形态 —— 于是它在 `_loop_shape`
  识别阶段就被既有闸挡住，**永远走不到展开器**；
- 真正走到展开器的是 **`cstr_read` 的 IR**：它是**纯 IR 拼出来的扫描环**
  （`k=0; ltop: jcc ge k,MAX; load8; jz 出口; k+=1; jmp ltop`），循环体里
  **没有 label**，`lo=0` / `hi=67108864` / `hi-lo` 整除 4 / 体长 2 —— 全部满足。

所以本轮的夹具只能借 `cstr_read` 的 IR 来触发（实测：写成普通 `while + break`
源码形状 3 次都没展开、产物与基线逐字节相同）。**但闸保护的是"任何"这种形状**
—— 将来若有别的内建/优化产出一条体内无 label、却带提前出口的循环，同样命中。

### 3.3 根因（文件:行）

`tools/stage0/qlm_opt.py` 的 `opt_loop_unroll`（4× 计数循环展开）：

1. 展开时按 4 份复制循环体，第 K 份用 `('__renameset__', '.uK')` 标记，
   **`_apply_rename` 只给被标记覆盖的那段指令改名**；
2. `break` 的目标标签（`lower_while` 的出口）落在循环头**之前**，
   `lower_if` 又在体内挂 `ibody/ielse/iend` —— 这些名字**不在重建区间里**；
3. 于是副本 1..3 里的 `jz cond, <出口>.uK` 指向一个**不存在**的标签：
   - `allocate()`（`qlm_native.py:13323`）查 `label_pos[...]` 找不到 →
     **KeyError**（stage-0 编译期崩溃，不是错误码）；
   - 若同名标签恰好存在，则副本 1..3 的提前出口跳到副本 0 的出口 ——
     **跳过后面副本的整段迭代，静默少跑最多** factor-1 **次**。

**一个隐形陷阱（第一版闸栽在这里）**：`marks`（各份副本的起始下标）必须在
**`_apply_rename` 之前**取证。`_apply_rename` 会把 `__renameset__` 标记全部
消费掉，改名之后重建段里**没有任何标记**，任何"按标记判断副本边界"的闸
都看不见东西（实测：第一版 `_label_prefix_collisions` 闸在该"命中"
时返回 False，展开照旧发生、照旧 KeyError）。

### 3.4 修法（方案 C：保守闸，可回退，语义严格不变）

`tools/stage0/qlm_opt.py`：

- 新增 `_drop_unrenamed_exits(rebuilt, marks)`：按 `marks` 切出各份副本，
  若副本 K ≥ 1 里存在"目标标签不在重建段内"的分支，返回 `None`；
- 调用点（`opt_loop_unroll`）：拿到 `None` 就 `continue`（**放弃这次展开**），
  否则照原样写回 `fn.instrs`；
- `_branch_target(ins)`：取 `jmp/jz/jnz/jcc` 的目标标签的小工具。

**为什么是"放弃展开"而不是"合并出口"**（三个方案的取舍）：

| 方案 | 做法 | 问题 |
|---|---|---|
| A | 改 `_apply_rename` 的"后写赢"语义 | 第 2 份的 `break` 会跳回第 1 份 —— **编得过、跑错**，比现在的崩溃更糟 |
| B | 每份副本补一份**自己的**出口 label | 被跳过的副本不再执行 `step_ins` → 循环结束后读归纳变量可能差一次；且第 K 份自己的出口标签会变成死代码，语义论证不足 |
| **C（采用）** | 检测到无法改名的提前出口就**不展开** | 不展开只有性能损失、语义**严格不变**（与"嵌套循环不展开""hi 是调用结果不展开"同一条纪律） |

### 3.5 证据（修前 / 修后）

| 场景 | 修前 | 修后 |
|---|---|---|
| `dh1_break_unroll.qma` stage-0 编译 | **rc=1 + `KeyError: 'main.cstrd.5.u1'`** | **rc=0** |
| 同一产物运行 | —（编不出来） | `rc=7`、stdout 恰为 `alloc ok\n`、峰值 65 MB、0.13 s |
| 同一份源码 qlmc 编 elf / arm64 | rc=0、跑起来 rc=7 | **未变**（qlmc 无此 pass） |
| `tests/cstr_read_bound.qma.txt`（条 1 的夹具） | 同形 → 同样 KeyError | rc=0、rc=7 |

### 3.6 保守闸的代价（量化）

在 483 个 `.qma`（`tests/*` + `tests/selfhost/*` + `examples/*`）上统计
`opt_loop_unroll` 的接受/放弃次数（同一份语料、同一台机）：

| 版本 | 展开**接受** | 被闸**放弃** | 编不过的源码 |
|---|---|---|---|
| 基线（无闸） | **2** | 0 | 37 |
| 闸后（本轮） | **75** | 10 | 36 |

两件事同时成立：

1. **实际牺牲的展开 = 0**：全量 A/B（下面 §3.7）里没有任何一个"基线能编、
   产物逐字节不变"的用例因为闸而变慢/变化 —— 反过来说，被闸挡住的 10 次里
   **没有一次**是基线"成功且正确"的展开（基线那 2 次接受里 1 次是
   `t210_cstr_read.qma`，它正因此编不过）。
2. **闸后"接受"变多（2 → 75）是另一个效应**：基线在**前一个候选**上崩溃
   就直接终止整次编译，闸后不会崩溃，剩下的候选才轮得到被接受。所以 75 不是
   "闸放开了什么"，而是"崩溃消失后暴露出来的正常展开"。

### 3.7 全量 A/B（483 个 `.qma`，stage-0 `--target native`）

| 口径 | 基线 | 闸后 |
|---|---|---|
| 编得过 | 446 | **447** |
| 编不过 | 37 | **36** |
| 产物 md5 相同 | — | **430** |
| 产物 md5 不同 | — | **16** |
| 新变"编得过" | — | **1**（`tests/t210_cstr_read.qma`，正是本缺陷） |
| 新变"编不过"（回归） | — | **0** |

16 个 md5 变化的用例**全部**是"基线在展开中途崩溃/放弃、闸后正常展开"的
效应（`auto_vec_*` 6 个、`unroll_*` 4 个、`ifconv_b35like`、`inline_multisite2`、
`t86_mapstruct`、`selfhost/s4_agg`、`s11_import`、`s15_bitops`）——
它们在闸后仍然**编得过且跑对**（执行输出由 `qlmc_test` / `elf_diff` 覆盖），
差异面只落在"展开得更多"上。

### 3.8 为什么 qlmc 的产物字节**不受影响**

`opt_loop_unroll` **只存在于 stage-0**（`tools/stage0/qlm_opt.py`）；qlmc 的优化层
（`bootstrap/qlmc/qlmc.qma` 的 `_opt_*`）**没有**循环展开 pass。所以：

- qlmc 的产物字节：**零影响**（§3.7 的 A/B 只比 stage-0 产物；qlmc 侧
  `qlmc_test` 全量 0 FAIL、三端逐字节一致）；
- 自举 s1→s2→s3：走的是 qlmc 的优化层，不受 stage-0 改动影响；
- 受影响的只有"**用 stage-0 编出来的**产物"，而那正是这条缺陷的载体。

## 4. 门禁（硬性验收）

全部在本机实跑，日志在 `/tmp/r7c/*.log`。

| 门禁 | 命令 | 结果 |
|---|---|---|
| 自举 s1→s2→s3 | `wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe` → s1→s2→s3 | **s1 = s2 = s3 = `79e867f8f084d31adab849a1e8bdb60a`**（与发布编译器同 md5，即本轮 stage-0 改动**不影响 qlmc 自举**） |
| 主回归 | `python3 tests/qlmc_test.py --qlmc build/s2.exe` | **0 FAIL**（逐项判定数按仓库口径只记在 `docs/06-status.md`；本轮新增 `cstr_read 上界` 两条 + `DH1` 两条都在内） |
| ELF 差分 | `python3 tests/elf_diff.py` | **0 FAIL**（KNOWN-RED 0；逐项判定数同样只记在 `docs/06-status.md`） |
| `check_docs` | `python3 tools/dev/check_docs.py` | PASS（882 个 Markdown 文件） |
| `check_cases --strict --max-gap 108` | | **RATCHET PASS：108 个已知缺口 = 基线 108（没有新增）** |
| `check_bad` | `python3 tools/dev/check_bad.py` | PASS（115 个负向用例，0 单侧分叉） |
| `check_static_words` | | PASS（std 66 槽 / qlmc 19 个 `SW_*` 无冲突） |
| A64 门禁 | `bash tools/dev/run_a64_gates.sh --qlmc build/s2.exe` | **12/12 PASS**（a64_mem 41 / arch 22 / prologue 5 / gfx 25 / ucore 10 / str2int 48 / toml 64 / f64 44 / exec 302 / bss_align 40 / net 21 / epoll 10） |

### 4.1 三端逐字节（条 1 + DH1 的综合判据）

`tests/cstr_read_bound.qma.txt` 与 `tests/dh1_break_unroll.qma.txt` 两侧各编一遍，
stdout + rc 逐字节比较：

| 夹具 | stage-0 native | qlmc elf | qlmc arm64（qemu） |
|---|---|---|---|
| `cstr_read_bound` | `alloc ok` / rc=7 | `alloc ok` / rc=7 | —（A64 走 qlmc，qlmc 侧未变） |
| `dh1_break_unroll` | `alloc ok` / rc=7 | `alloc ok` / rc=7 | 同形 IR，qlmc 侧未变 |

## 5. 提交

| # | commit | 内容 | 一句话结论 |
|---|---|---|---|
| 1 | `c3dc7c39` | `fix(defects): cstr_read 上界两侧同口径（stage-0 补 64 MiB fail-fast）` | 条 1：stage-0 补 `CSTR_READ_MAX` / `EXIT 7`，与 qlmc 同码；三端 rc=7 逐字节一致 |
| 2 | `5af951ab` | `fix(defects): stage-0 展开器提前出口闸（DH1，编译期 KeyError → 编得过）` | DH1：保守闸 `_drop_unrenamed_exits`，修前 KeyError / 修后 rc=7，全量 A/B 0 回归 |

## 6. 遗留（诚实清单）

1. **DH1 的更优修法（方案 B）未做**：给每份副本补**自己的**出口 label，可以让
   "提前出口的循环"也照常展开（本次是放弃展开）。难点是要论证"被跳过的副本
   不执行 `step_ins` 时，结束后的归纳变量值是否用户可见"，本轮证据不足，
   按"保守优先"停在方案 C。
2. **`vec` 超大容量（条 4）**：本轮只做了侦察，未改。下一轮请先量
   `vec.new(1<<40)` / `vec.reserve` 的实际路径（`Vec` 头是 `[data][len][cap]`，
   `new(n)` 走 `__alloc(n*8+...)`，溢出点在 `n*8` 的乘法——需要一条"容量 *
   元素宽度不得溢出"的显式闸），再决定是否与 D5 同族一起修。
3. **`read_text` 契约（条 3）**：`docs/07-gaps.md` §4.3 的 4 MiB 是**历史条目**
   （v4.297 起 ELF 侧改成 `lseek(SEEK_END)` + 循环读，已无固定上限），
   现况与文档一致；本轮**未再改动**，下一轮如要收口"契约是否写清"，只需在
   `02-language.md` §7.4 补一句"不可 seek 输入 fail-fast（rc=1）"的判据夹具。
4. **D6 `.pdata`/`.xdata`**：维持"方案"级，未做。需要 PE 的异常目录
   （`.pdata` 的 `RUNTIME_FUNCTION` × N + `.xdata` 的 unwind info），
   且必须配 `--no-unwind` 开关 + 字节级 A/B（ELF/A64 产物零变化）。
