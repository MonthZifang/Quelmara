# v5.66.0 交付总览 —— 类型别名补齐 + 性能门禁口径重锚（78 项）+ 测试链假红修复

> 日期：2026-12-18　基线：v5.65.3 → 本版 `VERSION` = **5.66.0**

## 这一版做了什么

三类"基础可信度"收口：**类型关键字自举一致性**（i64/byte/`-> void` 与 stage-0
对齐，u64/f32 明确诊断）、**性能回归门禁口径**（b3/b77 标 algorithmic 出 Q/C
判定、补两个非 fib 递归基准、冻结基线重锚 78 项）、**测试链假红**
（冷编 748.6 s > sp_run 默认 600 s，[9b] 误报）。

## 关键数字

| 项 | 值 |
|---|---|
| 类型别名夹具（五路） | 71 B stdout 逐字节相同（stage-0 PE/native、qlmc PE/ELF/A64） |
| 76 项 bench 产物 | ELF 76/76、PE 76/76 与基线逐字节相同 |
| perf 基线 | **78 项**重锚（b3/b77 algorithmic 出判定；新增 b88 树递归 / b89 二维递归） |
| perf_gate 验收 | **PASS**（ok 73 / improved 2 / suspect 1 / fail 0）；self-test 26/26 |
| 注入自检 | b88 劣化 6 次空转 → **FAIL 点名 b88**，退出码 1 |
| 冷编自建（[9b]） | **731.85 s**（rc=0）< 新上限 1800 s；旧默认 600 s 必假红 |
| 自举 | **q1==q2==q3==`6ede1055`**（1,966,592 B） |

## 三条线

1. **typealias**：`i64`/`byte`（参考实现里 byte 是 int 而非 u8）/`-> void`
   与 stage-0 对齐；`u64`/`f32` 不别名、给明确诊断并登记 07-gaps §7.74。
   报告 `TYPE-ALIAS-REPORT.md`。
2. **性能门禁重锚**：`ALGORITHMIC` 单源、perf_vs_c/perf_gate 双端排除、
   b88/b89 补位、78 项基线重冻、注入自检有效。报告 `PERF-BASELINE-V653.md`。
3. **task-42 假红修复**：`build_with` 显式 1800 s；判据不变、超时方向安全。
   报告 `QLMC-SELFBUILD-TIMEOUT-REPORT.md`。

## 门禁与证据

## 门禁与证据（发布树 `1bead42e`，编译器 `f2d0f524`）

- `gate_all` **24/24 PASS**（dirty 0，65m36s）：qlmc_test 889/0、elf_diff 351/4/0、
  bootstrap q1==q2==f2d0f524、gfx 25/0/1。
- `perf_gate`（78 项）**PASS**：真实回归 0、改善 4（b52 −19.5%、b68 −16.2%、
  b55 −13.7%、b69 −11.0%）、存疑 0；b3/b77 algorithmic 出判定。
- b68 push 分档：76 项产物 74/76 同基线（仅 b68/b73 变），b22 逐字节不变。
- A64 12 级 **12/12**（538 s）；执行级 sweep **477 例无分叉**。
- 证据：`V653-RELEASE-GATE.md`、`PERF-BASELINE-V653.md`、`MEMVEC3-PUSH-REPORT.md`、`QLMC-SELFBUILD-TIMEOUT-REPORT.md`。


## 已知问题

1. b3/b77 algorithmic，Q/C 不适用；递归开销由 b88/b89 度量。
2. b68 push 不增 vreg 版、b23 ≤1.40×、b86 真优化、嵌套 struct、§7.74 剩余行
   仍在队列（board task-34..40）。
3. A64 点积 NEON 分块仍无实测结论。
