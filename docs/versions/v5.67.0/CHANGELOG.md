# v5.67.0 CHANGELOG —— 2^k 取模/整除就地写入 dst（divc-inplace）

> 日期：2026-12-19（UTC）　基线：v5.66.1 → 本版 `VERSION` = **5.67.0**

## 一、版本定位

v5.67.0 只有一条**窄口径**代码生成优化：2 的幂取模/整除（`%2^k` / `/2^k`）
不再经 `rax` 中转，直接写目标寄存器。它是从 scalar3 混合 WIP 里**单独提取并
独立验证**的补丁（其余 hunk 因自举崩溃全部丢弃）。

## 二、divc-inplace

- 旧形态：`mov rax, a; and rax, d-1; mov dst, rax`（整除同理 `shr rax, k`）。
- 新形态：dst 有寄存器位时 `mov dst, a; and dst, d-1`（同寄存器时连 mov 都省），
  整除 `shr dst, k`；dst 在帧槽时保持旧路径。
- 掩码口径：`and r64, imm8`（0x83 /4）会符号扩展 imm8 ⇒ `d-1 > 127` 走
  0x81 /4 + imm32；REX 按目标寄存器发（旧代码硬写 0x48 只在 dst<8 时成立）。
- 数字（divc-only，min-of-9，10 项）：几何 **−2.5%**，**无 >5% 回归**；
  b52 −9.3%、b65 −7.9%、b61 −3.9%、b48 −2.0%、b69 −2.0%。
- 自举：s1==s2==s3=`218ebf73`（1,974,784 B）。
- 报告：`docs/reports/DIVC-INPLACE-REPORT.md`。

## 三、门禁与三端

### 3.1 门禁（发布树 `701183ba`，编译器 `218ebf73`）

- `gate_all` **24/24 PASS / 0 FAIL / 0 SKIP**（exit 0，dirty 0，77m47s，
  `/tmp/gate_v670/summary.json`）：qlmc_test、elf_diff、bootstrap `q1==q2`、
  gfx、autovec/autovec_dot、ucore 全 PASS。
- 自举：**s1 == s2 == s3 == `218ebf73`**（1,974,784 B）。
- 轻门禁：check_docs / check_cases --strict --max-gap 108 / backlog_gen 全 PASS。

### 3.2 性能回归门禁（78 项 vs 冻结基线）

**PASS**（exit 0，`/tmp/perf_v670/summary.json`）：真实回归 0、改善 5、存疑 1、
体积回归 0、algorithmic 2。
- 改善：b68 −17.2%、b55 −13.5%、b61 −10.7%，另有 2 项 ≥10%；
- 体积 570,944 B（−0.03%），逐项超阈值 0；
- b3/b77 algorithmic 出判定（仅校验和/编译/退出码）。

### 3.3 三端

- **A64 12 级：12 PASS / 0 FAIL / 0 SKIP**（494.81 s，`/tmp/a64_v670.log`）。
- A64 执行级 sweep：**477 例无分叉**（SAME 296 / ENV_DIFF 2 / A64_REJECT 93 /
  SKIP_BOTH 81 / SKIP_TIMEOUT 5；DIFF=0，155.2 s）。



## 四、已知问题

1. b23 的 1.6× 差距仍在（disp8 子集实测 +10% 回归已证伪，scalar3 其余 hunk 崩溃已丢弃）。
2. b86 真优化、嵌套 struct、§7.74 剩余行仍在队列。
