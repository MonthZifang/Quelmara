#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Quelmara AArch64 stage-1 指令编码器（独立、零依赖）
==================================================
本模块只做一件事：把一条 AArch64 指令编码成 **4 字节小端机器码**。
每个公开函数对应一条真实指令（`mov_imm` 是伪指令展开，见下），返回值
一律是 `bytes`（长度 4）；不持有汇编状态、不做重定位、不 import 项目里
任何其它模块。

与 `tools/stage0/qlm_arm64.py` 的关系
------------------------------------
那个文件是 v1.x 留下的完整 AArch64 发射器（被 `qlm_cli --target arm64`
引用，内部直接拼 word 且依赖 qlm_native）。本阶段按用户路线从零做
"裸 syscall + 静态 PIE" 的新后端，先只交付可独立验证的编码层；为避免
打断现有 `--target arm64`，新编码器放在本文件，不覆盖旧发射器。

设计约束
--------
* 只做 64 位（X 寄存器）形态；不发射 W 形态。
* 纯函数：`result = f(...)`，同样的参数永远得到同样的 4 字节。
* 分支 / PC 相对指令显式接收 **pc 与 target 的绝对字节地址**，
  由调用方（汇编器 / ELF 写出器）负责布局。这样编码函数本身无状态，
  可以直接用 GNU as 的参考字节逐条对拍。

位域记号（ARM ARM DDI 0487，C4.1 编码规则 + C6.2 指令页）
---------------------------------------------------------
注释按 `31 | 30:29 | ... | 4:0` 写位段，`sf=1` 表示 64 位。
所有立即数在注释里给出是否有符号与范围。

AArch64 Linux 系统调用约定（hello world 用）
--------------------------------------------
  x8 = syscall number, x0..x5 = 参数, 返回值在 x0, 指令 `svc #0`
  write = 64  (x0=fd, x1=buf, x2=len)
  exit  = 93  (x0=status)
"""

import builtins
import struct

# ---------------------------------------------------------------------------
# 寄存器编号（编码层面只看 5 位编号；31 在多数指令里是 XZR，在访存里是 SP）
# ---------------------------------------------------------------------------
X0, X1, X2, X3, X4, X5, X6, X7 = 0, 1, 2, 3, 4, 5, 6, 7
X8, X9, X10, X11, X12, X13, X14, X15 = 8, 9, 10, 11, 12, 13, 14, 15
X16, X17, X18, X19, X20, X21, X22, X23 = 16, 17, 18, 19, 20, 21, 22, 23
X24, X25, X26, X27, X28, X29, X30 = 24, 25, 26, 27, 28, 29, 30
SP = 31
XZR = 31
LR = 30
FP = 29

# 条件码（B.cond / CSEL 等共用）
COND = {
    "eq": 0x0, "ne": 0x1,
    "cs": 0x2, "hs": 0x2,          # unsigned >=
    "cc": 0x3, "lo": 0x3,          # unsigned <
    "mi": 0x4, "pl": 0x5,
    "vs": 0x6, "vc": 0x7,
    "hi": 0x8, "ls": 0x9,          # unsigned > / <=
    "ge": 0xA, "lt": 0xB,          # signed >= / <
    "gt": 0xC, "le": 0xD,          # signed > / <=
    "al": 0xE, "nv": 0xF,
}

__all__ = [
    "X0", "X1", "X2", "X3", "X4", "X5", "X6", "X7",
    "X8", "X9", "X10", "X11", "X12", "X13", "X14", "X15",
    "X16", "X17", "X18", "X19", "X20", "X21", "X22", "X23",
    "X24", "X25", "X26", "X27", "X28", "X29", "X30",
    "SP", "XZR", "LR", "FP", "COND",
    "movz", "movk", "mov", "mov_imm",
    "add", "add_imm", "add_reg", "sub", "sub_imm", "sub_reg",
    "cmp", "cmp_imm",
    "ldr", "ldr_literal", "str",
    "adr", "adrp", "b", "bl", "b_cond", "ret", "svc", "nop",
]


# ---------------------------------------------------------------------------
# 参数校验
# ---------------------------------------------------------------------------

def _reg(r, name="Rd"):
    """校验 5 位寄存器编号 0..31。"""
    if isinstance(r, bool) or not isinstance(r, int):
        raise TypeError(f"{name} 必须是寄存器编号 int，得到 {r!r}")
    if not 0 <= r <= 31:
        raise ValueError(f"{name}={r} 超出 0..31")
    return r


def _uimm(v, bits, name):
    """校验无符号立即数 v ∈ [0, 2**bits)。"""
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name} 必须是无符号 int，得到 {v!r}")
    if not 0 <= v < (1 << bits):
        raise ValueError(f"{name}={v} 超出 [0, {1 << bits})")
    return v


def _simm(v, bits, name):
    """校验有符号立即数 v ∈ [-2**(bits-1), 2**(bits-1))。"""
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name} 必须是有符号 int，得到 {v!r}")
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1))
    if not lo <= v < hi:
        raise ValueError(f"{name}={v} 超出 [{lo}, {hi})")
    return v


def _pack(word):
    """32 位指令字 -> 4 字节小端。AArch64 指令固定 4 字节、固定小端。"""
    return struct.pack("<I", word & 0xFFFFFFFF)


def _pc_rel_word(pc, target, bits, name):
    """计算 PC 相对、以 4 字节为单位的有符号字段（B/BL/B.cond/LDR literal）。"""
    if isinstance(pc, bool) or not isinstance(pc, int):
        raise TypeError(f"pc 必须是绝对地址 int，得到 {pc!r}")
    if isinstance(target, bool) or not isinstance(target, int):
        raise TypeError(f"target 必须是绝对地址 int，得到 {target!r}")
    delta = target - pc
    if delta & 3:
        raise ValueError(f"{name}: target-pc={delta} 不是 4 的倍数")
    return _simm(delta >> 2, bits, f"{name} imm{bits}")


# ---------------------------------------------------------------------------
# 立即数搬运
# ---------------------------------------------------------------------------

def movz(rd, imm16, shift=0):
    """MOVZ Xd, #imm16, LSL #shift —— Move wide with zero。

    31 | 30:29 | 28:23  | 22:21 | 20:5  | 4:0
    sf | opc=10| 100101 | hw    | imm16 | Rd
    sf=1（64 位）；hw=shift/16 ∈ {0,1,2,3}，shift ∈ {0,16,32,48}；
    imm16 无符号 16 位。效果：Xd = imm16 << shift，其余位清零。
    """
    _reg(rd, "Rd")
    _uimm(imm16, 16, "imm16")
    if shift not in (0, 16, 32, 48):
        raise ValueError(f"MOVZ shift={shift} 必须是 0/16/32/48")
    hw = shift >> 4
    word = 0xD2800000 | (hw << 21) | (imm16 << 5) | rd
    return _pack(word)


def movk(rd, imm16, shift=0):
    """MOVK Xd, #imm16, LSL #shift —— Move wide with keep。

    31 | 30:29 | 28:23  | 22:21 | 20:5  | 4:0
    sf | opc=11| 100101 | hw    | imm16 | Rd
    只替换 16 位半字，其余位保持；常与 MOVZ 配合构造 64 位常数。
    """
    _reg(rd, "Rd")
    _uimm(imm16, 16, "imm16")
    if shift not in (0, 16, 32, 48):
        raise ValueError(f"MOVK shift={shift} 必须是 0/16/32/48")
    hw = shift >> 4
    word = 0xF2800000 | (hw << 21) | (imm16 << 5) | rd
    return _pack(word)


def mov(rd, rm):
    """MOV Xd, Xm —— 寄存器别名，编码为 ORR Xd, XZR, Xm。

    31 | 30:29 | 28:24 | 23:22 | 21 | 20:16 | 15:10 | 9:5 | 4:0
    sf | opc=01| 01010 | 00    | 0  | Rm    | 000000| 11111(Rn=XZR) | Rd
    即 ORR (shifted register) 的别名：Rd = XZR | Rm。
    """
    _reg(rd, "Rd")
    _reg(rm, "Rm")
    word = 0xAA0003E0 | (rm << 16) | rd
    return _pack(word)


def mov_imm(rd, value):
    """MOV Xd, #value —— 伪指令，展开成 1..4 条 MOVZ/MOVK（返回 4..16 字节）。

    这是本模块唯一返回多于 4 字节的函数：AArch64 没有单条 64 位立即数
    MOV，汇编器 `mov xN, #imm64` 也是这个展开。策略：最低的非零 16 位
    半字用 MOVZ，其余非零半字用 MOVK；value=0 时只发 MOVZ #0。
    注意：不是最短编码（例如全 1 可以用 MOVN 一条），但语义精确。
    """
    _reg(rd, "Rd")
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"value 必须是 int，得到 {value!r}")
    if not -(1 << 63) <= value < (1 << 64):
        raise ValueError(f"value={value} 超出 64 位范围")
    v = value & 0xFFFFFFFFFFFFFFFF
    chunks = [(v >> (16 * i)) & 0xFFFF for i in range(4)]
    nonzero = [i for i, c in enumerate(chunks) if c]
    if not nonzero:
        return movz(rd, 0)
    out = movz(rd, chunks[nonzero[0]], nonzero[0] * 16)
    for i in nonzero[1:]:
        out += movk(rd, chunks[i], i * 16)
    return out


# ---------------------------------------------------------------------------
# 加减 / 比较
# ---------------------------------------------------------------------------

def add_imm(rd, rn, imm12, lsl12=False):
    """ADD Xd, Xn, #imm12{, LSL #12}。

    31 | 30 | 29 | 28:23  | 22 | 21:10 | 9:5 | 4:0
    sf | op | S  | 100010 | sh | imm12 | Rn  | Rd
    sf=1, op=0, S=0；sh=1 表示 imm12 左移 12（即立即数实际是 imm12<<12）。
    imm12 无符号 12 位。
    """
    _reg(rd, "Rd")
    _reg(rn, "Rn")
    _uimm(imm12, 12, "imm12")
    word = (0x91000000 | (int(bool(lsl12)) << 22)
            | (imm12 << 10) | (rn << 5) | rd)
    return _pack(word)


def add_reg(rd, rn, rm, shift=0):
    """ADD Xd, Xn, Xm{, LSL #shift} —— 寄存器形态。

    31 | 30 | 29 | 28:24 | 23:22 | 21 | 20:16 | 15:10 | 9:5 | 4:0
    sf | op | S  | 01011 | 00    | 0  | Rm    | imm6  | Rn  | Rd
    只支持 LSL（shift 类型位 23:22=00），imm6 为 0..63。
    """
    _reg(rd, "Rd")
    _reg(rn, "Rn")
    _reg(rm, "Rm")
    _uimm(shift, 6, "shift")
    word = 0x8B000000 | (rm << 16) | (shift << 10) | (rn << 5) | rd
    return _pack(word)


def sub_imm(rd, rn, imm12, lsl12=False):
    """SUB Xd, Xn, #imm12{, LSL #12}。

    31 | 30 | 29 | 28:23  | 22 | 21:10 | 9:5 | 4:0
    sf | op | S  | 100010 | sh | imm12 | Rn  | Rd
    sf=1, op=1, S=0；sh 语义同 ADD。
    """
    _reg(rd, "Rd")
    _reg(rn, "Rn")
    _uimm(imm12, 12, "imm12")
    word = (0xD1000000 | (int(bool(lsl12)) << 22)
            | (imm12 << 10) | (rn << 5) | rd)
    return _pack(word)


def sub_reg(rd, rn, rm, shift=0):
    """SUB Xd, Xn, Xm{, LSL #shift}。

    31 | 30 | 29 | 28:24 | 23:22 | 21 | 20:16 | 15:10 | 9:5 | 4:0
    sf | op | S  | 01011 | 00    | 0  | Rm    | imm6  | Rn  | Rd
    sf=1, op=1, S=0；只支持 LSL。
    """
    _reg(rd, "Rd")
    _reg(rn, "Rn")
    _reg(rm, "Rm")
    _uimm(shift, 6, "shift")
    word = 0xCB000000 | (rm << 16) | (shift << 10) | (rn << 5) | rd
    return _pack(word)


# 不带后缀的 add/sub 是寄存器形态；立即数形态请显式调用 *_imm。
def add(rd, rn, rm, shift=0):
    """ADD Xd, Xn, Xm{, LSL #shift}（= add_reg 的别名）。"""
    return add_reg(rd, rn, rm, shift)


def sub(rd, rn, rm, shift=0):
    """SUB Xd, Xn, Xm{, LSL #shift}（= sub_reg 的别名）。"""
    return sub_reg(rd, rn, rm, shift)


def cmp(rn, rm, shift=0):
    """CMP Xn, Xm{, LSL #shift} —— SUBS XZR, Xn, Xm 的别名。

    31 | 30 | 29 | 28:24 | 23:22 | 21 | 20:16 | 15:10 | 9:5 | 4:0
    sf | op | S  | 01011 | 00    | 0  | Rm    | imm6  | Rn  | 11111(Rd=XZR)
    只置条件标志，不写回；等价 SUBS XZR, Xn, Xm。
    """
    _reg(rn, "Rn")
    _reg(rm, "Rm")
    _uimm(shift, 6, "shift")
    word = 0xEB00001F | (rm << 16) | (shift << 10) | (rn << 5)
    return _pack(word)


def cmp_imm(rn, imm12, lsl12=False):
    """CMP Xn, #imm12{, LSL #12} —— SUBS XZR, Xn, #imm12 的别名。

    31 | 30 | 29 | 28:23  | 22 | 21:10 | 9:5 | 4:0
    sf | op | S  | 100010 | sh | imm12 | Rn  | 11111(Rd=XZR)
    """
    _reg(rn, "Rn")
    _uimm(imm12, 12, "imm12")
    word = (0xF100001F | (int(bool(lsl12)) << 22)
            | (imm12 << 10) | (rn << 5))
    return _pack(word)


# ---------------------------------------------------------------------------
# 访存
# ---------------------------------------------------------------------------

def ldr(rt, rn, offset):
    """LDR Xt, [Xn, #offset] —— 无符号按 8 缩放偏移。

    31:30 | 29:27 | 26 | 25:24 | 23:22 | 21:10 | 9:5 | 4:0
    11    | 111   | 0  | 01    | 01    | imm12 | Rn  | Rt
    size=11（64 位），opc=01（LDR）；imm12 = offset/8，offset 必须是
    8 的倍数且 ∈ [0, 32760]。负偏移需要 LDUR（本阶段未做）。
    """
    _reg(rt, "Rt")
    _reg(rn, "Rn")
    if isinstance(offset, bool) or not isinstance(offset, int):
        raise TypeError(f"offset 必须是 int，得到 {offset!r}")
    if offset % 8:
        raise ValueError(f"LDR 偏移 {offset} 不是 8 的倍数")
    if not 0 <= offset <= 32760:
        raise ValueError(f"LDR 偏移 {offset} 超出 [0, 32760]（负偏移需 LDUR）")
    word = 0xF9400000 | ((offset // 8) << 10) | (rn << 5) | rt
    return _pack(word)


def str(rt, rn, offset):
    """STR Xt, [Xn, #offset] —— 无符号按 8 缩放偏移。

    注意：函数名按 AArch64 助记符取 `str`，会遮蔽 Python 内建 str；
    模块内需要类型判断的地方显式用 `builtins.str`。

    31:30 | 29:27 | 26 | 25:24 | 23:22 | 21:10 | 9:5 | 4:0
    11    | 111   | 0  | 01    | 00    | imm12 | Rn  | Rt
    STR 的 opc=00；偏移约束同 LDR（8 的倍数，[0, 32760]）。
    """
    _reg(rt, "Rt")
    _reg(rn, "Rn")
    if isinstance(offset, bool) or not isinstance(offset, int):
        raise TypeError(f"offset 必须是 int，得到 {offset!r}")
    if offset % 8:
        raise ValueError(f"STR 偏移 {offset} 不是 8 的倍数")
    if not 0 <= offset <= 32760:
        raise ValueError(f"STR 偏移 {offset} 超出 [0, 32760]（负偏移需 STUR）")
    word = 0xF9000000 | ((offset // 8) << 10) | (rn << 5) | rt
    return _pack(word)


def ldr_literal(rt, pc, target):
    """LDR Xt, label —— PC 相对字面量加载。

    31:30 | 29:27 | 26 | 25:24 | 23:5  | 4:0
    01    | 011   | 0  | 00    | imm19 | Rt
    opc=01（64 位 LDR）；imm19 = (target-pc)/4，有符号 19 位，
    范围 ±2**20 字节（±1 MiB），pc 是 LDR 自身的地址。
    """
    _reg(rt, "Rt")
    imm19 = _pc_rel_word(pc, target, 19, "LDR literal")
    word = 0x58000000 | ((imm19 & 0x7FFFF) << 5) | rt
    return _pack(word)


# ---------------------------------------------------------------------------
# PC 相对地址
# ---------------------------------------------------------------------------

def adr(rd, pc, target):
    """ADR Xd, label —— 小范围 PC 相对地址（±1 MiB）。

    31 | 30:29 | 28:24 | 23:5  | 4:0
    0  | immlo | 10000 | immhi | Rd
    imm = target - pc，有符号 21 位；immlo=imm[1:0], immhi=imm[20:2]。
    """
    _reg(rd, "Rd")
    if isinstance(pc, bool) or not isinstance(pc, int):
        raise TypeError(f"pc 必须是绝对地址 int，得到 {pc!r}")
    if isinstance(target, bool) or not isinstance(target, int):
        raise TypeError(f"target 必须是绝对地址 int，得到 {target!r}")
    imm = target - pc
    _simm(imm, 21, "ADR imm21")
    immlo = imm & 0x3
    immhi = (imm >> 2) & 0x7FFFF
    word = 0x10000000 | (immlo << 29) | (immhi << 5) | rd
    return _pack(word)


def adrp(rd, pc, target):
    """ADRP Xd, label —— 页粒度 PC 相对地址（±4 GiB）。

    31 | 30:29 | 28:24 | 23:5  | 4:0
    1  | immlo | 10000 | immhi | Rd
    取 (target & ~0xFFF) - (pc & ~0xFFF) 再 /4096 得到有符号 21 位页数；
    immlo=page[1:0], immhi=page[20:2]。
    """
    _reg(rd, "Rd")
    if isinstance(pc, bool) or not isinstance(pc, int):
        raise TypeError(f"pc 必须是绝对地址 int，得到 {pc!r}")
    if isinstance(target, bool) or not isinstance(target, int):
        raise TypeError(f"target 必须是绝对地址 int，得到 {target!r}")
    page_delta = (target & ~0xFFF) - (pc & ~0xFFF)
    if page_delta & 0xFFF:
        raise AssertionError("adrp 页差不是 4 KiB 的倍数（不应发生）")
    pages = page_delta >> 12
    _simm(pages, 21, "ADRP page count")
    immlo = pages & 0x3
    immhi = (pages >> 2) & 0x7FFFF
    word = 0x90000000 | (immlo << 29) | (immhi << 5) | rd
    return _pack(word)


# ---------------------------------------------------------------------------
# 控制流
# ---------------------------------------------------------------------------

def b(pc, target):
    """B label —— 无条件直接跳转（±128 MiB）。

    31:26  | 25:0
    00101  | imm26
    imm26 = (target-pc)/4，有符号 26 位。
    """
    imm26 = _pc_rel_word(pc, target, 26, "B")
    word = 0x14000000 | (imm26 & 0x3FFFFFF)
    return _pack(word)


def bl(pc, target):
    """BL label —— 带链接直接跳转（±128 MiB），返回地址写 X30。

    31:26  | 25:0
    100101 | imm26
    """
    imm26 = _pc_rel_word(pc, target, 26, "BL")
    word = 0x94000000 | (imm26 & 0x3FFFFFF)
    return _pack(word)


def b_cond(pc, target, cond):
    """B.cond label —— 条件直接跳转（±1 MiB）。

    31:25   | 24 | 23:5  | 4 | 3:0
    0101010 | 0  | imm19 | 0 | cond
    cond 接受 "eq"/"ne"/... 字符串或 0..15 的整数；pc 是 B.cond 自身地址。
    """
    if isinstance(cond, builtins.str):
        key = cond.lower().lstrip(".")
        if key not in COND:
            raise ValueError(f"未知条件码 {cond!r}，可用：{sorted(COND)}")
        c = COND[key]
    else:
        c = _uimm(cond, 4, "cond")
    imm19 = _pc_rel_word(pc, target, 19, "B.cond")
    word = 0x54000000 | ((imm19 & 0x7FFFF) << 5) | c
    return _pack(word)


def ret(rn=LR):
    """RET {Xn} —— 从子程序返回，默认 X30。

    31:25   | 24 | 23:21 | 20:16 | 15:10  | 9:5 | 4:0
    1101011 | 0  | 010   | 11111 | 000000 | Rn  | 00000
    即 0xD65F0000 | (Rn << 5)。RET 是独立编码（带返回预测提示），
    不是 BR Xn 的别名；不要和 BLR/BR 混用。
    """
    _reg(rn, "Rn")
    return _pack(0xD65F0000 | (rn << 5))


def svc(imm16=0):
    """SVC #imm16 —— 系统调用陷入（Linux 用 svc #0）。

    31:24    | 23:21 | 20:5  | 4:0
    11010100 | 000   | imm16 | 00001
    AArch64 Linux: x8=调用号, x0..x5=参数, 返回值 x0。
    """
    _uimm(imm16, 16, "imm16")
    return _pack(0xD4000001 | (imm16 << 5))


def nop():
    """NOP —— HINT #0。

    31:24    | 23:21 | 20:16 | 15:12 | 11:5    | 4:0
    11010101 | 000   | 00011 | 0010  | 0000000 | 11111
    即 0xD503201F；HINT 编码不改架构状态，只提示流水线。
    """
    return _pack(0xD503201F)
