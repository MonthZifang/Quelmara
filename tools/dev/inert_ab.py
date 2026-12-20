#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inert_ab.py —— 两个 qlmc 编译器的**惰性 A/B**（产物逐字节 + stdout 逐字节）

用途：某次改动声称"只加优化 pass、零发射器改动"时，证明它**没有意外改写任何
产物**。与 `diff_sweep.py` 的区别：那边是 stage-0 vs qlmc（语义侧），这边是
**qlmc(A) vs qlmc(B)**（同一份源码、同一组参数，两份产物逐字节比）。

判据（对每个源文件，默认构建 = 不传 `--no-bounds-check`）：

  * `same`    ：A、B 产物逐字节相同，且两边 stdout + rc 相同；
  * `diff`    ：产物有差异 —— **红**。必须逐个列出来，并证明 stdout 是否仍然相同；
  * `bothfail`：两侧都编不过 —— 不是红（平台专属夹具，如 PE 上编 `syscall`）。

stdout 判据单独跑：产物不同但 stdout 相同 = "产物位移但语义不变"，报
`diff(bin) / same(out)`；stdout 也不同 = 真回归，报 `diff(bin) / DIFF(out)`。

用法：
    python3 tools/dev/inert_ab.py --a /tmp/base/qlmc.exe --b build/qlmc.exe \\
        --files tests/*.qma bench/speed/quelmara/*.qma --jobs 4
    python3 tools/dev/inert_ab.py --a old.exe --b new.exe --dir tests --dir bench/speed/quelmara
    python3 tools/dev/inert_ab.py ... --exe-diff-report /tmp/abdiff.txt   # 只列差异文件

退出码：0 = 无 diff ｜ 1 = 有 diff ｜ 2 = 工具无法开工。
"""
import argparse
import concurrent.futures as cf
import glob
import hashlib
import os
import shutil
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def md5_of(path):
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return None


def runner(exe):
    if os.name == "nt":
        return [exe]
    return ["wine", exe]


def compile_one(exe, src, out, extra, timeout):
    """返回 (ok, rc, stderr_tail)"""
    cmd = runner(exe) + ["build", src, "-o", out] + extra
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                           timeout=timeout,
                           env=dict(os.environ, WINEDEBUG="-all"))
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT", ""
    ok = r.returncode == 0 and os.path.isfile(out)
    return ok, r.returncode, (r.stderr or "")[-300:]


# 基准源（bench/speed/quelmara/*.qma）末尾都会 `print(t1 - t0)` —— 打印的是
# `now_ns()` 的**墙钟耗时**，同一个二进制跑两次都不一样的。这类行必须先抹掉
# 再比 stdout，否则"产物逐字节相同"的结论会被时间噪声淹没成 78 个假 DIFF。
_TS_LINE = re.compile(rb"^\d+$", re.M)


def normalize_stdout(b):
    """抹掉**最后一个非空行**如果是纯数字（基准的 `print(t1 - t0)`）。

    为什么不抹所有纯数字行：绝大多数夹具的**全部**输出就是数字（比如
    `s_get_len_reuse` 只打 `0`），抹光了 stdout 判据就失效了。只抹末尾那
    一行既覆盖基准的耗时行，又不会把语义判据掏空。位数也不设下限 ——
    `b10_ackermann` 的耗时只有 4 位（`1600`），设 6 位会漏。
    """
    if not b:
        return b or b""
    lines = b.split(b"\n")
    nonempty = [x for x in lines if x.strip()]
    # 只有**多行**输出才归一化：单行夹具（`s_get_len_reuse` 只打 `0`）的
    # 唯一输出就是判据本身，抹掉等于放弃判据。
    if len(nonempty) < 2:
        return b
    # 基准的统一形状是 `...  \n T \n <耗时>`（`print("T")` 后面紧跟耗时）。
    # 要求倒数第二行**恰好是 `T`** 才把末行当耗时抹掉 —— 这条标记让
    # "末行是数字"从"可能"变成"确定"，不会误抹真判据（否则 `1\n2` 与
    # `1\n3` 会被归一化成同一个东西，stdout 判据被掏空）。
    idx = None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            if idx is None:
                idx = i
                continue
            if lines[i].strip() == b"T" and _TS_LINE.match(lines[idx].strip()):
                lines[idx] = b"<T>"
            break
    return b"\n".join(lines)


def run_one(exe_path, timeout):
    """跑产物，返回 (rc, stdout_bytes)。"""
    try:
        r = subprocess.run(runner(exe_path), capture_output=True,
                           timeout=timeout,
                           env=dict(os.environ, WINEDEBUG="-all"))
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return "TIMEOUT", b""
    except OSError:
        return "EXEC_ERR", b""


def work_one(args, src, work):
    tag = hashlib.md5(src.encode()).hexdigest()[:10]
    base = os.path.join(work, tag)
    oa = base + "_a.exe"
    ob = base + "_b.exe"
    for p in (oa, ob):
        if os.path.exists(p):
            os.remove(p)
    oka, rca, ea = compile_one(args.a, src, oa, args.extra, args.compile_timeout)
    okb, rcb, eb = compile_one(args.b, src, ob, args.extra, args.compile_timeout)
    if not oka and not okb:
        return dict(src=src, verdict="bothfail", a=None, b=None,
                    rca=rca, rcb=rcb, ea=ea)
    if oka != okb:
        return dict(src=src, verdict="onefail", a=None, b=None,
                    rca=rca, rcb=rcb, ea=ea if not oka else eb)
    ma, mb = md5_of(oa), md5_of(ob)
    bin_same = ma == mb
    out_same = None
    if args.run:
        for p in (oa, ob):
            try:
                os.chmod(p, 0o755)
            except OSError:
                pass
        ra, sa = run_one(oa, args.run_timeout)
        rb, sb = run_one(ob, args.run_timeout)
        out_same = (ra == rb and normalize_stdout(sa) == normalize_stdout(sb))
        res = dict(src=src, a=ma, b=mb, rca=ra, rcb=rb,
                   nout=len(sa), verdict="same" if (bin_same and out_same) else "diff")
        res["bin_same"] = bin_same
        res["out_same"] = out_same
        return res
    return dict(src=src, a=ma, b=mb, verdict="same" if bin_same else "diff",
                bin_same=bin_same, out_same=None)


def main(argv=None):
    ap = argparse.ArgumentParser(description="两个 qlmc 的惰性 A/B（产物逐字节）")
    ap.add_argument("--a", required=True, help="基线编译器（A）")
    ap.add_argument("--b", required=True, help="新编译器（B）")
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--dir", action="append", default=[])
    ap.add_argument("--jobs", "-j", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--compile-timeout", type=float, default=300.0)
    ap.add_argument("--run-timeout", type=float, default=30.0)
    ap.add_argument("--no-run", action="store_true", help="只比产物，不跑 stdout")
    ap.add_argument("--extra-flag", action="append", default=[],
                    help="追加给两边的编译参数，可重复（默认空 = 默认构建）")
    ap.add_argument("--no-bounds-check", action="store_true",
                    help="快捷键：追加 --no-bounds-check（注意：默认构建**不要**加）")
    ap.add_argument("--work", default="/tmp/inert_ab_work")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    args.run = not args.no_run

    args.extra = list(args.extra_flag)
    if args.no_bounds_check:
        args.extra.append("--no-bounds-check")

    for p in (args.a, args.b):
        if not os.path.isfile(p):
            print(f"inert_ab: 找不到编译器 {p}", file=sys.stderr)
            return 2

    files = list(args.files)
    for d in args.dir:
        dp = d if os.path.isabs(d) else os.path.join(ROOT, d)
        files += sorted(glob.glob(os.path.join(dp, "*.qma")))
    files = sorted({os.path.abspath(f) for f in files})
    if not files:
        print("inert_ab: 没有源文件（--files / --dir）", file=sys.stderr)
        return 2

    os.makedirs(args.work, exist_ok=True)
    ma, mb = md5_of(args.a), md5_of(args.b)
    print(f"inert_ab: A={args.a} md5={ma}")
    print(f"          B={args.b} md5={mb}")
    print(f"          源文件 {len(files)} 个，参数={args.extra or ['(默认构建)']}，-j{args.jobs}")

    results = []
    with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(work_one, args, f, args.work): f for f in files}
        for fu in cf.as_completed(futs):
            r = fu.result()
            results.append(r)
            if not args.quiet:
                rel = os.path.relpath(r["src"], ROOT)
                if r["verdict"] == "diff":
                    print(f"  DIFF {rel}")
    results.sort(key=lambda r: r["src"])

    n_same = sum(1 for r in results if r["verdict"] == "same")
    n_diff = [r for r in results if r["verdict"] == "diff"]
    n_both = [r for r in results if r["verdict"] == "bothfail"]
    n_one = [r for r in results if r["verdict"] == "onefail"]
    out_same_all = all(r.get("out_same", True) for r in results if r["verdict"] != "bothfail")

    print()
    print("=" * 70)
    print(f"same={n_same}  diff={len(n_diff)}  bothfail={len(n_both)}  onefail={len(n_one)}"
          f"  总共={len(results)}")
    if n_diff:
        print()
        print("差异清单：")
        for r in n_diff:
            rel = os.path.relpath(r["src"], ROOT)
            bs = "bin=DIFF" if not r.get("bin_same") else "bin=same"
            os_ = ("out=same" if r.get("out_same") else "out=DIFF"
                   if r.get("out_same") is not None else "out=n/a")
            print(f"  {rel:60s} {bs} {os_}  a={r['a']} b={r['b']}")
        print(f"  其中 stdout 相同（仅产物位移）的："
              f"{sum(1 for r in n_diff if r.get('out_same'))}/{len(n_diff)}")
    if n_one:
        print()
        print("单侧编译失败（红）：")
        for r in n_one:
            print(f"  {os.path.relpath(r['src'], ROOT)}  rc_a={r['rca']} rc_b={r['rcb']}")
    if n_both:
        print()
        print(f"两侧都编不过（不算红）{len(n_both)} 个：")
        for r in n_both:
            print(f"  {os.path.relpath(r['src'], ROOT)}  rc={r['rca']}")
    print("=" * 70)
    if n_diff or n_one:
        return 1
    print(f"INERT PASS：{n_same} 个产物逐字节相同"
          + ("，stdout 全部相同" if out_same_all else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
