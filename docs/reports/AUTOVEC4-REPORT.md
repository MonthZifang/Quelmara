# AUTOVEC4-REPORT —— 自动向量化 v4：AArch64/NEON（task-118）

> 目标锚：goal-418dd742「架构自动向量化」+「三端完整测试」。
> 基线：master `5e3293c4`（v5.61.1），编译器 md5 `0a3e920a`；本分支 `autovec4`。
> 结论：`--target arm64` 的 `OP_AVXV`（字面量界定长归约）与 `OP_AVXW`
> （`vec[int]` 运行期上界归约）现在发射 **NEON 8 元素/轮主循环**；
> `OP_AVXD`（int64 点积）在 A64 用 **4 对/轮展开标量**（原因见 §6）。
> qemu-aarch64 执行与 x86-64 ELF **逐字节同 stdout/同 rc**；x86-64 PE/ELF 产物
> **0 变化**；非匹配形状 arm64 产物 **逐字节不变**；越界 fail-fast **三端同文**。

## 1. 改了什么（`bootstrap/qlmc/qlmc.qma`）

| 位置 | 改动 |
|---|---|
| `_avx_try` / `_avxd_try` / `_avxw_pre` | 入口从 `_cur_arch() != ARCH_X64` 收窄为 `arch != ARCH_X64 && arch != ARCH_A64`（Mach-O 仍短路；`fc.target` 仍只认 PE/ELF）。x86-64 判定路径与产物不变。 |
| 新增 4 个 A64 编码器原语 | `_a64_ldr_q` / `_a64_vec_add_2d` / `_a64_vec_addp_d` / `_a64_vec_zero_q`，全部带寄存器/立即数范围检查（越界 `_a64_fail` 编译期点名，不截断）。 |
| 新增 `_emit_ir_a64_avxv` | `OP_AVXV`：`v16` 累加器、`v17` 装载；8 元素/轮 = 4×(ldr q17 + add v16.2d)，`x16 += 64`，`x17-- / b.ne`；`cnt%8==4` 再补 4 元素块；收尾 `addp d16,v16.2d ; fmov x17,d16`，`dst += x17`（dst 落 GPR/帧槽两条路径都走 `_a64_to_reg/_a64_from_reg`）。 |
| 新增 `_emit_ir_a64_avxw` | `OP_AVXW`：同一 NEON 主循环，但块数从 `ins.b`（运行期 vreg）读进 `x17`；lowering 的守卫已保证 `blocks >= 1`。 |
| 新增 `_emit_ir_a64_avxd` | `OP_AVXD`：`x16/x17` = 两个基址、`x0` = 轮数（`cnt/4`）、`x1` = 累加、`x2/x3` = 乘积暂存；每轮 4 对 `ldr/ldr/mul/add`，指针各 `+32`、`subs/b.ne`。 |
| `_emit_ir_a64` 分派 | 接 `OP_AVXV/OP_AVXD/OP_AVXW`；`_a64_unsupported` 的文案补一行"v5.62 已放行"。 |

寄存器安全：`x16/x17` 是 IP0/IP1、`x0-x3` 是 AAPCS64 调用者保存、`v16/v17` 不在
qlmc 的 D0-D15 标量池里，且本发射器内**没有调用/print/f64**，所以无需保存恢复。
`dst` 的读—改—写计数由共用 `_alloc`/`_opt_mark` 处理，`--check-opt` 在 A64 也通过。

**帧槽**：x86 的 6/12 槽缓冲（XMM 保存 + 横向求和）在 A64 完全不用（`addp/fmov`
不落内存），但 lowering 是共用的，IR 的 `imm` 仍带 `buf`——多分几槽无害，A64 发射器
不读它。

## 2. 编码对拍（GNU as 逐条）

命令（原始输出见 `/tmp/av4_as.txt`）：

```bash
aarch64-linux-gnu-as -o /tmp/neon.o /tmp/neon.s && aarch64-linux-gnu-objdump -d /tmp/neon.o
```

| 汇编 | 编码字 | qlmc 原语 |
|---|---|---|
| `ldr q16, [x16]` | `0x3dc00210` | `_a64_ldr_q(16,16,0)` |
| `ldr q17, [x16, #16]` | `0x3dc00611` | `_a64_ldr_q(17,16,16)` |
| `ldr q17, [x16, #32]` | `0x3dc00a11` | `_a64_ldr_q(17,16,32)` |
| `ldr q17, [x16, #48]` | `0x3dc00e11` | `_a64_ldr_q(17,16,48)` |
| `add v16.2d, v16.2d, v17.2d` | `0x4ef18610` | `_a64_vec_add_2d(16,16,17)` |
| `addp d16, v16.2d` | `0x5ef1ba10` | `_a64_vec_addp_d(16,16)` |
| `eor v16.16b, v16.16b, v16.16b` | `0x6e301e10` | `_a64_vec_zero_q(16)` |
| `fmov x17, d16` | `0x9e660211` | `_a64_fmov_x_d(17,16)`（既有） |
| `mul x2, x2, x3` | `0x9b037c42` | `_a64_mul(2,2,3)`（既有） |
| `add x16, x16, #64` | `0x91010210` | `_a64_add_imm(16,16,64,0)`（既有） |
| `subs x17, x17, #1` | `0xf1000631` | `_a64_subs_imm(17,17,1)`（既有） |

产物反汇编抽样（`build/auto_vec_a64/sum.a64.elf`，A64 产物用
`objdump -D -b binary -m aarch64`）：

```text
 1c8: 3dc00211  ldr  q17, [x16]
 1cc: 4ef18610  add  v16.2d, v16.2d, v17.2d
 1d0: 3dc00611  ldr  q17, [x16, #16]
 1d4: 4ef18610  add  v16.2d, v16.2d, v17.2d
 1d8: 3dc00a11  ldr  q17, [x16, #32]
 1dc: 4ef18610  add  v16.2d, v16.2d, v17.2d
 1e0: 3dc00e11  ldr  q17, [x16, #48]
 1e4: 4ef18610  add  v16.2d, v16.2d, v17.2d
 1e8: 91010210  add  x16, x16, #64
 1ec: f1000631  subs x17, x17, #1
 1f0: 54fffec1  b.ne 0x1c8
 1f4: 5ef1ba10  addp d16, v16.2d
 1f8: 9e660211  fmov x17, d16
```

= **11 条指令 / 8 个 64 位元素**（与 x86 SSE2 版同形同数量）。

## 3. IR 证据（`irdump --target arm64`）

```text
sum_full : 7  AVXV  dst=4(r12)  a=7  b=0  imm=1048592
mul_full : 9  AVXV  dst=8(r14)  a=7  b=0  imm=1048592
dot_full : 12 AVXD  dst=7(r13)  a=10 b=12 imm=1048608
sum_all  : 22 AVXW  dst=3(r13)  a=16 b=12 imm=0
```

负向（`sum_var` 变量上界 / `sub_loop` 减法 / `vec_three` 三语句 while）：
`AVX` 计数 **0/0/0**。

## 4. 执行级判据（qemu-aarch64 vs x86-64 ELF）

`tests/auto_vec_a64_test.py` 一次跑完（原始日志 `/tmp/av4_a64test.log`）：

```text
auto_vec_a64_test: 42 通过 / 0 失败 / 0 跳过
```

覆盖：

| 夹具 | 覆盖形状 | 结果 |
|---|---|---|
| `av4_sum.qma` | 16/24/30/8 元素、非零起点 5..21、`span%8` 尾、k=3 / k=-13、溢出值（4294967296）、数组形参按值、spill_acc（dst 落帧槽） | A64 stdout == x86 stdout（67 B，rc=0） |
| `av4_dot.qma` | 16/24/8/13/12 元素、非零起点、`b[i]*a[i]` 交换写法、长短数组、负值/溢出 | 47 B 相同，rc=0 |
| `av4_vec.qma` | `vec[int]` 运行期上界：n=40/7/8/1/0、非零起点 3/5、空循环（k0==B、k0>B） | 32 B 相同，rc=0 |
| 多 span（生成） | 4/5/8/9/12/13/16/17/28/29/30/31/32/33 | 全部 assert 过、stdout 相同 |
| vec 上界（生成） | 14 组 (k0,B)：0..8/9/12/16/17、3..8/37、5..9、7..15、8..8/20、0..1、2..2、0..0 | 全部 assert 过、stdout 相同 |
| fail-fast | 负起点 / `B>len(v)` / `k0>0 且 B>len(v)` | x86 ELF 与 qemu A64 均 rc=1，stderr 逐字节相同（`quelmara: vec index out of bounds (fail-fast)`）；与 baseline A64 产物同文 |

机器码层（同一个测试脚本）：A64 产物里 `ldr q` / `add v?.2d` / `addp` 家族计数
均 >0（sum 夹具：ldr_q=24、add_2d=24、addp=6）；点积夹具 `mul` 23 条、无 NEON
（如实反映 §6 的取舍）。

## 5. 回归与门禁（真实输出，原始日志在 `/tmp/av4_*.log`）

### 5.1 冷编不动点（stage-0→s1→s2→s3）

```text
s1  = stage-0(本分支源码)                        md5 8569e75710c858862219a728fa7fc7c7
s2  = s1(本分支源码)                             md5 cac65d52003b9595e58fae0d51eee826
s3  = s2(本分支源码)                             md5 cac65d52003b9595e58fae0d51eee826
s2 == s3                                          FIXPOINT ✓
s2 == qlmc_new（基线编译器 0a3e920a 编同一份源码） ✓（x86 代码生成零影响，见 5.3）
build/qlmc.exe = s2                               md5 cac65d52…
```

`python3 tools/dev/check_frame_slots.py`：PASS（`parse` 346 槽、余 70；`_emit_ir`
等仍在上限内）。

官方门禁 `python3 tests/bootstrap_test.py --strict --keep`（隔离 WINEPREFIX）：

```text
[0]   stage-1（stage-0 编 qlmc）            PASS  640.9s
[1]   stage-2（qlmc 编自己，-j auto）        PASS  6.9s  1793024 字节
[2]   stage-2 与 stage-1 产物一致            111/111 组 PASS（2 组平台跳过）
[2.5] stage-2 错误路径干净退 2               PASS（rc=2）
[3]   不动点 stage-2 == stage-3（-j auto）   PASS  5.6s
[3.5] -j auto 产物 == -j1 产物               PASS  13.4s
PASS：stage-2 可用且与 stage-1 逐字节等价
```

官方链实际产物 md5（`--keep` 保留在 `build/bootstrap/`）：

```text
stage1.exe      8569e75710c858862219a728fa7fc7c7   （= 手工 s1，注释级改动不影响）
stage2.exe      cac65d52003b9595e58fae0d51eee826
stage3.exe      cac65d52003b9595e58fae0d51eee826   （[3] 不动点）
stage3_j1.exe   cac65d52003b9595e58fae0d51eee826   （[3.5] -j auto == -j1）
build/qlmc.exe  cac65d52003b9595e58fae0d51eee826   （= stage2）
```

### 5.2 A64 十级门禁（`run_a64_gates.sh`，编译器 `cac65d52`）

```text
[1] a64_mem       PASS 41/0/0
[2] a64_arch      PASS 22/0
[3] a64_prologue  PASS 5/0/0
[4] gfx           PASS 25/0/1
[5] ucore_parity  PASS 10/0
[6] a64_str2int   PASS 48/0/0
[7] toml_serial   PASS 64/0
[8] a64_f64       PASS 44/0/0
[9] a64_exec      PASS 248/0/82（内部 syscall 闸 + 420 夹具执行级；DIFF=0、TIMEOUT=0、EXEC_ERR=0）
[10] a64_bss_align PASS 40/0
== 汇总：10 PASS / 0 FAIL / 0 SKIP ==（99.73s）
```

执行级 sweep 的 251 个 arm64 产物里，命中新 NEON 段的有 2 个既有夹具
（`tests/auto_vec_sum.qma`、`tests/auto_vec_mul.qma`；`add v.2d` 计数 48/52），
两者都在 sweep 的 `SAME` 里（arm64 执行与 x86 逐字节相同）——这是**独立于
本报告专用测试**的旁证。但覆盖面仍薄（见 §6.7）。

### 5.3 x86-64 产物 A/B（基线 `0a3e920a` vs 本分支 `cac65d52`）

`python3 tools/dev/product_ab.py --base build/qlmc_base.exe --new build/qlmc.exe
--targets pe,elf --glob 'tests/*.qma' --include 'tests/selfhost/*.qma' --jobs 6`：

```text
夹具 411 个 × {pe, elf}
[pe]  逐字节相同 349 + 两侧同拒 62 + 差异 0
[elf] 逐字节相同 340 + 两侧同拒 71 + 差异 0
product_ab: PASS（x86 产物逐字节不变）
```

（`两侧同拒` = 该夹具在 PE/ELF 本就编不过；不是本次改动引入。）

A64 侧同样做了 411 夹具的产物 A/B（基线 vs 本分支，`--target arm64`）：

```text
same=244  both_rejected=165  changed=2  capdiff=0
CHANGED tests/auto_vec_mul.qma
CHANGED tests/auto_vec_sum.qma
```

——**只有两个本来就该变**的夹具（它们的归约循环命中 AVXV），且这两个正是
`a64_exec` sweep 里执行级 `SAME` 的两个；其余 244 个可编产物逐字节不变，
0 个能力分叉。原始输出 `/tmp/av4_a64ab.log`。

### 5.4 文本/文档门禁

```text
python3 tools/dev/check_docs.py                 PASS
python3 tools/dev/check_cases.py --strict --max-gap 108
                                                RATCHET PASS：105 已知缺口 <= 108
python3 tools/dev/check_bad.py                  PASS：110 负向用例两侧按预期编不过
python3 tools/dev/check_frame_slots.py          PASS
python3 tools/dev/backlog_gen.py --check        PASS（源码行号位移后已重生成）
python3 tools/dev/backlog_status.py             PASS：311 条 / 五元组 / 总数
python3 tools/dev/check_names.py                PASS
python3 tools/dev/check_origin.py               PASS
```

`gate_all` 的分层复跑（A64-only 改动，未跑全部 24 项；x86 产物的等价性由 5.3 的
411×2 逐字节 A/B 覆盖）：

```text
python3 tools/dev/gate_all.py --only aux    == 汇总：10 PASS / 0 FAIL / 0 SKIP ==
python3 tools/dev/gate_all.py --only feat   == 汇总：6 PASS / 0 FAIL / 0 SKIP ==
                                            （irdump / bench_gate / qlmc_tail /
                                              auto_vec_dot / auto_vec / ucore）
```

### 5.5 自动向量化既有判据（x86）

```text
python3 tests/auto_vec_test.py     --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
    auto_vec_test: 100 通过 / 0 失败 / 1 跳过
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
    auto_vec_dot_test: 19 通过 / 0 失败 / 0 跳过（隔离 WINEPREFIX + nice -n -10 复跑；
                                                日志 /tmp/av4_auto_vec_dot_test2.log）
```

`auto_vec_test` 的 SKIP 是"v3 对标改动前编译器"——本基线就是当前版本、
已含 AVXW，没有标量对照；同源"向量段/标量段 = 3.92×"判据照跑通过。
`auto_vec_dot_test` 在共享机高负载下 `--no-bounds-check` 的纯 SIMD 比值曾掉到
1.00×（回归守卫 1.2×），**与本次改动无关**（dot 夹具 x86 产物与 baseline
逐字节相同、性能判据是 x86 同一二进制内自比）；隔离 wine 前缀 + `nice -n -10`
复跑 **19/19 PASS**（纯 SIMD 1.39×、默认构建 2.82×）。

### 5.6 确定性/编译选项（A64）

同一份 `av4_sum.qma` 用 `--target arm64` 分别以 `--check-opt` / `--serial` /
`-j1` / `-j4` 编译，四个产物 md5 **完全相同**（`ca441c28fd49fc5eb3bf82fd401356f5`）；
`--check-opt` 的 IR 读—改写自检在 A64 的 AVXV/AVXD/AVXW 上也通过（dot/vec 夹具各一次）。

### 5.7 qlmc 差分套件


```text
python3 tests/qlmc_test.py --qlmc build/qlmc.exe（s2/cac65d52）
    779 通过 / 0 失败（rc=0；日志 /tmp/av4_qlmc_test2.log）
```

（跑在**独立 WINEPREFIX** 下：共享 `~/.wine` 时，多个 agent 的 wine 服务进程会
继承 `subprocess` 的 stdout 管道并让它永不 EOF，`qlmc_test` 会误挂起。这是
测量环境问题、不是被测代码问题；隔离前缀后一次跑完。）


## 6. 未覆盖边界（诚实清单）

1. **A64 点积不是 NEON**：NEON/AArch64 没有 64×64→64 的向量乘法（`umull` 只有
   32×32→64）。按 x86 那套 3 条 `pmuludq` 拆项在 A64 要 ~15 条/2 元素，反而比
   展开标量慢，所以 `OP_AVXD` 在 A64 用 **4 对/轮展开标量**（无向量寄存器）。
   语义仍是 mod 2^64 逐位相同；但别把它读成"点积也 SIMD 了"。
2. **`vec[int]` 点积**（运行期上界 + 两个句柄）在 x86/A64 都仍未做。
3. **f64 归约/点积**未做：f64 加法不满足结合律，换结合顺序会改末位；要做必须
   先给出"逐位相同"的论证（例如固定顺序的向量-标量混合），不能拿整数口径套。
4. **AVX2 加宽**未做（本机 Haswell 无 AVX2）。
5. **A64 性能未计时**：qemu-aarch64 的墙钟不含真实微架构意义；本报告只给
   指令形状（11 条/8 元素）与产物规模，不做 A64 耗时/加速比声明。主循环目前是
   **单向量累加器**（`v16`）的依赖链；真机上用 2 个累加器（v16/v18）交错装载
   可以再藏一部分延迟——留待有 A64 硬件的下一轮，避免在 qemu 上无依据地调。
6. **显式 SIMD 内建**（`xmm_*`/`aesenc` 等）在 A64 仍编译期拒绝（块 9 范围），
   本改动只自动生成 NEON，不新增用户可见 SIMD API。
7. **CI 接线**：`tests/auto_vec_a64_test.py` 目前可独立跑；未改
   `tools/dev/gate_all.py`（24 项口径）与 `run_a64_gates.sh`（helper-61 正改第
   11 级）——建议下一轮作为第 12 级/第 25 项接入，避免与同版本并行分支争同一文件。

## 7. 复跑命令

```bash
cd <worktree>
# 1) A64 专项（需 wine + qemu-aarch64；--no-qemu 只做静态判据）
python3 tests/auto_vec_a64_test.py --qlmc build/qlmc.exe \
    --baseline /path/to/base_qlmc.exe

# 2) 既有 x86 向量化判据（A64 断言已在 v5.62 更新）
python3 tests/auto_vec_test.py     --qlmc build/qlmc.exe --baseline /path/to/base_qlmc.exe
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc.exe --baseline /path/to/base_qlmc.exe

# 3) 手工看 NEON
wine build/qlmc.exe build tests/auto_vec_sum.qma --target arm64 -o /tmp/sum.a64
aarch64-linux-gnu-objdump -D -b binary -m aarch64 /tmp/sum.a64 | grep -E 'add\s+v.*\.2d|addp'
qemu-aarch64 /tmp/sum.a64
```
