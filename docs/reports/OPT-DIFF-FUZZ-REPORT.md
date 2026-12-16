# docs/reports/OPT-DIFF-FUZZ-REPORT.md —— 优化器差分模糊 v1（stage-0 ↔ qlmc 随机合法程序逐字节差分）

> 目标锚：`goal-418dd742`「所有 bug / 漏洞 / 缺陷全部修复」。
> 任务：task-107。分支 `dffuzz`，基线 **master `19745f0e`（v5.61.0 发布头）**。
> 写域：`tools/dev/opt_diff_fuzz.py`、本报告；另有一笔 stage-0 编译器窄修（§6，单独 commit）。
> 日期：2026-12-16。所有数字均为本轮（本机）实测原始输出，未复用历史报告数字。

---

## 0. 结论（TL;DR）

1. **新增常备工具** `tools/dev/opt_diff_fuzz.py`（约 968 行）：语法模板随机拼装**合法且确定**的
   Quelmara 程序，stage-0 当语义 oracle、qlmc 当被测，stdout + 退出码逐字节差分。
   不依赖夹具登记，不依赖"人想到的形状"。
2. **本次实跑（HEAD `60c51db1` = 基线 `19745f0e` + 本任务修复；编译器 md5 `0a3e920a…`）合计 1000 例，semantic 分叉 = 0**：

   | 格 | 例数 | seed | pass | semantic | capability | timeout | both_reject | harness_error |
   |---|---:|---:|---:|---:|---:|---:|---:|---:|
   | ELF（stage-0 native ↔ qlmc elf） | 600 | 0 | 600 | **0** | 0 | 0 | 0 | 0 |
   | PE（stage-0 win ↔ qlmc pe，wine） | 100 | 400 | 100 | **0** | 0 | 0 | 0 | 0 |
   | A64（stage-0 native ↔ qlmc arm64，qemu） | 100 | 500 | 100 | **0** | 0 | 0 | 0 | 0 |
   | ELF + `--print-in-loop`（clobber 家族） | 200 | 600 | 200 | **0** | 0 | 0 | 0 | 0 |

   主跑 600 例耗时 36.3 s（60 ms/例），`--n 20` 冒烟 2.5 s（远低于 CI 2 分钟上限）。
   本轮 `build/optfuzz/fail/` **为空**（没有任何 semantic/timeout 分叉落盘）。
3. **工具不是假绿**：对历史修前编译器回放，它能把这些"静默错值"逐类抓出来（§5.4）——
   task-101 clobber 家族修前 `13/20 semantic`、修后 `20/20 pass`；
   M12 块作用域修前 `20/20 semantic`、修后 `20/20 pass`。
4. **新发现（工具直接命中，已窄修，单独 commit）**：`tools/stage0/qlm_opt.py` 的
   `opt_loop_unroll` 行程数对 `while i <= hi`（guard `jcc g`）少算 1 → 每次回边多跑
   最多 3 轮、**静默错值**。最小复现 `while i <= 9 { s = s + i/9 }`：修前 stage-0 输出
   `4`、正解/qlmc 输出 `1`。修复后 stage-0 = qlmc = `1`。详见 §6。
   该修复**不改变任何冷编产物**：`s1_old == s1_new == f960bba4…`、
   `s2 == s3 == 0a3e920a…`（与发布编译器逐字节相同），因此不影响既有门禁/性能基线。
5. **task-101 家族当前 0 红**：200 例 `--print-in-loop` 全过，该家族新发现 = 0；
   本任务另有 1 类**新发现**——§6 的 stage-0 unroll 行程缺陷（不属 task-101 家族）。

---

## 1. 为什么需要这个工具

这个项目的缺陷绝大多数不是崩溃，而是**静默错值**：优化器（LICM/hoist、CSE、unroll、
autovec、inline、rec-inline、store-select、copy-coalescing、块作用域）动了一个值，
程序照常跑完、`rc=0`，只是打印的数字变了。历史 P0（CSE 跨 print、OP_ZERO 屏障、
LICM print clobber、scope 遮蔽、aggzero）**每一条都是人肉构造最小复现**发现的。

`tests/qlmc_test.py` 只差分 `CASES` 里登记过的夹具；`tools/dev/diff_sweep.py`
的价值恰恰在于"不用登记也能扫"。但两者都只能扫**已经存在的源码文件**。
本工具补上最后一段：**每次随机拼一个合法程序**，两侧各编一次、各跑一次，直接比
stdout + 退出码。不依赖夹具登记，也不依赖"人想到的形状"。

## 2. 判据（与 `tools/dev/diff_sweep.py` 同口径）

每个 mutant 按模式跑两格（**语义 oracle = stage-0**，被测 = qlmc）：

| 模式 | oracle（stage-0） | 被测（qlmc） | 执行 |
|---|---|---|---|
| 默认 | `--target native` | `--target elf` | 本机 execve |
| `--pe` | `--target win` | `--target pe` | wine |
| `--a64` | `--target native` | `--target arm64` | 本机 execve + qemu-aarch64 |

比较 **stdout 逐字节 + 退出码**（不比 stderr：诊断文本不是契约，wine/环境噪声也不该污染判据）。
分类（**只有第 1 类是红**）：

| 分类 | 含义 | 是否红 | 退出码 |
|---|---|---|---|
| `semantic` | 两侧都编过、都跑完，stdout 或 rc 不一致 → 静默错值/语义分叉 | **是** | 1 |
| `capability` | 一侧编过、另一侧拒绝 → 能力分叉 | 单列，不计红 | — |
| `timeout` | 运行超时 / 崩溃（负 rc）→ 单列（可能是生成器/环境问题） | 单列，不计红 | — |
| `both_reject` | 两侧都拒绝 → 正常（生成器偶尔拼出边界非法形状） | 否 | — |
| `pass` | 两侧都编过且逐字节一致 | 否 | — |
| `harness_error` | 生成/执行框架自身异常（结果不可信） | **是**（不可当绿） | 2 |

退出码：`0` = 无 semantic 分叉；`1` = 有 semantic；`2` = 环境问题（缺编译器）或
harness_error。timeout 只吼一声 WARNING、不判红（任务口径；共享机负载噪声）。

**瞬态假失败复跑**：能力分叉（恰好一侧编不过）与 timeout/负 rc 各**单次复跑**
（与 `tools/dev/diff_sweep.py --retry` 同口径；真分叉/真挂死复跑仍红）。
实测依据：本报告 §5.1 首跑 600 例曾有 1 例瞬态能力分叉
（`qlmc: 找不到 …/m000322/case.qma`，6 路并发 wine 下的文件系统/启动假失败），
该源码单独复跑 3/3 绿；加入复跑后重跑 600 例为 **0 能力分叉**。

## 3. 生成器覆盖的形状

每个 mutant 从形状池随机抽 2–4 个 kernel 拼成完整程序（`main` 里再调用并打印）。
所有形状只含**整数标量 + 定长数组/vec + mem_load64/mem_store64**，无时间/随机源，
程序确定。

| kernel | 覆盖的优化器形状 |
|---|---|
| `licm` | 循环内不变式算术 `q*A+B`（**q 是运行期实参**）；可选循环内 `print(t)`（clobber 家族） |
| `nest` | 两层 while：不变式在外层、内层每轮使用（外层不变式进内层） |
| `cse` | 同一子表达式在 print 前后重复求值（`%` 组合）；含 `mem_load64` 重复读 |
| `unroll` | 常量界 `for`，span ∈ {4,5,8,9,12,13,16,20,21}，lo 非零；第二循环体内 if/else；小 span 对照 |
| `autovec` | `[N]int` 常量界归约（整段 / 子区间 / span%8 尾）+ 运行期变量上界对照 |
| `vec` | `vec[int]` 运行期上界两语句归约（autovec v3）+ 三语句非匹配对照 |
| `store` | `mem_load64/mem_store64` 单 store 的 store-select 形态（`if x > y {store x} else {store y}`） |
| `inline` | 小叶子 helper（`h0/h1`）在循环里反复调用（inline v1） |
| `rec` | 朴素 `fib` 自递归（rec-inline 形状） |
| `bits` | 移位/异或/或链（copy-coalescing、常量左置） |
| `divmod` | 常量除数 `/` 与 `%`（magic multiply + 零守卫消除）；后面接变量除数控制段 |
| `ifconv` | 标量 if-conversion（`if x > 字面量 { m = x } else { m = y }`，cmov 形状） |
| `scope` | if/while/for 体内 `let` 遮蔽 + 嵌套同名循环变量 + 块外读外层（M12 块作用域） |
| `clobber` | `--print-in-loop` 才开：循环体内 print，单独分类（task-101 家族，已知红不算新发现） |

### 3.1 防"假覆盖"的三个设计（都是实测踩出来的）

1. **实参不是编译期常量。** 若 kernel 的不变式只用局部 `let kk = 3`，常量折叠会把
   `kk*8+30` 直接折成 54，`_opt_licm` 无事可做 —— "LICM 覆盖"就变成假的。
   生成器在 `main` 里用 `vec.get` 在运行期算出 `w`，再以形参 `q` 传进 kernel。
2. **形状池固定、RNG 只来自 `random.Random(seed)`、取值池固定**，同 seed 逐字节可复现
   （§5.3 跨进程验证）。
3. **覆盖证明模式 `--coverage`**：对每个形状生成 N 例，用 `qlmc irdump` 抽 IR 事实，
   统计 hoist / AVXV / AVXW / CMOVC / CALL=0 命中率。命中率≈0 就说明该形状的
   "覆盖"是假的（详见 §3.2）。

### 3.2 覆盖实测（`--coverage 6 --seed 0`，编译器 `0a3e920a`）

原始输出（`build/optfuzz/coverage.log`）：

```
== 优化器覆盖率 == HEAD=60c51db1 qlmc md5=0a3e920a264520083c174bac3a8f9b7f
shape        N  hoist   AVXV   AVXW  CMOVC  CALL=0  avg_ir
autovec      6     --   100%     0%     0%     0%     175
bits         6     --     0%     0%     0%   100%      29
cse          6     --     0%     0%     0%   100%      42
divmod       6     --     0%     0%     0%     0%      69
ifconv       6     --     0%     0%   100%   100%      46
inline       6     --     0%     0%     0%   100%      30
licm         6   100%     0%     0%     0%   100%      30
nest         6    83%     0%     0%     0%   100%      39
rec          6     --     0%     0%     0%     0%      21
scope        6     --     0%     0%     0%   100%      83
store        6     --     0%     0%   100%     0%     133
unroll       6     --     0%     0%     0%   100%     138
vec          6     --     0%   100%     0%     0%     169
EXIT:0
```

- `autovec` 形状 **100% 命中 AVXV**（SSE2 计数归约），`vec` 形状 **100% 命中 AVXW**
  （autovec v3 运行期上界），`ifconv`/`store` **100% 命中 CMOVC**，
  `licm` **100% hoist**、`nest` **83%**（1/6 例被常量折叠/形状闸挡住，属正常）。
- `unroll` 的命中不在上表列里（IR 事实没抽展开标记）；用 irdump 直接验证：
  `--only unroll` 的一例在 `ir=149` 里能看到同一组
  `BINI dst=… a=4 b=5 imm=7` 连续出现 **4 次**（展开 4x）+ `BINI dst=1 a=1 b=3 imm=9`
  的强度削减增量，即"展开 + 强度削减"都真的发生了（原始 dump：
  `build/optfuzz/unroll-ir-evidence.txt`，源码 `build/optfuzz/unroll-probe.qma`）。
- `divmod` 的 `CALL=0` 为 0% 不是"没命中"：kernel 末尾的变量除数控制段会降级成
  `CALLRT` 运行库调用（`% dd`），所以 IR 里必有 CALL；常量除数段仍命中 `DIVC`
  魔数（见 `irdump` 的 `DIVC dst=… imm=3/8`）。该形状的关键命中（`<=` 守卫 +
  常量界行程）由 §6 的最小复现直接证明。

### 3.3 生成器合法率（13 个形状逐个单跑）

`--n 8 --seed 900 --only <shape>`，编译器 `0a3e920a`（原始输出
`build/optfuzz/shape-legality.log`）：13 个形状 × 8 例**全部 pass**，
`semantic/capability/timeout/both_reject/harness_error` 均为 0 ——
模板拼出来的程序确实合法、可 compile、可跑，不是靠 `both_reject` 混过去。

```
licm -> pass=8 semantic=0 capability=0 timeout=0 both_reject=0 harness_error=0
nest -> pass=8 …（13 行全部相同形状，见日志）
scope -> pass=8 semantic=0 capability=0 timeout=0 both_reject=0 harness_error=0
```

## 4. 用法

```bash
# 冒烟（20 例；本机 ~2.5s，CI 机 <2 分钟）
python3 tools/dev/opt_diff_fuzz.py --n 20

# 正式一轮（任务默认 --n 400 --jobs 6）
python3 tools/dev/opt_diff_fuzz.py --n 600 --seed 0 --jobs 6

# 换 seed / 指定工作目录 / 落 JSON
python3 tools/dev/opt_diff_fuzz.py --n 600 --seed 7 --work build/optfuzz --json-out build/optfuzz/s7.json

# 只跑某几类形状
python3 tools/dev/opt_diff_fuzz.py --n 100 --only licm,cse

# 打开循环内 print（clobber 家族，单独分类）
python3 tools/dev/opt_diff_fuzz.py --n 100 --only licm,cse --print-in-loop

# 三端扩展：PE（wine）/ arm64（qemu-aarch64）
python3 tools/dev/opt_diff_fuzz.py --n 100 --pe
python3 tools/dev/opt_diff_fuzz.py --n 100 --a64

# 复现某个落盘分叉（原样/最小化后都行）
python3 tools/dev/opt_diff_fuzz.py --file build/optfuzz/fail/m000123.min.qma

# 生成器确定性：两个独立进程各落盘 200 例，逐字节 diff 必须为空
python3 tools/dev/opt_diff_fuzz.py --emit /tmp/e1 --n 200
python3 tools/dev/opt_diff_fuzz.py --emit /tmp/e2 --n 200
diff -r /tmp/e1 /tmp/e2

# 覆盖证明（每个形状 N 例，统计优化器命中率）
python3 tools/dev/opt_diff_fuzz.py --coverage 6 --seed 0
```

分叉落盘：`build/optfuzz/fail/m<idx>.qma`（原样）与 `m<idx>.min.qma`
（默认自动 ddmin：贪心逐行删语句，只有"仍两侧编过且仍分叉"才接受；`--no-minimize` 关闭）。
每个分叉在终端打印两侧 stdout 摘要；IR 证据用
`wine build/qlmc.exe irdump <file> k0 --target elf` 复跑。

## 5. 实跑证据

### 5.0 环境与指纹

```
Linux monthzifang 7.0.0-44-generic #44-Ubuntu SMP PREEMPT_DYNAMIC … x86_64 GNU/Linux
Python 3.14.4 / wine-10.0 / qemu-aarch64 10.2.1
基线   = 19745f0e7877524f852d7ccab9e69bf1d02afa04（v5.61.0 发布头）
跑 fuzz = 60c51db1（= 基线 + 本任务 stage-0 修复 commit；编译器产物不受影响，见 §6.5）
qlmc   = build/qlmc_head.exe（= 官方 build/qlmc.exe 快照）
md5    = 0a3e920a264520083c174bac3a8f9b7f
sha256 = 1c759a5c4f9b0c3dac2b0be532527eddbcb2e1c2176421c1268a5ee546d7e866
size   = 1,785,344 bytes
```

### 5.1 主跑：ELF 600 例，seed 0（原始输出，`build/optfuzz/run-elf-seed0.log`）

```
== opt_diff_fuzz ==  HEAD=60c51db1  qlmc=build/qlmc_head.exe md5=0a3e920a264520083c174bac3a8f9b7f  n=600 seed=0 jobs=6 mode=elf
  … 600/600  semantic=0  36s

=== 汇总 ===
  pass           600
  semantic       0
  capability     0
  timeout        0
  both_reject    0
  harness_error  0
  总计 600 例，36.3s（60 ms/例）

无 semantic / timeout 分叉。
JSON -> build/optfuzz/run-elf-seed0.json
```

### 5.2 三端扩展

PE（原始输出，`build/optfuzz/run-pe.log`）：

```
== opt_diff_fuzz ==  HEAD=60c51db1  qlmc=build/qlmc_head.exe md5=0a3e920a264520083c174bac3a8f9b7f  n=100 seed=400 jobs=6 mode=pe
=== 汇总 ===
  pass           100
  semantic       0
  capability     0
  timeout        0
  both_reject    0
  harness_error  0
  总计 100 例，9.8s（98 ms/例）

无 semantic / timeout 分叉。
```

A64（原始输出，`build/optfuzz/run-a64.log`）：

```
== opt_diff_fuzz ==  HEAD=60c51db1  qlmc=build/qlmc_head.exe md5=0a3e920a264520083c174bac3a8f9b7f  n=100 seed=500 jobs=6 mode=a64
=== 汇总 ===
  pass           100
  semantic       0
  capability     0
  timeout        0
  both_reject    0
  harness_error  0
  总计 100 例，6.9s（69 ms/例）

无 semantic / timeout 分叉。
```

`--print-in-loop`（clobber 家族，原始输出，`build/optfuzz/run-printloop.log`）：

```
== opt_diff_fuzz ==  HEAD=60c51db1  qlmc=build/qlmc_head.exe md5=0a3e920a264520083c174bac3a8f9b7f  n=200 seed=600 jobs=6 mode=elf
=== 汇总 ===
  pass           200
  semantic       0
  capability     0
  timeout        0
  both_reject    0
  harness_error  0
  总计 200 例，14.6s（73 ms/例）

无 semantic / timeout 分叉。
```

### 5.3 工具自测（验收 1）

`build/optfuzz/acceptance-1.log` 原始输出：

```
== 验收 1a：--n 20 冒烟（CI 机器 <2 分钟）
  … 20/20  semantic=0  2s
=== 汇总 ===
  pass           20
  semantic       0
  capability     0
  timeout        0
  both_reject    0
  harness_error  0
  总计 20 例，2.5s（126 ms/例）
无 semantic / timeout 分叉。
wall=2.65s
rc=0

== 验收 1b：生成器确定性 --selfcheck
生成器确定性自检：PASS（30 seeds 逐字节相同）
rc=0

== 验收 1c：跨进程确定性（200 例，两次独立进程，diff -r）
生成 200 例 -> /tmp/emitA（清单 /tmp/emitA/MANIFEST.md5）
生成 200 例 -> /tmp/emitB（清单 /tmp/emitB/MANIFEST.md5）
diff -r: EMPTY（200 份源码 + MANIFEST.md5 逐字节相同）
rc=0
```

### 5.4 工具回溯：历史"静默错值"都能抓（证明不是假绿）

用**历史修前/修后编译器二进制**（其它 worktree 的 `build/qlmc.exe`，只读、未改动）
回放同一工具、同一批 seed：

| 缺陷族 | 编译器（md5 前 8） | 形状 / 例数 | pass | semantic | 原始日志 |
|---|---|---|---:|---:|---|
| task-101 LICM/CSE 跨 print | `bd6663bc`（zerobar 态，**修前**） | licm,cse + `--print-in-loop` / 20 | 7 | **13** | `teeth-preprintclob.log` |
| 同上（修后） | `b8d4c47b`（printclob 态） | 同上 | 20 | 0 | `teeth-postprintclob.log` |
| M12 块作用域遮蔽 | `b8d4c47b`（scope **修前**） | scope / 20 | 0 | **20** | `teeth-prescope.log` |
| 同上（修后） | `99f0fde1`（scope 态） | 同上 | 20 | 0 | `teeth-postscope.log` |
| §6 stage-0 unroll 行程 | stage-0 HEAD 版（**修前**） | `while i <= 9 { s += i/9 }` | — | 1 例（输出 4≠1） | `found-unroll-trip.log` |

例如 task-101 家族修前的一组真实分叉（`teeth-preprintclob.log`）：

```
[seed=1 licm,cse] stage0 stdout: … 199 × 26 … 5213 …
                  qlmc   stdout: … 1 × 26 …   263 …
[seed=4 licm,cse] stage0 stdout: 206 × 11 … 2279
                  qlmc   stdout: 206 | 30 × 10 … 519
```

说明：工具不是"只跑绿不看红"的摆设；**同一批 seed 在修前编译器上就是红的**，
在修后/当前编译器上是绿的。

## 6. 新发现与窄修：stage-0 `opt_loop_unroll` 行程数（`<=` 守卫少算 1，commit `60c51db1`）

### 6.1 症状与最小复现

`build/optfuzz/repro-unroll-trip.qma`：

```quelmara
fn main() {
    let mut i = 1
    let mut s = 0
    while i <= 9 { s = s + i / 9  i = i + 1 }
    print(s)
}
```

原始输出（`build/optfuzz/found-unroll-trip.log`）：

```
-- pre-fix stage-0 (HEAD qlm_opt.py copy) --
stdout: 4
rc=0
-- post-fix stage-0 --
stdout: 1
rc=0
-- qlmc 0a3e920a ELF --
stdout: 1
rc=0
```

即：**正确语义是 1**（只有 i=9 贡献 1），qlmc 一直正确；stage-0 修前输出 4（每次回边
多跑 3 轮，i=10..12 的 `i/9` 也各贡献 1）。

### 6.2 根因

`tools/stage0/qlm_opt.py: opt_loop_unroll` 的行程数算成 `trip = hi_v - lo`，
只对 **严格** 退出条件成立：

- `while i < hi` / `for i in lo..hi` 降级为 `jcc ge i hi End`（退出条件 `i >= hi`），
  ivar ∈ [lo, hi)，`trip = hi - lo` ✅；
- `while i <= hi` 降级为 `jcc g i hi End`（退出条件 `i > hi`），ivar ∈ [lo, hi]，
  真实行程 `trip = hi - lo + 1` ❌。

少算 1 之后，`(hi_v - lo) % 4 == 0` 会被当成"整除、可无尾展开"；展开形态是
"循环头 guard + 4 份 (body, step) + 回边"，guard 每 4 轮才重新检查，于是循环总次数
变成 `4*ceil((trip+3)/4)` —— 多跑最多 3 轮，静默错值。

### 6.3 修法（失败方向安全）

```python
cc = guard[1]
if cc == "ge":
    trip = hi_v - lo            # 严格上界：ivar ∈ [lo, hi)
elif cc == "g":
    trip = hi_v - lo + 1        # `while i <= hi`：ivar ∈ [lo, hi]
else:
    # 其它退出条件（!=、==、无符号比较）不保证"等差 +1 到上界" → 不展开
    continue
```

不匹配的循环**只少展开、不错展开**；`ge` 路径逐字节不变。没有 per-bench 特判。
（`opt_strength_reduce` 同一处"上界少 1"的非负性证明经分析为**安全**：旧条件
`(hi_v-1)*mul_c < 2^62` 已隐含不会溢出到负数，故本轮**不改**它，避免无证据的改动。）

### 6.4 四格判据（13 条 assert 的夹具，`build/optfuzz/fixture-4grid.log`）

覆盖：`<=` 行程 9/13/17/12/21、非零 lo=5、polynomial 体、`<` 对照、`for` 对照、
`%`/`*` 体、负被除数、行程 10/11（2/3 mod 4）。四格全部 `run_rc=0` 且 stdout 逐字节相同：

```
== stage0/native compile_rc=0 run_rc=0 stdout: 11 5 45 4 736 5 9 9 46 637 10 2 3
== stage0/win    compile_rc=0 run_rc=0 stdout: 11 5 45 4 736 5 9 9 46 637 10 2 3
== qlmc/elf       compile_rc=0 run_rc=0 stdout: 11 5 45 4 736 5 9 9 46 637 10 2 3
== qlmc/pe        compile_rc=0 run_rc=0 stdout: 11 5 45 4 736 5 9 9 46 637 10 2 3
-- pre-fix stage-0 --
assert failed: le9: 只有 i=9 贡献 1
pre-fix run_rc=1
```

（该夹具是 13 条 assert 的完整回归源（md5 `a6c12a09…`），存档于
`build/optfuzz/stage0_unroll_trip.qma`。本任务写域不含 `tests/`，故未登记进
`CASES`/未提交到 `tests/`；**建议**后续由 Lead 把它登记为正式夹具。
随机差分工具本身已长期覆盖该形状。）

### 6.5 冷编/自举/产物影响：0 变化（`build/optfuzz/coldchain-fixed.log`）

```
s1_old (stage-0 HEAD 版编 qlmc.qma) md5 f960bba483e13bee364ce26cd70196cf  11,839,488 B
s1_new (stage-0 修复版编 qlmc.qma) md5 f960bba483e13bee364ce26cd70196cf  11,839,488 B
s1_old == s1_new : PASS
s2_old (s1_old 编 qlmc.qma)        md5 0a3e920a264520083c174bac3a8f9b7f  1,785,344 B
s2_new (s1_new 编 qlmc.qma)        md5 0a3e920a264520083c174bac3a8f9b7f  1,785,344 B
s2_old == s2_new : PASS
s2_new == s3_new : PASS（s2==s3 不动点）
s2_new == build/qlmc.exe（发布编译器）: PASS
```

结论：**修复对 `qlmc.qma` 的冷编/自举产物零影响**（`qlmc.qma`/std 里没有被该缺陷
命中的 `<=` 常量界循环），发布编译器 `0a3e920a` 不变，因此既有门禁与性能基线结论可沿用，
不需要重跑 76 项计时。受影响的是"用户程序里的 `<=` 常量界循环"这一类源码。

### 6.6 回归（真跑输出）

| 门禁 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | rc=0（793 个 Markdown，PASS） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | rc=0（105 个已知缺口 ≤ 108） |
| `python3 tools/dev/check_bad.py` | rc=0（110 个负向用例两侧按预期编不过） |
| `bash tests/run_native_tests.sh` | **169 通过 / 0 失败**（2m28s） |
| `python3 tests/elf_diff.py`（修后 stage-0 当 oracle） | **306 通过 / 4 SKIP / 0 已知红 / 0 失败**（310/310，6m27s） |
| `python3 tests/qlmc_test.py --qlmc build/qlmc_head.exe` | **777 通过 / 0 失败**（12m43s） |

## 7. 未覆盖边界（诚实清单）

- **类型/运行时**：f64（含 NaN/Inf/次正规）、聚合（struct/enum/match/aggzero）、
  字符串/IO（str、print 跨界拼接、文件）、defer、闭包、泛型模板、FFI、syscall、
  线程/parfor、map。本工具先啃"整数标量 + 访存 + 优化器交叉"这一片（历史 P0 密度最高）。
- **程序规模**：单 mutant 2–4 个 kernel、约 20–120 行；不是"大程序组合爆炸"，也不做
  跨模块 import。
- **`--pe`/`--a64`**：本轮各 100 例（主跑 600 是 ELF）；三端全覆盖的 600 例×3 格尚未跑。
- **能力分叉**：只计数不判红；**最终口径 0 例**（首跑 1 例瞬态假红已被 §2 的单次复跑
  机制滤除并单独验证 3/3 绿，见 §2）。生成器没有喂出真实"一侧能编、一侧拒绝"的形状。
- **timeout**：按任务口径单列不判红；本轮 0 例。
- **生成方式**：模板拼装 + 参数随机，不做语法级变异/反馈驱动（coverage-guided）；
  不生成非法程序做负向测试（那由 `check_bad.py` 负责）。
- **`--coverage` 的 IR 事实是粗判**：hoist 用"首个 LAB1 前有 BINI"，不是精确的优化器
  日志；unroll 的命中未进表，用 irdump 人工复核（§3.2）。
- **CI 接线**：本任务只交工具 + 报告，未改 `.github/workflows/` 或 `gate_all.py`；
  建议下一轮把 `--n 20` 冒烟接进 CI / `--n 600` 接进发布门禁（工具退出码已可判）。

## 8. 复跑命令（从零到结论）

```bash
cd <worktree>            # 基线 master 19745f0e
cp build/qlmc.exe build/qlmc_head.exe       # 冻结被测编译器（可选，--qlmc 直接给路径亦可）

# 1) 工具自测
python3 tools/dev/opt_diff_fuzz.py --selfcheck
python3 tools/dev/opt_diff_fuzz.py --n 20 --jobs 6

# 2) 主跑 600 + 三端扩展
python3 tools/dev/opt_diff_fuzz.py --n 600 --seed 0   --jobs 6 --json-out build/optfuzz/run-elf-seed0.json
python3 tools/dev/opt_diff_fuzz.py --n 100 --seed 400 --jobs 6 --pe
python3 tools/dev/opt_diff_fuzz.py --n 100 --seed 500 --jobs 6 --a64
python3 tools/dev/opt_diff_fuzz.py --n 200 --seed 600 --jobs 6 --print-in-loop

# 3) 覆盖证明
python3 tools/dev/opt_diff_fuzz.py --coverage 6 --seed 0

# 4) 修前/修后回溯（只读引用历史编译器二进制）
python3 tools/dev/opt_diff_fuzz.py --n 20 --seed 0 --only licm,cse --print-in-loop \
    --qlmc /root/Quelmara/wt-zerobar/build/qlmc.exe --no-minimize
python3 tools/dev/opt_diff_fuzz.py --n 20 --seed 5 --only scope \
    --qlmc /root/Quelmara/wt-printclob/build/qlmc.exe --no-minimize

# 5) §6 最小复现
python3 tools/stage0/qlm_cli.py build build/optfuzz/repro-unroll-trip.qma --target native -o /tmp/r && /tmp/r

# 6) 冷编链（修复对产物 0 影响）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win --no-cache -o /tmp/s1.exe
wine /tmp/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s2.exe
wine /tmp/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s3.exe
md5sum /tmp/s1.exe /tmp/s2.exe /tmp/s3.exe      # s2==s3==0a3e920a…，s1==f960bba4…
```

## 9. 附件与提交

- 工具：`tools/dev/opt_diff_fuzz.py`（本分支新增）。
- 编译器窄修：`tools/stage0/qlm_opt.py`（**单独 commit `60c51db1`**，§6；不改 `bootstrap/std/tests/VERSION`）。
- 证据日志（`build/` 已 gitignore，不提交；本机留存）：
  `build/optfuzz/run-elf-seed0.log|json`、`run-pe.log|json`、`run-a64.log|json`、
  `run-printloop.log|json`、`acceptance-1.log`、`coverage.log`、`shape-legality.log`、
  `teeth-*.log`、`found-unroll-trip.log`、`fixture-4grid.log`、`coldchain-fixed.log`、
  `repro-unroll-trip.qma`、`stage0_unroll_trip.qma`、`unroll-probe.qma`、
  `unroll-ir-evidence.txt`。
- `python3 tests/qlmc_test.py --qlmc build/qlmc_head.exe` 为后台长跑，已完成：
  `777 通过 / 0 失败`（原始日志 `/tmp/qlmc_test_dffuzz.log`）。
- `python3 tests/elf_diff.py`：`306 通过 / 4 SKIP / 0 已知红 / 0 失败`（310/310，
  原始日志 `/tmp/elf_diff_dffuzz.log`）。

## 10. 分叉清单

| 来源 | semantic | capability | timeout | 处理 |
|---|---:|---:|---:|---|
| 本轮主跑 600（ELF） | 0 | 0 | 0 | — |
| 本轮 PE 100 | 0 | 0 | 0 | — |
| 本轮 A64 100 | 0 | 0 | 0 | — |
| 本轮 print-in-loop 200 | 0 | 0 | 0 | task-101 家族已修，0 红 |
| **新发现** | 1 类（stage-0 unroll 行程，§6） | 0 | 0 | 已窄修（单独 commit），四格回归通过 |

**新发现 = 1 类**（stage-0 `opt_loop_unroll` 行程数），不是 task-101 家族；
其余全部落在"通过"或已修家族。
