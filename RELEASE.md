# v5.60 交付总览 —— 性能第三版：自递归内联 / 条件存储 / store 直出 / 寻址折叠

> 日期：2026-12-15　基线：v5.59.0 → 本版 `VERSION` = **5.60.0**

## 一、这一版拿到的性能（同机 ELF，min-of-5，相对 v5.59 发布编译器）

| 基准 | 改前（v5.59） | 本版 | 变化 | 对 C |
|---|---|---|---|---|
| b81_bit_reverse | 43.9 ms | **30.8** | −29% | 1.09~1.12× |
| b77_rec_fib | 0.70 | **0.54** | −23% | ~2.4× |
| b3_recursion | 7.63 | **5.95** | −22% | ~2.4× |
| b59_mat_vec | 0.22 | **0.18** | −19% | ~1.2× |
| b23_lcs | 8.05 | **6.8** | −15% | ~2.0× |
| b72_sort_insert | 25.7 | **21.5** | −15% | 1.24× |
| b18_insertion | 1.63 s | **1.40 s** | −13% | 1.27× |
| b28_matrix | 38.0 | **33.8** | −11% | 1.29× |
| b65_random_walk | 7.8 | **6.7** | −9% | 1.4× |
| b3（复测） | — | 6.3 | — | 2.4× |

全量对照（v560gate，76 项交替 4 趟）：**16 项确认提速、74 项无 >5% 回归**；
两条确认回归中 **b58（+6×）已由 recfix 修复**（0.89ms = 0.73× C），
**b66（+7~13%）仍未修**（task-83）。

## 二、新增能力

- **自递归单层内联（M20）**：fib 同形两处自调用各展一层；`--no-rec-inline`。
- **条件存储选择**：`if a cmp b {store a} else {store b}`（同 base/off）→
  cmov + 单 store；整块 `{let a..; let b..; if..}` 形态避免帧槽往返。
- **64 位 store 值直出**：值在 GPR 时不再强制 `mov rcx`。
- **内层寻址折叠**：`imul d,[ea]`、`add [ea],x`、R12 可作 SIB index。
- **shift→op copy coalescing**：`t=v<<1` + 后继 op → 原地 `add R,R`。
- **LEA 强度削减 v2**：常量左置交换 + `add/sub imm→lea`。

## 三、P0 修复（v5.60 集成期引入，均已收口）

1. 条件存储首版 `<`/`>=` 方向错（静默错值）→ 一行修法 + 4 条回归。
2. recinline RET0 隐式零返回不再被误报缺 return。
3. recinline 破坏尾部自递归→循环改写（deep 1e6 爆栈）→ 加 `_tail_body` +
   单自调用 guard；`test_qlmc_tail` 全 PASS，b58 恢复。

## 四、门禁（发布 HEAD，编译器 `3d4f1fba…`）

`gate_all` 18 项 **17 PASS + 1 环境假红**（std_elf_lib 里 std/serialize 并发
超时；单跑 65/65 PASS）= 实际全绿；`qlmc_test` **754/0**；`elf_diff`
**297 通过 / 4 跳过 / 0 失败**；`gfx_test` **25/0/1**；自举不动点
build==s2==s3；A64 聚合 A/B **252/252 逐字节相同、0 变化**；aux 10/10。

## 五、诚实边界

- b66_integrate +7~13%（task-83 未修）；b3/b77 仍需二层递归内联（L 级）；
  b23 ~2×（store 端口）；b13 1.4×；b28 1.29×（剩余 3 条为循环级基址强度削减）。
- vec push 快路径实测 −0.8%，判定不值得做，已从 backlog 划掉。
- 自动向量化仍只覆盖整数归约/点积/vec[int]；A64/NEON、f64、AVX2 未做。

详见 `docs/versions/v5.60/CHANGELOG.md`、`PERF-V560-GATE.md`、
`V560-MERGE-VERIFY.md`、`POST-MERGE-EVIDENCE.md`、`THREE-END-GATE.md`、
`MASTER-HEAD-VERIFY.md`、`PERF-V560-RECFIX-VERIFY.md`、`FINAL-GATE.md` 附录 E。
