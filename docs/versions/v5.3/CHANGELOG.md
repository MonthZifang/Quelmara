# v5.3 — §7.65 收口：**产物不再依赖 `-j`**（`_fc_reset` 漏清 `C_SRET`）+ §7.67 子线程栈

> **版本号说明**：原定 v4.323，因 v5.0（类型系统 BREAKING）等先落地，改号为 v5.3。

- 日期：2026-12-13
- 版本：v5.3（`VERSION` 未动，留给发版步骤统一改号）
- 任务：`docs/07-gaps.md §7.65`（v4.305 发现、v4.307 合并验收复验、v4.317 定档）
  —— "同一份源码，`-j1` 与 `-j>=2` 的产物差 5 字节（`r8`↔`r9`）"。
- 基线：`cbc0b7a`（v4.322）
- 改动文件：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  `tests/bootstrap_test.py`、`tests/parallel_j4_gate.py`、`docs/07-gaps.md`

## 1. 缺陷与定位

### 1.1 复现（本树，耗时 9 s/次）

```bash
S=build/bootstrap/stage2.exe
wine $S build bootstrap/qlmc/qlmc.qma --target win -o a.exe -j 1
wine $S build bootstrap/qlmc/qlmc.qma --target win -o b.exe -j 4
cmp -l a.exe b.exe          # 5 个字节
```

差异落在**同一个函数**里（本树偏移 982493..982517）：

```
   lea r9,[rip+bss] ; add r9,0x1f0 ; mov rax,r9 ; mov r8,[rax] ; mov rax,r8   (-j1)
   lea r8,[rip+bss] ; add r8,0x1f0 ; mov rax,r8 ; mov r9,[rax] ; mov rax,r9   (-j>=2)
```

### 1.2 定位手段（不改编译器就能拿到"偏移 → 函数名"）

1. 从产物里按 **16 字节对齐 + 函数序言**（`push <callee-saved>…; push rbp;
   mov rbp,rsp; sub rsp,N`）切出函数边界（本树 635 个）；
2. 用 `qlmc irdump <src>` 的 `frame=NB` 逐函数校验（`_emit_fn` 的帧大小公式可从
   `sub rsp` 还原）——本树 **635/635 全对**，映射可信；
3. 差异函数 = 第 600 个（0 基）= **`_uses_free_now`**：

```qml
fn _uses_free_now() -> int {
    return mem_load64(static_word(SW_USESFREE), 0)
}
```

### 1.3 根因

`FnCtx` 是"**一个 worker 建一次**、之后每个函数 `_fc_reset` 复用"。
`_fc_reset` 漏清 `C_SRET`（聚合返回的隐藏 sret 指针 vreg）：

- `_lower_fn` **只在** `_ty_is_agg(ret_t)` 时写它，从不归零；
- `_temp_touched` 会把它标成"被用到"（`touched[sv] = 1`，让 sret 指针跨
  `RETAGG`/`RETSRET` 活着）；
- 读到**上**个函数的 sret vreg 后，本函数里编号相同的 vreg 被凭空标活 →
  进 `_temp_start_order` → `_alloc` 给它 R8 并记 `rend[0] = en`；
- `_uses_free_now` 的 vreg 1 正是被 `_opt_strength` 折进 `add reg,496` 的常量
  `SW_USESFREE=62`（活跃区间 [0,4] 本来是空的）—— 它一占 R8，后面真正的地址
  临时值就退到 R9。

**为什么 -j2/-j4/-j8 彼此相同、只和 -j1 差**：qlmc 源码里只有 3 个聚合返回函数
（`_t`/`_cur`/`_new_fc`，全在 238 号以前）。`-j1` 一个 worker 编全部 635 个函数；
`-j>=2` 的最后一个 worker 区间（本树 317/476/555..634）里一个都没有 → `C_SRET`
恒 0。所以这是"**分批边界决定的可复现差异**"，不是竞态。

## 2. 修法

### 2.1 `_fc_reset` 归零全部跨函数状态

| 状态 | 说明 |
|---|---|
| `C_SRET` | 聚合返回的隐藏 sret 指针 vreg（**真凶**） |
| `C_NXF` | 已用掉的 XMM 变量寄存器数（同类泄漏，自举暂无症状） |
| `C_DEF` | defer 栈深度 |
| `C_NSAVED` | 本函数 push 了几个 callee-saved |
| `vdecl` | 唯一一张以前没 `clear` 的 vreg 平行表（长度随函数数单调增长） |

判据写进注释：**"这个值是否可能依赖本函数之外的东西"**，不是"现在有没有症状"。

`_compile_range` 另外 9 个复用缓冲（`ucnt`/`baked`/`csb`/`lpm`/`cok`/`cval`/
`use`/`ndef`/`out`）逐个核过：都在自己的消费者入口按本函数长度
`clear` + 重填（`_alloc_vars` / `_alloc` / `_build_loop_mask` / `_opt`），
无同类问题。

### 2.2 旧 `-j1` 产物**变了**，而且是变对了

`-j1` 产物 1,106,432 B → **1,110,528 B**。旧产物是"一个不该占寄存器的死 vreg
占了 R8"编出来的；新产物以干净状态为准。**这不是回归**：判据是"所有 `-j`
一致"，不是"保住 `-j1` 的旧字节"。

### 2.3 顺带修掉 `-j16` 不产出（同一类"每条线程的假设被打破"）

`_pick_threads` 只把 `cores` 夹到 `MAX_THREADS(=8)`，显式 `-j 16` 能开出 16 个
worker；编译缓冲区按 nt 均分（`ARENA_CAP` 是编译期常量 4 MiB），每份不够编完
自己的区间 → `_compile_range` 报"编译缓冲不够（线程 8）"并 `exit(2)`。
现在 `want` 也夹到 `MAX_THREADS`。

## 3. §7.67（验收时新发现）：子线程栈只有 wine 是 1 MB

修完 §7.65 后 `parallel_j4_gate`（小夹具 100 次）**仍然** 7~29% 红，且失败样本
不是 5 字节而是**整段错**（`.text` 少 3 KB、24576 vs 27648）。`stderr` 里有：

```
err:virtual:virtual_setup_exception stack overflow 768 bytes
    addr 0x6fffffd48654 stack 0x108c0d00 (0x108c0000-0x108c1000-0x109c0000)
```

根因：`spawn`/`thread_start` 建线程时 `CreateThread` 的 `dwStackSize` 传 **0**。
Windows 上 0 = PE 头里的 `SizeOfStackReserve`（16 MB），**wine 上 0 = 1 MB**，
stage-0 的 ELF 路径更小（512 KB）。worker 线程撞栈溢出后**直接死掉**，
`_compile_range` 那一段函数体一条都没写进 hdr → 那些函数变成 0 字节、后续偏移
整体前移：产物"能跑但语义错"，**没有任何报错**。

这也解释了 v4.289 的 P0 为什么在 v4.291 修好分配器锁之后仍然在 wine 上复现
—— **是两个缺陷叠加**，栈这个只在 wine 上发作（Windows CI 一直绿）。

修法：

- `bootstrap/qlmc/qlmc.qma`：新增 `THREAD_STACK_BYTES = 0x1000000`（16 MB，
  与 PE 头的 reserve 完全一致），三个 PE `CreateThread` 站点显式传它
  （`_lower_spawn` / 内建 `spawn` 的 `_emit_spawn_call` / `thread_start`），
  ELF 的 `RT_SPAWN_ELF` 从 1 MB 改成同一常量；
- `tools/stage0/qlm_native.py`：`STACK_SZ` 512 KB → **16 MB**，三处
  `CreateThread(..., 0, ...)` 的第 2 实参改成 `STACK_SZ`。

**自举链的先后**：改的是"编译器生成线程时的参数"，所以必须 stage-0 也改
（stage1 由 stage-0 编），stage2 由 stage1 编自然带上。两侧常量必须一致，
否则 `[2]` 的产物等价会红（用它当判据很好）。

## 4. 验证（全部在本树实测）

### 4.1 冷编 + 自举

```bash
QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \
    --target win -o build/impl/qlmc.exe     # 304 s 量级（本机 6~10 min，有并发负载）
python3 tests/bootstrap_test.py --strict --keep
```

```
[0] stage-1（stage-0 编 qlmc）：PASS
[1] stage-2（qlmc 编自己，-j auto）：PASS  1110528 字节
[2] stage-2 与 stage-1 产物一致：102/102 组  PASS，1 组按平台跳过（s50_syscall）
[2.5] stage-2 错误路径干净退 2：PASS
[3] 不动点 stage-2 == stage-3（-j auto）：PASS
[3.5] -j auto 产物 == -j1 产物：PASS
PASS：stage-2 可用且与 stage-1 逐字节等价
```

`[1]`/`[3]` 恢复 `-j auto`（v4.305..v4.322 的"两侧都 `-j1`"是掩盖），`[3.5]`
是新增的**硬门禁**（不看 `--strict`）。

### 4.2 六种 `-j` 的产物 md5

用本轮 stage-2 编 `bootstrap/qlmc/qlmc.qma`（`--target win`）：

| `-j` | 产物 md5 | 大小 |
|---|---|---|
| 1 | `40fa7438049bd04f36d5dbff85be01b4` | 1,110,528 B |
| 2 | `40fa7438049bd04f36d5dbff85be01b4` | 同上 |
| 4 | `40fa7438049bd04f36d5dbff85be01b4` | 同上 |
| 8 | `40fa7438049bd04f36d5dbff85be01b4` | 同上 |
| 16 | `40fa7438049bd04f36d5dbff85be01b4` | 同上（夹到 8 条线程） |
| 默认（auto） | `40fa7438049bd04f36d5dbff85be01b4` | 同上 |

**六者逐字节相同。** `-j16` 恢复产出。

### 4.3 门禁

| 门禁 | 结果 |
|---|---|
| `python3 tests/parallel_j4_gate.py --runs 100 --target win` | **PASS 100/100** |
| `python3 tests/parallel_j4_gate.py --runs 100`（ELF 侧） | **PASS 100/100** |
| `python3 tests/parallel_j4_gate.py --self-compile --runs 100 --target win` | **PASS 100/100**（含 `-j auto == -j1`） |
| `python3 tests/qlmc_test.py --qlmc build/bootstrap/stage2.exe` | **PASS=311 FAIL=0**（含 "并行确定性 -j1 vs -j4，200 个函数"） |
| `python3 tools/dev/qlmc_coverage.py`（`qlmc` 编 `std/` 的 `-lib` 覆盖） | 见 §4.5 |

修 §7.67 之前这两个小夹具门禁在 wine 上是 **7~29% 红**（用未修的 stage-2
复核过同一现象），修完稳定 100/100。

### 4.4 小夹具 vs 编自己

`--self-compile` 用 `bootstrap/qlmc/qlmc.qma` 当夹具：先取 `-j1` 参考，再
`--runs` 次 `-j4`，并在最前面加一条 **`-j auto` == `-j1`** 的硬断言。

**没有做出小夹具复现**（§7.65）：复现需要"聚合返回函数在同一 worker 前面" +
"目标函数 vreg 1 是死了但 `vend` 还留着的临时值" + "区间盖住后一个真临时值的
起点"三条同时成立；用户级源码里常量在 AST 期就被折掉，只有 `static_word` 这种
"参数常量先出、地址后出、再相加"的内建形状恰好满足。试过 6 种
（`build/diag/gen.py` 可复跑）：`-j1 == -j2` 逐字节相同。

**这正是"用错夹具等于没门禁"的第三次**：`sse_demo` 绿了一年，编自己才暴露。

### 4.5 `std/` 的 `-lib` 覆盖

```bash
python3 tools/dev/qlmc_coverage.py
# （排除 1 个平台专用模块：std/park_linux.qma）
# qlmc 覆盖 std/: 72 / 72
# PASS：覆盖率 72 达到基线
```

分母 73 = 72 个可编 + 1 个平台专用（`std/park_linux.qma`，显式排除）。

### 4.6 stage-1 也验过

stage-1（**stage-0 编出来的**，即本轮修复的"第一代产物"）编自己：

| `-j` | md5 |
|---|---|
| 1 | `40fa7438049bd04f36d5dbff85be01b4` |
| 4 | `40fa7438049bd04f36d5dbff85be01b4` |

与 stage-2 的六种模式**同一个 md5** —— 说明修复在自举链的两代里都成立。

## 5. 门禁改动

### 5.1 `tests/bootstrap_test.py`

- `[1]` / `[3]` 恢复 `-j auto`；
- 新增 `[3.5]`：`-j auto` 产物 == `-j1` 产物（硬判，不看 `--strict`）；
- `[2]` / `[2.5]` 仍用 `-j1`（它们比的是"产物字节等价 / 错误路径"，与并行度无关）。

### 5.2 `tests/parallel_j4_gate.py`

- `--self-compile`：夹具 = 编译器自身；参照 §7.65 的规模效应；
- `--target`（新增，可选）：不传就沿用 qlmc 自己的默认目标（Windows/wine 上是
  PE、Linux 原生 ELF 上是 elf）。**要复现 CI 口径就显式传 `--target win`** ——
  比产物字节必须在同一个后端上比（两侧运行库不同；这正是 v4.232 在
  `bootstrap_test` 里踩过的坑）；
- `_build(j<=0)`：不给 `-j`（= auto），与用户默认形态一致。

## 6. 遗留

- §7.65 / §7.67 都只修了"决定性"，没做 **-j 的负载均衡**（分区仍按函数个数
  均分，不是按代码量）；`-j16` 夹到 8 条线程是策略选择，不是能力上限。
- `parallel_j4_gate` 的默认夹具（`sse_demo`）在修完 §7.67 后依然"不敏感"
  （它不触发 §7.65 那条链），所以**默认模式不能替代 `--self-compile`**。
