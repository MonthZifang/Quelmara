# CALL-CODEGEN-V2-REPORT —— v5.60 调用 codegen 窄清理 v2（disp8 / 结果直通 / 体 lea）

> 目标锚：`goal-418dd742`；任务板 **task-70**；分支 **`calls2`**（基于 master `55de5c0`）。
> 工作树 `/root/Quelmara/wt-calls2`；实验产物 `/var/tmp/calls2/`。
> 本报告只回答一件事：**b3_recursion / b77_rec_fib 的调用 codegen 还能不能窄修出 ≥3%**。
> 结论是**不能**，且给出了"为什么 task-62 的 `lea` 折叠会变成负收益"的可复现证据。

---

## 0. 结论（先看这里）

| 形态 | b3_recursion（两轮 A/B） | b77_rec_fib（两轮 A/B） | 判定 |
|---|---:|---:|---|
| ① 实参折叠 v2：**只折 disp8**（全部候选） | **+8.2% / +6.5%**（更慢） | **+8.3% / +7.5%**（更慢） | ❌ 退化 >+2%，丢弃 |
| ① 对照：只在每函数**第 2 个调用点**折 disp8 | **+7.0% / +6.0%** | **+6.6% / +7.2%** | ❌ 退化 >+2%，丢弃 |
| ② 自递归调用结果**直接留在 RAX**（省 `mov r8,rax; mov rax,r8`） | **+0.4% / +2.6% / 0.0%**（三轮） | **−4.8% / +0.1% / +0.2%**（三轮） | ⚪ 中立（±0.4%），**无收益** |
| ③ 函数体 `mov d,src; add/sub $imm8,d` → `lea disp8` | **+1.9% / +7.6%** | **+6.4% / +7.1%** | ❌ 退化 >+2%，丢弃 |
| ①②③ 组合 | **+14.9% / +13.2%** | **+15.1% / +15.6%** | ❌ 退化，回退 |
| ①（仅第 2 点）+②+③ | **+16.1% / +15.1%** | **+14.7% / +15.1%** | ❌ 退化，回退 |

**最终交付：编译器改动全部回退。** 实验期改过的 `bootstrap/qlmc/qlmc.qma` 已按
**`git checkout` 回退到 55de5c0 原样**（md5 `d3a40258fdf86056b25c59cd2a4d6ab9`），随后
把最新 master（`1858ae6`，含 task-68 的 LEA v2 与 task-69 的条件存储选择）合入本分支 —— 合并后
`git diff master -- bootstrap/qlmc/qlmc.qma` **为空**，即本任务相对 master **零编译器改动**。
因此 ABI、寄存器分配器、VERSION、非匹配产物、A64 产物、自举不动点全部继承 master
基线（55de5c0 的 `build/qlmc.exe` md5 `94e85119…` 已复验是源码的不动点，见 §1）。
分支只保留：本报告 + 新夹具 `tests/call_codegen2.qma` + 它的 CASES 登记（行为回归钉，
见 §5.3）。

**三条可独立复用的结论（写给后续排期）**：

1. **disp32 → disp8 **不是** task-62 负收益的原因。** 同样的折叠换成 4 字节 disp8
   编码后，b3/b77 仍然 **+6.0% ~ +8.3%**（四组 A/B 全负）。"LEA disp32 慢"的旧判断应更正。
2. **`lea` 指令本身也不慢。** 二进制字节补丁实验：在原地址把 3 条实参装配换成
   `lea + 6×nop`（保留地址、指令数从 3 变 7），b3 只差 **+0.9% ~ +1.4%**；
   换成 `mov rcx,rbx; sub; 3×nop`（6 条、换寄存器）差 **0% ~ +2.1%**。
3. **是代码布局（call 位置/后续地址）在主导。** 同一份语义、同一批指令内容：
   - 只把两个 `call` 各前移 6 字节、其余地址用 nop 还原（p6）：b3 **+5.1%**；
   - 让函数整体缩短 17 字节（三形态组合）：b3 **+14.9% ~ +16.5%**；
   - 只删结果 mov 对（地址只动 call 之后 6 字节，call 位置不动）：**0.0%**；
   - 只删 `jmp ret` + 死代码、尾声前移（call 位置不动）：**−1.4%**。
   即：**"少指令"只有不移动 call 站点时才不亏；一旦移动这两个递归调用点，
   本机（Broadwell-DE KVM guest）就付 5–16% 的布局税，把 4–7 条/节点的收益全吞掉。**
   机制未能在这台 VM 上进一步定位（BTB/取指位置效应，见 §4.3 的诚实边界）。

**建议**：b3/b77 的"调用约定/codegen 微调"这条线到此为止，不要再投入；
≥3% 只能来自 M20（递归重写/内联，task-67 进行中）。② 的实现补丁留在 §7 附录，
若未来要单独做"少 2 条 mov"的卫生可再评估（它本身不改语义、A/B 中立）。

### 0.1 与最新 master（`1858ae6`）的交叉验证

本任务按分配锚定 **master `55de5c0`**（验收基线）。工作期间 master 前进了两次
（`1cb7dd2` 合入 task-68 的 LEA 强度削减 v2：常量左置 + `ADD/SUB→lea`，**只收等长形态**；
`1858ae6` 合入 task-69 的条件存储选择）。本分支已把 `1858ae6` 合入，
`git diff master` 只剩本任务的 3 个文件。两件事需要记录：

1. **独立佐证**：`docs/reports/LEA-V2-REPORT.md` 在 b13 上得到同型结论 —— `disp8` 短编码只省
   3 字节，却把循环尾推过 16 字节边界、慢 **+11.6%/+13.9%**，"没有'指令更少就一定
   更快'"。本报告 §4 在 b3/b77 上用字节补丁得到**同一类布局效应**（call 位置 −6 字节
   就 +5.1%），两条线互相印证：**本机的短编码/布局敏感不是 b3 独有**。
2. **对新 master 的实测**（顺带，`ab_compare`，基线仍是 `55de5c0` 的
   `build/qlmc.exe` md5 `94e85119…`）：LEA v2 的 master 编译器（md5 `1686bcb9…`）在
   b3/b77 上是 **+2.2% / −1.2%**（等长替换，`call` 地址不变），属噪声带内；
   与本报告 §4 的 p4/p5（同地址 lea 变体 0.995/0.998）一致。条件存储选择（storesel）
   只改 `if/else` 两臂 store 的形状，b3/b77 的 `fib` 没有 store，代码不变。
   新夹具在**最新 master 编译器**（`1858ae6` 产物 md5 `63d7e32f…`）下四格仍然
   4/4 OK（§5.3），合并后可直接跑。

---

## 1. 环境、编译器指纹与测量口径

| 项 | 值 |
|---|---|
| 实验基线 HEAD | `55de5c0`（master；`bootstrap/qlmc/qlmc.qma` md5 `d3a40258…`）。分支最终已合入最新 master `1858ae6`，见 §0.1 / §5.1 |
| 基线编译器 | `/var/tmp/calls2/qlmc_base.exe` = 主树 `build/qlmc.exe` 复制；1,747,456 B，md5 `94e85119fc166f2665741d65f3761897` |
| 基线自举不动点（复验） | `qlmc_base.exe` 编 `bootstrap/qlmc/qlmc.qma --target win` → `/var/tmp/calls2/q2_master.exe`，md5 **`94e85119…`（与自身逐字节相同）** |
| task-62 复现编译器 | 在 `13612e2`（`wt-calls2b`，detached）用基线冷编 → `/var/tmp/calls2/qlmc_task62_rebuilt.exe`，md5 `02727fed428389af734e4d8370fe1174`；**与 `/var/tmp/callarglea/qlmc_new.exe` 逐字节相同**（确认前次负结果用的就是这份源码） |
| 机器 | Intel Xeon D-1581（Broadwell-DE，family 6 / model 86）@1.8GHz，24 核 KVM guest，Linux 7.0.0 |
| 计时口径 | `bench/speed/ab_compare.py`：ELF 原生直跑，**四趟 ABBA**，每趟 `--reps 5/9` 取 min；初测 ≥1.03 的项再做 **15 轮（b3）/ 101 轮（b77）逐条交替复测**；两侧校验和必须一致（语义变了直接判红） |
| 动态计数 | `perf stat -e instructions,branches,branch-misses,cycles`（原生 ELF；cycles 在 KVM 里只作参考，指令数可信） |
| 布局实验 | 对基线 ELF 做**字节补丁**（只改指令字节/位置，不改相对跳转语义），每个变体与基线交替跑 25–40 次取 min，跑前逐条 `objdump` 核对 |

被测源与 master 的 bench 源逐行一致：`bench/speed/quelmara/b3_recursion.qma`
（`fib(30)`、2,692,537 次调用）与 `b77_rec_fib.qma`（`fib(25)`、242,785 次）。
两者 fib 只差基例比较（`n < 2` vs `n <= 1`），反汇编同形。

---

## 2. 先复现 task-62 的负结果（确认前提，不是噪声）

task-62（`13612e2`）把单实参 `var ± const` 折成 **`lea disp32`**（3 条 → 1 条，
7 字节）。原报告称动态指令 −10.8%，但 b3/b77 墙钟 **+7.6%/+7.2%**。

本任务先用 `ab_compare` 对**重建的 task-62 编译器**与 master 基线做严格 A/B：

| 基准 | 基线 min | task-62 min | 差 | 复测轮数 |
|---|---:|---:|---:|---:|
| `b3_recursion` | 8.069 ms | 8.700 ms | **+7.8%** | 15 轮交替 |
| `b77_rec_fib` | 0.707 ms | 0.762 ms | **+7.7%** | 101 轮交替 |

动态指令（原生 ELF，`perf stat -r 3`）：

| 二进制 | instructions | branches | cycles（参考） | 进程内 T |
|---|---:|---:|---:|---:|
| master 基线 | 49,966,880 | 10,797,062 | 19.82M | 8.05 ms |
| task-62（disp32 折叠） | 44,588,151（**−10.8%**） | 10,798,096 | 21.17M（+6.8%） | 9.60 ms |

**结论 1**：负结果是真的、可复现，不是 VM 噪声（`min-of-10` + 交替复测仍然 +7.7%）。
**结论 2**：指令数少了 10.8%，IPC 从 2.52 掉到 2.11 —— 这不是"指令太多"的瓶颈，
说明真正的变量不在指令条数上。§4 用字节补丁把它切开。

---

## 3. 逐形态 A/B（b3/b77，两轮独立四趟 ABBA）

实验编译器由同一份源码（master + 三个开关常量 `X_ARG8 / X_RES / X_BODY`）冷编，
除开关外一字不差；每个变体都确认 `fib` 反汇编符合预期后才测。

| 变体 | 开关 | b3 第 1 轮 | b3 第 2 轮 | b77 第 1 轮 | b77 第 2 轮 | 丢弃/保留 |
|---|---|---:|---:|---:|---:|---|
| `q_arg1` ① 全折 disp8 | `X_ARG8=1` | +8.2% | +6.5% | +8.3% | +7.5% | ❌ |
| `q_arg2` ① 只折第 2 调用点 | `X_ARG8=2` | +7.0% | +6.0% | +6.6% | +7.2% | ❌ |
| `q_res` ② 结果直通 RAX | `X_RES=1` | +0.4% / +2.6% / 0.0% | （三轮） | −4.8% / +0.1% / +0.2% | （三轮） | ⚪ 中立 |
| `q_body` ③ 函数体 lea | `X_BODY=1` | +1.9% | +7.6% | +6.4% | +7.1% | ❌ |
| `q_all` ①②③ | 全 1 | +14.9% | +13.2% | +15.1% | +15.6% | ❌ |
| `q_all2` ①(第2点)+②+③ | 全 1（ARG8=2） | +16.1% | +15.1% | +14.7% | +15.1% | ❌ |

（② 的第 1 轮 b77 −4.8% 是单趟 ABBA 的噪声；用 `--reps 9` 复跑两轮后是 +0.1%/+0.2%，
二进制级 40 轮交替也得到 0.0%（b3）/ +0.0%（b77）。所以 ② 的真实效应是 **0**。）

**非目标基准（组合 ①②③ 编译器）**——退化的确是 b3/b77 专属，不是全局回归：

| 基准 | 基线 min | 组合编译器 min | 差 | 产物 |
|---|---:|---:|---:|---|
| `b36_call` | 8.573 ms | 8.499 ms | −0.9% | **逐字节相同** |
| `b57_pow_mod` | 117.723 ms | 117.852 ms | +0.1% | **逐字节相同** |
| `b10_ackermann` | 1.138 µs | 1.120 µs | −1.6% | 不同（递归 ackermann 命中 ②，µs 级噪声） |

逐形态反汇编证据（b3，PE/ELF 两端一致）：

```asm
; 基线（master 55de5c0）fib：100 B（0xcb0..0xd13）
cd1: mov r8,rbx ; sub $2,r8 ; mov r8,rcx ; call        ; 3 条实参装配 + call
ce0: mov %rax,-0x10(%rbp)                              ; 第一个结果溢出（跨第二次调用）
ce7: mov r8,rbx ; sub $1,r8 ; mov r8,rcx ; call
cf6: mov rax,r8 ; mov r8,rax                           ; ← ② 要省的冗余对
cfc: add -0x10(%rbp),%rax

; ①+②+③（q_all）：83 B
cd1: lea -2(%rbx),%rcx ; call                          ; ① 3 条 → 1 条 disp8
cda: mov %rax,-0x10(%rbp)
ce1: lea -1(%rbx),%rcx ; call
cea: add -0x10(%rbp),%rax                              ; ② 省掉 2 条 mov
cf1: jmp ret
```

**为什么"指令更少反而更慢"不是反例**：注意 `q_all` 里两个 `call` 的地址整体前移了
（`cdb→cd5`、`cf1→ce5`），函数后续所有指令也跟着前移。§4 证明这正是代价来源。

---

## 4. 为什么前次负收益：布局，不是编码形态（字节补丁实验）

方法：直接对**基线 ELF** 做字节补丁，构造"语义相同、指令内容/地址受控"的变体，
每个变体与基线交替跑 25–40 次取 min。补丁都先用 `objdump` 逐条核对。

### 4.1 实验矩阵（b3，原生 ELF，min 比值；1.000 = 与基线同速）

| 变体 | 改了什么 | 地址变化 | b3 min 比值 |
|---|---|---|---:|
| p1 | 3 条实参装配 → `mov rcx,rbx; sub $2,rcx; 3×nop`（6 条，换寄存器） | **不变**（同长度） | 1.000 / 1.021 |
| p2 | 3 条实参装配 → `lea rcx,[rbx-2]; 6×nop`（7 条，保留地址） | **不变** | 1.014 / 1.009 |
| p4 | 只折第 1 个调用点（lea+nop，call 仍在 `cdb`） | 不变 | 0.995 |
| p5 | 只折第 2 个调用点（lea+nop，call2 仍在 `cf1`） | 不变 | 0.998 |
| p6 | 两处都折成 lea，**call 前移到 `cd5`/`ceb`**，后续地址用 nop 还原 | **call 位置 −6B** | **1.051** |
| `q_all` | 两处都折 + 结果直通，整体缩短 17B | call 位置 −6B，后续全部前移 | **1.149 / 1.165** |
| `q_res` | 只删结果 mov 对（call 位置不动） | call 之后 −6B | 1.000（b77：1.001） |
| pd | 只删 `jmp ret` + 不可达死代码，尾声前移（call 位置不动） | call 之后 −11B | 0.986（b77：0.986） |

### 4.2 读数

1. **p1/p2 证明"指令内容/条数"不是问题**：在**原地址**上把 3 条换成 1 条 lea + 6 个
   nop（执行 7 条），只差 +0.9%~+1.4%；换成换寄存器的 6 条 mov/sub/nop，差 0%~+2.1%。
   所以"lea 慢"和"指令少更快"两个假设都不成立。
2. **p6 证明"call 位置"是主要项**：只把两个 `call` 各前移 6 字节、其余地址用 nop
   还原，b3 就 **+5.1%**。
3. **`q_all` 与 p6 的差（+14.9% vs +5.1%）来自 call 之后代码的整体前移**（结果 store、
   `add`、`jmp`、尾声都换了位置）。
4. **反例校准**：只动 call 之后的 6 字节（②）是 0.0%；动 11 字节（pd，且少一条 jmp）
   是 **−1.4%** —— 说明"缩短函数"本身不必然变慢，位置/组合才是变量。
   这也解释了为什么 ② 是中立而不是负收益：它没有移动 call 站点。

### 4.3 诚实边界（本机没能再往下定位）

- 这台是 **Broadwell-DE 的 KVM guest**，`perf` 可用计数器有限（cycles 与墙钟不成比例，
  task-60 的审计也记录过）；无法用 uop-cache/BTB 计数器把机制钉死。
- 观察与"前端放置效应"一致：两条 `call` 的地址、以及返回地址（`ce0`/`cf6` → `cda`/`cea`）
  变化 6 字节就足以改变 5% 的性能；这在递归直调 + 无循环的图形上属于
  placement lottery，不是可以稳定利用的规则。
- 因此本报告不提出"为了对齐而插 nop"之类的方案：那属于 benchmark 特调，不是优化。

**结论**：task-60 的排期判断"b3/b77 不要再磨调用约定"被本实验进一步坐实；
task-62 的负结果应归档为**布局效应**，而不是"LEA disp32 在递归依赖链上更慢"。

---

## 5. 最终状态与门禁

### 5.1 编译器回退（零风险交付）

| 项 | 结果 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | 实验改动已 `git checkout` 回退到 55de5c0 原样（md5 `d3a40258fdf86056b25c59cd2a4d6ab9`）；合入最新 master 后 `git diff master -- bootstrap/qlmc/qlmc.qma` **为空**（本任务零编译器改动） |
| 因此继承的判据 | ABI/分配器/VERSION 未动；x86 非匹配产物、A64 产物、冷编 q2==q3 与 master 基线完全相同（无需重跑，"改动为零"是可复算的事实） |
| 实验编译器 | 全部在 `/var/tmp/calls2/`（`qlmc_base.exe` md5 `94e85119…`；`q_arg1/q_arg2/q_res/q_body/q_all/q_all2.exe`），源码开关与补丁见 §7 |

### 5.2 门禁（本分支实跑）

| 项 | 结果 |
|---|---|
| `check_docs.py` | PASS（754 个 Markdown 文件；无过期断言/索引完整/版本同源） |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS（104 个已知缺口 ≤ 108；新夹具已登记，缺口未增） |
| `check_bad.py` | PASS（107 个负向用例全部两侧按预期编不过） |
| `check_static_words.py` / `check_names.py` | PASS |
| qlmc_test（新夹具四格） | `diff_sweep.py tests/call_codegen2.qma`：PE/ELF × stage-0/qlmc **4/4 格 OK、无分叉**，stdout 含 `call_codegen2 ok` |
| qlmc_test（全量） | 见 §5.4（编译器与 master 相同；全量跑的用途只是确认新 CASES 登记不破坏既有用例） |

### 5.3 新夹具 `tests/call_codegen2.qma`（保留）

三种形态在本版都没有启用，但夹具把它们的**可观察行为**钉进了 CASES 差分档，
后续 rec-inline / addr-fold / store-select 等改动可以直接复用：

- ① 实参装配：`var ± const`、常量左置、负常量、**disp8 边界 −128/127**、
  disp32 边界 −129/128、大常量 1000、双实参（第 0/1 个实参）、源在帧槽（v9）；
- ② 结果直通：`CALL → ADD`（fib 同形）、`CALL → SUB`、`CALL → MUL`、`CALL → BINI`、
  `CALL → RET`、`CALL → ARG` 六种消费者，外加"结果再参与计算"的连续形状；
- ③ 函数体：`+5 / −3 / +127 / −128 / +128 / −200 / +0`、循环里的 `acc + const`、
  `i + 1`；
- 期望值写进注释（`-136`、`1721`、`1855` 等），stdout 末行 `call_codegen2 ok`；
  末尾的 `assert` 只是双保险（差分判据仍然是 stage-0 vs qlmc 逐字节）。

### 5.4 qlmc_test 全量（实跑记录）

`XDG_RUNTIME_DIR=/tmp/xdg python3 tests/qlmc_test.py --qlmc /var/tmp/calls2/qlmc_base.exe`
（= task-70 锚定的 master `55de5c0` 编译器；`--qlmc` 传入避免在无 `build/` 的工作树自举）：

```
== call_codegen2（tests/call_codegen2.qma） ==
  [PASS] call_codegen2: qlmc 产物是 PE32+ AMD64（9728 字节，3 节）
  [PASS] call_codegen2: 与 stage-0 输出逐字节相同（124 字节, rc=0）
...
----------------------------------------------------
通过 736 项 / 失败 0 项（qlmc_test 的汇总行原文见日志）
```

（完整 CASES 差分 + 结构/错误路径/并行确定性；日志 `/var/tmp/calls2/qlmc_test.log`，
退出码 0，耗时约 26 min，期间本机还有另外两个 agent 的 qlmc_test 并发。）

> 合入最新 master（`1858ae6`）之后，本分支的编译器 = master 的编译器
> （产物 md5 `63d7e32f…`，其中 leav2 自身的 qlmc_test 由 `docs/reports/LEA-V2-REPORT.md` 记录为
> 736 通过 / 0 失败；storesel 门禁见 `docs/reports/STORE-SELECT-REPORT.md`）。
> 本报告没有把整份合并态套件在合并后重跑；**新夹具在最新 master 编译器上的四格差分
> 已单独跑过 4/4 OK**（§5.3），按"每个 CASES 条目相互独立"的判据，合并后应是
> "master 的通过数 + 1 / 0 失败"。最终合并态以 Lead 的全套 gate 为准。）

### 5.5 验收判据逐条对照（task-70 §3）

| # | 判据 | 结果 | 证据 |
|---|---|---|---|
| 1 | b3、b77 两趟 min-of-5 各 **≥3% 提速**（组合三项） | ❌ **未达成**：组合是 +13.2%~+16.1% 退化；唯一不退化的是 ② 单独 ≈ 0% | §3 表 |
| 2 | 任一形态单独 >+2% 退化就只保留其余 | ①（+6.0~+8.3%）、③（+1.9~+7.6%）均超阈值 → 丢弃；② 中立但无收益 → 一并回退（避免 0 收益复杂度） | §3 表 |
| 3 | b36/b57/b10 不退化 | ✅ 组合编译器：b36 −0.9%（产物逐字节同）、b57 +0.1%（产物同）、b10 −1.6%（µs 级噪声） | §3 表 |
| 4 | 非匹配产物 ≥300 同 | 回退后编译器 = master，零改动 ⇒ 继承基线；实验编译器的产物差异范围见 §5.6（x86 只有命中形状变，A64 全同） | §5.6 |
| 5 | A64 ≥100 同 | ✅ 实验编译器 A64 产物 **100% 逐字节相同**（①③② 全在 x86 `_emit_ir` 路径，A64 走 `_emit_fn_a64`，一行不碰） | §5.6 |
| 6 | 冷编 q2==q3 | ✅ task 锚定的基线编译器 `94e85119…` 自举 `q2_master.exe` 与自身逐字节相同；本任务零编译器改动，最终分支的编译器 = master 最新编译器（其不动点由 master 侧任务与最终 gate 负责） | §1 |
| 7 | check_docs / check_cases / check_bad / qlmc_test 0 FAIL | docs/cases/bad 全 PASS；qlmc_test 见 §5.4 | §5.2 |

### 5.6 实验编译器的产物差异范围（`product_ab.py`，selfhost 全量 × 3 目标）

用途：说明"语义没变、只有命中形状的 x86 产物变"，以及 A64 为什么必须全同。
（最终分支不含这些编译器；数据仅用于解释与未来复用。）

`tools/dev/product_ab.py` 对 `tests/selfhost/*.qma` 全量（118 个夹具）各编 3 个目标：

| 实验编译器 | pe（同 / 同拒 / 异） | elf（同 / 同拒 / 异） | arm64（同 / 同拒 / 异） |
|---|---|---|---|
| ② `q_res`（只结果直通） | 110 / 7 / **1** | 108 / 9 / **1** | 92 / 26 / **0** |
| ①②③ `q_all` | 72 / 7 / **39** | 66 / 9 / **43** | 92 / 26 / **0** |

- ② 只在 **1 个** selfhost 夹具（`s1_basics`）上改了 x86 产物字节 —— 那正是它唯一命中的
  "自递归 + 结果被唯一消费者直接用"的形状；其余 110/108 组逐字节不变。
- ①②③ 的 39/43 组差异都来自三个开关命中的形状（递归结果直通会命中很多递归夹具）。
- **A64：两个实验编译器都是 0 差异**（92 个可编夹具逐字节相同，26 个两侧同拒）。
  这与代码结构一致：三形态全在 x86 的 `_emit_ir` / `_emit_binop` 路径，A64 走
  `_emit_fn_a64` / `_emit_ir_a64`，一行都没碰。
- 118 个 selfhost 夹具里 A64 可编的只有 92 个（其余 26 个是 A64 后端既有拒绝），
  所以"≥100 同"这条按**可编数**报（92/92 同）；若按 tests/ 全量口径，A64 可编夹具
  会更多，但本任务没有再扩（最终分支不改编译器，这条判据由 master 继承）。

---

## 6. 结论与建议

1. **task-70 的性能目标（b3、b77 各 ≥3%）未达成，且不是实现瑕疵**：三种形态两轮 A/B
   全负或中立；组合比基线慢 13–16%。按任务纪律回退编译器改动、交数据。
2. **task-62 的归因更正**：负收益来自代码布局（call 站点前移 + 后续地址整体前移），
   与 `lea` 编码形态（disp32 vs disp8）、与依赖链长短都无关。§4 的字节补丁实验可复跑。
3. **后续建议**：
   - b3/b77 只投 M20（task-67，递归内联/重写）；调用约定/序言/实参装配这条线不要再排任务。
   - 若未来还要做"少指令"类清理，**判据必须包含产物 sha256 与地址布局**：本机出现
     "动态指令 −10.8% / 墙钟 +7.8%" 的形态，单看指令数会得出相反结论。
   - ②（结果直通）的实现补丁保留在 §7；它 A/B 中立、语义安全，但**没有收益**，
     默认不建议单独合入（避免为 0 收益增加发射期状态）。

---

## 7. 复跑命令

### 7.1 基线 / 变体编译器

```bash
cd /root/Quelmara/wt-calls2
cp /root/Quelmara/Quelmara/build/qlmc.exe /var/tmp/calls2/qlmc_base.exe   # md5 94e85119…
# 变体源码 = master 的 qlmc.qma + 三个开关（数值见 §3 表）；在 worktree 里
#   const X_ARG8 = 1|2|0 ; const X_RES = 1|0 ; const X_BODY = 1|0
wine /var/tmp/calls2/qlmc_base.exe build /var/tmp/calls2/src/qlmc_<v>.qma \
     --target win -o /var/tmp/calls2/q_<v>.exe
```

> 实验实现要点（完整 diff 见 `/var/tmp/calls2/callcodegen-v2.patch`，301 行）：
> ① `_emit_bini_arg_fold`（BINI+ARG 相邻、`vend(t)==i+1`、源在 GPR、disp8 → `_lea_rm8`）；
> ② `_emit_call_res_use`（`OP_CALL` 自递归 + 结果唯一使用紧接着的 ADD/SUB/MUL/BINI/ARG/RET
>    → 把 `vloc(t)` 借成 `RAX+1`，跳过 `_store_rax`）；
> ③ `_emit_bini_body_lea`（`dst`/源都在 GPR、disp8、`d!=src` → `_lea_rm8`）。

### 7.2 A/B 与动态计数

```bash
python3 bench/speed/ab_compare.py --base /var/tmp/calls2/qlmc_base.exe \
  --new /var/tmp/calls2/q_<v>.exe --only b3_recursion b77_rec_fib --reps 5 \
  --workdir /var/tmp/calls2/ab_<v> --json-out /var/tmp/calls2/ab_<v>.json
# 动态计数（ELF 原生）
wine /var/tmp/calls2/q_<v>.exe build bench/speed/quelmara/b3_recursion.qma --target elf -o /tmp/b3.elf
perf stat -e instructions,branches,branch-misses,cycles -r 3 /tmp/b3.elf
```

### 7.3 布局字节补丁（§4）

补丁脚本与变体二进制都在 `/var/tmp/calls2/`（`b3_p1/p2/p4/p5/p6/pd.elf`；
p1/p2/p4/p5/p6 的补丁字节见 `/var/tmp/calls2/b3_patch.py`）。核对方式：

```bash
objdump -D -b binary -m i386:x86-64 /var/tmp/calls2/b3_p6.elf | sed -n '/cd1:/,/cf9:/p'
```

### 7.4 门禁

```bash
cd /root/Quelmara/wt-calls2
cp /var/tmp/calls2/qlmc_base.exe build/qlmc.exe
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/diff_sweep.py tests/call_codegen2.qma --qlmc build/qlmc.exe
XDG_RUNTIME_DIR=/tmp/xdg python3 tests/qlmc_test.py --qlmc build/qlmc.exe
```

---

## 附录 A：实验实现的关键 diff（节选）

```diff
+const X_ARG8 = 1         // 实参折叠：1 = 折所有 disp8 候选；2 = 只折每函数第 2 个候选
+const X_RES = 1          // 自递归 CALL 结果借 RAX 给唯一消费者
+const X_BODY = 1         // 函数体 `mov d,src; add/sub $imm8,d` → `lea d,[src±disp8]`
+const C_FOLDED = 439     // 上一条 BINI 在发射期吃掉的 OP_ARG 下标（-1 = 没有）
+const C_FOLDN = 440      // 本函数已见的"可折叠调用点"候选数

+fn _lea_rm8(code: vec[int], dst: int, base: int, disp: int) {
+    _rex2(code, 1, dst, base)
+    _b(code, 0x8D)
+    _modrm_mem(code, 1, dst, base)
+    _b(code, disp)
+}

+fn _emit_bini_arg_fold(fc: FnCtx, i: int, ins: Ir, code: vec[int]) -> int {
+    ... // 判据：BINI(ADD/SUB)+紧邻 ARG、vpin(t)==0、vstart(t)<=i、vend(t)==i+1、
+        // 源在 GPR、disp∈[-128,127]；命中后 _cell_set(C_FOLDED, i+1)
+}

+fn _emit_call_res_use(fc: FnCtx, i: int, ins: Ir) -> int {
+    ... // 判据：OP_CALL 且 imm==C_CFI（自递归）、t 未 pin、vend(t)==i+1、
+        // 下一条是 ADD/SUB/MUL/BINI（t 为源）或 ARG/RET（t 为被搬值）
+    fc.vloc.set(t, RAX + 1)   // 借 RAX：下一条 `_to_reg(RAX,t)` 于是不发 mov
+}
+
+fn _emit_bini_body_lea(fc: FnCtx, ins: Ir, d: int, sub: int) -> int { ... }
```

完整补丁：`/var/tmp/calls2/callcodegen-v2.patch`（301 行，含逐函数注释）。
