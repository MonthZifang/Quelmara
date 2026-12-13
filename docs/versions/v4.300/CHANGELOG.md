# v4.300 — 差分门禁补 stderr 诊断判据 + 修 `str.to_int()` 在 qlmc PE 侧静默

- 日期：2026-12-13
- 任务：**统一核心**（收诊断分叉 + 补差分门禁的结构性盲区）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`（`_gen_str_to_int` 的 PE fail 分支 +13 行）
  - `tests/qlmc_test.py`（差分比较加 stderr 判据 + `KNOWN_DIAG_DIFF` 棘轮，+61 行）
  - **新增** `tests/qlm_diag_norm.py`（诊断归一化，126 行，门禁与审计脚本共用）
- 前置：v4.299 独立审计（`docs/versions/v4.299/CHANGELOG.md`）发现的两个问题。
- **未改 VERSION/`qlm_cli.py`**：按 Lead 约定由合并方统一 bump。

## 〇、背景：v4.299 审计的两条发现

1. **真分叉**：`str.to_int()` 失败时，**qlmc 的 PE 侧 rc=1 但 stderr 完全静默**，
   而 stage-0 打印 `quelmara: str.to_int() invalid decimal input (fail-fast)`。
   4 条 CASES 实测：`str2int` / `to_int_empty` / `to_int_overflow` / `to_int_trailing`。
2. **门禁盲区**：`tests/qlmc_test.py` 的差分判据一直是 **stdout + 退出码**，
   **不比 stderr** —— 上面 4 条 + `s52_rtelf` 的越界消息分叉（`index out of bounds`
   vs `vec index out of bounds`）一直在门禁里，但门禁看不见。

本版把两件事同版收掉：**一个行为修复 + 一个门禁**。

---

## 一、A：`str.to_int()` 的 PE 失败诊断（行为修复）

### 根因

`bootstrap/qlmc/qlmc.qma` 的 `_gen_str_to_int()` 在 `lfail` 标签处按 target 分叉：

```
if ctx.target == 1 {          // ELF：RT_EPRINT + exit_group(1)
    ... _call_rt(ctx, RT_EPRINT) ... _syscall ...
    return
}
// PE：只有 ExitProcess(1)，没有 RT_EPRINT
```

v4.248 修 ELF 的 `I_EXIT` 崩溃时补了 ELF 分支的消息，**PE 分支从 to_int
实现之初就没有消息**——而 stage-0 在两侧都打印。症状因此是"行为对、诊断缺"，
stdout+rc 的旧判据完全看不见。

### 修法

PE 分支与 ELF 分支**逐句同构**，只把 `exit_group` 换成 IAT 的 `ExitProcess`：

```
let at2 = len(code) + 3
_lea_rip(code, RCX, 0)
_addfix(ctx.fixes, at2, SID_STR2INT_FAIL, FK_STR)
_call_rt(ctx, RT_EPRINT)          // PE 实现 = _gen_eprint_str（GetStdHandle(-12)+WriteFile）
_b(code, 0xB9) / _w32(code, 1)    // mov ecx, 1
call ExitProcess(1)
```

消息文本不带 `\n`：`RT_EPRINT` 自己补（与 stage-0 同一句、同一换行）。

### 验证（改前必红 → 改后全一致）

| 夹具 | 改前（旧编译器 + 新门禁） | 改后 |
|---|---|---|
| `s61_str2int` | FAIL（stderr 不同） | rc/stdout/stderr **全一致** |
| `s76_to_int_empty` | FAIL | 全一致 |
| `s77_to_int_overflow` | FAIL | 全一致 |
| `s78_to_int_trailing` | FAIL | 全一致 |

反向验证（证明新门禁真的能抓这个缺陷）：**旧编译器（`build/impl/qlmc.exe`，无本补丁）
跑新的 qlmc_test → `PASS=260 FAIL=4`**，4 条 FAIL 恰好是上表 4 条。

---

## 二、B：差分门禁补 stderr 判据（结构性缺口）

### 判据（`tests/qlmc_test.py` 每个 CASES 用例一次判定）

```
① stdout + rc 相同？          否 → FAIL（与旧判据一致）
② stderr 原始字节全等？       是 → PASS
③ stderr 归一化后全等？       是 → PASS（注明"stderr 归一化后一致"）
④ 仍不同 → 查 KNOWN_DIAG_DIFF：在清单 → PASS（注明"已知诊断分叉 + 原因"）
                                  不在   → **FAIL**（打印归一化后的两侧诊断）
```

**棘轮**：登记在 `KNOWN_DIAG_DIFF` 的条目一旦不再分叉 → 门禁直接 FAIL，
强制删除过期条目（否则清单腐烂、门禁永绿）。

### 归一化规则（集中一处：`tests/qlm_diag_norm.py`）

1. 解码 UTF-8 + 统一换行；
2. **丢弃 wine 自身的诊断行**：`wine:` / `wineserver:` / `err:module:` / `err:seh:` /
   **带线程号前缀的 `02dc:err:winediag:`** / 容器里的 `error: XDG_RUNTIME_DIR ...`；
3. Windows 绝对路径 → `<path>`；POSIX 绝对路径（≥2 级）→ `<path>`；
4. `0x...` → `<hex>`；十进制数 → `<errno>`（错误码/行号/计数与环境相关；
   原始全等已在第 ② 步通过，所以这一步只放过"仅数字不同"的差异）；
5. 行尾空白 / 多余空行归一。

另：比较用的子进程显式 `WINEDEBUG=-all`（与 `qlmc_coverage.py`/`elf_diff.py`
同口径）——wine 的调试行两侧线程号不同，不是被测程序输出。归一化是兜底，
两层一起用。`QLM_DIAG_STRICT=1` 可关掉归一化（只认原始全等）用于排查。

### 允许清单（当前只有 1 条，且是**真分叉**不是平台差异）

```python
KNOWN_DIAG_DIFF = {
    "rt_elf": "§7.52：qlmc args() 返回 vec[str] / stage-0 返回 []str → "
              "越界消息（vec index out of bounds vs index out of bounds）",
}
```

平台差异**不**进这个清单（平台差异不会被登记成"编译器的分叉"）。
修完 §7.52 后删除该条，棘轮会强制。

---

## 三、A 修完后："还有几条诊断分叉"的完整答案

v4.299 审计的基线（118 条 CASES 逐条比 stderr）：**113 SAME / 5 STDERR-DIFF / 0 BEHAVIOR-DIFF**。
本版 A 修完后重扫：**117 SAME / 1 STDERR-DIFF / 0 BEHAVIOR-DIFF**。

| # | 夹具 | 分叉内容 | 状态 |
|---|---|---|---|
| 1–4 | `str2int` / `to_int_empty` / `to_int_overflow` / `to_int_trailing` | qlmc PE 侧 stderr 静默 | ✅ **本版已修（A）** |
| 5 | `rt_elf`（`s52_rtelf`） | `index out of bounds` vs `vec index out of bounds` | ⏳ **真分叉，根因 = §7.52**：qlmc 的 `args()` 按 `vec[str]` 实现（`ARGS_PRELUDE` / `ARGS_PRELUDE_ELF` 都 `return out`），stage-0 返回 `[]str`；越界分别走 `__vec_fail` / `__bounds_fail`。**没有其它隐藏分叉**——118 条全扫过。修法见 v4.299 审计报告 §8.3（qlmc 三处改成 slice），做完删 `KNOWN_DIAG_DIFF["rt_elf"]`。 |

---

## 四、验证

| 项 | 结果 | 证据 |
|---|---|---|
| 冷编（`QLM_NO_CACHE=1`） | **RC=0 / 302.26 s / 535 MB / md5 `1ebfaf82b4dc03deff93de74dce97fef`** | `build/impl/v4300_build.{log,time}` |
| `qlmc_test --qlmc qlmc_v300.exe`（**含新 stderr 判据**） | **PASS=264 FAIL=0**（与基线数字相同；stderr 折进原来的每用例断言，不新增断言数） | `build/impl/v4300_qlmc_test2.{log,time}` |
| 反向验证：旧编译器跑新判据 | **PASS=260 FAIL=4**（4 条 = 待修行为） | `build/impl/v4300_qlmc_test_negative.log` |
| `qlmc_coverage.py` | **70 / 70 PASS** | `build/impl/v4300_coverage.{log,time}` |
| selfhost 全编（96 个夹具，`-lib` 处理依赖模块） | **95/96 编过**；唯一失败 `s50_syscall`（PE 上按设计拒绝） | 本轮扫描命令见下 |
| `bootstrap_test.py --strict` | **PASS**：[0] 309.5 s 冷编、[1] 7.2 s、**[2] 91/91 组逐字节一致**（1 组平台跳过）、[2.5] rc=2、**[3] 不动点 8.8 s PASS** | `build/impl/v4300_bootstrap.{log,time}` |
| `parallel_j4_gate.py --runs 60`（stage-2，-j4） | **PASS 60/60**（产物全部 == -j1 参考） | `build/impl/v4300_parallel_gate.{log,time}` |
| 快速文本门禁 | `check_cases --strict` 92/92、`check_names`、`check_origin`、`check_static_words`、`check_builtin_arity`、`check_op_names` 全 PASS | 见 §6 |

复现命令：

```bash
cd /root/Quelmara/wt-v4299
# 冷编（本版基线编译器）
QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \
    --target win -o build/impl/qlmc_v300.exe    # md5 1ebfaf82b4dc03deff93de74dce97fef

python3 tests/qlmc_test.py --qlmc build/impl/qlmc_v300.exe     # PASS=264 FAIL=0
python3 tools/dev/qlmc_coverage.py                              # 70/70
python3 tests/bootstrap_test.py --strict                        # 五级链 + 不动点
python3 tests/parallel_j4_gate.py --stage2 build/bootstrap/stage2.exe --runs 60

# 逐条核对诊断分叉（审计脚本，带新编译器）
QLMC=build/impl/qlmc_v300.exe python3 build/impl/diag/stderr_scan.py
# 期望：117 SAME / 1 STDERR-DIFF(rt_elf §7.52) / 0 BEHAVIOR-DIFF
```

---

## 五、改动文件

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | `_gen_str_to_int` PE fail 分支补 `RT_EPRINT`（13 行，含注释） |
| `tests/qlmc_test.py` | ① 差分比较加入 stderr 判据（三步 + 棘轮）；② `KNOWN_DIAG_DIFF` 清单；③ 比较用子进程 `WINEDEBUG=-all`；④ 文档更新 |
| `tests/qlm_diag_norm.py` | **新增**：归一化 + `compare_diag()`，规则集中一处，门禁与审计脚本共用 |

## 六、备注（交给合并方）

- **VERSION/`qlm_cli.py` 未 bump**：按 Lead 约定由合并方统一处理；注意
  `docs/versions/v4.299/` 与 `docs/versions/v4.300/` 两个审计/实现目录会让
  `check_docs` 的"版本号同源"红（这是**发布元数据**问题，不是本版行为问题）。
- **文档修正（v4.299 审计的 7 处）不在本版做** —— Lead 已安排 v4.302 给 harness。
- **§7.52（args() 改 slice）是本版之后剩下唯一一条已知诊断分叉**，建议
  与"删 `KNOWN_DIAG_DIFF["rt_elf"]`"同版完成（棘轮会提醒）。
