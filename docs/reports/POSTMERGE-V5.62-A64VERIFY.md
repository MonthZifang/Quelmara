# POSTMERGE-V5.62-A64VERIFY —— v5.62 合入态独立复核（A64/NEON 执行级 + AVXM 审计）

> 任务：`task-126`（owner helper-goal-418dd742-72）
> 锚：`goal-418dd742`「三端完整测试」+「所有改动合入 master 并通过门禁」+「架构自动向量化」
> 工作树：`/root/Quelmara/wt-postvec`（分支 `postvec`，**pinned `204929bb`**）
> 复核对象：master 连续合入 `recinline2`（0f651a78）、`a64net`（ff19bab6）、`autovec4`（204929bb）、
> `avxcopy`（3236846b）后的编译器源码。
> 冻结编译器：主树 `build/qlmc.exe` md5 **`6d95aa632e6b0169b4663cfa474eae6f`**
> （sha256 `b7e6813fa1174b6130afcc90…`，1,812,480 B，06:32 构建；即 Lead 在 `212bd3b9` 提交的
> 合入态官方编译器）。基线（pre-v5.62，含 AVXV/AVXW/AVXD 不含 A64 NEON/AVXM）= `0a3e920a264520083c174bac3a8f9b7f`
> （`wt-avxcopy/build/qlmc_base.exe`，1,785,344 B）；分支 autovec4 官方编译器 = `cac65d52…`。
> 环境：Linux x86_64 / wine-10.0 / qemu-aarch64 / Python 3.14.4；共享机 loadavg ≈ 6–9
> （并发：memvec 构建、a64epoll qlmc_test、clone612b 自举等；本复核用已构建编译器，不做墙钟性能结论）。

## 0. 结论摘要

| # | 判据 | 实测 | 证据 |
|---|---|---|---|
| 1 | 合入态自举不动点（独立自建，不借主树产物） | ✅ `q1`(stage-0, md5 `cd157814…`, 12,050,944 B) → `q2` → `q3`；**`q2 == q3` 且与主树官方 `build/qlmc.exe` 逐字节相同**（md5 `6d95aa63…`，sha256 `b7e6813f…`，1,812,480 B） | §1 |
| 2 | 合入态编译器与当前 master 源码对应 | ✅ `204929bb:bootstrap/qlmc/qlmc.qma` 与 `f70c4ab9`（复核期间 master 又前进 2 个合并，仅 `build_all.py`+报告）的 blob **同为 `2166c365…`**；官方编译器 md5 仍 `6d95aa63…` | §1 |
| 3 | A64/NEON 复核 | ✅ `auto_vec_a64_test`: **42 项通过 / 0 失败 / 0 跳过**（qemu 实跑、NEON 编码、fail-fast 三端同文、x86 零变化）；`run_a64_gates.sh` 首轮 **10 级 PASS**，gfx 级因 worktree 无 `build/qlmc.exe` 报路径错（非回归，§3.3 注），把逐字节同官方的 `q2.exe` 落到该路径后 **gfx 25 通过 / 0 失败 / 1 跳过**（已知 win 无显示边界）；合计 **577 项通过 / 0 失败** | §3 |
| 4 | A64 执行级全量差分（三端） | ✅ `a64_exec_sweep`：438 夹具，**DIFF=0 / TIMEOUT=0 / EXEC_ERR=0 / NONDET=0**；SAME 257、ENV_DIFF 2（已逐条归因为环境 API：cores()/裸 syscall）、A64_REJECT 94、SKIP_BOTH 81、SKIP_TIMEOUT 4 | §3.3 |
| 5 | AVXM（自动向量化 v5）opcode 全表接线审计 | ✅ 缺失项 = 0：opcode 表/`_opt_writes=0`/`_opt_mark`/`_end_read`/use 计数/load-hoist+CSE 屏障/LICM 读集/A64 不发射 逐处核对；帧槽缓冲 8 槽数学精确；movdqu（F3）非对齐安全；`rep movsb` 路径 push/pop rsi/rdi | §2 |
| 6 | AVXM 行为回归（合入态编译器） | ✅ `auto_vec_copy_test`: **35 项通过 / 0 失败 / 0 跳过**（含 IR/机器码、负向零痕迹、arm64 产物不变、`--check-opt`、PE 路径、性能 TS/TV=3.04×、baseline_TV/new_TV=2.87×、stage-0 `xmm_unaligned`） | §4 |
| 7 | 发现项 | 🟡 **1 条文案不一致（非功能）**：`qlmc.qma:17499` lowering 注释仍写 “XMM4/XMM5 … 帧槽 buf..buf+3”，实现已升级为 XMM4..XMM7 / 8 槽（`_avxm_pre` 注释与 `_emit_avxm` 头注正确）。未改（不在写域，且改注释会牵动行号/台账）；建议文档/注释批次顺手修正 | §5 |

**一句话**：把 `avxcopy`、`autovec4`、`a64net`、`recinline2` 合入后的编译器独立重建，自举不动点与官方产物**逐字节一致**；
A64/NEON 与 AVXM 两条最新特性在合入态编译器上分别 42/0/0 与 35/0/0；A64 全量执行差分 438 例无分叉；A64 全套 11 级门禁 577 项全过；
AVXM 的 opcode 全表接线逐处核对无遗漏。

## 1. 自举链（独立重建，pinned 204929bb）

命令（在 `/root/Quelmara/wt-postvec`，清空 `build/` 后执行）：

```bash
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/q1.exe
WINEDEBUG=-all wine build/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q2.exe
WINEDEBUG=-all wine build/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q3.exe -j 1
```

| 步 | 编译器 | 产物 md5 | sha256（前 24 位） | 大小 | 耗时 |
|---|---|---|---|---|---|
| q1 | stage-0（Python） | `cd157814b497032afd752c1cd4fdc189` | `9ce4d5f53bc467112c7b2c9a…` | 12,050,944 B | 675.86 s |
| q2 | q1 | **`6d95aa632e6b0169b4663cfa474eae6f`** | `b7e6813fa1174b6130afcc90…` | 1,812,480 B | 6.90 s |
| q3 | q2（`-j 1`） | **`6d95aa632e6b0169b4663cfa474eae6f`** | `b7e6813fa1174b6130afcc90…` | 1,812,480 B | 14.10 s |

- `cmp build/q2.exe build/q3.exe` 为空（**q2==q3 不动点**）；
- `cmp build/q2.exe build/qlmc.exe`（主树官方 06:32 产物）为空 → **本复核所用编译器 == 从 pinned 源码独立重建的编译器**；
- 复核期间 master 从 `204929bb` 前进到 `f70c4ab9`（合入 cloneverify 报告 + `build_all.py`），
  `bootstrap/qlmc/qlmc.qma` 的 git blob 未变（`2166c3659cbbc0b2d180fb7d41a0a81b4a5cf5bc`），
  主树 `build/qlmc.exe` 仍为 `6d95aa63…`，故本报告结论对当前 master 的编译器源码同样成立。

原始日志：`/tmp/postvec-boot.log`。

## 2. AVXM（`OP_AVXM=96`）opcode 全表接线审计

对照 `AUTOVEC5-REPORT.md` 的“逐处核对”清单，在合入态源码逐点核验（每项给位置与结论）：

| 接线点 | 位置 | 结论 |
|---|---|---|
| opcode 名表 `AVXM`（第 97 项，编号 96） | `_op_names_str`（`…,AVXW,AVXM`） | ✅ `check_op_names.py` PASS（97 项，0..96 逐项对上） |
| `_opt_writes(OP_AVXM) = 0`（dst 槽是被读的目的地址） | `_opt_writes` v5.62 注释分支 | ✅ 存在；未知 opcode 默认 1，没有把 dst 误判为写 |
| 读集合：`_opt_mark` 的 dst 读 | `_opt_mark` 里 `if ins.op == OP_AVXM && ins.dst > 0 … use.set(+1)` | ✅ |
| 读集合：寄存器分配加权 `ucnt` | `_alloc_vars`：`… OP_AVXW || ins.op == OP_AVXM` 的 dst 读 +1 | ✅ |
| 活跃区间 `_end_read` / `_rebuild_temp_ends` | `OP_AVXM` 在 dst-read 列表 | ✅；且 `_end_local` 对 AVXM 返回 0 → 切分区间（保守安全） |
| load-hoist / CSE 头块缓存屏障 | `OP_AVXM` 在“体内不得跨过的写/调用”停表（`w.op == … OP_AVXM`） | ✅（`_opt_load_hoist`/块内再利用的 stop 清单，33474 行附近） |
| load-hoist 内存写屏障 | 期间读/写扫描 `x.op == … OP_AVXM`（`_loadhoist` 的循环体扫描） | ✅（含 AVXM，与 STORE 同级） |
| LICM 候选/定义扫描 | `_licm_*` 的“dst 是被读”清单含 `OP_AVXM` | ✅ |
| `_opt_pure`（可删性） | **不含** AVXM → 视为有副作用，DCE 不会删除整段拷贝 | ✅ |
| `_alloc` 的 `cp[]` 跨调用屏障 | **未列 AVXM** —— 经核对 `_emit_avxm` **不发任何 call**（小段内联 movdqu、大段 push/pop rsi/rdi + `rep movsb` + `cld`），只动 RCX/RDX/RAX 保留暂存与 XMM4-7（进段保存出段恢复），不碰 R8-R11 临时池 | ✅ 无需列入（正确） |
| x86 发射分派 | `_emit_ir`：`if op == OP_AVXM { _emit_avxm(fc, i); return }` | ✅ |
| A64/Mach-O 不发射 | `_avxm_pre`：`if _cur_arch() != ARCH_X64 { return 0 }`、`target != 0/1 → 0`；`_emit_ir_a64` 无 AVXM 分支 | ✅（A64 夹具产物与基线相同，见 §4） |

**帧槽数学（重点）**：`buf = _st_units(fc, 8)` 预留槽 `s..s+7`；
`save = _slot_disp(buf + 7) = -8*(s+8)`，`movdqu` 写入 `save+0/+16/+32/+48`
= 相对 `-8s` 的 `[-64,0)` 字节区间 → 恰好覆盖预留的 8 槽（s..s+7），**不越界、不重叠**。
`_avxm_pre` 的余量判据 `C_ST + 16 > slot_limit` 比实际 8 槽更保守。

**非对齐安全**：保存/恢复用 `_sse_mem(code, 2, 0x7F/0x6F, …)`，`pf=2` 编码 **F3 前缀 = movdqu**
（`_sse_mem`: pf 0→66、1→F2、2→F3），帧槽 8 字节对齐也不会触发 #GP；与 stage-0 的
`xmm_store` 修（66→F3）口径一致。`rep movsb` 路径 `push rsi/rdi` 后恢复、`cld` 保证 DF=0。

**运行期守卫逻辑核对**（`_avxm_pre` 与报告 §2 逐条比对）：①k<0 ②空循环（`<`:k>=B；`<=`:k>B）
③cnt<=0（含 `<=` 的 +1 回绕）④cnt<2 ⑤cnt/k ≥2^50 ⑥dbase/sbase 负或 ≥2^50 ⑦区间相交→skip；
`blocks = cnt>>>1`、`k += blocks*2`、尾部交原标量 lowering。全部为既有 IR，未新增机器码形态。

**结论**：AVXM 全表接线**缺失项 = 0**；未发现静默错值面。审计基于 `--check-opt` 亦通过
（`auto_vec_copy_test` 判据 6），`_opt_mark` 与 `_opt_dce` 的 b 槽判据一致。

## 3. A64 / NEON 复核

### 3.1 编码原语 vs GNU as（逐条）

| 汇编 | GNU as 编码 | qlmc 原语公式计算 | 结论 |
|---|---|---|---|
| `ldr q16,[x16]` | `0x3dc00210` | `0x3DC00000\|(0<<10)\|(16<<5)\|16` = `0x3dc00210` | ✅ |
| `ldr q17,[x16,#64]` | `0x3dc01211` | `0x3DC00000\|(4<<10)\|(16<<5)\|17` = `0x3dc01211` | ✅ |
| `add v16.2d,v16.2d,v17.2d` | `0x4ef18610` | `0x4EE08400\|(17<<16)\|(16<<5)\|16` = `0x4ef18610` | ✅ |
| `add v17.2d,v17.2d,v16.2d` | `0x4ef08631` | `0x4EE08400\|(16<<16)\|(17<<5)\|17` = `0x4ef08631` | ✅ |
| `addp d16,v16.2d` | `0x5ef1ba10` | `0x5EF1B800\|(16<<5)\|16` = `0x5ef1ba10` | ✅ |
| `eor v16.16b,v16.16b,v16.16b` | `0x6e301e10` | `0x6E201C00\|(16<<16)\|(16<<5)\|16` = `0x6e301e10` | ✅ |

命令：`aarch64-linux-gnu-as` + `objdump -d`（`/tmp/a64enc.s`）。

### 3.2 合入态 vs autovec4 分支：A64 NEON 代码逐函数哈希相同

`git show <rev>:bootstrap/qlmc/qlmc.qma` 提取函数体 sha256：
`_a64_ldr_q / _a64_vec_add_2d / _a64_vec_addp_d / _a64_vec_zero_q /
_emit_ir_a64_avxv / _emit_ir_a64_avxw / _emit_ir_a64_avxd / _avxd_try / _avx_try / _avxw_pre / _avxd_match`
在 `autovec4` 分支与 `204929bb` **全部 SAME**（后续合并没有改动 A64 向量路径）。
因此独立先用 autovec4 官方编译器 `cac65d52` 跑了一遍（42 通过 / 0 失败 / 0 跳过，`/tmp/postvec/av4_early.log`），
再用合入态编译器重跑（下面）——两次结果一致。

### 3.3 执行级判据（合入态编译器 `6d95aa63`）

**A. `tests/auto_vec_a64_test.py`**（`--qlmc 6d95aa63 --baseline 0a3e920a`，日志 `/tmp/postvec/av4_merged.log`）：

```
auto_vec_a64_test: 42 项通过 / 0 失败 / 0 跳过
```

覆盖：IR 出现 AVXV/AVXD/AVXW；NEON 编码 `ldr q/add v.2d/addp/eor` 与 `mul x`；qemu 执行 stdout/rc 与
x86-64 ELF 逐字节相同（多 span 4..33、vec 运行期上界、非零起点、空循环）；非匹配零痕迹（arm64 产物与
baseline 相同）；三种越界 fail-fast 三端同文同 rc；x86 ELF/PE 产物与 baseline 逐字节相同。

**B. `bash tools/dev/run_a64_gates.sh`（pinned 树 11 级，合入态编译器）**（日志 `/tmp/postvec/a64gates_full.log`）：

| 级 | 结果 | 计数 |
|---|---|---|
| 1 a64_mem | PASS | 41 / 0 / 0 |
| 2 a64_arch | PASS | 22 / 0 |
| 3 a64_prologue | PASS | 5 / 0 / 0 |
| 4 gfx（wine+Xvfb+qemu） | PASS（见下注） | **25 / 0 / 1 SKIP** |
| 5 ucore_parity | PASS | 10 / 0 |
| 6 a64_str2int | PASS | 48 / 0 / 0 |
| 7 toml_serial | PASS | 64 / 0 |
| 8 a64_f64 | PASS | 44 / 0 / 0 |
| 9 a64_exec（syscall 闸 + 全量差分） | PASS | 257 / 0 / SKIP 85 |
| 10 a64_bss_align | PASS | 40 / 0 |
| 11 a64_net（阻塞 socket 三端） | PASS | 21 / 0 / 0 |

> 注：`run_a64_gates.sh` 的 gfx 级直接跑裸 `python3 tests/gfx_test.py`，而 `gfx_test.py` 按
> `cwd/build/qlmc.exe` 找编译器、不接受 `--qlmc`。本 worktree 的产物名是 `q2.exe`，故第一轮 gfx
> 报 `FAIL：找不到 build/qlmc.exe`（**环境路径问题，非回归**）。把已验证与官方逐字节相同的
> `build/q2.exe` 复制为 `build/qlmc.exe` 后单跑 `tests/gfx_test.py`：**25 通过 / 0 失败 / 1 跳过**
> （SKIP = `[2b] win 无显示设备` 已知边界；日志 `/tmp/postvec/gfx.log`）。
> 其余 10 级首轮即 PASS。合计 **577 PASS / 0 FAIL**。

**C. `tools/dev/a64_exec_sweep.py`（全量执行级差分，`--jobs 8`）**（日志 `/tmp/postvec/sweep.log`、JSON `/tmp/postvec/a64_sweep.json`）：

```
=== 汇总 ===
  SAME          257
  ENV_DIFF        2
  A64_REJECT     94
  SKIP_BOTH      81
  SKIP_TIMEOUT    4
  合计          438（62.9s）
退出码：0（无分叉）
```

- **DIFF / TIMEOUT / EXEC_ERR / NONDET / ELF_REJECT 均为 0**；
- ENV_DIFF 2 条逐条归因：`examples/hello.qma`（`cores()`：qemu-user 下 guest 可见核数与宿主不同）、
  `tests/selfhost/s50_syscall.qma`（`syscall(`：裸 syscall 编号与架构相关）——均为环境 API，非分叉；
- A64_REJECT 94 为 A64 能力边界（运行库例程白名单外，如 `RT_24/RT_34`、opcode 81 xmm 内建等），
  与 sweep 口径一致不计红；SKIP_BOTH 81（两侧都编不出）、SKIP_TIMEOUT 4（两侧都超时）同理。

**独立复跑**：`python3 tools/dev/a64_exec_sweep.py --qlmc <qlmc.exe> --jobs 8`（约 1 分钟，默认语料 438 例）。

## 4. AVXM 行为回归（合入态编译器 `6d95aa63`）

`WINEDEBUG=-all python3 tests/auto_vec_copy_test.py --qlmc <6d95aa63> --baseline <0a3e920a>`
（日志 `/tmp/postvec/avxm_merged.log`）：

```
== 汇总：35 项通过 / 0 失败 / 0 跳过 ==
```

关键实测行：
- `--check-opt` 构建通过（use/def 计数自检一致）；
- 正向 stdout 与 baseline 逐字节相同（66 B）；正向 ELF 产物与 baseline 不同（AVXM 真生成）；
- 负向夹具 ELF 产物与 baseline 逐字节相同（非匹配零痕迹）；arm64 产物与 baseline 相同；
- PE stdout 与 ELF 逐字节相同（66 B）；
- 性能：`TS/TV = 215804/70935 = 3.04x`，`baseline_TV/new_TV = 203327/70935 = 2.87x`（均 ≥1.50）；
- `stage-0 native xmm_unaligned rc=0`、`xmm_unaligned: qlmc ELF == stage-0 native`（逐字节）。

补充：用主树重建前编译器 `3e79f611`（含 AVXM、不含 recinline2/a64net/autovec4）复跑同一测试亦
`35 项通过 / 0 失败 / 0 跳过`（`/tmp/postvec/avxm_mainbuild.log`）；AVXM 三个函数 `_avxm_match/_avxm_pre/_emit_avxm`
在 `3236846b / 204929bb / 212bd3b9` 间哈希相同，故回归结论适用于合入态。

## 5. 发现项（未修，仅登记）

1. **文案不一致（非功能）**：`bootstrap/qlmc/qlmc.qma:17499`（AVXM lowering 段注释）仍写
   “XMM4/XMM5 进段保存、出段恢复（帧槽 buf..buf+3）”；实际发射器保存/恢复 **XMM4..XMM7**、占 **8 槽**
   （`_avxm_pre` 的注释“8 槽缓冲（XMM4..XMM7 保存）”与 `_emit_avxm` 头注“8 帧槽 = 64 字节”均正确）。
   代码与测试均无问题；建议在纯注释/文档批次顺手改正（改注释会移动行号，需连带重生成台账，故本任务不擅动）。
2. **门禁脚本小口径**：`tools/dev/run_a64_gates.sh` 的 gfx 级依赖 `cwd/build/qlmc.exe` 存在
   （`tests/gfx_test.py` 不接受 `--qlmc`）。门禁驱动在独立 worktree 里把编译器命名为 `q2.exe` 时会假红；
   主树工作流不受影响（主树始终有 `build/qlmc.exe`）。建议后续给 `gfx_test.py` 加 `--qlmc` 或让驱动先落
   `build/qlmc.exe`。本次以复制已验证编译器到该路径的方式取得真实结果，未改脚本。

## 6. 未覆盖边界

- 本复核 pin 在 `204929bb`；之后 master 又合入 cloneverify（`f70c4ab9`，仅报告 + `build_all.py`），
  `qlmc.qma` blob 相同，故编译器结论仍成立；`a64epoll`（task-123）与 `memvec`（task-120）在复核时**尚未合入**，
  它们的 A64/拷贝影响不在本报告内。
- 本任务未重跑 `tests/qlmc_test.py` / `elf_diff.py` / 76 项性能对拍（共享机已有 3 份 qlmc_test 与
  memvec 构建在跑，避免并发负载污染；这些是 Lead 最终门禁的职责，且各自任务报告已覆盖）。
- `auto_vec_copy_test` 的 `--baseline` 用的是 pre-AVXM 官方编译器 `0a3e920a`；其“正向产物必须不同、
  负向/arm64 必须相同”判据成立，但**不代表**全量夹具与 pre-AVXM 逐字节相同（recinline2 会改变递归形状的
  x86 产物，属预期）。
- 性能只引用 `auto_vec_copy_test` 内置 bench（3.04× / 2.87×），未做独立墙钟 A/B（loadavg 6–9）。

## 7. 复跑命令

```bash
# 0) 工作树（pinned 204929bb）
git worktree add /root/Quelmara/wt-postvec 204929bb -b postvec

# 1) 自举链 + 不动点
cd /root/Quelmara/wt-postvec
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/q1.exe
WINEDEBUG=-all wine build/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q2.exe
WINEDEBUG=-all wine build/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q3.exe -j 1
cmp build/q2.exe build/q3.exe && cmp build/q2.exe /root/Quelmara/Quelmara/build/qlmc.exe

# 2) A64/NEON 与 AVXM 实测（合入态编译器）
WINEDEBUG=-all python3 tests/auto_vec_a64_test.py --qlmc build/q2.exe \
    --baseline /root/Quelmara/wt-avxcopy/build/qlmc_base.exe
WINEDEBUG=-all python3 tests/auto_vec_copy_test.py --qlmc build/q2.exe \
    --baseline /root/Quelmara/wt-avxcopy/build/qlmc_base.exe

# 3) A64 全套门禁（gfx 级需 cwd/build/qlmc.exe 存在）
cp build/q2.exe build/qlmc.exe
bash tools/dev/run_a64_gates.sh --qlmc "$PWD/build/q2.exe"

# 4) 三端执行级全量差分
python3 tools/dev/a64_exec_sweep.py --qlmc build/q2.exe --jobs 8
```

原始日志：`/tmp/postvec-boot.log`、`/tmp/postvec/av4_merged.log`、`/tmp/postvec/av4_early.log`、
`/tmp/postvec/avxm_merged.log`、`/tmp/postvec/avxm_mainbuild.log`、`/tmp/postvec/a64gates_full.log`、
`/tmp/postvec/gfx.log`、`/tmp/postvec/sweep.log`、`/tmp/postvec/a64_sweep.json`。
