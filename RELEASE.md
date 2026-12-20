# v5.69.0 交付总览 —— 8 条真缺陷 + 自动向量化 v9（步长归约）

> 日期：2026-12-20　基线：v5.68.0 → 本版 `VERSION` = **5.69.0**

## 这一版做了什么

1. **修 8 条真缺陷**（其中 3 条是崩溃 / 静默错值 / 拒绝服务级）：
   `INT64_MIN / -1` 三端分叉（x86 SIGFPE / wine 调试器 / A64 静默回绕）、
   门禁超时判据是死代码（超时被当成算错或骗成假绿）、`@ffi -> bool` 高位不零扩展、
   源文件 UTF-8 BOM 两侧分叉、左散括号诊断点位、`--slot-limit 512` 全坏、
   长常量链编译时间指数爆炸、台账门禁红。
2. **自动向量化 v9**：新增 `OP_AVXST`（步长归约 `acc += v.get(k*2)`），
   独立 opcode / matcher / 守卫 / 发射器，既有 AVXW 族一行未改；向量段 **2.67×**。
3. **两条常备自检**：`check_sp_timeout.py`（超时判据）与 9 形状护栏块
   `auto_vec_break`，防止「超时当成错值」「向量段重放标量尾」两类再回潮。
4. **证伪一条伪缺陷**（`CALLARG-VERIFY.md`），避免把错误归因写进发布说明。
5. **性能本轮无收益**：7 条优化路径全部被自己的数字否否决，机制级归因入库
   （`PERF-R3-OPTIMIZE.md`），下一轮前置条件已明确。

## 关键数字

| 项 | 值 |
|---|---|
| 自举 | m2 == m3 == m4 = `9152b61c`（2,023,424 B，q1≠q2 是自举链的既有一跳） |
| gate_all（24+1 项） | **25 PASS / 0 FAIL / 0 SKIP** |
| qlmc_test / elf_diff | **904/0**、**352/4/0（356/356）** |
| A64 12 级 / 执行级 sweep | **12 PASS / 0 FAIL**、477 例 **DIFF=0** |
| Windows 套件（PE + wine） | **341 PASS / 0 FAIL / 17 SKIP** |
| 性能回归门禁 | **PASS**：真实回归 0、存疑 0、改善 4、体积 −0.02% |
| 自动向量化 v9 | 专项 18 PASS / 0 FAIL / 2 SKIP；向量段 2.71× |

## 门禁与证据


## 门禁与证据（摘要，详见 `docs/versions/v5.69.0/CHANGELOG.md` §四）

- `gate_all`：**25 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 11 / feat 6）。
- 三端 `three_end_gate --full`：a64 12/12、win 341/0/17、elf_diff PASS、
  sweep DIFF=0、bootstrap PASS、qlmc_test PASS；gfx 25/0/1。
- 自举：**q1 == q2 == q3 = `fcd729bc`**；`build/qlmc.exe` 由 stage-0 冷编
  （`8918ad1d`，重跑产物 md5 不变）。两者不同属正常（见 CHANGELOG §4.4，
  本版同时修掉了 `three_end_gate` 把「q1==发布编译器」混进不动点判据的门禁缺陷）。
- 性能回归门禁：**PASS**，真实回归 0、存疑 0、改善 4、体积 −0.02%。
- `check_cases --strict --max-gap 108`：**RATCHET PASS，基线未动**。


## 已知问题

见 `docs/versions/v5.69.0/CHANGELOG.md` §六（长常量链指数求解、帧槽存取未收敛、
`vec.new(负数)` 契约、b89/b88 递归差距）。
