# V560-FEATURE-GATES-VERIFY —— v5.60 合入态专项特性门禁独立复跑

- 任务：task-87（helper-goal-418dd742-34）；目标锚 goal-418dd742「所有改动合入 master 并通过
  check_docs / check_cases / qlmc_test / 自举不动点与性能回归门禁」「架构自动向量化」「三端完整测试」。
- 复核对象：master **HEAD `32a10a24`**（VERSION 5.60.0）。复核期间 HEAD 已越过发布提交，
  但 `git diff 54ef700..HEAD -- bootstrap std tests bench tools` 为**空**；`d655f0f..HEAD`
  对代码的唯一改动是 `tools/stage0/qlm_cli.py` 的版本常量 `5.59.0 → 5.60.0`（发布提交
  `6af19fd`），**编译器/标准库/测试/基准零代码变化**。因此本次结论对 §1 的代码承载提交
  `d655f0f` 与当前 HEAD 同样成立。
- 性质：**只读复跑 + 归因诊断**。唯一交付物是本文档；未改编译器 / std / tests / bench /
  门禁脚本 / VERSION。诊断用的一次性编译器变体（见 §3.2）只落在 `/tmp`，不入库。
- 工作树：`/root/Quelmara/wt-featgate`（分支 `featgate`，基于 `32a10a2`；只新增本文档）。
  所有实测在主树 `/root/Quelmara/Quelmara` 执行，原始日志在 `/tmp/featgate/logs/`。

## 0. 结论（先看这里）

本次补的是 `gate_all` **18 项不覆盖**的优化特性专项判据（autovec v1/v2/v3、尾递归、
统一核心、IR 抓取工具、性能门禁自测）。**六套件全部通过**：

| # | 套件 | 结果 | 计数 | 耗时 |
|---|---|---|---|---|
| 1 | `tests/irdump_test.py` | **通过** | 8 通过 / 0 失败 | 1.35 s |
| 2 | `tests/bench_gate_test.py` | **通过** | 12 通过 / 0 失败 | 11.75 s |
| 3 | `tests/test_qlmc_tail.py` | **通过** | 6 项断言全过（含百万深递归、b58 IR 无自 CALL；stage0 RET0 按设计跳过） | 14.81 s |
| 4 | `tests/auto_vec_dot_test.py`（无 baseline） | **通过** | 14 通过 / 0 失败 / 1 跳过（3 条 A/B 项因未给 baseline 跳过） | 2.92 s |
| 5 | `tests/auto_vec_test.py`（无 baseline） | **通过** | 82 通过 / 0 失败 / 5 跳过（5 条 A/B 项因未给 baseline 跳过） | 15.73 s |
| 6 | `tests/unified_core_test.py` | **通过** | 20 组合全部通过（elf/win × 默认/`--serial` × 5 夹具，`0/20 failed`） | 3.68 s |

六套合计约 **50 秒**，全部可在本机（wine + qemu 齐备）一条命令复跑（§7）。

补充：给出历史基线 `build/qlmc_base.exe`（md5 `7ab13158`，源码 = `f00a341`，即
AUTOVEC2/3 报告当时的"改动前"编译器）后，`auto_vec_test` 为 **95 通过 / 5 失败**、
`auto_vec_dot_test` 为 **17 通过 / 2 失败**。这 7 条失败**全部是陈旧基线假红**
（§3 用"同版本禁用 autovec 编译器"逐字节控制实验证明：默认产物与禁用 autovec 的产物
完全相同，autovec 在非匹配形状与 A64 上零痕迹；字节差异来自 v5.59/v5.60 的**非 autovec**
优化与已登记的 A64 死字节清理），不是 v5.60 的回归。

**总结论：v5.60 合入态下，自动向量化（v1 归约 / v2 点积 / v3 `vec[int]` 运行期上界）、
尾递归改写、统一核心、IR 工具与性能门禁自测的专项判据全部成立，行为/机器码/性能/
PE 路径/`--check-opt` 均无红；跨版本基线字节 A/B 的失败已逐条归因为历史基线错配。**

## 1. 环境与编译器指纹

| 项 | 值 |
|---|---|
| HEAD | `32a10a24ff0be8c4d754371acf5ca8ff0a111a28`（merge mhverify；VERSION 5.60.0） |
| 代码承载提交 | `d655f0fa687c…`（v5.60.0 前最后代码提交；v5.60 全部 codegen 改动在其前） |
| 被测编译器 | 主树 `build/qlmc.exe`，md5 **`3d4f1fbacf745ba3d775f6f5e5e741c8`**，sha256 `0414e00e6365…f543f7`，1,777,664 B，mtime `2026-12-15T18:01:32Z` |
| 不动点 | 该 md5 即官方冷编链 `s2 == s3` 的产物（独立复核见 `docs/reports/MASTER-HEAD-VERIFY.md` §1，本任务不重复冷编） |
| 历史基线编译器 | 主树 `build/qlmc_base.exe`，md5 `7ab13158f1b851f4b96c5270d6266f86`，1,562,624 B（源码 `f00a341`，AUTOVEC2/3 的 A/B 基线） |
| v5.59 官方基线 | `/root/Quelmara/wt-storesel/build/qlmc.exe`，md5 `94e85119fc166f2665741d65f3761897`，1,747,456 B |
| 机器 / 工具链 | 共享开发机；loadavg 3.3–5.4（复跑期间另有 2 个 `qlmc_test` 与 1 个性能任务并发）；wine、python3 3.14.4、qemu-aarch64、strace 均可用 |
| 环境变量 | `WINEDEBUG=-all`、`XDG_RUNTIME_DIR=/tmp/featgate/xdg`（仅消 wine 噪声，不影响产物字节） |

## 2. 六套件实测（真实输出节选）

命令统一为 `cd /root/Quelmara/Quelmara && WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/featgate/xdg python3 <suite> --qlmc build/qlmc.exe`（`irdump_test` / `bench_gate_test` 不带 `--qlmc`）。原始日志在 `/tmp/featgate/logs/`。

### 2.1 `tests/irdump_test.py` —— IR 抓取工具（autovec/recinline 判据的共同依赖）

```text
[PASS] 清单模式列出 2 个函数：fn f6 ir=15 vregs=13 frame=32B | fn main ir=58 vregs=38 frame=72B
[PASS] f6 的 IR 条数 = 15
[PASS] 单函数模式打出了 f6 的头部
[PASS] 单函数模式的 IR 条数与清单一致（15）
[PASS] 不存在的函数名报错退出（不静默返回空）
[PASS] 所有 dst 位置标注都是 r<N> / s<N> / -
[PASS] 6 参函数的 PARAMSTK（栈形参）在 IR 里可见
[PASS] IAT 名字表与槽位常量逐项对齐（38 项）
=== IRDUMP: 8 通过 / 0 失败 ===
```

结论：IR 工具本身无漂移。autovec/recinline 的 IR 断言（本任务第 4/5 套件）依赖它；
它若坏，其它 IR 判据会静默失去意义 —— 现在它是好的。

### 2.2 `tests/bench_gate_test.py` —— 性能门禁自测（判据不许假绿）

```text
[PASS] 建基线退出码 0                [PASS] 基线含 6 个形状 / 校验和 / 产物体积
[PASS] 同产物 --check 退出码 0、判定 PASS
[PASS] 谎报 2× 的基线判失败（退出码 1）并给出「FAIL 回归」
[PASS] 校验和不一致判失败并给出明确原因
[PASS] 体积增长判失败并给出明确原因
BENCH_GATE: 12 通过 / 0 失败
```

结论：性能门禁的"时间/校验和/体积"三类判据都能真红，不是永远绿的摆设。

### 2.3 `tests/test_qlmc_tail.py` —— recfix 的 RET0 / 百万深尾递归

```text
fresh work directory: /tmp/qlmc-tail-uz6w5dbn
PASS: candidate s_tail_self assertions/output
PASS: candidate s_tail_ret0 assertions/output
PASS: stage0 s_tail_self assertions/output
SKIP: stage0 RET0 (known incompatible bare-return semantics)
PASS: candidate million-deep assertions/output
PASS: b58 rec_sum IR: no self CALL; backedges [(16, 2)]
PASS: all tail regression checks (no performance requirement)
```

结论：`recfix` 合入后的两条 P0（RET0 隐式零返回、百万深尾递归）行为仍成立；
`b58_rec_sum` 的 IR 恢复"自递归 CALL 已被改写成循环"（无自 CALL，回边 `(16,2)`）。
stage0 的 RET0 跳过是脚本按设计声明的语义差异，不是本轮红。

### 2.4 `tests/auto_vec_dot_test.py` —— 自动向量化 v2（SSE2 点积）聚焦判据

```text
PASS  rc=0，AUTOVEC_DOT_OK（151 字节 stdout）
PASS  IR dot_full / dot_twice / dot_odd / spill_dot / perf_vec：有 AVXD
PASS  IR dot_var_bound：无 AVXV/AVXD（变量上界不认）
PASS  ELF 里有 movdqu_load / pmuludq / pshufd / paddq
PASS  向量段/标量段 = 2.83x（TV=3235274 TS=9171408 ns）
PASS  纯 SIMD（--no-bounds-check）= 1.40x（TV=3125973 TS=4379702 ns；p0 天花板 ≈1.5x）
PASS  --check-opt 通过（AVXD 的读—改—写计数与 _opt_mark 一致）
SKIP  未给 --baseline：stdout A/B / 产物 A/B / A64 产物 A/B（3 条）
auto_vec_dot_test: 14 通过 / 0 失败 / 1 跳过
```

### 2.5 `tests/auto_vec_test.py` —— v1/v2/v3 全套端到端判据

```text
== 正向 ==  auto_vec_sum / auto_vec_mul / auto_vec_xmm / auto_vec_dot / auto_vec_vec 全部 rc=0、夹具内建标量参照全等
== IR ==    AVXV 正向 13 个全有；AVXD 正向 11 个全有、dot_var_bound 无；AVXW 正向 17 个全有；
            14 个 v3 非匹配形状全无 AVXW；22 个非匹配形状全无 AVXV/AVXD；13 个同源标量参照全无向量块
== 机器码 == movdqu_load / paddq / movdqu_store；点积另有 pmuludq / pshufd；v3 另有 movdqu_load / paddq / movdqu_store
== 性能 ==  归约段 2.94x（TV=1747849 TS=5144419 ns，阈值 1.5x）
            点积默认构建 2.89x（TV=3143929 TS=9099197 ns）；纯 SIMD 1.38x（≥1.2x 回归守卫）
            v3 运行期上界段 3.88x（TV=456807 TS=1771066 ns，阈值 1.5x）
== PE 路径 == auto_vec_sum / auto_vec_dot / auto_vec_vec 的 PE stdout 与 ELF 逐字节相同
== --check-opt == AVXV / AVXD / AVXW 三种 opcode 的读—改—写计数全部与 _opt_mark 一致
auto_vec_test: 82 通过 / 0 失败 / 5 跳过
```

结论（对照 §5 的"三项原报告声明"）：v1/v2/v3 的结构（IR）、机器码（SSE2 编码）、
行为（夹具内建标量逐位参照 + PE/ELF 逐字节 stdout）、性能（向量段/标量段 ≥1.5×、
实测 2.89–3.88×）、优化期自检全部成立。

### 2.6 `tests/unified_core_test.py` —— 统一核心（单核/多核/`--serial`）

```text
PASS elf ordinary default clone calls=23   PASS elf explicit default clone calls=23
PASS elf spawn default clone calls=1        PASS elf effect default clone calls=0
PASS elf small default clone calls=0        PASS win 同 5 夹具（5 行）
PASS elf 5 夹具 --serial clone calls=0      PASS win 5 夹具 --serial（5 行）
0/20 failed
```

结论：默认构建自动提升 + `--serial` 零 clone 的语义、以及 elf/win 两端 stdout 判据
在 v5.60 合入态仍成立（20 组合全过）。

## 3. 历史基线 A/B 的 7 条失败：全部为陈旧基线假红（逐字节归因）

### 3.1 现象

用 `--baseline build/qlmc_base.exe`（md5 `7ab13158`，源码 `f00a341` = **v5.58 时代**，
即 AUTOVEC3 报告当时的"改动前"编译器）复跑：

```text
auto_vec_test:     95 通过 / 5 失败 / 0 跳过   （ELAPSED=388.32 s）
  FAIL  非匹配夹具：新旧编译器的 ELF 产物不同（自动向量化泄漏到非匹配形状）
  FAIL  tests/selfhost/s1_basics.qma: 产物不同（非匹配代码被改动）
  FAIL  tests/selfhost/s4_agg.qma: 产物不同（非匹配代码被改动）
  FAIL  tests/selfhost/s6_vec.qma: 产物不同（非匹配代码被改动）
  FAIL  v3 形状 arm64 产物不同 —— 自动向量化泄漏到 A64 后端

auto_vec_dot_test: 17 通过 / 2 失败 / 0 跳过   （ELAPSED=49.75 s）
  FAIL  非匹配夹具：产物变了（自动向量化泄漏到非匹配形状）
  FAIL  A64 产物变了（A64 本不该见 AVXD）
```

这些 FAIL 的文案把差异默认归因于 autovec 泄漏，但基线**早于 v5.59/v5.60 的十余笔
非 autovec 优化**，字节不同本身是预期的。为区分"真泄漏"与"基线错配"，做了下面的
控制实验。

### 3.2 控制编译器：同版本、仅禁用 autovec

从 **HEAD 源码**复制一份 `bootstrap/qlmc/qlmc.qma` 到 `/tmp/featgate/noavx.qma`，
把三个 autovec 入口 `_avx_try` / `_avxd_try` / `_avxw_pre` 的首行改成 `return 0`
（其余一字不动），用 HEAD 编译器编出控制编译器
`/tmp/featgate/qlmc_noavx.exe`（md5 `8025a8cb308948912590d4241b16fcef`）。
它**不是**要提交的产物，只用于证明"默认产物里是否含 autovec 生成的代码"。

控制有效性：正向夹具 `tests/auto_vec_sum.qma` 的 ELF 在默认编译器和控制编译器下
**不同**（`1af8de2c…` 13,297 B vs `c532cb05…` 12,799 B），说明控制编译器确实关掉了
向量化；于是"默认 == 控制"就等价于"该产物里 autovec 零痕迹"。

### 3.3 逐项归因表（全部实测，产物 sha256）

| 被测形状 | HEAD 默认产物 | HEAD + 禁用 autovec | 相同？ | 历史基线 `f00a341` 产物 | 结论 |
|---|---|---|---|---|---|
| `auto_vec_nomatch.qma` ELF | `daa4c49e…` | `daa4c49e…` | **是** | `3d27ffa9…`（15,635 B vs 15,323 B） | autovec 零痕迹；差异来自 v5.59/v5.60 非 autovec codegen |
| `tests/selfhost/s1_basics.qma` ELF | `2ce4626a…` | `2ce4626a…` | **是** | `8cc40230…` | 同上 |
| `tests/selfhost/s4_agg.qma` ELF | `eab2fb12…` | `eab2fb12…` | **是** | `7b484e96…` | 同上 |
| `tests/selfhost/s6_vec.qma` ELF | `53033fbb…` | `53033fbb…` | **是** | `1a77f6c1…` | 同上 |
| 点积 A64 探针（`[16]int` 字面量界） | `7f70d2b0…`（4,009 B） | `7f70d2b0…` | **是** | `86132f9a…`（7,006 B） | 差异 = 已登记的 A64 死字节清理（07-gaps §7.73.2） |
| v3 A64 探针（`vec[int]` 运行期上界） | `f14f4e23…`（3,637 B） | `f14f4e23…` | **是** | `a60c55ea…`（6,634 B） | 同上 |

两条 A64 探针的进一步交叉验证：

- **与 v5.59 官方基线（`94e85119`）对比**：点积探针 HEAD 产物 `7f70d2b0…` == v5.59 产物
  `7f70d2b0…`；v3 探针 HEAD `f14f4e23…` == v5.59 `f14f4e23…`。即 **v5.60 对 A64 产物
  零变化**（与 `V560-MERGE-VERIFY` 的 A64 changed=0 一致）。
- **行为**：两代产物在 qemu-aarch64 下都能正确运行 —— 点积探针打印 `4294960104`、
  v3 探针打印 `248`，rc=0；即差异只是体积（旧编译器在 A64 产物里带 x86 运行库死字节），
  不是语义差异。最小对照：`fn main(){print("hi")}` 的 `--target arm64` 产物，
  `f00a341` 编译器 **5,578 B**、HEAD **2,581 B** —— 正是 `07-gaps.md` §7.73.2 记录的
  "v5.59 已修：A64 死字节 5578→2581" 两个数字。

### 3.4 结论与建议

- 7 条 FAIL **全部是"基线早于特性验收点"造成的假红**：非匹配形状的产物里 autovec
  零痕迹（同版本控制实验逐字节证明），A64 产物差异可完整归因到已登记的死字节清理，
  且行为逐字节正确。**v5.60 合入态没有 autovec 回归。**
- `--baseline` 的语义应当固定为"该特性落地前的编译器"；把它指向更早版本时，字节 A/B
  会混入后续所有非相关 codegen 变化。本次保留原始 FAIL 输出与逐条归因，不改判据、
  不放宽阈值（本任务未改任何测试文件）。
- 建议在套件里把基线编译器的版本/源码提交号打进 FAIL 信息（或提供
  `--baseline-note`），让下一次看到这类红时能一眼判定"基线错配"；这是改进建议，
  不在本任务实施范围内。

## 4. 与各原报告声明的一致性

| 原声明 | 出处 | 本次实测 | 一致性 |
|---|---|---|---|
| `auto_vec_test` 100 通过 / 0 失败 / 0 跳过（带 `f00a341` 基线） | `docs/reports/AUTOVEC3-REPORT.md` §验收 | 无基线 82 通过 / 0 失败 / 5 跳过；同款历史基线 95 通过 / 5 失败 | **特性面板一致**；跨版本字节 A/B 因基线错配出现 5 条已归因假红（§3） |
| `auto_vec_dot_test` 19 项全过 | `docs/reports/AUTOVEC2-REPORT.md` | 无基线 14 通过 / 0 失败 / 1 跳过；同款基线 17 通过 / 2 失败 | 同上 |
| 归约段 2.93–3.09× 于标量 | `docs/reports/AUTOVEC-REPORT.md` | **2.94×** | 一致（同机、有并发负载） |
| 点积默认构建 2.83–2.86×、纯 SIMD 1.50–1.52× | `docs/reports/AUTOVEC2-REPORT.md` | 2.89×；纯 SIMD 1.38×（阈值 1.2×，负载下略低） | 一致 |
| v3 1.82–1.85× / 1.68–1.96× / 1.47–1.55×（b61/b48/b52，bench 默认关越界） | `docs/reports/AUTOVEC3-REPORT.md` | v3 同源夹具 3.88×（夹具口径，不是 bench 三项） | 不同口径，不作为对照；结构/机器码/行为判据一致 |
| `test_qlmc_tail` 全 PASS（含百万深、b58 IR 无自 CALL） | `docs/reports/RECFIX-REPORT.md` §4.2 | 6 项 PASS + 1 项设计性 SKIP，逐行相同 | 一致 |
| `unified_core_test` 20 组合 0 失败 | `docs/06-status.md` 候选 A/B | `0/20 failed` | 一致 |
| v5.60 A64 产物零变化 | `docs/versions/v5.60/CHANGELOG.md` §三 | 点积/v3 A64 探针与 v5.59 基线逐字节相同 | 一致 |
| `recfix` 后默认 == `--no-rec-inline`（RET0/深递归形状） | `docs/reports/RECFIX-REPORT.md` | `test_qlmc_tail` 的 candidate s_tail_ret0 / million-deep 断言通过 | 一致 |

## 5. 门禁覆盖缺口与建议（本次发现的可复用结论）

1. **`gate_all` 18 项不含这 6 个套件**：`auto_vec_test`（v5.58–v5.59 的头号交付）、
   `auto_vec_dot_test`、`test_qlmc_tail`（recfix 的两条 P0）、`irdump_test`、
   `unified_core_test`、`bench_gate_test` 都只由各自任务手工跑。本次六套合计约
   **50 秒**（auto_vec 一项 15.7 s），建议接进 `gate_all` 的 main/aux 层（auto_vec 可
   拆成 `--no-perf` 结构档 + 可选的性能档），否则未来 codegen 改动可以悄悄破坏
   autovec/尾递归判据而 18 项门禁仍然全绿。
2. `auto_vec_test` / `auto_vec_dot_test` 的 `--baseline` 字节 A/B 是**版本相对的**：
   拿历史基线跑必然出现 §3 的假红。建议在套件内固化"基线版本指纹"提示，或把
   "同版本禁用 autovec"的控制档做成可选判据（本次用 /tmp 变体手工复现，效果很好）。
3. `auto_vec_test` 运行时首行仍打印 "v1/v2"（判据里已含 v3），属小文案问题，不影响判据。
4. `unified_core_test` 依赖 wine + strace；缺工具的 SKIP 行为由脚本自身控制（本次环境齐全，
   未触发）。
5. 三端里的 A64 在本任务只做**编译层 + 探针 qemu 行为**；完整 A64 门禁
   （`run_a64_gates.sh` 8 级、`a64_*` 套件）已在 task-85 覆盖，本任务不重复。

## 6. 诚实边界

1. 本任务**不重复**在跑的 task-82 / task-85 / task-86：`qlmc_test` 全量、`elf_diff`、
   `gfx_test`、`run_a64_gates.sh`、76 项性能门禁均不在本文。
2. 性能数字受共享机负载影响（复跑期间另有 2 个 `qlmc_test`、1 个性能任务并发，
   loadavg 3.3–5.4）；但所有性能判据都是**同一进程/同一夹具内的向量段 vs 标量段比值**，
   阈值 1.5× 远离实测 2.8–3.9×。绝对 ns 不与其他报告横比。
3. §3 的控制编译器（禁用 autovec）只用于归因，**不提交、不入库**；它证明的是
   "默认产物中 autovec 零痕迹"，不是"禁用 autovec 后性能不变"。
4. 历史基线 A/B 的 7 条 FAIL 已逐条归因，但"v5.60 非 autovec codegen 改动导致
   s1/s4/s6/nomatch 产物变化"这一事实本身属正常（v5.60 未声明这些夹具字节不变）；
   其行为等价性由各自任务与 `qlmc_test` 差异判据覆盖，本文只复核 autovec 无关性。
5. 未重跑冷编不动点（引用 `docs/reports/MASTER-HEAD-VERIFY.md` 的 `s2 == s3` 结论，代码零变化）。

## 7. 复跑命令

```bash
cd /root/Quelmara/Quelmara
export WINEDEBUG=-all XDG_RUNTIME_DIR=/tmp/featgate/xdg
Q=$PWD/build/qlmc.exe

# 六套件（约 50 s）
python3 tests/irdump_test.py
python3 tests/bench_gate_test.py
python3 tests/test_qlmc_tail.py --compiler "$Q"
python3 tests/auto_vec_dot_test.py --qlmc "$Q"
python3 tests/auto_vec_test.py --qlmc "$Q"
python3 tests/unified_core_test.py --qlmc "$Q"

# 历史基线 A/B（预期出现本文 §3 的 7 条陈旧基线假红）
python3 tests/auto_vec_dot_test.py --qlmc "$Q" --baseline "$PWD/build/qlmc_base.exe"
python3 tests/auto_vec_test.py     --qlmc "$Q" --baseline "$PWD/build/qlmc_base.exe"

# 控制实验（仅归因用；先构造一次性的禁用 autovec 编译器）
cp bootstrap/qlmc/qlmc.qma /tmp/featgate/noavx.qma   # 在 _avx_try/_avxd_try/_avxw_pre 首行加 return 0
wine "$Q" build /tmp/featgate/noavx.qma --target win -o /tmp/featgate/qlmc_noavx.exe
```

原始日志：`/tmp/featgate/logs/{irdump,benchgate,tail,autovecdot,autovec,ucore,autovecdot_base,autovec_base}.log`，
驱动记录 `/tmp/featgate/driver.log`、`/tmp/featgate/driver_base.log`、`/tmp/featgate/rc*.txt`；
归因产物在 `/tmp/featgate/diag/`、`/tmp/featgate/diag2/`。
