"""parallel_j4_gate.py —— 并行编译确定性门禁（stage-2/3 专用，v4.289）

## 为什么存在（v4.289 的 P0 发现）

`bootstrap_test.py` 的 `[3]` 只钉住**顺序编译**（`-j1`）的不动点；
`qlmc_test.py` 的 `-j1 vs -j4` 只比**产物**，而且用的是产线 `stage-1`。
**没人测过 stage-2/3（qlmc 自举的不动点编译器）在 `-j>1` 下会不会崩 /
会不会产出错产物** —— v4.289 实测：

    stage-2 编 examples/sse_demo.qma，`-j4` × 100：
      79 次正确 / 7 次崩溃 / **14 次"成功"但产物 md5 ≠ `-j1` 参考**
    ⇒ 21% 的编译要么崩、要么静默错产物。

结论：**在 v4.289 的缺陷修好之前，所有"产物字节"断言都必须在 `-j1` 下跑**；
本门禁把"偶发"变成"每次 CI 必测"，修好后它同时也是回归门禁。

## 判据

1. 先用 **`-j1`** 编一次夹具，产物作参考（`-j1` 已实测 0/60 稳定）；
2. 反复用 **`-j4`** 编同一夹具 `--runs` 次，每次：
   * `rc == 0`（不许崩）；
   * 产物 **md5 == 参考**（编译必须确定性 —— 不同就是静默错产物）。
3. 全过 → PASS；任一失败 → FAIL（打印前若干个失败样本的 rc/md5）。

## 用法

```bash
# CI 独立 job（Windows；先由 bootstrap 产出 build/bootstrap/stage2.exe）
python $PWD/tests/parallel_j4_gate.py --runs 60

# Linux/wine 本地验证（stage-2 从别的 worktree 拷）
python3 tests/parallel_j4_gate.py --stage2 /path/stage2.exe --runs 30

# 指定更敏感的夹具（默认 examples/sse_demo.qma —— 实测 21% 坏率；
# 注意 tests/selfhost/s3_manyfns.qma 是 0/120 **不敏感**，别拿它当门禁负载）
python3 tests/parallel_j4_gate.py --src examples/http_demo.qma
```

退出码：0 = PASS / 1 = FAIL（崩或产物不同）/ 2 = 工具无法开工。
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_STAGE2 = os.path.join(ROOT, "build", "bootstrap", "stage2.exe")
DEFAULT_SRC = os.path.join(ROOT, "examples", "sse_demo.qma")


def _runner(exe):
    """Linux 上跑 PE 必须显式走 wine（binfmt 的 MZ handler 会重复 argv[0]）。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _build(driver, src, out, j):
    r = subprocess.run(driver + ["build", src, "-o", out, "-j", str(j)],
                       cwd=ROOT, capture_output=True, text=True, timeout=900)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="并行编译确定性门禁（stage-2 在 -j4 下必须稳定且产物等于 -j1）")
    ap.add_argument("--stage2", default=DEFAULT_STAGE2,
                    help="stage-2/3 编译器路径（默认 build/bootstrap/stage2.exe）")
    ap.add_argument("--src", default=DEFAULT_SRC,
                    help="夹具（默认 examples/sse_demo.qma；不要用 s3_manyfns，实测不敏感）")
    ap.add_argument("--runs", type=int, default=60,
                    help="并行编译次数（默认 60；按 21%% 坏率算，抓到的概率 ≈ 100%%）")
    ap.add_argument("--threads", "-j", type=int, default=4, help="并行编译线程数（默认 4）")
    args = ap.parse_args(argv)

    stage2 = args.stage2 if os.path.isabs(args.stage2) else os.path.join(ROOT, args.stage2)
    if not os.path.isfile(stage2):
        print(f"parallel_j4_gate: 找不到 stage-2 编译器 {stage2}", file=sys.stderr)
        print("  这是 bootstrap job 的产物；独立 job 先跑 bootstrap_test.py 产出它。",
              file=sys.stderr)
        return 2
    src = args.src if os.path.isabs(args.src) else os.path.join(ROOT, args.src)
    if not os.path.isfile(src):
        print(f"parallel_j4_gate: 找不到夹具 {src}", file=sys.stderr)
        return 2
    runner = _runner(stage2)
    if runner is None:
        print("parallel_j4_gate: Linux 上需要 wine 才能跑 stage-2（PE）", file=sys.stderr)
        return 2

    tmp = tempfile.mkdtemp(prefix="pj4gate_")
    try:
        ref = os.path.join(tmp, "ref_j1.exe")
        rc, msg = _build(runner, src, ref, 1)
        if rc != 0 or not os.path.isfile(ref):
            print(f"[FAIL] 参考产物（-j1）编不出：rc={rc}\n{(msg or '')[-500:]}")
            return 1
        ref_md5 = _md5(ref)
        print(f"parallel_j4_gate: stage-2={os.path.basename(stage2)}  "
              f"src={os.path.relpath(src, ROOT)}  runs={args.runs}  "
              f"threads={args.threads}")
        print(f"  参考（-j1）md5 = {ref_md5}")

        fails = []
        for i in range(1, args.runs + 1):
            out = os.path.join(tmp, "out.exe")
            if os.path.exists(out):
                os.unlink(out)
            try:
                rc, msg = _build(runner, src, out, args.threads)
            except subprocess.TimeoutExpired:
                fails.append((i, "timeout", ""))
                continue
            if rc != 0:
                fails.append((i, f"rc={rc}", (msg or "").strip().splitlines()[-1][:160]
                              if (msg or "").strip() else ""))
                continue
            h = _md5(out) if os.path.isfile(out) else "-"
            if h != ref_md5:
                fails.append((i, f"产物不同 md5={h}", "静默错产物"))
            if (i % 10) == 0:
                print(f"  … {i}/{args.runs} 完成（累计失败 {len(fails)}）")

        print("-" * 56)
        if fails:
            print(f"FAIL：{args.runs} 次并行（-j{args.threads}）编译里 {len(fails)} 次失败")
            for i, why, extra in fails[:12]:
                print(f"  第 {i} 次：{why}" + (f"  {extra}" if extra else ""))
            print("  这是 v4.289 登记的 P0：stage-2/3 在 -j>1 下崩/静默错产物。")
            print("  修好前所有'产物字节'断言请用 -j1（见 docs/06-status.md 的显著提示）。")
            return 1
        print(f"PASS：{args.runs} 次 -j{args.threads} 编译全部成功且产物 == -j1 参考")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
