# v4.254 — `file_size` 的三处缺陷 + `fs_mkdir` 的 PE 幂等分叉 + s51 从未注册

- 日期：2026-12-11
- 任务：**第二阶段性能基线**的顺带排查中发现；属**第一阶段「统一核心」**残留。
- 影响面：`tools/stage0/qlm_native.py`（`file_size` POSIX 分支、`fs_mkdir`
  Windows 分支）、`bootstrap/qlmc/qlmc.qma`（新增 `_bi_file_size_elf`）、
  `tests/selfhost/s51_fs.qma`、`tests/qlmc_test.py`、`tests/run_native_tests.sh`、
  `docs/02-language.md` §7.4。

## 怎么发现的

做基线时随手写了一个 `file_size` 的探针，发现对**不存在的路径**返回
`4200330`（一个看着像指针的值）。继续挖下去，一次挖出三个互相独立的问题。

### 缺陷一：qlmc 的 `file_size` 在 ELF 上**根本编不出**

症状不是"值不对"，是编译期直接失败：

```
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 16 = CreateFileA）
```

`_bi_file_size` 无条件发 `OP_CALLIAT I_CREATEFILE`，撞上 v4.236 的门禁。
**stage-0 一直有 POSIX 分支**（`openat`+`lseek`+`close`），只有 qlmc 漏了。
这正是 §4.2b 那条纪律（"新增内建必须同时加 ELF 夹具"）要防的形态。

### 缺陷二：stage-0 `file_size` 的失败路径返回**未初始化栈槽**

POSIX 分支原实现：

```
l_ok:  cur = new_v(); lseek(cur, fd, 0, SEEK_END); close(fd)
l_end: return cur          ← 失败路径直接跳到这里
```

`cur` 建在成功路径**里**。openat 失败时跳 `l_end` 返回的是没写过的栈槽。
实测同一程序两次调用 `file_size` 一个不存在的路径，分别得到 **0** 和
**4198808** —— 两个都不是文档承诺的 `-1`，而且**每次都不同**，看着像随机数。

同时判据也错：`cmpset "g"`（`fd > 0`）把 **fd == 0** 当成失败。描述符 0
被关掉时 `openat` 可以返回 0，那是合法的。

### 缺陷三：stage-0 的 Windows `fs_mkdir` **从来没实现幂等**

文档 §7.4 写「mkdir 幂等：已存在也返回 0」，qlmc 的 PE 侧也做到了
（`CreateDirectoryA` 失败后用 `GetFileAttributesA` 兜底）。只有 stage-0 的
Windows 分支停留在 v1.16 的「非 0 才算成功」—— **已存在的目录返回 -1**。

这条是 `qlmc_test` 用 PE 产物对拍时**当场翻红**的：
`stage0=-1 -1` vs `qlmc=0 0`。POSIX 侧两侧都正确，所以 elf_diff 一直是绿的。

### 根因：`s51_fs` 从 v4.233 起**从未注册进 `CASES`**

三个缺陷能同时活过一个版本，原因只有一个：**夹具没进门禁**。

`elf_diff.py` 的用例表是从 `tests/qlmc_test.py` 的 `CASES` 正则抓的。
`s51_fs.qma` 从 v4.233 就存在，却一直没写进 `CASES` ——
于是既不在 PE 对拍里，也不在 ELF 差分里，**全门禁零覆盖**。

夹具本身还有第二个问题：**不可重入**。它开了 `/tmp/qlm_s51_dir` 却从不删，
第二次运行（或 qlmc_test 里 stage-0 / qlmc 连着跑）就撞上残留，
`fs_mkdir` 首次即返回 -1 —— 看起来像编译器分叉，实际是夹具脏状态。

## 修法

| 缺陷 | 修法 |
|---|---|
| qlmc ELF 无分支 | 新增 `_bi_file_size_elf`：`openat` + `lseek(SEEK_END)` + `close`。返回值变量在**分支前**建好，失败显式写 `-1`；判据 `fd >= 0` |
| stage-0 返回未初始化槽 | `cur` 提到分支前；失败路径 `mov cur, -1`；判据改 `jcc "l" fd, 0`（`fd < 0` 才算失败），且 **lseek/close 只在有效 fd 上发** |
| stage-0 PE mkdir 非幂等 | `CreateDirectoryA` 非 0 → 成功；否则 `GetFileAttributesA != INVALID` → 也算成功；只有真失败才 -1（照抄 qlmc） |
| 夹具未注册 | `CASES` 加 `("fs_builtins", "tests/selfhost/s51_fs.qma")`，自动进 elf_diff + qlmc_test |
| 夹具不可重入 | 开头 `fs_remove` 清掉自己用的全部路径，结尾删目录 |
| 无覆盖 | 夹具加第 10 组：`file_size` 的 10 / -1 / 0 / -1 四行（含空文件与删后查询） |

判据取**失败必须恰好 -1**，不是"负数就行" —— 未初始化栈槽的垃圾值也可能是负数。

## 验证

三个后端口径一致（`s51_fs` 第 10 组四行全同）：

```
stage-0 native: 10 -1 0 -1
qlmc ELF      : 10 -1 0 -1
stage-0 PE    : 10 -1 0 -1   （wine）
qlmc PE       : 10 -1 0 -1   （wine）
```

`fs_mkdir` 幂等在三端口径一致（`0 0`），夹具连跑 3 次 md5 相同。

| 项 | 结果 |
|---|---|
| `check_docs.py` | **PASS** |
| `bootstrap_test.py --strict` 不动点 stage-2 == stage-3 | **PASS** |
| stage-2 与 stage-1 产物一致 | **61/61 组**（1 组按平台跳过） |
| `qlmc_test.py` | **PASS=150 FAIL=0**（+2：新增 fs_builtins 及其 PE 对拍） |
| `elf_diff.py` | **PASS=70 SKIP=2 FAIL=1**（+1 case；残余 s22 为既有） |
| 覆盖率 | **70/70** |
| `test_corelib.sh` | **34/0** |
| `run_native_tests.sh` | **165/0** |

**残余 FAIL=1 仍是 `s22_f64print`**（既有，与本次无关）。

## 教训

**"新增内建必须同时加 ELF 夹具"这条纪律，还缺一半：夹具必须真的注册。**
写了夹具但没进 `CASES`，等于没写 —— 而且比没写更坏，因为它制造了
"这个内建已经覆盖了"的错觉。`elf_diff.py` 从 `CASES` 抓用例这件事本身
是对的（单一来源），但**没有任何东西检查 `tests/selfhost/*.qma` 是否都注册了**。
这条值得单独加一个门禁（见 `07-gaps.md` §7.53）。
