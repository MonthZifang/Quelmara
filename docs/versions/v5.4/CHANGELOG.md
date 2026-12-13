# v5.4 — `static_word` 槽位别名：**用了泛型就静默关掉 str 边界检查**（P0）

- 日期：2026-12-13
- 任务：**修现行安全缺陷**（不是"预防将来"）
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  `tools/dev/check_static_words.py`、`tests/qlmc_test.py`、`tests/run_win_tests.py`、
  `tests/t175_static_words.qma`

## 一、缺陷：槽 8/9/10/11 被两个完全不同的语义共用

```
const SW_HEAPMB   = 8
const SW_NOBOUNDS = 9
const SW_TRACE    = 10
const SW_LOOPALIGN= 11
const SW_GT_BASE  = 8      ← 泛型模板表起点：SW_GT_BASE + t*4 + k
```

`_gt_add` 在 **parse 期**写槽 8..11；`_no_bounds()` / `_trace_on()` / `_cur_heap_mb()` /
`_loop_align()` 在 **lowering 期**读同一批槽。

**⇒ 程序里只要有 1 个泛型模板，就会覆盖 `--trace` / `--heap-mb` / `--no-bounds` / `--loop-align`。**

### 改前实测（不是理论风险，已经炸了）

| 症状 | 改前 | 修后 |
|---|---|---|
| `--trace` 输出行数（源码有 1 个泛型模板） | **21 → 0 行** | **38 行** |
| `--heap-mb 123` → `heap_limit_mb()` | **256**（被忽略） | **123/123** |
| **`s[9]` 越界** | **静默打印 98、rc=0** | **rc=1 + `index out of bounds (fail-fast)`** |

> **最严重的是第三条**：`str` 的边界检查被**模板 token 边界**覆盖了 ——
> **"用了泛型就静默关掉 str 边界检查"。**
>
> **qlmc 自举不用泛型，所以一直没暴露。** 又一次"我们自己不用那个特性 ≠ 它没坏"。

另有 `SW_STMTLINE=60` 与 `SW_HEAPSET=60` 的别名（v5.0 与 v4.306 撞车），一并消除。

## 二、修法：扩到 128 槽 + 编译器私有槽整体搬到 64..127

| 区间 | 归属 |
|---|---|
| **0..63** | **目标程序 ABI**（std 0..39、`heap` 60/61，其余空闲） |
| **64..127** | **编译器私有**（正好 64 个） |

新布局（编译器私有）：

```
64 MOD_ID   65 GT_TNAME  66 GT_BIND   67 GT_N      68 TARGET   69 SLOTLIM
70 HEAPMB   71 NOBOUNDS  72 TRACE     73 LOOPALIGN 74..121 GT 模板表（12x4）
122 HOISTN  123 HOISTDC  124 OPTCHECK 125 STMTLINE 126 USESFREE 127 GT_EXPANDING
```

**为什么是 A（扩槽）而不是"挪一个"**：
64 个槽已经一个不剩；B/C 是"挪一个"的**持续成本**，且挪完 8..11 仍是编译器/目标 ABI 混用。
**A 是一次性成本（bss +512 B），并把两类槽用槽号硬隔开。**

**删除 3 个死常量**（`SW_SMOD_N` / `SW_EMOD_N` / `SW_FSTR_INIT`）——
它们不占实际槽，却**制造"已占用"假象**，是这次混乱的一部分。

## 三、门禁（`check_static_words.py` 扩展）

- 同一槽号两个名字 → **FAIL**
- 槽号 ≥ 128 → FAIL
- 编译器私有槽落回 0..63 / 目标 ABI 槽进 64..127 → **FAIL**
- 槽号定义必须是**纯整数字面量**（表达式会被拒，防止绕过判重）
- **模板表区间由 `SW_GT_BASE + GT_MAX*GT_STRIDE` 公式推导（74..121），任何具名常量落进去 → FAIL**
  > **这条是关键防回归**：8..11 的问题就是"模板表起点撞上 4 个独立槽" ——
  > **靠人工列清单会漏，靠公式推导不会。**
- `QLMC_SLOT_NAMES` 与源码**双向一致**；std 侧 `SLOTS=128` 且禁用 60/61

## 四、验收（本机 Linux + wine 实跑）

| 判据 | 结果 |
|---|---|
| `bootstrap --strict` | `[2]` **103/103 PASS**（1 组 `s50_syscall` 平台跳过） |
| `[3]` 不动点 | **PASS 9.9 s**（stage2 == stage3，md5 `cb7b2d14…`） |
| `qlmc_test` | **PASS=320 FAIL=0** |
| `qlmc_coverage` | **72/72 PASS** |
| `parallel_j4_gate --runs 100` | **100/100 PASS**（`-j4` 产物 == `-j1` 参考） |
| 冷编 | 369.2 s，8,077,824 B，md5 `51006de1…`，**与 bootstrap 的 stage1 md5 完全相同**（产物确定） |

## 五、教训

**这是本次会话第五次"同一共享资源被多处消费，约定只在部分消费点被遵守"**：

| 版本 | 形状 |
|---|---|
| v4.279 | 两份转义表，改了一份 |
| v4.285 | `use` 计数三 pass 各自判据 |
| v4.317 | `S_IF` 子节点位置，四个收集器只递归 `nd.n` |
| v4.320 | **10 处** XMM0 硬编码 scratch |
| **v5.4** | **一个槽号被两个不同语义共用** |

> **判据**：凡"用数字/编号索引的共享资源"（槽号、寄存器、表下标），
> **都要有一条从定义出发的区间推导检查**，不能靠人工维护清单。
