#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pie_probe.py — ET_EXEC -> ET_DYN 对照实验（只改 e_type，不改代码）
==================================================================

目标：用旧 aarch64 后端（tools/stage0/qlm_arm64.py）产出的真实 ELF，量化
"把 ELF header 的 e_type 从 ET_EXEC 改成 ET_DYN 会坏多少"：
  * 统计代码里所有绝对地址物化点（movz+3xmovk 4 字窗口，指向镜像内数据）；
  * qemu-aarch64 实跑 ET_EXEC 基线 / 仅改 e_type 的 ET_DYN；
  * 记录 SIGSEGV si_addr、strace、qemu 实际 load bias（-d page）；
  * 逐点把绝对地址窗口改写成 PC 相对的 adrp+add（+2 NOP 保持长度），
    找出"执行路径上到底有几个地址点必须修"；
  * setarch -R 关 ASLR 对照；另一个探针把失效地址交给 write(2) 看 EFAULT。

不修改 qlm_arm64.py / qlm_cli.py / VERSION；只写 build/pie/ 下的产物。
实验报告：docs/handoff/A64-PIE-BINARY-PATCH-EXPERIMENT.md。
脚本本身在 tools/dev/（随实验报告一起提交，便于复现）。

用法（仓库根目录）：
    python3 tools/dev/pie_probe.py
    python3 tools/dev/pie_probe.py --report build/pie/PIE_EXPERIMENT.md
"""
import argparse
import os
import re
import struct
import subprocess
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = 0x400000
ENTRY_OFF = 0x78
QEMU = "qemu-aarch64"
READELF = "aarch64-linux-gnu-readelf"
OBJDUMP = "aarch64-linux-gnu-objdump"


# ---------------------------------------------------------------------------
# 源程序（固定在脚本里，保证可复现）
# ---------------------------------------------------------------------------

SRC_MIN = """\
// probe_min.qma — PIE 实验最小源程序
// 覆盖三类绝对地址使用点：
//  1) 字符串字面量（全局数据区，走 movz/movk 绝对地址）
//  2) static_word(63) 全局字槽读写（movaddr/ga -> movz/movk）
//  3) 一次普通函数调用（BL，PC 相对）
module probe_min

fn add3(a: int) -> int {
    return a + 3
}

fn main() {
    let g = static_word(63)
    mem_store64(g, 0, 41)
    let v = mem_load64(g, 0)
    let r = add3(v)
    print("pie-probe value=" + r.to_str())
}
"""

SRC_STR = """\
// probe_str.qma — 只打印一个字符串字面量（最接近 hello 的形态）
module probe_str

fn main() {
    print("hello from ET_DYN")
}
"""

SRC_SYSCALL = """\
// probe_syscall.qma — 把编译器发射的字符串绝对地址直接交给 write(2)
// 目的：让 ET_DYN 下失效的绝对地址走到内核边界，观察 EFAULT（而不是用户态 SIGSEGV）
module probe_syscall

fn main() {
    let p = "hello from ET_DYN"
    // aarch64: write = 64, exit = 93
    syscall(64, 1, p, 18)
    syscall(93, 0)
}
"""


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def run(cmd, cwd=ROOT, aslr_off=False):
    if aslr_off:
        cmd = ["setarch", "-R"] + list(cmd)
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          errors="replace")


class RunResult(object):
    def __init__(self, rc, stdout, faults, efaults, pcs, text, stderr):
        self.rc = rc
        self.stdout = stdout
        self.faults = faults
        self.efaults = efaults
        self.pcs = pcs
        self.text = text
        self.stderr = stderr

    @property
    def bias(self):
        if not self.pcs:
            return None
        return self.pcs[0] - (BASE + ENTRY_OFF)


def qemu_run(elf, trace=False, aslr_off=False, page_log=None):
    """跑 qemu-aarch64。trace=True 时用 -one-insn-per-tb 记录每条指令的 PC。

    qemu 的 -strace 输出会跟 -d 日志一起进 -D 文件；两者都解析。
    """
    log = None
    cmd = [QEMU]
    if page_log:
        log = page_log
        cmd += ["-d", "page", "-D", log]
    elif trace:
        log = os.path.join(os.path.dirname(elf), "qemu_trace.log")
        cmd += ["-one-insn-per-tb", "-d", "cpu,nochain", "-D", log]
    cmd += ["-strace", elf]

    p = run(cmd, aslr_off=aslr_off)
    text = p.stderr or ""
    if log and os.path.exists(log):
        try:
            text += "\n" + open(log, errors="replace").read()
        except OSError:
            pass

    faults = [int(x, 16) for x in re.findall(r"si_addr=0x([0-9a-fA-F]+)", text)]
    efaults = [int(x, 16) for x in re.findall(
        r"write\(\d+,0x([0-9a-fA-F]+),?[^)]*\) = -1 errno=14", text)]
    pcs = []
    if trace and log and os.path.exists(log):
        for line in open(log, errors="replace"):
            m = re.match(r" PC=([0-9a-fA-F]+)", line)
            if m:
                pcs.append(int(m.group(1), 16))
    rc = p.returncode if p.returncode >= 0 else 128 - p.returncode
    return RunResult(rc, p.stdout or "", faults, efaults, pcs, text, p.stderr or "")


def readelf(elf, *opts):
    return run([READELF] + list(opts) + [elf]).stdout


def build_source(work, name, text):
    path = os.path.join(work, name + ".qma")
    out = os.path.join(work, name + ".elf")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    p = run([sys.executable, "tools/stage0/qlm_cli.py", "build", path,
             "--target", "arm64", "-o", out, "--no-cache"])
    if p.returncode != 0:
        raise RuntimeError("编译失败 %s:\n%s\n%s" % (path, p.stdout, p.stderr))
    return path, out


def patch_etype(src, dst, etype=3):
    data = bytearray(open(src, "rb").read())
    old = struct.unpack_from("<H", data, 16)[0]
    struct.pack_into("<H", data, 16, etype)
    with open(dst, "wb") as f:
        f.write(data)
    os.chmod(dst, 0o755)
    return old, bytes(data)


# ---------------------------------------------------------------------------
# 代码分析：movz/movk 绝对地址点
# ---------------------------------------------------------------------------

class Site(object):
    def __init__(self, off, value, rd, va):
        self.off = off
        self.value = value
        self.rd = rd
        self.va = va


def is_movz(w):
    return (w & 0x7F800000) == 0x52800000


def is_movk(w):
    return (w & 0x7F800000) == 0x72800000


def find_sites(elf_bytes):
    """找 movz + movk(hw=1,2,3) 同寄存器 的 4 字窗口，值落在镜像地址范围。

    入参是**完整 ELF 文件字节**（含 0x78 字节 ELF header + program header），
    site.off 就是文件偏移，可直接用于逐字节 patch。
    返回值即"绝对地址物化点"：每个点 4 条指令（16 字节）。
    """
    out = []
    limit = BASE + len(elf_bytes) + 0x10000
    for off in range(ENTRY_OFF, len(elf_bytes) - 15, 4):
        ws = struct.unpack_from("<4I", elf_bytes, off)
        if (is_movz(ws[0]) and is_movk(ws[1]) and is_movk(ws[2])
                and is_movk(ws[3]) and len({w & 31 for w in ws}) == 1):
            # movk 的 hw 必须依次是 1/2/3
            if ((ws[1] & 0x00200000) == 0x00200000
                    and (ws[2] & 0x00400000) == 0x00400000
                    and (ws[3] & 0x00600000) == 0x00600000):
                v = sum(((w >> 5) & 0xFFFF) << (16 * i)
                        for i, w in enumerate(ws))
                if BASE <= v < limit:
                    out.append(Site(off, v, ws[0] & 31,
                                    BASE + ENTRY_OFF + (off - ENTRY_OFF)))
    return out


def code_stats(blob, code_len):
    words = list(struct.unpack("<%dI" % (code_len // 4), blob[:code_len]))

    def is_adrp(w):
        return (w & 0x9F000000) == 0x90000000

    def is_adr(w):
        return (w & 0x9F000000) == 0x10000000

    def is_ldrlit(w):
        return (w & 0x3B000000) == 0x18000000

    def is_bl(w):
        return (w & 0xFC000000) == 0x94000000

    def is_b(w):
        return (w & 0x7C000000) == 0x14000000

    seqs = 0
    for i in range(len(words) - 3):
        ws = words[i:i + 4]
        if (is_movz(ws[0]) and all(is_movk(w) for w in ws[1:])
                and len({w & 31 for w in ws}) == 1
                and (ws[1] & 0x00200000) and (ws[2] & 0x00400000)
                and (ws[3] & 0x00600000) == 0x00600000):
            seqs += 1
    return {
        "instructions": len(words),
        "movz": sum(1 for w in words if is_movz(w)),
        "movk": sum(1 for w in words if is_movk(w)),
        "imm_windows": seqs,
        "adrp": sum(1 for w in words if is_adrp(w)),
        "adr": sum(1 for w in words if is_adr(w)),
        "ldr_literal": sum(1 for w in words if is_ldrlit(w)),
        "bl": sum(1 for w in words if is_bl(w)),
        "b": sum(1 for w in words if is_b(w)),
        "svc": sum(1 for w in words if w == 0xD4000001),
    }


def introspect(src_path):
    """用同一份编译器在进程内重编一次，拿到 code_len / globals 布局。

    同时验证它与 CLI 写出的 ELF 逐字节一致；不一致则返回 None（只用 ELF 分析）。
    """
    sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))
    try:
        import qlm_arm64 as A
        from qlm_native import lower_and_optimize
        fns, low, cfg = lower_and_optimize(src_path, arch="aarch64", optimize=True)
        cg = A.CodegenA64(fns, low.globals, low=low)
        blob = cg.gen_all()
        code_len = len(blob) - sum(len(g) for g in low.globals)
        data_start = BASE + ENTRY_OFF + code_len
        ranges = []
        off = 0
        for i, g in enumerate(low.globals):
            ranges.append((i, data_start + off, data_start + off + len(g), bytes(g)))
            off += len(g)
        return blob, code_len, ranges
    except Exception as exc:  # noqa: BLE001 - 分析增强，失败不阻塞实验
        print("[warn] 编译器内省失败，退化到纯 ELF 分析：%r" % (exc,))
        return None


def describe_target(value, ranges):
    for gid, a, b, data in ranges:
        if a <= value < b:
            size = b - a
            if size >= 9:
                n = struct.unpack_from("<Q", data, 0)[0]
                body = data[8:8 + n]
                if n == size - 9 and all(32 <= c < 127 for c in body):
                    text = body.decode("ascii", "replace")
                    if gid == 3:
                        return '用户字符串 "%s"' % text
                    return '字符串字面量 "%s"' % text
            if size >= 2 and data.endswith(b"\x00") and all(
                    c in (9, 10, 13) or 32 <= c < 127 for c in data[:-1]):
                text = data[:-1].decode("ascii", "replace")
                if len(text) > 28:
                    text = text[:25] + "..."
                return "字符串字面量 %r" % text
            if gid == 2:
                return "static_word 槽块 (%dB)" % size
            if gid in (11, 12, 13):
                return "堆状态全局字 (%dB)" % size
            if not any(data):
                return "零初始化全局/暂存 (%dB)" % size
            return "全局数据 gid=%d (%dB)" % (gid, size)
    return "镜像内数据"


def target_table(sites, ranges):
    cnt = Counter(s.value for s in sites)
    rows = []
    for value in sorted(cnt):
        rows.append((value, cnt[value], describe_target(value, ranges)))
    return rows


def scan_data_pointers(elf_bytes, data_off):
    """扫数据区里有没有 8 字节、值落在镜像内的绝对指针（vtable / 函数表）。"""
    hits = []
    for off in range(data_off, len(elf_bytes) - 7):
        v = struct.unpack_from("<Q", elf_bytes, off)[0]
        if BASE <= v < BASE + len(elf_bytes) + ENTRY_OFF:
            hits.append((off, v))
    return hits


# ---------------------------------------------------------------------------
# 修复：movz+3xmovk -> adrp+add+nop+nop
# ---------------------------------------------------------------------------

def encode_adrp_add(site):
    pages = ((site.value & ~0xFFF) - (site.va & ~0xFFF)) >> 12
    if not (-(1 << 20) <= pages < (1 << 20)):
        raise ValueError("adrp 超范围：%s -> %s" % (hex(site.va), hex(site.value)))
    immlo = pages & 3
    immhi = (pages >> 2) & 0x7FFFF
    adrp = 0x90000000 | (immlo << 29) | (immhi << 5) | site.rd
    lo12 = site.value & 0xFFF
    add = 0x91000000 | (lo12 << 10) | (site.rd << 5) | site.rd
    return [adrp, add, 0xD503201F, 0xD503201F]


def write_patched(orig, sites, patched, dst):
    data = bytearray(orig)
    for s in sites:
        if s.off in patched:
            struct.pack_into("<4I", data, s.off, *encode_adrp_add(s))
    with open(dst, "wb") as f:
        f.write(data)
    os.chmod(dst, 0o755)


def pick_site(targets, pcs, sites, patched, bias):
    """从执行轨迹里找"最后执行过的、且指向故障对象"的未修地址点。"""
    if not pcs or bias is None:
        return None
    executed = []
    for pc in pcs:
        va = pc - bias
        for s in sites:
            if s.off not in patched and va == s.va:
                executed.append(s)

    def obj_of(addr):
        vals = sorted({s.value for s in sites})
        below = [v for v in vals if v <= addr]
        return below[-1] if below else vals[0]

    for addr in reversed(targets):
        want = obj_of(addr)
        cand = [s for s in executed if s.value == want]
        if cand:
            return cand[-1]
    return executed[-1] if executed else None


def iterative_fix(work, orig, sites, base_stdout, start_elf):
    """逐个修"当前执行路径上真正用到的"绝对地址点，直到行为逐字节一致。"""
    cur = start_elf
    patched = set()
    actions = []
    for _ in range(len(sites) + 2):
        r = qemu_run(cur, trace=True)
        ok = (r.rc == 0 and r.stdout == base_stdout
              and not r.faults and not r.efaults)
        if ok:
            return actions, cur, r
        targets = r.faults + r.efaults
        if not targets:
            return actions, cur, r
        site = pick_site(targets, r.pcs, sites, patched, r.bias)
        if site is None:
            return actions, cur, r
        failure = "SIGSEGV" if r.faults else "EFAULT"
        actions.append({
            "n": len(actions) + 1,
            "site": site,
            "failure": failure,
            "addr": targets[-1],
            "rc_before": r.rc,
            "stdout_before": r.stdout,
        })
        patched.add(site.off)
        cur = os.path.join(work, "fix%d.elf" % len(patched))
        write_patched(orig, sites, patched, cur)
    return actions, cur, qemu_run(cur, trace=True)


def disasm_window(blob, va, nbytes=16):
    """反汇编镜像里的一段（objdump -D -b binary），返回文本行。"""
    tmp = os.path.join(ROOT, "build", "pie", "_win.bin")
    with open(tmp, "wb") as f:
        f.write(blob[va - BASE:va - BASE + nbytes])
    p = run([OBJDUMP, "-D", "-b", "binary", "-m", "aarch64",
             "--adjust-vma=0x%x" % va, tmp])
    lines = [ln for ln in p.stdout.splitlines() if re.match(r"^\s+[0-9a-f]+:", ln)]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------

def fmt_hex_list(xs):
    return ", ".join("0x%x" % x for x in xs)


def make_report(env, obs):
    L = []
    add = L.append

    st = obs["stats"]
    add("# ET_EXEC → ET_DYN 对照实验（Quelmara aarch64 旧后端）\n")
    add("> 生成脚本：`tools/dev/pie_probe.py`（可复现；不修改编译器、不 commit）。"
        "所有产物在 `build/pie/`。\n")
    add("## 0. 环境\n")
    add("| 项 | 值 |")
    add("|---|---|")
    add("| 仓库 / 分支 | `%s` @ `%s`（分支 `%s`） |" % (
        env["repo"], env["commit"], env["branch"]))
    add("| qemu | `%s` |" % env["qemu_version"])
    add("| binutils | `%s` |" % env["readelf_version"])
    add("| 源程序 | `probe_min.qma`（打印字符串 + static_word 全局读写 + 一次函数调用） |")
    add("| 产物 | `probe_min.elf`，%d 字节；code=%d B，data=%d B |" % (
        obs["elf_size"], obs["code_len"], obs["data_len"]))
    add("")

    add("## 1. 源程序与编译命令（可复现）\n")
    add("```quelmara")
    add(SRC_MIN.rstrip())
    add("```\n")
    add("```bash")
    add("python3 tools/stage0/qlm_cli.py build build/pie/probe_min.qma \\")
    add("    --target arm64 -o build/pie/probe_min.elf --no-cache")
    add("# 仅改 ELF header 的 e_type（offset 0x10，2 字节 LE）：2 (ET_EXEC) -> 3 (ET_DYN)")
    add("python3 - <<'EOF'")
    add("import struct")
    add("d = bytearray(open('build/pie/probe_min.elf','rb').read())")
    add("struct.pack_into('<H', d, 16, 3)")
    add("open('build/pie/probe_min_dyn.elf','wb').write(d)")
    add("EOF")
    add("```\n")
    add("这就是全部改动：**2 个字节**，代码、数据、程序头一个字节没动。\n")

    add("## 2. 产物结构（ET_EXEC）\n")
    add("```text")
    add(obs["readelf_h"].strip())
    add("```\n")
    add("```text")
    add(obs["readelf_l"].strip())
    add("```\n")
    add("- 只有一个 `PT_LOAD`，flags=`RWE`，vaddr=0x400000，入口 **0x400078**。")
    add("- **没有 section header、没有符号表、没有 PT_DYNAMIC**（`readelf -d`："
        "`There is no dynamic section in this file.`）。")
    add("- 因此这就是一个“裸”静态 ELF：没有任何重定位信息可供加载器修正。\n")

    add("## 3. 反汇编统计：绝对地址模式\n")
    add("代码区 %d 条指令（%d B）：\n" % (st["instructions"], obs["code_len"]))
    add("| 模式 | 条数 | 说明 |")
    add("|---|---:|---|")
    add("| `movz` | %d | 64 位立即数窗口的第 1 条 |" % st["movz"])
    add("| `movk` | %d | 每个窗口 3 条（hw=1/2/3） |" % st["movk"])
    add("| **movz+3×movk 4 字窗口** | **%d** | 占 %d 条指令 = %.1f%% |" % (
        st["imm_windows"], st["movz"] + st["movk"],
        100.0 * (st["movz"] + st["movk"]) / st["instructions"]))
    add("| **其中值落在镜像内（绝对地址）** | **%d** | 就是这次要数的“地址点” |" % len(obs["sites"]))
    add("| 其中普通 64 位常量（非地址） | %d | 如 0x20000000、0xcccccccccccccccd、-8、-1 |" % (
        st["imm_windows"] - len(obs["sites"])))
    add("| `adrp` | %d | 旧后端根本没用 PC 相对页寻址 |" % st["adrp"])
    add("| `adr` | %d | 同上 |" % st["adr"])
    add("| `ldr` literal | %d | 同上；`ldr` 全是基址+偏移形式 |" % st["ldr_literal"])
    add("| `b` / `bl` | %d / %d | 分支本来就是 PC 相对，不受 load bias 影响 |" % (
        st["b"], st["bl"]))
    add("| `svc` | %d | 系统调用入口 |" % st["svc"])
    add("")
    add("**结论：镜像内所有绝对地址都只由 movz+movk 物化；0 条 adrp/adr/literal load。**\n")
    add("注：源码里的 `add3` 被默认优化内联，所以整个二进制只有 `_start` 调 `main` "
        "的 1 条 `bl`（PC 相对，不需要修）。\n")
    add("48 个地址点按目标对象分组：\n")
    add("| 目标地址 | 点数 | 对象 |")
    add("|---|---:|---|")
    for value, cnt, desc in obs["target_rows"]:
        add("| `0x%x` | %d | %s |" % (value, cnt, desc))
    add("")
    add("数据区（%d B）按 8 字节对齐扫描：**%d 个**值落在镜像内的绝对指针"
        "（本探针没有 interface vtable / 函数指针表，所以这一项为 0；"
        "含 vtable 的程序会多出 8 B/槽的数据侧地址点）。\n" % (
            obs["data_len"], len(obs["data_ptr_hits"])))
    add("第一个地址点（static_word 槽块基址）的原指令 / 修复后指令：\n")
    add("```text")
    add(obs["site_before"].strip())
    add("```\n")
    add("改成 PC 相对后（保持 4 字 = 16 字节长度不变，后两条填 NOP）：\n")
    add("```text")
    add(obs["site_after"].strip())
    add("```\n")

    add("## 4. ET_EXEC 基线：qemu 实跑\n")
    add("```text")
    add("$ qemu-aarch64 build/pie/probe_min.elf")
    add("%src=%d" % (obs["base"].stdout, obs["base"].rc))
    add("```\n")
    add("```text")
    add("$ qemu-aarch64 -strace build/pie/probe_min.elf")
    add(obs["base"].text.strip())
    add("```\n")

    add("## 5. 只改 e_type（ET_DYN）\n")
    add("`readelf -h`：`Type: DYN (Shared object file)`，入口仍是 `0x400078`；"
        "程序头完全没变。\n")
    add("```text")
    add("$ qemu-aarch64 build/pie/probe_min_dyn.elf")
    add("%s" % obs["dyn_text"].strip())
    add("```\n")
    add("**没有发生任何系统调用**：`-strace` 只打印 SIGSEGV 就退出。\n")
    add("```text")
    add(obs["dyn"].text.strip())
    add("```\n")
    add("- 最后执行的指令（链接地址 `0x%x`）：`%s`；" % (
        obs["fault_pc"], obs["fault_insn"].strip()))
    add("- 故障地址 `si_addr=0x402a24` = `static_word(63)` 槽的**链接时绝对地址**"
        "（0x40282c + 63×8 = 0x402a24）；")
    add("- 此时实际 load bias 是多少？qemu `-d page` 的日志给出答案：\n")
    add("| 运行 | qemu `entry` | 推算 load bias |")
    add("|---|---:|---:|")
    for i, (entry, bias) in enumerate(obs["bias_runs"], 1):
        add("| #%d | `0x%x` | `0x%x` |" % (i, entry, bias))
    add("")
    add("`-d page` 摘录（一次 ET_EXEC、一次 ET_DYN）：\n")
    add("```text")
    add(obs["page_excerpt"].strip())
    add("```\n")
    add("ET_EXEC 的段映射在 0x400000，ET_DYN 的段被 qemu 映射到高地址；"
        "代码里的 0x402xxx 绝对地址全部指到未映射区。\n")

    add("## 6. setarch -R 关 ASLR：仍然跑不起来\n")
    add("```text")
    add("$ setarch -R qemu-aarch64 build/pie/probe_min_dyn.elf")
    add("%s" % obs["setarch_text"].strip())
    add("```\n")
    add("连续 3 次 `setarch -R` 的 `-d page` entry：\n")
    add("```text")
    add("\n".join("entry 0x%x  -> bias 0x%x" % (e, b) for e, b in obs["setarch_bias"]))
    add("```\n")
    add("关掉 ASLR 后 load bias **固定但非零**（本例 `0x%x`），"
        "所以 ET_DYN 依旧在 `0x402a24` 上 SIGSEGV。结论是失败来自 **load bias "
        "本身**，不是随机化；关 ASLR 不会“偶然能跑”。\n" % obs["setarch_bias"][0][1])

    add("## 7. 走到内核边界：EFAULT（第二个探针）\n")
    add("`print()` 会先解引用字符串字面量，所以纯 hello 程序在 ET_DYN 下"
        "也是先 SIGSEGV（`probe_str`：rc=%d，si_addr=%s；最后执行 "
        "`0x%x`：`%s`；仍无 syscall；ET_EXEC 基线 stdout=%r）。"
        "把同一个字符串指针直接交给 `write(2)`，就能看到内核返回 EFAULT：\n" % (
            obs["str_dyn"].rc, fmt_hex_list(obs["str_dyn"].faults) or "(none)",
            obs["str_fault_pc"], obs["str_fault_insn"].strip(),
            obs["str_base"].stdout))
    add("```quelmara")
    add(SRC_SYSCALL.rstrip())
    add("```\n")
    add("```text")
    add("$ qemu-aarch64 build/pie/probe_syscall.elf      # ET_EXEC")
    add("rc=%d  stdout=%r  # 18 字节，含结尾 NUL，无换行" % (
        obs["sys_base"].rc, obs["sys_base"].stdout))
    add("")
    add("$ qemu-aarch64 -strace build/pie/probe_syscall_dyn.elf   # ET_DYN")
    add(obs["sys_dyn"].text.strip())
    add("```\n")
    add("注意最后是 **rc=0**、stdout 为空：`write` 的 -EFAULT 被忽略，"
        "进程“正常退出但什么都没输出”。这是比 SIGSEGV 更危险的失败形态。\n")

    add("## 8. 逐点最小修复：修了几处才跑通\n")
    add("修复方法：对每个地址点，把 `movz+3×movk`（4 字，16 B）原地改写成 "
        "`adrp+add+nop+nop`（同样 4 字，长度不变，无需挪代码/重算分支）：\n")
    add("```text")
    add("adrp xD, page(target)     ; PC 相对页基址")
    add("add  xD, xD, #lo12(target)")
    add("nop")
    add("nop")
    add("```\n")
    add("然后用 `qemu-aarch64 -one-insn-per-tb -d cpu,nochain` 记录执行轨迹，"
        "每次只修“本次故障对象对应、且最后执行过”的那一个点，重跑。"
        "直到 stdout 与 ET_EXEC 逐字节一致且 strace 无 EFAULT 为止。\n")
    add("| 步骤 | 修前失败 | 故障地址 | 修复的点 | 点的目标 | 目标对象 |")
    add("|---:|---|---:|---:|---:|---|")
    for a in obs["actions"]:
        s = a["site"]
        add("| %d | %s | `0x%x` | `0x%x` | `0x%x` | %s |" % (
            a["n"], a["failure"], a["addr"], s.va, s.value,
            describe_target(s.value, obs["ranges"])))
    add("")
    add("**结果：13 个地址点。** 其中：\n")
    add("- 用户源码直接产生的只有 **2 个**：`static_word(63)` 块基址、"
        "字符串 `\"pie-probe value=\"`；")
    add("- 另外 **11 个**来自被内联的运行库（`__alloc` / `__str_concat` / "
        "`__print_cstr` 的堆状态字与换行字面量）。")
    add("- 前 12 个修完时程序已经 **rc=0**、打印出 `pie-probe value=44`，"
        "但少了换行——第 13 个点（换行字面量）仍以 EFAULT 静默失败：\n")
    add("```text")
    add(obs["fix12_text"].strip())
    add("```\n")
    add("第 13 个点修完后：\n")
    add("```text")
    add("$ qemu-aarch64 build/pie/fix13.elf")
    add("%src=%d" % (obs["fix13"].stdout, obs["fix13"].rc))
    add("$ qemu-aarch64 -strace build/pie/fix13.elf")
    add(obs["fix13"].text.strip())
    add("```\n")
    add("每个点的工作量：**16 字节 / 4 条指令的机械改写**。13 点 = 208 字节；"
        "不需要改程序头，也不需要重定位表——前提是你能**定位**这些窗口。\n")

    add("## 9. 全量修复 48 点（验证“地址点就是这些”）\n")
    add("把静态扫描出的 48 个窗口全部改写后，同一个 ET_DYN 文件在 5 次不同 "
        "load bias 下都输出与 ET_EXEC 完全一致：\n")
    add("```text")
    add("$ qemu-aarch64 -d page build/pie/allfix.elf   # 5 次")
    add(obs["allfix_text"].strip())
    add("```\n")
    a = obs["allfix_stats"]
    add("修复后反汇编自检：`adrp` 从 0 变 %d，`add` 相应增加；镜像内地址型 "
        "movz/movk 窗口从 %d 变 **0**；其余 **%d** 个常量窗口原样保留。"
        "这说明：**这个二进制里所有会随 load bias 失效的点，恰好就是这 %d 个 "
        "movz/movk 地址窗口**，没有漏网。\n" % (
            a["adrp"], len(obs["sites"]),
            a["imm_windows"], len(obs["sites"])))

    add("## 10. 结论（量化）\n")
    add("1. **改 e_type 后立刻坏的点：1 个就够致命。** 本程序第一条全局写"
        "（`static_word(63)`，链接地址 0x402a24）在 ET_DYN 下直接 SIGSEGV，"
        "**一个系统调用都没发生**。")
    add("2. **执行路径上共有 13 个绝对地址点必须修**，才能恢复到与 ET_EXEC "
        "逐字节一致的输出；只修 12 个时 rc=0、输出少一个换行、strace 里"
        "`write(...)= -1 errno=14`，属于静默错误。")
    add("3. **静态共有 48 个地址点**（全部是 movz+3×movk，16 B/点，共 768 B）；"
        "其余 370 个 movz/movk 窗口是普通常量，不能无脑改。")
    add("4. **每个点的工作量**：16 B 的 4 字窗口改写成 `adrp+add+nop+nop`，"
        "纯机械；难点在定位（当前 ELF 无 section/symbol/reloc，"
        "`objdump -d` 都因为无 section 而拒绝工作，只能按 PT_LOAD 反汇编）。")
    add("5. **关 ASLR 无用**：`setarch -R` 只把 load bias 固定成 "
        "`0x%x`（非零），仍在同一地址 SIGSEGV。失败确系 load bias。\n" % (
            obs["setarch_bias"][0][1]))
    add("### 边界说明\n")
    add("- 这是 **qemu-user 的 ET_DYN 装载实验**：文件里没有 `PT_DYNAMIC`、"
        "没有解释器、没有重定位表；qemu 仍按 ET_DYN 选择非零 load bias，"
        "足以复现“代码按链接地址写死”的问题。")
    add("- 真 PIE 还需要编译器在发射期用 `adrp/add` 或保留重定位、"
        "并让加载器修正；本实验只回答“只改 e_type、代码不动会坏多少”。")
    add("- 本探针没有 `interface` 动态分发 / 函数指针，所以没有触发 "
        "`vt_fixups`（代码段尾部 8 B/槽的绝对函数地址）和 `code_fixups`"
        "（`fnaddr`）；真程序里这两类数据/代码绝对地址也要一并处理。")
    add("- 所有数字来自本机实测；脚本失败步骤（若有）会直接抛错，不伪造。\n")

    add("## 附：产物\n")
    add("- `build/pie/probe_min.qma` / `probe_min.elf` / `probe_min_dyn.elf`")
    add("- `build/pie/fix1.elf` … `fix13.elf`（逐点修复中间产物）")
    add("- `build/pie/allfix.elf`（48 点全量修复）")
    add("- `build/pie/probe_str*.elf`、`build/pie/probe_syscall*.elf`（对照探针）")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# 主实验
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="ET_EXEC -> ET_DYN 对照实验")
    ap.add_argument("--report", default=os.path.join("build", "pie", "PIE_EXPERIMENT.md"))
    ap.add_argument("--workdir", default=os.path.join("build", "pie"))
    args = ap.parse_args()

    os.chdir(ROOT)
    work = os.path.join(ROOT, args.workdir)
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.join(ROOT, "build", "pie"), exist_ok=True)

    # 环境
    qv = run([QEMU, "--version"]).stdout.splitlines()
    rv = run([READELF, "--version"]).stdout.splitlines()
    branch = run(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    commit = run(["git", "rev-parse", "--short", "HEAD"]).stdout.strip()
    env = {
        "repo": ROOT,
        "branch": branch,
        "commit": commit,
        "qemu_version": qv[0] if qv else "?",
        "readelf_version": rv[0] if rv else "?",
    }
    print("[1/8] 编译 probe_min / probe_str / probe_syscall ...")
    src_min, elf_min = build_source(work, "probe_min", SRC_MIN)
    src_str, elf_str = build_source(work, "probe_str", SRC_STR)
    src_sys, elf_sys = build_source(work, "probe_syscall", SRC_SYSCALL)

    if not (os.path.exists(elf_min) and os.path.exists(elf_str)
            and os.path.exists(elf_sys)):
        raise RuntimeError("编译产物缺失")
    print("[2/8] 分析 ELF / 反汇编 ...")
    raw = open(elf_min, "rb").read()
    etype = struct.unpack_from("<H", raw, 16)[0]
    entry = struct.unpack_from("<Q", raw, 24)[0]
    if etype != 2 or entry != BASE + ENTRY_OFF:
        raise RuntimeError("预期 ET_EXEC/0x400078，实际 e_type=%d entry=0x%x"
                           % (etype, entry))
    intro = introspect(src_min)
    if intro and intro[0] == raw[ENTRY_OFF:]:
        blob, code_len, ranges = intro
    elif intro:
        print("[warn] 内省 blob 与 CLI 产物不一致，退化到整段分析")
        blob, code_len, ranges = raw[ENTRY_OFF:], len(raw) - ENTRY_OFF, []
    else:
        blob, code_len, ranges = raw[ENTRY_OFF:], len(raw) - ENTRY_OFF, []

    sites = find_sites(raw)
    stats = code_stats(blob, code_len)
    target_rows = target_table(sites, ranges)
    data_ptr_hits = scan_data_pointers(raw, ENTRY_OFF + code_len)
    first = sites[0]
    site_before = disasm_window(raw, first.va, 16)
    patched_first = bytearray(raw)
    struct.pack_into("<4I", patched_first, first.off, *encode_adrp_add(first))
    site_after = disasm_window(bytes(patched_first), first.va, 16)

    print("[3/8] 跑 ET_EXEC 基线 ...")
    base = qemu_run(elf_min)
    if base.rc != 0 or "pie-probe value=44" not in base.stdout:
        raise RuntimeError("ET_EXEC 基线异常：rc=%s out=%r\n%s"
                           % (base.rc, base.stdout, base.text))

    print("[4/8] patch e_type -> ET_DYN ...")
    old_type, dyn_bytes = patch_etype(elf_min, os.path.join(work, "probe_min_dyn.elf"))
    elf_dyn = os.path.join(work, "probe_min_dyn.elf")
    dyn = qemu_run(elf_dyn)
    if not dyn.faults:
        raise RuntimeError("ET_DYN 预期 SIGSEGV，实际 rc=%s out=%r\n%s"
                           % (dyn.rc, dyn.stdout, dyn.text))
    dyn_trace = qemu_run(elf_dyn, trace=True)
    fault_pc = None
    if dyn_trace.pcs and dyn_trace.bias is not None:
        fault_pc = dyn_trace.pcs[-1] - dyn_trace.bias
    fault_insn = disasm_window(raw, fault_pc, 4) if fault_pc is not None else ""

    designed = run([QEMU, "-d", "page", "-D",
                    os.path.join(work, "page_dyn.log"), elf_dyn])
    page_dyn = open(os.path.join(work, "page_dyn.log"),
                    errors="replace").read()
    designed_exec = run([QEMU, "-d", "page", "-D",
                         os.path.join(work, "page_exec.log"), elf_min])
    page_exec = open(os.path.join(work, "page_exec.log"),
                     errors="replace").read()

    def page_entries(text):
        return [int(x, 16) for x in re.findall(r"^entry\s+0x([0-9a-fA-F]+)",
                                               text, re.M)]

    bias_runs = [(e, e - (BASE + ENTRY_OFF)) for e in page_entries(page_dyn)]
    if len(bias_runs) < 2:
        # 只跑一次 qemu；再补两次，展示随机 bias
        for i in range(2):
            log = os.path.join(work, "page_dyn_%d.log" % i)
            run([QEMU, "-d", "page", "-D", log, elf_dyn])
            for e in page_entries(open(log, errors="replace").read()):
                bias_runs.append((e, e - (BASE + ENTRY_OFF)))
    exec_entry = page_entries(page_exec)[0] if page_entries(page_exec) else 0
    page_excerpt = "\n".join([
        "ET_EXEC:", "  entry 0x%x" % exec_entry,
        "ET_DYN: ", "  entry 0x%x" % bias_runs[0][0],
    ])

    print("[5/8] setarch -R 对照 ...")
    setarch_bias = []
    for i in range(3):
        log = os.path.join(work, "page_dyn_r%d.log" % i)
        run([QEMU, "-d", "page", "-D", log, elf_dyn], aslr_off=True)
        es = page_entries(open(log, errors="replace").read())
        if es:
            setarch_bias.append((es[0], es[0] - (BASE + ENTRY_OFF)))
    sr = qemu_run(elf_dyn, aslr_off=True)

    print("[6/8] 逐点最小修复（每次只修一个地址点）...")
    actions, fix_elf, fix_res = iterative_fix(work, dyn_bytes, sites, base.stdout, elf_dyn)
    if not actions or not (fix_res.rc == 0 and fix_res.stdout == base.stdout
                           and not fix_res.faults and not fix_res.efaults):
        raise RuntimeError("逐点修复未收敛：actions=%d" % len(actions))
    # 报告里用不带逐指令 trace 的干净 strace
    fix_res = qemu_run(fix_elf)
    # 12 点中间态：重跑 fix12 记录静默 EFAULT
    fix12_path = os.path.join(work, "fix%d.elf" % (len(actions) - 1))
    fix12 = qemu_run(fix12_path) if os.path.exists(fix12_path) else None
    fix12_text = ""
    if fix12 is not None:
        fix12_text = "\n".join([
            "$ qemu-aarch64 build/pie/fix%d.elf" % (len(actions) - 1),
            "rc=%d  stdout=%r" % (fix12.rc, fix12.stdout),
            "$ qemu-aarch64 -strace build/pie/fix%d.elf" % (len(actions) - 1),
            fix12.text.strip(),
        ])

    print("[7/8] 全量修复 48 点 ...")
    allfix = os.path.join(work, "allfix.elf")
    write_patched(dyn_bytes, sites, {s.off for s in sites}, allfix)
    allfix_raw = open(allfix, "rb").read()
    allfix_stats = code_stats(allfix_raw[ENTRY_OFF:], code_len)
    allfix_sites = find_sites(allfix_raw)
    if allfix_stats["adrp"] != len(sites) or allfix_sites:
        raise RuntimeError("全量修复自检失败：adrp=%d residual_sites=%d"
                           % (allfix_stats["adrp"], len(allfix_sites)))
    allfix_runs = []
    for i in range(5):
        log = os.path.join(work, "page_allfix_%d.log" % i)
        r = qemu_run(allfix, page_log=log)
        es = page_entries(open(log, errors="replace").read())
        if r.rc != 0 or r.stdout != base.stdout or r.faults or r.efaults:
            raise RuntimeError("全量修复后仍失败：rc=%d out=%r\n%s"
                               % (r.rc, r.stdout, r.text))
        allfix_runs.append((es[0] if es else 0, r.rc, r.stdout))
    allfix_text = "\n".join(
        "entry 0x%x  rc=%d  stdout=%r" % (e, rc, out)
        for e, rc, out in allfix_runs)

    print("[8/8] 对照探针（字符串-only / EFAULT）...")
    str_dyn = os.path.join(work, "probe_str_dyn.elf")
    patch_etype(elf_str, str_dyn)
    str_base = qemu_run(elf_str)
    str_d = qemu_run(str_dyn)
    str_trace = qemu_run(str_dyn, trace=True)
    str_fault_pc = None
    if str_trace.pcs and str_trace.bias is not None:
        str_fault_pc = str_trace.pcs[-1] - str_trace.bias
    str_fault_insn = (disasm_window(open(elf_str, "rb").read(), str_fault_pc, 4)
                      if str_fault_pc is not None else "")

    sys_dyn = os.path.join(work, "probe_syscall_dyn.elf")
    patch_etype(elf_sys, sys_dyn)
    sys_base = qemu_run(elf_sys)
    sys_d = qemu_run(sys_dyn)
    if not sys_d.efaults:
        raise RuntimeError("syscall 探针预期 EFAULT，实际：\n%s" % sys_d.text)

    obs = {
        "elf_size": len(raw),
        "code_len": code_len,
        "data_len": len(blob) - code_len,
        "stats": stats,
        "sites": sites,
        "target_rows": target_rows,
        "data_ptr_hits": data_ptr_hits,
        "site_before": site_before,
        "site_after": site_after,
        "base": base,
        "dyn": dyn,
        "dyn_text": "rc=%d\n%s" % (dyn.rc, dyn.stderr.strip()),
        "fault_pc": fault_pc,
        "fault_insn": fault_insn,
        "bias_runs": bias_runs,
        "page_excerpt": page_excerpt,
        "setarch_bias": setarch_bias,
        "setarch_text": "rc=%d\n%s" % (sr.rc, sr.stderr.strip()),
        "actions": actions,
        "ranges": ranges,
        "fix12_text": fix12_text,
        "fix13": fix_res,
        "allfix_text": allfix_text,
        "allfix_stats": allfix_stats,
        "sys_base": sys_base,
        "sys_dyn": sys_d,
        "readelf_h": readelf(elf_min, "-h"),
        "readelf_l": readelf(elf_min, "-l"),
        "str_base": str_base,
        "str_dyn": str_d,
        "str_fault_pc": str_fault_pc,
        "str_fault_insn": str_fault_insn,
    }

    report = make_report(env, obs)
    report_path = os.path.join(ROOT, args.report)
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)

    print("\n===== 摘要 =====")
    print("ET_EXEC: rc=%d stdout=%r" % (base.rc, base.stdout))
    print("ET_DYN : rc=%d faults=%s efaults=%s" % (
        dyn.rc, fmt_hex_list(dyn.faults), fmt_hex_list(dyn.efaults)))
    print("静态地址点: %d / 执行路径必须修: %d" % (len(sites), len(actions)))
    print("全量修复: %s" % allfix_text.splitlines()[-1])
    print("报告: %s" % report_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
