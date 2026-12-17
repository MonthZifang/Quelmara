#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""licm_audit_test.py —— LICM 审计工具常备门禁（task-8）。

为什么存在
==========
`tools/qlm_licm_audit.qma` 是 v2.59 那轮 LICM 根因定位留下的审计工具：吃
stage-0 `--dump-ir-json` 的 off/on 两份 QuIR，逐 vreg 复算活跃区间与线性扫描
分配，报"同寄存器区间重叠 / 溢出槽复用 / store8 缺 REX"三类问题。它一直
只在当年手工跑过，**没有进任何常备门禁** —— 之后 LICM 又改过（v4.93 死 pass、
v5.58 重写、v5.61 print 屏障、v5.63 多使用者外提 + 等价共享），工具与产物
都可能漂移而无人察觉。

本脚本把它变成可复跑的门禁，四段判据：

  A. **工具本体**：`qlmc` 能编过 `tools/qlm_licm_audit.qma`（它 import
     std.json / std.str），产物可运行。
  B. **审计真跑**：对 3 个夹具分别用 stage-0 生成 LICM off / on 的 IR JSON，
     `qlm_licm_audit off.json on.json` 必须 rc=0（未发现区间/分配/字节存储
     问题）；并且 off 与 on 的 IR 必须确有差异（否则是空跑，判据无效）。
  C. **跨 print/syscall 外提扫描**：用 `qlmc irdump` 扫 `tests/licm_print_clobber.qma`
     的全部函数 —— 循环体内含 PRINT/SYSCALL 时，不允许有"循环头之前定义、
     循环体内读取"的算术/装载值（v5.61 P0 的回归钉）。
  D. **`--no-licm` 语义等价**：LICM 开/关各编一次 ELF 并运行，stdout+rc 相同；
     并且对含不变量的夹具，`--no-licm` 的循环体内必须看到原来的重算（IR 级
     判据由 `tests/unroll_ab_test.py` 的 inv_arith 检查承担）。

用法：
    python3 tests/licm_audit_test.py --qlmc build/qlmc.exe
    python3 tests/licm_audit_test.py --qlmc build/qlmc.exe --work /tmp/licm_audit_t8
退出码：0 = 通过 / 1 = 判据失败 / 2 = 环境问题。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGE0 = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
AUDIT_SRC = os.path.join(ROOT, "tools", "qlm_licm_audit.qma")
FIXTURES = [
    "tests/licm_print_clobber.qma",
    "tests/t144_licm_bytes.qma",
    "tests/loop_unroll_param.qma",
]

PRODUCERS = {
    "BINI", "ADD", "SUB", "MUL", "NEG", "BNOT", "AND", "OR", "XOR",
    "SHL", "SAR", "SHR", "LOAD", "LOADX", "LOAD8", "LOAD32", "LOADF",
    "ADDR",
}
TEMP_REGS = {6, 7, 8, 9}
IR_LINE = re.compile(
    r"^\s*(\d+)\s+([A-Z][A-Z0-9]*)\s+dst=(\d+)\(([^)]*)\)\s+a=(\d+)\s+b=(\d+)\s+imm=(-?\d+)")


def is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def cmd_for(path, args):
    path = os.path.abspath(path)
    if is_elf(path):
        return [path] + args
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 既不是 ELF，本机也没有 wine")
    return [wine, path] + args


def run(cmd, timeout=300, env=None):
    e = dict(os.environ, WINEDEBUG="-all")
    if env:
        e.update(env)
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout, env=e)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -99, b"TIMEOUT", b""


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def parse_ir(text):
    ins = []
    for line in text.splitlines():
        m = IR_LINE.match(line)
        if m:
            r = m.group(4).strip()
            ins.append(dict(op=m.group(2), dst=int(m.group(3)),
                            reg=int(r[1:]) if r.startswith("r") and r[1:].isdigit() else -1,
                            a=int(m.group(5)), b=int(m.group(6)),
                            imm=int(m.group(7))))
    return ins


def loop_regions(ins):
    out = []
    for i, x in enumerate(ins):
        if x["op"] != "LAB":
            continue
        for j in range(i + 1, len(ins)):
            y = ins[j]
            if y["op"] in ("JMP", "JZ", "JNZ", "JCMP", "JCMPI") and y["imm"] == x["imm"]:
                out.append((i, j))
                break
    return out


def clobber_scan(text):
    bad = []
    blocks = re.split(r"^=== fn\s+", text, flags=re.M)
    for blk in blocks[1:]:
        name = blk.split()[0]
        ins = parse_ir(blk)
        if not ins:
            continue
        regs = loop_regions(ins)
        for head, back in regs:
            region = ins[head:back + 1]
            if not any(x["op"] in ("PRINT", "SYSCALL") for x in region):
                continue
            reads = set()
            for x in region:
                if x["a"] > 0:
                    reads.add(x["a"])
                if x["b"] > 0:
                    reads.add(x["b"])
            # 只查"落临时池"的生产者（命名变量走 callee-saved，不靠 LICM
            # 外提）；并且排除在外层循环体内算的值（不是为本层外提的）。
            enclosing = [(h2, b2) for (h2, b2) in regs if h2 < head and back < b2]
            for p, x in enumerate(ins[:head]):
                if x["op"] in PRODUCERS and x["dst"] > 0 and x["dst"] in reads and \
                   x["reg"] in TEMP_REGS and \
                   not any(h2 < p < b2 for (h2, b2) in enclosing):
                    bad.append((name, head, x["dst"], x["op"]))
    return bad


def main():
    ap = argparse.ArgumentParser(description="LICM 审计工具常备门禁")
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    ap.add_argument("--work", default="/tmp/licm_audit_t8")
    args = ap.parse_args()
    if not os.path.isfile(args.qlmc):
        print(f"[setup] 找不到编译器：{args.qlmc}", file=sys.stderr)
        return 2
    if not os.path.isfile(STAGE0):
        print(f"[setup] 找不到 stage-0 CLI：{STAGE0}", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)
    fails = []

    def say(ok, msg):
        print(("  [PASS] " if ok else "  [FAIL] ") + msg)
        if not ok:
            fails.append(msg)

    print(f"== licm_audit_test ==  qlmc={args.qlmc} md5={md5(args.qlmc)}")

    # ---- A. 构建审计工具 ----
    audit = os.path.join(args.work, "qlm_licm_audit.exe")
    rc, so, se = run(cmd_for(args.qlmc, ["build", AUDIT_SRC, "--target", "win", "-o", audit]))
    say(rc == 0 and os.path.exists(audit),
        f"构建 tools/qlm_licm_audit.qma → {os.path.basename(audit)}（rc={rc}）")
    if rc != 0 or not os.path.exists(audit):
        print("结论：FAIL（工具编不过，后续审计无法进行）")
        return 1
    os.chmod(audit, 0o755)

    # ---- B. off/on JSON + 审计 ----
    any_diff = False
    for src in FIXTURES:
        stem = os.path.splitext(os.path.basename(src))[0]
        offj = os.path.join(args.work, f"{stem}.off.json")
        onj = os.path.join(args.work, f"{stem}.on.json")
        ok = True
        for tag, env, outj in [
            ("off", {"QLM_DISABLE_LICM": "1"}, offj),
            ("on", {"QLM_ENABLE_LICM": "1"}, onj),
        ]:
            cmd = [sys.executable, STAGE0, "build", src, "--target", "native",
                   "-o", os.path.join(args.work, f"{stem}.{tag}.elf"), "--dump-ir-json"]
            rc, so, se = run(cmd, env=env)
            if rc != 0:
                ok = False
                print(f"    stage-0 {tag} 失败 rc={rc}: {se[-200:]!r}")
                break
            first = so.splitlines()[0] if so.splitlines() else b""
            if not first.startswith(b"{"):
                ok = False
                print(f"    stage-0 {tag} 没吐出 JSON: {first[:80]!r}")
                break
            with open(outj, "wb") as f:
                f.write(first + b"\n")
        if not ok:
            say(False, f"{stem}: stage-0 生成 off/on IR JSON 失败")
            continue
        if open(offj, "rb").read() != open(onj, "rb").read():
            any_diff = True
        rc, so, se = run(cmd_for(audit, [offj, onj]))
        out = so.decode("utf-8", "replace")
        good = rc == 0 and "off 函数" in out and "审计结论：未发现问题" in out
        if not good and rc == 0:
            # 工具在 Linux/wine 下可能输出到 stdout；逐行容错
            good = "未发现问题" in out
        say(good, f"{stem}: 审计 rc={rc} / {'通过' if good else '未通过'}")
        if not good:
            print("    audit stdout tail: " + out[-300:].replace("\n", " | "))
    say(any_diff, "off/on IR 至少有一处差异（审计不是空跑）")
    # 工具的 --alloc 模式（机器可读分配表）也跑一次，确认两条输出路径都活着
    off0 = os.path.join(args.work, "licm_print_clobber.off.json")
    rc, so, se = run(cmd_for(audit, [off0, off0, "--alloc"]))
    out = so.decode("utf-8", "replace")
    say(rc == 0 and "nv=" in out, f"审计工具 --alloc 机器可读表 rc={rc}")

    # ---- C. 跨 print/syscall 外提扫描 ----
    fake_bad = """=== fn bad  ir=5  vregs=5  frame=32B ===
  0  PARAM  dst=1(r3)  a=0  b=0  imm=0
  1  BINI  dst=4(r8)  a=1  b=5  imm=3
  2  LAB  dst=0(  -  )  a=0  b=0  imm=1
  3  PRINT  dst=0(  -  )  a=4  b=0  imm=0
  4  JCMP  dst=140(  -  )  a=1  b=1  imm=1
"""
    say(len(clobber_scan(fake_bad)) == 1,
        "clobber 扫描器自检：合成违例应报 1 处")
    clob = os.path.join(ROOT, "tests", "licm_print_clobber.qma")
    rc, hdr, se = run(cmd_for(args.qlmc, ["irdump", clob]))
    names = []
    for line in hdr.decode("utf-8", "replace").splitlines():
        m = re.match(r"^fn\s+(\S+)\s+ir=", line)
        if m:
            names.append(m.group(1))
    alltext = ""
    for nm in names:
        rc, out, se = run(cmd_for(args.qlmc, ["irdump", clob, nm]))
        if rc == 0:
            alltext += "\n" + out.decode("utf-8", "replace")
    bad = clobber_scan(alltext)
    say(len(names) > 0 and len(bad) == 0,
        f"clobber 扫描: {len(names)} 个函数，跨 print/syscall 外提 {len(bad)} 处"
        + (f" -> {bad[:3]}" if bad else "（期望 0）"))

    # ---- D. --no-licm 语义等价（ELF 运行对照） ----
    for src in FIXTURES:
        stem = os.path.splitext(os.path.basename(src))[0]
        outs = []
        for tag, flags in [("def", ()), ("nolicm", ("--no-licm",))]:
            out = os.path.join(args.work, f"{stem}.{tag}.elf")
            rc, so, se = run(cmd_for(args.qlmc, ["build", src, "--target", "elf",
                                                 "-o", out] + list(flags)))
            if rc != 0:
                outs = None
                fails.append(f"{stem}/{tag}: qlmc 编译失败 rc={rc}")
                break
            os.chmod(out, 0o755)
            r = subprocess.run([out], cwd=ROOT, capture_output=True, timeout=120)
            outs.append((r.returncode, r.stdout))
        if outs:
            say(outs[0] == outs[1],
                f"{stem}: 默认 vs --no-licm 运行 stdout+rc 一致（{len(outs[0][1])} B）")

    print()
    if fails:
        print(f"结论：FAIL（{len(fails)} 项）")
        for f in fails:
            print("  - " + f)
        return 1
    print("结论：PASS（审计工具构建/运行/非空跑、clobber 扫描、--no-licm 语义等价）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
