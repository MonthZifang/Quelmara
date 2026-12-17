# v5.64.0 CHANGELOG —— 标量 codegen 窄修批 + 展开/LICM 基础设施 + 缺陷清账第一批

> 日期：2026-12-17（UTC）　基线：v5.63.0 → 本版 `VERSION` = **5.64.0**
> 发布开关位约定（`SW_TARGET`）：23=`--no-unroll`、24=`--no-licm`、25=`--no-scalar2`。

## 一、版本定位

v5.64.0 是 **v5.63.0 发布后按 `PERF-R2-V562.md`（task-4 低负载三编译器复核）**
列出的修复线：三条真实回退中 **b47_bitcount / b85_count_ones 已修**，
b33_startup 移交 v5.64.1（task-15）；同时落地**循环展开/LICM 基础设施**
（task-8）与**缺陷清账第一批**（task-11）。所有改动均带正/负夹具、`--no-*`
回退开关、关开关逐字节同一性、自举不动点与门禁复跑。

合入顺序：`4c37026a`（task-8 unroll）→ `adeb0403`（task-7 scalar2）→
`92c3798a`（task-11 defects）。

## 二、标量 codegen 窄修批（task-7，`--no-scalar2` = bit 25）

五处窄修，全部只在 x86-64 发射期生效、全部由 `--no-scalar2` 门控：

1. **回边短跳**：后向条件跳转在目标已定义时发射 `7x rel8`（2 字节），不再恒发
   `0F 8x rel32`（6 字节）；标签改 1 基编码消除"未定义=0"歧义。
2. **`sar $1` 后的 `test` 置空消除**：`sar` 已定义 SF/ZF/OF，紧随的
   `test r,r; jg` 归约为 `jg`；并给 `_opt_rotate` 的 SAR 尾守卫补"入口副本"。
   → b47/b85 内层体 **23B → 16B**，任意 16B 对齐落点都落进单 32B 取指窗。
3. **`_opt_chain_add` 三段就地化**：多项式 `s = s*n + k*3 + 1` 的
   `MUL/ADD/BINI` 三条链合并到同一 vreg（b74 省 2 条搬移）。
4. **常数除法/取模搬移收紧**：无符号 + 有符号 DIV/MOD 去掉两条纯搬移。
5. **有符号魔数定式换成 gcc 同形**（14→12 条，不再取 `|x|`）；新增
   `tests/scalar2_divc_magic_model.py` 复刻 64 位回绕语义，10,740,730 组
   DIV/MOD 与 C 向零截断全等 + 小被除数穷举。

合入态性能（基线 = master 官方 `af8de84c`，A1B1A2A2B2 交替、min-of-10）：

| 基准 | 基线 Q/C | 本版 Q/C | Δ |
|---|---:|---:|---:|
| `b47_bitcount` | 1.458× | **0.872×** | **−40.2%** |
| `b85_count_ones` | 1.532× | **0.907×** | **−40.8%** |
| `b74_accum_poly` | 1.504× | **1.276×** | −15.2% |
| `b78_sum_digits` | 1.365× | **1.243×** | −8.9% |
| `b68_bit_matrix` | 1.514× | 1.417× | −6.4%（未修，归 task-10） |

- 76 项全表：Δratio 中位 −0.1%、p90 +3.8%，漂移 p90 6.1%/7.0%；
  初筛 >2% 的 12 项经 min-of-15 双方向复测全部收口 → **无 >2% 真实回归**；
  侧收益 b14 −17.4%、b76 −14.2%、b71 −8.5% 等。
- `--no-scalar2` 关闭时 **83/83 源产物逐字节同 master 基线**。
- 夹具 7 条 `tests/scalar2_*.qma` + `tests/scalar2_test.py`（ELF/PE/A64 三端 +
  qemu 实跑 + 形状判据），已登记 CASES。
- 报告：`docs/reports/SCALAR2-REPORT.md`。

## 三、循环展开/LICM 基础设施（task-8，bit 23/24）

- 新增 `--no-unroll` / `--no-licm` 两个 A/B 开关（`SW_TARGET` bit 23/24），
  只读编译期、不进产物；`_set_target`/`_set_arch` 保留掩码同步。
- 形参界展开补"上界变量在循环内被写 → 保守拒绝展开"（失败方向更保守）；
  `while` 计数循环仍不识别（文档化边界）。
- 展开后的 4 份副本复用同一份外提值（LICM 多使用者外提 + 等价指令共享）；
  默认预头 `BINI=1`、循环体 0 条；`--no-licm` 时预头 0 条、循环体 4 条。
- 审计常备化：`tests/unroll_ab_test.py`、`tests/licm_audit_test.py` 接入
  `run_win_tests` 常备回归；`tools/qlm_licm_audit.qma` 只读接入。
- 判据：`--no-unroll`/`--no-licm` 对"pass 编译掉参考编译器"505 份语料
  **0 不一致**；434 份成功编译源码中仅 3 份任务夹具产物不同（stdout 均相同）。
- b53_thread_sim 实测（31 轮交错 min）：q4/base = 1.0127/0.9817（噪声内），
  `--no-unroll` 慢 3.4–8.7%；**b53 已比 C 快 6.6–11.1%** —— 任务书"改善 ≥8%"
  的前提被实测推翻，已如实记录。
- 报告：`docs/reports/UNROLL-LICM2-REPORT.md`。

## 四、缺陷清账第一批（task-11）

- **s67_thread_elf（PE/wine 退出期 teardown flake）**：qlmc PE 1/200 rc=139、
  stage-0 PE 1/120；stdout 每次正确。夹具末尾加 `sleep_ms(30)`（**不放宽任何
  判据**），改后 400/400 + 200/200 + ELF 200/200 + native 200/200 全 rc=0；
  task-11 独立复测 1000 次全过。缺陷台账 `docs/reports/DEFECT-LEDGER-V563.md`。
- **irdiff 2 处判据假红**：t184 的 target_arch 折叠 mov 立即数、a64_fs_io 的
  `open` vs `openat` 内核 ABI；修复后自测 12 PASS。
- **bodydiff**：补上 `build/_qp.qex` 的生成步骤（stage-0 现编
  `bootstrap/parser/qlm_parse.qma`，不再依赖"来源缺失"的预构建产物）；
  顺带修复其缩进错误（`check_origin` 曾因此 FAIL）。
- **qlmc_coverage** 基线 72→74；**07-gaps §7.80** 记录 thread_start 12 条腿
  矩阵与 s67 缺陷根因/稳定化证据。
- **E-gate 八项实测**（在 v5.63 合入态）：elf_diff 323/0/4、lexdiff 604/0、
  parsediff 475/0、emitdiff 10/0、parallel_j4、thread_arg 矩阵全 rc=0 等，
  逐条见缺陷台账。

## 五、门禁与三端

### 5.1 门禁（release 提交 `149be914`，编译器 md5 `c0a5e94a`）

`python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/gate_v564c`
→ **24/24 PASS / 0 FAIL / 0 SKIP**（exit 0，head `149be914`，dirty=0，17:06→18:09 UTC）。
关键项：qlmc_test PASS=825 FAIL=0（38m38s）、elf_diff PASS=323 SKIP=4 FAIL=0、
gfx_test 25/1/0、bootstrap q1==q2 PASS、autovec 82/0/5、ucore PASS。
（首轮 `/tmp/gate_v564` 因并发 wine 前缀争用致 qlmc_test 挂起；在安静窗口独立复跑
qlmc_test PASS=825 FAIL=0 后重跑全套 24/24。）

### 5.2 自举与三端

- 自举：gate `q1==q2` PASS；合并链 `q2→q3→q4` 逐字节（`q3==q4=c0a5e94a`）。
- A64 12 级（`run_a64_gates.sh --qlmc build/qlmc.exe`）：**12 PASS / 0 FAIL / 0 SKIP**
  （`/tmp/a64_v564.log`，含 gfx 三端矩阵）。
- A64 执行级全量（`a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 4`）：455 例，
  **SAME 278 / ENV_DIFF 2 / A64_REJECT 89 / SKIP_BOTH 81 / SKIP_TIMEOUT 5，
  DIFF=0 / TIMEOUT=0 / EXEC_ERR=0**（`/tmp/sweep_v564.log`）。
- elf_diff 323 PASS / 4 SKIP / 0 FAIL（gate 内）。
- win 套件：v5.63 基线完整证据见 `THREEEND-V562-FULL.md`；本版改动集中在 x86-64
  发射期与 tests/docs，PE 语义由 qlmc_test 825/0 覆盖。

### 5.3 76 项 A/B（vs v5.63.0）

`docs/reports/PERF-V564.md`：中位 **0.997×**、几何 **0.976×**；b47/b85 **0.587×**、
b74 **0.766×**、b78 0.940×、b45 0.861×；初筛 6 项 >5% 经 min-of-15 复测后
**无 >2% 可判定回归**（b48 残留 +7.4% 为 80µs 基准噪声）；全表 Q/C 中位 **1.095×**
（v5.63 为 1.131×）、几何 1.069×。


## 六、已知问题与 v5.64.1 计划

1. **b33_startup**（task-4 复测 +348.6%，2.0µs→8.1µs）：init() 4 点全内联后
   3 份累加器落帧槽，尚未修；task-15（内联限流/帧槽约束）在 v5.64.1。
2. **b68_bit_matrix** 1.417×：根因 LICM/分配器 + vec push 快路径，归 task-10。
3. 17 项 +3–9.5% 小位移（task-4 §4.2，13 项两趟同向）：task-15 复查。
4. P-D 归纳强度削减（`i*C` 累加器）仍未实现（INDUCT-LEA-REPORT §1.4）。
5. task-9（AVXM 扩展/点积）、task-10（memvec）、task-13（性能回归门禁
   常备化）待后续版本。
