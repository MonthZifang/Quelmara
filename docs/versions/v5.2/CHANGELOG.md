# v5.2 — qlmc ELF 后端补 IPv4 TCP 裸 syscall —— Linux 上能写服务端/客户端

> **版本号说明**：原定 v4.323，因 v5.0（类型系统 BREAKING）与 v5.1 先落地，改号为 v5.2。

- 日期：2026-12-13
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tests/selfhost/s108_tcp_loopback.qma`（新）、
  `tests/qlmc_test.py`、`tools/dev/check_builtin_arity.py`

## 一、内建（全部只走 x86-64 Linux 裸 syscall；PE 原 IAT 路径不动）

`tcp_listen` / `tcp_listen6`（双栈，额外解锁 `import std.net`）/ `tcp_connect` /
`tcp_accept` / `tcp_send` / `tcp_send_n` / `tcp_send_n_to` / `tcp_recv` / `tcp_recv_to` /
`tcp_peer_raw` / `tcp_close`

**syscall**：socket 41、connect 42、accept 43、sendto 44、recvfrom 45、bind 49、listen 50、
getpeername 52、close 3、poll 7、setsockopt 54

**16 个新函数**（`_lower_tcp_elf` + `_bi_tcp_*_elf` 整批委托）——
`_lower_builtin` 只加**一个 SIMD 式入口**，避开 `SLOT_TEMP=416`。

### 语义

- `tcp_send_n_to` 用 `poll(POLLOUT)` 先等可写（**超时返回已发数，不 fail-fast**）
- `tcp_recv_to` 超时/出错**返回空串**
- 其余失败 exit 码与 qlmc PE 一致（listen 2/3/4、accept 5、recv 6、send 7、send_n 8）
- `tcp_connect` 失败：close + `quelmara: tcp_connect() failed (fail-fast)` + exit 1
  （与 stage-0 **逐字节同**）
- **域名/非字面量：exit 2** + `quelmara: tcp_connect() on ELF requires an IPv4 dotted-decimal literal (DNS not supported)`
  —— **诚实能力边界，非静默**

## 二、门禁（写进 `tests/qlmc_test.py`，不是"看一眼"）

`irdump s108 main --target elf`：**`CALLIAT=0`**；
SYSCALL = close 3 ×4, poll 7 ×1, socket 41 ×2, connect 42 ×1, accept 43 ×1,
sendto 44 ×4, recvfrom 45 ×5, bind 49 ×1, listen 50 ×1, setsockopt 54 ×1
（+clock_gettime 228 ×2 from `wall_ms`）。**断言 `need={3,7,41,42,43,44,45,49,50,54}`。**

另加 `peer_raw` 专项 irdump：`CALLIAT=0` 且含 `{41,42,52}`。
正例：`std/net.qma`、`std/net/addr.qma` 的 `-lib --target elf` rc=0 **有产物**。

## 三、错误路径实跑（ELF，最终冷编产物）

| 场景 | 结果 |
|---|---|
| connect `127.0.0.1:1` | rc=1，stdout 只到 before，**stderr 三格一致**（stage-0/q-PE/q-ELF） |
| `tcp_connect("localhost", …)` | **rc=2，stderr 明说 DNS 不支持**（stage-0 native 是 rc=1 泛化消息） |
| 无效 fd：recv / send / send_n / accept | rc=6 / 7 / 8 / 5，**q-PE 完全相同** |
| 同端口 listen 两次 | rc=3，不打印 after |
| `tcp_recv_to(200ms)` 无数据 | 空串，**实测等待 204/205 ms**（3 次），不挂死 |
| `peer_raw` | 20B、family=2、127.0.0.1；关掉的 fd → family=0 **不 fail-fast**；`listen6`+v4 客户端 → family 归一化 23、`::ffff:127.0.0.1` |

## 四、PE 侧零改动（**双重证据**）

1. `git diff --numstat -- bootstrap/qlmc/qlmc.qma` = **793 插入 / 0 删除**
2. **更强的产物级证据**：用「HEAD 源冷编的 qlmc」与「本版冷编的 qlmc」各编一次 **PE**，
   **逐字节相同**：fib 6144、s1_basics 6656、s107 8704、s108 10240、t167 17408 B

> 为此专门把新保留串改成 `_cur_target()==1` 时**条件 push** ——
> 保留串无条件进每个产物，否则**所有 PE 产物会 +79 B**。

## 五、验收

| 判据 | 结果 |
|---|---|
| 四格 `s108` | stdout md5 **`08c17ac2…`**（63 B）、rc 全 0 |
| `qlmc_test` | **PASS=317 FAIL=0**（含 6 条新断言） |
| `std -lib` | **72/72**（73 模块，`park_linux` 平台排除） |
| `bootstrap --strict` | **[2] 103/103**（+1 平台跳过）+ **[3] 不动点 PASS 9.1 s** |
| `parallel_j4_gate --runs 100` | **100/100** |
| **`elf_diff`** | **PASS=132 / SKIP=1 / KNOWN-RED=1 / FAIL=0**（134 例）—— **KNOWN-RED 只剩既有 `s22_f64print`**；`sendtimeout` / `tcp_connect_fail` 转绿后已按**棘轮**删除 |
| 文本门禁 | 全 PASS |

> `[2]` 是 **103** 不是 101：主线 v4.322 已 +`s107`，本版再 +`s108`。

## 六、能力边界（如实登记）

1. ELF `tcp_connect` **只收 IPv4 点分字面量**（域名 / IPv6 字面量 exit 2）
2. **UDP IPv6 仍编译期拒绝**；`tcp_listen6` 只是双栈监听
3. stage-0 native 的 `tcp_peer_raw` 仍发 winapi `getpeername`（**Linux 编不出**），
   所以该内建**放不进四格夹具** → 用 qlmc ELF 专项探针 + irdump 门禁单独钉
   （已写入 `s108` 头注释与 `07-gaps §7.61`）

## 七、一过性 flake（如实登记）

首次 full `qlmc_test` 与 `parallel_j4_gate`/coverage **并发**时出现过 1 条瞬时 FAIL
（未留完整日志，无法定位）；随后**两次独立 full run 均 PASS=317 FAIL=0**，最终验收采用后者。
夹具超时上界沿用 UDP 的 100..3000 ms。
