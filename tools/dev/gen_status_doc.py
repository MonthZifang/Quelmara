#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从可复现的测试命令重新生成 docs/06-status.md 的「机器生成区块」。

## 为什么存在

`docs/06-status.md` 自己写着「本文是全部实测数字的唯一出处」，但它的表
长期是**手抄**的：抄错 / 过期 / 无法复现都发生过（本项目多次出现"两个
agent 报的基线数字不一致"）。本脚本把其中**能由命令复现**的部分变成
生成物，与 `tools/dev/gen_stdlib_doc.py` 是同一个形状：

* 文档里用 `<!-- BEGIN GENERATED: <name> -->` / `<!-- END GENERATED: <name> -->`
  圈出区块；区块外的人工叙述**一个字节都不动**。
* 生成器的输入是 `docs/status-results.json`（机器可读的采集结果）。
  采集可以来自真跑（`--run`），也可以来自已有日志（`--from-log`）或
  另一台机器/CI 的 JSON（`--from-json`）——生成本身不跑任何测试。
* `--check` 只比「文档区块 ↔ 结果 JSON」，**不重跑测试**，因此可以无条件
  放进 CI；真正的"跑一遍再对"是 `--check --run`。

## 三个区块

| 区块 | 位置 | 内容 |
|---|---|---|
| `test-suites` | §1.1 | 回归/对拍套件的 PASS·FAIL·SKIP |
| `artifacts` | §2 | `examples/hello.qma`、`loop_sum.qma` 的产物字节数 |
| `selfhost` | §4 | 编译器阶段自举、代码行数、仍在 Python 侧的组件 |

## 用法

```bash
# 1) 快路径：只渲染（不跑测试）。日常合并后回填数字用这个。
python tools/dev/gen_status_doc.py

# 2) 从别的机器/CI 的 JSON 采集结果生成（会替换 docs/status-results.json）
python tools/dev/gen_status_doc.py --from-json /tmp/status-results.json

# 3) 从已有日志里提取数字（适合 CI 跑完、只留下 log 的场景）
python tools/dev/gen_status_doc.py \
    --from-log lexdiff=build/logs/lexdiff.log \
    --from-log qlmc_test=build/logs/qlmc_test.log

# 4) 真跑（默认只跑快档，约 40 s；--tier all 会跑数十分钟）
python tools/dev/gen_status_doc.py --run
python tools/dev/gen_status_doc.py --run --tier all
python tools/dev/gen_status_doc.py --run --suite qlmc_test

# 4b) CI 采集：只产 JSON artifact，不动文档/默认结果文件
python tools/dev/gen_status_doc.py --run --suite qlmc_test \
    --json-out build/status/qlmc_test.json --no-save --no-doc

# 5) 门禁：文档区块与结果 JSON 不一致就 FAIL（不跑测试，< 0.1 s）
python tools/dev/gen_status_doc.py --check

# 6) 真漂移检测：跑快档再对（约 40 s）
python tools/dev/gen_status_doc.py --check --run --tier fast

# 7) 看套件 → 命令的映射
python tools/dev/gen_status_doc.py --list
```

## 结果 JSON 格式

`docs/status-results.json` 是唯一输入。最小形态：

```json
{
  "schema": 1,
  "suites": {
    "lexdiff": {
      "status": "PASS",
      "metrics": {"pass": 447, "fail": 0, "total": 453, "skip": 6},
      "collected_at": "2026-12-13T07:25:27Z",
      "host": "Linux-x86_64 / Python 3.14.4",
      "commit": "3cf7658",
      "command": "python tests/lexdiff.py"
    }
  }
}
```

`--from-json` 也接受两种简化形态（会自动套用本脚本的正则/状态推断）：

```json
{"lexdiff": "<lexdiff 的原始 stdout/stderr 全文>"}
```
或 `{"suites": {"lexdiff": {"log": "<原始输出>"}}}`。

## 退出码

* 0：成功 / `--check` 一致
* 1：`--check` 漂移、或 `--run` 有套件 FAIL
* 2：用法错误（未知套件、缺少标记、结果文件不存在等）

## 设计上刻意不做的事

1. **不把 06-status.md 全篇改成生成物**。历史版本节（v4.x 附录）里的数字
   很多来自一次性实验，没有可重复的命令；把它们假装成生成物只会制造
   新的"不可复现"。本脚本只接管有明确 `command` 的套件。
2. **不在默认路径跑测试**。生成一次 = 读 JSON + 渲染，毫秒级；
   测试由 `--run` 或 CI job 负责。
3. **不把"未采集"写成 0**。结果 JSON 里没有的套件在文档里显示 `—`，
   避免"没跑"被误读成"跑过且是 0"。
4. **不纳管性能数字 / 外网探针 / 一次性实验**。它们的命令要么依赖机器噪声
   （bench 的 min-of-N），要么依赖外部网络/日期（`tls_probe.py`、HTTPS GET），
   要么只存在于历史附录里。把它们"生成"出来只会制造新的不可复现；
   §1.2 保留人工历史记录的原文，§1.3 单独列出已被证伪的手抄值。
"""

import argparse
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC = os.path.join(ROOT, "docs", "06-status.md")
RESULTS = os.path.join(ROOT, "docs", "status-results.json")
PY = sys.executable
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
IS_WIN = os.name == "nt"
HOST_OS = "win" if IS_WIN else "linux"
HOST = f"{platform.system()}-{platform.release()}-{platform.machine()}"
PLATFORM_LABEL = {"linux": "Linux", "win": "Windows"}


def die(msg):
    """用法/输入错误：打印到 stderr 并退 2（与 argparse 的用法错误同码）。"""
    print(msg, file=sys.stderr)
    raise SystemExit(2)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _host_desc():
    return f"{HOST} / Python {platform.python_version()}"


# ---------------------------------------------------------------------------
# 套件登记表：数字 → 产生命令
# ---------------------------------------------------------------------------
#
# patterns 的 value 是 (正则, group)。取**最后一次**匹配（测试的 summary
# 行在末尾；中间行可能打印过程值）。patterns 缺键时该指标不出现，summary
# 模板用 `?` 兜底 —— 这比硬写 0 安全：提取不到应当看得见。
#
# platforms：该命令在哪能真正跑。不少互操作用例直接 exec .exe，只有
# Windows 原生能跑（Linux 上需要 wine 的脚本自己处理了，见 qlmc_test）。
# tier：fast（默认 --run）、mid、heavy、win。
# render：row = 进 §1.1 表；none = 只提供其它区块（artifacts/selfhost）。


class Suite:
    def __init__(self, sid, title, command, tier, group, summary,
                 argv=None, patterns=None, skip_pattern=None, platforms=None,
                 timeout=3600, note="", prereq=None, probe=None, render="row"):
        self.sid = sid
        self.title = title
        self.command = command
        self.tier = tier
        self.group = group
        self.summary = summary
        self.argv = argv or []
        self.patterns = patterns or {}
        self.skip_pattern = skip_pattern
        self.platforms = platforms or ("linux", "win")
        self.timeout = timeout
        self.note = note
        self.prereq = prereq
        self.probe = probe
        self.render = render


def probe_artifacts():
    """编译两个示例，返回产物字节数。这是 §2 的唯一来源。"""
    out = {}
    tmp = tempfile.mkdtemp(prefix="status_artifacts_")
    try:
        for sid, src in (("hello_bytes", "examples/hello.qma"),
                         ("loop_bytes", "examples/loop_sum.qma")):
            exe = os.path.join(tmp, sid + ".exe")
            r = subprocess.run([PY, CLI, "build", src, "--target", "win",
                                "-o", exe], cwd=ROOT,
                               capture_output=True, text=True, timeout=180)
            if r.returncode != 0 or not os.path.isfile(exe):
                return "FAIL", {"error": (r.stdout + r.stderr)[-300:]}
            out[sid] = os.path.getsize(exe)
        return "PASS", out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def parse_selfhost(text):
    """解析 tools/dev/selfhost_status.py 的人类可读输出。"""
    m = {
        "stages_ok": None, "stages_total": None, "e2e": "",
        "core_lines": None, "stage0_lines": None, "qlmc_lines": None,
        "components": [], "python_only": [],
    }
    for a, b in re.findall(r"阶段自举：(\d+)/(\d+)", text):
        m["stages_ok"], m["stages_total"] = int(a), int(b)
    mm = re.search(r"端到端自举.*?：(.+)$", text, re.M)
    if mm:
        m["e2e"] = mm.group(1).strip()
    mm = re.search(r"Quelmara 核心 (\d+) 行（bootstrap/）\s+/  "
                   r"Python stage-0 (\d+) 行", text)
    if mm:
        m["core_lines"], m["stage0_lines"] = int(mm.group(1)), int(mm.group(2))
    mm = re.search(r"Quelmara 单体编译器 .*? = (\d+) 行", text)
    if mm:
        m["qlmc_lines"] = int(mm.group(1))
    for ln in text.splitlines():
        # 阶段表：名字与状态之间、状态与行号之间、行号与说明之间都是 ≥2 空格
        mm = re.match(r"^(.+?)\s{2,}([✅❌🟡].*?)\s{2,}(\d+)\s{2,}(.+)$", ln)
        if mm:
            m["components"].append({
                "name": mm.group(1).strip(),
                "status": mm.group(2).strip(),
                "line": int(mm.group(3)),
                "desc": mm.group(4).strip(),
            })
            continue
        mm = re.match(r"^\s{2}(.+?)\s{2,}(\d+) 行\s{2,}(.+)$", ln)
        if mm:
            m["python_only"].append({
                "name": mm.group(1).strip(),
                "lines": int(mm.group(2)),
                "desc": mm.group(3).strip(),
            })
    return m


SUITES = [
    # ---- 编译器对拍（Linux/Windows 都能跑，纯 stage-0） ----
    Suite(
        "lexdiff", "词法器对拍", "python tests/lexdiff.py", "fast", "编译器对拍",
        "**PASS={pass} FAIL={fail}**（{total} 个源文件，SKIP {skip}）",
        argv=[PY, "tests/lexdiff.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1),
                  "total": (r"共 (\d+) 个源文件", 1)},
        skip_pattern=r"\[SKIP\]", timeout=600),
    Suite(
        "parsediff", "声明级 AST 对拍", "python tests/parsediff.py", "fast",
        "编译器对拍",
        "**PASS={pass} FAIL={fail}**（{total} 个源文件，跳过 {skip}）",
        argv=[PY, "tests/parsediff.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1),
                  "total": (r"共 (\d+) 个源文件", 1),
                  "skip": (r"跳过 (\d+) 个文件", 1)},
        timeout=600),
    Suite(
        "bodydiff", "函数体 dump 对拍", "python tests/bodydiff.py", "fast",
        "编译器对拍",
        "**一致 {dump} / 分叉 {mismatch} / SKIP 同步 {skip_sync} / "
        "SKIP 不同步 {skip_mismatch}**",
        argv=[PY, "tests/bodydiff.py"],
        patterns={"dump": (r"dump 一致\s*:\s*(\d+)", 1),
                  "mismatch": (r"dump 分叉\s*:\s*(\d+)", 1),
                  "skip_sync": (r"SKIP 同步\s*:\s*(\d+)", 1),
                  "skip_mismatch": (r"SKIP 不同步\s*:\s*(\d+)", 1)},
        timeout=900,
        prereq="build/_qp.qex",
        note="诊断项（非门禁）。build/_qp.qex 是 stage-1 body parser 的预构建"
             "产物，仓库里没有生成它的脚本 —— 这是目前唯一找不到来源的数字。"),
    Suite(
        "irdiff", "IR 架构无关对拍", "python tests/irdiff.py", "mid",
        "编译器对拍",
        "**PASS={pass} FAIL={fail} SKIP={skip}**",
        argv=[PY, "tests/irdiff.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        skip_pattern=r"\[SKIP\]", timeout=1200),
    Suite(
        "emitdiff", "发射层确定性对拍", "python tests/emitdiff.py", "fast",
        "编译器对拍",
        "**PASS={pass} FAIL={fail}**",
        argv=[PY, "tests/emitdiff.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        timeout=900),

    # ---- 自举/编译器（重；qlmc_test 需 wine 或 Windows） ----
    Suite(
        "qlmc_test", "qlmc PE 差分（stage-0 vs qlmc）",
        "python tests/qlmc_test.py", "heavy", "自举与编译器",
        "**PASS={pass} FAIL={fail}**",
        argv=[PY, "tests/qlmc_test.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        timeout=3600,
        note="先由 stage-0 编出 build/qlmc.exe（本机约 5 min），再逐例过 wine。"),
    Suite(
        "bootstrap_test", "自举等价 + 不动点",
        "python tests/bootstrap_test.py --strict --keep", "heavy",
        "自举与编译器",
        "**等价 {equiv_num}/{equiv_den} 组；不动点 {fixed}**",
        argv=[PY, "tests/bootstrap_test.py", "--strict", "--keep"],
        patterns={"equiv_num": (r"\[2\].*?：(\d+)/(\d+) 组", 1),
                  "equiv_den": (r"\[2\].*?：(\d+)/(\d+) 组", 2),
                  "fixed": (r"\[3\].*?：(PASS|未达成)", 1)},
        timeout=3600,
        note="--keep 会留下 build/bootstrap/stage2.exe，给 parallel_j4_gate 用。"),
    Suite(
        "qlmc_coverage", "qlmc 覆盖 std/ 模块",
        "python tools/dev/qlmc_coverage.py", "heavy", "自举与编译器",
        "**{cov_ok}/{cov_total} 个模块**",
        argv=[PY, "tools/dev/qlmc_coverage.py"],
        patterns={"cov_ok": (r"qlmc 覆盖 std/: (\d+) / (\d+)", 1),
                  "cov_total": (r"qlmc 覆盖 std/: (\d+) / (\d+)", 2),
                  "baseline": (r"基线 (\d+)", 1)},
        timeout=3600,
        note="逐模块编译 70+ 个 std 模块，本机实测约 25 min。"),
    Suite(
        "parallel_j4_gate", "并行编译确定性（-j4 vs -j1）",
        "python tests/parallel_j4_gate.py --runs 60", "heavy",
        "自举与编译器",
        "**{runs}/{runs} 次 -j{threads} 全部成功且产物 == -j1**",
        argv=[PY, "tests/parallel_j4_gate.py", "--runs", "60"],
        patterns={"runs": (r"PASS：(\d+) 次 -j(\d+) 编译", 1),
                  "threads": (r"PASS：(\d+) 次 -j(\d+) 编译", 2),
                  "fails": (r"FAIL：(\d+) 次并行", 1)},
        timeout=3600,
        prereq="build/bootstrap/stage2.exe",
        note="stage-2 由 bootstrap_test.py --keep 产出。"),

    # ---- ELF 侧 ----
    Suite(
        "elf_diff", "ELF 运行时差分（stage-0 native vs qlmc ELF）",
        "python tests/elf_diff.py --allow-known-red", "heavy", "自举与编译器",
        "**PASS={pass} SKIP={skip} KNOWN-RED={known} FAIL={fail}**"
        "（用例 {total}/{total}）",
        argv=[PY, "tests/elf_diff.py", "--allow-known-red"],
        patterns={"pass": (r"PASS=(\d+) SKIP=(\d+) KNOWN-RED=(\d+) FAIL=(\d+)", 1),
                  "skip": (r"PASS=(\d+) SKIP=(\d+) KNOWN-RED=(\d+) FAIL=(\d+)", 2),
                  "known": (r"PASS=(\d+) SKIP=(\d+) KNOWN-RED=(\d+) FAIL=(\d+)", 3),
                  "fail": (r"PASS=(\d+) SKIP=(\d+) KNOWN-RED=(\d+) FAIL=(\d+)", 4),
                  "total": (r"用例 (\d+)/(\d+)", 1)},
        platforms=("linux",), timeout=1800,
        prereq="build/qlmc.exe",
        note="需要 Linux + wine + build/qlmc.exe（qlmc_test 会产出）。"),

    # ---- 平台/互操作（Windows 原生；Linux 上这些脚本直接 exec .exe） ----
    Suite(
        "run_win_tests", "PE 主回归（Windows）",
        "python tests/run_win_tests.py", "win", "平台/互操作",
        "**PASS={pass} FAIL={fail} SKIP={skip}**",
        argv=[PY, "tests/run_win_tests.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1),
                  "skip": (r"SKIP=(\d+)", 1)},
        platforms=("win",), timeout=3600,
        note="Windows 原生回归；Linux 上大量用例会 SKIP 或无法执行。"),
    Suite(
        "gzip_inflate", "gzip 解码互操作",
        "python tests/gzip_inflate_test.py", "win", "平台/互操作",
        "**PASS={pass} FAIL={fail}**；损坏输入拒绝 {refused_ok}/{refused_total}",
        argv=[PY, "tests/gzip_inflate_test.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1),
                  "refused_ok": (r"损坏输入拒绝 (\d+)/(\d+)", 1),
                  "refused_total": (r"损坏输入拒绝 (\d+)/(\d+)", 2)},
        platforms=("win",), timeout=1800,
        note="脚本直接 exec 产出的 .exe；Linux 上未走 wine（脚本现状，不是数字口径）。",),
    Suite(
        "ecdsa_p256", "ECDSA P-256 验签互操作",
        "python tests/ecdsa_p256_test.py", "win", "平台/互操作",
        "**PASS={pass} FAIL={fail}**",
        argv=[PY, "tests/ecdsa_p256_test.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        platforms=("win",), timeout=1800,
        note="脚本直接 exec 产出的 .exe；Linux 上未走 wine（脚本现状，不是数字口径）。",),
    Suite(
        "x509", "X.509 解析 + 自签验签互操作",
        "python tests/x509_test.py", "win", "平台/互操作",
        "**PASS={pass} FAIL={fail}**",
        argv=[PY, "tests/x509_test.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        platforms=("win",), timeout=1800,
        note="脚本直接 exec 产出的 .exe；Linux 上未走 wine（脚本现状，不是数字口径）。",),
    Suite(
        "x509_chain", "X.509 证书链 / 有效期 / 域名",
        "python tests/x509_chain_test.py", "win", "平台/互操作",
        "**PASS={pass} FAIL={fail}**",
        argv=[PY, "tests/x509_chain_test.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        platforms=("win",), timeout=1800,
        note="脚本直接 exec 产出的 .exe；Linux 上未走 wine（脚本现状，不是数字口径）。",),

    # ---- AArch64 模拟器（纯 Python，跨平台） ----
    Suite(
        "a64_iface", "AArch64 接口 vtable 执行级",
        "python tests/a64_iface_test.py", "mid", "平台/互操作",
        "**PASS={pass} FAIL={fail}**（7 个接口用例）",
        argv=[PY, "tests/a64_iface_test.py"],
        patterns={"pass": (r"PASS=(\d+)", 1), "fail": (r"FAIL=(\d+)", 1)},
        timeout=1800),

    # ---- 文档生成门禁（数字来自源码扫描，不是测试） ----
    Suite(
        "gen_stdlib_doc", "文档生成门禁（模块 / 公开函数）",
        "python tools/dev/gen_stdlib_doc.py --check --require-doc", "fast",
        "文档与门禁",
        "**{modules} 个模块 / {functions} 个公开函数**（内部 {internal}）",
        argv=[PY, "tools/dev/gen_stdlib_doc.py", "--check", "--require-doc"],
        patterns={"modules": (r"(\d+) 个模块", 1),
                  "functions": (r"(\d+) 个公开函数", 1),
                  "internal": (r"内部 (\d+)", 1)},
        timeout=300),

    Suite(
        "doc_std_missing", "doc comment 覆盖（模块 / 公开声明）",
        "python tools/stage0/qlm_cli.py doc std --missing", "fast",
        "文档与门禁",
        "**{modules} 个模块 / {decls} 个公开声明全部有 doc comment**",
        argv=[PY, "tools/stage0/qlm_cli.py", "doc", "std", "--missing"],
        patterns={"modules": (r"(\d+) 个模块", 1),
                  "decls": (r"(\d+) 个公开声明", 1)},
        timeout=300),

    # ---- 其它区块的数据源：不进 §1.1 表 ----
    Suite(
        "selfhost_status", "自举进度（阶段 / 行数）",
        "python tools/dev/selfhost_status.py", "fast", "文档与门禁",
        "**阶段自举 {stages_ok}/{stages_total}；"
        "Quelmara 核心 {core_lines} 行 / stage-0 {stage0_lines} 行**",
        argv=[PY, "tools/dev/selfhost_status.py"],
        patterns={}, render="none", timeout=600),
    Suite(
        "artifacts", "示例产物大小",
        "python tools/dev/gen_status_doc.py --run --suite artifacts", "fast",
        "文档与门禁", "", probe=probe_artifacts, render="none", timeout=300),
]

SUITE_BY_ID = {s.sid: s for s in SUITES}
# selfhost_status 的指标是嵌套结构，pattern 提取不了；单独接一个 parser。
SUITE_BY_ID["selfhost_status"].parse = parse_selfhost  # type: ignore[attr-defined]

TIERS = {
    "fast": lambda s: s.tier == "fast",
    "mid": lambda s: s.tier in ("fast", "mid"),
    "heavy": lambda s: s.tier in ("fast", "mid", "heavy"),
    "win": lambda s: s.tier == "win",
    "all": lambda s: True,
}

GROUPS = ["编译器对拍", "自举与编译器", "平台/互操作", "文档与门禁"]


# ---------------------------------------------------------------------------
# 采集：运行命令 / 从日志提取
# ---------------------------------------------------------------------------

def _extract(suite, text):
    metrics = {}
    for key, (pat, grp) in suite.patterns.items():
        last = None
        for mt in re.finditer(pat, text, re.M):
            last = mt
        if last is not None:
            val = last.group(grp)
            metrics[key] = int(val) if re.fullmatch(r"-?\d+", val or "") else val
    if suite.skip_pattern:
        metrics["skip"] = len(re.findall(suite.skip_pattern, text, re.M))
    parser = getattr(suite, "parse", None)
    if parser is not None:
        metrics.update(parser(text))
    return metrics


def _infer_status(suite, text, metrics):
    # selfhost_status 是信息型采集：没有 PASS= 行，也没有 EXIT=0；
    # 阶段数就是判据（8/8 = PASS）。
    if suite.sid == "selfhost_status" and metrics.get("stages_ok") is not None:
        return "PASS"
    m = re.search(r"^EXIT=(\d+)\s*$", text, re.M)
    if m:
        return "PASS" if int(m.group(1)) == 0 else "FAIL"
    if isinstance(metrics.get("fail"), int):
        return "PASS" if metrics["fail"] == 0 else "FAIL"
    if "FAIL：" in text or "FAIL: " in text:
        return "FAIL"
    if "PASS" in text:
        return "PASS"
    return "UNKNOWN"


def _fmt_metrics(suite, metrics):
    class _D(dict):
        def __missing__(self, k):
            return "?"

    try:
        return suite.summary.format_map(_D(metrics))
    except Exception:
        return "?"


def _entry(status, metrics, command, elapsed, exit_code=None, log_tail=""):
    return {
        "status": status,
        "exit_code": exit_code,
        "elapsed_s": round(elapsed, 2) if elapsed is not None else None,
        "command": command,
        "collected_at": _now(),
        "host": _host_desc(),
        "commit": _head_commit(),
        "metrics": metrics,
        # 通过时不留日志尾巴：JSON 是摘要，原始日志由 CI artifact 保存。
        # 失败/超时才留 2 KB，方便事后定位，不把整份日志塞进仓库。
        "log_tail": log_tail[-2000:] if log_tail and status in ("FAIL", "TIMEOUT", "UNKNOWN") else "",
    }


def _head_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True,
                              timeout=10).stdout.strip() or "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


def _prereq_ok(suite):
    if not suite.prereq:
        return True, ""
    p = suite.prereq if os.path.isabs(suite.prereq) else os.path.join(ROOT, suite.prereq)
    if os.path.isfile(p):
        return True, ""
    return False, f"缺少前置产物 {suite.prereq}"


def run_suite(suite):
    """跑一个套件，返回结果 entry。"""
    if HOST_OS not in suite.platforms:
        need = " / ".join(PLATFORM_LABEL.get(p, p) for p in suite.platforms)
        reason = f"{PLATFORM_LABEL.get(HOST_OS, HOST_OS)} 上不适用；需要 {need}"
        return _entry("SKIP", {"reason": reason}, suite.command, 0,
                      log_tail=f"平台不匹配：host={HOST_OS}")

    ok, why = _prereq_ok(suite)
    if not ok:
        return _entry("SKIP", {"reason": why}, suite.command, 0, log_tail=why)

    if suite.probe is not None:
        t0 = time.time()
        try:
            status, metrics = suite.probe()
        except Exception as ex:  # noqa: BLE001
            return _entry("FAIL", {"error": str(ex)}, suite.command, time.time() - t0,
                          exit_code=1, log_tail=repr(ex))
        return _entry(status, metrics, suite.command, time.time() - t0,
                      exit_code=0 if status == "PASS" else 1)

    print(f"[run] {suite.sid}: {suite.command}", flush=True)
    t0 = time.time()
    try:
        r = subprocess.run(suite.argv, cwd=ROOT, capture_output=True, text=True,
                           errors="replace", timeout=suite.timeout)
        dt = time.time() - t0
        text = (r.stdout or "") + (r.stderr or "")
        metrics = _extract(suite, text)
        status = "PASS" if r.returncode == 0 else "FAIL"
        tail = "\n".join(text.splitlines()[-8:])
        print(f"[done] {suite.sid}: {status}  {dt:.1f}s  {tail}", flush=True)
        return _entry(status, metrics, suite.command, dt, exit_code=r.returncode,
                      log_tail=text)
    except subprocess.TimeoutExpired as ex:
        dt = time.time() - t0
        text = ((ex.stdout or "") + (ex.stderr or "")) if isinstance(ex.stdout, str) else ""
        print(f"[done] {suite.sid}: TIMEOUT  {dt:.1f}s", flush=True)
        return _entry("TIMEOUT", _extract(suite, text), suite.command, dt,
                      exit_code=None, log_tail=text)


def load_log(sid, path):
    suite = SUITE_BY_ID.get(sid)
    if suite is None:
        die(f"未知套件：{sid}（用 --list 看可用套件）")
    if not os.path.isfile(path):
        die(f"找不到日志：{path}")
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    metrics = _extract(suite, text)
    status = _infer_status(suite, text, metrics)
    try:
        mtime = os.path.getmtime(path)
        collected = datetime.datetime.fromtimestamp(
            mtime, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except OSError:
        collected = _now()
    entry = _entry(status, metrics, suite.command, None, log_tail=text)
    entry["collected_at"] = collected
    return entry


# ---------------------------------------------------------------------------
# results JSON
# ---------------------------------------------------------------------------

def new_results():
    return {
        "schema": 1,
        "tool": "tools/dev/gen_status_doc.py",
        "updated_at": _now(),
        "host": _host_desc(),
        "commit": _head_commit(),
        "suites": {},
    }


def normalize_simple(data):
    """把 {"lexdiff": "raw log"} 或 {"lexdiff": {...}} 统一成入口格式。"""
    out = {}
    for sid, val in data.items():
        suite = SUITE_BY_ID.get(sid)
        if suite is None:
            die(f"结果 JSON 里有未知套件：{sid}（用 --list 看可用套件）")
        if isinstance(val, str):
            metrics = _extract(suite, val)
            out[sid] = _entry(_infer_status(suite, val, metrics), metrics,
                              suite.command, None, log_tail=val)
        elif isinstance(val, dict):
            if "metrics" in val:
                entry = dict(val)
                entry.setdefault("status", "UNKNOWN")
                entry.setdefault("command", suite.command)
                entry.setdefault("collected_at", _now())
                entry.setdefault("host", _host_desc())
                entry.setdefault("commit", _head_commit())
                out[sid] = entry
            elif "log" in val:
                text = val["log"]
                metrics = _extract(suite, text)
                entry = _entry(_infer_status(suite, text, metrics), metrics,
                               val.get("command", suite.command),
                               val.get("elapsed_s"), log_tail=text)
                entry["collected_at"] = val.get("collected_at", entry["collected_at"])
                entry["host"] = val.get("host", entry["host"])
                out[sid] = entry
            else:
                die(f"结果 JSON 里 {sid} 既没有 metrics 也没有 log")
        else:
            die(f"结果 JSON 里 {sid} 的类型不支持：{type(val).__name__}")
    return out


def load_results(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        die(f"结果 JSON 顶层必须是对象：{path}")
    if "suites" not in data:
        data = new_results() | {"suites": normalize_simple(data)}
    else:
        suites = data.get("suites") or {}
        if not isinstance(suites, dict):
            die(f"结果 JSON 的 suites 必须是对象：{path}")
        # 允许 suites 里直接放原始日志字符串
        data["suites"] = normalize_simple(suites)
    data.setdefault("schema", 1)
    data.setdefault("tool", "tools/dev/gen_status_doc.py")
    data.setdefault("updated_at", _now())
    return data


def save_results(data, path=RESULTS, update_provenance=True):
    data["schema"] = 1
    data["tool"] = "tools/dev/gen_status_doc.py"
    data["updated_at"] = _now()
    if update_provenance:
        data["commit"] = _head_commit()
        data["host"] = _host_desc()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    rel = os.path.relpath(path, ROOT)
    print(f"已写入 {rel if not rel.startswith('..') else path}")


def merge_results(base, new):
    out = dict(base)
    out.setdefault("suites", {})
    out["suites"].update(new.get("suites", {}))
    return out


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------

def _cell(s):
    return (s or "").replace("|", "\\|").replace("\n", " ")


def _collected_cell(entry):
    if not entry:
        return "—"
    when = entry.get("collected_at", "?")
    host = entry.get("host", "")
    host = host.split(" / ")[0]
    commit = entry.get("commit", "")
    elapsed = entry.get("elapsed_s")
    tail = f"，{elapsed:.1f}s" if isinstance(elapsed, (int, float)) else ""
    if commit:
        tail += f"，{commit}"
    status = entry.get("status")
    if status in ("SKIP", "TIMEOUT", "UNKNOWN"):
        return f"{when}，{status}{tail}"
    return f"{when}，{host}{tail}"


def _result_cell(suite, entry):
    if entry is None:
        return "—（未采集）"
    status = entry.get("status", "UNKNOWN")
    metrics = entry.get("metrics") or {}
    if status == "SKIP":
        return f"**SKIP**（{metrics.get('reason', '前置条件不满足')}）"
    if status == "TIMEOUT":
        return f"**TIMEOUT**（>{suite.timeout}s）"
    txt = _fmt_metrics(suite, metrics)
    if status == "FAIL":
        return f"**FAIL** · {txt}"
    if status == "UNKNOWN":
        return f"**?** · {txt}"
    return txt


def render_test_suites(results):
    suites = results.get("suites") or {}
    rows = [
        "> **机器生成，勿手改。** 输入是 `docs/status-results.json`；"
        "生成命令 `python3 tools/dev/gen_status_doc.py`。",
        "> `—（未采集）` 表示该套件本次没有结果（**不是 0**）；"
        "带 `--run` 或 `--from-log/--from-json` 才会填。",
        "",
        "| 套件 | 结果 | 命令 | 采集 |",
        "|---|---|---|---|",
    ]
    for group in GROUPS:
        group_suites = [s for s in SUITES if s.render == "row" and s.group == group]
        if not group_suites:
            continue
        rows.append(f"| **{group}** | | | |")
        for s in group_suites:
            entry = suites.get(s.sid)
            rows.append(
                f"| {_cell(s.title)} | {_cell(_result_cell(s, entry))} | "
                f"`{_cell(s.command)}` | {_cell(_collected_cell(entry))} |")
    return "\n".join(rows)


def _kb(n):
    return f"{n / 1024:.1f} KB（{n:,} B）"


def render_artifacts(results):
    entry = (results.get("suites") or {}).get("artifacts")
    metrics = (entry or {}).get("metrics") or {}
    hello = metrics.get("hello_bytes")
    loop = metrics.get("loop_bytes")
    if not isinstance(hello, int) or not isinstance(loop, int):
        hello = loop = None
    rows = [
        "> **机器生成，勿手改。** `python3 tools/dev/gen_status_doc.py --run --suite artifacts` 编译 `examples/` 后测得。",
        "",
        "| 程序 | 大小 | 说明 |",
        "|---|---|---|",
        f"| `examples/hello.qma` → `hello.exe` | "
        f"{_kb(hello) if hello else '—（未采集）'} | 无 CRT，只导入 kernel32 |",
        f"| `examples/loop_sum.qma` → `ls.exe` | "
        f"{_kb(loop) if loop else '—（未采集）'} | 全局 DCE 后只保留可达函数 |",
    ]
    return "\n".join(rows)


def render_selfhost(results):
    entry = (results.get("suites") or {}).get("selfhost_status")
    m = (entry or {}).get("metrics") or {}
    comps = m.get("components") or []
    py = m.get("python_only") or []
    rows = [
        "> **机器生成，勿手改。** 来源：`python3 tools/dev/selfhost_status.py`。",
        "",
        "| 组件 | 状态 | `qlmc.qma` 行号 | 说明 |",
        "|---|---|---|---|",
    ]
    for c in comps:
        rows.append(f"| {_cell(c.get('name'))} | {_cell(c.get('status'))} | "
                    f"{c.get('line', '?')} | {_cell(c.get('desc'))} |")
    for c in py:
        rows.append(f"| {_cell(c.get('name'))} | ⚠️ 仅 Python（{c.get('lines')} 行） | — | "
                    f"{_cell(c.get('desc'))} |")
    if not comps and not py:
        rows.append("| —（未采集） | — | — | 运行 `--run --suite selfhost_status` |")

    core, stage0 = m.get("core_lines"), m.get("stage0_lines")
    ratio = ""
    if isinstance(core, int) and isinstance(stage0, int) and core + stage0:
        ratio = f"；自举占比 {core * 100.0 / (core + stage0):.1f}%"
    rows += [
        "",
        f"**阶段自举 {m.get('stages_ok', '?')}/{m.get('stages_total', '?')}；"
        f"Quelmara 核心 {core if core is not None else '?'} 行 / "
        f"Python stage-0 {stage0 if stage0 is not None else '?'} 行{ratio}；"
        f"`bootstrap/qlmc/qlmc.qma` {m.get('qlmc_lines', '?')} 行。**",
        "",
        f"端到端自举（stage-2 编自己 → stage-3，逐字节相同）：**{m.get('e2e') or '—（未采集）'}**。",
    ]
    return "\n".join(rows)


RENDERERS = {
    "test-suites": render_test_suites,
    "artifacts": render_artifacts,
    "selfhost": render_selfhost,
}


def marker(name):
    return (f"<!-- BEGIN GENERATED: {name} -->",
            f"<!-- END GENERATED: {name} -->")


def replace_block(text, name, body):
    begin, end = marker(name)
    if begin not in text:
        die(f"FAIL：{DOC} 缺少标记 {begin}")
    if end not in text:
        die(f"FAIL：{DOC} 缺少标记 {end}")
    head, rest = text.split(begin, 1)
    if end not in rest:
        die(f"FAIL：{DOC} 的 {begin} 没有对应的 {end}")
    _, tail = rest.split(end, 1)
    return f"{head}{begin}\n{body}\n{end}{tail}"


def render_doc(text, results):
    for name, fn in RENDERERS.items():
        text = replace_block(text, name, fn(results))
    return text


def _read_doc():
    raw = open(DOC, "rb").read()
    crlf = b"\r\n" in raw
    return raw.decode("utf-8").replace("\r\n", "\n"), crlf


# ---------------------------------------------------------------------------
# --check：只比文档区块与结果 JSON，不跑测试
# ---------------------------------------------------------------------------

def _block_text(text, name):
    begin, end = marker(name)
    if begin not in text or end not in text:
        die(f"FAIL：{DOC} 缺少 {begin} / {end} 标记")
    rest = text.split(begin, 1)[1]
    return rest.split(end, 1)[0]


def _table_rows(block):
    """把 markdown 表解析成 {第一列: [其余列]}；忽略表头/分隔线/分组行。"""
    rows = {}
    for ln in block.splitlines():
        s = ln.strip()
        if not s.startswith("|") or set(s) <= set("|-: "):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if cells[0] in ("套件", "程序", "组件"):
            continue
        if cells[0].startswith("**") and cells[0].endswith("**"):
            continue
        rows[cells[0]] = cells[1:]
    return rows


def _check_block(name, doc_text, expected_text, partial=False, only_titles=None):
    actual = _block_text(doc_text, name)
    if name == "test-suites":
        a = _table_rows(actual)
        e = _table_rows(expected_text)
        diffs = []
        if partial and only_titles is not None:
            titles = set(only_titles)
        else:
            titles = set(a) | set(e)
        for title in sorted(titles):
            if title not in a:
                diffs.append(f"  - 文档缺行：{title}")
            elif title not in e:
                diffs.append(f"  - 文档多出行：{title}")
            else:
                # 结果 / 命令两列必须一致；第 3 列（采集时间）不参与门禁
                for idx, label in ((0, "结果"), (1, "命令")):
                    av = a[title][idx] if idx < len(a[title]) else ""
                    ev = e[title][idx] if idx < len(e[title]) else ""
                    if av != ev:
                        diffs.append(f"  - {title}：{label}漂移\n"
                                     f"      文档：{av}\n"
                                     f"      结果：{ev}")
        return diffs

    def _norm(t):
        return "\n".join(ln for ln in t.splitlines()
                         if ln.strip() and not ln.lstrip().startswith(">"))

    if _norm(actual) != _norm(expected_text):
        # 给出行级差异，方便定位
        al, el = _norm(actual).splitlines(), _norm(expected_text).splitlines()
        diffs = []
        for i in range(max(len(al), len(el))):
            av = al[i] if i < len(al) else "<缺行>"
            ev = el[i] if i < len(el) else "<缺行>"
            if av != ev:
                diffs.append(f"  - 第 {i + 1} 行不同\n      文档：{av}\n      结果：{ev}")
                if len(diffs) >= 8:
                    diffs.append("  - …（更多差异已省略）")
                    break
        return diffs
    return []


def check_doc(results, partial=False, label=None):
    text, _crlf = _read_doc()
    bad = []
    suites = results.get("suites") or {}
    only_titles = {s.title for s in SUITES if s.sid in suites}
    for name, fn in RENDERERS.items():
        if partial:
            # 局部校验：结果里没有这个区块的数据源就跳过整个区块
            if name == "artifacts" and "artifacts" not in suites:
                continue
            if name == "selfhost" and "selfhost_status" not in suites:
                continue
        bad += _check_block(name, text, fn(results), partial, only_titles)
    if bad:
        print(f"FAIL：{os.path.relpath(DOC, ROOT)} 的机器生成区块与 "
              f"{label or os.path.relpath(RESULTS, ROOT)} 不一致（{len(bad)} 处）")
        for b in bad:
            print(b)
        print("\n修复：python tools/dev/gen_status_doc.py "
              "（或先 --run/--from-json/--from-log 采集新结果）")
        return 1
    n = len((results.get("suites") or {}))
    print(f"PASS：06-status.md 的 3 个机器生成区块与结果 JSON 一致"
          f"（{n} 个套件有采集结果）")
    return 0


# ---------------------------------------------------------------------------
# --list
# ---------------------------------------------------------------------------

def list_suites():
    print(f"{'套件':<20}{'tier':<7}{'平台':<12}命令")
    print("-" * 100)
    for s in SUITES:
        print(f"{s.sid:<20}{s.tier:<7}{','.join(s.platforms):<12}{s.command}")
        if s.note:
            print(f"{'':<39}{s.note}")
    print("\n数字 → 命令映射：以上每一行就是一个可生成数字的来源。")
    print("没有 command 的数字（一次性实验/性能/外网探针）不纳入生成物，"
          "继续留在 06-status.md 的历史节里。")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def select_suites(args):
    if args.suite:
        ids = []
        for chunk in args.suite:
            ids += [x.strip() for x in chunk.split(",") if x.strip()]
        unknown = [x for x in ids if x not in SUITE_BY_ID]
        if unknown:
            die(f"未知套件：{', '.join(unknown)}（用 --list 看可用套件）")
        return [SUITE_BY_ID[x] for x in ids]

    tiers = args.tier or ["fast"]
    selected = []
    for s in SUITES:
        if any(TIERS[t](s) for t in tiers):
            selected.append(s)
    return selected


def main():
    ap = argparse.ArgumentParser(
        description="生成 docs/06-status.md 的机器生成区块（数字 → 命令）")
    ap.add_argument("--check", action="store_true",
                    help="只检查文档区块与结果 JSON 是否一致（不跑测试）")
    ap.add_argument("--partial", action="store_true",
                    help="与 --check 合用：只校验结果 JSON 里出现的套件"
                         "（CI 只产出部分 artifact 时用）")
    ap.add_argument("--run", action="store_true",
                    help="真的跑套件采集结果（默认只跑 fast 档）")
    ap.add_argument("--suite", action="append", metavar="ID[,ID]",
                    help="只跑指定套件（可重复）")
    ap.add_argument("--tier", action="append", choices=sorted(TIERS),
                    help="按档位选套件（fast/mid/heavy/win/all；默认 fast）")
    ap.add_argument("--from-json", metavar="PATH",
                    help="从已有结果 JSON 生成（替换 docs/status-results.json）")
    ap.add_argument("--from-log", action="append", metavar="ID=PATH",
                    help="从已有测试日志提取数字（可重复）")
    ap.add_argument("--merge", action="store_true",
                    help="--from-json/--from-log 与现有结果合并而不是替换")
    ap.add_argument("--json-out", metavar="PATH",
                    help="额外写一份结果 JSON（CI artifact 用；默认结果文件仍会写）")
    ap.add_argument("--no-save", action="store_true",
                    help="只改文档，不写 docs/status-results.json")
    ap.add_argument("--no-doc", action="store_true",
                    help="只采集结果，不改 06-status.md（CI 分 job 产 artifact 时用）")
    ap.add_argument("--list", action="store_true", help="列出套件 → 命令映射")
    args = ap.parse_args()

    if args.list:
        list_suites()
        return 0

    # ---- 1) 得到结果集 ----
    fresh = new_results()
    if args.run:
        selected = select_suites(args)
        if not selected:
            die("没有选中任何套件")
        print(f"采集 {len(selected)} 个套件：{', '.join(s.sid for s in selected)}")
        for s in selected:
            fresh["suites"][s.sid] = run_suite(s)

    if args.from_log:
        for spec in args.from_log:
            if "=" not in spec:
                die(f"--from-log 需要 ID=路径：{spec}")
            sid, path = spec.split("=", 1)
            fresh["suites"][sid] = load_log(sid.strip(), path.strip())
        print(f"从 {len(args.from_log)} 份日志提取了数字")

    if args.from_json:
        if not os.path.isfile(args.from_json):
            die(f"找不到结果 JSON：{args.from_json}")
        incoming = load_results(args.from_json)
        if args.merge:
            base = load_results(RESULTS) if os.path.isfile(RESULTS) else new_results()
            fresh = merge_results(base, merge_results(fresh, incoming))
        else:
            fresh = incoming
        print(f"读取 {args.from_json}（{len(fresh['suites'])} 个套件）")

    # 没有新输入时，读默认结果文件
    if not (args.run or args.from_log or args.from_json):
        if not os.path.isfile(RESULTS):
            if args.check:
                print(f"FAIL：找不到 {os.path.relpath(RESULTS, ROOT)}"
                      "（先运行 --run 采集，或用 --from-json 指定）")
                return 1
            print(f"WARN：找不到 {os.path.relpath(RESULTS, ROOT)}，"
                  "文档区块将全部显示“未采集”")
            fresh = new_results()
        else:
            fresh = load_results(RESULTS)

    # 合并模式下把默认结果也带上
    if (args.run or args.from_log) and not args.from_json \
            and os.path.isfile(RESULTS):
        # 默认：--run/--from-log 只更新跑到的套件，没跑到的保留旧结果。
        # --check --run 也必须合并，否则没重跑的套件会显示成“未采集”，
        # 把一次局部校验变成整表 FAIL。
        fresh = merge_results(load_results(RESULTS), fresh)

    # ---- 2) 检查 / 写结果 / 写文档 ----
    if args.check:
        rc = check_doc(fresh, partial=args.partial,
                       label=args.from_json or os.path.relpath(RESULTS, ROOT))
        # 提示结果快照与 HEAD 不同步（不阻断：全量重跑很贵）
        snap = fresh.get("commit")
        head = _head_commit()
        if snap and head and snap != head:
            print(f"WARN：结果采集于 commit {snap}，HEAD 是 {head} —— "
                  "数字可能过期；需要真校验请用 --check --run 或重新采集")
        return rc

    # 纯渲染（没给 --run/--from-*）不重写结果文件：否则每次生成都会改
    # updated_at / commit，制造无意义的 diff。
    if not args.no_save and (args.run or args.from_log or args.from_json):
        # --from-json 的来源可能是别的 commit/机器，保留它自己的 provenance；
        # --run/--from-log 是本机采集，刷新成当前 HEAD/host。
        save_results(fresh, RESULTS, update_provenance=not args.from_json)
    if args.json_out:
        save_results(fresh, args.json_out, update_provenance=not args.from_json)

    if args.no_doc:
        print("--no-doc：跳过 06-status.md 的写入")
    else:
        text, crlf = _read_doc()
        new = render_doc(text, fresh)
        if crlf:
            new = new.replace("\n", "\r\n")
        with open(DOC, "wb") as f:
            f.write(new.encode("utf-8"))
        print(f"已更新 {os.path.relpath(DOC, ROOT)} 的 "
              f"{len(RENDERERS)} 个机器生成区块")

    bad = [(sid, e) for sid, e in fresh["suites"].items()
           if e.get("status") in ("FAIL", "TIMEOUT")]
    if bad:
        print("FAIL：以下套件本次采集失败：")
        for sid, e in bad:
            print(f"  - {sid}: {e.get('status')}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
