# v4.256 — `substr` 越界检查 + `to_int` 两条缺失检查 + 夹具注册门禁

- 日期：2026-12-12
- 任务：**第一阶段「统一核心」**。
- 影响面：`bootstrap/qlmc/qlmc.qma`（新增 `_bi_substr`、`_gen_str_to_int`
  三条指令、保留串 `SID_SUBSTR_FAIL`）、`tests/qlmc_test.py`、
  `tools/dev/check_cases.py`（新门禁）、`tools/dev/diff_sweep.py`（新工具）、
  `.github/workflows/ci.yml`、`tests/selfhost/s72`–`s78`（新夹具 ×7）。

这一版有三块，前两块是缺陷，第三块是**让这两块缺陷以后不会再躲过门禁**。

## 一、`substr()` 在 qlmc 上一条边界检查都没有

| 变体 | stage-0 | qlmc（修前） |
|---|---|---|
| `substr("abcdef", 2, 100)` | `exit(1)` + `substr() range out of bounds` | **rc=0，返回 101 字节，泄漏堆内容** |
| `substr("abcdef", 2, 0-1)`（负长度） | `exit(1)` + 诊断 | **page fault**（负长度直接进 `MEMCPYN`） |
| `substr("abcdef", 0-1, 2)`（负起点） | `exit(1)` + 诊断 | **rc=0，读串头之前 1 字节** |

合法边界（`lo=0,n=0` / `lo=len,n=0` / `lo+n==len`）两侧本来就一致。

**修法**：三条检查，缺一不可——

```
lo < 0        -> fail     0x8C = jl（有符号）
n  < 0        -> fail     0x8C = jl（有符号）
lo + n > len  -> fail     0x87 = ja（无符号）
```

**为什么不能只查最后一条**：`lo = -1, n = 2` 时和为 **1**，仍在范围内 ——
无符号比较会把这种输入放行，而 stage-0 会拒。负数必须单独用有符号比较拦。

**为什么必须抽成独立函数**：`_lower_builtin` 贴着 `SLOT_TEMP(416)`
（`08-handoff.md` §4.1），三条检查就地写进去会让自举 stage-2 编不过自己。
新增 `fn _bi_substr(fc, nd) -> int`，`_lower_builtin` 里只留一行调用。

新保留串 `SID_SUBSTR_FAIL = 7` **在 `_seed_reserved_strs` 末尾 push** ——
前面的 SID（0–6）一个都不位移。消息逐字符对齐 stage-0 的 `__substr_fail`，
不带结尾换行（`RT_EPRINT` 会补）。

## 二、`str.to_int()` 两侧各缺一半

| 输入 | stage-0 | qlmc（修前） |
|---|---|---|
| `""` / `"-"` / `"+"` | `exit(1)` + 诊断 | **rc=0，静默给 0** |
| `"9223372036854775808"`（INT64_MAX+1） | `exit(1)` + 诊断 | **rc=0，静默回绕成 INT64_MIN** |
| `"12abc"` | `exit(1)` | `exit(1)`（本来就一致） |
| `"0"` / `"-0"` / `"+5"` / `"007"` / INT64_MAX | 正常 | 正常（本来就一致） |

qlmc 缺两条：

1. **`.done` 之后没有"一位数字都没读到"检查**（stage-0 是 `jz digits, l_fail`）。
2. **累加后没有"乘法回绕成负数"检查**（stage-0 是 `jcc "l" acc, 0`）。

**修法（第一条的关键在"改指针不改下标"）**：原来两个符号分支都是
`mov r8d, 1` 把下标直接置 1，于是 `"-"` 在 `.done` 时 `r8 == 1`、
`"-0"` 也是 `1` —— **区分不出来**（stage-0 用独立的 `digits` 计数器所以分得清）。
改成 `add rcx, 1` 把**字符串指针**推过符号位、`r8` 从 0 开始，于是
`r8` 恰好就是"读到的数字个数"，`cmp r8, 0` + `je .fail` 一条就够。

第二条加 `test r10, r10` + `js .fail`（`OP_JCMP` 的 `0x88`）。

### 诚实边界：`INT64_MIN` 仍然被拒

`"-9223372036854775808"` 是**合法的** int64 最小值的十进制写法，但：

- **stage-0 现在就拒它**（它的回绕检查在符号应用之前触发）；
- qlmc 修前**接受**（因为完全没有回绕检查）；
- 本版给 qlmc 补上回绕检查后，**两侧都拒** —— 这是**同口径**，不是修好。

要真正接受它，得两侧一起改（判据要从"乘完变负"换成"无符号幅度 vs
按符号不同的上限"），登记在 `07-gaps.md` §7.60，**不在本版范围**。

## 三、让上面两块缺陷以后躲不过去

这是本版最有价值的部分。

### 3.1 13 个"只在 stage-0 轨道里跑"的盲区夹具

`tools/dev/check_cases.py` 扫出：62 个可执行自举夹具里，**13 个只被
`run_native_tests.sh` 引用**，而那个脚本走的是 **stage-0 native** ——
它们对 qlmc 是**全盲区**。

这个形状正是 v4.254（`s51_fs` 从未注册）与 v4.255（`s57_parfor` 只在
stage-0 脚本里）连着两版翻车的**同一个根因**。两版 CHANGELOG 都写了
"值得单独加一个门禁"，**一直没人加**。这版补上。

注册前逐个实测 stage-0 vs qlmc 的 PE 产物：**13/13 逐字节一致**，
所以这是一次**纯扩覆盖**的改动。唯一不能进 `CASES` 的是 `s50_syscall`
（`syscall()` 在 PE 上按设计编译期拒绝，属 ELF 侧夹具）。

### 3.2 `tools/dev/check_cases.py`（新门禁，已接进 CI 两个 job，`--strict`）

判据：

- 有顶层 `fn main` 的夹具 → **必须被某个门禁文件引用**，否则 FAIL；
- 只被 stage-0 档门禁引用 → WARN（**这正是 v4.255 的形状**）；
- 无 `fn main` 的依赖模块（`mod_*.qma`）→ 自动放行；
- `HELPER_OK` 白名单**带自检**：登记为辅助模块却其实有 `fn main` 的直接判失败
  （与 `qlmc_coverage.py` 的 `PLATFORM_SPECIFIC` 同一条纪律，防止名单变成藏缺口的黑洞）。

### 3.3 `tools/dev/diff_sweep.py`（新工具，748 行，纯标准库）

一个文件跑**四格**（stage-0/qlmc × PE/ELF），比 stdout 逐字节 + 退出码。
现有 62 个夹具实测：**PE OK 60 / DIFF 1 / SKIP 1；ELF OK 59 / DIFF 2 / SKIP 1**，
三条红**全是已知边界**（`s42_aggeq` 的 stage-0 聚合判等、`s22_f64print` 的
ELF f64 精度、平台专属 SKIP），**没有新语义分叉**。

反向验证：`cores()` 的 PE 分叉（stage-0 12 vs qlmc 4）能被它抓到。

> 顺带查清一件一直被误解的事：`tests/elf_diff.py` **没有任何调用点**，
> 是纯本地手动工具 —— "进 `CASES` = 自动有 ELF 覆盖"**是错的**。
> ELF 侧的运行时差分在 CI 里**一直缺席**。本版新增的 `diff_sweep.py`
> 已经能覆盖 ELF 格，把它接进 CI 是下一版的事。

## 验证

| 项 | 结果 |
|---|---|
| 7 条新夹具 stage-0 vs qlmc 逐字节 | **7/7 一致**（修前 3 条静默错值 / 1 条 page fault） |
| `qlmc_test.py` | **PASS=190 FAIL=0**（原 150：+26 来自 13 个注册，+14 来自 7 条新夹具） |
| `elf_diff.py` | PASS=83 SKIP=2 FAIL=1（残余仍只有既有的 `s22_f64print`） |
| `check_cases.py --strict` | **PASS**，62/62 可执行夹具全被引用 |
| `check_names` / `check_origin` / `check_docs` / `check_static_words` | 全 **PASS** |
| `tests/selfhost/s*.qma` 用新 qlmc 全编 | 只有 `s50_syscall` 在 PE 上按设计被拒 |

## 教训

1. **"夹具必须注册"这条纪律，写进 CHANGELOG 两次都不算数 —— 要写成门禁。**
   v4.254 和 v4.255 的教训段落都写了同一句话，然后同一类缺陷又发生了一次。
   **凡是"值得加一个门禁"的结论，必须当版就加，否则下一版一定重犯。**
2. **失败路径的夹具，一个文件只能钉一个失败。** 失败会 `exit(1)` 中断程序，
   两条放进同一个文件，第二条永远跑不到 —— **夹具会假绿**。这就是
   `s72`–`s78` 拆成 7 个文件的原因。
3. **`elf_diff.py` 从没被调用这件事说明：工具的"存在"不等于"在跑"。**
   以后加任何差分工具，都要在 CHANGELOG 里写清"它在哪个 CI 步骤里被执行"，
   而不是只写"它支持什么"。
