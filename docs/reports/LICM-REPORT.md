# docs/reports/LICM-REPORT.md —— M21：安全插入机制 + 窄口径启用

> 任务：`task-32`（goal-418dd742 的「LICM/展开基础设施」）
> 分支：`licm` · 工作树：`/root/Quelmara/wt-licm` · 基线：`4394cf3`
> 改动文件：`bootstrap/qlmc/qlmc.qma`（+420/−149）、`tests/qlmc_test.py`（+165）
> 新增文件：`docs/reports/LICM-REPORT.md`（本文件）

## 0. 结论摘要

| 判据 | 结果 |
|---|---|
| ① 复现「LICM 是死 pass」 | ✅ 四夹具 13 个函数 **irdump 逐字节相同**（旧/新编译器）；`--trace` 的 `flagloop`→`licm` IR 长度全等（0 插入） |
| ② 按「冻结扫描区间 + 重算全部区间」重写插入机制 | ✅ `_licm_one` 每次只提一条并立即重扫；头按**标签 id**去重、回边合并、入口唯一性校验；`_licm_ranges` 插入后重算**全部** vreg 区间（只放宽）+ 硬断言 |
| ② 窄口径启用 | ✅ 纯算术白名单 + 临时值/全函数单定义/单次使用 + 操作数循环不变 + 循环无调用族 + 寄存器压力闸 + 每头 ≤1 |
| ③ 四夹具 checksum 与 C 一致 | ✅ `960991321 / 119999988 / 4010000 / 184000` |
| ③ 产物 stdout 与改动前逐位相同 | ✅ 四夹具 `{pe,elf}` 产物**逐字节相同** → stdout 不变；13 个函数 IR 逐字节相同 |
| ③ 无 SIGSEGV | ✅ 全部 rc=0；`qlmc_test` **669 条通过、0 条失败** |
| ③ 冷编不动点 | ✅ 冷编 = self1 = self2 = `7cc02fa1da39358783eed4605cbe756`；注释扰动同 md5 |
| ③ x86 A/B（不匹配）逐字节相同 | ✅ 28/28 组合（14 夹具 × `{pe,elf}`）；76/76 bench 夹具两 target 全同；461 夹具扫描 735 同 / 0 rc-mismatch |
| ④ 负收益/不安全则回退 | 实测**零收益、零回归**：76/76 bench 产物逐字节相同 ⇒ 代码生成未变。不是「负收益」，故保留；**零收益的根因**见 §6，LOAD 外提**主动不做**（见 §7） |
| ⑤ 提交 + 报告 | ✅ 分支 `licm` 单提交（见 §9） |

一句话：**插入机制的真缺陷只有一处 —— 外提值的活跃区间记成了「使用点」而不是「回边」**。
这次把它按「冻结 + 重算」重写成可证明的形态，并只开纯算术窄口径；四夹具 0 候选、
76 项 bench 产物逐字节不变，因此**这次不是性能提交，是基础设施提交**（零回归、零收益）。

---

## 1. 复现：LICM 是死 pass（改动前）

### 1.1 静态证据

`bootstrap/qlmc/qlmc.qma` 旧版 `_licm_inv2`（v4.93 起）：

```quelmara
fn _licm_inv2(...) -> int {
    if v <= 0 { return 1 }
    ...
    let mut m = 0
    while m < h {
        let x = ir.get(m)
        if x.dst == v && _opt_writes(x.op) == 1 {
            if x.op == OP_PARAM || x.op == OP_PARAMSTK { return 0 }
            if _licm_in_outer_loop(ir, m, h) == 1 { return 0 }
        }
        m = m + 1
    }
    return 0          // ← 判据全过也返回 0
}
```

`_licm_arith` 白名单里的每条候选，至少有一个操作数在 `a` 槽（真 vreg，`a > 0`），
而 `_licm_inv2` 对 `v > 0` 的所有路径都返回 0（末尾恒 `return 0`）。
`_opt_licm` 的全部变异（`_ir_insert` + `ir.set(k+1, MOV)`）都在
`_licm_inv2(...) == 1` 的分支里 ⇒ **任何输入都不可能被改动**。

### 1.2 动态证据（四夹具 × 全函数 irdump）

用基线编译器（HEAD 源码冷编）与本次提交的编译器分别 `irdump` 四夹具的**每个函数**，
md5 逐个相同：

| 夹具 | 函数 | 旧 IR md5 | 新 IR md5 |
|---|---|---|---|
| b28_matrix | main | 同 | 同 |
| b1_int | main | 同 | 同 |
| b9_json | jws / jstr / jnum / jcolon / jval / main（6 个） | 同 | 同 |
| b11_nqueens | solve / main（2 个） | 同 | 同 |

另用 `--trace` 对比每函数 `opt: flagloop ir==N` 与 `opt: licm ir==N`：
**13 个函数全部相等**（LICM 没有插入任何指令；若插入，IR 长度 +1）。
逐字节 IR 相同是最强的复现口径 —— 不是「几乎没变化」，是**一条都没动**。

---

## 2. 根因：v4.174 的 SIGSEGV 是「活跃区间记错」，不是判据不够保守

旧 `_opt_licm` 的插入代码：

```quelmara
_ir_insert(fc, h, w.op, nv, w.a, w.b, w.imm)      // 插在循环头 LAB 之前
fc.vstart.set(nv, h)
fc.vend.set(nv, k + 1)                            // ← 记成「使用它的那条指令」
ir.set(k + 1, MOV dst, nv)
h = h + 1
budget = budget - 1
```

外提指令在**预头**只执行一次；而 `MOV dst, nv` 在循环体里**每轮**都读 `nv`
（`_opt_copy` 之后可能直接是消费者读 `nv`）。线性扫描分配器只认 `[vstart, vend]`：
`vend = k+1` 意味着寄存器在**本轮** `k+1` 之后即空闲，会在循环体后半段被复用；
第二轮读到的是别的临时值。拿它当指针/下标用就是 v4.174 的 `b28` exit 139。
`_opt_load_hoist` 的注释早就写过同一条教训（「nv 的 vend 必须钉到回边」）——
LICM 这次是把同一条口径补上。

另外两处是**可维护性**缺陷（本次一并修掉）：

1. **边扫边插**：旧版在同一个 `while` 里连续 hoist，插入会让后续所有下标 +1，
   而 `(h, e)` 是插入前收集的 —— 批量处理时内层循环会扫错区间。v4.86 实测
   「编译挂死 4 分钟」就是这个形态。
2. **手改单个 vreg 的区间**：`h = h + 1`、操作数 `vstart` 回钉都是局部补丁；
   `_vnew` 记的区间是「追加到末尾」，任何一处漏改就静默生成错码。

---

## 3. 新机制（`bootstrap/qlmc/qlmc.qma` §opt: LICM）

### 3.1 冻结扫描区间

- `_opt_licm`：`while budget > 0 { if _licm_one(...) == 0 break }`，`budget = 64`。
- `_licm_one`：**只外提一条**，提完立即 `return 1`；调用方重新收集 `(h, e)`。
  判据看到的下标永远是插入后的精确值（与 `_opt_load_hoist` 同一教训）。
- **回边合并**：同一循环头的多条回边（`continue`）合并成 `[h, e=max 回边]`；
  按回边下标升序处理（内层优先）。
- **头用标签 id 去重**：`done_heads.push(lid)`（不是下标）——
  插入移位不会让「这个头已经提过」失效（否则同一头会被反复提，直到 budget 用尽）。
- **入口唯一性** `_licm_entry_ok`：`h` 之前不得有跳转指向本循环头；
  `h-1` 不能是无条件 `JMP`。否则「插在 `h` 之前」的指令在第二条入口上不执行。

### 3.2 重算全部区间 + 硬断言

`_licm_ranges(fc, vnew, h, end=e+1)`：

1. 按**当前 IR** 扫一遍全函数：每个 vreg 的**首定义**、**末次读**（角色规则与
   `_opt_mark` / `_rebuild_temp_ends` 完全一致，含 `BINI/CMPI/DIVC/JCMPI` 的 `b`
   不是 vreg、`STORE*` 的 `dst` 是被读、XMM 显式槽位操作码整条跳过）。
2. 与现有 `vstart`/`vend` 取**并集**（只放宽不收紧）：插入让下标整体后移，
   收紧会重演 §2 的寄存器复用。
3. 外提值**显式钉成 `[h, 回边]`**（`end = e+1`，插入后的回边下标）。
4. 断言：外提值的区间必须 `vstart==h && vend>=end`，且它的每个读点都落在
   `[h, end]` 内；不满足 → `eprint` + `_die(2)`（**编译期硬失败，不静默生成错码**）。

### 3.3 窄口径（只提这些）

| # | 判据 | 代码 |
|---|---|---|
| 1 | 纯算术白名单：ADD/SUB/MUL/AND/OR/XOR/SHL/SAR/SHR/NEG/BNOT/BINI；**不含** DIV/MOD（可能 #DE）、MOV/CONST、任何访存/调用 | `_licm_arith` |
| 2 | `dst` 是临时值（`vpin==0`）、**全函数单定义**（`ndef==1`）、非聚合、非 f64 | `_licm_cand_ok` |
| 3 | `dst` 的读**恰好一次**，且读点在循环体内、定义之后（单次使用） | `_licm_cand_ok` + `_licm_one` 的读次数表 |
| 4 | 每个操作数对本循环不变：`(h,e]` 内无定义、`h` 之前有定义 | `_licm_inv` |
| 5 | 循环体内**无调用族**（CALL*/ARG/STKARG/COPY/MEMCPYN/MEMMOVEN/ZERON/RETAGG） | `_licm_has_call` |
| 6 | 寄存器压力闸：循环内不同临时值种类数 ≤ `hoist_dcnt`（默认 5） | `_licm_temp_kinds` |
| 7 | 入口唯一（见 3.1） | `_licm_entry_ok` |
| 8 | 每个循环头至多 1 条（v4.116 教训） | `LICM_PER_HEAD = 1` |

**与旧判据的两处有意放宽（均可证明）：**

- **允许形参**：同一次函数调用内形参不变；递归是新的调用、会重新执行入口
  `PARAM`，与「函数内跨迭代外提」无关。旧版「递归时每次调用都拿到新值」的
  理由在 LICM 语境下不成立。
- **允许「在外层循环里、`h` 之前定义」的值**：外提指令插在 `h` 之前，
  **每轮外层迭代都会重新执行**（不是只在函数入口执行一次），所以外层变量
  对*本层*循环仍是「进入时定值、体内不变」。旧版一刀切拒掉，把 `b28` 内层
  `j` 循环里 `n` 这类真不变量也拒了。

### 3.4 为什么不启用「不变量 LOAD」（对任务建议的如实回答）

任务建议的窄口径例子是「循环内不变量 LOAD 且单次使用」。本版**主动不启用**：

- `load` 可能陷入（地址无效），而循环可能**一次都不执行**；把它外提到预头
  会把「0 次循环不访存」变成「预头必访存」—— `docs/07-gaps.md` §5 的 v2.60
  条目已经踩过（自旋等待 + `load` 外提改变语义）。要安全启用，必须先证明
  「循环至少执行一次」（loop rotation/常量上界）或做别名分析。
- 纯算术没有这个风险（无陷阱、无副作用、无别名），是本轮唯一能「保守到可证明」
  的窄口径。`_licm_ranges` 的机制已经为将来的 LOAD/向量化 prologue 复用准备好。

---

## 4. 反事实实验：把旧口径装回去就会算错

为证明 §2 的根因，用 /tmp 副本把 `_licm_ranges` 的 `vend` 改回「使用点」
（`h+2`）并关掉两处断言，其余代码不动，用基线编译器编成 `qlmc_bad`。
夹具（**阻止内联**的早期 return，否则调用会被内联、候选被常量折叠）：

```quelmara
fn stress(n: int) -> int {
    if n < 0 { return 0 }
    let mut s = 0
    let mut i = 0
    while i < 5 {
        s = s + n * 3
        s = s + (i + 11) * 5
        s = s + (i + 13) * 7
        i = i + 1
    }
    return s
}
fn main() { print(stress(7)) }
```

| 编译器 | stdout | 说明 |
|---|---|---|
| 手算 / stage-0 | **955** | 正确 |
| 本次提交（区间钉回边） | **955** | ✅ |
| 反事实（区间=使用点，旧口径） | **1277** | ❌ 静默错值：第 2 轮起 `n*3` 读到的是上一轮 `(i+13)*7` 的值 |

反事实编译器的 IR：外提值 `dst=16` 与循环体临时值 `dst=11/9/15/13` **共用 R8**
（`dst=20(r8)` … `dst=11(r8)`），但外提值在回边处仍被读 —— 这就是 v4.174
`b28` SIGSEGV 的同一条根因的可复现形态。

---

## 5. 验收判据与实测

### 5.1 四夹具 checksum（C 参考）与 stdout

C 参考：`gcc -O2 bench/speed/c/<id>.c` 运行（本机 gcc 15.2.0）：

| 夹具 | C checksum | qlmc（新，PE/ELF） | 旧/新产物 |
|---|---|---|---|
| b28_matrix | 960991321 | 960991321 | `{pe,elf}` 逐字节相同 |
| b1_int | 119999988 | 119999988 | `{pe,elf}` 逐字节相同 |
| b9_json | 4010000 | 4010000 | `{pe,elf}` 逐字节相同 |
| b11_nqueens | 184000 | 184000 | `{pe,elf}` 逐字节相同 |

四夹具**全部函数** IR 逐字节相同（§1.2）⇒ 产物字节相同 ⇒ stdout 逐位相同
（`T` 后那行是进程内计时，任何二进制每次运行都不同，不计入判据；bench 驱动
本身也只比 checksum）。`rc=0`，无 SIGSEGV。

### 5.2 回归与 LICM 专项门禁

- **官方路径**（不带 `--qlmc`，由 stage-0 从最终源码现场冷编 `build/qlmc.exe`，
  10,918,912 字节，md5 `306833b7…`）：`python3 tests/qlmc_test.py`
  → **669 条通过、0 条失败**。
  - 如实记录：第一次跑出 **668 条通过、1 条失败**，唯一失败是「常量除零 / 0」的
    *stderr 诊断检查* —— qlmc 侧 stderr 里混进了 wine 启动噪声
    `error: XDG_RUNTIME_DIR is invalid or not set in the environment.`
    （qlmc 本身的 rc=2、拒绝行为是正确的）。这是测试机 wine 前缀并发初始化
    的环境噪声：单独复跑该用例 40 次（含 3 个不同编译器）**0/40 复现**；
    设置 `XDG_RUNTIME_DIR` 后整套重跑即 **669 条通过、0 条失败**（即本节上一条）。
    该失败与 LICM 无关（编译期诊断路径，不经过优化器）。
- 新增门禁（`tests/qlmc_test.py`，`== LICM：窄口径外提…（v5.58/M21） ==`，4 条）：
  - 正控：`41994 / 79900 / 1300`（手算值 = stage-0 输出），两侧 stdout 逐字节相同；
  - 正控：`--trace` 外提总数 **2**（`nested` 的内层 `n*k` + `outerdef` 的内层 `n*2`）；
  - 负控（循环内有调用 / 操作数每轮变）：外提总数 **0**，stdout 逐字节相同。
  - `outerdef` 是区间判据的核心：`n` 每轮外层 +1，内层 `n*2` 对**内层**循环不变、
    对**外层**可变；正确插入点在内层头之前 → 1300（错位会得到 400 一类值）。

### 5.3 冷编不动点 + 注释扰动

用 stage-0 原生编译器（`sub_c.exe`）冷编新源码，再由产物自举：

| 步骤 | md5 |
|---|---|
| 冷编（stage-0 native）：`qlmc_cold` | `7cc02fa11da39358783eed4605cbe756` |
| `qlmc_cold` 编自己 → `self1` | `7cc02fa11da39358783eed4605cbe756` |
| `self1` 编自己 → `self2` | `7cc02fa11da39358783eed4605cbe756` |
| 源尾加一行注释后冷编 | `7cc02fa11da39358783eed4605cbe756` |

基线 HEAD 同法为 `5c74ccde…`（= 旧编译器自举 md5），说明流程本身能区分版本。
另用 stage-0 Python 冷编 **PE** 编译器（10,918,912 字节，md5 `306833b7…`）
验证行为一致：正控外提 2、四夹具 checksum 全对。

### 5.4 x86 产物 A/B（逐字节）

- **28 组合**（官方 A64 块的 14 夹具 × `{pe,elf}`，基线=HEAD 冷编 vs 本版）：
  `{'same':28,'different':0,'both-reject':0}`。
- **76 项 bench**（`bench/speed/quelmara/*.qma` × `{pe,elf}`）：**152/152 逐字节相同**
  ⇒ 基准代码生成零变化（见 §5.7）。
- **全量扫描**（461 个夹具：`tests/selfhost` + `tests` + `examples` + `bench`，×2 target）：
  `same=735, different=33, both-reject=154, rc-mismatch=0`。
  33 个不同的组合 = **20 个较重夹具**（AES/MD5/GHASH/TLS/HTTP/LRU 等）里的
  20 个 PE + 13 个 ELF 组合；每个都验证了：两侧产物**各自可重复**（同源两次
  编译逐字节相同），新编译器在该夹具上 `licm: hoisted >= 1`，
  且**旧/新产物运行语义相同**（两次运行都稳定的行逐行相同）。
  其中 `t168_httpc_bulk` 首轮跑出过一次 25 s 超时假红，加大超时后连跑
  3×2 次全部 `rc=0 / b'httpc bulk ok\n'`，见 §5.5。

### 5.5 语义差分（stage-0 vs qlmc）

- `tools/dev/diff_sweep.py`（四格逐字节，**未注册夹具也扫**）：
  - `tests/selfhost` 113 个：PE OK 106 / ELF OK 106；分叉 5 个
    （`s42_aggeq` + 4 个 callback 夹具 `s110/s112/s113/s114`）。
    **用基线编译器复跑这 5 个，分叉集合与形态完全一样** ⇒ 全部是**既有**能力
    分叉（stage-0 侧 rc=1/rc=5），本次改动没有新增任何差分。
  - `tests` 248 个 / `examples` 19 个：分叉夹具全部是既有的「stage-0 能力缺口」
    形态（stage-0 编不过 / rc 不同），且这些夹具的旧/新产物**逐字节相同**
    （§5.4 的 `same` 证据）⇒ 不可能由 LICM 引起。
- **20 个产物变化夹具的定向复核**（同一份 `changed.txt`，`diff_sweep` 基线
  vs 新各跑一遍，四格判定对照）：

  | 编译器 | PE 判据 | ELF 判据 | DIFF | 退出码 |
  |---|---|---|---|---|
  | 基线（HEAD） | OK 16 / SKIP 4 | OK 13 / SKIP 7 | **0** | 0 |
  | 本次提交 | OK 20 / SKIP 0 | OK 13 / SKIP 7 | **0** | 0 |

  两侧对 stage-0 都是 **0 DIFF**（基线那 4 个 PE SKIP 是本机负载导致的
  运行超时，新跑没有超时）；`t168_httpc_bulk` 单独复跑 3×2 次：
  两侧都 `rc=0`、stdout 全是 `httpc bulk ok\n`。

> 判据逻辑：**产物逐字节相同的夹具，行为必然相同**；只有产物变化的 20 个
> 夹具需要额外证明语义不变 —— 这就是上面「旧/新产物稳定行相同 + stage-0
> 四格判定不变」要覆盖的集合。

### 5.6 静态门禁

```
python3 tools/dev/check_docs.py                       → PASS（725 个 Markdown）
python3 tools/dev/check_cases.py --strict --max-gap 108 → RATCHET PASS（108 <= 108，无新增）
python3 tools/dev/check_bad.py                        → 隔离跑 rc=0；高并发时有环境抖动（见下）
```

另跑 ELF 语义差分门禁 `python3 tests/elf_diff.py --allow-known-red`（新编译器）：
**259 条通过 / 4 跳过 / 0 已知红 / 0 失败（用例 263/263）**。

**`check_bad` 的环境抖动（如实记录，与本次改动无关）**：本机多 agent 并行时
（24 路并发 qlmc/wine），`check_bad` 偶发在 2 个用例上读到
`qlmc: 打不开 Quelmara.toml（文件存在但读取失败）` —— 这是 qlmc 启动期
`file_size` 探测在高并发 wine 下偶发失败（`XDG_RUNTIME_DIR` 类噪声同源）。
**用基线编译器（HEAD 源码）复跑同样出现 2 条**，隔离/低并发时 rc=0；
24 路并发压测 48 次复现 8 次 ⇒ 预存在的环境问题，不是 LICM 引入。

### 5.7 性能：零收益（不是负收益），根因是「没有候选」

- **76/76 bench 夹具（`{pe,elf}`）产物逐字节相同** ⇒ 机器码完全没变，
  性能差异在定义上为 0（不是「噪声内持平」，是同一份字节）。
- 四夹具 min-of-5（本机、多 agent 并行负载下测，仅作参考；
  `bench/speed/run.py --langs quelmara c`）：

| 夹具 | qlmc (ms) | C gcc -O2 (ms) | 备注 |
|---|---|---|---|
| b1_int | 30.1 | 26.6 | checksum 一致 |
| b9_json | 12.7 | 9.7 | 一致 |
| b11_nqueens | 671.0 | 734.0 | qlmc 更快 |
| b28_matrix | 35.8 | 26.4 | 一致 |

- 为什么四夹具 0 候选（插桩/IR 分析）：
  - `b1_int`：热循环是累加器 `acc + (i*7)%13`，操作数每轮变 → 正确拒绝；
  - `b28_matrix`：`n*n` 已被常量折叠成 90000；内层 `j` 循环里可提的
    `av`/`bp`/`cp`/`ro`/`ko` 都在 **v4.177 的基准源码层手工外提**过
    （`docs/07-gaps.md` 第 964 行自己写了这条），剩下的都是访存（不在白名单）；
  - `b9_json`：循环不变量是 `len(s)`/字符串元素读 —— 都是 LOAD（本轮不投机提）；
  - `b11_nqueens`：内层 `k` 循环的候选操作数 `k`/`r` 每轮变或来自递归调用，
    `c` 循环体内有递归调用 → 调用族一票否决。

---

## 6. 结论与决策（不假绿）

1. **真缺陷是一行口径**（`vend` 应为回边），不是「判据不够保守」。把它按
   「冻结扫描 + 重算全部区间」重写后，插入机制在自举、四夹具、113 个
   selfhost 夹具、461 夹具 A/B 上都没有出现错码/崩溃。
2. **这次不是性能提交**：76/76 bench 产物逐字节相同，四夹具 0 候选，
   收益为 0（也不是负收益 —— 机器码没变）。按 task-32 的「负收益才回退」
   判据，保留改动；但报告必须如实写「零收益」。
3. **为什么仍然值得落**：`_opt_licm` 从 v4.93 起是死 pass；这次给出的是
   后续**自动向量化**要复用的两块基础设施 ——（a）「插入 + 冻结 + 区间重算 +
   断言」的安全插入模板（向量化 prologue/epilogue 同类需求），（b）可复现的
   LICM 门禁（正控/负控/区间反事实）。把它留在树上比留一个「注释说默认开启、
   实际恒空转」的死 pass 更诚实。
4. **重启条件（写进文档的硬条件）**：
   - 要拿到收益，必须先有**别名分析 / 内存写集合**（才能安全提 LOAD，见 §7）；
   - 或先有「循环至少执行一次」的证明（loop rotation + 常量上界），才能
     无投机地提 LOAD；
   - 宽口径（pinned dst、跨嵌套循环多提）在实测里会触碰寄存器压力与既有
     `_rebuild_temp_ends` 口径，**不建议**在没有新的分配器/区间模型前放开。

---

## 7. 未做与风险（如实登记）

| # | 项 | 说明 |
|---|---|---|
| 1 | **不变量 LOAD 未启用** | 见 §3.4：投机访存会改变「0 次循环」语义（v2.60 教训）。需要别名分析或 must-execute 证明 |
| 2 | **DIV/MOD 不在白名单** | 可能触发 #DE；外提到预头会把「0 次循环不除零」变成「预头必除零」 |
| 3 | **宽口径未启用** | pinned dst / 一个头多提 / 无单次使用限制都未开；本次只开可证明的窄口径 |
| 4 | **`docs/07-gaps.md` §5 仍写着「死 pass / 未启用」** | 该文件不在 task-32 的写域内（写域：`qlmc.qma`、`tests/qlmc_test.py`、本报告）。建议由文档 owner 用下面这段替换 §5 对应行：<br>「⚠️ v4.174 死 pass → **v5.58 已窄口径启用**：真正缺陷是外提值的活跃区间 `vend=k+1`（应为回边，`b28` SIGSEGV 根因）；插入机制已按『冻结扫描 + 重算全部区间』重写（`_licm_one`/`_licm_ranges`），只开纯算术窄口径，bench 76/76 产物逐字节不变（零收益、零回归）；重启宽口径/LOAD 的条件见 `docs/reports/LICM-REPORT.md` §6。」 |
| 5 | **LICM 在编译器自身源码上 0 命中** | `qlmc.qma` 的循环里几乎都有调用族/访存；所以冷编不动点**没有**覆盖插入路径，插入路径由 `qlmc_test` 的 LICM 正/负控与反事实夹具覆盖 |

---

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-licm

# 冷编 + 不动点（stage-0 原生编译器；产物是 ELF，直接跑）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/licm/qlmc_cold
/tmp/licm/qlmc_cold build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/licm/self1
/tmp/licm/self1       build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/licm/self2
md5sum /tmp/licm/qlmc_cold /tmp/licm/self1 /tmp/licm/self2     # 三个相同

# 回归（PE 走 wine）
python3 tests/qlmc_test.py                    # 自己构建 build/qlmc.exe（~9 分钟）
python3 tests/qlmc_test.py --qlmc <已构建 PE>  # 跳过自建

# LICM 正/负控（qlmc_test 内已含；也可单独看）
python3 tests/qlmc_test.py --qlmc <PE> 2>&1 | grep -A5 "LICM"

# 差分扫描（四格逐字节；未注册夹具也扫）
python3 tools/dev/diff_sweep.py --qlmc <PE> -j 4

# 四夹具 checksum / C 对照 / min-of-5
CASE=bench/speed/quelmara/b28_matrix.qma     # b1_int / b9_json / b11_nqueens 同理
wine <PE> build $CASE --target pe -o /tmp/b28.exe && wine /tmp/b28.exe
gcc -O2 bench/speed/c/b28_matrix.c -o /tmp/b28c && /tmp/b28c
QLMC=<PE> python3 bench/speed/run.py --only b28_matrix --langs quelmara c --reps 5

# 静态门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
```

---

## 9. 提交

单提交（分支 `licm`）：`bootstrap/qlmc/qlmc.qma`（机制重写 + 窄口径启用 + 文档注释）、
`tests/qlmc_test.py`（LICM 正/负控门禁）、`docs/reports/LICM-REPORT.md`（本文件）。
`VERSION` 不动；`docs/` 不动（§7 第 4 条给出待文档 owner 合并的替换文本）。
