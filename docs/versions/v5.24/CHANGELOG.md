# v5.24 — 清单第二批 11 项 + **A-ports 全景实测**（60/74 可编，11 个 PRE-A 仍未解锁）

- 日期：2026-12-14

## 一、11 项完成

### E-gate（3 项，都加了 `--self-test`）

| 项 | 内容 |
|---|---|
| **E12** `lexdiff.py` | 判定抽成纯函数 `judge_tokens()`，7 条伪造（同 KIND 异文/行号/多行/少行/符号宽度/空 dump）；**修掉旧 zip 只比共同前缀的洞**。真基线 PASS=**479**/0，**只需 stage-0** |
| **E13** `parsediff.py` | `judge_decls()` + 8 条伪造（含 **struct 字段重排、声明换序** —— 条数/集合都不变但必须红）。真基线 PASS=**376**/0 |
| **E15** `emitdiff.py` | `check_elf`/`check_pe` 改吃 bytes，抽 `judge_determinism()` + **14 条**伪造产物（哈希不同/ELF 魔数/ELF32/入口 0/越界/PE MZ/签名/Machine/PE32+/kernel32/CRT）。真基线 PASS=10 |

### B-diff（8 项，全部注册进 `CASES` = 有回归保护）

`array_bounds`（越界 rc=1，两侧同文诊断）/ `dbg` / `dbg2` / `divmod`（498 字节）/ `map_bounds`（缺键 fail-fast）/ `str_bounds`（rc=1）/ `s_lcg_branch_sound` / `s_tail_ret0`

四格（stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF）stdout+rc **全一致**。

**CASES 140 → 148**，`qlmc_test` **PASS=399 FAIL=0**，`elf_diff` 新增 8 条全 PASS。

## 二、4 项判 ❌（原因已写进状态列）

| 项 | 原因 |
|---|---|
| **A11** `std/f64.qma` | `--target elf -lib` **编译期硬失败** —— ELF 无运行时 `strtod`，3 类 f64 字面量（>2^53 / 正指数 5^r 溢出 / 指数 >400）**算不出 IEEE 位模式**（`07-gaps §4.6b`）；PE 侧可编（19456 B） |
| **A27** `std/math.qma` | 同 A11 根因；PE 可编（24576 B） |
| **A39** `std/net/udp6.qma` | `udp_*6` **没有 ELF 后端**（v4.322 只补 IPv4 UDP），编译期明确拒绝；**清单把它标"直接"是误判** |
| **E16** `bodydiff.py` | 判据依赖 `build/_qp.qex`，**仓库无生成脚本**（`gen_status_doc:L269` 已登记为"唯一来源不明的数字"）；用 stage-0 现编替代后**真基线恒红**（dump 分叉 2458 / SKIP 不同步 82），且它是"诊断项（非门禁）"、未进 CI —— **无法区分 parser 漂移还是比较口径错**，按规矩不硬做 |

> **E16 的处置特别值得记**：它没有硬凑一个"能过"的判据，而是指出**判据的对象本身不可复现**。
> 这和前面 `D01`（"主树二进制陈旧不能作判据"）是同一类诚实。

## 三、🔴 额外发现（比这 11 项更有价值）

### ① A-ports 全景实测：**74 个模块，60 可编 / 14 失败**

**失败的 11 个 PRE-A（`@ffi` 闭包：fs / http / httpc_net / kv / logfile / net.reactor / park / rand_cs / sse / tls_net / ws）全部仍然编不过** ——

> **PRE-A 没被 v5.12+ 的 ELF 改动解除。**

另 3 个是 A11/A27/A39 的清单误判。

**建议（关键）**：剩下 60 个可编项**用一个"std ELF lib 覆盖门禁"一次收口**，**而不是逐条标 ✅**。

理由：**逐条标 = 60 个没有回归保护、SHA 来源也只能指文档提交的绿格**。
一条门禁能覆盖 60 个，且以后任何回归都会红。

### ② `backlog_status.py --self-test` 被它自己的改动踩红（已修）

> 自测用"第一条 B 行"当锚点，B001 做成 ✅ 后锚点自带 SHA，"✅ 无 commit"伪造就抓不到了（7/8）。
> 改为**锚点优先挑 ⬜ 行** + 伪造时同时抹掉证据里的 SHA。

**CI 会跑这条，必须修。** 已修（`643d09c`）。

### ③ 3 条 B 项真红（未标 ✅，留给后续）

| 项 | 现象 |
|---|---|
| **B009** `log_streams.qma` | 输出带 **ISO 时间戳**，四格逐字节差分**必然假红** ⇒ 需给 `diff_sweep` 加时间戳归一化 |
| **B015** `selftest.qma` | 用了 SPEC §8 的 `test "..." {}` 顶层块，qlmc 报 `line 15: 顶层期望 fn / const / struct` |
| **B016** `slice_bounds.qma` | qlmc **缺 `slice_of` 内建**（stage-0 有） |

### ④ `backlog_gen.py --check` 在 master 本来就是红的
（C-builtin 实测 **108** vs 声明 **106**，本批未触碰，不是本批引入）

## 四、门禁结果（全过）

| 判据 | 结果 |
|---|---|
| `backlog_status.py` | **PASS**（404 行，META done 16→**27** 与实际一致） |
| `backlog_status.py --self-test` | **PASS 8/8**（修好后） |
| `check_cases --strict --max-gap 205` | **RATCHET PASS 197≤205**（注册 8 条后从 205 **降到 197**） |
| `check_cases --self-test` | **PASS 51/51** |
| `qlmc_test` | **PASS=399 FAIL=0** |
| `lexdiff` / `parsediff` / `emitdiff` 自测 | **7/7 · 8/8 · 14/14**；真基线 **479/0 · 376/0 · 10/0** |
| 其余文本门禁 | 全 PASS |

**用的编译器**：主树 `build/qlmc.exe` 是 **v4.260 陈旧二进制，没用**；拷了 v5.20 PE 产物
（sha256 `be587638…`）当工具 —— v5.22 已用 556 组 A/B 证明 x86 产物逐字节不变。

## 五、进度

清单 404 项：**done 27**（本批 +11）。
`check_cases` 缺口 **205 → 197**（真实差分从 134/339 提升）。

## 六、下一步（按本次发现的优先级）

1. **`std ELF lib 覆盖门禁`** —— 一条门禁收口 60 个 A-ports 项，而不是标 60 个 ✅
2. **`diff_sweep` 加时间戳归一化** —— 否则 B009 这类夹具永远假红
3. **B015/B016 的真缺陷**（`test "..."` 顶层块、`slice_of` 内建）
4. **`backlog_gen.py --check` 的 C-builtin 108 vs 106**（历史红）
