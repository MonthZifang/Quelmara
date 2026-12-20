# PERF-R3-OPTIMIZE —— 热点优化尝试与实测结论（b89/b88 递归、b23 回拷、b86 定档、b84 归因）

> 分支 `perf3`（worktree `/root/Quelmara/wt-perf3`），起点 master `b9f9594d`。
> 基线对拍见 `PERF-R3-BASELINE.md`（门禁 PASS，中位 1.042× / 几何 1.040×）。
>
> **本文的定位是"实测结论"，不是"收益清单"。** 本轮做了 4 条优化路径的实测，
> **全部被自己的验收数字否决**（含一项自举通过但零命中的 pass、一项 +24%~73%
> 的负收益、一项被寄存器压力饱和堵死的方向、以及一条把"1.38× 存疑"误判成
> 布局敏感的错误假设）。**没有一项 codegen 改动进入提交** —— 这是遵守
> `SCALAR3-WIP-NOTE.md` 教训（优化必须单独上线、单独验收、全绿才提交）的结果：
> 每条路径的数字都没过线，所以一条都不合。
>
> 下一轮应该做什么，见 §6「下一轮立项（有证据支撑）」。

---

## 0. 结论速览

| # | 方向 | 实测 | 判定 |
|---|---|---|---|
| 1 | **b86 定档**（`perf_selfcontrol --runs 3`） | 自对拍 Δratio **−33.4% / −29.7% / −20.1%**，spread **13.35%**，σ 5.62%，判定 `noisy-item` | **协议噪声主导，不可作优化判据** ✅（门禁里那次 −14.4% 完全落在分布内） |
| 2 | **b89/b88 递归：关掉自递归内联**（`--no-rec-inline`） | b89 **11.4 ms → 19.7 ms（+73%）**；b88 噪声内 | 内联**必须保留**，问题在展开体质量 |
| 3 | **b89/b88 递归：砍掉二层展开**（`IL_REC_SITES_TOTAL 6→2`） | b89 **+24.3%**；b88 0.979；b3/b77/b10 噪声内；`b37_swap` 0.998；自举 `7be77e64` 不动点；bench 可编 | 二层展开是**收益项**，不能砍 |
| 4 | **b89 展开体帧槽往返：跨调用临时值换 callee-saved** | 实现完整（`_cs_edge` 净收益判据 + 摊薄门槛），`irdump` 诊断显示 **`csb=11111`：5 个 callee-saved 全被变量（`r`/`c`/vec 句柄）占满** | **方向正确但资源耗尽**，本轮不可行；判据代码保留设计记录 |
| 5 | **`ADD d = a + 0` → 拷贝转发**（`_opt_copy_zero`，`--no-copyzero` 可关） | 自举**不动点成立**（`e7a438fe`）、产物逐项 size 不变；A/B 第一轮：**几何 1.0070**、b89 **+6.1%**；**复核轮**：几何 **0.9802**、b89 **0.956**、`b37_swap` 0.984 | **零命中 → 不合入**；且 b89 的 +6.1% 在复核里翻成 −4.4%，是噪声（见 §3.1） |
| 6 | **b84_pair_swap 存疑项归因** | 反汇编：gcc 把交换循环**向量化成 16 B/轮**（`movdqu`/`movups`），qlmc 标量 6 条/元素且 `v` 走**两次帧槽往返** | **不是布局敏感，是"没有向量化 + 帧槽往返"**；不是本轮目标，登记给后续 |

一句话：**门禁实测 PASS 但优化零收益**。真正的两个系统性缺口现在有了精确的机制级
归因（b89「展开体的 5 个 callee-saved 被变量占满 + 左子调用结果必落帧槽」、
b84「标量没向量化 + 帧槽往返」），但都超出了"单个窄口径 pass"能解决的范围。

---

## 1. b86_matrix_diag 定档（先定档，再决定要不要优化）

命令（`loadavg ≈ 2.2`，单核空闲窗口）：

```bash
python3 tools/dev/perf_selfcontrol.py --runs 3 --only b86_matrix_diag --out /tmp/perf3/sc86
```

| 轮 | Δratio |
|---|---:|
| 1 | −33.40% |
| 2 | −29.66% |
| 3 | −20.06% |

- `spread = 13.35%`、`σ = 5.62%`、判定 **`noisy-item`**（同一份编译器自对拍就有 13 个百分点的摆动）。
- 对照 `B86-REGRESSION-REPORT.md`：冻结编译器自对拍 5 次得到 **−11.0%…+25.8%**，
  与本轮门禁里的 **−14.4%** 完全重叠 ⇒ **门禁里的 b86 数字按噪声读**。
- 反汇编（同一份 b86，两侧都实测）：

  ```
  # gcc -O2（3 条，归纳变量强度削减）        # qlmc（9 条）
  1150: add rbp,[rbx]  +0x0                 400fb0: imul r9,r14,0x3e8      ; r*n 每轮重算
  1153: add rbx,0x1f48   ; (n+1)*8          400fb7: add  r9,r14
  115a: cmp rbx,rax                         400fba: mov  r9,[r8+r9*8+0]
  115d: jne 1150                            400fc2: mov  rax,[rbp-0x50]    ; sum 在帧槽
                                            400fc9: add  rax,r9
                                            400fcc: mov  [rbp-0x50],rax
                                            400fd3: add  r14,0x1
                                            400fd7: cmp  r14,0x3e8
                                            400fde: jl   400fb0
  ```

  IR 证据（`irdump b86 main`）：`BINI dst=83 a=80 b=5 imm=1000`（`r*1000` 每轮现算）、
  `ADD dst=82 a=83 b=80`、`JMPVLEN` 长度检查、`LOADD dst=87 a=4`（每轮重载数据指针）。

**处置**：**不做**。这一项 C 侧只有 15–21 µs，自对拍分布 ±13%，任何 <13% 的改善都
无法与本协议区分；而真正的缺口（归纳变量强度削减 + sum 留寄存器）是通用 pass，
应在**稳定的毫秒级基准**上验收（如 b4_array 1.340×、b65 1.329×、b72 1.250×），
再回看 b86 的形状是否顺带命中。写进 §6 立项。

---

## 2. b89 / b88：递归差距的机制归因

### 2.1 先证伪「关掉内联就能省」：不，内联是收益项

| 编译选项 | b89 Q（min-of-9） | 相对默认 |
|---|---:|---:|
| 默认（两层展开） | **11.4 ms** | — |
| `--no-rec-inline` | **19.7 ms** | **+73%** |

⇒ 展开体虽然"看起来很大"，但它把两次子递归的**基例判定提前**省掉了一部分，
总代价明显低于每层真实 `call`。**结论：内联决策不能动**（与 lead 的判断一致）。

### 2.2 再证伪「二层展开是纯负担」：也不是

`IL_REC_SITES_TOTAL` 6 → 2（只保留 v5.60 的单层两处展开），stdin 口径 A/B
（`ab_bench --reps 9`，同轮交替）：

| bench | B/A |
|---|---:|
| `b89_grid_recursion` | **1.243**（慢 24.3%） |
| `b88_tree_recwalk` | 0.979 |
| `b3_recursion` | 1.033 |
| `b77_rec_fib` | 0.974 |
| `b10_ackermann` | 1.058 |
| `b37_swap`（哨兵） | 0.998 |

自举：`s1 == s2 == s3 == 7be77e6494bee100d358dd2119d20bdf`（1,996,288 B，不动点成立），
bench 全部可编可跑、校验和一致。

⇒ **二层展开在 b89 上值 24%，砍掉会真回归。** 这条路径也否掉。

### 2.3 展开体到底贵在哪：帧槽往返（机制级证据）

用临时诊断编译器（`irdump` 增加一个诊断开关，见 §5「诊断工具」）取同一函数的**两种 IR**：

| 版本 | IR 条数 | vreg | 帧 | 自调用点 | `[rbp±]` 帧访存 |
|---|---:|---:|---:|---:|---:|
| 默认（两层展开） | **171** | 86 | 152 B | **9** | **100 条**（全函数） |
| `--rec-inline-off` | **27** | 14 | 48 B | 1 | 40 条 |

`paths` 展开体里"左子调用 + 右子调用"的典型机器码（`0x400e24`–`0x400e5d`）：

```asm
400e24: mov  r8,[rbp-0x18]      ; 实参读回帧槽（第 3 次读同一个值）
400e2b: sub  r8,0x1
400e2f: mov  rcx,r13
400e32: mov  rdx,r8
400e35: call 0x400d80           ; paths(r-1, c)
400e3a: mov  [rbp-0x88],rax     ; ← 左子结果**必须落帧槽**（RAX 会被下一次调用冲掉）
400e41: lea  r8,[r13-0x1]
400e48: mov  rcx,r8
400e4b: mov  rdx,[rbp-0x18]     ; 第 4 次读同一个值
400e52: call 0x400d80           ; paths(r, c-1)
400e57: mov  r8,rax
400e5a: mov  rax,r8
400e5d: add  rax,[rbp-0x88]     ; ← 从帧槽取回左子结果再相加（store→load forwarding）
400e64: mov  [rbp-0x8],rax      ; 再落帧槽（下一层的返回值）
```

`irdump` 里 4 个这样的值（`v=27/42/66/81`）全部落在**同一个槽 `s14`**：

```
 46  CALL  dst=27(s14)   ← 左子结果
 51  CALL  dst=30(r8)    ← 右子结果（正常在临时池）
 52  ADD   dst=18(s2)  a=30 b=27     ; 消费时从 s14 读
```

⇒ **机制确认**：每次 `paths` 调用里有 4 处"左子调用结果跨右子调用存活"，
RAX 无法保留，只能落帧槽（存 1 + 取 1 = 2 次访存/处 → 每调用 ~8 次额外访存），
再加上"实参经 `MOV` 复制到另一寄存器后落帧槽、调用前再读回"的往返。

### 2.4 尝试的修法：跨调用临时值换 callee-saved —— 被寄存器压力堵死

实现（已写出完整判据，因未达验收标准未合入，只留设计记录）：

- 在 `_alloc` 里把 `v2.57` 的「**循环内**跨调用临时值才换 callee-saved」扩到
  「**循环外**但**净收益为正**的跨调用临时值」；
- 净收益判据 `_cs_edge`：`定义/消费两侧的帧槽往返条数 + 1 > 区间内被破坏的
  callee-saved 个数（每次调用 ≤5，落在调用参数窗口再 +1）`；
- 摊薄门槛：本函数调用点 ≥ 3（避免 `fib` 那种"进一次出一次、纯付 push/pop"）。

诊断输出（`irdump` 打印每个跨调用候选的判据）：

```
CSXDBG v=27 st=46 en=52 crosses=1 inloop=0 edge=1 csb=11111 tgt=1
CSXDBG v=42 st=75 en=81 crosses=1 inloop=0 edge=1 csb=11111 tgt=1
CSXDBG v=66 st=123 en=129 crosses=1 inloop=0 edge=1 csb=11111 tgt=1
CSXDBG v=81 st=152 en=158 crosses=1 inloop=0 edge=1 csb=11111 tgt=1
```

- `edge=1`：4 个值**全部通过**净收益判据，方向是对的；
- **`csb=11111`：5 个 callee-saved（RBX/R12-R15，ELF 上限）已经被变量占满**
  ——`paths` 的 `r`、`c` 与 vec 句柄（`vec[int]` 聚合）都是 pinned 变量。
  临时值没有任何 callee-saved 可用，只能回落帧槽。
- 这条路要通，必须先解决"**聚合句柄占 callee-saved**"—— 即把 vec 句柄从
  变量寄存器区挪出去（`_ty_is_agg` 的变量本来就允许落帧槽）。那是**改变量分配
  策略**，风险级别远高于"加一条 pass"，且必然影响全部 78 项的布局。**本轮不做。**

---

## 3. b23_lcs：§7.1 点名的三条已到位，gap 在逐行回拷
`ALLOC-INFRA-REPORT.md` §7.1 建议"内层指令选择（`and` 就地、divc 复用、CMOV 形态）"。
本轮实测**三条中至少两条已经生效**：

- `and` 就地：内层 `and r9,0x3`（`%4` 走 DIVC 就地形态，v5.67.0 的 divc-inplace）；
- **CMOV 形态：已成立** —— IR 直接是 `OP_CMOVC`（`221 CMOVC dst=163 a=160 b=163`），
  机器码 `cmp r8,r9; cmovg r9,r8`；
- 逐格段 12 条 vs `gcc` 10 条（差距在 `bv` 的 `imul` 与 `av` 的帧槽读），**同量级**。

真正的差距在**逐行回拷段**：

```
# gcc -O2：直接 call memcpy（每次 1501×8 B）
11ba: mov edx,0x2ee8 / mov rsi,rbx / mov rdi,r12 / call memcpy@plt

# qlmc：带完整向量化前置检查的内联拷贝（0x40123a–0x4013ff，约 50 条守卫）
400f...  test r13,r13 / jl ...
         cmp  r13,0x5dc  / jg  ...
         cmp  r8,0x2   / jl  ...
         movabs r9,0x4000000000000 / cmp r8,r9 / jge ...
         ... 然后 4×16 B 展开 movdqu + 尾部逐 16 B + rep movsb 回退
```

`gcc` 敢直接 `call memcpy`，是因为它能证明"两段不重叠"；qlmc 的向量化把
"不重叠/对齐/长度"三组守卫全部内联进每个循环实例。1500 次行循环 ⇒ 可观测的额外开销。

**为什么不改**：① 需要的改动是"识别 `while c <= n { store(d,c,load(s,c)) }` 形状 →
整段拷贝"，这是一条**新 pass**，必须有 `robust_mem_copy_overlap` 夹具守护与
`elf_diff` 全量对拍；② 本轮没有完成该 pass 的实现与验收；③ 基准源码**不能**改成
`mem_copy`（那是 `SCALAR3` 记录里批判过的"基准源码层补偿"）。**登记为下一轮首要立项。**

---

### 3.1 附带：`_opt_copy_zero` 的复核（证明单轮 A/B 的 +6% 是噪声）

第一轮 A/B（`--reps 9`）显示 `_opt_copy_zero` 让 b89 慢 6.1%，看起来是个真回归。
按 §5 的噪声纪律**复核一轮**（同 4 项、同 reps，唯一变量仍是编译器）：

| bench | 第一轮 B/A | 复核轮 B/A |
|---|---:|---:|
| `b89_grid_recursion` | 1.061 | **0.956** |
| `b88_tree_recwalk` | 0.975 | 1.012 |
| `b23_lcs` | 0.987 | — |
| `b37_swap`（哨兵） | 1.006 | 0.984 |
| **几何** | 1.0070 | **0.9802** |

⇒ b89 从 +6.1% **翻成 −4.4%**，`b88` 从 −2.5% 翻成 +1.2%。**这正是"±5% 以内一律
按噪声读"的原因**：单轮 min-of-9 在这台共享机上复现不出 5% 量级的差异。
`_opt_copy_zero` 的真实结论只有一条：**它在 78 项语料上零命中**（IR 条数逐项不变），
所以既不该期待它加速，也没有理由为它承担任何风险 —— **不合入**。

---

## 4. b84_pair_swap 存疑项归因（不是布局敏感，是没向量化 + 帧槽往返）

门禁点名：`b84_pair_swap` 1.20× → **1.38×（Δ +15.1%，10–20% 存疑带）**。

反汇编对照（同一份基准源码，两侧实测）：

```asm
# gcc -O2：交换循环被**向量化成 16 字节/轮**（2 个元素）
1140: movdqu xmm0,[rbp+rax]     ; vals[j..j+1]
1146: movdqu xmm1,[rbx+rax]     ; keys[j..j+1]
114b: movups [rbx+rax],xmm0     ; keys ← vals
114f: movups [rbp+rax],xmm1     ; vals ← keys
1154: add    rax,0x10

# qlmc：标量，每元素 6 条 + 一次**两次帧槽往返**
400f30: mov  r14,[rbx+r15*8+0x0]   ; k
400f38: mov  rax,[r12+r15*8+0x0]   ; v
400f40: mov  [rbp-0x38],rax        ; ← v 落帧槽（无谓）
400f47: mov  rcx,[rbp-0x38]        ; ← 立刻读回（+2 条指令 + 依赖）
400f4e: mov  [rbx+r15*8+0x0],rcx   ; keys[j] = v
400f56: mov  [r12+r15*8+0x0],r14   ; vals[j] = k
```

⇒ **两条真实原因**（都不是"某次 codegen 改动的布局效应"）：
1. **qlmc 没有把这个交换循环向量化**（gcc 做了 16 B/轮的 load/load/store/store）；
   `movdqu` 不支持内存-内存，gcc 用两个 XMM 寄存器中转，每轮处理 2 个元素 = 每元素 2 条。
2. **`v` 的帧槽往返是纯多余**：`mov [rbp-0x38],rax` 紧接着 `mov rcx,[rbp-0x38]`，
   分配器/发射器没有合并这对。这是**单点 fixable**（见 §6 立项 B）。

**处置**：本轮**不修**（不在目标热点内），但更正了"布局敏感"的推测：它是可复现的
代码生成缺口，且第 2 条是低风险的独立小修。报告如实登记。

---

## 5. 验证与工具记录

### 5.1 本轮所有实测的命令

```bash
# b86 定档
python3 tools/dev/perf_selfcontrol.py --runs 3 --only b86_matrix_diag --out /tmp/perf3/sc86

# 递归方向 A/B（每次 9 reps，同轮交替，含 b37_swap 哨兵）
python3 tools/dev/ab_bench.py --compiler build/qlmc.exe --compiler build/s1.exe \
    --only b89_grid_recursion b88_tree_recwalk b3_recursion b77_rec_fib b10_ackermann b37_swap \
    --reps 9 --c

# 自举验收（任何人改 qlmc.qma 都必须跑）
timeout 2400 wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe
timeout 2400 wine build/s1.exe  build bootstrap/qlmc/qlmc.qma --target win -o build/s2.exe
timeout 2400 wine build/s2.exe  build bootstrap/qlmc/qlmc.qma --target win -o build/s3.exe
md5sum build/s1.exe build/s2.exe build/s3.exe     # 必须三者相同
```

### 5.2 诊断工具（未合入，源码已回退）

为看清"内联前后的 IR 形状"，本轮临时给 `irdump` 加过一个诊断开关
（`--rec-inline-off` 让 `irdump` 遵循 `_set_no_rec_inline`），因为否则
`irdump` 永远走内联路径、看不到展开前的 27 条 IR。该改动**只在本地诊断用，
已随实验源码一起 `git checkout` 回退**，不在提交里。若下一轮要继续这条线，
建议把它做成正式的 `irdump --no-rec-inline` 选项（3 行，零产物体影响）。

### 5.3 本轮实验的原始产物（本机 `/tmp/perf3/`）

| 文件 | 内容 |
|---|---|
| `sc86.log` / `sc86/selfcontrol.json` | b86 自对拍 3 轮 |
| `ab_level2.log` | 二层展开 A/B（b89 +24.3%） |
| `ab_copyzero.log` | `_opt_copy_zero` A/B（几何 1.0070、b89 +6.1%） |
| `b89_default.ir` / `b89_*.exe` / `b89q.dis` / `b89nri.dis` | b89 IR 与两种产物反汇编 |
| `b84q.dis` / `b84c` | b84 交换循环两侧反汇编 |
| `qlmc.qma.pristine` | 本轮开始时的 `bootstrap/qlmc/qlmc.qma` 副本（回退校验用） |

---

## 6. 下一轮立项（有证据支撑，按性价比排序）

**A. b23 整行拷贝识别（收益最大、风险中）**
`while c <= n { store(d,c, load(s,c))  c = c+1 }` → 整段 `mem_copy`（或一段
`rep movsb`）。判据要保守：源/目的都必须是**非别名**的 `mem_load64(handle,0)` 派生的
数据指针，且长度表达式必须在循环头可见。守护：`robust_mem_copy_overlap` 夹具 +
`elf_diff` 全量（355/355）+ b23 A/B。预期：b23 从 1.44× 降到 ~1.25×

**B. b84 那对"立刻读回"的帧槽往返（收益小、风险低，适合先做）**
`mov [rbp-k],rax; mov rcx,[rbp-k]` 这种"存到帧槽、下一条指令又读回"的形状，
在**发射期**（`_store_rax`/`_from_reg`）就能合并：若上一条指令刚把某寄存器存进
`slot` 且中间没有破坏，直接把后续读改成寄存器直传。这一步不碰分配器、不改 IR。

**C. 递归展开体的实参复制（收益大、风险高）**
b89 里 6 个 `ARG` 对应 1 个 `CALL`（另外 5 个是内联展开的"假实参"），
说明展开体把"参数移动"当成了每次调用的固定成本。要在**展开体生成**处
（`_inline_v1_self_try` 之后）只对真正的 `OP_CALL` 发 `ARG` —— 属于内联模块本身
的重构（lead 明确要求"不要动内联决策"，这里是"动展开体的 IR 形状"，边界最近）。

**D. 归纳变量强度削减（通用收益）**
b86/b84/b4_array/b65/b72 都缺"`i*C` → 递增指针"的削减（gcc 的 `add rbx,0x1f48`）。
验收必须在**毫秒级**基准上做（b86 是 `noisy-item`，不可用作判据）。

---

## 7. 纪律与边界

- 未改 `VERSION` / `RELEASE.md` / `CHANGELOG` / `bench/` 基准源码；未 `--update` 重冻基线。
- 本提交**只含文档**（`PERF-R3-BASELINE.md`、`PERF-R3-OPTIMIZE.md`、`docs/README.md`）；
  所有 codegen 实验源码已 `git checkout` 回退，`git status` 干净。
- 每项实验都在动手前后跑了自举；`_opt_copy_zero` 与 `IL_REC_SITES_TOTAL=2` 两个
  实验版本**都能自举**（`e7a438fe` / `7be77e64`），否决它们的理由**只有性能数字**，
  不是正确性 —— 这点分开记，避免下一轮误以为"自举过了就能合"。

---

## 8. 第二轮（B/A/C）：B 的 40 分钟窗口结果 —— 又一次零命中，按约定不硬合

lead 批准按 B → A → C 推进，并要求"40 分钟内做不出正向 IR 级指标就如实收尾"。
B 的窗口用完了，**结论是零命中**，记录如下。

### 8.1 B 的立项句（先写预期，再动手）

> 预期命中形状：`mov [rbp+k], REG` 紧跟 `mov REG2, [rbp+k]`（中间无 clobber）。
> 预期命中数：**b84 命中 1 处（在热循环里）、b89 命中 5 处、b23 命中 9 处**。
> 预期 IR 级指标：**IR 条数不变**（发射期优化），但 **x86 指令数下降**（每命中少 1 条 `mov`）。

立项前用脚本在产物汇编里数到的实际出现次数（`store` 紧跟同槽 `load`）：

| 基准 | 出现次数 | 池位置 |
|---|---:|---|
| `b84_pair_swap` | **4** | 其中 **1 处在热循环内**（`400f40 mov [rbp-0x38],rax` → `400f47 mov rcx,[rbp-0x38]`） |
| `b89_grid_recursion` | 5 | `0x400ef8` / `0x401090` / `0x4010a5` / `0x401132` |
| `b23_lcs` | 9 | 含 `0x400f78` / `0x4010c2` 等 |

⇒ **形状确实存在，且有热循环内的命中**，立项句成立（不像上一轮 `ADD+a,0` 那样是 0）。

### 8.2 实现（已完成，未合入）

- `_from_reg`：写帧槽后记下 `C_SFRSLOT/C_SFRREG`（"这个槽现在装着哪个寄存器"）；
- `_to_reg`：读槽前若命中同一槽就直接 `mov dst, C_SFRREG`（省掉"写内存 + 读回"），
  并断掉一条 store→load 依赖；
- **失效规则用白名单**（`_sfr_keeps`）：只有纯寄存器运算的 opcode 允许缓存存活，
  其余一律 `_sfr_clr`。白名单漏一个只会少命中，黑名单漏一个会**静默错值** ——
  这是本轮唯一有意的取舍；
- `--no-slotfwd` 开关（`SW_TARGET` bit 26）。
- **回退路径已验证干净**：`--no-slotfwd` 产出的 b84 ELF 与旧编译器**逐字节相同**
  （md5 `5460249a60fb95056e05136764675e6a`）。

### 8.3 为什么零命中：帧槽存取**不走** `_from_reg`/`_to_reg`

`_from_reg` / `_to_reg` 各有 262 处调用，但 b84 `main` 里那几条**一次都没经过它们**
（加 `eprint` 追踪确认无输出）。真实路径是 `_emit_ir` 内部**直接发**的：

```qma
// bootstrap/qlmc/qlmc.qma，_emit_ir 的"目标在帧槽"分支
} else {
    _to_reg(fc, RAX, ins.a)
    _bin_into(fc, RAX, ins.b, rr, rm)
    if !(i + 1 < len(fc.ir) && fc.ir.get(i + 1).op == OP_RET && …) {
        _mov_store(code, RBP, _slot_disp(-dloc - 1), RAX)   // ← 绕过 _from_reg
    }
}
```

全文件这样的**直调 `_mov_store(…, RBP, …)` 有 36 处**（`_store_rax`、各 `_emit_ir_case_*`、
`_gen_ftoi` 等）。要覆盖它们，得么把这 36 处全改成经过一个带 `fc` 的包装，要么把
`_mov_store`/`_mov_load` 的签名加 `fc`（约 100 处调用点）。**两条都不是 40 分钟内能
验证到"不命中逐字节不变"的改动**：白名单失效规则一旦在某个 `_emit_ir_case_*` 里
少清一次，后果是静默错值。

**产物证据（零命中）**：b84 的 IR `main ir=148 vregs=108 frame=104B` 改动前后**完全相同**；
反汇编指令数 **2181 → 2181**，存储→同槽读回**仍是 4 处**。即"发射期优化"这个定位本身
没错（确实不动 IR），只是**没覆盖到真正的代码路径**。

### 8.4 下一步怎么做才可能成（给接手的人）

1. 先把"帧槽写入/读出"收敛到**两个带 `fc` 的入口**（`_slot_store(fc, slot, reg)` /
   `_slot_load(fc, dst, slot)`），把 36 处直调 + 262 处 `_from_reg`/`_to_reg` 都改走它
   —— 这一步**本身不改产物**（纯重构），可作为独立提交验收"全部 78 项逐字节不变"；
2. 再在收敛后的两个入口里加转发缓存。那时白名单只需覆盖"哪些 opcode 不写内存"，
   覆盖面与安全性都清楚；
3. 判据：b84/b89/b23 的"存储→同槽读回"计数必须降到 **0 / 2 / 5** 一类；
   指令数下降必须落在**热循环内**（`b84` 每轮少 2 条 = 6→4 条/元素）。

### 8.5 A / C 的状态

- **A（b23 整行拷贝）**：未开始。40 分钟预算是按整轮 B 给的，B 用完即收尾；
  立项句与守护要求（`robust_mem_copy_overlap` + `elf_diff` 355/355 + 只在"源目的
  不同 vec 且起始不同"时认定无重叠）已写进 `PERF-MERGE-CHECKLIST.md` §6。
- **C（展开体 6 ARG 对 1 CALL）**：未开始。已确认真实形态：b89 展开体里
  **6 条 `ARG` 对应 1 条真实 `OP_CALL`**，另外 5 条是内联展开的"假实参"——
  这是 **IR 瘦身**（不是发射层重复发），预期把 `ARG` 从 6 降到 1 后
  `paths` 的 IR 从 171 降到约 166，且不影响帧访存。属"纯 IR 瘦身"，风险低，
  适合作为下一个独立小提交。

---

## 9. 第三轮（C，硬时限 30 分钟）：立项前提被 `irdump` 直接证伪

lead 批准只做 C（b89 展开体 ARG 瘦身），30 分钟硬时限。**结论：C 的立项前提不成立，
零改动收尾** —— 这是本轮第 8 条被实测否决的路径，但这次否决发生在写代码之前，
成本只有 10 分钟。

### 9.1 立项句 vs 实测

**原立项句（我在上一轮报告 §8.5 写的）**：
> b89 展开体里 **6 条 `ARG` 对应 1 条真实 `OP_CALL`**，另外 5 条是内联展开的"假实参"，
> 预期把 `ARG` 从 6 降到 1 后 `paths` 的 IR 从 171 降到约 166。

**实测（`irdump b89_grid_recursion.qma paths`，逐块配对）**：

```
CALL 数: 8
  CALL#0 前面 ARG=2   CALL#4 前面 ARG=2
  CALL#1 前面 ARG=2   CALL#5 前面 ARG=2
  CALL#2 前面 ARG=2   CALL#6 前面 ARG=2
  CALL#3 前面 ARG=2   CALL#7 前面 ARG=2
paths 的形参个数: 2  (r, c)
```

- `paths` 里 **8 个 `OP_CALL`**（6 个是自递归 `call 0x400d80`，2 个是内联带来的其它调用），
  每个 CALL 前面**恰好 2 个 `ARG`**，与 2 个形参一一对应；
- **没有任何"多余 ARG"**。上一轮的"6 ARG 对 1 CALL"是**数错了**：
  我把不同 CALL 的 ARG 混在一起数了（171 条 IR 里 16 个 ARG 属于 8 个不同的 CALL）。

### 9.2 顺带查的两个"可剥离"候选，都不是冗余

| 候选 | 实测 | 结论 |
|---|---|---|
| `ARG` 前的 `MOV` 副本（`MOV dst=19(r7) a=10` → `ARG a=19`）能否省掉 | `dst=19` 之后**同时**被 `JCMPI`（基例测试）和 `ARG` 使用 | 是**共享副本**，删掉会让基例测试重读原值 → 不是冗余 |
| 左子调用结果落帧槽（`CALL dst=27(s14)`）能否改用临时寄存器 | 见 §2.4：`csb=11111`，5 个 callee-saved 全被变量占满 | 资源耗尽，不可行 |

### 9.3 为什么这次值得记：立项前 10 分钟的检查就够

按 `PERF-MERGE-CHECKLIST.md` §6 的三步检查，C 在**第一步**就该被拦下：

```bash
wine build/qlmc.exe irdump bench/speed/quelmara/b89_grid_recursion.qma paths \
  | awk '/ARG/{a++} /CALL/{print "CALL 前 ARG=" a+0; a=0}'
# 输出全是 2 —— 与形参数一致，说明没有多余 ARG
```

上一轮我写 §8.5 的立项句时**没有跑这条命令**，只凭"16 个 ARG 看起来比 8 个 CALL 多"的印象。
这正是清单 §6.1 第 1 条要防的事：**立项句里的数字必须来自命令输出，不能来自印象**。

### 9.4 C 的真正形态（供下一轮参考，非本轮做）

b89 展开体的成本不在 `ARG` 数量，而在 §2.3/§2.4 已定位的两处：
**① 左子调用结果必落帧槽**（`RAX` 被下一次调用冲掉，4 处/函数调用）；
**② 5 个 callee-saved 被 `r`/`c`/vec 句柄占满**（要在"聚合句柄占变量寄存器"策略上动手）。
两者都不是"删几条 ARG"能解决的 —— C 这条路应当从立项表里**删除**，不要重启。

---

## 10. 本轮总账：8 条路径，8 次否决，收益 0

| # | 路径 | 否决依据 | 阶段 |
|---:|---|---|---|
| 1 | b86 微秒项优化 | `perf_selfcontrol` 自对拍 spread **13.35%**，`noisy-item` | 定档 |
| 2 | 关自递归内联 `--no-rec-inline` | b89 **+73%** | A/B |
| 3 | 砍二层展开 `IL_REC_SITES_TOTAL 6→2` | b89 **+24.3%**（自举通过） | A/B |
| 4 | `ADD d=a+0` 拷贝转发 | 78 项 IR **零命中**；b89 首轮 +6.1% / 复核 −4.4% | A/B + IR |
| 5 | 跨调用临时值换 callee-saved | `csb=11111` 寄存器耗尽 | 诊断 |
| 6 | 帧槽读回转发（B） | 36 处内联直调绕过入口 → 指令数 **2181→2181**、往返仍 4 处 | 产物 |
| 7 | b23 整行拷贝（A） | 未开始（B 用完整轮窗口） | — |
| 8 | b89 展开体 ARG 瘦身（C） | 每个 CALL 恰好 2 ARG = 2 形参，**无多余 ARG** | `irdump` |

**收益 0；门禁未回归；语义零改动（`bootstrap/qlmc/qlmc.qma` 与起点逐字节相同）。**

资产（非收益，但可复用）：

1. **基线对拍**（门禁 PASS、中位 1.042× / 几何 1.040×、17 项热点）与 4 组反汇编对照；
2. **机制级归因**：b89 递归 = 展开体 9 调用点 + 左子结果落帧槽 + callee-saved 耗尽；
   b23 = 逐格已追平 C、gap 在逐行回拷段；b84 = 未向量化（gcc 16 B/轮）+ 帧槽往返；
3. **一条结构性缺陷**（已登记 `docs/07-gaps.md` §5）：帧槽存取有三个入口、36 处内联直调，
   任何 slot 级优化只能覆盖约 1/3 路径；
4. **`PERF-MERGE-CHECKLIST.md`**：四条腿 + 11 项自检表 + §6「立项前先算预期命中率」
   （含本轮三个反面教材）。
