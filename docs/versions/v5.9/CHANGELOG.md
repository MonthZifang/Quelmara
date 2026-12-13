# v5.9 — `_lower_builtin` 帧 410 → 63 槽（解容量红线）+ 帧大小门禁 + 800 项清单重建

- 日期：2026-12-13
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/dev/check_frame_slots.py`（新）、
  `tools/dev/backlog_gen.py` / `backlog_status.py`（新）、`docs/BACKLOG.md`（重建）、
  `tests/run_win_tests.py`、`docs/05-toolchain.md`、`docs/08-handoff.md`

## 一、我算错了槽数，也找错了墙

**之前所有人（包括我）都以为 `_lower_builtin` 是 414/416。实测是 410。**

> **`3312 / 8 = 414` 是漏减 32 B Win64 影子空间。正确公式：`slot = (frame - 32) / 8`。**

**而且真正贴墙的不是它**：

| 函数 | frame | 槽 | 余量 |
|---|---:|---:|---:|
| `_lower_builtin`（改前） | 3312 B | **410** | 6 |
| **`_emit_ir`** | 3360 B | **416** | **0 —— 零余量** |
| `lex` | 496 B | 58 | 358 |
| `parse` | 2688 B | 332 | 84 |

> **`_emit_ir` 才是真正的容量红线。** 下次改它就会撞。

## 二、`_lower_builtin`：410 → 63 槽（-347）

### 为什么选 A（抽函数）而不是 B（表驱动）

B 需要"函数名 → 处理函数"的表，但**在 Quelmara 里裸函数名不是闭包**
（`docs/02 §6.5` 直接报错），closure 是 `{code, env}` 两个字，每个 handler 都要同签名 wrapper
→ **分派变成间接调用，放大 vreg 顺序审计面**；
而"名字 → int tag"的数据表**只换分派写法、不减帧**。

### 做法：43 个**带局部变量**的分支体逐字搬进 `_bi_lower_*`

- **只重缩进**，分支体逻辑一行未改
- 分派行保留 `if bn == "..." { return _bi_lower_xxx(...) }`（**分支零局部变量、零槽**）
- 因此 `check_builtin_arity.py` 的静态名字集合仍能比对

### vreg 顺序未变的证据（这是本任务最关键的证明）

`vreg` 分配顺序是**隐式契约**：v4.307 把 `d = _vnew()` 从求值前挪到求值后
→ 整程序 vreg 编号位移 → 触发 f64 潜伏缺陷（`s21_f64` 4→3）。

三条证据：
1. 同一编译器对比 baseline/新源的 irdump：**除 `_lower_builtin` 外 677 个函数 ir/vregs/frame 全同**
2. ref 编译器 vs 新编译器对 `tests/selfhost/*.qma`：**107/107 产物逐字节相同**
3. 独立审计：**43/43 分支体逐字一致**，289 个 `_lower_expr`/`_vnew`/… 调用序列**零重排**

## 三、帧大小门禁 `tools/dev/check_frame_slots.py`

- 跑 `qlmc irdump <src>` 清单，按 `slot = (frame - 32) / 8` 查
  `_lower_builtin` / `_emit_ir` / `lex` / `parse`
- 缺函数 / 坏帧 / irdump 非零 → FAIL
- 支持 `--from`（离线清单）与 `--self-test`
- **判定：WARN ≥ 410 槽；FAIL > 416 槽（严格超过）**

### 这里我给的阈值是错的，agent 修正了它

我建议"≥416 就 FAIL"。**但那会让门禁在健康树上永久红** ——
因为 `416` 是 `_st_units` 的**合法上限**（只在 `>416` 时才 `_die(2)`），
而基线 `_emit_ir` **正好 416**。

改为：**`>416` 才 FAIL，`≥410` 打 WARN**。这样零余量仍然可见（`_emit_ir` 416 会 WARN）。

**真红已验证**：417 槽样本 rc=1，打印
`slots=417 ... 剩余 -1 格 FAIL(>416) [已超 SLOT_TEMP=416]`；`--self-test` **8/8 PASS**
（含 416 绿/WARN、417 红、坏帧、缺函数、4KB guard）。

## 四、800 项清单重建为 404 项（我在上一个版本里的三个枚举错误）

旧清单不仅 F/G/H 三类是模板填充，**连 A/B/C 三类的总数都数错了**：

| 对象 | 旧表 | 实际 | 错因 |
|---|---:|---:|---|
| 根 `tests/*.qma` | 140 | **231** | 生成器用 `t1*` 前缀，**漏掉 t3–t9、t20–t99、t200–t203、win_\*** |
| `std` 模块 | 73 | **74** | 且有 **6 个是不存在的扁平路径**（`std/net_addr` 实为 `std/net/addr.qma`） |
| 内建 | 96 | **106** | 缺 v5.8 合入的 10 个 epoll/eventfd/timerfd |

**重建结果 404 项**（311 保留 + 92 补录 + 1 P0）：A-ports 74 / B-diff 200 / C-builtin 106 /
D-gaps 7 / E-gate 16 / P0 1。**删掉 489 项**（406 模板 + 81 过时 + 1 太大 + 1 不修），
原因留档；**旧 800 行冻结在 `tools/dev/backlog-800-archive.md`，不静默删除**。

> **教训**：生成脚本必须**先算对象总数再写表**，而不是先定数量再找对象填。

## 五、发现第四类门禁盲区（P0）

> `check_cases.py` 把 `tests/run_win_tests.py` 列进 `DIFF_GATES`（L70），
> 但该文件的 `case_selfcheck()` 走 `build()` → `qlm_pe.transpile_win` ——
> **只编 stage-0，从未调用 qlmc**。
>
> ⇒ `check_cases --strict` 仍打印 **109/109 差分覆盖**，其中大量只是 stage-0 自检。

**更严重**：`check_cases` **只扫 `tests/selfhost/`** —— 根 `tests/*.qma` 的 **200 项它根本看不到**。

修法写进 `docs/BACKLOG.md §8.1`（6 步）。

### 四个门禁盲区的完整账

| # | 盲区 | 状态 |
|---|---|---|
| 1 | `check_bad` 只跑 stage-0 | ✅ v5.6 修 |
| 2 | `qlmc_test` 只比 stdout | ✅ 已比 rc + 归一化 stderr |
| 3 | **CI 绿 ≠ 产物对** | ⚠️ 仍开（已四次实例） |
| 4 | **`check_cases` 绿 ≠ 差分覆盖** | ❌ **新发现，P0** |

## 六、验收

| 判据 | 结果 |
|---|---|
| `qlmc_test` | **PASS=360 FAIL=0** |
| `std -lib` | **72/72** |
| `bootstrap --strict` | **[2] 107/107 逐字节** + `[2.5]` + **[3] 不动点** + **[3.5] auto==j1** 全 PASS |
| `parallel_j4_gate --self-compile --runs 100` | **100/100** |
| 新门禁 | live PASS（63 / 416 WARN / 58 / 332）+ self-test 8/8 + 417 真红 |
| 文本门禁 | 全 PASS |

## 七、下一步

**`_emit_ir` 现在 416/416，零余量 —— 这是新的容量红线，需要单独立项。**
