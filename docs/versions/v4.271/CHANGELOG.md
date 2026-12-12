# v4.271 — 把两条"该进门禁但没进"的东西变成门禁

- 日期：2026-12-12
- 版本：v4.271（base `f2ae5bb` = v4.269）
- 任务：**不加新功能，只补防线**。本版只有两件事：给 v4.267 的
  `_builtin_arity` 表加一致性门禁；把 `tests/elf_diff.py` 接进 CI。
- 影响面：新增 `tools/dev/check_builtin_arity.py`；改
  `.github/workflows/ci.yml`、`tests/elf_diff.py`；本文件。

> 为什么单开一版做这个：v4.267 建 `_builtin_arity` 表时在函数头写了
> 「新增内建必须在这里加一行」—— **那正是 v4.256 §7.58 的教训重演现场**
> （v4.254/v4.255 的 CHANGELOG 也都写过"值得加门禁"，然后同类缺陷又发生）。
> 纪律不写进门禁就会重犯。这一版把这两条口子堵上。

---

## 1) `_builtin_arity` ↔ 内建分派表 一致性门禁

### 新增 `tools/dev/check_builtin_arity.py`

**判据**（六条，全部可执行）：

1. **分派名字集合**：扫 `DISPATCH_FNS = {_lower_builtin, _lower_simd_extra,
   _lower_fs_builtin}` 里每个 `bn == "..."`（`||` 连写逐个拆）。
   *为什么是三个函数*：`_lower_simd_extra` / `_lower_fs_builtin` 是为压
   `_lower_builtin` 的 416 帧上限而抽出的**分派辅助**。只看 `_lower_builtin`
   会把 17 个 SIMD/fs 内建误判成"漏"。
2. **表项名字集合**：扫 `_builtin_arity` 的 `bn == "..."`。
3. **两个差集都是 FAIL**：
   * 分派有、表没有 → **漏校验**（逐个点名）；
   * 表有、分派没有 → **表项过期**（改名/删内建后没删表）。
4. **豁免名单带自检**（23 项，防止名单变成藏缺口的黑洞）：
   * 豁免项**真的**出现在表里 → FAIL（两边都管 = 没定论）；
   * 豁免项在分派里**不存在** → FAIL（过期的豁免 = 名单腐化）。
5. **接线自检**：`_lower_builtin` 里必须真的调用
   `_check_builtin_arity(fc, nd, bn)` —— 否则表是死的（校验根本没跑）。
6. **防漂移自检**：任何顶层函数里出现 `bn == "..."`，却既不在
   `DISPATCH_FNS` 里也不是 `_builtin_arity` → FAIL（新增分派函数没登记，
   否则它分派的内建整组逃过本门禁）。

**豁免的 23 项与理由**（都写在脚本注释里，逐条）：

| 类别 | 个数 | 理由 |
|---|---:|---|
| SIMD 16 件（`xmm_load/store/mov/pxor`、`aesenc/aesenclast`、`pclmulqdq`、`pshufb`、`pand/por`、`ps*`×6） | 16 | 校验在 `_bi_xmm_*` 里，且比"个数"更严（还要求槽号是**字面量** E_NUM），不能并进只数个数的表 |
| `syscall` | 1 | 1..6 个变长实参，自带范围检查 |
| `cores` / `spin_hint` | 2 | stage-0 **接受**多余实参（v4.267 实测），qlmc 若拒绝就是**反向**新分叉 |
| `args` / `_qlm_argc` / `_qlm_argv_at` / `_qlm_interp_str` | 4 | 内部/预置内建（`args` 已有"不接受实参"检查） |

### HEAD 上实测

```
$ python3 tools/dev/check_builtin_arity.py
=== 内建实参个数门禁：PASS（分派 91 个内建，表 68 项，豁免 23 项）===
分派函数各自：_lower_builtin=77  _lower_simd_extra=14  _lower_fs_builtin=3
```

### 反向验证（**必须实测**：工具抓不到问题就是废的）

手工从 `_builtin_arity` 里删掉 `|| bn == "tcp_recv"` 后：

```
=== 内建实参个数门禁：FAIL ===
  [FAIL] 分派里有、`_builtin_arity` 表里没有（漏校验，少给实参时编译器会自己崩）：tcp_recv
rc=1
```

`git checkout` 恢复后回到 PASS / rc=0（已核对恢复后工作树无差异）。

### 永久自测：`--self-test`

手工验证只能做一次；为了让**以后**改这个脚本的人也放心，工具自带
`--self-test`：在内存里伪造三种回归，全部必须被抓到：

```
$ python3 tools/dev/check_builtin_arity.py --self-test
  [PASS] 基线源码 PASS
  [PASS] 删掉表项 tcp_recv：被判 FAIL 且点名 tcp_recv
  [PASS] 表里塞死项：被判 FAIL 且点名 no_such_builtin_zzz
  [PASS] 断掉接线调用：被判 FAIL 且点名 _check_builtin_arity
=== 自测：PASS=4 FAIL=0 ===
```

### 接进 CI

`ci.yml` 的 **linux 与 windows 两个 job** 的"门禁"步骤各加一行
`python tools/dev/check_builtin_arity.py`（紧跟 `check_cases.py --strict`）。

---

## 2) `tests/elf_diff.py` 接进 CI

### 背景

v4.260 的侦察结论：`tests/elf_diff.py` **零调用点** —— 全仓没有任何
yml/sh/py 调用它。于是 **ELF 侧的运行时差分在 CI 里一直缺席**，而 PE 侧有
`qlmc_test.py`。"进 CASES 就有 ELF 覆盖"是错的。

### 先修它的两个自身缺陷

**(a) 用例抽取会抓到"幽灵用例"。**
旧实现 `re.findall(r'\("([^"]+)",\s*"([^"]+)"\)', 整份 qlmc_test.py)`：
* `"fs_mkdir_extra": '... print(fs_mkdir("a", "b")) ...'` —— **字符串字面量里**
  的二元组被当成用例；
* `for j in ("1", "4")` —— 普通代码也被当成用例。

实测凭空多出 `a` / `1` 两个 `[SKIP] 文件不存在` 用例（SKIP 从 3 降到 1 就是
修掉这两个 + s12_ffi 保留）。
现在只从 **`CASES = [...]` 块**里抓，并对"块内像用例但不是二元组写法"的行
打 **WARN**（那类条目会被静默漏掉 —— 与 `check_cases.py` 同一条纪律）。

**(b) 已知红要显式、带理由、带棘轮。**
新增 `KNOWN_RED` 清单（用例名 → 原因 + 登记章节），CI 用
`--allow-known-red`：

| 用例 | 原因 | 登记 |
|---|---|---|
| `s22_f64print` | qlmc ELF 没有运行时 `strtod`：有效数字 >16 位 / 次正规 / 溢出档的 f64 字面量编译期算不出 IEEE 位模式；stage-0 native 有运行时解析 → 能力分叉 | `07-gaps §4.6b` |
| `tcp_connect_fail` | qlmc 的 `--target elf` **没有网络能力**：`tcp_connect` 撞 v4.236 IAT 门禁、编译期拒绝（槽 19 = WSAStartup）；stage-0 native 有 POSIX 分支 → 能力分叉 | `07-gaps §7.61`（v4.262 夹具头也登记过） |

**棘轮**：若某个已知红**通过**了 → 记 `[FIXED]` 并 **FAIL**，要求更新清单。
否则这份清单迟早烂成"藏缺口的黑洞"（v4.256 §7.58 同源教训）。
不带 `--allow-known-red` 时（本地手动跑）这两条仍记为普通 FAIL，提醒现状。

### CI 放置：**新增独立 job `elfdiff`**（不是塞进 `linux`）

判据来自实测，不是偏好：

1. **`linux` job 从来不构建 qlmc**（它跑的全是 stage-0 轨道用例），而 ELF 差分
   必须有一份 **qlmc 的 PE 产物**当"另一侧"；
2. **`linux` job 默认没有 wine**（RT 步骤 `if: env.RT_TESTS == '1'`，
   且默认 `RT_TESTS: "0"` → 整步跳过）；而 qlmc 只有 PE 产物，跑它必须 wine；
3. 成本实测：qlmc 冷编 **4m57s** + elf_diff **3m29s**（本地；CI runner 更慢），
   再加上装 wine 约 1–2 分钟 → 往已经塞满、`timeout-minutes: 30` 的 `linux`
   job 里加 **+10 分钟以上**有超时风险，且失败归因会混在一起。

所以新增 `elfdiff` job（`runs-on: ubuntu-latest`, `timeout-minutes: 30`）：
checkout → setup-python → 装 wine（**装不上就 `::error::` 失败，不静默跳过**）
→ `stage-0 build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe`
→ `python tests/elf_diff.py --allow-known-red`。

并行执行，不占 `linux` 的预算；红了直接指向 ELF 差分。

### 实测（本机，v4.269 编译器 + 修好的 elf_diff）

```
$ python3 tests/elf_diff.py --allow-known-red
...
PASS=102 SKIP=1 KNOWN-RED=2 FAIL=0（用例 105/105）
rc=0     # 耗时 3m29s
```

`SKIP=1` 是 `s12_ffi`（`@ffi` 在 ELF 上声明期硬失败，两侧都编不出）。

---

## 验证汇总

| 项 | 结果 |
|---|---|
| `check_builtin_arity.py` 在 HEAD | **PASS**（91 分派 / 68 表项 / 23 豁免） |
| 反向验证（删 `tcp_recv`） | **FAIL 并点名 `tcp_recv`**；恢复后 PASS（已核对工作树） |
| `--self-test`（伪造 3 种回归 + 基线） | **PASS=4 FAIL=0** |
| `ci.yml` YAML 解析 | PyYAML `safe_load` 通过；jobs = linux / **elfdiff** / windows / perf |
| 两个 job 的门禁步骤 | 均含 `check_builtin_arity.py` |
| `python3 tests/elf_diff.py --allow-known-red` | **rc=0**（PASS=102 SKIP=1 KNOWN-RED=2 FAIL=0） |
| `elf_diff --list` | 105 条，**无幽灵用例**，两条已知红有标记 |
| `check_names` / `check_origin` / `check_cases` | PASS |
| `check_docs` | **唯一红项是"版本号同源"**（`qlm_cli.py` VERSION=4.269 vs 新目录 v4.271）；按 v4.260 `9b6f337`→`bf5df06` 的先例，留给随后的 docs/VERSION 提交（本版禁令不动 `VERSION`/`qlm_cli.py`） |

## 风险 / 未解

1. **wine 安装可能失败**：`elfdiff` job 选择**硬失败**而不是跳过 —— 一个被
   跳过的门禁等于没有。若 GitHub runner 上确实装不上，需要换安装源或改用
   自建 runner，**不要**把它改成静默跳过。
2. **CI 分钟数**：`elfdiff` 是新增 job（约 10–18 分钟）。若成本不可接受，
   可以改成在 `linux` job 内跑并上调 `timeout-minutes`，代价是归因变模糊。
3. **已知红清单是人工维护的**：棘轮只能保证"通过了会被发现"，不能保证
   "新红被及时登记" —— 新红会直接 FAIL，这是对的。
4. `CASES` 非二元组写法目前只打 WARN（不阻断）。若要更严，可以在
   `check_cases.py` 里对 CASES 块做同样的行数一致性检查（下一版可做）。
