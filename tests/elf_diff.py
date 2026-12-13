#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""elf_diff.py — 快速 ELF 差分：stage-0 `--target native` vs qlmc `--target elf`

目的：统一核心（第一阶段）要求两侧语义一致。PE 侧已有 qlmc_test.py 做逐字节
差分，但那条链路每例都要过 wine（约 9 s 一例），批量扫描太慢。ELF 侧两个
编译器都能产出**可直接 execve** 的静态可执行文件，跑起来是毫秒级，所以这里
用 ELF 做"语义探针"。

判据：stage-0 native 与 qlmc elf 两侧可执行文件的 stdout + 退出码**逐字节相同**。

无法比较的情形（记 SKIP，不算失败）：
  * 两侧都编不出 —— 多半是夹具用了 @ffi / spawn / thread（ELF 侧结构不支持，
    编译期即拒）。
  * 一侧编得过、另一侧编不过 —— 这记 **FAIL**（那是真的能力分叉）。

## v4.271：接进 CI

本文件从 v3.x 起就存在，但**零调用点**（v4.260 侦察结论）：全仓没有任何
yml/sh/py 调用它，于是 **ELF 侧运行时差分在 CI 里一直缺席**，而 PE 侧有
qlmc_test.py。v4.271 起由 `.github/workflows/ci.yml` 的 `elfdiff` job 调用。
（本文件运行需要 `build/qlmc.exe` + wine —— qlmc 本身只有 PE 产物。）

## 已知红（`--allow-known-red`，CI 用）

有**两条已登记的能力缺口**，在缺口修好前会稳定 FAIL。CI 用
`--allow-known-red` 把它们记为 KNOWN-RED、不计失败；**但如果哪天它们通过了，
会记 `[FIXED]` 并 FAIL** —— 棘轮：豁免清单必须跟着现实走，不能变成黑洞
（与本仓 `check_cases.py` 的 HELPER_OK、`qlmc_coverage.py` 的
PLATFORM_SPECIFIC 同一条纪律）。

不用 `--allow-known-red` 时（本地手动跑）这两条仍然是 FAIL，提醒"现状是有红的"。

## CASES 来源（v4.271 修）

用例表从 `tests/qlmc_test.py` 的 **`CASES = [...]` 块**里抓，不再对整份文件
正则。旧实现扫全文，于是
  * `"fs_mkdir_extra": '... print(fs_mkdir("a", "b")) ...'` 这种**字符串字面量
    里**的二元组、
  * `for j in ("1", "4")` 这种普通代码
都会被当成用例 —— 实测凭空多出 `a` / `1` 两个幽灵 SKIP。同时块内**不是**
二元组写法的行会打 WARN（那类用例会被静默漏掉）。

用法：
  python tests/elf_diff.py                      # 全部（已知红仍计失败）
  python tests/elf_diff.py --allow-known-red    # CI 口径：已知红不计失败
  python tests/elf_diff.py s6_vec s21_f64       # 指定用例
  python tests/elf_diff.py --list
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
QLMC = os.path.join(ROOT, "build", "qlmc.exe")
BUILD = os.path.join(ROOT, "build")

# 已知红：用例名 → (原因, 登记章节)。**只放"已登记、有明确修复归属"的缺口**，
# 不许把普通回归塞进来充数。
KNOWN_RED = {
    "s22_f64print": (
        "qlmc ELF 后端没有运行时 strtod：有效数字 >16 位 / 次正规 / 溢出档的 "
        "f64 字面量编译期算不出 IEEE 位模式，而 ELF 侧没有 strtod 可兜底"
        "（stage-0 native 有运行时解析）。属**既有能力缺口**，见 docs/07-gaps §4.6b。",
        "07-gaps §4.6b",
    ),
    "sendtimeout": (
        "qlmc 的 `--target elf` 没有网络能力：`t167_sendtimeout.qma` 里的 "
        "`tcp_send_n_to` 会撞 IAT 发射期门禁、**编译期拒绝**（与 `tcp_connect_fail` 同因）；"
        "stage-0 native 有 POSIX 分支所以编得过 → 记「能力分叉」。"
        "v4.294 把该夹具注册进 `CASES` 后才被 `elf_diff` 看见（它按 `CASES` 取用例），"
        "属**既有能力缺口**，不是新回归。",
        "07-gaps §7.61（ELF 网络能力缺口）",
    ),
    "tcp_connect_fail": (
        "qlmc 的 `--target elf` 没有网络能力：`tcp_connect` 会撞 v4.236 的 IAT "
        "发射期门禁、**编译期拒绝**（槽 19 = WSAStartup）；stage-0 native 有 POSIX "
        "分支所以编得过 → 记「能力分叉」。属**既有能力缺口**（第三阶段才做 ELF 网络），"
        "v4.262 的 s83 夹具头注释已登记。",
        "07-gaps §7.61（ELF 网络能力缺口）",
    ),
}


def _qlmc_argv():
    if os.name == "nt":
        return [QLMC]
    import shutil
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine 才能跑 qlmc 的 PE 产物")
    return [wine, QLMC]


CASES_BLOCK = re.compile(r"^CASES = \[(.*?)^\]", re.S | re.M)
CASE_ENTRY = re.compile(r'\("([^"]+)",\s*"([^"]+)"\)')


def cases():
    """从 `CASES = [...]` 块里抽 (名字, 相对路径)。

    返回 (list, warnings)。warnings 里是"块内像用例、但不是二元组写法"的行 ——
    那类条目会被静默漏掉，所以显式提示。
    """
    with open(os.path.join(ROOT, "tests", "qlmc_test.py"), encoding="utf-8") as f:
        src = f.read()
    m = CASES_BLOCK.search(src)
    if not m:
        raise SystemExit("FAIL：在 tests/qlmc_test.py 里找不到 `CASES = [` 块")
    block = m.group(1)
    entries = CASE_ENTRY.findall(block)
    # 自检：块内以 `("` 开头的行都应被上面正则吃掉；没吃掉的打 WARN。
    warnings = []
    for line in block.split("\n"):
        s = line.strip()
        if s.startswith('("') and CASE_ENTRY.search(s) is None:
            warnings.append(s[:80])
    return entries, warnings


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
    ap = argparse.ArgumentParser(description="ELF 差分：stage-0 native vs qlmc elf")
    ap.add_argument("names", nargs="*", help="只跑指定用例（省略 = 全部）")
    ap.add_argument("--allow-known-red", action="store_true",
                    help="把 KNOWN_RED 里的能力缺口记为已知红、不计失败（CI 用）")
    ap.add_argument("--list", action="store_true", help="列出用例表后退出")
    a = ap.parse_args()

    all_cases, warns = cases()
    for w in warns:
        print(f"[WARN] CASES 块内有像用例但没被解析的行：{w}")
    if a.list:
        for n, r in all_cases:
            tag = "  (KNOWN-RED)" if n in KNOWN_RED else ""
            print(n, r, tag)
        return 0
    want = set(a.names)
    selected = [(n, r) for n, r in all_cases if not want or n in want]
    if not selected:
        print("FAIL：没有选到任何用例")
        return 1

    npass = nskip = nfail = nknown = 0
    fails = []
    fixed = []
    for name, rel in selected:
        st, msg = one(name, rel)
        if st == "PASS":
            if a.allow_known_red and name in KNOWN_RED:
                # 棘轮：已知红通过了 → 清单过期，必须有人删掉它
                fixed.append(name)
                print(f"[FIXED] {name}: 已知红已经通过了 —— 请从 KNOWN_RED 删除"
                      f"（否则这份清单会烂成黑洞）")
                nfail += 1
                fails.append(name)
            else:
                npass += 1
                print(f"[PASS] {msg}")
        elif st == "SKIP":
            nskip += 1
            print(f"[SKIP] {msg}")
        else:
            if a.allow_known_red and name in KNOWN_RED:
                why, sec = KNOWN_RED[name]
                nknown += 1
                print(f"[KNOWN-RED] {name}: {why}（登记：{sec}）")
                print(f"            {msg.splitlines()[0]}")
            else:
                nfail += 1
                fails.append(name)
                print(f"[FAIL] {msg}")
                if name in KNOWN_RED:
                    print(f"        提示：这是已知红（{KNOWN_RED[name][1]}），"
                          f"CI 用 --allow-known-red 跑；本地手动跑仍记为失败。")

    print("-" * 52)
    print(f"PASS={npass} SKIP={nskip} KNOWN-RED={nknown} FAIL={nfail}"
          f"（用例 {len(selected)}/{len(all_cases)}）")
    if fixed:
        print("已知红已消失（请更新 KNOWN_RED）：" + " ".join(fixed))
    if fails:
        print("FAIL 用例：" + " ".join(fails))
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
