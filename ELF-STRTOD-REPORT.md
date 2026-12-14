# ELF-STRTOD-REPORT —— x86-64 ELF 运行库补上运行时十进制 f64 解析（`__fparse`）

- 工作树：`/root/Quelmara/wt-strtod`（分支 `strtod`，基于 master `0a84bb9`）
- 任务：M30 / `docs/07-gaps.md` §4.6b —— `tests/elf_diff.py` 唯一长期已知红
  `s22_f64print`
- VERSION **未改**（`5.56.0`）；未 push；本文所有命令都在本工作树复跑过
- 交付：`bootstrap/qlmc/qlmc.qma`（运行库 + lowering）、
  `bootstrap/qlmc/fparse_elf.S`（手写汇编源）、`tests/elf_diff.py`（棘轮清零）、
  `docs/07-gaps.md` §4.6b、本报告

## 0. 结论（TL;DR）

| 判据 | 结果 |
|---|---|
| `s22_f64print`：stage-0 native / qlmc PE / qlmc ELF | stdout **逐字节相同**（173 B，md5 `2157…`），三者 rc=0 |
| `tests/elf_diff.py s22_f64print` | **PASS**（`1/257`）；`KNOWN_RED` 已清空 |
| `tests/elf_diff.py` 全量 | **通过 253 项 SKIP 4 项 KNOWN-RED 0 项 失败 0 项**（257/257，rc=0；见 §3.3） |
| `tools/dev/check_bad.py` | **PASS**：102/102 负向用例两侧按预期编不过（36 条两侧同文） |
| `tools/dev/product_ab.py` | PE **0 差异**；ELF 唯一差异 = `s22_f64print`（rc 2→0，本次目标）；删掉该例后 116 夹具 ×2 目标 **PASS** |
| 冷编不动点 | stage-1 = stage-2 = stage-3 = `803e881b…`（1545578 B） |
| 注释扰动 | 产物 md5 与未扰动**完全相同** |
| A64 | `tests/a64_arch_test.py` 通过 11 项 失败 0 项；A64 仍按旧口径拒绝运行期 f64 字面量 |
| `std/f64.qma` / `std/math.qma` `--target elf -lib` | 可编（20428 B / 25419 B），修前硬失败 |

## 1. 复现与根因（修前原样输出）

```console
$ wine build/qlmc.exe build tests/selfhost/s22_f64print.qma --target elf -o /tmp/s22
qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 ELF 后端没有运行时 strtod
  剩余三类：① 有效数字超过约 16 位（|m| > 2^53，如 123456789.123456789）
            ② 正指数使 5^r 溢出 64 位（如 1e300；负指数现在任意位数都支持）
            ③ 十进制指数超过 400
  绕过：用 std/f64 的 f64_parse("...")，或改写成可折叠的字面量
  见 docs/07-gaps.md §4.6b
```

`s22_f64print` 里恰好有两条编译期折不了的字面量：
`123456789.123456789`（18 位有效数字）与 `1e300`（正指数 `5^r` 溢出 64 位）。

链路（代码事实，不是猜测）：

1. `_primary` 对 `T_FNUM` 先调 `_f64_bits(t.s)` 试图编译期算位模式，
   算不出（返回 −1）时节点 `c=0`；
2. `_lower_expr` 的 `E_FNUM` 分支：`c=1` 进帧常量槽，`c=0` 落 `RT_FPARSE`；
3. `RT_FPARSE` 的实现 `_gen_fparse` 是 `call [rip+I_STRTOD]`（msvcrt `strtod`）
   —— 手写机器码里直接发的 IAT 引用；
4. ELF 没有 IAT 表，`FK_IAT` 回填成 0 → `call [rip+0]` → 跳到文件头 → SIGSEGV。
   v4.243 起在 lowering 层把这类字面量改成**编译期拒绝**（上一节那条诊断）。

注意：v4.258 之后**负十进制指数**（`1e-19`…`1e-400`、次正规、下溢）已经全部
编译期折叠，ELF 侧的残余只有上面三类 + 非法字面量形态。

## 2. 修法

### 2.1 接线：`RT_FPARSE` 在 x86-64 ELF 上换成手写实现

- **`_gen_fparse` 一字未改**（PE 的 `strtod` 版本照旧无条件发射）：这样
  **PE 产物字节不变**，且 ELF 产物里这段仍是原来的死数据，布局也不变。
- 新增 `_gen_fparse_elf(ctx)`：把手写机器码 `__fparse`（见 2.2）追加到
  **用户函数之后**（与 `RT_NOWN` / `mem_move` 同一手法），并覆盖
  `rt_pos[RT_FPARSE]`。用户函数里的 `FK_RT` 回填在 `resolve_fn` 时才取值，
  所以"后发"不影响正确性。
- **只在程序真的引用 `RT_FPARSE` 时才发**：判据复用 A64 块 3 的
  `_a64_rt_used(arb, nfunc, RT_FPARSE)`（扫每函数 fix 表，x86/A64 两种 kind
  编码都认）。于是不用运行期 f64 解析的 ELF 产物**一个字节都不变**
  （product_ab 的 ELF 107 组逐字节相同即证据）。
- lowering：`E_FNUM` 的 `c=0` 分支从 `if fc.target == 1` 改为
  `if fc.target == 1 && _cur_arch() == ARCH_A64` —— **只放行 x86-64 ELF**；
  A64 运行库没有 f64 例程（`_a64_rt_supported` 不含 `RT_FPARSE`），继续拒绝。

### 2.2 `__fparse`：自包含手写机器码

源汇编在 `bootstrap/qlmc/fparse_elf.S`（274 行，含逐行注释）。

```console
$ gcc -c -O0 fparse_elf.S -o /tmp/fparse_elf.o
$ objcopy -O binary --only-section=.text /tmp/fparse_elf.o /tmp/fparse_elf.bin
$ sha256sum /tmp/fparse_elf.bin
35e4a14e4266789bc957aeb6f54ae592f720109f25bb249d426f65c3d5f5ea88  /tmp/fparse_elf.bin
```

672 B = 0x2a0：

| 偏移 | 内容 |
|---|---|
| `0x000..0x1d0` | 代码（`ret` 在 `0x1d0`） |
| `0x1d1..0x1d7` | 8 字节对齐填充（NOP） |
| `0x1d8..0x28f` | `10^0..10^22` 的 **精确** double 常量表（184 B） |
| `0x290` | `1e22`（精确 double） |
| `0x298` | `2^63`（精确 double） |

字节按 8 字节一组（小端）嵌进 qlmc：`_fparse_elf_blob0..3`（四段各
21/21/21/20 条 `v.push` —— 83 条挤一个函数会顶爆 416 帧槽，qlmc 自编时报
`需要 417 个槽`），`_gen_fparse_elf` 用 `_fparse_elf_put` 逐字节展开。
**整段平移不破坏任何 RIP 相对引用**（相对距离不变，无需回填）；
已实测产物内嵌字节与本 .S 汇编结果**逐字节相同**。

语义（对齐 PE 侧 msvcrt `strtod`）：

- 可选符号、整数位、小数位、`e|E` + 可选符号 + 数字；
- **解析最长合法前缀**：尾部非法字符不影响已解析部分（PE 的 `strtod` 行为，
  见 §3.9 的 `1_000.5` 等）；指数部分没有数字时回退（`1e` → 1）；
- `-0.0` 保留负零位模式；**一个数字都没有**时给 ±0.0（**保留符号位**：
  `-` 后无数字给 -0.0，而 glibc `strtod` 给 +0.0 —— 语言字面量不可能只有
  符号，这条只在 C 级对照里可达）；
- 与 `strtod` 的已知差异仅限**不可达形态**：`nan` / `inf` / 十六进制浮点
  不实现（词法层不会把它们变成 `T_FNUM`）；
- 数值：前 **19 位**有效数字进 u64 尾数；超出的位数截断（丢掉的整数位折进
  十进制指数）；`mant` 可能 ≥ 2^63，用 `btr`/`fadd 2^63` 拆成两段精确装载；
- 标度在 **x87 80 位扩展精度**里做：`|exp10| ≤ 22` 时乘/除一次精确的
  `10^k`；更大指数按 `1e22` 分块（`10^22` 也是精确 double），直到余数 ≤ 22；
- 溢出 → `fstp m64` 得 ±inf；`|exp10| > 400` 直接短路 ±inf/±0；
  下溢/次正规由 `fstp m64` 按 IEEE 默认舍入处理；
- **不调任何外部函数**、不碰 SSE / xmm、不碰 R12–R15；进门
  `push rsi/rdi/rbx`、出门恢复；x87 栈进门出门都为空；
- 实参约定与 qlmc 运行库其余例程一致：`rcx = 文本`、`rdx = 目标槽`，返回 `eax=0`。

## 3. 验证

### 3.1 机器码级：对 glibc `strtod` 逐位对拍（脱离 qlmc）

C 夹具直接 `call __fparse`，把结果与 `strtod` 的 64 位位模式比较：

| 语料 | 用例数 | 差异数 | 差异率 | 最大 ulp |
|---|---|---|---|---|
| 固定语料（s22 两条 + 边界/次正规/±0/±inf/最大最小 double 等 56 条） | 56 | **0** | 0 | 0 |
| 随机（1–25 位数字 / 可选小数 / 可选指数 / 可选 `_` 与尾部垃圾） | 200 062 | 70 | 0.035% | 1 |
| ≤19 位有效数字，`|exp10| ≤ 22` | 400 000 | 43 | 0.0108% | 1 |
| ≤15 位有效数字，`|exp10| ≤ 22` | 400 000 | 31 | 0.0078% | 1 |
| ≤19 位有效数字，`|exp10| ≤ 308` | 400 000 | 106 | 0.0265% | 1 |

关键位模式（与 Python `float()` / glibc `strtod` 相同）：

| 文本 | IEEE 位模式 |
|---|---|
| `123456789.123456789`（s22） | `419d6f34547e6b75` |
| `1e300`（s22） | `7e37e43c8800759c` |
| `1e-300` | `01a56e1fc2f8f359` |
| `1.7976931348623157e308`（最大 double） | `7fefffffffffffff` |
| `4.9406564584124654e-324`（最小次正规） | `0000000000000001` |
| `-0.0` | `8000000000000000` |

差异全部是 **1 ulp**，来源见 §4（80 位扩展精度的二次舍入）。

### 3.2 s22 三格

| 格 | 产物 | rc | stdout md5 | 字节 |
|---|---|---|---|---|
| stage-0 `--target native` | `s22_native_s0`（12571 B，md5 `1d0afba7…`） | 0 | `2157a8acc9adac5375b7245da3e4ba7f` | 173 |
| qlmc `--target win` | `s22_win_new.exe`（13312 B，md5 `2efe0ac9…`） | 0 | 同上 | 173 |
| qlmc `--target elf` | `s22_elf_new`（13749 B，md5 `abe66f74…`） | 0 | 同上 | 173 |

即 **逐字节相同**，24 行输出含 `123456789.123457`、`1e+300`、
`999999999999.000064`、`9e-7` 等全部一致。

### 3.3 `tests/elf_diff.py` 全量

```console
$ WINEPREFIX=… python3 tests/elf_diff.py
----------------------------------------------------
通过 253 项 SKIP 4 项 KNOWN-RED 0 项 失败 0 项（用例 257/257）
EXIT=0
```

SKIP 的 4 条全是"两侧都编不出 ELF"的 `@ffi` 结构夹具
（`s12_ffi` / `cb_thread` / `cb_wait` / `cb_timer`），与本次改动无关
（`judge_build` 的口径：两侧都拒绝 → SKIP，不算失败）。

- 修前：`s22_f64print` 是 `KNOWN_RED` 里唯一一条（`--allow-known-red` 才不记失败）；
- 修后：`KNOWN_RED = {}`，`s22_f64print` 直接 **PASS**。
  棘轮语义保留：往表里新塞条目时 CI 会因"已知红通过 → `[FIXED]` → FAIL"
  强制清理，不会变成黑洞。

### 3.4 `tools/dev/check_bad.py`

```console
$ python3 tools/dev/check_bad.py
PASS：102 个负向用例全部在两侧按预期编不过（其中 36 个两侧正文逐字相同，
已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
EXIT=0
```

f64 相关负向用例（`parfor_f64_*` 共 8 条）全部仍两侧拒绝，文案未变；
`NEGATIVE_BOTH_SIDES` 无新增/失效。

### 3.5 `tools/dev/product_ab.py`（x86 产物 A/B）

base = 主树最终 PE（md5 `f8e81148…`），new = 本次源码编出的 PE
（md5 `41340804…`）：

```console
# ① 默认夹具（tests/selfhost/*.qma，117 例）
$ python3 tools/dev/product_ab.py --base <base> --new <new>
  [pe] 逐字节相同 110 组、两侧同拒 7 组、差异 0 组        ← PE 完全不变
  [elf] 逐字节相同 107 组、两侧同拒 9 组、差异 1 组        ← 唯一差异 = s22（rc 2→0）

# ② 补跑全部顶层 tests/*.qma（243 例，覆盖非 selfhost 夹具）
$ python3 tools/dev/product_ab.py --base <base> --new <new> --glob 'tests/*.qma'
  [pe] 逐字节相同 184 组、两侧同拒 59 组、差异 0 组
  [elf] 逐字节相同 176 组、两侧同拒 66 组、差异 1 组        ← 唯一差异 = t64_math（rc 2→0）

# ③ 去掉 s22 的 selfhost 116 例（干净 PASS 记录）
$ python3 tools/dev/product_ab.py --base <base> --new <new> --glob '<除 s22 的 116 例>'
  [pe] 逐字节相同 109 组、两侧同拒 7 组、差异 0 组
  [elf] 逐字节相同 107 组、两侧同拒 9 组、差异 0 组
product_ab: PASS（x86 产物逐字节不变）
```

**两组扫描合计只有 2 条差异，都是"从编不出变成编出"**：

* `s22_f64print`：本次目标；
* `t64_math`：它 `import std/math`，而 `std/math` 之前正是被"ELF 无运行时
  f64 解析"卡住（M30 连带面）；现在 `--target elf` 可编可跑，且
  `tests/t64_math.qma` 的 stage-0 native 与 qlmc ELF **stdout md5 相同**
  （`271b79aa…`，rc=0）。

其余 **577 组两侧都能编的产物逐字节相同**（PE 294 组 + ELF 283 组）；
另有 141 组两侧同拒，rc 也相同。

### 3.6 冷编不动点 + 注释扰动

```console
$ /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o cold1   # v5.54 基线
$ ./cold1 build bootstrap/qlmc/qlmc.qma --target elf -o cold2
$ ./cold2 build bootstrap/qlmc/qlmc.qma --target elf -o cold3
803e881b10545242b42b4f49a5bc3417  cold1 / cold2 / cold3   （1545578 B，全同）
```

- 与"主树 PE（`f8e81148…`）编同一份源码"得到的编译器 md5 也相同；
- **注释扰动**：在 `_fparse_elf_blob0` / `_fparse_elf_put` / `_gen_fparse_elf`
  前各插一行注释后冷编，产物 md5 仍为 `803e881b…`；
  把源码复制到别的路径再编，产物 md5 也相同（注释/路径零影响）。

### 3.7 A64 不退化

```console
$ python3 tests/a64_arch_test.py --qlmc build/qlmc.exe
通过 11 项 失败 0 项
```

- A64 运行库、`--target elf`/`pe` 容器、`target_arch()` 六条判据全 PASS；
- 运行期 f64 字面量在 A64 上仍**编译期拒绝**（诊断改为点名 AArch64，
  不再说"ELF 后端没有运行时 strtod"）：`1e300` → rc=2、无产物。

### 3.8 `std/f64` / `std/math` 的 ELF 编译（M30 的连带面）

```console
$ qlmc build std/f64.qma  --target elf -lib -o f64.bin    # 20428 B
$ qlmc build std/math.qma --target elf -lib -o math.bin   # 25419 B
```

修前两条都是"f64 字面量算不出 + 无运行时 strtod"硬失败。

`tools/dev/check_std_elf_lib.py` 的棘轮同步：两条从"已知不支持"升级到
"必过"（62 必过 / 12 已声明，`REQUIRED_FLOOR=62`，`--self-test` 31/31 PASS，
CI `--strict --max-gap 12`）。该门禁当前仍报 **4 个 gfx 模块未分档**
（`std/gfx*.qma` / `std/x11.qma`）—— 用基线编译器 `f8e81148…` 复跑同样报这
4 条，**是 master 上的既有红**（不属本次范围），本次只把自己的两条棘轮
越界修掉。

### 3.9 非法/边角形态：ELF == PE（与 stage-0 的既有词法分叉另记）

| 字面量 | stage-0 native | qlmc PE | qlmc ELF |
|---|---|---|---|
| `1_000.5` | 1000.5 | 1 | 1 |
| `1.2.3` | 编不出 | 1.23 | 1.23 |
| `1e` | 编不出 | 1 | 1 |
| `1.5e+` | 编不出 | 1.5 | 1.5 |
| `1e999999999` | inf | inf | inf |
| `1e-999999999` | 0 | 0 | 0 |
| `-0.0` | 0 | 0 | 0 |
| `1e+5x` | 编不出 | 编不出 | 编不出 |

即"解析最长合法前缀、无数字给 0、无诊断"是 **PE 侧 `strtod` 的既有语义**，
ELF 现在与 PE 完全一致。`1_000.5` 的 stage-0 分叉（1000.5 vs 1.0）是
**词法层**的既存跨编译器差异（qlmc 的 `_f64_bits` 看到原文里的 `_` 就回退，
PE 一直如此），不在本次范围内，也不因本次改动扩大。

## 4. 未做到 / 精度边界（诚实清单）

1. **不是正确舍入（对所有输入）**：x87 扩展精度只有 64 位有效位，
   `mant × 10^k` 先舍到 64 位、再 `fstp m64` 舍到 53 位，是**二次舍入**。
   随机对拍差异率：全随机 0.035%、≤19 位且 `|exp10|≤22` 0.0108%，
   **恒为 1 ulp**，且都出现在"真值恰好贴近 double 舍入边界"的输入上。
   要消掉得做 128 位整数精确换算（big-int 正确舍入），本次没做。
2. **>19 位有效数字按截断**（多余位不参与舍入）：相对误差 ≤ 1e-19，
   远小于 double 的半 ulp（2^-54），但理论上仍可能改变 1 ulp。
3. **极端指数/次正规**：`|exp10| > 400` 直接给 ±inf/±0（IEEE 语义正确）；
   次正规区间的二次舍入可能差 1 ulp（抽测的 `4.94e-324`、`1e-320`、
   `2.2250738585072014e-308` 与 strtod 一致）。
4. **`inf` / `nan` / 十六进制浮点**不经 `__fparse`：字面量在词法层就不是
   `T_FNUM`，不可达；不额外支持。
5. **没有 fail-fast 诊断**：PE 的 `strtod` 对非法输入不报错（解析最长前缀），
   ELF 为保持与 PE 逐字节一致，也没有新增诊断。若将来要求非法字面量报错，
   应在**词法/lowering** 层做（两侧同时改），而不是运行期。
6. **AArch64 不做**：A64 没有 f64 运行库（`RT_FPARSE` 不在
   `_a64_rt_supported`），继续在 lowering 期拒绝。
7. **性能未专门优化**：`__fparse` 只在"每函数每字面量第一次求值"时跑一次
   （v2.47 的缓存标志未动），没有逐迭代开销；本次没做微基准。

## 5. 改动文件与复跑命令

改动文件：

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | 新增 `_fparse_elf_blob0..3` / `_fparse_elf_put` / `_gen_fparse_elf`；`_emit_runtime` 末尾按需发射；`E_FNUM` lowering 只对 A64 拒绝；注释同步 |
| `bootstrap/qlmc/fparse_elf.S` | 手写 `__fparse` 源汇编（672 B 机器码的唯一事实来源，sha256 见 §2.2） |
| `tests/elf_diff.py` | `KNOWN_RED` 清空（s22 棘轮转绿删除）；文档段同步 |
| `tools/dev/check_std_elf_lib.py` | `std/f64`、`std/math` 从已知不支持升级到必过（62/12，`REQUIRED_FLOOR=62`）；自测同步 |
| `.github/workflows/ci.yml` | std ELF lib 门禁：62 必过 / 12 已声明，`--max-gap 12` |
| `docs/07-gaps.md` | §4.6b 标已修 + 入口 + 精度边界；§4.6 与 §7 表⑦ 同步 |

复跑：

```bash
# 1) 用基线编译器冷编出含本次改动的原生编译器
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/qlmc_new
# 2) 单例 / 全量 ELF 差分
python3 tests/elf_diff.py s22_f64print
python3 tests/elf_diff.py
# 3) 负向用例 / 产物 A/B / 冷编不动点
python3 tools/dev/check_bad.py
python3 tools/dev/product_ab.py --base <旧 qlmc> --new <新 qlmc>
# 4) 机器码级对拍（对 glibc strtod；夹具见报告正文 §3.1）
gcc -c -O0 bootstrap/qlmc/fparse_elf.S -o /tmp/fparse_elf.o
```

## 6. 版本纪律

- `VERSION` **未改**（`5.56.0`）；未 push；只在本工作树提交。
- 提交：见 `git log` 的 `feat(elf): …` 一条（源码/文档/测试）+ 本报告。
- 未触碰主树、其它 `wt-*`。
