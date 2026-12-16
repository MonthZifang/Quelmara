# STORE-DIRECT-REPORT —— v5.60：64 位 store「值直出」（task-74）

> 目标锚：`goal-418dd742`（性能追平 C）。
> 来源：`docs/reports/PERF-RESIDUAL-AUDIT.md` §4.2（b68 push 段「汇合点 store 前多一次 mov」）
> 与 §5.1（b28 内层「store 前多一次 `mov`」）—— 本次把这条共性问题在发射器里修掉。
>
> - 基线：`master` `d916d88`（编译器 `build/qlmc.exe` md5 `63d7e32f…`，保留副本
>   `/root/Quelmara/wt-calls2/build/qlmc.exe`）
> - 分支：`storedirect`（工作树 `/root/Quelmara/wt-storedirect`）
> - 关键提交：`d6c01a6`（发射器 + 夹具 + 台账）、`e50b212`（合入 master `845100c`）、
>   `73085dc`（生成物重生成）
> - 合并点：master 编译器源码 = `845100c`（主树 HEAD `23bad5c` 只多文档重生成）
> - 本文所有数字都是本机实测；测量时共享机 loadavg 6–8.3（多任务并发），
>   墙钟小差异必须按 §5 的噪声口径读，**指令数是确定量**。

## 0. 结论（先看这里）

**做了什么**：`_emit_ir_case_stored`（x86-64 发射器）对每条 64 位 `OP_STORED`/
`OP_STOREX` 都无条件 `_to_reg(RCX, 值)` —— 即使值已经在 `%r8`/`%r13` 之类
通用寄存器里，也要先发一条 `mov %rX,%rcx` 再存。本版在窄条件下直接从值所在
寄存器发 `mov [base(+idx*8+disp)], rX`，省掉这条 mov。

**收益（确定量：动态指令数）**：命中 loop 的指令数下降，最大到 −9.5%：

| 基准 | 指令数（基线 → 本版） | Δ |
|---|---:|---:|
| `b84_pair_swap` | 36,047,281 → 32,621,638 | **−9.50%** |
| `b18_insertion` | 17,557,102,385 → 15,961,534,993 | **−9.09%** |
| `b72_sort_insert` | 273,008,105 → 248,233,142 | **−9.07%** |
| `b28_matrix` | 368,212,729 → 341,261,852 | **−7.31%** |
| `b87_memcopy_big` | 429,534,695 → 397,846,367 | −7.38% |
| `b23_lcs` | 69,457,080 → 64,950,992 | **−6.48%** |
| `b82_array_fill` | 79,917,989 → 75,539,847 | −5.48% |
| `b68_bit_matrix` | 4,686,569 → 4,460,099 | −4.83% |
| `b48_sum_matrix` | 6,374,313 → 6,149,847 | −3.56% |
| `b52_io_scan` | 27,240,393 → 26,246,118 | −3.65% |
| `b76_io_line` | 35,991,479 → 34,919,418 | −2.98% |
| `b61_cache_scan` | 37,678,084 → 36,986,014 | −1.84% |
| 其余 18 项（b3/b77/b13/b35/b62/b65/b57/b81/b74/b78/b1/b11/b15/b26/b79/b5/b46/b9 等） | — | ±0.3% 内（计数噪声） |

**墙钟（pinned 单核、min-of-N）**：指令密集的两项提升明显，store 吞吐受限的项
只有 1–2%，µs 级项在噪声里：

| 基准 | 基线 (ns) | 本版 (ns) | 变化 | 样本 |
|---|---:|---:|---:|---:|
| `b72_sort_insert` | 25,734,693 | 21,522,024 | **−16.4%** | min-of-60 |
| `b18_insertion` | 1,631,166,769 | 1,400,560,891 | **−14.1%** | min-of-15 |
| `b82_array_fill` | 26,612,493 | 25,735,150 | −3.3% | min-of-40 |
| `b84_pair_swap` | 1,879,606 | 1,818,951 | −3.2% | min-of-15 |
| `b23_lcs` | 7,557,651 | 7,427,467 | −1.7% | min-of-60 |
| `b61_cache_scan` | 4,238,683 | 4,167,527 | −1.7% | min-of-60 |
| `b28_matrix` | 37,281,964 | 37,651,168 | +1.0% | min-of-60 |
| `b76_io_line` | 2,643,783 | 2,629,386 | −0.5% | min-of-60 |
| `b68_bit_matrix` | 691,165 | 687,916 | −0.5% | min-of-60 |
| `b52_io_scan` | 641,688 | 640,439 | −0.2% | min-of-60 |
| `b48_sum_matrix` | 104,360 | 111,701 | +7.0%（µs 级，见 §5.1 矛盾读数） | min-of-60 |

**判据达成情况（诚实）**：

1. **`b23` ≥4% 的判据未达成**：实测 −1.7%（指令 −6.5%）。根因见 §6：
   b23 的 DP 内层每格 2 次 load + 2 次 store，store 端口（1/cycle）是瓶颈，
   少一条前端 mov 只吃到约 2%；**不是** 优化无效，而是这项基准不按指令数缩放。
2. 真正的收益在**指令受限**的插入排序家族：`b72`（Top-15 第 8，1.48×）
   −16.4%、`b18`（Top-15 第 11，1.43×）−14.1% —— 两项都进了本版候选收益。
3. 其余判据（非回归、A64 不变、语义不变、冷编不动点、门禁）全部满足，见 §4/§5。

**建议**：**可合入**。理由：语义完全不变（只省一条 mov；字节 store/帧槽基址/f64
全部走原路径），4 类门禁全绿，收益集中在两个 Top-15 项；风险是产物字节大面积
变化（每个 64 位 store 少一条 mov）与对齐敏感性（§5.3），合入后应让最终门禁
用 min-of-5 × 两趟复测 `b72`/`b18`/`b23` 三项。

## 1. 改动

`bootstrap/qlmc/qlmc.qma` 的 `_emit_ir_case_stored`（+30 行注释与分支，逻辑 8 行）：

```text
-    _to_reg(fc, RCX, ins.dst)          // 无条件把值搬进 RCX
+    let vloc = fc.vloc.get(ins.dst)
+    let mut vsrc = RCX
+    if isbyte == 0 && aloc > 0 && vloc > 0 && vloc < XLOC {
+        let vr = vloc - 1
+        if vr != base { vsrc = vr }     // 值已在通用寄存器 → 直接当 store 源
+    }
+    if vsrc == RCX { _to_reg(fc, RCX, ins.dst) }
```

四处发射（STORED/STOREX × 字节/64 位）里 64 位两处的 reg 域由 `RCX` 换成 `vsrc`；
`_rex_full` 的 REX.R 与 `_modrm_*` 的 reg 域本来就接受任意 GPR。

**为什么窄**（失败方向安全，不满足就原路）：

- **字节 store**（`STORE8D/STORE8X`）保持 RCX：8 位 reg 域不带 REX 时编码 4..7
  是 `AH/CH/DH/BH` 而不是 `SPL/BPL/SIL/DIL`，换寄存器风险高；
- **基址从帧槽装入 RAX** 的路径保持 RCX：那条路径先写 RAX，不在这里赌分配器；
- **f64**（`vloc >= XLOC`，值在 XMM）保持 `_to_reg` 的 `movq` 路径；
- `vsrc` 与 base 同寄存器时回退（理论上不会发生：可分配池 `RBX/RSI/RDI/R8-R15`
  不含 RAX/RCX/RDX，且两个活跃 vreg 不会同址）。

**不改**：寄存器分配、IR、A64 后端（`_emit_ir_a64_*` 是另一条路径）。

## 2. 逐指令前后（反汇编证据）

### 2.1 `b23_lcs` 内层（`--no-bounds-check`，`objdump -D -b binary`）

```text
基线（if 臂）：                                  本版：
  lea    -0x1(%rbx),%r8                          lea    -0x1(%rbx),%r8
  mov    0x0(%r15,%r8,8),%r8                     mov    0x0(%r15,%r8,8),%r8
  add    $0x1,%r8                                add    $0x1,%r8
  mov    %r8,%rcx              ← 省掉           mov    %r8,0x0(%r13,%rbx,8)
  mov    %rcx,0x0(%r13,%rbx,8)
基线（else 臂）：                                本版：
  ... cmovg %rax,%r8                             ... cmovg %rax,%r8
  mov    %r8,%rcx              ← 省掉           mov    %r8,0x0(%r13,%rbx,8)
  mov    %rcx,0x0(%r13,%rbx,8)
```

行拷贝循环同样 `mov %r8,%rcx; mov %rcx,...` → `mov %r8,...`（每行 1 条 × 1500 行）。

### 2.2 `b72_sort_insert`（插入排序内层移动）

```text
基线： mov -0x??(%rbp),%r8 ; mov %r8,%rcx ; mov %rcx,(%r15,%rbx,8)
本版： mov -0x??(%rbp),%r8 ; mov %r8,(%r15,%rbx,8)
```

`b18_insertion` 同形（worse-case 移动最多，故收益最大 −14.1%）。

### 2.3 `b68_bit_matrix` 的 vec.push 汇合点

```text
基线： add $0x1,%r8 ; mov %r8,%rcx ; mov %rcx,0x8(%rbx)
本版： add $0x1,%r8 ; mov %r8,0x8(%rbx)
```

（push 的容量检查/cold 路径未动；`PERF-RESIDUAL-AUDIT` §4.2 的第 2 项
「`255-r` 外提」与第 3 项「值 spill 合并」仍属 07-gaps 观察项。）

## 3. 夹具

`tests/store_direct.qma`（新，注册进 `tests/qlmc_test.py` CASES）：

- 算术值直接 store、load 拷贝、`if/else` 两臂（b23 同形）、调用结果、
  定长数组下标写、`mem_store8` 字节 store（必须仍走 RCX 路径）、INT64 边界/负数；
- 每段与**独立算出的参照值**对比，末尾打印 `bad=<n>`；两侧 `bad=0`；
- CASES 判据是 stage-0 与 qlmc 各编一次、stdout + rc 逐字节相同（产物字节会
  变，只能比行为）。

## 4. 正确性证据（全部本机实跑）

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py`（基线+本改动，编译器 md5 `2dfc70d2`） | **742 通过 / 0 失败** |
| `tests/elf_diff.py`（同上） | **298/298**：294 逐字节一致 / 4 跳过 / 0 已知红 / 0 失败 |
| `tests/qlmc_test.py`（合入 master `845100c` 后，编译器 md5 `276b6636`） | **746 通过 / 0 失败** |
| `tests/elf_diff.py`（合入后，同上编译器） | **300/300**：296 逐字节一致 / 4 跳过 / 0 已知红 / 0 失败（含新夹具 `store_direct`） |
| `tools/dev/check_bad.py` | **107/107** 两侧按预期编不过（41 条两侧正文逐字相同） |
| `tools/dev/check_cases.py --strict --max-gap 108` | 棘轮通过：104 个已知缺口 ≤ 108（新增 `store_direct` 不增缺口） |
| `tests/auto_vec_test.py` | 78 通过 / 0 失败 / 3 跳过（含 `--check-opt` 三形状） |
| `tests/auto_vec_dot_test.py` | 14 通过 / 0 失败 / 1 跳过 |
| `check_frame_slots.py` / `check_docs.py` / `check_static_words.py` | 通过（不涉及帧槽/文档数字） |
| A64 产物逐字节 A/B（`tests/*.qma` 可编的 152 项） | **152 同 / 0 异**（A64 后端一行未动） |
| A64 产物逐字节 A/B（合入 master 后 vs master 编译器，154 项） | **154 同 / 0 异** |
| ELF 产物 A/B（217 项可编） | 84 同 / 133 异（预期：每个 64 位 store 少一条 mov）；**0 个只在新版编不过** |
| PE 产物 A/B（224 项可编） | 83 同 / 141 异（同上）；**0 个只在新版编不过** |
| 冷编不动点（基线源码+本改动） | `q2 == q3`（md5 `2dfc70d2…`） |
| 冷编不动点（合入 master `845100c` 后） | `qb == qc`（md5 `276b6636…`；`qa` 由 master 编译器 `1c2dfc36` 产出，按定义不必等于 qb） |
| 合入后生成物门禁 | `backlog_gen.py --check` 通过、`check_status_doc.py --run-fast` 通过（真漂移档）、`check_docs.py` 通过 |
| 合入后台账门禁（合并树） | `check_cases.py --strict --max-gap 108` 104≤108、`backlog_status.py` 309 条全成立、`check_names.py`、`check_std_import.py` 均通过 |

> ELF/PE 的 133/141 个字节差异全部来自「store 前少一条 mov」；行为一致性由
> `qlmc_test`（742 例 PE）与 `elf_diff`（298 例 ELF vs PE）覆盖，另有
> `store_direct.qma` 的逐段参照值钉。

## 5. 性能测量与噪声

### 5.1 口径

- **指令数**：`perf stat -e instructions`，同一二进制重复两次差 <0.2%
  （`b82` 例外：vec 初始化使总数在 79.9–81.1M 间波动 ±1.4%，故按中值读）；
  这是唯一可归因的量。
- **墙钟**：基准自报的进程内 `now_ns()` 差值；`taskset -c 3` 固定单核、
  基线/新版交替跑、取 min-of-15/40/60；测量期间 loadavg 6.0–8.3（其它任务
  同时在编译/跑门禁）。
- 另跑了一遍 `tools/dev/perf_vs_c.py --passes 2 --reps 5` 的官方口径 A/B
  （9 项）：`b23` 2.11×→2.02×、`b28` 1.47→1.41、`b72` 1.48→**1.22**、
  `b84` 1.11→1.06、`b61` 2.09→1.78、`b48` 1.61→1.43，而 `b76` 1.36→1.45、
  `b68` 1.53→1.61、`b52` 1.08→1.16 —— 后三项与 pinned min-of-60 的读数
  （−0.5%/−0.5%/−0.2%）方向相反，说明**该口径在 loadavg 8 的共享机上对
  ±5% 级效应不可判定**；只有 `b72`（两种口径都 −14~−16%）可当结论。
- 反面例子（强调噪声）：`b48_sum_matrix`（104 µs）在三次独立测量里分别是
  −20.6%（官方口径）、+6.2%（min-of-36）、+7.0%（min-of-60）；`b61_cache_scan`
  一次 +21.4%、一次 −1.7%。微秒级项的比值不用于下结论。

### 5.2 结论

- **指令受限的循环**（插入排序移动、成对交换、数组填充）拿到接近指令下降
  比例的墙钟收益：`b72` −16.4%、`b18` −14.1%、`b84` −3.2%、`b82` −3.3%。
- **store 端口受限的循环**（b23 DP：每格 2 load + 2 store）只有 −1.7%；
  这是 `b23` 判据（≥4%）未达成的直接原因，不是实现缺陷。
- 其余项指令数 ±0.3%，墙钟在噪声内，**没有可复现的退化**。

### 5.3 风险：产物字节与对齐敏感性

- 本改动让**几乎所有含 64 位 store 的函数**少一条 mov，产物字节大面积变化；
  `b23`/`b72` 等热循环若正好跨 16 字节边界，可能按 leav2（task-68）遇到过的
  对齐效应出现 ±2–3% 漂移。本版没有引入任何对齐/填充指令，只是缩短了代码。
- 若最终门禁发现某一项异常退化，回退成本极低（单函数 8 行，`git revert`
  单提交），且不影响 A64/字节 store/f64 路径。

## 6. 根因说明：为什么 `b23` 只拿到 1.7%

- `b23` 内层（else 臂）在去掉 mov 后仍有 2 次 `mov` 加载（prev[c-1]、cur[c-1]）
  + 2 次 spill + 2 次 reload + 1 store；每格总访存 **4 load + 1 store**，
  存储端口每周期 1 次，2.25M 格 ≈ 2.25M 周期硬下限 ≈ 0.75 ms +
  前端/分支成本。少 1 条前端 mov 对总时间的弹性很小（−1.7% 与 insn −6.5%
  的比例 ≈ 0.26，符合 store 受限特征）。
- 真正能再把 b23 拉下来的是 `PERF-RESIDUAL-AUDIT` §7 里未做的两件：
  (a) 行拷贝循环识别成 `memmove`（gcc 做了，b23 的拷贝循环占一半 store）；
  (b) `% 常量` 的强度削减/归纳变量化（gcc 把 `(c*11+5)%4` 变成 `xor+and`）。
  两件都是 M 级，不在本任务范围。

## 7. 覆盖与未覆盖

**覆盖**：`mem_store64`/数组与 vec 下标的 64 位 store（`OP_STORED`/`OP_STOREX`），
基址在寄存器、值在通用寄存器（变量、临时值、调用结果、比较/算术结果）。

**未覆盖**（保持原路径）：
- 字节 store（`mem_store8`、`u8` 窄元素）；
- 基址从帧槽装入 RAX 的 store；
- f64（XMM）store；
- store 的**增量折叠**（`add $1,len; mov len+1,[h+8]` → `addq $1,8(h)`）与
  内存目的 ALU（`add %rcx,(%rdx)`）—— 属 `PERF-RESIDUAL-AUDIT` §4.2 第 2/3 项
  与 §5.1 的 M 级寻址模式工程，留给后续版本/其它任务（task-71 addr-fold
  正在做地址折叠，二者不重叠）。

## 8. 复跑命令

```bash
# 0) 基线编译器（master d916d88 的官方产物，保留副本）
md5sum /root/Quelmara/wt-calls2/build/qlmc.exe     # 63d7e32f…
# 1) 构建本分支编译器（自举两代取不动点）
wine /root/Quelmara/Quelmara/build/qlmc.exe build bootstrap/qlmc/qlmc.qma \
     --target win -o /tmp/qa.exe
wine /tmp/qa.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/qb.exe
wine /tmp/qb.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/qc.exe
cmp /tmp/qb.exe /tmp/qc.exe                       # qb == qc
# 2) 门禁
python3 tests/qlmc_test.py --qlmc /tmp/qb.exe     # 742 通过 / 0 失败
python3 tests/elf_diff.py                         # 298/298
python3 tools/dev/check_bad.py --jobs 8           # 107/107
python3 tools/dev/check_cases.py --strict --max-gap 108
# 3) 结构性证据
wine /tmp/qb.exe build bench/speed/quelmara/b23_lcs.qma \
     --target elf --no-bounds-check -o /tmp/b23.elf
objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 /tmp/b23.elf | \
     grep -A3 'cmovg'
# 4) 性能（pinned 单核交替 min-of-N）
perf stat -e instructions /tmp/b23.elf
```

## 9. 提交与合并状态

- 分支 `storedirect`（基于 `d916d88`）：
  - `d6c01a6` 发射器改动 + `tests/store_direct.qma` + CASES + `docs/BACKLOG.md` 重生成；
  - `e50b212` 合入 master `845100c`（`bootstrap/qlmc/qlmc.qma` **自动合并无冲突**；
    生成物冲突取 master 侧后重生成）；
  - `73085dc` 合入后 `backlog_gen.py --write` + `gen_status_doc.py --run --tier fast`
    重生成（`docs/BACKLOG.md`、`docs/06-status.md`、`docs/status-results.json`）。
- 合入后编译器：`qb == qc`（md5 `276b6636…`，1,758,720 B）；
  生成物门禁 `backlog_gen --check` / `check_status_doc --run-fast` / `check_docs` 全部通过。
- 本报告提交在 `storedirect` 分支；主树未动。
- **合并点注意**：本分支合入的是 master `845100c`；之后主树又前进到
  `b7b0a40`（`fix(recinline): P0 RET0 回归`，与本改动正交、不碰
  `_emit_ir_case_stored`）。Lead 如果直接 merge 本分支，`b7b0a40` 及其后续
  会保留；若要求分支自身对齐最新 master，再 merge 一次 master 即可
  （`qlmc.qma` 预期仍无冲突，生成物按 §8 的生成器命令重跑）。

## 边界（诚实记录）

- 测量在共享开发机（loadavg 6–8.3）上完成，除 `b72`/`b18` 外的小差异都可能
  是噪声；最终门禁应在低负载时复测。
- 未做 A64/win 侧的独立性能测量（A64 产物逐字节不变，故无必要）。
- 未做全量 76 项指令数扫描（做了 30 项 + 全量 ELF/PE 字节 A/B）。
- `b23` 的验收判据（≥4%）未达成，如实记录；是否按此判据回退由 Lead 裁定。
