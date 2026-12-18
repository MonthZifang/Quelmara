# AUTOVEC8-A64-REPORT —— 自动向量化 v8：AArch64 侧 `OP_AVXM` / `OP_AVXDP` 发射器

> **目标锚**：`goal-ce423fa6`「实现（至少首版的）架构自动向量化」+「三端完整测试」。
>
> **本报告状态**：§0 是**施工前方案**（`docs/11-agent-rules.md` R2：先写方案再改
> 编译器核心）；§1 起按实际落地结果填写，数字全部来自实跑并留原始日志路径。
>
> **诚实边界**：未跑到的判据写 SKIP/未做，不写成 PASS。

## 0. 方案（施工前）

### 0.1 起点证据

- `docs/reports/AUTOVEC7-REPORT.md` §6.2 与 `RELEASE.md`「已知问题 4」登记：
  v5.64 新增的两种向量化形状 —— `OP_AVXM`（宽度/步长扩展）与
  `OP_AVXDP`（`vec[int]` 运行期上界点积）—— **只接 x86-64**。
- 源码核对（master `c73d6d73`）：
  - `_avxm_pre`（`bootstrap/qlmc/qlmc.qma:19150`）与 `_avxdp_pre`（:18758）
    都在入口 `if _cur_arch() != ARCH_X64 { return 0 }`；
  - A64 发射器 dispatch（`_emit_ir_a64`，:32839 附近）只分派
    `OP_AVXV/OP_AVXD/OP_AVXW/OP_AVXF`，没有 `OP_AVXM/OP_AVXDP` 分支。
- 能力核对（本轮实测）：A64 后端已能编 `mem_load64/mem_store64`
  （`while k<B { mem_store64(b,k,mem_load64(a,k)+1); k=k+1 }` 在
  `--target arm64` + qemu-aarch64 下 rc=0，输出与 x86 ELF 相同）与
  `vec[int].get`（AUTOVEC4/5 的 AVXW 用例）。所以这两个形状在 A64 是
  **纯实现缺口**，不是后端能力边界。

### 0.2 改动面（最小）

| # | 位置 | 做什么 |
|---|---|---|
| 1 | `_avxm_pre` / `_avxdp_pre` 架构闸 | 由 `!= ARCH_X64` 放宽为 `!= ARCH_X64 && != ARCH_A64`；`fc.target` 仍只收 PE/ELF，Mach-O 保持短路 |
| 2 | `_emit_ir_a64` dispatch | 新增 `OP_AVXM` / `OP_AVXDP` 两个分支 |
| 3 | 新函数 `_emit_ir_a64_avxm` | 连续拷贝：`ldr q16,[x17]; str q16,[x16]` 主循环（16 B/块）+ 指针 +16、`subs x0,#1`、`b.ne`；stride=2/4：每块 4 个 qword（偏移 0/D*8/2D*8/3D*8），指针推进 D*32 |
| 4 | 新函数 `_emit_ir_a64_avxdp` | 每块 4 对/轮**展开标量**（`ldr/ldr/mul/add` ×4 + 两个指针 +32 + `subs/b.ne`），与 `_emit_ir_a64_avxd` 同一理由：NEON 没有 64×64→64 向量乘，32 位拆项每 2 元素 ~15 条 > 标量 |

**不新增 IR 形状、不新增运行库例程、不改 lowering 的守卫序列**：两个
`_pre` 生成的运行期守卫（别名/自重叠/长度/大数闸/`k` 推进）全部原样复用，
A64 发射器只消费同一份 opcode 语义。`imm` 位段沿用 x86 约定：
`OP_AVXM` 的 `buf`（低 16 位，A64 不读）、bit62 stride 模式、bit61..60 D 编码；
`OP_AVXDP` 的 `(blocks << 12) | buf`，块数用 50 位掩码取（同 `_emit_avxdp`）。

### 0.3 寄存器约定（A64）

- x16/x17 = 指针（IP0/IP1，发射器保留，不在 `vloc`）；
- x0 = 运行期块数；x1/x2/x3 = 数据/乘数暂存；
- q16 = 16 B 拷贝暂存（AAPCS64 调用者保存；qlmc 的 f64 只用 D0–D15，v16+ 恒空闲）；
- 无调用、无帧槽需求 → 不保存/恢复任何寄存器。

### 0.4 语义等价性论证

- **`OP_AVXM`**：守卫已保证 `blocks*16` 字节落在源/目的两段不相交区间内、
  地址不回绕；NEON `ldr q/str q` 与 x86 `movdqu` 都是 16 B 原样搬运，逐字节
  相同。stride 路径的 4 个 qword 偏移与 x86 的 `movq/movhps` 拼装同址同序，
  每个元素独立 copy，无重排。
- **`OP_AVXDP`**：`dst += Σ a[k]*b[k]`（mod 2^64）。A64 `mul` 的 64 位低半
  与 x86 `imul` 逐位相同；加法链 mod 2^64 结合交换，展开展开顺序不影响结果；
  `blocks*4` 个元素与标量尾不重叠、不遗漏（守卫算的就是 `mn>>>2`）。
- 失败方向：形状不匹配 = 零 IR / 零 vreg / 零帧槽（`_avxm_match_w` /
  `_avxdp_match` 只读 AST）；x86 路径代码一字不改 → x86 产物逐字节同基线。

### 0.5 风险与回退

- A64 守卫 IR（`OP_ADDRX/OP_MUL/OP_SHR/OP_JCMP` 等）已在 A64 后端实现（本轮
  逐个核对 dispatch）；若实测发现某个 op 未实现，编译器会在编译期点名拒绝
  （fail-fast，不产半成品），回退为「A64 继续短路」。
- `_avxm_pre` / `_avxdp_pre` 的帧余量检查（`need=16/24` 槽）在 A64 偏保守
  （A64 发射器不读 buf），可能让极紧凑函数错过向量化；方向安全，记入 §未做。

### 0.6 验证计划

1. x86 产物零变化：同一夹具/76 项基准用 baseline 编译器（master 发布编译器）
   与新编译器各编一遍，`--target elf/win` 逐字节相同；
2. A64 命中：irdump（`--target arm64`）出现 `AVXM`/`AVXDP`；产物含
   `ldr q/str q`（3DC0/3D80 家族）与 `mul`（9B007C00 家族）；
3. 三端执行：同一夹具 x86 ELF 与 qemu-aarch64 的 stdout/rc 逐字节相同，
   夹具内建「向量段 vs 标量参照」assert（含 canary 与 stride 边界）；
4. 开关：`--no-avxm` / `--no-avxv` 时 A64 命中夹具产物与 baseline 逐字节相同；
   非命中形状零痕迹；
5. 自举：baseline 编译器编分支源码得 q1，q1→q2→q3，q2==q3（记录 md5/大小）；
6. `tests/auto_vec_a64_test.py` 扩展 AVXM/AVXDP 判据；`check_docs` PASS；
   `a64_enc_diff.py` PASS（本轮不新增指令编码，只复用既有 helper）。
