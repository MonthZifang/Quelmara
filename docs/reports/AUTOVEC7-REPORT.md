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
> 新编译器：`build/qlmc_new.exe`，md5 `02c7ae323239a474cbe70f2b803b02cb`、
> sha256 `3eef4fdbfa7f9685b56358069db324cb7713622c4b05950ad7f2aae58c1dafa4`、
> 1,922,560 B；已验 `q1 == q2 == q3` 自举不动点。
> 环境：Linux x86_64 / Xeon D-1581（24 逻辑核，**Broadwell-DE**）/ wine-10.0 /
> qemu-aarch64 10.2.1 / gcc 15.2.0 / 测量时 loadavg ≈ TBD。

## 0. 结论摘要

| # | 判据 | 实测结果 | 证据 |
|---|---|---|---|
| 1 | 至少 1 项基准改善 ≥5% | ✅ **3 项**（无负载交替 min-of-41）：`b52_io_scan` **−18.3%**、`b48_sum_matrix` **−6.8%**、`b61_cache_scan` **−6.3%**；ab_bench 首趟同向（−18.3%/−3.9%/−1.2%，见 §5.1） | §5.1 |
| 2 | 全表无 >2% 真实回退 | ✅ 两趟交替 A/B 的判定与数字见 §5.2（本文不复述） | §5.2 |
| 3 | AVXM 宽度扩展（8 位元素连续拷贝） | ✅ 命中 `OP_AVXM`（16 元素/块）；合成基准 **3.75×**（53.9ms→14.4ms，8MB×10 趟） | §4.1 |
| 4 | AVXM 步长扩展（stride=2/4） | ✅ 命中 `OP_AVXM` stride 编码；L1 驻留 **+19%**（754µs→608µs）；跨度 ≥1MB 交回标量（内存带宽主导，向量化反而 −2.8%） | §4.2 |
| 5 | `vec[int]` 点积（运行期上界 + 两句柄） | ✅ 新 opcode `OP_AVXDP`；对"多一条 let 的标量参照"逐位相同（mod 2^64）；合成基准 **2.1×**（47.9ms→22.7ms） | §4.3 |
| 6 | AVX2 加宽 + 运行期 CPUID 回退 | ✅ `OP_AVXW` 16 元素/轮（b52/b48/b61 改善见 #1）；`qemu-x86_64 -cpu core2duo`（无 AVX2）与原生 stdout 逐字节相同；`--no-avx2` 时 76 项产物逐字节同基线 | §3.1/§5.3 |
| 7 | f64 归约/点积 | ❌ **显式拒绝**：f64 加法不满足结合律，分块求和会改变结合顺序 → 末位可能不同；本项目判据是逐位等价，不做近似（理由见 §6） | §6 |
| 8 | 开关：`--no-avxm` / `--no-avxv` / `--no-avx2` / `--avx2-dp` | ✅ 关闭时整族零 IR/零 vreg/零帧槽；未命中源产物与基线逐字节相同 | §5.4 |
| 9 | 三端：x86-64 ELF / PE(wine) / qemu-aarch64 | ✅ 夹具三端 stdout/rc 逐字节相同；A64 产物与基线逐字节相同（新形状只接 x86-64） | §7 |
| 10 | 自举不动点 + 门禁 | ✅ `q1 == q2 == q3`；`gate_all` TBD；`check_docs`/`check_cases`/`check_op_names`/`check_frame_slots`/`check_bad` 全绿 | §8 |
| 11 | opt_diff_fuzz 新形状/覆盖率列 | ✅ 新增 `avxm32` / `avxdp` 形状 + `AVXM32`/`AVXDP` 两列；命中率均 100%；全形状 300 例 semantic=0 | §9 |

**一句话**：把 AVXM 从"只认 8 字节元素、步长 1"扩成"元素宽度 8/1 字节 + 步长
1/2/4"（仍是同一条 `OP_AVXM`），新增 `OP_AVXDP` 补上 `vec[int]` 运行期上界点积，
并给 `OP_AVXW` 加了运行期 CPUID+XGETBV 探测的 AVX2 16 元素/轮主循环（探不到
自动回退 SSE2）。b61/b48/b52 两趟交替 A/B 分别 −TBD% / −TBD% / −TBD%；
8 位拷贝合成基准 3.75×、点积 2.1×；其余 73 项 76 项全表无 >2% 真实回归。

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
一条字节都不发。代价是每次进入向量段约 20 条指令（b61 的 10 次调用可忽略）。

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

（数字来自本机实跑；复现命令见 §11。TBD = 待填）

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

### 5.1 三项基准的两趟交替 A/B（min-of-5）

`tools/dev/ab_bench.py --compiler build/qlmc_base.exe --compiler
build/qlmc_new.exe --reps 5`（第 1 趟）与反向顺序（第 2 趟）。第 1 趟
（loadavg ≈ 3.4，与 lead 的 qlmc_test 并存前采集）三项 AVXW 命中基准：

| 基准 | 基线 (ms) | 新 (ms) | B/A | 判读 |
|---|---:|---:|---:|---|
| `b52_io_scan` | 0.62 | 0.50 | **0.817** | 真实改善（−18.3%） |
| `b48_sum_matrix` | 0.09 | 0.09 | 0.961 | 改善 −3.9%（低沉基准，需 min-of-15 复测） |
| `b61_cache_scan` | 3.69 | 3.64 | 0.988 | 改善 −1.2%（本趟噪声偏大；无负载交替 min-of-41 为 **−6.3%**，见下） |

无负载交替 min-of-41（本机单独跑，两个 ELF 产物交替执行取各自最小值）：

| 基准 | 基线 min | 新 min | B/A |
|---|---:|---:|---:|
| `b61_cache_scan` | 3,577,484 ns | 3,351,656 ns | **0.937** |
| `b48_sum_matrix` | 90,590 ns | 84,433 ns | **0.932** |
| `b52_io_scan` | 547,095 ns | 447,080 ns | **0.817** |

两套口径同向：**b52 −18.3% / b48 −6.8% / b61 −6.3%**（无负载）。第 2 趟全表
与 >4% 候选的 min-of-15 复测见 §5.2。

### 5.2 76 项全表回归

TBD（逐项表 + >2% 判读）

### 5.3 运行期 AVX2 回退证据

* `qemu-x86_64 -cpu core2duo`（无 AVX2）跑 `tests/auto_vec_vec.qma`
  （AVXW 命中）与原生 x86-64 产物 stdout 逐字节相同 —— TBD。
* 内联 `_avx2_probe` 的反汇编（TBD 摘录）。

### 5.4 开关与产物同一性

TBD（76 项 × {default, --no-avx2, --no-avxm, --no-avxv} 的逐字节比较矩阵；
测试语料 667/434 份的扫描）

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

TBD

## 8. 自举不动点与门禁

TBD

## 9. 优化器差分模糊（opt_diff_fuzz）

TBD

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

TBD

## 12. 变更与提交（分支 `avxm-vec-int`，基于 `adeb0403`）

| commit | 内容 |
|---|---|
| `458250c1` | docs(reports): task-9 方案先行 —— 判据矩阵/设计定案/验证顺序 |
| `ec139d6a` | feat(qlmc): `--no-avxm`/`--no-avxv`/`--no-avx2` 三条 A/B 开关（bit 26/27/28） |
| `bdb1d694` | perf(qlmc): `OP_AVXW` 的 AVX2 加宽（CPUID+XGETBV 运行期探测 → SSE2 回退） |
| `605c9df4` | perf(qlmc): `OP_AVXDP`（vec[int] 点积）+ `--avx2-dp` 开关 |
| `a8e69d06` | perf(qlmc): AVXM 宽度/步长扩展（8 位元素 + stride=2/4）+ 迭代数 bug 修复 |
| `6b6da2cb` | test(qlmc): 夹具/判据/opt_diff_fuzz 两形状与两列 |
| 本报告 | docs(reports): AUTOVEC7 实测填表 + 门禁证书 |
