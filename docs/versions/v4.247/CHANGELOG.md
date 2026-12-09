# v4.247 — `assert` 失败时 SIGSEGV（第 11 个隐式 PE 依赖）

- 日期：2026-12-09
- 任务：**第一阶段「统一核心」** —— 错误路径上的平台分叉。
- 影响面：`bootstrap/qlmc/qlmc.qma` + 新夹具 `tests/selfhost/s60_assert.qma`。

## 症状

```quelmara
assert(1 == 2, "should fail")
```

| | stdout | stderr | 退出码 |
|---|---|---|---|
| stage-0 | `1` `2` | `assert failed: should fail\n` | **1** |
| qlmc（修前） | `1` `2` | `should fail`（无前缀无换行） | **139（SIGSEGV）** |

`02-language.md` §7 和 `07-gaps.md` 都写着「失败 → stderr 消息 + **退出码 1**」。

## 根因

`RT_DIE`（assert 失败走的运行库例程）是**手写机器码**里无条件调 Win32：

```quelmara
_mov_imm(code, RCX, -12)              // STD_ERROR_HANDLE
_addfix(ctx.fixes, c1, I_GETSTD, 3)
...
_addfix(ctx.fixes, c2, I_WRITE, 3)
...
_addfix(ctx.fixes, c3, I_EXIT, 3)
```

**没有按 target 分叉。** ELF 没有 IAT 表，三个槽全回填成 0 →
`call [rip+0]` → 跳到文件头 → SIGSEGV。

**症状极具误导性**：消息**能正常打出来**（说明 `RT_DIE` 确实跑到了写
stderr 那一步），紧接着才崩。看起来像"打完消息之后出的问题"，而不是
"这个例程本身在 ELF 上不存在"。

这是第 11 个「隐式 PE 依赖」。**v4.236 的发射期门禁抓不到它** ——
那条门禁判的是 IR 层的 `OP_CALLIAT`，而这里是手写机器码里的
`_addfix(..., I_GETSTD, FK_IAT)`。

## 做法

### 1. `RT_DIE` 加 ELF 分支

```quelmara
if ctx.target == 1 {
    // write(2, msg, len) 然后 exit_group(1)
    ...
    _mov_imm(cb, RAX, SYS_EXIT_GROUP)
    _mov_imm(cb, RDI, 1)               // exit code = 1（与 stage-0 一致）
    _syscall(cb)
    _ret(cb)
    return
}
```

### 2. 补上 `assert failed: ` 前缀

stage-0 的 `__assert_fail` 打的是 `assert failed: <msg>\n`
（`qlm_native.py:4322`），而 qlmc 直接把用户消息丢给 `RT_DIE`。

修法：lowering 里用 `RT_CAT` 拼上前缀常量。前缀的串表下标必须**固定** ——
`FnCtx` 里没有 `strs`（v4.239 / v4.243 都撞过这个），所以在 `parse` 的
prologue 里紧跟 `"true"` / `"false"` 之后 push，定死 `SID_ASSERT_PRE = 2`。

### 3. 补上换行

PE 和 ELF **两侧都缺**。stage-0 是 `fprintf(stderr, "...%s\n", msg)`
（`qlm.py:5788`），消息后必须有一个 `\n`。少了它两侧 stderr 差一个字节。

### 4. 无消息时的 `(no message)`

```quelmara
assert(1 == 2)      // 无消息
```

stage-0 打 `assert failed: (no message)`，qlmc 原来**什么都不打**、直接退 1。
补上同一条常量（`SID_ASSERT_NOMSG = 3`）。

## 验证

| 项 | 结果 |
|---|---|
| `assert(1 == 2, "boom")` ELF | stdout `1`、stderr `assert failed: boom\n`、rc **1** |
| 同上 PE | 逐字节一致 |
| `assert(1 == 2)`（无消息） | `assert failed: (no message)\n`，rc 1，两侧一致 |
| 新夹具 `s60_assert` | 故意失败，判退出码 + stderr + stdout 截断 |
| `run_native_tests.sh` | **PASS=150 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（900608 B，52/52 组） |
| 覆盖率 | **70/70** |

## 为什么这个 bug 值得单独一版

它的三个特征叠在一起，是「统一核心」里最难发现的一类：

1. **只在错误路径上触发** —— 正常测试全绿，只有 assert 失败时才崩。
2. **症状指向错误的位置** —— 消息打出来了、然后崩，容易怀疑"消息之后的代码"。
3. **门禁覆盖不到** —— 手写机器码里的 `FK_IAT`，绕过 IR 层的 `OP_CALLIAT` 检查。

修完之后，「ELF 上不会有 IAT 调用」这条**在运行库例程里也成立**了 ——
此前它只在 IR 层被保证。
