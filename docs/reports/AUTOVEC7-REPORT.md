# AUTOVEC7-REPORT —— 自动向量化 v7：AVXM 扩展（宽度/步长）+ `vec[int]` 点积 / AVX2 加宽

> 目标锚：`goal-ce423fa6`「性能向 C 持平 + 架构自动向量化 + 三端测试」。
> 任务：`task-9`（owner `avxm-vec-int`）；分支 `avxm-vec-int`，基于 master
> `adeb0403`（v5.63.0 发布后并入 scalar2 的合入态）。
> 写域：`bootstrap/qlmc/qlmc.qma`、`tests/`、`tools/dev/opt_diff_fuzz.py`、
> `docs/reports/`。
> 冻结基线：`build/qlmc.exe` md5 `c0a5e94a2eaf8002ba9011ce7a8a2fa8`
> （1,883,648 B，自编自等于自身，即该源码的冷编不动点）；已复制为
> `build/qlmc_base.exe` 供 A/B 使用。环境：Linux x86_64 / Xeon D-1581 /
> wine-10.0 / qemu-aarch64 / gcc 15.2.0。

## 0. 方案（先写方案再改，R2）

### 0.1 现状核实（读代码 + 跑基线，不是猜）

| 事实 | 证据 |
|---|---|
| `OP_AVXM` 只认 `mem_store64(dst,k,mem_load64(src,k))` 的两语句循环，元素宽度 8 字节、步长 1、16B 块 | `_avxm_match` / `_emit_avxm`（qlmc.qma L17985/L26806） |
| `OP_AVXV/AVXD` 只认**字面量界**的定长 `[N]int` 数组（归约/点积），`OP_AVXW` 只认 `vec[int]` 的运行期上界**加法归约** | `_avx_match` / `_avxd_match` / `_avxw_match` |
| `vec[int]` 点积（运行期上界 + 两个句柄）**没有任何形状** | `_avxw_match` 的 RHS 只接受 `acc + v.get(k)`；AUTOVEC3-REPORT §未覆盖 |
| 没有 `--no-avxm` / `--no-avxv` 开关 | `_scan_cli_flags` 只到 `--no-licm` / `--no-scalar2`（bit 25 已被 scalar2 占用） |
| 机器有 AVX2（24 逻辑核全部 `avx2`），但产物里没有任何 VEX/256 位路径 | `/proc/cpuinfo`；`grep -c "avx2"` = 24 |
| 语言层没有 `mem_store16` / `mem_store32`（`mem_load16/32` 也只有 32） | `_lower_builtin` 的 arity 表；stage-0 与 qlmc 都报"未定义函数 mem_store16" |

### 0.2 交付物与判据矩阵

| # | 交付物 | 判据（可复跑） | 前置 |
|---|---|---|---|
| A | **AVXM 扩展**：8 位元素连续拷贝（`mem_load8/mem_store8`）、stride=2/4 拷贝（`k=k+2/4`）、非零起点 + 标量尾、运行期守卫（负起点/空循环/大数闸/地址闸/区间重叠=别名/自拷贝 → 交回标量） | 正/负夹具逐元素对拍标量参照；`irdump` 命中 `AVXM`；未命中形状产物与基线逐字节相同 | 开关先落地 |
| B | **`vec[int]` 点积** `while k < B { acc = acc + a.get(k)*b.get(k)  k = k+1 }`（运行期上界 + 两个句柄；语义 mod 2^64） | `OP_AVXDP`（新 opcode 98）；`irdump` 命中；b59 形状夹具对拍；`B > len(a)` 时 `.get` 越界 fail-fast 与标量逐字节同 rc/stdout | A 的守卫框架复用 |
| C | **AVX2 加宽**：`OP_AVXW` 与 `OP_AVXDP` 的 256 位主循环（`vpaddq`/`vpmuludq`），**运行期 CPUID+XGETBV 探测**（leaf7 EBX[5] + OSXSAVE + XCR0[2:1]），不满足回退 SSE2；`vzeroupper` 收尾；`--no-avx2` 关闭时产物与基线逐字节相同 | b61/b48/b52 两趟交替 A/B（min-of-5）；`qemu-x86_64 -cpu core2duo`（无 AVX2）下 stdout 与原生逐字节相同；`objdump` 确认 VEX 编码 | B 落地 |
| D | **f64 归约/点积**：逐位等价（含结合律顺序）论证 | **显式拒绝**：f64 加法不满足结合律，向量分块求和改变结合顺序 → 结果可能不同位；`qma` 无 fast-math 语义，不做。写进报告 §6 | — |
| E | 负向夹具 `tests/auto_vec_ext_neg.qma`：别名、stride 不连续、运行期越界 fail-fast、XMM 寄存器保存恢复 | `irmatch`（无 AVXM/AVXDP）+ 产物与基线逐字节相同 + 三端 stdout/rc 相同 | A–C |
| F | `opt_diff_fuzz` 新形状/覆盖率列（`AVXM32`、`AVXDP`） | `python3 tools/dev/opt_diff_fuzz.py --only ...` 0 semantic 分叉、coverage 表出现两列 | A–C |
| G | 本报告 | `check_docs` PASS；数字全部来自实跑 | 全部 |

### 0.3 设计定案（为什么这么做）

1. **开关位**：`--no-avxm` = `SW_TARGET` bit 26、`--no-avxv` = bit 27、
   `--no-avx2` = bit 28（bit 25 已被 scalar2 的 `--no-scalar2` 占用）。
   与 `--no-avxf` / `--no-unroll` 同一手法：只在编译期读、不进产物；
   关闭时**整族**不产生：`--no-avxm` 关 AVXM（旧 8B 连续 + 新 8 位/stride），
   `--no-avxv` 关 AVXV/AVXD/AVXW/AVXDP（含 AVX2 分支），`--no-avx2` 只关
   256 位分支（其余不变）。三者默认全开。
2. **AVXM 扩展不新增 opcode**：`OP_AVXM` 的语义已经是"拷 `blocks*16` 字节"，
   与元素宽度无关；8 位元素只要把 `blocks = cnt >> 4`、`k += blocks*16`，
   发射器一行不改。stride 模式用 `imm` 第 62 位 + 第 61..60 位（D=2/4）
   选择专门的 movq/movhps 4 元素 gather/scatter 循环，仍复用同一条 opcode
   （dst=目的首字节地址、a=源首字节地址、b=块数）。这样 DCE/寄存器分配/
   IR 校验的既有 AVXM 判据全部自动生效，风险面最小。
3. **AVXDP 是新 opcode（98）**：`dst=累加器 vreg`、`a/b=两路首字节地址`、
   `b` 槽是第二路地址；块数 vreg 打包在 `imm >> 12`（低 12 位是帧槽 buf），
   走既有 `_op_imm_vreg` 机制（与 AVXF 的 `ba` 同一条纪律，DCE/LICM/分配器
   都能看见这次读）。
   - **别名论证**：形状体内只有一条累加赋值 + 一条 `k=k+1`，两路都是
     **只读**。`a==b`（自点积）或两段数据区重叠在"只读 × 只读"下没有可观察
     差异（向量段与标量尾读的是同一批元素）；因此不需要运行期别名守卫，
     需要的是**长度守卫**（两路各自 `len - k` 取 min）与越界语义保持。
   - **mod 2^64**：`paddq`/`pmuludq` 分解与标量 `imul`/`add` 同为模 2^64
     运算，逐位相同（沿用 `OP_AVXD` 的 3×`pmuludq` 论证，AUTOVEC2 §4）。
4. **AVX2 不新增 IR/运行库例程**：CPUID+XGETBV 探测**内联在发射器里**
   （`push rbx` … `pop rbx`），只用 RCX/RDX/RAX + 被保存的 RBX，不污染
   vreg 分配，也不新增 `RT_*` 例程（A64 后端因此完全不用动）。执行在
   "每次进入向量段"一次，块数越大摊得越薄；`--no-avx2` 时一条字节都不发。
   - `YMM4/5` 进段保存 32B、出段恢复 32B；用 `vzeroupper` 收尾再回到
     legacy SSE，避免 AVX-SSE 过渡惩罚；用户的 `xmm_load(4/5)` 低 128 位
     原样还回（与既有 SSE2 路径的可观察契约一致）。
5. **16/32 位元素连续拷贝**：语言层**不可表达** —— `mem_store16` /
   `mem_store32` 不存在（stage-0 与 qlmc 都报未定义函数，`mem_load16` 也没
   实装）。因此本轮只落地 8 位与 64 位；发射器已按 `blocks*16` 字节参数化，
   等窄宽度 store 内建（需要同改 stage-0 + 三端后端）落地即可接。**如实
   登记，不假装覆盖**。
6. **f64**：拒绝（理由见 D）。不做"近似"；`fadd` 的结合顺序改变会在
   末位产生差异，违反本项目"逐位等价"的判据。

### 0.4 验证顺序（每子步 commit）

1. 方案（本文件）→ commit
2. 开关（bit 26/27/28 + CLI + 门禁）→ 自举 `q2==q3`、`--no-*` 产物同一性 → commit
3. AVX2 `OP_AVXW` 加宽（CPUID 探测 + SSE2 回退）→ b61/b48/b52 A/B、byte-ident
   `--no-avx2` → commit
4. `OP_AVXDP`（SSE2 主循环 + AVX2 分支）→ 夹具 + b59 形状 A/B → commit
5. AVXM 扩展（8 位 + stride）→ 夹具 + 同一性 → commit
6. 夹具 + `qlmc_test`/`irdump` 注册 + `opt_diff_fuzz` 两列 → commit
7. 报告填实测 + 76 项全表回归 + 三端 + 门禁 → commit

> 以下各节在实现/实测后填数；数字一律来自实跑日志，不手写。
