# v4.233 — 统一核心（第二步）：Linux 文件系统内建 + 修掉 stage-0 的三个既有 bug

- 日期：2026-12-08
- 任务：**第一阶段「统一核心」** 继续 —— 让 `write_text` / `fs_mkdir` /
  `fs_remove` / `file_exists` 在 Linux 上可用，并把两个编译器的语义对齐。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  `tests/selfhost/s51_fs.qma`（新）、`tests/run_native_tests.sh`。

## 一句话结果

**这四个内建以前只有 PE 实现（走 Win32），Linux 上编译出来的程序一调就
SIGSEGV。** 现在两侧都能用，且 stage-0 与 qlmc 的输出**逐字节一致**。
顺带修出 stage-0 的 **3 个既有 bug** —— 它们以前从没被触发，因为 Linux
上没有任何夹具覆盖这几个内建。

## qlmc 侧：`write_text` / `fs_mkdir` / `fs_remove` 的 ELF 实现

| 内建 | ELF 实现（裸 syscall） | 语义 |
|---|---|---|
| `write_text(p, c)` | `openat(O_WRONLY\|O_CREAT\|O_TRUNC, 0644)` + `write` + `close` | 返回写入**字节数**，失败 fail-fast |
| `fs_mkdir(p)` | `mkdir(p, 0755)` | 0 成功 / -1 失败；**已存在也算成功**（幂等） |
| `fs_remove(p)` | `unlink(p)` | 0 成功 / -1 失败 |
| `file_exists(p)` | `access(p, F_OK)` | **布尔**（0 / 1） |

PE 侧：`write_text` 走 `CreateFileA` / `WriteFile` / `CloseHandle`。
`fs_mkdir` / `fs_remove` 的 PE 侧本版**明确 fail-fast**（见"边界"）。

## 五个踩过的坑（全都写进了代码注释）

1. **`syscall` 必须保护临时池 R8–R11**。它们是 vreg 的落脚点；`write_text`
   里 `cv0`（要写的 str）被分配到 r9，`openat` 把 r9 当第 6 个参数写进去，
   syscall 之后 r9 不再是 `cv0` → `OP_LEN` 读 `[r9-8]` 读到垃圾 → SIGSEGV。
   修法：syscall 前后 `push/pop r8..r11`。
2. **返回值的搬运顺序**。先 `_store_rax` 再 `pop` 会把刚写进去的结果覆盖成
   syscall 前的旧值 —— 症状是"syscall 恒返回 0"。必须先 `mov rdx, rax`，
   pop 完再回存。
3. **`openat` 的参数顺序是 `(dirfd, path, flags, mode)`**，不是
   `(path, dirfd, ...)`。写反的症状是恒返回 `-ENOENT`。
4. **实参要先全部算成独立 vreg 再调用**。`_elf_syscall(fc, 257, pv0,
   _const_v(...), ...)` 会让 `_const_v` 的求值夹在 `pv0` 与它的 `_to_reg`
   之间，把路径指针挤掉。
5. **`_lower_builtin` 的帧贴着 416 上限**。加一行 `let pv = ...` 就编不过
   自己（"需要 417 个槽"）。四个 fs 内建统一走 `_lower_fs_builtin` 分派。

## stage-0 侧：修掉 3 个既有 bug

这三个 bug **以前从未被触发**，因为 Linux 上没有夹具覆盖这些内建：

| # | bug | 症状 |
|---|---|---|
| 1 | `fs_mkdir` / `fs_remove` 的 POSIX 分支直接用 `d`，而 `d` 只在 Windows 分支里 `new_v()` 过 | `UnboundLocalError: cannot access local variable 'd'` |
| 2 | `file_exists` 同上 | 同一个异常 |
| 3 | **`access` 的参数顺序错**：传成 `(-100, path, 0, ...)`，而 `access(2)` 是 `access(pathname, mode)` 两参数 | 内核拿 `-100` 当路径指针 → 恒返回 `-EFAULT` → **`file_exists` 永远返回 0** |

## 语义对齐：`fs_mkdir` 幂等

`docs/02-language.md` §7.4 写的是「`fs_mkdir(path)` / `fs_remove(path)`
目录/文件操作（**mkdir 幂等**）」。qlmc 侧按这个约定实现（`-EEXIST` 也算成功），
但 stage-0 原来是"非 0 一律 -1"，于是**重复建目录被判失败**。

已把 stage-0 对齐：`0` 成功、`-EEXIST(-17)` 也算成功、其它负数 → -1。
理由：安装器/服务启动时反复 `fs_mkdir` 是常态，把"已存在"当失败会逼调用方
写成"先 `file_exists` 再建"—— 那两个 syscall 之间就是 TOCTOU 窗口。

## 验证

| 项 | 结果 |
|---|---|
| `tests/selfhost/s51_fs.qma`（新夹具，9 组断言） | **stage-0 与 qlmc 输出逐字节一致** |
| 覆盖场景 | mkdir 幂等 / write 返回字节数 / 覆盖写 / exists 真与假 / remove 首次与重复 |
| `tests/bootstrap_test.py --strict` | **不动点 PASS**（868352 B，44/44 组，2 组按平台跳过） |
| `tests/qlmc_test.py` | **PASS=142 FAIL=0** |
| `tests/run_native_tests.sh` | 新增 fs 段，判据是**逐行比对** |

## 边界

- **`read_text` 的 ELF 侧未实现，且是显式 fail-fast**。
  它需要"不定长缓冲"，而 qlmc 的 **vec 全部在 AST 层展开** —— IR 里没有
  `vec_new`/`vec_push` 这类 opcode（91 个 `OP_` 常量里与 vec 相关的只有
  `OP_JCMPVLEN`）。两条可行路都不该仓促选：
  ① 两趟 `read`（先量长度再重读）—— 对管道/`/dev/stdin` 不成立；
  ② 让 IR 认识 vec —— 那是「第二阶段：编译器架构」的活。
  下一版要么做成①并写明"不支持管道"，要么先补 vec 的 IR。
- **`fs_mkdir` / `fs_remove` 的 PE 侧未接**。它们需要新占两个 IAT 槽
  （`CreateDirectoryA` / `DeleteFileA`），而那会让 ws2_32 整组再后移一次 ——
  与 `write_text` 这次已经后移过一次叠加，风险太高。本版先把 Linux 侧做完整
  （那是当前的主战场），PE 侧留明确诊断而不是静默返回 0。
- `fs_remove` 只删文件（`unlink`）；删目录需要 `rmdir`，未做。