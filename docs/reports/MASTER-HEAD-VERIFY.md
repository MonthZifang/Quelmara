# MASTER-HEAD-VERIFY —— 当前 master HEAD 独立复核（门禁 + 自举不动点 + recfix P0）

- 任务：task-81（helper-goal-418dd742-29）；目标锚 goal-418dd742「所有改动合入 master 并通过自举不动点与性能回归门禁」。
- 复核对象：`master` 代码承载提交 **`d655f0fa687c2438d0eb97275ae942d90a931eea`**（v5.60.0 前的最后代码提交）。复核期间 master 前进两次：`6af19fd`（v5.60.0 发布，docs / VERSION / stage0 版本常量）与 `54ef700`（`MEMORY-BACKLOG.md` 追加 12 行）；`git diff --name-only d655f0f..54ef700 -- bootstrap/ std/ tests/ bench/ tools/` 为空，**零代码变化**，故 §1–§6 的编译器指纹与门禁对当前 HEAD `54ef700` 同样成立。
- 性质：**只读复核**。本报告是唯一交付物；未改编译器 / std / tests / bench / 门禁脚本 / VERSION，未碰任何在跑任务的写域或工作树。
- 复核工作树：`/root/Quelmara/wt-mhverify`（分支 `mhverify`，基于 `d655f0f`）；复核命令在主树 `/root/Quelmara/Quelmara` 执行，编译器冻结在 `/tmp/mhv2/frozen/qlmc.exe`。

## 0. 结论表

| # | 复核项 | 结果 | 关键证据 |
|---|---|---|---|
| 1 | 自举不动点（当前 HEAD 源码冷编） | **PASS** | s1→s2→s3 中 **s2 == s3**，md5 `3d4f1fbacf745ba3d775f6f5e5e741c8`，1,777,664 B |
| 2 | 仓库现成 `build/qlmc.exe` 与不动点一致 | **PASS** | 复核时 `build/qlmc.exe` 同 md5 `3d4f1fb…` |
| 3 | recfix：`s_tail_ret0` 隐式零返回 | **PASS** | 编译 rc=0、运行 `tail-ret0-ok`；默认 == `--no-rec-inline` 产物 `caa0c0c8…` |
| 4 | recfix：百万深尾递归（deep 1e6） | **PASS** | 编译 rc=0、运行 `tail-deep-ok`；默认 == `--no-rec-inline` 产物 `aabffc57…` |
| 5 | recfix：b3/b77 内联收益保留 | **PASS** | b3/b77 产物与修复前编译器逐字节相同；默认 != `--no-rec-inline`（仍在内联） |
| 6 | `tests/test_qlmc_tail.py` 全量 | **PASS** | 含 million-deep、b58 `rec_sum` IR 无自 CALL（backedge `(16,2)`），退出码 0 |
| 7 | `tests/qlmc_test.py`（全量 CASES） | **PASS** | 754 通过 / 0 失败，rc=0 |
| 8 | `check_bad.py` | **PASS** | 107 个负向用例全部按预期编不过（其中 41 个两侧正文逐字相同，0 个已知单侧分叉） |
| 9 | `check_cases.py --strict --max-gap 108` | **PASS** | RATCHET PASS：104 个已知缺口 ≤ 基线 108，无新增 |
| 10 | `check_docs.py` | **PASS** | 766 个 Markdown 文件（`6af19fd`；`d655f0f` 为 763）：无过期断言、索引完整、数字单一来源、版本号同源 |
| 11 | `check_frame_slots.py`（416 槽预算） | **PASS** | 1,207 个函数；`_lower_builtin` 69 / `_emit_ir` 271 / `lex` 74 / `parse` 346 槽 |
| 12 | `gate_all.py --only aux`（辅助门禁层） | **PASS** | 10 项通过 / 0 失败 / 0 跳过（45.95 s） |
| 13 | A64 红线：当前编译器 vs v5.59 基线 | **PASS** | 两端都可编的 23 个夹具逐字节比较，**changed = 0** |
| 14 | 性能抽查：b58 回归恢复、b3/b77 收益保留 | **PASS** | b58 857.2 µs vs 基线 852.5 µs（≈1.006×）；b3 −18.7% / b77 −19.4%（对基线） |
| 15 | 发布/收口提交（`6af19fd` / `54ef700`）复核 | **PASS** | 均只改文档（+ VERSION / stage0 版本常量）；`check_docs`（766 个 Markdown）与 `check_cases --strict --max-gap 108` 均 PASS |

**总结论：当前 HEAD `54ef700`（代码承载 `d655f0f`）于本机复核为「自举不动点成立 + 核心门禁全绿 + A64 零字节变化 + recfix 两条 P0 已修复且内联收益保留」。** 全量 76 项性能门禁由 task-75 负责，合并态产物 A/B 由 task-76 负责；本条不重复它们。

## 1. 环境与冻结编译器

- 机器：共享开发机；复核时 `load average` ≈ 3.6–5.4（其它队友任务并行，性能抽查按 min-of-5 抗噪）。
- 工具链：`wine`（PE 运行）、`python3 3.14.4`。
- `XDG_RUNTIME_DIR=/tmp/mhv/xdg`、`WINEDEBUG=-all`（仅用于消除 wine 的 XDG 噪声；不影响产物字节）。
- 冻结编译器（= 当前 HEAD 源码的不动点产物）：
  - 路径：`/tmp/mhv2/frozen/qlmc.exe`（复制自 s2）
  - md5：`3d4f1fbacf745ba3d775f6f5e5e741c8`
  - sha256：`0414e00e636503508253e2137210d979eb7fa89128aabfd8924bc1c871f543f7`
  - 大小：1,777,664 B

### 1.1 自举链（官方 cold-build 口径）

`tools/dev/build_all.py` 的判据是 **stage-2 == stage-3**（stage-1 是 stage-0 这个**不同编译器**的产物，不能拿 stage-1 与 stage-2 比）。本次严格按此链：

| 阶段 | 由谁编 | 产物 | 大小 | md5 | 耗时 |
|---|---|---|---:|---|---:|
| s1 | stage-0（Python `qlm_cli.py`） | `/tmp/mhv2/bootstrap/s1.exe` | 11,798,528 B | `cd277867f7b16360313621e2be4e58c2` | ≈618 s（进程内） |
| s2 | s1（wine） | `/tmp/mhv2/bootstrap/s2.exe` | 1,777,664 B | **`3d4f1fbacf745ba3d775f6f5e5e741c8`** | 6.21 s 墙钟（6.13 s 进程内） |
| s3 | s2（wine） | `/tmp/mhv2/bootstrap/s3.exe` | 1,777,664 B | **`3d4f1fbacf745ba3d775f6f5e5e741c8`** | 6.52 s 墙钟（5.29 s 进程内） |

判据：`cmp s2 s3` → 相同；`md5(s2) == md5(s3) == build/qlmc.exe`（复核时主树现成 PE 同 md5）。s1 明显更大且 md5 不同，原因是 **stage-0 的 x86-64 发射未做 stage-1 的优化**（同一份 `bootstrap/qlmc/qlmc.qma`，不同编译器），不是不动点失败。

复跑命令：

```bash
cd /root/Quelmara/Quelmara
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/mhv2/bootstrap/s1.exe
wine /tmp/mhv2/bootstrap/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/mhv2/bootstrap/s2.exe
wine /tmp/mhv2/bootstrap/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/mhv2/bootstrap/s3.exe
cmp /tmp/mhv2/bootstrap/s2.exe /tmp/mhv2/bootstrap/s3.exe && md5sum /tmp/mhv2/bootstrap/s2.exe /tmp/mhv2/bootstrap/s3.exe
```

## 2. HEAD 演进与「修复前」证据（b7b0a40 / `0b6faacb`）

复核开始时 master 为 `b7b0a40`（Lead 的 RET0 guard）。当时按同一冷编链冻结的编译器是 `0b6faacb809d9477d9fb0dc1086be56f`（1,776,640 B，s2==s3）。**该编译器上 deep 1e6 仍是坏的**：

| 检查 | `0b6faacb`（修复前） | 结果 |
|---|---|---|
| `tests/s_tail_ret0.qma` | 默认编译 rc=0，`tail-ret0-ok` | 已由 Lead 的 RET0 guard 修好 |
| deep 1e6 夹具（`test_qlmc_tail.py` 的 `DEEP_SOURCE`） | 默认编译 rc=0、**运行 rc=1，stdout/stderr 皆空**；`--no-rec-inline` 运行 rc=0 `tail-deep-ok` | **仍坏（尾部自递归循环改写被内联破坏）** |
| `irdump tail_deep.qma rec_sum` | `ir=32`，仍含 `CALL`（第 22 条） | 未改写成循环 |
| `b58_rec_sum` 产物 | 默认 `e60db6e0…` != `--no-rec-inline` `9f590280…` | 该形状仍在被内联 |
| `tests/qlmc_test.py` | 752 通过 / **2 失败**（恰为 recfix 新增的两条 deep 断言） | 回归用例正确抓到了该 P0 |

说明：task-80 记录修复前为 **SIGSEGV rc=139**（编译器 `6e67415d`）；本次在 `0b6faacb` 上复跑为 **rc=1（无输出）**，两者都是堆栈深递归导致的崩溃类失败，差异疑为 wine 版本 / 异常上报方式，不影响“修复前坏、修复后好”的判定。

随后 Lead 合入 `recfix`：`23109fc`（修复）→ `91561df` / `c95e2be`（合入）→ `d655f0f`（文档再生成），并另合入 `addrfold`（`4ff2549`）与 `storedirect`（`ff1b9ad`）。本报告以 **`d655f0f`** 为正式代码复核对象重新冷编并全量复跑；随后 `6af19fd` / `54ef700` 只改文档与版本常量，已单列核对（§0 第 15 项）。

## 3. recfix 修复验证（当前 HEAD `d655f0f` / `3d4f1fb`）

### 3.1 两条 P0 行为

| 用例 | 默认（自递归内联开） | `--no-rec-inline` | 默认 == noinline？ |
|---|---|---|---|
| `tests/s_tail_ret0.qma` | rc=0，`tail-ret0-ok` | rc=0，`tail-ret0-ok` | 是（均 `caa0c0c8…`，6,656 B） |
| deep 1e6（`rec_sum` + `tail_direct`） | rc=0，`tail-deep-ok` | rc=0，`tail-deep-ok` | 是（均 `aabffc57…`，6,656 B） |

### 3.2 `tests/test_qlmc_tail.py` 全量（真实输出节选）

```text
PASS: candidate s_tail_self assertions/output
PASS: candidate s_tail_ret0 assertions/output
PASS: stage0 s_tail_self assertions/output
SKIP: stage0 RET0 (known incompatible bare-return semantics)
PASS: candidate million-deep assertions/output
PASS: b58 rec_sum IR: no self CALL; backedges [(16, 2)]
PASS: all tail regression checks (no performance requirement)
```

### 3.3 内联收益保留（产物级证据）

| 基准 | 修复前 `0b6faacb` | 当前 `3d4f1fb` | 结论 |
|---|---|---|---|
| `b3_recursion` | `bf05eb8d…` | `bf05eb8d…` | 逐字节相同；默认 != noinline → 内联仍在 |
| `b77_rec_fib` | `4eb3ed37…` | `4eb3ed37…` | 逐字节相同；默认 != noinline → 内联仍在 |
| `b58_rec_sum` | `e60db6e0…` | `9f590280…` | 修复后默认 == noinline（循环改写恢复） |

## 4. 核心门禁（当前 HEAD、冻结编译器）

| 门禁 | 命令 | 结果 |
|---|---|---|
| qlmc 差分全量 | `python3 tests/qlmc_test.py --qlmc /tmp/mhv2/frozen/qlmc.exe` | **754 通过 / 0 失败**，rc=0 |
| 负向用例 | `python3 tools/dev/check_bad.py` | **PASS**：107 个负向用例，41 个两侧正文逐字相同，0 个已知单侧分叉 |
| 夹具注册棘轮 | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**：104 个已知缺口 ≤ 108 |
| 文档一致性 | `python3 tools/dev/check_docs.py` | **PASS**：766 个 Markdown 文件（`6af19fd`） |
| 帧槽预算 | `python3 tools/dev/check_frame_slots.py --qlmc /tmp/mhv2/frozen/qlmc.exe` | **PASS**：1,207 个函数；`_lower_builtin` 69 / `_emit_ir` 271 / `lex` 74 / `parse` 346 |
| 辅助门禁层 | `python3 tools/dev/gate_all.py --only aux --compiler /tmp/mhv2/frozen/qlmc.exe --workdir /tmp/mhv2/gateaux` | **10 项通过 / 0 失败 / 0 跳过**（45.95 s） |

`gate_all --only aux` 逐项：names、origin、ledger、ledger_status、stdlib_doc、builtin_arity、op_names、status_doc、std_import、std_elf_lib 全部 PASS。

## 5. A64 红线（当前 `3d4f1fb` vs v5.59 基线 `94e85119`）

- 基线：`/root/Quelmara/wt-storesel/build/qlmc.exe`，md5 `94e85119fc166f2665741d65f3761897`。
- 方法：对每个夹具分别用两个编译器 `build <src> --target arm64 -o <exe>`，仅统计**两端都 rc=0**的；逐字节 `cmp`。
- 结果：**both-compiled = 23，changed = 0**；new-only = 0；base-only = 0；both-rejected = 19。

逐字节相同的 23 个夹具：

```text
a64_assert a64_atomic a64_eprint a64_f64 a64_memcmp a64_memmove a64_pbool
a64_str2int a64_strcat a64_strcmp a64_xchg a64_zero t1 t100_interp t105_strorder
t119_doc t128_mainret t129_ds store_direct addrfold s_tail_self s_tail_ret0 lea_peephole
```

两端都拒绝（不参与字节比较；基线即拒绝，非本轮回归）：`t10 t13 t101_bounds t102_generic_impl t103_generic_enum t104_generic_enum_impl t111_multipart t113_csv t114_path t115_derive t115_uuid t120_ffi t121_syncmpmc t124_macro t126_closure t127_kv t130_router_dispatch t131_log copy_coalesce`。

**结论：A64 产物 changed = 0**（addrfold / storedirect / recfix 均未改动 A64 产物）。

## 6. 性能抽查（min-of-5，同机交替）

三份编译器：BASE = v5.59 `94e85119`；OLD = 修复前 `0b6faacb`；NEW = 当前 `3d4f1fb`。单位 ns，取 5 次最小值（共享机、有其它队友负载，仅作**趋势**；全量门禁见 task-75）。

| 基准 | BASE | OLD（修复前） | NEW（当前） | NEW/BASE |
|---|---:|---:|---:|---:|
| `b58_rec_sum` | 852,500 | 5,470,300 | 857,200 | ≈1.006× |
| `b3_recursion` | 7,718,400 | 6,202,800 | 6,273,100 | ≈0.813×（−18.7%） |
| `b77_rec_fib` | 683,800 | 527,000 | 550,900 | ≈0.806×（−19.4%） |

- `b58_rec_sum`：修复前相对基线 **≈6.4×** 回归被复现；修复后回到基线水平（≈1.006×），与 RECFIX 报告结论一致。
- `b3_recursion` / `b77_rec_fib`：NEW 相对 OLD 的 +1.1% / +4.5% 在共享机噪声内；两者相对 BASE 仍保有约 19% 的内联收益，且产物逐字节等于修复前（§3.3），说明 recfix 没有回退 M20 收益。

## 7. 未覆盖边界（诚实说明）

1. **全量性能门禁**（覆盖 76 个基准、4 趟 A/B、阈值判定）不在本条：由 **task-75**（`PERF-V560-GATE`）负责；本条只做 3 项 spot check。
2. **合并态产物 A/B + 行为等价**（845100c 起的大表）由 **task-76**（`V560-MERGE-VERIFY`）负责；本条只做 HEAD 现状的门禁与不动点。
3. **recfix / addrfold / storedirect 的代码改动本身**由 task-78/79/80、task-71、task-74 负责；本条是独立复核，不重复其验收。
4. 本轮未重跑 `tests/elf_diff.py`（约 8 分钟）与 `tests/gfx_test.py`（需 Xvfb/qemu）；二者属 gate_all 重项，建议由 Lead 的最终门禁单独跑。
5. A64 覆盖为 23 个「两端都可编」夹具（另有 19 个两端都拒绝）；不是全量 A64 套件。
6. 性能抽查受共享机负载影响（load ≈ 3.6–5.4），只报趋势；判红阈值的噪声闸以 task-75 的全量表为准。
7. 修复前 deep 夹具在本机为 rc=1（无输出），task-80 记录为 rc=139（SIGSEGV）；崩溃形态的退出码可能随 wine 版本变化，已如实并列。

## 8. 一句话结论

**在 master HEAD `54ef700`（代码承载 `d655f0f`）上：自举不动点 s2==s3（`3d4f1fb…`）成立；qlmc 差分 754 通过 / 0 失败；check_bad / check_cases / check_docs / check_frame_slots / aux 全部 PASS；A64 23 个可比较夹具 changed = 0；recfix 的两条 P0（隐式零返回、百万深尾递归）均修复且默认 == `--no-rec-inline`，b3/b77 内联收益保留，b58 从 ≈6.4× 回归恢复到基线水平。**
