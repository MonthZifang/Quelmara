#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ET_DYN(PIE) 下的「全局变量 / .data / .bss / 函数指针」寻址实证程序。
================================================================
目的：回答「旧 aarch64 后端迁 ET_DYN 是改参数还是重写寻址」——
用**最小可跑程序**把「绝对地址回填」和「PC 相对寻址」的差别打出来。

产物：ELF64 / EM_AARCH64 / 单 PT_LOAD(RWX) / 无 PT_INTERP、无 .dynamic。
     p_offset=0，p_vaddr=BASE（PIE 里只是「链接基址」，运行期由内核/qemu 加 load_bias）。

四种模式（--mode）：
  pie        全部地址用 ADRP+ADD（PC 相对）           —— 期望：跑通，打 0/5/7
  abs        全部地址用 MOVZ+MOVK 拼绝对 0x400xxx     —— 期望：ET_DYN 下 write 报 EFAULT(14)
  vtable     .data 里放一个「函数绝对地址」槽，BLR 调用 —— 期望：ET_DYN 下 SIGSEGV
  vtable-fix 同上 + 启动期用 ADR 算一次 image_base 修槽 —— 期望：跑通

为什么这四个就够了：
  * pie          -> 证明「指令流里的地址引用」可以纯 PC 相对，不需要运行期 base
  * abs          -> 证明旧后端（mov_imm 回填 BASE+off）在 ET_DYN 下必坏
  * vtable       -> 证明「写进数据段的地址」是唯一真正需要运行期 image_base 的地方
  * vtable-fix   -> 证明这一处只需一次性启动修正（不是全程序重写）

用法：
  python3 tools/dev/gen_pie_bss_arm64.py -o build/pie_pie --mode pie
  python3 tools/dev/gen_pie_bss_arm64.py -o build/pie_abs --mode abs
  python3 tools/dev/pie_demo.py            # 四种模式全跑 + 断言
"""

import argparse
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "stage0")))
import qlm_arm64_enc as A  # noqa: E402

ET_EXEC, ET_DYN = 2, 3
EM_AARCH64 = 183
PT_LOAD = 1
PF_X, PF_W, PF_R = 1, 2, 4
EHDR_SIZE, PHDR_SIZE = 64, 56
ENTRY_OFF = EHDR_SIZE + PHDR_SIZE          # 0x78
DEFAULT_BASE = 0x400000
PAGE = 0x1000
NOP4 = b"\x1f\x20\x03\xd5"

X19, X20, X21, X22, X23 = 19, 20, 21, 22, 23
X4, X9, X10, X28 = 4, 9, 10, 28
X0, X1, X2, X3, X8 = 0, 1, 2, 3, 8

# 只读字符串池（顺序 = 偏移，见 StringPool）
STRINGS = [
    b"hello, pie-a64\n",   # 0  S_HELLO
    b"bss0=",              # 1  S_BSS0
    b" val=",              # 2  S_VAL
    b" data=",             # 3  S_DATA
    b" blr=",              # 4  S_BLR
    b"\n",                 # 5  S_NL
    b"ok\n",               # 6  S_OK
]
S_HELLO, S_BSS0, S_VAL, S_DATA, S_BLR, S_NL, S_OK = range(7)


class Asm:
    """极简汇编器：字节偏移记账 + 标签 + PC 相对回填。

    所有引用都按「镜像内相对偏移」计算，因此同一份 blob 在任意 load_bias 下都成立。
    """

    def __init__(self, base):
        self.base = base
        self.buf = bytearray()
        self.code_labels = {}     # name -> 代码内字节偏移
        self.data_addr = {}       # name -> 镜像内绝对（链接）地址
        self.fix = []             # (kind, off, label, rd)

    # -- 发射 --
    def emit(self, b):
        self.buf += b
        return len(self.buf) - len(b)

    def label(self, name):
        self.code_labels[name] = len(self.buf)

    def pc_at(self, off):
        """代码内字节偏移 -> 链接地址（PIE 下 = load_bias + 该值）"""
        return self.base + ENTRY_OFF + off

    def pos(self):
        return len(self.buf)

    # -- PC 相对地址（ADRP+ADD）--
    def adrp_add(self, rd, label):
        off = self.emit(NOP4 + NOP4)
        self.fix.append(("adrpadd", off, label, rd))

    def adr_self(self, rd):
        """ADR Xd, . —— 取「本条指令的运行期地址」（load_bias + 链接地址）。

        ADR 的 imm=0 就是自己的地址；这是 PIE 里最便宜的 image_base 探针：
        运行期 xd = load_bias + pc_at(off)。
        """
        off = self.emit(NOP4)
        self.fix.append(("adr_self", off, None, rd))
        return off

    # -- 控制流 --
    def b(self, target):
        off = self.emit(b"\x00\x00\x00\x14")
        self.fix.append(("b", off, target, None))

    def bl(self, target):
        off = self.emit(b"\x00\x00\x00\x94")
        self.fix.append(("bl", off, target, None))

    def blr(self, rn):
        # BLR Xn = 0xD63F0000 | Rn<<5（与旧后端 qlm_arm64.py:192 一致）
        self.emit(struct.pack("<I", 0xD63F0000 | (rn << 5)))

    def bcond_lo(self, target):
        # B.LO (unsigned <) = 0x54000000 | 0x3 | imm19<<5
        off = self.emit(b"\x00\x00\x00\x54")
        self.fix.append(("bcondlo", off, target, None))

    # -- 回填 --
    def resolve(self, code_len):
        def addr(label):
            if isinstance(label, int):        # 绝对地址（链接口径）
                return label
            if label in self.code_labels:
                return self.base + ENTRY_OFF + self.code_labels[label]
            return self.data_addr[label]

        for kind, off, label, rd in self.fix:
            pc = self.pc_at(off)
            tgt = addr(label) if label is not None else pc
            if kind == "adrpadd":
                hi = A.adrp(rd, pc, tgt)
                lo = A.add_imm(rd, rd, tgt & 0xFFF)
                self.buf[off:off + 8] = hi + lo
            elif kind == "adr_self":
                self.buf[off:off + 4] = A.adr(rd, pc, pc)
            elif kind in ("b", "bl"):
                self.buf[off:off + 4] = A.b(pc, tgt) if kind == "b" else A.bl(pc, tgt)
            elif kind == "bcondlo":
                w = 0x54000000 | 0x3 | (((tgt - pc) >> 2) & 0x7FFFF) << 5
                self.buf[off:off + 4] = struct.pack("<I", w)


# placeholder：mov_imm 是变长（1..4 条），初始占位必须定长 4 字，
# 所以 abs 模式统一用「固定 4 字窗口」的 MOVZ+MOVK（与旧后端 mov_imm 一致）。
MOV_IMM_PLACEHOLDER = NOP4 * 4


def build_elf(etype, mode, base=DEFAULT_BASE):
    """构建完整 ELF，返回 (bytes, info)。"""
    asm = Asm(base)
    abs_addr = (mode == "abs")

    def load_addr(rd, label):
        if abs_addr:
            off = asm.emit(MOV_IMM_PLACEHOLDER)
            asm.fix.append(("movabs", off, label, rd))
        else:
            asm.adrp_add(rd, label)

    def write_str(rd_addr, sidx):
        s = STRINGS[sidx]
        asm.emit(A.movz(X0, 1))
        asm.emit(A.mov(X1, rd_addr))
        asm.emit(A.mov_imm(X2, len(s)))
        asm.emit(A.movz(X8, 64))
        asm.emit(A.svc())

    def put_char(rd_val, scratch_reg):
        # 用 X4 做 ASCII 暂存，保证 X3（被打印的值）不被破坏
        asm.emit(A.add_imm(X4, rd_val, 0x30))
        asm.emit(A.str(X4, scratch_reg, 0))
        asm.emit(A.movz(X0, 1))
        asm.emit(A.mov(X1, scratch_reg))
        asm.emit(A.movz(X2, 1))
        asm.emit(A.movz(X8, 64))
        asm.emit(A.svc())

    # 0) 字符串常量
    load_addr(X19, "msg")
    write_str(X19, S_HELLO)

    # 1) bss：零初始化 + store/load
    load_addr(X20, "bss0")
    load_addr(X22, "scratch")
    asm.emit(A.ldr(X3, X20, 0))
    load_addr(X23, "s_bss0")
    write_str(X23, S_BSS0)
    put_char(X3, X22)
    load_addr(X23, "s_nl")
    write_str(X23, S_NL)

    asm.emit(A.add_imm(X3, X3, 5))
    asm.emit(A.str(X3, X20, 0))
    asm.emit(A.ldr(X3, X20, 0))
    load_addr(X23, "s_val")
    write_str(X23, S_VAL)
    put_char(X3, X22)
    load_addr(X23, "s_nl")
    write_str(X23, S_NL)

    # 2) data 初始化全局
    load_addr(X21, "data_init")
    asm.emit(A.ldr(X3, X21, 0))
    asm.emit(A.add_imm(X3, X3, 4))
    asm.emit(A.str(X3, X21, 0))
    load_addr(X23, "s_data")
    write_str(X23, S_DATA)
    put_char(X3, X22)
    load_addr(X23, "s_nl")
    write_str(X23, S_NL)

    # 3) 数据段函数指针槽
    if mode in ("vtable", "vtable-fix"):
        load_addr(X9, "fn_slot")
        asm.emit(A.ldr(X9, X9, 0))
        if mode == "vtable-fix":
            adr_off = asm.adr_self(X28)
            here_off = asm.emit(MOV_IMM_PLACEHOLDER)
            # x10 必须是「ADR 自身」的链接地址：x28 = load_bias + 该地址
            asm.fix.append(("movabs_val", here_off, asm.pc_at(adr_off), X10))
            asm.emit(A.sub(X10, X28, X10))   # x10 = load_bias
            asm.emit(A.add(X9, X9, X10))
        asm.blr(X9)
        load_addr(X9, "bss1")
        asm.emit(A.ldr(X3, X9, 0))
        load_addr(X23, "s_blr")
        write_str(X23, S_BLR)
        put_char(X3, X22)
        load_addr(X23, "s_nl")
        write_str(X23, S_NL)

    # 4) ok + exit
    load_addr(X23, "s_ok")
    write_str(X23, S_OK)
    asm.emit(A.movz(X0, 0))
    asm.emit(A.movz(X8, 93))
    asm.emit(A.svc())

    asm.label("tick")
    load_addr(X9, "bss1")
    asm.emit(A.ldr(X3, X9, 0))
    asm.emit(A.add_imm(X3, X3, 1))
    asm.emit(A.str(X3, X9, 0))
    asm.emit(A.ret())

    code_len = asm.pos()
    ro_off = code_len
    ro = b"".join(STRINGS)
    data_off = ro_off + len(ro)
    fn_nominal = base + ENTRY_OFF + asm.code_labels["tick"]
    data = struct.pack("<QQ", 3, fn_nominal)
    bss_off = data_off + len(data)
    bss_size = 24
    filesz = ENTRY_OFF + bss_off
    memsz = ENTRY_OFF + bss_off + bss_size

    asm.data_addr = {
        "msg": base + ENTRY_OFF + ro_off,
        "s_bss0": base + ENTRY_OFF + ro_off + sum(len(s) for s in STRINGS[:S_BSS0]),
        "s_val": base + ENTRY_OFF + ro_off + sum(len(s) for s in STRINGS[:S_VAL]),
        "s_data": base + ENTRY_OFF + ro_off + sum(len(s) for s in STRINGS[:S_DATA]),
        "s_blr": base + ENTRY_OFF + ro_off + sum(len(s) for s in STRINGS[:S_BLR]),
        "s_nl": base + ENTRY_OFF + ro_off + sum(len(s) for s in STRINGS[:S_NL]),
        "s_ok": base + ENTRY_OFF + ro_off + sum(len(s) for s in STRINGS[:S_OK]),
        "data_init": base + ENTRY_OFF + data_off,
        "fn_slot": base + ENTRY_OFF + data_off + 8,
        "bss0": base + ENTRY_OFF + bss_off,
        "bss1": base + ENTRY_OFF + bss_off + 8,
        "scratch": base + ENTRY_OFF + bss_off + 16,
    }

    blob = bytearray(asm.buf + ro + data)
    for kind, off, label, rd in asm.fix:
        pc = asm.pc_at(off)
        if kind == "adrpadd":
            tgt = asm.data_addr[label]
            blob[off:off + 8] = A.adrp(rd, pc, tgt) + A.add_imm(rd, rd, tgt & 0xFFF)
        elif kind == "adr_self":
            blob[off:off + 4] = A.adr(rd, pc, pc)
        elif kind == "b":
            blob[off:off + 4] = A.b(pc, asm.pc_at(asm.code_labels[label]))
        elif kind == "bl":
            blob[off:off + 4] = A.bl(pc, asm.pc_at(asm.code_labels[label]))
        elif kind == "bcondlo":
            tgt = asm.pc_at(asm.code_labels[label])
            blob[off:off + 4] = struct.pack(
                "<I", 0x54000000 | 0x3 | ((((tgt - pc) >> 2) & 0x7FFFF) << 5))
        elif kind == "movabs":
            blob[off:off + 16] = _mov_abs_window(rd, asm.data_addr[label])
        elif kind == "movabs_val":
            blob[off:off + 16] = _mov_abs_window(rd, label)

    total = ENTRY_OFF + len(blob)
    assert total == filesz, (total, filesz)

    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    ehdr = ident + struct.pack("<HHIQQQIHHHHHH",
                               etype, EM_AARCH64, 1, base + ENTRY_OFF,
                               EHDR_SIZE, 0, 0,
                               EHDR_SIZE, PHDR_SIZE, 1, 0, 0, 0)
    phdr = struct.pack("<IIQQQQQQ", PT_LOAD, PF_R | PF_W | PF_X, 0, base, base,
                       total, memsz, PAGE)
    elf = ehdr + phdr + bytes(blob)
    info = {
        "mode": mode, "etype": etype, "entries": {
            "text_end": base + ENTRY_OFF + code_len,
            "rodata": base + ENTRY_OFF + ro_off,
            "data": base + ENTRY_OFF + data_off,
            "bss": base + ENTRY_OFF + bss_off,
        },
        "filesz": total, "memsz": memsz, "bss_size": bss_size,
        "n_fixups": len(asm.fix),
    }
    return elf, info


def _mov_abs_window(rd, value):
    """固定 4 字窗口的 MOVZ + 3×MOVK（与旧后端 EncA64.mov_imm 同形）。"""
    v = value & (2 ** 64 - 1)
    chunks = [(v >> (16 * h)) & 0xFFFF for h in range(4)]
    out = struct.pack("<I", 0xD2800000 | (chunks[0] << 5) | rd)
    for h in (1, 2, 3):
        out += struct.pack("<I", 0xF2800000 | (h << 21) | (chunks[h] << 5) | rd)
    return out


def main():
    ap = argparse.ArgumentParser(description="ET_DYN 寻址实证生成器")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--mode", choices=["pie", "abs", "vtable", "vtable-fix"],
                    default="pie")
    ap.add_argument("--etype", choices=["dyn", "exec"], default="dyn")
    args = ap.parse_args()

    etype = ET_DYN if args.etype == "dyn" else ET_EXEC
    elf, info = build_elf(etype, args.mode)
    d = os.path.dirname(args.out)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(args.out, "wb") as f:
        f.write(elf)
    os.chmod(args.out, 0o755)
    sha = hashlib.sha256(elf).hexdigest()
    print(f"[pie-bss] mode={args.mode} e_type={args.etype}({etype})"
          f" entry=0x{DEFAULT_BASE + ENTRY_OFF:x}")
    for k, v in info["entries"].items():
        print(f"          {k:8s} = 0x{v:x}")
    print(f"          filesz=0x{info['filesz']:x} memsz=0x{info['memsz']:x}"
          f" bss={info['bss_size']}B fixups={info['n_fixups']}")
    print(f"          wrote {args.out} ({len(elf)} B) sha256={sha}")


if __name__ == "__main__":
    main()
