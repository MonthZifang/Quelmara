# v4.173 — 三个编译器阈值接进 `Quelmara.toml` + 循环头对齐可配（配置面收口）

- 日期：2026-12-02
- 任务：用户要求"写死的限制…改为可在**配套文件**里自定义"。v4.167/v4.172
  已经给 `loop_align` / `hoist_per_head` / `hoist_dcnt` 加了**命令行**开关，
  但它们还没接进 `bench/speed/run.py` 的 toml 读取链路与文档 ——
  命令行能用、配置文件不管用，等于没做到"配套文件里自定义"。
- 影响面：`bench/speed/run.py`、`Quelmara.toml`、`docs/05-toolchain.md`。
  **编译器本体零改动**，生成的机器码不变。

## 补齐的三条链路

v4.167/v4.172 的开关只到 `qlmc` 命令行。`bench/speed/run.py` 会把自己从
`Quelmara.toml` 读到的值转成命令行参数传给 `qlmc`（qlmc 自己没有 toml
解析器），但当时漏了这三个键。现在补齐：

| 配置键 | 默认 | run.py 命令行 | qlmc 命令行 |
|---|---|---|---|
| `[build] loop_align` | 16 | `--loop-align N` | `--loop-align N` |
| `[build] hoist_per_head` | 1 | `--hoist-per-head N` | `--hoist-per-head N` |
| `[build] hoist_dcnt` | 5 | `--hoist-dcnt M` | `--hoist-dcnt M` |

`run.py` 新增 `hoist_per_head_from_toml()` / `hoist_dcnt_from_toml()`，
与既有的 `loop_align_from_toml()` 同一写法（复用 `_toml_int(..., minimum=...)`）。
**优先级：命令行 > `Quelmara.toml` > qlmc 编译期默认**，与 `slot_limit` 一致。

三个值都记进 `results.json` 的 `build_options`，基准结果可追溯。

## `Quelmara.toml`

```toml
loop_align     = 16   # 循环头对齐字节数（0 = 关）
hoist_per_head = 1    # 每循环头至多外提几条装载
hoist_dcnt     = 5    # 循环体内不同临时值种类数上限
```

三行都带注释说明"这是经验值、依赖循环形状与寄存器压力、可在此调"。

## `docs/05-toolchain.md` §2.1

那张"编译器自身的可调限制"表从 3 行扩到 6 行，补上三个新键与它们的
取值范围/语义。以后加新开关时这张表是**唯一清单**（判据：qlmc 命令行里
每个 `--xxx` 都要在这张表里出现一次）。

## 验证

| 项 | 结果 |
|---|---|
| 76 项基准输出校验和（vs v4.172） | **76/76 完全一致** |
| 编译器本体 | **零改动**（`bootstrap/qlmc/qlmc.qma` 未动） |
| `python tests/qlmc_test.py` | **PASS=140 FAIL=0** |
| `python tools/dev/qlmc_coverage.py` | **PASS：70 / 70** |
| `run.py` 读取三个键 | `hoist_per_head=1 hoist_dcnt=5 loop_align=16` ✅ |
| check_docs / check_names / check_origin | 全 PASS |

## 为什么这算"实质进展"而不是文档整理

用户的原话是"**可以在配对文件中自定义**"。v4.167/v4.172 只做到"命令行
可以传"；而 `bench/speed/run.py` 是所有基准（含 CI）的唯一入口，它不读
toml 就等于**实际使用中没法配置** —— 这条链路不通，前两版的开关在
真实工作流里是死的。本版把它接通，并把它写进唯一的配置表。

同一类"开关只到一半"的问题在 v4.168 已经出现过一次（`--no-bounds-check`
漏了字符串下标）：**检查清单必须是"这个开关影响到的全部代码路径"，
不是"我改了哪几处"。**
