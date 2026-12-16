# SWEEP-V560-REPORT —— v5.60 未注册夹具四格差分扫掠 + v5.60 codegen 形状对抗探针

- 任务：task-88（`helper-goal-418dd742-35`）；目标锚 `goal-418dd742` 的"三端完整测试 / 所有缺陷收口"。
- 时间（UTC）：2026-12-15 18:37–19:20。
- 被测编译器（冻结）：`master` HEAD `1c7e9f2` 的官方构建 `build/qlmc.exe`，
  md5 `3d4f1fbacf745ba3d775f6f5e5e741c8`（1,777,664 B），复制到 `/tmp/h35/qlmc.exe` 后全程只读使用。
- 源码指纹：`bootstrap/qlmc/qlmc.qma` md5 `5900a527700e5544a8af4076f4ee46a6`（与主树一致）。
- 工具：`tools/dev/diff_sweep.py`（stage-0 与 qlmc 各编 PE/ELF 四格，比 stdout + rc；本工具**不在** gate_all/CI 里）。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| `tests/selfhost` 全量扫掠（113 夹具 × 4 格） | PE 判据 **OK 106 / DIFF 4 / SKIP 3**；ELF 判据 **OK 106 / DIFF 2 / SKIP 5**；DIFF 全部为**已登记**的平台能力差 / 已知分叉，**新增未解释分叉 = 0** |
| 与上一次全量扫掠（2026-12-12，v5.5x）对照 | `s22_f64print` 已清（ELF-strtod 修复生效）；`s42_aggeq` 仍为已知分叉（stage-0 侧聚合判等，§7.6；task-90 在修） |
| 新增对抗探针（12 个文件 / 40+ 形状点） | **旧编译器 1 个 DIFF（adv02，PE+ELF 双格）→ 固定后 0 DIFF**；由此发现并修复一个 **P1 静默错值缺陷**（见 `docs/reports/CSE-CALL-BARRIER-REPORT.md` / task-91） |
| 未发现 | v5.60 六笔 codegen（recinline/leav2/storesel/storedirect/addrfold/coalesce）在探针形状上的**其它**分叉 |

## 1. 扫掠口径与命令

```bash
cd /root/Quelmara/Quelmara
cp build/qlmc.exe /tmp/h35/qlmc.exe && md5sum /tmp/h35/qlmc.exe   # 3d4f1fba…
python3 tools/dev/diff_sweep.py --qlmc /tmp/h35/qlmc.exe \
        --work-dir /tmp/h35/sweep_selfhost -j4 > /tmp/h35/sweep_selfhost.log 2>&1
# 结束码 1 = 存在分叉（本工具语义）；日志 /tmp/h35/sweep_selfhost.log
```

- **语料**：`tests/selfhost/s*.qma` 全量 113 个（工具默认语料；含 2026-12-12 那次扫掠之后新增的 51 个）。
- **四格**：① stage-0 → PE → wine；② qlmc → PE → wine；③ stage-0 → ELF → 原生；④ qlmc → ELF → 原生。
- **硬判据**：②==①（PE 格）、④==③（ELF 格），比 stdout（时间戳归一化后）与退出码。
- **噪声处理**：工具自带"超时重试 1 次"；`-j4`，编译超时 120 s / 运行 10 s。

## 2. 扫掠结果

### 2.1 计数

| 判据 | OK | DIFF | SKIP |
|---|---:|---:|---:|
| PE（② 必须 == ①） | 106 | 4 | 3 |
| ELF（④ 必须 == ③） | 106 | 2 | 5 |

- 452 格：ok 435 ｜ 编译失败 13 ｜ 超时 4 ｜ 无法执行 0 ｜ 跳过 0。
- 编译失败/超时的格全部落在"两侧都编不过（平台专属）"或重试后 OK 的夹具上，未计入 DIFF。

### 2.2 分叉清单与归因（全部已登记）

| 夹具 | 格 | 现象 | 归因（文档出处） |
|---|---|---|---|
| `s110_epoll_echo` | ELF | stage-0 编不过（`未定义函数 epoll_ctl`），qlmc 编过并跑通 | qlmc ELF 的 epoll/eventfd 内建尚无 stage-0 对应实现；`docs/BACKLOG.md` C016–C025 为**开放**的五格夹具/实现条目 |
| `s112_cb_thread` | PE | stage-0 产物 wine 下 page fault（rc=5），qlmc rc=0 | 回调 ABI 差异：stage-0 是 SysV 形参（RDI…），Windows 从 RCX 传参 → 必崩；qlmc 的函数 ABI 恰为 Win64。`docs/07-gaps.md` §7.68（"stage-0 的回调 ABI 不兼容"） |
| `s113_cb_wait` | PE | 同上 | 同上 |
| `s114_cb_timer` | PE | 同上 | 同上 |
| `s42_aggeq` | PE + ELF | stage-0 打 false / qlmc 打 true | 聚合 `==` 的 stage-0 侧未修（地址比较）；夹具刻意用 assert 钉语言定义、不做差分。`docs/07-gaps.md` §7.6；**task-90 正在修 stage-0 侧** |
| `s85_cores` | 横向（不算退出码） | stage-0 自己 PE/ELF 输出不同 | `cores()` 的平台语义（PE 走 API、ELF 走 sysconf）；不是两个编译器的分叉 |
| `s89_sleep_huge` | 两侧超时 | 夹具故意 `sleep_ms` 到 49 天（v4.270 口径） | 预期行为，两侧一致地超时 → SKIP |

**结论**：本次扫掠**没有发现新的、未登记的分叉**；`s110`/`s112–114` 属于已登记的"stage-0 能力缺口/ABI 差异"，`s42` 是已知的 stage-0 聚合判等缺陷（正在被 task-90 收口）。

### 2.3 与 2026-12-12 扫掠的差异

- 上次（v5.5x，62 夹具）：PE OK 60 / DIFF 1 / SKIP 1，ELF OK 59 / DIFF 2 / SKIP 1；分叉为 `s22_f64print`（ELF）与 `s42_aggeq`（PE+ELF）。
- 本次：`s22_f64print` 已不在分叉列表（ELF 手写 `__fparse` 生效）；新增的 51 个 selfhost 夹具中只有 `s110`/`s112–114` 落在已登记的能力差类别。
- 上一次扫掠的"唯一已知红"没有再扩散，说明 v5.58–v5.60 的 codegen 改动没有破坏未注册夹具的差分一致性。

## 3. v5.60 codegen 形状对抗探针（12 个文件 / 40+ 形状点）

探针在 `/tmp/h35/adv/`（不入仓，避免 CASES 棘轮）；每个探针都用 `assert` 钉住**绝对期望值**
（不依赖"另一个编译器也这么打"），再加 `print("…-ok")` 便于四格判定。覆盖：

| 文件 | 形状 | 命中改动 |
|---|---|---|
| `adv01_rec_basic` | 双递归 / 多返回 / 负实参 / 奇偶跳跃递归 | recinline |
| `adv02_rec_effects` | 递归内 print 的**副作用顺序**、`let a = h(n); let b = g(n-1); print(a+b); return a+b` | recinline + CSE + print 屏障（**命中 P1**） |
| `adv03_rec_tail` | 尾递归单/双累加器、20000 深（应改写成循环） | recinline/recfix |
| `adv04_rec_multi` | 互递归（不得被自递归内联误伤）、三路自递归、bool 递归 | recinline |
| `adv05_const_arith` | `3*x`/`x*3`/`x*5`/`1+x`/`x-1`/`&|^` 常量左右、INT64 环绕 | leav2 |
| `adv06_const_loop` | 归纳变量上的常量左置、累加器公式校验 | leav2 |
| `adv07_store_direct` | 值=归纳变量/常量/参数/load、同元素 load-modify-store、shift 写回、两次 store 同元素 | storedirect/addrfold |
| `adv08_store_select` | b23 同形条件存储、四个比较方向、负数、不同 base（必须不合并） | storesel（含 P0 条件取反回归） |
| `adv09_shift_coalesce` | 8/16/64 位 bit-reverse、右移写回、源复用、非 1 移位、移位回绕 | coalesce |
| `adv10_addr_fold` | 16×16 行主序求和、`m[i]=m[i]+(i&7)`、双数组交织、`a[k*4+3]` 读改写 | addrfold |
| `adv11_autovec_shapes` | 字面量界/常量乘/点积/`vec[int]` 运行期上界（空/小/尾/非零起点）、同源标量段 | autovec v1/v2/v3 |
| `adv12_misc_semantics` | 复合赋值链、有符号除模、`>>`/`>>>`、逻辑短路 | 对照（非 v5.60 专属） |

四格结果：

```text
旧编译器（md5 3d4f1fba）：
  夹具 12 × 4 格 = 48 格，格状态 ok 48
  PE  OK 11 | DIFF 1 | SKIP 0
  ELF OK 11 | DIFF 1 | SKIP 0
  分叉：adv02_rec_effects（PE ELF）
修复后（CSE call barrier，见 task-91）：
  PE  OK 12 | DIFF 0 ；ELF OK 12 | DIFF 0 ；退出码 0
```

`adv02` 的分叉暴露的是**静默错值**（不是新 codegen 的回归）：qlmc 在 v5.59 与 v5.60
（`94e85119` / `0b6faacb` / `3d4f1fba`）上都把 `g(2)` 打成 `10 20 0`（stage-0：`10 30 30`）。
根因、最小复现与修复验收见 `docs/reports/CSE-CALL-BARRIER-REPORT.md`（task-91）。

## 4. 未覆盖边界（诚实清单）

- `diff_sweep` 只有 stage-0/qlmc × PE/ELF 两目标；**arm64 不在四格内**（由 `run_a64_gates.sh` / task-85 覆盖）。
- `tests/selfhost/*.qma` 里**需要运行期参数**的夹具（如 `s42` 的自动机、`s89` 的长睡）只能按默认 argv 跑；
  这类夹具的其它模式不在本扫掠内。
- 顶层 `tests/*.qma` 未做全量扫掠（282 个，多数已注册进 CASES）；本轮的对抗探针单独覆盖
  v5.60 六笔改动的形状，不等于顶层全量。
- 扫掠时的分叉计数受并发负载影响（当时 loadavg ≈ 6）；工具自带超时重试，超时格单独列出、不当红也不当绿。
- `s110`/`s112–114` 是 stage-0 侧缺口，**不是** qlmc 的回归；修不修由相应任务（BACKLOG C016–C025 / §7.68）决定。

## 5. 复跑

```bash
# 1) selfhost 全量四格
cd /root/Quelmara/Quelmara
cp build/qlmc.exe /tmp/qlmc_frozen.exe && md5sum /tmp/qlmc_frozen.exe
python3 tools/dev/diff_sweep.py --qlmc /tmp/qlmc_frozen.exe -j4   # 默认语料 tests/selfhost/s*.qma

# 2) 对抗探针（生成器与探针在 /tmp/h35/；清单见本报告 §3）
python3 /tmp/h35/gen_probes.py
python3 tools/dev/diff_sweep.py --qlmc /tmp/qlmc_frozen.exe --dir /tmp/h35/adv -j3
```
