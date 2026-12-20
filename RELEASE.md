# v5.71.0 交付总览 —— cstr_read 落地 + 裸 {} 诊断 + b37 三道闸门定位

> 日期：2026-12-20　基线：v5.70.0 → 本版 `VERSION` = **5.71.0**

## 这一版做了什么

1. **修 2 条真缺陷**：`cstr_read(p)` 是文档公开承诺却 qlmc 缺失的内建（qlmc rc=2
   `未定义函数`、stage-0 rc=0 的两侧分叉）→ 用**零新 opcode / 零新运行库 / 零新 static_word 槽**
   的纯既有 IR 实现，三端逐字节一致；裸 `{}` 语句块两侧不同文 → 两侧同文同行号诊断。
2. **新增常备盘点门禁** `check_parse_diag_prefix.py`：发现 `check_bad` 的前缀归一化
   使 77 处 `_fail` 诊断**永远进不了两侧同文判定**，一整类语言检查漏出门禁覆盖。
3. **b37 性能瓶颈重定**：证伪 R5 的两处归因，定位到**三道可量化闸门**
   （`OP_MEMCPYN` 被当调用 / `memsafe` 别名拒绝（正确）/ `base_ok` 的 `q>d` 误杀），
   并给出全语料分布（循环内 LOADD 14863 条 / 被 callish 否决的循环 3754 个）。
4. **性能收益：0**（按纪律先统计、为 0 就停手，不写 pass）。

## 关键数字

| 项 | 值 |
|---|---|
| 自举 | **s1 == s2 == s3 = `79e867f8`**（2,051,072 B） |
| qlmc_test | **934 / 0** |
| gate_all | **24 PASS / 1 FAIL**（唯一 FAIL 为并发计时假红，独立复跑 4 次全 PASS） |
| A64 12 级 / sweep | **12 PASS / 0 FAIL**、**DIFF=0** |
| 性能回归门禁 | **PASS**（真实回归 0、存疑 1，中位 1.044×/几何 1.040×） |
| check_cases | RATCHET PASS（108 未动） |

## 门禁与证据

见 `docs/versions/v5.71.0/CHANGELOG.md` §五。

## 已知问题

见 `docs/versions/v5.71.0/CHANGELOG.md` §六（b37 三道闸门、`--trace` 未能复现、
`cstr_read` 上界差异、D6 方案-only、77 处 `_fail` 待批量改）。
