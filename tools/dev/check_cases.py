#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""夹具注册门禁：`tests/selfhost/*.qma` 与根 `tests/*.qma` 必须真的进差分门禁。

## 为什么要这个（v4.256 新增，check_cases v2 修差分口径）

v4.254 与 v4.255 连着两版，根因是**同一个**形状：

* v4.254：`s51_fs.qma` 从 v4.233 就存在，却**从没写进** `tests/qlmc_test.py`
  的 `CASES` —— 于是既不在 PE 对拍里，也不在 ELF 差分里（`elf_diff.py`
  的用例表是从 `CASES` 抓的），三个缺陷全门禁零覆盖活过一整版。
* v4.255：`s57_parfor.qma` 只在 `run_native_tests.sh` 里跑，而那个脚本用的是
  **stage-0 native** —— qlmc 的 PE 产物从来没经过它。`RT_NCORES` 在 PE 上
  没生成、`_emit_spawn_call` 破坏 Win64 ABI、返回裸句柄，三个缺陷叠在一起
  躲过所有门禁。

两版的 CHANGELOG 都写了"值得单独加一个门禁"，但**一直没人加**。这个脚本
就是它。

## check_cases v2：第四个门禁盲区（`run_win_tests.py` 不是差分档）

v4.256 的初版把 `tests/run_win_tests.py` 列进 `DIFF_GATES`。但那个文件里
根 `tests/*.qma` 的引用绝大多数走 `case_selfcheck()` / `case_selfcheck_to()`
/ `case_output()`，它们调用 `build()`（`tests/run_win_tests.py:L66`）→
`qlm_pe.transpile_win`，**只编 stage-0，从未调用 qlmc**。于是 `--strict`
打印的"差分档覆盖 109/109"里，大量只是 stage-0 自检。

同一形状的第二个盲区：`FIXTURE_DIR` 只指向 `tests/selfhost/`，根
`tests/*.qma` 的 231 个文件它根本看不到（其中 200 个不在 `CASES`）。

## 判据（check_cases v2）

对扫描范围内的每个 `.qma`：

1. **没有顶层 `fn main` 的** = 被 import 的依赖模块（`mod_*.qma` 那一类），
   不要求单独入口，只在报告里列出来。**带自检**：如果它在
   `HELPER_OK` 里登记为辅助模块、却其实有 `fn main`，直接报错 —— 否则
   这个名单会变成藏缺口的黑洞（与 `qlmc_coverage.py` 的 `PLATFORM_SPECIFIC`
   自检同一条纪律）。
2. **有 `fn main` 且登记进 `CASES` 的** = **差分档**。`tests/qlmc_test.py`
   是唯一权威：同一份源码 stage-0 与 qlmc 各编一次、逐字节比 stdout + rc +
   归一化 stderr。`tests/elf_diff.py` 的用例表从 `CASES` 派生，不另立清单。
3. **有 `fn main` 且被别的门禁引用、但不在 `CASES` 的** = **已引用但未差分**。
   按引用它的轨道再分：
   * `仅 stage-0`：`run_win_tests.py` 的 `case_selfcheck` / `case_selfcheck_to`
     / `case_output` / 直接 `build()`，以及 `run_native_tests.sh` / `run_tests.sh`。
     **这一档对 qlmc 是盲区**（v4.255 的形状），`--strict` 判红。
   * `仅 qlmc`：只被 qlmc 编译/运行、没有 stage-0 基准。
   * `两侧引用未对拍`：stage-0 与 qlmc 都碰过它，但没有逐字节对拍。
   * `仅其它脚本`：不在正式门禁里，只有临时测试脚本引用。
4. **完全没人引用的** = FAIL（默认口径就判红）。

## 门禁文件的分档（check_cases v2）

| 档 | 文件 | 含义 |
|---|---|---|
| 差分 | `tests/qlmc_test.py` | stage-0 vs qlmc，PE 侧逐字节；唯一权威用例表 |
| 差分（派生） | `tests/elf_diff.py` | ELF 侧对拍，用例表从 `CASES` 抓（不独立计数） |
| stage-0 引用 | `tests/run_win_tests.py` | 只有 `case_selfcheck*` / `case_output` / `build()` 这几类实参算引用；`case_qlmc_*` 算 qlmc 轨 |
| stage-0 引用 | `tests/run_native_tests.sh` | **stage-0 native**，与 qlmc 无关 |
| stage-0 引用 | `tests/run_tests.sh` | stage-0 解释器/编译器回归 |
| 其它 | 其余 `tests/*.py` / `tests/*.sh` | 不顶差分档，只让夹具不至于完全没人跑 |

`run_win_tests.py` 的引用按**函数体**判轨：函数里出现 `build(` / `transpile_*`
= stage-0；出现 `qlmc.exe` / `_build_with_qlmc` = qlmc。注释与 docstring 不算
引用（AST 遍历，注释本来就不在 AST 里）。

## 用法

```bash
python3 tools/dev/check_cases.py             # 报告 + 零引用判红（默认口径）
python3 tools/dev/check_cases.py --strict    # 已引用但未差分也判红（棘轮）
python3 tools/dev/check_cases.py --strict --max-gap 176  # CI：只拦新增缺口
python3 tools/dev/check_cases.py --report    # 只报不红（人工/日志）
python3 tools/dev/check_cases.py -v          # 逐夹具列出被谁引用
python3 tools/dev/check_cases.py --scope selfhost|root  # 收窄扫描范围
python3 tools/dev/check_cases.py --self-test # 伪造十余种注册状态，验证判定逻辑
```

退出码：0 = 通过 / `--report` 完成；1 = 有失败项；2 = 工具自身无法开工。

## 与 `docs/BACKLOG.md §4.1` 的口径

根 `tests/*.qma` 的分布按该节定义报：已注册（`CASES`）/ 已有夹具未注册 /
无夹具 / 需平台。"需平台"沿用 `tools/dev/backlog_gen.py` 的 `PLATFORM`
模式（网络/线程/`@ffi`/文件/时钟/`syscall`），是**未注册项的子集**，不改变
总数 231。两边口径若漂移，`--self-test` 的平台模式断言会先红。
"""
import argparse
import ast
import os
import re
import sys
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TESTS_DIR = os.path.join(ROOT, "tests")
SELFHOST_DIR = os.path.join(TESTS_DIR, "selfhost")

WIN_GATE = "tests/run_win_tests.py"
QLMC_GATE = "tests/qlmc_test.py"
ELF_GATE = "tests/elf_diff.py"

# 差分档：真的把 stage-0 与 qlmc 放在一起比的文件。
# check_cases v2：**不再包含 run_win_tests.py** —— 它的 case_selfcheck 只编 stage-0。
# elf_diff.py 的用例表从 qlmc_test.py 的 CASES 派生，所以 CASES 是唯一权威。
DIFF_GATES = [QLMC_GATE, ELF_GATE]
DERIVED_DIFF_GATES = {ELF_GATE: QLMC_GATE}
# stage-0 档：只测 stage-0 的门禁。被它们"覆盖"的夹具对 qlmc 是盲区。
STAGE0_SCRIPTS = ["tests/run_native_tests.sh", "tests/run_tests.sh"]

# 允许"没有 fn main"的模块名单。**带自检**：登记在这里的文件如果其实有
# `fn main`，直接判失败 —— 否则这个名单会变成藏缺口的黑洞。
# 目前为空：没有 fn main 的文件由判据自动识别，不需要白名单。
# 只有"有 fn main 但确实不该单独跑"的夹具才需要登记，且要在注释里写清理由。
HELPER_OK = set()

FN_MAIN_RE = re.compile(r"^fn\s+main\s*\(", re.M)
QMA_RE = re.compile(r"(?<![\w./-])((?:tests|examples)/[A-Za-z0-9_./-]+\.qma)")

# stage-0 函数：实参里的夹具算 stage-0 引用（只编 stage-0，从不调 qlmc）。
STAGE0_FUNCS = {
    "build",
    "case_selfcheck",
    "case_selfcheck_to",
    "case_output",
    "transpile_win",
    "transpile_native",
}
QLMC_FUNCS = {"_build_with_qlmc"}

# "需平台"分类：与 `tools/dev/backlog_gen.py` 的 `PLATFORM` **保持同源**。
# 不在本文件 import backlog_gen，避免门禁依赖生成器；两边由 --self-test 的
# 模式断言与报告数字交叉核对。
PLATFORM = OrderedDict([
    ("net", (r"\b(tcp_[a-z0-9_]+|udp_[a-z0-9_]+|net_config)\b"
             r"|import\s+std\.net\b|\b(connect|listen|accept|send|recv|close_conn)\s*\(",
             "网络/socket")),
    ("thread", (r"\b(thread_start|spawn|parfor|chan|select|park|wg_)\b", "线程/通道")),
    ("ffi", (r"@ffi\b|\bextern\b", "@ffi/extern")),
    ("file", (r"\b(read_text|write_text|file_exists|file_size|fs_mkdir|fs_remove)\b"
              r"|import\s+std\.fs\b", "文件 I/O")),
    ("time", (r"\b(now_ns|wall_ms|sleep_ms|timerfd|timer_[a-z]+)\b", "时钟/定时器")),
    ("syscall", (r"\bsyscall\s*\(", "syscall")),
])

TIER_LABEL = OrderedDict([
    ("diff", "差分"),
    ("both", "两侧引用未对拍"),
    ("stage0", "仅 stage-0"),
    ("qlmc", "仅 qlmc"),
    ("other", "仅其它引用"),
    ("none", "零引用"),
    ("helper", "依赖模块"),
])


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _norm(path):
    return path.replace("\\", "/").strip()


def _code_only(text):
    """去掉 // 行注释，避免把注释里的 `thread_start` 当成平台依赖。

    与 `tools/dev/backlog_gen.py` 的 `code_only()` 同口径（只去行注释，
    不动字符串），这样两边的"需平台"计数一致。
    """
    return "\n".join(re.sub(r"//.*", "", ln) for ln in text.splitlines())


# --------------------------------------------------------------------------
# 解析：CASES（唯一差分权威）
# --------------------------------------------------------------------------
def parse_cases_entries(text):
    """从 `CASES = [...]` 里取 (路径, 元组长度)。

    **元组长度是判据**（check_cases v2）：
      * 2 元组 `(名字, 路径)` = stage-0 vs qlmc 逐字节差分；
      * 3 元组 `(名字, 路径, qlmc 期望 stdout)` = **qlmc-only**（stage-0
        结构上跑不了，或跑出来的不是同一语义）。把它们记成差分就是
        v4.256 同类的"门禁以为在验 X"。
    """
    tree = ast.parse(text)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "CASES" for t in node.targets):
            continue
        value = ast.literal_eval(node.value)
        raw_items = list(node.value.elts) if isinstance(node.value, ast.List) else []
        out = []
        for index, item in enumerate(value):
            path = None
            arity = 0
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                path = item[1]
                arity = len(item)
            elif isinstance(item, str):
                path = item
                arity = 1
            if isinstance(path, str) and path.endswith(".qma"):
                lineno = getattr(raw_items[index], "lineno", 0) if index < len(raw_items) else 0
                out.append({"path": _norm(path), "arity": arity, "lineno": lineno})
        return out
    raise ValueError("找不到 `CASES = [...]`（tests/qlmc_test.py 的用例表）")


def parse_cases_text(text):
    """兼容包装：所有 CASES 路径（含 qlmc-only 三元组）。"""
    return [entry["path"] for entry in parse_cases_entries(text)]


# --------------------------------------------------------------------------
# 解析：run_win_tests.py（stage-0 自检 vs qlmc 轨）
# --------------------------------------------------------------------------
def _docstring_ids(tree):
    """模块/函数/类第一条字符串表达式是 docstring，不算引用。"""
    ids = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        first = body[0]
        if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)):
            ids.add(id(first.value))
    return ids


def _call_name(call):
    if isinstance(call, ast.Call):
        if isinstance(call.func, ast.Name):
            return call.func.id
        if isinstance(call.func, ast.Attribute):
            return call.func.attr
    return None


def _const_join(node):
    """`os.path.join(ROOT, "tests", "x.qma")` → `tests/x.qma`；否则 None。"""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "join"):
        return None
    parts = []
    for arg in node.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            parts.append(arg.value)
        elif isinstance(arg, ast.Name) and arg.id == "ROOT":
            continue
        else:
            return None
    return _norm("/".join(parts))


def _fixture_like(path):
    path = _norm(path)
    return path.endswith(".qma") and (
        path.startswith("tests/") or path.startswith("examples/"))


def _path_from_arg(node):
    """实参 → 夹具相对路径（字符串字面量或 os.path.join 常量链）。"""
    path = None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        path = _norm(node.value)
    else:
        path = _const_join(node)
    if path and path.endswith(".qma"):
        return path
    return None


def _call_tier(call):
    name = _call_name(call)
    if name in STAGE0_FUNCS:
        return "stage0"
    if name in QLMC_FUNCS:
        return "qlmc"
    return None


def _func_sides(fn):
    """函数体用到的编译器轨道：stage-0 / qlmc。只看 AST，注释不参与。"""
    sides = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            tier = _call_tier(node)
            if tier:
                sides.add(tier)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if "qlmc.exe" in node.value:
                sides.add("qlmc")
        elif isinstance(node, ast.Name) and node.id == "QLMC":
            sides.add("qlmc")
    return sides


def _add_ref(refs, rel, tier, gate, line, func, how):
    for ref in refs:
        if (ref["rel"] == rel and ref["tier"] == tier and ref["gate"] == gate
                and ref["line"] == line):
            return
    refs.append({"rel": rel, "tier": tier, "gate": gate, "line": line,
                 "func": func, "how": how})


def scan_win_tests_text(text, gate=WIN_GATE):
    """解析 `run_win_tests.py`：只有 stage-0 实参的函数调用算 stage-0 引用。

    关键判据（check_cases v2）：`case_selfcheck("x", "tests/x.qma")` 只调 `build()`，
    **不是**差分。函数体里出现 qlmc 轨（`qlmc.exe` / `_build_with_qlmc`）
    才可能算"两侧引用"。
    """
    tree = ast.parse(text)
    docs = _docstring_ids(tree)
    refs = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        sides = _func_sides(fn)
        direct = set()
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call) or id(node) in docs:
                continue
            tier = _call_tier(node)
            if not tier:
                continue
            for arg in list(node.args) + [kw.value for kw in node.keywords]:
                path = _path_from_arg(arg)
                if not path or not _fixture_like(path):
                    continue
                _add_ref(refs, path, tier, gate, arg.lineno, fn.name, "direct")
                direct.add((path, arg.lineno))
        # 列表/元组循环（`for t in ("tests/a.qma", ...): case_selfcheck(..., t)`）
        # 与 `build(os.path.join(...))` 的非直接实参：按函数轨归并。
        for node in ast.walk(fn):
            if id(node) in docs:
                continue
            found = []
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                found.append((_norm(node.value), node.lineno))
            joined = _const_join(node) if isinstance(node, ast.Call) else None
            if joined:
                found.append((joined, node.lineno))
            for path, line in found:
                if not _fixture_like(path):
                    continue
                if (path, line) in direct:
                    continue
                if sides == {"stage0"}:
                    tier = "stage0"
                elif sides == {"qlmc"}:
                    tier = "qlmc"
                elif sides == {"stage0", "qlmc"}:
                    tier = "both"
                else:
                    tier = "other"
                _add_ref(refs, path, tier, gate, line, fn.name, "fallback")
    return refs


# --------------------------------------------------------------------------
# 解析：shell 门禁 / 其它测试脚本 / qlmc_test 的 CASES 外引用
# --------------------------------------------------------------------------
def scan_shell_text(text, gate):
    """shell 门禁里的夹具引用。`#` 行与行尾注释不算。"""
    refs = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        code = re.sub(r"\s+#.*$", "", line)
        for match in QMA_RE.finditer(code):
            path = _norm(match.group(1))
            if _fixture_like(path):
                _add_ref(refs, path, "stage0", gate, lineno, "", "shell")
    return refs


def _script_sides(tree, text):
    """其它测试脚本用了哪条编译器轨道（用于把 qlmc E2E 与纯脚本引用分开）。"""
    sides = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            tier = _call_tier(node)
            if tier:
                sides.add(tier)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if "qlmc.exe" in node.value:
                sides.add("qlmc")
        elif isinstance(node, ast.Name) and node.id == "QLMC":
            sides.add("qlmc")
    if "tools/stage0" in text or "tools\\stage0" in text:
        sides.add("stage0")
    return sides


def scan_other_text(text, gate, known_stems=None):
    """其它 tests/*.py|sh 的引用：**不顶差分档**，只证明夹具不是完全没人跑。

    .py 用 AST 取字符串/`os.path.join`（docstring 不算）；.sh 走行扫描。
    如果脚本本身调了 qlmc，就记 qlmc 轨；两侧都调记 both —— 这样
    `--strict` 的失败分组能区分"纯脚本引用"和"qlmc E2E 但没对拍"。
    """
    refs = []
    if gate.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return refs
        docs = _docstring_ids(tree)
        sides = _script_sides(tree, text)
        tier = ("both" if sides == {"stage0", "qlmc"}
                else "qlmc" if sides == {"qlmc"} else "other")
        # 裸基名只认"夹具清单里的元素"（`FIXTURES = ["t151...qma"]` 或
        # `for name in ("s_tail_ret0", ...)`）；调用实参里的普通短串
        # （例如 `m.get("dbg")`）不是夹具引用。
        container_ids = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.List, ast.Tuple)):
                for element in node.elts:
                    if (isinstance(element, ast.Constant)
                            and isinstance(element.value, str)):
                        container_ids.add(id(element))
        for node in ast.walk(tree):
            if id(node) in docs:
                continue
            found = []
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                found.append((_norm(node.value), node.lineno))
            joined = _const_join(node) if isinstance(node, ast.Call) else None
            if joined:
                found.append((joined, node.lineno))
            for path, line in found:
                if _fixture_like(path):
                    _add_ref(refs, path, tier, gate, line, "", "other")
            # 只写基名的夹具列表（`FIXTURES = ["t151...qma"]`）与
            # `ROOT / "tests" / (name + ".qma")` 这类动态拼接：用已知
            # 夹具名反查。只有精确等于某个真实夹具名才算引用。
            if known_stems and isinstance(node, ast.Constant) and isinstance(node.value, str):
                base = _norm(node.value)
                is_qma = base.endswith(".qma")
                if is_qma:
                    base = base[:-4]
                if "/" in base or not (is_qma or id(node) in container_ids):
                    continue
                if base in known_stems:
                    for prefix in ("tests/", "tests/selfhost/"):
                        rel = prefix + base + ".qma"
                        if os.path.isfile(os.path.join(ROOT, rel)):
                            _add_ref(refs, rel, tier, gate, line, "", "other-basename")
    else:
        refs = scan_shell_text(text, gate)
        for ref in refs:
            ref["tier"] = "other"
    return refs


def scan_qlmc_extra_text(text, cases, gate=QLMC_GATE):
    """`qlmc_test.py` 里**不在 CASES** 的单独用例（s89 超时、s110 平台边界）。

    它们不是 CASES 的逐字节差分，但确实被引用；按"两侧引用未对拍"计，
    `--strict` 判红（不冒充差分）。
    """
    tree = ast.parse(text)
    docs = _docstring_ids(tree)
    cases = set(cases)
    src_lines = text.splitlines()
    refs = []
    for node in ast.walk(tree):
        if id(node) in docs:
            continue
        found = []
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append((_norm(node.value), node.lineno))
        joined = _const_join(node) if isinstance(node, ast.Call) else None
        if joined:
            found.append((joined, node.lineno))
        for path, line in found:
            if not _fixture_like(path) or path in cases:
                continue
            # 局部窗口里有成对的 ("stage0", ...) / ("qlmc", ...) 才是两侧都编；
            # 只有 qlmc 构建（stage-0 只是拒绝路径）记 qlmc-only。
            window = "\n".join(src_lines[max(0, line - 6):line + 60])
            paired = (('"stage0"' in window or "'stage0'" in window)
                      and ('"qlmc"' in window or "'qlmc'" in window))
            _add_ref(refs, path, "both" if paired else "qlmc",
                     gate, line, "", "extra")
    return refs


# --------------------------------------------------------------------------
# 夹具清单与平台标记
# --------------------------------------------------------------------------
def platform_cats(body):
    code = _code_only(body)
    return [label for _key, (pat, label) in PLATFORM.items()
            if re.search(pat, code)]


def list_fixtures(scope="all"):
    """返回 [(rel, scope, body, has_main)]，按相对路径排序。"""
    out = []
    if scope in ("all", "selfhost") and os.path.isdir(SELFHOST_DIR):
        for name in sorted(os.listdir(SELFHOST_DIR)):
            if not name.endswith(".qma"):
                continue
            rel = "tests/selfhost/" + name
            body = _read(os.path.join(SELFHOST_DIR, name))
            out.append((rel, "selfhost", body, bool(FN_MAIN_RE.search(body))))
    if scope in ("all", "root") and os.path.isdir(TESTS_DIR):
        for name in sorted(os.listdir(TESTS_DIR)):
            if not name.endswith(".qma"):
                continue
            rel = "tests/" + name
            body = _read(os.path.join(TESTS_DIR, name))
            out.append((rel, "root", body, bool(FN_MAIN_RE.search(body))))
    return out


# --------------------------------------------------------------------------
# 判定
# --------------------------------------------------------------------------
def _fixture_tier(rel, has_main, refs, cases):
    if rel in cases:
        return "diff"
    if not has_main:
        return "helper"
    tiers = {ref["tier"] for ref in refs.get(rel, [])}
    if "both" in tiers or ("stage0" in tiers and "qlmc" in tiers):
        return "both"
    if "stage0" in tiers:
        return "stage0"
    if "qlmc" in tiers:
        return "qlmc"
    if "other" in tiers:
        return "other"
    return "none"


def _stage0_reason(rel, refs):
    """仅 stage-0 时再分：win 自检 / shell / 两处。用于可读的失败分组。"""
    gates = {ref["gate"] for ref in refs.get(rel, []) if ref["tier"] == "stage0"}
    win = any(g == WIN_GATE for g in gates)
    shell = any(g in STAGE0_SCRIPTS for g in gates)
    if win and shell:
        return "stage0_mixed"
    if win:
        return "stage0_win"
    return "stage0_shell"


def judge(fixtures, refs, cases):
    """判定夹具注册情况。

    fixtures = [(rel, scope, has_main, platform_cats)]；
    refs = {rel: [{"tier": ..., "gate": ...}, ...]}；
    cases = CASES 路径集合。

    返回 (rows, hard_fails)。rows 每项含 tier / reason / refs / platform。
    """
    rows = []
    hard_fails = []
    for rel, scope, has_main, cats in fixtures:
        stem = os.path.basename(rel)[:-4]
        # 自检：HELPER_OK 里的条目不许有 fn main
        if stem in HELPER_OK and has_main:
            hard_fails.append(
                f"{rel}：登记在 HELPER_OK 里，但它**有** `fn main` "
                "—— 辅助模块名单不能这么用")
            rows.append({"rel": rel, "stem": stem, "scope": scope,
                         "has_main": has_main, "tier": "helper",
                         "reason": "helper-bad", "refs": refs.get(rel, []),
                         "platform": cats})
            continue
        tier = _fixture_tier(rel, has_main, refs, cases)
        reason = ""
        if tier == "stage0":
            reason = _stage0_reason(rel, refs)
        elif tier in ("both", "qlmc", "other"):
            reason = tier
        rows.append({"rel": rel, "stem": stem, "scope": scope,
                     "has_main": has_main, "tier": tier,
                     "reason": reason, "refs": refs.get(rel, []),
                     "platform": cats})
    return rows, hard_fails


def summarize(rows):
    """分档计数。根目录分布按 docs/BACKLOG.md §4.1 的口径（含依赖模块）。"""
    out = {}
    for scope in ("all", "selfhost", "root"):
        subset = rows if scope == "all" else [r for r in rows if r["scope"] == scope]
        counts = OrderedDict((tier, 0) for tier in TIER_LABEL)
        for row in subset:
            counts[row["tier"]] += 1
        n = len(subset)
        helpers = counts["helper"]
        unregistered = n - counts["diff"]
        platform = sum(1 for r in subset
                       if r["tier"] != "diff" and r["platform"])
        out[scope] = {
            "total": n,
            "executable": n - helpers,
            "helpers": helpers,
            "tiers": counts,
            "unregistered": unregistered,
            "direct_unregistered": unregistered - platform,
            "platform": platform,
            "referenced_nondiff": (counts["both"] + counts["stage0"]
                                   + counts["qlmc"] + counts["other"]),
            "zero_ref": counts["none"],
        }
    return out


def fail_rows(rows, strict):
    """失败集合。默认只抓零引用；--strict 抓所有非差分（含已引用未差分）。"""
    out = []
    for row in rows:
        if row["tier"] == "none":
            out.append(row)
        elif strict and row["tier"] != "diff" and row["tier"] != "helper":
            out.append(row)
    return out


def exit_code(rows, strict, report_mode, max_gap, hard_fails):
    """纯退出码判定，便于 --self-test 直接验证 report/strict 语义。"""
    if hard_fails:
        return 2 if report_mode else 1
    if report_mode:
        return 0
    n = len(fail_rows(rows, strict))
    if n == 0:
        return 0
    if strict and max_gap is not None and n <= max_gap:
        return 0
    return 1


def readable_fail_groups(rows):
    """把失败行按原因分组，保证 200 项时仍可读。"""
    groups = OrderedDict([
        ("both", "两侧都引用但未对拍（不在 CASES）"),
        ("stage0_win", "仅 stage-0（run_win_tests 自检）"),
        ("stage0_shell", "仅 stage-0（shell 门禁）"),
        ("stage0_mixed", "仅 stage-0（自检 + shell 两处）"),
        ("qlmc", "仅 qlmc（无 stage-0 基线）"),
        ("other", "仅其它脚本引用"),
        ("none", "零引用（完全不可见）"),
    ])
    out = OrderedDict((key, []) for key in groups)
    for row in rows:
        reason = row["reason"]
        if row["tier"] == "none":
            reason = "none"
        elif reason not in groups:
            reason = row["tier"] if row["tier"] in groups else "other"
        out[reason].append(row)
    return [(key, groups[key], items) for key, items in out.items() if items]


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------
def _print_scope_block(title, stat):
    tiers = stat["tiers"]
    print(f"{title}：{stat['total']} 个"
          f"（可执行 {stat['executable']} / 依赖模块 {stat['helpers']}）")
    print(f"  已注册（CASES 真差分）     {tiers['diff']}")
    if title.startswith("tests/*.qma"):
        print(f"  已有夹具未注册             {stat['unregistered']}"
              f"（其中已引用未差分 {stat['referenced_nondiff']}"
              f" / 零引用 {stat['zero_ref']}）")
        print("  无夹具                     0"
              "（B-diff 的对象就是夹具；本工具只报有文件的那部分）")
        print(f"  需平台（未注册子集）       {stat['platform']}")
        print(f"    ├─ 直接可差分缺口         {stat['direct_unregistered']}")
        print(f"    └─ 平台前置缺口           {stat['platform']}")
    else:
        print(f"  已引用但未差分             {stat['referenced_nondiff']}"
              f"（零引用 {stat['zero_ref']}）")
    print("  分档：")
    for tier in ("both", "stage0", "qlmc", "other", "none", "helper"):
        if tiers[tier]:
            print(f"    {TIER_LABEL[tier]:<20}{tiers[tier]}")


def report(rows, stats, strict, verbose, max_list, report_mode, max_gap=None):
    print("夹具注册门禁（check_cases v2 差分口径）")
    print("  差分档：tests/qlmc_test.py 的 CASES（elf_diff.py 从它派生）")
    print("  stage-0：run_win_tests.py 的 case_selfcheck*/case_output/build、"
          "run_native_tests.sh、run_tests.sh")
    print("  说明：run_win_tests.py 的 case_selfcheck 只编 stage-0，不算差分")
    print("-" * 68)
    if any(r["scope"] == "selfhost" for r in rows):
        _print_scope_block("tests/selfhost/*.qma", stats["selfhost"])
        print()
    if any(r["scope"] == "root" for r in rows):
        _print_scope_block("tests/*.qma", stats["root"])
        print()
    allstat = stats["all"]
    rate = (100.0 * allstat["tiers"]["diff"] / allstat["executable"]
            if allstat["executable"] else 0.0)
    print(f"合计：可执行 {allstat['executable']} 个 / 真差分 "
          f"{allstat['tiers']['diff']} 个（{rate:.1f}%）")
    print(f"      已引用但未差分 {allstat['referenced_nondiff']} 个；"
          f"零引用 {allstat['zero_ref']} 个；依赖模块 {allstat['helpers']} 个")
    print("-" * 68)

    if verbose:
        print(f"{'夹具':<32}{'档位':<14}{'原因':<14}{'平台'}")
        for row in rows:
            platform = "+".join(row["platform"])
            print(f"{row['rel']:<32}{TIER_LABEL[row['tier']]:<14}"
                  f"{row['reason'] or '-':<14}{platform or '-'}")
        print()

    fails = fail_rows(rows, strict)
    if not fails:
        if strict:
            print("PASS：每个可执行夹具都进了真差分级（CASES）")
        else:
            print("PASS：每个可执行夹具都至少被一个门禁引用"
                  "（已引用但未差分见上方分布）")
        return

    groups = readable_fail_groups(fails)
    show_all = verbose or report_mode
    limit = len(fails) if show_all else max_list
    print(f"{'报错' if not strict else 'FAIL'}：{len(fails)} 个可执行夹具"
          f"{'零引用' if not strict else '未进真差分级'}")
    for _key, label, items in groups:
        print(f"\n[{label}] {len(items)} 项")
        shown = items if show_all else items[:limit]
        for row in shown:
            who = ""
            if row["refs"]:
                ref = row["refs"][0]
                who = f"  <- {ref['gate']}:L{ref['line']}"
                if ref["func"]:
                    who += f"（{ref['func']}）"
            print(f"  - {row['rel']}{who}")
        if not show_all and len(items) > limit:
            print(f"  … 还有 {len(items) - limit} 项（--report 或 -v 看全部）")
    print()
    if report_mode:
        print(f"REPORT：{len(fails)} 个缺口（只报不红）")
    elif not strict:
        print("提示：--strict 会把\"已引用但未差分\"也判红；--report 只报不红")
    elif max_gap is not None and len(fails) <= max_gap:
        print(f"RATCHET PASS：{len(fails)} 个已知缺口 <= 基线 {max_gap}"
              "（没有新增；--strict 不带 --max-gap 会判红）")
    else:
        print("FAIL：--strict 下，只有 CASES 里的逐字节差分才算覆盖")


# --------------------------------------------------------------------------
# 自测：伪造十余种注册状态
# --------------------------------------------------------------------------
def _mk_fixtures(paths):
    out = []
    for rel in paths:
        scope = "selfhost" if rel.startswith("tests/selfhost/") else "root"
        out.append((rel, scope, True, []))
    return out


def _refs_by_rel(refs):
    out = {}
    for ref in refs:
        out.setdefault(ref["rel"], []).append(ref)
    return out


def self_test():
    print("=== check_cases 自测（伪造夹具注册状态）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    # 1. CASES 解析：根 + selfhost 都要认，examples 也保留（供计数）。
    cases = parse_cases_text(
        'CASES = [\n'
        '    ("a", "tests/a.qma"),\n'
        '    ("b", "tests/selfhost/b.qma"),\n'
        '    ("e", "examples/e.qma"),\n'
        ']\n')
    expect("CASES 解析根/selfhost/examples",
           cases == ["tests/a.qma", "tests/selfhost/b.qma", "examples/e.qma"],
           cases)

    # 2. run_win_tests 扫描：case_selfcheck 只算 stage-0（P0 回归）。
    win_text = '''
def case_selfcheck(name, src):
    build(os.path.join(ROOT, src), out)

def main():
    case_selfcheck("x", "tests/x.qma")
    case_selfcheck_to("y", "tests/y.qma", 5)
    case_output("z", "tests/z.qma", ["ok"])
    build(os.path.join(ROOT, "tests", "w.qma"), out)
    for t in ("tests/l1.qma", "tests/l2.qma"):
        case_selfcheck(os.path.splitext(os.path.basename(t))[0], t)
    # case_selfcheck("ghost", "tests/ghost.qma")

def docs_only():
    """只出现在 docstring 里：tests/doc_only.qma"""
    pass

def case_qlmc_only():
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    subprocess.run([qlmc, "build", os.path.join(ROOT, "tests", "q.qma")])
'''
    win_refs = scan_win_tests_text(win_text)
    win_map = {ref["rel"]: ref for ref in win_refs}
    for path in ("tests/x.qma", "tests/y.qma", "tests/z.qma",
                 "tests/w.qma", "tests/l1.qma", "tests/l2.qma"):
        expect(f"case_selfcheck/build 实参 {path} → stage-0",
               win_map.get(path, {}).get("tier") == "stage0",
               win_map.get(path))
    expect("case_selfcheck 不算差分（P0）",
           all(ref["tier"] != "diff" for ref in win_refs))
    expect("case_selfcheck_to 不算差分（P0）",
           win_map.get("tests/y.qma", {}).get("tier") == "stage0")
    expect("case_output 不算差分",
           win_map.get("tests/z.qma", {}).get("tier") == "stage0")
    expect("os.path.join 拆分路径可识别", "tests/w.qma" in win_map)
    expect("元组循环里的夹具仍算引用",
           win_map.get("tests/l1.qma", {}).get("tier") == "stage0")
    expect("qlmc-only 函数 → qlmc 轨",
           win_map.get("tests/q.qma", {}).get("tier") == "qlmc",
           win_map.get("tests/q.qma"))
    expect("注释里的路径不算引用", "tests/ghost.qma" not in win_map)
    expect("docstring 里的路径不算引用", "tests/doc_only.qma" not in win_map)

    # 3. shell / 其它脚本 / qlmc_test 额外用例。
    shell_refs = scan_shell_text(
        "$NAT build tests/shell_only.qma -o build/x\n"
        "# $NAT build tests/shell_ghost.qma\n", "tests/run_native_tests.sh")
    shell_map = {ref["rel"]: ref for ref in shell_refs}
    expect("shell 门禁引用 → stage-0",
           shell_map.get("tests/shell_only.qma", {}).get("tier") == "stage0")
    expect("shell 注释不算引用", "tests/shell_ghost.qma" not in shell_map)

    other_refs = scan_other_text(
        'REP = ["tests/other.qma"]\n'
        'def f():\n    """tests/other_doc.qma"""\n    pass\n', "tests/qla_test.py")
    other_map = {ref["rel"]: ref for ref in other_refs}
    expect("其它脚本引用 → other 轨",
           other_map.get("tests/other.qma", {}).get("tier") == "other")
    expect("其它脚本 docstring 不算引用", "tests/other_doc.qma" not in other_map)

    extra_pair = scan_qlmc_extra_text(
        'CASES = [("a", "tests/a.qma")]\n'
        'def main():\n'
        '    x = os.path.join(ROOT, "tests/selfhost/s89.qma")\n'
        '    for tag, argv in (("stage0", [1]), ("qlmc", [2])):\n'
        '        pass\n',
        {"tests/a.qma"})
    extra_single = scan_qlmc_extra_text(
        'CASES = [("a", "tests/a.qma")]\n'
        'def main():\n'
        '    y = os.path.join(ROOT, "tests/selfhost/s110.qma")\n',
        {"tests/a.qma"})
    extra_refs = extra_pair + extra_single
    extra_map = {ref["rel"]: ref for ref in extra_refs}
    expect("CASES 外成对 stage-0/qlmc → 两端未对拍",
           extra_map.get("tests/selfhost/s89.qma", {}).get("tier") == "both",
           extra_map.get("tests/selfhost/s89.qma"))
    expect("CASES 外仅 qlmc → qlmc",
           extra_map.get("tests/selfhost/s110.qma", {}).get("tier") == "qlmc",
           extra_map.get("tests/selfhost/s110.qma"))
    expect("CASES 内路径不重复计入额外档", "tests/a.qma" not in extra_map)

    # CASES 三元组 = qlmc-only（带 qlmc 期望 stdout），不是差分。
    entries = parse_cases_entries(
        'CASES = [("a", "tests/a.qma"),\n'
        '         ("b", "tests/b.qma", ["out"])]\n')
    diff_cases = {e["path"] for e in entries if e["arity"] == 2}
    qlmc_cases = {e["path"] for e in entries if e["arity"] >= 3}
    rows_b, _ = judge(_mk_fixtures(["tests/b.qma"]),
                      {"tests/b.qma": [{"tier": "qlmc", "gate": QLMC_GATE,
                                        "line": 0, "func": "CASES"}]},
                      diff_cases)
    expect("CASES 二元组 = 差分", diff_cases == {"tests/a.qma"}, diff_cases)
    expect("CASES 三元组 = qlmc-only，不计差分",
           qlmc_cases == {"tests/b.qma"} and rows_b[0]["tier"] == "qlmc",
           (qlmc_cases, rows_b[0]["tier"]))

    # 4. 判定：差分 / 只 stage-0 / 只 qlmc / 零引用 / 依赖模块。
    all_refs = win_refs + other_refs + extra_refs
    fixtures = _mk_fixtures([
        "tests/x.qma", "tests/q.qma", "tests/none.qma",
        "tests/selfhost/b.qma", "tests/selfhost/s89.qma",
        "tests/other.qma",
    ])
    fixtures.append(("tests/helper.qma", "root", False, []))
    rows, hard = judge(fixtures, _refs_by_rel(all_refs),
                       {"tests/selfhost/b.qma"})
    tier = {row["rel"]: row["tier"] for row in rows}
    expect("CASES 注册 → diff", tier.get("tests/selfhost/b.qma") == "diff", tier)
    expect("只 stage-0 → stage0", tier.get("tests/x.qma") == "stage0", tier)
    expect("只 qlmc → qlmc", tier.get("tests/q.qma") == "qlmc", tier)
    expect("零引用 → none", tier.get("tests/none.qma") == "none", tier)
    expect("无 fn main → helper", tier.get("tests/helper.qma") == "helper", tier)
    expect("CASES 外单独用例 → both",
           tier.get("tests/selfhost/s89.qma") == "both", tier)
    expect("依赖模块不产生硬失败", not hard, hard)

    # 5. 精确路径：t2 不能被 t27_str 的 CASES 条目"顺带覆盖"。
    rows2, _ = judge(_mk_fixtures(["tests/t2.qma"]), {},
                     {"tests/t27_str.qma"})
    expect("精确路径匹配（t2 ≠ t27_str）", rows2[0]["tier"] == "none",
           rows2[0]["tier"])
    rows2b, _ = judge(_mk_fixtures(["tests/t1.qma"]), {},
                      {"tests/t10.qma", "tests/t11.qma"})
    expect("精确路径匹配（t1 ≠ t10/t11）", rows2b[0]["tier"] == "none",
           rows2b[0]["tier"])

    # 6. strict vs report：缺口存在时 strict 红、report 绿。
    fails_default = fail_rows(rows, strict=False)
    fails_strict = fail_rows(rows, strict=True)
    expect("默认口径只红零引用",
           {r["rel"] for r in fails_default} == {"tests/none.qma"},
           [r["rel"] for r in fails_default])
    expect("strict 连已引用未差分一起红",
           len(fails_strict) >= 3
           and {"tests/x.qma", "tests/q.qma", "tests/none.qma"}
           <= {r["rel"] for r in fails_strict},
           [r["rel"] for r in fails_strict])
    expect("strict 下 CASES 夹具仍绿",
           "tests/selfhost/b.qma" not in {r["rel"] for r in fails_strict})

    # 6b. 退出码语义（纯函数）：report 不红、strict 红、--max-gap 是棘轮。
    diff_rows = [r for r in rows if r["tier"] == "diff"]
    expect("--report 有缺口仍退出 0",
           exit_code(rows, False, True, None, []) == 0)
    expect("--strict 有缺口退出 1",
           exit_code(rows, True, False, None, []) == 1)
    expect("--strict --max-gap 基线内退出 0",
           exit_code(rows, True, False, len(fails_strict), []) == 0)
    expect("--max-gap 超基线退出 1",
           exit_code(rows, True, False, max(0, len(fails_strict) - 1), []) == 1)
    expect("真差分全绿退出 0",
           exit_code(diff_rows, True, False, None, []) == 0)
    expect("配置错误在 report 下仍退出 2",
           exit_code(rows, False, True, None, ["bad config"]) == 2)

    # 7. HELPER_OK 自检：登记成辅助模块、却有 fn main → 硬失败。
    saved = set(HELPER_OK)
    HELPER_OK.add("helper_main")
    try:
        _, hard2 = judge([("tests/helper_main.qma", "root", True, [])], {}, set())
    finally:
        HELPER_OK.clear()
        HELPER_OK.update(saved)
    expect("HELPER_OK 里有 fn main → 硬失败",
           any("HELPER_OK" in x for x in hard2), hard2)

    # 8. 平台标记：与 backlog_gen 同源的三类模式。
    expect("平台：网络", platform_cats("import std.net\n") == ["网络/socket"],
           platform_cats("import std.net\n"))
    expect("平台：线程", "线程/通道" in platform_cats("thread_start(f)\n"),
           platform_cats("thread_start(f)\n"))
    expect("平台：注释里的关键词不算",
           platform_cats("// thread_start in comment\n") == [])
    expect("平台：@ffi", "@ffi/extern" in platform_cats("@ffi fn f() {}\n"))

    # 9. 根目录纳入后分布可见：root 夹具必须出现在统计里，不能被静默丢掉。
    rows3, _ = judge(_mk_fixtures(["tests/r1.qma", "tests/selfhost/s1.qma"]),
                     {}, set())
    stats = summarize(rows3)
    expect("根目录纳入统计", stats["root"]["total"] == 1, stats["root"])
    expect("selfhost 单独统计", stats["selfhost"]["total"] == 1, stats["selfhost"])
    expect("分布总数 = 两者之和", stats["all"]["total"] == 2)

    # 10. 可读失败分组：200 项时仍按原因分组而不是一坨。
    groups = readable_fail_groups(rows)
    labels = [label for _key, label, items in groups if items]
    expect("失败分组可读", len(labels) >= 2, labels)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="已引用但未差分（stage-0 自检/qlmc-only/其它脚本）也判失败")
    ap.add_argument("--report", action="store_true",
                    help="只报不红：打印全部分布与缺口，退出码 0")
    ap.add_argument("--scope", choices=("all", "selfhost", "root"), default="all",
                    help="扫描范围（默认 all = selfhost + 根 tests/*.qma）")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="逐夹具列出档位与被谁引用")
    ap.add_argument("--max-list", type=int, default=8,
                    help="严格模式每个失败分组最多列几项（默认 8；-v/--report 全列）")
    ap.add_argument("--max-gap", type=int, default=None,
                    help="配合 --strict：已知缺口数不超过 N 时放行（棘轮，CI 用）；"
                         "不带此参数则任何缺口都判红")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造十余种注册状态，验证判定逻辑")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    if args.report and args.strict:
        sys.stderr.write("FAIL：--report 与 --strict 不能同时用（一个不红、一个判红）\n")
        return 2

    raw = list_fixtures(args.scope)
    if not raw:
        sys.stderr.write(f"FAIL：{args.scope} 范围内没有任何 .qma 夹具\n")
        return 2

    # ----- 门禁语料 -----
    refs = []
    cases = []
    meta_notes = []
    entries = []
    qlmc_path = os.path.join(ROOT, QLMC_GATE)
    if os.path.isfile(qlmc_path):
        qlmc_text = _read(qlmc_path)
        try:
            entries = parse_cases_entries(qlmc_text)
        except (SyntaxError, ValueError) as exc:
            sys.stderr.write(f"FAIL：{QLMC_GATE} 的 CASES 解析失败：{exc}\n")
            return 2
        cases = [entry["path"] for entry in entries]
        # 2 元组才是差分；3 元组（qlmc 期望 stdout）只算 qlmc-only。
        diff_cases = {entry["path"] for entry in entries if entry["arity"] == 2}
        for entry in entries:
            if entry["arity"] >= 3:
                _add_ref(refs, entry["path"], "qlmc", QLMC_GATE,
                         entry["lineno"], "CASES", "cases-qlmc")
        refs += scan_qlmc_extra_text(qlmc_text, cases)
    else:
        cases = []
        diff_cases = set()
        meta_notes.append(f"缺 {QLMC_GATE}（差分档没有权威用例表）")

    win_path = os.path.join(ROOT, WIN_GATE)
    if os.path.isfile(win_path):
        refs += scan_win_tests_text(_read(win_path))
    else:
        meta_notes.append(f"缺 {WIN_GATE}（stage-0 自检轨没有语料）")

    for gate in STAGE0_SCRIPTS:
        path = os.path.join(ROOT, gate)
        if os.path.isfile(path):
            refs += scan_shell_text(_read(path), gate)

    known_stems = {os.path.basename(rel)[:-4] for rel, _s, _b, _m in raw}
    skip = {QLMC_GATE, WIN_GATE, ELF_GATE} | set(STAGE0_SCRIPTS)
    for name in sorted(os.listdir(TESTS_DIR)):
        if not name.endswith((".py", ".sh")):
            continue
        gate = "tests/" + name
        if gate in skip:
            continue
        refs += scan_other_text(_read(os.path.join(TESTS_DIR, name)), gate,
                                known_stems=known_stems)

    # elf_diff 的用例表从 CASES 派生：只校验它没有另立一份清单。
    elf_path = os.path.join(ROOT, ELF_GATE)
    if os.path.isfile(elf_path) and "CASES" not in _read(elf_path):
        meta_notes.append(f"{ELF_GATE} 没有从 CASES 抓用例表（差分口径可能漂移）")

    # ----- 判定 -----
    fixtures = [(rel, scope, has_main, platform_cats(body))
                for rel, scope, body, has_main in raw]
    rows, hard_fails = judge(fixtures, _refs_by_rel(refs), diff_cases)

    # CASES 指向不存在的夹具 → 硬失败（登记表不能骗人）。
    for path in cases:
        if not os.path.isfile(os.path.join(ROOT, path)):
            hard_fails.append(f"CASES 登记了不存在的夹具：{path}")

    # ----- 报告 -----
    print(f"检查 {len(raw)} 个夹具的注册情况（scope={args.scope}）…")
    missing_cases = [p for p in cases
                     if not os.path.isfile(os.path.join(ROOT, p))]
    print(f"  CASES 条目 {len(cases)} 个"
          f"（真差分 {len(diff_cases)} / qlmc-only {len(cases) - len(diff_cases)}）；"
          f"缺失 {len(missing_cases)} 个")
    for note in meta_notes:
        print(f"  [WARN] {note}")
    stats = summarize(rows)
    print()
    report(rows, stats, args.strict, args.verbose,
           max(1, args.max_list), args.report, args.max_gap)
    if hard_fails:
        print()
        for msg in hard_fails:
            print(f"[FAIL] {msg}")
    return exit_code(rows, args.strict, args.report, args.max_gap, hard_fails)


if __name__ == "__main__":
    sys.exit(main())
