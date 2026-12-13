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

## 7. Linux reactor（epoll）—— 服务端栈最后一块（并行线）

> **本节与 §1–§6 是两条独立的线**：本节只加 **ELF 后端的 epoll/eventfd/
> timerfd 内建**与 **`std/net/reactor_linux.qma`**；`std/http` / `std/sse` /
> `std/ws` **一行未改**（v4.306 §5 的 R2「上层适配」是下一版）。
> `VERSION` / `tools/stage0/qlm_cli.py` 的版本常量同样未动（按分工）。

### 7.1 做了什么

| # | 内容 | 文件 |
|---|---|---|
| 1 | qlmc ELF 侧 **10 个内建**：epoll / eventfd / timerfd（裸 syscall） | `bootstrap/qlmc/qlmc.qma`（**+396 / −0**，纯插入） |
| 2 | `std/net/reactor_linux.qma`：epoll reactor，与 IOCP 版**同名同语义** | 新文件（263 行） |
| 3 | 夹具 `tests/selfhost/s110_epoll_echo.qma`：epoll + TCP 最小 echo + 两条错误路径 | 新文件 |
| 4 | 门禁接线：`qlmc_test.py` 6 条新断言、`check_builtin_arity.py` 注册新分派、`qlmc_coverage.py` 平台专用表 | 3 个测试/工具文件 |

改前状态（`cc73c31`）：`std/net/reactor.qma` 是 IOCP（`CreateIoCompletionPort`
+ `GetQueuedCompletionStatus` + `WSARecv`），在 `--target elf` 上撞 @ffi
声明期硬失败 —— 于是 `std/http` / `std/sse` / `std/ws` 在 Linux 上整片编不过。
本版补的是**它们共同的地基**（事件循环），不是它们本身。

### 7.2 syscall 内建（10 个，全部裸 syscall）

| 内建 | syscall（x86-64） | 语义 |
|---|---|---|
| `epoll_create1(flags)` | 291 | 返回 epfd；失败返回 -errno |
| `epoll_ctl(epfd, op, fd, events, data)` | 233 | 内部按 **packed 12 字节** `struct epoll_event` 构造（events u32 + data u64） |
| `epoll_wait(epfd, buf, maxev, timeout_ms)` | 232 | `>0` 条数 / **`0` 超时** / `<0` -errno |
| `epoll_ev_events(buf, i)` | — | 按 12 字节步长取 events（低 32 位） |
| `epoll_ev_data(buf, i)` | — | 取 data 标记 |
| `eventfd_new(init, flags)` | 290 | `reactor_post` 的唤醒源 |
| `eventfd_post(fd, val)` | 1(`write`) | 写 8 字节计数器，成功返回 8 |
| `eventfd_read(fd)` | 0(`read`) | 读走计数（**不读就水平触发空转**；timerfd 通用） |
| `timerfd_new(clockid, flags)` | 283 | clockid 0=REALTIME / 1=MONOTONIC |
| `timerfd_settime(fd, flags, interval_ms, value_ms)` | 286 | 毫秒进、内部转 `itimerspec`（32B，4 字） |

**三条设计决定**（都写进了源码注释）：

1. **返回值约定与 TCP 内建不同（有意）**：TCP 那批失败就 `exit(N)`（fail-fast），
   epoll 这批**原样返回内核值**（`>=0` 成功 / 负 = `-errno`）—— `reactor_new()`
   要能把失败交给上层，而不是直接杀进程。两条错误路径在 s110 里实跑。
2. **事件结构收在内建里**：`struct epoll_event` 在 x86-64 上是 **packed 12
   字节**，按 16 字节遍历会让第 2 条事件整体错位（症状：第二条连接永远收不到
   事件）。`epoll_ev_events/data` 是唯一解析点。
3. **PE 侧一行未动**：`_lower_epoll_elf` 在 `fc.target != 1` 时对 10 个名字发
   **明确诊断** + `_die(2)`（不是"未定义函数"），其余内建 `return -2` 继续走
   原有路径。`git diff --numstat` 对 `bootstrap/qlmc/qlmc.qma` 是 **396 插入 /
   0 删除**（纯插入，没有一行是"改"）。

**帧槽**（`SLOT_TEMP = 416` 的硬约束）：10 个内建各自 `_bi_*_elf`，
`_lower_epoll_elf` 只做分派，`_lower_builtin` 只多**一个局部变量**
（`let epep`）。实测 `irdump … _lower_builtin --target win`：
**frame 3296B(412 槽) → 3312B(414 槽)**，离 416 还有 2 格。

### 7.3 API 形状（与 IOCP 版对照）

IOCP 版（`std/net/reactor.qma`，v2.12）的**对外**入口只有两个：

```
net_serve(port, backlog, on_connect, on_data, on_close) -> int
serve(...)                                              // 别名
```

任务书里写的 `reactor_new / reactor_add / reactor_del / reactor_wait /
reactor_post` 在 IOCP 版**并不存在**（那是任务书的假想形状）。本版的处理：

* **同名同语义**：`net_serve` / `serve` 的签名、回调顺序（connect → data →
  close）、`on_data` 返回值语义（1 = 继续收 / 0 = 关闭）、`max_conns` 超限
  即关、关闭路径（`epoll_ctl DEL` → `close` → `on_close`）逐条对齐；
* **低层原语另开一层**：`reactor_new / reactor_add / reactor_mod /
  reactor_del / reactor_wait / reactor_events / reactor_data / reactor_buf /
  reactor_post / reactor_consume` —— 它们正好是 epoll 的自然分层，IOCP 版
  没有封装（IOCP 靠完成包，不需要"注册/注销"）。

差异（已写进库文件末尾的表）：

| 项 | IOCP 版 | 本版 | 影响 |
|---|---|---|---|
| 事件模型 | 完成包（内核抄数据） | 就绪 + 每次 recv | 主体必须重写 |
| worker 线程 | `[net] io_threads` 个 | **单线程** | 吞吐上限 = 1 核 |
| socket 模式 | Overlapped（天然非阻塞） | **阻塞** + epoll 门槛 | 慢客户端会卡循环 |
| backlog | 透传给 listen | 内层固定 128 | 高并发建连时会早拒 |
| `on_data == 0` | 解引用 0（崩） | 视作"保持连接" | 有意收紧 |
| 收缓冲 | 每连接定尺 rec 池 | 每次 recv 现分配 | 分配器压力更大 |
| 定时器 | 无 | timerfd 已就绪，未接进循环 | — |

### 7.4 门禁断言（实测）

全部在本树（`v5.3-epoll`，基线 `cc73c31`）跑过；`build/qlmc.exe` 是
**stage-0 冷编**的 stage-1（`QLM_NO_CACHE=1`，371 s，8,297,984 字节）。

| 门禁 | 结果 | 关键数字 |
|---|---|---|
| `qlmc_test.py`（全量，PE 差分 + ELF 专项） | **PASS=326 FAIL=0** | 新增 6 条断言；s110 的 40 行 stdout 逐字节一致 |
| `std -lib`（`qlmc_coverage.py`） | **72 / 72 PASS** | 分母 74 − 2 个平台专用（`reactor_linux` / `park_linux`） |
| `bootstrap_test.py --strict` | **PASS** | `[2]` **103/103**（2 组按平台跳过：s110_epoll_echo / s50_syscall）、`[3]` 不动点 PASS、`[3.5]` -j 一致 PASS |
| `parallel_j4_gate.py --self-compile --runs 100` | **PASS** | 100/100 次 `-j4` 产物 md5 == `-j1` 参考，0 失败 |
| `elf_diff.py --allow-known-red` | **FAIL=0** | PASS=132 SKIP=1 **KNOWN-RED=1（未新增）**；s110 不在 CASES 里 |
| `check_builtin_arity.py` | PASS | 分派 106 个内建 / 表 83 项 / 豁免 23 项 |
| `check_cases.py --strict` | PASS | 109 个 selfhost 夹具，差分档覆盖 105/105 |
| `check_docs` / `check_names` / `check_origin` / `check_static_words` / `check_op_names` | PASS | — |

**packed 12 字节步长的实证**（单独跑的一次手工探针，不在 s110 里 ——
s110 每次只有一个 fd 就绪，验不到跨事件步长）：3 个 eventfd 都 post 之后
一次 `epoll_wait` 返回 **3**，`epoll_ev_data` 依次读到 **222 / 333 / 111**
（就绪顺序，非注册顺序），三条的 `events & EPOLLIN` 都是 1 —— 若按 16 字节
步长解，第 2/3 条的 data 会整体错位成垃圾。

**IR 层（irdump --target elf）**：`CALLIAT=0`，SYSCALL 号集合含
`{0, 232, 233, 283, 286, 290, 291}`（read / epoll_wait / epoll_ctl /
timerfd_create / timerfd_settime / eventfd2 / epoll_create1）—— 探针要扫
`main`+`_echo`+`_wake`+`_timer` 四个函数（s110 为压 416 帧槽拆过，
只看 main 会漏掉 eventfd/timerfd）。

**PE 侧零改动（三重证据）**：

1. `git diff --numstat cc73c31..v5.3-epoll -- bootstrap/qlmc/qlmc.qma`
   = **396 插入 / 0 删除**（纯插入）；
2. 用**同一个 stage-1** 编译"加内建前/后"两版编译器，再让这两版编译器编
   同一批 PE 夹具：`fib` / `s85_cores` / `s99_now_epoch` / `s12_ffi` /
   `s108_tcp_loopback` / `http_demo` 的产物 **md5 全部相同**
   （`844b70a4…`、`b9baa7d8…`、`7c7cea75…`、`305b1fb7…`、`13a7c5b7…`、
   `142da644…`）；
3. `_lower_epoll_elf` 在 `fc.target != 1` 时对 10 个名字只发诊断 +
   `_die(2)`，其余一律 `return -2` → 原有路径一条语句没变。

**帧槽**：`irdump … _lower_builtin --target win` 由 **3296B（412 槽）**
变成 **3312B（414 槽）**，离 `SLOT_TEMP = 416` 还有 2 格。

### 7.5 错误路径实跑（s110，不是"编过就算"）

s110 的 stdout 是**确定性的 40 行**，由 `qlmc_test.py` 逐字节比对。其中两条
专门钉错误语义：

* **`epoll_ctl` 对无效 fd**：`epoll_ctl(ep, ADD, 999999, …)` 返回 **−9**
  （`-EBADF`）—— 不是 0、不是泛化 −1；s110 直接 `print(bad)` 打出 `-9`。
* **`epoll_wait` 超时**：空实例上 `epoll_wait(ep, ev, 64, 120)` 返回 **0**
  （不是 −1、不挂死），并用 `wall_ms()` 断言真的等了 **≥100ms 且 ≤3000ms**。
* 另加"读走之后不再报"：eventfd 读完再等 50ms → 0（证明水平触发没有空转），
  定时器同样读走后归零。

### 7.6 四格与平台边界

| 格 | 结果 | 证据 |
|---|---|---|
| **qlmc × `--target elf`** | **PASS（真跑）** | s110 40 行 stdout 逐字节一致；reactor 线程 + 客户端 echo 往返一致 |
| stage-0 × `--target native` | **编译期拒绝** | `未定义函数 epoll_create1`（本版只补 qlmc；登记为平台缺口） |
| qlmc × `--target win` | **明确的编译期诊断** | `epoll/eventfd/timerfd 内建只在 Linux（--target elf）后端可用` + rc=2 + 无产物 |
| stage-0 × `--target win` | **编译期拒绝** | 同上（未定义） |

**为什么 s110 不进 `CASES`**：`CASES` 的判据是"stage-0 与 qlmc 各编一次
**PE**、逐字节差分"；epoll 内建只有 qlmc 的 ELF 后端有，四格不成立。硬塞进去
会让 `qlmc_test` 与 `elf_diff` 各多一条假红。所以它由 `qlmc_test.py` 的
"ELF epoll"段单独驱动（6 条断言），并在夹具头部写明三格拒绝的原因 ——
**这是登记过的平台差异，不是静默跳过**。

### 7.7 遗留（下一版）

1. **非阻塞 socket + 写队列**：`SOCK_NONBLOCK` / `fcntl(F_SETFL)` +
   `EPOLLOUT` 状态机（消除"慢客户端卡循环"）；
2. **多线程**：`EPOLLONESHOT` 或每 worker 一个 epfd + `SO_REUSEPORT`；
3. **每连接定尺 rec 池**（对齐 IOCP 的 rec 布局，减少分配器压力）；
4. **backlog 透传**（需要 `tcp_listen` 带 backlog 的形态，或在库层裸调
   socket/bind/listen）；
5. **上层适配**（v4.306 §5 的 R2）：`std/http` / `std/sse` / `std/ws` 的
   import 做平台分派 —— 本版明确不改；
6. **既有缺陷（与本版无关，已实测复现）**：`fn f() {}`（**空体函数**）被当成
   "无体声明"，直接调用它发 `CALLIAT`（假 IAT 槽，ELF 上被门禁报成
   `select`/`DeleteFileA`）。reactor 的空回调建议**只作为值传参**（不在库外
   直接调用），或给个体（哪怕一句 `return`）。已单独报告并登记为
   `docs/07-gaps.md §7.69`，未在本版修。

