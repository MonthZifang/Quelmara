#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""elf_diff.py — 快速 ELF 差分：stage-0 `--target native` vs qlmc `--target elf`

目的：统一核心（第一阶段）要求两侧语义一致。PE 侧已有 qlmc_test.py 做逐字节
差分，但那条链路每例都要过 wine（约 9 s 一例），批量扫描太慢。ELF 侧两个
编译器都能产出**可直接 execve** 的静态可执行文件，跑起来是毫秒级，所以这里
用 ELF 做"语义探针"。

判据：stage-0 native 与 qlmc elf 两侧可执行文件的 stdout + 退出码**逐字节相同**；
stdout 里的 ISO 墙钟时间戳**归一化后**再比（v5.46，见下 §"v5.46"）。

**比的不是产物文件的字节**。这里 `outa`/`outb` 是 `run_exe()` 跑出来的
`r.stdout`（运行期输出）；两侧目标本就不同（native / elf），产物 ELF/PE
字节永远不相等，从来不在判据里。所以"输出"与"产物"要分清：能归一化的
只有前者。

无法比较的情形（记 SKIP，不算失败）：
  * 两侧都编不出 —— 多半是夹具用了 @ffi / spawn / thread（ELF 侧结构不支持，
    编译期即拒）。
  * 一侧编得过、另一侧编不过 —— 这记 **FAIL**（那是真的能力分叉）。

## v4.271：接进 CI

本文件从 v3.x 起就存在，但**零调用点**（v4.260 侦察结论）：全仓没有任何
yml/sh/py 调用它，于是 **ELF 侧运行时差分在 CI 里一直缺席**，而 PE 侧有
qlmc_test.py。v4.271 起由 `.github/workflows/ci.yml` 的 `elfdiff` job 调用。
（本文件运行需要 `build/qlmc.exe` + wine —— qlmc 本身只有 PE 产物。）

## v5.46：stdout 时间戳归一化（BACKLOG B009 的第三个消费点）

B009 的时间戳归一化（`tests/qlm_stdout_norm.py`，v5.28）只接在
`tools/dev/diff_sweep.py` 和 `tests/qlmc_test.py` 的 stdout 判据里，
**本文件的 `judge_run` 漏了** —— 于是任何"输出带墙钟"的夹具在这里
**必然随机红**：两侧各跑一次，时间戳差几十毫秒，`outa == outb` 永远假。

实际受害案例：`tests/t62_pool_log.qma`（`log_kv`/`log_info` 打 ISO 时间戳）
在 diff_sweep 四格全 OK，但 `elf_diff` 逐字节判红，bl7 因此拒绝把它登记
进 CASES（见 `tests/qlmc_test.py` 的 B-diff 段注释）。

修法就是复用同一份表：`compare_stdout(outa, outb)` 得
`same` / `ts_same` / `diff`，`ts_same` 记 PASS 并在消息里标"仅 ISO
时间戳不同"。**不新写归一化**（v4.279 的教训：两份归一化表必然分叉）。
数字、正文、顺序仍逐字节比 —— `print(1)` vs `print(2)` 必须判红，
自测里钉了这条。

## 已知红（`--allow-known-red`，CI 用）

v4.322 之前有两条**网络**能力缺口（`sendtimeout` / `tcp_connect_fail`）：
qlmc 的 `--target elf` 没有网络能力、撞 IAT 发射期门禁。**v4.323 补完
ELF 的 TCP 裸 syscall 后两条都已转绿**（实测 `PASS=2`），条目按棘轮删掉。
**ELF-strtod 分支：最后一条 `s22_f64print` 也转绿了**（ELF/x86-64 补了手写的
`__fparse`，见 `_gen_fparse_elf` 与 docs/reports/ELF-STRTOD-REPORT.md），条目按棘轮删掉：
**本表现在是空的**，`--allow-known-red` 仍保留 —— 它不再是"网开一面"，而是
"**不许再新增豁免**"的断言（往表里塞东西时 CI 不会替你放行）。

CI 用 `--allow-known-red` 把表里的用例记为 KNOWN-RED、不计失败；**但如果
哪天它们通过了，会记 `[FIXED]` 并 FAIL** —— 棘轮：豁免清单必须跟着现实走，
不能变成黑洞（与本仓 `check_cases.py` 的 HELPER_OK、`qlmc_coverage.py` 的
PLATFORM_SPECIFIC 同一条纪律）。

## CASES 来源（v4.271 修）

用例表从 `tests/qlmc_test.py` 的 **`CASES = [...]` 块**里抓，不再对整份文件
正则。旧实现扫全文，于是
  * `"fs_mkdir_extra": '... print(fs_mkdir("a", "b")) ...'` 这种**字符串字面量
    里**的二元组、
  * `for j in ("1", "4")` 这种普通代码
都会被当成用例 —— 实测凭空多出 `a` / `1` 两个幽灵 SKIP。同时块内**不是**
`(名字, 路径[, qlmc 期望输出])` 写法的行会打 WARN（那类用例会被静默漏掉）。
v4.325 起的第三项只给 qlmc-only 夹具用；ELF 差分仍只取前两项，两条都编不出
ELF 的（`@ffi`）自然记 SKIP。

用法：
  python tests/elf_diff.py                      # 全部（已知红仍计失败）
  python tests/elf_diff.py --allow-known-red    # CI 口径：已知红不计失败
  python tests/elf_diff.py s6_vec s21_f64       # 指定用例
  python tests/elf_diff.py --list
  python tests/elf_diff.py --self-test          # 伪造五类差分，验证判定会红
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

# v5.46：复用 diff_sweep / qlmc_test 用的**同一份**归一化表，不另写。
# 只抹"带日期的 ISO 墙钟时刻"，路径/十进制数/空白一律不动；边界见
# `tests/qlm_stdout_norm.py` 头。注意这里归一化的是**运行期 stdout**，
# 不是产物字节 —— 产物 ELF/PE 的字节不在任何判据里。
sys.path.insert(0, os.path.join(ROOT, "tests"))
from qlm_stdout_norm import compare_stdout  # noqa: E402
# 统一有界子进程执行器（超时 → 整组 SIGKILL + 有界收尾；见 tests/sp_run.py）。
import sp_run  # noqa: E402

#: v5.67（DEFECTS-ROUND3 D3）：`run_exe()` 遇到超时返回的哨兵 rc。
#: 取 1000+，与任何真实进程退出码 / sp_run 的 TIMEOUT_RC(124) 都不撞，
#: 下游 `run_case` 据此把它归成 TIMEOUT（红），而不是当成 stdout 分叉。
TIMEOUT_RC_SENTINEL = 1000

# 已知红：用例名 → (原因, 登记章节)。**只放"已登记、有明确修复归属"的缺口**，
# 不许把普通回归塞进来充数。
#
# 棘轮历史（**只减不增**）：
#   * v4.323：`sendtimeout` / `tcp_connect_fail` 删除 —— ELF 的 TCP 裸 syscall
#     补齐后两条都 PASS；`tcp_connect_fail` 的判据现在是三格同 rc=1 + 同一条
#     stderr 消息。
#   * ELF-strtod 分支：`s22_f64print` 删除 —— ELF/x86-64 的运行时 `__fparse` 落地
#     （`_gen_fparse_elf`，x87 80 位扩展精度），与 stage-0 native 逐字节一致。
KNOWN_RED = {}


def _qlmc_argv():
    if os.name == "nt":
        return [QLMC]
    import shutil
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine 才能跑 qlmc 的 PE 产物")
    return [wine, QLMC]


CASES_BLOCK = re.compile(r"^CASES = \[(.*?)^\]", re.S | re.M)
# v4.325：CASES 允许三元组，第三项是 qlmc-only 期望 stdout（bytes）。
# ELF 差分只取前两项；这类夹具两侧都编不出 ELF（@ffi），自然走 SKIP。
CASE_ENTRY = re.compile(r'\("([^"]+)",\s*"([^"]+)"(?:,\s*b"[^"]*")?\)')


def cases():
    """从 `CASES = [...]` 块里抽 (名字, 相对路径)。

    返回 (list, warnings)。warnings 里是"块内像用例、但不是
    `(名字, 路径[, qlmc 期望输出])` 写法"的行 ——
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
    r = sp_run.run(argv + ["build", src, "--target", target, "-o", out],
                   cwd=ROOT, capture_output=True, text=True, timeout=600, env=env)
    return r.returncode, (r.stdout or "")[-400:] + (r.stderr or "")[-400:]


def run_exe(path):
    """跑 ELF 产物，返回 `(rc, stdout)`。

    v5.67（DEFECTS-ROUND3 D3）：超时**必须**是 `rc=124` 之外的可判别状态，
    否则"这次没跑完"会被下游的 stdout 差分当成**真分叉**（空 stdout ≠ 参考
    输出 → DIFF），把一个调度问题报成语义缺陷。这里把 `timed_out` 折进
    返回码的**哨兵值** `TIMEOUT_RC_SENTINEL`，宿主沿用既有 rc 判据即可看见，
    同时 `DIFF` 的语义不被污染（`run_case` 会把它归到 TIMEOUT 而不是 DIFF）。
    """
    os.chmod(path, 0o755)
    r = sp_run.run([path], capture_output=True, timeout=120)
    if getattr(r, "timed_out", False):
        return TIMEOUT_RC_SENTINEL, r.stdout
    return r.returncode, r.stdout


def judge_build(name, ok0, ok1, msg0, msg1):
    """编译期判据（纯函数；`--self-test` 直接喂伪造结果）。

    返回 (state, msg)；state 为 None 表示"两侧都编出，进入运行期比较"。
    """
    if not ok0 and not ok1:
        # 两侧都编不过：可能是 @ffi/spawn 结构不支持，记 SKIP（无分叉可测）
        return "SKIP", (f"{name}: 两侧都编不出 ELF"
                        f"（{msg0.strip()[:120] or msg1.strip()[:120]}）")
    if ok0 != ok1:
        which = "stage-0 编不出" if not ok0 else "qlmc 编不出"
        msg = (msg0 if not ok0 else msg1).strip()[:200]
        return "FAIL", f"{name}: 能力分叉（{which}）\n      {msg}"
    return None, None


def judge_run(name, rca, outa, rcb, outb):
    """运行期判据（纯函数）：rc 相同 + stdout **归一化后**逐字节相同。

    比的是产物**跑出来的 stdout**（`run_exe` 的 `r.stdout`），不是产物文件
    的字节：两侧目标分别是 native / elf，文件字节本来就不可能相等，也从来
    不在判据里。所以 B009 的时间戳归一化适用于这一处。

    `ts_same`（只差 ISO 墙钟）记 PASS 并在消息里标明；其余任何字节差异
    （正文、数字、顺序、长度）仍是 FAIL —— 归一化只收时间戳这一个字段。
    """
    if rca == rcb:
        out_cmp = compare_stdout(outa, outb)
        if out_cmp == "same":
            return "PASS", f"{name}: 逐字节一致（{len(outa)} 字节, rc={rca}）"
        if out_cmp == "ts_same":
            return "PASS", (f"{name}: stdout 仅 ISO 时间戳不同（归一化后一致，"
                            f"{len(outa)}/{len(outb)} 字节, rc={rca}）")
    return "FAIL", (f"{name}: 输出不同 rc {rca} vs {rcb}\n"
                    f"      stage0={outa[:200]!r}\n      qlmc  ={outb[:200]!r}")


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
    st, msg = judge_build(name, ok0, ok1, msg0, msg1)
    if st is not None:
        return st, msg
    # 两侧都编出：跑，逐字节比
    try:
        rca, outa = run_exe(o0)
    except Exception as ex:
        return "FAIL", f"{name}: stage-0 产物跑挂 {ex}"
    try:
        rcb, outb = run_exe(o1)
    except Exception as ex:
        return "FAIL", f"{name}: qlmc 产物跑挂 {ex}"
    # v5.67（D3）：超时**不能**被当成 stdout 分叉。`run_exe` 用哨兵 rc 报超时，
    # 这里先拦下来判 TIMEOUT（红），再交给 judge_run 做真正的语义差分 ——
    # 否则一次调度超时（空 stdout）会被记成"两侧输出不同"，把排查方向带偏。
    if rca == TIMEOUT_RC_SENTINEL or rcb == TIMEOUT_RC_SENTINEL:
        who = "stage-0" if rca == TIMEOUT_RC_SENTINEL else "qlmc"
        return "TIMEOUT", (f"{name}: {who} 产物运行超时（120 s 预算内没有退出）"
                           f" —— 判红；不是 stdout 分叉")
    return judge_run(name, rca, outa, rcb, outb)


def self_test():
    """门禁自己也要被门禁：伪造五类差分结果，验证判定真的会红。

    为什么不能只跑真夹具：真夹具全绿只证明"当前两侧一致"，不能证明
    "不一致会被判红"。这道门禁的值全在 FAIL 分支 —— 判据写反/写空时，
    全表和"真的没有分叉"看起来一模一样。
    """
    print("=== elf_diff 自测（伪造差分结果）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    # 运行期：一致 → PASS；stdout 或 rc 任一不同 → FAIL（两个方向都验）
    st, _m = judge_run("a", 0, b"x\n", 0, b"x\n")
    expect("stdout+rc 相同 → PASS", st == "PASS", st)
    st, msg = judge_run("a", 0, b"x\n", 0, b"y\n")
    expect("stdout 不同 → FAIL", st == "FAIL" and "输出不同" in msg, msg)
    st, msg = judge_run("a", 0, b"x\n", 1, b"x\n")
    expect("rc 不同 → FAIL", st == "FAIL", msg)
    # v5.46：时间戳归一化只抹 ISO 墙钟 —— 该绿的绿、该红的红（两个方向都验）
    ts1 = b"[INFO] 2026-12-13T22:19:41.617+00:00 out-line\n"
    ts2 = b"[INFO] 2026-12-13T22:19:41.813+00:00 out-line\n"
    st, msg = judge_run("a", 0, ts1, 0, ts2)
    expect("仅 ISO 时间戳不同 → PASS（ts_same）",
           st == "PASS" and "时间戳" in msg, msg)
    st, msg = judge_run("a", 0, b"1\n", 0, b"2\n")
    expect("普通数字不同**不得**被抹 → FAIL", st == "FAIL", msg)
    st, msg = judge_run("a", 0, ts1, 0, ts2.replace(b"out-line", b"err-line"))
    expect("时间戳之外正文不同 → FAIL", st == "FAIL", msg)
    st, msg = judge_run("a", 0, ts1, 1, ts2)
    expect("仅时间戳不同但 rc 不同 → FAIL", st == "FAIL", msg)
    # 编译期：一侧编出一侧编不出 → FAIL；两侧都编不出 → SKIP；都编出 → 无判定
    st, msg = judge_build("a", True, False, "", "qlmc: 未定义函数 x")
    expect("能力分叉（qlmc 编不出）→ FAIL",
           st == "FAIL" and "能力分叉" in msg, msg)
    st, _m = judge_build("a", False, True, "stage0: 错", "")
    expect("反向能力分叉 → FAIL", st == "FAIL", st)
    st, _m = judge_build("a", False, False, "e0", "e1")
    expect("两侧都编不出 → SKIP", st == "SKIP", st)
    st, _m = judge_build("a", True, True, "", "")
    expect("两侧都编出 → 交运行期判据", st is None, st)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser(description="ELF 差分：stage-0 native vs qlmc elf")
    ap.add_argument("names", nargs="*", help="只跑指定用例（省略 = 全部）")
    ap.add_argument("--allow-known-red", action="store_true",
                    help="把 KNOWN_RED 里的能力缺口记为已知红、不计失败（CI 用）")
    ap.add_argument("--list", action="store_true", help="列出用例表后退出")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造五类差分结果，验证判定规则本身会红")
    a = ap.parse_args()

    if a.self_test:
        return self_test()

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
