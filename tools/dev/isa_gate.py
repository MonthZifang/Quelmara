#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""isa_gate.py —— 「非硬件项 ≤1.5×」的 CI 门禁（v4.223）。

## 为什么需要它

`bench/speed/run.py` 的表里，`quelmara / C` 直接比会混进两类**编译器能力边界**：

* C 侧被 gcc 自动向量化（AVX2），qlmc 是标量编译器；
* 计时区太短，qlmc 的裸 syscall `now_ns()` 开销盖过工作量。

这两类不该被当成"代码生成质量"去追。判据已经写在
`tools/dev/isa_neutral_compare.py` 里（qlmc vs `-fno-tree-vectorize` 的标量 C）。
本脚本把它接成门禁：

1. 读 `run.py` 产出的 `bench.json`，取出所有 `quelmara/C > 阈值` 的项；
2. 只对这些项跑 `isa_neutral_compare.py`；
3. 判定为「ISA 限制 / 已追平」的放过；标量 C 仍 >1.5× 的判 FAIL；
4. 计时区绝对耗时低于 `--timer-floor-us` 的项记为「测量下限」放过
   （计时区只有几十条指令时，进程/频率抖动占比过大。v4.224 起 ELF 的
   `now_ns()` 已换成 rdtsc + 校准，651 ns 的 syscall 开销不再存在，
   这条线只是保留给"太短而测不准"的项）。

默认严格模式：有 FAIL 就退出 1。CI 首次接入用 `--warn-only` 观察一轮，
确认分类符合预期后再去掉该参数（见 docs/versions/v4.223/CHANGELOG.md）。
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ISA = os.path.join(ROOT, "tools", "dev", "isa_neutral_compare.py")
OUT = os.path.join(ROOT, "build", "_isa_gate")


def load_benchmarks(path):
    """从 run.py 的 JSON 里取 (bench, qlmc_ns, c_ns, ratio)。兼容两种键名。"""
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    rows = d.get("benchmarks") or d.get("results") or []
    out = []
    for r in rows:
        t = r.get("t") or {}
        q, c = t.get("quelmara"), t.get("c")
        if q and c:
            out.append((r.get("bench"), q, c, q / c))
    return out


def run_isa(benches, reps):
    os.makedirs(OUT, exist_ok=True)
    out_json = os.path.join(OUT, "isa.json")
    cmd = [sys.executable, ISA, "--only"] + benches + [
        "--reps", str(reps), "--json", out_json]
    print("[isa_gate] " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode not in (0, 1):          # 1 = 校验和不一致（下面逐项看）
        tail = (r.stdout + r.stderr).strip().splitlines()
        print("[isa_gate] isa_neutral_compare 失败：")
        print("\n".join(tail[-10:]))
        return None
    if not os.path.isfile(out_json):
        print("[isa_gate] 没有拿到 isa.json")
        return None
    with open(out_json, "r", encoding="utf-8") as f:
        return {row["bench"]: row for row in json.load(f)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench-json", default=os.path.join("build", "speed", "results.json"),
                    help="run.py 的结果 JSON（CI 里是 bench.json）")
    ap.add_argument("--threshold", type=float, default=1.5)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--timer-floor-us", type=float, default=20.0,
                    help="qlmc 绝对耗时低于此值（微秒）判为计时下限，放过")
    ap.add_argument("--isa-tolerance", type=float, default=1.20,
                    help="qlmc/标量C 的噪声容差：低于它仍判 ISA/同速"
                         "（本项目文档记录本机抖动可达 ±40%%，默认 1.20）")
    ap.add_argument("--json", default=None, help="把判定结果另存一份 JSON")
    ap.add_argument("--warn-only", action="store_true",
                    help="只报告不失败（CI 首次接入用）")
    args = ap.parse_args()

    if not os.path.isfile(args.bench_json):
        print(f"[isa_gate] 找不到 {args.bench_json}")
        return 2
    rows = load_benchmarks(args.bench_json)
    if not rows:
        print("[isa_gate] 结果里没有 quelmara 与 c 同时存在的项")
        return 1
    hot = sorted([r for r in rows if r[3] > args.threshold],
                 key=lambda x: -x[3])
    if not hot:
        print(f"[isa_gate] PASS：没有 quelmara/C > {args.threshold:g} 的项")
        return 0
    print(f"[isa_gate] {len(hot)} 项 > {args.threshold:g}×，逐项判 ISA/计时：")
    for b, q, c, ratio in hot:
        print(f"  {b:<20} {ratio:6.2f}×")

    isa = run_isa([b for b, _q, _c, _r in hot], args.reps)
    if isa is None:
        return 2

    verdicts, failed = [], []
    for b, q, c, ratio in hot:
        row = isa.get(b)
        if row is None:
            verdicts.append({"bench": b, "ratio": round(ratio, 3),
                             "verdict": "无法判定（isa 工具没产出该行）",
                             "ok": False})
            failed.append(b)
            continue
        t_q = row.get("qlmc_ns") or 0
        t_d = row.get("c_default_ns") or 0
        t_n = row.get("c_novec_ns") or 0
        v = row.get("verdict") or "失败"
        why = row.get("why") or ""
        if not row.get("checksum_match", False):
            v, why = "校验和不一致", "输出与 C 不同"
        elif t_q and t_q < args.timer_floor_us * 1000:
            v = "计时下限"
            why = f"qlmc 绝对耗时 {t_q/1e3:.1f} µs < {args.timer_floor_us:g} µs"
        elif (v == "真实差距" and t_q and t_n
              and t_q / t_n <= args.threshold):
            # bench.json 的 1.5 是单次 min-of-N，重测可能掉回 1.5 以下；
            # 真实判据用**标量 C** 的比值（门禁阈值），不能拿噪声定红。
            v = "噪声内（重测 ≤1.5）"
            why = f"qlmc/标量C = {t_q/t_n:.2f} ≤ {args.threshold:g}"
        elif (v == "真实差距" and t_q and t_n
              and t_q / t_n <= args.isa_tolerance
              and (t_d / t_n) <= 0.85):
            # 工具口径是 1.10；门禁再留一条噪声带（本机抖动文档记录 ±40%）。
            v = "ISA 限制（容差内）"
            why = (f"qlmc/标量C = {t_q/t_n:.2f} ≤ {args.isa_tolerance:g}，"
                   f"向量化收益 = {t_n/t_d:.1f}×")
        ok = v in ("已追平", "ISA 限制", "ISA 限制（容差内）", "计时下限",
                   "噪声内（重测 ≤1.5）")
        verdicts.append({"bench": b, "ratio": round(ratio, 3),
                         "qlmc_us": round(t_q / 1e3, 2) if t_q else None,
                         "verdict": v, "why": why, "ok": ok})
        if not ok:
            failed.append(b)

    print()
    print(f"{'基准':<20}{'qlm/C':>8}{'qlm(us)':>10}  判定 / 依据")
    print("-" * 86)
    for v in verdicts:
        print(f"{v['bench']:<20}{v['ratio']:>8.2f}"
              f"{(v.get('qlmc_us') or 0):>10.1f}  {v['verdict']}：{v['why']}")
    print("-" * 86)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(verdicts, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"JSON: {args.json}")

    if failed:
        print(f"\nFAIL：{len(failed)} 项标量 C 仍 >{args.threshold:g}×："
              f"{', '.join(failed)}")
        if args.warn_only:
            print("（--warn-only：本次不返回失败）")
            return 0
        return 1
    print(f"\nPASS：全部 >{args.threshold:g}× 项都能归因到 ISA/计时下限/噪声带")
    return 0


if __name__ == "__main__":
    sys.exit(main())
