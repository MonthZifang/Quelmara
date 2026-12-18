# NN-NESTED-IVAR-REPORT —— 嵌套循环多写归纳变量：入口回边闸门放宽 + AVXM 推进改非负形（b23_lcs 改善 ~18%）

> **目标锚**：`goal-ce423fa6`「推进 Quelmara 性能向 C 持平……系统修复历史遗留缺陷与坑」；
> v5.65.0 发布报告 `V565-RELEASE-GATE.md` §3.1/§7 把 `b23_lcs`（v5.64.1 起的旧回归，
> 比冻结基线慢 +18~22%）列为 **v5.65.1 必修**。本报告就是这条必修项的窄口径修复。
>
> **本报告定位**：把 `b23_lcs` 内层 `(c*11+5) % 4` 从**有符号模链**（7 条 + ~10 拍）
> 拿回**无符号 `and`**（1 条），并证明这不是布局运气：76 项基准产物只有 b23 一项
> 变化，交替 A/B 三轮 min-of-11 稳定 −18%，校验和逐字节不变。
>
> **诚实边界**（沿用 `docs/11-agent-rules.md` R4）：所有数字来自实跑并留原始日志
> 路径；`SKIP`/`未跑` 不写成 `PASS`；本分支**没有**跑 76 项 `perf_gate`（需要空载
> 15–20 分钟，按纪律留给 lead 在合入树跑），理由与替代判据见 §7。

- 基准源：master `f4d1ecfe`（v5.65.0 发布树，含 relgate 的 OOM 布局修复）。
- 工作区：独立 worktree `/root/Quelmara/wt-b23nn`（分支 `b23nn`，从 `f4d1ecfe` 起）。
- 基线编译器：`build/qlmc.base.exe` = 发布树 `build/qlmc.exe`，md5
  `61fc589b6daa2d7fdc1d8ac6d1f8a67a`，1,950,208 B。
- 本分支编译器（自举不动点）：md5 `37acadce71dbee817219f282cd5332ad`，1,951,744 B，
  `q1 == q2 == q3`。
- 平台/工具链：Linux x86-64（Xeon D-1581，24 逻辑核）；`wine-10.0`；
  `qemu-aarch64 10.2.1`；`gcc 15.2.0`；GNU objdump 2.46；Python 3.14.4。
- 时间：2026-12-18（UTC）。测量期间共享机 loadavg 2.9–4.0（其它任务在跑门禁），
  所以**只用同机交替 A/B 的比值**下结论，不拿跨趟绝对耗时对比。

## 0. 结论摘要

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| 0.1 | b23 内层 `(c*11+5) % 4` | **有符号模链 9 条 → `and rax,3` 5 条**（去掉 `cqo/shr/add/sub` 四条 + ~10 拍依赖链） | §4.1 反汇编 |
| 0.2 | b23_lcs 性能 | **−18.2%**（三轮 min-of-11 的轮最小耗时中位比 0.818；单轮 min 比 0.802–0.826）；`perf stat` instructions **−19.2%**、branches 不变 | §4.2、§4.2b |
| 0.3 | b23 Q/C | **1.81× → 1.60×**（同趟 bench/speed/run.py，min-of-7） | §4.3 |
| 0.4 | 改动面（76 项基准产物） | **只有 b23_lcs 变**；其余 **75/76 逐字节相同**（md5 全等） | §4.4 |
| 0.5 | 语义 | b23 校验和 `1498` 修前修后逐字节同；`opt_diff_fuzz --n 120` **120 pass / 0 semantic** | §4.5、§6 |
| 0.6 | 夹具 | 新增 `tests/nn_nested_ivar_pos.qma` / `tests/nn_nested_ivar_neg.qma`，登记 `CASES`；stage-0 PE、qlmc PE（修前/修后）、qlmc ELF、qemu-aarch64 四路 stdout 逐字节同 | §5 |
| 0.7 | 自举 | `q1 == q2 == q3`（`37acadce…`） | §4.6 |
| 0.8 | 门禁 | `check_docs` PASS（836 个 md）；`check_cases --strict --max-gap 108` RATCHET PASS；`qlmc_test` 全量 **885 PASS / 0 FAIL** | §6 |

**一句话**：b23 的差距不在布局，而在**嵌套循环多写归纳变量被两处保守判据整条拒绝**，
导致热循环每格退回有符号魔数模链；把「多写路径的入口定义回边闸门」和「AVXM 动态推进
的非负性证明」两处放宽后，`% 4` 稳定落成 `and`，b23 −18%。

## 1. 背景：为什么 b23 是 v5.65.1 必修

`docs/reports/PERF-V564.md` 全表里 b23_lcs 的 Q/C = **1.958×**，是 76 项中剩余最大差距
（b3/b77 的 2.0× 已由 v5.65 binrec 修掉，b33 由 v5.64 内联限流修掉）。
`V565-RELEASE-GATE.md` §3.1 用四代编译器 bisect 判定：b23 在 **v5.64.1 发布时**
已经比冻结基线慢 +18~22%，之后仍在 +20% 附近横跳；当时只做了 `--loop-align` 扫描，
结论是「DP 内层循环双峰（≈5.9 / ≈7.1 ms），只取决于代码落位」——但**本轮实测推翻了
“纯布局”这个结论**：真正的差距是内层 `%4` 的**指令序列**，而不只是落位。

## 2. IR 实测：多写归纳被两处保守挡住

用临时插桩的编译器（打印 `_nn_ivar_defs_ok` / `_nn_loop_induct` 的决策）在 b23 上实测：

### 2.1 `c` 的 4 处写

```
IR 169: CONST 130 <- 1                     // c = 1      （在外层 while r<=n 体内）
IR 202: BINI  130 <- 130 ADD 1             // DP 内层 c = c + 1
IR 206: CONST 130 <- 0                     // c = 0      （回拷段之前）
IR 235: ADD   130 <- 130 + 167             // 回拷段 c = c + blocks*2（AVXM 改写）
（树 130 = c；block 167 = 166<<1，166 = cnt>>>1）
```

`_nn_ivar_defs_ok`（v5.64 task-10 的多写放宽）要求**每一处写**都是
`CONST>=0` 或 `c+正步长`。第 4 处写被 `_avxm_pre` 的向量化改写成了**动态推进**
`c = c + nb`（`nb = (cnt>>>1)<<1`），于是整条非负证明失败。

### 2.2 即使关掉 AVXM，还有第二道闸门

`--no-avxm` 下第 4 处写回到 `BINI 130 <- 130 ADD 1`，四处写都合法，
`_nn_ivar_defs_ok` 通过；但 `_nn_loop_induct` 里 v4.132 的判据：

```text
// 入口定义不能落在任何回边区间里（防外层循环改写）。
if tp >= 0 && tp < k && tp <= ep && ep <= k { ok = 0 }
```

把整条内层归纳否掉——因为 `c = 1`（ep）在外层 `while r<=n` 的回边区间 `[h_outer, e_outer]` 里。
实测 `--no-avxm` + 旧编译器：`cqo=1`（仍有符号模链）；两个闸门缺一不可。

### 2.3 为什么第二道闸门在多写路径下是多余的

`ivar_two == 1`（全函数恰好两写）时，本 pass 会把 `nn/ub` 标到 **ivar 自身**，
这是"全函数事实"；入口定义若在别的循环体里，外层循环每轮会重写它，
可能把全局非负/上界破坏 → 必须拒绝。

而**多写路径**（`ivar_two == 0`，靠 `_nn_ivar_defs_ok` 通过）只把 `nn/ub` 标到
**循环内单定义派生临时值**，ivar 自身的非负性由 `_nn_ivar_defs_ok` 对**全函数每一处
写**的检查给出（CONST>=0 或 ivar+正步长），与入口定义落在哪无关；上界则由循环守卫
在体内保证（进体即 `ivar <= maxv`，入口值再大只会让守卫失败、不进体）。

## 3. 改法（只改 `bootstrap/qlmc/qlmc.qma`，两处 + 一个新判据函数）

### 3.1 `_nn_loop_induct`：多写路径放宽入口回边闸门

```text
-                                if ok == 1 {
+                                // v5.66：多写路径（ivar_two == 0）不标 nn/ub 到
+                                // ivar 自身，非负性由全函数所有写保证；本闸门只对
+                                // "把全函数事实标到 ivar 自身"的两写路径必要。
+                                if ok == 1 && ivar_two == 1 {
```

`ivar_two == 1` 路径的判据与产物**逐字节不变**。

### 3.2 `_avxm_pre`（w=8）：推进改两遍非负加法

回拷循环的 `k = k + blocks*2` 从 `SHL+ADD` 改为两次 `ADD`：

```text
-    let nb = _vnew(fc) … OP_SHL nb, blocks, one2 … OP_ADD kv, kv, nb
+    if w == 8 {
+        _ir_emit(fc, OP_ADD, kv, kv, blocks, 0)
+        _ir_emit(fc, OP_ADD, kv, kv, blocks, 0)
+    } else { … 原 SHL 形态 … }
```

指令数不变（`blocks` 定义 + 2 条 ADD vs 定义 + SHL + ADD），语义逐位相同
（`blocks = cnt >>> 1`，`2*blocks <= cnt`）。这样 `k` 的写变成
「`k + 非负临时值`」，可以被新判据识别；旧形态的 `blocks << 1` 可能越过 2^63 变负，
静态证不出非负。w=1（8 位元素、16*blocks）保持旧形态，不扩大改动面。

### 3.3 新判据 `_nn_step_nonneg`

`_nn_ivar_defs_ok` 的 `OP_ADD ivar, ivar, b` 分支原来只认「b 的唯一安全定义是正 CONST」；
新增：`b` 单定义、定义是 **`OP_BINI b, a, OP_SHR, k`（1<=k<=63 逻辑右移）**，
且定义点 `d` 到使用点 `at` **直线可达**（`(d, at]` 里没有任何跳转落点、不夹 LAB）。

- 非负性：x86 `shr r64, k` 结果 ∈ `[0, 2^(64-k)-1]`，`k>=1` ⇒ 作为有符号数非负；
  A64 侧 `BINI SHR` 是 `lsr`，同理。
- "必已定义"：任何跳转落点落在 `(d, at]` 都可能跳过定义读到垃圾 → 一律拒绝。
- 溢出口径与既有 `ivar + 正 CONST` 判据一致（既有判据也不做溢出闸）；b23 的
  AVXM 路径上 `cnt < 2^50`、`k < 2^50` 的守卫保证 `k + 2*blocks <= k + cnt < 2^51` 不回绕。

## 4. 证据

### 4.1 反汇编前后（b23 DP 内层，同一份源码、同一组 bench flags）

```text
旧（9 条 + cqo 长延迟链）：            新（5 条）：
imul r8,r13,0xb                       imul r8,r13,0xb
add  r8,0x5                           add  r8,0x5
mov  rax,r8                           mov  rax,r8
cqo                                   and  rax,0x3          ← 无符号快路径
shr  rdx,0x3e                         mov  [rbp-0xc0],rax
add  rax,rdx                          mov  rax,[rbp-0xb0]
and  rax,0x3                          cmp  rax,[rbp-0xc0]
sub  rax,rdx                          jne  …
mov  [rbp-0xc0],rax
mov  rax,[rbp-0xb0]
cmp  rax,[rbp-0xc0]
jne  …
```

- `cqo` 计数：旧 1 → 新 0；b23 ELF 产物 8390 → 8374 B（−16 B，纯指令序列）。
- 每格省 4 条指令（含 `cqo/shr/add/sub` 的 ~10 拍依赖链），DP 段 1500×1500 格。

### 4.2 交替 A/B（b23 ELF，旧编译器产物 vs 新编译器产物）

口径：同机交替，3 轮 × 每轮各 11 次，取进程内 `T`（min-of-11）；原始见
`/tmp/f64repro/ab_b23.txt`（本报告附录 A 记录了全部数字）。

| 轮 | 旧 min (ns) | 新 min (ns) | min 比 | 旧中位 | 新中位 | 中位比 |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 6,851,723 | 5,661,004 | 0.826 | 7,209,561 | 5,841,997 | 0.810 |
| 2 | 6,756,786 | 5,419,349 | 0.802 | 6,938,488 | 5,650,365 | 0.814 |
| 3 | 6,718,206 | 5,524,472 | 0.822 | 6,913,058 | 5,666,014 | 0.820 |
| — | 轮最小中位 6,756,786 | 轮最小中位 5,524,472 | **0.818** | | | |

校验和：两者 stdout 都是 `1498\nT\n<ns>`，`1498` 与退出码 0 逐字节相同。

### 4.2b 指令级判据（排除“布局运气”）

`perf stat` 两次，旧/新产物各一：

| 计数 | 旧（61fc589b 产物） | 新（37acadce 产物） | 差 |
|---|---:|---:|---:|
| instructions | 47,061,560 / 47,054,638 | 38,007,324 / 38,012,342 | **−19.2%** |
| branches | 5,129,587 / 5,128,460 | 5,120,153 / 5,120,465 | 持平 |
| branch-misses | 5,647 / 5,199 | 4,841 / 5,276 | 噪声（±500） |

指令数减少 9.05M ≈ **4 条/格 × 2.25M 格**（1500×1500），分支数一条不变 ——
与 §4.1 的“每格省 4 条、无控制流变化”逐项对上。这不是 §9.4 那种“落位双峰”，
是确定性的指令削减。

### 4.3 vs C（`bench/speed/run.py --only b23_lcs --langs quelmara c --reps 7`）

| 编译器 | quelmara | C (-O2) | Q/C |
|---|---:|---:|---:|
| 旧（61fc589b） | 6.5 ms | 3.6 ms | **1.81×** |
| 新（37acadce） | 5.6 ms | 3.5 ms | **1.60×** |

（同趟横向比值；交付时机器有其它门禁在跑，只作同表比较，不当作冻结基线。）

### 4.4 76 项基准产物差异（逐字节）

对 `bench/speed/quelmara/*.qma` 全部 76 项，用同一组 bench flags（`--target elf
--heap-mb 512 --loop-align <逐基准覆盖，默认 16> --hoist-per-head 1 --hoist-dcnt 5
--no-bounds-check`），旧/新编译器各编一份，比 md5+大小：

```text
total 76  same 75  diff 1
DIFF: b23_lcs  old (8390, b8de256d45a46c5551a5d5541027a593)
                new (8374, 3a28ee442c08c29ce352938885fea065)
```

⇒ 本改动**只命中 b23**；其余 75 项产物逐字节相同，不可能引入新的性能回归。

### 4.5 语义等价

- b23 校验和 `1498` 修前修后相同（§4.2）。
- `opt_diff_fuzz --n 120 --seed 0 --jobs 3 --qlmc build/q2.exe`：**120 pass / 0 semantic /
  0 timeout / 0 capability**（30.0 s）。
- 负向夹具（见 §5）修前修后产物/输出逐字节相同；若把负数的 `%4` 误当无符号，
  会打出 `72 15 …` 而不是 `48 7 27`（已用独立脚本算出反证值）。

### 4.6 自举不动点

```text
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q1.exe -j4
wine build/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q2.exe -j4
wine build/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q3.exe -j4
q1 == q2 == q3 = 37acadce71dbee817219f282cd5332ad
```

## 5. 夹具与三端

### 5.1 新增夹具

| 夹具 | 判据 |
|---|---|
| `tests/nn_nested_ivar_pos.qma` | 外层循环体内的入口定义 + 4 处非负写（b23 形状，`%4`/`%5`/`(c+7)/3`）；第二段是 AVXM 回拷形状（`mem_store64(cp,c,mem_load64(pp,c)); c=c+1`），让 `_nn_step_nonneg` 真正被走到。stdout `385 1656`。 |
| `tests/nn_nested_ivar_neg.qma` | ① 同一个 c 在非负循环后被写 `c = 0 - 2`；② 入口就是负数 `c2 = 0 - 3`；③ 两写路径入口在外层循环体内。三条都必须保持**有符号**取模（C 截断：`-17 % 4 == -1`）。stdout `48 7 27`；误走 `&3` 会打 `72 15`。 |

两者已登记 `tests/qlmc_test.py` 的 `CASES`（stage-0 vs qlmc 差分）。

### 5.2 三端实测

| 目标 | pos | neg |
|---|---|---|
| stage-0 PE（wine） | `385 1656` | `48 7 27` |
| qlmc 修前 PE（wine） | `385 1656` | `48 7 27` |
| qlmc 修后 PE（wine） | `385 1656` | `48 7 27` |
| qlmc 修后 ELF | `385 1656` | `48 7 27` |
| qlmc 修后 A64（qemu-aarch64） | `385 1656` | `48 7 27` |

结构判据：pos 的 `cqo` 2 → 0（两条取模都走无符号）；neg 的 `cqo` 4 → 4，
且 A64 产物 md5 修前修后相同（`4ccee059…`）——负向路径一格没动。

## 6. 门禁

| 项 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | **PASS**（835 个 Markdown；无过期断言/索引完整/版本号同源） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**（108 <= 108；新增两个夹具已登记） |
| `python3 tests/qlmc_test.py --qlmc build/q2.exe`（全量） | **通过 885 项、失败 0 项**（exit 0；含 415 个 CASES 双格差分 + 全部附加块；日志见附录 A） |
| `python3 tools/dev/opt_diff_fuzz.py --n 120 --jobs 3 --qlmc build/q2.exe` | **120 pass / 0 semantic** |
| `python3 tests/auto_vec_test.py --qlmc build/q2.exe` | **通过 82 项、失败 0、跳过 5**（AVXM/AVXV/AVXW/AVXD/--check-opt） |
| `python3 tests/auto_vec_dot_test.py --qlmc build/q2.exe` | **通过 14 项、失败 0、跳过 1** |
| `python3 tools/dev/backlog_gen.py --check` / `backlog_status.py` | **PASS**（新增夹具后按生成器重生成，不手改） |
| b23/夹具 `--check-opt` | 静默通过（use/def 计数一致） |

## 7. 未做 / 风险（诚实清单）

1. **76 项 `perf_gate` 没有在本分支跑**：它要求空载 15–20 分钟，而本分支工作期间
   共享机一直在跑别人的 release 门禁（loadavg 3–4）。按纪律留给 lead 在**合入树**
   跑；替代判据是 §4.4 的产物全等（75/76 逐字节同）+ b23 单项 A/B（−18%），
   不存在"别的项被牵连"的路径。
2. **AVXM 的 w=1 形态与 stride/AVXF 的推进没有改**：本改动只碰 w=8 的非 stride
   AVXM。它们的动态推进仍是有符号 `SHL+ADD`，`_nn_step_nonneg` 不适用；这类程序
   的 `%` 仍保守走有符号链（失败方向安全，只是不优化）。
3. **`_nn_step_nonneg` 的溢出口径**与既有 `ivar + 正 CONST` 判据一致（不做溢出闸）。
   b23 的 AVXM 路径由 `cnt<2^50`、`k<2^50` 守卫保证不回绕；把该判据用到其它形状时
   要重新论证（当前只有 AVXM 生成这种形状）。
4. **A64 侧产物会变**（pos 夹具的 A64 产物 md5 变了）：`_nn_loop_induct` 是架构无关的
   IR pass，A64 的 `%4` 同样会走 `and`。语义由 qemu 实测逐字节相同；但 A64 12 级
   门禁没有在本分支跑（同 §7.1 的理由，由 lead 的合入树三端门禁覆盖）。
5. **没有重冻 `perf_vs_c_baseline.json`**：b23 的冻结基线仍按 v5.64.1 发布编译器
   （helper-18 的 relgate 提交）记账，本分支不合基线文件；v5.65.1 合入后 b23 应
   从"回归项"变成"改善项"，由 lead 决定是否在下次发布重锚。
6. **没有动 `--loop-align` / 逐基准配置**：b23 的 loop_align=16 保持原样；
   本轮证明差距不是对齐造成的，不需要"给门禁换参数"这种做法。

## 8. 复跑命令（一条条可复制）

```bash
export XDG_RUNTIME_DIR=/tmp/xdg WINEDEBUG=-all
cd /root/Quelmara/wt-b23nn

# 1) 构建新编译器（旧发布编译器作 q1 的构建器）
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q1.exe -j4
wine build/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q2.exe -j4
wine build/q2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/q3.exe -j4
cmp build/q2.exe build/q3.exe && md5sum build/q2.exe     # 37acadce…

# 2) b23 产物 + 反汇编（看 and / cqo）
FLAGS="--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check"
wine build/qlmc.base.exe build bench/speed/quelmara/b23_lcs.qma $FLAGS -o /tmp/b23_old.elf
wine build/q2.exe        build bench/speed/quelmara/b23_lcs.qma $FLAGS -o /tmp/b23_new.elf
objdump -D -b binary -m i386:x86-64 -M intel /tmp/b23_new.elf | grep -c cqo   # 0
objdump -D -b binary -m i386:x86-64 -M intel /tmp/b23_old.elf | grep -c cqo   # 1

# 3) 交替 A/B（脚本见 /tmp/f64repro/ab_b23_save.py；3 轮 × 11 次）
python3 /tmp/f64repro/ab_b23_save.py

# 4) 夹具三端
python3 tools/stage0/qlm_cli.py build tests/nn_nested_ivar_pos.qma --target win -o /tmp/p_s0.exe
wine build/q2.exe build tests/nn_nested_ivar_pos.qma --target win  -o /tmp/p.exe
wine build/q2.exe build tests/nn_nested_ivar_pos.qma --target elf  -o /tmp/p.elf
wine build/q2.exe build tests/nn_nested_ivar_pos.qma --target arm64 -o /tmp/p.a64
wine /tmp/p_s0.exe; wine /tmp/p.exe; chmod +x /tmp/p.elf && /tmp/p.elf; qemu-aarch64 /tmp/p.a64

# 5) 门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tests/qlmc_test.py --qlmc build/q2.exe
python3 tools/dev/opt_diff_fuzz.py --n 120 --jobs 3 --qlmc build/q2.exe
```

## 附录 A：原始日志与产物（本报告引用）

| 文件 | 内容 |
|---|---|
| `/tmp/f64repro/ab_b23.txt` | b23 交替 A/B 全部 3 轮 × 11 次原始 T 值与比值 |
| `/tmp/f64repro/ab_b23_save.py` | A/B 脚本（校验和/rc/stdout md5/ELF md5 同时打印） |
| `/tmp/f64repro/b23_old.dis`、`b23_fix.dis` | b23 反汇编（旧/新） |
| `/tmp/f64repro/build76.json` | 76 项产物 md5/大小对照（75 same / 1 diff） |
| `/tmp/f64repro/fixtures.log` | pos/neg 三端 stdout 与结构判据日志 |
| `/tmp/f64repro/optfuzz.log`、`optfuzz.json` | opt_diff_fuzz 120 例结果 |
| `/tmp/f64repro/qlmc_test_b23nn.log` | qlmc_test 全量日志（`--qlmc build/q2.exe`） |

分支：`b23nn`（worktree `/root/Quelmara/wt-b23nn`）；提交 `a945e8bf`（编译器 +
夹具 + CASES 登记）。主树 / `VERSION` / `RELEASE.md` 全程未动；合入与版本号由 lead 决定。
