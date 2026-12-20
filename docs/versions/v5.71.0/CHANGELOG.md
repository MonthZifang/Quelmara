# v5.71.0 CHANGELOG —— `cstr_read` 落地 + 裸 `{}` 诊断 + b37 三道闸门定位

> 日期：2026-12-20　基线：v5.70.0 → 本版 `VERSION` = **5.71.0**

## 一、版本定位

本版修 2 条真缺陷（**文档承诺但 qlmc 缺失的 `cstr_read`**、裸 `{}` 两侧不同文），
新增 1 条常备盘点门禁（编译期诊断出口前缀），并把 b37 的性能瓶颈从"错的归因"
重定为**三道可量化的闸门**（附带一份可复跑的统计脚本）。**性能收益：仍为 0**
（本轮按纪律"先统计、为 0 就停手"，没有写任何 pass）。

## 二、缺陷修复

| # | 缺陷 | 修前 | 修后 |
|---|---|---|---|
| D7 | **`cstr_read(p)` 文档承诺、qlmc 缺失** | qlmc **rc=2 `未定义函数 cstr_read`**；stage-0 rc=0（两侧能力分叉） | `_lower_builtin` 新增分支：**零新 opcode / 零新运行库例程 / 零新 static_word 槽**，纯既有 IR 的 S 形扫描环 → 复用 `_bi_mem_str`；上界 64 MB，扫满无 NUL 则 `EXIT 7` fail-fast（stage-0 无上界，**有意的差异**，已写入文档并列为下一轮待办） |
| E5 | 裸 `{}` 语句块两侧不同文 | stage-0 `意外的记号 '{'` / qlmc `期望表达式`，且都不指向真正原因 | 两侧**同一段正文 + 同一行号**：`本语言没有独立的 {} 语句块：{ 只跟在 fn/if/else/while/for/match/arena 之后`；`02-language.md` §5.1 写明；正向对照（结构体字面量 `Pt { x: 1 }`）两侧都不受影响 |

D7 判据：`tests/t210_cstr_read.qma` 进 CASES 真差分，**三端逐字节相同**
（stage-0 PE == qlmc PE(wine) == qlmc ELF 直跑 == qlmc A64 qemu-aarch64）。
E5 判据：`tests/bad/bare_block.qma` 进 `NEGATIVE_BOTH_SIDES`（115 例 / 46 两侧同文 / 0 单侧分叉）。

## 三、新发现的门禁盲区（做成可执行盘点）

`check_bad.norm()` 与 `neg_msg_body()` 只去掉**一个** CLI 前缀，而 stage-0 的前缀
**包含行号**（`[qlm] 编译错误：line N: msg`）、qlmc 的前缀是 `error: `。因此凡走
`_fail`（`qlmc: line N: msg`）的 qlmc 诊断**永远进不了 `NEGATIVE_BOTH_SIDES`** ——
一整类语言检查会漏出门禁覆盖。

新增 `tools/dev/check_parse_diag_prefix.py`（**提示级**，未接 `gate_all`、未批量改）：
实测 `_err_line` **10** 处（可登记）/ `_fail` **77** 处 / `eprint("qlmc: line …")` **8** 处
（不可登记）；`--self-test` 5/5；`--strict` 实测 rc=1。批量改 `_err_line` 列为下一轮独立任务，
完工判据就是 `--strict` 接进 `gate_all`。

## 四、b37 性能：从"错的归因"到三道可量化闸门

- **R5 的两处归因被证伪**（报告已加更正批注）：`_opt_copy` **从不**转发 `LOADD`
  （入口条件是 `ins.op == OP_MOV`），b37 内层那 6 条 `LOADD a=3 imm=0` 至今原样在 IR 里；
  `_loadhoist_pure` 不认 `JCMPVLEN` 也不是 b37 撞上的那道闸。
- **真实三道闸门**（b37 的 3 个循环全部在 `callish` 就被 `continue`，连候选扫描都没进）：
  1. `a.set(j,…)` 降级成 `OP_MEMCPYN`(op=39)，被 `_callish_barrier` 当调用 → 修法需
     "可证明无别名的内存拷贝"（中-高）；
  2. b37 用 `vec[map[str]int]`，`push` 写头块 ⇒ `_loadhoist_mem_safe` 拒绝 —— **这个拒绝是正确的**
     （外提会读到旧 data 指针）→ 修法需别名分析 + "循环内不扩容"证明（高）；
  3. `_loadhoist_base_ok` 的 `q > d` 把"定义点之后、循环头之前的 if 汇合点"误判为未初始化
     → 修法需 CFG/支配树（中-高）。
- **全语料分布**（支撑结论不只在 b37 成立）：循环内 `LOADD` **14863 条（146 文件）**、
  被 `callish` 否决的循环 **3754 个（203 文件）** ⇒ **候选不是瓶颈，闸门才是**。
- **方法论固化**：`tools/dev/hoist_shape_stats.py`（基线口径 `HOIST base` = 0/0 可自我校验），
  下一轮每轮直接复跑；`07-gaps.md` §5 的 b37 行重写为三道闸门 + 各自修法代价。

## 五、门禁与三端

### 5.1 主门禁（`tools/dev/gate_all.py`，编译器 md5 `79e867f8`）

- `gate_all`：**24 PASS / 1 FAIL**，唯一 FAIL 是 `autovec` 的
  「点积（`--no-bounds-check`）只有 1.16x（< 1.2x 回归守卫）」—— **并发负载下的计时假红**：
  门禁默认不传 `--baseline`，该单项阈值是 1.2x，而并发时 TV/TS 出现 1.16x；
  **独立复跑 4 次全部 PASS**（PASS=82 / FAIL=0 / SKIP=5，实测 1.38 / 1.38 / 1.36 / 1.38x，
  距 SSE2 p0 天花板 ≈1.5x）。已如实登记，不当作真实回归。
- `qlmc_test` 全量：**934 通过 / 0 失败**（净增 `t210_cstr_read` 与 D7/E5 相关判据）。
- 轻门禁：check_docs（879 md）/ check_cases（**RATCHET PASS 108≤108，基线未动**）/
  check_bad（115 例 / 46 两侧同文 / 0 单侧分叉）/ check_op_names / check_static_words /
  check_builtin_arity（分派 110 / 表 87 / 豁免 23）/ backlog_gen --check / check_sp_timeout 全 PASS。

### 5.2 自举与三端

- 自举：**`s1 == s2 == s3 == 79e867f8`**（2,051,072 B）；HEAD 干净重编复现同一 md5。
- A64 12 级：**12 PASS / 0 FAIL / 0 SKIP**（129.34s）。
- A64 执行级 sweep：**DIFF=0**（退出码 0，无分叉）。
- `cstr_read` 三端：stage-0 PE == qlmc PE(wine) == qlmc ELF(直跑) == qlmc A64(qemu) **逐字节相同**。
- 裸 `{}`：`check_bad` 两侧同文（NEGATIVE_BOTH_SIDES 逐字判定）。

### 5.3 性能回归门禁

- **PASS**：`total=78 ok=71 improved=4 suspect=1 fail=0 retested=1 size_fail=0`；
  中位 **1.044×**、几何 **1.040×**；体积逐项超阈值 0 项。**真实回归 0 项**。


## 六、已知问题

1. b37 的三道闸门未修（各需别名分析/CFG，已按依赖排序立项）。
2. `--trace` 表达式实参渲染（`07-gaps` §5.2 第 1 条）：**9 种形状 + 真实插桩点 +
   自举全量 `--trace`（29 683 行）均未复现**，原插桩源码未入库 ⇒ 记"未能复现"，
   未声明修复。
3. `cstr_read` 的 64 MB 上界与 stage-0 的"无上界"是有意差异，统一留待下一轮。
4. D6 `.pdata/.xdata` 只交方案（L 级）；诊断出口批量改 `_err_line`（77 处）留待下一轮。
