# v4.261 — vec 元素读取保留元素类型（stage-0 侧，收 D-3）

- 日期：2026-12-12
- 任务：**第一阶段「统一核心」**。收 `build/scout-builtins/FINAL.md` 侦察报告的
  **D-3**：stage-0 的 `vec` 元素读取丢失静态类型标记（qf64/bool），与 qlmc 逐字节分叉。
- 影响面：`tools/stage0/qlm_native.py`（`_vec_tag_of`、`eval` 的 vec 下标路、
  `lower_vec_method` 的 `pop` / `get`）、`tests/selfhost/s82_vec_elem_types.qma`、
  `tests/qlmc_test.py`（CASES 末尾追加一条）。

## 怎么发现的

差分侦察里对 `vec` 元素读取做矩阵（`v[i]` / `.get()` / `.pop()` × 元素类型），
stage-0 与 qlmc 分叉、而 qlmc 一直是对的（产品链路正确、基准错）：

| 元素类型 | 路径 | stage-0 改前 | qlmc（正确） |
|---|---|---|---|
| f64 | `v[i]` | `4609434218613702656`（IEEE 位模式） | `1.5` |
| f64 | `.get()` | ✅ 已对（v3.82 只补了这里） | `1.5` |
| f64 | `.pop()` | `4612248968380809216`（位模式） | `2.25` |
| bool | `v[i]` / `.get()` / `.pop()` | **三条全错**：打 `1` / `0` | `true` / `false` |

**不只是打印口径，是数值错**：`let x = v[0] * 2.0; print(x)` 改前 stage-0 得
`9.218868e+18`（把 f64 位模式当整数再转 double），qlmc 得 `3`。

前置根因（侦察报告之外、实现时必须一起补）：`_vec_tag_of`
（`qlm_native.py:11405`）**对 bool 元素返回 `None`** —— 它只有
str / agg / 窄标量 / f64 / vecinner / mapinner 六个分支。而三条读取路径都靠
`_vec_elem` 拿这个标签来决定"要不要打标记"，所以只改三处而不管标签的话，
`elem == "bool"` 永远不成立，改了也不生效。parser 侧的 `vec_elem_tag`
（`qlm.py:5308`）本来就把 bool 当标量返回 `"bool"` —— 两套标签体系不一致。

## 修法（stage-0，4 个改动点）

| 位置 | 改了什么 |
|---|---|
| `_vec_tag_of` | 新增 `("named","bool") → "bool"` 分支（与 f64 分支同形）。这一处同时点亮三条路径 —— `_vec_elem` 返回的就是它。 |
| `eval` 的 vec 下标路（`v[i]`） | 在原有 str/vecinner/mapinner 三条重挂路径后补 `f64 → _mark_float`、`bool → _mark_bool` |
| `lower_vec_method` 的 `pop` | 同上补 f64 + bool（原来只有 str/vecinner/mapinner） |
| `lower_vec_method` 的 `get` | 补 bool（f64 在 v3.82 已有） |

口径统一：三条路径现在都按 `int/str/bool/f64/聚合/嵌套 vec/map` 同一份标签
打标记。核对过 `"bool"` 字符串标签的消费方：`narrow_of(("named","bool"))`
返回 `None`（push/set 不截断）；`for x in vec` 的标签链只认
str/agg/vecinner/mapinner，bool 落空 → 与改前一致（`for x in vec[f64]` /
`vec[bool]` 是另一条分叉，qlmc 侧编译期拒绝，**本版不修**）。

**本版改的是对拍基准侧（stage-0）**：改后 stage-0 产物会变（变对），
qlmc 产物不变；分叉从"存在"变"消失"是预期结果。

## 验证

### 1）改前 → 改后（同一批探针，PE + ELF 都跑）

探针在 `build/impl/probes/`，差分器 `build/impl/diff_run.py`。
**判据是三方**：stage-0 == qlmc == **手写的独立 oracle**（期望值不从任何一侧抄，
f64 值按十进制语义手算），避免"两侧一起错"也能通过。

| 探针 | 手写期望（改后两侧都满足） | 改前 stage-0 |
|---|---|---|
| p_int | `7 / 8 / 8` | 一致 |
| p_str | `aa / bb / bb` | 一致 |
| p_bool（v[i]/get/pop/`!`/if 五条路径） | `true / false / false / yes / false` | `1 / 0 / false / yes / 0` |
| p_f64（v[i]/get/pop/`v[0]*2.0`） | `1.5 / 2.25 / 2.25 / 3` | 位模式 / `9.218868e+18` |
| p_f64_arith（三条路径全参与运算） | `3 / 2 / 1` | `9.218868e+18 / 2 / 4.609434e+18` |
| p_nested（vec[vec[int]]） | `2 / 6 / 1 / 7` | 一致 |
| p_map（vec[map[int]int]） | `10 / 20 / true` | 一致 |
| p_param（vec[f64]/vec[bool] 经形参进函数） | `1.5 / true / 2.5` | 位模式 |

改后 **8 个探针 × PE/ELF 全部 `IDENTICAL + oracle OK`**；
`p_int / p_str / p_nested / p_map` 改前改后都一致（零回归基线）。
证据：`build/impl/evidence/{before,after}/`。

### 2）新夹具

`tests/selfhost/s82_vec_elem_types.qma`：六种元素（int/str/bool/f64/vec[vec]/vec[map]）
× 三条路径，加 `assert` 钉死 f64 数值（`v[0]*2.0 == 3.0`、`pop()-0.5 == 1.0`）
与 bool 标记（`bb == true`），并覆盖"经形参进函数"的标签通道。
已注册进 `CASES` 末尾。

### 3）三交叉

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=207 FAIL=0**（113.0 s；基线 205 + 新夹具 2 条断言） |
| `tests/elf_diff.py`（stage-0 native vs qlmc elf） | **PASS=97 SKIP=2 FAIL=1**；唯一 FAIL 是**既有** `s22_f64print`（qlmc ELF 端 f64 字面量精度能力分叉，见 `docs/07-gaps.md` §7.26 / v4.253 CHANGELOG，与本版无关）。两个 SKIP：`s12_ffi`（`@ffi` 只在 PE 实现）+ `"1"/"4"`（脚本 `cases()` 正则从 `for j in ("1","4")` 误抓的既有现象）。**新夹具 `vec_elem_types` PASS（109 字节, rc=0）**。 |
| `tests/selfhost/s*.qma` 全编（改后 stage-0，PE + native 各一遍） | **65 文件：PE fail=1（`s50_syscall`，syscall 是 ELF 专属，按设计）；native fail=1（`s12_ffi`，@ffi 按设计）；非预期失败=0** |

### 4）既有夹具依赖扫描（最容易翻车处，零命中）

全仓 `vec[f64]` / `vec[bool]` / `vec[float]` 只有三处：
1. `tests/selfhost/s46_containerelem.qma`（CASES 内）：只用 `vec[f64].push` + `.get()`
   —— `get` 的 f64 分支 v3.82 就有，**无 `v[i]`、无 `.pop()`**，输出不受本版影响；
2. `bootstrap/interp/qlm_interp.qma`：`fp: vec[f64]` 只做 `push()` / `get()`，同样走
   已正确的路径；
3. `tests/qlmc_test.py`（仅注释提到）。
`tests/selfhost/` 里 `.pop()` 出现次数 **0**；`vec[bool]` 既有夹具 **0**；
`std/` 与 `examples/` 里 `vec[f64]` / `vec[bool]` **0**。
**没有任何既有夹具依赖"f64/bool 元素当 int 读"的旧错误行为**（若有，改前就是红的）。

## 本版不碰 / 已知仍分叉

- **`for x in vec[f64]` / `vec[bool]`**：stage-0 能编（输出仍是位模式 / 1-0），
  qlmc **编译期拒绝**（`for k in vec 目前只支持 int / str 元素`）。这是侦察报告里的
  另一条（⑨），本版按要求不修、`s82` 也不覆盖；上面已确认本次标签改动**没改变**
  这条的行为（for-in 的标签链不消费 f64/bool 标签）。
- `vec[Struct].pop()` 的 let 绑定垃圾值（D-5）、`map` 的 D-4c 遍历顺序等其它条目，
  不在本版范围。

## 教训

**"打印口径不对"往往只是症状 —— 真正丢的是静态类型标记。** 同一个 f64 元素，
`.get()` 带着标记、`v[i]` / `.pop()` 不带，于是同一个值在同一个程序里一会儿是
`1.5`、一会儿是 `4609434218613702656`；而 `* 2.0` 把它变成数值错。
排查时不应从打印函数下手，而应检查"值从哪条路径出来、标签在哪一步丢的"。

**改对拍基准时必须用独立 oracle。** 如果只做 stage-0 vs qlmc 的逐字节比较，
把 stage-0 改成另一个错值、而 qlmc 恰好也错成那样也能通过。本版把期望 stdout
手写进差分器（f64 按十进制语义手算），三方一致才算过。
