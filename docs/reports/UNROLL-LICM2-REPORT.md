# UNROLL-LICM2-REPORT —— 循环展开基础设施补强（形参界 / A/B 开关 / LICM 审计）

- 日期：2026-12-17（UTC）
- 任务：共享板 `task-8`
- 目标锚：性能向 C 持平 + LICM/循环展开基础设施（lead 点名的 ②）
- 状态：**方案（R2，先写方案再改代码）**
- 写入范围：`bootstrap/qlmc/qlmc.qma`、`tests/`、`tools/qlm_licm_audit.qma`（只读接入）、
  `tools/dev/`（新增门禁脚本）、`docs/reports/`；`docs/README.md` 仅加一行报告索引
  （`check_docs` 的索引完整性硬要求）

## 0. 开工前现状核实（与任务书前提的差异）

任务书的前提是"形参界循环不在展开器形状内"。**实测不是这样**：

- `bootstrap/qlmc/qlmc.qma` 的 `_unroll_try_varhi` 自 **v5.58（commit `2ed033f6`，
  共享板 task-41）** 起就存在，识别 `for i in <int 字面量 lo>..<int 变量 hi>`，
  发射形状是"0 次守卫 → 底测 4× 主循环 → 尾部标量循环"；
- 对应夹具 `tests/unroll_var.qma` 已登记进 `tests/qlmc_test.py` 的 `CASES`；
- 对应报告 `docs/reports/UNROLL-VAR-REPORT.md` §6 已如实记录"**没有 `--no-unroll`
  开关**"、"`while` 计数循环不识别"；
- `docs/07-gaps.md` §5 L1036 与 `docs/reports/UNROLL-REPORT.md` §6.8 仍写着
  "形参界不在形状内 / 无 `--no-unroll`" —— 是**文档漂移**，不是代码缺口
  （UNROLL-VAR-REPORT §6.8 自己就写了"台账未同步"）。

因此本任务的范围按**真实缺口**重排，不重复实现已有的 varhi 展开：

1. 把"形参界展开"的**安全判据补齐并写成可执行的证明**（上界入口冻结、非负、
   无副作用、无 break/continue/return；任一条不满足**一格 IR 都不改**），
   并把"上界被写 / 别名 / break-continue"这些边界做成夹具钉住；
2. 补 **`--no-unroll` / `--no-licm`** 两个 CLI 开关（任务书明确缺失）；
3. 让**展开后的 4 份副本复用同一份外提值**（任务书 1c）：当前 LICM 的
   "单次使用"限制会让展开体里 4 份相同的不变量算术（尤其强度削减后的
   `BINI`）每轮重算；这一项用"多使用者外提 + 等价指令共享"在 LICM 侧收口；
4. `tools/qlm_licm_audit.qma` 接入常备门禁 + `opt_diff_fuzz` 的 licm/nest
   覆盖率纳入报告；
5. b53_thread_sim 的两趟 A/B 与 76 项全表回归，**如实记录** 8% 目标能不能达到。

## 1. 判据与基线定义（避免"基线"歧义）

任务书写"开关关闭时产物必须与基线逐字节相同"。本报告把"基线"拆成三条可执行判据，
全部实跑、不手写数字：

| 判据 | 定义 | 做法 |
|---|---|---|
| B1 非命中惰性 | 编译器默认开与开关关闭，对**不命中该 pass 形状**的程序产物逐字节相同 | 同一编译器 `--no-unroll` / `--no-licm` 与默认各编一次，全量夹具 + 76 bench 比较 |
| B2 pass 编译掉基线 | 把该 pass 的调用从源码里编译掉（参考编译器 `ref`），与 `--no-<pass>` 产物比较 | 复制 `qlmc.qma`，把 `_no_unroll()` / `_no_licm()` 改成恒返回 1，用同一编译器编出 `ref`；两者产物必须逐字节相同 |
| B3 默认不变 | 新编译器**默认**产物与 master 基线编译器（`build/qlmc.exe`，md5 记录）比较 | 命中新共享逻辑的形状允许差异（逐条列出 + 运行时 stdout/rc 相同），其余必须全等 |

## 2. 实施步骤（每步一个 commit）

| 步骤 | 内容 | 判据 |
|---|---|---|
| S1 | 本方案 | 本文件 commit |
| S2 | `--no-unroll` / `--no-licm`：`SW_TARGET` bit 23/24、读写函数、CLI 解析、usage；`_lower_for_range` 与 `_opt_licm` 入口门控 | 编过；开关幂等；不传开关时产物与 S1 逐字节相同 |
| S3 | LICM 多使用者外提 + 等价指令共享（任务书 1c） | 微基准 IR：展开体每份的 `BINI` 消到每轮一次；`--no-licm` 下与 master 产物逐字节相同 |
| S4 | 夹具：`tests/loop_unroll_param.qma`（正向/边界）、`tests/loop_unroll_neg.qma`（负向） | 登记 CASES；stage-0 vs qlmc stdout/rc 一致；负向形状默认与 `--no-unroll` 产物逐字节相同 |
| S5 | `tools/dev/gate_licm.py`：audit 工具 off/on JSON 审计 + print/syscall clobber 扫描 + `--no-licm` A/B | 脚本 rc=0；审计工具确实看到 LICM 命中（非空跑） |
| S6 | `opt_diff_fuzz --coverage` 的 licm/nest 命中率纳入报告 | 表格来自实跑 stdout |
| S7 | 编译、自举不动点、B1/B2/B3、76 项全表 A/B、b53 两趟 A/B、三端夹具 | 逐项证据 |
| S8 | 本报告定稿 + `docs/README.md` 索引登记 | `check_docs` / `check_cases` 通过 |

## 3. 风险与失败方向

- 展开/ LICM 都只在**发射前**做判定，认不出就回退原路径；新增形状的失败方向是
  "少优化"，不是"错码"；
- LICM 多使用者外提必须**全部使用点都在循环内且在定义之后**才允许，否则回退；
- 开关关闭必须回到 master 的已证路径；任何一项 B1/B2 不满足就不合入；
- 76 项全表任何 >2% 的真实回退 → 回退对应子步，不把回归留给下一个人。

## 4. 待填证据（S2–S8 完成后）

本节在实施后逐项替换为实跑命令、md5/大小、stdout/rc 与 A/B 表；数字只从实跑
stdout 取，不手写。
