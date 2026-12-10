#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""elf_diff.py — 快速 ELF 差分：stage-0 `--target native` vs qlmc `--target elf`

目的：统一核心（第一阶段）要求两侧语义一致。PE 侧已有 qlmc_test.py 做逐字节差分，
但那条链路每例都要过 wine（约 9 s 一例），批量扫描太慢。ELF 侧两个编译器都能产出
**可直接 execve** 的静态可执行文件，跑起来是毫秒级，所以这里用 ELF 做"语义探针"。

判据：stage-0 native 与 qlmc elf 两侧可执行文件的 stdout + 退出码 **逐字节相同**。

无法比较的情形（记 SKIP，不算失败）：
  * 夹具用了 @ffi / spawn / thread —— ELF 侧结构上不支持（PE 专属），编译期即拒。
  * 一侧编得过、另一侧编不过 —— 这记 **FAIL**（那是真的能力分叉）。

用法：
  python tests/elf_diff.py                # 全部夹具
  python tests/elf_diff.py s6_vec s21_f64 # 指定
  python tests/elf_diff.py --list
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
QLMC = os.path.join(ROOT, "build", "qlmc.exe")
BUILD = os.path.join(ROOT, "build")


def _qlmc_argv():
    if os.name == "nt":
        return [QLMC]
    import shutil
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine")
    return [wine, QLMC]


def cases():
    src = open(os.path.join(ROOT, "tests", "qlmc_test.py"), encoding="utf-8").read()
    return re.findall(r'\("([^"]+)",\s*"([^"]+)"\)', src)


def build(argv, src, out, target):
    env = dict(os.environ)
    env["WINEDEBUG"] = "-all"
    r = subprocess.run(argv + ["build", src, "--target", target, "-o", out],
                       cwd=ROOT, capture_output=True, text=True, timeout=600, env=env)
    return r.returncode, (r.stdout or "")[-400:] + (r.stderr or "")[-400:]


def run_exe(path):
    os.chmod(path, 0o755)
    r = subprocess.run([path], capture_output=True, timeout=120)
    return r.returncode, r.stdout


def one(name, rel):
    src = os.path.join(ROOT, rel)
    if not os.path.isfile(src):
        return "SKIP", f"{name}: 文件不存在 {rel}"
    o0 = os.path.join(BUILD, f"_elf_{name}_s0")
    o1 = os.path.join(BUILD, f"_elf_{name}_q")
    for p in (o0, o1):
        if os.path.exists(p):
            os.remove(p)
    rc0, msg0 = build([PY, CLI], src, o0, "native")
    rc1, msg1 = build(_qlmc_argv(), src, o1, "elf")
    ok0 = rc0 == 0 and os.path.exists(o0)
    ok1 = rc1 == 0 and os.path.exists(o1)
    if not ok0 and not ok1:
        # 两侧都编不过：可能是 @ffi/spawn 结构不支持，记 SKIP（无分叉可测）
        return "SKIP", f"{name}: 两侧都编不出 ELF（{msg0.strip()[:120] or msg1.strip()[:120]}）"
    if ok0 != ok1:
        which = "stage-0 编不出" if not ok0 else "qlmc 编不出"
        msg = (msg0 if not ok0 else msg1).strip()[:200]
        return "FAIL", f"{name}: 能力分叉（{which}）\n      {msg}"
    # 两侧都编出：跑，逐字节比
    try:
        rca, outa = run_exe(o0)
    except Exception as ex:
        return "FAIL", f"{name}: stage-0 产物跑挂 {ex}"
    try:
        rcb, outb = run_exe(o1)
    except Exception as ex:
        return "FAIL", f"{name}: qlmc 产物跑挂 {ex}"
    if rca == rcb and outa == outb:
        return "PASS", f"{name}: 逐字节一致（{len(outa)} 字节, rc={rca}）"
    return "FAIL", (f"{name}: 输出不同 rc {rca} vs {rcb}\n"
                    f"      stage0={outa[:200]!r}\n      qlmc  ={outb[:200]!r}")


def main():
    all_cases = cases()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--list" in sys.argv:
        for n, r in all_cases:
            print(n, r)
        return 0
    want = set(args)
    selected = [(n, r) for n, r in all_cases if not want or n in want]
    npass = nskip = nfail = 0
    fails = []
    for name, rel in selected:
        st, msg = one(name, rel)
        print(f"[{st}] {msg}")
        if st == "PASS":
            npass += 1
        elif st == "SKIP":
            nskip += 1
        else:
            nfail += 1
            fails.append(name)
    print("-" * 52)
    print(f"PASS={npass} SKIP={nskip} FAIL={nfail}")
    if fails:
        print("FAIL 用例：" + " ".join(fails))
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
