#!/usr/bin/env python3
"""perf_selfcontrol.py —— 微秒/亚毫秒基准的「自对拍噪底」测量（task-39）

为什么需要
----------
`perf_gate.py` 的 SUSPECT 带是 10–20%、FAIL 是 ≥20%，但**微秒级基准的协议噪声
本身就能到 ±10~25%**：task-33（`B86-REGRESSION-REPORT.md`）用冻结基线编译器
按门禁协议**自对拍**复跑 5 次，得到 Δratio −11.0%…+25.8%，同一台机器上当前
编译器则是 −6.1%…+10.3% —— 两个分布完全重叠。也就是说，对这类项，"Δratio
+26.9%" 与 "+2%" 在统计上不可区分，单跑一次就判回归会误杀。

做法
----
对同一份 `--qlmc` 按 `perf_vs_c.py` 的协议重复跑 N 次（默认 3），把每次的
`delta_pct` 收集成分布，输出每项的 min / 中位 / max / σ，并给出建议：

- `noise-dominated`：该项观察到的 |Δratio| ≤ 自对拍分布的最大摆动（max-min）
  → 单跑判定不可信，建议在门禁里按噪声处理；
- `separable`：观察值超出分布摆动 → 值得当作真信号进一步查。

本脚本**只做测量与建议，不改门禁判定**（opt-in；退出码 0）。用法示例：

    python3 tools/dev/perf_selfcontrol.py --runs 5 \
        --only b42_matrix_transpose b86_matrix_diag b33_startup b3_recursion

输出：stdout 表格 + `--out` 目录下的 `selfcontrol.json`（每项全部原始 Δ）。
"""
import argparse
import json
import os
import subprocess
import sys
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PERF_VS_C = os.path.join(ROOT, "tools", "dev", "perf_vs_c.py")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="微秒基准自对拍噪底测量（advisory）")
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="被测编译器（默认 build/qlmc.exe）")
    ap.add_argument("--runs", type=int, default=3, help="重复次数（默认 3）")
    ap.add_argument("--only", nargs="*", default=None, help="只测这些基准")
    ap.add_argument("--reps", type=int, default=5, help="每趟每项重复（默认 5）")
    ap.add_argument("--passes", type=int, default=1, help="每轮测量趟数（默认 1，自对拍够用）")
    ap.add_argument("--cc", default="gcc -O2")
    ap.add_argument("--baseline", default=os.path.join(ROOT, "bench", "perf_vs_c_baseline.json"),
                    help="冻结基线（用于把每次 ratio 换算成 Δratio%%）")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "selfcontrol"))
    ap.add_argument("--timeout", type=float, default=600.0)
    return ap.parse_args(argv)


def run_once(args, idx):
    out = os.path.join(args.out, f"run_{idx}")
    os.makedirs(out, exist_ok=True)
    cmd = [sys.executable, PERF_VS_C, "--out", out,
           "--report", os.path.join(out, "PERF-VS-C.md"),
           "--passes", str(args.passes), "--reps", str(args.reps),
           "--vec-probe", "0", "--qlmc", os.path.abspath(args.qlmc),
           "--cc", args.cc, "--timeout", str(args.timeout)]
    if args.only:
        cmd += ["--only"] + list(args.only)
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    summary = os.path.join(out, "summary.json")
    if r.returncode != 0 or not os.path.isfile(summary):
        raise RuntimeError(f"perf_vs_c 失败（rc={r.returncode}）："
                           f"{(r.stdout or '')[-400:]}{(r.stderr or '')[-400:]}")
    with open(summary, encoding="utf-8") as f:
        data = json.load(f)
    return {row["bench"]: row.get("ratio") for row in data.get("rows", [])
            if row.get("valid") and row.get("ratio")}


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    with open(args.baseline, encoding="utf-8") as f:
        base = json.load(f).get("rows", {})
    dist = {}
    for i in range(args.runs):
        got = run_once(args, i)
        for name, ratio in got.items():
            base_ratio = (base.get(name) or {}).get("ratio")
            if not base_ratio:
                continue
            delta = (float(ratio) / float(base_ratio) - 1.0) * 100.0
            dist.setdefault(name, []).append(delta)
    rows = []
    for name, vals in sorted(dist.items()):
        if not vals:
            continue
        spread = max(vals) - min(vals)
        sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        med = statistics.median(vals)
        observed = abs(med)
        if spread > 10.0:
            verdict = "noisy-item"
        elif observed <= spread:
            verdict = "noise-dominated"
        else:
            verdict = "separable"
        rows.append({"name": name, "runs": len(vals), "min": min(vals),
                     "median": med, "max": max(vals), "spread": spread,
                     "sigma": sd, "observed_abs": observed,
                     "verdict": verdict})
    print(f"{'bench':32s} {'n':>2s} {'min%':>8s} {'med%':>8s} {'max%':>8s} "
          f"{'spread%':>8s} {'sigma%':>7s}  verdict")
    for r in rows:
        print(f"{r['name']:32s} {r['runs']:2d} {r['min']:8.2f} {r['median']:8.2f} "
              f"{r['max']:8.2f} {r['spread']:8.2f} {r['sigma']:7.2f}  {r['verdict']}")
    noisy = [r["name"] for r in rows if r["verdict"] in ("noise-dominated", "noisy-item")]
    print()
    print(f"noise-dominated: {len(noisy)}/{len(rows)}"
          + (f"（{', '.join(noisy)}）" if noisy else ""))
    print("提示：noise-dominated / noisy-item 的项在 perf_gate 里的 SUSPECT/FAIL 不应直接当回归；"
          "separability 不足时应加大 --runs 或换同族更稳定的基准判改善。")
    with open(os.path.join(args.out, "selfcontrol.json"), "w", encoding="utf-8") as f:
        json.dump({"qlmc": os.path.abspath(args.qlmc), "runs": args.runs,
                   "items": rows}, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
