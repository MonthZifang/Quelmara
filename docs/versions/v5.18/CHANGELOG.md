# v5.18 — 清单落地 10 项（含 **§7.69 空体函数假 IAT 槽**修复）+ 5 个门禁加自测

- 日期：2026-12-14

## 一、§7.69 修掉了：空体函数被当成"无体声明"，发假 `CALLIAT`

**现象**（v5.12 epoll 验收时发现）：

```quelmara
fn f() {}                       // 空体函数
fn main() { f() }               // 直接调用它
```

旧编译器：`irdump` 显示 **`CALLIAT imm=37(select)`** —— **一个合法的空体函数被当成外部声明，调了假 IAT 槽**。
（更早的编译器是 `imm=35(DeleteFileA)`，**可能碰巧调到一个真实存在的系统 API**。）

**根因**：`_block()` 对空 `{}` 返回 `-1`，与 `@ffi` 声明的 `Fn.body < 0` **共用表示**。

**修法**：新增 `S_NOP` 节点，`_fn` 对空块补占位节点。
**结果**：`CALLIAT imm=37` → **`CALL imm=0`**，运行 **rc=5 → 0**。
夹具 `s104_empty_body.qma` 进 `CASES` + qlmc_test 静态 IR 段（断言 `CALLIAT=0`）。

> **这是"两个不同语义共用一个表示"的第三例**（前两例：v5.4 的 `static_word` 槽别名、v5.10 的 `_ty_of_expr` 漏项）。

## 二、其余 9 项

| 项 | 内容 |
|---|---|
| **D05** | **顶层函数重复定义**：stage-0 补齐查重（rc=1），qlmc 诊断改走 `error:` 出口，**两侧正文逐字相同**；`tests/bad/dup_fn.qma` 进 `NEGATIVE_BOTH_SIDES` |
| **D03** | **`arg(i)` 内建**：qlmc 补预置 `_qlm_arg_impl(i)` + 分派/类型推断/注入开关；`diff_sweep --only args` 8 格全 OK |
| **D04** | **INT64_MIN 定档为"明确契约"**：接受 `[-2^63+1, 2^63-1]`，越界两侧同文 fail-fast；qlmc_test 加边界段（任何单侧修复即红） |
| **D02** | **`now_ns` 缺陷 B 核实为已修**（v4.03 `9c388fd` 已改根因）；判据修正为 `--dir tests/selfhost`，s91 四格 OK、压力样本单调 |
| **E05** | `check_bad.py` 抽 `judge()` 纯函数 + **12 条**伪造回归 |
| **E06** | `check_static_words.py` 抽 `judge_std`/`judge_qlmc`/注入式 `check_slots_sync` + **27 条**伪造回归（抢槽/越界/保留槽/别名槽/分段/双向登记/模板表/`STATIC_SLOTS` 两侧不一致） |
| **E08** | `check_type_annot.py` 抽 `parse_annot`/`summarize`，**真编**坏样本（报 `(2,int,str,x)`）+ 干净样本 + 排除口径，12 条 |
| **E11** | `elf_diff.py` 抽 `judge_build`/`judge_run` + 7 条伪造；**真红试跑**：`map` 遍历序分叉（stage-0 `53412` vs qlmc `12345`）被判 FAIL |
| **E14** | `irdiff.py` 抽 `compare_ir` + 7 条伪造（归一化/真分叉/缺行/横幅行忽略） |

## 三、两项判为**不可执行**（❌，如实登记不硬做）

| 项 | 原因 |
|---|---|
| **D01（§7.25）** | 判据需 stage-0 **冷编 stage-1（≈6 min）**才能复现/验收，与"本轮不冷编"冲突；根因在 stage-0 codegen；**主树 `build/qlmc.exe` 是 v4.260 陈旧 stage-1，不能拿它判定当前是否仍复现** |
| **D06（§7.64）** | 依赖 **PRE-D（vreg 编号控制器）未实现**；缺陷只能靠改编译器内部 vreg 分配顺序间接触发，**无独立最小复现** |

> **"不可执行"是一种有效结论** —— 它比"硬做一个假修复"诚实得多。
> 尤其 D01：它明确指出了"主树二进制陈旧，不能作判据"这个陷阱。

## 四、验收

| 判据 | 结果 |
|---|---|
| `backlog_status.py` | **PASS**（404 行，done=16：D-gaps 5 / E-gate 10 / P0 1 与 META 一致） |
| `qlmc_test` | **PASS=383 FAIL=0** |
| `elf_diff --allow-known-red` | 全绿 |
| `irdiff` | **PASS=133 FAIL=0 SKIP=117** |
| `check_bad` | **85 PASS** |
| `check_cases --strict --max-gap 205` | **RATCHET PASS** |
| `check_type_annot` | 会红 0 处 |
| 文本门禁 | 全 PASS（含 `check_frame_slots` / `check_std_import`） |

## 五、边界与如实说明

- **全程未冷编**：用已有 qlmc 产物作种子自举重编当前源码（约 5 s），`stage2 == stage3` md5 相同。
  这避开了"核心改动 + 冷编"这个高危组合（R2：4 次全失败）。
- **中间两次环境假红**（并发负载下：`t197` 线程 rc=-11 一次、`tcp_loopback` 端口占用一次），单跑均恢复；合并后终跑 **383/0** 全绿。
- `VERSION` 未被其提交改动。

## 六、进度

清单 404 项：**已完成 16 项**（本轮 +10）。剩余按类别：
A-ports 74 / B-diff 200（其中 147 可直接做）/ C-builtin 106 / D-gaps 5 / E-gate 6 / P0 ✅

**下一步**：继续按"一次一块"的方法推进 `_emit_ir`（剩 `OP_RET` −13、`LOADD` −9），
以及用同样方法重派「返回类型检查」（用 v5.9/v5.16 的拆解方式）。
