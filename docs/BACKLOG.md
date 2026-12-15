# Quelmara 任务清单（真实枚举重建）

> 重建基准：v5.8.0（`ced2cb2`）。原 800 项表冻结在 [`tools/dev/backlog-800-archive.md`](../tools/dev/backlog-800-archive.md)（`git show 2d64924:docs/BACKLOG.md`）。
> 可执行性审计：[`BACKLOG-AUDIT.md`](BACKLOG-AUDIT.md)。
> 生成脚本：[`tools/dev/backlog_gen.py`](../tools/dev/backlog_gen.py) —— 先枚举对象再写表，数量对不上拒绝生成。
> 结构门禁：[`tools/dev/backlog_status.py`](../tools/dev/backlog_status.py) —— 总数 / 五元组 / ✅ commit / 去重。

<!-- BACKLOG-META
total=404
A=74 B=200 C=106 D=7 E=16 P0=1
direct=270 prereq=134 done=120
deleted=489 template=406 obsolete=81 too_big=1 wontfix=1
-->

## 0. 总账

本清单不是“800 删到 311”的同一张表。按审计建议**先删后加**：

- **删**：从旧 800 项移出 489 项（406 模板 / 81 已过时 / 1 太大 / 1 不修），逐条见 §9。
- **留**：审计判定的 311 个**对象**全部保留（审计口径 213 可直接执行 + 98 需要前置）；6 个假的 `std/net_*` 路径改成真实路径。
- **补**：真实枚举补回旧清单漏掉的 92 个对象（B +80 / C +10 / A +1 / D +1），外加 1 个本轮核实的门禁缺陷（P0）→ **404 项**。

| 类别 | 对象来源（真实枚举） | 项数 | 直接可执行 | 需要前置 | 已完成 |
|---|---|---:|---:|---:|---:|
| A-ports | `std/**/*.qma`（74 个） | 74 | 63 | 11 | 0 |
| B-diff | 根 `tests/*.qma` 中未注册进 `CASES` 的 200 个 | 200 | 147 | 53 | 99 |
| C-builtin | qlmc 分派内建（106 个） | 106 | 43 | 63 | 0 |
| D-gaps | `07-gaps.md` 待处理小节 | 7 | 6 | 1 | 5 |
| E-gate | 18 个旧门禁项剔除 2 个过时 | 16 | 10 | 6 | 15 |
| P0 | `check_cases` 差分口径缺陷 | 1 | 1 | 0 | 1 |
| **合计** | | **404** | **270** | **134** | **120** |

### 0.1 与审计 311 项的差异

| 来源 | 数量 | 证据 |
|---|---:|---|
| 审计保留（213 + 98） | 311 | `docs/BACKLOG-AUDIT.md` §2 |
| B-diff 漏枚举补回 | +80 | 根 `tests/*.qma` 实测 231；旧清单只收 140（`t1*` 前缀漏 91，其中 11 已注册进 `CASES`） |
| C-builtin 漏枚举补回 | +10 | 内建分派实测 106；v5.8 合入 epoll/eventfd/timerfd 10 个 |
| A-ports 漏枚举补回 | +1 | `std/net/reactor_linux.qma`；另 6 个假路径已改正 |
| D-gaps 新增 | +1 | `07-gaps 7.69`（v5.3 登记，旧审计基准之后新增） |
| 本轮新发现 P0 | +1 | `check_cases` 把 stage-0 自检误记为差分（§8） |
| **合计** | **404** | |

> **直接/前置口径说明**：保留的 311 个对象不变；但审计的 213/98 只把网络/线程/`@ffi`/channel 算前置。本清单按代码里真实的平台 API 重算，旧 B 类 120 项中有 39 项带文件/时钟/网络依赖，因此保留集重算为 **198 直接 + 113 前置**；补录 92 项与 P0 后，全表为 **268 直接 + 136 前置**。这不是新增/删除对象，是同一批对象的依赖判定变严。

## 1. 五元组与状态图例

每项固定八列：`# | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态`。

- **对象**：真实文件 / 函数 / 夹具，必须能在仓库里点到；
- **判据**：可复制执行的命令；Linux 下 `build/qlmc.exe ...` 前加 `wine`（`diff_sweep.py` 内部已处理）；
- **现状证据**：`文件:行`、夹具、commit；
- **依赖**：`—` 或共享前置 ID（§2）；
- **规模**：S（≤ 半天）/ M（1–2 天）/ L（> 2 天，需拆分）；
- **状态**：⬜ 待做；✅ 完成（必须带短 SHA）；❌ 不可执行（必须写原因）；⛔ 已过时（必须写原因）。

## 2. 共享前置（不计入项数）

| ID | 内容 | 被谁依赖 |
|---|---|---|
| PRE-A | ELF 平台抽象（raw syscall 版 fs / park / net reactor）；解除前 11 个 `@ffi` 闭包模块无法在 `--target elf` 编译。 | A 类 11 个 `@ffi` 闭包模块 |
| PRE-B | 平台夹具基座：wine、loopback、真线程/通道、时钟容差、CPU 特性探测；解除前网络/线程/文件/时钟类夹具只能 SKIP。 | B/C 类平台项 |
| PRE-C | `build/qlmc.exe`（PE 编译器产物）；E-gate 的 8 个构建/产物门禁需要它。 | E 类 8 个构建门禁 |
| PRE-D | vreg 编号控制器（能确定性地移位寄存器编号）；7.64 的潜伏缺陷需要它复现。 | D 类 7.64 |

> 环境假设：`build/qlmc.exe` 由 CI/本地构建；它不阻塞“可直接执行”的分类（审计口径同样如此），只阻塞 E 类 8 个产物门禁。

## 3. A-ports（74 项：63 直接 + 11 前置 —— 门禁实扫 78 个模块：65 必过 / 13 已声明失败）

判据统一为 qlmc 的 ELF 库编译：`build/qlmc.exe build <mod> --target elf -lib -o build/stdelf/<mod>.bin`；编译期硬失败即红。`@ffi` 闭包模块先等 PRE-A。

> **A-ports 74 项全部由一条门禁统一覆盖**：
> [`tools/dev/check_std_elf_lib.py`](../tools/dev/check_std_elf_lib.py) 对
> `std/**/*.qma` 逐条跑 `--target elf -lib`，当前分档 =
> **65 必过 / 13 已知不支持**（`REQUIRED_FLOOR = 65`；CI：
> `--strict --max-gap 13`）。扫描集是 **78 个模块** = 本表 74 项 + 后加的
> 4 个 gfx 模块（`std/gfx` / `std/gfx_elf` / `std/x11` 进必过，
> `std/gfx_win` 因 win32/GDI 只有 PE 后端进已声明）—— 所以本表自身口径是
> **62 必过 / 12 已声明**，加上 4 个 gfx 模块才是门禁的 65/13。
> 65 项**不逐条标 ✅** —— 逐条标只证明“文档提交那一刻是绿的”，之后没有
> 任何回归保护，SHA 也只能指文档提交的绿格；现在状态列统一写
> “⬜ 由门禁覆盖”，任何回归直接红门禁。13 个失败项各自标 ❌ 并写明原因
> （11 个 PRE-A 的 `@ffi` 闭包 / `std/gfx_win` 的 win32+GDI /
> `std/net/udp6` 无 ELF 后端）。`std/f64` 与 `std/math` 已从“无运行时
> strtod”移出：ELF 运行期 f64 解析（`bootstrap/qlmc/fparse_elf.S`）落地后
> 两者都在必过档（见 `07-gaps.md` §4.6b、`docs/versions/v5.57/CHANGELOG.md`
> §五）。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| A01 | A-ports | `std/aes.qma`（1087 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/aes.qma --target elf -lib -o build/stdelf/aes.bin` | std/aes.qma:L1-1087；docs/03-stdlib.md:L16；3 个调用方 import（tests/selfhost/s45_aesmain.qma） | — | L | ⬜ 由门禁覆盖 |
| A02 | A-ports | `std/b64.qma`（209 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/b64.qma --target elf -lib -o build/stdelf/b64.bin` | std/b64.qma:L1-209；docs/03-stdlib.md:L17；3 个调用方 import（tests/t177_ws_sse.qma） | — | M | ⬜ 由门禁覆盖 |
| A03 | A-ports | `std/blake2b.qma`（405 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/blake2b.qma --target elf -lib -o build/stdelf/blake2b.bin` | std/blake2b.qma:L1-405；docs/03-stdlib.md:L18；1 个调用方 import（tests/t97_blake2b.qma） | — | M | ⬜ 由门禁覆盖 |
| A04 | A-ports | `std/cli.qma`（181 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/cli.qma --target elf -lib -o build/stdelf/cli.bin` | std/cli.qma:L1-181；docs/03-stdlib.md:L19；1 个调用方 import（tests/t77_cli.qma） | — | S | ⬜ 由门禁覆盖 |
| A05 | A-ports | `std/cookie.qma`（164 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/cookie.qma --target elf -lib -o build/stdelf/cookie.bin` | std/cookie.qma:L1-164；docs/03-stdlib.md:L20；1 个调用方 import（tests/t109_cookie.qma） | — | S | ⬜ 由门禁覆盖 |
| A06 | A-ports | `std/core.qma`（25 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/core.qma --target elf -lib -o build/stdelf/core.bin` | std/core.qma:L1-25；docs/03-stdlib.md:L21；40 个调用方 import（examples/hello.qma） | — | S | ⬜ 由门禁覆盖 |
| A07 | A-ports | `std/crc64.qma`（73 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/crc64.qma --target elf -lib -o build/stdelf/crc64.bin` | std/crc64.qma:L1-73；docs/03-stdlib.md:L22；1 个调用方 import（tests/t95_hash512.qma） | — | S | ⬜ 由门禁覆盖 |
| A08 | A-ports | `std/csv.qma`（142 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/csv.qma --target elf -lib -o build/stdelf/csv.bin` | std/csv.qma:L1-142；docs/03-stdlib.md:L23；1 个调用方 import（tests/t113_csv.qma） | — | S | ⬜ 由门禁覆盖 |
| A09 | A-ports | `std/deque.qma`（207 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/deque.qma --target elf -lib -o build/stdelf/deque.bin` | std/deque.qma:L1-207；docs/03-stdlib.md:L24；1 个调用方 import（tests/t74_set_deque.qma） | — | M | ⬜ 由门禁覆盖 |
| A10 | A-ports | `std/ds.qma`（194 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/ds.qma --target elf -lib -o build/stdelf/ds.bin` | std/ds.qma:L1-194；docs/03-stdlib.md:L25；2 个调用方 import（tests/selfhost/s91_csubns_spill.qma） | — | S | ⬜ 由门禁覆盖 |
| A11 | A-ports | `std/f64.qma`（393 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/f64.qma --target elf -lib -o build/stdelf/f64.bin` | std/f64.qma:L1-393；docs/03-stdlib.md:L26；**v5.57 起 `--target elf -lib` 可编**（ELF 运行期 f64 解析 `bootstrap/qlmc/fparse_elf.S` + 19 位字面量残差收口，见 07-gaps §4.6b / STD-F64-ELF-REPORT.md）；门禁必过档覆盖（REQUIRED_FLOOR=65） | — | M | ⬜ 由门禁覆盖 |
| A12 | A-ports | `std/fs.qma`（228 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/fs.qma --target elf -lib -o build/stdelf/fs.bin` | std/fs.qma:L1-228；docs/03-stdlib.md:L27；1 个调用方 import（tests/t131_log.qma） | PRE-A | M | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A13 | A-ports | `std/gen.qma`（103 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gen.qma --target elf -lib -o build/stdelf/gen.bin` | std/gen.qma:L1-103；docs/03-stdlib.md:L28；2 个调用方 import（tests/t105_strorder.qma） | — | S | ⬜ 由门禁覆盖 |
| A14 | A-ports | `std/gzip.qma`（1009 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gzip.qma --target elf -lib -o build/stdelf/gzip.bin` | std/gzip.qma:L1-1009；docs/03-stdlib.md:L29；2 个调用方 import（tests/t47_gzip.qma） | — | L | ⬜ 由门禁覆盖 |
| A15 | A-ports | `std/hash.qma`（55 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/hash.qma --target elf -lib -o build/stdelf/hash.bin` | std/hash.qma:L1-55；docs/03-stdlib.md:L30；1 个调用方 import（tests/t76_codec.qma） | — | S | ⬜ 由门禁覆盖 |
| A16 | A-ports | `std/hex.qma`（111 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/hex.qma --target elf -lib -o build/stdelf/hex.bin` | std/hex.qma:L1-111；docs/03-stdlib.md:L31；17 个调用方 import（tests/selfhost/s45_aesmain.qma） | — | S | ⬜ 由门禁覆盖 |
| A17 | A-ports | `std/http.qma`（1169 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/http.qma --target elf -lib -o build/stdelf/http.bin` | std/http.qma:L1-1169；docs/03-stdlib.md:L32；5 个调用方 import（examples/http_demo.qma） | PRE-A | L | ❌ 依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A |
| A18 | A-ports | `std/http_chunk.qma`（173 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/http_chunk.qma --target elf -lib -o build/stdelf/http_chunk.bin` | std/http_chunk.qma:L1-173；docs/03-stdlib.md:L33；1 个调用方 import（tests/t158_chunk.qma） | — | S | ⬜ 由门禁覆盖 |
| A19 | A-ports | `std/httpc.qma`（449 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/httpc.qma --target elf -lib -o build/stdelf/httpc.bin` | std/httpc.qma:L1-449；docs/03-stdlib.md:L34；2 个调用方 import（tests/t168_httpc_bulk.qma） | — | M | ⬜ 由门禁覆盖 |
| A20 | A-ports | `std/httpc_net.qma`（542 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/httpc_net.qma --target elf -lib -o build/stdelf/httpc_net.bin` | std/httpc_net.qma:L1-542；docs/03-stdlib.md:L35；2 个调用方 import（tests/t168_httpc_bulk.qma） | PRE-A | M | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A21 | A-ports | `std/httpdate.qma`（257 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/httpdate.qma --target elf -lib -o build/stdelf/httpdate.bin` | std/httpdate.qma:L1-257；docs/03-stdlib.md:L36；1 个调用方 import（tests/t112_httpdate.qma） | — | M | ⬜ 由门禁覆盖 |
| A22 | A-ports | `std/json.qma`（1176 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/json.qma --target elf -lib -o build/stdelf/json.bin` | std/json.qma:L1-1176；docs/03-stdlib.md:L37；2 个调用方 import（tests/selfhost/s90_str_escapes.qma） | — | L | ⬜ 由门禁覆盖 |
| A23 | A-ports | `std/kv.qma`（334 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/kv.qma --target elf -lib -o build/stdelf/kv.bin` | std/kv.qma:L1-334；docs/03-stdlib.md:L38；2 个调用方 import（tests/kv_fixture.qma） | PRE-A | M | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A24 | A-ports | `std/log.qma`（347 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/log.qma --target elf -lib -o build/stdelf/log.bin` | std/log.qma:L1-347；docs/03-stdlib.md:L39；6 个调用方 import（tests/log_streams.qma） | — | M | ⬜ 由门禁覆盖 |
| A25 | A-ports | `std/logfile.qma`（312 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/logfile.qma --target elf -lib -o build/stdelf/logfile.bin` | std/logfile.qma:L1-312；docs/03-stdlib.md:L40；1 个调用方 import（tests/t131_log.qma） | PRE-A | M | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A26 | A-ports | `std/lru.qma`（291 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/lru.qma --target elf -lib -o build/stdelf/lru.bin` | std/lru.qma:L1-291；docs/03-stdlib.md:L41；1 个调用方 import（tests/t78_lru.qma） | — | M | ⬜ 由门禁覆盖 |
| A27 | A-ports | `std/math.qma`（825 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/math.qma --target elf -lib -o build/stdelf/math.bin` | std/math.qma:L1-825；docs/03-stdlib.md:L42；2 个调用方 import（tests/t64_math.qma）；**v5.57 起 `--target elf -lib` 可编**（与 A11 同因：ELF 运行期 f64 解析落地）；门禁必过档覆盖（REQUIRED_FLOOR=65） | — | L | ⬜ 由门禁覆盖 |
| A28 | A-ports | `std/md5.qma`（301 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/md5.qma --target elf -lib -o build/stdelf/md5.bin` | std/md5.qma:L1-301；docs/03-stdlib.md:L43；1 个调用方 import（tests/t80_md5.qma） | — | M | ⬜ 由门禁覆盖 |
| A29 | A-ports | `std/mem.qma`（439 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/mem.qma --target elf -lib -o build/stdelf/mem.bin` | std/mem.qma:L1-439；docs/03-stdlib.md:L44；3 个调用方 import（tests/t143_parshard.qma） | — | M | ⬜ 由门禁覆盖 |
| A30 | A-ports | `std/mime.qma`（215 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/mime.qma --target elf -lib -o build/stdelf/mime.bin` | std/mime.qma:L1-215；docs/03-stdlib.md:L45；1 个调用方 import（tests/t106_weblib.qma） | — | M | ⬜ 由门禁覆盖 |
| A31 | A-ports | `std/multipart.qma`（172 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/multipart.qma --target elf -lib -o build/stdelf/multipart.bin` | std/multipart.qma:L1-172；docs/03-stdlib.md:L46；1 个调用方 import（tests/t111_multipart.qma） | — | S | ⬜ 由门禁覆盖 |
| A32 | A-ports | `std/net.qma`（283 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net.qma --target elf -lib -o build/stdelf/net.bin` | std/net.qma:L1-283；docs/03-stdlib.md:L47；16 个调用方 import（examples/echo_concurrent.qma） | — | M | ⬜ 由门禁覆盖 |
| A33 | A-ports | `std/net/addr.qma`（328 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/addr.qma --target elf -lib -o build/stdelf/net_addr.bin` | std/net/addr.qma:L1-328；docs/03-stdlib.md:L48；2 个调用方 import（tests/t140_net6.qma） | — | M | ⬜ 由门禁覆盖 |
| A34 | A-ports | `std/net/core.qma`（319 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/core.qma --target elf -lib -o build/stdelf/net_core.bin` | std/net/core.qma:L1-319；docs/03-stdlib.md:L49；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ 由门禁覆盖 |
| A35 | A-ports | `std/net/dns.qma`（410 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/dns.qma --target elf -lib -o build/stdelf/net_dns.bin` | std/net/dns.qma:L1-410；docs/03-stdlib.md:L50；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ 由门禁覆盖 |
| A36 | A-ports | `std/net/reactor.qma`（387 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/reactor.qma --target elf -lib -o build/stdelf/net_reactor.bin` | std/net/reactor.qma:L1-387；docs/03-stdlib.md:L51；2 个调用方 import（examples/echo_reactor.qma） | PRE-A | M | ❌ 依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A |
| A37 | A-ports | `std/net/reactor_linux.qma`（263 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/reactor_linux.qma --target elf -lib -o build/stdelf/net_reactor_linux.bin` | std/net/reactor_linux.qma:L1-263；docs/03-stdlib.md:L52；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ 由门禁覆盖 |
| A38 | A-ports | `std/net/udp.qma`（53 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/udp.qma --target elf -lib -o build/stdelf/net_udp.bin` | std/net/udp.qma:L1-53；docs/03-stdlib.md:L53；2 个调用方 import（tests/t192_qlmc_udp_send.qma） | — | S | ⬜ 由门禁覆盖 |
| A39 | A-ports | `std/net/udp6.qma`（60 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/udp6.qma --target elf -lib -o build/stdelf/net_udp6.bin` | std/net/udp6.qma:L1-60；docs/03-stdlib.md:L54；1 个调用方 import（tests/t173_udp6.qma）；实测 `--target elf -lib` 编译期明确拒绝：`udp_*6 系列尚未实现 ELF 后端（v4.322 只补了 IPv4 UDP）`；`--target pe -lib` 可编（47616 B） | — | S | ❌ udp_*6 系列未实现 ELF 后端（v4.322 只补了 IPv4 UDP） |
| A40 | A-ports | `std/p256.qma`（680 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/p256.qma --target elf -lib -o build/stdelf/p256.bin` | std/p256.qma:L1-680；docs/03-stdlib.md:L55；1 个调用方 import（tests/t67_ecdsa.qma） | — | L | ⬜ 由门禁覆盖 |
| A41 | A-ports | `std/p384.qma`（598 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/p384.qma --target elf -lib -o build/stdelf/p384.bin` | std/p384.qma:L1-598；docs/03-stdlib.md:L56；1 个调用方 import（tests/t160_p384.qma） | — | M | ⬜ 由门禁覆盖 |
| A42 | A-ports | `std/park.qma`（69 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/park.qma --target elf -lib -o build/stdelf/park.bin` | std/park.qma:L1-69；docs/03-stdlib.md:L57；1 个调用方 import（tests/t170_wg_park.qma） | PRE-A | S | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A43 | A-ports | `std/park_linux.qma`（93 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/park_linux.qma --target elf -lib -o build/stdelf/park_linux.bin` | std/park_linux.qma:L1-93；docs/03-stdlib.md:L58；1 个调用方 import（tests/t172_park_linux.qma） | — | S | ⬜ 由门禁覆盖 |
| A44 | A-ports | `std/path.qma`（156 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/path.qma --target elf -lib -o build/stdelf/path.bin` | std/path.qma:L1-156；docs/03-stdlib.md:L59；1 个调用方 import（tests/t114_path.qma） | — | S | ⬜ 由门禁覆盖 |
| A45 | A-ports | `std/rand.qma`（75 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/rand.qma --target elf -lib -o build/stdelf/rand.bin` | std/rand.qma:L1-75；docs/03-stdlib.md:L60；3 个调用方 import（tests/t175_static_words.qma） | — | S | ⬜ 由门禁覆盖 |
| A46 | A-ports | `std/rand_cs.qma`（51 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/rand_cs.qma --target elf -lib -o build/stdelf/rand_cs.bin` | std/rand_cs.qma:L1-51；docs/03-stdlib.md:L61；1 个调用方 import（tests/t175_rand_cs.qma） | PRE-A | S | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A47 | A-ports | `std/regex.qma`（721 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/regex.qma --target elf -lib -o build/stdelf/regex.bin` | std/regex.qma:L1-721；docs/03-stdlib.md:L62；1 个调用方 import（tests/t99_regex.qma） | — | L | ⬜ 由门禁覆盖 |
| A48 | A-ports | `std/region.qma`（171 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/region.qma --target elf -lib -o build/stdelf/region.bin` | std/region.qma:L1-171；docs/03-stdlib.md:L63；1 个调用方 import（tests/selfhost/s105_arena_loop.qma） | — | S | ⬜ 由门禁覆盖 |
| A49 | A-ports | `std/router.qma`（238 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/router.qma --target elf -lib -o build/stdelf/router.bin` | std/router.qma:L1-238；docs/03-stdlib.md:L64；2 个调用方 import（tests/t106_weblib.qma） | — | M | ⬜ 由门禁覆盖 |
| A50 | A-ports | `std/rsa.qma`（401 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/rsa.qma --target elf -lib -o build/stdelf/rsa.bin` | std/rsa.qma:L1-401；docs/03-stdlib.md:L65；2 个调用方 import（tests/t71_rsa.qma） | — | M | ⬜ 由门禁覆盖 |
| A51 | A-ports | `std/serialize.qma`（117 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/serialize.qma --target elf -lib -o build/stdelf/serialize.bin` | std/serialize.qma:L1-117；docs/03-stdlib.md:L66；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | S | ⬜ 由门禁覆盖 |
| A52 | A-ports | `std/session.qma`（108 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/session.qma --target elf -lib -o build/stdelf/session.bin` | std/session.qma:L1-108；docs/03-stdlib.md:L67；1 个调用方 import（tests/t110_session.qma） | — | S | ⬜ 由门禁覆盖 |
| A53 | A-ports | `std/set.qma`（176 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/set.qma --target elf -lib -o build/stdelf/set.bin` | std/set.qma:L1-176；docs/03-stdlib.md:L68；1 个调用方 import（tests/t74_set_deque.qma） | — | S | ⬜ 由门禁覆盖 |
| A54 | A-ports | `std/sha1.qma`（176 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sha1.qma --target elf -lib -o build/stdelf/sha1.bin` | std/sha1.qma:L1-176；docs/03-stdlib.md:L69；2 个调用方 import（tests/t177_ws_sse.qma） | — | S | ⬜ 由门禁覆盖 |
| A55 | A-ports | `std/sha256.qma`（751 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sha256.qma --target elf -lib -o build/stdelf/sha256.bin` | std/sha256.qma:L1-751；docs/03-stdlib.md:L70；1 个调用方 import（tests/t43_sha256.qma） | — | L | ⬜ 由门禁覆盖 |
| A56 | A-ports | `std/sha512.qma`（426 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sha512.qma --target elf -lib -o build/stdelf/sha512.bin` | std/sha512.qma:L1-426；docs/03-stdlib.md:L71；1 个调用方 import（tests/t95_hash512.qma） | — | M | ⬜ 由门禁覆盖 |
| A57 | A-ports | `std/sort.qma`（81 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sort.qma --target elf -lib -o build/stdelf/sort.bin` | std/sort.qma:L1-81；docs/03-stdlib.md:L72；1 个调用方 import（tests/t58_stdmin.qma） | — | S | ⬜ 由门禁覆盖 |
| A58 | A-ports | `std/sse.qma`（265 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sse.qma --target elf -lib -o build/stdelf/sse.bin` | std/sse.qma:L1-265；docs/03-stdlib.md:L73；2 个调用方 import（examples/sse_demo.qma） | PRE-A | M | ❌ 依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A |
| A59 | A-ports | `std/staticfile.qma`（273 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/staticfile.qma --target elf -lib -o build/stdelf/staticfile.bin` | std/staticfile.qma:L1-273；docs/03-stdlib.md:L74；2 个调用方 import（tests/t107_staticfile.qma） | — | M | ⬜ 由门禁覆盖 |
| A60 | A-ports | `std/str.qma`（579 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/str.qma --target elf -lib -o build/stdelf/str.bin` | std/str.qma:L1-579；docs/03-stdlib.md:L75；24 个调用方 import（examples/http_gzip.qma） | — | M | ⬜ 由门禁覆盖 |
| A61 | A-ports | `std/sync.qma`（314 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sync.qma --target elf -lib -o build/stdelf/sync.bin` | std/sync.qma:L1-314；docs/03-stdlib.md:L76；6 个调用方 import（tests/t121_syncmpmc.qma） | — | M | ⬜ 由门禁覆盖 |
| A62 | A-ports | `std/time.qma`（16 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/time.qma --target elf -lib -o build/stdelf/time.bin` | std/time.qma:L1-16；docs/03-stdlib.md:L77；1 个调用方 import（tests/t70_times.qma） | — | S | ⬜ 由门禁覆盖 |
| A63 | A-ports | `std/timer.qma`（264 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/timer.qma --target elf -lib -o build/stdelf/timer.bin` | std/timer.qma:L1-264；docs/03-stdlib.md:L78；2 个调用方 import（tests/t132_timer.qma） | — | M | ⬜ 由门禁覆盖 |
| A64 | A-ports | `std/tls13.qma`（356 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/tls13.qma --target elf -lib -o build/stdelf/tls13.bin` | std/tls13.qma:L1-356；docs/03-stdlib.md:L79；4 个调用方 import（examples/https_get.qma） | — | M | ⬜ 由门禁覆盖 |
| A65 | A-ports | `std/tls_client.qma`（506 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/tls_client.qma --target elf -lib -o build/stdelf/tls_client.bin` | std/tls_client.qma:L1-506；docs/03-stdlib.md:L80；4 个调用方 import（examples/https_get.qma） | — | M | ⬜ 由门禁覆盖 |
| A66 | A-ports | `std/tls_net.qma`（193 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/tls_net.qma --target elf -lib -o build/stdelf/tls_net.bin` | std/tls_net.qma:L1-193；docs/03-stdlib.md:L81；3 个调用方 import（examples/https_get.qma） | PRE-A | S | ❌ 依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A |
| A67 | A-ports | `std/ucore.qma`（663 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/ucore.qma --target elf -lib -o build/stdelf/ucore.bin` | std/ucore.qma:L1-663；docs/03-stdlib.md:L82；1 个调用方 import（tests/t200_ucore.qma） | — | L | ⬜ 由门禁覆盖 |
| A68 | A-ports | `std/url.qma`（501 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/url.qma --target elf -lib -o build/stdelf/url.bin` | std/url.qma:L1-501；docs/03-stdlib.md:L83；1 个调用方 import（tests/t45_url.qma） | — | M | ⬜ 由门禁覆盖 |
| A69 | A-ports | `std/utf8.qma`（214 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/utf8.qma --target elf -lib -o build/stdelf/utf8.bin` | std/utf8.qma:L1-214；docs/03-stdlib.md:L84；1 个调用方 import（tests/t75_utf8.qma） | — | M | ⬜ 由门禁覆盖 |
| A70 | A-ports | `std/uuid.qma`（120 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/uuid.qma --target elf -lib -o build/stdelf/uuid.bin` | std/uuid.qma:L1-120；docs/03-stdlib.md:L85；1 个调用方 import（tests/t115_uuid.qma） | — | S | ⬜ 由门禁覆盖 |
| A71 | A-ports | `std/ws.qma`（605 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/ws.qma --target elf -lib -o build/stdelf/ws.bin` | std/ws.qma:L1-605；docs/03-stdlib.md:L86；2 个调用方 import（examples/ws_demo.qma） | PRE-A | L | ❌ 依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A |
| A72 | A-ports | `std/x25519.qma`（410 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x25519.qma --target elf -lib -o build/stdelf/x25519.bin` | std/x25519.qma:L1-410；docs/03-stdlib.md:L87；1 个调用方 import（tests/t65_x25519.qma） | — | M | ⬜ 由门禁覆盖 |
| A73 | A-ports | `std/x509.qma`（1009 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x509.qma --target elf -lib -o build/stdelf/x509.bin` | std/x509.qma:L1-1009；docs/03-stdlib.md:L88；4 个调用方 import（examples/https_get.qma） | — | L | ⬜ 由门禁覆盖 |
| A74 | A-ports | `std/x509roots.qma`（128 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x509roots.qma --target elf -lib -o build/stdelf/x509roots.bin` | std/x509roots.qma:L1-128；docs/03-stdlib.md:L89；1 个调用方 import（tests/t159_roots.qma） | — | S | ⬜ 由门禁覆盖 |

## 4. B-diff（200 项：147 直接 + 53 前置）

### 4.1 按覆盖状态重排（注册档由 `CASES` 精确判）

| 覆盖状态 | 数量 | 判定依据 | 处置 |
|---|---:|---|---|
| 已注册（`CASES`） | 31 | `tests/qlmc_test.py` 的 `CASES` 精确命中 | 移出待办（已过时，§9） |
| 已有夹具未注册 | 147 | 有 `tests/*.qma`，但不在 `CASES`；含零引用 29 个 | 本清单 B 项（直接） |
| 无夹具 | 0 | B-diff 的对象就是夹具 | — |
| 需平台 | 53 | 网络/线程/文件/时钟/`@ffi`/`syscall` 标记 | 本清单 B 项（前置 PRE-B） |
| **合计** | **231** | | |

> 反查命令（check_cases v2）：`python3 tools/dev/check_cases.py --report -v` 现在同时覆盖 `tests/selfhost/` 与根 `tests/*.qma`，输出本表的“已注册 / 已有夹具未注册 / 零引用 / 需平台”分布；差分档只认 `CASES`，`run_win_tests.py` 的 `case_selfcheck*` 只算 stage-0 引用。零引用数的机器口径与 `enum_diff()` 的整行文本口径可能差几项（AST 能认出 `os.path.join` 拆路径，文本扫描认不出）；本表的 29 是 `enum_diff()` 口径，`check_cases` 报 14 个可执行零引用（差额来自它认得出 `os.path.join` 拆路径与裸基名）。

### 4.2 任务表

判据统一为四格差分：`python3 tools/dev/diff_sweep.py tests/<name>.qma --qlmc build/qlmc.exe`；网络/超时类加 `--timeout 60`。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| B001 | B-diff | `tests/array_bounds.qma`（6 行） | `python3 tools/dev/diff_sweep.py tests/array_bounds.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1032（stage-0 build） 等 2 处；四格 stdout+rc 全一致（越界 rc=1 + 两侧同文诊断），已进 CASES（47085b8）；✅ 47085b8 | — | S | ✅ |
| B002 | B-diff | `tests/chan_close_fail.qma`（9 行） | `python3 tools/dev/diff_sweep.py tests/chan_close_fail.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1276（列表/循环引用） 等 3 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B003 | B-diff | `tests/chan_double_close.qma`（9 行） | `python3 tools/dev/diff_sweep.py tests/chan_double_close.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1277（列表/循环引用） 等 3 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B004 | B-diff | `tests/dbg.qma`（15 行） | `python3 tools/dev/diff_sweep.py tests/dbg.qma --qlmc build/qlmc.exe` | tests/run_native_tests.sh:L84（sh）；四格 stdout+rc 全一致，已进 CASES（47085b8）；✅ 47085b8 | — | S | ✅ |
| B005 | B-diff | `tests/dbg2.qma`（10 行） | `python3 tools/dev/diff_sweep.py tests/dbg2.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致，已进 CASES（47085b8）；✅ 47085b8 | — | S | ✅ |
| B006 | B-diff | `tests/divmod.qma`（14 行） | `python3 tools/dev/diff_sweep.py tests/divmod.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1246（引用） 等 4 处；四格 stdout+rc 全一致（498 字节），已进 CASES（47085b8）；✅ 47085b8 | — | S | ✅ |
| B007 | B-diff | `tests/extern_decl.qma`（11 行） | `python3 tools/dev/diff_sweep.py tests/extern_decl.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L313（sh）；平台标记：@ffi/extern | PRE-B | S | ⬜ |
| B008 | B-diff | `tests/kv_fixture.qma`（60 行） | `python3 tools/dev/diff_sweep.py tests/kv_fixture.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用；四格实测：PE rc1/rc1（夹具需要 `<db路径> <模式>` 两个 argv，运行器不传参 → 两侧都走 assert 用法分支），ELF 两侧都编不出（`std/kv` 走 `CreateFileA` @ffi，ELF 后端无外部符号）；横向 - | — | S | ❌ 无有效差分：夹具是多进程、带 argv 的 `std/kv` 场景，diff_sweep/qlmc_test 都不传参；ELF 侧 @ffi 结构两侧都 SKIP；留待带 argv 的专用门禁，本批不硬注册 |
| B009 | B-diff | `tests/log_streams.qma`（15 行） | `python3 tools/dev/diff_sweep.py tests/log_streams.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L967（stage-0 build）；diff_sweep/qlmc_test 的 stdout 判据加带日期 ISO 时间戳归一化（只抹时间戳，数字不抹），四格 stdout+rc 全一致，已进 CASES（286bfa3） | — | S | ✅ 286bfa3 |
| B010 | B-diff | `tests/map_bounds.qma`（7 行） | `python3 tools/dev/diff_sweep.py tests/map_bounds.qma --qlmc build/qlmc.exe` | tests/run_native_tests.sh:L233（sh） 等 2 处；四格 stdout+rc 全一致（缺键 rc=1 + 两侧同文诊断），已进 CASES（47085b8）；✅ 47085b8 | — | S | ✅ |
| B011 | B-diff | `tests/net_connect_linux.qma`（13 行） | `python3 tools/dev/diff_sweep.py tests/net_connect_linux.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L367（sh）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B012 | B-diff | `tests/net_echo_linux.qma`（27 行） | `python3 tools/dev/diff_sweep.py tests/net_echo_linux.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L339（sh）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B013 | B-diff | `tests/s_lcg_branch_sound.qma`（109 行） | `python3 tools/dev/diff_sweep.py tests/s_lcg_branch_sound.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致，已进 CASES（6b55b6c）；✅ 6b55b6c | — | S | ✅ |
| B014 | B-diff | `tests/s_tail_ret0.qma`（13 行） | `python3 tools/dev/diff_sweep.py tests/s_tail_ret0.qma --qlmc build/qlmc.exe` | v5.24 四格一致并进 CASES（989e357）；**v5.27 起移出 CASES**：返回类型检查让 stage-0 按设计拒绝裸 `return`（v5.27 CHANGELOG §二(c)），qlmc 侧覆盖改由 `tests/test_qlmc_tail.py` 的 `RET0_OUTPUT` 承担（711a449）；✅ 989e357 | — | S | ✅ |
| B015 | B-diff | `tests/selftest.qma`（33 行） | `python3 tools/dev/diff_sweep.py tests/selftest.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；qlmc 落地顶层 test 块（token 层改写 + 合成入口，与 stage-0 with_test_runner 同口径），四格 stdout+rc 全一致，已进 CASES（fd939e3） | — | S | ✅ fd939e3 |
| B016 | B-diff | `tests/slice_bounds.qma`（8 行） | `python3 tools/dev/diff_sweep.py tests/slice_bounds.qma --qlmc build/qlmc.exe` | tests/run_native_tests.sh:L223（sh）；qlmc 落地 slice_of 零拷贝内建（数组→完整切片视图，长度取编译期值），四格 stdout+rc 全一致（越界 rc=1 两侧同文），已进 CASES（fd939e3） | — | S | ✅ fd939e3 |
| B017 | B-diff | `tests/str_bounds.qma`（7 行） | `python3 tools/dev/diff_sweep.py tests/str_bounds.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1293（stage-0 build） 等 4 处；四格 stdout+rc 全一致（越界 rc=1 + 两侧同文诊断），已进 CASES（47085b8）；✅ 47085b8 | — | S | ✅ |
| B018 | B-diff | `tests/t1.qma`（4 行） | `python3 tools/dev/diff_sweep.py tests/t1.qma --qlmc build/qlmc.exe` | tests/run_native_tests.sh:L84（sh） 等 3 处；四格 stdout+rc 全一致（test/t1），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B019 | B-diff | `tests/t10.qma`（36 行） | `python3 tools/dev/diff_sweep.py tests/t10.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2240（case_selfcheck，仅 stage-0） 等 3 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B020 | B-diff | `tests/t100_interp.qma`（64 行） | `python3 tools/dev/diff_sweep.py tests/t100_interp.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2017（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（interp ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B021 | B-diff | `tests/t101_bounds.qma`（132 行） | `python3 tools/dev/diff_sweep.py tests/t101_bounds.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2019（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 19: 顶层期望 fn / const / struct`（该行是 `interface Shape {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明（stage-0 接受），四格能力分叉（一侧编不过），无法注册差分 |
| B022 | B-diff | `tests/t102_generic_impl.qma`（127 行） | `python3 tools/dev/diff_sweep.py tests/t102_generic_impl.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2021（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 16: 顶层期望 fn / const / struct`（该行是 `interface Show {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明（stage-0 接受），四格能力分叉，无法注册差分 |
| B023 | B-diff | `tests/t103_generic_enum.qma`（134 行） | `python3 tools/dev/diff_sweep.py tests/t103_generic_enum.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2023（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 15: 期望标点 #3`（该行是 `enum Opt[T] {`），stage-0 可编可跑| — | S | ❌ qlmc 不支持泛型 `enum Opt[T]`（stage-0 接受），四格能力分叉，无法注册差分 |
| B024 | B-diff | `tests/t104_generic_enum_impl.qma`（100 行） | `python3 tools/dev/diff_sweep.py tests/t104_generic_enum_impl.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2025（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 17: 顶层期望 fn / const / struct`（该行是 `interface Show {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明（stage-0 接受），四格能力分叉，无法注册差分 |
| B025 | B-diff | `tests/t105_strorder.qma`（102 行） | `python3 tools/dev/diff_sweep.py tests/t105_strorder.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2027（case_selfcheck，仅 stage-0）；v5.41 修模板 token 空间错配（`std/gen` 模板下标按模块流而非主文件索引，bd923c2），四格 stdout+rc 全一致（str order ok），已进 CASES（bd923c2）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ bd923c2 |
| B026 | B-diff | `tests/t106_weblib.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t106_weblib.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2029（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（50883a4）；elf_diff 逐字节一致（10 字节 rc=0） | — | S | ✅ 50883a4 |
| B027 | B-diff | `tests/t107_staticfile.qma`（75 行） | `python3 tools/dev/diff_sweep.py tests/t107_staticfile.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2031（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（eba1ae6）；elf_diff 逐字节一致（14 字节 rc=0） | — | S | ✅ eba1ae6 |
| B028 | B-diff | `tests/t108_staticserve.qma`（75 行） | `python3 tools/dev/diff_sweep.py tests/t108_staticserve.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2033（case_selfcheck，仅 stage-0）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B029 | B-diff | `tests/t109_cookie.qma`（58 行） | `python3 tools/dev/diff_sweep.py tests/t109_cookie.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2035（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f9ab3fb）；elf_diff 逐字节一致（10 字节 rc=0） | — | S | ✅ f9ab3fb |
| B030 | B-diff | `tests/t11.qma`（50 行） | `python3 tools/dev/diff_sweep.py tests/t11.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1246（引用） 等 5 处；四格实测：qlmc `line 11: 本版 struct 字段不支持聚合类型（struct/enum/数组/切片/闭包）`（stage-0 可编可跑） | — | S | ❌ qlmc 拒绝 struct 聚合字段（stage-0 接受），能力分叉；该语言特性约 4–6 人日，本批不硬做 |
| B031 | B-diff | `tests/t110_session.qma`（66 行） | `python3 tools/dev/diff_sweep.py tests/t110_session.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2049（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（023d383）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ 023d383 |
| B032 | B-diff | `tests/t111_multipart.qma`（67 行） | `python3 tools/dev/diff_sweep.py tests/t111_multipart.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2051（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（d2228be）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ d2228be |
| B033 | B-diff | `tests/t112_httpdate.qma`（52 行） | `python3 tools/dev/diff_sweep.py tests/t112_httpdate.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2053（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（e56ae46）；elf_diff 逐字节一致（12 字节 rc=0） | — | S | ✅ e56ae46 |
| B034 | B-diff | `tests/t113_csv.qma`（70 行） | `python3 tools/dev/diff_sweep.py tests/t113_csv.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2055（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（a7e16c3）；elf_diff 逐字节一致（7 字节 rc=0） | — | S | ✅ a7e16c3 |
| B035 | B-diff | `tests/t114_path.qma`（59 行） | `python3 tools/dev/diff_sweep.py tests/t114_path.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2057（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（6e6b223）；elf_diff 逐字节一致（8 字节 rc=0） | — | S | ✅ 6e6b223 |
| B036 | B-diff | `tests/t115_derive.qma`（143 行） | `python3 tools/dev/diff_sweep.py tests/t115_derive.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2037（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 17: 只支持 @ffi("dll", "Sym")`（该行是 `@derive(Json, Eq, Show)`），stage-0 可编可跑| — | S | ❌ qlmc 不支持 `@derive(...)` 属性宏，四格能力分叉（一侧编不过），无法注册差分 |
| B037 | B-diff | `tests/t115_uuid.qma`（66 行） | `python3 tools/dev/diff_sweep.py tests/t115_uuid.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2074（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（e2f779e）；elf_diff 逐字节一致（8 字节 rc=0） | — | S | ✅ e2f779e |
| B038 | B-diff | `tests/t116_iface_multi.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t116_iface_multi.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1816（case_selfcheck，仅 stage-0） 等 3 处；四格实测：qlmc `line 8: 顶层期望 fn / const / struct`（该行是 `interface Show {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明，四格能力分叉（一侧编不过），无法注册差分 |
| B039 | B-diff | `tests/t116_ownview.qma`（91 行） | `python3 tools/dev/diff_sweep.py tests/t116_ownview.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2076（case_selfcheck，仅 stage-0）；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B040 | B-diff | `tests/t117_simdintdot.qma`（149 行） | `python3 tools/dev/diff_sweep.py tests/t117_simdintdot.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2014（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B041 | B-diff | `tests/t118_iface_own.qma`（105 行） | `python3 tools/dev/diff_sweep.py tests/t118_iface_own.qma --qlmc build/qlmc.exe` | tests/a64_iface_test.py:L55（列表/循环引用）；四格实测：qlmc `line 9: 顶层期望 fn / const / struct`（该行是 `interface Node {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明（stage-0 接受），四格能力分叉，无法注册差分 |
| B042 | B-diff | `tests/t119_doc.qma`（37 行） | `python3 tools/dev/diff_sweep.py tests/t119_doc.qma --qlmc build/qlmc.exe` | tests/doc_test.py:L137（引用） 等 6 处；qlmc 落地顶层 test 块后四格 stdout+rc 全一致（doc comment 语义不变），已进 CASES（fd939e3） | — | S | ✅ fd939e3 |
| B043 | B-diff | `tests/t119_drop.qma`（317 行） | `python3 tools/dev/diff_sweep.py tests/t119_drop.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1873（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 21: 顶层期望 fn / const / struct`（该行是 `impl R : Drop {`），stage-0 可编可跑| — | M | ❌ qlmc 无 `impl ... : Drop` 语法（stage-0 接受），四格能力分叉，无法注册差分 |
| B044 | B-diff | `tests/t12.qma`（118 行） | `python3 tools/dev/diff_sweep.py tests/t12.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1247（列表/循环引用） 等 2 处；四格实测：qlmc `line 14: 期望标点 #2`（stage-0 可编可跑） | — | S | ❌ qlmc 语法子集在 L14 就断（stage-0 可编可跑），能力分叉 |
| B045 | B-diff | `tests/t120_ffi.qma`（97 行） | `python3 tools/dev/diff_sweep.py tests/t120_ffi.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1380（stage-0 build） 等 2 处；平台标记：@ffi/extern+时钟/定时器 | PRE-B | S | ⬜ |
| B046 | B-diff | `tests/t121_syncmpmc.qma`（132 行） | `python3 tools/dev/diff_sweep.py tests/t121_syncmpmc.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1820（case_selfcheck，仅 stage-0）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B047 | B-diff | `tests/t122_syncport.qma`（51 行） | `python3 tools/dev/diff_sweep.py tests/t122_syncport.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1824（case_selfcheck，仅 stage-0） 等 2 处；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ f50c13d |
| B048 | B-diff | `tests/t123_derive_enum.qma`（131 行） | `python3 tools/dev/diff_sweep.py tests/t123_derive_enum.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2043（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 13: 只支持 @ffi("dll", "Sym")`（该行是 `@derive(Json, Eq, Show)`），stage-0 可编可跑| — | S | ❌ qlmc 不支持 `@derive(...)` 属性宏（stage-0 接受），四格能力分叉，无法注册差分 |
| B049 | B-diff | `tests/t124_macro.qma`（99 行） | `python3 tools/dev/diff_sweep.py tests/t124_macro.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2045（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 15: 顶层期望 fn / const / struct`（该行是 `macro require_range(...)`），stage-0 可编可跑| — | S | ❌ qlmc 无语句宏（`macro`）语法，四格能力分叉（一侧编不过），无法注册差分 |
| B050 | B-diff | `tests/t125_refl_dyn.qma`（57 行） | `python3 tools/dev/diff_sweep.py tests/t125_refl_dyn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2047（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 12: 期望标点 #2`（enum 变体带字段 `Circle(r: int)`），stage-0 可编可跑| — | S | ❌ qlmc 不支持 enum 变体带字段（stage-0 接受），四格能力分叉，无法注册差分 |
| B051 | B-diff | `tests/t126_closure.qma`（118 行） | `python3 tools/dev/diff_sweep.py tests/t126_closure.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1871（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 7: 未知类型 closure`，stage-0 可编可跑| — | S | ❌ qlmc 前端无 `closure` 类型，四格能力分叉（一侧编不过），无法注册差分 |
| B052 | B-diff | `tests/t127_kv.qma`（102 行） | `python3 tools/dev/diff_sweep.py tests/t127_kv.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2117（case_selfcheck，仅 stage-0） 等 2 处；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B053 | B-diff | `tests/t128_mainret.qma`（48 行） | `python3 tools/dev/diff_sweep.py tests/t128_mainret.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2118（stage-0 case_output）；四格 stdout+rc 全一致（test/t128_mainret），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B054 | B-diff | `tests/t13.qma`（114 行） | `python3 tools/dev/diff_sweep.py tests/t13.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格实测：qlmc `line 14: 期望标点 #2`（stage-0 可编可跑） | — | S | ❌ qlmc 语法子集在 L14 就断（stage-0 可编可跑），能力分叉 |
| B055 | B-diff | `tests/t130_router_dispatch.qma`（148 行） | `python3 tools/dev/diff_sweep.py tests/t130_router_dispatch.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格实测：qlmc 报 `引用了非 pub 声明 (1 处): 'h'`（stage-0 可编可跑）| — | S | ❌ qlmc 的 pub 检查口径与 stage-0 分叉（跨模块回调误报），四格能力分叉，无法注册差分 |
| B056 | B-diff | `tests/t131_log.qma`（198 行） | `python3 tools/dev/diff_sweep.py tests/t131_log.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2123（case_selfcheck，仅 stage-0）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B057 | B-diff | `tests/t132_timer.qma`（109 行） | `python3 tools/dev/diff_sweep.py tests/t132_timer.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1857（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B058 | B-diff | `tests/t13_spawn.qma`（56 行） | `python3 tools/dev/diff_sweep.py tests/t13_spawn.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1005（引用） 等 6 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B059 | B-diff | `tests/t14.qma`（80 行） | `python3 tools/dev/diff_sweep.py tests/t14.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（test/t14），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B060 | B-diff | `tests/t140_net6.qma`（123 行） | `python3 tools/dev/diff_sweep.py tests/t140_net6.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B061 | B-diff | `tests/t141_vecindex.qma`（73 行） | `python3 tools/dev/diff_sweep.py tests/t141_vecindex.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1859（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（test/t141_vecindex），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B062 | B-diff | `tests/t142_exitcode.qma`（23 行） | `python3 tools/dev/diff_sweep.py tests/t142_exitcode.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1204（stage-0 build）；四格 stdout+rc 全一致（test/t142_exitcode，rc=42），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B063 | B-diff | `tests/t143_parshard.qma`（116 行） | `python3 tools/dev/diff_sweep.py tests/t143_parshard.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1861（case_selfcheck，仅 stage-0）；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B064 | B-diff | `tests/t144_licm_bytes.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t144_licm_bytes.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2060（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（licm bytes ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B065 | B-diff | `tests/t145_licm_multiedge.qma`（34 行） | `python3 tools/dev/diff_sweep.py tests/t145_licm_multiedge.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2062（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（licm multiedge ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B066 | B-diff | `tests/t146_const_div.qma`（65 行） | `python3 tools/dev/diff_sweep.py tests/t146_const_div.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2064（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（const div ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B067 | B-diff | `tests/t147_itoa_magic.qma`（60 行） | `python3 tools/dev/diff_sweep.py tests/t147_itoa_magic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2066（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（t147 ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B068 | B-diff | `tests/t148_f64_xmm.qma`（95 行） | `python3 tools/dev/diff_sweep.py tests/t148_f64_xmm.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2068（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 12: 未知类型 float`，stage-0 可编可跑| — | S | ❌ qlmc 不认 `float` 类型名（stage-0 接受；qlmc 侧要写 f64），四格能力分叉，无法注册差分 |
| B069 | B-diff | `tests/t149_store_back.qma`（124 行） | `python3 tools/dev/diff_sweep.py tests/t149_store_back.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2070（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（t149 ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B070 | B-diff | `tests/t150_flag_loop.qma`（104 行） | `python3 tools/dev/diff_sweep.py tests/t150_flag_loop.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2072（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（t150 ok），已进 CASES（337971c）| — | S | ✅ 337971c |
| B071 | B-diff | `tests/t151_interp_arith.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t151_interp_arith.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（test/t151_interp_arith），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B072 | B-diff | `tests/t152_interp_control.qma`（55 行） | `python3 tools/dev/diff_sweep.py tests/t152_interp_control.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（25 5），已进 CASES（337971c）| — | S | ✅ 337971c |
| B073 | B-diff | `tests/t153_interp_fn.qma`（48 行） | `python3 tools/dev/diff_sweep.py tests/t153_interp_fn.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（3628800 6），已进 CASES（337971c）| — | S | ✅ 337971c |
| B074 | B-diff | `tests/t154_interp_vec.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t154_interp_vec.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格实测：stage-0 侧硬失败 `下标赋值只能用于定长数组或切片`，qlmc 侧可编可跑 | — | S | ❌ stage-0 不支持 vec 下标赋值，四格能力分叉（一侧编不过），无法注册差分 |
| B075 | B-diff | `tests/t155_interp_struct.qma`（60 行） | `python3 tools/dev/diff_sweep.py tests/t155_interp_struct.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（3 4），已进 CASES（337971c）| — | S | ✅ 337971c |
| B076 | B-diff | `tests/t156_interp_enum.qma`（89 行） | `python3 tools/dev/diff_sweep.py tests/t156_interp_enum.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（1 2），已进 CASES（337971c）| — | S | ✅ 337971c |
| B077 | B-diff | `tests/t157_interp_closure.qma`（47 行） | `python3 tools/dev/diff_sweep.py tests/t157_interp_closure.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格实测：qlmc 报 `line 9: 未知类型 closure`，stage-0 可编可跑 | — | S | ❌ qlmc 前端无 `closure` 类型，四格能力分叉（一侧编不过），无法注册差分 |
| B078 | B-diff | `tests/t158_chunk.qma`（129 行） | `python3 tools/dev/diff_sweep.py tests/t158_chunk.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2079（case_selfcheck，仅 stage-0） 等 2 处；四格 PE OK/ELF OK/横向 same，已进 CASES（09a9427）；elf_diff 逐字节一致（9 字节 rc=0） | — | S | ✅ 09a9427 |
| B079 | B-diff | `tests/t159_roots.qma`（104 行） | `python3 tools/dev/diff_sweep.py tests/t159_roots.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2081（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 96: 返回类型不匹配：函数 _flip 声明返回 str，实际返回 int`（stage-0 可编可跑）| — | S | ❌ qlmc 返回值类型检查拒绝该形状（stage-0 接受），四格能力分叉，无法注册差分 |
| B080 | B-diff | `tests/t15_chan.qma`（43 行） | `python3 tools/dev/diff_sweep.py tests/t15_chan.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2254（stage-0 case_output） 等 3 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B081 | B-diff | `tests/t160_p384.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t160_p384.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2083（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 52: 返回类型不匹配：函数 _flip 声明返回 str，实际返回 int`（stage-0 可编可跑）| — | S | ❌ qlmc 返回值类型检查拒绝该形状（stage-0 接受），四格能力分叉，无法注册差分 |
| B082 | B-diff | `tests/t161_p384chain.qma`（82 行） | `python3 tools/dev/diff_sweep.py tests/t161_p384chain.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2084（case_selfcheck，仅 stage-0） 等 2 处；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ f50c13d |
| B083 | B-diff | `tests/t163_recvbatch.qma`（59 行） | `python3 tools/dev/diff_sweep.py tests/t163_recvbatch.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L793（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B084 | B-diff | `tests/t164_sendall.qma`（65 行） | `python3 tools/dev/diff_sweep.py tests/t164_sendall.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L794（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B085 | B-diff | `tests/t165_recvtimeout.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t165_recvtimeout.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L795（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B086 | B-diff | `tests/t166_recvbulk.qma`（113 行） | `python3 tools/dev/diff_sweep.py tests/t166_recvbulk.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L796（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B087 | B-diff | `tests/t168_httpc_bulk.qma`（212 行） | `python3 tools/dev/diff_sweep.py tests/t168_httpc_bulk.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2008（case_selfcheck_to，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | M | ⬜ |
| B088 | B-diff | `tests/t169_spin_wait.qma`（108 行） | `python3 tools/dev/diff_sweep.py tests/t169_spin_wait.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L801（case_selfcheck_to，仅 stage-0）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B089 | B-diff | `tests/t16_arrays.qma`（31 行） | `python3 tools/dev/diff_sweep.py tests/t16_arrays.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1722（stage-0 case_output） 等 3 处；四格实测：qlmc `len() 只支持 str 与 vec`（stage-0 可编可跑） | — | S | ❌ qlmc 的 len() 不接受定长数组（stage-0 接受），能力分叉 |
| B090 | B-diff | `tests/t170_wg_park.qma`（115 行） | `python3 tools/dev/diff_sweep.py tests/t170_wg_park.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L805（case_selfcheck_to，仅 stage-0）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B091 | B-diff | `tests/t171_syscall.qma`（55 行） | `python3 tools/dev/diff_sweep.py tests/t171_syscall.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L116（sh） 等 4 处；平台标记：syscall | PRE-B | S | ⬜ |
| B092 | B-diff | `tests/t172_park_linux.qma`（73 行） | `python3 tools/dev/diff_sweep.py tests/t172_park_linux.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L128（sh）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B093 | B-diff | `tests/t173_udp6.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t173_udp6.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2134（case_selfcheck_to，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B094 | B-diff | `tests/t174_peer_ip.qma`（177 行） | `python3 tools/dev/diff_sweep.py tests/t174_peer_ip.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2141（case_selfcheck_to，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B095 | B-diff | `tests/t175_rand_cs.qma`（32 行） | `python3 tools/dev/diff_sweep.py tests/t175_rand_cs.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1841（case_selfcheck，仅 stage-0）；四格实测：PE 两侧一致，ELF 两侧均编不过（stage-0 拒绝 @ffi；qlmc 撞 IAT 槽 38） | — | S | ❌ `import std/rand_cs` 是 @ffi 闭包，ELF 格只能 SKIP（PRE-A 未解）；PE 一致但四格判据不成立 |
| B096 | B-diff | `tests/t175_static_words.qma`（70 行） | `python3 tools/dev/diff_sweep.py tests/t175_static_words.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2147（case_selfcheck_to，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B097 | B-diff | `tests/t176_slot0_share.qma`（63 行） | `python3 tools/dev/diff_sweep.py tests/t176_slot0_share.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2154（case_selfcheck_to，仅 stage-0） 等 2 处；v5.52 的 qlmc 编 ELF 必报「ELF 目标上出现了 IAT 调用（槽 48）」（本批复现），v5.53 的「ELF 跳过不可达且直接调 @ffi 的函数体」修好后四格 PE OK/ELF OK/横向 same，已进 CASES（16af3fa）；elf_diff 逐字节一致（90 字节 rc=0） | — | S | ✅ 16af3fa |
| B098 | B-diff | `tests/t176_tls_policy.qma`（34 行） | `python3 tools/dev/diff_sweep.py tests/t176_tls_policy.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1844（case_selfcheck，仅 stage-0）；四格实测：PE 侧一致；ELF 侧 qlmc 内部错误 `ELF 目标上出现了 IAT 调用（槽 38）`（stage-0 可编可跑）；v5.53 的「ELF 跳过不可达且直接调 @ffi 的函数体」修好后四格 PE OK/ELF OK/横向 same（用 91d70e3 的 HEAD 冷编产物复核），已进 CASES（ff7819f）；elf_diff 逐字节一致（19 字节 rc=0）| — | S | ✅ ff7819f |
| B099 | B-diff | `tests/t177_tls_cv_gate.qma`（131 行） | `python3 tools/dev/diff_sweep.py tests/t177_tls_cv_gate.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1845（case_selfcheck，仅 stage-0）；四格实测：PE 侧一致；ELF 侧 qlmc 内部错误 `ELF 目标上出现了 IAT 调用（槽 38）`（stage-0 可编可跑）；v5.53 的「ELF 跳过不可达且直接调 @ffi 的函数体」修好后四格 PE OK/ELF OK/横向 same（用 91d70e3 的 HEAD 冷编产物复核），已进 CASES（ff7819f）；elf_diff 逐字节一致（20 字节 rc=0）| — | S | ✅ ff7819f |
| B100 | B-diff | `tests/t177_ws_sse.qma`（64 行） | `python3 tools/dev/diff_sweep.py tests/t177_ws_sse.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2159（case_selfcheck_to，仅 stage-0）；四格实测：PE 侧一致；ELF 侧 qlmc 内部错误 `ELF 目标上出现了 IAT 调用（槽 48）`（stage-0 可编可跑）；v5.53 的「ELF 跳过不可达且直接调 @ffi 的函数体」修好后四格 PE OK/ELF OK/横向 same（用 91d70e3 的 HEAD 冷编产物复核），已进 CASES（ff7819f）；elf_diff 逐字节一致（63 字节 rc=0）| — | S | ✅ ff7819f |
| B101 | B-diff | `tests/t178_phi_copy.qma`（70 行） | `python3 tools/dev/diff_sweep.py tests/t178_phi_copy.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2164（case_selfcheck_to，仅 stage-0）；四格 stdout+rc 全一致（PASS: 归纳变量化简后语义正确），已进 CASES（337971c）| — | S | ✅ 337971c |
| B102 | B-diff | `tests/t179_arg_types.qma`（55 行） | `python3 tools/dev/diff_sweep.py tests/t179_arg_types.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2168（case_selfcheck_to，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（58 字节 rc=0） | — | S | ✅ f50c13d |
| B103 | B-diff | `tests/t17_result.qma`（61 行） | `python3 tools/dev/diff_sweep.py tests/t17_result.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2258（case_selfcheck，仅 stage-0） 等 3 处；四格实测：qlmc `line 21, col 25: 非法字符 '?'`（stage-0 可编可跑） | — | S | ❌ qlmc 无 Result 的 `?` 运算符（stage-0 接受），能力分叉 |
| B104 | B-diff | `tests/t180_qlmc_builtins.qma`（83 行） | `python3 tools/dev/diff_sweep.py tests/t180_qlmc_builtins.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2179（case_selfcheck_to，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（36 字节 rc=0） | — | S | ✅ f50c13d |
| B105 | B-diff | `tests/t181_qlmc_lib.qma`（57 行） | `python3 tools/dev/diff_sweep.py tests/t181_qlmc_lib.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2180（case_selfcheck_to，仅 stage-0）；四格 stdout+rc 全一致（PASS: qlmc lib 模式与 mem_chr 语义正确），已进 CASES（a04cd04）；elf_diff 逐字节一致（46 字节 rc=0） | — | S | ✅ a04cd04 |
| B106 | B-diff | `tests/t182_qlmc_memdiff.qma`（67 行） | `python3 tools/dev/diff_sweep.py tests/t182_qlmc_memdiff.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2182（case_selfcheck_to，仅 stage-0）；四格 stdout+rc 全一致（PASS: mem_diff / mem_xchg 语义正确），已进 CASES（a04cd04）；elf_diff 逐字节一致（39 字节 rc=0） | — | S | ✅ a04cd04 |
| B107 | B-diff | `tests/t183_qlmc_vecpop.qma`（68 行） | `python3 tools/dev/diff_sweep.py tests/t183_qlmc_vecpop.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2184（case_selfcheck_to，仅 stage-0）；四格 stdout+rc 全一致（PASS: vec.pop() 语义正确），已进 CASES（a04cd04）；elf_diff 逐字节一致（29 字节 rc=0） | — | S | ✅ a04cd04 |
| B108 | B-diff | `tests/t184_qlmc_strptr.qma`（54 行） | `python3 tools/dev/diff_sweep.py tests/t184_qlmc_strptr.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2186（case_selfcheck_to，仅 stage-0）；四格 stdout+rc 全一致（PASS: str_ptr / target_arch 语义正确），已进 CASES（a04cd04）；elf_diff 逐字节一致（41 字节 rc=0） | — | S | ✅ a04cd04 |
| B109 | B-diff | `tests/t185_qlmc_winsock.qma`（82 行） | `python3 tools/dev/diff_sweep.py tests/t185_qlmc_winsock.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2188（case_selfcheck_to，仅 stage-0）；平台标记：@ffi/extern | PRE-B | S | ⬜ |
| B110 | B-diff | `tests/t186_qlmc_tcp.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t186_qlmc_tcp.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L396（引用）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B111 | B-diff | `tests/t187_qlmc_peer.qma`（35 行） | `python3 tools/dev/diff_sweep.py tests/t187_qlmc_peer.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B112 | B-diff | `tests/t188_qlmc_udp.qma`（31 行） | `python3 tools/dev/diff_sweep.py tests/t188_qlmc_udp.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B113 | B-diff | `tests/t189_qlmc_time.qma`（36 行） | `python3 tools/dev/diff_sweep.py tests/t189_qlmc_time.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2214（case_selfcheck_to，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B114 | B-diff | `tests/t190_qlmc_intcall.qma`（43 行） | `python3 tools/dev/diff_sweep.py tests/t190_qlmc_intcall.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2216（case_selfcheck_to，仅 stage-0）；四格 stdout+rc 全一致（t190 ok），已进 CASES（a04cd04）；elf_diff 逐字节一致（8 字节 rc=0） | — | S | ✅ a04cd04 |
| B115 | B-diff | `tests/t191_qlmc_fileio.qma`（31 行） | `python3 tools/dev/diff_sweep.py tests/t191_qlmc_fileio.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2218（case_selfcheck_to，仅 stage-0）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B116 | B-diff | `tests/t192_qlmc_udp_send.qma`（39 行） | `python3 tools/dev/diff_sweep.py tests/t192_qlmc_udp_send.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B117 | B-diff | `tests/t193_qlmc_udp6_send.qma`（33 行） | `python3 tools/dev/diff_sweep.py tests/t193_qlmc_udp6_send.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B118 | B-diff | `tests/t198_qlmc_tcp_connect.qma`（106 行） | `python3 tools/dev/diff_sweep.py tests/t198_qlmc_tcp_connect.qma --qlmc build/qlmc.exe --timeout 60` | tests/tcp_connect_e2e_test.py:L20（引用）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B119 | B-diff | `tests/t19_option.qma`（46 行） | `python3 tools/dev/diff_sweep.py tests/t19_option.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2259（case_selfcheck，仅 stage-0） 等 4 处；四格实测：qlmc `line 6: 期望类型`（stage-0 可编可跑） | — | S | ❌ qlmc 不认 Option 相关类型写法（stage-0 接受），能力分叉 |
| B120 | B-diff | `tests/t2.qma`（8 行） | `python3 tools/dev/diff_sweep.py tests/t2.qma --qlmc build/qlmc.exe` | tests/qla_test.py:L84（引用）；四格 stdout+rc 全一致（test/t2），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B121 | B-diff | `tests/t200_qlmc_args.qma`（23 行） | `python3 tools/dev/diff_sweep.py tests/t200_qlmc_args.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（14 字节 rc=0） | — | S | ✅ f50c13d |
| B122 | B-diff | `tests/t200_ucore.qma`（530 行） | `python3 tools/dev/diff_sweep.py tests/t200_ucore.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：时钟/定时器 | PRE-B | M | ⬜ |
| B123 | B-diff | `tests/t20_result_generic.qma`（93 行） | `python3 tools/dev/diff_sweep.py tests/t20_result_generic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2260（case_selfcheck，仅 stage-0） 等 6 处；四格实测：qlmc `line 14, col 25: 非法字符 '?'`（`?` 运算符），stage-0 可编可跑| — | S | ❌ qlmc 无 `Result` 的 `?` 运算符（stage-0 接受），四格能力分叉，无法注册差分 |
| B124 | B-diff | `tests/t21_slice.qma`（73 行） | `python3 tools/dev/diff_sweep.py tests/t21_slice.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2261（case_selfcheck，仅 stage-0） 等 6 处；四格 stdout+rc 全一致（slices ok），已进 CASES（ea59cab）；elf_diff 逐字节一致（10 字节 rc=0） | — | S | ✅ ea59cab |
| B125 | B-diff | `tests/t22_map.qma`（165 行） | `python3 tools/dev/diff_sweep.py tests/t22_map.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2262（case_selfcheck，仅 stage-0） 等 8 处；四格实测：qlmc `line 153: 期望表达式`（该行是 `arena {`），stage-0 可编可跑| — | S | ❌ qlmc 无 `arena { }` 语法（stage-0 接受），四格能力分叉，无法注册差分 |
| B126 | B-diff | `tests/t23_float.qma`（31 行） | `python3 tools/dev/diff_sweep.py tests/t23_float.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2263（case_selfcheck，仅 stage-0） 等 6 处；四格实测：qlmc `line 4: 未知类型 float`（stage-0 接受 `float` 别名），四格能力分叉| — | S | ❌ qlmc 不认 `float` 类型别名（stage-0 接受），四格能力分叉，无法注册差分 |
| B127 | B-diff | `tests/t24_join_method.qma`（52 行） | `python3 tools/dev/diff_sweep.py tests/t24_join_method.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2264（case_selfcheck，仅 stage-0） 等 6 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B128 | B-diff | `tests/t25_chan_close.qma`（58 行） | `python3 tools/dev/diff_sweep.py tests/t25_chan_close.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2255（case_selfcheck，仅 stage-0） 等 6 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B129 | B-diff | `tests/t26_select.qma`（57 行） | `python3 tools/dev/diff_sweep.py tests/t26_select.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2256（case_selfcheck，仅 stage-0） 等 6 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B130 | B-diff | `tests/t28_toint.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t28_toint.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1727（case_selfcheck，仅 stage-0） 等 7 处；四格 stdout+rc 全一致（test/t28_toint），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B131 | B-diff | `tests/t29_args.qma`（18 行） | `python3 tools/dev/diff_sweep.py tests/t29_args.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1732（stage-0 build） 等 3 处；四格 stdout+rc 全一致（test/t29_args，无参路径 rc=1 两侧同文），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B132 | B-diff | `tests/t3.qma`（7 行） | `python3 tools/dev/diff_sweep.py tests/t3.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（test/t3），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B133 | B-diff | `tests/t30_io.qma`（28 行） | `python3 tools/dev/diff_sweep.py tests/t30_io.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1766（stage-0 build）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B134 | B-diff | `tests/t31_logic.qma`（56 行） | `python3 tools/dev/diff_sweep.py tests/t31_logic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1785（case_selfcheck，仅 stage-0） 等 2 处；四格 stdout+rc 全一致（test/t31_logic），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B135 | B-diff | `tests/t32_bits.qma`（54 行） | `python3 tools/dev/diff_sweep.py tests/t32_bits.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1788（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（test/t32_bits），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B136 | B-diff | `tests/t33_subslice.qma`（67 行） | `python3 tools/dev/diff_sweep.py tests/t33_subslice.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1789（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（test/t33_subslice），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B137 | B-diff | `tests/t35_iter.qma`（66 行） | `python3 tools/dev/diff_sweep.py tests/t35_iter.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1793（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（test/t35_iter），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B138 | B-diff | `tests/t36_arrparam.qma`（54 行） | `python3 tools/dev/diff_sweep.py tests/t36_arrparam.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1794（case_selfcheck，仅 stage-0）；四格实测：qlmc `len() 只支持 str 与 vec`（stage-0 可编可跑） | — | S | ❌ qlmc 对数组形参的 len() 缺口（stage-0 接受），能力分叉 |
| B139 | B-diff | `tests/t37_vecagg.qma`（67 行） | `python3 tools/dev/diff_sweep.py tests/t37_vecagg.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1795（case_selfcheck，仅 stage-0） 等 2 处；四格 stdout+rc 全一致（test/t37_vecagg），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B140 | B-diff | `tests/t38_callr.qma`（48 行） | `python3 tools/dev/diff_sweep.py tests/t38_callr.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1798（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（test/t38_callr），已进 CASES（465fe5e） | — | S | ✅ 465fe5e |
| B141 | B-diff | `tests/t41_mem_lib.qma`（84 行） | `python3 tools/dev/diff_sweep.py tests/t41_mem_lib.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（ok t41_mem_lib），已进 CASES（a04cd04）；elf_diff 逐字节一致（15 字节 rc=0） | — | S | ✅ a04cd04 |
| B142 | B-diff | `tests/t42_crypto.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t42_crypto.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 PE OK/ELF OK/横向 same，已进 CASES（65b2df4）；elf_diff 逐字节一致（14 字节 rc=0） | — | S | ✅ 65b2df4 |
| B143 | B-diff | `tests/t43_sha256.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t43_sha256.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1801（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（e05eea2）；elf_diff 逐字节一致（14 字节 rc=0） | — | S | ✅ e05eea2 |
| B144 | B-diff | `tests/t45_url.qma`（73 行） | `python3 tools/dev/diff_sweep.py tests/t45_url.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1803（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（3d6f6dd）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ 3d6f6dd |
| B145 | B-diff | `tests/t47_gzip.qma`（56 行） | `python3 tools/dev/diff_sweep.py tests/t47_gzip.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1805（case_selfcheck，仅 stage-0） 等 2 处；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B146 | B-diff | `tests/t48_aes.qma`（125 行） | `python3 tools/dev/diff_sweep.py tests/t48_aes.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1806（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ f50c13d |
| B147 | B-diff | `tests/t5.qma`（13 行） | `python3 tools/dev/diff_sweep.py tests/t5.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（test/t5），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B148 | B-diff | `tests/t50_simd.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t50_simd.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1810（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 6: 只支持 @ffi("dll", "Sym")`（stage-0 可编可跑） | — | S | ❌ qlmc 无 SIMD 属性/内建（stage-0 接受），能力分叉 |
| B149 | B-diff | `tests/t51_rc.qma`（34 行） | `python3 tools/dev/diff_sweep.py tests/t51_rc.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1811（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 6: 期望类型`（stage-0 可编可跑） | — | S | ❌ qlmc 无 Rc 类型（stage-0 接受），能力分叉 |
| B150 | B-diff | `tests/t52_iface.qma`（47 行） | `python3 tools/dev/diff_sweep.py tests/t52_iface.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1812（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 6: 顶层期望 fn / const / struct`（该行是 `interface Shape {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明（stage-0 接受），四格能力分叉，无法注册差分 |
| B151 | B-diff | `tests/t53_regress.qma`（93 行） | `python3 tools/dev/diff_sweep.py tests/t53_regress.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1813（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（regress ok），已进 CASES（a04cd04）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ a04cd04 |
| B152 | B-diff | `tests/t54_iface_dyn.qma`（105 行） | `python3 tools/dev/diff_sweep.py tests/t54_iface_dyn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1814（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 9: 顶层期望 fn / const / struct`（该行是 `interface Shape {`），stage-0 可编可跑| — | S | ❌ qlmc 前端无 `interface` 声明（stage-0 接受），四格能力分叉，无法注册差分 |
| B153 | B-diff | `tests/t55_sync.qma`（120 行） | `python3 tools/dev/diff_sweep.py tests/t55_sync.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1818（case_selfcheck，仅 stage-0）；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B154 | B-diff | `tests/t56_generic.qma`（82 行） | `python3 tools/dev/diff_sweep.py tests/t56_generic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1825（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 58: 期望标点 #2`（stage-0 可编可跑） | — | S | ❌ qlmc 泛型语法子集不足（stage-0 可编可跑），能力分叉 |
| B155 | B-diff | `tests/t57_vecnest.qma`（58 行） | `python3 tools/dev/diff_sweep.py tests/t57_vecnest.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1826（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（vec of vec ok），已进 CASES（a04cd04）；elf_diff 逐字节一致（14 字节 rc=0） | — | S | ✅ a04cd04 |
| B156 | B-diff | `tests/t58_stdmin.qma`（88 行） | `python3 tools/dev/diff_sweep.py tests/t58_stdmin.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1827（case_selfcheck，仅 stage-0）；平台标记：文件 I/O+时钟/定时器 | PRE-B | S | ⬜ |
| B157 | B-diff | `tests/t59_simdf64.qma`（59 行） | `python3 tools/dev/diff_sweep.py tests/t59_simdf64.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1828（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B158 | B-diff | `tests/t6.qma`（7 行） | `python3 tools/dev/diff_sweep.py tests/t6.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（test/t6），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B159 | B-diff | `tests/t61_udp.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t61_udp.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1830（case_selfcheck，仅 stage-0）；平台标记：网络/socket+时钟/定时器 | PRE-B | S | ⬜ |
| B160 | B-diff | `tests/t62_pool_log.qma`（33 行） | `python3 tools/dev/diff_sweep.py tests/t62_pool_log.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1831（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same；elf_diff 10/10 PASS（9 `ts_same` + 1 `same`，v5.46 归一化后不再随机红）；已进 CASES（fc14281） | — | S | ✅ fc14281 |
| B161 | B-diff | `tests/t63_inflate.qma`（52 行） | `python3 tools/dev/diff_sweep.py tests/t63_inflate.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1832（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（8dfa31c）；elf_diff 逐字节一致（15 字节 rc=0） | — | S | ✅ 8dfa31c |
| B162 | B-diff | `tests/t64_math.qma`（85 行） | `python3 tools/dev/diff_sweep.py tests/t64_math.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1833（case_selfcheck，仅 stage-0） 等 3 处；**v5.57 起 ELF 阻塞已移除**（ELF 运行期 f64 解析，见 07-gaps §4.6b）；复测四格全一致（PE ①=②、ELF ③=④、横向 same，退出码 0），尚未登记进 `CASES` | — | S | ⬜ 待注册差分（原 ❌ 的 ELF 无 strtod 前提已不成立） |
| B163 | B-diff | `tests/t65_x25519.qma`（71 行） | `python3 tools/dev/diff_sweep.py tests/t65_x25519.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1834（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（2073d8f）；elf_diff 逐字节一致（14 字节 rc=0） | — | S | ✅ 2073d8f |
| B164 | B-diff | `tests/t66_tls13.qma`（151 行） | `python3 tools/dev/diff_sweep.py tests/t66_tls13.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1835（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ f50c13d |
| B165 | B-diff | `tests/t67_ecdsa.qma`（63 行） | `python3 tools/dev/diff_sweep.py tests/t67_ecdsa.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1836（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（a38df36）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ a38df36 |
| B166 | B-diff | `tests/t68_x509.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t68_x509.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1837（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（12 字节 rc=0） | — | S | ✅ f50c13d |
| B167 | B-diff | `tests/t69_tls_client.qma`（82 行） | `python3 tools/dev/diff_sweep.py tests/t69_tls_client.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1838（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（18 字节 rc=0） | — | S | ✅ f50c13d |
| B168 | B-diff | `tests/t7.qma`（13 行） | `python3 tools/dev/diff_sweep.py tests/t7.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致（test/t7），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B169 | B-diff | `tests/t70_times.qma`（19 行） | `python3 tools/dev/diff_sweep.py tests/t70_times.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1846（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B170 | B-diff | `tests/t71_rsa.qma`（38 行） | `python3 tools/dev/diff_sweep.py tests/t71_rsa.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1847（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（16fc750）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ 16fc750 |
| B171 | B-diff | `tests/t72_rsa2048.qma`（12 行） | `python3 tools/dev/diff_sweep.py tests/t72_rsa2048.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1848（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（8e75d13）；elf_diff 逐字节一致（15 字节 rc=0） | — | S | ✅ 8e75d13 |
| B172 | B-diff | `tests/t73_ghash.qma`（32 行） | `python3 tools/dev/diff_sweep.py tests/t73_ghash.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1849（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（0b3cffb）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ 0b3cffb |
| B173 | B-diff | `tests/t74_set_deque.qma`（89 行） | `python3 tools/dev/diff_sweep.py tests/t74_set_deque.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1850（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（ok t74_set_deque），已进 CASES（a04cd04）；elf_diff 逐字节一致（17 字节 rc=0） | — | S | ✅ a04cd04 |
| B174 | B-diff | `tests/t76_codec.qma`（79 行） | `python3 tools/dev/diff_sweep.py tests/t76_codec.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1852（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（ok t76_codec），已进 CASES（a04cd04）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ a04cd04 |
| B175 | B-diff | `tests/t77_cli.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t77_cli.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1748（stage-0 build）；四格实测：qlmc 内部错误 `args 预置实现缺失`（stage-0 可编可跑）| — | S | ❌ qlmc 的 `args` 预置实现缺失（stage-0 接受），四格能力分叉，无法注册差分 |
| B176 | B-diff | `tests/t78_lru.qma`（94 行） | `python3 tools/dev/diff_sweep.py tests/t78_lru.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1853（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（ok t78_lru），已进 CASES（a04cd04）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ a04cd04 |
| B177 | B-diff | `tests/t79_sse.qma`（141 行） | `python3 tools/dev/diff_sweep.py tests/t79_sse.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1862（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ f50c13d |
| B178 | B-diff | `tests/t8.qma`（34 行） | `python3 tools/dev/diff_sweep.py tests/t8.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1246（引用） 等 4 处；四格 stdout+rc 全一致（test/t8），已进 CASES（37684f9） | — | S | ✅ 37684f9 |
| B179 | B-diff | `tests/t80_md5.qma`（28 行） | `python3 tools/dev/diff_sweep.py tests/t80_md5.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1863（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致（ok t80_md5），已进 CASES（a04cd04）；elf_diff 逐字节一致（11 字节 rc=0） | — | S | ✅ a04cd04 |
| B180 | B-diff | `tests/t81_generic_infer.qma`（120 行） | `python3 tools/dev/diff_sweep.py tests/t81_generic_infer.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1864（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 31: 期望标点 #27`（stage-0 可编可跑） | — | S | ❌ qlmc 泛型推断语法子集不足（stage-0 可编可跑），能力分叉 |
| B181 | B-diff | `tests/t82_vecmap.qma`（89 行） | `python3 tools/dev/diff_sweep.py tests/t82_vecmap.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1865（case_selfcheck，仅 stage-0）；四格实测：qlmc `局部变量/聚合超出帧（416 个 8 字节槽）`（stage-0 可编可跑） | — | S | ❌ qlmc 帧/局部容量上限，非语义分叉；夹具本身是合法程序 |
| B182 | B-diff | `tests/t83_resagg.qma`（106 行） | `python3 tools/dev/diff_sweep.py tests/t83_resagg.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1866（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 25, col 24: 非法字符 '?'`（stage-0 可编可跑） | — | S | ❌ qlmc 无 Result 的 `?` 运算符（stage-0 接受），能力分叉 |
| B183 | B-diff | `tests/t84_structnest.qma`（79 行） | `python3 tools/dev/diff_sweep.py tests/t84_structnest.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1867（case_selfcheck，仅 stage-0）；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B184 | B-diff | `tests/t86_mapstruct.qma`（84 行） | `python3 tools/dev/diff_sweep.py tests/t86_mapstruct.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1869（case_selfcheck，仅 stage-0）；四格实测：qlmc `只有 struct 有字段：x`（stage-0 可编可跑） | — | S | ❌ qlmc 的 map 字段访问缺口（stage-0 接受），能力分叉 |
| B185 | B-diff | `tests/t87_callrelax.qma`（81 行） | `python3 tools/dev/diff_sweep.py tests/t87_callrelax.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1870（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（3e36c67）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ 3e36c67 |
| B186 | B-diff | `tests/t9.qma`（45 行） | `python3 tools/dev/diff_sweep.py tests/t9.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1246（引用） 等 5 处；四格实测：qlmc `line 13: 本版 struct 字段不支持聚合类型（struct/enum/数组/切片/闭包）`（stage-0 可编可跑） | — | S | ❌ qlmc 拒绝 struct 聚合字段（stage-0 接受），能力分叉；该语言特性约 4–6 人日 |
| B187 | B-diff | `tests/t90_mathfn.qma`（176 行） | `python3 tools/dev/diff_sweep.py tests/t90_mathfn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2002（case_selfcheck，仅 stage-0）；四格实测：qlmc `一个函数里超过 40 个 f64 字面量常量`（stage-0 可编可跑） | — | S | ❌ qlmc 的 f64 字面量常量上限（stage-0 接受），能力分叉 |
| B188 | B-diff | `tests/t91_defer.qma`（256 行） | `python3 tools/dev/diff_sweep.py tests/t91_defer.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1872（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `line 119: 返回类型不匹配：函数 c11 声明返回 int，但函数结尾缺少 return`（stage-0 可编可跑）| — | M | ❌ qlmc 返回值类型检查拒绝该形状（stage-0 接受），四格能力分叉，无法注册差分 |
| B189 | B-diff | `tests/t92_httpc.qma`（147 行） | `python3 tools/dev/diff_sweep.py tests/t92_httpc.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2004（case_selfcheck，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B190 | B-diff | `tests/t93_f64print.qma`（47 行） | `python3 tools/dev/diff_sweep.py tests/t93_f64print.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2003（case_selfcheck，仅 stage-0）；四格实测：qlmc `未定义函数 to_str`（stage-0 可编可跑） | — | S | ❌ qlmc 缺 f64 打印内建 `to_str`（stage-0 接受），能力分叉 |
| B191 | B-diff | `tests/t94_slice_narrow.qma`（91 行） | `python3 tools/dev/diff_sweep.py tests/t94_slice_narrow.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2009（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（730aadd）；elf_diff 逐字节一致（16 字节 rc=0） | — | S | ✅ 730aadd |
| B192 | B-diff | `tests/t95_hash512.qma`（36 行） | `python3 tools/dev/diff_sweep.py tests/t95_hash512.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2010（case_selfcheck，仅 stage-0）；四格 stdout+rc 全一致，已进 CASES（3af2b42）；elf_diff 逐字节一致（15 字节 rc=0） | — | S | ✅ 3af2b42 |
| B193 | B-diff | `tests/t96_simddot.qma`（97 行） | `python3 tools/dev/diff_sweep.py tests/t96_simddot.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2012（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B194 | B-diff | `tests/t97_a64atomic.qma`（50 行） | `python3 tools/dev/diff_sweep.py tests/t97_a64atomic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1822（case_selfcheck，仅 stage-0） 等 2 处；四格实测：qlmc `未定义函数 atomic_fence`（stage-0 可编可跑）| — | S | ❌ qlmc 缺 `atomic_fence` 内建（stage-0 接受），四格能力分叉，无法注册差分 |
| B195 | B-diff | `tests/t97_blake2b.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t97_blake2b.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；四格 stdout+rc 全一致，已进 CASES（cf5466f）；elf_diff 逐字节一致（15 字节 rc=0） | — | S | ✅ cf5466f |
| B196 | B-diff | `tests/t98_constfn.qma`（117 行） | `python3 tools/dev/diff_sweep.py tests/t98_constfn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2015（case_selfcheck，仅 stage-0）；四格实测：qlmc `line 17: const 后期望名字`（该行是 `const fn fact(n: int) -> int {`），stage-0 可编可跑| — | S | ❌ qlmc 无 `const fn` 语法，四格能力分叉（一侧编不过），无法注册差分 |
| B197 | B-diff | `tests/t99_generic_struct.qma`（103 行） | `python3 tools/dev/diff_sweep.py tests/t99_generic_struct.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2016（case_selfcheck，仅 stage-0）；四格实测：qlmc `期望标点 #3`（该行是 `struct Box[T] {`），stage-0 可编可跑| — | S | ❌ qlmc 不支持泛型 `struct Box[T]`，四格能力分叉（一侧编不过），无法注册差分 |
| B198 | B-diff | `tests/t99_regex.qma`（97 行） | `python3 tools/dev/diff_sweep.py tests/t99_regex.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2077（case_selfcheck，仅 stage-0）；四格 PE OK/ELF OK/横向 same，已进 CASES（8ff35c9）；elf_diff 逐字节一致（13 字节 rc=0） | — | S | ✅ 8ff35c9 |
| B199 | B-diff | `tests/win_assert.qma`（7 行） | `python3 tools/dev/diff_sweep.py tests/win_assert.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1220（stage-0 build）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（14 字节，rc=1 —— assert 失败是设计退出码） | — | S | ✅ f50c13d |
| B200 | B-diff | `tests/win_utf8.qma`（11 行） | `python3 tools/dev/diff_sweep.py tests/win_utf8.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1714（stage-0 case_output）；四格 PE OK/ELF OK/横向 same，已进 CASES（f50c13d）；elf_diff 逐字节一致（44 字节 rc=0） | — | S | ✅ f50c13d |

## 5. C-builtin（106 项：43 直接 + 63 前置）

判据：先建 `tests/builtin/<name>.qma`，五格（合法边界 / 错误输入 / 大值 / 负数 / 空输入）都要有断言，再跑 diff_sweep 两侧逐字节比。纯标量/字符串/内存类可直接做；网络/文件/线程/SIMD/epoll 类等 PRE-B。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| C001 | C-builtin | `_qlm_argc`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_argc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21865（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；无专用夹具 | — | S | ⬜ |
| C002 | C-builtin | `_qlm_argv_at`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_argv_at.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21872（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；无专用夹具 | — | S | ⬜ |
| C003 | C-builtin | `_qlm_interp_str`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_interp_str.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21862（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；无专用夹具 | — | S | ⬜ |
| C004 | C-builtin | `aesenc`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/aesenc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22948（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C005 | C-builtin | `aesenclast`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/aesenclast.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22951（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C006 | C-builtin | `args`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/args.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21879（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/selfhost/s52_rtelf.qma | — | S | ⬜ |
| C007 | C-builtin | `atomic_add`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/atomic_add.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22448（_lower_builtin）；arity 表 L21661；夹具 tests/t55_sync.qma | — | S | ⬜ |
| C008 | C-builtin | `atomic_cas`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/atomic_cas.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22460（_lower_builtin）；arity 表 L21666；夹具 tests/t122_syncport.qma | — | S | ⬜ |
| C009 | C-builtin | `chr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/chr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22122（_lower_builtin）；arity 表 L21655；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C010 | C-builtin | `cores`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/cores.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22199（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/selfhost/s85_cores.qma | PRE-B | S | ⬜ |
| C011 | C-builtin | `cpu_aes`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/cpu_aes.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22984（_lower_simd_extra）；arity 表 L21650；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C012 | C-builtin | `cpu_pclmul`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/cpu_pclmul.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22987（_lower_simd_extra）；arity 表 L21651；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C013 | C-builtin | `cstr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/cstr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22113（_lower_builtin）；arity 表 L21655；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C014 | C-builtin | `epoll_create1`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_create1.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27492（_lower_epoll_elf）；arity 表 L21673；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C015 | C-builtin | `epoll_ctl`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_ctl.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27492（_lower_epoll_elf）；arity 表 L21678；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C016 | C-builtin | `epoll_ev_data`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_ev_data.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27493（_lower_epoll_elf）；arity 表 L21674；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C017 | C-builtin | `epoll_ev_events`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_ev_events.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27493（_lower_epoll_elf）；arity 表 L21674；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C018 | C-builtin | `epoll_wait`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_wait.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27492（_lower_epoll_elf）；arity 表 L21677；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C019 | C-builtin | `eprint`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/eprint.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21810（_lower_builtin）；arity 表 L21655；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C020 | C-builtin | `eventfd_new`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/eventfd_new.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27494（_lower_epoll_elf）；arity 表 L21674；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C021 | C-builtin | `eventfd_post`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/eventfd_post.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27494（_lower_epoll_elf）；arity 表 L21675；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C022 | C-builtin | `eventfd_read`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/eventfd_read.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27494（_lower_epoll_elf）；arity 表 L21676；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C023 | C-builtin | `file_exists`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/file_exists.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22229（_lower_builtin）；arity 表 L21655；夹具 tests/selfhost/s20_mem.qma | PRE-B | M | ⬜ |
| C024 | C-builtin | `file_size`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/file_size.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22350（_lower_builtin）；arity 表 L21655；夹具 tests/selfhost/s51_fs.qma | PRE-B | M | ⬜ |
| C025 | C-builtin | `fs_mkdir`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/fs_mkdir.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22345（_lower_builtin）；arity 表 L21655；夹具 tests/selfhost/s51_fs.qma | PRE-B | M | ⬜ |
| C026 | C-builtin | `fs_remove`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/fs_remove.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22345（_lower_builtin）；arity 表 L21656；夹具 tests/selfhost/s51_fs.qma | PRE-B | M | ⬜ |
| C027 | C-builtin | `heap_limit_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_limit_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22623（_lower_builtin）；arity 表 L21653；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C028 | C-builtin | `heap_reserved_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_reserved_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22626（_lower_builtin）；arity 表 L21653；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C029 | C-builtin | `heap_set_limit_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_set_limit_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22629（_lower_builtin）；arity 表 L21659；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C030 | C-builtin | `heap_used`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_used.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22617（_lower_builtin）；arity 表 L21653；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C031 | C-builtin | `heap_used_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_used_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22620（_lower_builtin）；arity 表 L21653；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C032 | C-builtin | `mem_alloc`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_alloc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21912（_lower_builtin）；arity 表 L21656；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C033 | C-builtin | `mem_chr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_chr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22658（_lower_builtin）；arity 表 L21666；夹具 tests/t181_qlmc_lib.qma | — | S | ⬜ |
| C034 | C-builtin | `mem_cmp`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_cmp.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22100（_lower_builtin）；arity 表 L21666；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C035 | C-builtin | `mem_copy`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_copy.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21995（_lower_builtin）；arity 表 L21666；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C036 | C-builtin | `mem_diff`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_diff.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22634（_lower_builtin）；arity 表 L21666；夹具 tests/t182_qlmc_memdiff.qma | — | S | ⬜ |
| C037 | C-builtin | `mem_free`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_free.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21920（_lower_builtin）；arity 表 L21661；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C038 | C-builtin | `mem_load32`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load32.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22680（_lower_builtin）；arity 表 L21661；夹具 tests/t180_qlmc_builtins.qma | — | S | ⬜ |
| C039 | C-builtin | `mem_load64`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load64.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21923（_lower_builtin）；arity 表 L21661；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C040 | C-builtin | `mem_load8`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load8.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21971（_lower_builtin）；arity 表 L21661；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C041 | C-builtin | `mem_load_acq`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load_acq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22414（_lower_builtin）；arity 表 L21656；无专用夹具 | — | S | ⬜ |
| C042 | C-builtin | `mem_move`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_move.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22081（_lower_builtin）；arity 表 L21666；夹具 tests/selfhost/s49_memmove.qma | — | S | ⬜ |
| C043 | C-builtin | `mem_ptr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_ptr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22731（_lower_builtin）；arity 表 L21661；夹具 tests/selfhost/s49_memmove.qma | — | S | ⬜ |
| C044 | C-builtin | `mem_store64`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_store64.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21943（_lower_builtin）；arity 表 L21667；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C045 | C-builtin | `mem_store8`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_store8.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21982（_lower_builtin）；arity 表 L21667；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C046 | C-builtin | `mem_store_rel`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_store_rel.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22421（_lower_builtin）；arity 表 L21662；夹具 tests/t122_syncport.qma | — | S | ⬜ |
| C047 | C-builtin | `mem_str`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_str.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22283（_lower_builtin）；arity 表 L21662；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C048 | C-builtin | `mem_xchg`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_xchg.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22647（_lower_builtin）；arity 表 L21662；夹具 tests/t122_syncport.qma | — | S | ⬜ |
| C049 | C-builtin | `mem_zero`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_zero.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22091（_lower_builtin）；arity 表 L21662；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C050 | C-builtin | `net_config`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/net_config.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22364（_lower_builtin）；arity 表 L21656；无专用夹具 | PRE-B | M | ⬜ |
| C051 | C-builtin | `now_ns`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/now_ns.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22273（_lower_builtin）；arity 表 L21650；夹具 tests/selfhost/s20_mem.qma | PRE-B | S | ⬜ |
| C052 | C-builtin | `pand`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pand.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22939（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C053 | C-builtin | `pclmulqdq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pclmulqdq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22954（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C054 | C-builtin | `por`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/por.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22942（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C055 | C-builtin | `pshufb`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pshufb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22945（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C056 | C-builtin | `pslldq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pslldq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22977（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C057 | C-builtin | `psllq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psllq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22974（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C058 | C-builtin | `psllw`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psllw.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22968（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C059 | C-builtin | `psrldq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psrldq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22980（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C060 | C-builtin | `psrlq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psrlq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22971（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C061 | C-builtin | `psrlw`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psrlw.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22965（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C062 | C-builtin | `read_text`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/read_text.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22346（_lower_builtin）；arity 表 L21656；夹具 tests/selfhost/s100_read_text_fail.qma | PRE-B | M | ⬜ |
| C063 | C-builtin | `sleep_ms`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/sleep_ms.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22394（_lower_builtin）；arity 表 L21656；夹具 tests/selfhost/s52_rtelf.qma | PRE-B | S | ⬜ |
| C064 | C-builtin | `spin_hint`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/spin_hint.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22435（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t169_spin_wait.qma | PRE-B | S | ⬜ |
| C065 | C-builtin | `static_word`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/static_word.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22746（_lower_builtin）；arity 表 L21657；夹具 tests/selfhost/s109_gen_oob.qma | — | S | ⬜ |
| C066 | C-builtin | `str_alloc`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_alloc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22698（_lower_builtin）；arity 表 L21657；夹具 tests/t180_qlmc_builtins.qma | — | S | ⬜ |
| C067 | C-builtin | `str_from_bytes`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_from_bytes.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22794（_lower_builtin）；arity 表 L21657；夹具 tests/t164_sendall.qma | — | S | ⬜ |
| C068 | C-builtin | `str_from_mem`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_from_mem.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22673（_lower_builtin）；arity 表 L21662；无专用夹具 | — | S | ⬜ |
| C069 | C-builtin | `str_ptr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_ptr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22583（_lower_builtin）；arity 表 L21657；夹具 tests/selfhost/s108_tcp_loopback.qma | — | S | ⬜ |
| C070 | C-builtin | `substr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/substr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22155（_lower_builtin）；arity 表 L21667；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C071 | C-builtin | `syscall`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/syscall.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22013（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | S | ⬜ |
| C072 | C-builtin | `target_arch`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/target_arch.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22593（_lower_builtin）；arity 表 L21651；夹具 tests/t184_qlmc_strptr.qma | — | S | ⬜ |
| C073 | C-builtin | `target_os`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/target_os.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22611（_lower_builtin）；arity 表 L21651；夹具 tests/selfhost/s85_cores.qma | — | S | ⬜ |
| C074 | C-builtin | `tcp_accept`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_accept.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22306（_lower_builtin）；arity 表 L21657；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C075 | C-builtin | `tcp_close`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_close.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22302（_lower_builtin）；arity 表 L21657；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C076 | C-builtin | `tcp_connect`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_connect.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22481（_lower_builtin）；arity 表 L21662；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C077 | C-builtin | `tcp_listen`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_listen.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22298（_lower_builtin）；arity 表 L21658；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C078 | C-builtin | `tcp_listen6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_listen6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22568（_lower_builtin）；arity 表 L21658；无专用夹具 | PRE-B | M | ⬜ |
| C079 | C-builtin | `tcp_peer_raw`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_peer_raw.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22335（_lower_builtin）；arity 表 L21658；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C080 | C-builtin | `tcp_recv`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_recv.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22331（_lower_builtin）；arity 表 L21663；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C081 | C-builtin | `tcp_recv_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_recv_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22314（_lower_builtin）；arity 表 L21667；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C082 | C-builtin | `tcp_send`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_send.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22310（_lower_builtin）；arity 表 L21663；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C083 | C-builtin | `tcp_send_n`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_send_n.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22327（_lower_builtin）；arity 表 L21667；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C084 | C-builtin | `tcp_send_n_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_send_n_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22320（_lower_builtin）；arity 表 L21670；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C085 | C-builtin | `thread_start`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/thread_start.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22493（_lower_builtin）；arity 表 L21663；夹具 tests/selfhost/s67_thread_elf.qma | PRE-B | S | ⬜ |
| C086 | C-builtin | `thread_yield`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/thread_yield.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22210（_lower_builtin）；arity 表 L21650；夹具 tests/selfhost/s52_rtelf.qma | PRE-B | S | ⬜ |
| C087 | C-builtin | `timerfd_new`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/timerfd_new.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27495（_lower_epoll_elf）；arity 表 L21674；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C088 | C-builtin | `timerfd_settime`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/timerfd_settime.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L27495（_lower_epoll_elf）；arity 表 L21677；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C089 | C-builtin | `to_f64`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/to_f64.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22163（_lower_builtin）；arity 表 L21658；无专用夹具 | — | S | ⬜ |
| C090 | C-builtin | `to_float`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/to_float.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22163（_lower_builtin）；arity 表 L21658；夹具 tests/selfhost/s21_f64.qma | — | S | ⬜ |
| C091 | C-builtin | `to_int`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/to_int.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22170（_lower_builtin）；arity 表 L21658；夹具 tests/selfhost/s103_f64_field_cmp.qma | — | S | ⬜ |
| C092 | C-builtin | `udp_bind`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_bind.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22572（_lower_builtin）；arity 表 L21663；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C093 | C-builtin | `udp_open`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_open.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22520（_lower_builtin）；arity 表 L21650；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C094 | C-builtin | `udp_open6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_open6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22526（_lower_builtin）；arity 表 L21650；夹具 tests/t173_udp6.qma | PRE-B | M | ⬜ |
| C095 | C-builtin | `udp_recvfrom`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22533（_lower_builtin）；arity 表 L21663；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C096 | C-builtin | `udp_recvfrom6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22541（_lower_builtin）；arity 表 L21663；无专用夹具 | PRE-B | M | ⬜ |
| C097 | C-builtin | `udp_recvfrom6_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom6_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22558（_lower_builtin）；arity 表 L21667；夹具 tests/t193_qlmc_udp6_send.qma | PRE-B | M | ⬜ |
| C098 | C-builtin | `udp_recvfrom_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22549（_lower_builtin）；arity 表 L21668；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C099 | C-builtin | `udp_sendto`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_sendto.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22498（_lower_builtin）；arity 表 L21670；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C100 | C-builtin | `udp_sendto6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_sendto6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22509（_lower_builtin）；arity 表 L21670；夹具 tests/t192_qlmc_udp_send.qma | PRE-B | M | ⬜ |
| C101 | C-builtin | `wall_ms`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/wall_ms.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22226（_lower_builtin）；arity 表 L21650；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | S | ⬜ |
| C102 | C-builtin | `write_text`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/write_text.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L22345（_lower_builtin）；arity 表 L21664；夹具 tests/selfhost/s101_write_text_fail.qma | PRE-B | M | ⬜ |
| C103 | C-builtin | `xmm_load`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_load.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21828（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C104 | C-builtin | `xmm_mov`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_mov.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21834（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C105 | C-builtin | `xmm_pxor`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_pxor.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21839（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C106 | C-builtin | `xmm_store`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_store.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L21831（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |

## 6. D-gaps（7 项：6 直接 + 1 前置；已完成 5、不可执行 2）

只保留 `07-gaps.md` 里仍然成立的缺陷；✅/已定档的 59 节、明确不修的 2 节、太大的 1 节全部移出（§9）。7.61 经逐行核对已全部收口，改判“已过时”。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| D01 | D-gaps | `docs/07-gaps.md §7.25`：`tools/stage0/` 的 `eprint(<含 sret 聚合调用>)` 寄存器分配 | `printf 'fn main() {\n    let x =\n}\n' > build/bad_syntax.qma && python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_stage1.exe && build/qlmc_stage1.exe build build/bad_syntax.qma`（期望 rc=2，不是 139） | docs/07-gaps.md:L1711（已定性（v2.37）：stage-0 的 codegen 缺陷 —— stage-1 报…） | — | M | ❌ 不可执行：判据需用 stage-0 冷编 stage-1（约 6 min），与本轮"不冷编"约束直接冲突；根因在 stage-0 codegen（R2 实测核心改动+冷编 4 次全部失败）；主树 build/qlmc.exe 是 v4.260 陈旧 stage-1，不能拿它判定当前 stage-0 是否仍复现 |
| D02 | D-gaps | `docs/07-gaps.md §7.50`：`now_ns` 缺陷 B：qlmc ELF 后端时钟/堆路径 | `python3 tools/dev/diff_sweep.py --dir tests/selfhost --only now_ns --only s91_now_ns_heap --qlmc build/qlmc.exe` | docs/07-gaps.md:L3717（✅ v4.03 已修缺陷 B 根因；本版复核四格全 OK、b12/b13 耗时为正）；✅ 0a7d1b6 | — | M | ✅ |
| D03 | D-gaps | `docs/07-gaps.md §7.52`：`args()` 返回类型：stage-0 `[]str` vs qlmc `vec[str]`；qlmc 缺 `arg(i)` | `python3 tools/dev/diff_sweep.py --dir tests --only args --qlmc build/qlmc.exe` | docs/07-gaps.md:L3914（✅ 已修 v5.13：v4.302 收返回类型、本版补 `arg(i)`；四格 8/8 OK）；✅ f8fd2b6 | — | S | ✅ |
| D04 | D-gaps | `docs/07-gaps.md §7.60`：`to_int("-9223372036854775808")`：两侧都拒 INT64_MIN | `python3 tools/dev/diff_sweep.py --dir tests --only toint --qlmc build/qlmc.exe`（契约判据在 `tests/qlmc_test.py` 的 to_int 边界段） | docs/07-gaps.md:L4414（✅ v5.13 已定档：显式拒绝 INT64_MIN、两侧同文，门禁钉住）；✅ 70a13cd | — | S | ✅ |
| D05 | D-gaps | `docs/07-gaps.md §7.63`：顶层函数重复定义：两侧诊断不一致 | `printf 'fn f() {}\nfn f() {}\nfn main() {}\n' > build/dup.qma && build/qlmc.exe build build/dup.qma --target pe`（两侧同 rc=2/同诊断；stage-0 侧 rc=1；常绿夹具 `tests/bad/dup_fn.qma`） | docs/07-gaps.md:L4580（✅ 已修 v5.13：stage-0 补齐查重、qlmc 诊断改 `error:` 出口，两侧同文）；✅ e062e59 | — | S | ✅ |
| D06 | D-gaps | `docs/07-gaps.md §7.64`：vreg 编号位移触发的 f64 潜伏缺陷（当前只是被绕开） | `python3 tools/dev/diff_sweep.py tests/t148_f64_xmm.qma --qlmc build/qlmc.exe`（PRE-D 控制器移位编号后仍须 OK） | docs/07-gaps.md:L4608（ 新发现（v4.307）：vreg 编号位移可能触发既有 f64 潜伏缺陷…） | PRE-D | M | ❌ 不可执行：依赖 PRE-D（vreg 编号控制器）尚未实现；缺陷只在改变编译器内部 vreg 分配顺序时触发，无独立最小复现；本轮不动编译器核心且不冷编，无法验证或收口 |
| D07 | D-gaps | `docs/07-gaps.md §7.69`：空体函数 `fn f() {}` 被当作无体声明，直接调用发假 IAT 槽 | `printf 'fn f() {}\nfn main() {\n    f()\n}\n' > build/empty_body.qma && build/qlmc.exe irdump build/empty_body.qma main --target win`（期望：不再出现 `CALLIAT`，或编译期显式拒绝） | docs/07-gaps.md:L4927（✅ 已修 v5.13：空块补 S_NOP，IR 变 `CALL imm=0`；夹具 s104 进 CASES；IR 断言计数修正 191fab6）；✅ c43fdd3 | — | M | ✅ |

## 7. E-gate（16 项：10 直接 + 6 前置；已完成 15、不可执行 1、剩 0）

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| E01 | E-gate | `tools/dev/check_docs.py` | `python3 tools/dev/check_docs.py --self-test && python3 tools/dev/check_docs.py` | tools/dev/check_docs.py；`--self-test`；✅ f138a23 | — | S | ✅ |
| E02 | E-gate | `tools/dev/check_names.py` | `python3 tools/dev/check_names.py --self-test && python3 tools/dev/check_names.py` | tools/dev/check_names.py；`--self-test`；✅ 6c99223 | — | S | ✅ |
| E03 | E-gate | `tools/dev/check_origin.py` | `python3 tools/dev/check_origin.py --self-test && python3 tools/dev/check_origin.py` | tools/dev/check_origin.py；`--self-test`；✅ 3c8abfb | — | S | ✅ |
| E04 | E-gate | `tools/dev/check_cases.py` | `python3 tools/dev/check_cases.py --self-test && python3 tools/dev/check_cases.py` | tools/dev/check_cases.py；`--self-test`；✅ e6174c7 | — | S | ✅ |
| E05 | E-gate | `tools/dev/check_bad.py` | `python3 tools/dev/check_bad.py --self-test && python3 tools/dev/check_bad.py` | tools/dev/check_bad.py；`--self-test`（12 条伪造回归）；✅ 5591ba8 | — | S | ✅ |
| E06 | E-gate | `tools/dev/check_static_words.py` | `python3 tools/dev/check_static_words.py --self-test && python3 tools/dev/check_static_words.py` | tools/dev/check_static_words.py；`--self-test`（27 条伪造回归）；✅ 2ffd360 | — | S | ✅ |
| E07 | E-gate | `tools/dev/check_status_doc.py` | `python3 tools/dev/check_status_doc.py --self-test && python3 tools/dev/check_status_doc.py` | tools/dev/check_status_doc.py；`--self-test`；✅ 574f425 | — | S | ✅ |
| E08 | E-gate | `tools/dev/check_type_annot.py` | `python3 tools/dev/check_type_annot.py --self-test && python3 tools/dev/check_type_annot.py` | tools/dev/check_type_annot.py；`--self-test`（真编坏样本）；✅ 5c9e9ee | — | S | ✅ |
| E09 | E-gate | `tools/dev/qlmc_coverage.py` | `python3 tools/dev/qlmc_coverage.py`（需要 qlmc 产物 / wine） | tools/dev/qlmc_coverage.py；**bl6 实测 PASS**：`qlmc 覆盖 std/: 72 / 72`（`BASELINE=72`，排除 2 个平台专用模块 `std/net/reactor_linux.qma`、`std/park_linux.qma`），耗时 7m5s，退出码 0；用 v5.35 编译器产物（`fdd9119`，md5 `cf6ed5e5…`）跑，`build/_qlmc_cov.exe` 由门禁自己用 stage-0 现编（不是复用陈旧二进制）；CI 同一命令两步都跑 | — | M | ✅ fdd9119 |
| E10 | E-gate | `tests/parallel_j4_gate.py` | `python3 tests/parallel_j4_gate.py`（需要 stage-2 产物 / wine） | tests/parallel_j4_gate.py；**bl6 当时不可判定**：默认夹具 `examples/sse_demo.qma` 的 `on_sub` 被 qlmc 血统 stage2 判非 pub（rc=2）；该误报已由 v5.40（**0dc468d**）修好。bl9 用 v5.49 血统 stage-2（源 HEAD=e861096，`wt-sle/build/bootstrap/stage2.exe`）实测 `--runs 60 --target win`：**60/60 PASS**（参考 md5 `5495df40…`，无崩溃、无产物分叉） | — | M | ✅ 0dc468d |
| E11 | E-gate | `tests/elf_diff.py` | `python3 tests/elf_diff.py --self-test && python3 tests/elf_diff.py --allow-known-red`（需要 PRE-C 产物 / wine） | tests/elf_diff.py；`--self-test`（7 条伪造判定）+ 真红试跑（map 遍历序分叉判 FAIL）；真仓库基线全绿（数字见 06-status/CI）；✅ 005ce5c | PRE-C | M | ✅ |
| E12 | E-gate | `tests/lexdiff.py` | `python3 tests/lexdiff.py --self-test && python3 tests/lexdiff.py`（只需 stage-0，无需 qlmc/wine） | tests/lexdiff.py；`--self-test`（7 条伪造 token 差异：同 KIND 异文 / 行号 / 多行 / 少行 / 空 dump）；真仓库基线全绿；✅ adcf3e3 | PRE-C | M | ✅ |
| E13 | E-gate | `tests/parsediff.py` | `python3 tests/parsediff.py --self-test && python3 tests/parsediff.py`（只需 stage-0，无需 qlmc/wine） | tests/parsediff.py；`--self-test`（8 条伪造声明差异：字段重排 / 声明换序 / 多行 / 少行 / 空 dump）；真仓库基线全绿；✅ 1522c3c | PRE-C | M | ✅ |
| E14 | E-gate | `tests/irdiff.py` | `python3 tests/irdiff.py --self-test && python3 tests/irdiff.py` | tests/irdiff.py；`--self-test`（7 条伪造归一化/判定）；真仓库基线全绿（数字见 06-status/CI）；✅ 822afbd | PRE-C | M | ✅ |
| E15 | E-gate | `tests/emitdiff.py` | `python3 tests/emitdiff.py --self-test && python3 tests/emitdiff.py`（只需 stage-0，无需 qlmc/wine） | tests/emitdiff.py；`--self-test`（14 条伪造产物：哈希不同 / ELF 魔数·ELF32·入口 / PE 头·Machine·PE32+·kernel32·CRT）；真仓库基线全绿；✅ 6c61f59 | PRE-C | M | ✅ |
| E16 | E-gate | `tests/bodydiff.py` | `python3 tests/bodydiff.py`（需要 build/_qp.qex；可由 stage-0 编 bootstrap/parser/qlm_parse.qma 得到） | tests/bodydiff.py；依赖的 `build/_qp.qex` 仓库无生成脚本（`tools/dev/gen_status_doc.py:L269` 已登记为「唯一找不到来源的数字」）；用现编 parser 代替后，真仓库基线恒红（dump 分叉 2458 / SKIP 不同步 82，绿线要求都是 0） | PRE-C | M | ❌ 不可执行：判据依赖来源不明的 `_qp.qex`，且真基线恒红；`bodydiff` 是「诊断项（非门禁）」、未进 CI，无法区分是 parser 漂移还是比较口径错。修它要先定 `_qp.qex` 溯源，本项不硬做 |

## 8. P0：`check_cases` 把 stage-0 自检记成了差分（第四个门禁盲区）

**结论：成立，且比审计写的更严重。v5.13 已修（`ce6129e`）；以下保留当时的证据与修法。**

`tools/dev/check_cases.py` 的 `DIFF_GATES` 包含 `tests/run_win_tests.py`（L70），于是只要夹具出现在该文件里就记“差分档”。但该文件里根 `tests/*.qma` 的绝大多数引用走 `case_selfcheck()`（L200-210）或 `case_selfcheck_to()`（L247-258）：它们调用 `build()`（L68）→ `qlm_pe.transpile_win`，**只编 stage-0，从未调用 qlmc**。

实测（本仓库当前快照，旧 140 项 B-diff）：
- 按 `run_win_tests.py` 单文件口径：**48 项**只走 `case_selfcheck`、
  **22 项**只走 `case_selfcheck_to`，合计 **70 项**；
- 按“全仓唯一引用”口径（再排除同时出现在 `run_native_tests.sh` / `run_tests.sh` 的）：35 + 18 = **53 项**；
- 审计写的“66 个”介于两种口径之间，说明其计数口径没写清；无论取哪个口径，**结构性结论不变**：`--strict` 全绿只证明“夹具被某个档引用”，不证明 stage-0 vs qlmc 的差分覆盖。

| 门禁盲区 | 症状 | 现状 |
|---|---|---|
| `check_bad` 只跑 stage-0 | v5.6 前只证明“stage-0 拒绝” | ✅ v5.6 已升级为两侧拒绝 |
| CI 绿 ≠ 产物对 | CI 只跑登记用例，未登记的不跑 | ⚠️ 仍在（`cases_cover.py` 只报告不阻断） |
| `qlmc_test` 只验 stdout | 早期只比 stdout，诊断分叉看不见 | ✅ 已加 stderr 归一化 + rc |
| **`check_cases` 差分档混入 stage-0 自检** | 旧口径 109/109 全绿，真实差分覆盖远低于此 | ✅ v5.13 已修（`ce6129e`；真差分 134/339） |

### 8.1 修法（P0 项，已全部落地）

1. `DIFF_GATES` 只保留真正把两侧放在一起比的文件：`tests/qlmc_test.py`、`tests/elf_diff.py`；把 `tests/run_win_tests.py` 移出。
2. 新增 stage-0 引用档：解析 `run_win_tests.py` 的调用点，出现在 `case_selfcheck`/`case_selfcheck_to`/`case_output`/`build()` 实参里的算 stage-0；出现在 `case_qlmc_*` / `_build_with_qlmc` 里的算 qlmc 轨。**两者都不是差分** —— 差分只有 `CASES` 二元组。
3. `judge()` 增加“已引用但未差分”档，`--strict` 下判 FAIL；汇总行从旧的 `差分档覆盖：109/109` 改成真实分子/分母（现在报可执行真差分 / 可执行总数）。
4. `--self-test` 增加伪造回归：`run_win_tests.py` 里只有 `case_selfcheck("x", ...)` 时，`x` 必须判“未差分”而不是“差分”；删掉该伪造引用后才允许绿。
5. 文档头表格同步改口径（现在写“差分：stage-0 与 qlmc 都跑”，与实现不符）。
6. **覆盖范围**：修复前 `check_cases.py` 的 `FIXTURE_DIR` 只指向 `tests/selfhost/`，根 `tests/*.qma` 的 200 项它根本看不到。v5.13 已把根目录纳入扫描；`--report` 直接输出 §4.1 的分布。

验收：`--self-test` 51/51 通过（v5.13 基线：可执行真差分 134/339、零引用 14、`--strict` 205 个真实缺口、CI `--max-gap 205`）；bl5 注册 12 条后 176 个缺口；slg 注册 t21_slice 后 175 个缺口；bl6 注册 12 条后真差分 179/342、零引用 7、163 个缺口；bl7 注册 12 条后真差分 194/344、零引用 6、150 个缺口；bl8 注册 12 条后真差分 207/345、零引用 5、138 个缺口；bl9 注册 t62_pool_log 后真差分 208/345、零引用 5、137 个缺口；bl9 第八批注册 12 条后真差分 220/345、零引用 4、`--strict` 125 个缺口（125 → 棘轮 `--max-gap 125`）；b055 合入 `t130_router_dispatch` 后基线重算为真差分 221/345、零引用 3、`--strict` 124 个缺口；bl10 第九批先注册 12 条（真差分 233/345、112 缺口），再把原 ❌ 但因 v5.53 的 `_elf_skip_mask` 修复而全绿的四条陆续改 ✅ 并登记（B097 `16af3fa`；B098/B099/B100 `ff7819f`）；**当前值：真差分 237/345、零引用 3、`--strict` 108 个缺口；CI 棘轮已收紧到 `--max-gap 108`**（150 → 138 → 137 → 125 → 112 → 111 → 108）。

> **修复记录（check_cases v2 / v5.13，commit ce6129e）**：六步全部落地。
> `DIFF_GATES` 只剩 `tests/qlmc_test.py`（`elf_diff.py` 派生）；
> `run_win_tests.py` 的引用按函数体 AST 分 stage-0 / qlmc / both 轨；
> `judge()` 出“已引用但未差分”档；`--self-test` 51 条断言（含
> `case_selfcheck`-only 必须判红、精确路径 `t2` ≠ `t27_str`、注释/docstring
> 不算引用）；扫描覆盖 selfhost 114 + 根 231；`--report` 只报不红，
> `--strict` 在真实缺口上红，CI 用 `--strict --max-gap 205` 棘轮（v5.13 基线；
> bl5 注册 12 条后收紧到 176，slg 注册 t21_slice 后收紧到 175，
> bl6 注册 12 条后收紧到 163，bl7 注册 12 条后收紧到 150，bl8 注册 12 条后收紧到 138，bl9 注册 t62_pool_log 后收紧到 137、第八批 12 条后收紧到 125，bl10 第九批 12 条后收紧到 112，B097 解锁后 111、B098-B100 解锁后 108，见本节验收行）。
> 根目录新分布：已注册 31 / 已有夹具未注册 200（直接 147 + 需平台 53）/
> 无夹具 0；可执行真差分 134/339。P0 行已按 `backlog_status.py` 的规则转 ✅
> （META `done=6`），现状证据里带修复 commit。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| P0 | P0 | `tools/dev/check_cases.py` 的 `DIFF_GATES` / `judge()`；`tests/run_win_tests.py` 的 `case_selfcheck` | `python3 tools/dev/check_cases.py --self-test`（伪造档：仅被 `run_win_tests.py` 的 `case_selfcheck` 引用的夹具必须判“仅 stage-0”，不得计入差分档）`&& python3 tools/dev/check_cases.py --report`（当前真差分 237/345、零引用 3）`&& python3 tools/dev/check_cases.py --strict`（当前 108 个真实缺口判红；v5.13 时为 205） | 修复前 `tools/dev/check_cases.py:L70` 把 `tests/run_win_tests.py` 列进 `DIFF_GATES`；但 `tests/run_win_tests.py:L200-210` 的 `case_selfcheck` 走 `build()` → `qlm_pe.transpile_win`（`tests/run_win_tests.py:L68`），只编 stage-0，从未调用 qlmc。**v5.13 已修（`ce6129e`）**：`DIFF_GATES` 只余 `tests/qlmc_test.py` + `tests/elf_diff.py`（派生），扫描覆盖根 231 + selfhost 114 | — | S | ✅ |

## 9. 已删除项及原因（489 项）

旧表 800 项 = 保留 311 + 删除 489。删除不是静默的：按原因给出旧编号与数量，模板族逐族说明为什么无法验收。

| 原因 | 类别 | 旧编号 | 数量 | 判据/说明 |
|---|---|---|---:|---|
| 不可执行（模板） | F-doc | 395–466 | 72 | “第 N 片”没有定义：无切片脚本、无章节/行号边界、无验收命令；9 份文档 × 8 片是模板×序号。 |
| 不可执行（模板） | G-flow | 467–545 | 79 | 79 行正文逐字相同，只改序号；版本流程已在 `08-handoff.md` §5.1，无独立产出。 |
| 不可执行（模板） | H-audit | 546–800 | 255 | “第 N 批”没有定义；8 目标 × 32 批是循环生成，`std/kv` 缺第 32 批正好暴露了填充本质。 |
| 不可执行（不修） | D-gaps 7.68 | 373 | 1 | 07-gaps 明确“登记，不修”。 |
| 已过时（已注册） | B-diff | 86、87、89、90、91、92、93、94、96、97、98、99、100、140、174、206、207、208、209、211 | 20 | 已在 `tests/qlmc_test.py` 的 `CASES`，差分门禁已覆盖。 |
| 已过时（已修/已定档） | D-gaps | 59 节（明细见 §9.1，不压缩成假区间） | 59 | 07-gaps 该节标题已 ✅/已修（含 7.61 逐行核对后的 15 条）。 |
| 已过时（已有自测） | E-gate | 382、383 | 2 | `check_builtin_arity` / `check_op_names` 已有 `--self-test`。 |
| 太大（需拆分） | D-gaps 7.31 | 333 | 1 | `bench/speed` 三个独立瓶颈方向，拆成可独立验收的子项后才允许重入。 |
| **合计** | | | **489** | |

### 9.1 逐项证据（不要静默删除）

**模板族**：

- F-doc 395–466：9 份文档 × 8 片；仓库里没有定义“片”的脚本/文档，`check_docs.py` 已有过期断言黑名单，人工再“找”一遍只会重复。
- G-flow 467–545：79 行逐字相同；`08-handoff.md` §5.1 已有版本流程清单，仓库历史已演练数百次。
- H-audit 546–800：8 目标 × 32 批；没有“批”的清单/脚本能回答“第 17 批含哪些文件”。

**B-diff 已注册（20 个，旧编号 86、87、89、90、91、92、93、94、96、97、98、99、100、140、174、206、207、208、209、211）**：

`s_inline.qma`、`s_inline_gen.qma`、`s_load_endpoints.qma`、`s_load_hoist.qma`、`s_loop_induct_sound.qma`、`s_nonneg_sound.qma`、`s_pow2_mod.qma`、`s_ref.qma`、`s_tail_self.qma`、`s_temp_end_rebuild.qma`、`s_thread_arg.qma`、`s_unsigned_mod.qma`、`s_unsigned_scope.qma`、`t129_ds.qma`、`t167_sendtimeout.qma`、`t194_qlmc_syntax.qma`、`t195_qlmc_strlen.qma`、`t196_qlmc_strslice.qma`、`t197_qlmc_thread.qma`、`t199_qlmc_mapiter.qma`

另有 **11 个**旧清单从未枚举、但实测已注册的夹具（不在 800 内，直接移出候选）：

`t201_qlmc_mapnew.qma`、`t202_qlmc_simd.qma`、`t203_qlmc_aes.qma`、`t27_str.qma`、`t34_vec.qma`、`t40_mem.qma`、`t44_str.qma`、`t46_json.qma`、`t49_width.qma`、`t75_utf8.qma`、`t85_narrowstore.qma`

**D-gaps 已过时/不修/太大（62 节，含旧清单之后新增的 7.70）**：

| 节 | 行 | 处置 | 理由 |
|---|---:|---|---|
| 7.1 | 900 | 已过时 | 07-gaps 历史记录（已修/已定档，无开放状态标记） |
| 7.2 | 914 | 已过时 | 07-gaps 历史记录（已修/已定档，无开放状态标记） |
| 7.3 | 924 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.4 | 935 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.5 | 992 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.6 | 1070 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.7 | 1113 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.8 | 1132 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.9 | 1177 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.10 | 1194 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.11 | 1223 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.12 | 1269 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.13 | 1297 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.14 | 1389 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.15 | 1437 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.16 | 1449 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.17 | 1463 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.18 | 1506 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.19 | 1583 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.21 | 1611 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.22 | 1636 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.23 | 1680 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.24 | 1695 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.26 | 1740 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.27 | 1769 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.28 | 1820 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.29 | 1892 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.30 | 1921 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.31 | 1953 | 太大 | 太大：`bench/speed` 三个独立瓶颈方向，需拆分后重入 |
| 7.32 | 2323 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.33 | 2447 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.34 | 2496 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.35 | 2526 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.36 | 2554 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.37 | 2634 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.38 | 2669 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.39 | 2699 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.40 | 2724 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.41 | 2741 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.42 | 2785 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.43 | 2834 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.44 | 3481 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.45 | 3609 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.46 | 3677 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.47 | 3834 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.48 | 3774 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.49 | 3820 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.51 | 3871 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.53 | 3977 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.54 | 4017 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.55 | 4239 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.56 | 4258 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.57 | 4271 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.58 | 4292 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.59 | 4337 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.61 | 4442 | 已过时 | 已过时：15 行分叉表全部已修或为平台差异（原审计误判“太大”） |
| 7.62 | 4490 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.65 | 4648 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.66 | 4796 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.67 | 4840 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.68 | 4905 | 不修 | 07-gaps 明确“登记，不修”，无可验收产出 |
| 7.70 | 4977 | 不修 | 07-gaps 明确“不修”：根因是类型推断本体，超出单项范围 |

**E-gate 382 / 383**：两个门禁都已有 `--self-test`，旧项“加一条它能抓的假想回归”已经完成，移出。

## 10. 复核

```bash
# 1) 重新枚举，必须与本文逐字节一致（对象变了就该重生成）
python3 tools/dev/backlog_gen.py --check

# 2) 结构 / 五元组 / 总数 / ✅ commit / 去重
python3 tools/dev/backlog_status.py --self-test
python3 tools/dev/backlog_status.py

# 3) 文本门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_names.py
python3 tools/dev/check_origin.py
python3 tools/dev/check_cases.py --strict
```

各项总数由 `<!-- BACKLOG-META -->` 声明，`backlog_status.py` 同时校验“声明值 == 实际行数 == 分类小计”；声明值与实际不一致就红，防止有人只改表头数字。

## 11. v5.58 收口对照（2026-12-15）

> 本节只做"旧 ID → 本版状态"的对照，**不新增清单项**（不改 §0 的 404 项与
> BACKLOG-META 计数）；v5.58 新暴露的**形状缺口**登记在
> [`07-gaps.md`](07-gaps.md) §5.1。权威账本同步见 `MEMORY-BACKLOG.md` §6。

| 旧 ID | 原条目 | v5.58 状态 | 证据 |
|---|---|---|---|
| M19 | 编译器循环展开器 | ✅ 已交付：4× 展开 + 标量尾；unroll-only 编译器上 `b35_branch` 21.1→10.5 ms（2.01×），0.99× C。**final 上被 ifconv 回归到约 2.0×（task-44 修复中/待复测）** | `UNROLL-REPORT.md`；`PERF-V558-VERIFY.md` §3.1 |
| M21 | LICM / 循环分析 + 插入机制 | ✅ 插入机制重写（冻结扫描区间 + 全部 vreg 区间重算）；窄口径零候选、零回归；LOAD 外提仍等别名分析 | `LICM-REPORT.md` |
| M29 | qlmc_test 的 wine XDG 噪声归一化 | ✅ 8 条环境假红转真 PASS（`tests/qlm_diag_norm.py::strip_noise_lines`）；全量复跑数字见 `06-status.md` 与 `FINAL-GATE.md` | `PITFIX-REPORT.md` §B |
| M31 | elf_diff 时间戳归一化 | ✅ v5.46 已修（`32e5b60`），本版复核 t62 连跑通过；elf_diff 无已知红 | `PITFIX-REPORT.md` §C |
| M44 | vec 内联布局 | ⬜ 审计后**不改编译器**：bounds-off 下与 gcc 同形、三项基准计时区无 vec 操作；判据改靶 `tests/vec_inline_test.qma` | `VEC-INLINE-REPORT.md` |

**v5.58 新增缺口（不进本清单计数）**：自动向量化广度（`vec[int]` / 点积 /
f64 / NEON）、标量 codegen（归纳变量 / 常量除数守卫 / 内联 / 字符串运行时）、
递归差距（`b3` / `b77`）、展开器形参界、if-conversion 广度 —— 逐条证据与前置见
[`07-gaps.md`](07-gaps.md) §5.1。
