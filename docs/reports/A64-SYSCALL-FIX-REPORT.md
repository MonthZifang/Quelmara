# A64-SYSCALL-FIX-REPORT —— A64 内部系统调用号分叉（task-96）

- 任务：task-96（`helper-goal-418dd742-39`）；目标锚：`goal-418dd742`「所有 bug/漏洞/缺陷全部修复」+「三端完整测试」。
- 分支：`a64sysnum`（基于 master `57e06112`（已 rebase；aggzero 已合入；master 在 `eb6915fa` 之后的增量只有 docs 与 `tests/run_win_tests.py`/`tests/t115_derive.qma`，**`bootstrap/qlmc/qlmc.qma` 逐字节未变**，故本报告中针对编译器源码的验证仍然有效））；worktree `/root/Quelmara/wt-a64sys`。
- 修复后编译器（官方自举链）：s2 = s3 = md5 **`f678bbb47ccef017a59a39280a478529`**，1,784,320 B
  （s1 = stage-0 产物 `350d07bb…`，11,828,224 B；s2 由 s1 编、s3 由 s2 编 → **不动点成立**）。
- 前置侦察：`docs/reports/A64-EXEC-SWEEP.md`（task-94，420 夹具执行级扫描，暴露本缺陷族）。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 缺陷 | **A64 目标的内部系统调用号没有分叉**：`sleep_ms` 不睡、`wall_ms()` 返回 0、`thread_yield` 调错、文件 I/O 全失败、网络内建无消息 `exit(2)` —— 不崩、无诊断、**静默错值** |
| 影响 | v5.59 / v5.60 / v5.61 之前全部 A64 产物（`--target arm64`） |
| 修法（两步） | ① 网络/epoll/eventfd/timerfd（A64-3 未落地）→ **编译期点名拒绝**；② 时间/睡眠/让出/文件 I/O → **按 AArch64 号分叉**（nanosleep 101 / clock_gettime 113 / sched_yield 124 / openat 56 / read 63 / write 64 / close 57 / lseek 62 / faccessat 48 / mkdirat 34 / unlinkat 35，后三个补 `AT_FDCWD`） |
| 用户裸 `syscall(n,…)` | **不变**（语言定义就是裸号；不经过内部闸） |
| 执行级判据 | `a64_exec_sweep` 全量 424 夹具：**DIFF=0 / TIMEOUT=0 / EXEC_ERR=0**（修前 420 夹具：DIFF=8、TIMEOUT=5） |
| x86-64 影响 | **零**：480 夹具产物 A/B —— ELF 409 同 / 0 变，PE 418 同 / 0 变 |
| A64 产物影响 | 时间/文件 I/O 用户 13 个变化（预期）、网络用户 12 个转为显式拒绝（预期）、其余 226 个逐字节不变 |
| 门禁 | 自举不动点 s2==s3；`run_a64_gates.sh` **9/9 PASS**（新增第 9 级 a64_exec）；`elf_diff` 303 通过 / 0 失败；`check_bad` 107 全绿；`check_cases --strict` 缺口 103≤108；`check_docs`/`backlog_gen --check`/`status_doc --run-fast`/`check_frame_slots` 全 PASS |

## 1. 问题与根因

### 1.1 症状（修前，v5.61 之前）

| 内建 | A64 上的实际行为（修前） |
|---|---|
| `sleep_ms(n)` | **立即返回**（`nanosleep` 是 x86-64 的 35；AArch64 的 35 是 `unlinkat`） |
| `wall_ms()` | **恒返回 0**（`clock_gettime`=228 → AArch64 `mlock`，timespec 不被填） |
| `thread_yield()` | AArch64 `dup3(0,0,0)`（`sched_yield`=24 → `dup3`） |
| `file_size/file_exists/read_text/write_text/fs_mkdir/fs_remove` | `openat(257)`=未知系统调用、`read(0)`=`io_setup`、`write(1)`=`io_destroy`、`close(3)`=`io_cancel`、`lseek(8)`=`getxattr`、`access(21)`=`epoll_ctl`、`mkdir(83)`=`fdatasync`、`unlink(87)`=`timerfd_gettime` → 全部失败（`write_text` 直接 fail-fast） |
| `tcp_*/udp_*/epoll_*` | `socket(41)`→`pivot_root` 等 → 负值 → `_net_fail_if_neg_elf` **无消息 `exit(2)`** |

证据（全部可复跑）：`docs/reports/A64-EXEC-SWEEP.md` §4（`qemu-aarch64 -strace` 逐系统调用、`aarch64-linux-gnu-objdump` 的 `mov x8,#35/#228`）。

### 1.2 根因链

1. `--target arm64` 在 CLI 里只设 **arch** 轴：`tgt = 1`（ELF）+ `arch = ARCH_A64`
   （`bootstrap/qlmc/qlmc.qma` 的参数解析，两处：主 CLI 与 `--target` 校验段）。
2. 于是所有 `if _cur_target() == 1 { … }` 的内建 ELF 分支对 A64 同样生效。
3. 这些分支统一走 `_elf_syscall` / `_elf_syscall6`，**编号是 x86-64 常量**
   （`SYS_*` 一张表 + 内联的 21/24/35/83/87/228/257…）。
4. A64 发射器 `_emit_ir_a64_syscall` 把同号原样写进 `x8`（`svc #0`），**没有架构映射**。

## 2. 修法

### 2.1 第 1 步（commit `3c71a372`）：网络/epoll 族 → 编译期点名拒绝

`_elf_syscall*` 入口新增 `_a64_syscall_gate(num)`：A64 上命中"尚未分叉"表
（`_elf_syscall_purpose`：socket/bind/connect/listen/accept/sendto/recvfrom/
setsockopt/getpeername/poll/epoll_*/eventfd/timerfd）就 **rc=2 + 点名诊断 + 不产出产物**：

```
qlmc: --target arm64 尚未实现：网络内建（sendto）（内部系统调用 #44 的 A64 号未分叉，属 A64-3）
      同一编号在 AArch64 上是另一个系统调用 —— 继续发射会变成静默错值；
      这是编译期明确拒绝，不做成"编过但跑错"。
```

失败方向安全：只拒绝，不发射占位；x86-64 目标完全不走这条分支。
回归：`tests/a64_syscall_gate_test.py`（7 条边界：拒绝/无产物/文案点名 A64-3 /
x86-64 ELF 与 PE 不受影响 / 时间族不受误伤 / 用户裸 syscall 不受误伤）。

### 2.2 第 2 步（commit `ffea6fcd`）：时间/睡眠/让出/文件 I/O → 按 AArch64 号分叉

`_a64_sysno(x86号) -> AArch64号`，`_elf_syscall*` 在 A64 上先过闸再按映射发射：

| x86-64 号 | 用途（内建） | AArch64 号 | 参数差异 |
|---:|---|---:|---|
| 35 | `sleep_ms`（nanosleep） | **101** | 无 |
| 228 | `wall_ms`（clock_gettime） | **113** | 无 |
| 24 | `thread_yield`（sched_yield） | **124** | 无 |
| 257 | openat（read_text/write_text/file_size） | **56** | 无 |
| 0 / 1 / 3 / 8 | read / write / close / lseek | **63 / 64 / 57 / 62** | 无 |
| 21 | access（file_exists） | **48**（faccessat） | 调用点补 `AT_FDCWD=-100` |
| 83 | mkdir（fs_mkdir） | **34**（mkdirat） | 同上 |
| 87 | unlink（fs_remove） | **35**（unlinkat） | 同上 |

- 三个参数布局不同的由调用点按 `_cur_arch() == ARCH_A64` 分支补 `AT_FDCWD`；
  x86-64 走原路径，**IR/产物逐字节不变**（见 §5.2）。
- 闸在 A64 上对**任何未映射号**都拒绝（含未知号），只有映射表里的号放行 ——
  网络族因此仍在第 1 步的显式拒绝里。
- 用户内建 `syscall(n,…)`（`_lower_builtin` 的 `bn == "syscall"` 路径）不经过
  `_elf_syscall*`，**裸号语义不变**。

### 2.3 新增/修改夹具

| 文件 | 说明 |
|---|---|
| `tests/a64_syscall_time.qma`（新） | 时间/睡眠/让出：wall_ms 2020–2100 区间 + 单调、`sleep_ms(10)` 增量 ≥5 ms、负数钳 0、yield 循环；**绝对值断言**。已进 CASES（PE 差分）。 |
| `tests/a64_fs_io.qma`（新） | 文件 I/O 全流程：自造 `build/a64_fsprobe` 环境（任何可写 cwd 可跑），mkdir/幂等/写/覆盖/空文件/存在性/大小/读回/删/再删/目录删；**绝对值断言**。已进 CASES。 |
| `tests/a64_syscall_gate_test.py`（新） | 闸的 7 条边界回归（A64 拒绝 + 无产物 + 文案；x86-64 ELF/PE 不受影响；时间族/用户裸 syscall 不受误伤）。 |
| `tests/t184_qlmc_strptr.qma` | `target_arch()==1` 的 x86-only 断言改为 `∈ {1, 2}`（A64 合法返回 2）。 |
| `tests/selfhost/s50_syscall.qma` | 头注释标明"编号是 x86-64 的、本夹具只覆盖 x86-64"；A64 侧由上面两个新夹具覆盖。 |

### 2.4 门禁接线

`tools/dev/run_a64_gates.sh` 新增第 9 级 **`a64_exec`**：

1. `tests/a64_syscall_gate_test.py --qlmc <qlmc>`（闸的边界）；
2. `tools/dev/a64_exec_sweep.py --qlmc <qlmc> --jobs 4`（424 夹具两格执行对拍）。

红判据 = sweep 的 `DIFF + TIMEOUT + EXEC_ERR > 0`；`A64_REJECT`（显式拒绝）与
`SKIP_BOTH`（两侧都编不出）**不是红**。缺 qemu 时整层 SKIP（不假绿）。

## 3. 验证（全部实跑）

### 3.1 自举不动点（官方链：stage-0 → s1 → s2 → s3）

| 阶段 | 产物 | 大小 | md5 |
|---|---|---|---|
| s1（stage-0 编） | `/tmp/a64sys/chain/s1.exe` | 11,828,224 B | `350d07bb47e3c26a446c57379b287282` |
| s2（s1 编） | `/tmp/a64sys/chain/s2.exe` | 1,784,320 B | **`f678bbb47ccef017a59a39280a478529`** |
| s3（s2 编） | `/tmp/a64sys/chain/s3.exe` | 1,784,320 B | **`f678bbb47ccef017a59a39280a478529`** |

`cmp s2 s3` → 相同（不动点成立）。s1≠s2 属预期（stage-0 与 qlmc 的 x86-64 发射不同）。

### 3.2 x86-64 产物 A/B（旧官方编译器 `0cadf0b8`（master，aggzero 后）vs 新 `f678bbb4`）

语料：`bench/speed/quelmara/*.qma` + `tests/*.qma` + `tests/selfhost/*.qma` = 481 个。

| 目标 | 逐字节相同 | 变化 | 两侧都编不出 |
|---|---:|---:|---:|
| `--target elf` | **410** | **0** | 71 |
| `--target pe` | **419** | **0** | 62 |

结论：**x86-64 两个后端零影响**（新增的只是编译器运行期的闸/映射，不改变 x86 发射）。

### 3.3 A64 产物 A/B（同语料）

| 分类 | 数量 | 清单 |
|---|---:|---|
| 逐字节相同 | **227** | 所有不使用受影响内建的夹具 |
| 变化（预期） | **13** | `a64_syscall_time`/`a64_fs_io`（新）、`t122_syncport`、`t189_qlmc_time`、`t191_qlmc_fileio`、`t30_io`、`s51_fs`、`s68_fs_mkdir_fail`、`s87_sleep_negative`、`s89_sleep_huge`、`s96_read_text_big`、`s100_read_text_fail`、`s101_write_text_fail`（全部是时间/文件 I/O 用户） |
| 旧编译/新拒绝（预期） | **12** | `net_connect_linux`、`net_echo_linux`、`t61_udp`、`t186_qlmc_tcp`、`t187_qlmc_peer`、`t188_qlmc_udp`、`t192_qlmc_udp_send`、`t198_qlmc_tcp_connect`、`s107_udp_loopback`、`s108_tcp_loopback`、`s110_epoll_echo`、`s83_tcp_connect_fail`（全部是网络用户） |
| 两侧都编不出 | 229 | — |

### 3.4 执行级扫描（`a64_exec_sweep`，新编译器）

| 状态 | 修前（编译器 `90fd904b`，420 夹具） | 修后（`f678bbb4`，424 夹具） |
|---|---:|---:|
| SAME | 238 | **242** |
| DIFF | **8** | **0** |
| ENV_DIFF | 2 | 2 |
| A64_REJECT | 86 | 98（其中 22 个命中新的 A64-3 网络闸：socket 18 / sendto 3 / epoll 1） |
| SKIP_BOTH | 81 | 81 |
| SKIP_TIMEOUT | 0 | 1（`s89_sleep_huge`：两侧都真睡 2^32 ms → 双侧超时，不再单侧超时） |
| TIMEOUT | **5** | **0** |
| EXEC_ERR | 0 | 0 |
| 退出码 | 1 | **0** |

逐项迁移（原 13 条分叉）：

| 夹具 | 修前 | 修后 | 说明 |
|---|---|---|---|
| `s87_sleep_negative` | DIFF | **SAME** | sleep 真的睡 |
| `s89_sleep_huge` | TIMEOUT | SKIP_TIMEOUT | 两侧都真睡（双侧超时才是合理判据） |
| `t189_qlmc_time` | DIFF | **SAME** | wall_ms/thread_yield 正确 |
| `t184_qlmc_strptr` | DIFF | **SAME** | 夹具断言按架构 |
| 9 个网络夹具（s107/s108/s110/t61/t192/t186-188/net_echo） | DIFF/TIMEOUT | **A64_REJECT** | 编译期点名拒绝（A64-3） |
| `t191_qlmc_fileio` | （isolated 下两侧同失败） | SAME；`--cwd root` 复核 **SAME**（修前 DIFF） | 文件 I/O 修好 |
| 另 3 个网络夹具（`net_connect_linux`/`s83_tcp_connect_fail`/`t198_qlmc_tcp_connect`） | SAME（两侧一起失败的**空洞绿**） | **A64_REJECT** | 变成显式拒绝，不再假装一致 |

运行期证据（新编译器，`qemu-aarch64 -strace`）：

```
# 时间/睡眠/让出（/tmp/a64ev/p_wall.qma）
clock_gettime(CLOCK_REALTIME, ...) = 0 ({tv_sec = 1797366695, ...})   ← 修前 mlock
sched_yield() = 0                                                     ← 修前 dup3
nanosleep(...) = 0                                                    ← 修前 unlinkat
# 文件 I/O（/tmp/a64ev/p_fs.qma）
mkdirat(AT_FDCWD,"_probe_dir",0755) = 0
faccessat(AT_FDCWD,"_probe_dir",F_OK,0) = 0
openat(AT_FDCWD,"_probe_dir/x.txt",O_WRONLY|O_CREAT|O_TRUNC,0644) = 3
write(3,...,5) = 5 / close(3) = 0 / lseek(3,0,SEEK_END) = 5
```

输出对照：`p_fs` 修前 A64 `-1 0` + `write_text() failed (fail-fast)`（rc 1）；修后
A64 与 ELF 完全一致 `0 1 5 hello 0 0 -1`（rc 0）。`p_wall` 修前 A64 `wall_ms()=0`；
修后为真实毫秒值。

### 3.5 全量门禁

| 门禁 | 结果 |
|---|---|
| `tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe` | **9/9 PASS**（a64_mem 41、a64_arch 22、prologue 5、gfx 25/1 skip、ucore 10、str2int 48、toml 64、f64 44、**a64_exec 242/0/82 skip**），总耗时 133 s，退出码 0 |
| `tests/a64_syscall_gate_test.py` | 7 通过 / 0 失败 |
| `tests/elf_diff.py` | 303 通过 / 4 跳过 / 0 已知红 / 0 失败（307/307） |
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | **766 通过 / 0 失败**（退出码 0；基线 756，含合并进来的新夹具） |
| `check_bad.py` | 107 个负向用例全部按预期（41 条两侧正文逐字相同，0 单侧分叉） |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS：103 ≤ 108（新夹具已注册，缺口从 104 降到 103） |
| `check_cases.py --self-test` | 51 通过 / 0 失败 |
| `check_docs.py` | PASS |
| `check_frame_slots.py --qlmc build/qlmc.exe` | PASS（`parse` 346 槽，剩余 70 格） |
| `backlog_gen.py --check` / `gen_status_doc.py --check` / `check_status_doc.py --run-fast` | 全 PASS（生成区块已用新编译器真跑刷新） |
| `gate_all.py --only aux` | 10 项全 PASS |

## 4. 未做 / 边界

1. **A64 网络运行库（A64-3）未做**：socket=198 / bind=200 / listen=201 /
   accept=202 / connect=203 / sendto=206 / recvfrom=207 / setsockopt=208，
   `poll` 在 AArch64 没有直接对应（需 `ppoll=73` 多两个参数），
   `epoll_wait`→`epoll_pwait=22` 也有参数差异。现在是**显式拒绝**，不是静默错值。
2. `tcp_recv_to/tcp_send_n_to` 的 `SO_RCVTIMEO/SO_SNDTIMEO` 与 poll 语义留待
   A64-3（拒绝族的一部分）。
3. A64 产物里时间/文件 I/O 的代码尺寸有 ±12~168 B 的变化（新增映射/参数归一），
   属预期；其余 226 个逐字节不变。
4. 性能：本改动不碰 x86-64 发射（产物 0 变化），A64 只在受影响内建上多/少几条
   参数准备指令，未做基准（A64 侧没有 benchmark 门禁，见 §7 的 A64-EXEC-SWEEP 边界）。

## 5. 复跑

```bash
cd /root/Quelmara/wt-a64sys
# 编译器（官方链）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1.exe
wine /tmp/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s2.exe
wine /tmp/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s3.exe
cmp /tmp/s2 /tmp/s3 && echo 不动点成立          # md5 f678bbb4…
# 闸 + 执行级差分
python3 tests/a64_syscall_gate_test.py --qlmc /tmp/s2.exe
python3 tools/dev/a64_exec_sweep.py --qlmc /tmp/s2.exe --jobs 6 --json-out /tmp/sweep.json
# 九级门禁
bash tools/dev/run_a64_gates.sh --qlmc /tmp/s2.exe --workdir /tmp/g9
# 全量
python3 tests/qlmc_test.py --qlmc /tmp/s2.exe
python3 tests/elf_diff.py
```

## 6. 证据文件

`/tmp/a64sys2/chain/`（s1/s2/s3、日志）、`/tmp/a64sys2/full.json`（修后扫描）、
`/tmp/a64sweep/full3.json`（修前扫描）、`/tmp/a64sys2/ab_{elf,pe,arm64}.log`（A/B）、
`/tmp/a64sys2/gate/`（9 级门禁日志）、`/tmp/a64ev/`（探针与 strace 证据）。
