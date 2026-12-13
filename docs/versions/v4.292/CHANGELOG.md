# v4.292 — assert 失败时 stdout 多一个换行：`__die` 补换行用了未初始化的句柄槽

- 日期：2026-12-13
- 版本：v4.292（base `3d5ac66` = v4.291）
- 任务：**策略/一致性** —— 收 assert 失败路径的 stdout 污染（`tests/win_assert` 那条）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_gen_die` 的 PE 分支一行）、
  `tests/run_win_tests.py`（新增 `test_assert_msg_len` 驱动测试）。

## 现象

`tests/win_assert.qma`（`print("before assert"); assert(1==2,"expected fail")`）：

```
stage-0 → stdout = "before assert\n"   （14 字节）
qlmc    → stdout = "before assert\n\n" （15 字节，多一个换行）
```

**注意不是断言消息的问题**（stderr 两侧本来就一致），是 stdout 被多写了一个
换行字节。消息长度扫描后进一步确认：**只有断言消息长度 12..15 会中**
（拼接长度 `"assert failed: "(15) + 12..15 = 27..30`），8..11 和 16+ 正常。

## 根因：补换行 WriteFile 的句柄读的是**从未写过的栈槽**

`__die`（`_gen_die` 的 PE 分支）先写消息、再补一个换行：

```
sub rsp, 0x68
[rsp+0x28] = rcx            ; 消息指针
rcx = -12 ; call GetStdHandle   ; rax = stderr 句柄
rcx = rax
rdx = [rsp+0x28]            ; 消息
r8  = [rsp+0x28] ; len_of(r8)   ; 长度 = [msg-8]
lea r9, [rsp+0x50] ; [rsp+0x20] = 0
call WriteFile               ; 写消息（stderr）✓
rcx = [rsp+0x30]            ; ← **这个槽从来没被写过！**
lea rdx, [rip+newline] ; r8 = 1 ; ...
call WriteFile               ; 写换行 —— 写到"某个句柄"上
```

`[rsp+0x30]` 位于 `__die` 自己的帧里，但代码只往 `[rsp+0x28]` 存过东西
（`_mov_rsp_store(code, 0x28, RCX)`）；补换行前又**没有**把 `GetStdHandle`
的返回值存进去，于是读到的是**上一条调用路径（断言消息拼接 `RT_CAT`）
留在那个栈深度上的残留字** —— 典型的**未初始化读（UB）**。

后果取决于残留字恰好是什么：

| 残留字 | 表现 |
|---|---|
| 恰好等于 **stdout** 句柄 | 断言失败时 **stdout 多一个换行**（本版修的这条） |
| 无效值 | 换行**静默丢失**（stderr 少一个字节）——比污染更难发现 |
| 恰好等于 **stderr** 句柄 | 看起来完全正常 |

## "为什么只有 12..15" —— 答案是 UB，不是设计阈值

这个数字**必须解释清楚**，做了三个对照实验：

| 实验 | 结果 |
|---|---|
| 消息是字面量 `"m"×12` | 触发（stdout 多 `\n`） |
| 消息由**运行时拼接**（`while i<12 { s += "m" }`） | 触发 → 跟**长度**走，不跟 rdata 布局走 |
| 在消息前再放一个无关字面量（移动 rdata 布局，长度不变） | 触发 → 排除 rdata 偏移 |

结论：**触发条件是"拼接后的长度"**（15+消息长度），因为残留字来自
`RT_CAT` 的调用路径（它的帧深度/写入内容与拼接长度相关）；只有长度落在
27..30 时那段残留字**恰好等于 stdout 句柄**，于是换行被写到 stdout。
换成别的长度，残留字是无效值（换行丢失）或恰好是 stderr 句柄（正常）。
**"12..15"不是阈值，是"残留字恰好等于某个句柄"的巧合区间** —— 修好后
与长度完全无关。

## 修法

`GetStdHandle` 之后立刻把 stderr 句柄**存进 `[rsp+0x30]`**
（`_mov_rsp_store(code, 0x30, RAX)`），补换行时读到的就是确定值。
一行改动，无行为副作用。

## 夹具

单文件夹具钉不住：**assert 失败即 `exit(1)`，一个文件只能测一个长度**。
按 v4.272 t198 的口径做成**子进程驱动**（`tests/run_win_tests.py::test_assert_msg_len`）：
对消息长度 **8..20** 每档生成一个临时程序，**两侧各编一遍、各跑一遍**，
逐字节比较 `(rc, stdout, stderr 尾部)`，并要求 `stdout == b""`、`rc == 1`、
`stderr` 以 `assert failed: <msg>` 结尾。

## 验证

冷编 `build/impl/qlmc.exe`：md5 `691700e628ea`（基线 `8b886a59…` 未覆盖）。

| 项 | 结果 |
|---|---|
| 消息长度 8..20（22 格：11 档 × 两侧） | **全部正确**：stdout 空、rc=1、stderr 尾带换行 |
| 改前必红 | 基线 v4.291：长度 12..15 的 stdout = `0a`（多一个换行） |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=264 FAIL=0**（基线 262 + s95 的 2 条） |
| `std/**/*.qma -lib` | 70/71（仅 `std/park_linux`，按设计） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | 92 个，失败集合不变（仅 `s50_syscall`） |
| `bootstrap_test.py --strict` | PASS（含不动点 `stage-2 == stage-3`） |
| `run_win_tests.py`（新增 `test_assert_msg_len`） | 见下一条版本/验收汇报 |

## 一般化

> **"补一段输出"时最容易犯的错：把句柄/上下文只放进寄存器给第一段用，
> 第二段再从一个"以为存过"的栈槽读回来。** 这类 bug 的表象随布局漂移
> （有时污染 stdout、有时丢字节、有时正常），单看某一档很容易误判成
> "偶发"或"环境问题"。
>
> **判据**：写第二段输出前，句柄要么在**同一个寄存器**里连续用，要么在
> **第一次拿到时就显式落栈**；不要依赖"这个槽应该还留着上次的值"。
