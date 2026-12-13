#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""产物 A/B：**两个 qlmc 编同一批夹具，产物必须逐字节相同**（rc 也要相同）。

## 为什么需要它

`tests/bootstrap_test.py` 的 `[2]` 是 stage-1 与 stage-2 两个**新**编译器互比
—— 它证明"编译器对自己是稳定的"，**不能**证明"这一版没改 x86 产物"。
arch 轴这类改动（A64-0）恰恰要说清后者：同一份源，**改动前**的 qlmc 与
**改动后**的 qlmc 必须产出同一批字节，否则 x86 用户会拿到不一样的东西。

判据是三元组 `(rc, 产物字节)`：
* 两侧都 rc!=0（平台边界 / 两侧同拒）→ 记 `both-rejected`，**不判红**；
* rc 不同、或任一侧有产物字节不同 → 判红并逐条列出。

## 用法

    # 先用上一版源码冷编出「旧」编译器，再编当前源码得到「新」编译器
    python tools/dev/product_ab.py --base build/a640/qlmc_elf_base \\
                                   --new  build/a640/qlmc_elf_new
    python tools/dev/product_ab.py --base ... --new ... --targets pe,elf --jobs 8
    python tools/dev/product_ab.py --base ... --new ... --include 'examples/*.qma'

退出码：0 = 全等 / 1 = 有差异 / 2 = 环境或参数错误。
"""
import argparse
import concurrent.futures
import glob
import hashlib
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "build", "product_ab")
# 默认夹具：selfhost 全量（bootstrap_test 的 [2] 用的也是这一批）
DEFAULT_GLOB = os.path.join(ROOT, "tests", "selfhost", "*.qma")


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    path = os.path.abspath(path)
    if path.endswith(".py"):        # stage-0 的参照实现
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def run(cmd, timeout=600):
    env = dict(os.environ, WINEDEBUG="-all") if os.name != "nt" else None
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout,
                           env=env)
        return r.returncode, (r.stdout or b"") + (r.stderr or b"")
    except subprocess.TimeoutExpired:
        return -9, b"TIMEOUT"


def target_for(exe_cmd, target):
    """容器名 → 该编译器的叫法。

    stage-0 的 `qlm_cli.py` 用的是 `native`（= ELF），不是 `elf`；把映射
    放在这里，是为了让「qlmc vs stage-0 参照实现」的 A/B 也能直接用本工具。
    """
    if any(str(x).endswith("qlm_cli.py") for x in exe_cmd) and target == "elf":
        return "native"
    return target


def build_one(exe_cmd, src, target, out_path):
    """编一个夹具，返回 (rc, sha256 或 None, 尾部诊断)。"""
    if os.path.exists(out_path):
        os.remove(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    rc, diag = run(exe_cmd + ["build", src, "--target", target_for(exe_cmd, target),
                              "-o", out_path, "-j", "1"])
    if not os.path.exists(out_path):
        return rc, None, diag.decode("utf-8", "replace").strip().splitlines()[-1:] 
    with open(out_path, "rb") as f:
        data = f.read()
    if rc == 0:
        return rc, hashlib.sha256(data).hexdigest(), b""
    return rc, hashlib.sha256(data).hexdigest(), diag.decode("utf-8", "replace").strip().splitlines()[-1:]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="改动前的 qlmc（对照组）")
    ap.add_argument("--new", required=True, help="改动后的 qlmc")
    ap.add_argument("--targets", default="pe,elf",
                    help="逗号分隔的容器目标（默认 pe,elf）")
    ap.add_argument("--glob", default=None, help="夹具 glob（可多次；默认 selfhost）",
                    action="append")
    ap.add_argument("--include", action="append", default=[],
                    help="追加的夹具 glob")
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    for p in (args.base, args.new):
        if not os.path.isfile(p):
            print(f"[setup] 编译器不存在：{p}")
            return 2
    base_cmd = tool_cmd(args.base)
    new_cmd = tool_cmd(args.new)
    targets = [t.strip() for t in args.targets.split(",") if t.strip()]

    # argparse 的 `action="append"` + 非 list 默认值会把字符串拆成字符
    # （实测：默认 glob 被当成 74 个单字符模式，只匹配到 19 个文件）——
    # 这里显式归一化，别让"夹具个数"悄悄少掉九成。
    globs = args.glob if args.glob else [DEFAULT_GLOB]
    srcs = []
    for g in globs + list(args.include):
        srcs.extend(glob.glob(g))
    srcs = sorted(set(os.path.abspath(s) for s in srcs))
    if not srcs:
        print("[setup] 没有匹配到任何夹具")
        return 2

    print(f"== 产物 A/B ==")
    print(f"   base: {os.path.relpath(args.base, ROOT)}")
    print(f"   new : {os.path.relpath(args.new, ROOT)}")
    print(f"   夹具: {len(srcs)} 个 × 目标 {','.join(targets)}"
          f"（每个夹具两侧各编一次，-j 1）")

    jobs = []
    for target in targets:
        for src in srcs:
            name = os.path.basename(src)[:-4]
            jobs.append((target, src, name))

    def work(job):
        target, src, name = job
        b = os.path.join(OUT, "base", target, name + ".bin")
        n = os.path.join(OUT, "new", target, name + ".bin")
        rc_b, sha_b, diag_b = build_one(base_cmd, src, target, b)
        rc_n, sha_n, diag_n = build_one(new_cmd, src, target, n)
        return target, name, (rc_b, sha_b), (rc_n, sha_n), diag_b, diag_n

    fails = []
    stats = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as ex:
        for target, name, (rc_b, sha_b), (rc_n, sha_n), diag_b, diag_n in ex.map(work, jobs):
            st = stats.setdefault(target, {"same": 0, "same_reject": 0, "differ": 0})
            if rc_b != 0 and rc_n != 0:
                st["same_reject"] += 1
                if rc_b != rc_n:
                    st["differ"] += 1
                    fails.append(f"{target}/{name}: 两侧都拒但 rc 不同 "
                                 f"{rc_b} vs {rc_n}")
                elif args.verbose:
                    print(f"  [reject] {target}/{name}: rc={rc_b}")
                continue
            if rc_b != rc_n:
                st["differ"] += 1
                fails.append(f"{target}/{name}: rc {rc_b} vs {rc_n}"
                             f"（new: {diag_n}）")
                continue
            if sha_b != sha_n:
                st["differ"] += 1
                fails.append(f"{target}/{name}: 字节不同（{sha_b[:12]} vs "
                             f"{sha_n[:12]}）")
                continue
            st["same"] += 1

    for target in targets:
        st = stats.get(target, {"same": 0, "same_reject": 0, "differ": 0})
        print(f"  [{target}] 逐字节相同 {st['same']} 组、"
              f"两侧同拒 {st['same_reject']} 组、差异 {st['differ']} 组")

    if fails:
        print(f"\n差异 {len(fails)} 条：")
        for f in fails:
            print("  ✗ " + f)
        print("\nproduct_ab: FAIL（x86 产物不是逐字节不变）")
        return 1
    print("\nproduct_ab: PASS（x86 产物逐字节不变）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
