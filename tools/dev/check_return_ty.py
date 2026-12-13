#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`return expr` 返回类型检查的**非退出式 collector**（v5.22 第一步）。

为什么要 collector 而不是直接开门禁：仓库里可能躺着"依赖返回类型不检查"
的代码。先扫出**会红的清单**（含数量），再决定修不修、怎么修；不要一边
实现一边猜（`docs/11-agent-rules.md` R2：编译器核心改动拆到"一次一个
可验证动作"）。

做法（方案 A：复用 stage-0 降级，不自己写类型推断）
-------------------------------------------------
`_ty_of_expr` 在 Python 侧没有对应物（它只在自举编译器
`bootstrap/qlmc/qlmc.qma` 里、且需要 `FnCtx`）。所以这里**不重写推断**，
而是复用 stage-0 的降级结果——与 `check_type_annot.py` 完全同源的口径：

1. `qlm_dbinfo.load_program_dbg`：给每个语句追加 `("__line__", n)` 尾部
   元素（这是编译器自带的调试行号钩子，装了再卸，不改 parser 文件）。
2. `qlm_native.lower_and_optimize(..., prog=..., keep_all=True)`：跑到
   **降级**为止，不发射、不优化（`keep_all` 跳过全局 DCE，否则没被调用
   的函数根本不会降级，返回语句就漏了）。
3. 只在本进程内**包一层** `Lower._stmt` / `Lower.eval`（monkey-patch，
   不改编译器源码、不加检查到编译器），在每次 `return expr` 求值后拿到
   该表达式的**降级后值** `spec`；再用编译器自己的
   `Lower._actual_annot_kind` / `Lower._annot_kind_of` /
   `Lower._annot_compatible` 判兼容。

因此判据与编译器 `_check_type_annot` **同源**（不是另写一份），放行表
逐条复用：
  * 任意整数宽度 ↔ int（窄整数存储点截断）
  * int → f64（v4.246 强制）
  * int ↔ bool（0/1 当 bool 的既成写法）
  * 具体 struct/enum → 接口（v1.81 隐式装箱）
  * 容器（vec/map/slice/chan/rc）只比**类别**，不查元素类型
  * 定长数组额外比元素类别（v5.9），长度不比
  * `&T`（ref）与 `closure`：不查
  * 注解为 void：一律放行（放行表原文如此）
能确定才报、不确定放行（`_actual_annot_kind` 落回 "int" 的形态照旧比，
这是既有口径）。

三类结果分开统计（性质不同，不能混在一起看）
-------------------------------------------------
* `mismatch`：`return expr` 的表达式类型与声明返回类型不兼容
  （已排除聚合/切片/定长数组——那几类 stage-0 降级时本来就抛
  SyntaxError，见 `lower_stmt` 的 return 分支，不会走到这里）。
* `bare`：`return;`（无值）落在非 void 函数里。`-> void` 里放行。
* `fallthrough`：非 void 函数**结尾没有 return**（AST 静态分析；`if/else`
  两臂都 return、`match` 全臂 return、`while true` 且无本层 break 视为
  终止）。这是**另一个问题**，单独列，不算进 mismatch。

用法：
    python tools/dev/check_return_ty.py                 # 全仓扫描
    python tools/dev/check_return_ty.py --only std      # 只看某目录/子串
    python tools/dev/check_return_ty.py --jobs 8
    python tools/dev/check_return_ty.py --self          # 连 bootstrap/qlmc/qlmc.qma
    python tools/dev/check_return_ty.py --self-test     # 伪造样本，验证 collector 真会报
    python tools/dev/check_return_ty.py --json out.json # 落完整清单

退出码：默认 0（纯报告）；`--fail` 时有 mismatch 才 1（bare/fallthrough
不算——它们性质不同，由人决定）。
"""
import argparse
import json
import multiprocessing
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STAGE0 = os.path.join(ROOT, "tools", "stage0")
SKIP_DIRS = ("archive", "build", ".git", "__pycache__")
# 负向夹具本来就该编不过；与 check_type_annot.py 同口径不参与统计。
SKIP_PREFIXES = ("tests/bad/",)
# v5.23：**单列排除 qlmc 专用的 RET0 夹具**（不是 tests/bad/ 那种通用负向夹具）。
# 文件第一行自己写着 "qlmc-specific RET0 semantics; stage-0 has a pre-existing
# bare-return mismatch"：qlmc 对纯单 int 自递归函数把裸/隐式返回重写成"返回
# 累加器"（04-compiler.md §6.6），而 stage-0 没有这套变换。`tests/test_qlmc_tail.py`
# 明确要求 **stage-0 不编译也不校验** 它，qlmc 则必须继续编译（RET0 语义回归）。
# 所以它既不是"该修的真实缺陷"，也不能当"两侧都该拒绝"的负向夹具 —— 从
# collector 的分母里拿掉，避免用一条错误的判据去逼编译器删掉 qlmc 的优化。
SKIP_FILES = {"tests/s_tail_ret0.qma"}
# 自举源默认不扫（冷编量级），与 check_type_annot.py 同口径。
SELF_SRC = "bootstrap/qlmc/qlmc.qma"

# 目录分桶（报告要求按 std/tests/bench/bootstrap/其他 分开）
BUCKETS = ("std/", "tests/", "bench/", "bootstrap/", "examples/",
           "tools/", "fixtures/")


# ---------------------------------------------------------------------------
# 文件收集
# ---------------------------------------------------------------------------

def collect(include_self=False, only=None, include_bad=False):
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel = os.path.relpath(dirpath, ROOT)
        parts = rel.split(os.sep)
        if any(p in SKIP_DIRS for p in parts):
            dirnames[:] = []
            continue
        dirnames.sort()
        for fn in sorted(filenames):
            if not fn.endswith(".qma"):
                continue
            relp = os.path.relpath(os.path.join(dirpath, fn), ROOT).replace(os.sep, "/")
            if not include_bad and any(relp.startswith(p) for p in SKIP_PREFIXES):
                continue
            if relp in SKIP_FILES:
                continue
            if not include_self and relp == SELF_SRC:
                continue
            if only and only not in relp:
                continue
            out.append(relp)
    return out


def bucket_of(relp):
    for b in BUCKETS:
        if relp.startswith(b):
            return b
    return "其他"


# ---------------------------------------------------------------------------
# AST 静态分析：非 void 函数结尾会不会"掉出去"（缺返回）
# ---------------------------------------------------------------------------

def _line_of(stmt):
    """语句元组末尾的 ("__line__", n)（load_program_dbg 的钩子）→ 行号。"""
    if isinstance(stmt, tuple) and stmt:
        m = stmt[-1]
        if isinstance(m, tuple) and len(m) == 2 and m[0] == "__line__":
            return m[1]
    return 0


def _is_true_lit(e):
    return (isinstance(e, tuple) and len(e) >= 2 and e[0] in ("bool", "num")
            and e[1] in (True, 1))


def _has_break(stmts):
    """本层循环体内有没有 break（不进内层循环——那里的 break 属于内层）。"""
    for s in stmts or ():
        if not (isinstance(s, tuple) and s):
            continue
        k = s[0]
        if k == "break":
            return True
        if k == "if":
            if _has_break(s[2]) or _has_break(s[3] if len(s) > 3 else None):
                return True
        elif k == "match_stmt":      # ("match_stmt", ("match", scrut, arms), line)
            for _pat, body in s[1][2]:
                if body[0] == "block" and _has_break(body[1]):
                    return True
        elif k in ("for", "parfor", "foreach", "while"):
            continue          # 内层循环：break 归它
        elif k == "annot":
            if _has_break([s[2]]):
                return True
    return False


def _terminates(stmts):
    """这段语句序列是否**一定**不会落到末尾（保守：拿不准就说会掉）。"""
    if not stmts:
        return False
    last = stmts[-1]
    if not (isinstance(last, tuple) and last):
        return False
    k = last[0]
    if k == "return":
        return True
    if k == "if":
        els = last[3] if len(last) > 3 else None
        return (els is not None and _terminates(last[2]) and _terminates(els))
    if k == "match_stmt":         # ("match_stmt", ("match", scrut, arms), line)
        arms = last[1][2]
        return bool(arms) and all(
            body[0] == "block" and _terminates(body[1]) for _pat, body in arms)
    if k == "while":
        cond = last[1]
        return _is_true_lit(cond) and not _has_break(last[2])
    if k == "annot":
        return _terminates([last[2]])
    if k == "block":
        return _terminates(last[1])
    return False


def missing_returns(fns_ast, names):
    """非 void 且可能掉出函数体的函数 -> [(fn, 声明返回类型文本, 行号)]。"""
    out = []
    for f in fns_ast:
        if f.get("name") not in names or f.get("body") is None:
            continue
        ret = f.get("ret") or ("named", "void")
        if ret == ("named", "void"):
            continue
        if _terminates(f.get("body")):
            continue
        line = _line_of(f["body"][0]) if f.get("body") else 0
        out.append((f["name"], _ret_text(ret), line))
    return out


def _ret_text(ty):
    """返回类型元组 -> 源码写法（与 Lower._annot_type_text 同形，但本文件
    不依赖 Lower 实例，供 AST 分析用）。"""
    if not isinstance(ty, tuple) or not ty:
        return str(ty)
    k = ty[0]
    if k == "named":
        return ty[1]
    if k == "vec":
        return "vec[" + _ret_text(ty[1]) + "]"
    if k == "slice":
        return "[]" + _ret_text(ty[1])
    if k == "array":
        return f"[{ty[1]}]" + _ret_text(ty[2])
    if k == "chan":
        return "chan[" + _ret_text(ty[1]) + "]"
    if k == "rc":
        return "rc[" + _ret_text(ty[1]) + "]"
    if k == "map":
        return "map[" + _ret_text(ty[1]) + "]" + _ret_text(ty[2])
    if k == "ref":
        return "&" + _ret_text(ty[1])
    return str(ty)


# ---------------------------------------------------------------------------
# 降级期采集（monkey-patch，只在本进程生效）
# ---------------------------------------------------------------------------

_W = {"qn": None, "qd": None, "rec": [], "cnt": {}, "unres": []}
MAX_UNRES = 50          # 只留前 N 个"拿不到类型"的样本，够报告用


def _bump(fname, value=0, bare=0):
    """按函数名累计"检查了多少处 return"（覆盖率的分子）。"""
    n = _W["cnt"].get(fname, (0, 0))
    _W["cnt"][fname] = (n[0] + value, n[1] + bare)


def _install_patch(qn):
    """包一层 Lower._stmt / Lower.eval：拿到每个 return 表达式的降级值。

    v5.23：编译器两侧都落地了 `_check_return_ty` / `_check_missing_return`
    （失配即 SyntaxError，编译失败）。collector 的职责恰恰是**在编译失败之前
    把清单报出来**（含伪造样本自测），所以这里把这两个方法在**本进程内**
    替换成 no-op，再由 `stmt_` 用同一张放行表自己判定 —— 判据仍与编译器
    同源（`_annot_kind_of` / `_actual_annot_kind` / `_annot_compatible`），
    但失败方式是"记录"而不是"中止"。

    早期版本在这里绕过 `lower_foreach` / `lower_simd_for` / `lower_for` 的
    定长解包缺陷；v5.23 编译器已把消费端改成索引访问，绕过层删除，让
    collector 直接跑真实路径（`--dbg-info` 回归见 tests/dbg_test.py）。
    """
    orig_stmt = qn.Lower._stmt
    orig_eval = qn.Lower.eval
    # 编译器检查 -> no-op（只在本进程；不改源码）
    qn.Lower._check_return_ty = lambda self, *a, **k: None
    qn.Lower._check_missing_return = lambda self, *a, **k: None

    def eval_(self, e, fn, env):
        v = orig_eval(self, e, fn, env)
        # 只记 return 语句直接求值的那一个表达式（s[1] is e），不建表。
        if getattr(self, "_ret_probe_expr", None) is e:
            self._ret_probe_spec = v
        return v

    def stmt_(self, s, fn, env):
        if not (isinstance(s, tuple) and s and s[0] == "return"):
            return orig_stmt(self, s, fn, env)
        expr = s[1] if len(s) > 1 else None
        line = _line_of(s)
        fname = getattr(fn, "name", "?")
        ret = getattr(self, "fn_ret", ("named", "void"))
        ak, atext, aex = self._annot_kind_of(ret)
        if expr is None:
            _bump(fname, bare=1)
            # `return;`：void 放行，非 void 单独记（性质与类型不匹配不同）
            if ak not in (None, "void"):
                _W["rec"].append(("bare", fname, line, atext, "void"))
            return orig_stmt(self, s, fn, env)
        self._ret_probe_expr = expr
        self._ret_probe_spec = None
        try:
            r = orig_stmt(self, s, fn, env)
        finally:
            spec = getattr(self, "_ret_probe_spec", None)
            self._ret_probe_expr = None
        _bump(fname, value=1)
        if spec is None:
            # 拿不到降级值（少见）：放行，但要计数——否则"覆盖率"是假的。
            if len(_W["unres"]) < MAX_UNRES:
                _W["unres"].append((fname, line))
            return r
        # 比的是**降级后值的标签**，与 `_check_type_annot` 同一口径。
        vk, vtext, vex = self._actual_annot_kind(expr, spec, fn)
        if not self._annot_compatible(ak, aex, vk, vex):
            _W["rec"].append(("mismatch", fname, line, atext, vtext))
        return r

    qn.Lower.eval = eval_
    qn.Lower._stmt = stmt_


def _worker_init():
    sys.path.insert(0, STAGE0)
    import qlm            # noqa: F401
    import qlm_dbinfo as qd
    import qlm_native as qn
    import qlm_opt
    # 降级里会顺手跑"可疑死循环"体检并打印 warning：与本次检查无关，静音
    # （只在 collector 进程内，不改编译器）。
    qlm_opt.check_suspicious_loops = lambda _fns: None
    _W.update(qn=qn, qd=qd, rec=[])
    _install_patch(qn)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def scan_one(relp):
    """扫一个 .qma -> (relp, recs, fall, note, stats)。

    recs/fall 已按本文件过滤；stats = (带值 return 数, 无值 return 数,
    拿不到类型的样本)——后两项让"覆盖率"可见，不是只看红的。"""
    qn, qd = _W["qn"], _W["qd"]
    _W["rec"] = []
    path = os.path.join(ROOT, relp)
    try:
        text = _read(path)
    except OSError as exc:
        return relp, [], [], f"读取失败：{exc}", (0, 0, [])
    prog = None
    try:
        prog = qd.load_program_dbg(path)
    except SyntaxError as exc:
        return relp, [], [], _short(exc), (0, 0, [])
    except Exception as exc:                       # noqa: BLE001
        return relp, [], [], f"加载异常：{type(exc).__name__}: {exc}", (0, 0, [])
    names = set(prog["main_fns"])
    fall = missing_returns(prog["fns_ast"], names)
    # @ffi / "只在 Windows PE 后端实现"这类**平台门禁**在 Lower.run 里按
    # platform 拦（而且可能出现在 import 进来的库里，本文件看不到 @ffi 时
    # 也会踩）。我们不发射，平台只影响能不能跑到降级——先按文本猜，失败就
    # 换另一个平台再试一次（与 check_type_annot.py 换 --target 同源）。
    pref = "windows" if "@ffi(" in text else "linux"
    attempts = [pref, "linux" if pref == "windows" else "windows"]
    low = None
    first_err = ""
    for plat in attempts:
        _W["rec"] = []
        _W["cnt"] = {}
        _W["unres"] = []
        try:
            _fns, low, _cfg = qn.lower_and_optimize(
                path, optimize=False, keep_all=True, platform=plat, prog=prog)
            first_err = ""
            break
        except SyntaxError as exc:
            first_err = first_err or _short(exc)
            low = None
        except RecursionError as exc:
            first_err = first_err or f"递归过深：{exc}"
            low = None
        except Exception as exc:                   # noqa: BLE001
            first_err = first_err or f"降级异常：{type(exc).__name__}: {exc}"
            low = None
    note = "" if low is not None else first_err
    # 归属：只留本文件定义的函数（import 进来的库函数不算，否则重复计）。
    # lambda 体（__lam_N）按 owner 归到父函数——只有父函数在本文件才算。
    owner = getattr(low, "fn_owner", {}) if low is not None else {}
    keep = names
    recs = []
    if low is None:
        # 降级没跑完：半途的记录不可信，一律不判（只记 skip note）。
        return relp, [], fall, note, (0, 0, [])
    for kind, fname, line, decl, actual in _W["rec"]:
        if fname in keep:
            recs.append((kind, fname, line, decl, actual))
        elif fname.startswith("__lam_") and owner.get(fname) in keep:
            recs.append((kind, fname, line, decl, actual))
    # 覆盖率：只统计本文件定义的函数（import 进来的不算）
    n_val = sum(_W["cnt"].get(n, (0, 0))[0] for n in keep)
    n_bare = sum(_W["cnt"].get(n, (0, 0))[1] for n in keep)
    unres = [u for u in _W["unres"] if u[0] in keep]
    return relp, recs, fall, note, (n_val, n_bare, unres)


def _short(exc):
    s = " ".join(str(exc).split())
    return s[:150]


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------

def summarize(results):
    """返回 (mismatch, bare, fallthrough, 有 mismatch 的文件数, 有问题的文件集合)。"""
    mm = bare = fall = files = 0
    hit_files = set()
    for relp, recs, falls, _note, _st in results:
        n_mm = sum(1 for r in recs if r[0] == "mismatch")
        n_bare = len(recs) - n_mm
        mm += n_mm
        bare += n_bare
        fall += len(falls)
        if n_mm:
            files += 1
        if recs or falls:
            hit_files.add(relp)
    return mm, bare, fall, files, hit_files


def _print_report(results, as_json=None, top=10):
    mm, bare, fall, files, _hit = summarize(results)
    per_bucket = {}
    for relp, recs, falls, _note, _st in results:
        b = bucket_of(relp)
        d = per_bucket.setdefault(b, {"mm": 0, "bare": 0, "fall": 0,
                                      "files": set(), "hit_files": set()})
        n_mm = sum(1 for r in recs if r[0] == "mismatch")
        d["mm"] += n_mm
        d["bare"] += len(recs) - n_mm
        d["fall"] += len(falls)
        if n_mm:
            d["files"].add(relp)
        if recs or falls:
            d["hit_files"].add(relp)

    skips = [(relp, note) for relp, _r, _f, note, _s in results if note]
    n_val = sum(st[0] for *_x, st in results)
    n_bare_seen = sum(st[1] for *_x, st in results)
    unresolved = [(relp, fn, ln) for relp, _r, _f, _n, st in results
                  for fn, ln in st[2]]
    print(f"扫描 {len(results)} 个 .qma（排除 archive/ build/ tests/bad/ "
          f"{', '.join(sorted(SKIP_FILES))}"
          + ("" if any(r == SELF_SRC for r, *_ in results) else " " + SELF_SRC)
          + f"）；成功降级 {len(results) - len(skips)} 个")
    print(f"共检查 {n_val} 处 `return expr` + {n_bare_seen} 处 `return;`"
          f"（{n_val + n_bare_seen} 处 return；拿不到类型的 {len(unresolved)} 处放行）")
    if unresolved:
        for relp, fn, ln in unresolved[:5]:
            print(f"  [放行] {relp}:{ln}: {fn}（降级值缺失，按 int 兜底）")

    print("\n== 按目录 ==")
    print(f"{'目录':<12}{'mismatch':>10}{'文件':>8}{'return;':>10}{'缺返回':>8}")
    for b in sorted(per_bucket, key=lambda x: (BUCKETS.index(x) if x in BUCKETS
                                               else len(BUCKETS), x)):
        d = per_bucket[b]
        print(f"{b:<12}{d['mm']:>10}{len(d['files']):>8}"
              f"{d['bare']:>10}{d['fall']:>8}")
    print(f"{'合计':<12}{mm:>10}{files:>8}{bare:>10}{fall:>8}")

    print("\n== 前 {} 处 mismatch（file:line: fn -> T, return 实际类型） ==".format(top))
    rows = []
    for relp, recs, _f, _n, _s in results:
        for kind, fname, line, decl, actual in recs:
            if kind == "mismatch":
                rows.append((relp, line, fname, decl, actual))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    if not rows:
        print("  （无）")
    for relp, line, fname, decl, actual in rows[:top]:
        print(f"  {relp}:{line}: {fname} -> {decl}, return 实际 {actual}")
    if len(rows) > top:
        print(f"  … 其余 {len(rows) - top} 处在 --json 清单里")

    print("\n== `return;`（无值）落在非 void 函数里 ==")
    bares = [(relp, line, fname, decl)
             for relp, recs, _f, _n, _s in results
             for kind, fname, line, decl, _a in recs if kind == "bare"]
    bares.sort()
    if not bares:
        print("  （无）")
    for relp, line, fname, decl in bares[:top]:
        print(f"  {relp}:{line}: {fname} -> {decl}, return;")
    if len(bares) > top:
        print(f"  … 其余 {len(bares) - top} 个在 --json 清单里")

    print("\n== 非 void 函数结尾没有 return（单独统计，不算进 mismatch） ==")
    falls = [(relp, line, fname, decl)
             for relp, _r, fs, _n, _s in results for fname, decl, line in fs]
    falls.sort()
    if not falls:
        print("  （无）")
    for relp, line, fname, decl in falls[:top]:
        print(f"  {relp}:{line}: {fname} -> {decl}")
    if len(falls) > top:
        print(f"  … 其余 {len(falls) - top} 个在 --json 清单里")

    if skips:
        print(f"\n== 降级失败（{len(skips)} 个，与返回类型无关，只记不判） ==")
        for relp, note in sorted(skips)[:top]:
            print(f"  [skip] {relp}: {note}")
        if len(skips) > top:
            print(f"  … 其余 {len(skips) - top} 个在 --json 清单里")

    if as_json:
        payload = {"checked_return_expr": n_val,
                   "checked_bare_return": n_bare_seen,
                   "unresolved": unresolved,
                   "mismatch": rows, "bare": bares, "fallthrough": falls,
                   "skips": sorted(skips),
                   "per_bucket": {k: {"mismatch": v["mm"],
                                      "files": sorted(v["files"]),
                                      "bare": v["bare"], "fallthrough": v["fall"]}
                                  for k, v in per_bucket.items()}}
        with open(as_json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        print(f"\n清单已写入 {as_json}")

    return mm


# ---------------------------------------------------------------------------
# 自测：伪造样本，验证 collector **真会报**（不是"以为在验 X，实际验了 Y"）
# ---------------------------------------------------------------------------

def self_test():
    import tempfile
    print("=== check_return_ty 自测（伪造返回类型违例）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    # 0) 纯函数：缺返回判定 / 分桶
    ret = ("return", ("num", 1), ("__line__", 3))
    if_only = ("if", ("num", 1), [ret], None, ("__line__", 2))
    if_else = ("if", ("num", 1), [ret], [ret], ("__line__", 2))
    expect("单 return 终止", _terminates([ret]), True)
    expect("if 无 else 会掉出去", not _terminates([if_only]),
           _terminates([if_only]))
    expect("if/else 两臂都 return 终止", _terminates([if_else]), True)
    expect("空函数体算掉出去", not _terminates([]), _terminates([]))
    # match 语句的真实形状是 ("match_stmt", ("match", scrut, arms), line)——
    # 内层 match 节点在 [1]，不是把 scrut/arms 展开在 [1]/[2]（踩过）。
    arm = ("block", [ret])
    mstmt = ("match_stmt", ("match", ("name", "k"),
                            [(("wild",), arm), (("wild",), arm)]), ("__line__", 5))
    expect("match 全臂 return 终止", _terminates([mstmt]), True)
    mstmt2 = ("match_stmt", ("match", ("name", "k"),
                             [(("wild",), ("block", []))]), ("__line__", 5))
    expect("match 有空臂会掉出去", not _terminates([mstmt2]),
           _terminates([mstmt2]))
    wt = ("while", ("bool", True), [ret], ("__line__", 1))
    expect("while true 无 break 终止", _terminates([wt]), True)
    wb = ("while", ("bool", True), [("break",)], ("__line__", 1))
    expect("while true 带 break 会掉出去", not _terminates([wb]),
           _terminates([wb]))
    expect("std 分桶", bucket_of("std/vec.qma") == "std/", bucket_of("std/vec.qma"))
    expect("顶层文件归其他", bucket_of("foo.qma") == "其他", bucket_of("foo.qma"))

    # v5.23：collector 的判据必须与**编译器**里那份同源（不是"看起来一样"）。
    # 编译器现在直接 import `qlm._ret_terminates`；这里逐形状比一遍，
    # 将来只改一侧会当场红。
    qn = _W["qn"]
    shapes = [("单 return", [ret]), ("if 无 else", [if_only]),
              ("if/else", [if_else]), ("match 全臂", [mstmt]),
              ("match 空臂", [mstmt2]), ("while true", [wt]),
              ("while true + break", [wb]), ("空体", [])]
    drift = [nm for nm, sh in shapes
             if bool(_terminates(sh)) != bool(qn._ret_terminates(sh))]
    expect("collector 与编译器缺返回判据逐形状一致",
           not drift, f"drift={drift}")

    cases = [
        # (标签, 源码, 期望 mismatch 数, 期望 bare 数, 期望 fallthrough 数)
        ("int <- str", 'fn main() {\n}\nfn f() -> int {\n    return "s"\n}\n', 1, 0, 0),
        ("str <- int", 'fn main() {\n}\nfn f() -> str {\n    return 1\n}\n', 1, 0, 0),
        ("int <- f64", 'fn main() {\n}\nfn f() -> int {\n    return 1.5\n}\n', 1, 0, 0),
        ("bool <- str", 'fn main() {\n}\nfn f() -> bool {\n    return "s"\n}\n', 1, 0, 0),
        ("f64 <- int 放行", 'fn main() {\n}\nfn f() -> f64 {\n    return 1\n}\n', 0, 0, 0),
        ("int <- bool 放行", 'fn main() {\n}\nfn f() -> int {\n    return true\n}\n', 0, 0, 0),
        ("u8 <- int 放行", 'fn main() {\n}\nfn f() -> u8 {\n    return 300\n}\n', 0, 0, 0),
        ("int <- int 放行", 'fn main() {\n}\nfn f() -> int {\n    return 1\n}\n', 0, 0, 0),
        ("void 空 return 放行", 'fn main() {\n}\nfn f() -> void {\n    return\n}\n', 0, 0, 0),
        ("非 void 的 return;", 'fn main() {\n}\nfn f() -> int {\n    return\n}\n', 0, 1, 0),
        ("缺返回", 'fn main() {\n}\nfn f() -> int {\n    if true {\n        return 1\n    }\n}\n', 0, 0, 1),
        # 下面三条钉住"不只是字面量"：变量 / 字段 / 二元都要能认出来
        ("int <- str 变量",
         'fn main() {\n}\nfn f() -> int {\n    let s = "hello"\n    return s\n}\n', 1, 0, 0),
        ("struct 字段：int <- str",
         'struct P { name: str, n: int }\nfn g(p: P) -> int {\n    return p.name\n}\n'
         'fn main() {\n}\n', 1, 0, 0),
        ("str <- 二元 int",
         'fn main() {\n}\nfn g(x: int) -> str {\n    return x * 2\n}\n', 1, 0, 0),
    ]
    with tempfile.TemporaryDirectory(prefix="ret_self_") as td:
        for tag, src, want_mm, want_bare, want_fall in cases:
            p = os.path.join(td, "t.qma")
            with open(p, "w", encoding="utf-8") as f:
                f.write(src)
            relp, recs, falls, note, _st = scan_one(os.path.relpath(p, ROOT)
                                               if p.startswith(ROOT) else p)
            n_mm = sum(1 for r in recs if r[0] == "mismatch")
            n_bare = len(recs) - n_mm
            got = (n_mm, n_bare, len(falls))
            expect(tag, got == (want_mm, want_bare, want_fall),
                   f"got {got} note={note} recs={recs}")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--only", default=None, help="只扫路径含该子串的文件")
    ap.add_argument("--self", action="store_true",
                    help="连 bootstrap/qlmc/qlmc.qma 一起扫（很慢）")
    ap.add_argument("--bad", action="store_true",
                    help="连 tests/bad/ 负向夹具一起扫（它们本来就该编不过）")
    ap.add_argument("--fail", action="store_true",
                    help="有 mismatch 时 rc=1")
    ap.add_argument("--json", default=None, help="把完整清单写成 JSON")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造返回类型违例，验证 collector 真会报出来")
    args = ap.parse_args()

    if args.self_test:
        _worker_init()          # 单进程内装好补丁，直接跑自测
        return self_test()

    items = collect(include_self=args.self, only=args.only,
                    include_bad=args.bad)
    if not items:
        print("没有匹配的 .qma")
        return 0
    print(f"扫描 {len(items)} 个 .qma（{args.jobs} 路并行，只降级不发射）…")
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(processes=args.jobs, initializer=_worker_init) as pool:
        results = pool.map(scan_one, items, chunksize=4)
    n_mm = _print_report(results, as_json=args.json)
    if args.fail and n_mm:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
