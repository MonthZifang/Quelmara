# A64-NET-REPORT —— A64-3a 阻塞 socket 族三端打通 + `_a64_str_off` 未对齐 store 静默错值修复

- 任务：task-116（`helper-goal-418dd742-61`）；目标锚：`goal-418dd742`「三端完整测试」+「所有 bug/缺陷修复」。
- 基线：master **`e4514551`（v5.61.1）**。任务起草时的基线是 `87ebe01c`；完成后已 rebase 到
  `e4514551` 并在新基线上**重跑了全部门禁与 A/B**（本报告数字均为 rebase 后实测）。
  `bootstrap/qlmc/qlmc.qma` 在 `87ebe01c` 与 `e4514551` 之间**逐字节相同**（v5.61.1 只动
  stage-0/tests/docs），所以编译器指纹与"产物只按本改动变化"的结论不受 rebase 影响。
- 工作树 `/root/Quelmara/wt-a64net`，分支 `a64net`。
- 本分支最终编译器（官方冷编链）：`s2 == s3`，md5 **`789a5e15c546495ee68e30c0c1ef1cdf`**，1,785,856 B
  （stage-0 产物 `s1 = 87c59f24…`，11,828,224 B；s2 由 s1 编、s3 由 s2 编）。
- 提交（rebase 后）：`5ca44f58`（fix `_a64_str_off`）→ `1b4c3338`（feat socket 族映射）→
  `172e8b34`（夹具 + 第 11 级门禁）→ `d30fb529`（syscall 闸判据跟新）→ `b7e908a7`
  （gaps 台账 + 本报告）→ `6219e2f1`（报告单一来源修正）→ `f4981fbb`（rebase 后 BACKLOG 重生成）。

## 0. 结论

| 项 | 结果 |
|---|---|
| 新发现问题（P0，静默错值） | A64 上**未按 8 对齐的 8 字节 store** 把地址当值写回（`str x16,[x16]`）。网络 `sockaddr_in.sin_addr`（+4）是第一个暴露点：`bind` 收到 `inet_addr("4.0.96.75")`（栈地址字节）→ `EADDRNOTAVAIL`，无诊断 |
| 修复 | `_a64_str_off` 兜底路径：值在 x16 时把地址就地算进基址 rn（x17），值不动；不可能组合显式 `_a64_fail`。x86-64/PE 发射器一行未动 |
| 能力缺口（A64-3a） | `_a64_sysno` 补 9 个阻塞 socket 族映射；`tcp_listen/connect/accept/send/send_n/recv/recv_to/peer_raw/close`、`udp_open/bind/sendto/recvfrom/recvfrom_to` 在 A64 上可用 |
| 三端判据 | 同一编译器编 `elf` / `arm64`(qemu) / `win`(wine)，TCP 与 UDP 夹具 stdout **逐字节相同**、rc 相同：`tests/a64_net_test.py` **21 通过 / 0 失败 / 0 跳过** |
| A64 执行级全量扫描 | 433 夹具：**DIFF=0 / TIMEOUT=0 / EXEC_ERR=0**；修前 `A64_REJECT` 101 → **92**，`SAME` 248 → **254**（9 项移动，全部是网络夹具，逐条见 §5） |
| x86-64 产物红线 | 509 夹具 × `{ELF, PE}`：**0 changed / 0 回归**（ELF 428 同 + 81 两侧同拒；PE 444 同 + 65 两侧同拒） |
| A64 产物红线 | 509 夹具：251 逐字节相同、0 changed；9 个 `NEW_COMPILES` 全部是网络夹具（预期）；其余 249 两侧同拒 |
| 门禁 | `run_a64_gates.sh` **11 级**（清单 10→11）；自举 `s2==s3`；`qlmc_test` / `check_docs` / `check_cases` / `check_bad` / `backlog_gen --check` 见 §7 |
| 边界 | A64-3b（poll/epoll/eventfd/timerfd）仍**编译期点名拒绝**；`tcp_send_n_to` 仍拒绝；IPv6/多线程网络未覆盖 |

## 1. 缺陷 1（新发现，P0）：A64 未对齐 8 字节 store → 地址当值写回

### 1.1 触发链

`_bi_udp_sin_in`（编译器内建的 sockaddr_in 构造）依次发：

```text
sin = alloc(16)
STORE [sin + 0] = w0            # family(2) | htons(port)<<16，8 字节写
ADDRF pa = sin + 4              # sin_addr 在 +4（非 8 对齐）
STORE [pa] = ipp                # 8 字节写
```

IR 优化把最后两条折成 `STORED imm=4`。A64 发射器 `_emit_ir_a64_stored`
先装值（`_a64_to_reg(SCR2=x16, 值)`）再装基址（`_a64_to_reg(SCR=x17, 基址)`），
而 `_a64_str_off` 在偏移非 8 对齐时走兜底：

```asm
# 修前（/tmp/a64net/buggy_udp.arm64 @ 0x4004a0）
4004a0: ldr  x16, [x28, #0x448]   # 值（ipp）
4004a4: mov  x17, x19             # 基址 sin
4004a8: add  x16, x17, #4         # 地址暂存也用了 x16 —— 值被踩掉
4004ac: str  x16, [x16]           # 把"地址本身"写回 sin+4
```

后果（qemu-aarch64 -strace，修前）：

```text
socket(PF_INET,SOCK_DGRAM,IPPROTO_IP) = 3
bind(3,{sin_family=AF_INET,sin_port=htons(39632),
        sin_addr=inet_addr("4.0.96.75")},16) = -1 errno=99 (Cannot assign requested address)
exit_group(2)
```

`sin_addr` 是栈地址的低 4 字节（`0x4b60_0004` 一类），每次运行不同 ——
**不崩、无诊断、静默错值**。只有 +4 这类非 8 对齐偏移命中；已对齐偏移走
`str xT, [x17, #imm]` 立即数形态，所以历史上没有暴露。

### 1.2 修法

```asm
# 修后（build/a64_net/udp.aarch64.elf @ 0x4004a4）
4004a4: mov  x17, x19
4004a8: add  x17, x17, #4        # 地址就地算进基址寄存器 rn
4004ac: str  x16, [x17]          # 值保持不动
```

规则：`rs == A64_SCR2(x16)` 时把地址就地加到 `rn`；`rs == rn == x16` 是
现有调用点不可能出现的组合，显式 `_a64_fail`（宁可编译期报内部错误，也不
静默错值）。x86-64 / PE 发射器不受影响（本函数只服务 A64）。

修后同一夹具：

```text
bind(3,{sin_family=AF_INET,sin_port=htons(39632),sin_addr=inet_addr("0.0.0.0")},16) = 0
sendto(4,"req-1",5,0,{sin_family=AF_INET,sin_port=htons(39632),sin_addr=inet_addr("127.0.0.1")},16) = 5
recvfrom(3,...) = 5
```

### 1.3 爆炸半径（是否还有别的代码会踩）

`OP_STORED` 的 8 字节值 + 非 8 对齐偏移是唯一入口。508 个夹具的 A64 产物
A/B（§6）里 **0 changed**：现有夹具没有这种形状，本轮之前只有编译器手写的
`sockaddr_in` 会发出来（也因此这条 A64 静默错值直到 A64-3a 才暴露）。
`_emit_ir_a64_load8d/store8d/loadd/storex` 用的是 x13/直接基址形态，不在此列。

## 2. 缺陷 2（能力缺口）：A64 内部 socket 系统调用号未分叉

`--target arm64` 的 target 轴仍是 ELF，`tcp_*`/`udp_*` 内建统一走
`_elf_syscall*`，而编号是 x86-64 的；A64 发射器把同号写进 `x8` —— 同一编号在
AArch64 上是另一个系统调用。v5.61 的 `_a64_syscall_gate` 因此把整族
**编译期点名拒绝**（不静默错值），但能力缺口一直在。

本轮在 `_a64_sysno` 补 9 个映射（参数布局与 x86-64 相同；`OP_SYSARG` 槽序
由 A64 发射器装进 x0..x5）：

| 用途 | x86-64 | AArch64 | 调用方内建 |
|---|---:|---:|---|
| socket | 41 | **198** | tcp_listen / tcp_connect / udp_open |
| bind | 49 | **200** | tcp_listen / udp_bind |
| listen | 50 | **201** | tcp_listen |
| accept | 43 | **202** | tcp_accept |
| connect | 42 | **203** | tcp_connect |
| getpeername | 52 | **205** | tcp_peer_raw |
| sendto | 44 | **206** | tcp_send / tcp_send_n / udp_sendto |
| recvfrom | 45 | **207** | tcp_recv / udp_recvfrom |
| setsockopt | 54 | **208** | tcp_recv_to / udp_recvfrom_to（SO_RCVTIMEO） |

**仍拒绝（A64-3b，闸不放松）**：

| 族 | 为什么不能只换号 |
|---|---|
| `poll` → `ppoll(73)` | timeout 是 `timespec` 而不是毫秒；`pollfd` 语义同，但调用约定要额外 sigmask/sigsetsize。受影响内建：`tcp_send_n_to` |
| `epoll_create1(291→20)` / `epoll_ctl(233→21)` / `epoll_wait(232→epoll_pwait 22)` | `struct epoll_event` 在 AArch64 上是 **16 字节、data@+8**；x86-64 是 packed **12 字节、data@+4**。`epoll_wait` 在 AArch64 上只有 `epoll_pwait` 6 参形态 |
| `eventfd2(290→19)` / `timerfd_create(283→85)` / `timerfd_settime(286→86)` | 与 epoll 同批（reactor 地基），本轮不混进来 |

`tcp_recv_to` / `udp_recvfrom_to` **不**走 poll（ELF 路径用
`setsockopt(SO_RCVTIMEO)`），所以随 setsockopt 映射一起可用 —— 两个夹具里都有
"超时收返回空串"的判据。

## 3. 夹具与判据

| 文件 | 覆盖 |
|---|---|
| `tests/a64_net_tcp.qma` | 自包含 loopback：listen → connect → accept → 双向 send/recv → `tcp_send_n`（`str_ptr` 裸指针）→ `tcp_peer_raw`（只钉 family=2 与 IP=127.0.0.1，端口是 ephemeral 不可断言）→ `tcp_recv_to` 超时 → 按 client/accepted/listener 顺序 close（服务端口不落 TIME_WAIT，可连续跑三端） |
| `tests/a64_net_udp.qma` | 两个 UDP socket：srv bind 固定端口，cli `udp_sendto`（ip 是**按值整数** 16777343 = 127.0.0.1，v3.44 起的约定）→ `udp_recvfrom` 两包 → `udp_recvfrom_to` 超时 |
| `tests/a64_net_gate.qma` | 负控：`tcp_send_n_to`（poll 族）在 A64 上必须 rc=2、stderr 点名 A64-3、**不产生产物**；ELF 端必须能编过（证明内建本身好） |
| `tests/a64_net_test.py` | 同一编译器编三端；stdout+rc 逐字节；A64 容器层（e_machine=183）；qemu/wine 缺失 SKIP 写原因；`--no-qemu` 只跑编译/容器/负控 |

预期输出（TCP）：

```text
fds-ok=true
c2s=4:ping
s2c=9:pong:ping
sendn=5:raw-6
peer=true
recv-to-empty=0
tcp-ok
```

## 4. 三端实测（编译器 `789a5e15`）

`python3 tests/a64_net_test.py --qlmc build/qlmc.exe`：

```text
== tcp（tests/a64_net_tcp.qma） ==
  [PASS] tcp: elf 编译 / arm64 编译 / win 编译
  [PASS] tcp: A64 容器 —— e_type=3 e_machine=183 e_entry=0x400078
  [PASS] tcp: arm64 stdout 逐字节 —— elf rc=0 86B / arm64 rc=0 86B
  [PASS] tcp: arm64 退出码一致
  [PASS] tcp: win stdout 逐字节 —— elf rc=0 86B / win rc=0 86B
  [PASS] tcp: win 退出码一致
== udp（tests/a64_net_udp.qma） ==
  …… 同上 6 项，elf rc=0 60B / arm64 rc=0 60B / win rc=0 60B
== 负控（tests/a64_net_gate.qma） ==
  [PASS] gate: elf 仍可编
  [PASS] gate: arm64 rc=2 / 点名 A64-3 / 点名 poll / 不产生产物
汇总：21 通过 / 0 失败 / 0 跳过
```

`win` 端经 wine（Linux）实测同一输出；A64 端经 `qemu-aarch64` 实测。

## 5. A64 执行级全量扫描（`tools/dev/a64_exec_sweep.py`，433 夹具）

同一份夹具、同一台机器，分别用 master 编译器（`0a3e920a`，由其自身源码冷编的
ELF 编译器，保证与 master 源码一致）与本分支编译器（`789a5e15`）各扫一遍：

| 状态 | master 编译器 `0a3e920a` | 本分支 `789a5e15` |
|---|---:|---:|
| SAME | 248 | **254** |
| ENV_DIFF（非红） | 2 | 2 |
| A64_REJECT | 101 | **92** |
| ELF_REJECT | 0 | 0 |
| SKIP_BOTH | 81 | 81 |
| SKIP_TIMEOUT | 1 | 4 |
| **DIFF / TIMEOUT / EXEC_ERR** | **0 / 0 / 0** | **0 / 0 / 0** |

逐项移动（9 项，全部是网络夹具，无第三类）：

| 夹具 | 移动 | 归因 |
|---|---|---|
| `a64_net_tcp` / `a64_net_udp`（本轮新增） | A64_REJECT → SAME | 新夹具，三端已对拍 |
| `selfhost/s107_udp_loopback` | A64_REJECT → SAME | UDP 族映射 |
| `selfhost/s83_tcp_connect_fail` | A64_REJECT → SAME | TCP 族映射（失败路径 rc 两侧一致） |
| `t61_udp` / `t192_qlmc_udp_send` | A64_REJECT → SAME | UDP 族映射 |
| `t186_qlmc_tcp` / `t187_qlmc_peer` / `t188_qlmc_udp` | A64_REJECT → SKIP_TIMEOUT | 夹具等外部 Python client，单跑两侧都阻塞 → **SKIP_TIMEOUT 不是红** |

（起草时的一次旧口径扫描里 `t150/t153/t155` 曾因并发负载下的编译超时出现
A64_REJECT/SKIP_BOTH 假象；rebase 后的正式扫描中这两台编译器各 433 例全部
SAME，无误报，故不再列入本表。）

## 6. x86-64 / A64 产物红线（509 夹具 × 3 目标，同一 cwd）

对 `bench/speed/quelmara` + `tests` + `tests/selfhost` + `examples` 共 509 个
`.qma`，用同一源码分别以 master 源码自编的 ELF 编译器与本分支编译器产物逐字节比：

| 目标 | SAME（逐字节） | CHANGED | 两侧同拒 | 新编译通过 |
|---|---:|---:|---:|---:|
| `--target elf` | **428** | **0** | 81 | 0 |
| `--target win` | **444** | **0** | 65 | 0 |
| `--target arm64` | **251** | **0** | 249 | **9** |

9 个 A64 `NEW_COMPILES` 全部是本轮打通的网络夹具：`a64_net_tcp`、`a64_net_udp`、
`t61_udp`、`t186_qlmc_tcp`、`t187_qlmc_peer`、`t188_qlmc_udp`、`t192_qlmc_udp_send`、
`selfhost/s107_udp_loopback`、`selfhost/s83_tcp_connect_fail`。没有一项旧产物改变。

## 7. 门禁与自举

### 7.1 `run_a64_gates.sh` 11 级（本分支编译器 `789a5e15`）

```text
== 汇总：11 PASS / 0 FAIL / 0 SKIP ==（总耗时 122.96s）
  a64_mem        41 通过 / 0 失败 / 0 跳过
  a64_arch       22 通过 / 0 失败
  a64_prologue    5 通过 / 0 失败 / 0 跳过
  gfx            25 通过 / 0 失败 / 1 跳过
  ucore_parity   10 通过 / 0 失败
  a64_str2int    48 通过 / 0 失败 / 0 跳过
  toml_serial    64 通过 / 0 失败
  a64_f64        44 通过 / 0 失败 / 0 跳过
  a64_exec      254 SAME / 0 红（85 SKIP 为 A64_REJECT/SKIP_*）
  a64_bss_align  40 通过 / 0 失败
  a64_net        21 通过 / 0 失败 / 0 跳过   ← 本轮新增（第 11 级）
```

`a64_exec` 第一段 `tests/a64_syscall_gate_test.py` 本轮同步改为
**13 通过 / 0 失败**（socket 族可编 + poll/epoll 仍点名拒绝 + 时间/裸 syscall
不误伤）。第一轮门禁曾因该测试仍断言"网络必须被拒"而红 —— 已按 A64-3a 现状
更新判据（不是放宽：poll/epoll/eventfd/timerfd 的拒绝判据保留并新增探针）。

### 7.2 其它门禁

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py`（PE+ELF 双格，`--qlmc build/qlmc.exe`） | **779 通过 / 0 失败**（rc=0；含 `-j1` vs `-j4` 产物逐字节） |
| `tools/dev/check_docs.py` | PASS（无过期断言 / 索引完整 / 数字单一来源） |
| `tools/dev/check_cases.py --strict --max-gap 108` | PASS（缺口 108 ≤ 基线 108） |
| `tools/dev/check_bad.py` | PASS（110 个负向用例两侧按预期编不过，41 条两侧同文） |
| `tools/dev/backlog_gen.py --check` | PASS（`--write` 重生成，手改 0 行） |
| `tools/dev/backlog_status.py` | PASS（314 条任务行，五元组/状态/去重全成立） |
| 自举不动点 | stage-0 → `s1 87c59f24` → `s2 789a5e15` → `s3 789a5e15`，**s2==s3** |

## 8. 未覆盖边界（如实）

1. **A64-3b 未做**：poll→ppoll 的 timespec 布局、epoll 的 16 字节事件布局、
   `epoll_pwait` 6 参形态、eventfd/timerfd。`epoll_*`/`eventfd_*`/`timerfd_*`
   与 `tcp_send_n_to` 在 `--target arm64` 上仍是 rc=2 点名拒绝（不静默）。
   因此 `std/net/reactor_linux`（epoll reactor）在 A64 上仍不可用。
2. **IPv6 未测**：`tcp_listen6`/`udp_sendto6` 复用同一批 socket 调用（sockaddr_in6
   布局 AArch64/x86-64 相同），但没有在 qemu 里实测 `::1` 回环（本机 IPv6 环境
   不作保证）。
3. **多线程网络未测**：A64 线程/`spawn` 运行库仍是缺口；`std/net` 的多线程
   reactor 不在本轮判据内。
4. **DNS**：`std/net/dns` 依赖 UDP 内建，理论上 A64 现在可编，但真实 DNS/网络
   环境不可控，未纳入门禁。
5. **夹具端口固定**（39631 TCP / 39632 UDP / 39633 负控），一次性运行；三端
   顺序跑不会冲突（被动关闭一侧不落 TIME_WAIT），但同时跑多份本测试会争用端口。
6. `a64_net_*.qma` **不进** `tests/qlmc_test.py` 的 CASES（网络夹具不适合在
   并发差分套件里跑），由 `tests/a64_net_test.py` 与 `run_a64_gates.sh` 第 11 级
   承接；`check_cases` 缺口从 105 → 108（= 基线 108，棘轮仍 PASS，零余量）。

## 9. 复跑命令

```bash
cd /root/Quelmara/wt-a64net

# 1) 编译器（官方冷编链）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/chain/s1.exe
wine /tmp/chain/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/chain/s2.exe
wine /tmp/chain/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/chain/s3.exe
cmp /tmp/chain/s2.exe /tmp/chain/s3.exe && md5sum /tmp/chain/s{2,3}.exe   # 789a5e15…

# 2) 三端网络判据
python3 tests/a64_net_test.py --qlmc build/qlmc.exe

# 3) 第 11 级门禁（含本项）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/g

# 4) A64 执行级全量扫描
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 6 --json-out /tmp/sweep.json

# 5) 台账/文档
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/backlog_gen.py --check
```

### 7.3 `qlmc_test` 原始汇总行

```text
----------------------------------------------------
779 通过 / 0 失败
EXIT=0
```

`qlmc_test` 跑的是 PE（wine）+ ELF 双格差分（stdout/rc/stderr 三判据），
本轮两个编译器在 x86-64 侧产物逐字节相同（§6），所以它同时充作
"改动没有碰 x86-64 语义"的执行级证据。
