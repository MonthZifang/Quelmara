# v4.264 — `cores()` 的 PE 真实现：IAT 表尾追加 `GetActiveProcessorCount`

- 日期：2026-12-12
- 版本：v4.264
- 任务：**第一阶段「统一核心」**，收 `cores()` 在 **PE 后端**的静默分叉
  （`scout-types` 侦察报告 D-5b；侦察时基线 v4.255，本版基于 v4.260）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`：IAT 表尾追加 1 个 kernel32 导入、`I_USER` 36→37、
    `IAT_NAME_N` 36→37 + 名字表追加、新增 `_gen_ncores_pe`、`_bi_cores` 与
    parfor 块数统一走 `RT_NCORES`；
  - `tests/selfhost/s85_cores.qma`（新夹具）、`tests/qlmc_test.py`（CASES 末尾追加）。

## 缺陷

`cores()` 在三条路径上的口径：

| 路径 | 实现 |
|---|---|
| stage-0（PE / ELF 都是） | **编译期立即数**：`tools/stage0/qlm_native.py` 的 `name == "cores"` 分支 `return ("imm", os.cpu_count() or 1)` |
| qlmc → ELF | `_gen_ncores_elf`：`sched_getaffinity(0)` 置位数（v4.99） |
| **qlmc → PE（修前）** | `_bi_cores` 的 else 分支发 `OP_CONST 4` —— **硬编码 4** |

同一份源码 `fn main() { print(cores()) }`（本容器 12 逻辑核）：

| 命令 | 输出 |
|---|---|
| stage-0 → PE | `12` |
| qlmc → PE（修前） | **`4`** |
| qlmc → ELF | `12` |

第二个分叉点：**PE 的 parfor 块数也被钉成 4**（`_lower_stmt` 的 parfor 分支里
v4.255 加的 target 分叉，else 侧发 `OP_CONST 4`）。于是同一份程序里
`print(cores())` 报 4、parfor 实际也只并行 4 块 —— 在 12 核机器上白白浪费 2/3
的核；修后 `cores()` 与 parfor 块数终于来自同一个数。

**为什么是"静默错"**：不崩、不报错、无诊断，产物是合法 PE。核数错了只影响
性能与 parfor 的分块数，不影响单线程程序的输出来 —— 而这恰好是差分门禁
最不容易照到的一类。

**为什么一直没发现**：`cores()` 的 PE 侧从未有差分夹具。`examples/hello.qma`
会打印 cores()，但 `tests/run_win_tests.py:1097` 明确写着"hello 的 cores()
是编译期常量，**不参与逐字节比对**"；`examples/prime_parallel.qma` 只
`assert(count == 9592)`，不看核数；`s57_parfor` 的判据是归约结果（45），
块数 4 还是 12 都得 45。这与 v4.254（`s51_fs` 从未注册）、v4.255
（`s57_parfor` 只在 stage-0 脚本里跑）是同一个失败形态：**"能跑对"掩盖了
"跑得不一致"**。

## 修法

### 1）IAT 表尾追加 `GetActiveProcessorCount`（kernel32，Win7+）

为什么走 IAT：ELF 的 `__ncores` 可以直接 `syscall`，PE 侧要拿"进程实际可用的
CPU 数"只能用 Win32 API。候选 API 对比：

| API | 取舍 |
|---|---|
| `GetSystemInfo().dwNumberOfProcessors` | 只报**当前处理器组**（>64 核时少报），且要 48 字节结构体 |
| **`GetActiveProcessorCount(ALL_PROCESSOR_GROUPS=0xFFFF)`** | ✅ 一次调用，跨处理器组总数（Win7 / Server 2008 R2 起可用） |

槽位放在 **IAT 内置槽表最末（36）**，不是插在 kernel32 组中间：

- 既有 19 个 kernel32 槽的偏移在 `build_rdata` 里是**硬编码 `+0..+144`**
  （§7.53/§7.54 两次事故的形状就是"插在组中间"）。追加在组末只新增 `+152`
  一项，既有偏移一个都不动。
- **ws2_32 组不受影响**：v4.250 起槽位循环用 `I_WSA_N=15` + `iatb.get(3)`
  推，不看 `I_USER`；本次追加只让 `iatb[3]` 的基址后移 8。
- `I_USER` 36→37 让用户 `@ffi` 槽号整体 +1，但所有引用都是符号化的
  （`OP_CALLIAT imm = I_USER + nlocals`、`iat` 向量按 `I_USER + len(fsym)`、
  user 槽 `g = I_USER + k`）；只需同步两个"名字表"常量：`IAT_NAME_N` 与
  `_iat_names_str`（后者只给 `irdump` 显示符号名用）。

### 2）`_gen_ncores_pe`：三条必须做对的细节

```asm
sub rsp, 0x28            ; 32B home area + call 前 16 对齐（入口 rsp≡8）
mov ecx, 0xFFFF          ; ALL_PROCESSOR_GROUPS
call qword [rip + IAT+152]
test eax, eax
jne .ok
mov eax, 1               ; API 失败 → 串行永远安全（与 ELF 失败路径同口径）
.ok:
mov eax, eax             ; ★ DWORD 返回值零扩展
add rsp, 0x28
ret
```

### 3）`_bi_cores` 与 parfor 块数统一 `OP_CALLRT RT_NCORES`

两个后端都保证 `_gen_ncores_elf` / `_gen_ncores_pe` 会注册 `RT_NCORES`；
v4.255 加的 `_rt_pos` **负值门禁**（`-1` = 未生成，编译期点名报错）会兜住
"某个 target 漏生成例程"，不会再退化成 `call text_base+0`（重入入口点）。

### `mov eax,eax` 的方向和 v4.257 **相反**，别混

两处都是"Win64 只保证写 EAX，高 32 位未定义"，但用途相反：

| 版本 | API | 返回值语义 | 需要的扩展 | 原因 |
|---|---|---|---|---|
| v4.257 | `GetFileAttributesA` | 失败 = `INVALID_FILE_ATTRIBUTES` = `0xFFFFFFFF`，要当 **-1**（64 位有符号比较） | **符号扩展**（`movsxd rax, eax`） | 不符号扩展时 `0x00000000FFFFFFFF` ≠ -1，真失败被当成"已存在" |
| **v4.264（本版）** | `GetActiveProcessorCount` | 返回值 = **核数**（正数语义） | **零扩展**（`mov eax, eax`） | 不零扩展时高 32 位残留垃圾，`print(cores())` 可能打出天文数字 |

## IAT 逐槽位自检（§7.53 的唯一可靠验证方式）

证据三路，全部取自**同一个 probe**（`fn main() { print(1) print(cores()) }`）
分别用改前 `build/qlmc.exe`（v4.260，md5 `4df2b2dba4dbc1a33672f96261b912c1`）
与改后冷编 stage-1（md5 `9cc01354ba703e6cb575f894d9f331cd`）编译：

（a）**PE 导入表解析**（`build/impl/iat_check.py`，一次性脚本，不入库）：
解开 import directory，按 ILT 名字表列出每 DLL 的符号顺序，再把 IAT 每个槽的
值回读成 hint/name，确认"槽 → 符号名"自洽。
（b）**`irdump`**：IR 层可见槽的 `imm=N(符号名)` 与改前逐条对比。
（c）**扫描运行库 `__ncores` 生成的 `mov ecx,0xFFFF; call [rip+d]`**，
确认目标槽就是新追加的那一项。

### kernel32 组：19 → 20，前缀/偏移逐项未动

| pos | 符号 | 内部槽号 | IAT 相对偏移（旧/新） | 变化 |
|---:|---|---|---:|---|
| 0 | GetStdHandle | `I_GETSTD`=0 | +0 / +0 | unchanged |
| 1 | WriteFile | `I_WRITE`=1 | +8 / +8 | unchanged |
| 2 | ExitProcess | `I_EXIT`=2 | +16 / +16 | unchanged |
| 3 | CreateThread | `I_CREATE`=4 | +24 / +24 | unchanged |
| 4 | WaitForSingleObject | `I_WAIT`=5 | +32 / +32 | unchanged |
| 5 | CloseHandle | `I_CLOSE`=6 | +40 / +40 | unchanged |
| 6 | GetFileAttributesA | `I_FILEATTR`=7 | +48 / +48 | unchanged |
| 7 | QueryPerformanceCounter | `I_QPC`=8 | +56 / +56 | unchanged |
| 8 | QueryPerformanceFrequency | `I_QPF`=9 | +64 / +64 | unchanged |
| 9 | VirtualAlloc | `I_VALLOC`=11 | +72 / +72 | unchanged |
| 10 | SwitchToThread | `I_YIELD`=12 | +80 / +80 | unchanged |
| 11 | GetSystemTimeAsFileTime | `I_FILETIME`=13 | +88 / +88 | unchanged |
| 12 | GetFileSize | `I_FILESIZE`=14 | +96 / +96 | unchanged |
| 13 | Sleep | `I_SLEEP`=15 | +104 / +104 | unchanged |
| 14 | CreateFileA | `I_CREATEFILE`=16 | +112 / +112 | unchanged |
| 15 | ReadFile | `I_READFILE`=17 | +120 / +120 | unchanged |
| 16 | WriteFile | `I_WRITEFILE`=18 | +128 / +128 | unchanged |
| 17 | CreateDirectoryA | `I_CREATEDIR`=34 | +136 / +136 | unchanged |
| 18 | DeleteFileA | `I_DELETEFILE`=35 | +144 / +144 | unchanged |
| **19** | **GetActiveProcessorCount** | **`I_NCORES`=36** | **(none) / +152** | **NEW** |

### 其余 DLL：数量/顺序/相对偏移逐项未动

- `ws2_32.dll`：15 项全同（WSAStartup, socket, bind, listen, accept, send, recv,
  closesocket, getpeername, sendto, recvfrom, setsockopt, getaddrinfo,
  freeaddrinfo, connect）；IAT_RVA 只随 kernel32 组变长整体后移 16（基址是
  动态算的，槽位用 `iatb.get(3)+wi*8`）。
- `user32.dll`：`wsprintfA` 1 项未动；`msvcrt.dll`：`strtod` 1 项未动。
- **IAT 自洽校验**：旧产物 36/36 槽、新产物 37/37 槽的 IAT 值都能回读成与
  ILT 相同的符号名（0 个 mismatch）。
- 名字表 `_iat_names_str`：36 → 37 项，**旧表是新表的严格前缀**，新表只在末尾
  追加 `GetActiveProcessorCount`。
- `irdump` 覆盖的 29 个 IR 层可见槽（4, 6, 7, 8, 9, 12–35）改前/改后集合
  **完全相同**（含符号名）；`irdump` 看不到的 7 个运行库内部槽
  （0/1/2/3/5/10/11）由上面 (a)(c) 两路覆盖。
- **调用目标校验**：新编译产物里 `mov ecx,0xFFFF; call [rip+d]` 共 1 处，
  `d` 指向 kernel32 IAT 第 19 项（相对偏移 +152）= `GetActiveProcessorCount`；
  旧产物里该序列 0 处（PE 的 cores() 根本不会产生代码）。

## 验证

| 项 | 结果 |
|---|---|
| 冷编（stage-0 编新 qlmc） | PASS，290.1 s，6,480,896 字节，md5 `9cc01354ba703e6cb575f894d9f331cd`（= `build/impl/qlmc.exe`） |
| 自举不动点（**热链**：stage-1 冷编产物 → stage-2 → stage-3） | `stage2 == stage3` 逐字节相同（md5 `cb94a935768afa8b978c070ee4b1fbf4`，1,047,040 字节） |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc_stage1_cold.exe` | **PASS=207 FAIL=0**（基线 205 + 新用例 2 项；CASES 98 → 99） |
| 新夹具 `s85_cores`（PE） | stage-0 `12 45` / qlmc `12 45`，逐字节一致，rc=0 |
| 新夹具 `s85_cores`（ELF，`target_os()` 分支） | 两侧 `cores ok 45`，逐字节一致 |
| `s57_parfor`（PE）归约结果 | stage-0 / 修前 qlmc / 修后 qlmc 均为 `45 20 30 10 0 7`，rc=0 —— **块数 4→12 而值不变** |
| `examples/prime_parallel`（PE，`parfor` + `print(cores())`） | rc=0（`case_selfcheck` 只验 assert，行为不变） |
| `tests/selfhost/*.qma` 全编（PE，新冷编 qlmc） | 可执行夹具 76 个：**75 PASS + 1 按设计拒绝**（`s50_syscall` 是 ELF 专属，PE 上 `syscall()` fail-fast）；4 个无 `main` 的依赖模块跳过 |
| `tests/elf_diff.py`（ELF 差分，99 例，本版冷编 qlmc） | PASS=97 / SKIP=2 / FAIL=1。SKIP = `s12_ffi`（`@ffi` 是 PE 专属，按设计）+ 抓取器把 `("1","4")` 当用例（既有工具瑕疵）；**唯一 FAIL `s22_f64print` 是既有 ELF 能力缺口**（`_f64_bits` 返回 -1 的字面量在 ELF 上没有 `strtod` 兜底，v4.258 的「剩余缺口」一节已登记），基线 qlmc 同样编不出，非本版引入。新夹具 `cores` 在 ELF 侧 `PASS（逐字节一致）` |
| 文本门禁 | `check_names` / `check_origin` / `check_cases`（76/76 覆盖）PASS；`check_docs` 只剩 **VERSION 未对齐**一项 —— 按本轮分工 `VERSION` 由主树合入时统一 bump，本分支不动 |

## 环境口径 / 未做

- **stage-0 的 `cores()` 是编译期的 `os.cpu_count()`**，qlmc 是运行期的 API 值。
  两条轨道只在"编译机 == 运行机"时逐字节相同（差分门禁正是在这个前提下跑）；
  跨机时两侧本来就会不同 —— 那是 stage-0 的口径，不在本版改。
- **ELF 侧保持原状**：stage-0 ELF 打 `os.cpu_count()`（不受 cgroup/taskset 限制），
  qlmc ELF 打 `sched_getaffinity` 置位数（受限）。新夹具在 ELF 侧用
  `target_os()` 编译期分叉打固定串 `cores ok`，避免把"受不受 cgroup 限制"
  这条环境依赖塞进差分门禁；PE 侧才打数值。
- 未做：`GetActiveProcessorCount` 的**按处理器组**细分（>64 核时按组取）；
  当前只取 `ALL_PROCESSOR_GROUPS` 总数。
- 未做：`GetActiveProcessorCount` 的 Win7 之前兼容（项目目标平台是 Win10+；
  Win7/Server 2008 R2 起就有该 API，比目标平台更低，无需兜底）。

## 侦察顺带观察（**本版不修**，供登记）

builtin **实参个数写错**时，qlmc 会在编译期**自己崩**，而不是给诊断：

```quelmara
fn main() { print(tcp_recv(0)) }        // tcp_recv 需要 (fd, cap) 两个实参
```

| | 行为 |
|---|---|
| stage-0 | 干净诊断：`[qlm] 编译错误：tcp_recv 需要 2 个实参`，rc=1 |
| qlmc（v4.260 基线**与**本版都一样） | `quelmara: vec index out of bounds (fail-fast)`，rc=1（编译器自身越界，不是用户程序的错） |

同样形态：`udp_recvfrom(0)`（需要 2 个实参）、`tcp_send_n(0, "x")`（需要 3 个）。
根因初判：`_lower_builtin` 里这些内建直接 `_lower_expr(fc, nd.c/nd.n)`，没有
对 `nd.c`/`nd.n == -1`（缺实参）做判空。**这是 v4.260 基线就存在的，不是本版
引入**；本版只记录、不修（与 cores 分叉无关，单独排期）。
