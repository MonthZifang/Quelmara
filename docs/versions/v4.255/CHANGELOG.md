# v4.255 — `parfor` 的 PE 三处缺陷 + 运行库例程缺失改成编译期 fail-fast

- 日期：2026-12-12
- 任务：**第一阶段「统一核心」**，收口 `07-gaps.md` §7.59。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_lower_stmt` 的 parfor 分支、
  `_emit_spawn_call`、`_target_of`、`_expand_all` / `_cmd_irdump` 的
  `rt_pos` 初值）、`tests/run_win_tests.py`（新增 `parfor_reduce` 用例）。

## 怎么发现的

v4.254 把 `s57_parfor` 注册进 `run_win_tests.py`（Windows PE 回归），
CI 立刻红。夹具本身只有 8 行：

```
let mut s = 0
parfor i in 0..10 { s += i }
print(s)
```

四格现状：

| 编译路径 | 结果 |
|---|---|
| stage-0 → PE | ✅ `45` |
| stage-0 → ELF | ✅ `45` |
| qlmc → ELF | ✅ `45` |
| **qlmc → PE** | ❌ **rc=1，零输出** |

产物是合法 PE32+/AMD64，编译期**零告警**。顺着挖下去，是**三个互相独立**
的缺陷叠在同一条路径上——修掉前一个，后一个才露出脸。

### 缺陷一：`RT_NCORES` 在 PE 侧根本没生成 → `call` 回入口点

`_lower_stmt` 的 parfor 降低代码**无条件**发 `OP_CALLRT RT_NCORES`，
而 `_gen_ncores_elf` 只在 `_gen_runtime` 的 `if tgt == 1`（ELF）分支里生成。
PE 上 `ctx.rt_pos.get(RT_NCORES)` 取默认值 **0**，于是发射出
`call <text_base + 0>` —— 那正好是 PE 的**入口点**（`_gen_entry`：
`call main; ExitWithProcess`）。

症状因此极具欺骗性：`parfor` 一进入就 `call` 回入口 → 重入 `main` →
再 `parfor` → **无限递归**。实测打印 `A 4 B A 4 B …` 无限重复；
只有 `print(s)` 的版本则一行不出、`exit(1)`。

**为什么一直没发现**：`parfor` 的 PE 产物从来没被任何门禁验证过（§7.59）。

### 缺陷二：`_emit_spawn_call` 裸发 `OP_ARG`，破坏 Win64 ABI

PE 分支原来把 6 个 `OP_ARG` 直接摊开发出去。Win64 ABI 要求：

- `call` 那一刻 `rsp` 必须 ≡ 0 (mod 16)；
- 调用者必须预留 **32 字节 shadow space**（`[rsp+0..31]`），被调方有权直接写；
- 第 5、6 个实参放在 `[rsp+32]` / `[rsp+40]`。

裸 `OP_ARG` 既不压栈也不留影子空间，于是 `CreateThread` 一进门就往
**我们自己的栈帧**里写——把 `main` 的局部变量/返回地址冲掉。
症状同样像控制流错乱（反复重跑 `main`），而不是干脆崩掉。

`_lower_spawn`（`spawn` 语法）和 `_bi_thread_start` 一直是**对的**，
它们都走 `_emit_call_args` / `_emit_call_free`。**只有这一个漏了。**

### 缺陷三：PE 侧返回裸句柄，而 `RT_JOIN` 按记录布局取值

`RT_JOIN` 的 PE 实现按记录取值：

```
mov rbx, [rcx+8]     ; bp = rec[1]
mov rax, [rbx]       ; 返回值 = [bp]
```

而 `_emit_spawn_call` 以前 `return h`（裸 `CreateThread` 句柄）。
parfor 把句柄存进 `hbuf`、再 `join(hbuf[j])`，于是 `[rcx+8]` 读到的是
**别的内存**（实测 `rbx = 0x50`）→ 解引用即 page fault：

```
Unhandled exception: page fault on read access to 0x50
=> 0x1400014b8  movq (%rbx), %rcx
```

只在 PE 上炸：ELF 分支的 `RT_SPAWN_ELF` 本来就返回记录。

## 修法

| # | 侧 | 修法 |
|---|---|---|
| ① | parfor 降低 | **按 target 分叉**，与 `cores()` 内建同口径：ELF 发 `OP_CALLRT RT_NCORES`，PE 发 `OP_CONST 4` |
| ② | `_emit_spawn_call` | 6 个实参改走 `_emit_call_args` / `_emit_call_free`（与 `_lower_spawn` 逐条同构） |
| ③ | `_emit_spawn_call` | PE 侧补建 `[handle, bp]` 记录（`RT_ALLOC(16)` + 两次 `OP_STORE`），返回记录而不是裸句柄 |
| ④ | `_target_of` | `rt_pos` 初值 0 → **-1** 作哨兵；取到负值即编译期 `eprint` 点名 `RT_<号>` 并 `exit(2)` |

①为什么不把 PE 的 `ncores` 做成真实现（`GetActiveProcessorCount`）：
那要占新的 IAT 槽，会让 `ws2_32` 整组后移（§7.53 / §7.54 的坑）。
**那是独立的一版，不夹在这里。** 先与 `cores()` 内建保持同口径（编译期常量 4）。

④是这一版真正的**杠杆**：0 是一个完全合法的代码偏移，所以"某个 target
少生成一个例程"会安静地变成 `call <text_base + 0>`。改成 -1 哨兵之后，
同一类缺陷**在编译期就点名**，与 §4.2b 的 IAT 发射期门禁同口径。
v4.248 的 `RT_EPRINT`（ELF 实现写好了没接线）是同一个形状，那次靠人肉读代码发现。

## 验证

`s57_parfor` 六行在 qlmc → PE 上与 stage-0 逐字节一致：

```
stage-0 → PE : 45 20 30 10 0 7   rc=0
qlmc    → PE : 45 20 30 10 0 7   rc=0
```

修复前 qlmc → PE 是 `rc=1`、stdout 为空。期望值取自舞台文档
（`02-language.md` 的归约定义）与 stage-0 的既有行为，**不是从某一侧产物抄的**。

新门禁已反向验证：把 `_gen_ncores_elf` 的调用去掉，compiler 当场报
`运行库例程 RT_<号> 在当前 target 上从未生成`，而不是发出 `call 0`。

| 项 | 结果 |
|---|---|
| 本地四格差分（`s57_parfor`） | **4/4 一致** |
| `check_docs.py` | **PASS** |
| CI（`ci.yml` / `bench.yml`） | 见下方推送记录 |

## 教训

**"夹具存在但没进对应门禁"是第 N 次了**（v4.254 的 `s51_fs`、这次
`s57_parfor`）。而且这次的范围更大：不是"某个夹具没注册"，而是
**parfor 这条路径在 PE 后端上从来没有过任何夹具**。

两条可以落地的纪律：

1. **`rt_pos` 这类"位置表"不许用 0 当默认值。** 0 在这个语境里是合法值，
   做不了哨兵——用 -1。所有"查表拿偏移/编号"的地方都该照这条核一遍。
2. **发射期门禁要覆盖"运行库例程"这一层，不只是 IAT。** v4.236 只挡
   `OP_CALLIAT`，`OP_CALLRT` 一直是裸奔的。这一版补齐了，代价是
   `_target_of` 多一次比较。
