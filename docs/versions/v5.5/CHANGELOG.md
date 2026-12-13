# v5.5 — C 回调能力加门禁（它一直能用，但**没有任何保护**）

- 日期：2026-12-13
- 影响面：`tests/selfhost/s112_cb_thread.qma` / `s113_cb_wait.qma` / `s114_cb_timer.qma`（新）、
  `tests/qlmc_test.py`、`tests/elf_diff.py`

## 一、为什么加这条门禁

`v4.324` 的 C 互操作调研实测发现：

> **qlmc 的入向整数回调今天就能用** —— `CreateThread` / `RegisterWaitForSingleObject` /
> `CreateTimerQueueTimer` 三个回调实测正确。原因是 qlmc 的**整数 ABI 已经是 Win64**
> （`RCX RDX R8 R9` + 32 B shadow + call 点 `rsp≡0` + callee-saved 正确）⇒ 整数回调是"零指令 identity"。

**但当时没有任何门禁钉住它** —— `s12_ffi` 只测 int，`t120` 只跑 stage-0。

> 也就是说：**任何人改 `_emit_call_args` / `OP_ARG` / CALLIAT 发射，都可能静默破坏这个能力**，而 CI 全绿。

触碰面（调研给的硬数字）：qlmc 侧 3 个 emit handler + **26 个 `_emit_call_args` 调用点** +
**191 处**直接 `OP_ARG` + 55 处 `CALLIAT`。

## 二、三个夹具

| 夹具 | 场景 | qlmc 期望 stdout |
|---|---|---|
| `s112_cb_thread` | `CreateThread(..., worker, p, ...)`，worker 写 `p[0]=123` | `1/0/123/1` |
| `s113_cb_wait` | `RegisterWaitForSingleObject`，2 参回调 | `1/1/1/789/0` |
| `s114_cb_timer` | `CreateTimerQueueTimer`，7 参出向 + 2 参回调 | `1/1/456/1` |

### 两个必要的设计决定

**① OS 句柄必须归一化成 `1`**
原始句柄会**随二进制布局变**：同一探针的 timer queue 句柄实测 **17084928 / 17057776** 两种。
不归一化 → 夹具不可复现。

**② stage-0 侧只做"能编译"检查，不做逐字节差分**
> **stage-0 的回调 ABI 是 SysV 形状，运行同一夹具会在回调里 0 页故障（rc=5）。**

这**独立验证了 v4.324 调研的结论**（stage-0 出向对、入向错：OS 用 RCX 传参、它读 RDI → 页故障）。

因此 `CASES` 扩展成**三元组**：第三项 = qlmc 期望 stdout，stage-0 侧只检查"能编译"。
`tests/elf_diff.py` 已同步支持三元组（这两类夹具在 ELF 上两侧都编不出 `@ffi`，记 SKIP）。

## 三、门禁断言（`tests/qlmc_test.py`「C 回调：Win64 整数 ABI」）

**`irdump` 层**逐项核对：
- 每个 `CALLIAT` 前 `ARG imm=0..3` **升序**
- `STKARG 32/40/48`、`STKALLOC=48/64`、`frame >= 32`
- 回调 `PARAM`

**源码契约**：`_arg_reg_of` / `_out_arg_reg` = `RCX → RDX → R8 → R9`

**带 3 条自检**：乱序 / 缺栈参 / shadow 错都判红 —— **门禁自身可验证**。

## 四、夹具编号让号

并发开发导致 `s109`/`s110` 被其他分支占用（`s109_gen_oob`、`s110_epoll_echo`）。
本版让到 **`s112`–`s114`**（文件名不同，无 git 冲突）。

## 五、验收

| 判据 | 结果 |
|---|---|
| `qlmc_test` | **PASS=341 FAIL=0**（本分支基线 320，+21） |
| `std -lib` | **72/72** |
| `bootstrap --strict` | **[2] 106/106** + `[3]` 不动点 PASS + **`[3.5]` auto==j1 PASS** |
| 每夹具连跑 3 次 | 逐字节一致 |
| 文本门禁 | 全 PASS |

## 六、教训

**"已经工作的能力"和"有门禁保护的能力"是两件事。**

这个能力从 qlmc 的整数 ABI 做对那一刻起就能用，但**没有任何测试钉住它** ——
触碰面有 191 处 `OP_ARG` + 26 个调用点，任何一处改错都会静默破坏它，而 CI 全绿。

> **凡是"能工作但没有门禁"的能力，都是负债** —— 它的正确性只存在于某个人当时的记忆里。
