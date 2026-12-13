# v4.294 — 网络批：零窗口发送超时（t167）修好 + t192/t193 复核定性

- 日期：2026-12-13
- 版本：v4.294
- 任务：`t167_sendtimeout`（`SO_SNDTIMEO` 对零窗口阻塞 send 不生效）+
  `t192_qlmc_udp_send` / `t193_qlmc_udp6_send`（v4.284 `cases_cover` 报的分叉）复核。
- 影响面：`bootstrap/qlmc/qlmc.qma`（IAT 扩槽 + `_bi_tcp_send_n_to` 重写）、
  `tests/qlmc_test.py`（CASES 注册 t167）、本 CHANGELOG。

## 一、t167：根因与修法

### 缺陷（改前必红）

`tcp_send_n_to` 的旧实现是 `setsockopt(SO_SNDTIMEO, ms)` + `tcp_send_n`。
**Win32 的 `SO_SNDTIMEO` 对"对端窗口关死之后阻塞中的 send"完全不生效**
（设 5 s 也照样挂 40 s+）——t167 的注释与 stage-0 的 `__tcp_send_n_to`
都记着这条，但 qlmc 之前只实现成了 setsockopt。

最小复现（比原夹具小：listen + 只连不读的 deaf + accept，然后循环
`send_all_to(c, 1MB, 300)`）：

| 侧 | 结果 |
|---|---|
| stage-0（select-then-send） | `short at i=2 w2=0 … el=301 → send timeout ok`，3.1 s ✓ |
| **qlmc（改前）** | **0.44 s 静默退出 rc=8、无任何输出**（`t167` 原夹具同样 rc=8 空输出） |

### 修法：与 stage-0 同算法的 select-then-send

`_bi_tcp_send_n_to` 重写为：

```
total = 0
loop:
    fd_set = { count=1, fd }                       # 544 B 工作区：[0]=count [1]=fd
    timeval{ sec = ms/1000, usec = (ms%1000)*1000 } # Win：两个 4 字节 long，拼进一个 8 字节字
    tptr   = (ms > 0) ? &timeval : NULL             # ms<=0 = 不限时
    sel = select(0, NULL, &wset, NULL, tptr)
    if sel <= 0:            return total            # 超时/错误：**非致命**
    rs  = send(fd, ptr+total, n-total, 0)
    rs  = (int32)rs                                 # 符号扩展
    if rs <= 0:             return total            # 对端关闭/错误：同样非致命
    total += rs
    if total >= n:          return total
```

口径与 `tcp_connect` 的 fail-fast 三出口**不同类**（t167 这条路径 stage-0
也不 fail-fast）：**超时不是致命错误**，返回 0..n 的已发字节数，调用方靠长度
判断；**不新增退出码**（v4.262 已把 11/12/13 统一成 1）。

### 新增 `select` IAT 槽（第二次动 IAT 表）

`select`、`ioctlsocket` 原本都不在 qlmc IAT 表里（两者都要新增一个导入，成本相同）。
选 `select` 是因为**语义/时序与 stage-0 一致**（不需要 FIONBIO 那种"临时改非阻塞
再复原"的副作用）。追加方式严格照 v4.264 的规矩：

- `I_SELECT = 37`（**追加在内置槽表最末**），`I_USER` 37→38，
  `IAT_NAME_N` 37→38，`_iat_names_str` 末尾追加 `,select`；
- `_reg_ws2` 末尾 push `select`（ws2_32 组第 16 项，**组内下标 15 = `I_WSA_N`**）；
- `build_rdata` 里**单独一行** `iat.set(I_SELECT, iatb.get(3) + I_WSA_N * 8)`，
  既有的 `while wi < I_WSA_N` 槽位循环与 19..33 一个字节都不动。

## 二、IAT 扩槽逐槽位自检（v4.264 口径，五条全过）

| # | 判据 | 证据/结果 |
|---|---|---|
| 1 | kernel32 pos0..18 / ws2 19..33 的符号、逻辑槽号、组内偏移**逐项未变** | 源码 diff **只新增**一行 `iat.set(I_SELECT, …)`（无既有 `iat.set` 改动）；同一中性夹具（s5_enum）新旧产物导入表：kernel32 IAT 基址 8464（20 行）、user32 8648（1 行）、msvcrt 8680（1 行）**完全相同**；ws2 组 15 行 → 16 行，**行内容 0..14 顺序不变**（WSAStartup…connect），select 追加为组内第 16 行（下标 15） |
| 2 | 新产物 **IAT 初值 == ILT 项**（hint/name 自洽） | 38/38 项逐一比对（`iat_init & 0x7fffffff == ilt_entry & 0x7fffffff`）**全部 OK**，无 0/错位 |
| 3 | `_iat_names_str` 旧表是新表的**严格前缀** | 是；`old + ","` 后新增部分 = `,select`（脚本核对） |
| 4 | **调用目标 RVA 反查**：`select` 调用点目标 = ws2 基址 + **15*8**；无别的调用点错位 | 新产物 ws2 IAT 基址 = `0x5280`；`select` 调用点目标 `0x52f8 = 0x5280 + 120` ✓；`send` 调用点 `0x52a8 = base + 5*8`（ws2 组第 6 行）✓；**全产物 86 个 CALL 全部解析到已知导入符号，没有一个 `?addr`**；旧/新产物调用符号序列逐项相同，差异仅为 send 路径 `setsockopt` → `select`（本版预期） |
| 5 | `I_USER` 37→38 后用户 `@ffi` 槽号仍可解析 | 夹具 `@ffi("kernel32.dll","GetTickCount")`：kernel32 组 21 行，用户符号落在**第 21 行 = 逻辑槽 38**，编译运行输出 `tick_ok=true` ✓ |

> ws2_32 组的 IAT **基址**从旧产物 8824 → 新产物 8832（+8）：这是该组
> **ILT 多一行**（16 行 vs 15 行，ILT 在 IAT 之前）导致的组内整体平移，
> **组内相对偏移（0..15 × 8）不变**。代码里所有 ws2 引用的 RIP 位移因此
> 统一 +8 —— 属于预期，不是错位。

## 三、544 B/次工作区泄漏：与 v4.282 的 `now_ns` **性质不同**

`select` 需要 544 B 的 `fd_set` + `timeval` 工作区（`alloc(544)`，bump
分配器不回收）。**这与 v4.282 修的 `now_ns` 不是同一类问题**：

- `now_ns` 的 16 B/次是**纯临时缓冲**（用完即弃、没有返回值），所以 v4.282
  的正解是**改成帧槽**；
- 这里的 544 B 是**每次调用的工作区**，与 `tcp_recv` / `read_text` 分配返回值
  同属 **arena 语义**（分配器不回收，但对象生命周期等同返回值）。
  `t167` 的 100 轮 = 54 KB，可接受。
- **将来若要消掉它**，正确方向同样是"把 `fd_set`/`timeval` 挪到帧槽"，
  **不是**去改分配器（那样会破坏 arena 语义）。

## 四、t192 / t193：**不是语义分叉**（判定收口）

用 Python UDP 服务端（标准库 socket，独立实现）双侧复跑，把
`opened=<fd>` 归一化后：

| 侧 | 归一化 stdout | 服务端实收 datagram |
|---|---|---|
| stage-0 / qlmc（t192） | **逐字节相同**：`n1=5 n2=5 n3=7 nbad=-1 back=back-ok done` | 都是 `['alpha','bravo','charlie']` |
| stage-0 / qlmc（t193） | **逐字节相同**：`rawlen=16 n1=7 n2=7 back=back-ok done` | 都是 `['v6alpha','v6bravo']` |

⇒ v4.284 `cases_cover` 报的 "PE stdout 不同" **只是 `opened=<fd>` 这一行的
Winsock 句柄值**（实现定义）。**本版不修**：
- 不改夹具（丢了"句柄可打印"这个观察点不值得）；
- 不登记 CASES（原始 stdout 必然不同）；语义侧已由
  `udp_send_e2e_test.py`（t192）与 `udp6_send_e2e_test.py`（t193）的单侧
  端到端断言覆盖。
- ELF 格：`t165/t167/t192/t193` 的 ELF 格是已知能力缺口（qlmc ELF 无网络），
  **不算分叉**，不修。

## 五、验收

| 项 | 结果 |
|---|---|
| **改前必红** | qlmc 版 t167：**rc=8、stdout 空**（同夹具 stage-0：rc=0、`send timeout ok`）；最小复现 `p_d` 同（qlmc 0.44 s 静默退 8，stage-0 `short at i=2 w2=0 el=301`） |
| **改后四格**（PE：stage-0 / 冷编 stage-1 / bootstrap stage-2 × 各 3 次 = 9 次） | **9/9 全部 `send timeout ok`、rc=0**；stdout md5 **唯一**（1 个值）；耗时 3.1–4.3 s |
| **改后最小复现**（cold stage-1 / stage-2） | 两侧都 `short at i=2 w2=0 short=1 el=301 C ok` —— 与 stage-0 逐字节一致（改前 qlmc 是 rc=8 无输出） |
| `t192/t193` 四格（归一化 `opened=` 后） | 与 stage-0 逐字节相同（见 §四） |
| `qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=262 FAIL=0**（本分支基线 v4.291 = **260**，新增 `sendtimeout` 2 条 = 262。**合并到 v4.293 HEAD 后应为 264** —— 那条线比本分支多 1 个 CASES） |
| `std/**/*.qma -lib` | **70/70**（`std/park_linux` 平台性不计分母） |
| `tests/selfhost/s*.qma` 全编 | **91 个，90 编过**；仅 `s50_syscall` 平台性拒绝（基线行为） |
| `bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 **296.7 s**；stage-2 **20.5 s / 1063936 字节**；**[2] 90/90 组产物逐字节一致**（1 组平台跳过）；[2.5] 错误路径 rc=2；**[3] 不动点 PASS**（10.7 s） |
| `tests/parallel_j4_gate.py --runs 60` | **PASS 60/60**（v4.291 P0 后为**阻断**门禁；`-j4` 产物必须 == `-j1`） |
| 冷编（stage-0 → qlmc，`QLM_NO_CACHE=1`） | **RC=0，301.08 s，MAXRSS 535724 KB**；产物 md5 `a527d836f30909d03bca8a7eb3e7d798` |
| 文本门禁 | `check_names` / `check_origin` PASS；`check_cases --strict` PASS；`check_docs` 仅"版本号同源"红（VERSION 仍 4.291.0，按口径本分支不动 VERSION，合并时由主树对齐） |

## 六、教训

* **`SO_SNDTIMEO` 不能当"发送超时"用**（零窗口不生效），必须
  select/poll-then-send。这与 `SO_RCVTIMEO`（recv 那条路正常）**不对称**——
  下次写网络内建先查这张表。
* **IAT 扩槽的"追加在组末"是唯一安全方式**：组内连续槽位循环
  （`I_WSA_N`）、kernel32 硬编码 `+0..+152` 都依赖既有顺序；v4.264 的
  五条自检这次一条没省。
* **实现定义的输出（socket 句柄）不算分叉**：差分口径要先归一化
  "实现定义但语义无关"的字段，否则会把观察点误记成缺陷（与 v4.269
  "两连 parfor 被 print 切开"同族：先问"这一行到底测什么"）。

## 文件

- `bootstrap/qlmc/qlmc.qma`
- `tests/qlmc_test.py`（CASES 追加 `sendtimeout`）
