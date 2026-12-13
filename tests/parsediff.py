#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage-1 parser 对拍：声明级 AST（module/import/struct/enum/fn 签名）逐行比对。

用法：
    python tests/parsediff.py           # 全量
    python tests/parsediff.py -v        # 打印每个文件的声明数
    python tests/parsediff.py --self-test  # 伪造六类声明差异，验证判定会红
"""
import argparse
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))
sys.path.insert(0, os.path.join(ROOT, "tools", "dev"))

import astdecl  # noqa: E402

EXE = os.path.join(ROOT, "build", "qlm_parse.qex")

# stage-1 parser 的语法缺口：这些文件跳过声明级对拍。
# 补进 bootstrap/parser/qlm_parse.qma 后把这里清空，数字自然回升。
#   - interface / impl（v1.8 未移植）
#   - 泛型 fn（v1.11 模板 + 单态化未移植）
#   - 泛型 struct（v1.59 同上：oracle 输出的是单态化产物 Box__int，
#     stage-1 不做单态化，声明级 dump 天然对不上）
PARSE1_PENDING = {"t52_iface.qma", "t54_iface_dyn.qma", "t56_generic.qma",
                  "t81_generic_infer.qma",
                  "iface_missing.qma", "iface_rettype.qma", "iface_no_impl.qma",
                  "iface_dup_method.qma", "t99_generic_struct.qma",
                  # 类型约束（v1.61）/ 泛型 impl（v1.62）：与泛型同源——stage-1
                  # 不做单态化，约束与 impl 模板在解析期就被擦除，dump 对不上
                  "t101_bounds.qma", "t102_generic_impl.qma",
                  "t103_generic_enum.qma", "t104_generic_enum_impl.qma",
                  # interface / impl 家族的新文件（v1.82 并行轨新增）：
                  # 含 impl 的方法名会被 stage-0 改成 Type__method，stage-1
                  # 还不认 interface/impl，先按同一口径记账
                  "iface_rc.qma", "t116_iface_multi.qma",
                  # v1.97：A64 低堆夹具与接口所有权夹具同属 impl 家族
                  # （stage-1 不认 `impl T : Iface`，方法名对不上）
                  "iface_rc_a64.qma", "t118_iface_own.qma",
                  # Drop（v1.93）：`impl T : Drop` 是 impl 家族，与上面同口径
                  "t119_drop.qma",
                  # 属性宏 @derive（v1.77 落地 / v1.81 移植到 stage-1）：
                  # t115_derive / dpub_* 已从跳过清单移除——bootstrap parser
                  # 现在按同一顺序产出派生函数签名与自动补的 import std.json
                  # v1.96：enum 派生（{"$v":...} 约定）/ 通用 token 宏 /
                  # 运行时下标反射都还没移植到 bootstrap parser
                  "t123_derive_enum.qma", "t124_macro.qma",
                  "t125_refl_dyn.qma",
                  }


def collect():
    files = []
    for pat in ("tests/**/*.qma", "examples/*.qma", "bootstrap/**/*.qma"):
        files += glob.glob(os.path.join(ROOT, pat), recursive=True)
    # tests/bad/ 是"预期编译失败"的负向夹具，两侧都不该产出声明
    files = [f for f in set(files) if "/bad/" not in f.replace("\\", "/")]
    # stage-1 parser 尚未实现 v1.8 的 interface / impl 声明；这些文件在
    # 语法补进 bootstrap/parser 之前跳过（**显式记账**，不是静默忽略）。
    skip = [f for f in files if os.path.basename(f) in PARSE1_PENDING]
    for f in skip:
        files.remove(f)
    if skip:
        print(f"[parsediff] 跳过 {len(skip)} 个文件（stage-1 未支持 "
              "interface/impl/泛型）："
              + ", ".join(os.path.basename(f) for f in sorted(skip)))
    return sorted(files)


def judge_decls(want, got):
    """纯函数：oracle 的声明级 dump 与 stage-1 parser 输出逐字节比较。

    `--self-test` 直接喂伪造文本 —— 判据退化成"比声明条数"或"只比
    共同前缀"时，真分叉会和全绿看起来一模一样。
    返回 (ok, detail)；detail 只在失败时填（第一处差异 + 行号）。
    """
    if want == got:
        return True, ""
    wl, gl = want.splitlines(), got.splitlines()
    detail = f"oracle {len(wl)} 行 / parser {len(gl)} 行"
    for i in range(max(len(wl), len(gl))):
        a = wl[i] if i < len(wl) else "<oracle 缺行>"
        b = gl[i] if i < len(gl) else "<parser 缺行>"
        if a != b:
            detail += f"\n         第 {i + 1} 行：want {a!r}  got {b!r}"
            break
    return False, detail


def self_test():
    """门禁自己也要被门禁：伪造六类声明级差异，验证判定真的会红。

    声明级对拍最容易出现的假绿是"顺序不算"和"只比条数"：struct 字段
    重排、两条 fn 交换顺序，条数一样、集合也一样，但 AST 已经变了。
    """
    print("=== parsediff 自测（伪造声明级 dump）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    base = ("module|main\n"
            "import|std|io\n"
            "struct|P|int:x,int:y\n"
            "fn|add|int,int|int\n")

    okk, d = judge_decls(base, base)
    expect("逐字节相同 → ok", okk and d == "", (okk, d))

    got = base.replace("int:x,int:y", "int:y,int:x")
    okk, d = judge_decls(base, got)
    expect("struct 字段顺序不同 → 红（条数/集合都没变）",
           not okk and "第 3 行" in d, d)

    got = base.replace("fn|add|int,int|int", "fn|add|int|int")
    okk, d = judge_decls(base, got)
    expect("函数签名少一个形参 → 红", not okk and "第 4 行" in d, d)

    # 交换两行声明：条数相同、集合相同，只有顺序变了
    got = ("module|main\nimport|std|io\nfn|add|int,int|int\n"
           "struct|P|int:x,int:y\n")
    okk, d = judge_decls(base, got)
    expect("声明顺序不同 → 红（不是比集合）", not okk, d)

    okk, d = judge_decls(base, base + "fn|sub|int,int|int\n")
    expect("多一条声明 → 红（不是只看共同前缀）",
           not okk and "第 5 行" in d and "<oracle 缺行>" in d, d)

    okk, d = judge_decls(base, base.replace("fn|add|int,int|int\n", ""))
    expect("少一条声明 → 红（parser 缺行）",
           not okk and "第 4 行" in d and "<parser 缺行>" in d, d)

    okk, d = judge_decls(base, base.replace("import|std|io\n", ""))
    expect("中间少一条 → 红（后续行整体错位）", not okk and "第 2 行" in d, d)

    okk, d = judge_decls("", "module|main\n")
    expect("空 dump vs 有声明 → 红", not okk, d)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def build_parser():
    cmd = [sys.executable, os.path.join(ROOT, "tools", "stage0", "qlm_cli.py"),
           "build", os.path.join(ROOT, "bootstrap", "parser", "qlm_parse.qma"),
           "--target", "win" if os.name == "nt" else "native", "-o", EXE]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout.decode(errors="replace"))
        sys.stderr.write(p.stderr.decode(errors="replace"))
        raise SystemExit("stage-1 parser 编译失败")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造六类声明级差异，验证判定规则本身会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    build_parser()
    files = collect()
    ok = bad = 0
    for path in files:
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        try:
            want = astdecl.dump(open(path, encoding="utf-8").read())
        except SyntaxError as exc:
            print(f"  [SKIP] {rel}: oracle 拒绝（{exc}）")
            continue
        p = subprocess.run([EXE, path], capture_output=True)
        got = p.stdout.decode("utf-8", errors="replace")
        okk, detail = judge_decls(want, got)
        if okk:
            ok += 1
            if args.verbose:
                print(f"  [ok] {rel} ({want.count(chr(10))} decls)")
        else:
            bad += 1
            print(f"  [FAIL] {rel}: {detail}")
    print("-" * 56)
    print(f"PASS={ok} FAIL={bad}（共 {len(files)} 个源文件）")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
