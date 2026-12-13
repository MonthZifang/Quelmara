#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自举检验：qlmc 编自己 → stage-2，再用 stage-2 编一批源文件，与 stage-1 的产物对比。

分三级（都要过才算"自举成立"）：
  1. **构建**：`qlmc build bootstrap/qlmc/qlmc.qma` 能产出 exe
  2. **等价**：stage-2 编 `tests/selfhost/*.qma` 的产物与 stage-1 **逐字节相同**
  3. **不动点**：stage-2 编自己 → stage-3，`stage-2 == stage-3`

v4.323（收 07-gaps §7.65）起：
  * `[1]`/`[3]` 都回到 **`-j auto`**（真实并行编译场景）—— 以前为了绕开
    "产物依赖 `-j`"（`-j1` 与 `-j>=2` 差 5 字节、`r8`↔`r9`）被迫两边都用 `-j1`，
    那是**掩盖不是修复**；
  * 新增 `[3.5]`：**`-j auto` 产物 == `-j1` 产物**（本条是硬门禁，不受
    `--strict` 影响）。它才是"`-j` 依赖已修"的直接证据，`[3]` 只是不动点。

用法：
    python tests/bootstrap_test.py            # 1+2+3 级 + [3.5] 的 -j 一致性
    python tests/bootstrap_test.py --strict   # 不动点不过也判失败
    python tests/bootstrap_test.py --keep     # 保留中间产物（build/bootstrap/）
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
OUT = os.path.join(ROOT, "build", "bootstrap")
SELF_SRC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")


def _exe_runner(exe):
    """Linux 上跑 qlmc 产出的 PE **必须显式走 wine**。

    binfmt_misc 的 `MZ` handler 会把 argv[0] 重复塞进去，qlmc 于是把
    `build` 当成源文件名，报"打不开源文件 build"（v3.63 实测，
    与 tools/dev/qlmc_coverage.py / tests/qlmc_test.py 同因）。
    """
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine 才能执行 qlmc 产出的 PE")
    return [wine, exe]


def run(cmd, timeout=900):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def build(driver, src, out, j=0):
    """用给定的驱动器（stage-0 CLI 或 qlmc.exe）编一个文件，返回 (ok, 耗时秒, 输出)。"""
    t0 = time.time()
    if driver is None:
        r = run([sys.executable, CLI, "build", src, "--target", "win", "-o", out])
    elif j:
        r = run(_exe_runner(driver) + ["build", src, "-o", out, "--target", "win",
                                       "-j", str(j)])
    else:
        # v4.232：**必须显式 `--target win`**。
        #
        # 以前这条不传 target，于是 stage-0 用 `--target win` 而 qlmc 用
        # **它自己的默认目标** —— 在 Linux 主机上默认是 elf。两侧编出不同
        # 格式的产物，"逐字节相同"自然不成立。
        #
        # 这个缺陷一直被掩盖着：45 个夹具里 44 个是纯算术/容器代码，
        # 两个后端产出的**运行结果**一样，而这条门禁比的是**产物字节**，
        # 之前没红是因为……两侧的默认目标恰好都能编过且产物一致？
        # 不 —— 真相是以前 Linux 主机上 qlmc 也是 PE 默认（v3.94 之前
        # ELF 后端还不存在）。s50_syscall 是第一个**目标相关**的夹具：
        # 它在 elf 下编得过、在 win 下 fail-fast，于是两侧一个产出一个不产，
        # 门禁才第一次看见这个不一致。
        r = run(_exe_runner(driver) + ["build", src, "-o", out, "--target", "win"])
    dt = time.time() - t0
    return r.returncode == 0 and os.path.exists(out), dt, (r.stdout + r.stderr).strip()


def same(a, b):
    with open(a, "rb") as f:
        x = f.read()
    with open(b, "rb") as f:
        y = f.read()
    return x == y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="不动点不过也判失败")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    fails = []

    # ---- 0) 先要有 stage-1（由 stage-0 编出来的 qlmc）----
    stage1 = os.path.join(OUT, "stage1.exe")
    ok, dt, msg = build(None, SELF_SRC, stage1)
    print(f"[0] stage-1（stage-0 编 qlmc）：{'PASS' if ok else 'FAIL'}  {dt:.1f}s")
    if not ok:
        print("    " + msg.splitlines()[-1] if msg else "")
        return 1

    # ---- 1) stage-2：qlmc 编自己 ----
    #
    # v4.323（收 07-gaps §7.65）：**回到 `-j auto`**（不给 `-j`）。
    # v4.305..v4.322 这里被迫写 `j=1`：`-j1` 与 `-j>=2` 的产物差 5 字节
    # （`r8`↔`r9`），而 `[3]` 拿 `-j auto` 的 stage-2 比另一侧的产物就
    # **结构性必红**。那是掩盖不是修复。根因（`_fc_reset` 漏清 `C_SRET`）
    # 已在 v4.323 修掉，这里恢复成真实的并行编译场景，并由 `[3.5]` 直接钉住
    # "`-j auto` 产物 == `-j1` 产物"。
    stage2 = os.path.join(OUT, "stage2.exe")
    ok, dt, msg = build(stage1, SELF_SRC, stage2)
    print(f"[1] stage-2（qlmc 编自己，-j auto）：{'PASS' if ok else 'FAIL'}  {dt:.1f}s"
          f"  {os.path.getsize(stage2) if ok else 0} 字节")
    if not ok:
        print("    " + (msg.splitlines()[-1] if msg else ""))
        fails.append("stage-2 构建")

    if ok:
        # ---- 2) 等价：stage-2 与 stage-1 编同一批源文件，产物逐字节相同 ----
        # 只比"独立程序"：`tests/selfhost/` 里还有被 import 的依赖模块
        # （如 mod_util.qma，没有 main），它们本身编不出 exe，不参与比较。
        # v4.232：**ELF 专有夹具在 PE 上跳过**。
        #
        # 判据是夹具自己声明的标记行 `// qmp:platform elf`（放在文件头）。
        # 为什么需要它：`s50_syscall` 用了 `syscall()`，而它在 PE 上是
        # 编译期 fail-fast —— 两个编译器都拒绝，产物自然"不同"（都是空）。
        # 那不是缺陷，是**正确的平台边界**；但如果不跳过，这条门禁会把
        # 正确的行为判成回归（v4.232 首次 CI 就是这样红的）。
        #
        # 不用"文件名里含 syscall"这类约定：标记行是显式的、可 grep 的，
        # 而且将来别的 ELF 专有夹具（epoll/io_uring）能复用同一个机制。
        srcs = []
        for p in sorted(glob.glob(os.path.join(ROOT, "tests", "selfhost", "*.qma"))):
            with open(p, encoding="utf-8") as f:
                text = f.read()
            if "fn main" not in text:
                continue
            if os.name == "nt" and "qmp:platform elf" in text:
                continue          # 该夹具只在 Linux 上有意义
            srcs.append(p)
        bad = []
        skipped = []
        for src in srcs:
            nm = os.path.basename(src)[:-4]
            a = os.path.join(OUT, "eq_s1.exe")
            b = os.path.join(OUT, "eq_s2.exe")
            oka, _, _ = build(stage1, src, a)
            # v4.289 P0 止血：**stage-2/3 在 -j>1 下会崩或静默产出错产物**
            # （100 次 -j4 编 sse_demo：79 对 / 7 崩 / 14 静默错；
            #  仅 qlmc 自举的 stage-2/3 有，stage-1 是 0/100）。
            # [2] 的语义是"比产物字节"，必须用**顺序编译**，
            # 否则这条门禁自己就会随机红/随机绿。见 docs/06-status.md。
            okb, _, _ = build(stage2, src, b, j=1)
            if not oka and not okb:
                # v4.232：**两侧都编不过 = 平台边界，不是回归**。
                #
                # 典型例子：`s50_syscall` 用了 `syscall()`，而本门禁编的是
                # PE 目标（`--target win`）—— 两个编译器都在编译期
                # fail-fast，一个产物都不出。"两侧都拒绝"恰恰是**一致**的
                # 正确行为，不该判"产物不同"。
                #
                # 判据刻意用"**两侧都**失败"而不是"含某个标记"：只要有一侧
                # 编过了、另一侧没编过，那就是真的不一致（`bad`）。
                skipped.append(nm)
                continue
            if not (oka and okb and same(a, b)):
                bad.append(nm)
        total = len(srcs) - len(skipped)
        extra = f"，{len(skipped)} 组按平台跳过（{', '.join(skipped)}）" \
            if skipped else ""
        print(f"[2] stage-2 与 stage-1 产物一致：{total - len(bad)}/{total} 组"
              f"{'  PASS' if not bad else '  FAIL ' + ', '.join(bad)}{extra}")
        if bad:
            fails.append(f"等价性（{len(bad)} 组不同）")

        # ---- 2.5) stage-2 的错误路径：必须干净退 2，不能崩 ----
        # 这条是 v2.37 加的：stage-1（stage-0 的产物）在"解析错误"这条路上会
        # 段错误（07-gaps §7.25），而 stage-2（qlmc 自己的产物）是对的。
        # 钉住它，防止哪天 qlmc 的 codegen 也退化成 stage-0 那样。
        bad = os.path.join(OUT, "bad_syntax.qma")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("fn main() {\n    let x = \n}\n")
        # v4.289：同样用 -j1（stage-2 的 -j>1 不可信，见上）。
        r = run(_exe_runner(stage2) + ["build", bad, "-j", "1",
                                       "-o", os.path.join(OUT, "bad.exe")])
        ok_err = r.returncode == 2 and "期望表达式" in (r.stdout + r.stderr)
        print(f"[2.5] stage-2 错误路径干净退 2：{'PASS' if ok_err else 'FAIL'}"
              f"（rc={r.returncode}）")
        if not ok_err:
            fails.append("stage-2 错误路径")

        # ---- 3) 不动点：stage-2 编自己 → stage-3（`-j auto`）----
        # v4.323（收 §7.65）：这里也回到 `-j auto`。以前写 `-j1` 是因为
        # "多线程版编自己还会崩/产物不同"（§7.24 / v4.289 P0）—— 现在
        # 产物不依赖 `-j` 了，不动点必须在**真实并行**下成立才算数。
        stage3 = os.path.join(OUT, "stage3.exe")
        ok3, dt3, msg3 = build(stage2, SELF_SRC, stage3)
        if ok3 and same(stage2, stage3):
            print(f"[3] 不动点 stage-2 == stage-3（-j auto）：PASS  {dt3:.1f}s")
        else:
            why = "崩/超时" if not ok3 else "字节不同"
            print(f"[3] 不动点 stage-2 == stage-3（-j auto）：未达成（{why}）—— 见 docs/07-gaps.md §7.23")
            if args.strict:
                fails.append("不动点")

        # ---- 3.5) §7.65 硬门禁：产物不依赖 -j ----
        #
        # `[3]` 只证明"auto 的不动点"，它**看不见** -j 依赖：
        # 如果 `-j1` 与 `-j auto` 都各自稳定、但彼此差 5 字节，`[3]` 照样绿。
        # v4.305..v4.322 的 `[3]` 就是被这么绕过去的（两侧都写 `-j1`）。
        # 所以这里直接、显式地比：**同一份源码，`-j auto` 产物 == `-j1` 产物**。
        # 这条不看 `--strict`，永远硬判。
        stage3j = os.path.join(OUT, "stage3_j1.exe")
        okj, dtj, msgj = build(stage2, SELF_SRC, stage3j, j=1)
        if not okj:
            print(f"[3.5] -j auto 产物 == -j1 产物：FAIL（-j1 编不出："
                  f"{(msgj or '').splitlines()[-1][:120] if msgj else '超时'}）")
            fails.append("-j 一致性（-j1 构建失败）")
        elif ok3 and same(stage3, stage3j):
            print(f"[3.5] -j auto 产物 == -j1 产物：PASS  ({dtj:.1f}s)")
        else:
            print("[3.5] -j auto 产物 == -j1 产物：FAIL（产物字节不同）")
            print("      这是 07-gaps §7.65：编译产物依赖并发度；"
                  "查 `_fc_reset` 有没有漏清跨函数复用的状态。")
            fails.append("-j 一致性")

    print("-" * 56)
    if fails:
        print("FAIL：" + "；".join(fails))
        return 1
    print("PASS：stage-2 可用且与 stage-1 逐字节等价")
    if not args.keep:
        for f in ("eq_s1.exe", "eq_s2.exe"):
            p = os.path.join(OUT, f)
            if os.path.exists(p):
                os.remove(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
