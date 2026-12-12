# v4.260 — `defer` 的另外两个触发点：`break` / `continue` 跳出块

> **合并说明**：本分支（`v4258`，base `c3fef42` = v4.255）只做 defer 这一条。
> 主树另有 v4.257（槽位回归 + fs_mkdir）、v4.258（f64 字面量编译期解析）、
> v4.259（map）三次修复，各有自己的 CHANGELOG；本文件只写 defer 部分。

- 日期：2026-12-12
- 版本：v4.260
- 任务：**第一阶段「统一核心」**，收 `defer` 语义分叉（`02-language.md` §8.6）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（新增 `const C_LDBASE`、`_loop_push` 记录
  循环体帧的 defer 下界、新增 `_lower_loop_exit`、`_lower_stmt` 的
  `S_BREAK`/`S_CONTINUE` 分支）；新增 `tests/selfhost/s71_defer_exit.qma`；
  `tests/qlmc_test.py`（`CASES` 末尾追加）。

## 缺陷

`docs/02-language.md` §8.6 明写 defer 的**四个**触发点：

> 触发点：块正常结束、`return`、`break`、`continue` 跳出该块

qlmc 只实现了前两个。`_lower_stmt` 的 `S_BREAK`/`S_CONTINUE` 分支只发一条
`OP_JMP`，**没调 `_emit_defers`** —— 被跳出的块里已登记的 defer 被整段跳过。
不崩、不报错、只是少跑清理，属于"静默错"（§4.3）。

四条复现（stage-0 vs 修前 qlmc，PE 与 ELF 同症状；右列是修前 qlmc）：

| 形态 | stage-0 | qlmc（修前） |
|---|---|---|
| `while` 里 2 条 defer + `break` | `d2 d1 end` | `end` |
| `for` 里 defer + `continue` | `0 d d 2 d end` | `0 d 2 d end` |
| `for` 里 defer + `break` | `0 d d end` | `0 d end` |
| 嵌套 `if` 里的 defer + `continue` | `inner-d inner-d 1 outer-d 2 outer-d end` | `inner-d 1 outer-d 2 outer-d end` |

**为什么一直没发现**：`tests/t91_defer.qma` 的 c6（continue 路径）早就在
stage-0 上过、在 qlmc 上挂，**但 t91 不是差分夹具，也从没进过任何门禁**。
修前用基线 qlmc 编 t91 的原始输出（存盘
`build/impl/pre_baseline_t91_fail.log`，rc=1、stdout 为空）：

```
assert failed: c6 len
```

这与 v4.254 的 `s51_fs`、v4.255 的 `s57_parfor` 是同一个失败形态：
**夹具存在，但没进对应门禁**（§7.58/§7.59）。

## 根因

`fc.loops` 按 `(d-1)*2` 只存 cont/brk 两个标签，**没有 defer 层次信息**。
`_emit_defers` 只在 `_lower_block` 正常结尾（块尾）与 `S_RETURN` 被调用；
break/continue 路径上根本不知道"该回到哪一层 defer 深度"。

## 修法：`loops` 的平行数据区，零 struct 改动

1. `const C_LDBASE = 300`：在 `cells` 的**高位空余索引区**开一格/循环深度，
   记"进入循环体块时的 defer 栈深度"。`cells` 本来就是 `_cell_ensure` 按需
   扩容的普通 vec（f64 字面量缓存 51..114、XMM 121..139、f64 常量 141..180
   都在这条路上），所以不占 `_new_fc` 的初始格、也不改任何 struct 布局。
2. `_loop_push` **内部**读 `fc.cells.get(C_DEF)` 写进 `C_LDBASE + C_LD`。
   取值点是准的：`_loop_push` 之后紧跟循环体的 `_lower_block`（5 处调用点
   while / for range / parfor 退化 / `for k in map` / `for x in vec` 已逐个核对，
   中间只发 IR、不登记 defer），所以此刻的 `C_DEF` 就是 `_lower_block` 的 base。
   `_loop_pop` 不动：只减 `C_LD`，按深度索引读不到陈旧值。
3. 新增 `_lower_loop_exit(fc, want_cont, ep)`：取
   `base = cells[C_LDBASE + C_LD - 1]`，把 `[base, C_DEF)` 逆序发出去
   （复用 `_emit_defers`），**发完把 `C_DEF` 回滚到发之前的 `cur`**（同一块里
   break 之后还可能登记 defer；而 `_emit_defers` 收尾会把 `C_DEF` 写成 base），
   最后返回 cont/brk 标签。
4. `_lower_stmt` 的 `S_BREAK`/`S_CONTINUE` 分支缩成"取 want + 调它 + 发 JMP"：
   局部变量从 3 个降到 2 个，不啃 `_lower_stmt` 贴近 416 的帧槽余量（§4.1）。

**层次口径**（最容易做错的一条）：break/continue **只跑到循环体帧**，
`[base, C_DEF)` 正好是"循环体帧 + 它里面所有嵌套块"，外层块（含函数帧）的
defer 不在区间里 —— 留到 `return`/函数尾（§8.6；`t91` 的 c10 钉这条）。

### 踩过的坑：给 `FnCtx` 加字段 → `_lower_builtin` 417 槽

第一版按"平行栈"的直觉给 `FnCtx` 加了 `loop_defer: vec[int]` 字段。冷编
（293 s）成功，但 `bootstrap_test --strict` 的 **stage-2 当场红**：

```
qlmc: 局部变量/聚合超出帧（416 个 8 字节槽）
  当前函数：_lower_builtin
  需要 417 个槽（已用 416，本次要 1）
```

根因：**FnCtx 是聚合形参**（`_lower_fn` 把聚合形参按值拷进函数自己的帧区域），
加一个 vec 字段 = **每个收 `fc: FnCtx` 的函数帧 +1 槽**；`_lower_builtin`
正好贴着 416。这正是 `08-handoff.md` §4.1 / §4.7 的原始记录（"加字段最贵，
塞进已有容器的空余区最便宜"）。改走 `cells` 高位区后 417 消失。

> 顺带留个可复用判据：**结构体字段不是"只多 8 字节"**，对聚合按值传参的
> ABI 来说它是"每个 callee 的帧 +1 槽"。动核心 struct 前先按 §4.7 问一遍
> "能不能塞进已有 vec 的尾部"。

## 验证

| 判据 | 结果 |
|---|---|
| 冷编（stage-0 → `build/impl/qlmc.exe`，`QLM_NO_CACHE=1`） | **RC=0，287.97 s，6443520 字节，MAXRSS 529 MB** |
| 四个缺陷形态（PE+wine 与 ELF 双格，stage-0 vs qlmc 逐字节） | **8/8 PASS**：`d2 d1 end` / `0 d d 2 d end` / `0 d d end` / `inner-d inner-d 1 outer-d 2 outer-d end`，与 stage-0 完全一致 |
| 反向对照 `tests/t91_defer.qma`（c1..c13） | **修前 `assert failed: c6 len`（rc=1、stdout 空）→ 修后 `defer ok`，PE 与 ELF 都与 stage-0 逐字节一致** |
| 新夹具 `s71_defer_exit`（11 组断言，PE+ELF） | 两侧逐字节一致，`s71 defer_exit ok` |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=152 FAIL=0**（本分支基线 150；新增夹具贡献 2 条判据） |
| `python3 tests/bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 286.4 s；stage-2 8.1 s / 1038336 字节；stage-2 与 stage-1 产物 **62/62 组逐字节一致**（`s50_syscall` 按平台跳过）；stage-2 错误路径干净退 2；**不动点 stage-2 == stage-3 PASS**（10.4 s） |
| `tests/selfhost/s*.qma` 全编 | 63 个文件，**62 编过**；仅 `s50_syscall` 被 PE 拒绝（rc=2，`// qmp:platform elf`，与基线同一设计性拒绝） |
| **零回归字节**（基线 qlmc v4.255 vs 新 qlmc 产物 md5） | `s10_defer` / `s3_manyfns` / `s57_parfor`（都不含 defer+`break`/`continue`）**逐字节相同** —— 没登记相关 defer 时新代码不发任何 IR；只有 `t91_defer`（含 defer+break/continue）产物变化，符合预期 |

## 文件

- `bootstrap/qlmc/qlmc.qma`
- `tests/selfhost/s71_defer_exit.qma`（新增，11 组断言钉上面所有形态）
- `tests/qlmc_test.py`（`CASES` 末尾追加 `defer_exit`）

## 教训

- **"夹具存在但没进对应门禁"已经第 N 次**：t91 的 c6 从 v1.48 起就红在 qlmc 上，
  却因为没有登记进 `CASES`/`elf_diff` 而零告警。差分夹具登记本身值得做门禁。
- **新差分层要按"跳出的层数"钉，不是按"输出里有几条 d"钉**：只数条数会漏掉
  "跑错的层数恰好相等"的错编（例如内层和外层各少跑一条）。s71 的断言把
  顺序、层次、LIFO、退出时取值、登记语义分开钉。
