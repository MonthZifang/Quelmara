# v4.287 — 优化器 `use` 计数配对专项：`_opt_copy` 是**守恒**，真缺陷在 `_opt_copy_f64`

- 日期：2026-12-12
- 版本：v4.287
- 任务：design-iat 在 v4.285 顺手登记 —— "`_opt_copy` 把消费者从 `d` 换成
  `a` 时只 `use.set(d, 0)`、没有 `use.set(a, use[a]+1)`，与 `_opt_b_vreg`
  同类（计数不配对）"。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_opt_copy_f64` 修正 + `--check-opt`
  自检 + `_opt_copy` 注释收口）、新增 `tests/selfhost/s93_opt_copy_use.qma`、
  `tests/qlmc_test.py`（`CASES` 追加）、`tests/run_win_tests.py`
  （`case_opt_check`）、本 CHANGELOG。

## 调查结论（先说结果）

| 条目 | 结论 |
|---|---|
| `_opt_copy` 少 `use[a] += 1` | **不是缺陷**：该变换下计数**天然守恒**（下证）。加 +1 反而**过计数** |
| 真正的计数不配对 | **隔壁 `_opt_copy_f64`**：`use[t] += nfwd` 应为 `+ nfwd − 1`（**过计数 1**），本版修 |
| 为什么 254 条差分没触发 | 过计数只影响 `use==1` 门槛与"是否死代码"的判断；转发目标 `T` 本来就有真实使用（转发后的消费者），DCE 不需要删它 → **产物不可观测**。只有自检能抓 |
| 防复发 | 新增 `--check-opt` 自检（计数对不上就 `exit(2)`）+ CI 门禁 `case_opt_check` |

## 一、为什么 `_opt_copy` 不需要 `use[a] += 1`（守恒论证）

`use[]` 的加法侧**唯一入口**是 `_opt_mark(ins, use)`：它把 `ins.a`、`ins.b`
（按 `_opt_b_vreg` 判据）以及 STORE/MEMCPYN 的 `dst` 各计一次读。
对一条 `MOV d, a`：

* 初始计数里：`use[a] += 1`（MOV 读 a），`use[d] += 1`（消费者读 d）。
* `_opt_copy` 命中后：MOV→NOP（**它对 a 的那次读消失**），消费者改读 a
  （**新增一次 a 的读**）。

```
Δuse[a] = +1（消费者）  −1（MOV 被 NOP）  = 0
Δuse[d] = −1（消费者不再读 d）            → use[d] = 0  ✅
```

三种命中形态逐一核对（`hit==1` 换 `a` 槽 / `hit==2` 换 `b` 槽 / 消费者另一
槽本来就是 `a`）都恒等于 0。**所以只清 `d` 就是精确的**；加 +1 会让计数比
实际多 1（DCE 少删死代码 = 退化，不是修复）。

**实测证据**：给自检埋点后扫 103 个编译单元（selfhost + examples）——
`_opt_copy` 命中 **1103 次**，全部在 `copy1`/`copy2` 检查点与"按当前 IR
重新扫描"的计数**逐 vreg 相等**（0 处不一致）。扩展到 240 个编译单元
（加上 `tests/*.qma`）同样 0 处不一致。数学与实测互相印证。

## 二、真正的计数不配对：`_opt_copy_f64` 过计数 1

`_opt_copy_f64`（f64 多使用者转发）把消费者从 `d` 改读 `t` 时写：

```quelmara
use.set(d, 0)
use.set(t, use.get(t) + nfwd)     // ← nfwd = 被转发的消费者数
```

按上面同一套推导：

```
Δuse[t] = +nfwd（转发后的消费者）  −1（MOV 被 NOP，它原来读过一次 t）
        = nfwd − 1
```

旧写法少减了那 1 → **每次转发都过计数 1**。`--check-opt` 在
`tests/t64_math.qma` 上实测：

```
qlmc[opt-check] copyf64: vreg 5  维护=2 实际=1
qlmc[opt-check] copyf64: vreg 28 维护=3 实际=2
```

**修法**：`use.set(t, use.get(t) + nfwd - 1)`。

**为什么 254 条差分抓不到**：过计数是"保守方向"——DCE 看到 count>0 就不删。
而转发目标 `t` 在转发后必然还有 `nfwd≥1` 个真实消费者，本来就不该删；
真正会受影响的只有"`use==1` 才做"的优化门槛（少做一次优化）。
**产物 A/B：修前/修后对 corpus 编译产物逐字节相同**（见验证矩阵）——
也就是说这条修复**不改变任何现有产物的行为**，只让计数重新精确；
它的价值是"自检从此是全绿的"，否则同类缺陷会一直藏在计数里。

## 三、防复发：`--check-opt` 自检（debug 构建下的断言）

```bash
# 打开自检（自动强制 -j1），计数不配对时 exit(2)
build/qlmc.exe build tests/t64_math.qma --check-opt -o /tmp/x.exe
```

实现：`_opt_check_use()` 在 **`_opt_copy`（第一次） / `_opt_copy_f64` /
`_opt_copy`（第二次） / 第二次 `_opt_dce`** 之后，把"增量维护的 `use[]`"与
"用 `_opt_mark` 重新扫描当前 IR 得到的计数"逐 vreg 比较；不一致打印前 8 个
`(维护, 实际)` 后 `exit(2)`。判据必须用 `_opt_mark`（与维护侧同一个扫描器，
含 v4.285 的 `_opt_b_vreg` 判据）。

* 默认关（一次 `static_word` 读的零成本）；
* `--check-opt` 会**强制 `-j1`**：`-j>1` 下自检会与并行 worker 的执行交错
  （实测 sse_demo 20 次里 4 次出现计数/内部状态异常；`-j1` 下 40/40 稳定）。
  自检是 debug 工具，确定性优先于速度。
* CI 门禁：`tests/run_win_tests.py::case_opt_check` —— 对
  `tests/t64_math.qma`（f64 转发的实测触发点）、`s93_opt_copy_use`、
  `t44_str`（`_opt_copy` 命中密集）三个编译单元跑 `--check-opt`，要求全绿。
* **改前必红**：把 f64 计数回退成 `+ nfwd` 的变体编译器上，
  `--check-opt` 编 `t64_math` = **rc=2**（带上面两条诊断）；修后 rc=0。

## 四、一般化：`use` / `ndef` 的所有写点（这张表比修 bug 值钱）

**规则：优化 pass 里 `use` / `ndef` 的维护是成对的 —— 每次"改写消费者"都
必须同时做"旧源减一 + 新源加一"；删除一条指令时，它**全部**的读（按
`_opt_mark` 判据）都要减掉。** v4.285 是"该不减却减了"（`_opt_dce` 把子操作码
当 vreg），v4.287 是同一对抗性错误的两半：`_opt_copy` 看起来"该加没加"
（实际守恒）、`_opt_copy_f64` 是"该减没减"（过计数 1）。

| 位置 | pass / 场景 | 动作 | 配对说明 |
|---|---|---|---|
| `_opt_mark` | 全部指令的**加法侧唯一实现** | `a+1`；`b+1`（若 `_opt_b_vreg`）；MEMCPYN/MEMMOVEN/STORE* 的 `dst+1` | 新增/重算计数都必须走它 |
| `_opt_ndef` | 定义计数（`_opt_writes` 的 dst） | `+1` | 累加语义；重算前必须清零（v3.89） |
| `_opt_copy` | 相邻拷贝传播 | `use[d]=0`；MOV→NOP | **不需要** `use[a]+1`：MOV 读 a(−1) 与消费者新读 a(+1) 抵消 |
| `_opt_copy_f64` | f64 多使用者转发 | `use[d]=0`；`use[t] += nfwd−1` | 本版修正（旧 `+nfwd` 过计数 1） |
| `_opt_fuse` | 融合（内存操作数合并） | `use[t] -= 1` | 合并后少读一次 |
| `_opt_dce` | 死代码消除 | 删指令时 `a-1`；`b-1`（`_opt_b_vreg` 把关） | v4.285 修的就是这里"b 是不是 vreg" |
| `_opt_cse` | 公共子表达式 | `a-1`/`b-1`；命中时 `hit+1` | 删一条读、加一条读，成对 |
| `_opt_chain_add` | 链式累加融合 | `use[t]=0`（中间临时变死） | t 的消费者已改写为 v |
| `_opt_and_test` | `(x&M)==0 → test` | `use[d]=0`；复合形状再 `use[t2]=0` | d 的两条消费者被合并 |
| `_opt`（JCMP→JCMPI） | 常量比较折叠 | `use[b] -= 1` | b 从 vreg 变立即数 |
| `_opt`（重算） | mod-ind / LICM / load-hoist 之后 | 清零后 `_opt_ndef` + `_opt_mark` 全量重扫 | 唯一的"全量重算"点 |
| `_tail_plan` | 尾递归循环化的活跃性预扫 | `_opt_mark` | 独立临时数组 |
| `_temp_touched` | 寄存器分配前的 touched 扫描 | `_opt_mark` | 独立数组 |

**检查清单（新增/修改 pass 时逐条问）**：

1. 这个 pass 改写"谁读哪个 vreg"了吗？→ 旧源 −1、新源 +1（同一个 vreg 净 0
   也要写清楚是**守恒**，不是漏了）；
2. 删掉/替换的指令有几处读？按 `_opt_mark` 的判据逐处减（注意 `b` 槽可能
   不是 vreg —— 用 `_opt_b_vreg`）；
3. 新增指令/新 vreg 了吗？→ 走 `_opt_mark` 语义，并在下一次重算前别用旧下标；
4. 改完在 `--check-opt` 下编一遍相关夹具（CI 已接 `case_opt_check`）。

## 五、验证

| 判据 | 结果 |
|---|---|
| **改前必红**（f64 计数回退成 `+ nfwd` 的变体 + `--check-opt`） | 编 `t64_math` = **rc=2**，诊断 `copyf64: vreg 5 维护=2 实际=1`；同一变体在 `run_win_tests.py::case_opt_check` 下 = **`[FAIL]`**。修后 = **`[PASS]`**（两者都实跑验证过） |
| `--check-opt` 全量（selfhost + `tests/t*.qma` + examples，共 304 个文件） | **241 个编译成功、0 个含 opt-check 诊断**；63 个失败全部是既有子集边界（qlmc 不支持的 S2/S3 特性），与本次无关 |
| 调查期自检（always-on 埋点版） | 103 个编译单元、**`_opt_copy` 命中 1103 次**、`copy1`/`copy2` 检查点全部 `维护 == 重新扫描`（0 处不一致）→ 守恒论证的实测支撑 |
| `tests/qlmc_test.py --qlmc build/impl/qlmc_v287.exe` | **PASS=256 FAIL=0**（基线 254 + `opt_copy_use` 的 2 条） |
| `std/**/*.qma -lib` | **70/70**（`std/park_linux` 按 `PLATFORM_SPECIFIC` 不计分母） |
| `tests/selfhost/s*.qma` 全编 | **89 个文件，88 编过**；仅 `s50_syscall` 平台性拒绝（基线行为） |
| **产物 A/B**（旧编译器 v4.285 vs 新 v4.287，selfhost + examples） | 可比 **104 个产物逐字节相同、0 个不同**（4 个两侧都编不出）→ f64 精确计数**不改变任何现有产物**（只修正计数），零代码生成影响 |
| 冷编（stage-0 → `build/impl/qlmc.exe`） | **RC=0，296.0 s，MAXRSS 533.6 MB**（md5 `2f7d1131…`） |
| `bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 296.9 s；stage-2 8.5 s / 1056768 字节；**stage-2 与 stage-1 产物 88/88 组逐字节一致**；错误路径干净退 2；**不动点 stage-2 == stage-3 PASS**（10.3 s） |
| 门禁 | `check_names` / `check_origin` PASS；`check_cases --strict` PASS（89/89）；`check_docs` 仅红"版本号同源"（VERSION 4.285.0 vs 新目录 v4.287，按口径未动 VERSION） |

## 六、遗留

* `-j>1` 且自检打开时，编译器仍偶发内部状态异常（sse_demo 20 次里 4 次：
  计数错乱/`值 N 未分配位置`/vec OOB；`-j1` 40/40 稳定）。自检已强制
  `-j1` 规避；**并行编译下多分配一处临时 vec 就暴露不稳定**这件事本身
  可疑（可能是已有的并行编译问题被额外分配扰动），本版不修，登记待查。
* `_opt_copy_f64` 的精确计数在当前 corpus 上不改变任何产物；若未来某个
  夹具/基准出现"少删一条死指令"的性能差，换来的正是这里的精确性。

## 文件

- `bootstrap/qlmc/qlmc.qma`（`_opt_copy_f64` 精确计数、`_opt_copy` 守恒注释、
  `--check-opt` 自检 + 强制 `-j1`、`SW_OPTCHECK` 槽位 59）
- `tests/selfhost/s93_opt_copy_use.qma`（新增，注册进 `CASES`）
- `tests/qlmc_test.py`（`CASES` 追加 `opt_copy_use`）
- `tests/run_win_tests.py`（`case_opt_check`）
