#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scalar2_divc_magic_model.py —— v5.64（task-7）有符号常数除法定式的**模型级**验证。

背景：`bootstrap/qlmc/qlmc.qma` 的 `_emit_divc` 在 v5.64 把有符号常数 DIV/MOD
改成 gcc 同形定式（不再取 |x|）：

    m, s  = _divc_magic(d)                    # qlmc 原有魔数公式
    q     = ((high_signed(x*m) + x) >> s) - (x >> 63)    # sar 63 → 0 / -1

    即  q = ((hs(x*m) + x) sar s) + (x < 0 ? 1 : 0)
        r = x - q*d

这里用 Python 精确复刻 **qlmc 的 64 位回绕语义**（movabs/mul/imul/add/sar/imul
imm 各自的宽度与有符号性），对 C 的向零截断除法/取模逐位比对。它不能替代
`tests/scalar2_test.py`（那是产物级夹具），但能把"魔数公式在哪些 d 上成立"
这件事从"读起来像对"变成"全边界逐位相等"。

覆盖（确定性，无随机种子漂移）：
  * 除数：3..5000 里所有**非 2 的幂**、[5001, 2^31) 里 300 个确定性伪随机、
    以及 1000003（b74 的 `% 1000003`）、2147483647、2147483645、2^30+1；
  * 被除数：INT64 边界（MIN/MAX/±2^31/±2^32/0/±1…）+ 每除数 2000 个确定性伪随机；
  * 另对 d=3/5/7/9/11/13/25/100/1000003/2147483647 做 x ∈ [-300000, 300000] 穷举。

2 的幂由 `_emit_divc` 更早的分支（移位/掩码）处理，永不进本定式，故排除。

用法：python3 tests/scalar2_divc_magic_model.py [--quick]
退出码：0 = 全部逐位相等；1 = 有反例（打印前几个）。
"""
import random
import sys

M64 = 1 << 64
MASK = M64 - 1
S63 = 1 << 63


def wrap64(v):
    v &= MASK
    return v - M64 if v >= S63 else v


def signed64(v):
    v &= MASK
    return v - M64 if v >= S63 else v


def tdiv(a, b):
    """C 的向零截断除法（qlmc 的整数除法同口径）。"""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def divc_magic(d):
    """复刻 qlmc `_divc_magic`（+ `_emit_divc` 里的同公式），d >= 2。

    全部步骤按 int64 回绕：qlmc 的 + - * << 都是 64 位补码运算。
    """
    imin = -S63
    q63 = -tdiv(imin, d)
    r63 = wrap64(imin - wrap64(q63 * d))
    q64 = wrap64(2 * q63 + tdiv(wrap64(2 * r63), d))
    r64 = wrap64(0 - wrap64(q64 * d))
    s = (d - 1).bit_length() - 1          # 最小 l 使 2^l >= d，s = l-1
    term = tdiv(wrap64(wrap64(r64 << s) + d - 1), d)
    m = wrap64(wrap64(q64 << s) + term)
    return m, s


def emit_sequence(x, d, m, s, is_mod):
    """精确复刻发射序列（见 SCALAR2-REPORT §2.6）：

        mov rcx, x ; mov r11, rcx ; sar r11, 63
        mov rax, rcx ; movabs rdx, m ; imul rdx        ; rdx = hs(x*m)
        add rdx, rcx ; sar rdx, s ; sub rdx, r11       ; rdx = q
        MOD: imul rdx, rdx, d ; sub rcx, rdx ; ret rcx
        DIV:                                    ret rdx
    """
    x = wrap64(x)
    prod = signed64(x) * signed64(m)      # imul：有符号 128 位积
    rdx = wrap64(prod >> 64)             # 高位（算术右移 = floor）
    rdx = wrap64(rdx + x)                # add rdx, rcx（64 位回绕可比 sar）
    q = wrap64(signed64(rdx) >> s)       # sar rdx, s
    sign = -1 if signed64(x) < 0 else 0  # sar r11, 63
    q = wrap64(q - sign)                 # sub rdx, r11
    if is_mod:
        return signed64(wrap64(x - wrap64(signed64(q) * d)))  # x - q*d
    return signed64(q)


def check(d, xs, bad):
    m, s = divc_magic(d)
    for x in xs:
        qt = tdiv(x, d)
        rt = wrap64(x - wrap64(qt * d))
        qn = emit_sequence(x, d, m, s, False)
        rn = emit_sequence(x, d, m, s, True)
        if qn != qt or rn != signed64(rt):
            bad.append((d, x, qt, qn, signed64(rt), rn))
            return


def main():
    quick = "--quick" in sys.argv
    rng = random.Random(0x5CA1A2)        # 固定种子 = 可复现
    edges = [0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6, 7, -7, 9, -9,
             10, -10, 11, -11, S63 - 1, -S63, -S63 + 1, 1 << 31, -(1 << 31),
             1 << 32, -(1 << 32), 999999999999, -999999999999]

    ds = [d for d in range(3, 5001) if d & (d - 1)]
    ds += [rng.randrange(5001, 1 << 31) for _ in range(60 if quick else 300)]
    ds = [d for d in ds if d & (d - 1)]
    ds += [1000003, 2147483647, 2147483645, (1 << 30) + 1]
    ds = sorted(set(ds))

    nrand = 400 if quick else 2000
    xs = edges + [rng.randrange(-S63, S63) for _ in range(nrand)]
    bad = []
    for d in ds:
        check(d, xs, bad)
        if bad:
            break
    combos = len(ds) * len(xs)
    print(f"[1/2] 除数 {len(ds)} 个 × 被除数 {len(xs)} 个 = {combos} 组："
          + ("FAIL " + str(bad[:5]) if bad else "全部逐位相等"))

    d2 = [3, 5, 7, 9, 11, 13, 25, 100, 1000003, 2147483647]
    bad2 = []
    for d in d2:
        check(d, range(-300000, 300001), bad2)
        if bad2:
            break
    print(f"[2/2] 小被除数穷举 d∈{d2} × x∈[-3e5,3e5]："
          + ("FAIL " + str(bad2[:5]) if bad2 else "全部逐位相等"))

    if bad or bad2:
        return 1
    print("OK：有符号魔数定式（gcc 同形、无 abs）在覆盖范围内与 C 向零截断逐位相等")
    return 0


if __name__ == "__main__":
    sys.exit(main())
