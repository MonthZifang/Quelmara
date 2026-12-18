# B86-REGRESSION-REPORT —— `b86_matrix_diag`「1.34×→1.69×」定档：协议噪声，不改代码

任务锚：task-33（lead/b86-matrix-diag-2）；分支 `b86fix`（独立 worktree
`/root/Quelmara/wt-b86fix`，从 master `c281877b` 起）。
触发：`/tmp/perf_v652/summary.json`（2026-12-18T08:27，编译器 `aad8e838`）把
`b86_matrix_diag` 判成 **SUSPECT**：基线 Q/C `1.34×` → 本次 `1.69×`，Δratio `+26.9%`，
复测合并仍 `+26.9%`。它是 76 项里唯一被点名的疑似真实回归。

本报告给出**同机 3 轮 × min-of-11 交替 A/B（ELF + PE，含 A/A 对照）**、**逐字节二分**、
**反汇编热循环**、**冻结编译器自对拍复跑**与 **76 项产物 diff**，结论是：
**产物里被计时的机器码逐字节相同，+26.9% 不可归因于任何代码生成变化，判「测量伪影」，
不改 `bootstrap/qlmc/qlmc.qma`。**

---

## 0. 结论（先看这里）

| 项 | 值 | 判据 |
|---|---|---|
| 冻结基线（`45ceb22b`/v5.64.1）Q/C | `1.335×`（pass1 `1.253×` / pass2 `1.425×`） | 基线自身两趟差 `13.7%` |
| 08:27 主跑（`aad8e838`/v5.65.2）Q/C | `1.694×`（pass1 `1.453×` / pass2 `1.694×`） | Δratio `+26.9%` |
| 08:27 同编译器**单独复测** Q/C | **`1.307×`**（pass1 `1.445×` / pass2 `1.307×`） | 复测 Δratio `−2.1%` |
| 11:15 发布门禁（`ddf3c9b0`/v5.65.3）Q/C | `1.544×`（pass1 `1.815×` / pass2 `1.544×`） | Δ `+15.6%`；单独复测 `1.261×`（Δ `−5.5%`） |
| **同机交替 A/B（ELF，3 轮 × min-of-11）** | cur/base = **`1.023×`**（+2.3%）；逐轮 `0.992/1.031/0.975` | A/A 对照噪底 `1.029×`；配对中位 `1.018`（95% CI `0.975–1.068`） |
| **A/B 下 Q/C** | base `1.348×`、cur `1.379×` | **≤1.45×** ✅（Δratio `+2.3%` ≤ +10%） |
| 同机交替 A/B（PE） | cur/base = `1.107×`（min）/ `1.048×`（配对中位，CI `0.865–1.139`） | 见 §2.3：PE 被测窗口**指令与地址全同**，10.7% 只能是噪声 |
| **同编译器自对拍（冻结编译器 ×5 次）** | Q/C = `1.188/1.453/1.679/1.355/1.326` | Δratio 范围 **`−11.0%…+25.8%`** —— 与「+26.9%」同量级 |
| 产物变化点（二分） | 仅 `4941ba9a`（OOM 冷块移位）；`with_oom=0` 还原后 b86 **ELF/PE 与基线逐字节相同** | `b0d23738` / `5d7d3f3` |
| 被测窗口机器码 | ELF `[0x400f7f,0x400fe0)` 97 B、PE `[0x140001e60,0x140001ee0)` 128 B **逐字节相同**；热循环同地址、16 B 对齐 | 无 codegen 通路 |
| 76 项产物 diff | 76/76 变、stdout 校验和 **0 不一致**、合计 `+1.38%`；b86 `+100 B`（`+1.41%`） | 见 §5 |
| 三端夹具 | 未改代码 → 无新增夹具、三端产物形状不变 | — |
| 自举不动点 | `q1 == q2 == q3 == ddf3c9b0` | ✅ |

**一句话**：把 Q 和 C 在两个相邻窗口里各取 min-of-5（门禁协议）时，这个 **20–35 µs
的 8 MB 跨页访存微基准**的 Q 侧 min 在 4 趟里从 `25.2 µs` 漂到 `34.9 µs`、C 侧 min 从
`14.9 µs` 漂到 `24.0 µs`（`1.61×`），比值自然在 `1.26×–1.81×` 之间跳；用**冻结编译器
（与基线同一份字节）**按同一协议复跑 5 次，就能复现 `−11.0%…+25.8%` 的 Δratio 分布。
代码侧能改的只有一条**冷路径**（OOM 诊断块），它的插入让 76 项产物统一 `+100 B`
（PE 因节对齐 `+512 B`），但**被测热循环逐字节不变**。

---

## 1. 口径与环境

| 项 | 值 |
|---|---|
| 机器 | Intel Xeon D-1581（24 vCPU，1.8 GHz 标称，KVM 客户机 `hypervisor`，`kvm-clock`），kernel `7.0.0-44-generic` |
| 编译器（冻结基线） | v5.64.1 发布编译器，md5 `45ceb22b`，1,891,328 B（`/tmp/mv2/s3.exe`；`bench/perf_vs_c_baseline.json` 的 `base_env.qlmc_md5` 同值） |
| 编译器（本次发布） | v5.65.3，md5 `ddf3c9b0`，1,965,568 B（`/root/Quelmara/Quelmara/build/qlmc.exe`、`wt-v653gate/build/qlmc.exe` 同值） |
| 二分用编译器 | v5.65.0 `61fc589b`、v5.65.1 `675e3bc0`、v5.65.2 `aad8e838`（≈ `aad8e838` 为 08:27 主跑所用） |
| 编译 flags | `--target elf/win --heap-mb 512 --loop-align 16 --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`（与 `bench/speed/run.py` + `Quelmara.toml` 同口径；`Quelmara.toml` 在 v5.64.1..HEAD **零 diff**） |
| 计时 | 程序进程内 `now_ns()`；A/B 每项 min-of-11 × 3 轮、同核（`taskset -c 22`/`-c 21`）、逐 rep 轮转顺序；门禁侧原样 `bench/speed/run.py --reps 5`（Q、C 两个**分离窗口**各取 min-of-5） |
| 反汇编 | qlmc 产物是单 `PT_LOAD`、VA `0x400000`、无 section 表的 flat ELF；用 `objdump -D -b binary -m i386:x86-64 -M intel --adjust-vma=0x400000`（PE 用 `objdump -d`，节表齐全） |
| 原始数据 | `/tmp/b86fix/`（`art/`、`official/`、`gateonly/`、`prov/`、`analysis/`、`b42/`） |

---

## 2. 复现：交替 A/B（ELF + PE，含 A/A 对照）

### 2.1 产物身份（先钉死"编的是哪两份东西"）

两份编译器各编一次 b86（同 flags），md5 与门禁落盘产物一致：

| 编译器 | ELF | PE |
|---|---|---|
| v5.64.1 `45ceb22b`（冻结基线） | 7,089 B / `b0d23738` | 7,168 B / `5d7d3f3` |
| v5.65.3 `ddf3c9b0`（当前发布） | 7,189 B / `8f25e6` | 7,680 B / `d7327b6` |
| C（`gcc -O2`） | 16,160 B / `2a7da97`（各次运行**字节不变**） | — |

> 注：`v5.65.0/1/2/3` 四代编译器编出的 b86 ELF **全是 `8f25e6`**、PE 全是 `d7327b6`
> —— 产物变化点只在 v5.65.0（§3）。

### 2.2 ELF（3 轮 × min-of-11，交替顺序，`taskset -c 22`）

| 轮 | base min (ns) | cur min (ns) | C min (ns) | 逐轮 cur/base |
|---|---|---|---|---|
| 1 | 29,286 | 29,049 | 21,913 | 0.992 |
| 2 | 27,947 | 28,825 | 24,194 | 1.031 |
| 3 | 29,336 | 28,601 | 20,736 | 0.975 |
| **总 min** | **27,947** | **28,601** | **20,736** | **1.023** |

- 配对（同 rep 相邻样本，n=33）：`cur/base` 中位 **1.018**，geo `1.066`，
  bootstrap 95% CI **`[0.975, 1.068]`**。
- **A/A 对照**（同一份 base 文件，两组标签，同一协议）：min-of-mins `1.029`、
  逐轮 `0.956/1.034/1.029`、配对中位 `1.019`（CI `[0.960, 1.072]`）。
  → **A/B 的 +2.3% 与"同一份二进制自比"的 +2.9% 同量级**，本机该协议的噪底就是 ±3–5%。
- 同一趟内 Q/C：base `27,947/20,736 = 1.348×`，cur `28,601/20,736 = 1.379×` —— **都 ≤1.45×**。
- stdout 校验和：三方全部 `49500`，rc=0，协议输出合法（`检验和/T/ns` 三行）。

### 2.3 PE（wine，3 轮 × min-of-11，`taskset -c 21`）

| 轮 | base min (ns) | cur min (ns) | 逐轮 cur/base |
|---|---|---|---|
| 1 | 14,000 | 15,500 | 1.107 |
| 2 | 14,500 | 17,400 | 1.200 |
| 3 | 17,300 | 18,100 | 1.046 |
| **总 min** | **14,000** | **15,500** | **1.107** |

配对中位 `1.048`（95% CI `[0.865, 1.139]`），逐轮比值跳动 `1.05–1.20`。
**这份 PE 数据的价值不在数值，而在它是"零差异对照"**：§4.3 证明两份 PE 产物的被测
窗口**指令与地址全同**（`.rdata`/`.bss` 的 VMA 都没动），所以 10.7% 只可能来自
wine/QPC 窗口噪声 —— 恰好量化了本协议在 10–15 µs 负载上的噪底。

---

## 3. 二分：产物变化点是 `4941ba9a`，且只动冷路径

### 3.1 版本—产物表（同一编译命令，单变量：编译器）

| 编译器 | 版本 | b86 ELF | b86 PE |
|---|---|---|---|
| `45ceb22b` | v5.64.1（冻结基线） | 7,089 / `b0d23738` | 7,168 / `5d7d3f3` |
| `61fc589b` | v5.65.0 | 7,189 / `8f25e6` | 7,680 / `d7327b6` |
| `675e3bc0` | v5.65.1 | 7,189 / `8f25e6` | 7,680 / `d7327b6` |
| `aad8e838` | v5.65.2（08:27 主跑） | 7,189 / `8f25e6` | 7,680 / `d7327b6` |
| `ddf3c9b0` | v5.65.3（当前发布） | 7,189 / `8f25e6` | 7,680 / `d7327b6` |

`45ceb22b → 61fc589b` 之间触碰 `bootstrap/qlmc/qlmc.qma` 的提交只有 8 个
（r2vuln 输入健壮性、`4941ba9a` OOM 布局修、binrec、A64VEC、nn-nested-ivar、
PE thread_start 修、spguard2 等）。其中 **`4941ba9a`（`fix(oom)`，v5.65.0）
是唯一会改变 x86 产物的提交**：它把 `_gen_oom` 从"用户函数之前"移到
"用户函数之后"，并将 `__alloc` 的 OOM 出口换成 `jmp RT_OOM` + 等长 nop。
其余提交对本项无产物影响（binrec 只作用于 fib 形递归，A64VEC 只动 A64，
nn 只动多写归纳形状，spguard2 只动测试驱动）。

### 3.2 per-hunk 还原（`with_oom = 0`）

把当前 `qlmc.qma` 的 `let with_oom = 1` 改成 `0`（即还原 `4941ba9a`/r2vuln 对
分配出口的整段发射；`_gen_alloc` 的 `else` 分支本来就是等长的
`mov eax,3; exit_group(3)` 路径），用 `ddf3c9b0` 重编编译器（7.6 s，`-j4`）：

| 编译器 | md5 | b86 ELF | b86 PE |
|---|---|---|---|
| 还原版 `oomrev` | `f1e22ad0`（1,965,568 B） | **`b0d23738` / 7,089 B** | **`5d7d3f3` / 7,168 B** |
| v5.64.1 冻结基线 | `45ceb22b` | `b0d23738` / 7,089 B | `5d7d3f3` / 7,168 B |

**产物与冻结基线逐字节相同（ELF 与 PE 都是）** → b86 从 v5.64.1 到 v5.65.3 的
**全部**产物差异都来自 `with_oom` 这一段发射；`4941ba9a` 只是把这段冷块从
"用户函数前"挪到"用户函数后"，从而把 v5.65.0 的 b13/b45 布局回归修掉。
（`oomrev` 与先前一次独立尝试留下的 `oom0.exe` md5 相同，还原可复现。）

### 3.3 配置面排除（`loop_align` / heap）

- `git diff v5.64.1..HEAD -- Quelmara.toml` **为空**：`loop_align = 16`、
  `heap_limit_mb = 512`、逐基准覆盖表（b49=8、b23=16、b22=0）两代一致；b86 无逐基准覆盖。
- 用两代编译器各扫 `--loop-align 0/8/16/32/64`：`8/16` 与默认产物**逐字节相同**
  （`b0d23738` / `8f25e6`），只有 `0/32/64` 变（7,081 B / 模式差异）；默认 16 下
  两代产物的循环头都对齐。
- 堆上限（`--heap-mb 512`）只影响运行期 brk 上限，不改变 b86 产物；b86 的 8 MB
  数据是运行期分配，与编译期 heap 配置无关。

---

## 4. 反汇编：被测窗口逐字节相同

ELF 是单 `PT_LOAD` flat 映像（VA `0x400000`，file offset = VA − `0x400000`），
PE 有正常节表。逐字节与逐指令对比结果：

### 4.1 ELF 产物差异只有两块（+100 B）

| 区间 | 基线（`b0d23738`） | 当前（`8f25e6`） |
|---|---|---|
| `0x40043b..0x40044c`（17 B，`__alloc` 的 OOM 出口） | `b8 03 00 00 00 31 ff 48 89 c7 b8 e7 00 00 00 0f 05`（`mov eax,3; xor edi,edi; mov rdi,rax; mov eax,0xe7; syscall` = `exit_group(3)`） | `e9 20 0f 00 00` + 12×`90`（`jmp 0x401360` + nop 等长填充） |
| `0x401360..0x4013c4`（100 B，新增冷块） | —（此处是字符串偏移表） | 冷 OOM 例程：`push rsi; push rdi; sub rsp,0x28; lea rsi,[rip+0x26]; mov edx,0x2e; mov edi,2; mov eax,1; syscall`（写 stderr 46 B）`; add rsp,0x28; pop rdi; pop rsi; mov eax,0xe7; mov edi,1; syscall`（`exit_group(1)`）+ 46 B 消息 `quelmara: heap_limit_mb exceeded (fail-fast)\n` + NUL |

其余差异全部是**地址平移**：`PT_LOAD` FileSiz `0x1bb1→0x1c15`、MemSiz `0x2000→0x205d`，
插入点之后的字符串偏移表/全局变量整体 `+100`；插入点前的代码区只有 **41 个字节**变化（其中 26 个是 rip-disp 立即数、15 个是出口块替换；
objdump 逐条 diff 的助记符/操作数寄存器不变），插入点之后的字符串偏移表 117 个字节是表项整体 `+100`。**没有一条指令被增删或改型。**

### 4.2 热循环：48 B 逐字节相同，同地址、16 B 对齐

被测区间是 `t0 = now_ns()` 返回到 `t1 = now_ns()`：

| 区间 | 内容 | 两代是否逐字节相同 |
|---|---|---|
| `0x400f7f..0x400faf` | `t0` 调用后的现场（保存 t0、sum=0、r=0、取 vec 数据指针、跳到循环尾） | ✅ 相同 |
| `0x400fb0..0x400fe0` | **热循环 48 B / 9 条指令** | ✅ **相同** |
| `0x400fe0..0x400ff6` | `t1 = now_ns()` 及保存 | ✅ 相同 |

```text
; 两代完全相同的热循环（起点 0x400fb0，VA%16==0）
400fb0: 4d 69 ce e8 03 00 00   imul r9, r14, 0x3e8     ; r*n
400fb7: 4d 01 f1               add  r9, r14            ; +r → 下标
400fba: 4f 8b 8c c8 00 00 00 00 mov r9, [r8+r9*8]      ; a.get(...)
400fc2: 48 8b 85 b0 ff ff ff   mov  rax, [rbp-0x50]    ; sum（栈槽）
400fc9: 4c 01 c8               add  rax, r9
400fcc: 48 89 85 b0 ff ff ff   mov  [rbp-0x50], rax
400fd3: 49 83 c6 01            add  r14, 1
400fd7: 49 81 fe e8 03 00 00  cmp  r14, 0x3e8
400fde: 7c d0                  jl   0x400fb0
```

C 侧（`gcc -O2`，`add (%rbx),%rbp` 融合访存，4 条 / 15 B，起点 `0x1150` 16 B 对齐）：

```text
1150: add (%rbx), %rbp
1153: add $0x1f48, %rbx        ; 8008 B 跨行步长
115a: cmp %rax, %rbx
115d: jne 1150
```

> 这就是 b86 的 Q/C 为什么是 ~1.3×：1000 次访问落在 1000 个不同 4 KB 页上
> （步长 8008 B ≈ 1.955 页），瓶颈是访存延迟/MLP；C 的 4 条指令循环能把更多
> 未完成 miss 塞进 ROB，Q 的 9 条指令循环每轮还多一次栈槽 store。**这是两代
> 编译器共有的既存 codegen 差距，不是回归**，也不在本任务最小修复范围内
> （见 §6 建议）。

**关键**：被测窗口（含热循环）在两代产物里**逐字节相同、虚拟地址相同、对齐相同**。
编译器层面不存在能让这段代码变慢 26.9% 的自由度。

### 4.3 PE：被测窗口连地址都相同

| 项 | 基线（`5d7d3f3`） | 当前（`d7327b6`） |
|---|---|---|
| `.text` Size | `0x11b9` | `0x1231`（+120 B：12 B jmp+nop 出口 + 73 B 冷例程 + 47 B 消息） |
| `.rdata` / `.bss` VMA | `0x140003000` / `0x140004000` | **不变**（.text 增长仍落在 `0x2000` 的节间空档内） |
| 文件大小 | 7,168 | 7,680（+512，只是 `.rdata` 文件偏移按 FileAlignment 后移） |
| 热循环 | `0x140001ea0` 起 7 条（`imul/add/mov/add rsi/add r12/cmp/jl`） | **同地址、逐字节相同** |
| 被测窗口 `0x140001e60..0x140001ee0` | — | **128 B 逐字节相同** |

PE 的 OOM 冷块走 `GetStdHandle/WriteFile/ExitProcess` IAT，`ret` 结尾，**仍然只在
冷路径**。因此 §2.3 的 10.7% 是纯噪声（同代码同地址还被测出 10.7% 差）。

---

## 5. 噪声量化与 76 项回归核对

### 5.1 同一个二进制、同一协议，Δratio 自己就能跳 ±26%

冻结基线编译器 `45ceb22b` **就是生成冻结基线的那份字节**。用它按门禁协议
（`perf_gate.py --only b86_matrix_diag`，两趟 × min-of-5，进程内 ns）原地复跑 5 次：

| 次 | Q/C 实测 | 对冻结基线 Δratio | 本次两趟漂移 | 门禁判定 |
|---|---|---|---|---|
| 1 | `1.188×` | **−11.0%** | 3.7% | improved（"更快"） |
| 2 | `1.453×` | **+8.9%** | 12.5% | OK |
| 3 | `1.679×` | **+25.8%** | 50.1% | SKIP（噪声闸） |
| 4 | `1.355×` | **+1.5%** | 25.4% | SKIP（噪声闸） |
| 5 | `1.326×` | **−0.7%** | 12.8% | OK |

当前发布编译器 `ddf3c9b0` 同样 5 次：`1.472/1.312/1.298/1.390/1.254`
（Δ `+10.3/−1.8/−2.8/+4.1/−6.1%`，其中一次因漂移 50.5% 被噪声闸 SKIP）。
**冻结编译器自己就能跑出 +25.8%** —— 与 task 里的 `+26.9%` 同量级；而当前编译器
5 次的中位 Δ 是 `−1.8%`。两个分布完全重叠，**没有可分性**。

### 5.2 为什么恰是 b86 被点名

- 它是 76 项里**唯一的 20–35 µs 级**负载（基线 C `22.0 µs` < 门禁的 `micro_c_ns=0.5 ms`
  判据；门禁因此把它的 FAIL 门限抬到 50%、判「存疑」不判红 —— 门禁自己知道这类项
  "微秒级不要读比值"）。
- 基线行自身两趟差 `13.7%`（76 项里排第 4），`rep_spread=50.4%`；C 侧 min 在
  已记录的 6 趟里 `14.9…24.0 µs`（`1.61×`），Q 侧 `25.2…34.9 µs`（`1.39×`）。
  门禁把两侧各自 min-of-5、再跨趟取 min 相除，比值因此可以在 `1.26×–1.81×` 间跳。
- 其余 75 项本趟绝对漂移中位 `−1.9%`（Q）/`−0.9%`（C）、p90 ≤ `+2.4%`，说明机器
  整体状态没变；b86 的异常来自"**微秒窗口 + 分离窗口取 min**"这一聚合方式，
  与编译器的指令选择无关（§4 已证明热循环字节相同）。

### 5.3 76 项产物 diff（`45ceb22b` → `ddf3c9b0`）

| 类 | 项数 | 例 | 归因 |
|---|---|---|---|
| `+100 B` | 68 | **b86 `7,089→7,189`（+1.41%）** | `4941ba9a` 冷 OOM 块（PE 为 `+512 B` 文件对齐） |
| `+380…+388 B` | 4 | b52/b48/b4/b61 | v5.65.x 其它优化提交（AVXM/AVXDP 形状对齐、join-fix 合并等，各有报告）；fresh 门禁对 b48/b52/b61 判 IMPROVED、b4 判 OK |
| `+84 B` | 1 | b23_lcs | NN-NESTED-IVAR（门禁判 IMPROVED `−15.0%`） |
| `−72 B` | 1 | b33_startup | v5.64.1 起的内联限流（门禁判 IMPROVED `−75.8%`） |
| `−380 B` | 2 | b3_recursion / b77_rec_fib | BINREC-DP（门禁判 IMPROVED `≈−100%`） |

- 合计 `548,433 → 556,013 B（+1.38%）`；**76/76 项 stdout 校验和一致、0 项不一致**。
- 除 8 项已登记优化外，其余 68 项的变化**只有**"冷块 + 地址平移"（§4.1 的逐条
  objdump diff 对 b86 给出证明；同构发射器对所有程序一致）。
- fresh 门禁（11:15，`ddf3c9b0`）汇总：**67 OK / 7 改善 / 2 存疑 / 0 真实回归 /
  0 体积回归**（PASS）。两个存疑项：
  - `b86_matrix_diag` `+15.6%`：本报告定档噪声；
  - `b42_matrix_transpose` `+14.4%`：用同一"冻结编译器自对拍"复核，冻结编译器
    三次复跑就给出 `+16.9%/+11.0%/+8.1%`，当前编译器 `+9.0%/+16.7%/+9.6%` ——
    同一类协议噪声，不是本提交引入的回归。

---

## 6. 为什么不改代码

1. **没有可改的代码通路**：两代产物在 `[t0, t1]` 窗口内指令逐字节相同、地址相同、
   对齐相同（ELF §4.2 / PE §4.3）。任何"修复"都不可能作用到被计时的代码上。
2. **差异块在冷路径**：唯一产物差异是 OOM 诊断块（堆上限耗尽才执行）与
   `__alloc` 出口的 `jmp`，它们在 b86 的计时窗口里**一次都不会执行**。
3. **还原即基线**：`with_oom=0` 还原后 ELF/PE 与 v5.64.1 逐字节相同（§3.2），
   说明"让 b86 产物回到基线字节"= 回退 OOM 诊断（r2vuln 的健壮性特性），
   会重新引入 v5.65.0 之前没有的 OOM 静默/布局问题；为了一个不存在的回归去
   **回退一个真实特性**是负收益。
4. **重排/对齐也治不了**：把 OOM 块换个位置只会平移数据地址；b86 计时窗口
   不访问被平移的全局（`sum`/`r`/数据指针都在寄存器或栈上，vec 数据在运行期
   堆上），而 `loop_align` 已经是 16（与 gcc `-falign-loops` 同口径），热循环
   在两代里都对齐到 `0x400fb0`。
5. **真实差距在别处**：b86 的 `~1.3×` 来自 Q 循环 9 条指令（`imul` 算
   `r*n+r`、`sum` 走栈槽）对 C 的 4 条指令（`add (mem),reg` 融合 + 指针步进），
   是既存 codegen 差距，两代一致。要动它属于**归纳变量强度削减 + 循环携带量
   常驻寄存器**这一类优化（另一个任务面），而且会影响 76 项产物字节，
   必须走"先方案、后动刀、用冻结基线判改善"的流程，不能夹在回归定档里硬改。

**反汇编级判据**：`b86_base.elf` 与 `b86_cur.elf` 在
`0x400f7f..0x400fe0` 区间 `cmp` 相等（97 B）；PE 在
`0x140001e60..0x140001ee0` 相等（128 B）。这两段就是 `t1−t0` 的机器码。

---

## 7. 复现命令

```bash
# 产物身份（两代编译器各编一次 b86）
wine /tmp/mv2/s3.exe build bench/speed/quelmara/b86_matrix_diag.qma \
  -o /tmp/b86fix/prov/b86_s3.elf --target elf --heap-mb 512 --loop-align 16 \
  --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check      # → b0d23738 / 7089
wine /root/Quelmara/Quelmara/build/qlmc.exe build bench/speed/quelmara/b86_matrix_diag.qma \
  -o /tmp/b86fix/prov/b86_ddf3.elf --target elf --heap-mb 512 --loop-align 16 \
  --hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check      # → 8f25e6 / 7189

# 交替 A/B（3 轮 × min-of-11；A/A 对照把 --item 换成同一文件两次）
python3 /tmp/b86fix/ab2.py --target elf --rounds 3 --reps 11 --prefix 'taskset -c 22' \
  --item base=/tmp/b86fix/art/b86_base.elf \
  --item cur=/tmp/b86fix/art/b86_cur.elf \
  --item C=/tmp/b86fix/art/b86_c --out /tmp/b86fix/official/ab_elf.json

# 同一编译器按门禁协议自对拍（冻结编译器 ×5）
python3 tools/dev/perf_gate.py --qlmc /tmp/mv2/s3.exe --only b86_matrix_diag \
  --out /tmp/b86fix/gateonly/frozen_$i --json-out /tmp/b86fix/gateonly/frozen_$i.json

# 二分：with_oom=0 还原编译器，再编 b86 比对基线字节
cp -a bootstrap std Quelmara.toml /tmp/b86fix/oomrev/
sed -i 's/^    let with_oom = 1$/    let with_oom = 0/' /tmp/b86fix/oomrev/bootstrap/qlmc/qlmc.qma
cd /tmp/b86fix/oomrev && wine /root/Quelmara/Quelmara/build/qlmc.exe build \
  bootstrap/qlmc/qlmc.qma --target win -o /tmp/b86fix/boot/oomrev.exe   # → f1e22ad0
```

---

## 8. 证据文件（`/tmp/b86fix/`）

| 路径 | 内容 |
|---|---|
| `art/b86_base.elf|.win`、`b86_cur.elf|.win`、`b86_c`、`*.dis` | 两代 b86 产物 + 反汇编 |
| `prov/b86_s3.elf`、`prov/b86_ddf3.elf`、`prov/b86_oomrev.elf|.win` | 复现的产物身份（≈ 三份 md5） |
| `official/aa_elf.json`、`official/ab_elf.json`、`official/ab_pe.json` | 正式 A/B（3 轮 × 11） |
| `gateonly/frozen_*.json|log`、`gateonly/cur_*.json|log` | 冻结/当前编译器各 5 次门禁协议复跑 |
| `b42/frozen_*.json`、`b42/cur_*.json` | b42 存疑项同法复核 |
| `analysis/diff76.json`、`analysis/b86_ratios.json` | 76 项产物 diff、6 趟 b86 逐轮数据 |
| `boot/oomrev.exe`（`f1e22ad0`）、`boot/fp_q1..q3.exe`（`ddf3c9b0`） | 二分编译器、自举不动点 |

---

## 9. 验收对照

| 验收项 | 结果 |
|---|---|
| b86 Q/C ≤1.45× / Δratio ≤+10%（受控测量） | **1.379× / +2.3%** ✅（A/A 噪底 +2.9%，配对 CI 含 1.0） |
| 判伪影时须有 3 轮 A/B + 反汇编 + 二分 + 量化证据 | ✅ §2 / §3 / §4 / §5 |
| 76 项无 >2% 真实回归 | 产物面：冷块/平移 68 项、已登记优化 8 项；stdout 76/76 一致；fresh 门禁 0 fail；2 个 suspect 均被"冻结编译器自对拍"证伪 ✅ |
| 自举不动点 | q1 == q2 == q3 == `ddf3c9b0` ✅ |
| check_docs / check_cases --strict --max-gap 108 | check_docs `PASS`（849 份 Markdown，无过期断言/索引完整/数字单一来源）；check_cases `RATCHET PASS：108 <= 108` ✅ |
| 三端夹具 | 未改代码 → 三端产物形状不变，无新增夹具需求 ✅ |
| 工作树/提交纪律 | `wt-b86fix` 分支 `b86fix`（从 `c281877b`）；仅文档；不 push、不合并、不改主树/VERSION/RELEASE ✅ |
