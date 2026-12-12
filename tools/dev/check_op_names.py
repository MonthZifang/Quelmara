#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opcode 名字表 ↔ `OP_*` 常量 一致性门禁（v4.281）。

## 为什么要这个

`_op_names_str`（`qlmc.qma`）是 `irdump` 显示指令名的**唯一来源**，它和
`const OP_* = N` 是**两张独立手写的表**：名字表的第 n 项必须正好是编号 n
的常量名（去掉 `OP_` 前缀）。

v4.281 之前名字表只有 86 项、而 opcode 有 91 个（86..91 的
`CSUBNS`/`TRUNC`/`ALIGN`/`MEMMOVEN`/`SYSCALL`/`SYSARG` 没有名字）——
`irdump` 把它们显示成 `?`。v4.280 排查 `_emit_csubns` 时就被这个 `?`
带偏过：明明是一条条件减，dump 里却是个问号。

**这属于本仓反复出现的一类形状**：*两侧各有一张表，一张比另一张少几项* ——
转义表（v4.279：stage-0 11 项 vs qlmc 4 项）、IAT 名字表（v4.250/§7.53：
33 vs 34）、opcode 名字表（本条）。它们都是**静默**的：编译通过、不报警，
只是显示/解码错。**凡"枚举式映射表"，都要在两侧各数一遍并比对。**

## 判据

1. `_op_names_str` 的项数 == `max(OP_*) + 1`（不能少、不能多出尾巴）；
2. **每一对都对得上**：对每个 `const OP_X = n`，`names[n]` 必须存在、
   非空、且**等于 `X`**（约定：名字 = 常量名去掉 `OP_` 前缀）——
   这一条能抓住"少插一项导致后面整体错位"（比只数个数强得多）；
3. 名字表内**无重名**（重名 = 复制粘贴插错）；
4. 无两个 `OP_*` 常量占用同一编号；
5. 编号 `0..max` 的**空洞必须有登记**：目前 0 号是 `NOP0` 占位（没有
   `OP_NOP0` 常量），登记在 `UNBOUND_OK` 里并写清理由；**未登记的空洞直接
   FAIL**（防止"删了个常量忘了删名字"）。

`UNBOUND_OK` 带自检：登记的空洞如果其实**有**常量了 → FAIL（清单过期）。

## 抓不住什么

* 名字拼写与"语义"不符（例如把 `CSUBNS` 写成 `SOMETHING`）：判据 2 只保证
  名字 == 常量名，不保证常量名与发射器的行为一致 —— 那要靠差分夹具。
* 发射器是否**真的处理**某个 opcode：那是 `_emit_ir` 的分派，不是本表。

## 用法

    python3 tools/dev/check_op_names.py            # 判定（CI 用）
    python3 tools/dev/check_op_names.py -v         # 打印逐项对照
    python3 tools/dev/check_op_names.py --self-test
        # 伪造回归自测：删一项 / 交换两项 / 改坏一项，都必须被抓到

退出码：0 = 通过 / 1 = 有 FAIL。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QLMC_SRC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")

OP_CONST = re.compile(r"^const (OP_[A-Z0-9_]+) = (\d+)\s*(?://.*)?$", re.M)
NAME_TBL = re.compile(r'fn _op_names_str\(\) -> str \{\s*\n\s*return "([^"]*)"')

# 编号空洞登记：编号 → 理由。**空着的编号必须有理由**，否则判据 5 失败。
#
# 目前只有 0 号：`NOP0` 是"无指令"占位（名字表第 0 项），没有对应的
# `OP_*` 常量 —— 它不会被任何 `_ir_emit` 发出来，只是名字表的下标基准。
UNBOUND_OK = {
    0: "`NOP0` 占位：名字表第 0 项，无对应 `OP_*` 常量（不会被发射）",
}


def read_src(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse(src):
    consts = {}
    for m in OP_CONST.finditer(src):
        consts.setdefault(int(m.group(2)), []).append(m.group(1))
    m = NAME_TBL.search(src)
    names = m.group(1).split(",") if m else None
    return consts, names


def check(src):
    fails = []
    consts, names = parse(src)
    if names is None:
        return ["找不到 `_op_names_str` 的字面量（函数被改名了？本门禁的锚点失效）"], {}
    if not consts:
        return ["找不到任何 `const OP_* = N`（解析锚点失效）"], {}

    mx = max(consts)
    # 1) 项数
    if len(names) != mx + 1:
        fails.append(f"名字表 {len(names)} 项，但 max(OP_*)={mx} ⇒ 应有 {mx + 1} 项"
                     f"（少项会让后面的名字整体错位；多项说明表里有死条目）")
    # 2) 逐项对齐
    for n in sorted(consts):
        for cname in consts[n]:
            want = cname[3:]                     # OP_XXX → XXX
            if n >= len(names):
                fails.append(f"`{cname}`（编号 {n}）在名字表里没有对应项"
                             f"（表只有 {len(names)} 项）")
                continue
            got = names[n]
            if got.strip() == "":
                fails.append(f"`{cname}`（编号 {n}）的名字是空串")
            elif got != want:
                fails.append(f"编号 {n} 名字不匹配：名字表写 {got!r}，"
                             f"而常量是 {cname}（应为 {want!r}）"
                             f"{'  ← 像是整体错位一位' if n + 1 < len(names) and names[n + 1] == want else ''}")
    # 3) 重名
    seen = {}
    for i, nm in enumerate(names):
        if nm.strip() == "":
            continue
        if nm in seen:
            fails.append(f"名字表重名：{nm!r} 同时在第 {seen[nm]} 项与第 {i} 项")
        else:
            seen[nm] = i
    # 4) 同号多常量
    for n, lst in sorted(consts.items()):
        if len(lst) > 1:
            fails.append(f"编号 {n} 被多个常量占用：{' / '.join(lst)}")
    # 5) 空洞必须有登记，且登记项不能过期
    holes = [i for i in range(mx + 1) if i not in consts]
    for i in holes:
        if i not in UNBOUND_OK:
            fails.append(f"编号 {i} 没有任何 `OP_*` 常量，也没在 UNBOUND_OK 里登记"
                         f"（删常量时忘了删名字？）")
    for i in sorted(UNBOUND_OK):
        if i in consts:
            fails.append(f"UNBOUND_OK 登记的 {i} 号其实已有常量 "
                         f"{' / '.join(consts[i])} —— 登记已过期，请删掉这一行")

    stats = {
        "consts": consts,
        "names": names,
        "max": mx,
        "holes": holes,
    }
    return fails, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=QLMC_SRC, help="qlmc 源码路径（自测用）")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    src = read_src(a.src)
    if a.self_test:
        return self_test(src)

    fails, stats = check(src)
    if a.verbose and stats:
        print(f"opcode 常量 {sum(len(v) for v in stats['consts'].values())} 个，"
              f"编号 0..{stats['max']}，名字表 {len(stats['names'])} 项，"
              f"空洞 {stats['holes']}")
        for n in range(stats["max"] + 1):
            cname = "/".join(stats["consts"].get(n, ["<空洞>"]))
            nm = stats["names"][n] if n < len(stats["names"]) else "<缺>"
            print(f"  {n:>3}  {cname:<16} 名字={nm}")
        print()

    if fails:
        print("=== opcode 名字表门禁：FAIL ===")
        for m in fails:
            print("  [FAIL] " + m)
        return 1
    print(f"=== opcode 名字表门禁：PASS（{len(stats['names'])} 项，"
          f"编号 0..{stats['max']} 逐项对上，空洞 {stats['holes']} 已登记）===")
    return 0


def self_test(src):
    """门禁自己也要被门禁：伪造三种回归，都必须被抓到。"""
    print("=== check_op_names 自测（伪造回归）===")
    ok = 0
    bad = 0

    def expect_fail(tag, mutated, must_mention):
        nonlocal ok, bad
        fails, _ = check(mutated)
        if fails and any(must_mention in m for m in fails):
            ok += 1
            print(f"  [PASS] {tag}：被判 FAIL 且点名 {must_mention}")
        elif not fails:
            bad += 1
            print(f"  [FAIL] {tag}：门禁**没抓到**（伪造的回归漏过了）")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：抓到了但没点名 {must_mention}：{fails}")

    base_fails, _ = check(src)
    if base_fails:
        bad += 1
        print(f"  [FAIL] 基线源码本身不通过：{base_fails}")
    else:
        ok += 1
        print("  [PASS] 基线源码 PASS")

    m = NAME_TBL.search(src)
    tbl = m.group(1)
    # A) 删掉最后一项（模拟"加了新 opcode 忘了加名字"）
    cut = tbl.rsplit(",", 1)[0]
    mut_a = src.replace(tbl, cut, 1)
    expect_fail("删掉最后一项", mut_a, "名字表")

    # B) 交换两项名字（模拟"插错位置导致错位"）
    items = tbl.split(",")
    if len(items) > 3:
        items[2], items[3] = items[3], items[2]
        mut_b = src.replace(tbl, ",".join(items), 1)
        expect_fail("交换两项名字", mut_b, "名字不匹配")

    # C) 改坏一项名字（模拟拼写错）
    items2 = tbl.split(",")
    items2[1] = items2[1] + "X"
    mut_c = src.replace(tbl, ",".join(items2), 1)
    expect_fail("改坏一项名字", mut_c, "名字不匹配")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
