#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_test.py —— **自动向量化 v1**（SSE2 int64 归约）的端到端判据。

被测特性：编译器自己认出
    for i in LO..HI { acc = acc + a[i] }          // a 是局部/形参 [N]int
    for i in LO..HI { acc = acc + a[i] * k }      // k 是整型字面量
（不依赖 `@simd`），在 x86-64 PE/ELF 上生成 SSE2 `movdqu`+`paddq` 的
8 元素/轮主循环 + 4 元素单块 + 尾部标量，A64 / Mach-O 一字不发。

判据（逐条都有实测输出，不是"编过就算"）：
  1. 正向夹具 `tests/auto_vec_sum.qma` / `auto_vec_mul.qma` / `auto_vec_xmm.qma`
     编出的 ELF 运行 rc=0、以 `AUTOVEC_*_OK` 收尾；夹具里每段归约都与
     "变量上界"的标量参照逐位比较（assert）。
  2. IR 层：`qlmc irdump` 里这些函数必须出现 `AVXV`（自动向量化块）；
     负向夹具 `auto_vec_nomatch.qma` 的 14 个函数一个都不许有。
  3. 机器码层：正向产物的 .text 里必须能找到 SSE2 编码
     （`F3 0F 6F` movdqu 装载 / `0F D4` paddq / `0F 7F` movdqu 存储）。
  4. **非匹配产物逐字节不变**：给了 `--baseline`（改动前的 qlmc）时，
     `auto_vec_nomatch.qma` 与 3 个既有夹具的 ELF 产物 sha256 必须与
     baseline 完全相同。
  5. **stdout 与标量版逐字节相同**：给了 `--baseline` 时，正向夹具的
     stdout 必须与 baseline 编译产物逐字节相同（夹具自身也内建了标量参照）。
  6. 性能：`auto_vec_perf.qma` 同一个二进制里"向量段 vs 变量上界标量段"
     取 5 轮最小值，要求 `TS/TV >= 1.5`；给 baseline 时还要求
     `baseline_TV / new_TV >= 1.5`（同源、同编译参数）。
  7. PE 路径：正向夹具编 `--target win` 跑 wine，stdout 与 ELF 逐字节相同
     （缺 wine 时按项目惯例 SKIP，不算 PASS）。
  8. `--check-opt` 编一次正向夹具：`OP_AVXV` 的读—改—写计数必须与
     `_opt_mark` 自检一致（否则优化期 self-check 会 exit 2）。

用法：
    python3 tests/auto_vec_test.py                      # 用 build/qlmc.exe
    python3 tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline /path/old_qlmc.exe
    python3 tests/auto_vec_test.py --no-perf            # 跳过性能段

Linux 上 qlmc 是 PE，必须显式走 wine（与 tests/bootstrap_test.py 同因）。
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ENV = dict(os.environ, WINEDEBUG="-all")
ELFMAG = b"\x7fELF"

PASS = 0
FAIL = 0
SKIP = 0
FAILS = []


def ok(msg):
    global PASS
    PASS += 1
    print("  PASS  " + msg)


def bad(msg):
    global FAIL
    FAIL += 1
    FAILS.append(msg)
    print("  FAIL  " + msg)


def skip(msg):
    global SKIP
    SKIP += 1
    print("  SKIP  " + msg)


def exe_runner(exe):
    """Linux 上跑 qlmc 产出的 PE / qlmc 本身都要显式 wine。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def run(cmd, timeout=600):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout)


def build(compiler, src, out, target="elf", extra=None):
    """返回 (ok, stdout, stderr)。产物不存在时 ok=False。"""
    runner = exe_runner(compiler)
    if runner is None:
        return False, b"", b"wine not found"
    cmd = runner + ["build", src, "-o", out, "--target", target]
    if extra:
        cmd += extra
    try:
        r = run(cmd)
    except subprocess.TimeoutExpired:
        return False, b"", b"timeout"
    return (r.returncode == 0 and os.path.exists(out)), r.stdout, r.stderr


def run_product(exe, args=None, timeout=300):
    """跑产物：**.elf 直接跑**（本机原生），`.exe` 走 wine。

    `exe_runner` 是给 qlmc/PE 用的；拿它跑 ELF 会让 wine 去执行一个
    非 PE 文件（rc=1、stderr 空）—— 首版测试脚本就是这么把自己搞红的。
    """
    if exe.endswith(".exe"):
        runner = exe_runner(exe)
        if runner is None:
            return None
        cmd = runner
    else:
        cmd = [exe]
    try:
        return subprocess.run(cmd + (args or []), cwd=ROOT,
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def irdump(compiler, src, fn):
    runner = exe_runner(compiler)
    if runner is None:
        return None
    r = run(runner + ["irdump", src, fn])
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def has_sse_bytes(path):
    """粗判：产物里有没有 SSE2 的 movdqu 装载 / paddq / movdqu 存储编码。

    不反汇编（capstone 是可选依赖）：只按操作码字节找。
      movdqu xmm, [m128] = F3 0F 6F
      paddq  xmm, xmm   = 66 0F D4
      movdqu [m128], xmm = F3 0F 7F
    中间可能夹一个 REX 前缀（0x40-0x4F），所以用正则允许 0 或 1 个。
    """
    with open(path, "rb") as f:
        d = f.read()
    pats = {
        "movdqu_load": re.compile(b"\xf3[\x40-\x4f]?\x0f\x6f"),
        "paddq": re.compile(b"\x66[\x40-\x4f]?\x0f\xd4"),
        "movdqu_store": re.compile(b"\xf3[\x40-\x4f]?\x0f\x7f"),
    }
    return {k: (p.search(d) is not None) for k, p in pats.items()}


def check_positive(compiler, name, src, extra=None):
    print(f"== 正向 {name} ==")
    elf = os.path.join(BUILD, f"{name}.elf")
    oks, so, se = build(compiler, src, elf, "elf", extra)
    if not oks:
        bad(f"{name}: 构建失败 {se[-300:]!r}")
        return None
    os.chmod(elf, 0o755)
    r = run_product(elf)
    if r is None:
        bad(f"{name}: 无法运行（wine 缺失或超时）")
        return None
    out = r.stdout.decode("utf-8", "replace")
    marker = "AUTOVEC_" + name.split("_")[-1].upper() + "_OK"
    if r.returncode != 0:
        bad(f"{name}: rc={r.returncode} stderr={r.stderr[-200:]!r}")
        return None
    if marker not in out:
        bad(f"{name}: 缺少收尾标记 {marker}（stdout={out[:200]!r}）")
        return None
    ok(f"{name}: rc=0，标量参照全等（{marker}）")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.environ.get("QLMC", DEFAULT_QLMC))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""),
                    help="改动前的 qlmc（做 A/B：产物字节 + stdout + 性能）")
    ap.add_argument("--no-perf", action="store_true")
    ap.add_argument("--perf-min-ratio", type=float, default=1.5)
    args = ap.parse_args()

    print("auto_vec_test：自动向量化 v1（SSE2 int64 归约）")
    print("  qlmc     = " + args.qlmc)
    print("  baseline = " + (args.baseline or "（未给，A/B 项 SKIP）"))
    if not os.path.exists(args.qlmc):
        print("SKIP：找不到 qlmc（" + args.qlmc + "）。先构建 build/qlmc.exe。")
        return 0
    if exe_runner(args.qlmc) is None:
        print("SKIP：Linux 上需要 wine 才能跑 qlmc 的 PE。")
        return 0
    if args.baseline and not os.path.exists(args.baseline):
        print("SKIP：--baseline 不存在：" + args.baseline)
        return 0
    os.makedirs(BUILD, exist_ok=True)

    src_sum = "tests/auto_vec_sum.qma"
    src_mul = "tests/auto_vec_mul.qma"
    src_xmm = "tests/auto_vec_xmm.qma"
    src_nm = "tests/auto_vec_nomatch.qma"
    src_perf = "tests/auto_vec_perf.qma"

    # ---- 1) 正向夹具：结果正确 + 标量参照全等 ----
    out_sum = check_positive(args.qlmc, "auto_vec_sum", src_sum)
    out_mul = check_positive(args.qlmc, "auto_vec_mul", src_mul)
    out_xmm = check_positive(args.qlmc, "auto_vec_xmm", src_xmm)

    # ---- 2) IR 层：AVXV 出现 / 不出现 ----
    print("== IR 层：AVXV 出现（正向）/ 不出现（负向）==")
    fn_checks = [
        (src_sum, "sum_full"), (src_sum, "sum_range"), (src_sum, "sum_small"),
        (src_sum, "sum_odd"), (src_sum, "sum_twice"), (src_sum, "sum_param"),
        (src_sum, "spill_acc"),
        (src_mul, "k1"), (src_mul, "k3"), (src_mul, "knegbig"), (src_mul, "kleft"),
        (src_mul, "ktail"),
        (src_xmm, "keep_xmm"),
    ]
    for src, fn in fn_checks:
        txt = irdump(args.qlmc, src, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
        elif "AVXV" not in txt:
            bad(f"IR：{fn} 没有 AVXV（自动向量化没命中）")
        else:
            ok(f"IR {fn}：有 AVXV")
    nm_ok = True
    for fn in ("var_bound", "span3", "two_stmts", "reversed", "sub",
               "via_vec", "via_while", "not_loop_var", "dot", "store_in_body",
               "narrow", "floats", "var_factor", "over_bound"):
        txt = irdump(args.qlmc, src_nm, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
            nm_ok = False
        elif "AVXV" in txt:
            bad(f"IR：{fn} 命中了自动向量化（负向夹具）")
            nm_ok = False
    if nm_ok:
        ok("IR：14 个非匹配形状全都没有 AVXV")

    # ---- 3) 机器码层：SSE2 编码 ----
    print("== 机器码层（ELF 字节）==")
    elf_sum = os.path.join(BUILD, "auto_vec_sum.elf")
    if os.path.exists(elf_sum):
        got = has_sse_bytes(elf_sum)
        for k, v in got.items():
            if v:
                ok(f"ELF 里有 {k}")
            else:
                bad(f"ELF 里找不到 {k}")

    # ---- 4) 非匹配产物逐字节不变（需要 baseline）----
    print("== 非匹配产物逐字节不变（baseline A/B）==")
    if not args.baseline:
        skip("未给 --baseline，非匹配产物字节不变一项未验证")
    else:
        nm_new = os.path.join(BUILD, "auto_vec_nomatch.elf")
        nm_base = os.path.join(BUILD, "auto_vec_nomatch_base.elf")
        okn, _, sen = build(args.qlmc, src_nm, nm_new)
        okb, _, seb = build(args.baseline, src_nm, nm_base)
        if not (okn and okb):
            bad(f"nomatch A/B 构建失败 new={okn} base={okb} {sen[-120:]!r} {seb[-120:]!r}")
        elif sha256(nm_new) == sha256(nm_base):
            ok("非匹配夹具：新旧编译器的 ELF 产物 sha256 相同")
        else:
            bad("非匹配夹具：新旧编译器的 ELF 产物不同（自动向量化泄漏到非匹配形状）")
        # 既有夹具也抽 3 个做同样 A/B（覆盖"别人的代码"）
        for rel in ("tests/selfhost/s1_basics.qma", "tests/selfhost/s4_agg.qma",
                    "tests/selfhost/s6_vec.qma"):
            nm = os.path.basename(rel)[:-4] + "_ab"
            a = os.path.join(BUILD, nm + "_new.elf")
            b = os.path.join(BUILD, nm + "_base.elf")
            oka, _, _ = build(args.qlmc, rel, a)
            okb2, _, _ = build(args.baseline, rel, b)
            if not (oka and okb2):
                bad(f"{rel}: A/B 构建失败")
            elif sha256(a) == sha256(b):
                ok(f"{rel}: 产物逐字节相同")
            else:
                bad(f"{rel}: 产物不同（非匹配代码被改动）")

    # ---- 5) stdout 与标量版逐字节相同（需要 baseline）----
    print("== stdout 与标量版逐字节相同（baseline A/B）==")
    if not args.baseline:
        skip("未给 --baseline，stdout 逐字节比较未验证")
    else:
        for name, src, extra in (("auto_vec_sum", src_sum, None),
                                 ("auto_vec_mul", src_mul, None),
                                 ("auto_vec_xmm", src_xmm, None)):
            e_new = os.path.join(BUILD, name + "_snew.elf")
            e_base = os.path.join(BUILD, name + "_sbase.elf")
            okn, _, _ = build(args.qlmc, src, e_new, "elf", extra)
            okb, _, _ = build(args.baseline, src, e_base, "elf", extra)
            if not (okn and okb):
                bad(f"{name}: stdout A/B 构建失败")
                continue
            os.chmod(e_new, 0o755)
            os.chmod(e_base, 0o755)
            rn = run_product(e_new)
            rb = run_product(e_base)
            if rn is None or rb is None:
                bad(f"{name}: stdout A/B 运行失败")
            elif rn.returncode != 0 or rb.returncode != 0:
                bad(f"{name}: stdout A/B rc 非 0（{rn.returncode}/{rb.returncode}）")
            elif rn.stdout == rb.stdout:
                ok(f"{name}: stdout 与标量版逐字节相同（{len(rn.stdout)} 字节）")
            else:
                bad(f"{name}: stdout 与标量版不同")

    # ---- 6) 性能 ----
    print("== 性能（同进程 now_ns，5 轮取最小）==")
    if args.no_perf:
        skip("--no-perf：跳过性能段")
    else:
        e_new = os.path.join(BUILD, "auto_vec_perf.elf")
        okp, _, sep = build(args.qlmc, src_perf, e_new, "elf", ["--no-bounds-check"])
        if not okp:
            bad(f"perf 构建失败 {sep[-200:]!r}")
        else:
            os.chmod(e_new, 0o755)
            r = run_product(e_new, ["bench"])
            tv = ts = None
            if r is not None and r.returncode == 0:
                lines = r.stdout.decode("utf-8", "replace").splitlines()
                for i, ln in enumerate(lines):
                    if ln == "TV" and i + 1 < len(lines):
                        tv = int(lines[i + 1])
                    if ln == "TS" and i + 1 < len(lines):
                        ts = int(lines[i + 1])
            if tv is None or ts is None or tv <= 0:
                bad(f"perf 运行/解析失败（rc={None if r is None else r.returncode}）")
            else:
                ratio = ts / tv
                if ratio >= args.perf_min_ratio:
                    ok(f"向量段/标量段 = {ratio:.2f}x（TV={tv} TS={ts} ns，阈值 {args.perf_min_ratio}x）")
                else:
                    bad(f"向量段只比标量段快 {ratio:.2f}x（< {args.perf_min_ratio}x）："
                        f"TV={tv} TS={ts} ns")
                if args.baseline:
                    e_base = os.path.join(BUILD, "auto_vec_perf_base.elf")
                    okb, _, _ = build(args.baseline, src_perf, e_base, "elf",
                                      ["--no-bounds-check"])
                    if not okb:
                        bad("perf baseline 构建失败")
                    else:
                        os.chmod(e_base, 0o755)
                        rb = run_product(e_base, ["bench"])
                        tb = None
                        if rb is not None and rb.returncode == 0:
                            bl = rb.stdout.decode("utf-8", "replace").splitlines()
                            for i, ln in enumerate(bl):
                                if ln == "TV" and i + 1 < len(bl):
                                    tb = int(bl[i + 1])
                        if tb is None or tb <= 0:
                            bad("perf baseline 运行/解析失败")
                        else:
                            ratio2 = tb / tv
                            if ratio2 >= args.perf_min_ratio:
                                ok(f"对标改动前编译器：{ratio2:.2f}x（base TV={tb} ns，new TV={tv} ns）")
                            else:
                                bad(f"只比改动前编译器快 {ratio2:.2f}x（< {args.perf_min_ratio}x）："
                                    f"base TV={tb} new TV={tv}")
                else:
                    skip("未给 --baseline：与改动前编译器的性能 A/B 未验证")

    # ---- 7) PE 路径 ----
    print("== PE 路径（--target win，wine）==")
    e_win = os.path.join(BUILD, "auto_vec_sum.exe")
    okw, _, sew = build(args.qlmc, src_sum, e_win, "win")
    if not okw:
        bad(f"PE 构建失败 {sew[-200:]!r}")
    else:
        rw = run_product(e_win)
        elf_out = out_sum
        if rw is None:
            skip("wine 不可用，PE 运行段跳过")
        elif rw.returncode != 0:
            bad(f"PE 运行 rc={rw.returncode}")
        elif elf_out is not None and rw.stdout.decode("utf-8", "replace") == elf_out:
            ok("PE stdout 与 ELF 逐字节相同")
        else:
            bad("PE stdout 与 ELF 不同")

    # ---- 8) --check-opt：OP_AVXV 的 use[] 计数自检 ----
    print("== --check-opt（优化期 use[] 自检）==")
    e_co = os.path.join(BUILD, "auto_vec_perf_co.elf")
    okc, _, sec = build(args.qlmc, src_perf, e_co, "elf", ["--check-opt"])
    if not okc:
        bad(f"--check-opt 构建失败：{sec[-300:]!r}")
    else:
        ok("--check-opt 构建通过（OP_AVXV 的读—改—写计数与 _opt_mark 一致）")

    print("-" * 56)
    print(f"auto_vec_test: PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    if FAIL:
        for m in FAILS:
            print("  - " + m)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
