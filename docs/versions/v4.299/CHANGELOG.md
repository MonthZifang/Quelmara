# v4.299 — 独立审计：「统一核心」到底做完了没有

- 日期：2026-12-13
- 审计对象：worktree `/root/Quelmara/wt-v4299`，HEAD `ed4418c`（v4.294b），VERSION `4.294.0`
- 审计者：verifier（**独立于 v4.255–v4.294 的实现者**）
- 基线编译器：从 HEAD **冷编**（`QLM_NO_CACHE=1`）——
  `python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/impl/qlmc.exe`
  **307.65 s / 537 MB / MD5 `88f53717389aac7785d2751963643c91`**
- 原则：**只读仓库**。没有修改任何编译器源码（发现的 1 条可修缺陷给出补丁位置与验证方法，未落盘——见 §8.1）。
  审计工具与产物在 `build/impl/`（`probes/`、`diag/`、`cases_cover.log`、`diff_sweep_uncovered.log` 等），不进版本库。

---

## 0. 结论摘要（给赶时间的人）

1. **产品链路（PE/Windows）没有发现任何静默语义分叉。** 全量证据：
   - `tests/` 顶层 228 个夹具里 **146 个可差分**（两侧都能编、输出确定）：27 个已进 `CASES`（CI 全绿），**119 个本轮补扫 → PE 判据 119/119 OK，0 分叉**；
   - `CASES` 的 118 条夹具独立复跑，**stdout+rc 行为 0 分叉**（与 `qlmc_test` 264/0 自洽）；
   - 另有 3 个已知的"跨编译器不一致"全部有解释（`t40_mem` 分配器设计差异、`t192/t193` 打印 socket 句柄值，实现定义）。
2. **07-gaps 里还有 9 个 section 级「待修/部分」**，按性质分：
   - **真语义/实现分叉（需动代码或动文档决策）：4 条** —— §7.52 `args()` 返回类型、§7.62 `mem_free` 不复用、§4.12 `vec` 子切片、map 遍历顺序（后者在 §7.61 正文里，标题未单列）；
   - **能力缺口（qlmc 编不过、stage-0 能编）：2 条大件** —— §4.11 struct 嵌套 struct、§4.8 `chan`/`select`；
   - **平台差异（非编译器分叉）：2 条** —— §4.3 `read_text` 上限（PE/ELF，文档已更正）、§7.60 `INT64_MIN`（两侧行为一致）；
   - **已修/未复现：1 条** —— §7.50（`now_ns` 活跃区间），本轮复测未复现；
   - **整节过时：1 条** —— §7.61（表内 ①–⑭ 全部已标 ✅ 已修）。
3. **新发现 1 条真分叉（此前无登记）**：`str.to_int()` 失败时 **qlmc 的 PE 侧完全静默**（rc=1、stderr 空），stage-0 会打印
   `quelmara: str.to_int() invalid decimal input (fail-fast)`。4 个 `CASES` 夹具（`str2int` / `to_int_empty` / `to_int_overflow` / `to_int_trailing`）实测受影响。
4. **新发现 1 个门禁结构缺口**：所有差分门禁**只比 stdout+rc、不比 stderr** —— 上面这条 + `s52_rtelf` 的越界消息分叉
   （`index out of bounds` vs `vec index out of bounds`，5 条 CASES）一直在门禁里，但门禁看不见。
5. **文档 7 处会骗人**（详见 §9）：§7.61 整节过时、`08-handoff §7.6` 说"elf_diff 没接 CI"（实际已接）、
   `05-toolchain §6` CI 描述停在旧版（3 job → 实际 4 job）、`07-gaps §3` 的 qlmc 子集表严重过时、
   §4.11 的源码行号失效、06-status 里 `§7.20` 交叉引用失效、版本号跳号无说明。
6. **能力缺口的边界要诚实**：`tests/` 里 65 个夹具**只有 stage-0 能编**（qlmc 缺 interface/泛型展开/macro/derive/reflection/
   chan/select/rc/Option/Result/FixedArray/slice_of/f32/float 别名/`f64.to_str`/`atomic_fence`/`arg`/`udp_bind6` 等）。
   所以：如果"统一核心"指**产品链 PE 的语义一致性**，已基本完成；如果指**qlmc 能吃下 stage-0 的全部语言特性**，**还远**。

> **一句话**：PE 语义分叉 = 0；剩 4 条真分叉（含 1 条新发现的静默诊断分叉）+ 2 个能力缺口大件；
> 文档有 7 处需要修正；ELF 侧 11 条已知能力缺口全部有 KNOWN_RED/登记（第三阶段）。

---

## 1. 审计方法与证据清单

| 手段 | 命令 / 路径 | 覆盖 |
|---|---|---|
| 文档全量通读 | `07-gaps.md`（4475 行）、`06-status.md`、`08-handoff.md`、`05-toolchain.md`、`02-language.md` | 状态标记、过期断言、门禁声明 |
| 覆盖率门禁 | `python3 tools/dev/qlmc_coverage.py` | std 70 模块 |
| 覆盖缺口量化 | `python3 tools/dev/cases_cover.py --qlmc build/impl/qlmc.exe -j 4` | tests/ 顶层 228 个夹具 |
| 扩面四格差分 | `python3 tools/dev/diff_sweep.py --qlmc build/impl/qlmc.exe -j 4 <119 个未覆盖文件>` | 119×4 格 |
| 定向探针 | `build/impl/probes/probe_audit.py` | §4.8/§4.11/§4.12/§7.50/§7.52/§7.60/§7.62/float/map 顺序 |
| 诊断契约扫描 | `build/impl/diag/stderr_scan.py` | 118 条 CASES 的 stderr 逐字节 |
| 基线差分 | `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | CASES 全量 |
| 抽查已修项 | `map.get` 缺键 / `fs_mkdir` 失败路径 / `///` 注释 | 两侧对照 |

---

## 2. 已完成（带证据命令）

1. **`qlmc_coverage`：70/70 PASS**（v4.257 槽位回归修复有效）
   `python3 tools/dev/qlmc_coverage.py` → `qlmc 覆盖 std/: 70 / 70`、`PASS：覆盖率 70 达到基线`（320.60 s / 531 MB）。
   `PLATFORM_SPECIFIC` 排除表自检通过：`std/park_linux.qma` 用 stage-0 `--lib` 复核确实编不过 win 目标，排除仍合理。
2. **`tests/` 顶层覆盖缺口从"定性"变成"定量"，且 PE 侧零分叉**
   `cases_cover.py`：228 个文件 → 146 可差分 / 3 跨编译器不一致 / 65 子集边界 / 6 超时 / 8 输出不确定；已覆盖 27，**未覆盖 119**。
   对 119 个未覆盖文件跑四格差分：**PE 判据 119/119 OK、DIFF 0**；ELF 104 OK / 10 DIFF / 5 SKIP（10 条全是 qlmc 无 ELF 网络能力，见 §4）。
3. **已修条目抽查（两侧一致）**
   - `map.get(缺键)`（v4.259）：两侧均 `rc=1` + `quelmara: map key not found (fail-fast)`；
   - `fs_mkdir` 失败路径（v4.257）：父目录不存在 / 空路径 → 两侧都 `-1 / -1`；
   - `///` 文档注释（v1.92）：一侧编过另一侧也编过（qlmc 视为注释）；
   - `s52_rtelf` 的 `args()` / `sleep_ms` / `read_text` ELF 路径（v4.235/v4.252）：行为一致（仅 stderr 措辞差，见 §6）。
4. **诊断契约扫描**：118 条 CASES → **113 SAME / 5 STDERR-DIFF / 0 BEHAVIOR-DIFF**。stdout+rc 侧与 `qlmc_test` 全绿自洽；
   5 条 STDERR-DIFF 是**门禁盲区**（§6/§8.2），不是新出现的 stdout 分叉。
5. **版本目录完整性**：`docs/versions/` 共 275 个 v4.x 目录，**每个都有 CHANGELOG**；`VERSION`/`qlm_cli.py`/最新目录同源（`check_docs` PASS）。
   （跳号问题见 §9.7。）
6. **CI 接线抽查**：`elf_diff` 已在 CI（`elfdiff` job）；`qlmc_coverage` / `bootstrap --strict` 经 `run_win_tests.py`
   的 `case_qlmc_coverage()` / `test_qlmc()` 嵌套接线；`parallel_j4_gate --runs 60` 在 windows job **阻断**。详见 §7。
7. **`qlmc_test` 独立复跑：PASS=264 FAIL=0**（`--qlmc build/impl/qlmc.exe`，116.82 s）。
   **注意一次本地假红**：首跑出过 `[FAIL] s32_thread: rc -11 vs 0`（stdout 完全相同，wine 进程本身被 SIGSEGV）。
   手工重跑该夹具 4/4 绿、全量重跑 264/0 → **wine 并发负载下的偶发崩溃，不是编译器分叉**（见 §7 偶发红第 3 条）。

---

## 3. `07-gaps` 全量复核（9 个 section 级待修）

> 标记统计：✅ 244 处 ｜ 🟡 10 处（含 legend 与 2 个表格行）｜ 🟠 2 处 ｜ 🚧 1 处 ｜ ❌ 75 处（全是平台后端/未做能力）。
> Section 级"待修/部分/未实现"共 **9** 个：§4.3、§4.8、§4.11、§4.12、§7.50、§7.52、§7.60、§7.61、§7.62。

| 条目 | 当前实测（本轮） | 判定 | 建议 |
|---|---|---|---|
| **§4.11 struct 嵌套 struct** | stage-0 编过并跑出 `1/2/3`；qlmc `rc=2`：`本版 struct 字段不支持聚合类型`。另有 3 个现有 tests 文件受此影响（`t9/t11/t116_ownview`） | **能力缺口（真）**，需递归布局（`_ty_size`/字段偏移/嵌套初始化/字段链） | 单独立项，不宜塞小版本 |
| **§4.8 chan/select** | qlmc 完全缺失（`t15/t25/t26` 编不过） | **能力缺口（真）** | 单独立项 |
| **§4.12 vec 子切片** | stage-0 拒绝（`子切片 a[lo..hi] 只支持 str、切片与定长数组`）；qlmc 编过并运行（零拷贝视图，写视图会改原 vec） | **真语义分叉**（qlmc 单方面放宽，文档未承诺） | 先改 `02-language §6.3` 明确是否属于语言，再统一；全库无使用，风险低 |
| **§7.52 args() 返回类型** | 源码确认：qlmc 的 `ARGS_PRELUDE` 与 `ARGS_PRELUDE_ELF` 都返回 `vec[str]`；stage-0 `lower_args` 返回 `[]str`（docstring 明写）。越界时 stdout/rc 相同、**stderr 不同**（`s52_rtelf` 实测 `index out of bounds` vs `vec index out of bounds`） | **真分叉（诊断级; `push` 能力也不同）** | 按 §7.52 补充的做法把 qlmc 改成 slice（3 处改动），见 §8.3 |
| **§7.62 mem_free 不复用** | `diff_sweep --dir tests --only t40_mem`：PE/ELF 四格 DIFF；qlmc `rc=1`（`free list reuse` 断言失败），stage-0 `rc=0 / ok t40_mem`。自写探针：`b == a` 两侧 `false` vs `true` | **真实现差异**（bump vs free-list；被夹具固化成行为差异） | 决策：a) 文档写死"mem_free 不保证复用"并把 t40_mem 移出候选；b) 立项做空闲链（风险高：改所有分配 + 必须重跑自举/基准）。见 §8.6 |
| **§4.3 read_text 上限** | PE 无上限 / ELF 4 MiB 静默截断；**两个编译器在同一平台上口径一致**；`02-language §7.4` 已按 v4.261 更正 | **平台差异，非编译器分叉** | 保留为平台风险登记；🟡 可降级为"平台边界" |
| **§7.60 INT64_MIN** | 两侧都 `rc=1` 拒绝（行为一致）。差异只在 stderr：stage-0 有消息、qlmc 静默（= §8.1 的缺陷） | **非分叉（同口径遗留）** | 从"分叉清单"移出，改记为语言层遗留；修 §8.1 后 stderr 也一致 |
| **§7.50 now_ns 活跃区间（B）** | 复测 1000 轮 + 循环内双赋值 + 3 次 `now_ns`：qlmc ELF `860/13/14 ns`，stage-0 native `9415/690/657 ns`——**全部单调为正、量级合理**；差值来自时钟源（qlmc ELF 用 rdtsc 校准，stage-0 走 syscall） | **未复现**（v3.97 登记的 B 缺陷可能已被后续 allocator 修复） | 用文档里的 `bg.qma` 原形再验一次；若确已修 → 标 ✅ 并归档 |
| **§7.61 其余分叉清单** | 表内 ①–⑭ **全部已标 ✅ 已修（v4.257–v4.270）**；⑮ 明写"平台差异"；"另有若干"5 条 = 3 条平台差异 + map 顺序待决策 + qlmc 无 ELF 网络（第三阶段） | **整节过时（标题仍 🟡 待修）** | 改成「✅ 已收（v4.257–v4.270）」，⑮ 归平台差异，见 §9.1 |
| **§7.61 遗留：map 遍历顺序** | 探针实测 stdout 分叉：stage-0 `delta/beta/gamma/alpha/epsilon`（hash 序）vs qlmc `alpha/beta/...`（插入序）。文档说"未定义"，但**差分门禁按 stdout 逐字节** —— 任何打印键的夹具都会分叉 | **真语义分叉（未定义顺序被实现固化）** | 二选一：统一哈希（成本高）或文档写死"顺序未定义、禁止依赖"并加门禁纪律。见 §8.5 |
| **§7.31 / §5 性能 backlog** | 不是分叉 | 非审计范围 | 保留 |

**表格行级 🟡**：第 17 行"struct 内嵌套聚合"= §4.11 的重复（保留一处即可）；第 85 行 AArch64 = 第三阶段平台能力。
**其它**：§4.1 C99 后端、`❌` 的 macOS/wasm/Android 行都不是「统一核心」分叉，是后端能力规划。

---

## 4. `cases_cover.py` 输出：覆盖缺口 119 条与分布

| 分类 | v4.284 首测 | 本轮实测 |
|---|---|---|
| 文件总数 | 228 | 228 |
| 可差分（两侧可编 + 输出确定 + 跨编译器一致） | 141 | **146** |
| ⚠ 跨编译器不一致 | 10 | **3**（全部已解释） |
| 子集边界（至少一侧编不过） | 65 | **65** |
| 超时/常驻（服务/交互） | 4 | **6** |
| 输出不确定（计时/随机） | 8 | **8** |
| 已登记进差分门禁 | 26 | **27** |
| **未覆盖的可差分文件** | 115 | **119** |

**3 条"跨编译器不一致"的定性（全部不是新缺陷）**：
- `t40_mem` / `t41_mem_lib`：qlmc bump 分配器不回收（§7.62 设计差异）；
- `t192_qlmc_udp_send` / `t193_qlmc_udp6_send`：stdout 里打印 **socket 句柄值**（`opened=48` vs `opened=...`，实现定义；v4.294 已明确"不修夹具"）。

**119 条未覆盖的分布（按夹具编号聚类，完整清单见 `build/impl/uncovered_files.txt`；合计 = 119）**：

| 分布 | 条数 | 代表 | 建议 |
|---|---|---|---|
| `t1–t14` 基础语义 | 10 | t1/t2/t3/t5/t6/t7/t8/t10/t13_spawn/t14 | **值得扫**（纯计算，PE 全 OK） |
| `t27–t38` 字符串/IO/位运算/vec/iter | 10 | t27_str、t28_toint、t30_io、t31_logic、t32_bits、t33_subslice、t34_vec、t35_iter、t37_vecagg、t38_callr | **值得扫**（t30_io 走文件，CI 可跑） |
| `t41–t48` 内存/crypto/URL/gzip | 6 | t41_mem_lib、t42_crypto、t43_sha256、t45_url、t47_gzip、t48_aes | **值得扫**（纯计算） |
| `t53–t80` 语言特性/容器/协议/哈希 | 20 | t53_regress、t55_sync、t57_vecnest、t61_udp、t63_inflate、t65–t80 | 大部分值得扫；`t61_udp` 网络 |
| `t91–t100` defer/httpc/regex | 6 | t91_defer、t92_httpc、t95_hash512、t97_blake2b、t99_regex、t100_interp | 值得扫（t92 网络） |
| `t101–t120` interp/web/csv/path/uuid | 10 | t106–t115 | 大部分纯计算，值得扫 |
| `t121–t150` sync/par/net/优化器探针 | 15 | t121、t122、t127、t128、t132、t140、t141–t150 | 纯计算值得扫；网络/文件/timer 标平台 |
| `t151–t170` 解释器/网络 | 15 | t151–t156、t158–t161、t163/164/166/168/169/170 | 解释器类值得扫；网络标平台 |
| `t176–t200` qlmc 内建/工具链 | 15 | t176–t200（含 t180_qlmc_builtins 等） | PE 全 OK；部分依赖 winsock/时间/args |
| 杂项（bounds/dbg/s_\*/win_\* 等非编号夹具） | 12 | array_bounds、map_bounds、str_bounds、dbg、dbg2、divmod、kv_fixture、s_lcg_branch_sound、s_tail_ret0、win_assert、win_utf8、net_connect_linux | 负例/失败路径值得扫；win_* 按平台标注 |

**判定**：119 条里 **PE 侧 119/119 零分叉**（见 §5 扩面结果）——**批量注册进 `CASES` 的成本几乎为零、收益是把"结构性盲区"一次收紧**。
按环境依赖分类：
- **纯计算/语言类 ≈ 100 条**：可直接注册（PE 零分叉，风险仅剩 ELF 侧网络不支持的子效应）；
- **网络/服务端 ≈ 13 条**（`t61_udp`、`t69_tls_client`、`t92_httpc`、`t140_net6`、`t163/164/166/168`、`t176_slot0_share`、`t177_ws_sse`、`t185_qlmc_winsock`、`t198_qlmc_tcp_connect`、`net_connect_linux`）：PE 侧可扫，ELF 侧属已知能力缺口（`KNOWN_RED` 或按平台 SKIP）；
- **文件/IO ≈ 4 条**（`t30_io`、`t127_kv`、`t191_qlmc_fileio`、`kv_fixture`）：CI 可跑，但要求 cwd 可写（`run_win_tests`/`qlmc_test` 都在仓库根跑，OK）；
- **win_\* 2 条**：PE 专属，按平台标注即可。
真正不该进差分集合的：`6 超时/常驻`（服务端）、`8 输出不确定`（计时/随机/地址）、`65 子集边界`（qlmc 能力缺口，等语言特性补齐）。
建议把 `cases_cover.py --max-gap N` 接进 CI 做棘轮（当前未接，见 §7）。

---

## 5. 扩面四格差分（119 个未覆盖文件 × 4 格 = 476 格）

- 耗时 190.66 s。**PE 判据（qlmc == stage-0）：OK 119 ｜ DIFF 0 ｜ SKIP 0**。
- ELF 判据：OK 104 ｜ DIFF 10 ｜ SKIP 5。
- **10 条 ELF DIFF 全部是同一个已知能力缺口**：qlmc 的 ELF 后端没有网络，编译期撞 IAT 门禁
  （槽 19 `WSAStartup` / 24 `send` / 28 `sendto`）：`t61_udp`、`t92_httpc`、`t163_recvbatch`、`t164_sendall`、
  `t166_recvbulk`、`t168_httpc_bulk`、`t176_slot0_share`、`t177_ws_sse`、`t198_qlmc_tcp_connect`、`net_connect_linux`。
  与 `elf_diff.py` 的 `KNOWN_RED`（`sendtimeout` / `tcp_connect_fail`）同根，属第三阶段"Linux 网络运行时"。
- 5 条 ELF SKIP：`kv_fixture`、`t127_kv`（std/fs @ffi）、`t140_net6`、`t170_wg_park`（Win 原语）、`t185_qlmc_winsock` —— 平台边界，两侧都编不出。
- 横向信息（stage-0 自己 PE/ELF 不同，不计判据）：`t108_staticserve`、`t168_httpc_bulk`、`t92_httpc` —— 平台语义差异。

---

## 6. 定向探针结果（`build/impl/probes/probe_audit.py`）

| 探针 | stage-0 | qlmc | 判定 |
|---|---|---|---|
| `struct_nested`（§4.11） | 编过，输出 1/2/3 | **编译拒绝**（struct 字段不支持聚合） | 能力分叉 |
| `vec_subslice`（§4.12） | **编译拒绝** | 编过并运行（`s[0]` 写影响原 vec） | 语义分叉 |
| `args_oob`（§7.52） | rc=1，stdout `0`，stderr `index out of bounds` | rc=1，stdout `0`，stderr `vec index out of bounds` | 诊断分叉（`s52_rtelf` 同样） |
| `to_int` 非法输入 / `INT64_MIN`（§7.60+新） | rc=1 + stderr 消息 | **rc=1 + stderr 空** | **新：诊断分叉（PE 静默）** |
| `mem_free_reuse`（§7.62） | `true / 0` | `false / 0` | 实现差异 |
| `map_order`（§7.61 遗留） | `delta,beta,gamma,alpha,epsilon` | `alpha,beta,gamma,delta,epsilon` | 语义分叉（顺序未定义） |
| `now_ns_complex`（§7.50） | `9415/690/657 ns` | `860/13/14 ns` | **未复现** B 缺陷（时钟源不同） |
| `float` 类型别名 | 编过（`float` 合法） | **`未知类型 float`** | 文档承诺 vs 实现缺口 |
| `f32` 类型 | 编过 | **`未知类型 f32`** | 能力缺口（qlmc 子集不含 f32） |
| `///` 文档注释 | 编过 | 编过 | 一致 |
| `map.get` 缺键 | rc=1 + 同名诊断 | same | v4.259 已修 ✅ |
| `fs_mkdir` 失败 | `-1/-1` | `-1/-1` | v4.257 已修 ✅ |

---

## 7. 门禁盘点：CI 实际 vs 文档声明 vs 本地

**CI 实际（本轮逐文件核对 `.github/workflows/*.yml`）**：`ci.yml` **4 个 job**（linux / **elfdiff** / windows / perf）+ `bench.yml` 2 个 job（windows / posix matrix）。
关键接线：`elfdiff` job 跑 `tests/elf_diff.py --allow-known-red`（v4.271 起，KNOWN_RED 棘轮：已知红通过会报 `[FIXED]`）；
windows job 跑 `run_win_tests.py`（内部嵌套 `qlmc_test` + `bootstrap --strict` + `qlmc_coverage`）与 **阻断**的 `parallel_j4_gate --runs 60`；
linux job 跑六道文本门禁（含 `check_cases`/`check_builtin_arity`/`check_op_names`）+ 对拍四件套 + C/ELF/A64 回归 + RT 单测。

| 问题 | 结论 |
|---|---|
| **"文档说有但实际没接"** | 仅 **1 处**：`08-handoff §7.6` 说 `elf_diff.py` 没有调用点、ELF 差分在 CI 缺席 —— **已过时**（v4.271 起专职 `elfdiff` job）。其余声明都真实接线。 |
| **实际没接、但文档有意图的** | `cases_cover.py`（有 `--max-gap` 设计但未进 CI，建议接棘轮）；`diff_sweep.py` 是手动工具（无 CI 承诺）；`check_bad.py` 文档明说"手动"。 |
| **接在主 job 里但会偶发红** | 已文档化两条：`debugger_test` 的"[3] 调试不改变行为"（§5.4，重跑即可）；Windows 上 `sse_e2e_test` 偶发 `WinError 10054`（§5.4，`gh run rerun --failed`）。`parallel_j4_gate` 的 P0 已于 v4.291 修复且恢复阻断（`06-status §0` 口径正确，无需改）。**本轮新观察到第 3 条（本地 Linux/wine 专属）**：并发跑 wine 时线程类夹具偶发 `rc=-11`（wine 进程被 SIGSEGV；本轮 `s32_thread` 命中 1 次，stdout 完全相同，重跑 4/4 + 全量重跑绿）。CI 在 Windows 原生跑，不受影响；建议在 `08-handoff §5.4` 补一句"本地 wine 并发下 rc=-11 先重跑再判定"。 |
| **结构缺口** | 所有差分门禁（`qlmc_test`/`diff_sweep`/`elf_diff`）都**不比 stderr** → 5 条 CASES 的诊断分叉被隐藏（§6/§8.2）。`diff_sweep` 注释里明确"不比 stderr（wine 噪声）"——需要单独的诊断契约扫描（本轮已写 `stderr_scan.py` 可复用）。 |

---

## 8. 剩余未做（按优先级）

### P0 —— 真分叉/门禁漏洞（每项 1 版内可做）

**8.1 `str.to_int()` 失败诊断在 qlmc PE 侧静默（新发现）**
- 位置：`bootstrap/qlmc/qlmc.qma` `_gen_str_to_int()` 的 `lfail` 标签块。
- 现状：`if ctx.target == 1 { ... RT_EPRINT + exit_group(1) ... }`（ELF 有消息）；**PE 分支只 `mov ecx,1; call [I_EXIT]`，没有消息**。
- 证据：`build/impl/diag/stderr_scan.log` —— 4 条 CASES（`str2int`/`to_int_empty`/`to_int_overflow`/`to_int_trailing`）
  stage-0 stderr = `quelmara: str.to_int() invalid decimal input (fail-fast)`，qlmc = 空。
- 建议修法：照 ELF 分支在 PE 分支补 `lea rcx,[rip+SID_STR2INT_FAIL]` + `call RT_EPRINT` 再 `ExitProcess(1)`（`RT_EPRINT` 的 PE 实现已被越界 fail 使用，可直接复用）。
- 验证：修后 `stderr_scan.py` 应从 5 条 STDERR-DIFF 降到 1 条（只剩 `rt_elf` 的 §7.52 问题）；再跑 `qlmc_test` + `bootstrap --strict`。

**8.2 差分门禁补 stderr 判据**
- 现状：`qlmc_test` 只比 stdout+rc（文档就是"逐字节比 stdout"）；`diff_sweep` 明确不比 stderr。
- 后果：8.1 与新发现的诊断分叉无法被任何门禁拦住。
- 建议：给"预期失败"的用例加 stderr 断言（或把 `stderr_scan.py` 收编成独立门禁，接 CI）。**代价极低、收益直接。**

**8.3 §7.52 `args()` 统一成 slice**
- qlmc 三处：`ARGS_PRELUDE`（PE）、`ARGS_PRELUDE_ELF`、`_lower_builtin` 的 `args` 分支返回类型；
  `vec[str] → []str` + `return out[0..len(out)]` + `TY_SLICE + TY_STR`。修完 `s52_rtelf` 的 stderr 分叉一并消失。
- 注意：slice 不可 `push` —— 与 stage-0 口径一致；全库没有对 `args()` 返值 push 的夹具（v4.253 已核）。

### P1 —— 需要"定契约"的决策（工作量小，但要先决定方向）

**8.4 §4.12 `vec` 子切片**：先改 `02-language §6.3` 明确 `vec` 子切片是否属于语言（推荐**收紧 qlmc**，因为文档没承诺且全库零使用）。
**8.5 map 遍历顺序**：文档口头"未定义"但差分门禁依赖 stdout 逐字节。推荐：在 `02-language` 写死"顺序未定义、禁止依赖"，
并加纪律（新夹具不打印键顺序）；若要统一哈希则属大改。当前 CASES 里没有打印键的夹具，所以还没炸。
**8.6 §7.62 `mem_free`**：推荐**先定契约**（"不保证复用"），把 `t40_mem` 从 cases_cover 候选里显式排除；
不建议这轮碰分配器（会改所有分配路径，必须重跑自举+基准）。

### P2 —— 能力缺口（第三阶段/大件）

**8.7 §4.11 struct 嵌套 struct**（递归布局，4 处改动，单独立项）。
**8.8 §4.8 chan/select + 其余 S2/S3 特性**：65 个测试文件只有 stage-0 能编。建议**先重写 `07-gaps §3` 的 qlmc 子集表**
（当前 v2.38 快照已严重过时/自相矛盾，见 §9.4），把它变成"诚实的 qlmc 能力清单"，再按需求排期。
**8.9 ELF 侧已知能力缺口**：qlmc 无 ELF 网络（10 个夹具 + `elf_diff` 2 条 KNOWN_RED）、f64 字面量残余（`s22_f64print`，
`KNOWN_RED`）——第三阶段，保持 KNOWN_RED 棘轮即可。
**8.10 批量注册 119 个未覆盖夹具**：PE 侧零分叉，建议一次性注册（ELF 网络 10 条按 KNOWN_RED/SKIP 标注）；
再给 `cases_cover.py --max-gap` 接 CI 棘轮，把未覆盖数钉住不再扩大。

---

## 9. 文档需修正清单（逐条：文件/位置/现状/建议）

1. **`07-gaps.md §7.61`（第 4409 行起）**：标题"🟡 待修（v4.256 登记）：其余分叉清单"，但表内 ①–⑭ **全部已标 ✅ 已修**、
   ⑮ 明写"平台差异"。→ 改成「✅ 已收（v4.257–v4.270）」，正文只留 ⑮ 与"不应单方面修"的 5 条（其中 3 条平台、1 条 map 顺序待决策、1 条第三阶段）。
2. **`08-handoff.md §7.6`（第 368 行）**："`tests/elf_diff.py` 没有任何调用点 —— ELF 运行时差分在 CI 里是缺席的" —— **与事实相反**：
   `ci.yml` 已有专职 `elfdiff` job 跑 `python tests/elf_diff.py --allow-known-red`（v4.271 起，v4.294b 刚更新 KNOWN_RED）。
   → 改成"已接 CI（elfdiff job）；本地跑不加 `--allow-known-red` 会看到 3 条已知红"。
3. **`05-toolchain.md §6`（第 1633/1645 行）**："三个 job" → **实际 4 个**（linux / elfdiff / windows / perf）；
   步骤清单缺 v4.256+ 新增的 `check_cases`/`check_builtin_arity`/`check_op_names`、`parallel_j4_gate`、`elf_diff`、qpm、RT 单测、DNS 互操作等；
   "超时 30 分钟" → 实际 per-job：linux 30 / elfdiff 40 / windows 30 / perf 20。→ 整节重写（或改成"见 ci.yml，本节只列不变原则"）。
4. **`07-gaps.md §3` "stage-1 编译器"行**：**严重过时且自相矛盾** —— 同一行里既写"f64 数值部分已支持"，"仍缺"里又列 f64；
   "仍缺：泛型、嵌套聚合、聚合容器元素、print(f64)" 等大部分已在 v2.42/v3.71/v3.73/v4.x 修掉；数字（467968 B / 24 组 / 23 组）也早过时。
   → 重写成**当前 qlmc 子集的诚实清单**（把 65 个子集边界夹具按特性归类），数字只留"见 06-status"。
5. **`07-gaps.md §4.11`（第 17/485 行）**：源码行号 `qlmc.qma:3878` 已失效（当前 `_fail` 在 **4530** 行）；
   该条用 `🟠` 但文件头 legend 只有 ✅/🟡/🚧/❌。→ 更新行号、legend 补 🟠（或统一成 🚧）。
6. **`06-status.md`（第 9268 行，v4.284 段）**：引用"`§7.20` 已登记"，但 `07-gaps` 里**没有 §7.20**，该设计差异实际登记在 **§7.62**。→ 改交叉引用。
7. **版本号跳号**：v4.255–v4.294 编号跨度 40，实际目录 **34**；缺 `v4.268/v4.275/v4.276/v4.277/v4.283/v4.288`
   （更早还有 75/94/95/… 等历史跳号）。其中 `v4.283→v4.285`、`v4.288→v4.290` 有"让位"说明（写在对应 CHANGELOG 首部）；
   **v4.275/276/277 有 git 提交（`2649738`/`4b30e81`/`71f3518`）但没有版本目录**，`v4.268` 无任何引用。→ 在 `docs/versions/README` 或 `06-status` 加一段"跳号说明"。
8. **`02-language.md`（第 554 行）**：派生字段表写"`f64`（`float` 同义）"——stage-0 接受 `float`，**qlmc 实测拒绝**（`未知类型 float`）。
   → 要么给 qlmc 加 1 行别名（推荐，成本最低），要么改成"stage-0 传统别名 float；qlmc 只认 f64"。
9. （可选）**`06-status.md §1` 主表**：口径停在 v3.49（"PE 回归 PASS=367" 等），与当前 400+ 差距明显；
   按"数字单一来源"它仍是唯一出处，但读者会误判。→ 整表加"历史口径"标注或更新。
10. **`06-status.md §0`**：**无需修改** —— 已经是"✅ 已修（v4.291）"+ 门禁说明，与 ci.yml 接线一致；
    "CI 绿 ≠ 产物对"的旧口径只保留在 v4.289 CHANGELOG（历史记录，正确）。

---

## 10. 附录：复现命令

```bash
cd /root/Quelmara/wt-v4299
# 0) 基线编译器（冷编，约 5 分钟）
QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/impl/qlmc.exe
md5sum build/impl/qlmc.exe     # 期望 88f53717389aac7785d2751963643c91

# 1) 覆盖率（期望 70/70）
python3 tools/dev/qlmc_coverage.py

# 2) 覆盖缺口（期望：146 可差分 / 3 跨编译器 / 119 未覆盖）
python3 tools/dev/cases_cover.py --qlmc build/impl/qlmc.exe -j 4

# 3) 扩面四格差分（期望：PE 119/119 OK；ELF 10 DIFF 全为 qlmc 无 ELF 网络）
python3 tools/dev/diff_sweep.py --qlmc build/impl/qlmc.exe -j 4 $(cat build/impl/uncovered_files.txt)

# 4) 已登记的 3 条跨编译器不一致（期望：t40_mem 设计差异 / t192,t193 句柄值）
python3 tools/dev/diff_sweep.py --dir tests --qlmc build/impl/qlmc.exe \
    --only t40_mem --only t192_qlmc_udp_send --only t193_qlmc_udp6_send

# 5) 定向探针（§4.11/§4.12/§7.50/§7.52/§7.60/§7.62/float/map 顺序）
python3 build/impl/probes/probe_audit.py

# 6) 诊断契约扫描（期望：118 CASES → 5 STDERR-DIFF、0 BEHAVIOR-DIFF）
python3 build/impl/diag/stderr_scan.py

# 7) 基线差分
python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe
```

> **审计产物**（不提交）：`build/impl/qlmc.exe`（基线编译器）、`build/impl/probes/`、`build/impl/diag/`、
> `build/impl/cases_cover.log`、`build/impl/diff_sweep_uncovered.log`、`build/impl/uncovered_files.txt`、`build/impl/subset_files.txt`。
>
> **注意**：本文件所在目录 `docs/versions/v4.299/` 在审计分支上创建；正式发布 v4.299 时需要把
> `VERSION` 与 `tools/stage0/qlm_cli.py` 同步 bump 到 `4.299.0`，否则 `check_docs` 的"版本号同源"会红（本轮已实测该门禁规则）。
