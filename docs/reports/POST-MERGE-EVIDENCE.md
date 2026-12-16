# POST-MERGE-EVIDENCE —— v5.60 合入态独立复核（HEAD `c95e2be`）

> 独立复核（task-84 转岗后实际交付）。**不改编译器/std/tests/bench/VERSION**，
> 只新增本报告。所有数字都是本机实测，命令附在每节。
> 目的：给 Lead 的 v5.60 收口提供**合入态**的第三方证据 —— 5 个改 codegen 的
> 分支（`leav2` / `storesel2` / `recinline` / `coalesce` / `storedirect` /
> `addrfold` / `recfix`）叠在同一个 HEAD 上之后，"自举不动点 / PE↔ELF 行为等价 /
> A64 产物不变"这三条红线到底还成不成立，之前没有人一起验过。

- 复核时间（UTC）：`2026-12-15 18:00–18:10`
- 仓库 HEAD：`c95e2be`（merge recfix：尾部自递归循环改写 P0）
- 主树编译器：`build/qlmc.exe`，1,777,664 B，md5 `3d4f1fbacf745ba3d775f6f5e5e741c8`
  （18:01 由 Lead 从 HEAD 源码重建；本报告把它**冻结**到 `/tmp/h31_head_c95e2be.exe` 再测）
- A/B 基线：v5.60 之前的官方编译器 md5 `94e85119…`
  （`/root/Quelmara/wt-storesel/build/qlmc.exe`，1,747,456 B）
- 中间态对照：`4ff2549` 的编译器 md5 `0b6faacb…`（1,776,640 B）

## 0. 结论（先看这里）

| 红线 | 判据 | 结果 |
|---|---|---|
| **自举不动点** | `build/qlmc.exe` 编 HEAD 源码 → s2；s2 → s3；`s2 == s3`，且 `s2 == build/qlmc.exe` | ✅ `s2 == s3 == build/qlmc.exe`，三者 md5 全为 `3d4f1fb…` |
| **PE↔ELF 行为等价（elf_diff）** | `tests/elf_diff.py --allow-known-red` 在 HEAD 上全跑 | ✅ **301 个用例：297 逐字节一致 / 4 跳过 / 0 已知红 / 0 失败**，退出码 0 |
| **A64 产物不变（聚合）** | 419 个带 `fn main` 的夹具（`tests/` + `tests/selfhost/` + `examples/`）分别用 `94e85119` 与 HEAD 编译器编 `--target arm64`，逐字节比 | ✅ 两侧都能编的 **252 个全部逐字节相同、0 差异**；167 个两侧同因拒绝；**0 个单侧失败** |
| **recfix 的两条 P0 修复** | `tests/test_qlmc_tail.py` 全跑；`s_tail_ret0` 编译+运行；`b58` 计时 | ✅ 全 PASS；`s_tail_ret0` rc=0 打 `tail-ret0-ok`；`b58` **0.892 ms（0.73× C，比 C 快）**，6.4× 回归消失 |
| **recinline 的 b3/b77 收益是否还在** | `b3_recursion` 同机 min-of-9 | ✅ 6.44 ms（`--no-rec-inline` 时 ~8.0 ms 量级），内联收益保留；比值 ~2.5×（本机噪声大，见 §5） |

**一句话**：5 个 codegen 分支叠在 `c95e2be` 上之后，三条红线全部成立，
recfix 的两条 P0 也在合入态上独立复现为已修；本轮**没有发现新的红项**。

---

## 1. 自举不动点（密闭性）

```
$ cd /root/Quelmara/Quelmara
$ md5sum build/qlmc.exe
3d4f1fbacf745ba3d775f6f5e5e741c8  build/qlmc.exe          # 1,777,664 B
$ wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/h31_s2.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/h31_s2.exe  (1777664 字节, 子集 S12) …  -j4
$ wine /tmp/h31_s2.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/h31_s3.exe
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/h31_s3.exe  (1777664 字节, 子集 S12) …  -j4
$ md5sum /tmp/h31_s2.exe /tmp/h31_s3.exe
3d4f1fbacf745ba3d775f6f5e5e741c8  /tmp/h31_s2.exe
3d4f1fbacf745ba3d775f6f5e5e741c8  /tmp/h31_s3.exe
$ cmp /tmp/h31_s2.exe /tmp/h31_s3.exe        # 通过
$ cmp /tmp/h31_s2.exe build/qlmc.exe         # 通过（同 md5）
```

- `s2 == s3`：stage-2 与 stage-3 逐字节相同（不动点）。
- `s2 == build/qlmc.exe`：**仓库里那个二进制就是这份源码的不动点产物**，
  不是"旧二进制 + 新源码"的混合体。这一点是 06-status 那次"端到端自举 ❌"
  假红的根源（`ff1b9ad` 采集时用的是 17:22 的旧二进制，task-82 已定位并修）。
- 两次构建都是默认 `-j4`（Windows PE 产物），与仓库既有口径一致。

## 2. PE ↔ ELF 行为等价（elf_diff，HEAD 全量）

在独立工作树 `/root/Quelmara/wt-vecpush`（HEAD `c95e2be`，`build/qlmc.exe`
= 上面冻结的 `3d4f1fb…`）里跑，避免主树二进制在测量期间被别人重建污染：

```
$ python3 tests/elf_diff.py --allow-known-red
…
[PASS] store_direct: 逐字节一致（6 字节, rc=0）
[PASS] addrfold: 逐字节一致（15 字节, rc=0）
----------------------------------------------------
301 个用例：297 逐字节一致 / 4 跳过 / 0 已知红 / 0 失败
EXIT=0
```

- 新增的两个 v5.60 夹具 `store_direct` 与 `addrfold` 都在里面且逐字节一致。
- 4 个 SKIP 是既有口径（`tests/bad/*` 里两个解释器 oracle 的 `FSTR` 记号差异
  + `s53_interp` / `s63_strconst` / `s90_str_escapes`，与改动无关）。
- 中间态对照（干净复跑）：另建工作树 `wt-h31i` 检出 `4ff2549`，并把当时
  的编译器**冻结**进去（`build/qlmc.exe` md5 `0b6faacb…`）再跑同一条命令，
  结果同样是 **301 个用例：297 逐字节一致 / 4 跳过 / 0 已知红 / 0 失败**，退出码 0。
  （主树 18:00 那次运行的二进制在 18:01 被 Lead 重建过，可能半程换过二进制，
  所以不作数、以这次冻结复跑为准。）→ recfix 合入前这条门禁就是绿的，
  合入后没被破坏。

## 3. A64 产物聚合 A/B（5 个分支并集）

每个任务都声称"A64 产物逐字节不变"，但**并集**没人验。判据：以 v5.60 之前的
官方编译器 `94e85119` 为基线，与 HEAD 编译器 `3d4f1fb` 分别编 `--target arm64`，
逐字节比：

```
# 419 个夹具：tests/*.qma + tests/selfhost/*.qma + examples/*.qma
fixtures=419
  both-rejected: 167        # 两侧同因拒绝（A64 未支持的能力，与改动无关）
  same:          252        # 两侧都能编的，全部逐字节相同
  CHANGED:        0         # ← 判据：必须为 0
  old-only:       0
  NEW-ONLY:       0
```

- **A64 changed = 0**，且没有"新版编得过、旧版编不过"的单侧失败。
- 覆盖的并集：leav2（常量左置/ADD→lea）、storesel2（条件存储选择）、
  reclinline（自递归内联）、coalesce（shift→op 合流）、storedirect（store 直出）、
  addrfold（寻址折叠/内存目的 ADD）、recfix（尾部自递归让位）。
  这些改动全部在 `_cur_arch() == ARCH_X64` 或 x86-64 发射器分支里，产物层面确认为 0 影响。
- 边界：本项只比**产物字节**，不跑 qemu 执行；A64 的执行级判据仍由
  `tests/a64_*_test.py` 与 `tools/dev/run_a64_gates.sh` 各自承担。

## 4. recfix 的两条 P0（合入态独立复现）

### 4.1 `tests/test_qlmc_tail.py`（含 1e6 深递归）

```
$ python3 tests/test_qlmc_tail.py --compiler build/qlmc.exe
PASS: candidate s_tail_self assertions/output
PASS: candidate s_tail_ret0 assertions/output
PASS: stage0 s_tail_self assertions/output
SKIP: stage0 RET0 (known incompatible bare-return semantics)
PASS: candidate million-deep assertions/output
PASS: b58 rec_sum IR: no self CALL; backedges [(16, 2)]
PASS: all tail regression checks (no performance requirement)
EXIT=0
```

- `million-deep` 通过 = **task-80 的 SIGSEGV（rc=139）不再出现**。
- `b58 rec_sum IR: no self CALL` = 自递归已被改回循环（backedge）。
- 本任务（spike）的独立验证价值：这是**合入态**（HEAD `c95e2be`）的复现，
  不是修复者自己分支上的自测。

### 4.2 `tests/s_tail_ret0.qma`（RET0 隐式零返回）

```
$ wine build/qlmc.exe build tests/s_tail_ret0.qma --target elf -o /tmp/h31_ret0.elf
[qlmc] tests/s_tail_ret0.qma -> /tmp/h31_ret0.elf (6283 字节) … rc=0
$ /tmp/h31_ret0.elf
tail-ret0-ok
rc=0
```

= **task-78 的 rc=2（"函数结尾缺少 return"）不再出现**。

## 5. 性能：b58 回归消失、b3/b77 内联收益保留（同机实测）

方法：qlmc `--target elf --no-bounds-check` 产物 vs `gcc -O2` 产物，
`taskset -c 5` 固定核、交替跑 min-of-9、读基准自报的进程内 ns。
测量时 loadavg 3–6（共享开发机，另有队友在编译/跑门禁），**只信同一次运行内的比值**。

| 基准 | qlmc | C（gcc -O2） | 比值 | 说明 |
|---|---:|---:|---:|---|
| `b58_rec_sum` | 0.892 ms | 1.222 ms | **0.73×** | task-79 的 6.4× 回归（5.685 ms / 4.87×）已回到 v5.59 水平，且比 C 快 |
| `b3_recursion` | 6.438 ms | 2.560 ms | 2.52× | 递归内联收益保留（`--no-rec-inline` 时约 8.0 ms 量级）；比值本身在 2.4–2.5× 间随机器负载漂移 |

- b3 与 gcc 的剩余差距仍是**递归重写层级**：`objdump` 显示 gcc -O2 的 `fib`
  只剩 **1 个自调用点**（23.2 M instructions / 7.33 M cycles），qlmc 有 4 个
  自调用点（42.5 M instructions / 14.4 M cycles，`perf stat` 实测），
  指令数比 1.83×、周期比 1.97×。这条路要继续走得做**二层递归内联**（规模 L），
  不是调用约定微调 —— 与本轮 P0 修复同源（形状闸），建议单独立项、不要再并行开。

## 6. 附：P3「vec push 快路径」原型实测（**负结果，不落地**）

`docs/reports/PERF-RESIDUAL-AUDIT.md` §7 的 P3 估"b68 ~5–8%"。本轮先在独立工作树
（`/root/Quelmara/wt-vecpush`，基于 `4ff2549`，基线编译器 `0b6faacb`）做了原型：
把 `vec.push` 的**实参降级挪到容量检查/扩容汇合点之后**，让值不跨扩容调用，
从而不再被钉帧槽。原型（未提交、已 revert）：

- 机器码：b68 内层**每元素 23 → 19 条**（去掉值 spill 1 条、spill 重载 1 条，
  store 直接由结果寄存器发出，再省 2 条）；自举 `q2 == q3` 成立（md5 `adf11a60…`）。
- **墙钟：min-of-21 交替，673.9 µs → 668.4 µs，仅 −0.82%**。
- 原因：b68 是**访存受限**（512 KB × 2 数组、每元素 2 读 1 写），指令数不是瓶颈；
  且 `docs/reports/PERF-V559-FINAL.md` 明确把 b68 归入"C < 0.5 ms 的微秒级项，不要读比值"。
- **结论：不做。** 省 4 条指令换 −0.8% 墙钟，不值得为它引入"实参求值顺序"
  的语义边界（非纯实参必须回退旧顺序）。建议把 §7 的 P3 从排期表划掉，
  或改成"仅当某夹具证明指令数绑定时再做"。

## 7. 复跑方法

```bash
# 1) 冻结编译器（先确认主树 build 与 HEAD 同源）
cd /root/Quelmara/Quelmara
md5sum build/qlmc.exe && git log --oneline -1
cp build/qlmc.exe /tmp/h31_head.exe

# 2) 自举不动点（§1）
wine /tmp/h31_head.exe build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/s2.exe
wine /tmp/s2.exe        build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/s3.exe
cmp /tmp/s2.exe /tmp/s3.exe && cmp /tmp/s2.exe /tmp/h31_head.exe

# 3) PE↔ELF（§2，约 5 分钟；在独立工作树里跑，避免主树二进制被并发重建）
#    HEAD 用 wt-vecpush（c95e2be + 冻结的 3d4f1fb 二进制）；
#    中间态用 wt-h31i（4ff2549 + 冻结的 0b6faacb 二进制）
cd <独立工作树> && python3 tests/elf_diff.py --allow-known-red

# 4) A64 聚合 A/B（§3，约 4 分钟）
#    对 tests/*.qma + tests/selfhost/*.qma + examples/*.qma 各编两次 --target arm64：
#    基线 /root/Quelmara/wt-storesel/build/qlmc.exe（md5 94e85119）vs /tmp/h31_head.exe，
#    逐字节比；分类 same / both-rejected / changed / 单侧失败。

# 5) recfix P0（§4/§5）
python3 tests/test_qlmc_tail.py --compiler build/qlmc.exe
wine build/qlmc.exe build tests/s_tail_ret0.qma --target elf -o /tmp/r.elf && /tmp/r.elf
wine build/qlmc.exe build bench/speed/quelmara/b58_rec_sum.qma --target elf --no-bounds-check -o /tmp/b58.elf
```

## 8. 未覆盖边界（诚实清单）

- **没有跑**（由别的任务/队友承担，不重复）：`tests/qlmc_test.py` 全量、
  `check_bad` / `check_cases` / `check_frame_slots` / `gate_all --only aux`、
  `tests/gfx_test.py`、`tests/auto_vec_test.py`、A64 执行级套件、
  76 项墙钟性能回归门禁（task-75/82 在跑）。
- elf_diff 用的是 `--allow-known-red` 口径；本次实测 KNOWN-RED 计数本来就是 0，
  所以与"不带该开关"等价，但报告不据此推断历史已知红清单。
- A64 只做**产物逐字节**对比，不覆盖执行语义；`--target arm64` 两侧同拒的 167
  个夹具未做"是否应该支持"的能力评审。
- 性能数字是共享开发机上的短基准，绝对值受并发负载影响；§5 的 b3 比值只作
  "内联收益未丢"的定性证据，不作回归判据。
