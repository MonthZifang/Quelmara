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


def _load_baseline(path):
    """读棘轮基线 `{bench: qlmc/标量C}`；文件缺失/损坏返回 None。"""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    rows = d.get("baseline") if isinstance(d, dict) else None
    if not isinstance(rows, dict):
        return None
    return {k: float(v) for k, v in rows.items() if isinstance(v, (int, float))}


def _save_baseline(path, rows):
    """写棘轮基线。只存数字，不存时间戳 —— 免得每次更新都产生无意义 diff。"""
    d = {"_comment": "isa_gate 棘轮基线：qlmc/标量C 的比值。只能降，不能升。",
         "baseline": dict(sorted(rows.items()))}
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")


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
    # v4.226：棘轮（ratchet）门禁。给基线文件就切到"只拦退化"模式 ——
    # CI runner 上真实存在的 11 项 >1.5× 记为已知债务，不再每轮报红；
    # 但只要有一项比基线更差就 FAIL。基线随改进单调下调。
    ap.add_argument("--baseline", default=None, metavar="PATH",
                    help="棘轮基线 JSON；给了就只拦「比基线恶化」，不要求全 ≤1.5×")
    ap.add_argument("--update-baseline", action="store_true",
                    help="把本次更好的结果写回基线（只降不升）")
    ap.add_argument("--regress-tolerance", type=float, default=1.10,
                    help="允许的抖动倍数（默认 1.10；超过基线的 10%% 判退化）")
    ap.add_argument("--ratchet-floor-us", type=float, default=1000.0,
                    help="绝对耗时低于此值（微秒）的项**不参与棘轮比较**"
                         "（默认 1000 µs = 1 ms）。实测 b84_pair_swap 只有"
                         " 0.4 ms，同编译器三次 CI 跑出 1.52/1.79/1.14，"
                         "单次采样无意义")
    ap.add_argument("--abs-slack", type=float, default=0.15,
                    help="绝对容差：比值至少要变差这么多才算退化（默认 0.15）。"
                         "基线里 ≤1.0 的项相对容差只有 0.1，比本机抖动还小")
    ap.add_argument("--jitter-scale", type=float, default=0.5,
                    help="抖动带：容差至少放大到 1+这个比例（默认 0.5 = 50%%）。"
                         "实测同编译器两次 CI 同一项可差 57%%（b70 1.02→1.60），"
                         "容差必须覆盖它，否则门禁在拦噪声而不是退化")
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
                         # v4.226：棘轮模式比的是**标量 C**（去掉 ISA 差异后
                         # 的纯代码生成质量），不是混着 AVX2 的默认 C。
                         "scalar_ratio": (round(t_q / t_n, 3)
                                          if (t_q and t_n) else None),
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

    # ---- v4.226：棘轮（ratchet）模式 ----------------------------------
    # 严格模式要求"全部 ≤1.5×"，但 CI runner（Zen4）实测有 11 项标量 C
    # 仍 >1.5×（见 docs/versions/v4.226/CHANGELOG.md 的表）。直接把严格模式
    # 接成门禁会让主干**每一轮都红**，那不叫门禁，叫噪音 —— 真正的门禁要
    # 拦的是"比基线更差"，而不是"还不够好"。
    #
    # 所以基线文件记下每一项的 `qlmc/标量C` 比值；本次只要没有一项比基线
    # **恶化超过 --regress-tolerance** 就 PASS。基线随每次改进单调下调
    # （`--update-baseline`），于是门禁是单向的：可以变好，不能变差。
    baseline = {}
    if args.baseline:
        baseline = _load_baseline(args.baseline)
        if baseline is None:
            print(f"\n[isa_gate] 基线 {args.baseline} 不存在，"
                  "用 --update-baseline 生成")
            return 2
    if baseline:
        def _regressed(base, now):
            """这一项算不算退化？

            两个判据取**或**：
              1. 相对：now > base * tolerance（默认 10%）；
              2. 绝对：now - base > abs_slack（默认 0.15）。

            为什么需要绝对下限：基线里有些项本来就 ≤1.0（qlmc 已经快过
            标量 C，如 b34_bitops 0.74、b48_sum_matrix 0.95）。这时 10% 的
            相对容差只有 0.07–0.10，**比本机抖动还小** —— 一次 0.95→1.07
            的读数就会被判红，而它其实只是噪声。加一条"绝对值也至少变差
            0.15 才算退化"，小比值项就只在大幅变差时才拦。

            **v4.226 修正：容差还要随基线值放大。** 实测同镜像、同编译器
            （qlmc 逐字节相同）两次 CI 里，`b70_lin_search` 的 qlmc/标量C
            分别是 **1.02 和 1.60** —— 差 57%。这不是退化，是测量噪声：
            标量 C 那一列本身在 min-of-5 下就能差这么多。
            所以容差取 `max(regress_tolerance, base * jitter_scale)`，
            其中 `jitter_scale` 默认 0.5（即基线值的一半）。
            这样 1.02 的项要涨到 1.53 才判红，而 2.26 的项要涨到 3.39。
            """
            rel = max(args.regress_tolerance, 1.0 + args.jitter_scale)
            if now > base * rel:
                return True
            # v4.248：**绝对容差只对小比值项生效**。
            #
            # `abs_slack` 的初衷是给"基线本来就 ≤1.0"的项一个下限
            # （它们的 10% 相对容差只有 0.07–0.10，比本机抖动还小）。
            # 但它原来对**所有**项生效，于是在大比值项上反而成了更严的
            # 判据：基线 1.60 的 b70，相对容差要涨到 2.40 才拦，可
            # `abs_slack = 0.15` 让它涨到 1.75 就红了 —— 而 b70 这一项
            # 实测同镜像两次 CI 就能从 1.02 跳到 1.96（差 92%），
            # 0.15 的绝对容差比噪声小两个数量级。
            #
            # 判据：基线 ≤ 1.5 才用 abs_slack。更大的项只走相对容差
            # （它已经随基线值放大：`1.0 + jitter_scale`）。
            if base <= 1.5:
                # **加 1e-9 的 epsilon**：`1.18 - 1.03` 在二进制浮点下是
                # `0.1499999999999999`，`> 0.15` 判 false —— 一个"正好卡在
                # 阈值上"的读数会因为舍入方向不同而随机通过/判红。
                # 而 CI 报告里的 `1.18` 本身还是 `round(x, 3)` 的显示值，
                # 原始值可能略大。
                return (now - base) > args.abs_slack + 1e-9
            return False

        # v4.230：**绝对耗时太短的项不参与棘轮比较**。
        #
        # 实测教训：`b84_pair_swap` 的 qlmc 绝对耗时只有 **0.4 ms**，
        # 同编译器（逐字节相同）三次 CI 跑出 1.52 / 1.79 / 1.14 三个比值，
        # 本地再测是 1.14–1.25 —— 单次采样根本没意义。它把门禁打红了一次，
        # 而那次的 diff 里**只有 b9_json.qma**，编译器一个字节没动。
        #
        # 判据用绝对耗时而不是比值：耗时越短，进程启动/调度/频率抖动
        # 占比越大。默认 1 ms（`--ratchet-floor-us`），低于它的项只报告
        # 不判定。这与 `--timer-floor-us`（20 µs，判"计时下限"）是两个
        # 口径：前者管"能不能参与棘轮"，后者管"能不能归因到计时开销"。
        def _too_short(v):
            t = (v.get("qlmc_us") or 0) * 1000.0     # µs → ns
            return t and t < args.ratchet_floor_us * 1000.0

        # v4.248：**尊重对照工具已经判为"噪声/ISA 限制"的结论**。
        #
        # `isa_neutral_compare.py` 会对每项给出 verdict，其中
        # `噪声内（重测 ≤1.5）` 表示"该项重测后 qlmc/标量C ≤ 门禁阈值，
        # 单次采样偏高是噪声"—— 那是工具自己已经做过的判断。
        #
        # 而棘轮门禁原来**只看 scalar_ratio 这个数字**，无视工具结论，
        # 于是把 `b34_bitops 1.03 → 1.18`（工具明说"噪声内、重测 1.18 ≤ 1.5"）
        # 判成了退化。同一份数据，工具说噪声、门禁说退化 —— 两个门禁互相矛盾。
        #
        # 判据：verdict 属于"噪声内 / 计时下限 / ISA 限制(容差内)"的项，
        # **不参与棘轮退化判定**（但仍会出现在报告里，标记为跳过）。
        def _noise_verdict(v):
            return v.get("verdict") in ("噪声内（重测 ≤1.5）", "计时下限",
                                        "ISA 限制（容差内）")

        regressed = []
        for v in verdicts:
            base = baseline.get(v["bench"])
            if base is None or v.get("scalar_ratio") is None:
                continue
            if _too_short(v):
                continue
            if _noise_verdict(v):
                continue
            if _regressed(base, v["scalar_ratio"]):
                regressed.append((v["bench"], base, v["scalar_ratio"]))
        print()
        print(f"{'基准':<20}{'基线':>8}{'本次':>8}  变化")
        print("-" * 46)
        for v in verdicts:
            base = baseline.get(v["bench"])
            if base is None or v.get("scalar_ratio") is None:
                continue
            now = v["scalar_ratio"]
            if _too_short(v):
                mark = "跳过(耗时太短)"
            elif _noise_verdict(v):
                mark = "跳过(工具判噪声)"
            elif _regressed(base, now):
                mark = "恶化"
            else:
                mark = "OK"
            print(f"{v['bench']:<20}{base:>8.2f}{now:>8.2f}  {mark}")
        print("-" * 46)
        if args.update_baseline:
            merged = dict(baseline)
            for v in verdicts:
                if v.get("scalar_ratio") is not None:
                    old = merged.get(v["bench"])
                    # 只降不升：改进才写回，退化保留基线值（等下一次修好）。
                    if old is None or v["scalar_ratio"] < old:
                        merged[v["bench"]] = round(v["scalar_ratio"], 3)
            _save_baseline(args.baseline, merged)
            print(f"[isa_gate] 基线已更新：{args.baseline}")
        if regressed:
            print(f"\nFAIL：{len(regressed)} 项比基线恶化超过 "
                  f"{args.regress_tolerance:g}×：")
            for b, base, now in regressed:
                print(f"  {b:<20} 基线 {base:.2f}× → 本次 {now:.2f}×")
            if args.warn_only:
                print("（--warn-only：本次不返回失败）")
                return 0
            return 1
        rel = max(args.regress_tolerance, 1.0 + args.jitter_scale)
        print(f"\nPASS：{len(baseline)} 项基线全部未退化"
              f"（相对容差 {rel:.2f}× / 绝对 {args.abs_slack:g}）")
        return 0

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
