# v5.58 交付总览 —— 性能线第一版：自动向量化 / 展开 / cmov / 历史坑

> 日期：2026-12-15　基线：v5.57.0 → 本版 `VERSION` = **5.58.0**
>
> 本文是集成总览；逐项实测数字在 `docs/06-status.md` 的「v5.58 性能线状态更新」
> 与 `docs/versions/v5.58/CHANGELOG.md`。只写实测；没做的在「诚实边界」里列出。

## 一、这一版做了什么

| 轨道 | 结论 | 证据入口 |
|---|---|---|
| **性能基线（vs C）** | ✅ 可复跑：76 项 × 两趟 min-of-5、校验和全一致；**夹具归一化后中位 1.25× / 几何 1.22×** | `PERF-BASELINE.md`、`tools/dev/perf_vs_c.py` |
| **自动向量化 v1（SSE2）** | ✅ 首版：8 元素/轮（4×movdqu + 4×paddq）+ 标量尾；向量段 **2.93–3.09×** 于标量；只认整数归约/乘加形状（`acc += a[i]`、`acc += a[i]*k`、`k*a[i]` 三种写法） | `AUTOVEC-REPORT.md` |
| **M19 计数循环展开器** | ✅ 4× 展开 + 标量尾；unroll-only 编译器上 `b35_branch` 21.1→**10.5 ms（2.01×）**、**0.99× C**；final 上的 ifconv 回归已由 task-44 修复，**最终 HEAD 实测 10.564 ms vs C 10.707 ms（0.99×）** | `UNROLL-REPORT.md`、`PERF-REF-V559.md` §10.2 |
| **M21 LICM 插入机制** | ✅ 机制重写（冻结区间 + 全部区间重算）；**零候选、零回归**（基础设施） | `LICM-REPORT.md` |
| **if-conversion v1（cmov）** | ✅ 窄形状 `if c { x = a } else { x = b }` → `cmp+cmovcc`；`b65_random_walk` 时间 **−12.8%（快 14.6%；IFCONV 原测 −14.3%/快 16.7%）**。**b35 的 `CMOVC` 副作用已由 task-44 收窄形状修掉：主循环 4×`JCMPI` / 0×`CMOVC`，b65 的 4×`CMOVC` 保留** | `IFCONV-REPORT.md`、`IFCONV-FIX-REPORT.md`、`PERF-REF-V559.md` |
| **历史坑批次** | ✅ XMM6-15 保存槽（46→43）、M29 噪声归一化（qlmc_test 678/0，M29 时点）、M31 复核、U01/U02 探针 | `PITFIX-REPORT.md` |
| **基准夹具归一化** | ✅ 24 文件：去掉手写展开/减工、printf 移出计时区；76/76 校验和全等 | `BENCH-NORMALIZE-REPORT.md` |
| **M44 vec 内联** | ❌ 无安全收益（bounds-off 下与 gcc 同形、计时区无 vec 操作）；不改编译器 | `VEC-INLINE-REPORT.md` |

## 二、与 C 的真实距离（本机 ELF，归一化后）

- 中位 **1.25×**、几何均值 **1.22×**；≤1.10× **29 项**、≤1.50× **57 项**。
- **已经打平/接近**（归一化后比值）：`b2_float` 0.99×、`b6_hash` 0.99×、`b71_sum_squares` 1.00×、`b7_sort` 1.04×；另有 `b36_call` 0.67×、`b39_hash_open` 0.82×、`b50_permute` 0.93× 等 qlmc 快于 C 的项。`b35` 在最终 HEAD 上 **10.564 ms vs C 10.707 ms（0.99×）**；ifconv 的 b35 回归已修，详见「诚实边界」第 8 条与 `PERF-REF-V559.md` §10.2。
- **结构性差距**：b3/b77 朴素递归 3.6×（每节点 3 次调用，报告归因是**调用约定/栈帧开销**）、
  b61/b48/b52 向量化缺口约 **1.6–2.1×**（本机两趟：b61 2.01/2.09、b48 1.82/1.86、
  b52 1.65/1.87；自动向量化 v1 只覆盖数组下标归约的三种写法，这三项走 `vec.get`
  路径、未命中形状）、字符串运行时（b5/b46）、
  常量除数守卫与归纳变量强度削减（b62）。
- **重要口径**：v5.57 的「几何 1.08×」是夹具调优造成的虚低（b3/b77 手工展开 257×/95×、
  5 项减工、15 项 printf 位置不同）；归一化后才是可比的 1.22×。
- **最终 HEAD 独立复跑（task-52）**：冻结编译器 `8b5bf64e…` 上 76/76 项有效、四路校验和全等，
  中位 **1.28×** / 几何 **1.21×**；与上一段的 1.25×/1.22× 用**不同编译器、不同批次**
  （预处理快照 `565dda54…`），只能读同次运行内的横向比值，**不可横比**（`PERF-REF-V559.md` §10.3）。

## 三、最终门禁（HEAD `f00a341`，编译器 md5 `8b5bf64e…`）

| 门禁 | 结果 |
|---|---|
| `gate_all` 8 项 | **8 PASS / 0 FAIL / 0 SKIP** |
| `check_docs` / `check_static_words` / `check_bad` | PASS（740 个 Markdown；std 66 + qlmc 19 槽；107 条负向用例、41 条两侧同文） |
| `check_cases --strict --max-gap 108` | PASS（108 ≤ 108，CASES 283 条） |
| 自举不动点 | PASS（q1 == q2 == `8b5bf64e…`） |
| `elf_diff` | **279 通过 / 4 跳过 / 0 失败**（283 例，KNOWN-RED 0） |
| `qlmc_test` | **712 通过 / 0 失败 / 0 跳过**（10m05s） |
| `tests/gfx_test.py` | **25 通过 / 0 失败 / 1 跳过**（arm64 已恢复，30.73s） |
| 性能全量（同机两趟 min-of-5） | 76/76 校验和一致；中位 1.28× / 几何 1.21×；b35 10.564 vs C 10.707（0.99×）；b65 6.785 |
| autovec 两套 | `auto_vec_test` 55 通过 / 0 失败；`auto_vec_dot_test` 19 通过 / 0 失败 |

## 四、复跑

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe
python3 tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
QLMC=$PWD/build/qlmc.exe WINE=$(command -v wine) python3 bench/speed/run.py --langs quelmara c --only b35_branch b65_random_walk --reps 5
python3 tools/dev/perf_vs_c.py --reuse        # 只重出报告
python3 tools/dev/run_a64_gates.sh            # A64 8 级回归（A64 字节不变）
```

## 五、诚实边界（没做到）

1. **整体仍未与 C 持平**（最终 HEAD 中位 1.28×/几何 1.21×）；自动向量化覆盖
   整数归约/乘加与整数点积（v2）两类形状，**vec[int] 运行期上界、f64、
   A64 NEON 仍未做**。
2. 展开器只认字面量界循环（b53 的形参界未覆盖）；无 `--no-unroll` 开关。
3. LICM 窄口径无候选（基准可提项已在源码层外提）；LOAD 外提仍等别名分析。
4. cmov 只认「int 比较字面量 / bool 变量」条件；`&&`/`||`、变量间比较、调用条件不转换；
   A64 未做。
5. 归纳变量强度削减、常量除数零守卫消除未做（b62 剩余两处落点）。
6. 字符串运行时（b5/b46）、内联/常量传播（b57）未做。
7. 递归差距（b3/b77 3.6×）报告归因于调用约定/栈帧开销；内联是下一步，
   尾调用是候选（未验证），预留下一版。
8. ~~**if-conversion 对 b35 的回归**~~ —— **已修（task-44）**：v5.58 发布 PE 上
   实测 2.01×/2.00×（21.2 ms vs C 10.6 ms），根因是 ifconv 把 b35 的循环携带
   `acc` 转成 `CMOVC`（依赖链 1→2 拍）。收窄"两臂读目标不转换"后，最终 HEAD
   实测 **10.564 ms vs C 10.707 ms（0.99×）**；IR 主循环 4×`JCMPI`、0×`CMOVC`，
   b65 的 4×`CMOVC` 原样保留（`PERF-REF-V559.md` §10.2）。
