# v4.144 — 寄存器代价模型补上读—改—写（热循环累加器不再落栈槽）

- 日期：2026-11-28
- 任务：基准里最差项 `b52_io_scan` 达 **6.50×** C，远超其余。逐项剖析发现根因
  不在发射器，而在**寄存器分配器的代价模型少算一半**。
- 影响面：编译器（stage-1 `qlmc` 的 `_alloc_vars`，只改"谁进寄存器"的排序）

## 缺陷

`_alloc_vars` 的加权使用计数（`ucnt`）只统计 `a` / `b` 两个读槽：

```
if ins.a > 0: ucnt[a] += w
if ins.b > 0 and op not in {BINI,CMPI,DIVC,JCMPI}: ucnt[b] += w
```

但 `acc = acc + x`（IR：`ADD dst=acc a=acc b=x`）与 `i = i + 1`
（`BINI dst=i a=i`）是**读—改—写**：`dst` 同时是被读的。于是这类变量每轮
"读一次 + 写一次"只被算成**一次**访问 —— 代价少算一半，排序时输给
"循环外只用一次"的变量，被赶到帧槽。

落在槽里的累加器每轮多 `load` + `store` 两次内存往返（C 的同形状是 0 次）。
每个基准的每个热循环都有一条这样的累加器/归纳变量，所以这是全局性的单点。

## 修复

`dst` 与 `a` 或 `b` **是同一个 vreg** 时，再计一次读。判据极窄，是
"指令既读又写同一处"的定义，不依赖任何别名/类型推断。

**必须排除 dst 槽不是 vreg 的操作码**（否则偶发命中会白抬变量）：

| 操作码 | dst 槽实际含义 |
|---|---|
| `OP_JCMP` / `OP_JCMPI` / `OP_JCMPVLEN` / `OP_JCMPSTR` | jcc 机器码（0x80..0x8F） |
| `OP_XMMLD` / `OP_XMMST` / `OP_XMMRR` / `OP_XMMRI` / `OP_XMMSH` | XMM 物理槽号 |

## 收益（同机交错 A/B，各 5 轮，两档不重叠才算真收益）

单次全表跑分会被 ±20% 的布局噪声淹没 —— 我第一版就据此写错了三条结论，
后来用**同一台机器上两个二进制交替、各 5 轮**复测，只有下面三项是真实的：

| 基准 | v4.141 | v4.144 | 变化 | 判据 |
|---|---|---|---|---|
| **b52_io_scan** | 2.5–2.6 ms | **0.6–0.7 ms** | **−74%** | 两档完全不重叠 |
| **b59_mat_vec** | 0.6 ms | **0.4 ms** | **−33%** | 两档完全不重叠 |
| **b4_array** | 20.1–20.8 ms | **16.2–17.6 ms** | **−18%** | 两档完全不重叠 |

**被噪声误导、已撤回的三条**：b22_knapsack / b28_matrix / b79_binary_tree /
b84_pair_swap 在单次全表里看着有改善，交错 A/B 显示两档**区间重叠**
（b28 53.2–53.5 vs 53.2–53.7、b79 1152.8–1162.8 vs 1155.9–1165.4），
判为噪声，**不声称收益**。

几何平均 qlm/C 从 **1.519 → 1.483**（69 项可比，单次全表口径）。
**注意这个几何平均本身也不稳**：同一个二进制（`qlmc.exe` 与 `qlmc_t144.exe`
sha256 完全相同）连跑两次全表，得 1.4632 与 1.4831 —— 差 1.4%。
所以只有上面那三项**交错 A/B 不重叠**的才是可信收益。

## 验证

| 项 | 结果 |
|---|---|
| 全量 76 基准 × 3 轮，跨语言校验和 | **76/76 与 C 逐字节一致**（零 mismatch） |
| `python3 tests/qlmc_test.py --qlmc build/qlmc_t144.exe` | **PASS=136 FAIL=0**（含 selfhost 42、-j1==-j4 并行确定性） |
| `python3 tests/bootstrap_test.py --strict` | **PASS**：stage-2 == stage-1 逐字节（42/42 组）、stage-2 == stage-3 不动点、错误路径干净退 2 |
| 引用语义夹具 `tests/s_ref.qma` | 输出与 v4.141 完全一致（`6 7 22 101 22 10 8 3 10 0 38 20`） |
| `tests/run_native_tests.sh` | PASS=128 FAIL=0 |

## 已知边界 / 遗留

- **b72_sort_insert 回退 1.91× → 2.18×（+14%）**：不是本改动的语义问题，而是
  寄存器分配翻转（`x` / `key` 的 r6↔r14 互换）改变了热循环布局。IR 结构、
  指令条数完全相同，diff 只有寄存器编号。属布局噪声，但仍是净回退，记为待查。
  同类小幅回退：b32/b35/b42/b70（均 <10%）。
- 只改代价模型，不动分配算法本身（线性扫描 + 8 轮贪心交换保持不变）。
- 下一步仍是文档记载的三大结构工程：vec 双重访存（需 `&T` 内联布局）、
  寄存器饥饿（需图着色）、调用 ABI。

## 同批文档修正（同一次提交）

| 文件 | 改了什么 |
|---|---|
| `docs/08-handoff.md` | §3 原写"qlmc 完全没有泛型、只剩这一个缺口" —— **与事实相反**。v3.73 起 qlmc 原生支持泛型单态化（`fn mx[T](a:T,b:T)` 实测输出 `7 / 2.5`）。改为"`std/` 覆盖率已全绿"，并附可跑的复核命令 |
| `OPTIMIZATION_SPRINT.md` → `docs/handoff/PERF-SPRINT-NOTES.md` | 原文件在仓库根（违反 `00-convention.md` §1），内容停在 v4.85.0。迁移并加勘误表：其"Auto-Vectorizer v1 已完成、已推送、已接入流水线"**不成立** —— `opt_vectorize`/`run_vectorization_pass` 从未被 `run_pipeline`/`opt_all` 调用，函数体全是 `pass`，是死代码 |
| `docs/02-language.md` | §3 类型表补 `&T` 引用一行（v4.120 已落地的语言特性，此前只在 `handoff/` 与 `06-status.md` 提到） |
| `docs/06-status.md` | 修掉第 16 行残留的 `\t` 字面量（`t174_peer_ip` / `test_reactor_dualstack` 被转义事故写坏） |
| `docs/handoff/PERF-ROADMAP.md` | 末尾 6 次"环境阻塞、本机无法自举"的结论**已过时**。补"已解除"小节：同机同源树 238s 构建成功 + 自举全绿；给出对比表与三条可复用判据（先跑基线对照 / 看 CPU 利用率 / 看磁盘空闲） |
| `docs/README.md` | 索引补新文件 |

## 复核

```bash
python tools/dev/check_docs.py      # PASS
python tools/dev/check_names.py     # PASS
python tools/dev/check_origin.py    # PASS
python tools/dev/gen_stdlib_doc.py --check --require-doc   # PASS（71 模块 / 657 公开函数）
```
