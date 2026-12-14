#!/usr/bin/env python3
"""win_ab_compare.py —— qlmc 的 **win（PE）后端** A/B 门禁：产物 sha256 + 计时。

这是 `bench/speed/ab_compare.py`（ELF 版）的 win 对应物。**口径与
`bench/speed/run.py` 完全一致，不另造一套计时**：

  · 构建命令逐字复用 run.py `build_all()` 的 quelmara 分支（`--heap-mb` /
    `--slot-limit` / `--loop-align` / `--hoist-per-head` / `--hoist-dcnt` /
    `--no-bounds-check` 的取值与追加顺序都相同），只把
    `--target elf` 换成 `--target win`；
  · qlmc 是 PE，Linux 上用 wine 跑；**编出来的 PE 也用 wine 跑**
    （run.py 在 POSIX 上只会 `--target elf` 并直接 exec，本脚本补的就是这块）；
  · 计时取被测程序**进程内 now_ns()** 的 N 次最小值（`run.measure()` 的
    `best_ns`），不用墙钟；单轮协议/校验和不合法即该格失败（run.py 的
    `parse_out` 严格口径）；
  · 四趟 **ABBA**（base、new、new、base），每趟独立构建 + 独立输出目录；
    每侧取两趟的 min（= min-of-2N），抵消机器随时间的漂移；
  · **产物红线**：每趟都算 sha256，要求四项（base1/base2/new1/new2）逐项
    全同 —— 同 = 该基准的 PE 代码生成逐字节未变；
  · 两侧校验和必须一致（语义没变），否则判失败、时间不看；
  · **超阈值逐条复测**：初测 new/base >= 1.03 的项，把两编译器产物**交替
    执行**（base,new,new,base,...）各取 min；复测后仍 >= 1.05 才判失败。

用法：
    python3 tools/win_ab_compare.py \\
        --base /root/Quelmara/wt-mx/build/qlmc.exe \\
        --new  /root/Quelmara/Quelmara/build/qlmc.exe \\
        [--reps 5] [--workdir /tmp/bwin/ab] [--only b1_int b7_sort] \\
        [--artifact-only] [--reuse] [--no-retest] \\
        [--json-out win-ab.json] [--markdown-out win-ab.md]

判据（退出码）：
    0  76/76 产物逐字节相同、校验和一致、复测后无基准慢 >= 5%；
    1  有产物不同 / 校验和不一致 / 复测后仍 >= 5% / 有缺项；
    2  参数或环境错误（找不到编译器、没有 wine）。

环境：WINE（默认 `which wine`）；WINEDEBUG 默认置 `-all` 压噪声。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUN_PY = os.path.join(ROOT, "bench", "speed", "run.py")
PASSES = [("base", 1), ("new", 1), ("new", 2), ("base", 2)]
SLOW_FAIL = 1.05     # 判据：新编译器比基线慢 >= 5% → 失败
SLOW_WATCH = 1.03    # 复测带：>= 3%（噪声 ±2% 之上再留 1% 余量）


def log(msg):
    print(msg, flush=True)


def load_bench():
    """把 run.py 当库加载（它只在 __main__ 下才解析命令行）。"""
    spec = importlib.util.spec_from_file_location("bench_run", RUN_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def configure(bench, args):
    """按 run.py `main()` 的优先级（命令行 > Quelmara.toml > 编译器默认）取旋钮。"""
    bench.BENCH_OVERRIDES = bench.bench_overrides_from_toml()
    bench.HEAP_MB = args.heap_mb if args.heap_mb else bench.heap_mb_from_toml()
    bench.NO_BOUNDS = bool(args.no_bounds_check or
                           (bench.bounds_check_from_toml() is False))
    bench.KEEP_BOUNDS_FORCE = bool(args.bounds_check)
    bench.SLOT_LIMIT = (args.slot_limit if args.slot_limit
                        else bench.slot_limit_from_toml())
    bench.LOOP_ALIGN = (args.loop_align if args.loop_align is not None
                        else bench.loop_align_from_toml())
    bench.HOIST_PER_HEAD = (args.hoist_per_head
                            if args.hoist_per_head is not None
                            else bench.hoist_per_head_from_toml())
    bench.HOIST_DCNT = (args.hoist_dcnt if args.hoist_dcnt is not None
                        else bench.hoist_dcnt_from_toml())


def build_cmd(bench, wine, qlmc, src, exe, bid, target="win"):
    """run.py `build_all()` quelmara 分支的逐字复刻，只改 target（默认 `win`）。

    位置也一致：`--target` 紧跟 `-o <exe>`，其余旋钮按 run.py 的追加顺序。
    `target="elf"` 只用于 `--elf-cross-check`（验证 win 后端语义未变）。
    """
    cmd = [wine, qlmc, "build", src, "-o", exe, "--target", target]
    ovb = bench.BENCH_OVERRIDES.get(bid, {})
    hm = ovb.get("heap_mb", bench.HEAP_MB)
    if hm:
        cmd += ["--heap-mb", str(hm)]
    sl = ovb.get("slot_limit", bench.SLOT_LIMIT)
    if sl:
        cmd += ["--slot-limit", str(sl)]
    la = ovb.get("loop_align")
    if la is None:
        la = bench.LOOP_ALIGN
    if la is not None:
        cmd += ["--loop-align", str(la)]
    hp = ovb.get("hoist_per_head", bench.HOIST_PER_HEAD)
    if hp is not None:
        cmd += ["--hoist-per-head", str(hp)]
    hd = ovb.get("hoist_dcnt", bench.HOIST_DCNT)
    if hd is not None:
        cmd += ["--hoist-dcnt", str(hd)]
    if not bench._bounds_enabled_for(bid):      # 默认关，与历史口径一致
        cmd += ["--no-bounds-check"]
    return cmd


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_pass(bench, tag, qlmc, wine, benches, workdir):
    """一趟构建：每个基准一个 PE，记录 rc / sha256 / 大小 / 完整命令。"""
    out_dir = os.path.join(workdir, "build-" + tag)
    os.makedirs(out_dir, exist_ok=True)
    built = {}
    for bid in benches:
        src = os.path.join(ROOT, "bench", "speed", "quelmara", bid + ".qma")
        exe = os.path.join(out_dir, "qlm_" + bid + ".exe")
        if os.path.exists(exe):
            os.remove(exe)                      # 保证 _build_run 的新鲜产物判据
        cmd = build_cmd(bench, wine, qlmc, src, exe, bid)
        r = bench._build_run(cmd, expected_output=exe, capture_output=True,
                             text=True, cwd=ROOT)
        rec = {"cmd": cmd, "rc": r.returncode,
               "stdout": (r.stdout or "")[-400:],
               "stderr": (r.stderr or "")[-400:]}
        if r.returncode == 0 and os.path.isfile(exe):
            rec.update(ok=True, sha256=sha256(exe), size=os.path.getsize(exe),
                       path=exe)
        else:
            rec.update(ok=False)
        built[bid] = rec
    log(f"[{tag}] 构建完成 {sum(1 for v in built.values() if v['ok'])}"
        f"/{len(built)}")
    return built


def measure_pass(bench, built, wine, reps, timeout):
    """一趟计时：PE 用 wine 跑，run.measure() 的 min-of-N + 严格协议校验。"""
    cells = {}
    for bid, b in built.items():
        if not b["ok"]:
            cells[bid] = {"status": "build_failed", "best_ns": None,
                          "checksum": None, "rounds": []}
            continue
        cell = bench.measure([wine, b["path"]], reps, False, timeout)
        cells[bid] = {"status": cell["status"],
                      "best_ns": cell.get("best_ns"),
                      "checksum": cell.get("checksum"),
                      "error": cell.get("error"),
                      "rounds": [r.get("ns") for r in cell["rounds"]]}
    return cells


def parse_out(out):
    """与 run.py `parse_out` 同口径：校验和块 + T + 一个正整数纳秒。"""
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


def retest_item(wine, base_exe, new_exe, timeout):
    """交替执行两编译器产物，各取 min；reps 按负载长度选（同 ab_compare）。"""
    def once(exe):
        r = subprocess.run([wine, exe], capture_output=True, text=True,
                           timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError(f"exit {r.returncode}: {(r.stderr or '')[:200]}")
        return parse_out(r.stdout)

    probe = None
    for _ in range(2):
        probe = min(once(base_exe)[1], once(new_exe)[1])
    if probe < 2e6:
        reps = 51
    elif probe < 100e6:
        reps = 15
    elif probe < 5e9:
        reps = 7
    else:
        reps = 3
    bvals, nvals, cks = [], [], set()

    def one(exe, vals):
        ck, ns = once(exe)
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
                checksums=sorted(cks),
                base_rounds=bvals, new_rounds=nvals,
                probe_ns=probe)


def elf_cross_check(bench, qlmc, wine, benches, workdir, passes, timeout):
    """win(PE) 与 ELF 的**语义**交叉验证：同一份源码、同一套旋钮，两后端各编
    一份，各跑一轮，要求 stdout 校验和逐项相同。

    产物逐字节相同只证明"代码生成没变"；校验和相同才证明"win 后端算的还是
    同一件事"。只编候选编译器（基线侧已由产物相同传递）。
    """
    out_dir = os.path.join(workdir, "elf-xcheck")
    os.makedirs(out_dir, exist_ok=True)
    pe_ck = {}
    for tag in passes:
        for bid, cell in passes[tag]["cells"].items():
            if cell.get("status") == "ok" and cell.get("checksum"):
                pe_ck[bid] = cell["checksum"]
    rows = {}
    for bid in benches:
        src = os.path.join(ROOT, "bench", "speed", "quelmara", bid + ".qma")
        exe = os.path.join(out_dir, "qlm_" + bid)
        if os.path.exists(exe):
            os.remove(exe)
        cmd = build_cmd(bench, wine, qlmc, src, exe, bid, target="elf")
        r = bench._build_run(cmd, expected_output=exe, capture_output=True,
                             text=True, cwd=ROOT)
        if r.returncode != 0:
            rows[bid] = {"ok": False, "error": (r.stdout + r.stderr)[-200:]}
            continue
        os.chmod(exe, 0o755)
        cell = bench.measure([exe], 1, False, timeout)
        elf_ck = cell.get("checksum")
        rows[bid] = {"ok": cell["status"] == "ok",
                     "elf_checksum": elf_ck,
                     "pe_checksum": pe_ck.get(bid),
                     "same": bool(elf_ck and pe_ck.get(bid)
                                  and elf_ck == pe_ck[bid]),
                     "elf_ns": cell.get("best_ns")}
    good = sum(1 for v in rows.values() if v.get("same"))
    log(f"[elf 交叉] win(PE) 与 ELF 校验和相同 {good}/{len(benches)}")
    bad = [b for b, v in rows.items() if not v.get("same")]
    if bad:
        log("[elf 交叉] 不一致/失败: " + ", ".join(bad))
    return rows


def analyze(passes, benches, workdir):
    """把四趟结果合成逐项行：取每侧两趟的 min，并核对产物/校验和。"""
    rows = []
    for bid in benches:
        cells = {tag: passes[tag]["cells"].get(bid, {"status": "missing"})
                 for tag in passes}
        shas = {tag: passes[tag]["built"].get(bid, {}).get("sha256")
                for tag in passes}
        base_ns = [c["best_ns"] for t, c in cells.items()
                   if t.startswith("base") and c.get("status") == "ok"
                   and c.get("best_ns")]
        new_ns = [c["best_ns"] for t, c in cells.items()
                  if t.startswith("new") and c.get("status") == "ok"
                  and c.get("best_ns")]
        cks = {c.get("checksum") for c in cells.values()
               if c.get("status") == "ok"}
        present = [v for v in shas.values() if v]
        row = dict(
            bench=bid,
            base_ns=min(base_ns) if base_ns else None,
            new_ns=min(new_ns) if new_ns else None,
            status={t: cells[t].get("status") for t in passes},
            checksums=sorted(cks),
            per_pass_ns={t: cells[t].get("best_ns") for t in passes},
            sha256=shas,
            artifact_same=(len(present) == len(passes)
                           and len(set(present)) == 1),
            artifact_present=len(present))
        row["ratio"] = (row["new_ns"] / row["base_ns"]
                        if row["base_ns"] and row["new_ns"] else None)
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True, help="基线 qlmc.exe")
    ap.add_argument("--new", required=True, help="候选 qlmc.exe")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--workdir", default="/tmp/bwin/ab")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--artifact-only", action="store_true",
                    help="只构建 + 比 sha256（不跑计时，秒级）")
    ap.add_argument("--reuse", action="store_true",
                    help="已有 pass-<tag>.json 直接复用（重分析/复跑用）")
    ap.add_argument("--no-retest", action="store_true",
                    help="跳过逐条交替复测")
    ap.add_argument("--elf-cross-check", action="store_true",
                    help="额外用候选编译器编 ELF 并原生跑一轮，要求 win(PE) 与 "
                         "ELF 的 stdout 校验和逐项相同（语义交叉验证）")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--markdown-out", default=None)
    ap.add_argument("--heap-mb", type=int, default=None)
    ap.add_argument("--slot-limit", type=int, default=None)
    ap.add_argument("--loop-align", type=int, default=None)
    ap.add_argument("--hoist-per-head", type=int, default=None)
    ap.add_argument("--hoist-dcnt", type=int, default=None)
    ap.add_argument("--no-bounds-check", action="store_true")
    ap.add_argument("--bounds-check", action="store_true")
    args = ap.parse_args()

    for label, path in (("base", args.base), ("new", args.new)):
        if not os.path.isfile(path):
            log(f"找不到 {label} 编译器: {path}")
            return 2
    wine = os.environ.get("WINE") or shutil.which("wine")
    if not wine:
        log("没有 wine，无法在 Linux 上跑 PE（QLMC 产物与基准都是 PE）")
        return 2
    if args.reps <= 0:
        log("--reps 必须为正")
        return 2
    os.makedirs(args.workdir, exist_ok=True)
    os.environ.setdefault("WINEDEBUG", "-all")

    bench = load_bench()
    configure(bench, args)
    benches = [b for b, _ in bench.BENCHES
               if not args.only or b in args.only]
    if not benches:
        log("没有选中任何基准")
        return 2

    identity = {}
    for label, path in (("base", args.base), ("new", args.new)):
        identity[label] = {"path": os.path.abspath(path),
                           "sha256": sha256(path),
                           "size": os.path.getsize(path)}
    log(f"机器: {platform.platform()} / {platform.machine()} / "
        f"{os.cpu_count()} 核；wine={wine}")
    log(f"基线: {args.base} sha256={identity['base']['sha256'][:16]}…")
    log(f"候选: {args.new} sha256={identity['new']['sha256'][:16]}…")
    log(f"构建旋钮: heap={bench.HEAP_MB} slot={bench.SLOT_LIMIT} "
        f"loop_align={bench.LOOP_ALIGN} hoist={bench.HOIST_PER_HEAD}/"
        f"{bench.HOIST_DCNT} bounds_off={not bench.KEEP_BOUNDS_FORCE}")
    log(f"基准 {len(benches)} 项；" +
        ("仅产物比对" if args.artifact_only else
         f"reps={args.reps}，四趟 ABBA"))

    passes = {}
    for side, index in PASSES:
        tag = f"{side}{index}"
        json_path = os.path.join(args.workdir, f"pass-{tag}.json")
        if args.reuse and os.path.isfile(json_path):
            with open(json_path, encoding="utf-8") as f:
                pass_ = json.load(f)
            log(f"[{tag}] 复用 {json_path}")
        else:
            qlmc = args.base if side == "base" else args.new
            built = build_pass(bench, tag, qlmc, wine, benches, args.workdir)
            cells = {}
            if not args.artifact_only:
                cells = measure_pass(bench, built, wine, args.reps,
                                     args.timeout)
                ok = sum(1 for c in cells.values() if c["status"] == "ok")
                log(f"[{tag}] 计时完成 {ok}/{len(cells)}")
            pass_ = {"tag": tag, "side": side, "qlmc": qlmc,
                     "built": built, "cells": cells}
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(pass_, f, ensure_ascii=False, indent=1)
        passes[tag] = pass_
        if args.artifact_only:
            break      # 产物比对只需一次构建每侧；下面用 base1/new1

    if args.artifact_only:
        # 只需要 base 与 new 各一次构建：补上 new1（循环里 break 只跑了 base1）
        tag = "new1"
        json_path = os.path.join(args.workdir, f"pass-{tag}.json")
        if args.reuse and os.path.isfile(json_path):
            with open(json_path, encoding="utf-8") as f:
                passes[tag] = json.load(f)
        else:
            built = build_pass(bench, tag, args.new, wine, benches, args.workdir)
            passes[tag] = {"tag": tag, "side": "new", "qlmc": args.new,
                           "built": built, "cells": {}}
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(passes[tag], f, ensure_ascii=False, indent=1)
        # 产物比对只需两趟；analyze 要求四趟 → 复用同侧构建
        passes["new2"] = passes["new1"]
        passes["base2"] = passes["base1"]

    xcheck = None
    if args.elf_cross_check:
        xcheck = elf_cross_check(bench, args.new, wine, benches, args.workdir,
                                 passes, args.timeout)

    rows = analyze(passes, benches, args.workdir)

    # ---- 复测（仅计时模式）----
    flagged = [r for r in rows if r["ratio"] and r["ratio"] >= SLOW_WATCH]
    retest_cache_path = os.path.join(args.workdir, "retests.json")
    retest_cache = {}
    if args.reuse and os.path.isfile(retest_cache_path):
        with open(retest_cache_path, encoding="utf-8") as f:
            retest_cache = json.load(f)
        log(f"[复测] 复用缓存 {retest_cache_path}（{len(retest_cache)} 项）")
    if flagged and not args.no_retest and not args.artifact_only:
        log(f"\n[复测] {len(flagged)} 项初测 >= +3%，逐条交替执行两编译器产物")
        base_dir = os.path.join(args.workdir, "build-base1")
        new_dir = os.path.join(args.workdir, "build-new1")
        for r in flagged:
            if r["bench"] in retest_cache:
                r["retest"] = retest_cache[r["bench"]]
                rt = r["retest"]
                log(f"  {r['bench']:<20} 初测 "
                    f"{((r['ratio'] - 1) * 100):+6.1f}%  -> 复测（缓存） "
                    f"{((rt['ratio'] - 1) * 100):+6.1f}%（{rt['reps']} 轮交替）")
                continue
            bexe = os.path.join(base_dir, "qlm_" + r["bench"] + ".exe")
            nexe = os.path.join(new_dir, "qlm_" + r["bench"] + ".exe")
            if not (os.path.isfile(bexe) and os.path.isfile(nexe)):
                continue
            try:
                rt = retest_item(wine, bexe, nexe, args.timeout)
            except Exception as exc:            # noqa: BLE001 - 逐项不拖垮整表
                log(f"  {r['bench']}: 复测失败 {exc}")
                continue
            r["retest"] = rt
            retest_cache[r["bench"]] = rt
            log(f"  {r['bench']:<20} 初测 {((r['ratio'] - 1) * 100):+6.1f}%"
                f"  -> 复测 {((rt['ratio'] - 1) * 100):+6.1f}%"
                f"（{rt['reps']} 轮交替）")
        if retest_cache:
            with open(retest_cache_path, "w", encoding="utf-8") as f:
                json.dump(retest_cache, f, ensure_ascii=False, indent=1)

    for r in rows:
        r["final_ratio"] = (r["retest"]["ratio"] if r.get("retest")
                            else r["ratio"])

    ok = [r for r in rows if r["final_ratio"]]
    fails = [r for r in ok if r["final_ratio"] >= SLOW_FAIL]
    watch = [r for r in ok if SLOW_WATCH <= r["final_ratio"] < SLOW_FAIL]
    # 仅产物模式本来就没有计时，不能把这些行算成"缺项"。
    bad = [] if args.artifact_only else [r for r in rows
                                         if not r["final_ratio"]]
    ck_bad = [r for r in rows if len(r["checksums"]) > 1]
    art_bad = [r for r in rows if not r["artifact_same"]]
    missing_pass = [r for r in rows if r["artifact_present"] < 2]

    lines = ["| 基准 | 基线 (ms) | 候选 (ms) | 候选/基线 | 差% | PE 产物 |",
             "|---|---:|---:|---:|---:|---|"]
    for r in rows:
        if args.artifact_only:
            lines.append(f"| `{r['bench']}` | — | — | — | — | "
                         f"{'同' if r['artifact_same'] else '异'} |")
        elif r["final_ratio"]:
            base_ns = (r["retest"]["base_ns"] if r.get("retest")
                       else r["base_ns"])
            new_ns = (r["retest"]["new_ns"] if r.get("retest")
                      else r["new_ns"])
            tag = "复测" if r.get("retest") else ""
            lines.append(f"| `{r['bench']}`{tag} | {base_ns / 1e6:.3f} | "
                         f"{new_ns / 1e6:.3f} | {r['final_ratio']:.3f} | "
                         f"{(r['final_ratio'] - 1) * 100:+.1f}% | "
                         f"{'同' if r['artifact_same'] else '异'} |")
        else:
            lines.append(f"| `{r['bench']}` | — | — | — | — | 无数据 |")
    table = "\n".join(lines)
    log("")
    log(table)
    log("")
    if args.artifact_only:
        log(f"PE 产物逐字节相同 {len(rows) - len(art_bad)}/{len(rows)}"
            f"（仅产物模式，未计时）")
    else:
        log(f"有效 {len(ok)}/{len(rows)}；PE 产物逐字节相同 "
            f"{len(rows) - len(art_bad)}/{len(rows)}；"
            f"复测项 {sum(1 for r in rows if r.get('retest'))}")
    if art_bad:
        log("产物不同: " + ", ".join(
            f"{r['bench']}({r['sha256']})" for r in art_bad))
    if missing_pass:
        log("缺产物: " + ", ".join(r["bench"] for r in missing_pass))
    if ck_bad:
        log("校验和两侧/跨轮不一致: " + ", ".join(r["bench"] for r in ck_bad))
    if bad:
        log("无有效数据: " + ", ".join(f"{r['bench']}({r['status']})"
                                      for r in bad))
    if watch:
        log("复测后仍 >=+3%: " + ", ".join(
            f"{r['bench']} {((r['final_ratio'] - 1) * 100):+.1f}%"
            for r in watch))
    if fails:
        log("超阈值（>=+5%）: " + ", ".join(
            f"{r['bench']} {((r['final_ratio'] - 1) * 100):+.1f}%"
            for r in fails))

    if args.artifact_only:
        good = (not art_bad) and (not missing_pass)
    else:
        good = (not fails) and (not bad) and (not ck_bad) and (not art_bad)
    xcheck_bad = ([] if not xcheck else
                  [b for b, v in xcheck.items() if not v.get("same")])
    if xcheck is not None:
        log(f"win/ELF 校验和相同 {len(xcheck) - len(xcheck_bad)}/{len(xcheck)}")
        good = good and not xcheck_bad
    if args.artifact_only:
        log("门禁: " + (f"PASS（PE 产物 {len(rows) - len(art_bad)}"
                        f"/{len(rows)} 逐字节相同）" if good else "FAIL"))
    else:
        log("门禁: " + (f"PASS（PE 产物 {len(rows)}/{len(rows)} 相同，"
                        f"无基准比基线慢 >= 5%）" if good else "FAIL"))

    payload = dict(base=args.base, new=args.new, wine=wine,
                   reps=args.reps, artifact_only=args.artifact_only,
                   compilers=identity, knobs=dict(
                       heap_mb=bench.HEAP_MB, slot_limit=bench.SLOT_LIMIT,
                       loop_align=bench.LOOP_ALIGN,
                       hoist_per_head=bench.HOIST_PER_HEAD,
                       hoist_dcnt=bench.HOIST_DCNT,
                       bounds_check_forced=bench.KEEP_BOUNDS_FORCE),
                   platform=dict(system=platform.system(),
                                 release=platform.release(),
                                 machine=platform.machine(),
                                 cpu_count=os.cpu_count()),
                   rows=rows, table=table,
                   elf_cross_check=xcheck,
                   summary=dict(total=len(rows), valid=len(ok),
                                artifact_same=len(rows) - len(art_bad),
                                checksum_mismatch=len(ck_bad),
                                slow_fail=len(fails), missing=len(bad),
                                elf_cross_same=(
                                    None if xcheck is None else
                                    len(xcheck) - len(xcheck_bad)),
                                elf_cross_total=(None if xcheck is None
                                                 else len(xcheck))))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        log(f"JSON: {args.json_out}")
    if args.markdown_out:
        with open(args.markdown_out, "w", encoding="utf-8") as f:
            f.write(table + "\n")
        log(f"Markdown: {args.markdown_out}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
