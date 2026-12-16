# IFCONV-FIX-REPORT —— if-conversion 的 b35 2× 回归：根因与修复

> 任务：`task-44`（P0 性能回归）。分支 `ifc`，基线 master `26423c1`。
> 目标锚：`goal-418dd742` 性能不倒退。
> 结论：**b35 从 21.2ms 回到 10.6ms（C 10.6ms，1.00×）；b65 保持 −12.8%（6.8ms）；
> b62/b13 产物逐字节未变；顺带修掉 v5.58 final 在该形状上的一个静默错值。**

## 0. 摘要

| 项 | 修前（v5.58 final） | 修后（本分支） | 判据 |
|---|---:|---:|---|
| `b35_branch` min-of-5 | **21.2 / 21.2 ms** | **10.6 / 10.7 ms** | ≤ 11.0 ms ✅ |
| `b65_random_walk` | 6.8 / 7.0 ms | 6.8 / 6.9 ms | ≤ 7.3 ms、对 pre-ifconv −12.8% ✅ |
| `b62_pred_branch` | 15.5 / 15.9 ms | 15.5 / 15.6 ms | 产物逐字节相同，不变差 ✅ |
| `b13_collatz` | 139.5 / 136.5 ms | 136.7 / 135.9 ms | 产物逐字节相同，不变差 ✅ |
| 新夹具 `tests/ifconv_b35like.qma` 的 `CMOVC` | 6 条（主循环 4） | **0 条**（主循环 4×`JCMPI`） | 不再含 4×CMOVC ✅ |
| 产物 A/B（188 个） | — | **185 个逐字节相同**，3 个预期变化 | 非匹配产物不变 ✅ |
| 冷编不动点 | — | `fix2 == fix3`（sha256 `afb5ef6c…`） | ✅ |
| `check_docs` / `check_cases` / `check_bad` / `check_frame_slots` | — | 全 PASS | ✅ |

> b35 的同趟 C 为 10.6 / 11.4 ms（C 侧自身在两趟间就有 ~7% 漂移）；10.6ms
> 那趟即 **1.00× C**。判据按绝对耗时 ≤11.0ms 计，不依赖 C 的噪声。

修法是**收窄 if-conversion 的形状判据**，不是给 b35 加特判：**有 else 的两臂形式，
只要任一臂读取目标变量，就返回原分支 lowering**；无 else 的"保护增量"（b65 形状）
保留 cmov。AArch64 代码路径一行未改（`_cur_arch() != ARCH_X64` 早已短路）。

## 1. 环境与命令

| 项 | 值 |
|---|---|
| 工作树 | `/root/Quelmara/wt-ifc`（分支 `ifc`，base master `26423c1`） |
| final 编译器 | 主树 `build/qlmc.exe` 的拷贝，md5 `f410cc1c200fcefb927f310065d031e7`，sha256 `bbe54b41…`，1,601,536 B |
| pre-ifconv（unroll-only） | `/tmp/un/qlmc_new_pe.exe`（PERF-V558-VERIFY 同源），md5 `d750c089…`，sha256 `54ff30ca…` |
| 修复编译器（不动点） | `build/qlmc_fix2.exe`，sha256 `afb5ef6c637712de6dda58ad8ad2092319e31895944ed60d3b07345ae7cdca4a` |
| C 侧 | `/usr/bin/gcc` 15.2.0，`-O2`，无 `-march` |
| 机器 | Intel Xeon D-1581 @1.80GHz，24 逻辑核；共享开发机（同时有其它 agent 的任务） |
| 计时 | `run.py` 进程内纳秒、`--reps 5` 取 min-of-5；每轮校验和一致才计成绩 |
| 基准命令 | `QLMC=$PWD/build/<c>.exe WINE=$(command -v wine) python3 bench/speed/run.py --langs quelmara c --only b35_branch b65_random_walk b62_pred_branch b13_collatz --reps 5` |

构建参数取自 `Quelmara.toml`（run.py 默认）：`--target elf --heap-mb 512
--loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`。

> 注：任务书里提到的 `/root/Quelmara/wt-ifconv/build/qlmc_base.exe` 实测是
> **pre-unroll** 编译器（b35 IR 只有单份循环体、21.9ms），不是 pre-ifconv；
> 本报告一律用 `54ff30ca…`（unroll 合入后、ifconv 合入前）做修前基线。

## 2. 复现

### 2.1 性能

两趟交替（final → fix → final → fix），每趟 min-of-5，单位 ms：

| 基准 | final 趟1 | final 趟2 | fix 趟1 | fix 趟2 | C（四趟范围） |
|---|---:|---:|---:|---:|---:|
| `b35_branch` | 21.2 | 21.2 | **10.6** | **10.7** | 10.6 – 11.4 |
| `b65_random_walk` | 6.8 | 7.0 | 6.8 | 6.9 | 4.4 – 4.6 |
| `b62_pred_branch` | 15.5 | 15.9 | 15.5 | 15.6 | 8.7 – 9.0 |
| `b13_collatz` | 139.5 | 136.5 | 136.7 | 135.9 | 83.9 – 84.4 |

补充：pre-ifconv（`54ff30ca…`）同一命令：`b35 10.5`、`b65 7.8`、`b62 15.5`、
`b13 137.0`。`b62`/`b13` 再加两趟 `--reps 7`：final 16.1/15.5、137.1/135.8；
fix 15.6/15.3、136.2/135.9 —— 与 §6 的"产物逐字节相同"一致，差异全是共享机噪声。

### 2.2 IR / 反汇编证据

`wine build/qlmc.exe irdump bench/speed/quelmara/b35_branch.qma main`（修前）：

```
 28  BINI  dst=22(r8)  a=17 b=3 imm=1     ; (i & 3)
 32  BINI  dst=17(r12) a=17 b=4 imm=1     ; acc + 1
 33  CMOVC dst=17(r12) a=24 b=22 imm=17179869184   ; ← cmovne
 ... 42 CMOVC、51 CMOVC、60 CMOVC        ; M19 展开的 4 份副本各 1 条
```

修后同一函数（`build/qlmc_fix2.exe`）：

```
 30  JCMPI dst=389(  -  ) a=20 b=3 imm=3   ; (i & 3) == 0
 43  JCMPI ... 56 JCMPI ... 69 JCMPI ...   ; 4 份副本 4 条条件跳转
 80  JCMPI dst=140(  -  ) a=20 b=20000000 imm=1 ; 回边
```

即 **4×`CMOVC` → 4×`JCMPI`**，与 pre-ifconv 编译器的 IR 同形；`b65` 的 4 条
`CMOVC` 修后原样保留。产物字节也印证：`b35` 修复后的 ELF
sha256 `a0b29bd3…0115` **与 unroll-only 编译器逐字节相同**；`b65` 修复后
sha256 `2ce5008b…b128` 与 final 逐字节相同。

## 3. 根因

`b35_branch` 的热循环是

```quelmara
for i in 0..20000000 {
    if (i & 3) == 0 { acc = acc + 1 } else { acc = acc - 1 }
}
```

`acc` 是循环携带依赖。原分支的依赖链是"分支判条件 → `acc ± 1`"**1 拍**。
if-conversion 把它改成"两边都算 → `cmp` 定标志 → `cmovne` 写回"，`acc` 的
新值必须先算出来，再等条件标志做条件传送 —— **循环携带链变成 2 拍**。
M19 又把这个循环展开 4 份，于是主循环里是 4 条 `CMOVC`，每轮 4 次
"算完再等标志"，实测 10.8ms → 21.2ms（约 2×）。`b65_random_walk` 不同：
它是**无 else 的保护增量**，cmov 消掉的是 4 条数据相关分支，收益 −12.8%，
必须保留。这就是"两臂读目标要排除、无 else 保护增量保留"的实测依据。

## 4. 修法（只改 `bootstrap/qlmc/qlmc.qma`）

新增 `_ifconv_reads(fc, nid, d)`：递归判断纯表达式树里是否读了**解析后的槽号**
`d`（用 `_try_var` 比较，同名遮蔽不误判）。在 `_ifconv_try` 的
"分支值"段加入：

```quelmara
if has_else == 1 {
    // 两臂只要**任一臂读目标变量**就不转换（b35 的循环携带依赖会被 cmov 拉长）
    if _ifconv_reads(fc, tn.b, d) == 1 { return 0 }
    if _ifconv_reads(fc, ev, d) == 1 { return 0 }
    if _ifconv_pure(fc, ev) == 0 { return 0 }
} else {
    // 无 else 只认"保护增量"（b65 形状）—— 原样保留
    if _ifconv_guard_inc(fc, tn.b, tn.a) == 0 { return 0 }
}
```

失败方向安全：只**收窄**形状，判不匹配就返回 0、原 lowering 逐字节执行；
不会新增任何转换。AArch64 不经过这段（`_cur_arch() != ARCH_X64` 直接返回 0）。

## 5. 判据逐条

1. **b35 ≤ 11.0ms**：10.6 / 10.7（同趟 C 10.6 / 11.4；final 两趟 C 10.7 / 10.9）
   → 10.6ms 那趟 **1.00× C**，另一趟 C 自身变慢。✅
2. **b65 ≤ 7.3ms 且 −12% 以上**：6.8 / 6.9；对 pre-ifconv 7.8ms 是
   **−12.8% / −11.5%**（两趟），且产物与 final 逐字节相同 → 全部 ifconv 收益保留。✅
3. **b62/b13 不变差 >2%**：两者产物在修前/修后**逐字节相同**（见 §6），
   计时差异（b62 ±4%、b13 ±2%）是共享机噪声；`--reps 7` 两趟全部落在
   final 自身漂移内。✅
4. **新夹具不含 4×CMOVC**：`tests/ifconv_b35like.qma`（`both_reads` 形状 =
   b35 主循环；另有只有 then / 只有 else 读目标的两个方向）修前 **6 条 CMOVC**
   （4 + 1 + 1），修后 **0 条**；主循环 4 份副本是 4 条 `JCMPI`；
   stdout `-4096 15 3 3 4` 与 stage-0 逐字节相同。机码侧用 capstone 扫 ELF
   可执行段同样从 **6 条 `cmov*` → 0 条**（`ifconv_basic` 是 8 → 6，只少了
   两个两臂读目标的形状）。✅
5. **非匹配产物逐字节不变**：76 个基准 + 3 个 ifconv 夹具 + 109 个可单编的
   `tests/selfhost/*.qma`（另 9 个多文件/FFI 夹具两个编译器同样失败，不参与）
   共 **188** 个 ELF 产物，`--target elf --no-bounds-check` 各编一次：
   **185 个 sha256 相同**；仅 3 个不同，全部是预期命中的形状：
   `b35_branch`（回到 unroll-only 字节）、`ifconv_basic`（2 个两臂读目标形状
   回到分支，`main` 的 CMOVC 5→3，stdout 与 stage-0 相同）、
   `ifconv_b35like`（新夹具，6→0）。负夹具 `ifconv_nomatch` 相同。✅
6. **冷编不动点**：`final` 编源码 → `fix1`（`a14ea461…`）；`fix1` 编源码 →
   `fix2`；`fix2` 编源码 → `fix3`；**`fix2 == fix3`**
   （sha256 `afb5ef6c…`，1,602,560 B）。`fix1 != fix2` 是预期的：qlmc 源码自身
   含被新规则排除的两臂形状，旧编译器编它时仍会 cmov。✅
7. **门禁**：`check_docs` PASS（735 个 Markdown）；`check_cases --strict
   --max-gap 108` RATCHET PASS（108 ≤ 108，新夹具已进 `CASES`，未新增缺口）；
   `check_bad` PASS（107 个负向用例）；`check_frame_slots` PASS（1137 个函数，
   `_emit_ir` 244 槽等）。✅

## 6. 顺带发现：v5.58 final 在同一形状上**静默错值**（本修复一并消除）

最小复现：

```quelmara
fn else_reads(c: bool) -> int {
    let mut x = 5
    if c { x = 3 } else { x = x - 1 }
    return x
}
// print(else_reads(true))  → 期望 3
// print(else_reads(false)) → 期望 4
```

| 编译器 | 输出 |
|---|---|
| stage-0 / unroll-only（pre-ifconv） | **3, 4**（正确） |
| **v5.58 final**（md5 `0fe26360…` 的发布编译器同样复现） | **1, 5**（错） |
| 本修复 | **3, 4** |

IR 证据（`qlmc irdump` 优化后）：final 的 `else_reads` 里
`CMOVC dst=2 a=1 b=4`，但全函数只有 `CONST dst=5=3`，**vreg 4 没有任何定义**
（lowering 阶段存在 `MOV 4,5`，优化后消失）。即条件传送读的是垃圾寄存器；
实测 true 分支拿到 1、false 分支拿到 5。触发形状：**bool 变量条件 +
then 臂是字面量 + else 臂读目标变量**。新规则把整个"两臂读目标"类都排除，
已经无法再走到这条 CMOVC 路径，因此该静默错值随之消失。

**边界**：本任务只修 if-conversion 的形状判据，没有继续追优化 pass 里
"读—改—写目标的 CMOVC 与真值 MOV 生命周期"的根因；剩余仍会生成 CMOVC 的
两类形状（两臂都不读目标的 `x = a : b`、无 else 保护增量）在负向/正向夹具与
b65 上输出正确，但没有穷举证明。建议 Lead 把本条登记进 v5.58 的
known-issues，并考虑后续给 `CMOVC` 补一条"真值临时值必须定义"的 IR 断言。

## 7. 未做 / 边界

1. 未跑 `tests/qlmc_test.py` 全量（707 例，数小时）、`tests/elf_diff.py` 全量
   （268 例）、`tools/dev/gate_all.py` 全套、76 项全量性能门禁 —— 交给 Lead
   合并后统一跑。本报告覆盖的是 4 个性能项 + 188 个产物 A/B + 4 级门禁。
2. 只改 x86-64 的鞋形状；AArch64 未动。
3. 两臂都不读目标的 if/else 仍走 cmov（`choose`、`slot_target`、字面量分支等
   正向形状保留）；else-if 链、`&&`/`||`、两变量比较本来就不在形状里。
4. `b62`/`b13` 的 1.8×/1.6× 差距与 if-conversion 无关（条件含 `%`、分支值含
   `/`，`_ifconv_pure` 从未匹配），本轮没有改善也没有回归。
5. 测量环境是共享开发机，b62 单趟有 4% 级漂移；结论以产物逐字节相同 + 多趟
   交替为准。

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-ifc
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe        # final（修前）
cp /tmp/un/qlmc_new_pe.exe build/qlmc_unrollonly.exe            # pre-ifconv（修前）

# 性能（修前 / 修后）
QLMC=$PWD/build/qlmc.exe WINE=$(command -v wine) \
  python3 bench/speed/run.py --langs quelmara c \
  --only b35_branch b65_random_walk b62_pred_branch b13_collatz --reps 5

# 修复编译器与不动点
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma -o build/qlmc_fix1.exe
wine build/qlmc_fix1.exe build bootstrap/qlmc/qlmc.qma -o build/qlmc_fix2.exe
wine build/qlmc_fix2.exe build bootstrap/qlmc/qlmc.qma -o build/qlmc_fix3.exe
sha256sum build/qlmc_fix2.exe build/qlmc_fix3.exe                # 必须相同

# 新夹具 CMOVC 数（修前 6 → 修后 0）
wine build/<c>.exe irdump tests/ifconv_b35like.qma both_reads | grep -c CMOVC

# 门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/check_frame_slots.py
```
