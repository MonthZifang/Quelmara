#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64 编码器差分：Quelmara 侧 vs stage-0 Python 侧，逐字节。

## 为什么需要它

A64-1 第一步把 `tools/stage0/qlm_arm64_enc.py` 的 23 个纯函数（以及
`tools/stage0/qlm_arm64.py` 里 `EncA64` 的纯指令方法）移植进
`bootstrap/qlmc/qlmc.qma`。移植的判据不是"能编过"，而是**同一组操作数
产出同一个 32 位指令字**。Python 侧已经用 GNU as 逐条对拍过
（`tools/dev/verify_arm64_enc.py`：23/23 一致），所以这里做的是
"Quelmara == Python" 的传递验证；额外指令再用 GNU as 抽检。

## Quelmara 侧怎么说话

qlmc 的自检模式：

    qlmc a64-enc-selftest

逐行打印

    <case_name> <arg1> <arg2> ... | <word1> <word2> ...

参数与结果都是十进制（qlmc 没有十六进制格式化；十进制避免实现分歧）。
本脚本按 case_name 查同一组参数在 Python 侧的编码，按小端拆成 32 位字，
与右侧逐字比较。`mov_imm` / `adrp_add` 是多字，`fix_*` 打的是整段字节。

## 用法

    python3 tools/dev/a64_enc_diff.py --emit-body        # 生成 _a64_selftest 的函数体
    python3 tools/dev/a64_enc_diff.py --run build/.../qlmc_elf
    python3 tools/dev/a64_enc_diff.py --run build/qlmc.exe    # PE：Linux 上自动走 wine

`--run` 的 rc：0 = 全部一致；1 = 有差异/缺用例；2 = 环境错误。
"""

import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))

import qlm_arm64_enc as A          # noqa: E402
import qlm_arm64 as ARM            # noqa: E402


def words_of(raw):
    """bytes -> [uint32 LE, ...]（长度必须是 4 的倍数）。"""
    if len(raw) % 4:
        raise ValueError(f"编码长度 {len(raw)} 不是 4 的倍数")
    return [int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw), 4)]


# case = (name, qfunc, args, expected_kind)
#   expected_kind: ("a", pyfunc_name) 或 ("e", EncA64 方法名)
#   特例 kind: "mov_imm" / "adrp_add" / "fix"
CASES = []


def _case(name, qfunc, args, kind):
    CASES.append({"name": name, "q": qfunc, "args": tuple(args), "kind": kind})


def _a(name, qfunc, args, pyfunc=None):
    _case(name, qfunc, args, ("a", pyfunc or qfunc.replace("_a64_", "")))


# ---------------------------------------------------------------------------
# 23 个核心纯函数（qlm_arm64_enc.py:133-490）
# ---------------------------------------------------------------------------

for name, args in [
    ("movz_16", (0, 0x1234, 16)),
    ("movz_0", (30, 0, 0)),
    ("movz_48", (31, 0xFFFF, 48)),
    ("movz_32", (7, 0x8000, 32)),
]:
    _a(name, "_a64_movz", args)

for name, args in [
    ("movk_48", (1, 0xABCD, 48)),
    ("movk_0", (31, 0, 0)),
    ("movk_16", (9, 0xFFFF, 16)),
]:
    _a(name, "_a64_movk", args)

for name, args in [
    ("mov_23", (2, 3)),
    ("mov_310", (31, 0)),
    ("mov_031", (0, 31)),
]:
    _a(name, "_a64_mov", args)

for name, args in [
    ("mov_imm_0", (0, 0)),
    ("mov_imm_big", (9, 0x123456789ABCDEF0)),
    ("mov_imm_neg1", (10, -1)),
    ("mov_imm_32_33", (11, 0x0000000100000000)),
    ("mov_imm_16", (12, 0xFFFF)),
    ("mov_imm_33", (13, 0x100000000)),
    ("mov_imm_int64min", (14, -(1 << 63))),
]:
    _case(name, "_a64_print_mov_imm", args, "mov_imm")

for name, args in [
    ("add_imm_123", (4, 5, 0x123, 0)),
    ("add_imm_lsl12", (9, 10, 1, 1)),
    ("add_imm_f12", (0, 31, 0xFFF, 0)),
    ("add_imm_xzr", (31, 0, 0, 1)),
]:
    _a(name, "_a64_add_imm", args)

for name, args in [
    ("add_reg_5", (6, 7, 8, 5)),
    ("add_reg_63", (0, 1, 2, 63)),
    ("add_reg_0", (31, 31, 31, 0)),
]:
    _a(name, "_a64_add_reg", args)

for name, args in [
    ("sub_imm_321", (11, 12, 0x321, 0)),
    ("sub_imm_lsl12", (0, 1, 0xFFF, 1)),
    ("sub_imm_0", (31, 31, 0, 0)),
]:
    _a(name, "_a64_sub_imm", args)

for name, args in [
    ("sub_reg_7", (13, 14, 15, 7)),
    ("sub_reg_63", (0, 1, 2, 63)),
]:
    _a(name, "_a64_sub_reg", args)

_a("add_alias_0", "_a64_add", (6, 7, 8, 0))
_a("add_alias_63", "_a64_add", (31, 0, 1, 63))
_a("sub_alias_0", "_a64_sub", (13, 14, 15, 0))
_a("sub_alias_1", "_a64_sub", (0, 31, 2, 1))

for name, args in [
    ("cmp_reg_0", (17, 18, 0)),
    ("cmp_reg_63", (31, 0, 63)),
    ("cmp_reg_1", (0, 31, 1)),
]:
    _a(name, "_a64_cmp", args)

for name, args in [
    ("cmp_imm_100", (16, 0x100, 0)),
    ("cmp_imm_lsl12", (0, 0xFFF, 1)),
    ("cmp_imm_0", (31, 0, 0)),
]:
    _a(name, "_a64_cmp_imm", args)

for name, args in [
    ("ldr_24", (19, 20, 24)),
    ("ldr_0", (0, 31, 0)),
    ("ldr_max", (31, 0, 32760)),
]:
    _a(name, "_a64_ldr", args)

for name, args in [
    ("str_32", (21, 22, 32)),
    ("str_max", (31, 31, 32760)),
    ("str_8", (0, 1, 8)),
]:
    _a(name, "_a64_str", args)

for name, args in [
    ("ldr_lit_8", (23, 0, 8)),
    ("ldr_lit_max", (0, 0x1000, 0x1000 + 4 * 0x3FFFF)),
    ("ldr_lit_min", (0, 0x1000, 0x1000 - 4 * 0x40000)),
]:
    _a(name, "_a64_ldr_literal", args)

for name, args in [
    ("adr_8", (24, 0, 8)),
    ("adr_max", (0, 0x1000, 0x1000 + 0xFFFFF)),
    ("adr_min", (0, 0x1000, 0x1000 - 0x100000)),
]:
    _a(name, "_a64_adr", args)

for name, args in [
    ("adrp_1page", (25, 0, 0x1000)),
    ("adrp_max", (0, 0, 0xFFFFF000)),
    ("adrp_min", (0, 0x100000000, 0)),
]:
    _a(name, "_a64_adrp", args)

for name, args in [
    ("b_8", (0, 8)),
    ("b_min", (0x1000, 0x1000 - 4 * 0x2000000)),
    ("b_max", (0, 4 * 0x1FFFFFF)),
]:
    _a(name, "_a64_b", args)

for name, args in [
    ("bl_8", (0, 8)),
    ("bl_max", (0x1000, 0x1000 + 4 * 0x1FFFFFF)),
]:
    _a(name, "_a64_bl", args)

for cond in range(16):
    _a(f"b_cond_{cond}", "_a64_b_cond", (0, 8, cond))
_a("b_cond_min", "_a64_b_cond", (0x1000, 0x1000 - 4 * 0x40000, 3))
_a("b_cond_max", "_a64_b_cond", (0, 4 * 0x3FFFF, 14))

for rn in (30, 19, 0, 31):
    _a(f"ret_{rn}", "_a64_ret", (rn,))
for imm in (0, 0xFFFF, 1):
    _a(f"svc_{imm}", "_a64_svc", (imm,))
_a("nop", "_a64_nop", ())

# ---------------------------------------------------------------------------
# EncA64 的纯指令方法（qlm_arm64.py:83-283；不含 labels/fixup 状态）
# ---------------------------------------------------------------------------

# mov_rr 在 qlmc 侧就是 _a64_mov（同一编码），单独给个用例名。
_case("enc_mov_rr", "_a64_mov", (2, 3), ("e", "mov_rr"))

_EXTRA = [
    ("and_rr", "and_rr", [(6, 7, 8), (31, 0, 31)]),
    ("orr", "orr", [(1, 2, 3), (31, 31, 31)]),
    ("eor", "eor", [(4, 5, 6), (0, 31, 1)]),
    ("orn", "orn", [(7, 8, 9), (31, 0, 31)]),
    ("mul", "mul", [(10, 11, 12), (31, 0, 1)]),
    ("umulh", "umulh", [(13, 14, 15), (0, 1, 2)]),
    ("sdiv", "sdiv", [(16, 17, 18), (31, 0, 1)]),
    ("lslv", "lslv", [(19, 20, 21), (31, 0, 1)]),
    ("lsrv", "lsrv", [(22, 23, 24), (31, 0, 1)]),
    ("asrv", "asrv", [(25, 26, 27), (31, 0, 1)]),
    ("lsl_i", "lsl_i", [(0, 1, 0), (2, 3, 63), (4, 5, 31)]),
    ("lsr_i", "lsr_i", [(6, 7, 0), (8, 9, 63), (10, 11, 1)]),
    ("asr_i", "asr_i", [(12, 13, 0), (14, 15, 63), (16, 17, 7)]),
    ("blr", "blr", [(0,), (19,), (30,)]),
    ("csel", "csel", [(0, 1, 2, 0), (31, 0, 31, 15)]),
    ("subs_rr", "subs_rr", [(3, 4, 5), (31, 0, 1)]),
    ("subs_imm", "subs_imm", [(6, 7, 0xFFF), (31, 0, 0)]),
    ("cbz", "cbz", [(0,), (31,), (19,)]),
    ("cbnz", "cbnz", [(0,), (31,)]),
    ("ldur", "ldur", [(0, 1, -256), (31, 31, 255), (19, 20, -8)]),
    ("stur", "stur", [(0, 1, -256), (31, 31, 255)]),
    ("ldr_reg", "ldr_reg", [(0, 1, 2), (31, 31, 31)]),
    ("str_reg", "str_reg", [(3, 4, 5), (31, 31, 31)]),
    ("ldrb_reg", "ldrb_reg", [(6, 7, 8), (31, 31, 31)]),
    ("strb_reg", "strb_reg", [(9, 10, 11), (31, 31, 31)]),
    ("stp", "stp", [(0, 1, 2, 0), (31, 30, 29, -256), (3, 4, 5, 504)]),
    ("ldp", "ldp", [(0, 1, 2, 0), (31, 30, 29, -512), (3, 4, 5, 504)]),
    ("ldaxr", "ldaxr", [(0, 1), (31, 31)]),
    ("stlxr", "stlxr", [(0, 1, 2), (31, 31, 31)]),
    ("ldar", "ldar", [(0, 1), (31, 31)]),
    ("stlr", "stlr", [(0, 1), (31, 31)]),
    ("mrs_cntvct", "mrs_cntvct", [(0,), (31,)]),
]
for qn, pn, arglists in _EXTRA:
    for i, args in enumerate(arglists):
        _case(f"enc_{qn}_{i}", f"_a64_{qn}", args, ("e", pn))

# EncA64.cset 只接受它的 COND 表里的条件码（e/ne/ge/l/le/g/b/ae/a/be），
# 其余条件码 Python 侧会 KeyError；Quelmara 侧支持全部 16 个（取反 == ^1）。
for cond in (0, 1, 2, 3, 8, 9, 10, 11, 12, 13):
    _case(f"enc_cset_{cond}", "_a64_cset", (0, cond), ("e", "cset"))
for cond in (0, 15):
    _case(f"enc_bcond_ph_{cond}", "_a64_bcond_ph", (cond,), ("e", "bcond"))

for name, args in [("clrex", ()), ("dmb_ish", ()), ("yield", ())]:
    qn = {"clrex": "_a64_clrex", "dmb_ish": "_a64_dmb_ish",
          "yield": "_a64_yield"}[name]
    pn = {"clrex": "clrex", "dmb_ish": "dmb_ish", "yield": "yield_"}[name]
    _case(f"enc_{name}", qn, args, ("e", pn))

for i, args in enumerate([(25, 0, 0x1000), (0, 0x1000, 0x1234),
                          (9, 0x400000, 0x7FFFFF)]):
    _case(f"adrp_add_{i}", "_a64_print_adrp_add", args, "adrp_add")

# ---------------------------------------------------------------------------
# 状态机原语：整段字节对拍（placeholder -> patch -> 最终字节）
# ---------------------------------------------------------------------------

FIX_CASES = [
    # name, qfunc, args, python builder
    ("fix_b26", "_a64_print_fix_b26", (0x400000, 0x400008),
     lambda: words_of(A.b(0x400000, 0x400008)) + [0xD503201F, 0xD503201F]),
    ("fix_b19", "_a64_print_fix_b19", (0x400000, 0x400008, 1),
     lambda: words_of(A.b_cond(0x400000, 0x400008, 1)) + [0xD503201F, 0xD503201F]),
    ("fix_ldr19", "_a64_print_fix_ldr19", (0x400000, 0x400010, 23),
     lambda: words_of(A.ldr_literal(23, 0x400000, 0x400010)) + [0xD503201F]),
    ("fix_adrp_add", "_a64_print_fix_adrp_add", (9, 0x400000, 0x401234),
     lambda: ARM.EncA64.adrp_add_words(9, 0x400000, 0x401234)),
]
for name, qn, args, _ in FIX_CASES:
    _case(name, qn, args, "fix")


def expected_words(case):
    """按 case 规格算 Python 侧期望（words 列表）。"""
    kind = case["kind"]
    args = case["args"]
    if kind == "mov_imm":
        return words_of(A.mov_imm(*args))
    if kind == "adrp_add":
        return ARM.EncA64.adrp_add_words(*args)
    if kind == "fix":
        for n, _, _, builder in FIX_CASES:
            if n == case["name"]:
                return builder()
        raise KeyError(case["name"])
    tag, pyname = kind
    if tag == "a":
        return words_of(getattr(A, pyname)(*args))
    if tag == "e":
        e = ARM.EncA64()
        # 标签/分支方法在 EncA64 里还要一个 label 参数；这里只比占位字本身，
        # 所以传 0（不 resolve）。
        if pyname in ("cbz", "cbnz"):
            getattr(e, pyname)(*args, 0)
        elif pyname == "bcond":
            e.bcond(args[0], 0)
        else:
            getattr(e, pyname)(*args)
        return list(e.words)
    raise ValueError(f"未知 case kind {kind!r}")


# ---------------------------------------------------------------------------
# 生成 Quelmara 自检函数体
# ---------------------------------------------------------------------------

def _case_lines(cases):
    out = []
    for c in cases:
        args = c["args"]
        argtxt = ", ".join(str(x) for x in args)
        sep = ", " if argtxt else ""
        if c["kind"] in ("mov_imm", "adrp_add"):
            out.append(f'    {c["q"]}("{c["name"]}", {argtxt})')
        elif c["kind"] == "fix":
            out.append(f"    {c['q']}({argtxt})")
        else:
            n = len(args)
            out.append(f'    _a64_case{n}("{c["name"]}"{sep}{argtxt}, '
                       f'{c["q"]}({argtxt}))')
    return out


def emit_body(group=20):
    """生成 _a64_selftest 的函数族。

    **必须分组**：qlmc 的 `_frame_bytes` 上限是 416 槽，186 个 case 塞进
    一个函数实测需要 417 槽（连 qlmc 自己都编不过）。每个 case 至少占
    1-2 个临时槽；按 20 个一组切开后每组约 40 槽，远低于上限。
    """
    chunks = [CASES[i:i + group] for i in range(0, len(CASES), group)]
    out = []
    for gi, chunk in enumerate(chunks):
        out.append(f"fn _a64_selftest_g{gi}() {{")
        out.extend(_case_lines(chunk))
        out.append("}")
        out.append("")
    out.append("fn _a64_selftest() {")
    for gi in range(len(chunks)):
        out.append(f"    _a64_selftest_g{gi}()")
    out.append("}")
    return "\n".join(out)

# ---------------------------------------------------------------------------
# 运行 + 比较
# ---------------------------------------------------------------------------

def tool_cmd(path):
    """把 qlmc 可执行文件变成 argv 前缀：.py → python，ELF → 直接跑，其余 → wine。

    CI 的 `elfdiff` job 里 qlmc 只有 PE 产物，Linux 上必须经 wine 才能执行
    `a64-enc-selftest`；与 a64_fn_prologue_test.py / a64_arch_test.py 同一口径。
    """
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt":
        return [path]
    try:
        with open(path, "rb") as f:
            is_elf = f.read(4) == b"\x7fELF"
    except OSError:
        is_elf = False
    if is_elf:
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit("FAIL：Linux 上执行 qlmc 的 PE 产物需要 wine")
    return [wine, path]


def run_selftest(exe):
    env = dict(os.environ, WINEDEBUG="-all") if os.name != "nt" else None
    p = subprocess.run(tool_cmd(exe) + ["a64-enc-selftest"],
                       capture_output=True, text=True, timeout=300, env=env)
    return p


def parse_output(text):
    got = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "|" not in line:
            raise ValueError(f"无法解析的自检行：{line!r}")
        left, right = line.split("|", 1)
        toks = left.split()
        if not toks:
            raise ValueError(f"空 case 名：{line!r}")
        name = toks[0]
        args = tuple(int(x) for x in toks[1:])
        words = [int(x) for x in right.split()]
        if name in got:
            raise ValueError(f"重复的 case 名：{name}")
        got[name] = (args, words)
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--emit-body", action="store_true",
                    help="打印 _a64_selftest 的函数体（供粘贴/核对）")
    ap.add_argument("--run", metavar="EXE",
                    help="运行 qlmc a64-enc-selftest 并比较")
    a = ap.parse_args()
    if a.emit_body:
        print(emit_body())
        return 0
    if not a.run:
        ap.error("要么 --emit-body，要么 --run <exe>")

    p = run_selftest(a.run)
    if p.returncode != 0:
        sys.stderr.write(p.stdout)
        sys.stderr.write(p.stderr)
        print(f"FAIL: 自检进程 rc={p.returncode}")
        return 1
    got = parse_output(p.stdout)
    bad = 0
    missing = 0
    checked = 0
    for c in CASES:
        name = c["name"]
        exp = expected_words(c)
        if name not in got:
            print(f"MISSING {name}: 期望 {len(exp)} 字")
            missing += 1
            continue
        args, act = got[name]
        if list(args) != list(c["args"]):
            print(f"ARGS    {name}: Quelmara {args} != Python {c['args']}")
            bad += 1
            continue
        if act != exp:
            print(f"DIFF    {name}: Quelmara {[hex(x) for x in act]} != "
                  f"Python {[hex(x) for x in exp]}")
            bad += 1
            continue
        checked += 1
    extra = sorted(set(got) - {c["name"] for c in CASES})
    for name in extra:
        print(f"EXTRA   {name}: Quelmara 多出的 case")
        bad += 1
    print(f"== {checked}/{len(CASES)} 组逐字节一致；缺 {missing}；"
          f"差异/多余 {bad} ==")
    return 0 if (bad == 0 and missing == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
