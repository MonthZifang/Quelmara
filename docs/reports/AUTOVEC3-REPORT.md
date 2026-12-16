# docs/reports/AUTOVEC3-REPORT.md —— 自动向量化 v3（`vec[int]` 运行期上界归约）

> task-46；分支 `vec3`（基于 master `f00a341`）；日期 2026-12-15（UTC）。
> 本文所有数字都是本工作树实测，不是估算。复跑命令见 §8。
>
> 编译器：`build/qlmc.exe`（**stage-0 从当前源码重建，md5 `89df4c86…`**；
> 重建结果与树上二进制逐字节一致，来源可复现）。
> A/B 基线：`build/qlmc_base.exe`（源码 = `f00a341` 的
> `bootstrap/qlmc/qlmc.qma`，md5 已核对 `28126d50…`；二进制 md5 `7a36b15c…`）。

## 0. 结论（先看这一段）

- **形状**：lowering 期识别
  `while k < B { acc = acc + v.get(k)  k = k + 1 }`（B 是变量/形参，v 是
  `vec[int]`），生成新 opcode `OP_AVXW = 95`。**运行期守卫**先算
  `mn = min(B-k, len(v)-k)`（`k<0` / `k>=B` / `mn<8` 三条守卫任一不满足就整段放弃），
  `blocks = mn >>> 3`，然后 8 元素/轮 `movdqu×4 + paddq×4`；之后**原 `S_WHILE`
  lowering 一行未改**，标量尾继续跑到 `B` 或 `.get(k)` 越界 fail-fast。
- **语义逐位等价，失败方向安全**：向量段只碰已证 `下标 < len(v)` 的元素；
  `paddq` 与标量 `add` 同为 mod 2^64 加法；`k` 终值与标量版一致；
  `B > len(v)` 的 fail-fast 文案/rc 与改动前**逐字节相同**（三种参数形态实测）。
  不匹配时**零 IR / 零 vreg / 零帧槽**（结构上成立，不是事后回滚）。
- **性能（bench 默认关越界，同机 min-of-5，两趟交替 A/B）**：
  `b61_cache_scan` **1.85× / 1.82×**、`b48_sum_matrix` **1.68× / 1.96×**、
  `b52_io_scan` **1.55× / 1.47×** —— 三档全部 ≥20% 相对提速（耗时分别降
  45–46% / 40–49% / 32–35%）。保留越界检查时更快：**2.52–2.58× / 6.64–7.10× /
  5.84–6.18×**。
- **对 C（gcc -O2、同关越界口径）**：`b61` **1.06–1.07×**、`b48` **0.94–1.04×**、
  `b52` **0.93–1.19×**（改动前是 1.95–1.97× / 1.74–1.84× / 1.44–1.75×）——
  三个 SIMD 缺口从 1.4–2.0× 收到 **≈C 水平**（b52 的 1.19 是负载噪声下的上界，
  见 §5.8）。
- **产物 A/B**：475 个带 `fn main` 的夹具（tests 267 + selfhost 113 + bench 76 +
  examples 19）中，两侧都能编的 **389** 个：**383 逐字节相同 / 6 差异（全部命中
  `AVXW`，且 stdout+rc 相同）/ 0 单侧失败**；86 个两侧都编不过（平台/未支持
  形状，两侧同因，与本次改动无关）。arm64：两侧都能编的 **234** 个产物
  **全部逐字节相同**（入口 `_cur_arch() != ARCH_X64` 短路）、0 差异、0 单侧失败。
- **冷编/自举**：`sub_c → q1 → q2 → q3`，**q2 == q3**（stage2==stage3，
  md5 `bcf3a4ae…`）；PE 自举链 **pe1 == pe2 == pe3**（md5 `af6b8639…`）。
- **门禁**：`auto_vec_test` **100 通过 / 0 失败 / 0 跳过**；`qlmc_test` 全量
  **714 通过 / 0 失败**；`check_docs` / `check_cases --strict --max-gap 108` /
  `check_bad` / `check_op_names` / `check_frame_slots` 全 PASS。
- **未做**（诚实边界，详见 §7）：`vec[int]` 点积、f64 归约/点积、A64/NEON、
  AVX2 加宽；尾段不足 8 个元素一律走原标量（没有 v1 的 4 元素单块）；只认
  两条语句、步长 1、单一句柄的窄形状。

## 1. 接手状态与改动

接手时工作树有 4 个未提交文件（`bootstrap/qlmc/qlmc.qma` +338、`tests/auto_vec_test.py`
+221、`tests/qlmc_test.py` +6、新增 `tests/auto_vec_vec.qma` 837 行）。审阅结论：
**可用**，不 revert —— 形状匹配、运行期守卫、`OP_AVXW` 发射器、优化/分配记账
（`_opt_mark` / `_alloc_vars` ×16 深度权重与 dst 读 / `_rebuild_temp_ends` dst 读）、
opcode 名字表、`_emit_ir` 分派都齐，且失败方向是"匹配函数只读 AST / 类型表，
不命中零痕迹"。该状态已先被提交为 WIP `43afe08`（提交信息"待复验"）；本报告是
复验 + 补完后的结果。编译器与夹具代码在复验中**未改动**，复验后的增量只有：

| 文件 | 改动 |
|---|---|
| `tests/auto_vec_test.py` | 修正两条 **v2 时代的 baseline 判据**：v3 的 baseline（`f00a341`）已经含 v2 点积（`AVXD`），所以"点积夹具必须与 baseline 不同"和"点积对标 baseline ≥1.5×"不再成立；改成按 baseline 能力分口气（含 `AVXD` → 要求产物逐字节相同 / 性能无退化；不含 → 保持原判据）。v2 仍然生效由 IR（`AVXD`）、机器码（`pmuludq`/`pshufd`）、同源性能段（点积向量段/标量段 2.84×）三处保证。理由与自证见 §6 |
| `docs/06-status.md` | 新增 "v5.59 自动向量化 v3 状态更新" 一节（实测数字唯一来源） |
| `docs/07-gaps.md` | 更新 `SSE2 自动向量化` 与 `自动向量化广度` 两行（vec[int] 运行期上界归约从"未做"改为已落地；剩余缺口改写） |
| `docs/reports/AUTOVEC3-REPORT.md` | 本文 |

## 2. 识别的形状（精确口径）

`_avxw_match`（`bootstrap/qlmc/qlmc.qma:15841`）**只读** AST / 类型表，全部满足才返回 1：

1. `S_WHILE` 的条件是 `E_BIN(P_LT, E_VAR(k), E_VAR(B))`，`k != B`（两个都是名字 id）；
2. 循环体**恰好两条** `S_ASSIGN`，顺序固定：
   - 第 1 条 `acc = acc + v.get(k)`：RHS 是 `E_BIN(P_PLUS, E_VAR(acc), E_METHOD("get", v, k))`，
     `get` **恰好一个实参**（`getn.n < 0`）；
   - 第 2 条 `k = k + 1`：RHS 是 `E_BIN(P_PLUS, E_VAR(k), E_NUM(1))`；
3. `acc` / `k` 是**已存在的可写 int 变量**（`vpin==1`、`vty==TY_INT`、`vmut==0`，
   后者在 qlmc 里表示"可变"）；`acc != k`、`acc != B`、`k != B`；
4. `B` 是 int 变量（不要求可写 —— 体内不会写它）；`v` 是 `vec[T]` 且元素类型是
   `int`（`vty >= TY_VEC && vty < TY_ARRAY` 且 `_vtypes_elem == TY_INT`），
   且 `v` 是可用的变量绑定（`vpin==1`）；
5. 只在 `_cur_arch() == ARCH_X64` 且目标 PE/ELF（`fc.target==0||1`）时命中；
   帧余量不足（`C_ST + 12 > slot_limit`）也不做。

不匹配的形状（`tests/auto_vec_vec.qma` 的 14 个负向函数，IR 里一个都不许有 `AVXW`）：
体内三条语句、体内写 vec、`acc` 即上界（别名）、`k` 即上界、`acc` 不在左边
（`v.get(k) + acc`）、减法、乘法、常量下标、`<=`、`!=`、步长不是 1、两个不同 vec、
`vec[f64]`、`vec[i32]`。**注意这是"宁愿不做"的窄口径**：像 `while k < B { ... }`
里 `B` 是表达式、或 `get` 之前还有别的语句，都直接交回原 lowering。

## 3. 语义论证（为什么不是近似）

### 3.1 运行期守卫（全部是既有 IR，`OP_AVXW` 之外没有新机器码形态）

```
if k < 0            goto skip     // ① 负起点：标量 .get 会 fail-fast
if k >= B           goto skip     // ② 空循环 / B 为负，且保证下面 B-k 不回绕
c1 = B - k                        // ①② 之后 0 <= k < B -> 不溢出
c2 = len(v) - k                   // len >= 0、k >= 0 -> 不溢出（c2 可为负）
mn = min(c1, c2)                  // 标量循环在越界前会累加的元素个数
if mn < 8           goto skip     // 不足一个向量块，收益为负
blocks = mn >>> 3                 // mn>=8 -> blocks>=1
addr = data(v) + k*8              // 运行期下标的首元素地址
AVXW acc, addr, blocks            // acc += Σ v[k .. k+blocks*8)
k = k + blocks*8                  // 标量尾从这里继续
skip:
<原来的 S_WHILE lowering，一行不动>
```

两条守卫的**顺序不能换、也不能省**：k<0 时 `B-k` 可能回绕成很大的正数；
`B<k`（尤其 B 为负）时标量循环一次都不该跑，而 `B-k` 在 k 接近 2^63 时也会回绕。
先拦掉这两种之后，`c1/c2` 的操作数都非负，`min` 的取值都是真实的剩余元素数；
`c2` 仍可能为负（`k > len`）→ `mn<8` → 放弃，交回标量（它的 `.get(k)` 会在
`k == len` 处打印同一条越界消息并退 1）。

### 3.2 逐位等价

- 向量段累加的是**同一批元素**：`min(B-k, len(v)-k)` 正好是标量循环在越界前会
  累加的元素个数；`blocks*8` 只是把 0..7 个尾巴留给原标量循环，两段无重叠、
  无遗漏。
- Quelmara 的 `int` 是 64 位；`paddq` 是 64 位 lane 的 mod 2^64 加法。先分 8 组
  求和再横向相加，与逐元素累加在 mod 2^64 的交换半群里**恒等**（含回绕），
  不依赖取值范围。
- `k` 终值：向量段 `+blocks*8`，标量尾继续 `+1` 到 `B`（或在 `len(v)` 处
  fail-fast）—— 与标量版一致。
- `B > len(v)`：`min` 保证向量段停在 `len(v)`；原标量循环第一次越界时打印
  **同一条** `quelmara: vec index out of bounds (fail-fast)` 并退 1。冷路径
  `_vec_check` 一行未改。
- 体内没有调用 / 存储 / 别名（形状本身排除），`len(v)`/`data(v)` 在读它们与
  向量段之间不会变；同一条直线代码里。
- 空循环：守卫②在**读 `len(v)` 之前**就跳过，所以"一次都不碰 v"（fixture 里
  用 `sum_empty` 覆盖；`auto_vec_test` 也有 `sum_empty` 的 AVXW 出现判据）。

### 3.3 优化/分配记账

`OP_AVXW` 的 `dst` 是**读—改—写**（`acc += ...`），三处都补了：
`_opt_mark`（`use[dst] += 1`）、`_alloc_vars`（深度权重 ×16 + dst 当读）、
`_rebuild_temp_ends`（dst 的读区间）。漏任何一处都会出现"DCE 把 acc 当只写"
或"分配器在向量段中途复用 acc 的寄存器"的静默错值；`--check-opt` 构建通过是
这条自检没被打破的证据。

## 4. 产物形态

`tests/auto_vec_vec.qma` 的 `sum_all`（`while k < n { acc = acc + v.get(k)  k = k + 1 }`）
IRDump 节选（`JCMPI`/`JCMP` 的条件码 140=0x8C JL、141=0x8D JGE、142=0x8E JLE，
`imm` 是标签号；`AVXW` 在 IR 22，`imm` 低 16 位是 6 槽帧缓冲的起始槽）：

```
  6  JCMPI  dst=140(  -  )  a=5  b=0  imm=1
  7  JCMP  dst=141(  -  )  a=5  b=2  imm=1
 ...
 16  JCMPI  dst=140(  -  )  a=11  b=8  imm=1
 21  ADDRX  dst=16(r10)  a=15  b=5  imm=8
 22  AVXW  dst=3(r13)  a=16  b=12  imm=0
 25  LAB  ...
```

PE 产物（`b61_cache_scan`，`--no-bounds-check`）反汇编节选 —— 与
`_emit_avxw` 的约定逐条对上（RCX=首地址、RDX=块数、XMM4=向量累加器、
XMM5=装载暂存，进段保存/出段恢复，横向求和走帧槽）：

```
  movdqu [rbp-0x60], xmm5          ; save
  movdqu [rbp-0x80], xmm4          ; save
  mov    rcx, r10                  ; rcx = data(v) + k*8
  mov    rdx, r8                   ; rdx = blocks（运行期）
  pxor   xmm4, xmm4
.head:
  movdqu xmm5, [rcx]
  paddq  xmm4, xmm5
  movdqu xmm5, [rcx+0x10]
  paddq  xmm4, xmm5
  movdqu xmm5, [rcx+0x20]
  paddq  xmm4, xmm5
  movdqu xmm5, [rcx+0x30]
  paddq  xmm4, xmm5
  add    rcx, 0x40
  sub    rdx, 0x1
  jne    .head                     ; blocks >= 1 由守卫保证
  movdqu [rbp-0xa0], xmm4          ; 横向求和
  add    r13, [rbp-0xa0]
  add    r13, [rbp-0x98]
  movdqu xmm4, [rbp-0x80]          ; restore
  movdqu xmm5, [rbp-0x60]          ; restore
```

## 5. 验证与证据

### 5.1 夹具（`tests/auto_vec_vec.qma`，837 行）

- 正向 17 个函数全部命中 `AVXW`：`sum_all` / `sum_from` / `sum_empty` / `sum_twice` /
  `sum_nested` / `sum_seed` / `sum_counter` / `sum_local` / `sum_neg_start` /
  `sum_beyond` / `sum_beyond_from` / `sum_param_acc` / `sum_neg_bound` / `sum_half` /
  `sum_spill` / `keep_xmm_vec` / `bench_vec`；每段都与**同源标量版**
  （同循环体多一条 `zz = zz`，因此不匹配两语句形状）用 `assert` 逐位比较，
  并断言 `k` 终值一致。
- 同源标量 13 个函数（`*_scalar`）全部**不出现** `AVXV/AVXD/AVXW`（防止"两边
  都向量化"的假绿）。
- 负向 14 个函数（§2）全部**不出现** `AVXW`。
- **与 stage-0 逐字节**：`tests/qlmc_test.py` 的 `auto_vec_vec` 用例
  `qlmc 产物是 PE32+ AMD64（30720 字节，3 节）` + `与 stage-0 输出逐字节相同
  （152 字节, rc=0）`。
- **fail-fast 同文**：`./elf neg` / `over` / `overfrom` 三种越界形态，
  新/旧编译器产物 rc=1，stderr 均逐字节相同
  （`quelmara: vec index out of bounds (fail-fast)`），由 `auto_vec_test` 的
  "v3 fail-fast[...]" 三项判据钉住。
- **同源性能**：`v3 向量段/同源标量段 = 4.05×`（TV=447120 / TS=1810790 ns）；
  `v3 对标改动前编译器：4.05×`。

### 5.2 IR / 机器码判据

`auto_vec_test` 的 v3 段：IR 17 正 / 14 负 / 13 标量参照逐个 `irdump` 检查；
ELF 字节里必须有 `movdqu` 装载（`F3 0F 6F`）/ `paddq`（`66 0F D4`）/
`movdqu` 存储（`F3 0F 7F`）；PE 产物运行 stdout 与 ELF 逐字节相同；
`--check-opt` 构建通过（`_opt_mark` 的读—改—写计数自检）。

### 5.3 非匹配产物 A/B（≥300 夹具）

475 个带 `fn main` 的夹具（tests 267 + tests/selfhost 113 + bench/speed/quelmara 76 +
examples 19），同一 `--target elf` 用两个编译器各编一次、sha256 直接比：

| 类别 | 数量 | 说明 |
|---|---|---|
| 两侧都可编，产物**逐字节相同** | **383** | 非匹配产物不变（≥300 达标） |
| 两侧都可编，产物不同 | **6** | 全部在**新**编译器 IR 里命中 `AVXW`；stdout+rc 与 baseline 相同：`tests/auto_vec_vec.qma`（新夹具）、`tests/t143_parshard.qma`（`sum_vec`）、`bench/.../b61_cache_scan.qma`、`b48_sum_matrix`、`b52_io_scan`、`b4_array` |
| 只有一侧编过 | **0** | 首轮 67 个单侧失败全部是并发负载下的 wine 瞬态（§5.8），串行复跑 67/67 恢复 |
| 两侧都编不过 | 86 | 平台/未支持形状（如 f64、@ffi、A64-only、网络夹具的 closed-world 限制），两侧**同因**，与本次改动无关 |

6 个差异夹具的 IR 归属直接证据（新编译器 `irdump` 里 `AVXW` 出现次数）：
`auto_vec_vec/sum_all` 1、`t143_parshard/sum_vec` 1、`b48/main` 1、`b4_array/main` 1、
`b52/main` 1、`b61/main` 1；相应 baseline 全部 0。

### 5.4 A64 产物不变

475 个夹具用 `--target arm64` 各编一次：两侧都能编的 **234** 个产物
**sha256 全部相同**（0 差异、0 单侧失败；首轮 18 个单侧失败同样在串行复跑后
18/18 恢复）。另外 241 个两侧都编不过（A64 后端的既有限制，与本次改动无关）。
`OP_AVXW` 在 `_avxw_pre` 入口就有 `_cur_arch() != ARCH_X64` 短路，A64 后端
根本见不到它；v3 夹具的 arm64 A/B 也逐字节相同（`auto_vec_test` 判据之一）。

### 5.5 冷编 / 自举不动点

| 链 | 结果 |
|---|---|
| `sub_c` 编当前源码 → `q1`；`q1` 编源码 → `q2`；`q2` 编源码 → `q3` | **q2 == q3**（md5 `bcf3a4ae26880019b8aee143958ac130`，stage2==stage3 PASS）；`q1` 与 `q2` 不同是因为 seed 更老，v2 报告已记录同一现象（"第二代码才稳定"），与本次改动无关 |
| PE 自举：`build/qlmc.exe` 编源码 → `pe1`；`pe1` → `pe2`；`pe2` → `pe3` | **pe1 == pe2 == pe3**（md5 `af6b8639ca6417fa0ec22d94d235c355`） |
| 官方编译器来源 | stage-0（`tools/stage0/qlm_cli.py build ... --target win`）从当前源码重建 → md5 `89df4c86…`，与 `build/qlmc.exe` **逐字节相同** |

### 5.6 性能（同机 min-of-5，两趟交替 A/B，校验和全部一致）

`bench/speed` 的默认口径是**关越界检查**（`bench/speed/run.py` 的默认），
两种口径都给了（数字是 `baseline/新` 的耗时比；耗时降幅 = 1 − 1/比）：

| 基准 | 口径 | pass1（新 / 基线） | pass2（新 / 基线） | 比值 pass1 / pass2 | 耗时降幅 |
|---|---|---|---|---|---|
| `b61_cache_scan` | **bench 默认（关越界）** | 3250.8 / 6023.4 ms | 3382.3 / 6168.7 ms | **1.85× / 1.82×** | 45.9% / 45.2% |
| `b48_sum_matrix` | 同上 | 92.9 / 155.8 ms | 84.1 / 164.4 ms | **1.68× / 1.96×** | 40.4% / 48.8% |
| `b52_io_scan` | 同上 | 442.5 / 685.3 ms | 494.9 / 728.8 ms | **1.55× / 1.47×** | 35.4% / 32.1% |
| `b61_cache_scan` | 保留越界（默认构建） | 3415.4 / 8591.6 ms | 3458.4 / 8937.0 ms | **2.52× / 2.58×** | 60.2% / 61.3% |
| `b48_sum_matrix` | 同上 | 94.3 / 626.8 ms | 88.1 / 625.7 ms | **6.64× / 7.10×** | 85.0% / 85.9% |
| `b52_io_scan` | 同上 | 451.0 / 2632.9 ms | 411.7 / 2542.9 ms | **5.84× / 6.18×** | 82.9% / 83.8% |

对 C（`gcc -O2`，同"关越界"口径，同机交替 min-of-5；C 只作参考）：

| 基准 | 新 qlmc / C pass1 | pass2 | 改动前 qlmc / C（pass1 / pass2） |
|---|---|---|---|
| `b61_cache_scan` | 1.06× | 1.07× | 1.97× / 1.95× |
| `b48_sum_matrix` | 1.04× | 0.94× | 1.74× / 1.84× |
| `b52_io_scan` | 0.93× | 1.19× | 1.44× / 1.75× |

`b52` 的 pass2 波动来自负载（同一二进制 pass1 442.5 ms、pass2 494.9 ms；
C 也不同步），所以按区间报；判据只看"相对改动前编译器"，两趟都远高于 15%。

### 5.7 门禁

| 门禁 | 结果 |
|---|---|
| `tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe` | **100 通过 / 0 失败 / 0 跳过**（v1 31 + v2 24 + v3 新增；串行复跑） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **714 通过 / 0 失败**（独占串行复跑；此前并发窗口内的 4 条 / 1 条 `打不开 Quelmara.toml` 红均为瞬态，§5.8） |
| `tools/dev/check_docs.py` | PASS（"无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源"） |
| `tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS（108 个已知缺口 ≤ 108；CASES 含 `auto_vec_vec`） |
| `tools/dev/check_bad.py` | PASS（107 个负向用例，41 条两侧同文；首轮 1 条瞬态红，复跑绿） |
| `tools/dev/check_op_names.py --src bootstrap/qlmc/qlmc.qma` | PASS（96 项，编号 0..95 逐项对上，`AVXW` 在表尾） |
| `tools/dev/check_frame_slots.py` | PASS（`_avxw_match` 148 / `_avxw_pre` 97 / `_emit_avxw` 91 / `_lower_stmt` 338 / `_emit_ir` 244，均 < 416） |

### 5.8 实测环境与噪声（为什么不把瞬态红当失败）

- 机器 24 逻辑核 / 9 GB 内存，多个 agent 并行；Wine 下跑了大量短命编译进程。
- 并发最重时出现过**同一命令串行重跑即消失**的瞬态：`qlmc: 打不开 Quelmara.toml
  （文件存在但读取失败）`、`read_text() failed`、`No such file`（文件仍在）。
  这不是源码行为：同命令直接跑、以及负载下降后的串行复跑都正常。
  证据：`qlmc_test` 三次全量 708/4、713/1、**714/0**（红项全是这类 TOML 读取瞬态；出现红项时同 cwd 正跑着另一个 qlmc 门禁，独占运行时 0 失败）；
  夹具 A/B 首轮 67 个单侧失败 → 逐个串行重试 67/67 恢复（且全部 sha256 相同）；
  arm64 首轮 18 个单侧失败 → 18/18 恢复且全相同。
- 性能测量使用同机、交替 A/B、5 轮取最小、两趟独立；b52 的 pass2 有 ~12%
  负载漂移，报告给区间，结论不依赖单趟。

## 6. 对 v2 判据的修正（透明记录）

v2 报告（`docs/reports/AUTOVEC2-REPORT.md` §5.5）当时的 `--baseline` 是**改动前**的编译器，
它**不含 v2**，所以有两条判据：
"点积夹具必须与 baseline 不同（向量段真的生成）"、"点积对标 baseline ≥1.5×"。

v3 的 baseline 是 `f00a341`（v3 改动前，**已含 v2**），点积形状两侧都向量化，
上述两条会误报红（本次首跑实测：`点积夹具：新旧产物逐字节相同` 和
`点积只比改动前编译器快 0.99x`）。修正方式（`tests/auto_vec_test.py`）：

- 先 `irdump(args.baseline, src_dot, "dot_full")` 探测 baseline 是否含 `AVXD`；
- 含 `AVXD`：点积产物必须**逐字节相同**（v2 路径零改动的证据），性能必须
  **无退化**（≥0.9×）；
- 不含 `AVXD`：保持原来的"必须不同 / ≥1.5×"（用 pre-v2 编译器当 baseline
  时行为不变）。

这不是放宽：v2 仍然生效由 ① IR `AVXD` 出现、② 机器码 `pmuludq×3 + pshufd×2`、
③ 同源性能段（点积向量段/标量段 **2.84×**，纯 SIMD 1.52×）三处独立判据保证；
修正只是让同一个测试脚本在"baseline 已含 v2"的正确环境里不再误报。

## 7. 未做 / 诚实边界

1. **`vec[int]` 点积**（两个 vec 句柄、运行期上界）未做：需要两个句柄的
   无别名证明与双长度守卫，`OP_AVXD` 仍只认字面量界 `[N]int`。
2. **f64 归约/点积** 未做（f64 需要 `addpd` 且累加器类型/格式化路径不同）。
3. **A64 / NEON** 未做：v3 在 `_cur_arch()!=X64` 直接短路，A64 产物字节不变
   是**有意的**（不是遗漏），NEON 版本要另一套发射器。
4. **AVX2 加宽** 未做：本机（Haswell-EP，无 AVX2）也无法先验证；
   16 元素/轮在 AVX2 上才划算。
5. **尾段**：不足 8 个元素全走原标量循环（v1 有 4 元素单块，v3 为了守卫简单
   没做）；收益可忽略（≤7 个元素）。
6. **形状仍窄**：只认两条语句、`k = k + 1`、单一句柄、`acc`/`k` 都是标量 int；
   `get` 不能有第二个实参；`B` 是变量/形参而非任意表达式。不满足就零 IR。
7. **对 C 的 b52 仍有噪声下界 1.19×**（pass2），b48 0.94× 也不是稳定领先；
   三者都在"≈C"范围，但没有做 CPU 亲和/隔离来给出更硬的数字。
8. **没有 `--no-autovec3` 开关**：本版没有加 CLI 回退；A/B 靠 baseline 编译器。

## 8. 复跑

```bash
cd /root/Quelmara/wt-vec3

# 0) 编译器（stage-0 构建官方 PE；本报告用的二进制来源）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe
#    基线：build/qlmc_base.exe 由 f00a341 源码用同一 stage-0 构建

# 1) 自动向量化端到端（IR/机器码/产物/PE/fail-fast/性能/--check-opt）
python3 tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe

# 2) 与 stage-0 的逐字节差分（含 auto_vec_vec）
python3 tests/qlmc_test.py --qlmc build/qlmc.exe

# 3) 门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/check_op_names.py --src bootstrap/qlmc/qlmc.qma
python3 tools/dev/check_frame_slots.py --qlmc build/qlmc.exe \
    --functions _avxw_match,_avxw_pre,_emit_avxw,_lower_stmt,_emit_ir

# 4) 冷编不动点（ELF 链）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/q1
chmod +x /tmp/q1
/tmp/q1 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/q2
chmod +x /tmp/q2
/tmp/q2 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/q3
md5sum /tmp/q2 /tmp/q3          # 必须相同

# 5) 产物 A/B（≥300 夹具；骨架，输出 same/diff/oneside）
python3 - <<'EOF'
import glob, subprocess, hashlib, os
ROOT="/root/Quelmara/wt-vec3"; ENV=dict(os.environ, WINEDEBUG="-all")
fs=[os.path.relpath(p,ROOT) for d in ("tests","tests/selfhost","bench/speed/quelmara","examples")
    for p in glob.glob(os.path.join(ROOT,d,"*.qma"))
    if "fn main" in open(p,encoding="utf-8",errors="replace").read()]
def build(c,src,out):
    r=subprocess.run(["wine",c,"build",src,"-o",out,"--target","elf"],
                     cwd=ROOT,capture_output=True,env=ENV,timeout=300)
    return r.returncode==0 and os.path.exists(out)
same=diff=one=0
for src in fs:
    k=src.replace("/","__")+".elf"
    a="/tmp/ab_new_"+k; b="/tmp/ab_base_"+k
    okn=build("build/qlmc.exe",src,a); okb=build("build/qlmc_base.exe",src,b)
    if okn and okb:
        h=lambda p: hashlib.sha256(open(p,"rb").read()).hexdigest()
        if h(a)==h(b): same+=1
        else: diff+=1; print("DIFF",src)
    elif okn!=okb: one+=1; print("ONESIDE",src)
print("same",same,"diff",diff,"oneside",one)
EOF

# 6) 性能（bench 默认关越界；两趟交替 min-of-5）
python3 bench/speed/run.py --langs quelmara c --only b61_cache_scan b48_sum_matrix b52_io_scan --reps 5
```
