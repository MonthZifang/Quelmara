# CHORE-REPORT —— 门禁棘轮与台账数字同步（chore2）

> 工作树 `wt-chore2`，分支 `chore2`，基线 master `4fb49d7`（VERSION 5.56.0）。
> 范围：`tests/qlmc_test.py` 补登一条差分夹具、`docs/06-status.md` 与
> `docs/reports/STAGE0-UCORE-REPORT.md` 的 `run_native_tests` 口径同步、`check_docs` 数字
> 写法修正。**未改 `VERSION` / `bootstrap/` / `std/` / 编译器**；未 push。
> 复跑日志：`/tmp/ch2/`（会话临时目录；命令与原始输出抄在下面）。

## 0. 结论

| 项 | 改前（4fb49d7） | 改后（chore2） |
|---|---|---|
| `check_cases.py --strict --max-gap 108` | rc=1，109 个缺口 > 108 | **rc=0，108 <= 108（RATCHET PASS）** |
| CASES 条目 | 257（真差分 254 / qlmc-only 3） | 258（真差分 255 / qlmc-only 3） |
| `run_native_tests.sh` 台账口径 | 166 通过 / 3 失败 | **169 通过 / 0 失败**（证据 `docs/reports/STAGE0-CFIX-REPORT.md`） |
| `check_docs.py` | rc=1（base 遗留：`docs/reports/STAGE0-CFIX-REPORT.md` 含 `PASS=` 写法） | **rc=0** |
| `check_bad.py --jobs 1` | — | **rc=0**：102 个负向夹具两侧都按预期拒绝，36 条两侧正文逐字相同 |

## 1. 109 的来源（实测）

```bash
python3 tools/dev/check_cases.py --strict --max-gap 108   # rc=1
```

关键输出（改前）：

```text
检查 361 个夹具的注册情况（scope=all）…
  CASES 条目 257 个（真差分 254 / qlmc-only 3）；缺失 0 个
...
FAIL：109 个可执行夹具未进真差分级
...
[仅 qlmc（无 stage-0 基线）] 9 项
  ...
  - tests/a64_str2int.qma  <- tests/a64_str2int_test.py:L58
```

与预期一致：`tests/a64_str2int.qma`（A64 块 5 的 `RT_STR2INT` 夹具）被
`tests/a64_str2int_test.py` 引用，但没进 `tests/qlmc_test.py` 的 `CASES`。

## 2. 新夹具是真差分（先验后登）

### 2.1 stage-0 native ↔ qlmc ELF（题面指定的命令）

```bash
python3 tools/stage0/qlm_cli.py build tests/a64_str2int.qma --target native -o /tmp/ch2/s0_native
/tmp/ch2/s0_native
wine /tmp/ch2/qlmc.exe build tests/a64_str2int.qma --target elf -o /tmp/ch2/q_elf
/tmp/ch2/q_elf
```

stage-0 构建：rc=0（`22196 字节, target=native`）；qlmc ELF 构建：rc=0
（`8734 字节, 子集 S12`）。两侧 `stdout` 逐字节相同（11 行），`stderr`
都是空，rc 都是 0：

```text
0 0 5 7 12 -12 9223372036854775807 -9223372036854775807
922337203685477580 -987654 ok
```

### 2.2 CASES 的真实运行形态（PE 对拍）也成立

`CASES` 跑的是 stage-0 `--target win` 与 qlmc 默认（PE），Linux 上经 wine。
按 harness 同款三步实测：

```text
stage-0 PE: 34816 字节 machine=0x8664 magic=0x20B（PE32+ AMD64）
qlmc      :  9216 字节 machine=0x8664 magic=0x20B（PE32+ AMD64）
stdout compare: same
stderr compare: norm_same（唯一差异是 wine 的
  "error: XDG_RUNTIME_DIR is invalid or not set..." 噪声行，
  qlm_diag_norm 归一化后为空；两侧程序本身 stderr 都为空）
```

### 2.3 7 个阶段的全等（附带证据）

夹具用 `args()[0]` 选阶段；逐阶段用 argv 跑 stage-0 native 与 qlmc ELF：

```text
legal      s0rc=0  qrc=0  stdout=SAME stderr=SAME
bad-lit    s0rc=1  qrc=1  stdout=SAME stderr=SAME
bad-rt     s0rc=1  qrc=1  stdout=SAME stderr=SAME
min        s0rc=1  qrc=1  stdout=SAME stderr=SAME
overflow   s0rc=1  qrc=1  stdout=SAME stderr=SAME
empty      s0rc=1  qrc=1  stdout=SAME stderr=SAME
sign-only  s0rc=1  qrc=1  stdout=SAME stderr=SAME
```

### 2.4 ELF 派生档（`elf_diff.py` 从 CASES 取用例）

```text
[PASS] a64_str2int: 逐字节一致（86 字节, rc=0）
----------------------------------------------------
1 例通过 / 0 SKIP / 0 KNOWN-RED / 0 FAIL（用例 1/258）
```

（计数行原文含 `PASS=` 形态，按 `check_docs` 单一来源规则改写成中文计数。）

**判定**：stage-0 与 qlmc 两侧都能产出各自目标的合法产物、stdout/rc 逐字节
相同、7 个阶段全等 → 登记为**真差分 2 元组**，不是 qlmc-only。

## 3. 改动（4 个文件）

1. **`tests/qlmc_test.py`**：`CASES` 末尾**只追加**一条
   `("a64_str2int", "tests/a64_str2int.qma")` 与说明注释（为什么 2 元组、
   CASES 只跑无参合法阶段、7 阶段矩阵归 `tests/a64_str2int_test.py`）。
   既有条目一行未动。
2. **`docs/06-status.md`**：`stage-0 对等` 行 166 通过 / 3 失败 →
   **169 通过 / 0 失败**，注明 UCORE 交付时口径 + cfix2 收口 +
   证据 `docs/reports/STAGE0-CFIX-REPORT.md`。
3. **`docs/reports/STAGE0-UCORE-REPORT.md`**：
   * `run_native_tests.sh` 行改为当前口径 **169 项 PASS / 0 FAIL**
     （括注交付时为 166 项 PASS / 3 FAIL 与证据）；
   * 3 条历史红项标题加**（已修）**，并补 cfix2 `6bd30e6` 的修法与 169/0
     证据；
   * §4 边界第 6 条（C 后端 `gen_parfor` 7 元解包 bug）注明 cfix2 已修；
   * `check_cases` 行补注「v5.56 补登 `a64_str2int` 后仍 108」。
4. **`docs/reports/STAGE0-CFIX-REPORT.md`**（base 遗留，超出 task 写面的必要修正）：
   该文件在 `4fb49d7` 里把两个计数按「PASS=数字」的形态原样贴出，`check_docs.py`
   因此对**整仓**判红（与本次改动无关）。master 后来的 `2318752`
   （`docs(gate): … 数字写法符合单一来源门禁`）已对同一文件做过 5 处
   纯写法替换。本工作树按**同一份 diff** 同步：只把等号计数改成
   「通过 N 项 失败 M 项」，**数字一个未改**。

## 4. 门禁实测（本工作树真实输出）

### 4.1 `check_cases.py --strict --max-gap 108` → 退出码 0

```text
检查 361 个夹具的注册情况（scope=all）…
  CASES 条目 258 个（真差分 255 / qlmc-only 3）；缺失 0 个
...
tests/*.qma：244 个（可执行 244 / 依赖模块 0）
  已注册（CASES 真差分）     143
  ...
RATCHET PASS：108 个已知缺口 <= 基线 108（没有新增；--strict 不带 --max-gap 会判红）
```

### 4.2 `check_docs.py` → 退出码 0

```text
检查 707 个 Markdown 文件 …
--------------------------------------------------------
PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源
```

### 4.3 `check_bad.py --jobs 1` → 退出码 0

```text
扫描 102 个负向用例（tests/bad/）…
--------------------------------------------------------
PASS：102 个负向用例全部在两侧按预期编不过（其中 36 个两侧正文逐字相同，已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
```

**环境噪声（如实记录）**：默认 `--jobs 8` 在本机 wine 上不稳定。用
**stage-0 冷编的** `build/qlmc.exe` 并行跑时，每轮有 1–6 条随机报
`qlmc: 打不开 Quelmara.toml（文件存在但读取失败）`（偶有
`quelmara: read_text() failed (fail-fast)`），于是被当成
`NEGATIVE_BOTH_SIDES` 登记失效：

```text
FAIL：6 条 NEGATIVE_BOTH_SIDES 登记已失效（棘轮：修好/改措辞就删条目）：
  - tests/bad/...  | stage0='<正确诊断>'  qlmc='qlmc: 打不开 Quelmara.toml（文件存在但读取失败）'
```

复现与定位：

* 跑一次就复现、每次红的条目不同（不是稳定的语义分叉）；
* 同一二进制**串行** 20 次 0 失败；**8 个并发** wine 进程跑同一条负向夹具，
  8 次里有 1–3 次报上面的文件读失败；`strace` 显示 `newfstatat` 本身返回 0，
  失败发生在 qlmc 运行期对配置读取结果的判断上；
* 同一份源码用 **qlmc 自举出的 stage-1** `build/qlmc.exe`（1.5 MB）跑默认
  `--jobs 8` → 退出码 0（本机 3 轮 × 8 并发压测 0 失败）；stage-0 冷编产物
  为 10.6 MB。CI 的 `build/qlmc.exe` 也是 stage-0 冷编（`ci.yml` 的
  「stage-0 → PE」步骤），但 CI 的 check_bad 在 Windows 原生跑，没有 wine 层；
* 结论：这是 **stage-0 冷编大产物 + wine 并发**的环境/产物规模噪声，**不是**
  负向用例的语义问题，也与本分支改动无关（本分支只加 CASES 元组 + 文档）。
  确定性口径用 `--jobs 1`；如实登记，不把它写成绿。

## 5. 未做到 / 边界（如实）

1. **没有重跑 `run_native_tests.sh` 全量**。169/0 引用 `docs/reports/STAGE0-CFIX-REPORT.md`
   §4.2 的实测（cfix2 提交 `6bd30e6`；本工作树基线 `4fb49d7` 就是它的合并
   提交，`tools/stage0/qlm.py` 含该修复）。没有在 chore2 里编造新数字。
2. **没有跑 `tests/qlmc_test.py` 全量**（258 例过 wine，成本高）。对新增的
   这一条按 harness 同款判据逐项复现：两侧 PE 结构、stdout、归一化 stderr、
   rc，另加 ELF 差分与 7 阶段矩阵。
3. **`check_bad` 默认并行在 wine 下有 §4.3 的噪声**；`--jobs 1` 是确定性结果。
4. 只改文档的**口径与数字写法**，不改任何实测数字；`docs/reports/STAGE0-CFIX-REPORT.md`
   的写法同步与 master `2318752` 完全一致（该提交不在本树 base 上）。
5. 未改 `VERSION`（5.56.0）、未改 `bootstrap/`、`std/`、编译器源码，未 push。

## 6. 复跑清单

```bash
cd /root/Quelmara/wt-chore2

# 差分夹具（stage-0 native vs qlmc ELF）
python3 tools/stage0/qlm_cli.py build tests/a64_str2int.qma --target native -o /tmp/ch2/s0_native
/tmp/ch2/s0_native
wine /tmp/ch2/qlmc.exe build tests/a64_str2int.qma --target elf -o /tmp/ch2/q_elf
/tmp/ch2/q_elf
python3 tests/elf_diff.py a64_str2int     # 需 build/qlmc.exe

# 三条门禁
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_docs.py
python3 tools/dev/check_bad.py --jobs 1
```
