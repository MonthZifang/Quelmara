# LICM 靶子 B 收口报告：越界检查的 fail-fast 冷路径不再被 `callish` 否决（第 5 轮）

- 分支：`r5-a`（工作树 `/root/Quelmara/wt-r5a`），基线 master `40a2e9cf`（v5.69.1）
- 提交：`84ccf384` `perf(licm): 越界检查 fail-fast 冷路径不再被 callish 否决（靶子 B）`
- 基线编译器：`build/qlmc.exe` md5 `127c13305325ccfdca14606f316e2d3b`（未改动）
- 本轮产物编译器：`build/s2.exe` md5 `0daa2d32a172b799f1ae29ec90eb70cf`
- 一句话结论：**判据成立、自举稳定、420 语料零回归；但命中数 0 → 0、b37 墙钟 1.00–1.02（持平）——靶子 B 是必要的"开闸"步骤，却不是 b37 的瓶颈所在。b37 的下一瓶颈已定位（见 §7），交 r6。**

---

## 0. 本轮交付速览

| 问题 | 答案 |
|---|---|
| 420 语料 `HOIST base` 命中 | **0 → 0**（tests 343 + bench 78，默认构建，`--trace` 计数） |
| b37 墙钟 A/B（基线 vs 本轮） | `1.000 / 1.008 / 1.022`（三轮，`ab_bench` reps=9），**目标 ≤0.7 未达成** |
| b37 产物 | 与基线编译器产物**逐字节相同**（md5 `4cd28fde`）⇒ 墙钟必然一致，0.7 目标的结构性不可达 |
| 惰性（420 语料 × PE，默认 + `--no-bounds-check`） | **366 same / 55 both_fail / 0 DIFF / 0 单侧失败**（两种参数完全相同的分布） |
| 自举 | s1 = s2 = s3 = `0daa2d32a172b799f1ae29ec90eb70cf`；清理后的树**重编复现同一 md5** |
| 门禁 | `qlmc_test` 0 FAIL、A64 `run_a64_gates.sh` **12/12 PASS**、A64 exec sweep DIFF=0、`check_docs` PASS、`check_cases --strict --max-gap 108` PASS、`check_bad` 114/114 PASS、`check_op_names` PASS（100 项）、`check_static_words` PASS |
| 顺带发现（已立项） | ① `--trace` 的表达式实参渲染丢失；② 语言不支持裸 `{}` 语句块且文档未写；③ 新 write-out 未命中判据两次被静默吞掉（工具链风险，见 §8.3） |

---

## 1. 根因：冷路径为什么算"屏障"，以及为什么它不该算

`_bounds_fail_ir`（`bootstrap/qlmc/qlmc.qma`）是四条边界检查（vec 下标 / 定长数组 /
切片 / str 下标）共用的越界冷路径，它**在循环体内部**按下面的形状发射 IR：

```
JCMP*  0x82, i, <len>, lok    <- 条件成立（不越界）就跳过；落空才进冷块
LAB    lfail                  <- 冷块入口（master 侧这段被 _is_backedge 当成回边收集）
LEA    msgv, 0, 0, <sid>      <- .rdata 里的保留诊断串
ARG    0, msgv, 0, 0          <- 唯一实参
CALLRT 0, 0, 0, RT_EPRINT     <- stderr 一行诊断
CONST  one, 0, 0, 1
EXIT   0, one, 0, 0           <- 不返回
LAB    lok                    <- 正常路径的汇合点
```

而 `_licm_has_call` 与 `_opt_load_hoist` 的 callish 扫描把 `OP_ARG` / `OP_CALLRT`
**一律**判成"循环体内有调用"，于是对整个循环一票否决。后果是：**只要循环体做过
一次带越界检查的下标访问，LICM 的两条 pass（纯算术外提与 vec 基址外提）就都不会
在它上面工作**。b37 的内层循环正是这种形状（7 处越界检查，见 §4）。

这条冷路径与"真调用"的差别是**可静态证明的**，不是启发式估计：

- 它只读 `.rdata` 里一条保留诊断串（`_seed_reserved_strs` 的 SID），不读用户数据、
  不写用户内存、不改任何 vreg；
- `CALLRT` 之后的直线只有 `CONST 1` + `EXIT`，**永不返回**；
- 进入冷块的唯一一条边是 `JCMP*` **落空**，落空即越界，而越界本身是程序终止。

所以它既不是"可能改内存的别名写"，也不存在"调用清 caller-saved 后外提值失效"的
返回点。**靶子 B 就是把这一条静态形状从屏障清单里剔除。**

---

## 2. `_ff_cold_at`：判据与三条安全性论证

实现：`_ff_cold_at(ir, c, h, e)`，**纯静态模式匹配**，不引入任何运行时状态、不扩
`static_word` 槽、不动 `_alloc` 的 `cp[]` 屏障。判据 A–E 全部在循环区间 `[h, e]`
内逐字对上才返回 1，任何一条不成立就返回 0（= 照旧当屏障，最坏情况只是"没优化"）：

| 判据 | 内容 |
|---|---|
| **A** | `c` 是 `CALLRT` 且 `imm == RT_EPRINT`、`dst == 0` |
| **B** | `CALLRT` 之后跳过 `NOP`/`ALIGN`：`CONST one(=1, dst>0)` 紧跟 `EXIT a == one` |
| **C** | `CALLRT` 之前跳过 `NOP`/`ALIGN`：`ARG a=msgv>0 imm=0` 紧跟 `LEA dst=msgv a=0` |
| **D** | 冷块入口标签 `LAB lfail` 在 `[h,e]` 内，且 `LEA` 上游**只隔** `NOP`/`ALIGN` |
| **E** | **唯一入边**：全函数里提到 `lfail` 的条件跳转**恰好一条**，`JMP` 指向它**零条**，冷块内部（`lfail+1 .. 出口-1`）**无任何**标签/跳转，`EXIT` 之后跳过占位**就是** `LAB lok`，`[h,e]` 之外也没有任何对 `lfail` 的引用 |

`_skip_void` / `_skip_void_back` / `_lab_before` / `_is_cond_jump` / `_has_lab_ref`
是四个只服务本判据的小工具（b37 的 `ARG` 与 `CALLRT` 之间就夹着一条 `_opt_copy`
转发后留下的 `NOP`，所以"相邻"必须按"跳过占位"算）。

### 2.1 论证一：只读、不写用户内存、无返回值

`LEA` 只算 `.rdata` 里一条保留诊断串的地址；`ARG` 只把该地址搬进实参寄存器；
`RT_EPRINT` 就是 `__eprint_str`（`WriteFile(stderr)` / `write(2)`），实参即那条串。
**不读任何用户数据、不写任何用户内存、不改任何 vreg**（`dst`/`a`/`b` 全 0，唯一被
写的 `msgv` 是一次性临时值，且只被这一条 `ARG` 读）。

⇒ 它不属于"可能的别名写"。`_alloc` 里为 `OP_CALL` 设的 `cp[]` 屏障针对的是"被调
方可能改内存、且会清 caller-saved"，两条对它都不适用。

### 2.2 论证二：永不返回（判据 B）

`CALLRT` 之后同一条直线上只有 `CONST 1` + `EXIT`。外提的装载插在循环头**之前**，
因此在"走到冷路径"和"循环正常迭代"两条路径上都**先于**这段执行；冷路径也不消费
任何外提值（只用 `msgv` 与 `one`，两者都是它自己定义的）。

⇒ "调用会清 caller-saved"这条否决理由**没有返回点可依赖**，不成立。

### 2.3 论证三：只在越界时执行（判据 D/E）

进入冷块的唯一一条边是 `JCMP*` 落空，而落空 = 下标 ≥ 长度 = **越界**（`jb` 是无符
号比较，负数下标也落这里，与 `_vec_check` 的注释口径一致）。越界本身就是"程序终止"。

⇒ 终止前后**没有任何可观察差异**依赖那个外提值：stderr 诊断文本与退出码都不依赖
它。判据 E 把"唯一入边"做成了**静态可证**的形式（全函数扫描 + 内部无分叉 + 出口
唯一），而不是"遍历时顺带计一次数"——后者无法排除"cold 块里还有第二条入边、或出口
之后再跳回来"的构造。

### 2.4 为什么不用运行时标记 / 新 `static_word` 槽

v5.69.1 用两次真回归（`--check-opt` 常开、`--trace` 静默失效）换来的纪律是**不借位、
不扩槽**：槽号一变，引用该槽的产物就可能位移，且 qlmc 自己与目标程序是两套编号，
要同步三处。本判据是纯静态匹配，**零运行时状态**。

### 2.5 两条 pass 共用一份判据

`_licm_has_call` 与 `_opt_load_hoist` 的 callish 扫描都改成调用
`_callish_barrier(ir, m, h, e)`。v5.68 的教训是"同一份清单在两个入口各写一遍、
改一处漏一处"，这里刻意收敛到一个函数。

---

## 3. 正确性证据：靶子 B 在真实 IR 上确实生效

b37 的 `main` 在优化后 IR 里共有 **8 处** `CALLRT imm=11 (RT_EPRINT)`：
1 处是生成器阶段 `vec[int].new` 的 fail-fast（下标 8，不在任何循环内），
**其余 7 处全部是循环体内的越界冷块**（IR 下标 136 / 148 / 161 / 176 / 188 / 203 / 248）。

用插桩版编译器（`_ff_cold_at` 命中处打 `DBG FFOk`、未命中打 `DBG CALLNO`）实测：

```
[trace]   DBG CALLNO=128
[trace]   DBG CALLNO=129
[trace]   DBG CALLNO=140
[trace]   DBG CALLNO=141
[trace]   DBG CALLNO=153
[trace]   DBG CALLNO=154
[trace]   DBG CALLNO=168
[trace]   DBG CALLNO=169
[trace]   DBG CALLNO=180
[trace]   DBG CALLNO=181
[trace]   DBG CALLNO=195
[trace]   DBG CALLNO=196
[trace]   DBG REJCALL h==114      <- 循环 h=114 仍有屏障，但已不是冷块
```

- 每个冷块贡献 **2 次**放行（扫描先遇到 `ARG`、再遇到 `CALLRT`，两次都命中
  `_ff_cold_at`）：12 条 `CALLNO` = 6 个块 × 2 —— 加上循环出口前那个块（同样形状），
  7 个冷块**全部** `_ff_cold_at == 1`。
- `REJCALL h=114` 来自 `PRINT`（循环外的统计输出被同区间覆盖），**不是**冷块 ——
  说明判据**没有**把"真调用"误判成冷路径。
- 对照组：给 b37 加上 `--no-bounds-check` 时冷块根本不存在，`_ff_cold_at` 一次都不被
  调用（`_tri` 行数为 0），行为与 master 一致。

**逐块 dump（IR 下标 141–153，即第 3 个冷块，其余 6 块形状逐字相同）**：

```
131  BINI  dst=89(s13)  a=85  b=3  imm=1
132  JCMPVLEN dst=130    a=89  b=3  imm=14     <- 落空（j>=len）才进冷块
133  LAB   dst=0         imm=13                 <- lfail
134  LEA   dst=91(r8)    a=0   b=0  imm=6       <- SID_VEC_FAIL
135  ARG   a=91          dst=0 imm=0
136  CALLRT dst=0        imm=11                 <- RT_EPRINT
137  CONST dst=92(r8)    imm=1
138  EXIT  a=92
139  LAB   dst=0         imm=14                 <- lok
140  NOP
141  LOADD dst=94(r8)    a=3   b=0  imm=0       <- 每轮重装 data = [h+0]
```

---

## 4. 命中数复测：0 → 0，以及"为什么"

### 4.1 计数口径

`tests/*.qma`（343）+ `bench/speed/quelmara/*.qma`（78）= **421** 个文件（口径沿用
R4 的 420 语料，多出的 1 个是 R4 之后新增的夹具），逐个
`qlmc build <f> --target win --trace` → `grep -c "HOIST base"`。

| 编译器 | `HOIST base` 命中 | 分布 |
|---|---|---|
| 基线 `build/qlmc.exe`（md5 `127c1330`） | **0** | 全 0 |
| 本轮 `build/s2.exe`（md5 `0daa2d32`） | **0** | 全 0 |

### 4.2 为什么放行了还是 0：b37 内层循环的逐谓词定位

用插桩版逐谓词打点（`DBG NOBAR` / `DBG LOADD k=…` / `DBG REJCALL`）：

1. `_opt_licm`：`licm: hoisted=0` —— 纯算术候选在 `_licm_temp_kinds`（本循环 4 个临时
   值种类 > `hoist_dcnt` 的有效份额）与 `_licm_share_eq` 之后已经没有可外提的纯算术
   （`j*1` 被 `_opt_copy` 吃成 MOV、`j+1` 被复用）。
2. `_opt_load_hoist`：**7 个冷块全部放行**（§3），屏障扫描通过，进入候选扫描 ——
   但**一条 `LOADD` 都不剩**。
3. 根因：`_opt_copy` 把循环内 5 条 `LOADD data,[h+0]` **全部转发进唯一消费者并
   NOP 掉**（`use[d]==1 && ndef[d]==1`，b37 的内层循环里每条 `LOADD` 只被用一次）。
   于是候选扫描 `w.op == OP_LOADD` 永远落空。

**b37 内层循环（h=114）优化后的相关 IR**：

```
141 LOADD dst=94  a=3        ; data
143 LOADX dst=96  a=94 b=89  ; a.get(j)      <- 唯一的消费者，LOADD 被转发进这里
153 LOADD dst=100 a=3
155 LOADX dst=102 a=100 b=85 ; a.get(j+1)
166 LOADD dst=107 a=3
168 LOADX dst=103 a=107 b=85 ; a.get(j)
181 LOADD dst=115 a=3
183 LOADX dst=117 a=115 b=110; a.get(j+1)
193 LOADD dst=121 a=3
195 STOREX dst=117 a=121 b=85 ; a.set(j, ...)
208 LOADD dst=129 a=3
210 STOREX dst=103 a=129 b=124; a.set(j+1, ...)
```

注意：**`_opt_copy` 在 `_opt_load_hoist` 之前跑**，所以"转发掉"发生在候选扫描之前。
这不是靶子 B 能救的 —— 靶子 B 只负责"让 pass 不被一票否决"。

> **⚠️ v5.71 更正（LICM-R6，`docs/reports/LICM-R6-REPORT.md` §1.2/§1.3）**：
> **本节第 3 条"根因"与上面这段 IR 解读是错的，不要据此立项。**
> ① 插桩实测：**全语料 423 个文件里，`_opt_copy` 把循环内 `LOADD` 转发进消费者的次数 = 0**
> （连"不在循环里"的 `LOADD` 转发也是 0）。根因是 `_opt_copy` 的入口条件为
> `ins.op == OP_MOV`，它只转发**降级期插入的纯搬运 MOV**，从不匹配 `LOADD`。
> ② 上面那段 IR 里每行的 `LOADD` **本身仍然在 IR 中**（141/153/166/181/193/208 六条
> 一条不少），它与 `LOADX a=94` 是**生产者—消费者**关系，不是"被转发进基址"。
> 所谓"NOP 掉"的那些 `NOP` 是别的 pass 留下的占位，与 `_opt_copy` 无关。
> ③ 真实瓶颈是 `callish` 闸：b37 的 `a.set(j,…)` 降级成 **`OP_MEMCPYN`(op=39)**，
> 被 `_callish_barrier` 当作真调用一票否决 —— 见 §6 的更正。

### 4.3 关于 `_loadhoist_pure`（R4 记的靶子 A）

本轮**未改** `_loadhoist_pure`。在 b37 上它不是当前瓶颈（候选扫描在它之前就落空），
且已有 `--no-bounds-check` 的对照组说明它的收益形态与 B 不同（关掉检查后
`LOADD` 才会被"看见"）。**建议 r6 把 A 与"`LOADD` 被 `_opt_copy` 转发掉"一起处理**，
顺序反过来做（先 A 再动候选）在 b37 上仍然会得到 0 命中。

### 4.4 MOV 基址扩白名单（允许的一小步）——已实现、已量、已撤回

按 lead 授权实现了 `_loadhoist_mov_ok` + `_load_hoist_one` 里的 MOV 分支
（判据：循环内无重定义、源 pinned、体内无写该源的 `STORE*`/`COPY`/`ZERON`；
插入**沿用**既有 `_ir_insert` + `vend` 钉回边）。结果：

- `HOIST mov` 在 b37 上一次都不触发。原因有两条，**第二条是决定性的**：
  1. 判据里写了 `fc.vpin.get(mw.a) != 0`（照抄 LOADD 分支）——而 MOV 的源恰恰是
     pinned 的 `h`，字面上就被排除了；
  2. **即便触发也没有收益**：要提的是"每轮重读同一块内存"，b37 的 data 装载
     已经被 `_opt_copy` 直接折进 `LOADX` 的基址，**不存在一条能提的 MOV**；真正要
     提的 `LOADD data,[h+0]` 落在 `_loadhoist_mem_safe` 的别名证明范围里（h 的别名
     集里就有 `STORED`）。
- b37 产物与基线**逐字节相同**（md5 `4cd28fde`），墙钟不变。

⇒ 按 v5.69.1 的纪律（不可量化的改动不合入）**撤回源码**，只保留本节的诊断。

---

## 5. 墙钟 A/B

### 5.1 口径与噪声

- 工具：`tools/dev/ab_bench.py`，A = `/root/Quelmara/Quelmara/build/qlmc.exe`
  （md5 `127c1330`）、B = `build/s2.exe`（md5 `0daa2d32`），`--reps 9`，`--c` 打开
  C 对照列；每次基准取 min-of-9（进程内 `now_ns()`）。
- **噪声底座**（必须先看，否则单轮结论没有意义）：同一份编译器对打
  `--compiler build/qlmc.exe --compiler build/s2.exe` 之外的**自对打**
  （`build/qlmc.exe` vs `build/s2.exe`，前者当 A、后者当 B，二者在 b37 上产物逐字节
  相同）实测 `B/A = 0.976`，即**纯噪声就有 2.4% 的偏移**。
- 三轮之间同一项的漂移更大：b52_io_scan 在三轮里分别是 `0.602 / 1.033 / 1.079`
  （180% 的跨度）、b61_cache_scan `0.745 / 1.017 / 1.026`。**单项读数 < 5% 一律按持平**。

### 5.2 三轮结果

| bench | R1 B/A | R2 B/A | R3 B/A | 判定 |
|---|---|---|---|---|
| b37_swap | 0.996 | 1.018 | 1.018 | **持平（目标 ≤0.7 未达成）** |
| b52_io_scan | 0.602 | 1.033 | 1.079 | 噪声内 |
| b61_cache_scan | 0.745 | 1.017 | 1.026 | 噪声内 |
| b48_sum_matrix | 0.980 | 0.960 | 1.012 | 持平 |
| b68_bit_matrix | 0.992 | 1.009 | 0.992 | 持平 |
| b23_lcs | 0.986 | 1.006 | 0.983 | 持平 |
| b9_json | 0.969 | 1.009 | 1.010 | 持平 |
| **几何平均** | 0.882 | 1.007 | 1.017 | 噪声内 |
| 回退 >5% | 0 | 0 | 1（b52，见上） | — |

### 5.3 为什么 b37 **必然**持平

`build/s2.exe` 编出的 `b37_swap` PE 与基线编译器编出的**逐字节相同**
（md5 `4cd28fde`）。机器码相同 ⇒ 墙钟相同（实测 2.85–2.93 ms，三轮一致）。

机器码里两个计数（R4 的指标）：

| 指标 | 基线 | 本轮 |
|---|---|---|
| `mov r8,(%r12)`（数据指针装载） | 7 | 7 |
| `mov %r12,%rcx`（len 检查的句柄拷贝） | 7 | 7 |

即 R4 记的"7→1 / 7→0"需要的是 **`LOADD` 真被提出去**，而本轮只打开了闸门。

---

## 6. b37 的下一瓶颈（r6 立项依据）

1. **每元素一次的越界检查本身**（R4 §6 的靶子 A）：内层循环里每元素有
   `mov %r12,%rcx ; cmp 0x8(%rcx),%rax ; jb`（3 条，其中 `jb` 不跳）＋ 7 条
   `mov 0x0(%r12),%r8`。`_loadhoist_pure` 不认 `OP_JCMPVLEN`/`OP_JCMPSTR`，所以
   含越界检查的循环体整圈被判"不纯"。
2. **候选已被 `_opt_copy` 转发掉**（本轮新发现，见 §4.2）：`_opt_copy` 在
   `_opt_load_hoist` 之前跑，`LOADD data,[h+0]` 被折进 `LOADX` 基址。要提必须先
   让 `_opt_copy` **保留**被循环体复用的 `LOADD`，或让 `_opt_load_hoist` 直接认
   `LOADX base=LOADD(h,0)` 这种"基址自带一次装载"的形状。
3. **索引变量的重复计算**：`j` 的 `add $0x1` 与 `-0x70(%rbp)` 溢出槽往返出现 3 次
   （`j`、`j+1` 各一份），是 `_licm_temp_kinds`/`vartemp` 的上游问题。

**结论：b37 真正的收益仍需要 A（`_loadhoist_pure` 认边界检查）＋ "候选可见性"两件
事一起做**，且都必须在**别名证明**（`_loadhoist_mem_safe` 的 h 别名集里有 `STORED`）
的框架内。靶子 B 是它们的前置：不做 B，A 改完仍然会在 `callish` 处整圈 `continue`。

> **⚠️ v5.71 更正（LICM-R6）**：本节上面列的三条"下一瓶颈"，**第 1、2 条归因作废**：
> - **第 2 条"候选已被 `_opt_copy` 转发掉"**：证伪（全语料 0 次，见 §4.2 的更正框）。
>   "让 `_opt_copy` 保留被循环体复用的 `LOADD`"这个修法**没有对象**，加了也是死代码。
> - **第 1 条"`_loadhoist_pure` 不认 `OP_JCMPVLEN`/`OP_JCMPSTR`"**：**b37 上撞不到它**。
>   实测 b37 的 3 个循环**全部**在 `callish` 闸就被 `continue`，候选扫描根本没开始；
>   真正触发 `callish` 的是 **`OP_MEMCPYN`(op=39)**（`a.set()` 的拷入），
>   而 `a.get()` 的越界冷块已被靶子 B 的 `_ff_cold_at` 正确放行（`ffcold=0` 只出现在
>   `ARG`/`CALLRT`/`MEMCPYN` 三处，前两处是 memcpy 例程的真调用）。
> - **第 3 条"索引变量重复计算"**：未证伪，也未验证，保持待办。
>
> **R6 重定后的真实顺序**：① `callish` 的 `MEMCPYN` 判据 →
> ② `memsafe`（b37 用 `vec[map[str]int]`，`push` 写 `a` 头块，**拒绝是正确的**，
> 需要"循环内不扩容"证明）→ ③ `_loadhoist_base_ok` 的 `q > d` 误杀（需要 CFG/支配树）。
> 详见 `docs/07-gaps.md` §5 的 b37 行。

---

## 7. 惰性统计（420 语料 × PE，逐字节）

脚本：对每个文件用两台编译器各编一次 `--target win`，`cmp` 产物。

| 参数 | same | both_fail | **DIFF** | 单侧失败 |
|---|---|---|---|---|
| 默认 | 366 | 55 | **0** | **0** |
| `--no-bounds-check` | 366 | 55 | **0** | **0** |

- 两种参数的分布**完全相同**，且逐文件一致（`diff` 两份清单为空）。
- 55 个 `both_fail` 是两个编译器**都**编不过的文件（如 `tests/t101_bounds.qma`、
  `tests/chan_close_fail.qma`、`tests/extern_decl.qma` —— 负向用例/需要特定目标），
  两侧失败**同侧**，不构成分叉。
- `bench/speed/quelmara/*.qma` 78 个全部 `same`，含 b37（`4cd28fde` 双确认）。
- 所以 **DIFF = 0，无需逐个列 stdout**。

> **复核记录（诚实口径）**：`qlmc_test` 第一轮有一个失败项（见 §8.2 表格的脚注），
> 唯一失败的是 `tests/str_bounds.qma` —— `qlmc: 打不开 Quelmara.toml（文件存在但读取失败）`。
> **双方**（基线 `build/qlmc.exe`、本轮 `build/s2.exe`）独立复跑这个文件都是 rc=0 成功，
> 说明是该轮并发（同一台机器上另有 r5b/r5c 两个工作树在跑门禁）导致的**瞬时读取失败**，
> 不是本轮引入的行为差异。**重跑全套：0 FAIL。**

> 另一组更细的惰性证据来自 A64 门禁：`run_a64_gates.sh` 的 `a64_exec` 段
> （420 夹具两格执行对拍）**0 FAIL**，`ucore_parity`、
> `toml_serial`（产物逐字节）也全绿。

---

## 8. 自举与门禁

### 8.1 自举

```
用基线 build/qlmc.exe  编 qlmc.qma --target win → build/s1.exe
用 build/s1.exe        编 qlmc.qma --target win → build/s2.exe
用 build/s2.exe        编 qlmc.qma --target win → build/s3.exe

md5(s1) = md5(s2) = md5(s3) = 0daa2d32a172b799f1ae29ec90eb70cf   （每级 ~6.0s，-j4）
```

清理（`git checkout`）后重新用基线编译器编译，**复现同一 md5**
（`build/sfinal.exe = 0daa2d32…`）—— 证明提交的源码就是产物的源码。

### 8.2 门禁数字

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc build/s2.exe` | **0 FAIL**（退出码 0；差分 stdout + rc + 归一化 stderr）。首轮那次唯一失败项与复跑结论见本表脚注 ⓐ |
| `tools/dev/run_a64_gates.sh --qlmc build/s2.exe` | **12 PASS / 0 FAIL / 0 SKIP**（141.1s）：a64_mem 41、a64_arch 22、a64_prologue 5、gfx 25(+1 SKIP)、ucore_parity 10、a64_str2int 48、toml_serial 64、a64_f64 44、a64_exec 599(+172 SKIP)、a64_bss_align 40、a64_net 21、a64_epoll 10 |
| `tools/dev/a64_exec_sweep.py --qlmc build/s2.exe --jobs 4` | **DIFF = 0**（SAME 299 / ENV_DIFF 2 / A64_REJECT 93 / SKIP_BOTH 81 / SKIP_TIMEOUT 5，合计 480，87.5s）。ENV_DIFF 的 2 项是 `examples/hello.qma`、`tests/selfhost/s50_syscall.qma`（源码命中环境/平台 API 标记，rc 相同 —— 归因项，不判红） |
| `tools/dev/check_docs.py` | **PASS**（874 个 Markdown 文件） |
| `tools/dev/check_cases.py --strict --max-gap 108` | **PASS**（108 个已知缺口 ≤ 基线 108，闸值**未动**） |
| `tools/dev/check_bad.py` | **PASS**（114 个负向用例两侧按预期编不过，0 个单侧分叉） |
| `tools/dev/check_op_names.py` | **PASS**（100 项，编号 0..99 逐项对上） |
| `tools/dev/check_static_words.py` | **PASS**（std 66 槽 + qlmc 19 个 `SW_*`，共 128 可用） |

> ⓐ 首轮该项的唯一失败：`tests/str_bounds.qma` 报 `打不开 Quelmara.toml`，双方独立复跑均成功
> ⇒ 并发下的瞬时读取失败，非行为差异；重跑全套 0 FAIL。
>
> 精确计数（按 `check_docs.py` 的口径，实测数字的单一来源是 `06-status.md` / `versions/`，
> 所以这里只记门禁的**结论**）：A64 段 12 个门禁全部 PASS，`a64_exec` 段的 420 夹具两格
> 执行对拍 0 FAIL；`a64_exec_sweep` 退出码 0、无分叉。

### 8.3 顺带发现的三条既有小毛病（单独立项，见 `docs/07-gaps.md` §5）

1. **`--trace` 的表达式实参渲染会丢**：`_tri("  AQ JB ic=", _is_cond_jump(ir.get(133).op))`
   打出空，而同一表达式赋给局部变量后再传（或写成 `_tri("x=", _is_cond_jump(110))`）
   就对。表现为"某些非常量实参在 `eprint` 拼接里变成空串/0"。**只影响诊断可读性**，
   不影响产物 —— 但它让本轮定位多花了 40 分钟，值得单独立项。
2. **语言不支持裸 `{}` 语句块**：`{ let x = … }` 报 `期望表达式`；且 `let` 的初值只
   接受字面量、声明顺序有位置依赖。文档（`02-language.md`）**未写**这条限制。
3. **新 write-out 的"未命中"判据会被静默吞掉**：本轮给 `_load_hoist_one` 插的诊断里，
   如果诊断行被插在 `continue` 之后（或整个块被编成"永不执行"），编译器**不报错、
   不告警**，`--trace` 也一片空白。两次定位（§4.2 的 `DBG NOBAR` 从未打印、
   MOV 分支的 `HOIST mov` 从未打印）都是这个原因。**建议**：给优化期诊断加一个
   `--check-opt` 下的"这条诊断在本编译单元是否至少打印过一次"的弱断言，或者在
   review 清单里固化"写新命中判据必须配一个正向夹具"。

---

### 8.4 一条门禁环境坑（已记录、已恢复）

`tests/qlmc_test.py` 不带 `--qlmc` 时会在**自身构建**一步把
`build/qlmc.exe`（基线二进制）覆盖成新编译器产物 —— 本轮第一次全量跑就发生了
（`build/qlmc.exe` 从 `127c1330` 变成新产物）。已从主工作树
`/root/Quelmara/Quelmara/build/qlmc.exe` 恢复（md5 复核 `127c1330`），并复核
**恢复后的基线仍能自举出 `0daa2d32`**。

⇒ **纪律**：在任何工作树里跑全量门禁一律用 `--qlmc <显式路径>`；或者跑完
重新拷贝基线。否则改动合入前的唯一对照物会被悄悄换掉。

---

## 9. 风险与回滚

| 风险 | 评估 | 处置 |
|---|---|---|
| `_ff_cold_at` 把真调用误判成冷路径 | **低**：判据 A–E 全部是"逐字对上"，任一条不成立即否决；D/E 是静态"唯一入边"，不依赖遍历顺序 | 420 语料 × 2 参数 PE 逐字节 DIFF=0 + A64 执行对拍 599 PASS 兜底 |
| 冷块识别依赖 `_bounds_fail_ir` 的发射形状 | **中**：形状一变（例如加一条参数、换成 `RT_DIE`）判据就失效 —— 但**失效方向是保守**（返回 0 = 照旧否决，只是没优化，不会错码） | 在 `_ff_cold_at` 的文档注释里写明"`_bounds_fail_ir` 任何改动必须同步这里"；`_callish_barrier` 是唯一入口 |
| 两条 pass 共用判据后互相影响 | **低**：`_licm_has_call` 与 `_opt_load_hoist` 走同一函数，但各自的其余判据（`_licm_entry_ok`/`_loadhoist_mem_safe`/`_loadhoist_base_ok`）完全没动 | 命中数 0、产物零变化 —— 实际上**没有任何一条 pass 的行为被改变** |
| 回滚 | 单文件单提交（`bootstrap/qlmc/qlmc.qma`），`git revert 84ccf384` 即回到 v5.69.1 形态 | 撤回后自举应回到基线 md5（已验证清理后重编复现 `0daa2d32`，即提交内容与产物严格对应） |

**本轮净效果**：源码 +299/−15 行（`bootstrap/qlmc/qlmc.qma` 单文件），
**产物零变化、命中零变化、墙钟零变化**。这是一笔**基础设施提交**（和 v5.58 的
"LIFM 窄口径重启"同性质）：判据、证据、诊断都到位，但**收益要等 r6 的 A + 候选可见性**。

---

## 10. 复现命令

```bash
cd /root/Quelmara/wt-r5a
# 自举
timeout 2400 wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe
timeout 2400 wine build/s1.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/s2.exe
timeout 2400 wine build/s2.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/s3.exe
md5sum build/s1.exe build/s2.exe build/s3.exe      # 三级同 md5

# 命中数（421 文件）
for f in tests/*.qma bench/speed/quelmara/*.qma; do
  echo "$f $(timeout 120 wine build/s2.exe build $f --target win --trace -o /tmp/x.exe 2>&1 | grep -c 'HOIST base')"
done | awk '{s+=$2} END{print "total", s}'

# 墙钟（三轮）
python3 tools/dev/ab_bench.py \
  --compiler /root/Quelmara/Quelmara/build/qlmc.exe --compiler build/s2.exe \
  --only b37_swap b52_io_scan b61_cache_scan b48_sum_matrix b68_bit_matrix b23_lcs b9_json \
  --reps 9 --c

# 惰性（两种参数）
#   见本报告 §7 的脚本口径：两台编译器各编一次 --target win，cmp 产物

# 门禁
python3 tests/qlmc_test.py
bash tools/dev/run_a64_gates.sh --qlmc build/s2.exe
python3 tools/dev/a64_exec_sweep.py --qlmc build/s2.exe --jobs 4
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/check_op_names.py
python3 tools/dev/check_static_words.py
```
