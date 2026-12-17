#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_floyd_test.py —— **自动向量化 v6**（Floyd 形状 min-plus 行更新
→ `OP_AVXF`）的端到端判据。

被测特性：编译器自己认出（不靠 @simd）
    while c < B {
        let d1 = mem_load64(dp, base1 + c)
        let d2 = ba + mem_load64(dp, base2 + c)
        if d2 < d1 { mem_store64(dp, base1 + c, d2) }
        c = c + 1
    }
（b49_floyd 最内层；有符号 64 位 min）发运行期守卫 + `OP_AVXF`；x86-64 在
`pcmpgtq`（SSE4.2，运行期 CPUID 探测）与 SSE2 基线两条路径间选，A64 用
NEON（`uqsub/cmeq/bsl`）；剩余 0/1 个元素由原标量循环收尾；不匹配 = 零 IR /
零 vreg / 零帧槽。

判据（逐条有实测输出，不假绿）：
  1. 正向夹具 `tests/auto_vec_floyd.qma`：ELF 运行 rc=0、以
     `AUTOVEC_FLOYD_OK` 收尾；内层与同源标量参照逐元素比较。
  2. IR 层：`run_floyd` 出现 `AVXF`；`ref_floyd` 与负向夹具
     `tests/auto_vec_floyd_neg.qma` 的 11 个近形函数一个都不许有。
  3. 机器码层：正向 ELF 产物里 SSE4.2 路径（`pcmpgtq` = 66 0F 38 37）与
     SSE2 基线路径（`pshufd` = 66 0F 70、`pslld` = 66 0F 72）都要真的发射；
     正向 A64 产物里有 NEON `uqsub`（0x6EF32EB3）与 `cmeq`/`bsl` 编码。
  4. 运行期两路：原生 ELF（本机 SSE4.2）与 `qemu-x86_64 -cpu core2duo`
     （无 SSE4.2 → 走 SSE2 基线路径）stdout 逐字节相同 —— 两条发射路径
     都被真的执行过。
  5. 非匹配产物逐字节不变（给 `--baseline` 时）：负向夹具 ELF 与 A64 产物
     sha256 与 baseline 相同；正向夹具 ELF 必须不同（AVXF 真的生成了）。
  6. A64/qemu：正向/负向 `--target arm64` 产物都能被 qemu-aarch64 跑，
     stdout 与 x86 ELF 逐字节相同（rc=0）。
  7. PE 路径：正向 `--target win` 跑 wine，stdout 与 ELF 逐字节相同（缺
     wine 时 SKIP，不算 PASS）。
  8. `--check-opt` 编正向夹具：优化期 use/def 自检通过（`AVXF` 的 dst、
     imm 里的 `ba` 都是被读的，漏登记会 exit 2 或静默错值）。
  9. XMM/f64：`tests/auto_vec_floyd_x86.qma` 的 XMM0..7 保存恢复与 f64
     变量跨向量段保持（夹具内 assert）；rc=0 且打 `AUTOVEC_FLOYD_X86_OK`。
 10. 性能：x86 夹具 `bench` 参数输出 TV（向量版内层，min-of-5）与 TS
     （多一条 let 的标量参照），要求 TS/TV >= 1.5；给 baseline 时还要求
     `baseline_TV / new_TV >= 1.5`。

用法：
    python3 tests/auto_vec_floyd_test.py --qlmc build/qlmc.exe
    python3 tests/auto_vec_floyd_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
    python3 tests/auto_vec_floyd_test.py --no-perf
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec_floyd")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ENV = dict(os.environ, WINEDEBUG="-all", PYTHONUNBUFFERED="1")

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
    """Linux 上跑 qlmc 的 PE 可执行文件要显式 wine。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def run(cmd, timeout=900):
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True,
                              env=ENV, timeout=timeout)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = b""
            stderr = b"TIMEOUT"
        return _R()


def build(compiler, src, out, target="elf", extra=None):
    runner = exe_runner(compiler)
    if runner is None:
        return False, b"", b"wine not found"
    cmd = runner + ["build", src, "-o", out, "--target", target]
    if extra:
        cmd += extra
    r = run(cmd)
    return (r.returncode == 0 and os.path.exists(out)), r.stdout, r.stderr


def run_product(exe, args=None, timeout=600, chmod=True):
    if chmod and not exe.endswith(".exe"):
        try:
            os.chmod(exe, 0o755)
        except OSError:
            pass
    if exe.endswith(".exe"):
        runner = exe_runner(exe)
        if runner is None:
            return None
        cmd = runner
    else:
        cmd = [exe]
    return run(cmd + (args or []), timeout=timeout)


def irdump(compiler, src, fn):
    runner = exe_runner(compiler)
    if runner is None:
        return None
    r = run(runner + ["irdump", src, fn])
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def parse_tv_ts(r):
    if r is None or r.returncode != 0:
        return None, None
    lines = r.stdout.decode("utf-8", "replace").splitlines()
    tv = ts = None
    for i, ln in enumerate(lines):
        if ln == "TV" and i + 1 < len(lines):
            tv = int(lines[i + 1])
        if ln == "TS" and i + 1 < len(lines):
            ts = int(lines[i + 1])
    return tv, ts


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def has_x86_code(path):
    """正向 ELF 必须同时带 SSE4.2 与 SSE2 两条路径的指令。"""
    with open(path, "rb") as f:
        d = f.read()
    gtq = re.compile(b"\x66[\x40-\x4f]?\x0f\x38\x37").search(d) is not None
    shuf = re.compile(b"\x66[\x40-\x4f]?\x0f\x70").search(d) is not None
    shl = re.compile(b"\x66[\x40-\x4f]?\x0f\x72").search(d) is not None
    ld = re.compile(b"\xf3[\x40-\x4f]?\x0f\x6f").search(d) is not None
    st = re.compile(b"\xf3[\x40-\x4f]?\x0f\x7f").search(d) is not None
    return gtq, shuf, shl, ld, st


def has_a64_code(path):
    """A64 产物里必须有 AVXF 的 NEON 序列（uqsub/cmeq/bsl/dup 的编码）。"""
    with open(path, "rb") as f:
        d = f.read()
    need = {
        "uqsub": bytes.fromhex("b32ef36e"),
        "cmeq": bytes.fromhex("739ae04e"),
        "bsl": bytes.fromhex("331e706e"),
        "dup": bytes.fromhex("120c084e"),
    }
    return {k: (v in d) for k, v in need.items()}


POS_FNS = ["run_floyd"]
REF_FNS = ["ref_floyd"]
NM_FNS = ["neg_dep_chain", "neg_index_alias", "neg_write_same_elem",
          "neg_stride", "neg_step2", "neg_gt", "neg_store_val",
          "neg_extra_let", "neg_ptr_mismatch", "neg_else", "neg_order"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.environ.get("QLMC", DEFAULT_QLMC))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""))
    ap.add_argument("--no-perf", action="store_true")
    ap.add_argument("--perf-min-ratio", type=float, default=1.5)
    ap.add_argument("--qemu-a64", default="qemu-aarch64")
    ap.add_argument("--qemu-x86", default="qemu-x86_64")
    args = ap.parse_args()

    print("== auto_vec_floyd_test：自动向量化 v6（Floyd min-plus 行更新 → AVXF）==")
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
    base = args.baseline or None
    os.makedirs(BUILD, exist_ok=True)

    src = "tests/auto_vec_floyd.qma"
    src_neg = "tests/auto_vec_floyd_neg.qma"
    src_x86 = "tests/auto_vec_floyd_x86.qma"
    qemu_a64 = shutil.which(args.qemu_a64)
    qemu_x86 = shutil.which(args.qemu_x86)

    # ---- 1) 正向夹具：构建 + 运行 ----
    print("-- 1) 正向夹具 --")
    elf = os.path.join(BUILD, "auto_vec_floyd.elf")
    oks, so, se = build(args.qlmc, src, elf, "elf")
    if not oks:
        bad("正向夹具构建失败：" + se.decode("utf-8", "replace")[-400:])
        print(f"\n== 汇总：PASS={PASS} FAIL={FAIL} SKIP={SKIP} ==")
        return 1
    r = run_product(elf)
    if r is None:
        bad("正向夹具无法运行")
        new_out = b""
    elif r.returncode != 0:
        bad("正向夹具 rc=%d stderr=%r" % (r.returncode, r.stderr[-300:]))
        new_out = r.stdout
    elif b"AUTOVEC_FLOYD_OK" not in r.stdout:
        bad("正向夹具缺少 AUTOVEC_FLOYD_OK：%r" % r.stdout[-200:])
        new_out = r.stdout
    else:
        ok("正向夹具 rc=0、AUTOVEC_FLOYD_OK（各段标量参照全等）")
        new_out = r.stdout

    # ---- 2) IR 层 ----
    print("-- 2) IR 层：AVXF 出现 / 不出现 --")
    for fn in POS_FNS:
        txt = irdump(args.qlmc, src, fn)
        if txt is None:
            bad("irdump %s 失败" % fn)
        elif "AVXF" in txt:
            ok("irdump %s 有 AVXF" % fn)
        else:
            bad("irdump %s 缺 AVXF（形状应命中）" % fn)
    for fn in REF_FNS:
        txt = irdump(args.qlmc, src, fn)
        if txt is None:
            bad("irdump %s 失败" % fn)
        elif "AVXF" not in txt:
            ok("irdump %s 无 AVXF（标量参照）" % fn)
        else:
            bad("irdump %s 竟有 AVXF（不该向量化）" % fn)
    neg_elf = os.path.join(BUILD, "auto_vec_floyd_neg.elf")
    oks_neg, _, se_neg = build(args.qlmc, src_neg, neg_elf, "elf")
    if not oks_neg:
        bad("负向夹具构建失败：" + se_neg.decode("utf-8", "replace")[-400:])
    else:
        rn = run_product(neg_elf)
        if rn is None or rn.returncode != 0 or b"AUTOVEC_FLOYD_NEG_OK" not in rn.stdout:
            bad("负向夹具运行失败：rc=%s" % (None if rn is None else rn.returncode))
        else:
            ok("负向夹具 rc=0、AUTOVEC_FLOYD_NEG_OK")
        for fn in NM_FNS:
            txt = irdump(args.qlmc, src_neg, fn)
            if txt is None:
                bad("irdump %s 失败" % fn)
            elif "AVXF" not in txt:
                ok("irdump %s 无 AVXF（负向）" % fn)
            else:
                bad("irdump %s 竟有 AVXF（负向形状不该向量化）" % fn)

    # ---- 3) 机器码层 ----
    print("-- 3) 机器码层 --")
    gtq, shuf, shl, ld, st = has_x86_code(elf)
    if gtq and shuf and shl and ld and st:
        ok("正向 ELF 含 SSE4.2 pcmpgtq + SSE2 pshufd/pslld + movdqu 载/存")
    else:
        bad("正向 ELF 缺编码：pcmpgtq=%s pshufd=%s pslld=%s ld=%s st=%s"
            % (gtq, shuf, shl, ld, st))

    # ---- 4) 运行期两路：原生 SSE4.2 与 qemu 无 SSE4.2（SSE2 基线）----
    print("-- 4) 运行期两路（SSE4.2 / SSE2 基线）--")
    if qemu_x86:
        # 用 qemu 跑同一个 ELF；-cpu core2duo 没有 SSE4.2 → 走 SSE2 路径
        rq = run([qemu_x86, "-cpu", "core2duo", elf], timeout=900)
        if rq.returncode != 0:
            bad("qemu-x86_64 core2duo 运行失败 rc=%d stderr=%r"
                % (rq.returncode, rq.stderr[-300:]))
        elif rq.stdout == new_out:
            ok("qemu-x86_64 -cpu core2duo（SSE2 基线路径）stdout 与原生 ELF 相同")
        else:
            bad("SSE2 基线路径 stdout 与原生 ELF 不同")
        rq2 = run([qemu_x86, "-cpu", "max", elf], timeout=900)
        if rq2.returncode == 0 and rq2.stdout == new_out:
            ok("qemu-x86_64 -cpu max stdout 与原生 ELF 相同")
        else:
            bad("qemu-x86_64 -cpu max 运行/输出不一致")
    else:
        skip("找不到 qemu-x86_64（SSE2 基线路径未执行）")

    # ---- 5) --check-opt ----
    print("-- 5) --check-opt 优化期自检 --")
    co = os.path.join(BUILD, "auto_vec_floyd_co.elf")
    oks_co, _, se_co = build(args.qlmc, src, co, "elf", ["--check-opt"])
    if not oks_co:
        bad("--check-opt 构建失败：" + se_co.decode("utf-8", "replace")[-400:])
    else:
        ok("--check-opt 构建通过（use/def 计数自检一致）")

    # ---- 6) A64 / qemu ----
    print("-- 6) A64 / qemu --")
    a64 = os.path.join(BUILD, "auto_vec_floyd.a64")
    oks_a, _, se_a = build(args.qlmc, src, a64, "arm64")
    if not oks_a:
        bad("正向夹具 arm64 构建失败：" + se_a.decode("utf-8", "replace")[-300:])
    else:
        codes = has_a64_code(a64)
        if all(codes.values()):
            ok("正向 A64 产物含 NEON uqsub/cmeq/bsl/dup 编码")
        else:
            bad("正向 A64 产物缺 NEON 编码：%r" % (codes,))
        if qemu_a64:
            ra = run_product(a64, timeout=900)
            if ra is not None and ra.returncode == 0 and ra.stdout == new_out:
                ok("qemu-aarch64 正向产物 stdout 与 x86 ELF 逐字节相同")
            else:
                bad("qemu-aarch64 正向失败：rc=%s"
                    % (None if ra is None else ra.returncode))
        else:
            skip("找不到 qemu-aarch64（A64 运行项跳过）")
    neg_a64 = os.path.join(BUILD, "auto_vec_floyd_neg.a64")
    oks_na, _, se_na = build(args.qlmc, src_neg, neg_a64, "arm64")
    if oks_na and qemu_a64 and oks_neg:
        rna = run_product(neg_a64, timeout=900)
        ren = run_product(neg_elf)
        if (rna is not None and rna.returncode == 0 and ren is not None
                and rna.stdout == ren.stdout):
            ok("qemu-aarch64 负向产物 stdout 与 x86 ELF 逐字节相同")
        else:
            bad("qemu-aarch64 负向 stdout 不一致")
    elif not oks_na:
        bad("负向夹具 arm64 构建失败：" + se_na.decode("utf-8", "replace")[-300:])

    # ---- 7) PE 路径 ----
    print("-- 7) PE 路径（wine） --")
    win = os.path.join(BUILD, "auto_vec_floyd.exe")
    oks_w, _, se_w = build(args.qlmc, src, win, "win")
    if not oks_w:
        bad("正向夹具 PE 构建失败：" + se_w.decode("utf-8", "replace")[-300:])
    elif exe_runner(win) is None:
        skip("缺 wine（PE 运行项跳过）")
    else:
        rw = run_product(win)
        if rw is None or rw.returncode != 0 or rw.stdout != new_out:
            bad("PE 正向运行 stdout 与 ELF 不同（rc=%s）"
                % (None if rw is None else rw.returncode))
        else:
            ok("PE 正向产物 stdout 与 ELF 逐字节相同")

    # ---- 8) XMM/f64 专项 + 性能 ----
    print("-- 8) XMM/f64 专项与性能 --")
    x86elf = os.path.join(BUILD, "auto_vec_floyd_x86.elf")
    oks_x, _, se_x = build(args.qlmc, src_x86, x86elf, "elf")
    if not oks_x:
        bad("x86 专项夹具构建失败：" + se_x.decode("utf-8", "replace")[-400:])
    else:
        rx = run_product(x86elf)
        if rx is None or rx.returncode != 0 or b"AUTOVEC_FLOYD_X86_OK" not in rx.stdout:
            bad("x86 专项夹具失败：rc=%s stderr=%r"
                % (None if rx is None else rx.returncode,
                   b"" if rx is None else rx.stderr[-300:]))
        else:
            ok("XMM0..7 保存恢复 + f64 跨向量段保持（夹具 assert 全过）")
        if not args.no_perf:
            rt = run_product(x86elf, ["bench"])
            tv, ts = parse_tv_ts(rt)
            if tv is None or ts is None or tv <= 0:
                bad("性能段解析失败：TV=%s TS=%s" % (tv, ts))
            else:
                ratio = ts / tv
                print("     TS=%d ns  TV=%d ns  TS/TV=%.2fx" % (ts, tv, ratio))
                if ratio >= args.perf_min_ratio:
                    ok("性能段 TS/TV=%.2fx >= %.1fx（向量版内层快于标量参照）"
                       % (ratio, args.perf_min_ratio))
                else:
                    bad("性能段 TS/TV=%.2fx < %.1fx" % (ratio, args.perf_min_ratio))
                if base:
                    b_x86 = os.path.join(BUILD, "base_auto_vec_floyd_x86.elf")
                    oks_bx, _, _ = build(base, src_x86, b_x86, "elf")
                    if not oks_bx:
                        bad("baseline 构建 x86 专项失败")
                    else:
                        rbt = run_product(b_x86, ["bench"])
                        btv, bts = parse_tv_ts(rbt)
                        if btv is None or btv <= 0:
                            bad("baseline 性能段解析失败：%s" % (btv,))
                        else:
                            br = btv / tv
                            print("     baseline_TV=%d ns  new_TV=%d ns  A/B=%.2fx"
                                  % (btv, tv, br))
                            if br >= args.perf_min_ratio:
                                ok("baseline_TV/new_TV=%.2fx >= %.1fx"
                                   % (br, args.perf_min_ratio))
                            else:
                                bad("baseline_TV/new_TV=%.2fx < %.1fx"
                                    % (br, args.perf_min_ratio))

    # ---- 9) baseline A/B（产物逐字节）----
    if base:
        print("-- 9) baseline A/B --")
        belf = os.path.join(BUILD, "base_auto_vec_floyd.elf")
        oks_b, _, se_b = build(base, src, belf, "elf")
        if not oks_b:
            bad("baseline 构建正向夹具失败：" + se_b.decode("utf-8", "replace")[-300:])
        else:
            rb = run_product(belf)
            if rb is None or rb.returncode != 0:
                bad("baseline 正向夹具运行失败")
            elif rb.stdout == new_out:
                ok("正向 stdout 与 baseline 逐字节相同（%d B）" % len(new_out))
            else:
                bad("正向 stdout 与 baseline 不同")
            if sha256(elf) != sha256(belf):
                ok("正向 ELF 产物与 baseline 不同（AVXF 真的生成了）")
            else:
                bad("正向 ELF 产物竟与 baseline 相同（没有生成 AVXF）")
            # --no-avxf：整棵 AST 一条 AVXF 都不发（零 IR / 零 vreg / 零帧槽），
            # 产物必须回到 baseline 的逐字节状态。
            noavxf = os.path.join(BUILD, "auto_vec_floyd_noavxf.elf")
            oks_nx, _, se_nx = build(args.qlmc, src, noavxf, "elf",
                                     ["--no-avxf"])
            if not oks_nx:
                bad("--no-avxf 构建失败：" + se_nx.decode("utf-8", "replace")[-300:])
            elif sha256(noavxf) == sha256(belf):
                ok("--no-avxf 正向 ELF 产物与 baseline 逐字节相同（零痕迹）")
            else:
                bad("--no-avxf 正向 ELF 产物与 baseline 不同（有残留痕迹）")
        if oks_neg and os.path.exists(neg_elf):
            bneg = os.path.join(BUILD, "base_auto_vec_floyd_neg.elf")
            oks_bn, _, _ = build(base, src_neg, bneg, "elf")
            if not oks_bn:
                bad("baseline 构建负向夹具失败")
            elif sha256(neg_elf) == sha256(bneg):
                ok("负向夹具 ELF 产物与 baseline 逐字节相同（非匹配不变）")
            else:
                bad("负向夹具 ELF 产物与 baseline 不同（非匹配形状被误改）")
        if oks_a:
            ba64 = os.path.join(BUILD, "base_auto_vec_floyd.a64")
            oks_ba, _, _ = build(base, src, ba64, "arm64")
            if not oks_ba:
                bad("baseline 构建正向 arm64 失败")
            elif sha256(a64) != sha256(ba64):
                ok("正向 A64 产物与 baseline 不同（A64 侧 NEON AVXF 真的生成了）")
            else:
                bad("正向 A64 产物与 baseline 相同（A64 侧没有生成 AVXF）")
        if oks_na:
            bna = os.path.join(BUILD, "base_auto_vec_floyd_neg.a64")
            oks_bna, _, _ = build(base, src_neg, bna, "arm64")
            if not oks_bna:
                bad("baseline 构建负向 arm64 失败")
            elif sha256(neg_a64) == sha256(bna):
                ok("负向夹具 A64 产物与 baseline 逐字节相同（A64 侧非匹配不变）")
            else:
                bad("负向夹具 A64 产物与 baseline 不同")

    print("\n== 汇总：PASS=%d FAIL=%d SKIP=%d ==" % (PASS, FAIL, SKIP))
    if FAILS:
        print("失败项：")
        for f in FAILS:
            print("  - " + f)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
