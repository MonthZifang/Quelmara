# v4.156 — 修 bench 的 macOS 假红：把"时钟分辨率"与协议错误分开

- 日期：2026-11-30
- 任务：`bench` workflow 的 macOS job 连续多次红（v4.150 / v4.153 / v4.154
  三次，其中 v4.150 与 v4.153 是**纯文档提交**），把真正的性能信号盖住了。
  本版定位到根因并修掉。
- 影响面：基准驱动（`bench/speed/run.py`）。**编译器零改动。**

## 根因

`bench/speed/run.py` 的 `parse_out()` 对"程序报告的纳秒数"有一条硬检查：

```python
if ns <= 0:
    raise BenchmarkError("protocol: nanoseconds must be positive")
```

而 macOS（arm64 runner）的 `CLOCK_MONOTONIC` 分辨率约 **41.7 ns**
（24 MHz 时基）。`b75_fib_matrix` 这类负载**本体只有 300–400 ns**
（本机实测 qlmc 1365–1418 ns、C 327–400 ns，见 §3 之外的粗测），
当负载跑完的时刻与 `T0` 落在同一个 tick 上时，差值恰好是 **0**。

这不是被测程序写错，也不是协议违规 —— 重跑一次几乎必然拿到非零值。
但旧代码把它当成致命错误，**整格判 FAIL → 整个 bench job 红**：

    [FAILED] b75_fib_matrix: 2 successful implementations
      [FAILED] cpp: protocol: nanoseconds must be positive
    ##[error]Process completed with exit code 1.

注意失败的是 **cpp** 那一列 —— 与 quelmara 的代码生成、与本次任何改动都无关。

## 改动

| 位置 | 改动 |
|---|---|
| `BenchmarkError` | 新增 `transient` 参数（默认 `False`）。真协议错误（缺 `T`、校验和空、行数不对）**保持** `transient=False` |
| `parse_out()` | `ns <= 0` 改抛 `transient=True`，注释写明是时钟分辨率不是协议错 |
| `measure()` | 单轮内对 `transient` 错误最多重跑 `TRANSIENT_RETRIES`(=3) 次；重跑次数记在 `record["retries"]`，JSON 里可见 |
| 校验和一致性 | 仍按原样严格比较 —— 重试只针对"测出 0"，不放松任何正确性判据 |

**为什么是 3 次**：41.7 ns 量化误差下，一次非零命中概率已经很高；
3 次足以穿过，又不会让一个真·零负载把 CI 卡住（永远 0 时第 4 次仍 FAIL）。

## 验证

| 项 | 结果 |
|---|---|
| 模拟"首轮 0 → 次轮正常" | `status=ok, ns=12345, retries=1` |
| 模拟"永远 0" | `status=failed, retries=3`（**不无限循环**） |
| 模拟"缺校验和" | `status=failed`，**不重试**（真协议错保持严格） |
| `python -m unittest tests/test_speed_run.py` | **Ran 25 tests … OK** |
| 三套文档/命名/原创性门禁 | 全 PASS |

## 已知边界

- 这是**测量层**修复，不改任何基准数字，也不改编译器产物。
- 真正"负载太短、时钟量不准"的项（`b75_fib_matrix`、`b73_graph_bfs` 等
  本机 <1 µs 的）在多轮取最小值下仍会偏向 0 方向 —— 但那是**测量精度**
  问题，口径见 `RESULTS.md` 的"跨 run 绝对值不可比"说明，本版不扩大范围。
