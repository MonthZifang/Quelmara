#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64-1 块 1：**AArch64 序言/尾声/帧槽区**的门禁（只验函数骨架，不验 IR 语义）。

## 这个门禁钉什么

`_emit_fn_a64` 现在是"序言（含帧槽区）+ `_emit_ir_a64` 函数体 + 尾声"。
本门禁走 `qlmc a64-fn-selftest`（**空 FnCtx**），所以函数体 0 条指令，
产物是**纯函数骨架**；IR→A64 的语义由 `tests/a64_hello_test.py` 与
`tests/a64_emu.py` 负责，产品路径的行为由 `tests/a64_arch_test.py` 负责。

**A64-1 块 1 的变化**：帧槽区（`sub sp, sp, #F` + `mov x28, sp`）落进序言，
尾声对应 `add sp, sp, #F`，所以条数从 16 变 **19**、字节从 64 变 **76**。
空 FnCtx 的 `_frame_bytes` = `0*8+32` = 32 → F = 32（16 对齐），是定值。

本门禁只问一件事：**产品发射器 `_emit_fn_a64` 发出的字节，是不是一套
正确的 AAPCS64 序言/帧槽/尾声**。判据分四层，任何一层都独立可失败：

| 层 | 判据 | 为什么是它 |
|---|---|---|
| 1 | `qlmc a64-fn-selftest` 产出 19 条指令 / 76 字节 | 序言 10 条 + 尾声 9 条；长度是定值 |
| 2 | 逐字比对 19 个 32 位指令字 | 字不对，下面全都不用看 |
| 3 | 按 A64 编码**逐字段**解码：`sub sp,sp,#96` / `stp` 的 imm7/Rt/Rt2/Rn / `add rd,rn,#imm12` / 帧槽区 / `ldp` / `ret` | 防止"碰巧对上一个字的数值，但字段拆错" |
| 4 | `aarch64-linux-gnu-objdump -D -b binary -m aarch64` 反汇编，逐条比助记符 + 操作数 | 用第三方反汇编器，不信自写解码器 |

额外判据：

* **保存集**：序言保存的集合必须恰好是 `{x19..x28, x29, x30}`，尾声按
  **相反顺序**逐对恢复（漏一个 = 调用方寄存器被踩；多一个 = 帧算错）。
* **栈对齐**：`sub sp, sp, #96` / `add sp, sp, #96` 与帧槽区 `#F` 的立即数
  必须是 16 的倍数（AAPCS64 要求 SP 始终 16 字节对齐）。
* **`mov x29, sp` / `mov x28, sp` 的编码**：必须是 `add x29, sp, #0`
  （0x910003FD）/ `add x28, sp, #0`（0x910003FC），**不能**是 `_a64_mov`
  的 `orr xD, xzr, xzr`（0xAA1F03FD/0xAA1F03FC）—— 后者会把帧基址设成 0，
  是 A64 骨架最典型的静默错误（31 在移位寄存器形态里是 XZR，不是 SP）。
* **容器**：`--elf` 产物必须是 `e_machine=183` / `ET_DYN` / `p_align=0x4000`
  的 AArch64 ELF，且代码正好从 `ELF_ENTRY_OFF=0x78` 开始、与裸字节相同。
* **GNU as 交叉验证**（可选）：把同一串指令交给 `aarch64-linux-gnu-as`
  汇编，`objcopy -O binary` 后与 qlmc 的裸字节逐字节比较。缺工具时打印
  显式 `[SKIP]`（不是静默跳过），不影响 1–4 层。

## 用法

    python tests/a64_fn_prologue_test.py --qlmc build/impl/qlmc.exe   # PE 走 wine
    python tests/a64_fn_prologue_test.py --qlmc build/a64p/qlmc_new    # ELF 直接跑
    python tests/a64_fn_prologue_test.py --qlmc ... --no-objdump       # 跳过第 4 层

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误
（缺 qlmc、缺 `aarch64-linux-gnu-objdump` 且未显式 `--no-objdump`）。
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_fn_prologue")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")

# 与 bootstrap/qlmc/qlmc.qma 的 A64_SP / A64_FP / A64_LR / A64_SAVE_BYTES /
# A64_FBASE 一致。
A64_SP = 31
A64_FP = 29
A64_LR = 30
A64_FBASE = 28
SAVE_BYTES = 96
# 空 FnCtx 的帧：`_frame_bytes` = 0*8+32 = 32，align16 之后仍是 32。
FRAME_BYTES = 32
N_WORDS = 19
CODE_BYTES = N_WORDS * 4

# ELF64 容器口径（与 bootstrap/qlmc/qlmc.qma 的常量一致）。
ELF_BASE = 0x400000
ELF_ENTRY_OFF = 0x78
EM_AARCH64 = 183

# 期望的 19 条指令（GNU as 的逐字节口径，见测试输出）。
GOLDEN_WORDS = [
    0xD10183FF,  # sub  sp, sp, #96
    0xA9007BFD,  # stp  x29, x30, [sp, #0]
    0x910003FD,  # add  x29, sp, #0      （= mov x29, sp）
    0xA90153F3,  # stp  x19, x20, [sp, #16]
    0xA9025BF5,  # stp  x21, x22, [sp, #32]
    0xA90363F7,  # stp  x23, x24, [sp, #48]
    0xA9046BF9,  # stp  x25, x26, [sp, #64]
    0xA90573FB,  # stp  x27, x28, [sp, #80]
    0xD10083FF,  # sub  sp, sp, #32     （帧槽区，F=32）
    0x910003FC,  # add  x28, sp, #0     （= mov x28, sp，帧基址）
    0x910083FF,  # add  sp, sp, #32     （撤帧槽区）
    0xA94573FB,  # ldp  x27, x28, [sp, #80]
    0xA9446BF9,  # ldp  x25, x26, [sp, #64]
    0xA94363F7,  # ldp  x23, x24, [sp, #48]
    0xA9425BF5,  # ldp  x21, x22, [sp, #32]
    0xA94153F3,  # ldp  x19, x20, [sp, #16]
    0xA9407BFD,  # ldp  x29, x30, [sp, #0]
    0x910183FF,  # add  sp, sp, #96
    0xD65F03C0,  # ret
]

# objdump 的默认别名显示（默认不是 -M no-aliases）。
GOLDEN_ASM = [
    "sub sp, sp, #0x60",
    "stp x29, x30, [sp]",
    "mov x29, sp",
    "stp x19, x20, [sp, #16]",
    "stp x21, x22, [sp, #32]",
    "stp x23, x24, [sp, #48]",
    "stp x25, x26, [sp, #64]",
    "stp x27, x28, [sp, #80]",
    "sub sp, sp, #0x20",
    "mov x28, sp",
    "add sp, sp, #0x20",
    "ldp x27, x28, [sp, #80]",
    "ldp x25, x26, [sp, #64]",
    "ldp x23, x24, [sp, #48]",
    "ldp x21, x22, [sp, #32]",
    "ldp x19, x20, [sp, #16]",
    "ldp x29, x30, [sp]",
    "add sp, sp, #0x60",
    "ret",
]


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """把可执行文件变成 argv 前缀：.py → python，ELF → 直接跑，其余 → wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit("FAIL：Linux 上需要 wine 才能执行 qlmc 产出的 PE")
    return [wine, path]


def run(cmd, timeout=600):
    env = dict(os.environ, WINEDEBUG="-all") if os.name != "nt" else None
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = ""
            stderr = "TIMEOUT"
        return _R()


class Ledger:
    def __init__(self):
        self.ok = 0
        self.bad = 0
        self.skip = 0

    def record(self, name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" —— {detail}" if detail else ""))
        if ok:
            self.ok += 1
        else:
            self.bad += 1
        return ok

    def skip_(self, name, why):
        print(f"  [SKIP] {name} —— {why}")
        self.skip += 1


# ---------------------------------------------------------------------------
# 判据 1/2：产物 + 逐字
# ---------------------------------------------------------------------------
def probe_product(exe, workdir):
    raw = os.path.join(workdir, "a64_fn.bin")
    elf = os.path.join(workdir, "a64_fn.elf")
    for p in (raw, elf):
        if os.path.exists(p):
            os.remove(p)
    # 传给 qlmc 的路径必须是**相对 ROOT** 的：PE 版在 wine 下跑时，wine 对
    # Linux 绝对路径的映射不可靠（现有夹具全部用相对路径，同一口径）。
    raw_arg = os.path.relpath(raw, ROOT)
    elf_arg = os.path.relpath(elf, ROOT)
    r = run(tool_cmd(exe) + ["a64-fn-selftest", "-o", raw_arg, "--elf", elf_arg])
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0 or not os.path.exists(raw):
        return None, f"rc={r.returncode}：{text[:200]}"
    data = open(raw, "rb").read()
    if len(data) != CODE_BYTES:
        return None, f"裸函数 {len(data)} 字节（期望 {CODE_BYTES}）"
    words = list(struct.unpack("<%dI" % N_WORDS, data))
    if words != GOLDEN_WORDS:
        bad = [(i, f"{a:08X}", f"{b:08X}")
               for i, (a, b) in enumerate(zip(words, GOLDEN_WORDS)) if a != b]
        return None, "指令字不同：" + ", ".join(
            f"#{i} {got}≠{want}" for i, got, want in bad)
    return data, f"{CODE_BYTES} 字节 / {N_WORDS} 条指令逐字一致"


# ---------------------------------------------------------------------------
# 判据 3：逐字段解码 + 保存集 + 对齐
# ---------------------------------------------------------------------------
def decode_and_check(words):
    """返回 (ok, detail)；纯函数，任何断言失败都返回原因而不是抛异常。"""
    if len(words) != N_WORDS:
        return False, f"{len(words)} 字（期望 {N_WORDS}）"

    def f(w, hi, lo):
        return (w >> lo) & ((1 << (hi - lo + 1)) - 1)

    # 0: sub sp, sp, #imm12  （sf=1, op=1, S=0, 100010, sh=0）
    w = words[0]
    if (w & 0xFF800000) != 0xD1000000:
        return False, f"#0 不是 SUB 立即数：{w:08X}"
    if f(w, 22, 22) != 0 or f(w, 21, 10) != SAVE_BYTES:
        return False, f"#0 sub 立即数 {f(w, 21, 10)}（期望 {SAVE_BYTES}）"
    if f(w, 9, 5) != A64_SP or f(w, 4, 0) != A64_SP:
        return False, f"#0 sub 寄存器 Rn={f(w,9,5)} Rd={f(w,4,0)}（期望 SP/SP）"
    if SAVE_BYTES % 16 != 0:
        return False, f"保存区 {SAVE_BYTES}B 不是 16 的倍数"

    # 1: stp x29, x30, [sp, #0]；3..7: stp x19..x28, 每对 16 字节
    for idx, off, rt, rt2 in [(1, 0, A64_FP, A64_LR)] + [
            (3 + k, 16 + 16 * k, 19 + 2 * k, 20 + 2 * k) for k in range(5)]:
        w = words[idx]
        if (w & 0xFFC00000) != 0xA9000000:
            return False, f"#{idx} 不是 STP（64 位、offset 形态）：{w:08X}"
        imm = f(w, 21, 15) * 8
        if imm != off:
            return False, f"#{idx} stp 偏移 {imm}（期望 {off}）"
        if f(w, 4, 0) != rt or f(w, 14, 10) != rt2 or f(w, 9, 5) != A64_SP:
            return False, (f"#{idx} stp 寄存器 x{f(w,4,0)}/x{f(w,14,10)}"
                           f"（期望 x{rt}/x{rt2}）或基址不是 SP")
    # 2: add x29, sp, #0 —— mov x29, sp 的**正确**编码
    w = words[2]
    if (w & 0xFF800000) != 0x91000000:
        return False, f"#2 不是 ADD 立即数：{w:08X}"
    if (f(w, 4, 0), f(w, 9, 5), f(w, 21, 10), f(w, 22, 22)) != (A64_FP, A64_SP, 0, 0):
        return False, (f"#2 不是 add x29, sp, #0（Rd={f(w,4,0)} Rn={f(w,9,5)} "
                       f"imm={f(w,21,10)} sh={f(w,22,22)}）")
    if w == 0xAA1F03FD:
        return False, "#2 是 orr x29, xzr, xzr（Rm=31 是 XZR 不是 SP）"

    # 8: sub sp, sp, #F（帧槽区）；9: add x28, sp, #0（= mov x28, sp）
    w = words[8]
    if (w & 0xFF800000) != 0xD1000000:
        return False, f"#8 不是 SUB 立即数：{w:08X}"
    if f(w, 22, 22) != 0 or f(w, 21, 10) != FRAME_BYTES:
        return False, (f"#8 帧槽区 sub 立即数 {f(w, 21, 10)}"
                       f"（期望 {FRAME_BYTES}）")
    if f(w, 9, 5) != A64_SP or f(w, 4, 0) != A64_SP:
        return False, f"#8 sub 寄存器 Rn={f(w,9,5)} Rd={f(w,4,0)}（期望 SP/SP）"
    w = words[9]
    if (w & 0xFF800000) != 0x91000000:
        return False, f"#9 不是 ADD 立即数：{w:08X}"
    if (f(w, 4, 0), f(w, 9, 5), f(w, 21, 10), f(w, 22, 22)) != (A64_FBASE, A64_SP, 0, 0):
        return False, (f"#9 不是 add x28, sp, #0（Rd={f(w,4,0)} Rn={f(w,9,5)} "
                       f"imm={f(w,21,10)} sh={f(w,22,22)}）")
    if w == 0xAA1F03FC:
        return False, "#9 是 orr x28, xzr, xzr（帧基址会变成 0）"
    if FRAME_BYTES % 16 != 0:
        return False, f"帧槽区 {FRAME_BYTES}B 不是 16 的倍数"

    # 10: add sp, sp, #F（撤帧槽区）；11..16: ldp，反序恢复
    w = words[10]
    if (w & 0xFF800000) != 0x91000000:
        return False, f"#10 不是 ADD 立即数：{w:08X}"
    if (f(w, 4, 0), f(w, 9, 5), f(w, 21, 10), f(w, 22, 22)) != (A64_SP, A64_SP, FRAME_BYTES, 0):
        return False, f"#10 不是 add sp, sp, #{FRAME_BYTES}"
    for idx, off, rt, rt2 in [
            (11 + k, 80 - 16 * k, 27 - 2 * k, 28 - 2 * k) for k in range(5)
    ] + [(16, 0, A64_FP, A64_LR)]:
        w = words[idx]
        if (w & 0xFFC00000) != 0xA9400000:
            return False, f"#{idx} 不是 LDP（64 位、offset 形态）：{w:08X}"
        imm = f(w, 21, 15) * 8
        if imm != off:
            return False, f"#{idx} ldp 偏移 {imm}（期望 {off}）"
        if f(w, 4, 0) != rt or f(w, 14, 10) != rt2 or f(w, 9, 5) != A64_SP:
            return False, (f"#{idx} ldp 寄存器 x{f(w,4,0)}/x{f(w,14,10)}"
                           f"（期望 x{rt}/x{rt2}）或基址不是 SP")
    # 17: add sp, sp, #96
    w = words[17]
    if (w & 0xFF800000) != 0x91000000:
        return False, f"#17 不是 ADD 立即数：{w:08X}"
    if (f(w, 4, 0), f(w, 9, 5), f(w, 21, 10), f(w, 22, 22)) != (A64_SP, A64_SP, SAVE_BYTES, 0):
        return False, f"#17 不是 add sp, sp, #{SAVE_BYTES}"
    # 18: ret x30
    w = words[18]
    if (w & 0xFFFFFC1F) != 0xD65F0000:
        return False, f"#18 不是 RET：{w:08X}"
    if f(w, 9, 5) != A64_LR:
        return False, f"#18 ret x{f(w,9,5)}（期望 x30）"

    # 保存集：序言恰好保存 {x19..x28, x29, x30}，尾声按**相反的成对顺序**恢复。
    # 每对内部仍是 (低号, 高号)——stp/ldp 的 Rt/Rt2 不能互换，而语义上两个
    # 寄存器总是一起存取；真正的判据是"成对顺序相反"。
    saved_pairs = [(A64_FP, A64_LR)] + [(19 + 2 * k, 20 + 2 * k)
                                        for k in range(5)]
    restored_pairs = [(27 - 2 * k, 28 - 2 * k) for k in range(5)] + [(A64_FP, A64_LR)]
    saved = [r for pair in saved_pairs for r in pair]
    if sorted(saved) != list(range(19, 31)):
        return False, f"序言保存集 {sorted(saved)} ≠ 19..30"
    if restored_pairs != list(reversed(saved_pairs)):
        return False, f"尾声成对顺序 {restored_pairs} 不是序言的反序"
    return True, ("sub/stp/add/ldp/ret 字段正确；保存集 = x19..x30；"
                  f"保存区 96B + 帧槽区 {FRAME_BYTES}B 均 16 对齐")


# ---------------------------------------------------------------------------
# 判据 4：第三方反汇编器
# ---------------------------------------------------------------------------
OBJ_RE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)(?:\s+(.*?))?\s*$")


def parse_objdump(text):
    out = []
    for line in text.splitlines():
        m = OBJ_RE.match(line)
        if not m:
            continue
        addr, word, mnem, ops = m.groups()
        out.append((int(addr, 16), int(word, 16), mnem,
                    (ops or "").replace("\t", " ").strip()))
    return out


def _norm_asm(s):
    """把 binutils 的等价写法归一，避免版本差异造成假红。

    * 偏移 0 的 `[sp, #0]` 与 `[sp]` 是同一编码，不同版本显示不同；
    * `add x29, sp, #0` 的别名是 `mov x29, sp`（默认开别名，`-M no-aliases`
      会显示前者）。两者都证明"SP → x29"，本测试钉的是编码字段（第 2 层），
      这里只归一显示。
    """
    s = s.replace("[sp, #0]", "[sp]")
    s = s.replace("add x29, sp, #0x0", "mov x29, sp")
    return s


def probe_objdump(objdump, raw, want_addr=ELF_BASE + ELF_ENTRY_OFF):
    r = subprocess.run([objdump, "-D", "-b", "binary", "-m", "aarch64",
                        f"--adjust-vma=0x{want_addr:x}", raw],
                       capture_output=True, text=True,
                       env=dict(os.environ, LC_ALL="C"))
    if r.returncode != 0:
        return False, f"objdump rc={r.returncode}：{(r.stderr or '').strip()[:160]}"
    ins = parse_objdump(r.stdout)
    if len(ins) != N_WORDS:
        return False, f"objdump 解出 {len(ins)} 条（期望 {N_WORDS}）"
    fails = []
    for i, (addr, word, mnem, ops) in enumerate(ins):
        if word != GOLDEN_WORDS[i]:
            fails.append(f"#{i} 字 {word:08X}≠{GOLDEN_WORDS[i]:08X}")
        if addr != want_addr + i * 4:
            fails.append(f"#{i} 地址 {addr:#x}")
        got = _norm_asm((mnem + " " + ops).strip())
        if got != _norm_asm(GOLDEN_ASM[i]):
            fails.append(f"#{i} 反汇编 {got!r}≠{GOLDEN_ASM[i]!r}")
    if fails:
        return False, "；".join(fails[:6])
    return True, "objdump 16/16 助记符+操作数一致"


def probe_gnu_as(raw):
    """可选：用 GNU as 汇编同一串指令，逐字节比对（证明"手写期望"不虚）。"""
    asm = shutil.which("aarch64-linux-gnu-as")
    objcopy = shutil.which("aarch64-linux-gnu-objcopy")
    objdump = shutil.which("aarch64-linux-gnu-objdump")
    if not (asm and objcopy and objdump):
        return None, "缺 aarch64-linux-gnu-as/objcopy"
    src = os.path.join(BUILD, "golden.s")
    obj = os.path.join(BUILD, "golden.o")
    bin_ = os.path.join(BUILD, "golden.bin")
    with open(src, "w", encoding="utf-8") as f:
        for line in GOLDEN_ASM:
            f.write("    " + line + "\n")
    r = subprocess.run([asm, "-o", obj, src], capture_output=True, text=True)
    if r.returncode != 0:
        return None, f"as rc={r.returncode}：{(r.stderr or '').strip()[:120]}"
    r = subprocess.run([objcopy, "-O", "binary", "-j", ".text", obj, bin_],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None, f"objcopy rc={r.returncode}：{(r.stderr or '').strip()[:120]}"
    want = open(bin_, "rb").read()
    got = open(raw, "rb").read()
    if got != want:
        return False, f"GNU as 字节不同（{len(got)}B vs {len(want)}B）"
    return True, "GNU as 汇编结果逐字节相同"


# ---------------------------------------------------------------------------
# 容器：--elf
# ---------------------------------------------------------------------------
def probe_elf(path, raw):
    try:
        data = open(path, "rb").read()
    except OSError as e:
        return False, f"读不到 {path}：{e}"
    if len(data) != ELF_ENTRY_OFF + CODE_BYTES:
        return False, f"ELF {len(data)} 字节（期望 {ELF_ENTRY_OFF + CODE_BYTES}）"
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return False, "不是 ELFCLASS64/ELFDATA2LSB"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    e_entry, e_phoff = struct.unpack_from("<QQ", data, 0x18)
    _e_ehsize, _e_phentsize, e_phnum = struct.unpack_from("<HHH", data, 0x34)
    if (e_type, e_machine) != (3, EM_AARCH64):
        return False, f"e_type={e_type} e_machine={e_machine}"
    if e_entry != ELF_BASE + ELF_ENTRY_OFF or e_phoff != 64 or e_phnum != 1:
        return False, f"e_entry={e_entry:#x} e_phoff={e_phoff} e_phnum={e_phnum}"
    (p_type, p_flags, p_off, p_vaddr, _paddr, p_filesz, p_memsz,
     p_align) = struct.unpack_from("<IIQQQQQQ", data, 64)
    if p_type != 1 or p_off != 0 or p_vaddr != ELF_BASE:
        return False, f"PT_LOAD 字段 type={p_type} off={p_off} vaddr={p_vaddr:#x}"
    if p_filesz != len(data) or p_memsz != len(data):
        return False, f"p_filesz={p_filesz} p_memsz={p_memsz}（期望 {len(data)}）"
    if p_align != 0x4000:
        return False, f"p_align={p_align:#x}（期望 0x4000）"
    if data[ELF_ENTRY_OFF:] != raw:
        return False, "容器内代码与裸函数字节不同"
    return True, "ET_DYN/e_machine=183/p_align=0x4000；代码从 0x78 起逐字节相同"


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="已构建的 qlmc")
    ap.add_argument("--objdump", default=None,
                    help="aarch64 objdump（默认找 aarch64-linux-gnu-objdump）")
    ap.add_argument("--no-objdump", action="store_true",
                    help="显式跳过第 4 层（反汇编）")
    ap.add_argument("--workdir", default=BUILD)
    a = ap.parse_args()

    exe = os.path.abspath(a.qlmc)
    if not os.path.exists(exe):
        print(f"FAIL：找不到 qlmc {exe}")
        return 2
    os.makedirs(a.workdir, exist_ok=True)

    objdump = a.objdump
    if not a.no_objdump:
        objdump = objdump or shutil.which("aarch64-linux-gnu-objdump")
        if not objdump or not os.path.exists(objdump):
            print("FAIL：本机没有 aarch64-linux-gnu-objdump —— 第 4 层无法验证。")
            print("      装 binutils-aarch64-linux-gnu，或显式传 --no-objdump。")
            print("      （不允许静默跳过反汇编判据。）")
            return 2

    print(f"== A64 序言/尾声门禁：{a.qlmc} ==")
    led = Ledger()
    raw, detail = probe_product(exe, a.workdir)
    led.record(f"1  自检产物 {CODE_BYTES}B / {N_WORDS} 条指令", raw is not None, detail)
    if raw is None:
        print(f"PASS={led.ok} FAIL={led.bad}")
        return 1
    raw_path = os.path.join(a.workdir, "a64_fn.bin")

    words = list(struct.unpack("<%dI" % N_WORDS, raw))
    ok, detail = decode_and_check(words)
    led.record("2  编码字段 / 保存集 / 16B 对齐", ok, detail)

    if a.no_objdump:
        led.skip_("3  第三方反汇编", "显式 --no-objdump")
    else:
        ok, detail = probe_objdump(objdump, raw_path)
        led.record("3  objdump 反汇编", ok, detail)

    ok_as, detail_as = probe_gnu_as(raw_path)
    if ok_as is None:
        led.skip_("4  GNU as 交叉验证", detail_as)
    else:
        led.record("4  GNU as 交叉验证", ok_as, detail_as)

    ok, detail = probe_elf(os.path.join(a.workdir, "a64_fn.elf"), raw)
    led.record("5  --elf 容器（183/ET_DYN/0x4000）", ok, detail)

    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    return 0 if led.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
