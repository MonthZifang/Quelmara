# v5.51 — 清单第八批 12 项 + 棘轮 **138 → 125** + **E10 转绿**

- 日期：2026-12-14

## 一、12 项 B-diff 注册（四格全过才注册）

`t106_weblib` / `t107_staticfile` / `t109_cookie` / `t110_session` / `t111_multipart` /
`t112_httpdate` / `t113_csv` / `t114_path` / `t115_uuid` / `t158_chunk` / `t42_crypto` / `t99_regex`

| 判据 | 结果 |
|---|---|
| **全量 `elf_diff`** | **PASS=220 SKIP=4 KNOWN-RED=1 FAIL=0（225/225，rc=0）** |

## 二、棘轮 **138 → 137 → 125**

| 步骤 | 棘轮 |
|---|---|
| 起点 | 138 |
| 注册 `t62_pool_log` 后 | **137** |
| 再注册 12 条后 | **125**（实测 `--max-gap 125` rc=0、**124 rc=1**）|

**`check_cases --self-test` 51/51。**

## 三、🎯 **E10 转绿 —— v5.40 修 `pub` 的实证回报**

> **E10 本批转 ✅** —— v5.40（`0dc468d`）已修 `sse_demo` 的 `on_sub` 误报，
> 用 v5.49 血统 stage2 实测 **`parallel_j4_gate --runs 60 --target win` 60/60 PASS**。

**这是 v5.40 那次修复的直接验证**：

| v5.40 之前 | v5.40 之后 |
|---|---|
| `examples/sse_demo.qma` 编不过（qlmc rc=2） | **rc=0** |
| **`parallel_j4_gate` 连 `-j1` 参考产物都出不来** | **60/60 PASS** |
| **`-j1` vs `-j4` 一致性完全没人验** | **恢复验证** |

**⇒ v5.40 修的不只是一个误报，而是恢复了一条核心门禁。**

**而 E10 这条在 v5.42/v5.48 两批都被判 ❌** —— 现在终于实证转绿。

## 四、`t62_pool_log`（Part 1，v5.46 解锁）

> `diff_sweep` 四格 PE OK / ELF OK / 横向 same；
> **`elf_diff` 直跑 10 次 = 10/10 PASS（9 次 `ts_same` + 1 次 `same`，`diff`=0）**
> `qlmc_test` 三项判据（stdout `ts_same` / stderr `same` / rc 0-0，**145 字节**）也实测通过。

**已注册（`fc14281`）；B160 ✅。**

## 五、判 ❌ 2 条

| 项 | 原因 |
|---|---|
| **B008 `kv_fixture`** | 需 `<db路径> <模式>` **两个 argv**、多进程 `std/kv` 场景，`diff_sweep`/`qlmc_test` **不传参**；ELF 侧 `std/kv` 走 `CreateFileA @ffi`，**两侧都编不出** ⇒ 无有效差分 |
| **E16** `bodydiff` | 维持 ❌（`_qp.qex` 无来源、真基线恒红，未变） |

## 六、验收

| 判据 | 结果 |
|---|---|
| `backlog_status` | **PASS**（404 行；**META done=104**，B 类 **83**，E 类 **15**）|
| `check_cases --strict --max-gap 125` | **RATCHET PASS** |
| `check_cases --self-test` | 51/51 |
| `elf_diff` 全量 | **225/225，FAIL=0** |
| **文本门禁 13/13** | 全 rc=0 |

**编译器**：v5.49 产物（`wt-b055/build/harness/qlmc.exe`，源 `e861096`），**不是主树陈旧的 v4.260**。

## 七、进度

| 项 | 值 |
|---|---|
| 清单 done | **91 → 104 / 404** |
| `check_cases` 缺口 | **138 → 125** |
| **真实差分** | **220/345 ≈ 63.8%**（v5.15 是 39.5%）|
| `elf_diff` | **225/225 PASS** |

## 八、下一批已有 12 条备好（它没越界做）

`t161_p384chain` / `t48_aes` / `t180_qlmc_builtins` / `t122_syncport` / `t179_arg_types` /
`t200_qlmc_args` / `t66_tls13` / `t68_x509` / `t69_tls_client` / `t79_sse` / `win_assert` / `win_utf8`

**四格已实测全 OK** —— 下一批直接注册即可。

> **它把"已探明可注册但按上限留批"的 12 条列清楚了** ——
> **下一个人不用重新探测，直接登记。**
