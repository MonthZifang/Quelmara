# STORE-SELECT-REPORT —— 条件存储选择（单 store 形态，b23 主攻）

> 任务：`task-69`（v5.60 窄口径 if-conversion）。分支 `storesel`，基线 master `55de5c0`。
> 目标锚：`goal-418dd742` 性能追平 C；证据入口 `PERF-RESIDUAL-AUDIT.md`（b23_lcs 2.2×）。
> 结论：**转换已实现且正确、零回归、产物差异全部可解释；但 b23 实测提速约 6–8%，
> 未达到任务书 ≥10% 的判据**。按纪律不假绿 —— 代码留在分支上，是否合入由 Lead 决定；
> 数据、根因与不达标的边界都在本文里。

## 0. 摘要

| 项 | 结果 | 判据/证据 |
|---|---|---|
| 形状识别 | `if a <cmp> b { mem_store64(p,o,a) } else { mem_store64(p,o,b) }` → 单次地址计算 + `cmp; cmovcc; store` | irdump §3.1、反汇编 §3.2 |
| b23_lcs 提速 | **约 6–8.5%**（交替 min-of-7 两套实验：中位 6.6–7.3%、最好 10.7%；合并当前 master 后官方两趟对拍 8.4–8.5%） | §4 两套独立测量 + §4.4 合并后实测 |
| 判据（≥10%） | **未达成** | §4.3 |
| 非匹配产物不变 | PE 304 组 + ELF 294 组逐字节相同；14 条差异**全部**是可解释的命中形状（含 std 三处） | §5.1 |
| A64 产物不变 | 276 个夹具：150 相同 / 126 两侧同拒 / **0 差异** | §5.2 |
| 行为一致 | 新夹具 stage-0 与 qlmc stdout/rc 逐字节相同；`qlmc_test` 735 通过 / 1 失败（**环境端口冲突**，隔离复跑两侧一致） | §5.3 |
| 冷编不动点 | 三份编译器 sha256 全等：`856d6a43…` | §5.4 |
| 门禁 | docs / bad / cases / frame_slots / op_names / static_words / names / origin / backlog_gen / backlog_status + `gate_all --only aux` 10 项全 PASS | §5.5 |

## 1. 改动

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | 新增 `IFCONV_CC_REG = 17`；新增 `_ifconv_same_place` / `_ifconv_same` / `_ifconv_store_arm` / `_ifconv_store_try` 四个 lowering 期函数；`_lower_stmt` 的 `S_IF` 分支在 `_ifconv_try` 之后加一行调用；`_emit_cmovc` 增加寄存器比较模式分派 + 新发射器 `_emit_cmovc_reg` |
| `tests/store_select.qma` | 新增夹具：max / min / 反序映射 / 常量下标四个正例，两臂地址不同 / 缺 else / 值不是比较操作数 / 不同 base / f64 条件五个负例 |
| `tests/qlmc_test.py` | 注册 `("store_select", "tests/store_select.qma")`（2 元组，stage-0 能跑） |
| `docs/BACKLOG.md` | `backlog_gen.py --write` 纯重生成（CASES 178→179、总数 275→276、`_lower_builtin` 行号整体下移） |
| `STORE-SELECT-REPORT.md` | 本文 |

改动**没有**新增 IR opcode（复用 `OP_CMOVC` 的第 17 号条件码模式），因此
`irdump` 名字表（96 项）、`op_names` 门禁、DCE/活跃区间/`--check-opt` 的
"读—改—写"判据全部沿用既有条目，A64 后端一行未动。

## 2. 设计与失败方向

### 2.1 形状判据（全部满足才转换；任一不满足 → 一行 IR、一个 vreg 都不发）

1. 两臂各**恰好一条**语句，都是内建 `mem_store64(base, off, val)`
   （不是用户同名函数；`_fn_index` 判定与 `_lower_builtin` 同口径）；
2. 两臂的 `base` / `off` 是**同一个简单表达式**（`_ifconv_same_place`：同名
   变量且解析到同一槽，或同值同类型字面量）——地址逐位相同才能合成一条 store；
3. 条件是 `<纯 int 表达式> <c 比较> <纯 int 表达式>`（六种比较全认，**两变量
   比较也认**，正是 b23 的 `pv > cv`），两侧都过 `_ifconv_pure`
   （无调用、不读内存、不陷入、无 `/` `%`）；
4. 两臂存的值恰好是条件的**两个操作数**（顺序可互换；互换时条件取反向
   `_ifconv_inv`）。这是 `Ir` 四槽的硬约束：装不下"两个比较操作数 + 两个候选值"，
   而 max/min 写法天然满足；
5. 只在 x86-64 的 PE/ELF 目标上生效（`_cur_arch() == ARCH_X64` 且
   `fc.target ∈ {0,1}`）；A64 一行不动，产物逐字节不变；
6. 帧余量不足 8 槽就不转换（`fc.cells.get(C_ST) + 8 > _slot_limit()`），
   不和 416 槽上限对撞。

### 2.2 降级（命中时）

```
addr = &p[o]                    // 地址只算一次（常量下标 ×8 折成 ADD，同
                                // _bi_lower_mem_store64 的地址通路）
dv   = v2                       // 假值（= 比较右操作数）
av   = v1                       // 真值（= 比较左操作数）
CMOVC dv, av, dv, imm=17|cc     // dv = (av <cc> dv) ? av : dv
STORE [addr] = dv               // 一条 store
```

`OP_CMOVC` 的模式 17（`IFCONV_CC_REG`）语义是 `dst = (a <cc> b) ? a : dst`：
`dst`/`b` 是同一个 vreg，`a` 是"真值"。发射器 `_emit_cmovc_reg` 恰好两条：

```
cmp  a, b          // b 在帧槽时用 cmp reg,[rbp+disp]
cmovcc dst, a
```

`dst` 落帧槽时先 `mov rdx,[slot]`（mov 不改标志）再条件采纳、写回，与既有
`_emit_cmovc` 的帧槽路径同构。`OP_CMOVC` 的活跃区间/DCE/`--check-opt`
"读—改—写 dst"判据是 v5.58 就有的，本模式**不需要任何新特判**。

### 2.3 为什么不用"物化 bool + test/cmovne"

那要 `setcc + movzx + test + cmovne` 四条；`wt-ifstore` 的实测是 b23 **慢 6.7%**。
本模式去掉 `setcc/movzx/test`，只余 `cmp + cmovcc` 两条，方向才是正的。

## 3. 结构证据

### 3.1 IR（`qlmc irdump tests/store_select.qma max_store`）

```
111  MOV    dst=77(r8)  a=70  b=0  imm=0
112  CMOVC  dst=77(r8)  a=64  b=77 imm=73014444047
113  STOREX dst=77(r8)  a=57  b=62 imm=0
```

`imm = 73014444047 = (17 << 32) | 15`：模式 17（寄存器比较）、条件码 15（`cmovg`）。
`a=64` 是 `x`（真值），`b=dst=77` 是 `y`（假值）。旧编译器这同一个内层是
`cmp + jle + 两条 store`。

### 3.2 机器码（b23 内层，`objdump -D -b binary`）

```
mov  -0x58(%rbp),%r8     ; dv = cv（MOV 折进了槽装载）
mov  -0x50(%rbp),%rax    ; x
cmp  %r8,%rax            ; cmp x, cv
cmovg %rax,%r8           ; x > cv ? x : cv
mov  -0x40(%rbp),%rax    ; cp（数据指针，被分配器外溢）
mov  %r8,%rcx
mov  %rcx,0x0(%rax,%r13,8)
```

内层**没有分支**，`cmovg/cmovl/cmovle` 分别对应 max / min / 反序映射三个夹具。

## 4. 性能（b23_lcs）

口径：`--target elf --no-bounds-check`（bench 同口径）、进程内 `now_ns()`、
每轮 min-of-7、**old/new 交替**（同一分钟内的相邻轮，抵消共享机负载漂移）。
基线编译器 `build/qlmc_base.exe` md5 `94e85119fc166f2665741d65f3761897`
（master `55de5c0` 的官方构建）；新编译器 `build/qlmc_new1.exe` md5
`41a0d81205024d715a3a1a42b4c4bba7`。

### 4.1 第一套（bench 构建，min-of-5 × 5 轮）

| 轮 | old (ms) | new (ms) | 提速 |
|---|---:|---:|---:|
| 1 | 8.31 | 7.86 | 5.5% |
| 2 | 8.28 | 7.77 | 6.2% |
| 3 | 8.18 | 7.72 | 5.5% |
| 4 | 8.14 | 7.58 | 6.8% |
| 5 | 8.19 | 7.27 | 11.2% |
| **最优（min-of-5）** | **8.14** | **7.27** | **10.7%** |

同一批二进制再取 min-of-10：old 8.04、new 7.24（9.9%）；但轮间中位提速 6.2%。

### 4.2 第二套（官方 `run.py` 重建的两趟二进制，min-of-7 × 6 轮交替）

| 轮 | old (ms) | new (ms) | 提速 |
|---|---:|---:|---:|
| 1 | 8.77 | 7.66 | 12.7% |
| 2 | 8.62 | 7.70 | 10.7% |
| 3 | 8.33 | 7.57 | 9.2% |
| 4 | 8.16 | 7.71 | 5.5% |
| 5 | 8.25 | 7.94 | 3.8% |
| 6 | 8.44 | 7.88 | 6.6% |

两套合并看：**中位 6.6–7.3%，最优 10.7%**。机器是共享开发机
（测量期间 loadavg 3.5–4.9，另有队友在跑门禁/基准），轮内 old/new 相邻
只能部分抵消负载漂移；**结论按"约 7% ± 2%"读**。

官方 `run.py --reps 7` 的表格读数（old 7.7 / 8.1，new 7.5 / 7.7）与上面
同源，只是两次 0.1ms 级读数各自被负载带偏 —— 不作为判据。

### 4.4 合并当前 master 后的预览实测（临时合并分支 `storeselm`）

master 在本任务期间已前进到 `1cb7dd2`（合入 leav2）。在**临时合并分支**
`storeselm`（master `1cb7dd2` + 本分支 + `backlog_gen --write`，HEAD 见该分支）上重做：

| 项 | 基线（master 官方编译器 md5 `1686bcb9…`） | 合并后新编译器 | 提速 |
|---|---:|---:|---:|
| 官方 `run.py --reps 5` 第 1 趟 | 8.3 ms | 7.6 ms | — |
| 官方 `run.py --reps 5` 第 2 趟 | 8.6 ms | 7.7 ms | — |
| **两趟 min-of-5** | **8.3 ms** | **7.6 ms** | **8.4%** |
| 直接交替 min-of-7（6 轮，同批二进制） | 8.05 ms | 7.36 ms | **8.5%**（逐轮 5.2/6.4/9.7/8.1/5.2/11.0%） |

补充：leav2 对 b23 本身是中性偏负（pre-leav2 基线 8.08 ms → leav2 基线 8.05 ms，
差 −0.4%），所以上表的差距全部来自本项。合并分支的冷编不动点成立
（`build/qlmc_merge1.exe == build/qlmc_merge2.exe`，sha256 `8dc1ef9c…`）。

### 4.3 判据对照（不假绿）

| 判据 | 要求 | 实测 | 结论 |
|---|---|---|---|
| b23 两趟 min-of-5 | ≥10% | 中位 ~7%，两轮实验最好 10.7% | **未达成**（边缘） |
| 目标 IQC | ≈1.3× C | 7.3ms / 3.5ms ≈ **2.1×** | 未达成（本项无此能力，见 §6） |
| b62/b35/b13/b68/b28 不退化 | >2% 算退化 | 只有 b23 的产物变了（§5.1），其余 bench 产物逐字节相同 → 二进制相同 → 不存在退化 | 达成 |
| 非匹配产物不变 | ≥300 | PE 304 / ELF 294 组逐字节相同，14 条差异全可解释 | 达成 |
| A64 产物不变 | ≥100 | 276 个夹具 0 差异 | 达成 |

## 5. 正确性与回归

### 5.1 产物 A/B（`tools/dev/product_ab.py`，base = 官方基线、new = 本分支）

| 目标 | 逐字节相同 | 两侧同拒 | 差异 |
|---|---:|---:|---:|
| PE（371 夹具） | 304 | 58 | 9 |
| ELF（371 夹具） | 294 | 72 | 5 |

14 条差异**全部**是命中本形状的程序，没有一条是"非匹配形状被误改"：

| 差异 | 原因 |
|---|---|
| `store_select`（PE/ELF） | 新夹具本身（4 个正例命中） |
| `b23_lcs`（PE/ELF） | 目标形状（内层 max store-select） |
| `http_demo` / `http_gzip` / `sse_demo` / `ws_demo` / `t130_router_dispatch` / `t176_slot0_share` / `t177_ws_sse`（PE/ELF） | 这些程序 import 的 `std/http.qma`、`std/sse.qma`、`std/ws.qma` 各有一处同形：`if keep < 0 { mem_store64(p, SCAN, 0) } else { mem_store64(p, SCAN, keep) }`（该表达式在两臂的值恰好是比较操作数，属于本窄口径）；`std/mem.qma` 的 `if i + 1 < capacity { ... }` 两臂值不是比较操作数，**不匹配**、未被改 |

运行行为抽查（ELF，两编译器各编一次、各跑 3 次）：`t130_router_dispatch`、
`t176_slot0_share`、`t177_ws_sse` 的 stdout + rc 逐字节相同。四个 demo 是
服务端/交互示例（`http_demo`/`ws_demo` 起监听），本次不跑，只以源码形状
+ 产物差异可解释为准。

### 5.2 A64 产物不变

`product_ab.py --targets arm64`（`tests/*.qma`，276 个夹具）：
**150 组逐字节相同 / 126 组两侧同拒 / 0 组差异**。

### 5.3 行为与 qlmc_test

- 新夹具 `tests/store_select.qma`：stage-0（`tools/stage0/qlm_cli.py
  build ... --target native`）与 qlmc 各编一次，11 行 stdout + rc 逐字节相同。
- `python3 tests/qlmc_test.py --qlmc build/qlmc_new1.exe`：**735 通过 / 1 失败**。
  唯一失败是 `sendtimeout`（`tests/t167_sendtimeout.qma`）：stage-0 侧
  `tcp_bind() failed (fail-fast)` —— 与并行队友的测试抢同一端口，属环境冲突。
  隔离复跑（两编译器各 3 次）：两侧都是 rc=0、16 字节 stdout 逐字节相同。

### 5.4 冷编不动点

```
build/qlmc_base.exe（md5 94e85119）编本分支源码            → 856d6a43…
同一编译器 + `--check-opt` 再编一次（use 计数自检）        → 856d6a43…
856d6a43… 编自己 → new2；new2 编自己 → new3                → 856d6a43…（全等）
```

即：**给定基线编译器，本分支源码的产物是确定且自稳定**的；`--check-opt`
在 `store_select` 与 `bootstrap/qlmc/qlmc.qma` 上均无自检失败。

### 5.5 门禁

| 门禁 | 结果 |
|---|---|
| `check_docs.py` | PASS |
| `check_bad.py` | PASS（107 个负向用例，41 条两侧同文，0 单侧） |
| `check_cases.py --strict --max-gap 108` | PASS（104 个已知缺口 ≤ 108） |
| `check_frame_slots.py` | PASS（`parse` 346 槽，余 70） |
| `check_op_names.py` | PASS（96 项，未新增 opcode） |
| `check_static_words.py` / `check_names.py` / `check_origin.py` | PASS |
| `backlog_gen.py --check` / `backlog_status.py` | PASS（重新生成后） |
| `gate_all.py --only aux`（10 项） | 10 PASS / 0 FAIL / 0 SKIP（41.7s） |

### 5.6 合并当前 master 的可行性（预览）

- `git merge --no-ff storesel` 到 master `1cb7dd2`：`bootstrap/qlmc/qlmc.qma`、
  `tests/qlmc_test.py`、新夹具**自动合并**，**唯一冲突**是 `docs/BACKLOG.md`
  （两侧都基于各自 `qlmc.qma` 行号重新生成过）。
- 收口方式：取任一侧后对**合并后的源码**再跑一次
  `python3 tools/dev/backlog_gen.py --write`，`--check` 即 PASS；预览分支
  `storeselm` 的 HEAD 就是这么做的（该分支可直接作为合入参考）。
- 合并后重建编译器（基线 = master 官方 `1686bcb9…`）→ 冷编不动点
  `8dc1ef9c…`，b23 增益见 §4.4。
- **合入后必须重跑一次 `backlog_gen.py --write`**（master 侧 leav2 与本侧都改过
  `qlmc.qma` 行号；手合或误取单侧都会让 `backlog_gen --check` 红）。

## 6. 为什么只有 ~7%、以及不达标根因

内层块降到 6–7 条（见 §3.2），且**只剩一条 store**；剩下的开销都不在本形状里：

1. **两个值仍在帧槽**（`pv`/`cv` 是内层 `let`，寄存器压力大时外溢）：内层必须
   先 `mov` 两次装载，比较/传送才能开始。这只受分配器影响，不在本 pass 里；
2. **数据指针 `cp` 每轮从帧槽重载**（`mov -0x40(%rbp),%rax`）—— 外层不变量被
   外溢，属 b28/b68 同一类"跨语句分配/复算"问题（PERF-RESIDUAL-AUDIT §5）；
3. **`STOREX` 把值拷进 RCX**（`mov %r8,%rcx`）才能发 `mov [base+idx*8],rcx`。
   要再省这一条，得新增"地址+比较+条件 store"三合一 opcode（5 个操作数装不进
   `Ir` 四槽，需要新 opcode + 新发射器），估计再省 1 条/次、折合 ~1–2%；
4. **b23 的总时间还有两块大头不在这个 if 里**：外层 `if av == bv`（两臂不是
   "单 store"，then 臂的值是 `mem_load64(...)+1`，含装载 → 不能无条件求值）、
   以及整行回拷 `while c <= n { mem_store64(pp, c, mem_load64(cp, c)) }`
   （2.25M 次 load→store，是天然的可向量化 memcpy 形状 —— autovec v4 的候选，
   不在本任务范围）。
5. 对照：同形状的 C（gcc -O2）就是这个 `cmp+cmov+store` 形态；本项把 qlmc
   的内层**追平到 C 的形态**，但整个基准的差距还有上面 1–4 的结构项，
   所以 b23 从 2.2× 只到约 2.1×，不可能到 1.3×。
6. **本实现自身还剩一处 1–2 条的浪费**：`dv`（假值）在寄存器压力下落帧槽，
   `MOV dv, v2` 变成 "store + reload"（b23 合并后内层实测）：

   ```
   mov  %r8,-0xd0(%rbp)      ; MOV dv, cv（dv 落槽）
   mov  -0xd0(%rbp),%r8      ; 为 cmp/cmov 再装回
   ```

   要消掉它只能把"比较 + 条件传送 + store"合成一个专用 opcode（让发射器
   自己选 RCX 等物理寄存器），这超出"复用 OP_CMOVC"的改动面 —— 需要新增
   opcode + A64 守卫 + 活跃区间/DCE/`--check-opt` 四处登记。按本任务的风险
   预算没有做，列为后续（预期再 +2–4%）。

## 7. 未做 / 边界

1. `then`/`else` 存的值必须是条件的两个操作数 —— 一般化的
   `if cond { store v1 } else { store v2 }`（v1/v2 任意纯表达式）需要新
   opcode（`Ir` 四槽装不下），本次不做；
2. 不处理"无 else"、"两臂多条语句"、"base/off 是表达式"的形状（原样 lowering）；
3. A64/NEON 不接（A64 一行未动是**有意的**）；
4. `STOREX` 的值拷贝、外溢变量重载不在本任务范围（见 §6）；
5. 判据 ≥10% 未达成 —— **不建议按"已达成"合入**；建议由 Lead 决定：
   (a) 接受 ~7% 的部分收益（零回归、产物差异全可解释），或
   (b) 按任务书冻结到 v5.61，等新 opcode 融合（§6.3）后再验收。

## 8. 复跑命令

```bash
# 基线编译器（master 55de5c0 官方构建）
cp /root/Quelmara/wt-gatestat/build/qlmc.exe build/qlmc_base.exe   # md5 94e85119
# 新编译器
WINEDEBUG=-all wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma \
    --target win -o build/qlmc_new1.exe
# 不动点
WINEDEBUG=-all wine build/qlmc_new1.exe build bootstrap/qlmc/qlmc.qma \
    --target win -o build/qlmc_new2.exe
sha256sum build/qlmc_new1.exe build/qlmc_new2.exe    # 856d6a43… 全等
# IR / 反汇编
WINEDEBUG=-all wine build/qlmc_new1.exe irdump tests/store_select.qma max_store
WINEDEBUG=-all wine build/qlmc_new1.exe build bench/speed/quelmara/b23_lcs.qma \
    --target elf --no-bounds-check -o /tmp/b23.elf
objdump -D -b binary -m i386:x86-64 /tmp/b23.elf | grep -n "cmov" 
# 产物 A/B / A64 / 门禁
python3 tools/dev/product_ab.py --base build/qlmc_base.exe --new build/qlmc_new1.exe \
    --targets pe,elf --glob 'tests/*.qma' --include 'examples/*.qma' \
    --include 'bench/speed/quelmara/*.qma' --jobs 8
python3 tools/dev/product_ab.py --base build/qlmc_base.exe --new build/qlmc_new1.exe \
    --targets arm64 --glob 'tests/*.qma' --jobs 8
python3 tools/dev/gate_all.py --only aux --compiler build/qlmc_new1.exe --workdir /tmp/gate
```

> **测量坑（本次踩过）**：`gate_all.py --compiler X` 会把 X **复制成**
> `<worktree>/build/qlmc.exe`（见该脚本 `install_compiler`）。所以
> "A/B 测量 → 跑 gate_all → 再测量"会让两次测量都跑同一个编译器。
> 本次的规避：基线单独存成 `build/qlmc_base.exe`（md5 `94e85119…`，从
> `wt-gatestat/build/qlmc.exe` 取回），所有 A/B 都显式用
> `QLMC=build/qlmc_base.exe` / `QLMC=build/qlmc_new1.exe`。
