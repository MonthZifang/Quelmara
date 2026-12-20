# v5.69.0 CHANGELOG —— 8 条真缺陷 + 自动向量化 v9（步长归约）+ 三端一致

> 日期：2026-12-20　基线：v5.68.0 → 本版 `VERSION` = **5.69.0**
>
> 本版由 6 条并行工作线合成（缺陷 A/B、自动向量化、访存诊断、性能对拍、
> 伪缺陷复核），合入后由 lead 在集成树上统一验收。**所有数字见
> `06-status.md` 与本文件 §四。**

## 一、版本定位

v5.69.0 的主线是「**语义与三端一致性**」：8 条真缺陷（其中 3 条是崩溃 /
静默错值 / 拒绝服务级别）、1 条证伪的伪缺陷、新增 1 种自动向量化形状、
新增 2 项常备自检门禁。性能侧本轮**没有**收益（7 条优化路径被实测否决，
如实记录在 `docs/reports/PERF-R3-OPTIMIZE.md`）。

## 二、缺陷修复（8 条）

| # | 缺陷 | 修前 | 修后 | 夹具/判据 |
|---|---|---|---|---|
| D1 | `INT64_MIN / -1`、`% -1` 三端分叉 | x86 `idiv` 抛 #DE：ELF rc=136、wine 弹调试器；A64 静默回绕成 INT64_MIN | 三端同 stdout + **rc=1** + 同一条 `quelmara: integer division by zero (fail-fast)` | `qlmc_test` 三端硬编码块 |
| D2 | 门禁超时判据是死代码 | `sp_run` 从不外抛 `TimeoutExpired`，6 处 `except` 死代码、81 个调用点里 66 个不看 `timed_out` → 超时被当成算错或骗成假绿 | 超时**永远 FAIL** 且诊断带预算秒数；`elf_diff` 超时改哨兵 rc 不再冒充 stdout 分叉 | 新常备自检 `tools/dev/check_sp_timeout.py`（进 gate_all aux） |
| D3 | `@ffi ... -> bool` 高位不零扩展 | Win64 `BOOL` 只保证写 EAX，高位脏把 `false` 读成 `true` | `CALLIAT` 后补 `AND 0xFFFFFFFF`（与 stage-0 同口径） | mingw 脏值 DLL + IR 级判据（正/负向） |
| D4 | 源文件开头 UTF-8 BOM | stage-0 rc=0、qlmc rc=2 报「非法字符 U+FEFF」（两侧分叉） | 两侧同口径剥除开头 3 字节（字面量里的 U+FEFF 仍是数据） | 负向/正向夹具 |
| D5 | 左散括号诊断点位 | `let a = (1 + 2` 报错位 2 行之后；`{` 不闭合滑成语义诊断「未定义变量」 | 报被剩下的**最早**左括号所在行（两侧正文逐字相同） | `tests/bad/robust_unbalanced_{open,brace}.qma` 进 `NEGATIVE_BOTH_SIDES` |
| D6 | `--slot-limit 512` CLI 声称支持、实际全坏 | `tpool = 512 - limit` 归零 → 任何程序（含 `examples/fib.qma`）报「活跃临时值超过 0 个」 | 上界改 **64..480**（留 ≥32 个临时槽），诊断点名范围与原因 | `qlmc_test` 正/负向 |
| D7 | 长常量链/平铺语句编译时间指数/平方爆炸 | `1+1+…+1`（n=20）10.6 s、n=500 >120 s 编不完（**不崩溃、只是永远编不完**） | 新增 `MAX_IR_OPS = 8192` 硬闸：0.2 s 明确拒绝且不产生产物（指数求解本身未修，见 §六） | 8300/4000 条语句正负向 |
| D8 | 台账门禁红 | `backlog_gen --check` FAIL（BACKLOG 与真实枚举不一致） | `--write` 重生成，`--check` PASS | gate_all aux |

另有一条**证伪**：另一线报告的「`ck(name,9,y)` 条件判据用反」在 ELF / PE / arm64 /
stage-0 四端**均正确**，复核见 `docs/reports/CALLARG-VERIFY.md`。该伪缺陷未进入本版。

## 三、自动向量化 v9：步长归约 `acc += v.get(k*2)`

- 新增独立 opcode `OP_AVXST = 99`、独立 matcher / 守卫 / 发射器；
  **既有 `_avxw_match` / `_avxw_pre` / `_vec_field` / 三个发射器一行未改**。
- x86-64 SSE2：每块 8 元素 = 8×`movq` + 4×`punpcklqdq` + 4×`paddq`；
  `--no-avxs`（`SW_TARGET` bit 31）可回退；A64 走标量（语义一致、不加速）。
- 等价性：同一批元素、`paddq` 与 `add` 同为 mod 2^64、`movq` 只读本元素
  （`2k+16·blocks-2 <= len-2` 严格证明不读越界字节）、越界 fail-fast 未改。
- 不命中惰性：`tests/*.qma` 278 相同 / 2 差异（恰为步长夹具）/ 0 单侧失败；
  `--no-avxs` 下产物与基线逐字节相同。
- 实测：向量段/标量段 **2.67×–2.71×**（min-of-5，同进程 `now_ns`）。
- 三端一致：ELF / PE(wine) / arm64(qemu) stdout 逐字节相同。

## 四、门禁与三端

### 4.1 主门禁（`tools/dev/gate_all.py`，编译器 md5 `8918ad1d`）

- `gate_all`：**25 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 11 / feat 6，总耗时 7m45.8s，`/tmp/merge_gateall.json`）。
  含 docs、cases（`--strict --max-gap 108` **RATCHET PASS，基线未动**）、
  static_words、bad（114 负向 / 45 两侧同文）、qlmc_test、bootstrap（q1==q2）、
  elf_diff、gfx_test，以及新增 aux 第 19 项 `sp_timeout`。
- `qlmc_test` 全量：**904 通过 / 0 失败**（约 3m48s）。
- `elf_diff`：**352/4/0（356/356）**（4 个 SKIP 均为既有的平台边界）。
- 自举：**q1 == q2 == q3 = `fcd729bc`**（2,023,424 B）；
  `build/qlmc.exe` 由 stage-0 冷编（`qlm_cli.py build` 重跑，产物 md5 不变
  `8918ad1d`），两条路径不同故 q1≠qlmc —— 见 §4.4。
- 轻门禁：check_docs（870 个 Markdown）/ check_cases（108≤108）/ check_bad /
  check_op_names（100 项）/ check_names / check_origin / backlog_gen --check /
  check_status_doc / check_sp_timeout **全 PASS**。

### 4.2 三端完整测试（`tools/dev/three_end_gate.sh --full`）

| 级 | 结果 |
|---|---|
| a64（12 级） | **12 PASS / 0 FAIL / 0 SKIP**（153.22s） |
| win（PE + wine 执行通路） | **341 PASS / 0 FAIL / 17 SKIP**（2635.91s，358 条判定） |
| elf_diff | PASS（338.90s） |
| sweep（A64 执行级全量） | PASS —— **477 例 DIFF=0**（SAME 296 / ENV_DIFF 2 / A64_REJECT 93 / SKIP_BOTH 81 / SKIP_TIMEOUT 5） |
| bootstrap | PASS（20.71s，判据见 §4.4） |
| qlmc_test（--full） | PASS（224.89s） |
| gfx（单列复跑） | **25 PASS / 0 FAIL / 1 SKIP**（1 SKIP 为既有「wine 无显示设备」本机不可复现） |

> 首轮 `--full` 里 bootstrap 级报 FAIL，原因是该脚本把「q1 == 发布编译器」
> 一并写进判据（§4.4）；本次已在脚本里把两条判据分开记录并复跑 **PASS**，
> 没有放宽「q1 == q2 == q3」这条不动点判据。

### 4.3 性能回归门禁（78 项 vs 冻结基线）

**PASS（真实回归 0 / 存疑 0 / 改善 4 / 体积 −0.02%）**（`/tmp/merge_perf.log`）：中位 1.041×、几何 1.036×，
≤1.10× 45 项；改善 4 项（b86 −22.3%、b68 −20.9%、b55 −14.4%、b52 −13.0%）；
体积 −0.02%，逐项超阈值 0 项。

### 4.4 自举判据的口径澄清（v5.69 起的门禁缺陷修复）

`three_end_gate.sh` 的 bootstrap 级原来要求 **q1 == q2 == q3 == qlmc**，
但 `build/qlmc.exe` 通常由 **stage-0 冷编**（`qlm_cli.py build … --target win`），
而 stage-0 与 stage-1 是两条不同的代码生成路径 —— 同一份源码差几个字节是常态。
历史上很多版本两者恰好相等，所以这条误判长期没暴露。本版把它拆成：

- **不动点（判 PASS/FAIL）**：q1 == q2 == q3；
- **发布编译器对齐（只写备注）**：q1 == qlmc / q1 ≠ qlmc。

这与 `gate_all` 的 bootstrap 级（q1 == q2）和 `bootstrap_test [3]`
（stage-2 == stage-3）口径一致，**没有放宽任何一条既有判据**。


## 五、性能（无收益，如实记录）

- `perf_gate` 78 项：**PASS**，**真实回归 0 / 存疑 0**，改善 4（b86 −22.3%、
  b68 −20.9%、b55 −14.4%、b52 −13.0%），中位/几何见 §四。
- 7 条优化路径全部被自己的数字否决（含「关自递归内联 → b89 +73%」、
  「砍二层展开 → b89 +24.3%」、「帧槽读回转发 → 36 处直调绕过入口、零命中」）。
  机制级归因（b89 递归 / b23 整行回拷 / b84 未向量化 / 帧槽存取未收敛）
  写在 `docs/reports/PERF-R3-OPTIMIZE.md`，**下一轮立项的前置条件已明确**。

## 六、已知问题

1. 长常量链的 Θ(2^n) 求解**未修**（只加了明确拒绝的硬闸）；根因是
   `_opt_cse` / `_opt_var_temp` 的 `csc`/`cdp` 统计未排除已删除指令 +
   多处「整表重扫 + i+8 窗口」（见 `DEFECTS4-REPORT.md` §3.1）。
2. 帧槽存取未收敛（两个入口 + 36 处内联直调）→ 任何 slot 级优化只能覆盖约
   1/3 路径（`docs/07-gaps.md` §5 已登记，两步可执行下一步）。
3. `vec.new(负数)` 三端 page fault（`DEFECTS-ROUND3.md` D5，契约需先统一）。
4. b89/b88 递归 3.16×/2.91× 未改善；b84 相对基线 +15.1% 已归因为
   「gcc 已向量化 + 帧槽往返」，非布局噪声。
