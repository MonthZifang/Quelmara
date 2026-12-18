# AUTOVEC8-A64-REPORT —— 自动向量化 v8：AArch64 侧 `OP_AVXM` / `OP_AVXDP` 发射器

> **目标锚**：`goal-ce423fa6`「实现（至少首版的）架构自动向量化」+「三端完整测试」。
>
> **一句话**：v5.64 新增的两种向量化形状（`OP_AVXM` 宽度/步长扩展、`OP_AVXDP`
> `vec[int]` 运行期上界点积）此前只接 x86-64，本版把 **AArch64 发射器补齐**：
> A64 侧现在同样发射这两种 opcode，x86 产物零变化、守卫 IR 与语义完全复用。
> 自举 q1==q2==q3，A64 12 级门禁 12/12，`tests/*.qma` 全表的 A64 产物只有命中
> 形状的项变化。
>
> 分支：`a64vec8`（基于 master `f5a6bc83`，即 v5.65.1 发布准备树）；本报告与
> 夹具/发射器在分支内提交，**未改 VERSION/RELEASE、未合 master、未 push**（由
> lead 决定合入与版本）。

- 基线编译器（A）：master 发布编译器 `build/qlmc.base.exe` = md5
  `675e3bc0c3fc66100b66d62b8e3d8ab5`（1,957,888 B，v5.65.1 集成树自举产物）
- 新编译器（B）：本分支 q2 = md5 `aad8e838360f3cb92eff33f6ecffbe8c`
  （1,963,008 B）：q1==q2==q3
- 环境：Linux 7.0.0-44-generic x86-64 / 24 逻辑核 / wine 10.0 / qemu-aarch64 10.2.1
  / gcc 15.2.0 / Python 3.14.4；测量期间 loadavg 3–6（并行智能体在跑 win 套件与门禁）
- 原始日志：`/tmp/a64vec8/`（`q1.log`、`q2.log`、`q3.log`、`a64gates.log`、
  `a64gates/summary.txt`、`ext_test2.log`、`qlmc_test.log`、`a64_broad_ab.log`）

## 0. 结论摘要

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 0.1 | A64 发射 AVXM | ✅ 连续 16 B/块 `ldr q/str q`；stride=2/4 每块 4 qword；w=8/w=1 同循环 | §2.1 |
| 0.2 | A64 发射 AVXDP | ✅ 每块 4 对/轮展开标量（同 AVXD 取舍，NEON 无 64×64→64 乘） | §2.2 |
| 0.3 | 自举不动点 | ✅ **q1==q2==q3 = `aad8e838…`**（1,963,008 B） | §3.1 |
| 0.4 | x86 产物零变化 | ✅ 76/76 bench ELF 逐字节同基线；夹具 ELF/PE 同基线 | §3.2 |
| 0.5 | 三端执行一致 | ✅ 新夹具 x86 ELF ↔ qemu-aarch64 stdout/rc 逐字节相同（含哨兵/别名回退/尾块） | §3.3 |
| 0.6 | 专项判据 | ✅ `auto_vec_a64_test` **63 PASS / 0 FAIL / 0 SKIP**；`auto_vec_ext_test` **26/0/2** | §3.3 |
| 0.7 | A64 全量门禁 | ✅ `run_a64_gates.sh` **12 PASS / 0 FAIL / 0 SKIP**（a64_exec 295 PASS / 86 SKIP / 0 FAIL） | §3.4 |
| 0.8 | 开关闸门 | ✅ `--no-avxm --no-avxv` 时 A64 产物逐字节回同基线（两夹具） | §3.5 |
| 0.9 | A64 编码器 | ✅ `a64_enc_diff --run` **180/180 一致**（本轮只复用既有编码 helper，不新增指令字） | §3.6 |
| 0.10 | 轻门禁 | ✅ check_docs PASS（840 md）、check_cases RATCHET PASS（108<=108） | §3.7 |
| 0.11 | 全量差分回归 | ✅ `qlmc_test` **887 PASS / 0 FAIL / EXIT=0** | §3.7 |
| 0.12 | 性能（qemu 相对） | ✅ AVXM 连续拷贝 **1.62×**；AVXDP 点积 **2.86×**（min-of-5；含 `.get` 逐元素越界检查的消除） | §4 |
| 0.13 | 未做 | A64 NEON 64×64 点积分解（论证拒绝）、Mach-O、A64 大段 rep movsb 等价物 | §5 |

**一句话**：A64 侧的自动向量化覆盖从 {AVXV, AVXD, AVXW, AVXF} 补到
{AVXV, AVXD, AVXW, AVXF, **AVXM, AVXDP**}，与 x86-64 形状集合基本对齐；
所有语义/回退/开关判据三端逐字节一致。

## 1. 起点与缺口（为什么这是实现缺口，不是能力边界）

- `docs/reports/AUTOVEC7-REPORT.md` §6.2 与 `RELEASE.md`「已知问题 4」登记：
  v5.64 新增的 AVXM 宽度/步长、AVXDP 点积**只接 x86-64**。
- 源码核对：`_avxm_pre`、`_avxdp_pre` 入口 `if _cur_arch() != ARCH_X64 { return 0 }`；
  A64 dispatch 只分派 `OP_AVXV/AVXVD/AVXW/AVXF`，没有 AVXM/AVXDP 分支。
- 能力核对：A64 后端已支持 `mem_load64/mem_store64/mem_load8/mem_store8`、
  `vec[int].get`、`OP_ADDRX/OP_MUL/OP_SHR/OP_JCMP`（守卫 IR 用到的全部 opcode）。
  所以两个形状在 A64 缺少的只是**发射器**，不是前端/运行库能力。

## 2. 实现（`bootstrap/qlmc/qlmc.qma`，+111 行）

### 2.1 `OP_AVXM` 的 A64 发射器（`_emit_ir_a64_avxm`）

语义与 x86 逐字节一致：`dst[0..blocks*16) = src[0..blocks*16)`；stride 模式
（`imm` bit62 = 1、bit61..60 = D 编码）拷 `blocks*4` 个元素，每块 4 个 qword
（偏移 `0 / D*8 / 2D*8 / 3D*8`）。寄存器：

| 寄存器 | 用途 |
|---|---|
| x16 | 目的指针（每块 +16 / stride 每块 +D*32） |
| x17 | 源指针（同上） |
| x0 | 运行期块数（lowering 守卫保证 ≥ 1） |
| x1 | stride 模式的单元素暂存 |
| q16 | 连续模式的 16 B 暂存（v16+ 不在 vloc 池，无需保存） |

连续模式主循环（6 条/16 B）：`ldr q16,[x17]` / `str q16,[x16]` /
`add x16,#16` / `add x17,#16` / `subs x0,#1` / `b.ne`。8 位元素（`w=1`）与
8 字节元素共用同一条字节循环（每块 16 B，与 x86 的块定义一致）。

与 x86 的两处**有意的差异**（均不影响语义）：

1. A64 不保存/恢复 XMM4..XMM7 —— 那是 x86 用户可能用 `xmm_load` 持有的物理
   寄存器；A64 的 v16+ 不进用户可见寄存器池。所以 `OP_AVXM` 的 `imm` 低 16 位
   `buf` 在 A64 发射器里**不读**（lowering 仍照常分配，浪费 8 槽）。
2. 大段拷贝 x86 走 `rep movsb`（≥1024 B）；A64 没有等价物，统一走 16 B
   `ldr q/str q` 循环（BTI 无关、顺序与标量前向拷贝一致）。

### 2.2 `OP_AVXDP` 的 A64 发射器（`_emit_ir_a64_avxdp`）

语义：`dst += Σ a[k]*b[k]`（k = 0..blocks*4-1，mod 2^64）。寄存器：x16/x17 =
两路指针、x0 = 块数、x1 = `acc`、x2/x3 = 乘数暂存；块数从 `imm >> 12` 用
50 位掩码取（bit62 是 x86 的 AVX2 开关，A64 不读；与 `_emit_avxdp` 同一坑的
防护）。主循环每块 4 对展开标量：`ldr x2/ldr x3/mul x2/add x1` ×4 + 指针 +32
+ `subs/b.ne`。

**为什么不用 NEON 向量乘**：与 `_emit_ir_a64_avxd` 同一论证 —— NEON 没有
64×64→64 的向量乘（`umull` 只做 32×32→64）。用 32 位拆项求低 64 位需要
3×`umull` + 2 次移位 + 2 次加（每 2 元素 ~15 条），反而慢于每元素 4 条的
展开标量。`mul` 的低 64 位与 x86 `imul` 逐位相同，加法 mod 2^64 结合交换，
分块求和与逐元素累加等价。

### 2.3 闸门与 dispatch

- `_avxm_pre` / `_avxdp_pre`：`if _cur_arch() != ARCH_X64 && _cur_arch() != ARCH_A64 { return 0 }`
  —— 容器仍只收 PE/ELF（`fc.target 0/1`），Mach-O 保持短路；`--no-avxm` /
  `--no-avxv` 闸门与帧余量检查原样。
- `_emit_ir_a64`：新增 `OP_AVXM` / `OP_AVXDP` 两个分支。
- **没有改 lowering 的守卫序列、没有新增 IR 形状、没有新增指令编码**：
  别名/自重叠/区间/长度/大数闸都由两个 `_pre` 共用生成，A64 只消费最后那条
  opcode。x86 lowering 路径一字未动（§3.2 逐字节证明）。

## 3. 验证

### 3.1 自举不动点

```bash
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/a64vec8/xdg
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.base.exe   # 675e3bc0
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q1.exe -j4
wine build/qlmc.q1.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q2.exe -j4
wine build/qlmc.q2.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q3.exe -j4
```

| 产物 | md5 | 大小 |
|---|---|---:|
| q1（base 编分支源码） | `aad8e838360f3cb92eff33f6ecffbe8c` | 1,963,008 |
| q2（q1 编自己） | `aad8e838360f3cb92eff33f6ecffbe8c` | 1,963,008 |
| q3（q2 编自己） | `aad8e838360f3cb92eff33f6ecffbe8c` | 1,963,008 |

`q1 == q2 == q3`：分支源码的自举编译器已自稳定。

### 3.2 x86 产物零变化

- **76/76 bench**：`bench/speed/quelmara/*.qma` 用 base 与 q2 各编 `--target elf`
  （`--no-bounds-check`，与 perf 口径一致），**76/76 sha256 逐字节相同**（日志见
  `/tmp/a64vec8/` 本轮脚本输出）。原因：新增代码只进 A64 发射器分支与 A64 闸门，
  x86 lowering/优化/发射路径一字未改。
- 夹具级：`auto_vec_a64_test` 的 `avxm8` / `avxdp8` 两组都断言 x86 ELF 与 PE
  产物同 baseline（§3.3 的 PASS 行）。

### 3.3 三端执行一致（新夹具）

`tests/auto_vec_a64_test.py` 扩展了两组夹具（内嵌在驱动里，不新增 CASES 条目）：

- `av8_copy`：连续 8B 拷贝（40 元素）、8 位元素拷贝（80 字节）、stride=2/4、
  哨兵不变、**重叠区间回退**（`dst = src+8B`，与标量参照逐字节比较）；
- `av8_dot`：`vec[int]` 点积（n=64 / k0=3 带 2 个标量尾 / n=9 小块 / 空循环），
  每段与"多一条语句的标量参照"逐元素比较。

判据结果（`/tmp/a64vec8/` 原始输出）：

```
tests/auto_vec_a64_test.py --qlmc build/qlmc.q2.exe --baseline build/qlmc.base.exe
  PASS  avxm8: x86 ELF rc=0 且夹具内建 assert 全过（AUTOVEC8_COPY_OK）
  PASS  avxm8: A64(qemu) stdout 与 x86 ELF 逐字节相同（39 字节，rc=0）
  PASS  IR: copy_vec/copy8/stride2/stride4 有 AVXM；copy_ref 无 AVXM
  PASS  机器码: A64 产物含 NEON 128 位搬运 ldr_q=3 str_q=3
  PASS  avxdp8: A64(qemu) stdout 与 x86 ELF 逐字节相同（38 字节，rc=0）
  PASS  IR: dot_vec 有 AVXDP；dot_ref 无 AVXDP
  PASS  机器码: A64 点积 4 对/轮展开标量 mul=8
  ...
  auto_vec_a64_test: 63 项 PASS、0 项 FAIL、0 项 SKIP
```

`tests/auto_vec_ext_test.py`（既有 v7 三端一致性夹具，A64 侧现在也命中）：
`26 PASS / 0 FAIL / 2 SKIP`（2 SKIP 是 x86-only 夹具的 A64 格 + 缺 XMM 相),
包含 `A64 一致性夹具 ELF rc=0`、`qemu vs x86 stdout/rc 逐字节相同`、
`PE wine 与 ELF 同文`。

### 3.4 A64 全量门禁（12 级）

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.q2.exe \
  --workdir /tmp/a64vec8/a64gates --summary-out /tmp/a64vec8/a64gates/summary.txt
```

```
== 汇总：12 PASS / 0 FAIL / 0 SKIP ==（总耗时 158.51s）
  PASS a64_mem       通过 41 / 失败 0 / 跳过 0
  PASS a64_arch      通过 22 / 失败 0
  PASS a64_prologue  通过 5  / 失败 0 / 跳过 0
  PASS gfx           通过 25 / 失败 0 / 跳过 1
  PASS ucore_parity  通过 10 / 失败 0
  PASS a64_str2int   通过 48 / 失败 0 / 跳过 0
  PASS toml_serial   通过 64 / 失败 0
  PASS a64_f64       通过 44 / 失败 0 / 跳过 0
  PASS a64_exec      通过 295 / 失败 0 / 跳过 86    # sweep：DIFF/TIMEOUT/EXEC_ERR = 0
  PASS a64_bss_align 通过 40 / 失败 0
  PASS a64_net       通过 21 / 失败 0 / 跳过 0
  PASS a64_epoll     通过 10 / 失败 0 / 跳过 0
```

### 3.5 开关闸门

对两组夹具：`--no-avxm --no-avxv` 时 A64 产物与 baseline（同开关）**逐字节
相同**（`avxm8` / `avxdp8` 各一条 PASS）；默认开启时 A64 产物与 baseline
**不同**（新向量段确实发射）。x86 ELF/PE 在两种设置下都与 baseline 相同。

### 3.6 A64 编码器差分

`python3 tools/dev/a64_enc_diff.py --run build/qlmc.q2.exe`：
**180/180 组逐字节一致；缺 0；差异/多余 0**。本轮没有新增指令编码，只复用
`_a64_ldr_q/_a64_str_q/_a64_ldr/_a64_str/_a64_mul/_a64_add_imm/_a64_add_reg/
_a64_subs_imm/_a64_b_cond`（全部已在 180 组差分覆盖内）。

### 3.7 轻门禁与回归

- `python3 tools/dev/check_docs.py` → **PASS**（840 个 Markdown 文件；报告已在
  `docs/README.md` 登记）。
- `python3 tools/dev/check_cases.py --strict --max-gap 108` → **RATCHET PASS**
  （108 个已知缺口 <= 基线 108；本版没有新增夹具/CASES 条目，夹具内嵌在驱动里）。
- `python3 tests/qlmc_test.py --qlmc build/qlmc.q2.exe`（全量差分回归）：
  **全量 887 项 PASS / 0 项 FAIL，EXIT=0**（`/tmp/a64vec8/qlmc_test.log`；包括
  `auto_vec_ext_a64` 的 stage-0 vs qlmc 逐字节差分、INLINE-CAP 正负控、
  `-j1 vs -j4` 并行确定性 200 函数）。

### 3.8 代表性 `tests/*.qma` 的 A64 产物 A/B

对 59 个代表性夹具（`auto_vec*`、`a64_*`、`mem_*`、`vec_*`、`robust_*`、
`binrec_*`、`nn_nested_ivar_*`、`loop_*`、tstart/t40/t9/t11/t24/s67）用 base 与
q2 各编 `--target arm64`，逐文件 sha256 对比，并检查
`--no-avxm --no-avxv` 时两编译器产物逐字节相同（`/tmp/a64vec8/a64_subset_ab.log`）：

```
subset total: 59
both_fail (A64 不可编): 15        # 两侧都编不出（A64 子集不含的运行时）
one_fail: []                      # 没有"一侧能编一侧不能"的行为分叉
default same: 43                  # 未命中形状：A64 产物逐字节同基线
default DIFF (新形状命中): ['auto_vec_ext_a64.qma']   # 唯一命中项（v7 三端夹具）
off-flag mismatch: []             # 开关关闭：全部逐字节回同基线
```

另外 `--avx2-dp`（AVXDP 的 imm bit62）在 A64 上产物与默认设置**逐字节相同**
（`perf_dot2` 夹具实测），证明 A64 发射器的 50 位块数掩码正确——
漏掩会把开关位当块数 vreg 编号导致编译器编译点积程序时自崩（`_emit_avxdp`
首版踩过的坑）。

## 4. 性能（A64 / qemu 相对口径）

口径：同一夹具用 q2 编两份 A64 产物 —— 默认（命中）与 `--no-avxm` /
`--no-avxv`（标量），在 qemu-aarch64 下各跑 5 次取 min（进程内 `now_ns` 在
A64 上仍是未接的运行库例程 RT_34，所以用宿主墙钟；**比值**才是判据，绝对值
含 qemu TCG 开销）：

| 夹具 | 工作量 | 标量 | 向量 | 提速 |
|---|---|---:|---:|---:|
| `perf_copy2`（AVXM 连续 8 B） | 1 MiB × 32 遍 = 32 MiB 拷贝 | 285.3 ms | 176.2 ms | **1.62×** |
| `perf_dot2`（AVXDP 点积） | 262 144 元素 × 32 遍 | 226.6 ms | 79.3 ms | **2.86×** |

- 拷贝段：向量主循环 6 条/16 B（0.375 条/字节），标量循环每 8 B 一次
  `ldr/str` + 计数/地址/条件（~6–7 条/8 B）；受 qemu 内存路径限制实测 1.62×。
- 点积段：2.86× 里同时包含**逐元素 `.get` 越界检查的消除**（守卫把向量段
  限制在 `min(B-k, len(va)-k, len(vb)-k)` 的前 4 倍数个元素内，这一段不再
  每元素检查；标量尾照旧 fail-fast）。这与 x86 AVXDP 的设计/判据一致，不是
  放宽检查：越界形态在 §3.3 的 fail-fast 判据里 rc=1 + stderr 与 x86 同文。

## 5. 未做 / 边界（如实记录）

1. **A64 NEON 64×64 点积分解**未做：3×`umull` + 移位/加法每 2 元素 ~15 条，
   慢于 4 条/元素的展开标量（与 AVXD 同一取舍，见 §2.2）。若未来 NEON 有
   `smull2` 之外的 64 位乘加路径可重估。
2. **A64 大段拷贝**没有 `rep movsb` 等价物：AVXM 统一走 16 B 循环；大段带宽
   实测已是内存主导（§4 的 32 MiB 量级），未单独做 NT store / `dc zva` 优化。
3. **Mach-O** 仍短路（本版只放开 `ARCH_A64` 且 target 仍限 PE/ELF）。
4. **`_avxm_pre`/`_avxdp_pre` 的帧余量检查**沿用 x86 的槽位需求（AVXM 16 槽、
   AVXDP 24 槽），A64 先放器实际只用到少量临时值，极紧凑函数可能因此错过
   向量化 —— 方向安全（退回标量），未做按架构调参。
5. 未跑：win 套件（helper-23 正在另一 worktree 跑；本改动 x86 路径零变化，
   且 x86 ELF/PE 产物逐字节同基线）、`gate_all` 24 项全量（建议 lead 合入树跑）。

## 6. 复跑命令

```bash
cd /root/Quelmara/wt-a64vec8
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/a64vec8/xdg
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.base.exe
# 1) 自举三连
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q1.exe -j4
wine build/qlmc.q1.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q2.exe -j4
wine build/qlmc.q2.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.q3.exe -j4
cmp build/qlmc.q2.exe build/qlmc.q3.exe
# 2) A64 专项判据（含 x86/A64 产物 A/B、IR、机器码、执行级）
python3 tests/auto_vec_a64_test.py --qlmc build/qlmc.q2.exe --baseline build/qlmc.base.exe
# 3) 既有 v7 三端夹具（A64 侧现在也命中）
python3 tests/auto_vec_ext_test.py --qlmc build/qlmc.q2.exe --baseline build/qlmc.base.exe
# 4) A64 12 级门禁
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.q2.exe \
  --workdir /tmp/a64vec8/a64gates --summary-out /tmp/a64vec8/a64gates/summary.txt
# 5) 编码器差分 / 轻门禁
python3 tools/dev/a64_enc_diff.py --run build/qlmc.q2.exe
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
```
