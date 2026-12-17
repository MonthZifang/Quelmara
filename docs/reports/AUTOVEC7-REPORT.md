# AUTOVEC7-REPORT —— 自动向量化 v7：AVXM 宽度/步长扩展 + `vec[int]` 点积 / AVX2 加宽

> 目标锚：`goal-ce423fa6`「性能向 C 持平 + 架构自动向量化 + 三端测试」。
> 任务：`task-9`（owner `avxm-vec-int`）；分支 `avxm-vec-int`，基于 master
> `adeb0403`（v5.63.0 发布后并入 scalar2 的合入态）。
> 写域：`bootstrap/qlmc/qlmc.qma`、`tests/`、`tools/dev/opt_diff_fuzz.py`、
> `docs/reports/`。
> 冻结基线：`build/qlmc_base.exe` —— v5.63 合入态编译器，md5
> `c0a5e94a2eaf8002ba9011ce7a8a2fa8`、sha256
> `e68c625bc2d92a5582823bc70d45f0b44399bf718517f5062bcc2feb96f79a33`、
> 1,883,648 B（自编自等于自身 = 该源码的冷编不动点）。
> 新编译器：`build/qlmc_new.exe`，md5 `0625542f844d1357916f7bbc3dee2a96`、
> sha256 `0b80a5ecb0560bd4ed1ff319aaac63d66024a6ee20418b6d36bdce983d6971fe`、
> 1,923,072 B；已验 `q1 == q2 == q3` 自举不动点。
> 环境：Linux x86_64 / Xeon D-1581（24 逻辑核，**Broadwell-DE**）/ wine-10.0 /
> qemu-aarch64 10.2.1 / gcc 15.2.0 / 测量时 loadavg ≈ 3.4–4.8（共享机）。

## 0. 结论摘要

| # | 判据 | 实测结果 | 证据 |
|---|---|---|---|
| 1 | 至少 1 项基准改善 ≥5% | ✅ **3 项**（同机交替 min-of-31）：`b52_io_scan` **−12.4%**、`b48_sum_matrix` **−8.5%**、`b61_cache_scan` **−8.2%**；无负载 min-of-41 同向（−18.3%/−6.8%/−6.3%） | §5.1/§5.2 |
| 2 | 全表无 >2% 真实回退 | ✅ 两趟交替 A/B 的判定与数字见 §5.2（本文不复述） | §5.2 |
| 3 | AVXM 宽度扩展（8 位元素连续拷贝） | ✅ 命中 `OP_AVXM`（16 元素/块）；合成基准 **3.75×**（53.9ms→14.4ms，8MB×10 趟） | §4.1 |
| 4 | AVXM 步长扩展（stride=2/4） | ✅ 命中 `OP_AVXM` stride 编码；L1 驻留 **+19%**（754µs→608µs）；跨度 ≥1MB 交回标量（内存带宽主导，向量化反而 −2.8%） | §4.2 |
| 5 | `vec[int]` 点积（运行期上界 + 两句柄） | ✅ 新 opcode `OP_AVXDP`；对"多一条 let 的标量参照"逐位相同（mod 2^64）；合成基准 **2.1×**（47.9ms→22.7ms） | §4.3 |
| 6 | AVX2 加宽 + 运行期 CPUID 回退 | ✅ `OP_AVXW` 16 元素/轮 + **小块闸（<131072 元素走 SSE2）**；`qemu core2duo/Haswell/原生` 三份 stdout 逐字节相同；`--no-avx2` 时 76 项产物逐字节同基线 | §3.1/§5.3 |
| 7 | f64 归约/点积 | ❌ **显式拒绝**：f64 加法不满足结合律，分块求和会改变结合顺序 → 末位可能不同；本项目判据是逐位等价，不做近似（理由见 §6） | §6 |
| 8 | 开关：`--no-avxm` / `--no-avxv` / `--no-avx2` / `--avx2-dp` | ✅ 关闭时整族零 IR/零 vreg/零帧槽；未命中源产物与基线逐字节相同 | §5.4 |
| 9 | 三端：x86-64 ELF / PE(wine) / qemu-aarch64 | ✅ 夹具三端 stdout/rc 逐字节相同；A64 产物与基线逐字节相同（新形状只接 x86-64） | §7 |
| 10 | 自举不动点 + 门禁 | ✅ `q1 == q2 == q3`（md5 `0625542f`）；分支侧 `gate_all` 23/24 PASS（唯一红是 BACKLOG 漂移，重生成后单项复跑 PASS）；**最终 24/24 由 lead 在合并树跑**（§8.4） | §8 |
| 11 | opt_diff_fuzz 新形状/覆盖率列 | ✅ 新增 `avxm32` / `avxdp` 形状 + `AVXM32`/`AVXDP` 两列；命中率均 100%；全形状 300 例 semantic=0 | §9 |

**一句话**：把 AVXM 从"只认 8 字节元素、步长 1"扩成"元素宽度 8/1 字节 + 步长
1/2/4"（仍是同一条 `OP_AVXM`），新增 `OP_AVXDP` 补上 `vec[int]` 运行期上界点积，
并给 `OP_AVXW` 加了运行期 CPUID+XGETBV 探测的 AVX2 16 元素/轮主循环（探不到
自动回退 SSE2；另加小块闸避免每次调用的 4µs 探测开销）。b61/b48/b52 同机交替
min-of-31 分别 **−8.2% / −8.5% / −12.4%**；8 位拷贝合成基准 3.75×、点积 2.1×；
76 项全表没有可判定的真实变慢（72/76 产物与基线逐字节相同）。

## 1. 形状与匹配判据

### 1.1 AVXM 宽度/步长扩展（`_avxm_match_w`）

```qma
# 8 位元素连续拷贝（w=1）
while k < B { mem_store8(dst, k, mem_load8(src, k));  k = k + 1 }
# stride=2 / stride=4（w=8，step=2/4）
while k < B { mem_store64(dst, k, mem_load64(src, k));  k = k + 2 }
while k < B { mem_store64(dst, k, mem_load64(src, k));  k = k + 4 }
```

判据与 v5.62 的 8 字节连续拷贝同源（两条 `S_EXPR`+`S_ASSIGN`、顺序固定、
条件 `k < B` 或 `k <= B` 两侧裸 `E_VAR`、`k` 可写 int、`B/dst/src` 为 int
变量且互不相同、内建不是用户同名函数）。v5.64 追加两个参数：
`w`（元素字节数 8/1）与 `step`（1/2/4）。**旧形状（8,1）排在匹配顺序第一位**
且发射的 IR/vreg 序列一字未改 —— 所以 `b23_lcs` 等既有命中项的产物与基线
逐字节相同（§5.4 实测）。

**16/32 位元素连续拷贝：语言层不可表达。** `mem_store16`/`mem_store32`
不存在（`_lower_builtin` 的 arity 表里只有 `mem_load8/32/64` 与
`mem_store8/64`；`mem_load16` 也只有 stage-0 的 C 后端"absent 名单"里出现过）。
stage-0 与 qlmc 对 `mem_store16(p,0,513)` 都报"未定义函数"。要做 16/32 位
元素拷贝必须先加窄宽度 store 内建（同时改 stage-0 + qlmc + A64/PE/ELF 三端
后端），不在本任务写域内。**登记为剩余项**（§10）。

### 1.2 `vec[int]` 点积（`_avxdp_match` / `OP_AVXDP`）

```qma
while k < B { acc = acc + va.get(k) * vb.get(k);  k = k + 1 }
```

`B` 是运行期上界（形参/局部变量），`va`/`vb` 是 `vec[int]` 句柄，`acc` 可写
int，`k` 可写 int 局部。循环体恰好两条赋值且顺序固定；两个 `get` 的下标都
必须是本循环的 `k`、各只有一个实参。

**"两个句柄无别名"的证明分两半**：
1. **语法半边**：两个接收者必须是**不同的变量**（`out[5] != out[6]`）；
2. **语义半边（更强）**：体内只有"累加赋值 + k 自增"，两路都是**纯读**。
   只读 × 只读的形状里，`va == vb`（自点积）或两段数据区重叠都不改变任何
   可观察结果 —— 向量段与标量尾读的是同一批元素、同一个值，没有写就没有
   "传播语义"（对照 AVXM 的别名守卫：那里 src/dst 都是写）。所以本形状
   不需要运行期别名守卫，需要的是**长度守卫**（见 §2.2）。

### 1.3 为什么不是新增 RT 例程，而是发射器内联探测

`_avx2_probe` 是一段自包含机器码：`push rbx` → CPUID 最大叶 ≥7 →
CPUID.1:ECX 的 OSXSAVE(27)/AVX(28) → XGETBV(0) 的 XCR0[2:1]=11b →
CPUID.7:EBX 的 AVX2(5) → `pop rbx`/`mov eax,1`，失败路径 `xor eax,eax`。
只用 RAX/RBX/RCX/RDX（前三个是发射器保留暂存，RBX 被 push/pop 保存），
**不新增 IR、不新增运行库例程**，所以 A64 后端完全不用动；`--no-avx2` 时
一条字节都不发。

**小块闸（v5.64 修订）**：探测本身在每次进入向量段时执行。本机是虚拟化
环境，CPUID 被 hypervisor 拦截 —— 实测 `cpu_pclmul()`（一次 CPUID）10000 次
= **12.4 ms ≈ 1.24 µs/次**，内联探测 3×CPUID+XGETBV ≈ 4µs。于是"小块、
高频调用"的循环会被探测开销吞掉：`tests/auto_vec_vec.qma` 的 `bench_vec`
（n=1000 × 2000 次）从 451µs 恶化到 7.3ms（**16× 慢**）。修复：AVX2 分支前
先比较块数（AVXW 阈值 16384 块 = 131072 元素，AVXDP 阈值 32768 块），
小块直接走 SSE2（不探测）；大循环 4µs 只占 <1%。修复后同一夹具 TV 回到
448µs（与 SSE2 持平，相对标量段 3.8×）。

## 2. 运行期守卫（全部是既有 IR，新增只有 `OP_AVXDP` 本身）

### 2.1 AVXM 连续拷贝（宽度参数化后的同一段）

```
if k < 0                          goto skip
if k >= B（`<=` 看 k > B）        goto skip
cnt = B - k (+1 若 <=)
if cnt <= 0                       goto skip      // `<=` 的 +1 回绕
if cnt < 16/w                     goto skip      // 不足一个 16B 块
if cnt >= 2^50 || k >= 2^50       goto skip      // 大数闸
dbase = dst + k*w ; sbase = src + k*w
if dbase/sbase 越界 [0,2^50)       goto skip
bytes = cnt*w
dend = dbase+bytes ; send = sbase+bytes
if 区间相交                        goto skip      // 别名/自拷贝 → 标量
blocks = cnt >>> log2(16/w)
OP_AVXM dbase, sbase, blocks      // 拷 blocks*16 字节
k = k + blocks*(16/w)
skip: <原 lowering 作标量尾（含 0/1 或 0..15 个元素与越界 fail-fast）>
```

### 2.2 AVXM stride=2/4（独立守卫）

```
if k < 0                          goto skip
if k >= B                         goto skip
cnt = B - k
if cnt <= 0                       goto skip
it  = ceil(cnt / D)               // **迭代次数**，不是元素数！
if it < 4                         goto skip
if cnt >= 2^50 || k >= 2^50       goto skip
dbase = dst + k*8 ; sbase = src + k*8
if dbase/sbase 越界 [0,2^50)       goto skip
span = it * D * 8                 // 整段跨度的保守上界
dend = dbase+span ; send = sbase+span
if span >= 1MB                     goto skip     // 内存带宽主导 → 标量更快（§4.2）
if 跨度相交                        goto skip     // 别名/自拷贝 → 标量
blocks = it >>> 2
OP_AVXM dbase, sbase, blocks      // stride 编码：imm bit62 + D 编码
k = k + blocks*4*D                 // = blocks << (2+log2 D)
skip: <原 lowering 作标量尾>
```

**踩坑（值得记）**：首版把 `cnt = B-k` 当迭代数，向量段会多写 `D-1` 轮、
越过循环上界 —— 写坏循环边界外的内存（夹具 canary 抓到）。修复后的不等式：
`4*blocks <= it` ⇒ 向量段最后一个元素的下标 `k+(4*blocks-1)*D <= k+(it-1)*D < B`。

### 2.3 `vec[int]` 点积

```
if k < 0                                  goto skip
if k >= B                                 goto skip
c1 = B-k ; c2 = len(va)-k ; c3 = len(vb)-k
mn = min(c1,c2,c3)                        // ② 之后三个操作数非负、不溢出
if mn < 4                                 goto skip
blocks = mn >>> 2
if mn >= 2^50 || k >= 2^50                goto skip
aa = data(va)+k*8 ; ab = data(vb)+k*8
if aa/ab 越界 [0,2^50)                     goto skip
OP_AVXDP acc, aa, ab, (blocks<<12)|buf
k = k + blocks*4
skip: <原 lowering 作标量尾（越界时 `.get` fail-fast 与标量版逐字节同诊断/同 rc）>
```

## 3. 机器码发射

### 3.1 `OP_AVXW` 的 AVX2 路径（默认开）

```
块数 < 16384（131072 元素）→ SSE2 路径（小块闸，见下）
探测失败 → SSE2 路径（v5.59 原样，8 元素/轮）
探测成功 →
  vmovdqu [save], ymm4 ; vmovdqu [save+32], ymm5     // 32B 进段保存
  vpxor ymm4,ymm4,ymm4
  nq = blocks >> 1
  loop nq 次（16 元素/轮）：
    vmovdqu ymm5,[rcx+0/32/64/96] ; vpaddq ymm4,ymm4,ymm5   ×4
    add rcx,128 ; sub rax,1 ; jnz
  blocks 奇数 → 再补一个 8 元素块（2×vmovdqu/vpaddq，无分支）
  vextracti128 xmm5,ymm4,1 ; vpaddq xmm4,xmm4,xmm5
  vmovdqu [sum2],xmm4 ; add dst,[sum2] ; add dst,[sum2+8]
  vmovdqu ymm4,[save] ; vmovdqu ymm5,[save+32] ; vzeroupper
```

### 3.2 `OP_AVXDP` 双路径

* **SSE2（默认）**：`_avxd_pair` 同款 3×`pmuludq` 分解，4 对/轮（8 元素，
  每对 10 条指令）；余 1 块（4 元素）无分支；`psllq 32` + `paddq` 收尾。
* **AVX2（`--avx2-dp` 显式开）**：4 元素/对（2×256 位装载 + 2×`vpshufd`
  + 3×`vpmuludq` + 3×`vpaddq` = 10 条/4 元素），2 对/轮；收尾
  `vpsllq ymm5,32` → `vpaddq` → `vextracti128` → 128 位 `vpaddq` →
  写 16B 帧槽 → `add dst,[sum]; add dst,[sum+8]` → 恢复 → `vzeroupper`。
* **逐位等价**：`x*y` 的低 64 位 = `xl*yl + ((xl*yh + xh*yl) << 32)`
  （mod 2^64），`pmuludq`/`vpmuludq` 只做 32×32→64 无符号乘，乘积低 64 位
  与符号无关 —— 与标量 `imul` 逐位相同（同 `OP_AVXD` 的论证，AUTOVEC2 §4）。
  累加是 `paddq`（mod 2^64 结合交换），分块求和再横向相加与逐元素累加相同。
* **VEX 编码**（每条都对过 gcc 汇编）：`vmovdqu ymm` = `C5 FE 6F/7F`、
  `vpaddq ymm` = `C5 DD D4 /r`、`vpxor ymm4` = `C5 DD EF E4`、
  `vpshufd` = `C5 FD 70 /r ib`、`vpmuludq` = `C5 E5 F4 /r`、
  `vextracti128 xmm5,ymm4,1` = `C4 E3 7D 39 E5 01`（**ModRM 方向与常见
  SSE 相反**：reg=源 ymm、rm=目的 xmm —— 首版按 reg=dst 写成 EC，b61 校验和
  从 4999995000000 变成 4499999499990，§4.1 的 3 步定位）、
  `vzeroupper` = `C5 F8 77`。

## 4. 三类新形状的实测

（数字来自本机实跑；复现命令见 §11）

### 4.1 8 位元素连续拷贝

合成基准：8MB 缓冲 × 10 趟逐字节拷贝（`mem_alloc` + `mem_load8/store8`）。

| 版本 | min-of-11（ns） | 相对基线 |
|---|---:|---:|
| 基线（标量） | 53,885,602 | 1.00× |
| `--no-avxm`（标量，新编译器） | 54,823,223 | 1.02× |
| 新（AVXM 16B 块） | **14,367,404** | **0.267×（3.75× 提速）** |

### 4.2 stride=2/4 拷贝

| 场景 | 基线（标量，ns） | 新（向量，ns） | 比值 |
|---|---:|---:|---:|
| L1 驻留（800 迭代 ×3000 轮，跨度 12.8KB） | 754,224 | 631,364 | **0.837×（+19%）** |
| 大跨度（2M 迭代 ×10 趟，跨度 16MB） | 41.26 ms | 42.10 ms | 1.02×（跨度闸交回标量；差值为噪声/守卫开销） |

**为什么大跨度不向量化**：stride 拷贝的 load/store 条数与标量相同（每个
元素一次 8B 读 + 一次 8B 写），向量化只省循环开销；跨度大时内存带宽/存储
转发主导，实测向量版反而慢 2.8%。所以加 1MB 跨度闸（阈值取实测拐点，
与 AVXM 的 `rep movsb` 1024B 分界同一手法）。

另注意**别名守卫是保守的**：它按"两段整体跨度不相交"放行，所以两个相邻
分配（间距小于跨度）的缓冲不会被向量化（交回标量，结果正确只是没提速）。
真实程序里 src/dst 通常在同一大缓冲的不同区域或相距很远，守卫会放行。

### 4.3 `vec[int]` 点积

| 版本 | 65536 元素 ×400 轮 min-of-11（ns） | 相对基线 |
|---|---:|---:|
| 基线（标量） | 47,904,280 | 1.00× |
| 新编译器 `--no-avxv`（标量） | 47,562,370 | 0.99× |
| 新 SSE2（默认） | **22,781,667** | **0.476×（2.1× 提速）** |
| 新 AVX2（`--avx2-dp`） | 24,065,394 | 0.502×（**比 SSE2 慢 5.6%**；另一次交替 min-of-31 是 −7%） |

**AVX2 点积为什么默认关**：本机 Broadwell-DE 把 256 位整数运算拆成
2×128；而 int64 点积的瓶颈是 p0 上的 3×`pmuludq`（每 2 元素 3 条，端口已
打满），加宽不减少端口压力 —— 实测反而慢（另一次交替 min-of-31：SSE2
22.35ms vs AVX2 23.95ms，−7%）。按项目纪律"测不出好处就不留默认路径"：
默认发 SSE2（快的那条），AVX2 代码保留并由 `--avx2-dp` 显式启用（全宽
256 位机器/未来 A/B）。`OP_AVXW` 的 AVX2 是**默认开**的（§5.1 三项改善）。

## 5. 性能 A/B 与产物同一性

### 5.1 三项基准的两趟交替 A/B（min-of-5，加宽首版）

`tools/dev/ab_bench.py --compiler build/qlmc_base.exe --compiler
build/qlmc_new.exe --reps 5`（第 1 趟）与反向顺序（第 2 趟）。采集时编译器
是**加小块闸之前**的首版（md5 `02c7ae32`；闸只影响小块循环，这三项都是
大循环，结论不变）。第 1 趟（loadavg ≈ 3.4）三项 AVXW 命中基准：

| 基准 | 基线 (ms) | 新 (ms) | B/A | 判读 |
|---|---:|---:|---:|---|
| `b52_io_scan` | 0.62 | 0.50 | **0.817** | 真实改善（−18.3%） |
| `b48_sum_matrix` | 0.09 | 0.09 | 0.961 | 改善 −3.9%（低沉基准，需 min-of-15 复测） |
| `b61_cache_scan` | 3.69 | 3.64 | 0.988 | 改善 −1.2%（本趟噪声偏大；无负载交替 min-of-41 为 **−6.3%**，见下） |

同一首版在较空载时段的交替 min-of-41（两个 ELF 产物交替执行取各自最小值）：

| 基准 | 基线 min | 新 min | B/A |
|---|---:|---:|---:|
| `b61_cache_scan` | 3,577,484 ns | 3,351,656 ns | **0.937** |
| `b48_sum_matrix` | 90,590 ns | 84,433 ns | **0.932** |
| `b52_io_scan` | 547,095 ns | 447,080 ns | **0.817** |

两套口径同向：**b52 −18.3% / b48 −6.8% / b61 −6.3%**。**最终交付版**
（md5 `0625542f`，含小块闸）的 min-of-31 复测见 §5.2。

### 5.2 76 项全表回归

两趟 `ab_bench`（第 1 趟 A=基线/B=新；第 2 趟 A=新/B=基线；各 `--reps 5`、
交替 min-of-5、校验和全一致；测量时 loadavg ≈ 3.4–4.8，与 lead 的发布门禁
并存）：

| 口径 | 第 1 趟（new/base） | 第 2 趟（base/new，取倒数） |
|---|---:|---:|
| 几何平均 | **1.0017** | **0.9864** |
| 单项 >5% 慢 | 6 项 | 5 项 |
| 单项 >5% 快 | 2 项 | 4 项 |

**关键判读：两趟的 >5% 名单几乎不重叠，而且所有"慢 >5%"项在 §5.4 的产物
同一性表里都是"与基线逐字节相同"的项** —— 同一份机器码不可能因为编译器
版本变慢，差异只能是共享机的负载噪声。真正**产物不同**的只有 4 项 AVXW
命中基准；对这 4 项用**最终交付版**（含小块闸）再做同进程交替 min-of-31：

| 基准 | 基线 min (ns) | 新 min (ns) | B/A | 判读 |
|---|---:|---:|---:|---|
| `b52_io_scan` | 473,217 | 414,427 | **0.876** | −12.4% |
| `b48_sum_matrix` | 91,862 | 84,086 | **0.915** | −8.5% |
| `b61_cache_scan` | 3,742,495 | 3,437,113 | **0.918** | −8.2% |
| `b4_array` | 17,335,392 | 17,067,550 | 0.984 | 持平/略快（其 AVXW 段是小循环 → 小块闸走 SSE2，`--no-avx2` 同源产物 1.002） |

首版（§5.1）与最终版同向；最终版三项都 **≥5% 改善**。

**结论**：76 项全表**没有可判定的真实变慢** —— 判据强于"没测出来"：
72/76 的产物与基线逐字节相同（不可能有代码级差异），剩下 4 项只有 AVXW
段不同，且 4 项里 3 项显著改善、1 项持平。

### 5.3 运行期 AVX2 回退证据

* 用新编译器编 AVXW 命中的三项基准为 ELF，同一份产物在
  `qemu-x86_64 -cpu core2duo`（无 AVX/AVX2 → 探测失败走 SSE2）、
  `qemu-x86_64 -cpu Haswell`（有 AVX2 → 走 256 位路径）与原生 x86-64 上
  分别运行，**校验和逐字节相同**：

  | 基准 | 原生 | qemu core2duo（SSE2 回退） | qemu Haswell（AVX2） |
  |---|---|---|---|
  | `b52_io_scan` | 1499999500000 | 1499999500000 | 1499999500000 |
  | `b61_cache_scan` | 4999995000000 | 4999995000000 | 4999995000000 |
  | `b48_sum_matrix` | 31249875000 | 31249875000 | 31249875000 |

* 内联探测的反汇编（`b61` 产物）：

```asm
 53                   push   %rbx
 31 c0                xor    %eax,%eax
 0f a2                cpuid                       ; 最大叶
 48 83 f8 07          cmp    $0x7,%rax
 0f 82 47 00 00 00    jb     .no
 b8 01 00 00 00       mov    $0x1,%eax
 31 c9                xor    %ecx,%ecx
 0f a2                cpuid
 f7 c1 00 00 00 18    test   $0x18000000,%ecx     ; OSXSAVE(27)+AVX(28)
 0f 84 32 00 00 00    je     .no
 31 c9                xor    %ecx,%ecx
 0f 01 d0             xgetbv                      ; XCR0
 83 e0 06             and    $0x6,%eax
 48 83 f8 06          cmp    $0x6,%rax
 0f 85 20 00 00 00    jne    .no
 b8 07 00 00 00       mov    $0x7,%eax
 31 c9                xor    %ecx,%ecx
 0f a2                cpuid
 f7 c3 20 00 00 00    test   $0x20,%ebx           ; AVX2(5)
 0f 84 0b 00 00 00    je     .no
 5b                   pop    %rbx
 b8 01 00 00 00       mov    $0x1,%eax
 e9 03 00 00 00       jmp    .ok
.no: 31 c0           xor    %eax,%eax
     5b              pop    %rbx
.ok: 85 c0           test   %eax,%eax
     0f 84 ..       je     <SSE2 路径>
```

### 5.4 开关与产物同一性

同一份 76 项基准，用基线编译器编一次，再用新编译器跑 5 个开关组合，逐项比
产物 sha256（`--target elf`；编译器=新分支 q1，md5 `02c7ae32`）：

| 组合 | 同基线 | 不同 | 不同的项 |
|---|---:|---:|---|
| 默认（全开） | 72 | 4 | `b4_array`、`b48_sum_matrix`、`b52_io_scan`、`b61_cache_scan`（**全部是 AVXW 命中项**） |
| `--no-avx2` | **76** | **0** | —（AVX2 分支一条不发 ⇒ 与 v5.63 基线逐字节相同） |
| `--no-avxm` | 71 | 5 | 上面 4 项 + `b23_lcs`（AVXM 命中；其余项不受影响） |
| `--no-avxv` | 72 | 4 | 仍是 4 个 AVXW 命中项（关掉后回标量，与基线不同） |
| 三个全关 | 71 | 5 | 4 个 AVXW 命中项 + `b23_lcs` |

结论：
1. **`--no-avx2` 下 76/76 逐字节同基线** —— 256 位分支零发射、SSE2 路径
   一字未动（"默认产物不变"的硬判据）；
2. 默认只改 **AVXW 命中**的 4 项，其余 72 项逐字节不变；
3. `--no-avxm` 只额外改 **AVXM 命中**的 `b23_lcs`；
4. 新形状（8 位/stride/点积）在 76 项里**一个都没命中**（没有基准用它们），
   所以它们对既有基准的产物零影响。

测试语料扫描（`tests/*.qma`，321 份两侧都可编的源，ELF，编译器 = 最终交付版
`0625542f`）：

| 组合 | 同基线 | 不同 | 不同的源 |
|---|---:|---:|---|
| 默认 | 316 | 5 | 本轮新增的 3 个夹具（`auto_vec_ext*`）+ `auto_vec_vec.qma`、`t143_parshard.qma`（既有 **AVXW 命中项**，§3.1 的 AVX2 段） |
| 三个全关 | 313 | 8 | `auto_vec_copy/dot/mul/perf/sum/vec/xmm`、`t143_parshard` —— 全是**既有向量化命中项**（关掉开关后回标量，故与基线不同）；其余 313 份逐字节相同 |

值得一提：既有负向夹具 `tests/auto_vec_copy_nomatch.qma` 里的 `neg_step2`
（`k = k + 2`）与 `neg_store8`（两语句 8 位拷贝）在 v5.64 起**变成了正向形状**
—— 扫描先抓到它们（默认产物与基线不同），已把这两个负向条目改成"步长 3"与
"8 位拷贝 + 多一条 let"（`tests/auto_vec_copy_test.py` 的 `NM_FNS` 同步），
改后该夹具**逐字节同基线**。

## 6. 显式拒绝项

### 6.1 f64 归约 / 点积 —— 拒绝理由

f64 加法**不满足结合律**：`(a+b)+c` 与 `a+(b+c)` 在末位可能不同
（IEEE-754 二进制浮点，典型反例 `1e16 + (-1e16) + 1`）。向量归约必须
"先分块求和再横向相加"，即改变结合顺序 —— 结果与原标量循环**不保证逐位
相同**。本项目所有向量化条目（AVXV/AVXD/AVXW/AVXM/AVXF/AVXDP）的判据都是
"mod 2^64 / 逐位相同，不依赖取值范围假设"；f64 没有这个性质，`qma` 也没有
fast-math 语义（语言层没有"允许重排浮点"的开关）。因此：

* **不做 f64 归约/点积的自动向量化**；
* 也不做"先证明数组元素都是小整数/精确值"这类运行期不可判定的证明；
* 用户要 SIMD 级性能请用显式 `@simd`/手写内建（那有明确的语义契约）。

这一条是**显式拒绝**，不是"没来得及做"。

### 6.2 A64 侧 `vec[int]` 点积与 f64 —— 剩余项

新形状（AVXM 宽度/步长、AVXDP、AVX2）本轮**只接 x86-64**：`_avxm_pre`
与 `_avxdp_pre` 在 `_cur_arch() != ARCH_X64` 时直接返回 0。因此 A64 产物在
这些形状上与基线**逐字节相同**（§5.4 实测），qemu-aarch64 与 x86-64 的
stdout/rc 一致（§7）。A64 侧要点积需要 NEON 的 64×64→64 分解（NEON 没有
`umull` 的 64 位变体，要 4×`umull`/`umlal` 拼）与新的 A64 发射器，
属于剩余项。

## 7. 三端

`tests/auto_vec_ext_test.py` 的实测（全部逐字节比较）：

| 端 | 判据 | 结果 |
|---|---|---|
| x86-64 ELF（原生） | 正向/负向/A64 夹具 rc=0 + 收尾标记 | ✅ 三个夹具全过 |
| PE（`--target win` + wine-10.0） | 正向夹具 stdout 与 ELF **逐字节相同** | ✅ |
| AArch64（`--target arm64` + qemu-aarch64 10.2.1） | `auto_vec_ext_a64.qma` 的 stdout 与 rc 与 x86-64 ELF 逐字节相同 | ✅ |
| A64 产物同一性 | 两个 x86-only 夹具（用 `xmm_load/xmm_store`，A64 后端拒绝）之外，`auto_vec_ext_a64` 的 arm64 产物与基线**逐字节相同** | ✅ |

> 说明：`tests/auto_vec_ext.qma` / `_neg.qma` 用了 `xmm_load/xmm_store` 验 XMM
> 保存恢复，这两个内建是 x86-only（A64 后端显式拒绝），所以它们没有 arm64
> 产物 —— 驱动把它们标 SKIP 而不是 FAIL，A64 一致性由专门的
> `tests/auto_vec_ext_a64.qma`（无 xmm 内建）承担。

## 8. 自举不动点与门禁

### 8.1 自举不动点

```
wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o q1.exe   # 7.5s
wine q1.exe              build bootstrap/qlmc/qlmc.qma --target win -o q2.exe
wine q2.exe              build bootstrap/qlmc/qlmc.qma --target win -o q3.exe
md5(q1) == md5(q2) == md5(q3) == 0625542f844d1357916f7bbc3dee2a96
```

**PASS**（三段逐字节相同；`q1` 即 `build/qlmc_new.exe`）。

### 8.2 门禁

| 门禁 | 结果 |
|---|---|
| `gate_all.py`（24 项，含 qlmc_test 全量差分/elf_diff/autovec/bad/irdump/ucore） | 见 §8.3 |
| `check_docs.py` | ✅ PASS（无过期断言、索引完整、数字单一来源） |
| `check_cases.py --strict --max-gap 108` | ✅ PASS（107 个已知缺口 ≤ 基线 108；新增 3 个夹具零缺口） |
| `check_op_names.py` | ✅ PASS（opcode 名字表 99 项，`OP_AVXDP=98` 逐项对上） |
| `check_static_words.py` | ✅ PASS（qlmc 19 个 `SW_*` 槽号无别名/越界） |
| `check_frame_slots.py` | ✅ PASS（`main` 346 槽 / 2800B 帧，剩 70 格） |
| `check_names.py` / `check_origin.py` / `check_builtin_arity.py` | ✅ PASS |
| `backlog_gen.py --check` / `backlog_status.py` | ✅ PASS（已重生成 `docs/BACKLOG.md`） |
| `gen_stdlib_doc.py --check --require-doc` / `check_std_import.py` | ✅ PASS |
| `tests/auto_vec_ext_test.py` | ✅ 26 PASS / 0 FAIL / 2 SKIP（x86 专用夹具的 arm64 两格按设计 SKIP） |
| `tests/auto_vec_test.py` | ✅ 82 PASS / 0 FAIL / 5 SKIP |
| `tests/auto_vec_copy_test.py` | ✅ 29 PASS / 0 FAIL（不带 `--baseline`；跨版本字节 A/B 会假红，与 gate_all 口径一致） |
| `opt_diff_fuzz --n 300` | ✅ semantic=0 / timeout=0 |
| 产物同一性（76 项 × 5 开关组合） | ✅ 见 §5.4 |
| 测试语料同一性 | ✅ 见 §5.4 |

### 8.3 gate_all 证书（分支侧证据）

命令（隔离 `WINEPREFIX=/tmp/wine_t9`，避免与 lead 的发布门禁抢 `~/.wine`）：

```
python3 tools/dev/gate_all.py --compiler build/qlmc_new.exe --workdir /tmp/gate_task9
```

**分支侧完整跑一次：24 项里 23 PASS / 1 FAIL**，唯一红的 `ledger` 是"报告
§8 结构在重生成 `docs/BACKLOG.md` 之后又改了"造成的**台账漂移**（不是代码
问题）。重生成 BACKLOG 后单项复跑：

```
python3 tools/dev/gate_all.py --compiler build/qlmc_new.exe --workdir /tmp/gate_ledger --only ledger
→ PASS rc=0
```

| 层 | 项 | 结果 |
|---|---|---|
| main | docs / cases / static_words / bad / qlmc_test / bootstrap / elf_diff / gfx_test | 8/8 PASS（`qlmc_test` 全量差分**零失败**，含本轮 3 个新夹具；`bootstrap` q1==q2 PASS；`elf_diff`、`gfx_test` PASS） |
| aux | names / origin / ledger_status / stdlib_doc / builtin_arity / op_names / status_doc / std_import / std_elf_lib | 9/9 PASS |
| aux | ledger | 完整跑时 FAIL（BACKLOG 漂移）→ `--write` 重生成 + `--only ledger` **PASS** |
| feat | irdump / bench_gate / qlmc_tail / autovec_dot / autovec / ucore | 6/6 PASS |

### 8.4 最终 24/24 由 lead 在合并树跑

按 lead 的发布流程，**最终 `gate_all` 24/24 在合并树统一执行**（本分支的
第二次干净全跑在 `[5/24] qlmc_test` 阶段被 lead 叫停：当时三个 agent 的
`qlmc_test` 同时跑、共享 CPU 已把门禁拖到 15+ 分钟无进展）。分支侧能提供
的等价证据已列在 §8.1–§8.3：自举不动点、24 项里的 23 项 PASS、ledger 单项
复跑 PASS、以及本报告 §5–§7、§9 的专项判据。合并后 lead 跑 24/24 即可。

## 9. 优化器差分模糊（opt_diff_fuzz）

新增两个形状与两列覆盖率（`tools/dev/opt_diff_fuzz.py`）：

* `avxm32`：8 位元素连续拷贝 + stride=2/4 拷贝 + 别名（`dst=src+1` 传播语义
  必须回退）+ 余数尾巴；上界由形参派生（运行期值，避免被归一成计数 `for`）；
* `avxdp`：`vec[int]` 两路运行期上界点积 + "多一条 let"的标量参照 + 自点积
  （同一句柄 → 形状拒绝）；
* 覆盖率表新增 `AVXM32` / `AVXDP` 两列：`AVXM32` = 源里出现 8 位访存或
  stride 自增且 IR 命中 `AVXM`；`AVXDP` = IR 命中 `AVXDP`。

实测（`--coverage 6 --seed 40 --only avxm32,avxdp`）：

```
shape        N  hoist   AVXV   AVXW   AVXM   AVXF  AVXM32  AVXDP  CMOVC  CALL=0  avg_ir
avxm32       6     --     0%     0%   100%     0%   100%     0%     0%     0%     112
avxdp        6     --     0%     0%     0%     0%     0%   100%     0%     0%     328
```

命中率都是 **100%**（fuzz 覆盖不是假的）。全形状 300 例（`--n 300 --seed 0
--jobs 4`）：`pass=300，semantic=0，timeout=0，both_reject=0`；生成器确定性
`--selfcheck` PASS（30 seeds 逐字节相同）。

## 10. 未覆盖 / 剩余项

* **16/32 位元素连续拷贝**：语言层没有 `mem_store16/32`（§1.1），发射器已
  按 `blocks*16` 字节参数化，内建落地即可接。
* **`k*2` 索引缩放形式**（`mem_store64(dst, k*2, mem_load64(src, k*2))`）：
  与 `k=k+2` 的内存访问模式等价，但 matcher 只认"下标是裸 `k`"；本轮没扩
  （拒绝方向是标量，语义不变）。AUTOVEC5-REPORT §9 的清单里它仍算未覆盖。
* **反向/递减循环的拷贝**：仍未向量化。
* **A64 侧新形状**（§6.2）。
* **AVXDP 的 `vec[u32]` / 32 位元素点积**：元素仍 8 字节槽，且
  `pmulld` 需要槽压缩（07-gaps §5 的同一前置）。
* **stride 的跨度闸 1MB**：由本机 Broadwell-DE 实测拐点标定，换机器建议
  重标（与 AVXM `rep movsb` 1024B 分界同一性质）。

## 11. 复跑命令

```bash
# 0) 冻结基线 + 新编译器（本报告的两份指纹）
md5sum build/qlmc_base.exe   # c0a5e94a2eaf8002ba9011ce7a8a2fa8
wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe
wine /tmp/q1.exe        build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
wine /tmp/q2.exe        build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q3.exe
cmp /tmp/q1.exe /tmp/q2.exe && cmp /tmp/q2.exe /tmp/q3.exe   # 自举不动点

# 1) 夹具判据（IR / 机器码 / 产物 A/B / 越界 fail-fast / 三端）
python3 tests/auto_vec_ext_test.py --qlmc /tmp/q1.exe --baseline build/qlmc_base.exe

# 2) 三项 AVXW 基准：两趟交替 A/B（min-of-5）
python3 tools/dev/ab_bench.py --compiler build/qlmc_base.exe --compiler /tmp/q1.exe --reps 5 \
    --only b48_sum_matrix b52_io_scan b61_cache_scan

# 3) 76 项全表两趟交替 A/B
python3 tools/dev/ab_bench.py --compiler build/qlmc_base.exe --compiler /tmp/q1.exe --reps 5
python3 tools/dev/ab_bench.py --compiler /tmp/q1.exe --compiler build/qlmc_base.exe --reps 5

# 4) 产物同一性（--no-avx2 应 76/76 同基线；--no-avxm 只动 AVXM 命中的项）
#    逐项：wine /tmp/q1.exe build bench/speed/quelmara/<b>.qma --target {elf,win,arm64} \
#            --no-avx2 -o /tmp/a ; wine build/qlmc_base.exe ... -o /tmp/b ; cmp /tmp/a /tmp/b

# 5) AVX2 运行期回退（无 AVX2 的 CPU 模型）
wine /tmp/q1.exe build bench/speed/quelmara/b61_cache_scan.qma --target elf -o /tmp/b61.elf
chmod +x /tmp/b61.elf
/tmp/b61.elf | head -1                      # 原生（有 AVX2）
qemu-x86_64 -cpu core2duo /tmp/b61.elf | head -1   # 无 AVX2 → SSE2 回退，校验和必须相同

# 6) 三端夹具
wine /tmp/q1.exe build tests/auto_vec_ext_a64.qma --target arm64 -o /tmp/a64.elf
chmod +x /tmp/a64.elf && qemu-aarch64 /tmp/a64.elf   # 与 x86-64 ELF 同 stdout/rc

# 7) 优化器差分模糊
python3 tools/dev/opt_diff_fuzz.py --n 300 --seed 0 --jobs 4 --qlmc /tmp/q1.exe
python3 tools/dev/opt_diff_fuzz.py --coverage 6 --seed 40 --only avxm32,avxdp --qlmc /tmp/q1.exe

# 8) 门禁
python3 tools/dev/gate_all.py --compiler /tmp/q1.exe
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_op_names.py
python3 tools/dev/check_frame_slots.py
```

## 12. 变更与提交（分支 `avxm-vec-int`，基于 `adeb0403`）

| commit | 内容 |
|---|---|
| `458250c1` | docs(reports): task-9 方案先行 —— 判据矩阵/设计定案/验证顺序 |
| `ec139d6a` | feat(qlmc): `--no-avxm`/`--no-avxv`/`--no-avx2` 三条 A/B 开关（bit 26/27/28） |
| `bdb1d694` | perf(qlmc): `OP_AVXW` 的 AVX2 加宽（CPUID+XGETBV 运行期探测 → SSE2 回退） |
| `605c9df4` | perf(qlmc): `OP_AVXDP`（vec[int] 点积）+ `--avx2-dp` 开关 |
| `a8e69d06` | perf(qlmc): AVXM 宽度/步长扩展（8 位元素 + stride=2/4）+ 迭代数 bug 修复 |
| `6b6da2cb` | test(qlmc): 夹具/判据/opt_diff_fuzz 两形状与两列、CASES 登记 |
| `16c46d46` | docs(reports): AUTOVEC7 主体（形状/守卫/机器码/三类实测/f64 拒绝）+ 重生成 BACKLOG |
| `c07f95c2` | perf(qlmc): AVX2 分支小块闸（CPUID 被劫持 → 小块走 SSE2）+ 负向夹具适配 v5.64 新正向形状 |
| 本报告的收尾提交 | docs(reports): 全表/产物同一性/三端/门禁证书（分支侧 23/24 + ledger 单项复跑） |
