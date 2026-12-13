#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""夹具注册门禁：`tests/**/*.qma` 必须真的进某个**差分**门禁。

## 为什么需要这个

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

## v5.14 修的两个口径缺陷（BACKLOG §8.1）

1. **`run_win_tests.py` 不是差分门禁**。它里面的 `case_selfcheck()` /
   `case_selfcheck_to()` / `case_output()` 都走 `build()` →
   `qlm_pe.transpile_win`：**只编 stage-0，从未调用 qlmc**。v5.13 之前
   `DIFF_GATES` 把它当成差分档，于是 `--strict` 打印的"差分覆盖"是假的。
   现在只解析它的**调用点**：`case_selfcheck*` / `case_output` / `build`
   记 stage-0 档；`case_qlmc_*` / `_build_with_qlmc` 记 qlmc 单侧档。
2. **只扫 `tests/selfhost/`**。根 `tests/*.qma` 有 231 个，v5.13 之前完全
   不在视野里。现在两个目录都扫，并在 `--report` 里给出 B-diff 四格分布。

## 判据

对每个 `.qma` 夹具：

1. **没有顶层 `fn main`** = 被 import 的依赖模块 / `test` 模块，不要求单独
   入口，只在报告里列出来。**带自检**：如果它在 `HELPER_OK` 里登记为辅助
   模块、却其实有 `fn main`，直接报错 —— 否则这个名单会变成藏缺口的黑洞
   （与 `qlmc_coverage.py` 的 `PLATFORM_SPECIFIC` 自检同一条纪律）。
2. **有 `fn main`** 的 = 可执行夹具，按引用档位判定：
   * **差分档**：进 `tests/qlmc_test.py` 的 `CASES`（`elf_diff.py` 从同一张
     表派生）—— stage-0 与 qlmc 两侧都编、都跑、逐字节比。
   * **stage-0 档**：只被 stage-0 门禁引用（`run_native_tests.sh` /
     `run_tests.sh` / `run_win_tests.py` 的 `case_selfcheck*` /
     `case_output` / `build`）。测得到 stage-0，**测不到 qlmc**。
   * **已引用未差分**：只被 qlmc 单侧（`case_qlmc_*` / `_build_with_qlmc`）
     或非门禁脚本引用 —— 有覆盖，但没有两侧对拍。
   * **无引用**：一个门禁都没引用 —— 这份夹具等于不存在。
3. `--strict` 把 stage-0 / 已引用未差分 / 无引用都升级成 FAIL（棘轮）。
   根 `tests/*.qma` 里大量历史夹具只走 stage-0，所以纳入根目录后
   `--strict` 会大面积红 —— 这是**真实缺口**，不是脚本坏了。用
   `--report` 只报数不判红；`--strict` 的失败清单按档位分组并截断，
   `-v` 看全量。

## 门禁文件的分档

| 档 | 文件 | 含义 |
|---|---|---|
| 差分 | `tests/qlmc_test.py` | `CASES`：stage-0 vs qlmc，PE 侧逐字节 |
| 差分 | `tests/elf_diff.py` | 从 `CASES` 派生，ELF 侧逐字节 |
| stage-0 | `tests/run_native_tests.sh` | stage-0 native，与 qlmc 无关 |
| stage-0 | `tests/run_tests.sh` | stage-0 解释器/编译器回归 |
| stage-0 引用 | `tests/run_win_tests.py` | **只解析调用点**：`case_selfcheck*` / `case_output` / `build` 只编 stage-0；`case_qlmc_*` / `_build_with_qlmc` 只编 qlmc |
| 其它 | 其它 `tests/*.py` / `*.sh` | 不顶差分档，只让夹具不至于完全没人跑 |

## 用法

```bash
python3 tools/dev/check_cases.py            # 判定（WARN 不阻断）
python3 tools/dev/check_cases.py --strict   # WARN 也算失败
python3 tools/dev/check_cases.py -v         # 逐夹具列出被谁引用
python3 tools/dev/check_cases.py --report   # 只报分布，不判红
python3 tools/dev/check_cases.py --self-test # 伪造注册状态，验证判定逻辑
```

退出码：0 = 通过 / 1 = 有失败项（`--report` 永远 0）。
"""
import argparse
import ast
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SELFHOST_DIR = os.path.join(ROOT, "tests", "selfhost")
ROOT_TESTS_DIR = os.path.join(ROOT, "tests")

# 差分档：真的把 stage-0 与 qlmc 放在一起比的门禁。
# **`run_win_tests.py` 不在这里**：它的 case_selfcheck* 只编 stage-0。
DIFF_GATES = ["tests/qlmc_test.py", "tests/elf_diff.py"]
# stage-0 档：只测 stage-0 的门禁。被它们"覆盖"的夹具对 qlmc 是盲区。
STAGE0_GATES = ["tests/run_native_tests.sh", "tests/run_tests.sh"]
# 需要解析调用点的 stage-0 / qlmc 混合文件。
WIN_GATE = "tests/run_win_tests.py"
# stage-0 引用档：同一个文件里既有 stage-0 也有 qlmc，不能整文件算一档。
STAGE0_REF_GATES = [WIN_GATE]

# run_win_tests.py 里只编 stage-0 的函数（第二个参数是夹具路径）。
STAGE0_CALLS = {"case_selfcheck", "case_selfcheck_to", "case_output", "build"}
# 只编 qlmc、不与 stage-0 对拍的调用点。
QLMC_CALLS = {"_build_with_qlmc"}
# 整段函数只跑 qlmc 的专用用例（路径常写在函数体里，不一定在调用实参中）。
QLMC_ONLY_FUNCS = {"case_qlmc_aggeq", "case_now_ns_heap", "case_opt_check"}

# 允许"没有 fn main"的模块名单。**带自检**：登记在这里的文件如果其实有
# `fn main`，直接判失败 —— 否则这个名单会变成藏缺口的黑洞。
HELPER_OK = set()

FN_MAIN_RE = re.compile(r"^fn\s+main\s*\(", re.M)
PATH_RE = re.compile(r"^tests/(?:selfhost/)?[A-Za-z0-9_./-]+\.qma$")
PATH_IN_TEXT_RE = re.compile(r"tests/(?:selfhost/)?[A-Za-z0-9_./-]+\.qma")
# `os.path.join(ROOT, "tests", "selfhost", "x.qma")` 在 AST 里是 4 个常量，
# 归一化成完整路径后再分析，避免每个调用点都要手写路径拼接。
_JOIN_ROOT_RE = re.compile(
    r"os\.path\.join\(\s*ROOT\s*,\s*((?:\"[^\"]*\"\s*,\s*)*\"[^\"]*\")\s*\)")

TIER_DIFF = "diff"
TIER_STAGE0 = "stage0"
TIER_QLMC = "qlmc"
TIER_OTHER = "other"
TIER_NONE = "none"
TIER_LABEL = {
    TIER_DIFF: "差分",
    TIER_STAGE0: "stage-0",
    TIER_QLMC: "未差分",
    TIER_OTHER: "未差分",
    TIER_NONE: "无",
}

# 平台标记与 backlog_gen 同源：两处口径必须一致，否则 B-diff 分布会互相打架。
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import backlog_gen as _backlog  # noqa: E402

    PLATFORM = _backlog.PLATFORM
    _code_only = _backlog.code_only
except Exception:  # pragma: no cover - 仅在本文件被单独拷走时用到
    PLATFORM = {
        "net": (r"\b(tcp_[a-z0-9_]+|udp_[a-z0-9_]+|net_config)\b"
                r"|import\s+std\.net\b|\b(connect|listen|accept|send|recv|close_conn)\s*\(",
                "网络/socket"),
        "thread": (r"\b(thread_start|spawn|parfor|chan|select|park|wg_)\b", "线程/通道"),
        "ffi": (r"@ffi\b|\bextern\b", "@ffi/extern"),
        "file": (r"\b(read_text|write_text|file_exists|file_size|fs_mkdir|fs_remove)\b"
                 r"|import\s+std\.fs\b", "文件 I/O"),
        "time": (r"\b(now_ns|wall_ms|sleep_ms|timerfd|timer_[a-z]+)\b", "时钟/定时器"),
        "syscall": (r"\bsyscall\s*\(", "syscall"),
    }

    def _code_only(text):
        return "\n".join(re.sub(r"//.*", "", ln) for ln in text.splitlines())


class ScanError(Exception):
    """门禁文件本身读不懂 —— 不能静默退化成'没有引用'。"""


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _is_path_literal(value):
    return isinstance(value, str) and bool(PATH_RE.match(value))


def _normalize_join_src(src):
    """把 `os.path.join(ROOT, "tests", ...)` 归一化成完整路径字面量。

    只处理**全字面量**的写法（占实际调用点的绝大多数）。变量拼接保留原样，
    由 `_eval_strings()` 在作用域里解析。
    """
    def repl(m):
        parts = re.findall(r'"([^"]*)"', m.group(1))
        if not parts:
            return m.group(0)
        return '"%s"' % "/".join(p for p in parts if p)

    return _JOIN_ROOT_RE.sub(repl, src)


def _parse_cases(tree):
    """从 `qlmc_test.py` 的 `CASES = [...]` 块里抽 (路径, 行号)。

    用 AST 而不是整份文件正则：注释/字符串里的路径不算引用。
    """
    cases = {}
    found = False
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "CASES"
                   for t in node.targets):
            continue
        found = True
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            raise ScanError("CASES 不是列表/元组")
        for elt in node.value.elts:
            if not isinstance(elt, (ast.Tuple, ast.List)) or len(elt.elts) < 2:
                continue
            vals = [e.value for e in elt.elts
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if len(vals) >= 2 and _is_path_literal(vals[1]):
                cases[vals[1]] = elt.lineno
    if not found:
        raise ScanError("找不到 `CASES = [...]` 块")
    return cases


def _eval_strings(node, env):
    """尽量静态求值一个表达式里的字符串集合（只服务于路径引用分析）。"""
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else set()
    if isinstance(node, ast.Name):
        return set(env.get(node.id, ()))
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out = set()
        for elt in node.elts:
            out |= _eval_strings(elt, env)
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _eval_strings(node.left, env)
        right = _eval_strings(node.right, env)
        return {a + b for a in left for b in right}
    if isinstance(node, ast.JoinedStr):
        # f-string 只取字面量片段；动态夹具名（tests/bad/...）不参与判断。
        return {v.value for v in node.values
                if isinstance(v, ast.Constant) and isinstance(v.value, str)}
    if isinstance(node, ast.Subscript):
        return _eval_strings(node.value, env)
    if isinstance(node, ast.Call):
        f = node.func
        is_join = (isinstance(f, ast.Attribute) and f.attr == "join"
                   and isinstance(f.value, ast.Attribute)
                   and f.value.attr == "path"
                   and isinstance(f.value.value, ast.Name)
                   and f.value.value.id == "os")
        if is_join:
            combos = [""]
            for arg in node.args:
                vals = _eval_strings(arg, env) or {""}
                nxt = []
                for base in combos:
                    for val in vals:
                        if val == "ROOT" or val == "":
                            nxt.append(base)
                        else:
                            nxt.append((base + "/" + val).strip("/"))
                combos = nxt
            return {c for c in combos if c}
        out = set()
        for arg in node.args:
            out |= _eval_strings(arg, env)
        return out
    return set()


def _all_path_constants(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and _is_path_literal(node.value):
            yield node.value, node.lineno, node.col_offset


def _collect_win_refs(rel, src):
    """解析 `run_win_tests.py` 的调用点，返回 [(path, tier, line, detail)]。"""
    tree = ast.parse(_normalize_join_src(src))
    refs = []

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.env = [{}]

        def _bind(self, name, values):
            old = self.env[-1].get(name)
            self.env[-1][name] = values
            return old

        def _restore(self, name, old):
            if old is None:
                self.env[-1].pop(name, None)
            else:
                self.env[-1][name] = old

        def visit_FunctionDef(self, node):
            self.env.append({})
            self.generic_visit(node)
            self.env.pop()

        def visit_Assign(self, node):
            vals = _eval_strings(node.value, self.env[-1])
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.env[-1][target.id] = vals
            self.visit(node.value)

        def visit_For(self, node):
            self.visit(node.iter)
            vals = _eval_strings(node.iter, self.env[-1])
            olds = []
            if isinstance(node.target, ast.Name):
                olds.append((node.target.id,
                             self._bind(node.target.id, vals)))
            for stmt in node.body:
                self.visit(stmt)
            for stmt in node.orelse:
                self.visit(stmt)
            for name, old in olds:
                self._restore(name, old)

        def visit_Call(self, node):
            fn = node.func
            name = (fn.id if isinstance(fn, ast.Name)
                    else fn.attr if isinstance(fn, ast.Attribute) else None)
            paths = set()
            for arg in node.args:
                paths |= _eval_strings(arg, self.env[-1])
            if name in STAGE0_CALLS:
                for path in paths:
                    if _is_path_literal(path):
                        refs.append((path, TIER_STAGE0, node.lineno, name))
            elif name in QLMC_CALLS:
                for path in paths:
                    if _is_path_literal(path):
                        refs.append((path, TIER_QLMC, node.lineno, name))
            self.generic_visit(node)

    Visitor().visit(tree)

    # 函数体里直接写路径、但不在调用实参里的 qlmc 专用用例。
    for node in ast.walk(tree):
        if not (isinstance(node, ast.FunctionDef) and node.name in QLMC_ONLY_FUNCS):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and _is_path_literal(sub.value):
                refs.append((sub.value, TIER_QLMC, sub.lineno, node.name))
            elif isinstance(sub, ast.Call):
                for path in _eval_strings(sub, {}):
                    if _is_path_literal(path):
                        refs.append((path, TIER_QLMC, sub.lineno, node.name))

    # 兜底：其余路径常量至少记成"非门禁引用"，不能静默消失。
    classified = {p for p, _t, _l, _d in refs}
    for path, line, _col in _all_path_constants(tree):
        if path not in classified:
            refs.append((path, TIER_OTHER, line, "路径常量"))
    return refs


def _collect_qlmc_test_refs(src):
    tree = ast.parse(_normalize_join_src(src))
    cases = _parse_cases(tree)
    refs = [(p, TIER_DIFF, line, "CASES") for p, line in cases.items()]
    for path, line, _col in _all_path_constants(tree):
        if path not in cases:
            refs.append((path, TIER_QLMC, line, "非 CASES 的 qlmc 单侧用例"))
    return refs, cases


def _collect_shell_refs(rel, src, tier):
    refs = []
    for m in PATH_IN_TEXT_RE.finditer(src):
        line = src.count("\n", 0, m.start()) + 1
        refs.append((m.group(0), tier, line, rel.rsplit("/", 1)[-1]))
    return refs


def _collect_refs(corpus):
    """把门禁正文变成 `{夹具路径: [(gate, tier, line, detail)]}`。"""
    refs = defaultdict(list)
    cases = {}
    if "tests/qlmc_test.py" not in corpus:
        raise ScanError("缺少 tests/qlmc_test.py，无法解析 CASES")
    qrefs, cases = _collect_qlmc_test_refs(corpus["tests/qlmc_test.py"])
    for path, tier, line, detail in qrefs:
        refs[path].append(("tests/qlmc_test.py", tier, line, detail))

    # elf_diff.py 的用例表从 CASES 派生：同一批夹具自动有 ELF 差分。
    if "tests/elf_diff.py" in corpus:
        for path in cases:
            refs[path].append(("tests/elf_diff.py", TIER_DIFF, 0, "CASES 派生"))

    for rel, src in corpus.items():
        if rel in ("tests/qlmc_test.py", "tests/elf_diff.py"):
            continue
        if rel in STAGE0_REF_GATES:
            for path, tier, line, detail in _collect_win_refs(rel, src):
                refs[path].append((rel, tier, line, detail))
        elif rel in STAGE0_GATES:
            for path, tier, line, detail in _collect_shell_refs(
                    rel, src, TIER_STAGE0):
                refs[path].append((rel, tier, line, detail))
        elif rel.endswith(".py"):
            try:
                tree = ast.parse(_normalize_join_src(src))
            except SyntaxError as exc:
                raise ScanError(f"{rel} 解析失败：{exc}") from exc
            for path, line, _col in _all_path_constants(tree):
                refs[path].append((rel, TIER_OTHER, line, "路径常量"))
        elif rel.endswith(".sh"):
            for path, tier, line, detail in _collect_shell_refs(
                    rel, src, TIER_OTHER):
                refs[path].append((rel, tier, line, detail))
    return refs, cases


def _platform_reason(body):
    code = _code_only(body)
    cats = [label for pat, label in PLATFORM.values()
            if re.search(pat, code)]
    return "+".join(cats)


def judge(fixtures, refs):
    """判定夹具注册情况。

    fixtures = [(相对路径, 正文)]；refs = _collect_refs() 的输出。
    返回 (fails, warns, helpers, rows)，rows = [(路径, tier, 被谁引用, 状态)]。
    """
    fails = []
    warns = []
    helpers = []
    rows = []

    for rel, body in fixtures:
        stem = os.path.basename(rel)[:-4]
        has_main = bool(FN_MAIN_RE.search(body))

        # 自检：HELPER_OK 里的条目不许有 fn main
        if (stem in HELPER_OK or rel in HELPER_OK) and has_main:
            fails.append(f"{rel}：登记在 HELPER_OK 里，但它**有** `fn main` "
                         "—— 辅助模块名单不能这么用")
            rows.append((rel, TIER_NONE, "HELPER_OK 冲突", "fail"))
            continue
        if not has_main and (stem in HELPER_OK or rel in HELPER_OK):
            helpers.append(rel)
            continue

        if not has_main:
            # 被 import 的依赖模块 / `test` 模块：不要求单独入口。
            helpers.append(rel)
            continue

        rs = refs.get(rel, [])
        tiers = {t for _g, t, _l, _d in rs}
        diff_who = sorted({g for g, t, _l, _d in rs if t == TIER_DIFF})
        stage0_who = sorted({f"{g}:{d}" for g, t, _l, d in rs if t == TIER_STAGE0})
        qlmc_who = sorted({f"{g}:{d}" for g, t, _l, d in rs if t == TIER_QLMC})
        other_who = sorted({f"{g}:{d}" for g, t, _l, d in rs if t == TIER_OTHER})

        if TIER_DIFF in tiers:
            rows.append((rel, TIER_DIFF, ",".join(diff_who), "ok"))
        elif TIER_STAGE0 in tiers:
            who = stage0_who + qlmc_who
            rows.append((rel, TIER_STAGE0, ",".join(who), "warn"))
            if qlmc_who:
                warns.append(f"{rel}：只被 stage-0 / qlmc 单侧引用"
                             f"（{', '.join(who)}）—— **没有两侧对拍**")
            else:
                warns.append(f"{rel}：只被 stage-0 门禁引用（{', '.join(stage0_who)}）"
                             "—— **qlmc 侧是盲区**，正是 v4.255 的形状")
        elif TIER_QLMC in tiers or TIER_OTHER in tiers:
            who = qlmc_who + other_who
            rows.append((rel, TIER_QLMC if TIER_QLMC in tiers else TIER_OTHER,
                         ",".join(who), "warn"))
            if TIER_QLMC in tiers:
                warns.append(f"{rel}：只被 qlmc 单侧引用（{', '.join(qlmc_who)}）"
                             "—— **没有与 stage-0 对拍**")
            else:
                warns.append(f"{rel}：只被非门禁脚本引用（{', '.join(other_who)}）"
                             "—— 不在任何正式门禁里")
        else:
            rows.append((rel, TIER_NONE, "", "fail"))
            fails.append(f"{rel}：**一个门禁都没引用** —— 这份夹具等于不存在")
    return fails, warns, helpers, rows


def exit_code(fails, warns, strict, report):
    """统一退出码：--report 只报不红；--strict 把 WARN 也算失败。"""
    if report:
        return 0
    if fails:
        return 1
    if strict and warns:
        return 1
    return 0


def _fixture_files():
    """返回 [(相对路径, 绝对路径)]：selfhost + 根 tests 的顶层 `.qma`。"""
    out = []
    for directory in (SELFHOST_DIR, ROOT_TESTS_DIR):
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            if not name.endswith(".qma"):
                continue
            path = os.path.join(directory, name)
            if not os.path.isfile(path):
                continue
            out.append((_rel(path), path))
    return out


def _scope_of(rel):
    return "selfhost" if rel.startswith("tests/selfhost/") else "root"


def _count_tiers(rows):
    return Counter(tier for _rel, tier, _who, _status in rows)


def _effective_tier(rel, row_map, refs):
    """可执行夹具直接取行档位；依赖模块从引用反推（B-diff 细分要用）。"""
    if rel in row_map:
        return row_map[rel][1]
    tiers = {t for _g, t, _l, _d in refs.get(rel, [])}
    for tier in (TIER_DIFF, TIER_STAGE0, TIER_QLMC, TIER_OTHER):
        if tier in tiers:
            return tier
    return TIER_NONE


def _print_group(title, items, max_list, level):
    if not items:
        return
    print(f"[{level}] {title}（{len(items)}）")
    for item in items[:max_list]:
        print(f"  {item}")
    if len(items) > max_list:
        print(f"  … 还有 {len(items) - max_list} 项（-v 看全量）")


def _report(rows, helpers, refs, strict, report, verbose, max_list):
    exec_n = len(rows)
    total_n = exec_n + len(helpers)
    print(f"扫描 {total_n} 个夹具（tests/selfhost + 根 tests）…")
    print("-" * 72)

    if verbose:
        print(f"{'夹具':<44}{'档位':<10}{'被谁引用'}")
        for rel, tier, who, _status in rows:
            print(f"{rel:<44}{TIER_LABEL[tier]:<10}{who}")
        print("-" * 72)

    counts = _count_tiers(rows)
    diff_n = counts.get(TIER_DIFF, 0)
    pct = (100.0 * diff_n / exec_n) if exec_n else 0.0
    print(f"夹具 {total_n} 个：可执行 {exec_n} 个 / 依赖模块 {len(helpers)} 个")
    if helpers:
        print(f"  依赖模块（无 fn main，不要求入口）：{', '.join(helpers)}")
    print(f"  差分档覆盖：{diff_n} / {exec_n}（{pct:.1f}%）")
    print(f"  档位：差分 {diff_n} / 仅 stage-0 {counts.get(TIER_STAGE0, 0)}"
          f" / 已引用未差分 {counts.get(TIER_QLMC, 0) + counts.get(TIER_OTHER, 0)}"
          f" / 无引用 {counts.get(TIER_NONE, 0)}")

    for scope in ("selfhost", "root"):
        subset = [r for r in rows if _scope_of(r[0]) == scope]
        if not subset:
            continue
        sc = _count_tiers(subset)
        label = "tests/selfhost" if scope == "selfhost" else "根 tests"
        print(f"  {label}：可执行 {len(subset)} 个，差分 {sc.get(TIER_DIFF, 0)}"
              f" / stage-0 {sc.get(TIER_STAGE0, 0)}"
              f" / 未差分 {sc.get(TIER_QLMC, 0) + sc.get(TIER_OTHER, 0)}"
              f" / 无引用 {sc.get(TIER_NONE, 0)}")

    # B-diff 四格：与 docs/BACKLOG.md §4.1 同一口径（需平台是未注册的子集）。
    root_rows = [r for r in rows if _scope_of(r[0]) == "root"]
    if root_rows:
        root_helpers = [h for h in helpers if _scope_of(h) == "root"]
        root_all = [r[0] for r in root_rows] + root_helpers
        row_map = {r[0]: r for r in rows}
        unreg = [p for p in root_all
                 if _effective_tier(p, row_map, refs) != TIER_DIFF]
        platform = [p for p in unreg if _platform_reason(
            _read(os.path.join(ROOT, p)))]
        tiers = Counter(_effective_tier(p, row_map, refs) for p in unreg)
        print()
        print("根 tests/*.qma（B-diff 口径）：")
        print(f"  已注册（差分档） {len(root_all) - len(unreg)}"
              f" | 已有夹具未注册 {len(unreg) - len(platform)}"
              f" | 无夹具 0 | 需平台 {len(platform)}"
              f"（合计 {len(root_all)}）")
        print("  未注册细分（含需平台）："
              f"仅 stage-0 {tiers.get(TIER_STAGE0, 0)}"
              f" | 已引用未差分 {tiers.get(TIER_QLMC, 0) + tiers.get(TIER_OTHER, 0)}"
              f" | 无代码引用 {tiers.get(TIER_NONE, 0)}"
              f"（其中无 fn main 的依赖模块 {len(root_helpers)} 个）")
    print()

    none_rows = [r[0] for r in rows if r[1] == TIER_NONE]
    stage0_rows = [r[0] for r in rows if r[1] == TIER_STAGE0]
    undiff_rows = [r[0] for r in rows if r[1] in (TIER_QLMC, TIER_OTHER)]

    level = "INFO" if report else ("FAIL" if strict else "WARN")
    _print_group("无引用（等于不存在）", none_rows, max_list,
                 "FAIL" if not report else "INFO")
    _print_group("仅 stage-0 引用（qlmc 盲区）", stage0_rows, max_list, level)
    _print_group("已引用但未差分（qlmc 单侧/非门禁）", undiff_rows, max_list, level)
    print()

    print("-" * 72)
    if report:
        print(f"REPORT：只报分布不判红（差分 {diff_n}/{exec_n}）")
        if exec_n - diff_n:
            print(f"注意：--strict 下这 {exec_n - diff_n} 个夹具会判红；"
                  "--report 只暴露分布，不阻断 CI。")
        return 0
    blocking = bool(none_rows) or bool(strict and (stage0_rows or undiff_rows))
    if blocking:
        if strict:
            print(f"FAIL：--strict 下 {exec_n - diff_n} 个夹具未达差分档"
                  f"（差分 {diff_n}/{exec_n}）")
        else:
            print(f"FAIL：{len(none_rows)} 个夹具未进任何门禁")
        return 1
    print("PASS：每个可执行夹具都至少被一个差分门禁引用"
          + ("（--strict 通过）" if strict else ""))
    if stage0_rows or undiff_rows:
        print(f"提示：有 {len(stage0_rows) + len(undiff_rows)} 条 WARN，"
              "注册完可以开 --strict 收紧")
    return 0


def self_test():
    """门禁自己也要被门禁：伪造注册状态，判定必须逐档正确。"""
    print("=== check_cases 自测（伪造夹具注册）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    corpus = {
        "tests/qlmc_test.py": 'CASES = [\n'
                              '    ("diff_case", "tests/diff_case.qma"),\n'
                              ']\n',
        "tests/elf_diff.py": "# 用例表从 CASES 派生\n",
        "tests/run_win_tests.py": (
            "def main():\n"
            "    case_selfcheck(\"s0\", \"tests/s0.qma\")\n"
            "    case_selfcheck_to(\"s0to\", \"tests/s0to.qma\", 5)\n"
            "    case_output(\"s0out\", \"tests/s0out.qma\", [])\n"
            "    build(os.path.join(ROOT, \"tests\", \"build0.qma\"), \"out.exe\")\n"
            "    # 注释里的 tests/comment_only.qma 不算引用\n"
            "\n"
            "def case_qlmc_aggeq():\n"
            "    src = os.path.join(ROOT, \"tests\", \"qlmc_only.qma\")\n"
            "\n"
            "def _build_with_qlmc(src, out):\n"
            "    pass\n"
        ),
        "tests/run_native_tests.sh": "build tests/shell0.qma\n",
        "tests/run_tests.sh": "",
        "tests/other_tool.py": 'PATHS = ["tests/other.qma"]\n',
    }
    fixtures = [
        ("tests/diff_case.qma", "fn main() { }\n"),
        ("tests/s0.qma", "fn main() { }\n"),
        ("tests/s0to.qma", "fn main() { }\n"),
        ("tests/s0out.qma", "fn main() { }\n"),
        ("tests/build0.qma", "fn main() { }\n"),
        ("tests/shell0.qma", "fn main() { }\n"),
        ("tests/qlmc_only.qma", "fn main() { }\n"),
        ("tests/other.qma", "fn main() { }\n"),
        ("tests/comment_only.qma", "fn main() { }\n"),
        ("tests/orphan.qma", "fn main() { }\n"),
        ("tests/helper.qma", "fn util() { }\n"),
        ("tests/helper_main.qma", "fn main() { }\n"),
    ]

    refs, _cases = _collect_refs(corpus)
    fails, warns, helpers, rows = judge(fixtures, refs)
    by = {r[0]: r for r in rows}

    expect("CASES 命中 = 差分档",
           by["tests/diff_case.qma"][1] == TIER_DIFF, by["tests/diff_case.qma"])
    expect("case_selfcheck-only 不得记差分",
           by["tests/s0.qma"][1] == TIER_STAGE0
           and "diff" not in {t for _g, t, _l, _d in refs["tests/s0.qma"]},
           by["tests/s0.qma"])
    expect("case_selfcheck_to-only 不得记差分",
           by["tests/s0to.qma"][1] == TIER_STAGE0, by["tests/s0to.qma"])
    expect("case_output-only 不得记差分",
           by["tests/s0out.qma"][1] == TIER_STAGE0, by["tests/s0out.qma"])
    expect("build-only 不得记差分",
           by["tests/build0.qma"][1] == TIER_STAGE0, by["tests/build0.qma"])
    expect("stage-0 shell 档", by["tests/shell0.qma"][1] == TIER_STAGE0,
           by["tests/shell0.qma"])
    expect("qlmc 单侧 = 已引用未差分",
           by["tests/qlmc_only.qma"][1] == TIER_QLMC, by["tests/qlmc_only.qma"])
    expect("非门禁脚本 = 已引用未差分",
           by["tests/other.qma"][1] == TIER_OTHER, by["tests/other.qma"])
    expect("注释里的路径不算引用",
           by["tests/comment_only.qma"][1] == TIER_NONE
           and any("comment_only" in f for f in fails),
           by["tests/comment_only.qma"])
    expect("零引用 FAIL", any("orphan" in f for f in fails), fails)
    expect("依赖模块放行", helpers == ["tests/helper.qma"], helpers)

    # HELPER_OK 自检：登记成辅助模块、却有 fn main → FAIL
    saved = set(HELPER_OK)
    HELPER_OK.add("helper_main")
    try:
        f2, _, _, _ = judge([("tests/helper_main.qma", "fn main() { }\n")], {})
    finally:
        HELPER_OK.clear()
        HELPER_OK.update(saved)
    expect("HELPER_OK 自检", any("HELPER_OK" in x for x in f2), f2)

    # 删掉唯一的 case_selfcheck 引用后，同一夹具必须变成零引用 FAIL。
    corpus2 = dict(corpus)
    corpus2["tests/run_win_tests.py"] = (
        "def main():\n"
        "    # case_selfcheck(\"s0\", \"tests/s0.qma\")  —— 伪造删除\n"
        "    pass\n")
    refs2, _ = _collect_refs(corpus2)
    f3, w3, _, _ = judge([("tests/s0.qma", "fn main() { }\n")], refs2)
    expect("删掉伪造引用后必须判零引用", bool(f3) and not w3, f"fails={f3} warns={w3}")

    # --strict 语义：只有 WARN 时，strict 也必须判红；--report 不红。
    f4, w4, _, _ = judge([("tests/s0.qma", "fn main() { }\n")], refs)
    expect("strict 下 stage-0 判红",
           not f4 and bool(w4) and exit_code(f4, w4, True, False) == 1,
           f"fails={f4} warns={w4}")
    expect("--report 永远不判红",
           exit_code(f4, w4, True, True) == 0, f4)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--strict", action="store_true",
                    help="把 stage-0 / 已引用未差分 / 零引用都升级成失败")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="逐夹具列出档位与被谁引用")
    ap.add_argument("--report", action="store_true",
                    help="只报分布，不判红（纳入根 tests 后给 CI 用的过渡档）")
    ap.add_argument("--max-list", type=int, default=20,
                    help="失败清单每组最多列几项（默认 20；-v 全量）")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造注册状态，验证判定逻辑")
    a = ap.parse_args()

    if a.self_test:
        return self_test()

    fixture_files = _fixture_files()
    if not fixture_files:
        sys.stderr.write("FAIL：tests/ 下没有任何 .qma 夹具\n")
        return 1

    corpus = {}
    for name in sorted(os.listdir(ROOT_TESTS_DIR)):
        if not name.endswith((".py", ".sh")):
            continue
        rel = "tests/" + name
        corpus[rel] = _read(os.path.join(ROOT_TESTS_DIR, name))

    try:
        refs, _cases = _collect_refs(corpus)
    except (ScanError, SyntaxError) as exc:
        sys.stderr.write(f"FAIL：门禁文件解析失败：{exc}\n")
        return 1

    fixtures = [(rel, _read(path)) for rel, path in fixture_files]
    fails, warns, helpers, rows = judge(fixtures, refs)

    max_list = 10 ** 9 if a.verbose else a.max_list
    return _report(rows, helpers, refs, a.strict, a.report, a.verbose, max_list)


if __name__ == "__main__":
    sys.exit(main())
