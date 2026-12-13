# v5.6 — stage-0 `let` 不可变收口（修分叉）+ 回调夹具的 BOOLEAN 位宽 bug

- 日期：2026-12-13
- 影响面：`tools/stage0/qlm.py`、`tools/stage0/qlm_native.py`、`bootstrap/qlmc/qlmc.qma`、
  `tests/qlmc_test.py`、`tools/dev/check_bad.py`、`tests/bad/let_rebind*.qma`（新）、
  `tests/selfhost/s112–s114_cb_*.qma`

## 一、修 v5.0 漏掉的分叉：stage-0 侧 `let` 不可变

| | `let x = 1  x = 2  print(x)` |
|---|---|
| **stage-0 改前** | **编过，rc=0，打印 `2`** ❌ |
| **stage-0 改后** | `rc=1` `[qlm] 编译错误：line 5: 不可变绑定 x 不能重新赋值（若需重绑定请写成 'let mut x'）` |
| **qlmc** | `rc=2` `error: line 5: …`（去前缀后**逐字相同**） |

v5.0 的计划六步只做了 ①②③，④（stage-0 同款）与 ⑤ 从未执行 ⇒ **从"两侧都不检查"（一致）变成了"一侧检查一侧不检查"（不一致）**。

### 修复面：37 个赋值点 / 10 个声明位 / 8 个文件

| 目录 | 红文件 | 赋值点 |
|---|---|---|
| `std/` | **0** | **0**（v5.0 ③ 的共享修复已覆盖） |
| `tests/` | 5 | 33（`t158_chunk` **24** / `rt/two_allocs_slot_clobber` 4 / `t171_syscall` 3 / `t126_closure` 1 / `t79_sse` 1） |
| `bench/` | 1 | 1（`b73_graph_bfs`） |
| `fixtures/` | 2 | 3 |

**`t158_chunk` 的 24 处是同一形状** —— 全是同一个变量 `n`（chunk 长度）反复"搬入新分块流→重扫"。**一个 `let mut n` 覆盖全部 24 个赋值点。**

> 修一个"一侧漏做"的分叉时，**不能假设"受影响的文件集合与另一侧相同"**。
> 共享源码（`std/`）会被另一侧的修复顺带覆盖；**真正漏网的是"只在这一侧轨道上被编译"的文件**。

### 关键证明：`let` → `let mut` 产物逐字节不变

| 类型 | 数量 | 结果 |
|---|---|---|
| 可执行 | **6** | **md5 全部逐字节相同**（b73 `2baa1768` / two_allocs `62ff7ce9` / t126 `07d66563` / t158 `8320c284` / t79 `80eb5665` / t171 `4c670fbf`） |
| 库 `--lib` | 2 | 仅 `meta` 段变，`globals` 段 sha **相同** |

**库的差异不是 `mut` 进了 codegen** —— 判据：源文件末尾**只加一行注释**，`meta` 段照样变（32020→32036 字节）。`meta` 是源码敏感元数据。

## 二、门禁从"手工名单"升级成**强制机制**

### ⚠️ 发现第三个门禁盲区：`check_bad` 以前**只跑 stage-0**

> `check_bad` 原实现 **grep qlmc = 0 命中** —— 它证明的是"**stage-0 拒绝**"，
> **不是"两侧都拒绝"**。

这解释了为什么 v5.0 漏掉 stage-0 侧却能全绿：**门禁从来没检查过 qlmc**。

### 三条不变量（`tools/dev/check_bad.py:77` `SINGLE_SIDE_KNOWN`）

| 情形 | 强制要求 |
|---|---|
| 两侧都拒绝且正文逐字相同 | **必须**登记 `NEGATIVE_BOTH_SIDES`（不登记就红） |
| 只有一侧拒绝 | **必须**在 `SINGLE_SIDE_KNOWN` 声明 |
| 声明/登记失效 | 棘轮：立即红 |

**门禁自测 6 种破坏全部该红必红**：未登记→红 / 单侧未声明→红 / 两侧都编过→红 / 正确登记→绿 / 正文分叉→红 / 声明后两侧都拒绝→红。

> **"两侧都得对"需要专门的门禁强制** —— 差分夹具只能发现"两侧行为不同"，
> **发现不了"两侧都错"或"只有一侧被修"**。

## 三、回调夹具的 `BOOLEAN` 位宽 bug（CI 红的真因）

**CI 报**：`cb_wait` 期望 `…789\n0` 实得 `…789\n11696336896`；`cb_timer` 期望 `…456\n1` 实得 `…456\n11701381633`。

**最初判断是"未初始化堆内存"—— 错了。** 夹具原本就有 `mem_store64(p, 8, -1)`。

**真根因**：`TimerOrWaitFired` 是 **1 字节 `BOOLEAN`**（`typedef BYTE BOOLEAN`），
Win64 ABI 只保证实参寄存器**低 8 位**，高 56 位**未定义**。真 Windows threadpool 在 RDX 高位留堆指针：

```
11696336896 = 0x2B927F000   低 8 位 = 0  ✓（期望 fired=0）
11701381633 = 0x2B974EA01   低 8 位 = 1  ✓（期望 fired=1）
                             高位 = 0x2B9xxxxx（堆指针）
```

夹具把第 2 参声明成 `int` → `mem_store64` 原样存整个 RDX → 打印未定义高位。
**wine 的高位碰巧是 0，所以本机一直绿。**

**修法**：`s113`/`s114` 的回调第 2 参 `int` → **`u8`**（`irdump` 里入口 `PARAM 1` 后紧跟 `TRUNC imm=16`，即 `movzx` 丢高位）。
另修三处时序：轮询**被断言的** `p[8] != -1`（原来轮询 `p[0]`，写与读之间有窗口）；
`s113` 的 `ph` 槽先写 0 + 注册失败断言（原先是未初始化槽）；`s112` 把 `assert(w == 0)` 提到读 `p[0]` 之前。

### 新门禁：**stdout 不允许出现绝对值 > 1024 的整数**

`CB_STDOUT_MAX_ABS = 1024`，`cb_stdout_big_ints()` 扫 stdout 的所有整数（用绝对值防符号扩展的大负数），
命中即 FAIL，**即使期望值比对已经通过也查**。

> **这比"记得归一化/初始化"可靠** —— 它会在夹具写错时立刻红，而不是在 CI 上随机红。
> 另加自检：CI 两个真实坏值 `11696336896` / `11701381633` 必须被抓、正常 stdout 不误伤。

## 四、🔎 顺带查出 **12 条反向分叉**（未修，已声明）

82 个负向夹具里有 **12 个只有 stage-0 拒绝、qlmc 接受**：

```
bound_body_exceed  bound_enum_eq  bound_struct_ord  bound_unknown
ffi_str_param      ffi_struct_param
modver_major       modver_nodecl
pub_hidden         neg_str
nonexhaustive      wildfirst
```

**判据是源码级的**（不是二进制过期）：`qlmc.qma` 里 grep「不穷尽」「通配臂」「未知约束」「FFI 只接受」**全 0 命中**。

**这是 v5.0 分叉的镜像** —— 那次是"qlmc 有、stage-0 没有"，这次反过来。
意味着 qlmc 缺了一整族检查：**match 穷尽性 / 通配臂位置 / 泛型约束 / `pub` 可见性 /
模块版本 / FFI 参数类型 / 负数下标**。

已记入 `SINGLE_SIDE_KNOWN`，每次跑 `check_bad` 都会摆出来。**单独立项修。**

## 五、验收

| 判据 | 结果 |
|---|---|
| `check_bad` | **82 夹具 PASS**（两侧都拒绝 70，其中正文相同 4 已登记；只有 stage-0 拒绝 12 已声明；只有 qlmc 拒绝 **0**；两侧都能编过 **0**） |
| `qlmc_test` | **PASS=347 FAIL=0**（三条回调各多一条"stdout 无 >1024 整数"断言 + 自检） |
| 三夹具各跑 3 次 | 逐字节一致（sha256 前 12 位 `3c79c02cef44` / `b9e86a236c9e` / `809c606a767b`；max abs **123 / 789 / 456**） |
| `std --lib` | **72/73**（唯一失败 `park_linux` 平台排除） |
| `bootstrap --strict` | **[0]–[3.5] 全 PASS**，等价 **107/107**，不动点 PASS，`-j auto == -j1` PASS |
| 文本门禁 | 7 项全 PASS（`check_cases --strict` 108/108） |

## 六、并发教训

`wt-v56-immut` 这个 worktree **被两个 agent 同时占用**（我派了两次同一条线）。
另一条线的提交 `a7efa27` 把本 agent 写的 `check_bad.py` 一并扫了进去。

> **一条 worktree 只给一个 agent。**
> 派任务前先看已有 worktree 分支名 + 最近 `git log`，确认没有重复。
