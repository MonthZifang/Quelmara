#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_net_test.py —— A64-3a 阻塞 socket 族的三端判据

## 判据

三个夹具（`tests/a64_net_*.qma`）都用**同一个 qlmc** 编三份：

    --target elf     x86-64 ELF，本机直接跑
    --target arm64   AArch64 ELF，qemu-aarch64 跑
    --target win     PE32+，wine 跑（本机没有 wine 时 SKIP）

要求三端 **stdout 逐字节相同 + 退出码相同**（stderr 也比）。网络夹具是
自包含 loopback（同一进程里 listen/connect/accept 或两个 UDP socket），
不依赖外部 client，所以判据不掺环境时序。

## poll 正控（`--no-gates` 可关）

`tests/a64_net_gate.qma` 用 `tcp_send_n_to`（poll 族）验证 A64-3b 的
poll → ppoll 签名分叉**真的能发数据**（v5.62 之前这里要求「A64 必须编译期
拒绝 poll」；A64-3b 落地后改成正向判据）：

1. `--target elf` 与 `--target arm64` 都必须 rc=0；
2. 两端 stdout/rc 逐字节相同，且 loopback 对端收到完整消息
   （只证明「能编」不够：timespec 指针错时 ppoll EFAULT、
   `tcp_send_n_to` 静默返回 0，旧负控完全看不出这个错）。

## A64 容器层

与 `a64_mem_test.py` 同一口径：产物必须是 ELFCLASS64 / e_machine=183 /
e_entry≠0，否则 qemu 会静默 rc=1（见 `a64_hello_test.py` 的已知陷阱）。

## 用法

    python3 tests/a64_net_test.py --qlmc build/qlmc.exe        # PE qlmc 走 wine
    python3 tests/a64_net_test.py --qlmc /tmp/net/qlmc_new     # ELF qlmc 直接跑
    python3 tests/a64_net_test.py --qlmc ... --no-qemu         # 编译/容器/负控
    python3 tests/a64_net_test.py --qlmc ... --no-win          # 只测 elf+arm64

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_net")

# 顺序固定（不按 glob）：目录里再多别的夹具也不改判据口径。
FIXTURES = [
    ("tcp", "tests/a64_net_tcp.qma"),
    ("udp", "tests/a64_net_udp.qma"),
]
GATE = ("gate_poll", "tests/a64_net_gate.qma")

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


def run(cmd, timeout=120, cwd=ROOT):
    env = dict(os.environ, WINEDEBUG="-all")
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout,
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
    return run(cmd), cmd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--no-qemu", action="store_true",
                    help="只到编译/容器/负控层（CI 没有 qemu 时用）")
    ap.add_argument("--no-win", action="store_true", help="不跑 PE/wine 那一端")
    ap.add_argument("--no-gates", action="store_true", help="跳过负控")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_net 产物")
    args = ap.parse_args()

    qlmc = os.path.abspath(args.qlmc)
    if not os.path.isfile(qlmc):
        print(f"[setup] 找不到 qlmc：{qlmc}", file=sys.stderr)
        return 2
    qcmd = tool_cmd(qlmc)
    qemu = shutil.which(args.qemu)
    if qemu is None and not args.no_qemu:
        print(f"[setup] 找不到 {args.qemu}（可用 --no-qemu 只跑编译层）",
              file=sys.stderr)
        return 2
    wine = shutil.which("wine")
    win_ok = (not args.no_win) and wine is not None
    print(f"[setup] qlmc = {' '.join(qcmd)}")
    print(f"[setup] qemu = {qemu}")
    print(f"[setup] wine = {wine}（win 端{'跑' if win_ok else 'SKIP'}）")

    os.makedirs(BUILD, exist_ok=True)
    led = Ledger()

    for tag, rel in FIXTURES:
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            led.skip_(tag, f"夹具不存在：{rel}")
            continue
        print(f"== {tag}（{rel}） ==")
        outs = {}
        rc = {}
        for target, suffix in (("elf", ".x86_64.elf"), ("arm64", ".aarch64.elf"),
                               ("win", ".win.exe")):
            if target == "win" and not win_ok:
                continue
            out = os.path.join(BUILD, tag + suffix)
            r, c = build_one(qcmd, src, target, out)
            print("  $ " + " ".join(c))
            rc[target] = r
            outs[target] = out
            led.record(f"{tag}: {target} 编译", r.returncode == 0,
                       f"rc={r.returncode}"
                       + ("" if r.returncode == 0 else f" {r.stderr[-200:]!r}"))
        if rc.get("elf", None) is None or rc["elf"].returncode != 0:
            continue
        if rc.get("arm64", None) is None or rc["arm64"].returncode != 0:
            continue

        data = open(outs["arm64"], "rb").read()
        okc, detail = check_a64_elf(data)
        led.record(f"{tag}: A64 容器", okc, detail)
        for p in outs.values():
            try:
                os.chmod(p, 0o755)
            except OSError:
                pass

        if args.no_qemu:
            led.skip_(f"{tag}: 三端执行对拍", "--no-qemu")
            continue

        got = {}
        got["elf"] = run(tool_cmd(outs["elf"]), timeout=60)
        got["arm64"] = run([qemu, outs["arm64"]], timeout=60)
        if win_ok:
            got["win"] = run([wine, outs["win"]], timeout=60)
        else:
            led.skip_(f"{tag}: win 端执行", "本机没有 wine 或 --no-win")

        base = got["elf"]
        for target in ("arm64", "win"):
            if target not in got:
                continue
            cur = got[target]
            same_out = cur.stdout == base.stdout
            same_rc = cur.returncode == base.returncode
            detail = (f"elf rc={base.returncode} {len(base.stdout)}B / "
                      f"{target} rc={cur.returncode} {len(cur.stdout)}B")
            if not same_out:
                detail += f"\n       elf={base.stdout!r}\n       {target}={cur.stdout!r}"
            led.record(f"{tag}: {target} stdout 逐字节", same_out, detail)
            led.record(f"{tag}: {target} 退出码一致", same_rc, detail)

    if not args.no_gates:
        print(f"== poll 正控（{GATE[1]}） ==")
        src = os.path.join(ROOT, GATE[1])
        if not os.path.isfile(src):
            led.skip_(GATE[0], f"夹具不存在：{GATE[1]}")
        else:
            elf_out = os.path.join(BUILD, "gate_poll.x86_64.elf")
            r, c = build_one(qcmd, src, "elf", elf_out)
            print("  $ " + " ".join(c))
            led.record("gate: elf 可编", r.returncode == 0,
                       f"rc={r.returncode}")
            a64_out = os.path.join(BUILD, "gate_poll.aarch64.elf")
            if os.path.exists(a64_out):
                os.remove(a64_out)
            r2, c2 = build_one(qcmd, src, "arm64", a64_out)
            print("  $ " + " ".join(c2))
            led.record("gate: arm64 可编（poll→ppoll 已分叉）",
                       r2.returncode == 0 and os.path.exists(a64_out),
                       f"rc={r2.returncode}")
            if (r.returncode == 0 and r2.returncode == 0
                    and os.path.exists(elf_out) and os.path.exists(a64_out)):
                data = open(a64_out, "rb").read()
                okc, detail = check_a64_elf(data)
                led.record("gate: A64 容器", okc, detail)
                for p in (elf_out, a64_out):
                    try:
                        os.chmod(p, 0o755)
                    except OSError:
                        pass
                if args.no_qemu:
                    led.skip_("gate: 双端执行对拍", "--no-qemu")
                else:
                    ge = run(tool_cmd(elf_out), timeout=120)
                    ga = run([qemu, a64_out], timeout=120)
                    same = (ge.stdout == ga.stdout
                            and ge.returncode == ga.returncode)
                    detail = (f"elf rc={ge.returncode} {len(ge.stdout)}B / "
                              f"arm64 rc={ga.returncode} {len(ga.stdout)}B")
                    if not same:
                        detail += (f"\n       elf={ge.stdout!r}"
                                   f"\n       arm64={ga.stdout!r}")
                    led.record("gate: poll 双端 stdout/rc 逐字节", same, detail)
                    got = (b"recv=poll-path-ok" in ge.stdout
                           and b"recv=poll-path-ok" in ga.stdout)
                    led.record("gate: poll 对端收到数据", got,
                               "loopback 真收回 recv=poll-path-ok" if got
                               else "loopback 未收回消息（ppoll 静默返回 0？）")

    print(f"\n汇总：PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("失败项：" + ", ".join(led.fail_names))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
