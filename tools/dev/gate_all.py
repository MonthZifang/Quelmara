#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gate_all.py —— Quelmara 全套门禁，一条命令复跑（基线/合并对照用）。

为什么需要它：门禁散在 4 个 tools/dev/check_*.py 与 4 个 tests/*.py 里，
复跑一次要记十几条命令、还要记得哪些需要 build/qlmc.exe、哪些需要 wine /
Xvfb。合并对照时最怕"漏跑一条"和"两条用不同编译器"，于是把口径固定成
一份清单、一个编译器参数、一份统一摘要。

主门禁（main 层，顺序即清单）：
  1. docs          python3 tools/dev/check_docs.py
  2. cases         python3 tools/dev/check_cases.py --strict --max-gap 108
  3. static_words  python3 tools/dev/check_static_words.py
  4. bad           python3 tools/dev/check_bad.py
  5. qlmc_test     python3 tests/qlmc_test.py --qlmc <compiler>   （重，wine）
  6. bootstrap     基线编译器编 q1 → q1 编 q2 → cmp q1 q2        （重，wine）
  7. elf_diff      python3 tests/elf_diff.py                      （重，wine）
  8. gfx_test      python3 tests/gfx_test.py                      （wine/Xvfb）

辅助一致性门禁（aux 层，默认同跑；--no-aux 关闭）：
  9. names         python3 tools/dev/check_names.py                 旧名/旧扩展名残留
 10. origin        python3 tools/dev/check_origin.py                依赖原创性
 11. ledger        python3 tools/dev/backlog_gen.py --check         BACKLOG 生成器一致
 12. ledger_status python3 tools/dev/backlog_status.py              台账五元组/总数
 13. stdlib_doc    python3 tools/dev/gen_stdlib_doc.py --check --require-doc
 14. builtin_arity python3 tools/dev/check_builtin_arity.py         内建实参表一致
 15. op_names      python3 tools/dev/check_op_names.py              opcode 名字表
 16. status_doc    python3 tools/dev/check_status_doc.py            06-status 机器区块
 17. std_import    python3 tools/dev/check_std_import.py            78 个 std 模块可单独导入
 18. std_elf_lib   python3 tools/dev/check_std_elf_lib.py --strict --max-gap 13
                                                                   （需编译器/wine）
 19. sp_timeout    python3 tools/dev/check_sp_timeout.py            sp_run 超时判据（秒级）
 20. diag_prefix   python3 tools/dev/check_parse_diag_prefix.py --strict
                                                                   诊断出口分类/棘轮（秒级，纯静态）

项数口径（v5.72 起）：**主门禁 8 项不变**；aux 层 11 → **12 项**
（新增 `diag_prefix` = `check_parse_diag_prefix.py --strict`，见
`docs/reports/DIAG-NORMALIZE-R7.md` §4）；feat 层 6 项不变。
所以默认总项数 24 → **25**，`--no-feat` 回退 20 项（8 main + 12 aux），
`--no-aux --no-feat` 仍是旧口径 8 项。历次报告里的"25 项"指的是
"24 项 + opt-in 的 perf"，与现在的"25 项默认"是**两个不同的 25** ——
写报告时请带上下文（"默认 25 项（aux 12）"）。

特性专项门禁（feat 层，默认同跑；--no-feat 关闭）：
 19. irdump        python3 tests/irdump_test.py                    （wine；IR 抓取工具）
 20. bench_gate    python3 tests/bench_gate_test.py                 （性能门禁自测）
 21. qlmc_tail     python3 tests/test_qlmc_tail.py --compiler <编译器>
                                                                    （wine；尾递归/RET0）
 22. autovec_dot   python3 tests/auto_vec_dot_test.py --qlmc <编译器>（wine）
 23. autovec       python3 tests/auto_vec_test.py --qlmc <编译器>    （wine）
 24. ucore         python3 tests/unified_core_test.py --qlmc <编译器>（wine/strace）

性能回归门禁（perf 层，**opt-in**：只有显式 `--perf` 才加进来；**默认 25 项**）：
 25. perf          python3 tools/dev/perf_gate.py --qlmc <编译器>
    76 项 vs gcc -O2 冻结基线逐项阈值判定（两趟 × min-of-5；约 15–20 分钟）。
    为什么 opt-in：它量的是 76 个基准的两趟全表，CI 时间会从 ~6 分钟涨到
    20+ 分钟；而日常合入前的快速判定有 bench_gate（6 个形状）+ autovec
    专项就够。**发版/合并前**跑一次 `--perf`。
    空载/负载不满足（起跑 loadavg 超上限、两趟漂移 p90 超噪声闸）时
    perf_gate 退出码 3 并打 `PERF_GATE: SKIP`，本脚本记 SKIP（**不算 PASS**，
    不算 FAIL）—— 不因共享机噪声制造假红，也不把没测的数据记成绿。
    判据细节见 `docs/reports/PERF-GATE.md`；`--only perf` 隐含 `--perf`。

为什么有 aux 层：v5.59 集成时才暴露的两条红（`backlog_gen --check` 与
`check_names`）都不在上面 8 项里，前者连 CI 也没接（CI 只跑 backlog_status）。
于是出现"gate_all 8/8 PASS、台账/静态一致性却是红的"，只能靠人肉发现。
aux 把这类秒级的"台账/一致性"门禁并进同一条命令；它们不改上面的判据，
`--no-aux` 跳过本层（默认仍跑 feat，即 8 main + 6 feat）；`--no-aux
--no-feat` 才是旧 8 项口径。历史文档里的"8 项门禁"是 v5.59 快照口径，
不是本脚本现在的默认项数。

为什么有 feat 层：这 6 项是 v5.58–v5.60 交付的优化特性（SSE2 自动向量化
v1/v2/v3、尾递归改写、统一核心单核/多核）与门禁自测的**唯一**可观察判据，
却一直只由各自任务手工跑；18 项全绿、特性已坏，正是本轮两条 P0 的类型
（docs/reports/V560-FEATURE-GATES-VERIFY.md §5）。feat 层把它们并进同一条命令，空载
实测合计约 50 秒（同文档 §0/§2），默认同跑；`--no-feat` 回退 20 项
（8 main + 12 aux）。共享机负载高时 autovec 单项会显著变慢（wine 调用多），
超时按数量级留足，不因慢机器误判。

特性专项口径：
  * auto_vec / auto_vec_dot 的 `--baseline` 是**版本相对**的字节 A/B：拿历史
    基线跑必然出现陈旧假红（docs/reports/V560-FEATURE-GATES-VERIFY.md §3 已逐字节归因）。
    feat 层不传 --baseline，并把子进程环境里的 QLMC_BASELINE 剥掉；要跑 A/B
    请直接调用那两个脚本。
  * qlmc_tail 用 `--compiler <本次编译器>`（test_qlmc_tail 自身要求 wine）；
    bench_gate 走 stage-0 编译 + 本机执行，不需要 qlmc.exe/wine。
  * 缺 wine / strace 按既有约定记 SKIP（不算 PASS，摘要单独计数）；
    ucore 只在 Linux 下可执行，Windows 上同样记 SKIP（不硬跑出假红）。

判据约定（与仓内其它门禁一致）：
  * 退出码 0 = PASS，非 0 = FAIL，超时 = FAIL（标 TIMEOUT）。
  * SKIP ≠ PASS：单项缺工具（如没有 wine/Xvfb）记 SKIP，不算失败，
    但摘要里单独计数；子项汇总里 PASS=0 且 SKIP>0 时才把整项记 SKIP。
  * 不改判据、不跳过红项、不修失败 —— 这里只是"如实跑+如实汇总"。
  * aux 项同样 rc=0 才 PASS；它们只是被"漏跑"补进来，不是放宽/替代 CI。

编译器口径：
  * `--compiler` 指定本次门禁的 qlmc PE（Linux 上经 wine 跑）。
  * qlmc_test 直接 `--qlmc <compiler>`；check_bad / elf_diff / gfx_test /
    check_std_elf_lib 硬编码 `<worktree>/build/qlmc.exe`（feat 层的
    irdump_test 也是），所以脚本会把 --compiler 装到该路径（同一 md5 时
    不动）；test_qlmc_tail / auto_vec* / unified_core_test 显式收
    --compiler / --qlmc。build/ 已被 .gitignore 忽略，产物不进库。
  * 不给 --compiler 时用 <worktree>/build/qlmc.exe（必须先构建好）。

产物：默认写 /tmp/gate/logs/<id>.log（--workdir 可改），失败项把
stderr 尾部打到屏幕。--json 输出机器可读摘要（stdout 纯 JSON，进度走
stderr），--json-out 另存一份。

用法：
    python3 tools/dev/gate_all.py --compiler /root/Quelmara/wt-mx/build/qlmc.exe
    python3 tools/dev/gate_all.py --compiler build/qlmc.exe --json
    python3 tools/dev/gate_all.py --only docs,cases,static_words
    python3 tools/dev/gate_all.py --only aux            # 只跑 12 项辅助一致性门禁
    python3 tools/dev/gate_all.py --only feat           # 只跑 6 项特性专项门禁
    python3 tools/dev/gate_all.py --only docs,feat      # 层级/单项可自由组合
    python3 tools/dev/gate_all.py --perf                # 19 项 + 76 项 vs C 性能回归门禁（25 项）
    python3 tools/dev/gate_all.py --only perf --perf    # 只跑性能回归门禁（opt-in）
    python3 tools/dev/gate_all.py --no-feat             # 回退 20 项（main + aux）
    python3 tools/dev/gate_all.py --no-aux --no-feat    # 旧口径：只跑 8 项主门禁
    python3 tools/dev/gate_all.py --list
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = sys.executable
BUILD = os.path.join(ROOT, "build")
BUILD_COMPILER = os.path.join(BUILD, "qlmc.exe")
DEFAULT_WORKDIR = os.environ.get("QUELMARA_GATE_WORKDIR", "/tmp/gate")
BASELINE_COMPILER = "/root/Quelmara/wt-mx/build/qlmc.exe"

BASE_ENV = dict(os.environ, WINEDEBUG="-all", PYTHONUNBUFFERED="1")

# 需要 qlmc PE 的项：check_bad / qlmc_test / bootstrap / elf_diff / gfx_test
# 以及 aux 层里要用 build/qlmc.exe 编 ELF 的 check_std_elf_lib；feat 层里
# irdump_test 硬编码 build/qlmc.exe，其余四项显式收 --qlmc / --compiler。
# bench_gate_test 走 stage-0 编译 + 本机执行，不需要 qlmc.exe/wine，故不在此列。
COMPILER_GATES = {"bad", "qlmc_test", "bootstrap", "elf_diff", "gfx_test",
                  "std_elf_lib",
                  "irdump", "qlmc_tail", "autovec_dot", "autovec", "ucore",
                  "perf"}

# aux 层：台账/静态一致性门禁（默认同跑；--no-aux 回退旧口径）。
# 选材判据：① 曾有"集成后才红"或长期红的历史；② 秒级、无副作用；
# ③ 不需要 Xvfb/qemu。重项（run_a64_gates / win 套件 / check_frame_slots）
# 仍按各自命令跑；auto_vec / 尾递归 / 统一核心 / bench_gate / irdump 进了
# feat 层（见 FEAT_IDS）。
AUX_IDS = ("names", "origin", "ledger", "ledger_status", "stdlib_doc",
           "builtin_arity", "op_names", "status_doc", "std_import",
           "std_elf_lib", "sp_timeout", "diag_prefix")

# feat 层：优化特性专项判据（默认同跑；--no-feat 回退 18 项）。
# 为什么单列一层：它们是 autovec v1/v2/v3、尾递归改写、统一核心提升这些
# 性能特性**唯一**的端到端判据，历史上只由各自任务手工跑 —— 于是 codegen
# 改动可以悄悄破坏它们而 18 项门禁仍然全绿（docs/reports/V560-FEATURE-GATES-VERIFY.md
# §5）。feat 层不改判据，只把"漏跑"补成同一条命令。
FEAT_IDS = ("irdump", "bench_gate", "qlmc_tail", "autovec_dot", "autovec",
            "ucore")

# perf 层：性能回归门禁（**opt-in**，`--perf` 才进清单；默认项数不受它影响）。
# 它画的是 76 项 vs C 的全表（约 15–20 分钟），比 feat 层慢一个量级，所以不
# 混进默认清单；发版/合并前用 `--perf` 或 `gate_all.py --only perf --perf`。
PERF_IDS = ("perf",)
# 这些门禁允许用「非零退出码 + 全 SKIP 计数」表达 SKIP（perf 是第一条）：
# 环境噪声不满足时它退 3 并打 PERF_GATE: SKIP；没有这条映射会被 rc!=0 记成 FAIL。
SKIP_RC_GATES = {"perf"}

# 跨版本字节 A/B 会假红的套件：feat 层固定不传 --baseline，并剥掉环境里的
# QLMC_BASELINE（理由见文件头"特性专项口径"）。
AUTO_VEC_GATES = {"autovec", "autovec_dot"}

# 只在 Linux（wine + strace）下有意义的项：Windows 上不硬跑（否则必假红），
# 直接记 SKIP —— unified_core_test.py 硬编码 `wine` 跑 target=win 产物并
# strace 数 clone，脚本本身声明 Linux x86-64。
LINUX_ONLY = {"ucore"}

# qlmc_test 的完整用例集是"可能较久"的重项，超时给足；其余按经验值。
TIMEOUTS = {
    "docs": 600,
    "cases": 600,
    "static_words": 600,
    "bad": 3600,
    "qlmc_test": 7200,
    "bootstrap": 3600,
    "elf_diff": 5400,
    "gfx_test": 1800,
    # aux 层（本机实测合计约 45s；超时给足，不因慢机器误判）
    "names": 120,
    "origin": 300,
    "ledger": 300,
    "ledger_status": 120,
    "stdlib_doc": 120,
    "builtin_arity": 120,
    "op_names": 120,
    "status_doc": 120,
    "std_import": 600,
    "std_elf_lib": 900,
    "sp_timeout": 120,
    "diag_prefix": 120,
    # feat 层（空载实测合计约 50s；共享机高负载时 autovec 可到分钟级，
    # 另见 docs/reports/GATE-FEAT-REPORT.md §4 的 9m53s 负载实测）
    "irdump": 600,
    "bench_gate": 1800,
    "qlmc_tail": 1800,
    "autovec_dot": 1200,
    "autovec": 2400,
    "ucore": 1200,
    # perf 层（opt-in）：两趟 × 76 项，空载约 15–20 分钟；超时给足（90 分钟）
    "perf": 5400,
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def md5_of(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", ROOT, *args], stderr=subprocess.DEVNULL
        ).decode("utf-8", "replace").strip()
    except Exception:
        return ""


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _fmt_dur(sec: float) -> str:
    if sec < 60:
        return "%.2fs" % sec
    m, s = divmod(sec, 60)
    return "%dm%04.1fs" % (int(m), s)


def _tail(text: str, n: int) -> list:
    lines = (text or "").rstrip("\n").splitlines()
    return lines[-n:] if n > 0 else []


def _exe_runner(path: str):
    """PE 可执行文件的运行前缀：Linux 上用 wine，Windows 上直接跑。"""
    if os.name == "nt":
        return [path]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, path]


def _have(tool: str) -> bool:
    return shutil.which(tool) is not None


def _tier(gate_id: str) -> str:
    """门禁项所属层：main / aux / feat（--list 与 JSON 摘要用）。"""
    if gate_id in PERF_IDS:
        return "perf"
    if gate_id in FEAT_IDS:
        return "feat"
    if gate_id in AUX_IDS:
        return "aux"
    return "main"


# ---------------------------------------------------------------------------
# 子项汇总解析（各脚本的现有格式，不新造口径）
# ---------------------------------------------------------------------------
RE_QLMC = re.compile(r"PASS=(\d+)\s+FAIL=(\d+)")
RE_ELF = re.compile(r"PASS=(\d+)\s+SKIP=(\d+)\s+KNOWN-RED=(\d+)\s+FAIL=(\d+)")
RE_GFX = re.compile(r"==\s*汇总：(\d+)\s*PASS\s*/\s*(\d+)\s*FAIL\s*/\s*(\d+)\s*SKIP\s*==")
RE_IRDUMP = re.compile(r"IRDUMP: PASS=(\d+) FAIL=(\d+)")
RE_BENCH_GATE = re.compile(r"BENCH_GATE: PASS=(\d+) FAIL=(\d+)")
RE_AUTO_VEC = re.compile(r"auto_vec_test: PASS=(\d+) FAIL=(\d+) SKIP=(\d+)")
RE_AUTO_VEC_DOT = re.compile(
    r"auto_vec_dot_test: PASS=(\d+) FAIL=(\d+) SKIP=(\d+)")
RE_UCORE = re.compile(r"(\d+)/(\d+) failed")
RE_PERF_GATE = re.compile(r"^PERF_GATE: (PASS|FAIL|SKIP|FATAL)\s*$", re.M)


def parse_counts(gate_id: str, text: str):
    """从工具输出里抠出子项计数；抠不到返回 None（不猜）。"""
    if gate_id == "qlmc_test":
        m = RE_QLMC.search(text)
        if m:
            return {"pass": int(m.group(1)), "fail": int(m.group(2)), "skip": 0}
    elif gate_id == "elf_diff":
        m = RE_ELF.search(text)
        if m:
            return {"pass": int(m.group(1)), "skip": int(m.group(2)),
                    "known_red": int(m.group(3)), "fail": int(m.group(4))}
    elif gate_id == "gfx_test":
        m = RE_GFX.search(text)
        if m:
            return {"pass": int(m.group(1)), "fail": int(m.group(2)),
                    "skip": int(m.group(3))}
    elif gate_id == "irdump":
        m = RE_IRDUMP.search(text)
        if m:
            return {"pass": int(m.group(1)), "fail": int(m.group(2)),
                    "skip": 0}
    elif gate_id == "bench_gate":
        m = RE_BENCH_GATE.search(text)
        if m:
            return {"pass": int(m.group(1)), "fail": int(m.group(2)),
                    "skip": 0}
    elif gate_id in ("autovec", "autovec_dot"):
        pat = RE_AUTO_VEC if gate_id == "autovec" else RE_AUTO_VEC_DOT
        m = pat.search(text)
        if m:
            return {"pass": int(m.group(1)), "fail": int(m.group(2)),
                    "skip": int(m.group(3))}
    elif gate_id == "ucore":
        m = RE_UCORE.search(text)
        if m:
            fail, total = int(m.group(1)), int(m.group(2))
            return {"pass": max(0, total - fail), "fail": fail, "skip": 0}
    elif gate_id == "perf":
        # perf_gate 自带整门结论行 `PERF_GATE: PASS|FAIL|SKIP|FATAL`：
        # 折成 1 个子项（PASS=1 / FAIL=1 / SKIP=1），让本脚本既有的
        # 「rc=0 且全 SKIP → SKIP」「子项 FAIL>0 → 判红」两条兜底都生效。
        m = RE_PERF_GATE.search(text)
        if m:
            v = m.group(1)
            return {"pass": 1 if v == "PASS" else 0,
                    "fail": 1 if v in ("FAIL", "FATAL") else 0,
                    "skip": 1 if v == "SKIP" else 0}
    return None


# ---------------------------------------------------------------------------
# 单项执行
# ---------------------------------------------------------------------------
def run_cmd(cmd, cwd, env, timeout):
    """跑一条命令，返回 (rc, stdout, stderr, 耗时, 是否超时)。"""
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                           text=True, errors="replace", timeout=timeout)
        return p.returncode, p.stdout, p.stderr, time.monotonic() - t0, False
    except subprocess.TimeoutExpired as e:
        def _txt(x):
            if x is None:
                return ""
            return x.decode("utf-8", "replace") if isinstance(x, bytes) else x
        return 124, _txt(e.stdout), _txt(e.stderr), time.monotonic() - t0, True
    except FileNotFoundError as e:
        return 127, "", "FileNotFoundError: %s" % e, time.monotonic() - t0, False


def run_bootstrap(compiler, env, workdir, timeout):
    """自举不动点：基线编译器编 q1，q1 编 q2，cmp q1 q2。

    返回 (rc, stdout, stderr, 耗时, 超时, meta)。判据只看 q1==q2（源码可能
    比基线编译器新，所以不要求 q1 的 md5 == 基线 md5）。
    """
    bdir = os.path.join(workdir, "bootstrap")
    os.makedirs(bdir, exist_ok=True)
    q1 = os.path.join(bdir, "q1.exe")
    q2 = os.path.join(bdir, "q2.exe")
    for p in (q1, q2):
        if os.path.exists(p):
            os.unlink(p)

    src = "bootstrap/qlmc/qlmc.qma"
    runner1 = _exe_runner(compiler)
    runner2 = _exe_runner(q1) if os.name == "nt" else (_exe_runner(q1) or [])
    out_parts, err_parts, steps = [], [], []
    t0 = time.monotonic()
    timed_any = False
    ok = True

    plan = [
        ("q1", runner1, ["build", src, "--target", "win", "-o", q1]),
        ("q2", runner2, ["build", src, "--target", "win", "-o", q2]),
    ]
    for label, runner, args in plan:
        if not runner:
            err_parts.append("[%s] 缺 wine，无法运行 PE" % label)
            ok = False
            break
        cmd = list(runner) + args
        out_parts.append("[%s] $ %s" % (label, " ".join(shlex.quote(c) for c in cmd)))
        rc, out, err, dt, timed = run_cmd(cmd, ROOT, env, timeout)
        timed_any = timed_any or timed
        steps.append({"step": label, "cmd": cmd, "rc": rc,
                      "duration_s": round(dt, 3), "timed_out": timed,
                      "artifact": os.path.basename(args[-1]),
                      "artifact_size": (os.path.getsize(args[-1])
                                        if os.path.isfile(args[-1]) else 0)})
        out_parts.append("[%s] rc=%d (%.2fs)%s" % (label, rc, dt,
                                                   " TIMEOUT" if timed else ""))
        if out.strip():
            out_parts.append(out.rstrip())
        if err.strip():
            err_parts.append("[%s] stderr:\n%s" % (label, err.rstrip()))
        if rc != 0 or not os.path.isfile(args[-1]) or os.path.getsize(args[-1]) == 0:
            ok = False
            out_parts.append("[%s] 失败：rc=%d 或产物缺失/为空，后续步骤跳过" % (label, rc))
            break

    cmp_ok = None
    q1_md5 = q2_md5 = ""
    if ok:
        out_parts.append("[cmp] $ cmp %s %s" % (q1, q2))
        rc_cmp, out_c, err_c, dt_c, timed_c = run_cmd(["cmp", q1, q2], ROOT, env, 120)
        timed_any = timed_any or timed_c
        cmp_ok = (rc_cmp == 0)
        out_parts.append("[cmp] rc=%d (%.2fs)" % (rc_cmp, dt_c))
        if out_c.strip():
            out_parts.append(out_c.rstrip())
        if err_c.strip():
            err_parts.append("[cmp] stderr:\n" + err_c.rstrip())
        try:
            q1_md5 = md5_of(q1)
            q2_md5 = md5_of(q2)
        except OSError:
            pass
        out_parts.append("[cmp] md5(q1)=%s" % q1_md5)
        out_parts.append("[cmp] md5(q2)=%s" % q2_md5)
        if not cmp_ok:
            out_parts.append("[cmp] q1 与 q2 不同（不动点不成立）")
        else:
            out_parts.append("[cmp] q1 == q2（不动点成立）")

    dt = time.monotonic() - t0
    rc = 0 if (ok and cmp_ok) else 1
    meta = {"q1": q1, "q2": q2, "q1_md5": q1_md5, "q2_md5": q2_md5,
            "identical": cmp_ok, "steps": steps}
    return rc, "\n".join(out_parts) + "\n", "\n".join(err_parts) + (
        "\n" if err_parts else ""), dt, timed_any, meta


# ---------------------------------------------------------------------------
# 清单
# ---------------------------------------------------------------------------
def gate_specs(compiler: str, with_perf: bool = False, workdir: str = DEFAULT_WORKDIR):
    """返回 [(id, 标题, 类型, 命令, 超时, 需要的工具)]。"""
    specs = [
        ("docs", "文档门禁（过期断言/索引/版本号同源）", "cmd",
         [PY, "tools/dev/check_docs.py"], TIMEOUTS["docs"], ()),
        ("cases", "夹具注册门禁（--strict --max-gap 108）", "cmd",
         [PY, "tools/dev/check_cases.py", "--strict", "--max-gap", "108"],
         TIMEOUTS["cases"], ()),
        ("static_words", "static_word 槽位登记门禁", "cmd",
         [PY, "tools/dev/check_static_words.py"], TIMEOUTS["static_words"], ()),
        ("bad", "负向用例门禁（两侧都拒绝）", "cmd",
         [PY, "tools/dev/check_bad.py"], TIMEOUTS["bad"], ("wine",)),
        ("qlmc_test", "qlmc 全套差分（PE，wine）", "cmd",
         [PY, "tests/qlmc_test.py", "--qlmc", compiler], TIMEOUTS["qlmc_test"],
         ("wine",)),
        ("bootstrap", "自举不动点（q1 == q2）", "bootstrap", None,
         TIMEOUTS["bootstrap"], ("wine",)),
        ("elf_diff", "ELF 差分（stage-0 native vs qlmc elf）", "cmd",
         [PY, "tests/elf_diff.py"], TIMEOUTS["elf_diff"], ("wine",)),
        ("gfx_test", "三端图形接口判据（AGFX）", "cmd",
         [PY, "tests/gfx_test.py"], TIMEOUTS["gfx_test"], ("wine",)),
        # ---- aux 层：台账/静态一致性（默认同跑；--no-aux 关闭） ----
        ("names", "旧名/旧扩展名残留（check_names）", "cmd",
         [PY, "tools/dev/check_names.py"], TIMEOUTS["names"], ()),
        ("origin", "依赖原创性（check_origin）", "cmd",
         [PY, "tools/dev/check_origin.py"], TIMEOUTS["origin"], ()),
        ("ledger", "BACKLOG 生成器一致性（backlog_gen --check）", "cmd",
         [PY, "tools/dev/backlog_gen.py", "--check"], TIMEOUTS["ledger"], ()),
        ("ledger_status", "BACKLOG 台账五元组（backlog_status）", "cmd",
         [PY, "tools/dev/backlog_status.py"], TIMEOUTS["ledger_status"], ()),
        ("stdlib_doc", "std 文档与源码一致（gen_stdlib_doc --check）", "cmd",
         [PY, "tools/dev/gen_stdlib_doc.py", "--check", "--require-doc"],
         TIMEOUTS["stdlib_doc"], ()),
        ("builtin_arity", "内建实参个数表（check_builtin_arity）", "cmd",
         [PY, "tools/dev/check_builtin_arity.py"], TIMEOUTS["builtin_arity"],
         ()),
        ("op_names", "opcode 名字表（check_op_names）", "cmd",
         [PY, "tools/dev/check_op_names.py"], TIMEOUTS["op_names"], ()),
        ("status_doc", "06-status 机器区块漂移（check_status_doc 结构档）",
         "cmd", [PY, "tools/dev/check_status_doc.py"], TIMEOUTS["status_doc"],
         ()),
        ("std_import", "std 模块单独可导入（check_std_import）", "cmd",
         [PY, "tools/dev/check_std_import.py"], TIMEOUTS["std_import"], ()),
        ("std_elf_lib", "std ELF 库覆盖棘轮（65 必过 / 13 已声明）", "cmd",
         [PY, "tools/dev/check_std_elf_lib.py", "--strict", "--max-gap", "13"],
         TIMEOUTS["std_elf_lib"], ("wine",)),
        # v5.67（DEFECTS-ROUND3 D3）：`sp_run.run` 的**超时判据**自检。
        # 背景：`sp_run.run` 在超时路径上自己吃掉 `TimeoutExpired`、返回
        # `timed_out=True`，所以调用点里 `except subprocess.TimeoutExpired`
        # 永远是死代码；81 个调用点里 66 个连 `timed_out` 都没查，超时会被
        # 后续的 stdout/rc 比较**当成算错**（空 stdout）甚至骗成假绿。
        # 本项是纯静态扫描（不跑子进程，秒级），只报"返回值参与判定却没有
        # timed_out 检查"的调用点 + 死代码 except；白名单逐条带理由。
        ("sp_timeout", "sp_run 超时判据（check_sp_timeout）", "cmd",
         [PY, "tools/dev/check_sp_timeout.py"], TIMEOUTS["sp_timeout"], ()),
        # v5.72（R7-b / DIAG-NORMALIZE-R7）：**编译期诊断出口**的分类与棘轮。
        # 判据是三条不变量（生产出口只减不增 / 分类表覆盖全清单 / 已对齐出口
        # 形态不变），**不是**"清单为空" —— 那 74 条结构性不可对齐的出口
        # 见文件头。纯静态扫描（不跑编译器、无 wine），秒级。
        ("diag_prefix", "诊断出口分类与棘轮（check_parse_diag_prefix --strict）",
         "cmd", [PY, "tools/dev/check_parse_diag_prefix.py", "--strict"],
         TIMEOUTS["diag_prefix"], ()),
        # ---- feat 层：优化特性专项（默认同跑；--no-feat 关闭） ----
        ("irdump", "IR 抓取工具回归（autovec/尾递归判据的共同依赖）", "cmd",
         [PY, "tests/irdump_test.py"], TIMEOUTS["irdump"], ("wine",)),
        ("bench_gate", "性能门禁自测（假绿必须被抓）", "cmd",
         [PY, "tests/bench_gate_test.py"], TIMEOUTS["bench_gate"], ()),
        ("qlmc_tail", "尾递归/RET0/百万深递归（recfix 判据）", "cmd",
         [PY, "tests/test_qlmc_tail.py", "--compiler", compiler],
         TIMEOUTS["qlmc_tail"], ("wine",)),
        ("autovec_dot", "自动向量化 v2（SSE2 点积）聚焦判据", "cmd",
         [PY, "tests/auto_vec_dot_test.py", "--qlmc", compiler],
         TIMEOUTS["autovec_dot"], ("wine",)),
        ("autovec", "自动向量化 v1/v2/v3 全套端到端判据", "cmd",
         [PY, "tests/auto_vec_test.py", "--qlmc", compiler],
         TIMEOUTS["autovec"], ("wine",)),
        ("ucore", "统一核心（default/--serial × elf/win 20 组合）", "cmd",
         [PY, "tests/unified_core_test.py", "--qlmc", compiler],
         TIMEOUTS["ucore"], ("wine", "strace")),
    ]
    if with_perf:
        # 产物放 <workdir>/perf（不写仓库 build/，不碰 docs/reports/PERF-BASELINE.md）
        perf_out = os.path.join(os.path.abspath(workdir), "perf")
        specs.append(
            ("perf", "76 项 vs C 性能回归门禁（冻结基线，opt-in，约 15–20 分钟）", "cmd",
             [PY, "tools/dev/perf_gate.py", "--qlmc", compiler,
              "--out", perf_out],
             TIMEOUTS["perf"], ("wine", "gcc")))
    return specs


def install_compiler(compiler: str) -> dict:
    """把本次门禁编译器装到 build/qlmc.exe（硬编码该项的唯一入口）。"""
    os.makedirs(BUILD, exist_ok=True)
    info = {"compiler": compiler, "compiler_md5": md5_of(compiler),
            "compiler_size": os.path.getsize(compiler),
            "build_qlmc": BUILD_COMPILER, "installed": False,
            "replaced_md5": None}
    if os.path.abspath(compiler) == os.path.abspath(BUILD_COMPILER):
        info["installed"] = True
        info["note"] = "compiler 就是 build/qlmc.exe，无需复制"
        return info
    old_md5 = None
    if os.path.isfile(BUILD_COMPILER):
        old_md5 = md5_of(BUILD_COMPILER)
    if old_md5 == info["compiler_md5"]:
        info["installed"] = True
        info["note"] = "build/qlmc.exe 已是同一 md5，无需复制"
        return info
    shutil.copy2(compiler, BUILD_COMPILER)
    info["installed"] = True
    info["replaced_md5"] = old_md5
    info["note"] = "已把 --compiler 复制到 build/qlmc.exe（旧 md5=%s）" % old_md5
    return info


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(
        description="Quelmara 全套门禁一条命令复跑（基线/合并对照用）")
    ap.add_argument("--compiler", default=None,
                    help="本次门禁的 qlmc PE（默认 <worktree>/build/qlmc.exe）")
    ap.add_argument("--json", action="store_true",
                    help="stdout 输出机器可读 JSON（进度走 stderr）")
    ap.add_argument("--json-out", default=None, help="另存 JSON 摘要到该路径")
    ap.add_argument("--workdir", default=DEFAULT_WORKDIR,
                    help="日志/自举产物目录（默认 /tmp/gate）")
    ap.add_argument("--tail", type=int, default=20,
                    help="失败项打印 stderr 尾部行数（默认 20）")
    ap.add_argument("--only", default=None,
                    help="只跑指定项（逗号分隔 id，便于单点复跑；"
                         "'aux' = 全部辅助一致性门禁，"
                         "'feat' = 全部特性专项门禁）")
    ap.add_argument("--no-aux", action="store_true",
                    help="跳过 aux 层（配 --no-feat 才是旧 8 项口径）")
    ap.add_argument("--no-feat", action="store_true",
                    help="回退 18 项（main + aux；跳过 feat 特性专项层）")
    ap.add_argument("--perf", action="store_true",
                    help="额外加跑 76 项 vs C 性能回归门禁（opt-in；默认项数不变；"
                         "约 15–20 分钟，空载/负载不满足时记 SKIP）")
    ap.add_argument("--list", action="store_true",
                    help="按当前 --no-aux/--no-feat/--only 过滤后列出清单并退出")
    args = ap.parse_args()

    compiler_path = (os.path.abspath(args.compiler) if args.compiler
                     else BUILD_COMPILER)
    if args.only and "perf" in [x.strip() for x in args.only.split(",")]:
        args.perf = True          # --only perf 隐含 --perf
    specs_all = gate_specs(compiler_path, with_perf=args.perf,
                           workdir=args.workdir)

    specs = [s for s in specs_all
             if not (args.no_aux and s[0] in AUX_IDS)
             and not (args.no_feat and s[0] in FEAT_IDS)]
    ids = [s[0] for s in specs]
    selected = ids
    if args.only:
        want = [x.strip() for x in args.only.split(",") if x.strip()]
        for layer, layer_ids, disabled, flag in (
                ("aux", AUX_IDS, args.no_aux, "--no-aux"),
                ("feat", FEAT_IDS, args.no_feat, "--no-feat")):
            if layer not in want:
                continue
            if disabled:
                sys.stderr.write("FAIL：--only %s 与 %s 冲突（该层已关闭）\n"
                                 % (layer, flag))
                return 2
            want = [x for x in want if x != layer] + list(layer_ids)
        unknown = [x for x in want if x not in ids]
        if unknown:
            sys.stderr.write("FAIL：--only 里有未知项：%s（可用：%s）\n"
                             % (", ".join(unknown), ", ".join(ids)))
            return 2
        selected = [i for i in ids if i in want]
    if args.list:
        for i, gate_id in enumerate(selected, 1):
            title = next(s[1] for s in specs if s[0] == gate_id)
            label = {"main": "main", "aux": "aux ", "feat": "feat",
                     "perf": "perf"}[_tier(gate_id)]
            print("%2d. [%s] %-12s %s" % (i, label, gate_id, title))
        return 0

    def progress(msg):
        if args.json:
            sys.stderr.write(msg + "\n")
            sys.stderr.flush()
        else:
            print(msg, flush=True)

    os.makedirs(args.workdir, exist_ok=True)
    logdir = os.path.join(args.workdir, "logs")
    os.makedirs(logdir, exist_ok=True)

    meta = {
        "tool": "tools/dev/gate_all.py",
        "schema": 1,
        "started_at": _now_iso(),
        "root": ROOT,
        "head": _git("rev-parse", "HEAD"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": len([ln for ln in _git("status", "--porcelain").splitlines()
                      if ln.strip()]),
        "workdir": os.path.abspath(args.workdir),
        "logdir": os.path.abspath(logdir),
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "wine": shutil.which("wine") or "",
        "xvfb": shutil.which("Xvfb") or "",
        "compiler": None,
    }

    need_compiler = any(g in COMPILER_GATES for g in selected)
    compiler = None
    if need_compiler:
        compiler = compiler_path
        if not os.path.isfile(compiler):
            sys.stderr.write(
                "FAIL：找不到编译器 %s\n"
                "  用 --compiler 指定 qlmc PE，或先构建 <worktree>/build/qlmc.exe\n"
                % compiler)
            return 2
        try:
            meta["compiler"] = install_compiler(compiler)
        except OSError as e:
            sys.stderr.write("FAIL：安装编译器到 build/qlmc.exe 失败：%s\n" % e)
            return 2
        if not args.json:
            print("compiler: %s (md5 %s)" % (compiler, meta["compiler"]["compiler_md5"]))
            if meta["compiler"].get("replaced_md5"):
                print("  note: %s" % meta["compiler"]["note"])

    os.makedirs(BUILD, exist_ok=True)

    results = []
    t_all = time.monotonic()
    n = len(selected)
    for idx, gate_id in enumerate(selected, 1):
        spec = next(s for s in specs if s[0] == gate_id)
        _, title, kind, cmd, timeout, requires = spec
        log_path = os.path.join(logdir, "%s.log" % gate_id)
        progress("[%d/%d] %-12s %s …" % (idx, n, gate_id, title))

        missing = [t for t in requires
                   if not (os.name == "nt" and t == "wine") and not _have(t)]
        item = {"id": gate_id, "title": title, "kind": kind,
                "tier": _tier(gate_id),
                "log": log_path, "cmd": None, "verdict": None,
                "exit_code": None, "duration_s": 0.0, "timed_out": False,
                "counts": None, "meta": None,
                "stderr_tail": [], "stdout_tail": []}

        skip_reason = ""
        if gate_id in LINUX_ONLY and os.name == "nt":
            skip_reason = "仅在 Linux（wine + strace）下可执行"
        elif missing:
            skip_reason = "缺工具：%s" % ", ".join(missing)
        if skip_reason:
            item["verdict"] = "SKIP"
            item["skip_reason"] = skip_reason
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("# gate: %s\n# verdict: SKIP\n# reason: %s\n"
                        % (gate_id, item["skip_reason"]))
            progress("        SKIP —— %s" % item["skip_reason"])
            results.append(item)
            continue

        env = dict(BASE_ENV)
        if gate_id in AUTO_VEC_GATES:
            # --baseline 是版本相对的字节 A/B（V560-FEATURE-GATES-VERIFY §3）：
            # 环境里残留 QLMC_BASELINE 会让 feat 门禁假红，固定剥掉。
            env.pop("QLMC_BASELINE", None)
        t0 = time.monotonic()
        if kind == "bootstrap":
            cmd_display = ("wine %s build bootstrap/qlmc/qlmc.qma --target win "
                           "-o %s/q1.exe && wine q1.exe build bootstrap/qlmc/qlmc.qma "
                           "--target win -o q2.exe && cmp q1.exe q2.exe"
                           % (compiler, os.path.join(args.workdir, "bootstrap")))
            rc, out, err, dt, timed, bmeta = run_bootstrap(
                compiler, env, os.path.abspath(args.workdir), timeout)
            item["meta"] = bmeta
        else:
            cmd_use = list(cmd)
            cmd_display = " ".join(shlex.quote(c) for c in cmd_use)
            rc, out, err, dt, timed = run_cmd(cmd_use, ROOT, env, timeout)

        item["cmd"] = cmd_display
        item["exit_code"] = rc
        item["duration_s"] = round(dt, 3)
        item["timed_out"] = timed
        text = (out or "") + "\n" + (err or "")
        item["counts"] = parse_counts(gate_id, text)

        if timed:
            verdict = "FAIL"
            note = "TIMEOUT（超过 %ds）" % timeout
        elif rc != 0:
            c = item["counts"]
            if (gate_id in SKIP_RC_GATES and c and c.get("fail", 0) == 0
                    and c.get("skip", 0) > 0):
                # perf 门禁在负载/漂移超噪声闸时退 3 并打 PERF_GATE: SKIP：
                # 记 SKIP（不算 PASS，也不算 FAIL），不把共享机噪声当回归。
                verdict = "SKIP"
                note = "rc=%d（环境不满足，门禁记 SKIP）" % rc
            else:
                verdict = "FAIL"
                note = "rc=%d" % rc
        else:
            c = item["counts"]
            if c and c.get("pass", 0) == 0 and c.get("skip", 0) > 0:
                verdict = "SKIP"
                note = "全部子项 SKIP"
            else:
                verdict = "PASS"
                note = "rc=0"
        # 兜底：工具自己报 FAIL>0 却退出 0 时不静默放过。
        if verdict == "PASS" and item["counts"] \
                and item["counts"].get("fail", 0) > 0:
            verdict = "FAIL"
            note = "子项 FAIL=%d（工具退出码为 0，按子项判红）" \
                   % item["counts"]["fail"]
        item["verdict"] = verdict
        item["note"] = note

        with open(log_path, "w", encoding="utf-8") as f:
            f.write("# gate: %s\n# cmd: %s\n# cwd: %s\n# start: %s\n"
                    "# timeout: %ds\n" % (gate_id, cmd_display, ROOT,
                                          _now_iso(), timeout))
            f.write("\n--- stdout ---\n")
            f.write(out or "")
            f.write("\n--- stderr ---\n")
            f.write(err or "")
            f.write("\n# exit: %d\n# duration: %.2fs\n"
                    "# verdict: %s\n" % (rc, dt, verdict))

        counts = item["counts"]
        extra = ""
        if counts:
            bits = ["PASS=%d" % counts.get("pass", 0),
                    "FAIL=%d" % counts.get("fail", 0)]
            if "skip" in counts:
                bits.append("SKIP=%d" % counts.get("skip", 0))
            if "known_red" in counts and counts.get("known_red"):
                bits.append("KNOWN-RED=%d" % counts["known_red"])
            extra = " [%s]" % " ".join(bits)
        progress("        %-4s %s%s  退出码=%s  耗时=%s  日志=%s"
                 % (verdict, note, extra,
                    "TIMEOUT" if timed else rc, _fmt_dur(dt), log_path))

        if verdict == "FAIL":
            item["stderr_tail"] = _tail(err, args.tail)
            item["stdout_tail"] = _tail(out, args.tail)
            if args.json:
                for tag, tail in (("stderr", item["stderr_tail"]),
                                  ("stdout", item["stdout_tail"])):
                    if tail:
                        sys.stderr.write("        --- %s 尾部 ---\n" % tag)
                        for ln in tail:
                            sys.stderr.write("        | %s\n" % ln)
            else:
                if item["stderr_tail"]:
                    print("        --- stderr 尾部（%d 行） ---" % len(item["stderr_tail"]))
                    for ln in item["stderr_tail"]:
                        print("        | %s" % ln)
                if item["stdout_tail"]:
                    print("        --- stdout 尾部（%d 行） ---" % len(item["stdout_tail"]))
                    for ln in item["stdout_tail"]:
                        print("        | %s" % ln)

        results.append(item)

    total = time.monotonic() - t_all
    npass = sum(1 for r in results if r["verdict"] == "PASS")
    nfail = sum(1 for r in results if r["verdict"] == "FAIL")
    nskip = sum(1 for r in results if r["verdict"] == "SKIP")
    summary = dict(meta)
    summary["finished_at"] = _now_iso()
    summary["total_duration_s"] = round(total, 3)
    summary["counts"] = {"pass": npass, "fail": nfail, "skip": nskip}
    tiers = {}
    for r in results:
        d = tiers.setdefault(r.get("tier", "main"),
                             {"pass": 0, "fail": 0, "skip": 0})
        d[r["verdict"].lower()] += 1
    summary["tiers"] = tiers
    summary["exit_code"] = 0 if nfail == 0 else 1
    summary["items"] = results

    if args.json_out:
        outdir = os.path.dirname(os.path.abspath(args.json_out))
        if outdir:
            os.makedirs(outdir, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
            f.write("\n")

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print()
        print("== 汇总：%d PASS / %d FAIL / %d SKIP ==（总耗时 %s）"
              % (npass, nfail, nskip, _fmt_dur(total)))
        for tier in ("main", "aux", "feat", "perf"):
            if tier in tiers:
                d = tiers[tier]
                print("== [%s] %d PASS / %d FAIL / %d SKIP =="
                      % (tier, d["pass"], d["fail"], d["skip"]))
        for r in results:
            extra = ""
            if r["verdict"] == "FAIL":
                extra = " —— %s" % r.get("note", "")
            elif r["verdict"] == "SKIP":
                extra = " —— %s" % r.get("skip_reason", r.get("note", ""))
            print("  %-5s %-12s [%s] %s%s"
                  % (r["verdict"], r["id"], r.get("tier", "main"),
                     _fmt_dur(r["duration_s"]), extra))
        fails = [r["id"] for r in results if r["verdict"] == "FAIL"]
        if fails:
            print("FAIL 项：%s（明细见日志 %s）"
                  % (" ".join(fails), os.path.abspath(logdir)))
    return summary["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
