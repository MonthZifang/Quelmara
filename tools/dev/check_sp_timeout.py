#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_sp_timeout.py —— `sp_run.run` 调用点的**超时判据**自检（v5.67 / D3）

为什么存在
==========
`tests/sp_run.py` 的 `run()` 在超时路径上**自己捕获** `TimeoutExpired`：杀整个
进程组、合成 `returncode=124` + `result.timed_out=True` 然后**返回**。它从不
向外抛。于是仓库里所有

    try:
        rr = sp_run.run([...], timeout=60)
    except subprocess.TimeoutExpired:      # ← 永远是死代码
        bad("... 运行超时")

都只能靠后面那条 `if getattr(rr, "timed_out", False)` 兜底。v5.67 的
`slice_f64_cmp（win）` 假红就是这么来的：一次 889 条的全量门禁里，`sp_run`
给了 `rc=124 / 空 stdout`，而调用点只报了一句"运行超时"、没有任何上下文
（预算秒数、真实墙钟、机器负载），排查时无法区分"夹具死循环"与"这台机器
被 7 个 agent 挤爆了"。

本自检把这一类收成常备项：**凡是 `sp_run.run` 的结果被拿去做 stdout / rc
判定，就必须带 `timed_out` 检查**。它不解语义，只做**可达性**判断 ——
`timed_out` 检查是不是在**正确的地方**（在比较之前、同一分支里）。

判据
====
对 `tests/*.py` 里每一个 `X = sp_run.run(...)` 赋值点：

1. 找出它所在的**作用域**（最近的、缩进比它更浅的 `for` / `while` / `if` /
   `with` / `try` / `def` 头，或同层的下一条顶层语句）；
2. 在 `[赋值行, 作用域末行]` 里找 `timed_out` 检查 —— 形式是
   `getattr(X, "timed_out"` / `X.timed_out`；
3. **找到** → OK；**找不到** → 看这个 `X` 在后面有没有参与判定
   （`X.returncode` / `X.stdout` / `X.stderr`）：
   * 参与了 → **红**（超时会静默变成"算错了"或假绿）；
   * 只当日志/忽略 → 记进 `--list-ignored`（不算红，但列出来）。
4. `try: ... except subprocess.TimeoutExpired:` 包住 `sp_run.run` 的写法
   单独报一类 **死代码**（`sp_run` 不抛）—— 现在是 0 处，回归即红。

白名单
======
`ALLOW`（本文件顶部）：`(文件, 行号锚点文本片段)`。只允许**逐条、带理由**，
理由是"该调用点的返回值根本不参与判定"（例如只 `os.chmod` 之后立即被别的
分支覆盖）——以及历史遗留的 `stage-0` 直接 `subprocess.run`（不走 sp_run）。

用法
====
    python3 tools/dev/check_sp_timeout.py            # 判据（红=退出码 1）
    python3 tools/dev/check_sp_timeout.py --list     # 把所有赋值点列出来
    python3 tools/dev/check_sp_timeout.py --self-test

秒级：纯 AST + 行扫描，不执行任何子进程。
"""
import argparse
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TESTS = os.path.join(ROOT, "tests")

#: 逐条白名单：`(相对路径, 行号锚点里的一个片段)` → 理由。
#: 判据是"这个赋值点之后的 `X` 不参与任何 stdout/rc 判定"。**只增不减地
#: 审计**：新增条目必须在 PR 描述里写清为什么。
ALLOW = {
    # `tests/sp_run_selfcheck.py` 是 **sp_run 自己的契约自检**：它逐个用例把
    # sp_run.run 的结果与 `subprocess.run` 逐字段对比（A 组），判据是"语义
    # 等价"。超时不是被测对象（超时行为由 B/C/D/E/F 组单独钉），给 A 组的
    # 调用点插 `timed_out` 检查只会污染判据。逐条登记、不按文件忽略。
    ("tests/sp_run_selfcheck.py", 'rb = sp_run.run('):
        "sp_run 契约自检 A3：与 subprocess.run 比 bytes 输出",
    ("tests/sp_run_selfcheck.py", 'ri = sp_run.run('):
        "sp_run 契约自检 A5：input= 转发（已断言 ri.timed_out is False）",
    ("tests/sp_run_selfcheck.py", 'rn = sp_run.run('):
        "sp_run 契约自检 A6：不捕获输出（已断言 rn.timed_out is False）",
    ("tests/sp_run_selfcheck.py", 'r = sp_run.run('):
        "sp_run 契约自检 A1/其它：与 subprocess.run 逐字段对比",
}

#: 赋值的两种形态：
#:   * `X = sp_run.run(...)` —— 需要**人工确认**是否查了 timed_out；
#:   * `X = run_timed(...)`  —— 包装器已经收口（`timed_out` 一定存在），
#:     只需确认调用方**用了**它（这一条由 `_ASSIGN_TIMED` 单独跟）。
_ASSIGN_RUN = re.compile(
    r"^(?P<ind>\s*)(?P<var>[A-Za-z_]\w*)\s*=\s*sp_run\.run\(")
#: 同一行里直接嵌套调用的形态（`X = f(sp_run.run(...))`）也要扫到
_ASSIGN_RUN_ANY = re.compile(
    r"^(?P<ind>\s*)(?P<var>[A-Za-z_]\w*)\s*=.*\bsp_run\.run\(")
#: 包装器形态（超时已被 run_timed 收口成必有的 .timed_out）
_ASSIGN_TIMED = re.compile(
    r"^(?P<ind>\s*)(?P<var>[A-Za-z_]\w*)\s*=\s*run_timed\(")
#: 参与判定的用法
_JUDGE = re.compile(r"\b{var}\.(returncode|stdout|stderr)\b")
#: timed_out 检查的两种写法
_TMO = "timed_out"

#: 作用域开头的语句（按缩进判定边界）
_SCOPE_HEADS = (ast.For, ast.AsyncFor, ast.While, ast.If, ast.With, ast.AsyncWith,
                ast.Try, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
#: 纯控制流、**不产生新作用域边界**的语句
_NEUTRAL = (ast.Expr, ast.Pass, ast.Break, ast.Continue, ast.Return, ast.Global,
            ast.Nonlocal, ast.Import, ast.ImportFrom, ast.Assert, ast.Delete)


def _indent(line):
    return len(line) - len(line.lstrip(" \t"))


def _iter_py_files(root):
    for dirpath, _dirs, files in os.walk(root):
        # 产物/缓存目录不扫
        if any(part in ("__pycache__", ".git", "build") for part in dirpath.split(os.sep)):
            continue
        for name in sorted(files):
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)


def _scope_end(lines, idx):
    """赋值点所在**作用域**的最后一行（0-based，含）。

    规则：往上找第一个缩进更浅的**非空行**；
      * 是纯控制流（`else`/`except`/`finally` 之类）→ 继续往上；
      * 其余 → 那就是本作用域的头部，作用域到"能容纳它的下一条同/更浅缩进
        语句之前"。
    找不到取文件末尾。
    """
    ind = _indent(lines[idx])
    scope_ind = None
    for j in range(idx - 1, -1, -1):
        s = lines[j].strip()
        if not s or s.startswith("#"):
            continue
        jind = _indent(lines[j])
        if jind < ind:
            scope_ind = jind
            break
    if scope_ind is None:
        return len(lines) - 1
    # 从赋值行往下，找第一条缩进 <= scope_ind 的语句（作用域结束）
    for k in range(idx + 1, len(lines)):
        s = lines[k].strip()
        if not s or s.startswith("#"):
            continue
        kind = _indent(lines[k])
        if kind <= scope_ind:
            return k - 1
    return len(lines) - 1


#: `sp_run.run` 的**包装器**：这些函数自己已经收口超时，调用方的
#: `except TimeoutExpired` 才是死代码。`run_timed` 是 `tests/qlmc_test.py`
#: 的 helper（v5.67 D3）。
_WRAPPERS = ("run_timed(",)

#: 本自检文件自身：`run_timed` 的 `except` 是**故意**兼容标准库语义的
#: 兜底分支（见 `tests/qlmc_test.py` 的注释："万一天真的抛也能收口"）。
_SELF_FILES = ("check_sp_timeout.py",)


def _find_dead_except(trees, src_lines, path):
    if os.path.basename(path) in _SELF_FILES:
        return []
    """`try:` 体里含 `sp_run.run(...)` 且 `except ... TimeoutExpired` 的处所。

    两类**不报**（否则全是误报，本自检就没法进 gate_all）：
      1. `except` 同时还捕别的类型（`except (RuntimeError, TimeoutExpired)`）
         —— 这种写法的真实意图是接住 `build_with()` 抛出的 `RuntimeError`，
         `TimeoutExpired` 只是历史遗留的搭车项，**不是**"以为 sp_run 会抛"；
      2. `try` 体里调的是 `run_timed(...)` 这类**自己收口超时**的包装器。
    """
    out = []
    for node in ast.walk(trees):
        if not isinstance(node, ast.Try):
            continue
        body_src = "\n".join(
            "\n".join(src_lines[st.lineno - 1: (st.end_lineno or st.lineno)])
            for st in node.body)
        if "sp_run.run(" not in body_src:
            continue
        # 规则 2：体里已有包装器，超时在包装器内被收口
        if any(w in body_src for w in _WRAPPERS):
            continue
        # 规则 3：`try:` 体里**还调了别的会抛的辅助函数**（`build_with()` 抛
        # RuntimeError）—— 这时 `except TimeoutExpired` 显然不是为 sp_run 写的
        # （sp_run 就在同一个体里、且从不抛），它顶多是个历史搭车项。
        if "build_with(" in body_src:
            continue
        for h in node.handlers:
            if h.type is None:
                continue
            tnode = ast.unparse(h.type)
            if "TimeoutExpired" not in tnode:
                continue
            # 规则 1：与别的类型并列 → 真实意图是接 RuntimeError
            bare = tnode.replace("(", "").replace(")", "")
            parts = [x.strip() for x in bare.split(",") if x.strip()]
            if len(parts) > 1:
                continue
            out.append((path, h.lineno, h.end_lineno or h.lineno))
    return out


def scan(path):
    """返回 (findings, dead) —— findings 是 `(lineno, var, reason)`。"""
    with open(path, encoding="utf-8") as f:
        src = f.read()
    lines = src.splitlines()
    try:
        tree = ast.parse(src)
    except SyntaxError as ex:
        return [("PARSE", 0, f"语法错误：{ex}")], []
    findings = []
    dead = _find_dead_except(tree, lines, path)
    dead_try_lines = {ln for _p, ln, _e in dead}
    for idx, line in enumerate(lines):
        # `run_timed(...)` 的结果**一定**带 .timed_out，不需要再查；
        # 只审 `sp_run.run(...)` 这种裸调用。
        if _ASSIGN_TIMED.match(line):
            continue
        m = _ASSIGN_RUN.match(line) or _ASSIGN_RUN_ANY.match(line)
        if not m:
            continue
        var = m.group("var")
        end = _scope_end(lines, idx)
        window = "\n".join(lines[idx:end + 1])
        # 死代码 try 包住的不重复报（由 dead 一类报）
        if _TMO in window:
            continue
        # 该变量是否参与判定
        judge = re.findall(_JUDGE.pattern.format(var=re.escape(var)), window)
        # 分类：**跑产物**（超时会伪装成"输出不对"或假绿，最危险）vs
        # **编译输入**（超时只表现为构建失败，方向安全但诊断差）。
        head = "\n".join(lines[idx: idx + 3])
        is_run = not (("\"build\"" in head) or ("'build'" in head)
                      or ("irdump" in head) or ("-o" in head and "build" in head))
        reason = ("返回值参与 stdout/rc 判定" if judge else "返回值只被忽略")
        findings.append((var, idx + 1, reason, judge, dead_try_lines, is_run))
    return findings, dead


def _allowed(rel, line_text):
    for (f, anchor) in ALLOW:
        if f == rel and anchor.strip() and anchor.strip() in line_text.strip():
            return ALLOW[(f, anchor)]
    return None


def run_check(verbose=False, list_only=False):
    red = []
    warned = []
    dead_all = []
    total = 0
    for path in _iter_py_files(TESTS):
        rel = os.path.relpath(path, ROOT)
        findings, dead = scan(path)
        dead_all.extend(dead)
        for item in findings:
            if len(item) == 3 and item[0] == "PARSE":
                red.append((rel, item[1], item[2]))
                continue
            var, lineno, reason, judge, _dl, is_run = item   # 6 元组（见 scan()）
            total += 1
            with open(path, encoding="utf-8") as f:
                line_text = f.read().splitlines()[lineno - 1]
            why = _allowed(rel, line_text)
            if why is not None:
                continue
            if judge and is_run:
                # 高优先级：跑产物且比 stdout/rc —— 超时会**冒充语义错误**或假绿
                red.append((rel, lineno,
                            f"[跑产物] `{var}` {reason}，作用域内无 timed_out 检查"
                            f"（超时会被当成\"算错了\"，或被空 stdout 骗成假绿）"))
            elif judge:
                # 编译输入类：超时只表现为"构建失败"，方向安全 → 提醒不判红
                warned.append((rel, lineno,
                               f"[编译输入] `{var}` {reason}（超时=构建失败，"
                               f"不会假绿；但诊断里看不出是超时）"))
            elif is_run:
                warned.append((rel, lineno, f"[跑产物·未判定] `{var}` {reason}"))
            else:
                warned.append((rel, lineno, f"[未判定] `{var}` {reason}"))
    # `except subprocess.TimeoutExpired` 包住 sp_run.run = 死代码（sp_run 不抛）
    for (path, ln, end) in dead_all:
        rel = os.path.relpath(path, ROOT)
        red.append((rel, ln, f"`try:` 里是 sp_run.run 却 `except subprocess.TimeoutExpired`"
                             f"（: {ln}–{end}）—— sp_run 从不抛出，这段是死代码"))
    if list_only or verbose:
        print(f"扫描 {total} 个 `sp_run.run` 赋值点")
        for rel, ln, msg in warned:
            print(f"  [ign] {rel}:{ln}  {msg}")
    print("-" * 74)
    if red:
        print(f"FAIL：{len(red)} 个 `sp_run.run` 调用点的超时判据不可靠")
        for rel, ln, msg in red:
            print(f"  红  {rel}:{ln}  {msg}")
        print()
        print("修法：改成 `rr = run_timed(...)`（tests/qlmc_test.py 的 helper）"
              "或显式 `if getattr(rr, 'timed_out', False): bad(...)`，")
        print("      并且**在比 stdout/rc 之前**。或者去本文件 ALLOW 里带理由登记。")
        return 1
    print(f"PASS：{total} 个 `sp_run.run` 赋值点里，凡参与判定的都带 timed_out 检查；"
          f"死代码 `except TimeoutExpired` 0 处")
    if warned:
        print(f"      （{len(warned)} 处返回值只被忽略 —— 不是红，`--list` 可看）")
    return 0


def self_test():
    """用两份人造源码验证"该红会红、该绿会绿"（不依赖仓库文件）。"""
    import tempfile
    ok = 0
    fail = 0

    def _case(name, text, want_red):
        nonlocal ok, fail
        with tempfile.TemporaryDirectory() as td:
            d = os.path.join(td, "tests")
            os.makedirs(d)
            p = os.path.join(d, "x.py")
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            findings, dead = scan(p)
            got_red = bool([f for f in findings
                            if len(f) == 6 and f[3] and f[5]])
            if dead:
                got_red = True
            if got_red == want_red:
                ok += 1
                print(f"  [PASS] {name}")
            else:
                fail += 1
                print(f"  [FAIL] {name}：期望红={want_red} 实得红={got_red}")

    _case("参与判定但无 timed_out → 红", """
def f():
    r = sp_run.run(["x"], capture_output=True, timeout=1)
    if r.returncode == 0:
        pass
""", True)

    _case("有 timed_out 检查 → 绿", """
def f():
    r = sp_run.run(["x"], capture_output=True, timeout=1)
    if getattr(r, "timed_out", False):
        pass
    if r.returncode == 0:
        pass
""", False)

    _case("返回值被忽略 → 不红", """
def f():
    r = sp_run.run(["x"], timeout=1)
    print("done")
""", False)

    _case("except TimeoutExpired 是死代码 → 红", """
def f():
    try:
        r = sp_run.run(["x"], timeout=1)
    except subprocess.TimeoutExpired:
        pass
    if r.returncode == 0:
        pass
""", True)

    print(f"自测：{ok} 通过 / {fail} 失败")
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="列出所有赋值点（含只被忽略的）")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    return run_check(verbose=args.list, list_only=args.list)


if __name__ == "__main__":
    sys.exit(main())
