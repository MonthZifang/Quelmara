# v5.58 交付总览 —— 性能线第一版：自动向量化 / 展开 / cmov / 历史坑

> 日期：2026-12-15　基线：v5.57.0 → 本版 `VERSION` = **5.58.0**
>
> 本文是集成总览；逐项实测数字在 `docs/06-status.md` 的「v5.58 性能线状态更新」
> 与 `docs/versions/v5.58/CHANGELOG.md`。只写实测；没做的在「诚实边界」里列出。

## 一、这一版做了什么

| 轨道 | 结论 | 证据入口 |
|---|---|---|
| **性能基线（vs C）** | ✅ 可复跑：76 项 × 两趟 min-of-5、校验和全一致；**夹具归一化后中位 1.25× / 几何 1.22×** | `PERF-BASELINE.md`、`tools/dev/perf_vs_c.py` |
| **自动向量化 v1（SSE2）** | ✅ 首版：8 元素/轮（4×movdqu + 4×paddq）+ 标量尾；向量段 **2.93–3.09×** 于标量；只认一种整数归约形状 | `AUTOVEC-REPORT.md` |
| **M19 计数循环展开器** | ✅ 4× 展开 + 标量尾；`b35_branch` 21.1→**10.5 ms（2.01×）**，**0.99× C** | `UNROLL-REPORT.md` |
| **M21 LICM 插入机制** | ✅ 机制重写（冻结区间 + 全部区间重算）；**零候选、零回归**（基础设施） | `LICM-REPORT.md` |
| **if-conversion v1（cmov）** | ✅ 窄形状 `if c { x = a } else { x = b }` → `cmp+cmovcc`；`b65_random_walk` **−16.7%** | `IFCONV-REPORT.md` |
| **历史坑批次** | ✅ XMM6-15 保存槽（46→43）、M29 噪声归一化（qlmc_test 678/0）、M31 复核、U01/U02 探针 | `PITFIX-REPORT.md` |
| **基准夹具归一化** | ✅ 24 文件：去掉手写展开/减工、printf 移出计时区；76/76 校验和全等 | `BENCH-NORMALIZE-REPORT.md` |
| **M44 vec 内联** | ❌ 无安全收益（bounds-off 下与 gcc 同形、计时区无 vec 操作）；不改编译器 | `VEC-INLINE-REPORT.md` |

## 二、与 C 的真实距离（本机 ELF，归一化后）

- 中位 **1.25×**、几何均值 **1.22×**；≤1.10× 29 项、≤1.50× 约 60 项。
- **已经打平/接近**：b35 0.99×（展开器）、b2_float ~1.0×、b23/b59 ~1.0×（v4.177 源码外提）。
- **结构性差距**：b3/b77 朴素递归 3.6×（C 侧尾调用/内联）、b61/b48/b52 向量化缺口
  1.5–1.95×（自动向量化 v1 只覆盖一种形状，这三项用的是 vec/点积/字符串路径）、
  字符串运行时（b5/b46）、常量除数守卫与归纳变量强度削减（b62）。
- **重要口径**：v5.57 的「几何 1.08×」是夹具调优造成的虚低（b3/b77 手工展开 257×/95×、
  5 项减工、15 项 printf 位置不同）；归一化后才是可比的 1.22×。

## 三、门禁（合并后统一跑）

- `check_docs` / `check_static_words` / `check_bad`（107 用例）/ `check_cases`（棘轮 108）全 PASS
- 自举不动点：stage2 == stage3（md5 `0fe26360…`）
- `elf_diff` 268/268（264 通过 + 4 SKIP + 0 FAIL）
- `qlmc_test` 678/0（M29 归一化后）
- 回归红线：非匹配夹具产物逐字节不变（autovec 290/290、unroll 114/118 + 3 含匹配循环、cmov 114/118 + 4 命中形状、LICM 76/76 bench 字节不变）

## 四、复跑

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe
python3 tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
QLMC=$PWD/build/qlmc.exe WINE=$(command -v wine) python3 bench/speed/run.py --langs quelmara c --only b35_branch b65_random_walk --reps 5
python3 tools/dev/perf_vs_c.py --reuse        # 只重出报告
python3 tools/dev/run_a64_gates.sh            # A64 8 级回归（A64 字节不变）
```

## 五、诚实边界（没做到）

1. **整体仍未与 C 持平**（中位 1.25×/几何 1.22×）；自动向量化只覆盖
   `for i in LO..HI { acc += a[i] }` / `a[i]*k` 一种形状，**vec[int]、点积 `a[i]*b[i]`、
   f64、A64 NEON 全部未做**。
2. 展开器只认字面量界循环（b53 的形参界未覆盖）；无 `--no-unroll` 开关。
3. LICM 窄口径无候选（基准可提项已在源码层外提）；LOAD 外提仍等别名分析。
4. cmov 只认「int 比较字面量 / bool 变量」条件；`&&`/`||`、变量间比较、调用条件不转换；
   A64 未做。
5. 归纳变量强度削减、常量除数零守卫消除未做（b62 剩余两处落点）。
6. 字符串运行时（b5/b46）、内联/常量传播（b57）未做。
7. 递归差距（b3/b77 3.6×）需要尾调用/内联，预留下一版。
