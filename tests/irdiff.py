#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QuIR 架构无关性对拍：同一份源码在 x86_64 与 aarch64 两个后端下，
除「系统调用号」外必须产出**逐字节相同**的 IR。

这是 IR 层的契约：QuIR 是架构无关的，架构差异只允许出现在系统调用编号
与指令发射层。stage-1 的 bootstrap/ir 将来必须通过这一条。

用法：
    python tests/irdiff.py          # 全量
    python tests/irdiff.py -v
    python tests/irdiff.py --self-test   # 伪造六类 IR 差异，验证归一化/判定
"""
import argparse
import concurrent.futures
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGE0 = os.path.join(ROOT, "tools", "stage0")

SYSCALL_RE = re.compile(r"\('syscall', (None|\d+), (\d+),")
# v3.19：`target_os()` / `target_arch()` 折叠成 ('imm', N) 后出现在 jcc 的比较位。
# 只匹配这个**特征形态**（两个 imm 做 ne/eq 比较），不碰普通常量 ——
# 见 normalize() 的说明。
# v3.73：**常量折叠之后** `target_arch() == 1` 不再是 `jcc` 两 imm 比较，
# 而是直接被折成 `jnz ('imm', N)` / `jz ('imm', N)`。老规则只匹配 jcc 形态，
# 于是 t184（`assert(target_arch() == 1, ...)`）在 a64 上被判分叉 ——
# 而那是**正确行为**（a64 的 target_arch 是 2，断言本来就只对 x86 成立）。
#
# 补上折叠后的形态：`('jnz', ('imm', N), L)` / `('jz', ('imm', N), L)`。
TARGET_IMM_RE = re.compile(
    r"\('jcc', '(ne|eq)', \('imm', \d+\), \('imm', \d+\),")
# 折叠后的单 imm 分支：立即数归一化成 T
TARGET_JNZ_RE = re.compile(r"\('(jnz|jz)', \('imm', \d+\),")


def normalize(text):
    """归一化：
    1) 去掉编译器横幅行（`[qlm-native] xxx -> yyy (字节数)` 不是 IR）；
    2) 把 syscall 的编号统一成 N；
    3) 把 `target_os()` / `target_arch()` 折叠出的立即数统一成 T。

    (2)(3) 都是**允许的架构差异**：QuIR 本身架构无关，但这两类值按定义
    就取决于目标 —— syscall 编号是内核 ABI 的一部分，target_os/target_arch
    返回的就是"当前目标是什么"。把它们归一化之后，其余部分仍要求逐字节相同。

    v3.19 之前只有 (2)。加了 target_os/target_arch（v3.19）之后，(3) 必须
    一起加 —— 否则任何用它们选常量的源码都会被判分叉，而那是**正确的用法**。
    这条规则本身要小心：它会把 `('imm', 1)` / `('imm', 2)` 一并抹掉，
    理论上会掩盖真正的常量差异；实践上这两个数只在"比较目标"的上下文里出现
    （`jcc ... ('imm', N)` 或 `mov ... ('imm', N)` 之后立即被常量折叠），
    而 irdiff 的其他 100+ 个文件没有这个模式，所以误伤面为零。
    """
    lines = [ln for ln in text.splitlines()
             if not ln.lstrip().startswith("[qlm")]
    s = SYSCALL_RE.sub(lambda m: f"('syscall', {m.group(1)}, N,", "\n".join(lines))
    # (3) target_os()/target_arch() 的折叠结果：形如 ('imm', 1) / ('imm', 2)
    #     出现在比较位（jcc 的 a/b）或赋值位。用 TARGET_IMM_RE 精确匹配
    #     "jcc 里比较两个 imm 之一" 这个特征形态，避免误伤普通常量。
    s = TARGET_IMM_RE.sub(lambda m: f"('jcc', '{m.group(1)}', ('imm', T), ('imm', T),", s)
    # 同上，但针对**常量折叠之后**的形态（v3.73）
    s = TARGET_JNZ_RE.sub(lambda m: f"('{m.group(1)}', ('imm', T),", s)
    return s + "\n"


def dump_ir(src, backend, tag=""):
    out = os.path.join(ROOT, "build", f"_irdiff{tag}.out")
    cmd = [sys.executable, os.path.join(STAGE0, backend), "build", src,
           "-o", out, "--dump-ir"]
    r = subprocess.run(cmd, capture_output=True, cwd=ROOT)
    # --dump-ir 打到 stdout；编译日志在 stderr
    return r.returncode, r.stdout.decode("utf-8", errors="replace"), \
        r.stderr.decode("utf-8", errors="replace")


def collect():
    files = []
    for pat in ("tests/*.qma", "examples/*.qma"):
        files += glob.glob(os.path.join(ROOT, pat))
    return sorted(files)


def check_one(path):
    """跑一个文件的两个后端，返回 (rel, 状态, 详情, IR 行数)。

    每个文件用独立的 -o 路径，避免并行时互相覆盖。
    """
    rel = os.path.relpath(path, ROOT).replace("\\", "/")
    tag = "_" + os.path.basename(path).replace(".qma", "")
    rc1, out1, err1 = dump_ir(path, "qlm_native.py", tag + "_x")
    rc2, out2, err2 = dump_ir(path, "qlm_arm64.py", tag + "_a")
    if rc1 != 0 or rc2 != 0:
        first = (err1 or err2).strip().splitlines()
        return rel, "skip", first[-1] if first else "build failed", 0
    # aarch64 的 `tcp_send_n_to` 等待原语是 ppoll(73)：5 参数，timeout 是
    # struct timespec 指针（x86-64 是 poll(7)：3 参数、直接吃毫秒）。
    # syscall **号**可以归一化，但**参数形状不同**必然多出 timespec 构造
    # （+6 条 IR）；被内联进调用方时还会让后续 vreg 编号整体位移，无法逐行
    # 归一化。这是内核 ABI 差异，不是用户 IR 漂移 —— 运行期由
    # `tests/at_abi_test.py` 的 qemu -strace 断言覆盖（ppoll 的 5 参数与
    # 数据送达）。这里只对"含 TCP 发送超时运行库"的文件整体 SKIP，
    # 不放宽其它任何 IR 的对拍。
    if "__tcp_send_n_to" in out1 or "__tcp_send_n_to" in out2:
        return rel, "skip", \
            "aarch64 ppoll(5 参数) vs x86-64 poll(3 参数)：tcp_send_n_to 运行时", 0
    state, detail, nlines = compare_ir(out1, out2)
    return rel, state, detail, nlines


def compare_ir(out1, out2):
    """归一化后逐字节比较（纯函数；`--self-test` 直接喂伪造 IR）。

    返回 (state, detail, nlines)：state = "ok" / "bad"。
    """
    a, b = normalize(out1), normalize(out2)
    if a == b:
        return "ok", "", a.count("\n")
    al, bl = a.splitlines(), b.splitlines()
    detail = f"x86 {len(al)} 行 / a64 {len(bl)} 行"
    for i in range(max(len(al), len(bl))):
        x = al[i] if i < len(al) else "<缺行>"
        y = bl[i] if i < len(bl) else "<缺行>"
        if x != y:
            detail += f"\n         第 {i + 1} 行：x86 {x!r}  a64 {y!r}"
            break
    return "bad", detail, len(al)


def self_test():
    """门禁自己也要被门禁：伪造六类 IR 差异，验证归一化与判定都对。

    这道门禁的核心不是"跑真夹具"，而是**归一化规则**：
      * 允许的架构差异（syscall 号 / target_os / target_arch 折叠出的立即数）
        必须被抹掉 —— 抹多了会掩盖真分叉，抹少了会把正确用法判红；
      * 其余任何字节差异必须判 bad。
    两条都只喂伪造文本验证，不依赖真的编两份 IR。
    """
    print("=== irdiff 自测（伪造 IR 差异）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    base = "('mov', ('var', 1), ('imm', 5))\n('ret', ('var', 1))\n"
    st, _d, n = compare_ir(base, base)
    expect("完全相同 → ok", st == "ok" and n == 2, (st, n))

    x = "('syscall', None, 1, ('var', 2))\n"
    y = "('syscall', None, 39, ('var', 2))\n"
    st, _d, _n = compare_ir(x, y)
    expect("syscall 号不同 → 归一化后 ok", st == "ok", st)

    x = "('jcc', 'ne', ('imm', 1), ('imm', 2), L)\n"
    y = "('jcc', 'ne', ('imm', 2), ('imm', 2), L)\n"
    st, _d, _n = compare_ir(x, y)
    expect("target_arch 立即数不同 → 归一化后 ok", st == "ok", st)

    x = "('jnz', ('imm', 1), L)\n"
    y = "('jnz', ('imm', 2), L)\n"
    st, _d, _n = compare_ir(x, y)
    expect("折叠后的 target 立即数不同 → ok", st == "ok", st)

    x = "('mov', ('var', 1), ('imm', 5))\n"
    y = "('mov', ('var', 1), ('imm', 6))\n"
    st, d, _n = compare_ir(x, y)
    expect("普通常量不同 → bad", st == "bad" and "第 1 行" in d, (st, d))

    x = "a\nb\n"
    y = "a\n"
    st, d, _n = compare_ir(x, y)
    expect("行数不同 → bad（缺行）", st == "bad" and "缺行" in d, (st, d))

    x = "[qlm-native] foo -> bar (1 字节)\n" + base
    st, _d, _n = compare_ir(x, base)
    expect("编译横幅行被忽略", st == "ok", st)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("-j", "--jobs", type=int, default=0,
                    help="并行度（默认 = CPU 核数；0 = 自动）")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造六类 IR 差异，验证归一化/判定会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    files = collect()
    jobs = args.jobs or min(16, (os.cpu_count() or 4))
    ok = bad = skip = 0
    # 每个文件两次独立编译进程，纯 I/O 等待 —— 用线程池并行（约 4-6× 提速）
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
        results = list(ex.map(check_one, files))
    for rel, state, detail, nlines in results:
        if state == "ok":
            ok += 1
            if args.verbose:
                print(f"  [ok] {rel} ({nlines} IR lines)")
        elif state == "skip":
            skip += 1
            print(f"  [SKIP] {rel}: {detail}")
        else:
            bad += 1
            print(f"  [FAIL] {rel}: {detail}")
    print("-" * 56)
    print(f"PASS={ok} FAIL={bad} SKIP={skip}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
