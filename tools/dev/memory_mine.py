#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全量解析两层项目记忆，交叉核对“登记过但未完成”的条目，生成 MEMORY-BACKLOG.md。

只读：不修改 `.dsh-project-memory/`、编译器、std、tests 或 VERSION。
只用标准库（json / re / glob / subprocess / pathlib）。

输入（默认）：
  /root/Quelmara/.dsh-project-memory                 （第一层：工作树/handoff 索引）
  /root/Quelmara/Quelmara/.dsh-project-memory        （第二层：主树索引）

做法：
  1. 解析全部 shard 桶（含 doc/symbol 条目）、tasks.json、insights.json、
     vectors.json、injection-audit.jsonl；统计去重后的条目与文档路径。
  2. 按“未完成”状态词与类别关键词抽取候选登记（只统计 doc 条目），
     归一化掉 `wt-*` 前缀，避免同一份文档在十个工作树里被重复计数。
  3. 用一份“交叉核对账本”把候选收敛成可执行条目：每条都带记忆来源
     （shard 路径 / insight id / task id）与判据出处（commit / 报告 / 测试）。
     账本里的“已解决”必须同时通过：来源存在于索引、至少一个 commit 可达、
     至少一个文件/测试存在且命中指定文本；否则自动降级为“无法判定”，
     不写假绿。
  4. 输出 MEMORY-BACKLOG.md（确定性：同一输入/同一 HEAD 逐字节相同）。

用法：
  python3 tools/dev/memory_mine.py
  python3 tools/dev/memory_mine.py --strict     # 任一“已解决”证据校验失败则退出码 1
  python3 tools/dev/memory_mine.py --out /tmp/MEMORY-BACKLOG.md
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_L1 = Path("/root/Quelmara/.dsh-project-memory")
DEFAULT_L2 = Path("/root/Quelmara/Quelmara/.dsh-project-memory")

MISSING_RE = re.compile(
    r"未做|未实现|仍未|仍缺|仍潜伏|待做|待修|待查|未接|未覆盖|未验证|未实测|"
    r"未跑|没做|没有证据|无法|缺口|遗留|残余|不支持|暂不|风险|没启用|未支持"
)
DONE_RE = re.compile(
    r"已修|已交付|已收口|已打通|已完成|已落地|已实现|已解决|通过|PASS|✅"
)

CATEGORY_ORDER = ["parfor", "a64", "gfx", "perf", "ci", "p0", "lang"]
CATEGORY_NAMES = {
    "parfor": "parfor / 统一核心",
    "a64": "A64 / arm64",
    "gfx": "gfx / X11 / wine",
    "perf": "性能优化手法",
    "ci": "CI / 门禁",
    "p0": "已知 P0",
    "lang": "语言 / 运行时能力",
}
CATEGORY_KEYWORDS = {
    "parfor": ["parfor", "统一核心", "自动并行", "归约", "ucore", "grain", "worker", "串行"],
    "a64": ["a64", "arm64", "aarch64", "qemu", "发射层", "块 3", "块 4", "块 7", "块 8"],
    "gfx": ["gfx", "x11", "图形", "窗口", "wine", "createwindow", "putimage", "xvfb"],
    "perf": ["性能", "基准", "bench", "licm", "展开", "向量化", "寄存器", "vec 内联", "优化"],
    "ci": ["门禁", "ci", "gate", "差分", "check_docs", "qlmc_test", "elf_diff", "cases"],
    "p0": ["p0", "静默错值", "崩溃", "非确定", "sigsegv", "错值"],
    "lang": ["chan", "闭包", "interface", "泛型", "option", "聚合字段", "嵌套 struct", "语言特性"],
}


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------

def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def load_shards(mem_root):
    """返回 (entries, sources, buckets, bad_buckets)。entries 按 id 去重。"""
    entries = {}
    sources = set()
    buckets = 0
    bad = []
    for fp in sorted(glob.glob(str(Path(mem_root) / "shards" / "*.json"))):
        buckets += 1
        try:
            data = json.loads(read_text(fp))
        except (ValueError, OSError) as exc:
            bad.append((os.path.basename(fp), str(exc)))
            continue
        for item in data.get("items", []):
            rel = item.get("relPath", "")
            if rel:
                sources.add(rel)
            for e in item.get("entries", []):
                key = e.get("id")
                if not key:
                    continue
                if key not in entries:
                    e = dict(e)
                    e["_layer"] = str(mem_root)
                    entries[key] = e
    return list(entries.values()), sources, buckets, bad


def load_json(path, default):
    try:
        return json.loads(read_text(path))
    except ValueError:
        return default


def load_audit(path):
    rows = []
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def load_layer(mem_root):
    entries, sources, buckets, bad = load_shards(mem_root)
    tasks = load_json(Path(mem_root) / "tasks.json", [])
    if isinstance(tasks, dict):
        tasks = tasks.get("tasks", [])
    insights = load_json(Path(mem_root) / "insights.json", {"items": []})
    if isinstance(insights, dict):
        insights = insights.get("items", [])
    vectors = load_json(Path(mem_root) / "vectors.json", {})
    audit = load_audit(Path(mem_root) / "injection-audit.jsonl")
    doc_entries = [e for e in entries if e.get("type") == "doc"]
    return {
        "root": str(mem_root),
        "buckets": buckets,
        "bad_buckets": bad,
        "entries": entries,
        "sources": sources,
        "tasks": tasks,
        "insights": insights,
        "vectors": vectors if isinstance(vectors, dict) else {},
        "audit": audit,
        "doc_entries": doc_entries,
        "symbol_entries": [e for e in entries if e.get("type") != "doc"],
    }


def norm_path(path):
    """去掉工作树前缀，避免同一份文档在多个 wt-* 里被重复计数。"""
    return re.sub(r"^wt-[^/]+/", "", path or "")


def text_of(entry):
    parts = [
        entry.get("title") or "",
        entry.get("summary") or "",
        entry.get("text") or "",
    ]
    return "\n".join(parts)


def status_hits(text):
    return sorted(set(m.group(0) for m in MISSING_RE.finditer(text)))


# ---------------------------------------------------------------------------
# 账本：已解决 / 仍缺 / 无法判定
# 每条 sources 只能引用记忆目录里真实存在的东西（shard 路径 / insight / task）。
# 每条“已解决”的 evidence 必须包含至少一个 commit 与一个文件或测试。
# ---------------------------------------------------------------------------

TSK_BUILD = "tsk_b93f4579_establish-fast-build-ver_mx4xyksh_ee8689"
TSK_BASE = "tsk_b93f4579_摸清性能基线-找出与-c-对比最差的基准及测量-_mx68mbub_e8f1c1"
TSK_MEM2 = "tsk_b93f4579_解析两层项目记忆并核实未完成清单与验收口径_mxmtwnt4_c30cae"
TSK_TRACKS = "tsk_b93f4579_解析项目记忆与文档-核实三条轨道的未完成项-统一_mxmv5c2m_c4f64d"

INS_PERF_1 = "ins_9cce92e9-c172-4972-a922-b85594d7875a"
INS_PERF_2 = "ins_4ee30b4a-6540-40dd-958b-3f74c657dc2e"
INS_PERF_3 = "ins_43a7d4ba-7896-43b2-a44e-9f23f8907053"
INS_PERF_4 = "ins_8380c264-faef-4af6-9294-ae742a8006ad"


def shard(path):
    return ("shard", path)


def insight(iid):
    return ("insight", iid)


def task(tid):
    return ("task", tid)


def f(rel, needle=None):
    return ("file", rel, needle)


def test(rel, needle=None):
    return ("test", rel, needle)


def code(rel, needle=None):
    return ("code", rel, needle)


def c(sha):
    return ("commit", sha)


RESOLVED = [
    {
        "id": "R01",
        "category": "parfor",
        "title": "S1 自动并行形状提升 + `--serial`（候选 0 / A）",
        "summary": "S1 的三条判据实测失败、代码整体回退：`--serial` 在解析期读不到（B-B），"
                   "降级开关对 `parfor` 零影响；自动提升做在 lowering 之前，而 lowering 手里是 "
                   "`Node` 值快照（B-A），改 AST pass 看不见。",
        "sources": [shard("handoff/UC-HANDOFF.md"), shard("handoff/S1-BLOCKERS.md"),
                    shard("wt-uc/RELEASE.md"), shard("wt-s1b/S1-REPORT.md")],
        "evidence": [c("f97d7da"), c("171f8b6"), c("5c6767e"),
                     f("docs/versions/v5.55/CHANGELOG.md", "## 一、统一核心 S1"),
                     f("docs/reports/S1-REPORT.md", "## 2. 验收逐条"),
                     test("tests/unified_core_test.py", "ordinary"),
                     f("tools/dev/check_ucore_parity.py")],
        "cmd": "python3 tests/unified_core_test.py --qlmc <qlmc>; "
               "python3 tools/dev/check_ucore_parity.py --qlmc <qlmc>",
        "note": "修法利用解析期语法字面量判定，避开 B-A；B-A 仍是 L2/L3 的前置（见 M15）。",
        "keywords": ["S1", "自动并行", "parfor", "serial", "自动提升"],
    },
    {
        "id": "R02",
        "category": "parfor",
        "title": "S2 / S2+ 归约形状两侧响亮拒绝",
        "summary": "f64 归约在 stage-0 静默输出 0、在 qlmc 让编译器自己 "
                   "`vec index out of bounds`；两个归约变量在 stage-0 静默错值、qlmc 诊断错位。",
        "sources": [shard("handoff/UC-HANDOFF.md"), shard("wt-uc/RELEASE.md"),
                    shard("docs/09-unified-core.md")],
        "evidence": [c("c46e04a"), c("8fe4daf"),
                     f("docs/versions/v5.55/CHANGELOG.md", "## 二、统一核心 S2+"),
                     f("docs/reports/S2-WIDEN-REPORT.md", "两侧同文"),
                     test("tests/bad/parfor_f64_red.qma")],
        "cmd": "python3 tools/dev/check_bad.py",
        "note": "残差：数组元素/struct 字段初值仍可能漏报（M01）。",
        "keywords": ["S2", "f64 归约", "归约变量", "parfor", "响亮拒绝"],
    },
    {
        "id": "R03",
        "category": "a64",
        "title": "A64 P0：自举产物“非确定性”根因",
        "summary": "登记为“同一份源两次冷编产物相同、其中一版编 A64 夹具稳定崩，且注释/探针会改变结果”，"
                   "怀疑未初始化内存；实际根因是 A64 fix-kind 被二次编码，`kind=48` 被解成 FK_STR。",
        "sources": [shard("handoff/A64-NONDETERMINISM.md"), shard("handoff/A64-HANDOFF.md")],
        "evidence": [c("c2810c2"), c("ec999a4"),
                     f("docs/reports/P0-A64-ROOTCAUSE.md", "A64 fix-kind 被二次编码"),
                     f("docs/versions/v5.55/CHANGELOG.md", "## 三、A64 P0")],
        "cmd": "用修好的 qlmc 编 t15/fib/t_mem，qemu-aarch64 与 --target elf 逐字节对拍",
        "note": "修法是 12 个调用点改回裸 FK_* + 入口断言；旧 /tmp 崩源本身不在本谱系（U10）。",
        "keywords": ["A64", "非确定性", "P0", "fix-kind", "vec index out of bounds"],
    },
    {
        "id": "R04",
        "category": "a64",
        "title": "A64 块 3：运行库全接线 + 反查闸",
        "summary": "A64 运行库只接了少数例程，CALLRT 未放行；vec/print(bool)/eprint/断言等程序"
                   "在编译期被点名拒绝，A64 仍是 toy 子集。",
        "sources": [shard("handoff/A64-HANDOFF.md"), shard("handoff/A64B-NOTES.md")],
        "evidence": [c("31f1092"), c("85ba3f1"), c("083d2c0"),
                     f("docs/reports/A64-BLOCK3-REPORT.md", "反查闸"),
                     test("tests/a64_mem_test.py"),
                     f("docs/versions/v5.55/CHANGELOG.md", "## 四、A64 块 3")],
        "cmd": "python3 tests/a64_mem_test.py --qlmc <qlmc>",
        "note": "8 个例程接线 + OP_ZERON；反查闸让未接线的 RT_* 编译期点名，不再静默 bl 进 x86 死字节。",
        "keywords": ["A64", "块 3", "运行库", "CALLRT", "反查闸"],
    },
    {
        "id": "R05",
        "category": "a64",
        "title": "A64 块 4：栈形参 / 窄化截断 / 动态清零 + 8 个实参寄存器",
        "summary": "实参寄存器只有 x0–x3、无栈形参、无窄化截断/动态清零；gfx 所需的 opcode 47/35 "
                   "未实现，`--target arm64` 仍被拒。",
        "sources": [shard("handoff/A64-HANDOFF.md"), shard("wt-a64e/A64-REPORT.md"),
                    shard("handoff/AGFX-HANDOFF.md")],
        "evidence": [c("c87280c"), c("41637be"), c("78d1ed2"),
                     f("docs/reports/A64-BLOCK4-REPORT.md", "栈形参"),
                     f("docs/versions/v5.56/CHANGELOG.md", "## 一、A64 块 4"),
                     test("tests/a64_arch_test.py")],
        "cmd": "python3 tests/a64_arch_test.py --qlmc <qlmc>; python3 tests/gfx_test.py",
        "note": "块 4 同时把 gfx 必需面（CALLV/CALLR/SYSCALL/DIVC/CSUBNS/RETAGG/RETSRET）放行。",
        "keywords": ["A64", "块 4", "栈形参", "窄化", "PARAMSTK", "TRUNC"],
    },
    {
        "id": "R06",
        "category": "gfx",
        "title": "AGFX elf 端：X11 建窗 BadMatch 与像素证据",
        "summary": "elf 端 X11 建窗被 server 回 BadMatch(-3)，像素证据未达成；一度被登记为 qlmc "
                   "内存写路径问题，实际是 5 处 X11 协议错（资源 id、CreateWindow 长度、SelectInput、"
                   "GetImage、PutImage）。",
        "sources": [shard("handoff/AGFX-HANDOFF.md"), shard("wt-agfx/gfx/REPORT.md"),
                    shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [c("5e310b0"),
                     f("docs/versions/v5.55/CHANGELOG.md", "## 五、三端图形 AGFX"),
                     f("docs/07-gaps.md", "4.16 🟡"),
                     test("tests/gfx_test.py")],
        "cmd": "python3 tests/gfx_test.py（需 Xvfb；无 Xvfb 时按脚本 SKIP）",
        "note": "判据是 X server 自己 GetImage：`cpu_cs == dc_cs`；不是“应该能画”。",
        "keywords": ["AGFX", "X11", "BadMatch", "PutImage", "像素"],
    },
    {
        "id": "R07",
        "category": "gfx",
        "title": "AGFX arm64 端：三端图形打通",
        "summary": "arm64 端因 A64 发射层未实现 opcode 29/53/54 而编译失败；X11 协议本身架构无关，"
                   "但 syscall 编号在 x86-64 与 AArch64 上不同。",
        "sources": [shard("wt-agfx/docs/13-gfx.md"), shard("handoff/AGFX-HANDOFF.md")],
        "evidence": [c("78d1ed2"), c("c5938de"),
                     f("docs/versions/v5.56/CHANGELOG.md", "## 三、判据"),
                     f("docs/13-gfx.md", "arm64 端自 v5.56"),
                     test("tests/gfx_test.py")],
        "cmd": "QF=qemu-aarch64 python3 tests/gfx_test.py（Xvfb 320x200x24）",
        "note": "[5]/[5b]/[5c]/[5d] 判“能跑 + 与 x86-64 逐字节相同 + 负向明确失败 + 协议编码相同”。",
        "keywords": ["AGFX", "arm64", "gfx", "Xvfb", "opcode 53"],
    },
    {
        "id": "R08",
        "category": "gfx",
        "title": "跨架构 syscall 编号修正（std/x11）",
        "summary": "`std/x11` 注释断言 read/write/close/socket/connect/openat 的编号在 x86-64 与 "
                   "AArch64 上相同；v5.56 实测为假（41 在 AArch64 上是 io_setup），arm64 连接直接失败。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [c("c5938de"),
                     f("docs/versions/v5.56/CHANGELOG.md", "syscall 编号按 `target_arch()`"),
                     code("std/x11.qma", "target_arch()")],
        "cmd": "同 R07；协议编码仍逐字节相同，变的是 syscall 字面量",
        "note": "代码已修；`docs/13-gfx.md §2.3` 仍留着旧表述，见 M43。",
        "keywords": ["X11", "syscall", "arm64", "target_arch"],
    },
    {
        "id": "R09",
        "category": "p0",
        "title": "AGFX 七类“静默错值”：1 条真实、5 条复测不成立、其余归协议层",
        "summary": "AGFX 报告 elf 端七类静默错值（`int == str` SIGSEGV、连续 mem_store8 丢写等），"
                   "一度准备按七类排期；v5.55 复测只有第 1 条真实，第 2–6 条复现不出，BadMatch 类归 X11 协议。",
        "sources": [shard("wt-agfx/docs/07-gaps.md"), shard("wt-agfx/gfx/REPORT.md")],
        "evidence": [c("4548d93"), c("5e310b0"),
                     f("docs/07-gaps.md", "复测不成立"),
                     f("docs/reports/P0-REPORT.md", "七类静默错值"),
                     test("tests/bad/int_str_cmp.qma")],
        "cmd": "python3 tools/dev/check_bad.py（int_str_cmp / int_str_cat 两侧同文）",
        "note": "教训：把“库层观察”直接登记成“编译器缺陷”会误导排期；先抓产物实际字节。",
        "keywords": ["AGFX", "静默错值", "int == str", "mem_store8", "P0"],
    },
    {
        "id": "R10",
        "category": "perf",
        "title": "基准源码层对齐 gcc 白拿的变换（v4.176–v4.186）",
        "summary": "基准与 C 差 1.5–4×，根因是 gcc -O2 自动做 LICM/强度削减/展开/CSE/SWAR，"
                   "qlmc 不做；当时的解法是在基准 `.qma` 源码层显式写出，并在 `insights.json` 记下"
                   "“必须用 let 走 callee-saved，临时寄存器不够会回退”的边界。",
        "sources": [insight(INS_PERF_1), insight(INS_PERF_2), insight(INS_PERF_3),
                    insight(INS_PERF_4), shard("docs/handoff/PERF-ROADMAP.md")],
        "evidence": [c("08fb0dc"),
                     f("docs/versions/v4.177/CHANGELOG.md", "基准源码层"),
                     f("docs/versions/v4.181/CHANGELOG.md", "循环展开与强度削减"),
                     f("docs/versions/v4.186/CHANGELOG.md", "数据指针直写"),
                     f("docs/versions/v4.195/CHANGELOG.md", "恒等式"),
                     f("docs/reports/BENCH-AUTO-REPORT.md", "76 项")],
        "cmd": "WINE=... QLMC=... python3 bench/speed/run.py --langs quelmara c --only <id> --reps 5",
        "note": "只在基准源码层兑现，编译器级 LICM/展开/向量化/vec 布局仍未做（M19–M23、M44）。",
        "keywords": ["性能", "基准", "LICM", "强度削减", "循环展开", "insight"],
    },
    {
        "id": "R11",
        "category": "a64",
        "title": "A64B 死字节的有害部分：`rt_pos` 不再被 x86 例程覆盖",
        "summary": "A64 产物里仍发射整串 x86 运行库（约 5.1 KB 死字节）；更危险的是 late runtime 之后"
                   "调用的 x86 例程会把 `rt_pos` 覆盖回死字节，`_a64_text_end` 顺序一旦被破坏就 bl 到空处。",
        "sources": [shard("handoff/A64B-NOTES.md")],
        "evidence": [c("31f1092"),
                     f("docs/reports/A64-BLOCK3-REPORT.md", "不再写 `rt_pos`"),
                     f("docs/reports/A64-BLOCK3-REPORT.md", "仍要发字节")],
        "cmd": "python3 tests/a64_mem_test.py --qlmc <qlmc>（含布局零变化与负控）",
        "note": "死字节的体积残留仍在（M07），但不再影响正确性。",
        "keywords": ["A64", "死字节", "rt_pos", "A64B", "START_OFF"],
    },
    {
        "id": "R12",
        "category": "ci",
        "title": "统一门禁入口 + 基线红项归类 + 最终门禁报告",
        "summary": "门禁只能逐项手跑，基线红项（bad / qlmc_test 版本差、XDG 噪声、elf_diff 已知红、"
                   "gfx 三红）没有统一归类；Lead 合并阶段要跑 check_docs / check_cases / qlmc_test / selfhost。",
        "sources": [task(TSK_TRACKS), shard("docs/05-toolchain.md")],
        "evidence": [c("1ae17fc"), c("b425c3a"), c("aa829a8"),
                     f("tools/dev/gate_all.py"),
                     f("docs/reports/GATE-BASELINE.md", "门禁基线"),
                     f("FINAL-GATE.md", "最终全套门禁")],
        "cmd": "python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/gate",
        "note": "FINAL-GATE 记录 6 PASS / 2 FAIL / 0 SKIP，并逐条对照基线 18 条红项；没有改判据。",
        "keywords": ["门禁", "gate_all", "GATE-BASELINE", "FINAL-GATE", "CI"],
    },
    {
        "id": "R13",
        "category": "ci",
        "title": "A64 / 图形 / 统一核心门禁接进 CI",
        "summary": "A64、gfx、统一核心的判据只在本地零散脚本里，没有 CI job，也没有一条可复跑的"
                   "本地命令；跨机器回归无法发现。",
        "sources": [task(TSK_TRACKS), shard("handoff/A64-HANDOFF.md")],
        "evidence": [c("7dfb37e"), c("1c097df"),
                     f(".github/workflows/ci.yml", "a64gates"),
                     f("tools/dev/run_a64_gates.sh"),
                     f("docs/reports/CI-A64-REPORT.md", "a64gates")],
        "cmd": "bash tools/dev/run_a64_gates.sh --qlmc <qlmc>",
        "note": "CI 里 a64gates 只是“本地可复跑”的镜像；真实 GitHub Actions 首跑仍未发生（M33）。",
        "keywords": ["CI", "a64gates", "A64", "门禁", "run_a64_gates"],
    },
    {
        "id": "R14",
        "category": "ci",
        "title": "最终门禁唯一新增红项：`_emit_call_args` 判据漂移",
        "summary": "块 4 把 `32 + 8 * k` / `stk = 32 + 8 * nstk` 两条 Win64 布局字面量搬进 helper，"
                   "而 qlmc_test 的源码契约仍在原函数体里找它们，导致确定性红项。",
        "sources": [task(TSK_TRACKS), shard("docs/05-toolchain.md")],
        "evidence": [c("db5b34a"),
                     test("tests/qlmc_test.py", "_emit_call_stack"),
                     f("FINAL-GATE.md", "判据漂移")],
        "cmd": "python3 tools/dev/gate_all.py --only qlmc_test --compiler build/qlmc.exe",
        "note": "只同步判据文本、不改判据意图；判据漂移不是源码功能回归。",
        "keywords": ["qlmc_test", "_emit_call_args", "判据漂移", "门禁"],
    },
    {
        "id": "R15",
        "category": "ci",
        "title": "每版本 CHANGELOG / 06-status / 门禁的交付流程",
        "summary": "任务书把“每版本 docs/versions/<ver>/CHANGELOG.md + 06-status + commit + push + CI”"
                   "列为 pending；当时只有 in_progress 的构建闭环，文档流程还没成形。",
        "sources": [task(TSK_BUILD)],
        "evidence": [c("cdac440"),
                     f("docs/versions/v5.56/CHANGELOG.md"),
                     f("tools/dev/check_docs.py", "版本目录完整性"),
                     f("docs/README.md")],
        "cmd": "python3 tools/dev/check_docs.py",
        "note": "版本目录与索引现在由 check_docs 硬门禁；流程本身已可复跑。",
        "keywords": ["CHANGELOG", "06-status", "版本", "check_docs"],
    },
    {
        "id": "R16",
        "category": "parfor",
        "title": "stage-0 自动并行对等（同一判据两侧）",
        "summary": "S1 的自动提升只有 qlmc 侧，stage-0 没有同口径判定/降级，"
                   "`unified_core_test` 的差分无法在三方（stage-0 / qlmc 默认 / qlmc --serial）成立。",
        "sources": [task(TSK_TRACKS), shard("handoff/UC-HANDOFF.md")],
        "evidence": [c("171f8b6"),
                     f("docs/reports/STAGE0-UCORE-REPORT.md", "check_ucore_parity"),
                     f("tools/dev/check_ucore_parity.py"),
                     test("tests/unified_core_test.py", "ordinary")],
        "cmd": "python3 tools/dev/check_ucore_parity.py --qlmc <qlmc>",
        "note": "两侧同文判定 + 同形状不提升；残差见 M12（@serial 函数级 / toml / 循环变量作用域）。",
        "keywords": ["stage-0", "自动并行", "对等", "check_ucore_parity"],
    },
]


MISSING = [
    # ---- parfor / 统一核心 ----
    {
        "id": "M01", "category": "parfor", "title": "S2 残差：f64 初值来自数组元素 / struct 字段",
        "summary": "`let mut s = a[0]`（f64 元素）或 struct 字段做初值时，解析期没有元素类型信息，"
                   "qlmc 保守放行，产物打印 0（应为归约结果）；stage-0 拒绝。方向为“漏报”的静默错值。",
        "sources": [shard("handoff/UC-HANDOFF.md")],
        "evidence": [f("docs/reports/S2-WIDEN-REPORT.md", "仍有一条静默错值"),
                     f("docs/versions/v5.55/CHANGELOG.md", "S2+ 仍放行"),
                     code("bootstrap/qlmc/qlmc.qma")],
        "entry": "bootstrap/qlmc/qlmc.qma（解析期 `_expr_f64` / 归约候选）+ tests/bad/",
        "effort": "M",
    },
    {
        "id": "M08", "category": "parfor", "title": "G1：worker 没有上下文实参（候选 C）",
        "summary": "合成 worker 签名是 `(lo, hi) -> int`，循环体除下标/常量什么都读不到；"
                   "任何“对容器做 map/reduce”的负载都写不成 `parfor`。",
        "sources": [shard("docs/09-unified-core.md"), shard("handoff/UC-HANDOFF.md")],
        "evidence": [f("docs/09-unified-core.md", "**G1**"),
                     f("docs/09-unified-core.md", "候选 C"),
                     code("bootstrap/qlmc/qlmc.qma")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_mk_reduction` / `_lower_for`）+ 解析期捕获检查",
        "effort": "L",
    },
    {
        "id": "M09", "category": "parfor", "title": "G2：归约形状过窄（f64 / 非 + 算子 / 多归约）",
        "summary": "可用的归约只有“单变量 + 整型 + `+=`”；f64 求和、其他算子、多归约仍不支持，"
                   "S2+ 只做了“响亮拒绝”，没有扩大可接受形状。",
        "sources": [shard("docs/09-unified-core.md")],
        "evidence": [f("docs/09-unified-core.md", "**G2**"),
                     f("docs/09-unified-core.md", "现在做不了")],
        "entry": "bootstrap/qlmc/qlmc.qma（`S_PARFOR` 归约合成）+ tools/stage0/qlm_native.py",
        "effort": "L",
    },
    {
        "id": "M10", "category": "parfor", "title": "G3：没有“可并行”的判据（纯/别名/写集合）",
        "summary": "没有别名分析、没有内存写集合、没有循环信息；`_opt_pure` 只覆盖不碰内存的算术"
                   "操作码，`call/store/load` 一律不纯，编译器无法自己判断一段循环能不能拆。",
        "sources": [shard("docs/09-unified-core.md")],
        "evidence": [f("docs/09-unified-core.md", "**G3**"),
                     f("docs/09-unified-core.md", "要改流水线")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_opt_pure` / 优化层）+ docs/09 §1.2",
        "effort": "L",
    },
    {
        "id": "M11", "category": "parfor", "title": "G4：没有开销模型（候选 B：grain + 动态领块）",
        "summary": "块数 = `cores()` 1:1，无 grain、无“太小就别并行”的门槛；小 span/忙机器上并行是净亏，"
                   "而候选 A 在中等负载上正需要它兜住经济性。",
        "sources": [shard("docs/09-unified-core.md")],
        "evidence": [f("docs/09-unified-core.md", "**G4**"),
                     f("docs/09-unified-core.md", "候选 B")],
        "entry": "bootstrap/qlmc/qlmc.qma（`S_PARFOR` 降低，块数/领块）+ tools/stage0/qlm_mt.py",
        "effort": "M",
    },
    {
        "id": "M12", "category": "parfor", "title": "G5 + 残差：`@serial` / `Quelmara.toml` / 循环变量作用域",
        "summary": "CLI `--serial` 有了，但函数级 `@serial`、`[core] multicore=false` 未接进 qlmc；"
                   "串行 `for` 的循环变量在循环后仍可读（提升版按块作用域，--serial 仍是旧 bug）。",
        "sources": [shard("docs/reports/S1-REPORT.md"), shard("docs/09-unified-core.md")],
        "evidence": [f("docs/reports/S1-REPORT.md", "`@serial` 函数级属性"),
                     f("docs/reports/S1-REPORT.md", "循环变量的既有作用域缺陷"),
                     f("docs/09-unified-core.md", "**G5**")],
        "entry": "bootstrap/qlmc/qlmc.qma（CLI 开关 / `vmap` 作用域）+ Quelmara.toml",
        "effort": "M",
    },
    {
        "id": "M13", "category": "parfor", "title": "G6/G7：数据竞争与并行区 IO 没有规则",
        "summary": "rc 只拦“rc 句柄/栈视图跨线程”，vec/map 是句柄语义、无所有权检查；"
                   "`print` 在 parfor 体里能编过但顺序无定义，也没有禁止。",
        "sources": [shard("docs/09-unified-core.md")],
        "evidence": [f("docs/09-unified-core.md", "**G6**"),
                     f("docs/09-unified-core.md", "**G7**")],
        "entry": "docs/09 §1.2 / §5.1 + 02-language.md §8.3（规范先行）",
        "effort": "L",
    },
    {
        "id": "M14", "category": "parfor", "title": "C4：自动并行没有 `--explain-auto` 通道",
        "summary": "“自动并行生效了”和“把一段本该串行的代码拆错了”在测试里长得一样，"
                   "缺少“为什么提升/为什么不提升”的解释输出。",
        "sources": [shard("docs/09-unified-core.md")],
        "evidence": [f("docs/09-unified-core.md", "**C4**")],
        "entry": "bootstrap/qlmc/qlmc.qma（解析期判定点）+ qlmc CLI",
        "effort": "S",
    },
    {
        "id": "M15", "category": "parfor", "title": "B-A：lowering 拿的是 `nodes` 值快照（L2/L3 前置）",
        "summary": "任何“解析期打标记 + 降低期生效”的改造都会撞上：`_lower_stmt` 第一句 "
                   "`fc.nodes.get(id)` 是值拷贝，pass 改完 AST 后 lowering 仍按旧 `Node` 降级。"
                   "S1 用纯解析期方案绕开了它；L2/L3 绕不开。",
        "sources": [shard("handoff/S1-BLOCKERS.md")],
        "evidence": [f("docs/09-unified-core.md", "要改流水线"),
                     f("docs/09-unified-core.md", "L2")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_lower_block` / `_lower_stmt`）",
        "effort": "L",
    },
    # ---- A64 / arm64 ----
    {
        "id": "M02", "category": "a64", "title": "A64 块 7：f64（D 档）",
        "summary": "FBIN/FCMP/ITOF/FTOI/F64IMM/FNEG 与 RT_F64FMT/FPARSE/ITOF/FTOI 全部未实现；"
                   "`print(1.5)` 在 arm64 仍是编译期点名拒绝，std/math 与 f64 程序无法编到 arm64。",
        "sources": [shard("wt-a64e/docs/handoff/A64-EMIT-IR-DESIGN.md"),
                    shard("wt-a64e/A64-REPORT.md")],
        "evidence": [f("docs/reports/A64-BLOCK4-REPORT.md", "FBIN/FCMP/ITOF/FTOI"),
                     f("docs/versions/v5.56/CHANGELOG.md", "f64（块 7）"),
                     f("docs/reports/A64-BLOCK4-REPORT.md", "全部浮点")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_emit_ir_a64` + `_a64_gen_runtime`）",
        "effort": "L",
    },
    {
        "id": "M03", "category": "a64", "title": "A64 块 8：线程 / 原子（T 档）",
        "summary": "RT_SPAWN/RT_SPAWN_ELF/RT_JOIN、RT_AADD/RT_ACAS/RT_MEMXCHG/RT_MEMDIFF 未接线；"
                   "A64 上 `cores()` 恒 1，自动并行与 spawn 在 arm64 无法验证。",
        "sources": [shard("handoff/A64-HANDOFF.md"), shard("docs/09-unified-core.md")],
        "evidence": [f("docs/reports/A64-BLOCK4-REPORT.md", "RT_SPAWN/RT_SPAWN_ELF/RT_JOIN"),
                     f("docs/versions/v5.56/CHANGELOG.md", "线程/原子（块 8）"),
                     f("docs/09-unified-core.md", "A64 无线程")],
        "entry": "bootstrap/qlmc/qlmc.qma（A64 运行库）+ std/park / std/sync 的 A64 注入",
        "effort": "L",
    },
    {
        "id": "M04", "category": "a64", "title": "A64 块 9：SIMD（V 档）",
        "summary": "XMMLD/XMMST/XMMRR/XMMRI/XMMSH 未实现；`@simd` 形状在 arm64 上仍是编译期拒绝。",
        "sources": [shard("wt-a64e/docs/handoff/A64-EMIT-IR-DESIGN.md")],
        "evidence": [f("docs/reports/A64-BLOCK4-REPORT.md", "XMMLD"),
                     f("docs/versions/v5.56/CHANGELOG.md", "SIMD（块 9）")],
        "entry": "bootstrap/qlmc/qlmc.qma（A64 XMM 槽映射）",
        "effort": "M",
    },
    {
        "id": "M05", "category": "a64", "title": "A64 块 10：RT_STR2INT / 网络 / 交叉自举",
        "summary": "字符串转数、`net_*` 一族的 A64 运行库与“用 --target arm64 编 qlmc 自己”均未做；"
                   "网络还依赖 `std/net/*` 的同类 syscall 编号分叉改造。",
        "sources": [shard("handoff/A64-HANDOFF.md"), shard("wt-a64e/A64-REPORT.md")],
        "evidence": [f("docs/reports/A64-BLOCK4-REPORT.md", "交叉自举"),
                     f("docs/reports/A64-BLOCK4-REPORT.md", "网络内建"),
                     f("docs/versions/v5.56/CHANGELOG.md", "RT_STR2INT")],
        "entry": "bootstrap/qlmc/qlmc.qma（RT 表）+ std/net/* + qlmc 自举链",
        "effort": "L",
    },
    {
        "id": "M06", "category": "a64", "title": "A64 运行库语义缺口（str_cat / OOM / sret / free）",
        "summary": "`str_cat` 每次 mmap 一页且不与 free 配套；A64 OOM 退出码 3 未按 `uses_free` 对齐；"
                   "聚合返回 sret 走 x0 而非 AAPCS64 的 x8；`__free` 不校验指针。",
        "sources": [shard("wt-a64e/A64-REPORT.md")],
        "evidence": [f("docs/versions/v5.55/CHANGELOG.md", "str_cat` 每次 mmap 一页"),
                     f("docs/versions/v5.56/CHANGELOG.md", "sret 走 x0"),
                     f("docs/reports/A64-BLOCK4-REPORT.md", "A64 的 OOM 退出码是 3")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_a64_gen_runtime` / `__alloc` / `RETAGG`）",
        "effort": "M",
    },
    {
        "id": "M07", "category": "a64", "title": "A64 产物体积：x86 late runtime 死字节残留",
        "summary": "`_gen_memmove` / `_gen_strcmp` 为了 x86 布局仍在 A64 产物里发字节；无害但让 .text 变长，"
                   "`START_OFF` 的顺序约束仍需人记住。",
        "sources": [shard("handoff/A64B-NOTES.md")],
        "evidence": [f("docs/reports/A64-BLOCK3-REPORT.md", "仍要发字节"),
                     f("docs/reports/A64-BLOCK3-REPORT.md", "布局零变化")],
        "entry": "bootstrap/qlmc/qlmc.qma（A64 拼装循环 / `_a64_gen_runtime`）",
        "effort": "S",
    },
    # ---- gfx / X11 / wine ----
    {
        "id": "M35", "category": "gfx", "title": "win 端不是真窗口（CreateWindowEx 恒 1400）",
        "summary": "本机 wine-10.0 + 无窗口管理器上 `CreateWindowExW/A` 恒返回 0、`GetLastError=1400`，"
                   "mingw C DLL 同样 1400；当前实现拿 `GetDC(NULL)` 当客户区，没有 HWND。",
        "sources": [shard("wt-agfx/docs/13-gfx.md"), shard("handoff/AGFX-HANDOFF.md")],
        "evidence": [f("docs/13-gfx.md", "win 端不是真窗口"),
                     f("docs/13-gfx.md", "1400")],
        "entry": "std/gfx_win.qma（`gfx_win_open` 只有 DC 路径）",
        "effort": "L",
    },
    {
        "id": "M36", "category": "gfx", "title": "X11 标题：WM_NAME 未接",
        "summary": "`gfx_elf_open` 的 title 参数不生效；X11 核心协议 CreateWindow 没有名字字段，"
                   "正确做法是建窗后发 ChangeProperty(WM_NAME)，本版没接。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "elf 端标题未实现")],
        "entry": "std/x11.qma（WM_NAME / visual / BIG-REQUESTS 协商）+ std/gfx_elf.qma",
        "effort": "S",
    },
    {
        "id": "M37", "category": "gfx", "title": "X11 visual / depth：只支持默认 24bpp",
        "summary": "直接采用 setup 里 root 的 visual/depth（本环境 24bpp TrueColor）；"
                   "8/16/32bpp 或非默认 visual 的选择、colormap 协商没做。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "只支持默认 visual/depth")],
        "entry": "std/x11.qma + std/gfx_elf.qma（`gfx_elf_open`）",
        "effort": "M",
    },
    {
        "id": "M38", "category": "gfx", "title": "X11 关闭语义：WM_DELETE_WINDOW 未协商",
        "summary": "`pump` 已实测收到事件且不阻塞，但无窗口管理器环境；"
                   "“用户点关闭 → gfx_pump 返回 1”的端到端语义未验证。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "关闭语义只测到 pump 非阻塞")],
        "entry": "std/x11.qma（`WM_DELETE_WINDOW` / ClientMessage）+ std/gfx_elf.qma",
        "effort": "S",
    },
    {
        "id": "M39", "category": "gfx", "title": "X11 单请求长度上限：未启用 BIG-REQUESTS",
        "summary": "本服务端 max-request-length=65535 字，PutImage 头 6 字 + 每像素 1 字，"
                   "单次 present 最多 65529 像素；256×256 会返回负值，大窗口不可用。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "没启用 BIG-REQUESTS")],
        "entry": "std/x11.qma（BIG-REQUESTS 协商 + PutImage 分片）",
        "effort": "M",
    },
    {
        "id": "M40", "category": "gfx", "title": "`gfx_fill_rect` 边界裁剪语义不对称",
        "summary": "左/上为负 → 从 0 裁；右/下越界 → 整块丢弃。当前夹具锁的是现状，"
                   "若期望四边部分裁剪需要改核心层。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/reports/GFX-COVER-REPORT.md", "边界语义不对称")],
        "entry": "std/gfx.qma（`gfx_fill_rect`）",
        "effort": "S",
    },
    {
        "id": "M41", "category": "gfx", "title": "gfx 功能面：光标 / 键盘 / 字体 / 缩放 / 双缓冲 / 多窗口 / Xauthority",
        "summary": "这些是 AGFX 明确没做的功能；当前只覆盖最小可用子集（开窗、清屏、点/线/矩形/圆、present、读回）。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "没有做的功能")],
        "entry": "std/gfx.qma + std/gfx_win.qma + std/x11.qma",
        "effort": "L",
    },
    {
        "id": "M42", "category": "gfx", "title": "win 端逐原语设备读回未覆盖",
        "summary": "GFX-COVER 的 win 新夹具只做 CPU 侧；win 设备像素证据仍只有 `gfx_hello_win` 的 4×4 GetDIBits，"
                   "没有逐原语（clear/fill_rect/line/circle）的 win 设备读回。",
        "sources": [shard("wt-agfx/gfx/REPORT.md")],
        "evidence": [f("docs/reports/GFX-COVER-REPORT.md", "win 端只做 CPU 侧")],
        "entry": "tests/gfx_test.py + tests/gfx/ 夹具（win 路径）",
        "effort": "S",
    },
    {
        "id": "M43", "category": "gfx", "title": "文档漂移：`docs/13-gfx.md §2.3` 仍称 syscall 编号两架构相同",
        "summary": "v5.56 已把 `std/x11` 改成按 `target_arch()` 分支，但 13-gfx 的传输层说明仍写着"
                   "“这些编号在 x86-64 与 AArch64 上相同”，与 §5 的 arm64 支持矩阵自相矛盾。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "这些编号在 x86-64 与 AArch64 上"),
                     f("docs/versions/v5.56/CHANGELOG.md", "syscall 编号按 `target_arch()`")],
        "entry": "docs/13-gfx.md §2.3（只改文档，不动代码）",
        "effort": "S",
    },
    # ---- 性能优化手法 ----
    {
        "id": "M19", "category": "perf", "title": "编译器没有循环展开器",
        "summary": "v4.159 逐项反汇编确认 qlmc 完全没有展开器；b35/b53 的差距来自 C 侧 4× 展开。"
                   "v4.181 只是在基准源码层手写展开，编译器零改动。",
        "sources": [shard("docs/07-gaps.md"), shard("docs/handoff/PERF-ROADMAP.md")],
        "evidence": [f("docs/versions/v4.159/CHANGELOG.md", "完全没有循环展开器"),
                     f("docs/07-gaps.md", "真正的缺口（LICM / 展开器 / 向量化 / vec 内联布局）")],
        "entry": "bootstrap/qlmc/qlmc.qma（优化层 / 展开 pass）",
        "effort": "M",
    },
    {
        "id": "M20", "category": "perf", "title": "编译器没有递归内联",
        "summary": "b3/b77 的 3.7×/3.4× 来自 C 侧递归内联 + 5 层展开；qlmc 朴素发两次递归调用。"
                   "v4.195 用算法恒等式在基准源码层反超 C，但“编译器变强”没有发生。",
        "sources": [shard("docs/versions/v4.177/CHANGELOG.md"),
                    shard("docs/versions/v4.195/CHANGELOG.md")],
        "evidence": [f("docs/versions/v4.177/CHANGELOG.md", "递归内联"),
                     f("docs/versions/v4.195/CHANGELOG.md", "编译器侧要补递归内联")],
        "entry": "bootstrap/qlmc/qlmc.qma（lowering / inline pass）",
        "effort": "L",
    },
    {
        "id": "M21", "category": "perf", "title": "LICM 是死 pass；插入机制不安全",
        "summary": "`_licm_inv2` 恒返回 0，一条也提不出去；直接改 `return 1` 会让 b28 SIGSEGV。"
                   "根因是插入机制（边扫边插 + 手工改活跃区间）不可靠，不是判据本身。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "`_licm_inv2` 恒返回 0"),
                     f("docs/07-gaps.md", "SSE2 自动向量化")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_opt_licm` / `_ir_insert`）",
        "effort": "L",
    },
    {
        "id": "M22", "category": "perf", "title": "自动向量化（b61/b48/b52 的 ISA 例外）",
        "summary": "三个基准的差距全部来自 gcc 的 AVX2 自动向量化；qlmc 的标量代码与 gcc 标量版同速。"
                   "上界 1.7–2.0×，但成本与风险不匹配，暂不做。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "SSE2 自动向量化")],
        "entry": "bootstrap/qlmc/qlmc.qma（优化层 + SSE 发射器）",
        "effort": "L",
    },
    {
        "id": "M23", "category": "perf", "title": "ELF 变量寄存器只有 5 个（剩余三项性能差距的共同根因）",
        "summary": "b9_json / b22_knapsack / b79_binary_tree 未压到 ≤1.0 的共同根因是变量池 5 个、"
                   "临时池 4 个；扩池/改用 RSI/RDI 的尝试要么零收益要么 SIGSEGV。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "## 11. 剩余三项性能差距")],
        "entry": "bootstrap/qlmc/qlmc.qma（寄存器分配）+ 运行库 ABI",
        "effort": "L",
    },
    {
        "id": "M24", "category": "perf", "title": "`-jN` 与 `-j1` 编自己产物不一致",
        "summary": "同一份 qlmc 源码，stage-2 多线程、stage-3 `-j1`，产物差 5 字节（R8/R9 对调）；"
                   "多线程本身确定性，是两条路径的分配器状态差异。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "## 10. 待修：`-jN`")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_compile_range` / 分配器 baked/sent/vpin）",
        "effort": "M",
    },
    {
        "id": "M25", "category": "perf", "title": "ELF 目标 `sleep_ms` SIGSEGV",
        "summary": "`--target elf` 的程序调用 `sleep_ms(n)` 会 SIGSEGV（PE 正常）；"
                   "待查 ELF 侧 nanosleep 封装的参数指针/栈槽与 std/time、std/timer 的 Linux 可用性。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "## 9. 待修：ELF 目标的 `sleep_ms`")],
        "entry": "bootstrap/qlmc/qlmc.qma（ELF nanosleep 运行库）+ std/park_linux.qma",
        "effort": "S",
    },
    {
        "id": "M26", "category": "perf", "title": "非负归纳证明的三条保守闸",
        "summary": "`hi` 只认字面量、`<=` 形态整类拒绝、需要 `ndef == 2`；"
                   "放开后能覆盖 while/len 上界/`<=` 三类常见循环，但要各自证明非负与溢出。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "非负归纳：`hi` 只认字面量常量"),
                     f("docs/07-gaps.md", "非负归纳：需要 `ndef == 2`")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_nn_loop_induct`）",
        "effort": "M",
    },
    {
        "id": "M27", "category": "perf", "title": "vec 窄元素槽压缩（降级项）",
        "summary": "`vec[u8]` 仍按 8 字节槽；真实代码里窄 vec 只有 3 处，收益吃不到，"
                   "除非将来出现字节缓冲密集的库。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "vec 窄元素槽压缩")],
        "entry": "bootstrap/qlmc/qlmc.qma（vec 布局）+ 全部 vec 内建 + A64/C 后端",
        "effort": "L",
    },
    {
        "id": "M28", "category": "perf", "title": "SHA-NI 64 轮序列",
        "summary": "SHA-256 65 ms → ~3 ms（20×）；基础设施已有，但本机 CPU 无该扩展，"
                   "必须先写 mini-emulator 验证 8 条 xmm 指令语义。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "SHA-NI 64 轮序列")],
        "entry": "std/sha256.qma + bootstrap/qlmc/qlmc.qma（xmm 发射）",
        "effort": "M",
    },
    {
        "id": "M44", "category": "perf", "title": "vec 内联布局（`[len][cap][data...]`）",
        "summary": "`v.get(i)` 生成 LOADD + 越界检查 + LOADX，C 是一条；每元素多 4–5 条指令。"
                   "5 次尝试全部失败，最后一次 stage-2 死在 FnCtx 构造；是“跑赢 C”的最大杠杆。",
        "sources": [shard("docs/handoff/PERF-ROADMAP.md"), shard("docs/perf/ANALYSIS.md")],
        "evidence": [f("docs/handoff/PERF-ROADMAP.md", "vec 双重访存"),
                     f("docs/07-gaps.md", "vec 内联布局")],
        "entry": "bootstrap/qlmc/qlmc.qma（vec 布局 / `_vec_field` / grow）+ std 容器",
        "effort": "L",
    },
    # ---- CI / 门禁 ----
    {
        "id": "M29", "category": "ci", "title": "qlmc_test 的 wine XDG 噪声",
        "summary": "wine 把 `error: XDG_RUNTIME_DIR ...` 写到 stderr 首行，而 qlmc_test 有 8 处只比首行/原始 stderr；"
                   "条数随 wine 会话波动（基线 1–4，最终跑 8），诊断正文与 rc 不受影响。",
        "sources": [task(TSK_TRACKS), shard("docs/05-toolchain.md")],
        "evidence": [f("FINAL-GATE.md", "XDG 环境噪声"),
                     test("tests/qlmc_test.py", "XDG_RUNTIME_DIR")],
        "entry": "tests/qlmc_test.py（`_diag_body()` / to_int 常量比较）",
        "effort": "S",
    },
    {
        "id": "M30", "category": "ci", "title": "ELF 后端没有运行时 strtod（`s22_f64print` 已知红）",
        "summary": "qlmc ELF 后端没有运行时 strtod，>16 位/次正规/溢出档的 f64 字面量编不出；"
                   "`tests/elf_diff.py` 的 KNOWN_RED 里只剩这一条，std/f64 与 std/math 也因此无法编到 ELF。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "ELF 后端没有运行时 strtod"),
                     test("tests/elf_diff.py", "s22_f64print"),
                     f("FINAL-GATE.md", "已登记缺陷")],
        "entry": "bootstrap/qlmc/qlmc.qma（ELF f64 运行库）+ tests/elf_diff.py",
        "effort": "M",
    },
    {
        "id": "M31", "category": "ci", "title": "elf_diff 裸字节比较没有时间戳归一化",
        "summary": "B009 时间戳归一化只进了 diff_sweep/qlmc_test 的 stdout 判据；elf_diff 走裸字节比较，"
                   "任何带 ISO 时间戳的 ELF 夹具都会随机红；`t62_pool_log` 因此拒绝注册。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "7.71 🟡 未修")],
        "entry": "tests/elf_diff.py + tests/qlm_stdout_norm.py",
        "effort": "S",
    },
    {
        "id": "M32", "category": "ci", "title": "check_cases 的 108 个已知差分缺口",
        "summary": "棘轮门禁以 `--max-gap 108` 放行：108 个可执行夹具未进真差分级；"
                   "数字不涨也不降，缺口本身没有排期。",
        "sources": [task(TSK_TRACKS), shard("docs/BACKLOG.md")],
        "evidence": [f("FINAL-GATE.md", "108 个已知缺口"),
                     f("docs/reports/GATE-BASELINE.md", "108")],
        "entry": "tests/qlmc_test.py 的 CASES + tools/dev/check_cases.py",
        "effort": "L",
    },
    {
        "id": "M33", "category": "ci", "title": "CI 没在真实 GitHub Actions 上跑过；平台矩阵只有 linux",
        "summary": "A64 门禁只在本地等价链路跑过，runner 的 wine 版本/行为未验证；"
                   "Windows/macOS runner 的 A64 行为不在矩阵里。",
        "sources": [shard("docs/05-toolchain.md")],
        "evidence": [f("docs/reports/CI-A64-REPORT.md", "没在真实 GitHub Actions 上跑"),
                     f("docs/reports/CI-A64-REPORT.md", "CI 里仍未覆盖的边界")],
        "entry": ".github/workflows/ci.yml + tools/dev/run_a64_gates.sh",
        "effort": "M",
    },
    {
        "id": "M34", "category": "ci", "title": "CI 的 A64 执行路径不覆盖线程/TLS/parfor",
        "summary": "qemu-aarch64 是用户态模拟，只覆盖单线程运行库语义；A64 的 spawn 线程库未接线，"
                   "线程/TLS/信号/parfor 的 A64 执行路径没有覆盖。",
        "sources": [shard("docs/09-unified-core.md")],
        "evidence": [f("docs/reports/CI-A64-REPORT.md", "线程/TLS/信号/`parfor` 的 A64 执行路径仍未覆盖")],
        "entry": "tests/a64_*.py + .github/workflows/ci.yml（a64gates）",
        "effort": "L",
    },
    # ---- 已知 P0 / 语言能力 ----
    {
        "id": "M16", "category": "p0", "title": "qlmc 完全没有 `chan[T]` / `select`",
        "summary": "`chan` 在 qlmc 里只是关键字（`K_CHAN`），parse 阶段没有分支；"
                   "stage-0 可用，qlmc 报“期望表达式”。这是完整语言特性，不是小补丁。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "4.8 🟠 未实现"),
                     code("bootstrap/qlmc/qlmc.qma", "K_CHAN")],
        "entry": "bootstrap/qlmc/qlmc.qma（parse / TY_CHAN / 运行库 / select）",
        "effort": "L",
    },
    {
        "id": "M17", "category": "lang", "title": "qlmc 聚合字段：嵌套 struct / enum / []T / [N]T / chan 字段",
        "summary": "qlmc 明确拒绝聚合字段（“本版 struct 字段不支持聚合类型”）；"
                   "需要递归布局、字段偏移累加、嵌套初始化、`o.p.a` 地址链四处改造。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "4.11 🟠 未实现"),
                     f("docs/07-gaps.md", "7.74 🟡 qlmc 能力缺口")],
        "entry": "bootstrap/qlmc/qlmc.qma（`_ty_size` / struct 布局 / `E_STRUCTLIT`）",
        "effort": "L",
    },
    {
        "id": "M18", "category": "lang", "title": "qlmc 语言特性分叉簇（interface / 闭包捕获 / `?` / option 等）",
        "summary": "v5.45 汇总的 qlmc 能力缺口：interface 动态分发、闭包捕获、`float` 别名、`?` 传播、"
                   "`option[T]`、`len([N]T)`、多载荷 enum、`arena {}`、map 字段、@derive/macro/const fn/"
                   "泛型 struct 等；多数是“stage-0 支持、qlmc 拒绝”。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "7.74 🟡 qlmc 能力缺口")],
        "entry": "bootstrap/qlmc/qlmc.qma（parser / 类型系统 / lowering，按特性拆分）",
        "effort": "L",
    },
]


UNKNOWN = [
    {
        "id": "U01", "category": "p0", "title": "vreg 编号位移触发 f64 潜伏缺陷（§7.64）",
        "summary": "改变 E_BIN 的 vreg 分配顺序会让 `v.x + v.y` 从 4 变成 3；恢复顺序即恢复。"
                   "无法构造独立最小复现，v5.18 判“不可执行”，v5.45 复核仍未修。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "7.64 🟡 仍潜伏")],
        "why": "缺少能确定性移位 vreg 编号的控制器（PRE-D），现有复现依赖“改编译器内部顺序”。",
        "settle": "先实现 vreg 编号控制器；或在寄存器分配器里加“编号顺序”断言，证明不再依赖隐式契约。",
    },
    {
        "id": "U02", "category": "parfor", "title": "B-C：qlmc 自编时的三个“静默错”形状",
        "summary": "S1 实施时记录：同块 `get → set → get` 吞掉后续 eprint；`fns.push` 后再读同一句柄 "
                   "`vec index out of bounds`；`nodes.push` 与 `stmtline.push` 顺序错会崩。"
                   "当时只能规避（拆独立函数/立即 return/走 `_node`），没有修根因。",
        "sources": [shard("handoff/S1-BLOCKERS.md")],
        "evidence": [f("docs/09-unified-core.md", "现在做不了")],
        "why": "S1 之后没有再次触发；当前源码里也没有对应回归夹具，无法判断是已消失还是潜伏。",
        "settle": "为三个形状各写一个最小 qlmc 自编探针（不依赖 AGFX/parfor），在冷编后逐条验证。",
    },
    {
        "id": "U03", "category": "gfx", "title": "win 端“屏幕可见像素”没有证据",
        "summary": "`GetPixel(screenDC)` 恒 `CLR_INVALID`，屏幕抓图也拍不到（无合成器）；"
                   "“像素进了内存 DC”是实测的，“用户肉眼能看见”没有证据。",
        "sources": [shard("wt-agfx/gfx/REPORT.md")],
        "evidence": [f("docs/13-gfx.md", "屏幕可见性未验证")],
        "why": "本机 wine 无窗口管理器/无合成器，无法做截图级验证。",
        "settle": "在有窗口管理器的真 Windows 或 wine 桌面里跑一次屏幕 GetPixel/截图，并给出像素证据。",
    },
    {
        "id": "U04", "category": "gfx", "title": "win “无显示设备”负向判据不可复现（[2b] SKIP）",
        "summary": "`DISPLAY=\"\"` 时 wine 仍报 `rc=0`（`GetDC(NULL)` 成功）；"
                   "本机无法在不动 mount namespace 的前提下真正藏掉显示，具体回退路径没有定位。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "无显示设备"),
                     f("docs/reports/CI-A64-REPORT.md", "gfx `[2b]` 仍是 SKIP")],
        "why": "环境限制：不是脚本跳过，而是本机无法构造该条件。",
        "settle": "在 mount namespace 里隐藏 `/tmp/.X11-unix` 后重跑；或在真无显示的 Windows runner 上跑。",
    },
    {
        "id": "U05", "category": "gfx", "title": "win 真窗口在真 Windows 上是否可用",
        "summary": "wine 上 `CreateWindowEx` 恒 1400，已证明不是 qlmc ABI 问题（mingw C DLL 同样 1400）；"
                   "但“代码骨架在真 Windows 上能建窗”没有实测，不算交付。",
        "sources": [shard("wt-agfx/docs/13-gfx.md")],
        "evidence": [f("docs/13-gfx.md", "真 Windows 上应当改成真窗口")],
        "why": "本机只有 wine-10.0，没有真 Windows runner；真窗口代码也未接回主路径。",
        "settle": "在真 Windows 上跑一次 `CreateWindowExW` + `SetPixel` + `GetPixel`，给出 HWND 与像素读数。",
    },
    {
        "id": "U06", "category": "a64", "title": "A64 `__alloc` 的原子语义未在多线程下验证",
        "summary": "`__alloc` 的自旋/对齐按单线程 A64 目标验证；A64 的 spawn/join 属块 8，"
                   "多线程下的原子语义没有验证条件。",
        "sources": [shard("handoff/A64-HANDOFF.md")],
        "evidence": [f("docs/reports/P0-A64-ROOTCAUSE.md", "多线程下的原子语义未验证")],
        "why": "A64 无接线线程运行库，无法构造多线程 A64 用例。",
        "settle": "M03（块 8）落地后，用多线程 alloc/free 压测 + qemu 对拍，验证自旋与 bss 对齐。",
    },
    {
        "id": "U07", "category": "lang", "title": "`option[T]` / `result[T,E]` 的状态自相矛盾",
        "summary": "§4.15 写“✅ 已修（v4.249）：option[T]/result[T,E] 在 qlmc 上完全缺失”已收口；"
                   "§7.74 的 v5.45 汇总表却仍把 `option[T]` 标成 ❌。两处不能同时为真。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "4.15 ✅ 已修（v4.249）"),
                     f("docs/07-gaps.md", "7.74 🟡 qlmc 能力缺口")],
        "why": "文档两处冲突，且没有 v5.45 的 option 专项夹具结果；可能是 §7.74 沿用了旧表。",
        "settle": "用当前 qlmc 跑 t19/t20 的 option/result 夹具，记录 rc/stdout；再修 §7.74 或 §4.15。",
    },
    {
        "id": "U08", "category": "lang", "title": "stage-0 回调 ABI 与真 Windows 对齐",
        "summary": "§7.68 登记四条风险：无 `.pdata`/unwind、qlmc 无 `cstr_read`、bool 返回不截断、"
                   "stage-0 奇数栈实参时 call 点 rsp≡8。Wine 容忍，真 Windows 不保证。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "7.68 🟡 已知风险")],
        "why": "本机只有 Wine；7.68.1/7.68.4 没有运行期判据，无法判定真 Windows 行为。",
        "settle": "真 Windows 上跑 7 参回调探针并反汇编 call 点；给 PE 加 `.pdata` 后再验异常展开。",
    },
    {
        "id": "U09", "category": "a64", "title": "A64 `x28` 溢出槽访存路径的覆盖",
        "summary": "§7.73 登记 `ldr/str [x28,#off]` 代码存在但从未执行；块 2 的第一条判据应是"
                   "“6 个变量 + print”。后续 a64_frame_slot 套件是否覆盖到 x28 这条路径，文档没有明确结论。",
        "sources": [shard("docs/07-gaps.md")],
        "evidence": [f("docs/07-gaps.md", "7.73")],
        "why": "后续 A64 套件（frame_slot 12 条）没有逐条说明覆盖的是 s0 还是 x28。",
        "settle": "在 a64_frame_slot 里加“>5 个变量 + 溢出 + print”并用 objdump 确认命中 x28 槽。",
    },
    {
        "id": "U10", "category": "a64", "title": "旧 A64 P0 崩源（qlmc_with_block3_runtime.qma）仍会崩",
        "summary": "P0 报告如实记录：那份含二次编码的源用任何编译器编出来都带错 kind，编 t15 仍 "
                   "`vec index out of bounds`；修复只覆盖 wt-p0a 的源码谱系。该旧源是否还需要迁移，没有结论。",
        "sources": [shard("handoff/A64-NONDETERMINISM.md")],
        "evidence": [f("docs/reports/P0-A64-ROOTCAUSE.md", "本身仍会崩")],
        "why": "旧源只是 /tmp 复现材料，不是仓库分支；是否要修取决于是否还有人当作基线。",
        "settle": "确认该产物已废弃即关闭；若要保留，按 P0 报告 S5 的 13 处只改 kind。",
    },
]

TOP15 = [
    ("M01", "S2 残差：f64 聚合初值的静默错值", "本清单里仍可复现的“编译器算错但程序继续跑”类缺陷；错值比崩溃更危险，且参考实现 stage-0 也会错。", "M"),
    ("M02", "A64 块 7：f64", "arm64 后端不能跑任何 f64 程序；std/math、f64 打印与大量真实负载被编译期点名拒绝，三端只完成整型/字符串子集。", "L"),
    ("M03", "A64 块 8：线程 / 原子", "不仅补 A64 产品能力，也是“自动并行在 arm64 上可验证”的唯一路径；当前 A64 `cores()` 恒 1。", "L"),
    ("M30", "ELF 运行时 strtod（s22_f64print）", "唯一已知的 elf_diff 能力红；同时卡住 std/f64、std/math 等 14 个 A-ports 的 ELF 编译。", "M"),
    ("M05", "A64 块 10：STR2INT / 网络 / 交叉自举", "三端产品后端的最后一大块；不做则 arm64 只能跑离线小节目，网络程序仍需 x86。", "L"),
    ("M04", "A64 块 9：SIMD", "补齐最后一类 opcode；不做会让 `@simd` 在 arm64 上始终是编译期拒绝。", "M"),
    ("M44", "vec 内联布局", "`v.get` 多 4–5 条指令是“跑赢 C”的最大杠杆；5 次失败已把坑摸清，重启成本比新开一项低。", "L"),
    ("M19", "编译器循环展开器", "b35/b53 的结构性差距；目前只在基准源码手写展开，编译器能力没有增长。", "M"),
    ("M20", "编译器递归内联", "b3/b77 的结构性差距；v4.195 的算法恒等式只改了基准，编译器仍朴素发两次递归调用。", "L"),
    ("M21", "LICM / 循环分析 + 插入机制", "LICM 是死 pass，插入机制不安全；不修它，展开与向量化都会复用同一套不可靠的插入。", "L"),
    ("M11", "自动并行候选 B：grain + 动态领块", "候选 A 已交付，但中等负载上 24 块打不满会变慢；B 是 A 的经济性前提。", "M"),
    ("M08", "自动并行候选 C：worker 上下文实参", "解锁“对容器做 map/reduce”的真实负载；不做则自动并行只覆盖纯索引循环。", "L"),
    ("M29", "qlmc_test 的 XDG 噪声归一化", "最便宜的 CI 稳定性修复：8 条红项与源码无关，却让每次门禁都要人工归因。", "S"),
    ("M31", "elf_diff 时间戳归一化", "同一约定只贯彻了两个消费点；修完才能把 t62_pool_log 注册进差分，止住随机红。", "S"),
    ("M36", "gfx X11 完整度（M36–M39）：标题 / 关闭 / visual / BIG-REQUESTS", "三端图形已打通，但“能开窗”之外的产品细节仍缺；256×256 present 直接失败是可见功能洞。", "M"),
]


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

def load_hashes():
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "--all", "--format=%H"],
            capture_output=True, text=True, timeout=30,
        )
        return set(x.strip() for x in out.stdout.splitlines() if x.strip())
    except (OSError, subprocess.SubprocessError):
        return set()


def git_value(args, default=""):
    try:
        out = subprocess.run(["git", "-C", str(ROOT)] + args,
                             capture_output=True, text=True, timeout=20)
        return out.stdout.strip() or default
    except (OSError, subprocess.SubprocessError):
        return default


class Checker:
    def __init__(self, root, sources, insights, tasks, hashes):
        self.root = Path(root)
        self.sources = sources
        self.insights = insights
        self.tasks = tasks
        self.hashes = hashes
        self.cache = {}

    def text(self, rel):
        if rel not in self.cache:
            self.cache[rel] = read_text(self.root / rel)
        return self.cache[rel]

    def check_source(self, src):
        kind, value = src[0], src[1]
        if kind == "shard":
            if value in self.sources:
                return True, "shard 路径在索引里"
            norm = norm_path(value)
            for s in self.sources:
                if norm_path(s) == norm:
                    return True, "归一化 shard 路径在索引里"
            return False, "shard 路径不在两层索引"
        if kind == "insight":
            if any(i.get("id") == value for i in self.insights):
                return True, "insight id 在 insights.json"
            return False, "insight id 不存在"
        if kind == "task":
            if any(t.get("id") == value for t in self.tasks):
                return True, "task id 在 tasks.json"
            return False, "task id 不存在"
        return False, "未知来源类型"

    def check_evidence(self, ev):
        kind = ev[0]
        if kind == "commit":
            sha = ev[1]
            ok = any(h.startswith(sha) for h in self.hashes)
            return ok, ("commit 可达" if ok else "commit 不在当前仓库历史")
        if kind in ("file", "test", "code"):
            rel = ev[1]
            needle = ev[2] if len(ev) > 2 else None
            if not (self.root / rel).is_file():
                return False, "文件不存在"
            if needle:
                if needle not in self.text(rel):
                    return False, "文件里没有指定文本"
            return True, "文件/测试可达"
        return False, "未知证据类型"


def verify_ledger(ledger, checker):
    rows = []
    for item in ledger:
        src_results = [checker.check_source(s) for s in item["sources"]]
        ev_results = [checker.check_evidence(e) for e in item["evidence"]]
        source_ok = all(r[0] for r in src_results)
        ev_ok = all(r[0] for r in ev_results)
        has_commit = any(e[0] == "commit" for e in item["evidence"])
        has_file = any(e[0] in ("file", "test", "code") for e in item["evidence"])
        declared = "resolved" if item in RESOLVED else (
            "missing" if item in MISSING else "unknown")
        if declared == "resolved":
            if not source_ok or not ev_ok or not has_commit or not has_file:
                declared = "unknown"
                item = dict(item)
                item["_downgrade"] = (
                    "来源/证据校验未过：" +
                    "; ".join(r[1] for r in src_results + ev_results if not r[0])
                )
        elif declared == "missing":
            if not source_ok or not ev_ok:
                declared = "unknown"
                item = dict(item)
                item["_downgrade"] = (
                    "登记锚点校验未过：" +
                    "; ".join(r[1] for r in src_results + ev_results if not r[0])
                )
        rows.append({
            "item": item,
            "judgment": declared,
            "source_ok": source_ok,
            "ev_ok": ev_ok,
            "source_results": src_results,
            "ev_results": ev_results,
        })
    return rows


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------

def md_cell(value, limit=220):
    text = (value or "").replace("|", "\\|").replace("\n", " ").strip()
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def source_label(src):
    kind, value = src[0], src[1]
    if kind == "shard":
        return f"`{value}`"
    if kind == "insight":
        return f"`{value}`"
    if kind == "task":
        return f"`{value}`"
    return f"`{value}`"


def evidence_label(ev):
    kind = ev[0]
    if kind == "commit":
        return f"commit `{ev[1]}`"
    if kind in ("file", "test", "code"):
        # 命中文本里本身可能带反引号（如 `@serial` 函数级属性）；不再套一层反引号，
        # 否则表格里会出现不配对的行内代码。
        tail = f"（命中：{ev[2]}）" if len(ev) > 2 and ev[2] else ""
        return f"`{ev[1]}`{tail}"
    return str(ev)


def category_stats(rows):
    stats = {c: {"resolved": 0, "missing": 0, "unknown": 0} for c in CATEGORY_ORDER}
    for row in rows:
        cat = row["item"].get("category", "p0")
        stats.setdefault(cat, {"resolved": 0, "missing": 0, "unknown": 0})
        stats[cat][row["judgment"]] += 1
    return stats


def layer_stats(layer):
    docs = layer["doc_entries"]
    missing_docs = [e for e in docs if MISSING_RE.search(text_of(e))]
    return {
        "buckets": layer["buckets"],
        "entries": len(layer["entries"]),
        "docs": len(docs),
        "symbols": len(layer["symbol_entries"]),
        "doc_paths": len(set(e.get("sourcePath", "") for e in docs)),
        "norm_paths": len(set(norm_path(e.get("sourcePath", "")) for e in docs)),
        "missing_docs": len(missing_docs),
        "missing_norm_paths": len(set(norm_path(e.get("sourcePath", "")) for e in missing_docs)),
        "tasks": len(layer["tasks"]),
        "insights": len(layer["insights"]),
        "audit": len(layer["audit"]),
        "bad_buckets": len(layer["bad_buckets"]),
        "vectors": layer["vectors"],
    }


def category_hits(docs):
    hits = {}
    for cat in CATEGORY_ORDER:
        kws = CATEGORY_KEYWORDS[cat]
        n = 0
        for e in docs:
            t = text_of(e).lower()
            if MISSING_RE.search(t) and any(k.lower() in t for k in kws):
                n += 1
        hits[cat] = n
    return hits


def pick_samples(docs, limit=20):
    preferred = (
        "handoff/", "docs/07-gaps.md", "docs/09-unified-core.md", "wt-uc/",
        "wt-a64e/", "wt-agfx/", "wt-s1b/", "docs/handoff/PERF-ROADMAP.md",
        "docs/perf/ANALYSIS.md", "docs/BACKLOG.md", "docs/06-status.md",
    )
    rows = []
    seen = set()
    narrow = re.compile(
        r"未做|未实现|仍未|待做|待修|未接|未覆盖|未验证|未实测|没做|没启用|暂不|仍缺"
    )
    for e in docs:
        p = norm_path(e.get("sourcePath", ""))
        if not p.startswith(preferred):
            continue
        t = text_of(e)
        # 附录只收“具体未做”的句子；“风险/缺口/无法”这类宽泛词会把章节标题也带进来。
        if not narrow.search(t):
            continue
        key = (p, e.get("title", ""), (e.get("summary") or e.get("text") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        hits = " / ".join(status_hits(t)) or "（宽泛）"
        summary = (e.get("summary") or e.get("text") or "").strip()
        summary = re.sub(r"^#+\s*", "", summary)
        summary = re.sub(r"\s+", " ", summary)
        summary = summary.replace("PASS=", "PASS ")
        rows.append((p, e.get("sourceLine", 0), e.get("title", ""), summary, hits))
    rows.sort(key=lambda r: (r[0], r[1]))
    return rows[:limit]


def build_report(ctx):
    L1, L2 = ctx["L1"], ctx["L2"]
    rows = ctx["rows"]
    stats = category_stats(rows)
    s1 = layer_stats(L1)
    s2 = layer_stats(L2)
    hits = category_hits(L1["doc_entries"] + L2["doc_entries"])
    samples = pick_samples(L1["doc_entries"] + L2["doc_entries"])

    total_res = sum(v["resolved"] for v in stats.values())
    total_mis = sum(v["missing"] for v in stats.values())
    total_unk = sum(v["unknown"] for v in stats.values())
    total_src = sum(len(r["item"]["sources"]) for r in rows)
    checked_src = sum(1 for r in rows for ok, _ in r["source_results"] if ok)
    total_ev = sum(len(r["item"]["evidence"]) for r in rows)
    checked_ev = sum(1 for r in rows for ok, _ in r["ev_results"] if ok)
    downgraded = [r for r in rows if r["item"].get("_downgrade")]

    out = []
    out.append("# MEMORY-BACKLOG — 两层项目记忆全量挖掘与剩余项核对")
    out.append("")
    out.append("> 生成：`python3 tools/dev/memory_mine.py`（只读脚本，标准库；不含第三方依赖）。")
    out.append(f"> 基准：生成时 HEAD `{ctx['head']}`（VERSION {ctx['version']}，"
               f"HEAD 提交日 {ctx['date']}）。")
    out.append("> 输入：`/root/Quelmara/.dsh-project-memory`（第一层）与 "
               "`/root/Quelmara/Quelmara/.dsh-project-memory`（第二层）。")
    out.append("> 判定只有三种：**已解决**（有 commit/报告/测试的可复跑证据）、"
               "**仍缺**（最新文档/源码仍登记未做）、**无法判定**（证据不足或环境不可复现）。")
    out.append("> 纪律：不把“文档说支持”当证据；每条“已解决”都由脚本校验 commit 与文件/测试，"
               "校验不过会自动降级为“无法判定”。")
    out.append("")
    out.append("## 0. 输入与解析量")
    out.append("")
    out.append("### 0.1 两层记忆")
    out.append("")
    out.append("| 层 | 路径 | 桶文件 | 条目（去重） | doc 条目 | symbol 条目 | 文档路径 | 归一化路径 |")
    out.append("|---|---|---:|---:|---:|---:|---:|---:|")
    out.append(f"| L1 | `{L1['root']}` | {s1['buckets']} | {s1['entries']} | "
               f"{s1['docs']} | {s1['symbols']} | {s1['doc_paths']} | {s1['norm_paths']} |")
    out.append(f"| L2 | `{L2['root']}` | {s2['buckets']} | {s2['entries']} | "
               f"{s2['docs']} | {s2['symbols']} | {s2['doc_paths']} | {s2['norm_paths']} |")
    out.append("")
    out.append("注意：L1 的 `wt-*` 前缀是工作树隔离，不是不同内容；归一化后同一份文档只算一次。")
    out.append("")
    out.append("### 0.2 状态词抽取（全量 doc 条目）")
    out.append("")
    out.append("| 层 | 桶 | 条目 | doc 条目 | 含未完成标记的 doc 条目 | 归一化文档路径 |")
    out.append("|---|---:|---:|---:|---:|---:|")
    out.append(f"| L1 | {s1['buckets']} | {s1['entries']} | {s1['docs']} | {s1['missing_docs']} | {s1['missing_norm_paths']} |")
    out.append(f"| L2 | {s2['buckets']} | {s2['entries']} | {s2['docs']} | {s2['missing_docs']} | {s2['missing_norm_paths']} |")
    out.append("")
    out.append("类别关键词命中（“未完成语境”的 doc 条目数；同一份文档在多个工作树会贡献多次，"
               "所以它只表示记忆里的热度，不是待办数）：")
    out.append("")
    out.append("| 类别 | L1 + L2 命中 | 说明 |")
    out.append("|---|---:|---|")
    for cat in CATEGORY_ORDER:
        out.append(f"| {CATEGORY_NAMES[cat]} | {hits.get(cat, 0)} | 关键词 + 未完成状态词同时命中 |")
    out.append("")
    out.append("### 0.3 任务 / 洞察 / 向量 / 注入审计")
    out.append("")
    tasks = L1["tasks"] + L2["tasks"]
    steps = [st for t in tasks for st in t.get("steps", [])]
    st_count = {}
    for st in steps:
        st_count[st.get("status", "?")] = st_count.get(st.get("status", "?"), 0) + 1
    out.append("| 项 | 值 |")
    out.append("|---|---|")
    out.append(f"| tasks.json 任务 | {len(tasks)} |")
    out.append(f"| 任务步骤 | {len(steps)}（" +
               "，".join(f"{k} {v}" for k, v in sorted(st_count.items())) + "） |")
    out.append(f"| insights.json 条目 | {len(L1['insights']) + len(L2['insights'])} |")
    out.append(f"| vectors.json | L1 `{L1['vectors'].get('model', '?')}` dim={L1['vectors'].get('dim', '?')} ids={len(L1['vectors'].get('ids', []))}；"
               f"L2 dim={L2['vectors'].get('dim', '?')} ids={len(L2['vectors'].get('ids', []))} |")
    out.append(f"| injection-audit 事件 | L1 {len(L1['audit'])}；L2 {len(L2['audit'])} |")
    injected = sum(len(r.get("injected", [])) for r in L1["audit"] + L2["audit"])
    dropped = sum(len(r.get("dropped", [])) for r in L1["audit"] + L2["audit"])
    out.append(f"| 注入 / 丢弃记账 | injected {injected}；dropped {dropped} |")
    out.append("")
    out.append("### 0.4 判定总账")
    out.append("")
    out.append("| 类别 | 已解决 | 仍缺 | 无法判定 |")
    out.append("|---|---:|---:|---:|")
    for cat in CATEGORY_ORDER:
        v = stats[cat]
        out.append(f"| {CATEGORY_NAMES[cat]} | {v['resolved']} | {v['missing']} | {v['unknown']} |")
    out.append(f"| **合计** | **{total_res}** | **{total_mis}** | **{total_unk}** |")
    out.append("")
    out.append(f"来源校验：{checked_src}/{total_src} 条来源能在两层索引/任务/洞察里点到；"
               f"证据校验：{checked_ev}/{total_ev} 条证据命中。")
    if downgraded:
        out.append("")
        out.append("本轮有证据校验失败而自动降级的条目：")
        for r in downgraded:
            out.append(f"- `{r['item']['id']}`：{r['item'].get('_downgrade', '')}")
    out.append("")

    out.append("## 1. 已解决（逐条证据）")
    out.append("")
    out.append("口径：`来源` 是记忆里登记该问题的位置；`证据` 是 v5.55/v5.56 及更早的交付物。"
               "每条都给了可复跑命令或判据脚本。")
    out.append("")
    for cat in CATEGORY_ORDER:
        items = [r for r in rows if r["judgment"] == "resolved" and r["item"]["category"] == cat]
        if not items:
            continue
        out.append(f"### 1.{CATEGORY_ORDER.index(cat) + 1} {CATEGORY_NAMES[cat]}")
        out.append("")
        for row in items:
            it = row["item"]
            out.append(f"**{it['id']} {it['title']}**")
            out.append("")
            out.append(f"- 来源：{'；'.join(source_label(s) for s in it['sources'])}")
            out.append(f"- 记忆登记：{it['summary']}")
            out.append("- 判定：**已解决**")
            out.append(f"- 证据：{'；'.join(evidence_label(e) for e in it['evidence'])}")
            if it.get("cmd"):
                out.append(f"- 复核：`{it['cmd']}`")
            if it.get("note"):
                out.append(f"- 边界：{it['note']}")
            out.append("")
    out.append("")

    out.append("## 2. 仍缺（按类别）")
    out.append("")
    out.append("口径：来自记忆/最新文档的登记，且没有找到可复跑的交付证据。"
               "“入口”是建议动手的位置；规模 S ≤ 半天、M 1–2 天、L > 2 天。")
    out.append("")
    for cat in CATEGORY_ORDER:
        items = [r for r in rows if r["judgment"] == "missing" and r["item"]["category"] == cat]
        if not items:
            continue
        out.append(f"### 2.{CATEGORY_ORDER.index(cat) + 1} {CATEGORY_NAMES[cat]}")
        out.append("")
        out.append("| ID | 判定 | 仍缺什么 | 来源（记忆） | 登记 / 现状（证据） | 入口 | 规模 |")
        out.append("|---|---|---|---|---|---|---|")
        for row in items:
            it = row["item"]
            src = "<br>".join(source_label(s) for s in it["sources"])
            out.append(f"| {it['id']} | 仍缺 | **{md_cell(it['title'], 80)}**：{md_cell(it['summary'], 260)} | {src} | "
                       f"{md_cell('；'.join(evidence_label(e) for e in it['evidence']), 260)} | "
                       f"{md_cell(it['entry'], 120)} | {it['effort']} |")
        out.append("")

    out.append("## 3. 仍缺 top-15（供 Lead 决策）")
    out.append("")
    out.append("排序口径：先看“错的后果”（静默错值 > 产品后端缺块 > 已知能力红 > 性能 > 稳定性），"
               "再看是否卡住其它工作；S/M/L 是纯工程量估计。")
    out.append("")
    out.append("| # | ID | 项目 | 为什么现在做 | 入口 | 规模 |")
    out.append("|---:|---|---|---|---|---|")
    by_id = {r["item"]["id"]: r["item"] for r in rows}
    for idx, (mid, title, why, effort) in enumerate(TOP15, 1):
        it = by_id.get(mid, {})
        out.append(f"| {idx} | {mid} | {md_cell(title, 70)} | {md_cell(why, 260)} | "
                   f"{md_cell(it.get('entry', '（见 §2）'), 120)} | {effort} |")
    out.append("")

    out.append("## 4. 无法判定（单独列表）")
    out.append("")
    out.append("这些条目不能写“已解决”，也不能直接排期：要么证据互相矛盾，要么环境不可复现。"
               "每条给出“唯一能定案的方法”。")
    out.append("")
    out.append("| ID | 判定 | 条目 | 来源 | 为什么无法判定 | 定案所需证据 |")
    out.append("|---|---|---|---|---|---|")
    for row in rows:
        if row["judgment"] != "unknown":
            continue
        it = row["item"]
        out.append(f"| {it['id']} | 无法判定 | **{md_cell(it['title'], 70)}** | "
                   f"{'<br>'.join(source_label(s) for s in it['sources'])} | "
                   f"{md_cell(it.get('summary', ''), 220)}<br>{md_cell(it.get('why', ''), 220)} | "
                   f"{md_cell(it.get('settle', '—'), 200)} |")
    out.append("")

    out.append("## 5. 任务板交叉核对（tasks.json）")
    out.append("")
    out.append("| 任务 | 步骤状态 | 结论 / 去向 |")
    out.append("|---|---|---|")
    for t in tasks:
        sts = t.get("steps", [])
        done = sum(1 for s in sts if s.get("status") == "completed")
        pend = [s.get("content", "") for s in sts if s.get("status") in ("pending", "in_progress")]
        brief = "；".join(md_cell(x, 80) for x in pend[:3]) if pend else "全部完成"
        out.append(f"| `{t.get('id', '?')}`<br>{md_cell(t.get('title', ''), 60)} | "
                   f"completed {done}/{len(sts)}；未完成：{brief} | "
                   f"{task_verdict(t.get('id', ''))} |")
    out.append("")
    out.append("> 读法：任务板的 `completed` 表示“这一步的动作做完了”，不表示“对应缺口清零”。"
               "本文件 §2 的剩余项就是任务板之外仍需排期的部分。")
    out.append("")

    out.append("## 6. 复跑方法与边界")
    out.append("")
    out.append("```bash")
    out.append("python3 tools/dev/memory_mine.py            # 生成本文件")
    out.append("python3 tools/dev/memory_mine.py --strict   # 任一条“已解决”证据校验失败则退出码 1")
    out.append("python3 tools/dev/check_docs.py             # 文档门禁（本文件不写 PASS=NNN 类计数）")
    out.append("```")
    out.append("")
    out.append("边界：")
    out.append("")
    out.append("1. 本脚本只读记忆目录与仓库；唯一写入是 `MEMORY-BACKLOG.md`，不碰编译器/std/tests/VERSION。")
    out.append("2. shard 里的 doc 条目是**分块摘要**，不是原文全文；因此“记忆登记”只用于定位，"
               "最终判定以仓库里的最新报告/源码为准。")
    out.append("3. 记忆索引停在 v5.55 之前（L1 最晚文档 v5.2，L2 最晚 v5.54），"
               "所以 v5.55/v5.56 的交付物只能作为**证据**，不能作为来源；来源仍取记忆里的登记。")
    out.append("4. “已解决”依赖 commit 在当前仓库历史可达（`git log --all`）；若仓库被裁剪或 "
               "shallow clone，脚本会把条目降级为“无法判定”。")
    out.append("5. 本文件只引用已登记/报告中的判据计数，不新造门禁计数；"
               "具体数字以 `FINAL-GATE.md` 与 `docs/06-status.md` 为准。")
    out.append("6. 工作树基线：任务下达时为 `3825ac8`；该提交的 `FINAL-GATE.md` 仍含 `PASS` 计数，"
               "`check_docs` 会判红。master 的 `40ae410` 是同一份报告的 docs-only 修正，"
               "本工作树已快进到它，再新增本文件与脚本；除这 1 个文档提交外没有其它基线变化。")
    out.append("")

    out.append("## 附录 A：记忆抽取样本（归一化来源，至多 20 条）")
    out.append("")
    out.append("| 来源（归一化路径:行） | 标题 | 摘要片段 | 命中状态词 |")
    out.append("|---|---|---|---|")
    for p, line, title, summary, hit in samples:
        out.append(f"| `{p}:{line}` | {md_cell(title, 60)} | {md_cell(summary, 160)} | {md_cell(hit, 40)} |")
    out.append("")

    out.append("## 附录 B：关键词与判定规则")
    out.append("")
    out.append("- 未完成状态词：`未做/未实现/仍未/仍缺/仍潜伏/待做/待修/待查/未接/未覆盖/"
               "未验证/未实测/未跑/没做/没有证据/无法/缺口/遗留/残余/不支持/暂不/风险/没启用`。")
    out.append("- 类别关键词：" + "；".join(
        f"{CATEGORY_NAMES[c]}：{'/'.join(CATEGORY_KEYWORDS[c])}" for c in CATEGORY_ORDER) + "。")
    out.append("- 已解决硬条件：来源全部可达 + 至少 1 个 commit + 至少 1 个文件/测试 + 全部证据命中；"
               "任何一条不满足即自动降级为“无法判定”。")
    out.append("- 仍缺硬条件：来源可达 + 登记锚点（最新文档/源码）命中；"
               "锚点消失则降级，要求人工复核“是不是已经修了但没更新本账本”。")
    out.append("")
    out.append("---")
    out.append("")
    out.append(f"本文件由脚本生成：L1 {s1['buckets']} 个桶 / {s1['entries']} 条去重条目，"
               f"L2 {s2['buckets']} 个桶 / {s2['entries']} 条；"
               f"未完成状态词命中 {s1['missing_docs'] + s2['missing_docs']} 条 doc 条目；"
               f"账本共 {len(rows)} 条（已解决 {total_res} / 仍缺 {total_mis} / 无法判定 {total_unk}）。")
    return "\n".join(out) + "\n"


def task_verdict(tid):
    if tid == TSK_BUILD:
        return ("构建闭环已成形（gate_all + bench + bootstrap）；四个 pending 步骤中，"
                "文档流程已交付，但“展开器 / vec 访问 / 递归开销”仍是编译器缺口"
                "——转 M19 / M44 / M20。")
    if tid == TSK_BASE:
        return "已完成；它交付的是“能测”的基线，不是“已经追平 C”。"
    if tid == TSK_MEM2:
        return "解析/补齐动作已完成；任务完成不等于缺口清零，剩余项见 §2。"
    if tid == TSK_TRACKS:
        return ("S1/S2+/A64 块 3·4/gfx 已交付；Lead 合并门禁已由 FINAL-GATE/CI 报告收口，"
                "但 A64 块 7–10、候选 B/C、gfx 细节仍在 §2。")
    return "—"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layer1", default=str(DEFAULT_L1))
    ap.add_argument("--layer2", default=str(DEFAULT_L2))
    ap.add_argument("--out", default=str(ROOT / "MEMORY-BACKLOG.md"))
    ap.add_argument("--strict", action="store_true",
                    help="任一条“已解决”证据校验失败则退出码 1")
    args = ap.parse_args()

    l1 = load_layer(Path(args.layer1))
    l2 = load_layer(Path(args.layer2))
    sources = set(l1["sources"]) | set(l2["sources"])
    insights = l1["insights"] + l2["insights"]
    tasks = l1["tasks"] + l2["tasks"]
    hashes = load_hashes()
    checker = Checker(ROOT, sources, insights, tasks, hashes)
    rows = verify_ledger(RESOLVED + MISSING + UNKNOWN, checker)
    ctx = {
        "L1": l1, "L2": l2, "rows": rows,
        "head": git_value(["rev-parse", "--short", "HEAD"], "unknown"),
        "version": read_text(ROOT / "VERSION").strip() or "unknown",
        "date": git_value(["log", "-1", "--format=%cs"], "unknown"),
    }
    text = build_report(ctx)
    Path(args.out).write_text(text, encoding="utf-8")

    stats = category_stats(rows)
    total_res = sum(v["resolved"] for v in stats.values())
    total_mis = sum(v["missing"] for v in stats.values())
    total_unk = sum(v["unknown"] for v in stats.values())
    failed = [r for r in rows if r["item"].get("_downgrade")]
    print("== memory_mine ==")
    print(f"L1：{l1['buckets']} 桶 / {len(l1['entries'])} 条去重条目 / "
          f"{len(l1['doc_entries'])} 条 doc / {len(l1['sources'])} 个索引路径")
    print(f"L2：{l2['buckets']} 桶 / {len(l2['entries'])} 条去重条目 / "
          f"{len(l2['doc_entries'])} 条 doc / {len(l2['sources'])} 个索引路径")
    print(f"任务 {len(tasks)} 个 / 步骤 {sum(len(t.get('steps', [])) for t in tasks)} 个；"
          f"洞察 {len(insights)} 条；审计事件 {len(l1['audit']) + len(l2['audit'])} 条")
    print(f"账本：已解决 {total_res} / 仍缺 {total_mis} / 无法判定 {total_unk}；"
          f"证据降级 {len(failed)} 条")
    print(f"写入：{args.out}（{len(text)} 字符）")
    if failed:
        for r in failed:
            print(f"  [降级] {r['item']['id']}：{r['item'].get('_downgrade', '')}")
        if args.strict:
            return 1
    if any(l["bad_buckets"] for l in (l1, l2)):
        print("  [警告] 有桶解析失败："
              + "; ".join(f"{l['root']}: {l['bad_buckets']}" for l in (l1, l2) if l["bad_buckets"]))
        if args.strict:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
