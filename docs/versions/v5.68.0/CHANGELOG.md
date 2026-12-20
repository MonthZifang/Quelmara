# v5.68.0 CHANGELOG —— var→temp 安全落地（idx_disp 位移修复 + 分配器补 pin）

> 日期：2026-12-20（UTC）　基线：v5.67.0 → 本版 `VERSION` = **5.68.0**

## 一、版本定位

v5.68.0 把 scalar3 里唯一有真实收益的一族优化**修好并安全落地**：
变量→临时值提升（var→temp）、索引位移折叠（idx_disp）、链原地化
（chain_into_var）。此前的混合 WIP 因两个真缺陷导致自举失败/26 条夹具错值，
本版先修缺陷、再用严格闸门收口。

## 二、两个真缺陷与修法

1. **idx_disp 的位移没有真的进编码**：`idx = x ± K` 折进访存位移后，6 个 SIB
   索引发射点把 disp32 硬编码成 0（位移写进 `imm` 却被丢弃）。`t80_md5` 的
   `md5_load_block` 每个字节错位 → `assert failed: empty`；t71_rsa 同病。
   修法：这 6 个发射点按 `imm` 发 disp；同时补 `_imul_rmx`/`_alu_memx` 的 disp
   参数与 `_af_load_kind` 的 load/store 位移相等判据（防 AF 融合吞位移）。
   master 的 IR 里这些 `imm` 恒 0 ⇒ 对未命中 idx_disp 的程序产物**逐字节不变**。
2. **`_opt` 后期新 pin 的 vreg 永远没有位置**：`_alloc` 只给 `vpin==0` 的未定位
   vreg 找位置。新增 `_alloc_late_pins`：入口按 `_new_var_pre` 同一套规则补位置
   （标量→空变量寄存器/帧槽、f64→XMM6-15/帧槽、聚合→连续槽）；变量寄存器是
   callee-saved，`_emit_fn` 从 vloc 推保存列表 ⇒ 序言保存自动成立。

## 三、闸门（保守化，宁可不提升）

- 保留「`crl` 之外出现 `a`/`dst == v` 即放弃」的保守闸；
- 新增**访存类定义禁止提升**（LOAD/LOADD/LOADX/LOAD8*）；
- 被放弃的提升点保持原样 ⇒ 失败方向安全（产物不变）。

## 四、数字（allocfix 分支实测）

| 项 | 结果 |
|---|---|
| 自举 | qlmc == s1 == s2 == s3 = `cd629bb0`（1,996,800 B） |
| t80_md5 / t71_rsa | PE+ELF stdout 与 master 逐字节一致 |
| 26 条 VARTEMP-FAILURES 夹具 | 26/26（PE）+ 26/26（ELF） |
| qlmc_test | **889 / 0** |
| elf_diff | **355/355**（351 PASS / 4 SKIP） |
| A/B（10 项，reps=9） | 几何 **0.9851**；**b23 0.913（−8.7%）**、b68 0.939；无 >5% 回退 |
| b23 vs C | **1.431×**（同轮 master ≈1.57×） |

## 五、门禁与三端

<!-- GATE_SECTION -->

## 六、已知问题

1. b23 距 ≤1.25× 仍有差距，剩余在内层指令选择（`and` 就地、divc 复用、CMOV 形态），不在本族 pass。
2. 「a 槽读的 lift」根因未完全定位（已排除 rename/idx_disp/调用覆盖/读点表漏项），
   报告 `ALLOC-INFRA-REPORT.md` §7 有下一步建议（t63_inflate 函数级阈值二分）。
