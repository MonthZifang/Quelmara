# v5.63.0 — 标量 codegen 三pass（P-A/P-B/P-C）+ 自动向量化 v6（Floyd min-plus）

- 日期：2026-12-17
- 基线：v5.62.0

本版把两条已独立验证的优化线合入同一条 master 并升版：

- **标量 codegen 线（task-5）**：MOV 就地化（P-A）、链式累加扩到 MUL（P-B）、
  LEA 折叠（P-C，**实测负收益后改为默认关**）。目标差距是
  "内层循环每轮多 2–7 条"的 2-地址搬移（`docs/reports/PERF-RESIDUAL-AUDIT.md`
  §0 第 (2) 类）。
- **自动向量化线（task-6）**：Floyd-Warshall 最内层 min-plus 行更新识别为
  `OP_AVXF`，x86-64 SSE4.2/SSE2 双路径 + A64 NEON 双端发射。

两条线各自带正/负夹具、`--no-*` 回退开关、自举不动点与 76 项产物/性能回归。

## 一、标量 codegen（`licm-lea-17` → merge `8f69fe7a`）

### 1. P-A MOV 就地化（`_opt_inplace`）

- 形状：`T = op …` 紧跟 `MOV V = T`（T 单定义单使用、`TY_INT`、非聚合、
  非取址逃逸）；把生产者的 `dst` 直接改成 `V`、`MOV` 改 `NOP`，`use/ndef`
  清零，`vstart` 前移。
- 关掉它：`--no-inplace`。判据：三个开关全关时产物与 v5.62 基线**逐字节相同**
  （7 个程序实测全同）。
- 顺带修掉 hotfix：`use/ndef/vty/vpin/vstart` 长度在个别 IR 下与 `vloc`
  不同步 → 逐项夹紧。修复前 `--no-bounds-check` 下 `b7_sort`/`b55_hash_chain`
  编译期 `vec index out of bounds` fail-fast；修复后 76/76 可编。

### 2. P-B 链式累加扩到 MUL（`_opt_chain_add`）

- `T = V * X` → `V = T + Y` 两条改写为 `MUL V,V,X` → `ADD V,V,Y`，零搬移。
- 语义：低 64 位乘法在 signed/unsigned 下逐位相同（模 2^64 回绕），
  与 C 的 `int64_t` 乘法一致；判据含 `T` 单定义单使用、`b != v` 等。
- 关掉它：`--no-inplace`。

### 3. P-C LEA 折叠（发射期，`_emit_lea_add`）

- `ADD d = a + b`（三者 GPR、`d != a`、`d != b`）→ `lea d, [a + b]`，省一条
  `mov`。
- **默认关**：实测 b14_fibiter 的循环携带链 `t = a + b` 被换成 3 周期 `lea`
  （原 `mov` 被重命名消掉、只剩 1 周期 `add`）后墙钟 **+10.5%**，而 6 个目标
  基准上 LEA 专属收益 <2%。改为 `--lea` 显式开启，`--no-lea` 幂等关闭。

### 4. 实测（同机、进程内 ns、min-of-5）

| 基准 | v5.62.0（ms） | v5.63.0 标量线（ms） | 比值 |
|---|---:|---:|---:|
| b45_accumulate | 11.69 | 10.09 | **0.864** |
| b72_sort_insert | 23.02 | 22.29 | 0.968 |
| b18_insertion | 1456.41 | 1417.69 | 0.973 |
| b44_stack_sim | 7.75 | 7.60 | 0.980 |
| b28_matrix | 34.36 | 33.77 | 0.983 |
| b14_fibiter | 367.86 | 369.48 | 1.004 |

几何均值 **0.961**（−3.9%），无 >5% 回退。76 项全表与报告见
`docs/reports/INDUCT-LEA-REPORT.md`。

### 5. 夹具与开关

- `tests/loop_induct_pos.qma`：P-A/P-B/P-C 形状 + assert 期望值；
- `tests/loop_induct_neg.qma`：取址逃逸、循环内二次写、2^64 回绕、指针别名、
  条件写 phi 五个不可等价反例；
- 两条都进 `tests/qlmc_test.py::CASES`，`check_cases --strict` 棘轮通过。

## 二、自动向量化 v6（`avxf` → merge `3bf9f5ff`）

### 1. 形状与发射

- 形状：`while c < B { d1 = mem_load64(dp, base1+c); d2 = ba +
  mem_load64(dp, base2+c); if d2 < d1 { mem_store64(dp, base1+c, d2) } c = c+1 }`
  —— 同一行内连续 j 的 min-plus 归约。
- x86-64：运行期 CPUID 在 SSE4.2（`pcmpgtq`）与 SSE2 基线（32 位高低半字拼
  有符号 64 位比较）之间选，4 块/轮；
- A64：NEON `uqsub/cmeq/bsl`（9 条/2 元素，8 元素/轮）；
- 运行期守卫：负起点、空循环、大数回绕、行重叠（别名）任一不满足整段交回标量。

### 2. 实测（两趟 × min-of-5 交替 A/B）

| 基准 | v5.62.0（ms） | v5.63.0（ms） | 两趟比值 |
|---|---:|---:|---:|
| b49_floyd | 1.774 / 1.793 | 0.802 / 0.803 | **0.66 / 0.66** |

b49 对 C（`gcc -O2`，1.211/1.225 ms）从 1.47× 降到 **0.66×**；76 项产物
**75 同 / 1 变**（仅 b49）；`--no-avxf` 下 **76/76 与基线逐字节相同**。

### 3. 夹具与报告

- `tests/auto_vec_floyd*.qma`（正/负/双端）、`tests/auto_vec_floyd_test.py`
  （SSE2/SSE4.2/NEON/回退/守卫矩阵）；
- `tools/dev/opt_diff_fuzz.py` 新增 floyd 形状（40 例 0 semantic 分叉，
  coverage 表新增 AVXF 列）；
- 报告 `docs/reports/AUTOVEC6-REPORT.md`。

### 4. 开关位冲突（合入时定案）

两条线各自把首个回退开关放在 `SW_TARGET` bit 19。合入时把 AVXF 挪到
**bit 22**：19=`--no-induct`、20=`--no-lea`、21=`--no-inplace`、22=`--no-avxf`，
互不串扰；`_set_target`/`_set_arch` 的保留位掩码同步。

## 三、门禁（合入态）

- 自举不动点：冷编 `q2 == q3`（合并后编译器 sha256 见 `06-status.md`）；
- `gate_all` 24 项（8 main + 10 aux + 6 feat）：见门禁结论；
- `check_docs` / `check_cases --strict --max-gap 108` / `check_op_names` /
  `check_frame_slots` / `check_bad` / `auto_vec*` / `elf_diff`；
- 76 项 vs C 全量对拍与逐项比值：见 `docs/reports/PERF-V563.md`
  （数字单一来源：精确计数只写在 `docs/06-status.md` 与本文件）。

## 四、环境敏感 flake（既有，非本版回归，移交缺陷线）

| 项 | 现象 | 复现率（实测） | 修法 |
|---|---|---|---|
| `s67_thread_elf`（PE+wine） | 退出期 rc 0 vs -11，stdout 完整相同 | 发布编译器 3/522、stage-0 2/100、老基线 1/200；ELF 0/400 | 夹具末尾留 30ms 或退出蹦床标志（task-14） |
| `s52_rtelf` | `print(dt >= 10)` 压线，两侧都会量出 9ms | 两侧 0–1% | 下界改 5ms 或同一次 sleep 多轮取最小（task-14） |
| `t167_sendtimeout` | 固定端口 18073–18075，并发时绑定失败 | 串行 3 次全 PASS，并发复现 | `listen(0)` 动态端口（task-14） |

三者均**不放宽 qlmc_test/elf_diff 判据**，按"既有 flake + 证据"处理，
修复归属 `DEFECT-LEDGER` 台账。

## 五、v5.63 合入态三端复跑（release 提交 `650b7523`，编译器 md5 `c3d21e46`）

隔离 worktree `/root/Quelmara/wt-threeend563`（detached `650b7523`）+ 发布编译器快照，
`DISPLAY=:77` 下跑：

```bash
bash tools/dev/three_end_gate.sh --qlmc build/qlmc.exe \
  --workdir /tmp/three_end_v563 --only a64,elf_diff,sweep,bootstrap
```

结果：**4 PASS / 0 FAIL / 0 SKIP**（`/tmp/three_end_v563/summary.json`，qlmc md5
`c3d21e467531b4834fc7be4c75a1e863`）：

| 项 | 结果 | 耗时 |
|---|---|---:|
| a64（12 级，含三端 gfx 第 4 级） | PASS | 135.85 s |
| elf_diff（PE↔ELF 差分） | PASS | 716.75 s |
| sweep（A64 执行级全量扫描） | PASS | 87.86 s |
| bootstrap（qlmc==q1==q2==q3） | PASS | 15.35 s |

冷编自举（`python3 tests/bootstrap_test.py --strict --keep`）：stage-2 与 stage-1
产物 **111/111 组逐字节一致**（2 组按平台跳过：s110_epoll_echo / s50_syscall）、
错误路径干净退 2、不动点 stage-2==stage-3、`-j auto == -j1` 全 PASS。

win 套件（`tests/run_win_tests.py`，隔离 worktree）另轮重跑：v5.63 变更全部在
优化器/代码生成，PE 语义由 `gate_all` 的 qlmc_test（PASS=803 FAIL=0）与 elf_diff
覆盖；v5.62 发布态的完整 win 套件证据见 `docs/reports/THREEEND-V562-FULL.md`
（334 通过 / 2 环境假红 / 17 跳过，逐条复验后产品级 0 失败）。
