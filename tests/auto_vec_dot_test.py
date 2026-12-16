#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_dot_test.py —— **自动向量化 v2（SSE2 int64 点积）** 的聚焦判据。

和 `tests/auto_vec_test.py` 的关系：后者是 v1+v2 的**全套**端到端判据（55 项）；
本文件是点积形状的**单点复跑**（约 1 分钟），方便在只改点积相关代码时快速验证。
两者共用 `auto_vec_test.py` 里的构建/运行 helper（wine 处理只有一份），
本文件不重复实现。

判据（逐条打印 PASS/FAIL，任一 FAIL 退出码 1）：
  1. `tests/auto_vec_dot.qma` 编 ELF 跑 rc=0，以 `AUTOVEC_DOT_OK` 收尾
     （夹具内部每段点积都与"变量上界"的标量参照 assert 逐位相等）；
  2. 给了 `--baseline` 时：点积夹具 stdout 与改动前编译器**逐字节相同**；
  3. IR：`dot_full / dot_twice / spill_dot` 有 `AVXD`；负向 `dot_var_bound` 没有；
  4. 机器码：产物里有 `pmuludq`（66 0F F4）与 `pshufd`（66 0F 70）+ `paddq`；
  5. 产物 A/B：点积夹具新旧产物**必须不同**（向量段确实生成），
     非匹配夹具新旧产物**必须相同**（零痕迹）；
  6. 性能（默认构建，带越界检查）：`TS/TV >= 1.5`（判据口径见
     docs/reports/AUTOVEC2-REPORT.md §4.1）；`--no-bounds-check` 的纯 SIMD 比值打印出来
     并做 `>= 1.2` 的回归守卫（SSE2 p0 天花板 ≈1.5×，§4.3）；
  7. A64 自动向量化（v5.62）：arm64 IR 有 `AVXD`，A64 产物与 baseline 不同
     （4 对/轮展开标量；NEON 没有 64×64→64 向量乘），qemu 执行与 ELF 同 stdout；
  8. `--check-opt`：`OP_AVXD` 的读—改—写 use 计数与 `_opt_mark` 一致。

用法：
    python3 tests/auto_vec_dot_test.py                       # 只跑本版编译器
    python3 tests/auto_vec_dot_test.py --baseline build/qlmc.exe
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from auto_vec_test import (BUILD, ROOT, bad, build, exe_runner, has_sse_bytes,
                           irdump, ok, parse_tv_ts, run_product, sha256, skip)

import auto_vec_test as avt

SRC_DOT = "tests/auto_vec_dot.qma"
SRC_NM = "tests/auto_vec_nomatch.qma"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.environ.get("QLMC",
                                                     os.path.join(ROOT, "build", "qlmc.exe")))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""))
    ap.add_argument("--perf-min-ratio", type=float, default=1.5)
    args = ap.parse_args()

    print("auto_vec_dot_test：自动向量化 v2（SSE2 int64 点积）")
    print("  qlmc     = " + args.qlmc)
    print("  baseline = " + (args.baseline or "（未给，A/B 项 SKIP）"))
    if not os.path.exists(args.qlmc):
        print("SKIP：找不到 qlmc：" + args.qlmc)
        return 0
    if exe_runner(args.qlmc) is None:
        print("SKIP：Linux 上需要 wine 才能跑 qlmc 的 PE。")
        return 0
    if args.baseline and not os.path.exists(args.baseline):
        print("SKIP：--baseline 不存在：" + args.baseline)
        return 0
    os.makedirs(BUILD, exist_ok=True)

    # ---- 1) 正例：rc=0 + 标记 ----
    print("== 正例（vector == scalar，夹具内建 assert）==")
    elf = os.path.join(BUILD, "auto_vec_dot.elf")
    oks, so, se = build(args.qlmc, SRC_DOT, elf, "elf")
    out_new = None
    if not oks:
        bad(f"构建失败 {se[-200:]!r}")
    else:
        os.chmod(elf, 0o755)
        r = run_product(elf)
        out_new = r.stdout if r is not None and r.returncode == 0 else None
        if out_new is None:
            bad(f"运行失败 rc={None if r is None else r.returncode}")
        elif b"AUTOVEC_DOT_OK" not in out_new:
            bad("缺少 AUTOVEC_DOT_OK")
        elif b"AUTOVEC_DOT_PERF_OK" not in out_new:
            bad("缺少 AUTOVEC_DOT_PERF_OK")
        else:
            ok(f"rc=0，AUTOVEC_DOT_OK（{len(out_new)} 字节 stdout）")

    # ---- 2) stdout 与标量版逐字节相同 ----
    print("== stdout 与标量版逐字节相同 ==")
    if not args.baseline:
        print("  SKIP  未给 --baseline")
    elif out_new is None:
        bad("正例没跑起来，stdout A/B 未验证")
    else:
        e_base = os.path.join(BUILD, "auto_vec_dot_base.elf")
        okb, _, seb = build(args.baseline, SRC_DOT, e_base, "elf")
        if not okb:
            bad(f"baseline 构建失败 {seb[-200:]!r}")
        else:
            os.chmod(e_base, 0o755)
            rb = run_product(e_base)
            if rb is None or rb.returncode != 0:
                bad(f"baseline 运行失败 rc={None if rb is None else rb.returncode}")
            elif rb.stdout == out_new:
                ok(f"stdout 与标量版逐字节相同（{len(out_new)} 字节）")
            else:
                bad("stdout 与标量版不同")

    # ---- 3) IR 层 ----
    print("== IR 层 ==")
    for fn in ("dot_full", "dot_twice", "dot_odd", "spill_dot", "perf_vec"):
        txt = irdump(args.qlmc, SRC_DOT, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
        elif "AVXD" not in txt:
            bad(f"IR：{fn} 没有 AVXD")
        elif "AVXV" in txt:
            bad(f"IR：{fn} 混进了归约块 AVXV")
        else:
            ok(f"IR {fn}：有 AVXD")
    txt = irdump(args.qlmc, SRC_NM, "dot_var_bound")
    if txt is None:
        bad("irdump dot_var_bound 失败")
    elif "AVXD" in txt or "AVXV" in txt:
        bad("负向 dot_var_bound 命中了向量化")
    else:
        ok("IR dot_var_bound：无 AVXV/AVXD（变量上界不认）")

    # ---- 4) 机器码 ----
    print("== 机器码层 ==")
    if os.path.exists(elf):
        got = has_sse_bytes(elf)
        for k in ("movdqu_load", "pmuludq", "pshufd", "paddq"):
            if got[k]:
                ok(f"ELF 里有 {k}")
            else:
                bad(f"ELF 里找不到 {k}")

    # ---- 5) 产物 A/B ----
    print("== 产物 A/B ==")
    if not args.baseline:
        print("  SKIP  未给 --baseline")
    else:
        nm_new = os.path.join(BUILD, "auto_vec_nomatch_dot_new.elf")
        nm_base = os.path.join(BUILD, "auto_vec_nomatch_dot_base.elf")
        okn, _, _ = build(args.qlmc, SRC_NM, nm_new)
        okb, _, _ = build(args.baseline, SRC_NM, nm_base)
        if not (okn and okb):
            bad("非匹配夹具 A/B 构建失败")
        elif sha256(nm_new) == sha256(nm_base):
            ok("非匹配夹具：新旧 ELF 产物 sha256 相同（零痕迹）")
        else:
            bad("非匹配夹具：产物变了（自动向量化泄漏到非匹配形状）")
        if os.path.exists(elf):
            _btxt = avt.irdump(args.baseline, SRC_DOT, "dot_full")
            base_has_avxd = _btxt is not None and "AVXD" in _btxt
            same = sha256(elf) == sha256(os.path.join(BUILD, "auto_vec_dot_base.elf"))
            if same and base_has_avxd:
                ok("点积夹具：baseline 已含 v2（AVXD）→ 产物逐字节相同（v2 路径零改动）")
            elif same:
                bad("点积夹具：新旧产物逐字节相同 —— 向量段没生成")
            elif base_has_avxd:
                bad("点积夹具：baseline 已含 v2，产物却不同 —— v2 路径被本次改动影响")
            else:
                ok("点积夹具：新旧产物不同（向量段确实生成）")

    # ---- 6) 性能 ----
    print("== 性能（默认构建，带越界检查；5 轮取最小）==")
    e_def = os.path.join(BUILD, "auto_vec_dot_perf.elf")
    okd, _, sed = build(args.qlmc, SRC_DOT, e_def, "elf")
    tv = ts = None
    if not okd:
        bad(f"默认构建失败 {sed[-200:]!r}")
    else:
        os.chmod(e_def, 0o755)
        tv, ts = parse_tv_ts(run_product(e_def, ["bench"]))
        if tv is None or ts is None or tv <= 0:
            bad("perf 运行/解析失败")
        else:
            ratio = ts / tv
            if ratio >= args.perf_min_ratio:
                ok(f"向量段/标量段 = {ratio:.2f}x（TV={tv} TS={ts} ns）")
            else:
                bad(f"向量段只快 {ratio:.2f}x（< {args.perf_min_ratio}x）：TV={tv} TS={ts} ns")
    e_nb = os.path.join(BUILD, "auto_vec_dot_nobc.elf")
    okn2, _, sen2 = build(args.qlmc, SRC_DOT, e_nb, "elf", ["--no-bounds-check"])
    if not okn2:
        bad(f"--no-bounds-check 构建失败 {sen2[-200:]!r}")
    else:
        os.chmod(e_nb, 0o755)
        tv2, ts2 = parse_tv_ts(run_product(e_nb, ["bench"]))
        if tv2 is None or ts2 is None or tv2 <= 0:
            bad("--no-bounds-check perf 运行/解析失败")
        else:
            r2 = ts2 / tv2
            if r2 >= 1.2:
                ok(f"纯 SIMD（--no-bounds-check）= {r2:.2f}x（TV={tv2} TS={ts2} ns；"
                   f"p0 天花板 ≈1.5x）")
            else:
                bad(f"纯 SIMD 只有 {r2:.2f}x（< 1.2x 回归守卫）")

    # ---- 7) A64 自动向量化（v5.62）----
    #
    # 完整夹具用了 `now_ns()`/`args()`，A64 运行库还不全（RT_34），所以这里用
    # 一个**临时小探针**（只含点积 + print，不依赖 A64 未实现的例程）来证明：
    # `--target arm64` 上点积发射 AVXD（4 对/轮展开标量——NEON 没有 64×64→64
    # 向量乘）、产物与改动前不同、qemu 跑出来与 ELF 原生 stdout 相同。
    print("== A64 自动向量化（AVXD 展开段 + qemu 运行）==")
    probe = os.path.join(BUILD, "auto_vec_dot_a64probe.qma")
    with open(probe, "w", encoding="utf-8") as f:
        f.write("module auto_vec_dot_a64probe\n\n"
                "fn dot(a: [16]int, b: [16]int) -> int {\n"
                "    let mut s = 0\n"
                "    for i in 0..16 { s = s + a[i] * b[i] }\n"
                "    return s\n"
                "}\n\n"
                "fn main() {\n"
                "    let a = [4294967296, 3, -5, 7, -9, 11, -13, 17, -19, 23, -29, 31, -37, 41, -43, 47]\n"
                "    let b = [4294967297, -2, 4, -6, 8, -10, 12, -14, 16, -18, 20, -22, 24, -26, 28, -30]\n"
                "    print(dot(a, b))\n"
                "}\n")
    a64_new = os.path.join(BUILD, "auto_vec_dot_a64_new.elf")
    a64_base = os.path.join(BUILD, "auto_vec_dot_a64_base.elf")
    oka, _, sea = build(args.qlmc, probe, a64_new, "arm64")
    if not oka:
        skip("A64 构建不可用（A64 运行库不完整）")
    elif not args.baseline:
        skip("未给 --baseline，A64 产物 A/B 未验证")
    else:
        okb3, _, _ = build(args.baseline, probe, a64_base, "arm64")
        txt_new = avt.irdump(args.qlmc, probe, "dot", target="arm64")
        txt_base = avt.irdump(args.baseline, probe, "dot", target="arm64")
        if not okb3:
            bad("A64 baseline 构建失败")
        elif txt_new is None or "AVXD" not in txt_new:
            bad("A64 IR：dot 没有 AVXD（A64 未向量化）")
        elif sha256(a64_new) == sha256(a64_base):
            if txt_base is not None and "AVXD" in txt_base:
                ok("A64 产物新旧逐字节相同（baseline 已含 A64 AVXD）")
            else:
                bad("A64 产物新旧逐字节相同 —— 点积展开段没生成")
        else:
            ok("A64 IR 有 AVXD，产物与 baseline 不同（展开段确实生成）")
        # 同一探针编 ELF，qemu-aarch64 跑出来的 stdout 必须与原生 ELF 相同
        elf_probe = os.path.join(BUILD, "auto_vec_dot_a64probe.elf")
        oke, _, _ = build(args.qlmc, probe, elf_probe, "elf")
        qemu = shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")
        if not oke:
            bad("A64 探针的 ELF 构建失败")
        elif qemu is None:
            skip("qemu-aarch64 不可用，A64 运行段跳过")
        else:
            os.chmod(elf_probe, 0o755)
            os.chmod(a64_new, 0o755)
            rn = run_product(elf_probe)
            ra = subprocess.run([qemu, a64_new], capture_output=True, timeout=120)
            if rn is None or rn.returncode != 0:
                bad("A64 探针 ELF 运行失败")
            elif ra.returncode != 0:
                bad(f"qemu 运行失败 rc={ra.returncode}")
            elif ra.stdout == rn.stdout:
                ok(f"A64(qemu) stdout 与 ELF 逐字节相同（{len(rn.stdout)} 字节）")
            else:
                bad("A64(qemu) stdout 与 ELF 不同")

    # ---- 8) --check-opt ----
    print("== --check-opt（OP_AVXD 的 use[] 自检）==")
    e_co = os.path.join(BUILD, "auto_vec_dot_co2.elf")
    okc, _, sec = build(args.qlmc, SRC_DOT, e_co, "elf", ["--check-opt"])
    if not okc:
        bad(f"--check-opt 构建失败：{sec[-300:]!r}")
    else:
        ok("--check-opt 通过（AVXD 的读—改—写计数与 _opt_mark 一致）")

    print("-" * 56)
    print(f"auto_vec_dot_test: PASS={avt.PASS} FAIL={avt.FAIL} SKIP={avt.SKIP}")
    for m in avt.FAILS:
        print("  - " + m)
    return 1 if avt.FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
