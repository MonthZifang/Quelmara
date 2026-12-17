# A64-EPOLL-REPORT —— A64-3b：epoll / eventfd / timerfd / poll 三端打通

- 任务：`task-123`；目标锚 `goal-418dd742`「三端完整测试」+「所有 bug/缺陷修复」。
- 分支：`a64epoll`（基于 master `830f023c`；合入提交 `14e25f59`）。
- 分支内提交：`d64ec61e`（feat 三端打通）→ `51446bd5`（台账/平台文档同步 + 生成器刷新）。
- 写域：`bootstrap/qlmc/qlmc.qma`、`std/net/reactor_linux.qma`、`tests/a64_epoll_test.py`、
  `tests/a64_net_gate.qma`、`tests/a64_net_test.py`、`tests/a64_syscall_gate_test.py`、
  `tools/dev/run_a64_gates.sh`、`docs/03-stdlib.md`、`docs/07-gaps.md`、`docs/10-platforms.md`。

## 0. 结论

| 项 | 结果 |
|---|---|
| 系统调用号 | `_a64_sysno` 补 7 个：`poll→ppoll 73`、`epoll_create1 20`、`epoll_ctl 21`、`epoll_wait→epoll_pwait 22`、`eventfd2 19`、`timerfd_create 85`、`timerfd_settime 86` |
| `epoll_event` ABI | A64 = **16 B**（events 4 + data 8，步长 16）；x86-64 = 12 B。新增 `_epoll_ev_bytes()` / `_epoll_ev_data_off()` 按 arch 返回，替换 4 处硬编码 |
| `epoll_wait` | A64 走 `epoll_pwait`（6 参：epfd/events/maxevents/timeout/sigmask=0/sigsetsize=8） |
| `poll` | A64 走 `ppoll`（5 参）：毫秒→`struct timespec*`，`tmo < 0` → `NULL` |
| 判据 | `tests/a64_epoll_test.py`：**10 通过 / 0 失败 / 0 跳过**（内嵌夹具，elf vs arm64 qemu 逐字节 + win 负控） |
| 核心断言 | **两条事件同轮返回**且 data 各自正确——步长错一位只测一条事件发现不了 |
| 负控 | win 目标必须编译期诊断；两条旧负控改正控：`a64_net_gate.qma`（poll 真发数据）、`a64_syscall_gate_test.py`（poll/epoll 探针 A64 必须能编） |
| 门禁 | `run_a64_gates.sh` 显式接线第 **12** 级 `a64_epoll` |
| 自举 | 冷编 `s2 == s3`（分支内 `0fa577d1`）；x86-64/PE 产物 0 变化；A64 6 项 `NEW_COMPILES` |

## 1. 两个 ABI 坑

### 1.1 `epoll_event` 步长

x86-64 的 `struct epoll_event` 是 packed 12 B（4 B events + 8 B data，总步长 12）；
A64 是 16 B（4 B events + 4 B padding + 8 B data）。qlmc 在 4 个地方硬编码了
12/4，A64 上：

- 内核按 16 B 步长写两个事件 → 第二个事件的 `data` 被写到第一个的 padding 之后，
  用户读到错位；
- 只测一条事件时，第一条 `data` 恰好正确（events 4 + data 紧跟 8），**测不出来**。

所以判据必须"两条事件同一轮返回、两条 data 都对"。`tests/a64_epoll_test.py`
的主用例就是这么写的：一次注册两个 fd、都就绪、一次 `epoll_wait` 收两条。

### 1.2 `epoll_pwait` / `ppoll` 的参数个数

- `epoll_wait(epfd, events, maxevents, timeout)` 是 4 参；A64 没有 `epoll_wait`，
  `epoll_pwait` 是 6 参（多 `sigmask` 与 `sigsetsize`）。qlmc 的 `_elf_syscall6`
  在 A64 分支补 `x4=0`、`x5=8`。
- `poll(fds, nfds, timeout_ms)` 是 3 参；A64 走 `ppoll(fds, nfds, timespec*, sigmask, sigsetsize)`
  5 参。毫秒转 `struct timespec{sec,nsec}` 落在栈上；`tmo < 0` 表示无限等待，
  传 `NULL` 而不是 `{-1,-1}`。

## 2. 夹具与判据

`tests/a64_epoll_test.py`（346 行）内嵌夹具，覆盖：

1. `epoll_create1` + `epoll_ctl(ADD)` + `epoll_wait` 两事件同轮（核心断言）；
2. `eventfd` 写入/读出与 EAGAIN；
3. `timerfd_create` + `timerfd_settime` 到期可读；
4. `poll` 超时与就绪两条路径；
5. 三端：同一编译器编 `elf` / `arm64`(qemu) / `win`(wine)，stdout 逐字节、rc 相同；
6. 负控：`win` 目标对 epoll 族必须编译期诊断（不支持即点名，不静默）。

## 3. 影响面

- x86-64/PE：`bootstrap/qlmc/qlmc.qma` 的改动全部在 `_a64_*` 分支/按 arch 分派的
  辅助函数里，x86-64 发射器一行未动 → ELF/PE 产物 0 变化（分支内已核对）。
- A64：6 项 `NEW_COMPILES`（原本编译期拒绝的 epoll/eventfd/timerfd/poll 夹具），
  其余 A64 产物逐字节不变。
- `std/net/reactor_linux.qma` 的事件布局注释同步（平台文档 `docs/10-platforms.md` §2.2）。

## 4. 门禁

见 `docs/versions/v5.62.0/CHANGELOG.md` §五。本分支自带判据：
`python3 tests/a64_epoll_test.py --qlmc build/qlmc.exe`（需 qemu-aarch64；缺 qemu 时
只到编译/容器/负控层并记 SKIP，不冒充 PASS）。