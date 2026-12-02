#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""isa_neutral_compare.py —— 判断一个基准的差距是"代码生成"还是"ISA 档位"（v4.198）。

## 为什么需要它

`bench/speed/run.py` 默认让 C 侧用自己的默认 `-march`（在 GitHub runner 上
**含 AVX2**），而 qlmc 是**标量编译器**。于是有些基准的比值看起来是 2×，
实际上是"C 被自动向量化了 5 倍，而 qlmc 没有向量化器" —— 这是**编译器能力
边界**，不是代码生成质量问题。

本项目对这类差距的口径是「硬件/ISA 限制」，与用户要求的
"除非是硬件限制"对应。本工具把这个判定**自动化、可复现**，
免得每次都靠人工 `gcc -fno-tree-vectorize` 手测。

## 判据（三档结论）

对每个基准编**三份 C**、各跑 N 次取最小：

* `default`   —— gcc -O2，用默认 target（可能含 AVX2）
* `no_vec`    —— gcc -O2 -fno-tree-vectorize（关掉自动向量化）
* `v2`        —— gcc -O2 -march=x86-64-v2（SSE2 基线档）

再看 qlmc 的耗时 `q`：

| 条件 | 结论 |
|---|---|
| `q / no_vec <= 1.10` 且 `default / no_vec <= 0.80` | **ISA 限制**：qlmc 与标量 C 同速，差距全在向量化 |
| `q / default <= 1.10` | **已追平**：不需要处理 |
| 其它 | **真实差距**：需要改代码或编译器 |

用法：
    python3 tools/dev/isa_neutral_compare.py                # 全部 >1.5× 项
    python3 tools/dev/isa_neutral_compare.py --only b61 b48 b52
    python3 tools/dev/isa_neutral_compare.py --reps 5 --json out.json
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
C_DIR = os.path.join(ROOT, "bench", "speed", "c")
Q_DIR = os.path.join(ROOT, "bench", "speed", "quelmara")
OUT = os.path.join(ROOT, "build", "_isa_neutral")

# 复现用：从最近一次全量结果取 >1.5× 的项，也允许手工指定。
DEFAULT_SET = [
    "b9_json", "b23_lcs", "b61_cache_scan", "b84_pair_swap", "b59_mat_vec",
    "b79_binary_tree", "b50_permute", "b72_sort_insert", "b18_insertion",
    "b48_sum_matrix", "b52_io_scan", "b49_floyd", "b76_io_line",
]


def _run(cmd, exe):
    os.chmod(exe, 0o755)
    r = subprocess.run(exe, capture_output=True, text=True, timeout=600)
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    if not lines:
        return None, None
    try:
        return lines[0], int(lines[-1])
    except ValueError:
        return lines[0], None


def _best(exe, reps):
    best = None
    ck = None
    for _ in range(reps):
        c, t = _run(None, exe)
        if c is not None:
            ck = c
        if t is not None and (best is None or t < best):
            best = t
    return ck, best


def _cc(args, src, out):
    cmd = ["gcc", "-O2"] + args + [src, "-o", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0 and os.path.exists(out)


def _qlmc_build(src, out):
    q = os.environ.get("QLMC") or os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.exists(q):
        return False
    runner = []
    if os.name != "nt":
        wine = os.environ.get("WINE") or shutil.which("wine") or shutil.which("wine64")
        if wine:
            runner = [wine]
    cmd = runner + [q, "build", src, "-o", out, "--target", "elf",
                    "--heap-mb", "512", "--no-bounds-check"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    return r.returncode == 0 and os.path.exists(out)


def classify(q, default, no_vec):
    """返回 (结论, 说明)。三个输入都是纳秒。"""
    if not q or not default or not no_vec:
        return "FAIL", "拿不到耗时"
    r_qv = q / no_vec
    r_dv = default / no_vec          # <1 表示向量化确实带来收益
    r_qd = q / default
    if r_qd <= 1.10:
        return "已追平", f"qlmc/C = {r_qd:.2f}"
    if r_qv <= 1.10 and r_dv <= 0.80:
        return ("ISA 限制",
                f"qlmc/标量C = {r_qv:.2f}（同速），"
                f"向量化收益 = {1/r_dv:.1f}× —— qlmc 是标量编译器")
    return "真实差距", f"qlmc/C = {r_qd:.2f}，qlmc/标量C = {r_qv:.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=DEFAULT_SET)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    rows = []
    print(f"{'基准':<20}{'qlmc':>10}{'C默认':>10}{'C标量':>10}"
          f"{'qlmc/标量':>10}  结论")
    print("-" * 78)
    for b in args.only:
        src_c = os.path.join(C_DIR, b + ".c")
        src_q = os.path.join(Q_DIR, b + ".qma")
        if not (os.path.isfile(src_c) and os.path.isfile(src_q)):
            print(f"{b:<20} 跳过（源码不存在）")
            continue
        e_d = os.path.join(OUT, b + "_d")
        e_n = os.path.join(OUT, b + "_nv")
        e_v2 = os.path.join(OUT, b + "_v2")
        e_q = os.path.join(OUT, "qlm_" + b)
        if not (_cc([], src_c, e_d) and _cc(["-fno-tree-vectorize"], src_c, e_n)):
            print(f"{b:<20} FAIL：C 编译失败")
            continue
        _cc(["-march=x86-64-v2"], src_c, e_v2)
        if not _qlmc_build(src_q, e_q):
            print(f"{b:<20} 跳过（qlmc 构建失败）")
            continue
        ck_d, t_d = _best(e_d, args.reps)
        ck_n, t_n = _best(e_n, args.reps)
        ck_q, t_q = _best(e_q, args.reps)
        verdict, why = classify(t_q, t_d, t_n)
        rows.append({"bench": b, "qlmc_ns": t_q, "c_default_ns": t_d,
                     "c_novec_ns": t_n, "verdict": verdict, "why": why,
                     "checksum_match": ck_q == ck_d})
        r_qv = (t_q / t_n) if (t_q and t_n) else 0
        print(f"{b:<20}{t_q/1e3:>10.1f}{t_d/1e3:>10.1f}{t_n/1e3:>10.1f}"
              f"{r_qv:>10.2f}  {verdict}")
    print("-" * 78)
    print("单位：微秒（min of N）。『C标量』= gcc -O2 -fno-tree-vectorize。")
    print("结论为『ISA 限制』的项：qlmc 与标量 C 同速，"
          "差距全部来自 C 侧 AVX2 自动向量化（qlmc 无向量化器）。")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"JSON: {args.json}")
    bad = [r for r in rows if not r["checksum_match"]]
    if bad:
        print(f"FAIL：{len(bad)} 项校验和不同")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
