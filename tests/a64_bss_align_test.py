#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_bss_align_test.py —— task-105：A64 `.bss` 自然对齐（`static_word` + 原子）判据

## 为什么需要这条夹具

A64 ELF 的 `.bss` 布局是 `[0]` 堆游标 / `[8]` 自旋锁 / `[16]` 堆基址 /
`[24]` 堆上限 / `[32..]` `static_word(i)`。`.bss` 起点 = 代码+rdata 的长度，
**没有天然对齐保证**；而 A64 的原子原语（`atomic_add`/`atomic_cas`/
`mem_xchg` 的 `ldaxr/stlxr`，以及 `__alloc` 的锁）**要求自然对齐**。

修复前（v5.61 / task-105 之前），A64 只在"程序用到 `RT_ALLOC`"时才把 `.bss`
补到 8 字节。于是"只用 `static_word(i)` + 原子、完全不做堆分配"的合法程序
会拿到非 8 对齐的 `.bss`（本夹具实测 `p_filesz = 3149`，mod 8 = 5）：

    static_word(120) = bss + 32 + 120*8 = bss + 992，随 bss 一起 mod 8 = 5
    → qemu-aarch64 的 `ldaxr` 直接 **SIGBUS**（rc=135，stdout 为空）

x86-64 容忍非对齐原子，所以同一份源码在 `--target elf` 上一直是对的 ——
这正是缺陷能静默活到今天的原因。

## 判据

| # | 判据 | 期望 |
|---|---|---|
| 1 | `--target elf` 本机执行 | rc=0，stdout 精确等于 `GOLDEN_OUT`（13 行） |
| 2 | `--target arm64` + qemu-aarch64 | rc=0，stdout 与 x86 逐字节相同（缺 qemu → SKIP，不假绿） |
| 3 | A64 容器 | ELF64 / `e_machine=183` / `e_type=3`(PIE) / 单 PT_LOAD / `p_align=0x4000` / `p_filesz == 文件长度` |
| 4 | **`.bss` 8 字节对齐** | `p_filesz % 8 != 0`（夹具锐度：真的走到补 pad 路径）且 `p_memsz % 8 == 0`；补的 pad = `(-p_filesz) & 7` 落在 `filesz..memsz` 之间，`static_word` 槽绝对地址 `% 8 == 0` |
| 5 | **不误伤纯 print 程序** | 同一编译器编 `print("hi")`：A64 产物 `p_memsz - p_filesz` 是 8 的倍数（= bss 大小）且 `p_memsz % 8 == p_filesz % 8`（**没有补 pad**），`LDAXR` 数为 0 |
| 6 | 原子原语确实在产物里 | 夹具 A64 产物至少 3 条 `LDAXR`（aadd + acas + xchg 各一条；不含 `__alloc` 的锁） |
| 7 | **多 residue 变体** | 通过在 `main` 开头插 `print("x"*k)` 生成 8 个变体，至少一个变体 `p_filesz % 8 != 0`；每个非 0 residue 变体都必须 `p_memsz % 8 == 0` 且 qemu 输出与 x86 变体逐字节相同 |
| 8 | 负向自检（`--self-test`） | 把 A64 产物的 `p_memsz` 改回"不补 pad"的旧布局，判据 4 必须**判红**（证明它不是恒真式） |

判据 4 的推导：`p_filesz` 是文件尾（代码+rdata），`.bss` 从
`align_up(p_filesz, 8)` 起（修复后）。程序没有 `mem_free` 时 bss 大小 =
`BSS_SIZE`；`BSS_SIZE` 与 `FREE_HEADS_BYTES` 都是 8 的倍数（布局常量），
所以 `p_memsz = align_up(filesz,8) + bss_sz` 必然 `% 8 == 0`；
反过来说，若 `.bss` 起点没补到 8，`p_memsz % 8 == filesz % 8 != 0`。

## 用法

    python3 tests/a64_bss_align_test.py --qlmc build/qlmc.exe   # PE 走 wine
    python3 tests/a64_bss_align_test.py --qlmc /tmp/q/qlmc.elf  # ELF 直接跑
    python3 tests/a64_bss_align_test.py --no-qemu               # 只到结构层
    python3 tests/a64_bss_align_test.py --self-test             # 判据自检（含伪造红）

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_bss_align")
SRC = os.path.join("tests", "a64_bss_align.qma")

EM_AARCH64 = 183
ELF_BASE = 0x400000
STATICW_BSS_OFF = 32          # `<bootstrap/qlmc/qlmc.qma>` STATICW_BSS_OFF
PROBE_SLOT = 120              # 夹具用的 static_word 槽（编译器私有段 64..127）
MAX_STATIC_SLOT = 127

# 精确 golden：13 行。任何一行错都是原子语义 / 对齐问题。
GOLDEN_OUT = (
    b"100\n"        # atomic_add 返回旧值
    b"105\n"        # [w] += 5
    b"105\n"        # 负增量：返回旧值
    b"100\n"        # [w] += -5
    b"100\n"        # CAS 成功：返回旧值
    b"7\n"          # CAS 成功：写入新值
    b"7\n"          # CAS 失败：返回当前值
    b"7\n"          # CAS 失败：一个字节都不写
    b"0\n"          # mem_xchg 返回交换前的值
    b"42\n"         # mem_xchg 写入新值
    b"42\n"         # 再交换：返回旧值
    b"0\n"          # 再交换：写回 0
    b"1000\n"       # 1000 次原子加
)

PLAIN_SRC = 'fn main() {\n    print("hi")\n}\n'


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """可执行文件 → argv 前缀：.py → python、ELF → 直接跑、其余（PE）→ wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def run(cmd, timeout=300, cwd=None):
    env = dict(os.environ, WINEDEBUG="-all")
    try:
        return subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True,
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = b""
            stderr = b"TIMEOUT"
        return _R()


def phdr_info(data):
    """单 PT_LOAD 的字段（test-105 的产物口径：ELF64 小端、phnum=1）。"""
    if len(data) < 64 + 56 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return None
    (e_type, e_machine) = struct.unpack_from("<HH", data, 0x10)
    e_entry, e_phoff = struct.unpack_from("<QQ", data, 0x18)
    (_ehsize, _phentsize, e_phnum) = struct.unpack_from("<HHH", data, 0x34)
    if e_phnum < 1:
        return None
    (p_type, p_flags, p_off, p_vaddr, p_paddr, p_filesz, p_memsz,
     p_align) = struct.unpack_from("<IIQQQQQQ", data, e_phoff)
    return {"e_type": e_type, "e_machine": e_machine, "e_entry": e_entry,
            "e_phoff": e_phoff, "e_phnum": e_phnum,
            "p_type": p_type, "p_flags": p_flags, "p_off": p_off,
            "p_vaddr": p_vaddr, "p_paddr": p_paddr, "p_filesz": p_filesz,
            "p_memsz": p_memsz, "p_align": p_align}


def count_ldaxr(elf):
    """数 A64 产物里的 `LDAXR Xt, [Xn]`（0xC85FFC00 掩码只认 Rt/Rn）。

    与 `tests/a64_atomic_test.py` 同一手法：A64 产物里夹着永不执行的 x86
    例程死字节，所以只数 4 字节对齐的指令窗口。
    """
    n = 0
    for off in range(0, len(elf) - 4, 4):
        w = struct.unpack_from("<I", elf, off)[0]
        if (w & 0xFFFFFC00) == 0xC85FFC00:
            n += 1
    return n


def check_bss_align8(data, slot=PROBE_SLOT):
    """判据 4：`.bss` 起点 8 对齐 + `static_word(slot)` 槽绝对地址 8 对齐。

    纯函数（不碰文件），`--self-test` 用它验证"伪造旧布局会判红"。
    """
    ph = phdr_info(data)
    if ph is None:
        return False, "不是合法的 ELF64 单 PT_LOAD 产物"
    filesz, memsz = ph["p_filesz"], ph["p_memsz"]
    if ph["p_type"] != 1 or ph["p_off"] != 0:
        return False, f"PT_LOAD 字段不对（type={ph['p_type']} off={ph['p_off']}）"
    if filesz != len(data):
        return False, f"p_filesz={filesz} != 文件长度 {len(data)}（.bss 应只在 memsz 里）"
    if filesz % 8 == 0:
        # 文件尾天然 8 对齐：不需要 pad，判据恒真 —— 夹具失去锐度，单独报。
        return True, f"p_filesz={filesz} 天然 8 对齐（本夹具不覆盖补 pad 路径）"
    pad = (8 - filesz % 8) % 8      # filesz%8 != 0 → pad 必在 1..7
    if memsz % 8 != 0:
        return False, (f".bss 起点非 8 对齐：p_filesz={filesz}(mod8={filesz % 8}) "
                       f"p_memsz={memsz}(mod8={memsz % 8})")
    bss_sz = memsz - filesz - pad
    if bss_sz <= 0 or bss_sz % 8 != 0:
        return False, (f"p_memsz - p_filesz - pad = {bss_sz} 不是正 8 的倍数"
                       f"（filesz={filesz} memsz={memsz} pad={pad}）")
    slot_addr = ELF_BASE + filesz + pad + STATICW_BSS_OFF + slot * 8
    if slot_addr % 8 != 0:
        return False, f"static_word({slot}) 绝对地址 {slot_addr:#x} 非 8 对齐"
    return True, (f"p_filesz={filesz}(mod8={filesz % 8}) + pad={pad} → "
                  f".bss@{ELF_BASE + filesz + pad:#x}（mod8=0），"
                  f"static_word({slot})={slot_addr:#x}")


def check_plain_no_pad(data):
    """判据 5：纯 print 程序的 A64 产物不应被补 pad（产物纪律）。

    `.bss` 大小 = `p_memsz - p_filesz`（无 pad 时）；它必须是 8 的倍数，
    且 `p_memsz % 8 == p_filesz % 8`（没有多补 1..7 字节）。
    """
    ph = phdr_info(data)
    if ph is None:
        return False, "纯 print 对照产物不是 ELF64"
    bss = ph["p_memsz"] - ph["p_filesz"]
    if bss <= 0 or bss % 8 != 0:
        return False, f"bss 大小 {bss} 不是正 8 的倍数（filesz={ph['p_filesz']} memsz={ph['p_memsz']}）"
    if ph["p_memsz"] % 8 != ph["p_filesz"] % 8:
        return False, (f"纯 print 程序被补了 pad：filesz={ph['p_filesz']}"
                       f"(mod8={ph['p_filesz'] % 8}) memsz={ph['p_memsz']}"
                       f"(mod8={ph['p_memsz'] % 8})")
    n = count_ldaxr(data)
    if n != 0:
        return False, f"纯 print 产物里有 {n} 条 LDAXR（不该发射原子/分配例程）"
    return True, f"bss={bss}B 无 pad，LDAXR=0"


# ---------------------------------------------------------------------------
# 门禁
# ---------------------------------------------------------------------------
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


def build(qcmd, src, target, out, timeout=300):
    cmd = qcmd + ["build", os.path.relpath(src, ROOT).replace(os.sep, "/"),
                  "--target", target, "-o", out]
    r = run(cmd, timeout=timeout)
    if r.returncode == 0 and os.path.exists(out):
        try:
            os.chmod(out, 0o755)     # qlmc 产物不带执行位；qlmc 自己不 chmod
        except OSError:
            pass
    return r, cmd


def make_variant(text, k):
    """在 `fn main() {` 之后插一行 `print("<k 个 x>")`，改变代码+rdata 长度。"""
    marker = "fn main() {\n"
    if marker not in text:
        raise SystemExit("[setup] 夹具里找不到 `fn main() {`")
    return text.replace(marker, marker + '    print("%s")\n' % ("x" * k), 1)


def variant_expect(k):
    return ("x" * k).encode() + b"\n" + GOLDEN_OUT


# ---------------------------------------------------------------------------
# 自检：伪造"旧布局"的 A64 产物，判据 4 必须判红
# ---------------------------------------------------------------------------
def self_test():
    print("== 判据自检（纯函数）==")
    ok = bad = 0

    def expect(name, cond):
        nonlocal ok, bad
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}")
        if cond:
            ok += 1
        else:
            bad += 1

    # 造一个最小 ELF64：真实布局 post-fix（filesz=3149, pad=3, bss=1096）
    def fake_elf(filesz, pad, bss=1096):
        data = bytearray(b"\x7fELF" + b"\x02\x01\x01" + b"\x00" * 57)
        data.extend(b"\x00" * 56)                       # phdr
        data.extend(b"\x00" * (filesz - len(data)))     # 代码+rdata（内容无关）
        struct.pack_into("<HH", data, 0x10, 3, EM_AARCH64)   # ET_DYN, AArch64
        struct.pack_into("<Q", data, 0x18, ELF_BASE + 0x78)  # e_entry
        struct.pack_into("<Q", data, 0x20, 64)               # e_phoff
        struct.pack_into("<HHH", data, 0x34, 64, 56, 1)      # ehsize/phentsize/phnum
        struct.pack_into("<IIQQQQQQ", data, 64, 1, 7, 0, ELF_BASE,
                         ELF_BASE, filesz, filesz + pad + bss, 0x4000)
        return bytes(data)

    good = fake_elf(3149, 3)
    expect("修复后布局（filesz=3149 + pad=3）判绿", check_bss_align8(good)[0])
    # 旧布局：不补 pad → bss 起点 = filesz → memsz = filesz + 1096
    old = fake_elf(3149, 0)
    expect("旧布局（不补 pad，memsz=filesz+1096）判红", not check_bss_align8(old)[0])
    # 补错 pad（补 1 而不是 3）
    half = fake_elf(3149, 1)
    expect("补错 pad（只为 1，memsz%8!=0）判红", not check_bss_align8(half)[0])
    # p_filesz 天然对齐时判据不适用但不应报红
    aligned = fake_elf(3152, 0)
    expect("filesz 天然 8 对齐时不误报", check_bss_align8(aligned)[0])

    print(f"\n自检：{ok} 通过 / {bad} 失败")
    return 0 if bad == 0 else 1


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--no-qemu", action="store_true",
                    help="只到编译/结构层（没有 qemu 的环境；执行判据记 SKIP）")
    ap.add_argument("--no-gates", action="store_true", help="只跑判据 1/2/4")
    ap.add_argument("--self-test", action="store_true", help="只跑判据纯函数自检")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_bss_align 产物")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    if not os.path.exists(args.qlmc):
        print(f"[setup] 找不到 qlmc：{args.qlmc}", file=sys.stderr)
        return 2
    src = os.path.join(ROOT, SRC)
    if not os.path.exists(src):
        print(f"[setup] 找不到夹具：{src}", file=sys.stderr)
        return 2
    qemu = None if args.no_qemu else shutil.which(args.qemu)
    if not args.no_qemu and qemu is None:
        print(f"[setup] 找不到 qemu（{args.qemu}）；用 --no-qemu 只跑结构判据",
              file=sys.stderr)
        return 2
    try:
        qcmd = tool_cmd(args.qlmc)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2

    shutil.rmtree(BUILD, ignore_errors=True)
    os.makedirs(BUILD, exist_ok=True)
    led = Ledger()
    text = open(src, "r", encoding="utf-8").read()

    print("== 1. 编译：--target elf / --target arm64 ==")
    x86 = os.path.join(BUILD, "probe_x86.elf")
    a64 = os.path.join(BUILD, "probe_a64.elf")
    r1, c1 = build(qcmd, src, "elf", x86)
    r2, c2 = build(qcmd, src, "arm64", a64)
    led.record("x86-64 ELF 编译成功", r1.returncode == 0 and os.path.exists(x86),
               f"rc={r1.returncode} {r1.stderr.decode('utf-8', 'replace').strip()[:120]}")
    led.record("AArch64 ELF 编译成功", r2.returncode == 0 and os.path.exists(a64),
               f"rc={r2.returncode} {r2.stderr.decode('utf-8', 'replace').strip()[:120]}")
    if led.bad:
        print(f"\n汇总：{led.ok} 通过 / {led.bad} 失败 / {led.skip} 跳过（编译失败，后续不跑）")
        return 1

    print("== 2. x86-64 本机执行（原子语义基准）==")
    rx = run([x86], timeout=120)
    led.record("x86 stdout 精确等于 golden", rx.stdout == GOLDEN_OUT,
               f"rc={rx.returncode} stdout={rx.stdout!r}")
    led.record("x86 rc=0", rx.returncode == 0, f"rc={rx.returncode}")

    print("== 3. AArch64 + qemu 执行（本任务主判据）==")
    data_a64 = open(a64, "rb").read()
    ph = phdr_info(data_a64)
    ok, why = check_bss_align8(data_a64)
    led.record("A64 .bss 起点 8 字节对齐（static_word 槽落在 8 的倍数）", ok, why)
    if qemu:
        ra = run([qemu, a64], timeout=120)
        led.record("qemu stdout 与 x86 逐字节相同", ra.stdout == rx.stdout,
                   f"qemu_rc={ra.returncode} stdout={ra.stdout!r}")
        led.record("qemu rc=0（非 SIGBUS）", ra.returncode == 0,
                   f"rc={ra.returncode} stderr={ra.stderr.decode('utf-8', 'replace').strip()[:160]}")
    else:
        led.skip_("qemu 执行", "--no-qemu")

    if args.no_gates:
        return _summary(led, args.keep)

    print("== 4. A64 容器 ==")
    led.record("e_machine=183 / ET_DYN(PIE) / 单 PT_LOAD",
               ph is not None and ph["e_machine"] == EM_AARCH64
               and ph["e_type"] == 3 and ph["e_phnum"] == 1 and ph["p_type"] == 1,
               (f"e_machine={ph['e_machine']} e_type={ph['e_type']} "
                f"phnum={ph['e_phnum']}") if ph else "非 ELF64")
    led.record("p_align=0x4000 / p_filesz == 文件长度",
               ph is not None and ph["p_align"] == 0x4000
               and ph["p_filesz"] == len(data_a64),
               (f"p_align={ph['p_align']:#x} filesz={ph['p_filesz']} "
                f"size={len(data_a64)}") if ph else "非 ELF64")

    print("== 5. 原子原语确实在产物里（LDAXR 计数）==")
    n_ldaxr = count_ldaxr(data_a64)
    led.record("夹具 A64 产物 >= 3 条 LDAXR（aadd + acas + xchg）",
               n_ldaxr >= 3, f"LDAXR={n_ldaxr}")

    print("== 6. 产物纪律：纯 print 程序不得被补 pad ==")
    plain = os.path.join(BUILD, "plain.qma")
    with open(plain, "w", encoding="utf-8") as f:
        f.write(PLAIN_SRC)
    plain_a64 = os.path.join(BUILD, "plain_a64.elf")
    rp, _ = build(qcmd, plain, "arm64", plain_a64)
    if rp.returncode != 0:
        led.record("纯 print 对照编译成功", False,
                   f"rc={rp.returncode} {rp.stderr.decode('utf-8', 'replace').strip()[:120]}")
    else:
        ok, why = check_plain_no_pad(open(plain_a64, "rb").read())
        led.record("纯 print 程序 A64 产物无 pad、无 LDAXR（窄口径修复）", ok, why)

    print("== 7. 多 residue 变体（防夹具锐度漂移）==")
    n_unaligned = 0
    n_checked = 0
    for k in range(8):
        vtext = make_variant(text, k)
        vsrc = os.path.join(BUILD, f"variant_{k}.qma")
        with open(vsrc, "w", encoding="utf-8") as f:
            f.write(vtext)
        vx = os.path.join(BUILD, f"variant_{k}_x86.elf")
        va = os.path.join(BUILD, f"variant_{k}_a64.elf")
        rvx, _ = build(qcmd, vsrc, "elf", vx)
        rva, _ = build(qcmd, vsrc, "arm64", va)
        if rvx.returncode != 0 or rva.returncode != 0:
            led.record(f"变体 k={k} 两侧编译", False,
                       f"rc_x86={rvx.returncode} rc_a64={rva.returncode}")
            continue
        vph = phdr_info(open(va, "rb").read())
        if vph is None:
            led.record(f"变体 k={k} A64 容器", False, "非 ELF64")
            continue
        if vph["p_filesz"] % 8 == 0:
            continue        # 天然对齐的变体对"补 pad"没有判别力，跳过
        n_unaligned += 1
        ok, why = check_bss_align8(open(va, "rb").read())
        led.record(f"变体 k={k}（filesz={vph['p_filesz']}，mod8={vph['p_filesz'] % 8}）"
                   f" .bss 8 对齐", ok, why)
        n_checked += 1
        if qemu:
            rvx_run = run([vx], timeout=120)
            rva_run = run([qemu, va], timeout=120)
            want = variant_expect(k)
            led.record(f"变体 k={k} x86 stdout 等于期望", rvx_run.stdout == want,
                       f"rc={rvx_run.returncode} stdout={rvx_run.stdout!r}")
            led.record(f"变体 k={k} qemu stdout 与 x86 相同",
                       rva_run.stdout == rvx_run.stdout,
                       f"qemu_rc={rva_run.returncode} stdout={rva_run.stdout!r}")
    if n_unaligned == 0:
        led.skip_("多 residue 变体", "8 个变体的 p_filesz 全是 8 的倍数（夹具需重新调参）")
    else:
        led.record(f"至少一个变体覆盖补 pad 路径（{n_unaligned}/8 个非对齐）", True,
                   f"逐条检查 {n_checked} 个")

    return _summary(led, args.keep)


def _summary(led, keep):
    print()
    print("=" * 72)
    print(f"汇总：{led.ok} 通过 / {led.bad} 失败 / {led.skip} 跳过")
    if led.bad:
        print("失败项：")
        for n in led.fail_names:
            print(f"  - {n}")
    if not keep:
        shutil.rmtree(BUILD, ignore_errors=True)
    return 0 if led.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
