# CSE-CALL-BARRIER-REPORT —— print 调用后的表达式临时值被复用（P1 静默错值）

- 任务：task-91（`helper-goal-418dd742-35`）；发现自 task-88 的对抗形状四格差分扫掠。
- 目标锚：`goal-418dd742` 的"所有 bug / 漏洞 / 缺陷全部修复"。
- 分支：`csecall`（基于 master `1c7e9f2`）；worktree `/root/Quelmara/wt-csecall`。
- 被测旧编译器（master HEAD 官方构建）：md5 `3d4f1fbacf745ba3d775f6f5e5e741c8`；
  另用 v5.59 `94e85119fc166f2665741d65f3761897`、4ff2549 的 `0b6faacb809d9477d9fb0dc1086be56f` 复核。
- 修复后编译器（官方自举链）：s1 = stage-0 编修后源码（md5 `0d12334c…`）；
  s2 = s1 编修后源码（md5 `cdd97e5ffb203e9c7347b3b313197a8a`，1,777,664 B）；
  s3 = s2 编修后源码（同 md5）→ **不动点 s2 == s3 成立**。
  独立第二链（旧官方编译器直接编修后源码）也得到同 md5 `cdd97e5f…`，
  说明旧编译器编 `qlmc.qma` 本身没有被这个缺陷污染。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 缺陷 | **静默错值**：同一纯表达式在 `print(...)` 与 `return ...` 各出现一次时，`_opt_cse` 把它合并成一个临时值，跨 print 存活却未被溢出 → 返回时读到 print 运行库改写过的 R8-R11 |
| 影响版本 | **v5.59 与 v5.60 都有**（不是 v5.60 回归）；ELF 与 PE 双后端；`--no-inline` / `--no-rec-inline` 均不能规避 |
| 最小复现 | `g1.qma`：stage-0 打 `10 30 30`，qlmc 打 `10 20 0`（rc=0，无任何诊断） |
| 修法 | `_opt_cse` 把 `OP_PRINT`/`OP_SYSCALL` 也当调用族屏障（清空 CSE 表），失败方向安全 |
| 爆炸半径（产物） | 76/76 基准产物**逐字节不变**；A64 420 个夹具 252 同 / **1 变（仅新夹具）** / 167 两侧同拒；ELF 测试 337 同 / 2 变（新夹具 + s99_now_epoch）/ 81 两侧同拒 |
| 行为 | 新夹具 PE/ELF/A64 三端与 stage-0 逐字节相同；s99_now_epoch 产物变但 stdout/rc 不变；A64 门禁 8/8 PASS |
| 门禁 | 自举不动点成立；qlmc_test / elf_diff / check_bad / check_cases / check_docs / check_frame_slots / auto_vec / tail / irdump / bench_gate / ucore 不退化（详见 §5） |

## 1. 症状与最小复现

```quelmara
// g1.qma
fn g(n: int) -> int {
    if n <= 0 { return 0 }
    let a = n * 10
    let b = g(n - 1)
    print(a + b)
    return a + b
}
fn main() { print(g(2)) }
```

| 编译器 | ELF stdout | PE stdout | rc |
|---|---|---|---|
| stage-0（参考实现） | `10 30 30` | `10 30 30` | 0 |
| qlmc v5.59 `94e85119` | `10 20 0` | 同（错） | 0 |
| qlmc v5.60 `3d4f1fba` | `10 20 0` | `10 52`（PE 的错法） | 0 |
| 修复后 `cdd97e5f` | `10 30 30` | `10 30 30` | 0 |

- 变体 `print(a + b); return a + b + 1` → 旧 qlmc `10 21 1`（应为 `10 31 32`）。
- 把 `a + b` 先存进局部 `let c = a + b; print(c); return c` → **旧 qlmc 也正确**
  （命名变量有帧槽；缺陷只命中"编译器临时值"）。
- 非递归同形（`fn leaf(n) { let a = n*10; let b = n+1; print(a+b); return a+b }`）
  在最小复现里被常量折叠/内联消掉，没有暴露；递归版把它带回 IR。

## 2. IR 证据（`qlmc irdump`）

修复前（旧编译器）`g` 的内联副本：

```text
28  ADD  dst=19(r8)  a=13  b=15      ; t = a + b（被 CSE 选中）
29  PRINT dst=0      a=19            ; print(t) —— 运行库链改写 R8
30  NOP
31  MOV  dst=9(r14)  a=19            ; return t  ← 读到被改写的 r8
```

修复后（本补丁）：

```text
28  ADD  dst=19(r8)  a=13  b=15
29  PRINT dst=0      a=19
30  ADD  dst=20(r8)  a=13  b=15      ; 调用之后重新计算，不再复用跨调用的临时值
31  MOV  dst=9(r14)  a=20
```

寄存器层面的根因链：
1. `OP_PRINT` 在发射期 `_to_reg(fc, RAX, 值)` + `call RT_PINT`；
2. `RT_PINT`（x86 ELF `__print_i64`）内部 `call RT_I64FMT`，`__i64_fmt`
   直接使用 **R8/R9/R10/R11**（反汇编见 §6）；
3. `_alloc` 的"跨调用"前缀计数 `cp[]` 只收 `OP_CALL/OP_CALLRT/OP_CALLIAT/
   OP_CALLR/OP_CALLV/MEMCPYN/MEMMOVEN/ZERON/COPY/RETAGG(+ARG≥2)`，
   **漏了 `OP_PRINT`/`OP_SYSCALL`**；
4. 于是跨 print 的临时值 `crosses == 0`，被分到 R8-R11（临时值池），
   不被溢出到帧槽，print 返回后该寄存器是垃圾。

一层是"优化做了跨调用的值复用"，另一层是"分配器没把 print 当调用"。
两者叠加才有本缺陷；任何单独一层的修复都能收口（见 §4 的取舍）。

## 3. 修法

`bootstrap/qlmc/qlmc.qma` 的 `_opt_cse`：在原有"基本块边界清表"的判据里补
`OP_PRINT` 与 `OP_SYSCALL`，即凡是内部真的发 `call`（或 `syscall` 清
RCX/R11）的指令，都不再跨它复用表达式结果：

```quelmara
if ins.op == OP_LAB || ins.op == OP_JMP || ins.op == OP_JZ ||
   ins.op == OP_JNZ || ins.op == OP_JCMP || ins.op == OP_JCMPI ||
   ins.op == OP_JCMPVLEN || ins.op == OP_JCMPSTR ||
   ins.op == OP_PRINT || ins.op == OP_SYSCALL {
    keys.clear()
    vals.clear()
}
```

失败方向安全：只**少做**一种跨调用的复用（同一表达式在调用两侧各算一次），
不改变任何语义；不新增 opcode/帧槽/寄存器压力。

### 3.1 为什么不在 `_alloc` 的 cp[] 清单直接补 PRINT/SYSCALL

先按"根因是分配器"的方案实现并实测：把 `OP_PRINT`/`OP_SYSCALL` 加进
`_alloc` 的 `cp[]` 屏障后，**76/76 个基准的 ELF 产物全部改变**（每个 +22~33 B），
A64 有 **224/252** 个产物改变 —— 因为测试夹具里大量 assert/print 在函数中段，
所有跨 print 的临时值都改走溢出/非易失寄存器。语义上安全，但那要求重跑
全量性能门禁与 A64 全量行为门禁，且与"非匹配产物逐字节不变"的合并纪律冲突。
CSE 侧收口只失去"调用两侧同一表达式"这一种复用机会，产物变化 1 个已有夹具
（`s99_now_epoch`）+ 新夹具，基准 0 变化 —— 因此取最小、可验证的修法。
`cp[]` 清单缺 `OP_PRINT`/`OP_SYSCALL` 仍是**潜在**缺陷，登记在 §7。

## 4. 回归夹具

- `tests/cse_call_barrier.qma`（新增，注册进 `tests/qlmc_test.py` CASES）：
  - `rec1`：最小复现（递归 + print + return 同表达式）；
  - `rec2`：return 同表达式 + 1；
  - `leaf`：非递归同形；
  - `call_then_print`：用户函数调用后 print 再 return 同表达式（CALL 屏障本就在，作对照）；
  - `loop_shape`：循环体内 print 后累加同一表达式；
  - `f64_cross_print`：f64 局部跨 print（XMM 路径对照）。
  - 每个输出都由 `assert` 钉住绝对值，避免"两个编译器一起错"仍判绿。
- 判据：旧编译器编该夹具 **rc=1**（PE 打 `10 52`、ELF 打 `10 20`，
  `assert failed: rec1(2)`）；修复后 PE/ELF/A64(qemu) 均 rc=0 且与 stage-0 逐字节相同。

## 5. 验证与门禁（全部实跑，修复后编译器 `cdd97e5f`）

### 5.1 自举不动点（官方链：stage-0 → s1 → s2 → s3）

| 阶段 | 产物 | 大小 | md5 |
|---|---|---|---|
| s1（stage-0 编修后源码） | `/tmp/h35/fix/s1b.exe` | 11,798,528 B | `0d12334c9dab173a29379d971752ad00` |
| s2（s1 编修后源码） | `/tmp/h35/fix/s2b.exe` | 1,777,664 B | `cdd97e5ffb203e9c7347b3b313197a8a` |
| s3（s2 编修后源码） | `/tmp/h35/fix/s3b.exe` | 1,777,664 B | `cdd97e5ffb203e9c7347b3b313197a8a` |

- `cmp s2 s3` → 相同（不动点成立）；s1 ≠ s2 属预期（stage-0 与 qlmc 的
  x86-64 发射优化不同，与本缺陷无关）。
- 旧官方编译器直接编修后源码也得到 `cdd97e5f…`（与 s2 相同），说明旧编译器
  编 `qlmc.qma` 时没有踩到本缺陷。

### 5.2 产物爆炸半径（旧 `3d4f1fba` vs 新 `cdd97e5f`）

| 语料 | 总数 | 逐字节相同 | 变化 | 两侧同拒 |
|---|---:|---:|---:|---:|
| `bench/speed/quelmara` 76 项（bench 参数：`--target elf --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`） | 76 | **76** | **0** | 0 |
| `tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`，`--target arm64` | 420 | 252 | **1**（仅新夹具 `cse_call_barrier`） | 167 |
| 同上，`--target elf` | 420 | 337 | **2**（新夹具 + `s99_now_epoch`） | 81 |

- `s99_now_epoch` 的变化是 CSE 少合并一处跨 print 表达式导致的寄存器分配差异；
  实跑 old/new 产物：stdout 逐字节相同、rc 均 0（`cmp` 日志
  `/tmp/h35/s99_old.out` vs `/tmp/h35/s99_new.out`）。
- A64 的 1 个变化仅是新夹具本身；其 old/new 产物在 qemu 下都正确
  （A64 的 `__print_i64` 只用 x0-x8，不碰 x9-x12 临时值池，所以该后端本就没有
  这个错值；CSE 少合并只让产物多一条 ADD）。
- 结论：`A64 changed = 0`（既有夹具）红线成立；基准机器码 0 变化。

### 5.3 三端与门禁

| 项 | 结果 |
|---|---|
| `tests/qlmc_test.py`（全量 CASES，PE 差分） | **756 通过 / 0 失败**（退出码 0；含新增 `cse_call_barrier`） |
| `tests/elf_diff.py`（全量，ELF 差分） | **298 通过 / 4 跳过 / 0 已知红 / 0 失败**（用例 302/302，退出码 0） |
| `bash tools/dev/run_a64_gates.sh --qlmc s2b` | **8 PASS / 0 FAIL / 0 SKIP**：a64_mem 41、a64_arch 22、a64_prologue 5、gfx 25/1 skip、ucore_parity 10、a64_str2int 48、toml_serial 64、a64_f64 44 |
| `check_bad.py` | 107 个负向用例全部按预期，41 条两侧正文逐字相同，0 已知单侧分叉 |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS：104 个已知缺口 ≤ 108（新夹具已注册，缺口不增） |
| `check_docs.py` | PASS（无过期断言 / 数字单一来源） |
| `check_frame_slots.py --qlmc s2b` | PASS：`parse` 346 槽等均在上限内 |
| `tests/auto_vec_test.py` / `auto_vec_dot_test.py` | 82 通过 / 0 失败 / 5 跳过；14 / 0 / 1 |
| `tests/test_qlmc_tail.py --compiler s2b` | 全 PASS（RET0 / 百万深尾递归 / b58 IR 无自 CALL） |
| `tests/irdump_test.py` / `bench_gate_test.py` / `unified_core_test.py` | 8/0；12/0；0/20 failed |
| task-88 对抗探针（12 文件 × 4 格） | 修复后 PE 12/12 OK、ELF 12/12 OK（修复前 adv02 两格 DIFF） |
| `diff_sweep --dir /tmp/h35/adv` | 退出码 0（全一致） |

### 5.4 全量差分复跑（独立进程，隔离 WINEPREFIX）

- `python3 tests/qlmc_test.py --qlmc /tmp/h35/fix/s2b.exe`：
  **756 通过 / 0 失败**（756 通过 / 0 失败，退出码 0；含新增夹具；日志
  `/tmp/h35/fix/qlmc_test4.log`）。
  前两次尝试分别挂起在 `t205_strcmp_branch_only` 与首个错误路径用例上：
  子进程已退出成 zombie、父进程仍阻塞在 stdout 管道 —— 是并发 wine 使用下
  wineserver 继承管道的**环境问题**（同一用例在默认前缀第 4 次跑通过），
  与编译器无关；改用默认 WINEPREFIX 重跑即完成。
- `python3 tests/elf_diff.py`（用新编译器）：**298 通过 / 4 跳过 / 0 已知红 / 0 失败**
  （用例 302/302，退出码 0；日志 `/tmp/h35/fix/elf_diff.log`）。

## 6. 反汇编证据（旧编译器编出的 `__i64_fmt`）

```asm
40017c: push   %rbp
...
40018c: mov    %rcx,%r11        ; R11 被征用
400196: mov    %rdx,%r8         ; R8 被征用
4001af: mov    %rsi,%r9         ; R9 被征用
...
4001f4: mov    %rax,%r10        ; R10 被征用
```

R8-R11 正是 `_alloc` 的临时值池，所以"跨 print 的临时值不溢出"必然读到垃圾。

## 7. 未覆盖边界与建议

1. **`_alloc` 的 `cp[]` 清单仍缺 `OP_PRINT`/`OP_SYSCALL`**：当前 lowering 在
   CSE 屏障后不再产生跨 print/syscall 的临时值，所以本缺陷不可达；但任何
   **未来的 pass/内建**若再把一个临时值的生命周期跨过 print，就会重现。
   建议在 v5.61 单独立项：把 PRINT/SYSCALL 补进 `cp[]`，**同时**重跑 76 项
   性能门禁与 A64 全量行为门禁（本报告 §3.1 已量化该方案会改 76/76 基准产物，
   不能作为顺手改动合入）。
2. `OP_SYSCALL` 的 CSE 屏障是"同类预防"，没有单独的最小复现（syscall 内建
   的调用形状目前不产生可 CSE 的跨 syscall 表达式）；已按"凡是会清寄存器池
   的指令都不许跨过复用"的口径收进来。
3. f64/XMM 临时值不受本缺陷影响：`_opt_cse` 只收整数纯算术（`_cse_ok`
   不含 `OP_FBIN`），f64 的跨调用临时值走 XMM6-15（v5.58 已有保存槽机制）。
   夹具里保留了 `f64_cross_print` 作对照。
4. 本修复只改 `_opt_cse`，不改寄存器分配；`check_frame_slots` 等结构门禁不退化。
5. 未做：把 `diff_sweep` 接入 gate_all/CI（工具本身不在任何门禁里，
   属于 task-88 报告的建议项）。

## 8. 复跑方法

```bash
cd /root/Quelmara/wt-csecall
# 官方自举链（stage-0 约 10 分钟）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1.exe
WINE=wine /tmp/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s2.exe
WINE=wine /tmp/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s3.exe
cmp /tmp/s2.exe /tmp/s3.exe && md5sum /tmp/s2.exe

# 最小复现 + 夹具
wine /tmp/s2.exe build tests/cse_call_barrier.qma --target elf -o /tmp/f.elf && chmod +x /tmp/f.elf && /tmp/f.elf
wine /tmp/s2.exe build tests/cse_call_barrier.qma --target win -o /tmp/f.exe && wine /tmp/f.exe

# 三端
python3 tests/qlmc_test.py --qlmc /tmp/s2.exe
python3 tests/elf_diff.py
bash tools/dev/run_a64_gates.sh --qlmc /tmp/s2.exe --workdir /tmp/a64gate
```
