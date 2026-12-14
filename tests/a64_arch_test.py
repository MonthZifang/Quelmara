#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64 arch 轴 + **按块拆闸**的门禁。

## 这个门禁钉什么

P4 方案（`docs/handoff/P4-A64-EMISSION-PLAN.md` §3.0）要的是**正交的 arch 轴**，
不是 `target=3`：`--target arm64` = 「ELF 容器语义（`target=1`）」+「`arch=2`」，
于是 33 处 `target == 1` 的 ELF 分支全部复用。

**v5.42（A64-1 块 1）起闸门按块拆开**（施工图 §6.10 的棘轮）：A64-0 时
`--target arm64` 无条件 rc=2；现在 H 档（`LEA/PRINT(str)/CONST/RET/LAB/
NOP/EXIT` + `_start`/`print_str`）能产出**可执行**的 AArch64 ELF，集合外的
opcode 在发射期编译期点名拒绝。所以本门禁判的是两条边界：

* **正边界**：H 档源在 `--target arm64` 下必须产出 `e_machine=183` / `ET_DYN`
  / `e_entry=0x400078` 的 ELF —— **不能**是 x86 产物冒充（最坏的失败模式：
  静默产出一个 x86-64 产物冒充 arm64，那样后续所有差分都会"绿"，产品全错）。
* **负边界**：未实现的档（v5.56 块 4 起用 `print(1.5)`：f64 属块 7）必须
  rc=2 + 诊断点名 + **目标文件不存在**。绝不允许"实现了一半就产出 ELF"——
  那样拿到的是一个跑不动的产品，比编译期报错难查十倍。
* **棘轮**：v5.56 块 4 把 S 档（`"a"+"b"` → CALLRT/str_cat）、`print(bool)`、
  栈形参/窄化/动态清零都放行之后，原来拿它们当负边界的判据 3/3c **已经翻绿**。
  按 v5.49 立的规矩（"旧负断言失效时棘轮前移，而不是留着过期的负断言"）：
  负边界前移到 **f64**，3/3c 翻成**正向断言**（必须真的产出 AArch64 ELF）。
* **v5.57（A64 块 7）再次棘轮**：f64（`print(1.5)` / `1.5+2.0`）已在 arm64 上
  落地，3f 从"负边界"翻成**正向断言**；负边界前移到 **SIMD（块 9）**（3g）。
* 容器轴（elf / pe）不能被 arch 轴带坏。
* arch 轴必须真的进了**降级期**语义：`target_arch()` 在 arm64 下是常量 2。

## 判据

| # | 判据 | 为什么是它 |
|---|---|---|
| 1 | `--target arm64`（H 档）：rc=0 + `e_machine=183`/`ET_DYN`/`0x400078` | 放行必须真的产出 A64 容器 |
| 2 | `--target aarch64`（别名）同判据 | 别名不能只对一半生效 |
| 3 | `"a" + "b"`（S 档 CALLRT/str_cat，块 3/4 已放行）：**rc=0 + AArch64 ELF** | 棘轮正向面：放行后不许悄悄退回编译期拒 |
| 3c | `print(true)`（PRINT 的 bool 形态，块 4 已放行）：**rc=0 + AArch64 ELF** | 同上 |
| 3d | `print(1)`（块 2-a 已放行）：**rc=0 + AArch64 ELF** | 放行的能力必须真的产出容器，不许回退成"编译期拒" |
| 3e | `i = i + 2`（块 2 后半已放行：ADD/BINI）：**rc=0 + AArch64 ELF** | 本版棘轮的正向面：F 档放行后不许悄悄退回编译期拒绝 |
| 3f | f64（`1.5 + 2.0` → `print(f64)`，块 7 已放行）：**rc=0 + AArch64 ELF** | 块 7 棘轮正向面：f64 放行后不许退回编译期拒 |
| 3g | SIMD（`xmm_load(0, a)`，块 9 未实现）：rc=2 + 诊断含「尚未实现」+ **无产物** | 新的负边界（块 7 放行后从 f64 前移） |
| 3b | 一条函数都没有的 `-lib` 源也 rc=2 + 无产物 | 不留"没有发射路径"的冒充文件 |
| 4 | `--target elf` 仍产出合法 ELF，`e_machine=62` | 容器轴未被污染 |
| 5 | `--target pe` 仍产出合法 PE，`machine=0x8664` | 默认路径未被污染 |
| 6 | irdump：`target_arch()` 在 arm64 下是常量 2、在 elf 下是常量 1 | arch 轴进了编译期语义 |
| 7 | `--self-test`：伪造假编译器，1/2/3 的判据必须**分得开** | 防"以为在验 X，实际只验了 Y" |

## 用法

    python tests/a64_arch_test.py --qlmc build/qlmc.exe      # PE（Linux 上走 wine）
    python tests/a64_arch_test.py --qlmc build/a640/qlmc_elf # 静态 ELF，直接跑
    python tests/a64_arch_test.py --self-test                # 不需要真编译器

退出码：0 = 全 PASS / 1 = 有 FAIL / 2 = 环境错误（没有可用编译器，**不静默跳过**）。
"""
import argparse
import hashlib
import os
import re
import shutil
import stat
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_arch")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")

_WINE = None


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """把可执行文件变成 argv 前缀：.py → python，ELF → 直接跑，其余 → wine。"""
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    global _WINE
    if _WINE is None:
        _WINE = shutil.which("wine") or ""
    if not _WINE:
        raise SystemExit("FAIL：Linux 上需要 wine 才能执行 qlmc 产出的 PE")
    return [_WINE, path]


def run(cmd, timeout=300):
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


def elf_machine(path):
    """合法 ELF64/LE 返回 e_machine，否则 None。"""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError:
        return None
    if len(head) < 64 or head[:4] != b"\x7fELF":
        return None
    if head[4] != 2 or head[5] != 1:      # ELFCLASS64 / ELFDATA2LSB
        return None
    return struct.unpack_from("<H", head, 0x12)[0]


def pe_machine(path):
    """合法 PE 返回 Machine，否则 None。"""
    try:
        with open(path, "rb") as f:
            head = f.read(0x400)
    except OSError:
        return None
    if len(head) < 0x40 or head[:2] != b"MZ":
        return None
    lfanew = struct.unpack_from("<I", head, 0x3C)[0]
    if lfanew + 6 > len(head) or head[lfanew:lfanew + 4] != b"PE\0\0":
        return None
    return struct.unpack_from("<H", head, lfanew + 4)[0]


# ---------------------------------------------------------------------------
# 判据实现（返回 (ok, detail)；--self-test 走**同一条**代码路径）
# ---------------------------------------------------------------------------
# 正边界：H 档产物必须是 AArch64 / ET_DYN / 这个入口地址。
A64_E_ENTRY = 0x400078
# 负边界：未实现的档，诊断必须同时含这两段（"还没实现" + "哪条目标"）。
# 只比"非零退出"是不够的 —— 一份真实的 x86 产物 + rc=0 也能骗过它。
MSG_MUST = ("尚未实现", "arm64")


def probe_a64_product(exe, src, tag, target="arm64"):
    """判据 1/2：**H 档必须真的产出一个 AArch64 ELF**（不是 x86 冒充）。

    这是 A64-1 块 1 放行后的主边界。检查项刻意选"冒充抓不住"的三个：
    `e_machine=183`（冒充一定是 62）、`e_type=3`（ET_DYN/PIE）、
    `e_entry=0x400078`（容器布局）。
    """
    out = os.path.join(BUILD, "a64prod_" + tag + ".bin")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", target, "-o", out,
                             "-j", "1"])
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0:
        return False, f"rc={r.returncode}：{text[-160:]}"
    if not os.path.exists(out):
        return False, "rc=0 但没有产物"
    try:
        data = open(out, "rb").read()
    except OSError as e:
        return False, f"读不到产物：{e}"
    if len(data) < 0x78 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return False, "不是 ELF64/ELFDATA2LSB"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    e_entry = struct.unpack_from("<Q", data, 0x18)[0]
    if e_machine != 183:
        return False, f"e_machine={e_machine}（期望 183）—— x86 产物冒充 arm64？"
    if e_type != 3:
        return False, f"e_type={e_type}（期望 3 = ET_DYN/PIE）"
    if e_entry != A64_E_ENTRY:
        return False, f"e_entry={e_entry:#x}（期望 {A64_E_ENTRY:#x}）"
    return True, f"AArch64/ET_DYN/e_entry={e_entry:#x}（{len(data)} 字节）"


def probe_tier_gate(exe, src, tag, target="arm64", extra=()):
    """判据 3：**未实现的档**必须 rc=2 + 诊断点名 + **目标文件不存在**。"""
    out = os.path.join(BUILD, "tier_" + tag + ".bin")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", target, "-o", out,
                             "-j", "1"] + list(extra))
    text = (r.stdout or "") + (r.stderr or "")
    missing = [w for w in MSG_MUST if w not in text]
    produced = os.path.exists(out)
    reasons = []
    if r.returncode != 2:
        reasons.append(f"rc={r.returncode}（期望 2）")
    if produced:
        reasons.append(f"产出了 {os.path.getsize(out)} 字节（应无产物）")
    if missing:
        reasons.append("stderr 缺 " + "/".join(missing))
    if reasons:
        return False, "；".join(reasons)
    return True, "rc=2、无产物、诊断点名未实现的档"


def probe_no_product(exe, src, tag, target="arm64", extra=()):
    """退化路径：rc=2 + **没有产物**（诊断内容由 qlmc 自己的校验决定）。

    用"一条函数都没有的源"跑 `--target arm64 -lib`：`_emit_fn` 一次都不会
    被调用，所以拦它的不是发射器 stub。这条钉的是"任何路径都不许留下
    一个冒充 arm64 的文件"。
    """
    out = os.path.join(BUILD, "noprod_" + tag + ".bin")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", target, "-o", out,
                             "-j", "1"] + list(extra))
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 2:
        return False, f"rc={r.returncode}（期望 2）：{text[:120]}"
    if os.path.exists(out):
        return False, f"产出了 {os.path.getsize(out)} 字节（应无产物）"
    return True, f"rc=2、无产物（{text.splitlines()[-1][:80] if text else '无诊断'}）"


def probe_elf_machine(exe, want):
    src = os.path.join(ROOT, "examples", "fib.qma")
    out = os.path.join(BUILD, "ctr_elf.bin")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", "elf", "-o", out, "-j", "1"])
    if r.returncode != 0 or not os.path.exists(out):
        return False, f"rc={r.returncode}：{(r.stdout or r.stderr or '').strip()[:120]}"
    got = elf_machine(out)
    if got != want:
        return False, f"e_machine={got}（期望 {want}）"
    return True, f"ELF64 e_machine={got}"


def probe_pe_machine(exe, want):
    src = os.path.join(ROOT, "examples", "fib.qma")
    out = os.path.join(BUILD, "ctr_pe.exe")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", "pe", "-o", out, "-j", "1"])
    if r.returncode != 0 or not os.path.exists(out):
        return False, f"rc={r.returncode}：{(r.stdout or r.stderr or '').strip()[:120]}"
    got = pe_machine(out)
    if got != want:
        return False, f"machine={got}（期望 {want}）"
    return True, f"PE32+ machine=0x{got:04X}"


_IRD_CONST = re.compile(r"^\d+\s+CONST\s")
_IRD_IMM = re.compile(r"\bimm=(-?\d+)")


def parse_irdump_const_imms(text):
    """从 irdump 清单里取每一条 `CONST` 的 imm（纯函数，自测直接喂伪造文本）。"""
    imms = []
    for line in text.splitlines():
        s = line.strip()
        if _IRD_CONST.match(s):
            m = _IRD_IMM.search(s)
            if m:
                imms.append(int(m.group(1)))
    return imms


def irdump_const_imms(exe, src, target, fn="main"):
    # 注意：`irdump <src> [函数名]` 的**可选函数名占 a[2]** —— 直接写
    # `irdump src --target arm64` 会把 `--target` 当成函数名过滤，报
    # "找不到函数 --target"（原有 CLI 形状，不是本门禁的缺陷）。
    r = run(tool_cmd(exe) + ["irdump", src, fn, "--target", target])
    text = (r.stdout or "") + (r.stderr or "")
    return r.returncode, parse_irdump_const_imms(r.stdout or ""), text


def probe_arch_lowering(exe, probe_src):
    """判据 6：`target_arch()` 在 arm64 下必须是常量 2，在 elf(x86) 下是 1。"""
    rc_a, imms_a, text_a = irdump_const_imms(exe, probe_src, "arm64")
    if rc_a != 0:
        return False, f"irdump --target arm64 rc={rc_a}：{text_a.strip()[:140]}"
    rc_x, imms_x, text_x = irdump_const_imms(exe, probe_src, "elf")
    if rc_x != 0:
        return False, f"irdump --target elf rc={rc_x}：{text_x.strip()[:140]}"
    # 探针 = `print(target_arch())`：IR 里第一条 CONST 就是 target_arch()，
    # 后面还有 `return 0` 的 CONST 0（两侧都一样）。所以判据是：
    # 第一条 arm64 必须是 2、elf 必须是 1，且**其余逐项相同** ——
    # 后者才排得掉"整个 IR 都被 arch 搅了"这种假绿。
    if not imms_a or not imms_x:
        return False, f"没解析到 CONST（arm64={imms_a} elf={imms_x}）"
    if imms_a[0] != 2:
        return False, f"arm64 首条 CONST imm={imms_a[0]}（期望 2）"
    if imms_x[0] != 1:
        return False, f"elf 首条 CONST imm={imms_x[0]}（期望 1）"
    if imms_a[1:] != imms_x[1:]:
        return False, f"除首条外 IR 也不同：{imms_a[1:]} vs {imms_x[1:]}"
    return True, "arm64→CONST 2、elf→CONST 1，其余 IR 相同"


# ---------------------------------------------------------------------------
# 探针源码（生成到 build/，不进 `tests/*.qma` 的夹具登记表）
# ---------------------------------------------------------------------------
PROBE_MAIN = "fn main() {\n    print(target_arch())\n}\n"
# H 档：块 1 唯一能跑通的形态（LEA + PRINT(str) + CONST + RET）。
PROBE_HI = "fn main() {\n    print(\"hi\")\n}\n"
# F 档 opcode：`i = i + 2` 降级出 ADD/BINI。**块 2 后半起已放行** ——
# 它现在是判据 3e 的**正向**探针（必须产出 AArch64 ELF），不再是负边界。
# 用"先赋值再打印"保证这条 ADD 不会被 DCE 掉（`i` 被 print 消费）。
PROBE_FTIER = ("fn main() {\n"
               "    let mut i = 1\n"
               "    i = i + 2\n"
               "    print(i)\n"
               "}\n")
# S 档 opcode：`"a" + "b"` 降级出 `CALLRT`（str_cat）。**块 3/4 起已放行** ——
# 判据 3 从"负边界"翻成"必须真的产出 AArch64 ELF"（棘轮正向面）。
PROBE_STIER = ("fn main() {\n"
               "    let s = \"a\" + \"b\"\n"
               "    print(s)\n"
               "}\n")
# `print(int)`：块 2-a 起**已放行**（`RT_PINT`），判据从"编译期拒"翻成"必须产容器"。
PROBE_PINT = "fn main() {\n    print(1)\n}\n"
# `print(true)`：块 4 起已放行（`RT_PBOOL` 接线），判据 3c 同样翻成正向。
PROBE_PBOOL = "fn main() {\n    print(true)\n}\n"
# f64：**块 7 已放行**（FBIN/F64FMT/... 落地），是判据 3f 的**正向**探针。
# 用 `1.5 + 2.0` 而不是裸字面量：它同时压到 `OP_FBIN` 与 `print(f64)` 的
# `RT_F64FMT` 两条新路径（块 7 的两大件）。
PROBE_F64 = ("fn main() {\n"
             "    let x = 1.5 + 2.0\n"
             "    print(x)\n"
             "}\n")
# SIMD（块 9 未实现）：这是块 7 放行之后的新负边界。
# `xmm_load(0, a)` 降级出 `OP_XMMLD`，落在 `_a64_unsupported` 的通用诊断
# （含「尚未实现 opcode」+「--target arm64」）。
PROBE_SIMD = ("fn main() {\n"
              "    let a = mem_alloc(16)\n"
              "    xmm_load(0, a)\n"
              "    print(1)\n"
              "}\n")
PROBE_LIB = "pub fn a640_lib() -> int {\n    return 1\n}\n"
# 一条函数都没有的库：`_emit_fn` 一次都不会被调用，所以拦它的不是发射器。
# 这条钉的是"任何路径都不许留下一个冒充 arm64 的文件"。
PROBE_NOFN = "pub const A640_X = 1\n"


def make_probes():
    os.makedirs(BUILD, exist_ok=True)
    main_src = os.path.join(BUILD, "arch_probe.qma")
    hi_src = os.path.join(BUILD, "arch_hi.qma")
    ftier_src = os.path.join(BUILD, "arch_ftier.qma")
    stier_src = os.path.join(BUILD, "arch_stier.qma")
    lib_src = os.path.join(BUILD, "arch_lib.qma")
    nofn_src = os.path.join(BUILD, "arch_nofn.qma")
    pint_src = os.path.join(BUILD, "arch_pint.qma")
    pbool_src = os.path.join(BUILD, "arch_pbool.qma")
    f64_src = os.path.join(BUILD, "arch_f64.qma")
    simd_src = os.path.join(BUILD, "arch_simd.qma")
    for path, body in ((main_src, PROBE_MAIN), (hi_src, PROBE_HI),
                       (ftier_src, PROBE_FTIER), (stier_src, PROBE_STIER),
                       (lib_src, PROBE_LIB), (nofn_src, PROBE_NOFN),
                       (pint_src, PROBE_PINT), (pbool_src, PROBE_PBOOL),
                       (f64_src, PROBE_F64), (simd_src, PROBE_SIMD)):
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
    return (main_src, hi_src, ftier_src, stier_src, lib_src, nofn_src,
            pint_src, pbool_src, f64_src, simd_src)


# ---------------------------------------------------------------------------
# 账本 + 主流程
# ---------------------------------------------------------------------------
class Ledger:
    def __init__(self):
        self.ok = 0
        self.bad = 0

    def record(self, name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" —— {detail}" if detail else ""))
        if ok:
            self.ok += 1
        else:
            self.bad += 1
        return ok


def run_checks(exe, name):
    led = Ledger()
    (main_src, hi_src, ftier_src, stier_src, _lib_src, nofn_src, pint_src,
     pbool_src, f64_src, simd_src) = make_probes()
    print(f"== arch 轴门禁：{name} ==")
    led.record("1  --target arm64（H 档）产出 AArch64 ELF",
               *probe_a64_product(exe, hi_src, "main"))
    led.record("2  --target aarch64 别名同判据",
               *probe_a64_product(exe, hi_src, "alias", target="aarch64"))
    # v5.56 棘轮**再次前移**：S 档（CALLRT/str_cat）与 print(bool) 已放行，
    # 它们翻成正向断言；负边界挪到 f64（块 7）。
    led.record("3  S 档 opcode（CALLRT，\"a\"+\"b\"）已放行 → 产出 AArch64 ELF",
               *probe_a64_product(exe, stier_src, "stier"))
    led.record("3c print(bool)（PRINT 的 bool 形态）已放行 → 产出 AArch64 ELF",
               *probe_a64_product(exe, pbool_src, "pbool"))
    # v5.57（块 7）棘轮**再次前移**：f64 已放行 → 3f 翻成正向断言；
    # 负边界前移到 SIMD（块 9）。
    led.record("3f f64（1.5+2.0 → print(f64)，块 7 已放行）产出 AArch64 ELF",
               *probe_a64_product(exe, f64_src, "f64"))
    led.record("3g SIMD（xmm_load，块 9 未实现）编译期点名拒绝、无产物",
               *probe_tier_gate(exe, simd_src, "simd"))
    # 块 2-a 的棘轮：print(int) 已经放行，就必须**真的产出** AArch64 ELF。
    # 这一条防的是"某次改动把它悄悄退回编译期拒绝"（门禁只减不增是退化）。
    led.record("3d print(int)（块 2-a 已放行）产出 AArch64 ELF",
               *probe_a64_product(exe, pint_src, "pint"))
    # v5.50 棘轮**正向面**：F 档（ADD/BINI）放行后同样必须真的产出容器。
    led.record("3e F 档 opcode（i=i+2，ADD/BINI）已放行 → 产出 AArch64 ELF",
               *probe_a64_product(exe, ftier_src, "ftier"))
    led.record("3b 无函数可发射的源也不留冒充文件",
               *probe_no_product(exe, nofn_src, "nofn", extra=("-lib",)))
    led.record("4  --target elf 容器未受影响", *probe_elf_machine(exe, 62))
    led.record("5  --target pe 容器未受影响", *probe_pe_machine(exe, 0x8664))
    led.record("6  target_arch() 降级成 arch 常量",
               *probe_arch_lowering(exe, main_src))
    return led


# ---------------------------------------------------------------------------
# --self-test：伪造假编译器，判据必须分得开
#
# 两组负控：
#   · 正边界（`probe_a64_product`）：**静默产 x86 冒充**必须判红；
#     合格的 AArch64 头必须判绿。
#   · 负边界（`probe_tier_gate`）：报了未实现却留下产物 → 红；
#     rc=2 但诊断不点名 → 红；rc=2 + 诊断 + 无产物 → 绿。
# ---------------------------------------------------------------------------
FAKE = '''\
import sys
args = sys.argv[1:]
out = None
for i, a in enumerate(args):
    if a == "-o" and i + 1 < len(args):
        out = args[i + 1]
mode = {mode!r}
if mode == "silent_x86":
    # 最坏情况：rc=0 + 静默写出一个 x86-64 ELF 冒充 arm64
    if out:
        with open(out, "wb") as f:
            f.write(b"\\x7fELF\\x02\\x01\\x01\\x00" + b"\\x00" * 248)
    sys.exit(0)
if mode == "elf183":
    # 合格的最小 AArch64 容器头：e_type=3 / e_machine=183 / e_entry=0x400078
    import struct
    if out:
        head = bytearray(256)
        head[:6] = b"\\x7fELF\\x02\\x01"
        struct.pack_into("<H", head, 0x10, 3)
        struct.pack_into("<H", head, 0x12, 183)
        struct.pack_into("<Q", head, 0x18, 0x400078)
        with open(out, "wb") as f:
            f.write(head)
    sys.exit(0)
if mode == "msg_and_file":
    if out:
        with open(out, "wb") as f:
            f.write(b"MZ" + b"\\x00" * 62)
    sys.stderr.write("qlmc: --target arm64 的发射层尚未实现（A64-0）\\n")
    sys.exit(2)
if mode == "msg_none":
    sys.exit(2)
if mode == "good":
    sys.stderr.write("qlmc: --target arm64 的发射层尚未实现（A64-0 只落地了 arch 轴骨架）\\n")
    sys.exit(2)
'''


def _fake(mode):
    os.makedirs(BUILD, exist_ok=True)
    path = os.path.join(BUILD, f"fake_{mode}.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(FAKE.format(mode=mode))
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


def _write_elf_head(machine):
    os.makedirs(BUILD, exist_ok=True)
    p = os.path.join(BUILD, f"hdr_{machine}.elf")
    head = bytearray(64)
    head[:4] = b"\x7fELF"
    head[4] = 2
    head[5] = 1
    struct.pack_into("<H", head, 0x12, machine)
    with open(p, "wb") as f:
        f.write(head)
    return elf_machine(p)


def _write_pe_head(machine):
    os.makedirs(BUILD, exist_ok=True)
    p = os.path.join(BUILD, f"hdr_{machine}.exe")
    head = bytearray(0x100)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x80)
    head[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", head, 0x84, machine)
    with open(p, "wb") as f:
        f.write(head)
    return pe_machine(p)


def self_test():
    led = Ledger()
    (main_src, hi_src, ftier_src, stier_src, _lib, _nofn, _pint,
     _pbool, _f64_src, simd_src) = make_probes()
    print("== --self-test：判据必须能抓住伪造的假编译器 ==")
    # 正边界（判据 1/2）：静默产 x86 冒充必须红，合格的 AArch64 头必须绿。
    for mode, want_ok, why in [
        ("silent_x86", False, "rc=0 + 静默产 x86-64 ELF 冒充 arm64"),
        ("elf183",     True,  "rc=0 + 真正的 AArch64/ET_DYN 头"),
    ]:
        ok, detail = probe_a64_product(_fake(mode), hi_src, "st_" + mode)
        led.record(f"判据1 对 {mode}（{why}）→ 期望{'绿' if want_ok else '红'}",
                   ok == want_ok, detail)
    # 负边界（判据 3）：报了未实现却留产物 / 诊断不点名 → 红；干净 → 绿。
    for mode, want_ok, why in [
        ("msg_and_file", False, "报了未实现却仍写出产物"),
        ("msg_none",     False, "rc=2 但没有明确诊断"),
        ("good",         True,  "rc=2 + 诊断齐全 + 无产物"),
    ]:
        ok, detail = probe_tier_gate(_fake(mode), simd_src, "st_" + mode)
        led.record(f"判据3 对 {mode}（{why}）→ 期望{'绿' if want_ok else '红'}",
                   ok == want_ok, detail)
    # 别名判据：假编译器不看 --target，所以 arm64/aarch64 结论应一致；
    # 真正要验的是"这条判据用的是 aarch64 而不是恰好 arm64"。
    ok_a, _ = probe_a64_product(_fake("elf183"), hi_src, "st_alias",
                                target="aarch64")
    led.record("判据2 别名路径可执行", ok_a)
    # 假编译器不区分源：正边界判据必须看**产物**而不是"源是哪一类"。
    ok_b, _ = probe_a64_product(_fake("elf183"), ftier_src, "st_src")
    led.record("判据1 不靠源文件类型判绿（同一假产物换源仍绿）", ok_b)
    # 容器判据不能"永远绿"：喂 x86 头必须认 62、喂 arm64 头必须认 183。
    led.record("判据4 能读出 ELF e_machine（62/183 都认得出）",
               _write_elf_head(62) == 62 and _write_elf_head(183) == 183)
    led.record("判据5 能读出 PE machine（0x8664/0xAA64 都认得出）",
               _write_pe_head(0x8664) == 0x8664 and _write_pe_head(0xAA64) == 0xAA64)
    # 判据6 的解析：伪造两段 irdump 清单，arm64/elf 必须分得开。
    a = ("  0  CONST  dst=0(R1)  a=0  b=0  imm=2\n"
         "  1  PRINT  dst=0(R1)  a=0  b=0  imm=1\n")
    b = ("  0  CONST  dst=0(R1)  a=0  b=0  imm=1\n"
         "  1  PRINT  dst=0(R1)  a=0  b=0  imm=1\n")
    led.record("判据6 能区分 CONST imm=2 与 1",
               parse_irdump_const_imms(a) == [2] and parse_irdump_const_imms(b) == [1])
    return led


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", default=DEFAULT_QLMC,
                    help="已构建的 qlmc（PE 需 wine；ELF 直接跑）")
    ap.add_argument("--self-test", action="store_true",
                    help="用假编译器伪造回归，验证本门禁会红")
    args = ap.parse_args()

    if args.self_test:
        led = self_test()
    else:
        exe = os.path.abspath(args.qlmc)
        if not os.path.isfile(exe):
            print(f"[setup] 编译器不存在：{exe}")
            print("        先构建一份：python tools/stage0/qlm_cli.py build "
                  "bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe")
            print("        （**不允许静默跳过**：被跳过的门禁等于没有）")
            return 2
        with open(exe, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()[:16]
        led = run_checks(exe, f"{os.path.relpath(exe, ROOT)}  sha256:{sha}")

    print(f"PASS={led.ok} FAIL={led.bad}")
    return 0 if led.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
