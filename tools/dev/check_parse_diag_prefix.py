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

**默认提示级**（退出码 0）。`--strict` 是为**下一轮改完之后**准备的 ——
那时清单应为空，可以把它接进 `gate_all.py` 当硬判据。本轮**不**接入
`gate_all.py`，避免"改前就红"或"判据一上线就被迫批量改"。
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

    print(f"\n自测：{ok} PASS / {bad} FAIL")
    return 0 if bad == 0 else 1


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

    if args.strict and bad_n:
        print()
        print(f"FAIL（--strict）：{bad_n} 处出口不可登记")
        return 1
    print()
    print("PASS（提示级）：仅盘点，不判红 —— 批量改出口是下一轮的独立任务。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
