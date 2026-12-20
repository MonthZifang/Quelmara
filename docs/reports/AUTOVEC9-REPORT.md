# AUTOVEC9-REPORT —— 自动向量化 v9：**已评估、未采用**（分支 `avx9`，未交付形状）

> 分支 `avx9`，起点 master `b9f9594d`；工作树 `/root/Quelmara/wt-avx9`。
> **结论：本版没有交付任何新向量化形状。** `bootstrap/qlmc/qlmc.qma` 与
> 起点**逐字节相同**（`git status` 只有未跟踪的 `tests/auto_vec_stride.qma`），
> 因此 v9 的重基线编译器与起点编译器是同一个文件：
>
> | 项 | md5 | 大小 |
> |---|---|---:|
> | `build/avx9/qlmc.base.exe`（种子/起点） | `b42a01e5eda9c2c56114adade209214c` | 1,996,288 |
> | 分支源码用种子重建（`-j4`） | `b42a01e5eda9c2c56114adade209214c` | 1,996,288 |
>
> 也就是说**自举不动点退化地成立**（源码未变 ⇒ 产物必定不变），但这不能算
> v9 的验收证据。下文如实记录做了什么、卡在哪、为什么宁可撤回也不提交。

---

## 1. 为什么交白卷（核心原因，先说结论）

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
