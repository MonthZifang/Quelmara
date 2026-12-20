#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""get_len_reuse_test.py —— G3「`.get` 越界检查句柄副本收敛」的**空转熔断器**。

背景：`docs/reports/MEMVEC5-REPORT.md`。简短版：

  * v5.70 / r5-c 新增了优化期 pass `_opt_jcmpvlen_usedead`，假设"`JCMPVLEN`
    前面紧贴着一条 `LOAD/LOADD D <- [b+0]`，于是把检查的句柄操作数改指 `D`"。
  * 实测**假设不成立**：全语料 290 处 `JCMPVLEN`，紧贴前一条是
    `LOAD(29)` / `LOADD(59)` 的 **0 次**。pass 永不触发，是**死代码**。
  * 死代码唯一的价值是"它证明了这条形状不存在"。本脚本把这个证明做成
    **可执行断言**：一旦将来 lowering / 发射器真的造出"装载紧贴检查"的
    形状，这里会 **FAIL**，提醒维护者"pass 现在有触发面了，可以开始量收益"。

判据（任何一条不满足 = rc 1）：

  1. `tests/s_get_len_reuse.qma` 的所有函数都能 `irdump` 出来；
  2. 这些函数里**至少有一处** `JCMPVLEN`（否则夹具没覆盖到形状，熔断器是
     空的 —— 空熔断器比没有熔断器更坏）；
  3. **没有任何** `JCMPVLEN` 的 `b` 等于同一函数里任意 `LOAD/LOADD` 的 `dst`
     —— 且**紧贴在它前一条**的 `LOAD/LOADD` 更是 0 处（这正是 pass 的
     准入条件）；
  4. 负控：`s_push_then_get`（push 扩容后 .get）与 `s_set_then_get`
     （.set 之后 .get）两个函数里，同样没有"装载紧贴检查"。

用法：
    python3 tests/get_len_reuse_test.py
    python3 tests/get_len_reuse_test.py --qlmc build/qlmc.exe
"""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(HERE, "s_get_len_reuse.qma")

# op 号 ↔ 名（与 bootstrap/qlmc/qlmc.qma 的 `const OP_*` 一致）
LOAD_OPS = {"LOAD", "LOADD"}
CHECK_OP = "JCMPVLEN"

FAILS = []
PASSES = []


def ok(msg):
    PASSES.append(msg)
    print(f"  ok   {msg}")


def bad(msg):
    FAILS.append(msg)
    print(f"  FAIL {msg}")


def exe_runner(exe):
    """Linux 上跑 PE：项目惯例是 wine（binfmt 的 MZ handler 会重复 argv[0]）。"""
    if os.name == "nt":
        return [exe]
    return ["wine", exe]


def run_irdump(qlmc, src, fn):
    cmd = exe_runner(qlmc) + ["irdump", src, fn]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        return None, r
    return r.stdout, r


FN_RE = re.compile(r"^=== fn (\S+)", re.M)
# 形如：  "  132  JCMPVLEN  dst=130(  -  )  a=89  b=3  imm=14"
INS_RE = re.compile(
    r"^\s*(\d+)\s+([A-Z][A-Z0-9]*)\s+dst=(-?\d+)\([^)]*\)\s+a=(-?\d+)\s+b=(-?\d+)"
)


def parse_ir(text):
    """→ [(idx, op, dst, a, b), ...]"""
    out = []
    for line in text.splitlines():
        m = INS_RE.match(line)
        if m:
            out.append((int(m.group(1)), m.group(2), int(m.group(3)),
                        int(m.group(4)), int(m.group(5))))
    return out


def list_fns(qlmc, src):
    """两参数 `irdump` 只打印每个函数的头部（`fn NAME ir=...`）。"""
    r = subprocess.run(exe_runner(qlmc) + ["irdump", src],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        return None, r
    return re.findall(r"^fn (\S+)\s", r.stdout, re.M), r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    ap.add_argument("--src", default=SRC)
    a = ap.parse_args()

    if not os.path.exists(a.qlmc):
        print(f"找不到编译器：{a.qlmc}")
        return 2
    if not os.path.exists(a.src):
        print(f"找不到夹具：{a.src}")
        return 2

    print(f"== get_len_reuse（{os.path.relpath(a.src, ROOT)}）==")
    print(f"   编译器：{a.qlmc}")

    fns, r = list_fns(a.qlmc, a.src)
    if fns is None:
        bad(f"irdump 失败 rc={r.returncode}: {(r.stderr or '')[-300:]}")
        return 1
    ok(f"irdump 列出 {len(fns)} 个函数：{fns}")

    want_neg = ["s_push_then_get", "s_set_then_get"]
    missing = [f for f in want_neg if f not in fns]
    if missing:
        bad(f"负控函数缺失：{missing}（夹具被改坏？）")
    else:
        ok(f"负控函数都在：{want_neg}")

    total_check = 0
    total_adjacent_load = 0      # 紧贴前一条是 LOAD/LOADD 的 JCMPVLEN 数
    total_b_eq_some_load = 0     # b 等于**同函数任意** LOAD/LOADD dst 的次数
    per_fn = {}

    for fn in fns:
        text, r = run_irdump(a.qlmc, a.src, fn)
        if text is None:
            bad(f"{fn}: irdump 失败 rc={r.returncode} {(r.stderr or '')[-200:]}")
            continue
        ir = parse_ir(text)
        if not ir:
            bad(f"{fn}: irdump 里没解析出任何指令（格式变了？）")
            continue
        loads = {dst for (_i, op, dst, _a, _b) in ir if op in LOAD_OPS}
        nchk = 0
        nadj = 0
        neq = 0
        for (i, op, _dst, _a, b) in ir:
            if op != CHECK_OP:
                continue
            nchk += 1
            if b in loads:
                neq += 1
            # 紧贴前一条是装载 → 正是 pass 的准入条件
            for (j, op2, dst2, _a2, _b2) in ir:
                if j == i - 1 and op2 in LOAD_OPS:
                    nadj += 1
                    print(f"       ⚠ {fn}: JCMPVLEN@{i} b={b} 紧贴前一条是 "
                          f"{op2} dst={dst2} —— **pass 现在有触发面了**")
        per_fn[fn] = (nchk, nadj, neq)
        total_check += nchk
        total_adjacent_load += nadj
        total_b_eq_some_load += neq

    # 判据 2：夹具必须至少覆盖到一处检查
    if total_check == 0:
        bad("夹具里一处 JCMPVLEN 都没有 —— 熔断器是空的（覆盖失效）")
    else:
        ok(f"夹具覆盖 {total_check} 处 JCMPVLEN（跨 {len(per_fn)} 个函数）")

    print("   逐函数：")
    for fn, (nchk, nadj, neq) in per_fn.items():
        print(f"     {fn:16s} JCMPVLEN={nchk:2d}  紧贴前一条LOAD/LOADD={nadj:2d}  "
              f"b∈LOADdst={neq:2d}")

    # 判据 3：核心断言 —— pass 的准入条件一次都没命中
    if total_adjacent_load == 0 and total_b_eq_some_load == 0:
        ok("**断言成立**：0 处 JCMPVLEN 紧贴 LOAD/LOADD，0 处 b 等于装载 dst"
           "（`_opt_jcmpvlen_usedead` 无触发面 —— 与 MEMVEC5-REPORT §2 一致）")
    else:
        bad(f"**熔断器触发**：紧贴装载 {total_adjacent_load} 处、"
            f"b∈LOADdst {total_b_eq_some_load} 处 —— 优化层现在真的能收敛这个形状了，"
            f"请先跑默认构建的惰性 A/B 与墙钟收益测量，再更新 "
            f"docs/reports/MEMVEC5-REPORT.md §2")

    # 判据 4：负控函数里同样不许出现
    neg_hits = {f: per_fn[f] for f in want_neg if f in per_fn and per_fn[f][1] > 0}
    if neg_hits:
        bad(f"负控函数出现'装载紧贴检查'：{neg_hits}（push 扩容后旧指针不许顶替）")
    else:
        ok(f"负控函数 {want_neg} 都没有'装载紧贴检查'")

    print()
    print(f"PASS {len(PASSES)}  FAIL {len(FAILS)}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
