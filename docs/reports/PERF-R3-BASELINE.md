# PERF-R3-BASELINE —— 对拍 v5.65.3 冻结基线（78 项）：当前编译器 PASS，热点清单 17 项

> 分支 `perf3`（worktree `/root/Quelmara/wt-perf3`），起点 master `b9f9594d`。
> 本文所有数字来自本机单次门禁实跑（命令、原始 JSON、日志见 §6），没有手写读数。
> 冻结基线文件 `bench/perf_vs_c_baseline.json` **未改动**（本次任务禁止 `--update` 重冻）。

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 门禁命令 | `python3 tools/dev/perf_gate.py --qlmc build/qlmc.exe --json-out /tmp/perf3/gate.json` |
| 结论 / 退出码 | **PASS / 0** |
| 计数 | `total=78 ok=71 improved=4 suspect=1 fail=0 undecided=0 size_fail=0 retested=1 algorithmic=2 env_noisy=0` |
| 比值中位 | **1.042×**（基线 1.073×） |
| 比值几何均值 | **1.040×**（基线 1.051×） |
| ≤1.10× 项数 | 42 / 76 |
| **>1.25× 热点** | **17 项**（清单见 §3） |
| 最大缺口 | `b89_grid_recursion` **3.159×**（基线 3.082×） |
| 本次编译器 | `build/qlmc.exe` md5 `b42a01e5eda9c2c56114adade209214c` / sha256 `c4671f63…` / 1,996,288 B |
| 基线编译器 | sha256 `21ccaf27937d8e2cfb762fc199ddb5bc615b81e04edeebcc222429f8144339b1` / md5 `ddf3c9b0…` / 1,965,568 B |
| 身份差异处置 | **只提示「编译器已更新」，不 SKIP、不重冻**（理由见 §1） |
| 点名项 | 1 项 **SUSPECT**：`b84_pair_swap`（1.20×→1.38×，Δ **+15.1%**，复测合并 4 趟仍 +15.1%、合并漂移 26.2%，落在 10–20% 存疑带）；**0 项真实回归** |
| 改善项（参考，不作结论） | `b68_bit_matrix` −23.5%、`b52_io_scan` −20.5%、`b55_hash_chain` −15.1%、`b86_matrix_diag` −14.4% |
| 产物体积 | 570,781 B（基线 571,124 B，Δ −0.06%），逐项超阈值 0 |
| 噪声 | 本次两趟漂移 中位 2.1% / p90 10.1% / 最大 23.4%（噪声闸 p90 ≤20% 通过） |
| 起跑 loadavg | `3.21 3.48 3.24`（空载窗口，硬闸 8） |
| 测量耗时 | 约 12 分钟（09:22→09:34 UTC） |

**一句话**：当前编译器对冻结基线**没有真实回归**；递归两项（b89 3.16×、b88 2.91×）仍是最大的
系统性缺口，且**与基线记录同量级**（不是新退化）。热点集中在中位 1.04× 之上的一小簇访存/递归
+ 分支密集项。

---

## 1. 基线身份差异为什么不算 SKIP

冻结基线 `env.qlmc_sha256 = 21ccaf27…`（v5.65.3 发布编译器），本次编译器是 `c4671f63…`
（md5 `b42a01e5…`，v5.67.x 之后的 master）。两者不同是**正常且预期**的：

1. **`perf_gate` 的判据是「逐项比值对冻结基线」，不是「编译器字节相同」**。它把编译器身份
   只写进环境块并打印一行提示：

   ```
   基线：qlmc sha256 21ccaf27937d8e2c…  md5 ddf3c9b0ec9a4b3b647e1354def68bcb
   本次：qlmc sha256 c4671f63b617e78b…（编译器已更新）
   基线 gcc：gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0；本次 gcc：同上
   ```

2. **真 SKIP 的触发条件只有口径不一致**（`SKIP` 会给 `env_noisy` 或不比）：CPU 型号 / 核数 /
   gcc 版本 / 平台 / 机器型号不同。本次这几项与基线**逐字段相同**（Intel Xeon D-1581、24 核、
   9,933 MB、`gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0`、Linux x86_64）；`env_noisy=0`。

3. 本次逐项判定用的是**冻结基线的 Q/C 比值**作参照，所以「b89 3.159× vs 基线 3.082×
   （Δ +2.5%）」读作「与基线同量级、无回归」，不是「比基线编译器差」。

4. **不重冻**是实现纪律（本任务硬性要求）：重冻会掩盖待判回归，也会让本轮优化的收益无法
   用同一参照系衡量。本轮所有优化验收都用 **A/B 同轮对拍**（`ab_bench.py` 双编译器 + `b37_swap`
   哨兵）+ min-of-5 绝对值，而不是看 Δratio 的绝对值。

---

## 2. 本次门禁的原始口径

| 项 | 值 |
|---|---|
| 协议 | 2 趟 × min-of-5；`bench/speed/run.py --langs quelmara c --require-complete --no-bounds-check` |
| 合并值 | 两趟各自 min-of-5 的最小值再取最小；`ratio = 合并Q / 合并C` |
| C 侧 | `gcc -O2`，无 `-march=native` |
| algorithmic 排除 | `b3_recursion`、`b77_rec_fib`（binrec `c==1` DP 化后 Q/C 无跨语言意义），只判校验和/编译/退出码 |
| 阈值 | 噪声带 <10% · 存疑 10–20% · 真实回归 ≥20% · 噪声闸两趟漂移 p90 ≤20% · 体积 ≤10%/项 |
| 微秒档 | C 侧 <500 µs 的项判据放宽到 50%（代表项：b10/b86/b75/b33/b52） |

统计分布（76 项非 algorithmic）：≤1 有 31 项、≤1.10 有 42 项、≤1.25 有 59 项、≤1.50 有 74 项、
≤2.00 有 74 项、>2.00 只有 b88/b89 两项。

---

## 3. 热点清单（>1.25× 全部 17 项）

按 Q/C 降序。`漂移` = 本次两趟 Q 侧相对漂移（取 Q、C 较大者）。

| # | 基准 | Q/C | Q (ms) | C (ms) | 漂移 | 基线 Q/C | Δratio | 类别 / 观察 |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1 | `b89_grid_recursion` | **3.159×** | 10.670 | 3.378 | 1.9% | 3.082× | +2.5% | 递归：二维双递归；**递归体被两层自内联展开成 6 个调用点**，每个操作数经帧槽 |
| 2 | `b88_tree_recwalk` | **2.911×** | 123.980 | 42.588 | 4.0% | 2.873× | +1.3% | 递归：后序树遍历，每节点 2 次调用 + 3 次访存 |
| 3 | `b9_json` | 1.472× | 13.736 | 9.333 | 1.0% | 1.444× | +1.9% | 字节/字符串处理，分支密集 |
| 4 | `b54_merge_sort` | 1.447× | 16.728 | 11.562 | 3.5% | 1.336× | +8.3% | 数组归并（内循环拷贝） |
| 5 | `b23_lcs` | 1.440× | 4.873 | 3.384 | 1.2% | 1.559× | −7.6%（改善） | DP 逐格；内层已是 CMOV 形态，**gap 主要在逐行回拷段的向量化前置检查** |
| 6 | `b86_matrix_diag` | 1.402× | 0.0206 | 0.0147 | **54.1%** | 1.638× | −14.4%（改善） | 20 µs 级；**协议噪声主导**，见 §4.2 |
| 7 | `b84_pair_swap` | 1.380× | 1.864 | 1.350 | 15.3% | 1.201× | **+15.1%（SUSPECT）** | 结构体对交换；本轮唯一存疑项 |
| 8 | `b10_ackermann` | 1.367× | 0.0012 | 0.0009 | 2.8% | 1.396× | −2.1% | 递归 + 常量比较（微秒档，判据 50%） |
| 9 | `b75_fib_matrix` | 1.355× | ~0.0006 | ~0.0004 | — | 1.259× | +7.6% | 2×2 矩阵乘（微秒档） |
| 10 | `b4_array` | 1.340× | 16.866 | 12.582 | 0.9% | 1.274× | +5.2% | 线性数组遍历累加 |
| 11 | `b22_knapsack` | 1.335× | 0.777 | 0.582 | 2.0% | 1.325× | +0.8% | DP 二维访存 |
| 12 | `b40_binary_search` | 1.332× | 94.938 | 71.261 | 1.1% | 1.298× | +2.6% | 二分查找（分支不可预测） |
| 13 | `b65_random_walk` | 1.329× | 5.863 | 4.410 | 2.3% | 1.409× | −5.7% | 随机访存 / 索引运算 |
| 14 | `b56_sieve_opt` | 1.270× | 22.171 | 17.452 | 1.9% | 1.243× | +2.2% | 筛法内循环 |
| 15 | `b78_sum_digits` | 1.262× | 10.788 | 8.545 | 1.0% | 1.246× | +1.2% | 取模/整除密集 |
| 16 | `b74_accum_poly` | 1.262× | 32.853 | 26.032 | 1.6% | 1.254× | +0.6% | 浮点累加多项式 |
| 17 | `b72_sort_insert` | 1.250× | 21.169 | 16.930 | 3.6% | 1.241× | +0.7% | 插入排序内循环 |

几点读法（避免把测量伪影当代码差距）：

- **b89/b88 是唯一的「>2×」簇**，且两者 Δratio 都只有 +1~3%（在噪声带内）——它们是
  **长期存在的代码生成缺口**，不是本轮引入的回归。§4.1 给出反汇编证据。
- **b86 的 54.1% 两趟漂移**直接把它的 Δratio 打进噪声（见 §4.2 与 `B86-REGRESSION-REPORT.md`
  的自对拍分布 −11.0%…+25.8%）。
- **b84 是本轮唯一 SUSPECT**：+15.1% 在 10–20% 带内、复测 4 趟合并仍 +15.1%，但**合并漂移
  26.2%** 且基线侧漂移已 13.0%。按口径保留存疑、不 FAIL；它不在本轮优化目标内。

---

## 4. 反汇编对照要点（b89 / b88 / b23 / b86）

抓取方式（本机实跑）：

```bash
export WINEDEBUG=-all
FLAGS="--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check"
wine build/qlmc.exe build bench/speed/quelmara/b89_grid_recursion.qma -o /tmp/perf3/b89q.exe $FLAGS
wine build/qlmc.exe irdump bench/speed/quelmara/b89_grid_recursion.qma paths
# qlmc 产物是单 PT_LOAD、VA 0x400000、无 section 表的 flat ELF：
#   先按 ELF 程序头切出 text 段，再
objdump -D -b binary -m i386:x86-64 -M intel --adjust-vma=0x400000 b89q.bin > b89q.dis
# C 侧
gcc -O2 -I bench/speed/c bench/speed/c/b89_grid_recursion.c -o b89c && objdump -d -M intel b89c
```

### 4.1 b89 / b88：递归差距**主要是「递归体被两层自内联展开」**

`b89` 的 `paths(r,c)` 只有 4 行。qlmc 编出来的 `paths` **不是**一个函数体，而是把
`return paths(r-1,c) + paths(r,c-1)` 展开两层得到的**分段流水线**：`paths` 主体里出现
**6 个 `call 0x400d80`（自调用）调用点**、**4 段重复的基例测试**，且每个操作数都经帧槽往返：

```
# qlmc，paths 主体（节选，0x400de5 起）
400dea: lea    r8,[r15-0x1]
400df1: mov    r13,r14
400df4: mov    QWORD PTR [rbp-0x18],r8      ; ← 实参落帧槽
400dfb: test   r13,r13
400dfe: je     0x400e14
400e04: mov    rcx,QWORD PTR [rbp-0x18]     ; ← 再从帧槽读回
400e0b: test   rcx,rcx
400e0e: jne    0x400e24
400e14: mov    QWORD PTR [rbp-0x8],0x1      ; ← 基例返回值也经帧槽
400e1f: jmp    0x400e6b
400e24: mov    r8,QWORD PTR [rbp-0x18]      ; ← 第三次读
400e2b: sub    r8,0x1
400e2f: mov    rcx,r13
400e32: mov    rdx,r8
400e35: call   0x400d80                     ; paths(r-1,c)
400e3a: mov    QWORD PTR [rbp-0x88],rax     ; ← 结果落帧槽
400e41: lea    r8,[r13-0x1]
400e48: mov    rcx,r8
400e4b: mov    rdx,QWORD PTR [rbp-0x18]
400e52: call   0x400d80                     ; paths(r,c-1)
400e57: mov    r8,rax
400e5a: mov    rax,r8
400e5d: add    rax,QWORD PTR [rbp-0x88]     ; ← 从帧槽取回再相加
```

对照 `gcc -O2`（`paths` 保持单函数体，参数全程在 `rdi/rsi` 与 callee-saved 寄存器里，
两条递归调用之间零 spill）：

```
1200: test   rdi,rdi
1203: je     1537                 ; r==0 → 1
...
120b: push r14 / 120d: mov r14,rsi / push r13,r12,rbp,rbx / sub rsp,0x78
      （主出来一整套寄存器分配，调用点在 rdi/rsi 直传，返回和直接 add）
```

对 **b88**（`walk(flat,i)` 每节点 3 次 `flat.get` + 2 次自调用）同理：递归体被展开后
`flat`/`i`/`l`/`r`/`val` 全部走帧槽。

**判定：这是调用约定 / 帧分配 + 递归展开的代码生成问题，不是「C 有特别优化」。**
可验证的推论（本轮据此立项，验收见 `PERF-R3-OPTIMIZE.md`）：

- 现有的 `--no-rec-inline` 开关（`_no_rec_inline()`，`SW_TARGET` bit 18）能关掉这层自内联，
  用于分离「内联展开」与「帧槽分配」两份代价；
- 若关闭后 b89 变快 → 内联的**代价 > 收益**（展开体没有做值编号/常量传播，只放大了
  帧槽流量），说明问题在展开体的**寄存器分配**而不是展开本身；
- 若关闭后变慢 → 说明展开本身有利，问题纯在帧槽/序言。

### 4.2 b86：访存类缺口的「干净样本」，但协议噪声主导

qlmc 的计时循环（`main`，16 B 对齐，`0x400fb0` 起）**5 条指令**：

```
400fb0: imul   r9,r14,0x3e8      ; r*n  —— 每次迭代重算
400fb7: add    r9,r14            ; +r
400fba: mov    r9,[r8+r9*8+0x0]  ; a[r*n+r]
400fc2: mov    rax,[rbp-0x50]    ; sum 在帧槽
400fc9: add    rax,r9
400fcc: mov    [rbp-0x50],rax    ; 写回帧槽
400fd3: add    r14,0x1
400fd7: cmp    r14,0x3e8
400fde: jl     0x400fb0
```

`gcc -O2` 的同一循环**3 条指令**（归纳变量强度削减：`rbx += (n+1)*8`）：

```
1150: add    rbp,[rbx]
1153: add    rbx,0x1f48          ; 0x1f48 = 5000*8 = (n+1)*8
115a: cmp    rbx,rax
115d: jne    1150
```

即 qlmc 每迭代多付 **`imul` + 帧槽洗牌（2 条）+ 循环余量 6 条**。IR 层证据（`irdump`）：

```
115  BINI   dst=83(r8)  a=80 b=5 imm=1000   ; r*1000 —— 归纳变量未强度削减
116  ADD    dst=82(s13) a=83 b=80           ; +r
117  JCMPVLEN ...                            ; 长度检查（--no-bounds-check 下仍发）
126  LOADD  dst=87(r8)  a=4                 ; 每轮重新加载 a 的数据指针
128  LOADX  dst=89(r8)  a=87 b=82 imm=0
129  ADD    dst=78(r6)  a=78 b=89           ; sum
```

**但 b86 只有 ~20 µs、两趟漂移 54.1%**：单靠这次门禁数据无法定档。`B86-REGRESSION-REPORT.md`
已用「同一份字节的编译器自对拍 5 次」量化其 Δratio 分布为 **−11.0%…+25.8%**，与本轮 −14.4%
完全重叠 ⇒ **本轮 b86 数字按噪声处理，不下结论**；要改它必须先 `perf_selfcontrol` 定档。

### 4.3 b23：逐格内层**已经追平 C**，gap 在「逐行回拷段」

qlmc 逐格内层（`0x4011d0` 起，12 条）：

```
4011d0: imul   r8,r13,0xb        ; c*11
4011d7: add    r8,0x5            ; +5
4011db: mov    r9,r8
4011de: and    r9,0x3            ; %4 已用 AND（divc-inplace 生效）
4011e2: mov    rax,[rbp-0xb0]    ; av（行首算一次，帧槽）
4011e9: cmp    rax,r9
4011ec: jne    0x40120b
4011f2: mov    r8,[rbx+r13*8-0x8]   ; prev[c-1]
4011fa: add    r8,0x1
4011fe: mov    [r15+r13*8+0x0],r8   ; cur[c]
401206: jmp    0x40122a
40120b: mov    r8,[rbx+r13*8+0x0]   ; prev[c]
401213: mov    r9,[r15+r13*8-0x8]   ; cur[c-1]
40121b: cmp    r8,r9
40121e: cmovg  r9,r8                ; CMOV 形态已成立（IR 221 OP_CMOVC）
401222: mov    [r15+r13*8+0x0],r9
```

对照 `gcc -O2` 的同一内层（10 条，含 `xor rdx,rcx; and edx,3` 的技巧）：

```
119d: mov  rdx,rbp / 11a0: xor rdx,rcx / 11a3: and edx,0x3 / 11a6: je 1180
11a8: mov  rdx,[rbx+rax*8-0x8] / 11ad: mov rsi,[r12+rax*8]
11b1: cmp  rdx,rsi / 11b4: cmovl rdx,rsi / 11b8: jmp
1180: mov  rdi,[r12+rax*8-0x8] / 1185: lea rdx,[rdi+0x1] / 1189: mov [rbx+rax*8],rdx
```

⇒ **逐格段两者同量级**（qlmc 多 2 条，主要是 `bv` 的 `imul` 与 `av` 的帧槽读）。
真正的差距在**逐行回拷段**：`gcc` 直接 `call memcpy`（`11c9`，每次 1501×8 B），
qlmc 则把它编成**带完整向量化前置检查的 16 字节拷贝**（`0x40123a`–`0x4013ff`，
`test`/`cmp r8,0x2`/`movabs 0x4000000000000` 等 ~50 条守卫 + 4×16 B 展开 + `rep movsb`
回退）。1500 行 × 这些守卫 ≈ 可观测的额外开销。

⇒ b23 的可行方向是**「整行拷贝走已有的 mem_copy 路径」或削掉向量化守卫的前置检查**，
而不是 §7.1 点名的 `and` 就地 / divc 复用 / CMOV 形态 —— **那三条本轮实测已经到位**。

---

## 5. 噪声口径（本轮所有判定的噪底）

| 场景 | 噪底 | 来源 |
|---|---|---|
| 门禁整体（76 项两趟漂移） | 中位 2.1% / p90 10.1% / 最大 23.4% | 本次门禁 `summary.json` |
| 冻结基线自身两趟漂移 | 中位 2.8% / p90 12.3% / 最大 39.1% | 基线 `noise` 块 |
| 单项 A/B（`ab_bench.py`，同核交替，min-of-9） | **±3–5%**；A/A 自比典型 1.03× | `B86-REGRESSION-REPORT.md` §2.2 |
| 20 µs 级微基准（b86/b10/b75） | Δratio **−11.0%…+25.8%** | 冻结编译器自对拍 5 次 |
| 判据档位 | <10% 噪声内 · 10–20% 存疑 · ≥20% 真实回归 | `perf_gate` 阈值 |

纪律：**任何 <5% 的 A/B 结果都按噪声处理**，不作为合入依据；优化必须以「min-of-9 A/B
+ `b37_swap` 哨兵无 >5% 回归 + 自举不动点 + 全量 889 项」四条同时成立才算通过。

---

## 6. 原始证据

| 文件 | 内容 |
|---|---|
| `/tmp/perf3/gate.log` | 门禁完整输出（含身份对照行、逐项非 OK 表、`PERF_GATE_DETAIL`） |
| `/root/Quelmara/wt-perf3/build/perf_gate/summary.json` | 78 项 × 2 趟原始 `rounds_ns`/`checksum` |
| `/root/Quelmara/wt-perf3/build/perf_gate/PERF-GATE-RUN.md` | 门禁自动报告（全表 + 环境） |
| `/root/Quelmara/wt-perf3/build/perf_gate/PERF-VS-C.md` | `perf_vs_c.py` 的 78 项对照报告 |
| `/tmp/perf3/{b86q,b89q,b23q}.{exe,bin,dis}` | qlmc 产物反汇编（flat ELF 切 text 段后 objdump） |
| `/tmp/perf3/{b86c,b89c,b23c}` | `gcc -O2` 对照产物 |

## 7. 边界

- 本报告只做**对拍与证据**，不含任何编译器改动；b89/b88/b23/b86 的优化立项与验收在
  `PERF-R3-OPTIMIZE.md`。
- `b84_pair_swap` 的 +15.1% 存疑**未在本轮处理**（不在目标热点内），留给后续：它需要
  `perf_selfcontrol --only b84_pair_swap` 定档后再判。
- 门禁是单次运行的结论；SUSPECT/改善项的方向性数字不据此下因果结论（§5 噪底）。
