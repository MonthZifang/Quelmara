# static_word 槽位别名 —— 改前证据（v5.4 P0）

这个目录是 **"static_word 槽位别名"** 缺陷的**可复现证据**：改前（v5.3 及以前）
的实测数据、改后的对照、以及一条能重跑出这些数字的脚本。

## 缺陷是什么

`bootstrap/qlmc/qlmc.qma` 的 `static_word` 表在 v5.3 时只有 **64 槽**，而编译器
私有槽与泛型模板表**用了同一批槽号**：

| 槽 | 编译器私有含义 | 泛型模板表含义（`SW_GT_BASE + t*4 + k`，t=0..11） |
|---|---|---|
| 8  | `SW_HEAPMB`（`--heap-mb`） | 模板 t=0 的 `nid` |
| 9  | `SW_NOBOUNDS`（`--no-bounds-check`） | 模板 t=0 的 `tok_lo` |
| 10 | `SW_TRACE`（`--trace`） | 模板 t=0 的 `tok_hi` |
| 11 | `SW_LOOPALIGN`（`--loop-align`） | 模板 t=0 的 `tname_nid` |

`_gt_add` 在 **parse 期**写槽 8..11；`_cur_heap_mb()` / `_no_bounds()` /
`_trace_on()` / `_loop_align()` 在 **lowering 期**读同一批槽。

⇒ **源码里只要有 1 个泛型模板，编译器的三个开关就全部失效**，其中最严重的是
`SW_NOBOUNDS` 被写成非零值 ⇒ `_no_bounds() == 0` 不再成立 ⇒ **str 下标的
fail-fast 整段被跳过**（静默读越界字节，`rc=0`）。

### 一个使坏的细节：为什么它潜伏了这么久

`_gt_add` 存的是模板的 **tok_lo**（`fn` 前面的记号下标）。若泛型 `fn` 是文件
最开头的记号，`tok_lo = 0`，槽 9 恰好仍是 0，别名**不显形**；`module xxx` 行
（或任何前置记号）会让 `tok_lo ≠ 0`。qlmc 自举不用泛型，所以两侧都没暴露。

## 改前实测（qlmc = HEAD `cc73c31` 用 stage-0 冷编，373 s）

采集环境：Linux + wine（PE 目标），`WINEDEBUG=-all`。
qlmc sha256 = `22e6b671c7c8a0cfd5794e24ce25b547e85b3e297c6fc519f1aa1f4f8df5eb04`。
原始日志在 `pre/`，汇总在 `pre/summary.txt`。

每组都配一个**没有泛型**的对照组（`prog_plain_*`），证明触发器是
"有没有泛型模板"，不是程序形状。

| # | 程序 | 命令 | 改前实测 | 对照组 | 正常应有的行为 |
|---|---|---|---|---|---|
| 1 | `prog_gen_trace.qma` | `qlmc build ... --trace` | **`[trace]` 行数 = 0**（`pre/trace_gen.stderr`） | **38 行** | `--trace` 应正常打 lowering 进度 |
| 2 | `prog_gen_heap.qma` | `qlmc build ... --heap-mb 123` 后运行 | **`heap_limit_mb()` = 256**（`pre/heap_gen.stdout`） | **123** | 应打印 123 |
| 3 | `prog_gen_oob.qma` | `qlmc build ...` 后运行 | **`rc=0`，stdout=`98\n52\n`，无诊断**（`pre/oob_gen.stdout/.stderr`） | `rc=1`，stdout=`98\n`，诊断 1 行 | `rc=1` + `quelmara: index out of bounds (fail-fast)` |

症状 3 的 `52` 是越界读到的相邻字节，**随串池布局变化，不是判据**；判据是
`rc` 与诊断。这正是"用了泛型就静默关掉 str 边界检查"。

`pre/` 里的文件：

    summary.txt            三个症状的一行汇总（脚本自动生成）
    trace_gen.stderr       --trace 的全部 stderr（0 行 [trace]）
    trace_plain.stderr     对照组（38 行 [trace]）
    heap_{gen,plain}.stdout / .stderr
    oob_{gen,plain}.stdout / .stderr
    exe/                   当次编译产物（PE）

## 怎么重跑

    # 用某个 qlmc（PE）采一组数据到 <outdir>
    tests/evidence/static_word_alias/capture.sh build/impl/qlmc.exe <outdir>

改前的数据在 `pre/`；改后用**同一个脚本**再采一份，唯一变量是 qlmc 二进制。
`capture.sh` 会在每组编译后检查 `rc`，编译失败直接退出 —— 避免把
"编译失败所以 0 行 trace"误当成症状。

## 改后（v5.4，方案 A：128 槽 + 编译器私有槽搬到 64..127）

同一条冷编流程（stage-0 编本分支，366 s），qlmc sha256 =
`c5405ef89b4af738b31767acd3c2ab2349dafde9e941193c28df3b7e06388da7`，
产物 **8,093,184 字节**（改前 8,092,672，**+512 B** = 静态区 64×8 字节）。
原始日志在 `post/`。

| # | 改前 | **改后** | 对照组（改前/改后相同） |
|---|---|---|---|
| 1 trace | `[trace]` 0 行 | **38 行** | 38 行 |
| 2 heap | `heap_limit_mb()` = 256 | **123** | 123 |
| 3 oob | `rc=0`，stdout=`98\n52\n`，无诊断 | **`rc=1`，stdout=`98\n`，诊断 1 行** | `rc=1`，`98\n`，诊断 1 行 |

三条症状全部消失，而且**有泛型**的组现在和无泛型的对照组逐字一致 ——
这正是判据：修复不是"把 trace 打开"或"把 256 写死"，而是让泛型模板登记
不再碰编译器私有槽。

## 永久回归

`s109_gen_oob`（`tests/selfhost/s109_gen_oob.qma`，注册进
`tests/qlmc_test.py` 的 `CASES`）把症状 3 固化成差分用例：

* 改前：qlmc `rc=0`（打印越界字节），stage-0 `rc=1` + 诊断 → **FAIL**
* 改后：两侧都是 `rc=1` + `index out of bounds` → **PASS**

槽位本身的结构约束由 `tools/dev/check_static_words.py` 守：重复槽号、
越界、编译器私有/目标 ABI 分区、以及**从 `SW_GT_BASE` 推导模板表区间**后
与其它 `SW_*` 的不重叠断言（8..11 这条人工清单会漏，公式推导不会）。

## 夹具 s109 的改前 / 改后对照（直接实测）

命令（`tests/selfhost/s109_gen_oob.qma`，PE 目标，Linux 走 wine）：

```bash
qlmc build tests/selfhost/s109_gen_oob.qma -o /tmp/s109.exe && wine /tmp/s109.exe
```

| 编译器 | stdout | stderr | rc |
|---|---|---|---|
| stage-0（改前/改后都一样） | `3\n98\n` | `quelmara: index out of bounds (fail-fast)` | **1** |
| qlmc 改前 `22e6b67…` | `3\n98\n52\n` | （空） | **0** |
| qlmc 改后 `c5405ef…` | `3\n98\n` | `quelmara: index out of bounds (fail-fast)` | **1** |

`52` 是 `s[9]` 越界读到的相邻字节（串池布局决定，**不是判据**）；
`3` 是泛型调用 `pick(3, 7)` 的输出。改前唯一不同的是 **rc 与诊断**——
这正是"静默关掉边界检查"的安全后果。

