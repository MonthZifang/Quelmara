# Quelmara 任务清单（真实枚举重建）

> 重建基准：v5.8.0（`ced2cb2`）。原 800 项表冻结在 [`tools/dev/backlog-800-archive.md`](../tools/dev/backlog-800-archive.md)（`git show 2d64924:docs/BACKLOG.md`）。
> 可执行性审计：[`BACKLOG-AUDIT.md`](BACKLOG-AUDIT.md)。
> 生成脚本：[`tools/dev/backlog_gen.py`](../tools/dev/backlog_gen.py) —— 先枚举对象再写表，数量对不上拒绝生成。
> 结构门禁：[`tools/dev/backlog_status.py`](../tools/dev/backlog_status.py) —— 总数 / 五元组 / ✅ commit / 去重。

<!-- BACKLOG-META
total=315
A=78 B=102 C=110 D=8 E=16 P0=1
direct=176 prereq=139 done=21
deleted=489 template=406 obsolete=81 too_big=1 wontfix=1
-->

## 0. 总账

本清单不是“800 删到 311”的同一张表。按审计建议**先删后加**：

- **删**：从旧 800 项移出 489 项（406 模板 / 81 已过时 / 1 太大 / 1 不修），逐条见 §9。
- **留**：审计判定的 311 个**对象**全部保留（审计口径 213 可直接执行 + 98 需要前置）；6 个假的 `std/net_*` 路径改成真实路径。
- **补**：v5.8 的真实枚举补回旧清单漏掉的 92 个对象（B +80 / C +10 / A +1 / D +1），外加 1 个门禁缺陷（P0）。**这张表每次重新枚举**：夹具注册进 `CASES` 会让 B 变小、新增 `std` 模块/内建会让 A/C 变大、`07-gaps` 的保留项会让 D 变化 —— v5.59 重新枚举为 A=78 / B=102 / C=110 / D=8 → **315 项**。

| 类别 | 对象来源（真实枚举） | 项数 | 直接可执行 | 需要前置 | 已完成 |
|---|---|---:|---:|---:|---:|
| A-ports | `std/**/*.qma` | 78 | 66 | 12 | 0 |
| B-diff | 根 `tests/*.qma` 中未注册进 `CASES` 的 102 个 | 102 | 47 | 55 | 0 |
| C-builtin | qlmc 分派内建 | 110 | 47 | 63 | 0 |
| D-gaps | `07-gaps.md` 待处理小节 | 8 | 7 | 1 | 0 |
| E-gate | 18 个旧门禁项剔除 2 个过时 | 16 | 8 | 8 | 15 |
| P0 | `check_cases` 差分口径缺陷 | 1 | 1 | 0 | 1 |
| **合计** | | **315** | **176** | **139** | **21** |

### 0.1 与审计 311 项的差异

| 来源 | 数量 | 证据 |
|---|---:|---|
| 审计保留（213 + 98） | 311 | `docs/BACKLOG-AUDIT.md` §2 |
| B-diff 漏枚举补回 | +80 | 根 `tests/*.qma` 实测 231；旧清单只收 140（`t1*` 前缀漏 91，其中 11 已注册进 `CASES`） |
| C-builtin 漏枚举补回 | +10 | 内建分派实测 106；v5.8 合入 epoll/eventfd/timerfd 10 个 |
| A-ports 漏枚举补回 | +1 | `std/net/reactor_linux.qma`；另 6 个假路径已改正 |
| D-gaps 新增 | +1 | `07-gaps 7.69`（v5.3 登记，旧审计基准之后新增） |
| 本轮新发现 P0 | +1 | `check_cases` 把 stage-0 自检误记为差分（§8） |
| v5.8 之后重新枚举 | -89 | 夹具注册让 B 从 200 降到 102、新增 `std` 模块/内建让 A/C 从 74/106 变为 78/110、`07-gaps` 保留项让 D 从 7 变 8（本次逐项见 §3–§6） |
| **合计** | **315** | |

> **直接/前置口径说明**：保留的 311 个对象不变；但审计的 213/98 只把网络/线程/`@ffi`/channel 算前置。本清单按代码里真实的平台 API 重算，旧 B 类 120 项中有 39 项带文件/时钟/网络依赖，因此保留集重算为 **198 直接 + 113 前置**；补录 92 项与 P0 后，全表为 **176 直接 + 139 前置**。这不是新增/删除对象，是同一批对象的依赖判定变严。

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

## 3. A-ports（78 项：66 直接 + 12 前置）

判据统一为 qlmc 的 ELF 库编译：`build/qlmc.exe build <mod> --target elf -lib -o build/stdelf/<mod>.bin`；编译期硬失败即红。`@ffi` 闭包模块先等 PRE-A。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| A01 | A-ports | `std/aes.qma`（1087 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/aes.qma --target elf -lib -o build/stdelf/aes.bin` | std/aes.qma:L1-1087；docs/03-stdlib.md:L16；3 个调用方 import（tests/selfhost/s45_aesmain.qma） | — | L | ⬜ |
| A02 | A-ports | `std/b64.qma`（209 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/b64.qma --target elf -lib -o build/stdelf/b64.bin` | std/b64.qma:L1-209；docs/03-stdlib.md:L17；3 个调用方 import（tests/t177_ws_sse.qma） | — | M | ⬜ |
| A03 | A-ports | `std/blake2b.qma`（405 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/blake2b.qma --target elf -lib -o build/stdelf/blake2b.bin` | std/blake2b.qma:L1-405；docs/03-stdlib.md:L18；1 个调用方 import（tests/t97_blake2b.qma） | — | M | ⬜ |
| A04 | A-ports | `std/cli.qma`（181 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/cli.qma --target elf -lib -o build/stdelf/cli.bin` | std/cli.qma:L1-181；docs/03-stdlib.md:L19；1 个调用方 import（tests/t77_cli.qma） | — | S | ⬜ |
| A05 | A-ports | `std/cookie.qma`（164 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/cookie.qma --target elf -lib -o build/stdelf/cookie.bin` | std/cookie.qma:L1-164；docs/03-stdlib.md:L20；1 个调用方 import（tests/t109_cookie.qma） | — | S | ⬜ |
| A06 | A-ports | `std/core.qma`（25 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/core.qma --target elf -lib -o build/stdelf/core.bin` | std/core.qma:L1-25；docs/03-stdlib.md:L21；44 个调用方 import（examples/hello.qma） | — | S | ⬜ |
| A07 | A-ports | `std/crc64.qma`（73 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/crc64.qma --target elf -lib -o build/stdelf/crc64.bin` | std/crc64.qma:L1-73；docs/03-stdlib.md:L22；1 个调用方 import（tests/t95_hash512.qma） | — | S | ⬜ |
| A08 | A-ports | `std/csv.qma`（142 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/csv.qma --target elf -lib -o build/stdelf/csv.bin` | std/csv.qma:L1-142；docs/03-stdlib.md:L23；1 个调用方 import（tests/t113_csv.qma） | — | S | ⬜ |
| A09 | A-ports | `std/deque.qma`（207 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/deque.qma --target elf -lib -o build/stdelf/deque.bin` | std/deque.qma:L1-207；docs/03-stdlib.md:L24；1 个调用方 import（tests/t74_set_deque.qma） | — | M | ⬜ |
| A10 | A-ports | `std/ds.qma`（194 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/ds.qma --target elf -lib -o build/stdelf/ds.bin` | std/ds.qma:L1-194；docs/03-stdlib.md:L25；2 个调用方 import（tests/selfhost/s91_csubns_spill.qma） | — | S | ⬜ |
| A11 | A-ports | `std/f64.qma`（404 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/f64.qma --target elf -lib -o build/stdelf/f64.bin` | std/f64.qma:L1-404；docs/03-stdlib.md:L26；1 个调用方 import（tests/f64_elf.qma） | — | M | ⬜ |
| A12 | A-ports | `std/fs.qma`（228 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/fs.qma --target elf -lib -o build/stdelf/fs.bin` | std/fs.qma:L1-228；docs/03-stdlib.md:L27；1 个调用方 import（tests/t131_log.qma） | PRE-A | M | ⬜ |
| A13 | A-ports | `std/gen.qma`（103 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gen.qma --target elf -lib -o build/stdelf/gen.bin` | std/gen.qma:L1-103；docs/03-stdlib.md:L28；3 个调用方 import（tests/t105_strorder.qma） | — | S | ⬜ |
| A14 | A-ports | `std/gfx.qma`（465 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gfx.qma --target elf -lib -o build/stdelf/gfx.bin` | std/gfx.qma:L1-465；docs/03-stdlib.md:L29；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ |
| A15 | A-ports | `std/gfx_elf.qma`（1225 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gfx_elf.qma --target elf -lib -o build/stdelf/gfx_elf.bin` | std/gfx_elf.qma:L1-1225；docs/03-stdlib.md:L30；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | L | ⬜ |
| A16 | A-ports | `std/gfx_win.qma`（1309 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gfx_win.qma --target elf -lib -o build/stdelf/gfx_win.bin` | std/gfx_win.qma:L1-1309；docs/03-stdlib.md:L31；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | PRE-A | L | ⬜ |
| A17 | A-ports | `std/gzip.qma`（1009 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/gzip.qma --target elf -lib -o build/stdelf/gzip.bin` | std/gzip.qma:L1-1009；docs/03-stdlib.md:L32；2 个调用方 import（tests/t47_gzip.qma） | — | L | ⬜ |
| A18 | A-ports | `std/hash.qma`（55 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/hash.qma --target elf -lib -o build/stdelf/hash.bin` | std/hash.qma:L1-55；docs/03-stdlib.md:L33；1 个调用方 import（tests/t76_codec.qma） | — | S | ⬜ |
| A19 | A-ports | `std/hex.qma`（111 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/hex.qma --target elf -lib -o build/stdelf/hex.bin` | std/hex.qma:L1-111；docs/03-stdlib.md:L34；17 个调用方 import（tests/selfhost/s45_aesmain.qma） | — | S | ⬜ |
| A20 | A-ports | `std/http.qma`（1169 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/http.qma --target elf -lib -o build/stdelf/http.bin` | std/http.qma:L1-1169；docs/03-stdlib.md:L35；5 个调用方 import（examples/http_demo.qma） | PRE-A | L | ⬜ |
| A21 | A-ports | `std/http_chunk.qma`（173 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/http_chunk.qma --target elf -lib -o build/stdelf/http_chunk.bin` | std/http_chunk.qma:L1-173；docs/03-stdlib.md:L36；1 个调用方 import（tests/t158_chunk.qma） | — | S | ⬜ |
| A22 | A-ports | `std/httpc.qma`（449 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/httpc.qma --target elf -lib -o build/stdelf/httpc.bin` | std/httpc.qma:L1-449；docs/03-stdlib.md:L37；2 个调用方 import（tests/t168_httpc_bulk.qma） | — | M | ⬜ |
| A23 | A-ports | `std/httpc_net.qma`（542 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/httpc_net.qma --target elf -lib -o build/stdelf/httpc_net.bin` | std/httpc_net.qma:L1-542；docs/03-stdlib.md:L38；2 个调用方 import（tests/t168_httpc_bulk.qma） | PRE-A | M | ⬜ |
| A24 | A-ports | `std/httpdate.qma`（257 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/httpdate.qma --target elf -lib -o build/stdelf/httpdate.bin` | std/httpdate.qma:L1-257；docs/03-stdlib.md:L39；1 个调用方 import（tests/t112_httpdate.qma） | — | M | ⬜ |
| A25 | A-ports | `std/json.qma`（1189 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/json.qma --target elf -lib -o build/stdelf/json.bin` | std/json.qma:L1-1189；docs/03-stdlib.md:L40；2 个调用方 import（tests/selfhost/s90_str_escapes.qma） | — | L | ⬜ |
| A26 | A-ports | `std/kv.qma`（334 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/kv.qma --target elf -lib -o build/stdelf/kv.bin` | std/kv.qma:L1-334；docs/03-stdlib.md:L41；2 个调用方 import（tests/kv_fixture.qma） | PRE-A | M | ⬜ |
| A27 | A-ports | `std/log.qma`（347 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/log.qma --target elf -lib -o build/stdelf/log.bin` | std/log.qma:L1-347；docs/03-stdlib.md:L42；6 个调用方 import（tests/log_streams.qma） | — | M | ⬜ |
| A28 | A-ports | `std/logfile.qma`（312 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/logfile.qma --target elf -lib -o build/stdelf/logfile.bin` | std/logfile.qma:L1-312；docs/03-stdlib.md:L43；1 个调用方 import（tests/t131_log.qma） | PRE-A | M | ⬜ |
| A29 | A-ports | `std/lru.qma`（291 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/lru.qma --target elf -lib -o build/stdelf/lru.bin` | std/lru.qma:L1-291；docs/03-stdlib.md:L44；1 个调用方 import（tests/t78_lru.qma） | — | M | ⬜ |
| A30 | A-ports | `std/math.qma`（825 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/math.qma --target elf -lib -o build/stdelf/math.bin` | std/math.qma:L1-825；docs/03-stdlib.md:L45；2 个调用方 import（tests/t64_math.qma） | — | L | ⬜ |
| A31 | A-ports | `std/md5.qma`（301 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/md5.qma --target elf -lib -o build/stdelf/md5.bin` | std/md5.qma:L1-301；docs/03-stdlib.md:L46；1 个调用方 import（tests/t80_md5.qma） | — | M | ⬜ |
| A32 | A-ports | `std/mem.qma`（439 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/mem.qma --target elf -lib -o build/stdelf/mem.bin` | std/mem.qma:L1-439；docs/03-stdlib.md:L47；3 个调用方 import（tests/t143_parshard.qma） | — | M | ⬜ |
| A33 | A-ports | `std/mime.qma`（215 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/mime.qma --target elf -lib -o build/stdelf/mime.bin` | std/mime.qma:L1-215；docs/03-stdlib.md:L48；1 个调用方 import（tests/t106_weblib.qma） | — | M | ⬜ |
| A34 | A-ports | `std/multipart.qma`（172 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/multipart.qma --target elf -lib -o build/stdelf/multipart.bin` | std/multipart.qma:L1-172；docs/03-stdlib.md:L49；1 个调用方 import（tests/t111_multipart.qma） | — | S | ⬜ |
| A35 | A-ports | `std/net.qma`（283 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net.qma --target elf -lib -o build/stdelf/net.bin` | std/net.qma:L1-283；docs/03-stdlib.md:L50；16 个调用方 import（examples/echo_concurrent.qma） | — | M | ⬜ |
| A36 | A-ports | `std/net/addr.qma`（328 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/addr.qma --target elf -lib -o build/stdelf/net_addr.bin` | std/net/addr.qma:L1-328；docs/03-stdlib.md:L51；2 个调用方 import（tests/t140_net6.qma） | — | M | ⬜ |
| A37 | A-ports | `std/net/core.qma`（319 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/core.qma --target elf -lib -o build/stdelf/net_core.bin` | std/net/core.qma:L1-319；docs/03-stdlib.md:L52；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ |
| A38 | A-ports | `std/net/dns.qma`（410 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/dns.qma --target elf -lib -o build/stdelf/net_dns.bin` | std/net/dns.qma:L1-410；docs/03-stdlib.md:L53；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ |
| A39 | A-ports | `std/net/reactor.qma`（387 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/reactor.qma --target elf -lib -o build/stdelf/net_reactor.bin` | std/net/reactor.qma:L1-387；docs/03-stdlib.md:L54；2 个调用方 import（examples/echo_reactor.qma） | PRE-A | M | ⬜ |
| A40 | A-ports | `std/net/reactor_linux.qma`（266 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/reactor_linux.qma --target elf -lib -o build/stdelf/net_reactor_linux.bin` | std/net/reactor_linux.qma:L1-266；docs/03-stdlib.md:L55；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | M | ⬜ |
| A41 | A-ports | `std/net/udp.qma`（53 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/udp.qma --target elf -lib -o build/stdelf/net_udp.bin` | std/net/udp.qma:L1-53；docs/03-stdlib.md:L56；2 个调用方 import（tests/t192_qlmc_udp_send.qma） | — | S | ⬜ |
| A42 | A-ports | `std/net/udp6.qma`（60 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/net/udp6.qma --target elf -lib -o build/stdelf/net_udp6.bin` | std/net/udp6.qma:L1-60；docs/03-stdlib.md:L57；1 个调用方 import（tests/t173_udp6.qma） | — | S | ⬜ |
| A43 | A-ports | `std/p256.qma`（680 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/p256.qma --target elf -lib -o build/stdelf/p256.bin` | std/p256.qma:L1-680；docs/03-stdlib.md:L58；1 个调用方 import（tests/t67_ecdsa.qma） | — | L | ⬜ |
| A44 | A-ports | `std/p384.qma`（598 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/p384.qma --target elf -lib -o build/stdelf/p384.bin` | std/p384.qma:L1-598；docs/03-stdlib.md:L59；1 个调用方 import（tests/t160_p384.qma） | — | M | ⬜ |
| A45 | A-ports | `std/park.qma`（69 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/park.qma --target elf -lib -o build/stdelf/park.bin` | std/park.qma:L1-69；docs/03-stdlib.md:L60；1 个调用方 import（tests/t170_wg_park.qma） | PRE-A | S | ⬜ |
| A46 | A-ports | `std/park_linux.qma`（93 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/park_linux.qma --target elf -lib -o build/stdelf/park_linux.bin` | std/park_linux.qma:L1-93；docs/03-stdlib.md:L61；1 个调用方 import（tests/t172_park_linux.qma） | — | S | ⬜ |
| A47 | A-ports | `std/path.qma`（156 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/path.qma --target elf -lib -o build/stdelf/path.bin` | std/path.qma:L1-156；docs/03-stdlib.md:L62；1 个调用方 import（tests/t114_path.qma） | — | S | ⬜ |
| A48 | A-ports | `std/rand.qma`（75 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/rand.qma --target elf -lib -o build/stdelf/rand.bin` | std/rand.qma:L1-75；docs/03-stdlib.md:L63；3 个调用方 import（tests/t175_static_words.qma） | — | S | ⬜ |
| A49 | A-ports | `std/rand_cs.qma`（51 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/rand_cs.qma --target elf -lib -o build/stdelf/rand_cs.bin` | std/rand_cs.qma:L1-51；docs/03-stdlib.md:L64；1 个调用方 import（tests/t175_rand_cs.qma） | PRE-A | S | ⬜ |
| A50 | A-ports | `std/regex.qma`（721 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/regex.qma --target elf -lib -o build/stdelf/regex.bin` | std/regex.qma:L1-721；docs/03-stdlib.md:L65；1 个调用方 import（tests/t99_regex.qma） | — | L | ⬜ |
| A51 | A-ports | `std/region.qma`（171 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/region.qma --target elf -lib -o build/stdelf/region.bin` | std/region.qma:L1-171；docs/03-stdlib.md:L66；1 个调用方 import（tests/selfhost/s105_arena_loop.qma） | — | S | ⬜ |
| A52 | A-ports | `std/router.qma`（238 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/router.qma --target elf -lib -o build/stdelf/router.bin` | std/router.qma:L1-238；docs/03-stdlib.md:L67；2 个调用方 import（tests/t106_weblib.qma） | — | M | ⬜ |
| A53 | A-ports | `std/rsa.qma`（401 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/rsa.qma --target elf -lib -o build/stdelf/rsa.bin` | std/rsa.qma:L1-401；docs/03-stdlib.md:L68；2 个调用方 import（tests/t71_rsa.qma） | — | M | ⬜ |
| A54 | A-ports | `std/serialize.qma`（117 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/serialize.qma --target elf -lib -o build/stdelf/serialize.bin` | std/serialize.qma:L1-117；docs/03-stdlib.md:L69；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | S | ⬜ |
| A55 | A-ports | `std/session.qma`（108 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/session.qma --target elf -lib -o build/stdelf/session.bin` | std/session.qma:L1-108；docs/03-stdlib.md:L70；1 个调用方 import（tests/t110_session.qma） | — | S | ⬜ |
| A56 | A-ports | `std/set.qma`（176 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/set.qma --target elf -lib -o build/stdelf/set.bin` | std/set.qma:L1-176；docs/03-stdlib.md:L71；1 个调用方 import（tests/t74_set_deque.qma） | — | S | ⬜ |
| A57 | A-ports | `std/sha1.qma`（176 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sha1.qma --target elf -lib -o build/stdelf/sha1.bin` | std/sha1.qma:L1-176；docs/03-stdlib.md:L72；2 个调用方 import（tests/t177_ws_sse.qma） | — | S | ⬜ |
| A58 | A-ports | `std/sha256.qma`（751 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sha256.qma --target elf -lib -o build/stdelf/sha256.bin` | std/sha256.qma:L1-751；docs/03-stdlib.md:L73；1 个调用方 import（tests/t43_sha256.qma） | — | L | ⬜ |
| A59 | A-ports | `std/sha512.qma`（426 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sha512.qma --target elf -lib -o build/stdelf/sha512.bin` | std/sha512.qma:L1-426；docs/03-stdlib.md:L74；1 个调用方 import（tests/t95_hash512.qma） | — | M | ⬜ |
| A60 | A-ports | `std/sort.qma`（81 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sort.qma --target elf -lib -o build/stdelf/sort.bin` | std/sort.qma:L1-81；docs/03-stdlib.md:L75；1 个调用方 import（tests/t58_stdmin.qma） | — | S | ⬜ |
| A61 | A-ports | `std/sse.qma`（265 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sse.qma --target elf -lib -o build/stdelf/sse.bin` | std/sse.qma:L1-265；docs/03-stdlib.md:L76；2 个调用方 import（examples/sse_demo.qma） | PRE-A | M | ⬜ |
| A62 | A-ports | `std/staticfile.qma`（273 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/staticfile.qma --target elf -lib -o build/stdelf/staticfile.bin` | std/staticfile.qma:L1-273；docs/03-stdlib.md:L77；2 个调用方 import（tests/t107_staticfile.qma） | — | M | ⬜ |
| A63 | A-ports | `std/str.qma`（579 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/str.qma --target elf -lib -o build/stdelf/str.bin` | std/str.qma:L1-579；docs/03-stdlib.md:L78；24 个调用方 import（examples/http_gzip.qma） | — | M | ⬜ |
| A64 | A-ports | `std/sync.qma`（314 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/sync.qma --target elf -lib -o build/stdelf/sync.bin` | std/sync.qma:L1-314；docs/03-stdlib.md:L79；6 个调用方 import（tests/t121_syncmpmc.qma） | — | M | ⬜ |
| A65 | A-ports | `std/time.qma`（16 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/time.qma --target elf -lib -o build/stdelf/time.bin` | std/time.qma:L1-16；docs/03-stdlib.md:L80；1 个调用方 import（tests/t70_times.qma） | — | S | ⬜ |
| A66 | A-ports | `std/timer.qma`（264 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/timer.qma --target elf -lib -o build/stdelf/timer.bin` | std/timer.qma:L1-264；docs/03-stdlib.md:L81；2 个调用方 import（tests/t132_timer.qma） | — | M | ⬜ |
| A67 | A-ports | `std/tls13.qma`（356 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/tls13.qma --target elf -lib -o build/stdelf/tls13.bin` | std/tls13.qma:L1-356；docs/03-stdlib.md:L82；4 个调用方 import（examples/https_get.qma） | — | M | ⬜ |
| A68 | A-ports | `std/tls_client.qma`（506 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/tls_client.qma --target elf -lib -o build/stdelf/tls_client.bin` | std/tls_client.qma:L1-506；docs/03-stdlib.md:L83；4 个调用方 import（examples/https_get.qma） | — | M | ⬜ |
| A69 | A-ports | `std/tls_net.qma`（193 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/tls_net.qma --target elf -lib -o build/stdelf/tls_net.bin` | std/tls_net.qma:L1-193；docs/03-stdlib.md:L84；3 个调用方 import（examples/https_get.qma） | PRE-A | S | ⬜ |
| A70 | A-ports | `std/ucore.qma`（663 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/ucore.qma --target elf -lib -o build/stdelf/ucore.bin` | std/ucore.qma:L1-663；docs/03-stdlib.md:L85；1 个调用方 import（tests/t200_ucore.qma） | — | L | ⬜ |
| A71 | A-ports | `std/url.qma`（501 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/url.qma --target elf -lib -o build/stdelf/url.bin` | std/url.qma:L1-501；docs/03-stdlib.md:L86；1 个调用方 import（tests/t45_url.qma） | — | M | ⬜ |
| A72 | A-ports | `std/utf8.qma`（214 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/utf8.qma --target elf -lib -o build/stdelf/utf8.bin` | std/utf8.qma:L1-214；docs/03-stdlib.md:L87；1 个调用方 import（tests/t75_utf8.qma） | — | M | ⬜ |
| A73 | A-ports | `std/uuid.qma`（120 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/uuid.qma --target elf -lib -o build/stdelf/uuid.bin` | std/uuid.qma:L1-120；docs/03-stdlib.md:L88；1 个调用方 import（tests/t115_uuid.qma） | — | S | ⬜ |
| A74 | A-ports | `std/ws.qma`（605 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/ws.qma --target elf -lib -o build/stdelf/ws.bin` | std/ws.qma:L1-605；docs/03-stdlib.md:L89；2 个调用方 import（examples/ws_demo.qma） | PRE-A | L | ⬜ |
| A75 | A-ports | `std/x11.qma`（1000 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x11.qma --target elf -lib -o build/stdelf/x11.bin` | std/x11.qma:L1-1000；docs/03-stdlib.md:L90；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译） | — | L | ⬜ |
| A76 | A-ports | `std/x25519.qma`（410 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x25519.qma --target elf -lib -o build/stdelf/x25519.bin` | std/x25519.qma:L1-410；docs/03-stdlib.md:L91；1 个调用方 import（tests/t65_x25519.qma） | — | M | ⬜ |
| A77 | A-ports | `std/x509.qma`（1009 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x509.qma --target elf -lib -o build/stdelf/x509.bin` | std/x509.qma:L1-1009；docs/03-stdlib.md:L92；4 个调用方 import（examples/https_get.qma） | — | L | ⬜ |
| A78 | A-ports | `std/x509roots.qma`（128 行） | `mkdir -p build/stdelf && build/qlmc.exe build std/x509roots.qma --target elf -lib -o build/stdelf/x509roots.bin` | std/x509roots.qma:L1-128；docs/03-stdlib.md:L93；1 个调用方 import（tests/t159_roots.qma） | — | S | ⬜ |

## 4. B-diff（102 项：47 直接 + 55 前置）

### 4.1 按覆盖状态重排（注册档由 `CASES` 精确判）

| 覆盖状态 | 数量 | 判定依据 | 处置 |
|---|---:|---|---|
| 已注册（`CASES`） | 244 | `tests/qlmc_test.py` 的 `CASES` 精确命中 | 移出待办（已过时，§9） |
| 已有夹具未注册 | 47 | 有 `tests/*.qma`，但不在 `CASES`；含零引用 13 个 | 本清单 B 项（直接） |
| 无夹具 | 0 | B-diff 的对象就是夹具 | — |
| 需平台 | 55 | 网络/线程/文件/时钟/`@ffi`/`syscall` 标记 | 本清单 B 项（前置 PRE-B） |
| **合计** | **346** | | |

> 反查命令（check_cases v2）：`python3 tools/dev/check_cases.py --report -v` 现在同时覆盖 `tests/selfhost/` 与根 `tests/*.qma`，输出本表的“已注册 / 已有夹具未注册 / 零引用 / 需平台”分布；差分档只认 `CASES`，`run_win_tests.py` 的 `case_selfcheck*` 只算 stage-0 引用。零引用数的机器口径与 `enum_diff()` 的整行文本口径可能差几项（AST 能认出 `os.path.join` 拆路径，文本扫描认不出）；本表的 13 是 `enum_diff()` 口径，`check_cases` 报 14 个可执行零引用（差额来自它认得出 `os.path.join` 拆路径与裸基名）。

### 4.2 任务表

判据统一为四格差分：`python3 tools/dev/diff_sweep.py tests/<name>.qma --qlmc build/qlmc.exe`；网络/超时类加 `--timeout 60`。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| B001 | B-diff | `tests/a64_bss_align.qma`（64 行） | `python3 tools/dev/diff_sweep.py tests/a64_bss_align.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B002 | B-diff | `tests/a64_net_tcp.qma`（58 行） | `python3 tools/dev/diff_sweep.py tests/a64_net_tcp.qma --qlmc build/qlmc.exe --timeout 60` | tests/a64_net_test.py:L54（列表/循环引用）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B003 | B-diff | `tests/auto_vec_floyd_x86.qma`（231 行） | `python3 tools/dev/diff_sweep.py tests/auto_vec_floyd_x86.qma --qlmc build/qlmc.exe --timeout 60` | tests/auto_vec_floyd_test.py:L37（引用） 等 2 处；平台标记：时钟/定时器 | PRE-B | M | ⬜ |
| B004 | B-diff | `tests/chan_close_fail.qma`（9 行） | `python3 tools/dev/diff_sweep.py tests/chan_close_fail.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1549（列表/循环引用） 等 3 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B005 | B-diff | `tests/chan_double_close.qma`（9 行） | `python3 tools/dev/diff_sweep.py tests/chan_double_close.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1550（列表/循环引用） 等 3 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B006 | B-diff | `tests/cse_zero_barrier.qma`（88 行） | `python3 tools/dev/diff_sweep.py tests/cse_zero_barrier.qma --qlmc build/qlmc.exe` | tests/cse_zero_barrier_test.py:L14（引用） | — | S | ⬜ |
| B007 | B-diff | `tests/extern_decl.qma`（11 行） | `python3 tools/dev/diff_sweep.py tests/extern_decl.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L313（sh）；平台标记：@ffi/extern | PRE-B | S | ⬜ |
| B008 | B-diff | `tests/kv_fixture.qma`（60 行） | `python3 tools/dev/diff_sweep.py tests/kv_fixture.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B009 | B-diff | `tests/net_connect_linux.qma`（13 行） | `python3 tools/dev/diff_sweep.py tests/net_connect_linux.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L367（sh）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B010 | B-diff | `tests/net_echo_linux.qma`（27 行） | `python3 tools/dev/diff_sweep.py tests/net_echo_linux.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L339（sh）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B011 | B-diff | `tests/s_tail_ret0.qma`（13 行） | `python3 tools/dev/diff_sweep.py tests/s_tail_ret0.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B012 | B-diff | `tests/slice_f64_cmp.qma`（65 行） | `python3 tools/dev/diff_sweep.py tests/slice_f64_cmp.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B013 | B-diff | `tests/t10.qma`（36 行） | `python3 tools/dev/diff_sweep.py tests/t10.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2522（case_selfcheck，仅 stage-0） 等 3 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B014 | B-diff | `tests/t101_bounds.qma`（132 行） | `python3 tools/dev/diff_sweep.py tests/t101_bounds.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2292（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B015 | B-diff | `tests/t102_generic_impl.qma`（127 行） | `python3 tools/dev/diff_sweep.py tests/t102_generic_impl.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2294（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B016 | B-diff | `tests/t103_generic_enum.qma`（134 行） | `python3 tools/dev/diff_sweep.py tests/t103_generic_enum.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2296（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B017 | B-diff | `tests/t104_generic_enum_impl.qma`（100 行） | `python3 tools/dev/diff_sweep.py tests/t104_generic_enum_impl.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2298（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B018 | B-diff | `tests/t108_staticserve.qma`（75 行） | `python3 tools/dev/diff_sweep.py tests/t108_staticserve.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2306（case_selfcheck，仅 stage-0）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B019 | B-diff | `tests/t11.qma`（50 行） | `python3 tools/dev/diff_sweep.py tests/t11.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1519（引用） 等 5 处 | — | S | ⬜ |
| B020 | B-diff | `tests/t115_derive.qma`（145 行） | `python3 tools/dev/diff_sweep.py tests/t115_derive.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2310（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B021 | B-diff | `tests/t116_iface_multi.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t116_iface_multi.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2089（case_selfcheck，仅 stage-0） 等 3 处 | — | S | ⬜ |
| B022 | B-diff | `tests/t116_ownview.qma`（91 行） | `python3 tools/dev/diff_sweep.py tests/t116_ownview.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2349（case_selfcheck，仅 stage-0）；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B023 | B-diff | `tests/t117_simdintdot.qma`（149 行） | `python3 tools/dev/diff_sweep.py tests/t117_simdintdot.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2287（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B024 | B-diff | `tests/t118_iface_own.qma`（105 行） | `python3 tools/dev/diff_sweep.py tests/t118_iface_own.qma --qlmc build/qlmc.exe` | tests/a64_iface_test.py:L55（列表/循环引用） | — | S | ⬜ |
| B025 | B-diff | `tests/t119_drop.qma`（317 行） | `python3 tools/dev/diff_sweep.py tests/t119_drop.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2146（case_selfcheck，仅 stage-0） 等 2 处 | — | M | ⬜ |
| B026 | B-diff | `tests/t12.qma`（118 行） | `python3 tools/dev/diff_sweep.py tests/t12.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1520（列表/循环引用） 等 2 处 | — | S | ⬜ |
| B027 | B-diff | `tests/t120_ffi.qma`（97 行） | `python3 tools/dev/diff_sweep.py tests/t120_ffi.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1653（stage-0 build） 等 2 处；平台标记：@ffi/extern+时钟/定时器 | PRE-B | S | ⬜ |
| B028 | B-diff | `tests/t121_syncmpmc.qma`（132 行） | `python3 tools/dev/diff_sweep.py tests/t121_syncmpmc.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2093（case_selfcheck，仅 stage-0）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B029 | B-diff | `tests/t123_derive_enum.qma`（131 行） | `python3 tools/dev/diff_sweep.py tests/t123_derive_enum.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2316（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B030 | B-diff | `tests/t124_macro.qma`（99 行） | `python3 tools/dev/diff_sweep.py tests/t124_macro.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2318（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B031 | B-diff | `tests/t125_refl_dyn.qma`（57 行） | `python3 tools/dev/diff_sweep.py tests/t125_refl_dyn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2320（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B032 | B-diff | `tests/t126_closure.qma`（118 行） | `python3 tools/dev/diff_sweep.py tests/t126_closure.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2144（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B033 | B-diff | `tests/t127_kv.qma`（102 行） | `python3 tools/dev/diff_sweep.py tests/t127_kv.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2391（case_selfcheck，仅 stage-0） 等 2 处；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B034 | B-diff | `tests/t13.qma`（114 行） | `python3 tools/dev/diff_sweep.py tests/t13.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B035 | B-diff | `tests/t131_log.qma`（198 行） | `python3 tools/dev/diff_sweep.py tests/t131_log.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2397（case_selfcheck，仅 stage-0）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B036 | B-diff | `tests/t132_timer.qma`（109 行） | `python3 tools/dev/diff_sweep.py tests/t132_timer.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2130（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B037 | B-diff | `tests/t13_spawn.qma`（56 行） | `python3 tools/dev/diff_sweep.py tests/t13_spawn.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1272（引用） 等 6 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B038 | B-diff | `tests/t140_net6.qma`（123 行） | `python3 tools/dev/diff_sweep.py tests/t140_net6.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B039 | B-diff | `tests/t143_parshard.qma`（116 行） | `python3 tools/dev/diff_sweep.py tests/t143_parshard.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2134（case_selfcheck，仅 stage-0）；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B040 | B-diff | `tests/t154_interp_vec.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t154_interp_vec.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B041 | B-diff | `tests/t157_interp_closure.qma`（47 行） | `python3 tools/dev/diff_sweep.py tests/t157_interp_closure.qma --qlmc build/qlmc.exe` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report） | — | S | ⬜ |
| B042 | B-diff | `tests/t159_roots.qma`（104 行） | `python3 tools/dev/diff_sweep.py tests/t159_roots.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2354（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B043 | B-diff | `tests/t15_chan.qma`（43 行） | `python3 tools/dev/diff_sweep.py tests/t15_chan.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2536（stage-0 case_output） 等 3 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B044 | B-diff | `tests/t160_p384.qma`（53 行） | `python3 tools/dev/diff_sweep.py tests/t160_p384.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2356（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B045 | B-diff | `tests/t163_recvbatch.qma`（59 行） | `python3 tools/dev/diff_sweep.py tests/t163_recvbatch.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1060（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B046 | B-diff | `tests/t164_sendall.qma`（65 行） | `python3 tools/dev/diff_sweep.py tests/t164_sendall.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1061（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B047 | B-diff | `tests/t165_recvtimeout.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t165_recvtimeout.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1062（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B048 | B-diff | `tests/t166_recvbulk.qma`（113 行） | `python3 tools/dev/diff_sweep.py tests/t166_recvbulk.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1063（case_selfcheck_to，仅 stage-0） 等 2 处；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B049 | B-diff | `tests/t168_httpc_bulk.qma`（212 行） | `python3 tools/dev/diff_sweep.py tests/t168_httpc_bulk.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2281（case_selfcheck_to，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | M | ⬜ |
| B050 | B-diff | `tests/t169_spin_wait.qma`（108 行） | `python3 tools/dev/diff_sweep.py tests/t169_spin_wait.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1068（case_selfcheck_to，仅 stage-0）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B051 | B-diff | `tests/t170_wg_park.qma`（115 行） | `python3 tools/dev/diff_sweep.py tests/t170_wg_park.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L1072（case_selfcheck_to，仅 stage-0）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B052 | B-diff | `tests/t171_syscall.qma`（55 行） | `python3 tools/dev/diff_sweep.py tests/t171_syscall.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L116（sh） 等 4 处；平台标记：syscall | PRE-B | S | ⬜ |
| B053 | B-diff | `tests/t172_park_linux.qma`（73 行） | `python3 tools/dev/diff_sweep.py tests/t172_park_linux.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_native_tests.sh:L128（sh）；平台标记：线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B054 | B-diff | `tests/t173_udp6.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t173_udp6.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2408（case_selfcheck_to，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B055 | B-diff | `tests/t174_peer_ip.qma`（177 行） | `python3 tools/dev/diff_sweep.py tests/t174_peer_ip.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2415（case_selfcheck_to，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B056 | B-diff | `tests/t175_rand_cs.qma`（32 行） | `python3 tools/dev/diff_sweep.py tests/t175_rand_cs.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2114（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B057 | B-diff | `tests/t175_static_words.qma`（70 行） | `python3 tools/dev/diff_sweep.py tests/t175_static_words.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2421（case_selfcheck_to，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B058 | B-diff | `tests/t17_result.qma`（61 行） | `python3 tools/dev/diff_sweep.py tests/t17_result.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2540（case_selfcheck，仅 stage-0） 等 3 处 | — | S | ⬜ |
| B059 | B-diff | `tests/t185_qlmc_winsock.qma`（82 行） | `python3 tools/dev/diff_sweep.py tests/t185_qlmc_winsock.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2462（case_selfcheck_to，仅 stage-0）；平台标记：@ffi/extern | PRE-B | S | ⬜ |
| B060 | B-diff | `tests/t186_qlmc_tcp.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t186_qlmc_tcp.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L524（引用）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B061 | B-diff | `tests/t187_qlmc_peer.qma`（35 行） | `python3 tools/dev/diff_sweep.py tests/t187_qlmc_peer.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B062 | B-diff | `tests/t188_qlmc_udp.qma`（31 行） | `python3 tools/dev/diff_sweep.py tests/t188_qlmc_udp.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B063 | B-diff | `tests/t189_qlmc_time.qma`（36 行） | `python3 tools/dev/diff_sweep.py tests/t189_qlmc_time.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2496（case_selfcheck_to，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B064 | B-diff | `tests/t191_qlmc_fileio.qma`（31 行） | `python3 tools/dev/diff_sweep.py tests/t191_qlmc_fileio.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2500（case_selfcheck_to，仅 stage-0）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B065 | B-diff | `tests/t192_qlmc_udp_send.qma`（39 行） | `python3 tools/dev/diff_sweep.py tests/t192_qlmc_udp_send.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B066 | B-diff | `tests/t193_qlmc_udp6_send.qma`（33 行） | `python3 tools/dev/diff_sweep.py tests/t193_qlmc_udp6_send.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B067 | B-diff | `tests/t198_qlmc_tcp_connect.qma`（106 行） | `python3 tools/dev/diff_sweep.py tests/t198_qlmc_tcp_connect.qma --qlmc build/qlmc.exe --timeout 60` | tests/tcp_connect_e2e_test.py:L20（引用）；平台标记：网络/socket | PRE-B | S | ⬜ |
| B068 | B-diff | `tests/t19_option.qma`（46 行） | `python3 tools/dev/diff_sweep.py tests/t19_option.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2541（case_selfcheck，仅 stage-0） 等 4 处 | — | S | ⬜ |
| B069 | B-diff | `tests/t200_ucore.qma`（530 行） | `python3 tools/dev/diff_sweep.py tests/t200_ucore.qma --qlmc build/qlmc.exe --timeout 60` | 无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）；平台标记：时钟/定时器 | PRE-B | M | ⬜ |
| B070 | B-diff | `tests/t20_result_generic.qma`（93 行） | `python3 tools/dev/diff_sweep.py tests/t20_result_generic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2542（case_selfcheck，仅 stage-0） 等 6 处 | — | S | ⬜ |
| B071 | B-diff | `tests/t22_map.qma`（165 行） | `python3 tools/dev/diff_sweep.py tests/t22_map.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2544（case_selfcheck，仅 stage-0） 等 8 处 | — | S | ⬜ |
| B072 | B-diff | `tests/t24_join_method.qma`（52 行） | `python3 tools/dev/diff_sweep.py tests/t24_join_method.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2546（case_selfcheck，仅 stage-0） 等 6 处；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B073 | B-diff | `tests/t25_chan_close.qma`（58 行） | `python3 tools/dev/diff_sweep.py tests/t25_chan_close.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2537（case_selfcheck，仅 stage-0） 等 6 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B074 | B-diff | `tests/t26_select.qma`（57 行） | `python3 tools/dev/diff_sweep.py tests/t26_select.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2538（case_selfcheck，仅 stage-0） 等 6 处；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B075 | B-diff | `tests/t30_io.qma`（28 行） | `python3 tools/dev/diff_sweep.py tests/t30_io.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2039（stage-0 build）；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B076 | B-diff | `tests/t47_gzip.qma`（56 行） | `python3 tools/dev/diff_sweep.py tests/t47_gzip.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2078（case_selfcheck，仅 stage-0） 等 2 处；平台标记：文件 I/O | PRE-B | S | ⬜ |
| B077 | B-diff | `tests/t50_simd.qma`（69 行） | `python3 tools/dev/diff_sweep.py tests/t50_simd.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2083（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B078 | B-diff | `tests/t51_rc.qma`（34 行） | `python3 tools/dev/diff_sweep.py tests/t51_rc.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2084（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B079 | B-diff | `tests/t52_iface.qma`（47 行） | `python3 tools/dev/diff_sweep.py tests/t52_iface.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2085（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B080 | B-diff | `tests/t54_iface_dyn.qma`（105 行） | `python3 tools/dev/diff_sweep.py tests/t54_iface_dyn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2087（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B081 | B-diff | `tests/t55_sync.qma`（120 行） | `python3 tools/dev/diff_sweep.py tests/t55_sync.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2091（case_selfcheck，仅 stage-0）；平台标记：线程/通道 | PRE-B | S | ⬜ |
| B082 | B-diff | `tests/t56_generic.qma`（82 行） | `python3 tools/dev/diff_sweep.py tests/t56_generic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2098（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B083 | B-diff | `tests/t58_stdmin.qma`（88 行） | `python3 tools/dev/diff_sweep.py tests/t58_stdmin.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2100（case_selfcheck，仅 stage-0）；平台标记：文件 I/O+时钟/定时器 | PRE-B | S | ⬜ |
| B084 | B-diff | `tests/t59_simdf64.qma`（59 行） | `python3 tools/dev/diff_sweep.py tests/t59_simdf64.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2101（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B085 | B-diff | `tests/t61_udp.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t61_udp.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2103（case_selfcheck，仅 stage-0） 等 2 处；平台标记：网络/socket+时钟/定时器 | PRE-B | S | ⬜ |
| B086 | B-diff | `tests/t64_math.qma`（85 行） | `python3 tools/dev/diff_sweep.py tests/t64_math.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2106（case_selfcheck，仅 stage-0） 等 3 处 | — | S | ⬜ |
| B087 | B-diff | `tests/t70_times.qma`（19 行） | `python3 tools/dev/diff_sweep.py tests/t70_times.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2119（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B088 | B-diff | `tests/t77_cli.qma`（24 行） | `python3 tools/dev/diff_sweep.py tests/t77_cli.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2021（stage-0 build） | — | S | ⬜ |
| B089 | B-diff | `tests/t81_generic_infer.qma`（120 行） | `python3 tools/dev/diff_sweep.py tests/t81_generic_infer.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2137（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B090 | B-diff | `tests/t82_vecmap.qma`（89 行） | `python3 tools/dev/diff_sweep.py tests/t82_vecmap.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2138（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B091 | B-diff | `tests/t83_resagg.qma`（106 行） | `python3 tools/dev/diff_sweep.py tests/t83_resagg.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2139（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B092 | B-diff | `tests/t84_structnest.qma`（79 行） | `python3 tools/dev/diff_sweep.py tests/t84_structnest.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2140（case_selfcheck，仅 stage-0）；平台标记：网络/socket+线程/通道 | PRE-B | S | ⬜ |
| B093 | B-diff | `tests/t86_mapstruct.qma`（84 行） | `python3 tools/dev/diff_sweep.py tests/t86_mapstruct.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2142（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B094 | B-diff | `tests/t9.qma`（45 行） | `python3 tools/dev/diff_sweep.py tests/t9.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L1519（引用） 等 5 处 | — | S | ⬜ |
| B095 | B-diff | `tests/t90_mathfn.qma`（176 行） | `python3 tools/dev/diff_sweep.py tests/t90_mathfn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2275（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B096 | B-diff | `tests/t91_defer.qma`（256 行） | `python3 tools/dev/diff_sweep.py tests/t91_defer.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2145（case_selfcheck，仅 stage-0） 等 2 处 | — | M | ⬜ |
| B097 | B-diff | `tests/t92_httpc.qma`（147 行） | `python3 tools/dev/diff_sweep.py tests/t92_httpc.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2277（case_selfcheck，仅 stage-0）；平台标记：网络/socket+线程/通道+时钟/定时器 | PRE-B | S | ⬜ |
| B098 | B-diff | `tests/t93_f64print.qma`（47 行） | `python3 tools/dev/diff_sweep.py tests/t93_f64print.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2276（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B099 | B-diff | `tests/t96_simddot.qma`（97 行） | `python3 tools/dev/diff_sweep.py tests/t96_simddot.qma --qlmc build/qlmc.exe --timeout 60` | tests/run_win_tests.py:L2285（case_selfcheck，仅 stage-0）；平台标记：时钟/定时器 | PRE-B | S | ⬜ |
| B100 | B-diff | `tests/t97_a64atomic.qma`（50 行） | `python3 tools/dev/diff_sweep.py tests/t97_a64atomic.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2095（case_selfcheck，仅 stage-0） 等 2 处 | — | S | ⬜ |
| B101 | B-diff | `tests/t98_constfn.qma`（117 行） | `python3 tools/dev/diff_sweep.py tests/t98_constfn.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2288（case_selfcheck，仅 stage-0） | — | S | ⬜ |
| B102 | B-diff | `tests/t99_generic_struct.qma`（103 行） | `python3 tools/dev/diff_sweep.py tests/t99_generic_struct.qma --qlmc build/qlmc.exe` | tests/run_win_tests.py:L2289（case_selfcheck，仅 stage-0） | — | S | ⬜ |

## 5. C-builtin（110 项：47 直接 + 63 前置）

判据：先建 `tests/builtin/<name>.qma`，五格（合法边界 / 错误输入 / 大值 / 负数 / 空输入）都要有断言，再跑 diff_sweep 两侧逐字节比。纯标量/字符串/内存类可直接做；网络/文件/线程/SIMD/epoll 类等 PRE-B。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| C001 | C-builtin | `_qlm_argc`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_argc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40947（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；无专用夹具 | — | S | ⬜ |
| C002 | C-builtin | `_qlm_argv_at`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_argv_at.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40954（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；无专用夹具 | — | S | ⬜ |
| C003 | C-builtin | `_qlm_die`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_die.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40973（_lower_builtin）；arity 表 L40682；无专用夹具 | — | S | ⬜ |
| C004 | C-builtin | `_qlm_interp_str`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/_qlm_interp_str.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40944（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；无专用夹具 | — | S | ⬜ |
| C005 | C-builtin | `aesenc`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/aesenc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42472（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C006 | C-builtin | `aesenclast`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/aesenclast.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42475（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C007 | C-builtin | `arg`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/arg.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40981（_lower_builtin）；arity 表 L40676；夹具 tests/selfhost/s67_thread_elf.qma | — | S | ⬜ |
| C008 | C-builtin | `args`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/args.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40976（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/selfhost/s52_rtelf.qma | — | S | ⬜ |
| C009 | C-builtin | `atomic_add`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/atomic_add.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41219（_lower_builtin）；arity 表 L40684；夹具 tests/a64_atomic.qma | — | S | ⬜ |
| C010 | C-builtin | `atomic_cas`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/atomic_cas.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41222（_lower_builtin）；arity 表 L40691；夹具 tests/a64_atomic.qma | — | S | ⬜ |
| C011 | C-builtin | `chr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/chr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41032（_lower_builtin）；arity 表 L40671；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C012 | C-builtin | `cores`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/cores.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41060（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/selfhost/s85_cores.qma | PRE-B | S | ⬜ |
| C013 | C-builtin | `cpu_aes`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/cpu_aes.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42508（_lower_simd_extra）；arity 表 L40666；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C014 | C-builtin | `cpu_pclmul`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/cpu_pclmul.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42511（_lower_simd_extra）；arity 表 L40667；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C015 | C-builtin | `cstr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/cstr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41029（_lower_builtin）；arity 表 L40671；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C016 | C-builtin | `cstr_read`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/cstr_read.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41098（_lower_builtin）；arity 表 L40687；夹具 tests/t120_ffi.qma | — | S | ⬜ |
| C017 | C-builtin | `epoll_create1`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_create1.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47325（_lower_epoll_elf）；arity 表 L40698；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C018 | C-builtin | `epoll_ctl`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_ctl.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47325（_lower_epoll_elf）；arity 表 L40703；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C019 | C-builtin | `epoll_ev_data`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_ev_data.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47326（_lower_epoll_elf）；arity 表 L40699；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C020 | C-builtin | `epoll_ev_events`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_ev_events.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47326（_lower_epoll_elf）；arity 表 L40699；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C021 | C-builtin | `epoll_wait`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/epoll_wait.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47325（_lower_epoll_elf）；arity 表 L40702；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C022 | C-builtin | `eprint`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/eprint.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40898（_lower_builtin）；arity 表 L40671；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C023 | C-builtin | `eventfd_new`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/eventfd_new.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47327（_lower_epoll_elf）；arity 表 L40699；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C024 | C-builtin | `eventfd_post`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/eventfd_post.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47327（_lower_epoll_elf）；arity 表 L40700；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C025 | C-builtin | `eventfd_read`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/eventfd_read.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47327（_lower_epoll_elf）；arity 表 L40701；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C026 | C-builtin | `file_exists`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/file_exists.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41075（_lower_builtin）；arity 表 L40671；夹具 tests/selfhost/s20_mem.qma | PRE-B | M | ⬜ |
| C027 | C-builtin | `file_size`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/file_size.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41162（_lower_builtin）；arity 表 L40671；夹具 tests/selfhost/s51_fs.qma | PRE-B | M | ⬜ |
| C028 | C-builtin | `fs_mkdir`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/fs_mkdir.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41157（_lower_builtin）；arity 表 L40671；夹具 tests/selfhost/s51_fs.qma | PRE-B | M | ⬜ |
| C029 | C-builtin | `fs_remove`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/fs_remove.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41157（_lower_builtin）；arity 表 L40672；夹具 tests/selfhost/s51_fs.qma | PRE-B | M | ⬜ |
| C030 | C-builtin | `heap_limit_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_limit_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41338（_lower_builtin）；arity 表 L40669；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C031 | C-builtin | `heap_reserved_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_reserved_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41341（_lower_builtin）；arity 表 L40669；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C032 | C-builtin | `heap_set_limit_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_set_limit_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41344（_lower_builtin）；arity 表 L40675；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C033 | C-builtin | `heap_used`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_used.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41332（_lower_builtin）；arity 表 L40669；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C034 | C-builtin | `heap_used_mb`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/heap_used_mb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41335（_lower_builtin）；arity 表 L40669；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C035 | C-builtin | `mem_alloc`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_alloc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40985（_lower_builtin）；arity 表 L40672；夹具 tests/selfhost/s106_heapcfg.qma | — | S | ⬜ |
| C036 | C-builtin | `mem_chr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_chr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41356（_lower_builtin）；arity 表 L40691；夹具 tests/t181_qlmc_lib.qma | — | S | ⬜ |
| C037 | C-builtin | `mem_cmp`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_cmp.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41025（_lower_builtin）；arity 表 L40691；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C038 | C-builtin | `mem_copy`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_copy.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41003（_lower_builtin）；arity 表 L40691；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C039 | C-builtin | `mem_diff`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_diff.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41348（_lower_builtin）；arity 表 L40691；夹具 tests/t182_qlmc_memdiff.qma | — | S | ⬜ |
| C040 | C-builtin | `mem_free`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_free.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40988（_lower_builtin）；arity 表 L40684；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C041 | C-builtin | `mem_load32`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load32.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41370（_lower_builtin）；arity 表 L40684；夹具 tests/a64_net_tcp.qma | — | S | ⬜ |
| C042 | C-builtin | `mem_load64`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load64.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40991（_lower_builtin）；arity 表 L40684；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C043 | C-builtin | `mem_load8`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load8.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40997（_lower_builtin）；arity 表 L40684；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C044 | C-builtin | `mem_load_acq`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_load_acq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41199（_lower_builtin）；arity 表 L40672；无专用夹具 | — | S | ⬜ |
| C045 | C-builtin | `mem_move`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_move.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41019（_lower_builtin）；arity 表 L40691；夹具 tests/selfhost/s49_memmove.qma | — | S | ⬜ |
| C046 | C-builtin | `mem_ptr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_ptr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41382（_lower_builtin）；arity 表 L40684；夹具 tests/selfhost/s49_memmove.qma | — | S | ⬜ |
| C047 | C-builtin | `mem_store64`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_store64.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40994（_lower_builtin）；arity 表 L40692；夹具 tests/selfhost/s105_arena_loop.qma | — | S | ⬜ |
| C048 | C-builtin | `mem_store8`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_store8.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41000（_lower_builtin）；arity 表 L40692；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C049 | C-builtin | `mem_store_rel`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_store_rel.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41202（_lower_builtin）；arity 表 L40685；夹具 tests/t122_syncport.qma | — | S | ⬜ |
| C050 | C-builtin | `mem_str`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_str.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41088（_lower_builtin）；arity 表 L40685；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C051 | C-builtin | `mem_xchg`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_xchg.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41352（_lower_builtin）；arity 表 L40685；夹具 tests/a64_bss_align.qma | — | S | ⬜ |
| C052 | C-builtin | `mem_zero`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/mem_zero.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41022（_lower_builtin）；arity 表 L40685；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C053 | C-builtin | `net_config`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/net_config.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41176（_lower_builtin）；arity 表 L40672；无专用夹具 | PRE-B | M | ⬜ |
| C054 | C-builtin | `now_ns`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/now_ns.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41078（_lower_builtin）；arity 表 L40666；夹具 tests/selfhost/s20_mem.qma | PRE-B | S | ⬜ |
| C055 | C-builtin | `pand`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pand.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42463（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C056 | C-builtin | `pclmulqdq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pclmulqdq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42478（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C057 | C-builtin | `por`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/por.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42466（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C058 | C-builtin | `pshufb`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pshufb.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42469（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C059 | C-builtin | `pslldq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/pslldq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42501（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C060 | C-builtin | `psllq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psllq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42498（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C061 | C-builtin | `psllw`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psllw.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42492（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C062 | C-builtin | `psrldq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psrldq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42504（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C063 | C-builtin | `psrlq`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psrlq.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42495（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C064 | C-builtin | `psrlw`（`_lower_simd_extra`） | `python3 tools/dev/diff_sweep.py tests/builtin/psrlw.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L42489（_lower_simd_extra）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t203_qlmc_aes.qma | PRE-B | L | ⬜ |
| C065 | C-builtin | `read_text`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/read_text.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41158（_lower_builtin）；arity 表 L40672；夹具 tests/selfhost/s100_read_text_fail.qma | PRE-B | M | ⬜ |
| C066 | C-builtin | `sleep_ms`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/sleep_ms.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41187（_lower_builtin）；arity 表 L40672；夹具 tests/selfhost/s52_rtelf.qma | PRE-B | S | ⬜ |
| C067 | C-builtin | `slice_of`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/slice_of.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40876（_lower_builtin）；arity 表 L40678；夹具 tests/bad/own_alias_write.qma | — | S | ⬜ |
| C068 | C-builtin | `spin_hint`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/spin_hint.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41210（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t169_spin_wait.qma | PRE-B | S | ⬜ |
| C069 | C-builtin | `static_word`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/static_word.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41392（_lower_builtin）；arity 表 L40673；夹具 tests/selfhost/s109_gen_oob.qma | — | S | ⬜ |
| C070 | C-builtin | `str_alloc`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_alloc.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41377（_lower_builtin）；arity 表 L40673；夹具 tests/gfx/gfx_x11_enc.qma | — | S | ⬜ |
| C071 | C-builtin | `str_from_bytes`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_from_bytes.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41405（_lower_builtin）；arity 表 L40673；夹具 tests/t164_sendall.qma | — | S | ⬜ |
| C072 | C-builtin | `str_from_mem`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_from_mem.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41362（_lower_builtin）；arity 表 L40685；无专用夹具 | — | S | ⬜ |
| C073 | C-builtin | `str_ptr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/str_ptr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41305（_lower_builtin）；arity 表 L40673；夹具 tests/selfhost/s108_tcp_loopback.qma | — | S | ⬜ |
| C074 | C-builtin | `substr`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/substr.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41035（_lower_builtin）；arity 表 L40692；夹具 tests/selfhost/s20_mem.qma | — | S | ⬜ |
| C075 | C-builtin | `syscall`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/syscall.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41014（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | S | ⬜ |
| C076 | C-builtin | `target_arch`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/target_arch.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41311（_lower_builtin）；arity 表 L40667；夹具 tests/t184_qlmc_strptr.qma | — | S | ⬜ |
| C077 | C-builtin | `target_os`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/target_os.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41326（_lower_builtin）；arity 表 L40667；夹具 tests/selfhost/s85_cores.qma | — | S | ⬜ |
| C078 | C-builtin | `tcp_accept`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_accept.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41118（_lower_builtin）；arity 表 L40673；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C079 | C-builtin | `tcp_close`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_close.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41114（_lower_builtin）；arity 表 L40673；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C080 | C-builtin | `tcp_connect`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_connect.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41230（_lower_builtin）；arity 表 L40685；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C081 | C-builtin | `tcp_listen`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_listen.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41110（_lower_builtin）；arity 表 L40674；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C082 | C-builtin | `tcp_listen6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_listen6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41290（_lower_builtin）；arity 表 L40674；无专用夹具 | PRE-B | M | ⬜ |
| C083 | C-builtin | `tcp_peer_raw`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_peer_raw.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41147（_lower_builtin）；arity 表 L40674；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C084 | C-builtin | `tcp_recv`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_recv.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41143（_lower_builtin）；arity 表 L40688；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C085 | C-builtin | `tcp_recv_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_recv_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41126（_lower_builtin）；arity 表 L40692；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C086 | C-builtin | `tcp_send`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_send.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41122（_lower_builtin）；arity 表 L40688；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C087 | C-builtin | `tcp_send_n`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_send_n.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41139（_lower_builtin）；arity 表 L40692；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C088 | C-builtin | `tcp_send_n_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/tcp_send_n_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41132（_lower_builtin）；arity 表 L40695；夹具 tests/selfhost/s108_tcp_loopback.qma | PRE-B | M | ⬜ |
| C089 | C-builtin | `thread_start`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/thread_start.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41242（_lower_builtin）；arity 表 L40688；夹具 tests/selfhost/s67_thread_elf.qma | PRE-B | S | ⬜ |
| C090 | C-builtin | `thread_yield`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/thread_yield.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41068（_lower_builtin）；arity 表 L40666；夹具 tests/selfhost/s52_rtelf.qma | PRE-B | S | ⬜ |
| C091 | C-builtin | `timerfd_new`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/timerfd_new.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47328（_lower_epoll_elf）；arity 表 L40699；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C092 | C-builtin | `timerfd_settime`（`_lower_epoll_elf`） | `python3 tools/dev/diff_sweep.py tests/builtin/timerfd_settime.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L47328（_lower_epoll_elf）；arity 表 L40702；夹具 tests/selfhost/s110_epoll_echo.qma | PRE-B | M | ⬜ |
| C093 | C-builtin | `to_f64`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/to_f64.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41043（_lower_builtin）；arity 表 L40674；无专用夹具 | — | S | ⬜ |
| C094 | C-builtin | `to_float`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/to_float.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41043（_lower_builtin）；arity 表 L40674；夹具 tests/selfhost/s21_f64.qma | — | S | ⬜ |
| C095 | C-builtin | `to_int`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/to_int.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41046（_lower_builtin）；arity 表 L40674；夹具 tests/selfhost/s103_f64_field_cmp.qma | — | S | ⬜ |
| C096 | C-builtin | `udp_bind`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_bind.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41294（_lower_builtin）；arity 表 L40688；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C097 | C-builtin | `udp_open`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_open.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41254（_lower_builtin）；arity 表 L40666；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C098 | C-builtin | `udp_open6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_open6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41260（_lower_builtin）；arity 表 L40666；夹具 tests/t173_udp6.qma | PRE-B | M | ⬜ |
| C099 | C-builtin | `udp_recvfrom`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41267（_lower_builtin）；arity 表 L40688；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C100 | C-builtin | `udp_recvfrom6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41275（_lower_builtin）；arity 表 L40688；无专用夹具 | PRE-B | M | ⬜ |
| C101 | C-builtin | `udp_recvfrom6_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom6_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41286（_lower_builtin）；arity 表 L40692；夹具 tests/t193_qlmc_udp6_send.qma | PRE-B | M | ⬜ |
| C102 | C-builtin | `udp_recvfrom_to`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_recvfrom_to.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41283（_lower_builtin）；arity 表 L40693；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C103 | C-builtin | `udp_sendto`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_sendto.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41247（_lower_builtin）；arity 表 L40695；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | M | ⬜ |
| C104 | C-builtin | `udp_sendto6`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/udp_sendto6.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41250（_lower_builtin）；arity 表 L40695；夹具 tests/t192_qlmc_udp_send.qma | PRE-B | M | ⬜ |
| C105 | C-builtin | `wall_ms`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/wall_ms.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41072（_lower_builtin）；arity 表 L40666；夹具 tests/selfhost/s107_udp_loopback.qma | PRE-B | S | ⬜ |
| C106 | C-builtin | `write_text`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/write_text.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L41157（_lower_builtin）；arity 表 L40689；夹具 tests/selfhost/s101_write_text_fail.qma | PRE-B | M | ⬜ |
| C107 | C-builtin | `xmm_load`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_load.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40910（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/auto_vec_copy.qma | PRE-B | L | ⬜ |
| C108 | C-builtin | `xmm_mov`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_mov.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40916（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C109 | C-builtin | `xmm_pxor`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_pxor.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40921（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/t202_qlmc_simd.qma | PRE-B | L | ⬜ |
| C110 | C-builtin | `xmm_store`（`_lower_builtin`） | `python3 tools/dev/diff_sweep.py tests/builtin/xmm_store.qma --qlmc build/qlmc.exe`（先建五格夹具） | bootstrap/qlmc/qlmc.qma:L40913（_lower_builtin）；豁免（规则见 check_builtin_arity.py）；夹具 tests/auto_vec_copy.qma | PRE-B | L | ⬜ |

## 6. D-gaps（8 项：7 直接 + 1 前置）

只保留 `07-gaps.md` 里仍然成立的缺陷；✅/已定档的 77 节、明确不修的 2 节、太大的 1 节全部移出（§9）。7.61 经逐行核对已全部收口，改判“已过时”；7.73 在 v5.59 逐条复核后同样改判“已过时”（三条风险分别由块 2-a 门禁、A64 死字节修复、注释标签修正收口）。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| D01 | D-gaps | `docs/07-gaps.md §7.25`：`tools/stage0/` 的 `eprint(<含 sret 聚合调用>)` 寄存器分配 | `printf 'fn main() {\n    let x =\n}\n' > build/bad_syntax.qma && python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_stage1.exe && build/qlmc_stage1.exe build build/bad_syntax.qma`（期望 rc=2，不是 139） | docs/07-gaps.md §7.25；v5.63.1 复核：stage-0 编出的 stage-1 对坏语法 rc=2（不是 139）；✅ 429907b7 | — | M | ✅ |
| D02 | D-gaps | `docs/07-gaps.md §7.50`：`now_ns` 缺陷 B：qlmc ELF 后端时钟/堆路径 | `python3 tools/dev/diff_sweep.py --dir tests/selfhost --only now_ns --only s91_now_ns_heap --qlmc build/qlmc.exe` | docs/07-gaps.md §7.50；v4.03 已修 / v5.13 复核；v5.63.1 diff_sweep now_ns + s91 四格 OK、0 DIFF（rc=0）；✅ 429907b7 | — | M | ✅ |
| D03 | D-gaps | `docs/07-gaps.md §7.52`：`args()` 返回类型：stage-0 `[]str` vs qlmc `vec[str]`；qlmc 缺 `arg(i)` | `python3 tools/dev/diff_sweep.py --dir tests --only args --qlmc build/qlmc.exe` | docs/07-gaps.md §7.52；v5.13 已修；v5.63.1 diff_sweep args 四格 2 OK / 0 DIFF（rc=0）；✅ 429907b7 | — | S | ✅ |
| D04 | D-gaps | `docs/07-gaps.md §7.60`：`to_int("-9223372036854775808")`：两侧都拒 INT64_MIN | `python3 tools/dev/diff_sweep.py --dir tests --only toint --qlmc build/qlmc.exe` | docs/07-gaps.md §7.60；v5.13 已定档；v5.63.1 diff_sweep toint 四格 OK、0 DIFF（rc=0）；✅ 429907b7 | — | S | ✅ |
| D05 | D-gaps | `docs/07-gaps.md §7.63`：顶层函数重复定义：两侧诊断不一致 | `printf 'fn f() {}\nfn f() {}\nfn main() {}\n' > build/dup.qma && build/qlmc.exe build build/dup.qma --target pe`（两侧同 rc/同诊断） | docs/07-gaps.md §7.63；v5.63.1 实测：两编译器同文 `函数重复定义 f`，rc 分别为 2 / 1（不是语义分叉）；429907b7 | — | S | ⛔ 判据过期（同诊断已成立；rc 口径是两套 CLI 约定：qlmc 2 / stage-0 1） |
| D06 | D-gaps | `docs/07-gaps.md §7.64`：vreg 编号位移触发的 f64 潜伏缺陷（当前只是被绕开） | `python3 tools/dev/diff_sweep.py tests/t148_f64_xmm.qma --qlmc build/qlmc.exe`（PRE-D 控制器移位编号后仍须 OK） | docs/07-gaps.md §7.64；v5.63.1 探针 tests/pit_u01_vreg_f64.qma 在 PE/ELF 都是 4/30/8；仍无最小复现（阻塞 PRE-D） | PRE-D | M | ⬜ |
| D07 | D-gaps | `docs/07-gaps.md §7.69`：空体函数 `fn f() {}` 被当作无体声明，直接调用发假 IAT 槽 | `printf 'fn f() {}\nfn main() {\n    f()\n}\n' > build/empty_body.qma && build/qlmc.exe irdump build/empty_body.qma main --target win`（期望：不再出现 `CALLIAT`，或编译期显式拒绝） | docs/07-gaps.md §7.69；v5.13 已修；v5.63.1 irdump 空体函数：CALLIAT=0、CALL=1（不再发假 IAT 槽）；✅ 429907b7 | — | M | ✅ |
| D08 | D-gaps | `docs/07-gaps.md §7.74`：qlmc 前端能力缺口剩余 11 行（聚合字段、`[]T`/`[N]T`/`chan[T]` 字段、接口动态分发、闭包、`?`、`option[T]`、多载荷 enum、`arena` 块、`@derive`+`macro`+`const fn`+泛型 struct；`float` 别名与 `len([N]T)` 已在 v5.59 收口，`map` 字段访问条目已过时） | 按行起最小探针、两编译器各编一次比 rc + stdout（逐条输出见 `docs/reports/DEFECTS2-REPORT.md` §5.3）；已收两行的判据是 `tests/qlmc_test.py` 的 CASES 差分：`tests/pit2_float_alias.qma` / `tests/pit2_len_array.qma` | docs/07-gaps.md §7.74；v5.63.1 逐行探针：11 行仍 qlmc rc=2 （逐行诊断见 DEFECT-LEDGER-V563.md §6.7）；float/len/map 字段 3 行已收 | — | L | ⬜ |

## 7. E-gate（16 项：8 直接 + 8 前置；已完成 15）

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| E01 | E-gate | `tools/dev/check_docs.py` | `python3 tools/dev/check_docs.py --self-test && python3 tools/dev/check_docs.py` | tools/dev/check_docs.py；`--self-test`；✅ f138a23 | — | S | ✅ |
| E02 | E-gate | `tools/dev/check_names.py` | `python3 tools/dev/check_names.py --self-test && python3 tools/dev/check_names.py` | tools/dev/check_names.py；`--self-test`；✅ 6c99223 | — | S | ✅ |
| E03 | E-gate | `tools/dev/check_origin.py` | `python3 tools/dev/check_origin.py --self-test && python3 tools/dev/check_origin.py` | tools/dev/check_origin.py；`--self-test`；✅ 3c8abfb | — | S | ✅ |
| E04 | E-gate | `tools/dev/check_cases.py` | `python3 tools/dev/check_cases.py --self-test && python3 tools/dev/check_cases.py` | tools/dev/check_cases.py；`--self-test`；✅ e6174c7 | — | S | ✅ |
| E05 | E-gate | `tools/dev/check_bad.py` | `python3 tools/dev/check_bad.py --self-test && python3 tools/dev/check_bad.py` | tools/dev/check_bad.py；`--self-test` 12 通过 / 0 失败 + 110 个负向用例实跑（0 个单侧分叉）；✅ 429907b7 | — | S | ✅ |
| E06 | E-gate | `tools/dev/check_static_words.py` | `python3 tools/dev/check_static_words.py --self-test && python3 tools/dev/check_static_words.py` | tools/dev/check_static_words.py；`--self-test` 27 通过 / 0 失败 + 实跑 std 66 槽与 qlmc 19 个 SW_* 一致；✅ 429907b7 | — | S | ✅ |
| E07 | E-gate | `tools/dev/check_status_doc.py` | `python3 tools/dev/check_status_doc.py --self-test && python3 tools/dev/check_status_doc.py` | tools/dev/check_status_doc.py；`--self-test`；✅ 574f425 | — | S | ✅ |
| E08 | E-gate | `tools/dev/check_type_annot.py` | `python3 tools/dev/check_type_annot.py --self-test && python3 tools/dev/check_type_annot.py` | tools/dev/check_type_annot.py；`--self-test` 12 通过 / 0 失败 + 实跑“会红 0 处”（约 103 s）；✅ 429907b7 | — | S | ✅ |
| E09 | E-gate | `tools/dev/qlmc_coverage.py` | `python3 tools/dev/qlmc_coverage.py`（需要 PRE-C 产物 / wine） | tools/dev/qlmc_coverage.py；v5.63.1 实跑 std/ 覆盖率 74/76，BASELINE 72→74（只许上调）；✅ 429907b7 | PRE-C | M | ✅ |
| E10 | E-gate | `tests/parallel_j4_gate.py` | `python3 tests/parallel_j4_gate.py --runs 60`（需要 PRE-C 产物 / wine） | tests/parallel_j4_gate.py；v5.63.1 实跑 60 次 -j4 全部 == -j1 参考、-j auto == -j1；✅ 429907b7 | PRE-C | M | ✅ |
| E11 | E-gate | `tests/elf_diff.py` | `python3 tests/elf_diff.py`（需要 PRE-C 产物 / wine） | tests/elf_diff.py；v5.63.1 实跑 323 通过 / 4 跳过 / 0 失败（327 用例）；✅ 429907b7 | PRE-C | M | ✅ |
| E12 | E-gate | `tests/lexdiff.py` | `python3 tests/lexdiff.py`（需要 PRE-C 产物 / wine） | tests/lexdiff.py；v5.63.1 实跑 604 通过 / 0 失败（611 源文件，7 SKIP）；✅ 429907b7 | PRE-C | M | ✅ |
| E13 | E-gate | `tests/parsediff.py` | `python3 tests/parsediff.py`（需要 PRE-C 产物 / wine） | tests/parsediff.py；v5.63.1 实跑 475 通过 / 0 失败（476 源文件）；✅ 429907b7 | PRE-C | M | ✅ |
| E14 | E-gate | `tests/irdiff.py` | `python3 tests/irdiff.py`（需要 PRE-C 产物 / wine） | tests/irdiff.py；v5.63.1 实跑 188 通过 / 0 失败 / 142 跳过（修掉 t184 折叠常量与 a64_fs_io 内核 ABI 两处判据假红）；✅ 429907b7 | PRE-C | M | ✅ |
| E15 | E-gate | `tests/emitdiff.py` | `python3 tests/emitdiff.py`（需要 PRE-C 产物 / wine） | tests/emitdiff.py；v5.63.1 实跑 10 通过 / 0 失败；✅ 429907b7 | PRE-C | M | ✅ |
| E16 | E-gate | `tests/bodydiff.py` | `python3 tests/bodydiff.py`（诊断项，非门禁） | tests/bodydiff.py；v5.63.1 补上 build/_qp.qex 的生成步骤（之前无脚本、FileNotFound）；实跑一致 7020 / 分叉 3887；DEFECT-LEDGER-V563.md §4.2 | PRE-C | M | ❌ 可执行但诊断红（非门禁；dump 分叉 3887，等 body parser Phase 2） |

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

验收：`--self-test` 51/51 通过；`--report` 报可执行真差分 134/339、零引用 14；`--strict` 在 205 个真实缺口上红；CI 用 `--strict --max-gap 205` 棘轮（只拦新增缺口）。

> **修复记录（check_cases v2 / v5.13，commit ce6129e）**：六步全部落地。
> `DIFF_GATES` 只剩 `tests/qlmc_test.py`（`elf_diff.py` 派生）；
> `run_win_tests.py` 的引用按函数体 AST 分 stage-0 / qlmc / both 轨；
> `judge()` 出“已引用但未差分”档；`--self-test` 51 条断言（含
> `case_selfcheck`-only 必须判红、精确路径 `t2` ≠ `t27_str`、注释/docstring
> 不算引用）；扫描覆盖 selfhost 114 + 根 231；`--report` 只报不红，
> `--strict` 在真实缺口上红，CI 用 `--strict --max-gap 205` 棘轮。
> 根目录新分布：已注册 31 / 已有夹具未注册 200（直接 147 + 需平台 53）/
> 无夹具 0；可执行真差分 134/339。P0 行已按 `backlog_status.py` 的规则转 ✅
> （META `done=6`），现状证据里带修复 commit。

| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |
|---|---|---|---|---|---|---|---|
| P0 | P0 | `tools/dev/check_cases.py` 的 `DIFF_GATES` / `judge()`；`tests/run_win_tests.py` 的 `case_selfcheck` | `python3 tools/dev/check_cases.py --self-test`（伪造档：仅被 `run_win_tests.py` 的 `case_selfcheck` 引用的夹具必须判“仅 stage-0”，不得计入差分档）`&& python3 tools/dev/check_cases.py --report`（真差分 134/339、零引用 14）`&& python3 tools/dev/check_cases.py --strict`（205 个真实缺口判红） | 修复前 `tools/dev/check_cases.py:L70` 把 `tests/run_win_tests.py` 列进 `DIFF_GATES`；但 `tests/run_win_tests.py:L200-210` 的 `case_selfcheck` 走 `build()` → `qlm_pe.transpile_win`（`tests/run_win_tests.py:L68`），只编 stage-0，从未调用 qlmc。**v5.13 已修（`ce6129e`）**：`DIFF_GATES` 只余 `tests/qlmc_test.py` + `tests/elf_diff.py`（派生），扫描覆盖 根 231 + selfhost 114 | — | S | ✅ |

## 9. 已删除项及原因（489 项）

旧表 800 项 = 保留 311 + 删除 489。删除不是静默的：按原因给出旧编号与数量，模板族逐族说明为什么无法验收。

| 原因 | 类别 | 旧编号 | 数量 | 判据/说明 |
|---|---|---|---:|---|
| 不可执行（模板） | F-doc | 395–466 | 72 | “第 N 片”没有定义：无切片脚本、无章节/行号边界、无验收命令；9 份文档 × 8 片是模板×序号。 |
| 不可执行（模板） | G-flow | 467–545 | 79 | 79 行正文逐字相同，只改序号；版本流程已在 `08-handoff.md` §5.1，无独立产出。 |
| 不可执行（模板） | H-audit | 546–800 | 255 | “第 N 批”没有定义；8 目标 × 32 批是循环生成，`std/kv` 缺第 32 批正好暴露了填充本质。 |
| 不可执行（不修） | D-gaps 7.68 | 373 | 1 | 07-gaps 明确“登记，不修”。 |
| 已过时（已注册） | B-diff | 86、87、89、90、91、92、93、94、96、97、98、99、100、140、174、206、207、208、209、211 | 20 | 已在 `tests/qlmc_test.py` 的 `CASES`，差分门禁已覆盖。 |
| 已过时（已修/已定档） | D-gaps | 77 节（明细见 §9.1，不压缩成假区间） | 59 | 07-gaps 该节标题已 ✅/已修（含 7.61 逐行核对后的 15 条）。 |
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

**D-gaps 已过时/不修/太大（80 节，含旧清单之后新增的 7.70）**：

| 节 | 行 | 处置 | 理由 |
|---|---:|---|---|
| 7.1 | 1133 | 已过时 | 07-gaps 历史记录（已修/已定档，无开放状态标记） |
| 7.2 | 1147 | 已过时 | 07-gaps 历史记录（已修/已定档，无开放状态标记） |
| 7.3 | 1157 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.4 | 1168 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.5 | 1225 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.6 | 1303 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.7 | 1378 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.8 | 1397 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.9 | 1442 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.10 | 1459 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.11 | 1488 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.12 | 1534 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.13 | 1562 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.14 | 1654 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.15 | 1702 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.16 | 1714 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.17 | 1728 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.18 | 1771 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.19 | 1848 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.21 | 1876 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.22 | 1901 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.23 | 1945 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.24 | 1960 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.26 | 2005 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.27 | 2034 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.28 | 2085 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.29 | 2157 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.30 | 2186 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.31 | 2218 | 太大 | 太大：`bench/speed` 三个独立瓶颈方向，需拆分后重入 |
| 7.32 | 2588 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.33 | 2712 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.34 | 2761 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.35 | 2791 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.36 | 2819 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.37 | 2899 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.38 | 2934 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.39 | 2964 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.40 | 3005 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.41 | 3022 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.42 | 3066 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.43 | 3115 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.44 | 3762 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.45 | 3890 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.46 | 3958 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.47 | 4132 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.48 | 4072 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.49 | 4118 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.51 | 4169 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.53 | 4293 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.54 | 4333 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.55 | 4555 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.56 | 4574 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.57 | 4587 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.58 | 4608 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.59 | 4653 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.61 | 4777 | 已过时 | 已过时：15 行分叉表全部已修或为平台差异（原审计误判“太大”） |
| 7.62 | 4838 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.65 | 5052 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.66 | 5200 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.67 | 5244 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.68 | 5309 | 不修 | 07-gaps 明确“登记，不修”，无可验收产出 |
| 7.70 | 5415 | 不修 | 07-gaps 明确“不修”：根因是类型推断本体，超出单项范围 |
| 7.71 | 5471 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.72 | 5503 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.73 | 5529 | 已过时 | 已收口：7.73.1 由块 2-a 帧槽门禁覆盖（12/12）；7.73.2 v5.59 起 A64 跳过整段 x86 运行库发射（hello 产物 5578→2581 B）；7.73.3 注释标签已改 v5.45 |
| 7.75 | 5616 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.76 | 5648 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.77 | 5666 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.78 | 5681 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.79 | 5713 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.80 | 5767 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.81 | 5831 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.82 | 5903 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.83 | 5953 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.84 | 6008 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.85 | 6059 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.86 | 6121 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.87 | 6189 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.88 | 6217 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |
| 7.89 | 6252 | 已过时 | 07-gaps 该节已 ✅/已修/已定档 |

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
