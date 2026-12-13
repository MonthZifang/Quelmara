#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64-C：**AArch64 ELF 容器**的门禁（只验容器，不验发射）。

## 这个门禁钉什么

A64-1 只落地了编码器，`_emit_fn_a64` 仍是 rc=2 的 stub。所以 `--target arm64`
的产品路径必须继续 **rc=2 + 无产物**；但容器写入器 `build_elf` 已经能按 arch
写 AArch64 头。两者不矛盾：

* **有函数的源**：拦在 `_emit_fn_a64`（第一道闸）。
* **没有函数可发射的源**（`-lib` 纯常量模块）：现有的 `len(fns) < 1`
  校验先拒；容器层另有一道兜底闸，保证将来新增"不经过 `_emit_fn` 的
  发射路径"也不会漏出文件。
* **容器本身**：由 `qlmc a64-elf-selftest` 直接调 `build_elf` 生成
  「只有 ELF header + phdr、没有代码」的空容器 —— 这是本门禁的主体。

## 判据

| # | 判据 | 为什么是它 |
|---|---|---|
| 1 | selftest 产物恰好 `64 + 56 = 120` 字节 | "空容器"必须是 ehdr+phdr，不能夹带代码 |
| 2 | `e_machine = 183`（AArch64）、`e_type = 3`（ET_DYN） | Android 5.0+ 强制 PIE |
| 3 | `p_align = 0x4000`（16 KB 页） | Android 15+ 的 16 KB 页要求 |
| 4 | `readelf -h` 认成 `Machine: AArch64` / `Type: DYN` | 用第三方解析器，不信自写解析 |
| 5 | `--target arm64 -lib`（无函数源）仍 rc=2 + 无产物 | 不许因为容器实现而漏出一个空容器 |
| 6 | `--target elf` 仍是 `e_type=2 / e_machine=62 / p_align=0x1000` | x86-64 容器一个字段都不许动 |

判据 6 只验头字段；x86 产物**逐字节**不变由 `tools/dev/product_ab.py`
（旧/新编译器对同一批夹具的 A/B）负责，两者是不同层。

## 用法

    python tests/a64_elf_container_test.py --qlmc build/qlmc.exe   # PE 走 wine
    python tests/a64_elf_container_test.py --qlmc build/a64c/qlmc_new  # ELF 直接跑

退出码：0 = 全 PASS / 1 = 有 FAIL / 2 = 环境错误（缺编译器或 readelf，
**不静默跳过**）。
"""
import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_elf")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")

# A64 容器的链接期口径（与 bootstrap/qlmc/qlmc.qma 的常量一致）。
ELF_BASE = 0x400000
ELF_EHDR = 64
ELF_PHDR = 56
ENTRY = ELF_BASE + ELF_EHDR + ELF_PHDR      # 0x400078
EM_AARCH64 = 183
EM_X86_64 = 62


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


def parse_elf_head(path):
    """返回 (ehdr dict, phdr list)；结构不合法抛 ValueError。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < ELF_EHDR or data[:4] != b"\x7fELF":
        raise ValueError("不是 ELF")
    if data[4] != 2 or data[5] != 1:
        raise ValueError("不是 ELFCLASS64 / ELFDATA2LSB")
    (e_type, e_machine, e_version) = struct.unpack_from("<HHI", data, 0x10)
    (e_entry, e_phoff, e_shoff) = struct.unpack_from("<QQQ", data, 0x18)
    (e_flags,) = struct.unpack_from("<I", data, 0x30)
    (e_ehsize, e_phentsize, e_phnum,
     e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from("<HHHHHH", data, 0x34)
    eh = dict(e_type=e_type, e_machine=e_machine, e_version=e_version,
              e_entry=e_entry, e_phoff=e_phoff, e_shoff=e_shoff,
              e_flags=e_flags, e_ehsize=e_ehsize, e_phentsize=e_phentsize,
              e_phnum=e_phnum, e_shentsize=e_shentsize, e_shnum=e_shnum,
              e_shstrndx=e_shstrndx)
    phs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + ELF_PHDR > len(data):
            raise ValueError(f"程序头 {i} 越界")
        (p_type, p_flags, p_offset, p_vaddr, p_paddr,
         p_filesz, p_memsz, p_align) = struct.unpack_from("<IIQQQQQQ", data, off)
        phs.append(dict(p_type=p_type, p_flags=p_flags, p_offset=p_offset,
                        p_vaddr=p_vaddr, p_paddr=p_paddr, p_filesz=p_filesz,
                        p_memsz=p_memsz, p_align=p_align))
    return eh, phs, len(data)


def readelf_h(path):
    """跑 `readelf -h` 并返回输出；本机没有 readelf 是**环境错误**，不跳过。"""
    exe = shutil.which("readelf")
    if not exe:
        raise SystemExit("FAIL：本机没有 readelf，无法验证容器头（不允许静默跳过）")
    r = subprocess.run([exe, "-h", path], capture_output=True, text=True,
                       env=dict(os.environ, LC_ALL="C"))
    if r.returncode != 0:
        raise RuntimeError(f"readelf rc={r.returncode}：{r.stderr.strip()[:200]}")
    return r.stdout


def header_line(text, key):
    """取 readelf 输出里 `  Key:   value` 的 value（key 含冒号前的空格）。"""
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(key):
            return s[len(key):].strip()
    return None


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


PROBE_NOFN = "pub const A64C_X = 1\n"


def probe_no_product(exe):
    """判据 5：无函数源的 arm64 构建仍 rc=2 + 无产物（不许漏出空容器）。"""
    os.makedirs(BUILD, exist_ok=True)
    src = os.path.join(BUILD, "nofn.qma")
    with open(src, "w", encoding="utf-8") as f:
        f.write(PROBE_NOFN)
    out = os.path.join(BUILD, "nofn_arm64.bin")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", "arm64", "-lib",
                             "-o", out, "-j", "1"])
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 2:
        return False, f"rc={r.returncode}（期望 2）：{text.splitlines()[-1] if text else ''}"
    if os.path.exists(out):
        return False, f"产出了 {os.path.getsize(out)} 字节（应无产物）"
    return True, "rc=2、无产物"


def probe_x86_container(exe):
    """判据 6：x86-64 ELF 头字段没被 A64 分叉带偏。"""
    src = os.path.join(ROOT, "examples", "fib.qma")
    out = os.path.join(BUILD, "fib_x86.elf")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", src, "--target", "elf", "-o", out, "-j", "1"])
    if r.returncode != 0 or not os.path.exists(out):
        return False, f"rc={r.returncode}：{((r.stdout or '') + (r.stderr or '')).strip()[:120]}"
    eh, phs, _size = parse_elf_head(out)
    want = dict(e_type=2, e_machine=EM_X86_64, e_entry=ENTRY, e_phoff=ELF_EHDR)
    bad = [f"{k}={eh[k]}(期望 {v})" for k, v in want.items() if eh[k] != v]
    if not phs or phs[0]["p_align"] != 0x1000:
        bad.append(f"p_align={phs[0]['p_align'] if phs else None}(期望 0x1000)")
    if bad:
        return False, "；".join(bad)
    return True, "ET_EXEC / e_machine=62 / p_align=0x1000"


def run_checks(exe, name):
    led = Ledger()
    os.makedirs(BUILD, exist_ok=True)
    out = os.path.join(BUILD, "empty_a64.elf")
    if os.path.exists(out):
        os.remove(out)
    print(f"== AArch64 ELF 容器门禁：{name} ==")

    r = run(tool_cmd(exe) + ["a64-elf-selftest", "-o", out])
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    produced = r.returncode == 0 and os.path.exists(out)
    led.record("0  容器自检命令能产出文件", produced,
               text.splitlines()[-1] if text else f"rc={r.returncode}")
    if not produced:
        return led

    try:
        eh, phs, size = parse_elf_head(out)
    except (OSError, ValueError) as e:
        led.record("1  产物是合法 ELF64", False, str(e))
        return led

    # 1) 只有 ehdr + phdr，没有代码/数据
    led.record("1  只有 ehdr+phdr（120 字节）",
               size == ELF_EHDR + ELF_PHDR
               and eh["e_phnum"] == 1 and eh["e_shnum"] == 0
               and phs[0]["p_filesz"] == ELF_EHDR + ELF_PHDR,
               f"{size} 字节, phnum={eh['e_phnum']}, filesz={phs[0]['p_filesz']}")

    # 2) e_machine / e_type
    led.record("2  e_machine=183 (AArch64) + e_type=3 (DYN)",
               eh["e_machine"] == EM_AARCH64 and eh["e_type"] == 3,
               f"e_machine={eh['e_machine']}, e_type={eh['e_type']}")

    # 3) p_align / 单 PT_LOAD / 基址与入口
    p = phs[0]
    led.record("3  p_align=0x4000 + 单 PT_LOAD + 入口 0x400078",
               p["p_align"] == 0x4000 and p["p_type"] == 1 and p["p_offset"] == 0
               and p["p_vaddr"] == ELF_BASE and eh["e_entry"] == ENTRY,
               f"p_align=0x{p['p_align']:x}, vaddr=0x{p['p_vaddr']:x}, "
               f"entry=0x{eh['e_entry']:x}")

    # 4) readelf -h（第三方解析器）
    try:
        rh = readelf_h(out)
    except (RuntimeError, SystemExit) as e:
        led.record("4  readelf -h 认成 AArch64 / DYN", False, str(e))
        rh = ""
    if rh:
        machine = header_line(rh, "Machine:")
        etype = header_line(rh, "Type:")
        led.record("4  readelf -h 认成 AArch64 / DYN",
                   machine is not None and "AArch64" in machine
                   and etype is not None and etype.startswith("DYN"),
                   f"Type: {etype}; Machine: {machine}")

    # 5) 无函数源也不许漏出容器
    led.record("5  --target arm64 -lib 无函数源仍 rc=2 + 无产物",
               *probe_no_product(exe))

    # 6) x86-64 头字段不动
    led.record("6  --target elf 仍 ET_EXEC / 62 / p_align=0x1000",
               *probe_x86_container(exe))
    return led


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", default=DEFAULT_QLMC,
                    help="已构建的 qlmc（PE 需 wine；ELF 直接跑）")
    args = ap.parse_args()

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
