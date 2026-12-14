#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64-1 块 1 的**主判据**：`fn main(){print("hi")}` 真的在 AArch64 上跑出 `hi`。

## 这个门禁钉什么

施工图 `docs/handoff/A64-EMIT-IR-DESIGN.md` §4 块 1 的判据原样落成四层，
任何一层都独立可失败，而且**每一层抓的是不同的失效面**（§6.0）：

| 层 | 判据 | 抓什么 |
|---|---|---|
| L1 | 反汇编：`ADRP+ADD` 算出来的地址真的指向 `[len=2]"hi"`；至少一条 `bl` 的目标是 `print_str` 的入口（`ldur x2,[x0,#-8]`） | 翻译错（选错寄存器/回填只写了一个字） |
| L3 | `qemu-aarch64` 执行：stdout == `hi\\n`，rc == 0 | 语义错 / 结构错（对齐、帧、重定位） |
| L5 | `tests/a64_emu.py`（独立按位解码器）在**三个固定 load_bias** 下跑同一产物，stdout/rc 与 qemu 相同 | **无 qemu 的 CI 层**；顺带覆盖 PIE bias |
| L6 | `readelf -h/-l`：`Machine: AArch64` / `Type: DYN` / `e_entry=0x400078` / 单 `PT_LOAD` RWX / `p_align=0x4000` | 容器回归 |
| L6' | `qemu-aarch64 -strace`：只见 `write(64,...)` 与 `exit_group(94)`，**不出现 x86 号** `write(1,` / `exit_group(231` | syscall 号映射（这条抓"stdout 对了但打到了别的地方"） |

## 已知陷阱（施工图 §6.8 最后一行）

**产物必须 `chmod +x`**：本机实测 `chmod 644` 时 `qemu-aarch64` **静默 rc=1**，
不报错 —— 会被误判成"发射器错"。所以产品路径的进入条件是
`os.access(exe, os.X_OK)`，而且这条本身也是一个断言。

## 用法

    python3 tests/a64_hello_test.py --qlmc build/impl/qlmc.exe        # PE 走 wine
    python3 tests/a64_hello_test.py --qlmc build/a64/qlmc_elf         # ELF 直接跑
    python3 tests/a64_hello_test.py --qlmc ... --no-qemu               # CI 层（L1/L5/L6）
    python3 tests/a64_hello_test.py --self-test                        # 不需要编译器

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import re
import shutil
import stat
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_hello")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")

SRC = "fn main(){print(\"hi\")}\n"
WANT_OUT = b"hi\n"
WANT_RC = 0
# 块 1 的第 7 个 opcode 是 EXIT：单独一个夹具，同时验"退出码真的传出去"。
EXIT_SRC = "fn main(){\n    print(\"bye\")\n    exit(3)\n}\n"
EXIT_OUT = b"bye\n"
EXIT_RC = 3

# ELF64 容器口径
ELF_BASE = 0x400000
ELF_ENTRY = 0x400078
EM_AARCH64 = 183
ET_DYN = 3

# 独立解码器跑的三个固定 load_bias（ET_DYN）。固定而不是随机：
# 随机 bias 会让"只在某些页偏移下错"的 PIE bug 概率性假绿。
EMU_BIASES = (0x10000000, 0x40000000, 0x7F000000)

OBJ_RE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)(?:\s+(.*?))?\s*$")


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
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def run(cmd, timeout=600, env_extra=None):
    env = dict(os.environ, WINEDEBUG="-all")
    if env_extra:
        env.update(env_extra)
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
        self.fail_names = []

    def record(self, name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" —— {detail}" if detail else ""))
        if ok:
            self.ok += 1
        else:
            self.bad += 1
            self.fail_names.append(name)
        return ok

    def skip_(self, name, why):
        print(f"  [SKIP] {name} —— {why}")
        self.skip += 1


# ---------------------------------------------------------------------------
# L6：容器（readelf -h/-l 的口径换成直接解析字节，避免依赖 binutils 版本）
# ---------------------------------------------------------------------------
def check_container_bytes(data):
    if len(data) < 0x78:
        return False, f"产物只有 {len(data)} 字节"
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return False, "不是 ELFCLASS64/ELFDATA2LSB"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    e_entry, e_phoff = struct.unpack_from("<QQ", data, 0x18)
    _eh, e_phentsize, e_phnum = struct.unpack_from("<HHH", data, 0x34)
    if (e_type, e_machine) != (ET_DYN, EM_AARCH64):
        return False, f"e_type={e_type}（期望 {ET_DYN}）e_machine={e_machine}（期望 {EM_AARCH64}）"
    if e_entry != ELF_ENTRY:
        return False, f"e_entry={e_entry:#x}（期望 {ELF_ENTRY:#x}）"
    if e_phnum != 1 or e_phoff != 64:
        return False, f"e_phnum={e_phnum} e_phoff={e_phoff}（期望 1 / 64）"
    (p_type, p_flags, p_off, p_vaddr, _pa, p_filesz, p_memsz,
     p_align) = struct.unpack_from("<IIQQQQQQ", data, 64)
    if p_type != 1:
        return False, f"p_type={p_type}（期望 PT_LOAD=1）"
    if p_off != 0 or p_vaddr != ELF_BASE:
        return False, f"p_offset={p_off} p_vaddr={p_vaddr:#x}（期望 0 / {ELF_BASE:#x}）"
    if p_filesz > len(data) or p_memsz < p_filesz:
        return False, f"p_filesz={p_filesz} p_memsz={p_memsz} 文件 {len(data)}"
    if p_align != 0x4000:
        return False, f"p_align={p_align:#x}（期望 0x4000，Android 16KB 页）"
    if (p_flags & 7) != 7:
        return False, f"p_flags={p_flags:#x}（期望 RWX=7）"
    return True, (f"AArch64/ET_DYN/e_entry={e_entry:#x}/单 PT_LOAD RWX/"
                  f"p_align=0x4000（{len(data)} 字节）")


def probe_container(path):
    try:
        data = open(path, "rb").read()
    except OSError as e:
        return False, f"读不到产物：{e}"
    return check_container_bytes(data)


# ---------------------------------------------------------------------------
# L1：反汇编（第三方 objdump）
# ---------------------------------------------------------------------------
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


ADR_RE = re.compile(r"^(x\d+),\s*(0x[0-9a-f]+)$")
ADD_RE = re.compile(r"^(x\d+),\s*(x\d+),\s*#(0x[0-9a-f]+|\d+)$")


def find_adrp_add_targets(ins):
    """找出所有 `adrp Xn, page` + 紧随其后的 `add Xn, Xn, #imm` 组合。

    返回 [(adrp_addr, reg, target_addr)]。只认**同寄存器、紧邻**的形态：
    这正是 `_a64_adrp_add_ph` / `_a64_adrp_add_seq` 的对，而"只回填了第一字"
    的 bug 会让 target 落在页首（下一次断言立刻红）。
    """
    res = []
    for i in range(len(ins) - 1):
        a0, _w0, m0, o0 = ins[i]
        a1, _w1, m1, o1 = ins[i + 1]
        if m0 != "adrp" or m1 != "add":
            continue
        m = ADR_RE.match(o0)
        n = ADD_RE.match(o1)
        if not m or not n:
            continue
        r0, page = m.group(1), int(m.group(2), 16)
        r1, r2, imm = n.group(1), n.group(2), int(n.group(3), 0)
        if r0 != r1 or r0 != r2:
            continue
        res.append((a0, r0, page + imm))
    return res


def check_lea_target(ins, data, want, base=ELF_BASE):
    """判据：**至少有一对 `adrp+add` 算出的地址指向 `[len]"want"` 串**。

    `_a64_apply_fix` 的 form 2 少写一个字时，target 会落在页首/页内偏移 0，
    这里的 `[addr-8]==len && addr[:n]==want` 立刻不成立。
    """
    hits = []
    for a0, reg, addr in find_adrp_add_targets(ins):
        off = addr - base
        if off < 8 or off + len(want) > len(data):
            continue
        ln = struct.unpack_from("<Q", data, off - 8)[0]
        if ln == len(want) and data[off:off + len(want)] == want:
            hits.append((a0, reg, addr))
    if not hits:
        return False, f"没有一对 ADRP+ADD 指向 {want!r}（LEA 回填可能只写了一个字）"
    return True, "ADRP+ADD → " + ", ".join(f"{r}={a:#x}" for _o, r, a in hits)


def find_print_str_entry(ins):
    """`print_str` 的入口 = `ldur x2, [x0, #-8]`（RT_PSTR 的第一条）。"""
    for addr, _w, mnem, ops in ins:
        if mnem == "ldur" and ops.replace(" ", "") == "x2,[x0,#-8]":
            return addr
    return None


def check_bl_to_pstr(ins):
    """判据：至少一条 `bl` 的目标 == `print_str` 入口（FK_RT 回填正确）。"""
    entry = find_print_str_entry(ins)
    if entry is None:
        return False, "找不到 print_str 入口（ldur x2,[x0,#-8]）"
    bls = []
    for addr, word, mnem, ops in ins:
        if mnem != "bl":
            continue
        m = re.match(r"^(0x[0-9a-f]+)$", ops)
        if not m:
            continue
        tgt = int(m.group(1), 16)
        bls.append((addr, tgt))
    if not bls:
        return False, "反汇编里一条 bl 都没有（OP_PRINT 没发出来？）"
    hit = [b for b in bls if b[1] == entry]
    if not hit:
        return False, (f"没有 bl 指向 print_str@{entry:#x}；实际目标 "
                       + ", ".join(f"{t:#x}" for _a, t in bls[:6]))
    return True, f"{len(hit)} 条 bl → print_str@{entry:#x}"


def probe_disasm(objdump, path):
    # 两个细节都会让 L1 层"看起来在验、实际什么都没验"：
    #   · `-D`（不是 `-d`）：`-b binary` 没有 .text 节，`-d` 只解"代码节" → 0 条；
    #   · `--adjust-vma=ELF_BASE`（不是 ELF_ENTRY）：这里喂的是**整个文件**，
    #     ehdr+phdr 占前 0x78 字节；单个 PT_LOAD 的 p_offset=0 / p_vaddr=0x400000，
    #     所以"地址 = 0x400000 + 文件偏移"才对得上真实虚址。用 0x400078 会让
    #     每条指令的地址整体偏 0x78（判据仍会"碰巧"绿，但报告里的地址是错的）。
    r = subprocess.run([objdump, "-D", "-b", "binary", "-m", "aarch64",
                        f"--adjust-vma={ELF_BASE:#x}", path],
                       capture_output=True, text=True,
                       env=dict(os.environ, LC_ALL="C"))
    if r.returncode != 0:
        return None, f"objdump rc={r.returncode}：{(r.stderr or '').strip()[:160]}"
    ins = parse_objdump(r.stdout)
    if len(ins) < 8:
        return None, f"objdump 只解出 {len(ins)} 条指令"
    return ins, f"{len(ins)} 条指令"


# ---------------------------------------------------------------------------
# L3/L5：执行
# ---------------------------------------------------------------------------
def check_stdout(got, want=WANT_OUT, rc=0, want_rc=WANT_RC):
    return got == want and rc == want_rc, f"stdout={got!r} rc={rc}"


MOVX8_RE = re.compile(r"^x8,\s*#(0x[0-9a-f]+|\d+)$")


def check_syscall_nums(ins, allowed=(64, 94)):
    """静态判据：每条 `svc #0` 之前，x8 必须是 **A64 号**（64=write / 94=exit_group）。

    为什么不靠 `-strace` 判号：qemu-user 打印的是"解出来的名字 + 实参"，
    调用号本身不出现（`write(1,...)` 里的 1 是 fd）。要在字节层钉死号，
    只能读 `svc` 前那条 `mov x8, #imm`。
    """
    num = None
    seen = []
    bad = []
    for addr, _word, mnem, ops in ins:
        # objdump 会给小立即数补一条 `// #N` 注释（`mov x8, #0x40 // #64`），
        # 先切掉再匹配，否则整条判据永远 `#None`。
        ops = ops.split("//")[0].strip()
        if mnem in ("mov", "movz", "movz_x"):
            m = MOVX8_RE.match(ops)
            if m:
                num = int(m.group(1), 0)
        elif mnem == "svc":
            seen.append(num)
            if num not in allowed:
                bad.append((addr, num))
            num = None
    if not seen:
        return False, "反汇编里一条 svc 都没有（syscall 层没发出来？）"
    if bad:
        return False, ("svc 前的 x8 不是 A64 号：" +
                       ", ".join(f"{a:#x}:#{n}" for a, n in bad))
    return True, f"{len(seen)} 条 svc，x8 = {seen}（全部 ∈ {list(allowed)}）"


def probe_qemu(qemu, exe):
    r = run([qemu, exe])
    if r.returncode is None:
        return False, "qemu 没有返回码"
    return check_stdout((r.stdout or "").encode(), rc=r.returncode)


# qemu-user 的 `-strace` 打的是**解出来的名字 + 实参**（`write(1,...)` 里的 1 是
# fd，不是调用号），所以这里判"名字序列"，调用号本身由
# `check_syscall_nums()` 从反汇编里直接读 x8 立即数来钉 —— 两处互补。
STRACE_RE = re.compile(r"^\d+\s+([a-z_0-9]+)\(", re.M)
X86_ONLY_NAMES = {"setxattr", "setxattrat", "exit"}


def parse_strace_names(text):
    return [m.group(1) for m in STRACE_RE.finditer(text)]


def check_strace_names(names):
    """A64 号必须是 write(64) / exit_group(94) 解出来的名字。

    若发射器把 x86 号写进去（write=1 / exit_group=231），在 AArch64 上
    #1 是 `setxattr`、#231 不存在 —— 名字立刻不同。这正是这一条要抓的。
    """
    bad = [n for n in names if n in X86_ONLY_NAMES]
    if bad:
        return False, f"出现 x86 号解出来的名字 {bad}（syscall 号没翻译）"
    if names.count("write") != 2:
        return False, f"write 调用 {names.count('write')} 次（期望 2：正文 + 换行）"
    if names.count("exit_group") != 1:
        return False, f"exit_group 调用 {names.count('exit_group')} 次（期望 1）"
    return True, "名字序列 = " + " → ".join(names)


def probe_qemu_strace(qemu, exe):
    r = run([qemu, "-strace", exe])
    text = (r.stderr or "") + (r.stdout or "")
    if r.returncode != 0:
        return False, f"qemu -strace rc={r.returncode}（程序本身没跑通）"
    return check_strace_names(parse_strace_names(text))


def probe_emu(path):
    """L5：独立解码器，三个固定 bias。"""
    emu = os.path.join(ROOT, "tests", "a64_emu.py")
    outs = []
    for bias in EMU_BIASES:
        r = subprocess.run([sys.executable, emu, path], capture_output=True,
                           text=True, timeout=300,
                           env=dict(os.environ, QLM_A64_BIAS=hex(bias)))
        ok, detail = check_stdout((r.stdout or "").encode(), rc=r.returncode)
        if not ok:
            return False, f"bias={bias:#x}：{detail} {(r.stderr or '')[:120]}"
        outs.append(hex(bias))
    return True, f"模拟器 3/3 bias 一致（{', '.join(outs)}）"


# ---------------------------------------------------------------------------
def probe_self_test():
    """负控：每个判据都必须能红（R4 纪律）。不需要编译器。"""
    led = Ledger()
    ok, _ = check_stdout(b"hi\n", rc=0)
    led.record("N1 stdout 判据：对的必须绿", ok)
    ok, _ = check_stdout(b"bye\n", rc=0)
    led.record("N2 stdout 判据：错的必须红", not ok)
    ok, _ = check_stdout(b"hi\n", rc=1)
    led.record("N3 rc 判据：rc 不同必须红", not ok)

    # 造一个最小"镜像"：0x400000 起 4KB，0x400100 处放 [len=2]"hi"
    data = bytearray(b"\x00" * 0x1000)
    struct.pack_into("<Q", data, 0x100 - 8, 2)
    data[0x100:0x103] = b"hi\x00"
    good = [(0x400078, 0, "adrp", "x9, 0x400000"),
            (0x40007c, 0, "add", "x9, x9, #0x100")]
    ok, _ = check_lea_target(good, bytes(data), b"hi")
    led.record("N4 LEA 判据：adrp+add 指对必须绿", ok)
    bad = [(0x400078, 0, "adrp", "x9, 0x400000"),
           (0x40007c, 0, "add", "x9, x9, #0x0")]     # 只回填了 adrp（页首）
    ok, _ = check_lea_target(bad, bytes(data), b"hi")
    led.record("N5 LEA 判据：ADRP+ADD 少写一字必须红", not ok)
    data2 = bytearray(data)
    data2[0x100] = ord("X")
    ok, _ = check_lea_target(good, bytes(data2), b"hi")
    led.record("N6 LEA 判据：串内容不对必须红", not ok)

    # 静态 syscall 号判据：伪造两条序列，只认 A64 号
    good_svc = [(0x400078, 0, "mov", "x8, #0x40"),
                (0x40007c, 0, "svc", "#0x0")]
    bad_svc = [(0x400078, 0, "mov", "x8, #0x1"),
               (0x40007c, 0, "svc", "#0x0")]
    led.record("N6b syscall 号判据：x8=64 必须绿", check_syscall_nums(good_svc)[0])
    led.record("N6c syscall 号判据：x8=1 必须红", not check_syscall_nums(bad_svc)[0])
    names_ok, _ = check_strace_names(["write", "write", "exit_group"])
    names_bad, _ = check_strace_names(["setxattr", "setxattr", "exit_group"])
    led.record("N6d strace 名字判据：write×2+exit_group 绿、setxattr 红",
               names_ok and not names_bad)

    # 容器：把 e_machine / e_type / p_align 改掉，判据必须红
    try:
        art = os.path.join(BUILD, "hi.elf")
        raw = bytearray(open(art, "rb").read())
        ok0, _ = check_container_bytes(bytes(raw))
        led.record("N7 容器判据：真产物必须绿", ok0)
        bad = bytearray(raw)
        struct.pack_into("<H", bad, 0x12, 62)          # AArch64 → x86-64
        ok1, _ = check_container_bytes(bytes(bad))
        led.record("N8 容器判据：e_machine=62 必须红", not ok1)
        bad = bytearray(raw)
        struct.pack_into("<H", bad, 0x10, 2)           # ET_DYN → ET_EXEC
        ok2, _ = check_container_bytes(bytes(bad))
        led.record("N9 容器判据：ET_EXEC 必须红", not ok2)
        bad = bytearray(raw)
        struct.pack_into("<Q", bad, 64 + 48, 0x1000)   # p_align 0x4000 → 0x1000
        ok3, _ = check_container_bytes(bytes(bad))
        led.record("N10 容器判据：p_align 0x1000 必须红", not ok3)
    except OSError:
        led.skip_("N7-N10 容器判据负控", f"没有 {art}（先跑一次正常构建）")
    return led


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="已构建的 qlmc")
    ap.add_argument("--qemu", default=None, help="qemu-aarch64（默认找 PATH）")
    ap.add_argument("--objdump", default=None,
                    help="aarch64 objdump（默认找 aarch64-linux-gnu-objdump）")
    ap.add_argument("--no-qemu", action="store_true",
                    help="显式跳过 L3/-strace（CI 层：L1/L5/L6 仍要过）")
    ap.add_argument("--self-test", action="store_true",
                    help="只跑判据的负控（不需要编译器）")
    ap.add_argument("--workdir", default=BUILD)
    a = ap.parse_args()

    if a.self_test:
        print("== A64 块 1 判据负控 ==")
        led = probe_self_test()
        print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
        return 0 if led.bad == 0 else 1

    exe = os.path.abspath(a.qlmc)
    if not os.path.exists(exe):
        print(f"[setup] 找不到 qlmc {exe}")
        return 2
    objdump = a.objdump or shutil.which("aarch64-linux-gnu-objdump")
    if not objdump:
        print("[setup] 需要 aarch64-linux-gnu-objdump（第三方反汇编器是 L1 的前提）")
        return 2
    qemu = a.qemu or shutil.which("qemu-aarch64")

    os.makedirs(a.workdir, exist_ok=True)
    src = os.path.join(a.workdir, "hi.qma")
    elf = os.path.join(a.workdir, "hi.elf")
    with open(src, "w", encoding="utf-8") as f:
        f.write(SRC)
    for p in (elf,):
        if os.path.exists(p):
            os.remove(p)

    print(f"== A64 块 1：print(\"hi\") 真跑 ({a.qlmc}) ==")
    led = Ledger()

    # ---- 产品构建（路径用相对 ROOT：PE 版在 wine 下对绝对路径不可靠）----
    r = run(tool_cmd(exe) + ["build", os.path.relpath(src, ROOT),
                             "--target", "arm64",
                             "-o", os.path.relpath(elf, ROOT)])
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    built = r.returncode == 0 and os.path.exists(elf)
    led.record("0  build --target arm64", built,
               text.splitlines()[-1] if text else f"rc={r.returncode}")
    if not built:
        print(f"PASS={led.ok} FAIL={led.bad}")
        return 1

    # ---- 可执行位（qemu 对 644 **静默** rc=1，见模块 docstring）----
    os.chmod(elf, stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP |
             stat.S_IROTH | stat.S_IXOTH)
    led.record("1  产物 chmod +x", os.access(elf, os.X_OK),
               "缺可执行位时 qemu 会静默 rc=1（误导成发射器错）")

    # ---- L6 容器 ----
    ok, detail = probe_container(elf)
    led.record("2  L6 readelf：AArch64/DYN/0x400078/p_align 0x4000", ok, detail)

    # ---- L1 反汇编 ----
    ins, detail = probe_disasm(objdump, elf)
    led.record("3  L1 objdump 可解码", ins is not None, detail)
    data = open(elf, "rb").read()
    if ins is not None:
        ok, detail = check_lea_target(ins, data, b"hi")
        led.record("4  L1 ADRP+ADD 指向 [len=2]\"hi\"", ok, detail)
        ok, detail = check_bl_to_pstr(ins)
        led.record("5  L1 bl 目标 == print_str 入口", ok, detail)
        ok, detail = check_syscall_nums(ins)
        led.record("5b L6' svc 前的 x8 = A64 号（64/94）", ok, detail)
    else:
        led.skip_("4  L1 ADRP+ADD", "objdump 不可用")
        led.skip_("5  L1 bl", "objdump 不可用")

    # ---- L5 模拟器（无 qemu 也能跑）----
    ok, detail = probe_emu(elf)
    led.record("6  L5 a64_emu 输出 hi\\n（3 个 bias）", ok, detail)

    # ---- L3 qemu ----
    if a.no_qemu or not qemu:
        led.skip_("7  L3 qemu-aarch64 输出", "显式 --no-qemu 或本机没有 qemu")
        led.skip_("8  L6' qemu -strace 号", "同上")
    else:
        ok, detail = probe_qemu(qemu, elf)
        led.record("7  L3 qemu-aarch64 输出 hi\\n", ok, detail)
        ok, detail = probe_qemu_strace(qemu, elf)
        led.record("8  L6' -strace 只见 write(64)/exit_group(94)", ok, detail)

    # ---- EXIT 夹具（块 1 的 7 个 opcode 之一，rc 必须真的传出去）----
    src2 = os.path.join(a.workdir, "bye.qma")
    elf2 = os.path.join(a.workdir, "bye.elf")
    with open(src2, "w", encoding="utf-8") as f:
        f.write(EXIT_SRC)
    if os.path.exists(elf2):
        os.remove(elf2)
    r = run(tool_cmd(exe) + ["build", os.path.relpath(src2, ROOT),
                             "--target", "arm64",
                             "-o", os.path.relpath(elf2, ROOT)])
    if r.returncode != 0 or not os.path.exists(elf2):
        led.record("9  build exit 夹具", False,
                   ((r.stdout or "") + (r.stderr or "")).strip()[:160])
    else:
        os.chmod(elf2, 0o755)
        r2 = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "a64_emu.py"),
                             elf2], capture_output=True, text=True, timeout=300,
                            env=dict(os.environ, QLM_A64_BIAS=hex(EMU_BIASES[1])))
        ok, detail = check_stdout((r2.stdout or "").encode(), EXIT_OUT,
                                  r2.returncode, EXIT_RC)
        led.record("9  EXIT opcode：模拟器 stdout + rc=3", ok, detail)
        if a.no_qemu or not qemu:
            led.skip_("10 EXIT opcode：qemu rc=3", "显式 --no-qemu 或本机没有 qemu")
        else:
            r3 = run([qemu, elf2])
            ok, detail = check_stdout((r3.stdout or "").encode(), EXIT_OUT,
                                      r3.returncode, EXIT_RC)
            led.record("10 EXIT opcode：qemu stdout + rc=3", ok, detail)

    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("  FAIL 项：" + " / ".join(led.fail_names))
    return 0 if led.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
