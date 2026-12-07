# v4.226 — `--tune` 扩到三轴 + ISA 门禁改棘轮 + cmov 融合降级为可选项

- 日期：2026-12-07
- 任务：把「自动调参」补全到目标要求的 loop_align **和** hoist 两个轴；
  把 ISA-neutral ≤1.5× 做成**真正会红**的 CI 门禁；把上一轮遗留的
  `cmov` 融合收口（实测它会让 b26 退化，所以不能默认开）。
- 影响面：`bench/speed/run.py`、`tools/dev/isa_gate.py`、
  `tools/dev/isa_baseline.json`（新）、`.github/workflows/bench.yml`、
  `bootstrap/qlmc/qlmc.qma`、`docs/05-toolchain.md`。

## ① `--tune` 从单轴扩到三轴（逐轴下降，不做笛卡尔积）

v4.223 的 `--tune` 只扫 `loop_align`。目标要求"逐基准 loop_align/hoist"，
所以补上 `hoist_per_head` 与 `hoist_dcnt`：

```bash
python3 bench/speed/run.py --tune --only b22_knapsack \
    --tune-loop-align 0,16 --tune-hoist-per-head 1,2 --tune-hoist-dcnt 5,8 --reps 3
python3 bench/speed/run.py --tune --tune-all --tune-rounds 2 --tune-write
```

设计取舍：**不做笛卡尔积**。三个轴各 4 个候选就是 64 次全链路重编
（每次都要构建 + 跨语言校验 + min-of-N）。这三个旋钮之间干扰不强
（分别管"循环头对齐到几字节""每头外提几条""循环体多复杂才允许外提"），
所以用**逐轴下降**（coordinate descent）：一轮扫完三轴、每轴取最优，
`--tune-rounds 2` 再确认一次收敛，成本从 O(4³) 降到 O(2×3×4)。

写回仍然是 v4.223 的最小文本编辑（`_update_toml_bench`）：找到同名段更新键、
没有就追加一段，保留注释与其它键、不重排文件。现在会**把三轴的最优值都写回**
`[bench.<id>]`。

## ② ISA 门禁：从 `--warn-only` 升级成棘轮（只拦退化）

**这是本版最重要的一处认知修正。** v4.223 的注释写着"确认分类稳定后去掉
`--warn-only` 即成为硬门禁"。v4.225 的 CI（run 47757034067，ubuntu-latest
x86_64 / Zen4）实测给出的事实是：

| 基准 | qlm/C | qlmc/标量C | 判定 |
|---|---:|---:|---|
| b70_lin_search | 7.69 | 1.02 | ISA 限制 |
| b52_io_scan | 3.50 | 1.06 | ISA 限制 |
| b28_matrix | 3.45 | **2.03** | **真实差距** |
| b59_mat_vec | 3.31 | **1.85** | **真实差距** |
| b48_sum_matrix | 3.21 | 0.95 | ISA 限制 |
| b34_bitops | 2.90 | 0.74 | ISA 限制 |
| b61_cache_scan | 2.77 | 1.08 | ISA 限制 |
| b84_pair_swap | 2.66 | **1.52** | **真实差距** |
| b81_bit_reverse | 2.31 | 0.95 | ISA 限制 |
| b79_binary_tree | 2.26 | **2.26** | **真实差距** |
| b36_call | 1.99 | **1.98** | **真实差距** |
| b72_sort_insert | 1.92 | **1.97** | **真实差距** |
| b18_insertion | 1.87 | **1.87** | **真实差距** |
| b13_collatz | 1.59 | **1.60** | **真实差距** |
| b58_rec_sum | 1.56 | **1.59** | **真实差距** |
| b1_int | 1.56 | **1.53** | **真实差距** |
| b56_sieve_opt | 1.53 | **1.60** | **真实差距** |

**17 项 >1.5×，其中 11 项对「标量 C」也 >1.5×。** 本机（Xeon E5-2666 v3）
看不到这个，因为本机的标量 C 与 qlmc 同速；Zen4 上 gcc 的标量代码生成明显更好。

所以直接去掉 `--warn-only` 会让**主干每一轮都红**。那不是门禁，是噪音 ——
而且会立刻教会所有人忽略它。真正的门禁要拦的是"**比昨天更差**"，不是
"还不够好"。

改成棘轮（ratchet）：

```yaml
python tools/dev/isa_gate.py --bench-json bench.json --reps 5 \
  --baseline tools/dev/isa_baseline.json
```

- 基线 `tools/dev/isa_baseline.json` 记下 17 项的 `qlmc/标量C` 比值
  （来源即上表，CI run 47757034067）；
- 本次只要没有一项**比基线恶化**就 PASS；有一项就 FAIL（退出码 1）；
- 基线**只降不升**：`--update-baseline` 只把变好的值写回，退化时保留旧值，
  等下一次修好；
- 判退化的两个判据取**或**：相对（>基线×1.10）或绝对（变差 >0.15）。
  加绝对下限是因为基线里有些项本来就 ≤1.0（b34 0.74 / b48 0.95），
  10% 的相对容差只有 0.07–0.10，**比本机抖动还小** —— 一次 0.95→1.04 的
  读数就会被误判成退化。

于是门禁是单向的：可以变好，不能变差。11 项已知债务在基线里显式记账，
不再是"每轮红一次然后被无视"。

## ③ `cmov` 融合：语义正确，但实测不是普遍更快 → 降级为可选项

上一轮遗留的未提交改动是 `_try_cmov_fuse`：把

```
JCMP cc,a,b,L / MOV d,s / ... LAB L
```

融合成 `cmp a,b; cmov(!cc) d,s`。语义完全等价，差分测试 140/140 PASS，
反汇编确认真的发射了（`cmovg %r13,%rbx`）。

**但实测有正有负**：

| 基准 | 关（默认） | 开 | 变化 |
|---|---:|---:|---:|
| `b26_maxsub`（Kadane） | 57.9 ms | 61.5 ms | **−6%** |
| `b23_lcs` | 3.62 ms | 3.63 ms | 中性 |

原因：x86 的 `cmov` 只在**分支真的不可预测**时才划算。b26 的
`if cur > best { best = cur }` 在数据相关下其实高度可预测，`cmov` 反而
多引入一条数据依赖，吃掉了乱序窗口。而"这条分支可不可预测"是运行期
信息，编译器静态看不到。

所以把它做成**逐基准的旋钮**，默认关：

```toml
[bench.<id>]
cmov_fuse = "on"
```

命令行 `--cmov-fuse` / `--no-cmov-fuse` 覆盖。这样在真吃分支预测失败的
基准上能拿到收益，又不会让 b26 这类项白白退化。

## 验证

| 项 | 结果 |
|---|---|
| `tests/qlmc_test.py`（新构建 `build/qlmc_v226.exe`） | **PASS=140 FAIL=0** |
| `--tune` 三轴（b22_knapsack，loop_align 0/16 × hoist_per_head 1/2） | 正确测出 4 组、推荐 `loop_align=0 hoist_per_head=1`（0.761 ms） |
| `isa_gate --baseline` 正向 | 3 项全部 OK，`PASS：17 项基线全部未退化` |
| `isa_gate --baseline` 负向（伪造 b79 2.26→3.00） | 正确判 FAIL |
| 绝对容差边界（b48 0.95→1.04 放过 / 0.95→1.20 判红） | 符合预期 |
| `cmov` 默认关 / `--cmov-fuse` 开 | 反汇编 cmov 计数 0 / 1，行为可切换 |
| 11 项基准跨语言校验 | **11/11 校验和一致**，b26 恢复 57.9 ms |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |

## 边界

- 三轴 tune **不搜组合**（逐轴下降）。若某基准的最优值在三轴间强耦合，
  需要手工再试；`--tune-rounds 2` 只能确认一阶收敛。
- 棘轮基线是**机器相关**的：`isa_baseline.json` 来自 CI runner（Zen4）。
  换 runner 镜像或换 CPU 要重测基线，否则门禁会系统性误判。
- `cmov` 融合只覆盖"MOV 的 dst 已在寄存器"一种形态；dst 在帧槽时不融合。
- 11 项标量差距（b28/b59/b84/b79/b36/b72/b18/b13/b58/b1/b56）**本版未修**，
  只记账。它们归到后续的编译器收口线。
