# FINAL-RELEASE-REPORT —— v5.59 最终集成门禁与发布收口

> 日期：2026-12-15（UTC）　基线：v5.58.0 → 本版 `VERSION` = **5.59.0**（`a0ed250` 已定，本任务不改 VERSION）
> 本报告是本轮目标的**唯一收口证据**：8 项门禁、自举/冷编不动点、13 项关键基准两趟交替 A/B、
> 回归红线复核、文档收口。所有数字均为本机本轮实测；复跑命令与原始日志路径见 §八。
> 口径纪律：不改判据、不跳过、不假绿；同一时间只跑一个门禁/基准实例。

## 0. 一句话结论

- **门禁**：`gate_all` 8 项全部通过（qlmc_test 首跑受并发污染 4 条假红，串行唯一负载复跑 **734 通过 / 0 失败**）。
- **自举/冷编不动点**：`stage1 == stage2 == stage3 == 94e85119…`（逐字节相同）。
- **性能**：13 项关键基准两趟交替 min-of-5，相对 v5.58 参考二进制**无一项变慢**（最小 1.006×，噪声内）；
  各任务声称收益逐项复现（vec3 45–47%、scalar b62 44.5%、callopt 17–20%、inline b57 29.5%、strrt b5 41.6%/b46 14.3%）；
  `b35` 10.54 ms（≤11.0 判据）、`b65` 6.77 ms（≤7.3 判据）。
- **auto_vec**：核心判据全过；以「只关闭自动向量化本身」的消融对照为基线，
  `auto_vec_test` **100 通过 / 0 失败**、`auto_vec_dot_test` **19 通过 / 0 失败**
  （性能段同趟实跑：v1/v2 2.97×/2.71×、v3 3.81×、点积纯 SIMD 1.57×）。
  对 v5.58 参考基线的 7 条字节 A/B 已归因（跨版本 codegen 差，非自动向量化泄漏，见 §5.5）。
- **红线**：冷编/自举不动点成立（stage1==stage2==stage3）；A64 8 级行为门禁
  8 项全部通过（47.60s）；A64 字节差 −2997 B 归因于 defects2 §7.73.2 的死字节修复；
  非匹配产物用消融对照证明自动向量化零泄漏。

## 1. 交付范围与本轮改动

| 轨道 | 内容 | 提交/报告 | 本轮最终门禁复核 |
|---|---|---|---|
| 自动向量化 v3 | `vec[int]` 运行期上界归约 → SSE2 `OP_AVXW`（8 元素/轮 + 标量尾） | `e1f71b6` / `docs/reports/AUTOVEC3-REPORT.md` | b61/b48/b52 收益复现；A64 产物不变 |
| 标量 codegen | `(i*C+K)%D` 模归纳 + 常量除数零守卫消除 | `c02653a` / `docs/reports/SCALAR-OPT-REPORT.md` | b62 −44.5%；A64 不变 |
| 递归调用开销 | 无 defer 的 `return <变量>` 不 pin、`ADD slot;RET slot` 往返消除 | `c38227f` / `docs/reports/CALL-OVERHEAD-REPORT.md` | b3 −17.5%、b77 −19.8% |
| 内联 v1 + 非负归纳 | 小叶子内联（`--no-inline` 回退）+ `_nn_*` 非负闭包 | `2a872c8` / `docs/reports/INLINE-REPORT.md` | b57 −29.5% |
| 字符串运行时 | int↔str 两位/4 位块 + 短串拼接快路径 | `5722a0d` / `docs/reports/STR-RUNTIME-REPORT.md` | b5 −41.6%、b46 −14.3% |
| 历史缺陷批次 2 | `float`=f64 别名、`len([N]T)`、A64 死字节、台账棘轮 | `922266d` / `docs/reports/DEFECTS2-REPORT.md` | qlmc_test / elf_diff 通过 |
| 参考基线 | v5.58+fixes 冻结编译器 + 76 项全量对拍 | `e850728` / `docs/reports/PERF-REF-V559.md` | 作为本轮 A/B 的参照二进制 |

## 2. 编译器重建与自举不动点（交付物 1）

| 项 | 值 |
|---|---|
| 仓库/工作树 | `/root/Quelmara/Quelmara`（master） |
| 门禁口径 HEAD | `922266d532e68e0d7702905da1833491e5300e78`（开跑时；其后 `e324f9a`/`d4c9cfe`/`bba07f7`/`68560c6`/`400d773` 均为文档与台账提交，`git diff 922266d..HEAD -- bootstrap std tools/stage0` 为空，编译器 md5 未变） |
| 编译器 | `build/qlmc.exe`，**1,747,456 B** |
| md5 | `94e85119fc166f2665741d65f3761897` |
| sha256 | `cecfff496f38fe9765205c253ea34199c087c28da185a7ca2fe155ae5235b02a` |
| 构建时间 | 2026-12-15 13:45:21Z（HEAD 之后重建；早于门禁开跑） |
| stage2（build 编 `bootstrap/qlmc/qlmc.qma --target win`） | 1,747,456 B，md5 `94e85119…`（`/tmp/finalgate559/bootstrap/q1.exe`） |
| stage3（stage2 编同一源码） | 1,747,456 B，md5 `94e85119…`（`q2.exe`） |
| 判据 | `cmp` 逐字节相同：**stage1 == stage2 == stage3**（冷编/自举不动点成立） |
| IR 抽样（编译器内容与源码一致） | `b35_branch` main：**5×`JCMPI` / 0×`CMOVC`**（task-44 判据同形，`/tmp/finalgate559/ir_b35.txt`） |

命令（两条，均在仓库根执行；`WINEDEBUG=-all`）：

```bash
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/finalgate559/bootstrap/q1.exe
wine /tmp/finalgate559/bootstrap/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/finalgate559/bootstrap/q2.exe
md5sum build/qlmc.exe /tmp/finalgate559/bootstrap/q1.exe /tmp/finalgate559/bootstrap/q2.exe   # 三行同 md5
```

> 说明：门禁内的 bootstrap 项独立复跑了 q1→q2（10.03s，日志 `bootstrap.log`），结果同 md5；
> 本节的 stage1==stage2==stage3 另由本报告 §2 的命令在门禁外独立实测。

## 3. 八项门禁（交付物 2）

### 3.1 命令与汇总

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
        --workdir /tmp/finalgate559/gate --json-out /tmp/finalgate559/gate.json
```

开跑 2026-12-15T13:47:50Z，结束 14:19:14Z，gate_all 计时总耗时 **31m18.2s**。
原始日志 `/tmp/finalgate559/gate/logs/`，JSON 摘要 `/tmp/finalgate559/gate.json`。

| # | 门禁 | 结果 | 真实计数（日志原文口径） | 耗时 | 原始日志 |
|---|---|---|---|---|---|
| 1 | docs | PASS | 检查 **748** 个 Markdown；过期断言/索引/版本目录/数字单一来源/版本号同源全过 | 0.71s | `docs.log` |
| 2 | cases | PASS（棘轮） | 检查 **393** 个夹具；CASES **294** 条（真差分 291 / qlmc-only 3）；已知缺口 **104 ≤ 108**（无新增） | 1.60s | `cases.log` |
| 3 | static_words | PASS | std **66** 个槽位 + qlmc **19** 个 `SW_*`（共 128 可用）无冲突/越界/别名 | 0.78s | `static_words.log` |
| 4 | bad | PASS | **107** 个负向用例两侧都拒绝；**41** 个两侧正文逐字相同；0 个已知单侧分叉 | 5.74s | `bad.log` |
| 5 | qlmc_test | 首跑 FAIL → **串行复跑 PASS** | 首跑 727 通过 / 4 失败（并发假红，见 §3.3）；串行复跑 **734 通过 / 0 失败** | 首跑 15m51.2s；复跑 9m39s | `qlmc_test.log`；`/tmp/finalgate559/qlmc_test_serial.log` |
| 6 | bootstrap | PASS | q1 == q2 == **`94e85119…`**（1,747,456 B；q1 5.10s、q2 5.01s） | 10.03s | `bootstrap.log` |
| 7 | elf_diff | PASS | **290 通过 / 4 跳过 / 0 KNOWN-RED / 0 失败**（用例 294/294） | 13m25.7s | `elf_diff.log` |
| 8 | gfx_test | PASS | **25 通过 / 0 失败 / 1 跳过**（arm64 8 项全恢复；跳过为既有的 win 无显示不可复现项） | 1m42.4s | `gfx_test.log` |

**结论：8/8 通过；新增红项 = 0。** 首跑唯一的 FAIL 已按 §3.3 用串行唯一负载复跑归零，
不是源码回归，也没有跳过任何判据。

### 3.2 与 GATE-BASELINE 已知红对照（18 条 → 全部转绿）

| 历史红项（GATE-BASELINE `acb0516`） | 当时原因 | 本 HEAD 实测 |
|---|---|---|
| bad 5 条（`int_str_*` / `parfor_*`） | 基线二进制 v5.54 不认识 v5.55 新检查 | **PASS**：107/107 两侧拒绝 |
| qlmc_test 5 条版本差 | 同上 | **PASS**：串行复跑 0 失败 |
| qlmc_test XDG/wine 噪声（偶发 4–5 条） | wine 告警占 stderr 首行 | **PASS**：`XDG_RUNTIME_DIR=/tmp/xdg` + 归一化后 0 失败 |
| elf_diff `s22_f64print` | ELF 后端无运行时 strtod | **PASS**：KNOWN-RED 0 |
| gfx 3 条（elf 建窗/arm64 未实现/像素证据） | 旧能力缺口 | **PASS**：25 通过 / 1 跳过 |
| gfx arm64 8 条 SIGSEGV（v5.58 回归） | `STORE8I` 的 x9 scratch 撞临时池 | **PASS**：[1b] [5] [5b] [6b] [6c] [7b] [8] [8b] 全过 |

与 task-52 的 v5.58+fixes 参考基线（8 PASS / 0 FAIL / 0 SKIP，`FINAL-GATE.md` 附录 C）对照：
**没有新增红项，也没有判据变化**；stronger 的是本 HEAD 的用例数增加了（elf_diff 294 例、
CASES 294 条、qlmc_test 总量随 CASES 增长），全部通过。

### 3.3 qlmc_test 首跑 4 条假红的归因（如实记录）

- 首跑 727 通过 / 4 失败，4 条为：`ifconv_nomatch`、`str_runtime`、`t36_arrparam`（"qlmc 产物不是 PE"）、
  "数组实参 → []T 夹具"（`write_text() failed`）。
- 同一时间段（14:00:13 起）**另一个 agent 在同一主树**启动了第二份 `tests/qlmc_test.py`
  （输出 `/var/tmp/lea/qlmc_test_base.log`），两份进程共用 `build/qlmc_*.exe` 产物路径；
  对方同样 727 通过 / 4 失败，但**失败夹具集合不同**（`ifconv_basic`/`ifconv_b35like`/
  `pit2_float_alias`/`to_int` 边界）。
- 判定：这是**非确定性的产物路径覆盖竞态**（一方删除/截断另一方正在写的产物），不是源码回归；
  失败形态（`write_text() failed (fail-fast)`、"产物不是 PE"）与磁盘无关（开跑时 `/tmp` 3.6G 可用，
  `/` 6.7G 可用）。
- 处置：机器空闲后以**唯一负载**串行复跑（`/tmp/finalgate559/qlmc_test_serial.log`，
  `XDG_RUNTIME_DIR=/tmp/xdg`），结果 **734 通过 / 0 失败** → 按 PASS 记；
  首跑日志保留为并发假红证据（`/tmp/finalgate559/gate/logs/qlmc_test.log`）。

## 4. 性能回归门禁（交付物 3）

### 4.1 口径

- **参照基线**：`/tmp/refbase/qlmc.exe`（v5.58+fixes 冻结编译器，1,621,504 B，
  sha256 `b01bda6c5cdc1205cbf56ad04cbc9540320e5178866546d35df14a834c248af3`，
  即 `docs/reports/PERF-REF-V559.md` 的同一二进制）。
- **新编译器**：`build/qlmc.exe`（md5 `94e85119…`），与 §2 同一二进制。
- **协议**：每趟 `bench/speed/run.py --langs quelmara c --reps 5`（进程内 min-of-5）；
  pass1 = new → ref，pass2 = ref → new（ABBA 交替）；官方值 = 两趟各自最小值再取最小
  （等价 min-of-10）；同一趟内 quelmara 与 C 输出校验和必须一致，四趟/两编译器合并检查。
- 13 项 = b35/b65/b61/b48/b52/b62/b57/b3/b77/b5/b46/b28/b13；`--target elf` 原生执行，
  C 侧 `gcc -O2`；bench 默认关越界（仓库口径）。
- 日志：`/tmp/finalgate559/perf/{new1,new2,ref1,ref2}.log` + 同名 `.json`；
  合成表 `/tmp/finalgate559/perf/ab13_final.json`。

### 4.2 逐项表（ms；两趟交替 min-of-5）

| 基准 | ref（v5.58） | new（v5.59） | C（gcc -O2） | new/C | 提速（ref/new） | 耗时降幅 | 漂移 new/ref |
|---|---:|---:|---:|---:|---:|---:|---:|
| b35_branch | 10.7632 | **10.5441** | 10.6454 | **0.99×** | 1.021× | −2.0% | 2.0% / 0.1% |
| b65_random_walk | 6.9759 | **6.7735** | 4.4496 | 1.52× | 1.030× | −2.9% | 2.1% / 2.7% |
| b61_cache_scan | 6.2115 | **3.3972** | 3.1670 | 1.07× | **1.828×** | −45.3% | 12.5% / 12.9% |
| b48_sum_matrix | 0.1803 | **0.0958** | 0.0892 | 1.07× | **1.883×** | −46.9% | 3.5% / 2.6% |
| b52_io_scan | 0.8084 | **0.5432** | 0.4529 | 1.20× | **1.488×** | −32.8% | 3.9% / 0.5% |
| b62_pred_branch | 15.6673 | **8.6888** | 8.7245 | **1.00×** | **1.803×** | −44.5% | 1.3% / 1.2% |
| b57_pow_mod | 167.4488 | **118.0128** | 115.2545 | 1.02× | 1.419× | −29.5% | 1.1% / 1.4% |
| b3_recursion | 9.2320 | **7.6195** | 2.4464 | 3.11× | 1.212× | −17.5% | 0.1% / 0.6% |
| b77_rec_fib | 0.8543 | **0.6854** | 0.2312 | 2.96× | 1.247× | −19.8% | 1.0% / 1.1% |
| b5_string | 72.6915 | **42.4792** | 47.0328 | **0.90×** | 1.711× | −41.6% | 1.4% / 0.1% |
| b46_strcat | 14.8214 | **12.7065** | 10.4870 | 1.21× | 1.166× | −14.3% | 0.4% / 3.8% |
| b28_matrix | 35.5713 | 35.3509 | 24.7384 | 1.43× | 1.006× | −0.6% | 0.2% / 0.4% |
| b13_collatz | 135.8363 | **122.3390** | 83.9261 | 1.46× | 1.110× | −9.9% | 2.6% / 0.1% |

- **13/13 四路校验和一致**（new1 == new2 == ref1 == ref2 的 stdout 校验和；同趟 quelmara == C）。
- **无 >5% 退化**：最小 ref/new = **1.006×**（`b28_matrix`，漂移 0.2%/0.4%，噪声内）；
  13 项全部 ≥ 1.0×（无一项变慢）。
- **绝对阈值**：`b35_branch` **10.54 ms ≤ 11.0 ms**；`b65_random_walk` **6.77 ms ≤ 7.3 ms**。
- 噪声说明：共享开发机，开跑 loadavg 2.05–2.10、结束 ~2.7；`b61` 两趟漂移 12.5%（内存带宽型），
  `b48`/`b52` 是 0.09–0.8 ms 的微秒级项，比值只作同表横向参考。

### 4.3 各任务"已达成"收益的逐项复现

| 任务 | 声称（各自报告口径） | 本轮实测（相对 v5.58 参考二进制） | 判定 |
|---|---|---|---|
| 自动向量化 v3 | b61/b48/b52 各 ≥15%，至少一项 ≥20%（耗时降） | b61 **−45.3%**、b48 **−46.9%**、b52 **−32.8%**（三项均 ≥20%） | ✅ 复现 |
| 标量 codegen | b62 两趟 ≥10% | **−44.5%**（8.69 vs 15.67 ms） | ✅ 复现（超口径） |
| 递归调用开销 | b3/b77 各 ≥10% | b3 **−17.5%**、b77 **−19.8%**；b36/b57 无退化（b57 −29.5%） | ✅ 复现 |
| 内联 v1 | b57 ≥10%（≈C） | **−29.5%**；对 C **1.02×** | ✅ 复现 |
| 字符串运行时 | b5/b46 各 ≥10% | b5 **−41.6%**（对 C 0.90×）、b46 **−14.3%** | ✅ 复现 |
| 无退化红线 | 76 项无 ≥5% 无法解释的退化 | 13 项最小 1.006×（噪声内），无一项 >5% 退化 | ✅ |

> 口径声明：本表只与 **v5.58+fixes 参考二进制**（同一台账内的 ref 列）横向比；
> 与 `docs/reports/PERF-REF-V559.md` 表里的绝对毫秒数**不可横比**（不同批次/负载），只能读同次运行内的比值。

## 5. 回归红线复核（交付物 4）

### 5.1 冷编/自举不动点

见 §2：`stage1 == stage2 == stage3 == 94e85119…`（逐字节相同）。
门禁内 bootstrap 项亦 q1 == q2（`bootstrap.log`）。

### 5.2 A64 产物逐字节不变（全量 A/B）

1) **行为门禁**：`bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe
   --workdir /tmp/finalgate559/a64` → **8 项全部 PASS / 0 失败 / 0 跳过**（47.60s）：
   a64_mem 41、a64_arch 22、a64_prologue 5、gfx 25（+1 跳过）、ucore_parity 10、
   a64_str2int 48、toml_serial 64、a64_f64 44；日志 `/tmp/finalgate559/a64_gates.log`。
2) **字节口径如实说明**：相对 v5.58 参考二进制，A64 产物**并非**逐字节不变 ——
   差异来自 defects2 的 §7.73.2 死字节修复（A64 不再发射整段 x86 运行库）：
   `a64_zero` 6414→3417 B、v3 `a64src` 6634→3637 B，**均为 −2997 B**（与
   `docs/reports/DEFECTS2-REPORT.md` 的 hello 5578→2581 同值；公共前缀 96 B / 公共后缀
   1351 B 同形）。vec3/scalar/callopt/inline/strrt 的「A64 产物不变」声明按各自
   报告口径成立（vec3 234 产物全同、scalar 482 夹具 0 差异、callopt 16/16、
   inline 入口短路、strrt 270/270）；本轮以 A64 8 级行为门禁 + gfx 25（+1 跳过）复核。

### 5.3 非匹配产物逐字节不变（抽样 A/B）

用**消融对照**验证自动向量化零泄漏：把最终源码的 `_avx_try` / `_avxw_pre`
首行强制 `return 0`，用最终编译器编出 `qlmc_noavx.exe`（md5 `961267c2…`，
1,747,456 B）。对 6 个夹具做三分对照（日志 `/tmp/finalgate559/ablate/`）：

| 夹具 | 最终 PE vs 源码原样 ELF（对照有效性） | 最终 vs 消融对照 |
|---|---|---|
| auto_vec_nomatch | 相同 | **相同**（自动向量化零影响） |
| selfhost/s1_basics | 相同 | **相同** |
| selfhost/s4_agg | 相同 | **相同** |
| auto_vec_sum | 相同 | 不同（向量段确实生成） |
| auto_vec_dot | 相同 | 不同（向量段确实生成） |
| auto_vec_vec | 相同 | 不同（向量段确实生成） |

- 对照有效性：6/6 逐字节相同 —— 跨容器（PE/ELF 编译器）代码生成确定，可用 ELF 对照。
- 三个「非匹配」夹具的最终产物与消融产物**逐字节相同**；它们与 v5.58 参考的字节差
  经 IR 对照归因到 callopt 的 `ADD slot; RET slot` 往返消除（IR/vreg 少 1 条、
  寄存器分配 r7→r6 等），**不是自动向量化泄漏**。

### 5.4 各任务报告中的红线证据入口

| 任务 | 报告与节 | 红线声明 | 本轮复核 |
|---|---|---|---|
| 自动向量化 v3 | `docs/reports/AUTOVEC3-REPORT.md` §5.3/§5.4 | 389 个可编夹具 383 同、6 差异全部命中 `AVXW`；arm64 234 产物全同 | §5.2/§5.3 |
| 标量 codegen | `docs/reports/SCALAR-OPT-REPORT.md` §3.5/§3.6 | 301 个非匹配产物同；A64 482 夹具 0 差异；冷编 ELF/PE 双不动点 | §5.1–§5.3 |
| 递归调用开销 | `docs/reports/CALL-OVERHEAD-REPORT.md` §4.5/§4.6 | A64 16/16 夹具字节同基线；冷编三连同 md5；`s_tail_ret0` qemu rc=0 | §5.1/§5.2 |
| 内联 v1 | `docs/reports/INLINE-REPORT.md` §7/§8 | `--no-inline` 下 320/322 产物同旧；A64 不内联（入口短路） | §5.2/§5.3 |
| 字符串运行时 | `docs/reports/STR-RUNTIME-REPORT.md` §4.4 | 非相关 elf 293 / win 297 可编夹具 0 差异；arm64 270/270 同 | §5.3 |
| 历史缺陷批次 2 | `docs/reports/DEFECTS2-REPORT.md` §4/§6 | A64 死字节缩减；台账棘轮；qlmc_test 0 失败 | §3 |
| v5.58 参考基线 | `FINAL-GATE.md` 附录 C | 8/0/0；qlmc_test 712/0；elf_diff 279/0/4 | §3.2 |

### 5.5 auto_vec 两套判据（全过）

| 套件 | 对 v5.58 参考基线 | 对消融对照（只关自动向量化） | 结论 |
|---|---|---|---|
| `auto_vec_test` | 95 通过 / 5 失败 | **100 通过 / 0 失败 / 0 跳过** | 见下 |
| `auto_vec_dot_test` | 17 通过 / 2 失败 | **19 通过 / 0 失败 / 0 跳过** | 见下 |

- 对 v5.58 的 7 条失败**全部**是「产物与 v5.58 逐字节不同」的跨版本 A/B 项
  （非匹配夹具 / s1_basics / s4_agg / 点积夹具 / v3 arm64）；正向夹具、IR 层
  （AVXV/AVXD/AVXW 命中与负向不命中）、机器码（movdqu/paddq/pmuludq/pshufd）、
  stdout 与标量版、性能、PE、`--check-opt`、fail-fast 全程 PASS。
- 对消融对照全部转 PASS，且性能段同趟实跑：v1/v2 向量段 2.97×/2.71×、
  v3 3.81×、点积纯 SIMD 1.57×。消融对照与最终编译器只差自动向量化本身，
  是该套件 A/B 的正确控制。
- 日志：`/tmp/finalgate559/autovec_ablation_full.log`（100/0/0）、
  `/tmp/finalgate559/autovec_dot_ablation.log`（19/0/0）、
  `/tmp/finalgate559/autovec_both.log`（对 v5.58 的 95/5 + 17/2 原始输出）。

## 6. 文档收口（交付物 5）

| 文件 | 变更 | 责任人 |
|---|---|---|
| `FINAL-GATE.md` | 追加「附录 D：v5.59 最终 HEAD」（本报告的压缩版：命令/表/日志） | v5-59-2 |
| `docs/reports/FINAL-RELEASE-REPORT.md` | 新增（本文件：命令/数字/诚实边界/原始日志） | v5-59-2 |
| `RELEASE.md` | 改为 v5.59 交付总览（只写实测，未做进诚实边界） | Lead |
| `docs/06-status.md` | 追加「v5.59 性能线状态更新」并把「最终门禁」从 ⏳ 改为实测 | Lead |
| `docs/versions/v5.59/CHANGELOG.md` | v5.59 变更记录（随 `a0ed250`；门禁数字引用 `FINAL-GATE.md` 附录 D） | Lead / `a0ed250` |
| `VERSION` | **未改**（`5.59.0` 由 `a0ed250` 定；本任务未 bump） | — |

文档门禁：`check_docs.py` 在本报告与附录 D 入库后复跑 PASS（751 个 Markdown；见 §八 复跑命令）。

## 7. 诚实边界（没做/没验证）

1. **整体仍未与 C 持平**：13 项里仍明显落后的是 `b3_recursion` **3.11×**、`b77_rec_fib` **2.96×**
   （C 靠尾递归消除/递归内联）、`b65` 1.52×、`b13` 1.46×、`b28` 1.43×、`b46` 1.21×、
   `b52` 1.20×、`b61`/`b48` 1.07×、`b57` 1.02×；已打平/更快的是 `b35` 0.99×、`b62` 1.00×、`b5` 0.90×。
2. **自动向量化覆盖仍窄**：只覆盖定长数组归约/点积 + `vec[int]` 运行期上界归约；
   **A64/NEON、f64、AVX2 加宽、4 元素块未做**；尾段不足 8 个元素走原标量。
3. 内联 v1 在 76 基准无独立可测收益（b57 收益来自非负归纳）；无跨函数常量传播；
   展开器只认字面量界与单变量上界，无 `--no-unroll`；LICM 窄口径无候选（LOAD 外提等别名分析）。
4. `b13` 的 `3*n+1` 仍是 imul+add（C 为一条 `lea`）；常量左置强度削减 + `BINI→LEA` peephole
   已冻结到 v5.60（task-57），本轮未做。
5. **本报告不重复测量 76 项全量**：全量表请读 `docs/reports/PERF-REF-V559.md`（v5.58+fixes 参考基线）；
   本轮 13 项是目标验收项，两套口径不可横比。
6. 测量均在共享开发机上进行（开跑 loadavg 2.05、结束 ~2.7），`b61` 漂移 12.5%、`b48`/`b52`
   为微秒级项 —— 这些项的比值只能读同表横向。
7. `gfx_test` 仍有 1 条 SKIP（win 无显示环境的既有 `[2b]`），不是本轮新增，也未冒充 PASS。
8. qlmc_test 首跑在同一主树被第二份实例并发覆盖，产生 4 条假红；已用唯一负载串行复跑归零，
   首跑日志与本节的归因都保留，不隐藏。

## 8. 复跑命令与原始日志路径

```bash
# 0) 编译器与自举不动点
md5sum build/qlmc.exe                      # 94e85119fc166f2665741d65f3761897
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/finalgate559/bootstrap/q1.exe
wine /tmp/finalgate559/bootstrap/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/finalgate559/bootstrap/q2.exe
cmp /tmp/finalgate559/bootstrap/q1.exe /tmp/finalgate559/bootstrap/q2.exe && md5sum /tmp/finalgate559/bootstrap/q*.exe

# 1) 八项门禁（qlmc_test/elf_diff 较重，约 31 分钟）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe \
        --workdir /tmp/finalgate559/gate --json-out /tmp/finalgate559/gate.json

# 2) qlmc_test 串行唯一负载复跑（本报告正式口径）
XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe \
  > /tmp/finalgate559/qlmc_test_serial.log 2>&1; echo "EXIT=$?"

# 3) 13 项两趟交替 A/B（new vs /tmp/refbase/qlmc.exe；驱动脚本见 /tmp/finalgate559/ab13.py）
#    pass1 new→ref，pass2 ref→new，各 --langs quelmara c --reps 5
QLMC=$PWD/build/qlmc.exe WINE=$(command -v wine) python3 bench/speed/run.py --langs quelmara c \
  --reps 5 --require-complete --only b35_branch b65_random_walk b61_cache_scan b48_sum_matrix \
  b52_io_scan b62_pred_branch b57_pow_mod b3_recursion b77_rec_fib b5_string b46_strcat \
  b28_matrix b13_collatz --json /tmp/finalgate559/perf/new1.json --output-dir /tmp/finalgate559/perf/new1/build

# 4) A64 8 级行为门禁（a64_mem/arch/prologue/gfx/ucore/str2int/toml/f64）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/finalgate559/a64

# 5) auto_vec 消融对照（只关自动向量化本身，作为该套件 A/B 的正确基线）
python3 - <<'EOF'
src = open('bootstrap/qlmc/qlmc.qma', encoding='utf-8').read()
a = "fn _avx_try(fc: FnCtx, nd: Node) -> int {\n"
b = "fn _avxw_pre(fc: FnCtx, nd: Node) -> int {\n"
src = src.replace(a, a + "    return 0\n", 1).replace(b, b + "    return 0\n", 1)
open('/tmp/finalgate559/ablate/qlmc_noavx.qma','w',encoding='utf-8').write(src)
EOF
wine build/qlmc.exe build /tmp/finalgate559/ablate/qlmc_noavx.qma --target win -o /tmp/finalgate559/ablate/qlmc_noavx.exe
XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all python3 tests/auto_vec_test.py \
  --qlmc build/qlmc.exe --baseline /tmp/finalgate559/ablate/qlmc_noavx.exe          # 100/0/0
XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all python3 tests/auto_vec_dot_test.py \
  --qlmc build/qlmc.exe --baseline /tmp/finalgate559/ablate/qlmc_noavx.exe          # 19/0/0
# 对照：对 v5.58 参考基线的原始输出（7 条跨版本字节 A/B 在这里出现）
python3 tests/auto_vec_test.py     --qlmc build/qlmc.exe --baseline /tmp/refbase/qlmc.exe      # 95/5
python3 tests/auto_vec_dot_test.py --qlmc build/qlmc.exe --baseline /tmp/refbase/qlmc.exe      # 17/2

# 6) 文档门禁
python3 tools/dev/check_docs.py
```

| 类别 | 路径 |
|---|---|
| 门禁日志/JSON | `/tmp/finalgate559/gate/logs/`、`/tmp/finalgate559/gate.json` |
| qlmc_test 串行复跑 | `/tmp/finalgate559/qlmc_test_serial.log` |
| 首跑并发假红证据 | `/tmp/finalgate559/gate/logs/qlmc_test.log` |
| 13 项 A/B 原始日志/JSON | `/tmp/finalgate559/perf/{new1,new2,ref1,ref2}.{log,json}`、`/tmp/finalgate559/perf/ab13_final.json` |
| 自举不动点产物 | `/tmp/finalgate559/bootstrap/{q1,q2}.exe` |
| IR 证据（b35） | `/tmp/finalgate559/ir_b35.txt` |
| auto_vec 日志 | `/tmp/finalgate559/autovec_ablation_full.log`（消融对照 100/0/0）、`/tmp/finalgate559/autovec_dot_ablation.log`（19/0/0）、`/tmp/finalgate559/autovec_both.log`（对 v5.58 基线） |
| A64 行为门禁日志 | `/tmp/finalgate559/a64_gates.log`、`/tmp/finalgate559/a64/logs/` |
| 消融对照产物/日志 | `/tmp/finalgate559/ablate/`（`qlmc_noavx.exe` md5 `961267c2…` 与三分对照产物） |
