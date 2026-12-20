# MEMVEC5-REPORT —— G3「`.get` 越界检查句柄副本收敛」：一个被证伪的立项假设

> 轮次：第 5 轮 r5-c（第三任智能体，前两任被 520/429 服务错误打断）
> 分支：`r5-c`（从 master `40a2e9cf` / v5.69.1 创建）｜工作树：`wt-r5c`
> 编译器基线：`build/qlmc.exe`，md5 `127c13305325ccfdca14606f316e2d3b`（v5.69.1 发布 PE）
> 提交：`1ddf4db4`（pass）、`9d6cda34`（护栏夹具 + 熔断器）

## 0. 一句话结论

**G3 的立项假设不存在。** 全语料 **3836 处** `JCMPVLEN`，紧贴其前一条指令是
`LOAD(29)` / `LOADD(59)` 的**分别为 0 / 0 次**。新增的
`_opt_jcmpvlen_usedead` 因此**永不触发**，不改变任何一条 IR、不改变任何产物
（422 个文件的惰性 A/B 全部逐字节相同）。本轮把它连同一条**可执行断言**
一起落库，作为"这条形状不存在"的证明；**真正的缺口在 lowering 侧，不在优化层**
（见 §6）。

---

## 1. pass 做了什么（与它想做什么）

`bootstrap/qlmc/qlmc.qma` 新增 120 行，`_opt` 末尾（`_no_bounds() == 0` 时）调用：

- `_blk_def_between(ir, i, v)`：从检查点 `i` 往回走，**不跨基本块边界**
  （遇 `LAB`/`JMP`/`JZ`/`JNZ`/`JCMP`/`JCMPI`/`JCMPVLEN`/`JCMPSTR` 即停）。
  返回 `1` = 这一段里没写过 `v`；`2` = 写过或判不准（保守不动）。上限 192 步。
- `_opt_jcmpvlen_usedead(fc)`：对每条 `OP_JCMPVLEN`，若
  ① `b` 在这个基本块里自检查点往回无定义，
  ② **紧贴**的上一条（`i-1`）是 `LOAD/LOADD D <- [b+0]`（用 `(p.a - p.b) == (0 - k)`
  认"紧贴"，因为 `OP_NOP` 只换 op 字段、不清操作数槽，`imm` 不可信），
  ③ `p.a` 不是指针形状（`vstart[p.a] != k`）、`D` 是 `TY_INT`，
  则把 `JCMPVLEN.b` 改指 `D`。

**立项时的理由**：`D` 与 `b` 逐位相等；`D` 在此处必然活着（它往下被 `LOADX` 用）；
只改「读」不改条件。改了之后发射器能省一条 `mov rcx,[rbp-X]`。

这一段代码本身的逻辑是自洽的 —— **问题在于条件 ② 从来不会成立。**
（条件 ① 则几乎总是成立，见 §2 —— 这正是前两任被误导的地方。）

## 2. ⚠️ 核心证据：这条形状不存在

### 2.1 守卫成立、但准入条件不成立

插桩实验（临时 `eprint`，事后 `git checkout` 还原，工作树 `/tmp/r5c3/qlmc_clean.qma`
留档）在 `b > 0 && _blk_def_between(...) == 1` 这个守卫里打点：

```
probe1（while + .get + .set 混合）:  CAND i=98 prevop=56  CAND i=112 prevop=56
                                   CAND i=125 prevop=57  CAND i=141 prevop=12
probe2（b37 形状）:                CAND i=114 prevop=57  CAND i=126 prevop=60
                                   CAND i=139 prevop=25  CAND i=154 prevop=57
                                   CAND i=166 prevop=60  CAND i=181 prevop=57
                                   CAND i=208 prevop=1
```

**条件 ① 全部命中**（每次 `CAND` 都意味着 `_blk_def_between == 1`），
但 `prevop` 是 `56(NOP)` / `57(BINI)` / `12(LAB)` / `60(LOADX)` / `25(JCMP)` / `1(CONST)`
—— **一次都不是 `29(LOAD)` 或 `59(LOADD)`**，条件 ② 全灭，`ir.set` 一行都没执行。

### 2.2 全语料直方图（421 文件，串行扫描，3836 处 `JCMPVLEN`）

| op | 名 | 次数 | 占比 |
|---|---|---|---|
| 1 | CONST | 1732 | 45.2% |
| 56 | NOP | 731 | 19.1% |
| 60 | LOADX | 316 | 8.2% |
| 57 | BINI | 308 | 8.0% |
| 12 | LAB | 198 | 5.2% |
| 40 | AND | 170 | 4.4% |
| 3 | ADD | 160 | 4.2% |
| 77 | JCMPI | 65 | 1.7% |
| 25 | JCMP | 52 | 1.4% |
| 17 | CALL | 38 | 1.0% |
| 5 | MUL | 21 | 0.5% |
| 42 | XOR | 18 | 0.5% |
| 2 | MOV | 7 | 0.2% |
| 70 | DIVC | 6 | 0.2% |
| 4 | SUB | 6 | 0.2% |
| 26 / 24 / 22 | ADDRV / PARAM / LEA | 2 / 2 / 2 | — |
| 87 / 41 | TRUNC / OR | 1 / 1 | — |
| **29** | **LOAD** | **0** | **0%** |
| **59** | **LOADD** | **0** | **0%** |

> 数据来源：`/tmp/r5c3/po_all.txt`（3836 行，分桶求和自洽）。
> 扫描范围 = `bench/speed/quelmara/*.qma`（78）+ `tests/*.qma`（343）。
> **教训**：第一版扫描边写边统计，得到"290"这个中途值；报数字前必须确认
> 输出文件已写完（本轮已犯过一次，§7 记入纪律）。

### 2.3 b37_swap 逐点 dump

```
 123  CONST  dst=85(r3)  a=0  b=0  imm=0
 124  JMP    dst=0       a=0  b=0  imm=30
 125  ALIGN  ...
 126  LAB ... 127-130 NOP
 131  BINI   dst=89(s13) a=85 b=3 imm=1      ← 检查前一条是 BINI
 132  JCMPVLEN dst=130   a=89 b=3 imm=14
 ...
 141  LOADD  dst=94(r8)  a=3  b=0  imm=0      ← 装载在检查**之后**
 142  NOP
 143  LOADX  dst=96(s14) a=94 b=89 imm=0
 144  JCMPVLEN dst=130   a=85 b=3 imm=16      ← 前一条是 LOADX
 ...
 156  JCMP   dst=142(r9) a=102 b=96 imm=11    ← 前一条是 JCMP
 157  JCMPVLEN dst=130   a=85 b=3 imm=18
```

`b=3` 是 **方法帧槽 vreg 3**（全函数只定义一次：`26 MOV dst=3(r12) a=7`，
即 `let a = vec[int].new(n)` 的结果）。检查读 `cmp i, [v3+8]`，`v3` 本身
就是句柄、**不是谁的副本**。装载 `[v3+0]` 每次都发生在检查**之后**
（`LOADD dst=94 a=3` → `LOADX`），而下一次检查时那条装载的结果已经不是
"句柄"了（它是数据指针 `D`）。**这是"一个句柄 + 多次装载数据指针"，
立项假设的是"多次装载同一个句柄"** —— 两者根本不是一个形状。

### 2.4 触发数 = 0 的独立佐证

用 **pass 之前的源码**（`qlmc_clean.qma`）重建编译器 A，用当前源码建 B，
两份编译器各自编译 `qlmc.qma` 本身：

| 编译器 | 产物 md5 |
|---|---|
| A（无 pass） | `0445e4f90ca37732f036ef0853f374ca` |
| B（有 pass） | `0445e4f90ca37732f036ef0853f374ca` |

**编自己都逐字节相同** —— 如果 pass 真改过任何一条 IR，编译器自身的产物不可能不变。

## 3. 交付物

### 3.1 `_opt_jcmpvlen_usedead` 文档头加了醒目警告

```
/// # ⚠️ 截至 v5.70 全语料触发数 **0** —— 本 pass 当前是**护栏**而非优化
...
/// **任何让它开始触发的改动，都必须先跑**：① 默认构建下的惰性 A/B
/// （PE 产物逐字节，证明没有意外改写）；② 同参 min-of-9 的墙钟 A/B
/// （证明收益真实存在）；③ 更新 MEMVEC5-REPORT §2 的触发数。
```

### 3.2 `tests/s_get_len_reuse.qma` —— 语义护栏

把 b37 那种形状钉进差分档，`bad == 0`，stage-0 与 qlmc stdout 逐字节相同：

| 函数 | 角色 | 说明 |
|---|---|---|
| `s_sum` | 基础 | `while` + `.get` 累加 |
| `s_bubble_pass` | 正控 | b37 内层原样（get/get/set/set 四个检查点） |
| `s_scale_inplace` | 正控 | `a.set(i, a.get(i)*2+1)` 读改写 |
| `s_push_then_get` | **负控** | push 可能扩容改写 `[h+0]`，旧装载作废 |
| `s_set_then_get` | **负控** | `.set` 全集之后再倒序 `.get` |
| `main` | — | 全部与独立 Python 参照对照，打印 `bad` |

> **夹具编写期间踩到并验证的两个语义事实**（都已写进源码注释）：
> ① `vec[int].new(n)` 只**预留容量**、`len` 仍是 0，要 `push` 进元素才能 `.set`；
> ② `while k >= 0` 在 64 位下标上减到 `-1` 还会**再进一次**循环 —— 默认构建的
> 越界检查当场 fail-fast（这是**检查正确**的证据，不是缺陷）。

### 3.3 `tests/get_len_reuse_test.py` —— IR 层熔断器

断言 `s_get_len_reuse.qma` 全部 6 个函数、**19 处** `JCMPVLEN`：

```
s_sum            JCMPVLEN= 1  紧贴前一条LOAD/LOADD= 0  b∈LOADdst= 0
s_bubble_pass    JCMPVLEN= 6  紧贴前一条LOAD/LOADD= 0  b∈LOADdst= 0
s_scale_inplace  JCMPVLEN= 3  紧贴前一条LOAD/LOADD= 0  b∈LOADdst= 0
s_push_then_get  JCMPVLEN= 1  紧贴前一条LOAD/LOADD= 0  b∈LOADdst= 0
s_set_then_get   JCMPVLEN= 3  紧贴前一条LOAD/LOADD= 0  b∈LOADdst= 0
main             JCMPVLEN= 5  紧贴前一条LOAD/LOADD= 0  b∈LOADdst= 0
PASS 5  FAIL 0
```

**熔断器本身验证过会响**：临时构造一个把 `JCMPVLEN.b` 强制改指某个 `LOAD dst`
的编译器，同一脚本报 `FAIL：紧贴装载 0 处、b∈LOADdst 19 处` 且 rc≠0。
（一个从不触发的护栏等于没有护栏，这一步不能省。）

### 3.4 `tools/dev/inert_ab.py` —— 惰性 A/B 工具

`diff_sweep.py` 比的是 stage-0 vs qlmc（语义侧），**不能**用来证明两个 qlmc
之间的产物惰性。新工具做同一源码 × 两个编译器的产物逐字节比：

- `same` / `diff` / `bothfail` / `onefail` 四态（`bothfail` 不算红）；
- 可选跑产物比 stdout（`bin=same out=DIFF` 与 `bin=DIFF out=same` 分开报）；
- **耗时行归一化**：基准源码末尾都 `print(t1 - t0)`，同一个二进制跑两次
  stdout 就不同（实测 `7277880900` vs `7326997500`）。只抹「倒数第二行恰好是
  `T`」时的末行 —— 早期"抹末行任意纯数字"的写法会把 `1\n2` 与 `1\n3`
  归一化成同一个东西、**把判据掏空**，已修并加 5 条单元自检。

## 4. 验收数字

| 项 | 结果 |
|---|---|
| 惰性 A/B（默认构建，422 文件） | `same=367, diff=0, bothfail=55, onefail=0` |
| 惰性 A/B（bench 78，带 stdout） | `same=78, diff=0`，**stdout 全部相同** |
| 自举 | s1 == s2 == `0445e4f90ca37732f036ef0853f374ca`（2,041,856 B） |
| A64 门禁 `run_a64_gates.sh` | **12 PASS / 0 FAIL / 0 SKIP** |
| `check_cases --strict --max-gap 108` | **RATCHET PASS**（108/108，棘轮基线未动） |
| `check_docs` | PASS（874 个 Markdown） |
| `check_bad` | PASS（114 个负向用例，45 个两侧同文） |
| `check_static_words` | PASS（std 66 槽、qlmc 19 槽） |
| `qlmc_test` | **0 FAIL**（见 §4.1） |

### 4.1 `qlmc_test` 明细

见 §8 的门禁复跑记录。新增 `s_get_len_reuse` 已进 `CASES`，108 棘轮基线
**未动**（`--max-gap 108` 仍 PASS）。

### 4.2 墙钟：**零收益，且这是预期结果**

G3 的收益完全来自"省下一条 `mov rcx,[rbp-X]`"。既然
- pass 触发数 = 0（§2），
- 422 个文件产物**逐字节相同**（§4 第一行），

那么基准程序的**机器码一个字节都没变**，墙钟收益在数学上必然是 0。
再跑 9 次重复计时只会产出噪声，不能产出信息 —— **本轮不做 A/B 计时，
如实记为"零收益 + 零产物位移"**。（这与"减少指令"不同：本轮**没有减少任何指令**。）

## 5. 三端

pass 只改 IR 的读操作数，且触发数为 0，**三端（win / elf / arm64）产物全部
逐字节不变**。A64 门禁 12/12 直接覆盖 arm64（qemu 执行）与 elf。

## 6. 真正的 G3 在哪：**lowering 侧，不在优化层**

这一节是下一轮的立项依据。

`_vec_check(fc, h, i, sub)`（`qlmc.qma:39252`）是**唯一**发 `OP_JCMPVLEN` 的地方，
它直接：

```
_ir_emit(fc, OP_JCMPVLEN, 0x82, i, h, lok)     // cmp h_len, [h+8]; jb lok
_ir_emit(fc, OP_LAB, ...)                       // 冷路径
_bounds_fail_ir(...)                            // CALLRT + EXIT
_ir_emit(fc, OP_LAB, ...)
```

`h` 是 lowering 期就定好的**句柄 vreg**。优化层看到的永远是"一个句柄在多个
检查点上重复出现"，因为句柄 `h` 本身就活在整个循环里（`_alloc` 把它放帧槽或
寄存器）。**要让检查省一条装载，能省的地方在发射器**：

```
_emit_ir_case_jcmplen(fc, i)  →  若 h 已驻留在寄存器 R：
                                 cmp <idx>, [R+8]      （省掉 mov rcx,[rbp-X]）
                              若 h 仍在帧槽：
                                 mov rcx, [rbp-X]
                                 cmp <idx>, [rcx+8]    （现状）
```

也就是说：**缺口是"检查指令的句柄操作数没有走寄存器分配器的结果"，
不是"句柄副本可以被消掉"。** 这两个假设的差别，前两轮没有分清。

> ⚠️ 发射器改动的历史教训（必须一并继承）：`_emit_ir` 当前有 **0 个局部变量**，
> 加一个就顶到帧上限（416）导致 stage-2 栈溢出。任何新分支必须写成
> **独立函数**（`_emit_ir_case_*` 形态），不给 `_emit_ir` 加局部变量。

## 7. 风险与回滚

**风险**：
- 该 pass 是死代码但**每次编译仍会遍历整个 IR**（`_opt` 末尾一次 `while i < n`
  + 每条 `JCMPVLEN` 一次最多 192 步的回溯）。代价极小（基准编译 ~6s，
  洩漏在噪声内），但它确实是有成本的死代码。
- 若将来 lowering 改变形状（例如把 `LOADD [h+0]` 提到检查之前），pass 会
  **突然开始触发** —— 这正是熔断器存在的原因。

**回滚**：`git revert 1ddf4db4` 即可（单个 commit，不影响任何产物 ——
回滚前后 422 文件产物逐字节相同）。`9d6cda34` 的夹具与熔断器可保留，
当作"该形状不存在"的长期记录。

## 8. 复现命令

```bash
cd /root/Quelmara/wt-r5c
# 自举
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma -o /tmp/s1.exe -j4
wine /tmp/s1.exe   build bootstrap/qlmc/qlmc.qma -o /tmp/s2.exe -j4
md5sum /tmp/s1.exe /tmp/s2.exe          # 两侧必须相同（0445e4f9…）

# 惰性 A/B（默认构建 —— 不加 --no-bounds-check）
python3 tools/dev/inert_ab.py --a build/qlmc.exe --b /tmp/s1.exe \
        --dir tests --dir bench/speed/quelmara --jobs 4 --no-run

# 熔断器
python3 tests/get_len_reuse_test.py

# 门禁
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_bad.py
python3 tools/dev/check_static_words.py
bash tools/dev/run_a64_gates.sh --qlmc "$PWD/build/qlmc.exe"
python3 tests/qlmc_test.py --qlmc "$PWD/build/qlmc.exe"
```

## 9. 纪律条目（本轮新增）

**"优化层看不到的缺口，不要再从优化层立项。"**

v5.69.1 的 G1 与 v5.70 的 G3 连续两轮踩在**同一个反模式**上：
先假设某个 IR 形状存在，再写一个按该形状匹配的 pass，**而没有先验证形状存在**。

成本对比：
- 本轮验证形状的成本：一次插桩（20 分钟）；
- 写 pass + 自举 + 夹具 + 报告的成本：远高于此。

因此，**任何"在某层匹配某形状"的优化，第一步必须是打印/统计该形状在全语料的
出现次数**；出现次数为 0 就当场停手，把假设写成负结果入库。见
`docs/07-gaps.md` §5。
