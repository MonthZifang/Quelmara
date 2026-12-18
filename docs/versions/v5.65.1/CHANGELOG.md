# v5.65.1 CHANGELOG —— b23_lcs 嵌套归纳变量放宽 + PE 线程 teardown 竞态真修

> 日期：2026-12-18（UTC）　基线：v5.65.0 → 本版 `VERSION` = **5.65.1**

## 一、版本定位

v5.65.1 收掉 v5.65.0 遗留的两项：`b23_lcs`（v5.64.1 起既存回归，任务书
v5.65.1 必修正）与 PE 线程 teardown 竞态（task-19）。无新增开关位。

## 二、b23_lcs 嵌套归纳变量放宽（task-21）

- 根因：b23 的 `(c*11+5)%4` 走 7 条有符号模链，是两个保守闸门叠加——
  ① `_nn_ivar_defs_ok` 要求 c 的 4 处写都保非负，但回拷段被 AVXM 改写成
  `c = c + (cnt>>>1)<<1` 非负证不出；② 即便 `--no-avxm`，`_nn_loop_induct`
  的 v4.132 闸门「入口定义不能落在任何回边区间」仍整条拒绝。
- 修法：多写路径（`ivar_two==0`）放宽入口回边闸门（非负性由全函数每一处写
  保证，与入口落点无关）；`_avxm_pre`(w=8) 的 k 推进改为两次 `k=k+blocks`
  （指令数不变、语义逐位同）+ 新增 `_nn_step_nonneg`（直线可达 + 逻辑右移
  ⇒ 非负）。`ivar_two==1` 判据/产物逐字节不变。
- 数字：b23 内层 `%4` **9 条模链 → 5 条**（`cqo/shr/add/sub` 消失）；
  **b23 −17.3~18.2%**；perf stat instructions 47.06M→38.01M（−19.2%）、
  branches 不变；Q/C 1.81× → 1.60×。
- 76 项产物：**75/76 逐字节相同，仅 b23 变**。
- 夹具：`tests/nn_nested_ivar_pos.qma` / `nn_nested_ivar_neg.qma`（四路一致：
  stage-0 PE / qlmc PE 修前修后 / qlmc ELF / qemu-aarch64）。
- 报告：`docs/reports/NN-NESTED-IVAR-REPORT.md`。

## 三、PE 线程 teardown 竞态真修（task-19）

- 现象：s67 去 `sleep_ms` 后 ~1% 概率 rc=139（main 返回即 ExitProcess，
  运行中的线程被撕掉）。
- 修法：`RT_TSTART_WRAP` 线程入口在用户函数返回后写块 `[+24]=1`；
  `thread_start` 记录 `[handle,block,next]` 原子头插 bss 链表；
  `_gen_entry` 在 `call main` 后等待 `[+24]==1` 的线程
  `WaitForSingleObject(h,2000ms)+CloseHandle`，长活线程不等（保持 main
  返回即杀线程语义）。仅 PE+用到 `thread_start` 时生效，其余程序产物不变。
- 证据：s67 去 sleep → **2000/2000 rc=0**；简化形状 2000/2000；长活线程
  0.12s 自然退出；`tstart_longrun` 新差分夹具；`qlmc_test` 883/0（分支）；
  `elf_diff` 348/0（分支）；编译器 36e5b89d（分支）。
- 报告：`docs/reports/TSTART-TEARDOWN-REPORT.md`。

## 四、门禁与三端

### 4.1 门禁（发布树 `f5a6bc83`，编译器 `675e3bc0`）

`gate_all --compiler build/qlmc.exe` → **24/24 PASS / 0 FAIL / 0 SKIP**
（exit 0，`/tmp/v651gate/gate/summary.json`，head `f5a6bc83`，dirty 0，67m20s）：
qlmc_test **887/0**、elf_diff **350/4/0**、bootstrap `q1==q2==675e3bc0`、
gfx 25/0/1、autovec/autovec_dot、ucore 全 PASS。

### 4.2 自举

q1（v5.65.0 编译器 61fc589b 编本版源码）→ **q2 == q3 == `675e3bc0`**
（1,957,888 B）；gate bootstrap `q1==q2` PASS。集成树（v651prep）独立复核
q1==q2==q3 同 md5。

### 4.3 性能回归门禁（`perf_gate`，76 项 vs 冻结基线 = v5.64.1 发布编译器）

**PASS**（exit 0，`/tmp/v651gate/perf/summary.json`，起跑 loadavg 1.57、噪声
p90 9.3%）：**真实回归 0**、改善 5、存疑 3、体积回归 0。
- **b23_lcs**：AB 交替 3 轮 × min-of-11 **−17.3%**（6.69→5.53 ms），
  Q/C 1.81×→1.60×；内层 `%4` 9 条模链→5 条（`cqo` 1→0）；校验和 `1498` 不变。
- 76 项产物：**75/76 逐字节相同，仅 b23 变**（join-fix 不碰 benchmark）。

### 4.4 三端

- **A64 12 级：12 PASS / 0 FAIL / 0 SKIP**（498 s，`/tmp/a64_v651.log`；
  含 a64_exec 295 PASS / 0 FAIL / 86 SKIP 与 gfx 25/0/1）。
- A64 执行级 sweep：**476 例无分叉**（SAME 295 / ENV_DIFF 2 / A64_REJECT 93 /
  SKIP_BOTH 81 / SKIP_TIMEOUT 5；DIFF=0 / TIMEOUT=0 / EXEC_ERR=0）。
- PE 线程 teardown：`tstart_teardown_test.py --runs 2000` → **{0: 2000}**
  （232.3 s），长活线程 0.12 s 自然退出；不用 `thread_start` 的 PE 产物逐字节不变。
- `run_win_tests`（winsuite 分支加固 runner，md5 `ddb8bf92`）：**340 PASS /
  0 FAIL / 17 SKIP（357 条判定，2595.0 s，06:48–07:31 UTC，compiler
  675e3bc0）**；[9b] stage-1 差分 qlmc_test 887/0、自举五级链 PASS、parser
  503/0、并行 -j4×60 PASS；SKIP 全为平台性（非 Windows 的 PE 服务端/调试
  API）。v5.65.0 的 [9b] 超时假红未复现。日志
  `/tmp/v651gate/win/win_suite_v651.log`（sha256 `8a28932e…`）。


## 五、已知问题

1. `join(thread_start(...))` 仍不支持；stage-0 运行库未改（同一竞态只统计
   脚本覆盖，不进 CASES）。
2. `b68_bit_matrix` 1.43–1.52×（push 快路径让位）、A64 侧 AVXM/AVXDP 新形状、
   P-D `i*C` 归纳强度削减仍待。
3. binrec 未达 ≥20% 目标（B 线窄 CSE 待）。
4. `07-gaps` D06/D08/§4.8/§4.11/§7.74 等残余仍待缺陷线。
