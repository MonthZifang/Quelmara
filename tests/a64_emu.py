#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A64 迷你模拟器（测试工具）
========================
用于【执行级】验证 Quelmara aarch64 发射器：直接按位解码我们发射的指令子集
（编码器与模拟器是两套独立实现，互为校验）。支持：movz/movk、orr(=mov)、
add/sub(imm/reg)、and/orr/eor/orn、madd(=mul)、msub、umulh、sdiv、udiv、
lslv/lsrv/asrv、
ubfm/sbfm(lsl/lsr/asr imm)、cmp、csinc(=cset)、b/b.cond/bl/ret、cbz/cbnz、
adr/adrp/ldr(literal)、ldr/str(ldur/stur/reg-shift/ldrb/strb)、stp/ldp、
svc(write/exit)。

按 ELF 的 PT_LOAD 装载（ET_EXEC 用链接基址；ET_DYN 取随机页对齐 load_bias，
p_memsz > p_filesz 的 BSS 零填）。旧实现按固定 0x400078 装 blob，对 PIE 类
绝对地址 bug 会假绿。

用法： python3 tests/a64_emu.py <elf> [max_steps]
"""

import os
import random
import struct
import sys

BASE = 0x400000
ENTRY = 0x400078
STACK_BASE = 0x7F0000000000
STACK_SZ = 2 * 1024 * 1024
HEAP_BASE = 0x6F0000000000
HEAP_SZ = 512 * 1024 * 1024         # 虚拟堆空间（__alloc 一次性 mmap 整个 arena）
                                   # 实际内存按需惰性展开，不会真占 512MB

# v3.18：模拟器**明确知道但没实现**的系统调用号。
# 不在这个集合里的编号一律返回 -ENOSYS（与真实内核同语义），
# 这样 tests/t171_syscall.qma 的"非法调用号返回负值"才测得对。
# 加新用例时若需要某个系统调用，要么实现它，要么加进这里 ——
# 不能靠"抛异常"混过去。
_KNOWN_UNIMPL = {
    56,   # openat
    57,   # close
    63,   # read
    98,   # futex（AArch64；模拟器无线程，无法有意义地实现）
    124,  # sched_yield
    198,  # socket
    200,  # bind
    201,  # listen
    202,  # accept
    203,  # connect
    206,  # sendto
    207,  # recvfrom
    220,  # clone
    260,  # wait4
}

COND = {"0": ("Z",), }  # 占位，见 condh


class A64:
    def __init__(self, blob, img_base=ENTRY, entry=ENTRY):
        self.img = bytearray(blob)   # 可写：itoa 等会写全局数据区
        self.img_base = img_base
        self.mem = bytearray(STACK_SZ)
        self.heap = bytearray(HEAP_SZ)
        self.heap_off = 0
        self.r = [0] * 32          # r[31] 视语义为 SP 或 XZR
        self.r[31] = STACK_BASE + STACK_SZ - 256
        self.pc = entry
        self.out = bytearray()
        self.exit_code = None
        self.N = self.Z = self.C = self.V = 0
        self.excl = None           # 独占监视器地址（LL/SC 用；单线程恒成功）
        self.cntvct = 0            # CNTVCT_EL0 的模拟计数

    # ---- 内存 ----
    def _addr(self, a):
        if self.img_base <= a < self.img_base + len(self.img):
            return ("img", a - self.img_base)
        if STACK_BASE <= a < STACK_BASE + STACK_SZ:
            return ("stk", a - STACK_BASE)
        if HEAP_BASE <= a < HEAP_BASE + HEAP_SZ:
            o = a - HEAP_BASE
            if o >= len(self.heap):          # 惰性展开（按 64KB 块）
                need = ((o // 65536) + 1) * 65536
                self.heap.extend(b"\x00" * (need - len(self.heap)))
            return ("heap", o)
        raise RuntimeError(f"非法地址 0x{a:x} (pc=0x{self.pc:x})")

    def _buf(self, k):
        return {"img": self.img, "stk": self.mem, "heap": self.heap}[k]

    def rd64(self, a):
        k, o = self._addr(a)
        return struct.unpack_from("<Q", self._buf(k), o)[0]

    def wr64(self, a, v):
        k, o = self._addr(a)
        struct.pack_into("<Q", self._buf(k), o, v & (2**64 - 1))

    def rd8(self, a):
        k, o = self._addr(a)
        return self._buf(k)[o]

    def wr8(self, a, v):
        k, o = self._addr(a)
        self._buf(k)[o] = v & 0xFF

    def rd_bytes(self, a, n):
        b = bytearray()
        for i in range(n):
            b.append(self.rd8(a + i))
        return bytes(b)

    # ---- 寄存器 ----
    def get(self, i, sp_ctx=False):
        if i == 31:
            return self.r[31] if sp_ctx else 0
        return self.r[i]

    def put(self, i, v, sp_ctx=False):
        if i == 31:
            if sp_ctx:
                self.r[31] = v & (2**64 - 1)
            return
        self.r[i] = v & (2**64 - 1)

    def set_flags_sub(self, a, b, res):
        self.Z = 1 if res == 0 else 0
        self.N = 1 if res >> 63 else 0
        self.C = 1 if a >= b else 0
        self.V = 1 if ((a ^ b) & (a ^ res)) >> 63 else 0

    def cond_holds(self, cond):
        # v2.66：补无符号条件码（越界检查用 `b.lo` = LO=0x3 一次覆盖 [0,n)）。
        # A64 编码：HS/CS=0x2（unsigned >=）、LO/CC=0x3（unsigned <）、
        #           HI=0x8（unsigned >）、LS=0x9（unsigned <=）
        EQ, NE, GE, LT, LE, GT = 0x0, 0x1, 0xA, 0xB, 0xD, 0xC
        HS, LO, HI, LS = 0x2, 0x3, 0x8, 0x9
        return {EQ: self.Z == 1, NE: self.Z == 0, GE: self.N == self.V,
                LT: self.N != self.V, LE: self.Z == 1 or self.N != self.V,
                GT: self.Z == 0 and self.N == self.V,
                HS: self.C == 1, LO: self.C == 0,
                HI: self.C == 1 and self.Z == 0,
                LS: self.C == 0 or self.Z == 1}[cond]

    def sext(self, v, bits):
        s = 1 << (bits - 1)
        return (v & (s - 1)) - (v & s)

    # ---- 执行 ----
    def step(self):
        w = self.rd64(self.pc) & 0xFFFFFFFF
        self.pc += 4

        # MOVZ / MOVK
        if (w & 0xFF800000) == 0xD2800000:
            rd, hw, imm = w & 31, (w >> 21) & 3, (w >> 5) & 0xFFFF
            self.put(rd, imm << (16 * hw))
            return
        if (w & 0xFF800000) == 0xF2800000:
            rd, hw, imm = w & 31, (w >> 21) & 3, (w >> 5) & 0xFFFF
            cur = self.get(rd)
            self.put(rd, (cur & ~(0xFFFF << (16 * hw))) | (imm << (16 * hw)))
            return
        # ADR / ADRP（PC 相对地址：PIE 的全局/函数地址与启动期 load_bias 修正）
        if (w & 0x9F000000) in (0x10000000, 0x90000000):
            rd = w & 31
            imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
            imm = self.sext(imm, 21)
            pc = self.pc - 4
            if (w & 0x9F000000) == 0x10000000:            # ADR
                self.put(rd, pc + imm)
            else:                                         # ADRP
                self.put(rd, (pc & ~0xFFF) + (imm << 12))
            return
        # LDR (literal)：PC 相对取字（当前后端未发射，补上防漏）
        if (w & 0xFF000000) in (0x58000000, 0x18000000):
            rt = w & 31
            addr = self.pc - 4 + self.sext((w >> 5) & 0x7FFFF, 19) * 4
            if (w & 0xFF000000) == 0x58000000:            # LDR Xt
                self.put(rt, self.rd64(addr))
            else:                                         # LDR Wt
                self.put(rt, struct.unpack("<I", self.rd_bytes(addr, 4))[0])
            return
        # SVC
        if (w & 0xFFE0001F) == 0xD4000001:
            self.syscall()
            return
        # RET
        if w == 0xD65F03C0:
            self.pc = self.get(30)
            return
        # BLR Xn（间接调用：链接返回地址到 x30，跳 Xn）
        if (w & 0xFFFFFC1F) == 0xD63F0000:
            rn = (w >> 5) & 31
            self.put(30, self.pc)
            self.pc = self.get(rn) & ~3
            return
        # BR Xn（间接跳转，无链接）
        if (w & 0xFFFFFC1F) == 0xD61F0000:
            rn = (w >> 5) & 31
            self.pc = self.get(rn) & ~3
            return
        # CSEL Xd, Xn, Xm, cond（条件选择：flags 满足 cond 取 Xn，否则 Xm）
        if (w & 0xFFE00C00) == 0x1A800000:
            rd, rn, rm, cond = w & 31, (w >> 5) & 31, (w >> 16) & 31, (w >> 12) & 15
            self.put(rd, self.get(rn) if self.cond_holds(cond) else self.get(rm))
            return
        # LDAXR / STLXR（v1.98 原子序列的 LL/SC 一对）
        # 模拟器是单线程的：独占监视器永远成功，但"状态字"仍按硬件语义
        # 写回（0=成功），这样调用方的 cbnz 重试分支是被真实验证过的。
        # 掩码口径：LDAXR 的 [20:16] 是固定 11111（只放开 Rn/Rt）；
        # STLXR 的 [20:16] 是状态寄存器 Ws（必须放开）。
        if (w & 0xFFFFFC00) == 0xC85FFC00:          # LDAXR Xt, [Xn]
            rt, rn = w & 31, (w >> 5) & 31
            self.excl = self.get(rn, sp_ctx=True)
            self.put(rt, self.rd64(self.excl))
            return
        if (w & 0xFFE0FC00) == 0xC800FC00:          # STLXR Ws, Xt, [Xn]
            rs, rt, rn = (w >> 16) & 31, w & 31, (w >> 5) & 31
            addr = self.get(rn, sp_ctx=True)
            ok = (self.excl == addr)
            if ok:
                self.wr64(addr, self.get(rt))
                self.excl = None
            self.put(rs, 0 if ok else 1)
            return
        # LDAR / STLR（v1.98 acquire / release；单线程下等同普通访存）
        if (w & 0xFFFFFC00) == 0xC8DFFC00:          # LDAR Xt, [Xn]
            rt, rn = w & 31, (w >> 5) & 31
            self.put(rt, self.rd64(self.get(rn, sp_ctx=True)))
            return
        if (w & 0xFFFFFC00) == 0xC89FFC00:          # STLR Xt, [Xn]
            rt, rn = w & 31, (w >> 5) & 31
            self.wr64(self.get(rn, sp_ctx=True), self.get(rt))
            return
        # CLREX / DMB ISH / YIELD（单线程下无可观测效应，但必须能解码）
        if w in (0xD5033F5F, 0xD5033BBF, 0xD5033B9F, 0xD503203F, 0xD503201F):
            return
        # MRS Xt, CNTVCT_EL0（now_cycle）：单调计数，按步数递增
        if (w & 0xFFFFFFE0) == 0xD53BE040:
            self.cntvct += 1
            self.put(w & 31, self.cntvct)
            return
        # B / BL
        if (w & 0xFC000000) == 0x14000000 or (w & 0xFC000000) == 0x94000000:
            off = self.sext(w & 0x3FFFFFF, 26) * 4
            if (w & 0xFC000000) == 0x94000000:   # BL：链接位是 bit31（0x94…）
                self.put(30, self.pc)
            self.pc += off - 4
            return
        # B.cond
        if (w & 0xFF000010) == 0x54000000:
            if self.cond_holds(w & 0xF):
                self.pc += self.sext((w >> 5) & 0x7FFFF, 19) * 4 - 4
            return
        # CBZ / CBNZ
        if (w & 0x7E000000) == 0x34000000:
            rt = w & 31
            val = self.get(rt)
            is64 = (w >> 31) & 1
            is_nz = (w >> 24) & 1
            take = (val != 0) if is_nz else (val == 0)
            if take:
                self.pc += self.sext((w >> 5) & 0x7FFFF, 19) * 4 - 4
            return
        # STP / LDP（无符号偏移，64 位）
        if (w & 0xFFC00000) in (0xA9000000, 0xA9400000):
            rt, rt2, rn = w & 31, (w >> 10) & 31, (w >> 5) & 31
            imm7 = self.sext((w >> 15) & 0x7F, 7) * 8
            base = self.get(rn, sp_ctx=True)
            if (w & 0xFFC00000) == 0xA9000000:
                self.wr64(base + imm7, self.get(rt))
                self.wr64(base + imm7 + 8, self.get(rt2))
            else:
                self.put(rt, self.rd64(base + imm7))
                self.put(rt2, self.rd64(base + imm7 + 8))
            return
        # LDR/STR 立即数无符号比例（64 位）
        if (w & 0xFFC00000) in (0xF9400000, 0xF9000000):
            rt, rn, imm = w & 31, (w >> 5) & 31, ((w >> 10) & 0xFFF) * 8
            addr = self.get(rn, sp_ctx=True) + imm
            if (w & 0xFFC00000) == 0xF9400000:
                self.put(rt, self.rd64(addr))
            else:
                self.wr64(addr, self.get(rt))
            return
        # LDUR/STUR（非缩放 simm9）
        if (w & 0xFFE00C00) in (0xF8400000, 0xF8000000):
            rt, rn = w & 31, (w >> 5) & 31
            imm = self.sext((w >> 12) & 0x1FF, 9)
            # 地址运算按 64 位截断（与硬件一致）：负的寄存器偏移
            # （如接口装箱头 [-16]）不做掩码会溢出成 67 位整数
            addr = (self.get(rn, sp_ctx=True) + imm) & 0xFFFFFFFFFFFFFFFF
            if (w & 0xFFE00C00) == 0xF8400000:
                self.put(rt, self.rd64(addr))
            else:
                self.wr64(addr, self.get(rt))
            return
        # LDR/STR 寄存器偏移 LSL#3
        if (w & 0xFFE0FC00) in (0xF8607800, 0xF8207800):
            rt, rn, rm = w & 31, (w >> 5) & 31, (w >> 16) & 31
            addr = (self.get(rn, sp_ctx=True) + (self.get(rm) << 3)) \
                & 0xFFFFFFFFFFFFFFFF
            if (w & 0xFFE0FC00) == 0xF8607800:
                self.put(rt, self.rd64(addr))
            else:
                self.wr64(addr, self.get(rt))
            return
        # LDRB/STRB 寄存器偏移
        if (w & 0xFFE0FC00) in (0x38606800, 0x38206800):
            rt, rn, rm = w & 31, (w >> 5) & 31, (w >> 16) & 31
            addr = (self.get(rn, sp_ctx=True) + self.get(rm)) \
                & 0xFFFFFFFFFFFFFFFF
            if (w & 0xFFE0FC00) == 0x38606800:
                self.put(rt, self.rd8(addr))
            else:
                self.wr8(addr, self.get(rt) & 0xFF)
            return
        # CSET = CSINC Xd, XZR, XZR, inv(cond)
        if (w & 0xFFE00C00) == 0x9A800400 and ((w >> 5) & 31) == 31 and ((w >> 16) & 31) == 31:
            rd = w & 31
            inv = (w >> 12) & 0xF
            real = {0x1: 0x0, 0x0: 0x1, 0xB: 0xA, 0xA: 0xB, 0xD: 0xC, 0xC: 0xD,
                    # 无符号条件的取反：HS(0x2) <-> LO(0x3)、HI(0x8) <-> LS(0x9)
                    0x2: 0x3, 0x3: 0x2, 0x8: 0x9, 0x9: 0x8}[inv]
            self.put(rd, 1 if self.cond_holds(real) else 0)
            return
        # CMP reg = SUBS XZR, Rn, Rm
        if (w & 0xFFE0001F) == 0xEB00001F:
            rn, rm = (w >> 5) & 31, (w >> 16) & 31
            a, b = self.get(rn), self.get(rm)
            self.set_flags_sub(a, b, (a - b) & (2**64 - 1))
            return
        # CMP imm = SUBS XZR, Rn, #imm12
        if (w & 0xFFC0001F) == 0xF100001F:
            rn, imm = (w >> 5) & 31, (w >> 10) & 0xFFF
            a = self.get(rn)
            self.set_flags_sub(a, imm, (a - imm) & (2**64 - 1))
            return
        # SUBS reg（cssub：出差并置标志）——CMP 是 Rd=31 的特例
        if (w & 0xFFE0001F) == 0xEB000000:
            rd, rn, rm = w & 31, (w >> 5) & 31, (w >> 16) & 31
            a, b = self.get(rn), self.get(rm)
            r = (a - b) & (2**64 - 1)
            self.put(rd, r)
            self.set_flags_sub(a, b, r)
            return
        # SUBS imm（bit22 = LSL#12；CMP imm 的 sh=1 也落到这里，Rd=31）
        if (w & 0x7F800000) == 0x71000000:
            rd, rn = w & 31, (w >> 5) & 31
            imm = ((w >> 10) & 0xFFF) << (12 if (w >> 22) & 1 else 0)
            a = self.get(rn)
            r = (a - imm) & (2**64 - 1)
            self.put(rd, r)
            self.set_flags_sub(a, imm, r)
            return
        # UBFM / SBFM（用于 lsl/lsr/asr 立即数）
        if (w & 0xFFC00000) in (0xD3400000, 0x93400000):
            rd, rn = w & 31, (w >> 5) & 31
            immr, imms = (w >> 16) & 0x3F, (w >> 10) & 0x3F
            v = self.get(rn)
            if imms == 63:                      # lsr / asr
                if (w & 0xFFC00000) == 0xD3400000:
                    self.put(rd, v >> immr)
                else:
                    self.put(rd, self.sext(v >> immr, 64 - immr) if immr else self.sext(v, 64))
            else:                               # lsl: immr=64-sh, imms=63-sh
                sh = 64 - immr
                self.put(rd, (v << sh) & (2**64 - 1))
            return
        # 三操作数数据处理（寄存器）
        rn, rm, rd = (w >> 5) & 31, (w >> 16) & 31, w & 31
        a, b = self.get(rn), self.get(rm)
        # ADD/SUB 立即数（此形式 Rn/Rd=31 表示 SP；bit22 = LSL#12）
        if (w & 0xFF800000) in (0x91000000, 0xD1000000):
            imm = ((w >> 10) & 0xFFF) << (12 if (w >> 22) & 1 else 0)
            a_sp = self.get(rn, sp_ctx=True)
            val = (a_sp + imm) if (w & 0xFF800000) == 0x91000000 else (a_sp - imm)
            self.put(rd, val, sp_ctx=True)
            return
        if (w & 0xFFE0FC00) == 0x8B000000:      # ADD reg (+LSL)
            sh = (w >> 10) & 0x3F
            self.put(rd, a + (b << sh))
            return
        if (w & 0xFFE0FC00) == 0xCB000000:      # SUB reg
            self.put(rd, a - b)
            return
        if (w & 0xFFE0FC00) == 0x8A000000:      # AND
            self.put(rd, a & b)
            return
        if (w & 0xFFE0FC00) == 0xAA000000:      # ORR（=mov when Rn=XZR）
            self.put(rd, a | b)
            return
        if (w & 0xFFE0FC00) == 0xCA000000:      # EOR
            self.put(rd, a ^ b)
            return
        if (w & 0xFFE0FC00) == 0xAA200000:      # ORN（=mvn）
            self.put(rd, a | (~b & (2**64 - 1)))
            return
        if (w & 0xFFE08000) == 0x9B000000 and ((w >> 10) & 31) == 31:  # MADD(=MUL)
            self.put(rd, a * b)
            return
        if (w & 0xFFE08000) == 0x9BC00000 and ((w >> 10) & 31) == 31:  # UMULH
            self.put(rd, (a * b) >> 64)
            return
        if (w & 0xFFE08000) == 0x9B008000:      # MSUB（Xd = Xa - Xn*Xm）
            # v5.46（块 2-a）：`i64_fmt` 的取余 `n - (n/10)*10`。与 MADD 只差
            # bit15（o0），所以必须**先**用带 bit15 的掩码判，否则会落进 MADD
            # 分支被当成"乘完再丢结果"。
            ra = (w >> 10) & 31
            self.put(rd, (self.get(ra) - a * b) & (2**64 - 1))
            return
        if (w & 0xFFE0FC00) == 0x9AC00C00:      # SDIV
            sa, sb = self.sext(a, 64), self.sext(b, 64)
            q = 0 if sb == 0 else (abs(sa) // abs(sb)) * (1 if (sa < 0) == (sb < 0) else -1)
            self.put(rd, q)
            return
        if (w & 0xFFE0FC00) == 0x9AC00800:      # UDIV（无符号除法，i64_fmt 除 10）
            self.put(rd, 0 if b == 0 else a // b)
            return
        if (w & 0xFFE0FC00) == 0x9AC02000:      # LSLV
            self.put(rd, a << (b & 63))
            return
        if (w & 0xFFE0FC00) == 0x9AC02400:      # LSRV
            self.put(rd, a >> (b & 63))
            return
        if (w & 0xFFE0FC00) == 0x9AC02800:      # ASRV
            self.put(rd, self.sext(a >> (b & 63), 64 - (b & 63)) if (b & 63) else self.sext(a, 64))
            return
        raise RuntimeError(f"未实现指令 0x{w:08x} @ pc=0x{self.pc - 4:x}")

    def syscall(self):
        num = self.get(8)
        if num == 64:                          # write
            fd, buf, cnt = self.get(0), self.get(1), self.get(2)
            if fd == 1:
                try:
                    data = self.rd_bytes(buf, cnt)
                except RuntimeError:
                    # 真内核 copy_from_user 遇非法地址返回 -EFAULT（qemu 同）。
                    # 旧实现直接抛异常，PIE 坏样本会停在 write 而不是后续访存，
                    # 与 qemu 的 si_addr 对不上。
                    self.put(0, self.sext(-14, 64))
                    return
                self.out += data
            self.put(0, cnt if fd == 1 else 0)
        elif num == 93:                        # exit（只退当前线程）
            self.exit_code = self.sext(self.get(0), 64)
        elif num == 94:                        # exit_group（A64 运行库用；x86 是 231）
            # A64-1 块 1 起，`_start` 用 exit_group 结束进程（与 x86 ELF 侧的
            # `SYS_EXIT_GROUP` 同口径）。**93 与 94 都实现**：单线程下两者等价，
            # 只实现一个会让门禁"只测了 94"或"只测了 93"，见
            # docs/handoff/A64-EMIT-IR-DESIGN.md §6.7 / §9.6。
            self.exit_code = self.sext(self.get(0), 64)
        elif num == 222:                       # mmap（__alloc 用）：线性 bump，返回 x0
            size = (self.get(1) + 15) & ~15
            if self.heap_off + size > HEAP_SZ:
                raise RuntimeError("模拟器堆耗尽")
            ptr = HEAP_BASE + self.heap_off
            self.heap_off += size
            self.put(0, ptr)
        elif num == 172:                       # getpid（v3.18：syscall 内建要用）
            self.put(0, 1)
        elif num == 214:                       # brk：返回"当前断点"，不真分配
            self.put(0, HEAP_BASE + self.heap_off)
        else:
            # v3.18：**一律返回 -ENOSYS，不抛异常**。
            #
            # 之前是 `raise RuntimeError(f"未实现 syscall {num}")`，两个问题：
            #   ① 真实内核遇到非法编号返回 -ENOSYS，模拟器抛异常与内核语义不符，
            #      `tests/t171_syscall.qma` 的"非法编号必须返回负值"会假红；
            #   ② 更隐蔽：**同一编号在不同架构上是不同的调用**
            #      （202 在 x86-64 是 futex、在 AArch64 是 accept）。探针/夹具
            #      若按 x86 编号写，在 A64 模拟器上会撞进这里 —— 抛异常会让人
            #      以为是模拟器缺陷，其实只是"这个编号在 A64 上不存在/没实现"。
            # 所以 `_KNOWN_UNIMPL` 现在只用于**文档性列举**，不再改变行为；
            # 保留它是因为它记录了"哪些编号我们知道但故意不实现"。
            self.put(0, self.sext(-38, 64))    # -ENOSYS

    def run(self, max_steps=200_000_000):
        for _ in range(max_steps):
            if self.exit_code is not None:
                return self.exit_code
            self.step()
        raise RuntimeError("超出最大步数（疑似死循环）")


def load_elf(elf):
    """按 ELF 头装载第一个 PT_LOAD：ET_DYN 随机页对齐 bias，BSS 零填。

    单 PT_LOAD / p_offset=0 / p_vaddr 页对齐是当前所有 a64 产物的形态
    （旧后端与 PIE 后端都一样）。以前直接 `elf[0x78:]` 装到固定
    0x400078：ET_DYN 的绝对地址永远看似合法，PIE bug 100% 假绿。
    """
    assert elf[:4] == b"\x7fELF", "非 ELF"
    e_type, e_machine = struct.unpack_from("<HH", elf, 16)
    assert e_machine == 0xB7, "非 AArch64 ELF"
    e_entry, e_phoff = struct.unpack_from("<QQ", elf, 24)
    e_phentsize, e_phnum = struct.unpack_from("<HH", elf, 54)
    for i in range(e_phnum):
        p = struct.unpack_from("<IIQQQQQQ", elf, e_phoff + i * e_phentsize)
        if p[0] == 1:                      # PT_LOAD
            break
    else:
        raise RuntimeError("ELF 里没有 PT_LOAD")
    _, _, p_off, p_vaddr, _, p_filesz, p_memsz, _ = p
    assert p_off == 0 and (p_vaddr & 0xFFF) == 0, \
        "只支持 p_offset=0 / p_vaddr 页对齐的单个 PT_LOAD"
    fixed = os.environ.get("QLM_A64_BIAS")
    if e_type == 3:                        # ET_DYN：随机页对齐 load_bias
        bias = int(fixed, 0) if fixed else random.randrange(0x10000000,
                                                            0x80000000, 0x1000)
    else:
        bias = 0                           # ET_EXEC：链接地址就是运行地址
    img = bytearray(p_memsz)               # BSS（memsz 超出 filesz 的部分）零填
    img[:p_filesz] = elf[p_off:p_off + p_filesz]
    return img, bias + p_vaddr, bias + e_entry


def main():
    path = sys.argv[1]
    max_steps = int(sys.argv[2]) if len(sys.argv) > 2 else 200_000_000
    with open(path, "rb") as f:
        elf = f.read()
    image, base, entry = load_elf(elf)
    cpu = A64(image, base, entry)
    code = cpu.run(max_steps)
    sys.stdout.write(cpu.out.decode("utf-8", "replace"))
    sys.stdout.flush()
    sys.exit(code & 0xFF)


if __name__ == "__main__":
    main()
