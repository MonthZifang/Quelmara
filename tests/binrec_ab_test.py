#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""binrec_ab_test.py —— v5.65（task-16）二叉加法自递归循环化的专项门禁。

被测优化：`qlmc` lowering 期把
    fn f(n: int) -> int { if n < K { return n }  return f(n-c) + f(n-c-1) }
降成累加器循环
    acc = 0; while !(base(n)) { acc += f(n-c); n -= c+1 }; return acc+n
默认开；`--no-binrec` 关（`SW_TARGET` bit 30）。

测什么（缺一条都不算 PASS）：

1. **语义**：每个夹具用 stage-0（`tools/stage0/qlm_cli.py`，没有 binrec）与 qlmc
   （ELF）各编一次、各跑一次，stdout + rc 必须逐字节相同；夹具里的 `assert`
   同时钉住手算期望值（不只靠"两个编译器一起错"）。
2. **三端**：qlmc 的 PE（wine 跑）与 ELF 的 stdout + rc 一致；A64 产物必须与
   **基线编译器**逐字节相同（本版只接 x86-64，A64 一个字节都不许动），能跑
   qemu-aarch64 时再比一次 stdout + rc。
3. **`--no-binrec` 逐字节**：新版 qlmc 加 `--no-binrec` 的产物必须与**基线编译器**
   （默认 `build/qlmc_base.exe`，可用 `--baseline` / `QLMC_BASE` 指定）同参数产物
   逐字节相同 —— 这是"新 pass 在关闭时一行 IR / 一个 vreg / 一个帧槽都不发"的
   硬证据（正/负向夹具都要满足）。
4. **形状开关信号**：
   * 正向夹具（`tests/binrec_pos.qma`）：默认产物 != `--no-binrec` 产物，且
     `irdump` 层面**每个**正向函数都变了（逐函数钉，防止"只命中一个就报绿"）；
   * 反向夹具（`tests/binrec_neg.qma`）：默认产物 == `--no-binrec` 产物（逐字节），
     且每个反向函数的 `irdump` 一字未变 —— 这就是"非命中形状不走这条 pass"。
5. **基准抽检**（源码存在时）：`b3_recursion` / `b77_rec_fib` 默认产物必须变，
   `b10_ackermann`（三路自递归，不该命中）默认产物必须与基线逐字节相同。

用法：
    python3 tests/binrec_ab_test.py
    python3 tests/binrec_ab_test.py --qlmc /path/qlmc.exe --baseline /path/base.exe
    python3 tests/binrec_ab_test.py --no-ir      # 跳过 irdump 逐函数形状检查

退出码：0 = 全 PASS（SKIP 单独计数，不算 PASS）；1 = 有 FAIL。
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
DEFAULT_BASE = os.path.join(ROOT, "build", "qlmc_base.exe")

POS_SRC = "tests/binrec_pos.qma"
NEG_SRC = "tests/binrec_neg.qma"

# 正向夹具里**每个**函数都必须被循环化（irdump 逐函数判）。
POS_FNS = ["fib", "fib_le", "fib_swapped", "c2", "c3", "k0", "k7"]
# 反向夹具里**每个**函数都必须一字不改（irdump 逐函数判）。
NEG_FNS = [
    "one", "neg3", "neg_extra", "neg_base0", "neg_cond_rev", "neg_cond_ge",
    "neg_varoff", "neg_nonadj", "neg_plus_n", "neg_two_params", "neg_f64",
    "neg_tail", "neg_mr", "neg_then2", "neg_callee", "helper", "neg_nested",
]

# 与 bench/speed/run.py 同口径（堆 512 MB、关越界检查；循环头对齐用默认 16）。
BUILD_FLAGS = ["--target", "elf", "--heap-mb", "512", "--loop-align", "16",
               "--no-bounds-check"]
PE_FLAGS = ["--target", "pe", "--heap-mb", "512", "--loop-align", "16",
            "--no-bounds-check"]
A64_FLAGS = ["--target", "arm64", "--heap-mb", "512", "--loop-align", "16",
             "--no-bounds-check"]
STAGE0_FLAGS = ["--target", "native"]

OUT = os.path.join(ROOT, "build", "binrectest")


def wine_runner():
    if os.name == "nt":
        return []
    wine = shutil.which("wine") or shutil.which("wine64")
    return [wine] if wine else []


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def compile_with(qlmc, src, out, flags, extra=()):
    """用指定编译器编译 src；wine 只在编译器是 PE 时需要（Linux 上总是 PE）。"""
    if not qlmc or not os.path.exists(qlmc):
        return None, f"找不到编译器 {qlmc}"
    cmd = wine_runner() + [qlmc, "build", os.path.join(ROOT, src)] + \
        list(flags) + list(extra) + ["-o", out]
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr).strip()[:300]
    os.chmod(out, 0o755)
    return out, ""


def compile_stage0(src, out):
    cmd = [sys.executable, CLI, "build", os.path.join(ROOT, src)] + \
        STAGE0_FLAGS + ["-o", out]
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr).strip()[:300]
    os.chmod(out, 0o755)
    return out, ""


def exec_prog(exe):
    """跑产物；PE 在 Linux 上走 wine，ELF/A64 直接跑（A64 需要 qemu 显式执行）。"""
    cmd = [exe]
    if exe.lower().endswith(".exe") and os.name != "nt":
        wine = shutil.which("wine") or shutil.which("wine64")
        cmd = ([wine] if wine else []) + [exe]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, b"", str(exc)
    return r.returncode, r.stdout, ""


def irdump(qlmc, src, fn, extra=()):
    """返回某函数的 irdump 文本（去掉首行的 ir/vregs/frame 数字后可比较）。"""
    if not qlmc or not os.path.exists(qlmc):
        return None
    cmd = wine_runner() + [qlmc, "irdump", os.path.join(ROOT, src), fn] + list(extra)
    r = run(cmd)
    if r.returncode != 0:
        return None
    return r.stdout


def same_file(a, b):
    if not a or not b or not os.path.exists(a) or not os.path.exists(b):
        return False
    return open(a, "rb").read() == open(b, "rb").read()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qlmc", default=os.environ.get("QLMC") or DEFAULT_QLMC)
    ap.add_argument("--baseline",
                    default=os.environ.get("QLMC_BASE") or DEFAULT_BASE)
    ap.add_argument("--no-ir", action="store_true")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    fail = 0
    skip = 0
    rows = []

    have_base = os.path.exists(args.baseline)
    if not have_base:
        skip += 1
        print(f"[SKIP] 基线编译器不存在：{args.baseline}"
              f"（跳过 --no-binrec / A64 逐字节检查，用 --baseline 指定）")

    for src, fns, expect_change in (
            (POS_SRC, POS_FNS, True),
            (NEG_SRC, NEG_FNS, False)):
        base = os.path.splitext(os.path.basename(src))[0]
        note = []
        ok = True

        # 1) stage-0 参照 + qlmc ELF 语义差分
        s0, err = compile_stage0(src, os.path.join(OUT, base + "_s0"))
        if not s0:
            print(f"[FAIL] {base}: stage-0 编译失败：{err}")
            fail += 1
            continue
        rc0, out0, _ = exec_prog(s0)

        elf, err = compile_with(args.qlmc, src, os.path.join(OUT, base + ".elf"),
                                BUILD_FLAGS)
        if not elf:
            print(f"[FAIL] {base}: qlmc 编译失败：{err}")
            fail += 1
            continue
        rcq, outq, _ = exec_prog(elf)
        if rcq != rc0 or outq != out0:
            ok = False
            note.append("ELF stdout/rc 与 stage-0 不一致")

        # 2) 三端之一：PE（wine）
        pe, errp = compile_with(args.qlmc, src, os.path.join(OUT, base + ".exe"),
                                PE_FLAGS)
        rcp, outp = (exec_prog(pe)[:2] if pe else (None, b""))
        if not pe or rcp != rc0 or outp != out0:
            ok = False
            note.append("PE 与 ELF/stage-0 不一致" + ("" if pe else f"（{errp}）"))

        # 3) --no-binrec 逐字节（与基线编译器）
        # 4) 默认 vs --no-binrec 的开关信号
        on, err1 = compile_with(args.qlmc, src,
                                os.path.join(OUT, base + "_on.elf"), BUILD_FLAGS)
        off, err2 = compile_with(args.qlmc, src,
                                 os.path.join(OUT, base + "_off.elf"), BUILD_FLAGS,
                                 ["--no-binrec"])
        if not on or not off:
            ok = False
            note.append(f"默认/--no-binrec 编译失败（{err1 or err2}）")
        else:
            changed = not same_file(on, off)
            if expect_change and not changed:
                ok = False
                note.append("正向夹具默认产物与 --no-binrec 相同（没有命中形状）")
            if not expect_change and changed:
                ok = False
                note.append("反向夹具默认产物与 --no-binrec 不同（漏拒形状）")

            off_ok = None
            # v5.66（task-27）：基线编译器（master v5.65.2）**默认也开 binrec**，
            # 所以 "--no-binrec 零发射" 的对照必须让基线用**同一组 flags**
            # （含 --no-binrec）编一份；拿它去比基线默认产物会把"基线自己的
            # 累加器循环"当成新版差异（v5.65 时基线还没有 binrec，所以旧写法
            # 当时恰好成立）。正/负向夹具都按这个口径比。
            base_prod, err3 = (compile_with(args.baseline, src,
                                            os.path.join(OUT, base + "_base.elf"),
                                            BUILD_FLAGS, ["--no-binrec"])
                               if have_base else (None, ""))
            # 兼容旧基线（v5.65 之前还没有 --no-binrec，默认就没有 binrec）：
            # 带开关编不过时退回默认 flags 再试一次。
            if have_base and not base_prod:
                base_prod, err3 = compile_with(
                    args.baseline, src,
                    os.path.join(OUT, base + "_base.elf"), BUILD_FLAGS)
            if have_base:
                off_ok = same_file(off, base_prod)
                if not off_ok:
                    ok = False
                    note.append("--no-binrec 产物与基线编译器不同")

            # 4b) A64：产物必须与基线逐字节相同，能跑 qemu 时再比 stdout
            a64, erra = compile_with(args.qlmc, src,
                                     os.path.join(OUT, base + "_a64.elf"), A64_FLAGS)
            a64_ok = True
            if not a64:
                a64_ok = False
                note.append(f"A64 编译失败（{erra}）")
            else:
                if have_base:
                    a64base, errb = compile_with(
                        args.baseline, src,
                        os.path.join(OUT, base + "_a64base.elf"), A64_FLAGS)
                    if a64base:
                        if not same_file(a64, a64base):
                            a64_ok = False
                            note.append("A64 产物与基线不同（本版不该碰 A64）")
                    else:
                        a64_ok = False
                        note.append(f"A64 基线编译失败（{errb}）")
                qemu = shutil.which("qemu-aarch64")
                if qemu:
                    try:
                        rq = subprocess.run([qemu, a64], capture_output=True,
                                            timeout=300)
                        if rq.returncode != rc0 or rq.stdout != out0:
                            a64_ok = False
                            note.append("A64(qemu) stdout/rc 与 stage-0 不一致")
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        a64_ok = False
                        note.append(f"qemu 跑 A64 失败：{exc}")
                else:
                    note.append("qemu-aarch64 缺失，跳过 A64 实跑")
            if not a64_ok:
                ok = False

            # 5) irdump 逐函数形状判据
            if not args.no_ir:
                bad_fns = []
                for fn in fns:
                    d_on = irdump(args.qlmc, src, fn)
                    d_off = irdump(args.qlmc, src, fn, ["--no-binrec"])
                    if d_on is None or d_off is None:
                        bad_fns.append(fn + "?")
                        continue
                    if expect_change:
                        if d_on == d_off:
                            bad_fns.append(fn)
                    else:
                        if d_on != d_off:
                            bad_fns.append(fn + "!")
                if bad_fns:
                    ok = False
                    what = "未循环化" if expect_change else "被误改"
                    note.append(f"irdump {what}：{','.join(bad_fns)}")

        verdict = "PASS" if ok else "FAIL"
        if not ok:
            fail += 1
        rows.append((base, verdict, "; ".join(note) or "-"))
        print(f"[{verdict}] {base}" + (f"：{'; '.join(note)}" if note else ""))

    # 5) 基准抽检（源码在仓库里才跑）
    bench_rows = []
    for name, must_change in (("b3_recursion", True),
                              ("b77_rec_fib", True),
                              ("b10_ackermann", False)):
        src = "bench/speed/quelmara/" + name + ".qma"
        if not os.path.exists(os.path.join(ROOT, src)):
            bench_rows.append((name, "SKIP", "源码不在"))
            continue
        on, e1 = compile_with(args.qlmc, src,
                              os.path.join(OUT, name + "_on.elf"), BUILD_FLAGS)
        off, e2 = compile_with(args.qlmc, src,
                               os.path.join(OUT, name + "_off.elf"), BUILD_FLAGS,
                               ["--no-binrec"])
        row_note = []
        okb = bool(on and off)
        changed = okb and not same_file(on, off)
        if not okb:
            row_note.append(f"编译失败（{e1 or e2}）")
        elif changed != must_change:
            row_note.append("默认 vs --no-binrec 的差异与预期不符"
                            f"（实际 {'变了' if changed else '没变'}）")
            okb = False
        if have_base and off:
            # 同一源码、同一 flags，基线产物必须与 --no-binrec 逐字节相同
            # 同上：基线默认开 binrec，必须同 flags（--no-binrec）对照。
            bprod, e3 = compile_with(args.baseline, src,
                                     os.path.join(OUT, name + "_base.elf"),
                                     BUILD_FLAGS, ["--no-binrec"])
            if not bprod:      # 旧基线没有 --no-binrec：默认产物即无 binrec
                bprod, e3 = compile_with(args.baseline, src,
                                         os.path.join(OUT, name + "_base.elf"),
                                         BUILD_FLAGS)
            if not bprod or not same_file(off, bprod):
                okb = False
                row_note.append("--no-binrec 与基线产物不同")
        bench_rows.append((name, "PASS" if okb else "FAIL",
                           "; ".join(row_note) or "-"))
        if not okb:
            fail += 1

    print("\n=== binrec 专项门禁（v5.65 / task-16）===")
    for name, verdict, note in rows:
        print(f"  {verdict:4s}  {name:24s} {note}")
    print("  基准抽检：")
    for name, verdict, note in bench_rows:
        print(f"  {verdict:4s}  {name:24s} {note}")
    if not have_base:
        print(f"  注意：{skip} 项 SKIP（缺基线编译器，逐字节判据未跑）")
    total = len(rows) + len(bench_rows)
    print(f"  结论：{total - fail} PASS / {fail} FAIL (共 {total} 项)")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
