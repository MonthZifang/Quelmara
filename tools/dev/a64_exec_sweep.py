#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_exec_sweep.py —— A64 **执行级**全量差分扫描（qlmc ELF vs qlmc arm64）

为什么存在
==========
三端（x86-64 / win / arm64）里，A64 的"能跑"判据一直是**精选**的：
`tools/dev/run_a64_gates.sh` 只跑 8 级手工清单（a64_mem 41、a64_arch 22、
prologue 5、gfx 25、ucore 10、str2int 48、toml 64、f64 44），另有
a64_fib/hello/iface 几个脚本。而仓里实际有 400+ 个 `.qma` 夹具，
task-91 报告 §5.2 实测其中 **253/420 能产出 A64 产物** —— 这些产物里绝大多数
**从来没有在 qemu 下执行过**。"能编"不等于"跑对"：ELF 侧有 `elf_diff.py`
（302 例）与 `tests/qlmc_test.py`（700+ 例）兜底执行语义，A64 侧没有等价物。

本脚本补的就是这一格：**同一份源码、同一个 qlmc**，分别编成
`--target elf`（原生 execve）与 `--target arm64`（qemu-aarch64），
把两边**跑起来**，比 stdout + 退出码。它不复用任何"精选清单"，也不要求
夹具进 CASES —— 与 `diff_sweep.py` 同一条纪律：**没注册的夹具也要被差分**。

判据
====
对每个夹具两格：

    ① qlmc → ELF   （`--target elf`）    + 本机 execve
    ② qlmc → ARM64 （`--target arm64`）  + qemu-aarch64

硬判据：**stdout 逐字节相同（ISO 带日期时间戳归一化后）+ 退出码相同**。
时间戳归一化复用 `tests/qlm_stdout_norm.py`（与 `elf_diff` / `diff_sweep`
同一份表，不新写第二份 —— v4.279 的教训）。

状态分类（每一类都有明确含义，不合并、不冒充）：

    SAME         rc 相同 + stdout 逐字节相同
    SAME_TS      rc 相同 + 仅 ISO 时间戳不同（归一化后相同）
    DIFF         rc 或 stdout 不同，且双跑稳定（真分叉）
    NONDET       差分项双跑不稳定（墙钟/调度/线程类），标"环境噪声"不计红
    ENV_DIFF     差分项双跑稳定、**rc 相同**、但源码命中"平台/环境 API"标记
                 （cores()/args()/syscall() 等）——归因为环境差异；**不是 PASS**，
                 报告里逐条列出 marker 与差分快照供人工复核
    A64_REJECT   ELF 编得出、A64 编不出（A64 能力缺口，记首个诊断）
    ELF_REJECT   A64 编得出、ELF 编不出（反方向分叉，值得注意）
    SKIP_BOTH    两侧都编不出（平台专属夹具，@ffi/spawn 等，无差分可测）
    SKIP_TIMEOUT 两侧都超时（故意死循环/sleep 类夹具，无差分可测）
    TIMEOUT      只有一侧超时（重试后仍如此）—— 判红
    EXEC_ERR     一侧产物无法执行 —— 判红

退出码：没有 DIFF/TIMEOUT/EXEC_ERR = 0；有 = 1；工具无法开工（缺 qlmc /
缺 wine / 缺 qemu / 没夹具）= 2。NONDET/ENV_DIFF 与 *_REJECT/SKIP_* 不参与
退出码，但全部逐条写进 `--json-out` 与报告，不假绿。

ENV_DIFF 的判定是**声明式**的：源码文本命中 `ENV_MARKERS` 里某个 API 才
归因到环境；没命中就是 DIFF（红）。rc 不同的情况一律留作 DIFF —— 一侧运行
失败/能力缺口不能被 marker 吞掉。

用法
====
    # 全量（tests/*.qma + tests/selfhost/*.qma + examples/*.qma）
    python3 tools/dev/a64_exec_sweep.py --qlmc build/qlmc.exe

    # 先看会扫哪些
    python3 tools/dev/a64_exec_sweep.py --list

    # 冒烟 / 只跑子集
    python3 tools/dev/a64_exec_sweep.py --only a64_ --only f64 --jobs 4
    python3 tools/dev/a64_exec_sweep.py --max-cases 20

    # 判定自测（伪造结果，验证"该红的会红"）
    python3 tools/dev/a64_exec_sweep.py --self-test

    # 指定 qemu / 超时 / 输出
    python3 tools/dev/a64_exec_sweep.py --qemu qemu-aarch64 --timeout 20 \
        --json-out /tmp/a64sweep.json

环境边界
========
* Linux：qlmc 是 PE，必须显式走 wine（binfmt 的 MZ handler 会重复 argv[0]）。
* A64 产物是静态 ELF，按 qemu-aarch64 user-mode 执行；缺 qemu → 退出码 2，
  不假装绿。
* 两侧运行各用**同一路径**的独立空 cwd（跑前清空），避免"前一侧写文件污染
  后一侧"与"打印 cwd 的夹具因路径不同而假 DIFF"。
  `--cwd root` 改为两侧都在仓库根跑（与 `elf_diff.py` / `diff_sweep.py` 同口径，
  用于复核"相对路径文件 IO"类夹具）。**警告**：夹具会按相对路径写/删文件，
  这个模式只能在一份可丢弃的仓库副本里用，别在唯一的工作树里跑。
* 超时的运行自动重试一次（`--retry`，默认 1）：并发 wine 下偶发调度假超时；
  真挂死会两次都超时。
* 临时产物全部落在 `--workdir`（默认 build/harness/a64work）：每个夹具一个
  子目录，编译日志、两侧 stdout 都留着，方便接手侦察。
"""
import argparse
import concurrent.futures
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# v5.28（BACKLOG B009）：stdout 时间戳归一化。只抹"带日期的 ISO 时刻"，
# 不抹十进制数/路径/空白 —— 后者会把 print(1)/print(2) 判成相等。
sys.path.insert(0, os.path.join(ROOT, "tests"))
from qlm_stdout_norm import compare_stdout  # noqa: E402

DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
DEFAULT_WORK = os.path.join(ROOT, "build", "harness", "a64work")

# 两格：键、目标、产物名
CELLS = [
    ("elf", "--target elf", "q.elf"),
    ("a64", "--target arm64", "q.a64"),
]

# 平台/环境 API 标记：(源码子串, 归因说明)。只在 DIFF 双跑稳定且 rc 相同后
# 用于**归因**，不会把命中标记的用例判成 PASS —— 它们记 ENV_DIFF。
ENV_MARKERS = [
    ("cores()", "CPU 数：qemu-user 下 guest 可见核数与宿主不同"),
    ("now_ns", "墙钟纳秒"),
    ("now_ms", "墙钟毫秒"),
    ("timestamp", "墙钟时间戳"),
    ("args()", "进程 argv"),
    ("sleep(", "睡眠/阻塞（超时/调度相关）"),
    ("spawn", "线程/进程调度"),
    ("thread", "线程/进程调度"),
    ("syscall(", "用户裸 syscall：编号本身与架构相关（02-language 内建表已声明）"),
]


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def _dw(s):
    """显示宽度：东亚宽字符算 2 列。"""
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
    """把相对路径变成安全目录名（长度 + 短哈希防撞）。"""
    stem = "".join(c if c.isalnum() or c in "-._" else "_" for c in rel.replace(os.sep, "/"))
    if len(stem) > 80:
        stem = stem[:72] + "_" + hashlib.md5(rel.encode("utf-8")).hexdigest()[:6]
    return stem or "src"


def _wine_noise(line):
    """wine 固定往 stderr 写的、与夹具无关的噪声。"""
    s = line.strip()
    return (not s) or ("XDG_RUNTIME_DIR" in s) or s.startswith("wine:") or s.startswith("err:")


def _diag_lines(r):
    """诊断流里的非噪声行（stderr 优先，再 stdout）。"""
    lines = []
    for stream in (r.get("stderr") or b"", r.get("stdout") or b""):
        for line in stream.decode("utf-8", "replace").splitlines():
            if not _wine_noise(line):
                lines.append(line.rstrip())
    return lines


def _diag_tail(r, n=4):
    return _diag_lines(r)[-n:]


def _diag_first(r):
    """诊断流的**第一行**（多行诊断里第一行才是根因，如"尚未实现 opcode N"）。"""
    lines = _diag_lines(r)
    return lines[0].strip()[:200] if lines else ""


def _first_diag(lines):
    for line in lines:
        s = line.strip()
        if s:
            return s[:200]
    return ""


def _exec_argv(cmd, path, qemu=None):
    if cmd == "a64":
        return [qemu, path]
    return [path]


def _run(argv, timeout, env, cwd):
    """跑一个子进程，超时/执行失败都变成可汇总结果，不抛异常。"""
    t0 = time.perf_counter()
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout, env=env)
        return {
            "status": "ok", "rc": p.returncode,
            "stdout": p.stdout or b"", "stderr": p.stderr or b"",
            "ms": (time.perf_counter() - t0) * 1000.0, "argv": argv,
        }
    except subprocess.TimeoutExpired as ex:
        return {
            "status": "timeout", "rc": None,
            "stdout": ex.stdout or b"", "stderr": ex.stderr or b"",
            "ms": (time.perf_counter() - t0) * 1000.0, "argv": argv,
        }
    except OSError as ex:
        return {
            "status": "exec-error", "rc": None, "stdout": b"",
            "stderr": str(ex).encode("utf-8", "replace"),
            "ms": (time.perf_counter() - t0) * 1000.0, "argv": argv,
        }


# --------------------------------------------------------------------------
# 判定（纯函数，便于 --self-test 伪造喂料）
# --------------------------------------------------------------------------
def judge(build_rc, build_ok):
    """编译期判定：返回 (state, None) 或 (None, None) 表示进入运行期。"""
    e_ok, a_ok = build_ok
    if not e_ok and not a_ok:
        return "SKIP_BOTH", None
    if e_ok and not a_ok:
        return "A64_REJECT", None
    if a_ok and not e_ok:
        return "ELF_REJECT", None
    return None, None


def judge_run(rc_elf, out_elf, rc_a64, out_a64, st_elf="ok", st_a64="ok"):
    """运行期判定：返回 (state, note)。只判 rc 与 stdout；stderr 不是契约。"""
    if st_elf == "timeout" and st_a64 == "timeout":
        return "SKIP_TIMEOUT", "两侧都超时"
    if st_elf == "timeout" or st_a64 == "timeout":
        which = "ELF" if st_elf == "timeout" else "A64"
        return "TIMEOUT", f"{which} 侧超时（另一侧正常）"
    if st_elf == "exec-error" or st_a64 == "exec-error":
        which = "ELF" if st_elf == "exec-error" else "A64"
        return "EXEC_ERR", f"{which} 侧产物无法执行"
    if rc_elf == rc_a64:
        cmp = compare_stdout(out_elf, out_a64)
        if cmp == "same":
            return "SAME", ""
        if cmp == "ts_same":
            return "SAME_TS", "仅 ISO 时间戳不同"
    return "DIFF", f"rc {rc_elf} vs {rc_a64}"


def self_test():
    """门禁自己也要被门禁：伪造十类结果，验证判定真的会红/会绿。"""
    print("=== a64_exec_sweep 自测（伪造结果）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"[PASS] {tag}")
        else:
            bad += 1
            print(f"[FAIL] {tag}  {detail}")

    # 编译期
    expect("两侧都编不出 → SKIP_BOTH", judge(1, (False, False))[0] == "SKIP_BOTH")
    expect("ELF 编出/A64 编不出 → A64_REJECT",
           judge(0, (True, False))[0] == "A64_REJECT")
    expect("A64 编出/ELF 编不出 → ELF_REJECT",
           judge(0, (False, True))[0] == "ELF_REJECT")
    expect("两侧都编出 → 进运行期", judge(0, (True, True))[0] is None)
    # 运行期
    expect("rc+stdout 同 → SAME",
           judge_run(0, b"1\n2\n", 0, b"1\n2\n")[0] == "SAME")
    expect("stdout 不同 → DIFF",
           judge_run(0, b"1\n", 0, b"2\n")[0] == "DIFF")
    expect("rc 不同 → DIFF",
           judge_run(0, b"1\n", 1, b"1\n")[0] == "DIFF")
    expect("仅 ISO 时间戳不同 → SAME_TS",
           judge_run(0, b"2026-12-15T10:00:00Z ok\n",
                     0, b"2026-12-15T10:00:01Z ok\n")[0] == "SAME_TS")
    expect("纯时刻不同不归一化（必须 DIFF）",
           judge_run(0, b"10:00:00\n", 0, b"10:00:01\n")[0] == "DIFF")
    expect("两侧都超时 → SKIP_TIMEOUT",
           judge_run(None, b"", None, b"", st_elf="timeout", st_a64="timeout")[0] == "SKIP_TIMEOUT")
    expect("单侧超时 → TIMEOUT",
           judge_run(0, b"", None, b"", st_elf="ok", st_a64="timeout")[0] == "TIMEOUT")
    expect("一侧无法执行 → EXEC_ERR",
           judge_run(0, b"", None, b"", st_elf="ok", st_a64="exec-error")[0] == "EXEC_ERR")
    print(f"\n自测：{ok} 通过 / {bad} 失败")
    return 0 if bad == 0 else 1


# --------------------------------------------------------------------------
# 发现
# --------------------------------------------------------------------------
def discover(files, only):
    """收集语料：显式文件 + 默认三类目录（tests 顶层 / selfhost / examples）。"""
    found = []
    if files:
        for f in files:
            p = f if os.path.isabs(f) else os.path.join(ROOT, f)
            found.append(os.path.abspath(p))
    else:
        for pat in ("tests/*.qma", "tests/selfhost/*.qma", "examples/*.qma"):
            found.extend(os.path.abspath(p) for p in glob.glob(os.path.join(ROOT, pat)))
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
# 单格：编译（运行分开，避免"另一侧根本编不出"时白跑一个会阻塞的程序）
# --------------------------------------------------------------------------
def _build_cell(ctx, key, src, target, work, tag):
    cell = {"key": key, "status": "ok", "rc": None, "stdout": b"", "stderr": b"",
            "diag": [], "build_ms": 0.0, "run_ms": 0.0,
            "out": os.path.join(work, tag)}
    _unlink(cell["out"])
    argv = ctx["qlmc_runner"] + ["build", _rel(src)] + target.split() + ["-o", _rel(cell["out"])]
    cell["build_cmd"] = argv
    b = _run(argv, ctx["compile_timeout"], ctx["env"], ROOT)
    cell["build_ms"] = b["ms"]
    if b["status"] != "ok" or b["rc"] != 0 or not _artifact_ok(cell["out"]):
        cell["status"] = "compile-fail" if b["status"] == "ok" else b["status"]
        cell["build_rc"] = b["rc"]
        cell["diag"] = _diag_tail(b)
        cell["first_diag"] = _diag_first(b) or _first_diag(cell["diag"])
        with open(cell["out"] + ".build.log", "wb") as f:
            f.write(("argv: %r\nrc: %r\n--- stdout ---\n" % (b["argv"], b["rc"]))
                    .encode() + (b.get("stdout") or b"") + b"\n--- stderr ---\n"
                    + (b.get("stderr") or b""))
        return cell
    cell["build_rc"] = 0
    _chmod_x(cell["out"])
    return cell


def _run_dir(ctx, work):
    """运行目录：isolated=每个用例一个（跑前清空）；root=仓库根。"""
    if ctx.get("cwd_mode") == "root":
        return ROOT
    run_dir = os.path.join(work, "cwd")   # 两侧共用同一路径，跑前清空
    shutil.rmtree(run_dir, ignore_errors=True)
    os.makedirs(run_dir, exist_ok=True)
    return run_dir


def _run_cell(ctx, key, cell, work):
    """编译成功后运行一格；超时重试一次（并发 wine/qemu 的调度假超时）。"""
    run_dir = _run_dir(ctx, work)
    r = _run(_exec_argv(key, cell["out"], ctx["qemu"]), ctx["run_timeout"],
             ctx["env"], run_dir)
    tries = 1
    while r["status"] == "timeout" and tries <= ctx["retry"]:
        tries += 1
        run_dir = _run_dir(ctx, work)
        r = _run(_exec_argv(key, cell["out"], ctx["qemu"]), ctx["run_timeout"],
                 ctx["env"], run_dir)
    cell["run_tries"] = tries
    cell["status"] = r["status"]
    cell["rc"] = r["rc"]
    cell["stdout"] = r["stdout"]
    cell["stderr"] = r["stderr"]
    cell["run_ms"] = r["ms"]
    with open(cell["out"] + ".stdout", "wb") as f:
        f.write(cell["stdout"])
    return cell


def _env_markers(src):
    """源码命中的环境/平台 API 标记（用于 ENV_DIFF 归因）。"""
    try:
        with open(src, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    return [f"{needle}（{why}）" for needle, why in ENV_MARKERS if needle in text]


def _cell_meta(cells):
    """JSON 里每格的元信息（不塞原始 stdout，只留长度/哈希）。"""
    return {
        k: {
            "status": c["status"], "build_rc": c.get("build_rc"),
            "rc": c.get("rc"), "stdout_len": len(c.get("stdout") or b""),
            "stdout_sha256": hashlib.sha256(c.get("stdout") or b"").hexdigest()[:16],
            "first_diag": c.get("first_diag", ""),
            "build_ms": round(c.get("build_ms", 0.0), 1),
            "run_ms": round(c.get("run_ms", 0.0), 1),
            "out": _rel(c["out"]),
        } for k, c in cells.items()
    }


def _rerun(ctx, key, src, cell, work):
    """DIFF 项复跑一次（判 NONDET）：同参数、干净 cwd。"""
    run_dir = _run_dir(ctx, work)
    return _run(_exec_argv(key, cell["out"], ctx["qemu"]), ctx["run_timeout"],
                ctx["env"], run_dir)


def one_case(ctx, src):
    rel = _rel(src)
    work = os.path.join(ctx["workdir"], _sanitize(rel))
    os.makedirs(work, exist_ok=True)
    res = {"name": rel, "state": None, "note": "", "cells": {}}

    cells = {}
    for key, target, tag in CELLS:
        cells[key] = _build_cell(ctx, key, src, target, work, tag)

    st, note = judge(0, tuple(c["status"] == "ok" for c in (cells["elf"], cells["a64"])))
    if st is not None:
        res["state"] = st
        if st == "A64_REJECT":
            res["note"] = cells["a64"].get("first_diag", "")[:160]
        elif st == "ELF_REJECT":
            res["note"] = cells["elf"].get("first_diag", "")[:160]
        elif st == "SKIP_BOTH":
            le = cells["elf"].get("first_diag", "")
            la = cells["a64"].get("first_diag", "")
            res["note"] = ("ELF: " + le + " | A64: " + la if le and la else (le or la))[:180]
        res["cells"] = _cell_meta(cells)
        return res

    for key in ("elf", "a64"):
        _run_cell(ctx, key, cells[key], work)
    res["cells"] = _cell_meta(cells)

    e, a = cells["elf"], cells["a64"]
    st, note = judge_run(e["rc"], e["stdout"], a["rc"], a["stdout"],
                         e["status"], a["status"])
    if st == "DIFF":
        # 双跑判 NONDET：任一侧与首跑不一致 → 环境噪声（墙钟/调度/线程）
        e2 = _rerun(ctx, "elf", src, e, work)
        a2 = _rerun(ctx, "a64", src, a, work)
        unstable = []
        if e2["status"] != "ok" or a2["status"] != "ok":
            unstable.append("复跑超时/执行失败")
        else:
            if (e2["rc"], e2["stdout"]) != (e["rc"], e["stdout"]):
                unstable.append("ELF 双跑不稳定")
            if (a2["rc"], a2["stdout"]) != (a["rc"], a["stdout"]):
                unstable.append("A64 双跑不稳定")
        if unstable:
            st = "NONDET"
            note = "；".join(unstable)
        else:
            markers = _env_markers(src)
            # 只有 rc 相同、仅 stdout 不同时才算"环境差异"；rc 不同说明一侧
            # 运行失败/能力缺口，必须留作 DIFF 人工归因，不能被 marker 吞掉。
            if markers and e["rc"] == a["rc"]:
                st = "ENV_DIFF"
                note = "环境 API：" + "；".join(markers)
    res["state"] = st
    if note:
        res["note"] = note
    # 便于报告的差分快照（只留前 160 字节，避免 JSON 膨胀）
    if st in ("DIFF", "NONDET", "ENV_DIFF"):
        res["diff"] = {
            "elf_rc": e["rc"], "a64_rc": a["rc"],
            "elf_head": (e["stdout"] or b"")[:160].decode("utf-8", "replace"),
            "a64_head": (a["stdout"] or b"")[:160].decode("utf-8", "replace"),
        }
    return res


# --------------------------------------------------------------------------
# 汇总
# --------------------------------------------------------------------------
STATUS_ORDER = ["SAME", "SAME_TS", "DIFF", "ENV_DIFF", "NONDET",
                "A64_REJECT", "ELF_REJECT", "SKIP_BOTH", "SKIP_TIMEOUT",
                "TIMEOUT", "EXEC_ERR"]
FAIL_STATES = {"DIFF", "TIMEOUT", "EXEC_ERR"}


def summarize(results):
    counts = {k: 0 for k in STATUS_ORDER}
    for r in results:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    return counts


def _md5(path):
    try:
        h = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def main():
    ap = argparse.ArgumentParser(
        description="A64 执行级全量差分扫描（qlmc ELF vs qlmc arm64）",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*",
                    help="显式夹具（默认扫 tests/*.qma + tests/selfhost/*.qma + examples/*.qma）")
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="qlmc 路径（PE，Linux 上走 wine）")
    ap.add_argument("--qemu", default=None, help="qemu-aarch64 路径（默认在 PATH 里找）")
    ap.add_argument("--only", action="append", default=[], help="只跑名字含该子串的（可给多次）")
    ap.add_argument("--jobs", type=int, default=6, help="并发用例数（默认 6）")
    ap.add_argument("--timeout", type=float, default=10.0, help="单次运行超时秒（默认 10）")
    ap.add_argument("--compile-timeout", type=float, default=180.0, help="单次编译超时秒")
    ap.add_argument("--retry", type=int, default=1, help="运行超时重试次数（默认 1）")
    ap.add_argument("--workdir", default=DEFAULT_WORK, help="产物/日志目录")
    ap.add_argument("--cwd", choices=["isolated", "root"], default="isolated",
                    help="两侧运行 cwd：isolated=每个用例一个空目录（默认）；"
                         "root=仓库根（与 elf_diff/diff_sweep 同口径，用于文件 IO 夹具复核）")
    ap.add_argument("--json-out", default=None, help="JSON 明细（默认 <workdir>/a64_exec_sweep.json）")
    ap.add_argument("--list", action="store_true", help="只列语料，不跑")
    ap.add_argument("--max-cases", type=int, default=0, help="只跑前 N 个（冒烟用）")
    ap.add_argument("--self-test", action="store_true", help="判定自测（伪造结果）")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    corpus = discover(args.files, args.only)
    if args.max_cases > 0:
        corpus = corpus[:args.max_cases]
    if args.list:
        print(f"语料 {len(corpus)} 个：")
        for p in corpus:
            print("  " + _rel(p))
        return 0
    if not corpus:
        print("FAIL：没有夹具可扫（检查 --only / 路径）", file=sys.stderr)
        return 2

    qlmc = os.path.abspath(args.qlmc)
    if not os.path.isfile(qlmc):
        print(f"FAIL：找不到 qlmc {qlmc}", file=sys.stderr)
        return 2
    wine = shutil.which("wine")
    if os.name != "nt" and wine is None:
        print("FAIL：Linux 上需要 wine 才能跑 qlmc 的 PE 产物", file=sys.stderr)
        return 2
    qemu = args.qemu or shutil.which("qemu-aarch64")
    if qemu is None:
        print("FAIL：缺 qemu-aarch64，A64 侧无法执行（不假装绿）", file=sys.stderr)
        return 2
    os.makedirs(args.workdir, exist_ok=True)

    env = dict(os.environ)
    env["WINEDEBUG"] = "-all"
    runner = [qlmc] if os.name == "nt" else [wine, qlmc]
    ctx = {
        "qlmc_runner": runner, "qemu": qemu, "env": env,
        "compile_timeout": args.compile_timeout, "run_timeout": args.timeout,
        "retry": max(0, args.retry), "workdir": args.workdir,
        "cwd_mode": args.cwd,
    }

    t0 = time.perf_counter()
    print(f"=== A64 执行级差分扫描：{len(corpus)} 个夹具，-j{args.jobs} ===")
    print(f"    qlmc = {qlmc}")
    print(f"    qemu = {qemu}")
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(one_case, ctx, src): src for src in corpus}
        for fut in concurrent.futures.as_completed(futs):
            src = futs[fut]
            try:
                r = fut.result()
            except Exception as ex_:
                r = {"name": _rel(src), "state": "EXEC_ERR",
                     "note": f"内部异常 {ex_}", "cells": {}}
            results.append(r)
            tail = r.get("note") or ""
            print(f"[{_pad(r['state'], 12)}] {r['name']}"
                  + (f"  ← {tail[:120]}" if tail else ""))
    results.sort(key=lambda r: r["name"])
    elapsed = time.perf_counter() - t0

    counts = summarize(results)
    total = len(results)
    print("\n=== 汇总 ===")
    for k in STATUS_ORDER:
        if counts.get(k, 0):
            print(f"  {_pad(k, 12)} {counts[k]:4d}")
    print(f"  {'合计':<10} {total:4d}（{elapsed:.1f}s）")

    fails = [r for r in results if r["state"] in FAIL_STATES]
    if fails:
        print(f"\n=== 分叉/失败 {len(fails)} 项 ===")
        for r in fails:
            print(f"  [{r['state']}] {r['name']}  {r.get('note', '')}")

    json_out = args.json_out or os.path.join(args.workdir, "a64_exec_sweep.json")
    payload = {
        "qlmc": _rel(qlmc), "qlmc_md5": _md5(qlmc), "qemu": qemu,
        "corpus": total, "elapsed_s": round(elapsed, 1),
        "counts": counts, "results": results,
    }
    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"\nJSON 明细：{json_out}")
    print(f"退出码：{'0（无分叉）' if not fails else '1（有分叉/失败）'}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
