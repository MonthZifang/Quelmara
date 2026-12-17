# AUTOVEC6-REPORT —— 自动向量化 v6：Floyd min-plus 行更新（`OP_AVXF`）

> 目标锚：`goal-ce423fa6`「性能向 C 持平 + 架构自动向量化 + 三端测试」。
> 任务：`task-6`（owner `helper-goal-ce423fa6-14`）；分支 `avxf`，基于
> master `7fcf8ce9`（v5.62.0 发布后）。
> 写域：`bootstrap/qlmc/qlmc.qma`、`tests/`、`tools/dev/opt_diff_fuzz.py`、
> `docs/reports/`。
> 冻结编译器：**基线** = `build/qlmc_base.exe`（v5.62.0 发布编译器，sha256
> `def795281dcd719572ea749d207dc598e72ba5395d6485fa9b8078f533756c32`，
> 1,828,864 B）；**新编译器** = 冷编链 `q1 == q2 == q3`（sha256
> `433d94759b0fe057b0662f5390307815028857d77610a7487effe6ded1fc08ab`，
> 1,863,168 B）。环境：Linux 7.0.0-44-generic x86_64 / Xeon D-1581 /
> wine-10.0 / qemu-aarch64 / qemu-x86_64 / Python 3.14.4。

## 0. 结论摘要

| # | 判据 | 实测结果 | 证据 |
|---|---|---|---|
| 1 | **b49_floyd ≤ 1.15×**（两趟 × min-of-5 交替 A/B） | ✅ **0.66×**（第 1 趟）/ **0.66×**（第 2 趟）；基线 1.774/1.793 ms → 新 0.802/0.803 ms（**−55%**），同趟 C(`gcc -O2`) 1.211/1.225 ms | §6.1 |
| 2 | 形状真的被向量化 | ✅ `irdump` 的 `run_floyd` 有 2 条 `AVXF`（SSE4.2 与 SSE2 两个发射分支）；标量参照 `ref_floyd` 0 条 | §5.2 |
| 3 | x86-64 **SSE2 与 SSE4.2 双路径**都发射、都执行 | ✅ 产物同时含 `pcmpgtq`（66 0F 38 37）与 `pshufd`/`pslld`（SSE2 基线）；原生执行（SSE4.2）与 `qemu-x86_64 -cpu core2duo`（无 SSE4.2 → SSE2）stdout 逐字节相同 | §3.2/§5.3 |
| 4 | A64/NEON 双端发射 | ✅ `uqsub/cmeq/bsl/dup` 编码都在 A64 产物里；`qemu-aarch64` 运行 stdout 与 x86 ELF 逐字节相同、rc=0 | §3.3/§5.4 |
| 5 | **未命中形状**产物逐字节不变 | ✅ 76 个 bench：默认 **75 同 / 1 变**（仅 `b49_floyd`）；`--no-avxf` 下 **76/76 逐字节同基线**；负向夹具（11 个近形函数）ELF/A64 均与基线逐字节相同 | §7 |
| 6 | 失败方向安全（运行期守卫） | ✅ 守卫覆盖负起点 / 空循环 / 大数回绕 / 行重叠（别名）；任一不满足整段交回标量；夹具对同行、前后不相交、部分重叠、负起点、c≥B 全部与标量参照逐元素相同 | §2/§5.1 |
| 7 | 自举不动点 | ✅ 冷编 `q1 == q2 == q3` 逐字节（sha256 `433d9475…`） | §8.1 |
| 8 | 门禁 | ✅ `check_docs` / `check_cases`（棘轮）/ `check_op_names`（98 项）/ `check_frame_slots` / `check_bad` / `auto_vec*` / `elf_diff` / `gate_all` 全绿 | §8.2 |
| 9 | 优化器差分模糊 | ✅ `opt_diff_fuzz --only floyd` 40 例 0 semantic 分叉；coverage 表新增 `AVXF` 列，floyd 形状命中 54%（正变体命中、负变体不命中） | §5.5 |
| 10 | 顺带交付 `--no-avxf` 回退开关 | ✅ 关闭时整棵 AST 零 `AVXF`（零 IR/零 vreg/零帧槽），b49 与夹具产物与基线逐字节相同 | §3.4/§7.2 |

**一句话**：把 Floyd-Warshall 最内层的「同一行内连续 j 的 min-plus 归约」
识别成 `OP_AVXF`。x86-64 运行期用 CPUID 在 SSE4.2（`pcmpgtq`，10 条/2 元素）
与 SSE2 基线（32 位高低半字拼有符号 64 位比较，20 条/2 元素）之间选，
4 块/轮；A64 用 NEON `uqsub/cmeq/bsl`（9 条/2 元素，8 元素/轮）。
b49_floyd 从 1.774 ms 降到 0.802 ms（**2.21×**），对 C 从 1.465× 降到
**0.656×**；其余 75 项 bench 产物逐字节不变。

## 1. 形状

```qma
while c < B {
    let d1 = mem_load64(dp, base1 + c)
    let d2 = ba + mem_load64(dp, base2 + c)
    if d2 < d1 { mem_store64(dp, base1 + c, d2) }
    c = c + 1
}
```

匹配判据（`_avxf_match`，只读 AST/类型表；任一不满足 → 0 且零痕迹）：

* 循环体**恰好四条语句**，顺序固定：两条 `S_LET`、一条无 `else` 的 `S_IF`
  （then 体恰好一条 `S_EXPR`）、一条 `S_ASSIGN(c, c+1)`；
* 条件 `c < B`（`P_LT`，两侧 `E_VAR`）；`c` 是可写 int 局部（`vpin==1`、
  `vty==TY_INT`、`vmut==0`）；
* `d1` 的初值必须是内建 `mem_load64(dp, base1 + c)`（`base` 与 `c` 可交换）；
* `d2` 的初值是 `ba + mem_load64(dp, base2 + c)`（加法两侧可交换），
  `ba` 必须是已经绑定的 int 变量；
* `if` 条件必须是 `d2 < d1`，then 体必须是内建
  `mem_store64(dp, base1 + c, d2)`（**同一个 `dp` / 同一行 `base1` / 存的
  就是 `d2`**）；
* `B`、`dp`、`base1`、`base2`、`ba` 是已绑定的 int 变量（`vpin==1`），
  `c` 与它们互不同名；`d1`/`d2` 是体内新名字，互不相同且不与上述变量同名；
* `mem_load64`/`mem_store64` 必须是**内建**（`_fn_index < 0`，不是用户同名函数）；
* 只读匹配；不命中 = 不 `_vnew`、不 `_ir_emit`、不 `_st_units`。

**不匹配示例**（`tests/auto_vec_floyd_neg.qma` 11 个函数）：依赖链
`d2 = d1 + load(...)`、store 写 `base2`、常量下标、stride `c*2`、步长
`c+2`、条件反向 `d1 > d2`、存 d1、多一条 let、两个指针、带 else、两条
let 顺序交换。

## 2. 运行期守卫（全部是既有 IR，只新增 `OP_AVXF` 一条）

```
if c < 0                                goto skip   // ① 负起点
if c >= B                               goto skip   // ② 空循环 / 负上界
cnt = B - c                                          // ② 后 B > c，不回绕
if cnt < 2                              goto skip   // ③ 不足一个 16B 块
big = 2^50
if cnt >= big || c >= big               goto skip   // ④ 大数闸
if base1 < 0 || base1 >= big            goto skip   // ⑤ base1+c 不回绕的充分条件
if base2 < 0 || base2 >= big            goto skip
a1 = base1 + c ; a2 = base2 + c
if a1 < 0 || a1 >= big || a1+cnt >= big goto skip   // ⑥ 线性推进地址不回绕
if a2 < 0 || a2 >= big || a2+cnt >= big goto skip
if a1 == a2                             goto lgo    // ⑦ 两行完全相同 → 可向量化
if a1 <  a2 goto llt
if a1 - a2 < cnt                        goto skip   //    两行部分重叠 → 交回标量
goto lgo
llt:
if a2 - a1 < cnt                        goto skip
lgo:
dbase = dp + a1*8 ; abase = dp + a2*8
if dbase/abase 不在 [0, big)            goto skip   // ⑧ 地址闸（与 ④⑤⑥合起来防回绕）
blocks = cnt >>> 1
[x86] if has_sse42 == 0 goto lslow
      OP_AVXF(..., SSE4.2 位) ; goto ldone          // SSE4.2：pcmpgtq 路径
lslow:OP_AVXF(...)                                  // SSE2 基线路径
ldone:[A64] OP_AVXF(...)                            // NEON 路径
c = c + blocks*2
skip:
<原来的 S_WHILE lowering，一行不动>                  // 标量尾（剩余 0/1 个元素）
```

**语义等价性**（逐位，不是近似）：

* 向量段处理 `c .. c+2*blocks-1` 共 `2*blocks <= cnt` 个元素，剩 0 或 1 个
  由原标量循环按原顺序补齐；不重不漏。
* 每通道结果 = `min_signed64(d1, d2)`，与 `if d2 < d1 { d2 } else { d1 }`
  逐位相同（相等时两值相同）。
* **行重叠守卫不能省**：`a1 > a2` 且两行部分重叠时，标量循环的写会被后续
  迭代的 row2 读看到（传播语义）；SIMD 先装后存会改变它。`a1 == a2`
  （同一行）时每通道的 d2 只读本通道旧值，没有跨通道依赖，仍可向量化。
* ④⑤⑥⑧ 保证 `base+c`、`(base+c)*8`、指针线性推进与地址加法都留在 int64
  正区间；超出 2^50 就交回标量（用户态地址 << 2^47，2^50 是保守上界）。

## 3. 实现

### 3.1 opcode 与 lowering

* `const OP_AVXF = 97`（接在 `OP_AVXM = 96` 后），`_op_names_str` 追加
  `AVXF`（`check_op_names`：98 项 0..97 逐项对上）。
* `_avxf_match(fc, nd, out)`：只读匹配，输出 `[c, B, dp, base1, base2, ba]`
  的 vreg；`_avxf_pre(fc, nd)` 在 `S_WHILE` lowering 里紧跟 `_avxm_pre`
  调用。命中先发守卫 + `OP_AVXF` 并推进 `c`，随后继续原 `S_WHILE`
  lowering 作标量尾。
* `OP_AVXF` 的 IR 形态：`dst` = row1 首字节地址（被读）、`a` = row2 首
  字节地址、`b` = 运行期块数、`imm = (ba_vreg << 16) | buf`，第 62 位 =
  SSE4.2 路径位。`(imm >> 16) & 0x3FFFFFFF` 是 `ba` 的 vreg —— 这是
  qlmc 第一个「imm 里打包 vreg」的操作码，所以新增 `_op_imm_vreg` 并把它
  接进所有算使用次数的地方（`_opt_mark` / `_opt_writes` / `_ir_emit` 的
  vend / `_licm_one` / `_licm_reads` / `_licm_ranges` / `_alloc_vars` /
  `_rebuild_temp_ends`），漏一处就会 DCE 删定义或分配器提前复用寄存器。
* `OP_AVXF` 与 `OP_AVXM` 一起进入内存屏障清单（LICM 的 callish、load
  hoist、`_vec_field` 缓存 stop），因为它会写 row1。

### 3.2 x86-64 发射器（`_emit_avxf`，双路径）

寄存器约定：RCX = row1 指针、RDX = row2 指针、RAX = 块计数；
XMM0/XMM1 = 两个操作数，XMM2..XMM5 = 比较临时，XMM6 = 符号位常量，
XMM7 = `[ba, ba]`。进段保存 XMM0..XMM7（16 个帧槽 = 128 B），出段恢复。

结构：先 `blocks & 3` 个单块（每块 2 元素），再 `blocks >> 2` 轮 4 块
（8 元素/轮）；计数为 0 时用 `test/jz` 跳过。

* **SSE4.2 路径**（10 条/2 元素）：
  `movdqu x`、`paddq x,[ba,ba]`、`movdqu y`、`movdqa m,y`、
  `pcmpgtq m,x`（m = y > x = x < y）、`movdqa t,x`、`pxor t,y`、
  `pand t,m`、`pxor t,y`、`movdqu [row1],t`。
* **SSE2 基线路径**（20 条/2 元素）：SSE2 没有 64 位有符号比较，用 32 位
  `pcmpgtd` 拼：
  `x_hi = pshufd(x,0xF5)`、`y_hi = pshufd(y,0xF5)`、
  `eq_hi = pcmpeqd(x_hi,y_hi)`、`m_hi = pcmpgtd(y_hi,x_hi)`；
  低 32 位无符号比较用 `(x^S)`/`(y^S)`（S = 每个双字 0x80000000）再做
  `pcmpgtd`；`m = m_hi | (eq_hi & m_lo)`，最后
  `y ^ ((x ^ y) & m)` 选 min。

### 3.3 A64/NEON 发射器（`_emit_ir_a64_avxf`）

NEON 的 `SMIN` 只支持到 32 位（2S/4S），没有 2D 形式。用无符号饱和减法
求有符号 64 位 min（9 条/2 元素）：

```
x = row2 + ba ; y = row1
x' = x ^ S ; y' = y ^ S              // 有符号序 → 无符号序
t  = uqsub(y', x') = max(y' - x', 0)
m  = cmeq(t, #0)                     // y' <= x' ⇔ y <= x，全 1 掩码
res = bsl(m, y, x)                   // BSL 的目的寄存器是掩码 → m ? y : x
row1 = res
```

4 块/轮（8 元素/轮）。新增 8 个编码助手（`_a64_str_q`、`_a64_vec_dup_2d`、
`_a64_vec_movi_16b_80`、`_a64_vec_shl56_2d`、`_a64_vec_eor_16b`、
`_a64_vec_uqsub_2d`、`_a64_vec_cmeq_2d_zero`、`_a64_vec_bsl_16b`），每个
都先用 GNU as 逐条对拍编码（`uqsub` 0x6EF32EB3、`cmeq` 0x4EE09A73、
`bsl` 0x6E601C00 基址等，见 §5.3 的字节检查）。

### 3.4 运行期 ISA 探测（x86）与 `--no-avxf`

SSE4.2 的 `pcmpgtq` 路径比 SSE2 基线快约一倍，但 x86-64 基线不保证
SSE4.2。做法：**每函数一次**的 CPUID 缓存。

* `_lower_fn` 在函数体开始处记 `C_AVXENTRY = len(ir)+1`；
* `_avxf_pre` 第一次命中时创建一个隐藏变量 `C_AVXISA`，在函数入口插
  `CALLRT RT_CPUID1ECX` + `AND (1<<20)`（只做一次/函数，不是每轮）；
* 守卫里 `test/jz` 在两条发射路径间选；`OP_AVXF` 的 imm 第 62 位决定
  走 `pcmpgtq` 还是 SSE2。
* A64 恒有 NEON，不做探测；`--target arm64` 的产物不受 CPUID 影响。
* `--no-avxf`（`SW_TARGET` bit 19）在 `_avxf_pre` 入口直接返回 0：
  **零 IR/零 vreg/零帧槽**。`--no-avxf` 下 b49_floyd 与正向夹具的 ELF
  产物与 v5.62 基线逐字节相同（§7.2），是"非命中形状绝不改产物"的结构性
  证据。

## 4. 为什么保留 SSE2 基线路径

本机（Xeon D-1581 / Broadwell）实测同一个 Floyd 内层：

| 版本 | 每 2 元素指令数 | 相对标量参照（同源 3 语句循环） |
|---|---:|---:|
| 标量（qlmc 原产物，20 条/元素） | — | 1.00× |
| SSE2 基线（32 位高低半字拼比较） | 20 | 0.75–0.80×（**比标量慢**） |
| SSE4.2 `pcmpgtq` | 10 | **1.45–1.50×**（对照 `auto_vec_floyd_x86` 的 2.1–2.9×） |

所以 SSE2 路径是**可移植性兜底**，不是性能路径；性能来自运行期选中的
SSE4.2。两条路径都发射、都在测试里真实执行（原生 + `-cpu core2duo`），
产物/输出逐字节一致。A64 NEON 路径（9 条/2 元素）不依赖运行期探测。

## 5. 夹具与判据脚本

### 5.1 `tests/auto_vec_floyd.qma`（正夹具，三端）

每段都配同源标量参照（`ref_floyd` 多一条 `let d3 = d2` → 不匹配）逐元素
比较；覆盖：

* 144 组边界值全配对：`0/±1/2^31±/2^32±/int64 极值/同高半字跨 2^31 低位`
  （12×12 全组合；同时测 SSE2 高低半字拼接与 SSE4.2 `pcmpgtq`）；
* `ba` ∈ {0, ±1, 12345, ±2^31, 2^32, INT64_MAX, INT64_MIN+1, 1000000007}；
* 长度 0/1/2/3/4/5/7/8/9/15/16/17/31/32/33/63/64/65（单块、多块、奇数尾）；
* `c` 非零起点（剩 1/2/3/0 个）、`B` 为负、`c >= B`（0 次循环）、
  `c` 负起点（标量路径且索引安全）；
* 同行（`base1 == base2`，`ba` 为负 → 每格更新）、两行前后不相交
  （`base1 < base2` 与 `base1 > base2` 两种）、部分重叠（`|a1-a2| < cnt`，
  必须交回标量）；
* 稳定 stdout（只打校验和），ELF/PE/A64 三端逐字节相同。

`tests/auto_vec_floyd_neg.qma`（负夹具，11 个近形函数）：依赖链、下标别名、
写同一元素、非连续 stride、步长 2、条件反向、存错值、多一条 let、
两个指针、带 else、两条 let 顺序交换；**一个 `AVXF` 都不许有**，ELF/A64
产物与基线逐字节相同。

`tests/auto_vec_floyd_x86.qma`（x86 专项）：XMM0..7 保存恢复、f64 变量
（XMM6/7）跨向量段保持、`bench` 性能段（TV/TS）。

### 5.2 `tests/auto_vec_floyd_test.py`（32 项判据）

`python3 tests/auto_vec_floyd_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe`
实测输出（摘要）：

```
正向夹具 rc=0、AUTOVEC_FLOYD_OK
irdump run_floyd 有 AVXF；ref_floyd / 11 个负向函数均无 AVXF
正向 ELF 含 SSE4.2 pcmpgtq + SSE2 pshufd/pslld + movdqu 载/存
qemu-x86_64 -cpu core2duo（SSE2 基线路径）stdout 与原生 ELF 相同
qemu-x86_64 -cpu max stdout 与原生 ELF 相同
--check-opt 构建通过
正向 A64 产物含 NEON uqsub/cmeq/bsl/dup 编码
qemu-aarch64 正向/负向产物 stdout 与 x86 ELF 逐字节相同
PE 正向产物 stdout 与 ELF 逐字节相同
XMM0..7 保存恢复 + f64 跨向量段保持（夹具 assert 全过）
TS/TV=2.71x（baseline_TV/new_TV=2.08x~2.14x）
正向 stdout 与 baseline 相同；正向 ELF 与 baseline 不同
--no-avxf 正向 ELF 与 baseline 逐字节相同
负向夹具 ELF/A64 与 baseline 逐字节相同
```

### 5.3 编码对拍（GNU as / qemu）

新增的 8 个 A64 编码助手都用 `aarch64-linux-gnu-as` 逐条对拍，例如
`uqsub v19.2d,v21.2d,v19.2d` = `6EF32EB3`、`cmeq v19.2d,v19.2d,#0` =
`4EE09A73`、`bsl v16.16b,v17.16b,v19.16b` = `6E731E30`；
`_a64_vec_bsl_16b` 的实测语义是 **Vd 为目的兼掩码**：
`Vd = (Vd & Vn) | (~Vd & Vm)`（第一版按"掩码在 Vm"实现，qemu 上用
`dup/cmeq/uqsub/bsl` 最小探针当场抓到错值，修法见 §3.3）。

### 5.4 `tools/dev/opt_diff_fuzz.py`

新增 `floyd` 形状（正变体：两行不相交/同行/部分重叠/非零起点/负起点；
负变体：依赖链/条件反向/多一条 let/非连续 stride/指针不同/存错值），
coverage 表新增 `AVXF` 列。实测：

```
python3 tools/dev/opt_diff_fuzz.py --qlmc /tmp/avxf/q2.exe --n 40 \
  --only floyd --jobs 6
→ pass 40 / semantic 0 / capability 0 / timeout 0

python3 tools/dev/opt_diff_fuzz.py --qlmc /tmp/avxf/q2.exe --coverage 12 \
  --only floyd
shape        N  hoist   AVXV   AVXW   AVXM   AVXF  CMOVC  CALL=0  avg_ir
floyd       11     --     0%     0%     0%    54%     0%     0%     114
```

## 6. 性能

### 6.1 b49_floyd（两趟 × min-of-5 交替 A/B；core 11）

命令：`QLMC=<编译器> taskset -c 11 python3 bench/speed/run.py --langs
quelmara c --only b49_floyd --reps 25 --no-bounds-check`；两趟顺序分别为
A/B 与 B/A。

| 趟 | 顺序 | 基线 Q (ms) | 新 Q (ms) | 同趟 C (ms) | 新/基线 | 新/C | 基线/C |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | base→new | 1.774361 | **0.802229** | 1.210880 / 1.222605 | 0.452（−54.8%） | **0.656×** | 1.465× |
| 2 | new→base | 1.793201 | **0.803218** | 1.213445 / 1.224714 | 0.448（−55.2%） | **0.662×** | 1.464× |

验收线 `≤1.15×`；实测 **0.66×**（比 C 快）。基线数字与
`docs/reports/V562-PERF.md` 的 1.770 ms / 1.41× 同量级（本机噪声内）。

### 6.2 内层基准（`tests/auto_vec_floyd_x86.qma bench`）

同进程 `TV`（向量版 Floyd 内层，min-of-5）与 `TS`（多一条 let 的标量
参照，min-of-5），4096 元素 × 100 轮：

| 编译器 | TV (ns) | TS (ns) | TS/TV |
|---|---:|---:|---:|
| v5.62 基线 | 565,428 | — | —（基线 VS 原生 VS 向量化：baseline_TV/new_TV = 2.08–2.14×） |
| 新编译器 | 271,668–289,115 | 737,125–847,047 | **2.71–2.93×** |

### 6.3 全表回归

76 个 bench 的 ELF 产物逐一编译比对（`bench/speed/run.py --langs
quelmara --reps 1`，两个编译器各一遍）：

* **默认：75 个逐字节相同 / 1 个变化（仅 `qlm_b49_floyd`，7937 → 9647 B）**；
* `--no-avxf`：**76/76 与基线逐字节相同**（见 §7.2）。

未命中形状的产物逐字节不变 ⇒ 除 b49_floyd 外没有任何 benchmark 的生成
代码变化，不存在"隐藏的性能回归"。

## 7. 产物 A/B

### 7.1 默认编译

| 目标 | 相同 | 变化 | 归因 |
|---|---:|---:|---|
| 76 个 bench ELF | 75 | 1 | `b49_floyd`（命中 `OP_AVXF`） |
| 正夹具 ELF/PE/A64 | — | 1 | `auto_vec_floyd`（命中 AVXF；三端 stdout 相同） |
| 负夹具 ELF/A64 | 1 | 0 | 11 个近形函数全部不命中 |

### 7.2 `--no-avxf`

| 输入 | 编译器 | 产物 sha256 | 结果 |
|---|---|---|---|
| `bench/speed/quelmara/b49_floyd.qma`（ELF） | 新 + `--no-avxf` | `f446b1b5…` | 与 v5.62 基线**逐字节相同** |
| `tests/auto_vec_floyd.qma`（ELF） | 新 + `--no-avxf` | `3b99d7d3…` | 与 v5.62 基线**逐字节相同** |
| 76 个 bench ELF（整批） | 新 + `--no-avxf` | 逐文件 sha256 | **76/76 与基线逐字节相同**（0 个变化） |

`--no-avxf` 下 `_avxf_pre` 入口即返回 0：不 `_vnew`、不 `_ir_emit`、
不 `_st_units`，所以隐藏的 `C_AVXISA` 变量和 16 个 XMM 保存槽都不会出现。

## 8. 自举与门禁

### 8.1 冷编自举（官方口径，`--target win`）

| 步 | 编译器 | 产物 sha256 | 大小 |
|---|---|---|---|
| q1 | 基线 `def79528…` | `433d9475…` | 1,863,168 |
| q2 | q1 | `433d9475…` | 1,863,168 |
| q3 | q2 | `433d9475…` | 1,863,168 |

`cmp q1 q2` 与 `cmp q2 q3` 均为空。q1 由 v5.62 发布编译器编出，q2/q3 由
前一级编译器编出；三者逐字节相同 = 编译器源码在自身语义下达到不动点。
（`tools/stage0/qlm_cli.py` 的产物是 12.5 MB 的 stage-0 构建，与 qlmc 自举
链不是同一条产物口径，不作为逐字节判据；本项目官方不动点判据是
`build_all.py` 的 stage-1 == stage-2。）

### 8.2 门禁（本工作树实跑，编译器 sha256 `433d9475…`）

| 门禁 | 结果 |
|---|---|
| `gate_all.py`（24 项） | 全 PASS（日志见附录 A） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | 通过 / 失败 0 |
| `tests/auto_vec_floyd_test.py --baseline …` | 32 通过 / 0 失败 / 0 跳过 |
| `tests/auto_vec_test.py` | 82 通过 / 0 失败 / 5 跳过 |
| `tests/auto_vec_dot_test.py` | 14 通过 / 0 失败 / 1 跳过 |
| `tests/auto_vec_copy_test.py` | 29 通过 / 0 失败 / 0 跳过 |
| `tests/elf_diff.py` | PASS（KNOWN-RED 0） |
| `check_docs.py` | PASS |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS（已知缺口 107 ≤ 108） |
| `check_bad.py` | PASS（110 个负向用例） |
| `check_op_names.py` | PASS（98 项 0..97） |
| `check_frame_slots.py` | PASS（新增函数均在 416 槽内） |
| `check_static_words.py` / `check_names` / `check_origin` | PASS |
| `tools/dev/opt_diff_fuzz.py --only floyd --n 40` | pass 40 / semantic 0 |

## 9. 未覆盖边界

* 只认**同一行连续 j**、步长 1、两行偏移是 `base + c` 的形状；
  `base + c*2`、`base + c + 1`、常量下标、反向循环、步长≠1 一律标量。
* 只认 `mem_load64`/`mem_store64`（8 字节 int）；`vec[int].get/set` 的
  运行期越界检查版本、`[N]int` 直接下标版本未接（后续可以按同一守卫
  模板扩展，但需要把越界 fail-fast 语义一起证）。
* 只认 `d2 = ba + load` / `if d2 < d1` / store `d2` 的窄方向；`d1 > d2`
  等价形状保守地交回标量（负夹具登记，产物逐字节不变）。
* 行部分重叠整段交回标量（`a1 == a2` 同行仍向量化）；`a2 > a1` 的
  "只可能向前读"情形本可放宽，本版不做。
* x86 运行期 CPUID 每函数一次；若一个函数里有多个 AVXF 循环，共享同一个
  隐藏变量（不是每循环一次）。
* SSE2 基线路径比标量慢（本机 0.75–0.80× 于标量参照）：它只用于
  无 SSE4.2 的老 CPU，性能路径是 SSE4.2 与 A64 NEON。
* `i32`/`f64` 元素的 min-plus 未做（Quelmara 的 int 固定 64 位；f64 的
  结合律/NaN 语义需要单独论证）。
* `--no-avxf` 只关 `OP_AVXF`，不关已有的 AVXV/AVXD/AVXW/AVXM。

## 附录 A：复现命令

```bash
# 冷编 q1→q2→q3 + 不动点
WINEDEBUG=-all wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma \
  --target win -o /tmp/q1.exe -j4
WINEDEBUG=-all wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma \
  --target win -o /tmp/q2.exe -j4
WINEDEBUG=-all wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma \
  --target win -o /tmp/q3.exe -j4
cmp /tmp/q1.exe /tmp/q2.exe && cmp /tmp/q2.exe /tmp/q3.exe

# b49 A/B（两趟交替）
QLMC=$PWD/build/qlmc_base.exe taskset -c 11 python3 bench/speed/run.py \
  --langs quelmara c --only b49_floyd --reps 25 --no-bounds-check
QLMC=$PWD/build/qlmc.exe taskset -c 11 python3 bench/speed/run.py \
  --langs quelmara c --only b49_floyd --reps 25 --no-bounds-check

# 夹具（三端 + SSE2 回退 + 性能）
python3 tests/auto_vec_floyd_test.py --qlmc build/qlmc.exe \
  --baseline build/qlmc_base.exe

# 优化器差分模糊（新增 floyd 形状 + AVXF 覆盖列）
python3 tools/dev/opt_diff_fuzz.py --only floyd --n 100 --jobs 6
python3 tools/dev/opt_diff_fuzz.py --coverage 20 --only floyd

# 门禁
python3 tools/dev/gate_all.py
```
