#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_str2int_test.py —— A64 块 5 的 `RT_STR2INT` 主判据（qemu 对拍）

## 判据

夹具 `tests/a64_str2int.qma` 用 `args()` 的第一项选**阶段**（非法输入是
fail-fast，会在第一处就 exit 1，所以一组非法输入必须单独跑一次进程）：

| 阶段 | 内容 | 期望 |
|---|---|---|
| （无参） | 合法值 / 符号 / 前导零 / INT64_MAX / MAX÷10 / to_str 往返 | rc=0，stdout 精确等于 `LEGAL_OUT` |
| `bad-lit` | 非法**字面量** `"12abc"` | rc=1，stdout=`before\\n`，stderr 逐字节同 x86 |
| `bad-rt` | 运行期拼接 `"12" + "abc"` | 同上 |
| `min` | INT64_MIN `"-9223372036854775808"` | rc=1，stderr 同 x86（§7.60 同口径拒绝） |
| `overflow` | 运行期 `"922337203685477580" + "8"`（MAX+1） | rc=1，stderr 同 x86 |
| `empty` | 空串 `""` | rc=1，stderr 同 x86（"一位数字都没有"） |
| `sign-only` | 只有 `"-"` | rc=1，stderr 同 x86 |

对每个阶段都用**同一个 qlmc** 编两份：

    --target elf     x86-64 ELF，本机直接跑
    --target arm64   AArch64 ELF，qemu-aarch64 跑

要求 **stdout + stderr + 退出码三者逐字节相同**。除了"两侧相等"，合法阶段
还断言**精确 stdout**（防止两边一致地错 —— 例如把 `"42"` 解析成 0）；非法
阶段断言**精确 stderr 文案**与 rc=1（防止两侧一致地"静默返回 0"）。

## 额外判据（`--gates`，默认开）

1. **调用点不在 main 也要发射**：`_a64_rt_used` 扫的是**全部用户函数的 fix
   表**，不是只扫 main。夹具外的 helper 源必须同样在 arm64 上编译并跑出
   正确值；否则"只在 main 里用过才发射"的半接线会被漏掉。
2. **A64 产物必须是 AArch64 ELF**：`e_machine=183`、可执行入口；否则
   qemu 可能静默 rc=1（见 `a64_hello_test.py` 的已知陷阱）。
3. **不再编译期点名拒绝**：块 5 之前 `"42".to_int()` 在 `--target arm64` 上
   是 rc=2 + `尚未实现运行库例程 RT_14`。现在必须 rc=0 产出容器 —— 这条是
   棘轮的正向面。

## 用法

    python3 tests/a64_str2int_test.py --qlmc build/qlmc.exe        # PE 走 wine
    python3 tests/a64_str2int_test.py --qlmc /tmp/b5/qlmc_new      # ELF 直接跑
    python3 tests/a64_str2int_test.py --qlmc ... --qemu qemu-aarch64
    python3 tests/a64_str2int_test.py --qlmc ... --no-qemu         # 只编译/容器层

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_str2int")
SRC = "tests/a64_str2int.qma"

EM_AARCH64 = 183

# 合法阶段的**精确** stdout（11 行）：任何一行错都是解析语义错。
LEGAL_OUT = (
    b"0\n"
    b"0\n"
    b"5\n"
    b"7\n"
    b"12\n"
    b"-12\n"
    b"9223372036854775807\n"
    b"-9223372036854775807\n"
    b"922337203685477580\n"
    b"-987654\n"
    b"ok\n"
)

# fail-fast 的唯一文案（与 stage-0 / x86 ELF 完全同一条；RT_EPRINT 补换行）。
FAIL_ERR = b"quelmara: str.to_int() invalid decimal input (fail-fast)\n"

# (阶段名, argv, 期望 stdout, 期望 stderr, 期望 rc)
PHASES = [
    ("legal", [], LEGAL_OUT, b"", 0),
    ("bad-lit", ["bad-lit"], b"before\n", FAIL_ERR, 1),
    ("bad-rt", ["bad-rt"], b"before\n", FAIL_ERR, 1),
    ("min", ["min"], b"", FAIL_ERR, 1),
    ("overflow", ["overflow"], b"", FAIL_ERR, 1),
    ("empty", ["empty"], b"", FAIL_ERR, 1),
    ("sign-only", ["sign-only"], b"", FAIL_ERR, 1),
]

# 额外判据 1：调用点在用户函数（不是 main）里，按需发射的扫描不能只扫 main。
HELPER_SRC = """fn parse(s: str) -> int {
    return s.to_int()
}
fn main() {
    print(parse("123"))
    print(parse("-4"))
}
"""
HELPER_OUT = b"123\n-4\n"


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
    ap.add_argument("--no-gates", action="store_true", help="跳过额外判据")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_str2int 产物")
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

    src = os.path.join(ROOT, SRC)
    if not os.path.isfile(src):
        print(f"[setup] 夹具不存在：{SRC}", file=sys.stderr)
        return 2
    elf_out = os.path.join(BUILD, "str2int.x86_64.elf")
    a64_out = os.path.join(BUILD, "str2int.aarch64.elf")
    r1, c1 = build_one(qcmd, src, "elf", elf_out)
    r2, c2 = build_one(qcmd, src, "arm64", a64_out)
    print("== 编译夹具（同一个 qlmc 编两份） ==")
    print("  $ " + " ".join(c1))
    print("  $ " + " ".join(c2))
    if r1.returncode != 0:
        led.record("夹具: x86-64 编译", False, f"rc={r1.returncode} {r1.stderr[-200:]!r}")
        print("-" * 52)
        print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
        return 1
    if r2.returncode != 0:
        led.record("夹具: arm64 编译", False,
                   f"rc={r2.returncode} {r2.stderr[-240:]!r}")
        print("-" * 52)
        print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
        return 1
    # 块 5 之前这里一定是 rc=2（RT_STR2INT 编译期点名）；rc=0 本身就是棘轮。
    led.record("夹具: arm64 编译（RT_STR2INT 已放行）", True, "rc=0")

    data = open(a64_out, "rb").read()
    okc, detail = check_a64_elf(data)
    led.record("夹具: A64 容器", okc, detail)
    try:
        os.chmod(elf_out, 0o755)
        os.chmod(a64_out, 0o755)
    except OSError as ex:
        led.record("夹具: chmod +x", False, str(ex))
        return 1

    if args.no_qemu:
        for tag, _argv, _out, _err, _rc in PHASES:
            led.skip_(f"{tag}: 三通道对拍", "--no-qemu")
    else:
        for tag, argv, want_out, want_err, want_rc in PHASES:
            print(f"== {tag} ==")
            pe = run(tool_cmd(elf_out) + argv)
            pq = run([qemu, a64_out] + argv)
            same_out = pe.stdout == pq.stdout
            same_err = pe.stderr == pq.stderr
            same_rc = pe.returncode == pq.returncode
            detail = (f"x86 rc={pe.returncode} {len(pe.stdout)}B / "
                      f"qemu rc={pq.returncode} {len(pq.stdout)}B")
            led.record(f"{tag}: stdout 逐字节", same_out, detail
                       + ("" if same_out else
                          f"\n       x86={pe.stdout!r}\n       a64={pq.stdout!r}"))
            led.record(f"{tag}: stderr 逐字节", same_err,
                       f"x86 {len(pe.stderr)}B / qemu {len(pq.stderr)}B"
                       + ("" if same_err else
                          f"\n       x86={pe.stderr!r}\n       a64={pq.stderr!r}"))
            led.record(f"{tag}: 退出码一致", same_rc, detail)
            # 两侧相等之外还要**各自正确**：防止两边一致地错。
            led.record(f"{tag}: stdout 精确值", pe.stdout == want_out,
                       f"得到 {pe.stdout!r} 期望 {want_out!r}")
            led.record(f"{tag}: stderr 精确值", pe.stderr == want_err,
                       f"得到 {pe.stderr!r}")
            led.record(f"{tag}: rc 精确值", pe.returncode == want_rc,
                       f"得到 {pe.returncode} 期望 {want_rc}")

    if not args.no_gates:
        print("== 额外判据：调用点在用户函数（非 main）也按需发射 ==")
        helper = os.path.join(BUILD, "helper.qma")
        with open(helper, "w") as f:
            f.write(HELPER_SRC)
        hx = os.path.join(BUILD, "helper.x86_64.elf")
        ha = os.path.join(BUILD, "helper.aarch64.elf")
        hr1, hc1 = build_one(qcmd, helper, "elf", hx)
        hr2, hc2 = build_one(qcmd, helper, "arm64", ha)
        print("  $ " + " ".join(hc2))
        gate = hr1.returncode == 0 and hr2.returncode == 0
        led.record("helper: 两目标编译", gate,
                   f"rc x86={hr1.returncode} arm64={hr2.returncode}")
        if gate:
            try:
                os.chmod(hx, 0o755)
                os.chmod(ha, 0o755)
            except OSError:
                pass
            if args.no_qemu:
                led.skip_("helper: 运行对拍", "--no-qemu")
            else:
                hp = run(tool_cmd(hx))
                hq = run([qemu, ha])
                led.record("helper: stdout 逐字节", hp.stdout == hq.stdout,
                           f"x86={hp.stdout!r} a64={hq.stdout!r}")
                led.record("helper: stdout 精确值", hp.stdout == HELPER_OUT,
                           f"得到 {hp.stdout!r} 期望 {HELPER_OUT!r}")
                led.record("helper: rc 一致", hp.returncode == hq.returncode,
                           f"x86={hp.returncode} a64={hq.returncode}")

    if not args.keep and led.bad == 0:
        shutil.rmtree(BUILD, ignore_errors=True)

    print("-" * 52)
    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("FAILED: " + ", ".join(led.fail_names))
    return 1 if led.bad else 0


if __name__ == "__main__":
    sys.exit(main())
