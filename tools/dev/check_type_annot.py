#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`let x: T = init` 注解检查的**非退出式 collector**（v5.8）。

为什么要 collector 而不是直接开门禁：打开注解检查后，仓库里可能躺着
"依赖注解不检查"的代码。先扫出**会红的清单**（含数量），再决定修不修、
怎么修；不要一边实现一边猜。

做法：对每个 `.qma` 跑 stage-0 编译，但打开 `QLM_ANNOT_REPORT=1`——
`Lower._check_type_annot` 在这个模式下**只打印不失败**，一行一个：
    ANNOT-MISMATCH|<line>|<注解>|<实际>|<变量名>
所以一个文件能把**全部**违例都吐出来，而不是停在第一条。

口径与编译器完全同源（不是另写一份推断）：能确定才报、不确定放行；
合法隐式转换（整数宽度、int→f64、int↔bool、具体类型→接口）不算违例。

用法：
    python tools/dev/check_type_annot.py                # 全仓扫描（不含自举源）
    python tools/dev/check_type_annot.py --self         # 连 bootstrap/qlmc/qlmc.qma
    python tools/dev/check_type_annot.py --only std     # 只看某目录/子串
    python tools/dev/check_type_annot.py --jobs 8
    python tools/dev/check_type_annot.py --fail         # 有违例就 rc=1（门禁用）

退出码：默认 0（纯报告）；`--fail` 时有违例 1、否则 0。
"""
import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
SKIP_DIRS = ("archive", "build", ".git", "__pycache__")
ANNOT_RE = re.compile(r"ANNOT-MISMATCH\|(\d+)\|([^|]*)\|([^|]*)\|([^|]*)")


def parse_annot(text):
    """从编译器输出里抽出全部 ANNOT-MISMATCH 行（纯函数，自测直接喂文本）。"""
    hits = []
    for line in (text or "").splitlines():
        m = ANNOT_RE.search(line)
        if m:
            hits.append((int(m.group(1)), m.group(2), m.group(3), m.group(4)))
    return hits


def collect(include_self=False):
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
            p = os.path.join(dirpath, fn)
            relp = os.path.relpath(p, ROOT).replace(os.sep, "/")
            # 负向夹具本来就该编不过；它们不参与"会红多少"的统计。
            if relp.startswith("tests/bad/"):
                continue
            if not include_self and relp == "bootstrap/qlmc/qlmc.qma":
                continue
            out.append((relp, p))
    return out


def probe(item):
    relp, path = item
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        return relp, [], f"读取失败：{exc}"
    with tempfile.TemporaryDirectory(prefix="annot_") as td:
        # @ffi / @extern("C") 的文件只有 PE 后端能编（ELF 是静态可执行、
        # 没有动态链接器）。注解检查与后端无关，换 win 目标只是让它跑到
        # lowering，别在平台门禁提前失败。
        need_win = ("@ffi(" in text) or ('@extern("C")' in text)
        if "fn main" in text:
            cmd = [sys.executable, CLI, "build", path,
                   "--target", "win" if need_win else "native",
                   "-o", os.path.join(td, "a.out")]
        else:
            cmd = [sys.executable, CLI, "build", path, "--target", "win",
                   "--lib", "-o", os.path.join(td, "a.qla")]
        env = dict(os.environ, QLM_NO_CACHE="1", QLM_ANNOT_REPORT="1")
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                               timeout=900, env=env)
        except subprocess.TimeoutExpired:
            return relp, [], "编译超时"
    hits = parse_annot(r.stdout + "\n" + r.stderr)
    note = ""
    if r.returncode != 0 and not hits:
        # 编译失败但不是注解问题：与本次检查无关（平台/语法/其它门禁），
        # 只记下来，不当作"会红"。
        tail = [ln for ln in (r.stdout + r.stderr).splitlines()
                if ln.strip() and not ln.startswith("[qlm] config")]
        note = tail[-1][:120] if tail else f"rc={r.returncode}"
    return relp, hits, note


def summarize(results):
    """返回 (违例总数, 有违例的文件数)；`main` 与自测共用同一口径。"""
    total = files = 0
    for _relp, hits, _note in results:
        if hits:
            files += 1
            total += len(hits)
    return total, files


def self_test():
    """门禁自己也要被门禁：伪造一个注解违例，验证 collector 真会报出来。

    只读正则的测试不够 —— 真正的失效模式是"开关开了、编译器不打印"或
    "打印了但 collector 解析不到"。所以这里**真的编一个坏样本**（stage-0
    单文件，约 0.1 s），再编一个干净样本和一个无关编译错误作为反例。
    """
    print("=== check_type_annot 自测（伪造注解违例）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    # 1) 纯解析：两行违例 + 噪声行
    text = ("noise\n"
            "ANNOT-MISMATCH|2|int|str|x\n"
            "ANNOT-MISMATCH|7|f64|int|y\n")
    hits = parse_annot(text)
    expect("解析出两条违例", len(hits) == 2, hits)
    expect("行号/注解/实际/变量名逐字段正确",
           hits[0] == (2, "int", "str", "x") and hits[1] == (7, "f64", "int", "y"),
           hits)

    # 2) 真编一个坏样本：必须报出 1 条，且 --fail 语义会在它上面判红
    with tempfile.TemporaryDirectory(prefix="annot_self_") as td:
        bad_src = os.path.join(td, "bad.qma")
        with open(bad_src, "w", encoding="utf-8") as f:
            f.write('fn main() {\n    let x: int = "s"\n    print(x)\n}\n')
        relp, hits, _note = probe(("build/annot_self_bad.qma", bad_src))
        total, files = summarize([(relp, hits, _note)])
        expect("坏样本报出违例", len(hits) == 1, hits)
        expect("违例字段是 int/str/x",
               hits == [(2, "int", "str", "x")], hits)
        expect("summarize 计数为 1 处 / 1 文件", (total, files) == (1, 1),
               (total, files))
        expect("--fail 语义会判红", (1 if (total and True) else 0) == 1, total)

        # 3) 干净样本：不得报违例
        ok_src = os.path.join(td, "ok.qma")
        with open(ok_src, "w", encoding="utf-8") as f:
            f.write("fn main() {\n    let x: int = 1\n    print(x)\n}\n")
        _relp, hits, _note = probe(("build/annot_self_ok.qma", ok_src))
        expect("干净样本不报违例", not hits, hits)

        # 4) 无关编译错误：不能当注解违例计入"会红"
        err_src = os.path.join(td, "err.qma")
        with open(err_src, "w", encoding="utf-8") as f:
            f.write("fn main() {\n    undefined_fn()\n}\n")
        _relp, hits, note = probe(("build/annot_self_err.qma", err_src))
        expect("无关编译错误不记违例", not hits, hits)
        expect("无关编译错误只记 skip note", bool(note), note)

    # 5) 排除口径：负向夹具与自举源默认不参与统计
    rels = [r for r, _p in collect(include_self=False)]
    expect("默认排除 tests/bad/",
           not any(r.startswith("tests/bad/") for r in rels),
           [r for r in rels if r.startswith("tests/bad/")][:3])
    expect("默认排除 bootstrap/qlmc/qlmc.qma",
           "bootstrap/qlmc/qlmc.qma" not in rels, "included")
    expect("--self 会纳入自举源",
           "bootstrap/qlmc/qlmc.qma" in
           [r for r, _p in collect(include_self=True)], "missing")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--self", action="store_true",
                    help="连 bootstrap/qlmc/qlmc.qma 一起扫（冷编 5~6 分钟）")
    ap.add_argument("--only", default=None, help="只扫路径含该子串的文件")
    ap.add_argument("--fail", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造注解违例，验证 collector 真会报出来")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    items = collect(include_self=args.self)
    if args.only:
        items = [it for it in items if args.only in it[0]]
    print(f"扫描 {len(items)} 个 .qma（排除 archive/ build/ tests/bad/）…")
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as ex:
        results = list(ex.map(probe, items))

    total = 0
    files = 0
    for relp, hits, note in sorted(results):
        if hits:
            files += 1
            total += len(hits)
            print(f"\n{relp}  ({len(hits)} 处)")
            for line, ann, actual, name in hits:
                print(f"  :{line}  let {name}: {ann} = …   实际 {actual}")
        elif note:
            print(f"  [skip] {relp}: {note}")

    print("-" * 60)
    if total:
        print(f"会红：{total} 处 / {files} 个文件")
    else:
        print("会红：0 处")
    if args.fail and total:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
