# XMM-ALLOC-REPORT —— qlmc f64 跨循环临时值的 XMM 分配缺陷（task-27）

- 工作树：`/root/Quelmara/wt-xmmfix`（分支 `xmmfix`，基于 master `93e6f92`）
- 任务：task-27 —— std-f64-elf 报告 §5 登记的**现存缺陷**：`let big = <f64 表达式>`
  跨循环使用时，qlmc 把它的 XMM 临时寄存器与循环体临时值分到同一个 XMM0，
  阈值每轮被改写 → 循环不终止（PE/ELF 同病，stage-0 正常）
- 改动面：`bootstrap/qlmc/qlmc.qma`（分配器活区间，+61 行）、
  `tests/qlmc_test.py`（新增判据段，+141 行）
- **VERSION 未改**（`5.57.0`）；未 push；未改 std/、未碰其它工作树
- 判据一律实测；没有"改期望值绕过"的逃生口（新增判据的 golden 由 stage-0
  当场编出来，不写死）

## 0. 结论（TL;DR）

| 判据 | 结果 |
|---|---|
| 最小复现（局部跨循环）ELF | 修前 **-1**（循环 1101 轮不退出）→ 修后 **934**（= stage-0） |
| 最小复现 PE（`--target win`） | 修前 **-1** → 修后 **934**（= stage-0） |
| 同值内联版（对照） | 修前/修后都 **934**，与局部版、stage-0 逐字节相同 |
| 嵌套循环变体（阈值只在内层条件读） | 修前 **-1** → 修后 **312**（= stage-0） |
| IR 证据 | 修前 `FBIN dst=6(r63)`（阈值）与 `FBIN dst=10(r63)`（循环体除法）**同址 XMM0**；修后 `r63` vs `r64`（XMM0/XMM1） |
| `tests/f64_elf_test.py`（std/f64 三端 + IR 门禁） | **通过 12 项 失败 0 项 SKIP 1 项**（arm64 块 7 已落地，见下） |
| `tests/qlmc_test.py` | **提交时进度 0 FAIL / 304 PASS**（新增段 9/9；CASES 70/262，后台续跑，见 §5.4） |
| x86 A/B（旧/新编译器，全 CASES × ELF/PE） | 见 §5.5 |
| `check_bad` | **107/107 PASS**（41 条两侧同文，0 条单侧分叉） |
| `check_docs` / `check_cases` / `check_static_words` | PASS / PASS（108/108 缺口不增）/ PASS |
| 冷编自举不动点 | 见 §5.6 |

## 1. 复现（修前，真实输出）

最小复现 `build/xmm_loop_local.qma`（`tests/qlmc_test.py` 的判据段当场生成）：

```quelmara
fn count_div(x: f64) -> int {
    let mut v = x
    let mut e = 0
    let big = 4294967296.0 * 2147483648.0   // 2^63，可编译期折叠
    while v >= big {
        v = v / 2.0
        e = e + 1
        if e > 1100 { return -1 }
    }
    return e
}
fn main() { print(count_div(1.0e300)) }
```

| 编译器 | 局部版本 | 同值内联版 |
|---|---|---|
| stage-0 native | **934** | 934 |
| qlmc `--target elf`（修前） | **-1** | 934 |
| qlmc `--target win`（修前） | **-1** | 934 |

修前 IR（`qlmc irdump … count_div`）：

```
  4  FBIN  dst=6(r63)  a=8  b=7  imm=2      ← big 只算一次（XMM0）
  6  LAB   ...
  7  FCMP  dst=9(r8)   a=2  b=6  imm=147    ← 每轮读 big
  9  FBIN  dst=10(r63) a=2  b=11 imm=3      ← v / 2.0，同一个 XMM0
```

第 2 轮起比较用的是 `v_prev/2`，阈值永远"追着 v 跑"：v 一直减半到 0，
`0 >= 0` 恒真 → 不终止（去掉 `e > 1100` 守卫就是死循环）。

## 2. 根因（不是 vreg 编号问题，是**活区间**问题）

三处代码串起来构成缺陷：

### 2.1 `_opt_copy_f64`（拷贝传播）把 `big` 的读点搬进循环，但活区间只延到"线性最后读"

`let big = T` 被降成 `FBIN T, …; MOV big, T`。`_opt_copy_f64`
（`bootstrap/qlmc/qlmc.qma` 的 `_opt_copy_f64`）把这个 MOV 改成 NOP、
把所有 **b 槽**读点从 `big` 换成 `T`，并做 `fc.vend.set(t, furthest)` ——
`furthest` 是**线性下标**里最远的读点（本例 7），不是"循环末尾"。

### 2.2 `_rebuild_temp_ends` 重算活区间时同样只到"最后读"

`_alloc` 第一步调 `_rebuild_temp_ends`，它用 `en = max(last_read, def_pos)`
重算 `vend`（**只延不缩**）。线性读点 7 就是 `en=7`；回边（`JMP` 到 LAB 1）
不会出现在这个计算里。

### 2.3 `_alloc` 的 XMM 临时池按 `rendx[] < st` 复用 —— 于是复用发生

```
vreg 6  (big)     st=4  en=7   → 拿 XMM0，rendx[4]=7
vreg 10 (v/2.0)   st=9          → rendx[4]=7 < 9 → 复用 XMM0
```

vreg 10 在循环体里每轮写 XMM0，而第 7 条指令每轮都还要读 vreg 6 ——
**vreg 6 在第 2 轮开始读到的是上一轮的 `v/2`**。

> 为什么以前没炸：这条路径只在"循环前定义的 f64 临时值 + 循环内读"时
> 出现。整数临时值的两个外提 pass（`_opt_licm` 的算术外提、`_opt_load_hoist`
> 的 vec 头外提）都**显式把 `vend` 钉回边**（后者注释里写着"首版实测段错误"），
> 内联实参也有同样的钉法（`E_INLINE` 的"实参活跃区间延到内联体末尾"）。
> 也就是：**整数侧的同类坑早被单独堵过，f64 侧一直漏着**，而 `std/f64`
> 以前没有 f64 局部（阈值是字面量、住常量槽），所以从未暴露。

## 3. 修法

只改 `_rebuild_temp_ends`（`_alloc` 的活区间重算，分配器的权威来源）：
**把"循环前定义、循环体内读"的 f64 临时值的 `en` 延长到该循环的回边**。

```diff
     let mut bb = 0
     …（原有 IR 扫描：defs / pos / last / block）…
+    // v5.58（task-27）：跨循环回边的活跃区间。
+    //   对每条回边 (h, e)，若 def < h <= en <= e，则 en = e；
+    //   再对包住 e 的外层循环重复到不动点（嵌套循环）。
+    let lhs = vec[int].new(8)      // 回边头下标
+    let les = vec[int].new(8)      // 回边尾下标
+    …（收集回边：与 `_build_loop_mask` 同一张 opcode 表，
+       含 JCMPVLEN / JCMPSTR）…
     v = 1
     while v < nv {
         let mut en = last.get(v)
         if pos.get(v) > en { en = pos.get(v) }
+        if fc.vpin.get(v) == 0 && fc.vty.get(v) == TY_F64 && en >= 0 {
+            d0 = min(最早定义点, 最后定义点)        // 保守
+            while 有回边满足 d0 < h <= en <= e:
+                en = e                            // 内层→外层不动点
+        }
         if en > fc.vend.get(v) { fc.vend.set(v, en) }
```

修后 IR（同一夹具）：

```
  4  FBIN  dst=6(r63)  a=8  b=7  imm=2      ← big（XMM0，活到回边）
  9  FBIN  dst=10(r64) a=2  b=11 imm=3      ← v / 2.0（XMM1）
```

**为什么这是根因而非特判：**

1. 改的是**活区间的定义**（线性区间在循环里不成立），不是给某个 vreg 开白名单；
   任何"循环前定义、循环内读"的 f64 临时值都自动被覆盖（不依赖是哪个 pass
   造出来的：`_opt_copy_f64`、内联体、将来的优化器都一样）。
2. 判据用回边 `(h, e)` 而不是"把 en 一律加一"：只延到**循环末尾**，
   循环外的临时值不受影响（不会白白拉长区间、不会多占 XMM）。
3. 嵌套循环用**不动点**（内层延到 e_inner 后，外层 `h_outer <= e_inner <= e_outer`
   也成立 → 再延到 e_outer）：`big` 只在内层条件读、外层体里还有临时值的
   形状（§5.3 的 312 变体）也能覆盖。
4. 只对 `TY_F64` 生效：XMM 临时池（XMM0-XMM3）与整数临时池（R8-R11）是
   两个池子；整数侧的同类坑已由外提 pass 自己钉回边，改动整数区间只会
   平白改变 x86 产物（`_reg_busy_at` 借 R11 的判定也会跟着变）。
5. `_rebuild_temp_ends` **只延不缩**，其它 pass 显式钉过的 `vend`
   （LICM / load-hoist / 内联实参）不会被这次改动缩短。

## 4. 代码位置

- `bootstrap/qlmc/qlmc.qma:_rebuild_temp_ends`（新增回边收集 + f64 区间延长）
- `bootstrap/qlmc/qlmc.qma:_alloc`（XMM 临时池 `rendx` 复用；**未改**，
  修的是它的输入 `vend`）
- `bootstrap/qlmc/qlmc.qma:_opt_copy_f64`（**未改**；它只负责"转发是否语义
  正确"，活区间由分配器重算）

## 5. 验证

### 5.1 最小复现 / 内联对照 / 嵌套变体

见 §1 表与 §5.3；判据已固化进 `tests/qlmc_test.py`
（`== f64 局部跨循环：XMM 活跃区间（v5.58 / task-27） ==` 段）：
每个程序都跑 **stage-0 native / qlmc ELF / qlmc PE** 三格，stdout+rc
逐字节比；另加 IR 断言（乘法 FBIN 与循环体除法 FBIN 不同址）。

### 5.2 std/f64 三端

```
$ python3 tests/f64_elf_test.py --qlmc build/qlmc.exe
== 汇总：通过 12 项 失败 0 项 SKIP 1 项 ==
```

- ELF/PE stdout 逐字节相同（201 B，等于 stage-0 golden）；
- IR 门禁：17 个函数里 `CALLRT imm=15`（RT_FPARSE）= 0；
- SKIP 项是 arm64：本工作树基线（`93e6f92`）上 A64 块 7 未落地，
  主树 `master` 已落地（`2f5a6b9`），与本次 x86 改动无关。

### 5.3 嵌套循环变体（修前也错、修后对）

`build/xmm_loop_nested.qma`：`big` 只在**内层** `while k < 3` 条件里读，
外层循环体在内层之后还有 `v / 2.0`：

| 编译器 | 输出 |
|---|---|
| stage-0 native | **312** |
| qlmc `--target elf`（修前） | **-1**（不终止） |
| qlmc `--target elf`（修后） | **312** |

（312 = 934/3 的上取整；修前失败模式与外层版本完全一致。）

### 5.4 `tests/qlmc_test.py`（差分主门禁）

按 Lead 的收敛指令，这条**长套件没跑满就提交**（如实记录进度与跑法）：

```
提交时进度：通过 304 项  失败 0 项
  已过全部前置段：错误路径 / static_word / map.new / parfor 多归约 / 不可变绑定 /
  类型注解 / 内建 arity / 目标平台门禁 / 运行时诊断 / ELF UDP+TCP / reactor /
  **f64 局部跨循环（新增段）9/9 PASS**
  CASES 已跑 70/262（`substr_oob`），后台继续跑
```

新增判据段在干净环境下 **9/9 PASS**：两条 stage-0 golden 当场编
（934 / 312）、六条 qlmc 实跑（局部·内联·嵌套 × ELF/PE，stdout 逐字节
等于 golden）、一条 IR 不同址断言（`r63` vs `r64`）。

**环境备注（为什么强调"干净环境"）**：本容器没有 X display。wine 在
**冷 wineserver** 的头几次调用会把 `err:winediag:nodrv_CreateWindow`
写进 stderr；而本文件里 7 条"编译期诊断一致性"断言用 `_diag_body`
取 stderr **首行**、不做 wine 噪声归一化（CASES 段有 `compare_diag` 归一化，
这 7 条没有）→ 会**假红**。预热 wineserver + `WINEDEBUG=-all` 后全绿
（本报告即此跑法）。这些噪声是 wine 的，不是 qlmc 的：同一条命令手工跑
（预热后）stderr 只有 `qlmc: integer division by zero` 一行；
它与编译器改动无关（诊断正文本身在假红里也是正确的）。


### 5.5 x86 A/B（旧/新编译器逐字节）

验证方法：旧编译器 = 修前源码的 qlmc（stage-0 编出）、新编译器 = 修后源码的 qlmc；
对 `tests/qlmc_test.py` 的全部 262 个 CASES 夹具 × {`--target win`, `--target elf`}
各编一次，比**产物字节**：

```
== x86 A/B：262 夹具 × 2 目标 ==
byte-identical : 520       ← 所有"两侧都编得出来"的组合
byte-different : 0
one-side       : 0
both-fail      : 4         ← s12_ffi/cb_thread/cb_wait/cb_timer 的 ELF 侧，
                             两侧都结构性拒绝（@ffi / C 回调是 PE 专属），不是本次改动
```

即：**不匹配本缺陷的夹具 520/520 逐字节相同**（0 个字节变化）。
匹配缺陷的形状（`let big = <f64 表达式>` 跨循环）不在 CASES 里 ——
本次新增的判据段用 3 个程序 × 2 目标覆盖，修前/修后**必须**不同（就是修复本身）：

| 程序 | 旧编译器（ELF/PE） | 新编译器（ELF/PE） | stage-0 |
|---|---|---|---|
| 局部跨循环 | -1 / -1 | 934 / 934 | 934 |
| 同值内联（对照） | 934 / 934 | 934 / 934 | 934 |
| 嵌套循环 | -1 / -1 | 312 / 312 | 312 |


### 5.6 冷编自举不动点

冷编链（不经缓存，从 stage-0 一路编下来）：

```
stage-0(Python) 编 qlmc.qma → s1   10,717,184 B  sha256 ade94c54…（508.7 s）
s1 编 qlmc.qma              → s2    1,539,072 B  sha256 ea3e9753…
s2 编 qlmc.qma              → s3    1,539,072 B  sha256 ea3e9753…
cmp s2 s3 → 0                        ← 冷编不动点成立
```

再按门禁口径（`tools/dev/gate_all.py` 的 bootstrap）跑一遍：
`build/qlmc.exe` 编 q1，q1 编 q2：

```
cmp q1 q2 → 0
q1 == q2 == s2 == s3 == build/qlmc.exe（sha256 ea3e9753…，md5 0e1a2f72…）
```

两条链收敛到**同一个二进制**：修后的编译器能编自己，且再编一次逐字节不变。


### 5.7 其它门禁

```
$ python3 tools/dev/check_docs.py
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源   （719 个 Markdown）
$ python3 tools/dev/check_cases.py --strict --max-gap 108
RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增）
$ python3 tools/dev/check_bad.py
PASS：107 个负向用例全部在两侧按预期编不过（41 条两侧同文，0 条单侧分叉）
$ python3 tools/dev/check_static_words.py
PASS：std 66 槽 / qlmc 19 个 SW_*，共 128 个可用
```

## 6. 顺带发现的**相邻**缺陷（未修，超出 task-27 范围，登记）

调查 XMM 分配时发现同一个 `_alloc` 里还有一条**独立**的静默错值路径：
**f64 临时值占用 XMM6-XMM15 时没有保存槽**。

- 触发形状：`let d = <f64 表达式>; <调用>; return z + d`（`d` 的读点在 b 槽，
  `_opt_copy_f64` 把它转发成临时值 `T`；`T` 的区间跨调用 → `_alloc` 走
  `crosses > 0 && TY_F64` 分支，给 `T` 分 XMM6+n）。
- 根因：`_alloc` 在**临时值放置之前**就按当时的 `vloc` 扫描分配了
  `C_XSAV0` 保存槽（"必须在临时池之前"的硬约束），之后临时值才拿到
  XMM6+ —— 序言/尾声只保存 `C_XSAV0 >= 0` 的寄存器，于是被调函数不保存
  调用方放在 XMM6+ 的 f64 变量。
- 实测（`fn inner()` 里 `T` 落 XMM8；`caller()` 有 8 个 f64 变量）：

  ```
  stage-0 native : 43
  qlmc（修前）    : 46      ← 调用方 XMM8（7.0）被被调方 XMM8（3.0）踩掉
  qlmc（本次修后）: 46      ← 与本次改动无关，未修（本次不碰这条路径）
  ```

- 处置：**未修**（属另一条缺陷：保存槽的"使用集合"算得太早，不是活区间）。
  修法方向：在临时值放置**之前**按 `_temp_start_order` 预演一遍
  `crosses > 0 && TY_F64` 的临时值会占用哪些 XMM6+，补进 `C_XSAV0`；
  或让这类临时值溢出帧槽（与 `05-toolchain.md` 的旧描述一致）。
  建议后续单开任务，判据用上面的 46→43。

## 7. 文件与提交

```
 M bootstrap/qlmc/qlmc.qma     （_rebuild_temp_ends：+61 行）
 M tests/qlmc_test.py          （新增 f64 跨循环判据段）
 + docs/reports/XMM-ALLOC-REPORT.md         （本文）
```

- 分支：`xmmfix`（基于 master `93e6f92`，提交见 `git log -1`）
- VERSION 未动；std/ 未动；未 push
