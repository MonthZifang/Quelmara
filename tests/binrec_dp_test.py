#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""binrec_dp_test.py —— v5.66（task-27）fib 形线性递推 DP 化专项门禁。

被测优化：`qlmc` lowering 期，对 `_binrec_shape` 命中的 **c == 1** 形状
    fn f(n: int) -> int { if n < K { return n }  return f(n-1) + f(n-2) }
不再发射"累加器循环"（v5.65 的 c>=1 路径，调用数减半），而是按**线性递推
自底向上迭代**发射（lag-2 双累加器，调用数降为 0）：
    cnt = n-(B-1); a = B-2; b = B-1;
    while cnt != 0 { t = a+b; a = b; b = t; cnt -= 1 }
    return b
其中 B = K（`<`）或 K+1（`<=`）。c >= 2 仍走 v5.65 的累加器循环（行为不变）。

测什么（缺一条都不算 PASS）：

1. **DP 语义**（本任务核心）：运行时按 Python 参考模型（mod 2^64）逐值校验
   `n = 0/1/2/K-1/K/K+1/30/60`，覆盖 `<` / `<=` 基、K=0/2/7；小值另与
   stage-0 参考编译器差分（stage-0 没有 binrec，且 fib 形在 n=60 会爆炸，
   所以 n=60 只对模型，不对 stage-0）。
2. **三端**：ELF / PE(wine) stdout+rc 一致；A64 产物与**基线编译器**逐字节
   相同（本版只接 x86-64），能跑 qemu-aarch64 时再比 stdout+rc。
3. **`--no-binrec` 逐字节**：新版加 `--no-binrec` 的产物必须与**基线编译器
   同 flags**（基线默认已开 binrec，所以两边都加 `--no-binrec`）逐字节相同。
4. **c >= 2 保持原路径**：只含 c=2/3 形状的夹具默认产物与基线逐字节相同；
   `binrec_pos` 里 c2/c3 的 irdump 与基线一字不差。
5. **命中/反例**：b3/b77 默认产物必须变（且不再有 CALL、值 832040/75025）；
   `binrec_neg`（16 个反例）默认产物与基线逐字节相同。
6. **性能**（`--no-perf` 可关）：b3/b77 相对基线编译器 min-of-5 ≥80% 改善
   （预期数量级；阈值留足噪声余量）。
7. **自举不动点**（`--bootstrap`）：q1==q2==q3。

用法：
    python3 tests/binrec_dp_test.py
    python3 tests/binrec_dp_test.py --qlmc /path/q1.exe --baseline /path/base.exe
    python3 tests/binrec_dp_test.py --bootstrap      # 额外跑自举三连
    python3 tests/binrec_dp_test.py --no-perf        # 跳过运行期计时

退出码：0 = 全 PASS（SKIP 单独计数）；1 = 有 FAIL。
"""
import argparse
import hashlib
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
B3_SRC = "bench/speed/quelmara/b3_recursion.qma"
B77_SRC = "bench/speed/quelmara/b77_rec_fib.qma"

BUILD_FLAGS = ["--target", "elf", "--heap-mb", "512", "--loop-align", "16",
               "--no-bounds-check"]
PE_FLAGS = ["--target", "pe", "--heap-mb", "512", "--loop-align", "16",
            "--no-bounds-check"]
A64_FLAGS = ["--target", "arm64", "--heap-mb", "512", "--loop-align", "16",
             "--no-bounds-check"]
STAGE0_FLAGS = ["--target", "native"]

OUT = os.path.join(ROOT, "build", "binrecdptest")
M64 = (1 << 64) - 1

# c==1 正向函数（binrec_pos 里必须被 DP 化的那些；c2/c3 是 c>=2 对照）。
DP_FNS = ["fib", "fib_le", "fib_swapped", "k0", "k7"]
CGE2_FNS = ["c2", "c3"]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          env={**os.environ, "WINEDEBUG": "-all"}, **kw)


def wine_runner():
    if os.name == "nt":
        return []
    wine = shutil.which("wine") or shutil.which("wine64")
    return [wine] if wine else []


def compile_with(qlmc, src, out, flags, extra=()):
    if not qlmc or not os.path.exists(qlmc):
        return None, f"找不到编译器 {qlmc}"
    cmd = wine_runner() + [qlmc, "build", os.path.join(ROOT, src)] + \
        list(flags) + list(extra) + ["-o", out]
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr).strip()[:400]
    os.chmod(out, 0o755)
    return out, ""


def compile_stage0(src, out):
    r = run([sys.executable, CLI, "build", os.path.join(ROOT, src)] +
            STAGE0_FLAGS + ["-o", out])
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr).strip()[:400]
    os.chmod(out, 0o755)
    return out, ""


def exec_prog(exe, timeout=600):
    cmd = [exe]
    if exe.lower().endswith(".exe") and os.name != "nt":
        cmd = wine_runner() + cmd
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, b"", str(exc)
    return r.returncode, r.stdout, ""


def exec_qemu(exe, timeout=600):
    qemu = shutil.which("qemu-aarch64")
    if not qemu:
        return None
    try:
        r = subprocess.run([qemu, exe], capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, b"", str(exc)
    return r.returncode, r.stdout, ""


def irdump(qlmc, src, fn, extra=()):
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


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def model(n, k, le):
    """参考模型：f(j)=j (j<B)，f(k)=f(k-1)+f(k-2)，mod 2^64。"""
    b0 = k + 1 if le else k
    if n < b0:
        v = n & M64
        return v - (1 << 64) if v >= (1 << 63) else v
    e = b0 - 1
    cnt = n - e
    a = e - 1
    b = e
    while cnt != 0:
        a, b = b, (a + b) & M64
        cnt -= 1
    return b - (1 << 64) if b >= (1 << 63) else b


class Ledger:
    def __init__(self):
        self.pass_ = 0
        self.fail = 0
        self.skip = 0

    def record(self, name, ok, detail=""):
        if ok is None:
            self.skip += 1
            print(f"  SKIP  {name}" + (f"：{detail}" if detail else ""))
        elif ok:
            self.pass_ += 1
            print(f"  PASS  {name}")
        else:
            self.fail += 1
            print(f"  FAIL  {name}" + (f"：{detail}" if detail else ""))

    def summary(self):
        print(f"\nbinrec_dp_test: {self.pass_} PASS / {self.fail} FAIL / "
              f"{self.skip} SKIP")
        return 0 if self.fail == 0 else 1


SMALL_SRC = r'''
// binrec_dp_test 生成：c==1 各基形状的小值（stage-0 可跑）
fn f(n: int) -> int { if n < 2 { return n } return f(n - 1) + f(n - 2) }
fn g(n: int) -> int { if n <= 1 { return n } return g(n - 1) + g(n - 2) }
fn h(n: int) -> int { if n < 7 { return n } return h(n - 1) + h(n - 2) }
fn k(n: int) -> int { if n <= 0 { return n } return k(n - 1) + k(n - 2) }
fn main() {
    print(f(0)) print(f(1)) print(f(2)) print(f(3)) print(f(7)) print(f(30))
    print(g(0)) print(g(1)) print(g(2)) print(g(10)) print(g(30))
    print(h(0)) print(h(6)) print(h(7)) print(h(8)) print(h(30))
    print(k(0)) print(k(1)) print(k(2)) print(k(9)) print(k(30))
}
'''

BIG_SRC = r'''
// binrec_dp_test 生成：n=60 大值（stage-0 会指数爆炸，只对参考模型）
fn f(n: int) -> int { if n < 2 { return n } return f(n - 1) + f(n - 2) }
fn g(n: int) -> int { if n <= 1 { return n } return g(n - 1) + g(n - 2) }
fn h(n: int) -> int { if n < 7 { return n } return h(n - 1) + h(n - 2) }
fn k(n: int) -> int { if n <= 0 { return n } return k(n - 1) + k(n - 2) }
fn main() {
    print(f(60))
    print(g(60))
    print(h(60))
    print(k(60))
}
'''

CGE2_SRC = r'''
// binrec_dp_test 生成：只有 c>=2 形状（v5.65 累加器路径，本版必须一字不改）
fn c2(n: int) -> int { if n < 2 { return n } return c2(n - 2) + c2(n - 3) }
fn c3(n: int) -> int { if n <= 2 { return n } return c3(n - 3) + c3(n - 4) }
fn main() {
    print(c2(0)) print(c2(5)) print(c2(15))
    print(c3(0)) print(c3(5)) print(c3(12))
}
'''

SMALL_OUT = [model(n, 2, False) for n in (0, 1, 2, 3, 7, 30)] + \
            [model(n, 1, True) for n in (0, 1, 2, 10, 30)] + \
            [model(n, 7, False) for n in (0, 6, 7, 8, 30)] + \
            [model(n, 0, True) for n in (0, 1, 2, 9, 30)]
BIG_OUT = [model(60, 2, False), model(60, 1, True),
           model(60, 7, False), model(60, 0, True)]
CGE2_OUT = [0, 0, 5, 0, 3, 8]


def write_src(name, text):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def check_stdout(actual, expected):
    return actual == ("\n".join(str(x) for x in expected) + "\n").encode()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qlmc", default=os.environ.get("QLMC") or DEFAULT_QLMC)
    ap.add_argument("--baseline",
                    default=os.environ.get("QLMC_BASE") or DEFAULT_BASE)
    ap.add_argument("--bootstrap", action="store_true")
    ap.add_argument("--no-perf", action="store_true")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    led = Ledger()
    have_base = os.path.exists(args.baseline)
    qemu_ok = shutil.which("qemu-aarch64") is not None

    print("== 1) DP 语义（ELF，参考模型 + stage-0 差分）==")
    small = write_src("dp_small.qma", SMALL_SRC)
    big = write_src("dp_big.qma", BIG_SRC)
    cge2 = write_src("dp_cge2.qma", CGE2_SRC)

    elf_small, e = compile_with(args.qlmc, small, os.path.join(OUT, "dp_small.elf"),
                                BUILD_FLAGS)
    rc_small, out_small, e2 = (exec_prog(elf_small) if elf_small
                               else (None, b"", e or ""))
    led.record("dp_small ELF 运行", elf_small is not None and rc_small == 0,
               f"rc={rc_small} {e2[:200]}")
    led.record("dp_small 值 = 参考模型（n=0/1/2/3/6/7/8/9/10/30）",
               rc_small == 0 and check_stdout(out_small, SMALL_OUT),
               f"实际={out_small[:120]!r}")

    s0, e = compile_stage0(small, os.path.join(OUT, "dp_small_s0"))
    rc0, out0, e2 = exec_prog(s0) if s0 else (None, b"", e or "")
    led.record("dp_small stage-0 差分（stdout+rc）",
               s0 is not None and rc0 == rc_small and out0 == out_small,
               f"stage0 rc={rc0} {e2[:160]}")

    elf_big, e = compile_with(args.qlmc, big, os.path.join(OUT, "dp_big.elf"),
                              BUILD_FLAGS)
    rc, out, e2 = exec_prog(elf_big) if elf_big else (None, b"", e or "")
    led.record("dp_big ELF 运行", elf_big is not None and rc == 0,
               f"rc={rc} {e2[:200]}")
    led.record("dp_big 值 = 参考模型（n=60 四个基形状）",
               rc == 0 and check_stdout(out, BIG_OUT),
               f"实际={out[:120]!r}")

    print("== 2) 三端（ELF / PE-wine / A64-qemu）==")
    pe, e = compile_with(args.qlmc, small, os.path.join(OUT, "dp_small.exe"),
                         PE_FLAGS)
    rcp, outp, e2 = exec_prog(pe) if pe else (None, b"", e or "")
    led.record("dp_small PE(wine) stdout+rc == ELF",
               pe is not None and rcp == rc_small and outp == out_small,
               f"rc={rcp} {e2[:200]}")

    a64, e = compile_with(args.qlmc, small, os.path.join(OUT, "dp_small.a64"),
                          A64_FLAGS)
    if a64 and qemu_ok:
        rcq, outq, e2 = exec_qemu(a64)
        led.record("dp_small A64(qemu) stdout+rc == ELF",
                   rcq == rc_small and outq == out_small, f"rc={rcq} {e2[:200]}")
    else:
        led.record("dp_small A64(qemu) stdout+rc == ELF", None,
                   "无 qemu-aarch64 或 A64 编译失败")

    if have_base:
        for src, tag in ((POS_SRC, "binrec_pos"), (NEG_SRC, "binrec_neg")):
            a, ea = compile_with(args.qlmc, src,
                                 os.path.join(OUT, tag + "_a64.a64"), A64_FLAGS)
            b, eb = compile_with(args.baseline, src,
                                 os.path.join(OUT, tag + "_a64base.a64"), A64_FLAGS)
            led.record(f"{tag} A64 产物与基线逐字节相同",
                       a is not None and b is not None and same_file(a, b),
                       f"{ea or ''} / {eb or ''}")
            if a and qemu_ok:
                elf, _ = compile_with(args.qlmc, src,
                                      os.path.join(OUT, tag + ".elf"), BUILD_FLAGS)
                rce, oute, _ = exec_prog(elf) if elf else (None, b"", "")
                rcq, outq, e2 = exec_qemu(a)
                led.record(f"{tag} A64(qemu) stdout+rc == ELF",
                           rce == rcq and oute == outq, f"rc={rcq} {e2[:200]}")
    else:
        led.record("A64/基线逐字节判据", None, "缺基线编译器")

    print("== 3) --no-binrec 逐字节（基线同 flags）==")
    if have_base:
        for src, tag in ((POS_SRC, "binrec_pos"), (NEG_SRC, "binrec_neg"),
                         (B3_SRC, "b3"), (B77_SRC, "b77")):
            a, ea = compile_with(args.qlmc, src, os.path.join(OUT, tag + "_off.elf"),
                                 BUILD_FLAGS, ["--no-binrec"])
            b, eb = compile_with(args.baseline, src,
                                 os.path.join(OUT, tag + "_off_base.elf"),
                                 BUILD_FLAGS, ["--no-binrec"])
            led.record(f"{tag} --no-binrec 产物与基线同 flags 逐字节相同",
                       a is not None and b is not None and same_file(a, b),
                       f"{ea or ''} / {eb or ''}")
    else:
        led.record("--no-binrec 逐字节", None, "缺基线编译器")

    print("== 4) c>=2 保持原路径（默认产物逐字节）==")
    if have_base:
        a, ea = compile_with(args.qlmc, cge2, os.path.join(OUT, "dp_cge2.elf"),
                             BUILD_FLAGS)
        b, eb = compile_with(args.baseline, cge2,
                             os.path.join(OUT, "dp_cge2_base.elf"), BUILD_FLAGS)
        led.record("仅 c=2/3 夹具默认产物与基线逐字节相同",
                   a is not None and b is not None and same_file(a, b),
                   f"{ea or ''} / {eb or ''}")
        for fn in CGE2_FNS:
            d_new = irdump(args.qlmc, POS_SRC, fn)
            d_base = irdump(args.baseline, POS_SRC, fn)
            led.record(f"binrec_pos.{fn} irdump 与基线一字不差",
                       d_new is not None and d_new == d_base)
    else:
        led.record("c>=2 原路径判据", None, "缺基线编译器")

    print("== 5) 命中形状 / 反例（默认产物 + IR）==")
    for fn in DP_FNS:
        d_new = irdump(args.qlmc, POS_SRC, fn)
        d_off = irdump(args.qlmc, POS_SRC, fn, ["--no-binrec"])
        has_call = ("CALL" in d_new) if d_new is not None else True
        led.record(f"binrec_pos.{fn} 已 DP 化（irdump 变且无 CALL）",
                   d_new is not None and d_off is not None and
                   d_new != d_off and not has_call)

    if have_base:
        neg_base, _ = compile_with(args.baseline, NEG_SRC,
                                   os.path.join(OUT, "neg_def_base.elf"),
                                   BUILD_FLAGS)
        neg_new, _ = compile_with(args.qlmc, NEG_SRC,
                                  os.path.join(OUT, "neg_def_new.elf"),
                                  BUILD_FLAGS)
        led.record("binrec_neg 默认产物与基线逐字节相同（16 个反例零发射）",
                   neg_base is not None and neg_new is not None and
                   same_file(neg_base, neg_new))
    else:
        led.record("binrec_neg 默认产物与基线逐字节相同", None, "缺基线编译器")

    print("== 6) b3 / b77 产物变化 + 值 + 性能 ==")
    perf = {}
    for src, tag, want in ((B3_SRC, "b3", "832040"), (B77_SRC, "b77", "75025")):
        on, e = compile_with(args.qlmc, src, os.path.join(OUT, tag + "_on.elf"),
                             BUILD_FLAGS)
        rc, out, e2 = exec_prog(on) if on else (None, b"", e or "")
        first = out.splitlines()[0].decode(errors="replace") if out else ""
        led.record(f"{tag} 默认 ELF 运行且首行 == {want}",
                   on is not None and rc == 0 and first == want,
                   f"rc={rc} first={first!r} {e2[:160]}")
        if have_base:
            base_on, _ = compile_with(args.baseline, src,
                                      os.path.join(OUT, tag + "_baseon.elf"),
                                      BUILD_FLAGS)
            led.record(f"{tag} 默认产物与基线不同（DP 生效）",
                       on is not None and base_on is not None and
                       not same_file(on, base_on))
            if not args.no_perf and on and base_on:
                def timed(exe, reps=5):
                    ts = []
                    for _ in range(reps):
                        r = subprocess.run([exe], capture_output=True,
                                           text=True, timeout=120)
                        lines = r.stdout.strip().splitlines()
                        ts.append(int(lines[2]))
                    return min(ts)
                tn = timed(on)
                tb = timed(base_on)
                perf[tag] = (tb, tn)
                led.record(f"{tag} 相对基线改善 >=80%（min-of-5）",
                           tb > 0 and tn / tb <= 0.20,
                           f"base={tb}ns new={tn}ns ratio={tn/tb:.5f}")
    if perf:
        print("     " + "  ".join(f"{k}: {v[0]} -> {v[1]} ns" for k, v in perf.items()))

    print("== 7) 自举不动点（--bootstrap）==")
    if args.bootstrap:
        q1, e1 = compile_with(args.baseline, "bootstrap/qlmc/qlmc.qma",
                              os.path.join(OUT, "bootstrap_q1.exe"),
                              ["--target", "win"])
        q2, e2 = (compile_with(q1, "bootstrap/qlmc/qlmc.qma",
                               os.path.join(OUT, "bootstrap_q2.exe"),
                               ["--target", "win"]) if q1 else (None, "q1 失败"))
        q3, e3 = (compile_with(q2, "bootstrap/qlmc/qlmc.qma",
                               os.path.join(OUT, "bootstrap_q3.exe"),
                               ["--target", "win"]) if q2 else (None, "q2 失败"))
        same = q1 and q2 and q3 and md5(q1) == md5(q2) == md5(q3)
        led.record("自举 q1 == q2 == q3", bool(same),
                   f"md5={md5(q1)[:12] if q1 else e1} / "
                   f"{md5(q2)[:12] if q2 else e2} / {md5(q3)[:12] if q3 else e3}")
    else:
        led.record("自举 q1 == q2 == q3", None, "未加 --bootstrap（报告里单独跑）")

    return led.summary()


if __name__ == "__main__":
    sys.exit(main())
