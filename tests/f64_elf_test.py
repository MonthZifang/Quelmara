#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""f64_elf_test.py —— std/f64 三端可编 + 19 位字面量残差（M30）判据

## 背景

`std/f64.qma` 的 `_decompose` 原来用 19 位字面量 `9223372036854775808.0`
（= 2^63）当循环上界。编译器 `_f64_bits` 只接受 |m| <= 2^53 的十进制尾数，
这个字面量折不出 IEEE 位模式：

* ELF x86-64：退到运行期 `RT_FPARSE`（`CALLRT imm=15`，手写 `__fparse`），
  `import std.f64` 的任何程序都多背一次运行期 strtod 依赖；
* arm64（tgt=1 + arch=2，与 ELF 共用字面量语义）：直接编译期 `_die(2)`，
  点名 "这个 f64 字面量编译期算不出 IEEE 位模式"。

修法（不改编译器语义）：把上界改写成 `4294967296.0 * 2147483648.0`
（2^32 × 2^31；两个因子都能在编译期精确折叠，乘积位模式仍是
0x43E0000000000000 = 2^63），于是 std/f64 的每个 f64 字面量都在编译期折叠，
整个模块不再有 RT_FPARSE 调用点。

## 判据（夹具 tests/f64_elf.qma）

1. `--target elf` 与 `--target win` 各编一次：stdout + rc **逐字节相同**；
2. 两者都等于 `GOLDEN`（17 行，由 stage-0 native 实测生成）；`--stage0`
   默认再当场用 stage-0 native 编一遍核对（防止 GOLDEN 写死抄错）；
3. **IR 门禁**：整个程序的 IR 里 `CALLRT ... imm=15`（RT_FPARSE）调用点 = 0。
   旧版 `_decompose` 稳定留下 1 个，这条是 M30 残差的正面棘轮；
4. `--target arm64` 不得再报 "这个 f64 字面量编译期算不出"（M30 残留）。
   块 7（A64 f64 opcode/运行库）未落地时编译期会停在 `尚未实现 opcode`，
   以 SKIP 记录并打印原因；块 7 落地后自动升级为 qemu 实跑 + 与 GOLDEN 对拍。

## 用法

    python3 tests/f64_elf_test.py                       # 全套（PE 走 wine）
    python3 tests/f64_elf_test.py --qlmc build/qlmc.exe
    python3 tests/f64_elf_test.py --no-stage0           # 不跑 stage-0 复核
    python3 tests/f64_elf_test.py --no-ir               # 跳过 IR 门禁（调试用）

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误（缺 qlmc 等）。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "f64_elf")
SRC = "tests/f64_elf.qma"

# stage-0 native 实测的 17 行 golden（tests/f64_elf.qma 的精确 stdout）
GOLDEN = (
    b"2.5\n"
    b"-125\n"
    b"3\n"
    b"0.1\n"
    b"1e+300\n"
    b"9.99988867182683e-321\n"
    b"123456789.12345679\n"
    b"4.94065645841247e-324\n"
    b"2.5\n"
    b"true\n"
    b"true\n"
    b"9223372036854776000\n"
    b"9223372036854775000\n"
    b"9223372036854778000\n"
    b"1e-300\n"
    b"1.7976931348623151e+308\n"
    b"true\n"
    b"false\n"
)

# M30 残留的编译期诊断（arm64 上出现过就判红）
LIT_REJECT = "f64 字面量编译期算不出"
# A64 块 7 未落地时的诊断（不是本判据的失败，记 SKIP）
A64_PENDING = "尚未实现 opcode"


class Ledger:
    def __init__(self):
        self.ok = 0
        self.bad = 0
        self.skip = 0

    def record(self, name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" —— {detail}" if detail else ""))
        if ok:
            self.ok += 1
        else:
            self.bad += 1

    def skip_(self, name, why):
        print(f"  [SKIP] {name} —— {why}")
        self.skip += 1


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def _is_pe(path):
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def tool_cmd(path):
    """qlmc/产物 → argv 前缀：ELF 直接跑，其余（PE）走 wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        return None
    return [wine, path]


def _env():
    env = dict(os.environ, WINEDEBUG="-all", PYTHONUNBUFFERED="1")
    if not env.get("XDG_RUNTIME_DIR"):
        xdg = "/tmp/f64_elf_xdg"
        os.makedirs(xdg, exist_ok=True)
        env["XDG_RUNTIME_DIR"] = xdg
    return env


def run(cmd, timeout=600):
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True,
                              env=_env(), timeout=timeout)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = b""
            stderr = b"TIMEOUT"
        return _R()


def compile_to(qcmd, target, out):
    return run(qcmd + ["build", SRC, "--target", target, "-o", out])


def ir_fparse_sites(qcmd, src):
    """(函数名 -> RT_FPARSE 调用点数)；同时返回函数总数。"""
    r = run(qcmd + ["irdump", src])
    if r.returncode != 0:
        raise RuntimeError("irdump 失败：" + r.stderr.decode("utf-8", "replace")[-500:])
    fns = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("fn "):
            fns.append(line.split()[1])
    hits = {}
    for fn in fns:
        d = run(qcmd + ["irdump", src, fn])
        n = 0
        for line in d.stdout.decode("utf-8", "replace").splitlines():
            if "CALLRT" in line and "imm=15" in line:
                n += 1
        if n:
            hits[fn] = n
    return hits, len(fns)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--no-stage0", action="store_true", help="跳过 stage-0 native 复核")
    ap.add_argument("--no-ir", action="store_true", help="跳过 IR 门禁")
    args = ap.parse_args()

    ledger = Ledger()
    print("== f64_elf_test：std/f64 三端可编 + M30 字面量残差 ==")

    if not os.path.isfile(args.qlmc):
        print(f"[setup] 找不到 qlmc：{args.qlmc}")
        return 2
    qcmd = tool_cmd(args.qlmc)
    if qcmd is None:
        print(f"[setup] {args.qlmc} 不是 ELF，且本机没有 wine")
        return 2
    os.makedirs(BUILD, exist_ok=True)

    # ---------- 1. x86 两目标：编译 ----------
    outs = {}
    for target in ("elf", "win"):
        out = os.path.join(BUILD, "f64_elf." + ("elf" if target == "elf" else "exe"))
        r = compile_to(qcmd, target, out)
        ok = r.returncode == 0 and os.path.isfile(out)
        ledger.record(f"--target {target} 编译", ok,
                      "" if ok else (r.stderr.decode("utf-8", "replace")[-400:]))
        if ok:
            outs[target] = out

    if "elf" in outs:
        ok = _is_elf(outs["elf"])
        ledger.record("ELF 产物是 ELF64", ok)
    if "win" in outs:
        ok = _is_pe(outs["win"])
        ledger.record("PE 产物是 PE32+", ok)

    # ---------- 2. x86 两目标：stdout + rc 逐字节相同 ----------
    runs = {}
    for target, out in outs.items():
        if target == "elf":
            os.chmod(out, 0o755)
        cmd = tool_cmd(out)
        if cmd is None:
            ledger.skip_(f"--target {target} 实跑", "本机没有 wine")
            continue
        r = run(cmd)
        runs[target] = r
        ledger.record(f"--target {target} 实跑 rc=0", r.returncode == 0,
                      f"rc={r.returncode}")

    if "elf" in runs and "win" in runs:
        a, b = runs["elf"], runs["win"]
        ledger.record("ELF/PE stdout 逐字节相同", a.stdout == b.stdout,
                      f"{len(a.stdout)}B vs {len(b.stdout)}B")
        ledger.record("ELF/PE rc 相同", a.returncode == b.returncode,
                      f"{a.returncode} vs {b.returncode}")

    # ---------- 3. golden（stage-0 native 实测；可当场复核） ----------
    for target, r in runs.items():
        ledger.record(f"--target {target} stdout == stage-0 golden",
                      r.stdout == GOLDEN,
                      "" if r.stdout == GOLDEN else
                      f"got {len(r.stdout)}B, want {len(GOLDEN)}B")

    cli = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
    if not args.no_stage0 and os.path.isfile(cli):
        out = os.path.join(BUILD, "stage0.native")
        r = run([sys.executable, cli, "build", SRC, "--target", "native",
                 "-o", out], timeout=900)
        if r.returncode != 0 or not os.path.isfile(out):
            ledger.record("stage-0 native 复核（编译）", False,
                          r.stderr.decode("utf-8", "replace")[-400:])
        else:
            os.chmod(out, 0o755)
            rr = run([out])
            ledger.record("stage-0 native stdout == GOLDEN", rr.stdout == GOLDEN,
                          f"rc={rr.returncode}")
    elif not args.no_stage0:
        ledger.skip_("stage-0 native 复核", "找不到 tools/stage0/qlm_cli.py")

    # ---------- 4. IR 门禁：std/f64 不许有 RT_FPARSE 调用点 ----------
    if not args.no_ir:
        try:
            hits, nfn = ir_fparse_sites(qcmd, SRC)
            detail = "" if not hits else "命中：" + ", ".join(
                f"{k}×{v}" for k, v in sorted(hits.items()))
            ledger.record(f"IR：{nfn} 个函数 RT_FPARSE 调用点 = 0",
                          not hits, detail)
        except RuntimeError as e:
            ledger.record("IR：irdump 可执行", False, str(e))

    # ---------- 5. arm64：M30 字面量拒绝不得回归 ----------
    out64 = os.path.join(BUILD, "f64_elf.a64")
    r64 = compile_to(qcmd, "arm64", out64)
    err64 = r64.stderr.decode("utf-8", "replace")
    if LIT_REJECT in err64:
        ledger.record("arm64 无 M30 字面量拒绝", False,
                      err64.strip().splitlines()[0][:200])
    elif r64.returncode == 0 and os.path.isfile(out64):
        ledger.record("arm64 无 M30 字面量拒绝", True, "编译通过")
        qemu = shutil.which(args.qemu)
        if qemu:
            # qemu-aarch64 对**没有可执行位**的 ELF 会静默 rc=1（stdout/stderr 全空），
            # 看起来像 A64 运行时炸了；它其实根本没启动程序。qlmc 写产物默认 0644，
            # 所以跑之前必须 chmod（与 a64_mem_test.py 的同类判据一致）。
            os.chmod(out64, 0o755)
            rr = run([qemu, out64])
            ledger.record("arm64 qemu 实跑 stdout == GOLDEN", rr.stdout == GOLDEN,
                          f"rc={rr.returncode}")
        else:
            ledger.skip_("arm64 qemu 实跑", f"本机没有 {args.qemu}")
    elif A64_PENDING in err64:
        first = next((ln for ln in err64.splitlines() if "尚未实现" in ln), "")
        ledger.skip_("arm64 编译", "块 7（A64 f64）未落地：" + first.strip()[:120])
    else:
        ledger.record("arm64 无 M30 字面量拒绝", False,
                      err64.strip().splitlines()[0][:200] if err64.strip() else
                      f"rc={r64.returncode}")

    print(f"\n== 汇总：PASS={ledger.ok} FAIL={ledger.bad} SKIP={ledger.skip} ==")
    return 0 if ledger.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
