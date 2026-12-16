# v5.58 — 自动向量化 v1、计数循环展开器、LICM 机制修复、历史坑批次与性能基线

- 日期：2026-12-15
- 基线：v5.57.0

本版是**性能线**的第一版：先建立可复跑的 Quelmara vs C 基线并做夹具归一化，
再落地两件编译器能力（自动向量化、计数循环展开）与一件基础设施修复
（LICM 插入机制），同时收掉一批历史缺陷。

## 一、性能基线（Quelmara vs C，本机 ELF）

- `tools/dev/perf_vs_c.py`：76 项 × `--langs quelmara c` × 两趟 × min-of-5，
  校验和全一致；报告 `docs/reports/PERF-BASELINE.md`。
- 归一化前（`docs/reports/PERF-BASELINE.md` 历史快照，旧编译器 `565dda54…`）：73/76 可比，
  比值中位 **1.13×**、几何均值 1.08×，最大 `b61_cache_scan` 1.98×。
- **关键结论**：最大差距（b61/b48/b52）**全部来自 C 的自动向量化** ——
  用 `gcc -O2 -fno-tree-vectorize` 探测，关掉 C 的 SIMD 后 qlmc 与 C 标量同速
  （b61：6.210 vs 6.269 ms）。其余 top 缺口 Δ≈1.0，属标量 codegen
  （if-conversion、归纳变量强度削减、内联/常量传播、字符串运行时）。
- 夹具归一化（24 文件）：b3/b77 去掉 quelmara 手工展开（调用数 257.6×/94.8×
  差距）、15 项 C 的 printf 移出计时区、5 项 ACTIVE 减工恢复 C 同形、
  b23/b79 由 PASSIVE 更正为减工并恢复；76/76 四路校验和全等。
  **归一化后：中位 1.25×、几何均值 1.22×**（此前"1.08×"是被夹具调优污染的
  虚低，如实记录）。注意：before/after 必须同编译器才有可比性 ——
  `docs/reports/BENCH-NORMALIZE-REPORT.md` 用同一编译器重跑的 before 为中位 1.14× / 几何
  1.08×，与上面的历史快照不可横比。

## 二、自动向量化 v1（SSE2 计数归约，不依赖 `@simd`）

- lowering 期在 `S_FOR` 入口识别 `for i in LO..HI { acc = acc + a[i] }`、
  `acc += a[i]*k`、`k*a[i]`（LO/HI/k 字面量）→ 生成 `OP_AVXV` + 专用发射器：
  `pxor` + **8 元素/轮（4×movdqu + 4×paddq）+ 4 元素块 + 0..3 标量尾**
  = 11 条指令/8 元素；XMM4/5 进出保存，f64 池/临时池不碰。
- **必须纠正的语义**：Quelmara `int` 是 64 位，4 路 `paddd` 会把 int64 拆成
  两个 32 位通道丢进位（静默错值）；改用 SSE2 `paddq`（2×64 位通道，
  mod 2^64 与标量逐位相同）。
- 判据：5 个新夹具 stdout 与标量版/旧编译器/stage-0 逐字节相同；向量段
  **2.93–3.09×** 于标量；既有 290/290 产物逐字节不变；`elf_diff` 268/268；
  `auto_vec_test` 31/31；冷编不动点。**未覆盖**：vec[int]（句柄语义）、
  点积 `a[i]*b[i]`、f64、A64/NEON（`--target arm64` 直接短路，产物字节不变）。

### 二点五、自动向量化 v2：整数点积（本版追加）

- 形状：`for i in LO..HI { acc = acc + a[i]*b[i] }`（两个字面量长度定长 `[N]int`，
  `HI <= min(len(a),len(b))`）→ `OP_AVXD`：8 元素/轮（每对 10 条：`movdqu×2 +
  pshufd×2 + pmuludq×3 + paddq×3`）+ 4 元素块 + 0..3 标量尾。
- 语义：int 是 64 位、SSE2 无 64 位乘，按 `x*y = xl*yl + ((xl*yh+xh*yl)<<32)`
  mod 2^64 计算（每对 6 个 32×32 乘积 → 必须 3 条 `pmuludq`，两条会漏交叉项）；
  `xh*yh<<64` 项恒 0。
- 判据：默认构建向量段 **2.83–2.86×** 于标量（关越界检查纯 SIMD 1.50–1.52×，
  SSE2 p0 端口天花板 ≈1.5×）；453 夹具 A/B **382 相同 / 1 差异（恰为新夹具）**；
  `auto_vec_test` **55/0/0**；A64 短路产物逐字节相同；冷编不动点。


## 三、M19 计数循环展开器

- `_lower_stmt` 的 S_FOR 整段搬到 `_lower_for_range`：字面量界 + 纯算术/
  纯局部赋值形状 → **4× 展开 + span%4 条标量尾**（span≤8 直落）；
  break/continue/return/调用/访存/let/嵌套循环/f64 一律不展开（失败方向安全）。
- 性能（**unroll-only 编译器快照**）：`b35_branch` 21.1→**10.5 ms（2.01×）**，
  C(gcc -O2) 10.6 ms ⇒ **0.99× C**；`b53_thread_sim` 1.00×（形参界不在形状内）。
  **注意（v5.58 收口复核）**：final 编译器上 ifconv 把 b35 的循环携带 `acc`
  转成 `CMOVC`，依赖链 1→2 拍，发布 PE 上实测回归到 **2.01×/2.00×**
  （21.2 vs 10.6 ms）；**task-44 已修**（收窄两臂形状），最终 HEAD 实测
  **10.564 ms vs C 10.707 ms（0.99×）**，IR 主循环 4×`JCMPI` / 0×`CMOVC`
  （`docs/reports/PERF-REF-V559.md` §10.2）。
- 基准源码 b35 同时去掉 v4.181 的手写 4× 展开，恢复自然 `for` 写法。
- 判据：`elf_diff` 268/268、`qlmc_test` 675/675、400 个随机展开程序 vs
  stage-0 0 失败、4 条 `tests/unroll_*.qma` 进 CASES、冷编不动点
  （`1cb338e1…`）、非匹配 118 自举夹具产物仅 3 个含匹配循环者变化且 stdout 同。

## 四、LICM 插入机制修复（M21，基础设施，零收益/零回归）

- 复现：v4.93 起 `_licm_inv2` 末尾恒 `return 0`（候选操作数都是 vreg），
  四夹具 13 个函数 irdump 逐字节相同 —— 死 pass。
- 真根因：外提值活跃区间记成使用点 `vend=k+1`，应为**回边**（反事实：
  改回使用点会让 955 的正确夹具变 **1277 静默错值**）。
- 机制重写：`_licm_one` 每次只提一条并立即重扫（冻结 `(h,e)`）、回边按头合并、
  头按标签 id 去重、入口唯一性校验；插入后重算**全部** vreg 区间（只放宽），
  外提值钉 `[h,回边]`，不满足编译期 `die`；窄口径（纯算术白名单、
  全函数单定义+单次使用、无调用族、每头 1 条、不投机提 LOAD）。
- 结果：**零候选、零回归** —— 76/76 bench × {pe,elf} 152/152 产物逐字节相同，
  四夹具 checksum 与 C 一致，`qlmc_test` 669/0。这是向量化/展开可复用的
  插入与区间模板；LOAD 外提仍等别名分析。

## 五、历史坑批次

- **XMM6-15 无保存槽**（静默踩调用方 f64 值）：`_alloc` 先给跨调用 f64 临时值
  定 XMM6-15、再分配保存槽；修前 stage-0 43 / qlmc 46，修后 PE、ELF、
  stage-0 均 **43**。
- **M29 wine 噪声归一化**：`qlm_diag_norm.strip_noise_lines` 剥
  `err:winediag:nodrv_*`/`err:hid:*` 前导行，8 条环境假红转真 PASS，
  `qlmc_test` 全量 **678/0**。
- **M31 时间戳归一化**：复核确认 v5.46 已修（t62 连跑十次 PASS），
  `elf_diff` **268/268（264 通过 + 4 SKIP + 0 FAIL）**。
- **U01/U02 探针**：vreg 移位、三个"自编静默错形状"均**未复现**；
  U01 保持 🟡（加 v5.58 复核注），U02 三条探针已进 CASES 作永久防护。

## 六、if-conversion v1（cmov，窄形状）

- 只改 `bootstrap/qlmc/qlmc.qma`：`_lower_stmt` 的 `S_IF` 分支加一行钩子
  `_ifconv_try`，生成新 opcode `OP_CMOVC`（`cmp+cmovcc` 一条选择）。命中形状：
  `if c { x = a } else { x = b }`（两端纯表达式、单目标）与无 else 的
  "保护增量" `if c { x = x ± K }`；条件限 int 比较字面量 / bool 变量。
- **三个静默错值坑已钉住**：`OP_CMOVC` 的 dst 是**读—改—写**
  （`_opt_mark` / `_rebuild_temp_ends` / `_alloc_vars` 都要记"被读"，否则 DCE
  删前置定义、分配器提前回收寄存器）；真值必须走 `_lower_into`（`_lower_expr`
  会给 `/`、`%` 多发除数零守卫）；通用"物化 bool + test+cmov"是净损失，
  必须合成单条 `cmp+cmovcc`。
- 判据：`tests/ifconv_basic.qma`（正形状）与 `tests/ifconv_nomatch.qma`
  （负形状，产物必须逐字节不变）都进 `CASES`，stdout 与 stage-0 逐字节相同；
  `tests/selfhost/*.qma` **114/118** 产物逐字节相同，4 个（`s3_manyfns`、
  `s45_aesmain`、`s88_parfor_twice`、`s92_modind_arg`）命中形状、为预期变化且
  stdout 不变；`b62`/`b13`/`b26` 产物逐字节相同（无回归面）。
- 性能（min-of-5，进程内）：`b65_random_walk` 7.93→6.79 ms
  （**时间 −14.3%，快 16.7%**）；`b23_lcs` −0.3%（噪声内）。
- **未做**：归纳变量强度削减（`b62` 每轮 `imul`）、常量除数零守卫消除、
  变量间比较 / `&&` / `||` / 调用条件 / `else if` 链、A64（见 `07-gaps.md` §5.1）。

## 七、vec 内联访存（M44）：无安全改进空间（如实记录）

- `v.get` 在 bounds-off（全部基准口径）下与 gcc 同形（`JCMPVLEN`×2 + `LOADD`
  + `LOADX`；`LOADD` 已被 v4.172 装载外提）；bounds-on 每元素多 5 条。
- b28/b59 的计时区 IR 里零个 vec 操作（v4.177+ 改成裸指针），b23 计时区仅
  0.1% push —— 三项判据收益恒为 0；5 次历史失败根因逐条列于
  `docs/reports/VEC-INLINE-REPORT.md`。**不改编译器**，新增 `tests/vec_inline_test.qma`
  作为未来 M44 判据靶。

## 八、诚实边界

- **总体仍未与 C 持平**：归一化后中位 1.25×、几何 1.22×；自动向量化只覆盖
  整数归约/乘加 + 整数点积（v2）形状（vec[int] 运行期上界/f64/NEON 未做）；
  字符串运行时、内联、
  归纳变量强度削减未做；if-conversion 只落了窄形状（§六）。
- b3/b77（朴素递归）在归一化后暴露为 3.66×/3.62×，报告归因是每节点 3 次调用的
  调用约定/栈帧开销；b23 2.20×、b61 2.0×（实测 2.01/2.09）等仍是下一步目标。
  **b35 的 ifconv 回归已由 task-44 修复：最终 HEAD 10.564 ms ≈ 0.99× C
  （`docs/reports/PERF-REF-V559.md` §10.2）**。
- LICM 窄口径无候选（基准的可提项已在源码层外提）；宽口径需要别名分析。
- 展开器只认字面量界循环（b53 的形参界未覆盖）；`--no-unroll` 开关未做。

## 九、最终 HEAD 复测（task-52，2026-12-15）

- 编译器：冻结 stage-2 `build/qlmc.exe`，md5 `8b5bf64e…`（bootstrap q1 == q2，
  都是同一 md5）。HEAD `f00a341`（相对 `0e5a7c2` 只有文档提交）。
- 8 项门禁：**8 PASS / 0 FAIL / 0 SKIP** —— docs 740 个 Markdown、cases 棘轮
  108 ≤ 108（CASES 283 条：真差分 280 + qlmc-only 3）、static_words、bad 107 个
  负向用例、qlmc_test 712 通过 / 0 失败 / 0 跳过、bootstrap q1 == q2、
  elf_diff 279 通过 / 4 跳过 / 0 失败、gfx_test 25 通过 / 0 失败 / 1 跳过
  （arm64 已恢复）。新增红项 = 0；历史已知红全部清零。
- 性能：全量 76 项 × 两趟 min-of-5，76/76 有效且校验和全等；中位 1.28× /
  几何 1.21×；`b35_branch` 10.564 ms vs C 10.707 ms（0.99×）、
  `b65_random_walk` 6.785 ms；autovec 两套 55/19 全过。
- 逐项表、A/B 与噪声口径：`FINAL-GATE.md` 附录 C、`docs/reports/PERF-REF-V559.md`。
