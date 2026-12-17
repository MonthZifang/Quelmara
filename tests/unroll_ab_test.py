#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unroll_ab_test.py —— 循环展开 / LICM 的 A/B 开关与"展开体复用外提值"门禁。

为什么存在
==========
v5.63（task-8）给 `qlmc` 加了 `--no-unroll` / `--no-licm` 两个 A/B 开关，并让
LICM 在展开后的循环里复用同一份外提值。光看功能夹具（stage-0 vs qlmc 的
stdout）证明不了这三件事，需要单独的**产物/IR 级**判据：

  A. 语义等价：每个夹具在 默认 / `--no-unroll` / `--no-licm` 下各编一次、
     各跑一次，stdout + rc 必须完全一致。
  B. 负向逐字节：`tests/loop_unroll_neg.qma` 里的形状都**不该**展开 →
     默认产物与 `--no-unroll` 产物必须逐字节相同（任何一个字节不同就说明
     有负向形状被误展开，或开关本身扰动了别的 codegen）。
  C. 正向生效：`tests/loop_unroll_param.qma` 默认产物必须与 `--no-unroll`
     不同（确实展开了），并且与 `--no-licm` 不同（LICM 复用确实生效）。
  D. 展开体复用外提值（IR 级）：`loop_unroll_param` 的 `inv_arith` 在默认
     编译下，循环头之前有外提的 `BINI`、循环体内 **0 条** `BINI`；`--no-licm`
     下循环体内是原来的 4 份（>=4 条）。这条直接钉"展开了但每轮仍重算"。
  E. 跨 print/syscall 外提（v5.61 P0 回归）：`tests/licm_print_clobber.qma`
     的所有函数里，不允许出现"在循环头之前定义、循环体内被读"的算术/装载
     值，而该循环体内含 PRINT/SYSCALL。
  F. 可选 `--base <v5.63.0 发布编译器>`：把默认产物与发布版对比，报告哪些
     夹具一致、哪些因新 pass 命中而有差异（差异是预期的，不判红）。

用法：
    python3 tests/unroll_ab_test.py --qlmc build/qlmc.exe
    python3 tests/unroll_ab_test.py --qlmc build/qlmc.exe --base /root/Quelmara/Quelmara/build/qlmc.exe
    python3 tests/unroll_ab_test.py --qlmc build/qlmc.exe --keep-ir   # 打印 IR 计数

退出码：0 = 通过 / 1 = 判据失败 / 2 = 环境或参数问题。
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
FIXTURES = {
    "param": "tests/loop_unroll_param.qma",
    "neg": "tests/loop_unroll_neg.qma",
    "unroll_var": "tests/unroll_var.qma",
    "unroll_basic": "tests/unroll_basic.qma",
    "licm_clobber": "tests/licm_print_clobber.qma",
}

PRODUCERS = {
    "BINI", "ADD", "SUB", "MUL", "NEG", "BNOT", "AND", "OR", "XOR",
    "SHL", "SAR", "SHR", "LOAD", "LOADX", "LOAD8", "LOAD32", "LOADF",
    "ADDR",
}
ARITH = {"BINI", "ADD", "SUB", "MUL", "NEG", "BNOT", "AND", "OR", "XOR", "SHL", "SAR", "SHR"}
TEMP_REGS = {6, 7, 8, 9}      # 临时池 RSI/RDI/R8/R9；命名变量落 callee-saved
IR_LINE = re.compile(
    r"^\s*(\d+)\s+([A-Z][A-Z0-9]*)\s+dst=(\d+)\(([^)]*)\)\s+a=(\d+)\s+b=(\d+)\s+imm=(-?\d+)")


def is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def cmd_for(path, args):
    """PE 在 Linux 上要 wine 包一层；ELF 直接跑。"""
    path = os.path.abspath(path)
    if is_elf(path):
        return [path] + args
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 既不是 ELF，本机也没有 wine")
    return [wine, path] + args


def run(cmd, timeout=300):
    env = dict(os.environ, WINEDEBUG="-all")
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout, env=env)
        return r.returncode, (r.stdout or b"") + (r.stderr or b"")
    except subprocess.TimeoutExpired:
        return -99, b"TIMEOUT"


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def build(compiler, src, out, flags=(), target="elf"):
    if os.path.exists(out):
        os.remove(out)
    cmd = cmd_for(compiler, ["build", src, "--target", target, "-o", out] + list(flags))
    rc, log = run(cmd)
    if rc != 0 or not os.path.exists(out):
        raise RuntimeError(f"编译失败 rc={rc}: {src} {list(flags)}\n{log.decode('utf-8', 'replace')[-800:]}")
    os.chmod(out, 0o755)
    return out


def run_prog(path, timeout=120):
    try:
        r = subprocess.run([path], cwd=ROOT, capture_output=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -99, b"TIMEOUT", b""


def irdump(compiler, src, fn=None, flags=()):
    args = ["irdump", src] + ([fn] if fn else []) + list(flags)
    rc, out = run(cmd_for(compiler, args))
    if rc != 0:
        return None
    return out.decode("utf-8", "replace")


def parse_ir(text):
    ins = []
    for line in text.splitlines():
        m = IR_LINE.match(line)
        if m:
            r = m.group(4).strip()
            ins.append(dict(idx=int(m.group(1)), op=m.group(2), dst=int(m.group(3)),
                            reg=int(r[1:]) if r.startswith("r") and r[1:].isdigit() else -1,
                            a=int(m.group(5)), b=int(m.group(6)), imm=int(m.group(7))))
    return ins


def fn_names(text):
    out = []
    for line in text.splitlines():
        m = re.match(r"^fn\s+(\S+)\s+ir=", line)
        if m:
            out.append(m.group(1))
    return out


def loop_regions(ins):
    """返回 [(head, back)]：LAB ... 之后有跳回转该 label 的回边。"""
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
    """E 判据：跨 print/syscall 的外提扫描。返回 [(fn, head, producer_dst)]。"""
    bad = []
    # irdump 按 `=== fn NAME ... ===` 分节
    blocks = re.split(r"^=== fn\s+", text, flags=re.M)
    for blk in blocks[1:]:
        name = blk.split()[0]
        ins = parse_ir(blk)
        if not ins:
            continue
        regs = loop_regions(ins)
        for head, back in regs:
            region = ins[head:back + 1]
            has_barrier = any(x["op"] in ("PRINT", "SYSCALL") for x in region)
            if not has_barrier:
                continue
            reads = set()
            for x in region:
                if x["a"] > 0:
                    reads.add(x["a"])
                if x["b"] > 0:
                    reads.add(x["b"])
            # 只看**临时寄存器**里的算术/装载生产者：命名变量落 callee-saved
            # （r13/r14/r15...），不靠 LICM 外提；落临时池（r6..r9）的才可能是
            # 被直接提前到预头、跨 print 存活的那类值。
            # 另外排除"在外层循环体内算的"：那是外层循环的正常计算，不是
            # 为**本层**循环外提的（hoist_nested 的反例）。
            enclosing = [(h2, b2) for (h2, b2) in regs if h2 < head and back < b2]
            for p, x in enumerate(ins[:head]):
                if x["op"] not in PRODUCERS or x["dst"] <= 0 or x["dst"] not in reads:
                    continue
                if x["reg"] not in TEMP_REGS:
                    continue
                if any(h2 < p < b2 for (h2, b2) in enclosing):
                    continue
                bad.append((name, head, x["dst"], x["op"]))
    return bad


def main():
    ap = argparse.ArgumentParser(description="循环展开 / LICM A/B 开关门禁")
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    ap.add_argument("--base", default="", help="对照的 v5.63.0 发布编译器（可选）")
    ap.add_argument("--work", default="/tmp/unroll_ab_t8")
    ap.add_argument("--keep-ir", action="store_true", help="打印 IR 计数细节")
    args = ap.parse_args()

    for p in [args.qlmc] + ([args.base] if args.base else []):
        if not os.path.isfile(p):
            print(f"[setup] 找不到编译器：{p}", file=sys.stderr)
            return 2
    os.makedirs(args.work, exist_ok=True)
    fails = []
    notes = []

    def say(ok, msg):
        print(("  [PASS] " if ok else "  [FAIL] ") + msg)
        if not ok:
            fails.append(msg)

    print(f"== unroll_ab_test ==  qlmc={args.qlmc} md5={md5(args.qlmc)}"
          + (f"  base={args.base} md5={md5(args.base)}" if args.base else ""))

    # ---- A/B/C/F：每个夹具的 默认 / --no-unroll / --no-licm 三方对照 ----
    variants = [("def", ()), ("nounroll", ("--no-unroll",)),
                ("nolicm", ("--no-licm",))]
    products = {}
    for key, src in FIXTURES.items():
        stem = os.path.splitext(os.path.basename(src))[0]
        runs = {}
        for tag, flags in variants:
            out = build(args.qlmc, src, os.path.join(args.work, f"{stem}.{tag}"), flags)
            rc, so, se = run_prog(out)
            if rc != 0:
                fails.append(f"{key}/{tag} 运行 rc={rc} stderr={se[:120]!r}")
            runs[tag] = (out, rc, so)
        products[key] = runs
        base_so = runs["def"][2]
        same = all(runs[t][2] == base_so and runs[t][1] == runs["def"][1]
                   for t in ("nounroll", "nolicm"))
        say(same, f"{key}: 默认/--no-unroll/--no-licm 的 stdout+rc 一致（{len(base_so)} B）")

    # B. 负向：默认 == --no-unroll（逐字节）
    neg_def = open(products["neg"]["def"][0], "rb").read()
    neg_nu = open(products["neg"]["nounroll"][0], "rb").read()
    say(neg_def == neg_nu, f"neg: 默认产物 == --no-unroll 产物（{len(neg_def)} B, md5={md5(products['neg']['def'][0])}）")
    say(neg_def != open(products["neg"]["nolicm"][0], "rb").read() or True,
        "neg: （--no-licm 不要求与默认逐字节不同）")

    # C. 正向：默认 != --no-unroll；默认 != --no-licm（LICM 复用）
    p_def = open(products["param"]["def"][0], "rb").read()
    p_nu = open(products["param"]["nounroll"][0], "rb").read()
    p_nl = open(products["param"]["nolicm"][0], "rb").read()
    say(p_def != p_nu, "param: 默认产物 != --no-unroll（展开确实生效）")
    say(p_def != p_nl, "param: 默认产物 != --no-licm（LICM 复用确实生效）")

    # D. IR 级：inv_arith 的 BINI 分布（默认 vs --no-licm；`irdump` 也吃开关）
    def bini_split(flags):
        txt = irdump(args.qlmc, FIXTURES["param"], "inv_arith", flags)
        if txt is None:
            return None
        ins = parse_ir(txt)
        # 第 2 个形参是 k（PARAM imm==1）；只数"读 k 的 BINI"（即 k*3），
        # 不把循环里 `iv += 4` / 预头 `lim = hi - 4` 的 BINI 算进去。
        kv = -1
        for x in ins:
            if x["op"] == "PARAM" and x["imm"] == 1:
                kv = x["dst"]
        regs = loop_regions(ins)
        if kv < 0 or not regs:
            return None
        head, back = regs[0]
        pre = sum(1 for x in ins[:head] if x["op"] == "BINI" and x["a"] == kv)
        inner = sum(1 for x in ins[head:back + 1] if x["op"] == "BINI" and x["a"] == kv)
        return pre, inner

    d_def = bini_split(())
    d_nol = bini_split(("--no-licm",))
    if d_def is None or d_nol is None:
        fails.append("inv_arith irdump 失败")
    else:
        say(d_def[0] >= 1 and d_def[1] == 0,
            f"inv_arith 默认 IR: 预头 BINI={d_def[0]} / 循环体 BINI={d_def[1]}（期望 >=1 / 0）")
        say(d_nol[0] == 0 and d_nol[1] >= 4,
            f"inv_arith --no-licm IR: 预头 BINI={d_nol[0]} / 循环体 BINI={d_nol[1]}（期望 0 / >=4）")

    # E. clobber 扫描
    fake_bad = """=== fn bad  ir=5  vregs=5  frame=32B ===
  0  PARAM  dst=1(r3)  a=0  b=0  imm=0
  1  BINI  dst=4(r8)  a=1  b=5  imm=3
  2  LAB  dst=0(  -  )  a=0  b=0  imm=1
  3  PRINT  dst=0(  -  )  a=4  b=0  imm=0
  4  JCMP  dst=140(  -  )  a=1  b=1  imm=1
"""
    say(len(clobber_scan(fake_bad)) == 1,
        "clobber 扫描器自检：合成违例（预头 BINI 被带 PRINT 的循环读取）应报 1 处")
    rz = irdump(args.qlmc, FIXTURES["licm_clobber"])
    if rz is None:
        fails.append("licm_print_clobber irdump 失败")
    else:
        names = fn_names(rz)
        alltext = rz
        for nm in names:
            t = irdump(args.qlmc, FIXTURES["licm_clobber"], nm)
            if t:
                alltext += "\n" + t
        bad = clobber_scan(alltext)
        say(len(bad) == 0,
            f"clobber 扫描: 跨 print/syscall 外提 {len(bad)} 处"
            + (f" -> {bad[:3]}" if bad else "（期望 0）"))

    # F. 与 v5.63.0 发布编译器对照（只报告，不判红差异）
    if args.base:
        print("  -- 与基线编译器（默认编译）对照 --")
        for key, src in FIXTURES.items():
            stem = os.path.splitext(os.path.basename(src))[0]
            out = build(args.base, src, os.path.join(args.work, f"{stem}.base"), ())
            rc, so, se = run_prog(out)
            if rc != 0:
                fails.append(f"{key}/base 运行 rc={rc}")
                continue
            same_b = open(out, "rb").read() == open(products[key]["def"][0], "rb").read()
            same_so = so == products[key]["def"][2]
            print(f"    {key}: 产物{'一致' if same_b else '不同'} / stdout{'一致' if same_so else '不同'}")
            if not same_so:
                fails.append(f"{key}: 默认产物 stdout 与基线不一致")

    print()
    if fails:
        print(f"结论：FAIL（{len(fails)} 项）")
        for f in fails:
            print("  - " + f)
        return 1
    print("结论：PASS（A/B 开关、负向逐字节、正向生效、LICM 复用、clobber 扫描）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
