# docs/reports/AUTOVEC2-REPORT.md —— 自动向量化 v2（SSE2 int64 点积）

> task-40 / 分支 `vec2`（基于 master `2adbc94`）；承接 `docs/reports/AUTOVEC-REPORT.md`（v1：归约）。
> 本文所有数字都是本工作树实测（Linux + wine 跑 qlmc 的 PE，ELF 产物原生跑）。
> 复跑命令见 §9。

## 0. 结论（先看这一段）

- **新增点积形状**：qlmc 在 lowering 期识别
  `for i in LO..HI { acc = acc + a[i] * b[i] }`（及 `b[i] * a[i]`、`+=` 写法），
  两个数组都是**字面量长度的定长 `[N]int`**，`0 <= LO <= HI <= min(len(a), len(b))`
  编译期可证，直接生成 SSE2 点积块 `OP_AVXD = 94`：
  **8 元素/轮主循环（4 对 × 10 条指令）+ 4 元素块 + 0..3 个标量尾**。
- **语义逐位相同（不是近似）**：Quelmara 的 `int` 是 64 位，而 SSE2 没有 64 位整数
  乘法。每个乘积按 `x*y = xl*yl + ((xl*yh + xh*yl) << 32) (mod 2^64)` 拆成
  **3 条 `pmuludq`**（`xh*yh` 在 2^64 处溢出、恒为 0）；低 64 位与有无符号无关，
  所以与标量 `imul` **逐位等价**（含 64 位回绕）。任务书里"两次 `pmuludq`
  拼 64×64"不够：每对元素有 6 个 32×32 乘积，一条 `pmuludq` 只给 2 个（§3.2）。
- **失败方向安全**：`_avxd_match` 只读 AST / 类型表，**不产生任何 IR 或 vreg**；
  不匹配直接返回 0，原 lowering 一行不动。A64 / Mach-O 在 `_avxd_try` 入口
  `_cur_arch() != ARCH_X64` 直接短路；A64 产物逐字节相同（§5.5）。
- **性能（默认构建，带越界检查）**：`tests/auto_vec_dot.qma` 同进程 5 轮取最小，
  **向量段 3.12–3.14 ms vs 标量段 8.90–8.94 ms = 2.83–2.86×**（判据 ≥1.5×）；
  对标改动前编译器同源同参数 **2.84–2.92×**。
  纯 SIMD 增益（`--no-bounds-check`）**1.50–1.52×** —— 这是 SSE2 的硬件天花板
  （3 条 `pmuludq` 打满 p0 = 1.5 拍/元素，§4.3），不是实现缺陷。
- **非匹配产物逐字节不变**：453 个带 `fn main` 的夹具 A/B（`tests/` +
  `tests/selfhost/` + `bench/speed/quelmara/`）**382 个逐字节相同、1 个不同**
  （恰好是本任务新增的 `tests/auto_vec_dot.qma`）、70 个两侧都编不过（平台边界）、
  **0 个单侧失败**；76 个基准（`--no-bounds-check`）**76/76 逐字节相同**。
- **自举 / 冷编不动点**：PE 侧 `build/qlmc.exe`（改动前）→ `build/qlmc_new.exe`
  → 自编 `pe2` → `pe3`，**四者 sha256 全相同**；ELF 侧连编两代
  `q2 == q3` 逐字节相同（`q2`/`q3` = 新编译器编自己；seed 编译器是更老的
  `/tmp/sub_c.exe`，它对**改动前**源码也是"第二代码才稳定"，见 §5.6 的对照）。
- **门禁**：`auto_vec_test` **55 PASS / 0 FAIL / 0 SKIP**（带 baseline；v1 的
  31 项全在且全过）、`elf_diff`（6 个 autovec 用例）**6/6 PASS**、
  `check_docs` PASS、`check_cases --strict --max-gap 108` **RATCHET PASS**
  （108 <= 108）、`check_bad` PASS（107/107）、`check_op_names` PASS
  （95 项 0..94 逐项对上）、`check_frame_slots` PASS。
- **未做**（诚实边界）：`vec[int]` 点积、f64 点积、A64/NEON 点积、AVX2 加宽、
  16 元素/轮展开、运行时长度守卫、32 位元素特化。见 §8。

## 1. 改了哪些文件

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | ① `_avx_try` 末尾改接 `_avxd_try`（归约不匹配时再试点积，没有其它改动）；② 新增 `_avxd_match` / `_avxd_emit` / `_avxd_try`（形状匹配 + 发 IR）；③ 新 opcode `OP_AVXD = 94` + 发射器 `_emit_avxd` + 双元素序列 `_avxd_pair` + `_sse_pshufd`；④ `_emit_ir` 分派；⑤ `_op_names_str` 追加 `AVXD`；⑥ 优化/分配记账三处（`_opt_mark`、`_alloc_vars` 的 ×16 深度权重与 dst 读、`_rebuild_temp_ends` 的 dst 读） |
| `tests/auto_vec_dot.qma` | **新增**：10 段点积正例（整段 / 非零起点 / span 4 / span 13 / 同函数两段 / 两个数组长度不同 / 非零初值 / 交换写法 / 局部数组 / 累加器落帧槽）+ 每段配"变量上界"的标量参照 + 性能段（`perf_vec` vs `perf_scalar`） |
| `tests/auto_vec_nomatch.qma` | 把 v1 的 `dot`（现在**应该**命中）改成 `dot_var_bound`（变量上界），新增 8 个点积型近失：3 数组连乘 / 下标错开 / 两个下标 / 上界超长 / i32 / f64 / vec / 体内存储；负向函数 14 → 22 |
| `tests/auto_vec_dot_test.py` | **新增**：点积形状的**聚焦**复跑脚本（约 2 s，19 项；与 `auto_vec_test.py` 共用构建/运行 helper）：正例 + stdout A/B + IR + 机器码 + 产物 A/B + 性能 + A64 短路（产物相同 + qemu 运行）+ `--check-opt` |
| `tests/auto_vec_test.py` | 新增点积判据：正例 stdout、`AVXD` IR、`pmuludq`/`pshufd` 机器码、点积 A/B（产物必须**不同**）、stdout 逐字节、性能（默认构建 ≥1.5× + `--no-bounds-check` 回归守卫 + 对标 baseline）、PE 路径、`--check-opt`；负向判据同时查 `AVXV`/`AVXD`。另修正 v1 遗留的"归约段对标 baseline ≥1.5×"判据（baseline 现已含 v1，改成"无退化"，理由写在代码注释里） |
| `tests/qlmc_test.py` | `CASES` 末尾登记 `auto_vec_dot.qma`（`check_cases` 棘轮保持 108 不新增缺口） |
| `docs/06-status.md` / `docs/07-gaps.md` | 性能线状态与缺口表补 v2 点积（未动版本号） |
| `docs/reports/AUTOVEC2-REPORT.md` | 本文 |

> 没动 `VERSION`（仍 5.58.0）、没动 `OP_AVXV` 的发射器（归约路径一行未改，所以
> 归约产物逐字节不变是结构性的）、没动 A64 后端。

## 2. 识别的形状（精确口径）

### 2.1 匹配条件（全部满足才发 `OP_AVXD`，任何一条不满足 → 零 IR、原 lowering 原样执行）

```
for i in LO..HI { acc = acc + a[i] * b[i] }     // LO、HI 是整数字面量
for i in LO..HI { acc = acc + b[i] * a[i] }     // `*` 可交换，左右都认
for i in LO..HI { acc += a[i] * b[i] }          // += 在解析期展开成同一形状
```

- `LO` / `HI`：`E_NUM` 字面量，`0 <= LO <= HI <= 两个数组长度`。
  不要求 `LO..HI` 等于整段 —— 只要编译期能证所有下标在界内，越界检查就能整段省掉。
- 循环体**恰好一条** `S_ASSIGN`，右侧恰好 `acc + (X * Y)`，X、Y 都是
  `E_INDEX(数组变量, 本循环的循环变量)`；`acc` 是左边那个已存在的可写 int 变量。
- 两个数组：定长 `[N]int`（元素必须是 `TY_INT`），局部变量或按值拷进帧区域的
  数组形参；住在帧里（`vloc < 0`，与 `_addr_of` 的约定一致）；**允许不同长度**
  （只要 `HI <= 两边的长度`，逐数组判），也允许同一个数组（`a[i]*a[i]`）。
- 区间跨度 `< 4` 不认（连一个 4 元素块都没有，收益为负）。
- 循环变量 / 数组 / 累加器三者**不允许**互相重合（`acc` 不能是循环变量，数组不能是
  `acc`）。

### 2.2 语义论证（为什么可以跳过越界检查、为什么结果逐位相同）

1. **界内可证**：`0 <= LO <= HI <= len(a) <= len(b)` 都是编译期字面量事实。
   向量段覆盖 `[LO, LO+cnt)`（`cnt = (HI-LO) & ~3`），尾部覆盖 `[LO+cnt, HI)`，
   都不越界；尾部保留原标量体（含两个数组的越界检查），语义与标量版完全一致。
2. **整数环里恒等**：64 位整数加/乘在 mod 2^64 下构成交换环。点积只是把
   "逐元素累加"换成"分组求和各通道、再横向相加"，**逐位相同**，不依赖任何
   取值范围假设（不是"通常成立"）。
3. **64×64 → 低 64 位只需要 3 个 32×32 乘积**（§3.2 的证明），且低 64 位与
   有无符号无关 —— `pmuludq` 当无符号乘用，结果与标量 `imul` 逐位等价。
4. **XMM 状态**：点积段用 XMM0..XMM5，**进段全存、出段全取**（12 条 movdqu，
   每段循环一次，摊到 8 元素/轮可忽略）。`xmm_load(槽, addr)` 的槽 0..7 是用户
   可见的物理寄存器，所以比 v1 的归约段多存 4 个（归约只用 4/5）。
5. **失败方向安全**：匹配只读 AST / 类型表；不匹配 = 零 IR / 零 vreg / 零帧槽，
   原 lowering 一行不动 —— "非匹配产物逐字节不变"是结构性的（§5.3 实测）。

## 3. 生成的指令

### 3.1 每对元素 10 条（主循环 4 对 = 8 元素/轮）

```asm
movdqu xmm0, [rcx+D]      ; a[2k], a[2k+1]
movdqu xmm1, [rdx+D]      ; b[2k], b[2k+1]
pshufd xmm2, xmm0, 0xF5   ; a 每通道高 32 位（偶位双字）   p5
pshufd xmm3, xmm1, 0xF5   ; b 每通道高 32 位               p5
pmuludq xmm3, xmm0        ; c2 = a_lo * b_hi               p0
pmuludq xmm2, xmm1        ; c1 = a_hi * b_lo               p0
pmuludq xmm0, xmm1        ; p00 = a_lo * b_lo              p0
paddq  xmm2, xmm3         ; cross = c1 + c2                p1
paddq  xmm4, xmm0         ; acc_lo += p00                  p1
paddq  xmm5, xmm2         ; acc_cross += cross             p1
```

主循环（`cnt/8` 轮）：`4 × 上述 10 条 + add rcx,64 + add rdx,64 + sub rax,1 + jnz`
= **44 条/8 元素**；`cnt%8==4` 时再补 2 对（无分支）；收尾
`psllq xmm5,32 ; paddq xmm4,xmm5 ; movdqu [sum],xmm4 ; add dst,[sum] ; add dst,[sum+8]`，
尾部 0..3 个元素走原标量体。

### 3.2 为什么是 3 条 `pmuludq`（任务书"两次"不够）

`x = xh*2^32 + xl`、`y = yh*2^32 + yl`，展开：

```
x*y = xl*yl  +  (xl*yh + xh*yl) * 2^32  +  xh*yh * 2^64
```

模 2^64 时最后一项恒为 0，所以一对元素需要 6 个 32×32 乘积
（`xl*yl`、`xl*yh`、`xh*yl` × 两个元素）。一条 `pmuludq` 在**两个 64 位通道**上
各做一次 32×32→64，即每条给 2 个乘积 —— **6 / 2 = 3 条，一条都省不掉**。
`pshufd 0xF5` 把高 32 位搬到偶位双字（`pmuludq` 只取偶位双字作乘数），
而不用 `psrlq`：Haswell/Broadwell 上 `psrlq` 与 `pmuludq` 同抢 **p0**，会让这段
从 4 拍/2 元素退化到 6 拍/2 元素（stage-0 `@simd` v1.85 的教训，
`docs/06-status.md` §3.4f 已记录；本次沿用 `pshufd`）。

**交叉项不在每轮左移**：`acc_cross` 单独累加，收尾统一 `psllq 32`
—— `(Σc) << 32 ≡ Σ(c << 32) (mod 2^64)`，每对元素省一条本会落在 p0 的指令。

### 3.3 寄存器 / 帧槽

- 保留暂存（永不持有 vreg，`_emit_csubvn` 同一依据）：`RCX` = `&a[LO]`、
  `RDX` = `&b[LO]`（每轮 +64）、`RAX` = 轮数（收尾当横向求和的中转）。
- XMM4 = `acc_lo`、XMM5 = `acc_cross`、XMM0..XMM3 = 每对元素的装载/拆分/乘积临时。
- 帧槽 12 个（`imm = (cnt << 16) | buf`）：
  `[buf..buf+3]` 32B 存 XMM4/5、`[buf+4..buf+5]` 16B 横向求和、
  `[buf+6..buf+11]` 64B 存 XMM0..3。`_avxd_try` 在 `C_ST + 18 <= 416` 时才做，
  余量不够就走标量（"本来编得过的函数"不会因为自动向量化撞帧上限）。

## 4. 性能

### 4.1 判据口径

`tests/auto_vec_dot.qma` 的 `perf_vec`（字面量上界 → 向量）与 `perf_scalar`
（变量上界 → 标量）在**同一个二进制**里，`[160]int` × 2、`REPS=30000`
（每段 480 万元素），进程内 `now_ns`、5 轮取最小。

**判据取默认构建（带越界检查）**：点积的向量段同时省掉了两个数组的逐元素
越界检查（`LO..HI` 编译期字面量、界已证），这是**可证**的收益，也是
`docs/06-status.md` §3.4f 对 int 点积的既有定性（"收益主要来自跳过越界检查"）。
纯 SIMD 增益另测（`--no-bounds-check`），只做回归守卫 —— 因为它的天花板是
硬件给的（§4.3）。

### 4.2 实测（`taskset -c 5`，3 次独立运行的 5 轮最小值）

| 二进制 | TV（向量段） | TS（标量段） | TS/TV |
|---|---|---|---|
| 新编译器，**默认构建** | **3.12–3.14 ms**（0.65 ns/元素） | **8.90–8.94 ms**（1.86 ns/元素） | **2.83–2.86×** |
| 新编译器，`--no-bounds-check` | 3.13–3.19 ms | 4.76–4.77 ms | **1.50–1.52×** |
| 改动前编译器，默认构建（两段都是标量） | 8.90–8.97 ms | 8.90–8.94 ms | 1.00× |
| 改动前编译器，`--no-bounds-check`（两段都是标量） | 4.30–4.32 ms | 4.34–4.35 ms | 1.01× |

- 对标改动前编译器（同源、同参数、默认构建）：**8.90 / 3.12 = 2.84–2.92×**（判据 ≥1.5×）。
- `auto_vec_test` 的判据是 5 轮取最小：多次运行给出 2.83 / 2.84 / 2.85 / 2.86×。

### 4.3 为什么纯 SIMD 的天花板是 ~1.5×（端口论证）

每对元素 3 条 `pmuludq` **全部落在 p0**（Broadwell：向量整数乘只有 p0），
即 p0 上 1.5 拍/元素；3 条 `paddq` 落 p1，也是 1.5 拍/元素。两者同时打满
= **1.5 拍/元素的硬下限**，与实测 0.65 ns/元素 × 2.2–2.3 GHz ≈ 1.45–1.5 拍/元素
一致。标量点积（`--no-bounds-check`）约 0.90–0.99 ns/元素 ≈ 2.0–2.2 拍/元素
（两个数组的地址计算 + `imul` + 累加 + 循环），所以**纯 SIMD 最多 ~1.5×**。
要再快只能换 ISA：AVX2 的 256 位 `vpmuludq`（4 通道）可到 ~3×，AVX-512DQ 的
`vpmullq` 更直接 —— 但 x86-64 基线的 SSE2 目标不能无条件发 AVX，需要运行时
CPUID 分派（§8 未做）。

## 5. 判据与实测证据

### 5.1 stdout 与标量版逐字节相同

`tests/auto_vec_dot.qma` 每段点积都与"变量上界"的标量参照 `assert` 逐位相等，
收尾打 `AUTOVEC_DOT_OK`（151 字节稳定 stdout + `AUTOVEC_DOT_PERF_OK` + 校验和）。
四种口径的 stdout **逐字节相同**：

| 口径 | stdout |
|---|---|
| 新编译器 ELF（向量段） | 151 字节 `md5 03ee…`（见 §9 复跑） |
| 改动前编译器 ELF（全标量） | 151 字节相同 |
| stage-0 native | 151 字节相同 |
| stage-0 **PE**（wine） | 151 字节相同 |
| 新编译器 **PE**（wine） | 151 字节相同 |

`tests/elf_diff.py auto_vec_sum auto_vec_mul auto_vec_xmm auto_vec_nomatch
auto_vec_perf auto_vec_dot`：**6/6 PASS**（stage-0 native vs qlmc ELF，
stdout+rc 逐字节）。

### 5.2 IR / 机器码层

- `qlmc irdump`：点积正例 11 个函数全部出现 `AVXD`
  （`dot_full / dot_range / dot_small / dot_odd / dot_twice / dot_mixed_len /
  dot_seed / dot_swap / dot_local / spill_dot / perf_vec`），且**没有** `AVXV`；
  `perf_scalar`（变量上界）0 个。
- `spill_dot` 的 irdump 是 `AVXD dst=131(s35)` —— 覆盖发射器的"累加器在帧槽"
  分支（读 `[rbp+slot]` → 加两个 lane → 写回），结果与标量版相同。
- 产物字节里有 `66 0F F4`（pmuludq）、`66 0F 70`（pshufd）、`66 0F D4`（paddq）、
  `F3 0F 6F/7F`（movdqu 装载/存储）。
- 反汇编核对（`tests/auto_vec_dot.qma` 的 `perf_vec`）：主循环
  `movdqu×2 + pshufd×2 + pmuludq×3 + paddq×3`（10 条/2 元素）× 4 +
  `add rcx,64 / add rdx,64 / sub rax,1 / jne` = 44 条/8 元素，与 §3.1 逐条对上。

### 5.3 非匹配产物逐字节不变（x86 A/B）

| 对比 | 结果 |
|---|---|
| `auto_vec_nomatch.qma`（22 个近失形状，含 8 个点积型） | 新 vs 旧编译器 ELF **sha256 相同**（`75910345…8d09`，见 §9 复跑） |
| **全量扫描**：`tests/*.qma` + `tests/selfhost/*.qma` + `bench/speed/quelmara/*.qma` 共 **453** 个带 `fn main` 的夹具（`--target elf`；基准加 `--no-bounds-check` = 与 bench 框架同口径） | **SAME 382 / DIFF 1 / BOTHFAIL 70 / ONEFAIL 0**；唯一 DIFF 就是本任务新增的 `tests/auto_vec_dot.qma`（命中形状，预期变化）；70 个 BOTHFAIL 是两侧都编不出（`@ffi`/线程/generic 等平台边界，rc 相同） |
| `auto_vec_test.py --baseline` 抽的 `s1_basics / s4_agg / s6_vec` | 3/3 逐字节相同 |
| **PE（`--target win`）** | 点积夹具 PE stdout == ELF stdout；非匹配夹具 PE 产物与 baseline 逐字节相同（由 `auto_vec_test` 的 A/B 段覆盖） |

> 反向证据也在判据里：点积夹具的新旧产物**必须不同**（`auto_vec_test` 里那条
> "点积夹具：新编译器产物与标量版不同"）—— 只看 stdout 的话，"两边都没向量化"
> 也能绿。

### 5.4 A64 短路

- 小点积探针（`[16]int` × 2，字面量上界）`--target arm64`：新 vs 旧编译器产物
  **sha256 相同**（`86132f9a…0515`），qemu-aarch64 跑出 `4294960104`（正确）。
  同一条判据进 `tests/auto_vec_dot_test.py`（临时探针 + A64 产物 A/B + qemu
  stdout 与原生 ELF 逐字节相同，11 字节）。完整夹具本身在 A64 编不过是因为
  它用了 `now_ns()`/`args()`（A64 运行库 RT_34 未实现）——与自动向量化无关。
- `_avxd_try` 在 `_cur_arch() != ARCH_X64` 直接返回 0，A64 后端一行未改 ——
  和 v1 的 `OP_AVXV` 同一口径。

### 5.5 自举 / 冷编不动点

| 步骤 | 结果 |
|---|---|
| `build/qlmc.exe`（改动前，md5 `0fe26360…`）编 `bootstrap/qlmc/qlmc.qma` → `build/qlmc_new.exe` | 成功 |
| `build/qlmc_new.exe` 自编 → `pe2.exe` → 自编 → `pe3.exe` | **`build/qlmc_new.exe` == `pe2.exe` == `pe3.exe`**，sha256 `da7d21f4…7205` |
| ELF 侧 `/tmp/sub_c.exe`（更老的 seed）编 → `qlmc_new` → 自编 → `q2` → 自编 → `q3` | **`q2` == `q3`**，sha256 `57426a56…023f`（`qlmc_new` 与 `q2` 差 48 字节：seed 是更老的编译器 —— 对照：**改动前**源码用同一 seed 也是"第二代码才稳定"（`b2` == `b3`，`qlmc_base` != `b2`），与本次改动无关） |
| `check_frame_slots --qlmc build/qlmc_new.exe` | PASS：`_avxd_match` 155 槽 / `_avxd_emit` 68 / `_avxd_try` 78 / `_emit_avxd` 102 / `_emit_avxv` 100 / `_lower_stmt` 338（均 < 416） |

### 5.6 门禁

| 门禁 | 结果 |
|---|---|
| `auto_vec_test.py --qlmc build/qlmc_new.exe --baseline build/qlmc.exe` | **55 项通过 / 0 失败 / 0 跳过**（v1 的 31 项全在且全过；新增 24 项点积判据） |
| `tests/elf_diff.py`（6 个 autovec 用例） | 6/6 PASS |
| `check_docs.py` | PASS（734 个 Markdown） |
| `check_cases.py --strict --max-gap 108` | **RATCHET PASS：108 <= 108**（`auto_vec_dot` 已进 CASES） |
| `check_bad.py` | PASS：107/107 负向用例两侧都按预期拒绝 |
| `check_op_names.py` | PASS：**95 项，0..94 逐项对上**（`AVXD` 已登记，空洞 `[0]` 已登记） |
| `check_frame_slots.py` | PASS（见 §5.5） |
| `tests/qlmc_test.py` 全量 | 未在本工作树跑完（既有惯例：耗时数小时）；新用例已用**同一判据**单独跑过（stage-0 PE vs qlmc PE 的 stdout 151 字节逐字节相同，§5.1） |

## 6. 开发中踩到的坑（都已被判据钉住）

1. **`out.set(0, anv.a)` 把"变量名 id"当成"节点 id"传给了 `_addr_of`**。qlmc 里
   `E_VAR` 节点的 `.a` 是**变量名 id**（`_try_var` 要它），而 `_addr_of` 要的是
   **节点 id**（`_idx.a`）。首版写错 → `_addr_of` 拿变量名 id 去查节点表，
   报 `这个表达式不能取地址`。现在 `out` 里同时存两样东西：`out[0]/out[1]` =
   下标节点的 `.a`（节点 id，给 `_addr_of`），匹配期再用节点取名字 id 查 vreg。
2. **任务书的"两次 `pmuludq`"不够**：6 个乘积 / 每条 2 个 = 3 条。按"两次"实现
   会漏掉一个交叉项，`2^32 * 3` 这类数据直接错值（§3.2 的证明 + `dot_full`
   的跨 32 位用例钉住）。
3. **`psrlq` 取高 32 位会把这段变成 p0 单口串行**：换成 `pshufd`（p5）。
   同算法不同端口分配在 stage-0 `@simd` 上实测差 1.47×，本次直接沿用结论。
4. **`xmm_load` 的槽 0..7 是用户可见物理寄存器**：点积段用 0..5，比归约段多存
   4 个 XMM；`auto_vec_xmm.qma` 的"进段前装值、出段后取出"判据在点积上同样成立
   （`dot_local`/`perf_*` 不依赖它，但框架层面的安全性按同一口径做）。
5. **stage-0 的 f64 双数组形参缺陷**（夹具层发现，与本次改动无关）：同一模块里
   **调用**一个"两个 `[8]f64` 形参"的函数之后，后续函数的数组形参读到全 0。
   最小复现：把 `auto_vec_nomatch.qma` 的 `dot_floats(f8, f8)` 在 `main` 里调一次，
   `store_in_body` 与 `var_factor` 的输出就从 36/180 变 0/0。本夹具是**编译期**
   判据（irdump 不许出现 `AVXD`），所以 `dot_floats` 只定义、不调用（与既有
   `over_bound` 同一处理），并在注释里写明原因；stage-0 自身的问题不在本任务
   write scope。
6. **v1 的 `auto_vec_test` 有一条判据过期**：归约段的"对标改动前编译器 ≥1.5×"
   —— baseline（master）现在**已经含 v1**，归约段两侧都向量化，比值必然 1.0×。
   本版把它改成"无退化（≥0.9×）"，把"对标 baseline ≥1.5×"放到点积段（baseline
   没有 v2）；理由写在代码注释里，不是为了让门禁变绿而删判据。

## 7. 与 v1（归约）的交互

- `_avx_try` 只在 `_avx_match`（归约）返回 0 之后才调 `_avxd_try`；归约的匹配
  条件与发射器**一行未改**，所以 `auto_vec_sum/mul/xmm/perf` 的产物、stdout、
  IR 全部保持原样（§5.3 的全量 A/B 里它们的产物逐字节相同）。
- `OP_AVXD` 是**独立 opcode**（不复用 `OP_AVXV` 的 `imm` 标志位），代价是三处
  优化层记账各加一行；收益是归约路径零风险、irdump 里两种块一眼可分。
- 同一个函数里"归约 + 点积"混排：两个 block 各自存/取 XMM4/5（点积多存 0..3），
  互不影响（`dot_local`/`perf_*` 之外，`auto_vec_dot.qma` 的 `dot_twice` 覆盖
  同函数两段点积）。

## 8. 未覆盖 / 下一步（诚实边界）

- **`vec[int]` 点积**：长度是运行期的，编译期证明不了 `i < len`。下一步可发
  "运行时长度守卫 + 向量/标量双路径"，但守卫本身要 1–2 拍/元素，收益要重测。
- **f64 点积**：浮点乘加不满足结合律，向量化会改最低位 —— 自动向量化的判据是
  "逐位不变"，所以**不做**（`@simd` 的 f64 路径是有意接受语义差异的，另一条链路）。
- **A64 / NEON 点积**：`add v.2d` 能做 2×64 位通道，但没有 64 位乘；
  要点积得拆 `umull`/`umlal` 的低 64 位（4 条 32×32），需要 A64 侧向量发射器与
  qemu 判据，本轮不做（A64 产物逐字节不变）。
- **AVX2 / AVX-512**：256 位 `vpmuludq` 可把 p0 压力砍一半（~3×），
  `vpmullq` 更直接；但 x86-64 基线目标不能无条件发 AVX，需要运行时 CPUID 分派
  （qlmc 现在只有 `cpu_aes`/`cpu_pclmul` 两个探测，没有"整函数双版本"机制）。
- **更宽展开 / 对齐剥皮**：8 元素/轮已接近 p0/p1 双满；16 元素/轮只省 ~4% 的
  循环开销（4 条/8 元素），代码体积翻倍，本轮不做。
- **i32 元素特化**：`pmulld`（SSE4.1）能单条做 4 个 32×32→低 32，但
  `[N]i32` 现在也是 8 字节槽，且 32 位乘的语义与 64 位 int 点积不同（要先证明
  元素与和中不越 32 位），属独立一块。
- **Mach-O**：`_avxd_try` 里 `fc.target != 0 && != 1` 直接返回 0，与 v1 同口径。
- **`hl`/向量化后的调试信息**：与 v1 相同（语句级行表在，逐元素执行次数没有）。

## 9. 复跑

```bash
# 1) 构建（本机 qlmc 是 PE，用 wine；baseline = 改动前的 build/qlmc.exe）
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma -o build/qlmc_new.exe

# 2) 端到端判据（31 项 v1 + 24 项 v2）
python3 tests/auto_vec_test.py --qlmc build/qlmc_new.exe --baseline build/qlmc.exe
#    点积单点复跑（19 项，约 2 s）
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc_new.exe --baseline build/qlmc.exe

# 3) IR / 机器码
wine build/qlmc_new.exe irdump tests/auto_vec_dot.qma dot_full | grep AVXD
wine build/qlmc_new.exe irdump tests/auto_vec_nomatch.qma dot_var_bound | grep -c AVX  # 0

# 4) ELF 差分（stage-0 native vs qlmc ELF）
python3 tests/elf_diff.py auto_vec_sum auto_vec_mul auto_vec_xmm auto_vec_nomatch auto_vec_perf auto_vec_dot

# 5) 性能单跑（不带参数只打稳定校验和；带 bench 才打时间）
build/auto_vec/auto_vec_dot.elf bench

# 6) 自举不动点 + 门禁
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_op_names.py
python3 tools/dev/check_docs.py
python3 tools/dev/check_bad.py
python3 tools/dev/check_frame_slots.py --qlmc build/qlmc_new.exe --functions _avxd_match,_avxd_emit,_avxd_try,_emit_avxd,_emit_avxv
```

> 全量 A/B 的复跑脚本（453 个夹具、两侧 ELF、sha256 比对）见 §5.3 的口径；
> 本机实测 **382 SAME / 1 DIFF / 70 BOTHFAIL / 0 ONEFAIL**，DIFF 只有新增的
> `tests/auto_vec_dot.qma`。
