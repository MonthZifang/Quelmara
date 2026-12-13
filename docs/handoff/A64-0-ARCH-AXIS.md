# A64-0 — 正交的 `arch` 轴（实施记录）

- 日期：2026-12-14
- 分支：`a640`（worktree `/root/Quelmara/wt-a640`），基线 `7d3e0ca`（v5.20.0）
- 前置：**v5.19 解锁** —— qlmc 能编成 x86-64 ELF 且不经 Wine 运行；此前
  "qlmc 自编自举"只能在 Wine/PE 上做
- 方案：`docs/handoff/P4-A64-EMISSION-PLAN.md` §3.0（A64-0 地基，2–3 人日）
- 影响面：`bootstrap/qlmc/qlmc.qma`（+147 / −10）；新增 `tests/a64_arch_test.py`、
  `tools/dev/product_ab.py`；`.github/workflows/ci.yml` 加一步
- **本版不含任何 AArch64 发射**（那是 A64-1，10–14 人日）

---

## 一、形状：`--target arm64` = ELF 容器语义 + `arch=2`

**不做 `target=3`。** 方案 §4.3 的实测理由是：qlmc 里只有 **33 处**
`target == 1` 的 ELF 语义分支；做成正交 arch 轴后 `--target arm64` 全部复用
这 33 处，做成第三容器则要逐个改。

| 轴 | 取值 | 谁在判 | 受影响的代码 |
|---|---|---|---|
| 容器 `target` | 0 PE32+ / 1 ELF64 / 2 Mach-O | `_cur_target()`、`fc.target`、`ctx.target` | 运行库/syscall 版本、容器写出 |
| 架构 `arch` | 1 x86-64 / 2 AArch64 | `_cur_arch()` | 只该影响发射器与（将来的）A64 容器/重定位 |

`--target arm64` 与前缀无关的映射：

```
--target elf   → tgt=1 arch=1    --target pe   → tgt=0 arch=1
--target arm64 → tgt=1 arch=2    --target aarch64 → tgt=1 arch=2
```

> 注意 `arm64` **不是**第三种容器：ELF 头、段、运行库的 syscall 版本全部照旧
> 走 `target == 1` 的那条路。

---

## 二、槽位从哪来：**没有新槽**，`arch` 打包进 `SW_TARGET` 的高位

### 先查的事实

`STATIC_SLOTS = 128` 而且编译器私有段（64..127）**一个不剩**：

```
64..73    MOD_ID / GT_TNAME / GT_BIND / GT_N / TARGET / SLOTLIM /
          HEAPMB / NOBOUNDS / TRACE / LOOPALIGN
74..121   泛型模板表（12 个模板 × 4 槽）
122..127  HOISTN / HOISTDC / OPTCHECK / STMTLINE / USESFREE / GT_EXPANDING
```

`tools/dev/check_static_words.py` 的 `QLMC_SLOT_NAMES` 就是这张表，它同时
**禁止**编译器私有槽落回 0..63（那段是目标程序 ABI）。所以方案 §3.0 建议的
"槽 73"在实施时已经不成立 —— 73 是 `SW_LOOPALIGN`。

### 三个候选与取舍

| 方案 | 代价 | 结论 |
|---|---|---|
| 扩 `STATIC_SLOTS` 到 129+ | 改三处常量（qlmc.qma / 门禁 / stage-0），而且**每个产物的 .bss 大小会变** → 直接破"x86 产物逐字节不变" | ❌ |
| `FnCtx` 加 `arch` 字段 | `_emit_ir(fc: FnCtx)` 是**按值收**结构体，加字段 = 这些函数的帧 +1 格；本版验收要求 `_emit_ir` / `_lower_builtin` 帧不变 | ❌ |
| **复用 `SW_TARGET` 的位段** | 读侧要按位取，写侧两个 setter 各自保留对方那一段 | ✅ 采用 |

### 编码

```
static_word(SW_TARGET)  =  容器(target) | (架构(arch) << 8)
     bit 0..7  容器：0 PE32+ / 1 ELF64 / 2 Mach-O
     bit 8..   架构：1 x86-64 / 2 AArch64（0 = 没设过，读成 x86-64）
```

```c
_cur_target()  =  load(SW_TARGET) & 0xFF          // 33 处 target==1 一行不改
_cur_arch()    =  load(SW_TARGET) >>> 8           // 0 兜底成 ARCH_X64
_set_target(t) =  store(t | (_cur_arch() << 8))   // 保留架构位
_set_arch(a)   =  store(_cur_target() | (a << 8)) // 保留容器位
```

`0` 兜底成 x86-64 是刻意的：`static_word` 初始为 0，而"没设过"必须等于
历史行为（单 ISA 后端），不能变成"未知架构"。

---

## 三、改了什么（4 处主改 + 2 处铺路）

| # | 位置 | 改动 |
|---|---|---|
| 1 | `_cur_arch()` / `_set_arch()` | 新 getter/setter（见上） |
| 2 | CLI（`main` 的 `--target` 分支） | `arm64` / `aarch64` → `tgt=1, arch=2`；其余目标显式 `arch=ARCH_X64` |
| 3 | `_emit_fn` **序言之前** | `if _cur_arch() == ARCH_A64 { _emit_fn_a64(fc); return }` |
| 4 | `_emit_fn_a64(fc)` | **stub**：4 行 `eprint` + `_die(2)` |
| 5 | `build_elf(..., e_machine)` | 机器号变参数（以前硬编码 `0x3E`）；入口只放 `EM_X86_64` 过 |
| 6 | `_bi_lower_target_arch` | 返回值从硬编码 `1` 改成 `_cur_arch()` |

### 为什么分派点在"整个函数"层，不在 IR 循环里

方案 §4.2 只要求"绕开 `_emit_ir`"，两种放法都满足；选序言之前是因为：

1. A64 要换的是**整个序言/尾声**（x29/x30、x19-x28、16B 栈对齐），不是
   逐条 IR 的替换 —— 接缝天然在函数这一层；
2. A64-0 的 stub 在**发出任何字节之前**就退出，不会有人拿到半截 x86 序言；
3. A64-1 只需把 `_emit_fn_a64` 从 stub 换成"序言 + 逐条 `_emit_ir_a64` +
   尾声"，`_emit_fn` 与 **`_emit_ir` 一行都不用再动**。

### 两道闸（不是一道）

| 输入 | 谁拦 | 结果 |
|---|---|---|
| 有函数的源 | `_emit_fn` → `_emit_fn_a64` stub | rc=2、无产物、诊断点名 A64-0 |
| 无函数可发射（`-lib` 的纯常量模块） | `build_elf` 的 `e_machine != EM_X86_64` | rc=2、无产物（否则会写出 x86 容器冒充 arm64） |
| 空源 | qlmc 既有校验（"源文件里没有函数"） | rc=2、无产物 |

第二道闸的必要性：如果只在发射器拦，"没有函数"的输入会**绕过**发射器直接
落到容器写出 —— 那正好是"静默产出冒充文件"的形态。

---

## 四、实测证据

编译器 SHA（本机，`build/a640/`）：

| 用途 | 文件 | sha256 |
|---|---|---|
| 改动前（HEAD 源，stage-0 编 PE → Wine 编 ELF） | `qlmc_elf_base` | `da1dd3ba8bc4…` |
| 改动后（旧编译器编新源） | `qlmc_elf_new` | `6823691590c1…` |
| 改动后 PE（给 `qlmc_test` / Wine 用） | `qlmc_new.exe` | `c082b2da137b…` |

### 4.1 x86-64 产物逐字节不变（判据 1）

`tools/dev/product_ab.py --base qlmc_elf_base --new qlmc_elf_new`，每侧 `-j 1`。

**第一轮**：115 个 `tests/selfhost/*.qma` × `{pe, elf}`

| 容器 | 逐字节相同 | 两侧同拒（平台边界） | 差异 |
|---|---:|---:|---:|
| PE | 109 | 6 | **0** |
| ELF | 106 | 9 | **0** |

**第二轮（扩面）**：再加 `examples/*.qma` 与 `tests/*.qma`，共 365 个夹具 × `{pe, elf}`

| 容器 | 逐字节相同 | 两侧同拒 | 差异 |
|---|---:|---:|---:|
| PE | 287 | 78 | **0** |
| ELF | 269 | 96 | **0** |

第二轮是**超集**（含第一轮的 115 个）：**556 组产物逐字节相同、0 组差异**
（其余是"两侧都拒绝"：平台边界，或本来就是故意非法的夹具 —— 两侧行为一致）。

**工具本身也验证过会红**：同一工具把 A 侧换成 stage-0 的 `qlm_cli.py`，
2/2 夹具判"字节不同"（`83d539e1…` vs `8cc40230…`）—— 它真的在比字节，
不是恒绿。

### 4.2 `--target arm64` 的行为（判据 2）

| | 改动前 | 改动后 |
|---|---|---|
| 接受与否 | CLI **直接拒绝**：`--target 只支持 pe / elf / macho` | **接受**（arch=2），在发射器报未实现 |
| rc | 2 | 2 |
| 产物 | 无 | 无 |
| 诊断 | 一行，没说是哪一层缺 | 4 行，点名 `发射层尚未实现` / A64-0 / A64-1..4 |
| `irdump --target arm64` | rc=2（CLI 拒绝） | **rc=0**，`target_arch()` 降级成 `CONST 2` |
| 失败层 | CLI | **发射器**（A64-1 只需替换这一个 stub） |

实测输出：

```
$ qlmc build examples/fib.qma --target arm64 -o /tmp/x
qlmc: --target arm64 的发射层尚未实现（A64-0 只落地了 arch 轴骨架）
       ELF 容器语义已按 arch 轴复用，但 AArch64 指令编码、
       帧/ABI（x29/x30、x19-x28）、运行库与 syscall 层属于 A64-1..A64-4。
       明确报未实现，不产出 x86-64 产物冒充 arm64。
$ echo $?   # 2    且 /tmp/x 不存在
```

### 4.3 帧（判据 6）

两份 `irdump` 全量清单对比：**HEAD 源**（753 函数，由改动前编译器解析）
vs **改后源**（757 函数，由改后编译器解析）：

| 函数 | HEAD | 改后 | 说明 |
|---|---:|---:|---|
| `_emit_ir` | 3008B / **372 格** | 3008B / **372 格** | **一字不变**（IR 条数也不变） |
| `_lower_builtin` | 536B / **63 格** | 536B / **63 格** | **一字不变** |
| `lex` | 496B / 58 格 | 496B / 58 格 | 不变 |
| `parse` | 2712B / 335 格 | 2712B / 335 格 | 不变 |
| `_emit_fn` | 480B / 56 格 | 480B / 56 格 | 帧不变（IR 586→596，加了 arch 分支） |
| `main` | 2072B | 2080B | +1 格（`arch` 局部） |
| `build_elf` | 56B | 144B | +11 格（第二道闸的诊断） |
| `_set_target` | 32B | 40B | +1 格（调 `_cur_arch()`） |
| `_bi_lower_target_arch` | 328B | 336B | +1 格 |

`check_frame_slots.py` 活跑（`--qlmc build/a640/qlmc_new.exe`，默认四个函数）：
`_lower_builtin` 63 / `_emit_ir` 372 / `lex` 58 / `parse` 335，**PASS**。

### 4.4 ELF 侧不动点（顺带，v5.19 的链路仍在）

四个二进制同 sha（`6823691590c1…`，1,259,766 B）：旧编译器编新源、
新编译器编新源、再编一次、以及 `-j1` 版本。即 **ELF 侧不动点 + `-j auto`
== `-j1`** 在新源上成立。

---

## 五、验收（判据 → 结果）

| 判据 | 结果 |
|---|---|
| x86-64 产物逐字节不变 | ✅ 215 组相同 / 0 差异（15 组两侧同拒） |
| `--target arm64` 明确报未实现 + rc=2 + 无产物 | ✅ 有函数 / `-lib` / 空源三条路径都验过 |
| `qlmc_test` | ✅ 383 条检查全过、0 失败（**改动前 383/0、改动后 383/0** —— 计数与基线一字不差；任务书里的 377 是 v5.19 时代的旧数） |
| `bootstrap --strict` | ✅ [1] stage-2 / [2] 109 组逐字节 / [2.5] 错误路径 / [3] 不动点 / [3.5] auto==j1 |
| 文本门禁 | ✅ check_names / check_origin / check_docs / check_cases（含 `--self-test`）/ backlog_status（含 `--self-test`）/ check_builtin_arity / check_op_names / check_static_words / check_type_annot / check_std_import 全 PASS |
| `check_frame_slots.py` 活跑 | ✅ PASS（`_emit_ir` 372、`_lower_builtin` 63 未动） |

---

## 六、边界（本版**没有**做的事）

- **不写任何 A64 发射**：不加编码器、不加 `_emit_ir_a64`、不加 A64 运行库。
- **`build_elf` 仍只实现 x86-64**：入口/基址/`rel32` 回填、单 PT_LOAD 都是
  x86 形状；参数只是先把签名铺好。
- **不动 `VERSION`** / `tools/stage0/qlm_cli.py` 的 `VERSION` 常量（发版统一改）。
- **不做 PIE/16KB 页**（A64-4 的独立开关）。
- **`target_os()` 没动**：A64 上它仍是原来的语义（不属于 arch 轴）。
- **stage-0 没有 `--target arm64` 的对应实现变化**：它的 AArch64 后端早就有
  （`tools/stage0/qlm_arm64*.py`），本版不与它对齐产物（A64-1 才做差分）。

---

## 七、A64-1 的接缝清单（下一步只需替换这些）

| # | 接缝 | 现状 |
|---|---|---|
| 1 | `_emit_fn_a64(fc)` | stub → 换成序言（x29/x30、x19-x28）+ `_emit_ir_a64` + 尾声 |
| 2 | `_emit_ir_a64` | 不存在（新函数族，各吃自己的 416 格预算） |
| 3 | `build_elf` 的 arch 分叉 | 只有 x86-64；要加 A64 入口、ADRP+ADD 两字回填、`B imm26`/`B.cond imm19` |
| 4 | `resolve_seq` / `resolve_fn` / `_patch32` | 只认 4 字节 rel32，A64 回填器需要新的 `Fix` kind |
| 5 | `_cur_e_machine()` | 已返回 183，但下游 `build_elf` 会拒绝 —— A64-1 拆掉这道闸 |
| 6 | `_lower_builtin_a64` | 不存在（按方案用返回 −2 的委托模式） |
| 7 | `tests/a64_arch_test.py` 判据 1/2/3 | 要改成"A64 产物 `e_machine=183` + qemu 真跑"，而不是"必须被拒绝" |

---

## 八、怎么用这两个新工具

```bash
# arch 轴门禁（PE 走 wine / 静态 ELF 直接跑）
python tests/a64_arch_test.py --qlmc build/qlmc.exe
python tests/a64_arch_test.py --qlmc build/a640/qlmc_elf
python tests/a64_arch_test.py --self-test        # 不需要真编译器

# 产物 A/B：任何"不该改 x86 产物"的改动都能用
python tools/dev/product_ab.py --base <旧 qlmc> --new <新 qlmc>
python tools/dev/product_ab.py --base <旧> --new <新> --targets pe
python tools/dev/product_ab.py --base <旧> --new <新> --include 'examples/*.qma'
```

`product_ab.py` 的判据是 `(rc, 产物 sha256)`；两侧都 rc≠0 记为
`both-rejected`（平台边界，不是回归），rc 不同或字节不同才判红。
