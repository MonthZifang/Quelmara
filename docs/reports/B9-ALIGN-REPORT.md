# B9-ALIGN-REPORT —— b9_json 对齐回归修复与 .bss split-lock 防护

- 任务：`task-100`（helper-goal-418dd742-45）；目标锚 goal-418dd742「性能追平 C」+
  「通过性能回归门禁」。
- 输入：`docs/reports/PERF-HEAD-AUDIT.md` §4（task-97）——v5.59→v5.60.1 全量 76 项里**唯一真实
  回归**是 `b9_json`：Q 12.22→13.29 ms（+8.4%，8 趟交替稳定），根因层级已定位为
  「循环头对齐敏感性」，审计明确把「对齐启发式修复」留给下一轮。
- 分支：`b9align`，rebase 到 master `75c59640`；改动只在
  `bootstrap/qlmc/qlmc.qma`（2 处）+ 本报告。**不改 VERSION、不改
  bench/Quelmara.toml 的逐基准调优值、不碰他人工作树。**
- 机器：Intel Xeon D-1581 @1.80GHz，24 逻辑核；Linux 7.0.0-44；wine 10.0；
  gcc 15.2.0（`-O2`）。共享机负载高（本轮 loadavg 4–10），所以**性能判据一律用
  同机交替 A/B + 逐二进制最小耗时**，并注明噪声；不拿跨趟绝对耗时下结论。

## 0. 结论（先看这里）

| 项 | 结果 | 证据 |
|---|---|---|
| b9_json 回归是否修复 | **是**：14.1 ms → 12.6 ms（−10.2%，同二进制交替 min-of-7×6 轮）；≈ v5.59 的 12.1–12.2 ms | §2.3、§4.3 |
| 修复一 | `--loop-align 16` 的 max-skip 超限分支：原「放弃对齐」→「退到 8 字节边界」。通用规则，不看基准名 | §4 |
| 实验中发现的历史缺陷 | **x86-64 ELF `.bss` 的 `xchg` 自旋锁跨 64B 缓存行 → split lock**：b5_string 45 ms → **2.5 s（55×）**，指令数只差 13% | §5.1 |
| 修复二 | ELF `.bss` 起点在「`[bss+8]` 会跨 64B 行」时补到 8 字节边界（≤7 字节）；不跨行的程序产物逐字节不变 | §5.2 |
| 自举不动点 | **q1 == q2 == q3**（md5 `1b79c086dc02acf2a811f9f03abf58f8`，rebase 后源码） | §6.1 |
| 正确性门禁 | qlmc_test 766 通过 / 0 失败；elf_diff 301 通过 / 4 跳过 / 0 失败；check_bad 107 条全过；check_cases 104 ≤ 108；check_docs PASS | §6.2 |
| A64 产物红线 | 425 夹具：**246 逐字节同 / 0 变**（179 两侧都拒绝、0 状态不一致） | §6.3 |
| 产物爆炸半径 | x86-64 **ELF 基准产物 39/76 变**（纯 nop 填充/布局，stdout+校验和全部一致）；PE 同规则同样变化（直接构建口径 42/76 变，stdout/rc 由 win 套件覆盖）；**A64 0/425 变**；master 自身改动（task-96/zerobar）对 76 项产物影响 **0/76** | §6.4 |
| 未合入时 | `b9_json` 仍是已知红（PERF-HEAD-AUDIT §4：v5.60.1 相对 v5.59 +8.4%，8 趟稳定）；bss split-lock 仍潜伏（任何代码尺寸变化都可能再次触发） | §0、§5 |
| 性能回归门禁 | 39 个变化项逐项交替 A/B：**无确认的 >3% 退化**（>3% 的候选项要么产物字节相同、要么 perf stat 的 cycles/instructions 持平；µs 级项按噪声处理） | §6.5 |
| 建议 | 两处规则一起合入。bss 防护也可独立先行（它不依赖对齐修复，且能单独消掉 split-lock 悬崖） | §8 |

**一句话**：b9 回归是「v5.60 布局把热点循环推到 16B 对齐的坏落点」的蝴蝶效应
（指令数相同、branch-misses 多 15k）；把 16B 对齐的 max-skip 超限分支从「不对齐」
改成「退到 8B」即可把 b9 拉回 v5.59。实验同时发现并修掉了一个**历史 split-lock
缺陷**：`.bss+8` 的自旋锁在部分布局下跨 64B 行，xchg 每次被 split-lock 串行化，
b5_string 慢 55×。

## 1. 口径与冻结对象

| 项 | 值 |
|---|---|
| 基线编译器（改动前） | 主树 `build/qlmc.exe` md5 `0cadf0b8…`（1,780,224 B，master `57e06112`） |
| 参考编译器（rebase 后 master、**不含**本补丁） | `/tmp/b9task/qlmc_ref.exe` md5 `a45a7f50…`（1,784,832 B，源码 master `75c59640`） |
| 候选编译器（rebase 后 master + 本补丁，自举三连一致） | `/tmp/b9task/qlmc_q1R.exe` md5 `1b79c086…`（1,785,344 B） |
| b9 基准 | `bench/speed/quelmara/b9_json.qma`（JSON 解析 2000 遍，2590 B 文档） |
| b9 构建参数 | `--target elf --heap-mb 512 --loop-align 16 --no-bounds-check`（与 bench 默认一致） |
| 计时 | 基准程序自报 `now_ns()`；原始产物与日志在 `/tmp/b9align/`、`/tmp/b9task/` |

## 2. 证据：b9 的对齐敏感性

### 2.1 对齐档位扫描（审计产物 + 本机复测）

`/tmp/b9align/b9_H_la{0,8,16,32}` 是同一份 HEAD 源、只差 `--loop-align` 的产物；
`b9_B_la{8,16}` 是 v5.59 基线编译器（md5 `94e85119…`）的产物。交替 4 轮、
每轮 min-of-5，中位/最小（ms）：

| 编译器 | la=0 | la=8 | la=16（默认） | la=32 |
|---|---:|---:|---:|---:|
| HEAD（v5.60.1，`0cadf0b8`） | 14.65 / 14.40 | **12.90 / 12.76** | 14.37 / 14.18 | 14.00 / 13.77 |
| v5.59（`94e85119`） | — | 15.33 / 15.18 | **12.84 / 12.82** | — |

结论：v5.59 偏好 16、v5.60.1 偏好 8 —— 不是「谁变慢」，而是 v5.60 的代码尺寸把
b9 的热点循环推到了 16B 对齐下的坏落点；给 `[bench.b9_json] loop_align = 8`
只能骗过门禁数字，**不能修用户默认构建**（审计已指出，本任务不做）。

### 2.2 指令级证据：不是指令数问题

`perf stat`（各 3 次，单核 taskset）：

| 指标 | la=16（默认） | la=8 | la=0 |
|---|---:|---:|---:|
| instructions | 76.85 / 76.81 / 76.81 M | 76.80 / 76.81 / 76.81 M | 76.80 / 76.84 / 76.83 M |
| branches | 23.455 / 23.448 / 23.448 M | 23.446 / 23.449 / 23.447 M | 23.45 / 23.45 / 23.46 M |
| branch-misses | 91.5 / 91.5 / 91.1 k | **75.7 / 78.4 / 74.7 k** | 96.2 / 96.2 / 97.7 k |
| cycles | 31.98 / 32.31 / 32.23 M | **28.63 / 28.69 / 28.65 M** | 33.67 / 32.00 / 32.06 M |

同一条指令流、同样的分支数，只是**落位**不同 → 分支预测/前端打包差异
（周期差 ≈ 3.5 M，≈11%）。这解释了为什么审计的「指令数/内联」排查全部为负。

### 2.3 布局差异：只移动了热点循环

对四档产物做线性反汇编（`objdump -D -b binary --adjust-vma=0x400000`）并抽取
全部「回跳到更早地址」的循环（66 个）：运行时库前缀（≤`0x400ce2`）在四档完全
相同；用户函数区的循环头在 la=8 与 la=16 之间整体**平移 +16 字节**（例如
`0x40123e→0x40124e`、`0x4012b0→0x4012c0`、`0x401686→0x401696`），
b9 的热点（jws/jstr/jnum/jval 的小循环）就落在这段区域内。la=8 的填充总量
52 B、la=16 为 16 B、la=0/32 为 0 B —— 换句话说，**只差几十字节的 nop，
就足以让 b9 差 11%**。

## 3. 候选规则与取舍

| 候选 | 规则 | b9 效果 | 结论 |
|---|---|---|---|
| A（采用） | `imm=16` 且 `pad>8`（原实现直接不对齐）时改为对齐到 8 字节 | 产物与 la=8 **逐字节相同**（`ccfcb323…`），b9 −10.2% | 采用；规则与 gcc `-falign-loops=16:8` 的「max-skip」语义同源，只是把「跳过」改成「降档」 |
| B | 按循环体规模在 8/16 间选择 | 需要字节级体长，发射期拿不到；按 IR 条数估算属经验阈值 | 不做（无法给出原理判据） |
| C | 全局默认改 8（`LOOP_ALIGN_DEF=8` + `[build] loop_align=8`） | b9 −11% | 不做：等于把「16 对齐」这个产品默认整体换掉，且要改 bench 配置；不满足「窄口径」 |
| D | 给 b9 加 `[bench.b9_json] loop_align = 8` | 门禁数字回退 | 明确禁止（审计已否定；只骗门禁） |

**为什么 A 不是「给 b9 特判」**：
1. 规则只读两个编译期量：请求的对齐数 `imm` 和当前发射位置 `len(code)`；
   不读函数名/基准名/文件名，不引入任何阈值常量；
2. 它把既有的 max-skip 闸从「二值（对齐 or 不对齐）」改成「三值（16 / 8 /
   不对齐）」，对所有 x86-64 函数一致生效；
3. 在 b9 上 A 的产物**恰好**与 la=8 逐字节相同，是因为 b9 的所有循环头要么
   已经 16 对齐、要么 pad>8 —— 不是规则知道 b9 喜欢 8；
4. A 的语义只改 nop 填充，不改任何指令/操作数；失败方向安全（不满足条件时
   与改前逐字节相同）。

## 4. 修复一：max-skip 超限时退到 8 字节

`bootstrap/qlmc/qlmc.qma` 的 `_emit_ir` OP_ALIGN 分支（x86-64）：

```text
let mut pad = ins.imm - (len(code) % ins.imm)
if pad >= ins.imm { pad = 0 }
if ins.imm == 16 && pad > 8 {          // ← 新增
    let mut pad8 = 8 - (len(code) % 8)  // 8 对齐成本恒 ≤7
    if pad8 >= 8 { pad8 = 0 }
    pad = pad8
}
if pad <= 8 { …补 pad 条 0x90… }
```

- 原 max-skip 判据（注释里记的 b78 病态落位）保持不变：**16 对齐本身仍最多跳
  8 字节**；新增的只是「跳不动时退到 8」，不会把 b78 那种「两个热循环对到同一
  32B 偏移」的 16 对齐病态重新引回来（8 对齐的历史实测 b78 22 ms，快于病态
  16 对齐的 39.8 ms）。
- A64 走 `_emit_ir_a64_align`，本规则不触及。

## 5. 修复二（实验中发现的历史缺陷）：.bss 自旋锁 split lock

### 5.1 现象与根因

用候选规则 A 重编 76 项时，`b5_string` 从 45 ms 变成 **2.5 s**（输出/校验和
正确）。这不是噪声：

| 指标（perf stat） | 改前 | A-only |
|---|---:|---:|
| cycles | 101.0 M | **5,592 M（55×）** |
| instructions | 177.0 M | 200.0 M（+13%） |
| branches | 30.5 M | 34.0 M |
| branch-misses | 18.8 k | 112 k |
| L1-icache-load-misses | 110 k | 1,427 k |
| resource_stalls.any | 30.8 M | 4,018 M |

反汇编定位到热函数（56% 采样落在 `0x4004e8`）：`__alloc`/`__free` 的
**xchg 自旋锁**：

```text
4004db: mov  $0x1,%r8d
4004e1: xchg %r8,0x1650(%rip)      # → [bss+8]（改前 0x401b38）
4004e8: test %r8,%r8
4004eb: jne  0x4004db
```

x86-64 ELF 的 `.bss` 布局是 `[bss+0]=堆游标 / [bss+8]=自旋锁 / [bss+16]=基址 /
[bss+24]=上限 / [bss+32..]=static_word`（`BSS_SIZE` 注释）。`.bss` 起点 = 代码+
rdata 的长度，**没有对齐保证**：

- 改前 b5：`.bss` 起点 `0x401b30`，锁在 `0x401b38`（mod 64 = 56，8 字节恰好装进
  一行）；
- A-only（代码多 3 字节）：锁在 `0x401b3b`（mod 64 = 59，8 字节跨到下一行）。

**跨缓存行的 locked RMW 是 split lock**：每次 `xchg` 被微码串行化（本机实测
单次数千周期），500k 次分配直接 55×。这是一个**历史缺陷**（与本次对齐改动无关，
只是被它暴露）：任何让 `.bss` 起点错开 8 字节的代码变化，都可能把运行时锁推到
跨行位置；只是在 76 项里 b5 恰好是重分配负载，才被肉眼看见。

### 5.2 修复：只在会跨行时补到 8 字节

`_compile_all` 的 ELF 布局（`real_bss = rdata_rva + len(rdata)` 之后）：

```text
if _cur_arch() == ARCH_A64 {
    if _a64_rt_used(arb, nfunc, RT_ALLOC) == 1 { real_bss = _align_up(…, 8) }
} else {
    if (real_bss + 8) % 64 > 56 { real_bss = _align_up(real_bss, 8) }
}
```

- 判据用编译期已知的 `real_bss`，**只有锁会跨 64B 行时才补 0..7 字节**；
  不跨行的程序 `.bss` 位移与改前逐字节相同；
- 补的字节落在 `filesz..memsz` 的零填充区，`build_elf` 既有的
  `bss_sz + real_bss - rdata_rva - len(rdata)` 表达式自动把它算进 `p_memsz`；
- A64 分支是**等价重排**（原条件 `arch==A64 && alloc_used`），A64 产物不变
  （§6.3 实测 0/425）；
- 该修复同样消掉了「static_word 在非 8 对齐 bss 上做原子操作」的潜在风险
  （A64 的 `ldaxr/stlxr` 要求自然对齐；x86 只是 split-lock 风险）。A64 上
  `static_word` + 原子而无 `alloc` 的组合仍可能非对齐，属**未覆盖边界**
  （见 §7）。

修复后 b5：45.4→**44.9 ms**（min-of-5，改前 45.39），A-only 的 2.5 s 消失。

## 6. 验证

### 6.1 自举不动点

用前一版编译器做三次冷编（源码 = rebase 后 master + 补丁）：

```text
q1 = build(src)  q2 = q1(src)  q3 = q2(src)
q1 == q2 == q3   md5 1b79c086dc02acf2a811f9f03abf58f8（1,785,344 B）
```

（rebase 前的同源验证：`dee1a709…`，q1==q2==q3 同样成立。）

### 6.2 正确性门禁（真实输出）

| 门禁 | 结果 | 备注 |
|---|---|---|
| `tests/qlmc_test.py --qlmc <候选>` | **766 通过 / 0 失败** | 含 IR/诊断/负向/并行确定性等结构断言 |
| `tests/elf_diff.py`（worktree + 候选） | **301 通过 / 4 跳过 / 0 失败**（305/305） | stage-0 native vs qlmc ELF |
| `tools/dev/check_bad.py` | 107 个负向用例全部两侧按预期拒绝 | 41 条两侧正文逐字相同 |
| `tools/dev/check_cases.py --strict --max-gap 108` | PASS（104 个已知缺口 ≤ 108） | 无新增缺口 |
| `tools/dev/check_docs.py` | PASS | 本报告在 check_docs 下无过期断言/单一来源违规 |
| `tools/dev/backlog_gen.py --check` / `backlog_status.py` | PASS | 未改 docs/BACKLOG |

### 6.3 A64 产物红线

同一批 425 个夹具（`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`），
参考编译器 vs 候选编译器各编一次 `--target arm64`：

```text
total=425  same=246  changed=0  reject_both=179  mismatch_status=0
```

**changed = 0**：本补丁不触及 A64 发射器与 A64 的 bss 分支语义。

### 6.4 产物爆炸半径与归因

- **master 自身改动**（task-96 A64 syscall / zerobar OP_ZERO）对 76 项 x86-64 ELF
  基准产物影响：**0/76 变** → 本报告的性能结论可与 `PERF-HEAD-AUDIT` 的
  90fd904b 数据对齐；
- **本补丁（x86-64 ELF）**：**39/76 变**（对照组同源、只差本补丁）。变化全部是
  `ALIGN` 的 nop 填充量/位置或 `.bss` 位移，**没有指令语义变化**；39 项的
  stdout+rc 在 A/B 中全部一致（bench 的校验和门禁）。
- **本补丁（x86-64 PE）**：循环对齐规则同样作用于 PE 发射器，直接构建口径
  （`--target win --no-bounds-check`，未套逐基准覆盖）**42/76 变**；`.bss`
  防护不涉及 PE（PE 的 `.bss` 按 0x1000 节对齐，天然 8 对齐）。PE 的运行语义
  由 win 套件（`tests/run_win_tests.py`，Linux+wine 332 通过/0 失败口径）与
  最终 gate 覆盖。
- **A64**：0/425 变（§6.3）。

变化项（39，按基准名）：`b1_int b4_array b5_string b7_sort b9_json b11_nqueens
b12_gcd b16_leibniz b17_bubble b18_insertion b23_lcs b26_maxsub b27_sieve
b28_matrix b32_io_write b36_call b37_swap b38_prime b39_hash_open
b42_matrix_transpose b43_gcd_lcm b44_stack_sim b48_sum_matrix b50_permute
b54_merge_sort b56_sieve_opt b57_pow_mod b59_mat_vec b61_cache_scan
b65_random_walk b68_bit_matrix b70_lin_search b72_sort_insert b75_fib_matrix
b76_io_line b81_bit_reverse b82_array_fill b84_pair_swap b86_matrix_diag`。

其中 `.bss` 防护单独造成的（参考编译器与「只加 bss 防护」的编译器对比）是
5 项：`b36_call b38_prime b42_matrix_transpose b61_cache_scan b72_sort_insert`；
其余变化来自循环对齐规则。

### 6.5 性能 A/B（同机交替，逐二进制）

方法：参考编译器与候选编译器各自编出基准 ELF；**同一二进制交替执行**
（A/B/B/A 或 H/B/B/H 轮换）、单核 `taskset`、每轮 min-of-N（N=3/5/7 按量级）、
多轮取中位。`/tmp/b9task/ab_result.json`（全量 76 项）与 `/tmp/b9task/ab3.py`
（重点项复测）。

关键结论：

| 基准 | 参考（ms） | 候选（ms） | Δ（中位 / 最小） | 判定 |
|---|---:|---:|---:|---|
| `b9_json` | 13.26–14.13 | 11.91–12.69 | **−12.7% / −10.2%** | 回归修复（多次复测稳定） |
| `b61_cache_scan` | 3.51 | 3.43 | −3.8% / −2.4% | 小幅改善 |
| `b68_bit_matrix` | 1.92 | 1.69 | −3.7% / −11.7% | 改善（µs 级波动大，方向一致） |
| `b23_lcs` | 6.96 | 6.67 | −3.5% / −4.2% | 小幅改善 |
| `b28_matrix` | 33.83 | 33.02 | −3.5% / −2.4% | 小幅改善 |
| `b4_array` | 19.44 | 18.99 | −3.5% / −2.3% | 小幅改善 |
| `b16_leibniz` | 39.49 | 38.23 | −3.3% / −3.2% | 小幅改善 |
| `b39_hash_open` | 24.98–26.96 | 24.57–27.25 | −1.7% … +1.1%（两轮相反） | 噪声；perf stat instructions −0.16%、cycles 无退化 |
| `b84_pair_swap` | 2.01–2.58 | 2.07–2.81 | +2.3% … +9.1%（四次不同） | **非真实**：perf stat 全程序 cycles/instructions 持平（32.2–33.4 M vs 32.4–33.6 M、34.0 M 相同） |
| `b72_sort_insert` | 21.11 | 21.13 | +0.1% / +0.1% | 噪声 |
| `b5_string` | 44.1–45.4 | 44.9 | +0.7%（min） | 持平（bss 防护生效，见 §5） |

**判定规则**（避免共享机噪声导致假红）：
1. 产物字节相同的项 ⇒ 机器码相同 ⇒ 差异必为测量噪声（b10/b13/b53/b67/b75 等
   多属此类）；
2. 产物不同的项用 `perf stat` 复核全程序 cycles/instructions：持平即不判退化
   （b39/b84/b42 已复核）；
3. µs 级项（b10/b48/b75/b86 等，C 侧 <0.5 ms）只报数不判红（与 PERF-HEAD-AUDIT
   同口径）。

**结论：无确认的 >3% 性能退化**；b9 的 −10.2% 是本补丁的主收益，另有若干
−2%~−12% 的小幅改善项（多数在噪声区间内，方向一致）。

（附带：官方 `perf_vs_c.py --passes 2` 合入态表见 §6.6；共享机 loadavg 4–10，
跨趟绝对耗时不可横比，只作同趟 Q/C 参考。）

### 6.6 官方两趟表（`perf_vs_c.py --passes 2 --reps 5`）

完整表见本分支 `docs/reports/PERF-R2-B9ALIGN.md`（由 perf_vs_c 生成；编译器
md5 `1b79c086…`、sha256 `7be86909…`，源码 `75c59640`）。要点：

- **76/76 项有效**，两趟 × min-of-5，四路校验和全等；比值中位 **1.07×**、
  几何 **1.08×**；≤1.10× 40 项；>2× 仅 2 项（b3 2.42×、b77 2.26×）。
- **b9_json**：Q **12.131 ms**、Q/C **1.316×**（改动前 14.091 ms / 1.464×；
  v5.59 基线 12.22 ms / 1.315×）—— 回归消除、回到 v5.59 档。
- 该表里相对「改动前单趟」比值变差 >5% 的 7 项（b11/b49/b69/b82/b84/b87/b71）
  经逐项核对**全部是 C 侧跨趟漂移**（同一项 Q 反而更快），例如
  b49：Q 1.780 vs 1.784 ms 持平、C 1.172 vs 1.261 ms（C 侧快 7%）；
  b82：Q 25.48 vs 25.78（更快）、C 24.74 vs 26.92（C 快 8%）；
  b87：Q 76.42 vs 77.69（更快）、C 76.99 vs 82.45（C 快 7%）。
  唯一 Q 略慢的是 b84（2.077 vs 2.017 ms，+3%），其全程序 perf stat 的
  cycles/instructions 与参考一致（§6.5），按噪声处理。
- 口径提醒：本表两趟在共享机 loadavg 5–10 下采集，**只作同趟 Q/C 参考**，
  不跨报告横比绝对耗时；逐项判定以 §6.5 的同二进制交替 A/B 为准。

## 7. 未覆盖边界 / 未做

1. **A64 的 static_word/原子无 alloc 组合**：A64 分支仍只在 `RT_ALLOC` 使用时
   对齐 bss；纯 `static_word` + `atomic_add` 且无堆分配的程序可能拿到非 8 对齐
   的 bss，`ldaxr/stlxr` 对自然对齐有要求 → 潜在 A64 正确性问题。**已单开
   task-105**（`A64 .bss 非 8 对齐时 static_word/原子操作的自然对齐风险`）；
   本分支按 Lead 指示**不改 A64**（会改 A64 产物，必须 qemu/执行级 A/B）。
2. **PE 侧 bss**：PE 的 `.bss` 是 `SECT_ALIGN=0x1000` 对齐，天然 8 对齐，未改。
3. **`.bss` 内其它 8 字节全局**（cursor/base/limit/static_word/clock）在 x86 上
   仍可能非 8 对齐；本修复只保证自旋锁不跨行。`atomic_add` 作用到 static_word
   的跨行场景未修（x86 上属性能坑，不是正确性问题）。
4. **对齐敏感性的本质**：任何改变代码尺寸的合入都可能再次移动 b9 的落点；
   本修复把「16 对齐的坏落点」换成「8 对齐的好落点」，**不保证** future codegen
   变化后 b9 仍保持；若再次回归，先看 §2 的 la 档位表与 perf stat，而不是继续猜。
5. **未新增夹具**：两处规则只改 nop/地址，不改变可观察语义；用 bench 校验和 +
   qlmc_test/elf_diff 覆盖。若要做结构性回归，建议在 `tools/dev/asm_audit.py`
   一类工具里加「bss+8 不跨 64B 行」的静态检查，而不是加运行时夹具。
6. **未改文档/CHANGELOG/VERSION**：按仓库分工由最终发布收口任务统一更新；
   本报告只记录实测。

## 8. 合入建议

- **Lead 决定（2026-12-15）：两处一起合**（bss 防护作为独立历史缺陷进本版；
  b9 是本任务目标）。A64 static_word 对齐风险不在本分支改，已单开 task-105。
  若只合修复一，会重新暴露 b5 的 55× split-lock 悬崖；只合修复二则不修 b9。
- 备选方案（未被采用，留档）：只合修复二（bss 防护独立、窄、可先合），b9
  保留已知红。修复一（对齐降档）改 39/76 产物字节、收益集中在 b9（−10%）与
  少数小改善；Lead 判定「两处一起合」。
- 合入顺序：与 task-96/98/101/103 同改 `qlmc.qma`，本补丁区域
  （`_emit_ir` OP_ALIGN + `_compile_all` 的 ELF bss 布局）与它们不重叠，rebase
  到 master 后无冲突（本次已在 `75c59640` 上 rebase 验证）。**本分支 rebase
  之后 master 仍会前进，合并前请以最新 master 再 rebase 一次**：补丁只依赖这
  两处上下文，后续合入未触及该区域则自动生效。
- 合入后需由发布收口任务按标准链重建 `build/qlmc.exe`（stage-0 → s1 → s2 →
  s3，判 s2==s3），并跑 24 项 gate_all。

## 9. 复跑命令

```bash
# 编译器（本机用前一版 qlmc 冷编三次验证不动点）
cd /root/Quelmara/wt-b9align
wine /tmp/b9task/qlmc_q1R.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b9task/q1.exe
wine /tmp/b9task/q1.exe            build bootstrap/qlmc/qlmc.qma --target win -o /tmp/b9task/q2.exe
cmp /tmp/b9task/q1.exe /tmp/b9task/q2.exe

# b9 对齐档位与 A/B
WINEDEBUG=-all wine /tmp/b9task/qlmc_q1R.exe build bench/speed/quelmara/b9_json.qma \
  --target elf --heap-mb 512 --loop-align 16 --no-bounds-check -o /tmp/b9task/b9_new.elf
python3 /tmp/b9task/ab3.py        # 参考 vs 候选交替 A/B（重点项）

# 正确性门禁
python3 tests/qlmc_test.py --qlmc /tmp/b9task/qlmc_q1R.exe
python3 tests/elf_diff.py

# A64 产物红线（参考 vs 候选；425 夹具）
BASE=/tmp/b9task/qlmc_ref.exe NEW=/tmp/b9task/qlmc_q1R.exe python3 /tmp/b9task/a64ab.py

# 官方全量性能表
python3 tools/dev/perf_vs_c.py --qlmc /tmp/b9task/qlmc_q1R.exe --passes 2 --reps 5 \
  --out /tmp/b9task/perf_R2 --report /tmp/b9task/PERF_R2.md
```
