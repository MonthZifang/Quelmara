# v5.59 交付总览 —— 性能第二版：自动向量化 v3 / 标量 codegen / 调用开销 / 内联 / 字符串运行时

> 日期：2026-12-15　基线：v5.58.0 → 本版 `VERSION` = **5.59.0**
>
> 本文是集成总览；逐项实测数字在 `docs/06-status.md` 的「v5.59 性能线状态更新」
> 与 `docs/versions/v5.59/CHANGELOG.md`。只写实测；没做的在「诚实边界」里列出。

## 一、与 C 的距离（同机 ELF，min-of-5，本版实测）

| 基准 | 改前 | 本版 | 对 C |
|---|---|---|---|
| b35_branch | 21.2 ms | **10.5** | 0.97× |
| b62_pred_branch | 16.8 | **8.7** | 0.95× |
| b5_string | 71 | **43.2** | 0.89×（快于 C） |
| b57_pow_mod | 167 | **118.6** | 1.03× |
| b61_cache_scan | 6.4 | **3.3** | 1.06× |
| b48_sum_matrix | ~2× C | **≈1.0×** | ≈1.0× |
| b52_io_scan | 1.57× | 0.9 vs 0.6 | 1.5×（µs 级，噪声大） |
| b46_strcat | 1.43× | 13.0 vs 10.6 | 1.23× |
| b3_recursion | 3.66× | 7.7 vs 2.4 | 3.2×（C 有尾递归消除） |
| b77_rec_fib | 3.62× | 0.7 vs 0.2 | ~3.5×（µs 级） |
| b65_random_walk | 1.5× | 7.0 vs 4.5 | 1.56× |
| b13_collatz | 1.62× | 122.4 vs 84.2 | 1.45× |
| b28_matrix | 1.42× | 35.5 vs 25.4 | 1.40× |

## 二、本版做了什么

| 轨道 | 结论 | 证据入口 |
|---|---|---|
| 自动向量化 v3（vec[int] 运行期上界归约） | ✅ 8 元素/轮 SSE2；b61 1.85×、b48 1.68×、b52 1.55×（对 C 已到 1.06/≈1.0/1.5×） | `AUTOVEC3-REPORT.md` |
| 标量 codegen（模归纳 + 常量除数零守卫） | ✅ b62 16.8→8.7ms（−49%），对 C 0.95×；顺带修负起点静默错值 | `SCALAR-OPT-REPORT.md` |
| 递归调用开销 | ✅ b3 −17%、b77 −18%；A64 产物保持逐字节不变 | `CALL-OVERHEAD-REPORT.md` |
| 内联 v1 + 非负归纳 | ✅ b57 167→118.6ms（对 C 1.03×）；`--no-inline` 320/322 产物同旧 | `INLINE-REPORT.md` |
| 字符串运行时快路径 | ✅ b5 −38~−41%（快于 C）、b46 −11~−21% | `STR-RUNTIME-REPORT.md` |
| 历史缺陷批次 2 | ✅ `float` 别名、`len([N]T)`、A64 死字节（5578→2581B）、台账棘轮 | `DEFECTS2-REPORT.md` |
| 参考基线（v5.58） | ✅ 独立复跑 8/0/0、76/76 性能全表 | `PERF-REF-V559.md` |

## 三、最终门禁

`gate_all` 8 项、`qlmc_test`/`elf_diff` 真实计数、逐项日志见 `FINAL-GATE.md`
的「附录 D：v5.59 最终 HEAD」与 `FINAL-RELEASE-REPORT.md`；`RELEASE` 不另造数字。

## 四、复跑

```bash
python3 tools/dev/gate_all.py --compiler build/qlmc.exe
python3 tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
QLMC=$PWD/build/qlmc.exe WINE=$(command -v wine) python3 bench/speed/run.py --langs quelmara c \
  --only b35_branch b62_pred_branch b5_string b57_pow_mod b61_cache_scan b3_recursion --reps 5
python3 tools/dev/perf_vs_c.py --reuse
```

## 五、诚实边界（没做到）

1. **总体仍未完全与 C 持平**：剩余大头是递归（b3/b77，C 靠尾递归消除+递归内联，
   qlmc 无 TRE）、b65/b13/b28/b52 的标量/内存路径、b46 的每轮 4 次分配。
2. 自动向量化只覆盖定长数组归约/点积 + `vec[int]` 运行期上界归约；
   A64/NEON、f64、AVX2 加宽、4 元素块未做。
3. LICM 窄口径仍无候选（LOAD 外提等别名分析）；展开器只认字面量界与单变量上界；
   内联 v1 在 76 基准无可测收益（b57 收益来自非负归纳）。
4. b13 的 `3*n+1` 仍是 imul+add（C 为一条 lea）——已作为 v5.60 待办（task-57）。

## 六、全量性能对拍（v5.59 正式，76 项两趟 min-of-5）

- **76/76 项有效、四路校验和全等**；中位 **1.07×**、几何 **1.10×**；
  ≤1.10× **41 项**、≤1.50× 69 项、>2× 仅 3 项（b3 3.09×、b77 2.97×、b23 2.27×）。
- 与 v5.58 参考逐项对照：**确认无回归（逐项复核）**（3 项字面变慢经同产物 md5 证明是测量环境，
  b10 为 µs 噪声）。
- b3/b77 归因（附录 E）：3.04× = **×2.14（每调用 codegen，对 C -fno-inline）× ×1.42（gcc 递归内联）**；
  旧口径"C 有 TRE/单纯序言开销"需修正。详见 `PERF-V559-FINAL.md`。
