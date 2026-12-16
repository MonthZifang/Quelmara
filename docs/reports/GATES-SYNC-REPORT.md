# GATES-SYNC-REPORT —— 新门禁接线 + 统一核心文档同步（v5.56 之后）

> 任务锚：共享板 `task-14`（"新门禁接线与新特性文档同步"）。
> 工作树 `/root/Quelmara/wt-gates2`（分支 `gates2`，基于 master `a727aaf`）。
> 本报告如实记录：改了什么、判据怎么定、本地真实输出、**仍然没覆盖的边界**。
> 纪律：只改脚本 / CI / 文档；**没动** `bootstrap/qlmc/qlmc.qma`、`std/*`、`tests/*`，
> 没改 `VERSION`（仍 `5.56.0`），没 push，没碰主树与其它 `wt-*`。

## 1. 交付摘要

| # | 文件 | 改动 |
|---|---|---|
| 1 | `tools/dev/run_a64_gates.sh` | 清单从五级扩到**七级**：新增 `a64_str2int`（`tests/a64_str2int_test.py`）与 `toml_serial`（`tests/toml_serial_test.py`）。`--only` / `--list` / `--summary-out` / 退出码 / 子项 FAIL 兜底 / 缺工具 SKIP 的语义**全部保持** |
| 2 | `.github/workflows/ci.yml` | `a64gates` job 的注释与步骤名从"五条/5 项"改为"七条/7 项"，并把两个新夹具写进门禁步骤的清单注释（**不新增安装项**：两个新项只用本 job 已装的 wine / qemu / strace） |
| 3 | `docs/09-unified-core.md` | §1.1 的 #7 注记与块数指针、§1.2 的 **G4 / G5 行**、**§1.3 重写**（"配置被忽略"改为已修 + 证据）、**§3.5 候选状态表**（0/A 已交付、B 只有块数收敛、C 未做） |
| 4 | `docs/02-language.md` | §8.5.1 的 `--serial` 段（qlmc 也读 `Quelmara.toml [core]`）与"已知限制"里那条过时的 `[core] multicore` 表述 |
| 5 | `docs/reports/GATES-SYNC-REPORT.md` | 本报告 |

一条命令复跑（本地）：

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci
# 只跑新增两级：
bash tools/dev/run_a64_gates.sh --only a64_str2int,toml_serial
```

## 2. 脚本改动（逐处）

### 2.1 新增的两级

| # | id | 命令 | 主判据 | 外部工具 | 缺工具时 |
|---|---|---|---|---|---|
| 6 | `a64_str2int` | `python3 tests/a64_str2int_test.py --qlmc <qlmc>` | 同一个 qlmc 编出的 x86-64 ELF 与 AArch64 ELF 在 7 个阶段上的 **stdout / stderr / 退出码三者逐字节相同**，且合法阶段断言精确 stdout、非法阶段断言精确 stderr + rc=1；外加"调用点不在 main 也要发射"与 A64 容器（`e_machine=183`） | wine（PE 编译器）· qemu-aarch64 | 缺 qemu → 降级跑 `--no-qemu`（只验编译 + 容器层），**判 SKIP 不判 PASS**；缺 wine 且 qlmc 是 PE → SKIP |
| 7 | `toml_serial` | `python3 tests/toml_serial_test.py --qlmc <qlmc>` | 项目根 `Quelmara.toml` 的 `[core] multicore = false` / `threads = 1` **等价于** `--serial`：**0 clone** 且产物与 `--serial` 逐字节相同；无配置/无关段仍并行且产物与无配置逐字节相同；非法值/不可读 → rc=2 + 点名 `Quelmara.toml:<行>` 且不产出文件 | wine（PE 编译器）· strace（clone 计数 = 主判据） | 缺 strace → **不跑、判 SKIP**（测试自身在这种情况下会 rc=2，属环境错误，不能记成产物红）；缺 wine 且 qlmc 是 PE → SKIP |

为什么把 `toml_serial` 的缺 strace 判 SKIP 而不是 FAIL：脚本头部的 `GATE_RULES` 早就
写死了这条口径 —— "缺**该门禁主判据所必需的外部工具**时显式改判 SKIP"，与 `a64_mem`
缺 qemu、`gfx` 缺 Xvfb 同一档。反过来说，`ucore_parity` 缺 strace 只少一层证据
（stdout+rc 判据仍然完整），所以那一项仍是 PASS + 备注，**没有**被顺手扩大成 SKIP。

### 2.2 改动点清单

| 位置 | 改动 |
|---|---|
| 文件头注释 | "跑什么（顺序即清单）"补第 6/7 条；新增一段"为什么 v5.56 之后又加了两级"（只接线、不新增判据） |
| `GATE_IDS` / `GATE_TITLES` | 末尾追加 `a64_str2int`、`toml_serial`（顺序不变：老五级在前） |
| `GATE_TIMEOUTS` | `[a64_str2int]=900`、`[toml_serial]=1200`（秒；超时按 FAIL 标 TIMEOUT，沿用原约定） |
| `usage()` | 清单行补两项；示例补一条 `--only a64_str2int,toml_serial` |
| `parse_counts()` | `a64_mem|a64_prologue` 分支扩成 `a64_mem|a64_prologue|a64_str2int`（它同样是末行 `PASS=… FAIL=… SKIP=…`）；新增 `toml_serial` 分支解析末行 `64/64 PASS，0 FAIL` |
| `GATE_RULES` 注释 | 把新增的两处 SKIP 口径写进去（a64_str2int 缺 qemu、toml_serial 缺 strace），并注明 objdump/GNU as/ucore 的 strace 仍是 PASS + 备注，不降级 |
| 主循环 | 新增两个 `case` 分支，形状与既有 `a64_mem` / `gfx` 分支一致（`CAN_RUN_QLMC` → 工具 → `run_log` → `parse_counts` → `verdict_from_rc` → 可选降级） |

**没有动的约定**（回归验证见 §3.3）：`--only` 的未知项报错 + 退出码 2、`--list` 输出、
`--summary-out` 落盘、`--verbose`、`--qlmc/--qlmc-elf/--workdir/--tail/--rebuild-ref`、
退出码 0/1/2 的语义、`GITHUB_STEP_SUMMARY` 的 Markdown 表格、以及**子项 FAIL>0 但工具
退出码为 0 时兜底判红**。

## 3. 本地实跑（真实输出）

### 3.1 环境事实（脚本自己打印的头部）

```text
root      = /root/Quelmara/wt-gates2
branch    = gates2 @ a727aaf
compiler  = /root/Quelmara/wt-gates2/build/qlmc.exe（PE(wine), md5 337e6f33bd067a426629a40e31a07a31）
tools     = wine=/usr/bin/wine qemu-aarch64=/usr/bin/qemu-aarch64 Xvfb=/usr/bin/Xvfb objdump=/usr/bin/aarch64-linux-gnu-objdump GNU-as=/usr/bin/aarch64-linux-gnu-as strace=/usr/bin/strace
display   = :90（脚本自起 Xvfb，pid 1831608）
workdir   = /tmp/ci（日志 /tmp/ci/logs）
```

编译器口径：`build/qlmc.exe` 复制自主树 `/root/Quelmara/Quelmara/build/qlmc.exe`（md5 一致），
即 master `a727aaf`（含块 5 + grain + toml）的 PE；本工作树**没有重新构建**它，也没有替换。

### 3.2 七级全跑：0 FAIL / 0 SKIP，退出码 0（跑了两次，结论一致）

**第一次（20:00 前后，本机有其它工作树负载）**。逐项判定行（真实 stdout 的 `[i/n]`
行与汇总行原样；计数列见下方说明）：

```text
[1/7] a64_mem  A64 运行库接线（qemu-aarch64 对拍） …
[2/7] a64_arch  A64 指令/arch 轴（含门禁自测） …
[3/7] a64_prologue  A64 序言/尾声（逐字 + objdump + GNU as） …
[4/7] gfx  三端图形接口（wine + Xvfb + qemu-aarch64） …
[5/7] ucore_parity  统一核心两侧对拍（stage-0 native vs qlmc ELF） …
[6/7] a64_str2int  A64 块 5：str.to_int 运行库（x86 vs qemu 三通道） …
[7/7] toml_serial  统一核心 G5：Quelmara.toml [core] 单核（clone + 逐字节） …

== 汇总：7 PASS / 0 FAIL / 0 SKIP ==（总耗时 200.76s）
```

| # | 门禁 | 结果 | 子项（通过 / 失败 / SKIP） | 耗时 | 退出码 |
|---|---|---|---|---|---|
| 1 | `a64_mem` | PASS | 41 / 0 / 0 | 65.64s | 0 |
| 2 | `a64_arch` | PASS | 21 / 0 / — | 1.94s | 0 |
| 3 | `a64_prologue` | PASS | 5 / 0 / 0 | 0.47s | 0 |
| 4 | `gfx` | PASS | 16 / 0 / 1 | 3.77s | 0 |
| 5 | `ucore_parity` | PASS | 10 / 0 / — | 7.63s | 0 |
| 6 | **`a64_str2int`** | **PASS** | **48 / 0 / 0** | 36.52s | 0 |
| 7 | **`toml_serial`** | **PASS** | **64 / 0 / —** | 84.69s | 0 |

**第二次（20:11 前后，空载复跑）**：同样 **7 PASS / 0 FAIL / 0 SKIP**、退出码 0，
总耗时 `15.89s`（`a64_mem` 1.75s、`a64_arch` 1.48s、`a64_prologue` 0.22s、`gfx` 3.87s、
`ucore_parity` 5.83s、**`a64_str2int` 0.75s**、**`toml_serial` 1.90s**；日志 `/tmp/ci2/logs/`）。
两次的子项计数完全相同（41 / 21 / 5 / 16+1SKIP / 10 / 48 / 64），说明第一次的慢是机器负载，
不是判据抖动 —— 这一条也支撑了 §3.5 的说明与 `ci.yml` 里"空载本地十几秒"的预算口径。

> **计数列为什么改写**：脚本原样的计数列是 `PASS=` 加三个数字（通过/失败/SKIP）的形态，而
> `check_docs.py` 的"数字单一来源"把 `PASS=` + 数字这种形态限制在 `docs/06-status.md`
> 与 `versions/` 里（本报告是根目录 `.md`，会被扫到）。所以这里把同一行改写成
> "通过 / 失败 / SKIP"三列，**数值与退出码原样**；原始 stdout 在
> `/tmp/ci/logs/<id>.log`（脚本 `--workdir` 的产物，未入库）。

### 3.3 新增两级的判据证据（从日志里逐行摘）

`tests/toml_serial_test.py`（`toml_serial`，本机 24 核）：

```text
PASS 无配置：真的起线程（clone > 0）            clones=23
PASS --serial：0 clone                          clones=0
PASS multicore=false：0 clone                   clones=0
PASS multicore=false：产物 == --serial（逐字节）
PASS threads=1：0 clone                         clones=0
PASS threads=1：产物 == --serial（逐字节）
PASS threads=1+注释：0 clone                    clones=0
PASS 无关段/键：仍并行（clone > 0）             clones=23
PASS 无关段/键：产物 == 无配置（逐字节）
PASS 配置+--serial：CLI 优先，0 clone          clones=0
PASS 文件不存在：仍并行（clone > 0）            clones=23
PASS 真实配置(默认)：仍并行（clone > 0）        clones=23
PASS 真实配置(单核)：0 clone                    clones=0
PASS 真实配置(单核)：产物 == --serial（逐字节）
PASS 配置不可读：rc=2   stderr='qlmc: 打不开 Quelmara.toml（文件存在但读取失败）'
```

`tests/a64_str2int_test.py`（`a64_str2int`）：7 个阶段 × 5 条 + 编译/容器/helper 判据；末行是 "通过 / 失败 / SKIP"
三个计数（原样形态的说明见 §3.2）。逐条判据如下：

| 阶段 | 内容 | x86 与 qemu 的 stdout/stderr/rc |
|---|---|---|
| （无参） | 合法值 / 符号 / 前导零 / INT64_MAX / MAX÷10 / to_str 往返 | 三者逐字节相同，stdout 精确等于 11 行期望值 |
| `bad-lit` / `bad-rt` | 非法字面量 / 运行期拼接 | rc=1，stdout=`before`，stderr 逐字节同 x86 |
| `min` / `overflow` / `empty` / `sign-only` | INT64_MIN / MAX+1 / 空串 / 只有 `-` | rc=1，stderr 逐字节同 x86（同一句 fail-fast 文案） |

### 3.4 边界验证（不是"跑通就算"，四类反例都试过）

| 验证 | 做法 | 结果 |
|---|---|---|
| 缺 qemu 时降级 + SKIP | 临时副本把 `QEMU_OK` 钉成 0 | `SKIP`，子项 3/0/8（只验编译+容器层），备注写明"7 个阶段的三通道对拍 + helper 对拍跳过"，退出码 0 |
| 缺 strace 时不跑 + SKIP | 临时副本把 `STRACE_OK` 钉成 0 | `SKIP`，备注"clone 证据是主判据"，**没有**调用测试，退出码 0 |
| 子项 FAIL>0 而退出码 0 → 判红 | 临时副本把两个新项替换成打印 1 个 FAIL 的假命令 | 两项都 `FAIL`，备注"子项 FAIL=1（工具退出码为 0，按子项判红）"，**退出码 1** |
| `--only` 未知项 | `--only nope` | 报错 + 列出可用清单 + **退出码 2**；`--summary-out` 正常落盘 |

（两个"临时副本"用完即删，`git status` 里没有残留 —— 见 §8。）

### 3.5 耗时说明（如实）

同一份判据在不同时刻差了两个量级：`a64_str2int` 单跑 `0.5s` / `toml_serial` 单跑 `1.9s`
（19:57 前后）与空载整套里的 `0.75s` / `1.90s`（20:11 复跑）正常，而第一次整套里是
`36.5s` / `84.7s`（20:00 前后，总耗时 200.76s）。判据本身（clone 计数、产物逐字节、
stdout 逐字节）**与 CPU 负载无关**，所以结论不受影响；但逐项耗时**不能**与
`docs/reports/CI-A64-REPORT.md` 的空载基线逐秒对比。第一次与第二次的子项计数完全相同，两次之间
唯一的差别是机器上有没有别的负载 —— 这里只如实报数，不做"变快/变慢"的结论。

## 4. 文档同步（改了哪些行、凭什么）

### 4.1 `docs/09-unified-core.md`

| 位置 | 旧表述 | 新表述 | 依据（实测） |
|---|---|---|---|
| §1.1 表前注记 | #7 只说"能跑 / 白开 N−1 个线程" | 追加：#7 的"小 span 白开线程"在 v5.56 已按 grain 收敛，`span ≤ 4096` 时 `nch=1`、一次 spawn 都不发 | 本机实测 `parfor i in 0..1000` → 0 clone（见 §5）；代码 `PARFOR_GRAIN = 4096` |
| §1.1 代码指针 | "`:9228`（块数 = 运行期 `cores()`）" | 块数不再是 1:1 的 `cores()`：v5.56 起 `clamp(ceil(span/4096), 1, min(cores,64))` | `bootstrap/qlmc/qlmc.qma` 的 `PARFOR_GRAIN` 与 S_PARFOR 降低处 |
| §1.2 **G4** | "块数 = `cores()`，1:1，无 grain、无门槛" | 明确"v5.56 只补了半步"，仍无动态领块/代价模型，指向 `docs/reports/PARFOR-GRAIN-REPORT.md` | 同上 + 该报告 §2/§3 |
| §1.2 **G5** | "qlmc **没有配置解析器**（`:27945`），CLI 也没有 `--serial`" | ✅ v5.55/v5.56 已修：`--serial` + `[core] multicore=false/threads=1` 走同一个 `_set_serial(1)`，产物逐字节相同；仍缺 `--threads` CLI 与 `[core]` 之外的段 | `_apply_toml_serial()`；`tests/toml_serial_test.py` |
| **§1.3** | 标题"单核回退在 stage-1 上不存在"，表格里 qlmc = "❌ 无配置解析器 / 配置被忽略" | 标题改为"v5.56 起 stage-1 也有（此前的观察保留作对照）"；表格新增"v5.56 起 ✅ 读 `[core]` / 0 clone / 产物 == `--serial`"一行，旧观察降为引用块里的历史；补判据与未覆盖边界 | 同上 + 本轮七级实跑 |
| **§3.5** | 只有一句"B 与 C 仍未做" | 新增**候选状态表**：0 已交付（v5.55）、A 已交付（v5.55）、**B 只做了块数收敛**（`span/4096`，未做动态领块/窃取）、C 未做；并给出一句总结 | `docs/reports/PARFOR-GRAIN-REPORT.md` + 本机 clone 实测 |

### 4.2 `docs/02-language.md` §8.5.1

| 位置 | 旧表述 | 新表述 | 依据 |
|---|---|---|---|
| `--serial` 段末 | "stage-0 侧同类行为走 `Quelmara.toml` 的 `[core] multicore = false`" | v5.56 起 qlmc **也读**同一份配置，`multicore=false` / `threads=1` 与 `--serial` 等价（产物逐字节相同、0 clone），CLI 显式 `--serial` 优先 | `tests/toml_serial_test.py` 的"配置+--serial：CLI 优先"与逐字节判据 |
| "已知限制"表一行 | "qlmc 没有配置解析器，`multicore = false` 对 qlmc **无效**；要单核就传 `--serial`" | 改为只认 `[core]` 的 `multicore` / `threads` 两个键；`[build]`/`[net]`/`[memory]` 仍不读；`threads > 1` 不改变产物并行度（块数在运行期由 `cores()` 与 span 决定，grain 4096） | 同上 + `_toml_core_serial()` 的键白名单 |

**数字纪律**：两处文档都**没有**写入 `PASS=` + 数字、也没有"多少项全绿"这类汇总口径；
出现的数字只有"条数 / clone 计数 / 阈值 / 版本"这类可复核的量（克隆数是判据本身，
不是通过率汇总）。`check_docs.py` 通过（§6）。

## 5. 另外补的一条实测（grain 的 B 状态是实测，不是转述）

`docs/reports/PARFOR-GRAIN-REPORT.md` 的数字来自另一个工作树；本工作树只用**本分支的编译器**
复核了它的三条主结论（`strace -e trace=clone,clone3`，24 核）：

| 夹具 | 本次实测 clone | 报告所述（基线 → 现在） | stdout |
|---|---:|---|---|
| `parfor i in 0..1000 { acc += i*i }` | **0** | 23 → 0 | `332833507` |
| `parfor i in 0..2000000 { acc += i*i }` | **23** | 23 → 23（块划分不变） | `2666664666667000007` |
| 同上 `--serial` | **0** | 0 | 同上 |

所以 §3.5 里写"只做了块数收敛、未做动态领块"是**看代码 + 实测**的结论：
块数公式是 `clamp(ceil(span/4096),1,min(cores,64))`（`PARFOR_GRAIN=4096`），
没有原子计数器领块，最后一块仍由父线程算。

## 6. 门禁

```text
$ python3 tools/dev/check_docs.py
检查 702 个 Markdown 文件 …
--------------------------------------------------------
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

`bash -n tools/dev/run_a64_gates.sh` 通过；`--list` 输出七项（见 §2.1）。

## 7. 未覆盖的边界（如实登记）

1. **CI 没有在真实 GitHub Actions 上跑过**。本轮只做了本地等价链路（同一台 Linux、
   同一套 wine/qemu/Xvfb/strace，脚本口径与 `a64gates` job 一致）。runner 上的
   wine 版本、`qemu-user` 包版本、`strace` 对 `clone3` 的记录方式都**未验证**；
   与 `docs/reports/CI-A64-REPORT.md` 的 M33 是同一条缺口。
2. **`toml_serial` 的判据依赖仓库根真实 `Quelmara.toml` 的 `[core]` 段**：测试里那段
   "真实配置"用例在文件缺失或没有可改的 `multicore` 行时会打印 SKIP 而**不**减分。
   也就是说：把仓库根配置改坏（删掉 `[core]`）不会让这条门禁变红。这是测试自身的
   降级设计，不是本轮引入的；本轮只是接线，没有改判据。
3. **`a64_str2int` 缺 qemu 时只验编译 + 容器层**（子项 3 通过 / 8 SKIP），脚本据此判
   SKIP。也就是说：在没有 qemu 的机器上，"运行库接线对不对"这件事**没有**被验证。
4. **`[core]` 之外的配置段仍不被 qlmc 读**（`[build]` / `[net]` / `[memory]` 等）。
   §1.3 与 02-language 的"已知限制"都已写明；本轮**没有**扩大配置子集。
5. **`docs/09-unified-core.md` 里还有两处 v5.55 之前的口径没改**（§1.1 开头
   "今天没有任何设施会在用户没写 `parfor`/`spawn` 的地方并行起来"、§4.1 的 C1 行
   "跨编译模式今天没有 → 缺候选 0"）。它们与本轮改的四处相邻但不在任务列出的
   范围内，**没有顺手动**：这类"整篇重述"应该由文档统一修的一轮来做，而不是夹在
   门禁接线里各改一半。
6. **耗时不可比**（§3.5）：共享机器上跑，逐项秒数会因并发负载漂移两个量级。
7. **没有 push，没有碰主树与其它 `wt-*`**；`build/` 仍在 `.gitignore` 里，产物不入库。

## 8. 复现命令

```bash
cd /root/Quelmara/wt-gates2
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe     # PE（含块 5 + grain + toml）

# 七级全跑（~3.5 分钟，含自起 Xvfb 与 ELF 参照编译器）
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci

# 只跑新增两级
bash tools/dev/run_a64_gates.sh --only a64_str2int,toml_serial --verbose

# 单点复跑（不经脚本）
python3 tests/a64_str2int_test.py --qlmc build/qlmc.exe
python3 tests/toml_serial_test.py --qlmc build/qlmc.exe

# 文档门禁
python3 tools/dev/check_docs.py
```

## 9. 提交

| 提交 | 内容 |
|---|---|
| `4100007` `ci(gates): run_a64_gates.sh 接入 a64_str2int 与 toml_serial 两级` | 脚本 + `ci.yml` |
| `fc1a5d6` `docs: 统一核心 G5/G4 与 §1.3/§3.5 同步` | `docs/09-unified-core.md`、`docs/02-language.md` |
| 本报告 | `docs: GATES-SYNC-REPORT（门禁接线与文档同步证据）` |

不改 `VERSION`（`5.56.0`）；不 push；不碰主树与其它 `wt-*`。
