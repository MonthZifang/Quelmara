#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_mem_test.py —— A64 块 3 运行库接线的主判据（qemu 对拍）

## 判据

对 `tests/a64_*.qma` 里块 3 的每个夹具，用**同一个 qlmc** 编两份：

    --target elf     x86-64 ELF，本机直接跑
    --target arm64   AArch64 ELF，qemu-aarch64 跑

要求 **stdout 逐字节相同 + 退出码相同**。这是"两个后端语义一致"的唯一
有说服力的判据：只证明"能编出 AArch64 ELF"很容易，能跑出同样的字节才是对。

stdout 之外**stderr 也比对**：`assert` 失败（`RT_CAT`+`RT_DIE`）与
`eprint`（`RT_EPRINT`）的输出全在 fd 2，只比 stdout 会把这两条例程漏掉。

覆盖的例程（docs/reports/A64-BLOCK3-REPORT.md §2 的接线清单）：

| 夹具 | 压到的 RT |
|---|---|
| `tests/a64_strcat.qma`  | `RT_CAT`（+ 依赖闭包带出的 `RT_MEMCPY`） |
| `tests/a64_strcmp.qma`  | `RT_EQ` / `RT_STRCMP` / `RT_PBOOL` |
| `tests/a64_zero.qma`    | `RT_ZERO`（`OP_ZERO` 常量 + `OP_ZERON` 动态两条路径） |
| `tests/a64_memmove.qma` | `RT_MEMMOVE`（x86 是**无条件反向**，A64 必须同形） |
| `tests/a64_memcmp.qma`  | `RT_MEMCMP` |
| `tests/a64_pbool.qma`   | `RT_PBOOL`（`print(bool)`） |
| `tests/a64_assert.qma`  | `RT_CAT` + `RT_DIE`（stderr + rc=1） |
| `tests/a64_eprint.qma`  | `RT_EPRINT`（stderr + stdout 混合） |

## 负控（`--gates`，默认开）

1. **未接线的 RT 必须编译期点名**：`spawn` 在 A64 上不存在，`--target arm64`
   必须 rc=2 且 stderr 含 `尚未实现运行库例程 RT_`；**绝不能** rc=0 产出一个
   把 `bl` 打进 x86 死字节的 ELF（那是静默错码，qemu 上表现为 SIGSEGV/
   乱跳）。这条钉住 `_a64_check_rt_refs` + `_emit_ir_a64_callrt` 白名单。
2. **A64 产物必须是 AArch64 ELF**：`e_machine=183`、可执行位；否则 qemu 会
   静默 rc=1（见 `a64_hello_test.py` 的已知陷阱）。

## 用法

    python3 tests/a64_mem_test.py --qlmc build/qlmc.exe        # PE 走 wine
    python3 tests/a64_mem_test.py --qlmc /tmp/b3/qlmc_new      # ELF 直接跑
    python3 tests/a64_mem_test.py --qlmc ... --qemu qemu-aarch64
    python3 tests/a64_mem_test.py --qlmc ... --no-qemu         # 只编译/容器层

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_mem")

# 夹具清单固定（不按 glob）：目录里再有别的 a64_*.qma 也不会改变判据口径。
FIXTURES = [
    ("strcat", "tests/a64_strcat.qma"),
    ("strcmp", "tests/a64_strcmp.qma"),
    ("zero", "tests/a64_zero.qma"),
    ("memmove", "tests/a64_memmove.qma"),
    ("memcmp", "tests/a64_memcmp.qma"),
    ("pbool", "tests/a64_pbool.qma"),
    ("assert", "tests/a64_assert.qma"),
    ("eprint", "tests/a64_eprint.qma"),
]

# 负控：spawn 在 A64 上没有线程运行库（块 8），必须编译期拒绝。
SPAWN_SRC = """fn worker() -> int { return 42 }
fn main() {
    let h = spawn worker()
    print(join(h))
}
"""

EM_AARCH64 = 183


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """可执行文件 → argv 前缀：.py → python、ELF → 直接跑、其余 → wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def run(cmd, timeout=600):
    env = dict(os.environ, WINEDEBUG="-all")
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout,
                              env=env)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = b""
            stderr = b"TIMEOUT"
        return _R()


def check_a64_elf(data):
    """容器层：AArch64 ELF64、e_machine=183、可执行入口。"""
    if len(data) < 0x40:
        return False, f"产物只有 {len(data)} 字节"
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return False, "不是 ELFCLASS64/ELFDATA2LSB"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    if e_machine != EM_AARCH64:
        return False, f"e_machine={e_machine}（期望 {EM_AARCH64}）"
    e_entry = struct.unpack_from("<Q", data, 0x18)[0]
    if e_entry == 0:
        return False, "e_entry=0"
    return True, f"e_type={e_type} e_machine={e_machine} e_entry={e_entry:#x}"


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


def build_one(qcmd, src, target, out):
    cmd = qcmd + ["build", src, "--target", target, "-o", out]
    r = run(cmd)
    return r, cmd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--no-qemu", action="store_true",
                    help="只到编译/容器层（CI 没有 qemu 时用）")
    ap.add_argument("--no-gates", action="store_true", help="跳过负控")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_mem 产物")
    args = ap.parse_args()

    qlmc = os.path.abspath(args.qlmc)
    if not os.path.isfile(qlmc):
        print(f"[setup] 找不到 qlmc：{qlmc}", file=sys.stderr)
        return 2
    qemu = shutil.which(args.qemu)
    if qemu is None and not args.no_qemu:
        print(f"[setup] 找不到 {args.qemu}（可用 --no-qemu 只跑编译层）",
              file=sys.stderr)
        return 2
    qcmd = tool_cmd(qlmc)
    print(f"[setup] qlmc = {' '.join(qcmd)}")
    print(f"[setup] qemu = {qemu}")

    os.makedirs(BUILD, exist_ok=True)
    led = Ledger()

    for tag, rel in FIXTURES:
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            led.skip_(tag, f"夹具不存在：{rel}")
            continue
        print(f"== {tag}（{rel}） ==")
        elf_out = os.path.join(BUILD, tag + ".x86_64.elf")
        a64_out = os.path.join(BUILD, tag + ".aarch64.elf")
        r1, c1 = build_one(qcmd, src, "elf", elf_out)
        r2, c2 = build_one(qcmd, src, "arm64", a64_out)
        print("  $ " + " ".join(c1))
        print("  $ " + " ".join(c2))
        if r1.returncode != 0:
            led.record(f"{tag}: x86-64 编译", False,
                       f"rc={r1.returncode} {r1.stderr[-160:]!r}")
            continue
        if r2.returncode != 0:
            led.record(f"{tag}: arm64 编译", False,
                       f"rc={r2.returncode} {r2.stderr[-200:]!r}")
            continue
        led.record(f"{tag}: arm64 编译", True, "rc=0")

        data = open(a64_out, "rb").read()
        okc, detail = check_a64_elf(data)
        led.record(f"{tag}: A64 容器", okc, detail)
        try:
            os.chmod(elf_out, 0o755)
            os.chmod(a64_out, 0o755)
        except OSError as ex:
            led.record(f"{tag}: chmod +x", False, str(ex))
            continue

        if args.no_qemu:
            led.skip_(f"{tag}: qemu 对拍", "--no-qemu")
            continue

        pe = run(tool_cmd(elf_out))
        pq = run([qemu, a64_out])
        same_out = pe.stdout == pq.stdout
        same_err = pe.stderr == pq.stderr
        same_rc = pe.returncode == pq.returncode
        detail = (f"x86 rc={pe.returncode} {len(pe.stdout)}B / "
                  f"qemu rc={pq.returncode} {len(pq.stdout)}B")
        if not same_out:
            detail += f"\n       x86={pe.stdout!r}\n       a64={pq.stdout!r}"
        led.record(f"{tag}: stdout 逐字节", same_out, detail)
        edetail = (f"x86 {len(pe.stderr)}B / qemu {len(pq.stderr)}B")
        if not same_err:
            edetail += f"\n       x86={pe.stderr!r}\n       a64={pq.stderr!r}"
        led.record(f"{tag}: stderr 逐字节", same_err, edetail)
        led.record(f"{tag}: 退出码一致", same_rc, detail)

    if not args.no_gates:
        print("== 负控：未接线的 RT 必须编译期点名 ==")
        spawn = os.path.join(BUILD, "gate_spawn.qma")
        with open(spawn, "w") as f:
            f.write(SPAWN_SRC)
        out = os.path.join(BUILD, "gate_spawn.aarch64.elf")
        r, cmd = build_one(qcmd, spawn, "arm64", out)
        print("  $ " + " ".join(cmd))
        txt = (r.stdout + r.stderr).decode("utf-8", "replace")
        good = (r.returncode == 2 and "尚未实现运行库例程 RT_" in txt
                and not os.path.exists(out))
        led.record("负控: spawn 在 A64 上编译期拒绝", good,
                   f"rc={r.returncode} 产物存在={os.path.exists(out)} "
                   f"stderr={txt.strip().splitlines()[:1]}")

    if not args.keep and led.bad == 0:
        shutil.rmtree(BUILD, ignore_errors=True)

    print("-" * 52)
    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("FAILED: " + ", ".join(led.fail_names))
    return 1 if led.bad else 0


if __name__ == "__main__":
    sys.exit(main())
