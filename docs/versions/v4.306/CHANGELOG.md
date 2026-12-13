# v4.306 — 跨平台体检：71 个 std 模块的实测缺口 + 分层方案 + macOS 后端结论

- 日期：2026-12-13
- 版本：v4.306
- 任务：**阶段二「跨平台真正成立」的体检版**。不写实现（两条"静默成功"的
  明确拒绝除外，见 §0），产出：① `std/` 全部 71 模块的平台设施分类 +
  **逐个实测**的 Linux/PE 编译结果；② 分层方案与依赖顺序；③ 工作量区间
  （不给单点）；④ macOS `--target native` / `--target macho` 的定性与结论。
- 基线：HEAD `3cf7658`（VERSION 4.301.0）。
- 审计编译器：冷编排队期间用 v4.301 冷编编译器**热编** HEAD 源码得
  `build/impl/qlmc_hot.exe`（1,068,032 B，md5 `f3bdfa0c3128677728c347647a14a3df`）；
  冷编完成后用冷编产物复跑同一张表（见 §7 验证）。

> 所有结论都是**实测**的：命令与输出见各节；没有"理论上应该可以"的条目。
> 唯一无法在本机实测的是"在真 macOS 上运行"（本机是 Linux），那一项在
> §6 里明确标注了证据边界（代码路径 + 结构解析 + Darwin 模拟）。

## 0. 本版修掉的两条「静默产出不可执行产物」

审计发现两条**编译期成功、运行期必死**的路。它们比"编译期拒绝"坏得多：
用户会以为自己编出了目标平台的程序。本版先把两条都改成**明确拒绝**。

| # | 路径 | 修前实测 | 修后实测 |
|---|---|---|---|
| ① | `qlmc build x.qma --target macho` | **rc=0，产出 70/71 个 std 模块**（含 `std/fs`）；产物是"只有容器、没有运行库"的 Mach-O | **rc=2**，stderr 四条 `qlmc: macho 后端尚未实现运行库…`，**无产物** |
| ② | stage-0 在 Darwin 上 `--target native` | **rc=0，产出 Linux ELF**（macOS 上 `Exec format error`），用户以为编出了 macOS 程序 | **rc=1**，`[qlm] 编译错误：--target native 是「x86_64 裸 ELF64」后端…macOS 上请暂勿使用`，**无产物** |

证据（①，本机实测）：

```console
$ wine build/impl/qlmc_gate.exe build build/impl/g.qma --target macho -o build/impl/_gate.bin
qlmc: macho 后端尚未实现运行库（当前只有 Mach-O 容器写入器：
       运行库仍发 Win32 IAT、没有 __DATA/__BSS 段、入口是 PE 桩）
       —— 产出的二进制无法运行，明确拒绝而不是静默输出。
       详见 docs/versions/v4.306/CHANGELOG.md
# rc=2；_gate.bin 不存在
```

证据（②，Darwin 模拟——把 `platform.system()` 改成 `'Darwin'` 跑**同一份**
`build()` 代码分支）：

```console
$ python3 /tmp/dsim.py   # platform.system()='Darwin'; build hello --target native
[qlm] 编译错误：--target native 是「x86_64 裸 ELF64」后端，产出的是 **Linux ELF**；
macOS 上无法执行（Exec format error）。Darwin 主机不再静默产 ELF：qlmc 的
Mach-O 运行库尚未实现（见 docs/versions/v4.306/CHANGELOG.md），macOS 上请暂勿使用 --target native
# rc=1；产物不存在
```

改动面：`bootstrap/qlmc/qlmc.qma`（`_set_target` 后 `if tgt == 2` 拒绝）、
`tools/stage0/qlm_cli.py`（`build()` 里 Darwin+native 拒绝）、
`tests/qlmc_test.py`（新增「目标平台门禁」两段断言：必须报错且**不产生产物**）。
正常目标不回归：`--target pe` / `--target elf` 编译与运行均实测正常。

## 1. 缺口清单（实测）：71 个 std 模块 × 目标

### 1.1 实测口径

```console
# 对 std/ 下每个 .qma 跑（qlmc 产物、-lib 模式；Linux 产品链路 = --target elf）
$ wine build/impl/qlmc_hot.exe build std/<mod>.qma -lib --target elf -o /tmp/_x.bin
```

### 1.2 总表（数字）

| 目标 | 编得过 | 编不过 | 备注 |
|---|---:|---:|---|
| **`--target elf`（Linux 产品链路）** | **53 / 71** | **18 / 71** | 见 1.3 三类根因 |
| `--target pe`（Windows 基线） | 70 / 71 | 1 / 71 | 唯一失败 `std/park_linux`（**按设计**：`syscall()` 在 PE 上声明期拒绝，与 `std/park` 在 ELF 上互为镜像） |
| `--target macho`（**修前**，仅容器） | **70 / 71** | 1 / 71 | 只有 `std/park_linux` 失败 —— 即 **@ffi/网络模块在 macho 上全部"静默成功"**，这正是 §0 ① 要堵的；**本版起 `--target macho` 全部明确拒绝（rc=2）**，不再有这一列"覆盖率" |

**一句话结论（原文，audit 的核心）**：
> **54 个"纯计算"分类里有 52 个真的编得过，2 个卡在编译器而不是平台。**

### 1.3 ELF 编不过的 18 个 = 三类根因（实测首行错误）

**A 类 · `@ffi`（8 个模块直接/传递，qlmc ELF 撞 IAT 发射期门禁）**

| 模块 | 依赖方式 | 用到的 API（实测从源码提取） |
|---|---|---|
| `std/fs` | 直接 | kernel32: `CreateFileA` `ReadFile` `WriteFile` `SetFilePointerEx` `GetFileSizeEx` `FlushFileBuffers` `CloseHandle` `MoveFileExA` |
| `std/kv` | via `std/fs` | 同上 8 个 |
| `std/logfile` | via `std/fs` | 同上 8 个 |
| `std/net/reactor` | 直接 | kernel32: `CreateIoCompletionPort` `GetQueuedCompletionStatus`；ws2_32: `WSARecv` `WSASocketW` `bind` `listen` `accept` `closesocket` `setsockopt` `WSAStartup` `WSAGetLastError` |
| `std/park` | 直接 | KernelBase: `WaitOnAddress` `WakeByAddressAll` `WakeByAddressSingle` |
| `std/http` | via `std/net/reactor` | reactor 的 11 个 @ffi（另有 `std/net/core` 的 `tcp_send_n` 内建，见 B 类） |
| `std/sse` / `std/ws` | via `std/net/reactor` | 同上 |

实测错误形如：

```console
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 38 = ）        # fs / kv / logfile / park（用户 @ffi 槽，无名字）
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 19 = WSAStartup）  # net/reactor、http、sse、ws
```

**B 类 · 网络内建（8 个模块，qlmc ELF 没有任何 `tcp_*`/`udp_*` 实现）**

| 模块 | 直接用的内建 |
|---|---|
| `std/net` | tcp_listen/accept/send/recv/recv_to/send_n/send_n_to/close/connect/listen6、udp_recvfrom_to |
| `std/net/addr` | `tcp_peer_raw` |
| `std/net/core` | `tcp_send_n` |
| `std/net/dns` | udp_open/udp_sendto/udp_recvfrom_to（+`udp_parse_ip`） |
| `std/net/udp` | udp_open/bind/sendto/recvfrom_to |
| `std/net/udp6` | udp_open6/bind6/sendto6/recvfrom6(_to)、tcp_listen6… |
| `std/tls_net` | tcp_connect/send/recv |
| `std/httpc_net` | tcp_connect/send/recv |

错误统一是 `qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 24 = send / 28 = sendto …）`。

**C 类 · ELF 后端自身的 f64 缺口（2 个模块，不是平台 API）**

| 模块 | 实测错误 |
|---|---|
| `std/f64`、`std/math` | `qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 ELF 后端没有运行时 strtod` |

→ **这不是"平台设施缺失"**：同一份纯计算代码在 PE 上能编，卡在 ELF 后端缺
`RT_FPARSE`（十进制→IEEE 的运行时解析）上（§4.6b 已登记）。

**按传递依赖的完整分类（71 个）**：纯计算 54、@ffi 8、网络内建 8、裸 syscall 1
（`std/park_linux`，ELF 编得过）。交叉核对：54 纯计算中 52 个 ELF 编得过（另 2 个
即 C 类），非纯计算中只有 `std/park_linux` 编得过（它本来就是 Linux 专属）——
**分类与实测 100% 对齐**。

### 1.4 已能编过的 53 个：不只"编过"，抽样实测运行期一致

抽样探针（sha256 / hex / b64 / fnv / utf8 / path / crc64 七个纯模块）四格
（stage-0/qlmc × PE/ELF）**stdout 逐字节相同、rc=0**：

```console
$ python3 tools/dev/diff_sweep.py build/scout-plat/probes/pure_stdlib_sample.qma --qlmc build/impl/qlmc_hot.exe
... 格状态：ok 4 ｜ 编译失败 0 ｜ 超时 0 ... PE 判据 OK 1 ｜ ELF 判据 OK 1
```

## 2. 分层方案（含依赖顺序）

### 2.1 先说结论：一张依赖图

```
               ┌──────────────────────────────────────────────────────────┐
               │  [0] 架构决策/spike：条件导入（未用平台函数 DCE）是否可用   │
               │       —— 决定 A 类走哪条路线（§2.3），约 1 个版本            │
               └───────────────┬──────────────────────────────────────────┘
                               │
   ┌───────────────────────────┴──────────────────────────────┐
   │  【B 类 · 必须先做】qlmc ELF 的 tcp/udp 运行库（1.5–2.5 版本） │
   │   std/net, net/udp, net/udp6, net/addr, net/dns 随之解锁      │
   └───────┬───────────────────────────────────┬──────────────┘
           │                                   │
   ┌───────┴──────────────┐          ┌─────────┴──────────────────────────┐
   │ tls_net / httpc_net   │          │ 【单独版】std/net/epoll reactor      │
   │ （+0.5–1 版本，纯 TLS  │          │  （3–5 版本，见 §3；IOCP 无法照搬）   │
   │  模块已 OK，只缺 TCP） │          │   → std/http / std/sse / std/ws 解锁 │
   └───────────────────────┘          └────────────────────────────────────┘

   ┌────────────────────────────────────────────────────────────┐
   │  【A 类 · std/fs 的 POSIX 层】（1–3 版本，路线见 §2.3）        │
   │   std/fs → 随后 std/kv、std/logfile 自动解锁（它们只依赖 fs）  │
   └────────────────────────────────────────────────────────────┘

   ┌────────────────────────────────────────────────────────────┐
   │  【C 类 · ELF f64 运行时解析】（0.5–1 版本，不阻塞其它线）     │
   └────────────────────────────────────────────────────────────┘

   ┌────────────────────────────────────────────────────────────┐
   │  【macOS 线 · 独立】（4–8 版本，见 §6；不阻塞 Linux 线）       │
   └────────────────────────────────────────────────────────────┘
```

**为什么 B 必须先做**：`std/platform/` 适配层只把"上一层的 API 形状"统一，
**底座仍然是 socket 系统调用**。没有 B，`std/net/*` 在 qlmc ELF 上连编译期
都过不去（`std/http` 还依赖 `std/net/core` 的 `tcp_send_n`），适配层写得再好
也没有东西可适配。

### 2.2 排除的路线：**不在 ELF 里调 libc**（理由）

1. qlmc 的 ELF 产物是**单 PT_LOAD 静态镜像、无 PT_INTERP**（`docs/05-toolchain.md`
   与 `std/park_linux` 的注释都是这个前提）—— 没有动态链接器，`@ffi("libc.so.6", …)`
   无处解析；
2. 要在静态 ELF 里"调 libc"，只有两条路：**内嵌 musl/glibc**（体积、许可、
   与自研运行库重复）或**自己的 PLT + 动态加载器**（等于重写一套 loader，
   工作量 ≥ 现有全部 ELF 运行库）；
3. 与项目定位冲突：**"无第三方运行时依赖的静态可执行文件"** 是 Quelmara
   相对 Go/Rust 的既定卖点（README/05-toolchain）；
4. 已有成功先例证明不需要 libc：v4.232-v4.242 的 `syscall` 内建 + 文件/时钟/
   线程 ELF 实现，以及 `std/park_linux`，全部是裸 syscall。

**结论：Linux 侧继续裸 syscall**；`@ffi` 保持"仅 PE"不变。

### 2.3 A 类（std/fs）的三条候选路线与实测约束

现状：`std/fs` 是 **8 个 Win32 @ffi + 11 个 pub 函数**；`std/kv`（334 行）、
`std/logfile`（312 行）只依赖 `std/fs`，所以 fs 一通，它们自动通。
Linux 至少需要：open/read/write/seek/size/sync/close/rename（对应上面 8 个 API）。

**约束（实测，非常关键）**：**flat import + 声明期硬失败使"条件导入"不可用**。
- 在 ELF 上 import 一个含 `@ffi` 的模块 → qlmc 直接编译失败（v4.298 D-298-04：
  连**未使用**的 `@ffi` 函数都会被发射 → 撞 IAT 门禁）；stage-0 稍好（未用的
  会被 DCE），但**只要被引用就硬失败**；
- 在 PE 上 import 一个含 `syscall()` 的模块 → 同样声明期硬失败
  （`std/park_linux` 就是因此被排除出 PE 分母）。
→ 所以"一个 `std/fs.qma` 里 `if target_os()==1 { … } else { … }`"**写不出来**：
两个分支必须都能在两侧 import。

| 路线 | 做法 | 优点 | 缺点 | 工作量区间（依据） |
|---|---|---|---|---|
| **A1 编译器内建** | 把 8 个 fs 原语升级为**编译器内建**（像 `fs_mkdir`/`read_text` 那样按 target 分支），`std/fs` 只调内建 | 与现有架构同构（已有 6 个 fs 内建先例）；两侧编译器各自提供原生实现；无 import 条件问题；stage-0 也能跟上 | 8 内建 × 2 编译器 × (PE 保留 + ELF 新写) ≈ 双份维护；IAT 表要加槽（PE 侧） | **2–4 版本**（依据：v4.233 加 3 个 fs 内建 + 2 个编译器的 PE/ELF 两分支 + 夹具 = 1 个版本；8 个 ≈ 2–3×；再加 std/fs 改写与 kv/logfile 回归） |
| **A2 平台孪生模块 + 注入** | `std/fs_linux.qma`（裸 syscall 实现 11 个 API）+ 保留 `std/fs`（Win32），由调用方显式注入（照 `std/sync` 注入 `park`/`park_linux` 的先例） | 不碰编译器；`std/sync` 已有先例 | **用户代码必须按平台写两套**（无法条件 import）—— 对"库"可用、对"应用"很痛 | **1–2 版本**（依据：`std/fs` 现在 228 行、`std/park_linux` 93 行；新写 250–350 行 + fs 的 API 形状统一 + 夹具） |
| **A3 条件导入（修 qlmc DCE）** | 让**未被引用的平台函数**不进发射（qlmc 现在连未使用的 `pub` @ffi 函数都会发射）；之后可写 `import fs_win32; import fs_linux` + `target_os()` 分派 | 一次修复解锁**所有**平台库（fs/net/reactor 都能用同一招）；stage-0 已经是这个行为 | 需要先做 1 个 spike 证明"qlmc DCE 根集合"可安全缩小（不能破坏 `-lib` 导出语义、不能破坏 DCE 正确性）；是**语言/编译器能力**决定 | **spike 0.5–1 版本**（依据：v4.298 实测差异 + 需要新夹具）；若成立则 A 类降到 **1–2 版本** |

**建议**：先做 **A3 的 spike**（0.5–1 版本）——它是"跨平台库"的关键杠杆：
一旦条件导入可行，`std/fs` 就可以用纯 Quelmara 写 POSIX 实现（`syscall` 内建，
已有 5 处先例），不必为 8 个原语各开编译器内建；不可行再退 A1/A2。

## 3. B 类：qlmc ELF 网络运行库（std 解锁的底座）

### 3.1 需要补什么（实测清单，来自 stage-0 native 的现行 POSIX 实现）

stage-0 的 native 后端**已经有**一套 POSIX tcp/udp 实现（`qlm_native.py`
的 `uses_net` 运行库块约 **864 行**，含 Windows/POSIX 两分支；POSIX 侧
`tcp_listen/connect/accept/send/send_n/send_n_to/recv/recv_to/close/peer_raw`
与 udp 四件 + v6 一组的裸 syscall 版本都在）。实测 stage-0 native 能编
`import std.net` + `listen(0)` 的使用方程序，而 qlmc ELF 同源码撞 IAT 门禁：

```console
$ python3 tools/stage0/qlm_cli.py build build/impl/net_use.qma --target native -o /tmp/x
[qlm] ... (12893 字节, target=native)                    # stage-0 native: OK
$ wine qlmc_hot.exe build build/impl/net_use.qma --target elf -o /tmp/y
qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 19 = WSAStartup）   # qlmc ELF: 拒绝
```

所以 B 的工作量不是"从零发明"，而是**把 stage-0 native 的 POSIX 实现移植成
qlmc 的 ELF 内建**（qlmc 侧要用 `_elf_syscall` + struct 帧槽 + fail-fast 口径，
写法和现有 `_bi_tcp_listen` 的 PE 分支同构）。

**范围建议（分两档，避免一口吃成胖子）**：
- **B1（先做）**：阻塞 IPv4 TCP（listen/accept/send/recv/send_n/send_n_to/
  recv_to/close/peer_raw）+ UDP（open/bind/sendto/recvfrom/recvfrom_to）+ connect
  （**仅 IPv4 点分字面量**，DNS 留后 —— 与 stage-0 POSIX 的边界一致）。
- **B2（随后）**：IPv6（listen6/udp6 组）；DNS 客户端（`std/net/dns` 需要
  udp + resolv.conf，纯 Quelmara 可写，但依赖 B1）。

**工作量区间：1.5–2.5 版本**（依据：stage-0 POSIX 侧约 350–450 行可直接参照；
qlmc 侧要按自身风格重打（struct/对齐/错误口径），再加 2 个后端 × 夹具；
参照 v4.294「零窗口发送超时」单点 1 个版本 = 1 个 API 的完整语义）。
**风险：中**。已验证的坑（都在 stage-0 历史里）：`AF_INET6=23`、`htons` 端口字节序、
`recvfrom` 返回值是**数据指针**、`connect` 的 `EINPROGRESS`、`wait4`/EINTR。

### 3.2 解锁清单（B 完成后自动通）

`std/net`、`std/net/udp`、`std/net/udp6`、`std/net/addr`、`std/net/dns`
（DNS 依赖 udp 部分，B1 后即可）、`std/tls_net`（+0.5–1 版本，TLS 纯计算
模块已全部编得过）、`std/httpc_net`（+0.5 版本）。

## 4. C 类：ELF 后端的 f64 运行时解析（小，但定性重要）

- 缺的是 `RT_FPARSE`（十进制→IEEE 的运行时解析）：qlmc PE 侧走 msvcrt
  `strtod`，ELF 侧没有现成实现，于是"编译期折不出位模式"的字面量直接报错。
  受影响：`std/f64`、`std/math`（实测错误原文见 §1.3 C）。
- 修法：给 ELF 补 `RT_FPARSE`（自己写十进制→IEEE，或复用 qlmc 里已有的
  编译期大数十进制解析逻辑，改成运行期版）。
- **工作量区间：0.5–1 版本**（依据：v4.258 修 f64 字面量编译期 10^k 溢出
  用了 1 个版本；运行期解析需要处理次正规/舍入/溢出，规模相当）。
- **定性**：**54 个"纯计算"分类里有 52 个真的编得过，2 个卡在编译器而不是平台**
  —— 这条说明跨平台的瓶颈主要在**平台 API 与运行库**，不在编译器核心。
  它决定后续投入方向：钱应花在 §2/§3，而不是语言前端。

## 5. epoll reactor（单独一节：工作量与风险都比其它项高一个量级）

**为什么必须单独做**：`std/net/reactor` 是 **Windows IOCP** 模型（387 行：
完成端口 + `GetQueuedCompletionStatus` + OVERLAPPED 结构 + WSARecv 投递），
**IOCP 在 Linux 不可照搬**（epoll 是就绪事件模型，不是完成事件模型：
需要非阻塞 socket、手动维护每连接读缓冲区、`epoll_ctl` 注册/注销、
`EPOLLIN/EPOLLOUT` 状态机、并处理 `EAGAIN`）；而且 `std/net/core`（319 行）
的"连接槽位层"是围绕 IOCP 句柄布局写的，epoll 版要重新设计。
更麻烦的是：**它必须绕开"条件导入"问题**（Linux 版 reactor 要用 `syscall()`
或新内建，PE 上不能 import）—— 所以 §2.3 的 A3 决策同样适用于 reactor。

| 子项 | 内容 | 工作量区间 | 依据 |
|---|---|---|---|
| R1 | epoll reactor 本体（`std/net/epoll.qma` 或内建）：非阻塞 socket + epoll_wait 循环 + 每连接状态机 + 回调派发 | **2–3 版本** | 参照 `std/net/reactor` 387 行 + `std/net/core` 319 行 = 706 行 Windows 参考；Linux 模型改写 + 非阻塞语义 + 测试，1 行参照 ≈ 1 行新写再加验证 |
| R2 | 上层适配（`std/http`/`std/sse`/`std/ws` 的回调接口与 reactor 解耦） | **1–2 版本** | `std/http` 1169 行、`std/ws` 605 行里与 reactor 耦合的部分需要 seam；参照 v4.294 一次 API 语义对齐 = 1 个版本 |
| R3 | 端到端与压力测试（回环 echo / keep-alive / 半开 / 慢客户端） | **0.5–1 版本** | 现有 `tests/net_e2e_test.py` / `http_router_test.py` 要加 Linux 分支 |

**合计：3–5 版本**（区间依据如上；风险：**高** —— 事件模型转换 + 无 macOS/Linux
参考实现 + 与 `std/net/core` 槽位层的耦合）。**建议单独立项/单独排期**，不要
混在"跨平台"总包里；完成前 `std/http`/`std/sse`/`std/ws` 在 Linux 上保持
"编译期拒绝"（已明确登记，不是静默）。

## 6. macOS 后端结论（`--target native` / `--target macho` 的定性）

### 6.1 `--target native` 在三个平台解析成什么（实测/代码证据）

| 主机 | stage-0 `_default_target()` | stage-0 `--target native` 产物 | qlmc 默认 target | qlmc `--target native` |
|---|---|---|---|---|
| Linux | `native`（ELF） | **ELF64**（可直接 execve） | `pe`（默认恒 PE，代码写死 `let mut tgt = 0`） | **不支持**（qlmc 只认 pe/elf/macho） |
| Windows | `win`（PE） | ELF64（**交叉编译**，不是 host-native） | 同上 | 不支持 |
| **macOS（Darwin）** | **None**（⇒ 不带 `--target` 直接干净报错） | **ELF64（修前静默；本版起明确拒绝）** | 同上 | 不支持 |

证据：`tools/stage0/qlm_cli.py:63-84` 的 `_default_target()` 只在 windows/linux
两分支返回值，其余返回 `None`；`build()` 里 `target is None` 抛
`RuntimeError("当前主机没有自研默认后端…")`（Darwin 上**不带 --target** 的行为，
实测模拟输出如此）。而显式 `--target native` 走 `_build_native()`
（`N.transpile_native` + `N.write_elf`）——**无条件写 ELF**，
`OUT_EXT["native"]=".qel"`、帮助文本自己就写着 "native(x86_64 裸 ELF64)"。

### 6.2 `--target macho` 的现状（实测：容器只有壳）

- qlmc **有** `--target macho|macos|mac`（`tgt=2`）与 `build_macho` 容器写入器：
  实测 `hello --target macho` 产出 **6,204 字节、magic `0xfeedfacf`、CPU x86_64**
  的 Mach-O；
- 但**平台层还是 Win32**，实测三处硬证据：
  1. `build_macho` 只写 **__PAGEZERO + __TEXT 两个段**（`ncmds=3`：
     __PAGEZERO/__TEXT/LC_MAIN），**没有 __DATA/__BSS**，且 `bss_size` 参数
     从未使用 —— 运行库（堆基址/静态字/时钟校准）全在 bss，写到未映射区必崩；
  2. `__TEXT` 的 `initprot=5`（R|X，不可写），而 rdata 被塞在 __TEXT 段内；
  3. 代码里的 `call [rip+disp32]`（FF15，IAT 调用）目标全部落在 rdata 的
     8 字节常量上：实测 hello 的 12 条 FF15 目标 file_off 都是 `0x11d8..0x1290`、
     内容形如 `24 00 00 00 00 00 00 62`（hint/name RVA），**不是代码地址**；
     入口 `LC_MAIN entryoff=0xc8` 指向的是 **PE 入口桩**（调 main 后走 IAT
     `ExitProcess`）。
- 也就是说：**macho = 容器写入器（prototype），不是后端**。用户那句
  "macOS 连后端都没有"**在可用性上成立**。

### 6.3 结论（回答 Lead 的两个问题）

1. **"Darwin 上产 ELF 是 bug 还是设计未实现？"**
   是**命名/发布语义的 bug**：`native` 后端实现上就是 ELF 容器（帮助文本
   也这么写），在 Linux 上"恰好等于 host-native"；到了 Darwin 它变成
   **静默的交叉编译**，产出不可执行文件。**本版已改为明确拒绝（§0 ②）**。
   （Windows 上同样存在"显式 `--target native` 得到 ELF"的交叉编译语义，
   但它是 Stage-0 用于交叉验证的既有用法，本版不动；见 §8 待决。）
2. **"应该报错还是应该产 Mach-O？"**
   **短期：报错**（本版已做）。**中期：产 Mach-O，但必须是"能跑"的 Mach-O**
   —— 需要把 qlmc 的 macho 从"容器"补成"运行库"，见下。
   macOS 正路 = `qlmc --target macho` 补全后，由 Linux/CI **交叉产出**
   qlmc 的 Mach-O 自身（bootstrap 链无需 macOS 本机 stage-0），再用它编用户程序；
   stage-0 不需要 macho 后端（它不是产品链路）。

### 6.4 macOS 后端工作量区间

| 子项 | 内容 | 工作量区间 | 依据 |
|---|---|---|---|
| M1 | Mach-O 容器补齐：`__TEXT,__text`/`__DATA`/`__BSS` 段 + 段内布局基址与 PE 布局解耦 + `LC_MAIN` 入口桩 | **0.5–1 版本** | `build_macho` 现在 ~90 行；对照 PE/ELF writer 的段/section 处理规模（200–400 行） |
| M2 | macOS 运行库层：BSD syscall（write/exit/mmap/clock/nanosleep/线程）+ 堆/打印/入口全部改用 BSD 号 + 平台分支（目前全走 Win32 IAT） | **2–4 版本** | 参照 v4.232–v4.242 Linux ELF 运行库补齐的历史：约 4 个版本、每个 1–2 个内建/例程；macOS 无现成参考、syscall 号与语义不同（如 mmap 的 flags、线程用 Mach thread vs pthread） |
| M3 | 交叉产出 + CI：Linux 上 `--target macho` 产出 qlmc.macho、macOS runner 上跑回归（`bench.yml` 已有 macos-latest job） | **0.5–1 版本** | 现有 CI 结构 + 需要新夹具/门禁 |
| **合计** | **独立线，4–8 版本**（区间大是因为 M2 无参考实现；建议先做 M1+M2 的 spike（1 版本）验证"能跑 hello"再排全量） | | |

**优先级建议：macOS 放在 Linux 线（§2–§5）之后**。理由：用户当下阻塞的是
Linux 上的 `std/fs`/`std/http`/`std/tls_net`（18/71 实测），而 macOS 目前连
运行库都没有、且没有用户在跑（bench CI 已把它标 unsupported）。

## 7. 验证

| 项 | 结果 |
|---|---|
| 两条静默路已堵 | ✅ macho rc=2 / Darwin-native rc=1，均不产生产物（见 §0） |
| 正常目标不回归 | `--target pe` / `--target elf` / stage-0 Linux native 编译+运行实测正常 |
| ELF 53/71、PE 70/71 实测表 | 由 `build/impl/audit_std.py`（临时脚本）生成，命令见 §1.1 |
| 纯模块四格运行期抽样 | ✅ 7 个纯模块探针四格 stdout 逐字节一致（§1.4） |
| 冷编（stage-0 编新 qlmc，`-o build/impl/qlmc.exe`） | **PASS，5m04.6 s**，6,690,304 字节，md5 `44c7a7175cdd65b06aa8a0799fef86f1` |
| 冷编产物复跑 §1 的 ELF 表 | **53 / 71 编得过、18 编不过，失败集合与热编表逐项相同**（f64/fs/http/httpc_net/kv/logfile/math/net/net-addr/net-core/net-dns/net-reactor/net-udp/net-udp6/park/sse/tls_net/ws）—— 表是冷编口径，不是热编 |
| 冷编产物：macho 拒绝 | `--target macho` **rc=2、无产物**；对照 `--target pe` / `--target elf` 均 rc=0 且产物存在 |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=286 FAIL=0**（含新增的 4 条目标平台门禁断言，全 PASS） |
| 自举不动点（`qlmc_gate` 编自己） | **stage-2 == stage-3 逐字节相同**（md5 `63f024be…`） |
| 文本门禁 | `check_cases --strict` / `check_names` / `check_origin` PASS；`check_docs` 仅 VERSION 未对齐（按分工不动） |

## 8. 待决问题（需要 Lead 拍板，影响后续 1–2 个版本的排法）

1. **`--target native` 在 Windows 上也要禁止吗？** 现状：Windows 上显式
   `--target native` 得到 ELF（交叉编译）。它不是静默陷阱里最严重的
   （Windows 用户默认走 `win`），但语义同样迷惑。本次只按指令堵 Darwin。
2. **A3 条件导入 spike 是否排期？** 它是"跨平台库"的杠杆（§2.3）：
   成立则 fs/net/reactor 都能用"一套源码 + target_os() 分派"；
   不成立则 fs 只能走 A1（编译器内建）或 A2（平台孪生模块 + 用户注入）。
3. **`std/park` 的归类**：它和 `std/park_linux` 是**互为镜像的平台专属模块**
   （一个 PE、一个 ELF），不是缺口。是否把"平台专属模块"在 `std/` 里
   统一命名/登记（如 `_win32` / `_linux` 后缀），避免继续被当成"缺 18 个"？
