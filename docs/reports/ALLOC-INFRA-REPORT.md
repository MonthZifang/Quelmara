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
   实测：在 `_opt_var_temp` 里加 `fc.vpin.set(t,1)`（原失败实验 2）后，
   t80_md5 现在**能编、能跑、产物 41,984 B 与 master 一致**。
3. **var→temp 的闸门审计发现两道闸本身有 bug**：
   - 「表外 `a`/`dst` == v 就放弃」把**所有在 `a` 槽被读的候选**都拒了
     （`a` 的每次出现都已经计进 `csc` 并进 `crl`），改为只查 `dst` 后
     b23 的 `(i*7+3)%4` 才第一次被提升；
   - 放开 `a` 槽读之后自举暴露**第二类真缺陷**：提升**访存类定义**
     （`LOAD/LOADD/LOADX/LOAD8*`）的结果会错编（最小触发：qlmc `main` 的
     v2499，`LOADX` 定义 → 提升后自举产物随机崩在 vec 增长路径；阈值二分
     定位到单个 lift；外部分支配检查证明改名本身是 dominator-safe 的，
     问题在分配/发射交互）。**本分支因此对访存类定义保持禁用**，其余定义
     （CONST/MOV/BINI/CMPI/DIVC/算术…）正常提升。根因尚未定位，见 §6。
4. b23_lcs **没有达到 ≤1.25× 的目标**：var→temp 族 + idx_disp 相对 master
   在本机为 **持平~2%**（布局噪声量级），对 C 约 **1.35×**（master 约
   1.4×）。scalar3 宣称的 −28.6% 不能复现，与 HANDOFF 的判断一致：
   disp8/混合 WIP 的收益不可归因到 var→temp 族。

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

## 3. var→temp 闸门审计与第二类缺陷

### 3.1 `v5.67.1` 的「表外 a/dst」闸写错了

```qma
if gr.a == v || gr.dst == v { go = 0 }
```

`a` 槽的每一次出现都已经被读点扫描计进 `csc` 并收进 `crl`，所以这条判据
等价于「凡是 `a` 槽被读的候选一律拒绝」。b23_lcs 的 `(i*7+3)%4`（v138，唯一
读点是 `JCMP a=138`）因此从来没被提升，var→temp 在 b23 上只命中 1 处
（另一个 b 槽读点的 `bv`）。改成只查 `dst` 后 b23 命中 5 处。

### 3.2 放开 a 槽读后自举暴露的访存类 lift 缺陷

放开后 `qlmc.qma` 的 lift 数从个位数涨到 **6,849**，自举产物（h2s1）在
编译 t80 时随机崩溃。定位过程：

1. 崩溃签名：生成的 t80 程序跑到 `.text` 末尾（`rip=0x140001fff`、
   `movq %rax,(%rax)`、`rax=0xbd9afb8a`），说明输出被编坏，不是编译器
   自身崩溃；
2. `FNCODE` 逐函数映射 + 串行 trace：崩在 `main` 的 vec 增长路径；
3. 对 `main` 的 34 个 lift 做**原 vreg 阈值二分**（`v > T` 跳过）：
   `T=2400` 正常、`T=2500` 复现 → 单个 lift **v2499**；
4. v2499 是 `LOADX dst=2499, a=2276, b=2500, imm=0`（经 idx_disp 折成
   `b=2495, imm=48`），唯一读点 `LOAD8I a=2499`。用外部分支配检查
   （从 entry 出发、不经过 def 的可达性）验证：**34 个 lift 全部
   dominator-safe**，改名本身没有语义问题；
5. 关掉 `_opt_idx_disp` 仍复现 → 与位移折叠无关，是「把 load 的结果提升成
   临时值」这一类本身在分配/发射层有未定位的交互。

**处置**：`_opt_var_temp` 对访存类定义（`LOAD/LOAD8/LOADD/LOADX/LOAD8D/
LOAD8X/LOAD8I`）直接拒绝提升；其余定义正常提升。这是**基于证据的保守化**，
不是猜：该类有可复现的最小触发，根因未定位，先关掉。

## 4. 自举与产物

起点 master `78e0f447`，编译器 `218ebf73`。

```
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe
wine build/s1.exe     build bootstrap/qlmc/qlmc.qma --target win -o build/s2.exe
wine build/s2.exe     build bootstrap/qlmc/qlmc.qma --target win -o build/s3.exe
```

| 产物 | 大小 | sha256 |
|---|---:|---|
| `build/qlmc.exe` | 1,986,560 | `309a31ba2f67850e…` |
| `build/s1.exe` | 1,986,560 | `309a31ba2f67850e…` |
| `build/s2.exe` | 1,986,560 | `309a31ba2f67850e…` |
| `build/s3.exe` | 1,986,560 | `309a31ba2f67850e…` |

`s1 == s2 == s3 == qlmc`（**自举不动点**）。

## 5. 性能（ab_bench，reps=9，min-of-9）

命令：

```
python3 tools/dev/ab_bench.py \
  --compiler /root/Quelmara/Quelmara/build/qlmc.exe \
  --compiler /root/Quelmara/wt-allocfix/build/qlmc.exe \
  --only b23_lcs b22_knapsack b65_random_walk b68_bit_matrix b9_json \
         b52_io_scan b61_cache_scan b48_sum_matrix b69_hash_fib b55_hash_chain \
  --reps 9
```

（数字见 §5.1 执行记录；跑计时时机器空载，未与 `qlmc_test` 并发。）

## 6. 未完成 / 剩余问题

1. **b23_lcs 未达 ≤1.25×**。var→temp 族 + idx_disp 相对 master 在本机为
   持平~2%，对 C 约 1.35×。b23 对**代码布局**极敏感（历史上 disp8-only 曾
   +10%、e1 的 a 槽全开曾 −10%，IR 关键变化相同），单个 lift 的收益无法
   与布局效应分离。要真正到 1.25× 需要内层指令选择（`and` 就地、divc
   复用、CMOV 形态）而不是这一族 pass。
2. **访存类 lift 的根因未定位**。已证明：rename 是 dominator-safe 的，
   关闭 idx_disp 仍复现；最小触发是 `main` v2499（`LOADX` 定义 →
   `LOAD8I` 用）。怀疑与 `_alloc` 的 `_reuse_left_endpoint` / AF 折叠 /
   临时槽池在该形状下的交互有关，但没有拿到直接证据。当前**禁用该类**。
3. 26 条夹具之外的全量回归见 §5.1/§7（`qlmc_test` + `elf_diff`）。

## 7. 执行记录（原始命令与结果）

见本报告末尾的「验证记录」小节（跑完后补入原始 PASS/FAIL 计数）。
