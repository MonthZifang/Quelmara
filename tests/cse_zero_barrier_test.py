"""v5.61：CSE 跨 OP_ZERO（聚合零初始化）的静默错值回归（qlmc-only，三端）。

背景：`let x: Agg`（无初始化）发射 `OP_ADDRV + OP_ZERO`，`OP_ZERO` 的 x86-64
发射器发 `call RT_ZERO`（`__zero`：实参走 r8，内部 `add r8,16`）。分配器
`_alloc` 的 cp[]「跨调用」屏障清单曾漏掉 OP_ZERO，于是 CSE 把「零初始化声明
前后各算一次的同一纯表达式」合并成一个临时值、该值 `crosses==0` 留在 r8 被
清 → 静默错值。修前实测（master eb6915fa / 编译器 0cadf0b8）：

    ELF: 140735352588912 140735352588912 140735352588912 140735352588896 23 0
    PE : 16908008 16908008 16908008 16907992 23 0
    A64: 23 23 60 23 23 0            ← A64 的 RT_ZERO 恰好不清临时池，非"修好"

本夹具是 **qlmc-only**（stage-0 不接受无初始化聚合声明，见
`tests/cse_zero_barrier.qma` 头注释），所以不走 CASES 的差分档；判据是
三端（ELF 原生 / PE+wine / arm64+qemu）各自的期望 stdout 逐字节 + 两次运行
一致 + stdout 不含大整数（栈垃圾特征）。缺 wine/qemu 时 SKIP 并写原因。

用法：
    python3 tests/cse_zero_barrier_test.py [--qlmc build/qlmc.exe] [-v]
"""

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "tests", "cse_zero_barrier.qma")
BUILD = os.path.join(ROOT, "build")
WORK = os.path.join(BUILD, "_cse_zero_barrier")

EXPECT = b"23\n23\n60\n23\n23\n0\n"

PASS = 0
FAIL = 0
SKIP = 0
VERBOSE = False


def ok(msg):
    global PASS
    PASS += 1
    print(f"[PASS] {msg}")


def bad(msg):
    global FAIL
    FAIL += 1
    print(f"[FAIL] {msg}")


def skip(msg):
    global SKIP
    SKIP += 1
    print(f"[SKIP] {msg}")


def _exe_runner(exe):
    """Linux 上跑 PE 必须显式走 wine（见 tests/irdump_test.py 同因）。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def _big_ints(stdout):
    """stdout 里绝对值 > 1e9 的整数（栈垃圾/句柄的特征，不是本夹具语义）。"""
    out = []
    for tok in stdout.split():
        try:
            v = int(tok)
        except ValueError:
            continue
        if abs(v) > 1000000000:
            out.append(v)
    return out


def build(qlmc, target, out):
    cmd = _exe_runner(qlmc)
    if cmd is None:
        return None, b"no wine for PE"
    r = subprocess.run(cmd + ["build", SRC, "--target", target, "-o", out],
                       capture_output=True, cwd=ROOT, timeout=300)
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr)[-400:]
    return out, b""


def run_binary(path, target):
    if target == "elf":
        os.chmod(path, 0o755)
        cmd = [path]
    elif target == "win":
        cmd = _exe_runner(path)
        if cmd is None:
            return None
    else:  # arm64
        qemu = shutil.which("qemu-aarch64")
        if qemu is None:
            return None
        os.chmod(path, 0o755)
        cmd = [qemu, path]
    r = subprocess.run(cmd, capture_output=True, timeout=120, cwd=WORK)
    return r


def main():
    global VERBOSE
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    VERBOSE = args.verbose
    qlmc = args.qlmc

    print(f"编译器：{qlmc}")
    if not os.path.isfile(qlmc):
        print(f"FAIL：找不到编译器 {qlmc}")
        return 2
    if not os.path.isfile(SRC):
        print(f"FAIL：找不到夹具 {SRC}")
        return 2
    os.makedirs(WORK, exist_ok=True)

    for target, tag in (("elf", "ELF"), ("win", "PE(wine)"), ("arm64", "arm64(qemu)")):
        out = os.path.join(WORK, f"cz_{target}")
        if target == "win" and os.name != "nt" and shutil.which("wine") is None:
            skip(f"{tag}：本机没有 wine")
            continue
        if target == "arm64" and shutil.which("qemu-aarch64") is None:
            skip(f"{tag}：本机没有 qemu-aarch64")
            continue
        if os.path.exists(out):
            os.remove(out)
        path, err = build(qlmc, target, out)
        if path is None:
            bad(f"{tag}：编译失败 {err!r}")
            continue
        r1 = run_binary(path, target)
        r2 = run_binary(path, target)
        if r1 is None or r2 is None:
            skip(f"{tag}：执行器缺失（wine/qemu）")
            continue
        if r1.returncode != 0 or r2.returncode != 0:
            bad(f"{tag}：rc={r1.returncode}/{r2.returncode} stderr={r1.stderr[-160:]!r}")
            continue
        if r1.stdout != r2.stdout:
            bad(f"{tag}：两次运行不一致 {r1.stdout[:80]!r} vs {r2.stdout[:80]!r}")
            continue
        if r1.stdout != EXPECT:
            bad(f"{tag}：期望 {EXPECT!r}，实得 {r1.stdout[:120]!r}"
                f"（大整数 = 栈垃圾，通常是 OP_ZERO 又没进分配器屏障）")
            continue
        big = _big_ints(r1.stdout)
        if big:
            bad(f"{tag}：stdout 出现绝对值 >1e9 的整数 {big[:4]}")
            continue
        ok(f"{tag}：stdout 逐字节 = {EXPECT!r}，两次运行一致")
        if VERBOSE:
            print(f"       产物 {path}（{os.path.getsize(path)} 字节）")

    print(f"\n== 汇总：{PASS} PASS / {FAIL} FAIL / {SKIP} SKIP ==")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
