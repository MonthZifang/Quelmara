# OPT-DIFF-FUZZ-V2-REPORT —— 差分模糊 v2（f64/聚合形状）+ 命中并修复无载荷 enum 字面量载荷未清零（task-117）

- 任务：`task-117`（helper-goal-418dd742-63）；目标锚 goal-418dd742「所有 bug / 漏洞 / 缺陷全部修复」+
  RELEASE v5.61「优化器差分模糊作为常备工具继续猎捕残余静默错值」。
- 工作树：`/root/Quelmara/wt-dffuzz2`（分支 `dffuzz2`，已 rebase 到 master `a6e62245`）。
  全部实测在验证基 `5e3293c4`（v5.61.1）上完成；两基之间仅差 `docs/reports/THREE-END-MERGE-VERIFY.md` /
  `docs/reports/F64-ELF-TEST-FIX-REPORT.md` / `tests/f64_elf_test.py`(+4) —— 不含本修复相关文件，结论不受影响。
- 编译器：修前 `build/qlmc.exe` md5 `0a3e920a264520083c174bac3a8f9b7f`（1,785,344 B，= master 发布态）；
  修后 `de7f36313bebf96cf0210f5ad7cd3297`（1,785,856 B，官方冷编链 stage-0 → s1 → s2，`s2 == s3`）。
- 性质：**工具扩展 + 缺陷猎捕 + 窄修**。除缺陷修复外不改编译器/std；不改 VERSION。
- 原始产物：`/tmp/dffz2/`（三格实跑日志与 JSON、旧编译器基线）、`/tmp/ab/`（产物 A/B）、`/tmp/probe/`（最小复现）。

---

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 生成器扩展 | 新增 4 个形状 `f64arith` / `f64loop` / `aggstruct` / `aggenum`（f64 四则比较/to_int/print、f64 不变量跨 print、struct 全/缺省字段+比较、enum 载荷+match） |
| 生成器确定性 | `--selfcheck` **PASS（30 seeds 逐字节相同）**；`--emit` 两进程 30 例 `diff -r` 为空 |
| **命中的真实缺陷** | **无载荷 enum 字面量当"值"用时的载荷字未清零** → `x == Enum.Variant` 的整块 16B `memcmp` 读栈残值 → **假阴性**；**三端（ELF/PE/A64）一致错、静默错值** |
| 缺陷证据（同一 600 例语料） | 修前编译器 `0a3e920a`：**semantic 19 / 600**（19 例**全部**含 `aggenum`）；修后 `de7f3631`：**semantic 0 / 600** |
| 修后三格实跑 | ELF **600 pass / 0 semantic**；PE（wine）**300 pass / 0**；A64（qemu）**100 pass / 0** |
| 修复 | `bootstrap/qlmc/qlmc.qma` 的 `_lower_expr` `E_ENUMCTOR` 分支补"无载荷变体载荷字清零"（+26 行，与 v5.61 在 `_lower_into_agg` 的同名修法对齐） |
| 回归夹具 | 新增 `tests/enum_literal_eq.qma`（9 条 assert + print；进 `tests/qlmc_test.py` CASES）；修前 qlmc ELF rc=1 打在 assert 上，修后三端与 stage-0 逐字节相同 |
| 自举不动点 | 官方冷编链 stage-0 → s1 → s2 → s3：**s2 == s3**（md5 `de7f3631…`） |
| 产物爆炸半径 | ELF 431 夹具（343 同 / **7 变** / 81 两侧都拒）；A64 431 夹具（245 同 / **7 变** / 179 两侧都拒）；7 个变化项**同一张清单**，全部是 enum 字面量形状；6 个既有变化夹具的**运行输出 ELF/A64 都逐字节不变**（新夹具按设计变化） |
| **性能门禁承接** | 76 个用例 `bench/speed/quelmara` 的 ELF 产物旧/新编译器 **76/76 逐字节相同** ⇒ `PERF-HEAD-AEF4BCB6` / `PERF-R2` 的性能结论可直接沿用；本次修复不触碰任何基准形状 |
| 门禁 | `check_docs` / `check_bad`(110/110) / `check_frame_slots` / `check_static_words` PASS；`check_cases --strict --max-gap 108` PASS（105 ≤ 108）；**`qlmc_test` 通过 781 失败 0**；**`elf_diff` 通过 308 SKIP=4 失败 0**（§6） |
| 台账 | 本分支**未改** `docs/06-status.md` / `docs/BACKLOG.md` / `docs/status-results.json`（写域外）；合并后需要一次生成器刷新（`backlog_gen --write` + `gen_status_doc --run --tier fast`），见 §8 |

---

## 1. 工具扩展（`tools/dev/opt_diff_fuzz.py`）

### 1.1 新增形状（每例随机抽 2–4 个 kernel 拼装；全部参数走 `self.rng`）

| kernel | 覆盖的内容 | 为什么必须补 |
|---|---|---|
| `f64arith` | `0.5 * q + k` 派生 f64、`+ - * /`、六种比较、一元负、`to_int`、`print(f64)`、循环携带 f64 累加 | XMM 分配/生命周期类 P0（task-27 的"f64 局部跨循环静默错值"）没有任何随机搜索器 |
| `f64loop` | 循环内 f64 不变量在 `print` 之后使用（clobber 家族 f64 版）、`while v >= big` 阈值跨循环 | 历史 P0「LICM 外提值跨 print」的 f64 形状 |
| `aggstruct` | struct 全字段/缺省字段字面量、字段读/写、struct 形参/返回、`==`/`!=` 结构比较、`4294967296` 大整数字段、循环内 struct 局部 | aggzero（聚合缺省字段未清零）与结构比较假阴性的常备判据 |
| `aggenum` | 无载荷 + 单载荷（`Circle(r: int)`）enum、`match` 各分支、循环内重新赋值后 match、载荷相等比较 | **本次命中缺陷的形状**；aggzero 类在 enum 赋值/表达式路径上的残余 |

实现要点：
* kernel 返回值类型扩展到 `f64`（`RET_TY`）；`main` 里 f64 / int 分开累加再 `print`（同一行里混类型加法两侧都不合法）；
* 聚合声明（`struct St` / `enum Sh` + 辅助 `fn`）**按需一次**注入到 module 头（同一次 mutant 里 `aggstruct` 与 `aggenum` 同时被抽中不会重复声明）；
* 形参仍是 `q: int`（实参从 `main` 的 `w` 传入，保证不是编译期常量），f64 由 `0.5 * q` 派生 —— 避免常量折叠把形状抹掉。

### 1.2 生成器确定性（同 seed 可复现）

```bash
python3 tools/dev/opt_diff_fuzz.py --selfcheck                 # PASS（30 seeds 逐字节相同）
rm -rf /tmp/e1 /tmp/e2
python3 tools/dev/opt_diff_fuzz.py --emit /tmp/e1 --n 30 --seed 5
python3 tools/dev/opt_diff_fuzz.py --emit /tmp/e2 --n 30 --seed 5
diff -r /tmp/e1 /tmp/e2 && echo EMIT-SAME                     # 空 diff
```

### 1.3 冒烟（每形状 6–12 例，两侧都判合法）

```
f64arith   6 例 3.7s   0 both_reject / 0 semantic
f64loop    6 例 2.9s   0 / 0
aggstruct  6 例 4.5s   0 / 0
aggenum    6 例 4.1s   0 / 0
混合 12 例            pass 12 / both_reject 0 / capability 0
```

---

## 2. 命中的缺陷（P0 级：静默错值，三端一致）

### 2.1 最小复现（三端一致，`/tmp/probe/min3.qma`）

```quelmara
enum Sh { Dot, Circle(r: int) }

fn pick(e: Sh) -> int {
    return match e {
        Sh.Dot => 0
        Sh.Circle(r) => r
    }
}

// 先把栈帧烘脏：这些带载荷字面量的 16 字节区域会覆盖随后被调函数的栈区
fn dirty(n: int) -> int {
    let a = Sh.Circle(r: n + 101)
    let b = Sh.Circle(r: n + 102)
    let c = Sh.Circle(r: n + 103)
    let d = Sh.Circle(r: n + 104)
    let e = Sh.Circle(r: n + 105)
    return pick(a) + pick(b) + pick(c) + pick(d) + pick(e)
}

fn cmp() -> bool {
    let mut e = Sh.Circle(r: 9)
    e = Sh.Dot
    return e == Sh.Dot        // 期望 true
}

fn main() {
    print(dirty(3))
    print(cmp())
    print(cmp())
}
```

| 编译器 | ELF | PE（wine） | A64（qemu） |
|---|---|---|---|
| stage-0（语义 oracle） | `530 true true` | — | — |
| qlmc **修前** `0a3e920a` | `530 false false` | `530 false false` | `530 false false` |
| qlmc **修后** `de7f3631` | `530 true true` | `530 true true` | `530 true true` |

> 只调用 `cmp()` 而不先 `dirty()` 时，字面量所在的栈区碰巧为 0，缺陷**不显形** —— 这正是它活到今天的原因：
> `tests/aggeq_defaults.qma` 只比**两个变量**（初始化/赋值路径都清零），从未比过"变量 vs 字面量"。

### 2.2 根因（IR 证据）

`qlmc irdump min3.qma cmp`（修前）：

```
  6  ADDRV  dst=6(r8)  a=0  b=0  imm=1     ; e 的地址
  7  CONST  dst=7(r9)  a=0  b=0  imm=0
  8  STORE  dst=0(-)   a=6  b=7  imm=8     ; e.tag = 0        （赋值路径：两字都写）
  9  CONST  dst=8(r9)  a=0  b=0  imm=0
 11  STORED dst=8(r9)  a=6  b=0  imm=8     ; e.payload = 0
 12  ADDRV  dst=12(r8) a=0  b=0  imm=3     ; **字面量** Sh.Dot 的临时区域
 13  CONST  dst=13(r9) a=0  b=0  imm=0
 14  STORE  dst=0(-)   a=12 b=13 imm=8     ; 只写了 tag —— 载荷字没写
 ...
 20  CONST  dst=19(s4) a=0  b=0  imm=16    ; memcmp 长度 = 16（tag + 载荷整块）
 24  CALLRT dst=20(r8) a=0  b=0  imm=12    ; RT_MEMCMP
 26  CMPI   dst=22(r9) a=20 b=148 imm=0    ; == 0 ?
```

enum 的槽是 **16 字节（`[tag][载荷]`）**，结构比较按整块 `memcmp`。`qlmc` 有**两条**枚举字面量降级路径：

| 路径 | 代码位置 | v5.61.1 前状态 |
|---|---|---|
| `let x = E.V` / `x = E.V`（初始化/赋值） | `_lower_into_agg` 的 `E_ENUMCTOR` 分支 | ✅ v5.61 已补"无载荷变体载荷字清零"（§7.6b / aggzero） |
| **字面量当表达式值**（比较操作数、实参、`return` 值） | `_lower_expr` 的 `E_ENUMCTOR` 分支 | ❌ **只写 tag**（本轮修的缺口） |

帧槽由 `_st_units` 单调分配、**不保证为零** → 只写 tag 时载荷字保留栈残值 → `x == E.V` 假阴性。
这与 `docs/07-gaps.md` §7.6b / aggzero（`docs/reports/QLMC-AGGZERO-REPORT.md`）是**同一个坑的第三个入口**：
两条降级路径共享"开一块 16B 区域"的约定，但清零只加在了其中一条。

修后同一函数（`ir=35`）：字面量区域（`imm=3`）现在是**两字都写** ——

```
 12  ADDRV  dst=12(r8) a=0  b=0  imm=3
 13  CONST  dst=13(r9) a=0  b=0  imm=0
 14  STORE  dst=0(-)   a=12 b=13 imm=8     ; tag = 0
 15  CONST  dst=14(r9) a=0  b=0  imm=0
 17  STORED dst=14(r9) a=12 b=0  imm=8     ; payload = 0（本轮新增）
```

### 2.3 修复（`bootstrap/qlmc/qlmc.qma`，+26 行）

在 `_lower_expr` 的 `E_ENUMCTOR` 分支补 `else`：无载荷变体时 `CONST 0` + `ADDRF +8` + `STORE`
（与 `_lower_into_agg` 的同名分支逐条对应）。失败方向安全：**只会多两条 store**，不会少写。

```quelmara
        } else {
            // v5.61.1（task-117，差分模糊 v2 命中）：枚举字面量当"值"用时，
            // 无载荷变体也必须把载荷字显式清零（与 _lower_into_agg 的 v5.61 修法对齐）。
            let z = _vnew(fc)
            fc.vty.set(z, TY_INT)
            _ir_emit(fc, OP_CONST, z, 0, 0, 0)
            let a1 = _vnew(fc)
            fc.vty.set(a1, TY_INT)
            _ir_emit(fc, OP_ADDRF, a1, a0, 0, 8)
            _ir_emit(fc, OP_STORE, 0, a1, z, 8)
        }
```

---

## 3. 回归夹具 `tests/enum_literal_eq.qma`（新增，进 CASES）

* 9 条 `assert` 钉住语义（不依赖 stage-0 oracle）：变量赋值后比字面量、字面量当实参、字面量当 return、
  字面量 vs 字面量、不同变体、载荷变体同/异载荷、`match` 分支；
* 开头 `dirty(3)` 把栈帧烘脏 —— 修前**三端稳定复现**（不是靠运气：ELF/PE/A64 都实测过）；
* 修前 qlmc：ELF `rc=1`（`assert failed: 无载荷 enum 字面量当比较操作数：载荷字必须清零`），PE/A64 输出 `false`；
  修后三端 stdout 与 stage-0 **逐字节相同**（golden：`1236 true true true true true false true true false false false true false 4294967396 11 enum_literal_eq ok`）。

登记位置：`tests/qlmc_test.py` 的 `CASES` 末尾（2 元组，PE+ELF 双格自动覆盖）。

---

## 4. 三格实跑计数（修后编译器 `de7f3631`）

```bash
# ELF 默认格
python3 tools/dev/opt_diff_fuzz.py --n 600 --seed 11 --jobs 6 --work /tmp/dffz2/elf --no-minimize
# PE 格（stage-0 --target win vs qlmc --target pe，wine 跑）
python3 tools/dev/opt_diff_fuzz.py --pe  --n 300 --seed 11 --jobs 4 --work /tmp/dffz2/pe  --no-minimize
# A64 格（stage-0 native oracle vs qlmc arm64，qemu 跑）
python3 tools/dev/opt_diff_fuzz.py --a64 --n 100 --seed 11 --jobs 4 --work /tmp/dffz2/a64 --no-minimize
```

| 格 | 例数 | pass | semantic | capability | timeout | both_reject | harness_error | 耗时 | 日志 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ELF | 600 | **600** | 0 | 0 | 0 | 0 | 0 | 113.5 s | `/tmp/dffz2/elf.log` |
| PE（wine） | 300 | **300** | 0 | 0 | 0 | 0 | 0 | 80.4 s | `/tmp/dffz2/pe.log` |
| A64（qemu） | 100 | **100** | 0 | 0 | 0 | 0 | 0 | 23.5 s | `/tmp/dffz2/a64.log` |

### 4.1 同一语料的"修前 vs 修后"对照（证明 19 例分叉就是本缺陷）

```bash
python3 tools/dev/opt_diff_fuzz.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe \
    --n 600 --seed 11 --jobs 6 --work /tmp/dffz2/elf_old --no-minimize   # 修前编译器
```

| 编译器 | pass | **semantic** | 分叉分布 |
|---|---:|---:|---|
| 修前 `0a3e920a` | 581 | **19** | 19/19 **全部含 `aggenum`**（另有 autovec/store/bits/cse/f64… 的混合 mutant） |
| 修后 `de7f3631` | **600** | **0** | — |

修前分叉落盘：`/tmp/dffz2/elf_old/fail/m000559.qma` 等 19 个（每个都只差一处 `true → false`，
即某条 `x == 无载荷变体` 的结构比较）。

---

## 5. 修复验证

### 5.1 三端最小复现与夹具

见 §2.1 / §3（修前三端 `false`，修后三端 `true`，与 stage-0 一致）。

### 5.2 自举不动点（官方冷编链）

```bash
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/probe/s1.exe   # 591.4 s
wine /tmp/probe/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/probe/s2.exe           # -j4
wine /tmp/probe/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/probe/s3.exe           # -j4
cmp /tmp/probe/s2.exe /tmp/probe/s3.exe && echo FIXPOINT
```

| 产物 | md5 | 字节 |
|---|---|---:|
| s1（stage-0 编本树） | `d3cb26d085ccdd544ffb886a8b4fcf42` | 11,843,072 |
| s2（s1 编自己） | `de7f36313bebf96cf0210f5ad7cd3297` | 1,785,856 |
| s3（s2 编自己） | `de7f36313bebf96cf0210f5ad7cd3297` | 1,785,856 |

**s2 == s3** ✓（s2 已装成工作树 `build/qlmc.exe` 供全部实跑使用）。

### 5.3 门禁（工作树内真实输出）

| 门禁 | 结果 |
|---|---|
| `check_docs.py` | PASS（797 个 Markdown） |
| `check_bad.py` | PASS（110/110；41 条两侧同文） |
| `check_frame_slots.py` | PASS（lex 74 槽 / parse 346 槽，余量 342/70） |
| `check_static_words.py` | PASS（std 66 槽 + qlmc 19 个 SW_*） |
| `check_cases.py --strict --max-gap 108` | **RATCHET PASS**：105 个已知缺口 ≤ 108 |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **通过 781 / 失败 0**（新夹具两条判据都 PASS；见 §6） |

### 5.4 产物爆炸半径（旧 `0a3e920a` vs 新 `de7f3631`，逐字节）

| 目标 | 夹具数 | SAME | **CHANGED** | 两侧都拒 | 单侧失败 |
|---|---:|---:|---:|---:|---:|
| ELF（`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`） | 431 | 343 | **7** | 81 | 0 |
| A64（同一批） | 431 | 245 | **7** | 179 | 0 |

变化的 7 个用例（两目标**同一张清单**，全部含 enum 字面量）：

```
tests_enum_literal_eq.qma        <- 本轮新增夹具（按设计变化）
tests_scope_blocks.qma
tests_selfhost_s7_aggfn.qma
tests_selfhost_s84_struct_pop.qma
tests_selfhost_s90_enum_ret.qma
tests_t14.qma
tests_t156_interp_enum.qma
```

6 个既有变化夹具的**运行输出**旧/新各跑一遍：ELF 与 A64 都是 `rc=0` 且 stdout **逐字节相同**
（多出的两条 store 不改变语义）；新夹具按设计由 `false` 变 `true`。
A64 侧 `BOTH_REJECT` 179 个用例是 A64 后端本就未支持的能力边界（与本次改动无关，旧/新一致）。

### 5.5 性能回归门禁承接（全量基准基准产物）

```bash
# 用旧（0a3e920a）与新（de7f3631）编译器各编一遍 bench/speed/quelmara/*.qma → --target elf，逐字节比
bash build/ab_bench.sh      # 结果 /tmp/ab/bench/result.txt
```

| 口径 | 76 个用例 bench ELF 产物 |
|---|---|
| 逐字节相同 | **76 / 76** |
| CHANGED | **0** |

76 个用例基准没有任何一条使用 enum/聚合字面量，修复只在这条路径上多出两条 `store` → **产物零变化**，
因此性能回归门禁可以沿用 `PERF-HEAD-AEF4BCB6`（合入态三臂隔离 −0.8%、b9 −10.6%、无 >3% 退化）的结论。

---

## 6. 全量套件（`qlmc_test` / `elf_diff`）

```bash
XDG_RUNTIME_DIR=/tmp/xdg python3 -u tests/qlmc_test.py --qlmc /root/Quelmara/wt-dffuzz2/build/qlmc.exe
# -> 通过 781 失败 0      （日志 /tmp/dffz2/qt.log，79,570 B）

XDG_RUNTIME_DIR=/tmp/xdg python3 -u tests/elf_diff.py
# -> 通过 308 SKIP=4 KNOWN-RED=0 失败 0（用例 312/312）   日志 /tmp/dffz2/elf_diff.log
```

| 套件 | 结果 | 说明 |
|---|---|---|
| `tests/qlmc_test.py` | **通过 781 / 失败 0** | 修复编译器 `de7f3631` 跑全量 CASES（PE+ELF 双格）；新夹具 `enum_literal_eq` 两条判据都 PASS：`qlmc 产物是 PE32+ AMD64（10752 B）` + `与 stage-0 输出逐字节相同（108 B, rc=0）`；`grep -c "\[FAIL\]"` = **0** |
| `tests/elf_diff.py` | **通过 308 / SKIP=4 / KNOWN-RED=0 / 失败 0**（312/312） | 比 stage-0 native 与 qlmc ELF 的**运行输出** + rc；新夹具 `enum_literal_eq: 逐字节一致（108 字节, rc=0）`；`grep -c "\[FAIL\]"` = **0** |

另跑了一轮 **clobber 家族 + 新形状**（`--print-in-loop`，f64/聚合四个 kernel，120 例）：**120 pass / 0 semantic**
（日志 `/tmp/dffz2/clob.log`）—— 说明新形状在"循环内 print"这条历史 P0 高发路径上也没有残余分叉。

---

## 7. 未覆盖边界

* 随机生成器仍**不覆盖**字符串/IO、线程/parfor、defer、闭包、泛型、map；这些区域的历史缺陷继续靠
  `tests/` 夹具与专项门禁。
* f64 形状只用可精确折叠的字面量（`0.5/1.25/2.25/3.5/…` 与 `q` 的乘积），不生成 `inf/nan/次正规`
  与 `f64_parse` —— 那些有 `tests/a64_f64.qma` / `tests/f64_elf.qma` 专项判据。
* 聚合只覆盖 int 字段 struct 与单载荷 enum（qlmc 本版不支持聚合字段/多载荷 enum，属 §7.74 能力缺口）。
* `--a64` 格只跑 100 例；A64 执行级全量扫描（`a64_exec_sweep`）由三端门禁任务覆盖，本轮未重跑。
* PE 格用 wine 跑，stderr 噪声不比（与工具既有口径一致）；PE 侧 `assert` 失败的 rc 传播受 wine 影响，
  判据以 stdout 差分为主。

## 8. 合并与台账（给 Lead）

1. 本分支 3 个 commit：工具扩展、缺陷修复（qlmc.qma + 夹具 + CASES）、本报告。合并顺序无依赖。
2. **合并后需要一次台账刷新**（本分支按写域纪律未改）：`python3 tools/dev/backlog_gen.py --write` 与
   `python3 tools/dev/gen_status_doc.py --run --tier fast`。本分支实测 `backlog_gen --check` 为 FAIL
   （qlmc.qma +26 行、`tests/` +1 源文件 → 枚举与行号漂移），`gen_status_doc --check` 结构档 PASS 但
   采集戳停在 `88518af6`。
3. `docs/07-gaps.md` 建议在 §7.6b/aggzero 条目补一条：**"无载荷 enum 字面量当值用（比较/实参/return）时
   载荷字只在 `_lower_into_agg` 清零、`_lower_expr` 漏写 → 结构比较假阴性（三端）；v5.61.1 已修，
   夹具 `tests/enum_literal_eq.qma`"**。该文件当前在 task-116 写域内，故未改。
4. 与在飞任务写域关系：本分支改 `bootstrap/qlmc/qlmc.qma`（`_lower_expr` 的 `E_ENUMCTOR` 分支，
   ~13038 行附近），与 task-114（内联）、task-116（A64 `_a64_str_off`/syscall 表）**不同区域**；
   `tests/qlmc_test.py` 与 task-114 同为 CASES 追加，文本冲突按"两边新增都保留"处理。
