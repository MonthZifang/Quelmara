#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内建实参个数表 ↔ 分派表 一致性门禁（v4.271）。

## 为什么要这个（这个脚本本身就是"教训重量化"）

v4.267 给 `_lower_builtin` 加了内建实参个数校验：新增 `_builtin_arity`
表（68 项）+ `_check_builtin_arity`，并在函数头写了

> ⚠️ 新增内建时**必须**在这里加一行

**但那就是 v4.256 §7.58 的教训重演现场**：v4.254 与 v4.255 的 CHANGELOG
也都写过"值得单独加一个门禁"，然后同一类缺陷又发生。**纪律不写进门禁就会
重犯** —— 这个脚本是它。

漏一行的后果不是"少一条诊断"，而是：该内建少给实参时**编译器自己崩在
`vec index out of bounds`**（v4.267 修的就是这个），而且测试很可能发现不了
—— 崩溃消息是泛化的，不像"少了一个断言"那么显眼。

## 判据

1. **分派名字集合**：扫 `DISPATCH_FNS` 里每个函数的 `bn == "..."`（`||` 连写
   会逐个抓）。这三个函数是 `_lower_builtin` + 两个为压 416 帧而抽出的分派
   辅助（`_lower_simd_extra` / `_lower_fs_builtin`）—— 只看 `_lower_builtin`
   会把 17 个 SIMD/fs 内建误判成"漏"。
2. **表项名字集合**：扫 `_builtin_arity` 的 `bn == "..."`。
3. **两个差集都是 FAIL**：
   * 分派有、表没有 → **漏校验**（逐个点名；豁免项除外）；
   * 表有、分派没有 → **表项过期**（内建改名/删除后没删表 → 死项）。
4. **豁免名单带自检**（防止名单变成藏缺口的黑洞，与 `check_cases.py` 的
   `HELPER_OK`、`qlmc_coverage.py` 的 `PLATFORM_SPECIFIC` 同一条纪律）：
   * 豁免项**真的**出现在表里 → FAIL（两边都管 = 没定论）；
   * 豁免项在分派里**不存在** → FAIL（过期的豁免 = 名单腐化）。
5. **接线自检**：`_lower_builtin` 里必须真的调用了
   `_check_builtin_arity(fc, nd, bn)` —— 否则表是死的（校验根本没跑）。
6. **防漂移自检**：任何顶层函数里出现 `bn == "..."`，却既不在
   `DISPATCH_FNS` 里也不是 `_builtin_arity` → FAIL（新增了分派函数没登记，
   否则新分派的内建会整组逃过本门禁）。

## 抓不住什么

* **表里的数字写错**（比如把 `tcp_recv` 写成 3）：那是语义，靠
  `tests/qlmc_test.py` 里 v4.267 加的拒绝型断言段（真编一遍看诊断）。
  本门禁只管"名字集合一致"。
* **`_check_builtin_arity` 内部的实现错误**（比如数错个数）：同上，
  靠运行期断言段。

## 用法

    python3 tools/dev/check_builtin_arity.py          # 判定（CI 用这个）
    python3 tools/dev/check_builtin_arity.py -v       # 打印两个集合
    python3 tools/dev/check_builtin_arity.py --self-test
        # 伪造回归自测：在内存里删掉表里的 tcp_recv → 必须 FAIL 且点名；
        # 再塞一个不存在的表项 → 必须 FAIL。**门禁自己也要被门禁。**

退出码：0 = 通过 / 1 = 有 FAIL。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QLMC_SRC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")

# 分派函数：`bn`（内建名）在这几个函数里被 `bn == "..."` 逐个比较。
#
# **新增分派函数时必须加到这里** —— 判据 6 会在有 `bn ==` 出现却未登记时
# 直接 FAIL，所以忘了也会被抓住（而不是静默漏掉一整组内建）。
# v4.323：`_lower_tcp_elf` 是 ELF 侧 11 个 TCP 内建的分派（为压 416 帧抽出的）。
# v5.3：`_lower_epoll_elf` 是 ELF 侧 epoll/eventfd/timerfd 10 个内建的分派
#       （同一个理由：`_lower_builtin` 的帧贴着 416）。
DISPATCH_FNS = ["_lower_builtin", "_lower_simd_extra", "_lower_fs_builtin",
                "_lower_tcp_elf", "_lower_epoll_elf"]
# 表所在函数（它的 `bn ==` 是"表项"，不是"分派"）。
TABLE_FN = "_builtin_arity"
# 校验必须真的被调用（判据 5）。
CHECK_CALL = "_check_builtin_arity(fc, nd, bn)"

# 豁免名单：**分派里有、但有意不进 arity 表**的内建 → 理由。
#
# 每一项都必须在分派里真实存在（判据 4b），且**不能**出现在表里（判据 4a）。
EXEMPT = {
    # ---- SIMD 16 件（v4.267 表里返回 -1 的那批）----
    # 它们的校验在 `_bi_xmm_*` 里，而且比"个数"更严：还要求槽号实参是
    # **字面量 E_NUM**（寄存器编号必须是编译期常量）。所以不能并进只数
    # 个数的 `_builtin_arity`，否则错误消息与判据都会退化。
    "xmm_load": "校验在 `_bi_xmm_load`（还要求槽号是字面量）",
    "xmm_store": "校验在 `_bi_xmm_store`（还要求槽号是字面量）",
    "xmm_mov": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "xmm_pxor": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "aesenc": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "aesenclast": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "pclmulqdq": "校验在 `_bi_xmm_ri`（三字节 SIMD，还要求槽号是字面量）",
    "pshufb": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "pand": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "por": "校验在 `_bi_xmm_rr`（还要求两个槽号都是字面量）",
    "pslldq": "校验在 `_bi_xmm_shift`（还要求移位量是字面量）",
    "psllq": "校验在 `_bi_xmm_shift`（还要求移位量是字面量）",
    "psllw": "校验在 `_bi_xmm_shift`（还要求移位量是字面量）",
    "psrldq": "校验在 `_bi_xmm_shift`（还要求移位量是字面量）",
    "psrlq": "校验在 `_bi_xmm_shift`（还要求移位量是字面量）",
    "psrlw": "校验在 `_bi_xmm_shift`（还要求移位量是字面量）",
    # ---- 变长实参 ----
    "syscall": "1..6 个变长实参（调用号 + 最多 6 个参数），自带范围检查",
    # ---- stage-0 也不校验（qlmc 若拒绝就是**反向**新分叉）----
    # 实测：stage-0 上 `cores(1)` / `spin_hint(1)` 编得过。
    "cores": "stage-0 接受多余实参（v4.267 实测），严格化会制造反向分叉",
    "spin_hint": "stage-0 接受多余实参（v4.267 实测），严格化会制造反向分叉",
    # ---- 内部 / 预置内建（由预置代码按正确个数生成，用户碰不到）----
    "args": "已有 `args() 不接受实参` 检查（`_lower_builtin` 内联）",
    "_qlm_argc": "ELF 预置实现内部内建（不对外）",
    "_qlm_argv_at": "ELF 预置实现内部内建（不对外）",
    "_qlm_interp_str": "预置实现内部内建（不对外）",
}

TOP_FN = re.compile(r"^fn ([A-Za-z0-9_]+)\(")
BN_EQ = re.compile(r'bn == "([^"]+)"')


def read_src(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def split_functions(src):
    """顶层函数 → {name: body}。

    用"顶格的 `}` 结束"而不是大括号配平：函数体里的**字符串**可能含 `{`/`}`
    （例如错误消息），配平会被带偏 —— v4.267 的临时分析脚本就踩过这个坑，
    导致整段分支被漏扫、`cpu_aes` 类内建被误报成"表里多余"。
    """
    lines = src.split("\n")
    out = {}
    i = 0
    while i < len(lines):
        m = TOP_FN.match(lines[i])
        if m:
            j = i + 1
            while j < len(lines) and lines[j] != "}":
                j += 1
            out[m.group(1)] = "\n".join(lines[i:j + 1])
            i = j
        i += 1
    return out


def check(src):
    """返回 (fails, stats)。fails 是字符串列表。"""
    fails = []
    fns = split_functions(src)

    for fn in DISPATCH_FNS + [TABLE_FN]:
        if fn not in fns:
            fails.append(f"找不到函数 `{fn}`（源码结构变了？本门禁的锚点失效）")
    if fails:
        return fails, {}

    dispatch = set()
    for fn in DISPATCH_FNS:
        dispatch |= set(BN_EQ.findall(fns[fn]))
    table = set(BN_EQ.findall(fns[TABLE_FN]))

    # 4) 豁免名单自检（先做：名单坏了，后面的差集就没有意义）
    for name, _why in EXEMPT.items():
        if name in table:
            fails.append(f"豁免项 `{name}` 出现在 `_builtin_arity` 表里 —— "
                         f"两边都管等于没定论，请从一处移除")
        if name not in dispatch:
            fails.append(f"豁免项 `{name}` 在分派函数里根本不存在 —— "
                         f"豁免名单过期（内建删了/改名了？）")

    # 3) 两个差集
    missing = sorted(dispatch - table - set(EXEMPT))
    stale = sorted(table - dispatch)
    if missing:
        fails.append("分派里有、`_builtin_arity` 表里没有（漏校验，少给实参时"
                     "编译器会自己崩）：" + " ".join(missing))
    if stale:
        fails.append("`_builtin_arity` 表里有、分派里没有（表项过期/死项）："
                     + " ".join(stale))

    # 5) 接线自检：表必须真的被调用
    if CHECK_CALL not in fns["_lower_builtin"]:
        fails.append(f"`_lower_builtin` 里没有调用 `{CHECK_CALL}` —— "
                     f"表是死的，实参个数校验根本没跑")

    # 6) 防漂移：别的地方出现 `bn ==` 说明新增了分派函数却没登记
    known = set(DISPATCH_FNS) | {TABLE_FN}
    for name, body in fns.items():
        if name in known:
            continue
        if 'bn == "' in body:
            fails.append(f"函数 `{name}` 里也有 `bn == \"...\"` 分派，但不在 "
                         f"DISPATCH_FNS 里 —— 请登记（否则它分派的内建整组逃过本门禁）")

    stats = {
        "dispatch": sorted(dispatch),
        "table": sorted(table),
        "missing": missing,
        "stale": stale,
        "fns": {fn: len(set(BN_EQ.findall(fns[fn]))) for fn in DISPATCH_FNS},
    }
    return fails, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=QLMC_SRC, help="qlmc 源码路径（自测用）")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造回归自测：删一项/塞一项，两次都必须 FAIL")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    src = read_src(a.src)

    if a.self_test:
        return self_test(src)

    fails, stats = check(src)
    if a.verbose and stats:
        print("分派函数各自的名字数：" +
              "  ".join(f"{k}={v}" for k, v in stats["fns"].items()))
        print(f"分派唯一名 {len(stats['dispatch'])} / 表项 {len(stats['table'])} / "
              f"豁免 {len(EXEMPT)}")
        print("分派：" + " ".join(stats["dispatch"]))
        print("表项：" + " ".join(stats["table"]))
        print()

    if fails:
        print("=== 内建实参个数门禁：FAIL ===")
        for m in fails:
            print("  [FAIL] " + m)
        return 1
    print(f"=== 内建实参个数门禁：PASS（分派 {len(stats['dispatch'])} 个内建，"
          f"表 {len(stats['table'])} 项，豁免 {len(EXEMPT)} 项）===")
    return 0


def self_test(src):
    """门禁自己也要被门禁：伪造两种回归，都必须被抓到。"""
    print("=== check_builtin_arity 自测（伪造回归）===")
    ok = 0
    bad = 0

    def expect_fail(tag, mutated, must_mention):
        nonlocal ok, bad
        fails, _ = check(mutated)
        hit = any(must_mention in m for m in fails)
        if fails and hit:
            ok += 1
            print(f"  [PASS] {tag}：被判 FAIL 且点名 {must_mention}")
        elif not fails:
            bad += 1
            print(f"  [FAIL] {tag}：门禁**没抓到**（伪造的回归漏过了）")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：抓到了但没点名 {must_mention}：{fails}")

    # 基线：未篡改的源码必须 PASS
    base_fails, _ = check(src)
    if base_fails:
        bad += 1
        print(f"  [FAIL] 基线源码本身不通过：{base_fails}")
    else:
        ok += 1
        print("  [PASS] 基线源码 PASS")

    # A) 从表里删掉 tcp_recv（模拟"新增内建忘了加表"）
    mut_a = re.sub(r'\|\| bn == "tcp_recv"', "", src, count=1)
    if mut_a == src:
        mut_a = re.sub(r'bn == "tcp_recv" \|\| ', "", src, count=1)
    if mut_a == src:
        bad += 1
        print("  [FAIL] 自测构造失败：没能在表里删掉 tcp_recv（表写法变了吗？）")
    else:
        expect_fail("删掉表项 tcp_recv", mut_a, "tcp_recv")

    # B) 表里塞一个分派里没有的名字（模拟"表项过期/死项"）
    mut_b = src.replace('    return -1\n}\n\n/// 内建调用实参个数校验',
                        '    if bn == "no_such_builtin_zzz" { return 9 }\n'
                        '    return -1\n}\n\n/// 内建调用实参个数校验', 1)
    if mut_b == src:
        bad += 1
        print("  [FAIL] 自测构造失败：没能往表里塞死项（函数尾写法变了吗？）")
    else:
        expect_fail("表里塞死项", mut_b, "no_such_builtin_zzz")

    # C) 断掉接线（模拟"表在、但没人调用"）
    mut_c = src.replace(CHECK_CALL, "0", 1)
    if mut_c == src:
        bad += 1
        print("  [FAIL] 自测构造失败：没找到接线调用（`_check_builtin_arity` 调用写法变了吗？）")
    else:
        expect_fail("断掉接线调用", mut_c, "_check_builtin_arity")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
