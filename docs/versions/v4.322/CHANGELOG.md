# v4.322 — B 类第一块：qlmc ELF 后端的 IPv4 UDP 裸 syscall（四格跑通）

- 日期：2026-12-13
- 版本：v4.322
- 任务：v4.306 跨平台体检出的 **B 类**（qlmc ELF 没有网络运行库）的**最小
  可验证一块**：先让一个内建在 ELF 上真正工作，证明"从 stage-0 POSIX
  参考实现移植到 qlmc ELF"这条路可行。
- 本版范围：**IPv4 UDP 五个内建**（`udp_open` / `udp_bind` / `udp_sendto` /
  `udp_recvfrom` / `udp_recvfrom_to`）。TCP、IPv6、epoll reactor 都不在本版。
- 基线：`3cf7658`（v4.306 审计版）+ 本分支既有提交；改动只在
  `bootstrap/qlmc/qlmc.qma`（**纯增量**）。
- **版本号说明**：原定 v4.319/320（v4.319 被生态三件套占用；v4.320 被 f64
  静默错值的 P0 修复占用），因前面的版本先落地，**改号为 v4.322**。
  代码注释/夹具/门禁里的版本串已同步改成 v4.322。

## 1. 做了什么

### 1.1 路线（与 v4.306 依赖图一致）

**在 ELF 后端加裸 syscall 封装，不做 A3 条件导入**：

1. A3（条件导入）只解决"同一份源码挑实现"，**不产生 socket 能力**；
   没有 syscall 底座，适配层无从谈起 —— 这正是 v4.306 依赖图里"B 必须先做"。
2. qlmc ELF 已有全部机制：`OP_SYSARG/OP_SYSCALL`（v4.232）、`_elf_syscall`、
   与 `_net_fail_if_neg1` 同构的 fail-fast、`OP_ADDRF/OP_STORE` 构造模式。
3. **PE 路径零改动**（证据见 §2），Windows 回归风险最小。

### 1.2 新增代码（全部在 `bootstrap/qlmc/qlmc.qma`）

| 项 | 内容 |
|---|---|
| 系统调用号 | `SYS_SOCKET=41`、`SYS_SENDTO=44`、`SYS_RECVFROM=45`、`SYS_BIND=49`、`SYS_SETSOCKOPT=54`（x86-64 Linux） |
| `_elf_syscall6` | 6 参裸 syscall（现有 `_elf_syscall` 只有 4 参，而 `sendto`/`recvfrom` 是 6 参）。x86-64 ABI 是 **rdi/rsi/rdx/r10/r8/r9** —— 第 4 参是 **r10 不是 rcx**（rcx 被 `syscall` 指令占用）；`_emit_syscall` 的槽序 0..5 正好按这个顺序装载，所以只要发 6 条 `OP_SYSARG` |
| `_net_fail_if_neg_elf` | ELF 的失败判据是**任意负数**（`-errno`），不是 Win32 的统一 -1（用 `_net_fail_if_neg1` 会漏检 `-EADDRINUSE` 等） |
| `_bi_udp_sin_in` | IPv4 `sockaddr_in`（16B）构造：`[0..1]=AF_INET(2)`、`[2..3]=port(网络序)`、`[4..7]=addr(网络序)`。端口**整字写**不拆字节（PE 侧 v3.49 的教训：拆字节会把端口反转、sendto 仍返回成功但包发去不存在的端口） |
| `_bi_udp_open_elf` | `socket(AF_INET=2, SOCK_DGRAM=2, 0)` = 41；失败 exit 2 |
| `_bi_udp_bind_elf` | `bind(fd, 0.0.0.0:port, 16)` = 49；失败 exit 2 |
| `_bi_udp_sendto_elf` | `sendto(fd, data, len, 0, sin, 16)` = 44；失败 exit 3 |
| `_bi_udp_recvfrom_elf` | `recvfrom(fd, buf, cap, 0, NULL, NULL)` = 45（Linux 允许 addr/addrlen 都 NULL）；失败 exit 4；成功写长度头 + NUL |
| `_bi_udp_recvfrom_to_elf` | `setsockopt(SOL_SOCKET=1, SO_RCVTIMEO=20, timeval{ms/1000,(ms%1000)*1000}, 16)` = 54 后 `recvfrom`；**超时/失败返回空串**（DNS 靠它跳过无响应 nameserver） |
| `_fail_udp6_elf` | IPv6 内建在 ELF 上**编译期明确拒绝**：`qlmc: udp_*6 系列尚未实现 ELF 后端…` + `exit(2)`，**不产生产物** |

### 1.3 寄存器顺序确认（第 4 参是 **r10**，不是 rcx）

现有 4 参版本 `_elf_syscall` 走的是 `OP_SYSARG` 槽序，由 `_emit_syscall`
统一装载；**源码实查**（`bootstrap/qlmc/qlmc.qma` 的 `_emit_syscall`）：

```text
slot base+0 -> RDI     slot base+3 -> R10     ← 第 4 参是 r10（rcx 被 syscall 用掉）
slot base+1 -> RSI     slot base+4 -> R8
slot base+2 -> RDX     slot base+5 -> R9
```

所以 6 参的 `_elf_syscall6` **不需要改寄存器**，只要发满 6 条 `OP_SYSARG`；
`rcx` 全程没有参与参数传递。本版实测 `irdump --target elf` 的
`sendto(44)`/`recvfrom(45)` 参数全对（四格结果与 PE 逐字节一致即证）。

错误码沿用 **qlmc PE 侧同一套数字**（socket/bind=2、sendto=3、recvfrom=4），
避免制造 qlmc 自己 PE/ELF 的新分叉；与 stage-0 的「消息+exit(1)」差异属
v4.301 CHANGELOG 里已登记的网络错误码批次。

## 2. 证据 1：PE 侧一行未动

```console
$ git diff --stat HEAD~1
 bootstrap/qlmc/qlmc.qma | 338 ++++++++++++++++++++++++++++++++++++++++++++++++
 1 file changed, 338 insertions(+)
```

**338 insertions(+), 0 deletions(-)**：全部是新增常量/helper，和
`if _cur_target() == 1 { return _bi_*_elf(...) }` 的分支；原有 PE 调用行
原样保留、一个字都没删。

## 3. 证据 2：UDP 四格跑通（真发真收，不是"能编"）

探针 `build/scout-plat/probes/udp_loopback.qma`（也注册成夹具
`tests/selfhost/s107_udp_loopback.qma`）：两个 UDP socket 绑 loopback 端口 →
发 `"ping"` → 收 → 发 0 长度包 → 收 → `udp_recvfrom_to(150ms)` 超时。

四格（stage-0/qlmc × PE/ELF）实测 stdout **逐字节相同、rc=0**：

```text
0,0,4,ping,0,0,0,true,true,ok
```

逐项含义：`udp_bind` 返回 0/0；`sendto` 返回 **4**（真的发出 4 字节）；
`recvfrom` 收到 **ping**；0 长度包 sendto 返回 0、recvfrom 收到 0 长度；
超时 `udp_recvfrom_to` 返回空串且**真的等了 ~150ms**（`d>=100` true、
`d<=3000` true）——"立即返回空串"的假成功会被这两行抓住。

`diff_sweep` 汇总：`PE 判据 OK 1 / ELF 判据 OK 1 / 横向 same 1`，无分叉。

## 4. 证据 3：ELF IR 里没有 IAT，只有裸 syscall

```console
$ wine build/impl/qlmc.exe irdump tests/selfhost/s107_udp_loopback.qma main --target elf
# 461 行 IR：CALLIAT = 0 条
# SYSCALL（编号从 imm 低 16 位解出）：
#   socket 41 x2  bind 49 x2  sendto 44 x2  recvfrom 45 x3  setsockopt 54 x1
#   （+ clock_gettime 228 x2，来自 wall_ms）
```

这条已做成门禁断言（见 §6）：**CALLIAT 必须为 0，且 SYSCALL 集合必须含
`{41,44,45,49}`**。ELF 编译器的 IAT 发射期门禁本来也会拒绝任何 `CALLIAT`
—— 能编过 + `irdump` 双重保证。

## 5. 证据 4：错误路径**不是假成功**

| 场景 | stage-0 PE | qlmc PE | stage-0 ELF | qlmc ELF |
|---|---|---|---|---|
| 无效 fd 传 `udp_sendto` | rc=1 + stderr 消息 | **rc=3**，stdout 只到 `before` | rc=1 + stderr 消息 | **rc=3**，stdout 只到 `before` |
| 同端口 `udp_bind` 两次 | rc=0、第二行打印 **-1**（返回失败值） | **rc=2** 退出 | rc=0、打印 **-1** | **rc=2** 退出 |

- 四格**都不是假成功**：没有任何一格返回 0/打印成功值继续跑；
- qlmc 自己 PE/ELF **完全一致**（rc=3 / rc=2，且 stderr 都不打——沿用网络
  错误码批次现状）；
- 与 stage-0 的差异是**既有**的：stage-0 网络失败是「消息+exit(1)」、
  且 `udp_bind` 失败**返回 -1 不退出**；这两条在 **PE 侧本来就是这样**
  （本版没改 PE），不是本版引入。已登记为后续"网络错误码/语义统一"批次的输入。

另外：`udp_open6` 单独使用时，ELF 编译期直接给出点名 `udp_*6` 的拒绝
（rc=2、无产物），不是 IAT 门禁的间接报错：

```console
$ wine qlmc.exe build /tmp/udp6_only.qma --target elf -o /tmp/u6.bin
qlmc: udp_*6 系列尚未实现 ELF 后端（v4.322 只补了 IPv4 UDP）
       ELF 目标请暂用 IPv4 UDP，或改用 --target pe；
       这是编译期明确拒绝，不做成"编过但运行期崩"。
# rc=2；/tmp/u6.bin 不存在
```

## 6. 门禁与回归

| 项 | 结果 |
|---|---|
| `tests/selfhost/s107_udp_loopback.qma`（注册 `CASES`，自动进 PE 差分与 `elf_diff`） | PASS：PE 侧 qlmc == stage-0 逐字节相同（30 字节, rc=0） |
| 门禁断言：`std/net/udp.qma`、`std/net/dns.qma` `-lib --target elf` | **rc=0 且有产物**（修前 IAT 门禁失败） |
| 门禁断言：`std/net/udp6.qma -lib --target elf` | **rc≠0 且无产物**（明确拒绝，不允许"编过但运行期崩"） |
| 门禁断言：`irdump --target elf` 的 CALLIAT / SYSCALL | CALLIAT=0；SYSCALL 含 `{41,44,45,49}` |
| `std/` 全量 `-lib`（冷编产物） | **ELF 55/71**（修前 53/71；+`std/net/udp` +`std/net/dns`）；**PE 70/71**（唯一失败 `std/park_linux`，按设计，与修前一致）。注：本分支 `std/` 有 71 个模块；主线的 72/73 是后续版本新增模块，合并后分母会变，**增量（+2 个 ELF 模块）不变** |
| `qlmc_test --qlmc build/impl/qlmc.exe` | **PASS=292 FAIL=0**（含新夹具 + 6 条新断言：夹具 2 条、模块正负例 3 条、irdump 1 条）。基线（本分支改动前）286 → +6；若主线当前是 303，合并后应为 309 |
| `bootstrap_test.py --strict` | **PASS**：stage-1 315.9 s / stage-2 5.6 s（1,082,368 B）/ 等价 **98/98**（+1 平台跳过）/ 错误路径 rc=2 / **不动点 stage-2==stage-3（-j1）** 8.7 s |
| 冷编（stage-0 → qlmc，最终 v4.322 源） | **PASS，5m08.8 s**，6,868,480 字节，md5 `2ac98c9dc26b3252a1da3037f03ed9c7`；与改号前（v4.321 源）的产物相比**只差 1 字节**（`_fail_udp6_elf` 诊断里的版本串 "v4.321"→"v4.322"），证明注释/版本串改名不动 codegen |
| `tests/selfhost/s*.qma` 全编（冷编 qlmc） | **98 PASS + 1 按设计拒绝**（`s50_syscall`）+ 4 依赖模块跳过 |
| `tests/elf_diff.py --allow-known-red`（CI 口径） | **PASS=124 SKIP=1 KNOWN-RED=3 FAIL=0（128 例）**（含新夹具 `udp_loopback`） |
| `tests/parallel_j4_gate.py --runs 100` | **PASS**：100 次 `-j4` 编译全部成功且产物 == `-j1` 参考 |
| 最终冷编产物复验 | UDP 四格 `diff_sweep` 全 OK；`--target macho` 仍 rc=2 无产物（v4.306 回归不破）；`--target elf` 正常；`udp_open6 --target elf` 仍点名 `udp_*6` rc=2 无产物 |
| 文本门禁 | `check_cases --strict` **99/99 PASS**（含新夹具）；`check_names` / `check_origin` PASS；`check_docs` 只剩 VERSION 未对齐（按分工不动） |

## 7. 本版**没做**什么（避免误解）

- **TCP 一个都没做**（`std/net`、`std/net/addr`、`std/net/core`、`tls_net`、
  `httpc_net`、`http` 仍在 ELF 上编不过）——下一步按 v4.306 §3.1 的 B1 清单。
- **IPv6 UDP 没做**（`udp6` 模块在 ELF 上仍是明确拒绝）。
- **DNS 只做到"模块能编"**：`std/net/dns` 的查询循环依赖真实 nameserver，
  本机无外网，未做真实解析验证（`udp_recvfrom_to` 超时路径已在四格覆盖）。
- **epoll reactor 没碰**（v4.306 §5 已建议单独立项，3–5 版本）。
- `VERSION` / `docs/06-status.md` / `07-gaps.md` 按分工不动。

## 8. 下一步（B 类剩余）

1. **TCP**（B1 主体）：`socket=41/connect=42/accept=43/sendto=44/sendmsg=46/
   recvfrom=45/recvmsg=47/bind=49/listen=50/getsockname=51/getpeername=52/
   setsockopt=54/close=3`，对应内建：`tcp_listen` / `tcp_accept` / `tcp_connect` /
   `tcp_send` / `tcp_send_n` / `tcp_send_n_to` / `tcp_recv` / `tcp_recv_to` /
   `tcp_close` / `tcp_peer_raw` / `tcp_listen6`。参考实现同 stage-0
   `uses_net` 块（v4.306 实测 864 行，含 PE 分支）。
2. **IPv6**（`udp6` + `tcp_listen6`）：`sockaddr_in6` 28B、`AF_INET6=10`（Linux）
   与 23（Windows）的差异。
3. 网络错误码/语义统一（stage-0「消息+exit(1)」 vs qlmc 自定义码；`udp_bind`
   失败返回 -1 vs fail-fast）——单独一批，影响 8 个模块的**错误路径**差分。
4. epoll reactor（单独版，3–5 版本区间）。
