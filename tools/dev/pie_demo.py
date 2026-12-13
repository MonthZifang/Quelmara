#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ET_DYN(PIE) 寻址实证的一键复现 + 断言。

跑四种模式，断言「预期行为」，把「绝对地址在 ET_DYN 下必坏、PC 相对不变、
数据段里的地址槽要一次性运行期修正」三件事变成可回归的测试。

用法：
  python3 tools/dev/pie_demo.py            # 需要 qemu-aarch64
  python3 tools/dev/pie_demo.py -v         # 打印每条命令与原始输出

退出码：0 = 全部符合预期；1 = 有偏差（打印明细）。
"""

import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
GEN = os.path.join(HERE, "gen_pie_bss_arm64.py")
BUILD = os.path.join(ROOT, "build")

# (模式, e_type, 期望 rc, 期望 stdout 片段, 期望 stderr 片段)
# 负例统一走 -strace：errno 与出错地址只有 strace 才看得到
EXPECT = [
    ("pie", "dyn", 0, ["hello, pie-a64", "bss0=0", " val=5", " data=7", "ok"], []),
    ("abs", "dyn", 139, [], ["errno=14", "Bad address", "SIGSEGV"]),
    ("vtable", "dyn", 139, ["hello, pie-a64", " data=7"], ["SIGSEGV"]),
    ("vtable-fix", "dyn", 0, ["hello, pie-a64", "bss0=0", " val=5", " data=7",
                              " blr=1", "ok"], []),
    # 对照：同一份代码在 ET_EXEC 下绝对地址是合法的
    ("abs", "exec", 0, ["hello, pie-a64", "bss0=0", " val=5", " data=7", "ok"], []),
    ("pie", "exec", 0, ["hello, pie-a64", "bss0=0", " val=5", " data=7", "ok"], []),
]


def run(cmd, verbose):
    if verbose:
        print("  $", " ".join(cmd))
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    qemu = shutil.which("qemu-aarch64")
    if not qemu:
        print("SKIP: 没有 qemu-aarch64（本机无执行级验证能力）")
        return 0

    os.makedirs(BUILD, exist_ok=True)
    bad = 0
    for mode, etype, want_rc, want_out, want_err in EXPECT:
        tag = f"{mode}_{etype}"
        out = os.path.join(BUILD, f"pie_{tag}")
        g = run([sys.executable, GEN, "-o", out, "--mode", mode,
                 "--etype", etype], args.verbose)
        if g.returncode != 0:
            print(f"FAIL gen {tag}: {g.stderr.strip()}")
            bad += 1
            continue
        r = run([qemu, "-strace", out], args.verbose)
        text = r.stdout + r.stderr
        # subprocess 用负值表示「被信号杀死」，换算成 shell 的 128+N
        eff_rc = 128 - r.returncode if r.returncode < 0 else r.returncode
        problems = []
        if eff_rc != want_rc:
            problems.append(f"rc={eff_rc} != {want_rc}")
        for frag in want_out:
            if frag not in r.stdout:
                problems.append(f"缺少输出 {frag!r}")
        for frag in want_err:
            if frag not in text:
                problems.append(f"缺少 stderr {frag!r}")
        if problems:
            bad += 1
            print(f"FAIL {tag}: " + "; ".join(problems))
            if args.verbose:
                print("  stdout:", repr(r.stdout))
                print("  stderr:", repr(r.stderr))
        else:
            print(f"ok   {tag:12s} rc={eff_rc}"
                  f"  输出 {len(r.stdout.splitlines())} 行 符合预期")
            if args.verbose:
                print("  stdout:", repr(r.stdout))
                print("  stderr:", repr(r.stderr))

    print(f"\n{'PASS' if not bad else 'FAIL'}  {len(EXPECT) - bad}/{len(EXPECT)}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
