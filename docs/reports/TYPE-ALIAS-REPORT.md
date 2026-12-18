# TYPE-ALIAS-REPORT —— 类型关键字自举一致性（`i64` / `byte` / `-> void`）+ `u64`/`f32` 缺口登记

> 任务：`task-38`（2026-12-18 UTC；目标锚 `goal-ce423fa6`「系统修复历史遗留缺陷
> 与坑 / 所有 bug 修复」+ 自举一致性：qlmc 应能编 stage-0 能编的语言子集）。
> 分支：`typealias`（worktree `/root/Quelmara/wt-typealias`，基 master
> `c281877b` = v5.65.3 prep）。**本报告所有数字来自实跑，未手写。**
>
> 基线编译器：`ddf3c9b0ec9a4b3b647e1354def68bcb`（1,965,568 B，v5.65.3 自举点，
> 主树 `build/qlmc.exe` 同 md5）；本分支编译器：`6ede1055fb7a5abe0c1e29acb1f84695`
> （1,966,592 B；`q1 == q2 == q3`，见 §4.1）。

## 0. 结论

| 探针（同一份源码） | 修前 qlmc（`ddf3c9b0`） | 修后 qlmc（`6ede1055`） | stage-0 | 判定 |
|---|---|---|---|---|
| `let x: i64 = 7` | rc=2 `line 2: 未知类型 i64` | rc=0，输出 `7` | rc=0，输出 `7` | ✅ 修 |
| `struct S { v: byte }` / `let b: byte = 300` | rc=2 `未知类型 byte` | rc=0，输出 `7` | rc=0，输出 `7` | ✅ 修 |
| `fn g() -> void { … }` | rc=2 `line 1: 未知类型 void` | rc=0，运行输出 `1` | rc=0，运行输出 `1` | ✅ 修 |
| `let x: u64 = 7` | rc=2 `未知类型 u64` | rc=2 `暂不支持 64 位无符号类型 u64（…§7.74）` | rc=0 | 🟡 真缺口（只给明确诊断，登记 §7.74） |
| `let x: f32 = 1.5` | rc=2 `未知类型 f32` | rc=2 `暂不支持 32 位浮点类型 f32（…§7.74）` | rc=0 | 🟡 真缺口（同上） |

- 新增夹具 `tests/pit3_type_alias.qma`（71 B stdout）进 `CASES` 差分档；
  stage-0 PE / stage-0 native(ELF) / qlmc PE(wine) / qlmc ELF / qlmc A64(qemu)
  **五路 stdout 逐字节相同**（§4.2）。
- 既有源码零影响：**76/76** bench ELF 产物、**76/76** bench PE 产物与基线
  编译器逐字节相同；抽样 7 个既有夹具 × 3 端（win/arm64/elf）产物也逐字节
  相同（§4.3）。
- 自举不动点：**q1 == q2 == q3 == `6ede1055`**（§4.1）。
- 轻门禁：`check_cases --strict --max-gap 108` PASS（108 ≤ 108，未新增缺口）、
  `check_docs` PASS（848 个 Markdown）、`elf_diff` 子集 4/4 PASS（用例总数
  354 → **355**）（§4.4）。
- **未跑**：全量 `qlmc_test` / 全量 `elf_diff` / `gate_all` —— 当时主树正由 lead
  跑 v5.65.3 发布门禁、另一路在跑 win 全量套件，wine 并发会互相拖红；留给
  合入门禁按项目惯例复跑（§6 有命令，§7 已如实标注）。

## 1. 背景：文档承诺 vs qlmc 实现

`docs/02-language.md` §3 把宽度整数写成 `u8 u16 u32 u64 i8 i16 i32 i64`，
§8 的派生表还把 `byte` 与整数并列；但 qlmc 的 `_type()`
（`bootstrap/qlmc/qlmc.qma:2484`）只有 v3.91 补的 6 种窄类型
（`u8/u16/u32/i8/i16/i32`）：

| 关键字 | stage-0（参考实现） | qlmc 修前 | 根因 |
|---|---|---|---|
| `i64` | `CTYPE["i64"] = "int64_t"`（`qlm.py:5741`） | `未知类型 i64`（rc=2） | 等宽别名从来没接（v3.91 只接窄类型） |
| `byte` | `CTYPE.get(name, "int64_t")` 兜底 → **int64** | `未知类型 byte`（rc=2） | 同上；参考实现里它也不是窄类型 |
| `-> void` | 接受；与"无返回标注"等价 | `未知类型 void`（rc=2） | `TY_VOID` 内部早就有，`_type()` 不认返回位 |
| `u64` | 真 `uint64_t` | `未知类型 u64`（rc=2） | qlmc 无无符号 64 位语义 |
| `f32` | 真 32 位 `float` | `未知类型 f32`（rc=2） | qlmc 无 32 位浮点（v5.59 注释已明确"不别名成 f64"） |

同一类缺陷上一次的同型收口是 v5.59 的 `float` 别名（§7.74 表），当时的结论是
"别名是既定口径，只是类型解析器漏了"——本次的 `i64`/`byte`/`-> void` 完全同型。

## 2. `byte` 在参考实现里是什么（为什么别名成 `int` 而不是 `u8`）

先钉住 Oracle 的语义（stage-0 三个后端各跑一遍，同一份源码）：

```quelmara
let mut x: byte = 200
x = x + 100        // 300（若真是 u8 应回绕到 44）
let mut y: byte = 250
y = y + 10         // 260
let z: byte = 5
z = z - 10         // -5（若真无符号应回绕）
let v = vec[byte].new(2)
v.push(300)        // 读回 300
```

| 后端 | 输出 |
|---|---|
| stage-0 `--target win`（wine） | `300 / 260 / -5 / 300` |
| stage-0 `--target native`（C） | `300 / 260 / -5 / 300` |
| stage-0 `--target arm64`（qemu） | `300 / 260 / -5 / 300` |

对照：同一形状把 `byte` 换成 `u8` 后，stage-0 与 qlmc 都截断
（200+100→44、250+10→4、5−10→251、push(300)→44）。
所以**参考实现里的 `byte` 是 int64 别名（8 字节、无截断），不是 u8**——
根因是 `qlm.py` 的 `CTYPE.get(name, "int64_t")` 兜底（`byte` 不在 CTYPE 表里）。

差分门禁的 Oracle 是 stage-0，因此 qlmc 只能按 **`byte` → `TY_INT`** 对齐；
若未来决定把 `byte` 收紧成 `u8`，必须 **stage-0 与 qlmc 同时改**并迁移本夹具，
否则差分门禁会红（这条已写进 `07-gaps.md` §7.74 与夹具头注释）。

**已知边界**：参考实现把 `[]byte` 特判成 `QlmBuf`（按字节寻址的网络缓冲），
而 qlmc 的 `byte` = `int` 意味着 `[]byte` = `[]int`（8 字节字，与 `[]int` 同布局）。
本仓当前 **0 处**使用 `byte` 类型关键字（`grep` 全仓 `.qma` 只命中注释与
`mem_load8` 的断言文案），所以这条边界目前不可观测；一旦将来 std/net 用
`[]byte`，需要按 QlmBuf 语义单独对齐（报告 §7 风险 1）。

## 3. 改法（只动类型解析，不动 IR / codegen）

| 位置 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma:2401` | 新增 `_ret_type(p, pos)`：当前 token 是 `void` 时消费并返回 `TY_VOID`，否则回落 `_type()` |
| `:4702` / `:5626` | 顶层 `fn` 与闭包两处 `P_ARROW` 后的返回类型解析改走 `_ret_type` |
| `:2495` | `_type()`：`i64 → TY_INT` |
| `:2502` | `_type()`：`byte → TY_INT`（注释写明 §2 的 Oracle 证据与"若收紧成 u8 需两侧同改"） |
| `:2507` / `:2510` | `u64` / `f32` 从"未知类型"改成明确诊断，指向 `07-gaps.md` §7.74 |

- 没有新 opcode / 新开关 / 新运行库；没有碰 IR、寄存器分配、发射器。
- `TY_VOID` / `TY_INT` 都是既有类型码，所以**所有既有源码的产物不变**（§4.3）。
- `let x: void` / `fn f(a: void)` 仍走 `_type()` 报"未知类型 void" —— 两编译器
  都拒绝这类写法（只是正文不同），不属类型系统缺口；`_ret_type` 只为返回位放开。

## 4. 验证

环境：`Linux 7.0.0-44-generic x86_64`、Intel Xeon D-1581 @1.80GHz / 24 核、
wine-10.0、qemu-aarch64 10.2.1、gcc 15.2.0；改期 loadavg 2.4–3.0（主树有
v5.65.3 门禁在并行，故本报告的判据全部是**产物字节相等 / 差分**，不用墙钟）。

### 4.1 自举不动点

```bash
cp /root/Quelmara/Quelmara/build/qlmc.exe build/base.exe   # ddf3c9b0
wine build/base.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_q1.exe
wine build/qlmc_q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_q2.exe
wine build/qlmc_q2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_q3.exe
```

| 产物 | md5 | 大小 | 编译耗时（编译器自报） |
|---|---|---|---|
| `build/base.exe`（基线） | `ddf3c9b0ec9a4b3b647e1354def68bcb` | 1,965,568 B | — |
| `build/qlmc_q1.exe` | `6ede1055fb7a5abe0c1e29acb1f84695` | 1,966,592 B | 5.27 s（进程内） |
| `build/qlmc_q2.exe` | **同上** | 同上 | 5.16 s |
| `build/qlmc_q3.exe` | **同上** | 同上 | 5.06 s |

**q1 == q2 == q3**（第一次用新源码编出来即稳定；+1024 B 来自 `_ret_type`
与诊断/注释字符串）。sha256(q2) = `ee47f610aeb0754daec50b3d4ae696a8
22ab0f6aff6f123f1d6f8974cce2f461`。

并发度无关：`wine build/qlmc_q2.exe build bootstrap/qlmc/qlmc.qma
--target win -j1 -o build/q_j1.exe` 的产物 md5 同为 `6ede1055…`（1,966,592 B），
与默认 `-j4` 的 q2 逐字节相同 —— 本改没有引入并行不确定性。

### 4.2 新夹具三端 + stage-0 五路一致

`tests/pit3_type_alias.qma` 覆盖：i64 局部/算术/形参/返回/struct 字段/
vec 元素/与 int 混写；byte 局部/形参/返回/struct 字段/vec 元素 + **不截断**
语义（300→300、400、256）;`-> void` 顶层函数与闭包。

```bash
# 修前：rc=2
wine build/base.exe   build tests/pit3_type_alias.qma --target elf -o /tmp/old.elf
#   → qlmc: line 24: 未知类型 i64   （rc=2）
# 修后：rc=0
wine build/qlmc_q2.exe build tests/pit3_type_alias.qma --target elf   -o /tmp/new.elf
wine build/qlmc_q2.exe build tests/pit3_type_alias.qma --target win   -o /tmp/new.exe
wine build/qlmc_q2.exe build tests/pit3_type_alias.qma --target arm64 -o /tmp/new.a64
python3 tools/stage0/qlm_cli.py build tests/pit3_type_alias.qma --target native -o /tmp/s0
```

| 路 | stdout 长度 | stdout md5 | rc |
|---|---|---|---|
| stage-0 PE（wine） | 71 B | `a155ef7aa38c210ea7b81831d94ac477` | 0 |
| stage-0 native（ELF） | 71 B | 同上 | 0 |
| qlmc PE（wine） | 71 B | 同上 | 0 |
| qlmc ELF | 71 B | 同上 | 0 |
| qlmc A64（qemu） | 71 B | 同上 | 0 |

stdout（17 行，逐字节相同）：
`7 / 22 / 42 / 42 / 300 / 400 / 256 / 300 / 300 / 12 / 260 / 4 / 305 / void ok / 42 / 9 / type alias ok`。

CASES 风格的 PE 差分（stage-0 PE vs qlmc PE，stdout+rc 逐字节）在 4 条夹具上
全部相同：`pit3_type_alias` 71 B、`t49_width` 9 B、`t85_narrowstore` 15 B、
`pit2_float_alias` 36 B（`SAME`）。

### 4.3 既有源码产物零变化

```bash
# 76 项 bench（ELF）
for src in bench/speed/quelmara/*.qma; do
  wine build/base.exe   build "$src" --target elf -o /tmp/old/$b.elf
  wine build/qlmc_q2.exe build "$src" --target elf -o /tmp/new/$b.elf
  cmp /tmp/old/$b.elf /tmp/new/$b.elf
done
```

| 面 | 结果 |
|---|---|
| 76 项 bench ELF 产物 | **76/76 逐字节相同** |
| 76 项 bench PE 产物 | **76/76 逐字节相同**（两编译器都能编） |
| 76 项 bench A64 产物 | 两编译器**同样拒绝**（rc=2 `RT_34` 运行库未落地，见下注） |
| 抽样既有夹具 × 三端（`t49_width` / `t85_narrowstore` / `pit2_float_alias` / `examples/fib` / `s15_bitops` / `s6_vec` / `s8_map`） | **21/21 逐字节相同**（win/arm64/elf 各端） |
| `pit3_type_alias` | 基线编译器 **rc=2**（旧产物不存在）；新编译器三端 rc=0 —— 预期差异，是本修复的唯一产物面 |

> 说明：76 项 bench 都用到 `now_ns`，A64 侧该运行库例程（`RT_34`）尚未落地，
> 基线/新版在 `--target arm64` 上**同样** rc=2、诊断逐字相同（不是本改引入的
> 差异，属既有平台边界）。所以 A64 的"产物零变化"用上面 7 个可编 A64 的
> 既有夹具补证（7/7 逐字节相同）。

### 4.4 门禁（轻量）

```bash
python3 tools/dev/check_cases.py --strict --max-gap 108   # RATCHET PASS：108 <= 108
python3 tools/dev/check_docs.py                           # PASS（848 个 Markdown）
cp build/qlmc_q2.exe build/qlmc.exe                       # elf_diff 默认路径（build/ 已 ignore）
python3 tests/elf_diff.py pit3_type_alias t49_width t85_narrowstore pit2_float_alias
#   → 4 通过 / 0 跳过 / 0 已知红 / 0 失败（用例 4/355）
```

`elf_diff` 总数 354 → **355**，即新夹具已被 CASES 解析自动纳入 ELF 差分门禁；
`qlmc_test` 的 CASES 总数同步 +1。

## 5. `u64` / `f32`：为什么只登记不别名

| 候选做法 | 后果 | 结论 |
|---|---|---|
| `u64 → int` | `u64` 的 `>`/`/`/`%`/`>>` 全变有符号；`0xFFFFFFFFFFFFFFFF` 被当 -1 比较/相除 | **静默错值**，违反"宁可拒绝不可静默改语义"的既定纪律 |
| `f32 → f64` | 精度/舍入/`to_str` 全部改变（v5.59 注释已定"不认 f32"） | 同上 |
| 真实现 `u64` | 需要无符号 64 位比较（seta/setb）、`div`（无符号）、逻辑右移、无符号格式化，x86 与 A64 两套发射器都要加，且要 stage-0 逐位对拍 | 属**新能力**，超出本轮窄修；已作为真缺口写进 §7.74 |

改后诊断（rc=2，正文明确、可定位）：

```
qlmc: line 1: 暂不支持 64 位无符号类型 u64（参考编译器支持；见 docs/07-gaps.md §7.74）
qlmc: line 1: 暂不支持 32 位浮点类型 f32（参考编译器支持；见 docs/07-gaps.md §7.74）
```

## 6. 复跑清单（合入门禁用）

```bash
# 1) 自举不动点（§4.1）
wine build/base.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_q1.exe
wine build/qlmc_q1.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_q2.exe
wine build/qlmc_q2.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_q3.exe
md5sum build/qlmc_q{1,2,3}.exe          # 期望三条同为 6ede1055…

# 2) 新夹具五路（§4.2）
python3 tests/elf_diff.py pit3_type_alias

# 3) 轻门禁（§4.4）
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py

# 4) 合并树全量门禁（由 lead 在干净树上跑）
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --json-out /tmp/gate_v66/summary.json
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
```

## 7. 未覆盖与风险

1. **`[]byte` 的 QlmBuf 语义**：参考实现把 `[]byte` 特判成按字节寻址的网络缓冲，
   qlmc 的 `byte = int` 使 `[]byte` 变成 8 字节字的 `[]int`。当前仓库 0 处使用
   `byte` 关键字，故不可观测；将来 std/net 上 `[]byte` 时需要单独任务对齐。
2. **`byte` 的最终语义**：本轮按 Oracle（int64）对齐。若团队决定把 `byte`
   收紧成 `u8`，必须 stage-0 + qlmc + `pit3_type_alias` 同时改，否则差分红。
3. **全量套件未在本分支跑**：`qlmc_test` 全量 / `elf_diff` 全量 / `gate_all`
   留给合入门禁（当时主树 v5.65.3 门禁与 win 全量在并行，wine 并发会导致
   假红，不符合"缺件记 SKIP 不假绿"的另一面）。本报告只声称已跑的 4 条
   CASES 子集、elf_diff 子集与产物字节判据。
4. **`let x: void` 的诊断正文**与 stage-0 不同（两编译器都拒绝，属诊断风格，
   不在本轮范围）。
