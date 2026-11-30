# v4.158 — 基准的 C/C++ 侧 ISA 档位改为可配置（`[build] c_march`）

- 日期：2026-11-30
- 任务：用户要求"遇到限制性问题时把它改为可以在配套文件中自定义"。
  本版把基准里**两侧 ISA 档位不对等**这个长期污染项变成配置开关。
- 影响面：基准驱动（`bench/speed/run.py`）、配置（`Quelmara.toml`）、
  文档（`05-toolchain.md`）。**编译器零改动。**

## 问题：基准一直在拿"标量 qlmc"比"向量化的 C"

v4.157 的小节已经把 `b70_lin_search` 的 11× 定性了：不是 qlmc 代码生成有问题，
是 **C 侧被自动向量化**。同一份 `bench/speed/c/b70_lin_search.c` 本机四测：

| 编译方式 | 耗时 | 说明 |
|---|---|---|
| `gcc -O2` | 811 ms | 本机默认 target，标量 |
| `gcc -O2 -march=x86-64-v2` | 805 ms | SSE2 基线，仍是标量 |
| `gcc -O2 -march=x86-64-v3` | **127 ms** | AVX2，`vpcmpeqq` 一次比 4 个元素（**6.3×**） |
| `gcc -O2 -fno-tree-vectorize` | 828 ms | 与 `-O2` 相同 → 差的就是向量化 |

CI 的 ubuntu runner 上 `cc` 默认 target 已含 AVX2，于是 C 侧白拿 6.3×；
qlmc 是**标量编译器**，补不上。`b34_bitops`（4.87×）、`b28_matrix`（4.10×）、
`b47_bitcount`（2.09×）同因。

这不是"再优化一个 pass"能解决的，但它**是**一个"限制条件不透明"的问题：
看上去像代码生成差距，实际是 ISA 档位不同。按用户要求，把它做成可配置。

## 改动

| 位置 | 改动 |
|---|---|
| `bench/speed/run.py` | 新增全局 `C_MARCH`；`cc_command()` 在有值时追加 `-march=<值>`（`CC` 环境变量显式给出时**不追加**，尊重用户自己的档位） |
| 同上 | `EXTRA_LANGS["cpp"]` 的构建命令同样遵守 `C_MARCH` —— 否则 C 与 C++ 会站在不同 ISA 表上 |
| 同上 | 新增 `c_march_from_toml()`（配 `_toml_str()` 读字符串字段，与 v4.155 的 `_toml_int` 同一扫描逻辑）；新增 `--c-march ARCH` |
| `Quelmara.toml` | `[build]` 新增 `c_march = ""` 并注释用途 |
| `docs/05-toolchain.md` | §2.1 的限制表加一行；新增 **§2.2「为什么需要 c_march」**，含上面的四测表 |

**默认 `c_march = ""`（不加 `-march`）**，即维持历史上"各家用自己默认档"的口径，
**不悄悄改动既有基准数字**。想得到"同 ISA 表"的纯代码生成比值，显式设成
`x86-64-v2` 即可。实现上还支持 `--c-march` 命令行覆盖（优先级最高）。

## 验证

| 项 | 结果 |
|---|---|
| `python -c ast.parse(run.py)` | 语法 OK |
| `python -m unittest tests/test_speed_run.py` | **Ran 25 tests … OK** |
| `cc_command()` 默认 | `('gcc', ['/usr/bin/gcc', '-O2'])` —— 不加 `-march`（零行为变化） |
| `cc_command()` 设 `C_MARCH="x86-64-v2"` | `('gcc', ['/usr/bin/gcc', '-O2', '-march=x86-64-v2'])` |
| 实跑 `--c-march x86-64-v2` | 打印 `[march] C 侧 -march=x86-64-v2（命令行 --c-march）`，b70 C 侧 809 ms（标量，符合预期） |
| `_toml_str` 读既有键 | `[build] opt` → `'speed'`（解析器行为正确） |
| 三套文档/命名/原创性门禁 | 全 PASS |

## 已知边界

- 这是**测量口径**开关，不改任何编译器产物，也不改默认基准数字。
- `-march` 只对 C/C++ 生效。Go/Rust/Zig 等有自己的目标档机制，本版不动
  （它们在本仓库的比值本来就不是问题项）。
- 真正追平向量化的 C 仍需给 qlmc 写自动向量化器（数周级），
  见 `docs/07-gaps.md` 与 `docs/handoff/PERF-ROADMAP.md`。

---

## 附：CI 权威结果 + 同 ISA 对照

`ci` 15m5s success、`bench` 24m38s success（三平台全绿）。

默认路径（`c_march=""`）下 CI 几何平均 **1.4979**，与 v4.157 的 1.5042
在噪声内一致（同 run 内 C 的 b1_int 可在 13.0–13.2 ms 跳），**无回退**。

同 ISA 表对照（本机，C 侧钉 `-march=x86-64-v2`）：几何平均 **1.351**，
**b70_lin_search 11× → 1.08×**（873.9 vs 808.8 ms）。这条对照证明
b70 的 11× 完全来自 C 侧 AVX2 向量化，与 qlmc 代码生成无关。
详见 `../06-status.md` 的 v4.158 小节。
