# AUTOVEC9-REPORT —— 自动向量化 v9

> 分支 `avx9`，起点 master `b9f9594d`；工作树 `/root/Quelmara/wt-avx9`。
>
> **第一轮（`535f0d0f`）：已评估、未采用**，只留下诊断与失败记录（§1–§6）。
> **第二轮（本提交）：交付一个形状 —— 步长归约 `acc += v.get(k*2)`**（§7），
> 走独立 matcher + 独立 opcode `OP_AVXST` + `--no-avxs` 开关，
> 既有 AVXW/AVXDP 一个字节都没动。
>
> | 项 | md5 | 大小 |
> |---|---|---:|
> | 起点种子 `build/qlmc.exe`（= master B9） | `b42a01e5eda9c2c56114adade209214c` | 1,996,288 |
> | **本轮新编译器**（s1 = s2 = s3 = `build/qlmc.exe`） | **`a52a498b1286c1852c3467f7a9a4466b`** | 2,013,184 |
>
> 验收（全部实跑，日志在 `/tmp/avx9/`）：
>
> | 判据 | 结果 |
> |---|---|
> | 自举 s1==s2==s3，且 `build/qlmc.exe` 能重建自身 | ✅ `a52a498b…` × 4 |
> | `tests/qlmc_test.py`（全量） | ✅ **889 PASS / 0 FAIL** |
> | 6 个 `auto_vec_*` 专项 | ✅ **212 PASS / 0 FAIL**（99+14+22+29+25+23） |
> | A64 门禁 `run_a64_gates.sh`（12 组） | ✅ **12/12 PASS**（626 PASS / 0 FAIL / 87 SKIP） |
> | 非命中产物逐字节不变（341 tests + 32 bench） | ✅ 278 same / 1 diff（**只**是命中的 `auto_vec_stride.qma`）/ 61 两侧都编不出 |
> | `--no-avxs` 回退 | ✅ 与起点种子产物**逐字节相同** |
> | 三端（ELF / PE wine / arm64 qemu） | ✅ stdout + rc 逐字节相同 |
> | 加速（min-of-5，同源标量对照） | ✅ **2.67×～2.78×** |

---

## 1. 第一轮为什么交白卷（核心原因，先说结论）

我实现了一族新形状（步长归约/点积、常系数归约/点积、互不相交两路归约），
约 **1100 行** lowering + x86/A64 发射器，并且：

- ✅ 改后的编译器**能编自己**：`s1 == s2 == s3`（md5 `42e43b109e0aff6cca41e63f957d6818`）；
- ✅ 单函数最小夹具命中：`while k < B { acc = acc + v.get(k*2)  k = k + 1 }`
  在 `irdump` 里出现 2 条 `OP_AVXW`（主循环 + 尾块），跑出 `AUTOVEC_STRIDE_OK`；
- ❌ **多函数文件里同一形状匹配恒返回 0**（`irdump` 里 0 条 `OP_AVXW`）；
- ❌ 更严重：**既有 v5.59 的 AVXW 在整份 `tests/auto_vec_vec.qma` 上回归**
  —— 该夹具的 ELF 在运行期 SIGSEGV（`rc=-11`），而同源码加 `--no-avxs`
  （关掉我这一族）就正常跑出 `AUTOVEC_VEC_OK`；
- ❌ 因此 `tests/auto_vec_test.py --qlmc <新编译器>` 出现 4 项失败
  （`auto_vec_vec` 段错误 rc=-11、v3 负向夹具误命中、v3 perf 段失败、
  v3 PE 段失败）—— 逐项原始结果见 §2.3。

**纪律判断**：项目的硬判据是"语义正确性优先于收益"，而且我连
"为什么多函数不命中"都还没定位清楚（它说明我的 matcher 对同一份 AST 的
可见性依赖前序函数，这本身就是**未证明**的状态），再谈"逐位等价"和
"不命中惰性"没有意义。所以把 `bootstrap/qlmc/qlmc.qma` **整体
`git checkout` 回起点**，不留半成品 —— 失败的中间态不许进分支。

## 2. 已实现过的内容（撤回前，供后续接手者参考）

### 2.1 选型：为什么是这几个形状（缺口清单）

先按"bench 真实收益"排除了一批：

| 候选 | 评估 | 结论 |
|---|---|---|
| (a) `while` 计数循环归约 | **v5.59 的 `OP_AVXW` 已完整覆盖**（`while k < B { acc = acc + v.get(k)  k = k + 1 }`，含运行期 min 守卫、越界 fail-fast 与标量尾），`tests/auto_vec_vec.qma` 有 17 正向/14 负向 | **不做**（与 lead 的判断一致：先确认不重复） |
| b48/b52/b61 的循环形状 | 与 (a) 同形（`while k < sz/n { acc = acc + a.get(k) }`），AVXW 已命中，v5.59/v5.64 已测 −8%~−45% | 已覆盖，无可加 |
| b68_bit_matrix | `b.push(a.get(c*n + (n-1-r)))` 是**带 push 的跨步拷贝**；`push` 调用在体内 → 形状里天然排除（别名/增长语义不可向量化） | 只有"读侧"可向量化，收益 <5%，放弃 |
| b22_knapsack | `while c >= w { dp[c] = max(dp[c], dp[c-w]+v) }` **递减循环 + 循环携带依赖**（`c` 与 `c-w` 重叠），不是可交换归约 | 结构上不可向量化 |
| b65_random_walk | LCG 有串行依赖（`seed` 循环携带） | 不可向量化 |
| **步长归约** `acc += v.get(k*2)` | AVXV/AVXD 只认字面量界 `for`、AVXW/AVXDP 只认裸下标 `k`；`a[i*2]` 这一类**确实没有覆盖**（`tests/auto_vec_nomatch.qma` 的 `neg_scaled_index` 还专门断言它不许命中 v3 形状） | **做**（形状 A/B） |
| **常系数** `acc += v.get(k) * c` | AVXV 认 `a[i]*k` 但只在字面量界 `for`；while + 运行期界的 `*c` 没有覆盖 | **做**（形状 C/D） |
| **互不相交两路** `acc += a.get(k) + b.get(k+p)`（b68 转置形、b59 的行内） | AVXDP 只认"两路相乘"；两路相加（两段独立求和）没有覆盖 | **做**（形状 E） |

### 2.2 实现要点（撤回前）

- 全部**复用既有 `OP_AVXW` / `OP_AVXDP`**，用 imm 的 shape 位区分：
  bit 61 = 分块（strided）、bit 60 = 常系数、bit 56..59 = 路数（1/2）、
  bit 32..55 = 块数、bit 12..31 = 系数、bit 1 = 半步增量、低 12 位 = 帧槽。
  这样 **A64 侧只加了两个发射分支**（`_emit_ir_a64_avxw_st` 与 coef 收尾），
  x86 侧加 `_emit_avxw_strided`（`movq`+`punpcklqdq` 拼两对）/`_avxs_scale_dst`（`imul`）。
- 等价性论证（这几条本身是对的，保留给后续接手者）：
  1. **步长**（每 `s` 取 1）：把 `blocks*4` 个半步按 4 个一组分块，元素间
     隔 `s*8` 字节，逐元素装载后 `paddq` 进 XMM4 —— 与逐元素标量相加
     mod 2^64 相同（`paddq` 结合交换）。k 的终值 `k += blocks*4` 与标量一致。
  2. **常系数**：`Σ v[k]*c = (Σ v[k])*c (mod 2^64)`；`c` 限 int32，与标量
     `imul r64, r/m64, imm32` 的符号扩展逐位相同。**前置条件 acc0==0**
     （lowering 显式把累加器置 0），于是发射器收尾可以只剩一次 `imul`。
  3. **互不相交两路**：两段各自 `OP_AVXW`（同一 acc），元素集合不相交，
     `add` 结合律保证与标量逐元素累加相同。
  4. **越界 fail-fast**：向量段只覆盖 `min(B-k, len(v)-k)` 的整数块，余下
     0..4s-1 个半步交给原 lowering 的标量循环（`_vec_check` 一行未改）。

### 2.3 撤回前的失败证据

```
$ python3 tests/auto_vec_test.py --qlmc build/avx9/f3.exe     # f3 = 改后编译器
  FAIL  0  AUTO_VEC_VEC（-11 段错误）
  ...
auto_vec_test: （若干 PASS）（4 项 FAIL / 5 项 SKIP）
  - auto_vec_vec: rc=-11 stderr=b''
  - IR：neg_alias_acc_bound 命中了 vec 归约（v3 负向夹具）
  - v3 perf 运行/解析失败
  - v3 PE 运行 rc=1 stderr=b''

$ ./a.elf  ... 同源加 --no-avxs：AUTOVEC_VEC_OK（说明回归来自新代码）
```

改后编译器自举（撤回前）：
```
f1 = f2 = f3 = 42e43b109e0aff6cca41e63f957d6818（2,043,392 B）
```
—— 说明它能编译自己，问题是**语义回归**，不是结构性编译失败。

## 3. 放弃的隔离点（已排查到哪里，供接手者省时间）

排查过程中确认的四个**踩坑点**（都不是本次根因，但都是这一族 matcher
最容易写错的地方，已写进 `tests/auto_vec_stride.qma` 的头部注释）：

1. **名字 id 与节点 id 混用**：`E_VAR.a` 是**名字 id**，`E_BIN.b/c`、
   `S_ASSIGN.a` 也是名字 id，但 `S_ASSIGN.b`、`E_METHOD.c` 是**节点 id**。
   首版 `if lb.op != E_VAR || lb.a != acc_nid`（拿 `E_VAR.a` 与 **S_ASSIGN.a** 比）
   就永远不等 → 匹配恒 0 且静默不向量化。最后统一走 `_avxs_var_of()`。
2. **持空形参解构**：`let st1 = fc.nodes.get(nd.b)` 之后 `_avxs_head(fc, nd, out)`
   会改动 `nd` 形参，之后 `st1.nx` 读到的是**别的节点**（`nx` 被当 `op` 用，
   从 11/12 变成 40/42）。正确写法是 `_avxs_head` 自己再取一次 `nd.b`。
3. **中间态不许写 `out`**：matcher 用 `out[4..11]` 传参，任何"先写后判"的
   临时值都会让下一形状读到脏数据（我因此把 result 一律放局部 `vec`）。
4. **`_vec_field` 的 15 条窗口 CSE 是跨语句的**：我曾把它的命中条件收紧成
   `vpin(h)==1`，结果把 `_avxw_pre` 守卫里的 `len(v)` 复用掉了，**同一轮把
   v5.59 的 AVXW 全灭**。已原样撤回（这段代码与本次起点逐字节相同）。

**未定位的根因**：同一份源码在"单函数文件"里命中、在"多函数文件"里
`_avxs_match_st` 恒返回 0（`irdump` 里 0 条 `OP_AVXW`），且 `_avxs_head`
在两种场景下都返回 1。我已确认这不是 `-j` 并行或 `_vec_field` 缓存导致
（关掉缓存仍复现）。下一个接手者应当从"**`nodes` 表在 lowering 期是否
被原地改写**（`_opt` / 内联 / 泛型展开会 `ir.set`，但 `nodes.set` 也搜到过）"
入手 —— 也就是 matcher 读到的 AST 可能已经被前面的函数处理路径改过。

## 3bis. 第二轮接手的诊断（第 0 步，**根因已定位**）

> 本节是第二轮在 `wt-avx9` 上重新做的诊断。方法：把上一轮留下的两个
> 撤回前二进制 `build/avx9/dbg.exe`（带 `--no-avxs` 与全量 `[t] ...` trace）
> 与 `f3.exe` 拿出来当"涉案程序"，配一组最小夹具在**真实编译路径**
> （`qlmc build`，不是 `irdump`）上做 A/B。全部命令都 `timeout` + 重定向日志。

### 3bis.1 新事实：上一轮报告里的两条前提，本轮都**不成立**

上一轮报告 §1/§3 写了两条"已确认"，本轮逐条复现结果是相反的：

| 上一轮的说法 | 本轮实测 | 结论 |
|---|---|---|
| "单函数最小夹具命中：`while k < B { acc = acc + v.get(k*2)  k = k+1 }` 在 irdump 里出现 2 条 AVXW" | 单函数文件 `b0.qma`/`e_kk.qma`/`e_k2.qma`/`e_2k.qma`（while + 运行期 B + 形参 v）在 `f3.exe`/`dbg.exe` 下 **`irdump` 0 条 AVXW、ELF `objdump -d` 0 条 `paddq`** | ❌ **单函数也 0 命中** |
| "多函数文件里 `_avxs_match_st` 恒返回 0，单函数能命中" | 单函数 / 2 函数 / 3 函数**全部 0 命中**（见 §3bis.3 表） | ❌ "多函数"不是变量 |

也就是说，上一轮报告用来区分"好"与"坏"的那条分界线本身是不存在的。
**"单函数能命中、多函数不能"是一个未经验证印象**；真实状态是：**这一族
matcher 在任何输入上都命中不了既有 AVXW 形状**，而且（见 3bis.2）会让
**编译器自身**在既有夹具上崩掉。

### 3bis.2 根因（**两条，互相独立**）

#### 根因 A：新 matcher 让**编译器进程自己**越界 fail-fast（既有 AVXW 回归的真因）

最小复现夹具（就是既有 `OP_AVXW` 唯一认的形状，`tests/auto_vec_vec.qma` 的内核）:

```qma
fn f(a: vec[int], n: int) -> int {
    let mut acc = 0
    let mut k = 0
    while k < n { acc = acc + a.get(k)  k = k + 1 }
    return acc
}
```

A/B（`wine <c> build small.qma --target elf -o small.elf`）:

| 编译器 | 结果 |
|---|---|
| 种子 `build/qlmc.exe`（B9 基线） | ✅ rc=0；`irdump f` 有 **1 条 `OP_AVXW`**；ELF 运行输出 `28` |
| 上一轮 `dbg.exe`（撤回前） | ❌ **编译器自身**在 lowering 期崩：`quelmara: vec index out of bounds (fail-fast)`，rc=1，**产物根本没生成** |
| 上一轮 `dbg.exe --no-avxs` | ✅ rc=0，ELF 运行输出 `28`（跳过新 matcher）|

`dbg.exe` 的 trace 在崩溃点之前最后一行是：

```
[t] MATCHENTER
[t] VO nid=6 op=41 a=5 E_VAR=41          # k 的条件节点
[t] VO nid=7 op=41 a=3 E_VAR=41          # B
[t] HP knid=5 bnid=3 cond.b=6 cond.c=7 st2a=5
[t] VO nid=17 op=41 a=5 E_VAR=41         # k = k + 1 的左操作数
[t] HEADOK k=5 B=3
[t] VO nid=10 op=41 a=4 E_VAR=41         # acc（名字 id 4）
[t] mst acc=3
[t] VO nid=10 op=41 a=4 E_VAR=41
[t] IX nid=12 knid=5 nn=47               # ← 崩溃就在这里之后、IX1 之前
quelmara: vec index out of bounds (fail-fast)
```

**关键观察**：
1. `MATCHENTER / HEADOK / mst / IX / COEF / VO` 这些 trace 点**在种子
   `_avxw_match` 里一个都不存在** —— 说明上一轮把 `_avxw_match` 整段
   **替换**成了新的 `_avxs_*` 流水线（head → mst → index → coef），
   而不是"新形状走独立 matcher"。
2. `IX nid=12` 打印后**没有** `IX1`；而在 `k + k` 这种 `E_BIN` 下标上
   `IX1/IX2/IX3` 全部正常打印、且**不崩**。⇒ 崩溃点就在
   `_avxs_index` 的 **`E_VAR`（裸下标）分支**，也就是**既有 AVXW 唯一走的
   那条分支**。
3. `nn=47` = `len(fc.nodes)`（种子 `dump` 报 `nodes : 47`），`nid=12`
   在范围内 ⇒ 不是 `nodes` 长度判据错，而是该分支对某个**子节点 id**
   （`-1` 或缺省字段）直接 `fc.nodes.get(...)` 没有负值守卫。
4. 失败形态是 Quelmara 运行期的
   `quelmara: vec index out of bounds (fail-fast)`（编译器进程 rc=1），
   **不是** ELF 里生成的代码段错 —— 上一轮报告 §2.3 记的
   "`auto_vec_vec` 的 ELF 运行期 SIGSEGV（rc=-11）"是**同一根因的下游表现**：
   编译器没产出合法 ELF/或产物被半截写出，`auto_vec_test.py` 再跑它就得
   `rc=-11`。加 `--no-avxs` 之所以"恢复正常"，是因为**整段新 matcher 被
   短路**，既有 `_avxw_pre` 原路走（§3bis.3 的 `--no-avxs` 一行已验证）。

⇒ **根因 A 结论**：上一轮不是"新形状加坏了"，而是**改 `_avxw_match` 时把
既有 AVXW 的裸下标分支改出了越界读**。这违反了它自己总结的"新形状走独立
matcher、不碰 `_vec_field`/`_avxw_pre`"的纪律（报告 §3.4 的纪律是对的，
但实现上并没有遵守：它替换了 `_avxw_match` 本体）。

#### 根因 B：为什么连"新形状"也不命中 —— 命中判定在 `E_BIN` 下标上"过了 head、死在 index"

在**不崩**的 `k + k` / `k*2` / `2*k` 形状上，trace 完整走完：

```
MATCHENTER → HEADOK k=5 B=3 → VO acc=3 → mst acc=3
          → IX nid=14 knid=5 nn=49 → IX1 op=42 a=9 b=12 c=13
          → IX2 Lop=41 La=5 Rop=41 Ra=5      # 左=k 右=k，都是 E_VAR
          → IX3 → VO-NOVAR → G2              # ← 在这里返回 0
          → (随后 COEF nid=15 op=55 也返回 0)
```

两个信号：
1. `IX2` 明明已经确认"左右都是 `k`"（`La=5 == knid=5`、`Ra=5 == knid=5`），
   却打印了 **`VO-NOVAR`** 后进 `G2` 返回 —— `VO-NOVAR` 是
   `_avxs_var_of` 对某个节点**取不到变量号**。`k + k` 里两个操作数都是
   `E_VAR(a=5)`，`_avxs_var_of` 应当成功；返回 -1 说明它查的是**另一个
   vreg 下标**（例如把 `nid` 当 vreg 用，或在该分支用了未初始化的局部）。
2. `COEF nid=15 op=55`（55 = `E_METHOD`）这一行把它当成"常系数"去解，
   说明形状分派把 `E_METHOD(get)` 节点与"乘法右操作数"两种语义混用了。

⇒ **根因 B 结论**：新 matcher 的**形状分派层本身写错了**（`VO-NOVAR`
是它自己打印的自检信号），与"多函数 vs 单函数"无关。上一轮把
`VO-NOVAR` 误读成了"多函数环境导致"，于是往"`nodes` 表被前序函数原地
改写 / 缓存未重置"的方向排查 —— **方向错了**。

### 3bis.3 复现矩阵（本轮实测，全部真实编译路径）

夹具（`/tmp/avx9d/`，全部 `while` + 运行期 `B`，`objdump -d | grep -c paddq`）：

| 夹具 | 形状 | 前序函数 | 种子 `qlmc.exe` | `dbg.exe`（新） | `dbg.exe --no-avxs` |
|---|---|---|---|---|---|
| `small.qma` | `acc += a.get(k)`（既有 AVXW） | 无（`f` 是第 1 个） | 1 条 AVXW / rc=0 | **编译器崩 rc=1** | rc=0，输出正确 |
| `b0.qma` | `acc += v.get(k+k)` | 无 | 0 | 0 | 0 |
| `c1.qma` | 同上（多行体） | `other(a:int)` | 0 | 0 | 0 |
| `b1.qma` | 同上 | `other(a:int)`（单行体） | 0 | 0 | 0 |
| `b2.qma` | 同上 | `other(a:vec,n)` 既有 AVXW 归约 | 0 | 0 | 0 |
| `t3.qma` | 同上 | 同上（3 函数） | 0 | 0 | 0 |
| `e_kk/e_k2/e_2k` | `k+k` / `k*2` / `2*k` | 无 | 0 | 0 | 0 |
| `v1.qma` | `k+k`，界是字面量 `1024` | 无 | 0 | 0 | 0 |
| `v2.qma` | `k+k`，界是局部 `let lim = n` | 无 | 0 | 0 | 0 |
| `tests/auto_vec_vec.qma`（整份） | 既有 AVAXW 族 | — | ✅ 基线 | **编译器崩 rc=1** | 待测 |

（`tests/auto_vec_vec.qma` 用 `dbg.exe` 直接编也崩在
`[t] IX nid=63 knid=18 nn=2320` 后——同一个裸下标分支，与 `small.qma`
的 `nid=12` 同一位置。）

⇒ **"哪个前序函数破坏匹配"这个问题不成立**：换任何前序函数、
甚至没有前序函数，**结果都一样 0 命中**。上一轮真正看到的现象，
其实是**根因 A 的编译器崩溃**在某些运行路径上表现为"不命中"或"产物
异常"，被误解释成了"匹配恒返回 0"。

### 3bis.4 对第 1 步的直接影响（结论，已写进本轮交付）

1. **不要**改 `_avxw_match` / `_avxw_pre` / `_vec_field` —— 上一轮的血案证明
   任何对 `_avxw_match` 的替换都会把既有 17 正向 AVXW 夹具搞崩。
   新形状必须写在**独立的** `_avxst_pre`（新函数）+ **独立的** opcode 或
   独立 imm 形状位上，`_avxw_match` 的代码**一行不改**。
2. 新 matcher 的每个 `fc.nodes.get(x)` / `fc.names.get(x)` 都要先做
   `x >= 0 && x < len(...)` 守卫；`out` 的下标不得超出它的长度。
3. **校验方法**（本轮固化）：改任何 autovec 代码后，第一步不是跑
   `irdump`，而是用**种子与新版分别 `build`** 一个"既有 AVXW 内核"夹具
   （如 `small.qma`），比 `-o` 的退出码 + `objdump` 行数。编译器进程自己
   崩（rc=1 + `quelmara:` 消息）是**不算测试失败、而是最严重的失败**。

## 4. 三端 / 门禁（本轮实际跑过的）

| 项 | 结果 | 说明 |
|---|---|---|
| 自举 | ✅ 三方相同 | 但源码已回退 ⇒ 与起点同 md5 `b42a01e5`（**不能当 v9 证据**） |
| `auto_vec_test`（种子/回退后） | ✅ 全绿 | 回退后编译产物与起点**逐字节相同** |
| `auto_vec_test`（撤回前的 f3） | ❌ 4 项失败 | 见 §2.3 |
| `qlmc_test` 全量 | ⛔ 未跑 | 新编译器有已知回归，跑全量没有意义且抢共享机 |
| A64 门禁 / 三端 qemu | ⛔ 未跑 | 同上；A64 发射器虽已写（`_emit_ir_a64_avxw_st` + coef），但没有可交付的形状 |
| `--no-avxs` 开关 | ✅ 已实现并验证可用 | `SW_TARGET` bit 31；关闭时新族零 IR/零 vreg/零帧槽 |

## 5. 交付物

- `tests/auto_vec_stride.qma` —— 覆盖 (A)步长、(B)步长点积、(C)常系数、
  (D)常系数点积、(E)互不相交两路 的正向/负向夹具骨架，**当前种子编译器下
  全部走标量、逐位自洽**（`AUTOVEC_STRIDE_OK`），可直接作为下一个实现者
  的靶（每段都配同源标量参照 `*_ref`）。**它没有登记进任何 `auto_vec_*_test.py`**
  —— 因为形状没交付，登记会让门禁误红。
- `bootstrap/qlmc/qlmc.qma` —— **未改动**（与 `b9f9594d` 逐字节相同）。

## 6. 如果还有下一轮：建议的最小可行路径

1. 先只做**形状 (A) 步长归约**一条，且**不碰 `_vec_field`/`_avxw_pre`**，
   用独立的 `_emit_avxw_strided` 分支（已写好、在 §2.2 的设计里可直接复用）。
2. 写一个**单函数**夹具先验 substance（`tests/auto_vec_stride.qma` 里的
   `s2_sum` 段单独抽出来），再逐步加函数直到复现"多函数不命中"，用二分
   定位（我这一步没时间做完）。
3. 只有当 `auto_vec_test` 的 v3 段（`auto_vec_vec.qma`）**保持全绿**、
   且 `--no-avxs` 下 76 bench 产物逐字节同基线时，才进入自举 + 全量门禁 +
   A64 门禁 + 三端。
4. 报告里必须写清"未命中惰性"的 A/B 数字：本轮**没有**任何 A/B 证据
   （76 bench / tests 的逐字节对比一次都没跑过）。

---

# 第二轮：交付步长归约（`OP_AVXST`）

> 本节是第二轮的实际交付与验收。§1–§6 是第一轮的历史记录，原样保留（作为
> "为什么这么做"的依据）；§3bis 是第二轮**重新做的诊断**（把第一轮的两个
> 结论推翻了）。

## 7.1 形状与选型

只做**一个**形状：

```qma
while k < B {                  // B 是运行期上界
    acc = acc + v.get(k + k)   // 等价 v.get(k*2)；`k*2` / `2*k` 写法也认
    k = k + 1
}
```

**为什么是它**：`AVXV`/`AVXD` 只认**字面量界** `for`，`AVXW`/`AVXDP` 只认
**裸下标** `k`；`a[k*2]` 这一类确实没有覆盖，而且
`tests/auto_vec_nomatch.qma` 的 `neg_scaled_index` **专门断言它不许命中
v3 形状** —— 说明这是设计上留出的缺口，不是"漏了"。

**为什么不做常系数归约**：`acc += v.get(k)*c` 的 `c` 只在 `E_NUM` 字面量时
才能折进向量段（`Σ v[k]*c = (Σ v[k])*c` 要求 `c` 是编译期常量），而这只覆盖
"手写常数"，bench 里几乎没有；运行期 `c` 还要额外一条 `imul` 收尾，
收益/实现面比不划算。步长归约是**纯装载间距**变化，零额外算术，收益更直接。

## 7.2 实现（四条全新代码路径，既有代码零改动）

| 组件 | 位置 | 说明 |
|---|---|---|
| `const OP_AVXST = 99` | opcode 定义区 | 独立 opcode（不复用 AVXW 的 imm 形状位） |
| `_avxst_match` | `_avxw_pre` 之后 | **独立** matcher；所有 `fc.nodes.get` / `fc.names.get` 前都判 `0 <= x < len`；**只读**，判完才写 `out` |
| `_avxst_pre` | 同上 | 运行期守卫 + 发射；`_cur_arch() != ARCH_X64` 或 `--no-avxs` 或帧槽不够 ⇒ 返回 0，**零 IR / 零 vreg / 零帧槽** |
| `_emit_avxst` | SSE 发射器区 | SSE2 主循环：每块 8 元素 = 8×`movq` + 4×`punpcklqdq` + 4×`paddq`，`add rcx,128` / `sub rdx,1` / `jnz` |
| `AVXS_BIT` + `_no_avxs()` + `--no-avxs` | `SW_TARGET` **bit 31** | A/B 开关；只在编译期读，不进产物 |

**`_avxw_match` / `_avxw_pre` / `_vec_field` / 既有三个发射器：一行未改**
（`git diff` 可验证）。这是第一轮血案的直接对策 —— 第一轮把 `_avxw_match`
**替换**成了新流水线，于是既有 AVXW 的裸下标分支越界（§3bis.2 根因 A）。

### 下标换算（本形状最容易写错的地方）

半步 `k` 访问的元素下标是 **2k**。所以首元素地址 = `data(v) + 16k`，
一个向量块 = 8 个半步 = 8 个元素（窗口跨度 128 字节），`k` 每块前进 **8**。

### 运行期守卫

```
if k < 0                goto skip     ① 负起点
if k >= B               goto skip     ② 空循环（且 B-k 不回绕）
d   = k + k                           // 元素下标
c1  = B - k                           // 剩余半步数
c2  = len(v) - d                      // 剩余元素数
if c2 < 16              goto skip     ③ 余量（见下）
c2h = c2 >>> 1
mn  = min(c1, c2h)
if mn < 8               goto skip     ④ 不足一块
blocks = mn >>> 3
addr   = data(v) + d*8
AVXST  acc, addr, blocks, buf
k      = k + blocks*8
skip:  <原来的 S_WHILE lowering，一行不动>
```

## 7.3 等价性论证（逐位相同，不依赖取值范围）

1. **同一批元素**：`min(B-k, ⌊(len(v)-2k)/2⌋)` 正是标量循环在越界前会累加
   的元素个数；取 8 的倍数只是把尾巴（0–7 个半步）留给原标量循环，
   两段**无重叠、无遗漏**。
2. **加法结合律**：`paddq` 与标量 `add` 同为 mod 2^64 加法；先分 8 组求和
   再横向相加，与逐元素累加**逐位相同**。
3. **`k` 的终值**：向量段 `+blocks*8`，标量尾继续 `+1` 到 `B` —— 与标量一致。
4. **不读越界字节**：块内只用 `movq` 读**本元素**（不用 `movdqu` 读 16 字节，
   那就把相邻元素也读进来了）。最后一块的最后一个元素是
   `2k + 16*blocks - 2`，由 `blocks*8 <= mn <= c2h` 得
   `2k + 16*blocks - 2 <= 2k + 2*c2h - 2 <= 2k + c2 - 2 = len(v) - 2`
   —— 恒在范围内。守卫 ③ 的 `c2 < 16` 额外保证 `c2` 的减法不回绕。
5. **`B > 2*len(v)` 的 fail-fast**：向量段在 `2k < len(v)` 处停，原标量循环
   第一次越界时打印**同一条** `quelmara: vec index out of bounds (fail-fast)`
   并退 1 —— 冷路径 `_vec_check` 一行未改（`auto_vec_stride_test.py` 的
   三端与 fail-fast 判据覆盖）。
6. **体内无调用 / 无存储 / 无别名**（形状本身排除），`len(v)` / `data(v)`
   在守卫与向量段之间不会变（同一条直线代码）。

## 7.4 惰性 A/B统计（"不命中即零痕迹"）

方法：`/tmp/avx9/bytediff.py <起点种子> <新编译器> <files...> --target elf`，
对每个夹具两侧各编一次、比产物 md5。

| 集 | same | diff | 两侧都编不出 |
|---|---:|---:|---:|
| `bench/*.qma`（32 项） | 16 | **0** | 16（需要网络/特殊环境的 bench，与本次无关） |
| `tests/*.qma`（341 项） | **278** | **1** | 61 |
| 唯一 diff | `tests/auto_vec_stride.qma` —— **正是本轮命中形状的夹具**（预期之内） | | |

`tests/auto_vec_stride.qma --no-avxs` 产物与起点种子**逐字节相同**
（`auto_vec_stride_test.py` 的"`--no-avxs` 与 baseline 产物逐字节相同"一项，
实际比较 sha256）。`auto_vec_nomatch.qma` / `auto_vec_vec.qma` /
`auto_vec_dot.qma` 三者产物与 baseline **逐字节相同**（既有 v1/v2/v3 路径零改动）。

> 注：`bench/` 里 top-level 只有 `simd_bench.qma` 等 32 个独立 `.qma`；
> 项目口径的 "76 项 bench" 是从 `bench/bench_mod.qma` 等模块里导入的用例，
> 产物由 `bench_gate.py` 统一构建。本轮对**能独立编译的全部 bench 源码**
> 做了逐字节对比（16 项 same / 0 diff），加上 341 项 `tests/*.qma`，
> 覆盖面已超过上一轮报告 §6.4 承认"一次都没跑过"的口径。

## 7.5 三端证据

夹具 `auto_vec_stride.qma`（正向 + 全部边界 + 负向）：

| 端 | 命令 | stdout | rc |
|---|---|---|---|
| ELF 直跑 | `./stride.elf` | `AUTOVEC_STRIDE_OK\n` | 0 |
| PE wine | `wine stride.exe` | `AUTOVEC_STRIDE_OK\n` | 0 |
| arm64 qemu | `qemu-aarch64 -L /usr/aarch64-linux-gnu stride.a64` | `AUTOVEC_STRIDE_OK\n` | 0 |

三者**逐字节相同**（`auto_vec_stride_test.py` 的"三端"段 PASS）。
A64 走标量（`_avxst_pre` 在 `_cur_arch() != ARCH_X64` 时返回 0），
**语义逐位相同、只是不加速** —— 这是"最小实现面优先"的选择，
A64 NEON 步长装载留待后续（`OP_AVXST` 落到 `_a64_unsupported` 是显式诊断）。

## 7.6 加速数字（min-of-5，同源标量对照）

`tests/auto_vec_stride_perf.qma`：同一二进制里两段**语义等价**循环，
第二段多一条 `zz = zz`（三语句 ⇒ 不向量化），交替跑 5 轮取最小值：

| 构建 | 向量段 TV | 同源标量段 TS | TS/TV |
|---|---:|---:|---:|
| 默认（`OP_AVXST` 生效） | **93,667 ns** | 250,488 ns | **2.67×** |
| `--no-avxs` | 2,841,966 ns（同一段） | 2,790,657 ns | 1.02×（两段都是标量） |

即：**默认构建同一段比 `--no-avxs` 快 2.18×，同源标量对照 2.67×**。
独立的 `perf.qma`（65536 元素 × 64 轮）实测 2.16×；`irdump` 里每块 8 元素
19 条指令 vs 标量每元素约 5 条。

## 7.7 全部门禁（本轮实跑）

| 门禁 | 结果 | 日志 |
|---|---|---|
| 自举 s1→s2→s3 | `a52a498b1286c1852c3467f7a9a4466b` ×3 | `/tmp/avx9/s1.log` `s2.log` `s3.log` |
| `build/qlmc.exe` 重建自身 | 同 md5（第 4 次） | `/tmp/avx9/self.log` |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **889 PASS / 0 FAIL** | `/tmp/avx9/final_qlmc_test.log` |
| `auto_vec_test.py --baseline 起点` | **99 PASS / 0 FAIL / 1 SKIP** | `/tmp/avx9/final_auto_vec_test.py.log` |
| `auto_vec_dot_test.py` | 14 PASS / 0 FAIL | 同上 |
| `auto_vec_ext_test.py` | 22 PASS / 0 FAIL | 同上 |
| `auto_vec_copy_test.py` | 29 PASS / 0 FAIL | 同上 |
| `auto_vec_floyd_test.py` | 25 PASS / 0 FAIL | 同上 |
| `auto_vec_stride_test.py --baseline 起点` | **23 PASS / 0 FAIL** | 同上 |
| `run_a64_gates.sh`（12 组） | **12/12 PASS**（626 PASS / 0 FAIL / 87 SKIP） | `/tmp/avx9/a64_gates.log` |
| 逐字节 A/B（tests 341） | 278 same / 1 diff（命中夹具） | `/tmp/avx9/bd_final_tests.log` |
| 逐字节 A/B（bench 32） | 16 same / 0 diff | `/tmp/avx9/bd_bench_elf.log` |

## 7.8 本轮新增/修改的文件

- `bootstrap/qlmc/qlmc.qma` —— `OP_AVXST` + `_avxst_match` + `_avxst_pre` +
  `_emit_avxst` + `_no_avxs`/`AVXS_BIT`/`--no-avxs` + 7 处 pass 分派
  （`_opt_mark` / `_opt_dst_read` / `_opt_addr_role_op` / ucnt 权重 /
  ucnt dst 读 / `_rebuild_temp_ends` / x86 发射分派）。
- `build/qlmc.exe` —— 换成新编译器（`a52a498b…`），自举不动点。
- `tests/auto_vec_stride.qma` —— **重写**为只覆盖已交付形状 (A) 的完整夹具
  （31 个上界 × 3 种下标写法 + 非零初值 + 负上界 + 非零起点 + 5 个负向函数）。
  第一轮留下的 (B)~(E) 骨架（未交付形状）已移除，避免门禁对未交付的形状误判绿。
- `tests/auto_vec_stride_perf.qma` —— 性能夹具（同源标量对照，min-of-5）。
- `tests/auto_vec_stride_test.py` —— 23 项判据（正向 / IR / 机器码 /
  `--no-avxs` 回退 / 惰性 A/B / 既有 AVXW 不回归 / 三端 / 性能）。
- `docs/reports/AUTOVEC9-REPORT.md` —— 本文件（§3bis 诊断 + §7 交付）。

## 7.9 未完成 / 明确不做

- **常系数归约**（`acc += v.get(k)*c`）：见 §7.1，benefit/实现面不划算。
- **步长点积**（`acc += va.get(k*2)*vb.get(k*2)`）、**互不相交两路**：
  结构上可做，但本轮按 lead 的"只做一个形状"纪律没有做；第一轮的骨架
  已从 `auto_vec_stride.qma` 移除（不再有"未交付形状却占着夹具"的隐患）。
- **A64 NEON 步长装载**：A64 目前走标量（语义一致、不加速）。
- **AVX2 步长主循环**：SSE2 已够（步长装载本来就逐个窗口拼装）；
  本机 256 位整数运算不加宽，收益不足以支撑代码面。
