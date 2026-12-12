#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cases_cover.py —— `tests/` 根目录「可差分」夹具 vs 差分门禁的覆盖缺口（v4.284）

## 为什么存在

`tests/qlmc_test.py` 的 `CASES` 只登记 `tests/selfhost/s*.qma`；`elf_diff.py`
的用例表也从 `CASES` 抓。于是 `tests/` 根目录那 **228 个** `.qma`（t1..t2xx）
**从来没有和 qlmc 对拍过** —— 这是 v4.279（`\\r` 转义）/v4.280（`OP_CSUBNS`）
/v4.279 的 `t129_ds` 三条真分叉能藏十几个版本的结构性原因：
"夹具存在，但没进任何差分门禁"。

228 个全塞进 `CASES` 不可行（多数用 qlmc 不支持的 S2/S3 特性，塞进去只是
一堆 SKIP）。本工具不注册，只**算清缺口**：

## 判据（逐文件三层，全部通过才算「可差分」）

1. **两侧都能编**：stage-0（`--target win`）与 qlmc 各编一次；
2. **输出确定性**：同一侧产物**跑两次**，stdout 逐字节相同且 rc 相同
   （两侧都要满足 —— 打计时/随机数的夹具会被这一步筛掉）；
3. **跨编译器可比**：两侧都能跑出结果（超时/无法执行的不算）。

可差分集合再与**差分门禁引用**比对，得到「未覆盖的可差分文件清单」。
注意：**跨编译器不一致（cross-diff）是另一码事** —— 那是真分叉，
归 `diff_sweep.py` 修；本工具单列出来（⚠），不计入"缺口"的失败语义。

## 用法

```bash
# 只报告（不 FAIL），列出未覆盖清单
python3 tools/dev/cases_cover.py

# 收窄：只算名字含某子串的
python3 tools/dev/cases_cover.py --only t44 --only t46

# 让 CI 卡上限（缺口 > N 个就退 1，防止清单无限增长）
python3 tools/dev/cases_cover.py --max-gap 200

# 用一份快照编译器（别人可能随时重建 build/qlmc.exe）
python3 tools/dev/cases_cover.py --qlmc build/impl/qlmc_head.exe -j 4

# 只列文件、不跑
python3 tools/dev/cases_cover.py --list
```

退出码：0 = 报告完成（默认永远不 FAIL）；`--max-gap N` 时缺口 > N 退 1；
工具自身无法开工（缺 qlmc / 缺 wine）退 2。

## 与 diff_sweep.py 的分工

| 工具 | 回答的问题 |
|---|---|
| `diff_sweep.py --dir tests` | 这 228 个里**哪些真的分叉了**（四格逐字节对拍） |
| `cases_cover.py` | 这 228 个里**哪些已经可差分、但没进门禁**（覆盖缺口） |

`bench/` 不适用本工具：bench 夹具打的是计时数字，stdout 天然不确定；
要扫 `bench/` 必须走 `bench/speed/run.py` 的**校验和**机制
（`QLMC=... python3 bench/speed/run.py --langs quelmara c --only <id>`），
不要用 stdout 差分。
"""

import argparse
import concurrent.futures
import glob
import os
import re
import shutil
import subprocess
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TESTS = os.path.join(ROOT, "tests")
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
WORK = os.path.join(ROOT, "build", "harness", "cover")

# 「已覆盖」的判据：只认 `tests/qlmc_test.py` 的 `CASES` —— 那是唯一把
# stage-0 与 qlmc **放在一起逐字节对拍**的用例表（`elf_diff.py` 也从它抓）。
#
# **不能**把 `run_win_tests.py` 里的引用算覆盖：它的 `case_selfcheck_to`
# 是**只跑 stage-0** 的自检（对 qlmc 是盲区，与 `check_cases.py` 的 WARN 档
# 同一条纪律）。本工具算的是"对 qlmc 的差分覆盖"，宁严勿宽。

_print_lock = threading.Lock()


def _rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def _exe_runner(exe):
    """Linux 上跑 PE 必须显式走 wine（binfmt 的 MZ handler 会重复 argv[0]）。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def _run(argv, timeout):
    """跑一次；返回 (rc, stdout, timed_out)。超时单独标记（不冒充红）。"""
    try:
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=timeout,
                           env=dict(os.environ, WINEDEBUG="-all"))
        return p.returncode, p.stdout, False
    except subprocess.TimeoutExpired:
        return None, b"", True
    except OSError:
        return None, b"", False


def _compile_stage0(src, out):
    env = dict(os.environ, QLM_NO_CACHE="1")
    try:
        p = subprocess.run([sys.executable, CLI, "build", _rel(src),
                            "--target", "win", "-o", _rel(out)],
                           cwd=ROOT, capture_output=True, timeout=300, env=env)
        return p.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _compile_qlmc(qlmc, src, out):
    runner = _exe_runner(qlmc)
    if runner is None:
        return False
    try:
        p = subprocess.run(runner + ["build", _rel(src), "-o", _rel(out)],
                           cwd=ROOT, capture_output=True, timeout=300)
        return p.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _side_runs(exe, timeout, retry=1):
    """同一产物跑两次判确定性：返回 (status, (rc, stdout) 或 None)。

    status ∈ {"ok", "timeout", "nondet", "unrunnable"}。
    第一次就超时 → 直接判 timeout（不再浪费第二次）。超时会**重试**：
    本机多 wine 并发时偶发假超时（diff_sweep 的 `--retry` 同因），
    真的挂死会两次都超时 —— 重试只滤调度噪声。
    """
    runner = _exe_runner(exe)
    if runner is None:
        return "unrunnable", None
    tries = 0
    while True:
        rc1, out1, to1 = _run(runner, timeout)
        if not to1:
            break
        tries += 1
        if tries > retry:
            return "timeout", None
    if rc1 is None:
        return "unrunnable", None
    tries = 0
    while True:
        rc2, out2, to2 = _run(runner, timeout)
        if not to2:
            break
        tries += 1
        if tries > retry:
            return "timeout", None
    if rc1 != rc2 or out1 != out2:
        return "nondet", None
    return "ok", (rc1, out1)


def _covered_paths():
    """`tests/qlmc_test.py` 的 `CASES` 里登记的夹具（绝对路径集合）。

    只认 CASES：那是把 stage-0 与 qlmc 放在一起逐字节对拍的唯一用例表。
    只被 stage-0 门禁（run_win_tests 的 `case_selfcheck_to`、run_native_tests.sh
    等）引用 **不算** 差分覆盖 —— 对 qlmc 是盲区。
    """
    covered = set()
    p = os.path.join(ROOT, "tests", "qlmc_test.py")
    if not os.path.isfile(p):
        return covered
    text = open(p, encoding="utf-8", errors="replace").read()
    m = re.search(r"^CASES\s*=\s*\[(.*?)^\]", text, re.S | re.M)
    body = m.group(1) if m else text
    for name, rel in re.findall(r'\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)', body):
        if rel.endswith(".qma"):
            covered.add(os.path.abspath(os.path.join(ROOT, rel)))
    return covered


def _judge_one(qlmc, src, idx, timeout, retry=1):
    """判一个顶层夹具。返回 (分类, 详情 dict)。"""
    name = os.path.splitext(os.path.basename(src))[0]
    os.makedirs(WORK, exist_ok=True)
    s0_exe = os.path.join(WORK, f"{name}_s0.exe")
    q_exe = os.path.join(WORK, f"{name}_q.exe")
    for p in (s0_exe, q_exe):
        try:
            os.unlink(p)
        except OSError:
            pass

    s0_ok = _compile_stage0(src, s0_exe)
    q_ok = _compile_qlmc(qlmc, src, q_exe)
    if not s0_ok or not q_ok:
        return "subset", {"s0": s0_ok, "q": q_ok}
    for p in (s0_exe, q_exe):
        try:
            os.chmod(p, 0o755)
        except OSError:
            pass

    st_s0, res_s0 = _side_runs(s0_exe, timeout, retry)
    st_q, res_q = _side_runs(q_exe, timeout, retry)
    if st_s0 in ("timeout", "unrunnable") or st_q in ("timeout", "unrunnable"):
        return "timeout", {"s0": st_s0, "q": st_q}
    if st_s0 != "ok" or st_q != "ok":
        return "nondet", {"s0": st_s0, "q": st_q}
    if res_s0 != res_q:
        return "cross_diff", {"s0": res_s0, "q": res_q}
    return "differential", {"rc": res_s0[0], "n": len(res_s0[1])}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="tests/ 顶层「可差分」夹具 vs 差分门禁的覆盖缺口",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="退出码：0 报告完成 ｜ 1 缺口超过 --max-gap ｜ 2 工具无法开工")
    ap.add_argument("--dir", default="tests", help="夹具目录（默认 tests，只扫顶层 *.qma）")
    ap.add_argument("--only", action="append", default=[], metavar="子串",
                    help="只算名字含该子串的，可重复")
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="qlmc 产物（默认 build/qlmc.exe）")
    ap.add_argument("--jobs", "-j", type=int, default=4, help="并发文件数（默认 4）")
    ap.add_argument("--timeout", type=float, default=5.0, help="每个运行的超时秒数（默认 5）")
    ap.add_argument("--retry", type=int, default=1,
                    help="运行超时后额外重试次数（默认 1；0=不重试。只对超时生效）")
    ap.add_argument("--max-gap", type=int, default=None,
                    help="未覆盖缺口超过该数就退 1（默认不判，只报告）")
    ap.add_argument("--list", action="store_true", help="只列出将要判定的文件")
    ap.add_argument("--quiet", "-q", action="store_true", help="只打印汇总与未覆盖清单")
    args = ap.parse_args(argv)

    d = args.dir if os.path.isabs(args.dir) else os.path.join(ROOT, args.dir)
    files = sorted(os.path.abspath(p) for p in glob.glob(os.path.join(d, "*.qma")))
    subs = [s for s in (args.only or []) if s]
    if subs:
        files = [p for p in files if any(s in _rel(p) for s in subs)]
    if args.list:
        for p in files:
            print(_rel(p))
        return 0
    if not files:
        print("cases_cover: 没有匹配到 .qma —— 检查 --dir / --only", file=sys.stderr)
        return 2

    qlmc = args.qlmc if os.path.isabs(args.qlmc) else os.path.join(ROOT, args.qlmc)
    qlmc = os.path.abspath(qlmc)
    if not os.path.isfile(qlmc):
        print(f"cases_cover: 找不到 qlmc 产物 {_rel(qlmc)}", file=sys.stderr)
        return 2
    if os.name != "nt" and shutil.which("wine") is None:
        print("cases_cover: Linux 上跑 PE 必须走 wine，但 PATH 里没有 wine", file=sys.stderr)
        return 2
    if not os.path.isfile(CLI):
        print(f"cases_cover: 找不到 stage-0 入口 {_rel(CLI)}", file=sys.stderr)
        return 2

    if not args.quiet:
        print(f"== tests/ 顶层可差分覆盖（{len(files)} 个文件，qlmc={_rel(qlmc)}）==")
    results = {}
    done = [0]

    def work(i_src):
        i, src = i_src
        cat, info = _judge_one(qlmc, src, i, args.timeout, args.retry)
        with _print_lock:
            done[0] += 1
            if not args.quiet:
                mark = {"differential": "可差分", "cross_diff": "跨编译器不一致",
                        "subset": "子集边界", "timeout": "超时/常驻",
                        "nondet": "输出不确定"}[cat]
                print(f"  [{done[0]:3d}/{len(files)}] {_rel(src):40s} {mark}")
        return src, cat, info

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        for src, cat, info in ex.map(work, list(enumerate(files))):
            results[src] = (cat, info)
    by = {}
    for src, (cat, info) in results.items():
        by.setdefault(cat, []).append(src)

    # 「可差分」= 跨编译器也一致的那批（可注册进 CASES 的候选）。
    # 跨编译器不一致的是**真分叉候选**，单列 ⚠ —— 先修好才谈覆盖。
    differential = sorted(by.get("differential", []))
    cross_diff = sorted(by.get("cross_diff", []))
    covered = _covered_paths()
    uncovered = [p for p in differential if p not in covered]

    print()
    print("== 汇总 ==")
    print(f"  文件总数（{_rel(os.path.join(d, '*.qma'))}）: {len(files)}")
    for cat, label in (("differential", "可差分（两侧可编 + 输出确定 + 跨编译器一致）"),
                       ("cross_diff", "⚠ 跨编译器不一致（真分叉候选，先用 diff_sweep 定位）"),
                       ("subset", "子集边界（至少一侧编不过）"),
                       ("timeout", "超时/常驻（需要服务器/交互）"),
                       ("nondet", "输出不确定（计时/随机等）")):
        print(f"  {label}: {len(by.get(cat, []))}")
    print(f"  已登记进差分门禁: {len(differential) - len(uncovered)} / {len(differential)}")
    print(f"  **未覆盖的可差分文件: {len(uncovered)} 条**")
    if uncovered:
        for p in uncovered:
            print(f"    {_rel(p)}")
    if cross_diff:
        print(f"  ⚠ 跨编译器不一致 {len(cross_diff)} 条（应先用 diff_sweep 定位）:")
        for p in cross_diff:
            print(f"    {_rel(p)}")

    if args.max_gap is not None and len(uncovered) > args.max_gap:
        print(f"\nFAIL：未覆盖缺口 {len(uncovered)} > --max-gap {args.max_gap}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
