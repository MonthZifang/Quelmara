# B13-DIV-REPORT —— v5.62：精确整除强度削减（b13_collatz 主攻）+ 取址逃逸常量源 P0

- 任务：`task-127`；目标锚 `goal-418dd742`「性能向 C 持平」+「历史遗留缺陷修复」。
- 分支：`b13div`（已 rebase 到 master `830f023c`，合入提交 `34dc3d32`）。
- 写域：`bootstrap/qlmc/qlmc.qma`、`tests/b13_div_exact.qma`、`tests/qlmc_test.py`（CASES 登记）。

## 0. 结论

| 项 | 结果 |
|---|---|
| 形状 | `if x % 2^k == 0 { ... x / 2^j ... }`（1 ≤ j ≤ k），守卫是 `_opt_and_test` 融合出的 `FLAG_TEST`（`test x, 2^k-1; jne`） |
| 变换 | 落空块里同一 vreg 的 `DIVC`（除数 2^j）→ 单条 `BINI SAR`；`MODC` → `CONST 0` |
| 精确性 | x 是 2^j 的倍数时，向零截断的有符号除法与算术右移**逐位相同**（含负数：`-4/2 == -2 == -4>>1`）。不要求非负——与只证非负的 `_opt_divc_unsigned` 互补 |
| 安全性（四道） | ① x 无地址逃逸（`_nn_escaped`）；② 落空区间单入口（除守卫外无跳转落入）；③ x 在守卫之后没有被写（vreg 非严格单赋值）；④ 只认 `jne` 落空。任一不满足 = **一行不改** |
| b13_collatz | 偶数分支从 6 条符号修正链降到 1 条 `sar`；墙钟实测见 §3 |

## 1. 为什么 b13 能吃到

`while n != 1 { if n % 2 == 0 { n = n / 2 } else { n = 3*n + 1 } }`。
偶数分支里 `n` 必是 2 的倍数，但 `while n != 1` 证不出非负，所以既有的
`_opt_divc_unsigned`（要求非负）用不上，`n/2` 一直发带符号修正链
（`cdq`/`shr`/`add`/`sar` 一类）。本变换认的是"守卫刚证明过整除"这个事实，
与符号无关。

## 2. 负向与不动点

- 负向段（`tests/b13_div_exact.qma` 内）：`x % 3 == 0`（非 2 的幂）、
  `x % 2 != 0`（除法在 taken 分支）、`x` 取址逃逸（别名可能改 x）——
  要求产物与基线**逐字节相同**。
- 失败方向：所有判据不满足时零 IR 变化、零 vreg、零帧槽。
- `--no-...` 开关：本变换没有独立开关（只是守卫后的局部折常量），
  以"负向段产物逐字节相同"作为闸。

## 3. 性能（合入态实测）

| 基准 | 基线 | 本版 | 变化 |
|---|---:|---:|---:|
| b13_collatz | 见 `docs/reports/PERF-BASELINE.md` 口径 | 待本节测量数据 | 待测量 |

> 数字口径：同机、两趟 × min-of-5、固定核；与 C 的比值见
> `docs/reports/V562-PERF.md`（v5.62 合入态全量）。

## 4. 顺带修掉的 P0：取址逃逸帧槽变量被当常量源

```quelmara
fn poke(x: &int) { x = x + 1 }
fn main() { let mut y = -8  poke(y)  print(y / 2) }   // 旧: -4（折了 -8/2），正解 -3
```

- 根因：v4.124 的常量传播推理是「`ndef == 1` ⇒ 该 vreg 在任何读取点的值都等于
  这处 CONST」。对**取址逃逸**的帧槽变量不成立——`&y` 传给被调后，被调可写穿
  指针改掉槽里的值；`ndef` 只保证本函数只写一次。实测 `y*2` 折成 `-16`
  （正解 `-14`）、`y%3` 折成 `-2`（正解 `-1`），三端静默错值。
- 修法：三处 `cok.set`（`OP_CONST` / `MOV→CONST` / 折叠出 CONST）补既有的
  `_nn_escaped` 判据（别名分析一直用它挡别名）。失败方向安全：取址变量只是
  不进常量表，语义只会更正确；非取址程序**逐字节不变**。
- 夹具：`tests/b13_div_exact.qma` 的 `escaped_case` 段钉住该形状；
  已登记进 `tests/qlmc_test.py` 的 CASES。

## 5. 门禁

见 `docs/versions/v5.62.0/CHANGELOG.md` §五（合入态数字单一来源）。
本分支自带判据：`tests/b13_div_exact.qma` 的 29 条 assert（ELF/PE/A64 三端
与 stage-0 逐字节相同）。