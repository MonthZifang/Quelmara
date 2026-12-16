# BENCH-WIN-REPORT —— win(PE) 后端基准与产物红线

日期：2026-12-14（UTC）　分支：`benchwin`　工作树：`/root/Quelmara/wt-benchwin`
共享板任务：`task-15`　计划树：`tree-678b6593fbebb660`

## 0. 结论

| 判据 | 结果 |
|---|---|
| **win(PE) 产物红线**：76/76 与基线逐字节相同 | **通过**（76/76，4 趟独立构建两两全等） |
| **耗时红线**：没有基准比基线慢 >= 5% | **通过**（76 项全有数；复测后最大 +3.2%，0 项 >= 5%；初测 7 项 >=5% 已由交替复测全部纠正，见 §5） |
| 缺项 / 构建失败 / 运行失败 | **0** |
| 校验和（语义） | 76/76 跨趟、跨编译器一致；win(PE) 与 ELF 的 stdout 校验和 **76/76** 相同 |
| 门禁 | **PASS** |

一句话：**这一轮所有非 win 代码路径的改动（A64 / Toml / grain / gfx 等）都没有碰到 win 后端的代码生成**
—— 76 项 PE 产物与 v5.54.0 基线逐字节相同，耗时也落在本机噪声带内，没有任何项慢 >= 5%。

## 1. 被测对象

| | 基线 | 新（候选） |
|---|---|---|
| 路径 | `/root/Quelmara/wt-mx/build/qlmc.exe` | `/root/Quelmara/Quelmara/build/qlmc.exe` |
| 版本（VERSION） | 5.54.0 | 5.56.0 |
| 源码提交 | `wt-mx` f6b14c3 | 主树 HEAD bbc52cc（测试时；构建于 2026-12-14 19:54） |
| md5 | `3847c17aac58416132a4fcdf386e042d` | `337e6f33bd067a426629a40e31a07a31` |
| sha256 | `23b969ba762c97cf0bb22c2f4319443b315d2c76dfce1b06f5a3ec2815331ec7` | `30355c2eb0bf82c3f17dadae94f5fb49e42e252774b6952f04155849bd5d38db` |
| 大小 | 9,851,392 B | 1,500,160 B |

- md5 与任务书/主树口径一致（基线 `3847c17a…`，新 `337e6f33…`）。
- 工作树基准源码与配置（`bench/`、`Quelmara.toml`）在 `78a2577..bbc52cc` 之间**没有 diff**，
  所以两侧编的是同一份 `.qma`、同一套旋钮。`VERSION` 未改。
- 环境：Intel Xeon D-1581 @ 1.80 GHz × 24 核；Linux 7.0.0-44-generic x86_64；**wine-10.0**。
  测试期间机器上还有其它 agent 的任务在跑（load average ~2.5/24 核），靠 ABBA + 复测抵消。

## 2. 方法与口径（为什么不是直接跑 run.py）

`bench/speed/run.py` 在 POSIX 上**硬编码走 ELF 后端**（`ELF = (not IS_WIN)` → 只追加
`--target elf`，并直接 exec 产物）。本机没有 MZ/PE 的 binfmt handler（`/proc/sys/fs/binfmt_misc`
里只有 python 与 qemu），PE 产物直接 exec 会 `Exec format error`（rc=126 实测）。
所以本任务用 `tools/win_ab_compare.py`：

- **构建命令逐字复用** `run.py build_all()` 的 quelmara 分支（`--heap-mb` / `--loop-align` /
  `--hoist-per-head` / `--hoist-dcnt` / `--no-bounds-check` 的取值与追加顺序一致），
  只把 `--target elf` 换成 `--target win`；即
  `wine <qlmc.exe> build bench/speed/quelmara/<b>.qma -o <out>.exe --target win --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`
  （`b49_floyd` loop_align=8、`b22_knapsack` loop_align=0，来自 `Quelmara.toml [bench.*]`，两侧相同）；
- **计时复用** `run.py` 的 `measure()` / `parse_out()`：取被测程序**进程内纳秒**的
  min-of-N，严格协议（校验和块 + `T` + 一个正整数纳秒），单轮不合法即该格失败；
- **PE 也用 wine 跑**（`[wine, exe]`），wine 启动开销不进进程内计时；
- **四趟 ABBA**（base, new, new, base），每趟独立构建 + 独立目录、`--reps 5`；
  每侧取两趟的 min（= **min-of-10**），抵消机器随时间的漂移；
- **产物红线**：四趟各自算 sha256，要求 base1=base2=new1=new2；
- **阈值**：初测 `新/基线 >= 1.03` 的项进入逐条**交替复测**（base,new,new,base…，
  轮数按负载长度选：<2 ms 51 轮 / <100 ms 15 轮 / <5 s 7 轮 / 更长 3 轮），
  复测后仍 `>= 1.05` 才判失败；
- 补充：用候选编译器再编一份 `--target elf` 原生跑一轮，要求 **win(PE) 与 ELF 的 stdout
  校验和逐项相同**（语义没变），见 §6。

复跑命令与产物见 §8。

## 3. 产物红线：76/76 逐字节相同

四趟构建（基线 ×2、新 ×2）里每一项的 PE 都参与比对，结果 **所有 76 项四处 sha256 全等**。
下表 sha256 为前 16 位（完整值见 `/tmp/bwin/ab/pass-*.json` 的 `built[*].sha256`）。

| 基准 | PE 字节 | sha256（前 16） | 与基线 |
|---|---:|---|---|
| `b1_int` | 6144 | `3f458e0fdeda7648` | 逐字节同 |
| `b2_float` | 7168 | `7b5b8a757d423df6` | 逐字节同 |
| `b3_recursion` | 6656 | `1389977f936fafe9` | 逐字节同 |
| `b4_array` | 6656 | `b4950f4683017956` | 逐字节同 |
| `b5_string` | 6656 | `eda220584f533800` | 逐字节同 |
| `b6_hash` | 6656 | `40200432bb274ef2` | 逐字节同 |
| `b7_sort` | 7168 | `4c1394575d5fda6f` | 逐字节同 |
| `b8_threads1` | 6656 | `6b9d6740e214a7d4` | 逐字节同 |
| `b8_threads4` | 7680 | `3a5ef71ccddbe4bb` | 逐字节同 |
| `b9_json` | 14848 | `070a1f8af0b3bd42` | 逐字节同 |
| `b10_ackermann` | 6656 | `f2ef28cdacc31dfb` | 逐字节同 |
| `b11_nqueens` | 7168 | `1d424195a8e2ab56` | 逐字节同 |
| `b12_gcd` | 6656 | `27d52c8ee9d71bdd` | 逐字节同 |
| `b13_collatz` | 6656 | `bdf8508ee11ea1d6` | 逐字节同 |
| `b15_loopsum` | 6144 | `fbc13ac89ce6a5cd` | 逐字节同 |
| `b17_bubble` | 7168 | `ee01e8f97d7eff5f` | 逐字节同 |
| `b22_knapsack` | 8192 | `699bd4b1d2bd17c5` | 逐字节同 |
| `b27_sieve` | 7168 | `0d5f864719f6e5e5` | 逐字节同 |
| `b28_matrix` | 8704 | `6d8eed653a939c5c` | 逐字节同 |
| `b31_memcpy` | 6656 | `6a5f9a43bc366be5` | 逐字节同 |
| `b32_io_write` | 6656 | `98e324c9b50310fd` | 逐字节同 |
| `b33_startup` | 6656 | `5b4004690e05ce3e` | 逐字节同 |
| `b34_bitops` | 6144 | `c9f29976a7ad01dd` | 逐字节同 |
| `b35_branch` | 6144 | `991e48e3bdc7f4f7` | 逐字节同 |
| `b36_call` | 6144 | `8de67e167f2b3076` | 逐字节同 |
| `b37_swap` | 7168 | `a411965b64e4c98b` | 逐字节同 |
| `b38_prime` | 6656 | `d52d8a0fa0514c8d` | 逐字节同 |
| `b39_hash_open` | 7168 | `ef3ac71e34a64ee0` | 逐字节同 |
| `b40_binary_search` | 7168 | `35f9014d11657125` | 逐字节同 |
| `b42_matrix_transpose` | 6656 | `1114e52eb239a177` | 逐字节同 |
| `b43_gcd_lcm` | 6656 | `cb18786aac605eb9` | 逐字节同 |
| `b44_stack_sim` | 6656 | `6cf03e6898119f69` | 逐字节同 |
| `b45_accumulate` | 6656 | `b9663e8856004324` | 逐字节同 |
| `b46_strcat` | 7168 | `8aecb4894b4f03a7` | 逐字节同 |
| `b47_bitcount` | 6656 | `e8b6ae8879de7593` | 逐字节同 |
| `b48_sum_matrix` | 6656 | `33d78af81e031afe` | 逐字节同 |
| `b49_floyd` | 7680 | `5f971c1cb32b2e6d` | 逐字节同 |
| `b50_permute` | 7168 | `f82709c2b43ea032` | 逐字节同 |
| `b52_io_scan` | 6656 | `53ab8ed3c4844a40` | 逐字节同 |
| `b53_thread_sim` | 6656 | `f2aa0a2f64ce1550` | 逐字节同 |
| `b54_merge_sort` | 8192 | `8e9f503598642ae6` | 逐字节同 |
| `b55_hash_chain` | 6656 | `fe60e7131e142bee` | 逐字节同 |
| `b56_sieve_opt` | 7168 | `e2ed4a1bad714bef` | 逐字节同 |
| `b57_pow_mod` | 6656 | `27beae45477be9bb` | 逐字节同 |
| `b58_rec_sum` | 6144 | `1780d93a0ed92ac3` | 逐字节同 |
| `b59_mat_vec` | 7168 | `35aff64517aa3a41` | 逐字节同 |
| `b60_murmur` | 6656 | `c317539f8d8a10ac` | 逐字节同 |
| `b61_cache_scan` | 6656 | `8832930f58a5e36a` | 逐字节同 |
| `b62_pred_branch` | 6656 | `c597fb27503b9b1a` | 逐字节同 |
| `b65_random_walk` | 6656 | `8163fe8a0d56caae` | 逐字节同 |
| `b66_integrate` | 6656 | `4abc79ea475a2a2a` | 逐字节同 |
| `b67_bubble_opt` | 7168 | `31af2c2c1b268ed6` | 逐字节同 |
| `b68_bit_matrix` | 7168 | `0ba990da1ec4e1c7` | 逐字节同 |
| `b69_hash_fib` | 7168 | `71ad5cf309c9e5a3` | 逐字节同 |
| `b70_lin_search` | 6656 | `286a65a5676b7873` | 逐字节同 |
| `b71_sum_squares` | 6656 | `c2e933edc68aca41` | 逐字节同 |
| `b72_sort_insert` | 6656 | `86b93a7472c3f70a` | 逐字节同 |
| `b73_graph_bfs` | 9216 | `fddb8a188a45d877` | 逐字节同 |
| `b74_accum_poly` | 6656 | `cd487ce7a4ae1fde` | 逐字节同 |
| `b75_fib_matrix` | 7168 | `05dedcc78dc7ee4a` | 逐字节同 |
| `b76_io_line` | 6656 | `0f342148f177cef8` | 逐字节同 |
| `b77_rec_fib` | 6656 | `c62f575c652aaf46` | 逐字节同 |
| `b78_sum_digits` | 6656 | `4e285e9c0e8f8815` | 逐字节同 |
| `b79_binary_tree` | 6656 | `b51823390dc9a008` | 逐字节同 |
| `b81_bit_reverse` | 6656 | `e4452e67b7956ddc` | 逐字节同 |
| `b82_array_fill` | 6656 | `ce0bdb696aeecd5f` | 逐字节同 |
| `b83_lcg_random` | 6656 | `58b33ddf33b5f504` | 逐字节同 |
| `b84_pair_swap` | 6656 | `d24ce9d30e9436db` | 逐字节同 |
| `b85_count_ones` | 6656 | `63e022213a4af858` | 逐字节同 |
| `b86_matrix_diag` | 6656 | `2459a3db6c0ab800` | 逐字节同 |
| `b87_memcopy_big` | 6656 | `00def2151df00bce` | 逐字节同 |
| `b14_fibiter` | 6144 | `32cf7f4c1cf60350` | 逐字节同 |
| `b16_leibniz` | 7168 | `70423df4c48ec5c0` | 逐字节同 |
| `b18_insertion` | 7168 | `fd04476caa6c06a9` | 逐字节同 |
| `b23_lcs` | 8192 | `f314165a71b34d1f` | 逐字节同 |
| `b26_maxsub` | 6656 | `87e3675f06ca3cdb` | 逐字节同 |

**相同率 76/76 = 100%。** 没有一项需要逐条解释，也没有"大小相同但字节不同"的情况。

## 4. 计时逐项表（min-of-5 × 两趟 ABBA）

每趟 `--reps 5` 取最小；基线/新各取两趟的 min。表里标 `复测` 的行，基线/新两列用的是
**交替复测**的数字（判据比值也来自复测），其余行用四趟 ABBA 的 min-of-10。

| 基准 | 基线 ms | 新 ms | 新/基线 | 差% | 判据来源 |
|---|---:|---:|---:|---:|---|
| `b1_int` | 29.794 | 29.500 | 0.990 | -1.0% | 四趟 ABBA |
| `b2_float` | 9.628 | 9.620 | 0.999 | -0.1% | 四趟 ABBA |
| `b3_recursion` | 0.042 | 0.042 | 1.002 | +0.2% | 四趟 ABBA |
| `b4_array` | 18.286 | 18.293 | 1.000 | +0.0% | 复测 15 轮交替 |
| `b5_string` | 86.801 | 86.119 | 0.992 | -0.8% | 四趟 ABBA |
| `b6_hash` | 34.813 | 35.917 | 1.032 | +3.2% | 复测 15 轮交替 |
| `b7_sort` | 19.789 | 19.837 | 1.002 | +0.2% | 四趟 ABBA |
| `b8_threads1` | 236.008 | 238.256 | 1.010 | +1.0% | 四趟 ABBA |
| `b8_threads4` | 70.868 | 71.468 | 1.008 | +0.8% | 四趟 ABBA |
| `b9_json` | 13.118 | 13.159 | 1.003 | +0.3% | 四趟 ABBA |
| `b10_ackermann` | 0.001 | 0.001 | 1.000 | +0.0% | 四趟 ABBA |
| `b11_nqueens` | 652.001 | 656.802 | 1.007 | +0.7% | 四趟 ABBA |
| `b12_gcd` | 7046.262 | 7062.799 | 1.002 | +0.2% | 四趟 ABBA |
| `b13_collatz` | 139.597 | 138.867 | 0.995 | -0.5% | 四趟 ABBA |
| `b15_loopsum` | 433.011 | 435.094 | 1.005 | +0.5% | 四趟 ABBA |
| `b17_bubble` | 15654.543 | 15691.092 | 1.002 | +0.2% | 四趟 ABBA |
| `b22_knapsack` | 0.766 | 0.761 | 0.994 | -0.6% | 四趟 ABBA |
| `b27_sieve` | 293.365 | 276.235 | 0.942 | -5.8% | 复测 7 轮交替 |
| `b28_matrix` | 36.419 | 36.359 | 0.998 | -0.2% | 四趟 ABBA |
| `b31_memcpy` | 77.264 | 76.319 | 0.988 | -1.2% | 复测 15 轮交替 |
| `b32_io_write` | 5.443 | 5.289 | 0.972 | -2.8% | 复测 15 轮交替 |
| `b33_startup` | 0.002 | 0.002 | 1.000 | +0.0% | 四趟 ABBA |
| `b34_bitops` | 29.488 | 29.825 | 1.011 | +1.1% | 四趟 ABBA |
| `b35_branch` | 8.450 | 8.480 | 1.004 | +0.4% | 四趟 ABBA |
| `b36_call` | 8.489 | 8.558 | 1.008 | +0.8% | 四趟 ABBA |
| `b37_swap` | 3.075 | 3.076 | 1.000 | +0.0% | 四趟 ABBA |
| `b38_prime` | 18.140 | 18.169 | 1.002 | +0.2% | 四趟 ABBA |
| `b39_hash_open` | 20.250 | 20.698 | 1.022 | +2.2% | 四趟 ABBA |
| `b40_binary_search` | 90.146 | 91.698 | 1.017 | +1.7% | 四趟 ABBA |
| `b42_matrix_transpose` | 1.559 | 1.576 | 1.011 | +1.1% | 复测 51 轮交替 |
| `b43_gcd_lcm` | 216.079 | 216.261 | 1.001 | +0.1% | 四趟 ABBA |
| `b44_stack_sim` | 7.993 | 7.921 | 0.991 | -0.9% | 复测 15 轮交替 |
| `b45_accumulate` | 11.346 | 11.400 | 1.005 | +0.5% | 四趟 ABBA |
| `b46_strcat` | 15.286 | 15.392 | 1.007 | +0.7% | 四趟 ABBA |
| `b47_bitcount` | 33.697 | 34.223 | 1.016 | +1.6% | 四趟 ABBA |
| `b48_sum_matrix` | 0.144 | 0.143 | 0.994 | -0.6% | 四趟 ABBA |
| `b49_floyd` | 1.671 | 1.685 | 1.008 | +0.8% | 四趟 ABBA |
| `b50_permute` | 69.984 | 70.809 | 1.012 | +1.2% | 四趟 ABBA |
| `b52_io_scan` | 0.658 | 0.634 | 0.963 | -3.7% | 复测 51 轮交替 |
| `b53_thread_sim` | 4.510 | 4.513 | 1.001 | +0.1% | 四趟 ABBA |
| `b54_merge_sort` | 15.945 | 15.811 | 0.992 | -0.8% | 四趟 ABBA |
| `b55_hash_chain` | 0.705 | 0.700 | 0.993 | -0.7% | 四趟 ABBA |
| `b56_sieve_opt` | 21.461 | 21.637 | 1.008 | +0.8% | 四趟 ABBA |
| `b57_pow_mod` | 167.656 | 170.970 | 1.020 | +2.0% | 四趟 ABBA |
| `b58_rec_sum` | 0.859 | 0.847 | 0.986 | -1.4% | 四趟 ABBA |
| `b59_mat_vec` | 0.215 | 0.216 | 1.001 | +0.1% | 四趟 ABBA |
| `b60_murmur` | 3.843 | 3.857 | 1.004 | +0.4% | 四趟 ABBA |
| `b61_cache_scan` | 6.060 | 6.191 | 1.022 | +2.2% | 四趟 ABBA |
| `b62_pred_branch` | 15.024 | 15.091 | 1.004 | +0.4% | 四趟 ABBA |
| `b65_random_walk` | 6.872 | 6.912 | 1.006 | +0.6% | 四趟 ABBA |
| `b66_integrate` | 7.255 | 7.310 | 1.008 | +0.8% | 四趟 ABBA |
| `b67_bubble_opt` | 52.940 | 52.978 | 1.001 | +0.1% | 四趟 ABBA |
| `b68_bit_matrix` | 0.647 | 0.655 | 1.012 | +1.2% | 复测 51 轮交替 |
| `b69_hash_fib` | 3.546 | 3.533 | 0.996 | -0.4% | 四趟 ABBA |
| `b70_lin_search` | 873.484 | 876.939 | 1.004 | +0.4% | 四趟 ABBA |
| `b71_sum_squares` | 0.684 | 0.671 | 0.982 | -1.8% | 复测 51 轮交替 |
| `b72_sort_insert` | 24.597 | 24.588 | 1.000 | -0.0% | 四趟 ABBA |
| `b73_graph_bfs` | 0.030 | 0.031 | 1.007 | +0.7% | 四趟 ABBA |
| `b74_accum_poly` | 30.114 | 30.178 | 1.002 | +0.2% | 四趟 ABBA |
| `b75_fib_matrix` | 0.001 | 0.001 | 1.000 | +0.0% | 四趟 ABBA |
| `b76_io_line` | 2.610 | 2.643 | 1.013 | +1.3% | 四趟 ABBA |
| `b77_rec_fib` | 0.011 | 0.011 | 1.000 | +0.0% | 四趟 ABBA |
| `b78_sum_digits` | 11.737 | 11.694 | 0.996 | -0.4% | 四趟 ABBA |
| `b79_binary_tree` | 660.310 | 662.966 | 1.004 | +0.4% | 四趟 ABBA |
| `b81_bit_reverse` | 28.469 | 28.339 | 0.995 | -0.5% | 四趟 ABBA |
| `b82_array_fill` | 30.164 | 29.088 | 0.964 | -3.6% | 复测 15 轮交替 |
| `b83_lcg_random` | 25.458 | 25.432 | 0.999 | -0.1% | 四趟 ABBA |
| `b84_pair_swap` | 1.532 | 1.537 | 1.003 | +0.3% | 四趟 ABBA |
| `b85_count_ones` | 16.856 | 16.876 | 1.001 | +0.1% | 四趟 ABBA |
| `b86_matrix_diag` | 0.021 | 0.020 | 0.942 | -5.8% | 四趟 ABBA |
| `b87_memcopy_big` | 81.344 | 78.949 | 0.971 | -2.9% | 复测 15 轮交替 |
| `b14_fibiter` | 350.449 | 351.192 | 1.002 | +0.2% | 四趟 ABBA |
| `b16_leibniz` | 72.451 | 72.490 | 1.001 | +0.1% | 四趟 ABBA |
| `b18_insertion` | 1589.465 | 1607.990 | 1.012 | +1.2% | 四趟 ABBA |
| `b23_lcs` | 3.341 | 3.365 | 1.007 | +0.7% | 四趟 ABBA |
| `b26_maxsub` | 60.160 | 60.042 | 0.998 | -0.2% | 四趟 ABBA |

每趟汇总（说明四趟都完整跑完、量级稳定）：

| 趟 | 侧 | 有效 | 76 项 best_ns 之和 |
|---|---|---|---:|
| `base1` | 基线 | 76/76 | 29550482200.00 s |
| `new1` | 新 | 76/76 | 29660888300.00 s |
| `new2` | 新 | 76/76 | 30071660800.00 s |
| `base2` | 基线 | 76/76 | 30491678000.00 s |

## 5. 慢项清单

- **慢 >= 5%（判据失败线）：0 项。**
- 但要把过程说清：**四趟 ABBA 的初测**（min-of-10，未复测）里有 **7 项 >= +5%** ——
  `b32_io_write` +9.5%、`b6_hash` +8.0%、`b42_matrix_transpose` +7.8%、`b44_stack_sim` +7.2%、
  `b52_io_scan` +6.6%、`b82_array_fill` +6.2%、`b71_sum_squares` +5.5%（共 12 项 >= +3%）。
  这 7 项的 PE 产物都与基线**逐字节相同**，所以不可能是真回归：测试期间机器上有其它 agent 的
  并发负载，同侧两趟的离散度 p90 就有 7.1%。逐条**交替复测**后它们全部降到 <5%（见下表）——
  报告不拿初测数字判绿，"超阈值必须复测"这条口径就是为这种噪声准备的。
- **复测后仍 >= +3%（观察带）：1 项** —— `b6_hash`。初测 +8.0%，15 轮交替复测 +3.2%；
  再单独做 **101 轮交替**：min 比 **0.991（−0.9%）**、中位数比 **+0.7%**（`/tmp/bwin/ab/b6_hash_extra.json`）。
  它的 PE 产物与基线**逐字节相同**，所以不可能有真实的 3% 差异 —— 判为残余测量噪声。
- 其余 11 项初测 >= +3% 的复测结果：

| 基准 | ABBA 初测 新/基线 | 复测后 新/基线 | 交替轮数 | 结论 |
|---|---:|---:|---:|---|
| `b4_array` | +3.9% | +0.0% | 15 | 降到 <3%，噪声 |
| `b6_hash` | +8.0% | +3.2% | 15 | 仍 >=3%；追加 101 轮 → 0.991 / 中位 +0.7%，判噪声 |
| `b27_sieve` | +3.4% | -5.8% | 7 | 降到 <3%，噪声 |
| `b31_memcpy` | +3.0% | -1.2% | 15 | 降到 <3%，噪声 |
| `b32_io_write` | +9.5% | -2.8% | 15 | 降到 <3%，噪声 |
| `b42_matrix_transpose` | +7.8% | +1.1% | 51 | 降到 <3%，噪声 |
| `b44_stack_sim` | +7.2% | -0.9% | 15 | 降到 <3%，噪声 |
| `b52_io_scan` | +6.6% | -3.7% | 51 | 降到 <3%，噪声 |
| `b68_bit_matrix` | +3.9% | +1.2% | 51 | 降到 <3%，噪声 |
| `b71_sum_squares` | +5.5% | -1.8% | 51 | 降到 <3%，噪声 |
| `b82_array_fill` | +6.2% | -3.6% | 15 | 降到 <3%，噪声 |
| `b87_memcopy_big` | +4.5% | -2.9% | 15 | 降到 <3%，噪声 |

- 四趟同侧离散度（base1 vs base2、new1 vs new2）：中位数 0.94%、
  p90 7.09%、最大 20.3%（短负载项）。
  整体 `新/基线` 中位数 **1.002**、均值 **1.000**，
  55/76 项落在 ±1%、67/76 落在 ±2%。

## 6. 补充验证：win(PE) 与 ELF 的语义一致

产物相同只证明"代码生成没变"，不证明"win 后端算的还是同一件事"。用候选编译器对 76 项
另编 `--target elf`、本机原生各跑一轮，要求 stdout 校验和与 PE 相同：

- 实跑结果 **76/76 相同**（0 项不一致）；`tools/win_ab_compare.py --elf-cross-check`
  在同一次分析里也打印了 `win(PE) 与 ELF 校验和相同 76/76`。
  明细：`/tmp/bwin/ab/elf-xcheck.json`；ELF 产物在 `/tmp/bwin/ab/elf-xcheck/`。
- 过程中 `run.py` 的校验和协议同样生效（PE 与 ELF 两侧校验和都必须跨轮一致）。

## 7. 缺项与失败

- **构建失败：0 / 76。**
- **运行失败 / 超时：0 / 76**（每趟 76 项全部 `status=ok`，四趟共 304 次完整测量）。
- **校验和不一致：0**（跨四趟、跨两编译器、跨 win/ELF）。
- **未测项：无。** 76 项全部构建 + 计时 + 产物比对。
- 说明（不算缺项，但要知道）：本报告只覆盖 `quelmara` 这一列的两个编译器；C/Go/其它语言列、
  `compiler.py` 那节（编译耗时/内存）**不在本任务范围**，未测。win 计时的绝对数字不能与
  ELF 表（`bench/speed/RESULTS.md`）横向比（容器与执行环境不同，且本机 VBS 噪声大）。

## 8. 复跑方法

```bash
# 0) 准备（PE 在 Linux 上必须用 wine 跑；本机没有 MZ binfmt handler）
cd /root/Quelmara/wt-benchwin
WINE=$(command -v wine)

# 1) 只验产物红线（秒级：76 项 × 两侧构建 + sha256 比对）
python3 tools/win_ab_compare.py \
  --base /root/Quelmara/wt-mx/build/qlmc.exe \
  --new  /root/Quelmara/Quelmara/build/qlmc.exe \
  --workdir /tmp/bwin/art --artifact-only \
  --json-out /tmp/bwin/art/art.json --markdown-out /tmp/bwin/art/art.md

# 2) 完整门禁：四趟 ABBA + min-of-5 + >=3% 逐条交替复测 + win/ELF 交叉验证
python3 tools/win_ab_compare.py \
  --base /root/Quelmara/wt-mx/build/qlmc.exe \
  --new  /root/Quelmara/Quelmara/build/qlmc.exe \
  --reps 5 --timeout 300 --workdir /tmp/bwin/ab \
  --elf-cross-check \
  --json-out /tmp/bwin/ab/win-ab.json --markdown-out /tmp/bwin/ab/win-ab.md

# 3) 只重分析已有四趟（不重跑计时）：加 --reuse；已有复测缓存 retests.json 时也复用
python3 tools/win_ab_compare.py ... --reuse --no-retest

# 4) 只跑某几项
python3 tools/win_ab_compare.py ... --only b1_int b7_sort b8_threads4
```

本次运行的产物路径（机器可读）：

| 文件 | 内容 |
|---|---|
| `/tmp/bwin/art/art.json` | 仅产物模式：76 项 sha256 与结论 |
| `/tmp/bwin/ab/pass-base1.json` … `pass-base2.json` | 四趟原始数据：每项的完整构建命令、sha256、每轮 ns |
| `/tmp/bwin/ab/win-ab.json` / `win-ab.md` | 汇总：逐项表、复测、结论、门禁 |
| `/tmp/bwin/ab/elf-xcheck.json` | win(PE) vs ELF 校验和 76 项明细 |
| `/tmp/bwin/ab/b6_hash_extra.json` | `b6_hash` 追加 101 轮交替复测 |

## 9. 结论与边界

- **红线成立**：本轮改动（A64 / Toml / grain / gfx 等非 win 代码路径）对 win 后端的 76 项
  代码生成**零影响** —— 产物逐字节相同是最硬的证据；计时上的 ±3% 级差异只能是噪声
  （同一份字节 + 同一个 wine，不存在真实的 5% 级回归）。
- **门禁可用**：`tools/win_ab_compare.py` 已把"win 产物 sha256 红线 + min-of-N ABBA 计时 +
  超阈值复测 + win/ELF 语义交叉"做成一条命令，后续 win 相关改动可以直接当 CI 门禁用。
- **不声称**：win 下"比 ELF 快/慢"、跨机器可复现的绝对耗时、C/Go 等其它语言列的 win 表现。
- 改动清单：新增 `docs/reports/BENCH-WIN-REPORT.md` 与本报告用的 `tools/win_ab_compare.py`；
  **未改**编译器源码、bench 源码、`run.py`、`VERSION`。
