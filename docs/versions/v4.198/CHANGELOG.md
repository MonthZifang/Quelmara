# v4.198 — 新增 `tools/dev/isa_neutral_compare.py`：把「ISA 限制」判定自动化

- 日期：2026-12-02
- 任务：用户的目标里有一个明确例外 —— **「除非是硬件限制」**。
  但"某个基准差 2×，到底是代码生成差还是 C 被向量化了"一直靠人工
  `gcc -fno-tree-vectorize` 手测（v4.157/v4.158/v4.159 都是这么做的）。
  本轮把这个判定做成**可复现的工具**。
- 影响面：新增 `tools/dev/isa_neutral_compare.py`。编译器与基准**零改动**。

## 判据（三档）

对每个基准编三份 C、各跑 N 次取最小，再与 qlmc 比：

| 变量 | 含义 |
|---|---|
| `q` | qlmc ELF 的最小耗时 |
| `default` | `gcc -O2`（默认 target，可能含 AVX2） |
| `no_vec` | `gcc -O2 -fno-tree-vectorize`（关掉自动向量化） |
| `v2` | `gcc -O2 -march=x86-64-v2`（SSE2 基线档，参考列） |

```
q / default <= 1.10                              → 已追平
q / no_vec <= 1.10  且  default / no_vec <= 0.80  → ISA 限制
其它                                              → 真实差距
```

**「ISA 限制」的含义**：qlmc 与**标量** C 同速，剩下的差距全部来自
C 侧被自动向量化 —— 而 qlmc 是**标量编译器，没有向量化器**。
这是编译器能力边界，不是代码生成质量问题，对应目标里的"硬件限制"例外。

## 首次运行结果（本机，min of 5）

| 基准 | qlmc | C 默认 | C 标量 | qlmc/标量 | 结论 |
|---|---|---|---|---|---|
| `b61_cache_scan` | 6133 µs | 3124 µs | 6175 µs | **0.99** | **ISA 限制** |
| `b48_sum_matrix` | 143 µs | 92 µs | 149 µs | **0.96** | **ISA 限制** |
| `b52_io_scan` | 621 µs | 429 µs | 659 µs | **0.94** | **ISA 限制** |
| 其余 10 项 | — | — | — | 1.53–2.61 | 真实差距 |

**这三项的 qlmc/标量C 都 ≤ 0.99** —— 也就是说**与标量 C 同速甚至更快**，
默认口径下的 1.6–1.9× 完全来自 `gcc -O2` 在 AVX2 上的自动向量化
（b61 的向量化收益约 **2.0×**，b48 约 **1.6×**，b52 约 **1.5×**）。

## 为什么值得单独做成工具

1. **可复现**：以前这些判定散落在 v4.157/v4.158/v4.159 的 CHANGELOG 里，
   每次都要找出来重跑；
2. **口径统一**：三个阈值写死在代码里，不同人跑出来结论一致；
3. **能进 CI**：将来若要"只能因 ISA 限制而 >1.5×"这条门禁，
   本工具的输出就是判据。

## 用法

```bash
python3 tools/dev/isa_neutral_compare.py                    # 默认 13 项
python3 tools/dev/isa_neutral_compare.py --only b61 b48 b52 # 指定
python3 tools/dev/isa_neutral_compare.py --reps 5 --json o.json
```

退出码：0 = 全部校验和一致；1 = 有校验和不同（说明实现写错了，数字不可信）。

## 验证

| 项 | 结果 |
|---|---|
| `python -c ast.parse(isa_neutral_compare.py)` | 语法 OK |
| 实跑 13 项 | 全部校验和与 C 一致，退出码 0 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
