# STD-F64-ELF-REPORT —— std/f64 去 19 位字面量残差（M30 / §4.6b）：ELF/PE 可编、IR 无 RT_FPARSE

- 工作树：`/root/Quelmara/wt-f64std`（分支 `f64std`，基于 master `a9645ce`）
- 任务：task-24 —— `import std.f64` 的 19 位字面量残差（`std/f64.qma:162` 一带），
  目标锚 M30 / 三端 std 兼容
- VERSION **未改**（`5.57.0`）；未 push；未碰主检出与其它工作树
- 交付：`std/f64.qma`、`tests/f64_elf.qma`（新）、`tests/f64_elf_test.py`（新）、
  `tests/qlmc_test.py`（CASES 末尾 **+1 行**，lead 明确授权）、本报告

## 0. 结论（TL;DR）

| 判据 | 结果 |
|---|---|
| `--target elf` 编 `tests/f64_elf.qma`（`import std.f64`） | **rc=0**，产物 21238 B（ELF64） |
| `--target win` 同夹具 | rc=0，产物 21504 B（PE32+） |
| ELF / PE **stdout + rc** | **逐字节相同**：201 B（md5 `4b2d5ee88daf48a12bff2a96d01eef26`），rc 0/0 |
| 与 stage-0 native golden | **18/18 行逐字节相同**（当场用 stage-0 重编复核，不是抄表） |
| `f64_parse` / `f64_repr` 公开函数 | 10 条 + 6 条实测（另 `f64_finite` 2 条；见 §3） |
| IR 门禁 | 17 个函数中 `CALLRT imm=15`（RT_FPARSE）**= 0**；修前 `_decompose` 稳定有 1 个 |
| arm64 | **不再报 M30 字面量拒绝**；块 7（A64 f64）未落地 → `尚未实现 opcode 68` 记 SKIP |
| `check_bad` | **102/102 PASS**（36 条两侧同文，0 条单侧分叉） |
| `check_docs` | PASS（714 个 Markdown） |
| `check_static_words` | PASS（std 66 槽 / qlmc 19 个 `SW_*`，共 128 可用） |
| `check_cases --strict --max-gap 108` | **PASS：108/108**（新夹具已进 CASES，缺口不增） |
| x86 A/B（旧/新 std，同一 qlmc） | 5 个确定性夹具 stdout 逐字节相同；`p0_bench` 只差计时数字 |
| 冷编不动点 | **PASS**：stage-2 == stage-3，sha256 `89ccfb5d…`（1532416 B） |
| 编译器本体 | 冷编 stage-2 与 `build/qlmc.exe` **md5 相同**（`6d48d627…`）——本次没改编译器 |

## 1. 复现（修前，真实输出）

### 1.1 先纠正任务书里的历史前提：ELF x86 侧在 HEAD 已经能编

任务书写于 A64-F64-DESIGN 成稿时（ELF 没有运行时 f64 解析）。但 master 上
`e364810`（ELF-STRTOD：手写 `__fparse`）已经落地，所以**分支起点 a9645ce 上
`--target elf` 编 `import std.f64` 的夹具是 rc=0**。实测（std 仍是修前版本）：

```console
$ wine build/qlmc.exe build /tmp/f64s/f1.qma --target elf -o /tmp/f64before/f1.elf
[qlmc] /tmp/f64s/f1.qma -> /tmp/f64before/f1.elf  (21373 字节, 子集 S12)  ...  -j1
$ /tmp/f64before/f1.elf
2.5
-125
3.14159265358979
9.99988867182683e-321
true
```

`--target elf` 的 **stderr 为空**，rc=0。也就是说：任务书说的"ELF 编不过"
在 x86-64 ELF 上已被 ELF-STRTOD 这一版改成了"**能编，但每个 import 的程序
都多背一次运行期 strtod**"。残差没有消失，只是从"硬失败"变成了"运行期依赖"。

### 1.2 残差的两种真实可见形态

**(a) arm64：仍是硬拒绝。** 同一条 19 位字面量单独编，ELF 放行、arm64 `rc=2`：

```console
$ wine build/qlmc.exe build lit1.qma --target arm64 -o lit1.a64
qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 AArch64 后端没有运行时 f64 解析
  绕过：用 std/f64 的 f64_parse("...")，或改写成可折叠的字面量
  见 docs/07-gaps.md §4.6b
[rc=2]
```

（对完整的 `import std.f64` 夹具，arm64 会更早停在 `尚未实现 opcode 68`
——`f64_parse` 的 `to_float`——因为块 7 尚未落地，字面量诊断被它挡住；
单字面量夹具才看得到上面这条。）

**(b) x86 ELF：IR 里实打实有 RT_FPARSE。** `irdump` 修前（`std/f64.qma:162`）：

```
=== fn _decompose  ir=61  vregs=36  frame=96B ===
  ...
  11  LEA     dst=10(r8)  a=0  b=0  imm=40     ← 字面量原文入串表
  12  ARG     dst=0(  -  )  a=10  b=0  imm=0
  13  ARG     dst=0(  -  )  a=6  b=0  imm=1
  14  CALLRT  dst=0(  -  )  a=0  b=0  imm=15    ← RT_FPARSE（运行期 strtod）
  ...
  20  FCMP    dst=14(r8)  a=3  b=13  imm=147
```

即：编译器**折不出** `9223372036854775808.0` 的位模式（`_f64_bits` 只接受
`|m| ≤ 2^53` 的十进制尾数），ELF 上落 `RT_FPARSE`，arm64 上直接拒绝。

## 2. 修法（只改 std 源码，不改编译器语义）

`std/f64.qma` 的 `_decompose`：

```diff
     // 先除到 2^63 以下（除以 2 是精确的）
-    while v >= 9223372036854775808.0 {
+    while v >= 4294967296.0 * 2147483648.0 {
         v = v / 2.0
         e = e + 1
     }
```

**为什么是 `2^32 × 2^31`：**

| 项 | 值 | IEEE 位模式 |
|---|---|---|
| 旧字面量 `9223372036854775808.0` | 2^63 | `0x43E0000000000000` |
| `4294967296.0` | 2^32 | `0x41F0000000000000` |
| `2147483648.0` | 2^31 | `0x41E0000000000000` |
| 乘积（运行期一次 `mulsd`） | 2^63 | `0x43E0000000000000` |

- 两个因子都是 **10 位有效数字**，落在 `_f64_bits` 的可折叠区间内，**编译期**
  折成精确位模式（进帧常量槽），不再是运行期解析；
- 两个因子都是 2 的幂，乘积在 IEEE-754 里**精确**（无舍入、无溢出），
  位模式与旧字面量**完全相同** → 循环阈值、`_decompose` 的 `(m, e)` 不变；
- 试过但**不能用**的形式，写进这里免得下一个人再踩：
  * `9223372036854775808.0` / `9.223372036854775808e18`：19 位尾数，`_f64_bits` 拒；
  * `9007199254740992.0`（2^53）：尾数恰好过 `2^53` 判定边界，且**多出来的
    `.0` 那个 0 也会被当尾数位**（追加前判 `m > 2^53/10`）→ 拒；
  * `1.0e19`：可折叠但**不是 2^63**（差 7.7%），不能拿来当上界；
  * 单独一个 ≤15 位尾数的字面量：10 进制尾数不可能精确表示 2^63（2^63 无 5 因子）。
- **不做**：不改 `_f64_bits` / `_f64_round_bits`，不放宽字面量判定 ——
  编译器语义零改动，PE 产物也不受影响（见 §4.1）。

**注意：必须内联在 `while` 条件里。** 先 `let big = 4294967296.0 * 2147483648.0`
再比较会踩到 qlmc 的一个**现存** f64 寄存器分配缺陷（详见 §5），
`std/f64.qma` 里已用注释钉住这一点。

## 3. 判据与证据

### 3.1 夹具 `tests/f64_elf.qma`

18 行输出，全部来自公开 API；大数一律用 `f64_parse("...")` 字符串构造，
夹具里**不使用**任何不可折叠的 f64 字面量（这样 IR 门禁能对**整个程序**
断言 RT_FPARSE=0，而不只是 std 模块）。

| 覆盖 | 条数 | 说明 |
|---|---|---|
| `f64_parse` | 10 | 快路径 `2.5` / 符号 / 前后空格 / `1e300` / 次正规 `1e-320` / 18 位截断 / 次正规最小 / `0` 判等 |
| `f64_repr`（公开格式化函数） | 6 | 短值 / 2^63 邻域三连（阈值边界）/ `1e-300` / max double |
| `f64_finite` | 2 | 有限值 true、溢出 `1e309` → inf false |
| `print(f64)` | 1 | `print(f64_parse("2.5"))` 走内建 `RT_F64FMT` |

> 命名说明：任务书写的是 "f64_fmt"，但 std/f64 的**公开**格式化函数叫
> `f64_repr`（`f64_fmt` 是运行库内部例程 `RT_F64FMT`，由 `print(f64)` 触发）。
> 两条都实测了：`f64_repr` 6 条 + `print(f64)` 1 条。

### 3.2 ELF / PE 逐字节相同 + stage-0 golden

`python3 tests/f64_elf_test.py`（12 PASS / 0 FAIL / 1 SKIP）：

```
[PASS] --target elf 编译
[PASS] --target win 编译
[PASS] ELF 产物是 ELF64
[PASS] PE 产物是 PE32+
[PASS] --target elf 实跑 rc=0
[PASS] --target win 实跑 rc=0
[PASS] ELF/PE stdout 逐字节相同 —— 201B vs 201B
[PASS] ELF/PE rc 相同 —— 0 vs 0
[PASS] --target elf stdout == stage-0 golden
[PASS] --target win stdout == stage-0 golden
[PASS] stage-0 native stdout == GOLDEN
[PASS] IR：17 个函数 RT_FPARSE 调用点 = 0
[SKIP] arm64 编译 —— 块 7（A64 f64）未落地：qlmc: --target arm64 尚未实现 opcode 68
```

- stdout 201 B，md5 `4b2d5ee88daf48a12bff2a96d01eef26`；
- ELF 产物 md5 `6db785043b1508cbf6b1ab56f23a1579`，PE 产物 md5 `d5753732f295f050792921b69dbbbc14`；
- golden 由 stage-0 native 现场重编复核（`--no-stage0` 可跳过），
  避免"GOLDEN 写死抄错"。

### 3.3 IR 门禁（本次的正面棘轮）

修后 `_decompose`：`ir=48`（修前 61），阈值变成循环内一条精确乘法，
**没有** `CALLRT imm=15`：

```
  6  FBIN  dst=6(r63)  a=8  b=7  imm=2       ← 2^32 × 2^31
  7  FCMP  dst=9(r8)   a=3  b=6  imm=147
  8  JZ    dst=0(  -  )  a=9  b=0  imm=2
```

`tests/f64_elf_test.py` 把"整个程序 IR 里 RT_FPARSE 调用点 = 0"做成门禁
（逐函数 `irdump`，17 个函数全扫）；修前这条会红在 `_decompose` 的 1 个调用点。
这条判据直接锁住 M30 残差，比"能编过"强：ELF-STRTOD 之后"能编过"已经
不代表"没有运行期 strtod"。

### 3.4 arm64 现状（诚实边界）

- 修后 arm64 **不再**出现 §1.2(a) 那条字面量诊断（`tests/f64_elf_test.py` 把
  出现即判红）；
- 但块 7（A64 f64 opcode/运行库）未落地，编译停在 `尚未实现 opcode 68`，
  本判据以 **SKIP** 记录。块 7 落地后同一脚本会自动升级为 qemu 实跑 +
  与 GOLDEN 对拍，无需改测试；
- 也就是说：本次只保证 **std/f64 不再有编译期折不了的 f64 字面量**，
  **没有**声称 std/f64 现在能在 arm64 上跑 —— 后者归块 7。

## 4. 回归

### 4.1 门禁

| 门禁 | 结果 |
|---|---|
| `python3 tools/dev/check_bad.py` | **PASS**：102/102 负向用例两侧按预期编不过（36 条两侧同文，0 条单侧分叉） |
| `python3 tools/dev/check_docs.py` | **PASS**：714 个 Markdown，无过期断言/数字单一来源 |
| `python3 tools/dev/check_static_words.py` | **PASS**：std 66 槽、qlmc 19 个 `SW_*`，128 可用 |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | **PASS：108/108**（`CASES` 追加 1 行后缺口不增） |
| `python3 tests/f64_elf_test.py` | **PASS 12 / FAIL 0 / SKIP 1** |

### 4.2 x86 A/B（旧 std vs 新 std，同一 qlmc）

A/B 口径：同一份 qlmc、同一夹具，只把模块搜索根里的 `std/` 换成
master 版 vs 本分支版，编译 `--target elf` 后跑产物比 stdout+rc。

| 夹具 | 结果 |
|---|---|
| `tests/f64_elf.qma` | SAME（201 B，rc=0） |
| `tests/t46_json.qma` | SAME（12 B） |
| `tests/selfhost/s90_str_escapes.qma` | SAME（29 B） |
| `bench/qla_bench.qma` | SAME（5 B） |
| `bench/json_bench.qma` | SAME（67 B） |
| `bench/p0_bench.qma` | 199 B 相同，仅**打印的计时数字**不同（`164→166 ms` 等；该夹具本身是计时基准，不是确定性输出） |
| 额外：`/tmp/f64s/stress.qma`（27 行，2^63 邻域/极值/次正规/负数） | **旧 == 新 == stage-0 golden**，27/27 行逐字节相同 |

`tests/t124_macro.qma` / `t123_derive_enum.qma` / `t115_derive.qma` /
`bench/derive_bench.qma` 用 `@derive` 语法，qlmc 本身不支持（两侧同报错），
不在 A/B 范围。结论：**唯一受影响的是 std/f64 自身的字面量折叠方式，
所有确定性夹具输出不变；编译器二进制也未变。**

### 4.3 冷编不动点（本工作树实跑）

```
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_stage1.exe
                                                              # 10691584 B，8m31s
wine build/qlmc_stage1.exe build bootstrap/qlmc/qlmc.qma -o build/qlmc_stage2.exe   # 1532416 B
wine build/qlmc_stage2.exe build bootstrap/qlmc/qlmc.qma -o build/qlmc_stage3.exe   # 1532416 B
```

- stage-2 == stage-3：sha256 `89ccfb5d2461ab93b9ea87e65b03ac5f91c1a1bea3e8d91d7543d5d00243eb0b`；
- 冷编 stage-2 与仓库现成 `build/qlmc.exe` **md5 相同**
  （`6d48d62799072a2df7995239f4100793`）——因为本次**一行编译器代码都没改**，
  编译产物按预期不变（这同时也是"PE 侧字节不变"的旁证）。

### 4.4 其它

- VERSION 仍是 `5.57.0`（未改）；
- 未动 `/root/Quelmara/Quelmara` 主检出，未动其它 `wt-*`；
- 工作树内只改 §6 列出的 5 个文件；`build/` 产物全部是 `.gitignore` 忽略项。

## 5. 顺带发现的编译器缺陷（**未修**，不属本任务，必须记下来）

把上界从"字面量"改成"先算好放进 f64 局部变量"会触发 qlmc 的 f64 寄存器分配
缺陷。最小复现：

```quelmara
// b1.qma：算好的 f64 局部跨循环
fn count_div(x: f64) -> int {
    let mut v = x
    let mut e = 0
    let big = 4294967296.0 * 2147483648.0
    while v >= big {
        v = v / 2.0
        e = e + 1
        if e > 1100 { return -1 }
    }
    return e
}
fn main() { print(count_div(1.0e300)) }
```

| 编译器 | b1（局部跨循环） | b2（同值内联在条件里） |
|---|---|---|
| stage-0 native | **934** | 934 |
| qlmc `--target elf` | **-1**（循环 1101 轮都没退出；去掉 `e>1100` 守卫就是死循环） | 934 |
| qlmc `--target win` | **-1**（两个 x86 后端同病） | 934 |

IR 直接给出根因：`b1` 的 `big`（vreg 6，跨循环活跃）与循环体里的除法临时值
（vreg 10）**被分到同一个物理位置 `r63`/XMM0**：

```
  4  FBIN  dst=6(r63)  a=8  b=7  imm=2      ← big 只算一次
  5  LAB   dst=0(  -  )  a=0  b=0  imm=1
  ...
  9  FBIN  dst=10(r63) a=2  b=11 imm=3      ← v / 2.0，同一个 r63
```

于是第 2 轮起比较用的是 `v_prev/2`，阈值永远"追着 v 跑"：v 一直减半到 0，
`0 >= 0` 恒真 → 不终止。修前 `std/f64` 没有 f64 局部（阈值是字面量，住常量槽），
所以这个缺陷一直没暴露；它**不是**本次改动引入的，任何用户代码里
"`let big = <f64 表达式>` 后跨循环使用"都会踩到。

处置：本任务**不改编译器**（超出 scope，且改分配器属于块 7 相邻风险面），
只在 `std/f64.qma` 用注释钉住"必须内联"；本报告作为缺陷登记，建议后续单独立
gap/任务修 `_alloc` 的 f64 跨循环活区间（PE/ELF 同修，两后端一起加回归夹具：
b1 应得 934，b2 同，stage-0 对拍）。

## 6. 文件与提交

| 文件 | 变更 |
|---|---|
| `std/f64.qma` | `_decompose` 的 2^63 上界改成 `4294967296.0 * 2147483648.0`（+ 注释说明 M30 与 §5 的坑）；编译器语义零改动 |
| `tests/f64_elf.qma` | 新增夹具：18 行 golden，`import std.f64`，只用可折叠字面量 |
| `tests/f64_elf_test.py` | 新增判据：ELF/PE 逐字节 + stage-0 复核 + IR RT_FPARSE=0 + arm64 字面量拒绝不回归 |
| `tests/qlmc_test.py` | CASES 末尾追加 `("f64_elf", "tests/f64_elf.qma"),`（**lead 授权**，一行） |
| `docs/reports/STD-F64-ELF-REPORT.md` | 本报告 |

提交：分支 `f64std`，单个提交（不含 `build/` 产物）。

## 7. 文档同步建议（本分支未改 docs，避免与文档轨道撞车）

`docs/07-gaps.md` §4.6b 当前把 "std/f64 在 ELF 上编不过" 当历史记录保留，
指向 ELF-STRTOD 那一版；本次之后：

- `docs/BACKLOG.md:94`（A11，`std/f64.qma --target elf -lib` 硬失败）与
  `docs/BACKLOG.md:110`（A27，`std/math.qma` 同因）**已可复核为可编**
  （A27 里 std/math 若仍有 19 位字面量，需单独扫；本次只清 std/f64）；
- 建议在 `docs/06-status.md` / §4.6b 补一句："std/f64 自身不再含不可折叠
  f64 字面量（M30 残差收口，判据 `tests/f64_elf_test.py`）；A64 仍受块 7 限制"；
- §5 的分配器缺陷建议单列 gap（PE/ELF 双后端都能复现，属语义错，不是性能问题）。

本文所有数字均为本工作树实测；文档轨道合并时请以本文与
`tests/f64_elf_test.py` 的输出为准。
