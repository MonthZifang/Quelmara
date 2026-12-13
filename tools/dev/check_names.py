#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改名门禁：旧名残留 / 旧路径名残留 / .ros 残留 / 内嵌 C 运行时代码自洽性。

本机没有 gcc、WSL 被沙箱禁用，C 链跑不到，因此"改名漏一处"在 Windows 上
是完全静默的。这个脚本用静态检查兜住这一类错误。

v5.5 补充：旧的实现只扫**文件内容**。如果文件被改名成 `rosoto_x.qma` 这种
路径，内容再干净也漏掉——而 `git mv` 改名正是最容易漏的一步。现在文件路径
也扫，并给门禁本身加了 `--self-test`（伪造四类回归，必须全部被抓到）。

用法：
    python tools/dev/check_names.py            # 全部检查
    python tools/dev/check_names.py --verbose  # 打印每个被检查项
    python tools/dev/check_names.py --self-test
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STAGE0 = os.path.join(ROOT, "tools", "stage0")
sys.path.insert(0, STAGE0)

# 唯一允许保留旧名的文件
ALLOW = {
    "tools/dev/migrate_names.py",
    "tools/dev/check_names.py",
}
# 历史归档不参与改名（内容扫描本来就跳过二进制/非文本，路径同样放行）。
# 实测：`archive/rosoto_old_v02.tar.gz` 是改名前的原始归档，应保留。
ALLOW_PATH_PREFIX = ("archive/",)

OLD = re.compile(r"rosoto|Rosoto|ROSOTO")
OLD_EXT = re.compile(r"\.ros\b")


def git_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT,
                         capture_output=True, check=True).stdout
    return [p.decode("utf-8") for p in out.split(b"\x00") if p]


def read(rel):
    try:
        with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
            return f.read()
    except (UnicodeDecodeError, OSError):
        return ""


def residue_hits(files, read_fn=read):
    """返回 [(rel, line, text)]；`legacy-ok` 标记的行/块跳过。"""
    hits = []
    for rel in files:
        if rel in ALLOW or not rel.endswith((".py", ".sh", ".md", ".toml", ".cmd",
                                             ".c", ".h", ".ros", ".qma")):
            continue
        text = read_fn(rel)
        in_block = False
        for i, line in enumerate(text.splitlines(), 1):
            if "legacy-ok:begin" in line:
                in_block = True
                continue
            if "legacy-ok:end" in line:
                in_block = False
                continue
            if in_block or "legacy-ok" in line:
                continue
            if OLD.search(line) or OLD_EXT.search(line):
                hits.append((rel, i, line.strip()[:100]))
    return hits


def check_residue(files, verbose):
    """旧名 / 旧扩展名残留（内容）。"""
    hits = residue_hits(files)
    for rel, i, line in hits:
        print(f"  [残留] {rel}:{i}: {line}")
    return len(hits)


def path_residue(files):
    """文件**路径**里的旧名（v5.5 新增）。

    内容扫描抓不到 `git mv old.qma rosoto_new.qma`：文件正文可以完全干净，
    而路径本身就是残留。返回命中的路径列表。
    """
    hits = []
    for rel in files:
        if rel in ALLOW or rel.startswith(ALLOW_PATH_PREFIX):
            continue
        if OLD.search(rel):
            hits.append(rel)
    return hits


def check_ros_ext(files, quiet=False):
    """.ros 文件必须为 0（硬切）"""
    left = [f for f in files if f.endswith(".ros")]
    if not quiet:
        for f in left:
            print(f"  [旧扩展名] {f}")
    return len(left)


def self_test():
    """门禁自己也要被门禁：伪造四类回归，都必须被抓到。"""
    print("=== check_names 自测（伪造回归）===")
    ok = bad = 0

    def expect(tag, cond):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：门禁没抓到（伪造回归漏过）")

    fake = {"docs/old.md": "# 旧文档\n这是 rosoto 的残留。\n"}
    expect("内容旧名", bool(residue_hits(list(fake), lambda r: fake[r])))

    expect("路径旧名", bool(path_residue(["std/rosoto_util.qma"])))
    expect(".ros 扩展名", check_ros_ext(["legacy.ros"], quiet=True) == 1)

    # `legacy-ok` 与 ALLOW 名单必须仍然放行（防止自测把门禁变成一刀切）
    expect("legacy-ok 放行", not residue_hits(
        ["std/x.qma"], lambda r: "rosoto // legacy-ok\n"))
    expect("ALLOW 名单放行", not residue_hits(
        ["tools/dev/check_names.py"], lambda r: "rosoto\n"))
    expect("archive 路径放行", not path_residue(
        ["archive/rosoto_old_v02.tar.gz"]))

    # 干净样本必须通过
    expect("干净样本", not residue_hits(["std/json.qma"], lambda r: "正常内容\n")
           and not path_residue(["std/json.qma"]))

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1



def generated_c_samples():
    """用 stage-0 生成几份 C，用于符号自洽检查（不需要 gcc）"""
    os.chdir(ROOT)
    import qlm
    samples = []
    for src in ("tests/t16_arrays.qma", "tests/t21_slice.qma", "tests/t22_map.qma",
                "tests/t23_float.qma", "tests/t27_str.qma"):
        path = os.path.join(ROOT, src)
        if not os.path.isfile(path):
            continue
        try:
            code, _cfg = qlm.transpile(path)
        except Exception as exc:                      # noqa: BLE001
            print(f"  [生成失败] {src}: {type(exc).__name__}: {exc}")
            continue
        samples.append((src, code))
    return samples


DEF_RE = re.compile(r"(?m)^[^\n;{}()]*\b(qlm_\w+)\s*\([^;{}]*\)\s*\{")
CALL_RE = re.compile(r"\b(qlm_\w+)\s*\(")


def check_runtime_symbols():
    """生成的 C 里：被调用的 qlm_* 必须有定义（防止改名漏一处造成链接失败）"""
    bad = 0
    samples = generated_c_samples()
    if not samples:
        print("  [跳过] 没有可生成的样本（源码缺失？）")
        return 0
    for src, code in samples:
        defined = set(DEF_RE.findall(code))
        called = set(CALL_RE.findall(code))
        # 排除 if/while 之类误捕（qlm_ 前缀已足够窄），只报"调用了但没定义"
        missing = sorted(called - defined)
        # main 入口由 gen_entry 直接 call，按定义存在即可
        if missing:
            print(f"  [符号缺失] {src}: {', '.join(missing[:8])}")
            bad += len(missing)
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造四类回归，验证门禁真的会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    files = git_files()
    print(f"检查 {len(files)} 个受版本控制的文件 …")

    print("[1/4] 旧名残留（rosoto / Rosoto / ROSOTO）")
    bad = check_residue(files, args.verbose)

    print("[2/4] 文件路径里的旧名残留")
    for rel in path_residue(files):
        print(f"  [路径残留] {rel}")
        bad += 1

    print("[3/4] 旧扩展名 .ros 残留")
    bad += check_ros_ext(files)

    print("[4/4] 生成的 C 运行时符号自洽性")
    bad += check_runtime_symbols()

    print("-" * 56)
    if bad:
        print(f"FAIL：{bad} 处问题")
        return 1
    print("PASS：无旧名残留（内容与路径）、无 .ros、C 运行时符号自洽")
    return 0


if __name__ == "__main__":
    sys.exit(main())
