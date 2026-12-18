#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""perf_gate.py —— 78 项 vs C 性能回归门禁（冻结基线 + 逐项阈值判定 + 可选接入 gate_all）。

为什么要有这个脚本
    `tools/dev/perf_vs_c.py` 是"78 项 vs gcc -O2 的对拍报告"，退出码只覆盖
    「缺项 / 编译失败 / 校验和不一致」；`tools/dev/bench_gate.py` 判的是
    `bench/gate_bench` 那 6 个进程内形状（15% 阈值）。两者都不回答
    「这次合入有没有让 78 项里的某一项变慢」——于是 task-4（PERF-R2-V562）
    能靠人工复核发现 b33/b47/b85 三项真实回归，却没有任何自动门禁能拦住它们。
    本脚本把 task-4 的一次性判定口径固定成**常备门禁**：

      冻结基线 `bench/perf_vs_c_baseline.json` ← 实跑生成（`--update`）
      本次实跑（两趟 × min-of-5，与 `perf_vs_c.py` 同一条测量链路）
      逐项 `Δratio = (Q/C)_本次 / (Q/C)_基线 − 1`
      阈值（与 PERF-R2-V562 §1.6 对齐，**两趟漂移 p90 + 同趟横向比值**）：
        |Δratio| < 10%           → OK（噪声内）
        10% ≤ Δratio < 20%       → 存疑 → **自动单项复测**（再跑两趟，复测优先）
          · 复测 Δ < 10%         → OK（回落为噪声）
          · 复测 10–20%          → 存疑（不 fail；`--fail-suspect` 才 fail）
          · 复测 Δ ≥ 20% 且稳定  → 真实回归 FAIL
        Δratio ≥ 20%             → 真实回归 FAIL（同样先复测；复测优先于两趟值）
        负向 ≤ −10%              → 改善（列出，不 fail）
      复测的合并规则：复测是"同一协议再加两趟"，所以按 min-of-(主+复测) 合并
        （Q、C 各自取最小，漂移取全部趟的 max/min−1），而不是把复测值单独当结论。
        这样复测的抖动**只会让估计更接近干净状态、不会反过来制造假红**；
        真实回归在主跑与复测里都 ≥ 门限，合并后仍然是 ≥ 门限。
      µs 级保护：基线 C < 0.5 ms 的项（task-4 点名"微秒级不要读比值"）与基线
        漂移 > noise-cap 的项，FAIL 门限抬到 50%（`--micro-fail-over`），
        避免 0.5 ms 以下的负载被共享机状态差出 ±20% 时误判；仍报存疑。
      硬失败（与噪声无关，fail-fast，退出码 2）：
        基线被篡改（integrity sha256 不符）/ 缺项 / 编译失败 / 本次校验和与
        冻结基线不一致
      环境不兼容（退出码 3，SKIP）：CPU / 平台 / 核数 / gcc 口径与冻结基线
        不同 —— 拿另一台机器的基线比没有意义，按 `bench_gate.py` 的既有约定
        「宁可 SKIP，也不要制造假红」记 SKIP，并提示在参考机上 `--update` 重冻。
      产物体积：qlmc 生成的 ELF 逐项体积较基线增长超过 `--size-threshold`%，
        或合计体积增长超过 `--size-total-threshold`% → FAIL。
      噪声闸（SKIP，不是 PASS）：起跑 loadavg > `--max-load`，或本次两趟漂移
        p90 > `--noise-cap`（20%）→ 这份数据不可判定，退出码 3 交给上层记 SKIP。

为什么是独立脚本，而不是给 `perf_vs_c.py` 加 `--baseline / --fail-over`
    1. **职责不同**：`perf_vs_c.py` 是"出报告 + 探向量化缺口"的测量/分析工具
       （1354 行，报告的每一节都被历史报告引用）；门禁是**判据**，要能被单独
       review、单独冻结口径，失败输出必须是「项名 + 判定 + 复测证据」。
       把判据塞进测量脚本，改报告模板就会改门禁行为。
    2. **零侵入**：`perf_vs_c.py` 一行不改，历史报告（V562-PERF / PERF-BASELINE）
       可逐字复现；门禁通过 subprocess 调它，只读它落盘的 `summary.json`。
    3. **可离线复判**：`--summary FILE` 直接判一份已有 `summary.json`（自检、复判、
       CI 存档用），不必重跑 15 分钟；判据因此能用合成用例自测（`--self-test`）。
    4. **gate_all 接入是独立一行**（`--perf` opt-in）：默认 24 项逐字节不变。

用法
    # 常态判定（两趟 78 项，约 15–22 分钟；对冻结基线逐项判）
    python3 tools/dev/perf_gate.py

    # 重冻基线（改了基准 / 换了机器 / 有意接受一次性能回退之后；见 docs/reports/PERF-GATE.md）
    python3 tools/dev/perf_gate.py --update

    # 只判子集（自检 / 定位；不要求 78 项齐全）
    python3 tools/dev/perf_gate.py --only b47_bitcount b85_count_ones

    # 离线复判（不测量，读已有 summary.json）
    python3 tools/dev/perf_gate.py --summary build/perf_gate/summary.json

    # 复用上次两趟结果重判（不重跑基准）
    python3 tools/dev/perf_gate.py --reuse

    # gate_all 的 opt-in 入口（默认 24 项不变；加 --perf 为 25 项）
    python3 tools/dev/gate_all.py --perf
    python3 tools/dev/gate_all.py --only perf --perf

    # 判据自测（合成用例，不跑基准，<1s）
    python3 tools/dev/perf_gate.py --self-test

退出码
    0 = PASS（全部项在噪声带内或更好）
    1 = FAIL（真实回归 / 产物体积回归；标准输出与 --json 均列出项名）
    2 = fail-fast（基线缺失 / 被篡改 / 口径不兼容 / 缺项 / 编译失败 / 校验和不一致）
    3 = SKIP（负载或漂移 p90 超出噪声闸，本次数据不可判定；**不算 PASS**）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PERF_VS_C = os.path.join(ROOT, "tools", "dev", "perf_vs_c.py")
DEFAULT_BASELINE = os.path.join(ROOT, "bench", "perf_vs_c_baseline.json")
DEFAULT_OUT = os.path.join(ROOT, "build", "perf_gate")

SCHEMA = 1
TOOL = "tools/dev/perf_gate.py"
EXPECTED_BENCHES = 78

PASS, FAIL, FATAL, SKIP = 0, 1, 2, 3
VERDICT_NAME = {PASS: "PASS", FAIL: "FAIL", FATAL: "FATAL", SKIP: "SKIP"}

# 与 task-4 对齐的默认阈值；基线文件里也记一份（只作口径留痕，不反过来改 CLI）
DEFAULTS = {
    "noise_floor": 10.0,     # <10% 噪声内
    "fail_over": 20.0,       # ≥20% 真实回归
    "noise_cap": 20.0,       # 两趟漂移 p90 / 单项漂移超过它 → 数据不可判
    "micro_c_ns": 500000,    # 基线 C < 0.5 ms 的项：FAIL 门限抬到 micro_fail_over
    "micro_fail_over": 50.0,
    "size_threshold": 10.0,  # 单个 qlm 产物体积增长
    "size_total_threshold": 10.0,  # 78 项产物合计体积增长
    "max_load": 8.0,         # 起跑 1 分钟 loadavg 上限（0 = 关闭）
}

# 机器/工具链口径：这些变了，冻结基线就不再可比（fail-fast，必须 --update）
ENV_STRICT_KEYS = ("system", "machine", "cpu", "nproc", "gcc", "cc_cmd")


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def md5_file(path):
    try:
        h = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def pct(values, q):
    """线性插值分位数（与 perf_vs_c.py 同式）；空列表返回 0。"""
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return float(s[int(k)])
    return s[lo] * (hi - k) + s[hi] * (k - lo)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def rel(path):
    try:
        r = os.path.relpath(path, ROOT)
    except ValueError:
        return path
    return r if not r.startswith("..") else path


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_ratio(v):
    if v is None:
        return "—"
    return f"{v:.2f}×" if v < 10 else f"{v:.1f}×"


def fmt_pct(v, signed=False):
    if v is None:
        return "—"
    return f"{v * 100:+.1f}%" if signed else f"{v * 100:.1f}%"


def canonical_sha256(payload):
    """基线 body（除 integrity 自身）的规范化 sha256：篡改任何数字都会变。"""
    body = {k: v for k, v in payload.items() if k != "integrity"}
    blob = json.dumps(body, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


# ---------------------------------------------------------------------------
# 基线文件（读取 + 完整性校验 + 生成）
# ---------------------------------------------------------------------------
def read_baseline(path):
    """读基线并做 fail-fast 校验；返回 (doc, error)。"""
    if not os.path.isfile(path):
        return None, (f"找不到冻结基线 {rel(path)}；先在有代表性的空载窗口跑 "
                      f"`python3 tools/dev/perf_gate.py --update` 生成")
    try:
        doc = load_json(path)
    except (OSError, ValueError) as exc:
        return None, f"基线不可读/不是合法 JSON：{exc}"
    if not isinstance(doc, dict):
        return None, "基线顶层不是对象"
    if doc.get("schema") != SCHEMA or doc.get("tool") != TOOL:
        return None, (f"基线 schema/tool 不符：schema={doc.get('schema')!r} "
                      f"tool={doc.get('tool')!r}（期望 {SCHEMA} / {TOOL}）")
    integ = doc.get("integrity") or {}
    want = integ.get("sha256")
    got = canonical_sha256(doc)
    if not want:
        return None, "基线缺 integrity.sha256（被手改过或由旧版脚本生成）"
    if want != got:
        return None, ("基线校验和不符：integrity.sha256="
                      f"{str(want)[:16]}… ≠ 实际 {got[:16]}…（文件被改过；"
                      "重新 `--update` 或回退改动）")
    rows = doc.get("rows")
    if not isinstance(rows, dict) or not rows:
        return None, "基线没有 rows"
    for bench, rec in rows.items():
        if not isinstance(rec, dict):
            return None, f"基线行 {bench} 不是对象"
        for key in ("ratio", "ratio_pass", "drift", "checksum", "q_pass", "c_pass"):
            if key not in rec:
                return None, f"基线行 {bench} 缺字段 {key}"
    alg = doc.get("algorithmic")
    if alg is not None:
        if not isinstance(alg, dict):
            return None, "基线 algorithmic 字段不是对象"
        unknown = [k for k in alg if k not in rows]
        if unknown:
            return None, ("基线 algorithmic 引用了不存在的基准："
                          + ", ".join(sorted(unknown)[:5]))
    return doc, ""


def row_checksum(row):
    """一次测量行的校验和（同趟两语言 / 跨趟全等由 perf_vs_c 保证）。"""
    pp = row.get("per_pass") or {}
    for key in ("1", 1):
        cell = (pp.get(key) or {}).get("quelmara") or {}
        if cell.get("checksum"):
            return cell["checksum"]
    return None


def pass_cells(row):
    """返回 {pass_no: {"q": cell, "c": cell}}（键统一成字符串）。"""
    pp = row.get("per_pass") or {}
    out = {}
    for key, val in pp.items():
        try:
            n = int(key)
        except (TypeError, ValueError):
            continue
        out[str(n)] = {"q": (val or {}).get("quelmara") or {},
                       "c": (val or {}).get("c") or {}}
    return out


def merge_runs(*rows):
    """把若干次运行（主跑 + 复测）按同一协议合并：min-of-全部趟。

    复测不是"另一个结论"，而是"同一测量再加两趟"：Q、C 各自在所有趟里取最小，
    漂移取全部趟比值的 max/min−1。这样复测只会让比值估计更接近干净状态
    （min 单调不增），不会因为复测本身抖到高位而反过来制造假红。
    """
    q_all, c_all, ratios = [], [], []
    for row in rows:
        if not row:
            continue
        for _n, cell in sorted(pass_cells(row).items()):
            q = cell["q"].get("ns")
            c = cell["c"].get("ns")
            if isinstance(q, int) and isinstance(c, int) and q > 0 and c > 0:
                q_all.append(q)
                c_all.append(c)
                ratios.append(q / c)
    if not q_all:
        return None
    return {
        "ratio": min(q_all) / min(c_all),
        "drift": (max(ratios) / min(ratios) - 1.0) if len(ratios) > 1 else 0.0,
        "ratio_pass": {str(i + 1): r for i, r in enumerate(ratios)},
        "passes": len(ratios),
    }


def make_baseline_row(row, q_size=None, c_size=None, algorithmic=False):
    """把一次 perf_vs_c 的 row 折成冻结基线的一行（两趟原始值全保留）。"""
    cells = pass_cells(row)
    q_pass, c_pass = {}, {}
    for n in sorted(cells):
        qc, cc = cells[n]["q"], cells[n]["c"]
        q_pass[n] = {"best_ns": qc.get("ns"), "rounds_ns": list(qc.get("rounds") or []),
                     "checksum": qc.get("checksum")}
        c_pass[n] = {"best_ns": cc.get("ns"), "rounds_ns": list(cc.get("rounds") or []),
                     "checksum": cc.get("checksum")}
    return {
        "ratio": row.get("ratio"),
        "ratio_pass": {str(k): v for k, v in (row.get("ratio_pass") or {}).items()},
        "drift": row.get("drift"),
        "q_min_ns": row.get("q_ns"),
        "c_min_ns": row.get("c_ns"),
        "q_pass": q_pass,
        "c_pass": c_pass,
        "checksum": row_checksum(row),
        "rep_spread": row.get("rep_spread"),
        "q_artifact_bytes": q_size,
        "c_artifact_bytes": c_size,
        "algorithmic": bool(algorithmic),
    }


def compute_noise(rows):
    """两趟漂移 / 单趟轮内离散度的分布（噪声标尺，与 perf_vs_c 报告第四节同式）。"""
    drifts = [r["drift"] for r in rows if r.get("drift") is not None]
    spreads = [r["rep_spread"] for r in rows if r.get("rep_spread") is not None]
    out = {"n": len(rows)}
    if drifts:
        out.update({
            "drift_median": pct(drifts, 0.5),
            "drift_p90": pct(drifts, 0.9),
            "drift_max": max(drifts),
            "drift_n": len(drifts),
        })
    if spreads:
        out.update({
            "rep_spread_median": pct(spreads, 0.5),
            "rep_spread_p90": pct(spreads, 0.9),
            "rep_spread_max": max(spreads),
        })
    return out


def artifact_sizes(summary, bench):
    """本次 qlm/c 产物字节数：取 pass1/build（没有就 pass2/build）的产物文件。"""
    for p in (summary.get("passes") or []):
        json_path = p.get("json") or ""
        bdir = os.path.join(os.path.dirname(json_path), "build")
        for suffix in ("", ".exe"):
            q = os.path.join(bdir, "qlm_" + bench + suffix)
            if os.path.isfile(q):
                c = os.path.join(bdir, "c_" + bench + suffix)
                return os.path.getsize(q), (os.path.getsize(c)
                                            if os.path.isfile(c) else None)
    return None, None


def make_baseline(summary, baseline_path, args, summary_path):
    """从一次实跑 summary 生成冻结基线 dict（含 integrity）。"""
    env = dict(summary.get("env") or {})
    qlmc = env.get("qlmc_path") or ""
    env["qlmc_md5"] = md5_file(qlmc) if qlmc and os.path.isfile(qlmc) else None
    rows_in = {r["bench"]: r for r in (summary.get("rows") or [])}
    # algorithmic 项（run.py::ALGORITHMIC）照样冻结原始值，但只用于校验和/
    # 编译/退出码核对；比值不进中位/几何/噪声/回归判定（见 judge）。
    algorithmic = {str(k): str(v)
                   for k, v in (summary.get("algorithmic") or {}).items()}
    rows_out = {}
    for bench, row in rows_in.items():
        if not row.get("valid"):
            continue
        q_size, c_size = artifact_sizes(summary, bench)
        rows_out[bench] = make_baseline_row(
            row, q_size, c_size, algorithmic=bench in algorithmic)
    noise = compute_noise([r for b, r in rows_in.items()
                           if r.get("valid") and b not in algorithmic])
    q_total = sum(r["q_artifact_bytes"] or 0 for r in rows_out.values())
    c_total = sum(r["c_artifact_bytes"] or 0 for r in rows_out.values())
    doc = {
        "schema": SCHEMA,
        "tool": TOOL,
        "generated_at": now_iso(),
        "comment": ("冻结的性能回归基线：由 `perf_gate.py --update` 从一次实跑生成，"
                    "禁止手改（integrity.sha256 覆盖除 integrity 外的全部字段）。"
                    "判定口径见 docs/reports/PERF-GATE.md。"),
        "env": env,
        "algorithmic": algorithmic,
        "protocol": {
            "measurement": "tools/dev/perf_vs_c.py（bench/speed/run.py --langs quelmara c）",
            "passes": int(getattr(args, "passes", 2)),
            "reps": int(getattr(args, "reps", 5)),
            "aggregate": ("每趟取 min-of-reps；合并值 = 两趟各自最小值再取最小"
                          "（Q 与 C 各自取）；ratio = 合并 Q / 合并 C"),
            "c_compiler": env.get("cc_cmd") or "gcc -O2",
            "bounds_check": "关（bench/speed/run.py 默认口径，与 C 公平）",
            "vec_probe": 0,
        },
        "thresholds": dict(DEFAULTS),
        "noise": noise,
        "artifacts": {"q_total_bytes": q_total, "c_total_bytes": c_total,
                      "n_with_size": sum(1 for r in rows_out.values()
                                         if r.get("q_artifact_bytes"))},
        "provenance": {
            "summary_path": rel(summary_path) if summary_path else None,
            "summary_sha256": (sha256_file(summary_path)
                               if summary_path and os.path.isfile(summary_path) else None),
            "results_sha256": [sha256_file(p.get("json") or "")
                               for p in (summary.get("passes") or [])],
            "pass_elapsed_s": [p.get("elapsed") for p in (summary.get("passes") or [])],
        },
        "rows": rows_out,
    }
    doc["integrity"] = {
        "algo": "sha256",
        "scope": "canonical JSON of all fields except integrity (sort_keys, no spaces)",
        "sha256": canonical_sha256(doc),
    }
    return doc


# ---------------------------------------------------------------------------
# 测量（调 perf_vs_c.py，读它落盘的 summary.json）
# ---------------------------------------------------------------------------
def read_summary(path):
    try:
        data = load_json(path)
    except (OSError, ValueError) as exc:
        return None, f"读不到/解析不了 {path}：{exc}"
    if not isinstance(data.get("rows"), list):
        return None, f"{path} 没有 rows 数组"
    return data, ""


def resolve_qlmc(args, summary=None):
    if getattr(args, "qlmc", None):
        return os.path.abspath(args.qlmc)
    if summary:
        p = (summary.get("env") or {}).get("qlmc_path")
        if p and os.path.isfile(p):
            return p
    return os.path.join(ROOT, "build", "qlmc.exe")


def invoke_perf_vs_c(args, out_dir, report_path, passes, only, reuse, qlmc):
    """跑一趟 perf_vs_c.py；返回 (rc, summary, 错误说明)。"""
    os.makedirs(out_dir, exist_ok=True)
    cmd = [sys.executable, PERF_VS_C,
           "--out", out_dir,
           "--report", report_path,
           "--passes", str(passes),
           "--reps", str(args.reps),
           "--vec-probe", "0",
           "--qlmc", qlmc,
           "--cc", args.cc,
           "--pass-timeout", str(args.pass_timeout),
           "--timeout", str(args.timeout)]
    if reuse:
        cmd.append("--reuse")
    if only:
        cmd += ["--only", *only]
    print(f"[perf_gate] 测量：{' '.join(cmd)}", flush=True)
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              timeout=args.pass_timeout * passes + 600)
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        rc, out, err = 124, (exc.stdout if isinstance(exc.stdout, str) else ""), (
            f"perf_vs_c 超时（{args.pass_timeout * passes + 600:.0f}s）")
    except OSError as exc:
        rc, out, err = 127, "", str(exc)
    elapsed = time.time() - t0
    print(f"[perf_gate] 测量结束 rc={rc} 用时 {elapsed:.1f}s", flush=True)
    summary_path = os.path.join(out_dir, "summary.json")
    summary, err2 = read_summary(summary_path) if os.path.isfile(summary_path) else (
        None, f"{rel(summary_path)} 不存在")
    if rc != 0 and summary is None:
        tail = ((err or "") + "\n" + (out or "")).strip()[-600:]
        return rc, None, f"perf_vs_c 退出码 {rc} 且没有 summary.json：{tail}"
    return rc, summary, err2


def run_retest(args, bench, qlmc, base_ratio):
    """单项复测：只跑这一项，再两趟 × min-of-reps；返回 (row, note)。"""
    out_dir = os.path.join(args.out, "retest", bench)
    report = os.path.join(out_dir, "RETEST.md")
    rc, summary, err = invoke_perf_vs_c(args, out_dir, report,
                                        args.retest_passes, [bench], False, qlmc)
    rows = {r["bench"]: r for r in (summary or {}).get("rows") or []}
    row = rows.get(bench)
    if rc != 0 or row is None or not row.get("valid"):
        reason = "" if row is None else "；".join(row.get("reasons") or [])
        return None, (f"复测失败 rc={rc}：{reason or err or '没有该基准的结果'}")
    return row, ""


# ---------------------------------------------------------------------------
# 判据（纯函数：输入基线 + 一次 summary + 阈值，输出逐项判定；可被 --self-test 驱动）
# ---------------------------------------------------------------------------
def env_compat(cur_env, base_env, strict=ENV_STRICT_KEYS):
    issues = []
    for key in strict:
        a = str((base_env or {}).get(key))
        b = str((cur_env or {}).get(key))
        if a != b:
            issues.append(f"{key}: 基线 {a!r} ≠ 本次 {b!r}")
    return issues


def verdict_for(delta, unstable, retest, args, fail_over=None):
    """单项最终判定。delta/retest 都是小数（0.12 = +12%）。

    返回 (verdict, note)。verdict ∈ ok / improved / suspect / fail / undecided。
    retest: None（没复测）或 {"delta":..., "drift":..., "passes":..., "retest_delta":...}
    fail_over: 该项的 FAIL 门限（%）；微秒级项由调用方抬到 50，防噪声假红。
    """
    floor = args.noise_floor / 100.0
    over = (args.fail_over if fail_over is None else fail_over) / 100.0
    cap = args.noise_cap / 100.0
    if delta <= -floor:
        return "improved", "改善（≥10% 更快）"
    if delta < floor:
        if unstable and delta > 0:
            return "ok", "噪声内（单项漂移 > 20%，但 Δ 未过噪声带）"
        return "ok", "噪声内"
    # 正向且 ≥ noise_floor：需要复测（除非 --no-retest）
    if retest is None:
        if delta >= over:
            return "fail", f"真实回归（Δ {fmt_pct(delta, True)} ≥ {args.fail_over:.0f}%，未复测）"
        return "suspect", (f"存疑（Δ {fmt_pct(delta, True)} 在 {args.noise_floor:.0f}–"
                           f"{args.fail_over:.0f}% 带内，未复测）")
    rdelta = retest["delta"]
    rdrift = retest.get("drift") or 0.0
    rtdelta = retest.get("retest_delta")
    passes = retest.get("passes")
    tag = (f"主跑 Δ {fmt_pct(delta, True)}；复测合并 {passes} 趟后 Δ "
           f"{fmt_pct(rdelta, True)}（合并漂移 {fmt_pct(rdrift)}）")
    if rdelta >= over:
        if rdrift <= cap:
            return "fail", f"真实回归（{tag} ≥ {fail_over or args.fail_over:.0f}%）"
        return "undecided", (f"未决（复测 Δ {fmt_pct(rdelta, True)} 但复测漂移 "
                             f"{fmt_pct(rdrift)} > {args.noise_cap:.0f}%）")
    if rdelta >= floor:
        if getattr(args, "fail_suspect", False):
            return "fail", (f"真实回归（--fail-suspect：{tag} ≥ "
                            f"{args.noise_floor:.0f}%）")
        return "suspect", (f"存疑（{tag}，仍在 {args.noise_floor:.0f}–"
                           f"{fail_over or args.fail_over:.0f}% 带内）")
    extra = (f"；单看复测 Δ {fmt_pct(rtdelta, True)}" if rtdelta is not None else "")
    return "ok", f"复测回落为噪声（{tag}{extra}）"


def judge(baseline, summary, args, retest_fn=None):
    """核心判据。返回 dict：verdict/code/hard_errors/env_reasons/items/counts/noise..."""
    base_rows = baseline["rows"]
    base_env = baseline.get("env") or {}
    cur_rows = {r.get("bench"): r for r in (summary.get("rows") or [])}
    cur_env = summary.get("env") or {}
    only = list(args.only) if getattr(args, "only", None) else None

    if only:
        expected = [b for b in base_rows if b in set(only)]
        for b in only:
            if b not in base_rows:
                return {"code": FATAL,
                        "hard_errors": [f"--only {b}：冻结基线里没有这一项"
                                        f"（先 --update 生成全量基线）"]}
    else:
        expected = list(base_rows)

    # algorithmic 项：v5.65.3 起 b3/b77 的源码复杂度被 binrec DP 化改变
    # （O(2^n)→O(n)），Q/C 比值不再度量跨语言代码生成差距。集合来源两处：
    # 冻结基线的 `algorithmic`（权威）与本次 summary 的 `algorithmic`（向前兼容，
    # 例如旧基线 + 新 perf_vs_c 时仍能正确排除）。这类项**只**校验和/编译/退出码。
    algorithmic = {}
    for mapping in (baseline.get("algorithmic") or {},
                    summary.get("algorithmic") or {}):
        if isinstance(mapping, dict):
            for key, reason in mapping.items():
                algorithmic.setdefault(str(key), str(reason))
    compared_expected = [b for b in expected if b not in algorithmic]
    alg_expected = [b for b in expected if b in algorithmic]

    hard = []
    # 1) 环境/口径不兼容 → 另一台机器的基线没有可比性（记 SKIP，不判回归）
    env_issues = env_compat(cur_env, base_env)
    # 2) 缺项 / 新项 / 无效行 / 校验和
    if not only:
        for b in cur_rows:
            if b not in base_rows:
                hard.append(f"缺项：本次出现基线未冻结的新基准 {b}（先 --update）")
    for b in expected:
        row = cur_rows.get(b)
        if row is None:
            hard.append(f"缺项：{b} 没有出现在本次结果里")
            continue
        if not row.get("valid"):
            reasons = "；".join(str(x) for x in (row.get("reasons") or []))
            hard.append(f"{b} 无效（编译失败/缺项/校验和不一致）：{reasons[:200] or '未知'}")
            continue
        ck = row_checksum(row)
        bck = base_rows[b].get("checksum")
        if ck != bck:
            hard.append(f"{b} 校验和与冻结基线不一致：基线 {bck!r} vs 本次 {ck!r}"
                        f"（输出语义变了；先回退或 --update 基线）")
    if hard:
        return {"code": FATAL, "hard_errors": hard, "env_reasons": []}
    if env_issues:
        cur_noise = compute_noise([cur_rows[b] for b in compared_expected])
        zero = {"total": len(expected), "ok": 0, "improved": 0, "suspect": 0,
                "fail": 0, "undecided": 0, "size_fail": 0, "retested": 0,
                "algorithmic": len(alg_expected), "env_noisy": 1}
        return {
            "code": SKIP, "hard_errors": [],
            "env_reasons": ["测量环境与冻结基线不兼容（换机器/换 gcc 口径须在参考机上"
                            "--update 重冻）：" + "；".join(env_issues)],
            "env_note": "环境不兼容：本次不判回归",
            "counts": zero, "items": [], "fails": [], "size_fails": [],
            "size": {"cur_total": 0, "base_total": 0, "n": 0, "total_grow": None,
                     "total_fail": False},
            "noise_cur": cur_noise, "noise_base": baseline.get("noise") or {},
            "cur_env": cur_env, "base_env": base_env,
        }

    # 3) 噪声标尺（两趟漂移 p90）—— task-4 的阈值标定就来自它。
    #    algorithmic 项不参与噪声统计：它们的 Q 侧是 ns 级、C 侧仍是递归，
    #    两趟比值漂移必然巨大，混进来会把全表噪声闸直接顶穿。
    cur_noise = compute_noise([cur_rows[b] for b in compared_expected])
    base_noise = baseline.get("noise") or {}
    env_reasons = []
    if only:
        env_reasons_note = "子集运行：噪声标尺只反映被选中项"
    else:
        env_reasons_note = ""
    start_load = ((cur_env.get("loadavg_start") or [0.0])[0])
    if args.max_load and start_load > args.max_load:
        env_reasons.append(f"起跑 loadavg {start_load:.2f} > --max-load {args.max_load:.1f}")
    if cur_noise.get("drift_p90", 0.0) > args.noise_cap / 100.0:
        env_reasons.append(f"本次两趟漂移 p90 {fmt_pct(cur_noise['drift_p90'])} > "
                           f"--noise-cap {args.noise_cap:.0f}%")

    cap = args.noise_cap / 100.0
    floor = args.noise_floor / 100.0
    over = args.fail_over / 100.0
    items, candidates, alg_items = [], [], []
    for b in expected:
        br, cr = base_rows[b], cur_rows[b]
        cur_drift = cr.get("drift") or 0.0
        base_drift = br.get("drift") or 0.0
        unstable = cur_drift > cap or base_drift > cap
        q_size, _ = artifact_sizes(summary, b)
        base_size = br.get("q_artifact_bytes")
        if b in algorithmic:
            item = {"bench": b, "base_ratio": br["ratio"],
                    "cur_ratio": cr["ratio"], "delta": None,
                    "cur_drift": cur_drift, "base_drift": base_drift,
                    "unstable": False, "retest": None, "fail_over": None,
                    "size_delta": None, "q_size": q_size,
                    "base_size": base_size, "algorithmic": True,
                    "verdict": "algorithmic",
                    "note": (algorithmic.get(b)
                             or "algorithmic：Q/C 比值无跨语言意义")
                            + "；仅校验和/编译/退出码，不参与 Δratio/统计"}
            alg_items.append(item)
            items.append(item)
            continue
        # 微秒级项（基线 C < 0.5 ms）与基线漂移 > noise-cap 的项：FAIL 门限抬到 50%。
        # task-4 已明确"微秒级项目不要读比值"；但 b33 那种 +348% 仍要能判红，
        # 所以抬门限而不是豁免（50% 远高于这类项的 ±20% 状态噪声，又低于真回归量级）。
        fail_over_eff = args.fail_over
        base_c_ns = br.get("c_min_ns") or 0
        if (base_c_ns and base_c_ns < args.micro_c_ns) or base_drift > cap:
            fail_over_eff = max(fail_over_eff, args.micro_fail_over)
        delta = cr["ratio"] / br["ratio"] - 1.0
        size_delta = (q_size / base_size - 1.0) if (q_size and base_size) else None
        item = {"bench": b, "base_ratio": br["ratio"], "cur_ratio": cr["ratio"],
                "delta": delta, "cur_drift": cur_drift, "base_drift": base_drift,
                "unstable": unstable, "retest": None,
                "fail_over": fail_over_eff,
                "size_delta": size_delta, "q_size": q_size,
                "base_size": base_size}
        if delta >= floor:
            candidates.append(item)
        else:
            item["verdict"], item["note"] = verdict_for(
                delta, unstable, None, args, fail_over_eff)
            items.append(item)

    # 4) 候选（Δ ≥ 10%）逐项复测（复测优先于两趟值）
    for item in candidates:
        b = item["bench"]
        if getattr(args, "no_retest", False) or retest_fn is None:
            item["verdict"], item["note"] = verdict_for(item["delta"],
                                                        item["unstable"], None, args,
                                                        item["fail_over"])
        else:
            print(f"[perf_gate] 复测 {b}：两趟 Δ {fmt_pct(item['delta'], True)}"
                  f"（漂移 {fmt_pct(item['cur_drift'])}，基线漂移 "
                  f"{fmt_pct(item['base_drift'])}）…", flush=True)
            row, note = retest_fn(b, item["base_ratio"])
            if row is None:
                return {"code": FATAL,
                        "hard_errors": [f"{b} 单项复测失败：{note}"],
                        "env_reasons": []}
            ck = row_checksum(row)
            if ck != base_rows[b].get("checksum"):
                return {"code": FATAL,
                        "hard_errors": [f"{b} 复测校验和与基线不一致：基线 "
                                        f"{base_rows[b].get('checksum')!r} vs 复测 {ck!r}"],
                        "env_reasons": []}
            rdelta = row["ratio"] / item["base_ratio"] - 1.0
            rdrift = row.get("drift") or 0.0
            merged = merge_runs(cur_rows[b], row)
            if merged is None:      # 复测没有任何有效轮次（理论上前面已拦）
                return {"code": FATAL,
                        "hard_errors": [f"{b} 复测没有有效测量轮次"],
                        "env_reasons": []}
            # 合并口径（min-of-(主+复测)）才是最终判定量；单看复测的 delta 只作证据。
            item["retest"] = {
                "ratio": row["ratio"],          # 单看复测的比值
                "delta": merged["ratio"] / item["base_ratio"] - 1.0,   # 合并后 Δ
                "drift": merged["drift"],                              # 合并后漂移
                "passes": merged["passes"],
                "ratio_pass": merged["ratio_pass"],
                "retest_delta": rdelta,         # 单看复测的 Δ
                "retest_drift": rdrift,
            }
            item["verdict"], item["note"] = verdict_for(
                item["delta"], item["unstable"], item["retest"], args,
                item["fail_over"])
        items.append(item)
    items.sort(key=lambda it: expected.index(it["bench"]))

    # 5) 产物体积
    size_fails = []
    cur_total = base_total = 0
    n_size = 0
    for item in items:
        b = item["bench"]
        base_size = item["base_size"]
        q_size = item["q_size"]
        if base_size:
            base_total += base_size
        if q_size:
            cur_total += q_size
        # algorithmic 项只做校验和/编译/退出码检查，产物体积不参与门禁判定
        # （DP 化正是"代码变少"的一类；对它判体积增长没有意义）。
        if item.get("algorithmic"):
            item["size_fail"] = False
            continue
        if q_size and base_size:
            n_size += 1
            if item["size_delta"] > args.size_threshold / 100.0:
                size_fails.append({"bench": b, "base": base_size, "now": q_size,
                                   "delta": item["size_delta"]})
                item["size_fail"] = True
        else:
            item["size_fail"] = False
    total_grow = (cur_total / base_total - 1.0) if (base_total and cur_total) else None
    total_size_fail = bool(total_grow is not None and cur_total and base_total
                           and total_grow > args.size_total_threshold / 100.0)

    fails = [it for it in items if it["verdict"] == "fail"]
    undecided = [it for it in items if it["verdict"] == "undecided"]
    suspects = [it for it in items if it["verdict"] == "suspect"]
    improved = [it for it in items if it["verdict"] == "improved"]
    oks = [it for it in items if it["verdict"] == "ok"]

    counts = {"total": len(items), "ok": len(oks), "improved": len(improved),
              "suspect": len(suspects), "fail": len(fails),
              "undecided": len(undecided), "size_fail": len(size_fails),
              "algorithmic": len(alg_items),
              "retested": sum(1 for it in items if it.get("retest")),
              "env_noisy": 1 if env_reasons else 0}

    if fails or size_fails:
        code = FAIL
    elif env_reasons or undecided:
        code = SKIP
    else:
        code = PASS

    return {
        "code": code,
        "hard_errors": [],
        "env_reasons": env_reasons,
        "env_note": env_reasons_note,
        "counts": counts,
        "items": items,
        "algorithmic": alg_items,
        "fails": fails,
        "size_fails": size_fails,
        "size": {"cur_total": cur_total, "base_total": base_total,
                 "n": n_size, "total_grow": total_grow,
                 "total_fail": total_size_fail},
        "noise_cur": cur_noise,
        "noise_base": base_noise,
        "cur_env": cur_env,
        "base_env": base_env,
    }


# ---------------------------------------------------------------------------
# 输出（stdout + markdown 运行报告）
# ---------------------------------------------------------------------------
def interesting_items(result):
    """stdout 要列出的项：fail/undecided/suspect 全列，improved 最多 20 个。"""
    out = []
    for key in ("fail", "undecided", "suspect"):
        out += [it for it in result["items"] if it["verdict"] == key]
    imp = [it for it in result["items"] if it["verdict"] == "improved"]
    out += sorted(imp, key=lambda it: it["delta"])[:20]
    return out


def item_line(it, args):
    bits = [f"{it['verdict'].upper():<9} {it['bench']:<20}",
            f"基线 {fmt_ratio(it['base_ratio'])} → 本次 {fmt_ratio(it['cur_ratio'])}",
            f"Δ {fmt_pct(it['delta'], True)}",
            f"漂移 本次 {fmt_pct(it['cur_drift'])} / 基线 {fmt_pct(it['base_drift'])}"]
    if it.get("retest"):
        rt = it["retest"]
        bits.append(f"复测合并 Δ {fmt_pct(rt['delta'], True)}"
                    f"（漂移 {fmt_pct(rt['drift'])}，{rt['passes']} 趟）")
    if it.get("size_delta") is not None:
        bits.append(f"体积 {it['size_delta'] * 100:+.2f}%")
    return "  ".join(bits) + f"  → {it['note']}"


def print_result(result, baseline, baseline_path, args):
    cur_env = result["cur_env"]
    base_env = result["base_env"]
    cur_sha = cur_env.get("qlmc_sha256") or "?"
    base_sha = base_env.get("qlmc_sha256") or "?"
    same_qlmc = cur_sha == base_sha
    print()
    print(f"== Quelmara 性能回归门禁（{len(baseline['rows'])} 项 vs C） ==")
    print(f"  基线：{rel(baseline_path)}（{len(baseline['rows'])} 项，"
          f"生成 {baseline.get('generated_at', '?')}）")
    print(f"        qlmc sha256 {base_sha[:16]}…  md5 {base_env.get('qlmc_md5') or '—'}")
    print(f"  本次：qlmc sha256 {cur_sha[:16]}…"
          f"（{'与基线同一份编译器' if same_qlmc else '编译器已更新'}）")
    print(f"        基线 gcc：{base_env.get('gcc')}；本次 gcc：{cur_env.get('gcc')}")
    cur_noise = result["noise_cur"]
    base_noise = result["noise_base"]
    print(f"  噪声：本次两趟漂移 中位 {fmt_pct(cur_noise.get('drift_median'))} / "
          f"p90 {fmt_pct(cur_noise.get('drift_p90'))} / "
          f"最大 {fmt_pct(cur_noise.get('drift_max'))}；"
          f"基线 p90 {fmt_pct(base_noise.get('drift_p90'))}")
    print(f"  阈值：噪声带 <{args.noise_floor:.0f}% · 存疑 {args.noise_floor:.0f}–"
          f"{args.fail_over:.0f}% · 真实回归 ≥{args.fail_over:.0f}% · "
          f"噪声闸 p90 ≤{args.noise_cap:.0f}% · 体积 ≤{args.size_threshold:.0f}%/项")
    listed = interesting_items(result)
    if listed:
        print("  逐项（非 OK 项 + 改善）：")
        for it in listed:
            print("    " + item_line(it, args))
    alg = result.get("algorithmic") or []
    if alg:
        print("  排除（algorithmic，仅校验和/编译/退出码，不参与 Δratio/中位/几何）：")
        for it in alg:
            print(f"    {it['bench']:<20} 基线 {fmt_ratio(it['base_ratio'])} → "
                  f"本次 {fmt_ratio(it['cur_ratio'])}（参考值）→ {it['note']}")
    size = result["size"]
    if size["n"]:
        grow = size["total_grow"]
        print(f"  体积：qlm ELF 合计 {size['cur_total']:,} B（基线 {size['base_total']:,} B，"
              f"Δ {(grow * 100) if grow is not None else 0:+.2f}%），"
              f"逐项超阈值 {len(result['size_fails'])} 项")
    c = result["counts"]
    print(f"  判定：OK {c['ok']} 项、改善 {c['improved']} 项、存疑 {c['suspect']} 项、"
          f"真实回归 {c['fail']} 项、未决 {c['undecided']} 项、"
          f"体积回归 {c['size_fail']} 项、复测 {c['retested']} 项、"
          f"algorithmic {c.get('algorithmic', 0)} 项")
    for msg in result.get("env_reasons") or []:
        print(f"  [噪声闸] {msg}")
    if size["total_fail"]:
        print(f"  [体积] 合计体积增长 {size['total_grow'] * 100:+.2f}% 超过 "
              f"--size-total-threshold {args.size_total_threshold:.0f}%")
    for sf in result["size_fails"]:
        print(f"  [体积] {sf['bench']}：{sf['base']} B → {sf['now']} B"
              f"（{sf['delta'] * 100:+.1f}%）")

    code = result["code"]
    if code == FAIL:
        names = " ".join(it["bench"] for it in result["fails"])
        if names:
            print(f"  → 真实回归项：{names}")
        if result["size_fails"]:
            print("  → 体积回归项：" + " ".join(sf["bench"] for sf in result["size_fails"]))
    print(f"PERF_GATE: {VERDICT_NAME[code]}")
    print(f"PERF_GATE_DETAIL: total={c['total']} ok={c['ok']} improved={c['improved']} "
          f"suspect={c['suspect']} fail={c['fail']} undecided={c['undecided']} "
          f"size_fail={c['size_fail']} retested={c['retested']} "
          f"algorithmic={c.get('algorithmic', 0)} "
          f"env_noisy={c['env_noisy']}")
    print(f"[perf_gate] 退出码 {code}（{VERDICT_NAME[code]}）", flush=True)


def render_run_md(result, baseline, baseline_path, summary, args, summary_path):
    L = []
    add = L.append
    add("# PERF-GATE 运行报告（perf_gate.py）\n")
    add(f"- 生成时间（UTC）：`{now_iso()}`")
    add(f"- 结论：**{VERDICT_NAME[result['code']]}**（退出码 {result['code']}）")
    add(f"- 冻结基线：`{rel(baseline_path)}`（生成 {baseline.get('generated_at')}，"
        f"{len(baseline['rows'])} 项）")
    add(f"- 本次测量：`{rel(summary_path)}`"
        f"（{args.passes} 趟 × min-of-{args.reps}"
        + (f"，子集 {' '.join(args.only)}" if args.only else "") + "）")
    add("")
    add("## 逐项判定（非 OK 项 + 改善）\n")
    listed = interesting_items(result)
    if not listed:
        add("全部项在噪声带内（|Δratio| < "
            f"{args.noise_floor:.0f}%）。")
    else:
        add("| 判定 | 基准 | 基线 Q/C | 本次 Q/C | Δratio | 本次漂移 | 基线漂移 | "
            "复测合并 Δ | 合并漂移 | 体积 Δ | 说明 |")
        add("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for it in listed:
            rt = it.get("retest") or {}
            sd = it.get("size_delta")
            add(f"| {it['verdict']} | `{it['bench']}` | {fmt_ratio(it['base_ratio'])} | "
                f"{fmt_ratio(it['cur_ratio'])} | {fmt_pct(it['delta'], True)} | "
                f"{fmt_pct(it['cur_drift'])} | {fmt_pct(it['base_drift'])} | "
                f"{fmt_pct(rt['delta'], True) if rt else '—'} | "
                f"{fmt_pct(rt['drift']) if rt else '—'} | "
                f"{(f'{sd * 100:+.1f}%') if sd is not None else '—'} | "
                f"{it['note']} |")
    add("")
    alg = result.get("algorithmic") or []
    if alg:
        add("## 排除项（algorithmic：Q/C 比值无跨语言意义）\n")
        add("这些项**只**做编译 / 运行 / 两侧 stdout 校验和 / 退出码检查；"
            "不参与 Δratio、中位、几何、体积与回归判定。基线/本次 Q/C 仅作参考。\n")
        add("| 基准 | 基线 Q/C | 本次 Q/C（参考） | 排除理由 |")
        add("|---|---:|---:|---|")
        for it in alg:
            add(f"| `{it['bench']}` | {fmt_ratio(it['base_ratio'])} | "
                f"{fmt_ratio(it['cur_ratio'])} | {it['note']} |")
        add("")
    add("## 环境与噪声\n")
    ce, be = result["cur_env"], result["base_env"]
    add(f"- 机器：`{ce.get('system')} {ce.get('machine')}` / CPU `{ce.get('cpu')}` / "
        f"{ce.get('nproc')} 核 / {ce.get('mem_mb')} MB")
    add(f"- 本次 qlmc：sha256 `{ce.get('qlmc_sha256')}`，{ce.get('qlmc_size')} B；"
        f"gcc `{ce.get('gcc')}`；负载起点 `{ce.get('loadavg_start')}`")
    add(f"- 基线 qlmc：sha256 `{be.get('qlmc_sha256')}`，md5 `{be.get('qlmc_md5')}`，"
        f"{be.get('qlmc_size')} B；gcc `{be.get('gcc')}`；负载起点 `{be.get('loadavg_start')}`")
    cn, bn = result["noise_cur"], result["noise_base"]
    add(f"- 本次两趟漂移：中位 {fmt_pct(cn.get('drift_median'))}、p90 "
        f"{fmt_pct(cn.get('drift_p90'))}、最大 {fmt_pct(cn.get('drift_max'))}")
    add(f"- 基线两趟漂移：中位 {fmt_pct(bn.get('drift_median'))}、p90 "
        f"{fmt_pct(bn.get('drift_p90'))}、最大 {fmt_pct(bn.get('drift_max'))}")
    add("")
    add("## 全表\n")
    add("| 基准 | 判定 | 基线 Q/C | 本次 Q/C | Δratio | 本次漂移 | 基线漂移 | 体积 Δ | 说明 |")
    add("|---|---|---:|---:|---:|---:|---:|---:|---|")
    for it in result["items"]:
        sd = it.get("size_delta")
        delta_cell = (fmt_pct(it["delta"], True)
                      if it.get("delta") is not None else "—（algorithmic）")
        add(f"| `{it['bench']}` | {it['verdict']} | {fmt_ratio(it['base_ratio'])} | "
            f"{fmt_ratio(it['cur_ratio'])} | {delta_cell} | "
            f"{fmt_pct(it['cur_drift'])} | {fmt_pct(it['base_drift'])} | "
            f"{(f'{sd * 100:+.1f}%') if sd is not None else '—'} | {it['note']} |")
    add("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baseline", default=DEFAULT_BASELINE,
                    help=f"冻结基线 JSON（默认 {rel(DEFAULT_BASELINE)}）")
    ap.add_argument("--update", action="store_true",
                    help="把本次实跑写成新的冻结基线（必须是全量 78 项、低噪声窗口）")
    ap.add_argument("--force", action="store_true",
                    help="--update 时忽略负载/漂移闸（不推荐；报告里要写明）")
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help=f"测量产物目录（默认 {rel(DEFAULT_OUT)}）")
    ap.add_argument("--report", default=None,
                    help="本次运行报告（默认 <out>/PERF-GATE-RUN.md）")
    ap.add_argument("--summary", default=None,
                    help="离线复判：直接读这份 perf_vs_c summary.json，不测量")
    ap.add_argument("--reuse", action="store_true",
                    help="不重跑基准，复用 <out>/pass*/results.json 重判")
    ap.add_argument("--only", nargs="*", default=None,
                    help="只判这些基准（子集；不要求 78 项齐全）")
    ap.add_argument("--passes", type=int, default=2, help="主测量趟数（默认 2）")
    ap.add_argument("--retest-passes", type=int, default=2,
                    help="存疑项单项复测的趟数（默认 2）")
    ap.add_argument("--reps", type=int, default=5, help="每趟每项重复次数（默认 5）")
    ap.add_argument("--timeout", type=float, default=300.0,
                    help="单次基准运行超时秒（默认 300）")
    ap.add_argument("--pass-timeout", type=float, default=1800.0,
                    help="单趟总超时秒（默认 1800）")
    ap.add_argument("--qlmc", default=None,
                    help="qlmc.exe 路径（默认 build/qlmc.exe；--summary/--reuse 时沿用 summary 记录）")
    ap.add_argument("--cc", default="gcc -O2", help="C 编译器命令（默认 'gcc -O2'）")
    ap.add_argument("--fail-over", type=float, default=DEFAULTS["fail_over"],
                    help="真实回归阈值 %%（默认 20）")
    ap.add_argument("--noise-floor", type=float, default=DEFAULTS["noise_floor"],
                    help="噪声带下限 %%（默认 10；低于它不判回归）")
    ap.add_argument("--noise-cap", type=float, default=DEFAULTS["noise_cap"],
                    help="噪声闸：两趟漂移 p90 超过它 → SKIP（默认 20）")
    ap.add_argument("--micro-c-ns", type=int, default=DEFAULTS["micro_c_ns"],
                    help="微秒级项：基线 C 小于该纳秒数时 FAIL 门限抬到 "
                         "--micro-fail-over（默认 500000 = 0.5 ms）")
    ap.add_argument("--micro-fail-over", type=float,
                    default=DEFAULTS["micro_fail_over"],
                    help="微秒级项 / 基线高漂移项的 FAIL 门限 %%（默认 50）")
    ap.add_argument("--size-threshold", type=float, default=DEFAULTS["size_threshold"],
                    help="单个 qlm 产物体积增长阈值 %%（默认 10；0 = 关）")
    ap.add_argument("--size-total-threshold", type=float,
                    default=DEFAULTS["size_total_threshold"],
                    help="产物合计体积增长阈值 %%（默认 10）")
    ap.add_argument("--max-load", type=float, default=DEFAULTS["max_load"],
                    help="起跑 loadavg 上限（默认 8.0；0 = 关）")
    ap.add_argument("--no-retest", action="store_true",
                    help="不做单项复测（10–20%% 直接记存疑；≥20%% 直接 FAIL）")
    ap.add_argument("--fail-suspect", action="store_true",
                    help="复测后仍 ≥ noise-floor 的存疑项也判 FAIL（严格模式）")
    ap.add_argument("--json", action="store_true", help="stdout 输出机器可读 JSON")
    ap.add_argument("--json-out", default=None, help="另存 JSON 到该路径")
    ap.add_argument("--self-test", action="store_true",
                    help="判据自测：合成基线/测量，逐条验证判定（不跑基准）")
    args = ap.parse_args(argv)
    args.out = os.path.abspath(args.out)
    args.baseline = os.path.abspath(args.baseline)
    args.report = (os.path.abspath(args.report) if args.report
                   else os.path.join(args.out, "PERF-GATE-RUN.md"))
    if args.only is not None and not args.only:
        args.only = None
    return args


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = parse_args(argv)
    if args.self_test:
        return self_test()

    # ---- --update：实跑 → 写冻结基线 ----
    if args.update:
        return update_baseline(args)

    # ---- 取本次 summary ----
    summary = None
    summary_path = None
    qlmc = None
    if args.summary:
        summary_path = os.path.abspath(args.summary)
        summary, err = read_summary(summary_path)
        if summary is None:
            print(f"[perf_gate] FAIL-FAST：{err}")
            print("PERF_GATE: FATAL")
            return FATAL
        qlmc = resolve_qlmc(args, summary)
        if args.only:
            print("[perf_gate] 注意：--summary 与 --only 同用，只判 --only 列出的项")
    else:
        # 预检负载：空载/负载不满足 → SKIP，不白白烧 15 分钟
        if args.max_load and not args.reuse:
            try:
                la = os.getloadavg()[0]
            except OSError:
                la = 0.0
            if la > args.max_load:
                print(f"[perf_gate] SKIP：起跑 loadavg {la:.2f} > --max-load "
                      f"{args.max_load:.1f}（负载不满足，本次不测不判）")
                print("PERF_GATE: SKIP")
                print("PERF_GATE_DETAIL: total=0 ok=0 improved=0 suspect=0 fail=0 "
                      "undecided=0 size_fail=0 retested=0 env_noisy=1")
                return SKIP
        if args.reuse:
            reuse_summary, _ = (read_summary(os.path.join(args.out, "summary.json"))
                                if os.path.isfile(os.path.join(args.out, "summary.json"))
                                else (None, ""))
            qlmc = resolve_qlmc(args, reuse_summary)
        else:
            qlmc = resolve_qlmc(args, None)
            if not os.path.isfile(qlmc):
                print(f"[perf_gate] FAIL-FAST：找不到 qlmc {qlmc}（先自举；或 --qlmc 指定）")
                print("PERF_GATE: FATAL")
                return FATAL
        qlmc = os.path.abspath(qlmc)
        rc, summary, err = invoke_perf_vs_c(
            args, args.out, os.path.join(args.out, "PERF-VS-C.md"),
            args.passes, args.only, args.reuse, qlmc)
        summary_path = os.path.join(args.out, "summary.json")
        if summary is None:
            print(f"[perf_gate] FAIL-FAST：{err}")
            print("PERF_GATE: FATAL")
            return FATAL
        # perf_vs_c 退出码 1 = 有缺项/编译失败/校验和不一致。逐项原因在 rows 里，
        # 下面 judge 会把它当硬失败并列出项名（fail-fast，退出码 2）。
        if rc != 0:
            print(f"[perf_gate] perf_vs_c rc={rc}：按 fail-fast 处理（缺项/编译失败/"
                  f"校验和不一致不参与性能判定）")

    # ---- 基线 ----
    baseline, err = read_baseline(args.baseline)
    if baseline is None:
        print(f"[perf_gate] FAIL-FAST：{err}")
        print("PERF_GATE: FATAL")
        return FATAL

    # ---- 判据 ----
    retest_fn = None
    if not getattr(args, "no_retest", False):
        retest_qlmc = qlmc or resolve_qlmc(args, summary)

        def retest_fn(bench, base_ratio):
            return run_retest(args, bench, retest_qlmc, base_ratio)

    result = judge(baseline, summary, args, retest_fn)
    if result["code"] == FATAL:
        print("[perf_gate] FAIL-FAST（硬失败，不做性能判定）：")
        for msg in result["hard_errors"]:
            print(f"  - {msg}")
        print("PERF_GATE: FATAL")
        return FATAL

    # ---- 运行报告 ----
    try:
        os.makedirs(os.path.dirname(args.report), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(render_run_md(result, baseline, args.baseline, summary, args,
                                  summary_path or args.out))
    except OSError as exc:
        print(f"[perf_gate] 写运行报告失败（忽略）：{exc}")

    payload = {
        "tool": TOOL, "schema": SCHEMA, "generated_at": now_iso(),
        "verdict": VERDICT_NAME[result["code"]], "exit_code": result["code"],
        "baseline": rel(args.baseline), "summary": rel(summary_path or ""),
        "only": args.only,
        "thresholds": {"fail_over_pct": args.fail_over,
                       "noise_floor_pct": args.noise_floor,
                       "noise_cap_pct": args.noise_cap,
                       "size_threshold_pct": args.size_threshold,
                       "size_total_threshold_pct": args.size_total_threshold,
                       "max_load": args.max_load},
        "counts": result["counts"], "noise": result["noise_cur"],
        "base_noise": result["noise_base"],
        "env": result["cur_env"], "base_env": result["base_env"],
        "size": result["size"],
        "algorithmic": {it["bench"]: it["note"]
                        for it in result.get("algorithmic") or []},
        "env_reasons": result["env_reasons"],
        "env_note": result.get("env_note", ""),
        "items": [{"bench": it["bench"], "verdict": it["verdict"],
                   "base_ratio": it["base_ratio"], "cur_ratio": it["cur_ratio"],
                   "algorithmic": bool(it.get("algorithmic")),
                   "delta_pct": (it["delta"] * 100.0
                                 if it.get("delta") is not None else None),
                   "cur_drift_pct": it["cur_drift"] * 100.0,
                   "base_drift_pct": it["base_drift"] * 100.0,
                   "retest": ({"merged_delta_pct": it["retest"]["delta"] * 100.0,
                               "merged_drift_pct": it["retest"]["drift"] * 100.0,
                               "merged_passes": it["retest"]["passes"],
                               "retest_only_delta_pct":
                                   it["retest"].get("retest_delta", 0.0) * 100.0,
                               "retest_only_drift_pct":
                                   it["retest"].get("retest_drift", 0.0) * 100.0}
                              if it.get("retest") else None),
                   "fail_over_pct": it.get("fail_over"),
                   "size_delta_pct": (it["size_delta"] * 100.0
                                      if it.get("size_delta") is not None else None),
                   "note": it["note"]}
                  for it in result["items"]
                  if it["verdict"] != "ok" or it.get("retest")],
        "size_fails": result["size_fails"],
    }
    if args.json_out:
        write_json(args.json_out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_result(result, baseline, args.baseline, args)
        if os.path.isfile(args.report):
            print(f"[perf_gate] 运行报告：{rel(args.report)}")
    return result["code"]


def update_baseline(args):
    """实跑 → 校验（全量/无失败/低噪声）→ 写冻结基线。"""
    if args.only:
        print("[perf_gate] FAIL-FAST：--update 必须基于全量 78 项；--only 子集不能冻结基线")
        return FATAL
    if args.summary:
        summary_path = os.path.abspath(args.summary)
        summary, err = read_summary(summary_path)
        qlmc = resolve_qlmc(args, summary)
    else:
        if args.max_load and not args.reuse:
            try:
                la = os.getloadavg()[0]
            except OSError:
                la = 0.0
            if la > args.max_load and not args.force:
                print(f"[perf_gate] FAIL-FAST：起跑 loadavg {la:.2f} > --max-load "
                      f"{args.max_load:.1f}；冻结基线必须在低负载窗口生成（--force 才忽略）")
                return FATAL
        qlmc = resolve_qlmc(args, None)
        if not os.path.isfile(qlmc):
            print(f"[perf_gate] FAIL-FAST：找不到 qlmc {qlmc}（先自举；或 --qlmc 指定）")
            return FATAL
        qlmc = os.path.abspath(qlmc)
        rc, summary, err = invoke_perf_vs_c(
            args, args.out, os.path.join(args.out, "PERF-VS-C.md"),
            args.passes, None, args.reuse, qlmc)
        summary_path = os.path.join(args.out, "summary.json")
        if summary is None:
            print(f"[perf_gate] FAIL-FAST：{err}")
            return FATAL
    if summary is None:
        print("[perf_gate] FAIL-FAST：读不到 summary")
        return FATAL

    rows = {r["bench"]: r for r in (summary.get("rows") or [])}
    bad = [r for r in rows.values() if not r.get("valid")]
    if bad or len(rows) != EXPECTED_BENCHES:
        print(f"[perf_gate] FAIL-FAST：--update 需要全量且全部有效（现有 {len(rows)} 项，"
              f"无效 {len(bad)} 项）")
        for r in bad[:8]:
            print(f"  - {r['bench']}：{'；'.join(r.get('reasons') or [])[:160]}")
        return FATAL
    algorithmic = (summary.get("algorithmic") or {})
    noise = compute_noise([r for b, r in rows.items()
                           if r.get("valid") and b not in algorithmic])
    start_load = ((summary.get("env") or {}).get("loadavg_start") or [0.0])[0]
    reasons = []
    if args.max_load and start_load > args.max_load:
        reasons.append(f"起跑 loadavg {start_load:.2f} > {args.max_load:.1f}")
    if noise.get("drift_p90", 0.0) > args.noise_cap / 100.0:
        reasons.append(f"两趟漂移 p90 {fmt_pct(noise['drift_p90'])} > "
                       f"{args.noise_cap:.0f}%")
    if reasons and not args.force:
        print("[perf_gate] FAIL-FAST：本次测量噪声不满足冻结条件：" + "；".join(reasons))
        print("            换低负载窗口重跑，或 --force 接受（报告里要写明）")
        return FATAL
    if reasons:
        print("[perf_gate] 警告：--force 忽略噪声闸：" + "；".join(reasons))

    doc = make_baseline(summary, args.baseline, args, summary_path)
    write_json(args.baseline, doc)
    print(f"[perf_gate] 冻结基线已写入：{rel(args.baseline)}")
    print(f"  项数 {len(doc['rows'])}；qlmc sha256 {doc['env'].get('qlmc_sha256')} "
          f"(md5 {doc['env'].get('qlmc_md5')})")
    print(f"  algorithmic（不计比值）{len(doc.get('algorithmic') or {})} 项："
          + (", ".join(doc.get('algorithmic') or {}) or "—")
          + "（只冻结原始值/校验和，不参与判定）")
    print(f"  两趟漂移 中位 {fmt_pct(noise.get('drift_median'))} / p90 "
          f"{fmt_pct(noise.get('drift_p90'))} / 最大 {fmt_pct(noise.get('drift_max'))}")
    print(f"  比值中位 {fmt_ratio(summary['summary'].get('median'))}、"
          f"几何均值 {fmt_ratio(summary['summary'].get('geomean'))}；"
          f"qlm 产物合计 {doc['artifacts']['q_total_bytes']:,} B")
    print(f"  integrity sha256 {doc['integrity']['sha256'][:16]}…")
    return PASS


# ---------------------------------------------------------------------------
# 判据自测（合成数据；CI 可跑，<1s）
# ---------------------------------------------------------------------------
def _synth_env(**over):
    env = {
        "git": {"commit": "0" * 40, "short": "00000000", "branch": "master",
                "subject": "synthetic", "dirty": ""},
        "system": "Linux", "kernel": "k", "machine": "x86_64",
        "cpu": "Synthetic CPU", "nproc": 8, "mem_mb": 8192,
        "python": "3.x", "qlmc_path": "/nonexistent/qlmc.exe",
        "qlmc_sha256": "a" * 64, "qlmc_size": 1, "wine": "wine-0",
        "cc_cmd": "gcc -O2", "cc_path": "/usr/bin/gcc", "gcc": "gcc 15",
        "loadavg_start": [0.5, 0.5, 0.5],
    }
    env.update(over)
    return env


def _synth_row(bench, ratio, drift=0.0, checksum="1", c_ns=10_000_000,
               q_size=None):
    # ratio 就是合并比值（两趟取 min 之后），drift 是两趟漂移：
    # 趟1 比值 = ratio，趟2 比值 = ratio*(1+drift) → 合并 = ratio、漂移 = drift。
    q1 = int(round(c_ns * ratio))
    q2 = int(round(q1 * (1 + drift)))
    qmin = min(q1, q2)
    passes = {"1": (q1, c_ns), "2": (q2, c_ns)}
    per_pass = {}
    for n, (q, c) in passes.items():
        per_pass[n] = {
            "quelmara": {"status": "ok", "ns": q, "checksum": checksum,
                         "error": "", "rounds": [q] * 5},
            "c": {"status": "ok", "ns": c, "checksum": checksum,
                  "error": "", "rounds": [c] * 5},
            "validation": "cross_language_pass", "load_error": "",
        }
    return {
        "bench": bench, "desc": bench, "per_pass": per_pass, "valid": True,
        "reasons": [], "ratio": qmin / c_ns, "q_ns": qmin, "c_ns": c_ns,
        "q_ms": qmin / 1e6, "c_ms": c_ns / 1e6,
        "ratio_pass": {"1": q1 / c_ns, "2": q2 / c_ns},
        "drift": (max(q1 / c_ns, q2 / c_ns) / min(q1 / c_ns, q2 / c_ns) - 1.0),
        "rep_spread": 0.01, "probe": None, "comparable": True, "nc_reason": "",
    }


def _synth_summary(rows, env=None, passes=2, algorithmic=None):
    rows = list(rows)
    return {
        "generated_at": now_iso(), "env": env or _synth_env(),
        "args": {"passes": passes, "reps": 5},
        "algorithmic": dict(algorithmic or {}),
        "expected_benches": EXPECTED_BENCHES,
        "passes": [{"n": i + 1, "rc": 0, "elapsed": 1.0,
                    "json": f"/tmp/nonexistent/pass{i + 1}/results.json",
                    "log": f"/tmp/nonexistent/pass{i + 1}/run.log"}
                   for i in range(passes)],
        "summary": {"n": len(rows),
                    "median": pct([r["ratio"] for r in rows], 0.5) if rows else 0},
        "probe": {}, "rows": rows,
    }


def _synth_baseline(rows, env=None, noise_rows=None, size=None,
                    algorithmic=None):
    """用与 --update 同一套 make_baseline_row 构造基线（含 integrity）。"""
    env = env or _synth_env()
    size = size or {}
    algorithmic = dict(algorithmic or {})
    rows_out = {}
    for r in rows:
        b = r["bench"]
        q = size.get(b)
        rows_out[b] = make_baseline_row(r, q, None, algorithmic=b in algorithmic)
    noise = compute_noise(noise_rows if noise_rows is not None else
                          [r for r in rows if r["bench"] not in algorithmic])
    doc = {
        "schema": SCHEMA, "tool": TOOL, "generated_at": now_iso(),
        "comment": "synthetic", "env": env,
        "algorithmic": algorithmic,
        "protocol": {"passes": 2, "reps": 5},
        "thresholds": dict(DEFAULTS), "noise": noise,
        "artifacts": {"q_total_bytes": sum(size.values()) if size else 0},
        "provenance": {}, "rows": rows_out,
    }
    doc["integrity"] = {"algo": "sha256", "sha256": canonical_sha256(doc)}
    return doc


def _synth_args(**over):
    ns = argparse.Namespace(
        only=None, fail_over=20.0, noise_floor=10.0, noise_cap=20.0,
        micro_c_ns=500000, micro_fail_over=50.0,
        size_threshold=10.0, size_total_threshold=10.0, max_load=8.0,
        no_retest=True, retest_passes=2, fail_suspect=False, passes=2, reps=5)
    for k, v in over.items():
        setattr(ns, k, v)
    return ns


def self_test():
    """合成判据自测：每条断言都对应一个门禁必须做对的决定。"""
    print("=== perf_gate 判据自测（合成数据，不跑基准）===")
    ok = bad = 0

    def check(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}  {detail}")

    def setup(base_spec, cur_spec, size=None, base_size=None, env_cur=None,
              env_base=None, **argkw):
        base_rows = [_synth_row(b, r, d) for b, r, d in base_spec]
        cur_rows = [_synth_row(b, r, d) for b, r, d in cur_spec]
        base = _synth_baseline(base_rows, env=env_base, size=base_size)
        env = env_cur or _synth_env()
        return base, _synth_summary(cur_rows, env=env), _synth_args(**argkw)

    # 1) 全 OK → PASS
    base, summ, args = setup([("a", 1.0, 0.01), ("b", 0.8, 0.02)],
                             [("a", 1.03, 0.01), ("b", 0.83, 0.02)])
    r = judge(base, summ, args)
    check("全 OK → PASS 退出码 0", r["code"] == PASS and r["counts"]["ok"] == 2,
          r.get("hard_errors") or r["counts"])

    # 2) 稳定项 +30% → FAIL 且指出项名
    base, summ, args = setup([("a", 1.0, 0.01), ("b", 1.0, 0.01)],
                             [("a", 1.30, 0.01), ("b", 1.0, 0.01)], no_retest=True)
    r = judge(base, summ, args)
    check("+30% → FAIL 且点名 a",
          r["code"] == FAIL and [it["bench"] for it in r["fails"]] == ["a"],
          r["code"])

    # 3) 10–20% 存疑：复测回落到 5% → OK（PASS）
    def retest_ok(bench, base_ratio):
        return _synth_row(bench, 1.0 * 1.05, 0.01), ""
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.15, 0.01)],
                             no_retest=False)
    r = judge(base, summ, args, retest_ok)
    check("Δ+15% → 复测 +5% → OK（不 fail）",
          r["code"] == PASS and r["items"][0]["verdict"] == "ok",
          (r["code"], r["items"][0]["verdict"]))

    # 4) 10–20% 存疑：复测仍 15% → 默认 SUSPECT（不 fail）；--fail-suspect 才 fail
    def retest_15(bench, base_ratio):
        return _synth_row(bench, 1.15, 0.01), ""
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.15, 0.01)],
                             no_retest=False)
    r = judge(base, summ, args, retest_15)
    check("Δ+15% → 复测 +15% → 存疑不 fail（默认口径）",
          r["code"] == PASS and r["items"][0]["verdict"] == "suspect",
          (r["code"], r["items"][0]["verdict"]))
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.15, 0.01)],
                             no_retest=False, fail_suspect=True)
    r = judge(base, summ, args, retest_15)
    check("同上 + --fail-suspect → FAIL",
          r["code"] == FAIL and r["fails"][0]["bench"] == "a", r["code"])

    # 5) 复测按 min-of-(主+复测) 合并：复测的抖动只会拉低估计，不会制造假红
    def retest_25(bench, base_ratio):
        return _synth_row(bench, 1.25, 0.01), ""
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.12, 0.01)],
                             no_retest=False)
    r = judge(base, summ, args, retest_25)
    check("主跑 +12% / 复测 +25% → 合并 +12% → 存疑（复测不抬高）",
          r["code"] == PASS and r["items"][0]["verdict"] == "suspect",
          (r["code"], r["items"][0]["verdict"]))
    # 5b) 主跑与复测都 ≥20% → 合并仍 ≥20% → FAIL（这才是真实回归）
    def retest_30(bench, base_ratio):
        return _synth_row(bench, 1.30, 0.01), ""
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.25, 0.01)],
                             no_retest=False)
    r = judge(base, summ, args, retest_30)
    check("主跑 +25% / 复测 +30% → 合并 +25% → FAIL",
          r["code"] == FAIL and r["fails"][0]["bench"] == "a", r["code"])

    # 6) 主跑高漂移（40%）+ 复测稳定：合并漂移仍 40% → 未决 SKIP（不误红）
    def retest_stable_30(bench, base_ratio):
        return _synth_row(bench, 1.30, 0.03), ""
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.30, 0.40)],
                             no_retest=False)
    r = judge(base, summ, args, retest_stable_30)
    check("主跑漂移 40% + 复测稳定 → 合并漂移仍高 → UNDECIDED SKIP",
          r["code"] == SKIP and r["counts"]["undecided"] == 1, r["code"])

    # 7) 高漂移 + 复测仍高漂移 → 未决 → SKIP（不假绿也不误红）
    def retest_noisy_30(bench, base_ratio):
        return _synth_row(bench, 1.30, 0.40), ""
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.30, 0.40)],
                             no_retest=False)
    r = judge(base, summ, args, retest_noisy_30)
    check("复测仍高漂移 → UNDECIDED → SKIP 退出码 3",
          r["code"] == SKIP and r["counts"]["undecided"] == 1, r["code"])

    # 7b) µs 级项（基线 C < 0.5 ms）：+30% 只记存疑（task-4：微秒级不要读比值）；
    #     但 +60% 仍要判红（b33 那种量级不能被豁免）
    def micro_case(cur_ratio):
        base_rows = [_synth_row("m", 1.0, 0.01, c_ns=400_000)]
        cur_rows = [_synth_row("m", cur_ratio, 0.01, c_ns=400_000)]
        base = _synth_baseline(base_rows)
        return base, _synth_summary(cur_rows), _synth_args(no_retest=True)

    base, summ, args = micro_case(1.30)
    r = judge(base, summ, args)
    check("µs 级项 +30% → 存疑（不误红）",
          r["code"] == PASS and r["items"][0]["verdict"] == "suspect",
          (r["code"], r["items"][0]["verdict"]))
    base, summ, args = micro_case(1.60)
    r = judge(base, summ, args)
    check("µs 级项 +60% → FAIL（真回归量级仍判红）",
          r["code"] == FAIL and r["fails"][0]["bench"] == "m", r["code"])

    # 8) 改善 −30% → improved，PASS
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 0.70, 0.01)])
    r = judge(base, summ, args)
    check("−30% → 改善（不 fail）",
          r["code"] == PASS and r["items"][0]["verdict"] == "improved", r["code"])

    # 9) 缺项 → FATAL
    base, summ, args = setup([("a", 1.0, 0.01), ("b", 1.0, 0.01)],
                             [("a", 1.0, 0.01)])
    r = judge(base, summ, args)
    check("缺项 → FATAL 且点名 b",
          r["code"] == FATAL and any("缺项：b" in m for m in r["hard_errors"]),
          r.get("hard_errors"))

    # 10) 校验和不一致 → FATAL
    base_rows = [_synth_row("a", 1.0, 0.01)]
    base = _synth_baseline(base_rows)
    summ = _synth_summary([_synth_row("a", 1.0, 0.01, checksum="2")])
    r = judge(base, summ, _synth_args())
    check("校验和不一致 → FATAL",
          r["code"] == FATAL and any("校验和" in m for m in r["hard_errors"]),
          r.get("hard_errors"))

    # 11) 基线完整性：改一个比值 → integrity 不符
    base = _synth_baseline([_synth_row("a", 1.0, 0.01)])
    tampered = json.loads(json.dumps(base))
    tampered["rows"]["a"]["ratio"] = 0.5
    check("篡改基线 → canonical sha256 变",
          canonical_sha256(tampered) != base["integrity"]["sha256"])

    # 12) 环境不兼容（CPU 变了）→ SKIP（不拿另一台机器的基线判红，也不假绿）
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.0, 0.01)],
                             env_cur=_synth_env(cpu="Another CPU"))
    r = judge(base, summ, args)
    check("CPU 变了 → SKIP（环境不兼容，不判红）",
          r["code"] == SKIP and any("环境与冻结基线不兼容" in m
                                    for m in r["env_reasons"]),
          (r["code"], r.get("env_reasons")))

    # 13) 起跑负载超限 → SKIP（不假绿）
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.0, 0.01)],
                             env_cur=_synth_env(loadavg_start=[12.0, 9.0, 8.0]))
    r = judge(base, summ, args)
    check("loadavg 12 > max-load 8 → SKIP",
          r["code"] == SKIP and r["counts"]["env_noisy"] == 1, r["code"])

    # 14) 本次漂移 p90 超 20% → SKIP
    base, summ, args = setup([("a", 1.0, 0.01), ("b", 1.0, 0.01), ("c", 1.0, 0.01)],
                             [("a", 1.0, 0.30), ("b", 1.0, 0.30), ("c", 1.0, 0.30)])
    r = judge(base, summ, args)
    check("两趟漂移 p90 30% > noise-cap → SKIP",
          r["code"] == SKIP and r["counts"]["env_noisy"] == 1, r["code"])

    # 15) 产物体积 +20% → FAIL 且点名
    base, summ, args = setup([("a", 1.0, 0.01)], [("a", 1.0, 0.01)],
                             base_size={"a": 1000},
                             env_cur=None)
    # 在 summary 的 pass json 目录里造假产物不方便；直接改 judge 结果的输入：
    # 用临时目录放 pass1/build/qlm_a 文件，让 artifact_sizes 读得到。
    with tempfile.TemporaryDirectory(prefix="perf_gate_selftest_") as td:
        bdir = os.path.join(td, "pass1", "build")
        os.makedirs(bdir)
        with open(os.path.join(bdir, "qlm_a"), "wb") as f:
            f.write(b"x" * 1200)
        summ["passes"][0]["json"] = os.path.join(td, "pass1", "results.json")
        r = judge(base, summ, args)
    check("产物 +20% → FAIL 且点名 a",
          r["code"] == FAIL and [sf["bench"] for sf in r["size_fails"]] == ["a"],
          (r["code"], r["size_fails"]))

    # 16) 子集（--only）：只判选中项，缺别的项不算缺项
    base, summ, args = setup([("a", 1.0, 0.01), ("b", 1.0, 0.01)],
                             [("a", 1.0, 0.01)], only=["a"])
    r = judge(base, summ, args)
    check("--only a（只跑 1 项）→ PASS",
          r["code"] == PASS and r["counts"]["total"] == 1, r["code"])

    # 17) 新基准未冻结 → FATAL
    base, summ, args = setup([("a", 1.0, 0.01)],
                             [("a", 1.0, 0.01), ("new", 1.0, 0.01)])
    r = judge(base, summ, args)
    check("出现基线未冻结的新基准 → FATAL",
          r["code"] == FATAL and any("缺项：本次出现基线未冻结" in m
                                     for m in r["hard_errors"]),
          r.get("hard_errors"))

    # 18) algorithmic 项（b3/b77 形状）：Q/C 巨幅变化不判改善、不进统计，
    #     但仍做编译/校验和/退出码检查。
    algo = {"b3_recursion": "binrec c==1 DP 化：O(2^n)→O(n)"}
    base_rows = [_synth_row("b3_recursion", 2.0, 0.02, checksum="7"),
                 _synth_row("a", 1.0, 0.01)]
    cur_rows = [_synth_row("b3_recursion", 0.001, 0.02, checksum="7"),
                _synth_row("a", 1.01, 0.01)]
    base = _synth_baseline(base_rows, algorithmic=algo)
    summ = _synth_summary(cur_rows, algorithmic=algo)
    r = judge(base, summ, _synth_args())
    alg_item = next(it for it in r["items"] if it["bench"] == "b3_recursion")
    check("algorithmic −99.95% → 不判 improved、不参与统计、总项数仍计入",
          r["code"] == PASS and r["counts"]["algorithmic"] == 1
          and r["counts"]["improved"] == 0 and r["counts"]["total"] == 2
          and alg_item["verdict"] == "algorithmic" and alg_item["delta"] is None,
          (r["code"], r["counts"], alg_item["verdict"]))
    check("基线记录 algorithmic 元数据（顶层 + 行标记）",
          base.get("algorithmic", {}).get("b3_recursion")
          and base["rows"]["b3_recursion"].get("algorithmic") is True,
          base.get("algorithmic"))

    # 18b) algorithmic 项校验和不一致仍必须 fail-fast（不是性能豁免）
    cur_bad = [_synth_row("b3_recursion", 2.0, 0.02, checksum="8"),
               _synth_row("a", 1.0, 0.01)]
    r = judge(base, _synth_summary(cur_bad, algorithmic=algo), _synth_args())
    check("algorithmic 校验和不一致 → FATAL（仍校验和）",
          r["code"] == FATAL and any("b3_recursion 校验和" in m
                                     for m in r["hard_errors"]),
          r.get("hard_errors"))

    # 18c) algorithmic 项的巨幅两趟漂移不进噪声闸（否则 p90 会被顶穿成 SKIP）
    base_rows = [_synth_row("b3_recursion", 2.0, 5.0, checksum="7"),
                 _synth_row("a", 1.0, 0.01)]
    cur_rows = [_synth_row("b3_recursion", 0.001, 5.0, checksum="7"),
                _synth_row("a", 1.0, 0.01)]
    r = judge(_synth_baseline(base_rows, algorithmic=algo),
              _synth_summary(cur_rows, algorithmic=algo), _synth_args())
    check("algorithmic 漂移 500% 不进噪声闸 → 仍 PASS",
          r["code"] == PASS and r["counts"]["env_noisy"] == 0, r["code"])

    # 18d) --only b3_recursion 仍可单独跑（有效性通过即 PASS）
    base_only = _synth_baseline([_synth_row("b3_recursion", 2.0, 0.02, checksum="7")],
                                algorithmic=algo)
    summ_only = _synth_summary([_synth_row("b3_recursion", 0.001, 0.02, checksum="7")],
                               algorithmic=algo)
    r = judge(base_only, summ_only, _synth_args(only=["b3_recursion"]))
    check("--only b3_recursion（algorithmic）→ PASS 且 total=1",
          r["code"] == PASS and r["counts"]["total"] == 1
          and r["counts"]["algorithmic"] == 1, (r["code"], r["counts"]))

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
