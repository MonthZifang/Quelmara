# 性能冲刺存档（原仓库根 `OPTIMIZATION_SPRINT.md`）

> **状态：已废止的历史文档，仅作追溯。** 原文件位于仓库根目录，违反了
> [`00-convention.md`](../00-convention.md) §1「禁止在 `docs/` 之外新建 `.md`」，
> 且内容停在 v4.85.0，与当前版本严重脱节。v4.144 起迁到本目录并加注勘误。
>
> 当前性能口径一律看 [`06-status.md`](../06-status.md)；优化路线看
> [`PERF-ROADMAP.md`](PERF-ROADMAP.md)。

## 原文的关键断言 vs 实际

| 原文断言（2026-11-09） | 实际状态（v4.144 复核） |
|---|---|
| 版本 4.85.0，"1/99 iterations"，目标 5.0.0 | 当前 4.144.0；5.0.0 里程碑未启动 |
| "Auto-Vectorizer v1 已完成、已推送、CI 待验证" | **未接入流水线**。`qlm_opt.py` 的 `opt_vectorize` / `run_vectorization_pass` 只被定义、从未被 `run_pipeline` / `opt_all` 调用，函数体全是 `pass` —— **死代码**。`SIMD_OPS` 常量仍在（供 `_opt_pure` 判定），但没有任何循环被向量化 |
| 预期 `b1_int` 4.28× → ~1.5× | 未发生。向量化器从未运行 |
| 以 `bench/speed/RESULTS.md` 本机数字为准 | 早已改为 **CI 权威**（见 `bench/speed/RESULTS.md` 顶部警示与 `06-status.md` §7） |

## 为什么会这样

v4.85 那一轮把「IR 操作码登记 + 模式匹配骨架」当成了「向量化器完成」，
登记表与 `_opt_pure` 白名单是真的（这些还在用），但**变换逻辑留空**，
也从未挂进 `run_pipeline`。后续 v4.126–v4.144 的实测普查（`PERF-ROADMAP.md`）
反复确认：发射器层的低垂果实已采完，剩下的都是结构工程
（vec 双重访存 / 寄存器饥饿 / 调用 ABI / 真向量化）。

**教训**：登记一个 pass 的名字与把它接进流水线是两件事。门禁只跑
「有没有崩」，「有没有生效」需要像 `_tri("opt: ...")` 那样在流水线里打点
才能发现 —— 那个打点后来才加。
