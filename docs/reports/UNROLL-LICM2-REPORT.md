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

|| 判据 | 实现 |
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
| `f504ab11` | 本方案（R2） |
| `b15ddd46` | 开关 bit 23/24 + 掩码 + 展开/LICM 门控 + LICM 多使用者/等价共享 + 上界被写拒展开 |
| `24b7e7c4` | 正/负夹具 + `tests/unroll_ab_test.py` + `tests/licm_audit_test.py` + `irdump` 吃开关 |
| `a54a31ca` | 门禁脚本自检/`--alloc` 路径 + `docs/README.md` 索引 |

## 4. 门禁与自举（待填）

## 5. b53_thread_sim 两趟 A/B（待填）

## 6. 76 项全表 A/B（待填）

## 7. 三端夹具与全量门禁（待填）

## 8. 根因与结论（待填）

## 9. 复现命令（待填实测结果后固化）

```bash
cd /root/Quelmara/wt-unroll-licm
export WINEDEBUG=-all
# 0) 编译器：v5.63.0 发布编译器编本分支源码 → q3；q3 编源码 → q4；q4 编源码 → q5
wine /root/Quelmara/Quelmara/build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8/q3.exe
wine /tmp/ul2t8/q3.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8/q4.exe
wine /tmp/ul2t8/q4.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ul2t8/q5.exe
cmp /tmp/ul2t8/q4.exe /tmp/ul2t8/q5.exe
cp /tmp/ul2t8/q4.exe build/qlmc.exe
# 1) 夹具与门禁
python3 tests/unroll_ab_test.py --qlmc build/qlmc.exe --base /root/Quelmara/Quelmara/build/qlmc.exe
python3 tests/licm_audit_test.py --qlmc build/qlmc.exe
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
# 2) B2 参考编译器（pass 编译掉）与全语料逐字节：/tmp/ul2t8/refs.py + corpus_ab.py
# 3) 76 项全表 A/B
python3 tools/dev/ab_bench.py --compiler /root/Quelmara/Quelmara/build/qlmc.exe \
        --compiler build/qlmc.exe --c --reps 5 --jobs 8
# 4) b53 两趟 A/B
python3 /tmp/ul2t8/b53_ab.py b53_thread_sim 31   # 跑两趟
# 5) opt_diff_fuzz 覆盖率
python3 tools/dev/opt_diff_fuzz.py --coverage 20 --only licm,nest --qlmc build/qlmc.exe
```
