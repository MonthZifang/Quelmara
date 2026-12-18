#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""perf_vs_c.py —— Quelmara(qlmc) vs C 的全量性能基线（78 项，两趟 × min-of-5）。

78 = 76 项原基准 + 2 项非 fib 递归补位（b88_tree_recwalk / b89_grid_recursion，
v5.65.3 起；b3/b77 被 binrec DP 化后需要新的递归线基准）。

为什么要有这个脚本
    "性能追平 C"的第一步不是猜优化，而是一张**可复跑的差距表**。这个脚本
    把 `bench/speed/run.py` 的完整链路（编译 → 校验和 → 进程内计时）跑两趟，
    逐项给出 `quelmara / C` 比值，并把环境、编译器指纹、校验和、噪声一起
    钉进 `docs/reports/PERF-BASELINE.md`。换机器 / 换编译器 / 改完优化后重跑同一条命令，
    就能回答"到底差多少、差在哪"。

口径（与 `bench/speed/run.py` 一致，不另立标准）
    · **两趟**，每趟 `--reps 5`；计时是基准程序自报的**进程内 ns**，每趟取
      5 次最小值。合并值 = 两趟各自最小值再取最小（等价于 min-of-10）：
      分子分母都用各自的最小值，避免把一台噪声机器的抖动算进比值。
    · **校验和门禁**：同一趟里 quelmara 与 C 的输出必须逐字节一致；两趟之间
      也必须一致。不一致 / 编译失败 / 缺失的项**不参与**比值统计，逐项写原因。
    · **algorithmic 项不参与比值统计**：`bench/speed/run.py::ALGORITHMIC` 里登记的
      项（v5.65.3 起 b3_recursion / b77_rec_fib：binrec 把 c==1 fib 形从 O(2^n)
      降成 O(n) DP，Q/C 不再是跨语言代码生成比较）仍然编译、运行、做两侧校验和，
      但**不进** 比值 / 中位 / 几何 / Top-15 / 回归判定。报告会单独列出并给理由；
      `--only b3_recursion` 仍可单独跑（只做有效性 + 原始耗时展示）。
    · **C 侧固定 `gcc -O2`**（不加 `-march`，即编译器默认基线 ISA）；Quelmara
      侧用 `qlmc --target elf` 生成原生 ELF **直接 exec**，只有"用 qlmc 编译"
      这一步走 wine。进程创建成本不计入。
    · 越界检查沿用仓库默认口径：`[build] bounds_check=true` 只写进配置，基准
      构建默认**关**越界检查（与 C/Go 的无检查基线公平比较），详见
      `bench/speed/run.py::_bounds_enabled_for`。
    · `[bench.<id>]` 的 loop_align / heap_mb 等逐基准覆盖由 `run.py` 自动读
      `Quelmara.toml`，本脚本不覆盖它们 —— 量的就是仓库默认配置。
    · **不改编译器 / 基准源码**：本脚本只新增产物（报告 + `build/perf_vs_c/`）。

额外的一列：向量化探测（`--vec-probe N`，默认只探 top-15）
    对差距最大的 N 项，把 C 源码再编一份
    `gcc -O2 -fno-tree-vectorize`，与 `gcc -O2` 背靠背各跑一遍。
    `Δ = 关向量化后的 C 耗时 / 开向量化后的 C 耗时`：
    Δ 明显 > 1 说明该项 C 的速度**依赖自动向量化**，Quelmara 的差距是结构性
    的（标量后端目前补不上）；Δ ≈ 1 则说明差距不在向量化，需要看标量代码
    生成 / 调用约定 / 访存 / 运行时。这是"直接证据"，不是按题分类的猜测。

用法
    # 全量：两趟 × min-of-5，写 build/perf_vs_c/ 与 docs/reports/PERF-BASELINE.md
    python3 tools/dev/perf_vs_c.py

    # 只重出报告，复用上次两趟的 JSON（改报告模板时用，不再跑基准）
    python3 tools/dev/perf_vs_c.py --reuse

    # 子集调试（报告会标注"非全量"）
    python3 tools/dev/perf_vs_c.py --only b1_int b2_float b23_lcs

    # 关掉向量化探测 / 改阈值 / 改趟数
    python3 tools/dev/perf_vs_c.py --vec-probe 0
    python3 tools/dev/perf_vs_c.py --reps 7 --passes 2 --vec-threshold 1.08

退出码
    0 = 两趟都拿到全量结果、全部校验和一致；
    1 = 有缺项 / 编译失败 / 校验和不一致（报告仍会写出来，逐项注明原因）。
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUN_PY = os.path.join(ROOT, "bench", "speed", "run.py")
BENCH_DIR = os.path.join(ROOT, "bench", "speed")
C_DIR = os.path.join(BENCH_DIR, "c")
# 76 项原有 + 2 项非 fib 递归补位（v5.65.3 task-32）。--only 时不做全量核对。
EXPECTED_BENCHES = 78
DEFAULT_OUT = os.path.join(ROOT, "build", "perf_vs_c")
DEFAULT_REPORT = os.path.join(ROOT, "docs/reports/PERF-BASELINE.md")
LANGS = ("quelmara", "c")

# ---------------------------------------------------------------------------
# 源级不可比清单（本表新增的诚实性修正）
#
# 校验和一致只证明"输出相同"，**不证明工作量相同**。下面这些基准的 qlmc 版
# 在源码层改过算法/工作量（C 版仍是朴素写法），因此比值不能解释为编译器差距。
# 只登记**逐行核对过两侧源文件**的项，不按题猜。
#
# v4.313 / task-37（BNORM）：b3_recursion、b77_rec_fib 已在 bnorm 分支恢复成
# 朴素递归（与 C 同形），b10_ackermann 的 C 侧 printf 已移到 T0()/T1() 之外；
# 三项的调用次数与计时协议现在都与 C 一致，因此本清单为空。逐项审计与
# 修改前后校验和见 `docs/reports/BENCH-NORMALIZE-REPORT.md`。
# ---------------------------------------------------------------------------
NOT_COMPARABLE = {}

# ---------------------------------------------------------------------------
# 源级手工补偿的清单（人工逐行核对，仅供读数时提示，不改变比值）。
#
# 这些不是"不能跑"，而是"读的时候要知道 qlmc 这一侧的源码不是 C 那一侧的直译"：
#   · PASSIVE：qlmc 源码手工做了 C 编译器免费给的变换（外提指针/归纳变量/
#     强度削减），比值**偏保守** —— 编译器缺的优化被源码补偿掉了。
#   · ACTIVE：qlmc 源码直接减少工作量（展开/消分支/SWAR/每轮多处理几位）——
#     **task-37 已把原 5 项 ACTIVE 全部恢复成与 C 同形的朴素写法**，清单清零；
#     保留的 17 项都是操作数/访存字节数与 C 等价、只补偿 gcc 免费变换的 PASSIVE。
# ---------------------------------------------------------------------------
SOURCE_AUDIT = {
    # ---- PASSIVE：qlmc 侧手工补偿 gcc 免费做的优化 ----
    "b18_insertion": ("PASSIVE", "手工外提 data 指针 + 读写位置计数器；C 侧由 gcc 用寻址模式完成。"),
    "b22_knapsack": ("PASSIVE", "手工外提 dp/wt/vl 指针与 LICM；C 侧由 gcc 自动完成。"),
    "b23_lcs": ("PASSIVE", "手工外提 prev/cur 的 data 指针；逐格逻辑与 C 版同形（task-37 去掉了 4 列展开/寄存器携带/mem_copy 整行拷贝）。"),
    "b28_matrix": ("PASSIVE", "手工 slices/data 指针，内层只留 2 个下标；C 侧本就用裸指针。"),
    "b42_matrix_transpose": ("PASSIVE", "手工 data 指针 + 自维护下标。"),
    "b44_stack_sim": ("PASSIVE", "手工把 vec 读写改成 data 指针。"),
    "b48_sum_matrix": ("PASSIVE", "手工把行求和拍平成线性循环（加法次数相同，少了外层循环）。"),
    "b49_floyd": ("PASSIVE", "手工把 data 指针提到循环外；C 侧本就是裸数组指针。"),
    "b53_thread_sim": ("PASSIVE", "手工强度削减 i*2+1→累加器（gcc 对 C 版也做同一变换，实际操作数等价）。"),
    "b57_pow_mod": ("PASSIVE", "手工把 e%2/e/2 改成按位与/右移（gcc 对 C 版也这么做）。"),
    "b59_mat_vec": ("PASSIVE", "手工 data 指针/下标。"),
    "b72_sort_insert": ("PASSIVE", "手工读写位置计数器（C 侧寻址模式天然免掉）。"),
    "b76_io_line": ("PASSIVE", "建表与扫描都走 data 指针。"),
    "b78_sum_digits": ("PASSIVE", "手工把 div/mod 融合成一次除法（gcc 对 C 版也这么做）。"),
    "b79_binary_tree": ("PASSIVE", "只保留 mem_move 对应 C 侧 gcc 自动生成的 memmove；线性扫描已恢复成 C 的 break 形式（task-37 去掉了哨兵省比较）。"),
    "b82_array_fill": ("PASSIVE", "mem_store64 直接写数据区（C 侧本来就只有一条 store）。"),
    "b84_pair_swap": ("PASSIVE", "预分配 + data 指针，去掉 push/set 的 len/cap 读取。"),
}


def confidence(rec):
    """给单项比值一个诚实的可信度标签（不改变数字，只提示怎么读）。"""
    if rec["c_ns"] < 50_000:
        return "低（µs 级）"
    if rec["c_ns"] < 500_000 or (rec["drift"] or 0) > 0.10:
        return "中"
    return "高"


# ---------------------------------------------------------------- 小工具
def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError as exc:
        return f"<unreadable: {exc}>"


def pct(values, q):
    """线性插值分位数；空列表返回 0。不引第三方库。"""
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


def loadavg():
    try:
        return os.getloadavg()
    except OSError:
        return (0.0, 0.0, 0.0)


def fmt_ratio(value):
    if value is None:
        return "—"
    if value >= 100:
        return f"{value:,.0f}×"
    if value >= 10:
        return f"{value:.1f}×"
    return f"{value:.2f}×"


def fmt_ms(ns):
    if ns is None:
        return "—"
    return f"{ns / 1e6:,.3f}"


def fmt_pct(x):
    return f"{x * 100:.1f}%"


def parse_protocol(stdout):
    """复刻 `run.py::parse_out` 的严格协议：校验和若干行 + `T` + 正整数 ns。

    只用于向量化探测直接跑 C 可执行文件；基准主链路仍由 run.py 负责。
    """
    lines = (stdout or "").splitlines()
    if lines.count("T") != 1:
        raise ValueError("protocol: expected exactly one T marker")
    i = lines.index("T")
    if i == 0 or any(not line.strip() for line in lines[:i]):
        raise ValueError("protocol: missing/empty checksum")
    if len(lines) != i + 2 or not re.fullmatch(r"[0-9]+", lines[i + 1]):
        raise ValueError("protocol: expected one integer nanosecond line after T")
    ns = int(lines[i + 1])
    if ns <= 0:
        raise ValueError("protocol: nanoseconds must be positive")
    return "\n".join(lines[:i]), ns


def measure_exe(exe, reps, timeout):
    """直接跑一个可执行文件 reps 次，返回 (checksum, best_ns, all_ns, error)。

    与 run.py 相同：全程必须成功、协议正确、每轮校验和一致，才保留时间。
    """
    all_ns, checksums = [], set()
    for idx in range(reps):
        attempt = 0
        while True:
            try:
                proc = subprocess.run([exe], capture_output=True, text=True,
                                      timeout=timeout)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return None, None, all_ns, f"run {idx + 1}: {exc}"
            if proc.returncode != 0:
                return None, None, all_ns, (
                    f"run {idx + 1}: exit {proc.returncode}; "
                    f"{(proc.stderr or proc.stdout or '').strip()[:160]}")
            try:
                ck, ns = parse_protocol(proc.stdout)
                break
            except ValueError as exc:
                # 时钟分辨率可能测出 0（b33 这类微秒级负载）；与 run.py 一致重试。
                if "positive" in str(exc) and attempt < 3:
                    attempt += 1
                    continue
                return None, None, all_ns, f"run {idx + 1}: {exc}"
        checksums.add(ck)
        all_ns.append(ns)
    if len(checksums) != 1:
        return None, None, all_ns, "checksum changed between rounds"
    return checksums.pop(), min(all_ns), all_ns, ""


# ---------------------------------------------------------------- 环境指纹
def git_meta():
    def git(*args):
        try:
            return subprocess.run(["git", "-C", ROOT, *args], capture_output=True,
                                  text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""
    return {
        "commit": git("rev-parse", "HEAD"),
        "short": git("rev-parse", "--short", "HEAD"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "subject": git("log", "-1", "--format=%s"),
        "dirty": git("status", "--porcelain", "--untracked-files=no"),
    }


def cpu_model():
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def mem_total():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def env_meta(args, c_cmd):
    qlmc = args.qlmc
    wine = shutil.which("wine") or shutil.which("wine64") or ""
    gcc_path = shutil.which(c_cmd[0]) or c_cmd[0]
    try:
        gcc_ver = subprocess.run([gcc_path, "--version"], capture_output=True,
                                 text=True, timeout=30).stdout.splitlines()[0]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        gcc_ver = "<unknown>"
    try:
        wine_ver = subprocess.run([wine, "--version"], capture_output=True,
                                  text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        wine_ver = "<unknown>"
    return {
        "git": git_meta(),
        "system": platform.system(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "cpu": cpu_model(),
        "nproc": os.cpu_count(),
        "mem_mb": mem_total(),
        "python": sys.version.split()[0],
        "qlmc_path": qlmc,
        "qlmc_sha256": sha256_file(qlmc),
        "qlmc_size": os.path.getsize(qlmc) if os.path.exists(qlmc) else 0,
        "wine": wine_ver,
        "cc_cmd": " ".join(c_cmd),
        "cc_path": gcc_path,
        "gcc": gcc_ver,
        "loadavg_start": loadavg(),
    }


def sha_or_dash(path):
    return sha256_file(path) if os.path.exists(path) else "—"


# ---------------------------------------------------------------- 跑 run.py
def invoke_pass(number, total, args, env):
    """跑一趟 run.py，返回 {n, json, log, rc, elapsed, load0, load1, error}。"""
    pass_dir = os.path.join(args.out, f"pass{number}")
    if os.path.isdir(pass_dir) and not args.reuse:
        shutil.rmtree(pass_dir)
    build_dir = os.path.join(pass_dir, "build")
    os.makedirs(build_dir, exist_ok=True)
    json_path = os.path.join(pass_dir, "results.json")
    log_path = os.path.join(pass_dir, "run.log")
    cmd = [sys.executable, RUN_PY, "--langs", *LANGS,
           "--reps", str(args.reps), "--timeout", str(args.timeout),
           "--json", json_path, "--output-dir", build_dir,
           "--require-complete"]
    if args.only:
        cmd += ["--only", *args.only]
    load0 = loadavg()
    t0 = time.time()
    print(f"[pass {number}/{total}] 运行中：{' '.join(cmd)}")
    print(f"           日志 {log_path}", flush=True)
    error = ""
    try:
        proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=args.pass_timeout)
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        rc = -1
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = f"pass timeout after {args.pass_timeout}s"
        error = err
    except OSError as exc:
        rc, out, err = -1, "", str(exc)
        error = str(exc)
    elapsed = time.time() - t0
    load1 = loadavg()
    with open(log_path, "w", encoding="utf-8") as log:
        log.write("$ " + " ".join(cmd) + "\n")
        log.write(out or "")
        if err:
            log.write("\n[stderr]\n" + err)
    # 把这一趟的运行环境钉在 pass 目录里：`--reuse` 重出报告时不能再读当前
    # loadavg / 用时（那会把“当时的环境”替换成“现在”）。
    meta = {"n": number, "rc": rc, "elapsed": elapsed,
            "load0": load0, "load1": load1, "cmd": cmd,
            "finished_at": datetime.now(timezone.utc).isoformat()}
    try:
        with open(os.path.join(pass_dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError:
        pass
    print(f"[pass {number}/{total}] 结束 rc={rc} 用时 {elapsed:.1f}s "
          f"load={load0[0]:.2f}→{load1[0]:.2f}", flush=True)
    if not os.path.exists(json_path):
        error = error or "run.py 未写出 results.json"
    return {"n": number, "json": json_path, "log": log_path, "cmd": cmd,
            "rc": rc, "elapsed": elapsed, "load0": load0, "load1": load1,
            "error": error}


def load_pass(pass_info):
    try:
        with open(pass_info["json"], encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        return None, f"读不到/解析不了 {pass_info['json']}: {exc}"
    if not isinstance(data.get("benchmarks"), list):
        return None, f"{pass_info['json']} 缺 benchmarks 数组"
    return data, ""


# ---------------------------------------------------------------- 数据模型
def load_run_corpus():
    """从 `bench/speed/run.py` 读 (BENCHES, ALGORITHMIC)（不在本脚本里复制清单）。

    这样即使某一趟彻底崩掉、没有 JSON，报告也能按**完整清单**逐项写原因；
    algorithmic 标记也只有一个来源（基准语料层），perf_vs_c 与 perf_gate 都读它。
    """
    try:
        spec = importlib.util.spec_from_file_location("_qlm_bench_run", RUN_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        algo = {str(k): str(v) for k, v in getattr(mod, "ALGORITHMIC", {}).items()}
        return [(b, d) for b, d in mod.BENCHES], algo
    except Exception as exc:      # noqa: BLE001 - 只是兜底清单
        print(f"[warn] 读不到 run.py 的 BENCHES：{exc}")
        return [], {}


def cell(row, lang):
    """把一行的某语言结果摊平成统一结构；缺项也保留状态。"""
    if not row:
        return {"status": "missing", "ns": None, "checksum": None,
                "error": "", "rounds": []}
    result = (row.get("results") or {}).get(lang) or {}
    rounds = [r.get("ns") for r in (result.get("rounds") or [])
              if isinstance(r.get("ns"), int) and r.get("ns") > 0]
    return {
        "status": result.get("status", "missing"),
        "ns": result.get("best_ns"),
        "checksum": (row.get("out") or {}).get(lang),
        "error": result.get("error", ""),
        "rounds": rounds,
    }


def build_model(args, passes, benches, algorithmic=None):
    """按基准聚合两趟结果，算比值 / 校验和 / 噪声，返回 (rows, pass_by_bench)。"""
    algorithmic = algorithmic or {}
    indexed = []      # 每趟：{bench: row}
    for p in passes:
        data, err = load_pass(p)
        p["data"], p["load_error"] = data, err
        if data is None:
            indexed.append({})
            continue
        indexed.append({r.get("bench"): r for r in data["benchmarks"]})

    order = [b for b, _ in benches]
    if args.only:
        wanted = set(args.only)
        order = [b for b in order if b in wanted]
        if not order:
            order = [b for b in args.only]
    if not order:
        for idx in indexed:
            for bench in idx:
                if bench not in order:
                    order.append(bench)
        if args.only:
            wanted = set(args.only)
            order = [b for b in order if b in wanted]
    if not order:
        return [], []
    desc_by_bench = dict(benches)

    rows = []
    for bench in order:
        per_pass = {}
        desc = desc_by_bench.get(bench, "")
        for n, idx in enumerate(indexed, start=1):
            row = idx.get(bench)
            per_pass[n] = {
                "quelmara": cell(row, "quelmara"),
                "c": cell(row, "c"),
                "validation": (row or {}).get("validation", "missing"),
                "load_error": (passes[n - 1].get("load_error") or ""),
            }
            if row and row.get("desc"):
                desc = row["desc"] or desc
        rec = {"bench": bench, "desc": desc, "per_pass": per_pass,
               "valid": False, "reasons": [], "ratio": None,
               "q_ns": None, "c_ns": None, "q_ms": None, "c_ms": None,
               "ratio_pass": {}, "drift": None, "rep_spread": None,
               "probe": None}
        reasons = []
        n_passes = len(passes)
        cells = {}
        for n in range(1, n_passes + 1):
            pp = per_pass.get(n) or {}
            if pp.get("load_error"):
                reasons.append(f"趟{n} 结果不可读：{pp['load_error'][:160]}")
            for lang in LANGS:
                c = pp.get(lang) or {"status": "missing", "ns": None,
                                     "checksum": None, "error": "", "rounds": []}
                cells[(n, lang)] = c
                if c["status"] != "ok":
                    reasons.append(f"趟{n} {lang}: {c['status']}"
                                   + (f"（{c['error'].strip()[:120]}）"
                                      if c.get("error") else ""))
                elif c["ns"] is None or c["ns"] <= 0:
                    reasons.append(f"趟{n} {lang}: 没有有效 ns")
                elif not c["checksum"]:
                    reasons.append(f"趟{n} {lang}: 没有校验和")
        if not reasons:
            # 同趟跨语言 + 跨趟一致（两趟 × 两语言共 4 个校验和必须全等）
            cks = {key: c["checksum"] for key, c in cells.items()}
            for n in range(1, n_passes + 1):
                if cks[(n, "quelmara")] != cks[(n, "c")]:
                    reasons.append(
                        f"趟{n} 校验和不一致：quelmara={cks[(n, 'quelmara')]!r} "
                        f"c={cks[(n, 'c')]!r}")
            for lang in LANGS:
                base = cks[(1, lang)]
                for n in range(2, n_passes + 1):
                    if cks[(n, lang)] != base:
                        reasons.append(
                            f"趟1/趟{n} {lang} 校验和不一致：{base!r} vs "
                            f"{cks[(n, lang)]!r}")
        rec["reasons"] = reasons
        if reasons:
            rows.append(rec)
            continue

        for n in range(1, n_passes + 1):
            q, c = cells[(n, "quelmara")], cells[(n, "c")]
            if q["ns"] and c["ns"]:
                rec["ratio_pass"][n] = q["ns"] / c["ns"]
        rec["q_ns"] = min(cells[(n, "quelmara")]["ns"]
                          for n in range(1, n_passes + 1))
        rec["c_ns"] = min(cells[(n, "c")]["ns"]
                          for n in range(1, n_passes + 1))
        rec["q_ms"] = rec["q_ns"] / 1e6
        rec["c_ms"] = rec["c_ns"] / 1e6
        rec["ratio"] = rec["q_ns"] / rec["c_ns"]
        ratios = list(rec["ratio_pass"].values())
        if len(ratios) >= 2:
            rec["drift"] = max(ratios) / min(ratios) - 1.0
        spreads = []
        for n in range(1, n_passes + 1):
            for lang in LANGS:
                rounds = cells[(n, lang)]["rounds"]
                if len(rounds) >= 2:
                    spreads.append(max(rounds) / min(rounds) - 1.0)
        rec["rep_spread"] = max(spreads) if spreads else None
        rec["valid"] = True
        rec["comparable"] = bench not in NOT_COMPARABLE
        rec["nc_reason"] = NOT_COMPARABLE.get(bench, "")
        rec["algorithmic"] = bench in algorithmic
        rec["algorithmic_reason"] = algorithmic.get(bench, "")
        rows.append(rec)

    # 全量覆盖检查：run.py 的 BENCHES 是 78 项（--only 除外）
    if not args.only and len(order) != EXPECTED_BENCHES:
        missing = EXPECTED_BENCHES - len(order)
        print(f"[warn] 只拿到 {len(order)} 项，预期 {EXPECTED_BENCHES} 项"
              f"（差 {missing}）")
    return rows, indexed


def summarize(rows):
    # algorithmic 项只做有效性/校验和检查，不进入任何比值统计（见 run.py::ALGORITHMIC）
    compared = [r for r in rows if r["valid"] and r.get("comparable", True)
                and not r.get("algorithmic")]
    valid = compared
    ratios = [r["ratio"] for r in valid]
    if not ratios:
        return {"n": 0,
                "n_valid_all": sum(1 for r in rows if r["valid"]),
                "n_algorithmic": sum(1 for r in rows
                                     if r["valid"] and r.get("algorithmic"))}
    geomean = math.exp(sum(math.log(max(x, 1e-9)) for x in ratios) / len(ratios))
    return {
        "n": len(valid),
        "n_valid_all": sum(1 for r in rows if r["valid"]),
        "n_algorithmic": sum(1 for r in rows
                             if r["valid"] and r.get("algorithmic")),
        "n_not_comparable": sum(1 for r in rows
                                if r["valid"] and not r.get("comparable", True)),
        "median": pct(ratios, 0.5),
        "geomean": geomean,
        "min": min(ratios), "max": max(ratios),
        "le_1": sum(1 for x in ratios if x <= 1.0),
        "le_110": sum(1 for x in ratios if x <= 1.10),
        "le_125": sum(1 for x in ratios if x <= 1.25),
        "le_150": sum(1 for x in ratios if x <= 1.50),
        "le_200": sum(1 for x in ratios if x <= 2.00),
        "gt_200": sum(1 for x in ratios if x > 2.00),
        "gt_500": sum(1 for x in ratios if x > 5.00),
    }


# ---------------------------------------------------------------- 向量化探测
def compile_c(cc_cmd, src, out, extra=()):
    cmd = list(cc_cmd) + list(extra) + ["-o", out, src]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{' '.join(cmd)}: {exc}"
    if proc.returncode != 0:
        return False, ((proc.stdout or "") + (proc.stderr or "")).strip()[:300]
    return True, ""


def probe_vectorization(rows, args, cc_cmd, c_checksums):
    """对 top-N 差距项，测 `C(-O2)` vs `C(-O2 -fno-tree-vectorize)`。

    Δ = 关向量化 / 开向量化。Δ>1 表示 C 的速度依赖自动向量化 —— 这是
    "结构性差距"的直接证据；Δ≈1 说明差距在标量代码生成/访存/运行时。
    探测本身不改任何源码，只多编一份 C 二进制。
    """
    if args.vec_probe <= 0:
        return {}
    gaps = sorted((r for r in rows if r["valid"] and r.get("comparable", True)
                   and not r.get("algorithmic")),
                  key=lambda r: r["ratio"], reverse=True)[:args.vec_probe]
    probe_dir = os.path.join(args.out, "probe")
    os.makedirs(probe_dir, exist_ok=True)
    results = {}
    for rec in gaps:
        bench = rec["bench"]
        src = os.path.join(C_DIR, bench + ".c")
        if not os.path.exists(src):
            results[bench] = {"error": "没有 C 源码"}
            continue
        vec_exe = os.path.join(probe_dir, f"c_vec_{bench}")
        novec_exe = os.path.join(probe_dir, f"c_novec_{bench}")
        ok, err = compile_c(cc_cmd, src, vec_exe)
        if not ok:
            results[bench] = {"error": f"gcc -O2 编译失败：{err}"}
            continue
        ok, err = compile_c(cc_cmd, src, novec_exe,
                            extra=("-fno-tree-vectorize",))
        if not ok:
            results[bench] = {"error": f"gcc -O2 -fno-tree-vectorize 编译失败：{err}"}
            continue
        ck_vec, ns_vec, _, e_vec = measure_exe(vec_exe, args.reps, args.timeout)
        ck_novec, ns_novec, _, e_novec = measure_exe(novec_exe, args.reps,
                                                     args.timeout)
        if e_vec or e_novec:
            results[bench] = {"error": (e_vec or e_novec)[:200]}
            continue
        base_ck = c_checksums.get(bench)
        if base_ck is not None and (ck_vec != base_ck or ck_novec != base_ck):
            results[bench] = {
                "error": f"探测校验和与基线不一致：base={base_ck!r} "
                         f"vec={ck_vec!r} novec={ck_novec!r}"}
            continue
        results[bench] = {
            "vec_ns": ns_vec, "novec_ns": ns_novec,
            "delta": ns_novec / ns_vec if ns_vec else None,
            "checksum": ck_vec,
        }
        print(f"[vec-probe] {bench:<20} C(-O2)={ns_vec/1e6:9.3f}ms "
              f"C(no-vec)={ns_novec/1e6:9.3f}ms Δ={ns_novec/ns_vec:.3f}×",
              flush=True)
    return results


# ---------------------------------------------------------------- 分类
def semantic_class(desc):
    """按题目描述给一个粗线索；真正的结论仍以向量化探测 + 比值为证据。"""
    text = desc or ""
    if "递归" in text:
        return "recursion"
    if "并发" in text or "线程" in text:
        return "threads"
    if "浮点" in text or "数值" in text:
        return "numeric"
    if any(k in text for k in ("数组", "矩阵", "内存", "IO", "拷贝", "缓存",
                               "字符串", "行扫描")):
        return "memory"
    if any(k in text for k in ("哈希", "排序", "搜索", "JSON", "图", "DP",
                               "数据结构", "回溯", "算法", "模拟")):
        return "algorithm"
    return "integer"


# top 缺口的人工复核注释（首轮数据出来后逐项核对源码/反汇编填写；未填的走启发式）。
# 字段：category / structural / effort / note
TOP_ANNOTATIONS = {
    "b61_cache_scan": {
        "category": "已关闭（v5.59 autovec v3）", "structural": False, "effort": "—",
        "note": "v5.59 自动向量化 v3 已覆盖该形状（1.0–1.1× 档，Δ≈1.0）；若重新进 Top-15 视为回归，先查 autovec 命中。"},
    "b48_sum_matrix": {
        "category": "已关闭（v5.59 autovec v3）", "structural": False, "effort": "—",
        "note": "v5.59 自动向量化 v3 已覆盖（≈0.96–1.0×，快于 C）；若重新进 Top-15 视为回归。"},
    "b62_pred_branch": {
        "category": "已关闭（v5.59 标量 codegen）", "structural": False, "effort": "—",
        "note": "v5.59 归纳变量强度削减 + 常量除数零守卫消除已落地（≈1.00×）；若重新进 Top-15 视为回归。"},
    "b75_fib_matrix": {
        "category": "测量噪声（不可解释）", "structural": False, "effort": "—",
        "note": "0.59µs vs 0.33µs、5 轮离散 65% —— 低于可信尺度，不作优化依据。"},
    "b65_random_walk": {
        "category": "标量 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=1.00；C 把 %2^31/%4 变 and、部分 if 用 cmov；qlmc 保留 4 条独立 if。"},
    "b52_io_scan": {
        "category": "已关闭（v5.59 autovec v3）", "structural": False, "effort": "—",
        "note": "v5.59 自动向量化 v3 已覆盖（≈1.0×）；μs 级、漂移大，比值不作优化依据。"},
    "b13_collatz": {
        "category": "标量 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=1.04；两侧都分支（数据相关、不可预测），qlmc 每步多符号修正/指令，属分支密集 codegen。"},
    "b3_recursion": {
        "category": "递归：每调用 codegen + C 递归内联", "structural": True, "effort": "M",
        "note": "Δ≈1.01 无向量化信号。实测拆分：qlmc/C(-O2) ≈ 3.1–3.2× = "
                "约 ×2.2（qlmc 每调用比 C(-fno-inline) 多约 10 条指令）× ×1.4（gcc -O2 对 fib 的递归内联；"
                "-fno-inline 时 fib 0x3e，默认 0x3ff）。不是 TRE，也不是单纯序言开销；证据见 PERF-V559-FINAL 附录 D。"},
    "b77_rec_fib": {
        "category": "递归：每调用 codegen + C 递归内联", "structural": True, "effort": "M",
        "note": "同 b3：qlmc/C(-O2) ≈ 2.95× = 约 ×2.11（每调用 codegen，对 C(-fno-inline)）× ×1.40（C 递归内联，fib 0x3ff vs -fno-inline 0x3e）。"},
    "b5_string": {
        "category": "已关闭（v5.59 字符串运行时）", "structural": False, "effort": "—",
        "note": "v5.59 运行时快路径已落地（≈0.87×，快于 C）；若重新进 Top-15 视为回归。"},
    "b76_io_line": {
        "category": "标量 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=0.99；顺序扫描 + %100 常量取模；标量访存/codegen 差距。"},
    "b72_sort_insert": {
        "category": "访存/分支 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=1.00；插入排序内层分支+移动；qlmc 源级用 go 标志（见源级审计）。"},
    "b18_insertion": {
        "category": "访存/分支 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=1.01；8 万规模同 b72：内层分支+移动 + qlmc 源级的 go 标志。"},
    "b57_pow_mod": {
        "category": "已关闭（v5.59 内联 + 非负归纳）", "structural": False, "effort": "—",
        "note": "v5.59 内联 v1 + 非负归纳已落地（≈1.01×）；若重新进 Top-15 视为回归。"},
    "b46_strcat": {
        "category": "运行时（字符串，剩余分配）", "structural": False, "effort": "M",
        "note": "v5.59 快路径后约 1.20×；剩余是每轮多次分配（RT_CATN 只在设计里），不是 SIMD。"},
    "b45_accumulate": {
        "category": "标量 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=0.98；内层 10 次循环两侧都未展开；qlmc 每轮指令更多（标量循环 codegen）。"},
    "b28_matrix": {
        "category": "访存/循环 codegen（可优化）", "structural": False, "effort": "M",
        "note": "Δ=0.99；C 也没有向量化；差距来自内层寻址/循环开销。"},
}


def classify(rec, probe):
    bench = rec["bench"]
    if bench in TOP_ANNOTATIONS:
        return dict(TOP_ANNOTATIONS[bench])
    ratio = rec["ratio"]
    sem = semantic_class(rec["desc"])
    delta = (probe.get(bench) or {}).get("delta")
    if delta is not None and delta >= 1.08:
        return {"category": "向量化（结构性）", "structural": True, "effort": "L",
                "note": "C 侧靠自动向量化；qlmc 标量后端补不上"}
    if sem == "threads":
        return {"category": "线程运行时", "structural": True, "effort": "L",
                "note": "线程/同步运行时开销"}
    if sem == "recursion" and ratio >= 1.3:
        return {"category": "递归/调用约定", "structural": True, "effort": "M",
                "note": "Δ 无向量化信号；注意 C -O2 侧另有递归内联（-fno-inline 可关，"
                        "fib 0x3ff→0x3e），qlmc 侧要按“每调用指令序列”逐条看，"
                        "不要只归因序言/栈帧（见 PERF-V559-FINAL 附录 D）"}
    if sem == "memory" and ratio >= 1.3:
        return {"category": "内存/访存", "structural": True, "effort": "M",
                "note": "访存/运行时例程差距"}
    if ratio >= 2.0:
        return {"category": "标量代码生成", "structural": False, "effort": "M",
                "note": "无向量化证据，属可优化的标量 codegen"}
    return {"category": "标量代码生成", "structural": False, "effort": "S",
            "note": "小差距，优先看循环开销/寄存器分配"}


# ---------------------------------------------------------------- 报告
def protocol_printf_inside(rows):
    """哪些 C 基准把校验和 printf 放进了 T0()/T1() 计时区（qlmc 侧全部在外面）。"""
    inside = []
    for rec in rows:
        path = os.path.join(C_DIR, rec["bench"] + ".c")
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        i0, i1 = text.find("T0()"), text.find("T1()")
        if i0 < 0 or i1 < 0 or i1 < i0:
            continue
        if re.search(r"\b(printf|puts|fprintf)\s*\(", text[i0:i1]):
            inside.append(rec["bench"])
    return inside


def render_report(args, env, passes, rows, summary, probe):
    lines = []
    add = lines.append
    n_pass = len(passes)
    valid_all = [r for r in rows if r["valid"] and r.get("comparable", True)]
    # algorithmic 项：只做校验和/编译/退出码，不进入任何比值统计
    algorithmic = [r for r in valid_all if r.get("algorithmic")]
    valid = [r for r in valid_all if not r.get("algorithmic")]
    invalid = [r for r in rows if not r["valid"]]
    total = len(rows)
    full = (not args.only and total == EXPECTED_BENCHES)

    add("# Quelmara vs C 性能基线（全量）\n")
    add("> 目标锚：`goal-418dd742`（性能追平 C）。")
    add("> 本文件由 [`tools/dev/perf_vs_c.py`](tools/dev/perf_vs_c.py) 生成；")
    add("> 数字来自本机实测，**换机器/换编译器必须重跑**。口径见下文，")
    add("> 不同口径的表不要横向比。\n")

    add(f"- 生成时间（UTC）：`{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}`")
    add(f"- 代码修订：`{env['git']['short'] or '?'}` "
        f"（{env['git']['subject'] or 'unknown'}）"
        + ("，**工作区有已跟踪文件改动**（数字对应的是该工作区，不是干净提交）"
           if env["git"]["dirty"] else "，工作区干净（仅新增本脚本/报告）"))
    add(f"- 基准规模：**{total} 项**"
        + ("" if full else f"（**非全量**：`--only` 子集；全量为 {EXPECTED_BENCHES} 项）"))
    add(f"- 趟数 × 重复：**{n_pass} 趟 × min-of-{args.reps}**；"
        f"合并值 = 两趟最小值再取最小（等价 min-of-{n_pass * args.reps}）")
    add(f"- 原始结果：`{os.path.relpath(os.path.join(args.out, 'pass1', 'results.json'), ROOT)}`"
        f" … `pass{n_pass}`（`build/` 被 gitignore，不随提交走）")
    if valid:
        worst = max(valid, key=lambda r: r["ratio"])
        add(f"- 一句话：**{summary['n']}/{total} 项有效且可比**"
            + (f"（另有 {summary.get('n_not_comparable', 0)} 项因源级工作量/协议"
               f"不同不计入排名）" if summary.get("n_not_comparable") else "")
            + (f"（另有 {len(algorithmic)} 项 algorithmic 不参与比值："
               f"{', '.join('`' + r['bench'] + '`' for r in algorithmic)}）"
               if algorithmic else "")
            + "；"
            f"比值中位数 **{fmt_ratio(summary['median'])}**、"
            f"几何均值 **{fmt_ratio(summary['geomean'])}**；"
            f"≤1.10× {summary['le_110']} 项、>2× {summary['gt_200']} 项；"
            f"最大缺口 `{worst['bench']}` **{fmt_ratio(worst['ratio'])}**。")
    elif algorithmic:
        add(f"- 一句话：本次只有 {len(algorithmic)} 项 algorithmic 基准拿到有效结果"
            f"（{', '.join('`' + r['bench'] + '`' for r in algorithmic)}）；"
            "它们不参与比值统计，原始耗时见第五节。")
    else:
        add("- 一句话：**没有任何一项拿到两侧有效数字**，先看“失败与缺项”一节。")
    add("")

    # ---- 环境
    add("## 一、环境与口径\n")
    add("| 项 | 值 |")
    add("|---|---|")
    add(f"| 机器 | `{env['system']} {env['kernel']} {env['machine']}`，"
        f"{env['nproc']} 逻辑核 / {env['mem_mb']} MB |")
    add(f"| CPU | {env['cpu']} |")
    add(f"| Python | {env['python']} |")
    add(f"| Quelmara 编译器 | `{os.path.relpath(env['qlmc_path'], ROOT)}` "
        f"（{env['qlmc_size']:,} 字节） |")
    add(f"| qlmc sha256 | `{env['qlmc_sha256']}` |")
    add(f"| qlmc 执行方式 | wine 只包**编译**；产物 `--target elf` 原生直跑 |")
    add(f"| wine | `{env['wine']}` |")
    add(f"| C 编译器命令 | `{env['cc_cmd']}`（无 `-march`，默认基线 ISA） |")
    add(f"| gcc | {env['gcc']} |")
    add(f"| 起始 loadavg | `{env['loadavg_start'][0]:.2f}` |")
    for p in passes:
        if p.get("load0"):
            add(f"| 趟{p['n']} loadavg（前→后） | "
                f"`{p['load0'][0]:.2f}` → `{p['load1'][0]:.2f}`，"
                f"用时 {p['elapsed']:.1f}s |")
    add("")
    add("**口径**：")
    add("1. 每趟用 `bench/speed/run.py --langs quelmara c --reps "
        f"{args.reps}`；计时是基准程序自报的进程内纳秒（不含进程创建），"
        "每趟取 5 次最小值。")
    add("2. 校验和门禁：同趟 quelmara 与 C 输出逐字节一致，且两趟之间一致；"
        "不一致/编译失败/缺失的项**不参与**比值。")
    add("3. Quelmara 用 `--target elf` 原生执行；C 用 `gcc -O2`。"
        "越界检查走仓库默认口径（基准默认关，与 C 公平；原因见 "
        "`bench/speed/run.py::_bounds_enabled_for`）。")
    add("4. 逐基准 `[bench.<id>]` 覆盖（`loop_align` 等）由 `run.py` 从 "
        "`Quelmara.toml` 读取，本脚本不覆盖 —— 量的是仓库默认配置。")
    add("5. 两趟不是重复劳动：它给出**批次间漂移**，用来判断多大的比值差"
        "才不是噪声（见“测量噪声”）。")
    add(f"6. **algorithmic 项不参与比值**：`bench/speed/run.py::ALGORITHMIC` 登记的项"
        "（当前 "
        + (", ".join('`' + r['bench'] + '`' for r in algorithmic)
           if algorithmic else "—")
        + "）只做编译 / 运行 / 两侧校验和 / 退出码检查；不用 Q/C 比值、"
        "不进中位/几何/Top-15/回归判定。原因是源级复杂度已被编译器改变"
        "（binrec c==1 DP 化），比值度量的是算法差异而不是跨语言代码生成差距。")
    add("")

    # ---- 校验和
    add("## 二、校验和与覆盖\n")
    add("| 检查 | 结果 |")
    add("|---|---|")
    add(f"| 基准项数 | {total} / {EXPECTED_BENCHES if full else total} |")
    n_ck = sum(1 for r in rows if r["valid"])
    add(f"| 两侧均成功且四路校验和全等 | {n_ck} / {total} |")
    add(f"| 可比值（排除 algorithmic 与源级不可比） | {len(valid)} / {total} |")
    add(f"| algorithmic（不参与比值，仅校验和/编译/退出码） | {len(algorithmic)} |")
    add(f"| 有问题的项 | {len(invalid)} |")
    add("")
    if invalid:
        add("有问题的项（**不参与比值**）：\n")
        add("| 基准 | 原因 |")
        add("|---|---|")
        for rec in invalid:
            reason = "；".join(rec["reasons"]) or "未知"
            add(f"| `{rec['bench']}` | {reason[:300]} |")
        add("")
    else:
        add(f"**全部 {total} 项校验和一致、两侧都有有效数字。** "
            f"逐项校验和见附录 A。\n")
    if algorithmic:
        add("### algorithmic 项（不参与比值统计）\n")
        add("这些项的 qlmc 源码形状在编译器侧被降成另一种复杂度，Q/C 比值不再有"
            "跨语言意义；**仍然**做编译、运行、两侧 stdout 校验和与退出码检查。"
            "单独观察请用 `--only <id>`：\n")
        add("| 基准 | Q (ms) | C (ms) | 参考比值（不参与统计） | 为什么 algorithmic |")
        add("|---|---:|---:|---:|---|")
        for r in algorithmic:
            add(f"| `{r['bench']}` | {fmt_ms(r['q_ns'])} | {fmt_ms(r['c_ns'])} | "
                f"{fmt_ratio(r['ratio'])} | {r['algorithmic_reason']} |")
        add("")
    nc = [r for r in rows if r["valid"] and not r.get("comparable", True)]
    if nc:
        add("### 可比性审计（校验和一致 ≠ 工作量一致）\n")
        add("下面这些项两侧输出相同，但 **qlmc 版源码改过算法/工作量**，"
            "比值不能解释为编译器差距。它们保留在全表里（供完整性核对），"
            "但**不进入 Top-15 缺口排名与汇总统计**：\n")
        add("| 基准 | 比值（仅供参考） | 为什么不可比 |")
        add("|---|---:|---|")
        for r in nc:
            add(f"| `{r['bench']}` | {fmt_ratio(r['ratio'])} | {r['nc_reason']} |")
        add("")

    # ---- 源级审计 / 计时协议差异
    passive = [(b, v[1]) for b, v in sorted(SOURCE_AUDIT.items()) if v[0] == "PASSIVE"]
    active = [(b, v[1]) for b, v in sorted(SOURCE_AUDIT.items()) if v[0] == "ACTIVE"]
    if passive or active:
        add("### 源级手工补偿（读数提示，不改数字）\n")
        add("这些项的 qlmc 源码不是 C 版的直译，但**校验和/工作量仍等价**（已逐行核对）。"
            "读比值时必须知道：\n")
        if passive:
            add(f"- **PASSIVE（{len(passive)} 项）**：qlmc 源码手工做了 gcc 免费给的变换"
                "（外提指针/归纳变量/强度削减/div-mod 融合）。这会让比值**偏保守** —— "
                "编译器缺的优化被源码补偿掉了；反过来说，这些项的剩余差距是"
                "“补偿之后仍存在的差距”。")
            add("")
            add("| PASSIVE 基准 | 源码里做了什么 |")
            add("|---|---|")
            for b, why in passive:
                add(f"| `{b}` | {why} |")
            add("")
        if active:
            add(f"- **ACTIVE（{len(active)} 项）**：qlmc 源码直接**减少了工作量**"
                "（展开/消分支/SWAR/每轮多处理几位）。这些项的比值**偏乐观**，"
                "`quelmara 更快` 不能当作代码生成更强的证据：")
            add("")
            add("| ACTIVE 基准 | 源码里少做了什么 |")
            add("|---|---|")
            for b, why in active:
                add(f"| `{b}` | {why} |")
            add("")
    proto = protocol_printf_inside(rows)
    if proto:
        add("### 计时协议差异（printf 在计时区内）\n")
        add(f"有 **{len(proto)} 项** C 版把校验和 `printf` 放在 `T0()`/`T1()` 之内，"
            "而 qlmc 版全部把 print 放在 `t1` 之后（`bench.h` 的 `TPRINT` 不在计时区）。")
        add(f"清单：{', '.join('`' + b + '`' for b in proto)}。")
        add("")
        add("对毫秒级项，printf（约 2–5 µs）影响 <0.1%，可忽略；"
            "对微秒级的 `b10_ackermann` 影响是决定性的。task-37 已把两侧 print "
            "全部移到计时区外；这里再次非空说明夹具回退，**必须先修**。")
        add("")

    # ---- 关键发现
    add("## 三、关键发现\n")
    if summary.get("n"):
        add(f"1. **总体已接近**：{summary['n']} 项可比里，比值中位数 "
            f"**{fmt_ratio(summary['median'])}**、几何均值 **{fmt_ratio(summary['geomean'])}**；"
            f"≤1.10× 的 {summary['le_110']} 项、≤1.50× 的 {summary['le_150']} 项、"
            f">2× 的 {summary['gt_200']} 项（最大 {fmt_ratio(summary['max'])}）。"
            "也就是说“大面积追平”已经成立，剩下的是**集中在少数几类**的差距。")
    elif algorithmic:
        add(f"1. **本次只有 {len(algorithmic)} 项 algorithmic 基准**"
            f"（{', '.join('`' + r['bench'] + '`' for r in algorithmic)}）："
            "它们只做校验和/编译/退出码检查，不参与比值。")
    else:
        # 全部项都失败（编译失败/缺项/校验和不一致）时 summary 只有 n=0：
        # 不能去索引 median/geomean（以前直接 KeyError，把逐项原因盖成 traceback；
        # perf_gate.py 的编译失败 fail-fast 就靠本报告与 summary.json 点名项）。
        add("1. **没有任何一项拿到两侧有效数字**：本节没有可读的比值；"
            "逐项原因见第二节“校验和与覆盖”与第九节“失败与缺项”。")
    add("")
    micro = [r for r in valid if (r.get("c_ns") or 0) < 500_000]
    micro_names = {r["bench"] for r in micro}
    vec_all = sorted(
        (r for r in valid
         if (probe.get(r["bench"]) or {}).get("delta") is not None
         and (probe.get(r["bench"]) or {}).get("delta") >= args.vec_threshold),
        key=lambda r: r["ratio"], reverse=True)
    # 微秒级项的 Δ 被计时噪声支配，不能当作“结构性向量化缺口”
    vec_gaps = [r for r in vec_all if r["bench"] not in micro_names]
    n_find = 1
    if vec_gaps:
        n_find += 1
        add(f"{n_find}. **向量化缺口（结构性）**：{len(vec_gaps)} 项被"
            f"`gcc -O2 -fno-tree-vectorize` 直接证实（μs 级项不计入，见最后一条）；"
            "关掉 C 的自动向量化后，C 的耗时回到 qlmc 的水平：")
        add("")
        add("| 基准 | qlmc | C(-O2) | C(关向量化) | Δ | 解读 |")
        add("|---|---:|---:|---:|---:|---|")
        for r in vec_gaps:
            pr = probe.get(r["bench"]) or {}
            if not pr.get("vec_ns"):
                continue
            add(f"| `{r['bench']}` | {fmt_ms(r['q_ns'])} | {fmt_ms(pr['vec_ns'])} | "
                f"{fmt_ms(pr['novec_ns'])} | **{fmt_ratio(pr['delta'])}** | "
                f"qlmc≈C(关向量化)，差 {fmt_ratio(r['ratio'])} 全在 SIMD |")
        add("")
        add("  结论：这些项**不要靠零散标量优化去追**，追不平；收益全在自动向量化器。")
        add("  注意：本机 C 用 `gcc -O2`（默认 x86-64/SSE2），已经是最保守的"
            "向量化口径；若 C 侧改用 `-march=native` / AVX2，向量化差距只会更大"
            "（历史 CI 上 `b1_int` 的 AVX2 差距曾到 4.3×）。")
        add("")
    n_find += 1
    add(f"{n_find}. **其余 Top-15 缺口的向量化探测 Δ≈1.00（非结构性）**："
        "属标量 codegen / 访存 / 运行时，逐项分类与“依据”见第六节。"
        "读 `Δ` 列比读比值更能判断“该不该做 SIMD”：Δ≈1.00 的项上 SIMD 没有收益。")
    add("")
    if passive or active:
        n_find += 1
        add(f"{n_find}. **基准夹具源级审计**：{len(SOURCE_AUDIT)} 项 qlmc 源码做过 PASSIVE "
            "手工补偿（操作数/访存字节数与 C 等价，只是把 gcc 免费给的指针外提/"
            "强度削减写进了源码），这类项让差距**偏保守**。"
            + (f"另有 {len(nc)} 项工作量/协议不可比。" if len(nc) else
               "ACTIVE 减工项与源级不可比项已在 task-37 全部归一化，本表为 0 项。")
            + " 逐项审计、修改前后校验和与归一化前后对照见 "
            "`docs/reports/BENCH-NORMALIZE-REPORT.md`。")
        add("")
    n_find += 1
    if micro:
        names = "、".join(f"`{r['bench']}`" for r in sorted(micro, key=lambda x: x["c_ns"]))
        add(f"{n_find}. **微秒级项目（C < 0.5 ms，共 {len(micro)} 项）不要读比值**："
            f"{names}。这类负载受计时器/调度噪声支配，单独列在第四节，"
            "不用于下结论；Top-15 中的微秒级项不应作为优化依据。")
    else:
        add(f"{n_find}. **本表没有 C < 0.5 ms 的微秒级项**，全部比值都可看方向"
            "（仍需结合第四节的两趟漂移判断）。")
    add("")
    ranked = sorted(valid, key=lambda r: r["ratio"], reverse=True)[:15]

    # ---- 噪声
    add("## 四、测量噪声与可判定阈值\n")
    spreads = [r["rep_spread"] for r in valid if r["rep_spread"] is not None]
    drifts = [r["drift"] for r in valid if r["drift"] is not None]
    if drifts:
        worst = max(valid, key=lambda r: r["drift"] or 0)
        add(f"- **两趟之间比值漂移**（比值 max/min−1）：中位数 "
            f"{fmt_pct(pct(drifts, 0.5))}，p90 {fmt_pct(pct(drifts, 0.9))}，"
            f"最大 {fmt_pct(max(drifts))}（`{worst['bench']}`）。"
            "**这是本表最该看的不确定度**：两趟独立重建、独立跑 5 轮，"
            "比值还能复现到什么程度。")
    if spreads:
        worst = max(valid, key=lambda r: r["rep_spread"] or 0)
        add(f"- **单趟 5 轮内离散度**（同格 max/min−1）：中位数 "
            f"{fmt_pct(pct(spreads, 0.5))}，p90 {fmt_pct(pct(spreads, 0.9))}，"
            f"最大 {fmt_pct(max(spreads))}（`{worst['bench']}`）。"
            "这个数常被偶发慢轮（别的任务在编译）拉大；协议用 min-of-5 正是为了"
            "压掉慢轮，所以**不要**把它直接当比值误差。")
    if drifts:
        base = max(pct(drifts, 0.9), 0.03)
        add(f"- **经验阈值**：两趟漂移 p90 ≈ {fmt_pct(base)}。读表时建议："
            f"比值差 **<10%** 视为噪声内、**10–20%** 存疑（需单项复测）、"
            f"**>20%** 才可当真实差距；同时看该行的“两趟漂移”列。"
            f"本机 p90={fmt_pct(base)}、最大={fmt_pct(max(drifts))}。")
    micro = [r for r in valid if r["c_ns"] < 500_000]
    if micro:
        add("")
        add(f"- **微秒级项目（C < 0.5 ms，共 {len(micro)} 项）** 的比值受"
            "计时器/调度噪声支配，单独列出、不用于下结论：")
        add("")
        add("| 基准 | Q (µs) | C (µs) | 比值 | 两趟漂移 | 可信度 |")
        add("|---|---:|---:|---:|---:|---|")
        for r in sorted(micro, key=lambda x: x["c_ns"]):
            add(f"| `{r['bench']}` | {r['q_ns'] / 1e3:.1f} | {r['c_ns'] / 1e3:.1f} | "
                f"{fmt_ratio(r['ratio'])} | "
                f"{fmt_pct(r['drift']) if r['drift'] is not None else '—'} | "
                f"{confidence(r)} |")
        add("")
    add("- 本机为共享开发机（其他任务可能同时编译），已用两趟 × min-of-5 压制"
        "干扰；仍需只信“同一次运行内的横向比值”，不要跨日期比绝对值。")
    add("")

    # ---- 全表
    add("## 五、全表（按 BENCHES 顺序）\n")
    add("单位毫秒；`比值` = quelmara/C（>1 表示 Quelmara 慢）；"
        "`P1/P2` 是两趟各自的比值；`Δ` 是向量化探测"
        "（关掉 C 的自动向量化后 C 慢多少，越大越说明该项靠向量化）。\n")
    add("| 基准 | 说明 | Q (ms) | C (ms) | 比值 | P1 | P2 | 两趟漂移 | Δ | 状态 |")
    add("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in rows:
        desc = (r["desc"] or "").replace("|", "\\|")
        if not r["valid"]:
            reason = (r["reasons"][0] if r["reasons"] else "invalid")
            add(f"| `{r['bench']}` | {desc} | — | — | — | — | — | — | — | "
                f"**FAIL** {reason[:80]} |")
            continue
        p1 = fmt_ratio(r["ratio_pass"].get(1))
        p2 = fmt_ratio(r["ratio_pass"].get(2))
        drift = fmt_pct(r["drift"]) if r["drift"] is not None else "—"
        pr = probe.get(r["bench"]) or {}
        delta = fmt_ratio(pr.get("delta")) if pr.get("delta") else "—"
        if r.get("algorithmic"):
            status = "algorithmic（不计比值）"
        else:
            status = "OK" if r.get("comparable", True) else "OK（不可比）"
        if r["bench"] in SOURCE_AUDIT:
            status += "†"
        ratio_cell = fmt_ratio(r["ratio"])
        if r.get("algorithmic"):
            ratio_cell = f"（{ratio_cell}）"
        add(f"| `{r['bench']}` | {desc} | {fmt_ms(r['q_ns'])} | "
            f"{fmt_ms(r['c_ns'])} | {ratio_cell} | {p1} | {p2} | "
            f"{drift} | {delta} | {status} |")
    if SOURCE_AUDIT:
        add("")
        add("† = qlmc 源码做过手工调优（见第二节“源级手工补偿”）；"
            "PASSIVE 使比值偏保守、ACTIVE 使 qlmc 偏乐观。")
    add("")

    # ---- top-15
    add("## 六、Top-15 缺口（按 quelmara/C 降序）\n")
    excluded_notes = []
    if nc:
        excluded_notes.append("“源级不可比”项")
    if algorithmic:
        excluded_notes.append("algorithmic 项")
    if excluded_notes:
        add(f"> 已排除 {' 与 '.join(excluded_notes)}（见第二节）。\n")
    add("| # | 基准 | 说明 | Q (ms) | C (ms) | 比值 | 可信度 | 分类 | 投入 | 依据 |")
    add("|---|---|---|---:|---:|---:|---|---|---|---|")
    for i, r in enumerate(ranked, 1):
        pr = probe.get(r["bench"]) or {}
        cls = classify(r, probe)
        delta = pr.get("delta")
        evidence = cls.get("note", "")
        if delta and "Δ=" not in evidence:
            evidence = f"Δ={delta:.2f}×；" + evidence
        add(f"| {i} | `{r['bench']}` | {(r['desc'] or '').replace('|', '\\|')} | "
            f"{fmt_ms(r['q_ns'])} | {fmt_ms(r['c_ns'])} | "
            f"**{fmt_ratio(r['ratio'])}** | {confidence(r)} | {cls['category']} | "
            f"{cls['effort']} | {evidence} |")
    add("")

    # ---- 分类
    add("## 七、差距分类与预期投入\n")
    add("分类证据优先级：向量化探测 Δ（直接证据）> 题目语义（递归/线程/访存）"
        "> 比值大小。**比值本身不能证明原因**，所以每一类都写清证据来源。\n")
    add("| 类别 | Top-15 中的项 | 性质 | 预期投入 |")
    add("|---|---|---|---|")
    grouped = {}
    for r in ranked:
        cls = classify(r, probe)
        grouped.setdefault(cls["category"], []).append(r["bench"])
    effort_rank = {"S": 1, "M": 2, "L": 3}
    for cat, benches in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
        if "噪声" in cat:
            structural = "—"
        else:
            structural = "结构性" if any(
                classify(r, probe).get("structural") for r in ranked
                if r["bench"] in benches) else "可优化"
        effort = max((classify(r, probe)["effort"] for r in ranked
                      if r["bench"] in benches),
                     key=lambda e: effort_rank.get(e, 0), default="S")
        add(f"| {cat} | {', '.join('`' + b + '`' for b in benches)} | "
            f"{structural} | {effort} |")
    add("")
    add("投入口径：**S** = 1–3 天局部改动；**M** = 1–2 周（调用约定/循环优化/"
        "运行时例程）；**L** = 1 个月+（自动向量化器、线程运行时、内存子系统）。")
    add("")
    add("读法：")
    add("- **向量化（L）**：C 的 Δ 明显 >1，说明 C 赢在 SIMD。qlmc 当前是标量"
        "后端，靠零散优化追不平，必须上自动向量化（本目标的主线）。")
    add("- **递归/调用约定（M）**：递归题目的差距主要来自每次调用的"
        "序言/传参/返回开销；先看能否把简单递归的调用序列压到接近 C，"
        "再考虑内联/尾递归。")
    add("- **内存/访存（M）**：数组、矩阵、拷贝、扫描类；看寻址模式、"
        "冗余 load/store、运行时例程（memcpy 等）是否被内联。")
    add("- **线程运行时（L）**：线程创建/同步开销；若 C 用 pthread 而 qlmc"
        " 运行时更重，属运行时工程。")
    add("- **标量代码生成（S/M）**：没有向量化证据的小差距；优先看循环"
        "开销、寄存器分配、常量折叠等局部 codegen。")
    add("")
    add("**递归/线程项的位置**：v5.65.3 起 `b3_recursion`/`b77_rec_fib` 是 "
        "**algorithmic**（binrec c==1 DP 化，O(2^n)→O(n)，Q/C 不再有跨语言意义，"
        "不参与本表比值/Top-15）。守护“递归代码生成”这条线的补位项是 "
        "`b88_tree_recwalk`（2 次子调用 + 访存混合）与 `b89_grid_recursion`"
        "（二维递归，270 万次调用）；它们若进入 Top-15，属真实调用约定/序言差距。"
        "`b8_threads4` 是线程创建/同步开销（本表未对它做向量化探测）。")
    add("")
    add("**可优化差距的落点（按证据）**：")
    add("1. **if-conversion / 分支转 cmov**：`b62_pred_branch`（C 把 if 变 cmov）、"
        "`b65_random_walk`（部分 cmov）、`b13_collatz`（分支密集）。")
    add("2. **归纳变量强度削减**：`b62` 的 `i*7` 在 qlmc 每轮重新 `imul`，"
        "C 用 `i += 7` 的归纳变量。")
    add("3. **内联 + 常量传播**：`b57_pow_mod` 反汇编仍有 3 处 `div`（`mod` 是"
        "函数参数）；C 内联后 `1000003` 变成魔法乘。")
    add("4. **字符串运行时**：`b5_string`（int↔str）、`b46_strcat`（拼接）——"
        "C 侧是 libc，qlmc 侧是自带运行时，属运行时工程。")
    add("5. **寻址/循环开销**：`b28_matrix`、`b72_sort_insert`、`b18_insertion`、"
        "`b45_accumulate`——内层循环每轮多出的 load/store/比较。")
    add("")

    # ---- 可复跑
    add("## 八、复跑方法\n")
    add("```bash")
    add("# 1) 自举出与提交一致的 stage-2 编译器（已有 build/qlmc.exe 可跳过）")
    add("python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \\")
    add("        --target win -o build/qlmc_seed.exe")
    add("wine build/qlmc_seed.exe build bootstrap/qlmc/qlmc.qma \\")
    add("        --target win -o build/qlmc.exe")
    add("")
    add("# 2) 两趟全量基线（写 build/perf_vs_c/ 与 docs/reports/PERF-BASELINE.md）")
    add("python3 tools/dev/perf_vs_c.py")
    add("")
    add("# 3) 只重出报告（复用已有 JSON；改模板/补注释时用）")
    add("python3 tools/dev/perf_vs_c.py --reuse")
    add("")
    add("# 4) 等价的裸 run.py 命令（单趟）")
    add(f"python3 bench/speed/run.py --langs quelmara c --reps {args.reps} \\")
    add("        --json build/perf_vs_c/pass1/results.json \\")
    add("        --output-dir build/perf_vs_c/pass1/build --require-complete")
    add("```")
    add("")
    add("复跑注意：`build/qlmc.exe` 必须是 stage-2（qlmc 编自己）；"
        "stage-0 直接产出的种子编译器（约 10.9 MB）也能跑，但**不是**"
        "仓库产品链路常用的那一份。本报告记录的是 stage-2 的 sha256。")
    add("")

    # ---- 失败
    add("## 九、失败与缺项（逐项原因）\n")
    if invalid:
        for rec in invalid:
            add(f"- `{rec['bench']}`：{'；'.join(rec['reasons'])}")
    else:
        add(f"无。两趟、两侧、全部 {total} 项均成功且校验和一致。")
    add("")

    # ---- 附录 A：校验和
    add("## 附录 A：逐项校验和（同趟两语言 / 两趟之间）\n")
    add(f"<details><summary>展开 {total} 项校验和</summary>\n")
    add("| 基准 | 趟1 quelmara | 趟1 C | 趟2 quelmara | 趟2 C | 全等 |")
    add("|---|---|---|---|---|---|")
    def _ck_text(value):
        # 有些基准的校验和是多行（如 b4_array 两个合计值）；表格里必须压成一行。
        if value is None:
            return "—"
        return str(value).replace("|", "\\|").replace("\n", "<br>")
    for r in rows:
        cells = []
        for n in (1, 2):
            pp = r["per_pass"].get(n) or {}
            cells.append((pp.get("quelmara") or {}).get("checksum"))
            cells.append((pp.get("c") or {}).get("checksum"))
        ck1q, ck1c, ck2q, ck2c = cells
        same = (ck1q is not None and ck1q == ck1c == ck2q == ck2c)
        vals = [_ck_text(x) for x in cells]
        add(f"| `{r['bench']}` | " + " | ".join(vals) + f" | {'✓' if same else '✗'} |")
    add("")
    add("</details>\n")

    add("## 附录 B：原始数据与指纹\n")
    for p in passes:
        add(f"- 趟{p['n']}：[`{os.path.relpath(p['json'], ROOT)}`]"
            f"（sha256 `{sha_or_dash(p['json'])}`，rc={p['rc']}）")
    add(f"- 本报告生成命令：`{' '.join(sys.argv)}`")
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help=f"产物目录（默认 {os.path.relpath(DEFAULT_OUT, ROOT)}）")
    ap.add_argument("--report", default=DEFAULT_REPORT,
                    help=f"报告路径（默认 {os.path.relpath(DEFAULT_REPORT, ROOT)}）")
    ap.add_argument("--passes", type=int, default=2, help="趟数（默认 2）")
    ap.add_argument("--reps", type=int, default=5,
                    help="每趟每项重复次数，取最小值（默认 5）")
    ap.add_argument("--only", nargs="*", default=None,
                    help="只跑这些基准 id（默认全量 78 项；algorithmic 项也可单独跑）")
    ap.add_argument("--timeout", type=float, default=300.0,
                    help="单次基准运行超时秒（默认 300）")
    ap.add_argument("--pass-timeout", type=float, default=7200.0,
                    help="单趟总超时秒（默认 7200）")
    ap.add_argument("--reuse", action="store_true",
                    help="不重跑，复用 --out 下已有的 pass*/results.json 重出报告")
    ap.add_argument("--vec-probe", type=int, default=15, metavar="N",
                    help="对 top-N 差距项做向量化探测（0 = 关，默认 15）")
    ap.add_argument("--vec-threshold", type=float, default=1.08,
                    help="判定“靠向量化”的 Δ 阈值（默认 1.08）")
    ap.add_argument("--qlmc", default=os.environ.get("QLMC")
                    or os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc.exe 路径（默认 build/qlmc.exe）")
    ap.add_argument("--cc", default="gcc -O2",
                    help="C 编译器命令（默认 'gcc -O2'；会同时用于探测）")
    args = ap.parse_args()

    if not os.path.isabs(args.out):
        args.out = os.path.join(ROOT, args.out)
    if not os.path.isabs(args.report):
        args.report = os.path.join(ROOT, args.report)
    if args.reps <= 0:
        ap.error("--reps 必须为正")
    if args.passes <= 0:
        ap.error("--passes 必须为正")
    args.qlmc = os.path.abspath(args.qlmc)
    if not os.path.exists(args.qlmc):
        print(f"[fatal] 找不到 qlmc：{args.qlmc}\n"
              f"        先自举：python3 tools/stage0/qlm_cli.py build "
              f"bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe")
        return 2

    c_cmd = os.environ.get("CC", args.cc).split()
    env = dict(os.environ)
    env["QLMC"] = args.qlmc
    env["CC"] = " ".join(c_cmd)
    wine = shutil.which("wine") or shutil.which("wine64")
    if wine:
        env["WINE"] = wine

    if not os.path.exists(os.path.join(args.out)):
        os.makedirs(args.out, exist_ok=True)
    env_info = env_meta(args, c_cmd)
    print(f"[env] {env_info['system']} {env_info['machine']} {env_info['nproc']}c "
          f"| {env_info['cpu']}")
    print(f"[env] qlmc={os.path.relpath(args.qlmc, ROOT)} "
          f"sha256={env_info['qlmc_sha256'][:16]}… | CC={' '.join(c_cmd)}")
    print(f"[env] 两趟 × min-of-{args.reps}，共 {args.passes} 趟；"
          f"输出 {os.path.relpath(args.out, ROOT)}")

    benches, algorithmic = load_run_corpus()
    if benches and not args.only and len(benches) != EXPECTED_BENCHES:
        print(f"[warn] run.py 的 BENCHES 是 {len(benches)} 项，"
              f"而本脚本预期 {EXPECTED_BENCHES} 项")

    passes = []
    reuse_payload = None
    if args.reuse:
        summary_path = os.path.join(args.out, "summary.json")
        if os.path.exists(summary_path):
            try:
                with open(summary_path, encoding="utf-8") as f:
                    reuse_payload = json.load(f)
                if reuse_payload.get("env"):
                    env_info = reuse_payload["env"]
                print("[reuse] 复用已有 summary.json 的环境指纹与向量化探测")
            except (OSError, ValueError) as exc:
                print(f"[reuse] summary.json 不可用（{exc}），只复用 pass JSON")
        for n in range(1, args.passes + 1):
            d = os.path.join(args.out, f"pass{n}")
            info = {"n": n, "json": os.path.join(d, "results.json"),
                    "log": os.path.join(d, "run.log"), "rc": 0,
                    "elapsed": 0.0, "load0": loadavg(),
                    "load1": loadavg(), "error": ""}
            meta_path = os.path.join(d, "meta.json")
            if os.path.exists(meta_path):
                try:
                    with open(meta_path, encoding="utf-8") as f:
                        saved = json.load(f)
                    for key in ("rc", "elapsed", "load0", "load1", "cmd"):
                        if key in saved:
                            info[key] = saved[key]
                except (OSError, ValueError):
                    print(f"[reuse] pass{n}/meta.json 不可读，沿用空环境")
            passes.append(info)
        print("[reuse] 复用已有 pass*/results.json，不重跑基准")
    else:
        for n in range(1, args.passes + 1):
            passes.append(invoke_pass(n, args.passes, args, env))

    rows, _ = build_model(args, passes, benches, algorithmic)
    if not rows:
        print("[fatal] 没有任何基准结果可分析；看各趟 run.log")
        return 1

    summary = summarize(rows)
    if args.reuse and args.vec_probe <= 0:
        probe = {}
    elif args.reuse and isinstance((reuse_payload or {}).get("probe"), dict):
        probe = reuse_payload["probe"]
    elif args.vec_probe > 0:
        probe = probe_vectorization(
            rows, args, c_cmd,
            {r["bench"]: (r["per_pass"].get(1, {}).get("c") or {}).get("checksum")
             for r in rows if r["valid"]})
    else:
        probe = {}
    text = render_report(args, env_info, passes, rows, summary, probe)
    os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n")
    print(f"[report] {os.path.relpath(args.report, ROOT)} "
          f"({len(text.splitlines())} 行)")

    # 机器可读汇总（不随提交走，供后续趋势脚本用）
    summary_path = os.path.join(args.out, "summary.json")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "env": env_info,
        "args": vars(args),
        "passes": [{k: p.get(k) for k in ("n", "rc", "elapsed", "json", "log")}
                   for p in passes],
        "summary": summary,
        "algorithmic": algorithmic,
        "expected_benches": EXPECTED_BENCHES,
        "probe": probe,
        "rows": rows,
    }
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"[json] {os.path.relpath(summary_path, ROOT)}")

    if summary.get("n"):
        algo_note = (f"（另有 {summary.get('n_algorithmic', 0)} 项 algorithmic "
                     f"不计比值）" if summary.get("n_algorithmic") else "")
        print(f"\n有效 {summary['n']}/{len(rows)} 项{algo_note} | 中位数 "
              f"{fmt_ratio(summary['median'])} | 几何均值 "
              f"{fmt_ratio(summary['geomean'])} | ≤1.10× "
              f"{summary['le_110']} | >2× {summary['gt_200']}")
        print("\nTop 10 缺口：")
        for r in sorted((r for r in rows if r["valid"]
                         and r.get("comparable", True)
                         and not r.get("algorithmic")),
                        key=lambda r: r["ratio"], reverse=True)[:10]:
            pr = probe.get(r["bench"]) or {}
            delta = f" Δ={pr['delta']:.2f}×" if pr.get("delta") else ""
            print(f"  {r['bench']:<20} {fmt_ratio(r['ratio']):>8}  "
                  f"Q={fmt_ms(r['q_ns']):>10}ms C={fmt_ms(r['c_ns']):>10}ms{delta}")

    bad = [r for r in rows if not r["valid"]]
    if bad or (not args.only and len(rows) != EXPECTED_BENCHES):
        print(f"\n[exit 1] {len(bad)} 项失败/缺项；详见报告第九节。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
