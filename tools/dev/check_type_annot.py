#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`let x: T = init` 注解检查的**非退出式 collector**（v5.3）。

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
    hits = []
    for line in (r.stdout + "\n" + r.stderr).splitlines():
        m = ANNOT_RE.search(line)
        if m:
            hits.append((int(m.group(1)), m.group(2), m.group(3), m.group(4)))
    note = ""
    if r.returncode != 0 and not hits:
        # 编译失败但不是注解问题：与本次检查无关（平台/语法/其它门禁），
        # 只记下来，不当作"会红"。
        tail = [ln for ln in (r.stdout + r.stderr).splitlines()
                if ln.strip() and not ln.startswith("[qlm] config")]
        note = tail[-1][:120] if tail else f"rc={r.returncode}"
    return relp, hits, note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--self", action="store_true",
                    help="连 bootstrap/qlmc/qlmc.qma 一起扫（冷编 5~6 分钟）")
    ap.add_argument("--only", default=None, help="只扫路径含该子串的文件")
    ap.add_argument("--fail", action="store_true")
    args = ap.parse_args()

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
