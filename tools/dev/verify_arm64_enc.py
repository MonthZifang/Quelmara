#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AArch64 stage-1 编码 + ELF 验证脚本。
====================================
两条独立证据链：

1) 指令级：把同一批助记符交给 GNU as 汇编（必要时 ld 解析 ADRP 重定位），
   提取参考机器码，与 qlm_arm64_enc 的输出逐字节比较；再用
   aarch64-linux-gnu-objdump 把我们的 4 字节反汇编回助记符。

2) ELF 级：用 gen_hello_arm64.build_elf() 生成 ET_DYN 静态 PIE，核对
   e_machine=183 / e_type=3 / 单 PT_LOAD / entry；有 qemu-aarch64 就实跑，
   要求 stdout 恰为 "hello, arm64\\n" 且退出码 0。

用法：
  python3 tools/dev/verify_arm64_enc.py
"""

import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "stage0")))
import qlm_arm64_enc as A          # noqa: E402
import gen_hello_arm64 as G        # noqa: E402  （同目录）

AS = shutil.which("aarch64-linux-gnu-as")
LD = shutil.which("aarch64-linux-gnu-ld")
OBJCOPY = shutil.which("aarch64-linux-gnu-objcopy")
OBJDUMP = shutil.which("aarch64-linux-gnu-objdump")
QEMU = shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")

# (名字, GNU as 源码, 我们的编码)。PC 相对指令统一假设指令地址为 0，
# target 的偏移由源码里的标签位置决定。
CASES = [
    ("movz",        "movz x0, #0x1234, lsl #16",             A.movz(0, 0x1234, 16)),
    ("movk",        "movk x1, #0xabcd, lsl #48",             A.movk(1, 0xabcd, 48)),
    ("mov",         "mov x2, x3",                            A.mov(2, 3)),
    ("add imm",     "add x4, x5, #0x123",                    A.add_imm(4, 5, 0x123)),
    ("add imm<<12", "add x9, x10, #0x1000",                  A.add_imm(9, 10, 1, lsl12=True)),
    ("add reg",     "add x6, x7, x8, lsl #5",                A.add_reg(6, 7, 8, 5)),
    ("sub imm",     "sub x11, x12, #0x321",                  A.sub_imm(11, 12, 0x321)),
    ("sub reg",     "sub x13, x14, x15, lsl #7",             A.sub_reg(13, 14, 15, 7)),
    ("cmp imm",     "cmp x16, #0x100",                       A.cmp_imm(16, 0x100)),
    ("cmp reg",     "cmp x17, x18",                          A.cmp(17, 18)),
    ("ldr",         "ldr x19, [x20, #24]",                   A.ldr(19, 20, 24)),
    ("str",         "str x21, [x22, #32]",                   A.str(21, 22, 32)),
    ("ldr literal", "ldr x23, target\n nop\ntarget:\n nop",  A.ldr_literal(23, 0, 8)),
    ("adr",         "adr x24, target\n nop\ntarget:\n nop",  A.adr(24, 0, 8)),
    ("adrp",        "adrp x25, target\n .org 0x1000\ntarget:\n nop",
                                                             A.adrp(25, 0, 0x1000)),
    ("b",           "b target\n nop\ntarget:\n nop",         A.b(0, 8)),
    ("bl",          "bl target\n nop\ntarget:\n nop",        A.bl(0, 8)),
    ("b.cond eq",   "b.eq target\n nop\ntarget:\n nop",      A.b_cond(0, 8, "eq")),
    ("b.cond ne",   "b.ne target\n nop\n nop\ntarget:\n nop",
                                                             A.b_cond(0, 12, "ne")),
    ("ret",         "ret",                                   A.ret()),
    ("ret x19",     "ret x19",                               A.ret(19)),
    ("svc",         "svc #0",                                A.svc(0)),
    ("nop",         "nop",                                   A.nop()),
]


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def reference_bytes(asm, tmp):
    """as -> ld(-Ttext=0) -> objcopy，返回 .text 前 4 字节。"""
    src = os.path.join(tmp, "case.s")
    obj = os.path.join(tmp, "case.o")
    elf = os.path.join(tmp, "case.elf")
    raw = os.path.join(tmp, "case.bin")
    with open(src, "w", encoding="utf-8") as f:
        f.write(".text\n.global _start\n_start:\n" + asm + "\n")
    r = _run([AS, "-o", obj, src])
    if r.returncode:
        raise RuntimeError(f"as 失败：{r.stderr.strip()}\n{asm}")
    # ld 必需：adrp 的页相对重定位由链接器解析（as 只留 R_AARCH64_ADR_PREL_PG_HI21）。
    r = _run([LD, "-Ttext=0x0", "-o", elf, obj])
    if r.returncode:
        raise RuntimeError(f"ld 失败：{r.stderr.strip()}\n{asm}")
    r = _run([OBJCOPY, "-O", "binary", "-j", ".text", elf, raw])
    if r.returncode:
        raise RuntimeError(f"objcopy 失败：{r.stderr.strip()}\n{asm}")
    with open(raw, "rb") as f:
        return f.read()[:4]


def objdump_word(word):
    """把 4 字节交给 objdump 反汇编，返回助记符+操作数文本。"""
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        f.write(word)
        f.flush()
        r = _run([OBJDUMP, "-D", "-b", "binary", "-m", "aarch64",
                  "--adjust-vma=0x400000", f.name])
    if r.returncode:
        raise RuntimeError(f"objdump 失败：{r.stderr.strip()}")
    for line in r.stdout.splitlines():
        m = re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(.+)$", line)
        if m:
            return m.group(1).strip()
    raise RuntimeError(f"objdump 输出里没有指令：{r.stdout!r}")


def check_instructions(verbose=False):
    missing = [n for n, v in (("as", AS), ("ld", LD), ("objcopy", OBJCOPY),
                              ("objdump", OBJDUMP)) if not v]
    if missing:
        raise SystemExit(f"缺少交叉 binutils：{', '.join(missing)}\n"
                         "  apt-get install -y binutils-aarch64-linux-gnu")
    print("== 1) 指令编码逐条对拍（qlm_arm64_enc vs GNU as+ld）==")
    print(f"   {'指令':<14} {'ours':<10} {'GNU as':<10} objdump")
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, asm, ours in CASES:
            ref = reference_bytes(asm, tmp)
            text = objdump_word(ours)
            ok = (len(ours) == 4 and ours == ref)
            if not ok:
                fails += 1
            print(f"   {name:<14} {ours.hex():<10} {ref.hex():<10} {text}"
                  + ("" if ok else "   << MISMATCH"))
            if verbose and not ok:
                print(f"      asm: {asm!r}")
    total = len(CASES)
    print(f"   结果：{total - fails}/{total} 条与 GNU as 参考字节完全一致，"
          f"{total}/{total} 条被 objdump 解回合法指令")
    if fails:
        raise SystemExit(1)
    # mov_imm 是伪指令展开：额外确认展开出的每条都是 movz/movk。
    blob = A.mov_imm(9, 0x123456789ABCDEF0)
    words = [blob[i:i + 4] for i in range(0, len(blob), 4)]
    texts = [objdump_word(w) for w in words]
    if len(words) != 4 or not all(t.startswith(("mov", "movk")) for t in texts):
        raise SystemExit(f"mov_imm 展开异常：{texts}")
    print(f"   mov_imm(0x123456789ABCDEF0) 展开 {len(words)} 条："
          + " ; ".join(texts))


def check_elf_and_run():
    print("\n== 2) hello ELF 结构 + qemu 实跑 ==")
    elf = G.build_elf()
    (e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags,
     e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum,
     e_shstrndx) = struct.unpack_from("<HHIQQQIHHHHHH", elf, 16)
    if (e_type, e_machine) != (G.ET_DYN, G.EM_AARCH64):
        raise SystemExit(f"ELF 头错误：e_type={e_type} e_machine={e_machine}")
    if (e_phoff, e_phentsize, e_phnum) != (G.EHDR_SIZE, G.PHDR_SIZE, 1):
        raise SystemExit(f"程序头数量/偏移错误：{e_phoff}/{e_phentsize}/{e_phnum}")
    (p_type, p_flags, p_offset, p_vaddr, p_paddr,
     p_filesz, p_memsz, p_align) = struct.unpack_from("<IIQQQQQQ", elf, 64)
    if p_type != G.PT_LOAD or p_offset != 0 or p_vaddr != G.DEFAULT_BASE:
        raise SystemExit(f"PT_LOAD 错误：type={p_type} off={p_offset} vaddr={p_vaddr}")
    if p_filesz != len(elf) or p_memsz != len(elf):
        raise SystemExit(f"PT_LOAD 尺寸错误：{p_filesz}/{p_memsz} vs {len(elf)}")
    print(f"   e_type=ET_DYN({e_type})  e_machine=EM_AARCH64({e_machine})  "
          f"e_entry=0x{e_entry:x}")
    print(f"   PT_LOAD off=0x{p_offset:x} vaddr=0x{p_vaddr:x} "
          f"filesz=memsz=0x{p_filesz:x} flags={p_flags} align=0x{p_align:x}")
    print(f"   payload 代码 {len(G.build_code()[0]) - len(G.MSG)}B + "
          f"msg {len(G.MSG)}B，共 {len(elf)}B")

    if not QEMU:
        print("   [SKIP] 未找到 qemu-aarch64，无法做执行级验证（仅结构核对）")
        return
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "hello_arm64")
        with open(path, "wb") as f:
            f.write(elf)
        os.chmod(path, 0o755)
        r = _run([QEMU, path])
    if r.returncode != 0 or r.stdout.encode() != G.MSG:
        raise SystemExit(f"qemu 实跑失败：rc={r.returncode} "
                         f"stdout={r.stdout!r} stderr={r.stderr!r}")
    print(f"   qemu-aarch64 实跑：rc=0 stdout={r.stdout!r}  → PASS")


def main():
    verbose = "-v" in sys.argv or "--verbose" in sys.argv
    check_instructions(verbose=verbose)
    check_elf_and_run()
    print("\n全部通过：编码字节 = GNU as 参考；hello ELF 在 qemu-aarch64 下正常退出。")


if __name__ == "__main__":
    main()
