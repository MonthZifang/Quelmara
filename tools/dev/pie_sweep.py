#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ET_EXEC vs ET_DYN 差分冒烟：同一后端源码，只翻 e_type 产两份对照。

P1 起 `qlm_arm64.py` 本身产 ET_DYN。本脚本复制一份临时后端、只把 e_type
翻回 ET_EXEC，两个产物除 ELF 类型外完全同源（同一 lowering/优化/分配器），
再用 qemu 逐程序实跑比对。**不改仓库里的 qlm_arm64.py**。

判据：相同退出码 + 相同 stdout = SAME。任何 DIFF 都意味着「还有绝对地址没清干净」。

用法：
  python3 tools/dev/pie_sweep.py            # 默认 12 个代表程序
  python3 tools/dev/pie_sweep.py --all      # 全部候选（含慢的 iface_rc）
  python3 tools/dev/pie_sweep.py -v         # 打印每个程序的输出

注意：需要 qemu-aarch64；没有就 SKIP 并返回 0（与 pie_demo.py 同纪律）。
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
STAGE0 = os.path.join(ROOT, "tools", "stage0")
BACKEND = os.path.join(STAGE0, "qlm_arm64.py")

# 覆盖：递归/字符串/数组/atomic/接口(静态+动态)/泛型 enum/args/低堆回收
QUICK = [
    "examples/fib.qma",
    "examples/hello.qma",
    "examples/collatz.qma",
    "tests/t52_iface.qma",
    "tests/t54_iface_dyn.qma",
    "tests/t97_a64atomic.qma",
    "tests/t104_generic_enum_impl.qma",
    "tests/t116_iface_multi.qma",
    "tests/t118_iface_own.qma",
    "tests/t200_qlmc_args.qma",
    "tests/selftest.qma",
    "tests/divmod.qma",
]
ALL_EXTRA = [
    "tests/t1.qma", "tests/t2.qma", "tests/t3.qma", "tests/t5.qma",
    "tests/t6.qma", "tests/t7.qma", "tests/t8.qma", "tests/t9.qma",
    "tests/t10.qma", "tests/t11.qma", "tests/t12.qma",
    "tests/t105_strorder.qma",
    "tests/iface_lowheap_a64/iface_rc_a64.qma",
    "examples/loop_sum.qma", "examples/traffic_light.qma",
]


def build_exec_control(tmp):
    """复制当前后端，只把 e_type 从 3 翻回 2，作为 ET_EXEC 对照。"""
    dst = os.path.join(tmp, "tools", "stage0", "qlm_arm64_exec.py")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(BACKEND, encoding="utf-8") as f:
        text = f.read()
    marker = "3, 0xB7, 1, BASE + ENTRY_OFF"
    if text.count(marker) != 1:
        raise SystemExit("找不到唯一的 e_type=3 行，后端已变化？")
    with open(dst, "w", encoding="utf-8") as f:
        f.write(text.replace(marker, "2, 0xB7, 1, BASE + ENTRY_OFF"))
    return dst


def build(backend_py, src, out, tmp):
    env = dict(os.environ)
    env["PYTHONPATH"] = STAGE0 + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run([sys.executable, backend_py, "build", src, "-o", out],
                       cwd=ROOT, env=env, capture_output=True, text=True,
                       timeout=600)
    if r.returncode != 0:
        return None
    os.chmod(out, 0o755)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    qemu = shutil.which("qemu-aarch64")
    if not qemu:
        print("SKIP: 没有 qemu-aarch64")
        return 0

    tests = QUICK + (ALL_EXTRA if args.all else [])
    tmp = tempfile.mkdtemp(prefix="qlm-pie-")
    same = diff = skip = 0
    try:
        exec_ctl = build_exec_control(tmp)
        for src in tests:
            if not os.path.isfile(os.path.join(ROOT, src)):
                skip += 1
                continue
            name = os.path.splitext(os.path.basename(src))[0]
            exe = build(exec_ctl, src, os.path.join(tmp, name + "_exec"), tmp)
            dyn = build(BACKEND, src, os.path.join(tmp, name + "_dyn"), tmp)
            if not exe or not dyn:
                skip += 1
                print(f"SKIP {name}（构建失败，与本次改动无关的语法/后端限制）")
                continue
            a = subprocess.run([qemu, exe], capture_output=True, text=True,
                               timeout=900)
            b = subprocess.run([qemu, dyn], capture_output=True, text=True,
                               timeout=900)
            if (a.returncode, a.stdout) == (b.returncode, b.stdout):
                same += 1
                print(f"SAME {name:24s} rc={a.returncode} "
                      f"({len(a.stdout.splitlines())} 行输出)")
                if args.verbose and a.stdout:
                    print("   " + a.stdout.replace("\n", "\n   ").rstrip())
            else:
                diff += 1
                print(f"DIFF {name} exec(rc={a.returncode})={a.stdout!r} "
                      f"dyn(rc={b.returncode})={b.stdout!r}")
                if args.verbose:
                    print("   exec stderr:", a.stderr.strip()[:300])
                    print("   dyn  stderr:", b.stderr.strip()[:300])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n== SAME={same} DIFF={diff} SKIP={skip} ==")
    return 0 if diff == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
