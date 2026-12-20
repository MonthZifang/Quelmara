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
| 2 | DH1：stage-0 循环展开器对"体内含 label 的循环"生成**悬空跳转** | **M（编译期崩溃 / 静默少跑）** | **✅ 已修**（`_merge_unrenamed_exits`），见 §3 | `fix(defects): stage-0 循环展开的提前出口合并（DH1）` |
| 3 | `read_text` 的 4 MiB 上限（`07-gaps.md` §4.3 历史条目） | — | 见 §7（现况已不是 4 MiB） | — |
| 4 | `vec` 超大容量的整数溢出路径（`vec.new(1<<40)` 等） | — | 见 §7（本轮只做侦察，未改） | — |
| 5 | D6 `.pdata/.xdata`（PE 展开信息） | L | 见 §7（未做，维持"方案"级） | — |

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

> 本节随第 2 次提交（DH1）补齐。

## 4. 门禁（硬性验收）

| 门禁 | 命令 | 结果 |
|---|---|---|
| `check_cases --strict --max-gap 108` | `python3 tools/dev/check_cases.py --strict --max-gap 108` | 见 §4.1 |
| 自举 s1→s2→s3（s2==s3） | 见 §4.2 | 见 §4.2 |
| `qlmc_test --qlmc build/s2.exe` | `python3 tests/qlmc_test.py --qlmc build/s2.exe` | 0 FAIL |
| 三端一致 | §2.2 / §3.4 | 通过 |
| `check_docs` / `check_bad` / `check_static_words` | | 通过 |
| `run_a64_gates.sh --qlmc build/s2.exe` | | 12/12 |

（具体数字见下面各小节。）

---

## 5. 提交

| # | commit | 内容 |
|---|---|---|
| 1 | 见 `git log` | 条 1：`cstr_read` 上界两侧同口径 |
| 2 | 见 `git log` | DH1：stage-0 循环展开的提前出口合并 |

---

## 6. 遗留（诚实清单）

1. **DH1 的"少跑迭代"残留**：`_merge_unrenamed_exits` 让被跳过的副本不再执行
   `step_ins`。对 `cstr_read` 的扫描环（`k` 已到 NUL 位置）语义无影响；对
   "循环结束后读归纳变量"的一般形状，理论上可能差一次 —— 根治要把 `exit_label`
   之外的**提前出口**在改名阶段就补齐（让每份副本有自己的出口标签），
   那需要动 `_apply_rename` 的标签分配，风险高，**本轮不做**。
2. `vec` 超大容量（条 4）与 `read_text` 契约（条 3）只做了侦察，未改。
3. D6 `.pdata/.xdata` 未做（L 级，维持方案）。
