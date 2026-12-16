#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_copy_test.py —— **自动向量化 v5**（mem_load64/mem_store64 拷贝循环
→ SSE2 movdqu 批量拷贝，`OP_AVXM`）的端到端判据 + stage-0 XMM 对齐回归。

被测特性：编译器自己认出（不靠 @simd）
    while k < B  { mem_store64(dst, k, mem_load64(src, k)); k = k + 1 }
    while k <= B { mem_store64(dst, k, mem_load64(src, k)); k = k + 1 }
（k 可写 int 局部；B/dst/src 是 int 变量且互不相同），发运行期守卫 +
`OP_AVXM`（16 字节/块、2 块/轮 movdqu 拷贝），剩余 0/1 个元素由原标量循环
收尾；不匹配 = 零 IR / 零 vreg / 零帧槽。只在 x86-64 ELF/PE 生效。

判据（逐条有实测输出，不假绿）：
  1. 正向夹具 `tests/auto_vec_copy.qma`：ELF 运行 rc=0、以 `AUTOVEC_COPY_OK`
     收尾；夹具内每段与"3 语句标量参照"逐元素比较（assert）。覆盖 < / <=
     各尺寸、k 非零起点、重叠（右移/左移/自拷贝）、大整数、XMM4/5 保存恢复。
  2. IR 层：正向夹具里 8 个正向函数必须出现 `AVXM`；3 个标量参照函数 +
     负向夹具 `tests/auto_vec_copy_nomatch.qma` 的 9 个函数一个都不许有。
  3. 机器码层：正向 ELF 产物里必须有 `movdqu` 装载（F3 0F 6F）、存储
     （F3 0F 7F）与 `rep movsb`（F3 A4）—— 小段走 SSE2、大段（>=1024 B）
     走 ERMS rep movsb 两条路径都要真的发射出来。
  4. 非匹配产物逐字节不变（给 `--baseline` 时）：负向夹具 ELF 产物 sha256
     与 baseline 相同；正向夹具 ELF 产物必须**不同**（AVXM 真的生成了）；
     两个夹具的 `--target arm64` 产物与 baseline 逐字节相同（A64 见不到 AVXM）。
  5. stdout 与 baseline 逐字节相同（正向夹具；负向夹具也顺带比）。
  6. `--check-opt` 编正向夹具：优化期 use/def 自检必须通过（`OP_AVXM` 的
     dst 地址是**被读**的，漏登记会让 self-check exit 2 或静默错值）。
  7. PE 路径：正向夹具 `--target win` 跑 wine，stdout 与 ELF 逐字节相同
     （缺 wine 时 SKIP，不算 PASS）。
  8. 性能：`./elf bench` 输出 `TV`（2 语句向量循环 min-of-5）与 `TS`
     （3 语句标量参照 min-of-5），要求 `TS/TV >= 1.5`；给 baseline 时还要求
     `baseline_TV / new_TV >= 1.5`（baseline 的 2 语句循环是纯标量）。
  9. stage-0 回归：`tests/xmm_unaligned.qma` 在 stage-0 native 上必须 rc=0
     （修前 stage-0 的 `movdqu_mr` 写成 66 前缀 = movdqa，非 16 对齐
     `xmm_store` 直接 SIGSEGV；v5.62 修为 F3 = movdqu）。

用法：
    python3 tests/auto_vec_copy_test.py --qlmc build/qlmc.exe
    python3 tests/auto_vec_copy_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
    python3 tests/auto_vec_copy_test.py --no-perf
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec_copy")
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


def run(cmd, timeout=600):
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


def run_product(exe, args=None, timeout=300):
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


def has_movdqu(path):
    """粗判产物里有没有 AVXM 的两种拷贝指令形态：
    movdqu 装载（F3 0F 6F）/ 存储（F3 0F 7F）与 `rep movsb`（F3 A4）。"""
    with open(path, "rb") as f:
        d = f.read()
    ld = re.compile(b"\xf3[\x40-\x4f]?\x0f\x6f").search(d) is not None
    st = re.compile(b"\xf3[\x40-\x4f]?\x0f\x7f").search(d) is not None
    rp = re.compile(b"\xf3\xa4").search(d) is not None
    return ld, st, rp


POS_FNS = ["run_copy_lt", "run_copy_le", "run_copy_from", "keep_xmm_copy",
           "bench_vec", "overlap_right_case", "overlap_left_case",
           "self_copy_case"]
NEG_FNS = ["ref_copy_lt", "ref_copy_le", "ref_copy_from", "bench_scalar"]
NM_FNS = ["neg_three", "neg_step2", "neg_if", "neg_index_expr",
          "neg_val_expr", "neg_store8", "neg_gt", "neg_lit_bound",
          "neg_write_dst"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.environ.get("QLMC", DEFAULT_QLMC))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""))
    ap.add_argument("--no-perf", action="store_true")
    ap.add_argument("--perf-min-ratio", type=float, default=1.5)
    args = ap.parse_args()

    print("== auto_vec_copy_test：自动向量化 v5（拷贝循环 → SSE2 批量拷贝）==")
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

    src = "tests/auto_vec_copy.qma"
    src_nm = "tests/auto_vec_copy_nomatch.qma"
    src_x = "tests/xmm_unaligned.qma"

    # ---- 1) 正向夹具：构建 + 运行 ----
    print("-- 1) 正向夹具 --")
    elf = os.path.join(BUILD, "auto_vec_copy.elf")
    oks, so, se = build(args.qlmc, src, elf, "elf")
    if not oks:
        bad("正向夹具构建失败：" + se.decode("utf-8", "replace")[-400:])
        print(f"\n== 汇总：PASS={PASS} FAIL={FAIL} SKIP={SKIP} ==")
        return 1
    os.chmod(elf, 0o755)
    r = run_product(elf)
    if r is None:
        bad("正向夹具无法运行")
    elif r.returncode != 0:
        bad("正向夹具 rc=%d stderr=%r" % (r.returncode, r.stderr[-300:]))
    elif b"AUTOVEC_COPY_OK" not in r.stdout:
        bad("正向夹具缺少 AUTOVEC_COPY_OK：%r" % r.stdout[-200:])
    else:
        ok("正向夹具 rc=0、AUTOVEC_COPY_OK（各段标量参照全等）")
    new_out = r.stdout if r is not None else b""

    # ---- 2) IR 层 ----
    print("-- 2) IR 层：AVXM 出现 / 不出现 --")
    for fn in POS_FNS:
        txt = irdump(args.qlmc, src, fn)
        if txt is None:
            bad("irdump %s 失败" % fn)
        elif "AVXM" in txt:
            ok("irdump %s 有 AVXM" % fn)
        else:
            bad("irdump %s 缺 AVXM（形状应命中）" % fn)
    for fn in NEG_FNS:
        txt = irdump(args.qlmc, src, fn)
        if txt is None:
            bad("irdump %s 失败" % fn)
        elif "AVXM" not in txt:
            ok("irdump %s 无 AVXM（标量参照）" % fn)
        else:
            bad("irdump %s 竟有 AVXM（不该向量化）" % fn)
    nm_elf = os.path.join(BUILD, "auto_vec_copy_nomatch.elf")
    oks_nm, so_nm, se_nm = build(args.qlmc, src_nm, nm_elf, "elf")
    if not oks_nm:
        bad("负向夹具构建失败：" + se_nm.decode("utf-8", "replace")[-400:])
    else:
        if os.path.exists(nm_elf):
            os.chmod(nm_elf, 0o755)
        for fn in NM_FNS:
            txt = irdump(args.qlmc, src_nm, fn)
            if txt is None:
                bad("irdump %s 失败" % fn)
            elif "AVXM" not in txt:
                ok("irdump %s 无 AVXM（负向）" % fn)
            else:
                bad("irdump %s 竟有 AVXM（负向形状不该向量化）" % fn)
        rn = run_product(nm_elf)
        if rn is None or rn.returncode != 0 or b"AUTOVEC_COPY_NOMATCH_OK" not in rn.stdout:
            bad("负向夹具运行失败：rc=%s" % (None if rn is None else rn.returncode))
        else:
            ok("负向夹具 rc=0、AUTOVEC_COPY_NOMATCH_OK")

    # ---- 3) 机器码层 ----
    print("-- 3) 机器码层 --")
    ld, st, rp = has_movdqu(elf)
    if ld and st and rp:
        ok("正向 ELF 产物含 movdqu 装载/存储（F3 0F 6F/7F）与 rep movsb（F3 A4）")
    else:
        bad("正向 ELF 产物缺拷贝编码：load=%s store=%s rep=%s" % (ld, st, rp))

    # ---- 4) --check-opt（use/def 自检） ----
    print("-- 4) --check-opt 优化期自检 --")
    co = os.path.join(BUILD, "auto_vec_copy_co.elf")
    oks_co, so_co, se_co = build(args.qlmc, src, co, "elf", ["--check-opt"])
    if not oks_co:
        bad("--check-opt 构建失败：" + se_co.decode("utf-8", "replace")[-400:])
    else:
        ok("--check-opt 构建通过（use/def 计数自检一致）")

    # ---- 5) 与 baseline 的 A/B ----
    if base:
        print("-- 5) baseline A/B --")
        belf = os.path.join(BUILD, "base_auto_vec_copy.elf")
        oks_b, so_b, se_b = build(base, src, belf, "elf")
        if not oks_b:
            bad("baseline 构建正向夹具失败：" + se_b.decode("utf-8", "replace")[-300:])
        else:
            os.chmod(belf, 0o755)
            rb = run_product(belf)
            if rb is None or rb.returncode != 0:
                bad("baseline 正向夹具运行失败")
            else:
                if rb.stdout == new_out:
                    ok("正向 stdout 与 baseline 逐字节相同（%d B）" % len(new_out))
                else:
                    bad("正向 stdout 与 baseline 不同")
            if sha256(elf) != sha256(belf):
                ok("正向 ELF 产物与 baseline 不同（AVXM 真的生成了）")
            else:
                bad("正向 ELF 产物竟与 baseline 相同（没有生成 AVXM）")
        # 负向夹具：产物必须逐字节相同
        if oks_nm and os.path.exists(nm_elf):
            bnm = os.path.join(BUILD, "base_auto_vec_copy_nomatch.elf")
            oks_bnm, _, se_bnm = build(base, src_nm, bnm, "elf")
            if not oks_bnm:
                bad("baseline 构建负向夹具失败：" + se_bnm.decode("utf-8", "replace")[-300:])
            elif sha256(nm_elf) == sha256(bnm):
                ok("负向夹具 ELF 产物与 baseline 逐字节相同（非匹配不变）")
            else:
                bad("负向夹具 ELF 产物与 baseline 不同（非匹配形状被误改）")
        # arm64：负向夹具（无 x86 专用内建）必须逐字节相同；
        # 正向夹具用了 `xmm_load/xmm_store`（x86-only），两侧都应在 A64 上拒绝
        # （拒绝行为一致即可）。
        a64 = os.path.join(BUILD, "auto_vec_copy_nomatch.a64")
        b64 = os.path.join(BUILD, "base_auto_vec_copy_nomatch.a64")
        ok1, _, e1 = build(args.qlmc, src_nm, a64, "arm64")
        ok2, _, e2 = build(base, src_nm, b64, "arm64")
        if ok1 and ok2:
            if sha256(a64) == sha256(b64):
                ok("auto_vec_copy_nomatch arm64 产物与 baseline 逐字节相同")
            else:
                bad("auto_vec_copy_nomatch arm64 产物与 baseline 不同（A64 不该见 AVXM）")
        else:
            bad("auto_vec_copy_nomatch arm64 构建失败：new=%s base=%s" % (ok1, ok2))
        pa = os.path.join(BUILD, "auto_vec_copy_pos.a64")
        pb = os.path.join(BUILD, "base_auto_vec_copy_pos.a64")
        ok1, _, e1 = build(args.qlmc, src, pa, "arm64")
        ok2, _, e2 = build(base, src, pb, "arm64")
        if (not ok1) and (not ok2):
            ok("正向夹具（xmm_* 为 x86-only）两侧 arm64 都按预期拒绝")
        else:
            bad("正向夹具 arm64 拒绝行为不一致：new=%s base=%s" % (ok1, ok2))

    # ---- 6) PE 路径 ----
    print("-- 6) PE 路径（wine） --")
    pe = os.path.join(BUILD, "auto_vec_copy.exe")
    oks_pe, _, se_pe = build(args.qlmc, src, pe, "win")
    if not oks_pe:
        bad("PE 构建失败：" + se_pe.decode("utf-8", "replace")[-300:])
    elif exe_runner("x") is None:
        skip("本机没有 wine，PE 实跑跳过")
    else:
        rp = run_product(pe)
        if rp is None:
            bad("PE 产物运行失败")
        elif rp.returncode != 0:
            bad("PE 产物 rc=%d stderr=%r" % (rp.returncode, rp.stderr[-200:]))
        elif rp.stdout == new_out:
            ok("PE stdout 与 ELF 逐字节相同（%d B）" % len(rp.stdout))
        else:
            bad("PE stdout 与 ELF 不同")

    # ---- 7) 性能 ----
    if not args.no_perf:
        print("-- 7) 性能（bench：向量 2 语句 vs 标量参照 3 语句） --")

        def bench_min(exe, tries=3):
            """同一产物跑 tries 次 bench，TV/TS 各取最小值（共享机负载噪声兜底）。"""
            best_tv = best_ts = None
            for _ in range(tries):
                rr = run_product(exe, ["bench"])
                v, s = parse_tv_ts(rr)
                if v is None or s is None:
                    continue
                if best_tv is None or v < best_tv:
                    best_tv = v
                if best_ts is None or s < best_ts:
                    best_ts = s
            return best_tv, best_ts

        tv, ts = bench_min(elf)
        if tv is None or ts is None:
            bad("bench 输出解析失败")
        else:
            ratio = (ts / tv) if tv > 0 else 0.0
            msg = "TS/TV = %d/%d = %.2fx（要求 >= %.2f；3 次取 min）" % (
                ts, tv, ratio, args.perf_min_ratio)
            if ratio >= args.perf_min_ratio:
                ok(msg)
            else:
                bad(msg)
            if base:
                belf2 = os.path.join(BUILD, "base_auto_vec_copy.elf")
                if os.path.exists(belf2):
                    btv, bts = bench_min(belf2)
                    if btv is None:
                        bad("baseline bench 输出解析失败")
                    else:
                        br = (btv / tv) if tv > 0 else 0.0
                        m2 = "baseline_TV/new_TV = %d/%d = %.2fx（要求 >= %.2f；3 次取 min）" % (
                            btv, tv, br, args.perf_min_ratio)
                        if br >= args.perf_min_ratio:
                            ok(m2)
                        else:
                            bad(m2)

    # ---- 8) stage-0 XMM 对齐回归（xmm_unaligned.qma） ----
    print("-- 8) stage-0 xmm_store 非对齐回归 --")
    cli = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
    if not os.path.isfile(cli):
        skip("找不到 tools/stage0/qlm_cli.py")
    else:
        s0 = os.path.join(BUILD, "xmm_unaligned.stage0")
        r0 = run([sys.executable, cli, "build", src_x, "--target", "native",
                  "-o", s0], timeout=900)
        if r0.returncode != 0 or not os.path.exists(s0):
            bad("stage-0 构建 xmm_unaligned 失败：" + r0.stderr.decode("utf-8", "replace")[-300:])
        else:
            os.chmod(s0, 0o755)
            rr = run_product(s0)
            if rr is None or rr.returncode != 0:
                bad("stage-0 xmm_unaligned rc=%s（movdqa 非对齐缺陷？）" %
                    (None if rr is None else rr.returncode))
            elif b"XMM_UNALIGNED_OK" not in rr.stdout or not rr.stdout.startswith(b"0\n"):
                bad("stage-0 xmm_unaligned 输出不对：%r" % rr.stdout[:120])
            else:
                ok("stage-0 native xmm_unaligned rc=0、diff=0（非对齐 xmm_store 不崩）")
        # xmm_unaligned 的 qlmc ELF 与 stage-0 输出逐字节相同
        xelf = os.path.join(BUILD, "xmm_unaligned.elf")
        okx, _, sex = build(args.qlmc, src_x, xelf, "elf")
        if not okx:
            bad("qlmc 构建 xmm_unaligned 失败：" + sex.decode("utf-8", "replace")[-300:])
        else:
            os.chmod(xelf, 0o755)
            rx = run_product(xelf)
            if rx is not None and rx.returncode == 0 and os.path.exists(s0):
                r0b = run_product(s0)
                if r0b is not None and rx.stdout == r0b.stdout:
                    ok("xmm_unaligned：qlmc ELF == stage-0 native（逐字节）")
                else:
                    bad("xmm_unaligned：qlmc ELF 与 stage-0 native 输出不同")
            else:
                bad("qlmc xmm_unaligned 运行失败")

    print("\n== 汇总：PASS=%d FAIL=%d SKIP=%d ==" % (PASS, FAIL, SKIP))
    if FAILS:
        for f in FAILS:
            print("  FAIL: " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
