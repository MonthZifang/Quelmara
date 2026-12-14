#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一核心 S1 差分门禁：stage-0 native vs qlmc ELF（stdout+rc 逐位 + clone 证据）。

判据（任务书 §3）：
  a. `tests/unified_core/ordinary.qma`：stage-0 native 与 qlmc elf 的 stdout+rc
     逐位相同（ordinary 是"自动提升后并行 vs 串行"的 P1 对照）；
  b. 线程确实起来：stage-0 产物用 `strace -f -e trace=clone,clone3` 数 clone；
     单核模式（`[core] multicore=false`）必须 0 clone，且 stdout 仍与 qlmc 相同；
  c. effect / small：0 clone（不该提升），stdout+rc 与 qlmc 相同；
  d. explicit / spawn：行为不变，stdout+rc 与 qlmc 相同。

qlmc 参照编译器必须是**含 S1 的那一版**。判据用 `qlmc dump
tests/unified_core/ordinary.qma` 的 fns 数做 preflight：含 S1 时 ordinary 的
`let mut acc` + `for` 会被解析期合成 worker，fns=2；不含 S1（例如基线
`/tmp/sub_c.exe`）时 fns=1。缺省用基线编本工作树的
`bootstrap/qlmc/qlmc.qma` 得到参照编译器（约 6 s，产物进 build/，已 gitignore）；
`--qlmc PATH` 可指定现成的。

用法：
    python3 tools/dev/check_ucore_parity.py
    python3 tools/dev/check_ucore_parity.py --qlmc /tmp/s0/qlmc_ref
    python3 tools/dev/check_ucore_parity.py --workdir /tmp/ucore --keep
    python3 tools/dev/check_ucore_parity.py --no-strace     # 只对 stdout+rc

退出码：0 = 全 PASS；1 = 有 FAIL；2 = 环境/参照编译器不满足（preflight）。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
STAGE0_CLI = ROOT / "tools" / "stage0" / "qlm_cli.py"
QLMC_SRC = ROOT / "bootstrap" / "qlmc" / "qlmc.qma"
FIXTURES = ROOT / "tests" / "unified_core"

CASES = ("ordinary", "explicit", "spawn", "effect", "small")
# 与 tests/unified_core_test.py 的 CASES 同口径：前三条默认必须并行，
# effect/small 是负向夹具（effect 体不单条 / small 的 span < 2^20）。
EXPECT_PARALLEL = {"ordinary": True, "explicit": True, "spawn": True,
                   "effect": False, "small": False}

CLONE_RE = re.compile(r"(?:^|\s)clone3?\(")


def run(cmd, cwd=None, timeout=180, env=None):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, timeout=timeout,
                          capture_output=True, text=True, errors="replace",
                          env=env)


def build_qlmc_ref(workdir: Path, baseline: Path):
    """用基线编译器编本工作树的 qlmc 源码 -> 含 S1 的 ELF 参照编译器。"""
    out = workdir / "qlmc_ref"
    r = run([baseline, "build", QLMC_SRC, "--target", "elf", "-o", out],
            cwd=ROOT, timeout=600)
    if r.returncode != 0 or not out.is_file():
        preflight_fail(
            f"FAIL: 用基线编译器 {baseline} 编 {QLMC_SRC} 失败 rc={r.returncode}\n"
            f"{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    out.chmod(0o755)
    return out


def preflight_fail(msg):
    """环境/参照编译器不满足（退出码 2，与判据 FAIL 区分）。"""
    sys.stderr.write(msg.rstrip() + "\n")
    raise SystemExit(2)


def qlmc_fns(qlmc: Path, src: Path):
    """`qlmc dump` 的 fns 数；解析不到返回 None。"""
    r = run([qlmc, "dump", src], cwd=ROOT, timeout=60)
    m = re.search(r"^fns\s*:\s*(\d+)", r.stdout, re.M)
    return int(m.group(1)) if m else None


def trace_run(exe: Path, trace: Path, timeout=180):
    """跑产物并数 clone/clone3 行；返回 (rc, stdout, clones|None)。"""
    if not shutil.which("strace"):
        r = run([exe], timeout=timeout)
        return r.returncode, r.stdout, None
    r = run(["strace", "-f", "-e", "trace=clone,clone3", "-o", trace, exe],
            timeout=timeout)
    try:
        calls = sum(1 for line in trace.read_text(errors="replace").splitlines()
                    if CLONE_RE.search(line))
    except OSError:
        calls = None
    return r.returncode, r.stdout, calls


def build_stage0(src: Path, out: Path, workdir: Path):
    env = dict(os.environ, QLM_NO_CACHE="1")
    r = run([sys.executable, STAGE0_CLI, "build", src, "--target", "native",
             "-o", out, "--no-cache"], cwd=ROOT, timeout=300, env=env)
    return r


def build_stage0_single(src: Path, out: Path, workdir: Path):
    """`[core] multicore=false` 的单核项目：复制夹具 + 写 Quelmara.toml。"""
    proj = workdir / "single" / src.stem
    proj.mkdir(parents=True, exist_ok=True)
    local = proj / src.name
    if not local.exists():
        shutil.copyfile(src, local)
    cfg = proj / "Quelmara.toml"
    if not cfg.exists():
        cfg.write_text("[core]\nmulticore = false\nthreads = 0\n",
                       encoding="utf-8")
    return build_stage0(local, out, workdir)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", type=Path, default=os.environ.get("QLMC_ELF"),
                    help="含 S1 的 qlmc ELF；缺省用基线编本工作树源码")
    ap.add_argument("--baseline", type=Path,
                    default=os.environ.get("QLMC_BASE", "/tmp/sub_c.exe"),
                    help="编 qlmc 源码的基线编译器（缺省 /tmp/sub_c.exe）")
    ap.add_argument("--workdir", type=Path, default=None,
                    help="产物目录（缺省新建 /tmp/qlm-ucore-parity-* 并打印）")
    ap.add_argument("--no-strace", action="store_true",
                    help="跳过 clone 证据（只对 stdout+rc）")
    args = ap.parse_args()

    workdir = args.workdir or Path(tempfile.mkdtemp(prefix="qlm-ucore-parity-"))
    workdir.mkdir(parents=True, exist_ok=True)

    # ---- 参照编译器 ----
    if args.qlmc:
        qlmc = args.qlmc.resolve()
        if not qlmc.is_file():
            preflight_fail(f"FAIL: --qlmc {qlmc} 不存在")
        if not os.access(qlmc, os.X_OK):
            preflight_fail(f"FAIL: --qlmc {qlmc} 不可执行")
    else:
        baseline = args.baseline
        if not baseline.is_file():
            preflight_fail(
                f"FAIL: 找不到基线编译器 {baseline}；请用 --baseline 指定，"
                "或 --qlmc 指定现成的含 S1 qlmc ELF")
        qlmc = build_qlmc_ref(workdir, baseline)

    fns = qlmc_fns(qlmc, FIXTURES / "ordinary.qma")
    if fns is None:
        preflight_fail(f"FAIL: 无法从 {qlmc} dump 出 fns（不是 qlmc？）")
    if fns < 2:
        preflight_fail(
            f"FAIL: 参照编译器 {qlmc} 不含 S1（ordinary dump fns={fns}，含 S1 应为 2）。\n"
            f"      基线 /tmp/sub_c.exe 是**未含 S1** 的旧编译器；请先跑\n"
            f"      {args.baseline} build bootstrap/qlmc/qlmc.qma --target elf -o <ref>\n"
            f"      再用 --qlmc <ref>。")
    print(f"[preflight] qlmc 参照 = {qlmc}")
    print(f"[preflight] ordinary dump fns={fns}（>=2 ⇒ 含 S1 自动提升）")

    use_strace = not args.no_strace and shutil.which("strace") is not None
    fails = 0
    s0_outputs = {}

    # ---- A. stage-0 native vs qlmc elf：stdout + rc ----
    print("\n== A. stage-0 native(默认) vs qlmc elf：stdout+rc ==")
    print(f"{'case':10} {'s0_rc':>5} {'qlmc_rc':>7} {'stdout':>6} "
          f"{'clones(s0/qlmc)':>16} {'expect':>7}  result")
    for name in CASES:
        src = FIXTURES / f"{name}.qma"
        s0_exe = workdir / name / f"{name}.s0"
        ql_exe = workdir / name / f"{name}.qlmc"
        s0_exe.parent.mkdir(parents=True, exist_ok=True)
        r = build_stage0(src, s0_exe, workdir)
        if r.returncode != 0 or not s0_exe.is_file():
            fails += 1
            print(f"{name:10} {'BUILD':>5} {'-':>7} {'-':>6} {'-':>8} {'-':>10} "
                  f"{'-':>7}  FAIL: {r.stdout[-300:]} {r.stderr[-300:]}")
            continue
        s0_exe.chmod(0o755)
        rq = run([qlmc, "build", src, "--target", "elf", "-o", ql_exe],
                 cwd=ROOT, timeout=300)
        if rq.returncode != 0 or not ql_exe.is_file():
            fails += 1
            print(f"{name:10} {'ok':>5} {'BUILD':>7} {'-':>6} {'-':>8} {'-':>10} "
                  f"{'-':>7}  FAIL: qlmc {rq.stdout[-300:]} {rq.stderr[-300:]}")
            continue
        ql_exe.chmod(0o755)
        s0_trace = workdir / name / f"{name}.s0.clone"
        ql_trace = workdir / name / f"{name}.qlmc.clone"
        s0_rc, s0_out, s0_cl = trace_run(s0_exe, s0_trace)
        ql_rc, ql_out, ql_cl = trace_run(ql_exe, ql_trace)
        s0_outputs[name] = s0_out
        ok = s0_rc == ql_rc and s0_out == ql_out
        if use_strace:
            want_par = EXPECT_PARALLEL[name]
            ok = ok and ((s0_cl or 0) > 0) == want_par
            ok = ok and ((ql_cl or 0) > 0) == want_par
        calls = "-" if not use_strace else (
            f"{s0_cl if s0_cl is not None else 'n/a'}/"
            f"{ql_cl if ql_cl is not None else 'n/a'}")
        expect = ">0" if EXPECT_PARALLEL[name] else "0"
        fails += 0 if ok else 1
        print(f"{name:10} {s0_rc:>5} {ql_rc:>7} "
              f"{'SAME' if s0_out == ql_out else 'DIFF':>6} {calls:>16} "
              f"{expect:>7}  {'PASS' if ok else 'FAIL'}")

    # ---- B. stage-0 单核模式：0 clone + stdout 与 qlmc 默认相同 ----
    print("\n== B. stage-0 单核（[core] multicore=false）：0 clone + stdout 与 qlmc 相同 ==")
    print(f"{'case':10} {'rc':>3} {'stdout':>6} {'clone':>5}  result")
    for name in CASES:
        if name not in s0_outputs:
            fails += 1
            print(f"{name:10} {'-':>3} {'-':>6} {'-':>5}  FAIL: A 表未产出 qlmc 输出")
            continue
        src = FIXTURES / f"{name}.qma"
        exe = workdir / "single" / f"{name}.s0"
        r = build_stage0_single(src, exe, workdir)
        if r.returncode != 0 or not exe.is_file():
            fails += 1
            print(f"{name:10} {'BUILD':>3} {'-':>6} {'-':>5}  FAIL: "
                  f"{r.stdout[-300:]} {r.stderr[-300:]}")
            continue
        exe.chmod(0o755)
        rc, out, cl = trace_run(exe, workdir / "single" / f"{name}.clone")
        same = out == s0_outputs[name]
        ok = rc == 0 and same and (not use_strace or (cl or 0) == 0)
        fails += 0 if ok else 1
        print(f"{name:10} {rc:>3} {'SAME' if same else 'DIFF':>6} "
              f"{(cl if cl is not None else '-'):>5}  {'PASS' if ok else 'FAIL'}")

    print(f"\n== 摘要 ==\n{'FAIL' if fails else 'PASS'}：{fails} 个失败；"
          f"产物目录 {workdir}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
