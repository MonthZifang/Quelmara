# v4.200 — `[bench.<id>] loop_align`：把"对齐偏好逐基准不同"做成配置槽位

- 日期：2026-12-02
- 任务：目标里"遇到硬编码的限制性阈值时，改为可在配对文件中自定义
  （提供更多自定义槽位 / 自动调控）"这条的延续。
- 影响面：`bench/speed/run.py`（解析 + 生效）、`Quelmara.toml`（文档 + 一条实例）、
  `docs/05-toolchain.md`。**编译器零改动。**

## 问题：`loop_align` 只有全局值，而对齐不是单调的

v4.167 引入 `loop_align` 时就写明：

> 它不是单调的：循环体很小时过度对齐反而占 fetch 带宽
> （实测 `b78_sum_digits` 在 16 下慢 1.87×、8 下最快）。

但它是**全局**开关 —— 一个基准偏好的值会连带影响其余 75 项。本轮实测：

| 基准 | `--loop-align 8` | `--loop-align 16` |
|---|---|---|
| `b49_floyd` | **1.38×** | 1.58× |
| 全量（76 项） | 16 项 >1.5×，geo **1.032** | 14 项 >1.5×，geo **0.977** |

**同一台机器上，b49 偏好 8、整体偏好 16** —— 全局开关必然二选一，
所以必须能逐基准指定。

## 改动

| 位置 | 改动 |
|---|---|
| `bench_overrides_from_toml()` | 新增 `loop_align` 键（解析 0..64，非法值忽略） |
| 构建循环 | `la = BENCH_OVERRIDES[b].loop_align，否则 LOOP_ALIGN`，再传 `--loop-align` |
| `Quelmara.toml` | 说明段 + 一条实例 `[bench.b49_floyd] loop_align = 8` |
| `docs/05-toolchain.md` | §2.1 的逐基准覆盖行补 `loop_align` |

优先级：**`[bench.<id>]` > `[build] loop_align` > qlmc 编译期默认**。

## 实测

| 项 | 结果 |
|---|---|
| `b49_floyd`（配置 `loop_align = 8`） | **1.37×**（配置前 1.56–1.58×），校验和一致 |
| 构建命令校验 | 实跑打印 `--loop-align 8`，JSON `bench_overrides` 正确记录 |
| `python -m unittest tests/test_speed_run.py` | **Ran 25 tests … OK** |
| 全量 align=16（不配置时） | 14/76 >1.5×、geo 0.977 —— **默认口径不变** |

## 边界

- 只加一个键。将来要加 `hoist_dcnt` 等逐基准覆盖，在同一函数里加即可，
  决策逻辑（`_bounds_enabled_for` 那种单一入口）不用改。
- 本机 VBS 噪声 ±20%，`b49` 的 1.37 vs 1.58 差距（13%）在 min-of-9 下
  重复出现（1605 vs 1846 µs），不是噪声。
- 这是**测量/构建口径**开关，不影响编译器产物语义。
