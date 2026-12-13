#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64 扩展指令（EncA64 的 58 个方法里可单条验证的部分）与 GNU as 对拍。

## 为什么单独一个脚本

`tools/dev/verify_arm64_enc.py` 只盖 `qlm_arm64_enc.py` 的 23 个公开纯
函数（那 23 条已经 23/23 与 GNU as 一致）。A64-1 的编码器还移植了
`qlm_arm64.py` 里 `EncA64` 的纯指令方法（逻辑/乘除/移位/访存/原子/屏障），
这些方法此前没有 GNU as 基线 —— 本次对拍就抓到一个真错：

    csel 原来发 0x1A800000（sf=0，W 形态），GNU as 对 `csel x0,...`
    给的是 0x9A800000（sf=1）。W 形态会清掉高 32 位，sdiv 的余数在
    INT64_MIN 附近会错。已在 qlm_arm64.py 修正。

Quelmara 侧与这些方法的逐字节一致由 `a64_enc_diff.py`（180 组）保证；
本脚本负责"Python EncA64 == GNU as"这一半，两者串起来才是完整传递链。

## 用法

    python3 tools/dev/a64_enc_gnu_as.py

依赖：aarch64-linux-gnu-as / ld / objcopy（与 verify_arm64_enc.py 相同）。
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))
sys.path.insert(0, HERE)

import qlm_arm64 as M              # noqa: E402
import verify_arm64_enc as V       # noqa: E402


# (GNU as 源码, EncA64 方法, 参数)
CASES = [
    ("and x6, x7, x8", "and_rr", (6, 7, 8)),
    ("orr x1, x2, x3", "orr", (1, 2, 3)),
    ("eor x4, x5, x6", "eor", (4, 5, 6)),
    ("orn x7, x8, x9", "orn", (7, 8, 9)),
    ("mul x10, x11, x12", "mul", (10, 11, 12)),
    ("umulh x13, x14, x15", "umulh", (13, 14, 15)),
    ("sdiv x16, x17, x18", "sdiv", (16, 17, 18)),
    ("lsl x19, x20, x21", "lslv", (19, 20, 21)),
    ("lsr x22, x23, x24", "lsrv", (22, 23, 24)),
    ("asr x25, x26, x27", "asrv", (25, 26, 27)),
    ("lsl x0, x1, #1", "lsl_i", (0, 1, 1)),
    ("lsl x2, x3, #63", "lsl_i", (2, 3, 63)),
    ("lsr x6, x7, #1", "lsr_i", (6, 7, 1)),
    ("lsr x8, x9, #63", "lsr_i", (8, 9, 63)),
    ("asr x12, x13, #1", "asr_i", (12, 13, 1)),
    ("asr x14, x15, #63", "asr_i", (14, 15, 63)),
    ("blr x0", "blr", (0,)),
    ("csel x0, x1, x2, eq", "csel", (0, 1, 2, 0)),
    ("csel xzr, x0, x1, al", "csel", (31, 0, 1, 14)),
    ("subs x3, x4, x5", "subs_rr", (3, 4, 5)),
    ("subs x6, x7, #0xfff", "subs_imm", (6, 7, 0xFFF)),
    ("ldur x0, [x1, #-256]", "ldur", (0, 1, -256)),
    ("ldur x0, [x1, #255]", "ldur", (0, 1, 255)),
    ("stur x0, [x1, #-8]", "stur", (0, 1, -8)),
    ("ldr x0, [x1, x2, lsl #3]", "ldr_reg", (0, 1, 2)),
    ("str x3, [x4, x5, lsl #3]", "str_reg", (3, 4, 5)),
    ("ldrb w6, [x7, x8]", "ldrb_reg", (6, 7, 8)),
    ("strb w9, [x10, x11]", "strb_reg", (9, 10, 11)),
    ("stp x0, x1, [x2]", "stp", (0, 1, 2, 0)),
    ("stp x3, x4, [x5, #504]", "stp", (3, 4, 5, 504)),
    ("ldp x0, x1, [x2]", "ldp", (0, 1, 2, 0)),
    ("ldp x3, x4, [x5, #-512]", "ldp", (3, 4, 5, -512)),
    ("ldaxr x0, [x1]", "ldaxr", (0, 1)),
    ("stlxr w0, x1, [x2]", "stlxr", (0, 1, 2)),
    ("ldar x0, [x1]", "ldar", (0, 1)),
    ("stlr x0, [x1]", "stlr", (0, 1)),
    ("clrex", "clrex", ()),
    ("dmb ish", "dmb_ish", ()),
    ("yield", "yield_", ()),
    ("mrs x0, cntvct_el0", "mrs_cntvct", (0,)),
    ("cset x0, eq", "cset", (0, 0)),
]


def _assemble(asm, tmp):
    """as -> ld(-Ttext=0) -> objcopy，返回 .text 的原始字节。"""
    src = os.path.join(tmp, "case.s")
    obj = os.path.join(tmp, "case.o")
    elf = os.path.join(tmp, "case.elf")
    raw = os.path.join(tmp, "case.bin")
    with open(src, "w", encoding="utf-8") as f:
        f.write(".text\n.global _start\n_start:\n" + asm + "\n")
    for cmd in ([V.AS, "-o", obj, src],
                [V.LD, "-Ttext=0x0", "-o", elf, obj],
                [V.OBJCOPY, "-O", "binary", "-j", ".text", elf, raw]):
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f"{cmd[0]} 失败：{p.stderr.strip()}\n{asm}")
    with open(raw, "rb") as f:
        return f.read()


def main():
    missing = [n for n, v in (("as", V.AS), ("ld", V.LD),
                              ("objcopy", V.OBJCOPY)) if not v]
    if missing:
        raise SystemExit("缺少交叉 binutils：" + ", ".join(missing))

    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        for asm, meth, args in CASES:
            e = M.EncA64()
            getattr(e, meth)(*args)
            ours = e.words[0].to_bytes(4, "little")
            ref = _assemble(asm, tmp)[:4]
            if ours != ref:
                print(f"DIFF {asm}: EncA64 {ours.hex()} != GNU as {ref.hex()}")
                fails += 1

        # ADRP+ADD 两字窗口：pc=0，target=0x1234（页差 1、低 12 位 0x234）。
        asm = ("adrp x9, target\nadd x9, x9, :lo12:target\n"
               ".org 0x1234\ntarget:\nnop")
        ref = _assemble(asm, tmp)[:8]
        ours = b"".join(w.to_bytes(4, "little")
                        for w in M.EncA64.adrp_add_words(9, 0, 0x1234))
        if ours != ref:
            print(f"DIFF adrp_add: EncA64 {ours.hex()} != GNU as {ref.hex()}")
            fails += 1

    total = len(CASES) + 1
    print(f"== {total - fails}/{total} 条扩展指令与 GNU as 逐字节一致 ==")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
