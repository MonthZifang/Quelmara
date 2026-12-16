# A64-BSS-GATE-VERIFY —— `a64_bss_align` 第 10 级门禁接线独立复核

- 任务：`task-115`；目标锚 goal-418dd742「所有改动合入 master 并通过门禁」+「三端完整测试」。
- 分支：`bssgate`，基于 master `19745f0e`（v5.61 发布收口 commit）。
- 结论：**接线正确、可合入**。最终编译器 md5 `0a3e920a` 上完整 10 级门禁
  **10 项通过 / 0 失败 / 0 跳过**；第 10 级单独跑 40 项通过 / 0 失败。
- 机器：Intel Xeon D-1581 @1.80GHz（24 逻辑核）；Linux 7.0.0-44；wine 10.0；
  qemu-aarch64 10.2.1；编译器 `build/qlmc.exe`（PE，wine 运行）md5 `0a3e920a`。

## 1. 为什么做这条

`task-105`（A64 `.bss` 8 字节对齐）合入时新增了 `tests/a64_bss_align.qma` 与
`tests/a64_bss_align_test.py`（36 项主判据 + 4 项判据自检），但
`tools/dev/run_a64_gates.sh` 的清单仍停在 9 级 —— **新判据没有任何统一门禁 /
CI 会跑**（CI 的对应 step 就是一条 `bash tools/dev/run_a64_gates.sh`）。这正是
v5.59 集成时暴露过的同一类问题（「夹具登记了、门禁没接线」，见
`docs/reports/LEDGER-RED-REPORT.md` / `docs/reports/GATE-AUX-REPORT.md`）。

分支 `bssclose` 上已有一笔**未合入**的提交 `4782dc5f`（作者 Quelmara CI，
base `94da908d`，只改 `tools/dev/run_a64_gates.sh`，+55/−2）。本条不重复实现，
做两件事：把它 cherry-pick 到发布后的 master 上（`7dc63068`），并用最终编译器
独立实跑 10 级，给出可直接合入的证据。

## 2. 改动范围（只接线，不新增 / 不放松判据）

`git show 7dc63068 --stat` → `tools/dev/run_a64_gates.sh | 57 +++++++++--`（1 文件）。
逐段核对：

| 段 | 内容 | 是否改变判据 |
|---|---|---|
| `GATE_IDS` / `GATE_TITLES` / `GATE_TIMEOUTS` | 追加 `a64_bss_align`（超时 900s） | 否（只登记） |
| `usage()` 清单 | 9 级 → 10 级 | 否（文案） |
| `parse_counts()` | 从测试自己的两行「自检：…」「汇总：…」求和 | 否（只解析既有输出） |
| 主循环 `a64_bss_align)` | `--self-test` + `--qlmc …` 主跑；缺 qemu 时降级 `--no-qemu` 并记 SKIP | 否（与 `a64_f64`/`a64_str2int` 同一降级口径） |

失败方向安全：`--only` 未知项仍报错；`GATE_IDS` 之外没有任何行为改动；
缺 qemu 时是 **SKIP 不是 PASS**（`G_VERDICT=SKIP` + 注明「8 个 residue 变体的
执行级对拍跳过」），不假绿。

`bash -n tools/dev/run_a64_gates.sh` → 语法 OK。

## 3. 实跑证据

### 3.1 `--list`：10 级

```
 8. a64_f64       A64 块 7：f64（编码/发射/print，x86 vs qemu 三通道）
 9. a64_exec      A64 执行级差分（内部 syscall 号分叉 + 420 夹具两格执行对拍）
10. a64_bss_align A64 .bss 8 字节对齐（零堆分配 + static_word + 原子，qemu）
```

### 3.2 第 10 级单独跑（空闲机，workdir `/tmp/bssgate`）

```
[1/1] a64_bss_align  A64 .bss 8 字节对齐（零堆分配 + static_word + 原子，qemu） …
        PASS（40 通过 / 0 失败）  退出码=0 耗时=3.01s 日志=/tmp/bssgate/logs/a64_bss_align.log

== 汇总：1 PASS / 0 FAIL / 0 SKIP ==（总耗时 3.02s）
```

无 qemu 时应为 SKIP —— 本机 qemu 可用，所以是完整执行级判据。

### 3.3 完整 10 级（workdir `/tmp/bssgate-full2`，与其它队友的 gate 并发）

```
== 汇总：10 PASS / 0 FAIL / 0 SKIP ==（总耗时 381.28s）
  PASS a64_mem       41 通过 / 0 失败                 1.75s
  PASS a64_arch      22 通过 / 0 失败                 1.66s
  PASS a64_prologue   5 通过 / 0 失败                 0.22s
  PASS gfx           25 通过 / 0 失败 / 1 跳过        28.35s
  PASS ucore_parity  10 通过 / 0 失败                 8.04s
  PASS a64_str2int   48 通过 / 0 失败                 0.56s
  PASS toml_serial   64 通过 / 0 失败                 2.37s
  PASS a64_f64       44 通过 / 0 失败                 1.44s
  PASS a64_exec     247 通过 / 0 失败 / 82 跳过       53.67s
  PASS a64_bss_align 40 通过 / 0 失败                283.08s
EXIT:0
```

说明：
- `a64_exec` 的 82 跳过是既有口径（A64 编译期点名拒绝 / 两侧都编不出，
  `SKIP_BOTH` 不算红，见 `docs/reports/A64-EXEC-SWEEP.md`），不是本次接线引入的。
- `a64_bss_align` 本次 283s 是因为同机还有 2 份 `qlmc_test.py`（wine）在跑，
  单个 wine 编译被拉长到数秒；空闲机同一项 3.01s（§3.2）。判据与结果不受影响，
  900s 超时未触发。
- 与发布文档的已知计数一致：`a64_mem` 41 / `arch` 22 / `prologue` 5 /
  `gfx` 25+1SKIP / `ucore` 10 / `str2int` 48 / `toml` 64 / `f64` 44。

### 3.4 首趟「假红」如实记录

第一趟（`/tmp/bssgate-full`）在 `gfx` 项报红：

```
        FAIL：找不到 build/qlmc.exe（先把 qlmc 编出来）
        FAIL （未解析到子项计数）  退出码=1 耗时=0.09s
```

原因：`tests/gfx_test.py` 按 **cwd 下 `build/qlmc.exe`** 解析编译器，而独立
worktree 的 `build/` 是 gitignore 的，里面没有编译器；这不属于接线缺陷（CI /
主树里 `build/qlmc.exe` 是构建产物）。把主树最终编译器拷进
`wt-bssgate/build/qlmc.exe`（md5 `0a3e920a`）后重跑 → §3.3 全绿。判据未改、
未跳过。

### 3.5 `parse_counts` 口径证据

```
$ grep -E "^(自检|汇总)：" /tmp/bssgate-full2/logs/a64_bss_align.log
自检：4 通过 / 0 失败
汇总：36 通过 / 0 失败 / 0 跳过
```

求和 = 4 + 36 = 40，与摘要行里的通过计数一致（没有把「跳过」混入通过）。

## 4. 与发布文档的差异（交 Lead 决定）

`RELEASE.md:35/49` 与 `FINAL-GATE.md` 附录 F（`:788/:798`）写的是
`run_a64_gates` **9 级**。合入本分支后脚本是 10 级；两处表述会落后一档。
本条**不修改发布文档**（避免与正在进行的发布验证/收口 commit 抢同一区域），
建议合入后由 Lead 统一把两处改成 10 级并补一句
`a64_bss_align（v5.61 合入后接线，见 docs/reports/A64-BSS-GATE-VERIFY.md）`；历史报告
（THREE-END-GATE/B66/SCOPE 等写 8 级/9 级）是当时口径，不要回改。

## 5. 未覆盖边界

- 只接线已存在的判据；不改 `tests/a64_bss_align_test.py` 的 36 项本身。
- CI runner 缺 qemu 时该级记 SKIP（与 `a64_f64` / `a64_str2int` 同口径），
  真实执行级判据只在有 qemu 的机器上生效。
- 多线程 A64 原子竞争仍未验证（task-105 已登记），本门禁只覆盖
  `.bss` 对齐导致的 `ldaxr` 非对齐风险。

## 6. 复跑命令

```bash
cd /root/Quelmara/wt-bssgate
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # worktree 没有 build/ 产物
bash tools/dev/run_a64_gates.sh --list
bash tools/dev/run_a64_gates.sh --only a64_bss_align --qlmc build/qlmc.exe --workdir /tmp/bssgate
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/bssgate-full2
```

原始日志：`/tmp/bssgate-full2/logs/*.log`、`/tmp/bssgate-full2/summary.md`；
首趟假红日志：`/tmp/bssgate-full/logs/gfx.log`。

## 7. 同期背景（不是本条实跑，仅交叉参考）

同一编译器（md5 `0a3e920a`）上，另一份 `gate_all` 24 项全跑的结果是
24 项通过 / 0 失败 / 0 跳过（日志 `/root/tmp/final561c/gate.log`，
qlmc_test 777 通过 / 0 失败、elf_diff 306 通过 / 0 失败 / 4 跳过、
bootstrap 不动点通过）。本条只对其中的 A64 10 级负责。
