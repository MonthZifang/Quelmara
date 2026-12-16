# CI 接线报告：A64 / 三端图形 / 统一核心门禁（v5.56）

> 任务锚：共享板 task-3（CI 接线），目标 goal-88d3680c… 的"三端适配 + 通过门禁"。
> 工作树 `/root/Quelmara/wt-ci`，分支 `ci-a64`，基线 `cdac440`（v5.56 合入后）。
> 本报告如实记录：改了什么、判据怎么定、本地真实输出、CI 里**仍然没覆盖**的边界。
> 纪律：只新增脚本 + 改 `ci.yml` + 本报告；没动 `bootstrap/qlmc/qlmc.qma`、
> `std/*`、`tests/*`，没改 `VERSION`，没 push。

## 1. 交付摘要

| # | 文件 | 改动 |
|---|---|---|
| 1 | `tools/dev/run_a64_gates.sh`（新增，720 行） | 一条命令依次跑 5 项门禁；统一 PASS/FAIL/SKIP + 耗时 + 退出码；缺工具显式 SKIP（不是 FAIL）；失败打印日志尾部；`--only/--list/--verbose/--summary-out/GITHUB_STEP_SUMMARY` |
| 2 | `.github/workflows/ci.yml` | 新增 `a64gates` job（ubuntu-latest，40 min）：装 qemu-user / Xvfb / strace / 交叉 binutils / wine → 构建 qlmc PE → 调脚本 → 失败归档日志。工具缺失**硬失败**（不静默 SKIP） |
| 3 | `docs/reports/CI-A64-REPORT.md` | 本报告 |

本地一条命令：

```bash
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci
```

## 2. 脚本跑什么（清单固定，顺序即清单）

| # | id | 命令 | 主判据 | 需要的工具 |
|---|---|---|---|---|
| 1 | `a64_mem` | `tests/a64_mem_test.py --qlmc <qlmc>` | x86-64 ELF 与 AArch64 ELF 的 **stdout/stderr/rc 逐字节相同** + A64 容器 + 未接线 RT 编译期拒绝 | wine（PE）· qemu-aarch64 |
| 2 | `a64_arch` | `tests/a64_arch_test.py --self-test` **+** `--qlmc <qlmc>` | arch 轴边界（`--target arm64` 明确拒绝/不产冒充产物）+ 门禁自测（假编译器必须被抓） | wine（PE） |
| 3 | `a64_prologue` | `tests/a64_fn_prologue_test.py --qlmc <qlmc>` | 序言/尾声 16 字逐字 + 字段解码 + objdump + GNU as + 容器 | wine（PE）· 交叉 binutils（可降级） |
| 4 | `gfx` | `tests/gfx_test.py` | 三端可编/可跑、x86 与 arm64 stdout 逐字节相同、像素证据（PutImage→GetImage 校验和）、无 socket 明确失败 | wine · Xvfb · qemu-aarch64 |
| 5 | `ucore_parity` | `tools/dev/check_ucore_parity.py --qlmc <ELF ref>` | stage-0 native vs qlmc ELF 的 stdout+rc；clone 证据（并行/单核） | wine（构建参照）· strace（可降级） |

**编译器口径**：`--qlmc` 默认 `build/qlmc.exe`（PE 走 wine、ELF 直接跑）。
统一核心对拍需要一个**可执行 ELF 参照编译器**（`check_ucore_parity.py` 直接
exec 它，不认 PE）。脚本的处理顺序：

1. `--qlmc-elf` / `$QLMC_ELF` 指定 → 用它；
2. `build/qlmc.exe` 本身是 ELF → 直接当参照；
3. 是 PE 且有 wine → 用**本次门禁的同一个编译器**把
   `bootstrap/qlmc/qlmc.qma --target elf` 编成 `<workdir>/qlmc_ref`
   （实测 3.4 s；按编译器 md5 缓存，`--rebuild-ref` 强制重建）；
4. 都没有 → 该项 SKIP（缺 wine 且无现成参照）。

> 这比 CI 里"找 `/tmp/sub_c.exe`"更稳：参照编译器 = 本次待验源码自举出来的，
> 不会因为基线二进制陈旧而把"版本差"记成"门禁红"（GATE-BASELINE §4.4 的老坑）。

## 3. 判据与 SKIP 口径（与 gate_all.py / docs/11-agent-rules.md R4 一致）

**退出码**：`0` = 没有 FAIL（允许显式 SKIP）；`1` = 有 FAIL；`2` = 环境/参数错误
（找不到编译器、`--only` 未知项）。

**每项判定**：

| 情况 | 结果 |
|---|---|
| 命令超时 | FAIL（备注 TIMEOUT） |
| 命令退出码 ≠ 0 | FAIL（备注 rc=N） |
| 工具自报子项 FAIL>0 但退出码 0 | **FAIL**（不被工具退出码静默吃掉；与 gate_all 同兜底） |
| 子项 通过 0 项 且 SKIP>0 | SKIP（整项什么都没验成） |
| 其余 | PASS |

**"缺工具"是本脚本唯一会记 SKIP 的来源，且只在缺**该门禁主判据必需**的工具时**：

| 缺什么 | 受影响项 | 处理 |
|---|---|---|
| wine，且编译器是 PE | 全部 5 项 | SKIP，不跑（PE 无法执行） |
| qemu-aarch64 | `a64_mem` | 用 `--no-qemu` 跑编译+容器层（真实输出留日志），该项记 **SKIP** |
| qemu-aarch64 | `gfx` | 照跑 x86 部分，该项记 **SKIP**（arm64 执行判据缺失） |
| Xvfb 且无任何可用 DISPLAY | `gfx` | 不跑，记 **SKIP**（避免把 wine 的环境红记成产物红） |
| Xvfb（但已有 DISPLAY） | `gfx` | 照跑，记 **SKIP**（测试的 [3]/[4]/[5] 要自起 Xvfb） |
| objdump / GNU as | `a64_prologue` | 传 `--no-objdump` / 工具内部跳过该层；判据 1/2/5 仍成立 → **PASS + 备注**（沿用现有 CI 降级口径） |
| strace | `ucore_parity` | 只少 clone 证据；stdout+rc 判据完整 → **PASS + 备注** |

**显示栈**：CI runner 没有 DISPLAY。脚本自己起一个常驻 Xvfb（90–119 号，
避开 `:0/:99`；退出时收掉），供 wine 的 win 判据用；`tests/gfx_test.py` 内部
仍会给 [3]/[5] 各起一个独立 Xvfb（保持它自己的判据隔离）。所以"脚本自己起
Xvfb"这条要求由脚本兜住，CI 不需要额外的 xvfb-run 包装。

**重要区别（防假绿）**：本地缺工具 → SKIP（这是给开发机的）；**CI 里缺
qemu/Xvfb/wine/binutils → job 直接红**（`::error::` + 非零退出），与 `elfdiff`
job 对 wine 的口径一致 —— "被跳过的门禁等于没有"（`docs/11-agent-rules.md R4`）。

## 4. 本地实跑（真实输出）

环境：Ubuntu kernel 7.0.0-44，24 核；Python 3.14.4；wine-10.0；
`qemu-aarch64` / `Xvfb` / 交叉 binutils / strace 均在 PATH。
编译器：主树最终 PE `build/qlmc.exe`，md5 `f8e81148bd2c3fad0d9fe998b5a77a54`
（9,851,392 B → 本工作树复制，`build/` gitignore）。

### 4.1 全量（5 项）

```text
$ bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci/final
== A64 / 三端图形 / 统一核心门禁 ==
root      = /root/Quelmara/wt-ci
branch    = ci-a64 @ cdac440
compiler  = /root/Quelmara/wt-ci/build/qlmc.exe（PE(wine), md5 f8e81148bd2c3fad0d9fe998b5a77a54）
tools     = wine=/usr/bin/wine qemu-aarch64=/usr/bin/qemu-aarch64 Xvfb=/usr/bin/Xvfb objdump=/usr/bin/aarch64-linux-gnu-objdump GNU-as=/usr/bin/aarch64-linux-gnu-as strace=/usr/bin/strace
display   = :90（脚本自起 Xvfb，pid 1311769）
workdir   = /tmp/ci/final（日志 /tmp/ci/final/logs）

[1/5] a64_mem  A64 运行库接线（qemu-aarch64 对拍） …
        PASS 通过 41 项 失败 0 项 SKIP 0 项  退出码=0 耗时=1.67s 日志=/tmp/ci/final/logs/a64_mem.log
[2/5] a64_arch  A64 指令/arch 轴（含门禁自测） …
        PASS 通过 21 项 失败 0 项  退出码=0 耗时=1.60s 日志=/tmp/ci/final/logs/a64_arch.log
[3/5] a64_prologue  A64 序言/尾声（逐字 + objdump + GNU as） …
        PASS 通过 5 项 失败 0 项 SKIP 0 项  退出码=0 耗时=0.21s 日志=/tmp/ci/final/logs/a64_prologue.log
[4/5] gfx  三端图形接口（wine + Xvfb + qemu-aarch64） …
        PASS 通过 11 项 失败 0 项 SKIP 1 项  退出码=0 耗时=2.49s 日志=/tmp/ci/final/logs/gfx.log
[5/5] ucore_parity  统一核心两侧对拍（stage-0 native vs qlmc ELF） …
        PASS 通过 10 项 失败 0 项  退出码=0 耗时=5.86s 日志=/tmp/ci/final/logs/ucore_parity.log

== 汇总：5 PASS / 0 FAIL / 0 SKIP ==（总耗时 11.90s）
  PASS a64_mem       通过 41 项 失败 0 项 SKIP 0 项         1.67s  退出码=0
  PASS a64_arch      通过 21 项 失败 0 项                1.60s  退出码=0
  PASS a64_prologue  通过 5 项 失败 0 项 SKIP 0 项          0.21s  退出码=0
  PASS gfx           通过 11 项 失败 0 项 SKIP 1 项         2.49s  退出码=0
  PASS ucore_parity  通过 10 项 失败 0 项                5.86s  退出码=0
```

`a64_arch` 的 `通过 21 项` = `--self-test` 10 + 真编译器 11（两段都过）。

### 4.2 逐项原始证据（脚本日志摘录）

`logs/a64_mem.log`（41 = 8 夹具 × 5 项 + 1 条负控）：

```text
  [PASS] eprint: 退出码一致 —— x86 rc=0 2B / qemu rc=0 2B
== 负控：未接线的 RT 必须编译期点名 ==
  [PASS] 负控: spawn 在 A64 上编译期拒绝 —— rc=2 产物存在=False stderr=['qlmc: --target arm64 尚未实现运行库例程 RT_32（CALLRT 的 imm）']
----------------------------------------------------
通过 41 项 失败 0 项 SKIP 0 项
```

`logs/gfx.log`（11 通过 / 0 失败 / 1 跳过；跳过的 [2b] 是已登记的环境限制）：

```text
[PASS] [1] 三端可编 —— 7 个 (夹具, 后端) 组合全部 rc=0 且有产物
[PASS] [1b] arm64 可编 —— 50018 字节
[PASS] [2] win 可跑 —— rc=0 client=64x48
[SKIP] [2b] win 无显示设备 → 明确失败 —— rc=0：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功…
[PASS] [3] elf 可跑 —— rc=0 client=64x48（DISPLAY=:91）
[PASS] [4] 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
[PASS] [4b] 独立 Python X11 客户端对拍 —— match=True cpu_cs=3375135557
[PASS] [3b] elf 无 socket → 明确失败 —— rc=1 用时 0.00s
[PASS] [5] arm64 可跑（与 x86-64 逐字节相同） —— 7 行 stdout 相同（DISPLAY=:91）
[PASS] [5b] arm64 像素证据（PutImage→GetImage） —— cpu_cs == dc_cs == 3375135557
[PASS] [5c] arm64 无 socket → 明确失败 —— rc=1 用时 0.01s
[PASS] [5d] arm64 X11 协议编码逐字节相同 —— 8 行 request 字节相同
== 汇总：11 PASS / 0 FAIL / 1 SKIP ==
```

`logs/ucore_parity.log`（10 = A 表 5 + B 表 5；参照编译器由本次 PE 现场自举）：

```text
[ref] 用 …/build/qlmc.exe 构建 ELF 参照编译器（bootstrap/qlmc/qlmc.qma --target elf）
$ wine …/build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/ci/final/qlmc_ref
[qlmc] bootstrap/qlmc/qlmc.qma -> /tmp/ci/final/qlmc_ref  (1513184 字节, 子集 S12) …
[preflight] ordinary dump fns=2（>=2 ⇒ 含 S1 自动提升）
ordinary       0       0   SAME            27/23      >0  PASS
explicit       0       0   SAME            25/23      >0  PASS
spawn          0       0   SAME              1/1      >0  PASS
effect         0       0   SAME              0/0       0  PASS
small          0       0   SAME              0/0       0  PASS
ordinary     0   SAME     0  PASS
explicit     0   SAME     0  PASS
spawn        0   SAME     0  PASS
effect       0   SAME     0  PASS
small        0   SAME     0  PASS
== 摘要 ==
PASS：0 个失败；产物目录 /tmp/ci/final/ucore
```

`logs/a64_fn_prologue.log`（5 层全跑，含第三方裁判）：

```text
[PASS] 1  自检产物 76B / 19 条指令 —— 76 字节 / 19 条指令逐字一致
[PASS] 2  编码字段 / 保存集 / 16B 对齐 —— sub/stp/add/ldp/ret 字段正确；保存集 = x19..x30；…
[PASS] 3  objdump 反汇编 —— objdump 16/16 助记符+操作数一致
[PASS] 4  GNU as 交叉验证 —— GNU as 汇编结果逐字节相同
[PASS] 5  --elf 容器（183/ET_DYN/0x4000） —— …代码从 0x78 起逐字节相同
通过 5 项 失败 0 项 SKIP 0 项
```

### 4.3 CI 等价链路：源码 stage-0 自举出的 qlmc 再跑一遍

CI 不拿主树的 PE，而是 `python tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma
--target win -o build/qlmc.exe`（与 `elfdiff` job 同一条命令）。按这条链路在本机
跑了一遍（证明 CI 的构建步骤 + 门禁能串起来）：

```text
$ time python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/ci/qlmc_stage0.exe
[qlm] bootstrap/qlmc/qlmc.qma -> /tmp/ci/qlmc_stage0.exe  (10578432 字节, target=win)
[qlm] config: …/Quelmara.toml | multicore=True threads=auto opt=speed | 重编 487427 ms（无条目）
real 8m07.652s   exit=0
md5 d80536a16611e4caffe3565660dc6b0d  /tmp/ci/qlmc_stage0.exe

$ bash tools/dev/run_a64_gates.sh --qlmc /tmp/ci/qlmc_stage0.exe --workdir /tmp/ci/ci-sim
        PASS 通过 41 项 失败 0 项 SKIP 0 项   (a64_mem)
        PASS 通过 21 项 失败 0 项          (a64_arch)
        PASS 通过 5 项 失败 0 项 SKIP 0 项    (a64_prologue)
        PASS 通过 11 项 失败 0 项 SKIP 1 项   (gfx)
        PASS 通过 10 项 失败 0 项          (ucore_parity)
== 汇总：5 PASS / 0 FAIL / 0 SKIP ==（总耗时 12.42s）
```

即：**源码 → 自举 PE → 五条门禁全绿**，与主树 PE 的数字逐项一致
（区别只是编译器 md5；门禁不依赖某个特定二进制的 md5）。

### 4.4 负控：SKIP 与 FAIL 路径都真的走了

用"从 PATH 里拿掉一个工具"的 shim 目录实测（不是模拟，是真的缺）：

```text
# 缺 qemu-aarch64
[1/2] a64_mem …  SKIP 通过 17 项 失败 0 项 SKIP 8 项  退出码=0
      备注：缺 qemu-aarch64：8 个夹具的 qemu 对拍层跳过（只验编译 + A64 容器层）
[2/2] gfx     …  SKIP 通过 6 项 失败 0 项 SKIP 3 项   退出码=0
      备注：缺 qemu-aarch64：arm64 执行判据（[1b]/[5] 各层）无法验证；x86 elf 部分已跑
== 汇总：0 PASS / 0 FAIL / 2 SKIP ==（退出码 0）

# 缺 Xvfb
[1/1] gfx     …  SKIP 通过 3 项 失败 0 项 SKIP 3 项   退出码=0
      备注：缺 Xvfb：elf/arm64 建窗、像素证据（[3]/[4]/[5]）无法验证
== 汇总：0 PASS / 0 FAIL / 1 SKIP ==（退出码 0）

# 缺 wine（PE 编译器）
== 汇总：0 PASS / 0 FAIL / 5 SKIP ==（总耗时 0.05s，退出码 0）
  SKIP a64_mem       -   缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器
  SKIP a64_arch      -   同上
  SKIP a64_prologue  -   同上
  SKIP gfx           -   同上
  SKIP ucore_parity  -   缺 wine 且没有现成 ELF 参照编译器（--qlmc-elf 可指定）

# 假编译器（/bin/true，ELF magic 但不是编译器）→ FAIL 而不是假绿
$ bash tools/dev/run_a64_gates.sh --only a64_arch --qlmc /bin/true --workdir /tmp/ci/failtest
        --- 日志尾部（20 行）：…/a64_arch.log ---
        |   [FAIL] 1  --target arm64（H 档）产出 AArch64 ELF —— rc=0 但没有产物
        |   …
        | 通过 0 项 失败 11 项
        FAIL 通过 10 项 失败 11 项  退出码=1 耗时=0.67s
== 汇总：0 PASS / 1 FAIL / 0 SKIP ==
FAIL 项：a64_arch
# 脚本退出码 = 1
```

另外验证了两种可移植形态：`--qlmc` 指向 **ELF** 编译器时（无需 wine）
4 项通过（a64_mem 0.32 s、parity 10/10）；`--summary-out` 与
`$GITHUB_STEP_SUMMARY` 都能产出摘要（后者是 Markdown 表格）。

## 5. CI 接线

### 5.1 新 job（`ci.yml` → `a64gates`）

```yaml
  a64gates:
    runs-on: ubuntu-latest
    timeout-minutes: 40
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - name: 安装门禁环境（qemu-user / Xvfb / strace / 交叉 binutils / wine）
        # 沿用 linux/elfdiff 的 apt 回退链（wine64 → wine → wine-stable）；
        # 区别：本 job 六件工具缺一不可，缺了 ::error + exit 1（不静默 SKIP）
      - name: 构建 qlmc（stage-0 → PE，五条门禁共用这一份）
        run: python tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe
      - name: A64 / 三端图形 / 统一核心门禁（tools/dev/run_a64_gates.sh）
        run: bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci
      - name: 失败归档门禁日志（每项完整 stdout/stderr）
        if: failure()
        uses: actions/upload-artifact@v4
        with: { name: a64-gates-logs, path: /tmp/ci/logs/, if-no-files-found: ignore }
```

为什么单独一个 job（与 `elfdiff` 同理，注释里也写了）：

1. 五条门禁都要**同一份 `build/qlmc.exe` + wine**，而 `linux` job 不构建 qlmc，
   `elfdiff` 的 qlmc 不跨 job 传递；
2. 它们还要 qemu/Xvfb/strace/交叉 binutils —— 安装与 `linux`/`elfdiff` 同一套
   回退链，但失败归因要独立（红 = 门禁或工具链，不混在别的回归里）；
3. 预算：qlmc 冷编（本机 8m08s @ 24 核负载）+ 门禁 12s → 40 分钟上限留余量。

### 5.2 YAML 自检（本地真实执行）

无 `actionlint`（本机未装、也不需要联网）；用 PyYAML 做语法 + 结构 + 重复键
自检，并对新 job 的每个 `run:` 块跑 `bash -n`（GitHub 在 Linux 上就是
`bash -e`，`bash -n` 能抓住语法级错误）：

```text
$ python3 - <<'PY'  # yaml.safe_load + 结构断言 + 重复键扫描
tabs in file: False
jobs: ['linux', 'elfdiff', 'a64gates', 'windows', 'perf']
a64gates.runs-on: ubuntu-latest | timeout: 40 | steps: 6
  step1: ['uses']            step4: ['name', 'run'] name=构建 qlmc（stage-0 → PE，五条门禁共用这一份）
  step2: ['uses']            step5: ['name', 'run'] name=A64 / 三端图形 / 统一核心门禁（…）
  step3: ['name', 'run'] name=安装门禁环境…   step6: ['name', 'if', 'uses'] name=失败归档门禁日志…
duplicate keys: none
PY

$ python3 - <<'PY'  # 逐 run 块 bash -n
step 3 (安装门禁环境…): OK
step 4 (构建 qlmc…): OK
step 5 (A64 / 三端图形…): OK
all run blocks parse: True
PY
```

> 说明：`yaml.safe_load` 按 YAML 1.1 会把顶层 `on:` 解析成布尔键，这不是语法
> 错误；结构断言只取 `jobs`/`steps`，不依赖 `on` 的键类型。

## 6. CI 里仍未覆盖的边界（如实清单）

1. **gfx `[2b]` 仍是 SKIP**：`DISPLAY=""` 时 wine 仍能 `GetDC(NULL)` 成功
   （本机与 runner 都会），要真复现"无显示"需要在 mount namespace 里把
   `/tmp/.X11-unix` 藏掉，脚本不越权。该 SKIP 是 `docs/13-gfx.md` 已登记的
   环境限制，**不是本次新增**；报告口径里它不计 PASS。
2. **CI 的 wine 版本未在本机验证**：本地是 wine-10.0，`ubuntu-latest` 装的是
   发行版包，版本可能不同。gfx 的 `client=64x48`、像素校验和是否逐位一致，
   只能等首次真实 CI 运行确认（本机无法证明 runner 上 wine 的行为）。
3. **qemu-aarch64 是用户态模拟**：只覆盖单线程运行库语义。A64 上 `spawn`
   线程运行库尚未接线（由 `a64_mem` 负控钉住"必须编译期点名拒绝"），
   线程/TLS/信号/`parfor` 的 A64 执行路径仍未覆盖。
4. **序言门禁的 objdump / GNU as 两层依赖交叉 binutils**：CI preflight 已设为
   硬失败；本地缺包时该层显式 SKIP（备注在摘要里）。也就是"层缺失可复现、
   但不会被静默当作通过"。
5. **统一核心参照编译器由 PE 自举**：若 qlmc 自身编不出 `bootstrap/qlmc/qlmc.qma
   --target elf`，脚本记 **FAIL（前置失败）** 而不是 SKIP —— 会红，但归因要
   看日志（工具自身 rc=2 是 preflight 口径）。这条链路不复用 `elfdiff` job 的
   artifact，故 CI 会多花约 3–4 s 自建参照（可接受）。
6. **只接 ubuntu-latest**：A64 交叉执行依赖 qemu/Xvfb，只在 Linux 有意义；
   Windows/macOS runner 的 A64 行为仍不在矩阵里（A64 编码器对拍仍在 `linux`
   job 用 GNU as，未变）。
7. **清单范围 = 任务书五条**：`a64_hello` / `a64_frame_slot` / `a64_fib` /
   `a64_elf_container` 仍在 `elfdiff` job（v5.55 前就在 CI），本次**没有**
   把它们重复并进来 —— 那会二次冷编 qlmc。若以后要"一条命令跑全部 A64
   门禁"，把 id 加进 `GATE_IDS` 即可（脚本结构支持，判据不变）。
8. **超时预算**：qlmc 冷编本机 8m08s + 门禁 12s；2 核 runner 上估计
   12–18 min，40 min 上限是宽预算。若将来门禁变重，正确做法是拆分/复用
   qlmc artifact，而不是抬 timeout（抬了也只会把"跑不完"变成"更晚才红"）。
9. **并发下的耗时噪声**（如实记录）：本机多个会话同时跑 wine 门禁时，同一项
   gfx 从 2.4 s 涨到 40–90 s（wine prefix 争用），判据不受影响、只有耗时变。
   CI 单 job 无此问题；看到耗时抖动不要当回归。
10. **SKIP 语义的边界**：脚本只在"工具缺失"时 SKIP；工具在但行为异常
    （wine 坏了、Xvfb 起不来）会走 FAIL —— 这是有意的：缺工具可复现，
    坏工具是环境缺陷，不能混。
11. **Xvfb 显示号竞争**：脚本与 `gfx_test.py` 各自扫描 90–119 的空闲号，
    同机并发多个门禁时可能互相占用，但"socket 存在即跳过"保证不会抢到
    同一个号（只是不保证原子性）。CI 单 job 不触发。
12. **未做的事**：没在真实 GitHub Actions 上跑（本机无 actionlint/无仓库
    push 权限）；没有改 `bootstrap/`、`std/`、`tests/`、`VERSION`；没有 push。

## 7. 复跑方式

```bash
# 一条命令（默认 build/qlmc.exe，日志进 /tmp/ci/logs）
bash tools/dev/run_a64_gates.sh

# 指定编译器/工作目录/单项
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci
bash tools/dev/run_a64_gates.sh --only a64_mem,ucore_parity --verbose

# 已有 ELF 参照编译器（无需 wine 也能跑 parity）
bash tools/dev/run_a64_gates.sh --qlmc-elf /tmp/ci/qlmc_ref

# 机器可读/CI 摘要
bash tools/dev/run_a64_gates.sh --summary-out /tmp/ci/summary.txt
```

每项完整 stdout+stderr 在 `<workdir>/logs/<id>.log`；SKIP 也写日志（写明原因），
失败项屏幕打印尾部 20 行（`--tail` 可调）。退出码：`0` 无 FAIL / `1` 有 FAIL /
`2` 环境或参数错。

## 8. 提交

```text
commit ci-a64: 把 v5.55/v5.56 的 A64/图形/统一核心门禁接进 CI
  - tools/dev/run_a64_gates.sh：5 项一条命令，PASS/FAIL/SKIP + 耗时 + 退出码
  - ci.yml：a64gates job（装环境 → 构建 qlmc → 跑门禁 → 失败归档）
  - docs/reports/CI-A64-REPORT.md：判据/真实输出/未覆盖边界
```

判据没改、tests 没动、VERSION 没动；本地全绿（5 PASS / 0 FAIL / 0 SKIP）
与"源码自举 PE"链路全绿两条都跑过。
