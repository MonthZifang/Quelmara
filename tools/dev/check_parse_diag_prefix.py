#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""编译期诊断「出口前缀」盘点门禁（v5.71，DEFECTS-R6 §4）。

## 为什么需要它（这条门禁本身是一个**门禁盲区**的产物）

Quelmara 的「两侧正文逐字相同」判据靠两张表：`tools/dev/check_bad.py` 的
`norm()` 与 `tests/qlmc_test.py` 的 `neg_msg_body()`。两者都做同一件事：

    取最后一条诊断行 → 去掉**一个** CLI 前缀

    stage-0 前缀：`[qlm] 编译错误：`     （**把行号也一起吃掉**）
    qlmc   前缀：`error: `

于是产生一条**不对称**：

| qlmc 的出口 | 去前缀后的残留 | 能进 `NEGATIVE_BOTH_SIDES` 吗 |
|---|---|---|
| `_err_line`（`error: line N: msg`） | `line N: msg` | ✅ 与 stage-0 的 `line N: msg` 逐字相同 |
| `_fail`（`qlmc: line N: msg`） | `qlmc: line N: msg` | ❌ 永远差一个 `qlmc: ` |
| `eprint("qlmc: line N, col C: msg")` | `qlmc: line N, col C: msg` | ❌ 同上 |

**后果不是"少一条诊断"，而是一整类语言级检查永远无法被差分门禁钉住。**
v5.71 修裸 `{}` 语句块时就一头撞在这上面：第一版用 `_fail`，两侧语义已经
一致、正文也一字不差，`check_bad` 却判"登记失效"——因为残留的 `qlmc: `
让两侧**永远不同文**。v5.9 的 `let` 不可变绑定、v5.13 的 `dup_fn` 都改成
`_err_line` 才登记成功（见 `docs/07-gaps.md` §7.63），但那时只是**逐个函数**
改，口径没有系统化 —— 所以问题又发生了一次。

## 判据（本轮：**提示级**）

扫 `bootstrap/qlmc/qlmc.qma` 里所有"带行号的编译期诊断出口"，按出口分类：

* `ERR_LINE`  —— `_err_line(...)`：**可登记**（正确口径）；
* `QLMC_LINE` —— `eprint("qlmc: line ...")` 一类：**不可登记**；
* `FAIL`      —— `_fail(p, pos, msg)`：`_fail` 自身拼 `qlmc: line N: `，**不可登记**。

本门禁**只统计与列清单**（提示级），不判红。理由写在下面「为什么先不批量改」。

## 为什么先不批量改（这是本文件最重要的一段）

把 9 处 `qlmc: line` 一次性改成 `_err_line`，会同时改掉**用户可见的诊断
首行前缀**（`qlmc: line 3: …` → `error: line 3: …`）。连带影响：

1. `docs/06-status.md` / `docs/07-gaps.md` 里有**按前缀写死的期望文本**，
   文档门禁（`check_docs.py` 的过期断言扫描）会红；
2. 万一某些诊断已经被用户脚本按前缀 grep，那是**可观察行为**的变更；
3. 收益只在"这些诊断将来能登记进 `NEGATIVE_BOTH_SIDES`"——而登记本身还要
   逐条确认 stage-0 给的是**同一句正文**，光改前缀是做不到的。

所以本轮的处置是：**把盲区变成可数的事实**（本门禁 + 报告里的工作表），
批量改出口留作下一轮的独立任务（每条要配夹具 + 两侧同文实测）。

## 用法与判据强度

    python3 tools/dev/check_parse_diag_prefix.py            # 清单（提示级，退出码恒 0）
    python3 tools/dev/check_parse_diag_prefix.py --strict   # 判据级：有 QLMC_LINE/FAIL 即 rc=1
    python3 tools/dev/check_parse_diag_prefix.py --self-test

**默认提示级**（退出码 0）。`--strict` 判三条不变量（本文件 §「判据」）。

## R7-b（v5.72）：分类做完之后的结论，以及 `--strict` 接门禁的口径

本轮把 85 处出口（77 处 `_fail` + 8 处 `eprint("qlmc: line …")`）逐条分了类，
工作表见 `docs/reports/DIAG-NORMALIZE-R7.md` §1。**77 处 `_fail` 里没有一处
能靠"改出口"变成两侧同文**：

| 类别 | 处数 | 形态 | 为什么改了也没用 |
|---|---|---|---|
| 语法错（期望记号 / 未闭合 / 重复声明…） | **74** | 解析器同步校验 | stage-0 的对应机制是 `Parser.eat()` → `line N: 期望 {X}，得到 {Y}`（规则统一、正文完全不同；只有 `函数重复定义 f` 这种没有"期望"语义的才同文，且它们**早已**是 `_err_line`） |
| 更宽松（stage-0 rc=0 编过） | **3** | `_fail` | `u64` / `f32`（stage-0 有真类型）、`@ffi` 后紧跟 fn —— stage-0 **没有拒绝点** |
| 平台 / 词法专用 | **4** | `eprint` | f-string 四连（stage-0 支持插值字符串，根本不会报错） |
| **已对齐**（本来就同文） | **14** | `_err_line` ×10 + `qlmc: line …` ×4 | 已进 `NEGATIVE_BOTH_SIDES` |

> "改了也会同文"的那批（`dup_fn` / `bare_block` / 泛型约束 / @ffi 形参…）
> 历史上**已经**改过（v5.9 / v5.13 / v5.55 / v5.65 / v5.71），剩下的一次性
> 批量改**收益为 0、风险是改坏 stage-0 的措辞**。

所以 `--strict` 的判据**不是**"清单为空"（那会要求把 74 条结构性不可对齐
的出口永久标红），而是三条**可执行的不变量**：

1. **棘轮**：`_fail` + `eprint("qlmc: line …")` 的**条数只能减、不能增** ——
   新诊断一律写 `_err_line`（`ALIGN_RATCHET` 记基数）；
2. **登记不得过期**：`_PARSE_DIAG_ALIGNED` 里每条"已对齐"的出口必须
   **仍然产出登记时那一种形态**（`_err_line` ↔ `qlmc: line` 互换 = 前缀层数
   与列号都变了），否则红；
3. **类型化覆盖**：`SYNTAX` / `LENIENT` / `PLATFORM` / `_PARSE_DIAG_ALIGNED`
   必须**不重不漏地覆盖全部出口**，否则红 —— 新出口不许悄悄漏出工作表。

三点补充：
* 分类表**按行号**记（行号脆），qlmc.qma 改动让行号漂移时第 3 条会红，那时
  按新行号更新 —— 漂移必须被看见；
* `_PARSE_DIAG_ALIGNED` 的每一条都要求**夹具在 `NEGATIVE_BOTH_SIDES` 里**，
  否则只是"我以为对齐了"；
* **v5.72 起 `--strict` 已接进 `tools/dev/gate_all.py` 的 aux 层**
  （aux 第 12 项；主门禁 8 项不变，默认总项数 24 → 25 —— 与历次报告里
  "25 项"的口径一致是因为 perf 层是 opt-in）。

## 与 `check_bad` 的口径联动（v5.72）

本门禁第②/③条依赖的"两侧可逐字比较"这件事，**口径在 2026-12-20 改过一次**：
`check_bad.norm()` 与 `tests/qlmc_test.py:neg_msg_body()` 从"剥**一层** CLI
前缀"改成"按显式白名单剥到稳定"。原口径让 qlmc 的 `error: qlmc: line N:`
只在去掉 `error: ` 之后仍残留 `qlmc: `，于是**真实同文**的诊断被判成不同文
（`substr_utf8_cut` 因此从来没进过 NEGATIVE_BOTH_SIDES）。改口径后
`check_bad` 从 46 → 55 条两侧同文、118 个夹具 0 单侧分叉。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QLMC_SRC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")
STAGE0 = os.path.join(ROOT, "tools", "stage0", "qlm.py")
TEST_SCRIPT = os.path.join(ROOT, "tests", "qlmc_test.py")

# 出口分类
ERR_LINE = "_err_line"
QLMC_LINE = "qlmc_line"
FAIL = "_fail"

# ---------------------------------------------------------------------------
# R7-b 工作表（分类的**机器可读**形态）
#
# 键 = `qlmc.qma` 里的行号；值是"为什么它不能/不能靠改出口进
# `NEGATIVE_BOTH_SIDES`"的一句话。**行号是脆的**：改 qlmc.qma 让行号漂移时，
# 本表会在"类型化基数"这一条上红 —— 那时按新行号更新即可（这也是把它
# 放进门禁而不是只写在报告里的理由：漂移必须被看见）。
# 详细的分类理由与两侧实测见 `docs/reports/DIAG-NORMALIZE-R7.md` §1。
# ---------------------------------------------------------------------------

# ① 语法错：stage-0 同位置给 `期望 {X}，得到 {Y}` 一类**规则化**正文。
SYNTAX = {
    2268: "result[T,E] 的 T 限制：stage-0 在 1 处抛同一句（含 line 前缀），"
          "但这 2 处是**合成枚举**期失败，夹具的唯一拒绝点先落在别处",
    2279: "同上（E）",
    2290: "enum 名额上限：stage-0 没有 64 个上限",
    2370: "option[T] 的 T 限制：同上（合成枚举期）",
    2382: "enum 名额上限（option 合成）：stage-0 没有该上限",
    2489: "切片元素类型：stage-0 侧是**下游**报错，位置/正文都不同",
    2495: "数组长度非整数常量：stage-0 是同一条 `期望 ]，得到 …` 规则",
    2501: "数组元素类型：stage-0 在 lowering 给「数组元素暂只支持数值」",
    2512: "map 键/值类型：stage-0 给「map 目前仅支持 x86_64 后端」（语义不同）",
    2594: "未知类型：stage-0 是 `未声明的结构体 X` / 无行号，正文不同",
    2596: "期望类型：stage-0 同一条 `期望 …，得到 …` 规则",
    2771: "期望标点 #N：stage-0 给 `期望 {X}，得到 {Y}`（两套词法，无法共用措辞）",
    2831: "const 声明序引用：stage-0 正文是 `const X 的算术引用了未声明的 Y`",
    2843: "const 一元运算符：stage-0 允许 + - * / %，正文完全不同",
    2854: "const 编译期除零：stage-0 的正文**不带** `line N:` 前缀",
    2860: "同上",
    2870: "const 二元运算符：stage-0 正文不同（支持集也不同）",
    2873: "const 右值不是整型表达式：stage-0 正文不同",
    3357: "parfor 多归约变量：stage-0 只从 `+=` 收集，没有这条检查",
    3395: "parfor 引用外部变量：stage-0 没有这条检查",
    3841: ". 后期望字段名：语法错（`期望 …` 规则）",
    3892: "struct 字面量期望字段名：语法错",
    3899: "struct 没有字段 X：stage-0 给 `结构体 X 没有字段 Y`（无行前缀）",
    3939: "match 模式期望 枚举名.变体：语法错",
    3961: "match 模式不是 enum：stage-0 给 `match 的求值式必须是枚举类型`（无行号）",
    3966: "match 模式期望变体名：语法错",
    3971: "enum 没有变体 X：stage-0 报在 enum 声明期，位置不同",
    4825: "spawn 后面必须是函数调用：stage-0 给 `spawn 后面必须是函数调用，如 spawn work(x)`"
          " —— 只差后半句，但那是 stage-0 在教写法，末尾不同文",
    4829: "同上",
    4843: "闭包形参期望名字：语法错",
    4852: "闭包形参只支持 int/bool/str：stage-0 没有这条限制",
    4920: "map[K]V 后只支持 .new(n)：stage-0 给 `map[K]V.new(cap) 至多一个容量实参`",
    4948: "map.new 容量必须 2 的幂：stage-0 没有这条检查",
    4980: "option[T] 后期望 .some/.none：语法错",
    4997: "option[T] 只支持 .some(x)/.none()：语法错",
    5011: "result[T,E] 后期望 .ok/.err：语法错",
    5029: "result[T,E] 只支持 .ok(x)/.err(e)：语法错",
    5040: "vec[T] 后只支持 .new(n)：stage-0 给 `vec[T].new(cap) 只接受一个容量实参`",
    5063: "枚举变体名期望标识符：语法错",
    5068: "enum 没有变体 X：同 3971",
    5107: "期望表达式：stage-0 给 `意外的记号 {tok}`",
    5159: "let 后期望变量名：语法错（`期望 NAME，得到 …`）",
    5210: "defer 只支持表达式语句或赋值：stage-0 正文 `defer 只支持表达式/赋值语句，得到 'x'`",
    5233: "parfor 后期望循环变量名：语法错",
    5237: "parfor 变量后期望 in：语法错",
    5242: "parfor 只支持 lo..hi：stage-0 正文 `parfor 只支持 parfor v in lo..hi`",
    5256: "reduce 后期望归约变量名：语法错",
    5355: "for 后期望循环变量名：语法错",
    5359: "for 变量后期望 in：语法错",
    5460: "复合赋值左边不可赋值：stage-0 正文 `赋值目标不是可赋值的左值`",
    5491: "赋值左边不可赋值：同上",
    5654: "块未闭合：stage-0 的未闭合诊断在 `nest_guard`（括号）与 `期望 }` 两处",
    5681: "fn 后期望函数名：语法错（只有已经走 `_err_line` 的 `函数重复定义` 同文）",
    5707: "泛型形参期望类型名：语法错",
    5779: "形参期望名字：语法错",
    6501: "import 后期望模块名：语法错",
    6509: "import 路径期望标识符：语法错",
    6525: "struct 后期望名字：语法错",
    6544: "struct 重复声明：stage-0 **允许**同名 struct（无这条检查）",
    6562: "struct 字段名期望标识符：语法错",
    6574: "struct 字段不支持聚合类型：stage-0 没有这条限制",
    6577: "struct 字段超过上限：stage-0 没有该上限",
    6594: "enum 后期望名字：语法错",
    6611: "enum 重复声明：stage-0 没有这条检查",
    6614: "enum 超过 64 个：stage-0 没有该上限",
    6627: "enum 变体名期望标识符：语法错",
    6631: "enum 变体超过 8 个：stage-0 没有该上限",
    6641: "载荷字段名期望标识符：语法错",
    6647: "enum 载荷只支持 int/bool/str：stage-0 没有该限制",
    6671: "@ffi 只支持 (\"dll\", \"Sym\")：stage-0 的正文完全不同",
    6677: "@ffi 第一个实参必须是字符串：同上",
    6683: "@ffi 第二个实参必须是字符串：同上",
    6701: "const 后期望名字：语法错",
    6762: "顶层期望 fn/const/struct：语法错（`期望 …` 规则）",
}

# ② 内建实参 / 类型边界的"暂不支持"：stage-0 **rc=0 编过**（边界更宽），
#    根本没有对应诊断 —— 改了出口只是换前缀，收益 0。
LENIENT = {
    2569: "u64：stage-0 把 u64 当 int 编过（静默），没有拒绝点",
    2572: "f32：stage-0 有真 f32，编得过",
    6688: "@ffi 后面必须紧跟 fn：语法错",
}

# ③ 平台限制 / 词法专用出口：只有 qlmc 会走到，或两侧**列形态**根本不同。
PLATFORM = {
    578: "f-string 缺右花括号：stage-0 合法（它支持插值字符串）",
    583: "插值表达式为空：同上",
    614: "插值字符串缺右引号：同上",
    927: "f-string 尚未在 qlmc 实现：stage-0 支持该特性，没有对应诊断",
}

# ④ 已登记"两侧正文可逐字对齐"的出口（历史上改成 `_err_line` 的那些 +
#    R7-b 核实到的"本来就同文、只是门禁看不见"的那 4 条）。
#    格式：行号 → (换行前的出口形态, 理由)。判据：源码这一行**必须**仍产出
#    `line N: msg` 形状（`_err_line`）或 `line N, col C: msg` 形状
#    （`eprint("qlmc: line …, col C: …")`，stage-0 的同类诊断同样带列号）。
_PARSE_DIAG_ALIGNED = {
    832: ("_err_line", "嵌套层次过深（v5.65）：stage-0 `nest_guard` 同文"),
    878: ("_err_line", "括号没有闭合（v5.66）：stage-0 `nest_guard` 同文"),
    5148: ("_err_line", "裸 {} 语句块（v5.71）：stage-0 `BARE_BLOCK_MSG` 同文"),
    5820: ("_err_line", "函数重复定义（v5.13）：stage-0 同文"),
    1813: ("_err_line", "@ffi 形参类型（v5.9）：stage-0 `_bind_ffi` 同文"),
    1984: ("_err_line", "泛型模板体约束（v5.9）：stage-0 同文"),
    2004: ("_err_line", "泛型模板体约束（v5.9，第二句）：stage-0 同文"),
    2035: ("_err_line", "泛型实参约束（v5.9）：stage-0 同文"),
    5725: ("_err_line", "泛型未知约束（v5.9）：stage-0 同文"),
    13559: ("_err_line", "str/int 混用（v5.55）：stage-0 同文"),
    # R7-b：这 4 条**正文本来就是逐字相同**（含行号与列号），只是门禁原来
    # 只剥一层前缀，于是永远判成不同文。夹具 fixtures 见
    # `tests/bad/lex_*.qma` 与 `tests/bad/substr_utf8_cut.qma`。
    996: ("qlmc_line", "0x/0b/0o 后面缺少数字（R7 核实）：stage-0 同文含列号"),
    1144: ("qlmc_line", "字符串未闭合（R7 核实）：stage-0 同文含列号"),
    1239: ("qlmc_line", "非法字符 X（R7 核实）：stage-0 同文含列号"),
    3826: ("qlmc_line", "substr 切在 UTF-8 字符中间（R7 核实）：stage-0 同文"),
}

# 生产（=`_fail` + `qlmc: line`）出口的**基数棘轮**：只能减，不能增。
# (版本, 总值, 说明)。新诊断一律写 `_err_line`；如果确实必须用 `_fail`，
# 就往上加一行并说明理由 —— 那是一次**被看见**的决定。
ALIGN_RATCHET = [
    ("v5.71", 85, "基线：77 处 `_fail` + 8 处 `qlmc: line`（DEFECTS-R6 §4）"),
]


def scan(src_text):
    """返回 [(行号, 出口类别, 诊断文本片段)]。

    三个模式都刻意**只认字面量开头的 eprint**，不猜变量拼出来的正文：
    诊断正文里出现 `qlmc:` 三个词当普通文字的位置不该被算成出口。
    """
    rows = []
    for i, ln in enumerate(src_text.splitlines(), 1):
        stripped = ln.lstrip()
        if stripped.startswith("//") or stripped.startswith("///"):
            continue
        for m in re.finditer(r'_err_line\(\s*([^,]+),\s*(.*)', ln):
            rows.append((i, ERR_LINE, _snippet(m.group(2))))
        for m in re.finditer(r'eprint\(\s*"(qlmc: line [^"]*)"', ln):
            rows.append((i, QLMC_LINE, m.group(1)))
        for m in re.finditer(r'_fail\(\s*p\s*,\s*pos\s*,\s*(.*)', ln):
            rows.append((i, FAIL, _snippet(m.group(1))))
    return rows


def _snippet(text, limit=90):
    text = text.strip().rstrip(")").strip()
    return (text[:limit] + "…") if len(text) > limit else text


# `_fail` 的定义体本身（以及 `_err_line` 的）不算"用法"，按行号排除。
def _definition_lines(src_text):
    skip = set()
    for i, ln in enumerate(src_text.splitlines(), 1):
        s = ln.lstrip()
        if s.startswith("fn _fail(") or s.startswith("fn _err_line("):
            skip.add(i)
            # 函数体到下一个空行为止（本仓风格：函数之间空行分隔）
            j = i
            lines = src_text.splitlines()
            while j < len(lines) and lines[j].strip() != "":
                skip.add(j + 1)
                j += 1
    return skip


def summarize(rows):
    out = {ERR_LINE: [], QLMC_LINE: [], FAIL: []}
    for r in rows:
        out[r[1]].append(r)
    return out


def self_test():
    """门禁自己也要被门禁：伪造三种出口，验证分类真的分开。"""
    print("=== check_parse_diag_prefix 自测（伪造出口分类）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    fake = (
        'fn _err_line(line: int, msg: str) {\n'
        '    eprint("error: line " + line.to_str() + ": " + msg)\n'
        '    _die(2)\n'
        '}\n'
        '\n'
        'fn _fail(p: P, pos: vec[int], msg: str) {\n'
        '    eprint("qlmc: line " + _cur(p, pos).line.to_str() + ": " + msg)\n'
        '\n'
        '    _die(2)\n'
        '}\n'
        '\n'
        'fn use_it(p: P, pos: vec[int]) {\n'
        '    _err_line(3, "可登记的诊断")\n'
        '    _fail(p, pos, "不可登记的诊断")\n'
        '    eprint("qlmc: line 9, col 2: 也不可登记")\n'
        '}\n'
    )
    rows = [r for r in scan(fake) if r[0] not in _definition_lines(fake)]
    s = summarize(rows)
    expect("_err_line 用法被归到 ERR_LINE", len(s[ERR_LINE]) == 1, s)
    expect("_fail 用法被归到 FAIL", len(s[FAIL]) == 1, s)
    expect("eprint(\"qlmc: line …\") 被归到 QLMC_LINE", len(s[QLMC_LINE]) == 1, s)

    # `_err_line` 定义体里的 eprint 前缀是 `error: `，不该被算成 QLMC_LINE
    expect("定义体的 eprint 前缀不计入用法",
           not any("error: line " in r[2] for r in s[QLMC_LINE]), s[QLMC_LINE])

    # 注释里的字样不算
    fake2 = '// 见 _err_line(3, "x") 与 eprint("qlmc: line 1: y")\n'
    rows2 = scan(fake2)
    expect("注释行不算出口", rows2 == [], rows2)

    # ---- v5.72（R7-b）：`--strict` 三条不变量的自测 ----
    #
    # 判据最危险的失效是"写空"：分类表恒等于真清单、棘轮永远成立，于是
    # 全仓永久绿，和"真的没有违例"看起来一模一样。下面三条伪造回归各自
    # 对应一条不变量，必须分别判红。
    def _fake(rows):
        """每个出口造一行源码（行号 i 用 i 个空行占位）。"""
        lines = []
        for ln, kind, _t in rows:
            while len(lines) < ln - 1:
                lines.append("")
            if kind == FAIL:
                lines.append('    _fail(p, pos, "x")')
            elif kind == QLMC_LINE:
                lines.append('    eprint("qlmc: line " + l + ": x")')
            else:
                lines.append("    _err_line(l, \"x\")")
        return lines

    # ① 新生产出口没进分类表 -> DIAG_UNCLASSIFIED
    # 伪造清单必须**照抄** `_PARSE_DIAG_ALIGNED` 记录的出口形态，否则第三条
    # 判据（形态不得变）会先红，掩盖本组要验的那条。
    rows_ok = ([(l, FAIL, "") for l in SYNTAX]
               + [(l, FAIL, "") for l in LENIENT]
               + [(l, QLMC_LINE, "") for l in PLATFORM]
               + [(l, k, "") for l, (k, _why) in _PARSE_DIAG_ALIGNED.items()])
    fake_ok = _fake(rows_ok)
    fails, _n = check_alignment(fake_ok, rows_ok)
    expect("分类完整的伪造清单 -> 不判红", fails == [], fails)

    rows_new = rows_ok + [(999999, FAIL, "")]
    fails, _ = check_alignment(_fake(rows_new), rows_new)
    expect("未分类的新 _fail 出口 -> DIAG_UNCLASSIFIED",
           "DIAG_UNCLASSIFIED" in {f[0] for f in fails}, fails)

    # ② 生产出口总数超过基数 -> DIAG_RATCHET（即使分类齐全）
    saved = dict(SYNTAX)
    try:
        SYNTAX[999999] = "伪造：分类齐全但总数超基数"
        fails, _ = check_alignment(_fake(rows_new), rows_new)
        expect("生产出口超过棘轮基数 -> DIAG_RATCHET",
               "DIAG_RATCHET" in {f[0] for f in fails}, fails)
    finally:
        SYNTAX.clear()
        SYNTAX.update(saved)

    # ③ 已对齐出口的**出口形态变了** -> DIAG_ALIGN_STALE
    #
    # 伪造：登记成 `qlmc_line`（`qlmc: line N, col C: …`，剥两层后是
    # `line N, col C: msg`）的那一行被改回 `_err_line`（`error: line N: msg`，
    # 剥一层后是 `line N: msg`）—— 它**丢掉列号**：stage-0 同一条诊断仍带
    # `, col C`，两侧正文立刻不同文。
    drift_line = next(l for l in sorted(_PARSE_DIAG_ALIGNED)
                      if _PARSE_DIAG_ALIGNED[l][0] == QLMC_LINE)
    rows3 = [(l, ERR_LINE, "") if l == drift_line else (l, k, "")
             for l, k, _ in rows_ok]
    fails, _ = check_alignment(_fake(rows3), rows3)
    expect("已对齐出口悄悄换形态（qlmc_line -> _err_line，丢列号）-> DIAG_ALIGN_STALE",
           "DIAG_ALIGN_STALE" in {f[0] for f in fails}, fails)

    # ④ 登记表里没有对应夹具 -> DIAG_ALIGN_STALE
    fails, _ = check_alignment(fake_ok, rows_ok, both_sides=set())
    expect("NEGATIVE_BOTH_SIDES 缺夹具 -> DIAG_ALIGN_STALE",
           "DIAG_ALIGN_STALE" in {f[0] for f in fails}, fails)

    # ⑤ 棘轮本身：基数改成 0 就必须红（证明它不是恒真）
    old = list(ALIGN_RATCHET)
    try:
        ALIGN_RATCHET[:] = [("fake", 0, "伪造基数 0")]
        fails, _ = check_alignment(fake_ok, rows_ok)
        expect("棘轮基数被压低 -> DIAG_RATCHET",
               "DIAG_RATCHET" in {f[0] for f in fails}, fails)
    finally:
        ALIGN_RATCHET[:] = old

    print(f"\n自测：{ok} PASS / {bad} FAIL")
    return 0 if bad == 0 else 1


def _load_both_sides():
    """从 `tests/qlmc_test.py` 静态取 `NEGATIVE_BOTH_SIDES`（不 import）。

    只用来证明"`_PARSE_DIAG_ALIGNED` 里那些行号**真的**在登记表里"：
    否则本表会退化成一张"我以为对齐了"的自说自话。
    """
    import ast
    try:
        with open(TEST_SCRIPT, encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "NEGATIVE_BOTH_SIDES"
                for t in node.targets):
            try:
                return {row[1] for row in ast.literal_eval(node.value)}
            except (ValueError, SyntaxError):
                return None
    return None


def check_alignment(src_lines, s, both_sides=None):
    """`--strict` 的三条不变量（纯函数，供 `--self-test` 伪造回归用）。

    `s` 既可以传 `summarize()` 的结果（dict），也可以传 `scan()` 的原始
    `[(行号, 类别, 片段)]` 行表 —— 自测把它当行表伪造回归。

    返回 (failures, notes)：
      * failures —— 每条 `(原因, 细节)`，非空即 rc=1；
      * notes    —— 通过但不判红的事实（计数、净减量），照实打印。

    **不**把"清单为空"当判据：74 条生产出口里没有一条能靠改出口变成两侧同文
    的结构性事实见文件头「为什么 `--strict` 仍然不能要求清单为空」。
    """
    fails, notes = [], []

    def has(line, needle):
        return 0 < line <= len(src_lines) and needle in src_lines[line - 1]

    if not isinstance(s, dict):
        s = summarize(s)
    prod = sorted([r[0] for r in s[FAIL]] + [r[0] for r in s[QLMC_LINE]])
    aligned_err = sorted(r[0] for r in s[ERR_LINE])

    # (1) 类型化基数：三类 + ALIGNED 必须**覆盖全部出口**
    typed = set(SYNTAX) | set(LENIENT) | set(PLATFORM)
    for k, tab in (("SYNTAX", SYNTAX), ("LENIENT", LENIENT),
                   ("PLATFORM", PLATFORM)):
        for ln in tab:
            if ln not in prod:
                fails.append(("DIAG_TABLE_STALE",
                              f"{k} 表里的第 {ln} 行已经不是 _fail/qlmc: line 出口"
                              f"（行号漂移或出口被改）—— 请按新行号更新本表"))
    for ln in _PARSE_DIAG_ALIGNED:
        if ln not in aligned_err and ln not in prod:
            fails.append(("DIAG_TABLE_STALE",
                          f"_PARSE_DIAG_ALIGNED 里的第 {ln} 行已经不是 _err_line 出口"))
    for ln in prod:
        # 已经登记成"可对齐"的（ALIGNED）不需要再进"不可对齐"的分类表：
        # 它自己的夹具在 NEGATIVE_BOTH_SIDES 里，比分类表钉得更死。
        if ln not in typed and ln not in _PARSE_DIAG_ALIGNED:
            fails.append(("DIAG_UNCLASSIFIED",
                          f"qlmc.qma:{ln} 是生产出口（_fail / qlmc: line）却没有分类"
                          f"—— 新出口请写成 _err_line，否则必须在本文件的分类表里"
                          f"写清为什么它不能进 NEGATIVE_BOTH_SIDES"))
    cover = len(typed) + len(_PARSE_DIAG_ALIGNED)
    notes.append(f"类型化覆盖：{cover} 处 = 生产出口 {len(prod)}"
                 f"（语法 {len(SYNTAX)} / 更宽松 {len(LENIENT)} /"
                 f" 平台词法 {len(PLATFORM)}）+ 已对齐 {len(_PARSE_DIAG_ALIGNED)}")

    # (2) 棘轮：生产出口**只能减，不能增**
    base_v, base_n, _why = ALIGN_RATCHET[0]
    cur_n = len(prod)
    if cur_n > base_n:
        fails.append(("DIAG_RATCHET",
                      f"生产出口 {cur_n} 处 > 基数 {base_n}（{base_v}）——"
                      f"新诊断一律写 `_err_line`（`error: line N: msg`），"
                      f"否则永远进不了 NEGATIVE_BOTH_SIDES"))
    else:
        notes.append(f"棘轮：生产出口 {cur_n} 处 ≤ 基数 {base_n}（{base_v}）"
                     + (f"，净减 {base_n - cur_n}" if cur_n < base_n else ""))

    # (3) 登记不得过期：ALIGNED 的每一行仍必须产出**登记时那一种**形态
    #
    # 两种形态都可比，但**必须与 stage-0 的同类诊断同形**：
    #   * `_err_line`  → `error: line N: msg`，剥一层得 `line N: msg`；
    #   * `qlmc_line`  → `qlmc: line N, col C: msg`，剥两层得 `line N, col C: msg`
    #                    （stage-0 的**词法**诊断同样带列号，实测同文）。
    # 所以判据不是"不许有 col"，而是"形态没变"：登记成 `_err_line` 的不能
    # 悄悄变成带 col 的 `qlmc: line`（反之亦然）—— 那两件事各自都会改变
    # 正文结构，必须有人当场确认。
    by_line = {r[0]: r[1] for r in (s if isinstance(s, list)
                                    else [x for k in (ERR_LINE, FAIL, QLMC_LINE)
                                          for x in s[k]])}
    for ln, (outlet, why) in sorted(_PARSE_DIAG_ALIGNED.items()):
        kind = by_line.get(ln)
        if kind is not None and kind != outlet:
            fails.append(("DIAG_ALIGN_STALE",
                          f"qlmc.qma:{ln} 的出口形态从 {outlet} 变成了 {kind} ——"
                          f"两种形态的前缀层数/列号不同，正文结构变了（{why}）"))
        if both_sides is not None and why and "同文" in why:
            notes.append(f"已对齐出口 {ln}：{why}")

    # (4) 登记表确实收着那些夹具（防"本表凭空说有"）
    if both_sides is not None:
        # 每一条"可对齐"出口都必须有一个**夹具**在差分登记表里 —— 否则这张
        # 表就只是"我以为对齐了"：没有夹具，正文漂移没有任何门禁会红。
        for nm, rel in (("裸 {} 语句块 / 5148", "tests/bad/bare_block.qma"),
                        ("函数重复定义 / 5820", "tests/bad/dup_fn.qma"),
                        ("字符串未闭合 / 1144", "tests/bad/lex_unclosed_str.qma"),
                        ("非法字符 / 1239", "tests/bad/lex_bad_char.qma"),
                        ("0x 缺数字 / 996", "tests/bad/lex_hex_nodigit.qma"),
                        ("substr UTF-8 切点 / 3826",
                         "tests/bad/substr_utf8_cut.qma")):
            if rel not in both_sides:
                fails.append(("DIAG_ALIGN_STALE",
                              f"NEGATIVE_BOTH_SIDES 里没有 {rel}（{nm}）"))
    return fails, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--strict", action="store_true",
                    help="判据级：清单非空即 rc=1（留给下一轮改完出口之后接入）")
    ap.add_argument("--list", action="store_true",
                    help="逐条打印全部出口调用点（默认只出汇总 + 前 10 条专有出口）")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    with open(QLMC_SRC, encoding="utf-8") as f:
        src = f.read()
    skip = _definition_lines(src)
    rows = [r for r in scan(src) if r[0] not in skip]
    s = summarize(rows)

    def where(path, needle):
        try:
            with open(path, encoding="utf-8") as fh:
                for i, ln in enumerate(fh, 1):
                    if needle in ln:
                        return f"（{os.path.relpath(path, ROOT)}:{i}）"
        except OSError:
            pass
        return ""

    print("== 编译期诊断出口盘点（bootstrap/qlmc/qlmc.qma）==")
    print(f"  {ERR_LINE:10s} {len(s[ERR_LINE]):3d} 处 —— 可登记进 NEGATIVE_BOTH_SIDES")
    print(f"  {FAIL:10s} {len(s[FAIL]):3d} 处 —— 正文带 `qlmc: line N: `，"
          f"去掉 CLI 前缀后残留 `qlmc: `，**不可登记**")
    print(f"  {QLMC_LINE:10s} {len(s[QLMC_LINE]):3d} 处 —— 同上（还有 `, col C`）")
    print()

    bad_n = len(s[FAIL]) + len(s[QLMC_LINE])
    if bad_n:
        # 默认只出**汇总**：`_fail` 是通用出口，77 个调用点逐条打印会把
        # 门禁日志淹掉（而它们绝大多数是"语法错误"，本来就不该逐条登记）。
        # 逐条清单看 `--list`。
        print("-- 待系统化改 `_err_line` 的工作表 --")
        print(f"  `_fail` 调用点 {len(s[FAIL])} 处（通用语法出口）；"
              f"`eprint(\"qlmc: line …\")` {len(s[QLMC_LINE])} 处（词法/前端专用出口）。")
        print("  逐条清单：`python3 tools/dev/check_parse_diag_prefix.py --list`")
        if args.list:
            for kind in (QLMC_LINE, FAIL):
                for line, k, text in s[kind]:
                    print(f"  qlmc.qma:{line}  [{k}]  {text}")
        else:
            # 提示级默认只点名前 10 个专有出口（`eprint("qlmc: line …")`），
            # 因为它们每一处都是一条**具体的语言级检查**，最值得先改。
            for line, k, text in s[QLMC_LINE][:10]:
                print(f"  qlmc.qma:{line}  [{k}]  {text}")
        print()
        print("  批量改的口径与风险见本文件头「为什么先不批量改」；"
              "`_fail` 改 `_err_line` 会改掉用户可见的首行前缀，须同时清")
        print("  `docs/06-status.md` / `docs/07-gaps.md` 里按前缀写死的期望文本。")
        print(f"  参照：`_err_line` 已在 {len(s[ERR_LINE])} 处使用"
              f"（v5.9 的 `let` 不可变绑定、v5.13 的 `dup_fn` 就是改过来的）。")
    else:
        print("PASS：所有编译期诊断出口都走 `_err_line`，全部可登记。")

    print()
    print(f"  stage-0 前缀来源：{where(STAGE0, '编译错误')}")
    print(f"  两侧登记表：{os.path.relpath(TEST_SCRIPT, ROOT)} 的 NEGATIVE_BOTH_SIDES")

    if not args.strict:
        print()
        print("PASS（提示级）：仅盘点，不判红 —— 判据级用 --strict"
              "（棘轮 + 登记不得过期 + 类型化覆盖）。")
        return 0

    src_lines = src.splitlines()
    fails, notes = check_alignment(src_lines, rows, _load_both_sides())
    print()
    print("-- --strict 判据（v5.72：棘轮 / 登记不得过期 / 类型化覆盖）--")
    for n in notes:
        print(f"  · {n}")
    if fails:
        print()
        print(f"FAIL（--strict）：{len(fails)} 条")
        for code, detail in fails:
            print(f"  [{code}] {detail}")
        return 1
    print()
    print("PASS（--strict）：生产出口未增长、分类完整、已对齐出口未漂移。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
