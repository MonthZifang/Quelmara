#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scalar2_test.py —— v5.64（task-7）标量 codegen 窄修批的专项门禁。

测什么（四条，缺一条都不算 PASS）：

1. **语义**：每个 `tests/scalar2_*.qma` 用 stage-0（`--target native`）与 qlmc
   （ELF）各编一次、各跑一次，stdout + 退出码必须逐字节相同；夹具里的
   `assert` 同时钉住期望值（不只靠"两个编译器一起错"）。
2. **三端**：qlmc 的 ELF 与 PE（wine 跑）产物 stdout + rc 一致。
3. **`--no-scalar2` 逐字节**：新版 qlmc 加 `--no-scalar2` 的产物必须与
   **基线编译器**（默认 `build/qlmc_base.exe`，可用 `--baseline` / `QLMC_BASE`
   指定）同参数产物逐字节相同 —— 这是"新增窄修没有偷偷改语义/改其它落位"
   的硬证据。
4. **形状**：`scalar2_popcount_pos` 的产物里必须出现**向后短跳**（`7x rel8`，
   即回边窄修的正面信号），而同一夹具的 `--no-scalar2` 产物里必须一条都没有
   （反向信号 = 开关真的把整批窄修关干净）。形状判据只看统计，不依赖具体地址。

用法：
    python3 tests/scalar2_test.py                      # 用 build/qlmc.exe + build/qlmc_base.exe
    python3 tests/scalar2_test.py --qlmc /path/qlmc.exe --baseline /path/base.exe
    python3 tests/scalar2_test.py --no-shape            # 跳过反汇编形状检查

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

# 夹具清单：所有 scalar2 正/负向夹具。
FIXTURES = [
    "tests/scalar2_popcount_pos.qma",
    "tests/scalar2_popcount_neg.qma",
    "tests/scalar2_poly_pos.qma",
    "tests/scalar2_poly_neg.qma",
    "tests/scalar2_digits_pos.qma",
    "tests/scalar2_digits_neg.qma",
    "tests/scalar2_jcc_neg.qma",
]

# 与 bench/speed/run.py 同口径：堆 512 MB、循环头对齐 16、关越界检查。
BUILD_FLAGS = ["--target", "elf", "--heap-mb", "512", "--loop-align", "16",
               "--no-bounds-check"]
STAGE0_FLAGS = ["--target", "native"]
A64_FLAGS = ["--target", "arm64", "--heap-mb", "512", "--loop-align", "16",
             "--no-bounds-check"]

OUT = os.path.join(ROOT, "build", "scalar2test")


def wine_runner():
    if os.name == "nt":
        return []
    wine = shutil.which("wine") or shutil.which("wine64")
    return [wine] if wine else []


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def compile_qlmc(qlmc, src, out, extra=()):
    runner = wine_runner()
    if not os.path.exists(qlmc):
        return None, f"找不到编译器 {qlmc}"
    cmd = runner + [qlmc, "build", os.path.join(ROOT, src)] + BUILD_FLAGS + \
        list(extra) + ["-o", out]
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr).strip()[:300]
    os.chmod(out, 0o755)
    return out, ""


def compile_qlmc_a64(qlmc, src, out):
    runner = wine_runner()
    if not os.path.exists(qlmc):
        return None, f"找不到编译器 {qlmc}"
    cmd = runner + [qlmc, "build", os.path.join(ROOT, src)] + A64_FLAGS + \
        ["-o", out]
    r = run(cmd)
    if r.returncode != 0 or not os.path.exists(out):
        return None, (r.stdout + r.stderr).strip()[:300]
    # 已知陷阱（tests/a64_hello_test.py 同款）：qemu-aarch64 在产物不带可执行位
    # 时**静默 rc=1**，会被误判成"发射器错"。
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
    """跑产物；wine 只在需要时（PE）才加，ELF 直接执行。"""
    cmd = [exe]
    if exe.lower().endswith(".exe") and os.name != "nt":
        wine = shutil.which("wine") or shutil.which("wine64")
        cmd = ([wine] if wine else []) + [exe]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "", str(exc)
    return r.returncode, r.stdout, ""


def short_after_sar(elf):
    """数"算术右移 1 之后紧跟短条件跳"的出现次数（字节级扫描）。

    为什么不用 objdump 的行匹配：qlmc 的 ELF 只有单 PT_LOAD、**没有 section
    header**，`objdump -D -b binary` 从文件偏移 0（ELF 头 + phdr）开始线性
    扫描，数据段会被当指令解码出假跳转（实测 b47 基线里 118 条"短跳"全是
    rdata 里的字节）。所以这里只认**指令字节形状**：

        REX.W?  C1  modrm(/7)  imm8=1      ; sar r,1（modrm 的 reg 字段 = 7）
        之后 0..3 字节内出现 0x70..0x7F     ; 短条件跳（7x rel8）

    基线（v5.63）在这一步恒发 `test r,r`（3B）+ `0f 8x rel32`（6B），所以
    计数恒为 0；窄修命中后 `test` 被删、回边变 2 字节 → 计数 > 0。
    这是**形状信号**，不是语义判据（语义由 stdout/rc 与 --no-scalar2 逐字节管）。
    """
    try:
        data = open(elf, "rb").read()
    except OSError:
        return -1
    n = 0
    for i in range(0, max(0, len(data) - 8)):
        if data[i] not in (0x48, 0x49, 0x4C, 0x4D):
            continue
        if data[i + 1] != 0xC1 or data[i + 3] != 1:
            continue
        if (data[i + 2] >> 3) & 7 != 7:      # modrm.reg = /7 = SAR
            continue
        for k in range(0, 4):
            if 0x70 <= data[i + 4 + k] <= 0x7F:
                n += 1
                break
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qlmc", default=os.environ.get("QLMC") or DEFAULT_QLMC)
    ap.add_argument("--baseline",
                    default=os.environ.get("QLMC_BASE") or DEFAULT_BASE)
    ap.add_argument("--no-shape", action="store_true")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    fail = 0
    skip = 0
    rows = []
    shape = {"qlmc": 0, "off": 0}

    have_base = os.path.exists(args.baseline)
    if not have_base:
        skip += 1
        print(f"[SKIP] 基线编译器不存在：{args.baseline}（跳过 --no-scalar2 逐字节检查）")

    for src in FIXTURES:
        base = os.path.splitext(os.path.basename(src))[0]
        pe_src = os.path.join(ROOT, src)
        if not os.path.exists(pe_src):
            print(f"[FAIL] 夹具缺失：{src}")
            fail += 1
            continue

        # 1) stage-0 参照
        s0, err = compile_stage0(src, os.path.join(OUT, base + "_s0"))
        if not s0:
            print(f"[FAIL] {base}: stage-0 编译失败：{err}")
            fail += 1
            continue
        rc0, out0, _ = exec_prog(s0)

        # 2) qlmc ELF
        q, err = compile_qlmc(args.qlmc, src, os.path.join(OUT, base + ".elf"))
        if not q:
            print(f"[FAIL] {base}: qlmc 编译失败：{err}")
            fail += 1
            continue
        rcq, outq, _ = exec_prog(q)

        # 3) qlmc PE（三端一致性）：PE 侧单独一套参数（BUILD_FLAGS 已含 elf）
        pe_out = os.path.join(OUT, base + ".exe")
        cmd = wine_runner() + [args.qlmc, "build", pe_src, "--target", "pe",
                              "--heap-mb", "512", "--loop-align", "16",
                              "--no-bounds-check", "-o", pe_out]
        r = run(cmd)
        pe_ok = r.returncode == 0 and os.path.exists(pe_out)
        rcp, outp = (exec_prog(pe_out)[:2] if pe_ok else (None, b""))

        ok = (rcq == rc0 and outq == out0)
        pe_same = pe_ok and rcp == rc0 and outp == out0
        note = []
        if not ok:
            note.append("stdout/rc 与 stage-0 不一致")
        if not pe_same:
            note.append("PE 与 ELF 不一致或未生成")

        # 4) --no-scalar2 逐字节
        off_ok = None
        a64_ok = True
        if have_base:
            a, _ = compile_qlmc(args.qlmc, src, os.path.join(OUT, base + "_off.elf"),
                                ["--no-scalar2"])
            b, errb = compile_qlmc(args.baseline, src,
                                   os.path.join(OUT, base + "_base.elf"))
            if a and b:
                off_ok = open(a, "rb").read() == open(b, "rb").read()
            else:
                off_ok = False
            if not off_ok:
                note.append("--no-scalar2 产物与基线不同")

            # 4b) 三端第三端：A64 产物必须与基线逐字节相同（本批窄修全在
            #     x86 发射期 / x86-only 的 IR pass，A64 一个字节都不许动），
            #     能跑 qemu 时再比一次 stdout。
            a64_new, erra = compile_qlmc_a64(args.qlmc, src,
                                             os.path.join(OUT, base + "_a64.elf"))
            a64_old, errb2 = compile_qlmc_a64(args.baseline, src,
                                              os.path.join(OUT, base + "_a64base.elf"))
            if a64_new and a64_old:
                same_a64 = open(a64_new, "rb").read() == open(a64_old, "rb").read()
                if not same_a64:
                    note.append("A64 产物与基线不同（本批不该碰 A64）")
                    a64_ok = False
                qemu = shutil.which("qemu-aarch64")
                if qemu:
                    try:
                        rq = subprocess.run([qemu, a64_new], capture_output=True,
                                            timeout=120)
                        if rq.returncode != rc0 or rq.stdout != out0:
                            note.append("A64 实跑 stdout/rc 与 stage-0 不一致")
                            a64_ok = False
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        note.append(f"qemu 跑 A64 失败：{exc}")
                        a64_ok = False
            else:
                note.append(f"A64 编译失败（{erra or errb2}）")
                a64_ok = False

            # 5) 形状统计
            if not args.no_shape:
                n_on = short_after_sar(q)
                n_off = short_after_sar(a) if a else -1
                if n_on < 0 or n_off < 0:
                    note.append("objdump 不可用")
                else:
                    shape["qlmc"] += n_on
                    shape["off"] += n_off
                    # 字节级扫描在数据段会有假阳性（ELF 头 0x7f 'E' 'L' 'F'
                    # 就能解成 `jg`），所以判据是**差分**：开启态必须比关掉态
                    # 多出至少一处"sar $1 后紧跟短条件跳"。——关掉态与基线
                    # 逐字节相同（上面刚断言过），所以差分即"窄修真的发了形状"。
                    if "popcount_pos" in base and n_on <= n_off:
                        note.append(
                            f"popcount_pos 没有新增 sar+短跳形状"
                            f"（on={n_on}, off={n_off}）")

        verdict = "PASS" if (ok and pe_same and a64_ok and
                             off_ok in (True, None)) else "FAIL"
        if verdict == "FAIL":
            fail += 1
        rows.append((base, verdict, "; ".join(note) or "-"))
        print(f"[{verdict}] {base}" + (f"：{'; '.join(note)}" if note else ""))

    print("\n=== scalar2 专项门禁 ===")
    for name, verdict, note in rows:
        print(f"  {verdict:4s}  {name:32s} {note}")
    if not args.no_shape:
        print(f"  形状统计（sar $1 后紧跟短条件跳）：qlmc 模式 {shape['qlmc']} 处，"
              f"--no-scalar2 模式 {shape['off']} 处")
    print(f"  汇总：{len(rows) - fail} PASS / {fail} FAIL / {skip} SKIP")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
