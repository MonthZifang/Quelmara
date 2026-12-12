# v4.262 — `tcp_connect` 连不上被当成成功：**两处独立缺陷**

- 日期：2026-12-12
- 版本：v4.262（base `414ee5f` = v4.260）
- 任务：**第一阶段「统一核心」** —— 收掉 `tcp_connect` 失败路径的分叉
  （`07-gaps.md` §7.61 第 ⑤ 条的存根）。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  新夹具 `tests/selfhost/s83_tcp_connect_fail.qma`、`tests/qlmc_test.py`。

## 现象

`tcp_connect` 连一个**没人监听**的本地端口（`127.0.0.1:1`）：

| 格 | rc | stdout | stderr |
|---|---|---|---|
| stage-0 → PE | 1 | `before` + **`10061`** | `quelmara: tcp_connect() failed (fail-fast)` |
| stage-0 → ELF | 1 | `before` | 同一条消息 |
| **qlmc → PE（修前）** | **0** | `before` + **`after` + `80`** | *(空)* |

qlmc 把"连不上"当成了成功：返回一个**没连上的 socket**，调用方继续往下跑，
直到 send/recv 才炸（或者更糟：静默用错连接）。**静默错值**（§4.3）。

这个分叉由**两条互相独立**的缺陷叠成，缺一条都不会是这个症状。

## 缺陷 ①（qlmc）：`_sext32()` 用错操作码

`bootstrap/qlmc/qlmc.qma` 的 `_sext32()` 注释写的是

> `shl 32` / `sar 32` 把低 32 位符号扩展上去

代码发的却是 **`OP_SHR`（逻辑右移，高位补 0）**：

```
_ir_emit(fc, OP_SHL, s1, v, t32, 0)
_ir_emit(fc, OP_SHR, d, s1, t32, 0)     // ← 应该是 OP_SAR
```

对 `SOCKET_ERROR = 0x00000000FFFFFFFF`：左移 32 变 `0xFFFFFFFF00000000`，
**逻辑**右移 32 又变回 `0x00000000FFFFFFFF` —— 等于**什么都没做**。
与 64 位 `-1` 比较永远不等，于是 `connect` 失败被判成功。

**为什么不好发现**：同文件的 `_net_fail_if_neg1` 用的是同一套
`shl` + **`OP_SAR`**，一直是对的；只有 `_sext32` 这一个操作码写错，
而它只被 `_bi_tcp_connect` 的两处（`socket` / `connect`）调用。

**修法**：`OP_SHR` → `OP_SAR`（一个操作码）。

## 缺陷 ②（stage-0）：WSA 错误码打到 **stdout**

`tools/stage0/qlm_native.py` 的 `__net_fail_<tag>` 生成器里：

```python
f = Fn("__net_fail_" + tag)
f.emit("args", [])
if self.platform == "windows":
    err = f.new_v()
    f.emit("winapi", err, "WSAGetLastError", [])
    f.emit("call", None, "__print_i64", [err])   # ← 删掉
```

`__print_i64` 是通用整数打印例程，**硬编码写 fd 1（stdout）**；紧邻的消息
走的是 `emit_write(f, 2, ...)`（stderr，用对了）。这条 `WSAGetLastError`
的值属**诊断码**，应当走 stderr 或不打。

三条独立证据表明它是**调试遗留**（v1.4 IOCP reactor 时期，commit `d769435`）：

1. **同文件 `__read_fail` / `__write_fail` 都只打 stderr + `exit(1)`**，
   而这批 net 例程的注释自述"**与 `__read_fail` 同款**；消息文本区分
   失败步骤，stderr 直接可读"。
2. 这两行在 `if self.platform == "windows"` 里，**ELF 分支没有** ——
   所以 **stage-0 自己的 PE/ELF 就是分叉的**，正是"统一核心"要收的东西。
3. 全仓没有任何测试/夹具依赖 `10061` 出现在 stdout（`net_e2e_test.py` /
   `tcp_connect_e2e_test.py` 只把输出打印出来做诊断，不断言内容）。

**修法**：删掉这 4 行（`if` + `err` + `winapi` + `call`）。删后
`__net_fail_<tag>` 与 `__read_fail` 完全同构，stage-0 的 PE/ELF 首次一致。

## 做法（qlmc 侧）

**不碰任何共享辅助函数**。`_net_fail_if_neg1`（20 个调用点）、
`_net_fail_if_zero`、`_net_fail_if_nonzero` 的失败口径是"自定义退出码 +
什么都不打"（2/3/…/13），改它们会连带影响 socket/bind/accept/recv/udp/
file_* 等一整组内建。本版只对齐 `tcp_connect` 一条（其余留给后续版本），
所以单开一个**只给它用**的出口：

* 新增第 **9** 条保留串 `SID_TCP_CONNECT_FAIL`
  （`"quelmara: tcp_connect() failed (fail-fast)"`，末尾 push，前面的
  SID 一个都不位移）；
* 新增 `_tcp_connect_fail_if(fc, v, okcc, zc)`：按 `okcc` 条件跳到成功标签，
  否则复用 `_bounds_fail_ir`（它本来就是"打一条保留串 + `exit(1)`"的
  公共实现，v4.259 起 map 缺键也在用）；
* `_bi_tcp_connect` 的**三个**失败出口（`getaddrinfo != 0` / `head == 0` /
  `ai` 链表走完）全部换成它，退出码统一从 11/12/13 → **1**，消息与
  stage-0 逐字节相同 —— 复刻 stage-0 把三类失败都汇到 `__net_fail_connect`
  的做法。

## 平台范围：**PE only**

qlmc 的 `--target elf` 目前**没有网络能力**：`tcp_connect` 在 ELF 上撞
v4.236 的 IAT 门禁、**编译期拒绝**（`槽 19 = WSAStartup`）。这是既有能力
缺口（`07-gaps.md` §7.61 同族），不是本版引入的，也不在本版修
（第三阶段才做 ELF 网络）。stage-0 的 native 后端有 POSIX 分支，能跑。

因此 `s83` 只在 `CASES` 里走 PE 差分；`elf_diff.py` 上它会报"能力分叉"
（stage-0 ELF 编得出、qlmc ELF 编译期拒绝），属**已知缺口**。

## 验证

冷编：`python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma
--target win -o build/impl/qlmc.exe` → 成功，**4m57s**，6485504 字节，
md5 `a14c86e158ae`（基线 `4df2b2dba4db` 未覆盖）。

### 1. `s83` 三方一致（核心判据）

```
                 rc   stdout      stderr
qlmc → PE  修前   0   before/after/80   (空)
qlmc → PE  修后   1   before            quelmara: tcp_connect() failed (fail-fast)
stage-0 → PE 后   1   before            同一条
stage-0 → ELF     1   before            同一条（一直如此）
```

**stdout 逐字节相同、stderr 相同、rc 相同** —— 三方统一。

### 2. 真门禁里的"改前必红"

`tests/qlmc_test.py` 的 `CASES` 目前已注册 `s83`。用**基线**编译器跑：

```
[FAIL] tcp_connect_fail: 输出不同 rc 1 vs 0
      stage0=b'before\n'
      qlmc  =b'before\nafter\n80\n'
PASS=206 FAIL=1
```

换**新**编译器：

```
PASS=207 FAIL=0
```

（基线的 206 = 本分支原有 205 + 本夹具新增 2 条断言里的 PE 头那条；
唯一的 FAIL 就是本夹具 —— 这正是"改前必须红"的形态。）

### 3. 正常路径不回归

`tests/tcp_connect_e2e_test.py`（连真监听者：IPv4 直连 / DNS 回退 /
零拷贝收发 / 收超时）：

```
t198 tcp_connect e2e: PASS=7 FAIL=0     ← 改前改后同值
```

### 4. 全夹具 PE 编译

`tests/selfhost/*.qma` **76 个**，失败集合与基线**完全一致**：

```
只有 s50_syscall（PE 上按设计拒绝 syscall）
```

### 5. `tools/stage0/qlm_native.py` 的改动自检

`py_compile` 通过；删的 4 行在 `for tag in (...)` 循环体内、`if` 块边界
完整（只删 `if self.platform == "windows":` 那 4 行，块外内容未动）。

## 为什么一直没被发现

`tests/t198_qlmc_tcp_connect.qma` 的"第 5 组：不存在的域名 → 必须
fail-fast"看起来覆盖了失败路径，但**它是一句空断言** —— 夹具自己的注释
写着：

```
// 这里不能真调（fail-fast 会 exit），所以只验证"合法域名能连上"
// 已经说明 getaddrinfo 被正确调用了。负例由 Python 端单独验证。
print("badhost_neg=1")
```

而 Python 端（`tcp_connect_e2e_test.py`）只 `grep "badhost_neg=1"`，
**从未真正触发过任何失败路径**。于是"连不上"这条最关键的路径
全程零覆盖，两次缺陷叠加活过了十几个版本。

这与 v4.254（`s51_fs` 没进 CASES）、v4.255（`s57_parfor` 只在 stage-0
脚本里）、v4.257（`fs_mkdir` 只覆盖 happy path）是同一族：
**夹具存在，但没覆盖真正的失败路径**。本版的新夹具第一条断言就是
「失败必须 fail-fast」。

## 遗留（不在本版）

1. **其它网络内建仍是自定义退出码**：`socket`/`bind`/`listen`/`accept`/
   `send`/`recv`/`udp_*`/`tcp_listen` 失败时 qlmc 用 2/3/4/5/6/7/8/9/10，
   stage-0 统一 `exit(1)` + 消息。本版只对齐 `tcp_connect` 一条
   （按"一次一版"的节奏），其余留给后续版本；`_net_fail_if_*` 三个共享
   辅助函数一行未动。
2. **qlmc ELF 无网络能力**（`tcp_connect` / `tcp_listen` 等编译期拒绝），
   属第三阶段。
3. `tests/elf_diff.py` 仍然没有接进 CI（v4.260 侦察结论），本版不动。
