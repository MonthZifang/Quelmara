#!/usr/bin/env python3
"""ab_compare.py —— 两个 qlmc 编译器之间的逐基准 A/B 门禁（"不许变慢"）。

口径与 `bench/speed/run.py` 完全一致（**不另造一套计时**）：

  · 用 `--langs quelmara` 让 run.py 走 qlmc 的 ELF 后端，产物是本机原生
    可执行文件，直接 exec；qlmc 本身用 wine 跑（同 run.py）；
  · 计时取被测程序**进程内 now_ns()** 的 N 次最小值（run.py 的 `best_ns`），
    不用墙钟；
  · 四趟 **ABBA**（基线、候选、候选、基线），每趟独立输出目录；每侧取两趟
    的 min（= min-of-2N），抵消机器随时间的漂移；
  · 每趟都要求校验和跨轮一致；两侧校验和不同 → 判失败（语义变了，时间不看）；
  · 产物 sha256 逐项对比：相同 = 该基准代码生成未变（最硬的"没变慢"证据）；
  · **超阈值逐条复测**：初测新/基线 >= 1.03 的项，把两编译器产物**交替执行**
    （base,new,new,base,...）各取 min。机器噪声（同二进制两趟可差 10%+）在
    这一步被抵消；复测后仍 >= 1.05 才判失败。

用法：
    python3 bench/speed/ab_compare.py \
        --base /path/to/v5.54/build/qlmc.exe \
        --new  /path/to/v5.56/build/qlmc.exe \
        [--reps 5] [--workdir /tmp/bench-ab] [--only b1_int b7_sort] \
        [--reuse] [--no-retest] [--json-out ab.json] [--markdown-out ab.md]

判据（退出码）：
    0  全部基准"复测后"新/基线 < 1.05，且无校验和/构建/运行失败；
    1  有基准复测后仍 >= 1.05，或有失败/缺失；
    2  参数/环境错误。

环境变量：WINE（Linux 上跑 qlmc.exe 用；默认 `which wine`）。
"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
RUN_PY = os.path.join(HERE, "run.py")
PASSES = [("base", 1), ("new", 1), ("new", 2), ("base", 2)]
SLOW_FAIL = 1.05     # 判据阈值：新编译器比基线慢 >= 5% → 失败
SLOW_WATCH = 1.03    # 复测带：>= 3%（噪声 ±2% 之上再留 1% 余量）


def log(msg):
    print(msg, flush=True)


def run_pass(side, index, qlmc, reps, workdir, only, timeout, reuse):
    tag = f"{side}{index}"
    out_dir = os.path.join(workdir, f"run-{tag}")
    js = os.path.join(workdir, f"run-{tag}.json")
    if reuse and os.path.isfile(js):
        log(f"[{tag}] 复用已有 {js}")
        return js
    cmd = [sys.executable, RUN_PY, "--langs", "quelmara",
           "--reps", str(reps), "--timeout", str(timeout),
           "--output-dir", out_dir, "--json", js]
    if only:
        cmd += ["--only"] + list(only)
    env = dict(os.environ)
    env["QLMC"] = qlmc
    if not env.get("WINE"):
        wine = shutil.which("wine")
        if wine:
            env["WINE"] = wine
    env.setdefault("WINEDEBUG", "-all")
    log(f"[{tag}] QLMC={qlmc} reps={reps} workdir={out_dir}")
    os.makedirs(workdir, exist_ok=True)
    r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    log_path = os.path.join(workdir, f"run-{tag}.log")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(r.stdout + "\n===== STDERR =====\n" + r.stderr)
    if not os.path.isfile(js):
        log(f"[{tag}] run.py 未产出 JSON（rc={r.returncode}），见 {log_path}")
        return None
    log(f"[{tag}] 完成 rc={r.returncode}，日志 {log_path}")
    return js


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def artifacts(workdir, tag):
    d = os.path.join(workdir, f"run-{tag}")
    out = {}
    if not os.path.isdir(d):
        return out
    for name in os.listdir(d):
        if name.startswith("qlm_") and os.path.isfile(os.path.join(d, name)):
            out[name] = sha256(os.path.join(d, name))
    return out


def analyze(workdir, json_paths, only):
    data = {}
    for tag, path in json_paths.items():
        if not path:
            continue
        with open(path, encoding="utf-8") as f:
            data[tag] = json.load(f)
    if not data:
        raise SystemExit("没有可分析的 JSON")
    order = [r["bench"] for r in next(iter(data.values()))["benchmarks"]]
    if only:
        order = [b for b in order if b in only]
    art = {tag: artifacts(workdir, tag) for tag in data}
    rows = []
    for b in order:
        cells = {}
        for tag, d in data.items():
            r = next((x for x in d["benchmarks"] if x["bench"] == b), None)
            cells[tag] = (r["results"]["quelmara"] if r else {"status": "missing"})
        base_ns = [c["best_ns"] for t, c in cells.items()
                   if t.startswith("base") and c.get("status") == "ok"
                   and c.get("best_ns")]
        new_ns = [c["best_ns"] for t, c in cells.items()
                  if t.startswith("new") and c.get("status") == "ok"
                  and c.get("best_ns")]
        cks = {c.get("checksum") for c in cells.values()
               if c.get("status") == "ok"}
        hashes = {t: art.get(t, {}).get("qlm_" + b) for t in data}
        row = dict(bench=b,
                   base_ns=min(base_ns) if base_ns else None,
                   new_ns=min(new_ns) if new_ns else None,
                   status={t: cells[t].get("status") for t in data},
                   checksums=sorted(cks),
                   per_pass={t: cells[t].get("best_ns") for t in data},
                   artifact_same=(len(set(v for v in hashes.values() if v)) == 1
                                  and len(hashes) == len(data)),
                   artifacts=hashes)
        row["ratio"] = (row["new_ns"] / row["base_ns"]
                        if row["base_ns"] and row["new_ns"] else None)
        rows.append(row)
    return rows


def parse_out(out):
    """与 run.py 的 parse_out 同口径：校验和块 + T + 一个正整数纳秒。"""
    lines = (out or "").splitlines()
    if lines.count("T") != 1:
        raise ValueError("protocol: expected exactly one T marker")
    i = lines.index("T")
    if i == 0 or any(not line.strip() for line in lines[:i]):
        raise ValueError("protocol: missing/empty checksum")
    if len(lines) != i + 2:
        raise ValueError("protocol: expected one line after T")
    ns = int(lines[i + 1])
    if ns <= 0:
        raise ValueError("protocol: nanoseconds must be positive")
    return "\n".join(lines[:i]), ns


def retest_item(bench, base_exe, new_exe):
    """交替执行两编译器产物，各取 min；返回复测统计。

    reps 按负载长度选：<2 ms 用 101 轮（短负载单轮噪声大），<100 ms 用 15，
    <5 s 用 7，更长用 3。
    """
    probe = None
    for _ in range(2):
        _, probe = parse_out(subprocess.run(
            [base_exe], capture_output=True, text=True, timeout=600).stdout)
        _, probe2 = parse_out(subprocess.run(
            [new_exe], capture_output=True, text=True, timeout=600).stdout)
        probe = min(probe, probe2)
    if probe < 2e6:
        reps = 101
    elif probe < 100e6:
        reps = 15
    elif probe < 5e9:
        reps = 7
    else:
        reps = 3
    bvals, nvals, cks = [], [], set()

    def one(exe, vals):
        r = subprocess.run([exe], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError(f"retest exit {r.returncode}: {r.stderr[:200]}")
        ck, ns = parse_out(r.stdout)
        cks.add(ck)
        vals.append(ns)

    for k in range(reps):
        if k % 2 == 0:
            one(base_exe, bvals)
            one(new_exe, nvals)
        else:
            one(new_exe, nvals)
            one(base_exe, bvals)
    bmin, nmin = min(bvals), min(nvals)
    return dict(reps=reps, base_ns=bmin, new_ns=nmin, ratio=nmin / bmin,
                base_median_ns=statistics.median(bvals),
                new_median_ns=statistics.median(nvals),
                checksums=sorted(cks), base_rounds=bvals, new_rounds=nvals)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True, help="基线 qlmc.exe 路径")
    ap.add_argument("--new", required=True, help="候选 qlmc.exe 路径")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--workdir", default="/tmp/bench-ab")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--reuse", action="store_true",
                    help="已存在的 run-<tag>.json 直接复用（复跑/重分析用）")
    ap.add_argument("--no-retest", action="store_true",
                    help="跳过逐条交替复测（只看四趟 ABBA 结果）")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--markdown-out", default=None)
    args = ap.parse_args()

    for label, path in (("base", args.base), ("new", args.new)):
        if not os.path.isfile(path):
            log(f"找不到 {label} 编译器: {path}")
            return 2
    if args.reps <= 0:
        log("--reps 必须为正")
        return 2
    os.makedirs(args.workdir, exist_ok=True)

    log(f"机器: {platform.platform()} / {platform.machine()} / "
        f"{os.cpu_count()} 核；reps={args.reps}，四趟 ABBA")
    log(f"基线: {args.base}\n候选: {args.new}")
    json_paths = {}
    for side, index in PASSES:
        qlmc = args.base if side == "base" else args.new
        json_paths[f"{side}{index}"] = run_pass(
            side, index, qlmc, args.reps, args.workdir, args.only,
            args.timeout, args.reuse)

    rows = analyze(args.workdir, json_paths, args.only)
    flagged = [r for r in rows if r["ratio"] and r["ratio"] >= SLOW_WATCH]
    if flagged and not args.no_retest:
        log(f"\n[复测] {len(flagged)} 项初测 >= +3%，逐条交替执行两编译器产物")
        base_dir = os.path.join(args.workdir, "run-base1")
        new_dir = os.path.join(args.workdir, "run-new1")
        for r in flagged:
            bexe = os.path.join(base_dir, "qlm_" + r["bench"])
            nexe = os.path.join(new_dir, "qlm_" + r["bench"])
            if not (os.path.isfile(bexe) and os.path.isfile(nexe)):
                continue
            try:
                rt = retest_item(r["bench"], bexe, nexe)
            except Exception as exc:      # noqa: BLE001 - 逐项失败不拖垮整表
                log(f"  {r['bench']}: 复测失败 {exc}")
                continue
            r["retest"] = rt
            log(f"  {r['bench']:<20} 初测 {((r['ratio'] - 1) * 100):+6.1f}%"
                f"  -> 复测 {((rt['ratio'] - 1) * 100):+6.1f}%"
                f"（{rt['reps']} 轮交替）")

    for r in rows:
        # 最终判据：有复测用复测比值，否则用四趟 ABBA 的比值。
        r["final_ratio"] = (r["retest"]["ratio"] if r.get("retest")
                            else r["ratio"])
    ok = [r for r in rows if r["final_ratio"]]
    fails = [r for r in ok if r["final_ratio"] >= SLOW_FAIL]
    watch = [r for r in ok if SLOW_WATCH <= r["final_ratio"] < SLOW_FAIL]
    bad = [r for r in rows if not r["final_ratio"]]
    ck_bad = [r for r in rows if len(r["checksums"]) > 1]

    lines = ["| 基准 | 基线 (ms) | 候选 (ms) | 候选/基线 | 差% | 产物 |",
             "|---|---:|---:|---:|---:|---|"]
    for r in rows:
        if r["final_ratio"]:
            base_ms = (r["retest"]["base_ns"] if r.get("retest") else r["base_ns"]) / 1e6
            new_ms = (r["retest"]["new_ns"] if r.get("retest") else r["new_ns"]) / 1e6
            tag = "复测" if r.get("retest") else ""
            lines.append(f"| `{r['bench']}`{tag} | {base_ms:.3f} | {new_ms:.3f} | "
                         f"{r['final_ratio']:.3f} | "
                         f"{(r['final_ratio'] - 1) * 100:+.1f}% | "
                         f"{'同' if r['artifact_same'] else '异'} |")
        else:
            lines.append(f"| `{r['bench']}` | — | — | — | — | 无数据 |")
    table = "\n".join(lines)
    log("")
    log(table)
    log("")
    log(f"有效 {len(ok)}/{len(rows)}；产物逐字节相同 "
        f"{sum(1 for r in rows if r['artifact_same'])}/{len(rows)}；"
        f"复测项 {sum(1 for r in rows if r.get('retest'))}")
    if ck_bad:
        log("校验和两侧/跨轮不一致: " + ", ".join(r["bench"] for r in ck_bad))
    if bad:
        log("无有效数据: " + ", ".join(f"{r['bench']}({r['status']})" for r in bad))
    if watch:
        log("复测后仍 >=+3%: " + ", ".join(
            f"{r['bench']} {((r['final_ratio'] - 1) * 100):+.1f}%" for r in watch))
    if fails:
        log("超阈值（>=+5%）: " + ", ".join(
            f"{r['bench']} {((r['final_ratio'] - 1) * 100):+.1f}%" for r in fails))
    good = (not fails) and (not bad) and (not ck_bad)
    log("门禁: " + ("PASS（无基准比基线慢 >= 5%）" if good else "FAIL"))

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(dict(base=args.base, new=args.new, reps=args.reps,
                           workdir=args.workdir, rows=rows,
                           pass_jsons=json_paths), f,
                      ensure_ascii=False, indent=1)
        log(f"JSON: {args.json_out}")
    if args.markdown_out:
        with open(args.markdown_out, "w", encoding="utf-8") as f:
            f.write(table + "\n")
        log(f"Markdown: {args.markdown_out}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
