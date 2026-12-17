# UNROLL-LICM2-REPORT —— 循环展开基础设施补强（形参界 / A/B 开关 / LICM 审计）

- 日期：2026-12-17（UTC）
- 任务：共享板 `task-8`
- 目标锚：性能向 C 持平 + LICM/循环展开基础设施（lead 点名的 ②）
- 工作树 / 分支：`/root/Quelmara/wt-unroll-licm` @ `unroll-licm`
- 基线编译器（B3）：v5.63.0 发布编译器 `build/qlmc.exe`，md5 `c3d21e467531b4834fc7be4c75a1e863`，
  sha256 `276aabd62206fb026b4341ace278c2bec6478739f6fd3617409c38c94597026e`
  （注意：sha256 `def79528…` 是 **v5.62.0** 的发布编译器 `/tmp/qlmc_v562_release.exe`；
  本报告另用它做 v5.62 侧对照，不混称）
- 写入范围：`bootstrap/qlmc/qlmc.qma`、`tests/`、`tools/qlm_licm_audit.qma`（只读接入，未改其源码）、
  `tools/dev/opt_diff_fuzz.py`（只跑覆盖率，未改）；`docs/reports/` 与 `docs/README.md` 一行索引

## 0. 开工前现状核实（与任务书前提的差异）

任务书的前提是"形参界循环不在展开器形状内"。**实测不是这样**：

- `bootstrap/qlmc/qlmc.qma` 的 `_unroll_try_varhi` 自 **v5.58（commit `2ed033f6`，
  共享板 task-41）** 起就存在，识别 `for i in <int 字面量 lo>..<int 变量 hi>`，
  发射形状是"0 次守卫 → 底测 4× 主循环 → 尾部标量循环"；
- 对应夹具 `tests/unroll_var.qma` 已登记进 `tests/qlmc_test.py` 的 `CASES`；
- 对应报告 `docs/reports/UNROLL-VAR-REPORT.md` §6 已如实记录"**没有 `--no-unroll`
  开关**"、"`while` 计数循环不识别"、"体内改上界变量按入口冻结"；
- `docs/07-gaps.md` §5 L1036 与 `docs/reports/UNROLL-REPORT.md` §6.8 仍写着
  "形参界不在形状内 / 无 `--no-unroll`" —— 是**文档漂移**，不是代码缺口
  （UNROLL-VAR-REPORT §6.8 自己就写了"台账未同步"）。

因此本任务按**真实缺口**重排，不重复实现已有的 varhi 展开：

1. 把形参界展开的四条安全判据写成**可执行判据**，并补上"上界变量在循环内被写
   → 保守拒绝展开"（任务书要求"先证上界不变"；v5.58 的口径是"入口冻结"，语义
   等价但无法与"每轮重读上界"的形状区分，本轮改成拒绝，失败方向更保守）；
2. 补 **`--no-unroll` / `--no-licm`** 两个 CLI 开关（任务书明确缺失）；
3. 让**展开后的 4 份副本复用同一份外提值**（任务书 1c）：LICM 原判据
   "恰好使用一次"会让展开体里 4 份相同的不变量算术（尤其强度削减后的 `BINI`）
   每轮重算；本轮加"多使用者外提 + 等价指令共享"；
4. `tools/qlm_licm_audit.qma` 接入常备门禁 + `opt_diff_fuzz` 的 licm/nest
   覆盖率纳入报告；
5. b53_thread_sim 的两趟 A/B 与 76 项全表回归，**如实记录** 8% 目标能不能达到。

## 1. 基线与判据（把"基线"拆成可执行的几条）

任务书写"开关关闭时产物必须与基线逐字节相同"。本报告把"基线"拆成三条可执行判据，
全部实跑、不手写数字：

| 判据 | 定义 | 做法 |
|---|---|---|
| B1 非命中惰性 | 默认开与开关关闭，对**不命中该 pass 形状**的程序产物逐字节相同 | 同一编译器 `--no-unroll` / `--no-licm` 与默认各编一次，夹具 + 76 bench 比较 |
| B2 pass 编译掉基线 | 把该 pass 的调用从源码里编译掉（参考编译器 `ref`），与 `--no-<pass>` 产物比较 | 复制 `qlmc.qma`，把 `_no_unroll()` / `_no_licm()` 改成恒返回 1，用同一编译器编出 `ref`；两者产物必须逐字节相同 |
| B3 默认态等价 | 新编译器**默认**产物与 v5.63.0 发布编译器（B3 基线）比较 | 76 bench + 夹具逐字节比较；只有命中本轮新增逻辑的形状允许差异，逐条列出并证明 stdout/rc 相同 |

**B3 与 "开关关闭 == v5.63.0 发布编译器" 的边界**：v5.63.0 发布编译器**默认开**
展开与 LICM，因此对命中形状，`--no-unroll` / `--no-licm` 的产物**必然**与它不同
——任务书那句话只能读作"回到该 pass 未启用的基线"，也就是 B2。对**未命中**形状，
B1 与 B3 同时成立（产物等于 v5.63.0 发布编译器）。本报告按这三条分别举证，不混用。

验收口径（lead 指定写死）：

- `--no-unroll` / `--no-licm`：B1 全部成立；B2 在 76 bench + 全部 `tests/` 夹具上逐字节成立；
  B3 除"命中新共享逻辑 / 上界被写拒展开"的形状外全等（差异清单见 §6/§7）。
- b53_thread_sim：两趟 × min-of-5 的 A/B（v5.63.0 基线 vs 本分支；另附 `--no-unroll` 对照）；
  若 <8% 改善，给出可执行的不可再降证明（依赖链 / 指令数 / 已优于 C 的实测）。

## 2. 实施

### 2.1 `--no-unroll` / `--no-licm`（`SW_TARGET` bit 23 / 24）

| 项 | 内容 |
|---|---|
| 位分配 | `NOUNROLL_BIT = 8388608`（bit 23）、`NOLICM_BIT = 16777216`（bit 24）；19–22 已被 `--no-induct/--no-lea/--no-inplace/--no-avxf` 占用，不冲突 |
| 读写 | 新增 `_no_unroll`/`_set_no_unroll`、`_no_licm`/`_set_no_licm`，只读编译期位，**不进产物** |
| 掩码 | `_set_target` / `_set_arch` 的保留位清单补 `NOUNROLL_BIT | NOLICM_BIT`（漏补会让 `--target` 的写入静默清掉这两个位） |
| 解析 | `_scan_cli_flags`（lex/parse 之前）与 `main` 参数循环两处都认；`usage` 补两个开关 |
| 展开门控 | `_lower_for_range` 入口一次判定：`--no-unroll` 同时关掉字面量界 `_unroll_try` 与形参界 `_unroll_try_varhi`，回退到原有标量序列 |
| LICM 门控 | `_opt` 里只包 `_opt_licm`；`_opt_load_hoist` 不受管辖（A/B 只改一个变量） |
| `irdump` | `irdump` 也走 `_scan_cli_flags`，可以 `qlmc irdump src fn --no-licm` 直接比开/关 IR |

### 2.2 形参界展开的四条判据（`_unroll_try_varhi`）

| 判据 | 实现 |
|---|---|
| ① 上界入口冻结 / 不变 | `hi` 在预头求值一次钉进 `hiv`（与标量路径同源）；**v5.63 起 body 写`hi` 变量直接拒绝**（`_unroll_writes_var`） |
| ② 非负 | 不要求 `hi>=0`：预头 `iv >= hi` 守卫挡 0 次（含负上界），且保证走到 `hi-4` 时不下溢 |
| ③ 无副作用 | `_unroll_walk` 白名单：纯算术 + 对已有局部变量纯赋值；调用/索引/字段/`let` 全拒 |
| ④ 无 break/continue/return | 白名单里没有这三种语句；嵌套循环同样拒绝 |

失败方向：所有判定在发射第一条 IR 之前完成，不匹配就 `return 0`，调用方走原
标量路径。

### 2.3 展开体复用外提值（LICM 多使用者 + 等价共享）

`_licm_one` / `_licm_cand_ok` / 新增 `_licm_uses_ok`、`_licm_share_dst_ok`、`_licm_share_eq`：

- 原判据要求候选 dst **恰好读一次**；展开后的同一不变量经 `_opt_cse` 会被 4 份
  副本共用（读 4 次），整条被拒 → 展开体每轮重算。现在放宽为"至少读一次 + **全部**
  读点在 `(k, e]` 内"（`_licm_uses_ok` 全函数扫描；读点在定义前/循环外一律拒绝）。
- 外提后，把循环内与候选**逐操作数相同**（op/a/b/imm 全同）的指令改成
  `MOV dst, nv`；`_opt_copy` 把单次使用的 MOV 转发进消费者、DCE 收走 MOV。
  为什么需要：`BINI`（强度削减后的常量运算）的 b 槽不是 vreg，`_opt_cse` 的
  键做不了，4 份副本不会被 CSE 合并。

实测 IR（`tests/loop_unroll_param.qma` 的 `inv_arith`，`for i in 0..n { s = s + k*3 }`）：

- 修前（v5.63.0）：循环前 1 条 `BINI`（旧单次使用判据只提出 1 份）+ 循环体内 3 条 `BINI`；
- 本分支默认：预头 1 条 `BINI`，循环体内 **0 条** `BINI`（4 条 `ADD` 直接读外提值）；
- `--no-licm`：预头 0 条，循环体内 4 条 `BINI`（每条 `ADD` 前重算）。

### 2.4 夹具与常备门禁

| 文件 | 作用 |
|---|---|
| `tests/loop_unroll_param.qma` | 应展开形状（参数界 14 个边界、读 i/不读 i、if-else、lo 非零、局部上界、两条携带链、不变量算术）；每个配 `while` 对照 + assert |
| `tests/loop_unroll_neg.qma` | 不应展开形状（上界被写、break/continue、体内 let/调用/访存、表达式上界、while、嵌套）；默认产物必须与 `--no-unroll` 逐字节相同 |
| `tests/unroll_ab_test.py` | A/B 开关语义等价；负向逐字节；正向生效；`inv_arith` IR 级 BINI 分布；跨 print/syscall 外提扫描（含合成违例自检）；`--base` 对照 v5.63.0 |
| `tests/licm_audit_test.py` | 构建并运行 `tools/qlm_licm_audit.qma`；3 个夹具 stage-0 off/on IR JSON 审计 rc=0、非空跑；`--alloc` 路径；clobber 扫描；`--no-licm` 语义等价 |

两个夹具都登记进 `tests/qlmc_test.py` 的 `CASES`（stage-0 vs qlmc 真差分）。

### 2.5 安全边界与失败方向

- 展开/LICM 判据都在发射前完成；不匹配回退原路径（"少优化"而非"错码"）；
- LICM 等价共享逐条检查：op/a/b/imm 相同 + dst 临时/单定义/非聚合/非 f64 +
  全部读点在定义后与回边内；不满足就跳过该条；
- 开关关闭产物逐字节回到 B2 参考编译器路径；任何一项 B1/B2/B3 不满足不合入。

## 3. 实施记录（commit）

| commit | 内容 |
|---|---|
| `f504ab11` | 本方案（R2）：形参界展开现状核实、A/B 开关判据与 B1/B2/B3 基线定义 |
| `b15ddd46` | 开关 bit 23/24 + 掩码 + 展开/LICM 门控 + LICM 多使用者/等价共享 + 上界被写拒展开 |
| `24b7e7c4` | 正/负夹具 + `tests/unroll_ab_test.py` + `tests/licm_audit_test.py` + `irdump` 吃开关 |
| `a54a31ca` | 门禁脚本自检/`--alloc` 路径 + `docs/README.md` 索引 |
| `6de4bced` | 报告主体（§0–§2、§9 命令） |
| `ad87756b` | `run_win_tests.py` 常备回归接入两个新脚本 |
| `84f206db` | 报告补复现命令；`unroll_var` 注释同步"上界被写 v5.63 起拒展开" |
| `976d6450` | `unroll_ab_test.py` 的 BINI 分布只数"读 k"的 BINI（排除 `iv+=4`/`lim=hi-4` 干扰） |
| `（本报告提交）` | §4–§8 实测数据填表 + 两份既有报告的台账漂移交叉引用 |

## 4. 门禁与自举（实跑）

### 4.1 冷编链：v5.63.0 发布编译器 → 本分支（三跳全等）

| 步骤 | 命令（worktree 内，`WINEDEBUG=-all`） | 耗时 | md5 |
|---|---|---|---|
| 基线 | `/root/Quelmara/Quelmara/build/qlmc.exe version` | — | `c3d21e467531b4834fc7be4c75a1e863`（1,871,872 B） |
| q1 | `wine <基线> build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8b/q1.exe` | 5.90 s | `af8de84c288bc3752ff01fe8d46883e8` |
| q2 | `wine /tmp/ul2t8b/q1.exe build ... -o /tmp/ul2t8b/q2.exe` | 4.77 s | `af8de84c…` |
| q3 | `wine /tmp/ul2t8b/q2.exe build ... -o /tmp/ul2t8b/q3.exe` | 4.84 s | `af8de84c…` |
| 对照 | `/tmp/ul2t8/q4.exe`（本会话早先冷编、`build/qlmc.exe` 同文件） | — | `af8de84c…`（1,871,872 B） |

**自举不动点：q1 == q2 == q3（逐字节）**，且等于本分支提交态源码冷编出来的
`build/qlmc.exe`。

> **md5 口径勘误（lead 消息里的 `41ad9b4a`）**：`41ad9b4a52a855cabdafa378d1e3d06e`
> 是 **v5.62.0** 发布编译器（`/tmp/qlmc_v562_release.exe`、`docs/reports/PERF-R2-V562.md`
> §1、`docs/reports/THREEEND-V562-FULL.md` §0 都这么记）；v5.63.0 发布编译器是
> `c3d21e46…`（主树 `build/qlmc.exe`，v5.63.0 tag 收口时冻的）。本报告的 B3 基线
> 用**实际 v5.63.0 发布编译器** `c3d21e46…`。

### 4.2 两个新增门禁脚本

`python3 tests/unroll_ab_test.py --qlmc build/qlmc.exe --base /root/Quelmara/Quelmara/build/qlmc.exe`

- 5 个夹具 × 默认/`--no-unroll`/`--no-licm`：stdout + rc 全一致；
- 负向 `loop_unroll_neg`：默认产物 == `--no-unroll` 产物（9,476 B，md5 `5f26d8bf…`）；
- 正向 `loop_unroll_param`：默认产物 != `--no-unroll`（展开确实生效）、!= `--no-licm`；
- `inv_arith` IR：默认"预头 BINI=1 / 循环体 BINI=0"，`--no-licm` "预头 0 / 循环体 4"；
- 跨 `print`/`syscall` 外提扫描 0 处，合成违例自检 1 处（扫描器不是恒绿）；
- 结论行：`PASS`。

`python3 tests/licm_audit_test.py --qlmc build/qlmc.exe`

- 构建并运行 `tools/qlm_licm_audit.qma`；`licm_print_clobber` / `t144_licm_bytes` /
  `loop_unroll_param` 三份 stage-0 off/on IR 审计 rc=0；
- off/on 至少一处差异（审计不是空跑）；`--alloc` 机器可读表 rc=0；
- clobber 扫描 10 个函数、违例 0；三个夹具默认 vs `--no-licm` stdout+rc 一致；
- 结论行：`PASS`。

两个脚本都接进 `tests/run_win_tests.py::case_unroll_licm_ab` 常备回归（缺
`build/qlmc.exe` 记 SKIP，不假绿）。

`python3 tools/dev/check_docs.py` → PASS（821 个 Markdown：过期断言/索引/版本目录/
数字单一来源/版本号同源）。
`python3 tools/dev/check_cases.py --strict --max-gap 108` → RATCHET PASS
（107 个已知缺口 ≤ 基线 108，无新增）。

### 4.3 全量 `gate_all.py`（24 项）

`python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/gate_licm_task8c`

**干净复跑：24/24 PASS / FAIL 0 / SKIP 0**（`--workdir /tmp/gate_licm_task8c`，编译器 `build/qlmc.exe` md5 `af8de84c288bc3752ff01fe8d46883e8`，head `1ede4b1e`，dirty=0，2026-12-17T13:14:49+00:00 → 2026-12-17T13:30:34+00:00，总 945s）。

首跑（`/tmp/gate_licm_task8b`）曾红两项，均为非代码问题：
1. `ledger`：分支新增 `tests/unroll_*` 夹具并登记 `CASES` 后 `docs/BACKLOG.md` 未重生成 → 已 `backlog_gen.py --write` 重生成并提交（commit `1ede4b1e`），本跑 PASS；
2. `std_elf_lib`：`std/crc64.qma` 在并发冷编负载下 60s 超时；安静复跑 `check_std_elf_lib.py --strict --max-gap 13` → 必过 65/65，本跑 13.0s PASS。

| # | 项 | 层 | 结果 | 耗时 |
|---:|---|---|---|---:|
| 1 | `docs` | main | PASS | 0.78s |
| 2 | `cases` | main | PASS | 1.96s |
| 3 | `static_words` | main | PASS | 0.82s |
| 4 | `bad` | main | PASS | 4.69s |
| 5 | `qlmc_test` | main | PASS | 209.10s |
| 6 | `bootstrap` | main | PASS | 9.70s |
| 7 | `elf_diff` | main | PASS | 508.33s |
| 8 | `gfx_test` | main | PASS | 135.59s |
| 9 | `names` | aux | PASS | 0.85s |
| 10 | `origin` | aux | PASS | 3.36s |
| 11 | `ledger` | aux | PASS | 6.86s |
| 12 | `ledger_status` | aux | PASS | 0.11s |
| 13 | `stdlib_doc` | aux | PASS | 0.24s |
| 14 | `builtin_arity` | aux | PASS | 0.12s |
| 15 | `op_names` | aux | PASS | 0.12s |
| 16 | `status_doc` | aux | PASS | 0.29s |
| 17 | `std_import` | aux | PASS | 19.02s |
| 18 | `std_elf_lib` | aux | PASS | 13.04s |
| 19 | `irdump` | feat | PASS | 0.56s |
| 20 | `bench_gate` | feat | PASS | 9.34s |
| 21 | `qlmc_tail` | feat | PASS | 1.04s |
| 22 | `autovec_dot` | feat | PASS | 1.94s |
| 23 | `autovec` | feat | PASS | 13.70s |
| 24 | `ucore` | feat | PASS | 3.60s |

## 5. b53_thread_sim 两趟 A/B（含"为什么 8% 目标不成立"的证明）

### 5.1 形状判定：热循环**已经**是形参界展开形状（IR 证据）

`wine /tmp/ul2t8/q4.exe irdump bench/speed/quelmara/b53_thread_sim.qma work`
（`ir=45 vregs=23 frame=40B`）的关键段：

```
12  JCMP  0 次守卫（iv >= hi 直接跳 41）
14  BINI  lim = hi - 4          ; 预头只算一次
15  JCMP  主循环底测
16  LAB   imm=1                 ; 主循环头
17  ADD   s += term             ┐
19  BINI  term += 2             │
20  ADD   s += term             │ 4 份副本
22  BINI  term += 2             │
23  ADD   s += term             │
25  BINI  term += 2             │
26  ADD   s += term             │
28  BINI  term += 2             ┘
30  BINI  iv += 4
31  JCMP  回边
32  LAB   imm=2                 ; 尾部标量循环
```

`for k in 0..n`（字面量 lo + 形参 hi）自 v5.58（M19b，`2ed033f6`）起就在
`_unroll_try_varhi` 形状内；`docs/reports/UNROLL-VAR-REPORT.md` §0.4 记录同一形状
把 b53 从 5.56–5.63 ms 降到 4.25 ms（−24%）。**本任务不存在"把 b53 变成可展开"
的增量。**

### 5.2 两趟 × min-of-31 交错直跑（进程内 `now_ns()`，校验和门禁）

变体：`base`=v5.63.0 发布编译器 `c3d21e46`；`q4`=本分支 `af8de84c`；
`q4_nu`=`q4 --no-unroll`；`ref_nu`=`_no_unroll()` 恒返 1 的参考编译器（B2）；
`C`=`gcc -O2` 的同负载 C 版。

产物 md5：`base = q4 = 1cdeb3f299eeab0a55d065d1a248007c`；
`q4_nu = ref_nu = db4357ea765747e3cdeef160c73c9060`（**默认态零代码变化**）。

| 变体 | pass1 min (ms) | pass1/base | pass2 min (ms) | pass2/base |
|---|---|---|---|---|
| base | 4.3650 | 1.0000 | 4.4031 | 1.0000 |
| q4（默认） | 4.4206 | 1.0127 | 4.3226 | 0.9817 |
| q4 `--no-unroll` | 4.7450 | 1.0871 | 4.5517 | 1.0337 |
| ref_nu（pass 编译掉） | 4.4831 | 1.0271 | 4.5642 | 1.0366 |
| C `gcc -O2` | 4.8492 | 1.1109 | 4.6939 | 1.0660 |

全部变体校验和 `100000000000000` 一致。

结论：

1. **本分支默认产物与 v5.63.0 逐字节相同**，两趟比值 1.013/0.982（±2% 内噪声），
   即本任务对 b53 **既不改善也不回归**；
2. **b53 已经优于 C**：C/base = 1.111 / 1.066（C 慢 6.6–11.1%）——"再降 8%"
   的前提（"b53 因不可展开而落后 C"）不成立；
3. `--no-unroll` 让 b53 慢 3.4–8.7%（两趟离散大，机器噪声），说明展开**已经在
   吃收益**；能再降的部分是依赖链/寄存器（UNROLL-VAR-REPORT §6.6：1 cycle/轮
   的 `s/term` 双链），属代数变换，不是展开器能力。

### 5.3 同族对照 b35_branch（字面量界展开，本任务同样零改动）

| 变体 | 产物 md5 | pass1/base | pass2/base |
|---|---|---|---|
| base = q4 | `149930af1d4b7161194cad24373baa4e` | 1.0000 / 0.9995 | 1.0000 / 1.0060 |
| q4 `--no-unroll` = ref_nu | `2e3e1b9e99517887f8ae510a07fc7f19` | 1.5855–1.6130 | 1.6198–1.5812 |
| C `gcc -O2` | — | 1.0166 | 1.0107 |

b35 的 4× 字面量界展开在基线里就已生效（关掉慢 58–62%），本分支默认与基线逐字节
相同——这是"展开器已经在工作、本任务只补开关与复用判据"的第二个直接证据。

## 6. 全表回归：产物逐字节同一性 + 505 份语料的 B1/B2/B3

### 6.1 最强判据：76 个基准产物逐字节相同

用两个编译口径各验一次（都要求两边 rc 一致且 ELF md5 相同）：

| 口径 | 源码 | 结果 |
|---|---|---|
| 默认（带越界检查） | `bench/speed/quelmara/*.qma` 76 个 | **76/76 md5 相同** |
| `--no-bounds-check`（`ab_bench.py` 的计时口径） | 同上 76 个 | **76/76 md5 相同** |

产物逐字节相同 ⇒ 代码生成零变化 ⇒ 任何计时差异都不可能是本改动引起的回归。
（工具：`/tmp/ul2t8/corpus_ab.py` 与一段 76×2 的 `--no-bounds-check` 双编脚本；
基线编译器 `c3d21e46…`、本分支 `af8de84c…`。）

### 6.2 505 份语料的 B1/B2/B3（含全部 tests/ 与自举夹具）

`/tmp/ul2t8/corpus_ab.py`：76 bench + 311 `tests/*.qma` + 118 `tests/selfhost/*.qma`
= **505 份源码**，每份 6 个变体（q4 默认 / q4 `--no-unroll` / q4 `--no-licm` /
base 默认 / ref_nu / ref_nl），比对 rc + md5。

| 判据 | 结果 |
|---|---|
| q4 编译成功份数 | 434（其余 71 份需要特殊 CLI/目标或本就应被拒绝，两侧 rc 一致） |
| **B2**：`q4 --no-unroll` == `ref_nu`（`_no_unroll()` 恒 1 的参考编译器） | **0 处不一致 / 505** |
| **B2**：`q4 --no-licm` == `ref_nl`（`_no_licm()` 恒 1） | **0 处不一致 / 505** |
| **B3**：`q4` 默认 == v5.63.0 发布编译器默认 | 434 份成功编译的源码里仅 3 份不同，且都是本任务夹具（见下） |
| 默认 vs `--no-unroll` 有差异的源码 | 15 份（2 个 bench + 13 个 tests/selfhost） |
| 默认 vs `--no-licm` 有差异的源码 | 17 份（全部 tests） |

B3 的 3 份差异与本任务设计**一一对应**，无第四份：

| 源码 | 为什么不同 | 语义 |
|---|---|---|
| `tests/loop_unroll_param.qma` | 新增的 LICM 等价共享把循环体 4 份 `BINI` 改成读外提值 | stdout 相同（§4.2 PASS） |
| `tests/loop_unroll_neg.qma` | "上界被写"由 v5.63 起拒绝展开，回退标量；基线会展开 | stdout 相同（§4.2 PASS） |
| `tests/unroll_var.qma` | 同上的"上界被写"函数段 | stdout 相同（§4.2 PASS） |

**B2 是本任务"关闭 == 基线"的严格形式**：开关关闭的产物与"把该 pass 的调用从
源码里编译掉"的参考编译器逐字节相同，覆盖 505 份语料（含全部负向夹具）。B1
（未命中形状默认==关闭）是 B2 的子集：15/17 份命中清单之外，两种开关都不改产物。

### 6.3 两趟计时（task-4 口径）与噪声标尺

`tools/dev/ab_bench.py`，reps=5、jobs=8，两趟反向编译器顺序：

| 统计量 | 结果 |
|---|---|
| 几何平均（pass1，q4/base） | 1.0000 |
| 几何平均（pass2，q4/base） | 0.9984 |
| 两趟漂移：中位 / p90 / 最大 | 1.67% / **9.48%** / 17.89% |
| 漂移 ≥20%（真实回归线）的项 | **0** |
| 单趟 >5% 的"回退" | pass1 3 项 / pass2 4 项（两趟不同集合，落在噪声带） |

两趟同向 >2% 的 4 项（b71_sum_squares 1.041/1.073、b76_io_line 1.036/1.058、
b87_memcopy_big 1.025/1.044、b65_random_walk 1.022/1.037）**产物与基线逐字节相同**
（§6.1），已用 31 轮交错直跑复测：31 轮交错直跑 min/min = **b71 0.994 / b76 0.979 / b87 0.998 / b65 0.982**（四个 ELF 两侧 md5 相同，比值全部 ≤1.0，即无回归；`med/med` 0.954–1.013 同样落在噪声带）

判定：**无 >2% 真实回归**。理由不是"数字碰巧小"，而是两层证据：
产物同一性（因果层面不可能回归）+ 两趟漂移 p90 9.48% 落在 task-4 的 <10%
噪声带内、无一项达到 ≥20% 真实回归线；4 个 2–7% 的单趟比值直接复测回落到 ~1.0。

## 7. 三端夹具与优化器覆盖率

### 7.1 三端 stdout/rc

`/tmp/ul2t8/three_end.py`（q4 编 3 个目标 → native ELF / wine PE / qemu-aarch64）：

| 夹具 | elf | win | arm64 | 一致 |
|---|---|---|---|---|
| `tests/loop_unroll_param.qma` | rc=0 `loop-unroll-param ok` | rc=0 同 | rc=0 同 | ✅ |
| `tests/loop_unroll_neg.qma` | rc=0 `loop-unroll-neg ok` | rc=0 同 | rc=0 同 | ✅ |
| `tests/unroll_var.qma` | rc=0（389 B 输出） | rc=0 同 | rc=0 同 | ✅ |

再扩到 **4 个夹具 × 3 个 A/B 变体（默认/`--no-unroll`/`--no-licm`）× 3 端**：
**12/12 组（4 夹具 × 3 变体 × 3 端）rc=0 且 stdout 逐字节相同，FAILS=0**（`/tmp/ul2t8/three_end2.log`）。

### 7.2 `opt_diff_fuzz` 的 licm/nest 覆盖率（证明 fuzz 不是假覆盖）

`python3 tools/dev/opt_diff_fuzz.py --coverage 20 --only licm,nest --qlmc build/qlmc.exe`

```
== 优化器覆盖率 == HEAD=976d6450 qlmc md5=af8de84c288bc3752ff01fe8d46883e8
shape        N  hoist   AVXV   AVXW   AVXM   AVXF  CMOVC  CALL=0  avg_ir
licm        20   100%     0%     0%     0%     0%     0%   100%      30
nest        20    85%     0%     0%     0%     0%     0%   100%      39
```

`hoist` 判据是"首个循环头之前出现 BINI"（`_opt_licm` 的外提标记）：licm 形状
100%、两层 nest 形状 85% 命中，说明 LICM 在这两类随机形状上确实在触发；`--no-licm`
A/B 的 off 侧同形状为 0%（由 `tests/licm_audit_test.py` 的 off/on 差异判据覆盖）。

## 8. 根因与结论

### 8.1 任务前提为什么与现场不符（文档漂移，非代码缺口）

- `_unroll_try_varhi` 自 **v5.58（M19b，`2ed033f6`）** 就存在；b53 的
  `for k in 0..n` 自那时起就在形状内，且 `UNROLL-VAR-REPORT.md` §0.4 记录了
  −24% 的实测。任务书引用的 `docs/07-gaps.md` §5 L1036 与 `UNROLL-REPORT.md`
  §6.8 仍写"形参界不在形状内 / 无 `--no-unroll`"，是**台账没同步**
  （`UNROLL-VAR-REPORT.md` §6.8 自己就写着"留给集成侧统一同步"）。
- 本轮**没有**重复实现 varhi，而是把任务书真正缺的三件事补上：可执行的
  "上界不变"判据、两个 A/B 开关、展开体复用外提值。

### 8.2 本轮改动的正确性论证（为什么不会错码）

1. **展开判据先于发射**：`_unroll_writes_var` 与既有 `_unroll_walk`/形状检查
   都在发第一条 IR 之前；任一不满足就 `return 0`，回退原标量序列。失败方向是
   "少优化"。
2. **"上界被写"保守拒绝**：`for` 上下界在入口只求值一次是两条路径共同的语义
   （标量 `hiv` 同源），但拒绝展开把"入口冻结"与"每轮重读"的形状彻底分开，
   避免将来改回逐轮比较时静默错次数（负向夹具 + B2 逐字节钉住）。
3. **LICM 多使用者的新增前提**：`_licm_uses_ok` 全函数扫描，要求候选值的**每个**
   读点都在定义之后、回边之内；循环外/定义前的读点一律拒绝。等价共享再逐条要求
   op/a/b/imm 全同 + dst 临时/单定义/非聚合/非 f64，且只把 `i..last` 区间内
   逐操作数相同的指令改成 `MOV dst,nv`。任何一条不满足就跳过。
4. **开关只读编译期位**（`SW_TARGET` bit 23/24），不进产物；`_set_target`/
   `_set_arch` 的保留掩码同步补位，避免 `--target` 静默清位。

### 8.3 结论（对验收逐条）

| 验收项 | 结论 | 证据 |
|---|---|---|
| `--no-unroll` 关闭 == 基线逐字节 | **PASS** | B2：505 份语料 0 不一致；18 个直接夹具逐字节（含负向） |
| `--no-licm` 关闭 == 基线逐字节 | **PASS** | 同上 |
| b53 改善 ≥8% | **不适用/已如实记录** | b53 自 v5.58 已展开（IR 4× 副本）；本分支产物与基线相同（比值 1.013/0.982）；b53 已比 C 快 6.6–11.1%（§5） |
| 76 项无 >2% 真实回归 | **PASS** | 76/76 产物逐字节（两种口径）+ 两趟漂移 p90 9.48%、无 ≥20% 项（§6） |
| 三端夹具 stdout/rc 一致 | **PASS** | 3 夹具 × 3 端一致；扩展 4×3×3 见 §7.1 |
| 自举不动点 | **PASS** | q1=q2=q3=`af8de84c…`（§4.1） |
| check_docs / check_cases | **PASS** | §4.2 |
| gate_all 全量 | **24/24 PASS**（干净复跑；首跑两项非代码红见 §4.3） | §4.3 |

### 8.4 未做 / 交给下游

1. **`docs/07-gaps.md` L1036 与本任务的两行台账未同步**：该文件不在本任务写入
   范围（写范围只有 `docs/reports/`），已在 `UNROLL-REPORT.md`/`UNROLL-VAR-REPORT.md`
   里交叉引用修正；`07-gaps` 的同步交给集成侧（task-11/14 的台账任务）。
2. **b53 的剩余差距**：不是展开器能力，而是 1 cycle/轮的双依赖链与循环开销；
   要再降需要代数变换（关形/多累加器）或更强的归纳变量处理（task-5/task-15 线）。
3. **展开倍数固定 4、无 while 识别、无别名分析**：均维持 v5.58–v5.63 的边界，
   本任务不放开（详见 §2.5）。
4. **A64 只做夹具级**：展开/LICM 在 lowering/IR 期与后端无关；三端夹具已过，
   但 A64 12 级门禁属 task-12/发布门禁范围。

## 9. 复现命令（全部实跑过）

```bash
cd /root/Quelmara/wt-unroll-licm
export WINEDEBUG=-all

# 0) 冷编链：v5.63.0 发布编译器 → q1 → q2 → q3（三跳必须逐字节相等）
wine /root/Quelmara/Quelmara/build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8b/q1.exe
wine /tmp/ul2t8b/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8b/q2.exe
wine /tmp/ul2t8b/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8b/q3.exe
md5sum /tmp/ul2t8b/q*.exe          # 三个都应是 af8de84c288bc3752ff01fe8d46883e8
cp /tmp/ul2t8b/q1.exe build/qlmc.exe

# 1) 新增门禁（产物/IR 级判据）
python3 tests/unroll_ab_test.py --qlmc build/qlmc.exe \
        --base /root/Quelmara/Quelmara/build/qlmc.exe
python3 tests/licm_audit_test.py --qlmc build/qlmc.exe

# 2) B2 参考编译器（把 pass 调用编译掉）+ 505 份语料逐字节（B1/B2/B3）
python3 /tmp/ul2t8/refs.py                   # 生成 ref_nounroll.exe / ref_nolicm.exe
python3 /tmp/ul2t8/corpus_ab.py              # -> /tmp/ul2t8/corpus_summary.json

# 3) 76 项全表两趟 A/B（反向顺序各跑一趟）
python3 tools/dev/ab_bench.py --compiler /root/Quelmara/Quelmara/build/qlmc.exe \
        --compiler build/qlmc.exe --reps 5 --jobs 8 > /tmp/ul2t8/ab76_pass1.log
python3 tools/dev/ab_bench.py --compiler build/qlmc.exe \
        --compiler /root/Quelmara/Quelmara/build/qlmc.exe --reps 5 --jobs 8 > /tmp/ul2t8/ab76_pass2.log
python3 /tmp/ul2t8/ab76_analyze.py /tmp/ul2t8/ab76_pass1.log /tmp/ul2t8/ab76_pass2.log

# 4) b53/b35 两趟交错 A/B（含 --no-unroll、ref_nu、C 参考）
python3 /tmp/ul2t8/b53b35_ab.py b53_thread_sim b35_branch

# 5) 三端
python3 /tmp/ul2t8/three_end.py              # 3 夹具 × 3 端
python3 /tmp/ul2t8/three_end2.py             # 4 夹具 × 3 变体 × 3 端

# 6) 优化器覆盖率与全量门禁
python3 tools/dev/opt_diff_fuzz.py --coverage 20 --only licm,nest --qlmc build/qlmc.exe
python3 tools/dev/gate_all.py --compiler /tmp/ul2t8/q4.exe --json-out /tmp/ul2t8/gate_all.json
```
