# LEA-V2-REPORT —— v5.60 / task-68：LEA 强度削减 v2（常量左置 + ADD/SUB→lea，对齐敏感）

日期：2026-12-15（UTC）　
工作树：`wt-leav2`（分支 `leav2`，基于 master `55de5c0`）　
基线编译器：v5.59 `build/qlmc.exe`，1,747,456 B，md5 `94e85119fc166f2665741d65f3761897`
（冻结副本 `/tmp/leav2/base/qlmc_base.exe`）　
本版编译器：1,748,992 B，md5 `e16c70057f6d8a8c8c4a76ad0eaeb57f`
（= 基线编译器冷编本树源码；与 `wt-leapeh3` 的实测产物 md5 一致，见 §5.1）　
纪律：不改 `VERSION`（仍 5.59.0）；本项属 v5.60 施工，数字只在本报告与本轮任务里使用。

---

## 0. 结论（先看不达标/负结果）

| 项 | 结果 |
|---|---|
| 常量左置强度削减（交换律 ADD/MUL/AND/OR/XOR） | ✅ 落地（x86-64 门；A64 产物逐字节不变） |
| 发射期 `add/sub d, imm`（d≠src）→ `lea d, [src ± imm]`（等长 disp32） | ✅ 落地 |
| `disp8` 短编码变体（task-68 对齐实验） | ❌ **按实测回退**：b13 同源 min-of-5 慢 **+11.6% / +13.9%**（`--loop-align` 8/16/32），而 `--loop-align 0` 下反而 −2.0% —— 布局敏感（§2/§3） |
| b65_random_walk 两趟 min-of-5 ≥5% | ✅ **−7.6% / −7.7%**（两轮独立交错；前一轮任务实测 −9.5%/−10.6%） |
| b13_collatz：≥2% 或至少 0 退化 | ⚠️ **0 退化达成、≥2% 未稳定达成**：两轮 −2.1% / −0.7%；`--loop-align 16`（默认）扫描 −2.05%。按"至少 0 退化"收口，不把它写成 2% 收益 |
| 其它基准 | b35/b62/b57/b68/b28/b5/b46 的产物与基线**逐字节相同** → 计时差全是噪声；b74 产物只差 1 条等长指令（+1.4%/+2.9%，两轮漂移内，与 task-57 结论一致）；b3/b77 在 ±2% 噪声内 |
| 非匹配产物逐字节不变 | ✅ ELF 196 / WIN 198 个夹具逐字节相同；arm64 **278/278 相同、0 差异** |
| `--check-opt` use 计数自检 | ✅ 371/371 常规与自检都编过、0 个计数不一致 |
| 冷编不动点 `q2==q3` | ✅ 同 md5 `1686bcb95d3b90aa92c863c692078b51`（与 `wt-leapeh3` 一致） |
| 门禁 | **qlmc_test PASS=736 FAIL=0**；check_bad 107/107、check_cases 104≤108、check_docs、check_frame_slots |
| `mul K→lea` | 未恢复（task-57 已按实测回退：b13 +10.5%） |

> 一句话：等长 `lea` 是安全的（b65 稳定 −7.6~−7.7%，b13 不退化）；**短编码
> `disp8 lea` 只省 3 字节，却足以把 b13 的循环尾推过一个 16 字节边界并让
> 该基准慢 12~14%**。所以本版只收等长形态，把"循环尾对齐基础设施"留给
> 下一版（§7）。

---

## 1. 实现（`bootstrap/qlmc/qlmc.qma`，全部 x86-64 门控）

1. **`_opt_swap_ok(op)`**：只对 ADD/MUL/AND/OR/XOR 返回 1，且
   `_cur_arch() != ARCH_X64` 时返回 0。交换律在 64 位补码下逐位等价
   （溢出按 mod 2^64 回绕）；SUB/DIV/MOD/SHL/SAR/SHR 不交换。
2. **`_opt_strength_swap(...)`**：交换 `a/b` 后复用 `_opt_strength` 的
   常量强度削减（单独成函数是为了不给贴着 `SLOT_TEMP` 上限的 `_opt` 加帧槽）。
3. **`_emit_bini_peephole`**：`add/sub d, imm`（`d != src`）→
   `lea d, [src ± imm]`（走既有 `_lea_rm`，REX.W + mod=10 + disp32）。
   `dst == src` 时保留 `add/sub imm`（1 拍，此时也没有 `mov` 可省）。
   SUB 取负后若超 disp32（`imm == INT32_MIN`）退回原路径，不截断。

**与 task-57 的差异**：只有一处 —— 本任务**试过并回退了** `disp8` 短编码
（`_lea_rm8`，mod=01，4 字节；见 §2），最终源码与 `wt-leapeh3` 的
"等长 disp32"形态一致（md5 `e16c7005` 相同，见 §5.1）。`tests/lea_peephole.qma`
与 CASES 注册沿用 task-57 已验证的夹具（296 行、`bad=0`；覆盖 imm32 两端、
INT64 回绕、b13 同形 `3*n+1`、dst==src、非交换律不交换、lea 不写标志位）。

---

## 2. 对齐实验：`disp8` 短编码为什么被回退

`lea` 两种编码：`_lea_rm` 固定 **disp32（7 B）**，`_lea_rm8` 用 **mod=01 +
disp8（4 B；base 为 RSP/R12 时 5 B）**。源码只差一行条件，语义逐位相同
（`lea` 都不写标志；`add/sub` 的立即数只有 ±1 级常见小常量）。

b13_collatz 奇数支的三种产物（同源、`--target elf --no-bounds-check`、
`objdump -D -b binary`）：

| 形态 | 奇数支机器码 | 循环尾 | 循环回边 |
|---|---|---|---|
| 基线 | `mov $0x3,%r8d`；`imul %r12,%r8`；`mov %r8,%r12`；`add $0x1,%r12` | `cmp $0x1,%r12` @`0x400d11` | `jne 0x400cd0` @`0x400d15` |
| **V1（本版，等长）** | `imul $0x3,%r12,%r8`；`lea 0x1(%r8),%r12` | `cmp` @`0x400d0e` | `jne` @`0x400d12` |
| V3（disp8 短编码，回退） | 与 V1 **指令序列完全相同**，只有 `lea` 编码 4 B | `cmp` @`0x400d0b` | `jne` @`0x400d0f` |

V3 与 V1 的 **唯一区别就是 `lea` 短 3 字节**（后续代码整体前移 3 字节）。
实测（同源 min-of-9，`--loop-align` 扫描，单位 ms）：

| `--loop-align` | 基线 | V1（等长） | V3（disp8 短编码） |
|---|---:|---:|---:|
| 0 | 123.12 | 123.02（−0.1%） | **120.75（−1.9%）** |
| 8 | 122.40 | 121.05（−1.1%） | **138.73（+13.3%）** |
| 16（默认） | 122.85 | 120.33（−2.1%） | **139.07（+13.2%）** |
| 32 | 122.78 | 121.84（−0.8%） | **139.26（+13.2%）** |

结论：3 字节位移即可让 b13 慢 12~14%（`--loop-align 0` 时反而更快），
与 task-57 观察到的 `mul K→lea` 布局副作用同源（循环尾 `cmp+jcc` 的
对齐/分支预测别名）。**没有"指令更少就一定更快"这回事**；在缺少
循环尾对齐基础设施前，只收等长替换。V3 源码未提交（仅留实验二进制
`/tmp/leav2/bin/qlmc_v3.exe`，md5 `82ef00ad…`）。

---

## 3. 性能实测

方法：三轮编译器 `base → V1 → V3` 在每个 rep 内交错（同一进程、同一机器、
同一编译参数），每项 min-of-7；另做一次独立复跑（两轮 base/V1/V3）。
C 侧同趟计时用于环境参照。基准：`bench/speed/quelmara/*.qma`
（`--target elf --no-bounds-check`，仓库 bench 默认口径）。

### 3.1 两轮独立复跑（min-of-7 交错）

| 基准 | 轮1 base | 轮1 V1 | 轮1 V3 | 轮2 base | 轮2 V1 | 轮2 V3 |
|---|---:|---:|---:|---:|---:|---:|
| b13_collatz (ms) | 124.59 | 121.95 (**−2.1%**) | 139.04 (+11.6%) | 123.66 | 122.77 (**−0.7%**) | 140.90 (+13.9%) |
| b65_random_walk (ms) | 6.925 | 6.395 (**−7.6%**) | 6.467 (−6.6%) | 6.786 | 6.265 (**−7.7%**) | 6.243 (−8.0%) |
| b74_accum_poly (ms) | 39.65 | 40.80 (+2.9%) | 40.44 (+2.0%) | 39.99 | 40.56 (+1.4%) | 40.19 (+0.5%) |
| b35_branch (ms) | 10.562 | 10.547 (−0.1%) | 10.685 (+1.2%) | 10.553 | 10.656 (+1.0%) | 10.628 (+0.7%) |
| b62_pred_branch (ms) | 8.787 | 8.825 (+0.4%) | 8.714 (−0.8%) | 8.653 | 8.936 (+3.3%) | 8.743 (+1.0%) |
| b57_pow_mod (ms) | 119.06 | 119.41 (+0.3%) | 120.02 (+0.8%) | 119.76 | 122.40 (+2.2%) | 123.01 (+2.7%) |
| b68_bit_matrix (ms) | 0.666 | 0.636 (−4.4%) | 0.658 (−1.1%) | 0.627 | 0.647 (+3.2%) | 0.652 (+4.1%) |
| b28_matrix (ms) | 36.02 | 35.83 (−0.5%) | 35.83 (−0.5%) | 36.32 | 35.87 (−1.2%) | 36.73 (+1.1%) |
| b3_recursion (ms) | 7.702 | 7.650 (−0.7%) | 8.222 (+6.8%) | 7.622 | 7.616 (−0.1%) | 8.139 (+6.8%) |
| b77_rec_fib (ms) | 0.709 | 0.672 (−5.3%) | 0.743 (+4.8%) | 0.693 | 0.706 (+1.9%) | 0.780 (+12.5%) |
| b5_string (ms) | 42.234 | 42.857 (+1.5%) | 41.848 (−0.9%) | 41.703 | 42.135 (+1.0%) | 42.022 (+0.8%) |
| b46_strcat (ms) | 12.599 | 12.938 (+2.7%) | 12.905 (+2.4%) | 12.815 | 12.938 (+1.0%) | 13.243 (+3.3%) |

**读数口径**：
- b35/b62/b57/b68/b28/b5/b46 的 ELF/WIN 产物与基线**逐字节相同**
  （§4.1 的 A/B 报告），它们的 ±1~3% 差值是计时噪声；不得当作收益/回归。
- b74 产物与基线只差一处等长 `mov+add → lea`（不移动代码），两轮 +2.9%/+1.4%
  在漂移内（task-57 的归一化四轮实测为"不变"，见 `LEA-PEEPHOLE-REPORT.md` §3）。
- b3/b77 有调用点实参折叠（`sub $1` → `lea`），两轮方向不一致（−0.7/−0.1%、
  −5.3/+1.9%），均在 µs~ms 噪声内；b77 只有 0.7 ms，比值不稳。
- b13 的收益幅度 0.7~2.1% 与 task-57 独立实测（−1.4/−1.6%，归一化 −1.5/−2.1%）
  一致；**按"至少 0 退化"报，不按 ≥2% 报**。

### 3.2 收益的逐指令来源

- **b65**：随机游走循环每轮 4 个 `x = x ± 1` 的 `mov dst,src` + `add/sub imm`
  被压成 4 条 `lea disp32(src)`（每条省 1 条指令、等长 7 B，不移动代码）。
- **b13**：奇数支 `mov $3; imul; mov; add`（4 条）→ `imul $3; lea`（2 条），
  循环体动态指令数约 −5.5%（task-57 `perf stat`：425.9M → 402.4M）。

---

## 4. 正确性与产物 A/B

### 4.1 全量产物 A/B（682 个 `fn main` 夹具 × 3 目标）

基线 = `94e85119…`；新 = `e16c7005…`；只比产物字节。

| 目标 | 两侧都编成功 | 逐字节相同 | 不同 | 两侧都编不过 | 单侧失败 |
|---|---:|---:|---:|---:|---:|
| elf | 461 | **196** | 265 | 221 | 0 |
| win | 481 | **198** | 283 | 201 | 0 |
| arm64 | 278 | **278** | **0** | 404 | 0 |

- **arm64 278/278 逐字节相同、0 差异**：`_opt_swap_ok` 的
  `_cur_arch()==ARCH_X64` 门生效，A64 codegen 一行没动。
- 单侧失败 = 0：没有"旧能编、新编不过"或反之。
- 265/283 个差异夹具是含"常量在左的交换律形状"或 `add/sub` 立即数的夹具；
  12 项基准里 b35/b62/b57/b68/b28/b5/b46 产物逐字节相同，b3/b77（实参
  `sub $1` 折叠）、b74（一处 add 立即数）、b13/b65（预期）才有差异。
  完整差异清单：`/tmp/leav2/ab/report.json` 的 `diff_files`。

### 4.2 新夹具与 stage-0 差分

`tests/lea_peephole.qma`（296 行）编译后 `bad / 0 / LEA_PEEPHOLE`，ELF 与
PE 两侧 rc=0；已登记进 `tests/qlmc_test.py` 的 `CASES`（`check_cases --report`：条目
294→295、真差分 291→292、qlmc-only 3 不变）。
覆盖：常量左置 MUL/ADD/AND/OR/XOR、负数/0/1/−1 退化、imm32 两端
（INT32_MAX/MIN）、SUB 取负溢出回退、INT64 回绕、b13 同形 `3*n+1`、
`dst==src` 原地累加、非交换律不交换、`lea` 不写标志位（结果参与比较）。

### 4.3 `--check-opt`（`use` 计数自检）

`CASES` + `bench/speed/quelmara/*.qma` 共 **371 个唯一源文件**：371/371
常规编译成功、371/371 `--check-opt` 成功、**0 个 use 计数不一致**
（`/tmp/leav2/co/report.json`）。

---

## 5. 自举、门禁与复跑

### 5.1 编译器指纹与自举不动点

| 步骤 | 命令（摘要） | md5 |
|---|---|---|
| 基线 | `build/qlmc.exe`（master 55de5c0） | `94e85119…` |
| q1 | 基线编译本树源码 | `e16c7005…`（1,748,992 B） |
| q2 | q1 编译本树源码 | `1686bcb9…` |
| q3 | q2 编译本树源码 | `1686bcb9…` |

`cmp q2 q3` 逐字节相同；q1 与 task-57 的 `e16c7005` 相同 → 同一份源码
两次独立施工得到同一编译器（可复现性证据）。

### 5.2 门禁

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **PASS=736 FAIL=0**（完整 CASES 差分 + 结构/错误路径/并行确定性；`-j1` 与 `-j4` 产物逐字节相同） |
| `check_bad.py` | PASS：107 个负向用例全部按预期编不过（41 个两侧正文逐字相同，0 个已知单侧分叉） |
| `check_cases.py --strict --max-gap 108` | PASS：104 个已知缺口 ≤ 108（新夹具已注册；CASES 条目 294→295、真差分 291→292） |
| `check_docs.py` | PASS（754 个 Markdown 文件） |
| `check_frame_slots.py` | PASS：1183 个函数；`_emit_ir` 268 格（余 148）、`parse` 346 格（余 70） |

### 5.3 台账（`docs/BACKLOG.md`）重生成

`qlmc.qma` 改动使生成器枚举出的 C-builtin 行号整体 +60，且新夹具注册让
CASES 计数 178→179；`backlog_gen.py --check` 因此在改前 FAIL（gate_all 的
`ledger` aux 层会红）。按仓库惯例用生成器重生成（**不手改**）：

```
md5 df9856ba… → python3 tools/dev/backlog_gen.py --write → md5 f2e13b75…
git diff --stat：111 insertions / 111 deletions（只含行号与计数刷新）
python3 tools/dev/backlog_gen.py --check   # PASS
```

集成时若同时合入其它 v5.60 编译器分支，需在合并后重跑 `--write`（行号以
当时的 `qlmc.qma` 为准）。

---

### 5.4 `docs/06-status.md` 真漂移刷新（生成器，非手改）

`qlmc.qma` 改动触发 `gen_status_doc --check --run --tier fast` 真漂移
（修前 rc=1，14 处），逐项：

| 区块 | 修前（文档） | 实测 |
|---|---|---|
| selfhost `qlmc.qma` | 46192 行 | **46253 行** |
| selfhost 核心 / 自举占比 | 51013 行 / 55.8% | **51074 行 / 55.9%** |
| 优化 / 寄存器分配 | 19535 / 20093 | **19565 / 20127** |
| x86-64 编码 / ELF / PE | 24310 / 43590 / 43661 | **24371 / 43651 / 43722** |
| 词法器对拍 | PASS=565（572 源文件） | **PASS=566（573 源文件，新增夹具）** |
| 声明级 AST 对拍 | PASS=440（440 源文件） | **PASS=441** |

修法：`python3 tools/dev/gen_status_doc.py --run --tier fast`（真跑 8 个 fast
套件，重写 3 个 BEGIN/END GENERATED 区块 + `docs/status-results.json`）。
只动生成区块的证明：把修前/修后两份 `docs/06-status.md` 的三个生成区块
都替换成固定占位符后逐字节相同（`masked_equal: True`，手改 0 字节）。

修后：`gen_status_doc --check --run --tier fast` rc=0；
`check_status_doc --run-fast` rc=0；`check_docs` PASS。heavy 套件（qlmc_test/
elf_diff/gfx）本任务已用 `tests/qlmc_test.py` 单独实跑（PASS=736 FAIL=0），
但未重采集 `--tier all` 的 JSON，保持 task-64 的"heavy 行保留旧采集"口径。

---

---

## 6. 未做 / 边界

1. **b13 ≥2% 未稳定达成**：b13 的剩余差距主体是 C 的循环重写（奇偶两步
   合并 `(3n+1)>>1`、内联、正数除法免符号修正），不是 `imul`/`lea`；
   下一版若要 b13，应排循环级重写（M），不要继续在 peephole 上磨。
2. **`disp8` / `mul K→lea` 需要循环尾对齐基础设施**：本任务证明"少 3 字节"
   就能让 b13 慢 12~14%；在加入"循环回边 `cmp+jcc` 不跨 16 B 边界"的对齐
   处理（或对齐感知的编码选择）之前，两类短编码都不该启用。
3. **A64 未做**：`csel/csinc`/`add` 立即数形态属 A64 块 9，本版按门控
   保持 A64 产物逐字节不变。
4. **`docs/06-status.md` 已按生成器重采集**（见 §5.4）：本版改了
   `bootstrap/qlmc/qlmc.qma`，selfhost 区块的行数与优化/编码计数都会漂移；
   已用 `gen_status_doc.py --run --tier fast` 真跑刷新三个机器生成区块
   （**未手改**）。heavy 行（qlmc_test/elf_diff/gfx 等）按 task-64 约定
   保持旧采集；合入其它 v5.60 编译器分支后需再跑一次（`--tier all`）。
5. 性能数字属共享开发机（测量时 loadavg 3~7，另有队友并发跑门禁/基准），
   只信同一次运行内的横向比值；b77（0.7 ms）与 b59 级小项比值不稳。

---

## 7. 复跑命令

```bash
cd /root/Quelmara/wt-leav2
md5sum /tmp/leav2/base/qlmc_base.exe        # 94e85119…
md5sum build/qlmc.exe                       # e16c7005…

# 1) 性能：三编译器交错（min-of-7），或两轮 base/V1（perf_vs_c.py）
python3 /tmp/leav2/quickbench.py            # base / v1 / v3 交错
python3 tools/dev/perf_vs_c.py --only b13_collatz b65_random_walk \
  --passes 2 --reps 5 --qlmc build/qlmc.exe --out /tmp/leav2/perf --report /tmp/leav2/perf.md

# 2) b13 对齐矩阵（V3 实验二进制只在本机 /tmp）
python3 /tmp/leav2/align_b13.py

# 3) 产物 A/B（ELF/WIN/A64 全量）
python3 /tmp/leav2/ab_all.py                # 报告 /tmp/leav2/ab/report.json

# 4) 自举不动点 q2==q3
WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
WINEDEBUG=-all wine /tmp/q2.exe    build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q3.exe
cmp /tmp/q2.exe /tmp/q3.exe

# 5) 门禁
python3 tools/dev/check_bad.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_frame_slots.py
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
```

原始数据：`/tmp/leav2/`（`logs/`、`ab/report.json`、`co/report.json`、
`qb/`、`align/`）。
