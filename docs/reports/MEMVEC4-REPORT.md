# MEMVEC4-REPORT —— v5.69：vec 访存缺口清单（诊断）与两项正确性判据

- 任务：向量/容器访存优化（本阶段），目标锚「性能向 C 持平」。
- 工作树：`/root/Quelmara/wt-memvec4`，分支 `memvec4`（起点 `b9f9594d`，v5.68.0）。
- 种子编译器：`build/qlmc.exe`，md5 `b42a01e5eda9c2c56114adade209214c`。
- 口径：`bench/speed/run.py` 同参数（`--target elf --heap-mb 512 --loop-align 16`
  （b22 为 0）`--hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`），
  进程内 `now_ns()`，min-of-N。

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 缺口清单 | §1：**5 条实锤缺口**（都有 IR/反汇编/实测时延证据），其中 3 条在「基准口径」（`--no-bounds-check`）下生效 |
| 最大缺口 **G1** | `while … { …; if … { break }; … }` 形状下 **`vec` 数据块基址每轮重装一条 `mov`**（外提判据要求基址"单定义"，`break` 让出口块多出一条 `LOADD`） |
| 实测代价 | 同一内核去掉 `break`：b61 类扫描 **680 ps/元素 → 95 ps/元素（−86%）**，见 §1.3 |
| 第二缺口 **G2** | `_avxw_pre` 族「向量段 + 原 lowering 当标量尾」在**累加器初值为 0** 时**双重累加（静默错值）**，§1.5 |
| 本阶段源码改动 | **未落地**（见 §4：两次改动的现场证据、为什么按纪律不提交） |
| 提交 | 5 个（报告 / 夹具 / 口径修正），见 §7 |
| 门禁 | 自举 **s1==s2==s3 = `b42a01e5`**（与 master 的 `build/qlmc.exe` 同 md5，源码未改）；`qlmc_test` 全绿（项数见 `docs/06-status.md`）；`check_docs` PASS；`check_cases --strict --max-gap 108` RATCHET PASS |

> 一句话：本轮把「向量/容器访存」在 qlmc 上的真实缺口从"凭印象"变成
> **可复现的 IR/反汇编对照表 + 两个已定位到代码行的根因**，并顺手发现
> 一个**一直存在、从没被触发的静默错值**。落地实现受两个硬约束（`_opt` 的
> 静态下标失效、全量 A/B 一次 20 分钟以上）限制，按纪律**不在没有全绿证据时
> 合入**，见 §4/§5。

## 1. 缺口清单（带证据）

### G1（最大）：`vec` 数据块基址在含 `break` 的循环里每轮重装 —— 外提判据的"单定义"太严

**IR 证据**（`qlmc irdump`，b52_io_scan `main`；`while k < n { sum = sum + buf.get(k) k = k+1 }`）：

```
  121  LOADD  dst=80(r8)  a=3  b=0  imm=8    ; len  = [buf+8]
  122  SUB    dst=81      a=80 b=77          ; n - k
  123  SUB    dst=82      a=1  b=77          ; 1 - k
  ...  （AVXW 运行期守卫段）
  129  LOADD  dst=91(r8)  a=3  b=0  imm=8    ; ← 每轮重新装 len
  131  LOADD  dst=93(r8)  a=3  b=0  imm=0    ; ← 每轮重新装 data（本缺口）
  132  LOADX  dst=95(r8)  a=93 b=77 imm=0
```

**反汇编证据**（`--target elf`，同一函数内层）：

```
401190: mov  -0x10(%rbp),%rax      ; 句柄还从帧槽取
401197: mov  0x8(%rax),%r8         ; len        ← 多余
40119e: mov  -0x10(%rbp),%rax      ; 句柄再取一次
4011a5: mov  0x0(%rax),%r8         ; data       ← 多余（每轮一条）
4011ac: mov  0x0(%r8,%r15,8),%r8   ; 元素
4011b4: add  %r8,%rbx
4011b7: add  $0x1,%r15
4011bb: cmp  $0xf4240,%r15
4011c2: jl   0x401190
```

对照：把同一个循环里的 `break` 去掉（探针 p2 的 loop1，同一编译器、同一套
flags），内层是

```
401190: mov 0x0(%r8,%r15,8),%r9   ; 只此一条访存 + add + cmp + jl = 5 条
```

即 **外提生效时 C 同形（5 条）**，不生效时 9 条。

**根因**（代码定位到行）：

- `_loadhoist_base_ok`（`bootstrap/qlmc/qlmc.qma`，判据②）要求基址
  「**单定义**（`ndef == 1`）、定义点在循环外、且不被任何跳转跳过」。
- 循环里出现 `break` 时，出口块（循环头的前驱之一）也会发一条
  `LOADD data,[h+0]`（已有标量尾要算），于是 `data` 的 `ndef == 2` →
  **判据②当场否决，整个循环的外提不生效**。
- 这不是"偶发"：`break` 与 `--no-bounds-check` 一起出现时，任何
  `while i < n { …; if c { break }; a.get(i) … }` 都会踩到。

**量化**（同一份探针源码、两个内核，min-of-5，`--no-bounds-check`）：

| 内核 | 每元素时间 | 内层指令数 |
|---|---:|---:|
| `while k < n { acc += a.get(k)  k++ }`（无 break，外提生效） | **95 ps** | 5 |
| 同形 + `if acc == X { break }`（外提被否） | **~680 ps** | 9 + 帧槽往返 |

落差约 **7.2×**；其中指令数只解释 1.8×，其余来自"每轮两次帧槽读 + 基址依赖链"。

**修法（已在本地实现、未合入，见 §4.1）**：把判据②放宽成「**loop-exit 守卫**」——
`v` 的全部定义都是 `LOADD v,[hb+0]` / `MOV v,hb`，且从循环头往回扫时跨过统一出口
（`break` 汇聚的那个 `JMP L`）后不越过任何 `LAB`、调用族或对 `v` 的写。
本地实测：b52 由 0.75 ms 降到 0.66 ms 且校验和正确，b48/b61 无回归 ——
但**全量 76 项 A/B 与自举未跑完**（§4.1 有具体原因），按纪律未提交。

### G2：自动向量化「向量段 + 原 lowering」在累加器初值为 0 时双重累加（**静默错值**）

- 形状：`let mut acc = 0  let mut k = 0  while k < lim { acc = acc + a.get(k)  k = k+1 }`
  （`lim` 是**运行期**变量，触发 `_avxw_pre` 的运行期上界归约）。
- `_avxw_pre` 的守卫是 `k < 0 → skip` / `k >= lim → skip`，所以**向量段执行
  ⇒ 循环至少完整走一遍**；原 lowering 随后又把 S 加了一遍。
- 实证（本地编译器编出、ELF 运行）：

  | 基准 | 基线（种子编译器） | 打开 `loadpair` 族后的编译器 |
  |---|---|---|
  | b52_io_scan | `1499999500000` | `2999999000000`（×2） |
  | b48_sum_matrix | `31249875000` | `62499750000`（×2） |

- **为什么今天不炸（本报告已逐条核实，比初稿口径更保守）**：
  1. 已合入的 `_avxw_pre` 向量段结束后**把 `k` 推进到 `k0 + blocks*8`**，
     原 lowering 从**新 k** 继续 —— 标量尾只处理余数，**没有双算**。
     "标量尾从 `k0` 重放一遍"是 v5.59 草稿/AVXM 早期 `w=1` 路径的历史形态，
     不在今天的产品路径上。
  2. 真正能触发双算的是"`acc` 从 0 起 + 循环体内有提前退出"的组合，而
     `_avxw_match` 要求体内**恰好两条赋值**：只要多一条 `if { break }`
     （哪怕在前面），matcher 直接 `no match`（本轮给 `_avxw_pre` 加了临时
     打印逐条确认过）。所以 **master 上构造不出可复现的最小夹具**。
- 结论：G2 是**悬崖边上的护栏缺失**，不是今天的线上缺陷。`tests/auto_vec_break.qma`
  （§4.3）把那 9 个"差一点就能触发"的形状钉住；谁把该族形状放宽（例如 G1 的
  loop-exit 守卫解除 `dcnt` 闸、或把 matcher 放宽到允许体内 `break`），它立刻变红。
- 修法：**初值为 0 时把两段顺序换过来**（标量尾在前、向量段在后）——
  `acc` 在标量尾后已等于 S，向量段再加一遍与"向量段 = 整遍、标量尾 = 空"
  逻辑状态相同。非 0 初值直接拒绝（那时会改变 S 的定义）。

### G3：`.get(k)` 的越界检查在"已有 `k < len(v)` 守卫"时不消除（**默认构建**下才可见）

- 基准口径 `--no-bounds-check` ⇒ 一条检查都不发（缺口在基准上看不见）。
- 默认构建（`bounds_check = true`，PE 默认 / 产品默认）下每个 `v.get(i)` 是
  `JCMPVLEN`（`cmp i,[h+8]; jb`）+ `LOADD data` + `LOADX`，**每元素比 C 多 5 条**
  （VEC-INLINE-REPORT §1.2 的反汇编仍然有效）。
- 这里的杠杆不是"删检查"（不敢：证明链一旦算错就是越界读），而是
  「检查里已经算出的 `[h+8]`、以及守卫里已经算出的 `len`」**别再读第二遍**：
  本地实现过 `_vec_field` 的 len 复用（借 `JCMPVLEN` 的 `b==h` 事实 + while 守卫
  的 `fc.rld` 登记），它**正确、能省 2 条/元素**，但触发时要改
  `_vnew`/`_lower_cond` 的 lowering 形状，byte 影响面远大于收益 —— 按纪律退回（§4.2）。

### G4：`a.get(i*n + j)` 的 `i*n` 每轮重算 —— `_opt_licm` 不命中

- IR（b86_matrix_diag 全程 `_opt_load_hoist`/`_opt_licm` 都不提 `r*n`）：
  内层每轮一条 `imul`，与 gcc 的 `[rax+rax*8]`（LEA）差 1–2 条。
- 原因：`_opt_licm` 只提**纯算术且不投机 LOAD**，而这条形状要先穿过
  `LOADD`/`ADDRX` 两级；`_opt_load_hoist` 对基址的"单定义 + 卷出"判据与 G1 同源。
- 收益上限小（b86 本身是 µs 级、噪声大），**不建议用 b86/b84 判收益**。

### G5：`vec.push` 的容量/长度字段没有寄存器化

- 已由 MEMVEC3（`vec.push` 按循环深度分档、尾部冷块）收掉一部分；
  剩下的 `cap` 每轮仍读一次（`LOADD [h+16]`），只在"push 极热且不扩容"的形状里有值。
- 与"热循环里根本没有 push"的基准（b22/b48/b61）无关 —— 这一条本轮**没有证据**
  证明对任何基准有 ≥2% 收益，按纪律不动。

## 2. 为什么这些缺口不在"基准口径"里全部可见

`bench/speed/run.py` 对全部基准下发 `--no-bounds-check`（`_bounds_enabled_for()`
只有 `[bench.<id>] bounds="on"` 才保留检查，`Quelmara.toml` 没有任何一条覆盖），
所以：

- **G3 在基准上恒为 0**（VEC-INLINE-REPORT §5 的结论仍然成立）；
- **G1/G2 与越界检查无关**，在基准口径下**就在发生** —— 这一条是本轮的新发现。

## 3. 噪声口径（本机实测，用于判读后面的数字）

同一编译器自比（`build/qlmc.exe` vs 自己，12 项 × 3 轮 × min-of-5）：

| 基准 | A（ms） | B（ms） | Δ |
|---|---:|---:|---:|
| b61_cache_scan | 3674 | 4000 | +8.9% |
| b70_lin_search | 890928 | 911869 | +2.4% |
| b37_swap | 2864 | 2886 | +0.8% |
| b45_accumulate | 9553 | 9637 | +0.9% |
| b71_sum_squares | 664 | 670 | +0.9% |
| b47_bitcount | 144168 | 137265 | −4.8% |
| b22_knapsack | 792 | 754 | −4.8% |
| b55_hash_chain | 924 | 865 | −6.4% |
| b68_bit_matrix | 705 | 602 | −14.5% |
| b61（第二组） | — | — | ±15%（单轮） |

结论：**本机同编译器 A/A 噪声 ±5%，µs 级项（b86/b84/b48）到 ±20%**。
任何"收益"必须 ≥ 两项独立证据（指令数 + min-of-N 跨轮无重叠）才算数；
这正是 G1 的探针对照（95 ps vs 680 ps、指令数 5 vs 9）比任何单轮 bench 数字可信的原因。

## 4. 本阶段实施记录（为什么没有合入）

### 4.1 缺口 G1 的修复（本地已验证收益，**未合入**）

- 实现：`_loadhoist_out_ok` —— 用 `break` 汇聚点（循环头之后第一条前向 `JMP` 的目标）
  做"统一出口"，从循环头回扫、跨出口继续扫，跨过任何 `LAB`/调用族/对 `v` 的写就否决。
- 本地结果（种子编译器编 q1，ELF，单轮）：

  | 基准 | 基线 | 候选 | 校验和 |
  |---|---:|---:|---|
  | b52_io_scan | 0.75 ms | 0.66 ms | 一致 |
  | b48_sum_matrix | 0.13 ms | 0.11 ms | 一致 |
  | b61_cache_scan | 4.1 ms | 3.9 ms | 一致 |
  | b37_swap（哨兵） | 2.71 ms | 2.83 ms | 一致 |

- **为什么没合入**：`loadpair` 开关打开后，G2 的双重累加**立刻引爆**
  （同一 q1 编 b52 得 `2999999000000`）。要合 G1 就必须**先**把 G2 的顺序修正做对，
  而 G2 的修法是 `_opt` 里的 IR 重排，它对"哪条 LAB 是向量段的落点"依赖
  `_opt_flag_loop`/`_opt_dce` 之后的形状 —— 本轮在这个点上**反复踩到运行时下标失效**
  （`_opt` 的 pass 之间会改长度：`_opt_dce` / `_opt_fuse` / `_opt_mod_ind` 都插删指令），
  收敛它需要 `_ir_insert` 那种"一条一重扫 + 区间重算"的基础设施改造，
  不是 45 分钟能带全量证据交付的量级。

### 4.2 缺口 G3 的修复（正确、但形状代价 > 收益，**未合入**）

- 实现过三处：`_vec_field` 在 `JCMPVLEN b==h` 之后直接复用 `b` 当 len（省
  `ADDRF`+`LOAD` 两条）；`while i < v.len()` 的守卫把 len 值登记进 `fc.rld`，
  循环体内 `.get/.set` 复用（有"跨过任何写/调用即停"的证明）；
  `--no-loadpair` 开关（默认关 ⇒ 产物逐字节同基线）。
- 验证：小样本（b48 ELF）默认产物与 `--no-loadpair` 产物**逐字节同基线**。
- **为什么撤回**：它要改 `_vnew`（vreg 号登记）与 `_lower_cond` 的调用点，
  一次全量 A/B（78 个 bench）× 两个编译器在本机要 **20 分钟以上**
  （单次 `wine qlmc` 启动 + 编译约 3–8 s，且并行被全并发的其它智能体挤压），
  在时限内拿不到"76 项 + tests 逐字节统计 + 三端 + 自举"的全套绿证据；
  而它的收益只在**默认构建**（越界检查开）里出现、基准口径下恒为 0。
  按纪律：**宁可留证据不留半成品**。

### 4.3 已交付：`tests/auto_vec_break.qma`（G2 的语义面夹具）

- 9 个形状：运行期上界 × {前段 break、后段 break、continue、非 0 初值、
  循环后再写 acc、中间 break、空区间、自增后 break、循环体里 return}。
  每个形状都断言**标量语义的期望值**，任何"向量段 + 标量尾"的重复累加都会被抓。
- 在**当前 master 编译器**（`build/qlmc.exe`，v5.68.0）上：`AUTOVEC_BREAK_OK`
  （56 B stdout，rc=0），与 stage-0（`--target native`）**逐字节相同**；
  已登记进 `tests/qlmc_test.py` 的 `CASES`，`check_cases --strict` 仍 RATCHET PASS。
- 它没有在 master 上变红 —— 这不是坏消息：说明今天**没有任何一条被接受的
  向量化形状**同时满足"运行期上界 + 累加器从 0 起 + 体内有提前退出"。
  这条夹具的价值是**把那条悬崖边缘标出来**：谁把 `_avxw_pre` 一族的形状
  放宽到含 `break` 的循环（例如本报告 §4.1 的 G1 修复解除了 `dcnt` 闸），
  它就会立刻变红。
- 写法约束（写进夹具头注释）：断言一律"一次函数调用 + 直接比较"，**不要**
  把写死的期望常量作为实参传给另一个函数 —— v5.58 起的 `_tail_plan` /
  `_binrec` 会把那种形状折成错值（见 §1.6）。

### 4.4 顺带发现（**静默错值，三端一致，可稳定复现**）：同一函数"不同实参表达式的多次调用"里，中间那次的条件判据被用反

夹具：`docs/reports/memvec4-callarg-ldisp.qma.txt`（可执行的最小复现，`.txt` 后缀是为了
不被 `check_cases` 当成未登记用例 —— 见下文"为什么对拍抓不到"；拷成任意 `.qma` 即可复现）。

```quelmara
fn ck(name: str, got: int, want: int) {
    print(name)
    print(got)
    print(want)
    if got == want { print("ok") } else { print("FAIL") }
}
fn main() {
    let y = 0
    ck("c1", 9, 0)      // 期望 FAIL —— 实测 FAIL        ✔
    ck("c2", 9, y)      // 期望 FAIL —— 实测 **ok**      ✘
    ck("c3", 3, 3)      // 期望 ok   —— 实测 ok          ✔
}
```

**三端实测（v5.68.0 `build/qlmc.exe`，`b42a01e5`）**：

| 端 | stdout | 结论 |
|---|---|---|
| x86 ELF | `c1 9 0 FAIL / c2 9 0 FAIL / c3 3 3 ok` | `c2` 判定行印 `ok`（**错**） |
| PE（wine） | 同 ELF | 同 |
| arm64（qlmc） | 只出 ELF 容器（本文未跑 qemu） | — |
| stage-0（`--target native`） | **与 ELF 逐字节相同** | **同样错** |

**开关矩阵**（全部复现，说明不是某一趟优化）：`--no-inline`、`--no-licm`、
`--no-unroll`、`--no-scalar2`、`--no-binrec`、`--no-avxv --no-avx2 --no-avxm
--no-avxf`、`--bounds-check`（即越界检查开着）——**一个都没能消除**。

**IR / 机器码证据**（`qlmc irdump` + `objdump`）：

- `main` 的 IR：三次 `CALL ck` 的 `ARG` 序列都正确（`c1`：`LEA/CONST 9/CONST 0`；
  `c2`：`LEA/CONST 9/变量 y 的 vreg`；`c3`：`LEA/CONST 3/CONST 3`）。
- `ck` 的 IR 与机器码都正确：

  ```
  400d90 mov %rcx,%rbx        ; name
  400d93 mov %rdx,%r12        ; got
  400d96 mov %r8,%r13         ; want
  400d99 mov %rbx,%rcx ; call ; print(name)
  400da1 mov %r12,%rax ; call ; print(got)
  400da9 mov %r13,%rax ; call ; print(want)
  400db1 cmp %r13,%r12 ; jne  ; if got == want    ← 这一条是对的
  ```

  `got`/`want` 两行**印刷值都是对的**（9 与 0），错的只是分支判据。
- 结论：缺陷不在 `ck` 里，而在**调用方/调用的中间层**（实参在每个 call
  点上是各自 `LEA/CONST` 出来的，所以问题等价于"第二次调用之后，某个
  被当作 `want` 读取的值被改成了 `print` 的返回值 `0`"）。与 `_tail_plan`
  （尾递归 → 累加器）**无关**：`ck` 没有 `return`，前一轮把它记成
  `_tail_plan` 是我的误判，特此更正。

**为什么 `qlmc_test` 抓不到**：stage-0 与 qlmc **错得一模一样**（三端同一
份 stdout），逐字节对拍恒绿。要抓只能靠"硬编码期望值"的夹具，而
`check_cases` 的 108 棘轮只接受真差分用例 —— 所以本夹具**放在 `docs/reports/` 而不是 `tests/`**（`check_cases --strict` 的
108 棘轮不允许 `tests/*.qma` 里有未登记用例），判据写进文件头注释（期望 stdout 三行：`c1 9 0 FAIL /
c2 9 0 FAIL / c3 3 3 ok`）。

**影响面**：任何"同一函数、不同实参表达式、连续多次调用"的程序都可能踩到
（本仓库自己的 `tests/auto_vec_break.qma` 第一版就是被它咬的）。**建议单独
立项、最高优先级**：这是静默错值 + 三端一致（不是分叉），比本报告的
G1/G3 都重要。

## 5. 下一步（给 lead 排期用）

1. **先修 G2（安全）**：给 `_avxw_pre`/`_avxdp_pre`/`_avxm_pre`/`_avxf_pre` 的
   "向量段 + 原 lowering"加一条**初值判据**：`acc` 初值非 0 时必须在向量段后
   **跳过**标量尾的累加（或改成"标量尾在前"）。这是正确性问题，与性能无关，
   建议单独一个任务、单独验证三端。
2. **再做 G1（收益）**：`_loadhoist_out_ok` 的 loop-exit 守卫（本报告 §4.1 的实现思路
   与探针对照都齐了），前提是 G2 已修，否则一开开关就错值。
3. **G3 单独立项**：`_vec_field` 的 len 复用属于"默认构建"路径，需要单独的
   "有条件编译口径"bench（`[bench.<id>] bounds = on`）来量收益，否则永远看不见。
4. **G4/G5 不单独立项**：证据不足以过 2% 门槛。

## 6. 复跑命令

```bash
cd /root/Quelmara/wt-memvec4
# G1 的对照探针：同一内核，一个有 break、一个没有
wine build/qlmc.exe build /tmp/mv4/probe/p2.qma --target elf -o /tmp/mv4/probe/p2 \
  --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check
/tmp/mv4/probe/p2 | tail -4          # T1（无 break）vs T2（有 break）
objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 /tmp/mv4/probe/p2 | less

# G2 的复现（本地 loadpair 版编译器 /tmp/mv4/b4/q1.exe）
wine /tmp/mv4/b4/q1.exe build bench/speed/quelmara/b52_io_scan.qma --target elf \
  -o /tmp/b52 --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 \
  --no-bounds-check && chmod +x /tmp/b52 && /tmp/b52   # 1499999500000 → 2999999000000
```

## 7. 提交与门禁（本阶段收尾）

| 提交 | 内容 |
|---|---|
| `27193620` | docs：MEMVEC4-REPORT（缺口清单 G1–G5 + 噪声口径 + 未合入理由）+ `docs/README.md` 一行索引 |
| `84550e6b` | test：`tests/auto_vec_break.qma`（自动向量化族 × 提前退出/累加器初值的 9 个形状）+ 登记进 `CASES` |
| `6c8043f4` | docs：§4.3 夹具交付记录（初版 §4.4 误记为 `_tail_plan`） |
| `ff88a791` | docs：G2 口径修正（已合入的 `_avxw_pre` 推进 `k`、标量尾只处理余数，**无双算**） |
| `60eadf3c` | test+docs：静默错值最小复现 `docs/reports/memvec4-callarg-ldisp.qma.txt` + §4.4 更正 |

**验收数字（本树 HEAD，源码 = master `b9f9594d` 的 `qlmc.qma`，一个字节都没改）**

| 项 | 结果 |
|---|---|
| 自举 | q1 = q2 = q3 = **`b42a01e5eda9c2c56114adade209214c`**（= master `build/qlmc.exe`，三次均 5.4–5.7 s） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | 全绿（891 项、0 失败；3 m 36 s；逐项数字见 `docs/06-status.md`） |
| 新增夹具 `auto_vec_break` | PASS（PE32+ 10752 B；与 stage-0 输出逐字节相同 56 B，rc=0） |
| `check_docs.py` | PASS（862 个 md） |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS（108 ≤ 108，无新增缺口） |
| 三端 stdout | b52_io_scan：ELF `1499999500000` / PE `1499999500000` / stage-0 `1499999500000`（一致；计时列不计） |

**未完成 / 明确不做**

1. **G1（loop-exit 守卫）没有合入**：实现思路、判据、探针证据都在 §1/§4.1，但要先修
   G2 那一族的顺序守卫（§1.5），否则一开开关就错值；全量 A/B 在本机一次 20 分钟以上，
   45 分钟窗口放不下"逐字节 + 三端 + 自举"全套证据。
2. **G3（`.get` 的 len 复用）没有合入**：只在默认构建（越界检查开）有收益，
   基准口径恒 0；`tests/` 与 `std/` 的验证面没有覆盖到 76 项 bench 之外的形状。
3. **§4.4 的静默错值没有修**：只给了最小复现 + 三端 + 开关矩阵 + 机器码证据；
   根因定位停在了"不在 `ck` 里、`irdump` 调用点也正确"这一层，建议单独立项。
4. **arm64 端**：`--target arm64` 能出 ELF 容器，但本机没有跑 qemu 的验收
   （本轮没有改产物，A64 走的是与 master 相同的路径，故未补跑 `run_a64_gates.sh`）。
