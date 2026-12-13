#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64-0：**arch 轴**的门禁 —— `--target arm64` 必须明确报未实现。

## 这个门禁钉什么

P4 方案（`docs/handoff/P4-A64-EMISSION-PLAN.md` §3.0）要的是**正交的 arch 轴**，
不是 `target=3`：`--target arm64` = 「ELF 容器语义（`target=1`）」+「`arch=2`」，
于是 33 处 `target == 1` 的 ELF 分支全部复用。

A64-0 **只搭骨架，没有 A64 发射层**。所以这里判的是**边界**，不是产物：

* **最坏的失败模式不是"编不过"，而是静默产出一个 x86-64 产物冒充 arm64。**
  那样后续所有差分都会"绿"（两侧都是同一份 x86 码），而产品全是错码
  —— 与「CI 绿 ≠ 产物对」「`a64_emu` 固定基址假绿」同一类事故。
* 容器轴（elf / pe）不能被 arch 轴带坏。
* arch 轴必须真的进了**降级期**语义：`target_arch()` 在 arm64 下是常量 2，
  在 x86 下仍是 1。`irdump` 直接看 IR，不经发射层，所以它在 A64-0
  就已经可观测 —— 这条同时证明"`--target arm64` 不是被 CLI 早早拒掉，
  而是真的建了轴"。

## 判据

| # | 判据 | 为什么是它 |
|---|---|---|
| 1 | `--target arm64`：rc=2 + stderr 含「尚未实现」+ **目标文件不存在** | 明确拒绝，绝不半成品 |
| 2 | `--target aarch64`（别名）同判据 | 别名不能只对一半生效 |
| 3 | `-lib`（无 `main`）也 rc=2 | 拒绝点在**发射器**，不是入口桩 |
| 4 | `--target elf` 仍产出合法 ELF，`e_machine=62` | 容器轴未被污染 |
| 5 | `--target pe` 仍产出合法 PE，`machine=0x8664` | 默认路径未被污染 |
| 6 | irdump：`target_arch()` 在 arm64 下是常量 2、在 elf 下是常量 1 | arch 轴进了编译期语义 |
| 7 | `--self-test`：伪造 4 个假编译器，1/2/3 必须**判红**（好的必须判绿） | 防"以为在验 X，实际只验了 Y" |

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
# 诊断必须同时含这三段：说清"哪条目标""还没实现""是 A64-0 的边界"。
# 只比"非零退出"是不够的 —— 一份真实的 x86 产物 + rc=0 也能骗过它。
MSG_MUST = ("尚未实现", "arm64", "A64-0")


def probe_not_implemented(exe, src, tag, target="arm64", extra=()):
    """判据 1/2/3：rc=2 + 明确"尚未实现" + **目标文件不存在**。"""
    out = os.path.join(BUILD, "arm64_" + tag + ".bin")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", target, "-o", out,
                             "-j", "1"] + list(extra))
    text = (r.stdout or "") + (r.stderr or "")
    missing = [w for w in MSG_MUST if w not in text]
    produced = os.path.exists(out)
    reasons = []
    if r.returncode != 2:
        reasons.append(f"rc={r.returncode}")
    if produced:
        reasons.append(f"产出了 {os.path.getsize(out)} 字节（应无产物）")
    if missing:
        reasons.append("stderr 缺 " + "/".join(missing))
    if reasons:
        return False, "；".join(reasons)
    return True, "rc=2、无产物、诊断齐全"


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
PROBE_LIB = "pub fn a640_lib() -> int {\n    return 1\n}\n"
# 一条函数都没有的库：**`_emit_fn` 一次都不会被调用**，于是发射器 stub
# 拦不住它。这条专门验第二道闸（容器层的 e_machine 拒绝）——
# 少了这道闸，`--target arm64 -lib` 会写出一个 x86 容器冒充 arm64。
PROBE_NOFN = "pub const A640_X = 1\n"


def make_probes():
    os.makedirs(BUILD, exist_ok=True)
    main_src = os.path.join(BUILD, "arch_probe.qma")
    lib_src = os.path.join(BUILD, "arch_lib.qma")
    nofn_src = os.path.join(BUILD, "arch_nofn.qma")
    with open(main_src, "w", encoding="utf-8") as f:
        f.write(PROBE_MAIN)
    with open(lib_src, "w", encoding="utf-8") as f:
        f.write(PROBE_LIB)
    with open(nofn_src, "w", encoding="utf-8") as f:
        f.write(PROBE_NOFN)
    return main_src, lib_src, nofn_src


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
    main_src, lib_src, nofn_src = make_probes()
    print(f"== arch 轴门禁：{name} ==")
    led.record("1  --target arm64 明确报未实现",
               *probe_not_implemented(exe, main_src, "main"))
    led.record("2  --target aarch64 别名同判据",
               *probe_not_implemented(exe, main_src, "alias", target="aarch64"))
    led.record("3  -lib（无 main）也拒绝在发射器",
               *probe_not_implemented(exe, lib_src, "lib", extra=("-lib",)))
    led.record("3b 无函数可发射的源也不留冒充文件",
               *probe_no_product(exe, nofn_src, "nofn", extra=("-lib",)))
    led.record("4  --target elf 容器未受影响", *probe_elf_machine(exe, 62))
    led.record("5  --target pe 容器未受影响", *probe_pe_machine(exe, 0x8664))
    led.record("6  target_arch() 降级成 arch 常量",
               *probe_arch_lowering(exe, main_src))
    return led


# ---------------------------------------------------------------------------
# --self-test：伪造四种假编译器，判据必须分得开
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
            f.write(b"\\x7fELF\\x02\\x01\\x01\\x00" + b"\\x00" * 56)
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
    main_src, _lib, _nofn = make_probes()
    print("== --self-test：判据必须能抓住伪造的假编译器 ==")
    cases = [
        ("silent_x86",  False, "静默产 x86 产物 + rc=0"),
        ("msg_and_file", False, "报了未实现却仍写出产物"),
        ("msg_none",    False, "rc=2 但没有明确诊断"),
        ("good",        True,  "rc=2 + 诊断齐全 + 无产物"),
    ]
    for mode, want_ok, why in cases:
        ok, detail = probe_not_implemented(_fake(mode), main_src, "st_" + mode)
        led.record(f"判据1 对 {mode}（{why}）→ 期望{'绿' if want_ok else '红'}",
                   ok == want_ok, detail)
    # 别名判据：假编译器不看 --target，所以 arm64/aarch64 结论应一致；
    # 真正要验的是"这条判据用的是 aarch64 而不是恰好 arm64"。
    ok_a, _ = probe_not_implemented(_fake("good"), main_src, "st_alias",
                                    target="aarch64")
    led.record("判据2 别名路径可执行", ok_a)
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
