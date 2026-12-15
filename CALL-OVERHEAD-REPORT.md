# CALL-OVERHEAD-REPORT —— task-48 递归调用开销：独立验证与收尾

> 分支 `callrep`（基于 master `484e29d`）；本报告只做**验证**，不改编译器源码。
> 工作树 `/root/Quelmara/wt-callrep`；产物 `/var/tmp/callrep/`。
> 计划树 `tree-65525703db6821a3`；task-48（owner `finish48`）。
> 代码来源：合并提交 `c38227f`（`c010bd2` 无 defer 的 return 变量不 pin + `ADD slot;RET slot`
> 死往返消除；`c52f565` A64 安全门 + 夹具）。

## 0. 结论（先看这里）

| 验收项 | 结论 | 关键数字 / 证据 |
|---|---|---|
| 逐指令证据 | ✅ | `push/pop r12` 消失；`ADD slot;RET slot` 的 store+load 消失；每帧栈占用两侧都是 **80 B** |
| b3/b77 性能 ≥10% | ✅ | 两趟 min-of-5：b3 **−16.6% / −17.0%**，b77 **−18.0% / −19.7%**（另一套隔离基线：−17.2% / −16.1%） |
| b36/b57 不退化 >2% | ✅ | b36 +1.4%/+1.9%（**产物逐字节相同**，纯噪声）；b57 −1.9%（callopt 口径）/ −29.0%（其中大部分来自已合并的内联 v1） |
| `tests/call_overhead.qma` 与 stage-0 | ✅ | ELF / PE stdout+stderr+rc 逐字节相同；A64 qemu stdout 也相同 |
| 深栈不提前爆栈 | ✅ | 4 MB 栈上限二分：新 65410–65439 层、旧 65425–65478 层（ASLR 抖动 ±0.1%）；逐帧都是 80 B |
| 冷编 stage2==stage3 | ✅ | stage1 = stage2 = stage3，md5 `219c6d0a…` / sha256 `e329489b…` |
| check_docs / check_cases / check_bad | ✅ | docs PASS；cases `108 <= 108` RATCHET PASS；bad **107/107** PASS |
| qlmc_test（全量） | ✅ | **PASS=720 FAIL=0**（EXIT:0）；日志 `/var/tmp/callrep/qlmc_test2.log` |
| x86 非匹配产物逐字节不变（≥300） | ❌ | ELF 204/485 相同（+ 附加夹具 17 = **221 < 300**）；PE 198/485。196/218 个差异产物**行为 100% 同旧**，但"≥300 逐字节相同"这条按字面**未达** |
| **A64 482 夹具产物逐字节不变** | ❌ **FAIL** | **121/485 个 A64 产物变字节**，且 `tests/s_tail_ret0.qma` 在 A64 上**编译失败**（rc=2）；根因是 `c52f565` 的安全门谓词写错（详见 §5） |

**一句话**：x86-64 的调用开销削减真实有效、行为正确；但 **A64"安全门"没有做到产物不变**，
task-48 的第 3 条验收（A64 产物逐字节不变）**不成立**。根因已定位到一行谓词，并已用
"临时修正编译器"复现验证（未改仓库源码，见 §5）。

---

## 1. 编译器与基线

| 角色 | 路径 | 体积 | md5 | sha256 | 说明 |
|---|---|---:|---|---|---|
| **新编译器** | `build/qlmc.exe` | 1,726,464 | `219c6d0ae7ee7033336e6473d4b87eb4` | `e329489b786f3f11f823b47282e653a852d393399b92c0371cbee018706c03a8` | 主树 `build/qlmc.exe` 复制；HEAD 源码冷编**不动点** |
| 基线 1（master~1） | `/var/tmp/callrep/qlmc_base.exe` | 11,298,304 | `fb15c8984ec53ed24ddc417a17c743b1` | `df131198ef45e747c2ad6ed4512cf2fdeba097e2b28e82a7033d92eb74da8f95` | `e1f71b6`（`c38227f` 的第一父，pre-callopt、pre-inline）源码用 stage-0 冷编 |
| 基线 2（隔离基线） | `/var/tmp/callrep/qlmc_iso_q.exe` | 1,725,440 | `c01033d599220b6ea010de068a3c9157` | `b3bc3cf5c79c52f41ca974fa3bac545d0f3f7bbecbf2063d4618f6a84c7225b8` | HEAD 源码**只回退 callopt 三处改动**（临时工作树 `/var/tmp/callrep/wt-iso`），用新编译器编出 |

- 基线 2 是"同一编译器、只差 callopt 源码"的最干净对照；基线 1 用于复现 Lead 提到的历史期望值。
- 冷编不动点（`wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o stage2.exe`，
  再用 stage2 编 stage3）：三者 md5 全为 `219c6d0ae7ee7033336e6473d4b87eb4`，
  sha256 全为 `e329489b786f…03a8`。即给定 `build/qlmc.exe` 已经是 HEAD 源码的不动点。

## 2. 逐指令证据（objdump）

夹具 `bench/speed/quelmara/b3_recursion.qma`（b77 同形，只差 `cmp $0x1`），`--target pe`；
`objdump -d` 定位到递归函数 `fib`（两版都在 `0x140001b30`）。

| 位置 | 旧（master~1 基线） | 新（HEAD） | 差异 |
|---|---|---|---|
| 序言 | `push rbx` `push r12` `push rbp` `mov rbp,rsp` `sub rsp,0x30` | `push rbx` `push rbp` `mov rbp,rsp` `sub rsp,0x38` | 少保存/恢复 `r12`；帧槽 48→56 B，**每层总栈占用仍是 80 B** |
| base 分支（`n<2`） | `mov rbx,r12` `mov r12,rax` | `mov rbx,rax` | 返回值变量不再 pin 到 `r12`，少 2 条 `mov` |
| 第二个递归调用后 | `mov rax,-0x8(rbp)` `mov -0x8(rbp),rax` | （无） | `ADD slot;RET slot` 的 store/load 死往返消失（结果留在 `RAX`） |
| 尾声 | `mov rbp,rsp` `pop rbp` `pop r12` `pop rbx` `ret` | `mov rbp,rsp` `pop rbp` `pop rbx` `ret` | 少 `pop r12` |

原始反汇编（节选，b3，PE VA）：

```asm
; 旧 0x140001b30
140001b30: 53                    push   %rbx
140001b31: 41 54                 push   %r12
140001b33: 55                    push   %rbp
140001b34: 48 89 e5              mov    %rsp,%rbp
140001b37: 48 81 ec 30 00 00 00  sub    $0x30,%rsp
...
140001b4b: 49 89 dc              mov    %rbx,%r12      ; base 返回值 pin
140001b4e: 4c 89 e0              mov    %r12,%rax
...
140001b88: 48 89 85 f8 ff ff ff  mov    %rax,-0x8(%rbp) ; ADD 结果 store
140001b8f: 48 8b 85 f8 ff ff ff  mov    -0x8(%rbp),%rax ; RET 前 load（死往返）
...
140001ba1: 48 89 ec              mov    %rbp,%rsp
140001ba4: 5d                    pop    %rbp
140001ba5: 41 5c                 pop    %r12
140001ba7: 5b                    pop    %rbx
140001ba8: c3                    ret

; 新 0x140001b30
140001b30: 53                    push   %rbx
140001b31: 55                    push   %rbp
140001b32: 48 89 e5              mov    %rsp,%rbp
140001b35: 48 81 ec 38 00 00 00  sub    $0x38,%rsp
...
140001b49: 48 89 d8              mov    %rbx,%rax      ; 直接返回变量，不再 pin
...
140001b7c: 48 03 85 f0 ff ff ff  add    -0x10(%rbp),%rax ; 结果就在 RAX
140001b83: e9 06 00 00 00        jmp    0x140001b8e     ; 直接去尾声，无 store/load
...
140001b8e: 48 89 ec              mov    %rbp,%rsp
140001b91: 5d                    pop    %rbp
140001b92: 5b                    pop    %rbx
140001b93: c3                    ret
```

逐调用节省（b3：`C(30)=2·F(31)−1=2,692,537` 次调用；base 叶子 ≈ 50 %、内部节点 ≈ 50 %）：

| 来源 | 每条调用省下的指令 | 命中比例 | 加权 |
|---|---|---:|---:|
| `push r12` + `pop r12` | 2 | 100 % | 2.0 |
| base 分支两条 `mov` | 2 | ≈50 % | ≈1.0 |
| `ADD` 结果的 store+load | 2 | ≈50 % | ≈1.0 |
| **合计** | | | **≈4.0 条/调用** |

实测每调用耗时：b3 旧 9.46 ms → 3.51 ns/call；新 7.58–7.89 ms → 2.82–2.93 ns/call；
**每调用省 ≈0.6 ns**（3 GHz 量级约 1.8 周期）。b77（`C(25)=242,785`）旧 0.81–0.85 ms →
3.34–3.49 ns/call，新 0.68–0.69 ms → 2.80–2.86 ns/call，同量级。
函数静态体积：旧 121 B（`0x1b30..0x1ba8`）→ 新 100 B（`0x1b30..0x1b93`）。

## 3. 性能（min-of-5 × 两趟；`bench/speed/ab_compare.py`，ABBA 四趟）

口径：`--langs quelmara`（ELF 本机直跑，qlmc 用 wine），`--reps 5`，四趟 ABBA；每侧取两趟
min（= min-of-10）。校验和两侧一致；差值 = 候选/基线 − 1。

### 3.1 对基线 1（master~1，历史期望值口径）

| 基准 | 趟 | 基线 min (ms) | 新 min (ms) | 比值 | 差 |
|---|---|---:|---:|---:|---:|
| `b3_recursion` | 1 | 9.463 | 7.858 | 0.830 | **−17.0%** |
| `b3_recursion` | 2 | 9.458 | 7.889 | 0.834 | **−16.6%** |
| `b77_rec_fib` | 1 | 0.847 | 0.680 | 0.803 | **−19.7%** |
| `b77_rec_fib` | 2 | 0.846 | 0.694 | 0.820 | **−18.0%** |

与合并提交声明的 −17.6 % / −18.5 % 一致（在共享开发机的 ±2% 噪声带内）；
两条基准都 **≥10%** 判据。

### 3.2 对基线 2（隔离基线 = HEAD 只回退 callopt，归因最干净）

| 基准 | 基线 min (ms) | 新 min (ms) | 比值 | 差 | 产物 |
|---|---:|---:|---:|---:|---|
| `b3_recursion` | 9.158 | 7.580 | 0.828 | **−17.2%** | 异 |
| `b77_rec_fib` | 0.810 | 0.679 | 0.839 | **−16.1%** | 异 |
| `b36_call` | 8.439 | 8.557 | 1.014 | +1.4% | **同** |
| `b57_pow_mod` | 119.966 | 117.715 | 0.981 | −1.9% | 异 |

- `b36_call` 产物逐字节相同，+1.4% 是纯噪声（< 2% 判据）。
- `b57_pow_mod` 对 master~1 是 −29.0%（171.2→121.6 ms），对隔离基线只有 −1.9 %；前者主要来自
  已合并的**内联 v1**（task-49），不是本次 callopt，报告里拆开写，避免归因错误。
- 结论：b3/b77 的收益可完整归因到 callopt 两处改动；b36/b57 无 >2% 退化。

## 4. 判据复核

### 4.1 `tests/call_overhead.qma`（task-48 夹具）

| 口径 | stdout | stderr | rc |
|---|---|---|---|
| qlmc ELF vs stage-0 `--target native` | 逐字节相同 | 逐字节相同 | 0 / 0 |
| qlmc PE vs stage-0 `--target win` | 逐字节相同 | 逐字节相同 | 0 / 0 |
| qlmc A64（qemu-aarch64）vs stage-0 ELF | 逐字节相同 | — | 0 |

期望输出（夹具注释里写死）：`610, 610, 1973, 15, 2000, 2001, 2000, 33, 301, 7, call-overhead-ok`。
覆盖：同形双调用递归（`fib_plain(15)=610`、调用数 `1973`、深度 `15`）、非尾递归深栈
（`deep_count(2000)=2000`、调用数 `2001`）、无 defer / 有 defer 两种 `return <变量>` 出口
（`7` 而非 `999`）。夹具已在 `tests/qlmc_test.py` 的 `CASES` 注册。

### 4.2 深栈深度

- 两侧每层栈占用都是 **80 B**：旧 `3×push(24) + sub 0x30(48) + ret addr(8) = 80`；
  新 `2×push(16) + sub 0x38(56) + ret addr(8) = 80`（帧槽从 48 调到 56，正好抵消）。
- 4 MB 栈上限 + 二分（`/var/tmp/callrep/deep_depth.py`）：新 `65410–65439` 层、隔离基线
  `65425–65478` 层、master~1 基线 `65406–65407` 层。同一二进制重复测量有 ±30–70 层抖动
  （ASLR），三者同带；**没有因序言改动提前爆栈**。
- 夹具内 `deep_count(2000)` 的实跑深度 2000 通过。

### 4.3 x86-64 产物 A/B（策略：iso 基线 vs 新编译器）

夹具宇宙：`bench/speed/quelmara/*.qma` + `tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`
= **485 个 .qma（478 个带 `fn main`）**。Lead 提到的 482 是 v5.58 时的集合口径；当前仓库多出
task-49/50/51 新增夹具，故按全量 485 做（差异远大于 3 个，不影响结论）。

| 目标 | 夹具 | 逐字节相同 | 变化 | 两侧同拒 | rc 不一致 |
|---|---:|---:|---:|---:|---:|
| ELF（`--target elf`） | 485 | **204** | 196 | 85 | 0 |
| PE（`--target pe`） | 485 | **198** | 218 | 69 | 0 |
| 附加夹具 ELF（`bench/*.qma`、`tools/*.qma`、`tests` 子目录、`fixtures/**`，212 个） | 212 | 17 | 37 | 158 | 0 |
| **ELF 合计** | 697 | **221** | 233 | 243 | 0 |

- **"非匹配产物逐字节不变（≥300）"按字面未达**：ELF 逐字节相同 204（主集合）+17（附加）= **221**。
  原因不是"没验"，而是这次改动的作用域比夹具匹配口径宽：`S_RETURN` 的"无 defer 的
  `return <变量>` 不 pin"同样作用在**编译器自动注入的运行时 helper**（`abs/max/min`、
  `str_*`、`__i64_fmt` 等）上，而这些 helper 本身大量以 `return <变量>` 结尾。
  证据：最小夹具 `fn main() { print(1) }`（不触发任何 helper 形状）两侧产物**逐字节相同**
  （sha256 `4e1926e6…`）；`examples/hello.qma` 一类的差异则出现在 `0x1b30` 起的
  `abs/max/min` 等 helper（旧 `push r12`、新 `push rbx;push rbp`）。
- **变化产物逐一实跑**（`/var/tmp/callrep/ab_fixtures.py`，变更产物两侧各跑一次）：
  - PE：**218/218** 个变化产物 stdout + rc 与旧一致；
  - ELF：**196/196** 个变化产物 stdout + rc 与旧一致（其中 `t164_sendall`、`t165_recvtimeout`、
    `t174_peer_ip` 首次因夹具**固定端口 18094–18097 的 TIME_WAIT 顺序复用**出现 rc 0 vs 3；
    用 `unshare -n` + `ip link set lo up` 的全新网络命名空间复跑，两侧 stdout+rc 逐字节相同：
    `t164 0/0`、`t165 0/0`、`t174 2/2`，确认不是编译器差异）。
  - 附加夹具：37/37 变化产物行为一致。
- 完整"变化夹具"清单见附录 B。**注意**：这里的"变化"只表示字节变化，不代表错值；
  ELF 196 + PE 218 个变化产物全部有上述实跑证据（0 个未验证）。

### 4.4 A64 产物逐字节不变 —— **FAIL**

同一批 485 个夹具、iso 基线 vs 新编译器，`--target arm64`：

| 结果 | 数量 |
|---|---:|
| 逐字节相同 | 117 |
| **字节变化** | **121** |
| 两侧同拒 | 246 |
| **rc 不一致（新编译器编译失败）** | **1**：`tests/s_tail_ret0.qma`（iso rc=0 / 新 rc=2） |

- 121 个变化产物在 `qemu-aarch64` 下 **stdout+rc 全部与旧一致**（121/121），说明不是运行时错值；
  但 task-48 的判据是"**产物逐字节不变**"，这一条**不成立**。
- 121 个变化夹具清单见附录 A。样本：`examples/fib.qma`、`examples/hello.qma`、
  `tests/call_overhead.qma`、`tests/a64_atomic.qma`、`tests/a64_f64.qma` 等。
- 与 master~1 基线交叉核对：同一夹具（如 `f1` 递归 fib）旧编译器（master~1 / iso）产物
  sha256 `cf0dcba8…`，新编译器 `3c4ecb3f…`。iso 基线本身已包含 inline v1，它的 A64 产物
  与 master~1 **逐字节相同**，因此 A64 差异只能来自 callopt，不是 inline。
- 编译失败样本（`tests/s_tail_ret0.qma`，A64）：

```text
$ wine build/qlmc.exe build tests/s_tail_ret0.qma --target arm64 -o /tmp/str.a64
error: line 3: 返回类型不匹配：函数 tail_bare_zero 声明返回 int，但 return 没有返回值
rc=2
$ wine /var/tmp/callrep/qlmc_iso_q.exe build tests/s_tail_ret0.qma --target arm64 -o /tmp/str2.a64
[qlmc] ... rc=0
```

  x86-64 ELF/PE 上同一夹具都是 rc=0（`tests/s_tail_ret0.qma` 是 RET0 语义夹具，A64 与 x86
  共用同一份源码；只有 A64 回归）。

### 4.5 冷编不动点

```
stage1 = build/qlmc.exe（给定）
stage2 = stage1 编 bootstrap/qlmc/qlmc.qma --target win
stage3 = stage2 编同一源码
md5(stage2) = md5(stage3) = md5(stage1) = 219c6d0ae7ee7033336e6473d4b87eb4
sha256      = e329489b786f3f11f823b47282e653a852d393399b92c0371cbee018706c03a8
```

三份产物逐字节相同；`stage2==stage3` 判据成立（实际还多证了 stage1==stage2）。

### 4.6 check_docs / check_cases / check_bad

| 门禁 | 命令 | 结果 |
|---|---|---|
| docs | `python3 tools/dev/check_docs.py` | **PASS**：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源 |
| cases | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**：108 个已知缺口 <= 基线 108（没有新增） |
| bad | `python3 tools/dev/check_bad.py` | **PASS**：107 个负向用例全部在两侧按预期编不过（41 个两侧正文逐字相同，0 个已知单侧分叉） |

### 4.7 qlmc_test（全量，后台）

命令：`python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe`（`WINEDEBUG=-all`）。

结果：**PASS=720 FAIL=0**（EXIT:0；全量 CASES + 负向/结构断言，日志 `/var/tmp/callrep/qlmc_test2.log`）。
覆盖含 `call_overhead` 差分、递归/深栈、f64、内联、LICM、`-j1` vs `-j4` 确定性等；**0 FAIL**。

## 5. A64"安全门"根因（FAIL 的证据链）

`c52f565` 把 `S_RETURN` 的无 pin 条件改成：

```quelmara
// HEAD 现状（bootstrap/qlmc/qlmc.qma 约 14933 行）
if fc.cells.get(C_DEF) == 0 && _cur_arch() != ARCH_A64 {
    v = t
} else {
    v = _pin(fc, t)
}
```

而 callopt 之前（master~1）的原始条件是：

```quelmara
if fc.cells.get(C_DEF) == 0 && fc.vpin.get(t) == 0 {
    v = t
} else {
    v = _pin(fc, t)
}
```

两者不是"只在 x86 上等价、在 A64 上退化为旧行为"：**A64 分支现在会把临时值也 `_pin`**
（旧条件对 `vpin==0` 的临时值不 pin），于是 A64 IR 多出"把返回值钉到 callee-saved 寄存器"
的分配，机器码随之变化；`_ret_diag` 的 RET0 判定 `_tail_plan` 也被这条不同 IR 影响，
`tests/s_tail_ret0.qma` 在 A64 上从"合法 RET0"变成编译期报错。

证据链（全部为只读/临时探针，不改仓库源码）：

1. **架构确实已是 A64**：把 HEAD 源码复制到 `/var/tmp/callrep/probe/qlmc_probe.qma`，在
   `S_RETURN` 处加 `if _cur_arch() == ARCH_A64 { eprint("RETDBG_A64") }`，用新编译器编出探针
   编译器；它编 `--target arm64` 的 `f1.qma` 时输出 **2 次** `RETDBG_A64`（两个 return 点），
   `--target elf/pe` 时 0 次 → 门控取的是 A64 分支，不是"架构没设"。
2. **A64 机器码差异**（`f1` 递归 fib，iso 基线 vs 新）：

```asm
; 旧 / iso（0x400bac 起）
400bac: 8b100230  add  x16, x17, x16
400bb0: f9001790  str  x16, [x28, #40]
400bb4: f9401780  ldr  x0, [x28, #40]     ; ADD 结果落帧槽再读回
400bb8: 14000003  b    0x400bc4

; 新（同一位置）
400bac: 8b100230  add  x16, x17, x16
400bb0: aa1003e9  mov  x9, x16
400bb4: aa0903f5  mov  x21, x9           ; 额外 pin 到 x21（callee-saved）
400bb8: aa1503e0  mov  x0, x21
400bbc: 14000003  b    0x400bc8
```

   A64 序言固定保存 x19–x28，所以 pin 不会多 push/pop，但**寄存器分配和指令序列全变了**，
   这解释了 121 个 A64 产物为什么不是逐字节相同。
3. **修正谓词可精确还原旧 A64 产物**：把 HEAD 源码复制成 `qlmc_probe2.qma`，只把条件改成

```quelmara
if fc.cells.get(C_DEF) == 0 && (_cur_arch() != ARCH_A64 || fc.vpin.get(t) == 0) {
```

   用新编译器编出探针编译器后：
   - `f1` A64 产物 sha256 = `cf0dcba8…`（与 iso / master~1 完全相同）；
   - `f5` A64 产物 sha256 = `e66c2266…`（与 iso 完全相同）；
   - `tests/s_tail_ret0.qma` A64 编译 **rc=0**，产物 sha256 = `08da44c7…`（与 iso 完全相同）；
   - x86 ELF/PE 的 `hello/fib/call_overhead` 产物与现编译器**逐字节相同**（修正只动 A64 分支）。
4. 结论：A64 FAIL 的根因就是**一行谓词**。修复建议（未在仓库应用，遵守"本轮不改编译器"）：

```quelmara
if fc.cells.get(C_DEF) == 0 && (_cur_arch() != ARCH_A64 || fc.vpin.get(t) == 0) {
```

修完后应重跑 §4.4 的 485 夹具 A64 A/B（预期 0 字节差异、0 rc 差异）与 `tests/s_tail_ret0.qma`。

## 6. 未做 / 边界

- **没有改编译器**：§5 的修复只是临时探针（`/var/tmp/callrep/probe/`），仓库
  `bootstrap/qlmc/qlmc.qma` 未动；task-48 的 A64 判据仍红，需另开修复任务。
- **没有评估尾调用**：任务允许"如可行再评估"，本轮未做。b3/b77 是非尾递归（`f(n-1)+f(n-2)`），
  尾调用优化对这两个夹具没有作用；对"尾位置、无 defer、返回值直通"的其它深递归形状，
  本轮没有构造夹具验证。
- **x86 非匹配 ≥300 未达**：221（ELF，主+附加）。这是改动作用域（运行时 helper）决定的，
  不是漏跑；详见 §4.3。
- **qlmc_test 全量**：已跑完，PASS=720 / FAIL=0（§4.7）。
- **A64 运行期**：121 个变化产物只在 qemu 下验了 stdout+rc；没有做字节级"修复后"复验（同上，
  需改编译器后才能做）。
- 机器是共享开发机，性能绝对值会随其它 agent 负载漂移；表内均为同机、ABBA、两趟 min-of-10。

## 7. 复现命令（关键路径）

```bash
# 0) 新编译器（给定；已验为 HEAD 冷编不动点）
cp /root/Quelmara/Quelmara/build/qlmc.exe /root/Quelmara/wt-callrep/build/qlmc.exe
md5sum build/qlmc.exe    # 219c6d0ae7ee7033336e6473d4b87eb4

# 1) 基线 1：master~1 源码冷编
git -C /root/Quelmara/Quelmara worktree add --detach /var/tmp/callrep/wt-base e1f71b6
cd /var/tmp/callrep/wt-base && \
  python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /var/tmp/callrep/qlmc_base.exe

# 2) 基线 2：HEAD 工作树只回退 callopt 三处 hunk（/var/tmp/callrep/wt-iso），再用新编译器编
cd /root/Quelmara/wt-callrep && \
  wine build/qlmc.exe build /var/tmp/callrep/wt-iso/bootstrap/qlmc/qlmc.qma --target win \
       -o /var/tmp/callrep/qlmc_iso_q.exe

# 3) 性能（两趟，每趟 ABBA × reps=5）
python3 bench/speed/ab_compare.py --base /var/tmp/callrep/qlmc_base.exe --new build/qlmc.exe \
    --only b3_recursion b77_rec_fib --reps 5 --workdir /var/tmp/callrep/abbench1
python3 bench/speed/ab_compare.py --base /var/tmp/callrep/qlmc_iso_q.exe --new build/qlmc.exe \
    --only b3_recursion b77_rec_fib b36_call b57_pow_mod --reps 5 --workdir /var/tmp/callrep/abbench4

# 4) 产物 A/B（485 主集合 × 3 target；变化产物自动实跑比 stdout+rc）
python3 /var/tmp/callrep/ab_fixtures.py \
    --base /var/tmp/callrep/qlmc_iso_q.exe --new build/qlmc.exe \
    --targets elf,pe,arm64 --jobs 8 --outdir /var/tmp/callrep/abiso \
    --json /var/tmp/callrep/abiso.json

# 5) 附加夹具（212 个）
python3 /var/tmp/callrep/ab_fixtures.py --base /var/tmp/callrep/qlmc_iso_q.exe --new build/qlmc.exe \
    --targets elf --files-from /var/tmp/callrep/extra_fixtures.txt --only-files-from \
    --json /var/tmp/callrep/abextra2.json

# 6) 深栈
python3 /var/tmp/callrep/deep_depth.py build/qlmc.exe /var/tmp/callrep/qlmc_iso_q.exe \
        /var/tmp/callrep/qlmc_base.exe

# 7) 冷编不动点
wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /var/tmp/callrep/stage2.exe
wine /var/tmp/callrep/stage2.exe build bootstrap/qlmc/qlmc.qma --target win -o /var/tmp/callrep/stage3.exe
md5sum build/qlmc.exe /var/tmp/callrep/stage2.exe /var/tmp/callrep/stage3.exe

# 8) 门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 -u tests/qlmc_test.py --qlmc build/qlmc.exe
```

## 附录 A：A64 产物字节变化的夹具（121 个）

1. `examples/fib.qma`
2. `examples/hello.qma`
3. `examples/traffic_light.qma`
4. `tests/a64_atomic.qma`
5. `tests/a64_f64.qma`
6. `tests/a64_str2int.qma`
7. `tests/a64_xchg.qma`
8. `tests/call_overhead.qma`
9. `tests/f64_elf.qma`
10. `tests/ifconv_b35like.qma`
11. `tests/ifconv_basic.qma`
12. `tests/ifconv_nomatch.qma`
13. `tests/inline_small.qma`
14. `tests/net_connect_linux.qma`
15. `tests/net_echo_linux.qma`
16. `tests/pit_u02_push_then_read.qma`
17. `tests/pit_xmm_save.qma`
18. `tests/s_inline.qma`
19. `tests/s_inline_gen.qma`
20. `tests/s_load_endpoints.qma`
21. `tests/s_load_hoist.qma`
22. `tests/s_nonneg_sound.qma`
23. `tests/s_pow2_mod.qma`
24. `tests/s_tail_self.qma`
25. `tests/s_temp_end_rebuild.qma`
26. `tests/scalar_opt_b62like.qma`
27. `tests/selfhost/s105_arena_loop.qma`
28. `tests/selfhost/s106_heapcfg.qma`
29. `tests/selfhost/s116_cbpub.qma`
30. `tests/selfhost/s11_import.qma`
31. `tests/selfhost/s13_closure.qma`
32. `tests/selfhost/s16_stackargs.qma`
33. `tests/selfhost/s18_vecagg.qma`
34. `tests/selfhost/s1_basics.qma`
35. `tests/selfhost/s21_f64.qma`
36. `tests/selfhost/s23_map_grow.qma`
37. `tests/selfhost/s25_divmod.qma`
38. `tests/selfhost/s2_assert.qma`
39. `tests/selfhost/s2_str.qma`
40. `tests/selfhost/s37_crossmod.qma`
41. `tests/selfhost/s38_modscope.qma`
42. `tests/selfhost/s40_generic.qma`
43. `tests/selfhost/s41_f64stk.qma`
44. `tests/selfhost/s44_wideargs.qma`
45. `tests/selfhost/s46_containerelem.qma`
46. `tests/selfhost/s47_flagloop.qma`
47. `tests/selfhost/s4_agg.qma`
48. `tests/selfhost/s55_boolprint.qma`
49. `tests/selfhost/s58_closure.qma`
50. `tests/selfhost/s64_boundsfail.qma`
51. `tests/selfhost/s66_f64const_slot.qma`
52. `tests/selfhost/s7_aggfn.qma`
53. `tests/selfhost/s82_vec_elem_types.qma`
54. `tests/selfhost/s84_struct_pop.qma`
55. `tests/selfhost/s8_map.qma`
56. `tests/selfhost/s90_enum_ret.qma`
57. `tests/selfhost/s91_csubns_spill.qma`
58. `tests/selfhost/s93_map_str_key.qma`
59. `tests/selfhost/s93_opt_copy_use.qma`
60. `tests/selfhost/s95_deep_recursion.qma`
61. `tests/selfhost/s96_read_text_big.qma`
62. `tests/selfhost/s98_interval_hoist.qma`
63. `tests/selftest.qma`
64. `tests/t105_strorder.qma`
65. `tests/t110_session.qma`
66. `tests/t112_httpdate.qma`
67. `tests/t119_doc.qma`
68. `tests/t122_syncport.qma`
69. `tests/t128_mainret.qma`
70. `tests/t129_ds.qma`
71. `tests/t14.qma`
72. `tests/t141_vecindex.qma`
73. `tests/t142_exitcode.qma`
74. `tests/t153_interp_fn.qma`
75. `tests/t155_interp_struct.qma`
76. `tests/t156_interp_enum.qma`
77. `tests/t158_chunk.qma`
78. `tests/t161_p384chain.qma`
79. `tests/t179_arg_types.qma`
80. `tests/t186_qlmc_tcp.qma`
81. `tests/t187_qlmc_peer.qma`
82. `tests/t188_qlmc_udp.qma`
83. `tests/t189_qlmc_time.qma`
84. `tests/t190_qlmc_intcall.qma`
85. `tests/t191_qlmc_fileio.qma`
86. `tests/t192_qlmc_udp_send.qma`
87. `tests/t194_qlmc_syntax.qma`
88. `tests/t195_qlmc_strlen.qma`
89. `tests/t196_qlmc_strslice.qma`
90. `tests/t198_qlmc_tcp_connect.qma`
91. `tests/t199_qlmc_mapiter.qma`
92. `tests/t200_qlmc_args.qma`
93. `tests/t201_qlmc_mapnew.qma`
94. `tests/t204_gen_import.qma`
95. `tests/t205_strcmp_branch_only.qma`
96. `tests/t21_slice.qma`
97. `tests/t29_args.qma`
98. `tests/t3.qma`
99. `tests/t30_io.qma`
100. `tests/t31_logic.qma`
101. `tests/t38_callr.qma`
102. `tests/t41_mem_lib.qma`
103. `tests/t42_crypto.qma`
104. `tests/t43_sha256.qma`
105. `tests/t46_json.qma`
106. `tests/t6.qma`
107. `tests/t61_udp.qma`
108. `tests/t65_x25519.qma`
109. `tests/t67_ecdsa.qma`
110. `tests/t68_x509.qma`
111. `tests/t71_rsa.qma`
112. `tests/t72_rsa2048.qma`
113. `tests/t74_set_deque.qma`
114. `tests/t75_utf8.qma`
115. `tests/t76_codec.qma`
116. `tests/t78_lru.qma`
117. `tests/t85_narrowstore.qma`
118. `tests/t87_callrelax.qma`
119. `tests/t94_slice_narrow.qma`
120. `tests/unroll_order.qma`
121. `tests/unroll_var.qma`

## 附录 B：x86-64 变化产物清单（219 个夹具，E=ELF、P=PE）

> 说明：字节变化 = 编译器按设计改写了代码（含运行时 helper）；§4.3 已逐项实跑验证
> "变化但行为同旧"（ELF 196/196、PE 218/218）。两侧逐字节相同的 204（ELF）/198（PE）
> 个夹具不在本表。

| 夹具 | 目标 |
|---|---|
| `bench/speed/quelmara/b11_nqueens.qma` | EP |
| `bench/speed/quelmara/b12_gcd.qma` | EP |
| `bench/speed/quelmara/b13_collatz.qma` | EP |
| `bench/speed/quelmara/b33_startup.qma` | EP |
| `bench/speed/quelmara/b3_recursion.qma` | EP |
| `bench/speed/quelmara/b40_binary_search.qma` | EP |
| `bench/speed/quelmara/b43_gcd_lcm.qma` | EP |
| `bench/speed/quelmara/b47_bitcount.qma` | EP |
| `bench/speed/quelmara/b50_permute.qma` | EP |
| `bench/speed/quelmara/b53_thread_sim.qma` | EP |
| `bench/speed/quelmara/b57_pow_mod.qma` | EP |
| `bench/speed/quelmara/b75_fib_matrix.qma` | EP |
| `bench/speed/quelmara/b77_rec_fib.qma` | EP |
| `bench/speed/quelmara/b78_sum_digits.qma` | EP |
| `bench/speed/quelmara/b81_bit_reverse.qma` | EP |
| `bench/speed/quelmara/b85_count_ones.qma` | EP |
| `bench/speed/quelmara/b8_threads1.qma` | EP |
| `bench/speed/quelmara/b8_threads4.qma` | EP |
| `bench/speed/quelmara/b9_json.qma` | EP |
| `examples/collatz.qma` | EP |
| `examples/echo_concurrent.qma` | EP |
| `examples/echo_reactor.qma` | -P |
| `examples/echo_server.qma` | -P |
| `examples/fib.qma` | EP |
| `examples/hello.qma` | EP |
| `examples/http_demo.qma` | -P |
| `examples/http_gzip.qma` | -P |
| `examples/https_get.qma` | -P |
| `examples/loop_sum.qma` | EP |
| `examples/parallel_sum.qma` | EP |
| `examples/parfor_sum.qma` | EP |
| `examples/prime_parallel.qma` | EP |
| `examples/sse_demo.qma` | -P |
| `examples/traffic_light.qma` | EP |
| `examples/ws_demo.qma` | -P |
| `tests/a64_atomic.qma` | -P |
| `tests/a64_str2int.qma` | -P |
| `tests/a64_xchg.qma` | -P |
| `tests/auto_vec_dot.qma` | EP |
| `tests/auto_vec_mul.qma` | EP |
| `tests/auto_vec_nomatch.qma` | EP |
| `tests/auto_vec_perf.qma` | EP |
| `tests/auto_vec_sum.qma` | EP |
| `tests/auto_vec_vec.qma` | EP |
| `tests/call_overhead.qma` | EP |
| `tests/dbg.qma` | EP |
| `tests/f64_elf.qma` | EP |
| `tests/ifconv_b35like.qma` | EP |
| `tests/ifconv_basic.qma` | EP |
| `tests/inline_small.qma` | EP |
| `tests/kv_fixture.qma` | -P |
| `tests/log_streams.qma` | EP |
| `tests/net_connect_linux.qma` | EP |
| `tests/net_echo_linux.qma` | EP |
| `tests/parfor_serial.qma` | EP |
| `tests/s_inline.qma` | EP |
| `tests/s_inline_gen.qma` | EP |
| `tests/s_load_endpoints.qma` | EP |
| `tests/s_load_hoist.qma` | EP |
| `tests/s_pow2_mod.qma` | EP |
| `tests/s_tail_self.qma` | EP |
| `tests/s_temp_end_rebuild.qma` | EP |
| `tests/s_thread_arg.qma` | EP |
| `tests/scalar_opt_b62like.qma` | EP |
| `tests/selfhost/s102_parfor_nested.qma` | EP |
| `tests/selfhost/s105_arena_loop.qma` | EP |
| `tests/selfhost/s106_heapcfg.qma` | EP |
| `tests/selfhost/s109_gen_oob.qma` | EP |
| `tests/selfhost/s117_parfor_container_init.qma` | EP |
| `tests/selfhost/s11_import.qma` | EP |
| `tests/selfhost/s19_spawn.qma` | EP |
| `tests/selfhost/s1_basics.qma` | EP |
| `tests/selfhost/s23_map_grow.qma` | EP |
| `tests/selfhost/s24_varreg.qma` | EP |
| `tests/selfhost/s27_modind.qma` | EP |
| `tests/selfhost/s2_str.qma` | EP |
| `tests/selfhost/s38_modscope.qma` | EP |
| `tests/selfhost/s3_manyfns.qma` | EP |
| `tests/selfhost/s40_generic.qma` | EP |
| `tests/selfhost/s41_f64stk.qma` | EP |
| `tests/selfhost/s45_aesmain.qma` | EP |
| `tests/selfhost/s46_containerelem.qma` | EP |
| `tests/selfhost/s47_flagloop.qma` | EP |
| `tests/selfhost/s48_csub.qma` | EP |
| `tests/selfhost/s49_swslots.qma` | EP |
| `tests/selfhost/s4_agg.qma` | EP |
| `tests/selfhost/s52_rtelf.qma` | -P |
| `tests/selfhost/s57_parfor.qma` | EP |
| `tests/selfhost/s63_strconst.qma` | EP |
| `tests/selfhost/s64_boundsfail.qma` | -P |
| `tests/selfhost/s67_thread_elf.qma` | EP |
| `tests/selfhost/s7_aggfn.qma` | EP |
| `tests/selfhost/s85_cores.qma` | EP |
| `tests/selfhost/s88_parfor_twice.qma` | EP |
| `tests/selfhost/s90_enum_ret.qma` | EP |
| `tests/selfhost/s90_str_escapes.qma` | EP |
| `tests/selfhost/s91_csubns_spill.qma` | EP |
| `tests/selfhost/s93_opt_copy_use.qma` | EP |
| `tests/selfhost/s94_zero_copy_len.qma` | EP |
| `tests/selfhost/s98_interval_hoist.qma` | EP |
| `tests/selfhost/s9_slice.qma` | EP |
| `tests/selftest.qma` | EP |
| `tests/t10.qma` | EP |
| `tests/t105_strorder.qma` | EP |
| `tests/t106_weblib.qma` | EP |
| `tests/t107_staticfile.qma` | EP |
| `tests/t108_staticserve.qma` | EP |
| `tests/t109_cookie.qma` | EP |
| `tests/t110_session.qma` | EP |
| `tests/t111_multipart.qma` | EP |
| `tests/t112_httpdate.qma` | EP |
| `tests/t113_csv.qma` | EP |
| `tests/t114_path.qma` | EP |
| `tests/t115_uuid.qma` | EP |
| `tests/t121_syncmpmc.qma` | EP |
| `tests/t122_syncport.qma` | EP |
| `tests/t127_kv.qma` | -P |
| `tests/t129_ds.qma` | EP |
| `tests/t130_router_dispatch.qma` | EP |
| `tests/t131_log.qma` | -P |
| `tests/t132_timer.qma` | EP |
| `tests/t13_spawn.qma` | EP |
| `tests/t140_net6.qma` | EP |
| `tests/t141_vecindex.qma` | EP |
| `tests/t143_parshard.qma` | EP |
| `tests/t153_interp_fn.qma` | EP |
| `tests/t154_interp_vec.qma` | EP |
| `tests/t155_interp_struct.qma` | EP |
| `tests/t156_interp_enum.qma` | EP |
| `tests/t158_chunk.qma` | EP |
| `tests/t161_p384chain.qma` | EP |
| `tests/t163_recvbatch.qma` | EP |
| `tests/t164_sendall.qma` | EP |
| `tests/t165_recvtimeout.qma` | EP |
| `tests/t166_recvbulk.qma` | EP |
| `tests/t167_sendtimeout.qma` | EP |
| `tests/t168_httpc_bulk.qma` | -P |
| `tests/t169_spin_wait.qma` | EP |
| `tests/t170_wg_park.qma` | -P |
| `tests/t172_park_linux.qma` | E- |
| `tests/t174_peer_ip.qma` | EP |
| `tests/t175_rand_cs.qma` | -P |
| `tests/t175_static_words.qma` | EP |
| `tests/t176_slot0_share.qma` | EP |
| `tests/t176_tls_policy.qma` | EP |
| `tests/t177_tls_cv_gate.qma` | EP |
| `tests/t177_ws_sse.qma` | EP |
| `tests/t178_phi_copy.qma` | EP |
| `tests/t186_qlmc_tcp.qma` | EP |
| `tests/t187_qlmc_peer.qma` | EP |
| `tests/t188_qlmc_udp.qma` | EP |
| `tests/t189_qlmc_time.qma` | EP |
| `tests/t190_qlmc_intcall.qma` | EP |
| `tests/t191_qlmc_fileio.qma` | EP |
| `tests/t192_qlmc_udp_send.qma` | EP |
| `tests/t193_qlmc_udp6_send.qma` | -P |
| `tests/t194_qlmc_syntax.qma` | EP |
| `tests/t195_qlmc_strlen.qma` | EP |
| `tests/t196_qlmc_strslice.qma` | EP |
| `tests/t197_qlmc_thread.qma` | EP |
| `tests/t198_qlmc_tcp_connect.qma` | EP |
| `tests/t199_qlmc_mapiter.qma` | EP |
| `tests/t200_qlmc_args.qma` | EP |
| `tests/t200_ucore.qma` | EP |
| `tests/t201_qlmc_mapnew.qma` | EP |
| `tests/t202_qlmc_simd.qma` | EP |
| `tests/t203_qlmc_aes.qma` | EP |
| `tests/t204_gen_import.qma` | EP |
| `tests/t21_slice.qma` | EP |
| `tests/t27_str.qma` | EP |
| `tests/t28_toint.qma` | EP |
| `tests/t29_args.qma` | -P |
| `tests/t30_io.qma` | -P |
| `tests/t34_vec.qma` | EP |
| `tests/t40_mem.qma` | EP |
| `tests/t41_mem_lib.qma` | EP |
| `tests/t42_crypto.qma` | EP |
| `tests/t43_sha256.qma` | EP |
| `tests/t44_str.qma` | EP |
| `tests/t45_url.qma` | EP |
| `tests/t46_json.qma` | EP |
| `tests/t47_gzip.qma` | EP |
| `tests/t48_aes.qma` | EP |
| `tests/t49_width.qma` | EP |
| `tests/t5.qma` | EP |
| `tests/t53_regress.qma` | EP |
| `tests/t55_sync.qma` | EP |
| `tests/t57_vecnest.qma` | EP |
| `tests/t58_stdmin.qma` | EP |
| `tests/t61_udp.qma` | EP |
| `tests/t62_pool_log.qma` | EP |
| `tests/t63_inflate.qma` | EP |
| `tests/t64_math.qma` | EP |
| `tests/t65_x25519.qma` | EP |
| `tests/t66_tls13.qma` | EP |
| `tests/t67_ecdsa.qma` | EP |
| `tests/t68_x509.qma` | EP |
| `tests/t69_tls_client.qma` | EP |
| `tests/t7.qma` | EP |
| `tests/t70_times.qma` | EP |
| `tests/t71_rsa.qma` | EP |
| `tests/t72_rsa2048.qma` | EP |
| `tests/t73_ghash.qma` | EP |
| `tests/t74_set_deque.qma` | EP |
| `tests/t75_utf8.qma` | EP |
| `tests/t76_codec.qma` | EP |
| `tests/t78_lru.qma` | EP |
| `tests/t79_sse.qma` | EP |
| `tests/t80_md5.qma` | EP |
| `tests/t85_narrowstore.qma` | EP |
| `tests/t92_httpc.qma` | -P |
| `tests/t94_slice_narrow.qma` | EP |
| `tests/t95_hash512.qma` | EP |
| `tests/t97_blake2b.qma` | EP |
| `tests/t99_regex.qma` | EP |
| `tests/unroll_bench.qma` | -P |
| `tests/unroll_probe.qma` | EP |
| `tests/unroll_var.qma` | EP |
| `tests/vec_inline_test.qma` | EP |

## 附录 C：产物/日志路径

| 文件 | 说明 |
|---|---|
| `/var/tmp/callrep/abiso.json` | 主集合 485 × 3 target 的产物 A/B 全量记录（含 changed 清单） |
| `/var/tmp/callrep/abextra2.json` | 附加 212 夹具 ELF A/B |
| `/var/tmp/callrep/abbench1..4.*` | 性能 JSON/log/markdown（ABBA 原始 pass 数据） |
| `/var/tmp/callrep/co/`、`/var/tmp/callrep/smoke/` | call_overhead、示例的 ELF/PE/A64 产物与 stdout |
| `/var/tmp/callrep/deep_depth.py` | 深栈二分脚本 |
| `/var/tmp/callrep/probe/` | A64 门控探针（qlmc_probe / qlmc_probe2，只读证据，不入库） |
