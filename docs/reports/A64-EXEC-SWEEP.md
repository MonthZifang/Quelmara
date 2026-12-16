# A64-EXEC-SWEEP —— A64 执行级全量差分扫描（qlmc ELF vs qlmc arm64）

- 任务：task-94（`helper-goal-418dd742-39`）；目标锚：`goal-418dd742` 的「在三端进行完整的测试」+「所有 bug/缺陷全部修复」。
- 分支：`a64sweep`（基于 master `ee77df2f`）；工具：`tools/dev/a64_exec_sweep.py`。
- 扫描时编译器：`/root/Quelmara/Quelmara/build/qlmc.exe`，md5 `90fd904bc15e3fae1708fce7ddf0842b`，
  1,778,176 B（19:56 构建，master `42c9bb82` 合入 b66fix 之后的官方产物；扫描时 master 已到
  `21ae2836`，期间 `bootstrap/qlmc/qlmc.qma` 未变）。
- 环境：Linux x86_64 / 24 逻辑核（Xeon D-1581）/ qemu-aarch64 10.2.1；扫描期间 loadavg 5–8
  （团队并行门禁在跑，只影响耗时不影响判据）。
- 语料：**420** 个夹具 = `tests/*.qma` 283 + `tests/selfhost/*.qma` 118 + `examples/*.qma` 19。
- 原始明细：`/tmp/a64sweep/full3.json`（正式）、`/tmp/a64sweep/full2.json`（同判据复跑）、
  逐用例日志 `/tmp/a64sweep/work3/<用例>/`。

## 0. 结论（先看这里）

| 状态 | 数量 | 含义 |
|---|---:|---|
| `SAME` | **238** | rc 相同 + stdout 逐字节相同（A64 执行语义与 x86-64 ELF 一致） |
| `SAME_TS` | 0 | 仅 ISO 时间戳不同（归一化后相同） |
| `DIFF` | **8** | rc 或 stdout 不同，且双跑稳定（逐条归因见 §4） |
| `NONDET` | 0 | 双跑不稳定（墙钟/调度噪声） |
| `ENV_DIFF` | **2** | rc 相同、仅环境 API 输出不同（`cores()`、裸 `syscall()`；不是 PASS，逐条列 §4.6） |
| `A64_REJECT` | **86** | ELF 编得出、A64 编不出（已登记的 A64 能力缺口，分类见 §3.2） |
| `ELF_REJECT` | 0 | 反方向分叉（无） |
| `SKIP_BOTH` | **81** | 两侧都编不出（平台专属夹具；分类见 §3.3） |
| `SKIP_TIMEOUT` | 0 | 两侧都超时 |
| `TIMEOUT` | **5** | 只有一侧超时（逐条归因见 §4） |
| `EXEC_ERR` | 0 | 一侧产物无法执行 |
| **合计** | **420** | `238+0+8+0+2+86+0+81+0+5+0 = 420` |

**三句话结论**：

1. **执行级覆盖首次成规模建立**：238 个夹具在 A64 与 x86-64 ELF 上**执行结果逐字节相同**
   （其中 226 个此前没有任何执行级 A64 判据；12 个是 `tests/a64_*.qma` 精选夹具）。
2. **扫出 1 类真缺陷（3 个族、4 个夹具）**：qlmc 的 lowering 期内部系统调用**沿用 x86-64 编号**，
   `--target arm64` 只换了发射器、没有换号 —— `sleep_ms` 变成 `unlinkat`、`wall_ms` 变成 `mlock`、
   `thread_yield` 变成 `dup3`、`file_size/read_text/write_text` 变成"未知系统调用"。**进程不崩、
   无诊断、结果静默错**（sleep 不睡、墙钟返回 0、文件 I/O 读写失败）。
   `docs/reports/GFX-TITLE-REPORT.md:211` 已在侦察中看到 `sleep_ms` 这一条，但**未修、未登记进 gaps、无门禁**；
   本报告补齐整族清单与执行级证据。
3. **9 个网络类夹具是同一根因的另一面**：A64 能编出 `tcp_*`/`udp_*`/`epoll_*`，但运行时执行的是
   错误系统调用（`socket(41)`→`pivot_root`、`sendto(44)`→`fstatfs`…），`_net_fail_if_neg_elf`
   随即**无消息 `exit(2)`**；服务端型夹具则表现为"ELF 阻塞 / A64 立即退出"。
   这是已登记的 A64-3 能力缺口，但**缺少编译期闸**（能编 ≠ 能跑），建议修法见 §6。

## 1. 为什么需要这个工具

三端的执行语义门禁此前只有两条：

- `tests/qlmc_test.py`：stage-0 PE vs qlmc PE（700+ 用例）；
- `tests/elf_diff.py`：stage-0 native vs qlmc `--target elf`（302 用例）。

A64 侧只有 `tools/dev/run_a64_gates.sh` 的 **8 级精选清单**（`a64_mem` 41、`a64_arch` 22、
`a64_prologue` 5、`gfx` 25、`ucore_parity` 10、`a64_str2int` 48、`toml_serial` 64、`a64_f64` 44），
以及 `a64_hello/fib/iface` 几个脚本。而 task-91 报告 §5.2 实测 **253/420 个夹具能产出 A64 产物** ——
其中绝大多数**从未在 qemu 下执行过**。"能编"不等于"跑对"，本轮正是靠执行才发现上面的静默错值。

本工具不要求夹具注册、不复用精选清单：`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`
全量扫，同一份源码、同一个 qlmc，编两格、跑两格、逐字节比。

## 2. 方法与口径

### 2.1 两格

| 格 | 编译 | 执行 |
|---|---|---|
| ① ELF | `qlmc build <src> --target elf -o q.elf` | 本机 `execve` |
| ② A64 | `qlmc build <src> --target arm64 -o q.a64` | `qemu-aarch64` |

硬判据：**stdout 逐字节相同（ISO 带日期时间戳归一化后）+ 退出码相同**。时间戳归一化复用
`tests/qlm_stdout_norm.py` 的 `compare_stdout`（与 `elf_diff` / `diff_sweep` 同一份表，
不新写第二份）。stderr 不是契约（wine/qemu 噪声、诊断文本格式本就可以不同）。

### 2.2 状态机（不合并、不冒充）

- 编译期：两侧都编不出 → `SKIP_BOTH`；只有 A64 编不出 → `A64_REJECT`；只有 ELF 编不出 → `ELF_REJECT`。
- 运行期：单侧超时（重试 1 次后仍超时）→ `TIMEOUT`；两侧都超时 → `SKIP_TIMEOUT`；
  一侧无法执行 → `EXEC_ERR`；rc+stdout 同 → `SAME`；仅时间戳不同 → `SAME_TS`。
- 不同 → **双跑复核**：任一侧两次输出不同 → `NONDET`（环境噪声，不计红）；
  双跑稳定 + rc 相同 + 源码命中 `ENV_MARKERS`（`cores()`/`now_ns`/`args()`/`syscall(` 等）
  → `ENV_DIFF`（归因到环境，**不是 PASS**，逐条列证据）；否则 → `DIFF`（红）。

退出码：无 `DIFF/TIMEOUT/EXEC_ERR` = 0；有 = 1；缺 qlmc/wine/qemu 或无夹具 = 2。

### 2.3 运行目录与污染隔离

- 默认 `--cwd isolated`：每个用例一个独立空目录（两侧共用同一路径，跑前清空）——
  避免"前一侧写文件污染后一侧"，也避免"打印 cwd 的夹具因两侧路径不同而假 DIFF"。
- `--cwd root`：两侧都在仓库根跑（与 `elf_diff`/`diff_sweep` 同口径），用于**相对路径文件 IO
  夹具**复核。**该模式会按夹具自己的相对路径写/删文件，只能在一份可丢弃的仓库副本里用。**
  （本轮在旧工作树上做整量 root 扫描时，工作树目录在扫描中途被清空，原因未定位；工具自身
  只对 `ROOT` 做读取、不删 `ROOT`。因此正式数字只采用 isolated 全量 + §4.3 的 8 个文件 IO
  夹具 root 复核，并在 `/tmp` 副本口径复验。）
- 编译（两格）统一在仓库根跑，源码路径用相对路径（与既有测试脚本一致）。

### 2.4 判定自测（门禁自己也要被门禁）

`python3 tools/dev/a64_exec_sweep.py --self-test` 用伪造结果钉住 12 条判据：
两侧都编不出、单向能力分叉、rc 不同、stdout 不同、纯时刻不归一化（必须 DIFF）、
时间戳归一化、双侧/单侧超时、无法执行。**12 通过 / 0 失败**（本轮实跑）。

## 3. 全量结果

### 3.1 总表

```
=== A64 执行级差分扫描：420 个夹具，-j6 ===
SAME          238
DIFF            8
ENV_DIFF        2
A64_REJECT     86
SKIP_BOTH      81
TIMEOUT         5
合计          420（47.1s）
```

- 两次独立全量运行（`full2`/`full3`）计数**完全一致**（238/8/2/86/81/5），耗时 53.3 s / 47.1 s。
- 按目录分布（SAME/DIFF/ENV_DIFF/A64_REJECT/SKIP_BOTH/TIMEOUT）：

| 目录 | SAME | DIFF | ENV_DIFF | A64_REJECT | SKIP_BOTH | TIMEOUT |
|---|---:|---:|---:|---:|---:|---:|
| `tests/*.qma`（283） | 148 | 4 | 0 | 65 | 62 | 4 |
| `tests/selfhost/*.qma`（118） | 86 | 4 | 1 | 17 | 9 | 1 |
| `examples/*.qma`（19） | 4 | 0 | 1 | 4 | 10 | 0 |

### 3.2 `A64_REJECT` 分类（86）

诊断文案是 A64 后端的**点名拒绝**（不是崩溃），逐类计数：

| 拒绝点 | 数量 | 归属 |
|---|---:|---|
| `RT_32` = `RT_SPAWN_ELF`（ELF 原生 spawn/clone） | 27 | A64 无线程（块 6/8，文档已登记） |
| `RT_24` = `RT_MEMCHR` | 22 | A64 块 6 未落地（文档登记） |
| `RT_34` = `RT_NOWN`（单调墙钟/now） | 16 | A64 块 8 未落地（文档登记） |
| `opcode 81` = `OP_XMMLD`（SSE 搬运） | 9 | A64 SIMD 块 9 未实现（文档登记） |
| `print` 只支持 TY_STR/TY_INT/TY_BOOL（TY=6/8） | 3 | f64/其他类型 `print` 拒绝 |
| `RT_25` = `RT_MEMDIFF` | 3 | 块 6 未落地 |
| f64 字面量需运行时解析（A64 无 fparse） | 2 | A64-F64 残差（块 7） |
| `opcode 36` = `OP_CALLIAT`（@ffi） | 2 | A64 无 IAT（文档登记） |
| `opcode 83` = `OP_XMMRR` | 1 | SIMD 块 9 |
| `RT_29` = `RT_CPUID1ECX` | 1 | 块 8 |

这些是**显式拒绝**（编译期点名 + rc=2），符合 A64 后端的既有纪律，不是本轮缺陷。

### 3.3 `SKIP_BOTH` 分类（81）

两侧都编不出，典型是平台专属夹具（无差分可测）：

`ELF 目标上出现 IAT 调用`（@ffi/Win32）19、stage-0 语法夹具/顶层语法 9、
`只支持 @ffi("dll","Sym")` 7、`期望类型` 6（channel/select 语法）、`struct 字段不支持聚合类型` 5、
`没有 main（编库请加 -lib）` 5、`期望标点 #2` 4、`期望表达式` 3、
`udp_*6 尚未实现 ELF 后端` 2、`未知类型 closure` 2、`返回类型不匹配` 2、其余单例。

## 4. 分叉逐条归因（8 DIFF + 5 TIMEOUT + 2 ENV_DIFF）

### 4.1 汇总表

| 夹具 | 状态 | ELF 侧 | A64 侧 | 归因类别 |
|---|---|---|---|---|
| `tests/selfhost/s87_sleep_negative.qma` | DIFF | rc 0，`true true true -5 true true true ok` | rc 0，第 6 行为 `false` | **A 类真缺陷**：`sleep_ms` 不睡（§4.2） |
| `tests/selfhost/s89_sleep_huge.qma` | TIMEOUT | 真睡 2^32 ms（超时被杀） | rc 0，立即打印 `done` | **A 类真缺陷**：同上 |
| `tests/t189_qlmc_time.qma` | DIFF | rc 0，`t189 ok` | rc 1，`assert failed: wall_ms after 2020` | **A 类真缺陷**：`wall_ms` 返回 0；`thread_yield` 调 `dup3`（§4.2） |
| `tests/t191_qlmc_fileio.qma`（root 复核） | DIFF | rc 0，`t191 ok` | rc 1，`assert failed: README.md has positive size` | **A 类真缺陷**：`file_size/read_text` 号错（§4.3） |
| `tests/selfhost/s107_udp_loopback.qma` | DIFF | rc 0，30 B | rc 2，空 | B 类：网络内建号错 → `exit(2)`（§4.4） |
| `tests/selfhost/s108_tcp_loopback.qma` | DIFF | rc 0，63 B | rc 2，空 | B 类：同上 |
| `tests/selfhost/s110_epoll_echo.qma` | DIFF | rc 0，129 B | rc 2，15 B（`false true -22`） | B 类：同上 |
| `tests/selfhost/t192_qlmc_udp_send.qma` | DIFF | rc 0，43 B | rc 2，空 | B 类：同上 |
| `tests/t61_udp.qma` | DIFF | rc 0，`ok t61_udp` | rc 2，空 | B 类：同上 |
| `tests/net_echo_linux.qma` | TIMEOUT | 服务端阻塞（10 s 被杀） | rc 2，空 | B 类：同上 |
| `tests/t186_qlmc_tcp.qma` | TIMEOUT | 服务端阻塞 | rc 2，空 | B 类：同上 |
| `tests/t187_qlmc_peer.qma` | TIMEOUT | 服务端阻塞 | rc 2，空 | B 类：同上 |
| `tests/t188_qlmc_udp.qma` | TIMEOUT | 服务端阻塞 | rc 2，空 | B 类：同上 |
| `tests/t184_qlmc_strptr.qma` | DIFF | rc 0，`PASS: str_ptr / target_arch 语义正确` | rc 1，`assert failed: qlmc 只产 x86-64，target_arch 恒为 1` | C 类：**夹具 x86-only 假设**（§4.5） |
| `examples/hello.qma` | ENV_DIFF | `cores online: 24` | `cores online: 1` | 环境：qemu-user 下 guest 可见核数（§4.6） |
| `tests/selfhost/s50_syscall.qma` | ENV_DIFF | rc 0，`1 ok 3 1 abcdef6` | rc 0，`0 -38 1 -38` | 环境：裸 `syscall(n)` 编号按语言定义就是架构相关（§4.6） |

### 4.2 A 类真缺陷：lowering 期内部系统调用沿用 x86-64 编号

#### 根因链（代码坐标基于本分支基点 `ee77df2f`；函数名稳定，行号可能随 master 漂移）

1. `--target arm64` 在 CLI 里只把 **arch** 轴设成 A64，**target** 轴仍设成 ELF：
   `tgt = 1` / `arch = ARCH_A64`（`bootstrap/qlmc/qlmc.qma:45457-45460`，另见 `:46616-46618`）。
2. 于是所有 `if _cur_target() == 1 { … }` 的**内建 ELF 分支对 A64 同样生效**
   （`_bi_sleep_ms_elf`、`_bi_wall_ms`、`_bi_thread_yield_elf`、`_bi_read_text_elf`、
   `_bi_file_size_elf`、`_bi_write_text_elf`、`_bi_lower_file_exists`、`_bi_fs_mkdir`、
   `_bi_fs_remove`、`_bi_udp_*_elf`、`_bi_tcp_*_elf`、`_bi_epoll_*_elf` …）。
3. 这些分支统一走 `_elf_syscall` / `_elf_syscall6`（`:38345-38359` / `:38376-38393`），
   函数名里的 "elf" 其实是 "x86-64 Linux"，编号全是 **x86-64 常量**（`SYS_*` 定义在 `:6403-6413`）。
4. A64 发射器 `_emit_ir_a64_syscall`（`:27922-27936`）把**同一个编号**原样写进 `x8`：
   `mov x8, num; svc #0` —— **没有任何架构映射**。
5. 结果：A64 上执行的是"同号的 AArch64 系统调用"，与预期语义毫无关系。

#### x86-64 号 → AArch64 实际执行（qemu `-strace` 实测，本轮复跑）

| x86-64 号 | qlmc 用途 | AArch64 实际执行 | AArch64 正确号 |
|---:|---|---|---:|
| 0 | `read`（read_text） | `io_setup` | 63 |
| 1 | `write`（write_text） | `io_destroy` | 64 |
| 3 | `close` | `io_cancel` | 57 |
| 8 | `lseek`（file_size/read_text） | `getxattr` | 62 |
| 21 | `access`（file_exists） | `epoll_ctl` | 48（faccessat） |
| 24 | `sched_yield`（thread_yield） | `dup3` | 124 |
| 35 | `nanosleep`（sleep_ms） | `unlinkat` | 101 |
| 41 | `socket` | `pivot_root` | 198 |
| 42 | `connect` | `nfsservctl` | 203 |
| 43 | `accept` | `statfs` | 202 |
| 44 | `sendto` | `fstatfs` | 206 |
| 45 | `recvfrom` | `truncate` | 207 |
| 49 | `bind` | `chdir` | 200 |
| 50 | `listen` | `fchdir` | 201 |
| 54 | `setsockopt` | `fchownat` | 208 |
| 7 | `poll` | `fsetxattr` | 73（ppoll） |
| 83 | `mkdir`（fs_mkdir） | `fdatasync` | 34（mkdirat） |
| 87 | `unlink`（fs_remove） | `timerfd_gettime` | 35（unlinkat） |
| 228 | `clock_gettime`（wall_ms） | **`mlock`**（返回 0，timespec 保持全 0） | 113 |
| 257 | `openat`（read_text/write_text/file_size） | **Unknown syscall** | 56 |

验证方法（可复跑）：用用户内建 `syscall(n,…)` 把每个号发一次，`qemu-aarch64 -strace` 打印
AArch64 侧的真实调用名；"正确号"一列用同一手法反查确认（已逐一实测）。

#### 夹具实测（编译器 90fd904b，本轮复跑）

```bash
# ① sleep_ms / wall_ms / thread_yield
cat > /tmp/a64ev/p_wall.qma <<'EOF'
fn main() {
    print(wall_ms())
    thread_yield()
    sleep_ms(10)
    print("done")
}
EOF
wine build/qlmc.exe build /tmp/a64ev/p_wall.qma --target elf   -o /tmp/a64ev/p_wall.elf
wine build/qlmc.exe build /tmp/a64ev/p_wall.qma --target arm64 -o /tmp/a64ev/p_wall.a64
/tmp/a64ev/p_wall.elf          # 1797366028280 / done
qemu-aarch64 /tmp/a64ev/p_wall.a64   # 0 / done          ← 墙钟=0，sleep 不睡
qemu-aarch64 -strace /tmp/a64ev/p_wall.a64
#   211105 dup3(0,0,0)              = -1 errno=22      ← thread_yield(24)
#   211105 unlinkat(469762080,NULL,0) = -1 errno=14     ← sleep_ms(35)
```

反汇编同样钉住 `wall_ms`：`mov x8, #0xe4`（228）+ `svc #0`（`aarch64-linux-gnu-objdump` 可复现）。

`tests/selfhost/s87_sleep_negative.qma` 的第 6 行断言 `sleep_ms(10)` 之后 `wall_ms` 增量 ≥5 ms，
A64 打印 `false`（不睡）；`tests/selfhost/s89_sleep_huge.qma`（`sleep_ms(2^32)`）在 ELF 侧超时、
A64 立即打印 `done`。两者是**同一根因**的两个面：不是"睡多/睡少"，是**根本没睡**。

### 4.3 A 类真缺陷：文件 I/O 内建（`file_exists/file_size/read_text/write_text/fs_mkdir/fs_remove`）

最小探针（两格，同一 cwd）：

```quelmara
// /tmp/a64ev/p_fs.qma
fn main() {
    print(fs_mkdir("_probe_dir"))
    print(file_exists("_probe_dir"))
    write_text("_probe_dir/x.txt", "hello")
    print(file_size("_probe_dir/x.txt"))
    print(read_text("_probe_dir/x.txt"))
    print(file_exists("_no_such_zzz"))
    print(fs_remove("_probe_dir/x.txt"))
    print(fs_remove("_probe_dir"))
}
```

| 目标 | 实际输出 | rc |
|---|---|---:|
| `--target elf` | `0 / 1 / 5 / hello / 0 / 0 / -1` | 0（正确） |
| `--target arm64` | `-1 / 0` + `quelmara: write_text() failed (fail-fast)` | 1 |

`-strace` 证据：`fs_mkdir` → `fdatasync`、`file_exists` → `epoll_ctl`、`write_text` →
`Unknown syscall 257`。真实夹具 `tests/t191_qlmc_fileio.qma`（读 `README.md`）在 ELF 侧
`t191 ok`、A64 侧 `assert failed: README.md has positive size`（同上证据）。

**为什么 isolated 全量没抓到**：文件 I/O 夹具用相对路径，在空 cwd 里**两侧都失败且输出相同**
（`SAME` 是"同环境同行为"，但对该夹具是**空洞的绿**）。因此单独用 `--cwd root`（仓库副本口径）
复核了 8 个文件 IO 夹具：`t191` 转 `DIFF`（真正的分叉），其余 7 个在两侧都因环境（缺少预期
路径/文件）失败而保持 `SAME`。这也说明：**文件 IO 类夹具的 A64 判据必须用真实 cwd**，
不能只看 isolated 扫描。

### 4.4 B 类能力缺口：网络内建（9 个夹具）

`t61_udp` 的 A64 侧 `-strace`：

```
213682 pivot_root(2,2,0,0,0,0) = -1 errno=14 (Bad address)   ← socket(41)
213682 exit_group(2)                                          ← _net_fail_if_neg_elf
```

`_net_fail_if_neg_elf`（`:38405-38414`）在返回值 <0 时直接 `OP_EXIT code`，**不打任何消息**，
所以 A64 侧统一表现为"rc=2、stdout 空"。服务端型夹具（`net_echo_linux`/`t186`/`t187`/`t188`）
则是 ELF 侧阻塞在 `accept`（超时）、A64 侧立即 `exit(2)`。

这是 **A64-3（网络内建）未落地**的已登记方向（`docs/reports/A64-BLOCK4-REPORT.md:191`），但当前**没有编译期闸**：
A64 能编译出网络程序，运行时静默失败。与 A64 后端对"未实现 opcode/RT"一律**点名拒绝**的纪律不一致。

### 4.5 C 类：夹具的 x86-only 假设（非编译器缺陷）

`tests/t184_qlmc_strptr.qma` 末尾 `assert(target_arch() == 1, "qlmc 只产 x86-64，target_arch 恒为 1")`：
A64 上 `target_arch()` 正确返回 2，断言失败 → rc 1。**编译器行为正确，夹具假设过时。**
建议改成按架构断言（`target_arch() == 1 || target_arch() == 2`，或分别断言 1/2），
并在夹具头加平台说明；不要在 A64 门禁里把它当红项。

### 4.6 ENV_DIFF（2，归因到环境，不是 PASS）

| 夹具 | ELF | A64 | 归因 |
|---|---|---|---|
| `examples/hello.qma` | `cores online: 24` | `cores online: 1` | qemu-user 下 guest 可见核数与宿主不同；A64 的 `cores()` 走 `sched_getaffinity`，qemu 只暴露 1 个 CPU。**不是 codegen 缺陷**，但意味着"A64 上 parfor/cores 的语义"在 qemu 口径下不可比。 |
| `tests/selfhost/s50_syscall.qma` | `1 ok 3 1 abcdef6` | `0 -38 1 -38` | 夹具直接用 x86-64 号（`getpid=39`/`write=1`/`open=2`）。`docs/02-language.md:977` 明确"编号是架构相关的，语言没有条件编译"。**夹具应标 x86-only 或按 `target_arch()` 选号**；不是编译器缺陷。 |

## 5. 与现有门禁/文档的关系

1. **门禁盲区**：`run_a64_gates.sh` 8 级只覆盖 12 个 `tests/a64_*.qma` + gfx 夹具。grep 实测：
   12 个 `tests/a64_*.qma` **没有任何一处调用** `sleep_ms/wall_ms/thread_yield/file_*/fs_*/net_*`；
   `gfx_close.qma`/`gfx_title.qma` 的注释甚至明写"因为 `sleep_ms` 的 ELF 实现固定发 x86-64 号，
   所以用忙循环代替 sleep"（只出现在注释里，代码没调用）—— 已知问题被绕开，而不是被修掉。
2. **文档已登记方向、未登记执行级影响**：
   - `docs/10-platforms.md:40` 把"qlmc 的 syscall 常量表全部是 x86-64 编号"列为移植项；
   - `docs/reports/A64-BLOCK4-REPORT.md:191` 把"网络内建"列为 A64-3；
   - `docs/reports/GFX-TITLE-REPORT.md:211` 已实测 `sleep_ms` 在 A64 不睡并写"本任务没有修它"。
   本报告把**整个家族**、**执行级证据**、**每一族的最小复现**补齐，并确认它不是"网络专属"
   ——时间/睡眠/文件 I/O 这些基础内建同样中招。
3. **不与其它任务抢写域**：本轮只新增工具与报告；编译器修复需另开任务（见 §6），避免与
   在跑的 task-83/93 的 `bootstrap/qlmc/qlmc.qma` 写域相撞。

## 6. 修复建议（给后续任务）

### 6.1 最小安全闸（建议先做，1 处改动）

在 `_elf_syscall` / `_elf_syscall6` 入口加**编译期闸**：`if _cur_arch() == ARCH_A64 { … _die(2) }`，
诊断点名"`<内建名>` 在 A64 上的系统调用号未分叉（属 A64-3）"。收益：立即消除"编得过、跑得错"
的静默缺陷；失败方向安全（A64 产物只会变成显式拒绝，x86-64 产物一个字不变）。
注意：**用户内建 `syscall(n,…)` 必须保持原样**（语言定义就是裸号），闸只加在内部 `_elf_syscall*`。

### 6.2 正确实现（建议随后做，按族拆分）

- **时间/睡眠/让出**（小）：`nanosleep=101`、`clock_gettime=113`、`sched_yield=124`；
  `sleep_ms`/`wall_ms`/`thread_yield` 即可与 x86-64 对齐，判据用本报告的 3 个夹具。
- **文件 I/O**（中）：`openat=56`（同签名）、`read=63`、`write=64`、`close=57`、`lseek=62`；
  `access`→`faccessat(48)`、`mkdir`→`mkdirat(34)`、`unlink`→`unlinkat(35)` 需要补
  `AT_FDCWD=-100`（第 1 参）与 flags 参；判据 `tests/t191_qlmc_fileio.qma` + §4.3 探针。
- **网络**（大，A64-3）：`socket=198`、`bind=200`、`listen=201`、`accept=202`、`connect=203`、
  `sendto=206`、`recvfrom=207`、`setsockopt=208`、`close=57`；**`poll` 在 AArch64 没有直接对应**
  （需 `ppoll=73`，多两个参数），epoll 族的号也要重排（x86 `epoll_wait=232` → A64 `epoll_pwait=22`
  且签名多两个 0）。建议按 A64-BLOCK4 的既有做法先把 A64 网络做成**编译期点名拒绝**，
  再单独做移植。

### 6.3 夹具与门禁

- `tests/t184_qlmc_strptr.qma`：`target_arch()` 断言改为按架构（§4.5）。
- `tests/selfhost/s50_syscall.qma`：标 `qmp:platform` x86-only，或按 `target_arch()` 选号。
- **把本工具接进门禁**（建议）：`run_a64_gates.sh` 加第 9 级 `a64_exec`（`--jobs 4`，全量约 1 分钟），
  或接进 `gate_all` 的 feat 层；当前 13 条分叉先冻结成"已知清单"（棘轮只减不增），
  每修一族就删一条。否则 A64 执行语义仍然只有精选判据。

## 7. 未覆盖边界

1. **gfx 三端**：`tests/gfx/*.qma` 不在本语料（需要 Xvfb + 像素证据），由 `tests/gfx_test.py` 覆盖。
2. **带外部输入的夹具**：args/交互式/需要客户端连接的用例只按"无外部输入"口径比较；
   服务端型夹具的 ELF 侧按 10 s 超时记 `TIMEOUT`（不是"挂死"判据）。
3. **网络能力缺口是归因结论，不是"已验证正确"**：B 类 9 个夹具的 A64 侧只证实"静默失败"，
   修复后需要重跑本扫描把它们移出清单。
4. **时间敏感夹具**：本轮 `NONDET=0`；但 `now_ns` 类差值夹具在 A64 上若涉及 CPU 频率/调度，
   仍可能偶发不稳，重跑时以 `NONDET` 如实计。
5. **`--cwd root` 全量模式**：只做了 8 个文件 IO 夹具的复核；整量 root 跑会往工作区写文件，
   不要在唯一工作树里做（见 §2.3）。
6. **A64_REJECT 的 86 项**没有逐个验证"拒绝文案是否与能力矩阵逐条一致"，只按诊断归类。

## 8. 复跑方法

```bash
cd <repo>
# 0) 判定自测（12 通过 / 0 失败）
python3 tools/dev/a64_exec_sweep.py --self-test

# 1) 全量（420 个夹具，约 1 分钟；-j6）
python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe --jobs 6 \
    --workdir /tmp/a64sweep/work --json-out /tmp/a64sweep/full.json

# 2) 只看语料
python3 tools/dev/a64_exec_sweep.py --list | wc -l          # 420

# 3) 只跑某族
python3 tools/dev/a64_exec_sweep.py --only sleep --only wall -j 4
python3 tools/dev/a64_exec_sweep.py --only t61_udp --only s107

# 4) 文件 IO 夹具的真实 cwd 复核（在可丢弃的仓库副本里！）
python3 tools/dev/a64_exec_sweep.py --only t191 --cwd root --jobs 1
```

关键证据原始文件（本机）：`/tmp/a64sweep/full3.json`、`/tmp/a64sweep/work3/`、
`/tmp/a64ev/p_fs.qma`、`/tmp/a64ev/p_wall.qma`、`/tmp/a64ev/p_map.qma`。

## 9. 交付清单

| 文件 | 说明 |
|---|---|
| `tools/dev/a64_exec_sweep.py` | 新工具（两格执行级差分；`--self-test` 12 条判据；JSON 明细） |
| `docs/reports/A64-EXEC-SWEEP.md` | 本报告 |

> 纪律：本轮**不改** `bootstrap/qlmc/qlmc.qma`、`std/`、`tests/`、`bench/`、门禁脚本、`VERSION`；
> 发现的缺陷与修法以 §6 形式交给 Lead 立项，不与在跑任务的写域相撞。
