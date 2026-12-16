# CSE-ZERO-BARRIER-REPORT —— OP_ZERO 未进分配器「跨调用」屏障（聚合零初始化静默错值）

- 任务：task-98（`helper-goal-418dd742-43`）；目标锚：`goal-418dd742` 的
  「所有 bug / 漏洞 / 缺陷全部修复」+ `docs/reports/CSE-CALL-BARRIER-REPORT.md` §7.1 遗留项。
- 分支：`zerobar`（基于 master `eb6915fa`）；worktree `/root/Quelmara/wt-zerobar`。
- 修前编译器：master `eb6915fa` 的 `build/qlmc.exe`，md5
  `0cadf0b848520317cfe031dad69ae267`，1,780,224 B。
- **状态：已完成** —— 修复、官方冷编链、全量产物 A/B、gate_all 24 项、
  A64 8 级门禁、生成物重采集全部跑完（§5/§6）。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 缺陷 | **静默错值**：`let x: Agg`（无初始化）发射的 `OP_ZERO` 内部 `call RT_ZERO`，但 `_alloc` 的 cp[]「跨调用」屏障清单漏了它；CSE 把零初始化声明前后同一纯表达式合并成一个临时值，该值留在临时池 R8 被 `__zero`（实参/循环都用 r8）清掉 |
| 影响版本 | v5.8 引入无初始化聚合声明起就有（v5.59/v5.60/v5.60.1 都有；不是本轮回归）；ELF 与 PE 双后端，A64 同结构（当前 A64 `__zero` 恰好不写 x9-x12，未暴露） |
| 最小复现 | `tests/cse_zero_barrier.qma`：应打 `23`，修前 ELF 打 `140735352588912`、PE 打 `16908008`（rc=0、无诊断） |
| 修法 | `_alloc` 的 cp[] 补 `OP_ZERO`；`_licm_has_call` 与 `_load_hoist_one` 的 callish 清单同步（三处清单保持一致） |
| 爆炸半径（产物） | 见 §5（待填）：76 项基准 / 全量夹具 ELF+PE+A64 逐字节 |
| 行为 | 新夹具三端（ELF/PE/A64）期望 stdout 逐字节相同；修前旧编译器 1 PASS / 2 FAIL（A64 恰好正确） |
| 门禁 | 见 §6（待填）：qlmc_test / elf_diff / check_* / a64 / feat / 冷编不动点 |

## 1. 症状与最小复现

`tests/cse_zero_barrier.qma` 的第 1 例（其余见夹具头注释）：

```quelmara
struct S { a: int, b: int }
fn f(n: int) -> int {
    let a = n * 10
    let b = n + 1
    let arr = [a + b, 7]   // 第一次 a+b（临时值，irdump: ADD dst=7(r8)）
    let s: S               // OP_ADDRV + OP_ZERO → call RT_ZERO
    return a + b + s.a     // CSE 把第二次 a+b 合并成"复用临时值 7"
}
fn main() { print(f(2)) }
```

| 编译器 | ELF stdout | PE stdout | rc |
|---|---|---|---|
| 修前 `0cadf0b8` | `140735352588912`（每次运行都变） | `16908008` | 0 |
| 修后 `build/qlmc.exe`（新） | `23` | `23` | 0 |

对照：把 `let s: S` 去掉（`tests/cse_zero_barrier.qma` 第 5 例）修前/修后都打
`23` —— 说明不是 CSE 本身错，而是「跨 OP_ZERO 的临时值没有溢出」。

## 2. IR 证据（`qlmc irdump`，修前）

```text
  5  ADD   dst=7(r8)   a=2  b=4  imm=0     ; 数组字面量里的 a+b
  ...
 13  ADDRV dst=14(r8) a=0  b=0  imm=3
 14  ZERO  dst=0(  -  ) a=14 b=0 imm=16    ; ← 内部 call RT_ZERO，写 r8
 ...
 19  ADD   dst=15(r9)  a=7  b=18 imm=0     ; `a+b` 没有再算，直接读 vreg 7
```

临时值 7 的活跃区间跨 ZERO，但 `crosses==0`（cp[] 没把 ZERO 当调用），
被分到 r8；`__zero` 先把地址 `mov r8, addr` 再 `add r8,16`，值被覆盖。

## 3. 修法

| 位置 | 修改 |
|---|---|
| `_alloc` 的 cp[]（`qlmc.qma` 约 :21388） | 条件补 `ins.op == OP_ZERO`，并在注释里写明 `_emit_ir` 的 OP_ZERO 分支发 `call RT_ZERO` |
| `_licm_has_call`（约 :19203） | 清单补 `OP_ZERO`（注释自称"清单与 `_alloc` 的 cp[] 屏障一致"） |
| `_load_hoist_one` 的 callish 扫描（约 :19466） | 同上 |

**为什么不把 `OP_ZERO` 也加进 `_opt_cse` 的 CSE 屏障**：cp[] 修好后，跨
OP_ZERO 复用同一表达式是安全的（临时值 `crosses>0` → 溢出到帧槽），
不需要牺牲这个优化。`OP_PRINT` / `OP_SYSCALL` 仍不在 cp[]（task-91 已论证
它们进 cp[] 会改 76/76 基准产物，须独立性能门禁；当前由 CSE 屏障兜住）。

## 4. 回归夹具与自测

- `tests/cse_zero_barrier.qma`：6 例（最小复现 / 三字段聚合 / 乘法形态 /
  连续两个 ZERO / 无 ZERO 对照 / 零初始化语义+数组下标）。qlmc-only
  （stage-0 不接受无初始化聚合声明）。
- `tests/cse_zero_barrier_test.py`：三端（ELF 原生 / PE+wine / arm64+qemu）
  各编译+运行两遍，判据 = 期望 stdout `23 23 60 23 23 0` 逐字节 + 两次一致
  + 无 |v|>1e9 的整数（栈垃圾特征）。缺 wine/qemu SKIP 不 FAIL。

改造自测（防假绿）：用**修前**编译器跑该脚本 → `1 PASS / 2 FAIL`
（ELF 两次运行不一致、PE 大整数、A64 通过）；修后 → `3 PASS / 0 FAIL`。

## 5. 爆炸半径（产物逐字节 A/B，实测）

口径：同一份源码、同一 cwd、同一 `-o` 命名规则，两个编译器各编一次，比
产物 sha256；两个编译器 = 修前 `0cadf0b8` vs 修后官方链 `d4d8fd85`。

| 语料 | 目标 | 产物相同 | 产物变化 | 两侧都编不出 | 单侧 |
|---|---|---:|---:|---:|---:|
| 76 项 `bench/speed/quelmara/*.qma` | ELF | **76** | **0** | 0 | 0 |
| 423 个夹具（`tests/*.qma` 286 + `tests/selfhost/*.qma` 118 + `examples/*.qma` 19） | ELF + PE + A64（共 1269 组） | **953** | **3** | 313 | 0 |

**3 个「变化」全部是本次新增的 `tests/cse_zero_barrier.qma` 自己**（3 个目标
各 1 个；ELF/PE/A64 都变 —— 正是修复生效的形态）。除它之外，
**423 个夹具 × 3 目标 = 1269 个产物里 0 个变化**。

为什么预期就是 0 变化：修法只给 cp[] 的"跨调用"计数多认一种 opcode，
只有**函数里出现 OP_ZERO** 时它的 `cp[]` 才会不同。全仓 grep
「无初始化聚合声明」= 0 命中（`let x: Agg` 不带 `=`），所以现有每个函数
的分配结果都不变；编译器自身源码同样 0 处该语法 —— 自举链上"编译器编
自己"的 IR 里也没有 OP_ZERO，因此产物只差本次补丁那几行判断本身的机器码。

原始 JSON/输入：`/tmp/h43/abtest/full.log`、`/tmp/h43/abtest/bench`。

## 6. 冷编不动点与门禁

### 6.1 官方冷编链（stage-0 → s1 → s2 → s3）

| 步骤 | 命令 | md5 | 大小 | 耗时 |
|---|---|---|---:|---:|
| s1 | `python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o s1.exe` | `d319d7ef2ead0a3dae4efdffbba7b2ff` | 11,810,304 B（stage-0 原生产物） | 10m27s |
| s2 | `wine s1.exe build bootstrap/qlmc/qlmc.qma --target win -o s2.exe` | `d4d8fd8506f944e5b1cf0b5c6e79c9c1` | 1,780,224 B | 6.6s |
| s3 | `wine s2.exe build bootstrap/qlmc/qlmc.qma --target win -o s3.exe` | `d4d8fd8506f944e5b1cf0b5c6e79c9c1` | 1,780,224 B | 5.3s |

**s2 == s3（cmp 逐字节相同）→ 冷编不动点成立。** 另：修前官方编译器
`0cadf0b8` 直接编修后源码也得到同一个 `d4d8fd85`，与 s2 互证（两条
独立链收敛到同一产物）。

### 6.1.1 rebase 到最新 master 后的第二条冷编链

基线 `eb6915fa` 之后 master 又合入了 A64 系统调用号分叉（`ffea6fcd` 等）
与生成物重生成，所以本条 rebase 到 `05aa5f6f`（提交 `e82035ba`）。冲突只在
**生成物/文档编号**：`07-gaps` 的 §7.78 已被 master 的 A64 条目占用 →
本条改为 §7.79；`docs/BACKLOG.md` / `docs/06-status.md` / `status-results.json`
取 master 版本后用生成器重生成。`bootstrap/qlmc/qlmc.qma` 的三处条件行
**自动合并、无冲突**。

rebase 后重跑官方冷编链（同命令）：

| 步骤 | md5 | 备注 |
|---|---|---|
| r1（stage-0 编 47526 行源码） | `680dc76cbeb3075aaeabc6c94699cc4b` | 11,810,304 B，10m+（共享机高负载） |
| r2（r1 编同源） | `bd6663bcc84d9017fb1dd9ea58dc1541` | 1,784,320 B |
| r3（r2 编同源） | `bd6663bcc84d9017fb1dd9ea58dc1541` | **r2 == r3 → 不动点成立** |

另：master 官方编译器（`f678bbb4`）直接编 rebase 后源码也得到同一个
`bd6663bc`，与 r2 互证。

rebase 后复跑（真实输出）：

| 项 | 结果 |
|---|---|
| `tests/cse_zero_barrier_test.py --qlmc r2` | 3 PASS / 0 FAIL / 0 SKIP（ELF/PE/A64） |
| `qlmc_test`（gate_all --only qlmc_test，r2） | PASS，766 通过 / 0 失败 / 0 跳过（3m48s） |
| `check_docs` / `check_cases --strict --max-gap 108` | rc=0 / rc=0（104 个已知缺口 ≤ 108） |
| `check_bad` | rc=0，107 个负向用例全绿（41 条两侧同文） |
| `check_static_words` / `check_frame_slots` | rc=0 / rc=0 |
| `check_std_import`（单跑） | rc=0 PASS（78 模块，25.7s） |
| `backlog_gen --check` / `backlog_status` / `gen_status_doc --check` / `check_status_doc --run-fast` | 全 rc=0 |
| A64 **9 级**门禁（含新增 `a64_exec` 执行级差分） | 9 PASS / 0 FAIL / 0 SKIP：a64_mem 41、arch 22、prologue 5、gfx 25+1SKIP、ucore 10、str2int 48、toml 64、f64 44、**a64_exec 241 / 0 / 83SKIP**（887s 高负载） |
| 产物 A/B（rebase 后，master 编译器 `f678bbb4` vs r2） | 425 个夹具 × ELF：**343 相同，唯一变化 = 新夹具自身**，81 两侧同拒，0 超时 |

> 说明：rebase 后**全量** gate_all 未复跑完（共享机 load 10–12 时 wine 竞争
> 导致 `std_import` 在 gate 的 600s 超时被误杀；单跑 25.7s PASS，属负载假红）。
> pre-rebase 基点的 gate_all 已 24/24 全绿；最终合并态的全量门禁由整合门禁
> 任务在 master 上重跑（本条已把 rebase 后能独立验证的项全部跑完）。

### 6.2 gate_all（24 项：8 main + 10 aux + 6 feat，基点 eb6915fa）

命令：`python3 tools/dev/gate_all.py --compiler /tmp/h43/chain/s2.exe --workdir /tmp/h43/gate --json-out /tmp/h43/gate/gate.json`
（gate 把 s2 装进 worktree 的 `build/qlmc.exe`，JSON 里 `compiler_md5 = d4d8fd85…`）。

**结果：24 PASS / 0 FAIL / 0 SKIP（总 17m16.2s，gate rc=0）**；分层
`main 8/8`、`aux 10/10`、`feat 6/6`。关键计数：

| 门禁 | 结果 | 耗时 |
|---|---|---:|
| docs / cases / static_words / bad | PASS ×4（`bad` 负向全绿） | 1.66 / 6.39 / 1.19 / 7.28s |
| **qlmc_test** | **762 通过 / 0 失败 / 0 跳过**（全套差分） | 8m36.2s |
| bootstrap（q1==q2 不动点） | PASS | 11.10s |
| **elf_diff** | **PASS（0 FAIL）** | 6m24.2s |
| gfx_test | PASS（25 / 0 / 1 SKIP） | 32.62s |
| aux ×10（names/origin/ledger/ledger_status/stdlib_doc/builtin_arity/op_names/status_doc/std_import/std_elf_lib） | PASS ×10 | 共 ≈47s |
| feat ×6（irdump 8 / bench_gate 12 / qlmc_tail / autovec_dot 14+1SKIP / autovec 82+5SKIP / ucore 20） | PASS ×6 | 共 ≈30s |

### 6.2.1 A64 8 级门禁（`tools/dev/run_a64_gates.sh`）

命令：`bash tools/dev/run_a64_gates.sh --qlmc /tmp/h43/chain/s2.exe --workdir /tmp/h43/a64gate`
→ **8 PASS / 0 FAIL / 0 SKIP（42.44s，rc=0）**：
a64_mem 41、a64_arch 22、a64_prologue 5、gfx 25+1SKIP（`[2b]` win 无显示的
已知环境边界）、ucore_parity 10、a64_str2int 48、toml_serial 64、a64_f64 44。

### 6.2.2 06-status / BACKLOG 生成物（源码行数变化的必做项）

`qlmc.qma` 净 +9 行（12+/3-）→ 06-status 的 selfhost 机器生成区块会真漂移。
已用生成器真跑重采集：`python3 tools/dev/gen_status_doc.py --run --tier fast`
（58.8s，8 个 fast 套件），只改 3 个 BEGIN/END GENERATED 区块 + `docs/status-results.json`；
`docs/BACKLOG.md` 由 `backlog_gen.py --write` 纯重生成（309→310：新增夹具进
B-diff 清单）。重采集后复跑：

| 命令 | 结果 |
|---|---|
| `gen_status_doc.py --check` | rc=0 PASS |
| `check_status_doc.py --run-fast` | rc=0 PASS（真漂移清零） |
| `check_docs.py` | rc=0 PASS |
| `backlog_gen.py --check` / `backlog_status.py` | rc=0 PASS / rc=0 PASS |

### 6.3 其它门禁

| 门禁 | 结果 |
|---|---|
| `check_frame_slots.py --qlmc s2` | PASS（1207 个函数；`_emit_ir` 271 / `parse` 346 / `_lower_builtin` 69 / `lex` 74，均未超 416） |
| `tests/cse_zero_barrier_test.py --qlmc s2` | 3 PASS / 0 FAIL / 0 SKIP（ELF/PE/A64） |
| 修前对照（同一脚本） | 1 PASS / 2 FAIL（ELF 两次运行不一致、PE 大整数；A64 通过） |
| `backlog_gen.py --write` | 已重生成（总数 309→310，因新增夹具进 B-diff 清单；纯生成器输出） |

## 7. 未覆盖边界

1. `OP_PRINT` / `OP_SYSCALL` **仍不在 cp[]**（CSE 屏障兜底）。若未来有 pass
   让临时值的生命周期跨过它们，同类缺陷会重现 —— 建议独立任务按
   "补 cp[] + 76 项性能门禁" 处理（task-91 §7.1 已登记）。
2. A64 的 `__zero` 当前实现恰好不写 x9-x12，所以本缺陷在 A64 上未显形；
   本次把 OP_ZERO 纳入共享的 `_alloc` 屏障后，A64 也按同一契约走（若有
   含 OP_ZERO 的 A64 函数，产物会变，行为不变）。
3. 本缺陷只在「同一纯表达式在零初始化声明前后各出现一次」的形状触发；
   CSE 白名单（ADD/SUB/MUL/AND/OR/XOR/SHL/SAR/SHR/NEG/BNOT）之外不触发。
4. 真机未测（A64 侧是 qemu-aarch64）；Windows 侧是 wine。

## 8. 复跑方法

```bash
cd /root/Quelmara/wt-zerobar
# 官方冷编链（stage-0 约 10 分钟）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/h43/chain/s1.exe
WINEDEBUG=-all wine /tmp/h43/chain/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/h43/chain/s2.exe
WINEDEBUG=-all wine /tmp/h43/chain/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/h43/chain/s3.exe
cmp /tmp/h43/chain/s2.exe /tmp/h43/chain/s3.exe && md5sum /tmp/h43/chain/s2.exe

# 回归判据（三端）
python3 tests/cse_zero_barrier_test.py --qlmc /tmp/h43/chain/s2.exe

# 全套门禁
python3 tools/dev/gate_all.py --compiler /tmp/h43/chain/s2.exe --workdir /tmp/h43/gate --json-out /tmp/h43/gate/gate.json
```
