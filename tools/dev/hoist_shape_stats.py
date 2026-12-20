#!/usr/bin/env python3
"""hoist_shape_stats.py —— 「某形状在全语料出现几次」的**通用统计器**（LICM-R6 立）。

## 为什么有这个脚本

`docs/07-gaps.md` §5 的纪律「优化层看不到的缺口，不要再从优化层立项」是被
**两次返工**换来的：

- **G1**（v5.69.1，`LICM-R4` §1）：假设「`break` 让基址临时值 `ndef>=2` 导致否决」，
  实测 `_loadhoist_base_ok` **从来没遇到过 `ndef>=2`**；
- **G3**（v5.70，MEMVEC5）：假设「`JCMPVLEN` 前紧贴 `LOAD/LOADD`」，
  全语料 **3836 处检查里 0 处**成立；
- **R6**（v5.71，`LICM-R6` §1）：假设「`_opt_copy` 把循环内 `LOADD` 转发掉了」，
  全语料 **423 文件 0 次**。

三次的共同点：**没先统计形状存在性就写 pass**。所以纪律的第一条是
「第一步必须是插桩统计」，本脚本就是那一步的**可复用载体** —— 下一轮不必再手搓。

## 口径（三条，缺一条数字就不可比）

1. **语料固定**：`tests/*.qma` + `bench/speed/quelmara/*.qma`（本版 423 个）。
   新增夹具会让总数变化，报告里必须同时给出**文件数**与**条数**。
2. **编译器固定**：默认用 `build/qlmc.exe`（基线）。插桩版通过 `--qlmc` 显式传入，
   **绝不用默认路径覆盖 `build/qlmc.exe`**（R5 §8.4 踩过：`qlmc_test` 不带
   `--qlmc` 会把基线二进制换成新产物，唯一对照物被悄悄换掉）。
3. **判据固定**：形状匹配只认**真实 IR**（`--trace` 打点或 `irdump` 行），
   不接受"按源码形状推测"。`--trace` 没打印出某标签 ≠ 形状不存在（R5 §8.3 第 3 条、
   R6 §附录都踩过"诊断被静默吞掉"），所以本脚本对**每个文件**都记录
   `probe_hits` 与 `status`，未打印的可被单独筛出来复核。

## 用法

    # 0) 先看「本轮假设的形状在不在」—— 基线编译器直接跑（标准打点标签）
    python3 tools/dev/hoist_shape_stats.py --pattern 'HOIST base' --json /tmp/hoist.json

    # 1) 跑插桩版编译器（自定义标签）
    python3 tools/dev/hoist_shape_stats.py --qlmc build/sp.exe --pattern 'R6P FWD cons' \\
        --pattern 'R6P LP nldd' --json /tmp/r6p.json

    # 2) 只跑某前缀（排障用）
    python3 tools/dev/hoist_shape_stats.py --only b37 b23 --pattern 'HOIST base'

    # 3) 看某个标签的**逐文件分布**（找热点文件）
    python3 tools/dev/hoist_shape_stats.py --json /tmp/x.json --top 10

## 输出

- stdout：一段 markdown 表（文件数 / 命中该标签的文件数 / 总条数 / Top 文件）
- `--json`：逐文件原始行，供后续分析（本报告 §1.4 的直方图就是从这里算的）

## `--trace-count`：`_loadhoist_*` 的**入口覆盖率**口径（LICM-R7 §1 立）

`--pattern 'HOIST base'` 这类打点只数**成功外提**。它数不出"这条 pass 根本
没被调用到"—— R7 发现 `_loadhoist_base_ok` 在 424 文件里**只被调用 197 次**，
而 `HOIST base` 全语料 **0**。只看后者会误判成"判据太严"，其实**入口就已经没了**。

所以加一列**入口计数**，直接从 `--trace` 的既有打点取，不需要插桩：

    python3 tools/dev/hoist_shape_stats.py --trace-count --pattern 'HOIST base'

口径（全部是基线编译器既有的 `[trace]` 行，**零插桩**）：

| 指标 | 来源 |
|---|---|
| `licm_hoisted` | `opt: licm ir=N` 之前的 `licm: hoisted=K` 里的 K 累加 |
| `hoist_ran`    | `opt: loadhoist ir=N` 出现的次数（= `_opt_load_hoist` 被调用次数） |
| `HOIST base`   | `HOIST base=<v>` 行数（= 真正插进去的外提条数） |

## 退出码

- 0：跑完（**不论命中数为 0**）。命中 0 是**合法且最常见**的结论，不是错误。
- 2：参数/环境错误（语料为空、编译器跑不起来）。
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TESTS = os.path.join(ROOT, "tests")
BENCH = os.path.join(ROOT, "bench", "speed", "quelmara")


def corpus(only=None):
    """固定语料：tests/*.qma + bench/speed/quelmara/*.qma（相对 ROOT 的路径）。"""
    fs = ["tests/" + f for f in sorted(os.listdir(TESTS)) if f.endswith(".qma")]
    fs += ["bench/speed/quelmara/" + f for f in sorted(os.listdir(BENCH)) if f.endswith(".qma")]
    if only:
        # 匹配用**去掉扩展名的基名**也试一遍：`--only b37` 想跑的是
        # `bench/speed/quelmara/b37_swap.qma`，按整路径子串找会落空。
        def hit(f):
            stem = os.path.basename(f)[:-4]
            return any(o in f or stem == o or stem.startswith(o) for o in only)
        fs = [f for f in fs if hit(f)]
    return fs


def compile_one(qlmc, rel, extra, tmpdir, pats):
    """跑一次编译，返回 (rel, status, lines)。status 只有 ok / rc=N / TIMEOUT。"""
    out = os.path.join(tmpdir, "hss_%d.exe" % (abs(hash(rel)) % 100000))
    cmd = ["timeout", "300", "wine", qlmc, "build", rel, "--target", "win",
           "--trace", "-o", out] + list(extra)
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=320)
    except subprocess.TimeoutExpired:
        return rel, "TIMEOUT", []
    if r.returncode != 0:
        return rel, "rc=%d" % r.returncode, []
    txt = r.stdout + "\n" + r.stderr
    keep = [l for l in txt.splitlines() if any(p in l for p in pats)]
    return rel, "ok", keep


# `--trace-count` 的三条既有打点（基线编译器零插桩就能出）。
#
# **注意 `loadhoist` 那条是 `ir==N`（两个等号）**：`_tri("opt: loadhoist ir=", len(ir))`
# 的 tag 自带一个 `=`，拼接后成 `ir==255`。按 `ir=(\d+)` 匹配会**一条都匹配不上**
# 而静默返回 0 —— 正是本项目反复踩的"诊断被静默吞掉"同类。
_TC_HOISTED = re.compile(r"licm: hoisted=(\d+)")
_TC_RAN = re.compile(r"opt: loadhoist ir==?\d+")
_TC_PAT = ("licm: hoisted=", "opt: loadhoist ir=")


def compile_one_tc(qlmc, rel, extra, tmpdir, pats):
    """`--trace-count` 专用：多取两类既有 trace 行，并保留用户给的 pattern。

    与 `compile_one` 分开而不是加参数：这条口径要的是**入口次数**，
    把它塞进通用的"按 pattern 筛行"里会让两种语义混在一个返回值上。
    """
    out = os.path.join(tmpdir, "hss_tc_%d.exe" % (abs(hash(rel)) % 100000))
    cmd = ["timeout", "300", "wine", qlmc, "build", rel, "--target", "win",
           "--trace", "-o", out] + list(extra)
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=320)
    except subprocess.TimeoutExpired:
        return rel, "TIMEOUT", []
    if r.returncode != 0:
        return rel, "rc=%d" % r.returncode, []
    want = tuple(pats) + _TC_PAT
    keep = [l for l in (r.stdout + "\n" + r.stderr).splitlines() if any(p in l for p in want)]
    return rel, "ok", keep


def main(argv=None):
    ap = argparse.ArgumentParser(description="统计优化期形状在全语料的出现次数")
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="编译器路径（默认基线 build/qlmc.exe；**勿指向会被覆盖的路径**）")
    ap.add_argument("--pattern", action="append", required=True,
                    help="打点标签（可多次给）。'HOIST base' / 'R6P LP nldd' 这类")
    ap.add_argument("--quote", type=int, default=0,
                    help="标签后紧跟的值用正则抽取，给一个 group 号（0=不抽）")
    ap.add_argument("--only", nargs="+", default=None,
                    help="只跑路径含这些子串的文件")
    ap.add_argument("--extra-arg", action="append", default=[],
                    help="透传给 qlmc 的额外参数（如 --no-bounds-check）")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--json", default=None, help="把逐文件原始行写到这个路径")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--trace-count", action="store_true",
                    help="额外输出入口覆盖率三列（licm_hoisted / hoist_ran / 各 pattern）；"
                         "全部来自基线编译器既有 --trace 打点，零插桩")
    args = ap.parse_args(argv)

    if not os.path.exists(args.qlmc):
        print("找不到编译器：%s" % args.qlmc, file=sys.stderr)
        return 2
    fs = corpus(args.only)
    if not fs:
        print("语料为空（--only 过滤过头了？）", file=sys.stderr)
        return 2

    tmpdir = "/tmp"
    res = {}
    fn = compile_one_tc if args.trace_count else compile_one
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        for rel, st, lines in ex.map(
                lambda f: fn(args.qlmc, f, args.extra_arg, tmpdir, args.pattern), fs):
            res[rel] = {"status": st, "lines": lines}

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
        print("逐文件原始行 → %s" % args.json)

    ok = sum(1 for v in res.values() if v["status"] == "ok")
    bad = [k for k, v in res.items() if v["status"] != "ok"]
    q = "=([0-9]+)" if args.quote else None

    print("\n| 标签 | 命中文件数 | 总条数 | 备注 |")
    print("|---|---|---|---|")
    for pat in args.pattern:
        files = 0
        total = 0
        for v in res.values():
            hit = 0
            for l in v["lines"]:
                if pat not in l:
                    continue
                hit += 1
                if q:
                    m = re.search(re.escape(pat) + q, l)
                    if m:
                        total += int(m.group(1))
            if hit:
                files += 1
                if not q:
                    total += hit
        print("| `%s` | %d | %d | %s |" % (pat, files, total,
                                          "计数" if q else "行数"))

    print("\n- 语料：%d 个文件（tests + bench/speed/quelmara）" % len(fs))
    print("- 编译成功：%d；失败/超时：%d" % (ok, len(bad)))
    if bad:
        print("- 失败文件（前 %d）：%s" % (args.top, ", ".join(bad[:args.top])))

    # Top 热点文件（按命中行数）
    cnt = Counter()
    for k, v in res.items():
        cnt[k] = len(v["lines"])
    hot = [(k, n) for k, n in cnt.most_common(args.top) if n > 0]
    if hot:
        print("\n**Top %d 热点文件**（按命中行数）\n" % len(hot))
        print("| 文件 | 行数 |")
        print("|---|---|")
        for k, n in hot:
            print("| `%s` | %d |" % (k, n))

    if sum(cnt.values()) == 0:
        print("\n> **命中 = 0**。按 `07-gaps.md` §5 纪律：这是**合法结论**（证伪立项假设），")
        print("> 应当停手、把假设写成负结果入库，不要写 pass。")

    if args.trace_count:
        # 入口覆盖率：**只看 pattern 会漏掉"pass 根本没跑到"这一层**。
        hoisted = 0
        ran = 0
        ran_files = 0
        pat_files = {p: 0 for p in args.pattern}
        pat_hits = {p: 0 for p in args.pattern}
        for rel, v in res.items():
            n_ran = 0
            for l in v["lines"]:
                m = _TC_HOISTED.search(l)
                if m:
                    hoisted += int(m.group(1))
                if _TC_RAN.search(l):
                    ran += 1
                    n_ran += 1
                for p in args.pattern:
                    if p in l:
                        pat_hits[p] += 1
            if n_ran:
                ran_files += 1
            for p in args.pattern:
                if any(p in l for l in v["lines"]):
                    pat_files[p] += 1
        print("\n**入口覆盖率**（`--trace-count`；零插桩，全部是基线既有打点）\n")
        print("| 指标 | 数值 | 含义 |")
        print("|---|---|---|")
        print("| `licm_hoisted` | %d | `_opt_licm` 实际外提条数（纯算术 LICM） |" % hoisted)
        print("| `hoist_ran` | %d | `_opt_load_hoist` 被调用次数（%d 文件） |" % (ran, ran_files))
        for p in args.pattern:
            print("| `%s` | %d | %d 文件 |" % (p, pat_hits[p], pat_files[p]))
        check = any("HOIST base" == p for p in args.pattern)
        if check and ran > 0 and pat_hits.get("HOIST base", 0) == 0:
            print("\n> **`loadhoist` 跑了 %d 次、`HOIST base` 一条都没有** ⇒ 瓶颈在**判据**"
                  "（base_ok / memsafe / 预算），不在「没跑到」。反过来若 `hoist_ran` "
                  "本身就小，则瓶颈在**入口覆盖率**（callish 前置否决），"
                  "两种的处置完全不同。" % ran)
    return 0


if __name__ == "__main__":
    sys.exit(main())
