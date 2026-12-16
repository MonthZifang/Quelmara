#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档门禁：堵住"代码已改、文档还在说旧话"这一类漂移。

背景（两次真实事故）：
1. 2026-10-21：文档比代码落后 2–3 个版本（`import` 早已实装却写"只做语法保留"，
   `vec[Struct]` 早已可用却写"元素仅标量"）。
2. 2026-10-22：同一指标在四份文档里分别是 96 / 113 / 116 / 124，而旧门禁只查短语
   不查数字，全部放行；`docs/STATUS.md` 整篇停在 v1.10。

因此本脚本做九件事：
1. **过期断言黑名单**：已被证伪的说法不得出现（`docs/00-convention.md` 与
   `versions/archive/` 允许引用作反例/历史）。
2. **索引完整性**：`docs/` 下每份 `.md` 都必须在 `docs/README.md` 里被列出；
   且索引里的相对 Markdown 链接必须指向真实文件（v5.5 新增，防死链）。
3. **版本目录完整性**：`docs/versions/v*/` 必须含 `CHANGELOG.md`。
4. **数字单一来源**：实测数字只允许出现在 `docs/06-status.md` 与 `versions/`。
5. **标题存在**：每份文档以 `# ` 开头（避免空文件/半成品）。
6. **版本号同源**：`qlm_cli.py` 的 `VERSION` 必须与最新 `docs/versions/vX.Y/` 一致
   （2026-10-22 事故：VERSION 停在 1.19.0，仓库已到 v1.22，门禁全绿）。
7. **03-stdlib 与源码一致**（v3.76）：调用 `gen_stdlib_doc.py --check --require-doc`。
8. **06-status 机器生成区块与结果 JSON 一致**（v4.313）：调用
   `gen_status_doc.py --check`；**不跑测试**，只防手改/单边改动。
9. **门禁自测**（v5.5）：`--self-test` 伪造四类回归（过期断言/缺标题/漏索引/
   索引死链），每条都必须被抓到；干净样本必须通过。

用法：
    python tools/dev/check_docs.py
    python tools/dev/check_docs.py --verbose
    python tools/dev/check_docs.py --self-test
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = os.path.join(ROOT, "docs")

# 允许引用过期说法 / 实测数字的文件（相对路径前缀）
ALLOW_STALE = {"docs/00-convention.md"}
ALLOW_NUM = {"docs/00-convention.md", "docs/06-status.md"}
NUM_EXEMPT_PREFIX = ("docs/versions/",)
# 含这些词的句子是在说"目标/计划"，不是实测
PLAN_WORDS = ("目标", "规划", "计划", "路线", "预期")

# 已被证伪的断言：(子串, 正确说法, 证据)
STALE = [
    ("import 目前只做语法保留",
     "import 已在 v1.3 实装（扁平合并）",
     "tools/stage0/qlm.py::load_program"),
    ("元素仅标量",
     "vec 元素支持标量 / struct / enum / vec",
     "tests/t37_vecagg.qma、tests/t57_vecnest.qma"),
    ("元素限标量",
     "vec 元素支持标量 / struct / enum / vec",
     "tests/t37_vecagg.qma"),
    ("vec[Struct] 暂不支持",
     "vec[Struct] 已支持",
     "tests/t37_vecagg.qma"),
    ("vec[vec[T]] 暂不支持",
     "vec[vec[T]] 已支持（v1.12，句柄语义）",
     "tests/t57_vecnest.qma"),
    ("vec[vec[T]] 仍不支持",
     "vec[vec[T]] 已支持（v1.12，句柄语义）",
     "tests/t57_vecnest.qma"),
    ("没有长度前缀",
     "str 已是长度前缀 ABI（v1.5.1）",
     "tools/stage0/qlm_native.py:665"),
    ("动态分发未实现",
     "interface 动态分发 v1.9 已落地",
     "tests/t54_iface_dyn.qma"),
    ("IOCP/AFD）尚未接入",
     "IOCP reactor v1.4 已落地",
     "std/net/core.qma"),
]

# 数字单一来源：这些形态只允许出现在 06-status.md 与 versions/
NUM_PATTERNS = [
    re.compile(r"回归[^\n]{0,8}?\d+\s*项"),
    re.compile(r"\d+\s*项全绿"),
    re.compile(r"PASS=\d+"),
    re.compile(r"自举\s*\d+\s*/\s*\d+"),
]


def git_files():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT,
                             capture_output=True, check=True).stdout
        files = [p.decode("utf-8") for p in out.split(b"\x00") if p]
    except (OSError, subprocess.CalledProcessError):
        files = []
    # 未入库的新文档也要检查
    for base, _dirs, names in os.walk(DOCS):
        for n in names:
            if n.endswith(".md"):
                rel = os.path.relpath(os.path.join(base, n), ROOT).replace(os.sep, "/")
                if rel not in files:
                    files.append(rel)
    # `.workbuddy/` 是 agent 的工作区数据（记忆 / 会话日志），不是项目文档：
    # 00-convention 规定文档只放 `docs/`，而记忆文件里必然出现实测数字
    # （那正是它存在的意义）。纳入扫描只会逼着记忆"不敢记数字"。
    return sorted(p for p in set(files) if not p.startswith(".workbuddy/"))


def read(rel):
    try:
        with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
            return f.read()
    except (UnicodeDecodeError, OSError):
        return ""


def is_archive(rel):
    return rel.startswith("docs/versions/archive/")


# ---------------------------------------------------------------------------
# 判据函数（v5.5 起抽出来，供 --self-test 用）
# ---------------------------------------------------------------------------

def scan_stale_and_title(rel, text):
    """单份文档：一级标题 + 过期断言。返回 bad 元组列表。"""
    bad = []
    if not text.lstrip().startswith("# "):
        bad.append((rel, 0, "缺少一级标题",
                    "每份文档以 `# 标题` 开头", "—"))
    if rel in ALLOW_STALE or rel.startswith("docs/versions/"):
        return bad
    for phrase, fixed, evidence in STALE:
        if phrase in text:
            line = text[:text.index(phrase)].count("\n") + 1
            bad.append((rel, line, phrase, fixed, evidence))
    return bad


def check_index_entries(files, index):
    """索引完整性：docs/ 下每份 .md 都必须被 docs/README.md 提到。"""
    bad = []
    if not index:
        return [("docs/README.md", 0, "索引缺失",
                 "docs/README.md 必须存在", "—")]
    for rel in files:
        if not rel.startswith("docs/") or rel.startswith("docs/versions/"):
            continue
        if os.path.basename(rel) not in index:
            bad.append((rel, 0, "未出现在 docs/README.md 索引",
                        "每份文档都要在索引里列出", "—"))
    return bad


LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def check_index_links(index, exists):
    """索引里的相对 Markdown 链接必须指向真实文件（v5.5 新增）。

    旧的索引检查只保证"文档在索引里出现过"，不保证"索引里的链接能打开"：
    删掉/改名一份文档时，README 里的死链不会被任何门禁拦住。死链的读者体验
    和缺文档一样，都是"按图索骥找不到"。`exists(rel)` 注入以便自测。
    """
    bad = []
    for m in LINK.finditer(index):
        target = m.group(1).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = target.split("#", 1)[0].strip()
        if not target.endswith(".md"):
            continue
        rel = os.path.normpath(os.path.join("docs", target)).replace(os.sep, "/")
        if not exists(rel):
            bad.append((rel, 0, f"索引里的链接指向不存在的文件（{target}）",
                        "修链接或删掉该索引项", "docs/README.md"))
    return bad


def self_test():
    """门禁自己也要被门禁：伪造四类回归，都必须被抓到。"""
    print("=== check_docs 自测（伪造回归）===")
    ok = bad = 0

    def expect(tag, found, needle):
        nonlocal ok, bad
        if found and any(needle in x[2] for x in found):
            ok += 1
            print(f"  [PASS] {tag}：抓到且点名 {needle}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：没抓到（伪造回归漏过）：{found}")

    # A) 过期断言
    expect("过期断言", scan_stale_and_title(
        "docs/x.md", "# X\nimport 目前只做语法保留\n"), "import 目前只做语法保留")

    # B) 缺一级标题
    expect("缺一级标题", scan_stale_and_title("docs/x.md", "没有标题\n"),
           "缺少一级标题")

    # C) 文档没进索引
    expect("文档未进索引", check_index_entries(["docs/x.md"], "# 索引\n"),
           "未出现在 docs/README.md 索引")

    # D) 索引死链（v5.5 新增的判据）
    expect("索引死链", check_index_links(
        "# 索引\n[x](missing.md)\n", lambda rel: False),
        "指向不存在的文件")

    # E) 干净样本必须全过（防自测本身把正常文档判红）
    clean_bad = (scan_stale_and_title("docs/x.md", "# X\n正常内容\n")
                 + check_index_entries(["docs/x.md"], "# 索引\n[x](x.md)\n")
                 + check_index_links("# 索引\n[x](x.md)\n", lambda rel: True))
    if clean_bad:
        bad += 1
        print(f"  [FAIL] 干净样本被误判：{clean_bad}")
    else:
        ok += 1
        print("  [PASS] 干净样本 PASS")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造四类回归，验证门禁真的会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    files = [f for f in git_files() if f.endswith(".md")]
    print(f"检查 {len(files)} 个 Markdown 文件 …")
    bad = []

    # 0) 根目录只允许四份导航/发布文档（v5.61.3）：报告一律进 docs/reports/
    ROOT_DOC_ALLOW = {"README.md", "RELEASE.md", "FINAL-GATE.md", "MEMORY-BACKLOG.md"}
    for rel in files:
        if "/" not in rel and rel not in ROOT_DOC_ALLOW:
            bad.append((rel, 0, "根目录不允许散落报告/文档",
                        "移到 docs/ 或 docs/reports/ 并登记 docs/README.md",
                        "docs/00-convention.md 文档位置"))

    # 1) 过期断言 + 5) 标题
    for rel in files:
        text = read(rel)
        if args.verbose:
            print(f"  [scan] {rel}")
        bad += scan_stale_and_title(rel, text)

    # 2) 索引完整性 + 索引死链
    index = read("docs/README.md")
    bad += check_index_entries(files, index)
    if index:
        bad += check_index_links(
            index, lambda rel: os.path.isfile(os.path.join(ROOT, rel)))

    # 3) 版本目录完整性
    vdir = os.path.join(DOCS, "versions")
    if os.path.isdir(vdir):
        for name in sorted(os.listdir(vdir)):
            p = os.path.join(vdir, name)
            if not os.path.isdir(p) or not re.match(r"v\d+\.\d+", name):
                continue
            rel = f"docs/versions/{name}/CHANGELOG.md"
            if not os.path.isfile(os.path.join(ROOT, rel)):
                bad.append((rel, 0, "版本目录缺少 CHANGELOG.md",
                            "每个 vX.Y 目录必须有 CHANGELOG.md", "—"))

    # 6) 版本号同源（VERSION ↔ 最新版本目录）
    cli = read("tools/stage0/qlm_cli.py")
    m = re.search(r'^VERSION\s*=\s*"(\d+)\.(\d+)', cli, re.M)
    vers = []
    if os.path.isdir(vdir):
        for name in os.listdir(vdir):
            mm = re.match(r"v(\d+)\.(\d+)", name)
            if mm and os.path.isdir(os.path.join(vdir, name)):
                vers.append((int(mm.group(1)), int(mm.group(2)), name))
    if m and vers:
        cur = (int(m.group(1)), int(m.group(2)))
        latest = max(vers)
        if cur != latest[:2]:
            bad.append(("tools/stage0/qlm_cli.py", 0,
                        f'VERSION = "{m.group(1)}.{m.group(2)}"',
                        f"与最新版本目录 {latest[2]} 对齐（版本号同源）",
                        "docs/00-convention.md §5.1"))

    # 7) `docs/03-stdlib.md` 与 `std/` 源码一致（v3.76）
    #
    # **这个检查以前只存在于 CI**：`gen_stdlib_doc.py --check` 是 CI 的独立
    # 步骤，本地 `check_docs.py` 完全不管。于是"改了 std 的 doc comment
    # 但没重新生成 03-stdlib.md"这种错误，本地全绿、推到 CI 才红。
    #
    # v3.76 实测：改了 `std/ws.qma` / `std/net/core.qma` 的 doc comment，
    # 本地四项门禁全过，CI 33 秒就红了。**门禁必须能在本地复现**，
    # 否则它只是"CI 的意外"而不是"开发者的约束"。
    gen = os.path.join(ROOT, "tools", "dev", "gen_stdlib_doc.py")
    if os.path.isfile(gen):
        import subprocess
        r = subprocess.run([sys.executable, gen, "--check", "--require-doc"],
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            tail = (r.stdout + r.stderr).strip().splitlines()
            bad.append(("docs/03-stdlib.md", 0,
                        tail[-1] if tail else "与 std/ 源码不一致",
                        "运行 python tools/dev/gen_stdlib_doc.py 重新生成",
                        "docs/03-stdlib.md"))

    # 8) `docs/06-status.md` 的机器生成区块 ↔ `docs/status-results.json`（v4.313）
    #
    # 与 7) 同一条纪律：`gen_stdlib_doc --check` 与 `check_status_doc` 都必须在
    # 本地可复现，不能只存在于 CI。这一步**不跑测试**（< 0.1 s），只防
    # "手改了文档表格却没改结果文件"或反过来；真正的数字漂移用
    # `check_status_doc.py --run-fast`（可单独跑/由 CI 调）。
    status_gen = os.path.join(ROOT, "tools", "dev", "gen_status_doc.py")
    if os.path.isfile(status_gen):
        r = subprocess.run([sys.executable, status_gen, "--check"],
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            tail = (r.stdout + r.stderr).strip().splitlines()
            bad.append(("docs/06-status.md", 0,
                        tail[-1] if tail else "机器生成区块与结果 JSON 不一致",
                        "运行 python tools/dev/gen_status_doc.py 重新生成",
                        "docs/status-results.json"))

    # 4) 数字单一来源
    for rel in files:
        if rel in ALLOW_NUM or rel.startswith(NUM_EXEMPT_PREFIX):
            continue
        text = read(rel)
        for pat in NUM_PATTERNS:
            for m in pat.finditer(text):
                line_no = text[:m.start()].count("\n") + 1
                line = text.splitlines()[line_no - 1]
                if any(w in line for w in PLAN_WORDS):
                    continue          # "目标是 9/9" 这类不是实测
                bad.append((rel, line_no, m.group(0).strip(),
                            "实测数字只写在 docs/06-status.md 与 versions/ 下",
                            "docs/06-status.md"))
                break

    print("-" * 56)
    if bad:
        for rel, line, phrase, fixed, evidence in bad:
            loc = f"{rel}:{line}" if line else rel
            print(f"FAIL {loc}\n     命中：{phrase}\n     应为：{fixed}\n     证据：{evidence}")
        print(f"\nFAIL：{len(bad)} 处文档问题")
        return 1

    print("PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源")
    return 0


if __name__ == "__main__":
    sys.exit(main())
