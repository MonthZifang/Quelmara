#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diff_sweep.py —— stage-0 与 stage-1（qlmc）**四格**逐字节差分扫描

为什么存在
==========
第一阶段「统一核心」的总任务是收掉两条轨道（stage-0 = `tools/stage0/*.py`，
stage-1 = `bootstrap/qlmc/qlmc.qma`）之间的全部语义/平台分叉，方法只有一条：
**同一份源码两侧各编一次，跑起来逐字节 diff**。

现在这条路是**手工**的：

* `tests/qlmc_test.py` 只跑 `CASES` 里**登记过**的夹具（PE 侧）；
* `tests/elf_diff.py` 只从 `CASES` 反查用例（ELF 侧）；
* 于是新写的 `tests/selfhost/s*.qma` 只要忘了登记就**永远不会被差分** ——
  `s51_fs`（v4.254）与 `s57_parfor`（v4.255 的 §7.59）都是这么躲过门禁的：
  "夹具存在，但没进对应门禁"。这个项目里它是**反复发生**的失败形态。

本脚本把这一步自动化：给一个目录（或一串文件）就能扫，**不需要注册**，
四格全跑、逐字节比、分叉逐条报。`docs/07-gaps.md` §7.58 想要的
"扫 `tests/selfhost/*.qma` 看哪些没进 CASES" 的门禁，可以在这个工具上加。

判据（硬判据只有两条）
======================
对每个夹具跑四格：

    ① stage-0 → PE   （`--target win`）    + wine 运行
    ② qlmc    → PE   （`--target pe`）      + wine 运行
    ③ stage-0 → ELF  （`--target native`） + 直接 execve
    ④ qlmc    → ELF  （`--target elf`）    + 直接 execve

比较 **stdout（带日期的 ISO 时间戳归一化后）逐字节 + 退出码**（不比 stderr：wine 会往里写噪声，
而且诊断文本本来就不是契约）。

* **PE 格判据**：② 与 ① 逐字节一致 —— 产品链路（qlmc 出 PE）对不对就看这条；
* **ELF 格判据**：④ 与 ③ 逐字节一致 —— 后端语义（qlmc 出 ELF）对不对；
* **横向信息**（`横①↔③` 列，**不参与退出码**）：① 与 ③ 是否一致，也就是
  stage-0 自己 PE/ELF 两后端有没有分叉。它通常是 `same`；出现 `diff` 是
  一个有价值的侦察线索（说明平台差异，不一定是缺陷）。

无法判定的情形（不冒充红）：

* 一侧编不过、另一侧编得过 → **DIFF**（能力分叉，红）；
* 两侧都编不过 → **SKIP**（典型是平台专属夹具：`@ffi` 在 ELF 上、`syscall`
  在 PE 上本来就编不出，见 `docs/08-handoff.md` §4.6）；
* 两侧运行都超时 → **SKIP**；只有一侧超时 → **DIFF**。

用法
====
    # 默认：扫 tests/selfhost/s*.qma（不用注册）
    python3 tools/dev/diff_sweep.py

    # 任意目录下的探针
    python3 tools/dev/diff_sweep.py --dir build/harness/negative

    # tests/ 根目录那 228 个（只扫顶层，不进 selfhost/ —— 那批由 CASES 管）
    python3 tools/dev/diff_sweep.py --dir tests

    # 只跑名字含某子串的（可给多次）
    python3 tools/dev/diff_sweep.py --only f64 --only map

    # 直接给文件
    python3 tools/dev/diff_sweep.py tests/selfhost/s1_basics.qma examples/fib.qma

    # 用快照下来的编译器（别人可能随时重建 build/qlmc.exe）
    cp build/qlmc.exe build/harness/qlmc.exe
    python3 tools/dev/diff_sweep.py --qlmc build/harness/qlmc.exe -j 4

    # 只看会扫哪些文件
    python3 tools/dev/diff_sweep.py --list

退出码：全一致 = 0；有任何分叉 = 1；工具自身无法开工（缺 qlmc / 缺 wine /
没有夹具）= 2。超时（默认编译 120 s / 运行 10 s）不会中断扫描，收集完再汇总。**超时的运行会自动
重试一次**（`--retry`，默认 1）：本机是小机器，多个 wine 并发时偶发假超时
（实测 `s12_ffi` 在 `-j 3` 下超时、串行复跑 3 次全绿）；真的挂死会两次都超时，
仍然判红 —— 重试只用来滤掉"进程真的没在 10 s 内退出"之外的调度噪声。

平台边界
========
* **Linux**：PE 产物必须显式走 wine —— `binfmt_misc` 的 `MZ` handler 会把
  `argv[0]` 重复塞进去，qlmc 于是把 `build` 当成源文件名（见
  `tests/qlmc_test.py::_exe_runner` 的注释与 `tests/elf_diff.py`）。
* **Windows**：PE 直接跑；ELF 在本机不能 execve，ELF 格整体记 SKIP。
* 两边产物统一补 `0o755`：stage-0 写出来的文件默认没有可执行位。

临时产物全部落在 `--work-dir`（默认 `build/harness/work/`）：每个夹具一个
子目录，编译失败的日志、分叉两侧的 stdout 都留在里面，方便直接接手侦察。
"""
import argparse
import concurrent.futures
import difflib
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = sys.executable

# v5.28（BACKLOG B009）：stdout 时间戳归一化。规则只收"带日期的 ISO 时刻"，
# 见 `tests/qlm_stdout_norm.py` 头的边界说明；不归一路径/十进制数/空白 ——
# 那是 stderr 诊断比较的规则（`tests/qlm_diag_norm.py`），拿来比 stdout 会把
# `print(1)` / `print(2)` 判成相等。`ts_same` 只表示"仅时间戳不同"。
sys.path.insert(0, os.path.join(ROOT, "tests"))
from qlm_stdout_norm import compare_stdout  # noqa: E402
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
SELFHOST = os.path.join(ROOT, "tests", "selfhost")
DEFAULT_WORK = os.path.join(ROOT, "build", "harness", "work")

# 四个格子的键、编译器、目标与产物文件名。顺序就是输出顺序。
CELLS = [
    ("s0_pe", "① stage-0 → PE ", ["--target", "win"], "s0_pe.exe"),
    ("q_pe", "② qlmc    → PE ", ["--target", "pe"], "q_pe.exe"),
    ("s0_elf", "③ stage-0 → ELF", ["--target", "native"], "s0_elf"),
    ("q_elf", "④ qlmc    → ELF", ["--target", "elf"], "q_elf"),
]
# 两条硬判据：(名字, 左格, 右格, 左标, 右标)
JUDGES = [
    ("PE", "s0_pe", "q_pe", "① stage-0 → PE", "② qlmc → PE"),
    ("ELF", "s0_elf", "q_elf", "③ stage-0 → ELF", "④ qlmc → ELF"),
]
CAN_RUN_ELF = os.name != "nt"


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def _dw(s):
    """显示宽度：东亚宽字符算 2 列，让中文表头也能对齐。"""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def _pad(s, width):
    return s + " " * max(0, width - _dw(s))


def _rel(path):
    try:
        rel = os.path.relpath(path, ROOT)
    except ValueError:
        return path
    return path if rel.startswith("..") else rel.replace(os.sep, "/")


def _unlink(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _chmod_x(path):
    try:
        os.chmod(path, 0o755)
    except OSError:
        pass


def _artifact_ok(path):
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def _sanitize(rel):
    """把相对路径变成安全的目录名（气隙：长度 + 短哈希防撞）。"""
    stem = "".join(c if c.isalnum() or c in "-._" else "_" for c in rel.replace(os.sep, "/"))
    if len(stem) > 80:
        stem = stem[:72] + "_" + hashlib.md5(rel.encode("utf-8")).hexdigest()[:6]
    return stem or "src"


def _wine_noise(line):
    """wine 固定往 stderr 写的、与夹具无关的噪声行。"""
    s = line.strip()
    return (not s) or ("XDG_RUNTIME_DIR" in s) or s.startswith("wine:") or s.startswith("err:")


def _diag_tail(r, n=6):
    """编译/运行失败时的关键诊断行（滤掉 wine 噪声，各流取尾部）。"""
    lines = []
    for stream in (r.get("stderr") or b"", r.get("stdout") or b""):
        for line in stream.decode("utf-8", "replace").splitlines():
            if not _wine_noise(line):
                lines.append(line.rstrip())
    return lines[-n:]


def _run(argv, timeout, env, cwd=ROOT):
    """跑一个子进程，超时/执行失败都变成可汇总的结果，不抛异常。"""
    t0 = time.perf_counter()
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout, env=env)
        return {
            "status": "ok",
            "rc": p.returncode,
            "stdout": p.stdout or b"",
            "stderr": p.stderr or b"",
            "ms": (time.perf_counter() - t0) * 1000.0,
            "argv": argv,
        }
    except subprocess.TimeoutExpired as ex:
        return {
            "status": "timeout",
            "rc": None,
            "stdout": ex.stdout or b"",
            "stderr": ex.stderr or b"",
            "ms": (time.perf_counter() - t0) * 1000.0,
            "argv": argv,
        }
    except OSError as ex:
        return {
            "status": "exec-error",
            "rc": None,
            "stdout": b"",
            "stderr": str(ex).encode("utf-8", "replace"),
            "ms": (time.perf_counter() - t0) * 1000.0,
            "argv": argv,
        }


# --------------------------------------------------------------------------
# 发现
# --------------------------------------------------------------------------
def discover(files, dir_path, only, recursive=False):
    """收集要扫的 `.qma`：显式文件 + `--dir`（或默认 tests/selfhost/s*.qma）。

    `--dir` 默认**只扫顶层**（`*.qma`）—— `--dir tests` 因此正好覆盖
    `tests/` 根目录那 228 个（selfhost 子目录由 CASES 管，不该被重复扫）；
    加 `--recursive` 才递归（`**/*.qma`）。
    """
    found = []
    if files:
        for f in files:
            p = f if os.path.isabs(f) else os.path.join(ROOT, f)
            found.append(os.path.abspath(p))
    if dir_path:
        d = dir_path if os.path.isabs(dir_path) else os.path.join(ROOT, dir_path)
        pat = "**/*.qma" if recursive else "*.qma"
        found.extend(os.path.abspath(p)
                     for p in glob.glob(os.path.join(d, pat), recursive=recursive))
    elif not files:
        found.extend(os.path.abspath(p) for p in glob.glob(os.path.join(SELFHOST, "s*.qma")))

    subs = [s for s in (only or []) if s]
    uniq, seen = [], set()
    for p in sorted(found):  # 排序：同一份目录每次扫出来的顺序必须一样
        if p in seen:
            continue
        seen.add(p)
        if subs and not any(s in _rel(p) for s in subs):
            continue
        uniq.append(p)
    return uniq


# --------------------------------------------------------------------------
# 四格：编译 + 运行
# --------------------------------------------------------------------------
def _build_argv(ctx, key, src, out):
    src_arg = _rel(src)
    if key.startswith("s0_"):
        target = dict(s0_pe="win", s0_elf="native")[key]
        argv = [PY, CLI, "build", src_arg, "--target", target, "-o", _rel(out)]
        if not ctx["cache"]:
            argv.append("--no-cache")
        return argv
    # qlmc 是 PE，Linux 上必须走 wine（binfmt 的 MZ handler 会重复 argv[0]）
    return ctx["qlmc_runner"] + ["build", src_arg, "-o", _rel(out)] + dict(
        q_pe=["--target", "pe"], q_elf=["--target", "elf"])[key]


def _run_argv(ctx, path, is_pe):
    if is_pe and ctx["wine"]:
        return [ctx["wine"], path]
    return [path]


def _one_cell(ctx, key, src, work):
    """编译一格；编成功就地跑起来。任何失败都变成 status，不中断扫描。"""
    cell = {
        "key": key,
        "status": "ok",
        "rc": None,
        "stdout": b"",
        "stderr": b"",
        "diag": [],
        "build_ms": 0.0,
        "run_ms": 0.0,
        "retries": 0,
        "out": os.path.join(work, dict((k, name) for k, _, _, name in CELLS)[key]),
    }
    _unlink(cell["out"])
    build_argv = _build_argv(ctx, key, src, cell["out"])
    cell["build_cmd"] = build_argv
    b = _run(build_argv, ctx["compile_timeout"], ctx["env"])
    cell["build_ms"] = b["ms"]
    if b["status"] != "ok" or b["rc"] != 0 or not _artifact_ok(cell["out"]):
        cell["status"] = "compile-fail" if b["status"] == "ok" else b["status"]
        cell["rc"] = b["rc"]
        cell["stdout"] = b["stdout"]
        cell["stderr"] = b["stderr"]
        cell["diag"] = _diag_tail(b)
        _write_text(cell["out"] + ".build.log",
                    "argv: %r\nrc: %r\n--- stdout ---\n%s\n--- stderr ---\n%s\n" % (
                        b["argv"], b["rc"],
                        b["stdout"].decode("utf-8", "replace"),
                        b["stderr"].decode("utf-8", "replace")))
        return cell

    _chmod_x(cell["out"])
    argv = _run_argv(ctx, cell["out"], is_pe=key.endswith("pe"))
    cell["run_cmd"] = argv
    r = _run(argv, ctx["run_timeout"], ctx["env"])
    # 只在**运行超时**上重试（wine 并发时偶发假超时）。编译失败/输出不同不重试 ——
    # 那两类是确定的判据，重试只会拖长扫描。
    while r["status"] == "timeout" and cell["retries"] < ctx["retry"]:
        cell["retries"] += 1
        r = _run(argv, ctx["run_timeout"], ctx["env"])
    cell["run_ms"] = cell["run_ms"] + r["ms"]
    cell["rc"] = r["rc"]
    cell["stdout"] = r["stdout"]
    cell["stderr"] = r["stderr"]
    if r["status"] != "ok":
        cell["status"] = r["status"]
        cell["diag"] = _diag_tail(r)
    return cell


def _write_text(path, text):
    try:
        with open(path, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
    except OSError:
        pass


def _error_result(rel, path, msg):
    """无法判定的夹具（缺文件 / harness 异常）：单独记 ERROR，不混进 SKIP。"""
    return {"rel": rel, "name": os.path.basename(path), "path": path, "work": "",
            "error": msg, "ms": 0.0,
            "cells": {},
            "PE": {"verdict": "ERROR", "reason": msg, "a": None, "b": None},
            "ELF": {"verdict": "ERROR", "reason": msg, "a": None, "b": None},
            "cross": "-"}


def _judge(a, b):
    """一格判据：返回 (verdict, 理由)。verdict ∈ OK / DIFF / SKIP。"""
    for c in (a, b):
        if c["status"] == "skip":
            return "SKIP", c.get("skip_reason", "无法执行（平台限制）")
    af = a["status"] == "compile-fail"
    bf = b["status"] == "compile-fail"
    if af and bf:
        return "SKIP", "两侧都编不过"
    if af or bf:
        return "DIFF", "能力分叉：一侧编不过、一侧编得过"
    at = a["status"] == "timeout"
    bt = b["status"] == "timeout"
    if at and bt:
        return "SKIP", "两侧运行都超时"
    if at or bt:
        return "DIFF", "运行超时的只有一侧"
    if a["status"] == "exec-error" or b["status"] == "exec-error":
        return "DIFF", "一侧产物无法执行"
    rc_same = a["rc"] == b["rc"]
    # v5.28（B009）：时间戳只抹"带日期的 ISO 时刻"；`diff` 仍是逐字节不等。
    out_cmp = compare_stdout(a["stdout"], b["stdout"])
    out_same = out_cmp != "diff"
    if rc_same and out_same:
        if out_cmp == "same":
            return "OK", "stdout 逐字节一致"
        return "OK", "stdout 仅 ISO 时间戳不同（归一化后一致）"
    if not rc_same and not out_same:
        return "DIFF", "stdout 与退出码都不同"
    if not rc_same:
        return "DIFF", "退出码不同（stdout 相同）"
    return "DIFF", "stdout 不同（退出码相同）"


def _cross(a, b):
    """横向信息：stage-0 自己的 PE/ELF 有没有分叉（不参与退出码）。"""
    if a["status"] != "ok" or b["status"] != "ok":
        return "-"
    # 时间戳夹具在 PE/ELF 两次运行间也必然不同；归一化后仍不同才是真分叉。
    same = (a["rc"] == b["rc"]
            and compare_stdout(a["stdout"], b["stdout"]) != "diff")
    return "same" if same else "diff"


def _scan_one(ctx, path):
    """一个夹具的完整四格扫描（这是并行任务的最小单位）。"""
    t0 = time.perf_counter()
    rel = _rel(path)
    if not os.path.isfile(path):
        return _error_result(rel, path, "文件不存在")
    work = os.path.join(ctx["work"], _sanitize(rel))
    shutil.rmtree(work, ignore_errors=True)
    try:
        os.makedirs(work, exist_ok=True)
    except OSError as ex:
        return {"rel": rel, "name": os.path.basename(path), "path": path, "work": work,
                "error": "无法创建产物目录：%s" % ex, "ms": 0.0}

    cells = {}
    for key, _label, _target, _name in CELLS:
        if key.endswith("elf") and not CAN_RUN_ELF:
            cells[key] = {"key": key, "status": "skip", "skip_reason": "当前平台不能 execve ELF",
                          "rc": None, "stdout": b"", "stderr": b"", "diag": [],
                          "build_ms": 0.0, "run_ms": 0.0, "retries": 0, "out": "",
                          "build_cmd": [], "run_cmd": []}
            continue
        cells[key] = _one_cell(ctx, key, path, work)

    res = {"rel": rel, "name": os.path.basename(path), "path": path, "work": work,
           "cells": cells, "error": None, "ms": (time.perf_counter() - t0) * 1000.0}
    for label, ka, kb, la, lb in JUDGES:
        verdict, reason = _judge(cells[ka], cells[kb])
        res[label] = {"verdict": verdict, "reason": reason, "a": cells[ka], "b": cells[kb],
                      "label_a": la, "label_b": lb}
    res["cross"] = _cross(cells["s0_pe"], cells["s0_elf"])
    return res


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------
def _cell_text(c):
    if c["status"] == "ok":
        return "rc%d" % c["rc"]
    if c["status"] == "compile-fail":
        return "F"
    if c["status"] == "timeout":
        return "T"
    if c["status"] == "skip":
        return "-"
    return "E"


def _rc_text(c):
    return "-" if c["rc"] is None else str(c["rc"])


def _first_diff(a, b):
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            return i
    return n if len(a) != len(b) else -1


def _print_details(res, out, max_lines, run_timeout):
    """把两条判据里翻红的那条展开：两侧 rc / 字节数、stdout diff、编译诊断。"""
    for label, ka, kb, la, lb in JUDGES:
        j = res.get(label)
        if not j or j["verdict"] != "DIFF":
            continue
        a, b = j["a"], j["b"]
        out.append("")
        out.append("[%s 分叉] %s —— %s" % (label, res["rel"], j["reason"]))
        for tag, c in ((la, a), (lb, b)):
            if c["status"] == "compile-fail":
                out.append("  %s  编译失败 rc=%s（无产物）" % (tag, _rc_text(c)))
            elif c["status"] == "timeout":
                out.append("  %s  运行超时（>%.0fs）stdout %d 字节"
                           % (tag, run_timeout, len(c["stdout"])))
            elif c["status"] == "exec-error":
                out.append("  %s  无法执行" % tag)
            else:
                out.append("  %s  rc=%s  stdout %d 字节  编译 %.0fms / 运行 %.0fms"
                           % (tag, _rc_text(c), len(c["stdout"]), c["build_ms"], c["run_ms"]))

        # 一侧编不过：把编译器的诊断亮出来（这才是能力分叉的线索）
        for tag, c in ((la, a), (lb, b)):
            if c["status"] != "compile-fail":
                continue
            out.append("  --- %s 编译诊断（尾部 %d 行）---" % (tag, len(c["diag"])))
            for line in c["diag"] or ["（编译器没有输出任何诊断）"]:
                out.append("    " + line)

        # 两侧都有产物：stdout diff（"前若干行"按 --diff-lines 截断）
        if a["status"] == "ok" and b["status"] == "ok":
            if a["rc"] != b["rc"]:
                out.append("  退出码：%s=%s  %s=%s" % (la, _rc_text(a), lb, _rc_text(b)))
            off = _first_diff(a["stdout"], b["stdout"])
            if off >= 0:
                out.append("  首个不同字节偏移：%d" % off)
            out.extend(_stdout_diff_lines(a["stdout"], b["stdout"], la, lb, max_lines))
            # 两侧 stdout 落盘，侦察员不用重跑
            _write_bytes(os.path.join(res["work"], "%s.stdout" % ka), a["stdout"])
            _write_bytes(os.path.join(res["work"], "%s.stdout" % kb), b["stdout"])


def _write_bytes(path, data):
    try:
        with open(path, "wb") as f:
            f.write(data)
    except OSError:
        pass


def _stdout_diff_lines(a_bytes, b_bytes, la, lb, max_lines):
    a_lines = a_bytes.decode("utf-8", "replace").splitlines()
    b_lines = b_bytes.decode("utf-8", "replace").splitlines()
    diff = list(difflib.unified_diff(a_lines, b_lines, fromfile=la, tofile=lb, lineterm="", n=1))
    if not diff:
        # 逐行看不出差别（例如只差结尾换行 / 非文本字节）：退化成 repr
        return ["  --- stdout 原始片段（diff 无行级差异）---",
                "    %s=%r" % (la, a_bytes[:200]),
                "    %s=%r" % (lb, b_bytes[:200])]
    head = ["  --- stdout diff（- 左 / + 右）---"]
    body = ["  " + line for line in diff[:max_lines]]
    if len(diff) > max_lines:
        body.append("  ...（还有 %d 行，--diff-lines 可调）" % (len(diff) - max_lines))
    return head + body


def _render_table(results, out):
    header = ["文件", "PE①", "PE②", "PE 判", "ELF③", "ELF④", "ELF 判", "横①↔③"]
    rows = []
    for res in results:
        if res.get("error"):
            rows.append([res["rel"], "?", "?", "ERROR", "?", "?", "ERROR", res["error"][:20]])
            continue
        cells = res["cells"]
        rows.append([
            res["rel"],
            _cell_text(cells["s0_pe"]), _cell_text(cells["q_pe"]), res["PE"]["verdict"],
            _cell_text(cells["s0_elf"]), _cell_text(cells["q_elf"]), res["ELF"]["verdict"],
            res["cross"],
        ])
    widths = [_dw(header[i]) for i in range(len(header))]
    for row in rows:
        for i, v in enumerate(row):
            widths[i] = max(widths[i], _dw(v))
    out.append("  ".join(_pad(h, widths[i]) for i, h in enumerate(header)).rstrip())
    out.append("  ".join("-" * widths[i] for i in range(len(header))))
    for row in rows:
        out.append("  ".join(_pad(v, widths[i]) for i, v in enumerate(row)).rstrip())


def _counts(results, key):
    tally = {"OK": 0, "DIFF": 0, "SKIP": 0}
    for res in results:
        if res.get("error"):
            continue
        tally[res[key]["verdict"]] += 1
    return tally


def _cell_stats(results):
    tally = {"ok": 0, "compile-fail": 0, "timeout": 0, "exec-error": 0, "skip": 0}
    for res in results:
        for c in (res.get("cells") or {}).values():
            tally[c["status"]] = tally.get(c["status"], 0) + 1
    return tally


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="stage-0 与 qlmc 的四格（PE/ELF × 两侧）逐字节差分扫描",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="退出码：0 全一致 ｜ 1 有分叉 ｜ 2 工具无法开工\n"
               "格图例：rcN=运行退出码  F=编译失败  T=运行超时  E=无法执行  -=平台不支持\n"
               "判据图例：OK=逐字节一致  DIFF=分叉（红）  SKIP=两侧都编不过/都超时（无分叉可测）")
    ap.add_argument("files", nargs="*", help="直接给源文件（省略则按 --dir 或默认 tests/selfhost/s*.qma）")
    ap.add_argument("--dir", help="扫该目录下的 *.qma（默认只扫顶层；加 --recursive 递归）")
    ap.add_argument("--recursive", action="store_true",
                    help="--dir 时递归进子目录（默认 False；--dir tests 顶层=228 个）")
    ap.add_argument("--only", action="append", default=[], metavar="子串",
                    help="只跑相对路径含该子串的夹具，可重复")
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="qlmc 产物（默认 build/qlmc.exe）")
    ap.add_argument("--work-dir", default=DEFAULT_WORK, help="临时产物目录（默认 build/harness/work）")
    ap.add_argument("--jobs", "-j", type=int, default=1, help="并发文件数（默认 1=串行）")
    ap.add_argument("--timeout", type=float, default=10.0, help="每个运行的超时秒数（默认 10）")
    ap.add_argument("--compile-timeout", type=float, default=120.0, help="每次编译的超时秒数（默认 120）")
    ap.add_argument("--cache", action="store_true",
                    help="允许 stage-0 用增量缓存（默认关：QLM_NO_CACHE=1，避免与他人争用 .qlmcache）")
    ap.add_argument("--diff-lines", type=int, default=60, help="每个分叉最多打印的 diff 行数（默认 60）")
    ap.add_argument("--retry", type=int, default=1,
                    help="运行超时后额外重试次数（默认 1；0=不重试。只对超时生效）")
    ap.add_argument("--list", action="store_true", help="只列出将要扫描的文件")
    ap.add_argument("--verbose", "-v", action="store_true", help="打印每个格的命令与耗时")
    args = ap.parse_args(argv)

    files = discover(args.files, args.dir, args.only, args.recursive)
    if args.list:
        for p in files:
            print(_rel(p))
        return 0
    if not files:
        print("diff_sweep: 没有匹配到任何 .qma —— 检查 --dir / --only / 文件参数", file=sys.stderr)
        return 2
    if not os.path.isfile(CLI):
        print("diff_sweep: 找不到 stage-0 入口 %s" % _rel(CLI), file=sys.stderr)
        return 2

    qlmc = args.qlmc if os.path.isabs(args.qlmc) else os.path.join(ROOT, args.qlmc)
    qlmc = os.path.abspath(qlmc)
    if not os.path.isfile(qlmc):
        print("diff_sweep: 找不到 qlmc 产物 %s\n"
              "  先构建（CI/Windows）或从 build/qlmc.exe 拷一份：\n"
              "  cp build/qlmc.exe build/harness/qlmc.exe" % _rel(qlmc), file=sys.stderr)
        return 2
    wine = None
    if os.name != "nt":
        wine = shutil.which("wine")
        if wine is None:
            print("diff_sweep: Linux 上 PE 格必须走 wine，但 PATH 里没有 wine\n"
                  "  PE 格是产品链路的判据，缺 wine 无法判定。", file=sys.stderr)
            return 2
    if not CAN_RUN_ELF:
        print("diff_sweep: 当前平台不能 execve ELF，ELF 格会记 SKIP", file=sys.stderr)

    env = dict(os.environ)
    env["WINEDEBUG"] = "-all"          # wine 的调试输出只会拖慢启动、污染 stderr
    if not args.cache:
        env["QLM_NO_CACHE"] = "1"

    work = args.work_dir if os.path.isabs(args.work_dir) else os.path.join(ROOT, args.work_dir)
    os.makedirs(work, exist_ok=True)

    ctx = {
        "qlmc": qlmc,
        "qlmc_runner": [wine, qlmc] if wine else [qlmc],
        "wine": wine,
        "env": env,
        "work": work,
        "cache": args.cache,
        "compile_timeout": args.compile_timeout,
        "run_timeout": args.timeout,
        "retry": max(0, args.retry),
    }

    try:
        qlmc_md5 = hashlib.md5(open(qlmc, "rb").read()).hexdigest()
    except OSError:
        qlmc_md5 = "?"

    t_start = time.time()
    total = len(files)
    print("diff_sweep.py —— stage-0 vs qlmc 四格逐字节差分")
    print("  仓库    : %s" % ROOT)
    print("  qlmc    : %s（%d 字节, md5 %s）"
          % (_rel(qlmc), os.path.getsize(qlmc), qlmc_md5))
    print("  stage-0 : %s" % _rel(CLI))
    print("  夹具    : %d 个%s" % (total, "（--only %s）" % " ".join(args.only) if args.only else ""))
    print("  超时    : 编译 %.0fs / 运行 %.0fs    并发 %d" % (args.compile_timeout, args.timeout, max(1, args.jobs)))
    print("  产物    : %s" % _rel(work))
    print("")

    results = [None] * total

    def progress(idx, res):
        if res.get("error"):
            print("[%*d/%d] %s  ERROR %s" % (len(str(total)), idx + 1, total,
                                             _pad(res["rel"], 34), res["error"]))
            return
        retried = any(c.get("retries") for c in (res.get("cells") or {}).values())
        print("[%*d/%d] %s  PE %-5s ELF %-5s %5.1fs%s" % (
            len(str(total)), idx + 1, total, _pad(res["rel"], 34),
            res["PE"]["verdict"], res["ELF"]["verdict"], res["ms"] / 1000.0,
            "  [超时重试]" if retried else ""))
        if not args.verbose:
            return
        for key, label, _target, _name in CELLS:
            c = (res.get("cells") or {}).get(key)
            if c is None:
                continue
            if c["status"] == "skip":
                print("      %s  跳过：%s" % (label, c.get("skip_reason", "")))
                continue
            state = "rc=%s" % _rc_text(c) if c["status"] == "ok" else c["status"]
            print("      %s  %-14s 编译 %.0fms / 运行 %.0fms  %s"
                  % (label, state, c["build_ms"], c["run_ms"], " ".join(c["build_cmd"])))
            if c.get("run_cmd"):
                print("        运行：%s" % " ".join(c["run_cmd"]))

    if max(1, args.jobs) == 1:
        for i, path in enumerate(files):
            results[i] = _scan_one(ctx, path)
            progress(i, results[i])
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futs = {pool.submit(_scan_one, ctx, path): i for i, path in enumerate(files)}
            for fut in concurrent.futures.as_completed(futs):
                i = futs[fut]
                try:
                    results[i] = fut.result()
                except Exception as ex:  # 单文件异常不许拖垮整轮扫描
                    results[i] = _error_result(_rel(files[i]), files[i], "harness 异常：%r" % ex)
                progress(i, results[i])

    lines = []
    lines.append("")
    lines.append("== 四格结果 ==")
    _render_table(results, lines)
    lines.append("")
    lines.append("== 分叉详情 ==")
    errs = [r for r in results if r.get("error")]
    reds = [r for r in results if not r.get("error") and (
        r.get("PE", {}).get("verdict") == "DIFF" or r.get("ELF", {}).get("verdict") == "DIFF")]
    if not reds and not errs:
        lines.append("  （无分叉）")
    for res in errs:
        lines.append("")
        lines.append("[ERROR] %s —— 无法判定：%s" % (res["rel"], res["error"]))
    for res in reds:
        _print_details(res, lines, max(1, args.diff_lines), args.timeout)
    print("\n".join(lines))

    # ---- 汇总 ----
    pe = _counts(results, "PE")
    elf = _counts(results, "ELF")
    stats = _cell_stats(results)
    elapsed = time.time() - t_start
    cross_diff = [r["rel"] for r in results
                  if not r.get("error") and r.get("cross") == "diff"]
    print("")
    print("== 汇总 ==")
    print("  夹具 %d 个 × 4 格 = %d 格（%d 次编译 / %d 次运行）"
          % (total, total * 4, total * 4, total * 4))
    print("  格状态：ok %d ｜ 编译失败 %d ｜ 超时 %d ｜ 无法执行 %d ｜ 跳过 %d"
          % (stats.get("ok", 0), stats.get("compile-fail", 0), stats.get("timeout", 0),
             stats.get("exec-error", 0), stats.get("skip", 0)))
    print("  PE  判据（② qlmc 必须 == ① stage-0）：OK %d ｜ DIFF %d ｜ SKIP %d"
          % (pe["OK"], pe["DIFF"], pe["SKIP"]))
    print("  ELF 判据（④ qlmc 必须 == ③ stage-0）：OK %d ｜ DIFF %d ｜ SKIP %d"
          % (elf["OK"], elf["DIFF"], elf["SKIP"]))
    print("  横向 stage-0 自身 PE/ELF（仅信息，不计退出码）：same %d ｜ diff %d ｜ - %d"
          % (sum(1 for r in results if not r.get("error") and r.get("cross") == "same"),
             len(cross_diff),
             sum(1 for r in results if not r.get("error") and r.get("cross") == "-")))
    if reds:
        print("  分叉夹具：")
        for r in reds:
            bad_grids = [g for g in ("PE", "ELF")
                         if not r.get("error") and r.get(g, {}).get("verdict") == "DIFF"]
            print("    %-36s %s" % (r["rel"], " ".join(bad_grids) if bad_grids else "ERROR"))
    if cross_diff:
        print("  横向 diff 夹具（stage-0 自己 PE/ELF 输出不同，通常是平台语义差异）：")
        for rel in cross_diff:
            print("    %s" % rel)
    if errs:
        rc, why = 2, "有无法判定的夹具"
    elif reds:
        rc, why = 1, "有分叉"
    else:
        rc, why = 0, "全一致"
    if errs:
        print("  无法判定：")
        for r in errs:
            print("    %-36s %s" % (r["rel"], r["error"]))
    print("  耗时 %.1fs" % elapsed)
    print("  退出码 %d（%s）" % (rc, why))
    return rc


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\ndiff_sweep: 已中断（结果不完整）", file=sys.stderr)
        sys.exit(130)
