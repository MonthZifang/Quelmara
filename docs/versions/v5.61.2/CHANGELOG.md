# v5.61.2 — 无载荷 enum 字面量载荷清零（差分模糊 v2 命中）

- 日期：2026-12-16
- 基线：v5.61.1

## 修复：`E_ENUMCTOR` 载荷字未清零 → 结构比较假阴性（P0 静默错值，三端一致）

- 症状：无载荷 enum 字面量当**值**用（比较操作数 / 实参 / `return`）时，qlmc 只写 tag，
  载荷字保留栈残值；enum 槽 16B，结构比较按整块 `memcmp`，帧槽不保证为零 →
  `x == Enum.Variant` 返回 **false**（ELF/PE/A64 一致，rc=0 无诊断）。
- 最小复现：先把栈帧烘脏（5 个带载荷字面量），再 `e = Sh.Dot; return e == Sh.Dot`
  → stage-0 `true`，qlmc 修前 ELF/PE/A64 全 `false`。
- 根因：两条枚举字面量降级路径里，`_lower_into_agg`（let/赋值）v5.61 已补清零，
  **`_lower_expr` 的 E_ENUMCTOR 漏了**（IR 只有 `STORE tag`，没有载荷清零）。
- 修法：`_lower_expr` 的 E_ENUMCTOR 补 `CONST 0 + ADDRF +8 + STORE`（失败方向只多
  两条 store）。新夹具 `tests/enum_literal_eq.qma`（9 条 assert）并登记 CASES。
- 证据：`docs/reports/OPT-DIFF-FUZZ-V2-REPORT.md`；同一 600 例语料修前 19/600 semantic（全部
 含 aggenum）、修后 0/600；三格 ELF 600/0、PE 300/0、A64 100/0。
- 产物：76 项 bench ELF 产物 **76/76 相同**（性能结论可沿用）；431 夹具仅 7 项变化
  （全部 enum 字面量形状，运行输出逐字节相同）。

## 工具：差分模糊 v2

`tools/dev/opt_diff_fuzz.py` 增 4 个形状：`f64arith`、`f64loop`（XMM 分配/clobber）、
`aggstruct`、`aggenum`；返回类型扩到 f64；同 seed 跨进程逐字节可复现。

## 门禁

自举 s2==s3==`de7f3631`；`qlmc_test` 781 通过 / 0 失败；`elf_diff` 308 通过 /
4 跳过 / 0 失败；check_docs/check_bad/check_cases/check_frame_slots 全 PASS。
