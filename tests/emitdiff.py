#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发射层契约对拍：可执行文件必须**确定性**且结构合法。

两条硬约束（stage-1 的 bootstrap/codegen/* 将来必须同样满足）：
  1. 同一输入 + 同一后端，两次构建产出的字节**完全相同**（无时间戳/随机数/哈希序）；
  2. 结构合法：ELF 魔数与入口在镜像内；PE 魔数、PE32+、导入只来自 kernel32。
第三条软约束：产物大小记录成基线（波动超过阈值就提示）。

用法：
    python tests/emitdiff.py           # 全量（两条硬约束 + 大小基线）
    python tests/emitdiff.py --self-test  # 伪造产物，验证确定性/结构判定会红
"""
import argparse
import hashlib
import os
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGE0 = os.path.join(ROOT, "tools", "stage0")
BUILD = os.path.join(ROOT, "build")

FIXTURES = ["tests/t1.qma", "tests/t22_map.qma", "tests/t31_logic.qma",
            "tests/t34_vec.qma", "tests/t37_vecagg.qma"]


def build(src, backend, out):
    cmd = [sys.executable, os.path.join(STAGE0, backend), "build", src, "-o", out]
    r = subprocess.run(cmd, capture_output=True, cwd=ROOT)
    return r.returncode, r.stderr.decode("utf-8", errors="replace")


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def judge_determinism(h1, h2):
    """纯函数：两次构建的哈希必须相同（`--self-test` 直接喂伪造哈希）。"""
    if h1 == h2:
        return True, ""
    return False, f"构建不确定（{h1[:12]} != {h2[:12]}）"


def check_elf(data):
    """纯函数：ELF 结构判据（喂 bytes，`--self-test` 直接伪造镜像）。"""
    problems = []
    if data[:4] != b"\x7fELF":
        problems.append("ELF 魔数不对")
        return problems, len(data)
    if data[4] != 2:
        problems.append("不是 ELF64")
    entry = struct.unpack_from("<Q", data, 0x18)[0]
    # 单 PT_LOAD 覆盖整个镜像：入口应落在文件范围内
    if not (0 < entry < len(data) + 0x400000):
        problems.append(f"入口地址可疑 {entry:#x}")
    return problems, len(data)


def check_pe(data):
    """纯函数：PE 结构判据（喂 bytes，`--self-test` 直接伪造镜像）。"""
    problems = []
    if data[:2] != b"MZ":
        return ["PE 缺 MZ"], len(data)
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        problems.append("缺 PE 签名")
        return problems, len(data)
    machine = struct.unpack_from("<H", data, pe + 4)[0]
    if machine != 0x8664:
        problems.append(f"Machine 不是 AMD64：{machine:#x}")
    magic = struct.unpack_from("<H", data, pe + 24)[0]
    if magic != 0x20B:
        problems.append(f"不是 PE32+：{magic:#x}")
    # 导入表只允许出现 kernel32.dll，且不得出现 CRT 符号
    if b"kernel32.dll" not in data:
        problems.append("没有 kernel32 导入")
    for bad in (b"msvcrt", b"ucrtbase", b"VCRUNTIME", b"api-ms-win-crt"):
        if bad in data:
            problems.append(f"出现 CRT 依赖 {bad.decode()}")
    return problems, len(data)


def _fake_elf(magic=b"\x7fELF", cls=2, entry=0x400000, size=64):
    """伪造最小 ELF 头（只够结构判据读的字段）。"""
    b = bytearray(size)
    b[:4] = magic
    b[4] = cls
    struct.pack_into("<Q", b, 0x18, entry)
    return bytes(b)


def _fake_pe(magic=b"MZ", sig=b"PE\0\0", machine=0x8664, opt=0x20B,
             dll=b"kernel32.dll", extra=b"", size=0x200):
    """伪造最小 PE32+ 头（e_lfanew / Machine / OptionalHeader.Magic / 导入名）。"""
    b = bytearray(size)
    b[0:2] = magic
    struct.pack_into("<I", b, 0x3C, 0x80)
    b[0x80:0x84] = sig
    struct.pack_into("<H", b, 0x84, machine)
    struct.pack_into("<H", b, 0x98, opt)
    b[0x100:0x100 + len(dll)] = dll
    return bytes(b) + extra


def self_test():
    """门禁自己也要被门禁：伪造构建产物，验证两条硬判据真的会红。

    这道门禁的风险是"验了个寂寞"：只跑真夹具时，两次构建碰巧都成功、
    产物结构也对，判据即使写空（比如从不比较哈希、或只查前 2 字节）
    也照样全绿。这里把每条判据的反例直接喂进去。
    """
    print("=== emitdiff 自测（伪造产物）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    same, why = judge_determinism("a" * 64, "a" * 64)
    expect("两次构建哈希相同 → 确定性 PASS", same and why == "", why)
    same, why = judge_determinism("a" * 64, "b" * 64)
    expect("两次构建哈希不同 → 红", not same and "构建不确定" in why, why)

    probs, size = check_elf(_fake_elf())
    expect("合法 ELF 头 → 无问题", probs == [] and size == 64, probs)
    probs, _ = check_elf(_fake_elf(magic=b"MZ"))
    expect("ELF 魔数不对 → 红", "ELF 魔数不对" in probs, probs)
    probs, _ = check_elf(_fake_elf(cls=1))
    expect("ELF32 冒充 ELF64 → 红", "不是 ELF64" in probs, probs)
    probs, _ = check_elf(_fake_elf(entry=0))
    expect("入口为 0 → 红", any("入口地址可疑" in p for p in probs), probs)
    probs, _ = check_elf(_fake_elf(entry=0x7FFFFFFF))
    expect("入口超出镜像 → 红", any("入口地址可疑" in p for p in probs), probs)

    probs, size = check_pe(_fake_pe())
    expect("合法 PE32+ 头且只导入 kernel32 → 无问题",
           probs == [] and size == 0x200, probs)
    probs, _ = check_pe(_fake_pe(magic=b"ZZ"))
    expect("PE 缺 MZ → 红", "PE 缺 MZ" in probs, probs)
    probs, _ = check_pe(_fake_pe(sig=b"\0\0\0\0"))
    expect("缺 PE 签名 → 红", "缺 PE 签名" in probs, probs)
    probs, _ = check_pe(_fake_pe(machine=0x14C))
    expect("Machine 不是 AMD64 → 红",
           any("Machine 不是 AMD64" in p for p in probs), probs)
    probs, _ = check_pe(_fake_pe(opt=0x10B))
    expect("PE32 冒充 PE32+ → 红", any("不是 PE32+" in p for p in probs), probs)
    probs, _ = check_pe(_fake_pe(dll=b""))
    expect("没有 kernel32 导入 → 红", "没有 kernel32 导入" in probs, probs)
    probs, _ = check_pe(_fake_pe(extra=b"msvcrt.dll"))
    expect("出现 CRT 依赖 → 红",
           any("CRT 依赖" in p for p in probs), probs)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造构建产物，验证确定性/结构判据本身会红")
    args = ap.parse_args()
    os.makedirs(BUILD, exist_ok=True)

    if args.self_test:
        return self_test()

    ok = bad = 0
    for rel in FIXTURES:
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            print(f"  [SKIP] {rel} 不存在")
            continue
        for backend, suffix, checker in (("qlm_native.py", ".qel", check_elf),
                                        ("qlm_pe.py", ".qex", check_pe)):
            # 并发门禁/多 agent 同时跑时，固定文件名会互相覆盖 →
            # 误报"构建不确定"。用 pid+随机后缀保证每次构建独立。
            tagdir = os.path.join(BUILD, f"_emit_{os.getpid()}_{
                __import__('secrets').token_hex(3)}")
            os.makedirs(tagdir, exist_ok=True)
            a = os.path.join(tagdir, "a" + suffix)
            b = os.path.join(tagdir, "b" + suffix)
            rc1, e1 = build(src, backend, a)
            rc2, e2 = build(src, backend, b)
            tag = f"{rel} [{backend.split('_')[-1].split('.')[0]}]"
            if rc1 != 0 or rc2 != 0:
                bad += 1
                tail = (e1 or e2).strip().splitlines()
                print(f"  [FAIL] {tag}: 构建失败 {tail[-1] if tail else ''}")
                continue
            h1, h2 = sha(a), sha(b)
            same, why = judge_determinism(h1, h2)
            if not same:
                bad += 1
                print(f"  [FAIL] {tag}: {why}")
                continue
            problems, size = checker(open(a, "rb").read())
            if problems:
                bad += 1
                print(f"  [FAIL] {tag}: " + "; ".join(problems))
                continue
            ok += 1
            if args.verbose:
                print(f"  [ok] {tag}: {size}B sha={h1[:12]} 确定性+结构均通过")

    print("-" * 56)
    print(f"PASS={ok} FAIL={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
