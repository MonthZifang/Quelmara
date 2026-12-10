#!/usr/bin/env python3
"""单夹具差分：stage-0 vs qlmc，逐行比对 stdout+stderr。

用法：
    python3 tests/one_diff.py <fixture.qma> [--qlmc build/qlmc.exe]

退出码：
    0  两侧一致（这是唯一"通过"）
    1  有分叉（打印 diff）
    2  某一侧编译/运行失败

为什么单独一个脚本：`qlmc_test.py` 是整套跑（几十秒到几分钟），
审计时需要"改一行、跑一个夹具、看 diff"的秒级回路。
"""
import argparse
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGE0 = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
PY = sys.executable


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, timeout=600, **kw)


def build_stage0(src, out):
    r = run([PY, STAGE0, "build", src, "--target", "native", "-o", out])
    if r.returncode != 0:
        return None, ("stage-0 编译失败", r.stdout.decode("utf-8", "replace"),
                      r.stderr.decode("utf-8", "replace"))
    os.chmod(out, 0o755)
    return out, None


def build_qlmc(src, out, qlmc):
    r = run(["wine", qlmc, "build", src, "--target", "elf", "-o", out])
    if r.returncode != 0:
        return None, ("qlmc 编译失败", r.stdout.decode("utf-8", "replace"),
                      r.stderr.decode("utf-8", "replace"))
    os.chmod(out, 0o755)
    return out, None


def execute(path):
    try:
        r = run([path])
    except subprocess.TimeoutExpired:
        return "<TIMEOUT>", 124
    # 差分要抓 stderr（诊断输出也算契约的一部分：eprint / fail-fast）
    return r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace"), r.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fixture")
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    ap.add_argument("-q", "--quiet", action="store_true")
    a = ap.parse_args()

    src = os.path.abspath(a.fixture)
    if not os.path.isfile(src):
        print(f"夹具不存在：{src}")
        return 2

    tmpd = tempfile.mkdtemp(prefix="onediff_")
    e0 = os.path.join(tmpd, "s0.elf")
    e1 = os.path.join(tmpd, "s1.elf")

    _, err0 = build_stage0(src, e0)
    _, err1 = build_qlmc(src, e1, a.qlmc)
    if err0 or err1:
        for tag, e in (("stage-0", err0), ("qlmc", err1)):
            if e:
                print(f"[{tag}] {e[0]}")
                if e[1].strip():
                    print("  stdout:", e[1].strip()[:2000])
                if e[2].strip():
                    print("  stderr:", e[2].strip()[:2000])
        return 2

    out0, rc0 = execute(e0)
    out1, rc1 = execute(e1)
    same = (out0 == out1) and (rc0 == rc1)
    if same:
        if not a.quiet:
            print(f"IDENTICAL  ({len(out0.splitlines())} 行, rc={rc0})")
        return 0

    print(f"DIVERGE  stage-0 rc={rc0} / qlmc rc={rc1}")
    l0 = out0.splitlines()
    l1 = out1.splitlines()
    shown = 0
    for i in range(max(len(l0), len(l1))):
        x = l0[i] if i < len(l0) else "<无>"
        y = l1[i] if i < len(l1) else "<无>"
        if x != y:
            print(f"  L{i+1}: stage-0={x!r}   qlmc={y!r}")
            shown += 1
            if shown >= 40:
                print("  ...（后续差异省略）")
                break
    return 1


if __name__ == "__main__":
    sys.exit(main())