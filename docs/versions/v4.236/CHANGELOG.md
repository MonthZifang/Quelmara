# v4.236 — 把"隐式 PE 依赖"从运行期崩溃前移到编译期门禁

- 日期：2026-12-09
- 任务：**第一阶段「统一核心」** 的收口动作 —— 给这一类 bug 装上探测器。
- 影响面：**只有 `bootstrap/qlmc/qlmc.qma`**。

## 为什么需要这一版

v4.232–v4.235 一共修了 **9 个** "Linux 上能编、跑起来 SIGSEGV" 的内建：

| 版本 | 内建 |
|---|---|
| v4.232 | `syscall` |
| v4.233 | `write_text` / `fs_mkdir` / `fs_remove` / `file_exists` |
| v4.235 | `read_text` / `thread_yield` / `sleep_ms` / `args` |

**每一个的症状都一样**：编译期一声不响，运行期 `call [rip+0]` 直接崩。
而每一次都要**先把它编到 Linux 上真跑**才发现 —— 这条链路太长。

病根也完全一样：lowering 里几十个内建是"**无条件**发 `OP_CALLIAT <Win32 IAT 槽>`"，
只有真正写了 `if fc.target == 1` 分叉的才安全。而 ELF 后端**没有 IAT 表**，
`_target_of(FK_IAT)` 在 ELF 上返回 0，于是 `call [rip+0]` 跳到文件头。

## 做法

在 `_emit_ir` 的 `OP_CALLIAT` 分支前加一道判据：

```quelmara
if fc.target == 1 {
    _fail_iat_on_elf(ins.imm)
}
```

编译立刻失败，并**点名是哪个 IAT 槽**：

```
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 12 = SwitchToThread）
  这通常意味着某个内建缺少 `if fc.target == 1` 的 ELF 分支。
```

### 为什么这条不会误报

ELF 侧**本来就不该有任何 IAT 调用**。IAT 是 PE 的导入表机制，ELF 用的是
裸 `syscall` 或 `FK_RT`（运行库例程）。所以"ELF 上出现 CALLIAT"是
**结构性的不可能**，不是"某种情况下不该有"。

### 为什么要抽成独立函数

`_emit_ir` 的帧**贴着 `SLOT_TEMP`(416) 上限**。在里面拼三行 `eprint`
字符串会多要几个局部变量，自举当场编不过自己。

这是**第七次**撞同一个墙（v3.90 / v4.232 / v4.233 / v4.234 / v4.235 ×2 /
本版）。这条限制已经成了这个代码库里最反复的税。

## 验证门禁真的有效

光看"没报错"证明不了门禁能用 —— 那可能只是路径根本没走到。所以做了
**反向验证**：把 `thread_yield` 的 ELF 分支从源码里删掉，重编一个
"故意有缺陷"的编译器，再用它编一个调 `thread_yield()` 的 ELF 程序：

```
$ wine /tmp/qlmc_gate.exe build /tmp/t_gate.qma --target elf -o /tmp/t_gate3.elf
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 12 = SwitchToThread）
  这通常意味着某个内建缺少 `if fc.target == 1` 的 ELF 分支。
  见 docs/07-gaps.md §4 与 docs/versions/v4.235/CHANGELOG.md。
```

**在没有这道门禁的 v4.235 上，同一个程序编得过、跑起来 SIGSEGV。**
这就是这一版要买的东西：把"到 Linux 上真跑才发现"变成"编译时就红"。

## 验证

| 项 | 结果 |
|---|---|
| 反向验证（删掉 ELF 分支的编译器） | **编译期报错，点名槽 12** |
| 正向：所有 ELF 夹具 | 全部照常编译、照常运行（门禁不误报） |
| `run_native_tests.sh` | **PASS=134 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（877056 B，45/45 组，2 组跳过） |

## 边界

这道门禁只覆盖 `OP_CALLIAT`。**还有一类同类问题是它抓不到的**：
内建在 ELF 上发了一条**合法的** `OP_CALLRT`，但那个运行库例程的 ELF 版
语义与 PE 版不同（例如 v4.224 的 `now_ns`：PE 用 QPC 两段式，ELF 用
rdtsc + 校准）。那种差异只能靠差分测试（`s5x` 夹具逐行比对）发现，
发射期看不出来。

所以这道门禁是**必要的但不充分的**：它挡掉"结构性不可能"的那一类，
剩下的靠"每个内建都要有 ELF 夹具"这条纪律。
