# docs/reports/VEC-INLINE-REPORT.md —— M44「vec 内联访存」：口径、5 次失败根因、以及本版为什么不改代码

- 日期：2026-12-15（UTC）
- 工作树：`/root/Quelmara/wt-vecinl`，分支 `vecinl`（基于 master `4394cf3` = v5.57.0）
- 任务：共享板 `task-35`（M44 vec 内联访存）
- 口径：ELF 后端、`bench/speed/run.py` 同款编译参数、进程内 `now_ns()`、min-of-5（夹具 min-of-8）
- 产物：编译器 `/tmp/vec/qlmc_base`（由 `/tmp/sub_c.exe` 冷编 HEAD 源码，md5 `5c74ccde…`）、
  探针 `/tmp/vec/{vecprobe*,vit_*,b28_vec_orig*,b23_vec_orig*,b59_vec_orig*,perf_*}`、
  基线 JSON `/tmp/vec/bench_base.json`
- 纪律：**不改编译器、不改 VERSION**（理由见 §5：任何安全窄改进都不落在判据能看见的路径上）

## 0. 结论摘要（先看这 7 条）

1. **现行机器码**：`v.get(i)` 在 `--target elf` 下是 `JCMPVLEN`（IR 1 条 = 机器码 2 条
   `cmp idx,[h+8]; jb`）+ `LOADD data,[h+0]` + `LOADX dst,[data+i*8]`，**bounds 开时每元素
   比 C 多 5 条**（2 条操作数 `mov` + `cmp` + `jcc` + 1 条 `LOADD`）。**bounds 关时
   （= 全部基准的编译口径）`LOADD` 被 v4.172 的装载外提吃掉，热循环与 C 逐条同形，
   多 0 条**（§1、§4）。
2. **判据三项的计时区里没有 vec 操作**：`b28_matrix` / `b59_mat_vec` 的计时区是纯
   `mem_load64/mem_store64`（源码 v4.177/v4.188/v4.197/v4.207 改写；IR 实证见 §3.2）；
   `b23_lcs` 计时区里只有 2×1501 次 `push`（约 0.1%）。**任何 vec 降低改动对这三项的
   收益恒为 0**，且 `run.py` 对它们强制 `--no-bounds-check`（§3.3）。
3. **5 次失败根因**逐条给出（§2）：v4.44 自举中间态、v4.46 未定位的静默早退、
   v4.47/4.48 map/vec 字段混淆与 `_pin` 迭代副本、v4.49 `_new_fc` 的 FnCtx 构造自引用；
   第 6–12 轮把死结定性为「值语义下 grow 句柄无法跨别名传播」，重启条件 = `&T`
   （v4.120/4.121 已落地，但内联布局仍要改布局语义，本任务明令禁止）。
4. **vec 头寸的真实大小（实测）**：把 v4.177 之前的 vec 写法用**今天的编译器**重编，
   `b28` 35.6→54.1 ms（+52%）、`b59` 0.225→0.416 ms（+85%）、`b23` 3.46→10.25 ms（+196%）；
   打开越界检查再 ×2.4。这些是「源码层指针外提已经拿走的收益」，不是编译器还能再拿一次的。
5. **现有杠杆（不是 vec 布局）**：夹具里 2 条 `LOADD` 因 `hoist_dcnt=5` 的门槛没被外提；
   把 `--hoist-per-head 2 --hoist-dcnt 7` 放开后，同一内核 **1.758→1.362 ms（−22.5%）**，
   基本追平裸指针（1.235–1.266 ms，余差是下标形态）。但 5 个代表性 vec 基准上
   该旋钮 **0 效果**（±1.8% 噪声内），
   所以**不改默认值**（§4.3）。
6. **窄改进候选全部不落地**（§5）：可证明在界内跳过检查 / 同块重复检查去重 / `[v-8]`
   合并 / 内联布局 / 发射器消 2 条 `mov`——逐个给出失败模式与判据收益，全部为 0 或违规。
7. **验证**：冷编不动点 md5 三连相同；产物 A/B 对主树 PE 编译器 **118 夹具 0 差异**
   （109 同 + 9 两侧同拒）；`check_bad` / `check_docs` / `check_cases --strict --max-gap 108`
   全 PASS（§6）。新增 `tests/vec_inline_test.qma` 并登记为 **2 元组真差分用例**
   （默认 stdout 只有 5 行 checksum，stage-0 与 qlmc 逐字节相同；计时行带参数才打印）。

## 1. 分析先行：`v.get(i)` / `v[i]` 的 IR 与机器码

探针（`/tmp/vec/vecprobe.qma`，两种写法都编）：

```quelmara
fn sum_get(v: vec[int], n: int) -> int {
    let mut s = 0   let mut i = 0
    while i < n { s = s + v.get(i)   i = i + 1 }
    return s
}
fn sum_idx(v: vec[int], n: int) -> int { /* 同形，改用 v[i] */ }
```

### 1.1 IR（`qlmc irdump`，`sum_get` 的循环体）

```
 8  LAB  dst=0  imm=1
10  JCMPVLEN  dst=130  a=5  b=1  imm=4      ; cmp i,[h+8]; jb ok
12  LEA ... / CALLRT RT_EPRINT / EXIT        ; 冷路径：vec index out of bounds（函数体外）
19  LOADD  dst=10(r8)  a=1  b=0  imm=0       ; data = [h+0]
21  LOADX  dst=12(r8)  a=10 b=5  imm=0       ; e = [data+i*8]
22  ADD    dst=3(r13)  a=3  b=12             ; s += e
24  BINI   dst=5(r14)  a=5  b=3  imm=1       ; i++
26  JCMP   dst=140     a=5  b=2  imm=1       ; i < n
```

`v[i]` 与 `v.get(i)` 走**同一条**降级路径（`tests/t141_vecindex.qma` 起就是这样，
`docs/07-gaps.md` §7.15），所以本文两类写法合并讨论。

### 1.2 机器码（`--target elf`，probe 实反汇编）

**bounds 关闭（所有基准的口径）**：

```
400cd0: mov r8, [rbx]              ; LOADD 被外提到循环外（v4.172 装载外提）
400ce0: mov r9, [r8 + r14*8]       ; LOADX
400ce8: add r13, r9
400ceb: add r14, 1
400cef: cmp r14, r12
400cf2: jl  0x400ce0
```

内循环 5 条，**与 gcc -O2 的同一内核逐条同形**（`mov/add/add/cmp/jl`），每个元素
多 **0 条**。这一点与 `docs/perf/ANALYSIS.md` §1 的「6 条 vs 1 条」口径不同——
那张表是 v4.78（装载外提 v4.172 之前）的快照，没算外提与 `--no-bounds-check`。

**bounds 打开（PE 默认 / 产品默认）**：

```
400cd5: mov rax, r14               ; ┐ 操作数落位（发射器固定 RAX/RCX）
400cd8: mov rcx, rbx               ; ┘
400cdb: cmp rax, [rcx + 8]         ; bounds
400cdf: jb  0x400d04               ; bounds
400d04: mov r8, [rbx]              ; LOADD —— 检查挡在中间，外提没提这条
400d0b: mov r8, [r8 + r14*8]       ; LOADX
400d13: add r13, r8 ; add r14,1 ; cmp r14,r12 ; jl
```

内循环 10 条 vs C 的 5 条 → **每元素多 5 条**：2 条操作数 `mov`、`cmp`、`jb`、
1 条 `LOADD`（外提被检查挡住）。冷路径（`CALLRT RT_EPRINT` + `EXIT`）在函数体外，
热路径无 `call`，体积逻辑上仍然只有一次。

### 1.3 一句话

「`v.get` 比 C 多 4–5 条」只在**越界检查打开**时成立；基准口径（关）下是 **0 条**。
M44 原文的「最大杠杆」判断针对的是 2024 年（v4.78 前）的代码与默认编译参数。

## 2. 历史 5 次失败：逐次根因

史料：`docs/perf/ANALYSIS.md` 附录 1–4（v4.44–v4.49）、`docs/handoff/VEC-INLINE-PLAN.md`
（第 6–12 轮）、`docs/handoff/PERF-ROADMAP.md`「vec 内联第 9 次尝试（终）」。
每一次都**正确性过关、自举过不去**。

| # | 版本 | 改了什么 | 结果 | 根因（文档/提交注释原话收敛） |
|---|---|---|---|---|
| 1 | v4.44 | 三块布局 → 单块 `[len][cap][data…]`，`_vec_field`/`JCMPVLEN`/`_lower_vecnew`/push/grow 同步 | `b28` 811→661 ms（−18%）、校验和全对；`bootstrap_test` 卡 stage-2 编 `s15_bitops` 900 s 超时 | **自举中间态**：只改了 qlmc。stage-1 = 旧布局编译器，stage-2 = 新布局编译器；stage-2 在 lowering 里**静默早退**（无输出、无文件、rc=0），自旋不成立、不是 hang —— `subprocess` 一直等文件 |
| 2 | v4.46 | 修「`_vec_grow_body` 里重复 `_pin`」（多造第三个变量，扩容只改这一层，调用方仍拿旧块）+ 删 `_lower_vecnew` 的死变量 `hdr` | 校验和仍全对，stage-2 **仍编不出 `print(42)`** | 第三个 bug 未定位；**测量环境嫌疑**（wine 相对路径 + `>/dev/null 2>&1` 吞掉 stderr）——第 5 次带 trace 复测时发现 stage-2 编 tiny 三次全成功，说明当时一部分「失败」是假象 |
| 3 | v4.47 | 先清场：拆 `_map_cap` / `_map_count`（**map 的 `[h+8]` 是 count，vec 的 `[h+8]` 是 len**，两者靠布局恰好兼容被混用） | 三处 map 混用修掉，自举仍挂 | 这不是 vec 内联的错，是**顺手发现的真 bug**（独立价值，已提交）。内联本身仍卡在「新代码编旧布局」的中间态 |
| 4 | v4.48 | 修「`_vec_push` 里 `let hp = _pin(fc,h)` 造成迭代内副本」——扩容后下一轮 `MOV hp,h` 又把旧句柄读回，`min2` 挂起 | `min2`（`new(4)`+100 次 push）正常 `100 99 0`；stage-2 仍连 `print(42)` 都编不出、`irdump` 无输出 | 累计修 4 个真 bug，第 5 个没找到；`bootstrap_test` 无法从外部观察 stage-2 内部 → 判断「补丁层面走不通」，回退（554 行补丁存档） |
| 5 | v4.49 | 加 `--trace` 诊断通道后重试 | **第一次精确定位**：`[trace] new_fc: cells ok` 之后无输出 → 死在 `_new_fc` 的 `FnCtx{...}` 构造（23 个 vec 字段一次性创建） | **自引用 bug**：新 `vec.new` 生成出的 stage-2 自己创建 23 个连续 vec 时触发；单独测 22 个 vec / struct vec / 嵌套 vec / 4 字段 FnCtx2 全部正常。终判：需要 **stage-0 同步改布局**（让 stage-1 生来就是新布局）或**独立于 vec 的分配器测试**，否则每轮 12 分钟只能盲猜 |

**第 6–12 轮（VEC-INLINE-PLAN）**：布局本身不是问题，死结是 **grow 的句柄传播**——
qlmc 是值语义 + 标量不可寻址，grow 换块后「同一 vec 的所有别名看到新块」无法表达。
方案矩阵穷尽：双 vreg `MOV` 回传（被 DCE 删）、`STORE+ADDRV` 回传（复现器跑通、
余 ADDRV 立即数错）、槽降级 + ADDRV（降级引入新错）。9 次尝试无一过全 RT 网。
**重启条件 = `&T`/box 引用语义**（现已具备：`TY_REF=0x40000`，`&` 形参/读/写/传址，
v4.120/4.121 落地，`_pin_slot` 被 `opt_copy_prop` 的「被取址 vreg 排除出别名键」根治）。
即时具备 `&T`，**内联布局仍要改「vec 布局语义」并新增「vec 按引用传参」的隐式契约**，
这两条都被 task-35 明确禁止（「不允许改 vec 布局语义或引入新的隐式契约」）。

三条编译器内部事实（9 次复盘的地图，仍然有效）：
`_pin` **不保证**栈槽（`_new_var` 在 `n<N_VARREG` 时仍给寄存器）；
`ADDRV` 立即数语义 = `-loc-1`；DCE 判死依据 = use 计数。

## 3. 判据三项为什么看不见 vec（核心发现）

### 3.1 源码：热循环里没有 `.get`/`[]`

`git log` 显示三次源码层改写：`f864e07`（v4.177 基准源码层外提/强度削减）、
`1d88c3b`（v4.188 data 指针提到循环外）、`ed2d01f`（v4.197 递增下标 ci）、
`1a42b02`（v4.207 建表也走 data 指针）。今天三个基准的计时区：

```quelmara
// b28（当前）：t0 之后
let ap = mem_load64(a, 0)          // 计时区之前
let bp = mem_load64(b, 0)
let cp = mem_load64(c, 0)
...
mem_store64(cp, ci, mem_load64(cp, ci) + av * mem_load64(bp, ko + j))   // 内层：纯指针访存
```

`b23` 计时区里只剩 `vec.new` + 2×1501 次 `push`（约 0.1% 的工作量），`b59` 同 b28 全指针。

### 3.2 IR 证据（`qlmc irdump`，HEAD 源码）

| 基准 | 计时区 IR 里的 vec 操作 | 证据 |
|---|---|---|
| `b28_matrix` | **0 个** `JCMPVLEN`/`LOADD vec` | `main` 共 407 条 IR，内层循环是 IR 312–338：`ADD/LOADX/MUL/LOADX/ADD/STOREX/BINI/JCMPI`；唯一的 `JCMPVLEN` 在 IR 380 —— `t1` 之后的**校验和循环** `c.get(i)` |
| `b23_lcs` | 0 个 `JCMPVLEN`（整个 `main`） | 计时区内只有 push（`JCMP`+`STOREX`）与 `mem_load64/mem_store64` |
| `b59_mat_vec` | 0 个 `JCMPVLEN`（整个 `main`） | 建表与内层都是 `mem_load64/mem_store64` |

### 3.3 编译命令证据

`bench/speed/run.py` 对三个基准下发的命令（`/tmp/vec/bench_base.json` 的
`compilers.invocations` 原文）：

```
wine build/qlmc.exe build bench/speed/quelmara/b28_matrix.qma -o ... --target elf \
  --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check
```

`--no-bounds-check` 是**基准默认口径**（`_bounds_enabled_for()` 只有 `[bench.<id>]
bounds="on"` 才保留检查；当前 `Quelmara.toml` 没有任何一条覆盖）。所以
「省掉越界检查」类改进在三项上连一条指令都省不到。

### 3.4 基线实测（run.py，min-of-5，同机）

| 基准 | quelmara (ms) | C (ms) | 比值 | 校验和 |
|---|---:|---:|---:|---|
| `b28_matrix` | 35.571 | 24.793 | 1.43× | `960991321` 两侧一致 |
| `b59_mat_vec` | 0.2249 | 0.1858 | 1.21× | `613625000` 两侧一致 |
| `b23_lcs` | 3.4595 | 3.5274 | **0.98×（qlmc 略快）** | `1498` 两侧一致 |

### 3.5 b28 剩下的 1.43× 在哪（与 vec 无关）

内层循环 12 条 vs gcc 6 条（实反汇编）：

| qlmc（12 条） | C（6 条） | 差 |
|---|---|---|
| `mov r8,r12; add r8,rbx`（`ko+j`） | 基址 `rsi+=0x960` 提到内层外，`[rsi+rax*8]` | **+2** |
| `mov r9,[rbp-0x128]`（`av` 每轮从帧槽读） | `av` 在 `%rdi` 寄存器 | **+1**（`let` 变量池 5 个已满） |
| `mov/ add / mov / mov` 四步读改写 | `add %rcx,(%rdx,%rax,8)` 一条 | **+3**（RMW 未折叠进内存操作数） |
| `add r13,1; add rbx,1`（ci 与 j 双归纳） | 单个 `%rax` | 源结构差异 |

缺口是**标量代码生成**（RMW 折叠 / LEA / 寄存器池 / 归纳），不是 vec 抽象。
按 `PERF-ROADMAP` §385，这些属「寄存器饥饿 / 图着色分配器」，与 M44 无关。

## 4. vec 头寸到底有多少（数据）

### 4.1 旧（vec 写法）vs 新（裸指针写法），同一编译器、同一套 flags

用 `git show f864e07^:<bench>.qma` 取回 v4.177 之前的 vec 写法，用今天的编译器
（`/tmp/vec/qlmc_base`）+ 基准 flags 重编，min-of-5：

| 基准 | 今天（裸指针，基准） | vec 写法（bounds 关） | vec 写法（bounds 开） |
|---|---:|---:|---:|
| `b28_matrix` | 35.57 ms | **54.07 ms（+52%）** | 131.36 ms（+269%） |
| `b59_mat_vec` | 0.225 ms | **0.416 ms（+85%）** | 0.577 ms（+157%） |
| `b23_lcs` | 3.46 ms | **10.25 ms（+196%）** | 17.52 ms（+406%） |

读法：不可能靠「改 vec 降低」把今天这三项再变快 —— 它们已经**不走 vec 降低**了；
上面的百分比是「如果基准仍用 vec.get，vec 抽象总共值多少」的上界，而其中
大部分已经被源码改写（v4.177+）拿走。

### 4.2 新增口径夹具 `tests/vec_inline_test.qma`（已登记进 CASES）

同一矩阵-向量乘内核的三种写法 + 同址读改写两种写法，校验和必须相同。
**默认 stdout 只有 5 行 checksum**（确定性 → 2 元组真差分）；带参数运行时
才多打 5 行 `T`（进程内计时，不进判据）。编译参数与 `b59` 同口径：

```bash
qlmc build tests/vec_inline_test.qma --target elf -o /tmp/vit --heap-mb 512 \
     --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 [--no-bounds-check]
/tmp/vit        # 5 行 checksum（stage-0 与 qlmc 逐字节相同）
/tmp/vit t      # 追加 5 行计时
```

实测（每档 8 次取最小，单位 ms；同机 loadavg ≈ 2.5–3.6）：

| 内核 | bounds 关（基准口径） | bounds 开 |
|---|---:|---:|
| ① `.get()/.set()` | **1.758** | 3.901 |
| ② `v[i]` / `v[i]=` | 1.677 | 3.789 |
| ③ `mem_load64(ptr,i)`（基准写法） | **1.266** | 1.278 |
| ④ 同址读改写 `.get/.set` | 0.768 | 0.956 |
| ④′ 同址读改写 裸指针 | 0.738 | 0.743 |

- ① ≈ ②（同一降级路径，差异在噪声内）；
- bounds 关闭时 vec 写法比「裸指针 + 递增下标」的基准写法慢 **38.8%**（1.758/1.266），
  其中约 22.5% 是没被外提的两条 `LOADD`（§4.3 的直接证据），其余是
  `r*n+c` 乘法式下标 vs 递增下标的差；
- bounds 打开后 vec 写法慢 **205%**（3.901/1.278）——检查本身只多 2 条，但它把
  临时值推过压力闸、把值挤进帧槽（反汇编里 `[rbp-0x20]`/`[rbp-0x28]` 每轮往返），
  这才是 2–3× 的来源；裸指针写法几乎不变（1.266→1.278）；
- ④ 只慢 4.1%：同址读改写循环的临时值少、`LOADD` 已被外提，它的头寸是
  「同一 `i` 两次 bounds 检查」，也只在 bounds 开时存在（0.956 → 0.768，+24.6%）。

### 4.3 现有杠杆：装载外提的压力闸（不是布局）

`_load_hoist_one` 的 `dcnt` 闸（`hoist_dcnt`，默认 5）按「循环体内不同临时 dst 个数」
判断寄存器压力，超了就不提。夹具 ① 的 `dcnt=7`，所以两条 `LOADD` 都没提。

| 配置 | ① vec.get | ③ raw | 说明 |
|---|---:|---:|---|
| 默认 `1 / 5` | 1.758 | 1.266 | 内层每轮 2 条 `LOADD` |
| `2 / 7` | **1.362** | 1.235 | 两条 `LOADD` 提到循环外，**−22.5%**；剩余 +10% 是 `r*n+c` 乘法式下标（③ 用递增下标） |

（同一内核只换旋钮：1.758→1.362 = **−22.5%**，这是干净的因果；与 ③ 的剩余差是
下标形态不同，不是装载。前一轮 min-of-8 曾量到 1.356 vs 1.333（+1.7%）——
本机 loadavg 2.5–3.6 时 ~1 ms 内核的跨轮噪声就在 ±10% 量级，方向一致。）

但把同一个旋钮用到 5 个代表性 vec 基准上（同机 min-of-5）：

| 基准 | 默认 | `--hoist-per-head 2 --hoist-dcnt 7` | 比 |
|---|---:|---:|---:|
| `b72_sort_insert` | 24.818 | 24.893 | 1.003 |
| `b82_array_fill` | 25.976 | 25.500 | 0.982 |
| `b4_array` | 18.250 | 18.171 | 0.996 |
| `b61_cache_scan` | 6.337 | 6.338 | 1.000 |
| `b54_merge_sort` | 15.915 | 16.088 | 1.011 |

**全部落在 ±2% 噪声内、无系统收益**（与 `docs/07-gaps.md` §5「hoist_dcnt=5 的两次
独立验证」一致：阈值不是越大越好）。所以本任务**不改默认值**，也不把它当 M44 的答案。

## 5. 窄改进候选：逐个评估，全部不落地

「失败模式最安全」的实验（bounds 关时切掉 `_vec_field` 的重复装载等）都会触碰
自举中间态与全量产物，而收益为 0；能证明收益的只有夹具，判据三项看不见。

| 候选 | 失败模式 | 判据三项收益 | 结论 |
|---|---|---:|---|
| A. 「索引已由同一循环条件证明 `< len`」时省掉检查 | 证明错 → **静默越界读**（不是 fail-fast）；b28 的 `while r<n { ... r*n+j ... }` 形状需要「`len=n*n` + 区间运算」才匹配，不是窄证明 | **0**（`--no-bounds-check` 已关检查） | 不落地：风险高、判据 0 |
| B. 同一基本块内 `(h,i)` 重复检查去重（`c.set(i, c.get(i)+…)`） | qlmc 是**非 SSA**：变量 vreg 原地改写，`mov`/`store`/label 都可能让 `(h,i)` 失效；判据错 → 少一次检查 → 越界读。历史「IR 层 CSE ×5」全部校验和错误 | 0（检查已关） | 不落地：与历史失败同族 |
| C. 合并 `[v-8]` 长度 / data 指针读 | **布局不对**：本仓库是 `[data@0, len@8, cap@16]`，没有 `[v-8]`；合并两字段需要 16 字节原子读（XMM + 对齐契约） | — | 不适用；且会引入新的对齐隐式契约 |
| D. 内联布局 `[len][cap][data…]` | 改布局语义 + grow 跨别名句柄传播（9 次失败的死结） | 0（热循环里没 vec） | 任务明令禁止（「不允许改 vec 布局语义或引入新的隐式契约」） |
| E. 发射器把 `cmp` 前那 2 条 `mov` 消掉（`cmp i,[h+8]` 直接编码） | 语义 100% 保持（同一 cmp 操作数），但**所有 bounds-on 产物都会变字节**，违反「非匹配产物逐字节不变」，且过不了自举不动点前的产物红线 | 0（检查已关） | 不落地：产物红线 |
| F. 把 `hoist_dcnt` 默认 5→7 / `hoist_per_head` 1→2 | 寄存器压力闸放开的回退风险（v4.145 实测 dcnt=6 让 b18 慢 0.7%；v4.176 放开到 15 直接 +77%） | 0（三项无 vec） | 不落地；建议作为**独立任务**做 76 项 ABBA（见 §7） |

**候选 A/B 的效果上界可以用现成开关量出来，不需要改编译器**：

- A（省掉检查）的上界 = 同一夹具 bounds 开 vs 关：① `1.758 → 3.901 ms`（**2.22×**）、
  ② `1.677 → 3.789`（2.26×）；判据三项已经在 bounds 关下，恒 **0**。
- B（同址检查去重）的上界 = 夹具 ④ `0.768 → 0.956 ms`（**+24.6%**，且只是一次
  `get` 与一次 `set` 同址的重复检查）；判据三项恒 **0**。
- 也就是说：即使 A/B 实现得完全正确，判据三项也**动不了 ≥2%** —— 这是
  「优化路径不存在」，不是「优化不够好」。这正是本任务不改代码的判据来源。

## 6. 本任务实际执行的验证（全部真实输出）

1. **冷编基线**：`/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/vec/qlmc_base`
   → 1,585,922 B，md5 `5c74ccde1a3302e9f13117df5cdf3b7e`；与主树 PE 编译器
   （`7ab13158…`）编同一探针的 ELF **逐字节相同**。
2. **冷编不动点**：`qlmc_base → self1 → self2` 三个 md5 全同
   （`5c74ccde…`），`cmp` 通过 → `FIXPOINT-OK`。
3. **产物 A/B（x86-64 红线）**：`tools/dev/product_ab.py --base 主树PE --new qlmc_base
   --targets elf` → `118 夹具：109 逐字节相同 + 9 两侧同拒 + 0 差异` → `PASS`。
4. **门禁**：
   - `tools/dev/check_bad.py` → `PASS：107 个负向用例全部两侧按预期编不过`；
   - `tools/dev/check_docs.py` → `PASS：无过期断言、索引完整、版本目录完整、数字单一来源`；
   - `tools/dev/check_cases.py --strict --max-gap 108` → `RATCHET PASS：108 <= 108（没有新增）`。
5. **夹具两侧一致**：`tests/vec_inline_test.qma` 用 qlmc（ELF）与 stage-0（`--target native`）
   各编一次，checksum 行**逐字节相同**（`613625000` ×3、`5299885` ×2）。登记进
   `tests/qlmc_test.py` 的 `CASES` 后，用同一套 harness 单跑该用例：
   `[PASS] vec_inline: 与 stage-0 输出逐字节相同（46 字节, rc=0）`。harness
   汇总行全绿（本文件不重复写通过计数 —— 数字单一来源在 `docs/06-status.md`）。
6. **基线 bench**：§3.4 的三项 run.py 表（JSON 留 `/tmp/vec/bench_base.json`）。

## 7. 建议（给 Lead 的下一步）

1. **M44 的判据要换靶**。`b28/b23/b59` 已经被源码层改写绕开 vec，**任何 vec 降低
   改动在它们身上恒为 0**（不是「没收益」，是「路径不存在」）。可用的三种替代：
   (a) 用 `tests/vec_inline_test.qma` 的 ①/③ 比值当 M44 指标（当前 1.30，目标 1.00）；
   (b) 给三项加 `[bench.<id>] bounds="on"` 的并行口径（能看见检查类改进，但那会改变
       基准默认口径、数字不可与今天直接比）；
   (c) 从 `f864e07^` 取一份 vec 写法基准当「M44 专用基准」，单独进表、不进总表。
2. **先做「装载外提压力闸」的 76 项 ABBA**（`--hoist-per-head 2 --hoist-dcnt 7`）：
   夹具 −22.5%，但 5 个代表性基准 0%；需要一个 4 趟 ABBA 才能判断默认值该不该动。
   这是**现成 pass 的旋钮**，风险远小于改布局，也不需要 `&vec` 契约。
3. **内联布局**按 `VEC-INLINE-PLAN` 走：前置 `&T`（已完成）+ 布局语义与 `&vec` 传参
   约定（**需任务书放开**）+ stage-0 同步布局（避免「新代码编旧布局」的中间态）。
   在「不改布局语义」的约束下，M44 没有可落地空间。
4. **文档同步（本任务未做，属 `docs/07-gaps.md` 写作范围）**：`docs/perf/ANALYSIS.md` §1 的
   「`v.get` 6 条 vs C 1 条」和 `docs/handoff/PERF-ROADMAP.md` §1 的同表应改成两行：
   bounds 关（基准口径）**0 条**（`LOADD` 已被 v4.172 外提）、bounds 开 **5 条**。

## 8. 未做 / 诚实边界

- **没有改编译器**：本任务不落地任何代码改动（理由见 §5）；`VERSION` 未动。
- **没有跑 76 项全量 ABBA**：只做了三项判据基线 + 5 个代表性基准的旋钮对照
  （min-of-5、单趟）；机器 loadavg 2.5–3.6，同机还有其它收敛任务，数字只能横向比。
- **夹具的门禁口径是 checksum 行**：`T` 计时行带参数才打印，因此不能用来抓
  「计时退化」——计时退化仍需单独脚本按 min-of-8 比（§4.2/§4.3 的命令）。
  夹具已登记为 `CASES` 的 2 元组真差分（PE 侧 stage-0 vs qlmc），覆盖
  「两种写法校验和必须相同」这一语义面。
- **没有重测 A64 / PE 侧**：vec 降低是后端无关的 IR 层，本任务未动代码，故无影响面。
- **历史失败只做了文献复盘**（未重放 v4.44–v4.49 补丁）：补丁本身已不在树上，
  重放需 12 分钟/轮的自举环境，且 07-gaps 已把死结定性，重放不产生新信息。

## 9. 提交

| 提交 | 内容 |
|---|---|
| `87ae994` test(vec): vec_inline_test 口径夹具 + 登记 2 元组真差分（M44） | `tests/vec_inline_test.qma`、`tests/qlmc_test.py` |
| 本文件所在提交 docs(vec): M44 分析报告 | `docs/reports/VEC-INLINE-REPORT.md`（`git log -1 -- docs/reports/VEC-INLINE-REPORT.md`） |
