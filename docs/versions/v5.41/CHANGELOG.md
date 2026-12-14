# v5.41 — 🔴 修 `import std.gen` 让编译器崩溃：**模块 token 空间错配**

- 日期：2026-12-14

## 一、缺陷：3 行让编译器自己崩

```quelmara
module t
import std.gen
fn main() { }
```

qlmc 输出 **`quelmara: vec index out of bounds (fail-fast)`** —— **编译器内部错误，不是诊断**。
stage-0 对同一文件 **rc=0**。

| 事实 | 结果 |
|---|---|
| 是最近引入的吗 | **不是** —— v5.29/ei8/bl4 三个旧产物**表现完全一样** |
| 影响面 | `tests/t105_strorder.qma` + **任何 `import std.gen` 的用户代码** |

## 二、崩点精确到行

`_chk_all_bound_bodies`（原 L34477）的 **L34493**：

```
if i < hi && toks.get(i).k == T_KW && toks.get(i).n == K_FN
```

**越界的 vec 是「主文件的 `toks`」**，而 **`i` 来自被 import 模块**的模板 token 下标。

- 最小复现 `len(toks) = 13`
- `std/gen` 的 9 个模板 `fn` 下标 = **1, 32, 63, 106, 143, 168, 198, 256, 315**（模块 token 392 个）
- `gi=1`（`gen_max`，lo=32）→ **`toks.get(32)` 越界**

### 定量佐证（不改代码的实验）

> **主文件 token 数 ≤313 必崩、≥317 不崩** —— **阈值正好是最大模板 lo=315**；
> **≥317 时退化成乱切片假诊断** `line 1: 顶层期望 fn / const / struct`。
>
> `std/gen.qma` 当**主文件**编（`dump std/gen.qma`）**一直正常**，只有被 import 才坏。

## 三、根因：**模块 A 的 token 下标去索引模块 B 的 token 流**

每个被 import 的模块各有自己的 token 流（main 里逐个 `lex`），
`_fn`（L4706）登记模板时存的是**该模块流**的 `tok_lo/tok_hi`；
**但模块 token 流在 parse 后丢弃**，展开发生在所有模块 parse 完之后，**只剩主文件 `toks`**。

三个消费方全拿主文件 `toks` 索引模块下标：

| 消费方 | 后果 |
|---|---|
| `_chk_all_bound_bodies` | **崩溃** |
| `_chk_bounds_call`（L1667） | 同族 |
| `_expand_generic`（L5265 切片重 parse） | **主文件短就崩、长就错切模板体** |

**stage-0 用真正的每模块 AST，所以不踩。**

## 四、修法（只改 qlmc，不改 stage-0/std/gen）

main 分配**全局模板 token 流 `gtok: vec[Tok]`**：
- `_fn` 登记模板时把本模块的 `[tok_lo, tok_hi)` **拷进 `gtok`**
- `_gt_add` 只存 `gtok` 内偏移
- 五个消费方全改读 `gtok`
- `parse` 增加 `gtok` 形参
- 加拷贝时的 `gk < len(p.toks)` 防御

**主文件自己的模板 token 原样拷贝，行为不变。**

## 五、结果

| 项 | 结果 |
|---|---|
| 最小复现 | **rc=0**，7168 B |
| `dump` | rc=0（tokens 13 / nodes 152 / fns 10） |
| `irdump` | rc=0，列出 `gen_min__int`…`gen_reverse__int` **9 个 int 特化**（走"零调用→int 兜底展开"路径）|
| **`tests/t105_strorder.qma`** | **rc=0，运行 `str order ok`，与 stage-0 逐字节一致** |
| 新增 `tests/t204_gen_import.qma` | 已注册 |
| **`diff_sweep` 四格**（t204+t105） | **8/8 格 OK** |
| 约束负例（`gen_min(struct)`） | 现在给**合法诊断 rc=2**，**正文与 stage-0 逐字相同**（stage-0 rc=1）|
| `std/gen.qma -lib` | win/elf 两目标都 **rc=0** |

## 六、验收

| 判据 | 结果 |
|---|---|
| `qlmc_test` | **456/0**（rc=0）|
| `bootstrap --strict` | `[0]` 418.5 s / `[1]` 1,334,272 B / **[2] 109/109 逐字节** / `[2.5]` rc=2 / **[3] 不动点** / **[3.5] auto==j1** 全 PASS |
| **帧** | `_lower_builtin` 65 / `_emit_ir` **244** / `lex` 58 / **`parse` 336（2720 B，+1 槽，余 80）** / `main` 258 / `_fn` 134 / `_expand_all` 133 |
| 文本门禁 | 全 PASS（`check_cases --strict --max-gap 175` → **174**，新增注册把它降了）|
| `elf_diff` | **PASS=169 / SKIP=4 / KNOWN-RED=1 / FAIL=0**（174/174）|

**冷编 420.68 s**（起跑时另有 2 个冷编在跑，比串行约 6 min **慢 17%**，如实报）。

### ✅ `parse` 帧 +1 槽（我预判过）

我在派单时提醒"`parse` 现在 335/416，加 `gtok` 形参可能推过 410 的 WARN 线"。

**实测 335 → 336（余 80）** —— 没有超线。**但它如实报了这个数字。**

## 七、它如实报告了一个对不上的基线

> **本机用 master 原版测试文件（`9fd0f34` 的 CASES）+ 修后编译器 = PASS=452 FAIL=0**；
> 新增 2 条用例各 +2 检查 → **456**。
> **任务里写的基线 476 在本机/本 HEAD 复现不出来**（应该是环境/口径差异，
> **我没有掩盖：FAIL=0 成立，PASS 数如实报**）。

**没有为了对上我给的数字而编造。**

## 八、🔴 额外发现：**一个解释"门禁为什么抓不到"的 P1**

> **stage-0 有一个独立 P1**：泛型模板体内做 **str 有序比较**、
> 且该编译单元别处**没有非泛型 str 比较**时，stage-0 自己崩 **`KeyError: '__str_cmp'`**
> （`tools/stage0/qlm_native.py:752 resolve`；`uses_str_cmp` 在**泛型实例化阶段**才置位，
> **晚于运行时例程发射**）。

**最小例**：
```quelmara
fn g[T: Ord](a: T, b: T) -> T { if a < b { return a } return b }
fn main() { print(g("aa", "bb")) }
```
（`<`、`<=`、`>`、`>=` **全踩**）

### 而这条发现最有价值的部分

> **`t105` 不踩是因为主文件里有非泛型 str 比较先把 flag 置上** ——
> **这也解释了为什么这个 bug 一直没被差分门禁抓住。**

**⇒ 这是一类新的门禁盲区**：

> **"夹具A 走通了某个路径，是因为同一文件里别处的代码先把状态置好了"** ——
> **单独跑它就会崩，但它在夹具里永远不单独跑。**

**这与已记录的六个盲区同族**（门禁以为验 X 实际验 Y），但形状更隐蔽：
**不是门禁没跑，是夹具的上下文掩盖了缺陷。**

## 九、待办

| 项 | 内容 |
|---|---|
| **stage-0 `KeyError: '__str_cmp'`** | P1，泛型模板体内 str 有序比较 + 无别处非泛型 str 比较 |
| 3 条 `own_*` 反向分叉 | v5.39 登记 |
| `return slice_of(局部)` 悬垂 | v5.39 登记 |
