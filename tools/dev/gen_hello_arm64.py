#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成最小的 AArch64 hello world ELF（stage-1 验证用）。
=====================================================
不经过 qlm_cli / qlm_native / 旧 qlm_arm64，单独验证「编码器 + ELF 写出」。

产物形态（按用户路线）：
  * ELF64, little-endian
  * e_machine = EM_AARCH64 = 183
  * e_type = ET_DYN（静态 PIE，Android 10+ 要求 PIE）
  * 单个 PT_LOAD，p_offset=0，p_vaddr=BASE，RWX（与 x86-64 后端同纪律）
  * 无 PT_INTERP、无 .dynamic、无 libc、无 C 运行时
  * _start 用裸 syscall：
        write(1, msg, len) = syscall 64   (x8=64, x0=1, x1=msg, x2=len)
        exit(0)            = syscall 93   (x8=93, x0=0)
        `svc #0` 陷入；aarch64 约定 x8=调用号, x0..x5=参数, 返回值 x0

布局：
  file offset 0x00  ELF header (64 B)
  file offset 0x40  Program header (56 B)
  file offset 0x78  _start 代码（8 条指令 = 32 B）
  file offset 0x98  "hello, arm64\\n"（13 B）
  e_entry = BASE + 0x78

用法：
  python3 tools/dev/gen_hello_arm64.py [-o build/hello_arm64] [--etype exec]
"""

import argparse
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "stage0")))
import qlm_arm64_enc as A  # noqa: E402

# ELF / AArch64 常量
ET_EXEC = 2
ET_DYN = 3
EM_AARCH64 = 183
PT_LOAD = 1
PF_X, PF_W, PF_R = 1, 2, 4
EHDR_SIZE = 64
PHDR_SIZE = 56
ENTRY_OFF = EHDR_SIZE + PHDR_SIZE          # 0x78，与 x86-64 后端一致
DEFAULT_BASE = 0x400000                    # load vaddr；同时让 tests/a64_emu.py 可跑
PAGE = 0x1000

MSG = b"hello, arm64\n"


def build_code(base=DEFAULT_BASE):
    """返回 (payload, entry, msg_addr)；payload = _start 指令 + 字符串。"""
    entry = base + ENTRY_OFF
    n_insn = 8
    msg_addr = entry + n_insn * 4          # 0x400098
    adr_pc = entry + 2 * 4                 # ADR 自身地址

    code = b"".join([
        A.movz(A.X8, 64),                  # x8 = __NR_write (64)
        A.movz(A.X0, 1),                   # x0 = fd 1 (stdout)
        A.adr(A.X1, adr_pc, msg_addr),     # x1 = &msg（PC 相对，无重定位）
        A.movz(A.X2, len(MSG)),            # x2 = len
        A.svc(0),                          # write(1, msg, len)
        A.movz(A.X0, 0),                   # x0 = 0（exit status）
        A.movz(A.X8, 93),                  # x8 = __NR_exit (93)
        A.svc(0),                          # exit(0)
    ])
    if len(code) != n_insn * 4:
        raise AssertionError(f"代码长度 {len(code)} != {n_insn * 4}")
    if len(MSG) > 0xFFFF:
        raise AssertionError("消息太长，movz 放不下")
    return code + MSG, entry, msg_addr


def build_elf(etype=ET_DYN, base=DEFAULT_BASE, seg_flags=PF_R | PF_W | PF_X):
    """返回完整 ELF bytes。单 PT_LOAD，文件偏移与 vaddr 差 base。"""
    if etype not in (ET_DYN, ET_EXEC):
        raise ValueError("etype 必须是 ET_DYN(3) 或 ET_EXEC(2)")
    payload, entry, _msg_addr = build_code(base)
    total = ENTRY_OFF + len(payload)

    ident = b"\x7fELF" + bytes([
        2,      # EI_CLASS = ELFCLASS64
        1,      # EI_DATA  = ELFDATA2LSB（AArch64 小端）
        1,      # EI_VERSION = EV_CURRENT
        0,      # EI_OSABI = ELFOSABI_SYSV
    ]) + b"\x00" * 8

    # Elf64_Ehdr: e_type, e_machine, e_version, e_entry, e_phoff, e_shoff,
    #             e_flags, e_ehsize, e_phentsize, e_phnum,
    #             e_shentsize, e_shnum, e_shstrndx
    ehdr = ident + struct.pack(
        "<HHIQQQIHHHHHH",
        etype, EM_AARCH64, 1, entry, EHDR_SIZE, 0,
        0, EHDR_SIZE, PHDR_SIZE, 1,
        0, 0, 0,
    )

    # Elf64_Phdr: p_type, p_flags, p_offset, p_vaddr, p_paddr,
    #             p_filesz, p_memsz, p_align
    phdr = struct.pack(
        "<IIQQQQQQ",
        PT_LOAD, seg_flags, 0, base, base,
        total, total, PAGE,
    )

    elf = ehdr + phdr + payload
    if len(elf) != total:
        raise AssertionError(f"ELF 长度 {len(elf)} != 预期 {total}")
    return elf


def main():
    ap = argparse.ArgumentParser(description="生成 AArch64 hello world ELF")
    ap.add_argument("-o", "--out", default="build/hello_arm64")
    ap.add_argument("--etype", choices=["dyn", "exec"], default="dyn",
                    help="dyn=ET_DYN 静态 PIE（默认，Android 要求）；exec=ET_EXEC")
    args = ap.parse_args()

    etype = ET_DYN if args.etype == "dyn" else ET_EXEC
    elf = build_elf(etype=etype)
    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "wb") as f:
        f.write(elf)
    os.chmod(args.out, 0o755)

    payload, entry, msg_addr = build_code()
    digest = hashlib.sha256(elf).hexdigest()
    print(f"[hello-arm64] e_type={'ET_DYN' if etype == ET_DYN else 'ET_EXEC'}"
          f"({etype})  e_machine=EM_AARCH64({EM_AARCH64})  e_entry=0x{entry:x}")
    print(f"[hello-arm64] 1x PT_LOAD off=0x0 vaddr=0x{DEFAULT_BASE:x} "
          f"filesz=memsz=0x{len(elf):x} flags=RWX align=0x{PAGE:x}")
    print(f"[hello-arm64] _start=0x{entry:x}  msg=0x{msg_addr:x}  "
          f"code={len(payload) - len(MSG)}B  msg={len(MSG)}B")
    print(f"[hello-arm64] wrote {args.out} ({len(elf)} bytes) sha256={digest}")


if __name__ == "__main__":
    main()
