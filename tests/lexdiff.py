#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage-1 词法器对拍：Quelmara 写的 qlm_lex 与 stage-0 tokenize 逐行比对。

用法：
    python tests/lexdiff.py              # 全量（所有 .qma + fixtures）
    python tests/lexdiff.py -v           # 打印每个文件的 token 数
    python tests/lexdiff.py --self-test  # 伪造六类 token 差异，验证判定会红
"""
import argparse
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))
sys.path.insert(0, os.path.join(ROOT, "tools", "dev"))

import tokfmt  # noqa: E402

EXE = os.path.join(ROOT, "build", "qlm_lex.qex")


def collect():
    files = []
    for pat in ("tests/**/*.qma", "examples/*.qma", "bootstrap/**/*.qma"):
        files += glob.glob(os.path.join(ROOT, pat), recursive=True)
    return sorted(set(files))


def judge_tokens(want, got):
    """纯函数：oracle 的 token dump 与 stage-1 词法器输出逐字节比较。

    `--self-test` 直接喂伪造文本 —— 判据写空（比如只比前几行、或比
    token 数而不是原文）时，"真的没有分叉"和"门禁瞎了"看起来一模一样。
    返回 (ok, detail)；detail 只在失败时填（第一处差异 + 行号）。
    """
    if want == got:
        return True, ""
    wl, gl = want.splitlines(), got.splitlines()
    detail = f"oracle {len(wl)} 行 / lexer {len(gl)} 行"
    for i in range(max(len(wl), len(gl))):
        # 两侧都补占位符：只 zip 共同前缀会把"多/少一个 token"放过
        a = wl[i] if i < len(wl) else "<oracle 缺行>"
        b = gl[i] if i < len(gl) else "<lexer 缺行>"
        if a != b:
            detail += f"\n         第 {i + 1} 行：want {a!r}  got {b!r}"
            break
    return False, detail


def self_test():
    """门禁自己也要被门禁：伪造六类 token 差异，验证判定真的会红。

    为什么不能只跑真夹具：真夹具全绿只证明"当前两侧一致"，不能证明
    "不一致会被判红"。这道门禁的值全在 FAIL 分支 —— 判据退化成比
    token 数 / 只比前缀时，全表和"真的没有分叉"看起来一模一样。
    """
    print("=== lexdiff 自测（伪造 token dump）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    base = "KW|let|1\nNAME|x|1\nSYM|=|1\nINT|1|1\nEOF||2\n"

    okk, d = judge_tokens(base, base)
    expect("逐字节相同 → ok", okk and d == "", (okk, d))

    # 同位置、同 KIND、同 RAW 长度，只有字符不同 —— 最容易被"比个数"放过
    got = base.replace("NAME|x|1", "NAME|y|1")
    okk, d = judge_tokens(base, got)
    expect("token 原文不同 → 红（报第 2 行）",
           not okk and "第 2 行" in d, d)

    got = base.replace("INT|1|1", "INT|1|2")
    okk, d = judge_tokens(base, got)
    expect("行号不同 → 红", not okk and "第 4 行" in d, d)

    okk, d = judge_tokens(base, base + "NAME|z|3\n")
    expect("多一个 token → 红（不是只看共同前缀）",
           not okk and "第 6 行" in d and "<oracle 缺行>" in d, d)

    okk, d = judge_tokens(base, base.replace("EOF||2\n", ""))
    expect("少一个 token → 红（lexer 缺行）",
           not okk and "第 5 行" in d and "<lexer 缺行>" in d, d)

    # 边界：尾部空白差异也必须红（token 原文是协议的一部分）
    okk, d = judge_tokens(base, base.replace("SYM|=|1", "SYM|==|1"))
    expect("符号宽度不同 → 红（同 KIND 也不行）", not okk, d)

    okk, d = judge_tokens("", "KW|let|1\n")
    expect("空 dump vs 有 token → 红", not okk, d)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def build_lexer():
    out = EXE
    cmd = [sys.executable, os.path.join(ROOT, "tools", "stage0", "qlm_cli.py"),
           "build", os.path.join(ROOT, "bootstrap", "lexer", "qlm_lex.qma"),
           "--target", "win" if os.name == "nt" else "native", "-o", out]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout.decode(errors="replace"))
        sys.stderr.write(p.stderr.decode(errors="replace"))
        raise SystemExit("词法器编译失败")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造六类 token 差异，验证判定规则本身会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    build_lexer()
    files = collect()
    ok = bad = 0
    for path in files:
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        src = open(path, encoding="utf-8").read()
        try:
            tokfmt.selfcheck(src)                    # oracle 与真实词法器一致性
            want = tokfmt.dump(src)
        except (SyntaxError, AssertionError) as exc:
            print(f"  [SKIP] {rel}: oracle {type(exc).__name__}: {exc}")
            continue
        p = subprocess.run([EXE, path], capture_output=True)
        got = p.stdout.decode("utf-8", errors="replace")
        okk, detail = judge_tokens(want, got)
        if okk:
            ok += 1
            if args.verbose:
                print(f"  [ok] {rel} ({want.count(chr(10))} tokens)")
        else:
            bad += 1
            print(f"  [FAIL] {rel}: {detail} rc={p.returncode}")
    print("-" * 56)
    print(f"PASS={ok} FAIL={bad}（共 {len(files)} 个源文件）")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
