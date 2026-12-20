# 分配器基础设施 / var→temp 落地报告（task-43）

日期：2026-12-20
分支：`allocfix`（worktree `/root/Quelmara/wt-allocfix`，起点 master `78e0f447` / v5.67.0）
性质：**实验分支，不合并、不推送、不改 VERSION/RELEASE/CHANGELOG/06-status**

## 0. 结论（先看这段）

1. **26 条 crypto/hash 夹具的真因不是分配器，也不是 var→temp 的读点表**，而是
   `_opt_idx_disp` 把 `idx = x ± K` 折进访存位移后，**6 个 SIB 索引形态的发射器
   把 disp32 硬编码成 0** —— 位移写进了 `imm`，编码时被丢掉。t80_md5 的
   `md5_load_block` 因此每个字节都错位（`assert failed: empty`），t71_rsa 同病。
   修好发射器后 26/26 全部恢复，且 `t80_md5` / `t71_rsa` 的 PE + ELF stdout
   与 master 编译器产物逐字节一致。
2. **`_opt` 之后新造的 vreg 分配器本来就管**（`_temp_start_order` 扫的是
   `_alloc` 入口的 `len(fc.vloc)`，新 vreg 有 `vstart/vend` 就会被分配）。
   之前「`fc.vpin.set(t,1)` → 值 N 未分配位置」是**另一个缺口**：pin 发生在
   `_alloc` 之前，但分配器只给 `vpin==0` 的未定位 vreg 找位置，`vpin==1` 的
   被当成「变量，`_new_var_pre` 已分配过」直接跳过 → `vloc` 永远 0。
   本分支加了 `_alloc_late_pins`：入口给所有 `vpin==1 && vloc==0` 的 vreg
   按 `_new_var_pre` 同一套规则补位置（标量→空变量寄存器/帧槽、f64→
   XMM6-15/帧槽、聚合→连续帧槽）；变量寄存器是 callee-saved，`_emit_fn`
   从 `vloc` 推保存列表，所以「被正确保存」自动成立。
   实测：在 `_opt_var_temp` 里加 `fc.vpin.set(t,1)`（WIP 失败实验 2）后，
   t80_md5 现在**能编、能跑、产物 41,984 B 与 master 一致**。
3. **var→temp 的读点闸门尝试放开失败，保留保守闸**。`v5.67.1` 的判据是
   「`crl` 之外任何 `a`/`dst` == v 都放弃」，它把**所有在 `a` 槽被读的候选**
   都拒掉了（`a` 的每次出现本来就已经计进 `csc`/`crl`），理论上可以放行
   —— 但放开后拿到**两处独立反证**：
   - `t63_inflate` 静默错值：`vec index out of bounds`（stage-0 `ok`）；
   - `qlmc` 自举产物随机崩（阈值二分定位到 `main` 的 v2499，`LOADX` 定义 →
     `LOAD8I` 用；外部分支配检查证明 34 个 lift 全部 dominator-safe）。

   两处都指向「`a` 槽读的 lift 在分配/发射层有未定位的交互」，不是 rename
   本身错。**因此保留保守闸**，并额外**禁止提升访存类定义**
   （`LOAD/LOAD8/LOADD/LOADX/LOAD8D/LOAD8X/LOAD8I`）——该类有可复现的
   最小触发（v2499），根因未定位，先关掉。
4. b23_lcs **没有达到 ≤1.25× 的目标**：本分支相对 master 为 **0.913**
   （−8.7%），对 C **1.431×**（master 同轮约 1.57×）。scalar3 宣称的 −28.6%
   不能复现，与 HANDOFF 的判断一致：disp8/混合 WIP 的收益不可归因到
   var→temp 族。

## 1. 缺陷 1：`_opt_idx_disp` 的位移被发射器丢弃（26 条夹具的真因）

### 1.1 复现与 IR 证据

`tests/t80_md5.qma`，master 编译器 vs vartemp 编译器，`irdump md5_load_block`：

```
master:  17  BINI   dst=12(r8)  a=14  b=3(ADD)  imm=1
         19  LOAD8I dst=11(r15) a=1   b=12      imm=0
vartemp: 17  NOP
         19  LOAD8I dst=11(r15) a=1   b=14      imm=1
```

`_opt_idx_disp` 的语义是 `LOAD8I [a + b*stride + imm]`，`stride=1`，所以
`imm=1` 是**必须真的编码**的位移。但 `OP_LOAD8I` 的发射器：

```qma
_modrm_sibidx(code, 2, d, base, idx, 0)
_w32(code, 0)          // ← 永远 0，ins.imm 被丢掉
```

同一形状的 6 个发射点全是硬编码 0：

| 发射点 | IR |
|---|---|
| `_emit_ir_case_loadd` 索引分支 | `LOADX` / `LOAD8X` |
| `_emit_ir_case_stored` 索引分支 | `STOREX` / `STORE8X` |
| `OP_LOAD8I` | `LOAD8I` |
| `OP_STORE8I` | `STORE8I` |
| `_emit_af_mul`（`imul d,[base+idx*8]` 折叠） | `LOADX` 被 MUL 吸收 |
| `_emit_af_memadd`（`add [base+idx*8],x` 折叠） | `LOADX/STOREX` 链 |

`md5_load_block` 读的是 `b[i*4 + 1..3]`，位移被丢弃后读到 `b[i*4]`，
MD5 全错。

### 1.2 修法

- 6 个发射点：`_w32(code, ins.imm)`（master 的 IR 里这些 `imm` 恒 0，
  未参与 `_opt_idx_disp` 的程序**产物逐字节不变**）。
- `_imul_rmx` / `_alu_memx` 增加 `disp` 参数，AF 折叠时传 `ld.imm`，
  否则折叠会把位移再吞一次。
- `_af_load_kind` 的 MEMADD 形态：load/store 的 `imm` 必须相等
  （以前两者恒 0，只比 vreg）。

### 1.3 验证

| 判据 | 结果 |
|---|---|
| t80_md5 PE stdout vs master | 逐字节一致（`ok t80_md5`） |
| t71_rsa PE stdout vs master | 逐字节一致（`ok t71_rsa`） |
| t80_md5 / t71_rsa ELF stdout vs master | 逐字节一致 |
| 26 条失败夹具（`VARTEMP-FAILURES.log`）PE | **26/26 PASS**（stage-0 对拍） |
| 同上 ELF（master vs 本编译器） | **26/26 一致**（thread_elf = `s67_thread_elf.qma`） |

## 2. 缺陷 2：`_opt` 后 pin 的 vreg 没有位置（`_alloc_late_pins`）

### 2.1 机制

`_alloc` 只处理 `vpin == 0 && vloc == 0` 的 vreg（`_temp_start_order` 与主
循环都有这个条件）。`_new_var_pre` 建的变量在 lowering 期就拿到位置，所以
正常程序不会出现 `vpin==1 && vloc==0`。但优化 pass 在 `_alloc` **之前**跑，
如果它 `_vnew` 之后 `vpin.set(t,1)`，分配器会认为「这是个变量，位置已经有了」
→ 发射期 `vloc=0` → `qlmc: 内部错误：值 N 未分配位置`（WIP 实验 2 的现象）。

### 2.2 修法

`_alloc` 入口（`_rebuild_temp_ends` 之后、`_alloc_vars` 之前）调用
`_alloc_late_pins`，规则与 `_new_var_pre` 完全一致：

- 聚合 / vec / map 句柄：`_st_units` + `_ty_size/8` 连续槽；
- f64：`XMM_VAR0 + C_NXF`（XMM6-15），用满落帧槽；
- 标量：扫 `vloc` 找空着的变量寄存器（RBX/R12-R15；ELF 只 5 个），
  全占满落帧槽。

变量寄存器是 callee-saved，`_emit_fn` 从 `vloc` 推 `used` 并 push/pop，
所以「被序言保存」不需要第二套簿记。**既有程序零影响**：正常编译一次都
不会命中这条路径。

### 2.3 验证

把 WIP 的失败实验原样重放（在 `_opt_var_temp` 里 `fc.vpin.set(t, 1)`）：

| 版本 | 结果 |
|---|---|
| 修前（WIP 实验 2） | `qlmc: 内部错误：值 138 未分配位置` |
| 修后（`/tmp/af/pin.qma`，master 编） | t80_md5 编译 rc=0、运行 `ok t80_md5`、产物 **41,984 B**（与 master 一致） |

## 3. var→temp 闸门审计：两次尝试与处置

### 3.1 `v5.67.1` 的「表外 a/dst」闸

```qma
if gr.a == v || gr.dst == v { go = 0 }
```

`a` 槽的每一次出现都已经被读点扫描计进 `csc` 并收进 `crl`，所以这条判据
等价于「凡是 `a` 槽被读的候选一律拒绝」。b23_lcs 的 `(i*7+3)%4`（v138，唯一
读点是 `JCMP a=138`）因此从来没被提升；var→temp 在 b23 上只命中 b 槽读点的
`bv`。

### 3.2 放开 a 槽后的两处独立反证

把闸门改成只查 `dst` 后，`qlmc.qma` 的 lift 数从个位数涨到 **6,849**，
拿到两处失败：

**反证 1：`t63_inflate` 静默错值。**
`tests/qlmc_test.py` 全量跑出「888 项通过 / 1 项失败」：t63 的 qlmc 产物运行时
`quelmara: vec index out of bounds`（stage-0 `ok t63_inflate`）。
控制实验：

| 编译器 | 配置 | t63 |
|---|---|---|
| master `218ebf73` | 无 var_temp | ok |
| `c2`（idx_disp 修好、保守闸） | a 槽禁止 | ok |
| `e1`（a 槽放行、访存类允许） | a 槽放行 | **OOB** |
| 本轮最终（a 槽放行、访存类禁止） | a 槽放行 | **OOB** |

⇒ 与访存类定义无关，就是 **a 槽读的 lift** 这一类。

**反证 2：自举随机崩。**
放开 a 槽后 qlmc 自举产物（h2s1）在编译 t80 时随机崩溃，签名是生成的 t80
跑到 `.text` 末尾（`rip=0x140001fff`、`movq %rax,(%rax)`）。定位：

1. `FNCODE` 逐函数映射 + 串行 trace：崩在 `main` 的 vec 增长路径；
2. 对 `main` 的 34 个 lift 做**原 vreg 阈值二分**（`v > T` 跳过）：
   `T=2400` 正常、`T=2500` 复现 → 单个 lift **v2499**；
3. v2499 是 `LOADX dst=2499, a=2276, b=2500, imm=0`（经 idx_disp 折成
   `b=2495, imm=48`），唯一读点 `LOAD8I a=2499`；
4. 用外部分支配检查（从 entry 出发、不经过 def 的可达性）验证：34 个 lift
   **全部 dominator-safe**；关掉 `_opt_idx_disp` 仍复现（n1 实验）。

⇒ rename 本身没有语义问题，问题在「把 `a` 槽读的值提升成临时值」后的
**分配/发射交互**，根因未定位。

### 3.3 处置

1. **保守闸保留**：`a`/`dst` 表外出现即拒绝（`v5.67.1` 原判据）。
2. **额外禁止访存类定义**：`LOAD/LOAD8/LOADD/LOADX/LOAD8D/LOAD8X/LOAD8I`
   的结果不提升 —— 该类有可复现的最小触发（v2499），而且是唯一被证据
   点名的一类。其余定义（CONST/MOV/BINI/CMPI/DIVC/算术…）照旧提升。
3. 最终配置是 `c2` 能力的**严格子集**（少一类 lift），所以不会引入新的
   变换；`c2` 已通过 26 夹具与 t63。

## 4. 自举与产物

起点 master `78e0f447`，编译器 `218ebf73`。

```
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe
wine build/s1.exe     build bootstrap/qlmc/qlmc.qma --target win -o build/s2.exe
wine build/s2.exe     build bootstrap/qlmc/qlmc.qma --target win -o build/s3.exe
```

| 产物 | 大小 | sha256 |
|---|---:|---|
| `build/qlmc.exe` | 1,996,800 | `a88971a91ceb7fee…` |
| `build/s1.exe` | 1,996,800 | `a88971a91ceb7fee…` |
| `build/s2.exe` | 1,996,800 | `a88971a91ceb7fee…` |
| `build/s3.exe` | 1,996,800 | `a88971a91ceb7fee…` |

`s1 == s2 == s3 == qlmc`（**自举不动点**）。

## 5. 全量回归

| 判据 | 命令 | 结果 |
|---|---|---|
| PE/差分 889 项 | `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **889 通过 / 0 失败** |
| ELF 差分 | `python3 tests/elf_diff.py` | **351 通过 / 4 SKIP / 0 KNOWN-RED / 0 失败（355/355）** |
| 26 条失败夹具 | `/tmp/af/run26.py build/qlmc.exe both` | **PE 26/26 + ELF 26/26** |
| t80/t71 | 手工 + ELF | stdout 与 master 逐字节一致 |

## 6. 性能（ab_bench，reps=9，min-of-9）

命令：

```
python3 tools/dev/ab_bench.py \
  --compiler /root/Quelmara/Quelmara/build/qlmc.exe \
  --compiler /root/Quelmara/wt-allocfix/build/qlmc.exe \
  --only b23_lcs b22_knapsack b65_random_walk b68_bit_matrix b9_json \
         b52_io_scan b61_cache_scan b48_sum_matrix b69_hash_fib b55_hash_chain \
  --reps 9
```

实测（reps=9，min-of-9，机器空载、未与 `qlmc_test` 并发）：

| bench | master (ms) | 本分支 (ms) | B/A |
|---|---:|---:|---:|
| b9_json | 13.39 | 13.48 | 1.007 |
| b22_knapsack | 0.75 | 0.74 | 0.987 |
| **b23_lcs** | 5.34 | 4.88 | **0.913** |
| b48_sum_matrix | 0.09 | 0.09 | 0.994 |
| b52_io_scan | 0.39 | 0.39 | 1.001 |
| b55_hash_chain | 0.70 | 0.72 | 1.028 |
| b61_cache_scan | 3.24 | 3.21 | 0.990 |
| b65_random_walk | 5.81 | 5.73 | 0.987 |
| **b68_bit_matrix** | 0.54 | 0.51 | **0.939** |
| b69_hash_fib | 3.28 | 3.31 | 1.011 |

- 几何平均 **B/A = 0.9851**（−1.5%）；
- 回退 >5%：**0 个**；改进 >5%：b23（−8.7%）、b68（−6.1%）；其余 ±5% 内；
- b23 对 C：本分支 **1.431×**，master 同轮 **≈1.57×**（`--c`，reps=11）。

## 7. 未完成 / 剩余问题

1. **b23_lcs 未达 ≤1.25×**。var→temp 族 + idx_disp 相对 master 在本机为
   持平~2%，对 C 约 1.35×。b23 对**代码布局**极敏感（历史上 disp8-only 曾
   +10%、a 槽全开曾 −10%，IR 关键变化相同），单个 lift 的收益无法与布局
   效应分离。要真正到 1.25× 需要内层指令选择（`and` 就地、divc 复用、
   CMOV 形态），不是这一族 pass。
2. **a 槽读 lift 的根因未定位**。已证明：rename 是 dominator-safe 的，
   关闭 idx_disp 仍复现；两个独立现象（t63 OOB、main v2499）都指向分配/
   发射层。当前**保守闸 + 禁用访存类定义**。下一步建议：对 `t63_inflate`
   做函数级 lift 二分（同 main 的阈值法），拿到最小 IR 后对照
   `_reuse_left_endpoint` / 临时槽池 / AF 折叠三条路径。
3. 全量 `qlmc_test` 与 `elf_diff` 已在**最终配置**上跑完：889/0 与
   355/355（见 §5）。先前那次 888/1 是 a 槽放行配置，t63 复现后已回退，
   不是本配置的遗留红。

## 8. 验证记录（原始命令与结果）

| 时间 | 命令 | 结果 |
|---|---|---|
| 2026-12-20 | `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | 889 通过 / 0 失败 |
| 2026-12-20 | `python3 tests/elf_diff.py` | 351 通过 / 4 SKIP / 0 KNOWN-RED / 0 失败（355/355） |
| 2026-12-20 | `python3 /tmp/af/run26.py build/qlmc.exe both` | PE 26/26 + ELF 26/26 |
| 2026-12-20 | 自举 qlmc→s1→s2→s3 | `a88971a9…` × 4（1,996,800 B） |
| 2026-12-20 | `ab_bench`（10 项，reps=9） | 几何 0.9851，b23 0.913，无 >5% 回退 |
| 2026-12-20 | `check_docs` / `check_cases --strict --max-gap 108` / `backlog_gen --check` | 全 PASS |
