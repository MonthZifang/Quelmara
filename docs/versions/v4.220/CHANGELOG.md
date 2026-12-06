# v4.220 — 逐基准构建旋钮：撞限制不必改编译器源码

- 日期：2026-12-06
- 任务：落实「遇到限制性问题时，改为可在配套文件中自定义 / 更多槽位 /
  特定位置自定义 / 放宽范围」这条要求。
- 影响面：`bench/speed/run.py`、`Quelmara.toml`（注释）、`docs/05-toolchain.md`。
  **编译器与基准源码零改动**，默认配置下行为不变。

## 背景

qlmc 有一条 416 帧槽上限（改大函数前必须确认不会编不过自己），
还有几个"因机器/基准而异"的阈值：堆上限、循环头对齐、两个装载外提阈值。
以前只有 `bounds` / `loop_align` 能逐基准覆盖，其余只能改 `[build]` /
`[memory]` 的**全局值** —— 为了一个基准放宽，会同时影响全部 76 项。

## 改法：`[bench.<id>]` 段扩成完整的逐基准构建旋钮

`run.py` 的 `bench_overrides_from_toml()` 现在解析：

| 键 | 范围 | 作用 |
|---|---|---|
| `bounds` | `"on"` / `"off"` | 是否保留越界检查（v4.179） |
| `loop_align` | 0..64 | 循环头对齐（v4.200） |
| `slot_limit` | 64..512 | **帧槽上限**（撞 416 时放宽，v4.220） |
| `heap_mb` | 1..4096 | 堆上限（v4.220） |
| `hoist_per_head` | 1..8 | 每个循环头最多外提几条装载（v4.220） |
| `hoist_dcnt` | 0..64 | 外提压力阈值（v4.220） |

优先级固定为：**基准段 > 全局段（`[build]` / `[memory]`）> 编译器默认**。
值超出范围或不是整数时**静默忽略并回落到全局值**（和 `loop_align` 原口径一致）。

示例（只给 b70 放帧槽、只给 b49 改对齐）：

```toml
[bench.b70_lin_search]
slot_limit = 480

[bench.b49_floyd]
loop_align = 8
```

## 端到端验证（临时覆盖后已还原）

给 `b22_knapsack` 临时加 `slot_limit = 420`，`run.py --only b22_knapsack`
实际发出的 qlmc 命令里出现 `--slot-limit 420`，结果 JSON 的
`build_options.bench_overrides` 也记录了这一条；还原后全局行为不变。
新增的注释与文档不改变任何默认值（当前 `[bench.*]` 仍只有 3 条 `loop_align`）。

## 为什么不是"改编译器"

- 帧槽/堆/对齐这些是**机器相关经验值**，写死在编译器里换 CPU 就要重编；
- 逐基准放宽比全局放宽安全：不会让另外 75 项一起背代价；
- 真的需要更大范围时（如 slot_limit > 512），应先在编译器侧确认
  临时槽池/栈探测的上限，再改 `_emit_fn`；本版不擅自放宽编译器硬上限。

## 验证

| 项 | 结果 |
|---|---|
| `python -c "import ast; ast.parse(open('bench/speed/run.py').read())"` | 通过 |
| 临时 `[bench.b22_knapsack] slot_limit = 420` | qlmc 命令行与结果 JSON 都体现该值 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
