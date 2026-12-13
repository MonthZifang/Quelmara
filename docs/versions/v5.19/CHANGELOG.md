# v5.19 — 🎯 **qlmc 现在能在 Linux 上跑（不再依赖 Wine）**

- 日期：2026-12-14
- 影响面：`bootstrap/qlmc/qlmc.qma`（+144/−133）、`tools/stage0/qlm_native.py`（+24）、
  `docs/handoff/ELF-HOST-PORTABILITY-PLAN.md` §8

## 一、这是本项目定位上的一个转折

在此之前：

| 说法 | 实际 |
|---|---|
| "Linux 支持" | **只对用户程序成立**（`--target elf`）；**qlmc 自己仍跑 Wine** |
| "产品链路纯 Quelmara" | qlmc 的**宿主是 Windows PE**，Linux 上靠 Wine |
| "自举" | 只是 x86-64 PE 自举，**不是跨平台自举** |

**现在**：qlmc 被编成 **x86-64 静态 ELF**，`chmod +x` 后**不经 Wine 直接运行**。

```
$ ./qlmc_elf version      # rc=0
```

**四个 ELF qlmc 全部 sha256 相同**（`45eb013d…`，1,253,352 B）：
stage-1→ELF、stage-2→ELF、ELF→ELF、再 ELF→ELF —— **ELF 侧不动点成立**。

## 二、改动（只有 4 处函数 + stage-0 一处）

| # | 改动 |
|---|---|
| 1 | **`_die` 改走新的内部内建 `_qlm_die`**：`target==1` → `OP_EXIT`（发射期 `exit_group` 231）；PE 仍发原两条 `CALLIAT` |
| 2 | **`_read_text`** → `return read_text(path)` |
| 3 | **`write_file`** → `return write_text(path, str_from_bytes(buf))` |
| 4 | **`_args`** → `-> []str { return args() }` |
| 5 | 收尾：删 5 条文件 I/O `@ffi` + 5 个常量 + `_cmdline` + `_strlen_c` + `_is_blank`（保留 `GetCurrentProcess`/`TerminateProcess` 给 PE 的 `_die`） |
| **6** | **方案漏的一条：`tools/stage0/qlm_native.py` +24 行** —— stage-0 也得认 `_qlm_die` |

### 为什么 `_die` 必须做成"内建"而不是条件编译

**语言无条件下编译**：`target_os()` 只是 `OP_CONST`，`_opt` 没有常量分支删除
⇒ **两个分支的 `CALLIAT` 都会发射、照样撞 ELF 的 IAT 门禁**。

**也不能退化成源码里写 `exit(code)`**：PE 侧 `ExitProcess` 从 lowering 深处调用会 AV 自旋，
`qlmc_test` 的错误路径用例（要求干净退 2）会挂死。

### 槽号不能写死（方案这处是错的）

方案说"槽号固定 43/44"。**实际不是**：删 5 条声明又由 `ARGS_PRELUDE` 注入 1 条
`GetCommandLineA` 后整体挪位，**现在是 39/40**。
⇒ 实现改成**按声明名字查 `I_USER + nlocals`**，不写死。

## 三、验证（全部实测）

| 判据 | 结果 |
|---|---|
| **四个 ELF qlmc** | **sha256 全同**（`45eb013d…`），ELF 侧**不动点成立** |
| **不经 Wine 运行** | ✅ `version` rc=0 |
| **ELF qlmc 编 `s1_basics`** | 6,803 B ELF，rc=0，输出与 stage-0 `--target native` **逐行相同** |
| **105 组 selfhost 夹具** | ELF 版 qlmc 与 PE 版 qlmc 的 **ELF 产物逐字节相同**（0 差异；9 组两侧同拒：4 个无 main 库模块 + `s12_ffi`/`s112`/`s113`/`s114`/`s22_f64print`） |
| **PE 逐字节不变** | 116 组：**110 组逐字节相同、0 差异、0 rc 差异**（6 组两侧同拒） |
| **ELF `-j 2/4/8`** | **全部 == `-j1`** ⇒ M2 的判据**顺带成立**；`-j4` 快 **1.8 倍** |
| `qlmc_test` | **377/0**（改前改后都是） |
| `std -lib` | **72/72** |
| `bootstrap --strict` | `[0]` PASS 382.9 s / `[1]` PASS / **[2] 108/108 逐字节** / `[2.5]` PASS / **[3] 不动点** / **[3.5] auto==j1** 全 PASS |
| 文本门禁 | 全 PASS |

## 四、三个风险的实际结果（如实）

| 风险 | 结果 |
|---|---|
| **第一个 ELF qlmc 由谁产出** | 走了**退路**（stage-0 编 PE → Wine 跑一次 `--target elf`）。<br>**stage-0 `--target native` 直出仍不行**，但原因不是缺内建：qlmc 源码里还有 `GetCurrentProcess`/`TerminateProcess` 两条 `@ffi`（PE 的 `_die` 要用），stage-0 在非 Windows 是**声明期硬失败**。<br>彻底去 Wine 需把这两条也改成内置 IAT 槽（动 `build_rdata`/`_iat_names_str`） |
| **8 MB 主栈** | **完全没发生** —— ELF 自编在 `ulimit -s` = **128 KB** 下仍成功（64 KB 才 SIGSEGV），**8 MB 有约 100 倍余量**；PE 头的 16 MB 是 v2.19 那代递归 lowering 的历史遗留 |
| **I/O 错误码** | 发生了但**正常路径不可见**：实测"源文件不存在"仍被 `file_exists` 预检挡住（`qlmc: 找不到 …` + rc=2，**与改前逐字相同**）；只有权限/IO 错误才看得到差别（rc 2→1） |

## 五、一个被纠正的事实

> 方案 §3 说 `_lower_builtin` 是 416 帧 —— **实际只占 63 格**（v5.9 已降到 63）。
> **`_emit_ir` 才是 416**（v5.16/v5.17 已降到 384）。

## 六、边界（如实）

- **"去 Wine" ≠ "去 Python"**：stage-0 仍是引导种子，不在运行时链。
- **首阶段仍要 Wine 一次**（因为 stage-0 无法直出 qlmc）。
- **未做**：`docs/versions/` 版本号（本版由主线统一升）、方案 §3.2 的 A'（保 I/O 诊断字节）、push（分支只在本地）。

## 七、意义

**这是 Android/A64 路线的硬前置解锁。**

`docs/handoff/P4-A64-EMISSION-PLAN.md` 说得很明确：

> **「qlmc 能产 A64 产物」≠「qlmc 自身是 A64 二进制」** ——
> 前者是 P4 产品能力，后者是 A64-4 验收；**而这两件中间夹着"qlmc 能编 ELF"这一层，之前不存在。**

**现在这层存在了。**
