# v4.257 — 修 v4.256 引入的槽位回归 + `fs_mkdir` 的失败路径在 PE 上返回 0

- 日期：2026-12-12
- 任务：**第一阶段「统一核心」** + 一次**回归修复**。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_bi_substr` 重写为零额外槽位版、
  `_bi_fs_mkdir` 的 PE 分支 + 一处过期注释）、`tests/qlmc_test.py`、
  `tests/selfhost/s68_fs_mkdir_fail.qma`（新夹具）。

这一版有两块，**第一块是给上一版擦屁股**。

## 一、v4.256 的 `substr` 检查把 3 个 std 模块顶过帧槽上限

**症状**：v4.256 推送后 CI 红 —— `qlmc_coverage` **67/70 < 基线 70**。

```
FAIL std/httpc_net.qma
FAIL std/tls_client.qma
FAIL std/tls_net.qma
  可用 --slot-limit N 或 Quelmara.toml [build] slot_limit 放宽（上限 512）
  槽（已用 415，本次要 22）      → 415 + 22 = 437 > SLOT_TEMP(416)
```

**根因：槽位是"按 vreg 逐个分配、不复用"的。** v4.256 的 `_bi_substr`
给每个 `substr` 调用点新增了 **6 个 vreg**（3 个 `_pin` + `zero` + `end` + `slen`）：

| 新增 vreg | 为什么 | 怎么消掉 |
|---|---|---|
| `_pin(sv/lo/n)` ×3 | 怕表达式结果被后续发射破坏 | 原实现本来就不 pin，也不需要 —— 去掉 |
| `zero` | 两条负数比较要一个 0 | 复用末尾 NUL 用的那个 `z`（**提前建**） |
| `slen` | `lo+n > len` 要先 `OP_LEN` 取出长度 | 换成 `OP_JCMPSTR`（直接比 `[sv-8]`） |
| `end` | `lo + n` 的暂存 | 借用 `sz`（本来就要建，检查完**复用**成分配尺寸） |

而 `std/tls_net` / `std/tls_client` / `std/httpc_net` 各有**多处** `substr`
调用 —— 每处 +6 槽，累计 +24，正好把已经贴着上限的函数顶过去。

**修法：重写成"零额外槽位"版** —— 新增 vreg 数从 6 降到 **0**
（`_bi_substr` 现在的 `_vnew` 个数与改动前的内联版本**完全相同**，都是 9）。

### 教训：改 IR 生成的代码，必须量"槽位增量"，不能只量"能编过"

`_lower_builtin` / `_ir_emit` 这类函数的帧上限是常识，但**被生成的代码本身**
也有帧上限（`SLOT_TEMP(416)`），而槽位**不复用**。所以：

> **给任何内建加逻辑，都要先问"每个调用点多占几个槽"，再乘以"最密的
> 调用者有多少处调用"** —— 不是问"编译器自己会不会超帧"。

这条以前没写下来过。CI 里唯一能抓到它的是 `qlmc_coverage`（70/70 基线），
**本地跑不动全量时，最起码要拿有多个 `substr`/同类内建调用的 std 模块
（`tls_net` / `tls_client` / `httpc_net`）单独试编一遍。**

## 二、`fs_mkdir` 的失败路径在 PE 上返回 0 而不是 -1

`fs_mkdir` 的**真失败**分支（父目录不存在 / 父路径是文件 / 空路径）在
**qlmc 的 PE 后端**上返回 **0**（成功），其余三格返回 **-1**：

```
改前（qlmc PE）: 0  0  0
其余三格      : -1 -1 -1
```

**根因**：`GetFileAttributesA` 返回的是 **DWORD**（失败 =
`INVALID_FILE_ATTRIBUTES` = `0xFFFFFFFF`）。Win64 下 32 位返回值只写
`EAX`，**高 32 位不保证符号扩展** —— 失败值落在 `RAX` 里是
`0x00000000FFFFFFFF`。`_bi_fs_mkdir` 直接拿它和 64 位 `-1` 比：

```
cmp rax, 0xffffffffffffffff     ; 0x00000000FFFFFFFF != -1，永远不等
```

于是"查不到"被当成"已存在"，走了"幂等成功"那条分支返回 0。

**同一个文件里 `file_exists` 早就用"掩到 32 位再比"修过这个坑**
（`qlmc.qma:20244` 附近有注释），`fs_mkdir` 漏了。

## 为什么此前没被发现

`s51_fs`（v4.233 起）里 `fs_mkdir` 的两条断言**全是成功 / 幂等**
（`0 0`）—— 真失败这条路径从 v4.233 起一直是**零覆盖**。

又一个"夹具存在但只覆盖 happy path"。v4.256 刚立的 `check_cases.py`
管的是"夹具有没有注册"，管不到"夹具里覆盖了哪几条路径"—— 后者只能靠
写夹具时自觉。**失败路径的断言要单独列出来审视**，这是本版得到的教训。

## 修法

```
mask  = 0xFFFFFFFF
am    = GetFileAttributesA(...) & mask
if am == mask -> 真失败（返 -1）
```

`+2 vreg / +3 IR`，与 `file_exists` 的 PE 分支同款写法。

顺带改掉 `qlmc.qma:23364` 的过期注释：`fs_mkdir` / `fs_remove` 的 PE 列
还写着「（未接）」，实际 **v4.250 就已接入**
（`CreateDirectoryA` + `GetFileAttributesA` / `DeleteFileA`，
`I_CREATEDIR=34` / `I_DELETEFILE=35`）。

> 由此一并确认：**`fs_mkdir`/`fs_remove` 的 PE 侧不需要新 IAT 槽位**，
> 那条"要占两个槽、会让 `ws2_32` 整组后移"的旧结论已经过期。
> IAT 表在本版**一个字都没动**（`I_USER=36`、名字表 36 项、`I_WSA_N=15`
> 全部保持原样）。

## 夹具

`s68_fs_mkdir_fail.qma`，覆盖**三种**真失败（父目录不存在 / 父路径是文件 /
空路径）+ happy path + IAT 组边界金丝雀。

三种**测不到**的已在夹具注释里逐条写明原因：非法字符
（Linux 合法 / Windows 拒绝）、超长路径（`MAX_PATH` 260 vs `PATH_MAX` 4096）、
权限不足（容器里是 root，不会失败）。

可重入：所有路径都在 `build/qlm_s68_*` 下，连续 6 次运行输出**唯一 1 种**。

## 验证

```
改前（基线 84520bd7…）              改后（fbf65f7b…）
s0_pe    -1 -1 -1 0 0 0 1 0 0 -1    -1 -1 -1 0 0 0 1 0 0 -1
qlmc_pe   0  0  0 0 0 0 1 0 0 -1    -1 -1 -1 0 0 0 1 0 0 -1   ← 修复点
s0_elf   -1 -1 -1 0 0 0 1 0 0 -1    -1 -1 -1 0 0 0 1 0 0 -1
qlmc_elf -1 -1 -1 0 0 0 1 0 0 -1    -1 -1 -1 0 0 0 1 0 0 -1
PE 格: DIVERGE → IDENTICAL
```

| 项 | 结果 |
|---|---|
| `s68` 四格 | **四格全同**（PE 格 DIVERGE → IDENTICAL） |
| `s51_fs` 回归 | 四格 md5 全 `e3d1853b…`，20 行**零回归** |
| `s68` 可重入 | 6 次运行输出唯一 1 种 |
| `tests/selfhost/*.qma` 全量 PE 编译 | 失败集合与基线**完全一致**（只有 `s50_syscall` 按设计被拒） |
| `qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=152 FAIL=0** |

## 留给后续版本

1. **`_sext32()` 用 `OP_SHR` 而非 `OP_SAR`**（`qlmc.qma:22078`，注释写的是
   sar，代码发的是逻辑右移）→ 不做符号扩展。它只被 `tcp_connect` 的失败判定
   用：实测 `tcp_connect("127.0.0.1", 1)`（无监听）在 qlmc PE 上**返回
   fd=80 并继续跑、rc=0**，而 stage-0 是 `rc=1` + fail-fast。
   **同一个病根，但会改变可观察行为，需单独一版 + 自己的夹具。**
2. **C1–C7 IAT 判据**：现有 `check_iat_names` 实测漏检"仅交换两项名字"与
   "`iat.set` 偏移 +136→+144"两类（变异体 m2/m3 都 PASS）。新判据原型
   `build/design-iat/iat_map.py` 对 5/5 变异全抓、HEAD 上 PASS，留给
   `irdump_test.py` 下一版。

## 教训

**"夹具存在" ≠ "夹具覆盖了该覆盖的路径"。** v4.256 的新门禁只能证明
每个夹具被某个门禁引用；`s51_fs` 引用了、跑着、绿着，但 `fs_mkdir` 的
失败分支一行都没测。

写夹具时应当把**路径**列一遍（成功 / 幂等 / 各类失败），而不是只写
"主要功能"。本版 `s68` 的三种真失败是照着这个原则重新列的。
