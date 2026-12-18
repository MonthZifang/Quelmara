# QLMC-SELFBUILD-TIMEOUT —— 测试链假红：sp_run 默认 600 s < 冷编实测 748.6 s（task-42）

> 日期：2026-12-18　归属：v5.66　证据：`/tmp/t42/cold.log`、`/tmp/v653gate/win/`

## 1. 现象

v5.65.3 的 win 全量套件唯一失败为 `[9b]`：
`sp_run: TIMEOUT after 600s`，发生在 stage-0 自建 stage-1
（`tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win`）——
`tests/qlmc_test.py::build_with()` 调 `sp_run.run()` **未显式给 timeout**，
继承 `QLMC_SP_TIMEOUT` 默认 **600 s**。

## 2. 根因（实测，非推测）

| 场景 | 耗时 | 产物 |
|---|---:|---|
| 冷缓存（新 worktree / 无 `.qlmcache`） | **748.57 s**（v5.65.3 实测，rc=0） | md5 `f41bc59b…` |
| 热缓存命中 | 0.22 s | 同 md5 |

600 s < 748.6 s ⇒ 任何缓存未命中的新 worktree 都必然假红；V651 `[9b]` 能
PASS 只是因为当时 `.qlmcache` 已热。**判据/产品无问题，是测试链超时阈值不足。**

## 3. 修法

`tests/qlmc_test.py::build_with()` 显式 `timeout=1800`（与
`tests/run_win_tests.py` 对 `bootstrap_test --strict` 的 1800 s 同口径），
超时由 `sp_run` 收敛为 rc=124，并在 `build_with` 里显式报
「构建超时（1800 s 上限，已杀进程组）」。**不改任何判据/用例/输出格式。**

## 4. 冷缓存自检（修后）

- 命令：`QLM_CACHE_DIR=/tmp/t42/cache python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/t42/qlmc.exe`
- 结果：**rc=0，elapsed=731.85 s**（≈12m12s），产物 13,349,888 B，md5 `b6b86282…`
  （冷缓存强制重编：`重编 731584 ms（无条目）`）。
- 与修前对照：旧默认 600 s < 731.9 s ⇒ 冷缓存下 `build_with` 必假红；
  修后显式 1800 s（≈2.5× 余量）⇒ 正常通过。


## 5. 同类调用点（本轮只修本项）

`tests/qlmc_test.py` 中其余 `sp_run.run` 调用均为单夹具编译（亚秒级），
默认 600 s 足够；`build_with` 是唯一「整编译器冷编」入口。`run_win_tests` /
`bootstrap_test` 的 1800 s 已由 task-23/spguard2 加固。

## 6. 结论

修复后 `[9b]` 在冷缓存下也能在 1800 s 内完成；判据不变、超时方向安全
（超时仍失败，不假绿）。
