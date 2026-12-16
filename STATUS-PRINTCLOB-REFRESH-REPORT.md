# STATUS-PRINTCLOB-REFRESH-REPORT —— printclob 合入态 06-status 生成区块真漂移修复（8 处清零）

- 任务：task-108（goal-418dd742「所有改动合入 master 并通过 check_docs/check_cases/qlmc_test/自举不动点与性能回归门禁」）。
- 被测合入态：master HEAD `65f4791c`「merge printclob: PRINT/SYSCALL 进 alloc/LICM/load-hoist 跨调用屏障」。
- 工作树 / 分支：`/root/Quelmara/wt-statusfix`，分支 `statusfix`（基于 `65f4791c`）。
- 本机：Linux x86-64，24 核；官方编译器主树 `build/qlmc.exe` md5 `f109342a90fbd7bfa233c716f53d7738`（1,784,832 B）。
- 写域：`docs/06-status.md`、`docs/status-results.json`、本报告。**不改编译器/std/tests/bench/VERSION/gate_all.py**。

## 0. 结论（先看这里）

| 项 | 修前 | 修后 |
|---|---|---|
| `gen_status_doc.py --check --run --tier fast`（真漂移档） | **rc=1，8 处不一致**（主树实测） | **rc=0，0 处** |
| `gen_status_doc.py --check`（结构档） | rc=0（结构档看不到真漂移） | rc=0 |
| `check_status_doc.py` / `--run-fast` | 结构档 PASS / 重跑档 **rc=1** | PASS / **rc=0** |
| `check_docs.py` | rc=0 | rc=0 |
| `backlog_gen.py --check` | rc=0 | rc=0 |
| `gate_all.py --only aux`（10 项） | — | **10 PASS / 0 FAIL / 0 SKIP** |
| 只动生成区块 | — | 三个 GENERATED 区块替换占位符后 **两份文档逐字节相同**（631,239 B 对 631,239 B） |

根因：printclob 合入使 `bootstrap/qlmc/qlmc.qma` **+16 行**（47,615→47,631）、`tests/` 新增 1 个夹具
（`tests/licm_print_clobber.qma`），而 `docs/06-status.md` 的三个 GENERATED 区块与
`docs/status-results.json` 仍停在 `cbec09be`（scope 合入后）的采集。这是 task-64/task-72 已
登记过的同一模式：**结构档绿 ≠ 数字新**，必须在合入态用生成器真跑刷新。

## 1. 修前实测（复现）

### 1.1 主树（有 build/qlmc.exe，能测端到端自举）——8 处

```text
$ cd /root/Quelmara/Quelmara && python3 tools/dev/gen_status_doc.py --check --run --tier fast
...
FAIL：docs/06-status.md 的机器生成区块与 docs/status-results.json 不一致（8 处）
  - 声明级 AST 对拍：结果漂移
      文档：**PASS=453 FAIL=0**（454 个源文件，跳过 17）
      结果：**PASS=454 FAIL=0**（455 个源文件，跳过 17）
  - 词法器对拍：结果漂移
      文档：**PASS=582 FAIL=0**（589 个源文件，SKIP 7）
      结果：**PASS=583 FAIL=0**（590 个源文件，SKIP 7）
  - 第 6 行不同  优化        20317 → 20322
  - 第 7 行不同  寄存器分配  20879 → 20884
  - 第 8 行不同  x86-64 编码 25572 → 25588
  - 第 9 行不同  ELF64 写出  44994 → 45010
  - 第 10 行不同 PE32+ 写出 45065 → 45081
  - 第 14 行不同 核心 52436 → 52452 行；自举占比 56.4% → 56.5%；qlmc.qma 47615 → 47631 行
退出码 rc=1
```

### 1.2 干净工作树（无 build 产物）会多出第 9 处 —— 这是自举探针的**环境依赖**

```text
$ cd /root/Quelmara/wt-statusfix && python3 tools/dev/gen_status_doc.py --check --run --tier fast
FAIL：... 不一致（9 处）
  - 第 15 行不同
      文档：端到端自举（stage-2 编自己 → stage-3，逐字节相同）：**✅ 成立**。
      结果：端到端自举（stage-2 编自己 → stage-3，逐字节相同）：**未测（tests/bootstrap_test.py 不可用或超时）**。
```

原因（`tools/dev/selfhost_status.py: fixpoint_ok()`）：端到端判据用 **`build/qlmc.exe` 编自己 → s2 → s3**
比对，干净工作树里没有该产物就返回 `None` → 渲染成「未测」。所以**生成 06-status 的工作树必须带
合入态编译器**（本任务按此执行，见 §3）。这一条不是缺陷，但属于「生成器对工作树有隐含前置」，
建议写进文档/CI（见 §7）。

## 2. 修法（生成器产出，零手改）

```bash
cd /root/Quelmara/wt-statusfix
mkdir -p build && cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe   # 合入态编译器，见 §3
python3 tools/dev/gen_status_doc.py --run --tier fast
# 采集 8 个套件：lexdiff, parsediff, bodydiff, emitdiff, gen_stdlib_doc,
#                doc_std_missing, selfhost_status, artifacts
# 已写入 docs/status-results.json
# 已更新 docs/06-status.md 的 3 个机器生成区块
```

- `tools/dev/gen_status_doc.py --run --tier fast` 退出码 0（采集日志 `/tmp/status108/collect.log`）。
- **heavy 套件（qlmc_test / bootstrap_test / qlmc_coverage / parallel_j4_gate / elf_diff /
  irdiff / run_win_tests / gzip/ecdsa/x509 族）本轮不重跑**（与在跑的合入态门禁/基准并发会
  造成污染且耗时数十分钟）。它们在 JSON 里保留旧采集与其 commit 戳（`3cf7658` / `121f404`），
  文档表格里同样保留——如实反映「这批数字是旧采集」。下次全量采集：
  `python3 tools/dev/gen_status_doc.py --run --tier all`。

## 3. 编译器指纹与并发重建（重要）

- 本任务**没有**触碰主树 `build/qlmc.exe`。实测期间它正被其它 agent 于 merge 后重建：
  第一次读数拿到 `55fac958…`（1,784,832 B），数秒后变为 `f109342a…`（同大小）——前者是**写到一半的
  半截文件**（md5 与大小都对不上稳定态），因此任何在构建窗口内读它的门禁都可能拿到坏二进制。
- 稳定后指纹：`f109342a90fbd7bfa233c716f53d7738`，1,784,832 B，mtime `2026-12-15 23:26:42`
  （merge `65f4791c` 于 23:26:25 完成之后）。连续 3 次读数一致。
- **确认它是 printclob 修复后的编译器**（否则本任务的 e2e 探针没有意义）：
  - `licm1.qma`（task-101 最小复现）→ ELF `22 22 22 66` rc=0；PE(wine) `22 22 22 66` rc=0。
    修前官方编译器为 ELF `22 1 1 24` / PE `22 33 33 88`；stage-0 正确值 `22 22 22 66`。
- 工作树里的 `build/qlmc.exe` 是上述二进制的副本（`md5sum` 相同），仅用于 `selfhost_status`
  的 s2/s3 不动点探针；`artifacts` 套件走 stage-0（`tools/stage0/qlm_cli.py`），不依赖它。

## 4. 修后验证（全部真实输出）

```text
$ python3 tools/dev/gen_status_doc.py --check
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）           rc=0

$ python3 tools/dev/gen_status_doc.py --check --run --tier fast
收集 8 个套件全 PASS 后：
PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致（20 个套件有采集结果）           rc=0

$ python3 tools/dev/check_status_doc.py
PASS：check_status_doc（结构档）—— 06-status 机器生成区块无漂移                          rc=0

$ python3 tools/dev/check_status_doc.py --run-fast
PASS：check_status_doc（重跑 fast 档）—— 06-status 机器生成区块无漂移                     rc=0

$ python3 tools/dev/check_docs.py
检查 790 个 Markdown 文件 … PASS：无过期断言、索引完整、版本目录完整、
数字单一来源、版本号同源                                                                  rc=0

$ python3 tools/dev/backlog_gen.py --check
PASS：docs/BACKLOG.md 与真实枚举一致                                                      rc=0

$ python3 tools/dev/gate_all.py --only aux --compiler build/qlmc.exe --workdir /tmp/status108/gateaux
== 汇总：10 PASS / 0 FAIL / 0 SKIP ==（总耗时 42.89s）                                    rc=0
```

`--run-fast` 复跑本身也把自举探针跑了一遍：`端到端自举（build/qlmc.exe 编自己 → s2 → s3，逐字节相同）：✅ 成立`。

## 5. 只动生成区块的证明

`docs/06-status.md` 的三个区块名：`test-suites`、`artifacts`、`selfhost`。把两份文件（修前 `git show`
副本 / 修后工作树）里每个 `<!-- BEGIN GENERATED: X -->…<!-- END GENERATED: X -->` 的**块体**替换成
固定占位符后比较：

```python
pat = re.compile(r'(<!-- BEGIN GENERATED: [a-z_-]+ -->)(.*?)(<!-- END GENERATED: [a-z_-]+ -->)', re.S)
mask = lambda s: pat.sub(lambda m: m.group(1) + '\n@@PLACEHOLDER@@\n' + m.group(3), s)
mask(before) == mask(after)   → True
```

- 三个区块名两侧一致：`['test-suites', 'artifacts', 'selfhost']`。
- 掩码后 `diff` **为空**；文件字节数 631,239 → 631,239（未增删行）。
- `git diff --stat`：

```text
 docs/06-status.md        | 24 ++++++++--------
 docs/status-results.json | 72 ++++++++++++++++++++++++------------------------
 2 files changed, 48 insertions(+), 48 deletions(-)
```

实际内容变化（全部落在区块内）：`test-suites` 的 lexdiff/parsediff/bodydiff/emitdiff/gen_stdlib_doc/
doc_std_missing 行（计数 + 采集时间 + commit 戳），`selfhost` 的 5 个阶段行号与总量行；`artifacts`
渲染结果不变（示例产物字节数未变，JSON 里只换了采集戳）。

## 6. 数字变化明细（`docs/status-results.json`）

| 套件 | 变化 |
|---|---|
| lexdiff | `pass 582 / total 589` → **`583 / 590`**（SKIP 7 不变；新增 `tests/licm_print_clobber.qma`） |
| parsediff | `pass 453 / total 454` → **`454 / 455`**（跳过 17 不变） |
| selfhost_status | `qlmc_lines 47615 → 47631`；`core_lines 52436 → 52452`；阶段行号 优化 20317→20322、寄存器分配 20879→20884、x86-64 编码 25572→25588、ELF64 44994→45010、PE32+ 45065→45081；`e2e ✅ 成立`、`stage0_lines 40458` 不变 |
| emitdiff / bodydiff / gen_stdlib_doc / doc_std_missing / artifacts | 指标不变，仅采集时间戳 + commit 戳 `cbec09be → 65f4791c` |
| 其余（qlmc_test/irdiff/bootstrap_test/qlmc_coverage/parallel_j4_gate/elf_diff/a64_iface/win 族） | **未动**（heavy/win，保留旧采集 `3cf7658`/`121f404`） |

## 7. 未覆盖边界与建议

1. **heavy 档未重跑**：`qlmc_test`、`bootstrap_test`、`qlmc_coverage`、`parallel_j4_gate`、`elf_diff`、
   `irdiff`、`a64_iface`、win 族仍是旧采集。合入态最终门禁由在跑的门禁任务/Lead 统一补
   `--tier all`（数十分钟）后再次 `gen_status_doc.py --check --run --tier all`。
2. **生成器对工作树有隐含前置**：`selfhost_status.fixpoint_ok()` 需要 `build/qlmc.exe`，否则端到端
   自举渲染成「未测」，并在 `--check --run` 下表现为额外 1 处漂移。建议：
   - 在 `docs/06-status.md` 生成区块的说明或 `gen_status_doc.py` docstring 里写明「生成 06-status
     需要合入态 `build/qlmc.exe`」；
   - 或把 `fixpoint_ok()` 的返回值从二元扩成三元（`True/False/None`），让 `--check` 在 `None` 时
     **WARN 而非漂移**（本条任务不改生成器判据，留给 Lead 决策）。
3. **并发重建陷阱**：主树 `build/qlmc.exe` 在 merge 后被重建时，构建窗口内的半截文件会被任何
   读它的门禁当成坏二进制（本任务读到过 `55fac958` 半截态）。建议构建脚本先写临时文件再
   `mv`（原子替换）；本条只报告，不越界改构建流程。

## 8. 提交

- 分支 `statusfix`，单 commit（`docs/06-status.md` + `docs/status-results.json` + 本报告）。
- 采集日志：`/tmp/status108/{before-check.log,collect.log,after-check.log,check-runfast.log}`；
  修前副本 `/tmp/status108/06-status.before.md`、`/tmp/status108/status-results.before.json`；
  aux 门禁日志 `/tmp/status108/gateaux/logs/`。
- 不假绿：8 处漂移逐条修前/修后对照见 §1/§4；heavy 未重跑如实列在 §7。
