# DIAG-NORMALIZE-R7 —— 诊断出口批量规范化（R7-b 门禁盲区）

- 工作树：`/root/Quelmara/wt-r7b`（分支 **`r7-b`**，从 master `15e18bac` / v5.71.0 起）
- 基线编译器：`build/qlmc.exe` md5 **`79e867f8f084d31adab849a1e8bdb60a`**（只读，未改动）
- 本轮产物编译器：`build/s2.exe` md5 **`79e867f8f084d31adab849a1e8bdb60a`**
  （s1 = s2 = s3，**自举不动点成立**；本轮**没有改编译器源码**，见 §3）
- 纪律：**未改** VERSION / RELEASE.md / CHANGELOG / bench 基准源码；**未** push、未合 master、
  未打 tag；未碰主工作树与 `wt-r7a` / `wt-r7c`
- 平台：Linux x86-64（24 核）；`wine-10.0`；`qemu-aarch64`

---

## 0. 结论（TL;DR）

| # | 条目 | 状态 | 证据 |
|---|---|---|---|
| §1 | 85 处诊断出口**逐条分类**（语法错 74 / stage-0 更宽松 3 / 平台词法 4 / 已对齐 14） | ✅ 机器可读表落进 `check_parse_diag_prefix.py` | §1 表 |
| §2 | **核心发现**：8 处 `qlmc: line` 出口里 **4 条正文与 stage-0 逐字相同**，其中 `substr_utf8_cut` **从来没进过** `NEGATIVE_BOTH_SIDES` | ✅ 新增 **9 条**登记（46 → 55） | §2 |
| §3 | **77 处 `_fail` 没有一处能靠"改出口"进两侧同文** —— 收益为 0 | ✅ 结论（**不改编译器**） | §3 |
| §4 | `check_parse_diag_prefix --strict` 改成三条可执行不变量并**接进 `gate_all.py` aux 第 12 项** | ✅ 全绿 | §4 |
| §5 | 硬性验收（自举 / qlmc_test / check_bad / check_cases / check_docs / A64） | ✅ 全绿 | §5 |

**一句话**：本轮的收益不在"改 77 处出口"，而在**两句门禁口径**——
`norm()` 只剥一层前缀，把**逐字相同**的诊断判成不同文；
把它改成按白名单"剥到稳定"之后，`NEGATIVE_BOTH_SIDES` 一次多出 9 条，
`check_bad` 的"两侧同文"从 46 → **55**、单侧分叉仍是 **0**。

---

## 1. 分类表（§1 交付物）

口径：`python3 tools/dev/check_parse_diag_prefix.py --list` 导出 85 处出口
（`_fail` 77 + `eprint("qlmc: line …")` 8），逐条按**它对应的 stage-0 行为**分类。
这张表同时是**门禁的一部分**（`SYNTAX` / `LENIENT` / `PLATFORM` / `_PARSE_DIAG_ALIGNED`
四张 dict，键 = 行号），理由写在代码里，不靠记忆。

### 1.1 语法错（74 处）：**改了也进不了两侧同文**

对应机制是 stage-0 的**同步校验**：

```python
# tools/stage0/qlm.py:1370
def eat(self, kind, val=None):
    if self.at(kind, val):
        return self.next()
    t = self.peek()
    raise SyntaxError(f"line {t.line}: 期望 {val or kind}，得到 {t.val!r}")
```

于是同一份源码在两侧是：

| 源码 | stage-0 | qlmc | 同文？ |
|---|---|---|---|
| `let 3 = 1` | `line 1: 期望 NAME，得到 3` | `qlmc: line 1: let 后期望变量名` | ❌ |
| `struct S { x: A }`（A 未声明） | `未声明的结构体 A`（无行号） | `qlmc: line N: 未知类型 A` | ❌ |
| `const A = B`（B 未声明） | `line N: const A 的算术引用了未声明的 'B'（const 按声明序求值）` | `qlmc: line N: const 初值只能引用**已定义**的常量（按声明序求值）` | ❌ |

**这一类占 87%**，它们每一处都是"期望某个记号、得到另一个记号"的解析器同步校验。
把它们改成 `_err_line` 只是把 `qlmc: line N:` 换成 `error: line N:` ——
**用户可见首行前缀变了、正文一个字也没靠近 stage-0**，收益 0、风险是改坏现有文本。

> 有 **4 个**"期望 X"形态**确实**可以逐字对齐 —— `嵌套层次过深` / `括号没有闭合`
> （v5.65/v5.66）、`裸 {} 语句块`（v5.71）、`函数重复定义 f`（v5.13）。
> 它们**早就**改成 `_err_line` 并登记了。这正说明"可对齐的那批已经改完"，
> 剩下的 74 条不是"还没改"，而是"改不了"。

### 1.2 stage-0 更宽松（3 处）：**两侧根本不会有同一条诊断**

| 行 | qlmc 正文 | stage-0 行为 |
|---|---|---|
| 2569 | `暂不支持 64 位无符号类型 u64` | **rc=0 编过**（`u64` 当 `int`） |
| 2572 | `暂不支持 32 位浮点类型 f32` | **rc=0 编过**（stage-0 有真 f32） |
| 6688 | `@ffi 后面必须紧跟 fn 声明` | 正文完全不同（`期望 fn，得到 …`） |

这三处改出口 = 给一条"另一侧不会出现的诊断"换前缀，**不可能进 `NEGATIVE_BOTH_SIDES`**。
（本轮没有把它们改成"stage-0 也拒绝"——那是**语义**变更，超出诊断规范化范围。）

### 1.3 平台 / 词法专用（4 处）：只有一侧会走到

| 行 | 正文 | 为什么不可对齐 |
|---|---|---|
| 578 | `字符串插值缺少右花括号` | stage-0 **支持**插值字符串，不会报这条 |
| 583 | `插值表达式为空` | 同上 |
| 614 | `插值字符串缺少右引号` | 同上 |
| 927 | `插值字符串 f"…" 尚未在 qlmc 上实现` | 同上（这是 qlmc 的"缺特性"诊断） |

### 1.4 **已对齐（14 处）**：本来就同文，只是门禁看不见

| 行 | 出口 | 正文 | 什么时候改的 |
|---|---|---|---|
| 832 / 878 | `_err_line` | 嵌套层次过深 / 括号没有闭合 | v5.65 / v5.66 |
| 1813 | `_err_line` | `@ffi 函数 'x' 的形参 'p' 类型是 str——…` | v5.9 |
| 1984 / 2004 / 2035 | `_err_line` | 泛型模板体 / 实参约束 | v5.9 |
| 5148 | `_err_line` | 裸 `{}` 语句块 | v5.71 |
| 5725 | `_err_line` | 泛型函数用了未知约束 | v5.9 |
| 5820 | `_err_line` | `函数重复定义 f` | v5.13 |
| 13559 | `_err_line` | `str` 与 `int` 混用 | v5.55 |
| **996** | `qlmc: line` | `0x 后面缺少数字` | **R7-b 核实** |
| **1144** | `qlmc: line` | `字符串未闭合` | **R7-b 核实** |
| **1239** | `qlmc: line` | `非法字符 '$'` | **R7-b 核实** |
| **3826** | `qlmc: line` | `substr 切在多字节 UTF-8 字符中间（字节 a..b），…` | **R7-b 核实（v4.323 就有，但从未登记）** |

### 1.5 分类规模一览

| 类别 | 处数 | 能进 `NEGATIVE_BOTH_SIDES` 吗 |
|---|---|---|
| 语法错 | **74** | ❌ 结构性不可对齐（stage-0 是 `期望 X，得到 Y`） |
| stage-0 更宽松 | **3** | ❌ 另一侧没有拒绝点 |
| 平台 / 词法专用 | **4** | ❌ 另一侧支持该特性 |
| 已对齐 | **14** | ✅ **已全部登记**（10 条 `_err_line` + 4 条 `qlmc: line`） |
| 合计 | **95** = 85 个出口 + 10 个 `_err_line` | — |

> 门禁的"类型化覆盖"要求 `74 + 3 + 4 + 14 = 95` 与扫描结果**不重不漏**：
> 新增任何出口而不分类，`--strict` 立刻红（`DIAG_UNCLASSIFIED`）。

---

## 2. 核心发现：门禁口径把"逐字相同"的诊断判成了不同文

### 2.1 盲区的真实形状

v5.71 的描述是对的，但**低估了范围**。两侧的首行前缀层数本来就不一样：

```
stage-0（词法诊断） : [qlm] 编译错误：line 12, col 11: 字符串未闭合      ← 1 层
qlmc（eprint 出口） : error: qlmc: line 12, col 11: 字符串未闭合          ← 2 层
stage-0（注解诊断） : [qlm] 编译错误：error: line 4: 类型不匹配：…       ← 2 层！
qlmc（_err_line）   : error: line 4: 类型不匹配：…                        ← 1 层！
```

`norm()` / `neg_msg_body()` 只剥**一层**，于是：

| 组合 | 剥一层后 stage-0 | 剥一层后 qlmc | 判定 |
|---|---|---|---|
| `_err_line` ↔ stage-0 一层 | `line N: msg` | `line N: msg` | ✅ 同文 |
| `qlmc: line` ↔ stage-0 一层 | `line N, col C: msg` | `qlmc: line N, col C: msg` | ❌ **假分叉** |
| `_err_line` ↔ stage-0 两层（`error:` 在内） | `error: line N: msg` | `line N: msg` | ❌ **假分叉** |

**两边都在产生假分叉**（第三种是 stage-0 侧的 `type_annot_*` 带一层 `error: `）。

### 2.2 修法：按显式白名单**剥到稳定**（不是放宽判据）

`tools/dev/check_bad.py` 与 `tests/qlmc_test.py` 同步改（后者是**有意**的复制品）：

```python
DIAG_PREFIXES = ("[qlm] 编译错误：", "[qlm] 编译错误:", "[qlm] ",
                 "error: ", "qlmc: ")
for _ in range(len(DIAG_PREFIXES) + 1):      # 有界，防环
    for pre in DIAG_PREFIXES:
        if last.startswith(pre):
            last = last[len(pre):].strip()
            break
    else:
        break
for pre in ("qlmc: ", "error: "):            # 约束②：剥完不许残留
    assert not last.startswith(pre)
```

三条约束（lead 定的口径，别再"简化"回去）：

1. **白名单显式**：只剥已知的 CLI 前缀字面量；**不用** `\w+: ` 这类宽松正则
   （那会把 `note: ` 与正文里的冒号一起吞掉，把判据掏空）。
2. **残留断言**：剥完仍以 `qlmc: ` / `error: ` 开头 → `AssertionError`（有 = 出口又多长了一层，
   必须有人同步）。这同时防"无限剥"。
3. **两侧同步**：`tests/qlmc_test.py` 的 `neg_msg_body()` 不能 import 门禁脚本，
   所以是复制品；`check_bad --self-test` 用 `ast` 把两边的白名单**逐项对拍**（漂移即红）。

**判据没有放宽**：剥前缀**不产生任何可比内容**——剥完仍要求两侧正文**逐字相同**
（含行号、含列号）。改的是"剥几层"这个**实现细节**，不是"要不要同文"这个判据。

### 2.3 收益（实测）

| 指标 | 修前 | 修后 |
|---|---|---|
| `check_bad` 两侧正文逐字相同 | 46 | **55**（+9） |
| `check_bad` 单侧分叉 | 0 | **0**（没有把分叉洗绿） |
| 夹具总数 | 115 | **118**（+3 个 lex_* 夹具） |
| qlmc 侧诊断残留 `qlmc: line` 的夹具 | 56 | **52**（减少的正是新登记的 4 条） |

新增的 9 条 `NEGATIVE_BOTH_SIDES`：

| 夹具 | 正文（去前缀后） | 说明 |
|---|---|---|
| `substr_utf8_cut.qma` | `line 7: substr 切在多字节 UTF-8 字符中间（字节 0..1），字符级切片请用 std/utf8` | **v4.323 就有，从来没登记** |
| `lex_unclosed_str.qma`（新） | `line 12, col 11: 字符串未闭合` | 列号 |
| `lex_bad_char.qma`（新） | `line 9, col 5: 非法字符 '$'` | 列号 |
| `lex_hex_nodigit.qma`（新） | `line 8, col 11: 0x 后面缺少数字` | 列号（**含 tab 缩进**也验过：`line 2, col 8`） |
| `scope_leak_forvar.qma` | `未定义变量 i` | 旧口径下 qlmc 侧带 `qlmc: `，判成不同文 |
| `scope_leak_if.qma` | `未定义变量 x` | 同上 |
| `scope_leak_while.qma` | `未定义变量 y` | 同上 |
| `type_annot_mismatch.qma` | `line 4: 类型不匹配：注解为 int，实际为 str（\`let x: int = ...\`）` | 旧口径下 **stage-0** 侧带 `error: ` |
| `type_annot_array_mismatch.qma` | `line 4: 类型不匹配：注解为 [2]f64，实际为 array（\`let a: [2]f64 = ...\`）` | 同上 |

> 后 5 条修改**之前**就已经两侧逐字相同：它们不是"本轮修好的"，而是
> **"本轮才被门禁看见的"**。这正是 §0 那句话的意思 —— 收益在口径，不在改代码。

---

## 3. 为什么没改那 77 处 `_fail`（本轮最重要的判断）

lead 的任务书要求"只改第 1 步认定'有对应'的那一类"。分类后发现那一类是**空的**：

| 候选 | 逐条核对的结果 |
|---|---|
| `函数重复定义`（5820） | **已经是** `_err_line`（v5.13） |
| `裸 {}`（5148） | **已经是** `_err_line`（v5.71） |
| 嵌套/括号（832/878） | **已经是** `_err_line`（v5.65/v5.66） |
| 泛型约束（1984/2004/2035/5725）、@ffi 形参（1813） | **已经是** `_err_line`（v5.9） |
| `str`/`int` 混用（13559） | **已经是** `_err_line`（v5.55） |

也就是说：**"能把 `_fail` 换成 `_err_line` 就对齐"的实例，历史上每一个都已经被单独修过了**；
剩下的 74 条 `_fail` 没有 stage-0 对应物（§1.1）。

所以本轮的处置是（与 v5.71 报告 §4.3 的口径一致，但换成了**可执行**的形式）：

- **不改**编译器（本轮 `bootstrap/qlmc/qlmc.qma` 一个字节都没动，s1 = s2 = 基线 md5 就是证据）；
- **把分类落成门禁数据**（谁再想"批量换前缀"，先看这张表为什么没用）；
- **把真正错的那半句（`norm()`）修掉**（§2），并补 3 个带列号的词法夹具。

> 留给后续的批次（如果将来有人要做）：§1.1 的 74 条要"能对齐"，必须**改 stage-0 的措辞**
> 去匹配 qlmc（`期望 NAME，得到 3` → `let 后期望变量名`）。那不是诊断规范化，
> 是**重写 stage-0 的解析器诊断体系**，且会让 stage-0 的 264 处 `SyntaxError` 失去统一规则。
> 本报告**不建议**做；如果做，应单独立项并给出"参考实现的诊断质量"判据。

---

## 4. 接门禁（§4 交付物）

### 4.1 `--strict` 的三条不变量（不是"清单为空即红"）

| # | 不变量 | 失败的码 |
|---|---|---|
| 1 | **棘轮**：`_fail` + `qlmc: line` 的条数**只能减、不能增**（基数 85，v5.71） | `DIAG_RATCHET` |
| 2 | **登记不得过期**：`_PARSE_DIAG_ALIGNED` 每条必须仍产出**登记时那一种形态**（`_err_line` ↔ `qlmc: line` 互换 = 前缀层数/列号都变了 = 正文结构变了） | `DIAG_ALIGN_STALE` |
| 3 | **类型化覆盖**：`SYNTAX` / `LENIENT` / `PLATFORM` / `_PARSE_DIAG_ALIGNED` 必须**不重不漏**覆盖全部出口；且每条"已对齐"出口都要有夹具在 `NEGATIVE_BOTH_SIDES` 里 | `DIAG_UNCLASSIFIED` / `DIAG_TABLE_STALE` / `DIAG_ALIGN_STALE` |

**为什么不要求清单为空**：74 条结构性不可对齐（§1.1）会让门禁**永久红**。
一个永久红的门禁等于没有门禁——它只会训练人"> 忽略这条"。

### 4.2 自测（11/11）

```
python3 tools/dev/check_parse_diag_prefix.py --self-test
  [PASS] _err_line / _fail / qlmc: line 三类被分开
  [PASS] 定义体与注释不算出口
  [PASS] 分类完整的伪造清单 -> 不判红
  [PASS] 未分类的新 _fail 出口 -> DIAG_UNCLASSIFIED
  [PASS] 生产出口超过棘轮基数 -> DIAG_RATCHET
  [PASS] 已对齐出口悄悄换形态（qlmc_line -> _err_line，丢列号）-> DIAG_ALIGN_STALE
  [PASS] NEGATIVE_BOTH_SIDES 缺夹具 -> DIAG_ALIGN_STALE
  [PASS] 棘轮基数被压低 -> DIAG_RATCHET
  ...
自测：11 PASS / 0 FAIL
```

`check_bad --self-test` 也扩了 5 条（17/17）：两层前缀同文 / 一层前缀同文 /
**不剥正文中间的 `error: `** / **不剥白名单外的 `note: `** / 两侧白名单对拍。

### 4.3 `gate_all.py` 接入

- **aux 层新增第 12 项**：`diag_prefix` = `check_parse_diag_prefix.py --strict`
  （纯静态扫描、不跑编译器、无 wine，实测 **0.40 s**）；
- **主门禁 8 项不变**；feat 6 项不变；默认总项数 **24 → 25**；`--no-feat` 回退 **20 项**（8 + 12）；
- 文件头写清了口径：**`aux 新增第 12 项，主门禁项数不变`**，并特别注明
  "历次报告里的 25 项 = 24 + opt-in 的 perf，与现在的**默认 25 项**是两个不同的 25"。

```
$ python3 tools/dev/gate_all.py --only diag_prefix
[1/1] diag_prefix  诊断出口分类与棘轮（check_parse_diag_prefix --strict） …
        PASS rc=0  退出码=0  耗时=0.40s
```

---

## 5. 硬性验收

| 项 | 命令 | 结果 |
|---|---|---|
| 自举 | `timeout 2400 wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/s1.exe` → s1→s2→s3 | **s1 = s2 = s3 = `79e867f8f084d31adab849a1e8bdb60a`**，`cmp s2 s3` 通过 —— **自举不动点成立** |
| 回归 | `timeout 3600 python3 tests/qlmc_test.py --qlmc build/s2.exe` | **0 FAIL**（rc=0）；`docs/06-status.md` 的 `qlmc_test` 行已由 `gen_status_doc.py --from-log` 刷新（282 → 943，旧快照冻结在 3cf7658） |
| 负向 | `python3 tools/dev/check_bad.py` | **PASS**：118 个夹具 / **55 两侧同文** / **0 单侧分叉** |
| 夹具注册 | `python3 tools/dev/check_cases.py --strict --max-gap 108` | **PASS**：`108 个已知缺口 <= 基线 108`（棘轮；**`--max-gap 108` 未动**） |
| 文档 | `python3 tools/dev/check_docs.py` | **PASS**：882 份 Markdown（索引完整、无过期断言） |
| A64 | `bash tools/dev/run_a64_gates.sh --qlmc build/s2.exe` | **12 PASS / 0 FAIL / 0 SKIP**（127 s；含 a64_exec 302 PASS / 86 SKIP） |
| 新门禁 | `python3 tools/dev/check_parse_diag_prefix.py --strict` | **rc=0**（`--self-test` 11/11） |
| `check_bad` 自测 | `python3 tools/dev/check_bad.py --self-test` | **17 PASS / 0 FAIL**（新增 5 条前缀口径用例） |
| 全套 | `python3 tools/dev/gate_all.py --compiler build/s2.exe --no-feat` | **19 PASS / 1 FAIL / 0 SKIP**（main 8/8 PASS，含 qlmc_test 与 elf_diff）——唯一 FAIL 是 `ledger`：`docs/BACKLOG.md` 因本轮给 `07-gaps` §5.2 加了一行而**行号漂移**（台账按 §7.x 行号记），用 `backlog_gen.py --write` 重生成后 `--check` PASS、`backlog_status` PASS；**重跑 `--only docs,cases,static_words,ledger,ledger_status,status_doc,diag_prefix` = 7/7 PASS** |

> 本轮**只改门禁脚本、夹具与文档**，`bootstrap/qlmc/qlmc.qma` 与 stage-0 **零改动**，
> 所以 s2 与基线 md5 相同、产物逐字节不变 —— 这也是"诊断文本变化不影响运行"的最强证据。

---

## 6. 后续批次（如实记账）

| # | 事项 | 状态 | 入口 |
|---|---|---|---|
| 1 | §1.1 的 74 条语法错若要两侧同文，**必须改 stage-0 的措辞**（`期望 X，得到 Y` → qlmc 的措辞） | ⏸ **不建议做**（会摧毁 stage-0 的统一规则、且是参考实现的诊断质量倒退） | 本报告 §3 |
| 2 | §1.2 的 3 条（`u64` / `f32` / `@ffi` 后置）是**语义**分叉，不是诊断分叉 | ⏸ 应在"语言能力对齐"线处理（`07-gaps.md` §7.74） | §1.2 |
| 3 | §1.3 的 4 条 f-string 诊断在 qlmc 实现插值字符串后自然消失 | ⏸ 依赖特性落地 | §1.3 |
| 4 | `ALIGN_RATCHET` 的基数仍是 v5.71 的 85（本轮**没有新增**生产出口，所以没动）；将来若必须用 `_fail`，要往 `ALIGN_RATCHET` 加一行并写理由 | ✅ 机制就位 | `check_parse_diag_prefix.py` |
| 5 | 分类表按**行号**记，`qlmc.qma` 改动让行号漂移时 `--strict` 会红（`DIAG_TABLE_STALE`）——这是**有意的**：漂移必须被看见 | ✅ 机制就位 | 同上 |
| 6 | `eprint("qlmc: line …")` 里剩下的 4 条（f-string 四连）在特性落地后应改成 `_err_line` | ⏸ 依赖 §6.3 | — |

---

## 7. 证据文件

| 文件 | 内容 |
|---|---|
| `tools/dev/check_parse_diag_prefix.py` | 分类表（4 张 dict）+ 三条不变量 + 11 条自测 |
| `tools/dev/check_bad.py` | `norm()` 剥到稳定（`DIAG_PREFIXES`）+ 5 条自测 |
| `tests/qlmc_test.py` | `neg_msg_body()` 同步口径 + `NEGATIVE_BOTH_SIDES` 46 → 55 |
| `tests/bad/lex_{unclosed_str,bad_char,hex_nodigit}.qma` | 3 个带列号的新夹具 |
| `tools/dev/gate_all.py` | aux 第 12 项 `diag_prefix` |
| `/tmp/r7b/*.log` | 自举 / qlmc_test / check_bad / 门禁的原始日志（未入库） |
